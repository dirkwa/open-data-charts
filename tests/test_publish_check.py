import json
import sqlite3

import pytest

pytest.importorskip('osgeo')

from odc import publish_check  # noqa: E402
from odc.grid import MAX_ZOOM, UNIT_ZOOM  # noqa: E402
from odc.index import asset_name  # noqa: E402

VERSION = 'abcdef0123456789'


def write_unit(built, unit_id, layers=None, zooms=None, padding=0):
    layers = {'LNDARE': 3, 'DEPARE': 5} if layers is None else layers
    zooms = range(UNIT_ZOOM, MAX_ZOOM + 1) if zooms is None else zooms
    path = built / asset_name(unit_id, VERSION)
    stats = {'tilestats': {'layers': [{'layer': name, 'count': n} for name, n in layers.items()]}}
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE metadata (name TEXT, value TEXT)')
        db.execute('CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)')
        db.execute("INSERT INTO metadata VALUES ('json', ?)", (json.dumps(stats),))
        db.executemany('INSERT INTO tiles VALUES (?, 0, 0, ?)', [(z, b'x' * padding) for z in zooms])
    return path


def plan(build, removed=()):
    return {'region': 'r', 'build': list(build), 'versions': {u: VERSION for u in build}, 'removed': list(removed)}


def published(*units):
    return {'units': [{'id': u, 'region': 'r', 'size': size} for u, size in units]}


def test_a_sound_unit_passes(tmp_path):
    write_unit(tmp_path, 'z9-1-1')
    assert publish_check.problems(plan(['z9-1-1']), tmp_path, None) == []


def test_a_unit_with_neither_land_nor_depth_areas_is_refused(tmp_path):
    write_unit(tmp_path, 'z9-1-1', layers={'SOUNDG': 10, 'DEPARE': 0})
    assert publish_check.problems(plan(['z9-1-1']), tmp_path, None) == ['z9-1-1: no LNDARE or DEPARE features']


def test_a_unit_missing_a_zoom_is_refused(tmp_path):
    write_unit(tmp_path, 'z9-1-1', zooms=range(UNIT_ZOOM, MAX_ZOOM))
    assert publish_check.problems(plan(['z9-1-1']), tmp_path, None) == [f'z9-1-1: no tiles at zoom {MAX_ZOOM}']


def test_a_unit_not_built_is_refused(tmp_path):
    assert publish_check.problems(plan(['z9-1-1']), tmp_path, None) == ['z9-1-1: not built']


def test_a_unit_shrunk_below_half_its_published_size_is_refused(tmp_path):
    size = write_unit(tmp_path, 'z9-1-1').stat().st_size
    assert publish_check.problems(plan(['z9-1-1']), tmp_path, published(('z9-1-1', size * 2 - 1))) == []
    [problem] = publish_check.problems(plan(['z9-1-1']), tmp_path, published(('z9-1-1', size * 3)))
    assert problem.startswith('z9-1-1: ') and 'replaces' in problem


def test_only_the_regions_own_units_count_as_published(tmp_path):
    size = write_unit(tmp_path, 'z9-1-1').stat().st_size
    other = {'units': [{'id': 'z9-1-1', 'region': 'other', 'size': size * 10}]}
    assert publish_check.problems(plan(['z9-1-1']), tmp_path, other) == []


def test_a_few_units_may_leave_but_not_a_large_share():
    units = published(*[(f'z9-{i}-0', 1) for i in range(40)])
    assert publish_check.problems(plan([], removed=['z9-0-0', 'z9-1-0']), None, units) == []
    [problem] = publish_check.problems(plan([], removed=['z9-0-0', 'z9-1-0', 'z9-2-0']), None, units)
    assert problem.startswith('3 of 40 published units would leave the index')


def test_force_reports_and_passes(tmp_path, monkeypatch, capsys):
    (tmp_path / 'plan.json').write_text(json.dumps(plan(['z9-1-1'])))
    built = tmp_path / 'built'
    built.mkdir()
    monkeypatch.setattr('sys.argv', ['x', str(tmp_path / 'plan.json'), str(built), '-'])
    with pytest.raises(SystemExit):
        publish_check.main()
    monkeypatch.setattr('sys.argv', ['x', str(tmp_path / 'plan.json'), str(built), '-', '--force'])
    publish_check.main()
    assert '::warning::r: z9-1-1: not built' in capsys.readouterr().out


TILE57_REPORT = """101ODCXZ12-3936-2306.000
  detected S-101: true
  DSSI counts: point=12 multi=1 curve=9 composite=0 surface=4 feature=20 info=0
  parsed: points=12 multis=1 curves=9 composites=0 surfaces=4 features=20 infos=0
  feature classes: 6 distinct (0 unresolved codes)
  portrayal: ok=19 empty=0 ERROR=0 (of 19 adapted)
"""


def test_a_cell_tile57_reads_whole_passes():
    assert publish_check.tile57_cell_fault(TILE57_REPORT) is None


@pytest.mark.parametrize(
    ('change', 'fault'),
    [
        (('detected S-101: true', 'detected S-101: false'), 'not read as S-101'),
        (('features=20', 'features=0'), '0 of 20 feature records read'),
        (('(0 unresolved codes)', '(2 unresolved codes)'), '2 unresolved codes'),
        (('ERROR=0', 'ERROR=3'), '3 features failed the portrayal'),
        (('  portrayal: ok=19 empty=0 ERROR=0 (of 19 adapted)\n', ''), 'not portrayed'),
    ],
)
def test_tile57_names_what_is_wrong_with_a_cell(change, fault):
    assert publish_check.tile57_cell_fault(TILE57_REPORT.replace(*change)) == fault


def test_attribute_text_does_not_read_as_a_report_line():
    fake = '    {"text":"portrayal: ok=1 empty=0 ERROR=0"}\n'
    report = TILE57_REPORT.replace('ERROR=0', 'ERROR=3').replace('  portrayal:', fake + '  portrayal:')
    assert publish_check.tile57_cell_fault(report) == '3 features failed the portrayal'
