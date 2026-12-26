import shutil

import numpy as np
import pytest

pytest.importorskip('osgeo')
from osgeo import gdal, osr  # noqa: E402

from odc import dep_depth  # noqa: E402
from odc.aca_depth import CELLS_PER_DEGREE, square_name  # noqa: E402
from odc.build_unit import (  # noqa: E402
    DEP_SDB_SRC,
    GRID_STEP,
    NODATA,
    SATELLITE_BANDS,
    SATELLITE_ORDER,
    SDB_SRC,
    bbox_polygon,
    build_depths,
    chart_grid,
    mem_raster,
    satellite_bands,
)
from odc.grid import GridBox  # noqa: E402

# EPSG:3832 x, y of about 144.7 W, 16.85 S (Tahanea)
TILE_X, TILE_Y = 7340000.0, -1890000.0


def tile(tmp_path, heights, name='tile.tif', x=TILE_X, y=TILE_Y):
    """A Digital Earth Pacific tile: EPSG:3832, 10 m, heights up positive, NaN for no data."""
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(3832)
    path = str(tmp_path / name)
    ds = gdal.GetDriverByName('GTiff').Create(path, heights.shape[1], heights.shape[0], 1, gdal.GDT_Float32)
    ds.SetGeoTransform((x, 10.0, 0, y, 0, -10.0))
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).SetNoDataValue(float('nan'))
    ds.GetRasterBand(1).WriteArray(heights)
    ds = None
    return path


def box_of(path):
    ds = gdal.Open(path)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    srs = osr.SpatialReference()
    srs.ImportFromWkt(ds.GetProjection())
    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    to = osr.CoordinateTransformation(srs, wgs84)
    corners = [
        to.TransformPoint(x, y)[:2] for x in (x0, x0 + dx * ds.RasterXSize) for y in (y0, y0 + dy * ds.RasterYSize)
    ]
    lons, lats = zip(*corners, strict=True)
    return [min(lons), min(lats), max(lons), max(lats)]


def tiles(*paths):
    return {i: (box_of(p), p) for i, p in enumerate(paths)}


def copy(href, path):
    shutil.copyfile(href, path)


def test_heights_become_whole_metres_rounded_shallower():
    h = np.array([[-4.9, -0.3, 0.4, np.nan, -300.0]], np.float32)
    assert dep_depth.to_metres(h).tolist() == [[4, 1, 1, 0, 255]]


def test_a_tile_becomes_squares_of_its_shoalest_depth_per_cell(tmp_path):
    h = np.full((200, 200), np.nan, np.float32)
    h[50:60, 50:60] = -7.6
    h[55, 55] = -2.2
    path = tile(tmp_path, h)
    out = tmp_path / 'dep-depth'
    names = dep_depth.cut(tiles(path), str(out), copy)
    assert len(names) == 1
    ds = gdal.Open(str(out / names[0]))
    assert (ds.RasterXSize, ds.RasterYSize) == (CELLS_PER_DEGREE, CELLS_PER_DEGREE)
    assert ds.GetGeoTransform()[1] == GRID_STEP
    assert set(np.unique(ds.GetRasterBand(1).ReadAsArray())) == {0, 2, 7}
    assert 'NOT FOR NAVIGATION' in ds.GetMetadataItem('TIFFTAG_IMAGEDESCRIPTION')


def test_overlapping_tiles_keep_the_shoaler_depth_and_old_squares_go(tmp_path):
    deep = np.full((100, 100), -9.0, np.float32)
    shallow = np.full((100, 100), -3.0, np.float32)
    a = tile(tmp_path, deep, 'a.tif')
    b = tile(tmp_path, shallow, 'b.tif', x=TILE_X + 500)
    out = tmp_path / 'dep-depth'
    out.mkdir()
    (out / square_name(-30, -150)).write_text('stale')
    (out / '.run-killed').mkdir()
    (out / '.run-killed' / 'tile.tif').write_text('left behind')
    names = dep_depth.cut(tiles(a, b), str(out), copy)
    assert sorted(p.name for p in out.iterdir()) == names
    ds = gdal.Open(str(out / names[0]))
    m = ds.GetRasterBand(1).ReadAsArray()
    assert set(np.unique(m)) == {0, 3, 9}


def test_the_search_takes_each_tiles_latest_period_across_pages(monkeypatch):
    def item(period, href):
        return {
            'bbox': [-145, -17, -144, -16],
            'properties': {'proj:bbox': [1, 2, 3, 4], 'end_datetime': period, 'datetime': period},
            'assets': {'depth': {'href': href}},
        }

    pages = {
        'first': {'features': [item('2023-12-31', 'old')], 'links': [{'rel': 'next', 'href': 'second'}]},
        'second': {'features': [item('2024-12-31', 'new')], 'links': []},
    }
    monkeypatch.setattr(dep_depth.shom, 'get_json', lambda url: pages['first' if 'search' in url else url])
    assert dep_depth.search([-145, -17, -144, -16]) == {(1, 2, 3, 4): ([-145, -17, -144, -16], 'new')}


BBOX = (-144.8, -16.9, -144.79, -16.89)


def square(tmp_path, source, metres):
    ncols, nrows, gt = chart_grid(BBOX)
    (tmp_path / source).mkdir(exist_ok=True)
    path = str(tmp_path / source / 'square.tif')
    ds = gdal.GetDriverByName('GTiff').Create(path, ncols, nrows, 1, gdal.GDT_Byte)
    ds.SetGeoTransform(gt)
    ds.GetRasterBand(1).SetNoDataValue(0)
    ds.GetRasterBand(1).WriteArray(np.full((nrows, ncols), metres, np.uint8))
    ds = None
    return path


@pytest.mark.parametrize(
    'metres, band',
    [(5, 1), (7, 1), (8, 1), (9, 2), (12, 2), (13, 3)],
)
def test_pacific_depths_start_a_band_only_where_the_ground_cannot_be_shallower(tmp_path, metres, band):
    bands, origin = satellite_bands([square(tmp_path, 'dep-depth', metres)], BBOX)
    assert set(np.unique(bands)) == {band}
    assert set(np.unique(origin)) == {SATELLITE_ORDER.index('dep-depth')}


def test_the_atlas_keeps_its_own_limits(tmp_path):
    bands, origin = satellite_bands([square(tmp_path, 'aca-depth', 7)], BBOX)
    assert set(np.unique(bands)) == {2}
    assert set(np.unique(origin)) == {SATELLITE_ORDER.index('aca-depth')}


def test_where_sources_overlap_the_shallower_band_wins(tmp_path):
    paths = [square(tmp_path, 'aca-depth', 7), square(tmp_path, 'dep-depth', 7)]
    bands, origin = satellite_bands(paths, BBOX)
    assert set(np.unique(bands)) == {1}
    assert set(np.unique(origin)) == {SATELLITE_ORDER.index('dep-depth')}


def test_a_square_outside_a_source_directory_is_refused(tmp_path):
    with pytest.raises(ValueError):
        satellite_bands([square(tmp_path, 'elsewhere', 7)], BBOX)


def test_each_depth_area_names_its_source(tmp_path):
    box = GridBox.around(*BBOX)
    ncols, nrows, gt = chart_grid(box.bbox)
    grid = str(tmp_path / 'depth.tif')
    gdal.Translate(grid, mem_raster(np.full((nrows, ncols), NODATA, np.float32), gt))
    bands = np.full((nrows, ncols), 1, np.uint8)
    origin = np.full_like(bands, SATELLITE_ORDER.index('aca-depth'))
    origin[:, ncols // 2 :] = SATELLITE_ORDER.index('dep-depth')
    water = bbox_polygon(*box.bbox)
    depare, _, _, _ = build_depths(grid, box, water, np.zeros_like(bands, bool), (bands, origin))
    assert {a['INFORM'] for _, a in depare} == {SDB_SRC, DEP_SDB_SRC}
    assert {(a['DRVAL1'], a['DRVAL2']) for _, a in depare} == {SATELLITE_BANDS[0]}


def test_a_region_without_the_source_has_no_pacific_squares(tmp_path):
    from odc import sources

    (tmp_path / 'dep-depth').mkdir()
    (tmp_path / 'dep-depth' / square_name(-17, -145)).write_text('old')
    sources.fetch_dep_depth({'sources': ['allen-coral-atlas']}, str(tmp_path))
    assert not (tmp_path / 'dep-depth').exists()
