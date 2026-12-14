import json
import xml.etree.ElementTree as ET
import zipfile

from odc import index, s122
from odc.grid import Unit

UNIT = Unit.parse('z9-492-288')
NS = {'S122': s122.NS['S122'], 'S100': s122.NS['S100'], 'gml': s122.NS['gml'], 'xlink': s122.NS['xlink']}


def square(lon, lat, size=0.01):
    ring = [[lon, lat], [lon + size, lat], [lon + size, lat + size], [lon, lat + size], [lon, lat]]
    return {'type': 'Polygon', 'coordinates': [ring]}


def site(ident, geometry, **props):
    return {'type': 'Feature', 'id': ident, 'properties': {'siteId': ident, **props}, 'geometry': geometry}


def write_sites(path, features):
    with open(path, 'w', encoding='utf-8') as fh:
        for f in features:
            fh.write('\x1e' + json.dumps(f) + '\n')


def test_the_most_restrictive_level_of_a_group_wins():
    assert s122.restrictions({'anchoring': 'prohibited'}) == [1]
    assert s122.restrictions({'anchoring': 'restricted', 'entry': 'unknown'}) == [2]
    assert s122.restrictions({'commercial_fishing': 'prohibited', 'recreational_fishing': 'allowed'}) == [3]
    assert s122.restrictions({'commercial_fishing': 'restricted', 'nets': 'prohibited'}) == [3]
    assert s122.restrictions({'stopping': 'restricted', 'landing': 'na'}) == []


def test_trawling_is_not_fishing():
    assert s122.restrictions({'bottom_trawling': 'prohibited', 'pelagic_trawling': 'restricted'}) == [5]


def test_speed_is_only_ever_restricted():
    assert s122.restrictions({'speed': 'prohibited'}) == [27]
    assert s122.restrictions({'speed': 'restricted'}) == [27]


def test_levels_s122_has_no_code_for_are_told_in_words():
    raw = {
        'stopping': 'restricted',
        'landing': 'na',
        'dragging': 'prohibited',
        'speed': 'prohibited',
        'mooring': 'prohibited',
        'overflight_or_drones': 'restricted',
    }
    assert s122.uncoded(raw, 'prohibited') == ['speed', 'mooring']
    assert s122.uncoded(raw, 'restricted') == ['stopping', 'overflight or drones']


def test_sites_reaching_the_unit_are_written_whole_with_their_regulations(tmp_path):
    minlon, minlat, maxlon, maxlat = UNIT.bounds
    crossing = square(maxlon - 0.005, minlat + 0.1)  # reaches past the unit's east edge
    sites = tmp_path / 'sites.geojsonseq'
    write_sites(
        sites,
        [
            site(
                'navigator-1.abc',
                crossing,
                name='Grand Lagon Sud',
                designation='Marine Reserve',
                summary='No anchoring on the reef.',
                season='Year-round',
                authority='Province Sud',
                iucnCat='Ia',
                raw={'anchoring': 'prohibited', 'commercial_fishing': 'restricted', 'landing': 'restricted'},
                sourceUrls=['https://example.org/gls'],
            ),
            site('navigator-2.def', square(maxlon + 1, minlat + 0.1), name='Elsewhere'),
        ],
    )
    out = tmp_path / 'unit.s122.zip'
    assert s122.write_unit(str(sites), str(out), UNIT, 'Test attribution', today='2026-12-13') == 1
    with zipfile.ZipFile(out) as archive:
        (name,) = archive.namelist()
        assert name == '122ODCXZ9-492-288.gml'
        root = ET.fromstring(archive.read(name))
    (mpa,) = root.iterfind('S122:members/S122:MarineProtectedArea', NS)
    assert mpa.get(f'{{{NS["gml"]}}}id') == 'MPA.navigator-1.abc'
    assert mpa.findtext('S122:featureName/S122:name', namespaces=NS) == 'Grand Lagon Sud'
    assert mpa.findtext('S122:featureName/S122:language', namespaces=NS) == 'eng'
    assert [(r.get('code'), r.text) for r in mpa.iterfind('S122:restriction', NS)] == [
        ('1', 'Anchoring Prohibited'),
        ('4', 'Fishing Restricted'),
    ]
    category = mpa.find('S122:categoryOfMarineProtectedArea', NS)
    assert (category.get('code'), category.text) == ('1', 'IUCN Category Ia')
    assert mpa.findtext('S122:designation/S122:text', namespaces=NS) == 'Marine Reserve'
    texts = [t.findtext('.//S122:text', namespaces=NS) for t in mpa.iterfind('S122:textContent', NS)]
    assert 'No anchoring on the reef. Season: Year-round' in texts
    assert 'Landing.' in texts
    assert 'Province Sud' in texts
    assert mpa.findtext('.//S122:onlineResource/S122:linkage', namespaces=NS) == 'https://example.org/gls'
    pos = mpa.findtext('.//gml:exterior//gml:posList', namespaces=NS).split()
    lats, lons = [float(v) for v in pos[0::2]], [float(v) for v in pos[1::2]]
    assert max(lons) > maxlon  # not cut at the unit's edge
    assert all(minlat <= lat <= maxlat for lat in lats)  # latitude first
    assert root.find('S122:members/S122:DataCoverage', NS) is not None
    upper = root.findtext('gml:boundedBy/gml:Envelope/gml:upperCorner', namespaces=NS).split()
    assert float(upper[1]) >= max(lons)  # the envelope holds the whole site
    (entry,) = index.dataset_entries(str(out), UNIT.bounds)
    assert entry['dataset'] == name
    assert (entry['minimumDisplayScale'], entry['maximumDisplayScale']) == (1_500_000, 4_000)
    assert entry['size'] > 0 and len(entry['sha256']) == 64


def test_a_unit_no_site_reaches_gets_no_dataset(tmp_path):
    minlon, minlat, maxlon, maxlat = UNIT.bounds
    sites = tmp_path / 'sites.geojsonseq'
    write_sites(sites, [site('navigator-2.def', square(maxlon + 1, minlat + 0.1))])
    out = tmp_path / 'unit.s122.zip'
    assert s122.write_unit(str(sites), str(out), UNIT, 'Test', today='2026-12-13') == 0
    assert not out.exists()


def test_the_dataset_is_the_same_for_the_same_sites_and_date(tmp_path):
    minlon, minlat, _, _ = UNIT.bounds
    sites = tmp_path / 'sites.geojsonseq'
    write_sites(sites, [site('navigator-1.abc', square(minlon + 0.1, minlat + 0.1), name='A & <B>')])
    a, b = tmp_path / 'a.zip', tmp_path / 'b.zip'
    s122.write_unit(str(sites), str(a), UNIT, 'T', today='2026-12-13')
    s122.write_unit(str(sites), str(b), UNIT, 'T', today='2026-12-13')
    assert a.read_bytes() == b.read_bytes()


def test_the_index_owns_the_s122_asset():
    owned = index.owned_assets(
        {
            'units': [
                {'region': 'r', 'url': 'https://x/u/z9-1-2.v.mbtiles', 's122': {'url': 'https://x/u/z9-1-2.v.s122.zip'}}
            ]
        }
    )
    assert owned['z9-1-2.v.s122.zip'] == 'r'
