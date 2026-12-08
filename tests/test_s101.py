import json
import struct

from odc import s101
from odc.grid import Unit

# A made-up catalogue in the S-100 feature catalogue's form: the S-101 one is
# IHO material and stays out of the repository.
SIMPLE = {
    'categoryOfLateralMark': ('enumeration', ['CATLAM']),
    'colour': ('enumeration', ['COLOUR']),
    'defaultClearanceDepth': ('real', []),
    'depthRangeMinimumValue': ('real', ['DRVAL1']),
    'language': ('text', []),
    'lightCharacteristic': ('enumeration', ['LITCHR']),
    'maximumDisplayScale': ('integer', []),
    'minimumDisplayScale': ('integer', []),
    'name': ('text', ['OBJNAM']),
    'nameUsage': ('enumeration', []),
    'optimumDisplayScale': ('integer', []),
    'restriction': ('enumeration', ['RESTRN']),
    'sectorBearing': ('real', []),
    'surroundingDepth': ('real', []),
    'text': ('text', ['INFORM']),
    'topmarkDaymarkShape': ('enumeration', ['TOPSHP']),
    'valueOfNominalRange': ('real', ['VALNMR']),
    'valueOfSounding': ('real', ['VALSOU']),
    'verticalDatum': ('enumeration', []),
    'waterLevelEffect': ('enumeration', ['WATLEV']),
}
COMPLEX = {
    'featureName': ['language', 'name', 'nameUsage'],
    'information': ['language', 'text'],
    'topmark': ['colour', 'topmarkDaymarkShape'],
    'sectorLimitOne': ['sectorBearing'],
    'sectorLimitTwo': ['sectorBearing'],
    'sectorLimit': ['sectorLimitOne', 'sectorLimitTwo'],
    'lightSector': ['colour', 'sectorLimit', 'valueOfNominalRange'],
    'sectorCharacteristics': ['lightCharacteristic', 'lightSector'],
}
FEATURES = {
    'DepthArea': (['DEPARE'], ['surface'], ['depthRangeMinimumValue']),
    'RestrictedArea': (['RESARE'], ['surface'], ['restriction', 'featureName', 'information']),
    'LateralBuoy': (['BOYLAT'], ['point'], ['categoryOfLateralMark', 'colour', 'topmark', 'featureName']),
    'LightSectored': ([], ['point'], ['sectorCharacteristics']),
    'LightAllAround': ([], ['point'], ['colour', 'rhythmOfLight']),
    'Wreck': (
        ['WRECKS'],
        ['point', 'surface'],
        ['valueOfSounding', 'waterLevelEffect', 'surroundingDepth', 'defaultClearanceDepth'],
    ),
    'Sounding': (['SOUNDG'], ['pointSet'], []),
    'DataCoverage': (
        [],
        ['surface'],
        ['maximumDisplayScale', 'minimumDisplayScale', 'optimumDisplayScale', 'information'],
    ),
    'SoundingDatum': ([], ['surface'], ['verticalDatum']),
    'VerticalDatumOfData': ([], ['surface'], ['verticalDatum']),
}
F = 'http://www.iho.int/S100FC/5.2'
B = 'http://www.iho.int/S100Base/5.0'


def binding(tag, ref, upper=None, permitted=()):
    upper_xml = '<b:upper infinite="true"/>' if upper is None else f'<b:upper>{upper}</b:upper>'
    values = ''.join(f'<f:value>{v}</f:value>' for v in permitted)
    permitted_xml = f'<f:permittedValues>{values}</f:permittedValues>' if permitted else ''
    return (
        f'<f:{tag}><f:multiplicity><b:lower>0</b:lower>{upper_xml}</f:multiplicity>'
        f'{permitted_xml}<f:attribute ref="{ref}"/></f:{tag}>'
    )


def catalogue(tmp_path):
    parts = [f'<f:S100_FC_FeatureCatalogue xmlns:f="{F}" xmlns:b="{B}">']
    for code, (kind, aliases) in SIMPLE.items():
        alias = ''.join(f'<f:alias>{a}</f:alias>' for a in aliases)
        parts.append(
            f'<f:S100_FC_SimpleAttribute><f:code>{code}</f:code>{alias}<f:valueType>{kind}</f:valueType></f:S100_FC_SimpleAttribute>'
        )
    for code, subs in COMPLEX.items():
        parts.append(
            f'<f:S100_FC_ComplexAttribute><f:code>{code}</f:code>'
            + ''.join(binding('subAttributeBinding', s, 1) for s in subs)
            + '</f:S100_FC_ComplexAttribute>'
        )
    for code, (aliases, primitives, attrs) in FEATURES.items():
        parts.append(
            f'<f:S100_FC_FeatureType><f:code>{code}</f:code>'
            + ''.join(f'<f:alias>{a}</f:alias>' for a in aliases)
            + ''.join(binding('attributeBinding', a, None if a in ('restriction', 'colour') else 1) for a in attrs)
            + ''.join(f'<f:permittedPrimitives>{p}</f:permittedPrimitives>' for p in primitives)
            + '</f:S100_FC_FeatureType>'
        )
    parts.append('</f:S100_FC_FeatureCatalogue>')
    path = tmp_path / 'fc.xml'
    path.write_text(''.join(parts))
    return s101.Catalogue(str(path))


def records(path):
    """Each ISO 8211 data record as a list of (tag, field bytes)."""
    data = path.read_bytes()
    out = []
    pos = 0
    first = True
    while pos < len(data):
        length = int(data[pos : pos + 5])
        leader = data[pos : pos + 24]
        base = int(leader[12:17])
        size_len, size_pos = int(leader[20:21]), int(leader[21:22])
        entry = 4 + size_len + size_pos
        directory = data[pos + 24 : pos + base - 1]
        fields = []
        for i in range(0, len(directory), entry):
            tag = directory[i : i + 4].decode()
            n = int(directory[i + 4 : i + 4 + size_len])
            at = int(directory[i + 4 + size_len : i + entry])
            fields.append((tag, data[pos + base + at : pos + base + at + n]))
        assert length <= s101.MAX_RECORD
        if not first:
            out.append(fields)
        first = False
        pos += length
    return out


def code_table(field):
    table = {}
    rest = field
    while rest and rest != s101.FT:
        name, rest = rest.split(s101.UT, 1)
        table[struct.unpack('<H', rest[:2])[0]] = name.decode()
        rest = rest[2:]
    return table


def features(path):
    """Each feature as (type, [(attribute, index, parent row, value)], SPAS scale minimum)."""
    recs = records(path)
    head = dict(recs[0])
    attrs, types = code_table(head['ATCS']), code_table(head['FTCS'])
    out = []
    for rec in recs:
        fields = dict(rec)
        if 'FRID' not in fields:
            continue
        rows = []
        rest = fields.get('ATTR', b'')[:-1]
        while rest:
            code, atix, paix = struct.unpack('<HHH', rest[:6])
            value, rest = rest[7:].split(s101.UT, 1)
            rows.append((attrs[code], atix, paix, value.decode()))
        smin = struct.unpack('<I', fields['SPAS'][6:10])[0] if 'SPAS' in fields else None
        out.append((types[struct.unpack('<H', fields['FRID'][5:7])[0]], rows, smin))
    return out


def write_layers(directory, layers):
    directory.mkdir()
    for name, feats in layers.items():
        collection = {'type': 'FeatureCollection', 'features': feats}
        (directory / f'{name}.geojson').write_text(json.dumps(collection))


def point(lon, lat, props, minzoom=None):
    feat = {'type': 'Feature', 'properties': props, 'geometry': {'type': 'Point', 'coordinates': [lon, lat]}}
    if minzoom is not None:
        feat['tippecanoe'] = {'minzoom': minzoom}
    return feat


def polygon(rings, props):
    return {'type': 'Feature', 'properties': props, 'geometry': {'type': 'Polygon', 'coordinates': rings}}


def test_a_units_layers_become_an_s101_cell(tmp_path):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    cx, cy = (w + e) / 2, (s + n) / 2
    d = (e - w) / 10
    square = [[cx - d, cy - d], [cx - d, cy + d], [cx + d, cy + d], [cx + d, cy - d], [cx - d, cy - d]]
    write_layers(
        tmp_path / 'gj',
        {
            'DEPARE': [polygon([square], {'DRVAL1': 12.5})],
            'RESARE': [polygon([square[::-1]], {'RESTRN': '1,7', 'OBJNAM': 'Reef', 'INFORM': 'No anchoring'})],
            'BOYLAT': [point(cx, cy, {'CATLAM': 1, 'COLOUR': '3'}, 12)],
            'TOPMAR': [point(cx, cy, {'TOPSHP': 3, 'COLOUR': '3'})],
            'LIGHTS': [
                point(cx + d / 2, cy, {'SECTR1': 10, 'SECTR2': 90, 'COLOUR': '3', 'LITCHR': 2, 'VALNMR': 5}),
                point(cx + d / 2, cy, {'SECTR1': 90, 'SECTR2': 180, 'COLOUR': '4', 'LITCHR': 2, 'VALNMR': 5}),
            ],
            'WRECKS': [point(cx - d / 2, cy, {'WATLEV': 3}), point(cx - d / 2, cy + d / 2, {'VALSOU': 4.2})],
            'SOUNDG': [point(cx, cy - d / 2, {'DEPTH': 3.4}, 14), point(cx, cy - d / 3, {'DEPTH': 3.5}, 17)],
        },
    )
    out = tmp_path / 'cell.000'
    s101.write_cell(str(tmp_path / 'gj'), str(out), unit, 23, 'Test data', fc)
    feats = features(out)
    by_type = {}
    for code, rows, smin in feats:
        by_type.setdefault(code, []).append((rows, smin))

    restricted = by_type['RestrictedArea'][0][0]
    assert [r[3] for r in restricted if r[0] == 'restriction'] == ['1', '7']

    def parent(row):
        return restricted[row[2] - 1][0]

    assert [parent(r) for r in restricted if r[3] == 'Reef'] == ['featureName']
    assert [parent(r) for r in restricted if r[3] == 'No anchoring'] == ['information']

    buoy, smin = by_type['LateralBuoy'][0]
    shape = [r for r in buoy if r[0] == 'topmarkDaymarkShape']
    assert shape and buoy[shape[0][2] - 1][0] == 'topmark'
    assert smin == s101.scale_minimum(12, max(abs(s), abs(n)))

    # One light with both sectors, not one light per sector.
    assert len(by_type['LightSectored']) == 1
    bearings = [r[3] for r in by_type['LightSectored'][0][0] if r[0] == 'sectorBearing']
    assert bearings == ['10', '90', '90', '180']

    wrecks = {tuple(r[:1] + r[3:] for r in rows if r[0] != 'surroundingDepth') for rows, _ in by_type['Wreck']}
    assert (('waterLevelEffect', '3'), ('defaultClearanceDepth', '0.01')) in wrecks
    assert (('valueOfSounding', '4.2'),) in wrecks
    assert all(('surroundingDepth', 1, 0, '12.5') in rows for rows, _ in by_type['Wreck'])

    # Soundings beyond the density of SOUNDING_MAX_ZOOM are left out.
    assert len(by_type['Sounding']) == 1
    assert by_type['SoundingDatum'][0][0] == [('verticalDatum', 1, 0, '23')]
    assert 'DataCoverage' in by_type


def test_long_lines_and_many_soundings_stay_within_a_records_length(tmp_path):
    cell = s101.Cell(s101.Mapper(catalogue(tmp_path)), Unit.parse('z9-492-288'), None)
    line = [(i, i) for i in range(2 * s101.MAX_CURVE_POINTS + 5)]
    rcids = cell.curve(line)
    assert len(rcids) == 3
    pieces = [cell.curves[r - 1][1] for r in rcids]
    assert [p[-1] for p in pieces[:-1]] == [p[0] for p in pieces[1:]]
    assert sum(len(p) for p in pieces) - 2 == len(line)
    soundings = [(i, i, 10) for i in range(s101.MAX_MULTIPOINT + 1)]
    assert len(cell.multipoints(soundings)) == 2


def test_exterior_rings_are_stored_clockwise(tmp_path):
    from osgeo import ogr

    cell = s101.Cell(s101.Mapper(catalogue(tmp_path)), Unit.parse('z9-492-288'), None)
    anticlockwise = ogr.CreateGeometryFromWkt('POLYGON((0 0,1 0,1 1,0 1,0 0))')
    cell.surface(anticlockwise)
    ((rcid, ornt, usage),) = cell.surfaces[0]
    assert (ornt, usage) == (1, 1)
    assert s101.signed_area(cell.curves[rcid - 1][1]) < 0


def test_a_danger_without_a_sounding_gets_s52s_depth():
    assert s101.default_clearance_depth({'WATLEV': 3, 'EXPSOU': 1}, 8.0) == 8.0
    assert s101.default_clearance_depth({'WATLEV': 3}, 8.0) == 0.01
    assert s101.default_clearance_depth({'WATLEV': 5}, None) == 0
    assert s101.default_clearance_depth({'WATLEV': 4}, None) == -15


def test_the_index_owns_a_units_s101_cell():
    from odc.index import owned_assets

    index = {'units': [{'region': 'r', 'url': 'x/a.mbtiles', 's101': {'url': 'x/a.v.s101.000'}}]}
    assert owned_assets(index)['a.v.s101.000'] == 'r'
