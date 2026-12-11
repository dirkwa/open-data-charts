"""The skin of the earth of a unit's overview S-101 cell: its depth areas,
dredged areas, unsurveyed areas and land, generalised for display between
1:1 500 000 and 1:90 000, with the depth contours between them.

The areas are burnt onto the chart grid (they are drawn on it), a depth
pocket too small to show takes the depth of a shallower neighbour (never the
other way round: water may only read shallower), and the result is
simplified as one coverage, so neighbouring areas keep sharing their edges.
The contours are the simplified edges between shallower and deeper water,
so they follow the areas, and a piece too short to show is left out.
"""

import math

import numpy as np
from osgeo import gdal, ogr, osr

from odc.grid import GRID_STEP

gdal.UseExceptions()
ogr.UseExceptions()

SKIN_LAYERS = ('UNSARE', 'DEPARE', 'DRGARE', 'LNDARE')
DEPTH_LAYERS = ('DEPARE', 'DRGARE')
# Identifiers of a source object, which a generalised area no longer is.
SOURCE_IDS = ('LNAM', 'RCID', 'OBJL', 'PRIM')
# A depth pocket smaller than this many grid cells (about 4 ha, 2 mm square at
# 1:90 000) is not shown on its own.
POCKET_CELLS = 256
# A shoal area smaller than this many grid cells (about 750 m2, under a third
# of a millimetre at 1:90 000) is a speck nothing would show.
SPECK_CELLS = 4
# Deeper water narrower than twice this many grid cells between shallower
# areas (about 55 m, half a millimetre at 1:90 000) is not shown.
SHOAL_GAP_CELLS = 2
# Visvalingam-Whyatt tolerance of the coverage simplification: the corners of
# the grid's staircase go, edges stay within about a grid cell of where they were.
COVERAGE_TOLERANCE = 1.6 * GRID_STEP
# A contour piece shorter than this is too short to show at 1:90 000.
MIN_CONTOUR_METRES = 250
METRES_PER_DEGREE = 111_320


def class_key(layer, props):
    return layer, tuple(sorted((k, v) for k, v in props.items() if k not in SOURCE_IDS and v is not None))


def drval1(key):
    layer, props = key
    value = dict(props).get('DRVAL1')
    return float(value) if layer in DEPTH_LAYERS and value is not None else None


def burn_order(key):
    """Unsurveyed first, then depths deepest first, then land: what is burnt
    later wins a cell, so a cell two areas share reads shallower."""
    layer, _ = key
    if layer == 'UNSARE':
        return 0, 0.0
    if layer == 'LNDARE':
        return 2, 0.0
    depth = drval1(key)
    return 1, -(depth if depth is not None else -math.inf)


def wgs84():
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return srs


def raster(box, values=None, dtype=gdal.GDT_UInt16, geotransform=None, shape=None):
    rows, cols = shape or (box.nrows, box.ncols)
    ds = gdal.GetDriverByName('MEM').Create('', cols, rows, 1, dtype)
    ds.SetGeoTransform(geotransform or box.geotransform)
    ds.SetProjection(wgs84().ExportToWkt())
    if values is not None:
        ds.GetRasterBand(1).WriteArray(values)
    return ds


def layer_of(geoms):
    ds = gdal.GetDriverByName('MEM').CreateVector('')
    layer = ds.CreateLayer('areas', wgs84(), ogr.wkbUnknown)
    for geom in geoms:
        feat = ogr.Feature(layer.GetLayerDefn())
        feat.SetGeometry(geom)
        layer.CreateFeature(feat)
    return ds, layer


def burn(skin, box):
    """The class of each grid cell of the box (0 for none), and the classes."""
    keys = sorted({class_key(layer, props) for layer, props, _ in skin}, key=burn_order)
    value = {key: i + 1 for i, key in enumerate(keys)}
    ds = raster(box)
    for key in keys:
        _, layer = layer_of(geom for name, props, geom in skin if class_key(name, props) == key)
        gdal.RasterizeLayer(ds, [1], layer, burn_values=[value[key]])
    return ds.GetRasterBand(1).ReadAsArray(), keys


def polygonize(classes, box):
    ds = raster(box, classes)
    band = ds.GetRasterBand(1)
    out = gdal.GetDriverByName('MEM').CreateVector('')
    layer = out.CreateLayer('coverage', wgs84(), ogr.wkbPolygon)
    layer.CreateField(ogr.FieldDefn('class', ogr.OFTInteger))
    gdal.Polygonize(band, band, layer, 0, ['8CONNECTED=8'])
    return out


def dilate(mask):
    grown = mask.copy()
    grown[1:] |= mask[:-1]
    grown[:-1] |= mask[1:]
    grown[:, 1:] |= mask[:, :-1]
    grown[:, :-1] |= mask[:, 1:]
    return grown


def grown(mask, cells):
    for _ in range(cells):
        mask = dilate(mask)
    return mask


def shrunk(mask, cells):
    return ~grown(~mask, cells)


def join_shoals(classes, keys):
    """Close narrow gaps of deeper water between areas of one depth or
    shallower: the gap takes that depth. Clusters of shoals read as one area,
    and water only ever reads shallower."""
    depths = [None] + [drval1(key) for key in keys]
    depth_of = np.array([np.nan if d is None else d for d in depths], np.float32)[classes]
    for value in sorted((v for v in range(1, len(depths)) if depths[v] is not None), key=lambda v: depths[v]):
        shallow = depth_of <= depths[value]
        closed = shrunk(grown(shallow, SHOAL_GAP_CELLS), SHOAL_GAP_CELLS)
        joined = closed & (depth_of > depths[value])
        classes[joined] = value
        depth_of[joined] = depths[value]


def fill_pockets(classes, keys, box):
    """Give each depth pocket smaller than POCKET_CELLS the depth of its deepest
    shallower neighbour. A shoal, shallower than all around it, stays unless it
    is a speck too small to see in the overview; it then takes the depth of its
    shallowest deeper neighbour, and the detail cells keep it."""
    depths = [None] + [drval1(key) for key in keys]
    x0, _, _, y0, _, _ = box.geotransform
    filled = 0
    coverage = polygonize(classes, box)
    for feat in coverage.GetLayer(0):
        value = feat.GetField('class')
        geom = feat.GetGeometryRef()
        if depths[value] is None or geom.GetArea() >= POCKET_CELLS * GRID_STEP**2:
            continue
        minx, maxx, miny, maxy = geom.GetEnvelope()
        c0 = max(0, round((minx - x0) / GRID_STEP) - 1)
        r0 = max(0, round((y0 - maxy) / GRID_STEP) - 1)
        c1 = min(box.ncols, round((maxx - x0) / GRID_STEP) + 1)
        r1 = min(box.nrows, round((y0 - miny) / GRID_STEP) + 1)
        window = classes[r0:r1, c0:c1]
        mask_ds = raster(
            box,
            dtype=gdal.GDT_Byte,
            geotransform=(x0 + c0 * GRID_STEP, GRID_STEP, 0.0, y0 - r0 * GRID_STEP, 0.0, -GRID_STEP),
            shape=window.shape,
        )
        _, layer = layer_of([geom])
        gdal.RasterizeLayer(mask_ds, [1], layer, burn_values=[1])
        own = mask_ds.GetRasterBand(1).ReadAsArray().astype(bool) & (window == value)
        around = {int(v) for v in np.unique(window[dilate(own) & ~own])}
        shallower = [v for v in around if depths[v] is not None and depths[v] < depths[value]]
        deeper = [v for v in around if depths[v] is not None and depths[v] > depths[value]]
        if shallower:
            window[own] = max(shallower, key=lambda v: depths[v])
            filled += 1
        elif deeper and geom.GetArea() < SPECK_CELLS * GRID_STEP**2:
            window[own] = min(deeper, key=lambda v: depths[v])
            filled += 1
    return filled


def simplify(coverage):
    return gdal.Run(
        'vector',
        'simplify-coverage',
        input=coverage,
        output='',
        output_format='MEM',
        tolerance=COVERAGE_TOLERANCE,
        preserve_boundary=True,
    ).Output()


def union(geoms):
    multi = ogr.Geometry(ogr.wkbMultiPolygon)
    for geom in geoms:
        if ogr.GT_Flatten(geom.GetGeometryType()) == ogr.wkbMultiPolygon:
            for i in range(geom.GetGeometryCount()):
                multi.AddGeometry(geom.GetGeometryRef(i))
        else:
            multi.AddGeometry(geom)
    return multi.UnionCascaded() if multi.GetGeometryCount() else None


def lines_of(geom):
    flat = ogr.GT_Flatten(geom.GetGeometryType())
    if flat == ogr.wkbLineString:
        yield geom
    elif flat in (ogr.wkbMultiLineString, ogr.wkbGeometryCollection):
        for i in range(geom.GetGeometryCount()):
            yield from lines_of(geom.GetGeometryRef(i))


def metres(line):
    total = 0.0
    for i in range(1, line.GetPointCount()):
        (x0, y0), (x1, y1) = line.GetPoint_2D(i - 1), line.GetPoint_2D(i)
        total += math.hypot((x1 - x0) * math.cos(math.radians((y0 + y1) / 2)), y1 - y0)
    return total * METRES_PER_DEGREE


def merge_lines(lines):
    """Lines joined end to end where exactly two of them meet."""
    pieces = [[line.GetPoint_2D(i) for i in range(line.GetPointCount())] for line in lines]
    ends = {}
    for i, coords in enumerate(pieces):
        for end in (coords[0], coords[-1]):
            ends.setdefault(end, []).append(i)
    used = [False] * len(pieces)
    out = []

    def walk(coords, i):
        while True:
            at = ends[coords[-1]]
            nxt = [j for j in at if not used[j]] if len(at) == 2 else []
            if not nxt:
                return coords
            j = nxt[0]
            used[j] = True
            piece = pieces[j] if pieces[j][0] == coords[-1] else pieces[j][::-1]
            coords = coords + piece[1:]

    for i, coords in enumerate(pieces):
        if used[i]:
            continue
        used[i] = True
        forward = walk(list(coords), i)
        merged = walk(forward[::-1], i)
        line = ogr.Geometry(ogr.wkbLineString)
        for x, y in merged:
            line.AddPoint_2D(x, y)
        out.append(line)
    return out


def contours(areas, depths):
    """The edges between water shallower and deeper than each depth."""
    out = []
    for depth in sorted(depths):
        shallow = union(geom for key, geom in areas if drval1(key) is not None and drval1(key) < depth)
        deep = union(geom for key, geom in areas if drval1(key) is not None and drval1(key) >= depth)
        if shallow is None or deep is None:
            continue
        shared = list(lines_of(shallow.Boundary().Intersection(deep.Boundary())))
        for line in merge_lines(shared):
            if metres(line) >= MIN_CONTOUR_METRES:
                out.append((depth, line))
    return out


def generalise(skin, box, contour_depths):
    """The generalised areas as (layer, properties, geometry) and the contours
    between them as (depth, line), over the grid box `box`. `skin` holds the
    unit's skin-of-earth areas as (layer, properties, geometry)."""
    if not skin:
        return [], []
    classes, keys = burn(skin, box)
    join_shoals(classes, keys)
    fill_pockets(classes, keys, box)
    simplified = simplify(polygonize(classes, box))
    areas = []
    for feat in simplified.GetLayer(0):
        geom = feat.GetGeometryRef()
        if geom is not None and not geom.IsEmpty():
            areas.append((keys[feat.GetField('class') - 1], geom.Clone()))
    lines = contours(areas, contour_depths)
    return [(layer, dict(props), geom) for (layer, props), geom in areas], lines
