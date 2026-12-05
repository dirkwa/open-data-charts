"""Marine aquaculture sites of Canada's provinces, for regions listing
`canada-aquaculture`, charted as marine farms (MARCUL) with their lease
outlines: Nova Scotia's marine aquaculture leases, New Brunswick's shellfish
sites (Marine Aquaculture Site Mapping Program) and British Columbia's
aquaculture Crown land tenures. Each is open data under its province's Open
Government Licence. Sites still applied for, expired or only reserved are
left out.
"""

import hashlib
import json
import urllib.parse

from odc import shom

NS_URL = 'https://data.novascotia.ca/api/geospatial/h57h-p9mm?method=export&format=GeoJSON'
NB_URL = 'https://gnb.socrata.com/api/geospatial/2wbf-xbqy?method=export&format=GeoJSON'
BC_WFS = 'https://openmaps.gov.bc.ca/geo/pub/wfs'
BC_LAYER = 'pub:WHSE_TANTALIS.TA_CROWN_TENURES_SVW'
BC_PROPERTIES = ('TENURE_SUBPURPOSE', 'TENURE_STAGE', 'TENURE_TYPE', 'TENURE_LOCATION', 'CROWN_LANDS_FILE')
SOURCES = {
    'ns': 'Nova Scotia Marine Aquaculture Leases (Open Government Licence - Nova Scotia)',
    'nb': 'New Brunswick Marine Aquaculture Site Mapping Program, shellfish (Open Government Licence - New Brunswick)',
    'bc': 'British Columbia Crown tenures, aquaculture (Open Government Licence - British Columbia)',
}
CATMFA_SHELLFISH = '2'
CATMFA_FISH = '3'
CATMFA_PLANTS = '4'
NS_ISSUED = 'Issued'
NB_ACTIVE = 'Active'
BC_GRANTED = 'TENURE'
BC_FARM_TYPES = {'LICENCE', 'LEASE'}
BC_CATMFA = {
    'SHELL FISH': (CATMFA_SHELLFISH,),
    'FIN FISH': (CATMFA_FISH,),
    'PLANTS': (CATMFA_PLANTS,),
    'SHELLFISH/PLANTS': (CATMFA_SHELLFISH, CATMFA_PLANTS),
}
NS_CATMFA = {'shellfish': CATMFA_SHELLFISH, 'finfish': CATMFA_FISH, 'marine p': CATMFA_PLANTS}


def bc_url(bounds):
    minlon, minlat, maxlon, maxlat = bounds
    cql = f"TENURE_PURPOSE='AQUACULTURE' AND BBOX(SHAPE,{minlon},{minlat},{maxlon},{maxlat},'EPSG:4326')"
    query = {
        'service': 'WFS',
        'version': '2.0.0',
        'request': 'GetFeature',
        'typeNames': BC_LAYER,
        'outputFormat': 'application/json',
        'srsName': 'EPSG:4326',
        'propertyName': ','.join((*BC_PROPERTIES, 'SHAPE')),
        'CQL_FILTER': cql,
    }
    return f'{BC_WFS}?{urllib.parse.urlencode(query)}'


def farm(source, ident, geometry, categories, name):
    props = {'OBJL': 'MARCUL', 'INFORM': SOURCES[source]}
    if categories:
        props['CATMFA'] = ','.join(sorted(set(categories)))
    if name:
        props['OBJNAM'] = name
    return {'type': 'Feature', 'id': f'{source}-{ident}', 'properties': props, 'geometry': geometry}


def ns_farms(collection):
    for f in collection.get('features') or ():
        p = f.get('properties') or {}
        if not (p.get('sitestatus') or '').startswith(NS_ISSUED) or not f.get('geometry'):
            continue
        kind = (p.get('speciestyp') or '').lower()
        categories = [c for key, c in NS_CATMFA.items() if key in kind]
        yield farm('ns', p.get('license_le'), f['geometry'], categories, p.get('waterbody'))


def nb_farms(collection):
    for f in collection.get('features') or ():
        p = f.get('properties') or {}
        if p.get('authoriz_1') != NB_ACTIVE or not f.get('geometry'):
            continue
        yield farm('nb', p.get('site_numbe'), f['geometry'], [CATMFA_SHELLFISH], p.get('waterbody_'))


def bc_farms(collection):
    for f in collection.get('features') or ():
        p = f.get('properties') or {}
        if p.get('TENURE_STAGE') != BC_GRANTED or p.get('TENURE_TYPE') not in BC_FARM_TYPES or not f.get('geometry'):
            continue
        categories = BC_CATMFA.get(p.get('TENURE_SUBPURPOSE'), ())
        yield farm('bc', p.get('CROWN_LANDS_FILE'), f['geometry'], categories, p.get('TENURE_LOCATION'))


def part_id(lease, geometry, seen):
    """The id of one drawn part of a lease, from its own outline, so parts
    keep their ids whatever else in the register comes or goes."""
    shape = hashlib.sha1(json.dumps(geometry, sort_keys=True).encode()).hexdigest()[:10]
    ident = f'{lease}.{shape}'
    seen[ident] = seen.get(ident, -1) + 1
    return ident if not seen[ident] else f'{ident}.{seen[ident]}'


def farms(ns, nb, bc, bounds):
    """MARCUL features of the three provinces' collections reaching bounds,
    each part of a lease with an id of its own."""
    out = []
    seen = {}
    for f in (*ns_farms(ns), *nb_farms(nb), *bc_farms(bc)):
        if shom.intersects(shom.bbox_of(f['geometry']), bounds):
            out.append({**f, 'id': part_id(f['id'], f['geometry'], seen)})
    return out
