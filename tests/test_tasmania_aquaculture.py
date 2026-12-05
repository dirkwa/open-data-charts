import pytest

from odc import tasmania_aquaculture as tas

SQUARE = {'type': 'Polygon', 'coordinates': [[[147.3, -43.1], [147.31, -43.1], [147.31, -43.09], [147.3, -43.1]]]}


def test_each_lease_is_a_farm_with_an_id_of_its_own():
    collection = {
        'features': [
            {'properties': {'M_LEASE_NO': '058', 'LOCALITY': 'Little Boomer'}, 'geometry': SQUARE},
            {'properties': {'M_LEASE_NO': '058', 'LOCALITY': 'Little Boomer'}, 'geometry': SQUARE},
            {'properties': {'M_LEASE_NO': '101'}, 'geometry': SQUARE},
            {'properties': {'M_LEASE_NO': '102'}, 'geometry': None},
        ]
    }
    found = tas.farms(collection)
    assert [f['id'].split('.')[0] for f in found] == ['tas-058', 'tas-058', 'tas-101']
    assert len({f['id'] for f in found}) == 3
    assert [f['properties'].get('OBJNAM') for f in found] == ['Little Boomer', 'Little Boomer', None]
    assert all(f['properties']['OBJL'] == 'MARCUL' and 'CATMFA' not in f['properties'] for f in found)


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

    monkeypatch.setattr(tas.shom, 'get_json', get_json)
    assert [f['n'] for f in tas.fetch((147.0, -44.0, 148.0, -43.0))['features']] == [1, 'last']
    assert [f'resultOffset={n * tas.PAGE}' in u for n, u in enumerate(asked)] == [True, True, True]
    assert '147.0%2C-44.0%2C148.0%2C-43.0' in asked[0]


def test_an_error_body_fails_the_fetch(monkeypatch):
    monkeypatch.setattr(tas.shom, 'get_json', lambda url, timeout: {'error': {'code': 500, 'message': 'boom'}})
    with pytest.raises(RuntimeError):
        tas.fetch((147.0, -44.0, 148.0, -43.0))
