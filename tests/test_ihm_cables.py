import pytest
from osgeo import ogr

from odc import chart, ihm_cables

HEADER = 'WKT,ID\n'
CELLS_HEADER = 'WKT,numero,titulo,proposito,edicion,fechaedicion,norte,sur,este,oeste,escala\n'


def wkt(text):
    return ogr.CreateGeometryFromWkt(text)


def answers(pages):
    """A get_page over {(layer, start): text}, empty CSV for any other layer."""

    def get(url, layer, start):
        if (layer, start) in pages:
            return pages[(layer, start)]
        return CELLS_HEADER if url == ihm_cables.CATALOGUE_WFS else HEADER

    return get


def counts(pages):
    """A get_matched agreeing with answers(pages)."""
    return lambda url, layer: sum(text.count('\n') - 1 for (name, _), text in pages.items() if name == layer)


def test_rows_page_until_a_short_page(monkeypatch):
    monkeypatch.setattr(ihm_cables, 'PAGE', 2)
    line = '"LINESTRING (0 0,1 1)",{}\n'
    pages = {
        ('L', 0): HEADER + line.format(1) + line.format(2),
        ('L', 2): HEADER + line.format(3),
    }
    rows = ihm_cables.rows(ihm_cables.CABLES_WFS, 'L', answers(pages), counts(pages))
    assert [row['ID'] for row in rows] == ['1', '2', '3']
    assert rows[0]['geom'].GetGeometryName() == 'LINESTRING'


def test_rows_refuse_an_exception_report():
    with pytest.raises(RuntimeError, match='not CSV'):
        ihm_cables.rows(
            ihm_cables.CABLES_WFS, 'L', lambda *_: '<?xml version="1.0"?><ows:ExceptionReport/>', lambda *_: 0
        )


def test_rows_refuse_an_answer_cut_short():
    with pytest.raises(RuntimeError):
        ihm_cables.rows(ihm_cables.CABLES_WFS, 'L', lambda *_: HEADER + '"POLYGON ((0 0,1 0,1 1', lambda *_: 1)


def test_rows_refuse_a_row_cut_short():
    with pytest.raises(RuntimeError, match='wrong width'):
        ihm_cables.rows(ihm_cables.CABLES_WFS, 'L', lambda *_: HEADER + '"LINESTRING (0 0,1 1)"', lambda *_: 1)


def test_rows_refuse_an_answer_cut_between_rows():
    line = '"LINESTRING (0 0,1 1)",1\n'
    with pytest.raises(RuntimeError, match='1 rows of 2'):
        ihm_cables.rows(ihm_cables.CABLES_WFS, 'L', lambda *_: HEADER + line, lambda *_: 2)


def test_the_feature_count_is_read_from_the_hits_answer(monkeypatch):
    monkeypatch.setattr(
        ihm_cables, 'wfs_query', lambda *_, **__: '<wfs:FeatureCollection numberMatched="224" numberReturned="0">'
    )
    assert ihm_cables.get_matched(ihm_cables.CABLES_WFS, 'L') == 224
    monkeypatch.setattr(ihm_cables, 'wfs_query', lambda *_, **__: '<ows:ExceptionReport/>')
    with pytest.raises(RuntimeError, match='no feature count'):
        ihm_cables.get_matched(ihm_cables.CABLES_WFS, 'L')


def test_features_refuse_a_feature_without_its_identifier():
    pages = {('ms:CBLSUB_P3', 0): HEADER + '"LINESTRING (0.1 0.1,0.2 0.2)",\n'}
    with pytest.raises(RuntimeError, match='without its ID'):
        ihm_cables.features((0, 0, 1, 1), answers(pages), counts(pages))


def test_features_keep_what_meets_the_bounds():
    pages = {
        ('ms:CBLSUB_P3', 0): HEADER + '"LINESTRING (0.1 0.1,0.2 0.2)",7\n"LINESTRING (5 5,6 6)",8\n',
        ('ms:CBLARE_P5', 0): HEADER + '"POLYGON ((0.1 0.1,0.2 0.1,0.2 0.2,0.1 0.1))",9\n',
        ('ms:Aproches.4', 0): CELLS_HEADER + '"POLYGON ((0 0,1 0,1 1,0 1,0 0))",ES400001,,,,,,,,,\n',
    }
    found = ihm_cables.features((0, 0, 1, 1), answers(pages), counts(pages))
    assert {(f['id'], f['properties']['OBJL'], f['properties']['BAND']) for f in found} == {
        ('IHM ENC CBLSUB_P3.7', 'CBLSUB', 3),
        ('IHM ENC CBLARE_P5.9', 'CBLARE', 5),
        ('IHM ENC ES400001', 'M_COVR', 4),
    }


def found(*items):
    out = {}
    for objl, band, text in items:
        out.setdefault(objl, []).append((wkt(text), {'BAND': band}, f'{objl}-{band}'))
    return out


def test_a_band_gives_way_where_a_larger_scale_band_has_cells():
    layers, covered = ihm_cables.layers(
        found(
            ('CBLSUB', 2, 'LINESTRING (0 0.5,2 0.5)'),
            ('CBLSUB', 4, 'LINESTRING (0.2 0.2,0.8 0.8)'),
            ('M_COVR', 2, 'POLYGON ((-1 -1,3 -1,3 2,-1 2,-1 -1))'),
            ('M_COVR', 4, 'POLYGON ((0 0,1 0,1 1,0 1,0 0))'),
        )
    )
    general = [(geom.Length(), attrs) for geom, attrs, ident in layers['CBLSUB'] if ident == 'CBLSUB-2']
    assert sorted(general, key=lambda item: item[0]) == [
        (pytest.approx(1.0), {'INFORM': 'IHM ENC', '_maxzoom': chart.BAND_MINZOOM[3] - 1}),
        (pytest.approx(1.0), {'INFORM': 'IHM ENC'}),
    ]
    approach = [attrs for _, attrs, ident in layers['CBLSUB'] if ident == 'CBLSUB-4']
    assert approach == [{'INFORM': 'IHM ENC', '_minzoom': chart.BAND_MINZOOM[3]}]
    assert covered.GetArea() == pytest.approx(12.0)
    assert 'M_COVR' not in layers


def test_no_cells_cover_nothing():
    layers, covered = ihm_cables.layers(found(('CBLARE', 3, 'POLYGON ((0 0,1 0,1 1,0 0))')))
    assert covered is None
    assert [attrs for _, attrs, _ in layers['CBLARE']] == [{'INFORM': 'IHM ENC', '_minzoom': chart.BAND_MINZOOM[2]}]


def test_other_sources_cables_give_way_inside_the_cells():
    covered = wkt('POLYGON ((0 0,1 0,1 1,0 1,0 0))')
    items = [
        (wkt('LINESTRING (0.5 0.5,2 0.5)'), {}, 'across'),
        (wkt('LINESTRING (0.2 0.2,0.8 0.8)'), {}, 'inside'),
        (wkt('LINESTRING (5 5,6 6)'), {}, 'away'),
    ]
    kept = ihm_cables.cut(items, covered)
    assert [(ident, round(geom.Length(), 6)) for geom, _, ident in kept] == [('across', 1.0), ('away', 1.414214)]
    assert ihm_cables.cut(items, None) is items
