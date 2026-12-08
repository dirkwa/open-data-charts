"""The Great Barrier Reef Marine Park Authority's no-anchoring areas (CC BY
4.0), for regions listing `gbrmpa-no-anchoring`: the fringing reefs of the
Whitsundays and the Brook Islands where the plans of management forbid
anchoring, charted as restricted areas (RESARE, RESTRN 1).
"""

import urllib.parse

from odc import shom
from odc.canada_aquaculture import part_id

SERVICES = 'https://services-ap1.arcgis.com/8gXWSCxaJlFIfiTr/arcgis/rest/services'
# layer URL -> (id prefix, the field naming the area)
LAYERS = {
    f'{SERVICES}/Whitsundays_Plan_of_Management_no_anchoring_areas/FeatureServer/0': (
        'gbrmpa-whitsundays',
        'LOC_NAME_S',
    ),
    f'{SERVICES}/Hinchinbrook_Plan_of_Management_20/FeatureServer/39': ('gbrmpa-hinchinbrook', 'AREA_DESCR'),
}
SOURCE = 'Great Barrier Reef Marine Park Authority, plans of management (CC BY 4.0)'
RESTRN_ANCHORING_PROHIBITED = 1
PAGE = 1000


def url(layer, bounds, offset=0):
    minlon, minlat, maxlon, maxlat = bounds
    query = {
        'where': '1=1',
        'geometry': f'{minlon},{minlat},{maxlon},{maxlat}',
        'geometryType': 'esriGeometryEnvelope',
        'inSR': '4326',
        'spatialRel': 'esriSpatialRelIntersects',
        'outFields': f'OBJECTID,{LAYERS[layer][1]}',
        'outSR': '4326',
        'orderByFields': 'OBJECTID',
        'resultOffset': offset,
        'resultRecordCount': PAGE,
        'f': 'geojson',
    }
    return f'{layer}/query?{urllib.parse.urlencode(query)}'


def fetch(layer, bounds):
    features = []
    offset = 0
    while True:
        page = shom.get_json(url(layer, bounds, offset), timeout=600)
        # ArcGIS answers a failed query with 200 and an error body; raising lets the
        # input mirror restore the last good copy rather than keep an empty layer.
        if 'error' in page:
            raise RuntimeError(f'GBRMPA query failed: {page["error"]}')
        features.extend(page.get('features') or [])
        # ArcGIS may return a short or empty page while more remain, so only its flag ends the paging.
        if not (page.get('exceededTransferLimit') or (page.get('properties') or {}).get('exceededTransferLimit')):
            return {'features': features}
        offset += PAGE


def areas(layer, collection):
    prefix, name_field = LAYERS[layer]
    out = []
    seen = {}
    for f in collection.get('features') or ():
        if not f.get('geometry'):
            continue
        p = f.get('properties') or {}
        props = {'OBJL': 'RESARE', 'RESTRN': str(RESTRN_ANCHORING_PROHIBITED), 'INFORM': SOURCE}
        name = (p.get(name_field) or '').strip()
        if name:
            props['OBJNAM'] = name
        out.append(
            {
                'type': 'Feature',
                'id': part_id(f'{prefix}-{p.get("OBJECTID")}', f['geometry'], seen),
                'properties': props,
                'geometry': f['geometry'],
            }
        )
    return out
