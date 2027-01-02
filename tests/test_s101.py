import itertools
import json
import struct
import zipfile
from datetime import date
from types import SimpleNamespace

import pytest

from odc import s101, s101_overview
from odc.grid import GRID_STEP, GridBox, Unit

# A made-up catalogue in the S-100 feature catalogue's form: the S-101 one is
# IHO material and stays out of the repository.
SIMPLE = {
    'categoryOfLateralMark': ('enumeration', ['CATLAM']),
    'categoryOfObstruction': ('enumeration', ['CATOBS']),
    'colour': ('enumeration', ['COLOUR']),
    'communicationChannel': ('text', ['COMCHA']),
    'defaultClearanceDepth': ('real', []),
    'depthRangeMinimumValue': ('real', ['DRVAL1']),
    'language': ('text', []),
    'lightCharacteristic': ('enumeration', ['LITCHR']),
    'maximumDisplayScale': ('integer', []),
    'minimumDisplayScale': ('integer', []),
    'name': ('text', ['OBJNAM']),
    'orientationValue': ('real', ['ORIENT']),
    'nameUsage': ('enumeration', []),
    'optimumDisplayScale': ('integer', []),
    'restriction': ('enumeration', ['RESTRN']),
    'scaleMinimum': ('integer', []),
    'sectorBearing': ('real', []),
    'surroundingDepth': ('real', []),
    'text': ('text', ['INFORM']),
    'topmarkDaymarkShape': ('enumeration', ['TOPSHP']),
    'valueOfNominalRange': ('real', ['VALNMR']),
    'valueOfSounding': ('real', ['VALSOU']),
    'verticalDatum': ('enumeration', []),
    'waterLevelEffect': ('enumeration', ['WATLEV']),
    'valueOfDepthContour': ('real', ['VALDCO']),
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
    'orientation': ['orientationValue'],
}
FEATURES = {
    'DepthArea': (['DEPARE'], ['surface'], ['depthRangeMinimumValue']),
    'DredgedArea': (['DRGARE'], ['surface'], ['depthRangeMinimumValue']),
    'RestrictedArea': (['RESARE'], ['surface'], ['restriction', 'featureName', 'information']),
    'AnchorBerth': (['ACHBRT'], ['point', 'surface'], ['featureName', 'information']),
    'LateralBuoy': (
        ['BOYLAT'],
        ['point'],
        ['categoryOfLateralMark', 'colour', 'topmark', 'featureName', 'scaleMinimum'],
    ),
    'LightSectored': ([], ['point'], ['sectorCharacteristics', 'featureName', 'scaleMinimum']),
    'LightAllAround': ([], ['point'], ['colour', 'rhythmOfLight']),
    'Obstruction': (
        ['OBSTRN'],
        ['surface'],
        [
            'categoryOfObstruction',
            'valueOfSounding',
            'waterLevelEffect',
            'surroundingDepth',
            'defaultClearanceDepth',
            'information',
        ],
    ),
    'Wreck': (
        ['WRECKS'],
        ['point', 'surface'],
        ['valueOfSounding', 'waterLevelEffect', 'surroundingDepth', 'defaultClearanceDepth'],
    ),
    'Sounding': (['SOUNDG'], ['pointSet'], ['scaleMinimum']),
    'DepthContour': (['DEPCNT'], ['curve'], ['valueOfDepthContour']),
    'LandArea': (['LNDARE'], ['surface'], []),
    'Building': (['BUISGL'], ['surface'], ['scaleMinimum']),
    'DataCoverage': (
        [],
        ['surface'],
        ['maximumDisplayScale', 'minimumDisplayScale', 'optimumDisplayScale', 'information'],
    ),
    'SoundingDatum': ([], ['surface'], ['verticalDatum']),
    'VerticalDatumOfData': ([], ['surface'], ['verticalDatum']),
    'Bridge': (['BRIDGE'], ['curve'], ['featureName']),
    'RadioCallingInPoint': (['RDOCAL'], ['point'], ['communicationChannel', 'orientationValue']),
    'NavigationLine': (['NAVLNE'], ['curve'], ['orientation']),
}
INFORMATION = {'ContactDetails': ['communicationChannel']}
# Feature types that link to information types: (association, role, information types).
LINKS = {'Bridge': ('AdditionalInformation', 'theInformation', ['ContactDetails'])}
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


def information_binding(code):
    if code not in LINKS:
        return ''
    association, role, types = LINKS[code]
    refs = ''.join(f'<f:informationType ref="{t}"/>' for t in types)
    return (
        '<f:informationBinding><f:multiplicity><b:lower>0</b:lower><b:upper>1</b:upper></f:multiplicity>'
        f'<f:association ref="{association}"/><f:role ref="{role}"/>{refs}</f:informationBinding>'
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
            + information_binding(code)
            + ''.join(f'<f:permittedPrimitives>{p}</f:permittedPrimitives>' for p in primitives)
            + '</f:S100_FC_FeatureType>'
        )
    for code, attrs in INFORMATION.items():
        parts.append(
            f'<f:S100_FC_InformationType><f:code>{code}</f:code>'
            + ''.join(binding('attributeBinding', a) for a in attrs)
            + '</f:S100_FC_InformationType>'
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
    """Each feature as (type, [(attribute, index, parent row, value)], FIDN and FIDS)."""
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
        assert smin in (None, s101.NULL_SCALE)
        out.append((types[struct.unpack('<H', fields['FRID'][5:7])[0]], rows, fields['FOID'][2:8]))
    return out


def attribute_rows(field, attrs):
    rows = []
    rest = field[:-1]
    while rest:
        code, atix, paix = struct.unpack('<HHH', rest[:6])
        value, rest = rest[7:].split(s101.UT, 1)
        rows.append((attrs[code], atix, paix, value.decode()))
    return rows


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


def unit_cell(gj, out, unit, fc):
    """The unit's whole content in one cell, as a detail cell holds it."""
    content = s101.read_unit(str(gj), unit, fc)
    s101.write_cell(content, s101.CellTile(9, unit.x, unit.y), str(out), 23, 'Test data')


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
            'DEPARE': [
                polygon([square], {'DRVAL1': 12.5}),
                dict(polygon([square], {'DRVAL1': 2}), tippecanoe={'maxzoom': 12}),
            ],
            'DRGARE': [polygon([[[x - 2 * d, y] for x, y in square]], {'DRVAL1': 20})],
            'OBSTRN': [
                polygon([[[x / 4 + cx * 3 / 4, y / 4 + cy * 3 / 4] for x, y in square]], {'WATLEV': 3, 'EXPSOU': 1})
            ],
            'RESARE': [polygon([square[::-1]], {'RESTRN': '1,7', 'OBJNAM': 'Reef', 'INFORM': 'No anchoring'})],
            'BOYLAT': [point(cx, cy, {'CATLAM': 1, 'COLOUR': '3'}, 12)],
            'TOPMAR': [point(cx, cy, {'TOPSHP': 3, 'COLOUR': '3'})],
            'LIGHTS': [
                point(
                    cx + d / 2,
                    cy,
                    {'SECTR1': 10, 'SECTR2': 90, 'COLOUR': '3', 'LITCHR': 2, 'VALNMR': 5, 'OBJNAM': 'Pass'},
                    12,
                ),
                point(cx + d / 2, cy, {'SECTR1': 90, 'SECTR2': 180, 'COLOUR': '4', 'LITCHR': 2, 'VALNMR': 5}, 12),
                point(cx - d / 3, cy, {'SECTR1': 45, 'COLOUR': '1', 'LITCHR': 2}),
            ],
            'WRECKS': [
                point(cx - d / 2, cy, {'WATLEV': 3}),
                point(cx - d / 2, cy + d / 2, {'VALSOU': 4.2}),
                point(cx + d * 2, cy + d * 2, {'VALSOU': 30}),
                polygon(
                    [
                        [
                            [cx - d * 1.1, cy - d / 4],
                            [cx - d * 1.1, cy],
                            [cx - d * 0.9, cy],
                            [cx - d * 0.9, cy - d / 4],
                            [cx - d * 1.1, cy - d / 4],
                        ]
                    ],
                    {'WATLEV': 3, 'EXPSOU': 1},
                ),
            ],
            'SOUNDG': [point(cx, cy - d / 2, {'DEPTH': 3.4}, 14), point(cx, cy - d / 3, {'DEPTH': 3.5}, 17)],
        },
    )
    out = tmp_path / 'cell.000'
    unit_cell(tmp_path / 'gj', out, unit, fc)
    feats = features(out)
    by_type = {}
    for code, rows, foid in feats:
        by_type.setdefault(code, []).append((rows, foid))
    assert len({foid for _, _, foid in feats}) == len(feats)

    restricted = by_type['RestrictedArea'][0][0]
    assert [r[3] for r in restricted if r[0] == 'restriction'] == ['1', '7']

    def parent(row):
        return restricted[row[2] - 1][0]

    assert [parent(r) for r in restricted if r[3] == 'Reef'] == ['featureName']
    assert [parent(r) for r in restricted if r[3] == 'No anchoring'] == ['information']

    buoy = by_type['LateralBuoy'][0][0]
    shape = [r for r in buoy if r[0] == 'topmarkDaymarkShape']
    assert shape and buoy[shape[0][2] - 1][0] == 'topmark'
    scale = [r[3] for r in buoy if r[0] == 'scaleMinimum']
    assert scale == [str(s101.scale_minimum(12, max(abs(s), abs(n))))]
    assert int(scale[0]) in s101.SCALE_MINIMUMS

    # One light per position with all its sectors, not one light per sector.
    assert len(by_type['LightSectored']) == 2
    lights = sorted((r for r, _ in by_type['LightSectored']), key=len, reverse=True)
    assert [r[3] for r in lights[0] if r[0] == 'sectorBearing'] == ['10', '90', '90', '180']
    # Merged sectors keep the light's scale minimum.
    assert [r[0] for r in lights[0]].count('scaleMinimum') == 1
    # The light keeps its name; its rhythm stays in the sectors.
    assert [lights[0][r[2] - 1][0] for r in lights[0] if r[3] == 'Pass'] == ['featureName']
    assert 'rhythmOfLight' not in [r[0] for r in lights[0]]
    # A sector limit needs both bearings.
    assert not [r for r in lights[1] if r[0] in ('sectorLimit', 'sectorBearing')]

    # The depth area that gives way to a larger scale chart's is left out.
    assert len(by_type['DepthArea']) == 1
    # An area danger takes the depth around it.
    assert ('defaultClearanceDepth', 1, 0, '12.5') in by_type['Obstruction'][0][0]

    wrecks = {tuple(r[:1] + r[3:] for r in rows if r[0] != 'surroundingDepth') for rows, _ in by_type['Wreck']}
    assert (('waterLevelEffect', '3'), ('defaultClearanceDepth', '0.01')) in wrecks
    assert (('valueOfSounding', '4.2'),) in wrecks
    assert (('valueOfSounding', '30'),) in wrecks
    # A danger across two areas: S-101 takes the deeper around it, S-52 the shallower for clearance.
    straddling = [rows for rows, _ in by_type['Wreck'] if ('surroundingDepth', 1, 0, '20') in rows]
    assert len(straddling) == 1 and ('defaultClearanceDepth', 1, 0, '12.5') in straddling[0]
    surrounding = sorted(r[3] for rows, _ in by_type['Wreck'] for r in rows if r[0] == 'surroundingDepth')
    # A wreck outside every depth area lies in unsurveyed water.
    assert surrounding == ['0', '12.5', '12.5', '20']

    # Soundings beyond the density of SOUNDING_MAX_ZOOM are left out.
    assert len(by_type['Sounding']) == 1
    assert by_type['SoundingDatum'][0][0] == [('verticalDatum', 1, 0, '23')]
    assert 'DataCoverage' in by_type


def test_a_reef_without_a_sounding_becomes_shallow_water_and_a_coral_head_stays_a_danger(tmp_path):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    cx, cy = (w + e) / 2, (s + n) / 2
    d = (e - w) / 10

    def box(x0, y0, x1, y1):
        return [[[x0, y0], [x0, y1], [x1, y1], [x1, y0], [x0, y0]]]

    small = 0.0002  # about 20 m a side
    write_layers(
        tmp_path / 'gj',
        {
            'DEPARE': [
                polygon(box(cx - d, cy - d, cx, cy + d), {'DRVAL1': 2, 'DRVAL2': 5}),
                polygon(box(cx, cy - d, cx + d, cy + d), {'DRVAL1': 20, 'DRVAL2': 30}),
            ],
            'LNDARE': [polygon(box(cx - d / 2 - d / 8, cy - d / 8, cx - d / 2 + d / 8, cy + d / 8), {})],
            'OBSTRN': [
                # One reef cut in two where the depths show water over it, across the
                # edge of the two depth areas and around an island.
                polygon(box(cx - d / 2 - d / 4, cy - d / 4, cx - d / 4, cy + d / 4), {'WATLEV': 3, 'NATSUR': '14'}),
                polygon(box(cx - d / 4, cy - d / 4, cx + d / 4, cy + d / 4), {'WATLEV': 4, 'NATSUR': '14'}),
                # A coral head on its own stays a danger, however small.
                polygon(
                    box(cx + d / 2, cy + d / 2, cx + d / 2 + small, cy + d / 2 + small), {'WATLEV': 3, 'NATSUR': '14'}
                ),
                # So does a reef with a sounding.
                polygon(
                    box(cx - d / 2, cy + d / 2, cx - d / 4, cy + d * 3 / 4),
                    {'WATLEV': 3, 'NATSUR': '14', 'VALSOU': 1.5},
                ),
                polygon(box(cx - d / 2, cy - d / 2, cx - d / 2 + small, cy - d / 2 + small), {'WATLEV': 3}),
            ],
        },
    )
    content = s101.read_unit(str(tmp_path / 'gj'), unit, fc)
    areas = [s for s in content.shapes if s.code == 'DepthArea']
    minima = sorted(float(a.value) for s in areas for a in s.attrs if a.code == 'depthRangeMinimumValue')
    assert minima == [-5, 0, 2, 20]
    # The skin of the earth never overlaps: the reef is cut out of the depths and
    # the island out of the reef, and no water is lost.
    land = [s.geom for s in content.shapes if s.code == 'LandArea']
    for a, b in itertools.combinations(areas, 2):
        assert a.geom.Intersection(b.geom).GetArea() < 1e-12
    for reef in (a for a in areas if a.geom.Intersects(land[0])):
        if any(float(x.value) <= 0 for x in reef.attrs if x.code == 'depthRangeMinimumValue'):
            assert reef.geom.Intersection(land[0]).GetArea() < 1e-12
    assert sum(s.geom.GetArea() for s in areas) == pytest.approx(4 * d * d, rel=1e-6)
    # The overview burns the reef into its grid over the depths.
    assert [p for layer, p, _ in content.skin if layer == 'DEPARE' and p['DRVAL1'] <= 0] == [
        {'DRVAL1': -5.0, 'DRVAL2': 0.0},
        {'DRVAL1': 0.0, 'DRVAL2': 2.0},
    ]

    out = tmp_path / 'cell.000'
    unit_cell(tmp_path / 'gj', out, unit, fc)
    obstructions = [rows for code, rows, _ in features(out) if code == 'Obstruction']
    assert len(obstructions) == 3
    assert sorted(r[3] for rows in obstructions for r in rows if r[0] == 'valueOfSounding') == ['1.5']
    # A danger takes the depth around it from the depth areas as charted, reefs included.
    surrounding = sorted(r[3] for rows in obstructions for r in rows if r[0] == 'surroundingDepth')
    assert surrounding == ['2', '2', '20']


def reef_cell(tmp_path, reefs):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    write_layers(tmp_path / 'gj', {'OBSTRN': [polygon(rings, {'NATSUR': '14', **props}) for rings, props in reefs]})
    out = tmp_path / 'cell.000'
    unit_cell(tmp_path / 'gj', out, unit, fc)
    return [rows for code, rows, _ in features(out) if code == 'Obstruction']


def reef_square(x0, y0, size, hole=False):
    w, s, e, n = Unit.parse('z9-492-288').bounds
    x0, y0 = (w + e) / 2 + x0, (s + n) / 2 + y0
    rings = [[[x0, y0], [x0, y0 + size], [x0 + size, y0 + size], [x0 + size, y0], [x0, y0]]]
    if hole:
        a, b = x0 + size / 4, x0 + size * 3 / 4
        c, d = y0 + size / 4, y0 + size * 3 / 4
        rings.append([[a, c], [b, c], [b, d], [a, d], [a, c]])
    return rings


def test_reefs_meeting_at_a_corner_stay_apart_with_their_own_level(tmp_path):
    size = 0.0003
    reefs = reef_cell(
        tmp_path, [(reef_square(0, 0, size), {'WATLEV': '3'}), (reef_square(size, size, size), {'WATLEV': 4})]
    )
    levels = sorted(r[3] for rows in reefs for r in rows if r[0] == 'waterLevelEffect')
    assert levels == ['3', '4']
    # Text or number, an always submerged reef keeps S-52's clearance depth.
    clearances = sorted(r[3] for rows in reefs for r in rows if r[0] == 'defaultClearanceDepth')
    assert clearances == ['-15', '0.01']


def test_a_small_reef_zone_piece_beside_a_shallow_reef_is_shallow_water_too(tmp_path, monkeypatch):
    import math

    from osgeo import ogr

    from odc import build_unit

    def zone(name):
        return {'WATLEV': 3, 'INFORM': f'{name}: {build_unit.ACA_SRC}'}

    w, s, e, n = Unit.parse('z9-492-288').bounds
    north = 1 / s101.s101_overview.METRES_PER_DEGREE  # a metre, in degrees
    east = north / math.cos(math.radians((s + n) / 2))
    small = 0.0002  # about 20 m a side, under REEF_DEPTH_AREA_MIN_M2
    size = 0.002
    east_48 = reef_square(size + 48 * east, 0, small)
    north_48 = reef_square(0, size + 48 * north, small)
    east_55 = reef_square(size + 55 * east, 0.001, small)
    patch = reef_square(size + 20 * east, 0.0015, small)
    far = reef_square(2 * size, 0.0015, small)
    reefs = [
        (reef_square(0, 0, size), {'WATLEV': 3}),
        (east_48, zone('Back Reef Slope')),
        (north_48, zone('Back Reef Slope')),
        (east_55, zone('Back Reef Slope')),
        (patch, zone('Patch Reefs')),
        (far, zone('Back Reef Slope')),
    ]
    # The pieces left as dangers lie close enough to group; here they stay apart.
    monkeypatch.setattr(s101, 'REEF_FOUL_GAP_M', 10)
    assert len(reef_cell(tmp_path, reefs)) == 3
    # Edge pieces up to 50 m off, either way, join the reef's shallow water; a patch
    # reef beside it and pieces farther off stay dangers of their own.
    content = s101.read_unit(str(tmp_path / 'gj'), Unit.parse('z9-492-288'), catalogue(tmp_path))
    dangers = sorted(s.geom.GetEnvelope()[0] for s in content.shapes if s.code == 'Obstruction')
    assert dangers == pytest.approx(sorted(r[0][0][0] for r in (east_55, patch, far)), abs=1e-6)
    for edge in (east_48, north_48):
        x, y = edge[0][0][0] + small / 2, edge[0][0][1] + small / 2
        middle = ogr.CreateGeometryFromWkt(f'POINT({x} {y})')
        assert any(s.geom.Contains(middle) for s in content.shapes if s.code == 'DepthArea')


def test_an_osm_reef_edge_beside_a_shallow_reef_is_shallow_water_and_a_small_osm_reef_stays_a_danger(tmp_path):
    import math

    from osgeo import ogr

    from odc import build_unit

    edge = {'WATLEV': 4, 'INFORM': build_unit.OSM_REEF_EDGE_SRC}
    alone = {'WATLEV': 4, 'INFORM': build_unit.OSM_SRC}
    w, s, e, n = Unit.parse('z9-492-288').bounds
    north = 1 / s101.s101_overview.METRES_PER_DEGREE  # a metre, in degrees
    east = north / math.cos(math.radians((s + n) / 2))
    small = 0.0002  # about 20 m a side, under REEF_DEPTH_AREA_MIN_M2
    size = 0.002
    edge_100 = reef_square(size + 100 * east, 0, small)
    edge_110 = reef_square(size + 110 * east, 0.001, small)
    small_alone = reef_square(size + 20 * east, 0.0015, small)
    large_alone = reef_square(3 * size, 0, size)
    reefs = [
        (reef_square(0, 0, size), {'WATLEV': 3}),
        (edge_100, edge),
        (edge_110, edge),
        (small_alone, alone),
        (large_alone, alone),
    ]
    reef_cell(tmp_path, reefs)
    content = s101.read_unit(str(tmp_path / 'gj'), Unit.parse('z9-492-288'), catalogue(tmp_path))
    # An edge cut off its reef about 56 m out joins the reef's shallow water; a small
    # OSM reef of its own beside it, and an edge farther off, stay dangers.
    dangers = sorted(s.geom.GetEnvelope()[0] for s in content.shapes if s.code == 'Obstruction')
    assert dangers == pytest.approx(sorted(r[0][0][0] for r in (edge_110, small_alone)), abs=1e-6)
    # A large OSM reef is charted as the shallow water it is, drying.
    for square in (edge_100, large_alone):
        x, y = square[0][0][0] + small / 2, square[0][0][1] + small / 2
        middle = ogr.CreateGeometryFromWkt(f'POINT({x} {y})')
        assert any(s.geom.Contains(middle) for s in content.shapes if s.code == 'DepthArea')


def test_a_reef_too_large_for_one_surface_keeps_its_pieces(tmp_path, monkeypatch):
    monkeypatch.setattr(s101, 'MAX_RINGS', 2)
    size = 0.01
    pieces = [
        (reef_square(0, 0, size, hole=True), {'WATLEV': 3, 'VALSOU': 1.5}),
        (reef_square(size, 0, size, hole=True), {'WATLEV': 3, 'VALSOU': 1.5}),
    ]
    assert len(reef_cell(tmp_path, pieces)) == 2


def surfaces_of(tmp_path, reefs):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    write_layers(tmp_path / 'gj', {'OBSTRN': [polygon(rings, {'NATSUR': '14', **props}) for rings, props in reefs]})
    out = tmp_path / 'cell.000'
    unit_cell(tmp_path / 'gj', out, unit, fc)
    return [code for code, _, _ in features(out) if code in ('Obstruction', 'DepthArea')]


def test_a_surface_too_large_for_one_record_is_written_in_quarters(tmp_path, monkeypatch):
    monkeypatch.setattr(s101, 'MAX_RINGS', 1)
    size = 0.01
    # A reef depth area with holes, and a danger whose pieces have holes too: neither fits
    # one record with a single ring, both are written whole in pieces beside each other.
    codes = surfaces_of(
        tmp_path,
        [
            (reef_square(0, 0, size, hole=True), {'WATLEV': 3}),
            (reef_square(2 * size, 0, size, hole=True), {'WATLEV': 3, 'VALSOU': 1.5}),
        ],
    )
    assert codes.count('DepthArea') >= 4
    assert codes.count('Obstruction') >= 4


def test_depth_areas_written_in_quarters_still_cover_the_water(tmp_path, monkeypatch):
    from osgeo import ogr

    monkeypatch.setattr(s101, 'MAX_RINGS', 1)
    surfaces, depth_areas = {}, []
    surface, add = s101.Cell.surface, s101.Cell.add

    def recording_surface(cell, polygon):
        ref = surface(cell, polygon)
        if ref:
            surfaces[ref] = polygon.Clone()
        return ref

    def recording_add(cell, code, attrs, spatial, smin):
        if code == 'DepthArea':
            depth_areas.extend(surfaces[ref] for ref in spatial if ref in surfaces)
        return add(cell, code, attrs, spatial, smin)

    monkeypatch.setattr(s101.Cell, 'surface', recording_surface)
    monkeypatch.setattr(s101.Cell, 'add', recording_add)
    size = 0.01
    w, s, e, n = Unit.parse('z9-492-288').bounds
    x0, y0 = (w + e) / 2 - size, (s + n) / 2 - size
    water = [[[x0, y0], [x0, y0 + 4 * size], [x0 + 4 * size, y0 + 4 * size], [x0 + 4 * size, y0], [x0, y0]]]
    write_layers(
        tmp_path / 'gj',
        {
            'DEPARE': [polygon(water, {'DRVAL1': 10, 'DRVAL2': 20})],
            'OBSTRN': [polygon(reef_square(0, 0, size, hole=True), {'WATLEV': 3, 'NATSUR': '14'})],
        },
    )
    unit_cell(tmp_path / 'gj', tmp_path / 'cell.000', Unit.parse('z9-492-288'), catalogue(tmp_path))
    whole = ogr.Geometry(ogr.wkbMultiPolygon)
    for part in depth_areas:
        whole.AddGeometry(part)
    covered = whole.UnionCascaded().GetArea()
    expected = ogr.CreateGeometryFromJson(json.dumps({'type': 'Polygon', 'coordinates': water})).GetArea()
    assert len(depth_areas) > 2
    assert covered == pytest.approx(expected, rel=1e-6)
    assert sum(p.GetArea() for p in depth_areas) == pytest.approx(covered, rel=1e-6)


def test_a_sliver_goes_only_to_a_reef_no_deeper_than_its_area():
    from osgeo import ogr

    sliver = ogr.CreateGeometryFromWkt('POLYGON((0 0,0.00005 0,0.00005 0.00005,0 0.00005,0 0))')
    reef = ogr.CreateGeometryFromWkt('POLYGON((0.00005 0,0.001 0,0.001 0.001,0.00005 0.001,0.00005 0))')

    def reefs(drval1):
        return [(SimpleNamespace(geom=reef), drval1, [])]

    submerged = reefs(0.0)
    assert s101.give_slivers(sliver, -5.0, submerged) is not None
    assert submerged[0][2] == []
    drying = reefs(-5.0)
    assert s101.give_slivers(sliver, 0.0, drying) is None
    assert len(drying[0][2]) == 1


def test_a_split_piece_belongs_to_each_reef_only_with_its_own_part():
    from osgeo import ogr

    split = ogr.CreateGeometryFromWkt('MULTIPOLYGON(((0 0,1 0,1 1,0 1,0 0)),((5 0,6 0,6 1,5 1,5 0)))')
    beside = ogr.CreateGeometryFromWkt('POLYGON((1 0,2 0,2 1,1 1,1 0))')
    reefs = s101.merge_reefs([(split, {'WATLEV': 3}), (beside, {'WATLEV': 3})])
    assert sorted(sum(g.GetArea() for g, _ in members) for _, _, members in reefs) == [1, 2]


def test_long_lines_and_many_soundings_stay_within_a_records_length(tmp_path):
    cell = s101.Cell(s101.Mapper(catalogue(tmp_path)), s101.CellTile(9, 492, 288), None)
    line = [(i, i) for i in range(2 * s101.MAX_CURVE_POINTS + 5)]
    rcids = cell.curve(line)
    assert len(rcids) == 3
    pieces = [cell.curves[r - 1][1] for r in rcids]
    assert [p[-1] for p in pieces[:-1]] == [p[0] for p in pieces[1:]]
    assert sum(len(p) for p in pieces) - 2 == len(line)
    soundings = [(i, i, 10) for i in range(s101.MAX_MULTIPOINT + 1)]
    assert len(cell.multipoints(soundings)) == 2
    path = tmp_path / 'long.000'
    path.write_bytes(b''.join(cell.records('long', date(2026, 1, 1))))
    assert records(path)  # which asserts each record's length


def test_exterior_rings_are_stored_clockwise(tmp_path):
    from osgeo import ogr

    cell = s101.Cell(s101.Mapper(catalogue(tmp_path)), s101.CellTile(9, 492, 288), None)
    anticlockwise = ogr.CreateGeometryFromWkt('POLYGON((0 0,1 0,1 1,0 1,0 0))')
    cell.surface(anticlockwise)
    ((rrnm, rcid, ornt, usage),) = cell.surfaces[0]
    assert (rrnm, ornt, usage) == (s101.CU, 1, 1)
    assert s101.signed_area(cell.curves[rcid - 1][1]) < 0


def test_a_ring_split_into_several_curves_is_one_composite_curve(tmp_path, monkeypatch):
    from osgeo import ogr

    monkeypatch.setattr(s101, 'MAX_CURVE_POINTS', 6)
    cell = s101.Cell(s101.Mapper(catalogue(tmp_path)), s101.CellTile(9, 492, 288), None)
    exterior = [(x / 10, 0) for x in range(10)] + [(1, 1), (0, 1), (0, 0)]
    hole = '(0.2 0.2,0.2 0.5,0.5 0.5,0.5 0.2,0.2 0.2)'
    wkt = 'POLYGON((' + ','.join(f'{x} {y}' for x, y in exterior) + f'),{hole})'
    cell.surface(ogr.CreateGeometryFromWkt(wkt))
    (outer, inner) = cell.surfaces[0]
    assert outer[0] == s101.CC and outer[2:] == (1, 1)
    assert inner[0] == s101.CU and inner[2:] == (1, 2)
    curves = [cell.curves[c - 1][1] for c in cell.composites[outer[1] - 1]]
    assert len(curves) > 1
    assert [c[-1] for c in curves[:-1]] == [c[0] for c in curves[1:]]
    assert curves[0][0] == curves[-1][-1]
    ring = [p for c in curves for p in c[:-1]] + [curves[-1][-1]]
    assert s101.signed_area(ring) < 0
    assert s101.signed_area(cell.curves[inner[1] - 1][1]) > 0
    path = tmp_path / 'composite.000'
    path.write_bytes(b''.join(cell.records('composite', date(2026, 1, 1))))
    recs = [dict(r) for r in records(path)]
    (composite,) = [r for r in recs if 'CCID' in r]
    cuco = composite['CUCO']
    assert len(cuco) == 6 * len(curves) + 1  # with the field terminator
    components = [struct.unpack('<BIB', cuco[i : i + 6]) for i in range(0, len(cuco) - 1, 6)]
    assert components == [(s101.CU, c, 1) for c in cell.composites[outer[1] - 1]]
    (surface,) = [r for r in recs if 'SRID' in r]
    rias = surface['RIAS']
    assert len(rias) == 2 * 8 + 1
    rings = [struct.unpack('<BIBBB', rias[i : i + 8]) for i in range(0, len(rias) - 1, 8)]
    assert rings == [(s101.CC, outer[1], 1, 1, s101.INSERT), (s101.CU, inner[1], 1, 2, s101.INSERT)]


def test_a_danger_without_a_sounding_gets_s52s_depth():
    assert s101.default_clearance_depth({'WATLEV': 3, 'EXPSOU': 1}, 8.0) == 8.0
    assert s101.default_clearance_depth({'WATLEV': 3}, 8.0) == 0.01
    assert s101.default_clearance_depth({'WATLEV': 5}, None) == 0
    assert s101.default_clearance_depth({'WATLEV': 4}, None) == -15


def test_the_index_owns_a_units_s101_cell():
    from odc.index import owned_assets

    index = {'units': [{'region': 'r', 'url': 'x/a.mbtiles', 's101Cells': {'url': 'x/a.v.s101.zip'}}]}
    assert owned_assets(index)['a.v.s101.zip'] == 'r'
    # A served index from before s101Cells still owns its single cell until it is retired.
    index = {'units': [{'region': 'r', 'url': 'x/a.mbtiles', 's101': {'url': 'x/a.u.s101.000'}}]}
    assert owned_assets(index)['a.u.s101.000'] == 'r'


def test_a_stale_cached_catalogue_is_fetched_again(tmp_path, monkeypatch):
    path = tmp_path / 'fc.xml'
    path.write_bytes(b'stale')
    pinned = b'<catalogue/>'
    monkeypatch.setenv('ODC_S101_FC', str(path))
    monkeypatch.setattr(s101, 'FC_SHA256', __import__('hashlib').sha256(pinned).hexdigest())
    requests = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return pinned

    def urlopen(request, timeout):
        requests.append(request)
        return Response()

    monkeypatch.setattr(s101.urllib.request, 'urlopen', urlopen)
    assert s101.catalogue_path() == str(path)
    assert path.read_bytes() == pinned
    assert requests[0].get_header('User-agent').startswith('open-data-charts/')
    s101.catalogue_path()
    assert len(requests) == 1


def test_a_unit_becomes_an_overview_cell_and_detail_cells_where_there_is_more_than_land(tmp_path):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    water, land, bare = s101.detail_tiles(unit)[:3]

    def inside(tile):
        w, s, e, n = tile.bounds
        m = (e - w) / 10
        return [[[w + m, s + m], [w + m, n - m], [e - m, n - m], [e - m, s + m], [w + m, s + m]]]

    w, s, e, n = water.bounds
    cx, cy = (w + e) / 2, (s + n) / 2
    lw, ls, le, ln = land.bounds
    write_layers(
        tmp_path / 'gj',
        {
            'DEPARE': [polygon(inside(water), {'DRVAL1': 10, 'DRVAL2': 20})],
            'DEPCNT': [],
            'LNDARE': [polygon(inside(land), {}), polygon(inside(bare), {})],
            'BUISGL': [dict(polygon(inside(land), {}), tippecanoe={'minzoom': 15})],
            'BOYLAT': [point(cx, cy, {'CATLAM': 1})],
            'SOUNDG': [point(cx, cy + 0.001, {'DEPTH': 12}, 12), point(cx, cy - 0.001, {'DEPTH': 14}, 14)],
        },
    )
    out = tmp_path / 'cells.zip'
    s101.write_cells(str(tmp_path / 'gj'), str(out), unit, 23, 'Test data', fc)
    with zipfile.ZipFile(out) as archive:
        names = archive.namelist()
        for name in names:
            (tmp_path / name).write_bytes(archive.read(name))
    # The tile of bare land has no detail cell: the overview stands for it.
    assert names == [s101.overview_tile(unit).dataset, water.dataset, land.dataset]
    overview, detail, built = (features(tmp_path / name) for name in names)

    def codes(feats):
        return sorted(code for code, _, _ in feats)

    assert 'Building' in codes(features_of_unit(tmp_path, unit, fc))
    assert 'Building' not in codes(overview)
    assert 'Building' in codes(built) and 'LandArea' in codes(built)
    assert codes(overview).count('Sounding') == 1
    assert codes(detail).count('Sounding') == 2
    assert 'LateralBuoy' in codes(overview) and 'LateralBuoy' in codes(detail)
    assert 'LandArea' in codes(overview) and 'LandArea' not in codes(detail)
    every = overview + detail + built
    assert len({foid for _, _, foid in every}) == len(every)

    def scales(feats):
        coverage = next(rows for code, rows, _ in feats if code == 'DataCoverage')
        return [int(dict((r[0], r[3]) for r in coverage)[k]) for k in s101.SCALE_ATTRIBUTES]

    assert scales(overview) == list(s101.OVERVIEW_SCALES)
    assert scales(detail) == list(s101.DETAIL_SCALES)

    entries = s101.cell_entries(str(out))
    assert [e['dataset'] for e in entries] == names
    assert entries[1]['bbox'] == [round(v, 6) for v in water.bounds]
    assert (entries[1]['minimumDisplayScale'], entries[1]['maximumDisplayScale']) == (90_000, 4_000)
    assert entries[0]['size'] == (tmp_path / names[0]).stat().st_size


def features_of_unit(tmp_path, unit, fc):
    out = tmp_path / 'whole.000'
    unit_cell(tmp_path / 'gj', out, unit, fc)
    return features(out)


def test_cell_tiles_name_their_datasets_and_keep_feature_identifiers_apart():
    unit = Unit.parse('z9-492-288')
    tiles = s101.detail_tiles(unit)
    assert len(tiles) == 64
    assert tiles[0] == s101.CellTile(12, 492 * 8, 288 * 8)
    assert s101.CellTile.parse(tiles[9].dataset) == tiles[9]
    # An overview and a detail cell at the same column and row never share an identifier.
    assert s101.CellTile(9, 3, 4).identifier(1) != s101.CellTile(12, 3, 4).identifier(1)
    w, s, e, n = tiles[0].bounds
    assert tiles[0].owns(w, n) and not tiles[0].owns(e, n) and not tiles[0].owns(w, s)


BOX = GridBox(2_766_000, 900_000, 2_766_200, 900_200)


def cells_polygon(c0, r0, c1, r1):
    from osgeo import ogr

    x0, _, _, y0, _, _ = BOX.geotransform
    w, e = x0 + c0 * GRID_STEP, x0 + c1 * GRID_STEP
    n, s = y0 - r0 * GRID_STEP, y0 - r1 * GRID_STEP
    return ogr.CreateGeometryFromWkt(f'POLYGON(({w!r} {s!r},{w!r} {n!r},{e!r} {n!r},{e!r} {s!r},{w!r} {s!r}))')


def test_the_overview_generalises_so_water_only_reads_shallower():
    band = {10: {'DRVAL1': 10, 'DRVAL2': 20}, 20: {'DRVAL1': 20, 'DRVAL2': 30}}
    band[2] = {'DRVAL1': 2, 'DRVAL2': 5}
    band[5] = {'DRVAL1': 5, 'DRVAL2': 10}
    areas = {
        'pocket': (20, cells_polygon(10, 10, 15, 15)),
        'deep': (20, cells_polygon(100, 100, 150, 150)),
        'shoal': (2, cells_polygon(30, 10, 36, 16)),
        'speck': (2, cells_polygon(50, 10, 51, 11)),
        # Two shoals two cells apart.
        'west': (5, cells_polygon(10, 50, 40, 80)),
        'east': (5, cells_polygon(42, 50, 72, 80)),
    }
    rest = cells_polygon(0, 0, 200, 200)
    for _, geom in areas.values():
        rest = rest.Difference(geom)
    skin = [('DEPARE', {'LNAM': name, **band[depth]}, geom) for name, (depth, geom) in areas.items()]
    skin.append(('DEPARE', {'LNAM': 'rest', **band[10]}, rest))
    out, contours = s101_overview.generalise(skin, BOX, {2.0, 5.0, 10.0, 20.0})

    def count(depth):
        return sum(1 for _, props, _ in out if props['DRVAL1'] == depth)

    # The pocket takes the depth around it, the deep area stays.
    assert count(20) == 1
    # The shoal stays, and so does a speck of a shoal.
    assert count(2) == 2
    # The two shoals are one area.
    assert count(5) == 1
    assert all('LNAM' not in props for _, props, _ in out)
    # Still one coverage: no gap, no overlap.
    total = sum(geom.GetArea() for _, _, geom in out)
    assert abs(total - rest.Union(cells_polygon(0, 0, 200, 200)).GetArea()) < 1e-12
    depths = sorted({depth for depth, _ in contours})
    assert depths == [5.0, 10.0, 20.0]
    assert all(s101_overview.metres(line) >= s101_overview.MIN_CONTOUR_METRES for _, line in contours)


def test_a_pocket_is_filled_alike_in_every_box_that_holds_it():
    band = {10: {'DRVAL1': 10, 'DRVAL2': 20}, 20: {'DRVAL1': 20, 'DRVAL2': 30}}
    areas = {
        'pocket': (20, cells_polygon(100, 100, 105, 105)),
        # Small inside this box, but going on beyond its edge.
        'cut': (20, cells_polygon(0, 100, 5, 105)),
        # Small, but too long to be sure every box holds all of it.
        'long': (20, cells_polygon(100, 150, 100 + s101_overview.POCKET_SPAN_CELLS + 1, 156)),
    }
    rest = cells_polygon(0, 0, 200, 200)
    for _, geom in areas.values():
        rest = rest.Difference(geom)
    skin = [('DEPARE', {'LNAM': name, **band[depth]}, geom) for name, (depth, geom) in areas.items()]
    skin.append(('DEPARE', {'LNAM': 'rest', **band[10]}, rest))
    out, _ = s101_overview.generalise(skin, BOX, set())

    deep = [geom for _, props, geom in out if props['DRVAL1'] == 20]
    assert len(deep) == 2
    assert not any(geom.Intersects(areas['pocket'][1].Centroid()) for geom in deep)
    assert any(geom.Intersects(areas['cut'][1].Centroid()) for geom in deep)
    assert any(geom.Intersects(areas['long'][1].Centroid()) for geom in deep)


def test_cells_meeting_only_at_a_corner_are_made_shallower_until_none_are():
    import numpy as np

    keys = [('DEPARE', (('DRVAL1', d),)) for d in (5.0, 10.0, 20.0)]
    before = np.array(
        [
            [2, 3, 2, 2],
            [3, 2, 2, 2],
            [2, 1, 3, 2],
            [2, 3, 1, 2],
        ],
        dtype=np.uint16,
    )
    classes = before.copy()
    assert s101_overview.remove_pinches(classes, keys) > 0
    a, b, c, d = classes[:-1, :-1], classes[:-1, 1:], classes[1:, :-1], classes[1:, 1:]
    assert not (((a == d) & (b != a) & (c != a)) | ((b == c) & (a != b) & (d != b))).any()
    # Classes rise with depth here: nothing got deeper.
    assert (classes <= before).all()


def test_a_line_on_the_edge_between_two_tiles_gives_both_a_detail_cell():
    from types import SimpleNamespace

    from osgeo import ogr

    west, east = s101.CellTile(12, 3940, 2306), s101.CellTile(12, 3941, 2306)
    edge = west.bounds[2]
    _, minlat, _, maxlat = west.bounds
    line = ogr.CreateGeometryFromWkt(f'LINESTRING ({edge} {minlat + 0.001}, {edge} {maxlat - 0.001})')
    cable = SimpleNamespace(layer='CBLSUB', geom=line)
    content = SimpleNamespace(spots=[], shapes=[cable])
    assert s101.has_content(content, west)
    assert s101.has_content(content, east)

    lon0, _, lon1, _ = east.bounds
    touching = ogr.CreateGeometryFromWkt(
        f'POLYGON (({lon0} {minlat}, {lon1} {minlat}, {lon1} {maxlat}, {lon0} {maxlat}, {lon0} {minlat}))'
    )
    content = SimpleNamespace(spots=[], shapes=[SimpleNamespace(layer='DEPARE', geom=touching)])
    assert not s101.has_content(content, west)


def test_classes_of_the_same_depth_burn_in_a_fixed_order():
    reef = s101_overview.class_key('DEPARE', {'DRVAL1': 0.0, 'DRVAL2': 2.0})
    charted = s101_overview.class_key('DEPARE', {'DRVAL1': 0.0, 'DRVAL2': 2.0, 'QUASOU': '6'})
    other = s101_overview.class_key('DEPARE', {'DRVAL1': 0.0, 'DRVAL2': 2.0, 'QUASOU': '7'})
    deeper = s101_overview.class_key('DEPARE', {'DRVAL1': 5.0, 'DRVAL2': 10.0})
    expected = [deeper, reef, charted, other]
    for keys in itertools.permutations(expected):
        assert sorted(keys, key=s101_overview.class_order) == expected


def test_a_channel_goes_on_the_feature_or_on_the_contact_details_it_links_to(tmp_path):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    cx, cy = (w + e) / 2, (s + n) / 2
    d = (e - w) / 10

    def line(x, props):
        geometry = {'type': 'LineString', 'coordinates': [[x, cy], [x + d, cy]]}
        return {'type': 'Feature', 'properties': props, 'geometry': geometry}

    write_layers(
        tmp_path / 'gj',
        {
            'BRIDGE': [line(cx, {'OBJNAM': 'Koebrug', 'COMCHA': '18,22'}), line(cx - 2 * d, {'COMCHA': '18,22'})],
            'RDOCAL': [point(cx, cy + d, {'COMCHA': '20', 'ORIENT': '135'})],
        },
    )
    out = tmp_path / 'cell.000'
    unit_cell(tmp_path / 'gj', out, unit, fc)
    recs = records(out)
    head = dict(recs[0])
    attrs, types = code_table(head['ATCS']), code_table(head['ITCS'])
    assert code_table(head['IACS']) == {1: 'AdditionalInformation'}
    assert code_table(head['ARCS']) == {1: 'theInformation'}
    information = [dict(rec) for rec in recs if 'IRID' in dict(rec)]
    # Two bridges on the same channels share one record.
    assert len(information) == 1
    irid = information[0]['IRID']
    assert types[struct.unpack('<H', irid[5:7])[0]] == 'ContactDetails'
    assert attribute_rows(information[0]['ATTR'], attrs) == [
        ('communicationChannel', 1, 0, '18'),
        ('communicationChannel', 2, 0, '22'),
    ]
    assert struct.unpack('<I', head['DSSI'][36:40])[0] == 1
    links = [rec for rec in recs if any(tag == 'INAS' for tag, _ in rec)]
    assert len(links) == 2
    for rec in links:
        inas = dict(rec)['INAS']
        assert inas[0] == s101.IR and struct.unpack('<IHHB', inas[1:10]) == (1, 1, 1, s101.INSERT)
        assert 'communicationChannel' not in [r[0] for r in attribute_rows(dict(rec).get('ATTR', s101.FT), attrs)]
    by_type = {code: rows for code, rows, _ in features(out)}
    assert by_type['RadioCallingInPoint'] == [('communicationChannel', 1, 0, '20'), ('orientationValue', 1, 0, '135')]


def test_a_cell_without_linked_information_writes_no_information_tables(tmp_path):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    write_layers(tmp_path / 'gj', {'RDOCAL': [point((w + e) / 2, (s + n) / 2, {'COMCHA': '20'})]})
    out = tmp_path / 'cell.000'
    unit_cell(tmp_path / 'gj', out, unit, fc)
    recs = records(out)
    assert not {'ITCS', 'IACS', 'ARCS'} & {tag for tag, _ in recs[0]}
    assert not [rec for rec in recs if 'IRID' in dict(rec)]


def test_an_orientation_goes_where_the_feature_type_binds_it(tmp_path):
    mapper = s101.Mapper(catalogue(tmp_path))
    calling = mapper.attributes('RadioCallingInPoint', {'ORIENT': '135', 'COMCHA': '20'})
    assert [(a.code, a.value) for a in calling if a.code == 'orientationValue'] == [('orientationValue', '135')]
    [line] = mapper.attributes('NavigationLine', {'ORIENT': '42.5'})
    assert line.code == 'orientation' and [(c.code, c.value) for c in line.subs] == [('orientationValue', '42.5')]


def test_the_overview_keeps_an_area_its_simplification_leaves_invalid(tmp_path):
    from osgeo import ogr

    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    dx, dy = (e - w) / 4, (n - s) / 4
    # Simplified, a ring that crosses itself still does, which GEOS refuses to cut.
    bowtie = ogr.CreateGeometryFromWkt(
        f'POLYGON(({w + dx!r} {s + dy!r},{e - dx!r} {n - dy!r},{e - dx!r} {s + dy!r},'
        f'{w + dx!r} {n - dy!r},{w + dx!r} {s + dy!r}))'
    )
    content = s101.Content(s101.Mapper(catalogue(tmp_path)))
    content.shapes.append(s101.Shape('RESARE', 'RestrictedArea', [], bowtie, 'surface', None, None))
    out = s101.overview(content, unit)
    assert [shape.layer for shape in out.shapes] == ['RESARE']
    assert out.shapes[0].geom.IsValid()


def test_the_overview_keeps_the_detail_geometry_where_geos_refuses_the_simplified_one(tmp_path, monkeypatch):
    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    dx, dy = (e - w) / 4, (n - s) / 4
    area = s101.box_polygon(w + dx, s + dy, e - dx, n - dy)
    attrs = [s101.Attr('featureName', 'Kept')]
    content = s101.Content(s101.Mapper(catalogue(tmp_path)))
    content.shapes.append(s101.Shape('RESARE', 'RestrictedArea', attrs, area, 'surface', None, None))

    def refuse(geom):
        raise RuntimeError('TopologyException')

    monkeypatch.setattr(s101, 'valid', refuse)
    [kept] = s101.overview(content, unit).shapes
    assert (kept.layer, kept.code, kept.attrs) == ('RESARE', 'RestrictedArea', attrs)
    assert kept.geom.Equals(area)


def test_contours_skip_the_empty_lines_two_boundaries_can_meet_in():
    from osgeo import ogr

    a = ogr.CreateGeometryFromWkt('LINESTRING (0 0, 1 0)')
    b = ogr.CreateGeometryFromWkt('LINESTRING (1 0, 2 0)')
    merged = s101_overview.merge_lines([a, ogr.Geometry(ogr.wkbLineString), b])
    assert [line.GetPointCount() for line in merged] == [3]


def scattered_reef_unit(tmp_path, land=False):
    """Back Reef Slope pieces 20 m a side: two 150 m apart, one 350 m off them and
    one 2 km off; with land, an island between the first two."""
    import math

    from odc import build_unit

    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    north = 1 / s101.s101_overview.METRES_PER_DEGREE  # a metre, in degrees
    east = north / math.cos(math.radians((s + n) / 2))
    small = 20 * north
    props = {'WATLEV': 3, 'NATSUR': '14', 'INFORM': f'Back Reef Slope: {build_unit.ACA_SRC}'}
    pieces = {
        'a': reef_square(0, 0, small),
        'b': reef_square(170 * east, 0, small),
        'c': reef_square(170 * east, 370 * north, small),
        'far': reef_square(0, 2000 * north, small),
    }
    layers = {'OBSTRN': [polygon(rings, props) for rings in pieces.values()]}
    if land:
        layers['LNDARE'] = [polygon(reef_square(60 * east, -20 * north, 60 * north), {})]
    write_layers(tmp_path / 'gj', layers)
    return unit, pieces


def centre(*squares):
    from osgeo import ogr

    xs = [x for rings in squares for x, _ in rings[0]]
    ys = [y for rings in squares for _, y in rings[0]]
    return ogr.CreateGeometryFromWkt(f'POINT({(min(xs) + max(xs)) / 2} {(min(ys) + max(ys)) / 2})')


def is_foul_area(shape):
    return shape.code == 'Obstruction' and any(
        a.code == 'categoryOfObstruction' and a.value == '6' for a in shape.attrs
    )


def test_scattered_reef_pieces_within_the_gap_are_charted_as_one_foul_area(tmp_path):
    unit, pieces = scattered_reef_unit(tmp_path)
    fc = catalogue(tmp_path)
    content = s101.read_unit(str(tmp_path / 'gj'), unit, fc)

    detail = [s for s in content.shapes if s.code == 'Obstruction']
    assert len(detail) == 3
    [area] = [s for s in detail if is_foul_area(s)]
    # The two pieces 150 m apart and the water between them; the one 350 m off stays a danger.
    assert all(area.geom.Contains(centre(pieces[p])) for p in 'ab')
    assert area.geom.Contains(centre(pieces['a'], pieces['b']))
    assert not area.geom.Intersects(centre(pieces['c']))
    # The overview groups pieces up to 500 m apart; the one 2 km off stays a danger.
    summary = [s for s in s101.overview(content, unit).shapes if s.code == 'Obstruction']
    assert len(summary) == 2
    [area] = [s for s in summary if is_foul_area(s)]
    assert all(area.geom.Contains(centre(pieces[p])) for p in 'abc')
    assert not area.geom.Intersects(centre(pieces['far']))

    out = tmp_path / 'cell.000'
    unit_cell(tmp_path / 'gj', out, unit, fc)
    rows = [rows for code, rows, _ in features(out) if code == 'Obstruction']
    [foul_rows] = [r for r in rows if ('categoryOfObstruction', 1, 0, '6') in r]
    # S-52's clearance depth for a foul area, which S-101 marks with one isolated danger.
    assert ('defaultClearanceDepth', 1, 0, '0.01') in foul_rows
    assert ('waterLevelEffect', 1, 0, '3') in foul_rows
    assert any(r[0] == 'text' and r[3].startswith(s101.REEF_FOUL_INFORM) for r in foul_rows)


def test_a_foul_area_stays_off_land_and_off_reefs_charted_as_shallow_water(tmp_path):
    from odc import build_unit

    unit, pieces = scattered_reef_unit(tmp_path, land=True)
    # A reef charted as shallow water between the second and third piece, more than
    # 50 m from either, so neither joins it.
    layers = json.loads((tmp_path / 'gj' / 'OBSTRN.geojson').read_text())
    w, s, e, n = unit.bounds
    north = 1 / s101.s101_overview.METRES_PER_DEGREE
    x0 = pieces['b'][0][0][0]
    y0 = pieces['b'][0][0][1] + 110 * north
    reef = [[[x0, y0], [x0, y0 + 80 * north], [x0 + 80 * north, y0 + 80 * north], [x0 + 80 * north, y0], [x0, y0]]]
    layers['features'].append(
        polygon(reef, {'WATLEV': 3, 'NATSUR': '14', 'INFORM': f'Reef Crest: {build_unit.ACA_SRC}'})
    )
    (tmp_path / 'gj' / 'OBSTRN.geojson').write_text(json.dumps(layers))

    content = s101.read_unit(str(tmp_path / 'gj'), unit, catalogue(tmp_path))
    land = [s.geom for s in content.shapes if s.code == 'LandArea']
    shallow = [s.geom for s in content.shapes if s.code == 'DepthArea']
    assert land and shallow
    for shapes in (content.shapes, s101.overview(content, unit).shapes):
        areas = [s for s in shapes if is_foul_area(s)]
        assert any(a.geom.Contains(centre(pieces['a'])) for a in areas)
        for area in areas:
            for other in land + shallow:
                assert area.geom.Intersection(other).GetArea() < 1e-12


def test_units_beside_each_other_chart_the_same_foul_area_at_their_seam(tmp_path):
    import math

    from osgeo import ogr

    from odc import build_unit

    west, east_unit = Unit.parse('z9-492-288'), Unit.parse('z9-493-288')
    w, s, seam, n = west.bounds
    north = 1 / s101.s101_overview.METRES_PER_DEGREE
    east = north / math.cos(math.radians((s + n) / 2))
    y = (s + n) / 2
    props = {'WATLEV': 3, 'NATSUR': '14', 'INFORM': f'Back Reef Slope: {build_unit.ACA_SRC}'}
    # A chain of pieces 20 m a side, 150 m apart, bending north east of the seam and
    # reaching beyond both units' build margins: a unit that sees too little of it
    # would join other pieces across the seam. Its far east end dries, which only
    # the eastern unit sees.
    chain = []
    for k in range(-20, 21):
        x0, y0 = seam + (170 * k + 5) * east, y + (2 * k * k if k > 0 else 0) * north
        chain.append(
            [[[x0, y0], [x0, y0 + 20 * north], [x0 + 20 * east, y0 + 20 * north], [x0 + 20 * east, y0], [x0, y0]]]
        )
    line = ogr.CreateGeometryFromWkt(f'LINESTRING({seam} {s},{seam} {n})')

    def seam_of(unit, overview):
        x0, y0, x1, y1 = unit.build_box.bbox
        box = ogr.CreateGeometryFromWkt(f'POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))')
        gj = tmp_path / f'{unit.x}-{overview}'
        inside = [
            rings
            for rings in chain
            if box.Contains(ogr.CreateGeometryFromJson(json.dumps({'type': 'Polygon', 'coordinates': rings})))
        ]
        assert len(inside) < len(chain)
        drying = {**props, 'WATLEV': 4}
        far_east = seam + 8 * 170 * east
        write_layers(
            gj, {'OBSTRN': [polygon(rings, drying if rings[0][0][0] > far_east else props) for rings in inside]}
        )
        content = s101.read_unit(str(gj), unit, catalogue(tmp_path))
        # The overview's grouping, before it is simplified like everything else in the overview.
        shapes = content.overview_reefs if overview else content.shapes
        areas = [shape for shape in shapes if is_foul_area(shape)]
        assert areas
        at_seam = {tuple(sorted(a.key() for a in shape.attrs)) for shape in areas if shape.geom.Distance(line) < 1e-9}
        return s101.union([shape.geom for shape in areas]).Boundary().Intersection(line), at_seam

    for overview in (False, True):
        (here, attrs_here), (there, attrs_there) = seam_of(west, overview), seam_of(east_unit, overview)
        assert not here.IsEmpty()
        assert here.SymmetricDifference(there).Length() < 1e-9
        assert attrs_here == attrs_there


def test_a_long_piece_and_a_drying_piece_stay_dangers_of_their_own(tmp_path):
    import math

    from odc import build_unit

    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    north = 1 / s101.s101_overview.METRES_PER_DEGREE
    east = north / math.cos(math.radians((s + n) / 2))
    zone = {'NATSUR': '14', 'INFORM': f'Back Reef Slope: {build_unit.ACA_SRC}'}

    def piece(x, y, width, height):
        x0, y0 = (w + e) / 2 + x * east, (s + n) / 2 + y * north
        x1, y1 = x0 + width * east, y0 + height * north
        return [[[x0, y0], [x0, y1], [x1, y1], [x1, y0], [x0, y0]]]

    write_layers(
        tmp_path / 'gj',
        {
            'OBSTRN': [
                polygon(piece(0, 0, 20, 20), {**zone, 'WATLEV': 3}),
                polygon(piece(150, 0, 20, 20), {**zone, 'WATLEV': 3}),
                # 150 m from them, but 300 m long: its hull would reach far beyond the gap.
                polygon(piece(0, 170, 300, 5), {**zone, 'WATLEV': 3}),
                # Drying, 150 m from the first two.
                polygon(piece(0, -170, 20, 20), {**zone, 'WATLEV': 4}),
            ]
        },
    )
    content = s101.read_unit(str(tmp_path / 'gj'), unit, catalogue(tmp_path))
    dangers = [s for s in content.shapes if s.code == 'Obstruction']
    assert len(dangers) == 3
    [area] = [s for s in dangers if is_foul_area(s)]
    assert area.geom.Contains(centre(piece(0, 0, 20, 20), piece(150, 0, 20, 20)))
    assert ('waterLevelEffect', '3') in {(a.code, a.value) for a in area.attrs}


def test_an_anchor_berth_charted_as_point_and_area_is_one_feature(tmp_path):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    cx, cy = (w + e) / 2, (s + n) / 2
    d = (e - w) / 100
    circle = [[cx - d, cy - d], [cx - d, cy + d], [cx + d, cy + d], [cx + d, cy - d], [cx - d, cy - d]]
    write_layers(
        tmp_path / 'gj',
        {
            'ACHBRT': [
                polygon([circle], {'OBJNAM': 'A1', 'RADIUS': 333}),
                point(cx, cy, {'OBJNAM': 'A1', 'RADIUS': 333}),
                point(cx + d / 2, cy, {'OBJNAM': 'A2', 'RADIUS': 333}),
                point(cx + 3 * d, cy, {'OBJNAM': 'A1', 'RADIUS': 333}),
                polygon([circle], {}),
                point(cx - d / 2, cy, {}),
            ]
        },
    )
    content = s101.read_unit(str(tmp_path / 'gj'), unit, fc)
    spots = sorted((s.lon, s.lat) for s in content.spots if s.code == 'AnchorBerth')
    assert spots == sorted([(cx + d / 2, cy), (cx + 3 * d, cy), (cx - d / 2, cy)])
    assert [s.kind for s in content.shapes if s.code == 'AnchorBerth'] == ['surface', 'surface']
    out = tmp_path / 'cell.000'
    unit_cell(tmp_path / 'gj', out, unit, fc)
    berths = [[r[3] for r in rows if r[0] == 'name'] for code, rows, _ in features(out) if code == 'AnchorBerth']
    # The area, the berth beside it of another name and the one outside it;
    # an unnamed area and point, which nothing says are one berth, both stay.
    assert sorted(berths) == [[], [], ['A1'], ['A1'], ['A2']]


def test_an_anchor_berth_point_stays_when_its_area_cannot_be_cut(tmp_path, monkeypatch):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    cx, cy = (w + e) / 2, (s + n) / 2
    d = (e - w) / 100
    circle = [[cx - d, cy - d], [cx - d, cy + d], [cx + d, cy + d], [cx + d, cy - d], [cx - d, cy - d]]
    write_layers(
        tmp_path / 'gj',
        {'ACHBRT': [polygon([circle], {'OBJNAM': 'A1'}), point(cx, cy, {'OBJNAM': 'A1'})]},
    )
    cut = s101.cut

    def refuse_areas(geometry, box):
        if geometry.GetGeometryName() in ('POLYGON', 'MULTIPOLYGON'):
            raise RuntimeError('GEOS refused the ring')
        return cut(geometry, box)

    monkeypatch.setattr(s101, 'cut', refuse_areas)
    content = s101.read_unit(str(tmp_path / 'gj'), unit, fc)
    assert [(s.lon, s.lat) for s in content.spots if s.code == 'AnchorBerth'] == [(cx, cy)]
    assert not [s for s in content.shapes if s.code == 'AnchorBerth']


def test_an_anchor_berth_point_stays_where_its_area_is_charted_only_closer_in(tmp_path):
    fc = catalogue(tmp_path)
    unit = Unit.parse('z9-492-288')
    w, s, e, n = unit.bounds
    cx, cy = (w + e) / 2, (s + n) / 2
    d = (e - w) / 100
    circle = [[cx - d, cy - d], [cx - d, cy + d], [cx + d, cy + d], [cx + d, cy - d], [cx - d, cy - d]]
    area = polygon([circle], {'OBJNAM': 'A1'})
    area['tippecanoe'] = {'minzoom': 13}
    write_layers(tmp_path / 'gj', {'ACHBRT': [area, point(cx, cy, {'OBJNAM': 'A1'}, minzoom=11)]})
    content = s101.read_unit(str(tmp_path / 'gj'), unit, fc)
    assert [(s.lon, s.lat) for s in content.spots if s.code == 'AnchorBerth'] == [(cx, cy)]


def test_cut_keeps_an_area_whose_outline_doubles_back_within_a_cell_unit():
    from osgeo import ogr

    # A reef depth area from New Caledonia, reduced to what still makes GEOS's
    # snap rounding fail: its outline doubles back by less than 1e-7 degrees.
    reef = ogr.CreateGeometryFromWkt(
        'POLYGON ((166.6324996 -22.6122127, 166.6287716 -22.6128415, 166.63125 -22.6117716, '
        '166.63130316186798 -22.61182476186799, 166.63126435 -22.611785950000005, '
        '166.6304140823219 -22.610835032339864, 166.6324996 -22.6122127), '
        '(166.6313167111276 -22.61183831112758, 166.6312957760018 -22.611754523998222, '
        '166.63126435 -22.611785949999994, 166.6313167111276 -22.61183831112758))'
    )
    assert reef.IsValid()
    with pytest.raises(RuntimeError):
        reef.SetPrecision(1 / s101.CMF_XY)
    box = s101.box_polygon(166.6, -22.7, 166.7, -22.6)

    geom = s101.cut(reef, box)

    assert geom.GetDimension() == 2
    assert geom.IsValid()
    # Rounding moves each edge by at most half a cell unit.
    assert geom.SymDifference(reef).GetArea() < reef.Boundary().Length() / s101.CMF_XY / 2
