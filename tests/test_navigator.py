import json

from odc import navigator

SQUARE = {'type': 'Polygon', 'coordinates': [[[5.0, 53.0], [5.01, 53.0], [5.01, 53.01], [5.0, 53.0]]]}


def site(site_id, name='Rottumeroog', season='Year-round', designation='Nature Reserve', **levels):
    raw = {'anchoring': 'unknown', 'entry': 'unknown', 'speed': 'unknown', 'stopping': 'unknown', **levels}
    return {
        'properties': {
            'siteId': site_id,
            'name': name,
            'designation': designation,
            'season': season,
            'raw': json.dumps(raw),
        },
        'geometry': SQUARE,
    }


def test_only_prohibitions_are_charted_each_as_its_s57_restriction():
    found = navigator.areas(
        [
            site('A', anchoring='prohibited'),
            site('B', entry='prohibited', speed='prohibited', stopping='prohibited'),
            site('C', anchoring='restricted', entry='restricted'),
            site('D', stopping='prohibited', fishing='prohibited'),
        ]
    )
    assert [(f['id'].split('.')[0], f['properties']['RESTRN']) for f in found] == [
        ('navigator-A', '1'),
        ('navigator-B', '7,25'),
        ('navigator-D', '25'),
    ]
    assert all(f['properties']['OBJL'] == 'RESARE' for f in found)


def test_an_area_is_named_after_its_site_and_says_its_designation_season_and_source():
    (found,) = navigator.areas(
        [
            site(
                'A',
                name='Starklabben\nfågelskyddsområde',
                season='Seasonal',
                designation='Sanctuary',
                entry='prohibited',
            )
        ]
    )
    assert found['properties']['OBJNAM'] == 'Starklabben'
    assert found['properties']['INFORM'] == f'Sanctuary; Seasonal; {navigator.SOURCE}'
    (year_round,) = navigator.areas([site('A', designation=None, anchoring='prohibited')])
    assert year_round['properties']['INFORM'] == navigator.SOURCE


def test_parts_of_one_site_keep_ids_of_their_own():
    found = navigator.areas([site('A', anchoring='prohibited'), site('A', anchoring='prohibited')])
    assert len({f['id'] for f in found}) == 2


def test_no_entry_closes_the_water_to_anchoring_and_stopping_too():
    assert navigator.closes({7}) == {1, 2, 7, 25}
    assert navigator.closes({25}) == {1, 2, 25}
    assert navigator.closes({1}) == {1, 2}
    assert navigator.closes({2}) == {2}


def test_only_the_extracts_of_basins_reaching_the_bounds_are_read():
    manifest = {
        'version': 'v2026.11.23',
        'regions': [
            {
                'region': 'north-europe',
                'assets': [
                    {'name': 'north-europe.fgb', 'bbox': [-20, 47, 101, 81]},
                    {'name': 'north-europe.display.fgb', 'bbox': [-20, 47, 101, 81], 'size': 9, 'sha256': 'ab'},
                ],
            },
            {
                'region': 'caribbean',
                'assets': [{'name': 'caribbean.display.fgb', 'bbox': [-99, 4, -55, 34], 'size': 9, 'sha256': 'cd'}],
            },
        ],
    }
    assert navigator.extracts(manifest, (4.5, 52.8, 7.3, 53.7)) == [
        (f'{navigator.RELEASES}/download/v2026.11.23/north-europe.display.fgb', 9, 'ab')
    ]


def test_only_protected_areas_go_to_s122():
    kept, oecm, fisheries, unknown, uncategorised = (site(name) for name in 'ABCDE')
    kept['properties']['categoryId'] = 1
    oecm['properties']['categoryId'] = '2'
    fisheries['properties']['categoryId'] = 3
    unknown['properties']['categoryId'] = 'unknown'
    found = navigator.sites([kept, oecm, fisheries, unknown, uncategorised])
    assert [f['id'].split('.')[0] for f in found] == ['navigator-A', 'navigator-B']


def test_a_protected_area_goes_to_s122_with_its_regulations_parsed():
    feature = site('A', anchoring='restricted', fishing='allowed')
    feature['properties'].update(
        categoryId=1,
        authority=' Parc naturel ',
        iucnCat='II',
        summary='',
        sourceUrls=json.dumps(['https://example.org/a', '']),
    )
    (found,) = navigator.sites([feature, {'properties': {'siteId': None}, 'geometry': SQUARE}])
    assert found['id'].startswith('navigator-A.')
    p = found['properties']
    assert p['raw']['anchoring'] == 'restricted'
    assert p['authority'] == 'Parc naturel'
    assert 'summary' not in p
    assert p['sourceUrls'] == ['https://example.org/a']
