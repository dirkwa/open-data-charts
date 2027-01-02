"""Each built unit as IHO S-101 ENC cells (ISO/IEC 8211, S-100 Part 10a),
from the S-57 layers odc.build_unit wrote for it, in one zip: an overview
cell over the unit's z9 tile for 1:1 500 000 to 1:90 000, generalised
(odc.s101_overview), and a detail cell for each z12 tile with more than land in it
for 1:90 000 to 1:4 000, in full detail. A plotter portrays only the cells
of the scale it shows, each small enough to portray on a boat's computer.

Usage: python3 -m odc.s101 <geojson dir> <out.zip> <unit id> <vertical datum or -> <attribution>

GDAL reads S-101 but does not write it, so the cell is encoded here. Each
S-57 class and attribute becomes the S-101 feature type or attribute the
S-101 feature catalogue names it as an alias of; the few the catalogue splits
or folds into complex attributes are mapped by hand. The catalogue is IHO
material: it is read from OpenS100 at a pinned commit when a unit is built
and never kept in this repository.
"""

import functools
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
import zipfile
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from osgeo import gdal, ogr, osr

from odc import build_unit, s101_overview, seamarks
from odc.grid import GRID_STEP, MAX_ZOOM, UNIT_ZOOM, Unit, mercator_pixel, tile_lat, tile_lon
from odc.shom import USER_AGENT
from odc.tile import TILES_ONLY

ogr.UseExceptions()

ASSET_SUFFIX = '.s101.zip'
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
NOTHING = ()  # a surface rounding left without area
MAX_SURFACE_SPLITS = 12  # quarters of quarters: 4**12 pieces at most
MAX_RING_CURVES = 10_000  # 6 bytes each in a composite curve's CUCO
# Not an IHO producer: S-62 has no code for open data, and nothing reads it as one.
PRODUCER_AGENCY = 0
LANGUAGE = 'eng'
# Scale denominator of a 256 px Web Mercator tile at zoom 0 on the equator, with the
# CSS pixel (1/96 inch) plotters size S-101 symbols by and take a display scale from.
ZOOM0_SCALE_DENOMINATOR = 591658710.9091313
# The detail cells' tiles, and the last zoom the overview cell stands for.
DETAIL_ZOOM = 12
OVERVIEW_MAX_ZOOM = DETAIL_ZOOM
# S-101 display scales (DCEG 2.0, clause 2.2.3) as (minimum, optimum, maximum):
# the overview from z9 to z12, the detail cells from there to z17. At 1:90 000
# (between z12 and z13) a plotter changes from the one to the others.
OVERVIEW_SCALES = (1_500_000, 180_000, 90_000)
DETAIL_SCALES = (90_000, 22_000, 4_000)
SCALE_ATTRIBUTES = ('minimumDisplayScale', 'optimumDisplayScale', 'maximumDisplayScale')
# Douglas-Peucker tolerance for the overview's other lines and areas: about a
# third of a pixel at 1:90 000.
OVERVIEW_TOLERANCE = 0.8 * GRID_STEP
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


@dataclass(frozen=True)
class CellTile:
    """The Web-Mercator tile a cell covers, and the display scales it is for."""

    z: int
    x: int
    y: int

    @property
    def scales(self):
        return OVERVIEW_SCALES if self.z == UNIT_ZOOM else DETAIL_SCALES

    @property
    def bounds(self):
        """(minlon, minlat, maxlon, maxlat)."""
        return (
            tile_lon(self.x, self.z),
            tile_lat(self.y + 1, self.z),
            tile_lon(self.x + 1, self.z),
            tile_lat(self.y, self.z),
        )

    @property
    def dataset(self):
        """S-101 datasets are named 101, a four-character producer code, then free text."""
        return f'101ODCXZ{self.z}-{self.x}-{self.y}.000'

    def owns(self, lon, lat):
        """Points inside the tile; each point on the earth has one owner (as Unit.owns)."""
        minlon, minlat, maxlon, maxlat = self.bounds
        return minlon <= lon < maxlon and minlat < lat <= maxlat

    def identifier(self, rcid):
        """A feature's FIDN and FIDS, unique among all cells: the tile's row and the record
        in FIDN, its column in FIDS, with the top bit telling detail cells from overviews."""
        return self.y << RCID_BITS | rcid, self.x | (DETAIL_FLAG if self.z == DETAIL_ZOOM else 0)

    @classmethod
    def parse(cls, dataset):
        z, x, y = dataset[len('101ODCXZ') : -len('.000')].split('-')
        return cls(int(z), int(x), int(y))


def overview_tile(unit):
    return CellTile(UNIT_ZOOM, unit.x, unit.y)


def detail_tiles(unit):
    shift = DETAIL_ZOOM - UNIT_ZOOM
    return [
        CellTile(DETAIL_ZOOM, (unit.x << shift) + dx, (unit.y << shift) + dy)
        for dy in range(1 << shift)
        for dx in range(1 << shift)
    ]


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
        self.information = {
            _text(it, 'f:code'): _attribute_bindings(it) for it in root.iter(f'{{{FC_NS["f"]}}}S100_FC_InformationType')
        }
        for ft in root.iter(f'{{{FC_NS["f"]}}}S100_FC_FeatureType'):
            code = _text(ft, 'f:code')
            links = {}
            for b in ft.findall('f:informationBinding', FC_NS):
                link = (b.find('f:association', FC_NS).get('ref'), b.find('f:role', FC_NS).get('ref'))
                for info in b.findall('f:informationType', FC_NS):
                    links[info.get('ref')] = link
            self.features[code] = {
                'binds': _attribute_bindings(ft),
                'primitives': {p.text for p in ft.findall('f:permittedPrimitives', FC_NS)},
                'information': links,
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


def _attribute_bindings(element):
    binds = {}
    for b in element.findall('f:attributeBinding', FC_NS):
        upper = b.find('f:multiplicity/b:upper', FC_NS)
        binds[b.find('f:attribute', FC_NS).get('ref')] = (
            None if upper is None or upper.get('infinite') == 'true' else int(upper.text),
            {int(v.text) for v in b.findall('f:permittedValues/f:value', FC_NS)},
        )
    return binds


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
    'IRID': ('1100;&   ', 'Information Type Record Identifier', 'RCNM!RCID!NITC!RVER!RUIN', '(b11,b14,2b12,b11)'),
    'FRID': ('1100;&   ', 'Feature Type Record Identifier', 'RCNM!RCID!NFTC!RVER!RUIN', '(b11,b14,2b12,b11)'),
    'FOID': ('1100;&   ', 'Feature Object Identifier', 'AGEN!FIDN!FIDS', '(b12,b14,b12)'),
    'ATTR': ('2600;&%/G', 'Attribute', '*NATC!ATIX!PAIX!ATIN!ATVL', '(3b12,b11,A)'),
    'INAS': (
        '3600;&   ',
        'Information Association',
        'RRNM!RRID!NIAC!NARC!IUIN\\\\*NATC!ATIX!PAIX!ATIN!ATVL',
        '(b11,b14,2b12,b11,(3b12,b11,A))',
    ),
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
    ('IRID', 'ATTR'),
    ('FRID', 'FOID'),
    ('FRID', 'ATTR'),
    ('FRID', 'INAS'),
    ('FRID', 'SPAS'),
]

# Record names (RCNM).
DS, CS, PT, MP, CU, CC, SU, FT_RECORD, IR = 10, 15, 110, 115, 120, 125, 130, 100, 150
INSERT = 1
NULL_SCALE = 0xFFFFFFFF
# Record bits of FIDN, under the tile's row (12 bits at z12).
RCID_BITS = 20
DETAIL_FLAG = 0x8000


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
# S-57 attributes that S-101 keeps on an information type, for a feature type without them.
LINKED_ATTRIBUTES = {'COMCHA': 'ContactDetails'}
# The S-57 list attributes that S-101 pairs into one complex instance per entry.
SURFACE_CHARACTERISTICS = ('NATSUR', 'natureOfSurface'), ('NATQUA', 'natureOfSurfaceQualifyingTerms')


class Attr:
    """One attribute instance: a simple value, or a complex one's sub-attributes in order."""

    __slots__ = ('code', 'value', 'subs')

    def __init__(self, code, value=None, subs=None):
        self.code, self.value, self.subs = code, value, subs

    def key(self):
        return (self.code, self.value, tuple(s.key() for s in self.subs) if self.subs else None)


class Info:
    """An information type instance a feature links to: its type, the association and role, its attributes."""

    __slots__ = ('code', 'association', 'role', 'attrs')

    def __init__(self, code, association, role, attrs):
        self.code, self.association, self.role, self.attrs = code, association, role, attrs

    def key(self):
        return (self.code, self.association, self.role, tuple(a.key() for a in self.attrs))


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
            if acronym in LINKED_ATTRIBUTES:
                out.extend(self._linked(code, acronym, value))
                continue
            if acronym in FOLDED:
                parent, sub = FOLDED[acronym]
                # A calling-in point binds the orientation itself, not the complex one.
                if parent not in binds and sub in binds:
                    out.extend(self._generic(code, binds, acronym, value))
                    continue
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

    def _linked(self, code, acronym, value):
        """A text attribute on the feature where its type binds it, else on the information type it links to."""
        feature = self.fc.features[code]
        info = LINKED_ATTRIBUTES[acronym]
        for target in self.fc.alias_of.get(('attr', acronym), []):
            values = [Attr(target, v) for v in s57_list(value)]
            if target in feature['binds']:
                return values
            if info in feature['information'] and target in self.fc.information.get(info, {}):
                association, role = feature['information'][info]
                return [Info(info, association, role, values)] if values else []
        return []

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

    def __init__(self, mapper, tile, vertical_datum):
        self.mapper = mapper
        self.tile = tile
        self.vertical_datum = vertical_datum
        self.points = {}  # (y, x) -> rcid, isolated points
        self.nodes = {}  # (y, x) -> rcid, curve ends
        self.point_order = []
        self.multipoint_list = []
        self.curves = []
        self.composites = []
        self.surfaces = []
        self.features = []
        self.information = {}  # Info.key() -> (rcid, Info)
        self.codes = {'ATCS': {}, 'ITCS': {}, 'FTCS': {}, 'IACS': {}, 'ARCS': {}}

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
        """The surface's reference; NOTHING when rounding onto the cell's grid leaves no
        area, None when it is too large for one record."""
        rings = []
        for i in range(polygon.GetGeometryCount()):
            coords = ring_coords(polygon.GetGeometryRef(i))
            if len(coords) < 4 or coords[0] != coords[-1] or signed_area(coords) == 0:
                if i == 0:
                    return NOTHING
                continue
            exterior = i == 0
            # Exterior rings run clockwise, interior ones anticlockwise (S-100 Part 10a, 10a-5.8.2.5);
            # a ring is stored in that direction, so its curves are all used forwards.
            if (signed_area(coords) < 0) != exterior:
                coords = coords[::-1]
            rings.append((coords, exterior))
        if not rings:
            # Rounding onto the cell's grid can leave a polygon with no rings at all.
            return NOTHING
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
        links = [self.info(a) for a in attrs if isinstance(a, Info)]
        attrs = [a for a in attrs if not isinstance(a, Info)]
        # S-101 2.0 keeps the scale minimum on the feature; the spatial association's is not used.
        if smin is not None and 'scaleMinimum' in self.mapper.fc.features[code]['binds']:
            attrs = [*attrs, Attr('scaleMinimum', str(smin))]
        self.features.append((code, attrs, spatial, links))

    def info(self, info):
        """The information record for info, one per distinct content in the cell."""
        key = info.key()
        if key not in self.information:
            self.information[key] = (len(self.information) + 1, info)
        return self.information[key]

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
        for rcid, info in self.information.values():
            fs = [('IRID', u8(IR) + u32(rcid) + u16(self.code('ITCS', info.code)) + u16(1) + u8(INSERT))]
            rows = self.attr_rows(info.attrs)
            if rows:
                fs.append(('ATTR', rows))
            rec(fs)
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
        for rcid, (code, attrs, spatial, links) in enumerate(self.features, 1):
            fidn, fids = self.tile.identifier(rcid)
            fs = [
                ('FRID', u8(FT_RECORD) + u32(rcid) + u16(self.code('FTCS', code)) + u16(1) + u8(INSERT)),
                ('FOID', u16(PRODUCER_AGENCY) + u32(fidn) + u16(fids)),
            ]
            rows = self.attr_rows(attrs)
            if rows:
                fs.append(('ATTR', rows))
            for irid, info in links:
                fs.append(
                    (
                        'INAS',
                        u8(IR)
                        + u32(irid)
                        + u16(self.code('IACS', info.association))
                        + u16(self.code('ARCS', info.role))
                        + u8(INSERT),
                    )
                )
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
            len(self.information),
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
                + text(self.tile.dataset)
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
        for table in ('ATCS', 'ITCS', 'FTCS', 'IACS', 'ARCS'):
            if table in ('ATCS', 'FTCS') or self.codes[table]:
                head.append((table, b''.join(text(name) + u16(n) for name, n in self.codes[table].items())))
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
        if not name.endswith('.geojson') or TILES_ONLY in name:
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
    # Depth bands on the chart grid touch themselves at corners.
    return valid(ogr.CreateGeometryFromJson(json.dumps(geometry)))


def valid(geom):
    # GEOS says why for each invalid geometry; quietly repaired here.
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


# A reef mapped without a sounding is charted as the shallow water it is, a depth
# area, so S-101 draws the safety contour around it instead of an isolated danger
# on every piece; one smaller than this is a coral head, a danger of its own.
REEF_DEPTH_AREA_MIN_M2 = 2500
# A smaller piece of a reef's zone this close to a reef charted as shallow water is
# that reef's edge, kept apart from it by a few metres where the maps were
# simplified and cut along the depths: it is charted as shallow water too.
REEF_EDGE_GAP_M = 50
REEF_ZONE_INFORMS = {f'{zone}: {build_unit.ACA_SRC}' for zone in build_unit.ACA_REEF_ZONES}
# build_unit cuts an OSM reef's edge off at REEF_MATCH_DEG from the mapped reef.
OSM_REEF_EDGE_GAP_M = REEF_EDGE_GAP_M + build_unit.REEF_MATCH_DEG * s101_overview.METRES_PER_DEGREE
SLIVER_M2 = 100
# Covers and uncovers: drying, as build_unit charts drying banks.
DRYING_REEF_DEPTHS = (build_unit.DRYING_DRVAL1, 0.0)
# Always under water: build_unit charts a reef so only where the depths show less
# than this much water over it, or none at all.
SUBMERGED_REEF_DEPTHS = (0.0, build_unit.REEF_UNDER_WATER_M)
REEF_DEPTHS = {4: DRYING_REEF_DEPTHS, 3: SUBMERGED_REEF_DEPTHS}


def area_m2(geom):
    x0, x1, y0, y1 = geom.GetEnvelope()
    return geom.GetArea() * s101_overview.METRES_PER_DEGREE**2 * math.cos(math.radians((y0 + y1) / 2))


def reef_depth_areas(reef, members, min_m2=REEF_DEPTH_AREA_MIN_M2):
    """The reef as depth areas (DRVAL1, DRVAL2, geometry), drying where a piece
    covers and uncovers, or None where it stays a danger: a coral head, a piece
    with a sounding or one of another water level."""
    levels = {_int(props.get('WATLEV')) for _, props in members}
    if (
        not levels <= set(REEF_DEPTHS)
        or any(props.get('VALSOU') is not None for _, props in members)
        or area_m2(reef) < min_m2
    ):
        return None
    dry = ogr.Geometry(ogr.wkbMultiPolygon)
    for geom, props in members:
        if _int(props.get('WATLEV')) == 4:
            dry.AddGeometry(geom)
    dry = dry.UnionCascaded().Intersection(reef) if dry.GetGeometryCount() else None
    wet = reef.Difference(dry) if dry is not None else reef
    out = []
    for (drval1, drval2), geom in ((DRYING_REEF_DEPTHS, dry), (SUBMERGED_REEF_DEPTHS, wet)):
        if geom is not None and not geom.IsEmpty():
            out += [(drval1, drval2, part.Clone()) for part in parts(geom, 'surface')]
    return out


def judge_reefs(merged):
    """Each merged reef with its depth areas, or None where it stays a danger.
    A small piece of a reef zone or an OSM reef's edge beside a reef charted as
    shallow water is charted as shallow water too."""
    judged = [(reef, props, members, reef_depth_areas(reef, members)) for reef, props, members in merged]
    shallow = [(reef.GetEnvelope(), reef) for reef, _, _, areas in judged if areas is not None]
    out = []
    for reef, props, members, areas in judged:
        gap = edge_gap(members)
        if areas is None and gap is not None and near_any(reef, shallow, gap):
            areas = reef_depth_areas(reef, members, min_m2=0)
        out.append((reef, props, members, areas))
    return out


def edge_gap(members):
    """How far off a reef charted as shallow water this reef may lie and still be
    its edge, or None where it is a reef of its own."""
    informs = {p.get('INFORM') for _, p in members}
    if informs <= REEF_ZONE_INFORMS:
        return REEF_EDGE_GAP_M
    if informs <= REEF_ZONE_INFORMS | {build_unit.OSM_REEF_EDGE_SRC}:
        return OSM_REEF_EDGE_GAP_M
    return None


def near_any(geom, others, gap_m):
    x0, x1, y0, y1 = geom.GetEnvelope()
    lat = round((y0 + y1) / 2, 2)
    dy = gap_m / s101_overview.METRES_PER_DEGREE
    dx = dy / math.cos(math.radians(lat))
    here = None
    for (minx, maxx, miny, maxy), other in others:
        if minx - dx <= x1 and x0 <= maxx + dx and miny - dy <= y1 and y0 <= maxy + dy:
            if here is None:
                here = in_metres(geom, lat)
            if in_metres(other, lat).Distance(here) <= gap_m:
                return True
    return False


def in_metres(geom, lat):
    """The geometry on a plane in metres, true to scale near the latitude, as area_m2 measures."""
    out = geom.Clone()
    out.Transform(equirectangular(lat))
    return out


# Pieces of reef zones that stay dangers lie in groups along the reefs, and each
# would draw an isolated danger symbol of its own. Pieces within this gap of each
# other are charted as one foul area: wider in the overview cell, where 1 mm of
# screen is up to 90 m and their symbols would overlap anyway. The area joins each
# two such pieces with the hull around them. A point of a hull lies within
# gap + 3 x the pieces' extent of both pieces, whole, so only pieces small enough
# to keep that within REEF_FOUL_REACH_M are joined; it stays below the units'
# build margin, more than 750 m wide where reef zones occur (tropical latitudes),
# so units beside each other chart the same area at their seam.
REEF_FOUL_GAP_M = 200
OVERVIEW_REEF_FOUL_GAP_M = 500
REEF_FOUL_REACH_M = 740
CATOBS_FOUL_AREA = 6
REEF_FOUL_INFORM = f'Scattered coral pieces, charted as one foul area: {build_unit.ACA_SRC}'


def extent_m(geom):
    """The diagonal of the geometry's envelope, in metres."""
    x0, x1, y0, y1 = geom.GetEnvelope()
    width = (x1 - x0) * math.cos(math.radians((y0 + y1) / 2))
    return math.hypot(width, y1 - y0) * s101_overview.METRES_PER_DEGREE


def foul_areas(dangers, gap_m):
    """The dangers grouped by the gap: (geometry, members) for each foul area of two
    or more of them, and the dangers left on their own. Each danger is (reef, props, members)."""
    reefs = [reef for reef, _, _ in dangers]
    envelopes = [reef.GetEnvelope() for reef in reefs]
    dy = gap_m / s101_overview.METRES_PER_DEGREE
    group = list(range(len(dangers)))

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    widest = (REEF_FOUL_REACH_M - gap_m) / 3
    small = [extent_m(reef) <= widest for reef in reefs]
    links = {}
    for i, j in itertools.combinations(range(len(dangers)), 2):
        if not (small[i] and small[j]):
            continue
        (ax0, ax1, ay0, ay1), (bx0, bx1, by0, by1) = envelopes[i], envelopes[j]
        if by0 - dy > ay1 or ay0 - dy > by1:
            continue
        # Measured on the plane of the pair's own latitude, as near_any does, so every unit measures it alike.
        lat = round((min(ay0, by0) + max(ay1, by1)) / 2, 2)
        dx = dy / math.cos(math.radians(lat))
        if bx0 - dx > ax1 or ax0 - dx > bx1:
            continue
        if in_metres(reefs[i], lat).Distance(in_metres(reefs[j], lat)) <= gap_m:
            group[root(j)] = root(i)
            # A hull is the same on any equirectangular plane, so it is taken in degrees.
            links.setdefault(i, []).append(union([reefs[i], reefs[j]]).ConvexHull())
    members = {}
    for i in range(len(dangers)):
        members.setdefault(root(i), []).append(i)
    groups, alone = [], []
    for inside in members.values():
        if len(inside) < 2:
            alone.append(dangers[inside[0]])
            continue
        area = union([reefs[i] for i in inside] + [hull for i in inside for hull in links.get(i, ())])
        groups.append((valid(area), [m for i in inside for m in dangers[i][2]]))
    return groups, alone


def foul_area_props(watlev):
    # Every attribute is the same for each part of the area, whichever unit charts it.
    return {'CATOBS': CATOBS_FOUL_AREA, 'WATLEV': watlev, 'NATSUR': NATSUR_CORAL, 'INFORM': REEF_FOUL_INFORM}


@functools.cache
def equirectangular(lat):
    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    plane = osr.SpatialReference()
    radius = s101_overview.METRES_PER_DEGREE * 180 / math.pi
    plane.ImportFromProj4(f'+proj=eqc +lat_ts={lat} +lon_0=0 +R={radius} +units=m +no_defs')
    return osr.CoordinateTransformation(wgs84, plane)


def carve(geom, holes):
    """The area outside the holes, or None. The skin of the earth never overlaps."""
    x0, x1, y0, y1 = geom.GetEnvelope()
    near = ogr.Geometry(ogr.wkbMultiPolygon)
    for (minx, maxx, miny, maxy), hole in holes:
        if minx <= x1 and x0 <= maxx and miny <= y1 and y0 <= maxy and hole.Intersects(geom):
            for part in parts(hole, 'surface'):
                near.AddGeometry(part)
    if not near.GetGeometryCount():
        return geom
    rest = ogr.Geometry(ogr.wkbMultiPolygon)
    for part in parts(geom.Difference(near.UnionCascaded()), 'surface'):
        rest.AddGeometry(part)
    if not rest.GetGeometryCount():
        return None
    rest = rest.SetPrecision(1 / CMF_XY)
    return None if rest.IsEmpty() else rest


def give_slivers(geom, drval1, reefs):
    """The area without the slivers its carving left, each handed to a reef it touches
    that is no deeper than the area (minimum depth drval1, None for an area without one).
    A reef's edge follows the depth contours it was cut along, so carving it out leaves
    strips a few metres wide that would only be noise; the reef takes them, as it reads
    the same or shallower."""
    if geom is None:
        return None
    kept = ogr.Geometry(ogr.wkbMultiPolygon)
    for part in parts(geom, 'surface'):
        if area_m2(part) >= SLIVER_M2 or not hand_over(part, drval1, reefs):
            kept.AddGeometry(part)
    return kept if kept.GetGeometryCount() else None


def hand_over(sliver, drval1, reefs):
    x0, x1, y0, y1 = sliver.GetEnvelope()
    for shape, reef_drval1, slivers in reefs:
        if drval1 is not None and reef_drval1 > drval1:
            continue
        minx, maxx, miny, maxy = shape.geom.GetEnvelope()
        if minx <= x1 and x0 <= maxx and miny <= y1 and y0 <= maxy and shape.geom.Distance(sliver) <= 1 / CMF_XY:
            slivers.append(sliver.Clone())
            return True
    return False


def union(geoms):
    whole = ogr.Geometry(ogr.wkbMultiPolygon)
    for geom in geoms:
        for part in parts(geom, 'surface'):
            whole.AddGeometry(part)
    rest = ogr.Geometry(ogr.wkbMultiPolygon)
    for part in parts(whole.UnionCascaded(), 'surface'):
        rest.AddGeometry(part)
    return rest.SetPrecision(1 / CMF_XY)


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


@dataclass
class Shape:
    """A line or area feature, cut to the unit and on the cells' precision."""

    layer: str
    code: str
    attrs: list
    geom: object
    kind: str
    smin: int | None
    minzoom: int | None
    # A merged reef too large for one surface record falls back to its pieces.
    pieces: list = field(default_factory=list)
    # Charted from scattered reef pieces, grouped for the detail cells; the overview groups its own.
    scattered_reef: bool = False


@dataclass
class Spot:
    code: str
    attrs: list
    lon: float
    lat: float
    smin: int | None
    minzoom: int | None


@dataclass
class Content:
    """A unit's features, ready to be cut into cells."""

    mapper: Mapper
    shapes: list = field(default_factory=list)
    spots: list = field(default_factory=list)
    # (attributes, scale minimum, minzoom, lon, lat, depth in CMF_Z units)
    soundings: list = field(default_factory=list)
    # The skin of the earth as build_unit wrote it, (layer, properties, geometry), for the overview.
    skin: list = field(default_factory=list)
    contour_depths: set = field(default_factory=set)
    # The scattered reef pieces as the overview cell charts them.
    overview_reefs: list = field(default_factory=list)
    skipped: dict = field(default_factory=dict)


def box_polygon(minlon, minlat, maxlon, maxlat):
    return ogr.CreateGeometryFromWkt(
        f'POLYGON(({minlon!r} {minlat!r},{maxlon!r} {minlat!r},{maxlon!r} {maxlat!r},'
        f'{minlon!r} {maxlat!r},{minlon!r} {minlat!r}))'
    )


def quarters(polygon):
    x0, x1, y0, y1 = polygon.GetEnvelope()
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    for a, b, c, d in ((x0, xm, y0, ym), (xm, x1, y0, ym), (x0, xm, ym, y1), (xm, x1, ym, y1)):
        quarter = cut(polygon, ogr.CreateGeometryFromWkt(f'POLYGON (({a} {c}, {b} {c}, {b} {d}, {a} {d}, {a} {c}))'))
        if quarter is not None:
            yield quarter


def cut(geom, box):
    """The geometry inside the box, on the cells' integer coordinates, or None."""
    geom = geom.Intersection(box)
    if geom is not None and not geom.IsEmpty():
        geom = on_cell_grid(geom)
    return None if geom is None or geom.IsEmpty() else geom


def on_cell_grid(geom):
    # Snapping can make a valid ring touch itself, which snap rounding
    # repairs. GEOS's snap rounding fails on some valid rings that double back
    # on themselves by less than a cell unit; those are rounded vertex by
    # vertex and repaired, which keeps the same area.
    try:
        return geom.SetPrecision(1 / CMF_XY)
    except RuntimeError:
        rounded = valid(geom.SetPrecision(1 / CMF_XY, ogr.GEOS_PREC_NO_TOPO))
        return seamarks.parts_of_dimension(rounded, geom.GetDimension())


def read_unit(geojson_dir, unit, catalogue):
    """The unit's S-57 layers as S-101 features, cut to the unit."""
    mapper = Mapper(catalogue)
    content = Content(mapper)
    box = box_polygon(*unit.bounds)
    latitude = max(abs(unit.bounds[1]), abs(unit.bounds[3]))
    depth_areas = DepthAreas()
    skipped = content.skipped

    def skip(name):
        skipped[name] = skipped.get(name, 0) + 1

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

    def danger(name, code, props, geom, kind, smin, minzoom):
        attrs = mapper.attributes(code, props) + danger_depths(code, props, geom)
        return Shape(name, code, attrs, geom, kind, smin, minzoom)

    dangers = []
    # The skin of the earth in the unit, with each depth area's minimum depth.
    skin = []
    reef_pieces = {}
    topmarks = {}
    lights = {}
    points = []
    berth_areas = []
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
                    content.soundings.append((attrs, smin, minzoom, lon, lat, round(float(depth) * CMF_Z)))
            else:
                points.append((name, props, lon, lat, smin, minzoom))
            continue
        if name == 'DEPCNT' and props.get('VALDCO') is not None:
            content.contour_depths.add(float(props['VALDCO']))
        code = mapper.feature_type(name, props, kind)
        if code is None:
            skip(name)
            continue
        try:
            raw = ogr_geometry(geometry)
            geom = cut(raw, box)
        except RuntimeError:
            # GEOS refuses a few rings MakeValid leaves; the MBTiles keeps them.
            skip(name)
            continue
        # The overview is generalised over the unit's build box, so it needs the skin beyond the unit too.
        if kind == 'surface' and name in s101_overview.SKIN_LAYERS:
            content.skin.append((name, props, raw))
        if is_reef(name, props, kind):
            # Judged on the build box, pieces beyond this unit included, so a reef across
            # the unit's edge is judged on the same pieces as in the unit beside it.
            reef_pieces.setdefault((code, smin, minzoom), []).append((raw, props))
            continue
        if geom is None:
            continue
        if name == 'ACHBRT' and kind == 'surface':
            # Only an area the cell carries stands in for its point.
            berth_areas.append((props.get('OBJNAM'), raw, minzoom))
        if code in DANGERS:
            # Their depth comes from the depth areas, which may come later.
            dangers.append((name, code, props, geom, kind, smin, minzoom))
            continue
        shape = Shape(name, code, mapper.attributes(code, props), geom, kind, smin, minzoom)
        content.shapes.append(shape)
        if kind == 'surface' and name in s101_overview.SKIN_LAYERS:
            skin.append((shape, props.get('DRVAL1') if name in ('DEPARE', 'DRGARE') else None))
    reef_dangers = []
    reef_areas = []
    for (code, smin, minzoom), pieces in reef_pieces.items():
        for reef, props, members, areas in judge_reefs(merge_reefs(pieces)):
            if areas is None:
                reef_dangers.append((code, smin, minzoom, reef, props, members))
                continue
            for drval1, drval2, area in areas:
                depths = {'DRVAL1': drval1, 'DRVAL2': drval2}
                content.skin.append(('DEPARE', depths, area))
                geom = cut(area, box)
                if geom is not None:
                    reef_areas.append((geom, depths))
    land = [(shape.geom.GetEnvelope(), shape.geom) for shape, _ in skin if shape.layer == 'LNDARE']
    holes = []
    reefs = []
    for geom, depths in reef_areas:
        geom = carve(geom, land)
        if geom is not None:
            code = mapper.feature_type('DEPARE', depths, 'surface')
            shape = Shape('DEPARE', code, mapper.attributes(code, depths), geom, 'surface', None, None)
            content.shapes.append(shape)
            holes.append((geom.GetEnvelope(), geom))
            reefs.append((shape, depths['DRVAL1'], []))
    for shape, drval1 in skin:
        if shape.layer != 'LNDARE':
            carved = carve(shape.geom, holes)
            if carved is not shape.geom:
                carved = give_slivers(carved, drval1, reefs)
            shape.geom = carved
        if shape.geom is None:
            content.shapes.remove(shape)
        elif drval1 is not None:
            depth_areas.add(shape.geom, drval1)
    for shape, drval1, slivers in reefs:
        if slivers:
            shape.geom = union([shape.geom, *slivers])
        depth_areas.add(shape.geom, drval1)
    for args in dangers:
        content.shapes.append(danger(*args))

    def reef_danger(code, smin, minzoom, reef, props, members):
        geom = cut(reef, box)
        if geom is None:
            return None
        shape = danger('OBSTRN', code, props, geom, 'surface', smin, minzoom)
        pieces = ((cut(g, box), p) for g, p in members)
        shape.pieces = [danger('OBSTRN', code, p, g, 'surface', smin, minzoom) for g, p in pieces if g is not None]
        return shape

    def foul_area(code, smin, minzoom, watlev, area):
        geom = cut(area, box)
        geom = geom and carve(geom, land)
        geom = geom and carve(geom, holes)
        return geom and danger('OBSTRN', code, foul_area_props(watlev), geom, 'surface', smin, minzoom)

    # Pieces of one water level are grouped together: drying pieces and those always under water stay apart.
    scattered = {}
    for code, smin, minzoom, reef, props, members in reef_dangers:
        if edge_gap(members) == REEF_EDGE_GAP_M and all(p.get('VALSOU') is None for _, p in members):
            key = (code, smin, minzoom, _int(props.get('WATLEV')))
            scattered.setdefault(key, []).append((reef, props, members))
        else:
            shape = reef_danger(code, smin, minzoom, reef, props, members)
            if shape:
                content.shapes.append(shape)
    for (code, smin, minzoom, watlev), group in scattered.items():
        for gap, shapes in ((REEF_FOUL_GAP_M, content.shapes), (OVERVIEW_REEF_FOUL_GAP_M, content.overview_reefs)):
            areas, alone = foul_areas(group, gap)
            made = [foul_area(code, smin, minzoom, watlev, area) for area, _ in areas]
            made += [reef_danger(code, smin, minzoom, *reef) for reef in alone]
            for shape in made:
                if shape:
                    shape.scattered_reef = True
                    shapes.append(shape)
    for name, props, lon, lat, smin, minzoom in points:
        if name == 'ACHBRT' and charted_as_area(props, lon, lat, minzoom, berth_areas):
            continue
        code = mapper.feature_type(name, props, 'point')
        if code is None:
            skip(name)
            continue
        attrs = mapper.attributes(code, props)
        at = to_int(lon, lat)
        if code == 'LightSectored' and at in lights:
            # S-57 has one light per sector; S-101 one light with all its sectors.
            lights[at].attrs.extend(a for a in attrs if a.code == 'sectorCharacteristics')
            continue
        if name in TOPMARK_CARRIERS and at in topmarks and 'topmark' in catalogue.features[code]['binds']:
            attrs.append(topmarks[at])
        if code in DANGERS:
            attrs.extend(danger_depths(code, props, ogr.CreateGeometryFromWkt(f'POINT ({lon!r} {lat!r})')))
        spot = Spot(code, attrs, lon, lat, smin, minzoom)
        if code == 'LightSectored':
            # Its sectors still to come go into the same light.
            lights[at] = spot
        content.spots.append(spot)
    return content


def charted_as_area(props, lon, lat, minzoom, areas):
    """Whether an anchor berth point is also charted as the area around it.

    Shom charts some berths both ways, the point with its radius. S-101 draws
    the berth's symbol and name for each, so the area alone keeps them, where
    it is charted from the point's zoom on, so the overview keeps one of them.
    """
    name = props.get('OBJNAM')
    if not name:
        return False
    at = ogr.CreateGeometryFromWkt(f'POINT ({lon!r} {lat!r})')
    return any(
        area_name == name and (area_minzoom or 0) <= (minzoom or 0) and area.Contains(at)
        for area_name, area, area_minzoom in areas
    )


def shown_in_overview(minzoom):
    return minzoom is None or minzoom <= OVERVIEW_MAX_ZOOM


def overview(content, unit):
    """The unit's content for its overview cell: what the tiles show up to
    OVERVIEW_MAX_ZOOM, with generalised areas and contours."""
    mapper = content.mapper
    out = Content(mapper, skipped=content.skipped)
    box = box_polygon(*unit.bounds)

    def simplified(shape):
        # Simplifying can leave a ring crossing itself or another, which GEOS cannot cut.
        try:
            geom = cut(valid(shape.geom.SimplifyPreserveTopology(OVERVIEW_TOLERANCE)), box)
        except RuntimeError:
            # GEOS refuses a few rings MakeValid leaves; the detail geometry stands.
            geom = shape.geom
        return geom and Shape(
            shape.layer,
            shape.code,
            shape.attrs,
            geom,
            shape.kind,
            shape.smin,
            shape.minzoom,
            [p for p in map(simplified, shape.pieces) if p],
        )

    for shape in [s for s in content.shapes if not s.scattered_reef] + content.overview_reefs:
        replaced = shape.layer == 'DEPCNT' or (shape.kind == 'surface' and shape.layer in s101_overview.SKIN_LAYERS)
        if not replaced and shown_in_overview(shape.minzoom):
            kept = simplified(shape)
            if kept:
                out.shapes.append(kept)
    areas, contours = s101_overview.generalise(content.skin, unit.build_box, content.contour_depths)
    for layer, props, geom in areas:
        code = mapper.feature_type(layer, props, 'surface')
        geom = cut(geom, box)
        if code and geom:
            out.shapes.append(Shape(layer, code, mapper.attributes(code, props), geom, 'surface', None, None))
    contour_code = mapper.feature_type('DEPCNT', {}, 'curve')
    for depth, line in contours:
        geom = cut(line, box)
        if contour_code and geom:
            attrs = mapper.attributes(contour_code, {'VALDCO': depth})
            out.shapes.append(Shape('DEPCNT', contour_code, attrs, geom, 'curve', None, None))
    out.spots = [s for s in content.spots if shown_in_overview(s.minzoom)]
    out.soundings = [s for s in content.soundings if shown_in_overview(s[2])]
    return out


def has_content(content, tile):
    """Whether the tile has more than land in it: water, or a feature on land the overview shows coarser."""
    box = box_polygon(*tile.bounds)
    minlon, minlat, maxlon, maxlat = tile.bounds
    for spot in content.spots:
        if tile.owns(spot.lon, spot.lat):
            return True
    for shape in content.shapes:
        if shape.layer == 'LNDARE':
            continue
        x0, x1, y0, y1 = shape.geom.GetEnvelope()
        if x0 <= maxlon and minlon <= x1 and y0 <= maxlat and minlat <= y1:
            inside = shape.geom.Intersection(box)
            if inside is not None and not inside.IsEmpty() and inside.GetDimension() >= shape.geom.GetDimension():
                return True
    return False


def write_cell(content, tile, out, vertical_datum, attribution, issued=None):
    """Encode the content inside the tile as the tile's S-101 cell."""
    cell = Cell(content.mapper, tile, vertical_datum)
    minlon, minlat, maxlon, maxlat = tile.bounds
    box = box_polygon(*tile.bounds)

    def inside(geom):
        x0, x1, y0, y1 = geom.GetEnvelope()
        if x1 < minlon or maxlon < x0 or y1 < minlat or maxlat < y0:
            return None
        if minlon <= x0 and x1 <= maxlon and minlat <= y0 and y1 <= maxlat:
            return geom
        return cut(geom, box)

    def add(shape):
        geom = inside(shape.geom)
        if geom is None:
            return True
        added = True
        if shape.kind == 'surface':
            # A merged reef's union puts vertices off the cell's grid; rounding them alone can make it invalid.
            geom = geom.SetPrecision(1 / CMF_XY)
        for part in parts(geom, shape.kind):
            if shape.kind == 'curve':
                spatial = [(CU, rcid, 1) for rcid in cell.curve(ring_coords(part))]
                cell.add(shape.code, shape.attrs, spatial, shape.smin)
            elif shape.pieces:
                spatial = cell.surface(part)
                if spatial:
                    cell.add(shape.code, shape.attrs, [spatial], shape.smin)
                elif spatial is not NOTHING:
                    added = False
            else:
                add_surface(shape, part, 0)
        return added

    def add_surface(shape, polygon, splits):
        spatial = cell.surface(polygon)
        if spatial:
            cell.add(shape.code, shape.attrs, [spatial], shape.smin)
        elif spatial is not NOTHING:
            if splits == MAX_SURFACE_SPLITS:
                raise ValueError(f'{shape.layer} too large for a surface record even in pieces')
            # Too large for one record: in quarters it stays the same area, as features beside each other.
            for quarter in quarters(polygon):
                for part in parts(quarter, 'surface'):
                    add_surface(shape, part, splits + 1)

    for shape in content.shapes:
        if not add(shape):
            for piece in shape.pieces:
                add(piece)
    for spot in content.spots:
        if tile.owns(spot.lon, spot.lat):
            cell.add(spot.code, spot.attrs, [cell.point(spot.lon, spot.lat)], spot.smin)
    soundings = {}
    for attrs, smin, _, lon, lat, depth in content.soundings:
        if tile.owns(lon, lat):
            y, x = to_int(lon, lat)
            key = (tuple(a.key() for a in attrs), smin)
            soundings.setdefault(key, (attrs, smin, []))[2].append((y, x, depth))
    for attrs, smin, coords in soundings.values():
        for ref in cell.multipoints(coords):
            cell.add('Sounding', attrs, [ref], smin)
    add_meta_features(cell, box, tile.scales, vertical_datum, attribution)
    title = f'Open Data Charts z{tile.z}-{tile.x}-{tile.y} (not for navigation)'
    records = cell.records(title, issued or date.today())
    tmp = out + '.tmp'
    with open(tmp, 'wb') as fh:
        for record in records:
            fh.write(record)
    os.replace(tmp, out)
    return len(cell.features)


def by_tile(items, positions, tiles):
    """The items each tile owns; an item in no tile of `tiles` is in none."""
    out = {tile: [] for tile in tiles}
    if not items:
        return out
    at = {(tile.x, tile.y): tile for tile in tiles}
    lon, lat = np.array(positions, np.float64).T
    px, py = mercator_pixel(lon, lat, DETAIL_ZOOM)
    for item, x, y, lo, la in zip(items, (px // 256).astype(int), (py // 256).astype(int), lon, lat, strict=True):
        # Rounding at a tile's edge may put the pixel in the neighbour of the tile that owns it.
        for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
            tile = at.get((x + dx, y + dy))
            if tile is not None and tile.owns(lo, la):
                out[tile].append(item)
                break
    return out


def write_cells(geojson_dir, out, unit, vertical_datum, attribution, catalogue, issued=None):
    """The unit's overview cell and its detail cells, in one zip at `out`."""
    issued = issued or date.today()
    content = read_unit(geojson_dir, unit, catalogue)
    cells = [(overview_tile(unit), overview(content, unit))]
    tiles = [tile for tile in detail_tiles(unit) if has_content(content, tile)]
    spots = by_tile(content.spots, [(s.lon, s.lat) for s in content.spots], tiles)
    soundings = by_tile(content.soundings, [(s[3], s[4]) for s in content.soundings], tiles)
    for tile in tiles:
        cells.append((tile, Content(content.mapper, content.shapes, spots[tile], soundings[tile])))
    summary = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_zip = out + '.tmp'
        with zipfile.ZipFile(tmp_zip, 'w', zipfile.ZIP_DEFLATED) as archive:
            for tile, cell_content in cells:
                path = os.path.join(tmp, tile.dataset)
                features = write_cell(cell_content, tile, path, vertical_datum, attribution, issued)
                info = zipfile.ZipInfo(tile.dataset, (issued.year, issued.month, issued.day, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(path, 'rb') as fh:
                    archive.writestr(info, fh.read())
                summary.append({'dataset': tile.dataset, 'features': features, 'bytes': os.path.getsize(path)})
                os.remove(path)
        os.replace(tmp_zip, out)
    return {'cells': summary, 'skipped': content.skipped}


def cell_entries(path):
    """The index entries of the cells in a unit's zip: each dataset's name,
    tile bounds, display scales, size and SHA-256."""
    entries = []
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            tile = CellTile.parse(info.filename)
            minimum, optimum, maximum = tile.scales
            entries.append(
                {
                    'dataset': info.filename,
                    'bbox': [round(v, 6) for v in tile.bounds],
                    'minimumDisplayScale': minimum,
                    'optimumDisplayScale': optimum,
                    'maximumDisplayScale': maximum,
                    'size': info.file_size,
                    'sha256': hashlib.sha256(archive.read(info)).hexdigest(),
                }
            )
    return entries


def add_meta_features(cell, box, scales, vertical_datum, attribution):
    datum = vertical_datum if vertical_datum in VERTICAL_DATUM_NAMES else LOCAL_DATUM
    information = Attr(
        'information', subs=[Attr('language', LANGUAGE), Attr('text', f'{NOT_FOR_NAVIGATION} {attribution}'.strip())]
    )
    surface = cell.surface(box)
    for code, attrs in (
        (
            'DataCoverage',
            [*(Attr(name, str(value)) for name, value in zip(SCALE_ATTRIBUTES, scales, strict=True)), information],
        ),
        ('SoundingDatum', [Attr('verticalDatum', str(datum))]),
        ('VerticalDatumOfData', [Attr('verticalDatum', str(datum))]),
    ):
        if code in cell.mapper.fc.features:
            cell.add(code, attrs, [surface], None)


def main():
    geojson_dir, out, unit_id, vertical_datum, attribution = sys.argv[1:6]
    datum = None if vertical_datum == '-' else int(vertical_datum)
    summary = write_cells(geojson_dir, out, Unit.parse(unit_id), datum, attribution, Catalogue(catalogue_path()))
    for cell in summary['cells']:
        print(f'{unit_id}: {cell["dataset"]} {cell["features"]} S-101 features, {cell["bytes"]} bytes')
    print(f'{unit_id}: left out: {summary["skipped"] or "none"}')


if __name__ == '__main__':
    main()
