from odc import caib_posidonia

SQUARE = {'type': 'Polygon', 'coordinates': [[[3.1, 39.8], [3.11, 39.8], [3.11, 39.81], [3.1, 39.8]]]}


def test_each_meadow_is_a_restricted_area_where_anchoring_is_restricted_with_an_id_of_its_own():
    collection = {
        'features': [
            {'properties': {'ID': 0}, 'geometry': SQUARE},
            {'properties': {'ID': 0}, 'geometry': SQUARE},
            {'properties': {'ID': 0}, 'geometry': None},
        ]
    }
    found = caib_posidonia.areas(collection)
    assert len(found) == 2
    assert len({f['id'] for f in found}) == 2
    assert all(f['id'].startswith('caib-posidonia.') for f in found)
    assert all(f['properties'] == {'OBJL': 'RESARE', 'RESTRN': '2', 'INFORM': caib_posidonia.SOURCE} for f in found)
