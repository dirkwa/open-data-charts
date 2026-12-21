import pytest
from osgeo import ogr

from odc import ihm_lights


def member(numnac, lon, lat, **fields):
    body = ''.join(f'<ms:{key}>{value}</ms:{key}>' for key, value in fields.items())
    return (
        f'<wfs:member><ms:LUCES gml:id="LUCES.{numnac}"><ms:mygeom><gml:Point><gml:pos>{lon} {lat}</gml:pos>'
        f'</gml:Point></ms:mygeom><ms:numnac>{numnac}</ms:numnac>{body}</ms:LUCES></wfs:member>'
    )


def collection(*members):
    return (
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:ms="http://mapserver.gis.umn.edu/mapserver" xmlns:gml="http://www.opengis.net/gml/3.2">'
        + ''.join(members)
        + '</wfs:FeatureCollection>'
    )


def test_records_page_until_a_short_page(monkeypatch):
    monkeypatch.setattr(ihm_lights, 'PAGE', 2)
    pages = {
        0: collection(member('1', -1.79, 43.39, c1='Cabo Higuer'), member('2', -1.78, 43.38, c1='A &amp; B')),
        2: collection(member('3', 2.17, 41.35)),
    }
    found = ihm_lights.records(pages.__getitem__)
    assert [r['numnac'] for r in found] == ['1', '2', '3']
    assert found[0]['lon'] == -1.79 and found[0]['lat'] == 43.39
    assert found[1]['c1'] == 'A & B'


def test_an_answer_that_is_no_whole_collection_fails_the_fetch():
    with pytest.raises(RuntimeError):
        ihm_lights.records(lambda start: '<ows:ExceptionReport/>')


def test_a_light_visible_over_a_sector_takes_its_character_colour_range_and_elevation():
    record = {
        'aparpe': 'Fl(2)W 10s',
        'alcance': '23',
        'elevacion': '65',
        'sectores': 'Vis 072º-340º (268º)',
        'c1': 'Cabo Higuer',
    }
    assert ihm_lights.lights(record) == [
        {
            'SIGGRP': '(2)',
            'SIGPER': 10,
            'HEIGHT': 65,
            'OBJNAM': 'Cabo Higuer',
            'LITCHR': 2,
            'COLOUR': '1',
            'VALNMR': 23,
            'SECTR1': 72,
            'SECTR2': 340,
        }
    ]


def test_coloured_sectors_become_one_light_each_with_their_colour_s_range():
    record = {'aparpe': 'Fl(2)WR 12s', 'alcance': 'W17R13', 'sectores': '090º W 330º R 090º'}
    found = ihm_lights.lights(record)
    assert [(a['COLOUR'], a['VALNMR'], a['SECTR1'], a['SECTR2']) for a in found] == [
        ('1', 17, 90, 330),
        ('3', 13, 330, 90),
    ]
    assert all(a['LITCHR'] == 2 for a in found)


def test_a_directional_light_s_sectors_carry_their_own_character_and_obscured_ones_none():
    found = ihm_lights.lights({'aparpe': 'DirWRG', 'alcance': '6', 'sectores': '257.8º FlG 258.3º OcG 258.8º'})
    assert [(a['LITCHR'], a['COLOUR'], a['CATLIT']) for a in found] == [(2, '4', '1'), (8, '4', '1')]
    found = ihm_lights.lights({'aparpe': 'Fl(2)WR 12s', 'sectores': '148º W 172º Obscd 179º R 010º'})
    assert [(a['COLOUR'], a['SECTR1'], a['SECTR2']) for a in found] == [('1', 148, 172), ('3', 179, 10)]


def test_alternating_and_long_flash_characters():
    assert ihm_lights.lights({'aparpe': 'AeroAlFlWG 10s'})[0] == {
        'CATLIT': '5',
        'SIGPER': 10,
        'LITCHR': 19,
        'COLOUR': '1,4',
    }
    assert ihm_lights.lights({'aparpe': 'VQ(6)W+LFl 10s'})[0]['LITCHR'] == 26
    assert ihm_lights.lights({'aparpe': '2FR (vert)'})[0]['MLTYLT'] == 2


@pytest.mark.parametrize('temporal', ['Apagada (T)', 'Retirada (T)', 'ABANDONADA', 'Desaparecida (T)'])
def test_a_light_out_of_service_is_left_out(temporal):
    assert ihm_lights.lights({'aparpe': 'FlG 5s', 'temporal': temporal}) == []


def test_fog_signals_and_entries_without_a_character_are_left_out():
    assert ihm_lights.lights({'aparpe': 'SirenMo(M) 30s'}) == []
    assert ihm_lights.lights({'aparpe': ''}) == []
    assert ihm_lights.lights({'aparpe': 'FlY 5s', 'temporal': 'Irregular (T)'})[0]['COLOUR'] == '6'


def test_features_are_the_lights_in_the_bounds_one_per_sector():
    records = [
        {'numnac': '1', 'lon': 2.0, 'lat': 41.0, 'aparpe': 'OcWR 6s', 'sectores': '145º W 172º R 145º'},
        {'numnac': '2', 'lon': 9.0, 'lat': 41.0, 'aparpe': 'FlG 5s'},
    ]
    found = ihm_lights.features(records, (1.0, 40.0, 3.0, 42.0))
    assert [f['id'] for f in found] == [f'{ihm_lights.SOURCE} 1.0', f'{ihm_lights.SOURCE} 1.1']
    assert all(f['properties']['OBJL'] == 'LIGHTS' and f['properties']['INFORM'] == ihm_lights.SOURCE for f in found)


def point(lon, lat):
    geom = ogr.Geometry(ogr.wkbPoint)
    geom.AddPoint_2D(lon, lat)
    return geom


def test_an_osm_light_gives_way_only_to_a_listed_light_at_its_place():
    listed = [(point(2.0, 41.0), {}, 'listed')]
    near = (point(2.0005, 41.0), {}, 'near')  # about 40 m east
    far = (point(2.003, 41.0), {}, 'far')  # about 250 m east
    assert ihm_lights.not_listed([near, far], listed) == [far]


def test_records_page_on_what_the_server_served(monkeypatch):
    monkeypatch.setattr(ihm_lights, 'PAGE', 2)
    no_position = '<wfs:member><ms:LUCES gml:id="LUCES.9"><ms:numnac>9</ms:numnac></ms:LUCES></wfs:member>'
    pages = {0: collection(member('1', 1.0, 41.0), no_position), 2: collection(member('3', 2.0, 41.0))}
    assert [r['numnac'] for r in ihm_lights.records(pages.__getitem__)] == ['1', '3']


def test_a_sector_keeps_its_own_group():
    found = ihm_lights.lights({'aparpe': 'Fl(3)W 15s', 'sectores': '217º Fl(3+1)W 126º W 160º'})
    assert [a['SIGGRP'] for a in found] == ['(3+1)', '(3)']


def test_a_light_out_of_service_leaves_a_point_osm_lights_give_way_to():
    records = [{'numnac': '7', 'lon': 2.0, 'lat': 41.0, 'aparpe': 'FlG 5s', 'temporal': 'Apagada (T)'}]
    found = ihm_lights.features(records, (1.0, 40.0, 3.0, 42.0))
    assert [(f['id'], f['properties']) for f in found] == [(f'{ihm_lights.SOURCE} 7', {'OBJL': ihm_lights.GONE})]
