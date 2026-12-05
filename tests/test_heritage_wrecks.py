from odc import heritage_wrecks as hw

BOUNDS = (24.0, 59.0, 26.0, 61.0)


def site(ident, lon, lat, **props):
    return {
        'type': 'Feature',
        'properties': {'mjtunnus': ident, 'vedenalainen': 'k', **props},
        'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
    }


def test_underwater_wrecks_in_the_box_are_charted_once():
    monuments = {
        'features': [
            site(1, 25.0, 60.0, kohdenimi='Kaapsaari ', alatyyppi='hylyt (puu)', paikannustarkkuus='Tarkka (< 10 m)'),
            site(2, 25.1, 60.1, vedenalainen='e'),  # a hulk ashore
            site(3, 30.0, 60.0),  # outside the box
        ]
    }
    others = {'features': [site(1, 25.0, 60.0), site(4, 25.2, 60.2, vedenalainen='K', alatyyppi='hylyt (metalli)')]}
    found = hw.wrecks([monuments, others], BOUNDS)
    assert [f['id'] for f in found] == ['museovirasto-1', 'museovirasto-4']
    first, second = (f['properties'] for f in found)
    assert first['OBJL'] == 'WRECKS' and first['OBJNAM'] == 'Kaapsaari'
    assert first['INFORM'].endswith('wooden hull; depth unknown; position accuracy < 10 m')
    assert 'metal hull' in second['INFORM'] and 'OBJNAM' not in second


def test_a_bare_accuracy_class_is_kept():
    found = hw.wrecks([{'features': [site(5, 25.0, 60.0, paikannustarkkuus='> 1000m')]}], BOUNDS)
    assert found[0]['properties']['INFORM'].endswith('position accuracy > 1000m')


def test_an_unknown_accuracy_adds_nothing():
    found = hw.wrecks([{'features': [site(6, 25.0, 60.0, paikannustarkkuus='Ei tiedossa')]}], BOUNDS)
    assert 'position accuracy' not in found[0]['properties']['INFORM']


def test_the_query_asks_for_wrecks_in_the_box():
    url = hw.url(hw.LAYERS[0], BOUNDS)
    assert 'alusten+hylyt' in url and 'BBOX' in url
