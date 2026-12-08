import pytest

from odc import gbrmpa

WHITSUNDAYS, HINCHINBROOK = gbrmpa.LAYERS
SQUARE = {'type': 'Polygon', 'coordinates': [[[148.9, -20.1], [148.91, -20.1], [148.91, -20.09], [148.9, -20.1]]]}


def test_each_area_is_a_restricted_area_closed_to_anchoring_with_an_id_of_its_own():
    collection = {
        'features': [
            {'properties': {'OBJECTID': 3, 'LOC_NAME_S': 'Butterfly Bay'}, 'geometry': SQUARE},
            {'properties': {'OBJECTID': 3, 'LOC_NAME_S': 'Butterfly Bay'}, 'geometry': SQUARE},
            {'properties': {'OBJECTID': 4, 'LOC_NAME_S': '  '}, 'geometry': SQUARE},
            {'properties': {'OBJECTID': 5}, 'geometry': None},
        ]
    }
    found = gbrmpa.areas(WHITSUNDAYS, collection)
    assert [f['id'].split('.')[0] for f in found] == [
        'gbrmpa-whitsundays-3',
        'gbrmpa-whitsundays-3',
        'gbrmpa-whitsundays-4',
    ]
    assert len({f['id'] for f in found}) == 3
    assert [f['properties'].get('OBJNAM') for f in found] == ['Butterfly Bay', 'Butterfly Bay', None]
    assert all(f['properties']['OBJL'] == 'RESARE' and f['properties']['RESTRN'] == '1' for f in found)


def test_each_layer_names_its_areas_from_its_own_field():
    collection = {
        'features': [{'properties': {'OBJECTID': 1, 'AREA_DESCR': 'Brook Islands Reef '}, 'geometry': SQUARE}]
    }
    (found,) = gbrmpa.areas(HINCHINBROOK, collection)
    assert found['id'].startswith('gbrmpa-hinchinbrook-1.')
    assert found['properties']['OBJNAM'] == 'Brook Islands Reef'
    assert 'AREA_DESCR' in gbrmpa.url(HINCHINBROOK, (146.0, -19.0, 147.0, -18.0))


def test_the_query_pages_until_the_server_says_no_more_remain(monkeypatch):
    more = {'exceededTransferLimit': True}
    pages = [
        {'features': [{'n': 1}], 'properties': more},
        {'features': [], **more},
        {'features': [{'n': 'last'}]},
    ]
    asked = []

    def get_json(url, timeout):
        asked.append(url)
        return pages[len(asked) - 1]

    monkeypatch.setattr(gbrmpa.shom, 'get_json', get_json)
    assert [f['n'] for f in gbrmpa.fetch(WHITSUNDAYS, (148.4, -28.9, 154.6, -20.0))['features']] == [1, 'last']
    assert [f'resultOffset={n * gbrmpa.PAGE}' in u for n, u in enumerate(asked)] == [True, True, True]
    assert '148.4%2C-28.9%2C154.6%2C-20.0' in asked[0]


def test_an_error_body_fails_the_fetch(monkeypatch):
    monkeypatch.setattr(
        gbrmpa.shom, 'get_json', lambda url, timeout: {'error': {'code': 400, 'message': 'Invalid URL'}}
    )
    with pytest.raises(RuntimeError):
        gbrmpa.fetch(WHITSUNDAYS, (148.4, -28.9, 154.6, -20.0))
