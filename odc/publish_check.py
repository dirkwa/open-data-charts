"""Refuse to publish a region's build that looks broken, before any asset
goes up: a source that answers but gives nothing fails no fetch, and its
units would replace good ones on every boat that updates.

Usage:
  python3 -m odc.publish_check <plan.json> <built dir> <old index or -> [--force]

Exits non-zero, naming every unit at fault, when a built unit has no tile
at some zoom, holds neither land nor depth areas, is less than
MIN_SIZE_RATIO of the size it replaces, or when the plan drops more than
MAX_REMOVED_SHARE of the region's published units. --force reports the
same and passes, for a manual run whose loss is intended.
"""

import json
import os
import sqlite3
import sys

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


def problems(plan, built_dir, old_index):
    published = {u['id']: u for u in (old_index or {}).get('units', []) if u.get('region') == plan['region']}
    found = []
    for unit_id in plan['build']:
        path = os.path.join(built_dir, asset_name(unit_id, plan['versions'][unit_id]))
        size = published.get(unit_id, {}).get('size')
        found += [f'{unit_id}: {fault}' for fault in unit_faults(path, size)]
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
    found = problems(plan, built_dir, old_index)
    for problem in found:
        print(f'::{"warning" if force else "error"}::{plan["region"]}: {problem}', flush=True)
    print(f'{len(plan["build"])} built units checked, {len(found)} problems{" (forced)" if force and found else ""}')
    if found and not force:
        sys.exit(1)


if __name__ == '__main__':
    main()
