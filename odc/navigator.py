"""ProtectedSeas Navigator's verified marine area regulations (CC BY 4.0), for
regions listing `protectedseas-navigator`, read from the regional FlatGeobuf
extracts dirkwa/restricted-areas-data publishes: the areas closing the water
to anchoring, entry, transit or stopping, charted as restricted areas (RESARE)
with those restrictions, and every site with its regulations for the S-122
marine protected areas (odc.s122).

Navigator's `restricted` codes are left out, except for anchoring: it gives
them to anything with conditions attached, traffic separation schemes and whole
Natura 2000 sites among them, and charting those buries the chart. An area
where anchoring is only restricted is charted from RESTRICTED_MINZOOM, with the
sentence of its regulations that names anchoring, so that a boat the condition
applies to (masted vessels, outside designated anchorages) is warned and others
can read that it does not.
"""

import hashlib
import json
import os
import re
import tempfile

from osgeo import ogr

from odc import shom
from odc.canada_aquaculture import part_id

RELEASES = 'https://github.com/dirkwa/restricted-areas-data/releases'
MANIFEST = f'{RELEASES}/latest/download/manifest.json'
SOURCE = 'ProtectedSeas Navigator (CC BY 4.0)'
PROHIBITED = 'prohibited'
RESTRICTED = 'restricted'
ANCHORING_RESTRICTED = 2
# Thousands of areas restrict anchoring on conditions most boats never meet;
# drawn on the overview they would cover the coast.
RESTRICTED_MINZOOM = 12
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


# The extract's fields a site carries into the chart and S-122; JSON fields stay text.
FIELDS = (
    'siteId',
    'name',
    'designation',
    'season',
    'raw',
    'authority',
    'iucnCat',
    'summary',
    'sourceUrls',
    'categoryId',
)
# Navigator's categories S-122 is for: marine protected areas, other effective area-based
# conservation measures and locally managed marine areas. Fisheries, vessel and reporting
# areas are not protected areas (ProtectedSeas' own S-122 encoding keeps them out too).
S122_CATEGORIES = {1, 2, 12}


def read(path, bounds):
    """The features of one extract whose envelope reaches bounds."""
    out = []
    ds = ogr.Open(path)
    layer = ds.GetLayer()
    layer.SetSpatialFilterRect(*bounds)
    defn = layer.GetLayerDefn()
    fields = [key for key in FIELDS if defn.GetFieldIndex(key) >= 0]
    for f in layer:
        geom = f.GetGeometryRef()
        if geom is None:
            continue
        out.append(
            {
                'properties': {key: f.GetField(key) for key in fields},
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
    codes = {code for activity, code in RESTRN.items() if levels.get(activity) == PROHIBITED}
    if levels.get('anchoring') == RESTRICTED and ANCHORING_RESTRICTED not in closes(codes):
        codes.add(ANCHORING_RESTRICTED)
    return sorted(codes)


ANCHOR = re.compile(r'\banchor', re.IGNORECASE)
# A rule's exceptions often follow a semicolon, so only a full stop ends it.
SENTENCE_END = re.compile(r'(?<=\.)\s+|\n+')
MAX_RULE = 240


def anchoring_rule(summary):
    """The first sentence of a site's regulations that names anchoring, if any."""
    for sentence in SENTENCE_END.split(summary or ''):
        sentence = sentence.strip(' -\t')
        if ANCHOR.search(sentence):
            return sentence if len(sentence) <= MAX_RULE else sentence[: MAX_RULE - 1].rstrip() + '…'
    return None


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
        only_restricted = codes == [ANCHORING_RESTRICTED]
        rule = anchoring_rule(p.get('summary')) if only_restricted else None
        props['INFORM'] = '; '.join(
            part for part in (p.get('designation'), season if season != YEAR_ROUND else '', rule, SOURCE) if part
        )
        if only_restricted:
            props['_minzoom'] = RESTRICTED_MINZOOM
        out.append(
            {
                'type': 'Feature',
                'id': part_id(f'navigator-{p["siteId"]}', f['geometry'], seen),
                'properties': props,
                'geometry': f['geometry'],
            }
        )
    return out


def parsed(value, default):
    """A JSON field as the extract stores it (text), or already parsed."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return default if value is None else value


def text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def category(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def sites(features):
    """Every protected area component with its regulations, for odc.s122: the site's
    name, designation, managing authority, IUCN category, the level
    of each coded activity (raw), its summary and source links."""
    out = []
    seen = {}
    for f in features:
        p = f['properties']
        if not f.get('geometry') or not p.get('siteId'):
            continue
        if category(p.get('categoryId')) not in S122_CATEGORIES:
            continue
        props = {'siteId': str(p['siteId'])}
        for key in ('name', 'designation', 'authority', 'iucnCat', 'summary', 'season'):
            value = text(p.get(key))
            if value:
                props[key] = value
        props['raw'] = parsed(p.get('raw'), {})
        urls = [u for u in parsed(p.get('sourceUrls'), []) if isinstance(u, str) and u.strip()]
        if urls:
            props['sourceUrls'] = urls
        out.append(
            {
                'type': 'Feature',
                'id': part_id(f'navigator-{p["siteId"]}', f['geometry'], seen),
                'properties': props,
                'geometry': f['geometry'],
            }
        )
    return out
