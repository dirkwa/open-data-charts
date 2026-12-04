import json

from osgeo import ogr

from odc import osm, sources

BOUNDS = (0.0, 0.0, 0.1, 0.1)


def write_land(path, wkt):
    ds = ogr.GetDriverByName('GPKG').CreateDataSource(str(path))
    layer = ds.CreateLayer('land', geom_type=ogr.wkbPolygon)
    feature = ogr.Feature(layer.GetLayerDefn())
    feature.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
    layer.CreateFeature(feature)
    ds = None


def building(lon, lat, **tags):
    d = 0.00005
    ring = [[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]
    return {
        'type': 'Feature',
        'id': 'a2',
        'properties': {'building': 'yes', **tags},
        'geometry': {'type': 'Polygon', 'coordinates': [ring]},
    }


def test_only_buildings_near_the_sea_are_kept(tmp_path):
    # Land east of 0.05; the sea west of it.
    write_land(tmp_path / 'land.gpkg', 'POLYGON((0.05 0,0.1 0,0.1 0.1,0.05 0.1,0.05 0))')
    near = sources.near_sea(str(tmp_path / 'land.gpkg'), BOUNDS)
    pier = {
        'type': 'Feature',
        'id': 'w1',
        'properties': {'man_made': 'pier'},
        'geometry': {'type': 'LineString', 'coordinates': [[0.09, 0.05], [0.095, 0.05]]},
    }
    features = [
        building(0.0515, 0.05, name='coast'),
        building(0.09, 0.05, name='inland'),
        building(0.09, 0.06, name='inland pier', man_made='pier'),
        building(0.5, 0.05, name='outside'),
        pier,
    ]
    src = tmp_path / 'in.geojsonseq'
    src.write_text(''.join(json.dumps(f) + '\n' for f in features))
    kept, dropped = osm.drop_inland_buildings(
        str(src), str(tmp_path / 'out.geojsonseq'), near, BOUNDS, sources.NEAR_SEA_STEP
    )
    out = [json.loads(line) for line in (tmp_path / 'out.geojsonseq').read_text().splitlines()]
    assert (kept, dropped) == (3, 2)
    assert [f['properties'].get('name') for f in out] == ['coast', 'inland pier', None]


def test_the_sea_mask_reaches_further_than_the_builder_keeps_buildings(tmp_path):
    write_land(tmp_path / 'land.gpkg', 'POLYGON((0.05 0,0.1 0,0.1 0.1,0.05 0.1,0.05 0))')
    near = sources.near_sea(str(tmp_path / 'land.gpkg'), BOUNDS)
    row = 50
    inland_reach = 0.0015
    col = int((0.05 + inland_reach) / sources.NEAR_SEA_STEP)
    assert near[row, col]


def test_a_building_reaching_a_near_cell_is_kept(tmp_path):
    write_land(tmp_path / 'land.gpkg', 'POLYGON((0.05 0,0.1 0,0.1 0.1,0.05 0.1,0.05 0))')
    near = sources.near_sea(str(tmp_path / 'land.gpkg'), BOUNDS)
    d = 0.00005
    # Most of the building lies by the coast; a small far part moves its bbox centre inland.
    feature = {
        'type': 'Feature',
        'id': 'a4',
        'properties': {'building': 'yes'},
        'geometry': {
            'type': 'MultiPolygon',
            'coordinates': [
                [[[0.0505, 0.05], [0.0515, 0.05], [0.0515, 0.051], [0.0505, 0.051], [0.0505, 0.05]]],
                [[[0.0698, 0.05], [0.0698 + d, 0.05], [0.0698 + d, 0.05 + d], [0.0698, 0.05 + d], [0.0698, 0.05]]],
            ],
        },
    }
    src = tmp_path / 'in.geojsonseq'
    src.write_text(json.dumps(feature) + '\n')
    kept, dropped = osm.drop_inland_buildings(
        str(src), str(tmp_path / 'out.geojsonseq'), near, BOUNDS, sources.NEAR_SEA_STEP
    )
    assert (kept, dropped) == (1, 0)


def test_an_inlet_narrower_than_a_cell_seeds_the_mask(tmp_path):
    # Land east of 0.02, cut by an inlet 0.0004 wide that falls between cell centres.
    write_land(
        tmp_path / 'land.gpkg',
        'MULTIPOLYGON(((0.02 0,0.1 0,0.1 0.0498,0.02 0.0498,0.02 0)),'
        '((0.02 0.0502,0.1 0.0502,0.1 0.1,0.02 0.1,0.02 0.0502)))',
    )
    near = sources.near_sea(str(tmp_path / 'land.gpkg'), BOUNDS)
    row = int((BOUNDS[3] - 0.0503) / sources.NEAR_SEA_STEP)
    col = int(0.08 / sources.NEAR_SEA_STEP)
    assert near[row, col]


def test_an_osm_fetch_fetches_land_first_when_it_is_missing(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(sources, 'FETCHERS', {n: (lambda r, o, n=n: calls.append(n)) for n in ('land', 'osm')})
    region = tmp_path / 'region.json'
    region.write_text('{}')
    monkeypatch.setattr('sys.argv', ['sources', str(region), str(tmp_path / 'out'), 'osm'])
    sources.main()
    assert calls == ['land', 'osm']
    calls.clear()
    (tmp_path / 'out' / 'land.gpkg').write_text('')
    sources.main()
    assert calls == ['osm']
    calls.clear()
    monkeypatch.setattr('sys.argv', ['sources', str(region), str(tmp_path / 'out'), 'osm', 'land'])
    sources.main()
    assert calls == ['land', 'osm']


def osm_xml(path, *objects):
    path.write_text(f'<?xml version="1.0"?><osm version="0.6">{"".join(objects)}</osm>')
    return str(path)


def node(i, version, lat, lon=1.0):
    return f'<node id="{i}" version="{version}" timestamp="2026-0{version}-01T00:00:00Z" lat="{lat}" lon="{lon}"/>'


def test_extracts_holding_different_versions_of_a_node_merge_into_its_newest(tmp_path):
    lake = (
        '<way id="10" version="1" timestamp="2026-01-01T00:00:00Z">'
        '<nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/><tag k="natural" v="water"/></way>'
    )
    older = osm_xml(tmp_path / 'a.osm', node(1, 1, 50.0), node(2, 1, 50.0, 1.1), node(3, 1, 50.1, 1.1), lake)
    newer = osm_xml(tmp_path / 'b.osm', node(1, 2, 50.001), node(2, 1, 50.0, 1.1), node(3, 1, 50.1, 1.1))
    extract = str(tmp_path / 'extract.osm.pbf')
    sources.merge_extracts([older, newer], extract, str(tmp_path))
    target = str(tmp_path / 'water.geojsonseq')
    sources.export_filtered(extract, osm.WATER_FILTER, target, str(tmp_path), areas_only=True)
    [lake] = [json.loads(line) for line in open(target)]
    assert lake['geometry']['coordinates'][0][0][0] == [1.0, 50.001]


def test_a_closed_way_of_an_area_seamark_type_is_an_area_and_a_closed_cable_a_line():
    assert osm.is_area({'seamark:type': 'separation_zone'}, False)
    assert osm.is_area({'seamark:type': 'production_area'}, False)
    assert not osm.is_area({'seamark:type': 'cable_submarine'}, False)
    assert osm.is_area({'man_made': 'bridge'}, False)
    assert osm.is_area({'landuse': 'aquaculture'}, False)
    assert osm.is_area({'waterway': 'dam'}, False)


def test_power_lines_are_kept_only_where_they_may_cross_water(tmp_path):
    write_land(tmp_path / 'land.gpkg', 'POLYGON((0.05 0,0.1 0,0.1 0.1,0.05 0.1,0.05 0))')
    near = sources.near_sea(str(tmp_path / 'land.gpkg'), BOUNDS)
    lake = {
        'type': 'Feature',
        'id': 'a4',
        'properties': {'natural': 'water'},
        'geometry': {'type': 'Polygon', 'coordinates': [[[0.08, 0.02], [0.085, 0.02], [0.085, 0.025], [0.08, 0.02]]]},
    }
    (tmp_path / 'water.geojsonseq').write_text(json.dumps(lake) + '\n')

    def power(name, *coords):
        return {
            'type': 'Feature',
            'id': 'w9',
            'properties': {'power': 'line', 'name': name},
            'geometry': {'type': 'LineString', 'coordinates': [list(c) for c in coords]},
        }

    features = [
        power('coast', (0.049, 0.05), (0.06, 0.05)),
        power('lake', (0.078, 0.022), (0.09, 0.022)),
        power('inland', (0.08, 0.08), (0.09, 0.09)),
    ]
    src = tmp_path / 'in.geojsonseq'
    src.write_text(''.join(json.dumps(f) + '\n' for f in features))
    water = osm.water_boxes(str(tmp_path / 'water.geojsonseq'))
    kept, dropped = osm.drop_inland_buildings(
        str(src), str(tmp_path / 'out.geojsonseq'), near, BOUNDS, sources.NEAR_SEA_STEP, water
    )
    out = [json.loads(line)['properties']['name'] for line in (tmp_path / 'out.geojsonseq').read_text().splitlines()]
    assert (kept, dropped, out) == (2, 1, ['coast', 'lake'])


def test_weirs_and_dams_are_kept_only_where_they_may_meet_water(tmp_path):
    write_land(tmp_path / 'land.gpkg', 'POLYGON((0.05 0,0.1 0,0.1 0.1,0.05 0.1,0.05 0))')
    near = sources.near_sea(str(tmp_path / 'land.gpkg'), BOUNDS)
    lake = {
        'type': 'Feature',
        'id': 'a4',
        'properties': {'natural': 'water'},
        'geometry': {'type': 'Polygon', 'coordinates': [[[0.08, 0.02], [0.085, 0.02], [0.085, 0.025], [0.08, 0.02]]]},
    }
    (tmp_path / 'water.geojsonseq').write_text(json.dumps(lake) + '\n')

    def structure(kind, name, lon, lat):
        return {
            'type': 'Feature',
            'id': 'n9',
            'properties': {'waterway': kind, 'name': name},
            'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
        }

    features = [
        structure('lock_gate', 'coast', 0.0505, 0.05),
        structure('weir', 'lake', 0.082, 0.021),
        structure('dam', 'stream', 0.09, 0.09),
        # Beside the lake's mapped edge, within the builder's reach.
        structure('lock_gate', 'lake edge', 0.0851, 0.0251),
    ]
    src = tmp_path / 'in.geojsonseq'
    src.write_text(''.join(json.dumps(f) + '\n' for f in features))
    water = osm.water_boxes(str(tmp_path / 'water.geojsonseq'))
    kept, dropped = osm.drop_inland_buildings(
        str(src), str(tmp_path / 'out.geojsonseq'), near, BOUNDS, sources.NEAR_SEA_STEP, water
    )
    out = [json.loads(line)['properties']['name'] for line in (tmp_path / 'out.geojsonseq').read_text().splitlines()]
    assert (kept, dropped, out) == (3, 1, ['coast', 'lake', 'lake edge'])
