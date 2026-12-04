"""Digital Earth Pacific's satellite-derived bathymetry, cut into 1-degree squares.

The Pacific Community (SPC) publishes Sentinel-2 bathymetry at 10 m for its
member countries and territories (CC BY 4.0) as cloud-optimised GeoTIFFs,
one per tile of its own grid (EPSG:3832), listed in a STAC catalogue. This
module finds the tiles reaching a bounding box and writes the same squares
odc.aca_depth writes for the Allen Coral Atlas: on the chart grid, each cell
the shoalest depth inside it in whole metres (1-255, 0 for no data).

Depths round down, so a cell never reads deeper than the tile; heights at or
above the surface read 1 m, the shallowest depth a square holds.

Usage: python3 -m odc.dep_depth <out dir> <minlon> <minlat> <maxlon> <maxlat>
"""

import math
import os
import shutil
import sys
import tempfile
import urllib.parse

import numpy as np
from osgeo import gdal, osr

from odc import aca_depth, shom
from odc.grid import GRID_STEP

gdal.UseExceptions()

STAC = 'https://stac.digitalearthpacific.org'
COLLECTION = 'dep_s2_sdb'
ASSET = 'depth'
PAGE = 100
DESCRIPTION = (
    'Digital Earth Pacific satellite-derived bathymetry (Pacific Community, CC BY 4.0), '
    'shoalest depth per chart cell in metres. NOT FOR NAVIGATION.'
)
CELLS = aca_depth.CELLS_PER_DEGREE
_srs = osr.SpatialReference()
_srs.ImportFromEPSG(4326)
WGS84 = _srs.ExportToWkt()


def search(bbox):
    """{tile: (bbox, href)} of the catalogue's tiles reaching bbox, the most
    recent period of each tile."""
    query = urllib.parse.urlencode({'collections': COLLECTION, 'bbox': ','.join(map(str, bbox)), 'limit': PAGE})
    url = f'{STAC}/search?{query}'
    latest = {}
    while url:
        page = shom.get_json(url)
        for item in page.get('features', []):
            asset = item.get('assets', {}).get(ASSET)
            if not asset:
                continue
            props = item['properties']
            tile = tuple(props['proj:bbox'])
            period = props.get('end_datetime') or props['datetime']
            if tile not in latest or period > latest[tile][0]:
                latest[tile] = (period, item['bbox'], asset['href'])
        url = next((link['href'] for link in page.get('links', []) if link.get('rel') == 'next'), None)
    return {tile: (box, href) for tile, (_, box, href) in sorted(latest.items())}


def to_metres(height):
    """Heights (m, up positive, NaN for no data) as square depths."""
    depth = np.floor(-np.nan_to_num(height, nan=1.0))
    return np.where(np.isnan(height), aca_depth.NODATA, np.clip(depth, 1, 255)).astype(np.uint8)


def squares_of(box):
    west, south, east, north = box
    return [
        (s, w) for s in range(math.floor(south), math.ceil(north)) for w in range(math.floor(west), math.ceil(east))
    ]


def square_depths(path, south, west):
    """The tile's cells in one square, in metres: the shoalest 10 m pixel
    in each chart cell, as the height's maximum."""
    cells = gdal.Warp(
        '',
        path,
        format='MEM',
        dstSRS='EPSG:4326',
        outputBounds=[west, south, west + 1, south + 1],
        width=CELLS,
        height=CELLS,
        resampleAlg='max',
        srcNodata=float('nan'),
        dstNodata=float('nan'),
        outputType=gdal.GDT_Float32,
    )
    return to_metres(cells.GetRasterBand(1).ReadAsArray())


def cut(tiles, out_dir, fetch):
    """Writes the squares the tiles reach into out_dir, which they replace
    whole. fetch(href, path) saves a tile. Where tiles overlap, the
    shoaler depth wins. No square changes until every tile is read."""
    os.makedirs(out_dir, exist_ok=True)
    staging = tempfile.mkdtemp(prefix='.run-', dir=out_dir)
    try:
        squares = set()
        for box, href in tiles.values():
            path = os.path.join(staging, 'tile.tif')
            fetch(href, path)
            for south, west in squares_of(box):
                data = square_depths(path, south, west)
                if not data.any():
                    continue
                name = aca_depth.square_name(south, west)
                staged = os.path.join(staging, name)
                if name in squares:
                    kept = aca_depth.read_square(staged)
                    shoaler = (kept != aca_depth.NODATA) & ((data == aca_depth.NODATA) | (kept < data))
                    data = np.where(shoaler, kept, data)
                squares.add(name)
                write_square(staged, data, south, west)
            os.remove(path)
        for stale in set(os.listdir(out_dir)) - squares - {os.path.basename(staging)}:
            # A run killed midway leaves its staging directory behind.
            stale = os.path.join(out_dir, stale)
            if os.path.isdir(stale):
                shutil.rmtree(stale)
            else:
                os.remove(stale)
        for name in squares:
            os.replace(os.path.join(staging, name), os.path.join(out_dir, name))
        return sorted(squares)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def write_square(path, data, south, west):
    out = gdal.GetDriverByName('MEM').Create('', CELLS, CELLS, 1, gdal.GDT_Byte)
    out.SetGeoTransform((west, GRID_STEP, 0.0, south + 1, 0.0, -GRID_STEP))
    out.SetProjection(WGS84)
    out.GetRasterBand(1).WriteArray(data)
    out.GetRasterBand(1).SetNoDataValue(aca_depth.NODATA)
    out.SetMetadataItem('TIFFTAG_IMAGEDESCRIPTION', DESCRIPTION)
    gdal.Translate(path + '.part', out, format='GTiff', creationOptions=aca_depth.CREATION)
    os.replace(path + '.part', path)


def main():
    from odc.sources import save_url

    out_dir, *bbox = sys.argv[1:]
    for name in cut(search([float(v) for v in bbox]), out_dir, save_url):
        print(name, flush=True)


if __name__ == '__main__':
    main()
