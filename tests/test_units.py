import copy
import json
import math
import pathlib
import re

import numpy as np
import pytest

pytest.importorskip('osgeo')

from odc import build_unit, chart, ihm_lights, index, seamarks, units  # noqa: E402
from odc.grid import Unit  # noqa: E402

REGION = {'id': 'test', 'name': 'Test', 'bbox': [165.9, -22.6, 167.3, -21.95]}
A, B = Unit(492, 288), Unit(494, 288)


def point(lon, lat, **props):
    return {'type': 'Feature', 'properties': props, 'geometry': {'type': 'Point', 'coordinates': [lon, lat]}}


def versions_for(tmp_path, features):
    (tmp_path / 'wfs').mkdir(exist_ok=True)
    (tmp_path / 'wfs' / 'NS__layer.json').write_text(json.dumps({'type': 'FeatureCollection', 'features': features}))
    digests = units.Digests([A, B])
    units.add_feature_collection(digests, 'wfs', str(tmp_path / 'wfs' / 'NS__layer.json'))
    return digests.versions()


def test_a_changed_feature_changes_only_the_units_it_reaches(tmp_path):
    lon_a, lat_a = 166.2, -22.3
    lon_b, lat_b = 167.7, -22.3
    before = versions_for(tmp_path, [point(lon_a, lat_a, name='x'), point(lon_b, lat_b, name='y')])
    after = versions_for(tmp_path, [point(lon_a, lat_a, name='x'), point(lon_b, lat_b, name='z')])
    assert before[A.id] == after[A.id]
    assert before[B.id] != after[B.id]


def test_feature_order_does_not_change_versions(tmp_path):
    features = [point(166.2, -22.3, name='x'), point(166.3, -22.3, name='y')]
    assert versions_for(tmp_path, features) == versions_for(tmp_path, features[::-1])


def test_plan_builds_only_new_versions():
    versions = {A.id: 'aaaa', B.id: 'bbbb'}
    old = {
        'units': [
            {'id': A.id, 'region': 'test', 'version': 'aaaa'},
            {'id': 'z9-1-1', 'region': 'test', 'version': 'cccc'},
        ]
    }
    result = units.plan(REGION, [A, B], versions, old, batch=1)
    assert result['build'] == [B.id]
    assert result['kept'] == [A.id]
    assert result['removed'] == ['z9-1-1']
    assert result['batches'] == [{'index': 0, 'units': [B.id]}]


def test_unchanged_index_keeps_generated_time():
    old_unit = {'id': A.id, 'region': 'test', 'version': 'aaaa', 'url': f'https://x/{A.id}.aaaa.mbtiles'}
    plan = {'versions': {A.id: 'aaaa'}, 'kept': [A.id]}
    first, _ = index.build_index(REGION, plan, '/nonexistent', {'units': [old_unit], 'regions': []}, '2026-11-16')
    second, changed = index.build_index(REGION, plan, '/nonexistent', first, '2026-11-17')
    assert not changed
    assert second['generated'] == first['generated']


def test_the_slim_index_leaves_out_the_s100_lists_the_region_files_keep(tmp_path):
    zip_ = {'url': 'https://x/u.s102.zip', 'size': 1, 'sha256': 'f' * 64, 'verticalDatum': 23}
    a = {'id': A.id, 'region': 'test', 'version': 'aaaa', 's102Tiles': {**zip_, 'surfaces': [{'dataset': 'd'}]}}
    b = {'id': B.id, 'region': 'other', 'version': 'bbbb'}
    full = copy.deepcopy([a, b])  # fails the test if write_index changes its input
    regions = [{'id': 'test'}, {'id': 'other'}, {'id': 'empty'}]
    index.write_index(str(tmp_path), {'schemaVersion': 1, 'regions': regions, 'units': [a, b]})
    slim = json.loads((tmp_path / 'open-data-index-slim.json').read_text())
    assert slim['units'] == [{**full[0], 's102Tiles': zip_}, full[1]]
    for region, expected in (('test', [full[0]]), ('other', [full[1]]), ('empty', [])):
        assert json.loads((tmp_path / 'open-data-index' / f'{region}.json').read_text())['units'] == expected


def test_the_slim_schema_is_the_index_schema_without_the_s100_lists(tmp_path):
    full = index.load(index.SCHEMA)
    index.write_index(str(tmp_path), {'schemaVersion': 1, 'regions': [], 'units': []})
    assert json.loads((tmp_path / 'open-data-index.schema.json').read_text()) == full
    slim = json.loads((tmp_path / 'open-data-index-slim.schema.json').read_text())
    for key, lists in index.S100_LISTS.items():
        zip_ = full['$defs']['unit']['properties'][key]
        assert lists in zip_['required'] and lists in zip_['properties']
        zip_['required'].remove(lists)
        del zip_['properties'][lists]
    assert slim['$defs'] == full['$defs']
    assert slim['properties'] == full['properties'] and slim['required'] == full['required']


def test_replaced_assets_are_deleted_14_days_after_the_served_index_dropped_them():
    old = {'units': [{'region': 'test', 'url': 'https://x/u.old.mbtiles'}]}
    new = {'units': [{'region': 'test', 'url': 'https://x/u.new.mbtiles'}]}
    released = {'u.old.mbtiles', 'u.new.mbtiles'}
    retired, delete = index.retire(old, new, {}, '2026-11-01T23:59:00+00:00', 'test', released)
    assert retired == {'u.old.mbtiles': {'region': 'test', 'since': None}} and delete == []
    retired, delete = index.retire(new, new, retired, '2026-11-08T12:00:00+00:00', 'test', released)
    assert retired['u.old.mbtiles']['since'] == '2026-11-08T12:00:00+00:00' and delete == []
    retired, delete = index.retire(new, new, retired, '2026-11-22T11:59:00+00:00', 'test', released)
    assert delete == []
    retired, delete = index.retire(new, new, retired, '2026-11-22T12:00:00+00:00', 'test', released)
    assert delete == ['u.old.mbtiles']
    assert 'u.old.mbtiles' in retired  # until the release no longer holds it


def test_a_retired_asset_leaves_the_ledger_once_deleted():
    retired = {
        'u.old.mbtiles': {'region': 'test', 'since': '2026-11-01T00:00:00+00:00'},
        'v.old.mbtiles': {'region': 'other', 'since': '2026-11-01T00:00:00+00:00'},
    }
    new = {'units': []}
    retired, delete = index.retire(new, new, retired, '2026-12-01T00:00:00+00:00', 'test', set())
    assert list(retired) == ['v.old.mbtiles'] and delete == []


def write_land(path, polygons):
    from osgeo import ogr

    ds = ogr.GetDriverByName('GPKG').CreateDataSource(str(path))
    layer = ds.CreateLayer('land', geom_type=ogr.wkbPolygon)
    for wkt in polygons:
        feature = ogr.Feature(layer.GetLayerDefn())
        feature.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
        layer.CreateFeature(feature)
    ds = None


def box_wkt(minlon, minlat, maxlon, maxlat):
    return f'POLYGON(({minlon} {minlat},{maxlon} {minlat},{maxlon} {maxlat},{minlon} {maxlat},{minlon} {minlat}))'


def test_units_without_land_or_model_are_left_out(tmp_path):
    island = A.bounds[0] + 0.1, A.bounds[1] + 0.1
    write_land(tmp_path / 'land.gpkg', [box_wkt(*island, island[0] + 0.01, island[1] + 0.01)])
    region = {'id': 'test', 'name': 'Test', 'bbox': [A.bounds[0] + 0.01, -22.5, 167.9, -22.0]}
    found = {u.id for u in units.discover(region, str(tmp_path))}
    assert found == {A.id}


def test_a_unit_all_land_but_a_lake_s_model_reaches_is_a_unit_and_one_a_sea_model_reaches_is_not(tmp_path):
    (tmp_path / 'dem').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(A.bounds[0] - 1, A.bounds[1] - 1, B.bounds[2] + 1, B.bounds[3] + 1)])
    write_grid(tmp_path / 'dem' / 'vanern_-23_+166.tif', A.bounds[0] + 0.1, A.bounds[3] - 0.1, 0.01, 10)
    write_grid(tmp_path / 'dem' / 'emodnet_b.tif', B.bounds[0] + 0.1, B.bounds[3] - 0.1, 0.01, 10)
    region = {'id': 'test', 'name': 'Test', 'bbox': [A.bounds[0] + 0.01, A.bounds[1] + 0.01, B.bounds[2] - 0.01, -22.0]}
    found = {u.id for u in units.discover(region, str(tmp_path))}
    assert found == {A.id}


def test_attribution_names_each_region_source_once():
    from odc import attribution

    text = attribution.merge([attribution.compose(['DEM A', 'Local']), attribution.compose(['DEM B', 'Local'])])
    assert text.count('Local') == 1 and 'DEM A' in text and 'DEM B' in text
    assert text.count('OpenStreetMap') == 1 and text.startswith('Shom')


def test_only_regions_built_from_shom_data_credit_shom():
    from odc import attribution

    emodnet = attribution.of_region({'sources': ['emodnet-dtm', 'osm'], 'attribution': ['EMODnet']})
    shom = attribution.of_region({'sources': ['shom-wfs', 'osm'], 'attribution': ['Model']})
    assert emodnet.startswith('EMODnet') and 'Shom' not in emodnet
    assert attribution.merge([emodnet]) == emodnet
    assert attribution.merge([emodnet, shom]).startswith('Shom') and 'EMODnet' in attribution.merge([emodnet, shom])


def test_a_retained_region_keeps_its_published_attribution():
    old_region = {'id': 'other', 'name': 'Other', 'bbox': [0, 0, 1, 1], 'attribution': 'Shom; Old model'}
    plan = {'versions': {}, 'kept': []}
    built, _ = index.build_index(REGION, plan, '/nonexistent', {'units': [], 'regions': [old_region]}, '2026-11-17')
    assert 'Old model' in built['attribution']


def write_grid(path, minlon, maxlat, step, size):
    from osgeo import gdal

    grid = gdal.GetDriverByName('GTiff').Create(str(path), size, size, 1, gdal.GDT_Float32)
    grid.SetGeoTransform((minlon, step, 0.0, maxlat, 0.0, -step))
    grid.GetRasterBand(1).Fill(-10.0)
    grid = None


def test_a_new_model_grid_changes_every_unit_through_the_mosaic(tmp_path):
    (tmp_path / 'dem').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    mirror_index = {'surveys': {}}
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    before = units.unit_versions([A, B], str(tmp_path), mirror_index, 'b', 'x')
    write_grid(tmp_path / 'dem' / 'emodnet_b.tif', B.bounds[0], B.bounds[3], 0.001, 50)
    after = units.unit_versions([A, B], str(tmp_path), mirror_index, 'b', 'x')
    assert before[A.id] != after[A.id]


def test_a_distant_relief_tile_of_another_spacing_changes_every_unit_through_the_mosaic(tmp_path):
    (tmp_path / 'relief').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    mirror_index = {'surveys': {}}
    write_grid(tmp_path / 'relief' / 'a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    before = units.unit_versions([A], str(tmp_path), mirror_index, 'b', 'x')
    write_grid(tmp_path / 'relief' / 'far.tif', 170.0, -20.0, 0.002, 50)
    after = units.unit_versions([A], str(tmp_path), mirror_index, 'b', 'x')
    assert before[A.id] != after[A.id]


def test_dem_grids_skip_an_unfinished_download(tmp_path):
    from odc import sources

    (tmp_path / 'dem').mkdir()
    for name in ('emodnet_+53_+004.tif', 'emodnet_+53_+006.tif.wcs', 'shom.asc'):
        (tmp_path / 'dem' / name).write_text('')
    found = [p.rsplit('/', 1)[1] for p in sources.dem_grids(str(tmp_path))]
    assert found == ['emodnet_+53_+004.tif', 'shom.asc']


def test_renaming_a_distant_grid_keeps_other_units(tmp_path):
    (tmp_path / 'dem').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    write_grid(tmp_path / 'dem' / 'emodnet_b.tif', B.bounds[0], B.bounds[3], 0.01, 50)
    before = units.unit_versions([A, B], str(tmp_path), {'surveys': {}}, 'b', 'x')
    (tmp_path / 'dem' / 'emodnet_b.tif').rename(tmp_path / 'dem' / 'emodnet_c.tif')
    after = units.unit_versions([A, B], str(tmp_path), {'surveys': {}}, 'b', 'x')
    assert before[A.id] == after[A.id]


def test_a_change_in_the_dem_fill_margin_changes_the_unit(tmp_path):
    from osgeo import gdal

    (tmp_path / 'dem').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    grid_path = tmp_path / 'dem' / 'emodnet_a.tif'
    box = A.build_box.bbox
    step = 0.001
    write_grid(grid_path, box[0] - 0.05, box[3] + 0.05, step, 1000)
    before = units.unit_versions([A], str(tmp_path), {'surveys': {}}, 'b', 'x')
    grid = gdal.Open(str(grid_path), gdal.GA_Update)
    # A pixel 0.005 deg west of the build box: inside the fill margin.
    col = int((0.05 - 0.005) / step)
    row = int((0.05 + 0.1) / step)
    grid.GetRasterBand(1).WriteArray(np.full((1, 1), -3.0, dtype=np.float32), col, row)
    grid = None
    after = units.unit_versions([A], str(tmp_path), {'surveys': {}}, 'b', 'x')
    assert before[A.id] != after[A.id]


def reef(lon, lat, cls='Reef Crest'):
    ring = [[lon, lat], [lon + 0.001, lat], [lon + 0.001, lat + 0.001], [lon, lat]]
    return json.dumps(
        {'type': 'Feature', 'properties': {'class_name': cls}, 'geometry': {'type': 'Polygon', 'coordinates': [ring]}}
    )


def aca_versions(tmp_path, squares):
    aca = tmp_path / 'aca'
    aca.mkdir(exist_ok=True)
    for old in aca.iterdir():
        old.unlink()
    for name, lines in squares.items():
        (aca / name).write_text(''.join(line + '\n' for line in lines))
    digests = units.Digests([A, B])
    units.add_aca(digests, sorted(str(p) for p in aca.iterdir()))
    return digests.versions()


def test_a_reef_seen_from_two_squares_counts_once(tmp_path):
    crest = reef(166.2, -22.3)
    before = aca_versions(tmp_path, {'reefs_-23_+166.geojsonseq': [crest]})
    assert (
        aca_versions(tmp_path, {'reefs_-23_+166.geojsonseq': [crest], 'reefs_-23_+165.geojsonseq': [crest]}) == before
    )
    changed = aca_versions(tmp_path, {'reefs_-23_+166.geojsonseq': [reef(166.2, -22.3, 'Inner Reef Flat')]})
    assert changed[A.id] != before[A.id]


def test_surveys_are_fetched_from_their_release():
    def entry(asset, **release):
        return {'bbox': [166.0, -22.5, 166.1, -22.4], 'reduced': {'asset': asset, **release}}

    mirror_index = {
        'surveys': {
            'S1': entry('S1.b0.npz', release='mirror-b'),
            'S2': entry('S2.c0.npz'),
            'S3': {**entry('S3.d0.npz', release='mirror-d'), 'bbox': [10.0, 40.0, 10.1, 40.1]},
        }
    }
    assert units.surveys_for(mirror_index, [A.id]) == ['mirror S2.c0.npz', 'mirror-b S1.b0.npz']


def square_versions(tmp_path, east):
    """Versions with one satellite square ending at longitude east, beside A's build box."""
    from osgeo import gdal

    minlon, minlat, maxlon, maxlat = A.build_box.bbox
    path = str(tmp_path / f'depth_{east}.tif')
    ds = gdal.GetDriverByName('GTiff').Create(path, 10, 10, 1, gdal.GDT_Byte)
    ds.SetGeoTransform((east - 0.1, 0.01, 0, maxlat, 0, -0.01))
    ds.GetRasterBand(1).WriteArray(np.full((10, 10), 3, np.uint8))
    ds = None
    digests = units.Digests([A, B])
    units.add_squares(digests, 'aca-depth', [path])
    return digests.versions()


def test_a_square_only_touching_the_build_box_does_not_reach_the_unit(tmp_path):
    minlon = A.build_box.bbox[0]
    none = units.Digests([A, B]).versions()
    assert square_versions(tmp_path, minlon)[A.id] == none[A.id]
    assert square_versions(tmp_path, minlon + 0.05)[A.id] != none[A.id]


def test_a_square_at_the_antimeridian_reaches_the_unit_beside_it(tmp_path):
    from osgeo import gdal

    from odc.grid import unit_at

    unit = unit_at(-179.95, -16.5)
    path = str(tmp_path / 'depth_-17_-180.tif')
    ds = gdal.GetDriverByName('GTiff').Create(path, 10, 10, 1, gdal.GDT_Byte)
    ds.SetGeoTransform((-180.0, 0.1, 0, -16.0, 0, -0.1))
    ds.GetRasterBand(1).WriteArray(np.full((10, 10), 3, np.uint8))
    ds = None
    digests = units.Digests([unit])
    units.add_squares(digests, 'aca-depth', [path])
    assert digests.parts[unit.id]


def test_with_seamarks_a_shom_aid_a_mile_past_the_build_box_reaches_the_unit_and_a_wreck_does_not(tmp_path):
    (tmp_path / 'dem').mkdir()
    (tmp_path / 'wfs').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    # An OSM aid anywhere in the region makes the Shom aids near the box count.
    far_buoy = {
        'type': 'Feature',
        'properties': {'seamark:type': 'buoy_lateral'},
        'geometry': {'type': 'Point', 'coordinates': [0, 0]},
    }
    (tmp_path / 'seamarks.geojsonseq').write_text(json.dumps(far_buoy) + '\n')
    box = A.build_box.bbox
    lon, lat = box[0] - 0.01, (box[1] + box[3]) / 2  # about 1 km west, at 22 degrees south

    def versions(layer, name):
        feature = {
            'type': 'Feature',
            'properties': {'objnam': name},
            'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
        }
        path = tmp_path / 'wfs' / f'NS__{layer}.json'
        path.write_text(json.dumps({'type': 'FeatureCollection', 'features': [feature]}))
        out = units.unit_versions([A], str(tmp_path), {'surveys': {}}, 'b', 'x')[A.id]
        path.unlink()
        return out

    assert versions('boylat', 'one') != versions('boylat', 'two')
    assert versions('wrecks', 'one') == versions('wrecks', 'two')


def test_with_emodnet_an_osm_light_or_farm_within_its_give_way_radius_past_the_build_box_reaches_the_unit(tmp_path):
    (tmp_path / 'dem').mkdir()
    (tmp_path / 'human-activities').mkdir()
    (tmp_path / 'human-activities' / 'lighthouses.json').write_text('{"type": "FeatureCollection", "features": []}')
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    box = A.build_box.bbox
    lat = (box[1] + box[3]) / 2

    def versions(kind, name, metres_west=300):
        lon = box[0] - metres_west / (111_320 * math.cos(math.radians(lat)))
        tags = {'seamark:type': kind, 'seamark:name': name}
        if kind == 'light_major':
            tags['seamark:light:colour'] = 'white'
        feature = {
            'type': 'Feature',
            'id': 'n1',
            'properties': tags,
            'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
        }
        (tmp_path / 'seamarks.geojsonseq').write_text(json.dumps(feature) + '\n')
        return units.unit_versions([A], str(tmp_path), {'surveys': {}}, 'b', 'x')[A.id]

    assert versions('light_major', 'one') != versions('light_major', 'two')
    assert versions('wreck', 'one') == versions('wreck', 'two')
    assert versions('marine_farm', 'one', 200) != versions('marine_farm', 'two', 200)
    assert versions('marine_farm', 'one', 400) == versions('marine_farm', 'two', 400)
    assert versions('light_major', 'one', 400) != versions('light_major', 'two', 400)


def test_a_listed_light_reaches_the_units_whose_osm_or_emodnet_lights_it_decides(tmp_path):
    (tmp_path / 'dem').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    box = A.build_box.bbox
    lat = (box[1] + box[3]) / 2

    def versions(objl, name, metres_west):
        lon = box[0] - metres_west / (111_320 * math.cos(math.radians(lat)))
        feature = point(lon, lat, OBJL=objl, OBJNAM=name)
        (tmp_path / 'ihm-lights.geojsonseq').write_text(json.dumps(feature) + '\n')
        return units.unit_versions([A], str(tmp_path), {'surveys': {}}, 'b', 'x')[A.id]

    for objl in ('LIGHTS', ihm_lights.GONE):
        assert versions(objl, 'one', 50) != versions(objl, 'two', 50)
        assert versions(objl, 'one', 300) == versions(objl, 'two', 300)
    (tmp_path / 'human-activities').mkdir()
    (tmp_path / 'human-activities' / 'lighthouses.json').write_text('{"type": "FeatureCollection", "features": []}')
    assert versions('LIGHTS', 'one', 300) != versions('LIGHTS', 'two', 300)
    assert versions(ihm_lights.GONE, 'one', 300) == versions(ihm_lights.GONE, 'two', 300)


def test_a_dated_attribution_names_the_date_without_changing_versions(tmp_path):
    import json

    from odc import attribution

    region = {'id': 'r', 'sources': ['osm'], 'attribution': ['Model, obtained {model}']}
    (tmp_path / attribution.DATES_FILE).write_text(json.dumps({'model': '2026-11-19'}))
    text = attribution.of_region(region, attribution.dataset_dates(tmp_path))
    assert 'Model, obtained 2026-11-19' in text
    assert attribution.dataset_dates(tmp_path / 'none') == {}
    result = units.plan(REGION, [A], {A.id: 'v'}, None, attribution_text=text)
    assert result['attribution'] == text
    built, _ = index.build_index(REGION, {**result, 'versions': {}}, '/nonexistent', None, '2026-11-19')
    assert 'Model, obtained 2026-11-19' in built['attribution']


def test_a_later_acquisition_date_keeps_versions_and_updates_the_attribution(tmp_path):
    import json

    from odc import attribution

    (tmp_path / 'dem').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    region = {'id': 'r', 'sources': ['osm'], 'attribution': ['Model, obtained {model}']}
    texts = []
    for date in ('2026-11-19', '2026-12-01'):
        (tmp_path / attribution.DATES_FILE).write_text(json.dumps({'model': date}))
        hashed, dated = units.attribution_texts(region, str(tmp_path))
        texts.append(dated)
        versions = units.unit_versions([A, B], str(tmp_path), {'surveys': {}}, 'b', hashed)
        if date == '2026-11-19':
            first = versions
    assert versions == first
    published = {'units': [{'id': u, 'region': REGION['id'], 'version': v} for u, v in first.items()]}
    assert units.plan(REGION, [A, B], versions, published, attribution_text=texts[1])['build'] == []
    assert 'obtained 2026-11-19' in texts[0] and 'obtained 2026-12-01' in texts[1]


def test_a_chart_feature_past_the_antimeridian_reaches_the_easternmost_unit(tmp_path):
    from odc.grid import unit_at

    unit = unit_at(179.5, -36.5)
    area = {
        'type': 'Feature',
        'properties': {'DRVAL1': 3000},
        'geometry': {
            'type': 'Polygon',
            'coordinates': [[[179.9, -37], [181, -37], [181, -36], [179.9, -36], [179.9, -37]]],
        },
    }
    path = tmp_path / 'chart.json'
    path.write_text(json.dumps({'type': 'FeatureCollection', 'features': [area]}))
    digests = units.Digests([unit])
    units.add_feature_collection(digests, 'chart', str(path))
    assert digests.parts[unit.id]


def test_the_dem_mosaic_is_hashed_as_the_builder_builds_it(tmp_path):
    from osgeo import gdal

    from odc import run_unit, sources

    dem = tmp_path / 'dem'
    dem.mkdir()
    for name, step in (('emodnet_+38_-010.tif', 1 / 960), ('emodnethr_00_fine.tif', 1 / 3840)):
        size = round(0.25 / step)
        grid = gdal.GetDriverByName('GTiff').Create(str(dem / name), size, size, 1, gdal.GDT_Float32)
        grid.SetGeoTransform((-9.25, step, 0, 38.75, 0, -step))
        grid.GetRasterBand(1).SetNoDataValue(-9999)
        grid = None
    built = gdal.Open(run_unit.dem_mosaic(str(tmp_path), str(tmp_path / 'work')))
    reading = units.mosaic_reading(sources.dem_grids(str(tmp_path)), **sources.DEM_MOSAIC_OPTIONS)
    assert reading == (built.GetGeoTransform(), built.GetRasterBand(1).GetNoDataValue())
    assert reading[0][1] == pytest.approx(1 / 3840)


def test_a_resampled_hole_stays_a_hole_and_never_blends_into_the_depths(tmp_path):
    import numpy as np
    from osgeo import gdal

    from odc import build_unit, run_unit

    dem = tmp_path / 'dem'
    dem.mkdir()
    coarse = np.full((8, 8), -10.0, np.float32)
    coarse[:, :2] = build_unit.MODEL_HOLE
    coarse[0, 7] = -9999
    for name, step, heights in (
        ('emodnet_+38_-010.tif', 1 / 32, coarse),
        ('icgc_+38_-010.tif', 1 / 256, np.full((8, 8), -9999, np.float32)),
    ):
        grid = gdal.GetDriverByName('GTiff').Create(str(dem / name), *heights.shape, 1, gdal.GDT_Float32)
        grid.SetGeoTransform((-9.25, step, 0, 38.75, 0, -step))
        grid.GetRasterBand(1).SetNoDataValue(-9999)
        grid.GetRasterBand(1).WriteArray(heights)
        grid = None
    mosaic = gdal.Open(run_unit.dem_mosaic(str(tmp_path), str(tmp_path / 'work'))).ReadAsArray()
    known = (mosaic != -9999) & (mosaic != build_unit.MODEL_HOLE)
    assert (mosaic[:, :16] == build_unit.MODEL_HOLE).all()
    assert (mosaic[:, 16:] != build_unit.MODEL_HOLE).all()
    assert known.sum() > 0.7 * mosaic.size
    assert np.allclose(mosaic[known], -10.0)


def test_a_changed_dem_resampling_changes_every_unit(tmp_path, monkeypatch):
    from odc import sources

    (tmp_path / 'dem').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    before = units.unit_versions([A, B], str(tmp_path), {'surveys': {}}, 'b', 'x')
    monkeypatch.setattr(sources, 'DEM_MOSAIC_OPTIONS', {**sources.DEM_MOSAIC_OPTIONS, 'resampleAlg': 'bilinear'})
    after = units.unit_versions([A, B], str(tmp_path), {'surveys': {}}, 'b', 'x')
    assert before[A.id] != after[A.id] and before[B.id] != after[B.id]


def test_the_catalan_model_lies_on_top_of_emodnet_in_the_mosaic(tmp_path):
    from odc import sources

    (tmp_path / 'dem').mkdir()
    for name in ('icgc_+41_+002.tif', 'emodnet_+40_+002.tif'):
        (tmp_path / 'dem' / name).write_text('')
    found = [p.rsplit('/', 1)[1] for p in sources.dem_grids(str(tmp_path))]
    assert found == ['emodnet_+40_+002.tif', 'icgc_+41_+002.tif']


def test_ih_s_emodnet_dtms_lie_on_top_of_its_tagus_model_in_the_mosaic(tmp_path):
    from odc import sources

    (tmp_path / 'dem').mkdir()
    for name in ('emodnethr_12_590_HR_RioTejo.tif', 'ih_+38_-010.tif', 'emodnet_+38_-010.tif'):
        (tmp_path / 'dem' / name).write_text('')
    found = [p.rsplit('/', 1)[1] for p in sources.dem_grids(str(tmp_path))]
    assert found == ['emodnet_+38_-010.tif', 'ih_+38_-010.tif', 'emodnethr_12_590_HR_RioTejo.tif']


def test_a_safety_zone_beside_a_build_box_corner_versions_only_the_units_it_meets(tmp_path):
    from odc import human_activities

    west, _, _, north = A.build_box.bbox
    dlat = human_activities.SAFETY_ZONE_M / 111320
    dlon = dlat / math.cos(math.radians(north))
    path = tmp_path / 'platforms.json'

    def versions(offset, name):
        platform = point(west - offset * dlon, north + offset * dlat, name=name, category='Fixed steel')
        path.write_text(json.dumps({'type': 'FeatureCollection', 'features': [platform]}))
        digests = units.Digests([A])
        units.add_feature_collection(digests, 'human-activities', str(path), human_activities.grown_for(str(path)))
        return digests.versions()[A.id]

    # 0.9 zone radii off on each axis: the zone's bbox meets the box's corner, the zone does not.
    assert versions(0.9, 'x') == versions(0.9, 'y')
    assert versions(0.5, 'x') != versions(0.5, 'y')


def test_with_seamarks_a_chart_aid_a_mile_past_the_build_box_reaches_the_unit(tmp_path):
    (tmp_path / 'dem').mkdir()
    (tmp_path / 'chart').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    # An OSM aid anywhere in the region makes the Shom aids near the box count.
    far_buoy = {
        'type': 'Feature',
        'properties': {'seamark:type': 'buoy_lateral'},
        'geometry': {'type': 'Point', 'coordinates': [0, 0]},
    }
    (tmp_path / 'seamarks.geojsonseq').write_text(json.dumps(far_buoy) + '\n')
    box = A.build_box.bbox
    lon, lat = box[0] - 0.01, (box[1] + box[3]) / 2

    def versions(objl, name):
        feature = {
            'type': 'Feature',
            'properties': {'OBJNAM': name},
            'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
        }
        square = chart.square_name(math.floor(lon), math.floor(lat))
        path = tmp_path / 'chart' / chart.file_name(1, objl, f'ftia-aids{square}')
        path.write_text(json.dumps({'type': 'FeatureCollection', 'features': [feature]}))
        out = units.unit_versions([A], str(tmp_path), {'surveys': {}}, 'b', 'x')[A.id]
        path.unlink()
        return out

    assert versions('BOYLAT', 'one') != versions('BOYLAT', 'two')
    assert versions('RESARE', 'one') == versions('RESARE', 'two')


def test_structures_alone_do_not_widen_the_shom_aid_digest(tmp_path):
    path = tmp_path / 'seamarks.geojsonseq'
    bridge = {'type': 'Feature', 'geometry': None, 'properties': {'seamark:type': 'bridge'}}
    buoy = {'type': 'Feature', 'geometry': None, 'properties': {'seamark:type': 'buoy_lateral'}}
    assert not units.has_aids(str(path))
    pylon = {'type': 'Feature', 'geometry': None, 'properties': {'power': 'tower'}}
    path.write_text(json.dumps(bridge) + '\n' + json.dumps(pylon) + '\n')
    assert not units.has_aids(str(path))
    path.write_text(json.dumps(bridge) + '\n' + json.dumps(buoy) + '\n')
    assert units.has_aids(str(path))
    # A turbine gives way to a Shom landmark, so the digest reaches them.
    turbine = {'type': 'Feature', 'geometry': None, 'properties': {'generator:source': 'wind'}}
    path.write_text(json.dumps(bridge) + '\n' + json.dumps(turbine) + '\n')
    assert units.has_aids(str(path))
    # An untagged wreck, farm or platform is a danger or an outline, no aid.
    wreck = {'type': 'Feature', 'geometry': None, 'properties': {'historic': 'wreck'}}
    farm = {'type': 'Feature', 'geometry': None, 'properties': {'landuse': 'aquaculture'}}
    path.write_text(json.dumps(wreck) + '\n' + json.dumps(farm) + '\n')
    assert not units.has_aids(str(path))
    # Nor is a harbour, a marina or a small craft facility.
    harbour = {'type': 'Feature', 'geometry': None, 'properties': {'seamark:type': 'harbour'}}
    marina = {'type': 'Feature', 'geometry': None, 'properties': {'leisure': 'marina'}}
    facility = {'type': 'Feature', 'geometry': None, 'properties': {'seamark:type': 'small_craft_facility'}}
    path.write_text('\n'.join(json.dumps(f) for f in (harbour, marina, facility)) + '\n')
    assert not units.has_aids(str(path))
    assert units.has_facilities(str(path))


def test_another_sources_harbour_counts_a_mile_past_the_build_box_where_osm_has_harbours():
    aid_window = units.wfs_aid_window(True)
    assert units.wider('HRBFAC', False, True, aid_window) is units.facility_window
    assert units.wider('SMCFAC', True, True, aid_window) is units.facility_window
    assert units.wider('HRBFAC', True, False, aid_window) is None
    assert units.wider('BOYLAT', True, False, aid_window) is aid_window
    assert units.wider('BOYLAT', False, True, aid_window) is None
    reach = units.seamark_reach(False)
    harbour = {'properties': {'leisure': 'marina'}}
    buoy = {'properties': {'seamark:type': 'buoy_lateral'}}
    box = (166.0, -22.0, 166.1, -21.9)
    assert reach(buoy, box) == box
    assert reach(harbour, box) == seamarks.aid_window(box)


def test_with_emodnet_another_sources_harbour_past_a_mile_leaves_the_unit_as_it_is(tmp_path):
    (tmp_path / 'dem').mkdir()
    (tmp_path / 'wfs').mkdir()
    (tmp_path / 'human-activities').mkdir()
    (tmp_path / 'human-activities' / 'lighthouses.json').write_text('{"type": "FeatureCollection", "features": []}')
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    far = [
        {'type': 'Feature', 'properties': props, 'geometry': {'type': 'Point', 'coordinates': [0, 0]}}
        for props in ({'seamark:type': 'buoy_lateral'}, {'leisure': 'marina'})
    ]
    (tmp_path / 'seamarks.geojsonseq').write_text(''.join(json.dumps(f) + '\n' for f in far))
    box = A.build_box.bbox
    lat = (box[1] + box[3]) / 2

    def versions(layer, name, metres_west=2_000):
        lon = box[0] - metres_west / (seamarks.METRES_PER_DEGREE * math.cos(math.radians(lat)))
        feature = {
            'type': 'Feature',
            'properties': {'objnam': name},
            'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
        }
        path = tmp_path / 'wfs' / f'NS__{layer}.json'
        path.write_text(json.dumps({'type': 'FeatureCollection', 'features': [feature]}))
        out = units.unit_versions([A], str(tmp_path), {'surveys': {}}, 'b', 'x')[A.id]
        path.unlink()
        return out

    # Past the mile, within EMODnet's give-way radius beyond it.
    assert versions('boylat', 'one') != versions('boylat', 'two')
    assert versions('hrbfac_point', 'one') == versions('hrbfac_point', 'two')
    assert versions('hrbfac_point', 'one', 1_000) != versions('hrbfac_point', 'two', 1_000)


def test_a_fis_line_counts_only_for_the_units_its_geometry_reaches(tmp_path):
    (tmp_path / 'dem').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    _, _, east, north = A.build_box.bbox
    # Its bbox overlaps the build box's north-east corner; the line passes outside it.
    line = {'type': 'LineString', 'coordinates': [[east - 0.001, north + 0.05], [east + 0.05, north - 0.001]]}

    def version(name):
        feature = {
            'type': 'Feature',
            'id': 'fis-cable.1',
            'geometry': line,
            'properties': {'OBJL': 'CBLOHD', 'OBJNAM': name},
        }
        (tmp_path / 'fis.geojsonseq').write_text(json.dumps(feature) + '\n')
        return units.unit_versions([A], str(tmp_path), {'surveys': {}}, 'b', 'x')[A.id]

    assert version('one') == version('two')


def test_an_osm_power_line_counts_only_for_the_units_its_geometry_reaches(tmp_path):
    (tmp_path / 'dem').mkdir()
    write_land(tmp_path / 'land.gpkg', [box_wkt(166.2, -22.3, 166.21, -22.29)])
    write_grid(tmp_path / 'dem' / 'emodnet_a.tif', A.bounds[0], A.bounds[3], 0.01, 50)
    _, _, east, north = A.build_box.bbox
    # Its bbox overlaps the build box's north-east corner; the line passes outside it.
    outside = [[east - 0.001, north + 0.05], [east + 0.05, north - 0.001]]
    inside = [[east - 0.01, north - 0.01], [east + 0.05, north + 0.05]]

    def version(name, coords):
        feature = {
            'type': 'Feature',
            'id': 'w1',
            'geometry': {'type': 'LineString', 'coordinates': coords},
            'properties': {'power': 'line', 'name': name},
        }
        (tmp_path / 'osm.geojsonseq').write_text(json.dumps(feature) + '\n')
        return units.unit_versions([A], str(tmp_path), {'surveys': {}}, 'b', 'x')[A.id]

    assert version('one', outside) == version('two', outside)
    assert version('one', inside) != version('two', inside)


def test_a_meadow_reaches_no_unit_inside_its_hole(tmp_path):
    minlon, minlat, maxlon, maxlat = B.build_box.bbox
    hole = [[minlon - 0.01, minlat - 0.01], [maxlon + 0.01, minlat - 0.01], [maxlon + 0.01, maxlat + 0.01]]
    hole += [[minlon - 0.01, maxlat + 0.01], hole[0]]
    shell = [[minlon - 1, minlat - 1], [maxlon + 1, minlat - 1], [maxlon + 1, maxlat + 1], [minlon - 1, maxlat + 1]]
    shell.append(shell[0])

    def versions(name):
        meadow = {'type': 'Feature', 'properties': {'name': name}}
        meadow['geometry'] = {'type': 'Polygon', 'coordinates': [shell, hole]}
        path = tmp_path / 'seagrass.geojsonseq'
        path.write_text(json.dumps(meadow) + '\n')
        digests = units.Digests([A, B])
        units.add_geojsonseq(digests, 'seagrass', str(path), units.geometry_reach)
        return digests.versions()

    before, after = versions('x'), versions('y')
    assert before[A.id] != after[A.id]
    assert before[B.id] == after[B.id]


def builder_copy(tmp_path):
    for name in units.BUILDER_FILES + tuple(n for names in units.SOURCE_BUILDER_FILES.values() for n in names):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((pathlib.Path(units.ROOT) / name).read_bytes())
    return tmp_path


def test_a_source_builder_change_changes_only_regions_listing_the_source(tmp_path):
    root = builder_copy(tmp_path)
    seagrass = {'sources': ['osm', 'emodnet-seagrass']}
    plain = {'sources': ['osm']}
    before = units.builder_id(seagrass, root), units.builder_id(plain, root)
    with open(root / 'odc/seagrass.py', 'a', encoding='utf-8') as fh:
        fh.write('\n# changed\n')
    assert units.builder_id(seagrass, root) != before[0]
    assert units.builder_id(plain, root) == before[1]


def test_a_core_builder_change_changes_every_region(tmp_path):
    root = builder_copy(tmp_path)
    regions = [{'sources': ['osm', 'emodnet-seagrass']}, {'sources': []}]
    before = [units.builder_id(r, root) for r in regions]
    with open(root / 'odc/seamarks.py', 'a', encoding='utf-8') as fh:
        fh.write('\n# changed\n')
    assert all(units.builder_id(r, root) != b for r, b in zip(regions, before, strict=True))


def test_a_new_vertical_datum_changes_the_regions_units(tmp_path):
    root = builder_copy(tmp_path)
    without = units.builder_id({'sources': []}, root)
    lat = units.builder_id({'sources': [], 'vertical_datum': 23}, root)
    assert lat != without
    assert units.builder_id({'sources': [], 'vertical_datum': 3}, root) != lat


def test_only_build_unit_imports_a_source_builder_module():
    # build_unit runs a source's module only behind that source's input, so
    # another core builder file importing it would build every region from it.
    scoped = {pathlib.Path(n).stem for names in units.SOURCE_BUILDER_FILES.values() for n in names if n.endswith('.py')}
    for name in units.BUILDER_FILES:
        if not name.endswith('.py') or name == 'odc/build_unit.py':
            continue
        text = (pathlib.Path(units.ROOT) / name).read_text(encoding='utf-8')
        for module in scoped:
            imports = rf'^from odc import .*\b{module}\b|^from odc\.{module} import|^import odc\.{module}\b'
            assert not re.search(imports, text, re.MULTILINE), (name, module)


def test_a_sounding_beside_the_build_box_reaches_it_through_a_depth_area_split_with_it(tmp_path):
    (tmp_path / 'chart').mkdir()
    west, south, east, north = A.build_box.bbox
    square = chart.square_name(math.floor(west), math.floor(south))
    # A depth area from inside the box to beyond its west edge, all in one square.
    area = {
        'type': 'Feature',
        'id': 'shallow',
        'properties': {'drval1': 0, 'drval2': 10},
        'geometry': {
            'type': 'Polygon',
            'coordinates': [
                [
                    [west - 0.05, south + 0.01],
                    [west + 0.05, south + 0.01],
                    [west + 0.05, south + 0.02],
                    [west - 0.05, south + 0.02],
                    [west - 0.05, south + 0.01],
                ]
            ],
        },
    }
    (tmp_path / 'chart' / chart.file_name(1, 'DEPARE', f'traficom-DepthArea_A{square}')).write_text(
        json.dumps({'type': 'FeatureCollection', 'features': [area]})
    )
    contours = tmp_path / 'chart' / chart.file_name(1, 'DEPCNT', f'traficom-DepthContour_L{square}')
    path = tmp_path / 'chart' / chart.file_name(1, 'SOUNDG', f'traficom-Sounding_P{square}')

    def versions(lat, depth):
        sounding = point(west - 0.04, lat, depth=depth)
        path.write_text(json.dumps({'type': 'FeatureCollection', 'features': [sounding]}))
        digests = units.Digests([A])
        units.add_feature_collection(digests, 'chart', str(path), chart.split_reach(str(path)))
        return digests.versions()[A.id]

    inside_area = south + 0.015
    away = south + 0.3
    # Without contours the square's depth areas are not split: nothing outside the box counts.
    assert versions(inside_area, 1.5) == versions(inside_area, 4.5)
    contour = {
        'type': 'Feature',
        'properties': {'valdco': 3},
        'geometry': {'type': 'LineString', 'coordinates': [[west, south], [west, north]]},
    }
    contours.write_text(json.dumps({'type': 'FeatureCollection', 'features': [contour]}))
    assert versions(inside_area, 1.5) != versions(inside_area, 4.5)
    assert versions(away, 1.5) == versions(away, 4.5)


def test_a_benthic_patch_ringing_a_build_box_leaves_its_version_alone(tmp_path):
    west, south, east, north = A.build_box.bbox

    def box(d):
        return [[west - d, south - d], [east + d, south - d], [east + d, north + d], [west - d, north + d]]

    outer, inner = box(0.1), box(0.01)[::-1]

    def versions(cls):
        ring = {'type': 'Polygon', 'coordinates': [outer + outer[:1], inner + inner[:1]]}
        path = tmp_path / f'{cls}.geojsonseq'
        path.write_text(json.dumps({'type': 'Feature', 'properties': {'class_name': cls}, 'geometry': ring}) + '\n')
        digests = units.Digests([A, B])
        units.add_aca(digests, [str(path)], 'aca-benthic', by_geometry=True)
        return digests.versions()

    assert versions('Sand')[A.id] == versions('Rock')[A.id]


def test_chart_coverage_reaches_as_far_as_an_osm_facility_gives_way():
    # It cuts a charted harbour's part shown at every zoom where it lies, and
    # an OSM harbour gives way to that part up to a mile past its build box.
    bbox = (0.0, 0.0, 0.01, 0.01)
    grown = units.coverage_reach(None)({}, bbox)
    assert grown == seamarks.aid_window(bbox)
    split = units.coverage_reach(lambda feature, bbox: chart.reach_of_areas([(0.005, 0.1, 0.005, 0.1)], feature, bbox))
    reach = split({}, bbox)
    for x, y in ((-0.016, -0.016), (0.09, 0.09)):
        assert reach.Intersects(build_unit.bbox_polygon(x, y, x + 1e-4, y + 1e-4))
    assert not reach.Intersects(build_unit.bbox_polygon(-0.02, 0.05, -0.019, 0.051))
