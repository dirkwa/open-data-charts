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
    z[0, 1] = -3.0  # one shoal cell under the first node
    # Nodes are a hair over two cells apart (the unit is no whole number of nodes wide).
    z[2:5, 2:5] = NODATA  # no depth under node (1, 1)
    land = np.zeros((rows, cols), dtype=bool)
    land[4:7, 0:3] = True  # node (2, 0) is land
    z[4:7, 0:3] = 5.0
    out = str(tmp_path / s102.grid_name(A.id, 'v1'))
    write_s102_grid(depth_grid(tmp_path, z), land, A, out)

    ds = gdal.Open(out)
    minx, miny, maxx, maxy = A.bounds
    assert ds.GetGeoTransform() == pytest.approx((minx, S102_STEP, 0.0, maxy, 0.0, -S102_STEP), abs=1e-6)
    assert (ds.RasterXSize, ds.RasterYSize) == (round((maxx - minx) / S102_STEP), round((maxy - miny) / S102_STEP))
    band = ds.GetRasterBand(1)
    assert band.GetDescription() == 'depth'
    depth = band.ReadAsArray()
    assert band.GetNoDataValue() == NODATA
    assert depth[0, 0] == 3.0  # down positive, the shoal wins
    assert depth[0, 1] == 20.0
    assert depth[1, 1] == NODATA
    assert depth[2, 0] == NODATA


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
