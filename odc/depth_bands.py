"""Depth areas split at the depth contours drawn inside them.

Traficom's depth areas come in wide bands (0-10, 10-20 and 20-50 m), while
its contours are drawn at 2, 3, 5 and 6 m as well. A plotter colours a depth
area by its band, so the shallow water a contour marks inside a 0-10 m area
looks like the rest of it. Splitting the area along those contours gives each
part the band between the contours around it, as an ENC charts it.

Each part takes its band from the contours on its edge. A part edged by one
contour value lies on its shallow or its deep side; the soundings in the
part, the depth areas or coast beside it, and the parts across its contours
say which. Soundings overrule the rest: a part with a sounding on each side
of its contour misses a contour the chart did not draw. A part nothing
decides, or whose soundings fall outside its band, keeps the area's own
band, which is never deeper than the truth.
"""

import math

import numpy as np
from osgeo import ogr

# Lines and edges closer than this (degrees, ~0.1 m) are the same line: the
# contours and the depth areas come from one chart, but clipping and
# MakeValid move vertices by rounding.
TOLERANCE_DEG = 1e-6
# A zone needs no round ends: it only catches lines running inside it.
ZONE_QUADSEGS = 1
# An edge shorter than this along another (degrees, ~1 m) is where two lines
# cross, not a shared stretch.
SHARED_DEG = 1e-5

# How far (metres) an open contour end is carried on to the area's edge or
# another contour of its depth, so the contour closes off the water beyond it.
CLOSE_REACH_M = 150
METRES_PER_DEG = 111_320

SHALLOW, DEEP = -1, 1


def lines(geom):
    """The line parts of a geometry: a clip also leaves points."""
    flat = ogr.GT_Flatten(geom.GetGeometryType())
    if flat == ogr.wkbLineString:
        yield geom
    elif flat in (ogr.wkbMultiLineString, ogr.wkbGeometryCollection):
        for i in range(geom.GetGeometryCount()):
            yield from lines(geom.GetGeometryRef(i))


def polygons(geom):
    flat = ogr.GT_Flatten(geom.GetGeometryType())
    if flat == ogr.wkbPolygon:
        yield geom
    elif flat in (ogr.wkbMultiPolygon, ogr.wkbGeometryCollection):
        for i in range(geom.GetGeometryCount()):
            yield from polygons(geom.GetGeometryRef(i))


def zone(geom):
    """The band around a line or edge within which another runs along it."""
    return None if geom is None or geom.IsEmpty() else geom.Buffer(TOLERANCE_DEG, ZONE_QUADSEGS)


def shared(edge, around):
    """Whether edge runs inside around (a zone) for more than a crossing."""
    if around is None or edge.IsEmpty() or not edge.Intersects(around):
        return False
    return edge.Intersection(around).Length() > SHARED_DEG


def union(geoms):
    collection = ogr.Geometry(ogr.wkbGeometryCollection)
    for geom in geoms:
        collection.AddGeometry(geom)
    return collection.UnaryUnion() if collection.GetGeometryCount() else None


def faces(area, contours):
    """The parts of area between the contours [(line, VALDCO)] that cross it."""
    edges = ogr.Geometry(ogr.wkbGeometryCollection)
    edges.AddGeometry(area.Boundary())
    for line, _ in contours:
        edges.AddGeometry(line)
    for line in closing_links(area, contours):
        edges.AddGeometry(line)
    noded = edges.UnaryUnion()
    found = noded.Polygonize()
    if found is None:
        return [area]
    inside = []
    for face in polygons(found):
        # Polygonize also returns the area's holes as faces.
        if face.GetArea() > 0 and area.Contains(face.PointOnSurface()):
            inside.append(face)
    return inside or [area]


def closing_links(area, contours):
    """Short lines that carry each open contour end on to the nearest point
    of the area's edge or of another contour of the same depth, where one is
    within CLOSE_REACH_M: charts stop contours short of the coast and break
    them where a label or another feature sits."""
    shore = edge_segments(area.Boundary())
    by_value = {}
    for index, (_, value) in enumerate(contours):
        by_value.setdefault(value, []).append(index)
    pieces = [edge_segments(line) for line, _ in contours]
    links = []
    for indices in by_value.values():
        for index in indices:
            others = [pieces[other] for other in indices if other != index]
            targets = np.vstack([shore, *others]) if others else shore
            if not len(targets):
                continue
            line = contours[index][0]
            for end in (line.GetPoint_2D(0), line.GetPoint_2D(line.GetPointCount() - 1)):
                nearest, metres = nearest_on(targets, end)
                if metres > TOLERANCE_DEG * METRES_PER_DEG and metres <= CLOSE_REACH_M:
                    link = ogr.Geometry(ogr.wkbLineString)
                    link.AddPoint_2D(*end)
                    link.AddPoint_2D(*nearest)
                    links.append(link)
    return links


def edge_segments(boundary):
    """The straight segments of an edge, as an (n, 4) array x0 y0 x1 y1."""
    rows = []
    for line in lines(boundary):
        points = np.array(line.GetPoints(), dtype=float)[:, :2]
        if len(points) > 1:
            rows.append(np.hstack([points[:-1], points[1:]]))
    return np.vstack(rows) if rows else np.empty((0, 4))


def nearest_on(segments, end):
    """The nearest point of the segments to end, and how far it is (metres)."""
    x, y = end
    scale = math.cos(math.radians(y))  # degrees of longitude are shorter
    x0, y0 = (segments[:, 0] - x) * scale, segments[:, 1] - y
    dx, dy = (segments[:, 2] - segments[:, 0]) * scale, segments[:, 3] - segments[:, 1]
    length2 = dx * dx + dy * dy
    with np.errstate(invalid='ignore', divide='ignore'):
        t = np.clip(np.where(length2 > 0, -(x0 * dx + y0 * dy) / length2, 0), 0, 1)
    px, py = x0 + t * dx, y0 + t * dy
    distance = np.hypot(px, py)
    best = int(np.argmin(distance))
    return (x + px[best] / scale, y + py[best]), float(distance[best]) * METRES_PER_DEG


def split_depth_area(area, drval1, drval2, contours, soundings=(), deeper=None, shallower=None, coast=None):
    """[(part, DRVAL1, DRVAL2)] of a depth area split at its contours.

    contours: [(line, VALDCO)]; soundings: [(point, depth)]; deeper and
    shallower: zones around the edges of depth areas of a deeper or
    shallower band; coast: a zone around the coast; each None where unknown.
    """
    inside = [
        (part, value)
        for line, value in contours
        if drval1 < value < drval2 and line.Intersects(area)
        for part in lines(line.Intersection(area))
    ]
    if not inside:
        return [(area, drval1, drval2)]
    parts = faces(area, inside)
    if len(parts) == 1:
        return [(area, drval1, drval2)]
    by_value = {}
    for line, value in inside:
        by_value.setdefault(value, []).append(line)
    contour_union = {value: zone(union(group)) for value, group in by_value.items()}
    edged = [{value for value, line in contour_union.items() if shared(part.Boundary(), line)} for part in parts]

    depths = [[depth for point, depth in soundings if part.Contains(point)] for part in parts]
    # sides[i]: contour value -> the side of it part i lies on, None while unknown.
    sides = [sounded_sides(edged[i], depths[i]) for i in range(len(parts))]
    for i, part in enumerate(parts):
        unknown = [value for value, side in sides[i].items() if side is None]
        if len(sides[i]) == 1 and unknown:
            sides[i][unknown[0]] = neighbour_side(part, deeper, shallower, coast)

    # A part across a contour from a part known to lie on one side of it lies on the other.
    changed = True
    while changed:
        changed = False
        for i, part in enumerate(parts):
            changed |= infer_sides(sides[i])
            for value in [value for value, side in sides[i].items() if side is None]:
                for j, other in enumerate(parts):
                    if j == i or sides[j].get(value) is None:
                        continue
                    if shared(part.Boundary().Intersection(other.Boundary()), contour_union[value]):
                        sides[i][value] = -sides[j][value]
                        changed = True
                        break

    return [
        (part, *sounded_band(band(sides[i], drval1, drval2), depths[i], drval1, drval2)) for i, part in enumerate(parts)
    ]


def sounded_sides(values, depths):
    """The side of each contour value a part lies on, as its soundings show
    it; a value with soundings on both sides does not close the part off
    and is left out."""
    sides = {}
    for value in values:
        shallower = any(depth < value for depth in depths)
        deeper = any(depth > value for depth in depths)
        if shallower and deeper:
            continue
        sides[value] = SHALLOW if shallower else DEEP if deeper else None
    return sides


def sounded_band(found, depths, drval1, drval2):
    """The band found, or the area's band where a sounding falls outside it."""
    low, high = found
    if any(depth < low or depth > high for depth in depths):
        return drval1, drval2
    return found


def neighbour_side(part, deeper, shallower, coast):
    """The side the depth areas or the coast beside part show, if they agree."""
    edge = part.Boundary()
    found = set()
    if shared(edge, deeper):
        found.add(DEEP)
    if shared(edge, shallower) or shared(edge, coast):
        found.add(SHALLOW)
    return found.pop() if len(found) == 1 else None


def infer_sides(sides):
    """Fills in the sides of a part's contours that its other contours
    imply, and says whether it filled any. Water between contours deepens
    from one to the next, so a part on the deep side of one contour of its
    edge lies on the shallow side of a higher one, and of two contours
    whose sides are unknown it lies above the lower and below the higher."""
    unknown = sorted(value for value, side in sides.items() if side is None)
    if len(unknown) >= 2 and len(unknown) == len(sides):
        sides[unknown[0]], sides[unknown[-1]] = DEEP, SHALLOW
    for value in unknown:
        if sides[value] is not None:
            continue
        if any(side == DEEP and other < value for other, side in sides.items()):
            sides[value] = SHALLOW
        elif any(side == SHALLOW and other > value for other, side in sides.items()):
            sides[value] = DEEP
    return any(sides[value] is not None for value in unknown)


def band(sides, drval1, drval2):
    """The band between the contours a part lies on the deep side of and
    those it lies on the shallow side of."""
    infer_sides(sides)
    low = max([drval1] + [value for value, side in sides.items() if side == DEEP])
    high = min([drval2] + [value for value, side in sides.items() if side == SHALLOW])
    return (low, high) if low < high else (drval1, drval2)
