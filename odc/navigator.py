"""ProtectedSeas Navigator's verified marine area regulations (CC BY 4.0), for
regions listing `protectedseas-navigator`, read from the regional FlatGeobuf
extracts dirkwa/restricted-areas-data publishes: the areas closing the water
to anchoring, entry, transit or stopping, charted as restricted areas (RESARE)
with those restrictions.

Navigator's `restricted` codes are left out: it gives them to anything with
conditions attached, traffic separation schemes and whole Natura 2000 sites
among them, and charting those buries the chart.
"""

import hashlib
import json
import os
import tempfile

from osgeo import ogr

from odc import shom
from odc.canada_aquaculture import part_id

RELEASES = 'https://github.com/dirkwa/restricted-areas-data/releases'
MANIFEST = f'{RELEASES}/latest/download/manifest.json'
SOURCE = 'ProtectedSeas Navigator (CC BY 4.0)'
PROHIBITED = 'prohibited'
# Navigator activity -> the S-57 restriction (RESTRN) its prohibition is.
# Navigator codes speed `prohibited` as no transit at all.
RESTRN = {'anchoring': 1, 'entry': 7, 'speed': 7, 'stopping': 25}
# What a restriction amounts to besides itself: no entry leaves no stopping,
# no stopping no anchoring, and a prohibition is a restriction too.
IMPLIES = {1: {2}, 7: {25}, 25: {1}}
YEAR_ROUND = 'Year-round'


def closes(codes):
    """Every restriction codes amount to, those they imply included."""
    out = set(codes)
    todo = list(out)
    while todo:
        for implied in IMPLIES.get(todo.pop(), ()):
            if implied not in out:
                out.add(implied)
                todo.append(implied)
    return out


def extracts(manifest, bounds):
    """(url, size, sha256) of the extracts of the manifest's ocean basins reaching bounds."""
    version = manifest['version']
    out = []
    for basin in manifest['regions']:
        for asset in basin['assets']:
            if asset['name'].endswith('.display.fgb') and shom.intersects(asset['bbox'], bounds):
                out.append((f'{RELEASES}/download/{version}/{asset["name"]}', asset['size'], asset['sha256']))
    return out


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def read(path, bounds):
    """The features of one extract whose envelope reaches bounds."""
    out = []
    ds = ogr.Open(path)
    layer = ds.GetLayer()
    layer.SetSpatialFilterRect(*bounds)
    for f in layer:
        geom = f.GetGeometryRef()
        if geom is None:
            continue
        out.append(
            {
                'properties': {key: f.GetField(key) for key in ('siteId', 'name', 'designation', 'season', 'raw')},
                'geometry': json.loads(geom.ExportToJson()),
            }
        )
    return out


def fetch(bounds):
    """The features of the extracts reaching bounds. Each is downloaded whole:
    reading one by range outlives the signed URL GitHub redirects to."""
    manifest = shom.get_json(MANIFEST, timeout=600)
    found = []
    with tempfile.TemporaryDirectory() as tmp:
        for url, size, sha256 in extracts(manifest, bounds):
            path = os.path.join(tmp, os.path.basename(url))
            shom.download(url, path, size)
            if sha256_of(path) != sha256:
                raise RuntimeError(f'{url}: checksum mismatch')
            found += read(path, bounds)
            os.remove(path)
    return found


def restrictions(raw):
    levels = json.loads(raw) if isinstance(raw, str) else raw or {}
    return sorted({code for activity, code in RESTRN.items() if levels.get(activity) == PROHIBITED})


def areas(features):
    out = []
    seen = {}
    for f in features:
        p = f['properties']
        codes = restrictions(p.get('raw'))
        if not codes or not f.get('geometry'):
            continue
        props = {'OBJL': 'RESARE', 'RESTRN': ','.join(str(c) for c in codes)}
        name = (p.get('name') or '').split('\n')[0].strip()
        if name:
            props['OBJNAM'] = name
        season = (p.get('season') or '').strip()
        props['INFORM'] = '; '.join(
            part for part in (p.get('designation'), season if season != YEAR_ROUND else '', SOURCE) if part
        )
        out.append(
            {
                'type': 'Feature',
                'id': part_id(f'navigator-{p["siteId"]}', f['geometry'], seen),
                'properties': props,
                'geometry': f['geometry'],
            }
        )
    return out
