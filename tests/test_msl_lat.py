import numpy as np
import pytest

from odc import lat_model, msl_lat


def write_grid(path, values, origin, step):
    from osgeo import gdal

    ds = gdal.GetDriverByName('GTiff').Create(str(path), values.shape[1], values.shape[0], 1, gdal.GDT_Float32)
    ds.SetGeoTransform((origin[0], step, 0.0, origin[1], 0.0, -step))
    ds.SetProjection(lat_model.wgs84())
    ds.GetRasterBand(1).SetNoDataValue(lat_model.NODATA)
    ds.GetRasterBand(1).WriteArray(values.astype('float32'))
    ds = None
    return str(path)


def test_the_margin_only_ever_enlarges_a_separation_and_more_so_away_from_gauges():
    values = np.array([0.0, 1.0, 2.0, 1.0])
    near = np.array([True, True, True, False])
    out = msl_lat.with_margin(values, near)
    assert (out >= values).all()
    assert out[3] > out[1]


def test_a_gauge_left_out_is_predicted_from_its_neighbours_only():
    # The surface is built outside the builder image, which has no SciPy.
    cKDTree = pytest.importorskip('scipy.spatial').cKDTree
    lat = np.array([45.0, 45.1, 45.2, 60.0])
    lon = np.array([-5.0, -5.0, -5.0, 20.0])
    ratios = np.array([2.0, 2.0, 0.5, 3.0])
    points = msl_lat.unit_vectors(lat, lon)
    tree = cKDTree(points)
    own = np.exp(msl_lat.idw_log_ratio(tree, ratios, points))
    left_out = np.exp(msl_lat.idw_log_ratio(tree, ratios, points, skip_self=True))
    assert own[3] == pytest.approx(3.0)
    # The lone gauge has no neighbour within reach once it leaves itself out.
    assert np.isnan(left_out[3])
    # The first gauge sees its two neighbours, the nearer at 2 weighing four times the farther at 0.5.
    assert left_out[0] == pytest.approx(np.exp((4 * np.log(2.0) + np.log(0.5)) / 5), rel=0.01)


def test_coast_cells_take_the_nearest_sea_value_across_the_antimeridian_up_to_the_reach():
    grid = np.full((1, 12), np.nan)
    grid[0, 0] = 1.0
    out = msl_lat.coast_filled(grid, cells=2)
    assert out[0, 1] == out[0, 2] == out[0, 11] == out[0, 10] == 1.0
    assert np.isnan(out[0, 3]) and np.isnan(out[0, 9])


def test_the_surface_is_written_from_minus_180_degrees_north_up_rounded_up_to_the_centimetre(tmp_path):
    from osgeo import gdal

    lon = np.arange(0.0, 360.0, 90.0)
    lat = np.array([-45.0, 45.0])
    grid = np.array([[0.101, np.nan, 0.3, 0.4], [1.0, 1.001, 1.2, 1.3]])
    path = str(tmp_path / 'surface.tif')
    msl_lat.write_surface(lon, lat, grid, path)
    ds = gdal.Open(path)
    assert ds.GetGeoTransform() == (-225.0, 90.0, 0.0, 90.0, 0.0, -90.0)
    np.testing.assert_allclose(ds.ReadAsArray(), [[1.2, 1.3, 1.0, 1.01], [0.3, 0.4, 0.11, lat_model.NODATA]], atol=1e-6)


def test_a_region_s_separation_is_the_national_surface_where_it_reaches_and_the_released_one_elsewhere(tmp_path):
    from osgeo import gdal

    surface = write_grid(tmp_path / 'surface.tif', np.full((180, 360), 2.0), (-180.0, 90.0), 1.0)
    national = write_grid(tmp_path / 'national.tif', np.full((100, 100), 1.5), (8.0, 43.0), 0.01)
    path = str(tmp_path / 'separation.tif')
    msl_lat.separation(surface, (8.5, 42.5, 9.5, 43.5), path, [national])
    ds = gdal.Open(path)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    assert dx == msl_lat.STEP
    assert x0 <= 8.5 - msl_lat.REGION_MARGIN_DEG and y0 >= 43.5 + msl_lat.REGION_MARGIN_DEG
    values = ds.ReadAsArray()

    def at(lon, lat):
        return float(values[int((lat - y0) / dy), int((lon - x0) / dx)])

    assert at(8.6, 42.6) == 1.5
    assert at(9.2, 42.6) == 2.0
    assert at(8.6, 43.2) == 2.0


def test_the_first_national_surface_with_a_value_stands(tmp_path):
    from osgeo import gdal

    surface = write_grid(tmp_path / 'surface.tif', np.full((180, 360), 2.0), (-180.0, 90.0), 1.0)
    first = write_grid(tmp_path / 'first.tif', np.full((50, 100), 0.5), (8.0, 43.0), 0.01)
    second = write_grid(tmp_path / 'second.tif', np.full((100, 100), 1.5), (8.0, 43.0), 0.01)
    path = str(tmp_path / 'separation.tif')
    msl_lat.separation(surface, (8.5, 42.5, 9.5, 43.5), path, [first, second])
    ds = gdal.Open(path)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    values = ds.ReadAsArray()

    def at(lon, lat):
        return float(values[int((lat - y0) / dy), int((lon - x0) / dx)])

    assert at(8.6, 42.8) == 0.5
    assert at(8.6, 42.45) == 1.5
    assert at(9.2, 42.6) == 2.0


def write_asc(path, values, origin, step):
    rows = '\n'.join(' '.join(f'{v:g}' for v in row) for row in values)
    path.write_text(
        f'ncols {values.shape[1]}\nnrows {values.shape[0]}\nxllcorner {origin[0]}\n'
        f'yllcorner {origin[1] - values.shape[0] * step}\ncellsize {step}\nNODATA_value -9999\n{rows}\n'
    )
    return str(path)


def test_srvh_s_lat_below_the_geoid_is_the_separation_reaching_the_coast_and_never_negative(tmp_path):
    from osgeo import gdal

    nodata = -9999.0
    lato = np.full((3, 12), nodata)
    lato[:2, :3] = [-1.8, -1.9, -2.0]
    lato[2, :2] = [0.2, 0.1]
    lato[2, 11] = -0.3
    asc = write_asc(tmp_path / 'srvh.asc', lato, (-9.5, 44.0), 1 / 60)
    ds = gdal.Open(msl_lat.spain(asc, str(tmp_path)))
    sep = ds.ReadAsArray()
    np.testing.assert_allclose(sep[:2, :3], [[1.8, 1.9, 2.0], [1.8, 1.9, 2.0]], atol=1e-6)
    # LAT above the geoid: no separation rather than a negative one.
    np.testing.assert_allclose(sep[2, :2], [0.0, 0.0])
    # Cells within the fill take their nearest sea cell's value.
    assert sep[0, 3] == pytest.approx(2.0)
    assert sep[2, 9] == pytest.approx(0.3)
    assert sep[0, 6] == lat_model.NODATA
