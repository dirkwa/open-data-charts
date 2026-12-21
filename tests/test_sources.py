import io
import json
import os
import shutil
import urllib.error
import urllib.parse
import zipfile

import numpy as np
import pytest

from odc import chart, osm, shom, sources, units


def separation_tif(path, value, bounds=(-180.0, -90.0, 180.0, 90.0), step=0.5):
    """A separation of `value` metres over `bounds`, nodata elsewhere."""
    from osgeo import gdal

    from odc import lat_model

    width, height = round((bounds[2] - bounds[0]) / step), round((bounds[3] - bounds[1]) / step)
    ds = gdal.GetDriverByName('GTiff').Create(str(path), width, height, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((bounds[0], step, 0.0, bounds[3], 0.0, -step))
    ds.SetProjection(lat_model.wgs84())
    ds.GetRasterBand(1).SetNoDataValue(lat_model.NODATA)
    ds.GetRasterBand(1).Fill(value)
    ds = None
    return str(path)


def uniform_separation(monkeypatch, tmp_path, value, bounds=(-180.0, -90.0, 180.0, 90.0), step=0.5):
    path = separation_tif(tmp_path / 'separation.tif', value, bounds, step)
    monkeypatch.setattr(sources, 'msl_separation', lambda region_bounds, tmp: path)


def test_wfs_layers_are_paged_by_their_key_and_keep_stable_ids(monkeypatch):
    rows = [{'type': 'Feature', 'id': f'x.fid-{i}', 'properties': {'gid': 10 + i}, 'geometry': None} for i in range(5)]
    asked = []

    def get(url, **_):
        assert 'DescribeFeatureType' in url
        return io.BytesIO(b'<xsd:element name="gid"/><xsd:element name="nom"/>')

    def get_json(url, **_):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        asked.append(query)
        start = int(query['startIndex'])
        return {'features': [dict(row) for row in rows[start : start + 2]]}

    monkeypatch.setattr(shom, 'get', get)
    monkeypatch.setattr(shom, 'get_json', get_json)
    monkeypatch.setattr(sources, 'WFS_PAGE', 2)
    features = sources.wfs_features('TOPONYMIE_BDD_WFS:toponymes', (0.0, 0.0, 1.0, 1.0))
    assert [f['id'] for f in features] == [f'toponymes.{10 + i}' for i in range(5)]
    assert {q['sortBy'] for q in asked} == {'gid'}
    assert [q['startIndex'] for q in asked] == ['0', '2', '4']


def test_the_newest_release_of_the_danish_model_is_taken(monkeypatch):
    listing = ''.join(
        f"<a href='/main.html?download&weblink=x&subfolder={year}'>{year}</a>" for year in ('2022', '2024', '2023')
    )
    monkeypatch.setattr(shom, 'get', lambda url, **kw: io.BytesIO(listing.encode()))
    assert sources.ddm_release() == '2024'


def test_a_kartverket_request_covers_its_chunk_on_the_coverage_cells():
    query = urllib.parse.parse_qs(
        urllib.parse.urlparse(sources.kartverket_request(sources.KARTVERKET_GRID, 60, 4)).query
    )
    (x, y) = ([float(v) for v in query_subset[2:-1].split(',')] for query_subset in sorted(query['subset']))
    for edge in (*x, *y):
        assert (edge - sources.KARTVERKET_CELL_EDGE_M) % sources.KARTVERKET_CELL_M == 0
    # 60-62 N, 4-6 E reaches (-111654, 6685590) to (29693, 6923060) in UTM 33.
    assert x[0] < -111654 and x[1] > 29693 and y[0] < 6685590 and y[1] > 6923060


def test_a_bsh_window_covers_its_chunk_on_the_model_cells_and_stays_inside_it():
    w, s, e, n = sources.bsh_window('northsea', sources.BSH_GRID, 54, 7)
    for edge in (w, s, e, n):
        assert edge % sources.BSH_CELL_M['northsea'] == 0
    # 54-55 N, 7-8 E reaches (369317, 5984362) to (436171, 6096012) in UTM 32.
    assert w < 369317 and e > 436171 and s < 5984362 and n > 6096012
    # The Baltic model starts at 500000 E: a chunk of 8-9 E reaches just past it.
    assert sources.bsh_window('balticsea', sources.BSH_GRID, 54, 8)[0] == sources.BSH_SEAS['balticsea'][0]
    assert sources.bsh_window('balticsea', sources.BSH_GRID, 54, 6) is None
    # The Baltic's 10 m cells: the window's south edge stops at the model's.
    w, s, e, n = sources.bsh_window('balticsea', sources.BSH_GRID, 53, 13)
    assert all(edge % 10 == 0 for edge in (w, s, e, n))
    assert s == sources.BSH_SEAS['balticsea'][1]


def bsh_world(monkeypatch, emodnet_height):
    """BSH's North Sea 10 m below NHN west of 400000 E (about 7.5 E), with a
    600 m gap around 7.3 E 54.5 N, and 6 m over 2 km around 9.05 E 54.3 N, but
    3 m over the 50 m at its centre; its Baltic 10 m below NHN over 3 km around
    9.1 E 54.5 N, but 4 m over the 30 m at its centre; NHN 2 m above LAT north
    of 53.8 N (DKLAT), 2.5 m south of it (NLLAT); EMODnet flat at
    `emodnet_height`."""
    from osgeo import osr

    from odc import lat_model

    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    utm = osr.SpatialReference()
    utm.ImportFromEPSG(25832)
    utm.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    gap_e, gap_n, _ = osr.CoordinateTransformation(wgs84, utm).TransformPoint(7.3, 54.5)
    shoal_e, shoal_n, _ = osr.CoordinateTransformation(wgs84, utm).TransformPoint(9.1, 54.5)
    bank_e, bank_n, _ = osr.CoordinateTransformation(wgs84, utm).TransformPoint(9.05, 54.3)

    def save_url(url, path, timeout=600):
        if url == sources.GCG2016:
            raster(path, 4326, (6.0, 0.01, 0, 57.0, 0, -0.01), np.full((500, 500), 40.0, 'float32'), -9999.0)
        elif url == sources.DKLAT:
            raster(path, 4326, (6.0, 0.01, 0, 57.0, 0, -0.01), np.full((320, 500), 38.0, 'float32'), -32768.0)
        elif url == sources.NLLAT:
            raster(path, 4326, (6.0, 0.01, 0, 53.8, 0, -0.01), np.full((180, 500), 37.5, 'float32'), -32768.0)
        elif url.startswith('https://ows.emodnet-bathymetry.eu/'):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            (lat, lon) = ([int(v) for v in subset.split('(')[1][:-1].split(',')] for subset in sorted(query['subset']))
            cells = np.full(((lat[1] - lat[0]) * 960, (lon[1] - lon[0]) * 960), emodnet_height, 'float32')
            raster(path, 4326, (lon[0], 1 / 960, 0, lat[1], 0, -1 / 960), cells, -9999.0)
        else:
            [sea] = [sea for sea, dgm in sources.BSH_DGM.items() if dgm == url]
            bsh_dgm(path, sea, (gap_e, gap_n), (bank_e, bank_n), (shoal_e, shoal_n))

    monkeypatch.setattr(sources, 'save_url', save_url)
    monkeypatch.setattr(sources, 'BSH_GRID', lat_model.Grid(1 / 240, 1))


def bsh_dgm(path, sea, gap, bank, shoal):
    """A sea's whole model as BSH serves it, tiled and compressed, each sea
    with its own cell size and no-data value."""
    from osgeo import gdal, osr

    w, s, e, n = sources.BSH_SEAS[sea]
    cell = sources.BSH_CELL_M[sea]
    nodata = -99999.0 if sea == 'northsea' else -3.4028235e38
    cols, rows = (e - w) // cell, (n - s) // cell
    # The Baltic's 880 million cells stay unwritten, which reads as no data.
    options = ['TILED=YES', 'COMPRESS=DEFLATE', 'SPARSE_OK=TRUE']
    ds = gdal.GetDriverByName('GTiff').Create(path, cols, rows, 1, gdal.GDT_Float32, options)
    ds.SetGeoTransform((w, cell, 0, n, 0, -cell))
    ref = osr.SpatialReference()
    ref.ImportFromEPSG(25832)
    ds.SetProjection(ref.ExportToWkt())
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(nodata)
    if sea == 'northsea':
        band.Fill(nodata)
        west = (400000 - w) // cell
        for top in range(0, rows, 512):
            band.WriteArray(np.full((min(512, rows - top), west), -10.0, 'float32'), 0, top)
        row, col = int((n - gap[1]) // cell), int((gap[0] - w) // cell)
        band.WriteArray(np.full((12, 12), nodata, 'float32'), col - 6, row - 6)
        row, col = int((n - bank[1]) // cell), int((bank[0] - w) // cell)
        patch = np.full((40, 40), -6.0, 'float32')
        patch[20, 20] = -3.0
        band.WriteArray(patch, col - 20, row - 20)
    else:
        row, col = int((n - shoal[1]) // cell), int((shoal[0] - w) // cell)
        patch = np.full((300, 300), -10.0, 'float32')
        patch[149:152, 149:152] = -4.0
        band.WriteArray(patch, col - 150, row - 150)


def raster(path, srs, gt, values, nodata):
    from osgeo import gdal, osr

    ds = gdal.GetDriverByName('GTiff').Create(path, values.shape[1], values.shape[0], 1, gdal.GDT_Float32)
    ds.SetGeoTransform(gt)
    ref = osr.SpatialReference()
    ref.ImportFromEPSG(srs)
    ds.SetProjection(ref.ExportToWkt())
    ds.GetRasterBand(1).SetNoDataValue(nodata)
    ds.GetRasterBand(1).WriteArray(values)


def cell(chunk, s, w, lon, lat, step=1 / 240):
    return chunk[int((s + 1 - lat) / step), int((lon - w) / step)]


def test_bsh_depths_go_on_lat_on_top_of_the_earlier_model_and_leave_its_other_chunks_alone(monkeypatch, tmp_path):
    from osgeo import gdal

    bsh_world(monkeypatch, -3.0)
    dem = tmp_path / 'dem'
    dem.mkdir()
    for s in (53, 54):
        for w in (7, 8):
            values = np.full((240, 240), -1.0, 'float32')
            raster(str(dem / f'ddm_{s:+03d}_{w:+04d}.tif'), 4326, (w, 1 / 240, 0, s + 1, 0, -1 / 240), values, -9999.0)
    stale = dem / 'bsh_+54_+008.tif'
    stale.write_bytes(b'')
    tmp = tmp_path / 'tmp'
    tmp.mkdir()
    sources.fetch_bsh((7.1, 53.1, 8.9, 54.9), str(dem), str(tmp))
    north = gdal.Open(str(dem / 'bsh_+54_+007.tif')).ReadAsArray()
    south = gdal.Open(str(dem / 'bsh_+53_+007.tif')).ReadAsArray()
    # BSH's 10 m on LAT: 8 m where DKLAT has NHN 2 m above it, 7.5 m south of 53.8 N where NLLAT has 2.5 m.
    assert cell(north, 54, 7, 7.2, 54.2) == pytest.approx(-8.0)
    assert cell(south, 53, 7, 7.2, 53.4) == pytest.approx(-7.5)
    # East of BSH's waters, and in its gap, the earlier model's depths stand.
    assert cell(north, 54, 7, 7.9, 54.5) == pytest.approx(-1.0)
    assert cell(north, 54, 7, 7.3, 54.5) == pytest.approx(-1.0)
    # 8-9 E has no BSH data: the earlier model's chunks stand alone.
    assert not stale.exists()
    assert sources.dem_grids(str(tmp_path))[-1].endswith('bsh_+54_+007.tif')


def test_bsh_on_emodnet_alone_marks_its_gaps_unknown_and_keeps_emodnet_beyond(monkeypatch, tmp_path):
    from osgeo import gdal

    from odc import build_unit

    bsh_world(monkeypatch, -1.0)
    dem = tmp_path / 'dem'
    dem.mkdir()
    tmp = tmp_path / 'tmp'
    tmp.mkdir()
    sources.fetch_bsh((7.1, 54.1, 8.9, 54.9), str(dem), str(tmp))
    west = gdal.Open(str(dem / 'bsh_+54_+007.tif')).ReadAsArray()
    assert cell(west, 54, 7, 7.3, 54.5) == build_unit.MODEL_HOLE
    assert cell(west, 54, 7, 7.9, 54.5) == pytest.approx(-1.0)
    # A chunk without BSH data still carries EMODnet: no other model stands under it.
    east = gdal.Open(str(dem / 'bsh_+54_+008.tif')).ReadAsArray()
    assert np.allclose(east, -1.0)
    # So does one outside both coverages, where no request is made.
    tmp = tmp_path / 'tmp2'
    tmp.mkdir()
    sources.fetch_bsh((7.1, 52.1, 7.9, 52.9), str(dem), str(tmp))
    assert np.allclose(gdal.Open(str(dem / 'bsh_+52_+007.tif')).ReadAsArray(), -1.0)


def test_bsh_baltic_gives_each_cell_its_shoalest_10_m_sample_and_the_north_sea_stays_bilinear(monkeypatch, tmp_path):
    from osgeo import gdal

    bsh_world(monkeypatch, -1.0)
    dem = tmp_path / 'dem'
    dem.mkdir()
    tmp = tmp_path / 'tmp'
    tmp.mkdir()
    # 9-10 E reaches both seas' files.
    sources.fetch_bsh((9.1, 54.1, 9.9, 54.9), str(dem), str(tmp))
    chunk = gdal.Open(str(dem / 'bsh_+54_+009.tif')).ReadAsArray()
    # The 4 m shoal on LAT, not averaged into the 10 m around it.
    assert cell(chunk, 54, 9, 9.1, 54.5) == pytest.approx(-2.0)
    assert cell(chunk, 54, 9, 9.115, 54.5) == pytest.approx(-8.0)
    # The North Sea's 50 m in the same chunk is still resampled bilinearly:
    # its 3 m cell blends into the 6 m around it.
    assert cell(chunk, 54, 9, 9.05, 54.3) < -1.0
    assert cell(chunk, 54, 9, 9.05, 54.3) > -4.0
    assert cell(chunk, 54, 9, 9.05, 54.293) == pytest.approx(-4.0)
    # Where neither file has data, whatever value each calls no data, EMODnet stands.
    assert cell(chunk, 54, 9, 9.02, 54.2) == pytest.approx(-1.0)
    assert cell(chunk, 54, 9, 9.8, 54.8) == pytest.approx(-1.0)
    assert chunk.min() >= -8.0


def test_wsv_estuaries_go_on_lat_shoalest_first_cut_to_what_each_keeps(monkeypatch, tmp_path):
    import zipfile

    from osgeo import gdal, osr

    from odc import lat_model

    bsh_world(monkeypatch, -3.0)
    world = sources.save_url
    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    utm = osr.SpatialReference()
    utm.ImportFromEPSG(25832)
    utm.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    to_utm = osr.CoordinateTransformation(wgs84, utm)
    x0, y0, _ = to_utm.TransformPoint(7.4, 54.6)
    x0, y0 = round(x0, -3), round(y0, -3)

    def save_url(url, path, timeout=600):
        if url == 'https://example.org/older.zip':
            # 10 m below NHN over 30 km, one 100 m cell 2 m below it.
            cells = np.full((300, 300), -10.0, 'float32')
            cells[150, 50] = -2.0
            raster(str(tmp_path / 'older.tif'), 25832, (x0 - 15000, 100, 0, y0 + 15000, 0, -100), cells, -9999.0)
            with zipfile.ZipFile(path, 'w') as archive:
                archive.write(tmp_path / 'older.tif', 'older.tif')
        elif url == 'https://example.org/newer.tif':
            # 6 m below NHN over a 10 km strip, in a file that names no reference system.
            ds = gdal.GetDriverByName('GTiff').Create(path, 100, 300, 1, gdal.GDT_Float32)
            ds.SetGeoTransform((x0, 100, 0, y0 + 15000, 0, -100))
            ds.GetRasterBand(1).SetNoDataValue(-9999.0)
            ds.GetRasterBand(1).WriteArray(np.full((300, 100), -6.0, 'float32'))
        else:
            world(url, path, timeout)

    monkeypatch.setattr(sources, 'save_url', save_url)
    monkeypatch.setattr(
        sources,
        'WSV_MODELS',
        (
            {'url': 'https://example.org/older.zip', 'member': 'older.tif', 'keep': (0, 0, x0 + 5000, 1e7)},
            {'url': 'https://example.org/newer.tif'},
        ),
    )
    monkeypatch.setattr(sources, 'WSV_GRID', lat_model.Grid(1 / 240, 1))
    dem = tmp_path / 'dem'
    dem.mkdir()
    earlier = np.full((240, 240), -1.0, 'float32')
    raster(str(dem / 'ddm_+54_+007.tif'), 4326, (7, 1 / 240, 0, 55, 0, -1 / 240), earlier, -9999.0)
    tmp = tmp_path / 'tmp'
    tmp.mkdir()
    sources.fetch_wsv((7.0, 54.0, 7.99, 54.99), str(dem), str(tmp))
    chunk = gdal.Open(str(dem / 'wsv_+54_+007.tif')).ReadAsArray()
    to_wgs84 = osr.CoordinateTransformation(utm, wgs84)

    def at(x, y):
        lon, lat, _ = to_wgs84.TransformPoint(x, y)
        return cell(chunk, 54, 7, lon, lat)

    # NHN is 2 m above LAT here: the older model's 10 m read 8 m, its 2 m shoal 0 m.
    assert at(x0 - 12000, y0 + 5000) == pytest.approx(-8.0)
    assert at(x0 - 9950, y0 - 50) == pytest.approx(0.0)
    # The newer model lies on top; beyond what the older keeps there is no data, and the
    # earlier model below shows through in the mosaic.
    assert at(x0 + 2500, y0) == pytest.approx(-4.0)
    assert at(x0 + 7500, y0 - 5000) == pytest.approx(-4.0)
    assert at(x0 + 13000, y0) == lat_model.NODATA
    assert sources.dem_grids(str(tmp_path))[-1].endswith('wsv_+54_+007.tif')
    # BSH's chunks are filled from the models below them, never from WSV's.
    bsh_world(monkeypatch, -3.0)
    sources.fetch_bsh((7.1, 54.1, 7.9, 54.9), str(dem), str(tmp))
    lon, lat, _ = to_wgs84.TransformPoint(x0 + 7500, y0 - 5000)
    assert cell(gdal.Open(str(dem / 'bsh_+54_+007.tif')).ReadAsArray(), 54, 7, lon, lat) == pytest.approx(-1.0)
    # Where the models no longer reach, an earlier run's chunks go.
    stale = dem / 'wsv_+52_+009.tif'
    stale.write_bytes(b'')
    monkeypatch.setattr(sources, 'save_url', save_url)
    sources.fetch_wsv((9.0, 52.0, 9.5, 52.5), str(dem), str(tmp))
    assert not list(dem.glob('wsv_*'))


def test_a_microtidal_shore_in_the_emodnet_dtm_is_charted_as_unknown(monkeypatch, tmp_path):
    import numpy as np
    from osgeo import gdal, osr

    from odc import build_unit

    heights = np.array([[-12.0, -3.0, -0.4, 0.0, 1.5, 40.0, -9999.0]], dtype='float32')

    def save_url(url, path, timeout=600):
        ds = gdal.GetDriverByName('GTiff').Create(path, heights.shape[1], 1, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((2.0, 1 / 960, 0.0, 41.0, 0.0, -1 / 960))
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4326)
        ds.SetProjection(srs.ExportToWkt())
        ds.GetRasterBand(1).SetNoDataValue(-9999.0)
        ds.GetRasterBand(1).WriteArray(heights)

    monkeypatch.setattr(sources, 'save_url', save_url)
    hole = build_unit.MODEL_HOLE
    for microtidal, expected in (
        (False, [-12, -3, -0.4, 0, 1.5, -9999, -9999]),
        (True, [-12, -3, hole, hole, hole, -9999, -9999]),
    ):
        target = tmp_path / str(microtidal)
        target.mkdir()
        sources.fetch_emodnet((2.1, 39.1, 2.2, 39.2), str(target), microtidal)
        out = gdal.Open(str(target / 'emodnet_+39_+002.tif')).ReadAsArray()[0]
        assert np.allclose(out, expected)


def test_a_linz_layer_is_asked_for_with_the_key_in_a_header_and_never_truncated(monkeypatch):
    asked = []

    def get(url, headers=None, **_):
        asked.append((url, headers))
        rows = [{'type': 'Feature', 'id': f'layer-7.{i}', 'properties': {'fidn': 100 - i}} for i in range(3)]
        rows[0]['geometry'] = {'type': 'Polygon', 'coordinates': [[[179.0, -40.0], [-179.0, -40.0], [-179.0, -41.0]]]}
        return io.BytesIO(json.dumps({'features': rows, 'numberMatched': matched}).encode())

    monkeypatch.setattr(shom, 'get', get)
    matched = 3
    features = sources.linz_layer('7', (174.0, -37.0, 175.0, -36.0), 'secret')
    assert [f['id'] for f in features] == ['linz-7.100', 'linz-7.98', 'linz-7.99']
    # Across the antimeridian a ring stays east of Greenwich instead of spanning the globe.
    assert features[0]['geometry']['coordinates'] == [[[179.0, -40.0], [181.0, -40.0], [181.0, -41.0]]]
    url, headers = asked[0]
    assert headers == {'Authorization': 'key secret'} and 'secret' not in url
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert query['typeNames'] == 'layer-7' and query['bbox'].startswith('-37.0,174.0,-36.0,175.0')
    matched = 4
    with pytest.raises(RuntimeError, match='3 of 4'):
        sources.linz_layer('7', (174.0, -37.0, 175.0, -36.0), 'secret')


def test_a_linz_400_is_asked_again_and_explained_when_it_stays(monkeypatch):
    answers = []

    def get(url, **_):
        answers.append(url)
        if len(answers) < 3:
            raise urllib.error.HTTPError(url, 400, 'Bad Request', {}, io.BytesIO(b'<Exception>busy</Exception>'))
        return io.BytesIO(b'{"features": []}')

    monkeypatch.setattr(shom, 'get', get)
    assert sources.linz_get('https://example.org/wfs', 'secret', wait=0) == {'features': []}
    assert len(answers) == 3
    answers.clear()
    monkeypatch.setattr(sources, 'LINZ_ATTEMPTS', 2)
    with pytest.raises(RuntimeError, match='400 Bad Request: <Exception>busy'):
        sources.linz_get('https://example.org/wfs', 'secret', wait=0)
    assert len(answers) == 2


@pytest.mark.parametrize(
    'failure',
    [urllib.error.URLError(ConnectionRefusedError(111, 'Connection refused')), TimeoutError('timed out')],
)
def test_a_failed_bsh_request_is_asked_again_and_named_when_it_stays(monkeypatch, tmp_path, failure):
    calls = []

    def save_url(url, path, timeout=600):
        calls.append(url)
        if len(calls) < 3:
            raise failure
        open(path, 'wb').close()

    monkeypatch.setattr(sources, 'save_url', save_url)
    sources.bsh_save('https://example.org/wcs', str(tmp_path / 'part.tif'), wait=0)
    assert len(calls) == 3
    calls.clear()
    monkeypatch.setattr(sources, 'BSH_ATTEMPTS', 2)
    with pytest.raises(RuntimeError, match='https://example.org/wcs'):
        sources.bsh_save('https://example.org/wcs', str(tmp_path / 'part.tif'), wait=0)
    assert len(calls) == 2


def test_chart_layers_need_the_key_and_go_when_the_region_drops_them(tmp_path, monkeypatch):
    stale = tmp_path / 'chart' / '1__DEPARE__4.json'
    stale.parent.mkdir()
    stale.write_text('{}')
    sources.fetch_chart({'sources': ['osm']}, str(tmp_path))
    assert not stale.exists()
    monkeypatch.delenv(sources.LINZ_KEY_ENV, raising=False)
    with pytest.raises(RuntimeError, match=sources.LINZ_KEY_ENV):
        sources.fetch_chart({'sources': ['linz-hydro'], 'bbox': [174.0, -37.0, 175.0, -36.0]}, str(tmp_path))


def test_an_osm_extract_is_tried_again_after_a_dropped_connection(monkeypatch, tmp_path):
    calls = []

    def save_url(url, path, timeout=600):
        calls.append(url)
        if len(calls) < 3:
            raise OSError(101, 'Network is unreachable')
        open(path, 'wb').close()

    monkeypatch.setattr(sources, 'save_url', save_url)
    target = str(tmp_path / 'malta.osm.pbf')
    sources.download_extract(['https://example.org/malta.osm.pbf'], target, wait=0)
    assert calls == ['https://example.org/malta.osm.pbf'] * 3
    assert (tmp_path / 'malta.osm.pbf').exists()


def test_county_extracts_falling_back_to_one_country_extract_download_it_once(monkeypatch, tmp_path):
    calls = []

    def save_url(url, path, timeout=600):
        calls.append(url)
        if 'county' in url:
            raise OSError(101, 'Network is unreachable')
        open(path, 'wb').close()

    monkeypatch.setattr(sources, 'save_url', save_url)
    downloaded = set()
    country = 'https://example.org/sweden.osm.pbf'
    for county in ('skane', 'halland'):
        url = sources.download_extract(
            [f'https://example.org/county/{county}.osm.pbf', country],
            str(tmp_path / f'{county}.osm.pbf'),
            wait=0,
            downloaded=downloaded,
        )
        if url:
            downloaded.add(url)
    assert calls.count(country) == 1
    assert downloaded == {country}


def test_an_emodnet_hr_grid_keeps_the_shoalest_depth_on_its_own_cells():
    import numpy as np

    lines = [
        '-9.10136719;38.73092448;8.79;8.54;8.62;0.10;4;;;;x;;',
        '-9.10149740;38.73079427;;;3.24;;1;0;;;x;;',
        '-9.10136719;38.73079427;-0.20;-0.90;-0.50;0.07;9;;;;x;;',
        '-9.10136719;38.73079427;6.00;5.00;5.50;0.07;9;;;;x;;',
        '-9.10149740;38.73092448;-20.0;-30.0;-25.0;;1;;;;x;;',
    ]
    heights, west, north = sources.emodnet_hr_grid(lines, 7680)
    assert heights.shape == (2, 2)
    assert west == np.floor(-9.10149740 * 7680) / 7680 and north == (np.floor(38.73092448 * 7680) + 1) / 7680
    # Row 0 is north: the land cell there is dropped, the drying bank wins its repeated cell.
    assert np.allclose(heights, [[sources.EMODNET_NODATA, -8.54], [-3.24, 0.9]])


def test_an_emodnet_hr_dtm_giving_heights_keeps_its_sign():
    import numpy as np

    lines = ['-25.44049540;37.70585793;;;-17.14;;;;;;x;;', '-25.44049540;37.70585793;;;-1.50;;;;;;x;;']
    heights, _, _ = sources.emodnet_hr_grid(lines, 3840, heights_given=True)
    assert np.allclose(heights, [[-1.5]])


def test_a_dtm_finer_than_the_chart_grid_keeps_each_chart_cell_s_shoalest_depth(tmp_path, monkeypatch):
    import zipfile

    from osgeo import gdal

    from odc.grid import GRID_STEP

    # Four 1/512' cells inside one chart cell: a single shoal among deep water.
    base_lon, base_lat = 3.0000101, 51.3000101
    step = 1 / 30720
    lines = [
        f'{base_lon + dx * step:.8f};{base_lat + dy * step:.8f};{depth:.2f};{depth:.2f};{depth:.2f};0;1;;;;x;;'
        for (dx, dy), depth in zip([(0, 0), (1, 0), (0, 1), (1, 1)], [12.0, 12.0, 2.5, 12.0], strict=True)
    ]

    def save_url(url, path, **kw):
        with zipfile.ZipFile(path, 'w') as zf:
            zf.writestr('be.emo', '\n'.join(lines) + '\n')

    monkeypatch.setattr(sources, 'save_url', save_url)
    target = tmp_path / 'dem'
    target.mkdir()
    sources.fetch_emodnet_hr([{'id': 'be', 'cells_per_degree': 30720}], str(target), str(tmp_path))
    ds = gdal.Open(str(target / 'emodnethr_00_be.tif'))
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    assert dx == GRID_STEP
    heights = ds.GetRasterBand(1).ReadAsArray()
    col, row = int((base_lon - x0) / dx), int((base_lat - y0) / dy)
    assert heights[row, col] == pytest.approx(-2.5)


def test_a_smoothed_emodnet_hr_grid_never_reads_deeper_than_a_cell_it_lies_in():
    import numpy as np

    from odc.grid import GRID_STEP

    cpd = 3840
    heights = np.full((6, 6), -10.0, dtype='float32')
    heights[2, 3] = -1.0
    heights[0, 0] = sources.EMODNET_NODATA
    west, north = -9.0, 38.75
    smooth, sw, sn = sources.smooth_on_chart_grid(heights, west, north, cpd)
    assert (sw / GRID_STEP).is_integer() and (sn / GRID_STEP).is_integer()
    rows, cols = np.indices(smooth.shape)
    lon = sw + (cols + 0.5) * GRID_STEP
    lat = sn - (rows + 0.5) * GRID_STEP
    r, c = np.floor((north - lat) * cpd).astype(int), np.floor((lon - west) * cpd).astype(int)
    inside = (r >= 0) & (r < 6) & (c >= 0) & (c < 6)
    cell = np.full(smooth.shape, np.nan)
    cell[inside] = heights[r[inside], c[inside]]
    data = inside & (cell != sources.EMODNET_NODATA) & (smooth != sources.EMODNET_NODATA)
    assert data.sum() > 0.8 * inside.sum()
    assert (smooth[data] >= cell[data] - 1e-4).all()
    # Between the shoal and deep water the depth changes gradually, not in one step.
    assert len(np.unique(np.round(smooth[data], 2))) > 3


def test_infomar_writes_only_tiles_with_data_on_their_grid(monkeypatch, tmp_path):
    from osgeo import gdal

    from odc.grid import GRID_STEP

    def export(layer, bounds, width, height, path):
        heights = np.zeros((height, width), np.float32)
        west, south, east, north = bounds
        if east - west > 0.25:
            # The probe: data only in the tile 53.0-53.25 N, 9.5-9.25 W.
            heights[
                round((north - 53.2) / sources.INFOMAR_PROBE_STEP), round((-9.4 - west) / sources.INFOMAR_PROBE_STEP)
            ] = -12.0
        elif (west, south) == (-9.5, 53.0):
            heights[:] = -12.0
            heights[0, 0] = 0.0  # no data
            heights[0, 1] = 40.0  # land
        return heights

    monkeypatch.setattr(sources, 'infomar_export', export)
    monkeypatch.setattr(sources, 'INFOMAR_LAYERS', (('10m_Inshore_IE', GRID_STEP, 0.25),))
    (tmp_path / 'infomar_10m_+052.750_-009.500.tif').write_text('')  # an earlier run's tile
    sources.fetch_infomar((-9.7, 52.9, -9.1, 53.4), str(tmp_path), str(tmp_path))
    written = sorted(p.name for p in tmp_path.glob('infomar_*.tif'))
    assert written == ['infomar_10m_+053.000_-009.500.tif']
    ds = gdal.Open(str(tmp_path / written[0]))
    assert ds.GetGeoTransform() == pytest.approx((-9.5, GRID_STEP, 0.0, 53.25, 0.0, -GRID_STEP))
    band = ds.GetRasterBand(1)
    heights = band.ReadAsArray()
    assert heights[0, 0] == band.GetNoDataValue() and heights[0, 1] == band.GetNoDataValue()
    assert heights[1, 1] == -12.0


def test_nonna_asks_for_nonna_10_only_where_nonna_100_has_data(monkeypatch, tmp_path):
    from osgeo import gdal

    from odc import lat_model
    from odc.grid import GRID_STEP

    asked = []

    def coverage(name, bounds, path, wait=0):
        asked.append((name, bounds))
        west, south, east, north = bounds
        step = (east - west) / 40
        heights = np.full((40, 40), 3.4e38, np.float32)
        centre = (round((west + east) / 2, 3), round((south + north) / 2, 3))
        if centre in ((-123.5, 49.5), (-123.75, 49.25), (-123.75, 49.75)):
            heights[:] = -50.0 if name == '100' else -12.0
            heights[:, 0] = 40.0  # land
        ds = gdal.GetDriverByName('GTiff').Create(path, 40, 40, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((west, step, 0.0, north, 0.0, -step))
        ds.SetProjection(lat_model.wgs84())
        ds.GetRasterBand(1).SetNoDataValue(3.4e38)
        ds.GetRasterBand(1).WriteArray(heights)
        ds = None
        return heights != np.float32(3.4e38)

    monkeypatch.setattr(sources, 'nonna_coverage', coverage)
    (tmp_path / 'nonna_10m_+048.000_-0124.000.tif').write_text('')  # an earlier run's tile
    sources.fetch_nonna((-124.5, 48.6, -123.2, 50.2), str(tmp_path), str(tmp_path))
    assert sorted(b for n, b in asked if n == '10') == [
        (-124.0, 49.0, -123.5, 49.5),
        (-124.0, 49.5, -123.5, 50.0),
        (-123.5, 49.0, -123.0, 49.5),
        (-123.5, 49.5, -123.0, 50.0),
    ]
    written = sorted(p.name for p in tmp_path.glob('nonna_*.tif'))
    assert written == [
        'nonna_100m_+049.000_-0124.000.tif',
        'nonna_10m_+049.000_-0124.000.tif',
        'nonna_10m_+049.500_-0124.000.tif',
    ]
    ds = gdal.Open(str(tmp_path / 'nonna_10m_+049.000_-0124.000.tif'))
    assert ds.GetGeoTransform() == pytest.approx((-124.0, GRID_STEP, 0.0, 49.5, 0.0, -GRID_STEP))
    band = ds.GetRasterBand(1)
    heights = band.ReadAsArray()
    assert heights[0, 0] == band.GetNoDataValue()
    assert heights[0, -1] == -12.0


def test_nonna_waits_out_a_service_that_is_down_or_refuses_and_then_stops_the_region(monkeypatch, tmp_path):
    import http.client
    import urllib.error

    from osgeo import gdal

    from odc import lat_model

    answers = []

    def save_url(url, path, timeout=600):
        answer = answers.pop(0)
        if answer == 'cut':
            raise http.client.IncompleteRead(b'', 1000)
        if answer == 'refused':
            raise urllib.error.HTTPError(url, 403, 'Forbidden', {}, None)
        if answer == 'bad':
            raise urllib.error.HTTPError(url, 400, 'Bad Request', {}, None)
        if not answer:
            raise urllib.error.HTTPError(url, 503, 'Service Unavailable', {}, None)
        ds = gdal.GetDriverByName('GTiff').Create(path, 4, 4, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((-124.0, 0.25, 0.0, 50.0, 0.0, -0.25))
        ds.SetProjection(lat_model.wgs84())
        ds.GetRasterBand(1).Fill(-20.0)
        ds = None

    monkeypatch.setattr(sources, 'save_url', save_url)
    path = str(tmp_path / 'nonna.tif')
    answers[:] = [False, 'cut', 'refused', True]
    assert sources.nonna_coverage('100', (-124.0, 49.0, -123.0, 50.0), path, wait=0).all()
    # Any other refusal would get the same answer again.
    answers[:] = ['bad', True]
    with pytest.raises(urllib.error.HTTPError):
        sources.nonna_coverage('100', (-124.0, 49.0, -123.0, 50.0), path, wait=0)
    answers[:] = [False] * sources.NONNA_ATTEMPTS
    with pytest.raises(sources.ServiceDown, match='not built'):
        sources.nonna_coverage('100', (-124.0, 49.0, -123.0, 50.0), path, wait=0)


def test_a_source_that_is_down_fails_the_fetch_with_a_clear_error(monkeypatch, tmp_path, capsys):
    region = tmp_path / 'region.json'
    region.write_text('{}')

    def down(region, out):
        raise sources.ServiceDown("CHS's NONNA service is down")

    monkeypatch.delenv('GITHUB_TOKEN', raising=False)
    monkeypatch.setattr(sources, 'FETCHERS', {'dem': down})
    monkeypatch.setattr(sources.sys, 'argv', ['sources', str(region), str(tmp_path / 'inputs'), 'dem'])
    with pytest.raises(SystemExit) as stop:
        sources.main()
    assert stop.value.code == 1
    assert "::error::CHS's NONNA service is down" in capsys.readouterr().out


def test_nonna_water_between_close_survey_lines_is_interpolated():
    nodata = np.float32(3.4e38)
    heights = np.full((7, 9), nodata, np.float32)
    heights[0, :] = -10.0
    heights[4, :] = -30.0
    heights[6, 0:3] = -30.0
    heights[5, 4] = 2.0  # land below the second line
    heights[6, 4] = -40.0
    filled = sources.fill_between_lines(heights, nodata, 4)
    assert filled[1:4, 6].tolist() == [-15.0, -20.0, -25.0]
    assert filled[5, 0] == -30.0
    # Not across land, and not where only one side has water.
    assert filled[5, 4] == 2.0 and filled[5, 6] == nodata
    assert (sources.fill_between_lines(heights, nodata, 3)[1:4] == nodata).all()


def test_nonna_land_above_the_cut_still_stops_the_fill(monkeypatch, tmp_path):
    from osgeo import gdal

    from odc import lat_model

    nodata = np.float32(3.4e38)
    source = {}

    def coverage(name, bounds, path, wait=0):
        west, south, east, north = bounds
        step = (east - west) / 40
        heights = np.full((40, 40), nodata, np.float32)
        if name == '100':
            source['transform'] = (west, step, north)
            heights[::2] = -20.0  # survey lines with gaps of one source row
            heights[1::2, 20] = 40.0  # an islet in each gap
        ds = gdal.GetDriverByName('GTiff').Create(path, 40, 40, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((west, step, 0.0, north, 0.0, -step))
        ds.SetProjection(lat_model.wgs84())
        ds.GetRasterBand(1).SetNoDataValue(float(nodata))
        ds.GetRasterBand(1).WriteArray(heights)
        ds = None
        return heights != nodata

    monkeypatch.setattr(sources, 'nonna_coverage', coverage)
    sources.fetch_nonna((-123.9, 49.1, -123.8, 49.2), str(tmp_path), str(tmp_path))
    ds = gdal.Open(str(tmp_path / 'nonna_100m_+049.000_-0124.000.tif'))
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    band = ds.GetRasterBand(1)
    heights = band.ReadAsArray()
    west, step, north = source['transform']

    def at(row, col):
        lon, lat = west + (col + 0.5) * step, north - (row + 0.5) * step
        return heights[int((lat - y0) / dy), int((lon - x0) / dx)]

    assert at(21, 10) == -20.0
    assert at(21, 20) == band.GetNoDataValue()


def test_nonna_seams_between_source_tiles_take_the_shoaler_side():
    heights = np.array(
        [
            [-5.0, 9e9, -3.0, -4.0],
            [-5.0, 9e9, -3.0, 9e9],
            [9e9, 9e9, 9e9, -4.0],
        ],
        np.float32,
    )
    data = heights != np.float32(9e9)
    heights, data = sources.close_seams(heights, data)
    assert heights[0, 1] == -3.0 and heights[1, 1] == -3.0
    assert heights[1, 3] == -4.0
    # Gaps at the edge, or wider than one cell, stay empty.
    assert not data[2, 0] and not data[2, 1] and not data[2, 2]


def test_the_catalan_model_keeps_the_shoalest_metre_of_each_cell_and_only_its_own_chunks(tmp_path, monkeypatch):
    import numpy as np
    from osgeo import gdal, osr

    from odc import lat_model

    # 2 km of a 1 m model off Barcelona in UTM 31N: a 4 m channel bed with a
    # 1 m rock in each 10 m square, and land of 20 m to the north.
    heights = np.full((2000, 2000), -4.0, dtype='float32')
    heights[::10, ::10] = -1.0
    heights[:500] = 20.0
    model = str(tmp_path / 'icgc.tif')
    ds = gdal.GetDriverByName('GTiff').Create(model, 2000, 2000, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((431000.0, 1.0, 0.0, 4582000.0, 0.0, -1.0))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(25831)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).SetNoDataValue(-9999.0)
    ds.GetRasterBand(1).WriteArray(heights)
    # Like the real model's overviews, which average the rocks away.
    ds.BuildOverviews('AVERAGE', [2, 4, 8, 16, 32])
    ds = None
    monkeypatch.setattr(sources, 'icgc_model', lambda tmp: str(tmp_path / 'copy.tif'))
    shutil.copy(model, tmp_path / 'copy.tif')
    monkeypatch.setattr(sources, 'ICGC_GRID', lat_model.Grid(1 / 4000, 1))
    uniform_separation(monkeypatch, tmp_path, 0.25)
    target = tmp_path / 'dem'
    target.mkdir()
    sources.fetch_icgc((-1.0, 39.0, 3.5, 43.0), str(target), str(tmp_path))
    assert sorted(p.name for p in target.iterdir()) == ['icgc_+41_+002.tif']
    out = gdal.Open(str(target / 'icgc_+41_+002.tif')).ReadAsArray()
    water = out[(out != lat_model.NODATA) & (out < 0)]
    # On LAT, a quarter metre below mean sea level here. Only a cell that a
    # chunk edge cuts to a sliver can miss its rocks.
    assert water.size and (water == -0.75).mean() > 0.95
    assert not ((out > lat_model.MAX_HEIGHT_M) & (out != lat_model.NODATA)).any()


def test_the_mirrored_catalan_model_is_joined_from_its_checked_parts(monkeypatch, tmp_path):
    parts = {f'{sources.ICGC_FILE}.part-0{i}': bytes([i]) * 3 for i in range(2)}
    assets = {name: (f'https://example.org/{name}', f'sha256:{name}') for name in parts}
    assets['other.tif'] = ('https://example.org/other.tif', 'sha256:x')
    monkeypatch.setattr(sources, 'release_assets', lambda url: assets)
    checked = []

    def save_square(url, digest, path):
        name = url.rsplit('/', 1)[1]
        checked.append(digest)
        (tmp_path / name).write_bytes(parts[name])

    monkeypatch.setattr(sources, 'save_square', save_square)
    model = sources.icgc_model(str(tmp_path))
    assert open(model, 'rb').read() == bytes([0, 0, 0, 1, 1, 1])
    assert checked == [f'sha256:{name}' for name in sorted(parts)]


def test_a_region_away_from_catalonia_fetches_no_catalan_model(monkeypatch, tmp_path):
    monkeypatch.setattr(sources, 'icgc_model', lambda tmp: pytest.fail('fetched'))
    monkeypatch.setattr(sources, 'msl_separation', lambda bounds, tmp: pytest.fail('fetched'))
    sources.fetch_icgc((10.0, 40.0, 12.0, 42.0), str(tmp_path), str(tmp_path))


def test_the_rion_survey_keeps_the_shoalest_metre_of_each_chart_cell(tmp_path, monkeypatch):
    import numpy as np
    from osgeo import gdal, osr

    from odc import lat_model

    # The survey's 5 m grid of whole metres over the strait: a 60 m sill
    # with a 52 m crest in every second row and column, and no data along
    # its western edge, where EMODnet stands.
    step_lon, step_lat = 0.0000576686, 0.0000446520
    depths = np.full((600, 600), -60, dtype='int16')
    depths[::2, ::2] = -52
    depths[:, :20] = -9999
    model = tmp_path / 'source.tif'
    ds = gdal.GetDriverByName('GTiff').Create(str(model), 600, 600, 1, gdal.GDT_Int16)
    ds.SetGeoTransform((21.75, step_lon, 0.0, 38.32, 0.0, -step_lat))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).SetNoDataValue(-9999)
    ds.GetRasterBand(1).WriteArray(depths)
    ds = None
    monkeypatch.setattr(sources, 'save_url', lambda url, path, **kw: shutil.copy(model, path))
    uniform_separation(monkeypatch, tmp_path, 0.5)
    target = tmp_path / 'dem'
    target.mkdir()
    sources.fetch_rion((21.08, 34.3, 31.66, 42.05), str(target), str(tmp_path))
    assert sorted(p.name for p in target.iterdir()) == ['rion_+38_+021.tif']
    out = gdal.Open(str(target / 'rion_+38_+021.tif')).ReadAsArray()
    water = out[out != lat_model.NODATA]
    assert water.size and set(np.unique(water)) <= {-51.5, -59.5}
    # Only a cell that the survey's edge cuts to a sliver can miss its crest.
    assert (water == -51.5).mean() > 0.95
    assert not (tmp_path / 'rion.tif').exists()


def test_the_tagus_model_keeps_its_shoalest_height_per_cell_and_drops_land(tmp_path, monkeypatch):
    import numpy as np
    from osgeo import gdal, osr

    from odc import lat_model

    # 5 km of the model in the Mar da Palha on PT-TM06/ETRS89, 25 m, heights
    # above ZH: a 6 m channel with a 1 m bank in every second row and column,
    # land of 8 m along the north and no data to the west.
    heights = np.full((200, 200), -6.0, dtype='float32')
    heights[::2, ::2] = -1.0
    heights[:40] = 8.0
    heights[:, :40] = 3.4028234663852886e38
    model = tmp_path / 'source.tif'
    ds = gdal.GetDriverByName('GTiff').Create(str(model), 200, 200, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((-85000.0, 25.0, 0.0, -90000.0, 0.0, -25.0))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(3763)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).SetNoDataValue(3.4028234663852886e38)
    ds.GetRasterBand(1).WriteArray(heights)
    ds = None
    monkeypatch.setattr(sources, 'ih_tejo_model', lambda tmp: str(shutil.copy(model, tmp_path / 'copy.tif')))
    target = tmp_path / 'dem'
    target.mkdir()
    sources.fetch_ih_tejo((-10.545, 35.463, -6.33, 44.086), str(target), str(tmp_path))
    assert sorted(p.name for p in target.iterdir()) == ['ih_+38_-010.tif']
    out = gdal.Open(str(target / 'ih_+38_-010.tif')).ReadAsArray()
    water = out[(out != lat_model.NODATA) & (out < 0)]
    # Each cell spans about one model cell: most hold a bank, none deepens it.
    assert water.size and set(np.unique(water)) <= {-1.0, -6.0}
    assert (water == -1.0).mean() > 0.2
    assert not ((out > lat_model.MAX_HEIGHT_M) & (out != lat_model.NODATA)).any()
    assert not (tmp_path / 'copy.tif').exists()


def test_the_mirrored_tagus_model_is_checked_against_its_digest(monkeypatch, tmp_path):
    asset = (f'https://example.org/{sources.IH_TEJO_FILE}', 'sha256:abc')
    monkeypatch.setattr(sources, 'release_assets', lambda url: {sources.IH_TEJO_FILE: asset})
    checked = []
    monkeypatch.setattr(sources, 'save_square', lambda url, digest, path: checked.append((url, digest, path)))
    model = sources.ih_tejo_model(str(tmp_path))
    assert checked == [(*asset, model)]


def test_a_release_without_the_tagus_model_fails_the_fetch(monkeypatch, tmp_path):
    monkeypatch.setattr(sources, 'release_assets', lambda url: {})
    with pytest.raises(RuntimeError):
        sources.ih_tejo_model(str(tmp_path))


def test_a_region_away_from_the_tagus_fetches_no_ih_model(monkeypatch, tmp_path):
    monkeypatch.setattr(sources, 'ih_tejo_model', lambda tmp: pytest.fail('fetched'))
    sources.fetch_ih_tejo((-17.576, 31.954, -15.471, 33.722), str(tmp_path), str(tmp_path))


def test_vanern_s_depths_become_heights_on_its_mean_level_and_land_stays_empty(tmp_path, monkeypatch):
    import numpy as np
    from osgeo import gdal, osr

    from odc import lat_model

    # SWEREF 99 TM, 25 m, depths positive down, islands and shore NaN.
    depths = np.full((200, 200), 30.0, dtype='float32')
    depths[:, :50] = np.nan
    model = tmp_path / 'source.tif'
    ds = gdal.GetDriverByName('GTiff').Create(str(model), 200, 200, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((360000.0, 25.0, 0.0, 6530000.0, 0.0, -25.0))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(3006)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).SetNoDataValue(float('nan'))
    ds.GetRasterBand(1).WriteArray(depths)
    ds = None
    monkeypatch.setattr(sources, 'save_url', lambda url, path, **kw: shutil.copy(model, path))
    target = tmp_path / 'dem'
    target.mkdir()
    sources.fetch_vanern((12.0, 58.0, 15.0, 60.0), str(target), str(tmp_path))
    assert sorted(p.name for p in target.iterdir()) == ['vanern_+58_+012.tif']
    out = gdal.Open(str(target / 'vanern_+58_+012.tif')).ReadAsArray()
    water = out[out != lat_model.NODATA]
    assert water.size and np.allclose(water, -30.0)
    assert (out == lat_model.NODATA).sum() > out.size / 2
    assert not (tmp_path / 'vanern.tif').exists()
    assert sources.lake_grids(str(tmp_path)) == [str(target / 'vanern_+58_+012.tif')]


def test_a_region_away_from_vanern_fetches_no_lake_model(monkeypatch, tmp_path):
    monkeypatch.setattr(sources, 'save_url', lambda url, path, **kw: pytest.fail('fetched'))
    sources.fetch_vanern((11.26, 58.09, 11.9, 59.52), str(tmp_path), str(tmp_path))


def test_a_region_away_from_the_strait_fetches_no_rion_survey(monkeypatch, tmp_path):
    monkeypatch.setattr(sources, 'save_url', lambda url, path, **kw: pytest.fail('fetched'))
    monkeypatch.setattr(sources, 'msl_separation', lambda bounds, tmp: pytest.fail('fetched'))
    sources.fetch_rion((9.8, 34.3, 21.1, 39.9), str(tmp_path), str(tmp_path))


def test_ausseabed_models_go_on_lat_newer_on_top_and_deep_chunks_left_to_etopo(monkeypatch, tmp_path):
    from osgeo import gdal

    from odc import lat_model

    step = 1 / 240
    asked = []

    def save_zip_members(url, members, folder):
        asked.append(url)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, members[0])
        if url == 'one.zip':
            # 20 m below mean sea level with a 1 m shoal from 10 to 11 S, 1000 m below it further south.
            cells = np.full((480, 240), -20.0, 'float32')
            cells[60, 30] = -1.0
            cells[240:] = -1000.0
            raster(path, 4326, (145, step, 0, -10, 0, -step), cells, -9999.0)
        elif url == 'two.zip':
            raster(path, 4326, (145.5, step, 0, -10, 0, -step), np.full((120, 120), -5.0, 'float32'), -9999.0)
        else:
            raise AssertionError(url)

    def save_url(url, path, timeout=600):
        assert url == sources.AUSSEABED_LPT
        # Lowest tide 2 m below mean sea level, undefined over a strip of coast.
        lpt = np.full((320, 320), -2.0, 'float32')
        lpt[150:170, 150:170] = np.nan
        raster(path, 4326, (140, 1 / 32, 0, -5, 0, -1 / 32), lpt, np.nan)

    monkeypatch.setattr(sources, 'save_url', save_url)
    monkeypatch.setattr(sources, 'save_zip_members', save_zip_members)
    monkeypatch.setattr(
        sources,
        'AUSSEABED_MODELS',
        (
            ('one.zip', ('old.tif',), (145.0, -12.0, 146.0, -10.0)),
            ('two.zip', ('new.tif',), (145.5, -10.5, 146.0, -10.0)),
            ('far.zip', ('far.tif',), (121.0, -18.0, 124.0, -8.0)),
        ),
    )
    monkeypatch.setattr(sources, 'AUSSEABED_GRID', lat_model.Grid(step, 1))
    dem = tmp_path / 'dem'
    dem.mkdir()
    stale = dem / 'ausseabed_-20_+150.tif'
    stale.write_bytes(b'')
    tmp = tmp_path / 'tmp'
    tmp.mkdir()
    sources.fetch_ausseabed((144.5, -12.5, 146.5, -9.5), str(dem), str(tmp))
    assert asked == ['one.zip', 'two.zip']
    assert sorted(p.name for p in dem.iterdir()) == ['ausseabed_-11_+145.tif']
    chunk = gdal.Open(str(dem / 'ausseabed_-11_+145.tif')).ReadAsArray()
    assert cell(chunk, -11, 145, 145.2, -10.6) == pytest.approx(-18.0)
    # Where the tide model leaves the coast undefined, the nearest lowest tide stands.
    assert cell(chunk, -11, 145, 145.1, -10.1) == pytest.approx(-18.0)
    assert cell(chunk, -11, 145, 145 + 30.5 * step, -10 - 60.5 * step) == pytest.approx(1.0)
    assert cell(chunk, -11, 145, 145.7, -10.3) == pytest.approx(-3.0)
    assert sources.dem_grids(str(tmp_path)) == [str(dem / 'ausseabed_-11_+145.tif')]


def test_a_projected_ausseabed_model_lies_on_the_national_one_by_its_shoalest_sample(monkeypatch, tmp_path):
    from osgeo import gdal

    from odc.grid import GRID_STEP

    def save_zip_members(url, members, folder):
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, members[0])
        if url == 'national.zip':
            # Off the chart grid by a quarter of a cell.
            off = (150.00003, 0.01, 0, -32.99997, 0, -0.01)
            raster(path, 4326, off, np.full((100, 100), -40.0, 'float32'), -9999.0)
        else:
            # 5 m cells in UTM zone 56 south, 12 m deep with one 2 m shoal.
            cells = np.full((400, 400), -12.0, 'float32')
            cells[200, 200] = -2.0
            raster(path, 32756, (288000, 5, 0, 6255000, 0, -5), cells, -9999.0)

    monkeypatch.setattr(sources, 'save_zip_members', save_zip_members)
    extent = (150.0, -34.0, 151.0, -33.0)
    monkeypatch.setattr(sources, 'AUSSEABED_NATIONAL', ('national.zip', ('national.tif',), extent))
    monkeypatch.setattr(sources, 'AUSSEABED_MODELS', (('nsw.zip', ('nsw.tif',), extent),))
    bounds = (150.5, -33.9, 150.9, -33.6)
    mosaic = sources.ausseabed_model(bounds, str(tmp_path), national=True)
    ds = gdal.Open(mosaic)
    x0, xstep, _, y0, _, ystep = ds.GetGeoTransform()
    assert xstep == pytest.approx(GRID_STEP)
    assert x0 / GRID_STEP == pytest.approx(round(x0 / GRID_STEP), abs=1e-6)
    assert y0 / GRID_STEP == pytest.approx(round(y0 / GRID_STEP), abs=1e-6)
    heights = ds.ReadAsArray()
    assert heights.max() == pytest.approx(-2.0)
    assert (heights == -40.0).any()
    assert (heights == -12.0).any()
    assert sources.ausseabed_model(bounds, str(tmp_path / 'none')) is not None
    monkeypatch.setattr(sources, 'AUSSEABED_MODELS', ())
    assert sources.ausseabed_model(bounds, str(tmp_path / 'none')) is None


def test_zip_members_come_by_their_own_ranges_and_inflate_whole(monkeypatch, tmp_path):
    import zipfile

    archive = tmp_path / 'models.zip'
    big = os.urandom(3 << 20)
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('readme.txt', 'skip me')
        zf.writestr('grid/w001001.adf', big)
        zf.writestr('grid/hdr.adf', b'header', compress_type=zipfile.ZIP_STORED)
    data = archive.read_bytes()
    ranges = []

    class Response(io.BytesIO):
        def __init__(self, body, headers):
            super().__init__(body)
            self.headers = headers

    def get(url, timeout=120, tries=4, headers=None):
        first, last = (int(v) for v in headers['Range'].removeprefix('bytes=').split('-'))
        ranges.append((first, last))
        return Response(data[first : last + 1], {'Content-Range': f'bytes {first}-{last}/{len(data)}'})

    monkeypatch.setattr(sources.shom, 'get', get)
    monkeypatch.setattr(sources.shom, 'PIECE', 1 << 20)
    members = ('grid/hdr.adf', 'grid/w001001.adf')
    sources.save_zip_members('https://example.org/models.zip', members, str(tmp_path / 'out'))
    assert (tmp_path / 'out' / 'grid' / 'w001001.adf').read_bytes() == big
    assert (tmp_path / 'out' / 'grid' / 'hdr.adf').read_bytes() == b'header'
    assert not (tmp_path / 'out' / 'readme.txt').exists()
    assert sorted(p.name for p in (tmp_path / 'out' / 'grid').iterdir()) == ['hdr.adf', 'w001001.adf']
    assert sum(last - first + 1 for first, last in ranges) < 2 * len(data)


def test_ausseabed_chunks_lie_on_the_chart_grid_so_one_cell_shoals_survive(tmp_path):
    from odc import build_unit

    # A chunk's origin is a whole degree: on its grid's step alone depends
    # whether the builder takes it cell for cell or smooths a shoal away.
    step = sources.AUSSEABED_GRID.step
    path = str(tmp_path / 'ausseabed_-11_+145.tif')
    raster(path, 4326, (145.0, step, 0, -10.0, 0, -step), np.full((4, 4), -10.0, 'float32'), -9999.0)
    assert build_unit.dem_resampling(path) == 'nearest'


class Body(io.BytesIO):
    def __init__(self, data, length):
        super().__init__(data)
        self.headers = {'Content-Length': str(length)}


def test_a_download_cut_short_is_fetched_again(tmp_path, monkeypatch):
    bodies = [Body(b'abc', 6), Body(b'abcdef', 6)]
    monkeypatch.setattr(shom, 'get', lambda url, **kw: bodies.pop(0))
    monkeypatch.setattr(sources, 'SHORT_READ_WAIT_S', 0)
    sources.save_url('https://example.org/x.zip', str(tmp_path / 'x.zip'))
    assert (tmp_path / 'x.zip').read_bytes() == b'abcdef'


def test_a_download_always_cut_short_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(shom, 'get', lambda url, **kw: Body(b'abc', 6))
    monkeypatch.setattr(sources, 'SHORT_READ_WAIT_S', 0)
    with pytest.raises(OSError, match='3 of 6 bytes'):
        sources.save_url('https://example.org/x.zip', str(tmp_path / 'x.zip'))
    assert not (tmp_path / 'x.zip').exists()


def test_a_corrupt_hr_dtm_archive_is_named(monkeypatch, tmp_path):
    def save_url(url, path, timeout=600):
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('X.emo', '2.0;50.0;10;9;9.5\n' * 2000)
        data = bytearray(open(path, 'rb').read())
        data[60:120] = bytes(60)
        open(path, 'wb').write(data)

    monkeypatch.setattr(sources, 'save_url', save_url)
    with pytest.raises(RuntimeError, match='X: broken archive'):
        sources.fetch_emodnet_hr([{'id': 'X', 'cells_per_degree': 7680}], str(tmp_path), str(tmp_path))


def test_an_unreadable_hr_dtm_depth_is_named(monkeypatch, tmp_path):
    def save_url(url, path, timeout=600):
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('X.emo', '2.0;50.0;10;bad;9.5\n')

    monkeypatch.setattr(sources, 'save_url', save_url)
    with pytest.raises(RuntimeError, match='X: broken archive'):
        sources.fetch_emodnet_hr([{'id': 'X', 'cells_per_degree': 7680}], str(tmp_path), str(tmp_path))


def test_traficom_squares_are_paged_cut_and_keep_the_chart_attributes(monkeypatch):
    from osgeo import ogr

    def polygon(x0, y0, x1, y1):
        return {'type': 'Polygon', 'coordinates': [[[x0, y0, 0], [x1, y0, 0], [x1, y1, 0], [x0, y1, 0], [x0, y0, 0]]]}

    pages = [
        [
            {
                'geometry': polygon(24.5, 60.5, 25.5, 60.8),
                'properties': {'IDENTIFIER': 'FI 1', 'DRVAL1': '3', 'DRVAL2': '6', 'PVM': '2026-02-22T19:13:49'},
            },
            {'geometry': polygon(24.2, 60.2, 24.4, 60.4), 'properties': {'IDENTIFIER': 'FI 2', 'DRVAL1': '0'}},
        ],
        [{'geometry': None, 'properties': {'IDENTIFIER': 'FI 3'}}],
    ]
    urls = []

    def get_json(url, timeout=None):
        urls.append(url)
        return {'features': pages[len(urls) - 1]}

    monkeypatch.setattr(sources, 'TRAFICOM_PAGE', 2)
    monkeypatch.setattr(sources.shom, 'get_json', get_json)
    features = sources.traficom_square('DepthArea_A', 24, 60)
    assert ['startIndex=0' in urls[0], 'startIndex=2' in urls[1]] == [True, True]
    assert 'bbox=60%2C24%2C61%2C25' in urls[0]
    assert [f['id'] for f in features] == ['traficom-DepthArea_A.FI 1-e24n60', 'traficom-DepthArea_A.FI 2-e24n60']
    assert features[0]['properties'] == {'drval1': 3.0, 'drval2': 6.0}
    cut = ogr.CreateGeometryFromJson(json.dumps(features[0]['geometry']))
    assert cut.GetEnvelope() == pytest.approx((24.5, 25.0, 60.5, 60.8))
    assert cut.GetCoordinateDimension() == 2


def test_ftia_fairway_areas_are_dredged_areas_at_their_swept_depth(monkeypatch):
    def area(x0, y0, x1, y1):
        return {'type': 'MultiPolygon', 'coordinates': [[[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]]}

    features = [
        {
            'geometry': area(22.2, 60.24, 22.25, 60.26),
            'properties': {
                'id': 73980,
                'haraussyvyys': 2.7,
                'vertaustaso': 'MW2005',
                'vaylan_nimi': '[3550: Lillmälö-Askgrund väylä](vaylat:jnro=3550)',
                'mitoitussyvays': 2.4,
                'tyyppikoodi': 1,
                'liikennointisuunta': 'Kaksisuuntainen liikenne',
                'suunta': 321,
            },
        },
        {'geometry': area(22.26, 60.24, 22.28, 60.26), 'properties': {'id': 9, 'haraussyvyys': 4.0, 'tyyppikoodi': 3}},
        {'geometry': area(22.3, 60.3, 22.4, 60.4), 'properties': {'id': 2, 'haraussyvyys': None}},
        {'geometry': area(22.3, 60.3, 22.4, 60.4), 'properties': {'id': 3, 'haraussyvyys': 0}},
    ]
    urls = []

    def get_json(url, timeout=None):
        urls.append(url)
        return {'features': features}

    monkeypatch.setattr(sources.shom, 'get_json', get_json)
    found = sources.ftia_square(22, 60)
    assert 'typeNames=vesivaylatiedot%3Avaylaalueet_uusi' in urls[0]
    swept, basin = found['DRGARE']
    assert swept['id'] == 'ftia-fairway.73980-e22n60'
    assert swept['properties'] == {
        'drval1': 2.7,
        'objnam': 'Lillmälö-Askgrund väylä',
        'inform': 'Fairway area swept to 2.7 m below MW2005',
    }
    assert basin['properties'] == {'drval1': 4.0}
    # Only a navigation area is a route part.
    [route] = found['TWRTPT']
    assert route['id'] == 'ftia-route.73980-e22n60'
    assert route['geometry'] == swept['geometry']
    assert route['properties'] == {**swept['properties'], 'trafic': 4, 'orient': 321.0}


def test_the_ftia_fairway_areas_go_beside_traficom_depths_as_drgare_and_twrtpt(monkeypatch, tmp_path):
    monkeypatch.setattr(sources, 'traficom_square', lambda layer, west, south: [])
    area = {'type': 'Feature', 'id': 'a', 'geometry': None, 'properties': {'drval1': 2.7}}
    monkeypatch.setattr(sources, 'ftia_square', lambda west, south: {'DRGARE': [area], 'TWRTPT': [area]})
    region = {'bbox': [22.1, 60.1, 22.9, 60.9], 'sources': ['traficom-depths', 'ftia-fairways']}
    sources.fetch_chart(region, str(tmp_path))
    names = sorted(os.listdir(tmp_path / 'chart'))
    assert names == sorted(
        chart.file_name(1, objl, f'{layer}{chart.square_name(west, south)}')
        for west, south in sources.chart_squares(region)
        for objl, layer in (('DRGARE', 'ftia-fairway-areas'), ('TWRTPT', 'ftia-route-parts'))
    )


def test_a_traficom_sounding_on_a_square_edge_belongs_to_one_square(monkeypatch):
    sounding = {
        'geometry': {'type': 'Point', 'coordinates': [25.0, 60.5, 0]},
        'properties': {'IDENTIFIER': 'FI 9', 'DEPTH': 4.2, 'QUASOU': '1', 'SORDAT': '20140523'},
    }
    monkeypatch.setattr(sources.shom, 'get_json', lambda url, timeout=None: {'features': [sounding]})
    assert sources.traficom_square('Sounding_P', 24, 60) == []
    [kept] = sources.traficom_square('Sounding_P', 25, 60)
    assert kept['properties'] == {'quasou': '1', 'sordat': '20140523', 'depth': 4.2}


def test_between_two_crossings_of_one_contour_nothing_is_filled():
    nodata = np.float32(3.4e38)
    heights = np.full((1, 9), nodata, np.float32)
    heights[0, [0, 4, 8]] = [-10.0, -5.0, -5.0]
    filled = sources.fill_between_lines(heights, nodata, 8, level=False)
    assert filled[0, 1:4].tolist() == [-8.75, -7.5, -6.25]
    assert (filled[0, 5:8] == nodata).all()


def test_mapa_contours_go_on_lat_shoaler_first_and_never_across_land(monkeypatch, tmp_path):
    from osgeo import gdal, ogr

    def line(contour, coords):
        return {
            'type': 'Feature',
            'properties': {'contour': contour},
            'geometry': {'type': 'LineString', 'coordinates': coords},
        }

    pages = [
        # Two contours crossing the same cells, on separate pages: the shoaler wins.
        [line(-20, [[0.1, 0.5], [0.1, 0.6]]), line(-10, [[0.105, 0.5], [0.105, 0.6]])],
        [line(-15, [[0.1, 0.5], [0.1, 0.6]]), line(-5, [[0.11, 0.5], [0.11, 0.6]])],
        # Two contours with land between them.
        [line(-10, [[0.2, 0.5], [0.2, 0.6]]), line(-5, [[0.21, 0.5], [0.21, 0.6]])],
    ]
    asked = []

    def mapa_pages(bounds):
        asked.append(bounds)
        return iter(pages if len(asked) == 1 else [])

    monkeypatch.setattr(sources, 'mapa_pages', mapa_pages)
    land_path = str(tmp_path / 'land.gpkg')
    ds = ogr.GetDriverByName('GPKG').CreateDataSource(land_path)
    layer = ds.CreateLayer('land', geom_type=ogr.wkbPolygon)
    feature = ogr.Feature(layer.GetLayerDefn())
    feature.SetGeometry(ogr.CreateGeometryFromWkt('POLYGON((0.203 0.4,0.207 0.4,0.207 0.7,0.203 0.7,0.203 0.4))'))
    layer.CreateFeature(feature)
    ds = layer = feature = None
    # LAT lies 1.5 m below mean sea level west of 0.15 degrees; east of it
    # no surface reaches.
    uniform_separation(monkeypatch, tmp_path, 1.5, (-1.0, -1.0, 0.15, 1.0), 0.05)
    target = tmp_path / 'dem'
    target.mkdir()
    sources.fetch_mapa((0.05, 0.45, 0.3, 0.65), str(target), str(tmp_path), land_path)
    assert sorted(os.listdir(target)) == ['mapa_+00_+000.tif']
    ds = gdal.Open(str(target / 'mapa_+00_+000.tif'))
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    band = ds.GetRasterBand(1)
    heights = band.ReadAsArray()

    def at(lon, lat):
        return float(heights[int((lat - y0) / dy), int((lon - x0) / dx)])

    assert at(0.1, 0.55) == -13.5
    assert -8.5 < at(0.1075, 0.55) < -3.5
    # Without a separation the contours are left to the region's model.
    for lon in (0.2, 0.2015, 0.205, 0.2085, 0.21):
        assert at(lon, 0.55) == band.GetNoDataValue()


def test_mapa_one_page_burns_the_shoalest_contour_and_a_refresh_drops_stale_tiles(monkeypatch, tmp_path):
    import pytest
    from osgeo import gdal, ogr

    def line(contour, coords):
        return {
            'type': 'Feature',
            'properties': {'contour': contour},
            'geometry': {'type': 'LineString', 'coordinates': coords},
        }

    # The shoaler contour first, so it would burn under the deeper one.
    page = [line(-10, [[0.1, 0.5], [0.1, 0.6]]), line(-20, [[0.1, 0.5], [0.1, 0.6]])]
    asked = []

    def mapa_pages(bounds):
        asked.append(bounds)
        return iter([page] if len(asked) == 1 else [])

    monkeypatch.setattr(sources, 'mapa_pages', mapa_pages)
    land_path = str(tmp_path / 'land.gpkg')
    ds = ogr.GetDriverByName('GPKG').CreateDataSource(land_path)
    ds.CreateLayer('land', geom_type=ogr.wkbPolygon)
    ds = None
    uniform_separation(monkeypatch, tmp_path, 0.0)
    target = tmp_path / 'dem'
    target.mkdir()
    stale = target / 'mapa_+05_+005.tif'
    stale.write_bytes(b'old')

    def failing(bounds):
        raise OSError('service down')

    monkeypatch.setattr(sources, 'mapa_pages', failing)
    with pytest.raises(OSError):
        sources.fetch_mapa((0.05, 0.45, 0.3, 0.65), str(target), str(tmp_path), land_path)
    assert stale.exists()

    monkeypatch.setattr(sources, 'mapa_pages', mapa_pages)
    sources.fetch_mapa((0.05, 0.45, 0.3, 0.65), str(target), str(tmp_path), land_path)
    assert sorted(os.listdir(target)) == ['mapa_+00_+000.tif']
    ds = gdal.Open(str(target / 'mapa_+00_+000.tif'))
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    heights = ds.GetRasterBand(1).ReadAsArray()
    assert float(heights[int((0.55 - y0) / dy), int((0.1 - x0) / dx)]) == -10.0


def test_mapa_pages_continue_after_a_short_page(monkeypatch):
    contours = [{'properties': {'contour': -5 * i}} for i in range(5)]
    starts = []

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

    def get(url, timeout):
        start = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)['startIndex'][0])
        starts.append(start)
        page = contours[start : start + 2]
        return Answer(json.dumps({'features': page, 'numberMatched': len(contours)}).encode())

    monkeypatch.setattr(sources.shom, 'get', get)
    monkeypatch.setattr(sources, 'MAPA_PAGE', 3)
    assert [f for page in sources.mapa_pages((0, 0, 1, 1)) for f in page] == contours
    assert starts == [0, 2, 4]


def test_mapa_pages_stop_short_with_an_error(monkeypatch):
    class Answer(io.BytesIO):
        def __enter__(self):
            return self

    monkeypatch.setattr(
        sources.shom, 'get', lambda url, timeout: Answer(json.dumps({'features': [], 'numberMatched': 4}).encode())
    )
    with pytest.raises(RuntimeError, match='0 of 4'):
        list(sources.mapa_pages((0, 0, 1, 1)))


def test_traficom_routeing_measures_keep_their_direction_and_route_attributes(monkeypatch):
    lane = {
        'geometry': {'type': 'Polygon', 'coordinates': [[[24.2, 59.8], [24.4, 59.8], [24.4, 59.9], [24.2, 59.8]]]},
        'properties': {'IDENTIFIER': 'FI 1', 'CATTSS': '1', 'ORIENT': '252', 'PVM': '2026-02-22T19:24:04'},
    }
    monkeypatch.setattr(sources.shom, 'get_json', lambda url, timeout=None: {'features': [lane]})
    [found] = sources.traficom_square(
        'TrafficSeparationSchemeLanePart_A', 24, 59, attributes=sources.TRAFICOM_ROUTEING_ATTRIBUTES
    )
    assert found['properties'] == {'cattss': 1, 'orient': 252.0}


def test_routeing_measures_are_fetched_only_for_a_region_that_lists_them(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(
        sources, 'traficom_square', lambda layer, west, south, attributes=None: asked.append(layer) or []
    )
    region = {'bbox': [24.1, 59.6, 24.9, 59.9], 'sources': ['traficom-depths']}
    sources.fetch_chart(region, str(tmp_path))
    assert not any(layer in asked for layer, _ in sources.TRAFICOM_ROUTEING_LAYERS)
    sources.fetch_chart({**region, 'sources': ['traficom-routeing']}, str(tmp_path))
    assert {layer for layer, _ in sources.TRAFICOM_ROUTEING_LAYERS} <= set(asked)


def test_a_region_takes_all_osm_seamarks_or_only_the_structures_it_names():
    assert sources.seamark_filter_of({'sources': ['osm', 'openseamap']}) == osm.SEAMARK_FILTER
    assert sources.seamark_filter_of({'sources': ['shom-wfs', 'osm', 'openseamap-structures']}) == osm.STRUCTURE_FILTER
    assert sources.seamark_filter_of({'sources': ['shom-wfs', 'osm']}) is None


@pytest.mark.parametrize(
    ('written', 'kept'),
    [
        (b'\n', b''),
        (b'\r\n\n', b''),
        (b'{"type":"Feature","id":"n1","properties":{},"geometry":null}\n', None),
    ],
)
def test_an_osm_export_with_nothing_in_it_is_left_empty(monkeypatch, tmp_path, written, kept):
    def run(args, check):
        if args[1] == 'export':
            with open(args[args.index('-o') + 1], 'wb') as fh:
                fh.write(written)

    monkeypatch.setattr(sources.subprocess, 'run', run)
    target = tmp_path / 'seamarks.geojsonseq'
    sources.export_filtered('extract.osm.pbf', ['n/seamark:type=bridge'], str(target), str(tmp_path))
    assert target.read_bytes() == (written if kept is None else kept)
    if kept is not None:
        assert not units.has_aids(str(target))


def test_a_shom_grid_on_mean_sea_level_moves_to_chart_datum_and_drops_cells_without_a_separation(tmp_path):
    from osgeo import gdal

    from odc import lat_model

    heights = np.array([[-10.0, 5.0, -99999.0], [-20.0, -1.0, -3.0]], dtype='float32')
    path = str(tmp_path / 'shom.asc')
    mem = gdal.GetDriverByName('MEM').Create('', 3, 2, 1, gdal.GDT_Float32)
    mem.SetGeoTransform((9.0, 0.1, 0.0, 42.2, 0.0, -0.1))
    mem.GetRasterBand(1).SetNoDataValue(-99999.0)
    mem.GetRasterBand(1).WriteArray(heights)
    gdal.GetDriverByName('AAIGrid').CreateCopy(path, mem)
    # The separation reaches the two western columns only.
    separation = separation_tif(tmp_path / 'separation.tif', 0.4, (8.0, 41.0, 9.2, 43.0), 0.01)
    sources.asc_on_lat(path, separation)
    out = gdal.Open(path)
    assert out.GetGeoTransform() == mem.GetGeoTransform()
    np.testing.assert_allclose(out.ReadAsArray(), [[-9.6, 5.4, -99999.0], [-19.6, -0.6, -99999.0]], atol=1e-4)
    assert lat_model.NODATA != out.GetRasterBand(1).GetNoDataValue()


def test_the_separation_takes_each_national_surface_only_where_it_reaches(monkeypatch, tmp_path):
    from odc import msl_lat

    asked = []
    monkeypatch.setattr(sources, 'msl_lat_surface', lambda tmp: 'surface.tif')
    monkeypatch.setattr(sources, 'srvh_separation', lambda tmp: 'spain.tif')
    monkeypatch.setattr(msl_lat, 'france', lambda tmp: 'france.tif')
    monkeypatch.setattr(
        msl_lat, 'separation', lambda surface, bounds, path, nationals=(): asked.append((surface, nationals))
    )
    sources.msl_separation((-6.3, 43.0, -5.6, 44.1), str(tmp_path / 'a'))
    sources.msl_separation((21.1, 34.3, 31.6, 42.0), str(tmp_path / 'b'))
    sources.msl_separation((8.4, 41.3, 9.6, 43.1), str(tmp_path / 'c'))
    sources.msl_separation((-19.0, 27.0, -12.6, 29.6), str(tmp_path / 'd'))
    assert asked == [
        ('surface.tif', ['spain.tif', 'france.tif']),
        ('surface.tif', []),
        ('surface.tif', ['france.tif']),
        ('surface.tif', []),
    ]
