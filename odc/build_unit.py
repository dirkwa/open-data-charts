#!/usr/bin/env python3
"""Build the S-57-shaped GeoJSON layers of one unit (a z9 Web-Mercator tile).

Runs in the builder image (GDAL Python bindings). Everything is computed on
the unit's build box (the unit plus a margin, on the global grid, see
odc.grid) and written as one GeoJSON FeatureCollection per S-57 object
class, shaped the way signalk-charts-provider-simple's S-57 pipeline shapes
GDAL's S-57 export: upper-case attribute acronyms, enumerated attributes
as numbers, list attributes as comma-separated strings, plus OBJL / RCID / LNAM / PRIM. That is the schema
Freeboard-SK's S-52 renderer reads. odc.tile then cuts the tiles to the
unit's own bounds, so neighbouring units meet without overlap.

Sources (all open):
  - Shom WFS layers named after S-57 classes (Licence Ouverte Etalab 2.0)
  - Shom bathymetric surveys (levés), reduced by odc.reduce_survey
  - a bathymetric DEM of the region (New Caledonia: Shom-IRD, LAT datum)
  - OpenStreetMap coastline, piers, breakwaters, slipways, reefs,
    buildings near the sea, peaks (ODbL)
  - Copernicus DEM GLO-30 for the land contours (free licence, attribution)
  - NOAA NCEI ETOPO 2022 for deep water no other source covers (no use restrictions)
  - Gouvernement de la Nouvelle-Calédonie (Licence Ouverte): reef
    geomorphology (IRD / DINUM) and OBLIC coastal structures 2016 of Nouméa
  - Allen Coral Atlas reef geomorphology (CC BY 4.0)
  - EMODnet Seabed Habitats seagrass cover (CC BY 4.0)
  - Allen Coral Atlas bottom types (CC BY 4.0)
None of it is meant for navigation.
"""

import argparse
import csv
import glob
import json
import math
import os
import time

import numpy as np
from osgeo import gdal, ogr, osr

from odc import (
    chart,
    human_activities,
    ihm_cables,
    ihm_lights,
    navigator,
    osm,
    s102,
    seabed,
    seagrass,
    seamarks,
    vta_his,
)
from odc.grid import GRID_STEP, MAX_ZOOM, UNIT_ZOOM, Unit, cell_x, cell_y, mercator_pixel, tile_lat, tile_lon
from odc.tile import TILES_ONLY

gdal.UseExceptions()
ogr.UseExceptions()

S57_CSV_DIR = '/usr/share/gdal'
# Depth contours / area band edges in metres below chart datum (LAT).
DEPTH_LEVELS = [0, 2, 5, 10, 20, 30, 50, 100, 200, 500, 1000, 2000, 3000, 5000]
DRYING_DRVAL1 = -5.0  # drying areas: DRVAL1 = -(max drying height)
DRYING_TOP_Z = 50.0  # above any drying height in the DEM (max ~5 m)
MIN_UNSARE_DEG2 = 1e-9  # only numerical crumbs; real gaps must not turn into holes
FILL_SEARCH_CELLS = 4  # fill DEM gaps up to 4 cells (~400 m) from data
FILL_MAX_DEPTH = 2.0  # filled near-shore cells are at most 2 m deep
# Marks water a national model leaves out inside its coverage (odc.lat_model):
# depth unknown, neither filled nor a source of fill.
MODEL_HOLE = 9000.0
EMPTY_DEM_STEP = 0.001  # degrees; about the 100 m of the Shom DEMs
SIMPLIFY_DEG = 0.00003  # ~3 m, applied to grid-derived geometry only
MIN_AREA_DEG2 = 1e-8
COAST_EDGE_DEG = 1e-7  # see build_land()  # ~120 m2; drop slivers from land/DEM mismatch
NODATA = -9999.0
# Survey soundings are reduced to the shoalest value per grid cell. Gaps
# between single-beam lines are bridged by interpolation up to this many
# cells (~150 m). Where the 100 m DEM is clearly shallower than such an
# interpolated value (a reef between two lines), the DEM wins.
INTERP_CELLS = 12
# Contours below SMOOTH_BELOW_M are drawn from a grid averaged over
# SMOOTH_CELLS x SMOOTH_CELLS cells (~100 m): over flat multibeam ground the
# raw cells draw hundreds of noise rings around the 20/30 m levels. A cell
# only ever comes out shallower than measured, never above SMOOTH_BELOW_M, so
# a shoal keeps its depth and the contours err towards the shallow side.
SMOOTH_BELOW_M = 10.0
SMOOTH_CELLS = 8
DEM_SHOAL_TOL_M = 1.0
DEM_SHOAL_TOL_REL = 0.15
# SOUNDG thinning: per zoom, each 256 px tile is cut into this many squares
# a side (~43 px each), and each square keeps at most one sounding, the
# shoalest; it stays visible at all higher zooms. Squares nest inside tiles,
# and tiles from z10 on inside units, so a unit thins alone and its
# neighbours agree on its edge.
SOUNDING_SQUARES_PER_TILE = 6
MODEL_INFORM = 'Depth from the bathymetric model, not a surveyed sounding'
# A model's numbers stop thinning out at this zoom (squares of ~230 m at
# 55 degrees, a few pixels of a 50-115 m model): denser ones would only
# repeat its interpolation, and number every pixel of a harbour basin.
MODEL_SOUNDING_MAXZOOM = 14
MODEL_MIN_DEPTH_M = 0.1
# A model square whose shoalest pixel is shallower than this shows no number:
# over flats and near drying edges such numbers are mostly 0 and clutter the
# chart, and the depth areas already tell the same. The shallow pixel still
# claims its square, so no deeper neighbour stands in for it.
MODEL_MIN_NUMBER_M = 0.5
CONTOUR_WINDOW_CELLS = 512  # see grid_tiles()
LAND_PIECES = 16  # see tiled_parts()
# Closed DEPCNT rings shorter than this (degrees of perimeter) are dropped:
# (deepest VALDCO the rule applies to, minimum length).
DEPCNT_MIN_RING = ((10.0, 0.0005), (5000.0, 0.004))  # ~55 m; ~430 m (~140 m across)
# Depth area edges along the coast are found within this of the water's edge, a
# little more than the simplification moves either; shorter pieces are where an
# edge between two bands only crosses the coast.
EDGE_NEAR_COAST_DEG = 2 * SIMPLIFY_DEG
COAST_EDGE_MIN_DEG = 4 * EDGE_NEAR_COAST_DEG
# Geometry clipped to a window lies on its edge to rounding.
SEAM_DEG = 1e-9
SOUNDING_MINZOOM = 10
QUALITY_ORDER = ('multibeam', 'survey-recent', 'survey-old', 'chart', 'model', 'satellite', 'model-coarse', 'none')
# ETOPO 2022 (15 arc-seconds, ~460 m) fills only deep water nothing finer
# covers: pixels at least ETOPO_MIN_DEPTH_M deep whose neighbours within
# ETOPO_CLEAR_PIXELS are too, so a pixel mixing reef or shore with the
# slope below it never charts as deep water near a hazard.
ETOPO_PIXEL_DEG = 1 / 240
ETOPO_MIN_DEPTH_M = 200.0
# ~55 m: the unit's S-102 overview grid, which a plotter reads whole (1406 x ~900 nodes).
S102_STEP = 0.0005
S102_DEPTH_STEP_M = 0.1
# The S-102 detail surfaces' tiles, each on the chart grid (~14 m), as S-101's detail cells.
S102_DETAIL_ZOOM = 12
ETOPO_CLEAR_PIXELS = 2
ETOPO_MARGIN_DEG = (ETOPO_CLEAR_PIXELS + 2) * ETOPO_PIXEL_DEG
SURVEY_CATEGORIES = QUALITY_ORDER[:4]
WATER_SOURCE_NONE = QUALITY_ORDER.index('none')
LAND_SOURCE = len(QUALITY_ORDER)
TECSOU = (('multi-beam', '3'), ('single-beam', '1'), ('sidescan', '2'), ('plummet', '5'), ('lidar', '7'))

# Harbour structures. OSM man_made -> S-57 CATSLC (shoreline construction).
OSM_CATSLC = {'breakwater': '1', 'groyne': '2', 'pier': '4', 'quay': '6'}
CATSLC_SLIPWAY = '13'
# OBLIC 2016 coastal structures (Nouméa) -> CATSLC. Bridges and pipes are
# left out (OSM has the bridges; S-52 has no symbol for a pipe outline).
OBLIC_CATSLC = {'Wharf': '6', 'Enrochement': '8', "Cale de mise à l'eau": '13', 'Muret': '10'}
# Reef map classes drawn as reef: WATLEV 4 = covers and uncovers (Freeboard
# fills it like a drying area, dashed outline), 3 = always under water
# (danger area of unknown depth, dotted outline). NATSUR 14 = coral.
REEF_WATLEV = {'reef flat': '4', 'pass reef flat': '4', 'subtidal reef flat': '3'}
NATSUR_CORAL = '14'
REEF_SIMPLIFY_DEG = 0.00004  # ~4 m; the reef map's edges are raster steps
# Allen Coral Atlas classes charted as reef, mapped from satellite imagery
# down to about 10-15 m. Flats and crests dry or nearly so; patch reefs,
# back-reef slopes and shallow lagoons (under about 5 m) are a danger of
# unknown depth. Deep lagoon and fore-reef slopes are left to the depths.
ACA_WATLEV = {
    'Reef Crest': '4',
    'Outer Reef Flat': '4',
    'Inner Reef Flat': '4',
    'Terrestrial Reef Flat': '4',
    'Microatoll': '4',
    'Patch Reefs': '3',
    'Small Reef': '3',
    'Back Reef Slope': '3',
    'Shallow Lagoon': '3',
}
# The zones of one reef, which lie against each other; patch reefs, small reefs
# and microatolls stand on their own.
ACA_REEF_ZONES = (
    'Reef Crest',
    'Outer Reef Flat',
    'Inner Reef Flat',
    'Terrestrial Reef Flat',
    'Back Reef Slope',
    'Shallow Lagoon',
)
PIER_MINZOOM = 14  # pontoon/jetty lines would be a smudge below that
STRUCTURE_MINZOOM = 13
# A bridge outline is charted where at least this much of it (a few m2)
# lies over water: one that only touches the shore crosses none.
MIN_BRIDGE_WATER_DEG2 = 1e-9
POWER_CABLE = 1
# OSM waterway -> (class, category attribute, value): a lock gate (CATGAT 4),
# a weir (CATDAM 1) and a dam (CATDAM 2).
WATER_STRUCTURES = {
    'lock_gate': ('GATCON', 'CATGAT', '4'),
    'weir': ('DAMCON', 'CATDAM', '1'),
    'dam': ('DAMCON', 'CATDAM', '2'),
}
# A structure this close to another source's is that one.
SAME_STRUCTURE_DEG = 0.0002
# A line or outline whose envelope is no wider or taller than this is short
# enough for a point to stand for it: every part of it lies well within the
# units' build margin of any point on it.
SHORT_STRUCTURE_DEG = 0.002
# Buildings (BUISGL) and land relief (LNDELV) are S-52 display category
# "Other": Freeboard-SK 3.5 does not draw them yet; they are in the chart
# for when it does (and for other viewers).
BUILDING_MINZOOM = 15
BUILDING_NEAR_WATER_CELLS = 12  # keep buildings within ~150 m of the sea
RELIEF_INTERVAL_M = 100
RELIEF_CELL_DEG = 1 / 1800  # contour the 30 m DEM averaged to ~60 m: DSM noise
RELIEF_SIMPLIFY_DEG = 0.0001  # ~10 m
RELIEF_MINZOOM = 10
COP30_SRC = (
    'Copernicus DEM GLO-30, (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH '
    '2014-2018 provided under COPERNICUS by the European Union and ESA'
)
OSM_SRC = 'OpenStreetMap contributors (ODbL)'
OBLIC_SRC = 'OBLIC coastal structures 2016 (Gouvernement NC / DIMENC, Licence Ouverte)'
REEF_SRC = (
    'Geomorphologie des recifs (IRD / Gouvernement NC, Licence Ouverte), '
    'mapped from satellite imagery, position approximate'
)
ACA_SRC = 'Allen Coral Atlas (CC BY 4.0), mapped from satellite imagery, position approximate'
SDB_SRC = 'Allen Coral Atlas satellite-derived bathymetry (CC BY 4.0), unsurveyed, depth band approximate'
DEP_SDB_SRC = (
    'Digital Earth Pacific satellite-derived bathymetry (Pacific Community, CC BY 4.0), '
    'unsurveyed, depth band approximate'
)

WRECK_QUASOU = {
    'brassiage minimal connu': '6',  # least depth known
    'brassiage inconnu': '2',  # depth unknown
    'brassiage inconnu mais estimé supérieur au brassiage indiqué': '7',
    'valeur signalée n’ayant pas fait l’objet d’un levé': '8',  # reported, not surveyed
}


T0 = time.monotonic()


def step(msg):
    print(f'[{time.monotonic() - T0:6.0f}s] {msg}', flush=True)


def load_s57_tables():
    """Object class codes, and each attribute's S-57 type (E enumerated, L list, F float, ...)."""
    classes, attributes = {}, {}
    with open(os.path.join(S57_CSV_DIR, 's57objectclasses.csv'), newline='') as fh:
        for row in csv.DictReader(fh):
            classes[row['Acronym']] = int(row['Code'])
    with open(os.path.join(S57_CSV_DIR, 's57attributes.csv'), newline='') as fh:
        for row in csv.DictReader(fh):
            attributes[row['Acronym']] = row['Attributetype']
    return classes, attributes


def s57_value(kind, value):
    """One encoding per attribute type whatever the source gave, the one GDAL's
    S-57 export gives an ENC: enumerated values as numbers, lists as
    comma-separated strings (Freeboard-SK splits them on commas)."""
    if kind == 'E':
        try:
            number = float(value)
        except (TypeError, ValueError):
            return value
        return int(number) if number.is_integer() else value
    if kind == 'L':
        if isinstance(value, (list, tuple)):
            return ','.join(str(v) for v in value)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(int(value)) if float(value).is_integer() else str(value)
    return value


def bbox_polygon(minx, miny, maxx, maxy):
    ring = ogr.Geometry(ogr.wkbLinearRing)
    for x, y in ((minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy), (minx, miny)):
        ring.AddPoint_2D(x, y)
    poly = ogr.Geometry(ogr.wkbPolygon)
    poly.AddGeometry(ring)
    return poly


def polygon_parts(geom):
    """Yield the non-empty polygons inside any geometry."""
    if geom is None or geom.IsEmpty():
        return
    gtype = ogr.GT_Flatten(geom.GetGeometryType())
    if gtype == ogr.wkbPolygon:
        yield geom.Clone()
    elif gtype in (ogr.wkbMultiPolygon, ogr.wkbGeometryCollection):
        for i in range(geom.GetGeometryCount()):
            yield from polygon_parts(geom.GetGeometryRef(i))


def line_parts(geom):
    if geom is None or geom.IsEmpty():
        return
    gtype = ogr.GT_Flatten(geom.GetGeometryType())
    if gtype == ogr.wkbLineString:
        yield geom.Clone()
    elif gtype in (ogr.wkbMultiLineString, ogr.wkbGeometryCollection):
        for i in range(geom.GetGeometryCount()):
            yield from line_parts(geom.GetGeometryRef(i))


def linestring(coords):
    line = ogr.Geometry(ogr.wkbLineString)
    for x, y in coords:
        line.AddPoint_2D(x, y)
    return line


# --------------------------------------------------------------- coastline


def build_land(land_path, bbox_geom, water=None):
    """Land and coastline from OpenStreetMap's land polygons (osmdata.openstreetmap.de),
    which are assembled from the coastline and validated every day, less the
    water areas behind the coastline. Returns those too, as the inland water."""
    ds = ogr.Open(land_path)
    layer = ds.GetLayer(0)
    layer.SetSpatialFilter(bbox_geom)
    pieces = ogr.Geometry(ogr.wkbMultiPolygon)
    for feat in layer:
        for part in polygon_parts(feat.GetGeometryRef().Intersection(bbox_geom)):
            pieces.AddGeometry(part)
    land = pieces.UnaryUnion() if pieces.GetGeometryCount() else ogr.Geometry(ogr.wkbMultiPolygon)
    inland = ogr.Geometry(ogr.wkbMultiPolygon)
    if water is not None and not water.IsEmpty() and not land.IsEmpty():
        inland = water.Intersection(land)
        land = land.Difference(water).MakeValid()
    # The box's own edges are not coastline.
    inside = bbox_polygon(*shrunk(bbox_geom.GetEnvelope(), COAST_EDGE_DEG))
    coast = list(line_parts(land.GetBoundary().Intersection(inside))) if not land.IsEmpty() else []
    return land, coast, inland


def shrunk(envelope, d):
    minx, maxx, miny, maxy = envelope
    return minx + d, miny + d, maxx - d, maxy - d


# --------------------------------------------------------------------- DEM


def empty_dem(path, window):
    minx, maxy, maxx, miny = window
    ncols, nrows = (round((maxx - minx) / EMPTY_DEM_STEP), round((maxy - miny) / EMPTY_DEM_STEP))
    ds = gdal.GetDriverByName('GTiff').Create(path, ncols, nrows, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((minx, EMPTY_DEM_STEP, 0.0, maxy, 0.0, -EMPTY_DEM_STEP))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    ds.SetProjection(srs.ExportToWkt())
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(NODATA)
    band.Fill(NODATA)
    ds = None


def dem_meets(dem_path, window):
    minx, maxy, maxx, miny = window
    ds = gdal.Open(dem_path)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    x1, y1 = x0 + dx * ds.RasterXSize, y0 + dy * ds.RasterYSize
    return x0 < maxx and minx < x1 and y1 < maxy and miny < y0


# The DEM is read this far beyond the build box, so the gap fill sees past its edge.
DEM_MARGIN_DEG = 0.01


def prepare_dem(dem_path, bbox, work):
    minx, miny, maxx, maxy = bbox
    margin = DEM_MARGIN_DEG
    clipped = os.path.join(work, 'dem_clip.tif')
    window = [minx - margin, maxy + margin, maxx + margin, miny - margin]
    if dem_path and dem_meets(dem_path, window):
        # The .asc grid carries no CRS; it is WGS84 geographic per the metadata.
        gdal.Translate(clipped, dem_path, outputSRS='EPSG:4326', projWin=window)
    else:
        empty_dem(clipped, window)
    # The DEM's land mask is 100 m blocks, so between its last water cell
    # and the OSM coastline there is a stair-stepped strip without depth.
    # Fill it from the neighbouring cells, but never deeper than
    # FILL_MAX_DEPTH: an unknown near-shore strip reads as shallow, not deep.
    filled = os.path.join(work, 'dem_filled.tif')
    gdal.Translate(filled, clipped)
    ds = gdal.Open(filled, gdal.GA_Update)
    band = ds.GetRasterBand(1)
    nodata = band.GetNoDataValue()
    before = band.ReadAsArray()
    hole = before == MODEL_HOLE
    if hole.any():
        before[hole] = nodata
        band.WriteArray(before)
    gdal.FillNodata(
        targetBand=band,
        maskBand=None,
        maxSearchDist=FILL_SEARCH_CELLS,
        smoothingIterations=0,
        options=['TEMP_FILE_DRIVER=MEM'],
    )
    after = band.ReadAsArray()
    new = (before == nodata) & (after != nodata)
    after[new] = after[new].clip(min=-FILL_MAX_DEPTH)
    after[hole] = nodata
    band.WriteArray(after)
    ds.FlushCache()
    ds = None
    return clipped, filled


def on_chart_grid(path):
    x0, xstep, _, y0, _, ystep = gdal.Open(path).GetGeoTransform()
    tolerance = GRID_STEP * 1e-6
    return (
        abs(xstep - GRID_STEP) < tolerance
        and abs(-ystep - GRID_STEP) < tolerance
        and all(abs(v / GRID_STEP - round(v / GRID_STEP)) < 1e-6 for v in (x0, y0))
    )


def dem_resampling(path):
    # cubicspline approximates rather than interpolates: on a DEM already on
    # the chart grid (a fine model's own cells) it would pull a one-cell shoal
    # towards its deeper neighbours, so such a DEM is taken cell for cell.
    return 'nearest' if on_chart_grid(path) else 'cubicspline'


def chart_grid(bbox):
    minx, miny, maxx, maxy = bbox
    ncols = int(round((maxx - minx) / GRID_STEP))
    nrows = int(round((maxy - miny) / GRID_STEP))
    return ncols, nrows, (minx, GRID_STEP, 0.0, maxy, 0.0, -GRID_STEP)


def mem_raster(arr, gt, dtype=gdal.GDT_Float32, nodata=NODATA):
    ds = gdal.GetDriverByName('MEM').Create('', arr.shape[1], arr.shape[0], 1, dtype)
    ds.SetGeoTransform(gt)
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    ds.SetProjection(srs.ExportToWkt())
    band = ds.GetRasterBand(1)
    if nodata is not None:
        band.SetNoDataValue(nodata)
    band.WriteArray(arr)
    return ds


# ----------------------------------------------------------------- surveys


def load_surveys(surveys, box):
    """Composite the reduced surveys onto the box's grid, newest on top.

    surveys: [(meta, npz path)] with meta holding name, start, end, tecsou.
    Returns (entries, depth, rank): entries sorted oldest first as
    (end, start, name, path, meta), depth in m (down positive, NaN where no
    survey), rank = index into entries of the survey that supplied each cell
    (-1 for none).
    """
    entries = sorted((str(m['end']), str(m['start']), m['name'], path, m) for m, path in surveys)
    depth = np.full(box.nrows * box.ncols, np.nan, np.float32)
    rank = np.full(box.nrows * box.ncols, -1, np.int16)
    for r, (_, _, _, path, _) in enumerate(entries):
        with np.load(path) as d:
            ix, iy = d['ix'], d['iy']
            inside = box.contains(ix, iy)
            cell = box.flat_index(ix[inside], iy[inside])
            depth[cell] = d['z'][inside]
            rank[cell] = r
    print(f'  {len(entries)} surveys, {int((rank >= 0).sum())} grid cells with soundings')
    return entries, depth.reshape(box.nrows, box.ncols), rank.reshape(box.nrows, box.ncols)


def deep_water(etopo_paths, bbox):
    """ETOPO depths (down positive) on the chart grid where ETOPO_MIN_DEPTH_M
    and the clearance hold, NaN elsewhere. Worked on ETOPO's own global
    pixels, so two units agree on every cell they share."""
    ncols, nrows, _ = chart_grid(bbox)
    minx, miny, maxx, maxy = bbox
    m = ETOPO_MARGIN_DEG
    mosaic = gdal.BuildVRT('/vsimem/etopo.vrt', etopo_paths)
    window = gdal.Translate('', mosaic, format='MEM', projWin=[minx - m, maxy + m, maxx + m, miny - m])
    z = window.GetRasterBand(1).ReadAsArray()
    deep = z <= -ETOPO_MIN_DEPTH_M
    clear = deep.copy()
    c = ETOPO_CLEAR_PIXELS
    padded = np.pad(deep, c, constant_values=False)
    for dy in range(2 * c + 1):
        for dx in range(2 * c + 1):
            clear &= padded[dy : dy + deep.shape[0], dx : dx + deep.shape[1]]
    kept = mem_raster(np.where(clear, z, NODATA).astype(np.float32), window.GetGeoTransform())
    grid = gdal.Warp(
        '',
        kept,
        format='MEM',
        outputBounds=list(bbox),
        width=ncols,
        height=nrows,
        resampleAlg='bilinear',
        srcNodata=NODATA,
        dstNodata=NODATA,
    ).ReadAsArray()
    mosaic = window = kept = None
    gdal.Unlink('/vsimem/etopo.vrt')
    return np.where(grid == NODATA, np.nan, -grid).astype(np.float32)


def build_depth_grid(dem_filled, bbox, work, survey_depth, deep=None, inland=None):
    """Merge surveys, DEM and deep water into one z-negative grid for contouring.

    Returns the grid's path, the cells whose depth came from a survey,
    measured or interpolated (None without surveys), and the cells whose
    depth came from deep water alone (None without it). In inland water
    (cells of the inland mask) the model is kept only below chart datum: its
    heights there are the land it sees around a narrow canal or basin."""
    ncols, nrows, gt = chart_grid(bbox)
    dem_path = os.path.join(work, 'dem_grid.tif')
    gdal.Warp(
        dem_path,
        dem_filled,
        outputBounds=list(bbox),
        width=ncols,
        height=nrows,
        resampleAlg=dem_resampling(dem_filled),
        dstNodata=NODATA,
        outputType=gdal.GDT_Float32,
    )
    dem = gdal.Open(dem_path).ReadAsArray()
    if inland is not None:
        dry = inland & (dem != NODATA) & (dem >= 0)
        if dry.any():
            dem[dry] = NODATA
            ds = gdal.Open(dem_path, gdal.GA_Update)
            ds.GetRasterBand(1).WriteArray(dem)
            ds = None
    final = np.where(dem == NODATA, np.nan, -dem).astype(np.float32)  # depth, down positive
    del dem
    from_deep = None
    if deep is not None:
        from_deep = np.isnan(final) & np.isfinite(deep)
        final[from_deep] = deep[from_deep]
    from_survey = None
    if survey_depth is not None:
        measured = np.isfinite(survey_depth)
        ds = mem_raster(np.where(measured, survey_depth, NODATA).astype(np.float32), gt)
        band = ds.GetRasterBand(1)
        gdal.FillNodata(
            targetBand=band,
            maskBand=None,
            maxSearchDist=INTERP_CELLS,
            smoothingIterations=0,
            options=['TEMP_FILE_DRIVER=MEM'],
        )
        interp = band.ReadAsArray()
        ds = None
        gap = ~measured & (interp != NODATA)
        tol = np.maximum(DEM_SHOAL_TOL_M, DEM_SHOAL_TOL_REL * np.abs(interp))
        dem_shoaler = np.isfinite(final) & (final < interp - tol)
        use = gap & ~dem_shoaler
        final[use] = interp[use]
        final[measured] = survey_depth[measured]
        from_survey = measured | use
        if from_deep is not None:
            from_deep &= ~from_survey
        print(
            f'  cells: {int(measured.sum())} measured, {int(use.sum())} interpolated, '
            f'{int((gap & dem_shoaler).sum())} DEM shoaler than interpolation'
        )
        del interp, gap, tol, dem_shoaler, use
    if SMOOTH_CELLS > 1:
        src = mem_raster(np.where(np.isfinite(final), final, NODATA).astype(np.float32), gt)
        coarse = gdal.Warp(
            '',
            src,
            format='MEM',
            width=ncols // SMOOTH_CELLS,
            height=nrows // SMOOTH_CELLS,
            resampleAlg='average',
            srcNodata=NODATA,
            dstNodata=NODATA,
        )
        fine = gdal.Warp(
            '',
            coarse,
            format='MEM',
            width=ncols,
            height=nrows,
            outputBounds=list(bbox),
            resampleAlg='bilinear',
            srcNodata=NODATA,
            dstNodata=NODATA,
        )
        smooth = fine.ReadAsArray()
        src = coarse = fine = None
        deep = np.isfinite(final) & (final > SMOOTH_BELOW_M) & (smooth != NODATA)
        final[deep] = np.clip(smooth[deep], SMOOTH_BELOW_M + 0.01, final[deep])
        del smooth, deep
    out = os.path.join(work, 'depth_grid.tif')
    z = np.where(np.isfinite(final), -final, NODATA).astype(np.float32)
    gdal.Translate(out, mem_raster(z, gt), creationOptions=['COMPRESS=DEFLATE', 'PREDICTOR=3', 'TILED=YES'])
    return out, from_survey, from_deep


def write_s102_grids(depth_grid, land_cells, from_survey, sources, unit, out_dir, caps=None):
    """The unit's depths (metres, down positive, in whole decimetres) for its
    S-102 surfaces, land left out, no deeper than `caps` (reef_depth_caps, or
    None), each with where its depth comes from
    (depth_sources): one grid over the unit on S102_STEP nodes and, on the
    chart grid itself, one per z12 tile where surveys give depths. odc.s102
    turns each into a surface."""
    os.makedirs(out_dir, exist_ok=True)
    ds = gdal.Open(depth_grid)
    z = ds.ReadAsArray()
    gt = ds.GetGeoTransform()
    water = (z != NODATA) & ~land_cells
    # Rounded down to the decimetre, never deeper: noise below it would make the surfaces five times larger.
    decimetres = np.floor(-z.astype(np.float64) / S102_DEPTH_STEP_M + 1e-6)  # 2.5 stays 2.5
    depth = decimetres * S102_DEPTH_STEP_M
    del decimetres
    if caps is not None:
        depth = np.fmin(depth, caps)
    depth = np.where(water, depth, NODATA).astype(np.float32)
    del z
    src = mem_raster(depth, gt)
    source = mem_raster(np.where(water, sources, NODATA).astype(np.float32), gt)
    write_s102_grid(
        src, source, unit.bounds, S102_STEP, os.path.join(out_dir, s102.grid_file(UNIT_ZOOM, unit.x, unit.y))
    )
    if from_survey is None:
        return
    surveyed = from_survey & (depth != NODATA)
    for x, y in s102_detail_tiles(unit):
        bounds = (
            tile_lon(x, S102_DETAIL_ZOOM),
            tile_lat(y + 1, S102_DETAIL_ZOOM),
            tile_lon(x + 1, S102_DETAIL_ZOOM),
            tile_lat(y, S102_DETAIL_ZOOM),
        )
        if window(surveyed, gt, bounds).any():
            path = os.path.join(out_dir, s102.grid_file(S102_DETAIL_ZOOM, x, y))
            write_s102_grid(src, source, bounds, GRID_STEP, path)


def s102_detail_tiles(unit):
    shift = S102_DETAIL_ZOOM - UNIT_ZOOM
    return [((unit.x << shift) + dx, (unit.y << shift) + dy) for dy in range(1 << shift) for dx in range(1 << shift)]


def window(arr, gt, bounds):
    """The cells of `arr` (on the geotransform `gt`) that the bounds reach into."""
    minx, miny, maxx, maxy = bounds
    snap = 1e-9
    col0 = max(0, math.floor((minx - gt[0]) / gt[1] + snap))
    col1 = math.ceil((maxx - gt[0]) / gt[1] - snap)
    row0 = max(0, math.floor((gt[3] - maxy) / -gt[5] + snap))
    row1 = math.ceil((gt[3] - miny) / -gt[5] - snap)
    return arr[row0:row1, col0:col1]


def write_s102_grid(src, source, bounds, step_deg, path):
    """The depths of `src` over the bounds on the global grid of `step_deg`,
    each node the shoalest water under it, reaching one node past the bounds:
    neighbours then hold common nodes with the same depths, also where the
    bounds fall on the grid. A second band holds the least reliable source
    under each node (`source`: QUALITY_ORDER indices), named in the band's
    metadata, for the node's uncertainty and quality."""
    minx, miny, maxx, maxy = bounds
    snap = 1e-9
    west = (math.floor(minx / step_deg + snap) - 1) * step_deg
    south = (math.floor(miny / step_deg + snap) - 1) * step_deg
    east = (math.ceil(maxx / step_deg - snap) + 1) * step_deg
    north = (math.ceil(maxy / step_deg - snap) + 1) * step_deg

    def warp(raster, resampling):
        return gdal.Warp(
            '',
            raster,
            format='MEM',
            outputBounds=[west, south, east, north],
            xRes=step_deg,
            yRes=step_deg,
            resampleAlg=resampling,
            srcNodata=NODATA,
            dstNodata=NODATA,
        )

    depth = warp(src, 'min')
    worst = warp(source, 'max')
    out = gdal.GetDriverByName('GTiff').Create(
        path,
        depth.RasterXSize,
        depth.RasterYSize,
        2,
        gdal.GDT_Float32,
        options=['COMPRESS=DEFLATE', 'PREDICTOR=3'],
    )
    out.SetGeoTransform(depth.GetGeoTransform())
    out.SetProjection(depth.GetProjection())
    for index, (raster, name) in enumerate(((depth, 'depth'), (worst, 'source')), start=1):
        band = out.GetRasterBand(index)
        band.SetNoDataValue(NODATA)
        band.WriteArray(raster.GetRasterBand(1).ReadAsArray())
        band.SetDescription(name)
    out.GetRasterBand(2).SetMetadataItem('QUALITY_ORDER', ','.join(QUALITY_ORDER))
    out = None


def land_mask(land, bbox, all_touched=False):
    ncols, nrows, gt = chart_grid(bbox)
    ds = mem_raster(np.zeros((nrows, ncols), np.uint8), gt, gdal.GDT_Byte, None)
    if land is not None and not land.IsEmpty():
        mem = ogr.GetDriverByName('MEM').CreateDataSource('land')
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4326)
        srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        layer = mem.CreateLayer('land', srs, ogr.wkbMultiPolygon)
        feat = ogr.Feature(layer.GetLayerDefn())
        feat.SetGeometry(land)
        layer.CreateFeature(feat)
        gdal.RasterizeLayer(ds, [1], layer, burn_values=[1], options=['ALL_TOUCHED=TRUE'] if all_touched else [])
    return ds.ReadAsArray().astype(bool)


def inland_mask(land, inland, bbox):
    """The cells inland water reaches, a canal narrower than a cell included,
    but no cell whose centre is in the sea: the sea keeps its drying banks."""
    if inland.IsEmpty():
        return None
    behind_coast = land_mask(land, bbox) | land_mask(inland, bbox)
    return land_mask(inland, bbox, all_touched=True) & behind_coast


def tecsou(text):
    codes = [code for key, code in TECSOU if key in (text or '').lower()]
    return ','.join(dict.fromkeys(codes))


def sounding_squares(lon, lat, zoom):
    px, py = mercator_pixel(lon, lat, zoom)
    n = 2**zoom * SOUNDING_SQUARES_PER_TILE
    row = (py * SOUNDING_SQUARES_PER_TILE / 256).astype(np.int64)
    return row * n + (px * SOUNDING_SQUARES_PER_TILE / 256).astype(np.int64)


def shoalest(key, *cols):
    """One entry per key, the shoalest; cols[2] is the depth."""
    order = np.lexsort((cols[2], key))
    key = key[order]
    first = np.ones(len(key), bool)
    first[1:] = key[1:] != key[:-1]
    return [c[order][first] for c in cols]


def thin_soundings(lon, lat, z, maxzoom, model=None, minzoom_from=SOUNDING_MINZOOM):
    """minzoom per sounding, -1 for the ones no zoom shows. Model soundings
    take a square only where no survey sounding is left for it."""
    minzoom = np.full(len(z), -1, np.int8)
    model = np.zeros(len(z), bool) if model is None else model
    order = np.lexsort((z, model))  # surveys first, each shoalest first
    for zoom in range(minzoom_from, maxzoom + 1):
        k = sounding_squares(lon, lat, zoom)
        taken = np.unique(k[minzoom >= 0])
        cand = order[minzoom[order] < 0]
        if zoom > MODEL_SOUNDING_MAXZOOM:
            cand = cand[~model[cand]]
        cand = cand[~np.isin(k[cand], taken)]
        _, first = np.unique(k[cand], return_index=True)
        minzoom[cand[first]] = zoom
    return minzoom


def point_items(path, bbox, objl):
    """(point, attrs, id) of the GeoJSONSeq points of class objl in bbox."""
    items = []
    for found, lon, lat, attrs, ident in vta_his.read(path, bbox):
        if found != objl:
            continue
        point = ogr.Geometry(ogr.wkbPoint)
        point.AddPoint_2D(lon, lat)
        items.append((point, attrs, ident))
    return items


def his_layers(path, bbox, maxzoom):
    """HIS objects per class; rocks lie by the thousand along surveyed
    shores, so like soundings each zoom shows the shoalest rock per square,
    from the unit's own zoom on: a rock is a danger, and the overview chart
    is made from that zoom."""
    layers, rocks = {}, []
    for objl, lon, lat, attrs, ident in vta_his.read(path, bbox):
        point = ogr.Geometry(ogr.wkbPoint)
        point.AddPoint_2D(lon, lat)
        item = (point, attrs, ident)
        if objl == 'UWTROC':
            rocks.append(item)
        else:
            layers.setdefault(objl, []).append(item)
    if rocks:
        lon = np.array([g.GetX() for g, _, _ in rocks])
        lat = np.array([g.GetY() for g, _, _ in rocks])
        # A rock of unknown depth may be awash, so it wins its square like the shoalest.
        z = np.array([a.get('VALSOU', 0.0) for _, a, _ in rocks], np.float32)
        minzoom = thin_soundings(lon, lat, z, maxzoom, minzoom_from=UNIT_ZOOM)
        layers['UWTROC'] = []
        for i in np.flatnonzero(minzoom >= 0):
            geom, attrs, ident = rocks[i]
            layers['UWTROC'].append((geom, {**attrs, '_minzoom': int(minzoom[i])}, ident))
    return layers


ANCHORING_RESTRICTIONS = {1, 2}


def anchoring_areas_giving_way(osm_areas, areas):
    """osm_areas with those restricting anchoring alone cut to the water no
    area among areas closes to as much: an OSM area that closes more, entry
    or fishing, stands as mapped beside it, and so does one forbidding
    anchoring where an area only restricts it. An area drawn only from a
    zoom of its own covers nothing, or the OSM area would vanish below it."""
    closing = [
        (geom, attrs, navigator.closes(restrn_codes(attrs))) for geom, attrs, _ in areas if '_minzoom' not in attrs
    ]
    covers = {}
    kept = []
    for geom, attrs, ident in osm_areas:
        restrictions = frozenset(restrn_codes(attrs))
        if restrictions and restrictions <= ANCHORING_RESTRICTIONS:
            if restrictions not in covers:
                covers[restrictions] = seamarks.outlined_in(
                    {'RESARE': [(other, a, None) for other, a, closed in closing if closed >= restrictions]}
                )
            geom = seamarks.parts_of_dimension(geom.MakeValid(), 2)
            if geom is None:
                continue
            geom = covers[restrictions]('RESARE', geom)
            if geom is None:
                continue
        kept.append((geom, attrs, ident))
    return kept


def restrn_codes(attrs):
    return {int(c) for c in str(attrs.get('RESTRN') or '').split(',') if c.strip().isdigit()}


def navigator_areas_standing(areas, charted, land_index):
    """Navigator's areas cut to the water and to where no area among the
    charted layers closes the water to as much: an office's or authority's
    own area stands over Navigator's copy of it. The zones drawn round
    platforms are this build's own guess and stand over nothing."""
    closing = []
    for layers in charted:
        for items in human_activities.without_safety_zones(layers).values():
            for geom, attrs, _ in items:
                codes = restrn_codes(attrs)
                if codes and geom.GetDimension() == 2:
                    closing.append((geom, attrs, navigator.closes(codes)))
    covers = {}
    kept = []
    for geom, attrs, ident in areas:
        codes = frozenset(restrn_codes(attrs))
        if codes not in covers:
            covers[codes] = seamarks.outlined_in(
                {'RESARE': [(other, a, None) for other, a, closed in closing if closed >= codes]}
            )
        geom = seamarks.parts_of_dimension(geom.MakeValid(), 2)
        if geom is not None:
            geom = covers[codes]('RESARE', geom)
        if geom is not None:
            geom = minus(geom, land_index)
        if geom is not None:
            geom = seamarks.parts_of_dimension(geom, 2)
        if geom is not None:
            kept.append((geom, attrs, ident))
    return kept


def fis_layers(path, bbox_geom):
    """The objects of a GeoJSONSeq with an OBJL property (FIS, aquaculture
    sites, heritage wrecks) per class, cut to bbox_geom."""
    layers = {}
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            feature = json.loads(line)
            geom = ogr.CreateGeometryFromJson(json.dumps(feature['geometry']))
            if geom is None or not geom.Intersects(bbox_geom):
                continue
            geom = seamarks.clip(geom, bbox_geom)
            if geom is None:
                continue
            attrs = dict(feature['properties'])
            layers.setdefault(attrs.pop('OBJL'), []).append((geom, attrs, feature['id']))
    return layers


def thin_chart_soundings(items, maxzoom):
    """A chart's soundings, those marked _thin given the zoom from which
    thinning shows them (and dropped where no zoom does)."""
    kept, thin = [], []
    for geom, attrs, lnam in items:
        if attrs.pop('_thin', False) and 'DEPTH' in attrs:
            thin.extend((part, attrs, lnam) for part in point_parts(geom))
        else:
            kept.append((geom, attrs, lnam))
    if not thin:
        return kept
    lon = np.array([g.GetX() for g, _, _ in thin])
    lat = np.array([g.GetY() for g, _, _ in thin])
    z = np.array([a['DEPTH'] for _, a, _ in thin], np.float32)
    minzoom = thin_soundings(lon, lat, z, maxzoom)
    for i in np.flatnonzero(minzoom >= 0):
        geom, attrs, lnam = thin[i]
        kept.append((geom, {**attrs, '_minzoom': int(minzoom[i])}, lnam))
    return kept


def point_parts(geom):
    if ogr.GT_Flatten(geom.GetGeometryType()) == ogr.wkbPoint:
        return [geom]
    return [geom.GetGeometryRef(i).Clone() for i in range(geom.GetGeometryCount())]


def model_soundings(dem_path, depth_grid, surveyed, land_cells, inland_cells, box, unit, maxzoom, charted=None):
    """Candidate soundings from the bathymetric model's own pixels (never
    the near-shore fill or the chart-grid resampling): water depths of at
    least a decimetre at pixel centres inside the unit, off land, inland
    water, surveyed and charted cells, where the depth areas chart water too (not a
    drying bank the grid's smoothing or fill drew there); the shoalest per
    square of the finest zoom model numbers thin to, where it is at least
    MODEL_MIN_NUMBER_M deep."""
    ds = gdal.Open(dem_path)
    band = ds.GetRasterBand(1)
    values = band.ReadAsArray()
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    rows, cols = np.nonzero((values != band.GetNoDataValue()) & (values <= -MODEL_MIN_DEPTH_M))
    ds = None
    lon = x0 + (cols + 0.5) * dx
    lat = y0 + (rows + 0.5) * dy
    z = -values[rows, cols].astype(np.float32)
    del values
    px, py = mercator_pixel(lon, lat, UNIT_ZOOM)
    mine = ((px // 256).astype(np.int64) == unit.x) & ((py // 256).astype(np.int64) == unit.y)
    lon, lat, z = lon[mine], lat[mine], z[mine]
    ix, iy = cell_x(lon), cell_y(lat)
    inside = box.contains(ix, iy)
    lon, lat, z, ix, iy = lon[inside], lat[inside], z[inside], ix[inside], iy[inside]
    blocked = land_cells
    for mask in (inland_cells, surveyed, charted):
        if mask is not None:
            blocked = blocked | mask
    cell = box.flat_index(ix, iy)
    keep = ~blocked.ravel()[cell] & charted_water(depth_grid).ravel()[cell]
    lon, lat, z = lon[keep], lat[keep], z[keep]
    lon, lat, z = shoalest(sounding_squares(lon, lat, min(maxzoom, MODEL_SOUNDING_MAXZOOM)), lon, lat, z)
    deep = z >= MODEL_MIN_NUMBER_M
    return lon[deep], lat[deep], z[deep]


def charted_water(depth_grid):
    """Cells the depth areas chart as water all around: the contours run
    between cell centres, so next to a drying cell even a water cell can
    lie partly in the drying band."""
    grid = gdal.Open(depth_grid).ReadAsArray()
    water = (grid != NODATA) & (grid < 0)
    del grid
    inner = water.copy()
    inner[1:, :] &= water[:-1, :]
    inner[:-1, :] &= water[1:, :]
    inner[:, 1:] &= water[:, :-1]
    inner[:, :-1] &= water[:, 1:]
    inner[[0, -1], :] = False
    inner[:, [0, -1]] = False
    return inner


def build_soundings(entries, rank, land_cells, box, unit, maxzoom, model=None):
    """SOUNDG points inside the unit: shoal-biased selection from the
    surveys that won each cell, then from the model's (lon, lat, z) where
    no survey sounding is near."""
    parts = []
    if entries:
        parts = survey_soundings(entries, rank, land_cells, box, unit, maxzoom)
    if not parts and model is None:
        return []
    if parts:
        lon, lat, z, src = (np.concatenate([p[i] for p in parts]) for i in range(4))
        lon, lat, z, src = shoalest(sounding_squares(lon, lat, maxzoom), lon, lat, z, src)
    else:
        lon, lat, z, src = (np.zeros(0), np.zeros(0), np.zeros(0, np.float32), np.zeros(0, np.int16))
    if model is not None:
        mlon, mlat, mz = model
        zoom = min(maxzoom, MODEL_SOUNDING_MAXZOOM)
        free = ~np.isin(sounding_squares(mlon, mlat, zoom), sounding_squares(lon, lat, zoom))
        lon = np.concatenate([lon, mlon[free]])
        lat = np.concatenate([lat, mlat[free]])
        z = np.concatenate([z, mz[free]]).astype(np.float32)
        src = np.concatenate([src, np.full(int(free.sum()), -1, np.int16)])
    minzoom = thin_soundings(lon, lat, z, maxzoom, src < 0)

    feats = []
    for i in np.flatnonzero(minzoom >= 0):
        if src[i] < 0:
            # Model depths are not soundings anyone measured; INFORM says so.
            attrs = {'DEPTH': math.floor(float(z[i]) * 10) / 10, 'INFORM': MODEL_INFORM, '_minzoom': int(minzoom[i])}
        else:
            attrs = survey_attributes(entries[src[i]], z[i], minzoom[i])
        pt = ogr.Geometry(ogr.wkbPoint)
        pt.AddPoint_2D(float(lon[i]), float(lat[i]))
        feats.append((pt, attrs, None))
    counts = np.bincount(minzoom[minzoom >= 0] - SOUNDING_MINZOOM)
    print('  soundings by minzoom:', {SOUNDING_MINZOOM + i: int(n) for i, n in enumerate(counts)})
    print(f'  {int(((src < 0) & (minzoom >= 0)).sum())} from the model')
    return feats


def survey_inform(name, meta):
    year = str(meta['end'])[:4]
    if meta.get('provider') == 'bsh-svdb':
        return f'BSH survey {meta["title"]} ({year}), SVDB, CC0'
    if meta.get('provider') == 'vta-his-depth':
        return 'Estonian Transport Administration, HIS spot soundings, read from its WMS'
    if meta.get('provider') == 'ausseabed':
        return f'Geoscience Australia survey {meta["title"]}, AusSeabed, CC BY 4.0'
    if meta.get('provider') == 'shom-litto3d':
        cited = f'doi:10.17183/{meta["doi"]}' if 'doi' in meta else 'Licence Ouverte 2.0'
        return f'Shom - IGN Litto3D {meta["product"]} ({year}), {cited}'
    return f'Shom survey {name} ({year}), doi:10.17183/{name}'


def survey_attributes(entry, z, minzoom):
    meta = entry[4]
    # Round towards the shallow side (S-4: soundings are truncated).
    attrs = {
        'DEPTH': math.floor(float(z) * 10) / 10,
        'INFORM': survey_inform(entry[2], meta),
        '_minzoom': int(minzoom),
    }
    # HIS soundings carry no survey date; their 'end' is the day they were read.
    if meta.get('provider') != 'vta-his-depth':
        attrs['SORDAT'] = str(meta['end'])
    tech = tecsou(meta.get('tecsou'))
    if tech:
        attrs['TECSOU'] = tech
    return attrs


def survey_soundings(entries, rank, land_cells, box, unit, maxzoom):
    rank_flat = rank.ravel()
    on_land = land_cells.ravel()
    parts = []
    for r, (_, _, _, path, _) in enumerate(entries):
        with np.load(path) as d:
            ix, iy = d['ix'], d['iy']
            inside = box.contains(ix, iy)
            cell = box.flat_index(ix[inside], iy[inside])
            lon, lat, z = d['lon'][inside] / 1e7, d['lat'][inside] / 1e7, d['z'][inside]
        win = (rank_flat[cell] == r) & ~on_land[cell]
        lon, lat, z = lon[win], lat[win], z[win]
        px, py = mercator_pixel(lon, lat, UNIT_ZOOM)
        mine = ((px // 256).astype(np.int64) == unit.x) & ((py // 256).astype(np.int64) == unit.y)
        lon, lat, z = lon[mine], lat[mine], z[mine]
        src = np.full(len(z), r, np.int16)
        parts.append(shoalest(sounding_squares(lon, lat, maxzoom), lon, lat, z, src))
    return parts


def contour_layer(src, polygonize):
    ds = gdal.Open(src) if isinstance(src, str) else src
    band = ds.GetRasterBand(1)
    mem = ogr.GetDriverByName('MEM').CreateDataSource('c')
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    layer = mem.CreateLayer('c', srs, ogr.wkbMultiPolygon if polygonize else ogr.wkbLineString)
    layer.CreateField(ogr.FieldDefn('ID', ogr.OFTInteger))
    # DEM is z-negative (depth < 0). The extra top level closes the band
    # above chart datum, so drying flats get a polygon too.
    levels = sorted(-d for d in DEPTH_LEVELS) + [DRYING_TOP_Z]
    opts = ['FIXED_LEVELS=' + ','.join(str(v) for v in levels), 'ID_FIELD=0']
    if polygonize:
        for name in ('ZMIN', 'ZMAX'):
            layer.CreateField(ogr.FieldDefn(name, ogr.OFTReal))
        opts += ['ELEV_FIELD_MIN=1', 'ELEV_FIELD_MAX=2', 'POLYGONIZE=YES']
    else:
        layer.CreateField(ogr.FieldDefn('Z', ogr.OFTReal))
        opts += ['ELEV_FIELD=1']
    nodata = band.GetNoDataValue()
    if nodata is not None:
        opts.append(f'NODATA={nodata}')
    gdal.ContourGenerateEx(band, layer, options=opts)
    return mem, layer


def window_edges(start, count):
    """Window edges (offsets into a box row or column) on global multiples
    of CONTOUR_WINDOW_CELLS, plus the box's first and last cell."""
    inner = range(-(-start // CONTOUR_WINDOW_CELLS) * CONTOUR_WINDOW_CELLS, start + count - 1, CONTOUR_WINDOW_CELLS)
    return sorted({0, count - 1, *(g - start for g in inner if 0 < g - start < count - 1)})


def grid_tiles(ds, box):
    """Split a grid into windows that overlap by one cell.

    GDAL's contour polygon mode slows down sharply with the number of rings:
    a whole ~13 m grid of 8400 x 6400 cells took 150 s, the same grid in
    16x16 windows 7 s. Neighbouring windows share a row/column of cell
    centres, so their contours meet exactly; DEPARE has no outline, so the
    seams do not show. The windows sit on the global grid, so neighbouring
    units cut their depth areas in the same places.
    Yields (srcWin, box); box spans the window's outer cell centres, so the
    boxes of neighbouring windows touch but do not overlap.
    """
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    xs = window_edges(box.ix0, ds.RasterXSize)
    ys = window_edges(box.iy0, ds.RasterYSize)
    for j in range(len(ys) - 1):
        for i in range(len(xs) - 1):
            win = [xs[i], ys[j], xs[i + 1] - xs[i] + 1, ys[j + 1] - ys[j] + 1]
            poly = bbox_polygon(
                x0 + (xs[i] + 0.5) * dx,
                y0 + (ys[j + 1] + 0.5) * dy,
                x0 + (xs[i + 1] + 0.5) * dx,
                y0 + (ys[j] + 0.5) * dy,
            )
            yield win, poly


def is_valid(geom):
    gdal.PushErrorHandler('CPLQuietErrorHandler')  # GEOS reports every self-intersection
    try:
        return geom.IsValid()
    finally:
        gdal.PopErrorHandler()


def simplified(geom):
    """Simplify polygon by polygon: on a whole multipolygon band GEOS's
    topology-preserving simplifier took ~15x longer."""
    out = ogr.Geometry(ogr.wkbMultiPolygon)
    for part in polygon_parts(geom):
        for p in polygon_parts(part.SimplifyPreserveTopology(SIMPLIFY_DEG).MakeValid()):
            out.AddGeometry(p)
    return out if is_valid(out) else out.MakeValid()


def min_ring_length(valdco):
    for depth, length in DEPCNT_MIN_RING:
        if valdco <= depth:
            return length
    return DEPCNT_MIN_RING[-1][1]


# Satellite-derived bathymetry reads deep, so each source has its own SDB
# limits (m) for the bands. Allen Coral Atlas, against Shom soundings in the
# Tuamotus: the true depth's 5th percentile is ~1.5 m at SDB < 4 m, ~3 m at
# 4-8 m and ~5 m beyond. Digital Earth Pacific, against Shom soundings at
# Noumea and Tahanea: SDB under 6 m can be drying ground, and the true
# depth's 1st percentile reaches 2 m only at SDB 8 m and 5 m at 12 m.
# Each band starts at that depth. Deeper than that the satellite cannot
# tell 8 m from 20 m.
SATELLITE_BANDS = ((0.0, 2.0), (2.0, 5.0), (5.0, None))  # DRVAL1, DRVAL2
SATELLITE_SOURCES = {  # input directory: (SDB upper limit of each band but the last, INFORM)
    'aca-depth': ((4, 8), SDB_SRC),
    'dep-depth': ((8, 12), DEP_SDB_SRC),
}
SATELLITE_MIN_CELLS = 6
# In the deepest band the satellite's noise draws thousands of specks that
# tell a skipper nothing: there, only patches of about 100 m across stay.
SATELLITE_DEEP_BAND = 3
SATELLITE_DEEP_MIN_CELLS = 50  # ~1200 m2; a lone pixel is noise, a 40 m bommie is not


# origin, from satellite_bands, numbers a cell's source by its place here.
SATELLITE_ORDER = tuple(SATELLITE_SOURCES)


def satellite_source(path):
    source = os.path.basename(os.path.dirname(os.path.abspath(path)))
    if source not in SATELLITE_SOURCES:
        raise ValueError(f'{path}: not in the directory of a satellite depth source ({", ".join(SATELLITE_SOURCES)})')
    return source


def satellite_bands(sdb_paths, bbox):
    """(bands, origin) on the chart grid, or None: bands numbers each cell by
    its SATELLITE_BANDS index + 1 (0: no satellite depth), origin by the
    index in SATELLITE_ORDER of the source it comes from. Where sources
    overlap, the shallower band wins. The squares (odc.aca_depth,
    odc.dep_depth) are on the chart grid already, in metres, each source's
    in its own directory."""
    minlon, minlat, maxlon, maxlat = bbox
    by_source = {}
    for path in sdb_paths or []:
        ds = gdal.Open(path)
        x0, dx, _, y0, _, dy = ds.GetGeoTransform()
        if x0 < maxlon and x0 + dx * ds.RasterXSize > minlon and y0 > minlat and y0 + dy * ds.RasterYSize < maxlat:
            source = satellite_source(path)
            by_source.setdefault(source, []).append(square_bands(ds, SATELLITE_SOURCES[source][0]))
    if not by_source:
        return None
    ncols, nrows, _ = chart_grid(bbox)
    bands = np.zeros((nrows, ncols), np.uint8)
    origin = np.zeros((nrows, ncols), np.uint8)
    for index, source in enumerate(SATELLITE_ORDER):
        if source not in by_source:
            continue
        ds = gdal.Warp(
            '',
            by_source[source],
            format='MEM',
            outputBounds=list(bbox),
            width=ncols,
            height=nrows,
            resampleAlg='nearest',
            srcNodata=0,
            dstNodata=0,
            outputType=gdal.GDT_Byte,
        )
        these = ds.GetRasterBand(1).ReadAsArray()
        wins = (these > 0) & ((bands == 0) | (these < bands))
        bands[wins] = these[wins]
        origin[wins] = index
    return (bands, origin) if bands.any() else None


def square_bands(ds, limits):
    """A whole square's cells in bands, specks removed. Sieving the whole
    square, never a unit's box, gives every unit the same band in a cell."""
    gt = ds.GetGeoTransform()
    sdb = ds.GetRasterBand(1).ReadAsArray()
    bands = np.zeros(sdb.shape, np.uint8)
    lower = 0
    for i, upper in enumerate((*limits, None)):
        cells = sdb > lower if upper is None else (sdb > lower) & (sdb <= upper)
        bands[cells] = i + 1
        lower = upper
    mds = mem_raster(bands, gt, gdal.GDT_Byte, None)
    band = mds.GetRasterBand(1)
    gdal.SieveFilter(band, None, band, SATELLITE_MIN_CELLS, 8)
    bands = band.ReadAsArray()
    bands[sdb == 0] = 0  # a speck of no data stays without a depth
    # Deep patches too small to be the open water they claim: the shallower
    # band around them, or no depth where none is around.
    deep, shallower, nothing = 1, 2, 3
    kind = np.where(bands >= SATELLITE_DEEP_BAND, deep, np.where(bands > 0, shallower, nothing)).astype(np.uint8)
    kds = mem_raster(kind, gt, gdal.GDT_Byte, None)
    gdal.SieveFilter(kds.GetRasterBand(1), None, kds.GetRasterBand(1), SATELLITE_DEEP_MIN_CELLS, 8)
    sieved = kds.GetRasterBand(1).ReadAsArray()
    bands[(kind == deep) & (sieved == shallower)] = SATELLITE_DEEP_BAND - 1
    bands[(kind == deep) & (sieved == nothing)] = 0
    return mem_raster(bands, gt, gdal.GDT_Byte, 0)


def gap_polygons(cells, gt, water):
    if not cells.any():
        return ogr.Geometry(ogr.wkbMultiPolygon)
    mds = mem_raster(cells.astype(np.uint8), gt, gdal.GDT_Byte, None)
    band = mds.GetRasterBand(1)
    mem = ogr.GetDriverByName('MEM').CreateDataSource('u')
    layer = mem.CreateLayer('u', None, ogr.wkbPolygon)
    layer.CreateField(ogr.FieldDefn('v', ogr.OFTInteger))
    gdal.Polygonize(band, band, layer, 0)
    # Band edges run through cell centres, these polygons along cell
    # edges: grow them by half a cell so no unpainted sliver remains.
    union = ogr.Geometry(ogr.wkbMultiPolygon)
    for feat in layer:
        for part in polygon_parts(feat.GetGeometryRef().Buffer(GRID_STEP / 2, 2)):
            union.AddGeometry(part)
    return union.UnaryUnion().Intersection(water)


def unsurveyed(gaps, narrow, gt, water, inland, covered):
    """Water without a depth: the gap cells clipped to the water, and inland
    water without a cell centre (narrow) clipped to the inland water alone,
    since a gap cell's footprint can reach across the coast."""
    area = gap_polygons(gaps, gt, water)
    if narrow is not None and narrow.any():
        # inland still holds the solid structures (piers, moles) charted as land
        area = area.Union(gap_polygons(narrow, gt, inland.Intersection(water)))
    if not covered.IsEmpty():
        area = area.Difference(covered)
    out = ogr.Geometry(ogr.wkbMultiPolygon)
    for part in polygon_parts(area):
        if part.GetArea() >= MIN_UNSARE_DEG2:
            out.AddGeometry(part)
    return out


def shallower_level(depth):
    """DRVAL1 of the depth band on the shallow side of the contour at `depth`."""
    return max((level for level in DEPTH_LEVELS if level < depth), default=DRYING_DRVAL1)


def edge_attrs(shallow, deep):
    # S-52 DEPCNT02 reads a DEPARE line as the edge between two depth areas: the
    # safety contour where DRVAL1 (shallow side) <= safety contour <= DRVAL2 (deep side).
    return {'DRVAL1': round(float(shallow), 1), 'DRVAL2': round(float(deep), 1)}


def coast_edges(parts, coast_tile, window):
    """The pieces of depth band edges on the water's edge, where a band deeper
    than the shallowest meets land directly, as (line, attrs). coast_tile is
    the water up to the coast in the window; its edges on the window are seams."""
    deep = [(part, drval1) for part, drval1 in parts if drval1 > 0]
    if not deep:
        return []
    seam = window.Boundary().Buffer(SEAM_DEG)
    coast = coast_tile.Boundary().Difference(seam)
    if coast.IsEmpty():
        return []
    near = coast.Buffer(EDGE_NEAR_COAST_DEG)
    out = []
    for part, drval1 in deep:
        for piece in line_parts(part.Boundary().Difference(seam).Intersection(near)):
            if piece.Length() >= COAST_EDGE_MIN_DEG:
                out.append((piece, edge_attrs(DRYING_DRVAL1, drval1)))
    return out


def build_depths(depth_grid, box, water, land_cells, satellite=None, inland_cells=None, inland=None, coast_water=None):
    """DEPARE bands, DEPCNT lines, UNSARE for water without any depth, and the
    depth band edges no DEPCNT line draws, as DEPARE lines with the depths on
    either side: small rings left out of DEPCNT and edges along the coast.
    The coast is coast_water's edge (water where only part of it is to be
    built, as beyond a chart's coverage), else water's.

    Where satellite bathymetry covers such water, it becomes DEPARE in the
    coarse SATELLITE_BANDS, with no contours or soundings."""
    depare, depcnt, edges = [], [], []
    ds = gdal.Open(depth_grid)
    tiles = []
    for win, window in grid_tiles(ds, box):
        water_tile = water.Intersection(window)
        if water_tile is None or water_tile.IsEmpty():
            continue
        tiles.append((win, window, water_tile, water_tile.GetArea() >= window.GetArea() * (1 - 1e-9)))

    for win, window, water_tile, all_water in tiles:
        coast_tile = water_tile if coast_water is None else coast_water.Intersection(window)
        tile = gdal.Translate('', ds, format='MEM', srcWin=win)
        mem, layer = contour_layer(tile, polygonize=True)
        tile_parts = []
        for feat in layer:
            zmin, zmax = feat.GetField('ZMIN'), feat.GetField('ZMAX')
            geom = simplified(feat.GetGeometryRef())
            # Contour polygons reach the window's outer cell edges, half a
            # cell past its box: clip to the box so neighbours do not overlap.
            geom = geom.Intersection(window if all_water else water_tile)
            if zmin >= 0:  # above chart datum but outside OSM land: drying
                drval1, drval2 = DRYING_DRVAL1, 0.0
            else:
                drval1 = max(0.0, -zmax)
                drval2 = -zmin
            for part in polygon_parts(geom):
                if part.GetArea() >= MIN_AREA_DEG2:
                    depare.append((part, {'DRVAL1': round(drval1, 1), 'DRVAL2': round(drval2, 1)}))
                    tile_parts.append((part, drval1))
        del mem, layer, tile
        if not all_water:
            edges += coast_edges(tile_parts, coast_tile, window)

    # Contour lines come from the whole grid (fast in line mode), so a small
    # closed ring can be told from a long contour cut by a tile edge. Over
    # flat multibeam ground the noise draws hundreds of tiny rings around
    # the 20/30 m levels; paper charts leave those out. Shallow levels keep
    # all but the tiniest rings: a ring there can be a rock.
    step('  contour lines')
    mem, layer = contour_layer(ds, polygonize=False)
    lines = ogr.GetDriverByName('MEM').CreateDataSource('l')
    kept = lines.CreateLayer('l', None, ogr.wkbLineString)
    kept.CreateField(ogr.FieldDefn('Z', ogr.OFTReal))
    # A ring left out still bounds a depth band, so it stays as an edge.
    rings = lines.CreateLayer('r', None, ogr.wkbLineString)
    rings.CreateField(ogr.FieldDefn('Z', ogr.OFTReal))
    dropped = 0
    for feat in layer:
        z = feat.GetField('Z')
        geom = feat.GetGeometryRef()
        n = geom.GetPointCount()
        closed = n > 2 and geom.GetPoint_2D(0) == geom.GetPoint_2D(n - 1)
        small = closed and geom.Length() < min_ring_length(-z)
        if small:
            dropped += 1
            if z > 0:  # a drying height, not a depth band edge
                continue
        target = rings if small else kept
        out = ogr.Feature(target.GetLayerDefn())
        out.SetField('Z', z)
        out.SetGeometry(geom.SimplifyPreserveTopology(SIMPLIFY_DEG))
        target.CreateFeature(out)
    del mem, layer
    print(f'  {dropped} small closed contours dropped, {kept.GetFeatureCount()} kept')
    # Clip to water tile by tile (one big Intersection per line with the
    # whole water polygon is slow). Tile boxes touch but do not overlap.
    for _win, window, water_tile, all_water in tiles:
        bx0, bx1, by0, by1 = window.GetEnvelope()
        kept.SetSpatialFilterRect(bx0, by0, bx1, by1)
        for feat in kept:
            geom = feat.GetGeometryRef()
            ex0, ex1, ey0, ey1 = geom.GetEnvelope()
            if all_water and bx0 < ex0 and ex1 < bx1 and by0 < ey0 and ey1 < by1:
                pieces = [geom.Clone()]
            else:
                pieces = line_parts(geom.Intersection(water_tile))
            for part in pieces:
                if part.Length() > 0:
                    depcnt.append((part, {'VALDCO': round(-feat.GetField('Z'), 1)}))
        rings.SetSpatialFilterRect(bx0, by0, bx1, by1)
        for feat in rings:
            depth = -feat.GetField('Z')
            for part in line_parts(feat.GetGeometryRef().Intersection(water_tile)):
                if part.Length() > 0:
                    edges.append((part, edge_attrs(shallower_level(depth), depth)))
    del kept, rings, lines

    # Water with no depth at all (where neither a survey nor the DEM reaches
    # the OSM coastline): mark it unsurveyed rather than invent a depth.
    step('  UNSARE')
    arr = ds.GetRasterBand(1).ReadAsArray()
    gaps = (arr == NODATA) & ~land_cells
    narrow = None if inland_cells is None else (arr == NODATA) & inland_cells & land_cells
    del arr
    gt = ds.GetGeoTransform()
    covered = ogr.Geometry(ogr.wkbMultiPolygon)
    if satellite is not None:
        bands, origin = satellite
        for i, (drval1, drval2) in enumerate(SATELLITE_BANDS):
            for index, source in enumerate(SATELLITE_ORDER):
                inform = SATELLITE_SOURCES[source][1]
                cells = gaps & (bands == i + 1) & (origin == index)
                if not cells.any():
                    continue
                area = gap_polygons(cells, gt, water).Difference(covered)
                attrs = {'DRVAL1': drval1, 'INFORM': inform}
                if drval2 is not None:
                    attrs['DRVAL2'] = drval2
                # Only what is drawn: a dropped sliver stays unsurveyed.
                drawn = ogr.Geometry(ogr.wkbMultiPolygon)
                for part in polygon_parts(area):
                    if part.GetArea() >= MIN_AREA_DEG2:
                        depare.append((part, attrs))
                        drawn.AddGeometry(part)
                covered = covered.Union(drawn)
    unsare = [(p, {}) for p in polygon_parts(unsurveyed(gaps, narrow, gt, water, inland, covered))]
    return depare, depcnt, unsare, edges


# --------------------------------------------------------------------- WFS


def wreck_props(p):
    out = {}
    if p.get('brassiage') is not None:
        out['VALSOU'] = p['brassiage']
    quasou = WRECK_QUASOU.get(p.get('precis_bra') or '')
    if quasou:
        out['QUASOU'] = quasou
    if p.get('precis_loc') is not None:
        out['POSACC'] = p['precis_loc']
    if p.get('nom'):
        out['OBJNAM'] = p['nom']
    info = [p.get(k) for k in ('type_obj', 'caract_bat', 'caract_obj', 'circ_nauf')]
    info = '; '.join(str(v).strip() for v in info if v and str(v).strip() not in ('Inconnu', 'Inconnues'))
    if info:
        out['INFORM'] = info
    return out


def s57_props(p, attributes):
    out = {}
    for key, value in p.items():
        acronym = key.upper()
        if value in (None, '') or acronym not in attributes:
            continue
        out[acronym] = value
    return out


def wfs_layer_class(layer):
    """The S-57 class of a WFS layer's objects, None for place names (LNDRGN or SEAARE)."""
    if layer.startswith('toponymes'):
        return None
    if layer in ('wrecks', 'obstrn'):
        return layer.upper()
    return layer.split('_')[0].upper()


def wfs_layer(path):
    return os.path.basename(path)[:-5].split('__', 1)[1]


def wfs_features(wfs_dir, attributes, classes, land, bbox_geom, only=None, clip=True):
    """S-57 features from the WFS downloads, clipped to the chart bbox (or,
    without clip, whole where they reach it).

    The WFS returns whole features that touch the bbox: submarine cables to
    Australia, EEZ-sized restricted areas. Unclipped they stretch the tile
    pyramid over half the Pacific.
    """
    by_class = {}
    for path in sorted(glob.glob(os.path.join(wfs_dir, '*__*.json'))):
        layer = wfs_layer(path)
        if only is not None and wfs_layer_class(layer) not in only:
            continue
        data = json.load(open(path, encoding='utf-8'))
        for feat in data.get('features', []):
            geom_json = feat.get('geometry')
            if not geom_json:
                continue
            geom = ogr.CreateGeometryFromJson(json.dumps(geom_json))
            if not clip:
                if not geom.Intersects(bbox_geom):
                    continue
            elif not bbox_geom.Contains(geom):
                geom = geom.MakeValid().Intersection(bbox_geom)
                if geom is None or geom.IsEmpty():
                    continue
            props = feat.get('properties') or {}
            if layer.startswith('toponymes'):
                if not props.get('nom'):
                    continue
                on_land = land.Contains(geom) if land and not land.IsEmpty() else False
                objl = 'LNDRGN' if on_land else 'SEAARE'
                attrs = {'OBJNAM': props['nom']}
            elif layer in ('wrecks', 'obstrn'):
                objl = wfs_layer_class(layer)
                attrs = wreck_props(props)
            else:
                objl = wfs_layer_class(layer)
                attrs = s57_props(props, attributes)
            if objl not in classes:
                print(f'skipping unknown class {objl} ({layer})')
                continue
            lnam = props.get('inspireid') or feat.get('id')
            by_class.setdefault(objl, []).append((geom, attrs, lnam))
    return by_class


def charted_near(wfs_dir, attributes, classes, bbox, chart_dir, only, whole=False, every_zoom=False):
    """The Shom objects of the classes in only, and a chart's (the FTIA's),
    a mile past bbox's edge included; with whole, each uncut, so every unit
    that reads one measures the same object; with every_zoom, each chart
    object also carries the part of it shown at every zoom (None if none),
    as one shown at some zooms only leaves the other source's object
    missing at the rest."""
    window = bbox_polygon(*seamarks.aid_window(bbox))
    found = wfs_features(wfs_dir, attributes, classes, None, window, only, clip=not whole)
    if chart_dir:
        for path in chart.chart_files(chart_dir, chart.geometry_bounds(window)):
            band, objl, _ = chart.parse_file_name(path)
            if objl in only:
                features = chart.read_features(path) if whole else chart.read_features(path, window)
                features = (f for f in features if f[0].Intersects(window))
                if every_zoom:
                    features = with_every_zoom_part(chart_dir, band, features)
                found.setdefault(objl, []).extend(features)
    return found


COVERAGE_MARGIN_DEG = 1e-5


def with_every_zoom_part(chart_dir, band, features):
    """Each chart object with its part shown from the smallest zoom on and
    taken over by no larger scale, from the coverage around the object
    itself, so every unit cuts it alike."""
    for geom, props, lnam in features:
        shown = None
        if chart.BAND_MINZOOM[band] == chart.BAND_MINZOOM[0]:
            # A point or a straight line has no area to read coverage in.
            minlon, minlat, maxlon, maxlat = chart.geometry_bounds(geom)
            m = COVERAGE_MARGIN_DEG
            areas = chart.coverage(chart_dir, bbox_polygon(minlon - m, minlat - m, maxlon + m, maxlat + m))
            for part, maxzoom in chart.zoom_parts(geom, band, areas):
                if maxzoom is None and not part.IsEmpty():
                    shown = part
        yield geom, props, lnam, shown


def shom_aids_near(wfs_dir, attributes, classes, bbox, chart_dir=None):
    """The Shom aids, and a chart's, an OSM aid in bbox may give way to."""
    return seamarks.shom_aids(charted_near(wfs_dir, attributes, classes, bbox, chart_dir, seamarks.AID_CLASSES))


# ------------------------------------------------------------------ output


# ---------------------------------------------------- harbour structures, reefs


def point(x, y):
    p = ogr.Geometry(ogr.wkbPoint)
    p.AddPoint_2D(x, y)
    return p


def multipolygon(polys):
    out = ogr.Geometry(ogr.wkbMultiPolygon)
    for poly in polys:
        for part in polygon_parts(poly):
            out.AddGeometry(part)
    return out


def clip_to(geom, bbox_geom):
    if geom is None or geom.IsEmpty():
        return None
    if bbox_geom.Contains(geom):
        return geom
    geom = geom.MakeValid().Intersection(bbox_geom)
    return None if geom.IsEmpty() else geom


def osm_marine(osm_items, bbox_geom):
    """Shoreline constructions, pontoons, slipways and reefs from OSM.

    Returns (solid, layers, reefs): solid structure polygons (moles,
    breakwaters, quays, fixed piers) to merge into the land, S-57 items per
    object class, and the reef geometries (sorted out against the reef map
    later). Floating pontoons stay water (PONTON).
    """
    solid, layers, reefs = [], {}, []
    for t, geom in osm_items:
        man_made, natural = t.get('man_made'), t.get('natural')
        if natural != 'reef' and t.get('leisure') != 'slipway' and man_made not in OSM_CATSLC:
            continue
        geom = clip_to(geom, bbox_geom)
        if geom is None:
            continue
        attrs = {'INFORM': OSM_SRC}
        if t.get('name'):
            attrs['OBJNAM'] = t['name']
        dim = geom.GetDimension()
        if natural == 'reef':
            if dim == 2:
                attrs['WATLEV'] = OSM_SUBMERGED_REEF_WATLEV if t.get('tidal') == 'no' else OSM_REEF_WATLEV
            reefs.append((geom, attrs))
        elif t.get('leisure') == 'slipway':
            if dim > 0:  # S-52 has no point symbol for a slipway in Freeboard
                layers.setdefault('SLCONS', []).append(
                    (geom, {**attrs, 'CATSLC': CATSLC_SLIPWAY, '_minzoom': STRUCTURE_MINZOOM}, None)
                )
        elif dim > 0:
            minzoom = PIER_MINZOOM if man_made == 'pier' and dim == 1 else STRUCTURE_MINZOOM
            if t.get('floating') == 'yes':
                layers.setdefault('PONTON', []).append((geom, {**attrs, '_minzoom': minzoom}, None))
                continue
            if dim == 2:
                solid.append(geom)
            layers.setdefault('SLCONS', []).append(
                (geom, {**attrs, 'CATSLC': OSM_CATSLC[man_made], '_minzoom': minzoom}, None)
            )
    return solid, layers, reefs


def osm_bridges(osm_items, water, charted, bbox_geom, with_seamarks=True):
    """BRIDGE areas from OSM's bridge outlines (man_made=bridge) that cross
    water. One tagged as a seamark is charted with the seamarks when the
    unit charts them, and one overlapping a bridge area charted already
    gives way to it."""
    taken = [geom for geom, _, _ in charted if geom.GetDimension() == 2]
    out = []
    for t, geom in osm_items:
        if t.get('man_made') != 'bridge' or (with_seamarks and 'seamark:type' in t) or geom.GetDimension() != 2:
            continue
        geom = clip_to(geom, bbox_geom)
        if geom is None or geom.GetDimension() != 2 or not geom.Intersects(water):
            continue
        if geom.Intersection(water).GetArea() < MIN_BRIDGE_WATER_DEG2:
            continue
        if any(geom.Intersects(other) and geom.Intersection(other).GetArea() > 0 for other in taken):
            continue
        attrs = {'INFORM': OSM_SRC, '_minzoom': STRUCTURE_MINZOOM}
        if t.get('name'):
            attrs['OBJNAM'] = t['name']
        seamarks.put(attrs, 'COMCHA', seamarks.channel_of(t))
        out.append((geom, attrs, None))
    return out


def osm_power_lines(osm_items, water, uncharted, bbox_geom):
    """CBLOHD for the stretches of OSM's overhead power lines over water,
    less what uncharted (seamarks.outlined_in) says another source charts."""
    out = []
    for t, geom in osm_items:
        if t.get('power') not in osm.POWER_LINES or 'seamark:type' in t or geom.GetDimension() != 1:
            continue
        geom = clip_to(geom, bbox_geom)
        if geom is None or not geom.Intersects(water):
            continue
        span = seamarks.parts_of_dimension(geom.Intersection(water), 1)
        span = uncharted('CBLOHD', span) if span is not None else None
        if span is None:
            continue
        attrs = {'CATCBL': POWER_CABLE, 'INFORM': OSM_SRC}
        if t.get('name'):
            attrs['OBJNAM'] = t['name']
        out.append((span, attrs, None))
    return out


def near_water(geom, water):
    """The area within osm.WATER_REACH_DEG of water, around geom."""
    return water.Intersection(geom.Buffer(osm.WATER_REACH_DEG)).Buffer(osm.WATER_REACH_DEG)


def short_structure(geom):
    minx, maxx, miny, maxy = geom.GetEnvelope()
    return max(maxx - minx, maxy - miny) <= SHORT_STRUCTURE_DEG


def osm_water_structures(osm_items, water, layers, bbox_geom, with_seamarks=True):
    """Lock gates (GATCON), weirs and dams (DAMCON) from OSM's waterway tags
    that meet water, giving way to one another source charts within
    SAME_STRUCTURE_DEG: OpenSeaMap's gates and a chart's. One tagged as a
    seamark of the same class is charted with the seamarks when the unit
    charts them."""
    uncharted = seamarks.outlined_in(layers, SAME_STRUCTURE_DEG)
    # An object shown at some zooms only leaves the others to the OSM one.
    charted = {
        objl: [geom for geom, attrs, _ in layers.get(objl, ()) if '_minzoom' not in attrs and '_maxzoom' not in attrs]
        for objl in ('GATCON', 'DAMCON')
    }
    out = {}
    for t, geom in osm_items:
        found = WATER_STRUCTURES.get(t.get('waterway'))
        if found is None:
            continue
        objl, attr, value = found
        kind = t.get('seamark:type')
        if with_seamarks and seamarks.OUTLINED.get(kind, (None,))[0] == objl and seamarks.fits(kind, geom):
            continue
        if geom.GetDimension() == 0:
            others = charted[objl]
        elif short_structure(geom):
            # A gate is mapped on a node across the channel as often as along
            # it, so a point another source charts on a short OSM line is the
            # same gate. Judged on the whole line, which lies within every
            # unit's margin that holds a part of it, so the units agree.
            others = [other for other in charted[objl] if other.GetDimension() == 0]
        else:
            others = ()
        if any(geom.Distance(other) <= SAME_STRUCTURE_DEG for other in others):
            continue
        geom = clip_to(geom, bbox_geom)
        if geom is None or not geom.Buffer(osm.WATER_REACH_DEG).Intersects(water):
            continue
        if geom.GetDimension() > 0:
            # Only the part that reaches water is charted, judged cell by cell,
            # so a long dam ends where the water does in every unit alike.
            dimension = geom.GetDimension()
            geom = geom.MakeValid()
            geom = seamarks.parts_of_dimension(geom.Intersection(near_water(geom, water)), dimension)
            geom = uncharted(objl, geom) if geom is not None else None
            if geom is None:
                continue
        attrs = {attr: value, 'INFORM': OSM_SRC, '_minzoom': STRUCTURE_MINZOOM}
        if t.get('name'):
            attrs['OBJNAM'] = t['name']
        if objl in seamarks.CALLED:
            seamarks.put(attrs, 'COMCHA', seamarks.channel_of(t))
        out.setdefault(objl, []).append((geom, attrs, None))
    return out


def oblic_structures(path, bbox_geom):
    """Wharves, rip-rap, slipways and sea walls traced on the 2016 orthophoto
    of Nouméa (OBLIC), drawn as shoreline-construction outlines."""
    items = []
    for f in json.load(open(path, encoding='utf-8')).get('features', []):
        p = f.get('properties') or {}
        cat = OBLIC_CATSLC.get(p.get('type') or '')
        if not cat or not f.get('geometry'):
            continue
        geom = clip_to(ogr.CreateGeometryFromJson(json.dumps(f['geometry'])).MakeValid(), bbox_geom)
        if geom is None:
            continue
        items.append(
            (
                geom,
                {'CATSLC': cat, 'SORDAT': '2016', 'INFORM': f'{p["type"]}: {OBLIC_SRC}', '_minzoom': STRUCTURE_MINZOOM},
                None,
            )
        )
    return items


def tiled_parts(geom, bbox, n=LAND_PIECES):
    """Cut a big (multi)polygon such as the land into n x n tiles, so that
    later per-feature overlays only meet small pieces: (piece, envelope)."""
    minx, miny, maxx, maxy = bbox
    dx, dy = (maxx - minx) / n, (maxy - miny) / n
    out = []
    for i in range(n):
        for j in range(n):
            box = bbox_polygon(minx + i * dx, miny + j * dy, minx + (i + 1) * dx, miny + (j + 1) * dy)
            for part in polygon_parts(geom.Intersection(box)):
                out.append((part, part.GetEnvelope()))
    return out


def overlapping(index, geom):
    env = geom.GetEnvelope()
    for part, e in index:
        if e[0] <= env[1] and e[1] >= env[0] and e[2] <= env[3] and e[3] >= env[2] and part.Intersects(geom):
            yield part


def minus(geom, index):
    for part in overlapping(index, geom):
        geom = geom.Difference(part)
        if geom.IsEmpty():
            return None
    return geom


def aca_classes(aca_dir, bbox_geom):
    """The Allen Coral Atlas polygons inside the box, unioned per class."""
    minx, maxx, miny, maxy = bbox_geom.GetEnvelope()
    seen, parts = set(), {}
    for s in range(math.floor(miny), math.ceil(maxy)):
        for w in range(math.floor(minx), math.ceil(maxx)):
            path = os.path.join(aca_dir, f'reefs_{s:+03d}_{w:+04d}.geojsonseq')
            if not os.path.exists(path):
                continue
            with open(path, encoding='utf-8') as fh:
                for line in fh:
                    if line in seen:
                        continue
                    seen.add(line)
                    f = json.loads(line)
                    if f['properties']['class_name'] not in ACA_WATLEV:
                        continue
                    geom = clip_to(ogr.CreateGeometryFromJson(json.dumps(f['geometry'])), bbox_geom)
                    if geom is not None:
                        parts.setdefault(f['properties']['class_name'], []).append(geom)
    return {name: multipolygon(geoms).UnionCascaded().MakeValid() for name, geoms in sorted(parts.items())}


def reef_item(part, watlev, inform):
    return (part, {'WATLEV': watlev, 'NATSUR': NATSUR_CORAL, 'INFORM': inform}, None)


# A reef flat mapped from satellite imagery is charted as drying only where
# the depths do not show water at least this deep: its outline is
# approximate, and a fine survey sees the water over it.
REEF_UNDER_WATER_M = 2.0
# The depth sources fine enough to show water over a reef map's flat, and over
# the Allen Coral Atlas's crests and microatolls. A model cell or an old
# survey's interpolated sounding straddles the reef edge and takes its depth
# from the deep side, so they leave the reef drying.
REEF_SUBMERGING_SOURCES = ('multibeam', 'survey-recent')
# The atlas's reef flats are classed by machine from satellite images, not
# mapped reef by reef, and can cover whole bays an old survey sounded deep, so
# an old survey shows water over them too. A model cell still does not.
ATLAS_REEF_SUBMERGING_SOURCES = REEF_SUBMERGING_SOURCES + ('survey-old',)
ATLAS_REEF_FLATS = frozenset(f'{name}: {ACA_SRC}' for name in ACA_WATLEV if name.endswith('Reef Flat'))
# An OSM reef's water level is a guess (OSM_REEF_WATLEV), so any depth but a
# satellite's shows water over it.
GUESSED_REEF_SUBMERGING_SOURCES = tuple(c for c in QUALITY_ORDER if c not in ('satellite', 'none'))
# Where a reef is charted at a water level, its S-102 depths are no deeper than
# the depth area s101 charts it as.
REEF_DEPTH_CAP_M = {'4': 0.0, '3': REEF_UNDER_WATER_M}


def cell_polygons(cells, gt):
    """The footprints of the cells set in `cells` (on the geotransform `gt`)."""
    union = ogr.Geometry(ogr.wkbMultiPolygon)
    if not cells.any():
        return union
    mds = mem_raster(cells.astype(np.uint8), gt, gdal.GDT_Byte, None)
    band = mds.GetRasterBand(1)
    mem = ogr.GetDriverByName('MEM').CreateDataSource('c')
    layer = mem.CreateLayer('c', None, ogr.wkbPolygon)
    layer.CreateField(ogr.FieldDefn('v', ogr.OFTInteger))
    gdal.Polygonize(band, band, layer, 0)
    for feat in layer:
        union.AddGeometry(feat.GetGeometryRef().Clone())
    return union.UnaryUnion()


def reef_submerging_water(depth, sources, gt, categories=REEF_SUBMERGING_SOURCES):
    """The water at least REEF_UNDER_WATER_M deep whose depth comes from one of
    `categories`, as polygons. `depth` is in metres, down positive (NaN
    without a depth); `sources` are depth_sources' S-102 sources, the least
    reliable one reaching each cell."""
    taken = np.isin(sources, [QUALITY_ORDER.index(c) for c in categories])
    with np.errstate(invalid='ignore'):
        deep = depth >= REEF_UNDER_WATER_M
    return cell_polygons(taken & deep, gt)


def submerge_reefs(reefs, wet, guessed_wet=None, atlas_wet=None):
    """Reef areas charted as covers and uncovers, always under water (WATLEV 3)
    where they lie in `wet` (reef_submerging_water; None: nowhere), or, for an
    OSM reef whose level is a guess, in `guessed_wet`, or, for an Allen Coral
    Atlas reef flat (ATLAS_REEF_FLATS), in `atlas_wet`."""

    def index(geom):
        return [] if geom is None else [(part, part.GetEnvelope()) for part in polygon_parts(geom)]

    wet_parts, guessed_parts, atlas_parts = index(wet), index(guessed_wet), index(atlas_wet)

    def water_for(inform):
        if inform == OSM_SRC:
            return guessed_parts
        if inform in ATLAS_REEF_FLATS:
            return atlas_parts
        return wet_parts

    out = []
    for geom, attrs, extra in reefs:
        if attrs.get('WATLEV') != '4' or geom.GetDimension() != 2:
            out.append((geom, attrs, extra))
            continue
        parts = water_for(attrs.get('INFORM') or '')
        under = multipolygon([geom.Intersection(part) for part in overlapping(parts, geom)]).UnionCascaded()
        if under is None or under.IsEmpty():
            out.append((geom, attrs, extra))
            continue
        # No area filter on the pieces: an area depends on how the build box clipped
        # them, and a location must be charted alike in every unit that sees it.
        dry = geom.Difference(under).MakeValid()
        out += [(p, {**attrs, 'WATLEV': '4'}, extra) for p in polygon_parts(dry)]
        out += [(p, {**attrs, 'WATLEV': '3'}, extra) for p in polygon_parts(under.MakeValid())]
    return out


def reef_depth_caps(reefs, bbox):
    """The deepest depth (metres) the S-102 surfaces may give in each chart grid
    cell a reef area touches (REEF_DEPTH_CAP_M by its water level), NaN
    elsewhere."""
    ncols, nrows, _ = chart_grid(bbox)
    caps = np.full((nrows, ncols), np.nan, np.float32)
    for watlev, cap in sorted(REEF_DEPTH_CAP_M.items(), key=lambda item: -item[1]):
        areas = [g for g, a, _ in reefs if a.get('WATLEV') == watlev and g.GetDimension() == 2]
        if areas:
            # Shallowest last, so a cell two reef levels touch keeps the shallower cap.
            caps[land_mask(multipolygon(areas).UnionCascaded(), bbox, all_touched=True)] = cap
    return caps


REEF_MATCH_DEG = 0.0005  # ~50 m: an OSM outline this close to a mapped reef is that reef
# The part of an OSM reef outline beyond a reef the maps chart with a water
# level, up to this far from it: that reef's edge, drawn a little wider, at
# that reef's level.
OSM_REEF_EDGE_SRC = f'Reef edge: {OSM_SRC}'
OSM_REEF_EDGE_DEG = 2 * REEF_MATCH_DEG
# An OSM reef the maps lack: OSM rarely says whether it dries, so it is charted
# as covering and uncovering, like a reef flat, unless tagged tidal=no;
# submerge_reefs charts it under water where the depths show water over it.
OSM_REEF_WATLEV = '4'
OSM_SUBMERGED_REEF_WATLEV = '3'


def reef_edges(geom, attrs, levelled):
    """The OSM reef in pieces: within OSM_REEF_EDGE_DEG of a mapped reef with a
    water level, that reef's edge at its level (drying first, as where the maps'
    pieces merge); the rest as OSM has it. Only what lies near a reef takes its
    level, so a cell gets the same level in every unit that sees it."""
    out = []
    for watlev in ('4', '3'):
        reefs = list(overlapping(levelled[watlev], geom.Buffer(OSM_REEF_EDGE_DEG)))
        if not reefs:
            continue
        near = multipolygon([reef.Buffer(OSM_REEF_EDGE_DEG) for reef in reefs]).UnionCascaded()
        edge = geom.Intersection(near)
        out += [(p, {**attrs, 'WATLEV': watlev, 'INFORM': OSM_REEF_EDGE_SRC}) for p in polygon_parts(edge.MakeValid())]
        geom = geom.Difference(near)
    # No area filter on the pieces: where the split falls depends on what the build
    # box holds, and a location must be charted alike in every unit that sees it.
    return out + [(p, attrs) for p in polygon_parts(geom.MakeValid())]


def build_reefs(reef_path, aca_dir, osm_reefs, land_index, bbox_geom):
    """OBSTRN reef areas: the reef map's reef flats, the Allen Coral Atlas
    where the reef map has no reef, and OSM reefs where neither has one.
    Clipped off the land."""
    items, mapped, levelled = [], [], {'3': [], '4': []}
    if reef_path:
        for f in json.load(open(reef_path, encoding='utf-8')).get('features', []):
            p = f.get('properties') or {}
            if p.get('reef') != 1 or not f.get('geometry'):
                continue
            geom = clip_to(ogr.CreateGeometryFromJson(json.dumps(f['geometry'])).MakeValid(), bbox_geom)
            if geom is None:
                continue
            mapped.append((geom, geom.GetEnvelope()))
            watlev = REEF_WATLEV.get(p.get('l4_attrib'))
            if not watlev:
                continue  # forereef slopes, terraces: not a hazard outline
            levelled[watlev].append(mapped[-1])
            geom = geom.SimplifyPreserveTopology(REEF_SIMPLIFY_DEG).MakeValid()
            geom = minus(geom, land_index)
            if geom is None:
                continue
            for part in polygon_parts(geom):
                if part.GetArea() >= MIN_AREA_DEG2:
                    items.append(reef_item(part, watlev, f'{p["l4_attrib"]}, {p.get("rb_attrib")}: {REEF_SRC}'))
    n_map = len(items)
    reef_map = multipolygon([geom for geom, _ in mapped]).UnionCascaded() if mapped else None
    for name, geom in aca_classes(aca_dir, bbox_geom).items() if aca_dir else ():
        if reef_map is not None:
            geom = geom.Difference(reef_map)
        found = [(part, part.GetEnvelope()) for part in polygon_parts(geom)]
        mapped += found
        levelled[ACA_WATLEV[name]] += found
        geom = minus(geom.SimplifyPreserveTopology(REEF_SIMPLIFY_DEG).MakeValid(), land_index)
        items += [
            reef_item(part, ACA_WATLEV[name], f'{name}: {ACA_SRC}')
            for part in polygon_parts(geom)
            if part.GetArea() >= MIN_AREA_DEG2
        ]
    n_aca, n_osm = len(items) - n_map, 0
    for geom, attrs in osm_reefs:
        charted, dim = list(overlapping(mapped, geom.Buffer(REEF_MATCH_DEG))), geom.GetDimension()
        if dim == 0:
            if charted:
                continue  # the maps have this reef
        else:
            for part in charted:  # keep only what the maps leave out
                geom = geom.Difference(part.Buffer(REEF_MATCH_DEG))
            if dim == 2:
                geom = minus(geom, land_index) if not geom.IsEmpty() else None
                parts = [p for p in polygon_parts(geom) if p.GetArea() >= MIN_AREA_DEG2]
                if not parts:
                    continue
                for piece, piece_attrs in reef_edges(multipolygon(parts), attrs, levelled):
                    items.append((piece, {**piece_attrs, 'NATSUR': NATSUR_CORAL}, None))
                n_osm += 1
                continue
            else:
                parts = list(line_parts(geom))
                if not parts:
                    continue
                geom = ogr.Geometry(ogr.wkbMultiLineString)
                for part in parts:
                    geom.AddGeometry(part)
        items.append((geom, {**attrs, 'NATSUR': NATSUR_CORAL}, None))
        n_osm += 1
    print(f'  reefs: {n_map} reef-map areas, {n_aca} Allen Coral Atlas areas, {n_osm} OSM reefs the maps lack')
    return items


def seagrass_areas(path, bbox, land_index):
    """WEDKLP sea grass areas inside the box. Source maps overlap, so the
    meadows are merged; their outlines meet OSM's coast only roughly, so
    the land is cut out."""
    bbox_geom = bbox_polygon(*bbox)
    meadows = [g for g in (clip_to(geom, bbox_geom) for geom in seagrass.read(path, bbox)) if g is not None]
    if not meadows:
        return []
    merged = multipolygon([g.MakeValid() for g in meadows]).UnionCascaded().MakeValid()
    attrs = {'CATWED': seagrass.CATWED_SEA_GRASS, 'INFORM': seagrass.SOURCE}
    return [(part, attrs, None) for part in polygon_parts(minus(merged, land_index)) if part.GetArea() >= MIN_AREA_DEG2]


def seabed_patch(geometry):
    """A benthic patch as the builder charts it, whole: also its reach for unit versions."""
    patch = ogr.CreateGeometryFromJson(json.dumps(geometry))
    return patch.SimplifyPreserveTopology(REEF_SIMPLIFY_DEG).MakeValid()


def seabed_areas(directory, bbox_geom, land_index):
    """The Allen Coral Atlas bottom types inside the box, unioned per type and
    cut off the land: {S-57 class: items}. Each patch is simplified whole
    before the clip and no piece is dropped by its area after it, so a cell
    comes out alike in every unit whose build box holds it."""
    minx, maxx, miny, maxy = bbox_geom.GetEnvelope()
    parts = {}
    for name, geometry in seabed.read(directory, minx, miny, maxx, maxy):
        geom = clip_to(seabed_patch(geometry), bbox_geom)
        if geom is not None:
            parts.setdefault(name, []).append(geom)
    layers = {}
    for name, geoms in sorted(parts.items()):
        merged = minus(multipolygon(geoms).UnionCascaded().MakeValid(), land_index)
        objl, attrs = seabed.attributes(name)
        layers.setdefault(objl, []).extend((part, attrs, None) for part in polygon_parts(merged))
    return layers


def dilate(mask, cells):
    out = mask.copy()
    for _ in range(cells):
        grown = out.copy()
        grown[1:] |= out[:-1]
        grown[:-1] |= out[1:]
        grown[:, 1:] |= out[:, :-1]
        grown[:, :-1] |= out[:, 1:]
        out = grown
    return out


def dilate_disk(mask, radius):
    """Cells within Euclidean distance radius of a True cell, the reach of
    gdal.FillNodata's maxSearchDist. Each row band is widened once per half
    width, so it costs O(radius) array passes, not O(radius**2)."""
    height = mask.shape[0]
    out = mask.copy()
    wide = mask.copy()
    for half in range(radius + 1):
        if half:
            grown = wide.copy()
            grown[:, 1:] |= wide[:, :-1]
            grown[:, :-1] |= wide[:, 1:]
            wide = grown
        for dy in range(-radius, radius + 1):
            if math.isqrt(radius * radius - dy * dy) != half:
                continue
            if dy >= 0:
                out[dy:] |= wide[: height - dy]
            else:
                out[:dy] |= wide[-dy:]
    return out


def osm_buildings(osm_items, land_cells, bbox):
    """BUISGL areas for the buildings within ~150 m of the sea; the ones
    further inland do not help anybody on the water and only cost size."""
    minlon, _, _, maxlat = bbox
    near = dilate(~land_cells, BUILDING_NEAR_WATER_CELLS)
    nrows, ncols = near.shape
    items, total = [], 0
    for t, geom in osm_items:
        if 'building' not in t or geom.GetDimension() != 2:
            continue
        total += 1
        c = geom.Centroid()
        col = int((c.GetX() - minlon) / GRID_STEP)
        row = int((maxlat - c.GetY()) / GRID_STEP)
        if not (0 <= row < nrows and 0 <= col < ncols) or not near[row, col]:
            continue
        attrs = {'_minzoom': BUILDING_MINZOOM}
        if t.get('name'):
            attrs['OBJNAM'] = t['name']
        items.append((geom, attrs, None))
    print(f'  buildings: {len(items)} of {total} within ~{BUILDING_NEAR_WATER_CELLS * 13} m of the sea')
    return items


def parse_height(value):
    try:
        return float(str(value).replace(',', '.').split()[0].rstrip('m'))
    except (ValueError, IndexError):
        return None


def relief_bounds(bbox):
    """bbox grown to the global relief grid, so neighbours average the same cells."""
    minlon, minlat, maxlon, maxlat = (v / RELIEF_CELL_DEG for v in bbox)
    return (
        math.floor(round(minlon, 6)) * RELIEF_CELL_DEG,
        math.floor(round(minlat, 6)) * RELIEF_CELL_DEG,
        math.ceil(round(maxlon, 6)) * RELIEF_CELL_DEG,
        math.ceil(round(maxlat, 6)) * RELIEF_CELL_DEG,
    )


def build_relief(dem_paths, osm_items, bbox, work, bbox_geom):
    """LNDELV: land contours every RELIEF_INTERVAL_M from the Copernicus DEM,
    and spot heights from OSM peaks (name and height)."""
    items = []
    if dem_paths:
        vrt = gdal.BuildVRT(os.path.join(work, 'cop30.vrt'), dem_paths)
        dem = gdal.Warp(
            os.path.join(work, 'relief.tif'),
            vrt,
            outputBounds=relief_bounds(bbox),
            xRes=RELIEF_CELL_DEG,
            yRes=RELIEF_CELL_DEG,
            resampleAlg='average',
            creationOptions=['COMPRESS=DEFLATE'],
        )
        vrt = None
        top = float(np.nanmax(dem.GetRasterBand(1).ReadAsArray()))
        levels = [float(v) for v in range(RELIEF_INTERVAL_M, int(top) + 1, RELIEF_INTERVAL_M)]
        mem = ogr.GetDriverByName('MEM').CreateDataSource('relief')
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4326)
        srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        layer = mem.CreateLayer('relief', srs, ogr.wkbLineString)
        layer.CreateField(ogr.FieldDefn('ELEV', ogr.OFTReal))
        if levels:
            gdal.ContourGenerateEx(
                dem.GetRasterBand(1),
                layer,
                options=['FIXED_LEVELS=' + ','.join(str(v) for v in levels), 'ELEV_FIELD=ELEV'],
            )
        for feat in layer:
            geom = feat.GetGeometryRef().SimplifyPreserveTopology(RELIEF_SIMPLIFY_DEG)
            if geom.Length() < 0.002:  # ~200 m: knolls the 60 m grid barely resolves
                continue
            items.append(
                (geom, {'ELEVAT': int(feat.GetField('ELEV')), 'INFORM': COP30_SRC, '_minzoom': RELIEF_MINZOOM}, None)
            )
        dem = None
    n_lines = len(items)
    for t, geom in osm_items:
        if t.get('natural') not in ('peak', 'volcano'):
            continue
        height = parse_height(t.get('ele'))
        if height is None or geom.GetDimension() != 0:
            continue
        if not bbox_geom.Contains(geom):
            continue
        attrs = {'ELEVAT': round(height), 'INFORM': OSM_SRC}
        if t.get('name'):
            attrs['OBJNAM'] = t['name']
        items.append((geom, attrs, None))
    print(f'  relief: {n_lines} contour lines, {len(items) - n_lines} spot heights')
    return items


def explode(geom):
    gtype = ogr.GT_Flatten(geom.GetGeometryType())
    if gtype in (ogr.wkbMultiPoint, ogr.wkbMultiLineString, ogr.wkbMultiPolygon, ogr.wkbGeometryCollection):
        for i in range(geom.GetGeometryCount()):
            yield from explode(geom.GetGeometryRef(i))
    elif not geom.IsEmpty():
        yield geom


PRIM = {ogr.wkbPoint: 1, ogr.wkbLineString: 2, ogr.wkbPolygon: 3}


def write_layers(out_dir, layers, classes, attributes, unit):
    os.makedirs(out_dir, exist_ok=True)
    for objl in classes:  # a layer of an earlier build would be tiled again
        tiles_only = glob.glob(os.path.join(out_dir, f'{objl}{TILES_ONLY}*.geojson'))
        for stale in [os.path.join(out_dir, f'{objl}.geojson'), *tiles_only]:
            if os.path.exists(stale):
                os.remove(stale)
    rcid = 0
    summary = {}
    for objl, items in sorted(layers.items()):
        feats = []
        for geom, attrs, lnam in items:
            attrs = dict(attrs)
            minzoom = attrs.pop('_minzoom', None)
            maxzoom = attrs.pop('_maxzoom', None)
            for part in explode(geom):
                if ogr.GT_Flatten(part.GetGeometryType()) == ogr.wkbPoint and not unit.owns(part.GetX(), part.GetY()):
                    continue  # the neighbour unit has it
                rcid += 1
                props = {
                    'OBJL': classes[objl.split(TILES_ONLY)[0]],
                    'RCID': rcid,
                    'PRIM': PRIM.get(ogr.GT_Flatten(part.GetGeometryType()), 255),
                    'LNAM': str(lnam or f'SHOM{rcid:08d}'),
                }
                props.update({key: s57_value(attributes.get(key), value) for key, value in attrs.items()})
                feat = {
                    'type': 'Feature',
                    'properties': props,
                    'geometry': json.loads(part.ExportToJson(['COORDINATE_PRECISION=7'])),
                }
                zooms = {k: v for k, v in (('minzoom', minzoom), ('maxzoom', maxzoom)) if v is not None}
                if zooms:
                    feat['tippecanoe'] = zooms  # minzoom stands in for SCAMIN
                feats.append(feat)
        with open(os.path.join(out_dir, f'{objl}.geojson'), 'w', encoding='utf-8') as fh:
            json.dump({'type': 'FeatureCollection', 'features': feats}, fh, ensure_ascii=False)
        summary[objl] = len(feats)
    return summary


def quality_category(meta):
    if meta.get('provider') == 'vta-his-depth':
        return 'chart'
    tech = (meta.get('tecsou') or '').lower()
    end = int(str(meta['end'])[:8])
    if end >= 20050101 and ('multi-beam' in tech or 'lidar' in tech):
        return 'multibeam'
    return 'survey-recent' if end >= 19900101 else 'survey-old'


def depth_sources(
    entries, rank, from_survey, from_model, land_cells, from_deep=None, from_satellite=None, charted=None
):
    """Where each water cell's depth comes from, as its index in QUALITY_ORDER
    (WATER_SOURCE_NONE: charted unsurveyed), LAND_SOURCE on land, twice: for
    the published shares and for the S-102 surfaces' uncertainty.

    A survey covers the cells it sounded and the cells the depth grid
    interpolated from it (INTERP_CELLS around them, where the model did not
    reject the interpolation). A measured cell counts for the survey that
    sounded it. An interpolated one counts for the best category within
    reach in the shares, and for the least reliable one in the S-102
    sources, since the interpolation mixes them. Charted cells (a mask, or
    None) are the chart's. Water no survey or chart covers is the model's
    where the bathymetric model has a depth, then satellite-derived
    bathymetry's, and 'none' elsewhere."""
    water = ~land_cells
    shares = np.where(water, WATER_SOURCE_NONE, LAND_SOURCE).astype(np.uint8)
    taken = np.zeros_like(water)

    def claim(category, cells):
        nonlocal taken
        covered = cells & water & ~taken
        shares[covered] = QUALITY_ORDER.index(category)
        taken |= covered

    if charted is not None:
        claim('chart', charted)
    surveyed = taken.copy()
    s102 = shares.copy()
    if rank is not None and entries:
        categories = np.array([quality_category(e[4]) for e in entries])
        measured = rank >= 0
        for category in SURVEY_CATEGORIES:
            mask = np.isin(rank, np.flatnonzero(categories == category))
            reached = np.where(measured, mask, dilate_disk(mask, INTERP_CELLS)) & from_survey & water
            claim(category, reached)
            # Categories run from the most reliable, so a later one overwrites.
            s102[reached & ~surveyed] = QUALITY_ORDER.index(category)
    for category, cells in (('model', from_model), ('model-coarse', from_deep), ('satellite', from_satellite)):
        if cells is not None:
            covered = cells & water & ~taken
            s102[covered] = QUALITY_ORDER.index(category)
            claim(category, cells)
    return shares, s102


def depth_quality(
    entries, rank, from_survey, from_model, land_cells, box, unit, from_deep=None, from_satellite=None, charted=None
):
    """Share of the unit's water by where its depths come from (see
    docs/index-format.md and depth_sources), the per-cell sources over the
    box, and the ranks of the surveys that reach the unit: those that
    sounded a cell within INTERP_CELLS of it."""
    shares, sources = depth_sources(
        entries, rank, from_survey, from_model, land_cells, from_deep, from_satellite, charted
    )
    cells = unit.cells
    rows = slice(cells.iy0 - box.iy0, cells.iy1 - box.iy0)
    cols = slice(cells.ix0 - box.ix0, cells.ix1 - box.ix0)
    counts = np.bincount(shares[rows, cols].ravel(), minlength=LAND_SOURCE + 1)
    total = int(counts[: len(QUALITY_ORDER)].sum())
    if not total:
        return None, sources, []
    share = {
        category: published
        for category, count in zip(QUALITY_ORDER, counts[: len(QUALITY_ORDER)], strict=True)
        if (published := round(int(count) / total, 3))
    }
    quality = {'best': next(c for c in QUALITY_ORDER if c in share), 'share': share}
    if rank is None or not entries:
        return quality, sources, []
    near = rank[
        max(0, rows.start - INTERP_CELLS) : rows.stop + INTERP_CELLS,
        max(0, cols.start - INTERP_CELLS) : cols.stop + INTERP_CELLS,
    ]
    return quality, sources, [int(r) for r in np.unique(near[near >= 0])]


def survey_doi(name, meta):
    if meta.get('provider') == 'shom-litto3d':
        return {'doi': f'10.17183/{meta["doi"]}'} if 'doi' in meta else {}
    if meta.get('provider') in ('bsh-svdb', 'ausseabed', 'vta-his-depth'):
        return {}
    return {'doi': f'10.17183/{name}'}


# The S-102 grid snaps the unit outward to its coarser nodes, so it reaches this
# many chart grid cells past the unit's edges.
S102_MARGIN_CELLS = round(S102_STEP / GRID_STEP)


def reads_chart_soundings(entries, rank, box, unit):
    """Whether a chart's soundings (HIS's) can have set a depth the S-102 grid
    exports: any such survey with a cell within interpolation and smoothing
    reach of the unit's snapped footprint, however few cells it won."""
    if rank is None or not entries:
        return False
    # The averaging blocks and the bilinear return from them carry a depth up
    # to two blocks further than interpolation does.
    reach = S102_MARGIN_CELLS + INTERP_CELLS + 2 * SMOOTH_CELLS
    cells = unit.cells
    near = rank[
        max(0, cells.iy0 - box.iy0 - reach) : cells.iy1 - box.iy0 + reach,
        max(0, cells.ix0 - box.ix0 - reach) : cells.ix1 - box.ix0 + reach,
    ]
    return any(quality_category(entries[r][4]) == 'chart' for r in np.unique(near[near >= 0]))


def write_unit_info(out_dir, unit, quality, surveys):
    info = {
        'unit': unit.id,
        'quality': quality,
        'surveys': [
            {'name': name, 'end': str(meta['end']), 'tecsou': meta.get('tecsou')} | survey_doi(name, meta)
            for _, _, name, _, meta in surveys
        ],
    }
    with open(os.path.join(out_dir, 'unit.json'), 'w', encoding='utf-8') as fh:
        json.dump(info, fh, indent=1)


def survey_list(surveys_json):
    """Survey metadata from a mirror index (odc.mirror) or a plain list."""
    data = json.load(open(surveys_json, encoding='utf-8'))
    if isinstance(data, list):
        return [(meta, f'{meta["name"]}.npz') for meta in data]
    return [({**meta, 'name': name}, meta['reduced']['asset']) for name, meta in data['surveys'].items()]


def survey_inputs(leves_dir, surveys_json, box):
    """The surveys whose reduced file exists and whose footprint bbox meets the box."""
    minx, miny, maxx, maxy = box.bbox
    out = []
    for meta, file_name in survey_list(surveys_json):
        path = os.path.join(leves_dir, file_name)
        bbox = meta.get('bbox')
        if not os.path.exists(path):
            continue
        if bbox and (bbox[0] > maxx or bbox[2] < minx or bbox[1] > maxy or bbox[3] < miny):
            continue
        out.append((meta, path))
    return out


def computed_depths(args, box, unit, land, inland, water, charted=None, coast_water=None, reefs=()):
    """Depth areas, contours and soundings computed from the surveys and the
    bathymetric models, with the unit's depth quality, and the reefs charted
    under water where fine depths show water over them (submerge_reefs).
    Depth areas and contours are cut to water, whose coast is coast_water's
    (None: water's); the cells of charted (a mask, or None) count as charted
    in the quality, ahead of the models."""
    step('DEM: clip + fill near-shore gaps')
    clipped, filled = prepare_dem(args.dem, args.bbox, args.work)

    entries, survey_depth, rank = [], None, None
    if args.leves:
        step('Surveys: composite, newest on top')
        entries, survey_depth, rank = load_surveys(survey_inputs(args.leves, args.surveys, box), box)
    deep = None
    if args.deep_dem:
        step('Deep water from ETOPO')
        deep = deep_water(args.deep_dem, args.bbox)
    step('Depth grid: surveys + DEM')
    inland_cells = inland_mask(land, inland, args.bbox)
    depth_grid, from_survey, from_deep = build_depth_grid(
        filled, args.bbox, args.work, survey_depth, deep, inland_cells
    )
    del deep
    del survey_depth
    land_cells = land_mask(land, args.bbox)
    from_model = gdal.Open(os.path.join(args.work, 'dem_grid.tif')).ReadAsArray() != NODATA
    satellite = satellite_bands(args.satellite_depth, args.bbox)
    in_sdb = None if satellite is None else satellite[0] > 0
    quality, sources, used = depth_quality(
        entries, rank, from_survey, from_model, land_cells, box, unit, from_deep, in_sdb, charted
    )
    del in_sdb
    del from_model, from_deep
    if reefs:
        step('Reefs under fine depths')
        ds = gdal.Open(depth_grid)
        z = ds.ReadAsArray()
        depth = np.where(z != NODATA, -z.astype(np.float32), np.nan)
        del z
        gt = ds.GetGeoTransform()
        reefs = submerge_reefs(
            reefs,
            reef_submerging_water(depth, sources, gt),
            reef_submerging_water(depth, sources, gt, GUESSED_REEF_SUBMERGING_SOURCES),
            reef_submerging_water(depth, sources, gt, ATLAS_REEF_SUBMERGING_SOURCES),
        )
        del depth, ds
    reefs = list(reefs)
    # Depths read from a chart (a charted area, or HIS's chart soundings) are no surface of ours.
    # The survey ranks decide, not the published share, which rounds a few cells away.
    if args.s102_dir and charted is None and not reads_chart_soundings(entries, rank, box, unit):
        step('S-102 grids')
        caps = reef_depth_caps(reefs, args.bbox) if reefs else None
        write_s102_grids(depth_grid, land_cells, from_survey, sources, unit, args.s102_dir, caps)
    del sources
    step('Soundings')
    model = model_soundings(
        clipped, depth_grid, from_survey, land_cells, inland_cells, box, unit, args.maxzoom, charted
    )
    del from_survey
    # A chart's own soundings stand in the water it covers.
    blocked = land_cells if charted is None else land_cells | charted
    soundings = build_soundings(entries, rank, blocked, box, unit, args.maxzoom, model)
    del rank, model

    step('Depth areas + contours')
    depare, depcnt, unsare, edges = build_depths(
        depth_grid, box, water, land_cells, satellite, inland_cells, inland, coast_water
    )
    del inland_cells
    del satellite

    depth_layers = {
        'DEPARE': [(g, a, None) for g, a in depare],
        'DEPCNT': [(g, a, None) for g, a in depcnt],
    }
    if edges:
        depth_layers[f'DEPARE{TILES_ONLY}edges'] = [(g, a, None) for g, a in edges]
    if unsare:
        depth_layers['UNSARE'] = [(g, a, None) for g, a in unsare]
    if soundings:
        depth_layers['SOUNDG'] = soundings
    return quality, entries, used, depth_layers, land_cells, reefs


def chart_cover(areas):
    covered = None
    for area in areas:
        if area is not None:
            covered = area if covered is None else covered.Union(area)
    return covered


def uncharted_water(water, areas):
    """Water no chart covers, as UNSARE like the water no depth reaches."""
    covered = chart_cover(areas)
    rest = water if covered is None else water.Difference(covered)
    return [(p, {}, None) for p in polygon_parts(rest) if p.GetArea() >= MIN_UNSARE_DEG2]


def chart_quality(areas, land_cells, box, unit):
    """Share of the unit's water a chart covers: 'chart' there, 'none' elsewhere."""
    cells = unit.cells
    rows = slice(cells.iy0 - box.iy0, cells.iy1 - box.iy0)
    cols = slice(cells.ix0 - box.ix0, cells.ix1 - box.ix0)
    water = ~land_cells[rows, cols]
    total = int(water.sum())
    if not total:
        return None
    covered = chart_cover(areas)
    charted = int((land_mask(covered, box.bbox)[rows, cols] & water).sum()) if covered is not None else 0
    share = {k: v for k, v in (('chart', round(charted / total, 3)), ('none', round(1 - charted / total, 3))) if v}
    return {'best': next(c for c in QUALITY_ORDER if c in share), 'share': share}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--unit', required=True, help='unit id, e.g. z9-492-288')
    ap.add_argument('--wfs', required=True)
    ap.add_argument('--land', required=True, help='OSM land polygons (osmdata.openstreetmap.de), any OGR format')
    ap.add_argument('--dem', help='bathymetric DEM; without it, depths come from the surveys alone')
    ap.add_argument('--leves', help='directory of <survey>.npz files from odc.reduce_survey')
    ap.add_argument('--surveys', help='mirror-index.json, or a JSON list of surveys (name, start, end, tecsou)')
    ap.add_argument('--maxzoom', type=int, default=MAX_ZOOM, help='max tile zoom (SOUNDG thinning)')
    ap.add_argument('--osm', help='GeoJSONSeq from osmium export of the filtered extract (odc.osm)')
    ap.add_argument(
        '--human-activities', help='EMODnet Human Activities layers (odc.sources): wind farms, cables, wrecks'
    )
    ap.add_argument('--seamarks', help='GeoJSONSeq of OSM seamark:* objects (odc.sources), for waters without Shom WFS')
    ap.add_argument('--fis', help='GeoJSONSeq of Dutch bridges, overhead cables and locks (odc.rws_fis)')
    ap.add_argument(
        '--aquaculture',
        help='GeoJSONSeq of aquaculture leases (odc.canada_aquaculture, odc.tasmania_aquaculture)',
    )
    ap.add_argument('--restrictions', help="GeoJSONSeq of a marine park's no-anchoring areas (odc.gbrmpa)")
    ap.add_argument('--navigator', help="GeoJSONSeq of ProtectedSeas Navigator's closed areas (odc.navigator)")
    ap.add_argument('--wrecks', help="GeoJSONSeq of the Finnish Heritage Agency's wrecks (odc.heritage_wrecks)")
    ap.add_argument('--ihm-lights', help="GeoJSONSeq of IHM's List of Lights (odc.ihm_lights)")
    ap.add_argument('--his', help='GeoJSONSeq of Estonian rocks, wrecks and obstructions (odc.vta_his)')
    ap.add_argument('--ihm-cables', help="GeoJSONSeq of IHM's ENC cables and cells (odc.ihm_cables)")
    ap.add_argument('--ihm-exercise-areas', help="GeoJSONSeq of IHM's exercise areas (odc.ihm_exercise_areas)")
    ap.add_argument('--water', help='GeoJSONSeq of OSM water areas (odc.sources), cut out of the land')
    ap.add_argument('--relief-dem', nargs='*', help='Copernicus DEM GLO-30 tiles')
    ap.add_argument('--deep-dem', nargs='*', help='ETOPO 2022 15 arc-second tiles, for deep water only')
    ap.add_argument('--nc-reefs', help='reef geomorphology GeoJSON (odc.sources)')
    ap.add_argument('--aca-reefs', help='directory of Allen Coral Atlas reef GeoJSONSeq squares (odc.sources)')
    ap.add_argument('--aca-benthic', help='directory of Allen Coral Atlas bottom type GeoJSONSeq squares (odc.sources)')
    ap.add_argument('--seagrass', help='GeoJSONSeq of seagrass meadows (odc.seagrass)')
    ap.add_argument(
        '--satellite-depth',
        nargs='*',
        help='satellite-derived bathymetry squares (odc.aca_depth, odc.dep_depth), each source in its own directory',
    )
    ap.add_argument('--nc-structures', help='OBLIC coastal structures GeoJSON (odc.sources)')
    ap.add_argument('--chart', help='directory of chart object layers (odc.chart); they replace the computed depths')
    ap.add_argument('--s102-dir', help='Folder to write the depth grids odc.s102 makes the S-102 surfaces of')
    ap.add_argument('--work', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    os.makedirs(args.work, exist_ok=True)

    classes, attributes = load_s57_tables()
    unit = Unit.parse(args.unit)
    box = unit.build_box
    args.bbox = box.bbox
    bbox_geom = bbox_polygon(*args.bbox)
    step(f'Unit {unit.id}, build box {args.bbox}')

    step('Land from OSM land polygons and water areas')
    water_areas = osm.read_water(args.water, args.bbox) if args.water else None
    land, coast, inland = build_land(args.land, bbox_geom, water_areas)
    del water_areas
    osm_items = list(osm.read_features(args.osm, args.bbox)) if args.osm else []
    marine_layers, osm_reefs = {}, []
    if osm_items:
        step('OSM harbour structures and reefs')
        solid, marine_layers, osm_reefs = osm_marine(osm_items, bbox_geom)
        if solid:  # moles, breakwaters, fixed piers are land on a chart
            land = land.Union(multipolygon(solid).UnaryUnion()).MakeValid()
    water = bbox_geom.Difference(land) if not land.IsEmpty() else bbox_geom
    reefs = []
    if args.nc_reefs or args.aca_reefs or osm_reefs:
        step('Reefs')
        reefs = build_reefs(args.nc_reefs, args.aca_reefs, osm_reefs, tiled_parts(land, args.bbox), bbox_geom)

    if args.chart:
        land_cells = land_mask(land, args.bbox)
        step('Chart objects')
        areas = chart.coverage(args.chart, bbox_geom)
        depth_layers = chart.chart_layers(args.chart, lambda p: s57_props(p, attributes), classes, bbox_geom, areas)
        if 'SOUNDG' in depth_layers:
            depth_layers['SOUNDG'] = thin_chart_soundings(depth_layers['SOUNDG'], args.maxzoom)
        unsare = uncharted_water(water, areas)
        entries, used = [], []
        if unsare and args.dem:
            step('Bathymetric model beyond the charts')
            charted = chart_cover(areas)
            rest = multipolygon([p for p, _, _ in unsare]).UnaryUnion()
            quality, entries, used, model_layers, _, reefs = computed_depths(
                args,
                box,
                unit,
                land,
                inland,
                rest,
                land_mask(charted, args.bbox) if charted is not None else None,
                coast_water=water,
                reefs=reefs,
            )
            for objl, items in model_layers.items():
                depth_layers.setdefault(objl, []).extend(items)
        else:
            quality = chart_quality(areas, land_cells, box, unit)
            if unsare:
                depth_layers.setdefault('UNSARE', []).extend(unsare)
    else:
        quality, entries, used, depth_layers, land_cells, reefs = computed_depths(
            args, box, unit, land, inland, water, reefs=reefs
        )

    step('Shom WFS objects')
    layers = wfs_features(args.wfs, attributes, classes, land, bbox_geom)
    layers['LNDARE'] = [(p, {}, None) for p in polygon_parts(land)]
    layers['COALNE'] = [(line, {}, None) for line in coast]
    for objl, items in depth_layers.items():
        layers.setdefault(objl, []).extend(items)
    for objl, items in marine_layers.items():
        layers.setdefault(objl, []).extend(items)
    # Estonia's own hydrographic office stands over EMODnet's and OSM's wrecks.
    # Rijkswaterstaat's bridges and locks stand where OSM charts them too.
    if args.fis:
        step('FIS bridges, overhead cables and locks')
        for objl, items in fis_layers(args.fis, bbox_geom).items():
            layers.setdefault(objl, []).extend(items)
    # A province's or state's leases stand where OSM maps a farm too.
    if args.aquaculture:
        step('Aquaculture sites')
        for objl, items in fis_layers(args.aquaculture, bbox_geom).items():
            layers.setdefault(objl, []).extend(items)
    restricted = fis_layers(args.restrictions, bbox_geom) if args.restrictions else {}
    if args.his:
        step('HIS rocks, wrecks and obstructions')
        for objl, items in his_layers(args.his, args.bbox, args.maxzoom).items():
            layers.setdefault(objl, []).extend(items)
    ihm_found, ihm_covered = {}, None
    if args.ihm_cables:
        step('IHM ENC cables')
        ihm_found, ihm_covered = ihm_cables.layers(fis_layers(args.ihm_cables, bbox_geom))
    # The navy's own exercise areas stand where EMODnet or OSM outline one too.
    if args.ihm_exercise_areas:
        step('IHM exercise areas')
        for objl, items in fis_layers(args.ihm_exercise_areas, bbox_geom).items():
            layers.setdefault(objl, []).extend(items)
    if args.human_activities:
        step('EMODnet Human Activities')
        found = human_activities.layers(args.human_activities, bbox_geom, layers)
        # IHM's charts stand over EMODnet's cables where it has cells.
        if 'CBLSUB' in found:
            found['CBLSUB'] = ihm_cables.cut(found['CBLSUB'], ihm_covered)
        for objl, items in found.items():
            layers.setdefault(objl, []).extend(items)
    listed = []
    if args.ihm_lights:
        step("IHM's List of Lights")
        layers.setdefault('LIGHTS', []).extend(point_items(args.ihm_lights, args.bbox, 'LIGHTS'))
        near = ihm_lights.window(args.bbox)
        listed = point_items(args.ihm_lights, near, 'LIGHTS') + point_items(args.ihm_lights, near, ihm_lights.GONE)
        # The list places a light where EMODnet's lighthouse list only roughly does.
        human_activities.give_way(
            layers, {'LIGHTS': point_items(args.ihm_lights, human_activities.give_way_window(args.bbox), 'LIGHTS')}
        )
    # A hydrographic office's or EMODnet's wreck stands where the heritage register has one too.
    if args.wrecks:
        step('Heritage wrecks')
        found = fis_layers(args.wrecks, bbox_geom).get('WRECKS', [])
        layers.setdefault('WRECKS', []).extend(human_activities.not_charted_wrecks(found, layers.get('WRECKS', ())))
    navigator_areas = []
    if args.navigator:
        step('ProtectedSeas Navigator restricted areas')
        found = fis_layers(args.navigator, bbox_geom).get('RESARE', [])
        navigator_areas = navigator_areas_standing(found, [layers, restricted], tiled_parts(land, args.bbox))
    if args.seamarks:
        step('OSM seamarks')
        charted = shom_aids_near(args.wfs, attributes, classes, args.bbox, args.chart)
        # Shom's, a chart's or EMODnet's own traffic schemes, areas and wrecks stand where they chart them.
        elsewhere = seamarks.outlined_in(
            human_activities.without_safety_zones(
                {objl: list(layers.get(objl, ())) for objl in seamarks.OUTLINED_CLASSES}
            )
        )
        land_index = None

        def land_parts():
            nonlocal land_index
            if land_index is None:
                land_index = tiled_parts(land, args.bbox)
            return land_index

        # Land is known only inside the build box: whatever reaches beyond it counts as land.
        def on_land(geom):
            return not bbox_geom.Contains(geom) or any(overlapping(land_parts(), geom))

        def off_land(geom):
            return minus(geom, land_parts())

        # An OSM harbour or small craft facility Shom or a chart has is that one.
        facilities = seamarks.ChartedFacilities(
            charted_near(
                args.wfs,
                attributes,
                classes,
                args.bbox,
                args.chart,
                seamarks.FACILITY_CLASSES,
                whole=True,
                every_zoom=True,
            )
        )
        marks = seamarks.seamark_layers(
            osm.read_features(args.seamarks, args.bbox),
            bbox_geom,
            OSM_SRC,
            charted,
            elsewhere,
            on_land,
            off_land=off_land,
            facilities=facilities,
        )
        facilities.name(layers, osm.read_features(args.seamarks, seamarks.aid_window(args.bbox)))
        # A wreck or platform another source charts within SAME_WRECK_M is that one.
        for objl in ('WRECKS', 'OFSPLF'):
            if objl in marks:
                marks[objl] = human_activities.not_charted_wrecks(marks[objl], layers.get(objl, ()))
        # So is a calling-in point Rijkswaterstaat charts within SAME_WRECK_M.
        if 'RDOCAL' in marks:
            marks['RDOCAL'] = human_activities.not_charted_wrecks(marks['RDOCAL'], layers.get('RDOCAL', ()))
        window = human_activities.give_way_window(args.bbox)
        # The OSM marks EMODnet gives way to are the ones charted, read wider.
        near = seamarks.seamark_layers(
            osm.read_features(args.seamarks, window),
            bbox_polygon(*window),
            OSM_SRC,
            shom_aids_near(args.wfs, attributes, classes, window, args.chart),
            elsewhere,
            # The light of a dolphin charted in open water stands in for a lighthouse too.
            on_land,
            # A turbine is no lighthouse, and the land an untagged farm must keep off
            # is known only inside the build box.
            turbines=False,
            untagged=False,
        )
        human_activities.give_way(layers, near)
        # The list's light stands for the one OSM maps at its place; the structure stays.
        if listed and 'LIGHTS' in marks:
            marks['LIGHTS'] = ihm_lights.not_listed(marks['LIGHTS'], listed)
        human_activities.yield_safety_zones(layers, marks.get('RESARE'))
        closed = restricted.get('RESARE', []) + navigator_areas
        if 'RESARE' in marks and closed:
            marks['RESARE'] = anchoring_areas_giving_way(marks['RESARE'], closed)
        for objl in ihm_cables.CABLE_LAYERS:
            if objl in marks:
                marks[objl] = ihm_cables.cut(marks[objl], ihm_covered)
        for objl, items in marks.items():
            layers.setdefault(objl, []).extend(items)
    # Added only now, so no cable of another source beside an IHM cell gives way to
    # them: inside the cells ihm_cables.cut has taken the others out.
    for objl, items in ihm_found.items():
        layers.setdefault(objl, []).extend(items)
    # A marine park's own no-anchoring areas stand where OSM maps one too.
    for objl, items in restricted.items():
        layers.setdefault(objl, []).extend(items)
    if navigator_areas:
        layers.setdefault('RESARE', []).extend(navigator_areas)
    if osm_items:
        step('OSM bridge outlines')
        found = osm_bridges(osm_items, water, layers.get('BRIDGE', ()), bbox_geom, bool(args.seamarks))
        layers.setdefault('BRIDGE', []).extend(found)
        step('OSM overhead power lines over water')
        found = osm_power_lines(osm_items, water, seamarks.outlined_in(layers), bbox_geom)
        layers.setdefault('CBLOHD', []).extend(found)
        step('OSM lock gates, weirs and dams')
        for objl, items in osm_water_structures(osm_items, water, layers, bbox_geom, bool(args.seamarks)).items():
            layers.setdefault(objl, []).extend(items)
    if args.nc_structures:
        step('OBLIC coastal structures')
        layers.setdefault('SLCONS', []).extend(oblic_structures(args.nc_structures, bbox_geom))
    if reefs:
        layers.setdefault('OBSTRN', []).extend(reefs)
    if args.aca_benthic:
        step('Allen Coral Atlas bottom types')
        found = seabed_areas(args.aca_benthic, bbox_geom, tiled_parts(land, args.bbox))
        for objl, items in found.items():
            layers.setdefault(objl, []).extend(items)
    if args.seagrass:
        step('Seagrass meadows')
        layers.setdefault('WEDKLP', []).extend(seagrass_areas(args.seagrass, args.bbox, tiled_parts(land, args.bbox)))
    if osm_items:
        step('Buildings near the sea')
        layers.setdefault('BUISGL', []).extend(osm_buildings(osm_items, land_cells, args.bbox))
    if args.relief_dem or osm_items:
        step('Land relief')
        layers.setdefault('LNDELV', []).extend(
            build_relief(args.relief_dem, osm_items, args.bbox, args.work, bbox_geom)
        )

    step('Write GeoJSON')
    summary = write_layers(args.out, layers, classes, attributes, unit)
    write_unit_info(args.out, unit, quality, [entries[r] for r in used])
    step('done')
    for objl, n in summary.items():
        print(f'{n:7d}  {objl}')


if __name__ == '__main__':
    main()
