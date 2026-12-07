import numpy as np
import pytest

pytest.importorskip('osgeo')
from osgeo import gdal  # noqa: E402

from odc import s102  # noqa: E402
from odc.build_unit import NODATA, S102_STEP, mem_raster, write_s102_grid  # noqa: E402
from odc.grid import Unit  # noqa: E402
from odc.index import owned_assets  # noqa: E402

gdal.UseExceptions()

A = Unit(492, 288)
FINE = S102_STEP / 2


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
    out = str(tmp_path / s102.grid_name(A.id, 'v1'))
    write_s102_grid(depth_grid(tmp_path, z), land, A, out)

    ds = gdal.Open(out)
    west, step_x, _, north, _, step_y = ds.GetGeoTransform()
    assert (step_x, step_y) == (S102_STEP, -S102_STEP)
    # On the global grid, so every unit's nodes are the same nodes.
    assert west / S102_STEP == pytest.approx(round(west / S102_STEP), abs=1e-6)
    assert north / S102_STEP == pytest.approx(round(north / S102_STEP), abs=1e-6)
    minx, miny, maxx, maxy = A.bounds
    assert west <= minx < west + S102_STEP
    assert north - S102_STEP < maxy <= north
    assert west + ds.RasterXSize * S102_STEP >= maxx
    assert north - ds.RasterYSize * S102_STEP <= miny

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


def test_the_index_owns_a_units_s102_surface():
    unit = {
        'region': 'r',
        'url': 'https://x/releases/download/units-r-0/z9-1-2.0a.mbtiles',
        's102': {'url': 'https://x/releases/download/units-r-0/z9-1-2.0a.s102.h5'},
    }
    assert owned_assets({'units': [unit]}) == {'z9-1-2.0a.mbtiles': 'r', 'z9-1-2.0a.s102.h5': 'r'}


@pytest.mark.skipif(gdal.GetDriverByName('S102') is None, reason="GDAL's S-102 writer needs HDF5")
def test_a_grid_becomes_an_s102_surface_on_the_regions_datum(tmp_path):
    rows, cols = fine_shape()
    z = np.full((rows, cols), -12.5, dtype=np.float32)
    grid = str(tmp_path / s102.grid_name(A.id, 'v1'))
    write_s102_grid(depth_grid(tmp_path, z), np.zeros((rows, cols), dtype=bool), A, grid)

    s102.write_surfaces(str(tmp_path), 23)

    surface = gdal.Open(str(tmp_path / s102.asset_name(A.id, 'v1')))
    assert surface.GetDriver().ShortName == 'S102'
    assert surface.GetMetadataItem('VERTICAL_DATUM_ABBREV') == 'LAT'
    assert surface.GetRasterBand(1).ReadAsArray()[0, 0] == pytest.approx(12.5)
    assert not (tmp_path / s102.grid_name(A.id, 'v1')).exists()
