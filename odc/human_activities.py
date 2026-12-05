"""Offshore structures and hazards from EMODnet Human Activities (CC BY 4.0):
wind farms, platforms, cables, pipelines, military areas, dumped munitions,
UKHO's worldwide wreck list, lighthouses, fish and shellfish farms, dredge
spoil grounds, aggregate extraction areas and oil and gas wells, as S-57
objects.

Planned, approved and dismantled wind farms, cables and pipelines not on
the seabed, planned or deactivated military areas and lifted wrecks are
left out; what is being built is charted under construction. Disused
cables, pipelines and platforms are charted: they may still be there. A Shom, chart or earlier object of the
same class is cut out of an EMODnet one (see `layers`). A lighthouse or a
farm EMODnet places only roughly gives way to one another source charts
near it (see `give_way`).
"""

import glob
import json
import math
import os
import re
import urllib.parse

from osgeo import ogr

from odc import seamarks

WFS = 'https://ows.emodnet-humanactivities.eu/wfs'
SOURCE = 'EMODNET-HA'
ATTRIBUTION = (
    'EMODnet Human Activities (https://emodnet.ec.europa.eu/en/human-activities): wind farms, offshore '
    'installations, pipelines, cables, military areas, dumped munitions, UKHO worldwide wreck locations, '
    'lighthouses (Amateur Radio Lighthouse Society list), aquaculture, dredge spoil grounds, aggregate '
    'extraction areas and oil and gas wells, CC BY 4.0; not suitable for navigation'
)
POWER_CABLES = ('pcablesbshcontis', 'pcablesshom', 'pcablesnve')
TELECOM_CABLES = ('bshcontiscables', 'cicacables', 'shomcables', 'sigcables', 'maltacables', 'ukfibrecables')
LAYERS = (
    'windfarmspoly',
    'platforms',
    'pipelines',
    'militaryareaspoly',
    'munitionspoly',
    'munitions',
    'wwshipwrecks',
    'lighthouses',
    'finfish',
    'shellfish',
    'dredgespoilpoly',
    'dredgespoil',
    'aggregateareas',
    'hydrocarbons',
    *POWER_CABLES,
    *TELECOM_CABLES,
)
# Layers a short answer leaves out of the build instead of failing it. The
# shellfish layer counts farms it does not return (2,275 of 2,573 in
# November 2026), and it would otherwise hold back every region. A unit's
# version covers the layer files, so its units are built again once the
# layer is whole.
LEFT_OUT_WHEN_SHORT = frozenset({'shellfish'})
WIND_FARM_BUILT = {'Production': None, 'Construction': 1}  # -> CONDTN, 1 = under construction
# Statuses of a cable or pipeline not on the seabed. One abandoned, out
# of use or not in use still lies there and is charted: it fouls anchors.
NOT_LAID = {'planned', 'proposed', 'approved', 'applicationsubmitted', 'dismantled', 'removed'}
UNDER_CONSTRUCTION = 'underconstruction'
MILITARY_IN_FORCE = {'Active', 'Unknown'}
CATMPA = {'Firing Area': 4, 'Mine Hunting Exercise': 5, 'Underwater Exercise': 3}
CATWRK = {
    'Non-dangerous wreck': 1,
    'Dangerous wreck': 2,
    'Distributed remains of wreck': 3,
    'Wreck showing mast/masts': 4,
    'Wreck showing any portion of hull or superstructure': 5,
}
WATLEV = {
    'partly submerged at high water': 1,
    'always dry': 2,
    'always under water/submerged': 3,
    'covers and uncovers': 4,
    'awash': 5,
}
# A wreck's depth is charted only on a low-water datum; on mean sea level it
# would read deeper than a chart's sounding by up to half the tidal range.
LOW_WATER_DATUMS = {
    'Lowest Astronomical Tide',
    'Approximate Lowest Astronomical Tide',
    'Mean Low Water Springs',
    'Mean Lower Low Water Springs',
    'Lowest Low Water',
}
DEPTH_KNOWN = {'least depth known', 'depth known', 'least depth unknown, safe clearance at value shown'}
CATDPG_EXPLOSIVES = 4
CATOBS_WELLHEAD = 2
CATCBL_POWER = 1
CATCBL_TELEPHONE = 4
# Two sources' positions of one wreck differ by up to this much.
SAME_WRECK_M = 150.0
# ARLHS positions are approximate, and a harbour's lights stand closer than
# this to each other, so another source's light this near is the same one.
SAME_LIGHTHOUSE_M = 500.0
SAME_FARM_M = 300.0
CATLMK_TOWER = 17
FUNCTN_LIGHT_SUPPORT = 33
CATMFA_OYSTERS_MUSSELS = 2
CATMFA_FISH = 3
CATDPG_SPOIL = 5
LIGHTHOUSE_GONE = 'Removed, relocated or destroyed'
AT_SEA = 'At sea'
# An abandoned well is plugged and cut below the seabed; a suspended one
# keeps its wellhead.
WELL_STANDING = {'Active', 'Suspended'}
EXTRACTION_IN_USE = {'Active'}
# A status that says the area is out of use stands over a site type saying "in use".
EXTRACTION_UNUSED = {'Expired', 'Not Active'}
SPOIL_LAYERS = ('dredgespoilpoly', 'dredgespoil')
# The layers EMODnet places roughly, the classes another source charts the
# same object as, and how near that one must be.
GIVE_WAY = {
    'lighthouses': (('LIGHTS', 'LNDMRK'), SAME_LIGHTHOUSE_M),
    'finfish': (('MARCUL',), SAME_FARM_M),
    'shellfish': (('MARCUL',), SAME_FARM_M),
}
# UK, Norwegian, Dutch and Danish law each put a 500 m safety zone round an
# offshore installation that stands above the water, entry prohibited to
# ships not serving it. EMODnet gives the installation, not the zone, so
# the zone is drawn from its position, as charts show it.
SAFETY_ZONE_M = 500.0
SAFETY_ZONE_VERTICES = 36
CATREA_SAFETY_ZONE = 1
RESTRN_ENTRY_PROHIBITED = 7
NO_SURFACE_STRUCTURE = {'Subsea steel', 'BUOY', 'MONITOR BUOY'}
# OTHER SURFACE holds jackets and mooring buoys alike; only the name or the
# function tells a buoy.
BUOY_WORD = re.compile(r'\bBUOY\b', re.IGNORECASE)
SAFETY_ZONE_IDENT = ' safety zone'
SAFETY_ZONE_INFORM = '500 m safety zone drawn round the installation; not from a chart'


def text(value):
    value = (value or '').strip() if isinstance(value, str) else value
    return None if value in (None, '', 'n/a', 'None') else value


def named(attrs, name):
    name = text(name)
    if name:
        attrs['OBJNAM'] = name
    return attrs


def wind_farm(p):
    if p.get('status') not in WIND_FARM_BUILT:
        return None
    attrs = named({'CATPRA': '9'}, p.get('name'))
    seamarks.put(attrs, 'CONDTN', WIND_FARM_BUILT[p['status']])
    return 'PRDARE', attrs


def platform(p):
    """A platform or subsea structure, decommissioned and closed down ones
    too: EMODnet does not say whether one was removed, and a structure that
    still stands is the danger."""
    if p.get('category') == 'Subsea steel':
        objl, attrs = 'OBSTRN', named({'CATOBS': str(CATOBS_WELLHEAD), 'WATLEV': 3}, p.get('name'))
    else:
        objl, attrs = 'OFSPLF', named({}, p.get('name'))
    if p.get('current_status') == 'Under construction':
        attrs['CONDTN'] = 1
    return objl, attrs


def safety_zone(p, point):
    """The 500 m zone round a platform that stands above the water and is
    still there, or None. Decommissioned and closed down ones keep it: the
    zone lasts as long as the structure stands."""
    if p.get('category') in NO_SURFACE_STRUCTURE or p.get('function') == 'Subsea':
        return None
    if p.get('category') == 'OTHER SURFACE' and any(
        BUOY_WORD.search(text(p.get(k)) or '') for k in ('name', 'function')
    ):
        return None
    if p.get('current_status') == 'Removed' or point.GetDimension() != 0:
        return None
    lon, lat = point.GetX(), point.GetY()
    dlat = SAFETY_ZONE_M / seamarks.METRES_PER_DEGREE
    dlon = dlat / math.cos(math.radians(lat))
    ring = ogr.Geometry(ogr.wkbLinearRing)
    for i in range(SAFETY_ZONE_VERTICES + 1):
        angle = 2 * math.pi * (i % SAFETY_ZONE_VERTICES) / SAFETY_ZONE_VERTICES
        ring.AddPoint_2D(lon + dlon * math.cos(angle), lat + dlat * math.sin(angle))
    zone = ogr.Geometry(ogr.wkbPolygon)
    zone.AddGeometry(ring)
    attrs = named(
        {'CATREA': str(CATREA_SAFETY_ZONE), 'RESTRN': str(RESTRN_ENTRY_PROHIBITED), 'INFORM': SAFETY_ZONE_INFORM},
        p.get('name'),
    )
    return zone, attrs


def status(p):
    """The status without case, spaces or separators: the layers spell one
    status several ways (Under construction, UnderConstruction)."""
    return ''.join(ch for ch in (text(p.get('status')) or '').lower() if ch.isalnum())


def laid(objl, attrs, p):
    """A cable or pipeline in the water, CONDTN 1 while it is being laid."""
    if status(p) in NOT_LAID:
        return None
    if status(p) == UNDER_CONSTRUCTION:
        attrs['CONDTN'] = 1
    return objl, attrs


def pipeline(p):
    return laid('PIPSOL', named({}, p.get('name')), p)


def cable(category):
    def convert(p):
        return laid('CBLSUB', named({'CATCBL': str(category)}, p.get('name_')), p)

    return convert


def military_area(p):
    if p.get('status') not in MILITARY_IN_FORCE:
        return None
    attrs = {}
    category = CATMPA.get(p.get('type_1'))
    seamarks.put(attrs, 'CATMPA', str(category) if category else None)
    seamarks.put(attrs, 'INFORM', text(p.get('type_1')))
    return 'MIPARE', attrs


def munitions(p):
    attrs = {'CATDPG': str(CATDPG_EXPLOSIVES)}
    seamarks.put(attrs, 'INFORM', text(p.get('description')) or text(p.get('munition_type')))
    return 'DMPGRD', attrs


def wreck(p):
    if 'lifted' in (p.get('status') or ''):
        return None
    attrs = named({}, p.get('name'))
    category = CATWRK.get(p.get('wreck_cate'))
    seamarks.put(attrs, 'CATWRK', str(category) if category else None)
    seamarks.put(attrs, 'WATLEV', WATLEV.get(p.get('water_leve')))
    if p.get('vertical_d') in LOW_WATER_DATUMS and p.get('depth_qual') in DEPTH_KNOWN:
        seamarks.put(attrs, 'VALSOU', seamarks.number(text(p.get('depth'))))
    return 'WRECKS', attrs


def lighthouse(p):
    if p.get('status') == LIGHTHOUSE_GONE:
        return None
    attrs = {'CATLMK': str(CATLMK_TOWER), 'FUNCTN': str(FUNCTN_LIGHT_SUPPORT)}
    name = text(p.get('name'))
    return 'LNDMRK', named(attrs, None if name == 'Un-assigned' else name)


def farm(category, position_key):
    def convert(p):
        if p.get(position_key) != AT_SEA:
            return None
        return 'MARCUL', {'CATMFA': str(category)}

    return convert


def spoil_ground(p):
    return 'DMPGRD', named({'CATDPG': str(CATDPG_SPOIL)}, p.get('site_name'))


def extraction_area(p):
    if p.get('status') in EXTRACTION_UNUSED:
        return None
    in_use = p.get('status') in EXTRACTION_IN_USE or 'in use' in (p.get('site_type') or '')
    if not in_use:
        return None
    attrs = named({}, p.get('name'))
    material = text(p.get('material'))
    attrs['INFORM'] = f'Aggregate extraction area: {material}' if material else 'Aggregate extraction area'
    return 'CTNARE', attrs


def well(p):
    if p.get('status') not in WELL_STANDING:
        return None
    attrs = named({'CATOBS': str(CATOBS_WELLHEAD), 'WATLEV': 3}, p.get('name'))
    attrs['INFORM'] = f'Well ({p["status"].lower()})'
    return 'OBSTRN', attrs


CONVERT = {
    'windfarmspoly': wind_farm,
    'platforms': platform,
    'pipelines': pipeline,
    'militaryareaspoly': military_area,
    'munitionspoly': munitions,
    'munitions': munitions,
    'wwshipwrecks': wreck,
    'lighthouses': lighthouse,
    'finfish': farm(CATMFA_FISH, 'position_c'),
    'shellfish': farm(CATMFA_OYSTERS_MUSSELS, 'costal_inland'),
    'dredgespoilpoly': spoil_ground,
    'dredgespoil': spoil_ground,
    'aggregateareas': extraction_area,
    'hydrocarbons': well,
    **{layer: cable(CATCBL_POWER) for layer in POWER_CABLES},
    **{layer: cable(CATCBL_TELEPHONE) for layer in TELECOM_CABLES},
}


def request(layer, bbox):
    minlon, minlat, maxlon, maxlat = bbox
    params = {
        'service': 'WFS',
        'version': '2.0.0',
        'request': 'GetFeature',
        'typeNames': f'emodnet:{layer}',
        'outputFormat': 'application/json',
        'srsName': 'urn:ogc:def:crs:EPSG::4326',
        # WFS 2.0 with an EPSG URN: axis order lat,lon.
        'bbox': f'{minlat},{minlon},{maxlat},{maxlon},urn:ogc:def:crs:EPSG::4326',
    }
    return f'{WFS}?{urllib.parse.urlencode(params)}'


def fetch(bbox, target, get_json):
    """Every layer's features meeting bbox, one FeatureCollection per layer."""
    os.makedirs(target, exist_ok=True)
    for layer in LAYERS:
        # The layers share no key to page by in a stable order; the service
        # answers a whole region's layer at once, and the count proves it.
        page = get_json(request(layer, bbox))
        features = page.get('features') or []
        matched = page.get('numberMatched')
        # A total the service cannot give is no proof the answer is whole.
        if not isinstance(matched, int) or matched != len(features):
            if layer not in LEFT_OUT_WHEN_SHORT:
                raise RuntimeError(f'EMODnet Human Activities answered {len(features)} of {matched} {layer}')
            print(f'EMODnet Human Activities answered {len(features)} of {matched} {layer}, left out', flush=True)
            features = []
        features.sort(key=lambda f: str(f.get('id')))
        path = os.path.join(target, f'{layer}.json')
        with open(path + '.part', 'w', encoding='utf-8') as fh:
            json.dump({'type': 'FeatureCollection', 'features': features}, fh)
        os.replace(path + '.part', path)
        print(f'{len(features):6d}  {layer}', flush=True)


def layer_files(directory):
    return sorted(glob.glob(os.path.join(directory, '*.json')))


def grown_for(path):
    """grow(feature, bbox): the area a layer file's feature reaches in a
    unit's build, as a bbox, or a platform's safety zone as a geometry."""
    if os.path.basename(path) != 'platforms.json':
        return None

    def grow(feature, bbox):
        zone = safety_zone(feature.get('properties') or {}, ogr.CreateGeometryFromJson(json.dumps(feature['geometry'])))
        return bbox if zone is None else zone[0]

    return grow


def wreck_positions(items):
    # An object shown only at some zooms leaves the others to the object it would replace.
    return seamarks.Nearby(
        [
            (g.GetX(), g.GetY())
            for g, attrs, _ in items
            if g.GetDimension() == 0 and '_minzoom' not in attrs and '_maxzoom' not in attrs
        ],
        SAME_WRECK_M,
    )


def not_charted_wrecks(items, charted):
    """The point items (wrecks, platforms) not within SAME_WRECK_M of a
    charted one of the same class."""
    near = wreck_positions(charted)
    return [item for item in items if item[0].GetDimension() > 0 or not near(item[0].GetX(), item[0].GetY())]


def layers(directory, bbox_geom, charted):
    """S-57 items per class from the fetched layers, cut to bbox_geom. What
    another source charts in the same class is cut out of an outline
    (seamarks.outlined_in), and a wreck within SAME_WRECK_M of a charted one
    is left out; charted is {class: items}."""
    by_class = {}
    elsewhere = seamarks.outlined_in(charted)
    wrecks = wreck_positions(charted.get('WRECKS', ()))
    near_charted = {layer: charted_near(charted, classes, radius) for layer, (classes, radius) in GIVE_WAY.items()}
    # A spoil ground is listed once for every year it was used.
    seen = set()
    for path in layer_files(directory):
        layer = os.path.splitext(os.path.basename(path))[0]
        convert = CONVERT.get(layer)
        if convert is None:
            continue
        with open(path, encoding='utf-8') as fh:
            features = json.load(fh).get('features', [])
        for feature in features:
            if not feature.get('geometry'):
                continue
            found = convert(feature.get('properties') or {})
            if found is None:
                continue
            objl, attrs = found
            source = ogr.CreateGeometryFromJson(json.dumps(feature['geometry']))
            if layer == 'platforms':
                zone = safety_zone(feature.get('properties') or {}, source)
                if zone is not None:
                    clipped = seamarks.clip(zone[0], bbox_geom)
                    if clipped is not None:
                        clipped = elsewhere('RESARE', clipped)
                    if clipped is not None:
                        ident = f'{SOURCE} {feature.get("id")}{SAFETY_ZONE_IDENT}'
                        by_class.setdefault('RESARE', []).append((clipped, zone[1], ident))
            geom = seamarks.clip(source, bbox_geom)
            if geom is None:
                continue
            if objl == 'WRECKS':
                if wrecks(geom.GetX(), geom.GetY()):
                    continue
            elif layer in near_charted:
                if near_charted[layer](geom):
                    continue
            elif geom.GetDimension() > 0:
                geom = elsewhere(objl, geom)
                if geom is None:
                    continue
            if layer in SPOIL_LAYERS:
                key = (attrs.get('OBJNAM'), bytes(geom.ExportToWkb()))
                if key in seen:
                    continue
                seen.add(key)
            by_class.setdefault(objl, []).append((geom, attrs, f'{SOURCE} {feature.get("id")}'))
    return by_class


def is_safety_zone(item):
    return (item[2] or '').startswith(SOURCE) and item[2].endswith(SAFETY_ZONE_IDENT)


def without_safety_zones(layers):
    """layers less the zones drawn round platforms: those are this build's own
    guess, and an OSM restriction must not give way to them."""
    return {objl: [item for item in items if not is_safety_zone(item)] for objl, items in layers.items()}


def yield_safety_zones(layers, osm_areas):
    """Cut the drawn zones in layers['RESARE'] to the water no OSM restricted
    area among osm_areas covers, so a charted restriction stands as charted."""
    if not osm_areas or 'RESARE' not in layers:
        return
    uncovered = seamarks.outlined_in({'RESARE': osm_areas})
    kept = []
    for item in layers['RESARE']:
        if is_safety_zone(item):
            geom = uncovered('RESARE', item[0])
            if geom is None:
                continue
            item = (geom, *item[1:])
        kept.append(item)
    layers['RESARE'] = kept


def charted_near(charted, classes, radius_m):
    """Whether a point lies within radius_m of an object of one of classes
    among charted ({class: items}), or inside one's outline."""
    points, outlines = [], []
    for objl in classes:
        for geom, _, _ in charted.get(objl, ()):
            if geom.GetDimension() == 2:
                outlines.append(geom)
            centre = geom if geom.GetDimension() == 0 else geom.PointOnSurface()
            if centre is not None and not centre.IsEmpty():
                points.append((centre.GetX(), centre.GetY()))
    near = seamarks.Nearby(points, radius_m)
    return lambda geom: near(geom.GetX(), geom.GetY()) or any(outline.Contains(geom) for outline in outlines)


def give_way_window(bbox, radius=None):
    """bbox grown by radius, the widest give-way radius by default, so
    another source's object just beyond it still counts."""
    minlon, minlat, maxlon, maxlat = bbox
    radius = radius or max(r for _, r in GIVE_WAY.values())
    dlat = radius / seamarks.METRES_PER_DEGREE
    dlon = dlat / max(math.cos(math.radians(max(abs(minlat), abs(maxlat)))), 0.01)
    return minlon - dlon, minlat - dlat, maxlon + dlon, maxlat + dlat


def gives_way_within(tags):
    """How near an EMODnet lighthouse or farm must be to the OSM object with
    these tags to give way to it, or None for an object none gives way to."""
    tagged = 'seamark:type' in tags
    tags = seamarks.as_seamark(tags)
    # An untagged farm or turbine is never among the marks EMODnet gives way to.
    if tags is None or not tagged and (seamarks.AT_SEA in tags or seamarks.TURBINE in tags):
        return None
    if tags.get('seamark:type') == 'marine_farm':
        found = {'MARCUL'}
    else:
        found = {objl for objl, _ in seamarks.objects(tags)}
    radii = [radius for classes, radius in GIVE_WAY.values() if found.intersection(classes)]
    return max(radii) if radii else None


def give_way(layers, marks):
    """Leaves out of layers the EMODnet lighthouses and farms that marks
    (OSM seamarks, {class: items}, read over give_way_window) chart near
    them: OSM's position is the surveyed one, EMODnet's often approximate."""
    for layer, (classes, radius) in GIVE_WAY.items():
        near = charted_near(marks, classes, radius)
        prefix = f'{SOURCE} {layer}.'
        for objl in classes:
            if objl in layers:
                layers[objl] = [
                    item
                    for item in layers[objl]
                    if not (isinstance(item[2], str) and item[2].startswith(prefix) and near(item[0]))
                ]
