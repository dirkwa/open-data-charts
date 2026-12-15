"""Chart objects published as vector layers, one layer per S-57 class,
geometry and scale band: LINZ's New Zealand charts, Traficom's Finnish
depths, and the FTIA's swept fairway areas and register (odc.sources.fetch_chart,
odc.ftia).

A band's objects show from its zoom (BAND_MINZOOM) up. Where a larger-scale
band has coverage (its M_COVR areas), they give way to it at that band's
zoom, so each place shows the most detailed chart for the zoom, as a
plotter switches charts.

Traficom publishes no coverage layer: its depth areas are the area its
charts cover. Its layers are cut into squares (a `-e<lon>n<lat>` suffix on
the layer id, the square's south-west corner), so a unit reads only the
squares it meets.
"""

import functools
import glob
import json
import os
import re

from osgeo import ogr

from odc import depth_bands

LAYERS_FILE = os.path.join(os.path.dirname(__file__), 'linz_hydro_layers.json')
# Bands from the smallest scale: 1:1.5M and smaller, 1:350k-1.5M,
# 1:90k-350k, 1:22k-90k, 1:4k-22k (LINZ's usage bands).
BAND_MINZOOM = (9, 9, 11, 13, 15)
COVERAGE = 'M_COVR'
DREDGED = 'DRGARE'
CATCOV_AVAILABLE = 1
# The band from which a unit counts as charted: coastal charts and larger.
DISCOVERY_MIN_BAND = 2
# Depth areas that stand for their chart's coverage, at whatever band.
DEPTH_COVERAGE_LAYERS = ('traficom-DepthArea_A',)
SQUARE_DEG = 1
# Soundings of a single scale for every zoom, thinned per zoom like a
# survey's (odc.build_unit) rather than all shown from their band's zoom.
THINNED_LAYERS = ('traficom-Sounding_P',)
# Depth areas in bands wider than the contours drawn inside them, split at
# those contours (odc.depth_bands), with the contours and soundings of
# their chart.
SPLIT_DEPTH_LAYERS = {'traficom-DepthArea_A': ('traficom-DepthContour_L', 'traficom-Sounding_P')}
SQUARE = re.compile(r'-e(-?\d+)n(-?\d+)$')
# Attributes S-57 has no acronym for that a fairway authority's line states
# (odc.ftia): the draught it is laid out for and the classes of its fairways.
EXTRA_ATTRIBUTES = ('DRAUGHT', 'FAIRWAY_CLASS')


@functools.cache
def linz_layers():
    """(layer id, S-57 class, band) of each LDS layer the charts use."""
    with open(LAYERS_FILE, encoding='utf-8') as fh:
        return tuple(tuple(entry) for entry in json.load(fh))


def file_name(band, objl, layer_id):
    return f'{band}__{objl}__{layer_id}.json'


def parse_file_name(path):
    band, objl, layer_id = os.path.basename(path)[:-5].split('__')
    return int(band), objl, layer_id


def square_name(west, south):
    return f'-e{west}n{south}'


def depth_coverage(objl, layer_id):
    return objl == 'DEPARE' and SQUARE.sub('', layer_id) in DEPTH_COVERAGE_LAYERS


def chart_files(chart_dir, bounds=None):
    """The layer files, or those whose square meets bounds (files without a
    square always)."""
    paths = sorted(glob.glob(os.path.join(chart_dir, '*__*__*.json')))
    if bounds is None:
        return paths
    minlon, minlat, maxlon, maxlat = bounds
    meeting = []
    for path in paths:
        square = SQUARE.search(parse_file_name(path)[2])
        if square:
            west, south = int(square[1]), int(square[2])
            if west > maxlon or west + SQUARE_DEG < minlon or south > maxlat or south + SQUARE_DEG < minlat:
                continue
        meeting.append(path)
    return meeting


def geometry_bounds(geom):
    minlon, maxlon, minlat, maxlat = geom.GetEnvelope()
    return minlon, minlat, maxlon, maxlat


def covering_layer(objl, layer_id):
    """Whether a layer's objects can count as their band's coverage."""
    return objl == COVERAGE or depth_coverage(objl, layer_id)


def covering(objl, layer_id, props):
    """Whether an object counts as its band's coverage."""
    if depth_coverage(objl, layer_id):
        return True
    return objl == COVERAGE and available(props)


def read_features(path, bbox_geom=None):
    """(geometry clipped to bbox_geom, properties, id) of a layer file;
    whole without bbox_geom."""
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    for feat in data.get('features', []):
        if not feat.get('geometry'):
            continue
        geom = ogr.CreateGeometryFromJson(json.dumps(feat['geometry']))
        if bbox_geom is not None and not bbox_geom.Contains(geom):
            geom = geom.MakeValid().Intersection(bbox_geom)
            if geom is None or geom.IsEmpty():
                continue
        yield geom, feat.get('properties') or {}, feat.get('id')


def available(props):
    return str(props.get('catcov')) == str(CATCOV_AVAILABLE)  # WFS layers may carry it as text


def coverage(chart_dir, bbox_geom):
    """Per band, the area its charts cover within bbox_geom (None if none)."""
    # One union per band: thousands of depth areas merged one by one take minutes.
    parts = [ogr.Geometry(ogr.wkbGeometryCollection) for _ in BAND_MINZOOM]
    for path in chart_files(chart_dir, geometry_bounds(bbox_geom)):
        band, objl, layer_id = parse_file_name(path)
        if not covering_layer(objl, layer_id):
            continue
        for geom, props, _ in read_features(path, bbox_geom):
            if covering(objl, layer_id, props):
                for part in polygons(geom):
                    parts[band].AddGeometry(part)
    return [collection.UnaryUnion() if collection.GetGeometryCount() else None for collection in parts]


def polygons(geom):
    """The polygons of a geometry: a cut along an edge also leaves lines and points."""
    if ogr.GT_Flatten(geom.GetGeometryType()) == ogr.wkbPolygon:
        yield geom
    elif ogr.GT_Flatten(geom.GetGeometryType()) in (ogr.wkbMultiPolygon, ogr.wkbGeometryCollection):
        for i in range(geom.GetGeometryCount()):
            yield from polygons(geom.GetGeometryRef(i))


def zoom_parts(geom, band, areas):
    """(part, maxzoom or None) of a band's object: the parts a larger-scale
    band covers end below that band's zoom, the rest shows to the last zoom."""
    remaining = geom
    for finer in range(band + 1, len(BAND_MINZOOM)):
        area = areas[finer]
        if area is None or not remaining.Intersects(area):
            continue
        maxzoom = BAND_MINZOOM[finer] - 1
        inside = remaining.Intersection(area)
        if maxzoom >= BAND_MINZOOM[band] and not inside.IsEmpty():
            yield inside, maxzoom
        remaining = remaining.Difference(area)
        if remaining.IsEmpty():
            return
    yield remaining, None


def dredged_areas(chart_dir, bbox_geom):
    """Per band, the union of its dredged areas within bbox_geom (None if none)."""
    parts = {}
    for path in chart_files(chart_dir, geometry_bounds(bbox_geom)):
        band, objl, _ = parse_file_name(path)
        if objl != DREDGED:
            continue
        for geom, _, _ in read_features(path, bbox_geom):
            for part in polygons(geom):
                parts.setdefault(band, ogr.Geometry(ogr.wkbMultiPolygon)).AddGeometry(part)
    return {band: multi.UnionCascaded() for band, multi in parts.items()}


def outside(geom, area):
    """The polygons of geom outside area, or None when nothing is left."""
    if area is None or not geom.Intersects(area):
        return geom
    rest = ogr.Geometry(ogr.wkbMultiPolygon)
    for part in polygons(geom.Difference(area)):
        if part.GetArea() > 0:
            rest.AddGeometry(part)
    return rest if rest.GetGeometryCount() else None


def chart_layers(chart_dir, to_attributes, classes, bbox_geom, areas):
    """S-57 objects of the chart layers, keyed by class, each with the zooms
    it shows at; areas is coverage() over bbox_geom. A band's depth areas
    give way to its dredged areas, as S-57 has them never overlap: a
    fairway authority's swept areas come over the depth areas that chart
    the channel with its banks."""
    dredged = dredged_areas(chart_dir, bbox_geom) if DREDGED in classes else {}
    split = split_context(chart_dir, bbox_geom) if 'DEPARE' in classes else {}
    layers = {}
    for path in chart_files(chart_dir, geometry_bounds(bbox_geom)):
        band, objl, layer_id = parse_file_name(path)
        if objl == COVERAGE or objl not in classes:
            continue
        thinned = objl == 'SOUNDG' and SQUARE.sub('', layer_id) in THINNED_LAYERS
        context = split.get((band, layer_id)) if objl == 'DEPARE' else None
        for geom, props, lnam, bands in chart_objects(path, bbox_geom, context):
            if objl == 'DEPARE':
                geom = outside(geom, dredged.get(band))
                if geom is None:
                    continue
            add_object(layers, objl, band, geom, {**to_attributes(props), **bands}, props, lnam, thinned, areas)
    return layers


def chart_objects(path, bbox_geom, context):
    """(geometry within bbox_geom, properties, id, band attributes) of a
    layer file's objects. A depth area to split is split whole, from its
    square's evidence alone, and then cut to bbox_geom, so every unit that
    sees part of it gets the same bands there."""
    if context is None:
        for geom, props, lnam in read_features(path, bbox_geom):
            yield geom, props, lnam, {}
        return
    for whole, props, lnam in read_features(path):
        if not whole.Intersects(bbox_geom):
            continue
        for part, bands in depth_parts(whole, props, lnam, context):
            if not bbox_geom.Contains(part):
                part = part.Intersection(bbox_geom)
            part = only_polygons(part)
            if part is not None:
                yield part, props, lnam, bands


def only_polygons(geom):
    """The polygons of geom, or None when a cut leaves none."""
    if geom is None or geom.IsEmpty():
        return None
    if ogr.GT_Flatten(geom.GetGeometryType()) in (ogr.wkbPolygon, ogr.wkbMultiPolygon):
        return geom
    found = ogr.Geometry(ogr.wkbMultiPolygon)
    for part in depth_bands.polygons(geom):
        if part.GetArea() > 0:
            found.AddGeometry(part)
    return found if found.GetGeometryCount() else None


def add_object(layers, objl, band, geom, attrs, props, lnam, thinned, areas):
    """Adds a chart object to layers, cut where larger scales take over."""
    attrs.update({key: props[key] for key in EXTRA_ATTRIBUTES if props.get(key) is not None})
    if objl == 'SOUNDG' and props.get('depth') is not None:
        attrs['DEPTH'] = props['depth']  # not an S-57 attribute: GDAL's name for the sounding's value
    if thinned:
        attrs['_thin'] = True
    for part, maxzoom in zoom_parts(geom, band, areas):
        zooms = {'_minzoom': BAND_MINZOOM[band]} if BAND_MINZOOM[band] > BAND_MINZOOM[0] else {}
        if maxzoom is not None:
            zooms['_maxzoom'] = maxzoom
        layers.setdefault(objl, []).append((part, {**attrs, **zooms}, lnam))


def split_context(chart_dir, bbox_geom):
    """Per (band, depth area file) to split, the depth areas of its square
    as [(envelope, geometry, DRVAL1, DRVAL2, id)], its contours [(envelope,
    line, VALDCO)], its soundings [(envelope, point, depth)] and the
    square's edge, all read whole: what the square holds, not what the build
    box reaches, decides the bands."""
    context = {}
    for path in chart_files(chart_dir, geometry_bounds(bbox_geom)):
        band, objl, layer_id = parse_file_name(path)
        square = SQUARE.search(layer_id)
        if square is None:
            continue
        layer = layer_id[: square.start()]
        for area_layer, (contour_layer, sounding_layer) in SPLIT_DEPTH_LAYERS.items():
            if layer not in (area_layer, contour_layer, sounding_layer):
                continue
            west, south = int(square[1]), int(square[2])
            entry = context.setdefault(
                (band, area_layer + square[0]),
                {'areas': [], 'contours': [], 'soundings': [], 'edge': square_edge(west, south)},
            )
            for geom, props, lnam in read_features(path):
                env = geom.GetEnvelope()
                if layer == area_layer and objl == 'DEPARE' and 'drval1' in props and 'drval2' in props:
                    entry['areas'].append((env, geom, props['drval1'], props['drval2'], lnam))
                elif layer == contour_layer and props.get('valdco') is not None:
                    entry['contours'].append((env, geom, props['valdco']))
                elif layer == sounding_layer and props.get('depth') is not None:
                    entry['soundings'].append((env, geom, props['depth']))
    return {key: entry for key, entry in context.items() if entry['areas'] and entry['contours']}


def split_reach(path):
    """For a file of a layer that depth areas are split by, a function
    giving what each of its features reaches (odc.units): the depth areas
    of its square whose envelopes meet the feature's, as each is split whole
    with everything near it in view. None for any other file."""
    band, _, layer_id = parse_file_name(path)
    square = SQUARE.search(layer_id)
    if square is None:
        return None
    layer = layer_id[: square.start()]
    for area_layer, (contour_layer, sounding_layer) in SPLIT_DEPTH_LAYERS.items():
        if layer in (area_layer, contour_layer, sounding_layer):
            folder = os.path.dirname(path)
            contour_path = os.path.join(folder, file_name(band, 'DEPCNT', contour_layer + square[0]))
            if not envelopes(contour_path):
                return None  # split_context leaves out a square without contours
            area_path = os.path.join(folder, file_name(band, 'DEPARE', area_layer + square[0]))
            return functools.partial(reach_of_areas, envelopes(area_path))
    return None


def envelopes(path):
    if not os.path.exists(path):
        return []
    return [geom.GetEnvelope() for geom, _, _ in read_features(path)]


def reach_of_areas(areas, feature, bbox):
    minlon, minlat, maxlon, maxlat = bbox
    reach = ogr.Geometry(ogr.wkbMultiPolygon)
    for x0, x1, y0, y1 in [(minlon, maxlon, minlat, maxlat)] + areas:
        if x0 <= maxlon and x1 >= minlon and y0 <= maxlat and y1 >= minlat:
            ring = ogr.Geometry(ogr.wkbLinearRing)
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)):
                ring.AddPoint_2D(x, y)
            box = ogr.Geometry(ogr.wkbPolygon)
            box.AddGeometry(ring)
            reach.AddGeometry(box)
    return reach


def square_edge(west, south):
    edge = ogr.Geometry(ogr.wkbLineString)
    for x, y in ((0, 0), (1, 0), (1, 1), (0, 1), (0, 0)):
        edge.AddPoint_2D(west + x * SQUARE_DEG, south + y * SQUARE_DEG)
    return depth_bands.zone(edge)


def depth_parts(geom, props, lnam, context):
    """(part, band attributes) of a chart object: a depth area of a split
    layer at its contours, any other object whole."""
    drval1, drval2 = props.get('drval1'), props.get('drval2')
    if context is None or drval1 is None or drval2 is None:
        return [(geom, {})]
    env = geom.GetEnvelope()

    def near(o):
        return o[0] <= env[1] and o[1] >= env[0] and o[2] <= env[3] and o[3] >= env[2]

    contours = [(line, value) for o, line, value in context['contours'] if drval1 < value < drval2 and near(o)]
    if not contours:
        return [(geom, {})]
    neighbours = [(other, d1, d2) for o, other, d1, d2, other_id in context['areas'] if other_id != lnam and near(o)]
    deeper = depth_bands.union([o.Boundary() for o, d1, _ in neighbours if d1 >= drval2])
    shallower = depth_bands.union([o.Boundary() for o, _, d2 in neighbours if d2 <= drval1])
    coast = None
    if drval1 <= 0:
        coast = geom.Boundary().Difference(context['edge'])
        for other, _, _ in neighbours:
            if coast.IsEmpty():
                break
            if coast.Intersects(other):
                coast = coast.Difference(depth_bands.zone(other.Boundary()))
    soundings = [(point, depth) for o, point, depth in context['soundings'] if near(o)]
    parts = depth_bands.split_depth_area(
        geom,
        drval1,
        drval2,
        contours,
        soundings,
        depth_bands.zone(deeper),
        depth_bands.zone(shallower),
        depth_bands.zone(coast),
    )
    return [(part, {'DRVAL1': d1, 'DRVAL2': d2}) for part, d1, d2 in parts]


def charted(chart_dir, bounds, depth_only=False):
    """Whether a coastal or larger chart, or a chart's depth areas, cover
    part of bounds; with depth_only, depth areas alone, which never cover land."""
    minlon, minlat, maxlon, maxlat = bounds
    for band, depth, area in coverage_index(chart_dir):
        if not depth and (depth_only or band < DISCOVERY_MIN_BAND):
            continue
        for x0, y0, x1, y1 in area:
            if x0 < maxlon and x1 > minlon and y0 < maxlat and y1 > minlat:
                return True
    return False


@functools.cache
def coverage_index(chart_dir):
    """(band, whether depth areas, bounding boxes) of each file's coverage areas."""
    index = []
    for path in chart_files(chart_dir):
        band, objl, layer_id = parse_file_name(path)
        if not covering_layer(objl, layer_id):
            continue
        boxes = []
        with open(path, encoding='utf-8') as fh:
            for feat in json.load(fh).get('features', []):
                if covering(objl, layer_id, feat.get('properties') or {}) and feat.get('geometry'):
                    env = ogr.CreateGeometryFromJson(json.dumps(feat['geometry'])).GetEnvelope()
                    boxes.append((env[0], env[2], env[1], env[3]))
        index.append((band, depth_coverage(objl, layer_id), boxes))
    return index
