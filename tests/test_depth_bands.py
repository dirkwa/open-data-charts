import pytest

pytest.importorskip('osgeo')
from osgeo import ogr  # noqa: E402

from odc import depth_bands  # noqa: E402


def box(x0, y0, x1, y1):
    return ogr.CreateGeometryFromWkt(f'POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))')


def line(*points):
    return ogr.CreateGeometryFromWkt('LINESTRING(' + ','.join(f'{x} {y}' for x, y in points) + ')')


def point(x, y):
    return ogr.CreateGeometryFromWkt(f'POINT({x} {y})')


def bands(parts):
    """(DRVAL1, DRVAL2) of each part, west to east."""
    return [(d1, d2) for part, d1, d2 in sorted(parts, key=lambda p: p[0].Centroid().GetX())]


AREA = box(0, 0, 0.03, 0.01)
THREE = (line((0.01, -0.001), (0.01, 0.011)), 3)
SIX = (line((0.02, -0.001), (0.02, 0.011)), 6)


def test_an_area_without_contours_inside_keeps_its_band():
    parts = depth_bands.split_depth_area(AREA, 0, 10, [(line((0.01, -1), (0.01, 1)), 10)])
    assert bands(parts) == [(0, 10)]


def test_a_contour_that_ends_inside_the_area_splits_nothing():
    parts = depth_bands.split_depth_area(AREA, 0, 10, [(line((0.01, -0.001), (0.01, 0.005)), 3)])
    assert bands(parts) == [(0, 10)]


def test_soundings_tell_the_shallow_side_from_the_deep_one():
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE], [(point(0.005, 0.005), 1.5)])
    assert bands(parts) == [(0, 3), (3, 10)]


def test_a_deeper_area_beside_a_part_puts_it_on_the_deep_side():
    deeper = depth_bands.zone(box(0.03, 0, 0.04, 0.01).Boundary())
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE], deeper=deeper)
    assert bands(parts) == [(0, 3), (3, 10)]


def test_the_coast_beside_a_part_puts_it_on_the_shallow_side():
    coast = depth_bands.zone(line((0, 0), (0, 0.01)))
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE], coast=coast)
    assert bands(parts) == [(0, 3), (3, 10)]


def test_a_part_between_two_contours_takes_the_band_between_them():
    soundings = [(point(0.005, 0.005), 2), (point(0.025, 0.005), 8)]
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE, SIX], soundings)
    assert bands(parts) == [(0, 3), (3, 6), (6, 10)]


def test_a_part_across_a_contour_from_a_known_part_takes_the_other_side():
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE, SIX], [(point(0.025, 0.005), 8)])
    assert bands(parts) == [(0, 10), (0, 6), (6, 10)]


def test_the_order_of_two_contours_alone_decides_nothing():
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE, SIX])
    assert bands(parts) == [(0, 10), (0, 10), (0, 10)]


def ring(x0, y0, x1, y1, value):
    return (line((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)), value)


def test_water_around_two_separate_shoals_does_not_put_the_deeper_one_on_its_deep_side():
    # A 3 m shoal and a 6 m shoal with no 6 m contour drawn around the first:
    # the water around both is edged by 3 and 6 without lying between them.
    shoals = [ring(0.004, 0.003, 0.008, 0.007, 3), ring(0.019, 0.003, 0.025, 0.007, 6)]
    parts = depth_bands.split_depth_area(AREA, 0, 10, shoals, [(point(0.006, 0.005), 1)])
    found = {round(part.Centroid().GetX(), 3): (d1, d2) for part, d1, d2 in parts if part.GetArea() < 1e-4}
    assert found == {0.006: (0, 3), 0.022: (0, 10)}


def test_nested_contours_with_evidence_inside_and_out_band_the_water_between_them():
    contours = [ring(0.012, 0.004, 0.018, 0.006, 3), ring(0.008, 0.002, 0.022, 0.008, 6)]
    deeper = depth_bands.zone(AREA.Boundary())
    parts = depth_bands.split_depth_area(AREA, 0, 10, contours, [(point(0.015, 0.005), 1)], deeper=deeper)
    found = sorted((part.GetArea(), d1, d2) for part, d1, d2 in parts)
    assert [(d1, d2) for _, d1, d2 in found] == [(0, 3), (3, 6), (6, 10)]


def test_a_part_nothing_decides_keeps_the_areas_band():
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE])
    assert bands(parts) == [(0, 10), (0, 10)]


def test_soundings_on_both_sides_of_the_contour_decide_nothing():
    soundings = [(point(0.005, 0.002), 1), (point(0.005, 0.008), 5)]
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE], soundings)
    assert bands(parts) == [(0, 10), (0, 10)]


def test_a_shoal_ring_inside_deeper_water_is_its_own_shallow_part():
    ring = (line((0.012, 0.003), (0.018, 0.003), (0.018, 0.007), (0.012, 0.007), (0.012, 0.003)), 3)
    deeper = depth_bands.zone(AREA.Boundary())
    parts = depth_bands.split_depth_area(AREA, 0, 10, [ring], [(point(0.015, 0.005), 1.2)], deeper=deeper)
    found = sorted((round(part.GetArea(), 8), d1, d2) for part, d1, d2 in parts)
    assert [(d1, d2) for _, d1, d2 in found] == [(0, 3), (3, 10)]
    assert sum(area for area, _, _ in found) == pytest.approx(AREA.GetArea())


def test_a_sounding_on_each_side_overrules_a_deeper_neighbour():
    deeper = depth_bands.zone(box(0.03, 0, 0.04, 0.01).Boundary())
    soundings = [(point(0.02, 0.002), 2), (point(0.02, 0.008), 7.7)]
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE], soundings, deeper=deeper)
    assert bands(parts) == [(0, 10), (0, 10)]


def test_a_part_with_soundings_on_both_sides_of_one_of_its_contours_keeps_the_areas_band():
    soundings = [(point(0.015, 0.002), 2), (point(0.015, 0.008), 5)]
    parts = depth_bands.split_depth_area(AREA, 0, 10, [THREE, SIX], soundings)
    assert bands(parts) == [(0, 10), (0, 10), (6, 10)]


def test_a_contour_stopping_short_of_the_shore_is_carried_on_to_it():
    # ~22 m short of each edge at 0 lat: a chart's contour stops before the coast.
    short_three = (line((0.01, 0.0002), (0.01, 0.0098)), 3)
    parts = depth_bands.split_depth_area(AREA, 0, 10, [short_three], [(point(0.005, 0.005), 1.5)])
    assert bands(parts) == [(0, 3), (3, 10)]


def test_a_contour_ending_far_from_the_shore_splits_nothing():
    parts = depth_bands.split_depth_area(AREA, 0, 10, [(line((0.01, 0.002), (0.01, 0.008)), 3)])
    assert bands(parts) == [(0, 10)]
