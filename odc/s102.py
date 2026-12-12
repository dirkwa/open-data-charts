"""Each built unit's S-102 bathymetric surfaces, from the depth grids
odc.build_unit wrote for it, in one zip: an overview surface over the unit's
z9 tile and a detail surface per z12 tile where surveys give depths.

Usage: python3 -m odc.s102 <plan.json> <built dir>

Runs in GDAL's full image: the builder's GDAL has no HDF5, which GDAL's S-102
writer (3.13) needs. Imports nothing but GDAL and the standard library, which
that image has.
"""

import glob
import json
import os
import shutil
import sys
import tempfile
import zipfile
from datetime import date

from osgeo import gdal

gdal.UseExceptions()

GRIDS_SUFFIX = '.s102'
ASSET_SUFFIX = '.s102.zip'
# S-102 datasets are named 102, a four-character producer code, then free text.
DATASET_PREFIX = '102ODCXZ'
DATASET_SUFFIX = '.h5'
GRID_SUFFIX = '.tif'


def grids_dir(unit_id, version):
    return f'{unit_id}.{version}{GRIDS_SUFFIX}'


def asset_name(unit_id, version):
    return f'{unit_id}.{version}{ASSET_SUFFIX}'


def dataset_name(z, x, y):
    return f'{DATASET_PREFIX}{z}-{x}-{y}{DATASET_SUFFIX}'


def grid_file(z, x, y):
    return dataset_name(z, x, y)[: -len(DATASET_SUFFIX)] + GRID_SUFFIX


def parse_dataset(name):
    """(z, x, y) of the tile a dataset covers."""
    z, x, y = name[len(DATASET_PREFIX) : -len(DATASET_SUFFIX)].split('-')
    return int(z), int(x), int(y)


def write_surfaces(built, vertical_datum, issued=None):
    """Turns every unit's depth grids in `built` into its zip of S-102 surfaces, then drops the grids."""
    issued = issued or date.today()
    for grids in sorted(glob.glob(os.path.join(built, '*' + GRIDS_SUFFIX))):
        out = grids[: -len(GRIDS_SUFFIX)] + ASSET_SUFFIX
        with tempfile.TemporaryDirectory() as tmp:
            tmp_zip = out + '.tmp'
            with zipfile.ZipFile(tmp_zip, 'w', zipfile.ZIP_DEFLATED) as archive:
                for grid in sorted(glob.glob(os.path.join(grids, '*' + GRID_SUFFIX))):
                    name = os.path.basename(grid)[: -len(GRID_SUFFIX)] + DATASET_SUFFIX
                    surface = os.path.join(tmp, name)
                    gdal.Translate(
                        surface,
                        grid,
                        format='S102',
                        creationOptions=[f'VERTICAL_DATUM={vertical_datum}'],
                    )
                    info = zipfile.ZipInfo(name, (issued.year, issued.month, issued.day, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with open(surface, 'rb') as fh:
                        archive.writestr(info, fh.read())
                    os.remove(surface)
            os.replace(tmp_zip, out)
        shutil.rmtree(grids)


def main():
    plan_path, built = sys.argv[1:]
    with open(plan_path, encoding='utf-8') as fh:
        plan = json.load(fh)
    if plan.get('vertical_datum') is None:
        return
    write_surfaces(built, plan['vertical_datum'])


if __name__ == '__main__':
    main()
