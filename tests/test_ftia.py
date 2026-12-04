import json
import math
import os
import urllib.parse

import pytest

from odc import chart, ftia, sources

CONTRACT = os.path.join(os.path.dirname(__file__), 'data', 'ftia-contract.json')


def point(x, y):
    return {'type': 'Point', 'coordinates': [x, y]}


def line(*coords):
    return {'type': 'LineString', 'coordinates': [list(c) for c in coords]}


def feature(props, geometry=None):
    return {'type': 'Feature', 'geometry': geometry, 'properties': props}


def metres(a, b):
    kx = ftia.METRES_PER_DEGREE * math.cos(math.radians((a[1] + b[1]) / 2))
    return math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * ftia.METRES_PER_DEGREE)


def test_the_contract_with_signalk_underkeel_holds():
    with open(CONTRACT, encoding='utf-8') as fh:
        contract = json.load(fh)
    made = [
        {'class': objl, 'id': f['id'], 'geometry': f['geometry'], 'properties': f['properties']}
        for objl, f in ftia.contract_objects(contract['input'])
    ]
    assert made == contract['objects']


def test_a_navigation_line_states_its_sweep_draught_and_fairways():
    fairways = ftia.register(
        [
            feature({'jnro': 3535, 'nimifi': 'Paraisten väylä', 'nimisv': 'Pargas farled', 'vaylaluokkakoodi': 2}),
            feature({'jnro': 3990, 'nimifi': 'Veneväylä', 'nimisv': 'Veneväylä', 'vaylaluokkakoodi': 6}),
        ]
    )
    lines = [
        feature(
            {
                'navigointilinjaid': 1,
                'jnro': '3535\\n3990',
                'mitoitussyvays': 2.4,
                'haraussyvyys': 2.7,
                'vertaustaso': 'Mw2014',
                'tosisuunta': 15.04,
                'irrotus_pvm': '2026-12-03T00:28:25Z',
            },
            line((22.3, 60.18, 0), (22.31, 60.2, 0)),
        ),
        feature({'navigointilinjaid': 2, 'jnro': '3535', 'mitoitussyvays': 0.0}, line((22.3, 60.18), (22.2, 60.18))),
    ]
    [(objl, swept), (_, unswept)] = ftia.line_objects(lines, [], fairways)
    assert objl == 'RECTRC'
    assert swept['geometry']['coordinates'] == [[22.3, 60.18], [22.31, 60.2]]
    props = swept['properties']
    assert props['TRAFIC'] == 4 and props['CATTRK'] == 2
    assert props['DRVAL1'] == 2.7 and props['DRAUGHT'] == 2.4
    assert props['FAIRWAY_CLASS'] == '2,6'
    assert props['OBJNAM'] == 'Paraisten väylä / Veneväylä'
    assert props['NOBJNM'] == 'Pargas farled / Veneväylä'
    # signalk-underkeel reads the level at the end of INFORM.
    assert props['INFORM'].endswith('swept to 2.7 m below MW2014')
    assert 'irrotus_pvm' not in props
    # 0 is the FTIA's way of stating no design draught.
    assert 'DRAUGHT' not in unswept['properties'] and 'DRVAL1' not in unswept['properties']
    assert unswept['properties']['INFORM'].endswith('not swept')


def test_a_line_a_leading_line_follows_is_a_track_on_fixed_marks():
    leading = [
        feature(
            {
                'taululinjaid': 7,
                'suunta': '92.4',
                'navigointilinjaid': (
                    '[11](navigointilinjat:navigointilinjaid=11)\\n[12](navigointilinjat:navigointilinjaid=12)'
                ),
            },
            {'type': 'MultiLineString', 'coordinates': [[[22.3, 60.18], [22.27, 60.181]]]},
        )
    ]
    lines = [feature({'navigointilinjaid': n}, line((22.3, 60.18), (22.27, 60.181))) for n in (11, 13)]
    found = ftia.line_objects(lines, leading, {})
    assert [(objl, f['properties'].get('CATTRK')) for objl, f in found] == [
        ('RECTRC', 1),
        ('RECTRC', 2),
        ('NAVLNE', None),
    ]
    navlne = found[2][1]['properties']
    assert navlne['CATNAV'] == 3 and navlne['ORIENT'] == 92.4


def test_restrictions_name_what_s57_names_and_say_the_rest():
    area = {'type': 'Polygon', 'coordinates': [[[22, 60], [22.1, 60], [22.1, 60.1], [22, 60]]]}
    found = ftia.restriction_objects(
        [
            feature(
                {
                    'id': 1,
                    'rajoitustyypit': '01, 02, 06',
                    'rajoitustyyppi': 'Nopeusrajoitus, Aallokon aiheuttamisen kielto, Ankkurin käyttökielto',
                    'suuruus': '10',
                    'lisatieto': 'Päätös on voimassa vuosittain 15.5.–30.9.',
                },
                area,
            ),
            feature({'id': 2, 'rajoitustyypit': '05', 'rajoitustyyppi': 'Moottorivoima kielletty'}, area),
        ]
    )
    speed, motor = (f['properties'] for _, f in found)
    assert speed['RESTRN'] == '1,13,27'
    assert speed['INFORM'] == 'Speed limit 10 km/h (5.4 kn); no wake; anchoring prohibited'
    assert (speed['PERSTA'], speed['PEREND']) == ('--0515', '--0930')
    assert speed['NINFOM'].startswith('Nopeusrajoitus')
    # A sailing boat or a rowing boat may still pass: restricted, not prohibited.
    assert motor['RESTRN'] == '8'


def test_a_bridge_is_drawn_across_the_line_it_stands_on_at_its_lowest_clearance():
    fairway = feature({'navigointilinjaid': 5}, line((22.3, 60.18), (22.3, 60.2)))
    signs = [
        feature({'id': 1, 'vlmlajityyppi': 15, 'rajoitusarvo': 12.0, 'nimifi': 'Silta'}, point(22.3015, 60.19)),
        feature({'id': 2, 'vlmlajityyppi': 11, 'rajoitusarvo': 5.0}, point(22.3015, 60.19)),
    ]
    bridges = [
        feature({'id': 9, 'nimi': 'Salmen silta', 'alittav_vayla_korkraj_vesiv': '12.6'}, point(22.3012, 60.1902))
    ]
    [(objl, bridge)] = ftia.clearance_objects(signs, bridges, [], [fairway])
    assert objl == 'BRIDGE'
    assert bridge['properties']['VERCLR'] == 12
    assert bridge['properties']['OBJNAM'] == 'Salmen silta'
    a, b = bridge['geometry']['coordinates']
    assert metres(a, b) == pytest.approx(2 * ftia.HALF_SPAN_M, abs=0.5)
    # Across the north-south line, centred on it.
    assert a[1] == pytest.approx(b[1], abs=1e-6)
    assert (a[0] + b[0]) / 2 == pytest.approx(22.3, abs=1e-6)


def test_a_bridge_signed_with_its_fairway_s_name_takes_the_register_s_name_near_it():
    fairway = '[4860: Herttoniemen väylä](vaylat:jnro=4860)'

    def sign(ident, x, name='Herttoniemen väylä'):
        props = {'id': ident, 'vlmlajityyppi': 15, 'rajoitusarvo': 20.0, 'nimifi': name, 'vaylan_nimi': fairway}
        return feature(props, point(x, 60.17))

    def register(ident, x, name, uses='Raittisilta', state='kaytossa'):
        props = {'id': ident, 'nimi': name, 'tila': state, 'kayttotarkoitukset_nimi': uses}
        return feature(props, point(x, 60.17))

    # Metres east of 25.0 along 60.17 N.
    def east(m):
        return 25.0 + m / (ftia.METRES_PER_DEGREE * math.cos(math.radians(60.17)))

    signs = [sign(1, east(0)), sign(2, east(2000)), sign(3, east(4000)), sign(4, east(6000), 'Sattisilta')]
    bridges = [
        register(10, east(250), 'Kruunuvuorensilta'),
        register(11, east(100), 'Puistosilta', state='purettu'),
        register(12, east(2050), 'Alikulkukäytävä', uses='Alikulkukäytävä'),
        register(13, east(2400), 'Kaukosilta', uses='Vesistösilta\\n\nRisteyssilta'),
        register(14, east(4050), 'Ratasilta', uses='Ratasilta'),
    ]
    named = {f['id']: f['properties'].get('OBJNAM') for _, f in ftia.clearance_objects(signs, bridges, [], [])}
    assert named == {
        'ftia-bridge.sign-1': 'Kruunuvuorensilta',
        # A bridge over land, or one beyond NAME_REACH_M, names no sign; the fairway's name is none.
        'ftia-bridge.sign-2': None,
        'ftia-bridge.sign-3': 'Ratasilta',
        # A sign's own name stands where the register names nothing.
        'ftia-bridge.sign-4': 'Sattisilta',
    }
    # The fairway's name is read from its label with or without the link.
    assert ftia.sign_name({'nimifi': 'Herttoniemen väylä', 'vaylan_nimi': '[ 4860 : Herttoniemen väylä]'}) is None


def test_a_bridge_far_from_any_line_is_a_disk_round_it():
    signs = [feature({'id': 1, 'vlmlajityyppi': 15, 'rajoitusarvo': 2.4}, point(22.2, 60.1))]
    [(_, bridge)] = ftia.clearance_objects(signs, [], [], [feature({'navigointilinjaid': 1}, line((23, 61), (23, 62)))])
    ring = bridge['geometry']['coordinates'][0]
    assert bridge['geometry']['type'] == 'Polygon' and ring[0] == ring[-1]
    assert all(metres(p, (22.2, 60.1)) == pytest.approx(ftia.OFF_LINE_M, abs=0.5) for p in ring)


def test_an_opening_bridge_takes_the_clearance_signed_beside_it_as_closed():
    span = {'type': 'Polygon', 'coordinates': [[[22.5, 60.4], [22.501, 60.4], [22.501, 60.4005], [22.5, 60.4]]]}
    signs = [feature({'id': 1, 'vlmlajityyppi': 15, 'rajoitusarvo': 5.0}, point(22.5005, 60.4012))]
    opening = [feature({'id': 3, 'nimi': 'Mustola', 'aluskorkeus': 24.5}, span)]
    [(_, bridge)] = ftia.clearance_objects(signs, [], opening, [])
    assert bridge['properties'] == {
        'CATBRG': 2,
        'OBJNAM': 'Mustola',
        'VERCCL': 5,
        'VERCOP': 24.5,
        'INFORM': 'Opening bridge; largest vessel air height 24.5 m',
    }


def test_a_lock_states_the_largest_vessel_it_takes():
    lock = {'type': 'Polygon', 'coordinates': [[[29.7, 62.6], [29.71, 62.6], [29.71, 62.61], [29.7, 62.6]]]}
    [(objl, found)] = ftia.lock_objects(
        [
            feature(
                {
                    'id': 1,
                    'nimi': 'Joensuu',
                    'aluspituus': 160.0,
                    'alusleveys': 11.8,
                    'alussyvyys': 2.4,
                    'aluskorkeus': 12,
                },
                lock,
            )
        ]
    )
    assert objl == 'LOKBSN'
    assert found['properties'] == {
        'OBJNAM': 'Joensuu',
        'HORLEN': 160,
        'HORWID': 11.8,
        'INFORM': 'Lock; largest vessel 160 × 11.8 m, draught 2.4 m, air height 12 m',
    }


def aid(ident, kind, sub, nav, **props):
    return feature(
        {
            'id': ident,
            'turvalaitenumero': str(ident),
            'turvalaitetyyppifi': kind,
            'alityyppi': sub,
            'navigointilajikoodi': nav,
            'toimintatilakoodi': 1,
            'huippumerkki': 'E',
            **props,
        },
        {'type': 'MultiPoint', 'coordinates': [[22.0 + ident / 1000, 60.0]]},
    )


def test_aids_are_buoys_beacons_and_landmarks_by_kind_and_mounting():
    found = ftia.aid_objects(
        [
            aid(1, 'Viitta', 'KELLUVA', 1, nimifi='Granvik'),
            aid(2, 'Poiju', 'KELLUVA', 5),
            aid(3, 'Kummeli', 'KIINTEÄ', 6),
            aid(4, 'Kummeli', 'KIINTEÄ', 99),
            aid(5, 'Linjamerkki', 'KIINTEÄ', 99),
            aid(6, 'Viitta', 'KELLUVA', 2, toimintatilakoodi=2),
            aid(7, 'Viitta', 'KELLUVA', 3, huippumerkki='K'),
        ],
        [
            feature(
                {
                    'id': 1,
                    'turvalaitenumero': 5,
                    'paivamerkkivarifi': 'Keltainen/punainen/keltainen',
                    'paivamerkkivaritysfi': 'Pystyraidat',
                    'paivamerkkimuotofi': 'Suorakaide',
                }
            )
        ],
        [],
        [],
        [],
    )
    by_id = {f['id']: (objl, f['properties']) for objl, f in found}
    assert by_id['ftia-aid.1'] == ('BOYLAT', {'OBJNAM': 'Granvik', 'CATLAM': 1, 'BOYSHP': 5, 'COLOUR': '3'})
    assert by_id['ftia-aid.2'] == ('BOYCAR', {'CATCAM': 4, 'BOYSHP': 4, 'COLOUR': '6,2,6', 'COLPAT': '1'})
    assert by_id['ftia-aid.3'] == ('BCNCAR', {'CATCAM': 2, 'BCNSHP': 6, 'COLOUR': '2,6,2', 'COLPAT': '1'})
    assert by_id['ftia-aid.4'] == ('LNDMRK', {'CATLMK': 1})
    assert by_id['ftia-aid.5'] == ('BCNSPP', {'CATSPM': 16, 'COLOUR': '6,3,6', 'COLPAT': '2'})
    assert by_id['ftia-aid.5-daymark'] == ('DAYMAR', {'TOPSHP': 21, 'COLOUR': '6,3,6', 'COLPAT': '2'})
    # Out of service, not charted.
    assert 'ftia-aid.6' not in by_id
    assert by_id['ftia-aid.7-topmark'] == ('TOPMAR', {'TOPSHP': 13, 'COLOUR': '2'})


@pytest.mark.parametrize(
    'text, expected',
    [
        ('Fl 3 s', (2, None, 3)),
        ('Q', (4, None, None)),
        ('VQ (9) 10 s', (5, '(9)', 10)),
        ('VQ (6) + LFl 10 s', (26, '(6)(1)', 10)),
        ('LFl (2 + 1) 10 s', (3, '(2+1)', 10)),
        ('FI 2,5 s', (2, None, 2.5)),
        ('Iso 4 s', (7, None, 4)),
        ('F', (1, None, None)),
        ('Mo(FM)', (12, '(FM)', None)),
        (None, (None, None, None)),
    ],
)
def test_light_characters_are_read_as_s57_writes_them(text, expected):
    assert ftia.light_character(text) == expected


def test_a_light_is_one_object_per_sector_on_its_aid():
    lights = [
        feature(
            {
                'id': 70,
                'turvalaitenumero': 1,
                'viralvalotunnuse': 'Iso 4 s',
                'korkeusvedesta': 5.6,
                'optinenkanto': 6.6,
            },
            point(22.0011, 60.0001),
        )
    ]
    sectors = [
        feature({'id': 2, 'loisto': 70, 'alkukulma': 88.0, 'loppukulma': 132.5, 'vari': 'vi'}),
        feature({'id': 1, 'loisto': 70, 'alkukulma': 44.0, 'loppukulma': 88.0, 'vari': 'v'}),
    ]
    racons = [
        feature({'id': 4, 'turvalaitenumero': 1, 'tutkamajakkatunnus': 'MORSE T:  _', 'tutkamajakkakantamax': 14})
    ]
    found = ftia.aid_objects([aid(1, 'Sektoriloisto', 'KIINTEÄ', 99)], [], lights, sectors, racons)
    got = [(objl, f['properties']) for objl, f in found if objl in ('LIGHTS', 'RTPBCN')]
    shared = {'LITCHR': 7, 'SIGPER': 4, 'HEIGHT': 5.6, 'VALNMR': 6.6}
    assert got == [
        ('LIGHTS', {**shared, 'COLOUR': '1', 'SECTR1': 44, 'SECTR2': 88}),
        ('LIGHTS', {**shared, 'COLOUR': '4', 'SECTR1': 88, 'SECTR2': 132.5}),
        ('RTPBCN', {'CATRTB': 2, 'SIGGRP': '(T)', 'VALMXR': 14}),
    ]
    whole = ftia.light_objects(lights[0], [{'id': 9, 'alkukulma': 0.0, 'loppukulma': 360.0, 'vari': 'p'}], None, None)
    assert whole[0][1]['properties'] == {**shared, 'COLOUR': '3'}


def test_the_register_objects_are_cut_into_the_chart_squares(monkeypatch, tmp_path):
    layers = {
        'register': [],
        'lines': [feature({'navigointilinjaid': 1, 'haraussyvyys': 3.0}, line((22.5, 60.5), (23.5, 60.5)))],
        'leading': [],
        'restrictions': [],
    }
    asked = []

    def ftia_layer(name, bbox=None):
        asked.append((name, bbox is None))
        return layers[name]

    monkeypatch.setattr(sources, 'ftia_layer', ftia_layer)
    monkeypatch.setattr(sources, 'traficom_square', lambda layer, west, south: [])
    region = {'bbox': [22.1, 60.1, 23.9, 60.9], 'sources': ['ftia-lines', 'ftia-restrictions']}
    sources.fetch_chart(region, str(tmp_path))
    # The register is read whole: lines name their fairways by number only.
    assert ('register', True) in asked and ('lines', False) in asked
    names = sorted(os.listdir(tmp_path / 'chart'))
    assert names == [
        chart.file_name(1, 'RECTRC', 'ftia-lines-e22n60'),
        chart.file_name(1, 'RECTRC', 'ftia-lines-e23n60'),
    ]
    with open(tmp_path / 'chart' / names[0], encoding='utf-8') as fh:
        [west] = json.load(fh)['features']
    assert west['id'] == 'ftia-line.1-e22n60'
    assert west['geometry']['coordinates'] == [[[22.5, 60.5], [23.0, 60.5]]]
    assert west['properties']['DRVAL1'] == 3


def test_halves_round_up_as_signalk_underkeel_rounds_them():
    # Python's round() takes 0.25 to 0.2 and 3.125 to 3.12; JavaScript's Math.round up.
    assert ftia.half_up(0.25, 1) == 0.3
    assert ftia.tidy(3.125) == 3.13


def test_aids_are_kept_as_far_out_as_openseamap_marks_give_way_to_them(monkeypatch, tmp_path):
    region = {'bbox': [22.1, 60.1, 22.9, 60.9], 'sources': ['ftia-aids', 'openseamap']}
    east = sources.fetch_bounds(region)[2]
    # An FTIA buoy about 550 m past the region's units, within the mile an OSM aid gives way over.
    beyond = aid(1, 'Viitta', 'KELLUVA', 1)
    beyond['geometry'] = {'type': 'MultiPoint', 'coordinates': [[east + 0.01, 60.5]]}
    asked = {}

    def ftia_layer(name, bbox=None):
        asked[name] = bbox
        return [beyond] if name == 'aids' else []

    monkeypatch.setattr(sources, 'ftia_layer', ftia_layer)
    sources.fetch_chart(region, str(tmp_path))
    assert asked['aids'] == sources.wfs_bounds(region)
    assert asked['aids'][2] > east
    names = sorted(os.listdir(tmp_path / 'chart'))
    assert names == [chart.file_name(1, 'BOYLAT', f'ftia-aids{chart.square_name(math.floor(east + 0.01), 60)}')]


def test_a_bridge_at_the_region_s_edge_is_grouped_as_its_neighbour_groups_it(monkeypatch, tmp_path):
    region = {'bbox': [22.1, 60.1, 22.9, 60.9], 'sources': ['ftia-clearances']}
    bounds = sources.fetch_bounds(region)
    east = bounds[2]
    step = 140 / (ftia.METRES_PER_DEGREE * math.cos(math.radians(60.5)))
    # Register bridges every 140 m from 20 m inside the units' edge out to 680 m past it, the
    # farthest first in the register's order: it takes the next, the third the fourth, the fifth
    # the one inside. Without the farthest the one inside would be a bridge of its own.
    chain = [
        feature(
            {'id': k, 'alittav_vayla_korkraj_vesiv': '4' if k == 6 else '6'},
            point(east + (6 - k) * step - step / 7, 60.5),
        )
        for k in range(1, 7)
    ]
    layers = {'bridges': chain, 'signs': [], 'lines': [], 'opening': [], 'locks': []}
    asked = {}

    def ftia_layer(name, bbox=None):
        asked[name] = bbox
        if bbox is None:
            return layers[name]
        west, south, east_, north = bbox
        return [f for f in layers[name] if west <= f['geometry']['coordinates'][0] <= east_]

    monkeypatch.setattr(sources, 'ftia_layer', ftia_layer)
    sources.fetch_chart(region, str(tmp_path))
    nationwide = ('signs', 'bridges', 'opening')
    assert {name: asked[name] for name in nationwide} == dict.fromkeys(nationwide)
    assert asked['lines'] == sources.grown(bounds, ftia.LINE_REACH_M)
    assert asked['locks'] == bounds
    bridges = {}
    for name in os.listdir(tmp_path / 'chart'):
        with open(tmp_path / 'chart' / name, encoding='utf-8') as fh:
            bridges |= {f['id'].split('-e')[0]: f['properties']['VERCLR'] for f in json.load(fh)['features']}
    assert bridges == {'ftia-bridge.register-1': 6, 'ftia-bridge.register-3': 6, 'ftia-bridge.register-5': 4}


def test_the_nationwide_clearance_layers_are_read_only_where_they_state_or_name_one(monkeypatch):
    urls = []

    def get_json(url, timeout=None):
        urls.append(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query))
        return {'features': []}

    monkeypatch.setattr(sources.shom, 'get_json', get_json)
    sources.ftia_layer('signs')
    sources.ftia_layer('bridges')
    sources.ftia_layer('signs', (22.0, 60.0, 22.5, 60.5))
    assert urls[0]['CQL_FILTER'] == [f'vlmlajityyppi={ftia.CLEARANCE_SIGN}']
    assert urls[1]['CQL_FILTER'] == [
        "alittav_vayla_korkraj_vesiv <> '' OR (tila = 'kaytossa' AND (kayttotarkoitukset_nimi LIKE '%Vesistösilta%'"
        " OR kayttotarkoitukset_nimi LIKE '%Raittisilta%' OR kayttotarkoitukset_nimi LIKE '%Ratasilta%'))"
    ]
    # A WFS takes a bbox or a filter, not both.
    assert 'CQL_FILTER' not in urls[2] and 'bbox' in urls[2]
