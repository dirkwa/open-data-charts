from odc import rws_fis

ROUTE = {'type': 'LineString', 'coordinates': [[4.0, 51.99], [4.0, 52.01]]}


def opening(ident, kind, lon, width, closed, opened=None):
    return {
        'type': 'Feature',
        'geometry': {'type': 'Point', 'coordinates': [lon, 52.0]},
        'properties': {
            'id': ident,
            'name': f'Doorvaartopening {ident}',
            'type': kind,
            'width': width,
            'clearanceheightclosed': closed,
            'clearanceheightopened': opened,
        },
    }


def layers(**found):
    return {'openings': [], 'cables': [], 'pipes': [], 'chambers': [], 'routes': [], 'calling_in_points': [], **found}


def test_a_fixed_opening_is_drawn_across_the_route_through_it_with_its_clearance():
    [(objl, f)] = rws_fis.objects(
        layers(openings=[opening(1, 'VST', 4.0, 20, 8.3)], routes=[{'properties': {'id': 1}, 'geometry': ROUTE}])
    )
    assert objl == 'BRIDGE'
    assert f['geometry']['type'] == 'LineString'
    a, b = f['geometry']['coordinates']
    # 10 m either side of the route: half the opening's width.
    assert round(rws_fis.ftia.distance(a, b, rws_fis.ftia.Frame(*a))) == 20
    assert f['properties'] == {
        'CATBRG': 1,
        'OBJNAM': 'Doorvaartopening 1',
        'VERCLR': 8.3,
        'HORCLR': 20,
        'INFORM': 'vertical clearance 8.3 m above design high water (Rijkswaterstaat FIS)',
    }


def test_an_opening_beside_the_route_is_a_point_and_a_movable_one_keeps_closed_and_open():
    route = {'properties': {'id': 1}, 'geometry': ROUTE}
    beside = opening(2, 'VST', 4.002, 20, 3)
    lifting = opening(3, 'HEF', 4.0, 12, 4.5, 30)
    found = dict((f['id'], f) for _, f in rws_fis.objects(layers(openings=[beside, lifting], routes=[route])))
    assert found['fis-opening.2']['geometry']['type'] == 'Point'
    assert found['fis-opening.3']['properties']['CATBRG'] == 4
    assert found['fis-opening.3']['properties']['VERCCL'] == 4.5
    assert found['fis-opening.3']['properties']['VERCOP'] == 30
    assert 'VERCLR' not in found['fis-opening.3']['properties']


def test_a_barrier_opening_is_no_bridge_and_cables_and_chambers_keep_their_figures():
    barrier = opening(4, 'OKW', 4.0, 50, 10)
    cable = {
        'geometry': {'type': 'Point', 'coordinates': [4.0, 52.0]},
        'properties': {'id': 5, 'name': 'Hoogspanningslijn', 'type': 'POWER_LINE', 'clearanceheight': 35.8},
    }
    ring = [[4.0, 52.0], [4.001, 52.0], [4.001, 52.0002], [4.0, 52.0002], [4.0, 52.0]]
    chamber = {
        'geometry': {'type': 'Polygon', 'coordinates': [ring]},
        'properties': {'id': 6, 'name': 'Sluiskolk', 'length': 120, 'width': 12.5},
    }
    found = rws_fis.objects(layers(openings=[barrier], cables=[cable], chambers=[chamber]))
    assert [objl for objl, _ in found] == ['CBLOHD', 'LOKBSN']
    assert found[0][1]['properties']['CATCBL'] == 1
    assert found[0][1]['properties']['VERCLR'] == 35.8
    assert found[0][1]['geometry']['type'] == 'Point'
    assert found[1][1]['properties'] == {
        'OBJNAM': 'Sluiskolk',
        'HORLEN': 120,
        'HORWID': 12.5,
        'INFORM': 'Rijkswaterstaat FIS',
    }


def test_an_object_across_the_region_edge_is_kept_whichever_end_lies_outside():
    bounds = (4.0, 52.0, 5.0, 53.0)
    across = {'type': 'LineString', 'coordinates': [[3.999, 52.5], [4.001, 52.5]]}
    reversed_ = {'type': 'LineString', 'coordinates': [[4.001, 52.5], [3.999, 52.5]]}
    outside = {'type': 'Point', 'coordinates': [3.9, 52.5]}
    assert rws_fis.within(across, bounds)
    assert rws_fis.within(reversed_, bounds)
    assert not rws_fis.within(outside, bounds)


def test_a_calling_in_point_keeps_its_channels_traffic_and_direction():
    def point(ident, channels, traffic, orientation):
        return {
            'geometry': {'type': 'Point', 'coordinates': [5.77393916, 53.18524762]},
            'properties': {
                'id': ident,
                'name': 'Meldpunt spoorbrug HRMK',
                'vhfchannels': channels,
                'radiotraffic': traffic,
                'radioorientation': orientation,
            },
        }

    found = rws_fis.objects(
        layers(calling_in_points=[point(2, '["20", "10"]', 'INBOUND', 155.6), point(1, '[]', 'TWO_WAY', 0.0)])
    )
    assert [(objl, f['id'], f['properties']) for objl, f in found] == [
        (
            'RDOCAL',
            'fis-calling-in.1',
            {'OBJNAM': 'Meldpunt spoorbrug HRMK', 'TRAFIC': 4, 'INFORM': 'Rijkswaterstaat FIS'},
        ),
        (
            'RDOCAL',
            'fis-calling-in.2',
            {
                'OBJNAM': 'Meldpunt spoorbrug HRMK',
                'COMCHA': '20,10',
                'TRAFIC': 1,
                'ORIENT': 155.6,
                'INFORM': 'Rijkswaterstaat FIS',
            },
        ),
    ]
