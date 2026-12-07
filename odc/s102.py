"""Each built unit's S-102 bathymetric surface, from the depths odc.build_unit
wrote for it.

Usage: python3 -m odc.s102 <plan.json> <built dir>

Runs in GDAL's full image: the builder's GDAL has no HDF5, which GDAL's S-102
writer (3.13) needs. Imports nothing but GDAL, which that image has.
"""

import glob
import json
import os
import sys

from osgeo import gdal

gdal.UseExceptions()

GRID_SUFFIX = '.s102.tif'
SURFACE_SUFFIX = '.s102.h5'


def grid_name(unit_id, version):
    return f'{unit_id}.{version}{GRID_SUFFIX}'


def asset_name(unit_id, version):
    return f'{unit_id}.{version}{SURFACE_SUFFIX}'


def write_surfaces(built, vertical_datum):
    """Turns every depth grid in `built` into its S-102 surface, then drops the grid."""
    for grid in sorted(glob.glob(os.path.join(built, '*' + GRID_SUFFIX))):
        surface = grid[: -len(GRID_SUFFIX)] + SURFACE_SUFFIX
        gdal.Translate(
            surface,
            grid,
            format='S102',
            creationOptions=[f'VERTICAL_DATUM={vertical_datum}'],
        )
        os.remove(grid)


def main():
    plan_path, built = sys.argv[1:]
    with open(plan_path, encoding='utf-8') as fh:
        plan = json.load(fh)
    if plan.get('vertical_datum') is None:
        return
    write_surfaces(built, plan['vertical_datum'])


if __name__ == '__main__':
    main()
