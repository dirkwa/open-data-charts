import json
import math

import pytest
from osgeo import ogr

from odc import build_unit, human_activities, seamarks

BBOX = build_unit.bbox_polygon(0.0, 0.0, 1.0, 1.0)


def point(lon, lat):
    return {'type': 'Point', 'coordinates': [lon, lat]}


def square(x0, y0, x1, y1):
    return {'type': 'Polygon', 'coordinates': [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def write(directory, layer, *features):
    collection = {
        'type': 'FeatureCollection',
        'features': [
            {'type': 'Feature', 'id': f'{layer}.{i}', 'geometry': geometry, 'properties': properties}
            for i, (geometry, properties) in enumerate(features)
        ],
    }
    (directory / f'{layer}.json').write_text(json.dumps(collection))


def test_only_wind_farms_in_the_water_are_charted(tmp_path):
    write(
        tmp_path,
        'windfarmspoly',
        (square(0.1, 0.1, 0.2, 0.2), {'name': 'Baltic 2', 'status': 'Production'}),
        (square(0.3, 0.3, 0.4, 0.4), {'name': 'Building', 'status': 'Construction'}),
        (square(0.5, 0.5, 0.6, 0.6), {'name': 'Someday', 'status': 'Planned'}),
        (square(0.7, 0.7, 0.8, 0.8), {'name': 'Gone', 'status': 'Dismantled'}),
    )
    farms = human_activities.layers(tmp_path, BBOX, {})['PRDARE']
    assert [attrs for _, attrs, _ in farms] == [
        {'CATPRA': '9', 'OBJNAM': 'Baltic 2'},
        {'CATPRA': '9', 'OBJNAM': 'Building', 'CONDTN': 1},
    ]


def test_a_wreck_keeps_its_category_and_its_depth_only_on_a_low_water_datum(tmp_path):
    known = {'depth_qual': 'least depth known', 'depth': '12', 'water_leve': 'always under water/submerged'}
    write(
        tmp_path,
        'wwshipwrecks',
        (point(0.1, 0.1), {**known, 'wreck_cate': 'Dangerous wreck', 'vertical_d': 'Lowest Astronomical Tide'}),
        (point(0.2, 0.2), {**known, 'wreck_cate': 'Dangerous wreck', 'vertical_d': 'Mean Sea Level'}),
        (point(0.3, 0.3), {**known, 'wreck_cate': 'Non-dangerous wreck', 'status': 'lifted'}),
    )
    wrecks = [attrs for _, attrs, _ in human_activities.layers(tmp_path, BBOX, {})['WRECKS']]
    assert wrecks == [
        {'CATWRK': '2', 'WATLEV': 3, 'VALSOU': 12},
        {'CATWRK': '2', 'WATLEV': 3},
    ]


def test_what_another_source_charts_stands_and_is_cut_out(tmp_path):
    write(
        tmp_path,
        'wwshipwrecks',
        (point(0.1, 0.1), {'wreck_cate': 'Dangerous wreck'}),
        (point(0.5, 0.5), {'wreck_cate': 'Dangerous wreck'}),
    )
    write(
        tmp_path,
        'windfarmspoly',
        (square(0.1, 0.1, 0.2, 0.2), {'status': 'Production'}),
        (square(0.4, 0.1, 0.6, 0.2), {'status': 'Production'}),
    )
    charted = {
        # About 110 m from the first wreck.
        'WRECKS': [(ogr.CreateGeometryFromWkt('POINT (0.101 0.1)'), {}, None)],
        'PRDARE': [
            (ogr.CreateGeometryFromJson(json.dumps(square(0.1, 0.1, 0.2, 0.2))), {}, None),
            (ogr.CreateGeometryFromJson(json.dumps(square(0.5, 0.1, 0.7, 0.2))), {}, None),
        ],
    }
    found = human_activities.layers(tmp_path, BBOX, charted)
    assert [(g.GetX(), g.GetY()) for g, _, _ in found['WRECKS']] == [(0.5, 0.5)]
    ((rest, _, _),) = found['PRDARE']
    assert abs(rest.GetArea() - (0.5 - seamarks.SAME_OUTLINE_DEG - 0.4) * 0.1) < 1e-9


def test_osm_wrecks_near_a_charted_one_are_left_out():
    charted = [(ogr.CreateGeometryFromWkt('POINT (0.1 0.1)'), {}, None)]
    osm = [
        (ogr.CreateGeometryFromWkt('POINT (0.1005 0.1)'), {'INFORM': 'OSM'}, None),
        (ogr.CreateGeometryFromWkt('POINT (0.2 0.1)'), {'INFORM': 'OSM'}, None),
    ]
    kept = human_activities.not_charted_wrecks(osm, charted)
    assert [g.GetX() for g, _, _ in kept] == [0.2]


def test_a_wreck_charted_only_at_some_zooms_replaces_none():
    charted = [
        (ogr.CreateGeometryFromWkt('POINT (0.1 0.1)'), {'_minzoom': 11}, None),
        (ogr.CreateGeometryFromWkt('POINT (0.2 0.1)'), {'_maxzoom': 12}, None),
    ]
    osm = [
        (ogr.CreateGeometryFromWkt('POINT (0.1005 0.1)'), {'INFORM': 'OSM'}, None),
        (ogr.CreateGeometryFromWkt('POINT (0.2005 0.1)'), {'INFORM': 'OSM'}, None),
    ]
    kept = human_activities.not_charted_wrecks(osm, charted)
    assert [g.GetX() for g, _, _ in kept] == [0.1005, 0.2005]


def test_cables_and_pipelines_are_cut_to_the_box_and_only_laid_ones_charted(tmp_path):
    line = {'type': 'LineString', 'coordinates': [[0.5, 0.5], [2.0, 0.5]]}
    write(
        tmp_path,
        'pcablesbshcontis',
        (line, {'status': 'inUse', 'name_': 'Baltic Cable'}),
        (line, {'status': 'UnderConstruction'}),
        (line, {'status': 'Planned'}),
        (line, {'status': 'application submitted'}),
    )
    write(
        tmp_path,
        'pipelines',
        (line, {'status': 'Active', 'name': 'Nord Stream'}),
        (line, {'status': 'Under construction'}),
        (line, {'status': 'planned'}),
        (line, {'status': 'Proposed'}),
        (line, {'status': 'Dismantled'}),
        (line, {'status': 'Abandoned', 'name': 'Old line'}),
    )
    found = human_activities.layers(tmp_path, BBOX, {})
    (cable, attrs, _), (_, building, _) = found['CBLSUB']
    assert attrs == {'CATCBL': '1', 'OBJNAM': 'Baltic Cable'} and abs(cable.Length() - 0.5) < 1e-9
    assert building == {'CATCBL': '1', 'CONDTN': 1}
    assert [attrs for _, attrs, _ in found['PIPSOL']] == [
        {'OBJNAM': 'Nord Stream'},
        {'CONDTN': 1},
        {'OBJNAM': 'Old line'},
    ]


def test_platforms_under_construction_say_so_and_disused_ones_stay(tmp_path):
    write(
        tmp_path,
        'platforms',
        (point(0.1, 0.1), {'category': 'Subsea steel', 'current_status': 'Under construction'}),
        (point(0.2, 0.1), {'category': 'Subsea steel', 'current_status': 'Operational'}),
        (point(0.3, 0.1), {'category': 'Fixed steel', 'current_status': 'Under construction'}),
        (point(0.4, 0.1), {'category': 'Fixed steel', 'current_status': 'Decommissioned'}),
    )
    found = human_activities.layers(tmp_path, BBOX, {})
    assert [a.get('CONDTN') for _, a, _ in found['OBSTRN']] == [1, None]
    assert [a.get('CONDTN') for _, a, _ in found['OFSPLF']] == [1, None]


def test_military_areas_in_force_and_munitions_dumps(tmp_path):
    write(
        tmp_path,
        'militaryareaspoly',
        (square(0.1, 0.1, 0.2, 0.2), {'status': 'Active', 'type_1': 'Firing Area'}),
        (square(0.3, 0.3, 0.4, 0.4), {'status': 'Planned', 'type_1': 'Firing Area'}),
    )
    write(tmp_path, 'munitions', (point(0.6, 0.6), {'munition_type': 'Chemical', 'description': None}))
    found = human_activities.layers(tmp_path, BBOX, {})
    assert [a for _, a, _ in found['MIPARE']] == [{'CATMPA': '4', 'INFORM': 'Firing Area'}]
    assert [a for _, a, _ in found['DMPGRD']] == [{'CATDPG': '4', 'INFORM': 'Chemical'}]


def test_a_layer_the_service_answers_in_part_fails_the_fetch(tmp_path):
    def get_json(url):
        return {'features': [], 'numberMatched': 3}

    with pytest.raises(RuntimeError, match='0 of 3'):
        human_activities.fetch((0, 0, 1, 1), str(tmp_path), get_json)


def test_a_short_shellfish_layer_is_left_out_and_the_others_still_fail(tmp_path):
    farm = {'type': 'Feature', 'id': 'shellfish.1', 'geometry': {'type': 'Point', 'coordinates': [0.5, 0.5]}}

    def get_json(url):
        if 'emodnet%3Ashellfish' in url:
            return {'features': [farm], 'numberMatched': 3}
        return {'features': [], 'numberMatched': 0}

    human_activities.fetch((0, 0, 1, 1), str(tmp_path), get_json)
    assert json.loads((tmp_path / 'shellfish.json').read_text())['features'] == []

    def short_wrecks(url):
        return {'features': [], 'numberMatched': 1 if 'wwshipwrecks' in url else 0}

    with pytest.raises(RuntimeError, match='0 of 1 wwshipwrecks'):
        human_activities.fetch((0, 0, 1, 1), str(tmp_path), short_wrecks)


def test_a_layer_answered_without_a_total_fails_the_fetch(tmp_path):
    for page in ({'features': []}, {'features': [], 'numberMatched': 'unknown'}):
        with pytest.raises(RuntimeError):
            human_activities.fetch((0, 0, 1, 1), str(tmp_path), lambda url, page=page: page)


def test_the_fetch_asks_for_the_box_in_lat_lon_order(tmp_path):
    urls = []

    def get_json(url):
        urls.append(url)
        return {'features': [], 'numberMatched': 0}

    human_activities.fetch((10.5, 54.0, 11.0, 54.5), str(tmp_path), get_json)
    assert len(urls) == len(human_activities.LAYERS)
    assert 'bbox=54.0%2C10.5%2C54.5%2C11.0' in urls[0]
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(f'{layer}.json' for layer in human_activities.LAYERS)


def test_standing_lighthouses_are_charted_as_light_towers(tmp_path):
    write(
        tmp_path,
        'lighthouses',
        (point(0.1, 0.1), {'name': 'Anholt', 'status': 'Not removed, relocated or destroyed'}),
        (point(0.2, 0.2), {'name': 'Un-assigned', 'status': 'Not removed, relocated or destroyed'}),
        (point(0.3, 0.3), {'name': 'Old', 'status': 'Removed, relocated or destroyed'}),
    )
    found = human_activities.layers(tmp_path, BBOX, {})
    assert [a for _, a, _ in found['LNDMRK']] == [
        {'CATLMK': '17', 'FUNCTN': '33', 'OBJNAM': 'Anholt'},
        {'CATLMK': '17', 'FUNCTN': '33'},
    ]


def test_a_lighthouse_another_source_charts_nearby_is_left_out(tmp_path):
    write(
        tmp_path,
        'lighthouses',
        (point(0.1, 0.1), {'name': 'Charted', 'status': 'Not removed, relocated or destroyed'}),
        (point(0.5, 0.5), {'name': 'Alone', 'status': 'Not removed, relocated or destroyed'}),
    )
    # About 330 m from the first lighthouse.
    charted = {'LIGHTS': [(ogr.CreateGeometryFromWkt('POINT (0.103 0.1)'), {}, None)]}
    found = human_activities.layers(tmp_path, BBOX, charted)
    assert [a['OBJNAM'] for _, a, _ in found['LNDMRK']] == ['Alone']


def test_only_farms_at_sea_are_charted(tmp_path):
    write(
        tmp_path,
        'finfish',
        (point(0.1, 0.1), {'position_c': 'At sea'}),
        (point(0.2, 0.2), {'position_c': 'Within the coastline'}),
    )
    write(tmp_path, 'shellfish', (point(0.3, 0.3), {'costal_inland': 'At sea'}))
    found = human_activities.layers(tmp_path, BBOX, {})
    assert [a for _, a, _ in found['MARCUL']] == [{'CATMFA': '3'}, {'CATMFA': '2'}]


def test_osm_lighthouses_and_farms_stand_over_emodnet_ones(tmp_path):
    write(
        tmp_path,
        'lighthouses',
        (point(0.1, 0.1), {'name': 'Near', 'status': 'Not removed, relocated or destroyed'}),
        (point(0.5, 0.5), {'name': 'Far', 'status': 'Not removed, relocated or destroyed'}),
    )
    write(
        tmp_path,
        'finfish',
        (point(0.75, 0.75), {'position_c': 'At sea'}),
        (point(0.9, 0.9), {'position_c': 'At sea'}),
    )
    layers = human_activities.layers(tmp_path, BBOX, {})
    osm_tower = (ogr.CreateGeometryFromWkt('POINT (0.102 0.1)'), {'INFORM': 'OSM'}, None)
    layers['LNDMRK'].append(osm_tower)
    marks = {
        'LNDMRK': [osm_tower],
        'MARCUL': [(ogr.CreateGeometryFromJson(json.dumps(square(0.7, 0.7, 0.8, 0.8))), {}, None)],
    }
    human_activities.give_way(layers, marks)
    assert [a.get('OBJNAM', a.get('INFORM')) for _, a, _ in layers['LNDMRK']] == ['Far', 'OSM']
    assert [g.GetX() for g, _, _ in layers['MARCUL']] == [0.9]


def test_a_spoil_ground_used_in_several_years_is_charted_once(tmp_path):
    ground = square(0.1, 0.1, 0.2, 0.2)
    write(
        tmp_path,
        'dredgespoilpoly',
        (ground, {'site_name': 'Rövargrundet', 'year_opera': '2017'}),
        (ground, {'site_name': 'Rövargrundet', 'year_opera': '2018'}),
        (square(0.3, 0.3, 0.4, 0.4), {'site_name': None}),
    )
    write(tmp_path, 'dredgespoil', (point(0.6, 0.6), {'site_name': 'Bay Of Gdansk'}))
    found = human_activities.layers(tmp_path, BBOX, {})
    assert [a for _, a, _ in found['DMPGRD']] == [
        {'CATDPG': '5', 'OBJNAM': 'Bay Of Gdansk'},
        {'CATDPG': '5', 'OBJNAM': 'Rövargrundet'},
        {'CATDPG': '5'},
    ]


def test_extraction_areas_in_use_and_standing_wells(tmp_path):
    write(
        tmp_path,
        'aggregateareas',
        (square(0.1, 0.1, 0.2, 0.2), {'name': 'Gyldenløves Flak', 'status': 'Active', 'material': 'Sand and gravel'}),
        (square(0.3, 0.3, 0.4, 0.4), {'status': 'Unknown', 'site_type': 'Extraction area (in use)\n'}),
        (square(0.5, 0.5, 0.6, 0.6), {'status': 'Expired', 'site_type': 'Extraction area'}),
        (square(0.5, 0.1, 0.6, 0.2), {'status': 'Expired', 'site_type': 'Extraction area (in use)'}),
        (square(0.1, 0.5, 0.2, 0.6), {'status': 'Not Active', 'site_type': 'Extraction area (in use)'}),
    )
    write(
        tmp_path,
        'hydrocarbons',
        (point(0.7, 0.7), {'name': 'B28S-1', 'status': 'Suspended'}),
        (point(0.8, 0.8), {'name': 'STINA-1', 'status': 'Abandoned'}),
    )
    found = human_activities.layers(tmp_path, BBOX, {})
    assert [a for _, a, _ in found['CTNARE']] == [
        {'OBJNAM': 'Gyldenløves Flak', 'INFORM': 'Aggregate extraction area: Sand and gravel'},
        {'INFORM': 'Aggregate extraction area'},
    ]
    assert [a for _, a, _ in found['OBSTRN']] == [
        {'CATOBS': '2', 'WATLEV': 3, 'OBJNAM': 'B28S-1', 'INFORM': 'Well (suspended)'}
    ]


def test_munitions_at_one_spot_keep_each_description(tmp_path):
    write(
        tmp_path,
        'munitions',
        (point(0.6, 0.6), {'munition_type': 'Chemical'}),
        (point(0.6, 0.6), {'munition_type': 'Conventional'}),
    )
    found = human_activities.layers(tmp_path, BBOX, {})
    assert [a['INFORM'] for _, a, _ in found['DMPGRD']] == ['Chemical', 'Conventional']


def test_the_give_way_window_reaches_the_widest_radius_beyond_the_box():
    minlon, minlat, maxlon, maxlat = human_activities.give_way_window((10.0, 60.0, 11.0, 61.0))
    reach = human_activities.SAME_LIGHTHOUSE_M / seamarks.METRES_PER_DEGREE
    assert minlat == pytest.approx(60.0 - reach) and maxlat == pytest.approx(61.0 + reach)
    assert 10.0 - minlon > reach * 2  # a degree of longitude is short up there


def test_emodnet_gives_way_to_osm_lights_and_landmarks_within_500_m_and_farms_within_300_m():
    assert human_activities.gives_way_within({'seamark:type': 'light_major'}) == 500
    assert human_activities.gives_way_within({'seamark:type': 'landmark'}) == 500
    assert human_activities.gives_way_within({'seamark:type': 'marine_farm'}) == 300
    assert human_activities.gives_way_within({'seamark:type': 'buoy_lateral', 'seamark:light:colour': 'green'}) == 500
    assert human_activities.gives_way_within({'seamark:type': 'wreck'}) is None
    assert human_activities.gives_way_within({'seamark:type': 'buoy_lateral'}) is None
    assert human_activities.gives_way_within({'landuse': 'aquaculture'}) is None
    assert human_activities.gives_way_within({'power': 'generator', 'generator:source': 'wind'}) is None
    tagged_turbine = {'seamark:type': 'landmark', 'generator:source': 'wind'}
    assert human_activities.gives_way_within(tagged_turbine) == 500


def test_a_platform_above_the_water_gets_a_500_m_safety_zone(tmp_path):
    write(
        tmp_path,
        'platforms',
        (point(0.5, 0.5), {'name': 'Alpha', 'category': 'Fixed steel', 'current_status': 'Operational'}),
        (point(0.6, 0.6), {'name': 'Old', 'category': 'Fixed steel', 'current_status': 'Decommissioned'}),
        (point(0.7, 0.7), {'name': 'Template', 'category': 'Subsea steel', 'current_status': 'Operational'}),
        (point(0.8, 0.8), {'name': 'Gone', 'category': 'Fixed steel', 'current_status': 'Removed'}),
        (point(0.2, 0.2), {'name': 'Manifold', 'category': None, 'function': 'Subsea'}),
    )
    zones = human_activities.layers(tmp_path, BBOX, {})['RESARE']
    assert [attrs['OBJNAM'] for _, attrs, _ in zones] == ['Alpha', 'Old']
    zone, attrs, _ = zones[0]
    assert (attrs['CATREA'], attrs['RESTRN']) == ('1', '7')
    minx, maxx, miny, maxy = zone.GetEnvelope()
    assert maxy - miny == pytest.approx(2 * 500 / 111320, rel=1e-3)
    assert zone.Contains(ogr.CreateGeometryFromWkt('POINT (0.5 0.5)'))


def test_a_safety_zone_reaching_into_the_unit_from_beyond_it_is_charted_and_versioned(tmp_path):
    write(tmp_path, 'platforms', (point(1.003, 0.5), {'category': 'Fixed steel', 'current_status': 'Operational'}))
    zones = human_activities.layers(tmp_path, BBOX, {})['RESARE']
    assert len(zones) == 1 and zones[0][0].GetEnvelope()[1] <= 1.0
    grow = human_activities.grown_for(str(tmp_path / 'platforms.json'))
    platform = {'geometry': point(1.003, 0.5), 'properties': {'category': 'Fixed steel'}}
    assert grow(platform, [1.003, 0.5, 1.003, 0.5]).GetEnvelope()[0] < 1.003 - 500 / 111320
    assert human_activities.grown_for(str(tmp_path / 'wwshipwrecks.json')) is None


def test_a_platform_reaches_only_as_far_as_its_own_zone():
    grow = human_activities.grown_for('platforms.json')
    at_55 = [5.0, 55.0, 5.0, 55.0]
    reach = 5.0 - grow({'geometry': point(5.0, 55.0), 'properties': {}}, at_55).GetEnvelope()[0]
    assert reach == pytest.approx(500 / 111320 / math.cos(math.radians(55)), rel=1e-3)
    subsea = {'geometry': point(5.0, 55.0), 'properties': {'category': 'Subsea steel'}}
    assert grow(subsea, at_55) == at_55


def test_a_safety_zone_another_source_charts_is_not_drawn_twice(tmp_path):
    write(tmp_path, 'platforms', (point(0.5, 0.5), {'category': 'Fixed steel', 'current_status': 'Operational'}))
    charted = ogr.CreateGeometryFromJson(json.dumps(square(0.49, 0.49, 0.51, 0.51)))
    found = human_activities.layers(tmp_path, BBOX, {'RESARE': [(charted, {'CATREA': '1'}, 'OSM')]})
    assert 'RESARE' not in found


def test_a_mooring_buoy_among_other_surface_structures_gets_no_zone(tmp_path):
    write(
        tmp_path,
        'platforms',
        (point(0.5, 0.5), {'name': 'SURFACE MOORING BUOY 2', 'category': 'OTHER SURFACE', 'function': 'MOORING'}),
        (point(0.6, 0.6), {'name': 'MB 1', 'category': 'OTHER SURFACE', 'function': 'MOORING BUOY 1'}),
        (point(0.7, 0.7), {'name': 'SOUTHWARK JACKET', 'category': 'OTHER SURFACE', 'function': 'SOUTHWARK JACKET'}),
    )
    zones = human_activities.layers(tmp_path, BBOX, {})['RESARE']
    assert [attrs['OBJNAM'] for _, attrs, _ in zones] == ['SOUTHWARK JACKET']


def test_a_drawn_zone_yields_to_an_osm_restriction_round_it(tmp_path):
    write(tmp_path, 'platforms', (point(0.5, 0.5), {'category': 'Fixed steel', 'current_status': 'Operational'}))
    layers = human_activities.layers(tmp_path, BBOX, {})
    # The OSM pass does not cut its own restriction against the drawn zone.
    assert human_activities.without_safety_zones(layers)['RESARE'] == []
    wider = ogr.CreateGeometryFromJson(json.dumps(square(0.49, 0.49, 0.51, 0.51)))
    osm = [(wider, {'CATREA': '1'}, None)]
    human_activities.yield_safety_zones(layers, osm)
    assert layers['RESARE'] == []
    half = ogr.CreateGeometryFromJson(json.dumps(square(0.49, 0.49, 0.5, 0.51)))
    layers = human_activities.layers(tmp_path, BBOX, {})
    human_activities.yield_safety_zones(layers, [(half, {'CATREA': '1'}, None)])
    [(zone, _, _)] = layers['RESARE']
    assert zone.GetEnvelope()[0] > 0.5
