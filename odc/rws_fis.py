"""Rijkswaterstaat's Fairway Information Services (FIS, CC0) as S-57 objects:
the openings of Dutch bridges with their clearances, overhead cables and
pipes, lock chambers, and the calling-in points (meldpunten) where a
vessel reports on VHF before a bridge, lock or harbour.

FIS states a clearance above the design high water of the waterway
(maatgevend hoogwater, its `mhwreferencelevel`: a river's, a canal's level
or the tide's): the height under the bridge less that water's offset from
the bridge's reference level. That is the clearance a boat can count on at
all but exceptional water, so it is charted as stated.

Each opening, cable and pipe is drawn across the FIS route through it, as
the FTIA's bridges are (odc.ftia): a line across the way a boat takes, which
an OpenSeaMap bridge or cable within SAME_OUTLINE_DEG gives way to. One with
no route through it is charted as a point.
"""

from odc import ftia, seamarks, shom

WFS = 'https://geo.rijkswaterstaat.nl/services/ogc/gdr/fis_vnds/ows'
LAYERS = {
    'openings': 'fis_vnds:opening',
    'cables': 'fis_vnds:bovengrondse_kabel',
    'pipes': 'fis_vnds:bovengrondse_pijp',
    'chambers': 'fis_vnds:sluiskolk_v',
    'routes': 'fis_vnds:route',
    'calling_in_points': 'fis_vnds:meldpunt',
}
# FIS opening types (`type`) as S-57 CATBRG; an opening of a storm barrier
# or weir (OKW) is no bridge and is left out.
CATBRG = {
    'VST': 1,
    'DR': 3,
    'DDR': 3,
    'HEF': 4,
    'BC': 5,
    'DBC': 5,
    'RBC': 5,
    'KLP': 5,
    'PON': 6,
    'PDR': 6,
    'OPH': 7,
    'DOP': 2,
    'ROL': 2,
}
FIXED = 1
POWER_LINES = {'POWER_LINE': 1}
TRAFIC = {'INBOUND': 1, 'OUTBOUND': 2, 'TWO_WAY': 4}
# An opening is drawn this far either side of the route, at least, and no
# further than half its stated width: a narrow canal bridge stays narrow.
MIN_HALF_SPAN_M = 5.0
MAX_HALF_SPAN_M = 50.0
# An opening's point may lie off its route's line by a few metres.
MIN_REACH_M = 20.0
SOURCE = 'Rijkswaterstaat FIS'


def name_of(p):
    return (p.get('name') or '').strip() or None


def across(point, routes, half_span, reach):
    """A line across the nearest route within reach, or the point."""
    best, frame = ftia.nearest_on_lines(point, routes)
    if best is None or best[0] > reach:
        return {'type': 'Point', 'coordinates': [ftia.half_up(c, ftia.PRECISION) for c in point]}
    _, (fx, fy), (tx, ty) = best
    nx, ny = -ty, tx
    return {
        'type': 'LineString',
        'coordinates': [
            frame.back(fx - half_span * nx, fy - half_span * ny),
            frame.back(fx + half_span * nx, fy + half_span * ny),
        ],
    }


def clearance_words(attrs):
    said = []
    if 'VERCLR' in attrs:
        said.append(f'vertical clearance {attrs["VERCLR"]} m')
    if 'VERCCL' in attrs:
        said.append(f'vertical clearance closed {attrs["VERCCL"]} m')
    if 'VERCOP' in attrs:
        said.append(f'open {attrs["VERCOP"]} m')
    return f'{", ".join(said)} above design high water ({SOURCE})' if said else SOURCE


def opening_objects(openings, routes):
    out = []
    for f in openings:
        p = f.get('properties') or {}
        g = f.get('geometry')
        category = CATBRG.get(p.get('type'))
        if category is None or not g or g.get('type') != 'Point':
            continue
        attrs = {'CATBRG': category}
        name = name_of(p)
        if name:
            attrs['OBJNAM'] = name
        closed = ftia.positive(p.get('clearanceheightclosed'))
        if category == FIXED:
            if closed is not None:
                attrs['VERCLR'] = ftia.tidy(closed)
        else:
            if closed is not None:
                attrs['VERCCL'] = ftia.tidy(closed)
            opened = ftia.positive(p.get('clearanceheightopened'))
            if opened is not None:
                attrs['VERCOP'] = ftia.tidy(opened)
        width = ftia.positive(p.get('width'))
        if width is not None:
            attrs['HORCLR'] = ftia.tidy(width)
        attrs['INFORM'] = clearance_words(attrs)
        half_span = min(max((width or 0) / 2, MIN_HALF_SPAN_M), MAX_HALF_SPAN_M)
        # A route is this opening's only where it passes through it: a long
        # bridge's other openings lie beside the route, not across it.
        geometry = across(tuple(g['coordinates'][:2]), routes, half_span, max(half_span, MIN_REACH_M))
        out.append(ftia.feature('BRIDGE', f'fis-opening.{p.get("id")}', geometry, attrs))
    return out


def overhead_objects(features, objl, kind, routes):
    out = []
    for f in features:
        p = f.get('properties') or {}
        g = f.get('geometry')
        if not g or g.get('type') != 'Point':
            continue
        attrs = {}
        name = name_of(p)
        if name:
            attrs['OBJNAM'] = name
        if objl == 'CBLOHD' and p.get('type') in POWER_LINES:
            attrs['CATCBL'] = POWER_LINES[p['type']]
        clearance = ftia.positive(p.get('clearanceheight'))
        if clearance is not None:
            attrs['VERCLR'] = ftia.tidy(clearance)
        attrs['INFORM'] = clearance_words(attrs)
        geometry = across(tuple(g['coordinates'][:2]), routes, MAX_HALF_SPAN_M, ftia.REACH_M)
        out.append(ftia.feature(objl, f'fis-{kind}.{p.get("id")}', geometry, attrs))
    return out


def chamber_objects(chambers):
    out = []
    for f in chambers:
        p = f.get('properties') or {}
        g = f.get('geometry')
        if not g or g.get('type') not in ('Polygon', 'MultiPolygon'):
            continue
        attrs = {}
        name = name_of(p)
        if name:
            attrs['OBJNAM'] = name
        length, width = ftia.positive(p.get('length')), ftia.positive(p.get('width'))
        if length is not None:
            attrs['HORLEN'] = ftia.tidy(length)
        if width is not None:
            attrs['HORWID'] = ftia.tidy(width)
        attrs['INFORM'] = SOURCE
        out.append(ftia.feature('LOKBSN', f'fis-chamber.{p.get("id")}', ftia.flat_geometry(g), attrs))
    return out


def calling_in_objects(points):
    out = []
    for f in points:
        p = f.get('properties') or {}
        g = f.get('geometry')
        if not g or g.get('type') != 'Point':
            continue
        attrs = {}
        name = name_of(p)
        if name:
            attrs['OBJNAM'] = name
        seamarks.put(attrs, 'COMCHA', seamarks.channels(p.get('vhfchannels')))
        seamarks.put(attrs, 'TRAFIC', TRAFIC.get(p.get('radiotraffic')))
        # FIS gives 0 for a point without a direction, so north is never stated.
        orient = ftia.positive(p.get('radioorientation'))
        if orient is not None:
            attrs['ORIENT'] = ftia.tidy(orient)
        attrs['INFORM'] = SOURCE
        out.append(ftia.feature('RDOCAL', f'fis-calling-in.{p.get("id")}', ftia.flat_geometry(g), attrs))
    return out


def objects(layers):
    """(class, feature) of every FIS object, in id order within each kind."""
    routes = sorted(
        (
            (str((f.get('properties') or {}).get('id')), f['geometry'])
            for f in layers['routes']
            if f.get('geometry') and f['geometry'].get('type') in ('LineString', 'MultiLineString')
        ),
        key=lambda item: item[0],
    )

    def by_id(name):
        return sorted(layers[name], key=lambda f: int((f.get('properties') or {}).get('id') or 0))

    return (
        opening_objects(by_id('openings'), routes)
        + overhead_objects(by_id('cables'), 'CBLOHD', 'cable', routes)
        + overhead_objects(by_id('pipes'), 'PIPOHD', 'pipe', routes)
        + chamber_objects(by_id('chambers'))
        + calling_in_objects(by_id('calling_in_points'))
    )


def within(geometry, bounds):
    """Whether the geometry's envelope meets bounds: a bridge across a
    region's edge is kept for the units on either side to clip."""
    return shom.intersects(shom.bbox_of(geometry), bounds)


def feature_line(objl, feature):
    return {**feature, 'properties': {'OBJL': objl, **feature['properties']}}
