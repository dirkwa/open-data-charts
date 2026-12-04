"""The Finnish Transport Infrastructure Agency's fairway register (Väylävirasto,
CC BY 4.0) as S-57 objects: its navigation lines, leading lines, restriction
areas, bridge clearances, canals and aids to navigation with their lights.

The FTIA swept-area layer is odc.sources' own (`ftia_square`); this module
reads the rest of the register for a region, whole, and maps it. The mapping
is pure: odc.sources fetches the layers and cuts the objects into the chart
squares (odc.chart).

Lines, leading lines, restrictions and clearances are a contract shared with
signalk-underkeel, which reads the same layers through its own WFS client for
boats without these charts: tests/data/ftia-contract.json holds input layers
and the S-57 objects both must make of them, and the same file is a fixture
there. A change to that mapping changes both, or the two charts disagree on a
bridge's clearance.

Only the attributes the charts use are kept. Every layer carries its export
time (`irrotus_pvm`), which changes every day and would rebuild every unit.
"""

import bisect
import itertools
import math
import re

WFS = 'https://avoinapi.vaylapilvi.fi/vaylatiedot/ows'

# (type name, the key it is paged by) of each layer read.
LAYERS = {
    'register': ('vesivaylatiedot:vaylat_uusi', 'jnro'),
    'lines': ('vesivaylatiedot:navigointilinjat_uusi', 'navigointilinjaid'),
    'leading': ('vesivaylatiedot:taululinjat_uusi', 'taululinjaid'),
    'restrictions': ('vesivaylatiedot:rajoitusalue_a_uusi', 'id'),
    'signs': ('vesivaylatiedot:vesiliikennemerkit_uusi', 'id'),
    'bridges': ('taitorakenteet:silta', 'id'),
    'opening': ('vesivaylatiedot:sulkukanavat_avattavat_sillat', 'id'),
    'locks': ('vesivaylatiedot:sulkukanavat_sulut', 'id'),
    'aids': ('vesivaylatiedot:turvalaitteet_uusi', 'id'),
    'daymarks': ('vesivaylatiedot:paivatunnukset_uusi', 'id'),
    'lights': ('vesivaylatiedot:loistot_uusi', 'id'),
    'sectors': ('vesivaylatiedot:valosektorit_uusi', 'id'),
    'racons': ('vesivaylatiedot:tutkamajakat_uusi', 'id'),
}
# The register is read whole: a line names its fairways by number only.
# Read whole, not over a region: the register, and what makes a bridge, since
# clearances group into bridges in their order (bridges_of) and a region that
# read only some of them could group its border's differently from its
# neighbour.
NATIONWIDE = {'register', 'signs', 'bridges', 'opening'}
# Which layers each source of a region needs. Clearances are placed on the lines.
NEEDS = {
    'ftia-lines': ('register', 'lines', 'leading'),
    'ftia-restrictions': ('restrictions',),
    'ftia-clearances': ('lines', 'signs', 'bridges', 'opening', 'locks'),
    'ftia-aids': ('aids', 'daymarks', 'lights', 'sectors', 'racons'),
}
METRES_PER_DEGREE = 111320.0
TWO_WAY = 4
ON_FIXED_MARKS = 1
NOT_ON_FIXED_MARKS = 2
LEADING_LINE = 3
MANDATORY_CURVE = 3
# The FTIA's fairway classes (vaylaluokkakoodi): VL1-VL3 for shipping and
# work boats, VL4-VL6 the boating routes.
CLASSES = {
    1: 'main commercial fairway',
    2: 'commercial fairway',
    3: 'shallow commercial fairway',
    4: 'main boating route',
    5: 'local boating route',
    6: 'boat route',
}
LIST = re.compile(r'\\n|\n|,')
LINE_ID = re.compile(r'navigointilinjaid=(\d+)')
FAIRWAY_NAME = re.compile(r'^\[\s*\d+\s*:\s*(.*?)\]')

# Restriction codes (rajoitustyypit): what each says, and its S-57 RESTRN.
# Motor power prohibited lets a boat sail or row through: entry restricted,
# never prohibited. Speed restricted (27) is S-57 3.1 Supplement 3's.
RESTRICTIONS = {
    1: ('speed limit', 27),
    2: ('no wake', 13),
    3: ('windsurfing prohibited', None),
    4: ('personal watercraft prohibited', None),
    5: ('motor-powered vessels prohibited', 8),
    6: ('anchoring prohibited', 1),
    7: ('parking prohibited', None),
    12: ('water skiing prohibited', None),
    13: ('engine power limited', None),
}
SPEED_LIMIT = 1
KNOTS_PER_KMH = 1 / 1.852
PERIOD = re.compile(r'(\d{1,2})\.(\d{1,2})\.?\s*[-–]\s*(\d{1,2})\.(\d{1,2})\.')

# A waterway sign of this kind gives the vertical clearance under a bridge or
# cable, in metres: at 217 of the 244 register bridges with one within 300 m
# it states the register's own clearance, and a lower one at the rest.
CLEARANCE_SIGN = 15
# The register's bridges in use over water or carrying a railway (its uses,
# `kayttotarkoitukset_nimi`, one or several): a clearance sign's own name is
# often its fairway's, and such a bridge near it names it.
NAMING_USES = ('Vesistösilta', 'Raittisilta', 'Ratasilta')
IN_USE = 'kaytossa'
# A sign this close to such a bridge's point (the register gives its middle)
# is under it. Farther, a city's footbridge beside the fairway is as near as
# the far span of a long bridge.
NAME_REACH_M = 300.0
# The nationwide layers read only where they state a clearance or may name
# one: the code still reads each value.
FILTERS = {
    'signs': f'vlmlajityyppi={CLEARANCE_SIGN}',
    'bridges': "alittav_vayla_korkraj_vesiv <> '' OR (tila = '"
    + IN_USE
    + "' AND ("
    + ' OR '.join(f"kayttotarkoitukset_nimi LIKE '%{use}%'" for use in NAMING_USES)
    + '))',
}
FAIRWAY_NAME = re.compile(r'^\[\d+:\s*(.*?)\]\(')
# Signs and register entries this close are one bridge, held to the lowest
# clearance any of them states.
SAME_BRIDGE_M = 150.0
# A bridge is drawn across the navigation line it stands on when one passes
# this close: a route through it follows that line and so crosses the bridge.
REACH_M = 200.0
HALF_SPAN_M = 50.0
# Without a line, a disk this wide round the bridge: any way under it meets it.
OFF_LINE_M = 50.0
DISK_SIDES = 16
# A bridge that reaches a region's units has its first clearance within
# REACH_M + HALF_SPAN_M of them and is drawn on the nearest line within REACH_M
# of that: a region reads the lines this far past its units.
LINE_REACH_M = 2 * REACH_M + HALF_SPAN_M
OPENING = 2
PRECISION = 7

# Aids: (class, category attribute, value) by navigation kind
# (navigointilajikoodi), floating and fixed. Read off the daymark colours of
# the aids: 1 red, 2 green, 3 black over yellow, 4 yellow over black, 5
# yellow-black-yellow, 6 black-yellow-black.
FLOATING = {
    1: ('BOYLAT', 'CATLAM', 1),
    2: ('BOYLAT', 'CATLAM', 2),
    3: ('BOYCAR', 'CATCAM', 1),
    4: ('BOYCAR', 'CATCAM', 3),
    5: ('BOYCAR', 'CATCAM', 4),
    6: ('BOYCAR', 'CATCAM', 2),
    7: ('BOYISD', None, None),
    8: ('BOYSAW', None, None),
    9: ('BOYSPP', None, None),
}
FIXED = {kind: ('BCN' + objl[3:], attr, value) for kind, (objl, attr, value) in FLOATING.items()}
# Fixed structures that mark no side of a fairway, by type (turvalaitetyyppifi).
STRUCTURES = {
    'Kummeli': ('LNDMRK', 'CATLMK', 1),
    'Linjamerkki': ('BCNSPP', 'CATSPM', 16),
    'Merimajakka': ('LNDMRK', 'CATLMK', 17),
    'Tunnusmajakka': ('LNDMRK', 'CATLMK', 17),
}
UNMARKED_FLOATING = ('BOYSPP', None, None)
UNMARKED_FIXED = ('BCNSPP', None, None)
FLOATING_TYPES = {'KELLUVA', 'EI SOVELLETTAVISSA'}
BOYSHP = {'Viitta': 5, 'Poiju': 4}
CAIRN = 6
IN_SERVICE = 1
# IALA region A, where an aid states no daymark of its own.
DEFAULT_COLOURS = {
    ('CATLAM', 1): ('3', None),
    ('CATLAM', 2): ('4', None),
    ('CATCAM', 1): ('2,6', 1),
    ('CATCAM', 3): ('6,2', 1),
    ('CATCAM', 2): ('2,6,2', 1),
    ('CATCAM', 4): ('6,2,6', 1),
    ('ISD', None): ('2,3,2', 1),
    ('SAW', None): ('3,1', 2),
    ('SPP', None): ('6', None),
}
TOPMARKS = {
    ('CATLAM', 1): (5, '3'),
    ('CATLAM', 2): (1, '4'),
    ('CATCAM', 1): (13, '2'),
    ('CATCAM', 3): (14, '2'),
    ('CATCAM', 2): (11, '2'),
    ('CATCAM', 4): (10, '2'),
    ('ISD', None): (4, '2'),
    ('SAW', None): (3, '3'),
    ('SPP', None): (7, '6'),
}
# The daymark colours, lower case: the FTIA writes `Keltainen/punainen/keltainen`.
COLOURS = {
    'valkoinen': 1,
    'musta': 2,
    'punainen': 3,
    'vihreä': 4,
    'sininen': 5,
    'keltainen': 6,
    'harmaa': 7,
    'ruskea': 8,
    'oranssi': 11,
}
PATTERNS = {
    'Vaakavyöt ylhäältä lukien': 1,
    'Yläosa/alaosa': 1,
    'Pystyraidat': 2,
    'Vasen/oikea': 2,
    'Ruudut': 4,
    'Reunus/sisus': 6,
}
# Daymark boards (TOPSHP) on fixed aids; other shapes are the aid's own body.
BOARDS = {
    'Suorakaide': 21,
    'Kolmiomainen': 24,
    'Neliömäinen': 19,
    'Neliö kärjellään': 12,
    'Suunnikas': 22,
    'Pyöreä': 26,
}
SECTOR_COLOURS = {'v': 1, 'p': 3, 'vi': 4, 'k': 6, 's': 5}
LIGHT = re.compile(
    r'^\s*(?P<a>[A-Za-z]+)\s*(?:\((?P<g>[^)]*)\))?\s*'
    r'(?:\+\s*(?P<b>[A-Za-z]+)\s*(?:\((?P<g2>[^)]*)\))?)?\s*'
    r'(?:(?P<p>\d+(?:[.,]\d+)?)\s*s)?\s*$'
)
LITCHR = {
    'F': 1,
    'Fl': 2,
    'FI': 2,
    'LFl': 3,
    'Q': 4,
    'VQ': 5,
    'UQ': 6,
    'Iso': 7,
    'Oc': 8,
    'IQ': 9,
    'Mo': 12,
    'FFl': 13,
    'Q+LFl': 25,
    'VQ+LFl': 26,
    'UQ+LFl': 27,
}
LITCHR_NAME = {'FI': 'Fl'}
DAY_LIGHT = 'Päivävalo'
BY_DAY = 2
DIRECTIONAL = 1
LEADING = 4
RACON = 2
MORSE = re.compile(r'MORSE\s+([A-Z0-9]+)')


def number(value):
    if isinstance(value, str):
        value = value.strip().replace(',', '.')
        if not value:
            return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def positive(value):
    n = number(value)
    return n if n is not None and n > 0 else None


def half_up(x, digits):
    """x rounded to digits decimals, halves up: the same floats as
    signalk-underkeel's Math.floor(x * 10 ** digits + 0.5) / 10 ** digits,
    where Python's round() takes halves to even."""
    scale = 10.0**digits
    return math.floor(x * scale + 0.5) / scale


def tidy(n):
    """A float as the charts write it: whole numbers without a fraction."""
    return int(n) if float(n).is_integer() else half_up(n, 2)


def split_list(value):
    return [part.strip() for part in LIST.split(str(value or '')) if part.strip()]


def feature(objl, ident, geometry, properties):
    return objl, {'type': 'Feature', 'id': ident, 'geometry': geometry, 'properties': properties}


def flat(coords):
    """Coordinates without heights, rounded as written."""
    if isinstance(coords[0], (int, float)):
        return [half_up(coords[0], PRECISION), half_up(coords[1], PRECISION)]
    return [flat(c) for c in coords]


def flat_geometry(geometry):
    return {'type': geometry['type'], 'coordinates': flat(geometry['coordinates'])}


def first_point(geometry):
    coords = geometry['coordinates']
    while not isinstance(coords[0], (int, float)):
        coords = coords[0]
    return coords[0], coords[1]


# ------------------------------------------------------------------ register


def register(features):
    """The fairways by number (jnro): names and class."""
    out = {}
    for f in features:
        p = f.get('properties') or {}
        if p.get('jnro') is None:
            continue
        out[str(p['jnro']).strip()] = {
            'name': (p.get('nimifi') or '').strip() or None,
            'name_sv': (p.get('nimisv') or '').strip() or None,
            'class': p.get('vaylaluokkakoodi') if isinstance(p.get('vaylaluokkakoodi'), int) else None,
        }
    return out


def fairways_of(props, fairways):
    return [fairways[j] for j in split_list(props.get('jnro')) if j in fairways]


def names(props, found):
    """OBJNAM and NOBJNM: the fairways' Finnish and Swedish names, or the
    name the link text gives."""
    out = {}
    fi = [f['name'] for f in found if f['name']]
    sv = [f['name_sv'] for f in found if f['name_sv']]
    if not fi:
        match = FAIRWAY_NAME.match(props.get('vaylan_nimi') or '')
        fi = [match[1].strip()] if match and match[1].strip() else []
    if fi:
        out['OBJNAM'] = ' / '.join(dict.fromkeys(fi))
    if sv and sv != fi:
        out['NOBJNM'] = ' / '.join(dict.fromkeys(sv))
    return out


# ------------------------------------------------------------------ lines


def reference_of(props):
    return (props.get('vertaustaso') or '').strip().upper() or None


def line_inform(props, classes, draught, swept, reference):
    words = ['Fairway navigation line']
    if classes:
        words.append('of a ' + ' and '.join(f'{CLASSES[c]} (VL{c})' for c in classes))
    text = ' '.join(words)
    if props.get('tyyppikoodi') == MANDATORY_CURVE:
        text += ', a mandatory curve'
    if draught is not None:
        text += f', laid out for {tidy(draught)} m draught'
    if swept is not None and reference:
        # Last, as readers find the level there (signalk-underkeel's referenceOfInform).
        return f'{text}, swept to {tidy(swept)} m below {reference}'
    if swept is not None:
        return f'{text}, swept to {tidy(swept)} m'
    return f'{text}, not swept'


def leading_line_ids(leading):
    ids = set()
    for f in leading:
        ids.update(LINE_ID.findall(str((f.get('properties') or {}).get('navigointilinjaid') or '')))
    return ids


def line_objects(lines, leading, fairways):
    """RECTRC per navigation line, NAVLNE per leading line.

    A navigation line is the track the fairway is laid out along, two-way:
    DRVAL1 the depth it is swept to, DRAUGHT (not S-57) the draught it is
    laid out for, FAIRWAY_CLASS (not S-57) the FTIA classes of its fairways.
    A line on a leading line is a track on fixed marks (CATTRK 1). The FTIA
    writes 0 where a line states no design draught."""
    on_marks = leading_line_ids(leading)
    out = []
    for f in lines:
        p = f.get('properties') or {}
        g = f.get('geometry')
        if not g or g.get('type') not in ('LineString', 'MultiLineString'):
            continue
        found = fairways_of(p, fairways)
        classes = sorted({x['class'] for x in found if x['class'] in CLASSES})
        draught = positive(p.get('mitoitussyvays'))
        swept = positive(p.get('haraussyvyys'))
        reference = reference_of(p)
        ident = p.get('navigointilinjaid')
        attrs = {
            'CATTRK': ON_FIXED_MARKS if str(ident) in on_marks else NOT_ON_FIXED_MARKS,
            'TRAFIC': TWO_WAY,
            **names(p, found),
        }
        orient = number(p.get('tosisuunta'))
        if orient is not None:
            attrs['ORIENT'] = half_up(orient, 1) % 360
        if swept is not None:
            attrs['DRVAL1'] = tidy(swept)
        if draught is not None:
            attrs['DRAUGHT'] = tidy(draught)
        if classes:
            attrs['FAIRWAY_CLASS'] = ','.join(str(c) for c in classes)
        attrs['INFORM'] = line_inform(p, classes, draught, swept, reference)
        out.append(feature('RECTRC', f'ftia-line.{ident}', flat_geometry(g), attrs))
    for f in leading:
        p = f.get('properties') or {}
        g = f.get('geometry')
        if not g or g.get('type') not in ('LineString', 'MultiLineString'):
            continue
        attrs = {'CATNAV': LEADING_LINE, **names(p, fairways_of(p, fairways))}
        orient = number(p.get('suunta'))
        if orient is not None:
            attrs['ORIENT'] = half_up(orient, 1) % 360
        attrs['INFORM'] = 'Leading line'
        out.append(feature('NAVLNE', f'ftia-leading.{p.get("taululinjaid")}', flat_geometry(g), attrs))
    return out


# ------------------------------------------------------------------ restrictions


def period(text):
    """PERSTA and PEREND of a yearly period in the decision's note, such as
    `voimassa vuosittain 1.6.-31.8.`."""
    match = PERIOD.search(text or '')
    if not match:
        return {}
    d1, m1, d2, m2 = (int(x) for x in match.groups())
    if not (1 <= m1 <= 12 and 1 <= m2 <= 12 and 1 <= d1 <= 31 and 1 <= d2 <= 31):
        return {}
    return {'PERSTA': f'--{m1:02d}{d1:02d}', 'PEREND': f'--{m2:02d}{d2:02d}'}


def day(value):
    match = re.match(r'(\d{4})-(\d{2})-(\d{2})', str(value or ''))
    return ''.join(match.groups()) if match else None


def restriction_objects(restrictions):
    """RESARE per restriction area: RESTRN for the restrictions S-57 names,
    every restriction said in INFORM, the decision's own words in NINFOM."""
    out = []
    for f in restrictions:
        p = f.get('properties') or {}
        g = f.get('geometry')
        if not g or g.get('type') not in ('Polygon', 'MultiPolygon'):
            continue
        codes = sorted({int(c) for c in re.findall(r'\d+', str(p.get('rajoitustyypit') or ''))} & set(RESTRICTIONS))
        said = []
        for code in codes:
            text = RESTRICTIONS[code][0]
            limit = positive(p.get('suuruus'))
            if code == SPEED_LIMIT and limit is not None:
                text = f'speed limit {tidy(limit)} km/h ({tidy(half_up(limit * KNOTS_PER_KMH, 1))} kn)'
            said.append(text)
        attrs = {}
        restrn = sorted({RESTRICTIONS[c][1] for c in codes if RESTRICTIONS[c][1] is not None})
        if restrn:
            attrs['RESTRN'] = ','.join(str(r) for r in restrn)
        note = (p.get('lisatieto') or '').strip()
        attrs.update(period(note))
        start, end = day(p.get('alkupaivamaara')), day(p.get('loppupaivamaara'))
        if start:
            attrs['DATSTA'] = start
        if end:
            attrs['DATEND'] = end
        inform = '; '.join(said) if said else 'restricted area'
        attrs['INFORM'] = inform[0].upper() + inform[1:]
        national = '. '.join(x for x in ((p.get('rajoitustyyppi') or '').strip(), note) if x)
        if national:
            attrs['NINFOM'] = national
        out.append(feature('RESARE', f'ftia-restriction.{p.get("id")}', flat_geometry(g), attrs))
    return out


# ------------------------------------------------------------------ clearances


class Frame:
    """Metres east and north of a point: a plane good to well under a metre
    over the few hundred metres a bridge is placed across."""

    def __init__(self, lon, lat):
        self.lon, self.lat = lon, lat
        self.kx = METRES_PER_DEGREE * math.cos(math.radians(lat))

    def to(self, lon, lat):
        return (lon - self.lon) * self.kx, (lat - self.lat) * METRES_PER_DEGREE

    def back(self, x, y):
        return [half_up(self.lon + x / self.kx, PRECISION), half_up(self.lat + y / METRES_PER_DEGREE, PRECISION)]


def distance(a, b, frame):
    ax, ay = frame.to(*a)
    bx, by = frame.to(*b)
    return math.hypot(bx - ax, by - ay)


def line_parts(geometry):
    if geometry['type'] == 'LineString':
        return [geometry['coordinates']]
    return list(geometry['coordinates'])


def nearest_on_lines(point, lines):
    """(metres, foot, unit direction) of the nearest point of any line to point,
    in the point's frame, or None. Lines in their id order, segments in
    theirs: the first of equally near ones wins, so two readers agree."""
    frame = Frame(*point)
    best = None
    for _, geometry in lines:
        for part in line_parts(geometry):
            for a, b in itertools.pairwise(part):
                ax, ay = frame.to(a[0], a[1])
                bx, by = frame.to(b[0], b[1])
                dx, dy = bx - ax, by - ay
                length2 = dx * dx + dy * dy
                if length2 == 0:
                    continue
                t = max(0.0, min(1.0, -(ax * dx + ay * dy) / length2))
                fx, fy = ax + t * dx, ay + t * dy
                d = math.hypot(fx, fy)
                if best is None or d < best[0]:
                    length = math.sqrt(length2)
                    best = (d, (fx, fy), (dx / length, dy / length))
    return best, frame


def across(point, lines):
    """The bridge as a line across the nearest navigation line within
    REACH_M, or as a disk round point when none is that near."""
    best, frame = nearest_on_lines(point, lines)
    if best is not None and best[0] <= REACH_M:
        _, (fx, fy), (tx, ty) = best
        nx, ny = -ty, tx
        return {
            'type': 'LineString',
            'coordinates': [
                frame.back(fx - HALF_SPAN_M * nx, fy - HALF_SPAN_M * ny),
                frame.back(fx + HALF_SPAN_M * nx, fy + HALF_SPAN_M * ny),
            ],
        }
    ring = [
        frame.back(
            OFF_LINE_M * math.cos(2 * math.pi * k / DISK_SIDES), OFF_LINE_M * math.sin(2 * math.pi * k / DISK_SIDES)
        )
        for k in range(DISK_SIDES)
    ]
    return {'type': 'Polygon', 'coordinates': [ring + [ring[0]]]}


def clearance_points(signs, bridges):
    """(rank, source, id, point, clearance, name) of every clearance stated:
    register bridges first, so a bridge keeps the register's name."""
    found = []
    for f in bridges:
        p = f.get('properties') or {}
        clearance = positive(p.get('alittav_vayla_korkraj_vesiv'))
        if clearance is None or not f.get('geometry'):
            continue
        name = (p.get('nimi') or '').strip() or None
        found.append((0, 'register', str(p.get('id')), first_point(f['geometry']), clearance, name))
    for f in signs:
        p = f.get('properties') or {}
        clearance = positive(p.get('rajoitusarvo'))
        if p.get('vlmlajityyppi') != CLEARANCE_SIGN or clearance is None or not f.get('geometry'):
            continue
        found.append((1, 'sign', str(p.get('id')), first_point(f['geometry']), clearance, sign_name(p)))
    return sorted(found, key=lambda c: (c[0], c[1], c[2]))


def sign_name(p):
    """A sign's name, unless it is only its fairway's."""
    name = (p.get('nimifi') or '').strip().rstrip('?').strip()
    fairway = FAIRWAY_NAME.match(p.get('vaylan_nimi') or '')
    if not name or (fairway and fairway.group(1).strip() == name):
        return None
    return name


def naming_bridges(bridges):
    """(point, name) of the register's named bridges in use over water or
    carrying a railway, in latitude order."""
    found = []
    for f in bridges:
        p = f.get('properties') or {}
        name = (p.get('nimi') or '').strip()
        uses = p.get('kayttotarkoitukset_nimi') or ''
        if name and f.get('geometry') and p.get('tila') == IN_USE and any(use in uses for use in NAMING_USES):
            found.append((first_point(f['geometry']), name))
    return sorted(found, key=lambda item: (item[0][1], item[0][0], item[1]))


def nearest_name(group, named):
    """The name of the naming bridge nearest any of the group's clearances,
    within NAME_REACH_M."""
    reach = NAME_REACH_M / METRES_PER_DEGREE
    lats = [point[1] for point, _ in named]
    best = None
    for c in group:
        frame = Frame(*c[3])
        for point, name in named[
            bisect.bisect_left(lats, c[3][1] - reach) : bisect.bisect_right(lats, c[3][1] + reach)
        ]:
            d = distance(c[3], point, frame)
            if d <= NAME_REACH_M and (best is None or (d, name) < best):
                best = (d, name)
    return best[1] if best else None


def bridges_of(points):
    """The clearances grouped into bridges: each joins the first bridge whose
    first clearance lies within SAME_BRIDGE_M, a list of its clearances."""
    groups = []
    for c in points:
        for group in groups:
            if distance(group[0][3], c[3], Frame(*group[0][3])) <= SAME_BRIDGE_M:
                group.append(c)
                break
        else:
            groups.append([c])
    return groups


def polygon_distance(point, geometry):
    """Metres from point to a polygon's outline, 0 inside it."""
    frame = Frame(*point)
    polygons = [geometry['coordinates']] if geometry['type'] == 'Polygon' else geometry['coordinates']
    best = math.inf
    for rings in polygons:
        inside = []
        for ring in rings:
            crossings = 0
            for a, b in itertools.pairwise(ring):
                ax, ay = frame.to(a[0], a[1])
                bx, by = frame.to(b[0], b[1])
                if (ay > 0) != (by > 0) and ax - ay * (bx - ax) / (by - ay) > 0:
                    crossings += 1
                dx, dy = bx - ax, by - ay
                length2 = dx * dx + dy * dy
                t = 0.0 if length2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length2))
                best = min(best, math.hypot(ax + t * dx, ay + t * dy))
            inside.append(crossings % 2 == 1)
        if inside and inside[0] and not any(inside[1:]):
            return 0.0
    return best


def lowest(group):
    return min(c[4] for c in group)


def vessel_limits(p):
    """The largest vessel a canal passes, as INFORM words."""
    length, beam = positive(p.get('aluspituus')), positive(p.get('alusleveys'))
    draught, height = positive(p.get('alussyvyys')), positive(p.get('aluskorkeus'))
    words = []
    if length is not None and beam is not None:
        words.append(f'{tidy(length)} × {tidy(beam)} m')
    if draught is not None:
        words.append(f'draught {tidy(draught)} m')
    if height is not None:
        words.append(f'air height {tidy(height)} m')
    return f'largest vessel {", ".join(words)}' if words else None


def clearance_objects(signs, bridges, opening, lines):
    """BRIDGE per bridge with a stated clearance, and per opening bridge.

    A clearance sign and the bridge register's waterway clearance both give
    a bridge's clearance at a point; within SAME_BRIDGE_M they are one bridge,
    held to the lowest clearance stated (VERCLR). It is drawn across the
    navigation line it stands on (`across`). An opening bridge keeps its own
    outline: the lowest clearance stated within SAME_BRIDGE_M of it is its
    clearance closed (VERCCL), the largest vessel's air height its clearance
    open (VERCOP). No vertical datum is stated: the FTIA gives the sea's from
    mean water and the lakes' from high water, and says which nowhere a
    reader could take it from."""
    ordered = sorted(
        (
            (str((f.get('properties') or {}).get('navigointilinjaid')), f['geometry'])
            for f in lines
            if f.get('geometry')
        ),
        key=lambda item: item[0],
    )
    ordered = [(ident, g) for ident, g in ordered if g.get('type') in ('LineString', 'MultiLineString')]
    groups = bridges_of(clearance_points(signs, bridges))
    named = naming_bridges(bridges)
    used = set()
    out = []
    for f in sorted(opening, key=lambda f: str((f.get('properties') or {}).get('id'))):
        p = f.get('properties') or {}
        g = f.get('geometry')
        if not g or g.get('type') not in ('Polygon', 'MultiPolygon'):
            continue
        attrs = {'CATBRG': OPENING}
        name = (p.get('nimi') or '').strip()
        if name:
            attrs['OBJNAM'] = name
        # Any clearance of a bridge near the opening makes it the opening's: its first may lie farther.
        near = [k for k, group in enumerate(groups) if any(polygon_distance(c[3], g) <= SAME_BRIDGE_M for c in group)]
        if near:
            attrs['VERCCL'] = tidy(min(lowest(groups[k]) for k in near))
            used.update(near)
        height = positive(p.get('aluskorkeus'))
        if height is not None:
            attrs['VERCOP'] = tidy(height)
        limits = vessel_limits(p)
        attrs['INFORM'] = f'Opening bridge; {limits}' if limits else 'Opening bridge'
        out.append(feature('BRIDGE', f'ftia-opening-bridge.{p.get("id")}', flat_geometry(g), attrs))
    for k, group in enumerate(groups):
        if k in used:
            continue
        _, source, ident, point, _, _ = group[0]
        attrs = {'VERCLR': tidy(lowest(group))}
        name = next((c[5] for c in group if c[1] == 'register' and c[5]), None)
        name = name or nearest_name(group, named) or next((c[5] for c in group if c[5]), None)
        if name:
            attrs['OBJNAM'] = name
        stated = ' and '.join(sorted({'bridge register' if c[1] == 'register' else 'waterway sign' for c in group}))
        attrs['INFORM'] = f'Vertical clearance {tidy(lowest(group))} m ({stated})'
        out.append(feature('BRIDGE', f'ftia-bridge.{source}-{ident}', across(point, ordered), attrs))
    return out


def lock_objects(locks):
    """LOKBSN per lock, with the largest vessel it takes."""
    out = []
    for f in locks:
        p = f.get('properties') or {}
        g = f.get('geometry')
        if not g or g.get('type') not in ('Polygon', 'MultiPolygon'):
            continue
        attrs = {}
        name = (p.get('nimi') or '').strip()
        if name:
            attrs['OBJNAM'] = name
        length, beam = positive(p.get('aluspituus')), positive(p.get('alusleveys'))
        if length is not None:
            attrs['HORLEN'] = tidy(length)
        if beam is not None:
            attrs['HORWID'] = tidy(beam)
        limits = vessel_limits(p)
        attrs['INFORM'] = f'Lock; {limits}' if limits else 'Lock'
        out.append(feature('LOKBSN', f'ftia-lock.{p.get("id")}', flat_geometry(g), attrs))
    return out


def contract_objects(layers):
    """The objects signalk-underkeel makes of the same layers: lines,
    leading lines, restrictions and clearances."""
    fairways = register(layers.get('register', []))
    return (
        line_objects(layers.get('lines', []), layers.get('leading', []), fairways)
        + restriction_objects(layers.get('restrictions', []))
        + clearance_objects(
            layers.get('signs', []), layers.get('bridges', []), layers.get('opening', []), layers.get('lines', [])
        )
    )


# ------------------------------------------------------------------ aids


def colours_of(text):
    codes = [COLOURS.get(word.strip().lower()) for word in (text or '').split('/')]
    return None if not codes or None in codes else ','.join(str(c) for c in codes)


def category_key(objl, attr, value):
    return (attr, value) if attr in ('CATLAM', 'CATCAM') else (objl[3:], None)


def aid_class(p):
    kind = p.get('navigointilajikoodi')
    floating = p.get('alityyppi') in FLOATING_TYPES
    table = FLOATING if floating else FIXED
    if kind in table:
        return table[kind]
    if floating:
        return UNMARKED_FLOATING
    return STRUCTURES.get(p.get('turvalaitetyyppifi'), UNMARKED_FIXED)


def light_character(text):
    """(LITCHR, SIGGRP, SIGPER) of a light character such as `VQ (6) + LFl 10 s`."""
    match = LIGHT.match(text or '')
    if not match:
        return None, None, None
    a, b = match['a'], match['b']
    character = f'{LITCHR_NAME.get(a, a)}+{b}' if b else LITCHR_NAME.get(a, a)
    groups = []
    if match['g'] or b:
        groups.append(f'({re.sub(r"\s+", "", match["g"] or "")})')
    if b:
        groups.append(f'({re.sub(r"\s+", "", match["g2"] or "1")})')
    period = number(match['p'])
    return LITCHR.get(character), ''.join(groups) or None, tidy(period) if period is not None else None


def light_objects(light, sectors, at, kind):
    p = light.get('properties') or {}
    litchr, siggrp, sigper = light_character(p.get('viralvalotunnuse'))
    shared = {}
    for key, value in (('LITCHR', litchr), ('SIGGRP', siggrp), ('SIGPER', sigper)):
        if value is not None:
            shared[key] = value
    height = number(p.get('korkeusvedesta'))
    if height is not None:
        shared['HEIGHT'] = tidy(height)
    nominal = positive(p.get('optinenkanto'))
    if nominal is not None:
        shared['VALNMR'] = tidy(nominal)
    if p.get('laji') == DAY_LIGHT:
        shared['EXCLIT'] = BY_DAY
    if kind == 'Suuntaloisto':
        shared['CATLIT'] = DIRECTIONAL
    elif kind == 'Linjamerkki':
        shared['CATLIT'] = LEADING
    out = []
    for s in sorted(sectors, key=lambda s: (number(s.get('alkukulma')) or 0, str(s.get('id')))):
        attrs = dict(shared)
        colour = SECTOR_COLOURS.get((s.get('vari') or '').strip())
        if colour is not None:
            attrs['COLOUR'] = str(colour)
        start, end = number(s.get('alkukulma')), number(s.get('loppukulma'))
        # The FTIA's sectors are bearings from seaward towards the light, as S-57's.
        if start is not None and end is not None and (end - start) % 360 != 0:
            attrs['SECTR1'] = tidy(start % 360)
            attrs['SECTR2'] = tidy(end % 360)
        out.append(feature('LIGHTS', f'ftia-light.{p.get("id")}-{s.get("id")}', at, attrs))
    if not out:
        out.append(feature('LIGHTS', f'ftia-light.{p.get("id")}', at, shared))
    return out


def aid_objects(aids, daymarks, lights, sectors, racons):
    """Every aid in service as S-57 objects at its position: the aid itself
    (buoy, beacon or landmark, its colours from its daymark or IALA region
    A's), its topmark, a daymark board on a fixed aid, its lights one per
    sector, its racon."""
    paint = {}
    for f in sorted(daymarks, key=lambda f: str((f.get('properties') or {}).get('id'))):
        p = f.get('properties') or {}
        paint.setdefault(str(p.get('turvalaitenumero')), p)
    light_by_aid = {}
    for f in sorted(lights, key=lambda f: str((f.get('properties') or {}).get('id'))):
        light_by_aid.setdefault(str((f.get('properties') or {}).get('turvalaitenumero')), []).append(f)
    sectors_by_light = {}
    for f in sectors:
        p = f.get('properties') or {}
        sectors_by_light.setdefault(str(p.get('loisto')), []).append(p)
    racon_by_aid = {}
    for f in sorted(racons, key=lambda f: str((f.get('properties') or {}).get('id'))):
        racon_by_aid.setdefault(str((f.get('properties') or {}).get('turvalaitenumero')), f)
    out = []
    for f in sorted(aids, key=lambda f: str((f.get('properties') or {}).get('id'))):
        p = f.get('properties') or {}
        if p.get('toimintatilakoodi') != IN_SERVICE or not f.get('geometry'):
            continue
        aid_number = str(p.get('turvalaitenumero'))
        at = {'type': 'Point', 'coordinates': flat(list(first_point(f['geometry'])))}
        objl, attr, value = aid_class(p)
        attrs = {}
        name = (p.get('nimifi') or '').strip()
        if name:
            attrs['OBJNAM'] = name
        name_sv = (p.get('nimisv') or '').strip()
        if name_sv and name_sv != name:
            attrs['NOBJNM'] = name_sv
        if attr:
            attrs[attr] = value
        kind = p.get('turvalaitetyyppifi')
        if objl.startswith('BOY') and kind in BOYSHP:
            attrs['BOYSHP'] = BOYSHP[kind]
        if objl.startswith('BCN') and kind == 'Kummeli':
            attrs['BCNSHP'] = CAIRN
        # IALA's colours and topmarks are a marking's, not a structure's.
        key = category_key(objl, attr, value) if p.get('navigointilajikoodi') in FLOATING else None
        day = paint.get(aid_number)
        colour = colours_of(day.get('paivamerkkivarifi')) if day else None
        pattern = PATTERNS.get((day or {}).get('paivamerkkivaritysfi'))
        if colour is None and key in DEFAULT_COLOURS:
            colour, pattern = DEFAULT_COLOURS[key]
        if colour is not None and objl != 'LNDMRK':
            attrs['COLOUR'] = colour
            if pattern is not None and ',' in colour:
                attrs['COLPAT'] = str(pattern)
        ident = f'ftia-aid.{p.get("id")}'
        out.append(feature(objl, ident, at, attrs))
        if p.get('huippumerkki') == 'K' and key in TOPMARKS:
            shape, top_colour = TOPMARKS[key]
            out.append(feature('TOPMAR', f'{ident}-topmark', at, {'TOPSHP': shape, 'COLOUR': top_colour}))
        if day and p.get('alityyppi') not in FLOATING_TYPES and day.get('paivamerkkimuotofi') in BOARDS:
            board = {'TOPSHP': BOARDS[day['paivamerkkimuotofi']]}
            board_colour = colours_of(day.get('paivamerkkivarifi'))
            if board_colour:
                board['COLOUR'] = board_colour
                board_pattern = PATTERNS.get(day.get('paivamerkkivaritysfi'))
                if board_pattern is not None and ',' in board_colour:
                    board['COLPAT'] = str(board_pattern)
            out.append(feature('DAYMAR', f'{ident}-daymark', at, board))
        for light in light_by_aid.get(aid_number, []):
            lp = light.get('properties') or {}
            light_at = (
                {'type': 'Point', 'coordinates': flat(list(first_point(light['geometry'])))}
                if light.get('geometry')
                else at
            )
            out += light_objects(light, sectors_by_light.get(str(lp.get('id')), []), light_at, kind)
        racon = racon_by_aid.get(aid_number)
        if racon is not None:
            rp = racon.get('properties') or {}
            attrs = {'CATRTB': RACON}
            morse = MORSE.search(rp.get('tutkamajakkatunnus') or '')
            if morse:
                attrs['SIGGRP'] = f'({morse[1]})'
            ranges = [
                r for r in (positive(rp.get('tutkamajakkakantamax')), positive(rp.get('tutkamajakkakantamas'))) if r
            ]
            if ranges:
                attrs['VALMXR'] = tidy(max(ranges))
            out.append(feature('RTPBCN', f'ftia-racon.{rp.get("id")}', at, attrs))
    return out


def objects(layers, sources):
    """(class, layer, feature) of every object the region's FTIA sources ask
    for, layer naming the chart files they go in."""
    out = []
    fairways = register(layers.get('register', []))
    if 'ftia-lines' in sources:
        out += [(objl, 'ftia-lines', f) for objl, f in line_objects(layers['lines'], layers['leading'], fairways)]
    if 'ftia-restrictions' in sources:
        out += [(objl, 'ftia-restrictions', f) for objl, f in restriction_objects(layers['restrictions'])]
    if 'ftia-clearances' in sources:
        found = clearance_objects(layers['signs'], layers['bridges'], layers['opening'], layers['lines'])
        out += [(objl, 'ftia-clearances', f) for objl, f in found + lock_objects(layers['locks'])]
    if 'ftia-aids' in sources:
        found = aid_objects(layers['aids'], layers['daymarks'], layers['lights'], layers['sectors'], layers['racons'])
        out += [(objl, 'ftia-aids', f) for objl, f in found]
    return out
