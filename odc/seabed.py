"""Bottom types from the Allen Coral Atlas benthic map, for regions listing
`allen-coral-atlas-benthic`: sand, rock, coral and rubble as seabed areas
(SBDARE, always under water) and seagrass as weed areas of sea grass
(WEDKLP, CATWED 3). The map is classified from satellite imagery at 5 m,
down to about 10 to 15 m, the depths boats anchor in; a seabed area says
where an anchor holds and where it damages coral or seagrass.
"""

import json
import math
import os

from osgeo import ogr

SOURCE = 'Allen Coral Atlas (CC BY 4.0), bottom type mapped from satellite imagery, position approximate'
WATLEV_ALWAYS_UNDER_WATER = '3'
NATQUA_BROKEN = '4'
CATWED_SEA_GRASS = '3'
# Atlas class -> S-57 NATSUR and NATQUA. Rubble is broken coral. Microalgal
# mats grow on any bottom and say nothing of its nature, so they are left out.
NATURE = {
    'Sand': ('4', None),
    'Rock': ('9', None),
    'Coral/Algae': ('14', None),
    'Rubble': ('14', NATQUA_BROKEN),
}
SEAGRASS = 'Seagrass'
ACA_CLASSES = (*NATURE, SEAGRASS)
# The map's 5 m pixels make specks of a few square metres; a patch smaller
# than this (about 30 m across) is left at the service.
MIN_PATCH_KM2 = 0.001
# The map's outlines step along its pixels; vertices closer than this (about
# 4 m) to the line through their neighbours add nothing a chart can show.
SIMPLIFY_DEG = 0.00004
COORDINATE_DIGITS = 7
# A seabed text in every patch would smudge a small-scale view.
MINZOOM = 13


def outline(geometry):
    """A patch's GeoJSON geometry without its pixel steps, or None if
    nothing of it is left."""
    geom = ogr.CreateGeometryFromJson(json.dumps(geometry)).SimplifyPreserveTopology(SIMPLIFY_DEG)
    if geom is None or geom.IsEmpty():
        return None
    return json.loads(geom.ExportToJson([f'COORDINATE_PRECISION={COORDINATE_DIGITS}']))


def attributes(class_name):
    """(S-57 class, attributes) a bottom type is charted as."""
    if class_name == SEAGRASS:
        return 'WEDKLP', {'CATWED': CATWED_SEA_GRASS, 'INFORM': SOURCE, '_minzoom': MINZOOM}
    natsur, natqua = NATURE[class_name]
    attrs = {'WATLEV': WATLEV_ALWAYS_UNDER_WATER, 'NATSUR': natsur, 'INFORM': SOURCE, '_minzoom': MINZOOM}
    if natqua:
        attrs['NATQUA'] = natqua
    return 'SBDARE', attrs


def square_files(directory, minx, miny, maxx, maxy):
    """The square files (odc.sources) meeting the box."""
    for s in range(math.floor(miny), math.ceil(maxy)):
        for w in range(math.floor(minx), math.ceil(maxx)):
            path = os.path.join(directory, f'benthic_{s:+03d}_{w:+04d}.geojsonseq')
            if os.path.exists(path):
                yield path


def read(directory, minx, miny, maxx, maxy):
    """(class name, GeoJSON geometry) of each patch in the squares meeting
    the box; a patch crossing a square's edge is read once."""
    seen = set()
    for path in square_files(directory, minx, miny, maxx, maxy):
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                if line in seen:
                    continue
                seen.add(line)
                f = json.loads(line)
                yield f['properties']['class_name'], f['geometry']
