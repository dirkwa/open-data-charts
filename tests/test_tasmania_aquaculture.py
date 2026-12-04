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


def test_the_query_pages_through_the_box(monkeypatch):
    pages = [{'features': [{'n': i} for i in range(tas.PAGE)]}, {'features': [{'n': 'last'}]}]
    asked = []

    def get_json(url, timeout):
        asked.append(url)
        return pages[len(asked) - 1]

    monkeypatch.setattr(tas.shom, 'get_json', get_json)
    assert len(tas.fetch((147.0, -44.0, 148.0, -43.0))['features']) == tas.PAGE + 1
    assert 'resultOffset=0' in asked[0] and f'resultOffset={tas.PAGE}' in asked[1]
    assert '147.0%2C-44.0%2C148.0%2C-43.0' in asked[0]
