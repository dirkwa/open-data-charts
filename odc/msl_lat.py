"""Mean sea level above LAT, for the depth models on mean sea level (MAPA's
contours, ICGC's and the Rion-Antirion models, Shom's Corsican model), so
each cell moves to the chart datum by the tide where it lies.

Where a national surface is open it stands, fetched with each run: in
Spain IHM's SRVH, LAT on the EGM08-REDNAP geoid, the datum of Spain's
levelling (CC BY 4.0); in France Shom's BathyElli NM and ZH (Licence
Ouverte Etalab 2.0). Everywhere else the separation comes from this repository's release RELEASE, built by
hand with

    python3 -m odc.msl_lat --eot20 DIR --ticon TICON_3.txt OUT.tif

which also needs pyTMD, xarray and netCDF4. It is the lowest tide the EOT20
model (DGFI-TUM, CC BY 4.0) predicts hourly over 19 years from its
astronomical constituents, scaled to the lowest tide of the TICON-3 coastal
gauges (CC BY 4.0) within GAUGE_RADIUS_KM and then enlarged by a margin: a
separation too small charts water that is not there.
"""

import argparse
import collections
import math
import os
from pathlib import Path

import numpy as np
from osgeo import gdal

from odc import lat_model, litto3d

gdal.UseExceptions()

RELEASE = 'lat-surface'
FILE = 'msl-lat-eot20.tif'
SEPARATION_FILE = 'msl-lat-separation.tif'
NODATA = lat_model.NODATA
ATTRIBUTION = (
    'LAT below mean sea level from the EOT20 tide model (Hart-Davis, M. et al. (2021), EOT20: a global ocean tide '
    'model from multi-mission satellite altimetry, Earth System Science Data 13, 3869-3884, DGFI-TUM, '
    'doi:10.17882/79489, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)) scaled to the TICON-3 tide gauges '
    '(Hart-Davis, M. et al. (2022), PANGAEA, doi:10.1594/PANGAEA.951610, CC BY 4.0); modified: lowest tide predicted '
    'over 19 years, scaled to the gauges and enlarged by a margin'
)

# Mostly weather and season, not astronomical tide.
LEFT_OUT = {'s1', 'sa', 'ssa'}
START_MJD = 58849.0  # 2020-01-01
YEARS = 19
HOURS = round(YEARS * 365.25 * 24)
CHUNK = 2048
EARTH_KM = 6371.0
# Above any chart datum on Earth (Bay of Fundy, about 8 m); larger values
# come from estuaries EOT20 does not resolve (Amazon, upper St. Lawrence).
MAX_SEPARATION_M = 9.0
# EOT20's 1/8-degree cells stop a cell or two short of many coasts; a model
# cell there takes the nearest sea cell's separation.
COAST_FILL_CELLS = 3
CENTIMETRE = 0.01

GAUGE_RADIUS_KM = 100.0
GAUGE_NEIGHBOURS = 16
MIN_DISTANCE_KM = 1.0
RATIO_CLIP = (0.05, 5.0)
MIN_GAUGE_LAT_M = 0.02
# Factor and constant added, for cells with and without a gauge within
# GAUGE_RADIUS_KM, chosen from the leave-one-out residuals `main` prints.
MARGIN_CORRECTED = (1.15, 0.1)
MARGIN_UNCORRECTED = (1.33, 0.0)

# TICON-3 names that pyTMD spells otherwise.
TICON_NAMES = {
    'mks': 'mks2',
    'msq': 'msqm',
    'ni2': 'nu2',
    'mi2': 'mu2',
    'lm2': 'lambda2',
    'ep2': 'eps2',
}

# IHM's SRVH: LAT's height on the EGM08-REDNAP geoid (heights above mean
# sea level at Alicante) on a 1' grid over the mainland and the Balearics,
# negative where LAT lies below it. Spain's models on mean sea level are on
# Alicante heights, so its negation is their separation.
SRVH_URL = 'https://ideihm.covam.es/srvh/SRVH25_LATO_PeninsulaBaleares_EPSG_4326.asc'
SRVH_BOUNDS = (-9.5083, 34.9917, 4.5083, 44.0083)
SRVH_ATTRIBUTION = (
    'SRVH IHM 2025 CC BY 4.0 ideihm.covam.es: Superficie de Referencia Vertical Hidrográfica, Instituto '
    'Hidrográfico de la Marina, https://ideihm.covam.es/srvh (https://creativecommons.org/licenses/by/4.0/); '
    'modified: LAT below the EGM08-REDNAP geoid, extended a few cells to the coast'
)
# SRVH's sea cells stop short of some harbours and river mouths.
SRVH_COAST_FILL_CELLS = 3

# The separation's grid over a region: as fine as BathyElli's, whose points
# lie a few kilometres apart along the coast.
STEP = 0.01
REGION_MARGIN_DEG = 0.1


# ------------------------------------------------------------------ the surface


def unit_vectors(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.c_[np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)] * EARTH_KM


def lowest_tide(harmonics, names):
    """The lowest tide predicted hourly over YEARS, per row of
    [real..., imaginary...] harmonics in the harmonics' unit."""
    import pyTMD.constituents

    mjd = START_MJD + np.arange(HOURS) / 24.0
    pu, pf, g = pyTMD.constituents.arguments(mjd, names, corrections='FES')
    theta = np.radians(g) + pu
    arguments = np.vstack([(pf * np.cos(theta)).T, (-pf * np.sin(theta)).T]).astype(np.float32)
    lowest = np.empty(len(harmonics), np.float32)
    for k in range(0, len(harmonics), CHUNK):
        lowest[k : k + CHUNK] = (harmonics[k : k + CHUNK] @ arguments).min(axis=1)
    return lowest


def eot20(directory):
    """EOT20's LAT below mean sea level in metres on its grid (lon 0 to 360),
    NaN on land."""
    import xarray

    names, real, imaginary = [], [], []
    lon = lat = None
    for path in sorted(Path(directory).glob('*_ocean_eot20.nc')):
        name = path.name.split('_')[0].lower()
        if name in LEFT_OUT:
            continue
        with xarray.open_dataset(path) as ds:
            amplitude = ds['amplitude'].values.astype(np.float64)  # cm
            phase = np.radians(ds['phase'].values.astype(np.float64))
            lon, lat = ds['lon'].values, ds['lat'].values
        names.append(name)
        real.append(amplitude * np.cos(phase))
        imaginary.append(-amplitude * np.sin(phase))
    real, imaginary = np.stack(real), np.stack(imaginary)
    if np.isclose(lon[-1] - lon[0], 360.0):
        lon, real, imaginary = lon[:-1], real[..., :-1], imaginary[..., :-1]
    real = real.reshape(len(names), -1).T
    imaginary = imaginary.reshape(len(names), -1).T
    sea = np.all(np.isfinite(real) & np.isfinite(imaginary), axis=1)
    sea &= np.any(real != 0, axis=1) | np.any(imaginary != 0, axis=1)
    print(f'EOT20: {len(names)} constituents, {sea.sum()} sea cells', flush=True)
    harmonics = np.hstack([real[sea], imaginary[sea]]).astype(np.float32)
    grid = np.full(len(lat) * len(lon), np.nan)
    grid[sea] = np.maximum(-lowest_tide(harmonics, names), 0) / 100.0
    grid = grid.reshape(len(lat), len(lon))
    grid[grid > MAX_SEPARATION_M] = np.nan
    return lon, lat, grid


def gauges(path):
    """TICON-3's coastal gauges: their latitudes, longitudes and LAT below
    mean sea level in metres."""
    import pyTMD.constituents

    rows = collections.defaultdict(dict)
    kind = {}
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            fields = line.rstrip('\n').split('\t')
            if len(fields) < 14 or not fields[3] or not fields[4]:
                continue
            key = (float(fields[0]), float(fields[1]))
            name = fields[2].strip().lower()
            rows[key][TICON_NAMES.get(name, name)] = (float(fields[3]), float(fields[4]))
            kind[key] = fields[13].strip()
    keys = [key for key in rows if kind[key] == 'Coastal']
    names = []
    for name in sorted({name for key in keys for name in rows[key]} - LEFT_OUT):
        try:
            pyTMD.constituents.arguments(np.array([START_MJD]), [name], corrections='FES')
            names.append(name)
        except ValueError:
            print(f'TICON-3: {name} left out, unknown to pyTMD', flush=True)
    harmonics = np.zeros((len(keys), 2 * len(names)), np.float32)
    for row, key in enumerate(keys):
        for i, name in enumerate(names):
            amplitude, phase = rows[key].get(name, (0.0, 0.0))
            harmonics[row, i] = amplitude * math.cos(math.radians(phase))
            harmonics[row, len(names) + i] = -amplitude * math.sin(math.radians(phase))
    print(f'TICON-3: {len(keys)} coastal gauges, {len(names)} constituents', flush=True)
    points = np.array(keys)
    return points[:, 0], points[:, 1], -lowest_tide(harmonics, names) / 100.0


def sample(lon, lat, grid, qlat, qlon):
    """Bilinear over the sea corners of each point's cell, else the nearest
    sea cell within two; NaN beyond."""
    ni, nj = len(lon), len(lat)
    x = ((qlon - lon[0]) % 360) / (lon[1] - lon[0])
    y = (qlat - lat[0]) / (lat[1] - lat[0])
    out = np.full(len(qlat), np.nan)
    for k in range(len(qlat)):
        i0, j0 = math.floor(x[k]), math.floor(y[k])
        wx, wy = x[k] - i0, y[k] - j0
        total = weights = 0.0
        corners = ((0, 0, (1 - wx) * (1 - wy)), (1, 0, wx * (1 - wy)), (0, 1, (1 - wx) * wy), (1, 1, wx * wy))
        for a, b, weight in corners:
            if 0 <= j0 + b < nj:
                value = grid[j0 + b, (i0 + a) % ni]
                if not np.isnan(value):
                    total += value * weight
                    weights += weight
        if weights > 0:
            out[k] = total / weights
            continue
        for reach in (1, 2):
            best, best_distance = np.nan, np.inf
            for b in range(-reach, reach + 2):
                for a in range(-reach, reach + 2):
                    if 0 <= j0 + b < nj:
                        value = grid[j0 + b, (i0 + a) % ni]
                        distance = (i0 + a - x[k]) ** 2 + (j0 + b - y[k]) ** 2
                        if not np.isnan(value) and distance < best_distance:
                            best, best_distance = value, distance
            if not np.isnan(best):
                out[k] = best
                break
    return out


def idw_log_ratio(tree, ratios, points, skip_self=False):
    """The inverse-distance mean of the gauges' log ratios within
    GAUGE_RADIUS_KM of each point, NaN where none is; with `skip_self` the
    points are the gauges and each leaves itself out."""
    extra = 1 if skip_self else 0
    distance, index = tree.query(points, k=GAUGE_NEIGHBOURS + extra, distance_upper_bound=GAUGE_RADIUS_KM)
    distance, index = distance[:, extra:], index[:, extra:]
    valid = np.isfinite(distance)
    weight = np.where(valid, 1.0 / np.maximum(distance, MIN_DISTANCE_KM) ** 2, 0.0)
    log_ratio = np.where(valid, np.log(ratios[np.minimum(index, len(ratios) - 1)]), 0.0)
    total = weight.sum(axis=1)
    with np.errstate(invalid='ignore', divide='ignore'):
        return np.where(total > 0, (weight * log_ratio).sum(axis=1) / total, np.nan)


def with_margin(values, corrected):
    """Separations enlarged by the margin, so a depth moved by them reads
    shallower rather than deeper than on the gauges' LAT."""
    factor = np.where(corrected, MARGIN_CORRECTED[0], MARGIN_UNCORRECTED[0])
    added = np.where(corrected, MARGIN_CORRECTED[1], MARGIN_UNCORRECTED[1])
    return values * factor + added


def report(label, values, truth):
    under = truth - values
    print(
        f'{label:22s} too small by over 0.1 m at {np.mean(under > 0.1) * 100:4.1f} %, '
        f'over 0.3 m at {np.mean(under > 0.3) * 100:4.1f} % of {len(truth)} gauges; '
        f'too large by {np.mean(np.maximum(-under, 0)):.2f} m on average',
        flush=True,
    )


def corrected(lon, lat, grid, ticon):
    """The grid scaled to the gauges near each cell, with the margin."""
    from scipy.spatial import cKDTree

    glat, glon, truth = ticon
    model = sample(lon, lat, grid, glat, glon)
    ok = np.isfinite(model) & (model > MIN_GAUGE_LAT_M) & (truth > MIN_GAUGE_LAT_M)
    glat, glon, truth, model = glat[ok], glon[ok], truth[ok], model[ok]
    ratios = np.clip(truth / model, *RATIO_CLIP)
    points = unit_vectors(glat, glon)
    tree = cKDTree(points)
    log_ratio = idw_log_ratio(tree, ratios, points, skip_self=True)
    near = np.isfinite(log_ratio)
    predicted = model * np.exp(np.where(near, log_ratio, 0.0))
    report('EOT20 alone', model, truth)
    report('scaled to the gauges', predicted, truth)
    report('scaled, with margin', with_margin(predicted, near), truth)

    rows, cols = np.nonzero(np.isfinite(grid))
    log_ratio = idw_log_ratio(tree, ratios, unit_vectors(lat[rows], lon[cols]))
    near = np.isfinite(log_ratio)
    out = np.full_like(grid, np.nan)
    out[rows, cols] = with_margin(grid[rows, cols] * np.exp(np.where(near, log_ratio, 0.0)), near)
    print(f'EOT20: {near.mean() * 100:.0f} % of sea cells within {GAUGE_RADIUS_KM:.0f} km of a gauge', flush=True)
    return out


def coast_filled(grid, cells=COAST_FILL_CELLS):
    """Land cells within `cells` of the sea take the nearest sea cell's
    value, across the antimeridian too."""
    reach = range(-cells, cells + 1)
    offsets = sorted(
        ((dy, dx) for dy in reach for dx in reach if 0 < dy * dy + dx * dx <= cells * cells),
        key=lambda offset: offset[0] ** 2 + offset[1] ** 2,
    )
    filled = grid.copy()
    for dy, dx in offsets:
        shifted = np.roll(grid, (-dy, -dx), axis=(0, 1))
        # Rows do not wrap over the poles.
        if dy > 0:
            shifted[-dy:] = np.nan
        elif dy < 0:
            shifted[:-dy] = np.nan
        empty = np.isnan(filled)
        filled[empty] = shifted[empty]
    return filled


def write_surface(lon, lat, grid, path):
    """The grid on -180 to 180 degrees, rounded up to the centimetre."""
    shift = int(np.searchsorted(lon, 180.0))
    grid = np.roll(grid, -shift, axis=1)[::-1]
    step = float(lon[1] - lon[0])
    values = np.where(np.isfinite(grid), np.ceil(np.round(grid / CENTIMETRE, 6)) * CENTIMETRE, NODATA)
    out = gdal.GetDriverByName('GTiff').Create(
        path + '.part', grid.shape[1], grid.shape[0], 1, gdal.GDT_Float32, ['COMPRESS=DEFLATE', 'PREDICTOR=3']
    )
    out.SetGeoTransform((-180.0 - step / 2, step, 0.0, float(lat[-1]) + step / 2, 0.0, -step))
    out.SetProjection(lat_model.wgs84())
    band = out.GetRasterBand(1)
    band.SetNoDataValue(NODATA)
    band.WriteArray(values.astype('float32'))
    out = None
    os.replace(path + '.part', path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--eot20', required=True, help="EOT20's ocean_tides directory")
    parser.add_argument('--ticon', required=True, help='TICON_3.txt')
    parser.add_argument('out')
    args = parser.parse_args()
    lon, lat, grid = eot20(args.eot20)
    grid = coast_filled(corrected(lon, lat, grid, gauges(args.ticon)))
    write_surface(lon, lat, grid, args.out)
    print(f'-> {args.out}', flush=True)


# ------------------------------------------------------------------ a region's separation


def france(tmp):
    """BathyElli's NM above ZH on its grid over mainland France and Corsica."""
    heights = {}
    for level in ('NM', 'ZH'):
        path = os.path.join(tmp, f'bathyelli-{level}.tif')
        litto3d.grid_points(litto3d.bathyelli(level, tmp), path)
        heights[level] = path
    nm = gdal.Open(heights['NM']).ReadAsArray()
    zh = gdal.Open(heights['ZH']).ReadAsArray()
    defined = (nm != litto3d.SURFACE_NODATA) & (zh != litto3d.SURFACE_NODATA)
    sep = np.where(defined, np.maximum(nm - zh, lat_model.MIN_SEPARATION_M), NODATA).astype('float32')
    path = os.path.join(tmp, 'bathyelli-separation.tif')
    litto3d.write_like(sep, heights['NM'], path)
    return path


def spain(asc, tmp):
    """SRVH's mean sea level at Alicante above LAT, on its grid."""
    ds = gdal.Open(asc)
    band = ds.GetRasterBand(1)
    lato = band.ReadAsArray().astype('float64')
    lato[lato == band.GetNoDataValue()] = np.nan
    pad = SRVH_COAST_FILL_CELLS
    # Padded so the fill does not wrap from one edge of the grid to the other.
    sep = coast_filled(np.pad(-lato, pad, constant_values=np.nan), cells=pad)[pad:-pad, pad:-pad]
    sep = np.where(np.isfinite(sep), np.maximum(sep, lat_model.MIN_SEPARATION_M), NODATA)
    path = os.path.join(tmp, 'srvh-separation.tif')
    out = gdal.GetDriverByName('GTiff').Create(path + '.part', ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Float32)
    out.SetGeoTransform(ds.GetGeoTransform())
    out.SetProjection(lat_model.wgs84())
    band = out.GetRasterBand(1)
    band.SetNoDataValue(NODATA)
    band.WriteArray(sep.astype('float32'))
    out = None
    os.replace(path + '.part', path)
    return path


def on_grid(path, bounds, width, height):
    ds = gdal.Warp(
        '',
        path,
        format='MEM',
        dstSRS='EPSG:4326',
        outputBounds=bounds,
        width=width,
        height=height,
        resampleAlg='bilinear',
        dstNodata=NODATA,
    )
    return ds.GetRasterBand(1).ReadAsArray()


def separation(surface_path, bounds, path, nationals=()):
    """Writes mean sea level above LAT over `bounds` and a margin, on
    STEP, to `path`: the first national surface (GeoTIFFs of the same
    quantity) that has a value, the released surface elsewhere."""
    w, s, e, n = (
        math.floor((bounds[0] - REGION_MARGIN_DEG) / STEP) * STEP,
        math.floor((bounds[1] - REGION_MARGIN_DEG) / STEP) * STEP,
        math.ceil((bounds[2] + REGION_MARGIN_DEG) / STEP) * STEP,
        math.ceil((bounds[3] + REGION_MARGIN_DEG) / STEP) * STEP,
    )
    width, height = round((e - w) / STEP), round((n - s) / STEP)
    sep = on_grid(surface_path, (w, s, e, n), width, height)
    for national in reversed(nationals):
        own = on_grid(national, (w, s, e, n), width, height)
        sep = np.where(own != NODATA, own, sep)
    out = gdal.GetDriverByName('GTiff').Create(path + '.part', width, height, 1, gdal.GDT_Float32)
    out.SetGeoTransform((w, STEP, 0.0, n, 0.0, -STEP))
    out.SetProjection(lat_model.wgs84())
    band = out.GetRasterBand(1)
    band.SetNoDataValue(NODATA)
    band.WriteArray(sep.astype('float32'))
    out = None
    os.replace(path + '.part', path)


if __name__ == '__main__':
    main()
