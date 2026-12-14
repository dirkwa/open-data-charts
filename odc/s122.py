"""A unit's ProtectedSeas Navigator sites as an IHO S-122 2.0 marine protected
areas dataset (GML, S-100 Part 10b), in one zip beside the unit's S-101 cells.

Usage: python3 -m odc.s122 <navigator-sites.geojsonseq> <out dir> <unit id> <version> <attribution>

Writes <out dir>/<unit id>.<version>.s122.zip.

Each site component reaching the unit is one MarineProtectedArea, whole, not
cut at the unit's edge: a cut outline would draw the unit's edge as a
protected area boundary. A site that reaches several units is in each of
them under the same gml:id, so a plotter showing several units draws it
once. Navigator's level of each activity becomes the S-122 restrictions it
amounts to; the managing authority is a text, as S-122's Authority
information type needs the kind of authority, which Navigator does not give. Writes
nothing for a unit no site reaches.
"""

import json
import os
import re
import sys
import zipfile
from datetime import UTC, datetime
from xml.sax.saxutils import escape, quoteattr

from osgeo import ogr

from odc import s101
from odc.grid import UNIT_ZOOM, Unit

ASSET_SUFFIX = '.s122.zip'
PRODUCT = 'S-122'
EDITION = '2.0.0'
SOURCE = 'ProtectedSeas Navigator (CC BY 4.0)'
LANGUAGE = 'eng'
NS = {
    'S122': 'http://www.iho.int/S122/2.0',
    'S100': 'http://www.iho.int/s100gml/5.0',
    'gml': 'http://www.opengis.net/gml/3.2',
    'xlink': 'http://www.w3.org/1999/xlink',
}
SRS = 'http://www.opengis.net/def/crs/EPSG/0/4326'
DECIMALS = 6

PROHIBITED = 'prohibited'
RESTRICTED = 'restricted'
FISHING = (
    'recreational_fishing',
    'commercial_fishing',
    'artisanal_fishing',
    'subsistence_fishing',
    'hook_and_line',
    'trolling',
    'longlining',
    'nets',
    'purse_seine_rndhaul_surrd_nets',
    'gillnetting',
    'gillnets_entangling_nets',
    'trammel_nets',
    'dip_scoop_nets',
    'cast_nets',
    'drift_nets',
    'other_nets',
    'dredges',
    'traps_and_pots',
    'spear_fishing',
    'underwater_extraction_diving',
    'hand_capture',
    'fish_aggregating_devices',
    'misc_gear',
)
# Navigator activities -> the S-122 `restriction` codes for prohibited and
# restricted (None where S-122 has no code for it), as ProtectedSeas' own
# encoding maps them. The most restrictive level of a group wins.
RESTRICTIONS = (
    (('anchoring',), 1, 2),
    (FISHING, 3, 4),
    (('bottom_trawling', 'pelagic_trawling'), 5, 6),
    (('entry',), 7, 8),
    (('dredging', 'dredging_dumping'), 9, 10),
    (('diving',), 11, 12),
    (('construction',), 15, None),
    (('discharge',), 16, 17),
    (('industr_or_mineral_exploration', 'non_fishing_industr_extraction'), 18, 19),
    (('drilling',), 20, 21),
    (('removal_of_historic_artifacts',), 22, None),
    (('dragging',), 24, None),
    (('stopping',), 25, None),
    (('landing',), 26, None),
)
# Activities S-122 has no restriction for at all: told in words.
UNCODED = ('mooring', 'aquaculture', 'overflight_or_drones')
# S-122 has no "speed prohibited": a speed Navigator prohibits is a restricted speed, with words.
SPEED_RESTRICTED = 27
IUCN = {'Ia': 1, 'Ib': 2, 'II': 3, 'III': 4, 'IV': 5, 'V': 6, 'VI': 7}
ABSTRACT = 1
# The feature catalogue's labels of the codes written: S-122 2.0 writes an enumeration as its
# label with the code beside it.
LABELS = {
    'restriction': {
        1: 'Anchoring Prohibited',
        2: 'Anchoring Restricted',
        3: 'Fishing Prohibited',
        4: 'Fishing Restricted',
        5: 'Trawling Prohibited',
        6: 'Trawling Restricted',
        7: 'Entry Prohibited',
        8: 'Entry Restricted',
        9: 'Dredging Prohibited',
        10: 'Dredging Restricted',
        11: 'Diving Prohibited',
        12: 'Diving Restricted',
        15: 'Construction Prohibited',
        16: 'Discharging Prohibited',
        17: 'Discharging Restricted',
        18: 'Industrial or Mineral Exploration/Development Prohibited',
        19: 'Industrial or Mineral Exploration/Development Restricted',
        20: 'Drilling Prohibited',
        21: 'Drilling Restricted',
        22: 'Removal of Historical Artefacts Prohibited',
        24: 'Dragging Prohibited',
        25: 'Stopping Prohibited',
        26: 'Landing Prohibited',
        27: 'Speed Restricted',
    },
    'categoryOfMarineProtectedArea': {code: f'IUCN Category {name}' for name, code in IUCN.items()},
    'categoryOfText': {ABSTRACT: 'Abstract or Summary'},
}
# Minimum, optimum and maximum display scale: the areas show from the overview cells' smallest
# scale to the detail cells' largest.
SCALES = (s101.OVERVIEW_SCALES[0], s101.OVERVIEW_SCALES[1], s101.DETAIL_SCALES[-1])


def asset_name(unit_id, version):
    return f'{unit_id}.{version}{ASSET_SUFFIX}'


def dataset_name(unit):
    """S-122 datasets are named 122, a four-character producer code, then free text."""
    return f'122ODCXZ{UNIT_ZOOM}-{unit.x}-{unit.y}.gml'


def restrictions(raw):
    """The S-122 restriction codes Navigator's activity levels amount to."""
    codes = set()
    for activities, prohibited, restricted in RESTRICTIONS:
        levels = {raw.get(a) for a in activities}
        if PROHIBITED in levels:
            codes.add(prohibited)
        elif RESTRICTED in levels and restricted is not None:
            codes.add(restricted)
    if raw.get('speed') in (PROHIBITED, RESTRICTED):
        codes.add(SPEED_RESTRICTED)
    return sorted(codes)


def words(activity):
    return activity.replace('_or_', ' or ').replace('_', ' ')


def uncoded(raw, level):
    """Activities at a level S-122 has no code for, as words."""
    out = [
        words(activity)
        for activities, _, restricted in RESTRICTIONS
        if restricted is None and level == RESTRICTED
        for activity in activities
        if raw.get(activity) == RESTRICTED
    ]
    if level == PROHIBITED and raw.get('speed') == PROHIBITED:
        out.append('speed')
    out += [words(activity) for activity in UNCODED if raw.get(activity) == level]
    return out


def reaching(path, unit):
    """The site components of a geojsonseq whose geometry reaches the unit."""
    box = ogr.CreateGeometryFromWkt('POLYGON(({0} {1},{2} {1},{2} {3},{0} {3},{0} {1}))'.format(*unit.bounds))
    out = []
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.lstrip('\x1e').strip()
            if not line:
                continue
            feature = json.loads(line)
            geom = ogr.CreateGeometryFromJson(json.dumps(feature['geometry']))
            if geom is not None and geom.Intersects(box):
                out.append(feature)
    return out


def polygons(geometry):
    """A Polygon's or MultiPolygon's polygons as lists of rings."""
    if geometry['type'] == 'Polygon':
        return [geometry['coordinates']]
    if geometry['type'] == 'MultiPolygon':
        return geometry['coordinates']
    return []


def ncname(text):
    """A gml:id from free text: XML names allow letters, digits, '_', '-' and '.'."""
    return re.sub(r'[^\w.-]', '_', text)


def pos_list(ring):
    closed = ring if ring[0] == ring[-1] else [*ring, ring[0]]
    return ' '.join(f'{round(lat, DECIMALS)} {round(lon, DECIMALS)}' for lon, lat in closed)


def element(name, value):
    return f'<S122:{name}>{escape(str(value))}</S122:{name}>'


def enumeration(name, code):
    return f'<S122:{name} code="{code}">{escape(LABELS[name][code])}</S122:{name}>'


def feature_name(name):
    return f'<S122:featureName>{element("language", LANGUAGE)}{element("name", name)}</S122:featureName>'


def text_content(headline, text, url=None):
    parts = [enumeration('categoryOfText', ABSTRACT)]
    if headline or text:
        info = ''.join([element('headline', headline) if headline else '', element('text', text) if text else ''])
        parts.append(f'<S122:information>{info}</S122:information>')
    if url:
        parts.append(f'<S122:onlineResource>{element("linkage", url)}</S122:onlineResource>')
    return f'<S122:textContent>{"".join(parts)}</S122:textContent>'


def surface(gml_id, rings):
    exterior, *interiors = rings
    boundaries = [
        f'<gml:exterior><gml:LinearRing><gml:posList>{pos_list(exterior)}</gml:posList></gml:LinearRing></gml:exterior>'
    ]
    boundaries += [
        f'<gml:interior><gml:LinearRing><gml:posList>{pos_list(ring)}</gml:posList></gml:LinearRing></gml:interior>'
        for ring in interiors
        if len(ring) >= 3
    ]
    return (
        f'<S122:geometry><S100:surfaceProperty><S100:Surface gml:id={quoteattr(gml_id)} srsName="{SRS}">'
        f'<gml:patches><gml:PolygonPatch>{"".join(boundaries)}</gml:PolygonPatch></gml:patches>'
        '</S100:Surface></S100:surfaceProperty></S122:geometry>'
    )


def protected_area(feature, part, rings):
    p = feature['properties']
    ident = ncname(f'MPA.{feature["id"]}' + (f'.{part}' if part else ''))
    parts = []
    if p.get('name'):
        parts.append(feature_name(p['name']))
    # S-100's country is an ISO 3166 code; Navigator gives the country's name, so it is left out.
    parts.append(f'<S122:sourceIndication>{element("source", SOURCE)}</S122:sourceIndication>')
    summary = ' '.join(x for x in (p.get('summary'), p.get('season') and f'Season: {p["season"]}') if x)
    if summary:
        parts.append(text_content(None, summary))
    parts += [text_content(None, None, url) for url in p.get('sourceUrls', [])]
    raw = p.get('raw') or {}
    for headline, level in (('Prohibited activities', PROHIBITED), ('Restricted activities', RESTRICTED)):
        listed = uncoded(raw, level)
        if listed:
            parts.append(text_content(headline, ', '.join(listed).capitalize() + '.'))
    if p.get('authority'):
        parts.append(text_content('Managing authority', p['authority']))
    iucn = IUCN.get(p.get('iucnCat', ''))
    if iucn:
        parts.append(enumeration('categoryOfMarineProtectedArea', iucn))
    parts += [enumeration('restriction', code) for code in restrictions(raw)]
    if p.get('designation'):
        parts.append(f'<S122:designation>{element("text", p["designation"])}</S122:designation>')
    parts.append(surface(f'{ident}.S', rings))
    body = ''.join(parts)
    return f'<S122:MarineProtectedArea gml:id={quoteattr(ident)}>{body}</S122:MarineProtectedArea>'


def data_coverage(unit):
    minlon, minlat, maxlon, maxlat = unit.bounds
    ring = [(minlon, minlat), (maxlon, minlat), (maxlon, maxlat), (minlon, maxlat), (minlon, minlat)]
    return (
        '<S122:DataCoverage gml:id="DC">'
        + element('maximumDisplayScale', SCALES[2])
        + element('minimumDisplayScale', SCALES[0])
        + surface('DC.S', [ring])
        + '</S122:DataCoverage>'
    )


def dataset(features, unit, attribution, today):
    minlon, minlat, maxlon, maxlat = unit.bounds
    members = [data_coverage(unit)]
    for feature in features:
        for part, rings in enumerate(polygons(feature['geometry'])):
            if rings and len(rings[0]) >= 4:
                members.append(protected_area(feature, part, rings))
                lons, lats = zip(*rings[0], strict=False)
                minlon, minlat = min(minlon, *lons), min(minlat, *lats)
                maxlon, maxlat = max(maxlon, *lons), max(maxlat, *lats)
    namespaces = ' '.join(f'xmlns:{prefix}="{uri}"' for prefix, uri in NS.items())
    identification = ''.join(
        f'<S100:{name}>{escape(str(value))}</S100:{name}>'
        for name, value in (
            ('encodingSpecification', 'S-100 Part 10b'),
            ('encodingSpecificationEdition', '1.0'),
            ('productIdentifier', PRODUCT),
            ('productEdition', EDITION),
            ('applicationProfile', '1'),
            ('datasetFileIdentifier', dataset_name(unit)),
            ('datasetTitle', f'Open Data Charts marine protected areas {unit.id} (not for navigation)'),
            ('datasetReferenceDate', today),
            ('datasetLanguage', 'eng'),
            ('datasetAbstract', f'{s101.NOT_FOR_NAVIGATION} {attribution}'),
            ('datasetTopicCategory', 'oceans'),
            ('datasetPurpose', 'base'),
            ('updateNumber', 0),
        )
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<S122:Dataset {namespaces} gml:id={quoteattr(ncname("ODC." + unit.id))}>'
        f'<gml:boundedBy><gml:Envelope srsName="{SRS}">'
        f'<gml:lowerCorner>{round(minlat, DECIMALS)} {round(minlon, DECIMALS)}</gml:lowerCorner>'
        f'<gml:upperCorner>{round(maxlat, DECIMALS)} {round(maxlon, DECIMALS)}</gml:upperCorner>'
        '</gml:Envelope></gml:boundedBy>'
        f'<S100:DatasetIdentificationInformation>{identification}</S100:DatasetIdentificationInformation>'
        f'<S122:members>{"".join(members)}</S122:members>'
        '</S122:Dataset>\n'
    )


def write_unit(sites_path, out, unit, attribution, today=None):
    """Writes the unit's S-122 zip; returns how many sites reach it."""
    features = sorted(reaching(sites_path, unit), key=lambda f: f['id'])
    if not features:
        return 0
    text = dataset(features, unit, attribution, today or datetime.now(UTC).strftime('%Y-%m-%d'))
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo(dataset_name(unit), date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        archive.writestr(info, text.encode('utf-8'))
    return len(features)


def main():
    sites_path, out_dir, unit_id, version, attribution = sys.argv[1:6]
    out = os.path.join(out_dir, asset_name(unit_id, version))
    count = write_unit(sites_path, out, Unit.parse(unit_id), attribution)
    print(f'{unit_id}: {count} S-122 marine protected areas' if count else f'{unit_id}: no S-122 dataset')


if __name__ == '__main__':
    main()
