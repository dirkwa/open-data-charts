import json
import math

import pytest
from osgeo import ogr

from odc import build_unit, chart, grid, seamarks

BBOX = build_unit.bbox_polygon(0.0, 0.0, 1.0, 1.0)


def node(lon, lat):
    return ogr.CreateGeometryFromWkt(f'POINT ({lon} {lat})')


def classes(tags):
    return [objl for objl, _ in seamarks.objects(tags)]


def test_a_lateral_buoy_with_topmark_and_light_is_three_objects():
    tags = {
        'seamark:type': 'buoy_lateral',
        'seamark:name': 'Bar',
        'seamark:buoy_lateral:category': 'port',
        'seamark:buoy_lateral:shape': 'can',
        'seamark:buoy_lateral:colour': 'red',
        'seamark:topmark:shape': 'cylinder',
        'seamark:topmark:colour': 'red',
        'seamark:light:colour': 'red',
        'seamark:light:character': 'Fl',
        'seamark:light:group': '2',
        'seamark:light:period': '6',
        'seamark:light:range': '3',
    }
    found = dict(seamarks.objects(tags))
    assert found['BOYLAT'] == {'OBJNAM': 'Bar', 'COLOUR': '3', 'CATLAM': '1', 'BOYSHP': 2}
    assert found['TOPMAR'] == {'COLOUR': '3', 'TOPSHP': 5}
    assert found['LIGHTS'] == {'COLOUR': '3', 'LITCHR': 2, 'SIGGRP': '(2)', 'SIGPER': 6, 'VALNMR': 3}


def test_a_cardinal_keeps_its_colour_list_and_pattern():
    tags = {
        'seamark:type': 'beacon_cardinal',
        'seamark:beacon_cardinal:category': 'north',
        'seamark:beacon_cardinal:colour': 'black;yellow',
        'seamark:beacon_cardinal:colour_pattern': 'horizontal',
        'seamark:beacon_cardinal:shape': 'pile',
    }
    assert dict(seamarks.objects(tags))['BCNCAR'] == {'COLOUR': '2,6', 'COLPAT': '1', 'CATCAM': '1', 'BCNSHP': 5}


def test_a_sectored_lighthouse_is_one_light_per_sector_sharing_the_unnumbered_keys():
    tags = {
        'seamark:type': 'light_major',
        'seamark:light:character': 'Oc(3)',
        'seamark:light:period': '12',
        'seamark:light:1:colour': 'white',
        'seamark:light:1:sector_start': '10',
        'seamark:light:1:sector_end': '120.5',
        'seamark:light:2:colour': 'red',
        'seamark:light:2:sector_start': '120.5',
        'seamark:light:2:sector_end': '200',
        'seamark:light:10:colour': 'green',
    }
    lights = [attrs for objl, attrs in seamarks.objects(tags)]
    assert [light['COLOUR'] for light in lights] == ['1', '3', '4']
    assert all(x['LITCHR'] == 8 and x['SIGGRP'] == '(3)' and x['SIGPER'] == 12 for x in lights)
    assert (lights[0]['SECTR1'], lights[0]['SECTR2']) == (10, 120.5)


def test_unknown_words_and_types_are_left_out():
    assert classes({'seamark:type': 'harbour'}) == []
    tags = {'seamark:type': 'buoy_special_purpose', 'seamark:buoy_special_purpose:colour': 'plaid;yellow'}
    assert dict(seamarks.objects(tags))['BOYSPP'] == {'COLOUR': '6'}


def test_a_daymark_is_one_object_alone_and_a_part_on_a_beacon():
    tags = {'seamark:type': 'daymark', 'seamark:daymark:shape': 'board'}
    assert seamarks.objects(tags) == [('DAYMAR', {'TOPSHP': 6})]
    tags = {'seamark:type': 'beacon_special_purpose', 'seamark:daymark:shape': 'board'}
    assert classes(tags) == ['BCNSPP', 'DAYMAR']


def test_a_wreck_keeps_its_depth_and_water_level():
    tags = {
        'seamark:type': 'wreck',
        'seamark:wreck:category': 'dangerous',
        'seamark:wreck:water_level': 'submerged',
        'seamark:wreck:depth': '4.2 m',
    }
    assert dict(seamarks.objects(tags))['WRECKS'] == {'CATWRK': '2', 'WATLEV': 3, 'VALSOU': 4.2}


def test_layers_put_area_objects_on_a_point_inside_and_drop_what_lies_outside():
    tower = ogr.CreateGeometryFromWkt('POLYGON ((0.5 0.5,0.6 0.5,0.6 0.6,0.5 0.6,0.5 0.5))')
    items = [
        ({'seamark:type': 'landmark', 'seamark:landmark:category': 'tower'}, tower),
        ({'seamark:type': 'buoy_safe_water'}, node(0.2, 0.2)),
        ({'seamark:type': 'buoy_safe_water'}, node(2.0, 0.2)),
    ]
    layers = seamarks.seamark_layers(items, BBOX, 'OSM')
    ((geom, attrs, _),) = layers['LNDMRK']
    assert geom.GetGeometryName() == 'POINT' and tower.Contains(geom)
    assert attrs == {'CATLMK': '17', 'INFORM': 'OSM'}
    assert len(layers['BOYSAW']) == 1


def test_only_mooring_buoys_dolphins_and_posts_are_charted():
    assert classes({'seamark:type': 'mooring', 'seamark:mooring:category': 'bollard'}) == []
    assert classes({'seamark:type': 'mooring', 'seamark:mooring:category': 'post'}) == ['MORFAC']
    tags = {'seamark:type': 'mooring', 'seamark:mooring:category': 'buoy', 'seamark:mooring:shape': 'spherical'}
    assert seamarks.objects(tags) == [('MORFAC', {'CATMOR': '7', 'BOYSHP': 3})]


def test_light_categories_use_the_documented_words():
    tags = {'seamark:type': 'light_minor', 'seamark:light:category': 'horizontal;floodlight;strip_light;vertical'}
    assert dict(seamarks.objects(tags))['LIGHTS']['CATLIT'] == '19,8,9,20'


def test_a_racon_keeps_its_category_morse_letter_and_range():
    tags = {
        'seamark:type': 'radar_transponder',
        'seamark:radar_transponder:category': 'racon',
        'seamark:radar_transponder:group': 'Z',
        'seamark:radar_transponder:range': '10',
    }
    assert seamarks.objects(tags) == [('RTPBCN', {'CATRTB': 2, 'SIGGRP': '(Z)', 'VALMXR': 10})]


def test_osm_marks_near_a_shom_aid_are_left_to_shom():
    shom = {
        'BOYLAT': [(node(0.5, 0.5), {}, None)],
        'WRECKS': [(node(0.2, 0.2), {}, None)],
    }
    charted = seamarks.shom_aids(shom)
    one_mile = 1852 / 111320
    items = [
        ({'seamark:type': 'buoy_lateral'}, node(0.5 + 0.9 * one_mile, 0.5)),
        ({'seamark:type': 'buoy_lateral'}, node(0.5 + 1.1 * one_mile, 0.5)),
        ({'seamark:type': 'buoy_lateral'}, node(0.2, 0.2)),
    ]
    kept = seamarks.seamark_layers(items, BBOX, 'OSM', charted)['BOYLAT']
    assert sorted(round(g.GetX(), 4) for g, _, _ in kept) == [0.2, round(0.5 + 1.1 * one_mile, 4)]


def test_nearby_measures_longitude_shorter_away_from_the_equator():
    near = seamarks.Nearby([(0.0, 60.0)], 1852)
    assert near(1852 / 111320 / 0.5 * 0.95, 60.0)
    assert not near(1852 / 111320 / 0.5 * 1.05, 60.0)


def test_osm_dangers_near_a_shom_aid_are_kept():
    charted = seamarks.shom_aids({'BOYLAT': [(node(0.5, 0.5), {}, None)]})
    items = [
        ({'seamark:type': 'wreck', 'seamark:wreck:category': 'dangerous'}, node(0.5, 0.5)),
        ({'seamark:type': 'rock', 'seamark:rock:water_level': 'awash'}, node(0.5, 0.5)),
    ]
    assert sorted(seamarks.seamark_layers(items, BBOX, 'OSM', charted)) == ['UWTROC', 'WRECKS']


def test_the_documented_part_submerged_water_level_is_read():
    tags = {'seamark:type': 'wreck', 'seamark:wreck:water_level': 'part-submerged'}
    assert dict(seamarks.objects(tags))['WRECKS']['WATLEV'] == 1


def test_a_light_tagged_with_its_type_alone_is_still_a_light():
    assert seamarks.objects({'seamark:type': 'light_minor', 'seamark:name': 'Pier'}) == [('LIGHTS', {})]
    assert classes({'seamark:type': 'buoy_lateral'}) == ['BOYLAT']


def test_the_aid_window_reaches_a_mile_beyond_the_box():
    window = seamarks.aid_window((0.0, 60.0, 1.0, 61.0))
    mile = 1852 / 111320
    assert window[1] == 60.0 - mile and window[3] == 61.0 + mile
    assert abs(window[0] + mile / 0.4848) < 1e-3  # cos 61 degrees


def test_with_seamarks_the_shom_aids_are_fetched_a_mile_past_the_region():
    from odc import human_activities, sources

    region = {'bbox': [-1.0, 49.0, 0.0, 50.0], 'sources': ['shom-wfs']}
    plain = sources.wfs_bounds(region)
    wider = sources.wfs_bounds({**region, 'sources': ['shom-wfs', 'openseamap']})
    assert plain == sources.fetch_bounds(region)
    assert wider == seamarks.aid_window(plain)
    # A Shom harbour there may be the one an OSM harbour in the region is.
    structures = sources.wfs_bounds({**region, 'sources': ['shom-wfs', 'openseamap-structures']})
    assert structures == seamarks.aid_window(plain)
    # With OSM seamarks as well, the marks EMODnet's give way to still reach further.
    both = ['shom-wfs', 'openseamap', 'openseamap-structures', 'emodnet-human-activities']
    combined = sources.wfs_bounds({**region, 'sources': both})
    assert combined == seamarks.aid_window(human_activities.give_way_window(plain))


def test_a_shom_aid_past_the_build_box_still_takes_the_place_of_an_osm_aid(tmp_path):
    mile = 1852 / 111320
    shom = {'type': 'Feature', 'properties': {}, 'geometry': {'type': 'Point', 'coordinates': [-0.5 * mile, 0.5]}}
    wreck = {'type': 'Feature', 'properties': {}, 'geometry': {'type': 'Point', 'coordinates': [-0.5 * mile, 0.6]}}
    (tmp_path / 'BALISAGE_BDD_WFS__boylat.json').write_text(json.dumps({'features': [shom]}))
    (tmp_path / 'EPAVES_BDD_WFS__wrecks.json').write_text(json.dumps({'features': [wreck]}))
    classes, attributes = build_unit.load_s57_tables()
    charted = build_unit.shom_aids_near(str(tmp_path), attributes, classes, (0.0, 0.0, 1.0, 1.0))
    items = [
        ({'seamark:type': 'buoy_lateral'}, node(0.1 * mile, 0.5)),
        ({'seamark:type': 'buoy_lateral'}, node(0.1 * mile, 0.6)),
    ]
    kept = seamarks.seamark_layers(items, BBOX, 'OSM', charted)['BOYLAT']
    assert [round(g.GetY(), 1) for g, _, _ in kept] == [0.6]


def square(x0, y0, x1, y1):
    return ogr.CreateGeometryFromWkt(f'POLYGON (({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))')


def test_a_wind_farm_keeps_its_outline_cut_to_the_box():
    farm = square(0.8, 0.4, 1.5, 0.6)
    items = [({'seamark:type': 'production_area', 'seamark:production_area:category': 'wind_farm'}, farm)]
    ((geom, attrs, _),) = seamarks.seamark_layers(items, BBOX, 'OSM')['PRDARE']
    assert geom.GetGeometryName() == 'POLYGON'
    assert abs(geom.GetArea() - 0.2 * 0.2) < 1e-9
    assert attrs == {'CATPRA': '9', 'INFORM': 'OSM'}


def test_a_traffic_lane_keeps_its_direction_and_a_restricted_area_its_restrictions():
    items = [
        (
            {'seamark:type': 'separation_lane', 'seamark:separation_lane:orientation': '62.5'},
            square(0.1, 0.1, 0.3, 0.2),
        ),
        (
            {
                'seamark:type': 'restricted_area',
                'seamark:name': 'Firing area',
                'seamark:restricted_area:category': 'military',
                'seamark:restricted_area:restriction': 'no_entry;no_anchoring',
            },
            square(0.4, 0.4, 0.5, 0.5),
        ),
    ]
    layers = seamarks.seamark_layers(items, BBOX, 'OSM')
    assert layers['TSSLPT'][0][1] == {'ORIENT': 62.5, 'INFORM': 'OSM'}
    assert layers['RESARE'][0][1] == {'OBJNAM': 'Firing area', 'CATREA': '9', 'RESTRN': '7,1', 'INFORM': 'OSM'}


def test_a_submarine_cable_stays_a_line_and_an_area_type_given_a_line_is_left_out():
    cable = ogr.CreateGeometryFromWkt('LINESTRING (0.1 0.1,0.9 0.9)')
    items = [
        ({'seamark:type': 'cable_submarine', 'seamark:cable_submarine:category': 'power'}, cable),
        ({'seamark:type': 'separation_zone'}, ogr.CreateGeometryFromWkt('LINESTRING (0.1 0.5,0.9 0.5)')),
    ]
    layers = seamarks.seamark_layers(items, BBOX, 'OSM')
    ((geom, attrs, _),) = layers['CBLSUB']
    assert geom.GetGeometryName() == 'LINESTRING' and attrs == {'CATCBL': '1', 'INFORM': 'OSM'}
    assert 'TSEZNE' not in layers


def test_what_another_source_charts_is_cut_out_of_an_outlined_object():
    shom = {'TSEZNE': [(square(0.1, 0.1, 0.2, 0.2), {}, None)]}
    items = [
        ({'seamark:type': 'separation_zone'}, square(0.1, 0.1, 0.2, 0.2)),
        ({'seamark:type': 'separation_zone'}, square(0.15, 0.1, 0.3, 0.2)),
        ({'seamark:type': 'separation_zone'}, square(0.6, 0.6, 0.7, 0.7)),
        ({'seamark:type': 'separation_lane'}, square(0.15, 0.15, 0.25, 0.25)),
    ]
    layers = seamarks.seamark_layers(items, BBOX, 'OSM', None, seamarks.outlined_in(shom))
    rest, far = (geom for geom, _, _ in layers['TSEZNE'])
    assert abs(rest.GetArea() - (0.3 - 0.2 - seamarks.SAME_OUTLINE_DEG) * 0.1) < 1e-9
    assert far.Equals(square(0.6, 0.6, 0.7, 0.7))
    assert len(layers['TSSLPT']) == 1


def test_the_cut_decides_each_cell_alike_whatever_the_box_holds():
    shom = [(square(0.9, 0.1, 1.2, 0.2), {}, None)]
    zone = ({'seamark:type': 'separation_zone'}, square(0.2, 0.1, 1.0, 0.2))
    west = build_unit.bbox_polygon(0.0, 0.0, 0.85, 1.0)
    east = build_unit.bbox_polygon(0.5, 0.0, 1.0, 1.0)
    cut = {}
    for name, box in (('west', west), ('east', east)):
        charted = {'TSEZNE': [(seamarks.clip(g, box), a, n) for g, a, n in shom if seamarks.clip(g, box)]}
        ((geom, _, _),) = seamarks.seamark_layers([zone], box, 'OSM', None, seamarks.outlined_in(charted))['TSEZNE']
        cut[name] = geom
    shared = build_unit.bbox_polygon(0.5, 0.0, 0.85, 1.0)
    assert cut['west'].Intersection(shared).Equals(cut['east'].Intersection(shared))
    assert abs(cut['east'].GetArea() - (0.9 - seamarks.SAME_OUTLINE_DEG - 0.5) * 0.1) < 1e-9


def test_a_unit_is_cut_alike_by_every_box_that_holds_it():
    # Just beyond the western box, within the tolerance of a cell it holds:
    # only the cells within the tolerance of a box's edge differ, and the
    # margin keeps those outside every unit's own bounds.
    shom = [(square(0.851, 0.1, 0.86, 0.2), {}, None)]
    zone = ({'seamark:type': 'separation_zone'}, square(0.2, 0.1, 1.0, 0.2))
    cut = {}
    for name, box in (('west', (0.0, 0.85)), ('east', (0.5, 1.0))):
        box = build_unit.bbox_polygon(box[0], 0.0, box[1], 1.0)
        charted = {'TSEZNE': [(seamarks.clip(g, box), a, n) for g, a, n in shom if seamarks.clip(g, box)]}
        ((geom, _, _),) = seamarks.seamark_layers([zone], box, 'OSM', None, seamarks.outlined_in(charted))['TSEZNE']
        cut[name] = geom
    inner = build_unit.bbox_polygon(0.5 + seamarks.SAME_OUTLINE_DEG, 0.0, 0.85 - seamarks.SAME_OUTLINE_DEG, 1.0)
    assert cut['west'].Intersection(inner).Equals(cut['east'].Intersection(inner))
    assert grid.UNIT_MARGIN_CELLS * grid.GRID_STEP > seamarks.SAME_OUTLINE_DEG


def test_an_object_charted_at_some_zooms_only_cuts_nothing():
    chart = {'CBLSUB': [(ogr.CreateGeometryFromWkt('LINESTRING (0.1 0.5,0.9 0.5)'), {'_minzoom': 15}, None)]}
    items = [({'seamark:type': 'cable_submarine'}, ogr.CreateGeometryFromWkt('LINESTRING (0.1 0.5,0.9 0.5)'))]
    ((geom, _, _),) = seamarks.seamark_layers(items, BBOX, 'OSM', None, seamarks.outlined_in(chart))['CBLSUB']
    assert abs(geom.Length() - 0.8) < 1e-9


def test_an_area_cut_to_the_box_keeps_no_edge_it_only_touches():
    items = [({'seamark:type': 'separation_zone'}, square(1.0, 0.2, 1.2, 0.4))]
    assert 'TSEZNE' not in seamarks.seamark_layers(items, BBOX, 'OSM')
    touching = square(0.5, 0.5, 1.0, 0.6).Union(ogr.CreateGeometryFromWkt('LINESTRING (1.0 0.7,1.0 0.8)'))
    assert seamarks.parts_of_dimension(touching, 2).GetDimension() == 2
    assert seamarks.parts_of_dimension(touching, 2).GetGeometryName() in ('POLYGON', 'MULTIPOLYGON')


def test_a_marine_farm_keeps_its_restriction():
    items = [
        (
            {'seamark:type': 'marine_farm', 'seamark:marine_farm:restriction': 'no_entry'},
            square(0.1, 0.1, 0.2, 0.2),
        )
    ]
    assert seamarks.seamark_layers(items, BBOX, 'OSM')['MARCUL'][0][1]['RESTRN'] == '7'


def test_a_fish_trap_charted_as_a_line_is_a_fishing_facility():
    net = ogr.CreateGeometryFromWkt('LINESTRING (0.1 0.1,0.1 0.2)')
    items = [({'seamark:type': 'fishing_facility', 'seamark:fishing_facility:category': 'trap'}, net)]
    ((geom, attrs, _),) = seamarks.seamark_layers(items, BBOX, 'OSM')['FSHFAC']
    assert geom.GetGeometryName() == 'LINESTRING' and attrs == {'CATFIF': '2', 'INFORM': 'OSM'}


def line(*points):
    return ogr.CreateGeometryFromWkt('LINESTRING (' + ', '.join(f'{x} {y}' for x, y in points) + ')')


def test_cables_pipelines_and_turbines_without_seamark_tags_are_charted_in_the_water():
    items = [
        ({'power': 'cable', 'location': 'submarine', 'name': 'NorNed'}, line((0.1, 0.1), (0.9, 0.1))),
        ({'power': 'cable', 'location': 'underground'}, line((0.1, 0.2), (0.9, 0.2))),
        ({'man_made': 'pipeline', 'location': 'underwater'}, line((0.1, 0.3), (0.9, 0.3))),
        ({'man_made': 'pipeline'}, line((0.1, 0.4), (0.9, 0.4))),
        ({'power': 'generator', 'generator:source': 'wind'}, node(0.5, 0.5)),
        ({'power': 'generator', 'generator:source': 'wind'}, node(0.5, 0.9)),
    ]
    land = build_unit.bbox_polygon(0.0, 0.8, 1.0, 1.0)
    layers = seamarks.seamark_layers(items, BBOX, 'OSM', on_land=land.Intersects)
    assert [attrs for _, attrs, _ in layers['CBLSUB']] == [{'CATCBL': '1', 'OBJNAM': 'NorNed', 'INFORM': 'OSM'}]
    assert len(layers['PIPSOL']) == 1
    turbines = layers['LNDMRK']
    assert [(g.GetX(), g.GetY(), attrs['CATLMK']) for g, attrs, _ in turbines] == [(0.5, 0.5, '19')]


def test_farms_wrecks_and_platforms_without_seamark_tags_are_charted_off_the_land():
    items = [
        ({'landuse': 'aquaculture', 'aquaculture': 'mussels', 'name': 'Moules'}, square(0.1, 0.1, 0.15, 0.15)),
        ({'landuse': 'aquaculture', 'aquaculture': 'shrimp'}, square(0.1, 0.85, 0.15, 0.9)),  # a pond on land
        ({'historic': 'wreck', 'name': 'Hulk'}, node(0.3, 0.3)),
        ({'historic': 'wreck'}, node(0.3, 0.9)),  # beached
        ({'man_made': 'offshore_platform'}, square(0.6, 0.6, 0.601, 0.601)),
        ({'landuse': 'farmland'}, square(0.4, 0.4, 0.45, 0.45)),
    ]
    land = build_unit.bbox_polygon(0.0, 0.8, 1.0, 1.0)
    layers = seamarks.seamark_layers(items, BBOX, 'OSM', on_land=land.Intersects, off_land=off(land))
    assert sorted(layers) == ['MARCUL', 'OFSPLF', 'WRECKS']
    [(farm, attrs, _)] = layers['MARCUL']
    assert attrs == {'OBJNAM': 'Moules', 'CATMFA': '2', 'INFORM': 'OSM'} and farm.GetArea() > 0
    assert [(g.GetX(), g.GetY(), a.get('OBJNAM')) for g, a, _ in layers['WRECKS']] == [(0.3, 0.3, 'Hulk')]
    assert len(layers['OFSPLF']) == 1


def off(land):
    def off_land(geom):
        rest = geom.Difference(land)
        return None if rest.IsEmpty() else rest

    return off_land


def test_an_untagged_farm_keeps_only_its_water_whatever_the_box():
    farm = ({'landuse': 'aquaculture'}, square(0.1, 0.7, 0.2, 0.9))
    land = build_unit.bbox_polygon(0.0, 0.8, 1.0, 1.0)
    [(geom, _, _)] = seamarks.seamark_layers([farm], BBOX, 'OSM', off_land=off(land))['MARCUL']
    assert geom.GetEnvelope()[3] <= 0.8 + 1e-9 and geom.GetArea() > 0


def test_two_units_chart_the_same_water_of_an_untagged_farm():
    farm = ({'landuse': 'aquaculture'}, square(0.4, 0.1, 0.9, 0.3))
    land = build_unit.bbox_polygon(0.0, 0.0, 0.5, 1.0)
    west = build_unit.bbox_polygon(0.0, 0.0, 0.7, 1.0)
    east = build_unit.bbox_polygon(0.6, 0.0, 1.2, 1.0)
    shared = build_unit.bbox_polygon(0.6, 0.0, 0.7, 1.0)
    parts = [
        seamarks.seamark_layers([farm], box, 'OSM', off_land=off(land.Intersection(box)))['MARCUL'][0][0]
        for box in (west, east)
    ]
    a, b = (p.Intersection(shared) for p in parts)
    assert a.GetArea() > 0 and a.SymDifference(b).GetArea() < 1e-12


def test_untagged_hazards_can_be_left_out():
    items = [
        ({'landuse': 'aquaculture'}, square(0.1, 0.1, 0.15, 0.15)),
        ({'seamark:type': 'marine_farm'}, square(0.3, 0.3, 0.35, 0.35)),
        ({'historic': 'wreck'}, node(0.5, 0.5)),
    ]
    layers = seamarks.seamark_layers(items, BBOX, 'OSM', untagged=False)
    assert list(layers) == ['MARCUL'] and len(layers['MARCUL']) == 1


def test_a_turbine_gives_way_only_to_the_shom_landmark_at_its_place():
    charted = seamarks.shom_aids({'BOYLAT': [(node(0.5, 0.5), {}, None)], 'LNDMRK': [(node(0.5, 0.6), {}, None)]})
    turbine = {'power': 'generator', 'generator:source': 'wind'}
    tagged = {**turbine, 'seamark:type': 'landmark', 'seamark:landmark:category': 'windmotor'}
    items = [(turbine, node(0.5, 0.5)), (turbine, node(0.5, 0.6 + 100 / 111320)), (tagged, node(0.5, 0.5))]
    kept = seamarks.seamark_layers(items, BBOX, 'OSM', charted)['LNDMRK']
    # A seamark-tagged turbine beside a Shom buoy stays too: only a landmark takes its place.
    assert [(g.GetX(), g.GetY()) for g, _, _ in kept] == [(0.5, 0.5), (0.5, 0.5)]
    assert seamarks.seamark_layers(items, BBOX, 'OSM', charted, turbines=False) == {}


def test_seamark_tags_win_over_the_plain_tags():
    tags = {'seamark:type': 'landmark', 'seamark:landmark:category': 'tower', 'generator:source': 'wind'}
    assert seamarks.as_seamark(tags) == {**tags, seamarks.TURBINE: True}
    buoy = {'seamark:type': 'buoy_lateral'}
    assert seamarks.as_seamark(buoy) is buoy
    assert seamarks.as_seamark({'power': 'line'}) is None
    cable = {'power': 'cable', 'location': 'underwater', 'seamark:cable_submarine:category': 'transmission'}
    assert seamarks.as_seamark(cable)['seamark:cable_submarine:category'] == 'transmission'
    turbine = {'generator:source': 'wind', 'seamark:landmark:category': 'chimney'}
    assert seamarks.as_seamark(turbine)['seamark:landmark:category'] == 'chimney'


def test_an_ftia_aid_in_the_chart_takes_the_place_of_an_osm_aid(tmp_path):
    wfs, charts = tmp_path / 'wfs', tmp_path / 'chart'
    wfs.mkdir()
    charts.mkdir()
    mile = 1852 / 111320
    ftia_aid = {
        'type': 'Feature',
        'id': 'ftia-aid.1-e0n0',
        'properties': {'CATLAM': 1},
        'geometry': {'type': 'Point', 'coordinates': [-0.5 * mile, 0.5]},
    }
    (charts / chart.file_name(1, 'BOYLAT', 'ftia-aids-e-1n0')).write_text(json.dumps({'features': [ftia_aid]}))
    classes, attributes = build_unit.load_s57_tables()
    charted = build_unit.shom_aids_near(str(wfs), attributes, classes, (0.0, 0.0, 1.0, 1.0), str(charts))
    items = [
        ({'seamark:type': 'buoy_lateral'}, node(0.1 * mile, 0.5)),
        ({'seamark:type': 'buoy_lateral'}, node(0.1 * mile, 0.6)),
    ]
    kept = seamarks.seamark_layers(items, BBOX, 'OSM', charted)['BOYLAT']
    assert [round(g.GetY(), 1) for g, _, _ in kept] == [0.6]


def test_bridges_and_overhead_cables_keep_their_clearances():
    bridge = {
        'seamark:type': 'bridge',
        'seamark:name': 'Swing bridge',
        'seamark:bridge:category': 'swing',
        'seamark:bridge:clearance_height_closed': '3.2',
        'seamark:bridge:clearance_height_open': '25',
        'seamark:bridge:clearance_width': '12',
    }
    cable = {
        'seamark:type': 'cable_overhead',
        'seamark:cable_overhead:category': 'power',
        'seamark:cable_overhead:vertical_clearance': '22',
        'seamark:cable_overhead:vertical_clearance_safe': '18.5',
    }
    span = ogr.CreateGeometryFromWkt('LINESTRING (0.2 0.5, 0.3 0.5)')
    layers = seamarks.seamark_layers([(bridge, span), (cable, span.Clone())], BBOX, 'OSM')
    [(_, swing, _)] = layers['BRIDGE']
    assert swing == {
        'OBJNAM': 'Swing bridge',
        'CATBRG': '3',
        'VERCCL': 3.2,
        'VERCOP': 25,
        'HORCLR': 12,
        'INFORM': 'OSM',
    }
    [(_, power, _)] = layers['CBLOHD']
    assert power == {'CATCBL': '1', 'VERCLR': 22, 'VERCSA': 18.5, 'INFORM': 'OSM'}


def test_locks_and_gates_are_charted_with_their_clearances():
    basin = {'seamark:type': 'lock_basin', 'seamark:name': 'Sas Saint-Nicolas'}
    gate = {
        'seamark:type': 'gate',
        'seamark:gate:category': 'lock',
        'seamark:gate:clearance_width': '12.5',
        'seamark:gate:clearance_height_closed': '4',
    }
    outline = ogr.CreateGeometryFromWkt('POLYGON ((0.2 0.5, 0.3 0.5, 0.3 0.51, 0.2 0.51, 0.2 0.5))')
    ring = ogr.CreateGeometryFromWkt('LINESTRING (0.2 0.5, 0.3 0.5, 0.3 0.51, 0.2 0.51, 0.2 0.5)')
    across = ogr.CreateGeometryFromWkt('POINT (0.2 0.505)')
    layers = seamarks.seamark_layers([(basin, outline), (basin, ring), (gate, across)], BBOX, 'OSM')
    # osmium exports a closed way both as its ring and as its area: the basin is charted once, as its area.
    [(area, lock, _)] = layers['LOKBSN']
    assert area.GetDimension() == 2
    assert lock == {'OBJNAM': 'Sas Saint-Nicolas', 'INFORM': 'OSM'}
    [(_, lock_gate, _)] = layers['GATCON']
    assert lock_gate == {'CATGAT': '4', 'HORCLR': 12.5, 'VERCCL': 4, 'INFORM': 'OSM'}


def test_bridges_locks_and_gates_keep_the_vhf_channel_to_call_them_on():
    span = ogr.CreateGeometryFromWkt('LINESTRING (0.2 0.5, 0.3 0.5)')
    outline = ogr.CreateGeometryFromWkt('POLYGON ((0.2 0.5, 0.3 0.5, 0.3 0.51, 0.2 0.51, 0.2 0.5))')
    items = [
        ({'seamark:type': 'bridge', 'vhf': '80'}, span),
        ({'seamark:type': 'lock_basin', 'seamark:lock_basin:channel': 'Ch 18 / 22'}, outline),
        ({'seamark:type': 'gate', 'vhf': 'none'}, ogr.CreateGeometryFromWkt('POINT (0.2 0.505)')),
        ({'seamark:type': 'cable_overhead', 'vhf': '16'}, span.Clone()),
    ]
    layers = seamarks.seamark_layers(items, BBOX, 'OSM')
    assert [a['COMCHA'] for _, a, _ in layers['BRIDGE']] == ['80']
    assert [a['COMCHA'] for _, a, _ in layers['LOKBSN']] == ['18,22']
    assert ['COMCHA' in a for _, a, _ in layers['GATCON'] + layers['CBLOHD']] == [False, False]


def test_calling_in_points_carry_their_channel_direction_and_traffic():
    line = ogr.CreateGeometryFromWkt('LINESTRING (0.2 0.5, 0.3 0.5)')
    items = [
        (
            {
                'seamark:type': 'calling-in_point',
                'seamark:name': 'Nr 3',
                'seamark:calling-in_point:channel': '14',
                'seamark:calling-in_point:traffic_flow': 'two-way',
                'seamark:calling-in_point:orientation': '125',
            },
            ogr.CreateGeometryFromWkt('POINT (0.25 0.5)'),
        ),
        ({'seamark:type': 'calling-in_point', 'vhf': '20'}, line),
    ]
    layers = seamarks.seamark_layers(items, BBOX, 'OSM')
    assert [(g.GetDimension(), a) for g, a, _ in layers['RDOCAL']] == [
        (0, {'OBJNAM': 'Nr 3', 'ORIENT': 125, 'TRAFIC': 4, 'COMCHA': '14', 'INFORM': 'OSM'}),
        (1, {'COMCHA': '20', 'INFORM': 'OSM'}),
    ]


def test_vhf_channels_are_read_from_how_they_are_written():
    assert seamarks.channels('16;69') == '16,69'
    assert seamarks.channels('VHF 9, 16') == '9,16'
    assert seamarks.channels('M, 80') == 'M,80'
    assert seamarks.channels('M2') == 'M2'
    assert seamarks.channels('18 18') == '18'
    assert seamarks.channels('Ch18/22') == '18,22'
    assert seamarks.channels('VHF18') == '18'
    assert seamarks.channels('CH 9') == '9'
    assert seamarks.channels('18X, 123, A1') is None
    assert seamarks.channels('none') is None
    assert seamarks.channels(None) is None


def test_harbours_and_small_craft_facilities_are_charted_with_their_category_and_channel():
    basin = ogr.CreateGeometryFromWkt('POLYGON ((0.2 0.5, 0.21 0.5, 0.21 0.51, 0.2 0.51, 0.2 0.5))')
    items = [
        ({'seamark:type': 'harbour', 'seamark:harbour:category': 'marina', 'name': 'Port Moselle', 'vhf': '67'}, basin),
        ({'leisure': 'marina', 'name': 'Marina de Boulari'}, ogr.CreateGeometryFromWkt('POINT (0.3 0.5)')),
        (
            {'seamark:type': 'small_craft_facility', 'seamark:small_craft_facility:category': 'fuel_station;water_tap'},
            ogr.CreateGeometryFromWkt('POINT (0.205 0.505)'),
        ),
    ]
    layers = seamarks.seamark_layers(items, BBOX, 'OSM')
    harbours = [(g.GetDimension(), a) for g, a, _ in layers['HRBFAC']]
    assert harbours == [
        (2, {'OBJNAM': 'Port Moselle', 'CATHAF': '5', 'COMCHA': '67', 'INFORM': 'OSM'}),
        (0, {'OBJNAM': 'Marina de Boulari', 'CATHAF': '5', 'INFORM': 'OSM'}),
    ]
    assert [a['CATSCF'] for _, a, _ in layers['SMCFAC']] == ['13,12']


def test_an_osm_harbour_gives_way_to_a_charted_one_and_names_it():
    basin = square(0.2, 0.5, 0.205, 0.505)
    items = [
        ({'seamark:type': 'harbour', 'name': 'Port Moselle', 'vhf': '67'}, basin),
        ({'seamark:type': 'harbour', 'name': 'Boulari'}, node(0.3, 0.5)),
        ({'seamark:type': 'harbour', 'name': 'Touho'}, node(0.4, 0.5)),
        ({'seamark:type': 'harbour', 'name': 'Touho Est'}, node(0.4005, 0.5021)),
        ({'seamark:type': 'harbour', 'name': 'Touho Nord'}, node(0.4, 0.502)),
    ]
    inside = (node(0.204, 0.504), {'CATHAF': '5'}, 'hrbfac.1')
    named = (node(0.401, 0.5), {'OBJNAM': 'Darse de Touho'}, 'hrbfac.2')
    unnamed = (node(0.4, 0.5021), {'CATHAF': '5'}, 'hrbfac.3')
    charted = {'HRBFAC': [inside, named, unnamed]}
    facilities = seamarks.ChartedFacilities(charted)
    kept = seamarks.seamark_layers(items, BBOX, 'OSM', facilities=facilities)['HRBFAC']
    assert [a['OBJNAM'] for _, a, _ in kept] == ['Boulari']
    layers = {'HRBFAC': [(g.Clone(), dict(a), r) for g, a, r in charted['HRBFAC']]}
    facilities.name(layers, items)
    assert [a for _, a, _ in layers['HRBFAC']] == [
        {'CATHAF': '5', 'OBJNAM': 'Port Moselle', 'COMCHA': '67'},
        {'OBJNAM': 'Darse de Touho'},
        # The nearest OSM harbour names it, whichever is read first.
        {'CATHAF': '5', 'OBJNAM': 'Touho Nord'},
    ]


def test_each_charted_harbour_is_named_by_its_own_osm_one():
    # Alike and overlapping, the two charted basins are told apart by id.
    west, east = square(0.2, 0.5, 0.206, 0.504), square(0.204, 0.5, 0.21, 0.504)
    charted = {'HRBFAC': [(west, {'CATHAF': '5'}, 'hrbfac.1'), (east, {'CATHAF': '5'}, 'hrbfac.2')]}
    items = [
        ({'seamark:type': 'harbour', 'name': 'Ouest'}, node(0.201, 0.502)),
        ({'seamark:type': 'harbour', 'name': 'Est'}, node(0.209, 0.502)),
    ]
    layers = {'HRBFAC': [(g.Clone(), dict(a), r) for g, a, r in charted['HRBFAC']]}
    layers['HRBFAC'].append((west.Clone(), {'CATHAF': '5'}, None))
    seamarks.ChartedFacilities(charted).name(layers, items)
    # One without an id is no charted one's.
    assert [a.get('OBJNAM') for _, a, _ in layers['HRBFAC']] == ['Ouest', 'Est', None]


def test_a_charted_harbour_too_large_to_be_read_whole_is_left_unnamed():
    mile = 1852 / 111320
    basin = square(0.2, 0.5, 0.2 + mile, 0.501)
    charted = {'HRBFAC': [(basin, {'CATHAF': '5'}, 'hrbfac.1')]}
    items = [({'seamark:type': 'harbour', 'name': 'Ouest'}, node(0.201, 0.5005))]
    layers = {'HRBFAC': [(basin.Clone(), {'CATHAF': '5'}, 'hrbfac.1')]}
    seamarks.ChartedFacilities(charted).name(layers, items)
    assert 'OBJNAM' not in layers['HRBFAC'][0][1]


def test_a_long_marina_stands_for_a_charted_harbour_just_past_its_far_end():
    marina = square(0.2, 0.5, 0.2 + 1000 / 111320, 0.5001)
    beyond = node(0.2 + 1100 / 111320, 0.50005)
    facilities = seamarks.ChartedFacilities({'HRBFAC': [(beyond, {}, 'hrbfac.1')]})
    assert facilities.is_charted('HRBFAC', marina)
    assert not facilities.is_charted('HRBFAC', square(0.2, 0.5, 0.2 + 700 / 111320, 0.5001))


def test_units_judge_an_osm_harbour_they_share_alike(tmp_path):
    mile = 1852 / 111320
    west, east = (-1.0, 0.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0)
    # A charted harbour more than a mile past the west unit, at the far end of each marina.
    shom = {'type': 'Feature', 'properties': {}, 'geometry': {'type': 'Point', 'coordinates': [1.2 * mile, 0.5]}}
    (tmp_path / 'INFORMATIONS_PORTUAIRES_BDD_WFS__hrbfac_point.json').write_text(json.dumps({'features': [shom]}))
    classes, attributes = build_unit.load_s57_tables()
    marinas = [
        ({'leisure': 'marina', 'name': 'Port du Sud'}, square(-0.001, 0.499, 1.25 * mile, 0.501)),
        ({'leisure': 'marina', 'name': 'Port du Nord'}, square(0.9 * mile, 0.499, 1.25 * mile, 0.501)),
    ]
    for box in (west, east):
        charted = build_unit.charted_near(
            str(tmp_path), attributes, classes, box, None, seamarks.FACILITY_CLASSES, whole=True
        )
        facilities = seamarks.ChartedFacilities(charted)
        layers = seamarks.seamark_layers(marinas, build_unit.bbox_polygon(*box), 'OSM', facilities=facilities)
        # Too long to be judged alike, the first stays in both; the second is the charted one.
        assert [a['OBJNAM'] for _, a, _ in layers.get('HRBFAC', ())] == ['Port du Sud']


def test_a_harbour_far_north_gives_way_by_metres_not_degrees():
    lat = 75.0
    charted = {'SMCFAC': [(node(10.0, lat), {}, None)]}
    facilities = seamarks.ChartedFacilities(charted)
    # 0.01 degree of longitude is about 290 m there, 0.003 of latitude about 330 m.
    assert facilities.is_charted('SMCFAC', node(10.01, lat))
    assert not facilities.is_charted('SMCFAC', node(10.0, lat + 0.003))
    assert not facilities.is_charted('HRBFAC', node(10.0, lat))


def test_a_charted_harbour_outline_far_north_is_as_far_as_it_is(tmp_path):
    lat = 85.0
    north = 3200 / 111320
    outline = square(10.0, lat + north, 10.01, lat + north + 0.001)
    assert not seamarks.ChartedFacilities({'HRBFAC': [(outline, {}, None)]}).is_charted('HRBFAC', node(10.005, lat))
    near = square(10.0, lat + 0.002, 10.01, lat + 0.003)
    assert seamarks.ChartedFacilities({'HRBFAC': [(near, {}, None)]}).is_charted('HRBFAC', node(10.005, lat))
    shom = {'type': 'Feature', 'properties': {}, 'geometry': json.loads(outline.ExportToJson())}
    (tmp_path / 'INFORMATIONS_PORTUAIRES_BDD_WFS__hrbfac_polygon.json').write_text(json.dumps({'features': [shom]}))
    classes, attributes = build_unit.load_s57_tables()
    harbour = square(10.004, lat - 0.0005, 10.006, lat + 0.0005)
    # The outline lies beyond the southern unit's window and inside the northern one's.
    south, north_box = (9.9, lat - 0.1, 10.1, lat), (9.9, lat, 10.1, lat + 0.1)
    seen = []
    for box in (south, north_box):
        charted = build_unit.charted_near(
            str(tmp_path), attributes, classes, box, None, seamarks.FACILITY_CLASSES, whole=True
        )
        seen.append(len(charted.get('HRBFAC', ())))
        layers = seamarks.seamark_layers(
            [({'seamark:type': 'harbour'}, harbour)],
            build_unit.bbox_polygon(*box),
            'OSM',
            facilities=seamarks.ChartedFacilities(charted),
        )
        assert len(layers['HRBFAC']) == 1
    assert seen == [0, 1]


def test_each_unit_names_a_charted_harbour_from_all_of_it(tmp_path):
    mile = 1852 / 111320
    # Its western end reaches the west unit; the rest lies past that unit's mile.
    basin = square(-0.0001, 0.499, 3 * mile, 0.4995)
    shom = {'type': 'Feature', 'id': 'hrbfac.1', 'properties': {}, 'geometry': json.loads(basin.ExportToJson())}
    (tmp_path / 'INFORMATIONS_PORTUAIRES_BDD_WFS__hrbfac_polygon.json').write_text(json.dumps({'features': [shom]}))
    classes, attributes = build_unit.load_s57_tables()
    items = [({'seamark:type': 'harbour', 'name': 'Ouest'}, node(0.0, 0.4993))]
    for box in ((-1.0, 0.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0)):
        charted = build_unit.charted_near(
            str(tmp_path), attributes, classes, box, None, seamarks.FACILITY_CLASSES, whole=True
        )
        [(seen, _, _)] = charted['HRBFAC']
        assert seen.GetArea() == pytest.approx(basin.GetArea())
        layers = {'HRBFAC': [(basin.Clone(), {}, 'hrbfac.1')]}
        seamarks.ChartedFacilities(charted).name(layers, items)
        # Too large to be read whole by every unit it reaches: neither names it.
        assert 'OBJNAM' not in layers['HRBFAC'][0][1]


def test_only_a_chart_harbour_shown_at_every_zoom_stands_for_an_osm_one_but_each_is_named(tmp_path):
    classes, attributes = build_unit.load_s57_tables()
    box = (0.0, 0.0, 1.0, 1.0)
    for band, ident in ((1, 'small-scale'), (4, 'berthing')):
        feature = {
            'type': 'Feature',
            'id': ident,
            'properties': {},
            'geometry': json.loads(node(0.5, 0.5).ExportToJson()),
        }
        (tmp_path / f'{band}__HRBFAC__{ident}.json').write_text(json.dumps({'features': [feature]}))
    charted = build_unit.charted_near(
        str(tmp_path / 'wfs'),
        attributes,
        classes,
        box,
        str(tmp_path),
        seamarks.FACILITY_CLASSES,
        whole=True,
        every_zoom=True,
    )
    # The berthing-scale harbour shows from z15 only, so below it the OSM one is all there is.
    assert [(ident, shown is not None) for _, _, ident, shown in charted['HRBFAC']] == [
        ('small-scale', True),
        ('berthing', False),
    ]
    facilities = seamarks.ChartedFacilities(charted)
    assert facilities.is_charted('HRBFAC', node(0.5, 0.5))
    # It still names the charted one, whatever zooms that one shows at.
    layers = {'HRBFAC': [(node(0.5, 0.5), {}, 'berthing')]}
    facilities.name(layers, [({'seamark:type': 'harbour', 'name': 'Quay'}, node(0.5, 0.5))])
    assert layers['HRBFAC'][0][1] == {'OBJNAM': 'Quay'}


def test_a_chart_harbour_stands_for_an_osm_one_only_where_no_larger_scale_takes_over(tmp_path):
    classes, attributes = build_unit.load_s57_tables()
    # About 2.2 km long, too large to be named; its part shown at every zoom
    # is about 560 m square, small enough on its own.
    harbour = build_unit.bbox_polygon(0.4, 0.5, 0.42, 0.505)
    finer = build_unit.bbox_polygon(0.405, 0.0, 1.0, 1.0)

    def save(band, objl, ident, geom, **props):
        feature = {'type': 'Feature', 'id': ident, 'properties': props, 'geometry': json.loads(geom.ExportToJson())}
        (tmp_path / f'{band}__{objl}__{ident}.json').write_text(json.dumps({'features': [feature]}))

    save(1, 'HRBFAC', 'basin', harbour)
    save(3, 'M_COVR', 'approach', finer, catcov=1)
    charted = build_unit.charted_near(
        str(tmp_path / 'wfs'),
        attributes,
        classes,
        (0.0, 0.0, 1.0, 1.0),
        str(tmp_path),
        seamarks.FACILITY_CLASSES,
        whole=True,
        every_zoom=True,
    )
    # From z13 the approach chart takes over all but the western end, where
    # the basin is not drawn, so only that end stands for an OSM harbour.
    [(whole, _, _, shown)] = charted['HRBFAC']
    assert whole.GetArea() == pytest.approx(harbour.GetArea())
    assert shown.GetArea() == pytest.approx(harbour.GetArea() / 4)
    assert shown.Within(build_unit.bbox_polygon(0.4, 0.5, 0.405, 0.505).Buffer(1e-9))
    assert seamarks.span_m(shown) < seamarks.LARGEST_JUDGED_FACILITY_M <= seamarks.span_m(whole)
    facilities = seamarks.ChartedFacilities(charted)
    assert facilities.is_charted('HRBFAC', node(0.402, 0.502))
    assert not facilities.is_charted('HRBFAC', node(0.415, 0.502))
    # Naming judges the whole basin, too large for every unit to read: unnamed.
    layers = {'HRBFAC': [(harbour.Clone(), {}, 'basin')]}
    facilities.name(layers, [({'seamark:type': 'harbour', 'name': 'Ouest'}, node(0.402, 0.502))])
    assert 'OBJNAM' not in layers['HRBFAC'][0][1]


def test_a_point_chart_harbour_a_larger_scale_takes_over_stands_for_no_osm_one(tmp_path):
    classes, attributes = build_unit.load_s57_tables()

    def save(band, objl, ident, geom, **props):
        feature = {'type': 'Feature', 'id': ident, 'properties': props, 'geometry': json.loads(geom.ExportToJson())}
        (tmp_path / f'{band}__{objl}__{ident}.json').write_text(json.dumps({'features': [feature]}))

    save(1, 'HRBFAC', 'harbour', node(0.5, 0.5))
    save(3, 'M_COVR', 'approach', build_unit.bbox_polygon(0.4, 0.4, 0.6, 0.6), catcov=1)
    charted = build_unit.charted_near(
        str(tmp_path / 'wfs'),
        attributes,
        classes,
        (0.0, 0.0, 1.0, 1.0),
        str(tmp_path),
        seamarks.FACILITY_CLASSES,
        whole=True,
        every_zoom=True,
    )
    [(_, _, _, shown)] = charted['HRBFAC']
    assert shown is None


def test_a_metre_matched_fits_the_window_read_in_degrees():
    # A charted harbour SAME_FACILITY_M due north of an OSM one lies inside the
    # aid window the OSM one is read in, on the same scale.
    lat = 0.0
    osm = node(0.0, lat)
    charted = node(0.0, lat + seamarks.SAME_FACILITY_M / seamarks.METRES_PER_DEGREE)
    assert seamarks.metres_between(square(-0.0001, -0.0001, 0.0001, 0.0001), charted) == pytest.approx(
        seamarks.SAME_FACILITY_M - 0.0001 * seamarks.METRES_PER_DEGREE, rel=1e-6
    )
    assert seamarks.metres_between(osm, charted) == pytest.approx(seamarks.SAME_FACILITY_M)


def test_an_osm_bridge_gives_way_to_a_charted_one_where_both_chart_it():
    span = ogr.CreateGeometryFromWkt('LINESTRING (0.2 0.5, 0.3 0.5)')
    charted = ogr.CreateGeometryFromWkt('LINESTRING (0.25 0.499, 0.25 0.501)')
    elsewhere = seamarks.outlined_in({'BRIDGE': [(charted, {'VERCLR': 16}, 'ftia-bridge.1')]})
    tags = {'seamark:type': 'bridge', 'seamark:bridge:clearance_height': '15'}
    [(kept, _, _)] = seamarks.seamark_layers([(tags, span)], BBOX, 'OSM', outlined_elsewhere=elsewhere)['BRIDGE']
    # What is left lies more than SAME_OUTLINE_DEG from the charted bridge.
    assert kept.Distance(charted) >= seamarks.SAME_OUTLINE_DEG - 1e-9


def test_clearances_are_read_in_metres_and_a_unit_not_read_is_left_out():
    assert seamarks.metres('12') == 12
    assert seamarks.metres('12.5 m') == 12.5
    assert seamarks.metres('12,5') == 12.5
    # A length in metres stands as tagged, to its last decimal.
    assert seamarks.metres('3.456') == 3.456
    assert seamarks.metres('3.456 m') == 3.456
    # Feet, and feet and inches, as OSM writes them, cut to the centimetre below: 60 ft is 18.288 m.
    assert seamarks.metres('40 ft') == 12.19
    assert seamarks.metres("60'") == 18.28
    assert seamarks.metres('12\'5"') == 3.78
    assert seamarks.metres('250 cm') == 2.5
    assert seamarks.metres('115 cm') == 1.15
    assert seamarks.metres('0.0035 km') == 3.5
    # Read as metres these would show more clearance than there is: left unstated instead.
    assert seamarks.metres('12 yd') is None
    assert seamarks.metres('5 in') is None
    assert seamarks.metres('12;14') is None


def test_overhead_cables_take_the_documented_keys_and_may_be_mapped_on_a_node():
    tags = {
        'seamark:type': 'cable_overhead',
        'seamark:cable_overhead:clearance_height': "60'",
        'seamark:cable_overhead:clearance_height_safe': '15',
    }
    layers = seamarks.seamark_layers([(tags, node(0.5, 0.5))], BBOX, 'OSM')
    [(geom, attrs, _)] = layers['CBLOHD']
    assert geom.GetDimension() == 0
    assert attrs == {'VERCLR': 18.28, 'VERCSA': 15, 'INFORM': 'OSM'}
    drawbridge = {'seamark:type': 'bridge', 'seamark:bridge:category': 'drawbridge'}
    [(_, bridge, _)] = seamarks.seamark_layers([(drawbridge, node(0.4, 0.4))], BBOX, 'OSM')['BRIDGE']
    assert bridge['CATBRG'] == '7'


def test_a_dolphin_is_charted_only_in_open_water():
    dolphin = {'seamark:type': 'mooring', 'seamark:mooring:category': 'dolphin'}
    quay = build_unit.bbox_polygon(0.0, 0.8, 1.0, 1.0)
    items = [(dolphin, node(0.5, 0.5)), (dolphin, node(0.5, 0.8 - 10 / 111320)), (dolphin, node(0.5, 0.9))]
    kept = seamarks.seamark_layers(items, BBOX, 'OSM', on_land=quay.Intersects)['MORFAC']
    assert [(g.GetX(), g.GetY(), a['CATMOR']) for g, a, _ in kept] == [(0.5, 0.5, '1')]
    assert seamarks.seamark_layers(items, BBOX, 'OSM') == {}


def test_a_dolphins_clearance_is_measured_in_metres_far_north():
    dolphin = {'seamark:type': 'mooring', 'seamark:mooring:category': 'dolphin'}
    metres_east = 111320 * math.cos(math.radians(60.0))
    quay = build_unit.bbox_polygon(10.0, 59.9, 10.01, 60.1)
    near, clear = 10.0 - 20 / metres_east, 10.0 - 40 / metres_east
    items = [(dolphin, node(near, 60.0)), (dolphin, node(clear, 60.0))]
    box = build_unit.bbox_polygon(9.9, 59.9, 10.1, 60.1)
    kept = seamarks.seamark_layers(items, box, 'OSM', on_land=quay.Intersects)['MORFAC']
    assert [round(g.GetX(), 9) for g, _, _ in kept] == [round(clear, 9)]


def test_a_dolphins_clearance_reaches_the_full_distance_between_corners():
    point = node(0.0, 0.0)
    area = seamarks.around(point, 30.0)
    for i in range(64):
        angle = 2 * math.pi * i / 64
        reach = 29.99 / 111320
        assert area.Contains(node(reach * math.cos(angle), reach * math.sin(angle)))


def test_restrictions_cover_every_s57_value_openseamap_names():
    tags = {
        'seamark:type': 'restricted_area',
        'seamark:restricted_area:restriction': (
            'no_anchoring; no_discharging;no_lightering;no_stopping;restricted_speed;no_berthing'
        ),
    }
    items = [(tags, square(0.4, 0.4, 0.5, 0.5))]
    assert seamarks.seamark_layers(items, BBOX, 'OSM')['RESARE'][0][1]['RESTRN'] == '1,16,23,25,27'


def test_an_invalid_area_is_repaired_before_it_is_cut():
    # A ring crossing itself, as some of EMODnet's outlines do: GEOS refuses
    # to cut it as it stands.
    bowtie = ogr.CreateGeometryFromWkt('POLYGON ((0.1 0.1,0.5 0.5,0.5 0.1,0.1 0.5,0.1 0.1))')
    charted = {'MIPARE': [(square(0.1, 0.1, 0.2, 0.5), {}, None)]}
    geom = seamarks.outlined_in(charted)('MIPARE', bowtie)
    assert geom.IsValid() and geom.GetDimension() == 2
    rest = bowtie.MakeValid().Difference(square(0.1, 0.1, 0.2 + seamarks.SAME_OUTLINE_DEG, 0.5))
    assert abs(geom.GetArea() - rest.GetArea()) < 1e-9
