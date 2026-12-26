"""Refuse to publish a region's build that looks broken, before any asset
goes up: a source that answers but gives nothing fails no fetch, and its
units would replace good ones on every boat that updates.

Usage:
  python3 -m odc.publish_check <plan.json> <built dir> <old index or -> [--force]

Exits non-zero, naming every unit at fault, when a built unit has no tile
at some zoom, holds neither land nor depth areas, is less than
MIN_SIZE_RATIO of the size it replaces, or when the plan drops more than
MAX_REMOVED_SHARE of the region's published units. With the environment
variable TILE57 naming a tile57 program, every S-101 cell is also read and
portrayed by it, a reader written apart from ours and from GDAL's, and a
cell it cannot read as S-101, whose codes it cannot resolve or whose
portrayal fails is a fault. --force reports the same and passes, for a
manual run whose loss is intended.
"""

import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

from odc import s101
from odc.grid import MAX_ZOOM, UNIT_ZOOM
from odc.index import asset_name

MIN_SIZE_RATIO = 0.5
MAX_REMOVED_SHARE = 0.05
# A handful of units may leave a region when its bbox or a coastline moves.
MAX_REMOVED_FLOOR = 2
# Every unit is land, water or both: one with neither layer was built from nothing.
SUBSTANCE_LAYERS = ('LNDARE', 'DEPARE')


def layer_counts(path):
    with sqlite3.connect(f'file:{path}?mode=ro', uri=True) as db:
        row = db.execute("SELECT value FROM metadata WHERE name = 'json'").fetchone()
    stats = json.loads(row[0]).get('tilestats', {}) if row else {}
    return {layer['layer']: layer.get('count', 0) for layer in stats.get('layers', [])}


def missing_zooms(path):
    with sqlite3.connect(f'file:{path}?mode=ro', uri=True) as db:
        present = {z for (z,) in db.execute('SELECT DISTINCT zoom_level FROM tiles')}
    return [z for z in range(UNIT_ZOOM, MAX_ZOOM + 1) if z not in present]


def unit_faults(path, published_size):
    if not os.path.exists(path):
        return ['not built']
    faults = []
    gaps = missing_zooms(path)
    if gaps:
        faults.append(f'no tiles at zoom {", ".join(map(str, gaps))}')
    counts = layer_counts(path)
    if not any(counts.get(layer) for layer in SUBSTANCE_LAYERS):
        faults.append(f'no {" or ".join(SUBSTANCE_LAYERS)} features')
    size = os.path.getsize(path)
    if published_size and size < MIN_SIZE_RATIO * published_size:
        faults.append(f'{size / 1e6:.1f} MB replaces {published_size / 1e6:.1f} MB')
    return faults


def tile57_cell_fault(report):
    """What tile57's `s101` report says is wrong with a cell, or None."""
    if re.search(r'^  detected S-101: true$', report, re.M) is None:
        return 'not read as S-101'
    declared = re.search(r'^  DSSI counts: (.*)', report, re.M)
    parsed = re.search(r'^  parsed: (.*)', report, re.M)
    if declared is None or parsed is None:
        return 'records not counted'
    # The dataset's own record counts (DSSI) against the records tile57 read.
    for (name, want), (_, got) in zip(
        re.findall(r'(\w+)=(\d+)', declared.group(1)), re.findall(r'(\w+)=(\d+)', parsed.group(1)), strict=True
    ):
        if want != got:
            return f'{got} of {want} {name} records read'
    unresolved = re.search(r'^  feature classes: .*\((\d+) unresolved codes\)', report, re.M)
    if unresolved is None or unresolved.group(1) != '0':
        return f'{unresolved.group(1) if unresolved else "unknown"} unresolved codes'
    portrayal = re.search(r'^  portrayal: ok=\d+ empty=\d+ ERROR=(\d+)', report, re.M)
    if portrayal is None:
        return 'not portrayed'
    if portrayal.group(1) != '0':
        return f'{portrayal.group(1)} features failed the portrayal'
    return None


def tile57_faults(cells_zip, tile57):
    faults = []
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(cells_zip) as zf:
        for name in sorted(n for n in zf.namelist() if n.endswith('.000')):
            path = zf.extract(name, tmp)
            # No sample features: their attribute values could read as a report line.
            # What is left of them (the pick report) comes out raw, not always as UTF-8.
            run = subprocess.run([tile57, 's101', path, '--features', '0'], capture_output=True, check=False)
            report = (run.stdout + run.stderr).decode('utf-8', 'replace')
            fault = f'exit status {run.returncode}' if run.returncode else tile57_cell_fault(report)
            if fault:
                faults.append(f'tile57: {os.path.basename(name)} {fault}')
    return faults


def problems(plan, built_dir, old_index, tile57=None):
    published = {u['id']: u for u in (old_index or {}).get('units', []) if u.get('region') == plan['region']}
    found = []
    for unit_id in plan['build']:
        path = os.path.join(built_dir, asset_name(unit_id, plan['versions'][unit_id]))
        size = published.get(unit_id, {}).get('size')
        found += [f'{unit_id}: {fault}' for fault in unit_faults(path, size)]
        cells = os.path.join(built_dir, s101.asset_name(unit_id, plan['versions'][unit_id]))
        if tile57 and os.path.exists(cells):
            found += [f'{unit_id}: {fault}' for fault in tile57_faults(cells, tile57)]
    removed = plan.get('removed', [])
    if len(removed) > max(MAX_REMOVED_FLOOR, MAX_REMOVED_SHARE * len(published)):
        found.append(f'{len(removed)} of {len(published)} published units would leave the index: {", ".join(removed)}')
    return found


def main():
    args = [a for a in sys.argv[1:] if a != '--force']
    force = len(args) != len(sys.argv) - 1
    if len(args) != 3:
        sys.exit(__doc__)
    plan_path, built_dir, old_path = args
    with open(plan_path, encoding='utf-8') as fh:
        plan = json.load(fh)
    old_index = None
    if old_path != '-' and os.path.exists(old_path):
        with open(old_path, encoding='utf-8') as fh:
            old_index = json.load(fh)
    found = problems(plan, built_dir, old_index, os.environ.get('TILE57'))
    for problem in found:
        print(f'::{"warning" if force else "error"}::{plan["region"]}: {problem}', flush=True)
    print(f'{len(plan["build"])} built units checked, {len(found)} problems{" (forced)" if force and found else ""}')
    if found and not force:
        sys.exit(1)


if __name__ == '__main__':
    main()
