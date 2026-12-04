from odc import canada_aquaculture as ca

SQUARE = {'type': 'Polygon', 'coordinates': [[[-63.0, 45.0], [-62.99, 45.0], [-62.99, 45.01], [-63.0, 45.0]]]}
FAR = {'type': 'Polygon', 'coordinates': [[[-125.0, 50.0], [-124.99, 50.0], [-124.99, 50.01], [-125.0, 50.0]]]}
BOUNDS = (-64.0, 44.0, -62.0, 46.0)


def collection(*features):
    return {'features': [{'type': 'Feature', 'properties': p, 'geometry': g} for p, g in features]}


def test_only_granted_sites_are_charted_with_their_category():
    ns = collection(
        (
            {'sitestatus': 'Issued', 'speciestyp': 'Shellfish; Marine Plants', 'license_le': 'AQ1', 'waterbody': 'Bay'},
            SQUARE,
        ),
        ({'sitestatus': 'Issued Experimental', 'speciestyp': 'Finfish', 'license_le': 'AQ2'}, SQUARE),
        ({'sitestatus': 'Expired', 'speciestyp': 'Finfish', 'license_le': 'AQ3'}, SQUARE),
    )
    nb = collection(
        ({'authoriz_1': 'Active', 'site_numbe': 'MS-1', 'waterbody_': 'Tabusintac Bay'}, SQUARE),
        ({'authoriz_1': 'On Hold', 'site_numbe': 'MS-2'}, SQUARE),
    )
    bc = collection(
        ({'TENURE_STAGE': 'TENURE', 'TENURE_TYPE': 'LICENCE', 'TENURE_SUBPURPOSE': 'FIN FISH'}, SQUARE),
        ({'TENURE_STAGE': 'APPLICATION', 'TENURE_TYPE': 'LICENCE', 'TENURE_SUBPURPOSE': 'FIN FISH'}, SQUARE),
        ({'TENURE_STAGE': 'TENURE', 'TENURE_TYPE': 'RESERVE/NOTATION', 'TENURE_SUBPURPOSE': 'SHELL FISH'}, SQUARE),
        ({'TENURE_STAGE': 'TENURE', 'TENURE_TYPE': 'LEASE', 'TENURE_SUBPURPOSE': 'SHELL FISH'}, FAR),
    )
    found = ca.farms(ns, nb, bc, BOUNDS)
    assert [(f['id'].split('.')[0], f['properties'].get('CATMFA'), f['properties'].get('OBJNAM')) for f in found] == [
        ('ns-AQ1', '2,4', 'Bay'),
        ('ns-AQ2', '3', None),
        ('nb-MS-1', '2', 'Tabusintac Bay'),
        ('bc-None', '3', None),
    ]
    assert len({f['id'] for f in found}) == len(found)
    assert all(f['properties']['OBJL'] == 'MARCUL' for f in found)


def test_the_bc_query_asks_for_aquaculture_in_the_box():
    url = ca.bc_url(BOUNDS)
    assert 'AQUACULTURE' in url and 'BBOX' in url and '-64.0' in url


def test_a_lease_keeps_its_ids_when_another_lease_goes():
    lease = ({'sitestatus': 'Issued', 'license_le': 'AQ9'}, SQUARE)
    other = ({'sitestatus': 'Issued', 'license_le': 'AQ1'}, SQUARE)
    before = ca.farms(collection(other, lease, lease), collection(), collection(), BOUNDS)
    after = ca.farms(collection(lease, lease), collection(), collection(), BOUNDS)
    assert [f['id'] for f in before][1:] == [f['id'] for f in after] == ['ns-AQ9.0', 'ns-AQ9.1']
