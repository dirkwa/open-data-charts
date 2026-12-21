from odc import ihm_cables, ihm_exercise_areas

HEADER = 'WKT,OBJNAM,INFORM,ID,STATUS,ZONA,AUTORIDAD\n'
SQUARE = '"POLYGON ((0 0,1 0,1 1,0 1,0 0))"'


def test_an_area_in_force_is_a_practice_area_with_its_exercises():
    row = {'OBJNAM': 'M-7', 'INFORM': 'Ejercicio de lanzamiento de torpedos. Adiestramiento de submarinos.'}
    objl, attrs = ihm_exercise_areas.area('ze:superficie', {**row, 'STATUS': 'ACTIVADA'})
    assert objl == 'MIPARE'
    assert attrs['CATMPA'] == '1,2,3'
    assert attrs['OBJNAM'] == 'M-7'
    assert attrs['INFORM'].endswith('(IHM carta OF)')


def test_submarine_and_amphibious_areas():
    sub = ihm_exercise_areas.area('ze:submarinos', {'INFORM': 'ZONA', 'STATUS': 'ACTIVADA'})
    amphibious = ihm_exercise_areas.area('ze:anfibios', {'INFORM': 'Operaciones anfibias', 'STATUS': 'ACTIVADA'})
    assert sub[1]['CATMPA'] == '3'
    assert amphibious[1]['CATMPA'] == '1'


def test_a_deactivated_area_charts_only_its_explosives_dump():
    dump = {'INFORM': 'Lanzamiento de cargas de profundidad y vertedero de explosivos.', 'STATUS': 'DESACTIVADA'}
    objl, attrs = ihm_exercise_areas.area('ze:superficie', dump)
    assert (objl, attrs['CATDPG']) == ('DMPGRD', '4')
    gone = {'INFORM': 'Lanzamiento de cargas de profundidad.', 'STATUS': 'DESACTIVADA'}
    assert ihm_exercise_areas.area('ze:superficie', gone) is None


def test_features_keep_what_meets_the_bounds():
    pages = {
        'ze:superficie': HEADER
        + f'{SQUARE},M-1,Fondeo de minas,9,ACTIVADA,,\n'
        + '"POLYGON ((5 5,6 5,6 6,5 6,5 5))",M-2,x,10,ACTIVADA,,\n',
    }

    def get(url, layer, start):
        return pages.get(layer, HEADER)

    found = ihm_exercise_areas.features(
        (0.5, 0.5, 2, 2), get, lambda url, layer: pages.get(layer, HEADER).count('\n') - 1
    )
    assert [(f['id'], f['properties']['OBJL'], f['properties']['CATMPA']) for f in found] == [
        ('IHM carta OF superficie.9', 'MIPARE', '1,5')
    ]
    assert ihm_cables.box((0, 0, 1, 1)).GetArea() == 1
