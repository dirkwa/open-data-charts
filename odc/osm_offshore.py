"""A sea's OpenStreetMap seamarks as one OSM extract, for the regions whose
country extracts end near the coast: Geofabrik's and openstreetmap.fr's
reach about 12 nm out, so traffic separation schemes, buoys and platforms
farther offshore are in none of them.

The extract is read from the Overpass API, square by square, and published
in the release `osm-offshore` as `<sea>.osm.pbf`; a region lists that asset
among its extracts (`OFFSHORE_URL`), and odc.sources merges it with the
others like any extract.

A square no instance answers is taken from the published extract, when
there is one, so an outage of a few squares still refreshes the others.

Usage:
  python3 -m odc.osm_offshore <offshore/<id>.json> <out.osm.pbf> [<published.osm.pbf>]
"""

import http.client
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse

from odc import shom

RELEASE = 'osm-offshore'
OFFSHORE_URL = 'https://github.com/dirkwa/open-data-charts/releases/download/' + RELEASE + '/{id}.osm.pbf'
# Instances that answer a sea's square in about a minute; a refusal or a
# timeout goes on to the next.
ENDPOINTS = (
    'https://overpass-api.de/api/interpreter',
    'https://maps.mail.ru/osm/tools/overpass/api/interpreter',
    'https://overpass.private.coffee/api/interpreter',
)
SQUARE_DEG = 2.0
QUERY_TIMEOUT_S = 300
# An instance whose database is down answers at once with an error, often
# for a quarter of an hour or more; the rounds wait that out.
ROUNDS = 6
ROUND_WAIT_S = 120
# A stalled instance costs a request's whole timeout each round: past this
# much fetching in a run, the remaining squares come from the published
# extract, so the run still publishes inside the job's 240 minutes.
FETCH_BUDGET_S = 180 * 60
# What the region builds read from OSM out there: the seamarks and what
# odc.seamarks reads as one without their tags (osm.SEAMARK_FILTER).
SELECTORS = (
    'nwr["seamark:type"]',
    'way["power"="cable"]["location"~"^(underwater|submarine)$"]',
    'way["man_made"="pipeline"]["location"~"^(underwater|submarine)$"]',
    'node["generator:source"="wind"]',
    'nwr["landuse"="aquaculture"]',
    'nwr["historic"="wreck"]',
    'nwr["man_made"="offshore_platform"]',
)


def squares(bbox, step=SQUARE_DEG):
    """bbox cut into squares on whole multiples of step, so the same square
    is asked for whatever the sea's box."""
    minlon, minlat, maxlon, maxlat = bbox
    for y in range(math.floor(minlat / step), math.ceil(maxlat / step)):
        for x in range(math.floor(minlon / step), math.ceil(maxlon / step)):
            yield (
                max(minlon, x * step),
                max(minlat, y * step),
                min(maxlon, (x + 1) * step),
                min(maxlat, (y + 1) * step),
            )


def query(square):
    """Overpass QL for the objects in square and everything they are made
    of, with the versions and times odc.sources needs to merge extracts."""
    w, s, e, n = square
    selected = ''.join(f'{selector};' for selector in SELECTORS)
    return f'[out:xml][timeout:{QUERY_TIMEOUT_S}][bbox:{s},{w},{n},{e}];({selected});(._;>;);out meta;'


def complete(path):
    """An Overpass answer that ran out of time or memory still ends well
    formed, with a remark instead of the objects."""
    with open(path, 'rb') as fh:
        fh.seek(max(0, os.path.getsize(path) - 4096))
        tail = fh.read()
    return tail.rstrip().endswith(b'</osm>') and b'<remark>' not in tail


def problem(path):
    """What an incomplete answer says went wrong: the remark of an answer
    that ran out of time, or the error of Overpass's HTML error page."""
    with open(path, 'rb') as fh:
        fh.seek(max(0, os.path.getsize(path) - 4096))
        tail = fh.read().decode('utf-8', 'replace')
    found = re.search(r'<remark>(.*?)</remark>|Error</strong>:(.*?)</p>', tail, re.S)
    message = ' '.join((found.group(1) or found.group(2) or '').split()) if found else ''
    return message or 'cut off'


def fetch_square(square, path, endpoints=ENDPOINTS, rounds=ROUNDS, wait=ROUND_WAIT_S, deadline=math.inf):
    data = urllib.parse.urlencode({'data': query(square)})
    for attempt in range(rounds):
        if attempt:
            if time.monotonic() + wait * attempt > deadline:
                break
            time.sleep(wait * attempt)
        for endpoint in endpoints:
            if time.monotonic() > deadline:
                break
            try:
                with shom.get(f'{endpoint}?{data}', timeout=QUERY_TIMEOUT_S + 60, tries=1) as response:
                    with open(path, 'wb') as fh:
                        fh.write(response.read())
            # A connection cut mid-answer raises IncompleteRead, no OSError.
            except (OSError, http.client.HTTPException) as error:
                print(f'osm-offshore: {endpoint} {square} failed ({error})', flush=True)
                continue
            if complete(path):
                return
            print(f'osm-offshore: {endpoint} {square} answered incompletely ({problem(path)})', flush=True)
    raise RuntimeError(f'no Overpass instance answered for {square}')


def published_square(square, published, path):
    """square cut out of the published extract, with every way and relation
    crossing its edge whole, as Overpass's recursion gives them."""
    w, s, e, n = square
    subprocess.run(
        ['osmium', 'extract', '-O', '-s', 'smart', '-S', 'types=any', '-b', f'{w},{s},{e},{n}', '-o', path, published],
        check=True,
    )


def build(sea, out, published=None, budget=FETCH_BUDGET_S):
    deadline = time.monotonic() + budget
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for i, square in enumerate(squares(sea['bbox'])):
            path = os.path.join(tmp, f'square{i}.osm')
            try:
                fetch_square(square, path, deadline=deadline)
            except RuntimeError:
                if not published:
                    raise
                path = os.path.join(tmp, f'square{i}.osm.pbf')
                published_square(square, published, path)
                print(f'::warning::osm-offshore: {square} kept from the published extract', flush=True)
            parts.append(path)
            print(f'osm-offshore: {square} {os.path.getsize(path)} bytes', flush=True)
        # An object crossing a square's edge comes in both answers: merge
        # writes it once, and time-filter keeps the newest version where two
        # instances answered from different snapshots.
        merged = os.path.join(tmp, 'merged.osm.pbf')
        subprocess.run(['osmium', 'merge', '-O', '-o', merged, *parts], check=True)
        subprocess.run(['osmium', 'time-filter', '-O', '-o', out, merged], check=True)


def main():
    path, out = sys.argv[1:3]
    published = sys.argv[3] if len(sys.argv) > 3 else None
    with open(path, encoding='utf-8') as fh:
        build(json.load(fh), out, published)


if __name__ == '__main__':
    main()
