import os
import zipfile

import numpy as np
import pytest

pytest.importorskip('osgeo')
from osgeo import gdal  # noqa: E402

from odc import s102  # noqa: E402
from odc.build_unit import (  # noqa: E402
    NODATA,
    QUALITY_ORDER,
    S102_DETAIL_ZOOM,
    S102_STEP,
    chart_grid,
    mem_raster,
    s102_detail_tiles,
    write_s102_grids,
)
from odc.grid import GRID_STEP, Unit, tile_lat, tile_lon  # noqa: E402
from odc.index import owned_assets, surface_entries  # noqa: E402

gdal.UseExceptions()

A = Unit(492, 288)
FINE = S102_STEP / 2


def sources(shape, category='multibeam'):
    return np.full(shape, QUALITY_ORDER.index(category), dtype=np.uint8)


def depth_grid(tmp_path, z):
    minx, _, _, maxy = A.bounds
    path = str(tmp_path / 'depth_grid.tif')
    gdal.GetDriverByName('GTiff').CreateCopy(path, mem_raster(z, (minx, FINE, 0.0, maxy, 0.0, -FINE)))
    return path


def fine_shape():
    minx, miny, maxx, maxy = A.bounds
    return int(round((maxy - miny) / FINE)), int(round((maxx - minx) / FINE))


def test_each_node_holds_the_shoalest_water_under_it_and_land_none(tmp_path):
    rows, cols = fine_shape()
    z = np.full((rows, cols), -20.0, dtype=np.float32)  # heights: 20 m deep
    z[10, 11] = -3.0  # one shoal cell
    z[40:50, 40:50] = NODATA  # no depth here
    land = np.zeros((rows, cols), dtype=bool)
    land[20:30, 0:10] = True
    z[20:30, 0:10] = 5.0
    source = sources((rows, cols))
    source[10, 10] = QUALITY_ORDER.index('model')  # beside the shoal, under the same node
    out = str(tmp_path / s102.grids_dir(A.id, 'v1'))
    write_s102_grids(depth_grid(tmp_path, z), land, None, source, A, out)

    assert os.listdir(out) == [s102.grid_file(9, A.x, A.y)]  # no surveys, no detail
    ds = gdal.Open(os.path.join(out, s102.grid_file(9, A.x, A.y)))
    west, step_x, _, north, _, step_y = ds.GetGeoTransform()
    assert (step_x, step_y) == (S102_STEP, -S102_STEP)
    # On the global grid, so every unit's nodes are the same nodes.
    assert west / S102_STEP == pytest.approx(round(west / S102_STEP), abs=1e-6)
    assert north / S102_STEP == pytest.approx(round(north / S102_STEP), abs=1e-6)
    minx, miny, maxx, maxy = A.bounds
    # One node past the unit's edges, which the neighbour holds too.
    assert west + S102_STEP <= minx < west + 2 * S102_STEP
    assert north - 2 * S102_STEP < maxy <= north - S102_STEP
    assert west + (ds.RasterXSize - 1) * S102_STEP >= maxx
    assert north - (ds.RasterYSize - 1) * S102_STEP <= miny

    def node(row, col):
        x = minx + (col + 0.5) * FINE
        y = maxy - (row + 0.5) * FINE
        return int((north - y) // S102_STEP), int((x - west) // S102_STEP)

    band = ds.GetRasterBand(1)
    assert band.GetDescription() == 'depth'
    assert band.GetNoDataValue() == NODATA
    depth = band.ReadAsArray()
    assert depth[node(10, 11)] == 3.0  # down positive, the shoal wins
    assert depth[node(15, 15)] == 20.0
    assert depth[node(25, 5)] == NODATA  # land
    assert depth[node(45, 45)] == NODATA  # no depth
    band = ds.GetRasterBand(2)
    assert band.GetDescription() == 'source'
    assert band.GetMetadataItem('QUALITY_ORDER').split(',') == list(QUALITY_ORDER)
    source = band.ReadAsArray()
    assert source[node(10, 11)] == QUALITY_ORDER.index('model')  # the least reliable source under the node
    assert source[node(15, 15)] == QUALITY_ORDER.index('multibeam')
    assert source[node(25, 5)] == NODATA
    assert source[node(45, 45)] == NODATA


def chart_depths(tmp_path, z):
    """A depth grid (heights) on the chart grid over the unit's build box, as build_unit writes it."""
    _, _, gt = chart_grid(A.build_box.bbox)
    path = str(tmp_path / 'chart_depth_grid.tif')
    gdal.GetDriverByName('GTiff').CreateCopy(path, mem_raster(z, gt))
    return path, gt


def chart_shape():
    ncols, nrows, _ = chart_grid(A.build_box.bbox)
    return nrows, ncols


def tile_cells(gt, x, y):
    """Row and column slices of the chart grid cells inside a z12 tile."""
    west, north = tile_lon(x, S102_DETAIL_ZOOM), tile_lat(y, S102_DETAIL_ZOOM)
    east, south = tile_lon(x + 1, S102_DETAIL_ZOOM), tile_lat(y + 1, S102_DETAIL_ZOOM)
    col0 = int(np.ceil((west - gt[0]) / GRID_STEP))
    col1 = int((east - gt[0]) // GRID_STEP)
    row0 = int(np.ceil((gt[3] - north) / GRID_STEP))
    row1 = int((gt[3] - south) // GRID_STEP)
    return slice(row0, row1), slice(col0, col1)


def test_a_detail_surface_covers_each_z12_tile_surveys_reach_on_the_chart_grid(tmp_path):
    rows, cols = chart_shape()
    z = np.full((rows, cols), -20.0, dtype=np.float32)
    path, gt = chart_depths(tmp_path, z)
    surveyed_tile = s102_detail_tiles(A)[9]
    land_tile = s102_detail_tiles(A)[10]
    survey = np.zeros((rows, cols), dtype=bool)
    tr, tc = tile_cells(gt, *surveyed_tile)
    survey[tr.start + 5, tc.start + 7] = True
    z[tr.start + 5, tc.start + 7] = -2.5  # a surveyed shoal
    z[tr.start + 5, tc.start + 8] = -2.06  # beside it, one cell further east
    lr, lc = tile_cells(gt, *land_tile)
    land = np.zeros((rows, cols), dtype=bool)
    land[lr, lc] = True
    survey[lr, lc] = True  # surveys that reach only land give no detail
    gdal.GetDriverByName('GTiff').CreateCopy(path, mem_raster(z, gt))
    out = str(tmp_path / s102.grids_dir(A.id, 'v1'))

    write_s102_grids(path, land, survey, sources((rows, cols)), A, out)

    assert sorted(os.listdir(out)) == sorted(
        [s102.grid_file(9, A.x, A.y), s102.grid_file(S102_DETAIL_ZOOM, *surveyed_tile)]
    )
    ds = gdal.Open(os.path.join(out, s102.grid_file(S102_DETAIL_ZOOM, *surveyed_tile)))
    west, step_x, _, north, _, step_y = ds.GetGeoTransform()
    assert (step_x, step_y) == (GRID_STEP, -GRID_STEP)
    # The chart grid's own cells: no node mixes two of them.
    assert (west - gt[0]) / GRID_STEP == pytest.approx(round((west - gt[0]) / GRID_STEP), abs=1e-6)
    assert (gt[3] - north) / GRID_STEP == pytest.approx(round((gt[3] - north) / GRID_STEP), abs=1e-6)
    x, y = surveyed_tile
    assert west + GRID_STEP <= tile_lon(x, S102_DETAIL_ZOOM) < west + 2 * GRID_STEP
    assert north - 2 * GRID_STEP < tile_lat(y, S102_DETAIL_ZOOM) <= north - GRID_STEP
    assert west + (ds.RasterXSize - 1) * GRID_STEP >= tile_lon(x + 1, S102_DETAIL_ZOOM)
    depth = ds.GetRasterBand(1).ReadAsArray()
    row = tr.start + 5 - round((gt[3] - north) / GRID_STEP)
    col = tc.start + 7 - round((west - gt[0]) / GRID_STEP)
    assert depth[row, col] == 2.5
    assert depth[row, col + 1] == pytest.approx(2.0)  # rounded down to the decimetre, never deeper
    assert depth[row + 1, col] == 20.0


def test_detail_surfaces_of_two_units_share_the_nodes_on_their_common_edge(tmp_path):
    east_unit = Unit(A.x + 1, A.y)
    edge = tile_lon(east_unit.x << (S102_DETAIL_ZOOM - 9), S102_DETAIL_ZOOM)
    assert edge / GRID_STEP == pytest.approx(round(edge / GRID_STEP), abs=1e-6)  # on the chart grid
    row = 3
    west_tile = s102_detail_tiles(A)[row * 8 + 7]
    east_tile = s102_detail_tiles(east_unit)[row * 8]
    surfaces = []
    for unit, tile in ((A, west_tile), (east_unit, east_tile)):
        ncols, nrows, gt = chart_grid(unit.build_box.bbox)
        # Every global chart cell has its own depth, the same in both units' build boxes.
        cols = np.round((gt[0] - -180.0) / GRID_STEP).astype(np.int64) + np.arange(ncols)
        rows = np.round((90.0 - gt[3]) / GRID_STEP).astype(np.int64) + np.arange(nrows)
        z = -(1.0 + ((cols[None, :] * 7 + rows[:, None] * 3) % 200) / 10.0).astype(np.float32)
        survey = np.zeros((nrows, ncols), dtype=bool)
        survey[tile_cells(gt, *tile)] = True
        path = str(tmp_path / f'{unit.id}.tif')
        gdal.GetDriverByName('GTiff').CreateCopy(path, mem_raster(z, gt))
        out = str(tmp_path / s102.grids_dir(unit.id, 'v1'))
        write_s102_grids(path, np.zeros((nrows, ncols), dtype=bool), survey, sources((nrows, ncols)), unit, out)
        ds = gdal.Open(os.path.join(out, s102.grid_file(S102_DETAIL_ZOOM, *tile)))
        surfaces.append((ds.GetGeoTransform(), ds.GetRasterBand(1).ReadAsArray()))

    (wgt, wdepth), (egt, edepth) = surfaces
    w_lons = wgt[0] + (np.arange(wdepth.shape[1]) + 0.5) * GRID_STEP
    e_lons = egt[0] + (np.arange(edepth.shape[1]) + 0.5) * GRID_STEP
    common = [lon for lon in w_lons if np.isclose(e_lons, lon, rtol=0, atol=1e-9).any()]
    assert len(common) == 2  # a node on each side of the edge
    assert wgt[3] == pytest.approx(egt[3])
    for lon in common:
        wc = int(np.argmin(abs(w_lons - lon)))
        ec = int(np.argmin(abs(e_lons - lon)))
        np.testing.assert_array_equal(wdepth[:, wc], edepth[:, ec])
        assert (wdepth[:, wc] != NODATA).all()


def test_the_index_owns_a_units_s102_surfaces():
    unit = {
        'region': 'r',
        'url': 'https://x/releases/download/units-r-0/z9-1-2.0a.mbtiles',
        's102Tiles': {'url': 'https://x/releases/download/units-r-0/z9-1-2.0a.s102.zip'},
    }
    assert owned_assets({'units': [unit]}) == {'z9-1-2.0a.mbtiles': 'r', 'z9-1-2.0a.s102.zip': 'r'}


@pytest.mark.skipif(gdal.GetDriverByName('S102') is None, reason="GDAL's S-102 writer needs HDF5")
def test_the_grids_become_one_zip_of_s102_surfaces_on_the_regions_datum(tmp_path):
    rows, cols = chart_shape()
    z = np.full((rows, cols), -12.5, dtype=np.float32)
    path, gt = chart_depths(tmp_path, z)
    survey = np.zeros((rows, cols), dtype=bool)
    tile = s102_detail_tiles(A)[0]
    tr, tc = tile_cells(gt, *tile)
    survey[tr.start, tc.start] = True
    grids = str(tmp_path / s102.grids_dir(A.id, 'v1'))
    source = sources((rows, cols), 'model')
    source[tr.start, tc.start] = QUALITY_ORDER.index('survey-recent')
    write_s102_grids(path, np.zeros((rows, cols), dtype=bool), survey, source, A, grids)

    s102.write_surfaces(str(tmp_path), 23)

    zipped = tmp_path / s102.asset_name(A.id, 'v1')
    assert not os.path.exists(grids)
    overview, detail = s102.dataset_name(9, A.x, A.y), s102.dataset_name(S102_DETAIL_ZOOM, *tile)
    with zipfile.ZipFile(zipped) as archive:
        assert sorted(archive.namelist()) == sorted([overview, detail])
        archive.extractall(tmp_path / 'set')
    for name in (overview, detail):
        surface = gdal.Open(str(tmp_path / 'set' / name))
        assert surface.GetDriver().ShortName == 'S102'
        assert surface.GetMetadataItem('VERTICAL_DATUM_ABBREV') == 'LAT'
        assert surface.GetRasterBand(1).ReadAsArray()[0, 0] == pytest.approx(12.5)
        assert surface.GetRasterBand(2).GetDescription() == 'uncertainty'
        assert surface.GetRasterBand(2).ReadAsArray()[0, 0] == pytest.approx(
            5.3
        )  # model: 4 m + 10 % of 12.5 m, rounded up
    quality = gdal.Open(f'S102:"{tmp_path / "set" / detail}":QualityOfBathymetryCoverage')
    rat = quality.GetRasterBand(1).GetDefaultRAT()
    columns = {rat.GetNameOfCol(c): c for c in range(rat.GetColumnCount())}
    rows = {
        rat.GetValueAsString(r, columns['sourceSurveyID']): (
            rat.GetValueAsInt(r, columns['dataAssessment']),
            rat.GetValueAsString(r, columns['bathyCoverage']),
        )
        for r in range(rat.GetRowCount())
    }
    assert rows == {'survey-recent': (1, 'true'), 'model': (3, 'false')}
    entries = {entry['dataset']: entry for entry in surface_entries(str(zipped))}
    assert entries[overview]['maximumDisplayScale'] == entries[detail]['minimumDisplayScale'] == 90_000
    assert entries[detail]['bbox'] == [
        round(v, 6)
        for v in (
            tile_lon(tile[0], S102_DETAIL_ZOOM),
            tile_lat(tile[1] + 1, S102_DETAIL_ZOOM),
            tile_lon(tile[0] + 1, S102_DETAIL_ZOOM),
            tile_lat(tile[1], S102_DETAIL_ZOOM),
        )
    ]


def test_reef_caps_keep_the_depths_no_deeper_than_the_reef_is_charted(tmp_path):
    rows, cols = fine_shape()
    z = np.full((rows, cols), -15.0, dtype=np.float32)
    caps = np.full((rows, cols), np.nan, dtype=np.float32)
    caps[0:10, 0:10] = 0.0  # drying reef
    caps[20:30, 20:30] = 2.0  # reef always under water
    z[24:26, 24:26] = -1.0  # shallower than its cap: kept
    out = str(tmp_path / 'grids')
    write_s102_grids(
        depth_grid(tmp_path, z), np.zeros((rows, cols), dtype=bool), None, sources((rows, cols)), A, out, caps
    )

    ds = gdal.Open(os.path.join(out, s102.grid_file(9, A.x, A.y)))
    west, _, _, north, _, _ = ds.GetGeoTransform()
    minx, _, _, maxy = A.bounds
    depth = ds.GetRasterBand(1).ReadAsArray()

    def node(row, col):
        x = minx + (col + 0.5) * FINE
        y = maxy - (row + 0.5) * FINE
        return int((north - y) // S102_STEP), int((x - west) // S102_STEP)

    assert depth[node(5, 5)] == 0.0
    assert depth[node(21, 21)] == 2.0
    assert depth[node(25, 25)] == 1.0
    assert depth[node(50, 50)] == 15.0
