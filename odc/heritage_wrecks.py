"""Shipwrecks from the Finnish Heritage Agency's register of protected
cultural heritage sites (Museovirasto, CC BY 4.0), for regions listing
`museovirasto-wrecks`: the wrecks among its ancient monuments and other
heritage sites under water, sea and lakes, as wreck points (WRECKS)
without a depth, since the register gives none. Most are old wooden hulls on the bottom;
the register is the only open list of them, and an anchor fouls one as
readily as a modern wreck.
"""

import re
import urllib.parse

from odc import shom

WFS = 'https://geoserver.museovirasto.fi/geoserver/rajapinta_suojellut/wfs'
LAYERS = ('rajapinta_suojellut:muinaisjaannos_piste', 'rajapinta_suojellut:muu_kulttuuriperintokohde_piste')
WRECK_TYPE = 'alusten hylyt'
PROPERTIES = ('mjtunnus', 'kohdenimi', 'alatyyppi', 'vedenalainen', 'paikannustarkkuus', 'Shape')
UNDERWATER = 'k'
SOURCE = 'Finnish Heritage Agency, register of cultural heritage sites (CC BY 4.0)'
# 'Tarkka (< 10 m)', 'Ohjeellinen (10 - 100 m)': the metres in brackets;
# the coarsest class is written bare, '> 1000m'.
ACCURACY = re.compile(r'\(([^)]*m)\)|^\s*(>\s*\d+\s*m)\s*$')
# The register's subtype -> what a chart says of the hull.
MATERIAL = {'hylyt (puu)': 'wooden', 'hylyt (metalli)': 'metal'}


def url(layer, bounds):
    minlon, minlat, maxlon, maxlat = bounds
    query = {
        'service': 'WFS',
        'version': '2.0.0',
        'request': 'GetFeature',
        'typeNames': layer,
        'outputFormat': 'application/json',
        'srsName': 'EPSG:4326',
        'propertyName': ','.join(PROPERTIES),
        'CQL_FILTER': f"tyyppi='{WRECK_TYPE}' AND BBOX(Shape,{minlon},{minlat},{maxlon},{maxlat},'EPSG:4326')",
    }
    return f'{WFS}?{urllib.parse.urlencode(query)}'


def wrecks(collections, bounds):
    """WRECKS features of the register's answers within bounds, one per site."""
    out = {}
    for collection in collections:
        for f in collection.get('features') or ():
            p = f.get('properties') or {}
            geom = f.get('geometry')
            if not geom or geom.get('type') != 'Point' or (p.get('vedenalainen') or '').lower() != UNDERWATER:
                continue
            lon, lat = geom['coordinates'][:2]
            if not shom.intersects((lon, lat, lon, lat), bounds):
                continue
            notes = [SOURCE, 'depth unknown']
            if MATERIAL.get(p.get('alatyyppi')):
                notes.insert(1, f'{MATERIAL[p["alatyyppi"]]} hull')
            accuracy = ACCURACY.search(p.get('paikannustarkkuus') or '')
            if accuracy:
                notes.append(f'position accuracy {(accuracy.group(1) or accuracy.group(2)).strip()}')
            props = {'OBJL': 'WRECKS', 'INFORM': '; '.join(notes)}
            if (p.get('kohdenimi') or '').strip():
                props['OBJNAM'] = p['kohdenimi'].strip()
            ident = f'museovirasto-{p.get("mjtunnus")}'
            out.setdefault(ident, {'type': 'Feature', 'id': ident, 'properties': props, 'geometry': geom})
    return list(out.values())
