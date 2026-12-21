"""The Instituto Hidrográfico de la Marina's List of Lights (Libro de Faros,
CC BY 4.0), through its WFS, as S-57 LIGHTS for regions listing
`ihm-lights`: one per sector, with the character, colour, range and
elevation the list gives. A light the list marks as out of service is
left out.

The WFS answers in GML only (WGS84, longitude first) and pages with
STARTINDEX.
"""

import html
import math
import re
import urllib.parse
from xml.etree import ElementTree

from odc import seamarks, shom

WFS = 'https://ideihm.covam.es/wfs/lucesIHM'
LAYER = 'ms:LUCES'
PAGE = 2000
SOURCE = 'IHM Libro de Faros'
ATTRIBUTION = (
    'Faros IHM CC BY 4.0 ideihm.covam.es: Libro de Faros y Señales de Niebla, Instituto Hidrográfico de la '
    'Marina, https://ideihm.covam.es/wfs/lucesIHM (https://creativecommons.org/licenses/by/4.0/); modified: '
    'characters and sectors read into S-57 lights, lights out of service left out'
)
# An OSM light this near one of the list's is that light: harbour lights
# stand further apart than OSM's positions stray from the list's.
SAME_LIGHT_M = 100.0

MEMBER = re.compile(r'<wfs:member>(.*?)</wfs:member>', re.DOTALL)
POS = re.compile(r'<gml:pos>\s*([-\d.]+)\s+([-\d.]+)\s*</gml:pos>')
FIELD = re.compile(r'<ms:(\w+)>([^<]*)</ms:\1>')

COLOURS = {'W': 1, 'R': 3, 'G': 4, 'Bu': 5, 'Y': 6, 'Vi': 10, 'Or': 11}
COLOUR = re.compile(r'Bu|Vi|Or|W|R|G|Y')
CHARACTER = re.compile(
    r'^(?P<multiple>\d+)?(?P<dir>Dir)?(?P<aero>Aero)?(?P<al>Al)?'
    r'(?P<chr>LFl|Fl|F|Iso|Oc|Mo|VQ|UQ|Q)?(?:\((?P<group>[^)]*)\))?'
    r'(?P<colours>(?:Bu|Vi|Or|W|R|G|Y)*)(?:\+(?P<long>LFl|Fl))?'
    r'(?:\s+(?P<period>\d+(?:\.\d+)?)\s*s)?'
)
BEARING = re.compile(r'^(\d+(?:\.\d+)?)º$')
VISIBLE = re.compile(r'^Vis\s+(\d+(?:\.\d+)?)º\s*-\s*(\d+(?:\.\d+)?)º')
RANGE = re.compile(r'(Bu|Vi|Or|W|R|G|Y)?(\d+(?:\.\d+)?)')
OUT_OF_SERVICE = ('apagada', 'retirada', 'desaparecida', 'abandonada', 'fuera', 'destruida', 'hundida')
CATLIT_DIRECTIONAL = 1
CATLIT_AERO = 5
# Not an S-57 class: where the list has a light out of service, which no
# OSM light there stands in for either.
GONE = 'GONE'


def get_page(start):
    params = {
        'service': 'WFS',
        'version': '2.0.0',
        'request': 'GetFeature',
        'typeNames': LAYER,
        'count': PAGE,
        'startIndex': start,
    }
    with shom.get(f'{WFS}?{urllib.parse.urlencode(params)}', timeout=300) as response:
        return response.read().decode('utf-8')


def is_collection(gml):
    try:
        root = ElementTree.fromstring(gml)
    except ElementTree.ParseError:
        return False
    return root.tag == '{http://www.opengis.net/wfs/2.0}FeatureCollection'


def records(get=get_page):
    """The list's entries as {field: text} with 'lon' and 'lat'."""
    out = []
    served = 0
    while True:
        gml = get(served)
        # An answer cut short or an ExceptionReport still comes as 200.
        if not is_collection(gml):
            raise RuntimeError(f'IHM lights from {served}: not a complete feature collection: {gml[:200]!r}')
        members = MEMBER.findall(gml)
        served += len(members)
        for member in members:
            pos = POS.search(member)
            if pos:
                fields = {key: html.unescape(value) for key, value in FIELD.findall(member)}
                out.append({**fields, 'lon': float(pos.group(1)), 'lat': float(pos.group(2))})
        if len(members) < PAGE:
            return out


def colours(text):
    """S-57 COLOUR ('1,3') from 'WR'; None for none."""
    return ','.join(str(COLOURS[c]) for c in COLOUR.findall(text or '')) or None


def litchr(character, alternating=False, long_flash=None):
    name = f'{character}+{long_flash}' if long_flash else character
    if alternating:
        name = f'Al.{name}' if f'Al.{name}' in seamarks.LITCHR else 'Al'
    return seamarks.LITCHR.get(name)


def ranges(text):
    """(range for any colour, {colour code: range}) in nautical miles."""
    by_colour, plain = {}, None
    for colour, value in RANGE.findall(text or ''):
        if colour:
            by_colour[COLOURS[colour]] = seamarks.number(value)
        else:
            plain = seamarks.number(value)
    if plain is None and by_colour:
        plain = max(by_colour.values())
    return plain, by_colour


def number(text):
    return seamarks.number(text) if re.fullmatch(r'\s*\d+(?:\.\d+)?\s*', text or '') else None


def sectors(text):
    """[(start, end, token)] from '152.5º G 154.5º W 156.5º', or one
    (start, end, None) from 'Vis 072º-340º (268º)'; [] for none."""
    text = (text or '').strip()
    visible = VISIBLE.match(text)
    if visible:
        return [(float(visible.group(1)), float(visible.group(2)), None)]
    tokens = text.split()
    if len(tokens) < 3 or not BEARING.match(tokens[0]):
        return []
    out = []
    for i in range(0, len(tokens) - 2, 2):
        start, token, end = BEARING.match(tokens[i]), tokens[i + 1], BEARING.match(tokens[i + 2])
        if not start or not end:
            return []
        out.append((float(start.group(1)), float(end.group(1)), token))
    return out


def out_of_service(record):
    return (record.get('temporal') or '').strip().lower().startswith(OUT_OF_SERVICE)


def lights(record):
    """The S-57 LIGHTS attributes for one entry of the list, one per sector;
    [] for a fog signal, an entry without a character or one out of service."""
    if out_of_service(record):
        return []
    match = CHARACTER.match((record.get('aparpe') or '').strip())
    if not match or not (match.group('chr') or match.group('dir')):
        return []
    base = {}
    category = [CATLIT_DIRECTIONAL] if match.group('dir') else []
    category += [CATLIT_AERO] if match.group('aero') else []
    seamarks.put(base, 'CATLIT', ','.join(str(c) for c in category) or None)
    group = match.group('group')
    seamarks.put(base, 'SIGGRP', f'({group})' if group else None)
    seamarks.put(base, 'SIGPER', number(match.group('period')))
    seamarks.put(base, 'MLTYLT', int(match.group('multiple')) if match.group('multiple') else None)
    seamarks.put(base, 'HEIGHT', number(record.get('elevacion')))
    seamarks.put(base, 'OBJNAM', ' '.join(filter(None, (record.get('c1'), record.get('c2')))) or None)
    character = match.group('chr') and litchr(match.group('chr'), bool(match.group('al')), match.group('long'))
    plain_range, colour_range = ranges(record.get('alcance'))
    own_colours = colours(match.group('colours'))
    out = []
    for start, end, token in sectors(record.get('sectores')) or [(None, None, None)]:
        attrs = dict(base)
        if token is None:
            sector_colours, sector_character = own_colours, character
        elif token == 'Obscd':
            continue
        else:
            part = CHARACTER.match(token)
            sector_colours = colours(part.group('colours')) if part else []
            sector_character = character
            if part and part.group('chr'):
                sector_character = litchr(part.group('chr'), bool(part.group('al')), part.group('long'))
                if part.group('group'):
                    attrs['SIGGRP'] = f'({part.group("group")})'
            elif part and part.group('al'):
                sector_character = litchr(match.group('chr') or 'F', True)
        if not sector_colours:
            continue
        seamarks.put(attrs, 'LITCHR', sector_character)
        seamarks.put(attrs, 'COLOUR', sector_colours)
        reach = [colour_range[int(c)] for c in sector_colours.split(',') if int(c) in colour_range]
        seamarks.put(attrs, 'VALNMR', min(reach) if reach else plain_range)
        if start is not None:
            attrs['SECTR1'], attrs['SECTR2'] = seamarks.number(str(start)), seamarks.number(str(end))
        out.append(attrs)
    return out


def features(records_, bounds):
    """GeoJSON features (OBJL in the properties) of the lights in bounds,
    and a GONE point where the list marks a light out of service."""
    minlon, minlat, maxlon, maxlat = bounds
    out = []
    for record in records_:
        lon, lat = record['lon'], record['lat']
        if not (minlon <= lon <= maxlon and minlat <= lat <= maxlat):
            continue
        if out_of_service(record):
            out.append(
                {
                    'type': 'Feature',
                    'id': f'{SOURCE} {record.get("numnac", "")}',
                    'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
                    'properties': {'OBJL': GONE},
                }
            )
            continue
        for n, attrs in enumerate(lights(record)):
            out.append(
                {
                    'type': 'Feature',
                    'id': f'{SOURCE} {record.get("numnac", "")}.{n}',
                    'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
                    'properties': {'OBJL': 'LIGHTS', **attrs, 'INFORM': SOURCE},
                }
            )
    return out


def not_listed(items, listed):
    """The OSM LIGHTS items with no light of the list, in service or not,
    within SAME_LIGHT_M."""
    near = seamarks.Nearby([(g.GetX(), g.GetY()) for g, _, _ in listed], SAME_LIGHT_M)
    return [item for item in items if not near(item[0].GetX(), item[0].GetY())]


def window(bbox):
    """bbox grown by SAME_LIGHT_M, so a listed light just beyond it still counts."""
    minlon, minlat, maxlon, maxlat = bbox
    dlat = SAME_LIGHT_M / seamarks.METRES_PER_DEGREE
    dlon = dlat / max(math.cos(math.radians(max(abs(minlat), abs(maxlat)))), 0.01)
    return minlon - dlon, minlat - dlat, maxlon + dlon, maxlat + dlat
