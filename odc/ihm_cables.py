"""Submarine cables and cable areas from the Instituto Hidrográfico de la
Marina's ENCs (CC BY 4.0), through its WFS, for regions listing
`ihm-cables`.

The service gives each usage band's cables (general to harbour), and the
ENC catalogue the cells of each band. A band's cables show from its zoom
and give way to a larger-scale band where that band has cells, as on a
plotter switching charts (odc.chart.zoom_parts). Where IHM has cells,
EMODnet's and OpenSeaMap's cables give way to its (`cut`).

Its GML answers leave the areas' geometry out, so the layers are read as
CSV with WKT (WGS84, longitude first).
"""

import csv
import io
import json
import re
import urllib.parse

from osgeo import ogr

from odc import chart, seamarks, shom

CABLES_WFS = 'https://ideihm.covam.es/wfs/cablesENC'
CATALOGUE_WFS = 'https://ideihm.covam.es/wfs/catalogoENC'
# Usage bands with cables: general, coastal, approach, harbour.
BANDS = (2, 3, 4, 5)
CABLE_LAYERS = {'CBLSUB': 'ms:CBLSUB_P{band}', 'CBLARE': 'ms:CBLARE_P{band}'}
CELL_LAYERS = {2: 'ms:Arrumbamiento.2', 3: 'ms:Costeras.3', 4: 'ms:Aproches.4', 5: 'ms:Portulanos.5'}
COVERAGE = 'M_COVR'
PAGE = 1000
# A harbour's cable area runs to hundreds of thousands of WKT characters.
MAX_FIELD = 64 * 1024 * 1024
SOURCE = 'IHM ENC'
MATCHED = re.compile(r'numberMatched="(\d+)"')
ATTRIBUTION = (
    'Cables submarinos IHM CC BY 4.0 ideihm.covam.es: submarine cables and cable areas of the ENCs of the '
    'Instituto Hidrográfico de la Marina, https://ideihm.covam.es/wfs/cablesENC, and Catálogo ENC IHM CC BY '
    '4.0 ideihm.covam.es: ENC cell limits, https://ideihm.covam.es/wfs/catalogoENC '
    '(https://creativecommons.org/licenses/by/4.0/); modified: each band shown at its zooms'
)


def wfs_query(url, layer, **params):
    query = {'service': 'WFS', 'version': '2.0.0', 'request': 'GetFeature', 'typeNames': layer, **params}
    with shom.get(f'{url}?{urllib.parse.urlencode(query)}', timeout=300) as response:
        return response.read().decode('utf-8')


def get_page(url, layer, start):
    return wfs_query(url, layer, outputFormat='text/csv', count=PAGE, startIndex=start)


def get_matched(url, layer):
    """How many features the layer has, as the service counts them."""
    answer = wfs_query(url, layer, resultType='hits')
    found = MATCHED.search(answer)
    if found is None:
        raise RuntimeError(f'IHM {layer}: no feature count: {answer[:200]!r}')
    return int(found.group(1))


def rows(url, layer, get=get_page, matched=get_matched):
    """A layer's rows as {field: text}, each with its WKT parsed into 'geom'."""
    csv.field_size_limit(MAX_FIELD)
    out = []
    while True:
        text = get(url, layer, len(out))
        # An ExceptionReport or an answer cut short still comes as 200.
        if not text.startswith('WKT'):
            raise RuntimeError(f'IHM {layer} from {len(out)}: not CSV: {text[:200]!r}')
        try:
            page = list(csv.DictReader(io.StringIO(text), strict=True))
        except csv.Error as error:
            raise RuntimeError(f'IHM {layer} from {len(out)}: {error}') from error
        for row in page:
            # DictReader fills a row cut short with None and keeps extra fields under None.
            if None in row or None in row.values():
                raise RuntimeError(f'IHM {layer} from {len(out)}: a row of the wrong width: {row}')
            geom = ogr.CreateGeometryFromWkt(row['WKT'])
            if geom is None:
                raise RuntimeError(f'IHM {layer} from {len(out)}: geometry cut short: {row["WKT"][-80:]!r}')
            out.append({**row, 'geom': geom})
        if len(page) < PAGE:
            break
    # An answer cut between two rows still parses: only the count tells.
    expected = matched(url, layer)
    if len(out) != expected:
        raise RuntimeError(f'IHM {layer}: {len(out)} rows of {expected}')
    return out


def box(bounds):
    return ogr.CreateGeometryFromWkt('POLYGON (({0} {1}, {2} {1}, {2} {3}, {0} {3}, {0} {1}))'.format(*bounds))


def feature(ident, geom, properties):
    return {
        'type': 'Feature',
        'id': ident,
        'geometry': json.loads(geom.ExportToJson()),
        'properties': properties,
    }


def identifier(row, key):
    if not row[key]:
        raise RuntimeError(f'IHM: a feature without its {key}: {row["WKT"][:80]!r}')
    return row[key]


def features(bounds, get=get_page, matched=get_matched):
    """GeoJSON features with OBJL and BAND of the cables, cable areas and
    ENC cells (M_COVR) meeting bounds (minlon, minlat, maxlon, maxlat)."""
    window = box(bounds)
    out = []
    for band in BANDS:
        found = [
            (objl, f'{SOURCE} {objl}_P{band}.{identifier(row, "ID")}', row['geom'])
            for objl, layer in CABLE_LAYERS.items()
            for row in rows(CABLES_WFS, layer.format(band=band), get, matched)
        ]
        found += [
            (COVERAGE, f'{SOURCE} {identifier(row, "numero")}', row['geom'])
            for row in rows(CATALOGUE_WFS, CELL_LAYERS[band], get, matched)
        ]
        for objl, ident, geom in found:
            if not geom.IsEmpty() and geom.Intersects(window):
                out.append(feature(ident, geom, {'OBJL': objl, 'BAND': band}))
    return out


def cells(found):
    """Per chart band index (odc.chart.BAND_MINZOOM), the area IHM's cells
    of that band cover, or None; found is {class: items} of the regions'
    file cut to the build box."""
    parts = [ogr.Geometry(ogr.wkbGeometryCollection) for _ in chart.BAND_MINZOOM]
    for geom, attrs, _ in found.get(COVERAGE, ()):
        for part in chart.polygons(geom):
            parts[attrs['BAND'] - 1].AddGeometry(part)
    return [collection.UnaryUnion() if collection.GetGeometryCount() else None for collection in parts]


def layers(found):
    """The cables and cable areas of found, each band's at its zooms, and
    the area IHM's cells cover (None where none)."""
    areas = cells(found)
    out = {}
    for objl in CABLE_LAYERS:
        for geom, attrs, ident in found.get(objl, ()):
            index = attrs['BAND'] - 1
            for part, maxzoom in chart.zoom_parts(geom, index, areas):
                part = seamarks.parts_of_dimension(part, geom.GetDimension())
                if part is None:
                    continue
                minzoom = chart.BAND_MINZOOM[index]
                zooms = {'_minzoom': minzoom} if minzoom > chart.BAND_MINZOOM[0] else {}
                if maxzoom is not None:
                    zooms['_maxzoom'] = maxzoom
                out.setdefault(objl, []).append((part, {'INFORM': SOURCE, **zooms}, ident))
    covered = [area for area in areas if area is not None]
    if not covered:
        return out, None
    union = covered[0]
    for area in covered[1:]:
        union = union.Union(area)
    return out, union


def cut(items, covered):
    """Another source's cables or cable areas without their parts inside
    covered, where IHM's stand instead."""
    if covered is None:
        return items
    out = []
    for item in items:
        geom = item[0]
        if not geom.Intersects(covered):
            out.append(item)
            continue
        part = seamarks.parts_of_dimension(geom.Difference(covered), geom.GetDimension())
        if part is not None:
            out.append((part, *item[1:]))
    return out
