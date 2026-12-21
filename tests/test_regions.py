import glob
import json
import os

from odc import ihm_cables, ihm_exercise_areas, ihm_lights, msl_lat
from odc.grid import units_in
from odc.sources import fetch_bounds, overlaps

# Clause 7 of the CHS NONNA Licence, word for word, with Open Data Charts as the maker.
CHS_NOTICE = (
    'This product was made by Open Data Charts and contains intellectual property of the Canadian Hydrographic '
    'Service (CHS) of the Department of Fisheries and Oceans. This product does not meet the requirements of the '
    'Navigation Safety Regulations, 2020 under the Canada Shipping Act, 2001. Charts and publications issued by or '
    'on the authority of CHS must be used to meet the requirements of those regulations. The copyright in the data '
    'are and remain the property of His Majesty the King in Right of Canada and shall not be sold, licensed, leased, '
    'assigned or given to a third party. The incorporation of CHS data in this product does not constitute an '
    'endorsement or an approval of this product by the Canadian Hydrographic Service, the Department of Fisheries '
    'and Oceans or His Majesty the King in Right of Canada.'
)
# The Estonian Transport Administration's conditions for its HIS data (November 2026).
VTA_NOTICE = 'Not for navigation. Not for sale; not to be used in derived products intended for sale.'
FTIA_NOTICE = 'Source: Finnish Transport Infrastructure Agency (Väylävirasto)'
REGIONS = sorted(glob.glob(os.path.join(os.path.dirname(__file__), '..', 'regions', '*.json')))


def load(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def test_every_region_names_its_extracts_and_dems():
    for path in REGIONS:
        region = load(path)
        assert os.path.basename(path) == f'{region["id"]}.json'
        assert region['osm'] and all(isinstance(alternatives, list) and alternatives for alternatives in region['osm'])
        shom_dems = [dem for dem in region.get('dem', []) if 'source' not in dem]
        for dem in shom_dems:
            assert dem['group'] and dem['prepackage']
        assert ('shom-dem' in region['sources'] or 'shom-ird-dem' in region['sources']) == bool(shom_dems)
        # National models bring EMODnet along for the waters beyond them.
        emodnet = any(
            dem.get('source') in ('emodnet', 'ddm', 'vaklodingen', 'bsh', 'kartverket') for dem in region.get('dem', [])
        )
        assert ('emodnet-dtm' in region['sources']) == emodnet
        ddm = any(dem.get('source') == 'ddm' for dem in region.get('dem', []))
        assert ('ddm' in region['sources']) == ddm
        vaklodingen = any(dem.get('source') == 'vaklodingen' for dem in region.get('dem', []))
        assert ('vaklodingen' in region['sources']) == vaklodingen
        bsh = any(dem.get('source') == 'bsh' for dem in region.get('dem', []))
        assert ('bsh' in region['sources']) == bsh
        wsv = any(dem.get('source') == 'wsv' for dem in region.get('dem', []))
        assert ('wsv' in region['sources']) == wsv
        kartverket = any(dem.get('source') == 'kartverket' for dem in region.get('dem', []))
        assert ('kartverket' in region['sources']) == kartverket
        hr = [dem for dem in region.get('dem', []) if dem.get('source') == 'emodnet-hr']
        assert ('emodnet-hr' in region['sources']) == bool(hr)
        for dem in hr:
            assert all(dtm['id'] and dtm['cells_per_degree'] in (3840, 7680, 30720) for dtm in dem['dtms'])
            assert all(dtm.get('heights', False) in (True, False) for dtm in dem['dtms'])
        infomar = any(dem.get('source') == 'infomar' for dem in region.get('dem', []))
        assert ('infomar' in region['sources']) == infomar
        # INFOMAR covers Irish waters only; EMODnet charts the rest.
        assert not infomar or emodnet
        icgc = any(dem.get('source') == 'icgc' for dem in region.get('dem', []))
        assert ('icgc' in region['sources']) == icgc
        rion = any(dem.get('source') == 'rion-antirion' for dem in region.get('dem', []))
        assert ('rion-antirion' in region['sources']) == rion
        # The survey covers the strait alone; EMODnet charts the rest.
        assert not rion or emodnet
        ih_tejo = any(dem.get('source') == 'ih-tejo' for dem in region.get('dem', []))
        assert ('ih-tejo' in region['sources']) == ih_tejo
        assert not ih_tejo or emodnet
        vanern = any(dem.get('source') == 'svar-vanern' for dem in region.get('dem', []))
        assert ('svar-vanern' in region['sources']) == vanern
        # A lake has no tide: its depths are on the lake's mean level, a local datum.
        assert not vanern or region.get('vertical_datum') == 24
        assert not vanern or any(a.startswith('Source: Svenskt vattenarkiv SMHI') for a in region['attribution'])
        mapa = any(dem.get('source') == 'mapa' for dem in region.get('dem', []))
        assert ('mapa' in region['sources']) == mapa
        # Models on mean sea level go to LAT with the EOT20 surface, which CC BY asks to be credited.
        on_msl = mapa or icgc or rion or any(dem.get('msl') for dem in region.get('dem', []))
        assert on_msl == (msl_lat.ATTRIBUTION in region.get('attribution', []))
        # In Spanish waters they go with IHM's SRVH, CC BY too.
        srvh = on_msl and overlaps(fetch_bounds(region), msl_lat.SRVH_BOUNDS)
        assert srvh == (msl_lat.SRVH_ATTRIBUTION in region.get('attribution', []))
        assert ('ihm-lights' in region['sources']) == (ihm_lights.ATTRIBUTION in region.get('attribution', []))
        assert ('ihm-cables' in region['sources']) == (ihm_cables.ATTRIBUTION in region.get('attribution', []))
        exercise = 'ihm-exercise-areas' in region['sources']
        assert exercise == (ihm_exercise_areas.ATTRIBUTION in region.get('attribution', []))
        nonna = any(dem.get('source') == 'nonna' for dem in region.get('dem', []))
        assert ('nonna' in region['sources']) == nonna
        assert not nonna or CHS_NOTICE in region['attribution']
        # Until Traficom confirms its routeing measures may be published as its depths are.
        assert 'traficom-routeing' not in region['sources']
        assert any(source.startswith('ftia-') for source in region['sources']) == any(
            text.startswith(FTIA_NOTICE) for text in region.get('attribution', [])
        )
        assert ('vta-his' in region['sources']) == any(VTA_NOTICE in text for text in region.get('attribution', []))
        assert ('emodnet-seagrass' in region['sources']) == any(
            text.startswith('EMODnet Seabed Habitats (2025): Seagrass cover') for text in region.get('attribution', [])
        )
        # The product's Caribbean part is CC BY-NC.
        assert 'emodnet-seagrass' not in region['sources'] or region['bbox'][0] > -30
        # The soundings come under the same notice, which then names the WMS they are read from.
        assert ('vta-his-depth' in region['sources']) == any(
            VTA_NOTICE in text and '/HIS/WMS' in text for text in region.get('attribution', [])
        )
        ausseabed = any(dem.get('source') == 'ausseabed' for dem in region.get('dem', []))
        assert ('ausseabed' in region['sources']) == ausseabed
        # Litto3D's packages are moved to chart datum with surfaces of mainland France and Corsica only.
        assert ('shom-litto3d' in region['sources']) == bool(region.get('litto3d'))
        assert not region.get('litto3d') or region['id'] in (
            'france-channel',
            'france-atlantic',
            'france-mediterranean',
            'corsica',
        )


def test_no_unit_belongs_to_two_regions():
    owner = {}
    for path in REGIONS:
        region = load(path)
        for unit in units_in(*region['bbox']):
            assert unit.id not in owner, f'{unit.id} is in {owner.get(unit.id)} and {region["id"]}'
            owner[unit.id] = region['id']


def test_no_region_s_releases_are_taken_for_another_s_buckets():
    # units-<region>-<hex digit> are a region's bucket releases (odc.index.release_tag).
    ids = {os.path.basename(path)[: -len('.json')] for path in REGIONS}
    assert not [i for i in ids if i[-2] == '-' and i[-1] in '0123456789abcdef' and i[:-2] in ids]


def test_a_region_with_emodnet_human_activities_credits_it():
    from odc.human_activities import ATTRIBUTION

    for path in REGIONS:
        region = load(path)
        assert ('emodnet-human-activities' in region['sources']) == (ATTRIBUTION in region.get('attribution', []))


def test_a_region_with_canada_aquaculture_credits_a_province():
    for path in REGIONS:
        region = load(path)
        credits = [a for a in region.get('attribution', []) if 'Open Government Licence -' in a]
        assert ('canada-aquaculture' in region['sources']) == bool(credits)


def test_a_region_with_tasmania_aquaculture_credits_the_list():
    for path in REGIONS:
        region = load(path)
        credits = [a for a in region.get('attribution', []) if 'State of Tasmania' in a]
        assert ('tasmania-aquaculture' in region['sources']) == bool(credits)


def test_a_region_with_gbrmpa_no_anchoring_credits_the_authority():
    for path in REGIONS:
        region = load(path)
        credits = [a for a in region.get('attribution', []) if 'Great Barrier Reef Marine Park Authority' in a]
        assert ('gbrmpa-no-anchoring' in region['sources']) == bool(credits)


def test_a_region_with_museovirasto_wrecks_credits_it():
    for path in REGIONS:
        region = load(path)
        credits = [a for a in region.get('attribution', []) if a.startswith('Finnish Heritage Agency')]
        assert ('museovirasto-wrecks' in region['sources']) == bool(credits)


def test_a_vertical_datum_is_an_s100_code_and_charts_have_none():
    for path in REGIONS:
        region = load(path)
        datum = region.get('vertical_datum')
        if datum is not None:
            assert datum in range(1, 31) or datum == 44, path
        if 'linz-hydro' in region['sources'] or 'traficom-depths' in region['sources']:
            assert datum is None, path


def test_a_region_with_protectedseas_navigator_credits_it():
    for path in REGIONS:
        region = load(path)
        credits = [a for a in region.get('attribution', []) if a.startswith('ProtectedSeas Navigator')]
        assert ('protectedseas-navigator' in region['sources']) == bool(credits)


def test_a_region_with_caib_posidonia_credits_the_balearic_government():
    for path in REGIONS:
        region = load(path)
        credits = [a for a in region.get('attribution', []) if a.startswith('Govern de les Illes Balears')]
        assert ('caib-posidonia' in region['sources']) == bool(credits)
