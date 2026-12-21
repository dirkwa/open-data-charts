"""Build and tile units from a region's inputs (odc.sources) and reduced surveys.

Usage: python3 -m odc.run_unit <inputs dir> <surveys dir> <mirror-index.json> <plan.json> <out dir> <unit id> ...

Writes <out>/<unit>.<version>.mbtiles and <out>/<unit>.json for each unit,
<out>/<unit>.<version>.hillshade.mbtiles for a unit with terrain to shade,
<out>/<unit>.<version>.s101.zip, the unit as S-101 ENC cells,
<out>/<unit>.<version>.s122.zip, the ProtectedSeas Navigator sites reaching
the unit as S-122 marine protected areas, in a region with them, and, in a
region with a vertical datum, <out>/<unit>.<version>.s102/ with the depth
grids of a unit that has some, which odc.s102 makes the unit's S-102 surfaces.
"""

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from osgeo import gdal

from odc import build_unit, chart, hillshade, s101, s102
from odc.build_unit import MODEL_HOLE
from odc.grid import MAX_ZOOM, Unit
from odc.sources import DEM_MOSAIC_OPTIONS, dem_grids
from odc.tile import set_metadata

gdal.UseExceptions()


def dem_mosaic(inputs, work):
    """All of the region's DEM grids as one raster, as odc.units hashes them,
    or None for a region without a DEM."""
    grids = dem_grids(inputs)
    if not grids:
        return None
    os.makedirs(work, exist_ok=True)
    path = os.path.join(work, 'dem.vrt')
    gdal.BuildVRT(path, split_holes(grids, work), **DEM_MOSAIC_OPTIONS)
    nearest_holes(path)
    return path


def split_holes(grids, work):
    """The grids with each one the mosaic resamples and that marks unknown
    depth (build_unit.MODEL_HOLE) split in two: its depths with the holes
    taken out, then the holes alone. Resampling then never blends a hole
    marker into the depths beside it, which would read as high ground."""
    finest = min(abs(gdal.Open(path).GetGeoTransform()[1]) for path in grids)
    split = []
    for path in grids:
        ds = gdal.Open(path)
        if abs(ds.GetGeoTransform()[1]) <= finest * (1 + 1e-9):
            split.append(path)
            continue
        band = ds.GetRasterBand(1)
        heights = band.ReadAsArray()
        hole = heights == MODEL_HOLE
        if not hole.any():
            split.append(path)
            continue
        nodata = band.GetNoDataValue()
        stem = os.path.join(work, 'holes', os.path.splitext(os.path.basename(path))[0])
        os.makedirs(os.path.dirname(stem), exist_ok=True)
        for suffix, values in (
            ('.depths.tif', np.where(hole, nodata, heights)),
            ('.holes.tif', np.where(hole, MODEL_HOLE, nodata)),
        ):
            out = gdal.GetDriverByName('GTiff').CreateCopy(stem + suffix, ds)
            out.GetRasterBand(1).WriteArray(values.astype(heights.dtype))
            out = None
            split.append(stem + suffix)
    return split


HOLES_SOURCE = re.compile(
    r'<(\w+Source)(?: resampling="[^"]*")?>(\s*<SourceFilename[^>]*>[^<]*\.holes\.tif</SourceFilename>)'
)


def nearest_holes(vrt):
    """Cubicspline would spread a hole over every cell its kernel reaches;
    nearest keeps it to the cells the hole covers."""
    with open(vrt) as fh:
        text = fh.read()
    with open(vrt, 'w') as fh:
        fh.write(HOLES_SOURCE.sub(r'<\1 resampling="nearest">\2', text))


def build_args(inputs, surveys_dir, mirror_index, unit_id, work, geojson):
    args = [
        sys.executable,
        '-m',
        'odc.build_unit',
        '--unit',
        unit_id,
        '--wfs',
        os.path.join(inputs, 'wfs'),
        '--land',
        os.path.join(inputs, 'land.gpkg'),
        '--leves',
        surveys_dir,
        '--surveys',
        mirror_index,
        '--maxzoom',
        str(MAX_ZOOM),
        '--work',
        work,
        '--out',
        geojson,
    ]
    optional = {
        '--osm': os.path.join(inputs, 'osm.geojsonseq'),
        '--seamarks': os.path.join(inputs, 'seamarks.geojsonseq'),
        '--his': os.path.join(inputs, 'his.geojsonseq'),
        '--ihm-lights': os.path.join(inputs, 'ihm-lights.geojsonseq'),
        '--ihm-cables': os.path.join(inputs, 'ihm-cables.geojsonseq'),
        '--ihm-exercise-areas': os.path.join(inputs, 'ihm-exercise-areas.geojsonseq'),
        '--fis': os.path.join(inputs, 'fis.geojsonseq'),
        '--aquaculture': os.path.join(inputs, 'aquaculture.geojsonseq'),
        '--restrictions': os.path.join(inputs, 'restrictions.geojsonseq'),
        '--navigator': os.path.join(inputs, 'navigator.geojsonseq'),
        '--wrecks': os.path.join(inputs, 'wrecks.geojsonseq'),
        '--human-activities': os.path.join(inputs, 'human-activities'),
        '--water': os.path.join(inputs, 'water.geojsonseq'),
        '--nc-reefs': os.path.join(inputs, 'nc', 'reefs.geojson'),
        '--nc-structures': os.path.join(inputs, 'nc', 'structures.geojson'),
        '--aca-reefs': os.path.join(inputs, 'aca'),
        '--aca-benthic': os.path.join(inputs, 'aca-benthic'),
        '--seagrass': os.path.join(inputs, 'seagrass.geojsonseq'),
    }
    args += [item for flag, path in optional.items() if os.path.exists(path) for item in (flag, path)]
    dem = dem_mosaic(inputs, work)
    if dem:
        args += ['--dem', dem]
    charts = os.path.join(inputs, 'chart')
    if chart.chart_files(charts):
        # A model fills only the water the charts leave out.
        return args + ['--chart', charts] + relief_args(inputs)
    deep = sorted(glob.glob(os.path.join(inputs, 'etopo', '*.tif')))
    if deep:
        args += ['--deep-dem', *deep]
    satellite = [
        path
        for source in build_unit.SATELLITE_SOURCES
        for path in sorted(glob.glob(os.path.join(inputs, source, '*.tif')))
    ]
    if satellite:
        args += ['--satellite-depth', *satellite]
    return args + relief_args(inputs)


def relief_args(inputs):
    relief = sorted(glob.glob(os.path.join(inputs, 'relief', '*.tif')))
    return ['--relief-dem', *relief] if relief else []


def run_unit(inputs, surveys_dir, mirror_index, unit_id, version, attribution, out, vertical_datum=None):
    with tempfile.TemporaryDirectory() as tmp:
        work, geojson = os.path.join(tmp, 'work'), os.path.join(tmp, 'geojson')
        args = build_args(inputs, surveys_dir, mirror_index, unit_id, work, geojson)
        if vertical_datum is not None:
            args += ['--s102-dir', os.path.join(out, s102.grids_dir(unit_id, version))]
        subprocess.run(args, check=True)
        mbtiles = os.path.join(out, f'{unit_id}.{version}.mbtiles')
        name = f'Open Data Charts {unit_id} (not for navigation)'
        subprocess.run(
            [sys.executable, '-m', 'odc.tile', geojson, mbtiles, unit_id, name, str(MAX_ZOOM), attribution], check=True
        )
        set_metadata(mbtiles, {'x-odc-version': version})
        subprocess.run(
            [
                sys.executable,
                '-m',
                'odc.s101',
                geojson,
                os.path.join(out, s101.asset_name(unit_id, version)),
                unit_id,
                '-' if vertical_datum is None else str(vertical_datum),
                attribution,
            ],
            check=True,
        )
        # odc.s122 runs only behind its input: it is a builder file of its source alone.
        sites = os.path.join(inputs, 'navigator-sites.geojsonseq')
        if os.path.exists(sites):
            subprocess.run(
                [
                    sys.executable,
                    '-m',
                    'odc.s122',
                    sites,
                    out,
                    unit_id,
                    version,
                    attribution,
                ],
                check=True,
            )
        relief = sorted(glob.glob(os.path.join(inputs, 'relief', '*.tif')))
        shaded = os.path.join(out, hillshade.asset_name(unit_id, version))
        hillshade.write_unit(
            relief,
            os.path.join(inputs, 'land.gpkg'),
            shaded,
            Unit.parse(unit_id),
            version,
            os.path.join(inputs, 'water.geojsonseq'),
        )
        shutil.copy(os.path.join(geojson, 'unit.json'), os.path.join(out, f'{unit_id}.json'))


def main():
    inputs, surveys_dir, mirror_index, plan_path, out, *unit_ids = sys.argv[1:]
    with open(plan_path, encoding='utf-8') as fh:
        plan = json.load(fh)
    os.makedirs(out, exist_ok=True)
    for unit_id in unit_ids:
        print(f'== {unit_id}', flush=True)
        run_unit(
            inputs,
            surveys_dir,
            mirror_index,
            unit_id,
            plan['versions'][unit_id],
            plan['attribution'],
            out,
            plan.get('vertical_datum'),
        )


if __name__ == '__main__':
    main()
