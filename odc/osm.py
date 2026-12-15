"""OpenStreetMap inputs: a regional extract filtered to the features a chart
uses, and the coastline as land polygons.

`osmium export` writes a closed way twice, as a line ('w' id) and as an
area ('a' id, twice the way id). The chart wants one of the two, chosen as
the prototype's Overpass reader chose it (`is_area`).
"""

import json
import math
import os

from osgeo import ogr

from odc.seamarks import FACILITIES, OUTLINED, STRUCTURES
from odc.shom import bbox_of, intersects

OSMIUM_FILTER = (
    'nwr/man_made=pier,breakwater,groyne,quay,bridge',
    'nwr/leisure=slipway',
    'nwr/natural=reef,peak,volcano',
    'w/building',
    'r/building',
    'w/power=line,minor_line',
    'nwr/waterway=lock_gate,weir,dam',
)
# Overhead power lines are kept only where they may cross water: most of a
# country's grid runs over land.
POWER_LINES = ('line', 'minor_line')
# Lock gates, weirs and dams are kept only where they may meet water: most
# dams and weirs stand on streams far from it.
WATER_STRUCTURES = {'lock_gate', 'weir', 'dam'}
# A structure this close to water stands in it, a gate at a canal's mapped
# edge included.
WATER_REACH_DEG = 0.0002
WATER_BOX_DEG = 0.1
# Kept apart from the filter above: only regions without Shom's aids to
# navigation chart them (odc.seamarks).
# Submarine cables and pipelines, wind turbines, fish farms, wrecks and
# offshore platforms are mapped far more often without seamark tags than
# with them; odc.seamarks reads them as seamarks.
SEAMARK_FILTER = (
    'nwr/seamark:type',
    'w/power=cable',
    'w/man_made=pipeline',
    'n/generator:source=wind',
    'nwr/landuse=aquaculture',
    'nwr/historic=wreck',
    'nwr/man_made=offshore_platform',
    'nwr/leisure=marina',
)
# Where a chart service gives the aids but not what a boat passes under or
# through (Shom's WFS has no bridges, overhead cables or locks), wind
# turbines, which give way to the service's landmarks: Shom charts only some,
# and harbours and small craft facilities, which give way to the service's.
STRUCTURE_FILTER = (
    f'nwr/seamark:type={",".join(STRUCTURES + FACILITIES)}',
    'n/generator:source=wind',
    'nwr/leisure=marina',
)
# Harbour basins, docks, canals, rivers and lakes behind the coastline: the
# land polygons follow the coastline only, so these are cut out of the land.
WATER_FILTER = ('nwr/natural=water', 'nwr/waterway=riverbank,dock', 'nwr/landuse=basin,reservoir')
# osmium's filter also keeps the member ways of a lake's multipolygon, which
# export as areas of their own: an island's outline must not become water.
WATER_TAGS = {
    key: set(values.split(',')) for key, values in (rule.split('/', 1)[1].split('=', 1) for rule in WATER_FILTER)
}
AREA_MAN_MADE = ('breakwater', 'groyne', 'quay', 'bridge')
# Closed ways of these seamark types are areas (a TSS lane, a wind farm);
# OpenSeaMap tags them without area=yes.
SEAMARK_AREAS = {kind for kind, (_, shapes, _) in OUTLINED.items() if 'area' in shapes.split()}
# The filter's other roles, as {key: values}; a building carrying one is kept whatever its position.
OTHER_ROLES = {
    rule.split('/')[1].split('=')[0]: set(rule.split('=')[1].split(',')) for rule in OSMIUM_FILTER if '=' in rule
}


def building_only(tags):
    return 'building' in tags and not any(tags.get(key) in values for key, values in OTHER_ROLES.items())


def is_area(tags, from_relation):
    if tags.get('area') == 'no':
        return False
    return (
        from_relation
        or tags.get('area') == 'yes'
        or tags.get('natural') == 'reef'
        or tags.get('man_made') in AREA_MAN_MADE
        or tags.get('waterway') == 'dam'
        or tags.get('seamark:type') in SEAMARK_AREAS
        or tags.get('landuse') == 'aquaculture'
        or tags.get('leisure') == 'marina'
        or 'building' in tags
    )


def water_boxes(path):
    """The bboxes of a WATER_FILTER export's water areas, by the
    WATER_BOX_DEG squares they meet."""
    index = {}
    if path is None or not os.path.exists(path):
        return index
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            feature = json.loads(line.lstrip('\x1e'))
            if not is_water(feature.get('properties') or {}):
                continue
            box = bbox_of(feature['geometry'])
            for key in squares_of(box):
                index.setdefault(key, []).append(box)
    return index


def squares_of(box):
    x0, y0, x1, y1 = box
    for i in range(math.floor(x0 / WATER_BOX_DEG), math.floor(x1 / WATER_BOX_DEG) + 1):
        for j in range(math.floor(y0 / WATER_BOX_DEG), math.floor(y1 / WATER_BOX_DEG) + 1):
            yield i, j


def drop_inland_buildings(src, dst, near, bounds, step, water=None):
    """Copies the export, leaving out buildings whose bbox covers no True cell
    of near (see sources.near_sea), and power lines, lock gates, weirs and
    dams that also meet no water area's bbox in water (see water_boxes)."""
    minlon, _, _, maxlat = bounds
    nrows, ncols = near.shape
    water = water or {}
    kept = dropped = 0

    def near_sea(box):
        x0, y0, x1, y1 = box
        r0 = max(int((maxlat - y1) / step), 0)
        r1 = min(int((maxlat - y0) / step), nrows - 1)
        c0 = max(int((x0 - minlon) / step), 0)
        c1 = min(int((x1 - minlon) / step), ncols - 1)
        return r0 <= r1 and c0 <= c1 and near[r0 : r1 + 1, c0 : c1 + 1].any()

    def meets_water(box):
        x0, y0, x1, y1 = box
        box = (x0 - WATER_REACH_DEG, y0 - WATER_REACH_DEG, x1 + WATER_REACH_DEG, y1 + WATER_REACH_DEG)
        return any(intersects(box, other) for key in squares_of(box) for other in water.get(key, ()))

    with open(src, encoding='utf-8') as fh, open(dst + '.part', 'w', encoding='utf-8') as out:
        for line in fh:
            feature = json.loads(line.lstrip('\x1e'))
            tags = feature.get('properties') or {}
            box = bbox_of(feature['geometry'])
            if building_only(tags) and not near_sea(box):
                dropped += 1
                continue
            in_water = tags.get('power') in POWER_LINES or tags.get('waterway') in WATER_STRUCTURES
            if in_water and not near_sea(box) and not meets_water(box):
                dropped += 1
                continue
            out.write(line)
            kept += 1
    os.replace(dst + '.part', dst)
    return kept, dropped


def polygons(geometry):
    if ogr.GT_Flatten(geometry.GetGeometryType()) == ogr.wkbPolygon:
        yield geometry
    else:
        for i in range(geometry.GetGeometryCount()):
            yield from polygons(geometry.GetGeometryRef(i))


def is_water(tags):
    return any(tags.get(key) in values for key, values in WATER_TAGS.items())


def read_water(path, bbox):
    """The water areas of a WATER_FILTER export meeting bbox, as one geometry."""
    parts = ogr.Geometry(ogr.wkbMultiPolygon)
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            feature = json.loads(line.lstrip('\x1e'))
            if feature['geometry']['type'] not in ('Polygon', 'MultiPolygon'):
                continue
            if not is_water(feature.get('properties') or {}):
                continue
            if not intersects(bbox_of(feature['geometry']), bbox):
                continue
            geometry = ogr.CreateGeometryFromJson(json.dumps(feature['geometry'])).MakeValid()
            for part in polygons(geometry):
                parts.AddGeometry(part)
    return parts.UnaryUnion() if parts.GetGeometryCount() else parts


def read_features(path, bbox=None):
    """(tags, geometry) for each OSM object meeting bbox, closed ways as line or area."""
    lines, areas = {}, {}
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            feature = json.loads(line.lstrip('\x1e'))
            kind, number = feature['id'][0], int(feature['id'][1:])
            if bbox is not None and not intersects(bbox_of(feature['geometry']), bbox):
                continue
            tags = feature.get('properties') or {}
            geometry = ogr.CreateGeometryFromJson(json.dumps(feature['geometry']))
            if kind == 'a':
                from_relation = bool(number % 2)
                if is_area(tags, from_relation):
                    areas[('r' if from_relation else 'w', number // 2)] = (tags, geometry)
            elif kind == 'w':
                lines[('w', number)] = (tags, geometry)
            else:
                yield tags, geometry
    for key, item in lines.items():
        if key not in areas:
            yield item
    yield from areas.values()
