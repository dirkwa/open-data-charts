"""Seagrass meadows of European waters from EMODnet Seabed Habitats' seagrass
cover product (Essential Ocean Variable, 2025), for regions listing
`emodnet-seagrass`, charted as weed areas of sea grass (WEDKLP, CATWED 3).

The product collates national and research habitat maps: Posidonia
oceanica in the Mediterranean, Zostera and Cymodocea elsewhere. Its
European part is CC BY 4.0; the polygons from UNEP-WCMC's global seagrass
layer (map ids WC…, the Caribbean and parts of the Mediterranean) are CC BY-NC
4.0 and left out. So are maps of dead Posidonia matte and the few mosaics
the product holds without seagrass. A meadow tells where an anchor holds
badly and where it damages a protected habitat.
"""

import json
import math
import os
import re

from osgeo import ogr

from odc import shom

URL = 'https://files.emodnet-seabedhabitats.eu/data/SeagrassBeds_EOV_2025.zip'
SHAPEFILE = 'seagrass_polygons_2025.shp'
SOURCE = 'EMODnet Seabed Habitats, Seagrass cover (EOV) 2025 (CC BY 4.0), position approximate'
CATWED_SEA_GRASS = '3'
NON_COMMERCIAL_MAP = 'WC'
# Habitat classes of the source maps that are not living seagrass: dead
# matte without a meadow on it, and white coral.
NOT_SEAGRASS = re.compile(r'^(?!.*(prateria|herbier|vive)).*(matte mort|corallo bianco)', re.IGNORECASE)
# Survey outlines follow 5 to 30 m pixels or tracks; vertices closer than
# this to the line through their neighbours add nothing a chart can show.
SIMPLIFY_DEG = 0.00004
# A 2008 map of the Isles of Scilly is a pixel classification of 400,000
# specks, most under a square metre; a speck says nothing a chart can show,
# and the specks that join into meadows are larger than this.
MIN_MEADOW_M2 = 25.0
METRES_PER_DEGREE = 111320.0
COORDINATE_DIGITS = 7


def polygonal(geom):
    """The polygons of any geometry as one multipolygon, or None."""
    out = ogr.Geometry(ogr.wkbMultiPolygon)
    stack = [geom]
    while stack:
        g = stack.pop()
        gtype = ogr.GT_Flatten(g.GetGeometryType())
        if gtype == ogr.wkbPolygon and not g.IsEmpty():
            out.AddGeometry(g)
        elif gtype in (ogr.wkbMultiPolygon, ogr.wkbGeometryCollection):
            stack += [g.GetGeometryRef(i) for i in range(g.GetGeometryCount())]
    return out if out.GetGeometryCount() else None


def square_metres(area_deg2, lat):
    return area_deg2 * METRES_PER_DEGREE**2 * math.cos(math.radians(lat))


def meadow(geom, bounds_geom):
    """The meadow's valid, simplified polygons inside the bounds, or None.
    Some source rings cross themselves, and some maps store heights."""
    if geom is None:
        return None
    minlon, maxlon, minlat, maxlat = geom.GetEnvelope()
    # A speck's envelope is already smaller than a meadow, and checking it
    # spares repairing hundreds of thousands of them.
    if square_metres((maxlon - minlon) * (maxlat - minlat), minlat) < MIN_MEADOW_M2:
        return None
    geom = geom.Clone()
    geom.FlattenTo2D()
    geom = geom.MakeValid()
    if not geom.Intersects(bounds_geom):
        return None
    # Judged whole, so every region that reaches a meadow keeps or drops it alike.
    geom = polygonal(geom.Simplify(SIMPLIFY_DEG).MakeValid())
    if geom is None or square_metres(geom.GetArea(), geom.Centroid().GetY()) < MIN_MEADOW_M2:
        return None
    return polygonal(geom.Intersection(bounds_geom))


def charted(feature):
    if (feature.GetField('map_id') or '').startswith(NON_COMMERCIAL_MAP):
        return False
    return not NOT_SEAGRASS.search(feature.GetField('hab_origin') or '')


def write(source, target, bounds):
    """The meadows meeting bounds, one GeoJSON feature a line in a stable
    order; a meadow several source maps hold is written once."""
    minlon, minlat, maxlon, maxlat = bounds
    bounds_geom = ogr.CreateGeometryFromWkt(
        f'POLYGON(({minlon} {minlat},{maxlon} {minlat},{maxlon} {maxlat},{minlon} {maxlat},{minlon} {minlat}))'
    )
    data = ogr.Open(source)
    if data is None:
        raise RuntimeError(f'{source}: not readable')
    layer = data.GetLayer(0)
    layer.SetSpatialFilterRect(minlon, minlat, maxlon, maxlat)
    lines = set()
    for feature in layer:
        if not charted(feature):
            continue
        geom = meadow(feature.GetGeometryRef(), bounds_geom)
        if geom is not None:
            geometry = json.loads(geom.ExportToJson([f'COORDINATE_PRECISION={COORDINATE_DIGITS}']))
            record = {'type': 'Feature', 'properties': {}, 'geometry': geometry}
            lines.add(json.dumps(record, separators=(',', ':')))
    with open(target + '.part', 'w', encoding='utf-8') as fh:
        fh.writelines(line + '\n' for line in sorted(lines))
    os.replace(target + '.part', target)
    return len(lines)


def read(path, bbox):
    """The geometry of each meadow meeting bbox."""
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            geometry = json.loads(line)['geometry']
            if shom.intersects(shom.bbox_of(geometry), bbox):
                yield ogr.CreateGeometryFromJson(json.dumps(geometry))
