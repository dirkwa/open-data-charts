"""Tasmania's marine farm leases (the LIST, State of Tasmania, CC BY 3.0
AU), for regions listing `tasmania-aquaculture`: the salmon pens and
shellfish lines of the Derwent, the D'Entrecasteaux Channel, Macquarie
Harbour and the east coast, charted as farm outlines (MARCUL). The lease
says what may be farmed only in its schedule, so no category is given.
"""

import urllib.parse

from odc import shom
from odc.canada_aquaculture import part_id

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
    offset = 0
    while True:
        page = shom.get_json(url(bounds, offset), timeout=600)
        # The LIST answers a failed query with 200 and an error body; raising lets the
        # input mirror restore the last good copy rather than keep an empty layer.
        if 'error' in page:
            raise RuntimeError(f'LIST query failed: {page["error"]}')
        features.extend(page.get('features') or [])
        # ArcGIS may return a short or empty page while more remain, so only its flag ends the paging.
        if not (page.get('exceededTransferLimit') or (page.get('properties') or {}).get('exceededTransferLimit')):
            return {'features': features}
        offset += PAGE


def farms(collection):
    out = []
    seen = {}
    for f in collection.get('features') or ():
        p = f.get('properties') or {}
        if not f.get('geometry'):
            continue
        props = {'OBJL': 'MARCUL', 'INFORM': SOURCE}
        if p.get('LOCALITY'):
            props['OBJNAM'] = p['LOCALITY']
        out.append(
            {
                'type': 'Feature',
                'id': part_id(f'tas-{p.get("M_LEASE_NO")}', f['geometry'], seen),
                'properties': props,
                'geometry': f['geometry'],
            }
        )
    return out
