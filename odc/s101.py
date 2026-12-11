"""Each built unit as an IHO S-101 ENC cell (ISO/IEC 8211, S-100 Part 10a),
from the S-57 layers odc.build_unit wrote for it.

Usage: python3 -m odc.s101 <geojson dir> <out.000> <unit id> <vertical datum or -> <attribution>

GDAL reads S-101 but does not write it, so the cell is encoded here. Each
S-57 class and attribute becomes the S-101 feature type or attribute the
S-101 feature catalogue names it as an alias of; the few the catalogue splits
or folds into complex attributes are mapped by hand. The catalogue is IHO
material: it is read from OpenS100 at a pinned commit when a unit is built
and never kept in this repository.
"""

import hashlib
import itertools
import json
import math
import os
import struct
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date

from osgeo import gdal, ogr

from odc.grid import MAX_ZOOM, Unit
from odc.shom import USER_AGENT

ogr.UseExceptions()

ASSET_SUFFIX = '.s101.000'
FC_URL = (
    'https://raw.githubusercontent.com/S-100ExpertTeam/OpenS100/'
    'e1bcb069f7c1dce5a86e45d24aa0381e94e4edda/ProgramData/FC/S-101_FC.xml'
)
FC_SHA256 = '2743d0689d8a2130f9b809554591d794f01cd9953f222f065ac891b590bd3cfc'
FC_NS = {'f': 'http://www.iho.int/S100FC/5.2', 'b': 'http://www.iho.int/S100Base/5.0'}

# Coordinates are stored as integers: 1e-7 degree, and depths in decimetres (the S-101 values).
CMF_XY = 10_000_000
CMF_Z = 10
# An ISO 8211 record's length has five digits, so no record may pass 99999 bytes.
MAX_RECORD = 99_999
# The units thin soundings per zoom down to every sounding at z17; past this zoom a cell
# would hold far more than an ENC of its scale, too many to portray on a boat's computer.
SOUNDING_MAX_ZOOM = 15
MAX_CURVE_POINTS = 10_000  # 8 bytes each in C2IL
MAX_MULTIPOINT = 7_500  # 12 bytes each in C3IL
MAX_RINGS = 10_000  # 8 bytes each in RIAS
MAX_RING_CURVES = 10_000  # 6 bytes each in a composite curve's CUCO
# Not an IHO producer: S-62 has no code for open data, and nothing reads it as one.
PRODUCER_AGENCY = 0
LANGUAGE = 'eng'
# Scale denominator of a 256 px Web Mercator tile at zoom 0 on the equator (0.28 mm pixel).
ZOOM0_SCALE_DENOMINATOR = 559082264.0287178
# S-101 display scales (DCEG 2.0, clause 2.2.3) nearest the unit's zoom range, z17 to z9.
MAXIMUM_DISPLAY_SCALE = 4000
OPTIMUM_DISPLAY_SCALE = 22000
MINIMUM_DISPLAY_SCALE = 1500000
LOCAL_DATUM = 24
VERTICAL_DATUM_NAMES = {
    1: 'meanLowWaterSprings',
    3: 'meanSeaLevel',
    12: 'meanLowerLowWater',
    23: 'lowestAstronomicalTide',
    24: 'localDatum',
    27: 'lowerLowWaterLargeTide',
    44: 'balticSeaChartDatum2000',
}
NOT_FOR_NAVIGATION = 'Open Data Charts, built from open data. NOT FOR NAVIGATION.'


def asset_name(unit_id, version):
    return f'{unit_id}.{version}{ASSET_SUFFIX}'


def dataset_name(unit_id):
    """S-101 datasets are named 101, a four-character producer code, then free text."""
    return f'101ODCX{unit_id.upper()}.000'


# ---------------------------------------------------------------------------
# The feature catalogue


class Catalogue:
    """What the encoding needs of the S-101 feature catalogue: each feature
    type's permitted primitives and attribute bindings, each attribute's value
    type, each complex attribute's sub-attributes, and the S-57 aliases."""

    def __init__(self, path):
        root = ET.parse(path).getroot()
        self.simple = {}
        self.complex = {}
        self.features = {}
        alias_of = {}
        for a in root.iter(f'{{{FC_NS["f"]}}}S100_FC_SimpleAttribute'):
            code = _text(a, 'f:code')
            self.simple[code] = _text(a, 'f:valueType')
            for alias in a.findall('f:alias', FC_NS):
                alias_of.setdefault(('attr', alias.text), []).append(code)
        for a in root.iter(f'{{{FC_NS["f"]}}}S100_FC_ComplexAttribute'):
            code = _text(a, 'f:code')
            self.complex[code] = [
                s.find('f:attribute', FC_NS).get('ref') for s in a.findall('f:subAttributeBinding', FC_NS)
            ]
            for alias in a.findall('f:alias', FC_NS):
                alias_of.setdefault(('attr', alias.text), []).append(code)
        for ft in root.iter(f'{{{FC_NS["f"]}}}S100_FC_FeatureType'):
            code = _text(ft, 'f:code')
            binds = {}
            for b in ft.findall('f:attributeBinding', FC_NS):
                upper = b.find('f:multiplicity/b:upper', FC_NS)
                binds[b.find('f:attribute', FC_NS).get('ref')] = (
                    None if upper is None or upper.get('infinite') == 'true' else int(upper.text),
                    {int(v.text) for v in b.findall('f:permittedValues/f:value', FC_NS)},
                )
            self.features[code] = {
                'binds': binds,
                'primitives': {p.text for p in ft.findall('f:permittedPrimitives', FC_NS)},
            }
            for alias in ft.findall('f:alias', FC_NS):
                alias_of.setdefault(('feature', alias.text), []).append(code)
        self.alias_of = alias_of
        self.parents = {}
        for code, subs in self.complex.items():
            for sub in subs:
                self.parents.setdefault(sub, []).append(code)

    def feature_for(self, acronym):
        codes = self.alias_of.get(('feature', acronym), [])
        return codes[0] if len(codes) == 1 else None


def _text(element, path):
    found = element.find(path, FC_NS)
    return found.text if found is not None else None


def catalogue_path():
    """The pinned S-101 feature catalogue, downloaded once per process."""
    path = os.environ.get('ODC_S101_FC') or os.path.join(tempfile.gettempdir(), f'odc-s101-fc-{FC_SHA256[:12]}.xml')
    if os.path.exists(path):
        with open(path, 'rb') as fh:
            if hashlib.sha256(fh.read()).hexdigest() == FC_SHA256:
                return path
    request = urllib.request.Request(FC_URL, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != FC_SHA256:
        raise RuntimeError(f'{FC_URL} does not have the pinned content')
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or '.', prefix='.odc-s101-fc-')
    with os.fdopen(fd, 'wb') as fh:
        fh.write(data)
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------------------
# ISO/IEC 8211

FT = b'\x1e'
UT = b'\x1f'

# Field controls, names, array descriptors and formats as GDAL's S-101 test
# data writes them (S-100 Part 10a, clause 10a-5).
FIELD_DEFINITIONS = {
    'DSID': (
        '3600;&%/G',
        'Data Set Identification',
        'RCNM!RCID!ENSP!ENED!PRSP!PRED!PROF!DSNM!DSTL!DSRD!DSLG!DSAB!DSED\\\\*DSTC',
        '(b11,b14,7A,A(8),3A,(b11))',
    ),
    'DSSI': (
        '1600;&   ',
        'Data Set Structure Information',
        'DCOX!DCOY!DCOZ!CMFX!CMFY!CMFZ!NOIR!NOPN!NOMN!NOCN!NOXN!NOSN!NOFR',
        '(3b48,10b14)',
    ),
    'ATCS': ('2600;&   ', 'Attribute Codes', '*ATCD!ANCD', '(A,b12)'),
    'ITCS': ('2600;&   ', 'Information Type Codes', '*ITCD!ITNC', '(A,b12)'),
    'FTCS': ('2600;&   ', 'Feature Type Codes', '*FTCD!FTNC', '(A,b12)'),
    'IACS': ('2600;&   ', 'Information Association Codes', '*IACD!IANC', '(A,b12)'),
    'FACS': ('2600;&   ', 'Feature Association Codes', '*FACD!FANC', '(A,b12)'),
    'ARCS': ('2600;&   ', 'Association Codes', '*ARCD!ARNC', '(A,b12)'),
    'CSID': ('1100;&   ', 'Coordinate Reference System Record Identifier', 'RCNM!RCID!NCRC', '(b11,b14,b11)'),
    'CRSH': (
        '1600;&%/G',
        'Coordinate Reference System Header',
        'CRIX!CRST!CSTY!CRNM!CRSI!CRSS!SCRI',
        '(3b11,2A,b11,A)',
    ),
    'CSAX': ('2100;&   ', 'Coordinate System Axes', '*AXTY!AXUM', '(2b11)'),
    'VDAT': ('1600;&%/G', 'Vertical Datum', 'DTNM!DTID!DTSR!SCRI', '(2A,b11,A)'),
    'PRID': ('1100;&   ', 'Point Record Identifier', 'RCNM!RCID!RVER!RUIN', '(b11,b14,b12,b11)'),
    'C2IT': ('1100;&   ', '2-D Integer Coordinate Tuple', 'YCOO!XCOO', '(2b24)'),
    'MRID': ('1100;&   ', 'Multi Point Record Identifier', 'RCNM!RCID!RVER!RUIN', '(b11,b14,b12,b11)'),
    'C3IL': ('3100;&   ', '3-D Integer Coordinate List', 'VCID\\\\*YCOO!XCOO!ZCOO', '(b11,(3b24))'),
    'CRID': ('1100;&   ', 'Curve Record Identifier', 'RCNM!RCID!RVER!RUIN', '(b11,b14,b12,b11)'),
    'PTAS': ('2100;&   ', 'Point Association', '*RRNM!RRID!TOPI', '(b11,b14,b11)'),
    'SEGH': ('1100;&   ', 'Segment Header', 'INTP', '(b11)'),
    'C2IL': ('2100;&   ', '2-D Integer Coordinate List', '*YCOO!XCOO', '(2b24)'),
    'CCID': ('1100;&   ', 'Composite Curve Record Identifier', 'RCNM!RCID!RVER!RUIN', '(b11,b14,b12,b11)'),
    'CUCO': ('2100;&   ', 'Curve Component', '*RRNM!RRID!ORNT', '(b11,b14,b11)'),
    'SRID': ('1100;&   ', 'Surface Record Identifier', 'RCNM!RCID!RVER!RUIN', '(b11,b14,b12,b11)'),
    'RIAS': ('2100;&   ', 'Ring Association', '*RRNM!RRID!ORNT!USAG!RAUI', '(b11,b14,3b11)'),
    'FRID': ('1100;&   ', 'Feature Type Record Identifier', 'RCNM!RCID!NFTC!RVER!RUIN', '(b11,b14,2b12,b11)'),
    'FOID': ('1100;&   ', 'Feature Object Identifier', 'AGEN!FIDN!FIDS', '(b12,b14,b12)'),
    'ATTR': ('2600;&%/G', 'Attribute', '*NATC!ATIX!PAIX!ATIN!ATVL', '(3b12,b11,A)'),
    'SPAS': ('2100;&   ', 'Spatial Association', '*RRNM!RRID!ORNT!SMIN!SMAX!SAUI', '(b11,b14,b11,2b14,b11)'),
}
# Which field each field follows in a record, for the DDR's field tree.
FIELD_TREE = [
    ('DSID', 'DSSI'),
    ('DSID', 'ATCS'),
    ('DSID', 'ITCS'),
    ('DSID', 'FTCS'),
    ('DSID', 'IACS'),
    ('DSID', 'FACS'),
    ('DSID', 'ARCS'),
    ('CSID', 'CRSH'),
    ('CRSH', 'CSAX'),
    ('CRSH', 'VDAT'),
    ('PRID', 'C2IT'),
    ('MRID', 'C3IL'),
    ('CRID', 'PTAS'),
    ('CRID', 'SEGH'),
    ('SEGH', 'C2IL'),
    ('CCID', 'CUCO'),
    ('SRID', 'RIAS'),
    ('FRID', 'FOID'),
    ('FRID', 'ATTR'),
    ('FRID', 'SPAS'),
]

# Record names (RCNM).
DS, CS, PT, MP, CU, CC, SU, FT_RECORD = 10, 15, 110, 115, 120, 125, 130, 100
INSERT = 1
NULL_SCALE = 0xFFFFFFFF
# A feature's identifier is unique among all units: the unit's row and the record in
# FIDN, its column in FIDS (z9 rows and columns take 9 bits).
RCID_BITS = 23


def u8(v):
    return struct.pack('<B', v)


def u16(v):
    return struct.pack('<H', v)


def u32(v):
    return struct.pack('<I', v)


def i32(v):
    return struct.pack('<i', v)


def f64(v):
    return struct.pack('<d', v)


def text(s):
    return str(s).encode('utf-8') + UT


def _leader(record_length, interchange, leader_id, base, size_len, size_pos):
    if interchange:
        head = f'{record_length:05d}3LE1 09{base:05d} ! '
    else:
        head = f'{record_length:05d} D     {base:05d}   '
    return (head + f'{size_len}{size_pos}04').encode('ascii')


def _record(fields, interchange=False):
    """One ISO 8211 record: leader, directory, then the fields."""
    body = b''
    entries = []
    for tag, data in fields:
        if not interchange:
            data += FT
        entries.append((tag, len(data), len(body)))
        body += data
    size_len = max(1, len(str(max((e[1] for e in entries), default=0))))
    size_pos = max(1, len(str(max((e[2] for e in entries), default=0))))
    if not interchange:
        size_len, size_pos = max(size_len, 5), max(size_pos, 5)
    directory = b''.join(f'{t}{n:0{size_len}d}{p:0{size_pos}d}'.encode('ascii') for t, n, p in entries) + FT
    base = 24 + len(directory)
    if not interchange and base + len(body) > MAX_RECORD:
        raise ValueError(f'record of {base + len(body)} bytes')
    return _leader(base + len(body), interchange, None, base, size_len, size_pos) + directory + body


def descriptive_record(tags):
    tree = ''.join(a + b for a, b in FIELD_TREE if a in tags and b in tags)
    fields = [('0000', b'0000;&   ' + UT + tree.encode('ascii') + FT)]
    for tag in tags:
        controls, name, array, fmt = FIELD_DEFINITIONS[tag]
        fields.append(
            (
                tag,
                controls.encode('ascii')
                + name.encode('ascii')
                + UT
                + array.encode('ascii')
                + UT
                + fmt.encode('ascii')
                + FT,
            )
        )
    return _record(fields, interchange=True)


# ---------------------------------------------------------------------------
# From S-57 layers to S-101 features

# S-57 classes whose catalogue alias is ambiguous or missing.
CLASS_CHOICES = {
    'ADMARE': 'AdministrationArea',
    'BRIDGE': 'Bridge',
    'CTNARE': 'CautionArea',
    'TSELNE': 'SeparationZoneOrLine',
    'TSEZNE': 'SeparationZoneOrLine',
}
# CATMOR values (S-57) to the S-101 feature types MORFAC became.
MOORING_FEATURES = {1: 'Dolphin', 2: 'Dolphin', 3: 'Bollard', 5: 'Pile', 6: 'MooringTrot', 7: 'MooringBuoy'}
# Classes whose position carries a topmark (TOPMAR is a complex attribute in S-101).
TOPMARK_CARRIERS = {
    'BCNCAR', 'BCNISD', 'BCNLAT', 'BCNSAW', 'BCNSPP',
    'BOYCAR', 'BOYINB', 'BOYISD', 'BOYLAT', 'BOYSAW', 'BOYSPP',
    'LITFLT', 'LITVES',
}  # fmt: skip
# Classes S-101 replaces with meta features this writer makes itself.
SKIPPED_CLASSES = {'M_COVR', 'M_QUAL', 'M_NSYS', 'M_NPUB', 'M_SREL', 'M_ACCY', 'M_CSCL', 'M_HOPA', 'M_SDAT', 'M_VDAT'}
# Dangers whose S-101 portrayal needs the depth around them.
DANGERS = {'Wreck', 'Obstruction', 'UnderwaterAwashRock'}


def default_clearance_depth(props, surrounding):
    """The depth S-52's DEPVAL02 and OBSTRN04 give a danger with no sounding, which S-101
    expects the producer to state: the portrayal rules stop on a danger without either."""
    watlev = _int(props.get('WATLEV'))
    if surrounding is not None and watlev == 3 and _int(props.get('EXPSOU')) in (1, 3):
        return surrounding
    if _int(props.get('CATOBS')) == 6 or watlev == 3:
        return 0.01
    if watlev == 5:
        return 0
    return -15


# S-57 attributes with no meaning in S-101 or carried elsewhere.
SKIPPED_ATTRIBUTES = {
    'OBJL',
    'RCID',
    'PRIM',
    'LNAM',
    'SCAMIN',
    'DEPTH',
    'NOBJNM',
    'NINFOM',
    'TXTDSC',
    'NTXTDS',
    'PICREP',
}
# Simple S-57 attributes S-101 folds into one complex attribute each; the
# attributes listed together fill the same instance.
FOLDED = {
    'OBJNAM': ('featureName', 'name'),
    'INFORM': ('information', 'text'),
    'DATSTA': ('fixedDateRange', 'dateStart'),
    'DATEND': ('fixedDateRange', 'dateEnd'),
    'PERSTA': ('periodicDateRange', 'dateStart'),
    'PEREND': ('periodicDateRange', 'dateEnd'),
    'ORIENT': ('orientation', 'orientationValue'),
    'HORCLR': ('horizontalClearanceFixed', 'horizontalClearanceValue'),
    'VERCLR': ('verticalClearanceFixed', 'verticalClearanceValue'),
    'VERCOP': ('verticalClearanceOpen', 'verticalClearanceValue'),
    'VERCCL': ('verticalClearanceClosed', 'verticalClearanceValue'),
    'VERCSA': ('verticalClearanceSafe', 'verticalClearanceValue'),
    'LITCHR': ('rhythmOfLight', 'lightCharacteristic'),
    'SIGGRP': ('rhythmOfLight', 'signalGroup'),
    'SIGPER': ('rhythmOfLight', 'signalPeriod'),
}
# Sub-attributes a complex attribute must carry, with the value this writer gives them.
COMPLEX_DEFAULTS = {
    'featureName': (('language', LANGUAGE), ('nameUsage', '1')),
    'information': (('language', LANGUAGE),),
}
# The S-57 list attributes that S-101 pairs into one complex instance per entry.
SURFACE_CHARACTERISTICS = ('NATSUR', 'natureOfSurface'), ('NATQUA', 'natureOfSurfaceQualifyingTerms')


class Attr:
    """One attribute instance: a simple value, or a complex one's sub-attributes in order."""

    __slots__ = ('code', 'value', 'subs')

    def __init__(self, code, value=None, subs=None):
        self.code, self.value, self.subs = code, value, subs

    def key(self):
        return (self.code, self.value, tuple(s.key() for s in self.subs) if self.subs else None)


def s57_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value).split(',') if v.strip()]


def number_text(value):
    x = float(value)
    return str(int(x)) if x.is_integer() else repr(round(x, 6))


def encode_value(kind, value, permitted):
    """An S-57 value in S-101's text encoding, or None where it has no S-101 equivalent."""
    try:
        if kind in ('enumeration', 'integer'):
            n = int(float(value))
            return str(n) if not permitted or n in permitted else None
        if kind == 'real':
            return number_text(value)
        if kind == 'boolean':
            return None
        if kind == 'S100_TruncatedDate':
            digits = ''.join(c for c in str(value) if c.isdigit() or c == '-')
            return digits.ljust(8, '-')[:8] if digits else None
        if kind in ('text', 'URI', 'URL', 'S100_CodeList'):
            return str(value) if str(value) else None
    except (TypeError, ValueError):
        return None
    return None


class Mapper:
    def __init__(self, catalogue):
        self.fc = catalogue

    def feature_type(self, acronym, props, geometry_type):
        if acronym in SKIPPED_CLASSES:
            return None
        if acronym == 'MORFAC':
            code = MOORING_FEATURES.get(
                _int(props.get('CATMOR')), 'MooringArea' if geometry_type == 'surface' else 'Bollard'
            )
        elif acronym == 'LIGHTS':
            code = 'LightSectored' if props.get('SECTR1') not in (None, '') else 'LightAllAround'
        else:
            code = CLASS_CHOICES.get(acronym) or self.fc.feature_for(acronym)
        feature = self.fc.features.get(code)
        if feature is None or geometry_type not in feature['primitives']:
            return None
        return code

    def attributes(self, code, props):
        """The S-101 attributes of feature type `code` from S-57 properties."""
        binds = self.fc.features[code]['binds']
        out = []
        folded = {}
        for acronym, value in props.items():
            if acronym in SKIPPED_ATTRIBUTES or value is None or value == '':
                continue
            if acronym in FOLDED:
                parent, sub = FOLDED[acronym]
                # A sectored light's rhythm goes into each sector's characteristics instead.
                if parent in binds and not (code == 'LightSectored' and parent == 'rhythmOfLight'):
                    folded.setdefault(parent, {})[sub] = value
                continue
            if acronym in ('NATSUR', 'NATQUA', 'SECTR1', 'SECTR2', 'COLOUR', 'LITVIS', 'VALNMR') and self._special(
                code, acronym
            ):
                continue
            for attr in self._generic(code, binds, acronym, value):
                out.append(attr)
        for parent in sorted(folded):
            out.extend(self._complex(parent, folded[parent], binds))
        if 'surfaceCharacteristics' in binds:
            out.extend(self._surface_characteristics(props))
        if code == 'LightSectored':
            out.extend(self._sector_characteristics(props))
        return out

    @staticmethod
    def _special(code, acronym):
        if acronym in ('NATSUR', 'NATQUA'):
            return True
        return code == 'LightSectored'

    def _generic(self, code, binds, acronym, value):
        for target in self.fc.alias_of.get(('attr', acronym), []):
            if target in binds and target in self.fc.simple:
                return self._simple(target, value, binds)
            if target in self.fc.simple:
                for parent in self.fc.parents.get(target, []):
                    if parent in binds and len(self.fc.complex[parent]) == 1:
                        return self._complex(parent, {target: value}, binds)
        return []

    def _simple(self, target, value, binds, permitted=None):
        upper, allowed = binds.get(target, (None, set()))
        kind = self.fc.simple[target]
        values = s57_list(value) if kind == 'enumeration' else [value]
        out = []
        for v in values:
            encoded = encode_value(kind, v, permitted if permitted is not None else allowed)
            if encoded is not None and (upper is None or len(out) < upper):
                out.append(Attr(target, encoded))
        return out

    def _sub(self, parent, sub, value):
        kind = self.fc.simple.get(sub)
        if kind is None or sub not in self.fc.complex[parent]:
            return []
        values = s57_list(value) if kind == 'enumeration' else [value]
        return [Attr(sub, e) for e in (encode_value(kind, v, None) for v in values) if e is not None]

    def _complex(self, parent, subs, binds):
        if parent not in binds:
            return []
        children = []
        for sub, value in subs.items():
            children.extend(self._sub(parent, sub, value))
        if not children:
            return []
        for sub, value in COMPLEX_DEFAULTS.get(parent, ()):
            if sub in self.fc.complex[parent] and not any(c.code == sub for c in children):
                children.append(Attr(sub, value))
        order = self.fc.complex[parent]
        children.sort(key=lambda c: order.index(c.code))
        return [Attr(parent, subs=children)]

    def _surface_characteristics(self, props):
        lists = {sub: s57_list(props.get(acronym)) for acronym, sub in SURFACE_CHARACTERISTICS}
        out = []
        for i in range(max((len(v) for v in lists.values()), default=0)):
            subs = []
            for sub, values in lists.items():
                if i < len(values):
                    subs.extend(self._sub('surfaceCharacteristics', sub, values[i]))
            if subs:
                out.append(Attr('surfaceCharacteristics', subs=subs))
        return out

    def _sector_characteristics(self, props):
        sector = []
        for acronym, sub in (('COLOUR', 'colour'), ('LITVIS', 'lightVisibility')):
            sector.extend(self._sub('lightSector', sub, props.get(acronym)))
        limits = []
        for acronym, sub in (('SECTR1', 'sectorLimitOne'), ('SECTR2', 'sectorLimitTwo')):
            if props.get(acronym) not in (None, ''):
                limits.append(Attr(sub, subs=[Attr('sectorBearing', number_text(props[acronym]))]))
        if len(limits) == 2 and 'sectorLimit' in self.fc.complex.get('lightSector', []):
            sector.append(Attr('sectorLimit', subs=limits))
        if props.get('VALNMR') not in (None, ''):
            sector.extend(self._sub('lightSector', 'valueOfNominalRange', props['VALNMR']))
        order = self.fc.complex.get('lightSector', [])
        sector.sort(key=lambda c: order.index(c.code) if c.code in order else len(order))
        rhythm = []
        for acronym, sub in (('LITCHR', 'lightCharacteristic'), ('SIGGRP', 'signalGroup'), ('SIGPER', 'signalPeriod')):
            if props.get(acronym) not in (None, ''):
                rhythm.extend(self._sub('sectorCharacteristics', sub, props[acronym]))
        if not sector and not rhythm:
            return []
        subs = rhythm + ([Attr('lightSector', subs=sector)] if sector else [])
        order = self.fc.complex['sectorCharacteristics']
        subs.sort(key=lambda c: order.index(c.code))
        return [Attr('sectorCharacteristics', subs=subs)]

    def topmark(self, props):
        subs = []
        for acronym, sub in (('COLOUR', 'colour'), ('COLPAT', 'colourPattern'), ('TOPSHP', 'topmarkDaymarkShape')):
            subs.extend(self._sub('topmark', sub, props.get(acronym)))
        order = self.fc.complex['topmark']
        subs.sort(key=lambda c: order.index(c.code))
        return Attr('topmark', subs=subs) if any(s.code == 'topmarkDaymarkShape' for s in subs) else None


def _int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Geometry


# The scale minimums S-101 allows (its display scale bands).
SCALE_MINIMUMS = (
    10_000_000,
    3_500_000,
    1_500_000,
    700_000,
    350_000,
    180_000,
    90_000,
    45_000,
    22_000,
    12_000,
    8_000,
    4_000,
    3_000,
    2_000,
    1_000,
)


def scale_minimum(minzoom, latitude):
    """The scaleMinimum of a feature tiled from `minzoom`: the first S-101 band at or
    larger than the zoom's scale, so the cell shows it no sooner than the tiles do."""
    if minzoom is None:
        return None
    scale = ZOOM0_SCALE_DENOMINATOR * math.cos(math.radians(latitude)) / 2 ** int(minzoom)
    return next((band for band in SCALE_MINIMUMS if band <= scale), SCALE_MINIMUMS[-1])


def to_int(x, y):
    return round(y * CMF_XY), round(x * CMF_XY)


def ring_coords(ring):
    out = []
    for i in range(ring.GetPointCount()):
        p = to_int(ring.GetX(i), ring.GetY(i))
        if not out or out[-1] != p:
            out.append(p)
    return out


def signed_area(coords):
    """Twice the area in the (x, y) plane; negative for clockwise. Coordinates are (y, x)."""
    return sum(x0 * y1 - x1 * y0 for (y0, x0), (y1, x1) in itertools.pairwise(coords))


def parts(geom, kind):
    flat = ogr.GT_Flatten(geom.GetGeometryType())
    if flat in (ogr.wkbMultiPolygon, ogr.wkbMultiLineString, ogr.wkbMultiPoint, ogr.wkbGeometryCollection):
        for i in range(geom.GetGeometryCount()):
            yield from parts(geom.GetGeometryRef(i), kind)
    elif kind == 'surface' and flat == ogr.wkbPolygon:
        yield geom
    elif kind == 'curve' and flat == ogr.wkbLineString:
        yield geom
    elif kind == 'point' and flat == ogr.wkbPoint:
        yield geom


GEOMETRY_TYPES = {
    'Point': 'point',
    'LineString': 'curve',
    'MultiLineString': 'curve',
    'Polygon': 'surface',
    'MultiPolygon': 'surface',
}


class Cell:
    """The records of one S-101 cell, built feature by feature."""

    def __init__(self, mapper, unit, vertical_datum):
        self.mapper = mapper
        self.unit = unit
        self.vertical_datum = vertical_datum
        self.points = {}  # (y, x) -> rcid, isolated points
        self.nodes = {}  # (y, x) -> rcid, curve ends
        self.point_order = []
        self.multipoint_list = []
        self.curves = []
        self.composites = []
        self.surfaces = []
        self.features = []
        self.codes = {'ATCS': {}, 'FTCS': {}}

    def code(self, table, name):
        codes = self.codes[table]
        if name not in codes:
            codes[name] = len(codes) + 1
        return codes[name]

    def _point(self, table, coord):
        if coord not in table:
            table[coord] = len(self.point_order) + 1
            self.point_order.append(coord)
        return table[coord]

    def point(self, lon, lat):
        return (PT, self._point(self.points, to_int(lon, lat)), 1)

    def curve(self, coords):
        """The curves drawing a line, split so no record outgrows ISO 8211's five-digit length."""
        if len(coords) < 2:
            return []
        rcids = []
        step = MAX_CURVE_POINTS - 1
        for i in range(0, len(coords) - 1, step):
            piece = coords[i : i + step + 1]
            start = self._point(self.nodes, piece[0])
            if piece[0] == piece[-1]:
                ptas = [(start, 3)]
            else:
                ptas = [(start, 1), (self._point(self.nodes, piece[-1]), 2)]
            self.curves.append((ptas, piece))
            rcids.append(len(self.curves))
        return rcids

    def surface(self, polygon):
        rings = []
        for i in range(polygon.GetGeometryCount()):
            coords = ring_coords(polygon.GetGeometryRef(i))
            if len(coords) < 4 or coords[0] != coords[-1] or signed_area(coords) == 0:
                if i == 0:
                    return None
                continue
            exterior = i == 0
            # Exterior rings run clockwise, interior ones anticlockwise (S-100 Part 10a, 10a-5.8.2.5);
            # a ring is stored in that direction, so its curves are all used forwards.
            if (signed_area(coords) < 0) != exterior:
                coords = coords[::-1]
            rings.append((coords, exterior))
        step = MAX_CURVE_POINTS - 1
        if len(rings) > MAX_RINGS or any(math.ceil((len(c) - 1) / step) > MAX_RING_CURVES for c, _ in rings):
            return None
        self.surfaces.append([(*self.ring(coords), 1, 1 if exterior else 2) for coords, exterior in rings])
        return (SU, len(self.surfaces), 1)

    def ring(self, coords):
        """A ring as one curve, or as a composite of the curves it is split into: each ring is one RIAS entry."""
        rcids = self.curve(coords)
        if len(rcids) == 1:
            return CU, rcids[0]
        self.composites.append(rcids)
        return CC, len(self.composites)

    def multipoints(self, coords):
        """Soundings as multipoints of at most MAX_MULTIPOINT points each."""
        refs = []
        for i in range(0, len(coords), MAX_MULTIPOINT):
            self.multipoint_list.append(coords[i : i + MAX_MULTIPOINT])
            refs.append((MP, len(self.multipoint_list), 1))
        return refs

    def add(self, code, attrs, spatial, smin):
        # S-101 2.0 keeps the scale minimum on the feature; the spatial association's is not used.
        if smin is not None and 'scaleMinimum' in self.mapper.fc.features[code]['binds']:
            attrs = [*attrs, Attr('scaleMinimum', str(smin))]
        self.features.append((code, attrs, spatial))

    def records(self, title, issued):
        fields = []
        out = []
        tags = set()

        def rec(fs):
            tags.update(t for t, _ in fs)
            out.append(fs)

        ndatum = 2
        datum = self.vertical_datum if self.vertical_datum in VERTICAL_DATUM_NAMES else LOCAL_DATUM
        rec(
            [
                ('CSID', u8(CS) + u32(1) + u8(ndatum)),
                ('CRSH', u8(1) + u8(1) + u8(1) + text('WGS84') + text('4326') + u8(2) + text('')),
                ('CRSH', u8(2) + u8(5) + u8(3) + text(VERTICAL_DATUM_NAMES[datum]) + text('') + u8(255) + text('')),
                ('CSAX', u8(12) + u8(4)),
                ('VDAT', text(VERTICAL_DATUM_NAMES[datum]) + text(str(datum)) + u8(2) + text('')),
            ]
        )
        for rcid, (y, x) in enumerate(self.point_order, 1):
            rec([('PRID', u8(PT) + u32(rcid) + u16(1) + u8(INSERT)), ('C2IT', i32(y) + i32(x))])
        for rcid, coords in enumerate(self.multipoint_list, 1):
            rec(
                [
                    ('MRID', u8(MP) + u32(rcid) + u16(1) + u8(INSERT)),
                    ('C3IL', u8(2) + b''.join(i32(y) + i32(x) + i32(z) for y, x, z in coords)),
                ]
            )
        for rcid, (ptas, coords) in enumerate(self.curves, 1):
            rec(
                [
                    ('CRID', u8(CU) + u32(rcid) + u16(1) + u8(INSERT)),
                    ('PTAS', b''.join(u8(PT) + u32(p) + u8(topi) for p, topi in ptas)),
                    ('SEGH', u8(4)),
                    ('C2IL', b''.join(i32(y) + i32(x) for y, x in coords)),
                ]
            )
        for rcid, curves in enumerate(self.composites, 1):
            rec(
                [
                    ('CCID', u8(CC) + u32(rcid) + u16(1) + u8(INSERT)),
                    ('CUCO', b''.join(u8(CU) + u32(c) + u8(1) for c in curves)),
                ]
            )
        for rcid, rings in enumerate(self.surfaces, 1):
            rec(
                [
                    ('SRID', u8(SU) + u32(rcid) + u16(1) + u8(INSERT)),
                    (
                        'RIAS',
                        b''.join(u8(rnm) + u32(rid) + u8(o) + u8(use) + u8(INSERT) for rnm, rid, o, use in rings),
                    ),
                ]
            )
        if len(self.features) >= 1 << RCID_BITS:
            raise ValueError(f'{len(self.features)} features do not fit the feature identifiers')
        for rcid, (code, attrs, spatial) in enumerate(self.features, 1):
            fs = [
                ('FRID', u8(FT_RECORD) + u32(rcid) + u16(self.code('FTCS', code)) + u16(1) + u8(INSERT)),
                ('FOID', u16(PRODUCER_AGENCY) + u32(self.unit.y << RCID_BITS | rcid) + u16(self.unit.x)),
            ]
            rows = self.attr_rows(attrs)
            if rows:
                fs.append(('ATTR', rows))
            if spatial:
                fs.append(
                    (
                        'SPAS',
                        b''.join(
                            u8(rrnm) + u32(rrid) + u8(ornt) + u32(NULL_SCALE) + u32(NULL_SCALE) + u8(INSERT)
                            for rrnm, rrid, ornt in spatial
                        ),
                    )
                )
            rec(fs)
        counts = (
            0,
            len(self.point_order),
            len(self.multipoint_list),
            len(self.curves),
            len(self.composites),
            len(self.surfaces),
            len(self.features),
        )
        head = [
            (
                'DSID',
                u8(DS)
                + u32(1)
                + text('S-100 Part 10a')
                + text('5.2')
                + text('INT.IHO.S-101.2.0')
                + text('2.0')
                + text('1')
                + text(dataset_name(self.unit.id))
                + text(title)
                + issued.strftime('%Y%m%d').encode('ascii')
                + text('EN')
                + text('')
                + text('1.0')
                + u8(14)
                + u8(18),
            ),
            (
                'DSSI',
                f64(0) + f64(0) + f64(0) + u32(CMF_XY) + u32(CMF_XY) + u32(CMF_Z) + b''.join(u32(n) for n in counts),
            ),
        ]
        for table, code_tag in (('ATCS', 'ATCS'), ('FTCS', 'FTCS')):
            head.append((code_tag, b''.join(text(name) + u16(n) for name, n in self.codes[table].items())))
        tags.update(t for t, _ in head)
        fields.append(head)
        order = [t for t in FIELD_DEFINITIONS if t in tags]
        return [descriptive_record(order)] + [_record(fs) for fs in fields + out]

    def attr_rows(self, attrs):
        rows = []
        counters = {}

        def add(attr, parent_row):
            key = (parent_row, attr.code)
            counters[key] = counters.get(key, 0) + 1
            rows.append([attr.code, counters[key], parent_row, attr.value])
            row = len(rows)
            for sub in attr.subs or ():
                add(sub, row)

        for attr in attrs:
            add(attr, 0)
        return b''.join(
            u16(self.code('ATCS', code)) + u16(atix) + u16(paix) + u8(INSERT) + text('' if value is None else value)
            for code, atix, paix, value in rows
        )


# ---------------------------------------------------------------------------


def read_layers(geojson_dir):
    """Each feature as (layer, properties, GeoJSON geometry, tippecanoe minzoom)."""
    for name in sorted(os.listdir(geojson_dir)):
        if not name.endswith('.geojson'):
            continue
        with open(os.path.join(geojson_dir, name), encoding='utf-8') as fh:
            collection = json.load(fh)
        for feat in collection['features']:
            zooms = feat.get('tippecanoe') or {}
            # A chart object that ends below the last zoom gives way to a larger scale
            # chart's there, which the cell holds instead: one dataset may not hold both.
            if feat.get('geometry') and zooms.get('maxzoom', MAX_ZOOM) >= MAX_ZOOM:
                yield name[: -len('.geojson')], feat['properties'], feat['geometry'], zooms.get('minzoom')


def ogr_geometry(geometry):
    geom = ogr.CreateGeometryFromJson(json.dumps(geometry))
    # Depth bands on the chart grid touch themselves at corners: GEOS says why for each.
    gdal.PushErrorHandler('CPLQuietErrorHandler')
    try:
        return geom if geom.IsValid() else geom.MakeValid()
    finally:
        gdal.PopErrorHandler()


UNSURVEYED_DEPTH = 0


class DepthAreas:
    """The depth areas a danger lies in, for the depth around it."""

    def __init__(self):
        self.areas = []

    def add(self, geom, drval1):
        self.areas.append((geom.GetEnvelope(), geom, drval1))

    def under(self, danger):
        """The minimum depths of the depth and dredged areas the danger lies in. An
        area danger lies in those it overlaps: one it only touches is beside it."""
        x0, x1, y0, y1 = danger.GetEnvelope()
        area = danger.GetDimension() == 2
        return [
            drval1
            for (minx, maxx, miny, maxy), geom, drval1 in self.areas
            if minx <= x1
            and x0 <= maxx
            and miny <= y1
            and y0 <= maxy
            and geom.Intersects(danger)
            and (not area or geom.Intersection(danger).GetArea() > 0)
        ]


NATSUR_CORAL = '14'
# Drying beats always under water: a merged reef keeps its most dangerous level.
REEF_WATLEV_ORDER = (4, 3)


def is_reef(name, props, kind):
    return name == 'OBSTRN' and kind == 'surface' and NATSUR_CORAL in s57_list(props.get('NATSUR'))


def merge_reefs(pieces):
    """One danger per reef, with the pieces it was joined from. The reef maps' reefs come cut where the depths show
    water over them, and S-101 marks each piece in water deeper than the safety
    contour as an isolated danger: thousands of symbols where a few hundred
    reefs lie. The pieces of a reef are joined, nothing is left out."""
    # Clipping can split a piece; each part belongs to the reef it lies in.
    pieces = [(part.Clone(), props) for geom, props in pieces for part in parts(geom, 'surface')]
    if not pieces:
        return []
    union = ogr.Geometry(ogr.wkbMultiPolygon)
    for geom, _ in pieces:
        union.AddGeometry(geom)
    union = union.UnionCascaded()
    envelopes = [(geom.GetEnvelope(), geom, props) for geom, props in pieces]
    out = []
    for reef in parts(union, 'surface'):
        x0, x1, y0, y1 = reef.GetEnvelope()
        members = [
            (geom, props)
            for (minx, maxx, miny, maxy), geom, props in envelopes
            if minx <= x1
            and x0 <= maxx
            and miny <= y1
            and y0 <= maxy
            and geom.Intersects(reef)
            and geom.Intersection(reef).GetArea() > 0
        ]
        levels = {_int(props.get('WATLEV')) for _, props in members}
        watlev = next((w for w in REEF_WATLEV_ORDER if w in levels), None)
        props = dict(max(members, key=lambda m: m[0].GetArea())[1])
        if watlev:
            props['WATLEV'] = watlev
        out.append((reef.Clone(), props, members))
    return out


def write_cell(geojson_dir, out, unit, vertical_datum, attribution, catalogue, issued=None):
    mapper = Mapper(catalogue)
    cell = Cell(mapper, unit, vertical_datum)
    minlon, minlat, maxlon, maxlat = unit.bounds
    box = ogr.CreateGeometryFromWkt(
        f'POLYGON(({minlon!r} {minlat!r},{maxlon!r} {minlat!r},{maxlon!r} {maxlat!r},'
        f'{minlon!r} {maxlat!r},{minlon!r} {minlat!r}))'
    )
    latitude = max(abs(minlat), abs(maxlat))
    depth_areas = DepthAreas()

    def danger_depths(code, props, geom):
        binds = catalogue.features[code]['binds']
        depths = depth_areas.under(geom)
        out = []
        if 'surroundingDepth' in binds:
            # The S-101 DCEG takes the deeper area, and 0 where none is charted (unsurveyed).
            out.append(Attr('surroundingDepth', number_text(max(depths, default=UNSURVEYED_DEPTH))))
        if props.get('VALSOU') is None and 'defaultClearanceDepth' in binds:
            # S-52 takes the shallowest area.
            shallowest = min(depths, default=None)
            out.append(Attr('defaultClearanceDepth', number_text(default_clearance_depth(props, shallowest))))
        return out

    def add_parts(code, attrs, geom, kind, smin):
        added = True
        if kind == 'surface':
            # A merged reef's union puts vertices off the cell's grid; rounding them alone can make it invalid.
            geom = geom.SetPrecision(1 / CMF_XY)
        for part in parts(geom, kind):
            if kind == 'curve':
                spatial = [(CU, rcid, 1) for rcid in cell.curve(ring_coords(part))]
            else:
                spatial = cell.surface(part)
                spatial = [spatial] if spatial else None
            if spatial:
                cell.add(code, attrs, spatial, smin)
            else:
                added = False
        return added

    def add_danger(code, props, geom, kind, smin):
        attrs = mapper.attributes(code, props) + danger_depths(code, props, geom)
        return add_parts(code, attrs, geom, kind, smin)

    dangers = []
    reef_pieces = {}

    topmarks = {}
    lights = {}
    points = []
    soundings = {}
    skipped = {}
    for name, props, geometry, minzoom in read_layers(geojson_dir):
        kind = GEOMETRY_TYPES.get(geometry['type'])
        if kind is None:
            continue
        smin = scale_minimum(minzoom, latitude)
        if kind == 'point':
            # build_unit wrote only the points this unit owns.
            lon, lat = geometry['coordinates'][:2]
            if name == 'TOPMAR':
                topmark = mapper.topmark(props)
                if topmark:
                    topmarks[to_int(lon, lat)] = topmark
            elif name == 'SOUNDG':
                if minzoom is not None and minzoom > SOUNDING_MAX_ZOOM:
                    continue
                depth = props.get('DEPTH', props.get('VALSOU'))
                if depth is not None and 'Sounding' in catalogue.features:
                    attrs = mapper.attributes('Sounding', props)
                    key = (tuple(a.key() for a in attrs), smin)
                    y, x = to_int(lon, lat)
                    soundings.setdefault(key, (attrs, smin, []))[2].append((y, x, round(float(depth) * CMF_Z)))
            else:
                points.append((name, props, lon, lat, smin))
            continue
        code = mapper.feature_type(name, props, kind)
        if code is None:
            skipped[name] = skipped.get(name, 0) + 1
            continue
        try:
            geom = ogr_geometry(geometry).Intersection(box)
        except RuntimeError:
            # GEOS refuses a few rings MakeValid leaves; the MBTiles keeps them.
            skipped[name] = skipped.get(name, 0) + 1
            continue
        if geom is not None and not geom.IsEmpty():
            # On the cell's integer coordinates; snapping can make a valid ring touch itself.
            geom = geom.SetPrecision(1 / CMF_XY)
        if geom is None or geom.IsEmpty():
            continue
        if name in ('DEPARE', 'DRGARE') and props.get('DRVAL1') is not None:
            depth_areas.add(geom, props['DRVAL1'])
        if is_reef(name, props, kind):
            reef_pieces.setdefault((code, smin), []).append((geom, props))
            continue
        if code in DANGERS:
            # Their depth comes from the depth areas, which may come later.
            dangers.append((code, props, geom, kind, smin))
            continue
        add_parts(code, mapper.attributes(code, props), geom, kind, smin)
    for code, props, geom, kind, smin in dangers:
        add_danger(code, props, geom, kind, smin)
    for (code, smin), pieces in reef_pieces.items():
        for reef, props, members in merge_reefs(pieces):
            # A reef too large for one surface record keeps its pieces.
            if not add_danger(code, props, reef, 'surface', smin):
                for geom, piece_props in members:
                    add_danger(code, piece_props, geom, 'surface', smin)
    for name, props, lon, lat, smin in points:
        code = mapper.feature_type(name, props, 'point')
        if code is None:
            skipped[name] = skipped.get(name, 0) + 1
            continue
        attrs = mapper.attributes(code, props)
        at = to_int(lon, lat)
        if code == 'LightSectored' and at in lights:
            # S-57 has one light per sector; S-101 one light with all its sectors.
            lights[at][0].extend(a for a in attrs if a.code == 'sectorCharacteristics')
            continue
        if name in TOPMARK_CARRIERS and at in topmarks and 'topmark' in catalogue.features[code]['binds']:
            attrs.append(topmarks[at])
        if code in DANGERS:
            attrs.extend(danger_depths(code, props, ogr.CreateGeometryFromWkt(f'POINT ({lon!r} {lat!r})')))
        if code == 'LightSectored':
            # Added once all its sectors are in.
            lights[at] = (attrs, lon, lat, smin)
            continue
        cell.add(code, attrs, [cell.point(lon, lat)], smin)
    for attrs, lon, lat, smin in lights.values():
        cell.add('LightSectored', attrs, [cell.point(lon, lat)], smin)
    for attrs, smin, coords in soundings.values():
        for ref in cell.multipoints(coords):
            cell.add('Sounding', attrs, [ref], smin)
    add_meta_features(cell, box, vertical_datum, attribution)
    title = f'Open Data Charts {unit.id} (not for navigation)'
    records = cell.records(title, issued or date.today())
    tmp = out + '.tmp'
    with open(tmp, 'wb') as fh:
        for record in records:
            fh.write(record)
    os.replace(tmp, out)
    return {'features': len(cell.features), 'skipped': skipped}


def add_meta_features(cell, box, vertical_datum, attribution):
    datum = vertical_datum if vertical_datum in VERTICAL_DATUM_NAMES else LOCAL_DATUM
    polygon = box.GetGeometryRef(0) if ogr.GT_Flatten(box.GetGeometryType()) != ogr.wkbPolygon else box
    information = Attr(
        'information', subs=[Attr('language', LANGUAGE), Attr('text', f'{NOT_FOR_NAVIGATION} {attribution}'.strip())]
    )
    surface = cell.surface(polygon)
    for code, attrs in (
        (
            'DataCoverage',
            [
                Attr('maximumDisplayScale', str(MAXIMUM_DISPLAY_SCALE)),
                Attr('minimumDisplayScale', str(MINIMUM_DISPLAY_SCALE)),
                Attr('optimumDisplayScale', str(OPTIMUM_DISPLAY_SCALE)),
                information,
            ],
        ),
        ('SoundingDatum', [Attr('verticalDatum', str(datum))]),
        ('VerticalDatumOfData', [Attr('verticalDatum', str(datum))]),
    ):
        if code in cell.mapper.fc.features:
            cell.add(code, attrs, [surface], None)


def main():
    geojson_dir, out, unit_id, vertical_datum, attribution = sys.argv[1:6]
    datum = None if vertical_datum == '-' else int(vertical_datum)
    summary = write_cell(geojson_dir, out, Unit.parse(unit_id), datum, attribution, Catalogue(catalogue_path()))
    print(f'{unit_id}: {summary["features"]} S-101 features; left out: {summary["skipped"] or "none"}')


if __name__ == '__main__':
    main()
