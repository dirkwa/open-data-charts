import json

import numpy as np
import pytest

pytest.importorskip('osgeo')
from osgeo import gdal  # noqa: E402

from odc import s101, tile  # noqa: E402
from odc.build_unit import (  # noqa: E402
    DRYING_DRVAL1,
    bbox_polygon,
    build_depths,
    chart_grid,
    grid_tiles,
    mem_raster,
    shallower_level,
    write_layers,
)
from odc.grid import GridBox, Unit  # noqa: E402

BBOX = (-144.8, -16.9, -144.79, -16.89)


def depths(tmp_path, z, box):
    path = str(tmp_path / 'depth.tif')
    _, _, gt = chart_grid(box.bbox)
    gdal.Translate(path, mem_raster(z, gt))
    return path


def test_small_rings_and_the_coast_stay_as_depth_area_edges(tmp_path):
    box = GridBox.around(*BBOX)
    ncols, nrows, _ = chart_grid(box.bbox)
    z = np.full((nrows, ncols), -12.0, np.float32)
    row, col = nrows // 2, ncols * 2 // 3
    z[row : row + 4, col : col + 4] = -25.0  # a pit too small for a 20 m contour
    minx, miny, maxx, maxy = box.bbox
    water = bbox_polygon(minx + (maxx - minx) / 3, miny, maxx, maxy)
    _, depcnt, _, edges = build_depths(depths(tmp_path, z, box), box, water, np.zeros_like(z, bool))
    assert depcnt == []
    by_depths = {}
    for geom, attrs in edges:
        by_depths.setdefault((attrs['DRVAL1'], attrs['DRVAL2']), []).append(geom)
    assert set(by_depths) == {(DRYING_DRVAL1, 10.0), (10.0, 20.0)}
    coast = sum(g.Length() for g in by_depths[(DRYING_DRVAL1, 10.0)])
    assert coast == pytest.approx(maxy - miny, rel=0.05)
    pit = by_depths[(10.0, 20.0)]
    assert len(pit) == 1 and pit[0].Length() < 4 * 4 * (maxx - minx) / ncols


def test_a_coast_just_inside_a_window_seam_keeps_its_edge(tmp_path):
    box = GridBox.around(-144.8, -16.9, -144.76, -16.89)
    ncols, nrows, _ = chart_grid(box.bbox)
    grid = depths(tmp_path, np.full((nrows, ncols), -12.0, np.float32), box)
    seam = sorted({w.GetEnvelope()[1] for _, w in grid_tiles(gdal.Open(grid), box)})[0]
    minx, miny, maxx, maxy = box.bbox
    assert minx < seam < maxx
    water = bbox_polygon(seam - 0.00003, miny, maxx, maxy)
    _, _, _, edges = build_depths(grid, box, water, np.zeros((nrows, ncols), bool))
    assert sum(g.Length() for g, a in edges if a['DRVAL1'] == DRYING_DRVAL1) == pytest.approx(maxy - miny, rel=0.05)


def test_the_edge_of_water_built_only_in_part_is_no_coast(tmp_path):
    box = GridBox.around(*BBOX)
    ncols, nrows, _ = chart_grid(box.bbox)
    minx, miny, maxx, maxy = box.bbox
    water = bbox_polygon(minx + (maxx - minx) / 3, miny, maxx, maxy)
    beyond_chart = bbox_polygon(minx + (maxx - minx) / 2, miny, maxx, maxy)
    grid = depths(tmp_path, np.full((nrows, ncols), -12.0, np.float32), box)
    _, _, _, edges = build_depths(grid, box, beyond_chart, np.zeros((nrows, ncols), bool), coast_water=water)
    assert edges == []


def test_water_reaching_the_coast_shallow_has_no_coast_edge(tmp_path):
    box = GridBox.around(*BBOX)
    ncols, nrows, _ = chart_grid(box.bbox)
    z = np.full((nrows, ncols), -1.0, np.float32)
    minx, miny, maxx, maxy = box.bbox
    water = bbox_polygon(minx + (maxx - minx) / 3, miny, maxx, maxy)
    _, _, _, edges = build_depths(depths(tmp_path, z, box), box, water, np.zeros_like(z, bool))
    assert edges == []


@pytest.mark.parametrize(('depth', 'shallow'), [(0.0, DRYING_DRVAL1), (5.0, 2.0), (20.0, 10.0)])
def test_the_shallow_side_of_a_contour_is_the_band_below_it(depth, shallow):
    assert shallower_level(depth) == shallow


def test_edges_go_into_the_tiles_depare_layer_and_not_into_s101(tmp_path):
    unit = Unit.parse('z9-50-280')
    line = bbox_polygon(*unit.bounds).Boundary()
    layers = {'DEPARE': [], f'DEPARE{tile.TILES_ONLY}edges': [(line, {'DRVAL1': 10.0, 'DRVAL2': 20.0}, None)]}
    out = tmp_path / 'layers'
    write_layers(str(out), layers, {'DEPARE': 42}, {}, unit)
    written = json.loads((out / f'DEPARE{tile.TILES_ONLY}edges.geojson').read_text())
    assert written['features'][0]['properties']['OBJL'] == 42
    args = tile.tippecanoe_args(str(out), 'out.mbtiles', unit, 'n', 17, 'a')
    assert sorted(a.split(':')[0] for a in args if a.startswith('--named-layer=')) == ['--named-layer=DEPARE'] * 2
    assert [layer for layer, *_ in s101.read_layers(str(out))] == []
