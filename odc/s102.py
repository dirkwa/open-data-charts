"""Each built unit's S-102 bathymetric surfaces, from the depth grids
odc.build_unit wrote for it, in one zip: an overview surface over the unit's
z9 tile and a detail surface per z12 tile where surveys give depths.

Usage: python3 -m odc.s102 <plan.json> <built dir>

Each node carries an uncertainty and each surface a quality coverage, from
where the node's depth comes from (the grid's second band, the least reliable
source under the node): no source of ours states its own, so both are assumed
from the CATZOC that kind of data would have on a chart (SOURCE_QUALITY).

Runs in GDAL's full image: the builder's GDAL has no HDF5, which GDAL's S-102
writer (3.13) needs. Imports nothing but GDAL, numpy and the standard library,
which that image has.
"""

import glob
import json
import os
import shutil
import sys
import tempfile
import zipfile
from datetime import date

import numpy as np
from osgeo import gdal

gdal.UseExceptions()

GRIDS_SUFFIX = '.s102'
ASSET_SUFFIX = '.s102.zip'
# S-102 datasets are named 102, a four-character producer code, then free text.
DATASET_PREFIX = '102ODCXZ'
DATASET_SUFFIX = '.h5'
GRID_SUFFIX = '.tif'
NODATA = -9999.0
UNCERTAINTY_STEP_M = 0.1


class Quality:
    """An assumed CATZOC: vertical uncertainty fixed + share of depth and
    horizontal uncertainty at 95 %, as S-57 states them, and whether the
    depths come from a survey."""

    def __init__(self, fixed_m, share, horizontal_m, surveyed, full_coverage=False):
        self.fixed_m = fixed_m
        self.share = share
        self.horizontal_m = horizontal_m
        self.surveyed = surveyed
        self.full_coverage = full_coverage


A1 = Quality(0.5, 0.01, 5.0, surveyed=True, full_coverage=True)
B = Quality(1.0, 0.02, 50.0, surveyed=True)
C = Quality(2.0, 0.05, 500.0, surveyed=True)
# CATZOC D, worse than C, states no figures: twice C's.
D = Quality(4.0, 0.10, 1000.0, surveyed=False)
# build_unit's QUALITY_ORDER; a category missing here (a later one) is read as D.
SOURCE_QUALITY = {
    'multibeam': A1,
    'survey-recent': B,
    'survey-old': C,
    'chart': C,
    'model': D,
    'satellite': D,
    'model-coarse': D,
    'none': D,
}
ASSESSED = 1
UNASSESSED = 3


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


def uncertainty(depth, quality):
    """A node's vertical uncertainty (m, 95 %), rounded up to UNCERTAINTY_STEP_M."""
    metres = quality.fixed_m + quality.share * np.maximum(depth, 0.0)
    return np.ceil(metres / UNCERTAINTY_STEP_M - 1e-6) * UNCERTAINTY_STEP_M


def surface_layers(grid, tmp):
    """The grid as GDAL's S-102 writer takes it: depth and uncertainty bands,
    and a quality dataset (one id per source under the surface, with its
    raster attribute table), returned as (depths, quality path)."""
    ds = gdal.Open(grid)
    depth = ds.GetRasterBand(1).ReadAsArray()
    source = ds.GetRasterBand(2).ReadAsArray()
    names = ds.GetRasterBand(2).GetMetadataItem('QUALITY_ORDER').split(',')
    water = depth != NODATA
    sigma = np.full(depth.shape, NODATA, dtype=np.float32)
    ids = np.zeros(depth.shape, dtype=np.uint8)
    present = sorted({int(v) for v in np.unique(source[water])})
    for index in present:
        name = names[index] if index < len(names) else 'none'
        cells = water & (source == index)
        sigma[cells] = uncertainty(depth[cells], SOURCE_QUALITY.get(name, D))
        ids[cells] = index + 1
    mem = gdal.GetDriverByName('MEM')
    depths = mem.Create('', ds.RasterXSize, ds.RasterYSize, 2, gdal.GDT_Float32)
    depths.SetGeoTransform(ds.GetGeoTransform())
    depths.SetProjection(ds.GetProjection())
    for index, (values, name) in enumerate(((depth, 'depth'), (sigma, 'uncertainty')), start=1):
        band = depths.GetRasterBand(index)
        band.SetNoDataValue(NODATA)
        band.WriteArray(values)
        band.SetDescription(name)
    quality_path = os.path.join(tmp, os.path.basename(grid)[: -len(GRID_SUFFIX)] + '.quality.tif')
    quality = gdal.GetDriverByName('GTiff').Create(quality_path, ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_UInt32)
    quality.SetGeoTransform(ds.GetGeoTransform())
    quality.SetProjection(ds.GetProjection())
    band = quality.GetRasterBand(1)
    band.SetNoDataValue(0)
    band.WriteArray(ids)
    band.SetDefaultRAT(quality_table(names, present))
    quality = None
    return depths, quality_path


def quality_table(names, present):
    rat = gdal.RasterAttributeTable()
    columns = (
        ('id', gdal.GFT_Integer, gdal.GFU_MinMax),
        ('dataAssessment', gdal.GFT_Integer, gdal.GFU_Generic),
        ('bathyCoverage', gdal.GFT_Boolean, gdal.GFU_Generic),
        ('fullSeafloorCoverageAchieved', gdal.GFT_Boolean, gdal.GFU_Generic),
        ('zoneOfConfidence.horizontalPositionUncertainty.uncertaintyFixed', gdal.GFT_Real, gdal.GFU_Generic),
        ('sourceSurveyID', gdal.GFT_String, gdal.GFU_Generic),
    )
    for name, kind, usage in columns:
        rat.CreateColumn(name, kind, usage)
    rat.SetRowCount(len(present))
    for row, index in enumerate(present):
        name = names[index] if index < len(names) else 'none'
        quality = SOURCE_QUALITY.get(name, D)
        rat.SetValueAsInt(row, 0, index + 1)
        rat.SetValueAsInt(row, 1, ASSESSED if quality.surveyed else UNASSESSED)
        rat.SetValueAsBoolean(row, 2, quality.surveyed)
        rat.SetValueAsBoolean(row, 3, quality.full_coverage)
        rat.SetValueAsDouble(row, 4, quality.horizontal_m)
        rat.SetValueAsString(row, 5, name)
    return rat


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
                    depths, quality = surface_layers(grid, tmp)
                    gdal.Translate(
                        surface,
                        depths,
                        format='S102',
                        creationOptions=[f'VERTICAL_DATUM={vertical_datum}', f'QUALITY_DATASET={quality}'],
                    )
                    depths = None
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
