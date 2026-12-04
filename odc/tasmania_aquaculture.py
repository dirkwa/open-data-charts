"""Tasmania's marine farm leases (the LIST, State of Tasmania, CC BY 3.0
AU), for regions listing `tasmania-aquaculture`: the salmon pens and
shellfish lines of the Derwent, the D'Entrecasteaux Channel, Macquarie
Harbour and the east coast, charted as farm outlines (MARCUL). The lease
says what may be farmed only in its schedule, so no category is given.
"""

import urllib.parse

from odc import shom

LAYER = 'https://services.thelist.tas.gov.au/arcgis/rest/services/Public/CadastreAndAdministrative/MapServer/19'
SOURCE = 'Tasmania Marine Farm Leases, the LIST (c) State of Tasmania (CC BY 3.0 AU)'
PAGE = 1000


def url(bounds, offset=0):
    minlon, minlat, maxlon, maxlat = bounds
    query = {
        'where': '1=1',
        'geometry': f'{minlon},{minlat},{maxlon},{maxlat}',
        'geometryType': 'esriGeometryEnvelope',
        'inSR': '4326',
        'spatialRel': 'esriSpatialRelIntersects',
        'outFields': 'M_LEASE_NO,LOCALITY',
        'outSR': '4326',
        'orderByFields': 'OBJECTID',
        'resultOffset': offset,
        'resultRecordCount': PAGE,
        'f': 'geojson',
    }
    return f'{LAYER}/query?{urllib.parse.urlencode(query)}'


def fetch(bounds):
    features = []
    while True:
        batch = shom.get_json(url(bounds, len(features)), timeout=600).get('features') or []
        features.extend(batch)
        if len(batch) < PAGE:
            return {'features': features}


def farms(collection):
    out = []
    parts = {}
    for f in collection.get('features') or ():
        p = f.get('properties') or {}
        if not f.get('geometry'):
            continue
        props = {'OBJL': 'MARCUL', 'INFORM': SOURCE}
        if p.get('LOCALITY'):
            props['OBJNAM'] = p['LOCALITY']
        lease = f'tas-{p.get("M_LEASE_NO")}'
        part = parts[lease] = parts.get(lease, -1) + 1
        out.append(
            {
                'type': 'Feature',
                'id': f'{lease}.{part}',
                'properties': props,
                'geometry': f['geometry'],
            }
        )
    return out
