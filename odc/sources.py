"""Download a region's chart inputs other than the surveys (see odc.mirror):

  wfs/<namespace>__<layer>.json   Shom WFS S-57 objects (Licence Ouverte 2.0)
  dem/*.asc                       Shom bathymetric DEMs of the region's coasts, if any; one on mean
                                  sea level (`"msl": true`) moved to chart datum (odc.msl_lat)
  dem/emodnet_*.tif               EMODnet Bathymetry DTM over the region (CC BY 4.0), if asked for
  dem/emodnethr_*.tif             EMODnet Bathymetry high-resolution DTMs the region lists, on top
                                  of every other model, the later in the list on top, if asked for
  dem/ddm_*.tif                   Denmark's Depth Model on LAT, EMODnet beyond it (odc.lat_model), if asked for
  dem/vaklodingen_*.tif           Rijkswaterstaat's Dutch coastal bathymetry on LAT, EMODnet beyond it
                                  (odc.lat_model), if asked for
  dem/bsh_*.tif                   BSH's German North Sea and Baltic seabed model on LAT, on top of
                                  what the region's earlier models wrote, EMODnet where there are
                                  none (odc.lat_model), if asked for
  dem/wsv_*.tif                   WSV's estuary models (DGM-W) on LAT, no data beyond them, over
                                  the region's earlier models in the mosaic (odc.lat_model), if asked for
  dem/kartverket_*.tif            Kartverket's Norwegian seabed model on sjøkartnull, EMODnet
                                  beyond it (odc.lat_model), if asked for
  dem/infomar_*.tif               INFOMAR's Irish bathymetry on LAT (CC BY 4.0), on the chart grid
                                  or a coarser one, if asked for
  dem/nonna_*.tif                 CHS's NONNA-100 and NONNA-10 models of Canadian waters on chart
                                  datum (CHS NONNA Licence), no data beyond them, if asked for
  dem/mapa_*.tif                  MAPA's 5 m shelf contours of Spain (CC BY 4.0) moved from mean sea
                                  level to LAT (odc.msl_lat), the water between two contours
                                  interpolated, no data beyond them, if asked for
  dem/icgc_*.tif                  ICGC's Catalan coastal topobathymetric model moved from mean sea
                                  level to LAT (odc.msl_lat), no data beyond it, if asked for
  dem/rion_*.tif                  the University of Patras' 5 m multibeam model of the Rion-Antirion
                                  strait (CC BY 4.0) moved from mean sea level to LAT (odc.msl_lat),
                                  no data beyond it, if asked for
  dem/ih_*.tif                    the Instituto Hidrográfico's 25 m model of the Tagus estuary on
                                  Zero Hidrográfico (CC BY 4.0), no data beyond it, under the
                                  EMODnet high-resolution DTMs, if asked for
  dem/vanern_*.tif                Lake Vänern's depths below its mean level, digitised from SMHI's
                                  1977 depth map (CC BY 4.0), no data beyond the lake, if asked for
  dem/ausseabed_*.tif             Geoscience Australia's AusBathyTopo models and NSW's 5 m model
                                  on LAT (CC BY 4.0, CC BY 3.0 AU), no data beyond them nor in deep
                                  water (odc.lat_model), if asked for
  chart/<band>__<CLASS>__<layer>.json   LINZ's New Zealand chart objects (CC BY 4.0), one file
                                  per LDS layer, band 0 the smallest scale (odc.chart), and
                                  Traficom's Finnish depths and the FTIA's swept fairway areas
                                  (DRGARE, TWRTPT), navigation and leading lines (RECTRC, NAVLNE),
                                  restriction areas (RESARE), bridges and locks (BRIDGE, LOKBSN)
                                  and aids to navigation (odc.ftia), one file per class, layer and
                                  square, and Traficom's routeing measures (TSSLPT, DWRTPT, …) for
                                  `traficom-routeing`, if asked for
  dataset-dates.json              when datasets whose attribution names that date were obtained
  ihm-lights.geojsonseq           IHM's List of Lights as S-57 LIGHTS, one per sector (CC BY 4.0,
                                  odc.ihm_lights), if asked for
  ihm-cables.geojsonseq           IHM's ENC submarine cables and cable areas with each band's ENC
                                  cells (CC BY 4.0, odc.ihm_cables), if asked for
  ihm-exercise-areas.geojsonseq   the Spanish Navy's exercise areas from IHM's carta OF as S-57
                                  MIPARE and DMPGRD (CC BY 4.0, odc.ihm_exercise_areas), if asked for
  his.geojsonseq                  the Estonian Transport Administration's rocks, wrecks and
                                  obstructions as S-57 points (odc.vta_his), if asked for
  navigator.geojsonseq            ProtectedSeas Navigator's areas closed to anchoring, entry,
                                  transit or stopping as RESARE (CC BY 4.0, odc.navigator), if asked for
  navigator-sites.geojsonseq      every Navigator protected area with its regulations, for S-122 (odc.s122)
  osm.geojsonseq                  OSM features the chart uses, buildings only near the sea (ODbL)
  human-activities/<layer>.json   EMODnet Human Activities wind farms, platforms, cables, pipelines,
                                  military areas, munitions and UKHO wrecks (CC BY 4.0), if asked for
  seamarks.geojsonseq             OSM seamark:* objects (OpenSeaMap tagging), if asked for (ODbL)
  water.geojsonseq                OSM water areas: harbours, canals, rivers, lakes (ODbL)
  land.gpkg                       OSM land polygons (osmdata.openstreetmap.de, ODbL)
  relief/*.tif                    Copernicus DEM GLO-30 land tiles
  etopo/*.tif                     NOAA NCEI ETOPO 2022 15 arc-second tiles, for deep water
  nc/reefs.geojson, nc/structures.geojson   Gouvernement de la Nouvelle-Calédonie (Licence Ouverte)
  aca/reefs_*.geojsonseq          Allen Coral Atlas reef geomorphology (CC BY 4.0), per 1-degree square
  aca-benthic/benthic_*.geojsonseq   Allen Coral Atlas bottom types (CC BY 4.0) in the same squares,
                                  if asked for (odc.seabed)
  aca-depth/depth_*.tif           Allen Coral Atlas satellite-derived bathymetry (CC BY 4.0), the
                                  1-degree squares the aca-depth release has (odc.aca_depth)
  seagrass.geojsonseq             EMODnet Seabed Habitats' seagrass meadows of European waters
                                  (CC BY 4.0), if asked for (odc.seagrass)
  dep-depth/depth_*.tif           Digital Earth Pacific satellite-derived bathymetry (Pacific Community,
                                  CC BY 4.0) in the same squares, if asked for (odc.dep_depth)

Usage: python3 -m odc.sources <region.json> <out dir> [source ...]
"""

import datetime
import functools
import glob
import hashlib
import http.client
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import zipfile
import zlib

import numpy as np
from osgeo import gdal, ogr, osr

from odc import (
    aca_depth,
    attribution,
    build_unit,
    caib_posidonia,
    canada_aquaculture,
    chart,
    dep_depth,
    ftia,
    gbrmpa,
    heritage_wrecks,
    human_activities,
    ihm_cables,
    ihm_exercise_areas,
    ihm_lights,
    input_mirror,
    lat_model,
    litto3d,
    msl_lat,
    navigator,
    osm,
    rws_fis,
    seabed,
    seagrass,
    seamarks,
    shom,
    tasmania_aquaculture,
    vta_his,
)
from odc.grid import GRID_STEP, units_in

gdal.UseExceptions()

WFS_NAMESPACES = (
    'BALISAGE_BDD_WFS',
    'EPAVES_BDD_WFS',
    'CABLES_BDD_WFS',
    'INFORMATIONS_PORTUAIRES_BDD_WFS',
    'REGLEMENTATION_NAVIGATION_BDD_WFS',
    'TOPONYMIE_BDD_WFS',
)
WFS_PAGE = 5000
# LINZ Data Service: the WFS takes the account's key as a header, which keeps
# it out of URLs and logs.
LINZ_WFS = 'https://data.linz.govt.nz/services/wfs'
LINZ_ATTEMPTS = 3
LINZ_RETRY_WAIT_S = 60
LINZ_REASON_BYTES = 2000
LINZ_KEY_ENV = 'LINZ_API_KEY'
# Traficom's chart depths of Finnish waters, sea and lakes, used with
# Traficom's permission (attribution in the region files).
CHART_SOURCES = {'linz-hydro', 'traficom-depths', 'ftia-fairways'}
# Traficom's routeing measures, on the same restricted service as its
# depths, whose licence there counts route planning as navigation. No
# region lists `traficom-routeing` until Traficom confirms they may be
# published as the depths are (LICENSE-DATA.md); the layers named with
# Traficom's misspelling `Seaparation` repeat these.
TRAFICOM_ROUTEING_LAYERS = (
    ('TrafficSeparationSchemeLanePart_A', 'TSSLPT'),
    ('TrafficSeparationZone_A', 'TSEZNE'),
    ('TrafficSeparationLine_L', 'TSELNE'),
    ('TrafficSeparationSchemeBoundary_L', 'TSSBND'),
    ('PrecautionaryArea_A', 'PRCARE'),
    ('DeepWaterRoutePart_A', 'DWRTPT'),
    ('TwoWayRoutePart_A', 'TWRTPT'),
)
TRAFICOM_ROUTEING_ATTRIBUTES = {'ORIENT': float, 'TRAFIC': int, 'CATTSS': int, 'DRVAL1': float, 'DRVAL2': float}
TRAFICOM_WFS = 'https://julkinen.traficom.fi/inspirepalvelu/rajoitettu/wfs'
TRAFICOM_LAYERS = (
    ('DepthArea_A', 'DEPARE'),
    ('DredgedArea_A', 'DRGARE'),
    ('DepthContour_L', 'DEPCNT'),
    ('Sounding_P', 'SOUNDG'),
    ('UnsurveyedArea_A', 'UNSARE'),
)
# One scale for all of it, shown from the first zoom like LINZ's smallest bands.
CHART_SQUARE_BAND = 1
TRAFICOM_PAGE = 5000
# The Finnish Transport Infrastructure Agency's fairway areas (CC BY 4.0),
# each swept clear to a depth: dredged areas at that depth, which Traficom's
# depth areas give way to (odc.chart), so every S-57 reader takes the
# guaranteed depth rather than the band around the channel; navigation
# areas also as two-way route parts, as Finnish ENCs draw a channel.
FTIA_WFS = ftia.WFS
FTIA_FAIRWAY_AREAS = 'vesivaylatiedot:vaylaalueet_uusi'
FTIA_PAGE = 5000
FTIA_NAVIGATION_AREA = 1
FTIA_TWO_WAY = 'Kaksisuuntainen liikenne'
TRAFIC_TWO_WAY = 4
FTIA_FAIRWAY_NAME = re.compile(r'^\[\s*\d+\s*:\s*(.*?)\]')
# The attributes the charts use: the layers also carry update times that
# change with every republication and would rebuild every unit.
TRAFICOM_ATTRIBUTES = {'DRVAL1': float, 'DRVAL2': float, 'VALDCO': float, 'QUASOU': str, 'TECSOU': str, 'SORDAT': str}
# A Geofabrik extract with no other mirror fails a whole region's run on one
# dropped connection, so each alternative is tried a few times.
OSM_ATTEMPTS = 3
OSM_RETRY_WAIT_S = 60
LAND_POLYGONS = 'https://osmdata.openstreetmap.de/download/land-polygons-split-4326.zip'
LAND_POLYGONS_SHP = 'land-polygons-split-4326/land_polygons.shp'
COPERNICUS = 'https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif'
ETOPO = (
    'https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/15s/15s_surface_elev_gtif/'
    'ETOPO_2022_v1_15s_{n}_surface.tif'
)
ETOPO_TILE_DEG = 15
# The builder charts buildings up to 12 grid steps (0.0015 deg) from the sea
# (build_unit.BUILDING_NEAR_WATER_CELLS); a coarse mask with a wide margin
# keeps a superset and drops the millions of inland ones a European extract
# carries.
NEAR_SEA_STEP = 0.001
NEAR_SEA_CELLS = 5
# Whole degrees fall on the DTM's 1/16 arc-minute grid, so chunks fit edge to edge.
EMODNET_WCS = (
    'https://ows.emodnet-bathymetry.eu/wcs?service=WCS&version=2.0.1&request=GetCoverage'
    '&coverageId=emodnet__mean&format=image/tiff&subset=Lat({s},{n})&subset=Long({w},{e})'
)
EMODNET_CHUNK_DEG = 2
# The DTM carries land elevations, where a Shom model has no data. Keep
# drying heights (a few metres above chart datum) and drop the rest, or a
# 115 m land cell spilling past the OSM coastline charts as a drying bank.
EMODNET_MAX_HEIGHT_M = 5.0
EMODNET_NODATA = -9999.0
# Where the tide ranges over a few tens of centimetres, a cell the DTM reads
# this shallow or higher is its coastline, not water: it covers ports and
# marinas at 0 to 2 m. Such a cell is charted as depth unknown
# (build_unit.MODEL_HOLE), neither a drying bank nor a source of fill.
EMODNET_MICROTIDAL_SHORE_M = -0.5
# A high-resolution DTM's EMO file, one line per grid cell centre:
# lon;lat;deepest;shoalest;mean;... in metres below its datum (LAT for the
# Instituto Hidrográfico's), negative above it.
EMODNET_HR = 'https://downloads.emodnet-bathymetry.eu/high_resolution/{id}.emo.zip'
# Denmark's Depth Model, 50 m, mean depth: the public share Dataforsyningen's
# dataset 4817 links to, one folder per release (the year).
DDM_SHARE = 'https://ftp.sdfe.dk/main.html?download&weblink=b4324b6389898704fd8ec7484882dbf3'
DDM_FILE = 'ddm_50m.dybde.tiff'
# Mean sea level and LAT above the ellipsoid, the Danish Geodata Agency (CC BY 4.0).
DKMSL = 'https://cdn.proj.org/dk_sdfi_dkmsl_2022.tif'
DKLAT = 'https://cdn.proj.org/dk_sdfi_dklat_2023.tif'
# 1/32 arc-minute, half the EMODnet DTM's step: the model is 50 m.
DDM_GRID = lat_model.Grid(1 / 1920, 2)
# Rijkswaterstaat's coastal and Wadden surveys (vaklodingen), the latest
# measured bed height up to the release year, 20 m, metres above NAP (CC0).
VAKLODINGEN = 'https://downloads.rijkswaterstaatdata.nl/bodemhoogte_20mtr/bodemhoogte_20mtr.tif'
# NAP and LAT above the ellipsoid, NSGI (CC BY 4.0).
NLGEO = 'https://cdn.proj.org/nl_nsgi_nlgeo2018.tif'
NLLAT = 'https://cdn.proj.org/nl_nsgi_nllat2018.tif'
# 1/64 arc-minute (about 29 m by 17 m at 53 degrees) keeps most of the 20 m
# grid; 1-degree chunks keep each in memory small.
VAKLODINGEN_GRID = lat_model.Grid(1 / 3840, 1)
# BSH's seabed models of German waters, metres above NHN in ETRS89 UTM 32,
# one GeoTIFF per sea from its INSPIRE download service (gdi.bsh.de), no data
# outside German waters (CC BY 4.0): the North Sea at 50 m, the Baltic at 10 m
# (550 MB, fetched once per run and read a window at a time). Each file's cell
# edges lie on multiples of its cell size (the Baltic's within a millimetre),
# and each names its own no-data value.
BSH_DGM = {
    'northsea': 'https://gdi.bsh.de/de/data/Digital-Terain-Model-of-the-North-Sea-50-m.tiff',
    'balticsea': 'https://gdi.bsh.de/de/data/Digital-Terain-Model-of-the-Baltic-Sea-10-m.tiff',
}
# Each file's extent.
BSH_SEAS = {
    'northsea': (146900, 5901750, 521900, 6211450),
    'balticsea': (500000, 5929710, 900000, 6150000),
}
BSH_CELL_M = {'northsea': 50, 'balticsea': 10}
# The 10 m model is finer than the grid's 17 m by 29 m cells: each cell takes
# its shoalest sample, so a shoal is not averaged into the water around it.
BSH_RESAMPLE = {'northsea': 'bilinear', 'balticsea': 'max'}
BSH_MARGIN_M = 1000
# BSH's server refuses connections for minutes at a time, so a refusal is
# waited out before the run gives up.
BSH_ATTEMPTS = 4
BSH_RETRY_WAIT_S = 120
# NHN (DHHN2016) above the ellipsoid, BKG (CC BY 4.0). No LAT surface covers
# German waters whole: DKLAT reaches them from 53.8 N, NLLAT the Ems. Both go
# onto DKLAT's 0.01-degree grid, extended south over NLLAT's extent, NLLAT on
# top, and the separation is filled between them and along the East Frisian
# coast from the nearest defined cells.
GCG2016 = 'https://cdn.proj.org/de_bkg_gcg2016.tif'
BSH_LAT_BOUNDS = (1.995, 49.995, 17.005, 59.505)
BSH_LAT_STEP = 0.01
BSH_LAT_NODATA = -32768.0
# As fine as the vaklodingen's grid, so a chunk replacing theirs loses none of it.
BSH_GRID = lat_model.Grid(1 / 3840, 1)
# WSV's models of the estuaries (DGM-W), 1 to 5 m, metres above NHN in
# ETRS89 UTM 32 (GeoNutzV), oldest first so the later lie on top. Up a tidal
# river chart datum is set in steps of its own rather than at LAT, which the
# LAT surfaces do not give: each model is kept (`keep`, UTM 32 metres) to the
# estuary seaward of Emden, Bremerhaven and Cuxhaven, where they do.
WSV_ARCHIVE = 'https://www.kuestendaten.de/media/zdm/portaltide{river}/Allgemeine_Informationen/Archiv/GIS/'
WSV_MODELS = (
    {
        'url': WSV_ARCHIVE.format(river='ems') + 'DGM-W_Aussen-und_Unterems_2015_5x5m_Geotiff_ETRS89.zip',
        'member': 'DGM-W_2015_Ems_5x5m.tif',
        'keep': (326000, 5909000, 420000, 5965000),
    },
    {
        'url': WSV_ARCHIVE.format(river='weser') + 'DGM-W_Jade_2018/DGM-W_2018_Jade_5x5m.zip',
        'member': 'DGM-W_2018_Jade_5x5m.tif',
    },
    {
        'url': WSV_ARCHIVE.format(river='weser') + 'DGM-W_2021/DGM-W_2021_Weser_Nordsee_2x2m_GeoTiff.zip',
        'member': 'DGM-W_Weser_2021_2x2m.tif',
        'keep': (440000, 5930000, 510000, 5982000),
    },
    *(
        {
            'url': WSV_ARCHIVE.format(river='elbe')
            + f'DGM-W_Aussenelbe_2024_1x1m/Geotiff/DGM-W_2024_Aussenelbe_1x1m_Teil{part}.tif',
            'keep': (440000, 5940000, 484000, 6000000),
        }
        for part in (1, 2, 3)
    ),
)
WSV_SRS = 'EPSG:25832'
WSV_GRID = lat_model.Grid(GRID_STEP, 1)
# Kartverket's seabed terrain model, 50 m, metres above sjøkartnull in UTM 33,
# 0 where it has no data (CC BY 4.0). Sjøkartnull, the datum of Norway's
# charts and tide tables, is LAT except from the Swedish border to Utsira
# (0.2 m below LAT) and in the Oslofjord north of Drøbaksundet (0.3 m below);
# the depths stay on it, so they read as Norway's own charts do and never
# deeper than on LAT.
KARTVERKET_WCS = (
    'https://wms.geonorge.no/skwms1/wms.dtm2?service=WCS&version=2.0.1&request=GetCoverage'
    '&coverageId=bathymetry50m&format=image/tiff&subset=x({w},{e})&subset=y({s},{n})'
)
KARTVERKET_CELL_M = 50
# The coverage's cell edges, so a request returns its own cells unresampled.
KARTVERKET_CELL_EDGE_M = 25
# Bilinear warping onto the chunk reads a cell or two past its edge.
KARTVERKET_MARGIN_M = 1000
KARTVERKET_GRID = lat_model.Grid(1 / 1920, 2)
# ICGC's topobathymetric model of the Catalan coast, 1 m, one Cloud Optimized
# GeoTIFF in ETRS89 UTM 31N, heights above mean sea level at Alicante, the
# datum of Spain's levelling, negative under water (CC BY 4.0), moved to LAT
# by odc.msl_lat. ICGC's server refuses
# GitHub's runners, so the file is mirrored, cut into parts under GitHub's
# 2 GiB asset limit, in this repository's release ICGC_RELEASE.
ICGC_FILE = 'batimetria-v2r1-elevacions-2021-2025.tif'
ICGC_RELEASE = 'icgc'
ICGC_BOUNDS = (0.513995, 40.406269, 3.335166, 42.440739)
# The chart grid, so a channel a few cells wide survives.
ICGC_GRID = lat_model.Grid(GRID_STEP, 1)
# The University of Patras' multibeam survey of the Rion-Antirion strait,
# the sills between the Gulfs of Patras and Corinth, May 2019: a 5 m grid of
# whole metres, negative under water, on mean sea level from Patras' tide
# curves (Christodoulou et al. 2021, PANGAEA, CC BY 4.0), moved to LAT by
# odc.msl_lat.
RION_URL = 'https://download.pangaea.de/dataset/938342/files/MBES_Rion_Rubi_2020.tif'
RION_BOUNDS = (21.714811, 38.249066, 21.8922, 38.37427)
RION_GRID = lat_model.Grid(GRID_STEP, 1)
# The Instituto Hidrográfico's bathymetric model of the Tagus estuary up to
# Vila Franca de Xira, IH surveys of 2000 to 2009: a 25 m grid on PT-TM06/
# ETRS89 of heights above Zero Hidrográfico (ZH, Portugal's chart datum and
# that of IH's EMODnet DTMs), negative under water (CC BY 4.0). IH sent it on
# request, as its web service is unreachable; it is mirrored unchanged in
# this repository's release IH_RELEASE.
IH_TEJO_FILE = 'EstuarioTejo.tiff'
IH_RELEASE = 'ih-models'
IH_TEJO_BOUNDS = (-9.3945, 38.6055, -8.8876, 38.9582)
# The grid of IH's EMODnet DTMs, close to the model's own 25 m: on the chart
# grid each cell would be copied into blocks of four.
IH_GRID = lat_model.Grid(1 / 3840, 1)
# Lake Vänern's depths in metres below the lake's mean level, positive down,
# at 25 m on SWEREF 99 TM, digitised from SMHI's scan of the 1977 depth map
# (Svenskt vattenarkiv, object 647666-129906, CC BY 4.0) by colour class and
# interpolated between its 10 m depth classes (ericalnemar/vanern-djup, CC BY
# 4.0), pinned to one commit so a change there is a change here.
VANERN_URL = (
    'https://raw.githubusercontent.com/ericalnemar/vanern-djup/'
    'e89e254ad4b80a61a1104029bf0ca845a9d470fa/data/vanern_djup_25m.tif'
)
VANERN_BOUNDS = (12.2173, 58.3298, 14.0787, 59.4002)
VANERN_GRID = lat_model.Grid(GRID_STEP, 1)
# The lake models: their water is a lake, which OSM's land polygons count as land.
LAKE_MODELS = ('vanern',)
# The Spanish Fisheries Secretariat's bathymetry of the continental shelf
# (Batimetría de la Plataforma Continental, MAPA, CC BY 4.0): 5 m depth
# contours from its multibeam surveys of the mainland and Balearic shelf,
# from 5 or 10 m down to the shelf edge, served by the ministry's OGC API -
# Features. Its contours are heights on mean sea level, moved to LAT by
# odc.msl_lat.
MAPA_ITEMS = (
    'https://wmts.mapama.gob.es/sig-api/ogc/features/v1/collections/pesca:ccmm_batimetria_plataforma/items'
    '?f=application/geo%2Bjson&limit={limit}&startIndex={start}&bbox={w},{s},{e},{n}'
)
MAPA_PAGE = 10000
# About 28 m, finer than the contours' 1:50,000 scale gives anything for.
MAPA_GRID = lat_model.Grid(GRID_STEP * 2, 1)
# Water between two contours at most this many cells apart (about 1 km) is
# interpolated; beyond that the region's coarser model stands.
MAPA_FILL_CELLS = 36
# Depth models of Australian waters, heights above approximate mean sea
# level (AHD for New South Wales), negative under water. Each is an archive,
# the members its dataset needs, the first of them opened, and the extent it
# reaches, so a region fetches only the members of the models it needs.
# Later models lie on top where they overlap.
# Geoscience Australia's AusBathyTopo models: 30 m, one Cloud Optimized
# GeoTIFF per tile in WGS84 (CC BY 4.0, with the Australian Hydrographic
# Office's surveys in them under the same licence).
AUSSEABED = 'https://files.ausseabed.gov.au/survey/'
# New South Wales' bathymetry from its 2018 marine lidar and multibeam
# surveys: 5 m, an ArcInfo grid in a transverse Mercator projection (CC BY
# 3.0 AU). The State's portal turns scripts away, so this repository's
# release nsw-bathymetry holds an unchanged copy of the zip.
NSW_ARCHIVE = (
    'https://github.com/dirkwa/open-data-charts/releases/download/nsw-bathymetry/'
    'bathymetrymosaic_marinelidar_mbes.zip.part-00'
)
NSW_MEMBERS = tuple(
    f'BathymetryMosaic_MarineLidar_MBES/ml_mb_dem0/{name}.adf'
    for name in ('hdr', 'w001001', 'w001001x', 'dblbnd', 'sta', 'prj')
)
# The newer Torres Strait model over the Great Barrier Reef one, and New
# South Wales' 5 m over the Great Barrier Reef's southern tile.
AUSSEABED_MODELS = (
    (
        AUSSEABED + 'Great%20Barrier%20Reef%20Bathymetry%202020%2030m.zip',
        ('Great_Barrier_Reef_A_2020_30m_MSL_cog.tif',),
        (142.0, -17.0, 147.0, -10.0),
    ),
    (
        AUSSEABED + 'Great%20Barrier%20Reef%20Bathymetry%202020%2030m.zip',
        ('Great_Barrier_Reef_B_2020_30m_MSL_cog.tif',),
        (144.0, -23.0, 149.0, -16.0),
    ),
    (
        AUSSEABED + 'Great%20Barrier%20Reef%20Bathymetry%202020%2030m.zip',
        ('Great_Barrier_Reef_C_2020_30m_MSL_cog.tif',),
        (148.0, -24.0, 154.0, -18.0),
    ),
    (
        AUSSEABED + 'Great%20Barrier%20Reef%20Bathymetry%202020%2030m.zip',
        ('Great_Barrier_Reef_D_2020_30m_MSL_cog.tif',),
        (150.0, -29.0, 156.0, -23.0),
    ),
    (
        AUSSEABED + 'North%20Australia%20Bathymetry%202018%2030m.zip',
        ('North_Australia_Bathymetry_A_2018_30m_cog.tif',),
        (121.0, -18.0, 124.0, -8.0),
    ),
    (
        AUSSEABED + 'North%20Australia%20Bathymetry%202018%2030m.zip',
        ('North_Australia_Bathymetry_B_2018_30m_cog.tif',),
        (123.0, -17.0, 127.0, -8.0),
    ),
    (
        AUSSEABED + 'North%20Australia%20Bathymetry%202018%2030m.zip',
        ('North_Australia_Bathymetry_C_2018_30m_cog.tif',),
        (126.0, -16.0, 130.0, -8.0),
    ),
    (
        AUSSEABED + 'North%20Australia%20Bathymetry%202018%2030m.zip',
        ('North_Australia_Bathymetry_D_2018_30m_cog.tif',),
        (129.0, -16.0, 133.0, -8.0),
    ),
    (
        AUSSEABED + 'Bass%20Strait%20Bathymetry%202022%2030m.zip',
        ('Bass_Strait_Bathymetry_2022_30m_Unknown_cog.tif',),
        (143.0, -42.0, 150.0, -37.0),
    ),
    (
        AUSSEABED + 'Australian%20Bathymetry%20Topography%20(Torres%20Strait)%202023%2030m.zip',
        ('Australian_Bathymetry_Topography__Torres_Strait__2023_30m_MSL_cog.tif',),
        (139.0, -13.0, 146.0, -8.0),
    ),
    (NSW_ARCHIVE, NSW_MEMBERS, (150.1, -37.6, 153.8, -28.1)),
)
# AusBathyTopo (Australia) 250m 2026, under the others for regions that ask
# for it: where no finer model reaches, between the coast and deep water.
AUSSEABED_NATIONAL = (
    AUSSEABED + 'AusBathyTopo_Australia_2026_250m.zip',
    ('AusBathyTopo_Australia_2026_250m/AusBathyTopo_Australia_2026_250m_MSL_cog.tif',),
    (92.0, -60.0, 172.0, -8.0),
)
# On the chart grid, so the builder takes the chunks cell for cell and the
# max resampling's one-cell shoals keep their depth.
AUSSEABED_GRID = lat_model.Grid(GRID_STEP, 1)
# The models reach far into the Coral Sea; a chunk with nothing
# shallower is left to ETOPO, so the region's units stay near the coast.
AUSSEABED_DEEP_M = 300.0
# AIMS' Lowest Predicted Tide over 2021 to 2025 from the EOT20 tide model,
# metres below mean sea level on a 1/32-degree grid, NaN over land (CC BY
# 4.0): LAT for Australian waters. Cells along the coast are filled from the
# nearest defined ones within AUSSEABED_SEPARATION_FILL_CELLS.
AUSSEABED_LPT = (
    'https://nextcloud.eatlas.org.au/public.php/dav/files/8CTMtLc6QFaYmqb/out/'
    'AU_AIMS_EOT20-tide-stats_LPT_2021-01-2025-12.tif'
)
AUSSEABED_SEPARATION_FILL_CELLS = 16
ARCGIS_PAGE = 1000
ACA_WFS = 'https://allencoralatlas.org/geoserver/ows?service=WFS&version=2.0.0&request=GetFeature&outputFormat=application/json'
ACA_GEOMORPHIC = 'coral-atlas:geomorphic_data_verbose'
ACA_BENTHIC = 'coral-atlas:benthic_data_verbose'
ACA_PAGE = 5000
CHUNK = 1 << 20
SHORT_READ_WAIT_S = 10


def save_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.part', 'w', encoding='utf-8') as fh:
        json.dump(value, fh, ensure_ascii=False, sort_keys=True)
    os.replace(path + '.part', path)


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b''):
            digest.update(chunk)
    return digest.hexdigest()


def save_url(url, path, timeout=600, tries=3):
    """A connection the server drops mid-body ends the read without an
    error, so the length it announced is checked."""
    for attempt in range(tries):
        with shom.get(url, timeout=timeout) as response, open(path + '.part', 'wb') as fh:
            shutil.copyfileobj(response, fh, CHUNK)
            expected, received = response.headers.get('Content-Length'), fh.tell()
        if expected is None or received == int(expected):
            os.replace(path + '.part', path)
            return
        if attempt == tries - 1:
            raise OSError(f'{url}: {received} of {expected} bytes after {tries} tries')
        print(f'{url}: {received} of {expected} bytes, trying again', flush=True)
        time.sleep(SHORT_READ_WAIT_S * (attempt + 1))


def remote_size(url):
    with shom.get(url, headers={'Range': 'bytes=0-0'}) as response:
        return int(response.headers['Content-Range'].rsplit('/', 1)[1])


class RemoteFile(io.RawIOBase):
    """A file over HTTP, each read one range request: enough for zipfile to read a large archive's directory."""

    def __init__(self, url):
        self.url = url
        self.size = remote_size(url)
        self.position = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        self.position = base + offset
        return self.position

    def readinto(self, buffer):
        end = min(self.position + len(buffer), self.size)
        if end <= self.position:
            return 0
        with shom.get(self.url, headers={'Range': f'bytes={self.position}-{end - 1}'}) as response:
            data = response.read()
        buffer[: len(data)] = data
        self.position += len(data)
        return len(data)


ZIP_LOCAL_HEADER = struct.Struct('<26xHH')


def save_zip_members(url, members, folder):
    """Members of a remote zip under `folder`, each fetched by its own byte
    range in pieces retried on their own, so neither the rest of the archive
    nor a dropped connection costs a download of gigabytes."""
    remote = RemoteFile(url)
    with zipfile.ZipFile(io.BufferedReader(remote, 1 << 16)) as archive:
        infos = [archive.getinfo(member) for member in members]
    root = os.path.realpath(folder)
    for info in infos:
        path = os.path.realpath(os.path.join(root, info.filename))
        if os.path.commonpath([root, path]) != root:
            raise RuntimeError(f'{info.filename} in {url} lies outside the archive')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        remote.seek(info.header_offset)
        name_length, extra_length = ZIP_LOCAL_HEADER.unpack(remote.read(ZIP_LOCAL_HEADER.size))
        packed = path + '.packed'
        start = info.header_offset + ZIP_LOCAL_HEADER.size + name_length + extra_length
        shom.download(url, packed, info.compress_size, offset=start)
        if info.compress_type == zipfile.ZIP_STORED:
            os.replace(packed, path)
            continue
        if info.compress_type != zipfile.ZIP_DEFLATED:
            raise RuntimeError(f'{info.filename} in {url} is compressed with method {info.compress_type}')
        inflate = zlib.decompressobj(-zlib.MAX_WBITS)
        crc = 0
        with open(packed, 'rb') as source, open(path, 'wb') as out:
            for block in iter(lambda: source.read(CHUNK), b''):
                data = inflate.decompress(block)
                crc = zlib.crc32(data, crc)
                out.write(data)
            data = inflate.flush()
            crc = zlib.crc32(data, crc)
            out.write(data)
        os.remove(packed)
        if crc != info.CRC:
            raise OSError(f'{info.filename} in {url} fails its CRC')


def wfs_layers():
    caps = shom.get(f'{shom.WFS}?service=WFS&version=2.0.0&request=GetCapabilities').read().decode('utf-8', 'replace')
    names = re.findall(r'<(?:wfs:)?Name>([^<]+)</(?:wfs:)?Name>', caps)
    return sorted({n for n in names if n.split(':')[0] in WFS_NAMESPACES})


# Shom's WFS pages a layer only in a stated order: its numeric key, named
# pgid in most layers and gid in some.
WFS_SORT_KEYS = ('pgid', 'gid')


def wfs_sort_key(type_name):
    query = urllib.parse.urlencode(
        {'service': 'WFS', 'version': '2.0.0', 'request': 'DescribeFeatureType', 'typeNames': type_name}
    )
    schema = shom.get(f'{shom.WFS}?{query}').read().decode('utf-8', 'replace')
    names = set(re.findall(r'name="([^"]+)"', schema))
    for key in WFS_SORT_KEYS:
        if key in names:
            return key
    raise RuntimeError(f'{type_name} has none of {WFS_SORT_KEYS} to page by')


def wfs_features(type_name, bbox):
    minlon, minlat, maxlon, maxlat = bbox
    features = []
    sort_key = wfs_sort_key(type_name)
    while True:
        params = {
            'service': 'WFS',
            'version': '2.0.0',
            'request': 'GetFeature',
            'typeNames': type_name,
            'outputFormat': 'application/json',
            'srsName': 'urn:ogc:def:crs:EPSG::4326',
            # WFS 2.0 with an EPSG URN: axis order lat,lon.
            'bbox': f'{minlat},{minlon},{maxlat},{maxlon},urn:ogc:def:crs:EPSG::4326',
            'count': str(WFS_PAGE),
            'startIndex': str(len(features)),
            'sortBy': sort_key,
        }
        page = shom.get_json(f'{shom.WFS}?{urllib.parse.urlencode(params)}')
        batch = page.get('features') or []
        for feature in batch:
            # The service makes up a new feature id on every request; the key
            # keeps the saved layer, and so the unit versions, unchanged.
            feature['id'] = f'{type_name.split(":")[-1]}.{feature["properties"][sort_key]}'
        features.extend(batch)
        matched = page.get('numberMatched')
        if len(batch) < WFS_PAGE or (isinstance(matched, int) and len(features) >= matched):
            return features


def fetch_bounds(region):
    """The region's units with their build margins: discovery takes whole
    units, which reach past the region's bbox."""
    boxes = [unit.build_box.bbox for unit in units_in(*region['bbox'])]
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def wfs_bounds(region):
    """With OSM seamarks, a mile wider: an OSM aid, harbour or small craft
    facility gives way to a Shom one up to a mile beyond the region's edge
    as well."""
    bounds = fetch_bounds(region)
    sources = region.get('sources', [])
    if 'openseamap' not in sources:
        return seamarks.aid_window(bounds) if 'openseamap-structures' in sources else bounds
    if 'emodnet-human-activities' in sources:
        # The OSM marks EMODnet's lighthouses and farms give way to reach further.
        bounds = human_activities.give_way_window(bounds)
    return seamarks.aid_window(bounds)


def fetch_wfs(region, out):
    if 'shom-wfs' not in region.get('sources', []):
        for stale in glob.glob(os.path.join(out, 'wfs', '*.json')):
            os.remove(stale)
        return
    for name in wfs_layers():
        features = sorted(wfs_features(name, wfs_bounds(region)), key=lambda f: str(f.get('id')))
        save_json(
            os.path.join(out, 'wfs', name.replace(':', '__') + '.json'),
            {'type': 'FeatureCollection', 'features': features},
        )
        print(f'{len(features):6d}  {name}', flush=True)


def fetch_human_activities(region, out):
    target = os.path.join(out, 'human-activities')
    if 'emodnet-human-activities' not in region.get('sources', []):
        shutil.rmtree(target, ignore_errors=True)
        return
    # A platform just beyond the region still draws its zone into a unit.
    bounds = human_activities.give_way_window(fetch_bounds(region), human_activities.SAFETY_ZONE_M)
    human_activities.fetch(bounds, target, lambda url: shom.get_json(url, timeout=600))


def east_of_greenwich(coords):
    """New Zealand's charts reach past the antimeridian, and the WFS wraps
    their longitudes into [-180, 180]: a depth area across it would then span
    the globe and cover the land. All of LINZ's chart data lies east of
    Greenwich, so a negative longitude moves 360 degrees east."""
    if isinstance(coords[0], (int, float)):
        if coords[0] < 0:
            coords[0] += 360
        return
    for part in coords:
        east_of_greenwich(part)


def linz_get(url, key, wait=LINZ_RETRY_WAIT_S):
    """LINZ's WFS answers a passing failure behind it with 400 Bad Request as
    well, so a 400 is asked again before the run gives up, with the
    service's own explanation in the error."""
    for attempt in range(1, LINZ_ATTEMPTS + 1):
        try:
            with shom.get(url, timeout=600, headers={'Authorization': f'key {key}'}) as r:
                return json.load(r)
        except urllib.error.HTTPError as error:
            reason = error.read(LINZ_REASON_BYTES).decode('utf-8', 'replace').strip()
            if error.code != 400 or attempt == LINZ_ATTEMPTS:
                raise RuntimeError(f'LINZ answered {error.code} {error.reason}: {reason}') from error
            print(f'LINZ answered 400 ({reason[:200]}), asking again', flush=True)
            time.sleep(wait * attempt)


def linz_layer(layer_id, bbox, key):
    minlon, minlat, maxlon, maxlat = bbox
    params = {
        'service': 'WFS',
        'version': '2.0.0',
        'request': 'GetFeature',
        'typeNames': f'layer-{layer_id}',
        'outputFormat': 'application/json',
        'srsName': 'urn:ogc:def:crs:EPSG::4326',
        # WFS 2.0 with an EPSG URN: axis order lat,lon.
        'bbox': f'{minlat},{minlon},{maxlat},{maxlon},urn:ogc:def:crs:EPSG::4326',
    }
    page = linz_get(f'{LINZ_WFS}?{urllib.parse.urlencode(params)}', key)
    features = page.get('features') or []
    matched = page.get('numberMatched')
    if isinstance(matched, int) and matched > len(features):
        raise RuntimeError(f'LINZ layer {layer_id}: {len(features)} of {matched} features returned')
    for feature in features:
        if feature.get('geometry'):
            east_of_greenwich(feature['geometry']['coordinates'])
        # fidn, LINZ's feature id, keeps the saved layer and so the unit versions stable.
        feature['id'] = f'linz-{layer_id}.{(feature.get("properties") or {}).get("fidn", feature.get("id"))}'
    return sorted(features, key=lambda f: str(f['id']))


MULTI = {0: ogr.wkbMultiPoint, 1: ogr.wkbMultiLineString, 2: ogr.wkbMultiPolygon}


def singles(geom):
    if geom.GetGeometryType() in (ogr.wkbGeometryCollection, *MULTI.values()):
        for i in range(geom.GetGeometryCount()):
            yield from singles(geom.GetGeometryRef(i))
    elif not geom.IsEmpty():
        yield geom


def same_dimension(geom, dimension):
    """The parts of a cut of the given dimension: a cut along an edge also
    leaves points and lines."""
    if geom is None:
        return None
    kept = [part for part in singles(geom) if part.GetDimension() == dimension]
    if not kept:
        return None
    multi = ogr.Geometry(MULTI[dimension])
    for part in kept:
        multi.AddGeometry(part)
    return multi


def square_polygon(west, south):
    return ogr.CreateGeometryFromWkt(
        f'POLYGON(({west} {south},{west + chart.SQUARE_DEG} {south},{west + chart.SQUARE_DEG} '
        f'{south + chart.SQUARE_DEG},{west} {south + chart.SQUARE_DEG},{west} {south}))'
    )


def cut_to_square(geometry, west, south, square=None):
    """A GeoJSON geometry cut to a chart square, in 2D and of its own
    dimension, or None. A point on a square's edge belongs to the square
    east or north of it only."""
    geom = ogr.CreateGeometryFromJson(json.dumps(geometry))
    geom.FlattenTo2D()
    if geom.GetGeometryType() == ogr.wkbPoint:
        x, y = geom.GetX(), geom.GetY()
        if not (west <= x < west + chart.SQUARE_DEG and south <= y < south + chart.SQUARE_DEG):
            return None
        return json.loads(geom.ExportToJson())
    square = square or square_polygon(west, south)
    if not square.Contains(geom):
        geom = same_dimension(geom.MakeValid().Intersection(square), geom.GetDimension())
        if geom is None:
            return None
    return json.loads(geom.ExportToJson())


def wfs_square(url, type_name, sort_by, page_size, west, south, to_feature):
    """A WFS layer's objects in one square, cut to it, in WGS84; to_feature
    makes the kept feature from the cut geometry and the source's
    properties, or None to leave it out."""
    params = {
        'service': 'WFS',
        'version': '2.0.0',
        'request': 'GetFeature',
        'typeNames': type_name,
        'outputFormat': 'application/json',
        'srsName': 'urn:ogc:def:crs:EPSG::4326',
        'bbox': f'{south},{west},{south + chart.SQUARE_DEG},{west + chart.SQUARE_DEG},urn:ogc:def:crs:EPSG::4326',
        'sortBy': sort_by,
        'count': page_size,
    }
    square = square_polygon(west, south)
    features, start = [], 0
    while True:
        page = shom.get_json(f'{url}?{urllib.parse.urlencode({**params, "startIndex": start})}', timeout=600)
        for feature in page.get('features') or []:
            if not feature.get('geometry'):
                continue
            geometry = cut_to_square(feature['geometry'], west, south, square)
            if geometry is None:
                continue
            kept = to_feature(feature, geometry)
            if kept is not None:
                features.append(kept)
        returned = len(page.get('features') or [])
        start += returned
        if returned < page_size:
            return features


def traficom_square(layer, west, south, attributes=None):
    attributes = attributes or TRAFICOM_ATTRIBUTES

    def to_feature(feature, geometry):
        props = feature.get('properties') or {}
        kept = {k.lower(): cast(props[k]) for k, cast in attributes.items() if props.get(k) not in (None, '')}
        if props.get('DEPTH') is not None:
            kept['depth'] = float(props['DEPTH'])
        identifier = props.get('IDENTIFIER', feature.get('id'))
        return {
            'type': 'Feature',
            'id': f'traficom-{layer}.{identifier}{chart.square_name(west, south)}',
            'geometry': geometry,
            'properties': kept,
        }

    return wfs_square(TRAFICOM_WFS, f'rajoitettu:{layer}', 'IDENTIFIER', TRAFICOM_PAGE, west, south, to_feature)


def ftia_fairway_name(value):
    """A fairway's name from the FTIA's link text `[3550: Name](vaylat:jnro=3550)`."""
    match = FTIA_FAIRWAY_NAME.match(value or '')
    return match[1].strip() if match else None


def ftia_square(west, south):
    """The FTIA's fairway areas in one square, keyed by class: each as DRGARE
    at the depth it is swept clear to (`haraussyvyys`, below the reference
    level `vertaustaso`), and a navigation area also as TWRTPT with that
    depth in DRVAL1, as Finnish ENCs chart a channel."""

    def to_feature(feature, geometry):
        props = feature.get('properties') or {}
        depth = props.get('haraussyvyys')
        if depth in (None, '') or float(depth) <= 0:
            return None
        kept = {'drval1': float(depth)}
        name = ftia_fairway_name(props.get('vaylan_nimi'))
        if name:
            kept['objnam'] = name
        reference = (props.get('vertaustaso') or '').strip()
        if reference:
            kept['inform'] = f'Fairway area swept to {float(depth):g} m below {reference}'
        ident = f'{props.get("id", feature.get("id"))}{chart.square_name(west, south)}'
        dredged = {'type': 'Feature', 'id': f'ftia-fairway.{ident}', 'geometry': geometry, 'properties': kept}
        route = route_attributes(props)
        if route is None:
            return dredged, None
        return dredged, {**dredged, 'id': f'ftia-route.{ident}', 'properties': {**kept, **route}}

    found = wfs_square(FTIA_WFS, FTIA_FAIRWAY_AREAS, 'id', FTIA_PAGE, west, south, to_feature)
    return {'DRGARE': [dredged for dredged, _ in found], 'TWRTPT': [route for _, route in found if route]}


def route_attributes(props):
    """TWRTPT attributes of a navigation area, None for other fairway areas
    (harbour basins, special and secured additional areas)."""
    if props.get('tyyppikoodi') != FTIA_NAVIGATION_AREA:
        return None
    route = {}
    if props.get('liikennointisuunta') == FTIA_TWO_WAY:
        route['trafic'] = TRAFIC_TWO_WAY
    if isinstance(props.get('suunta'), (int, float)):
        route['orient'] = float(props['suunta'])
    return route


def chart_squares(region):
    return squares_over(fetch_bounds(region))


def squares_over(bounds):
    minlon, minlat, maxlon, maxlat = bounds
    return [
        (west, south)
        for south in range(math.floor(minlat), math.ceil(maxlat), chart.SQUARE_DEG)
        for west in range(math.floor(minlon), math.ceil(maxlon), chart.SQUARE_DEG)
    ]


def save_chart_squares(target, objl, layer, squares, fetch):
    total = 0
    for west, south in squares:
        features = fetch(west, south)
        if not features:
            continue
        save_json(
            os.path.join(target, chart.file_name(CHART_SQUARE_BAND, objl, f'{layer}{chart.square_name(west, south)}')),
            {'type': 'FeatureCollection', 'features': features},
        )
        total += len(features)
    return total


def fetch_traficom(region, target):
    squares = chart_squares(region)
    for layer, objl in TRAFICOM_LAYERS:
        total = save_chart_squares(
            target, objl, f'traficom-{layer}', squares, functools.partial(traficom_square, layer)
        )
        print(f'{total:7d}  {objl} (Traficom {layer})', flush=True)


def fetch_traficom_routeing(region, target):
    squares = chart_squares(region)
    for layer, objl in TRAFICOM_ROUTEING_LAYERS:
        fetch = functools.partial(traficom_square, layer, attributes=TRAFICOM_ROUTEING_ATTRIBUTES)
        total = save_chart_squares(target, objl, f'traficom-{layer}', squares, fetch)
        print(f'{total:7d}  {objl} (Traficom {layer})', flush=True)


def fetch_ftia_fairways(region, target):
    by_square = {square: ftia_square(*square) for square in chart_squares(region)}
    for objl, layer in (('DRGARE', 'ftia-fairway-areas'), ('TWRTPT', 'ftia-route-parts')):
        layers = {square: found[objl] for square, found in by_square.items()}
        total = save_chart_squares(
            target, objl, layer, list(layers), lambda west, south, layers=layers: layers[west, south]
        )
        print(f'{total:7d}  {objl} (FTIA fairway areas)', flush=True)


def ftia_layer(name, bbox=None):
    """One of the FTIA register's layers (odc.ftia.LAYERS), whole or the
    part meeting bbox, in WGS84, in its key's order."""
    type_name, sort_by = ftia.LAYERS[name]
    params = {
        'service': 'WFS',
        'version': '2.0.0',
        'request': 'GetFeature',
        'typeNames': type_name,
        'outputFormat': 'application/json',
        'srsName': 'urn:ogc:def:crs:EPSG::4326',
        'sortBy': sort_by,
        'count': FTIA_PAGE,
    }
    if bbox is not None:
        minlon, minlat, maxlon, maxlat = bbox
        params['bbox'] = f'{minlat},{minlon},{maxlat},{maxlon},urn:ogc:def:crs:EPSG::4326'
    elif name in ftia.FILTERS:
        params['CQL_FILTER'] = ftia.FILTERS[name]
    features = []
    while True:
        query = urllib.parse.urlencode({**params, 'startIndex': len(features)})
        page = shom.get_json(f'{ftia.WFS}?{query}', timeout=600)
        batch = page.get('features') or []
        features.extend(batch)
        if len(batch) < FTIA_PAGE:
            return features


def grown(bounds, metres):
    minlon, minlat, maxlon, maxlat = bounds
    dlat = metres / ftia.METRES_PER_DEGREE
    dlon = dlat / max(math.cos(math.radians(max(abs(minlat), abs(maxlat)))), 0.01)
    return minlon - dlon, minlat - dlat, maxlon + dlon, maxlat + dlat


def squares_meeting(geometry, squares):
    minlon, minlat, maxlon, maxlat = shom.bbox_of(geometry)
    return [
        (west, south)
        for west in range(math.floor(minlon), math.floor(maxlon) + 1)
        for south in range(math.floor(minlat), math.floor(maxlat) + 1)
        if (west, south) in squares
    ]


def fetch_ftia(region, target):
    """The FTIA register's objects the region's sources ask for, one file
    per class, layer and square, each object cut to its squares."""
    wanted = [source for source in ftia.NEEDS if source in region.get('sources', [])]
    if not wanted:
        return
    bounds = fetch_bounds(region)
    # An OSM aid gives way to an FTIA aid up to a mile beyond the region's
    # units (farther with EMODnet), as to a Shom aid: the aids are read and
    # kept as far out as that check reads.
    aid_bounds = wfs_bounds(region)
    names = sorted({name for source in wanted for name in ftia.NEEDS[source]})
    layers = {}
    for name in names:
        if name in ftia.NATIONWIDE:
            bbox = None
        elif name == 'lines':
            # A bridge near the region's edge is drawn on a line beyond it.
            bbox = grown(bounds, ftia.LINE_REACH_M)
        else:
            bbox = aid_bounds if name in ftia.NEEDS['ftia-aids'] else bounds
        layers[name] = ftia_layer(name, bbox)
        print(f'{len(layers[name]):7d}  FTIA {ftia.LAYERS[name][0]}', flush=True)
    squares = set(chart_squares(region))
    aid_squares = set(squares_over(aid_bounds))
    by_file = {}
    for objl, layer, found in ftia.objects(layers, wanted):
        for west, south in squares_meeting(found['geometry'], aid_squares if layer == 'ftia-aids' else squares):
            geometry = cut_to_square(found['geometry'], west, south)
            if geometry is None:
                continue
            cut = {**found, 'id': f'{found["id"]}{chart.square_name(west, south)}', 'geometry': geometry}
            by_file.setdefault((objl, f'{layer}{chart.square_name(west, south)}'), []).append(cut)
    totals = {}
    for (objl, layer), features in sorted(by_file.items()):
        save_json(
            os.path.join(target, chart.file_name(CHART_SQUARE_BAND, objl, layer)),
            {'type': 'FeatureCollection', 'features': features},
        )
        totals[objl] = totals.get(objl, 0) + len(features)
    for objl, total in sorted(totals.items()):
        print(f'{total:7d}  {objl} (FTIA)', flush=True)


def fetch_ihm_lights(region, out):
    target = os.path.join(out, 'ihm-lights.geojsonseq')
    if 'ihm-lights' not in region.get('sources', []):
        if os.path.exists(target):
            os.remove(target)
        return
    found = ihm_lights.features(ihm_lights.records(), fetch_bounds(region))
    vta_his.write(target, found)
    print(f'{len(found):7d}  IHM lights in the region', flush=True)


def fetch_ihm_cables(region, out):
    target = os.path.join(out, 'ihm-cables.geojsonseq')
    if 'ihm-cables' not in region.get('sources', []):
        if os.path.exists(target):
            os.remove(target)
        return
    found = ihm_cables.features(fetch_bounds(region))
    vta_his.write(target, found)
    print(f'{len(found):7d}  IHM cables, cable areas and ENC cells in the region', flush=True)


def fetch_ihm_exercise_areas(region, out):
    target = os.path.join(out, 'ihm-exercise-areas.geojsonseq')
    if 'ihm-exercise-areas' not in region.get('sources', []):
        if os.path.exists(target):
            os.remove(target)
        return
    found = ihm_exercise_areas.features(fetch_bounds(region))
    vta_his.write(target, found)
    print(f'{len(found):7d}  IHM exercise areas in the region', flush=True)


def fetch_his(region, out):
    target = os.path.join(out, 'his.geojsonseq')
    if 'vta-his' not in region.get('sources', []):
        if os.path.exists(target):
            os.remove(target)
        return
    vta_his.write(target, vta_his.features(fetch_bounds(region)))


FIS_PAGE = 5000


def fis_layer(type_name):
    """One of Rijkswaterstaat's FIS layers, whole, in WGS84, in id order."""
    params = {
        'service': 'WFS',
        'version': '2.0.0',
        'request': 'GetFeature',
        'typeNames': type_name,
        'outputFormat': 'application/json',
        'srsName': 'EPSG:4326',
        'sortBy': 'id',
        'count': FIS_PAGE,
    }
    features = []
    while True:
        query = urllib.parse.urlencode({**params, 'startIndex': len(features)})
        page = shom.get_json(f'{rws_fis.WFS}?{query}', timeout=600)
        batch = page.get('features') or []
        features.extend(batch)
        if len(batch) < FIS_PAGE:
            return features


def fetch_fis(region, out):
    """FIS bridges, overhead cables and pipes and lock chambers within
    the region's units, a line per object. The layers are read whole: an
    object near the edge is drawn on a route beyond it."""
    target = os.path.join(out, 'fis.geojsonseq')
    if 'rws-fis' not in region.get('sources', []):
        if os.path.exists(target):
            os.remove(target)
        return
    layers = {}
    for name, type_name in rws_fis.LAYERS.items():
        layers[name] = fis_layer(type_name)
        print(f'{len(layers[name]):7d}  FIS {type_name}', flush=True)
    bounds = fetch_bounds(region)
    kept = [
        rws_fis.feature_line(objl, f) for objl, f in rws_fis.objects(layers) if rws_fis.within(f['geometry'], bounds)
    ]
    vta_his.write(target, kept)
    print(f'{len(kept):7d}  FIS objects in the region', flush=True)


def fetch_aquaculture(region, out):
    """Marine aquaculture leases over the region's units, for regions listing
    canada-aquaculture (the provinces') or tasmania-aquaculture."""
    target = os.path.join(out, 'aquaculture.geojsonseq')
    sources = region.get('sources', [])
    if 'canada-aquaculture' not in sources and 'tasmania-aquaculture' not in sources:
        if os.path.exists(target):
            os.remove(target)
        return
    bounds = fetch_bounds(region)
    kept = []
    if 'canada-aquaculture' in sources:
        ns = shom.get_json(canada_aquaculture.NS_URL, timeout=600)
        nb = shom.get_json(canada_aquaculture.NB_URL, timeout=600)
        bc = shom.get_json(canada_aquaculture.bc_url(bounds), timeout=600)
        kept += canada_aquaculture.farms(ns, nb, bc, bounds)
    if 'tasmania-aquaculture' in sources:
        kept += tasmania_aquaculture.farms(tasmania_aquaculture.fetch(bounds))
    vta_his.write(target, kept)
    print(f'{len(kept):7d}  aquaculture leases in the region', flush=True)


def fetch_restrictions(region, out):
    """Areas a marine park or authority closes to anchoring or restricts it in
    over the region's units, for regions listing gbrmpa-no-anchoring or
    caib-posidonia."""
    target = os.path.join(out, 'restrictions.geojsonseq')
    sources = region.get('sources', [])
    if 'gbrmpa-no-anchoring' not in sources and 'caib-posidonia' not in sources:
        if os.path.exists(target):
            os.remove(target)
        return
    bounds = fetch_bounds(region)
    found = []
    if 'gbrmpa-no-anchoring' in sources:
        for layer in gbrmpa.LAYERS:
            found += gbrmpa.areas(layer, gbrmpa.fetch(layer, bounds))
    if 'caib-posidonia' in sources:
        found += caib_posidonia.areas(caib_posidonia.fetch())
    kept = [f for f in found if shom.intersects(shom.bbox_of(f['geometry']), bounds)]
    vta_his.write(target, kept)
    print(f'{len(kept):7d}  restricted areas in the region', flush=True)


def fetch_navigator(region, out):
    """ProtectedSeas Navigator over the region's units, for regions listing
    protectedseas-navigator: its areas closing the water to anchoring, entry,
    transit or stopping (navigator.geojsonseq), and every protected area
    (categories 1, 2 and 12) with its regulations for S-122
    (navigator-sites.geojsonseq)."""
    target = os.path.join(out, 'navigator.geojsonseq')
    sites_target = os.path.join(out, 'navigator-sites.geojsonseq')
    if 'protectedseas-navigator' not in region.get('sources', []):
        for path in (target, sites_target):
            if os.path.exists(path):
                os.remove(path)
        return
    bounds = fetch_bounds(region)
    features = navigator.fetch(bounds)
    for path, found, what in (
        (target, navigator.areas(features), 'restricted areas'),
        (sites_target, navigator.sites(features), 'sites'),
    ):
        kept = [f for f in found if shom.intersects(shom.bbox_of(f['geometry']), bounds)]
        vta_his.write(path, kept)
        print(f'{len(kept):7d}  Navigator {what} in the region', flush=True)


def fetch_wrecks(region, out):
    """The Finnish Heritage Agency's wrecks over the region's units, for
    regions listing museovirasto-wrecks."""
    target = os.path.join(out, 'wrecks.geojsonseq')
    if 'museovirasto-wrecks' not in region.get('sources', []):
        if os.path.exists(target):
            os.remove(target)
        return
    bounds = fetch_bounds(region)
    answers = [shom.get_json(heritage_wrecks.url(layer, bounds), timeout=600) for layer in heritage_wrecks.LAYERS]
    kept = heritage_wrecks.wrecks(answers, bounds)
    vta_his.write(target, kept)
    print(f'{len(kept):7d}  heritage wrecks in the region', flush=True)


def fetch_chart(region, out):
    target = os.path.join(out, 'chart')
    for stale in glob.glob(os.path.join(target, '*.json')):
        os.remove(stale)
    if 'traficom-depths' in region.get('sources', []):
        fetch_traficom(region, target)
    if 'traficom-routeing' in region.get('sources', []):
        fetch_traficom_routeing(region, target)
    if 'ftia-fairways' in region.get('sources', []):
        fetch_ftia_fairways(region, target)
    fetch_ftia(region, target)
    if 'linz-hydro' not in region.get('sources', []):
        return
    key = os.environ.get(LINZ_KEY_ENV)
    if not key:
        raise RuntimeError(f'{LINZ_KEY_ENV} is not set: LINZ chart data needs the account key')
    bounds = wfs_bounds(region)
    for layer_id, objl, band in chart.linz_layers():
        features = linz_layer(layer_id, bounds, key)
        save_json(
            os.path.join(target, chart.file_name(band, objl, layer_id)),
            {'type': 'FeatureCollection', 'features': features},
        )
        print(f'{len(features):6d}  {objl} band {band} (layer {layer_id})', flush=True)


# A fine model on top of the region's EMODnet keeps its own cells, and the
# coarser grids are smoothed onto them as the builder smooths a DEM onto the
# chart grid, not blown up into blocks. odc.units hashes the mosaic built
# with the same options.
DEM_MOSAIC_OPTIONS = {'resolution': 'highest', 'resampleAlg': 'cubicspline'}


def dem_grids(inputs):
    """The region's bathymetric model grids, in the order the mosaic
    stacks them: a later grid wins where they overlap."""
    dem = os.path.join(inputs, 'dem')
    return (
        sorted(glob.glob(os.path.join(dem, 'emodnet_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'mapa_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'icgc_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'rion_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'ih_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'vanern_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'ausseabed_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'ddm_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'vaklodingen_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'bsh_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'wsv_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'kartverket_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'infomar_25m_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'infomar_10m_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'nonna_100m_*.tif')))
        + sorted(glob.glob(os.path.join(dem, 'nonna_10m_*.tif')))
        + sorted(glob.glob(os.path.join(dem, '*.asc')))
        # A survey's own DTM is finer than any model it lies in.
        + sorted(glob.glob(os.path.join(dem, 'emodnethr_*.tif')))
    )


def fetch_emodnet(bounds, target, microtidal=False):
    minlon, minlat, maxlon, maxlat = bounds
    step = EMODNET_CHUNK_DEG
    for s in range(math.floor(minlat), math.ceil(maxlat), step):
        for w in range(math.floor(minlon), math.ceil(maxlon), step):
            url = EMODNET_WCS.format(s=s, n=s + step, w=w, e=w + step)
            path = os.path.join(target, f'emodnet_{s:+03d}_{w:+04d}.tif')
            raw = path + '.wcs'  # outside dem_grids' pattern, so a broken run never feeds it to the mosaic
            save_url(url, raw, timeout=1800)
            source = gdal.Open(raw)
            heights = source.GetRasterBand(1).ReadAsArray()
            heights[heights > EMODNET_MAX_HEIGHT_M] = EMODNET_NODATA
            if microtidal:
                heights[(heights != EMODNET_NODATA) & (heights >= EMODNET_MICROTIDAL_SHORE_M)] = build_unit.MODEL_HOLE
            part = path + '.part'
            grid = gdal.GetDriverByName('GTiff').CreateCopy(part, source, options=['COMPRESS=DEFLATE', 'PREDICTOR=3'])
            band = grid.GetRasterBand(1)
            band.SetNoDataValue(EMODNET_NODATA)
            band.WriteArray(heights)
            grid = source = None
            os.replace(part, path)
            os.remove(raw)


def emodnet_hr_grid(lines, cells_per_degree, heights_given=False):
    """Heights on the DTM's own grid, the shoalest where cells repeat, and
    the grid's west and north edges."""
    cols, rows, heights = [], [], []
    for line in lines:
        fields = line.split(';')
        depth = fields[3] or fields[4]
        if not depth:
            continue
        height = float(depth) if heights_given else -float(depth)
        if height > EMODNET_MAX_HEIGHT_M:
            continue
        cols.append(math.floor(float(fields[0]) * cells_per_degree))
        rows.append(math.floor(float(fields[1]) * cells_per_degree))
        heights.append(height)
    if not heights:
        return None
    cols, rows, heights = np.array(cols), np.array(rows), np.array(heights, dtype='float32')
    west, north = cols.min(), rows.max()
    grid = np.full((north - rows.min() + 1, cols.max() - west + 1), EMODNET_NODATA, dtype='float32')
    np.maximum.at(grid, (north - rows, cols - west), heights)
    return grid, west / cells_per_degree, (north + 1) / cells_per_degree


def smooth_on_chart_grid(heights, west, north, cells_per_degree):
    """The DTM bilinear on the chart grid, through its cell corners, each the
    shoalest of the cells it touches: smooth contours, and every point of a
    cell at least as shoal as the cell."""
    rows, cols = heights.shape
    padded = np.full((rows + 2, cols + 2), -np.inf, dtype='float32')
    padded[1:-1, 1:-1] = np.where(heights == EMODNET_NODATA, -np.inf, heights)
    corners = np.maximum.reduce([padded[:-1, :-1], padded[:-1, 1:], padded[1:, :-1], padded[1:, 1:]])
    corners[np.isneginf(corners)] = EMODNET_NODATA
    step = 1 / cells_per_degree
    # Pixels are areas to GDAL: a corner is the centre of a pixel half a cell out.
    src = gdal.GetDriverByName('MEM').Create('', cols + 1, rows + 1, 1, gdal.GDT_Float32)
    src.SetGeoTransform((west - step / 2, step, 0.0, north + step / 2, 0.0, -step))
    src.SetProjection(lat_model.wgs84())
    src.GetRasterBand(1).SetNoDataValue(EMODNET_NODATA)
    src.GetRasterBand(1).WriteArray(corners)
    east, south = west + cols * step, north - rows * step
    bounds = (
        math.floor(west / GRID_STEP) * GRID_STEP,
        math.floor(south / GRID_STEP) * GRID_STEP,
        math.ceil(east / GRID_STEP) * GRID_STEP,
        math.ceil(north / GRID_STEP) * GRID_STEP,
    )
    out = gdal.Warp(
        '',
        src,
        format='MEM',
        outputBounds=bounds,
        xRes=GRID_STEP,
        yRes=GRID_STEP,
        resampleAlg='bilinear',
        srcNodata=EMODNET_NODATA,
        dstNodata=EMODNET_NODATA,
    )
    return out.GetRasterBand(1).ReadAsArray(), bounds[0], bounds[3]


def fetch_emodnet_hr(dtms, target, tmp):
    for i, dtm in enumerate(dtms):
        archive = os.path.join(tmp, f'{dtm["id"]}.zip')
        save_url(EMODNET_HR.format(id=dtm['id']), archive, timeout=1800)
        # A DTM finer than the chart grid is first taken to the shoalest
        # depth in each chart cell, so no shoal between two chart cells is lost.
        cells_per_degree = min(dtm['cells_per_degree'], round(1 / GRID_STEP))
        try:
            with zipfile.ZipFile(archive) as zf, zf.open(f'{dtm["id"]}.emo') as fh:
                result = emodnet_hr_grid(
                    io.TextIOWrapper(fh, encoding='utf-8'), cells_per_degree, dtm.get('heights', False)
                )
        except (OSError, zipfile.BadZipFile, zlib.error, EOFError, ValueError) as e:
            raise RuntimeError(f'{dtm["id"]}: broken archive ({e})') from e
        os.remove(archive)
        if result is None:
            raise RuntimeError(f'{dtm["id"]}: no depths in the EMO file')
        heights, west, north = smooth_on_chart_grid(*result, cells_per_degree)
        path = os.path.join(target, f'emodnethr_{i:02d}_{dtm["id"]}.tif')
        out = gdal.GetDriverByName('GTiff').Create(
            path + '.part', heights.shape[1], heights.shape[0], 1, gdal.GDT_Float32, ['COMPRESS=DEFLATE', 'PREDICTOR=3']
        )
        out.SetGeoTransform((west, GRID_STEP, 0.0, north, 0.0, -GRID_STEP))
        out.SetProjection(lat_model.wgs84())
        band = out.GetRasterBand(1)
        band.SetNoDataValue(EMODNET_NODATA)
        band.WriteArray(heights)
        out = None
        os.replace(path + '.part', path)
        print(f'emodnet-hr: {dtm["id"]} {heights.shape[1]}x{heights.shape[0]}', flush=True)


def ddm_release():
    listing = shom.get(DDM_SHARE).read().decode('utf-8', 'replace')
    releases = re.findall(r"&subfolder=(\d{4})'", listing)
    if not releases:
        raise RuntimeError(f'no release folder in {DDM_SHARE}')
    return max(releases)


def emodnet_fill(name, bounds, tmp):
    emodnet = os.path.join(tmp, f'{name}-emodnet')
    os.makedirs(emodnet)
    fetch_emodnet(bounds, emodnet)
    fill = os.path.join(tmp, f'{name}-emodnet.vrt')
    gdal.BuildVRT(fill, sorted(glob.glob(os.path.join(emodnet, 'emodnet_*.tif'))))
    return fill


def on_lat(model, datum_url, lat_url, grid, name, bounds, target, tmp, depths):
    """Writes the model on LAT in chunks `<name>_*.tif`, EMODnet beyond it."""
    surfaces = []
    for url in (datum_url, lat_url):
        surfaces.append(os.path.join(tmp, os.path.basename(url)))
        save_url(url, surfaces[-1])
    separation = os.path.join(tmp, f'{name}-separation.tif')
    lat_model.separation(*surfaces, separation)
    fill = emodnet_fill(name, bounds, tmp)
    for s, w in grid.chunks(bounds):
        path = os.path.join(target, f'{name}_{s:+03d}_{w:+04d}.tif')
        lat_model.write_chunk(model, separation, fill, grid, s, w, path, depths)


def fetch_ddm(bounds, target, tmp):
    """Writes the chunks and returns the date the model was obtained."""
    release = ddm_release()
    print(f'ddm: release {release}', flush=True)
    model = os.path.join(tmp, DDM_FILE)
    query = urllib.parse.urlencode({'subfolder': release, 'realfilename': DDM_FILE})
    save_url(f'{DDM_SHARE}&{query}', model, timeout=1800)
    obtained = datetime.date.today().isoformat()
    on_lat(model, DKMSL, DKLAT, DDM_GRID, 'ddm', bounds, target, tmp, depths=True)
    return obtained


def fetch_vaklodingen(bounds, target, tmp):
    model = os.path.join(tmp, os.path.basename(VAKLODINGEN))
    save_url(VAKLODINGEN, model, timeout=1800)
    on_lat(model, NLGEO, NLLAT, VAKLODINGEN_GRID, 'vaklodingen', bounds, target, tmp, depths=False)


def kartverket_request(grid, s, w):
    """The WCS request for a chunk: its UTM 33 bounds on the coverage's cell
    edges, with a margin."""
    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    utm = osr.SpatialReference()
    utm.ImportFromEPSG(25833)
    utm.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    west, south, east, north = osr.CoordinateTransformation(wgs84, utm).TransformBounds(
        w, s, w + grid.chunk_deg, s + grid.chunk_deg, 21
    )
    cell, edge, margin = KARTVERKET_CELL_M, KARTVERKET_CELL_EDGE_M, KARTVERKET_MARGIN_M

    def down(x):
        return math.floor((x - margin - edge) / cell) * cell + edge

    def up(x):
        return math.ceil((x + margin - edge) / cell) * cell + edge

    return KARTVERKET_WCS.format(w=down(west), e=up(east), s=down(south), n=up(north))


def fetch_kartverket(bounds, target, tmp):
    fill = emodnet_fill('kartverket', bounds, tmp)
    grid = KARTVERKET_GRID
    for s, w in grid.chunks(bounds):
        raw = os.path.join(tmp, 'kartverket.wcs')
        save_url(kartverket_request(grid, s, w), raw, timeout=1800)
        model = os.path.join(tmp, 'kartverket.tif')
        gdal.Translate(model, raw, noData=0)
        path = os.path.join(target, f'kartverket_{s:+03d}_{w:+04d}.tif')
        lat_model.write_chunk(model, None, fill, grid, s, w, path, depths=False)


def bsh_window(sea, grid, s, w):
    """A chunk's UTM 32 bounds on one sea's model, on the model's cell edges,
    with a margin, cut to the model; None if the chunk lies outside it."""
    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    utm = osr.SpatialReference()
    utm.ImportFromEPSG(25832)
    utm.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    west, south, east, north = osr.CoordinateTransformation(wgs84, utm).TransformBounds(
        w, s, w + grid.chunk_deg, s + grid.chunk_deg, 21
    )
    cell, margin = BSH_CELL_M[sea], BSH_MARGIN_M
    cw, cs, ce, cn = BSH_SEAS[sea]
    w_ = max(cw, math.floor((west - margin) / cell) * cell)
    s_ = max(cs, math.floor((south - margin) / cell) * cell)
    e_ = min(ce, math.ceil((east + margin) / cell) * cell)
    n_ = min(cn, math.ceil((north + margin) / cell) * cell)
    if w_ >= e_ or s_ >= n_:
        return None
    return w_, s_, e_, n_


def bsh_model(sea, tmp):
    """One sea's model, downloaded once per run."""
    path = os.path.join(tmp, f'bsh-dgm-{sea}.tif')
    if not os.path.exists(path):
        bsh_save(BSH_DGM[sea], path + '.part')
        os.replace(path + '.part', path)
    return path


def bsh_save(url, path, wait=BSH_RETRY_WAIT_S):
    for attempt in range(1, BSH_ATTEMPTS + 1):
        try:
            save_url(url, path, timeout=1800)
            return
        # urllib leaves a timeout reading the headers or the body unwrapped.
        except (urllib.error.URLError, TimeoutError) as error:
            if shom.is_client_error(error) or attempt == BSH_ATTEMPTS:
                raise RuntimeError(f'BSH did not answer {url}: {error}') from error
            print(f'bsh: {error}, asking again', flush=True)
            time.sleep(wait * attempt)


def has_data(path):
    ds = gdal.Open(path)
    band = ds.GetRasterBand(1)
    return bool((band.ReadAsArray() != band.GetNoDataValue()).any())


def german_separation(tmp):
    """NHN above LAT over German waters, built once per run."""
    separation = os.path.join(tmp, 'german-separation.tif')
    if os.path.exists(separation):
        return separation
    datum = os.path.join(tmp, os.path.basename(GCG2016))
    save_url(GCG2016, datum)
    lat_surfaces = []
    for url in (DKLAT, NLLAT):
        lat_surfaces.append(os.path.join(tmp, os.path.basename(url)))
        save_url(url, lat_surfaces[-1])
    lat = os.path.join(tmp, 'german-lat.tif')
    gdal.Warp(
        lat,
        lat_surfaces,
        dstSRS='EPSG:4326',
        outputBounds=BSH_LAT_BOUNDS,
        xRes=BSH_LAT_STEP,
        yRes=BSH_LAT_STEP,
        resampleAlg='bilinear',
        dstNodata=BSH_LAT_NODATA,
    )
    lat_model.separation(datum, lat, separation)
    return separation


def fetch_bsh(bounds, target, tmp):
    """On top of what the region's earlier models wrote, which already carry
    EMODnet beyond themselves, so the BSH chunks replace theirs whole; on the
    region's EMODnet where there are none."""
    separation = german_separation(tmp)
    emodnet = emodnet_fill('bsh', bounds, tmp)
    # WSV's chunks lie over BSH's in the mosaic, never under them.
    earlier = [
        path for path in dem_grids(os.path.dirname(target)) if not os.path.basename(path).startswith(('bsh_', 'wsv_'))
    ]
    fill = os.path.join(tmp, 'bsh-fill.vrt')
    if earlier:
        gdal.BuildVRT(fill, earlier, resolution='highest')
    else:
        fill = emodnet
    grid = BSH_GRID
    # As far around the chunk as write_chunk looks for holes in the coverage.
    pad = 2 * round(lat_model.HOLE_REACH_DEG / grid.step) + 1
    for s, w in grid.chunks(bounds):
        parts = []
        for sea in BSH_SEAS:
            if bsh_window(sea, grid, s, w):
                parts.append(os.path.join(tmp, f'bsh-{sea}.tif'))
                bsh_part(bsh_model(sea, tmp), BSH_RESAMPLE[sea], grid, s, w, pad, parts[-1])
        parts = [part for part in parts if has_data(part)]
        path = os.path.join(target, f'bsh_{s:+03d}_{w:+04d}.tif')
        if not parts:
            if earlier:
                # The earlier models' chunks stand as they are.
                if os.path.exists(path):
                    os.remove(path)
            else:
                lat_model.write_chunk(emodnet, None, None, grid, s, w, path, depths=False, resample='near')
            continue
        model = os.path.join(tmp, 'bsh.vrt')
        gdal.BuildVRT(model, parts)
        lat_model.write_chunk(
            model, separation, fill, grid, s, w, path, depths=False, resample='near', emodnet_path=emodnet
        )


def bsh_part(model, resample, grid, s, w, pad, path):
    """One sea's model on the chunk's cells and `pad` more on every side,
    resampled its own way, so a chunk reaching both seas resamples each as
    it would alone."""
    margin = pad * grid.step
    gdal.Warp(
        path,
        model,
        options=['-ovr', 'NONE'] if resample == 'max' else [],
        dstSRS='EPSG:4326',
        outputBounds=(w - margin, s - margin, w + grid.chunk_deg + margin, s + grid.chunk_deg + margin),
        xRes=grid.step,
        yRes=grid.step,
        resampleAlg=resample,
        dstNodata=lat_model.NODATA,
    )


def wsv_model(tmp):
    """The estuary models as one mosaic in UTM 32, each cut to what it keeps."""
    layers = []
    for i, model in enumerate(WSV_MODELS):
        local = os.path.join(tmp, f'wsv-{i}-' + os.path.basename(model['url']))
        save_url(model['url'], local, timeout=3600)
        source = f'/vsizip/{local}/{model["member"]}' if 'member' in model else local
        layers.append(os.path.join(tmp, f'wsv-{i}.vrt'))
        ds = gdal.Open(source)
        gt = ds.GetGeoTransform()
        west, south, east, north = model.get('keep', (-math.inf, -math.inf, math.inf, math.inf))
        # Not every file names its reference system.
        gdal.Translate(
            layers[-1],
            ds,
            format='VRT',
            outputSRS=WSV_SRS,
            projWin=(
                max(west, gt[0]),
                min(north, gt[3]),
                min(east, gt[0] + gt[1] * ds.RasterXSize),
                max(south, gt[3] + gt[5] * ds.RasterYSize),
            ),
        )
    mosaic = os.path.join(tmp, 'wsv.vrt')
    gdal.BuildVRT(mosaic, layers, resolution='highest', VRTNodata=lat_model.NODATA)
    return mosaic


def raster_bounds(path):
    """A raster's extent in WGS84."""
    ds = gdal.Open(path)
    gt = ds.GetGeoTransform()
    source = osr.SpatialReference(wkt=ds.GetProjection())
    source.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return osr.CoordinateTransformation(source, wgs84).TransformBounds(
        gt[0], gt[3] + gt[5] * ds.RasterYSize, gt[0] + gt[1] * ds.RasterXSize, gt[3], 21
    )


def fetch_wsv(bounds, target, tmp):
    """The estuary models' shoalest value in each chart cell, on LAT, and no
    data beyond them: the mosaic lays them over the region's earlier models,
    which a copy onto the finer chart grid would turn blocky."""
    model = wsv_model(tmp)
    w, s, e, n = raster_bounds(model)
    covered = (max(bounds[0], w), max(bounds[1], s), min(bounds[2], e), min(bounds[3], n))
    written = set()
    if covered[0] < covered[2] and covered[1] < covered[3]:
        separation = german_separation(tmp)
        for s, w in WSV_GRID.chunks(covered):
            path = os.path.join(target, f'wsv_{s:+03d}_{w:+04d}.tif')
            if lat_model.write_chunk(model, separation, None, WSV_GRID, s, w, path, depths=False, resample='max'):
                written.add(path)
    # A chunk from an earlier run outside today's coverage would still reach the builder.
    for path in glob.glob(os.path.join(target, 'wsv_*.tif')):
        if path not in written:
            os.remove(path)


def ausseabed_separation(tmp):
    """Mean sea level above LAT over Australian waters."""
    lpt = os.path.join(tmp, 'ausseabed-lpt.tif')
    save_url(AUSSEABED_LPT, lpt)
    source = gdal.Open(lpt)
    below = -source.GetRasterBand(1).ReadAsArray().astype('float32')
    sep = np.where(np.isnan(below), lat_model.NODATA, np.maximum(below, lat_model.MIN_SEPARATION_M))
    path = os.path.join(tmp, 'ausseabed-separation.tif')
    out = gdal.GetDriverByName('GTiff').Create(path, source.RasterXSize, source.RasterYSize, 1, gdal.GDT_Float32)
    out.SetGeoTransform(source.GetGeoTransform())
    out.SetProjection(lat_model.wgs84())
    band = out.GetRasterBand(1)
    band.SetNoDataValue(lat_model.NODATA)
    band.WriteArray(sep.astype('float32'))
    gdal.FillNodata(
        targetBand=band,
        maskBand=None,
        maxSearchDist=AUSSEABED_SEPARATION_FILL_CELLS,
        smoothingIterations=0,
        options=['TEMP_FILE_DRIVER=MEM'],
    )
    out = source = None
    return path


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def ausseabed_model(bounds, tmp, national=False):
    """The models reaching `bounds` as one mosaic in WGS84, or None."""
    models = [AUSSEABED_NATIONAL] if national else []
    models += [model for model in AUSSEABED_MODELS if overlaps(model[2], bounds)]
    if not models:
        return None
    layers = []
    grid = {'resolution': 'highest'}
    for i, (url, members, extent) in enumerate(models):
        folder = os.path.join(tmp, f'ausseabed-{i}')
        save_zip_members(url, members, folder)
        path = os.path.join(folder, members[0])
        if not is_wgs84(path):
            path = onto_chart_grid(path, intersection(bounds, extent), folder)
            # The mosaic's origin otherwise comes from the union of its layers and would
            # sample the chart-grid layer off its own cells.
            grid = {'resolution': 'user', 'xRes': GRID_STEP, 'yRes': GRID_STEP, 'targetAlignedPixels': True}
        layers.append(path)
    mosaic = os.path.join(tmp, 'ausseabed.vrt')
    gdal.BuildVRT(mosaic, layers, VRTNodata=lat_model.NODATA, **grid)
    return mosaic


def is_wgs84(path):
    srs = osr.SpatialReference(wkt=gdal.Open(path).GetProjection())
    return srs.GetAuthorityCode(None) == '4326'


def intersection(a, b):
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def onto_chart_grid(path, bounds, folder):
    """A projected model in WGS84 on the chart grid over `bounds`, each cell
    its shoalest sample, so the mosaic can stack it with the others."""
    west, south, east, north = (
        math.floor(bounds[0] / GRID_STEP) * GRID_STEP,
        math.floor(bounds[1] / GRID_STEP) * GRID_STEP,
        math.ceil(bounds[2] / GRID_STEP) * GRID_STEP,
        math.ceil(bounds[3] / GRID_STEP) * GRID_STEP,
    )
    out = os.path.join(folder, 'chart-grid.tif')
    gdal.Warp(
        out,
        path,
        options=['-ovr', 'NONE'],
        dstSRS='EPSG:4326',
        outputBounds=(west, south, east, north),
        xRes=GRID_STEP,
        yRes=GRID_STEP,
        resampleAlg='max',
        # Exact transforms, so a cell's footprint does not move with the warp's chunking.
        errorThreshold=0,
        dstNodata=lat_model.NODATA,
        outputType=gdal.GDT_Float32,
        creationOptions=['TILED=YES', 'COMPRESS=DEFLATE', 'PREDICTOR=3', 'SPARSE_OK=TRUE', 'BIGTIFF=YES'],
        multithread=True,
        warpMemoryLimit=1024,
    )
    return out


def fetch_ausseabed(bounds, target, tmp, national=False):
    """The models' shoalest value in each cell, on LAT, where a chunk reaches
    water shallower than AUSSEABED_DEEP_M."""
    model = ausseabed_model(bounds, tmp, national)
    written = set()
    if model:
        separation = ausseabed_separation(tmp)
        w, s, e, n = raster_bounds(model)
        covered = (max(bounds[0], w), max(bounds[1], s), min(bounds[2], e), min(bounds[3], n))
        for s, w in AUSSEABED_GRID.chunks(covered):
            path = os.path.join(target, f'ausseabed_{s:+03d}_{w:+04d}.tif')
            if not lat_model.write_chunk(
                model, separation, None, AUSSEABED_GRID, s, w, path, depths=False, resample='max'
            ):
                continue
            heights = gdal.Open(path).ReadAsArray()
            if (heights[heights != lat_model.NODATA] > -AUSSEABED_DEEP_M).any():
                written.add(path)
    # Deep chunks, and chunks from an earlier run outside today's coverage, would still reach the builder.
    for path in glob.glob(os.path.join(target, 'ausseabed_*.tif')):
        if path not in written:
            os.remove(path)


INFOMAR = (
    'https://gsi.geodata.gov.ie/imagehost/rest/services/Marine/IE_GSI_MI_Bathymetry_{layer}_WGS84_LAT_GRID/ImageServer'
)
# Each layer is fetched on the grid nearest its own cells, the 25 m grid
# first so the 10 m one lies on top of it in the mosaic. On a grid as fine as
# the layer's own cells, nearest neighbour keeps every measured height.
INFOMAR_LAYERS = (('25m_IE_Waters', GRID_STEP * 2.5, 0.5), ('10m_Inshore_IE', GRID_STEP, 0.25))
INFOMAR_PROBE_STEP = 0.005
# The service answers 0 where it has no data.
INFOMAR_NODATA = 0.0


def infomar_export(layer, bounds, width, height, path):
    query = urllib.parse.urlencode(
        {
            'bbox': ','.join(f'{v:.6f}' for v in bounds),
            'bboxSR': 4326,
            'imageSR': 4326,
            'size': f'{width},{height}',
            'format': 'tiff',
            'compression': 'LZ77',
            'pixelType': 'F32',
            'interpolation': 'RSP_NearestNeighbor',
            'f': 'image',
        }
    )
    save_url(f'{INFOMAR.format(layer=layer)}/exportImage?{query}', path, timeout=900)
    return gdal.Open(path).ReadAsArray()


def infomar_tiles(layer, bounds, tile_deg, tmp):
    """The tiles of `tile_deg` degrees on a global grid that the layer has data in."""
    minlon, minlat, maxlon, maxlat = (
        math.floor(bounds[0] / tile_deg) * tile_deg,
        math.floor(bounds[1] / tile_deg) * tile_deg,
        math.ceil(bounds[2] / tile_deg) * tile_deg,
        math.ceil(bounds[3] / tile_deg) * tile_deg,
    )
    per_tile = round(tile_deg / INFOMAR_PROBE_STEP)
    cols, rows = round((maxlon - minlon) / tile_deg), round((maxlat - minlat) / tile_deg)
    probe = infomar_export(
        layer, (minlon, minlat, maxlon, maxlat), cols * per_tile, rows * per_tile, os.path.join(tmp, 'probe.tif')
    )
    data = (probe != INFOMAR_NODATA) & np.isfinite(probe)
    present = data.reshape(rows, per_tile, cols, per_tile).any(axis=(1, 3))
    for row, col in zip(*np.nonzero(present), strict=True):
        north = maxlat - row * tile_deg
        west = minlon + col * tile_deg
        yield round(north - tile_deg, 6), round(west, 6)


def fetch_infomar(bounds, target, tmp):
    written = set()
    for layer, step, tile_deg in INFOMAR_LAYERS:
        cells = round(tile_deg / step)
        for s, w in infomar_tiles(layer, bounds, tile_deg, tmp):
            heights = infomar_export(
                layer, (w, s, w + tile_deg, s + tile_deg), cells, cells, os.path.join(tmp, 'infomar.tif')
            )
            heights[(heights == INFOMAR_NODATA) | ~np.isfinite(heights) | (heights > EMODNET_MAX_HEIGHT_M)] = (
                EMODNET_NODATA
            )
            if not (heights != EMODNET_NODATA).any():
                continue
            path = os.path.join(target, f'infomar_{layer.split("_")[0]}_{s:+08.3f}_{w:+08.3f}.tif')
            out = gdal.GetDriverByName('GTiff').Create(
                path + '.part', cells, cells, 1, gdal.GDT_Float32, ['COMPRESS=DEFLATE', 'PREDICTOR=3', 'TILED=YES']
            )
            out.SetGeoTransform((w, step, 0.0, s + tile_deg, 0.0, -step))
            out.SetProjection(lat_model.wgs84())
            band = out.GetRasterBand(1)
            band.SetNoDataValue(EMODNET_NODATA)
            band.WriteArray(heights.astype(np.float32))
            out = None
            os.replace(path + '.part', path)
            written.add(path)
    # A tile from an earlier run that this one no longer has would still
    # reach the mosaic.
    for path in glob.glob(os.path.join(target, 'infomar_*.tif')):
        if path not in written:
            os.remove(path)


NONNA_WCS = (
    'https://nonna-geoserver.data.chs-shc.ca/geoserver/wcs?service=WCS&version=2.0.1&request=GetCoverage'
    '&format=image/tiff&geotiff:compression=Deflate'
    '&subsettingCrs=http://www.opengis.net/def/crs/EPSG/0/4326'
)
# NONNA-100 first, on a grid near its own ~100 m cells, so NONNA-10 lies on
# top of it in the mosaic. NONNA-10 has data only where NONNA-100 has, so
# NONNA-100's tiles say which NONNA-10 tiles to ask for. Tiles stay small:
# a request of several degrees knocks the service out for minutes.
NONNA_COVERAGES = (('100', GRID_STEP * 8, 1.0), ('10', GRID_STEP, 0.5))
# Away from the coast NONNA-100 often holds only the lines of single-beam
# surveys, one to a few kilometres apart, which would chart a grid of unsurveyed
# holes. Water between two lines this close (in NONNA-100 cells, ~2.3 to
# 3.6 km) is interpolated along the gap; each tile is filled with this
# margin around it, so a gap across a tile edge is filled from both sides.
NONNA_FILL_CELLS = 32
# Waits of 1 to 5 minutes, about a quarter of an hour in all, ride out a
# restart of the service; an outage longer than that stops the region.
NONNA_ATTEMPTS = 6
NONNA_RETRY_WAIT_S = 60


class ServiceDown(RuntimeError):
    pass


def close_seams(heights, data):
    """The service's mosaic leaves a one-cell gap along the edges of its
    0.1-degree source tiles; a gap cell with data on both sides takes the
    shoaler of the two."""
    for axis in (0, 1):
        before, after = np.roll(heights, 1, axis), np.roll(heights, -1, axis)
        has_before, has_after = np.roll(data, 1, axis), np.roll(data, -1, axis)
        edge = np.zeros_like(data)
        if axis == 0:
            edge[[0, -1], :] = True
        else:
            edge[:, [0, -1]] = True
        gap = ~data & has_before & has_after & ~edge
        heights[gap] = np.maximum(before[gap], after[gap])
        data = data | gap
    return heights, data


def fill_between_lines(heights, nodata, max_cells, passes=2, level=True):
    """Cells without data between two water cells at most max_cells apart
    along a row or a column, with nothing else between them, take the depth
    interpolated between the two; where both a row and a column span the
    cell, the shoaler. A second pass fills between the cells the first one
    filled: a grid of survey lines leaves holes bounded by both. Without
    `level`, cells between two of the same depth stay empty: between two
    crossings of one depth contour the bottom may rise to the shore or fall
    into a hole, so no depth there is safe to chart."""
    for _ in range(passes):
        heights = fill_pass(heights, nodata, max_cells, level)
    return heights


def fill_pass(heights, nodata, max_cells, level=True):
    data = heights != nodata
    water = data & (heights < 0)
    filled = np.full(heights.shape, -np.inf, np.float32)
    for axis in (0, 1):
        n = heights.shape[axis]
        shape = [1, 1]
        shape[axis] = n
        index = np.arange(n).reshape(shape)
        prev_water = np.maximum.accumulate(np.where(water, index, -1), axis=axis)
        prev_data = np.maximum.accumulate(np.where(data, index, -1), axis=axis)
        next_water = np.flip(np.minimum.accumulate(np.flip(np.where(water, index, n), axis), axis=axis), axis)
        next_data = np.flip(np.minimum.accumulate(np.flip(np.where(data, index, n), axis), axis=axis), axis)
        span = next_water - prev_water
        gap = (
            ~data
            & (prev_water >= 0)
            & (next_water < n)
            & (prev_water == prev_data)
            & (next_water == next_data)
            & (span <= max_cells)
        )
        if not gap.any():
            continue
        before = np.take_along_axis(heights, np.clip(prev_water, 0, n - 1), axis)
        after = np.take_along_axis(heights, np.clip(next_water, 0, n - 1), axis)
        if not level:
            gap &= before != after
        t = (index - prev_water) / np.maximum(span, 1)
        filled = np.where(gap, np.maximum(filled, before + (after - before) * t), filled)
    out = heights.copy()
    fill = np.isfinite(filled)
    out[fill] = filled[fill]
    return out


def nonna_coverage(name, bounds, path, wait=NONNA_RETRY_WAIT_S):
    """Where the coverage has data over `bounds`; its heights (negative
    under water) are left at `path` on its own cells. The service answers
    an overloaded request with an exception report, not an error status,
    and refuses GitHub's runners now and then with a 403 that the same
    request from elsewhere never gets, so a 403 is waited out too."""
    west, south, east, north = bounds
    url = (
        f'{NONNA_WCS}&coverageId={urllib.parse.quote(f"nonna__NONNA {name} Coverage")}'
        f'&subset=Long({west:.6f},{east:.6f})&subset=Lat({south:.6f},{north:.6f})'
    )
    for attempt in range(NONNA_ATTEMPTS):
        if attempt:
            time.sleep(wait * attempt)
        try:
            save_url(url, path, timeout=900)
        except (OSError, http.client.HTTPException) as error:
            refused = isinstance(error, urllib.error.HTTPError) and error.code == 403
            if shom.is_client_error(error) and not refused:
                raise
            print(f'NONNA-{name} {bounds}: {error} ({url})', flush=True)
            continue
        try:
            ds = gdal.Open(path, gdal.GA_Update)
        except RuntimeError:
            with open(path, 'rb') as fh:
                print(f'NONNA-{name} {bounds}: {fh.read(600)!r}', flush=True)
            continue
        band = ds.GetRasterBand(1)
        heights = band.ReadAsArray()
        nodata = band.GetNoDataValue()
        data = np.isfinite(heights) & (heights != nodata if nodata is not None else True)
        heights, data = close_seams(heights, data)
        band.WriteArray(heights)
        ds = None
        return data
    raise ServiceDown(
        f"CHS's NONNA service gave no NONNA-{name} coverage for {bounds} after {NONNA_ATTEMPTS} attempts;"
        ' the region is not built until it answers again'
    )


def nonna_tiles(bounds, tile_deg):
    minlon, minlat, maxlon, maxlat = bounds
    for s in np.arange(math.floor(minlat / tile_deg) * tile_deg, maxlat, tile_deg):
        for w in np.arange(math.floor(minlon / tile_deg) * tile_deg, maxlon, tile_deg):
            yield round(float(s), 6), round(float(w), 6)


def fetch_nonna(bounds, target, tmp):
    """CHS's NONNA models, the shoalest sample in each cell; drying banks
    are kept, land above them left to the land data."""
    written = set()
    present = None
    for name, step, tile_deg in NONNA_COVERAGES:
        found = []
        margin = NONNA_FILL_CELLS if name == '100' else 0
        for s, w in nonna_tiles(bounds, tile_deg):
            if present is not None and not any(ps <= s < ps + pdeg and pw <= w < pw + pdeg for ps, pw, pdeg in present):
                continue
            raw = os.path.join(tmp, 'nonna.tif')
            m = margin * step
            data = nonna_coverage(name, (w - m, s - m, w + tile_deg + m, s + tile_deg + m), raw)
            if not data.any():
                continue
            found.append((s, w, tile_deg))
            cells = round(tile_deg / step)
            # The service's cells are Mercator ones; the shoalest sample in each chart cell.
            warped = gdal.Warp(
                '',
                raw,
                format='MEM',
                dstSRS='EPSG:4326',
                outputBounds=(w - m, s - m, w + tile_deg + m, s + tile_deg + m),
                width=cells + 2 * margin,
                height=cells + 2 * margin,
                resampleAlg='max',
                dstNodata=EMODNET_NODATA,
            )
            heights = warped.GetRasterBand(1).ReadAsArray()
            warped = None
            if margin:
                heights = fill_between_lines(heights, EMODNET_NODATA, NONNA_FILL_CELLS)
                heights = heights[margin:-margin, margin:-margin]
            heights[heights > EMODNET_MAX_HEIGHT_M] = EMODNET_NODATA
            if not (heights != EMODNET_NODATA).any():
                continue
            path = os.path.join(target, f'nonna_{name}m_{s:+08.3f}_{w:+09.3f}.tif')
            out = gdal.GetDriverByName('GTiff').Create(
                path + '.part', cells, cells, 1, gdal.GDT_Float32, ['COMPRESS=DEFLATE', 'PREDICTOR=3', 'TILED=YES']
            )
            out.SetGeoTransform((w, step, 0.0, s + tile_deg, 0.0, -step))
            out.SetProjection(lat_model.wgs84())
            band = out.GetRasterBand(1)
            band.SetNoDataValue(EMODNET_NODATA)
            band.WriteArray(heights.astype(np.float32))
            out = None
            os.replace(path + '.part', path)
            written.add(path)
        present = found
    # A tile from an earlier run that this one no longer has would still reach the mosaic.
    for path in glob.glob(os.path.join(target, 'nonna_*.tif')):
        if path not in written:
            os.remove(path)


def icgc_model(tmp):
    """The mirrored model, its parts joined in name order and each checked against its digest."""
    repo = os.environ.get('GITHUB_REPOSITORY', 'dirkwa/open-data-charts')
    assets = release_assets(f'https://api.github.com/repos/{repo}/releases/tags/{ICGC_RELEASE}')
    parts = sorted(name for name in assets if name.startswith(ICGC_FILE + '.part'))
    if not parts:
        raise RuntimeError(f'the release {ICGC_RELEASE} has no parts of {ICGC_FILE}')
    model = os.path.join(tmp, ICGC_FILE)
    with open(model, 'wb') as joined:
        for name in parts:
            part = os.path.join(tmp, name)
            save_square(*assets[name], part)
            with open(part, 'rb') as fh:
                shutil.copyfileobj(fh, joined, CHUNK)
            os.remove(part)
    return model


def fetch_icgc(bounds, target, tmp):
    """The model's shoalest value in each cell, so a shoal never reads
    deeper than the model has it, moved to LAT; the region's own EMODnet
    stands beyond it."""
    minlon, minlat, maxlon, maxlat = ICGC_BOUNDS
    covered = (max(bounds[0], minlon), max(bounds[1], minlat), min(bounds[2], maxlon), min(bounds[3], maxlat))
    if covered[0] >= covered[2] or covered[1] >= covered[3]:
        return
    separation = msl_separation(bounds, tmp)
    model = icgc_model(tmp)
    for s, w in ICGC_GRID.chunks(covered):
        path = os.path.join(target, f'icgc_{s:+03d}_{w:+04d}.tif')
        lat_model.write_chunk(model, separation, None, ICGC_GRID, s, w, path, depths=False, resample='max')
    os.remove(model)


def fetch_rion(bounds, target, tmp):
    """The survey's shoalest metre in each chart cell, moved to LAT; the
    region's EMODnet stands beyond it."""
    minlon, minlat, maxlon, maxlat = RION_BOUNDS
    covered = (max(bounds[0], minlon), max(bounds[1], minlat), min(bounds[2], maxlon), min(bounds[3], maxlat))
    if covered[0] >= covered[2] or covered[1] >= covered[3]:
        return
    separation = msl_separation(bounds, tmp)
    model = os.path.join(tmp, 'rion.tif')
    save_url(RION_URL, model)
    for s, w in RION_GRID.chunks(covered):
        path = os.path.join(target, f'rion_{s:+03d}_{w:+04d}.tif')
        lat_model.write_chunk(model, separation, None, RION_GRID, s, w, path, depths=False, resample='max')
    os.remove(model)


def ih_tejo_model(tmp):
    """The mirrored model, checked against its digest."""
    repo = os.environ.get('GITHUB_REPOSITORY', 'dirkwa/open-data-charts')
    assets = release_assets(f'https://api.github.com/repos/{repo}/releases/tags/{IH_RELEASE}')
    if IH_TEJO_FILE not in assets:
        raise RuntimeError(f'the release {IH_RELEASE} has no {IH_TEJO_FILE}')
    model = os.path.join(tmp, IH_TEJO_FILE)
    save_square(*assets[IH_TEJO_FILE], model)
    return model


def fetch_ih_tejo(bounds, target, tmp):
    """The model's shoalest value in each cell; the region's EMODnet stands
    beyond it, and IH's EMODnet DTMs over it where they reach."""
    minlon, minlat, maxlon, maxlat = IH_TEJO_BOUNDS
    covered = (max(bounds[0], minlon), max(bounds[1], minlat), min(bounds[2], maxlon), min(bounds[3], maxlat))
    if covered[0] >= covered[2] or covered[1] >= covered[3]:
        return
    model = ih_tejo_model(tmp)
    for s, w in IH_GRID.chunks(covered):
        path = os.path.join(target, f'ih_{s:+03d}_{w:+04d}.tif')
        lat_model.write_chunk(model, None, None, IH_GRID, s, w, path, depths=False, resample='max')
    os.remove(model)


def fetch_vanern(bounds, target, tmp):
    """The lake's depths as heights on its mean level, the datum of a region
    that charts it; no data beyond the lake."""
    minlon, minlat, maxlon, maxlat = VANERN_BOUNDS
    covered = (max(bounds[0], minlon), max(bounds[1], minlat), min(bounds[2], maxlon), min(bounds[3], maxlat))
    if covered[0] >= covered[2] or covered[1] >= covered[3]:
        return
    model = os.path.join(tmp, 'vanern.tif')
    save_url(VANERN_URL, model)
    for s, w in VANERN_GRID.chunks(covered):
        path = os.path.join(target, f'vanern_{s:+03d}_{w:+04d}.tif')
        lat_model.write_chunk(model, None, None, VANERN_GRID, s, w, path)
    os.remove(model)


def msl_lat_surface(tmp):
    """The released surface, checked against its digest."""
    repo = os.environ.get('GITHUB_REPOSITORY', 'dirkwa/open-data-charts')
    assets = release_assets(f'https://api.github.com/repos/{repo}/releases/tags/{msl_lat.RELEASE}')
    if msl_lat.FILE not in assets:
        raise RuntimeError(f'the release {msl_lat.RELEASE} has no {msl_lat.FILE}')
    path = os.path.join(tmp, msl_lat.FILE)
    save_square(*assets[msl_lat.FILE], path)
    return path


def srvh_separation(tmp):
    asc = os.path.join(tmp, 'srvh-lato.asc')
    save_url(msl_lat.SRVH_URL, asc)
    return msl_lat.spain(asc, tmp)


def msl_separation(bounds, tmp):
    """Mean sea level above LAT over `bounds`: SRVH's in Spanish waters,
    BathyElli's in French ones, the released surface's elsewhere. Built
    once per run."""
    path = os.path.join(tmp, msl_lat.SEPARATION_FILE)
    if not os.path.exists(path):
        nationals = []
        if overlaps(bounds, msl_lat.SRVH_BOUNDS):
            nationals.append(srvh_separation(tmp))
        if overlaps(bounds, litto3d.SURFACE_BOUNDS):
            nationals.append(msl_lat.france(tmp))
        msl_lat.separation(msl_lat_surface(tmp), bounds, path, nationals)
    return path


def asc_on_lat(path, separation):
    """A Shom grid on mean sea level (heights, negative under water) moved
    to chart datum in place; cells without a separation are dropped."""
    ds = gdal.Open(path)
    band = ds.GetRasterBand(1)
    nodata = band.GetNoDataValue()
    heights = band.ReadAsArray().astype('float32')
    gt = ds.GetGeoTransform()
    bounds = (gt[0], gt[3] + gt[5] * ds.RasterYSize, gt[0] + gt[1] * ds.RasterXSize, gt[3])
    sep = msl_lat.on_grid(separation, bounds, ds.RasterXSize, ds.RasterYSize)
    on_lat = (heights != nodata) & (sep != lat_model.NODATA)
    mem = gdal.GetDriverByName('MEM').Create('', ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Float32)
    mem.SetGeoTransform(gt)
    out = mem.GetRasterBand(1)
    out.SetNoDataValue(nodata)
    out.WriteArray(np.where(on_lat, heights + sep, nodata))
    ds = None
    gdal.GetDriverByName('AAIGrid').CreateCopy(path + '.part', mem, options=['DECIMAL_PRECISION=3'])
    os.replace(path + '.part', path)


def lake_grids(inputs):
    dem = os.path.join(inputs, 'dem')
    return sorted(path for name in LAKE_MODELS for path in glob.glob(os.path.join(dem, f'{name}_*.tif')))


def mapa_pages(bounds):
    """The contours reaching `bounds`, a page of the service at a time."""
    w, s, e, n = bounds
    start = 0
    while True:
        url = MAPA_ITEMS.format(limit=MAPA_PAGE, start=start, w=w, s=s, e=e, n=n)
        with shom.get(url, timeout=600) as response:
            page = json.load(response)
        features, matched = page['features'], page['numberMatched']
        # The limit only caps a page, so the next one starts after what came.
        start += len(features)
        if features:
            yield features
        # The service answers a start past the end with the first page again.
        if start >= matched:
            return
        if not features:
            raise RuntimeError(f'MAPA answered {start} of {matched} contours for {bounds}')


def rasterize_mapa(ds, bounds, tmp):
    """Burns every contour into `ds`; a cell two contours touch keeps the
    shoaler. Whether any contour reached it."""
    band = ds.GetRasterBand(1)
    heights = band.ReadAsArray()
    found = False
    for page in mapa_pages(bounds):
        contours = os.path.join(tmp, 'mapa.geojson')
        # A later feature burns over an earlier one, so the shoalest goes last.
        page = sorted(page, key=lambda feature: feature['properties']['contour'])
        with open(contours, 'w', encoding='utf-8') as fh:
            json.dump({'type': 'FeatureCollection', 'features': page}, fh)
        band.Fill(EMODNET_NODATA)
        gdal.Rasterize(ds, contours, attribute='contour', allTouched=True)
        os.remove(contours)
        burnt = band.ReadAsArray()
        both = (heights != EMODNET_NODATA) & (burnt != EMODNET_NODATA)
        heights = np.where(both, np.maximum(heights, burnt), np.where(burnt != EMODNET_NODATA, burnt, heights))
        found = True
    band.WriteArray(heights)
    return found


def fetch_mapa(bounds, target, tmp, land_path):
    """The contours on the grid, moved to LAT, with the water between two
    contours of different depths interpolated. Land stops the interpolation,
    so it never reaches across a headland into the next bay."""
    separation = msl_separation(bounds, tmp)
    grid = MAPA_GRID
    pad = MAPA_FILL_CELLS
    margin = pad * grid.step
    cells = round(grid.chunk_deg / grid.step)
    size = cells + 2 * pad
    written = set()
    for s, w in grid.chunks(bounds):
        path = os.path.join(target, f'mapa_{s:+03d}_{w:+04d}.tif')
        box = (w - margin, s - margin, w + grid.chunk_deg + margin, s + grid.chunk_deg + margin)
        ds = gdal.GetDriverByName('MEM').Create('', size, size, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((box[0], grid.step, 0.0, box[3], 0.0, -grid.step))
        ds.SetProjection(lat_model.wgs84())
        band = ds.GetRasterBand(1)
        band.Fill(EMODNET_NODATA)
        if not rasterize_mapa(ds, box, tmp):
            continue
        heights = band.ReadAsArray()
        sep = lat_model.warp(separation, grid, s, w, 'bilinear', pad)
        # Without a separation the contour is on another datum: the region's model stands.
        on_lat = (heights != EMODNET_NODATA) & (sep != lat_model.NODATA)
        band.WriteArray(np.where(on_lat, heights + sep, EMODNET_NODATA))
        gdal.Rasterize(ds, land_path, burnValues=[EMODNET_MAX_HEIGHT_M])
        heights = fill_between_lines(band.ReadAsArray(), EMODNET_NODATA, MAPA_FILL_CELLS, level=False)
        ds = None
        heights[heights >= 0] = EMODNET_NODATA  # the land data charts the land
        heights = heights[pad:-pad, pad:-pad]
        if not (heights != EMODNET_NODATA).any():
            continue
        out = gdal.GetDriverByName('GTiff').Create(
            path + '.part', cells, cells, 1, gdal.GDT_Float32, ['COMPRESS=DEFLATE', 'PREDICTOR=3', 'TILED=YES']
        )
        out.SetGeoTransform((w, grid.step, 0.0, s + grid.chunk_deg, 0.0, -grid.step))
        out.SetProjection(lat_model.wgs84())
        band = out.GetRasterBand(1)
        band.SetNoDataValue(EMODNET_NODATA)
        band.WriteArray(heights)
        out = None
        os.replace(path + '.part', path)
        written.add(path)
    for path in glob.glob(os.path.join(target, 'mapa_*.tif')):
        if path not in written:
            os.remove(path)


def fetch_dem(region, out):
    target = os.path.join(out, 'dem')
    os.makedirs(target, exist_ok=True)
    dates = {}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        for dem in region.get('dem', []):
            if dem.get('source') == 'emodnet':
                fetch_emodnet(fetch_bounds(region), target, dem.get('microtidal', False))
                continue
            if dem.get('source') == 'emodnet-hr':
                fetch_emodnet_hr(dem['dtms'], target, tmp)
                continue
            if dem.get('source') == 'ddm':
                dates['ddm'] = fetch_ddm(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'vaklodingen':
                fetch_vaklodingen(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'bsh':
                fetch_bsh(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'wsv':
                fetch_wsv(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'kartverket':
                fetch_kartverket(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'infomar':
                fetch_infomar(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'nonna':
                fetch_nonna(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'icgc':
                fetch_icgc(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'rion-antirion':
                fetch_rion(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'ih-tejo':
                fetch_ih_tejo(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'svar-vanern':
                fetch_vanern(fetch_bounds(region), target, tmp)
                continue
            if dem.get('source') == 'mapa':
                land = os.path.join(out, 'land.gpkg')
                fetch_mapa(fetch_bounds(region), target, tmp, land)
                continue
            if dem.get('source') == 'ausseabed':
                fetch_ausseabed(fetch_bounds(region), target, tmp, dem.get('national', False))
                continue
            survey = {'group': dem['group'], 'name': dem['prepackage']}
            extracted = os.path.join(tmp, 'shom-dem')
            for item in shom.list_files(survey):
                archive = os.path.join(tmp, item['fileName'])
                shom.download(shom.file_url(survey, item['fileName']), archive, item['fileSize'], item['fileMd5'])
                subprocess.run(
                    ['7z', 'e', '-y', f'-o{extracted}', archive, '*.asc', '-r'], check=True, stdout=subprocess.DEVNULL
                )
                os.remove(archive)
            for path in sorted(glob.glob(os.path.join(extracted, '*.asc'))):
                if dem.get('msl', False):
                    asc_on_lat(path, msl_separation(fetch_bounds(region), tmp))
                os.replace(path, os.path.join(target, os.path.basename(path)))
    if dates:
        with open(os.path.join(out, attribution.DATES_FILE), 'w', encoding='utf-8') as fh:
            json.dump(dates, fh)
    print('dem:', sorted(os.listdir(target)), flush=True)


def download_extract(alternatives, path, wait=OSM_RETRY_WAIT_S, downloaded=()):
    """Downloads the first alternative that answers to path and returns its
    URL, or returns None when the next one to try is already in downloaded:
    several county extracts fall back to the same country extract."""
    for attempt in range(OSM_ATTEMPTS):
        if attempt:
            time.sleep(wait * attempt)
        for url in alternatives:
            if url in downloaded:
                return None
            try:
                save_url(url, path)
                return url
            except (OSError, urllib.error.URLError) as exc:
                print(f'osm: {url} failed ({exc})', flush=True)
    raise RuntimeError(f'no OSM extract could be downloaded from {alternatives}')


# Below the size of any feature, so only a blank export is read through.
EMPTY_EXPORT_MAX_BYTES = 16


def export_filtered(extract, rules, target, tmp, areas_only=False):
    filtered = os.path.join(tmp, 'filtered.osm.pbf')
    subprocess.run(['osmium', 'tags-filter', '-O', '-o', filtered, extract, *rules], check=True)
    subprocess.run(
        [
            'osmium',
            'export',
            '-O',
            '-f',
            'geojsonseq',
            '--add-unique-id=type_id',
            '-x',
            'print_record_separator=false',
            *(['--geometry-types=polygon'] if areas_only else []),
            '-o',
            target,
            filtered,
        ],
        check=True,
    )
    # With nothing to export osmium still writes a newline, which a reader
    # of one feature a line takes for a feature.
    if os.path.getsize(target) <= EMPTY_EXPORT_MAX_BYTES:
        with open(target, 'rb+') as fh:
            if not fh.read().strip():
                fh.truncate(0)


def merge_extracts(parts, extract, tmp):
    if len(parts) == 1:
        os.replace(parts[0], extract)
        return
    merged = os.path.join(tmp, 'merged.osm.pbf')
    subprocess.run(['osmium', 'merge', '-O', '-o', merged, *parts], check=True)
    # Extracts cut at different times can hold different versions of an
    # object on their shared border, and merge keeps both; osmium export
    # refuses such a file. time-filter keeps each object's newest version.
    subprocess.run(['osmium', 'time-filter', '-O', '-o', extract, merged], check=True)
    os.remove(merged)


def fetch_osm(region, out):
    """region['osm']: the extracts covering the region, each a list of
    alternative URLs for the same extract."""
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        parts, downloaded = [], set()
        for i, alternatives in enumerate(region['osm']):
            part = os.path.join(tmp, f'part{i}.osm.pbf')
            url = download_extract(alternatives, part, downloaded=downloaded)
            if url is not None:
                parts.append(part)
                downloaded.add(url)
        extract = os.path.join(tmp, 'extract.osm.pbf')
        merge_extracts(parts, extract, tmp)
        exported = os.path.join(tmp, 'exported.geojsonseq')
        export_filtered(extract, osm.OSMIUM_FILTER, exported, tmp)
        target = os.path.join(out, 'water.geojsonseq')
        export_filtered(extract, osm.WATER_FILTER, target + '.part', tmp, areas_only=True)
        os.replace(target + '.part', target)
        target = os.path.join(out, 'seamarks.geojsonseq')
        seamark_filter = seamark_filter_of(region)
        if seamark_filter:
            export_filtered(extract, seamark_filter, target + '.part', tmp)
            os.replace(target + '.part', target)
        elif os.path.exists(target):
            os.remove(target)
        bounds = fetch_bounds(region)
        near = near_sea(os.path.join(out, 'land.gpkg'), bounds)
        target = os.path.join(out, 'osm.geojsonseq')
        water = osm.water_boxes(os.path.join(out, 'water.geojsonseq'))
        kept, dropped = osm.drop_inland_buildings(exported, target, near, bounds, NEAR_SEA_STEP, water)
        print(f'osm: {kept} features kept, {dropped} inland buildings, power lines, weirs and dams dropped', flush=True)


def seamark_filter_of(region):
    """The osmium filter of the OSM seamarks a region charts: all of them
    with `openseamap`, only bridges, overhead cables and pipelines, locks
    and gates, wind turbines, harbours and small craft facilities, with
    `openseamap-structures`, none otherwise."""
    sources = region.get('sources', [])
    if 'openseamap' in sources:
        return osm.SEAMARK_FILTER
    if 'openseamap-structures' in sources:
        return osm.STRUCTURE_FILTER
    return None


def near_sea(land_path, bounds):
    """Cells of NEAR_SEA_STEP within NEAR_SEA_CELLS of a cell holding sea,
    over bounds (row 0 at the top). A cell holds sea when its centre is off
    land or a coastline crosses it, so inlets narrower than a cell count."""
    minlon, minlat, maxlon, maxlat = bounds
    ncols = math.ceil((maxlon - minlon) / NEAR_SEA_STEP)
    nrows = math.ceil((maxlat - minlat) / NEAR_SEA_STEP)
    land_ds = gdal.OpenEx(land_path, gdal.OF_VECTOR)
    land = land_ds.GetLayer(0)
    coast_ds = gdal.GetDriverByName('MEM').CreateVector('')
    coast = coast_ds.CreateLayer('coast', geom_type=ogr.wkbMultiLineString)
    for feature in land:
        line = ogr.Feature(coast.GetLayerDefn())
        line.SetGeometry(feature.GetGeometryRef().Boundary())
        coast.CreateFeature(line)

    def burn(layer, options=None):
        raster = gdal.GetDriverByName('MEM').Create('', ncols, nrows, 1, gdal.GDT_Byte)
        raster.SetGeoTransform((minlon, NEAR_SEA_STEP, 0.0, maxlat, 0.0, -NEAR_SEA_STEP))
        gdal.RasterizeLayer(raster, [1], layer, burn_values=[1], options=options or [])
        return raster.GetRasterBand(1).ReadAsArray() == 1

    land.ResetReading()
    near = ~burn(land) | burn(coast, ['ALL_TOUCHED=TRUE'])
    for _ in range(NEAR_SEA_CELLS):
        grown = near.copy()
        grown[1:] |= near[:-1]
        grown[:-1] |= near[1:]
        grown[:, 1:] |= near[:, :-1]
        grown[:, :-1] |= near[:, 1:]
        near = grown
    return near


def fetch_land(region, out):
    minlon, minlat, maxlon, maxlat = fetch_bounds(region)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        archive = os.path.join(tmp, 'land.zip')
        save_url(LAND_POLYGONS, archive, timeout=1800)
        target = os.path.join(out, 'land.gpkg')
        subprocess.run(
            [
                'ogr2ogr',
                '-overwrite',
                '-f',
                'GPKG',
                '-nln',
                'land',
                '-spat',
                str(minlon),
                str(minlat),
                str(maxlon),
                str(maxlat),
                target + '.part.gpkg',
                f'/vsizip/{archive}/{LAND_POLYGONS_SHP}',
            ],
            check=True,
        )
        os.replace(target + '.part.gpkg', target)


def copernicus_name(lat, lon):
    ns = f'N{lat:02d}' if lat >= 0 else f'S{-lat:02d}'
    ew = f'E{lon:03d}' if lon >= 0 else f'W{-lon:03d}'
    return f'Copernicus_DSM_COG_10_{ns}_00_{ew}_00_DEM'


def fetch_relief(region, out):
    minlon, minlat, maxlon, maxlat = fetch_bounds(region)
    target = os.path.join(out, 'relief')
    os.makedirs(target, exist_ok=True)
    for lat in range(math.floor(minlat), math.ceil(maxlat)):
        for lon in range(math.floor(minlon), math.ceil(maxlon)):
            name = copernicus_name(lat, lon)
            try:
                save_url(COPERNICUS.format(n=name), os.path.join(target, name + '.tif'))
            except urllib.error.HTTPError as exc:
                if exc.code not in (403, 404):  # all-sea tiles do not exist
                    raise


def etopo_name(top, left):
    ns = f'N{top:02d}' if top >= 0 else f'S{-top:02d}'
    ew = f'E{left:03d}' if left >= 0 else f'W{-left:03d}'
    return ns + ew


def fetch_etopo(region, out):
    """The ETOPO tiles under the region's units, each named after its
    north-west corner; none where charts give the depths."""
    minlon, minlat, maxlon, maxlat = fetch_bounds(region)
    m, step = build_unit.ETOPO_MARGIN_DEG, ETOPO_TILE_DEG
    tops = range(math.ceil((maxlat + m) / step) * step, math.floor((minlat - m) / step) * step, -step)
    lefts = range(math.floor((minlon - m) / step) * step, math.ceil((maxlon + m) / step) * step, step)
    names = {etopo_name(top, left) + '.tif' for top in tops for left in lefts}
    if CHART_SOURCES & set(region.get('sources', [])):
        names = set()
    target = os.path.join(out, 'etopo')
    os.makedirs(target, exist_ok=True)
    for stale in set(os.listdir(target)) - names:
        os.remove(os.path.join(target, stale))
    for name in sorted(names - set(os.listdir(target))):
        save_url(ETOPO.format(n=name.removesuffix('.tif')), os.path.join(target, name))
    print('etopo:', sorted(names), flush=True)


def arcgis_features(url, where, bbox):
    meta = shom.get_json(f'{url}?f=json')
    features = []
    while True:
        params = {
            'where': where,
            'geometry': ','.join(map(str, bbox)),
            'geometryType': 'esriGeometryEnvelope',
            'inSR': 4326,
            'outSR': 4326,
            'outFields': '*',
            'f': 'geojson',
            'orderByFields': meta.get('objectIdField') or 'objectid',
            'resultOffset': len(features),
            'resultRecordCount': ARCGIS_PAGE,
        }
        page = shom.get_json(f'{url}/query?{urllib.parse.urlencode(params)}', timeout=180)
        batch = page.get('features') or []
        features.extend(batch)
        more = page.get('exceededTransferLimit') or (page.get('properties') or {}).get('exceededTransferLimit')
        if not batch or not more:
            return meta, features


def fetch_arcgis(region, out):
    for layer in region.get('arcgis', []):
        meta, features = arcgis_features(layer['url'], layer.get('where', '1=1'), fetch_bounds(region))
        save_json(
            os.path.join(out, layer['file']),
            {
                'type': 'FeatureCollection',
                'source': layer['url'],
                'copyright': meta.get('copyrightText'),
                'features': features,
            },
        )
        print(f'{len(features):6d}  {layer["file"]}', flush=True)


def aca_request(layer, cql, **params):
    return f'{ACA_WFS}&{urllib.parse.urlencode({"typeNames": layer, "CQL_FILTER": cql, **params})}'


def aca_features(layer, where, w, s, e, n):
    """Every feature of the layer matching where and meeting the box. The
    layer has no key to page in a stable order, so a box with more than
    ACA_PAGE features is split instead, and each answer must hold all the
    features it matched."""
    cql = f"{where} AND BBOX(geom,{w},{s},{e},{n},'EPSG:4326')"
    with shom.get(aca_request(layer, cql, resultType='hits'), timeout=600) as response:
        hits = int(re.search(rb'numberMatched="(\d+)"', response.read()).group(1))
    if hits > ACA_PAGE:
        mx, my = (w + e) / 2, (s + n) / 2
        quarters = ((w, s, mx, my), (mx, s, e, my), (w, my, mx, n), (mx, my, e, n))
        return [f for q in quarters for f in aca_features(layer, where, *q)]
    features = []
    if hits:
        features = shom.get_json(aca_request(layer, cql, count=ACA_PAGE), timeout=600).get('features') or []
    if len(features) != hits:
        raise RuntimeError(f'Allen Coral Atlas answered {len(features)} of {hits} features in {w},{s},{e},{n}')
    return features


def fetch_aca_squares(region, target, layer, where, prefix, shape=None):
    """The layer's features matching where, one file per 1-degree square
    that has any. A feature crossing a square's edge is in both files; the
    builder and the versions read each feature once. The service's feature
    ids change between requests, so the files leave them out and stay the
    same while the atlas does. shape, if given, turns each geometry into
    the one written, or None to leave the feature out."""
    os.makedirs(target)
    minlon, minlat, maxlon, maxlat = fetch_bounds(region)
    total = 0
    for s in range(math.floor(minlat), math.ceil(maxlat)):
        for w in range(math.floor(minlon), math.ceil(maxlon)):
            lines = set()
            for f in aca_features(layer, where, w, s, w + 1, s + 1):
                geometry = shape(f['geometry']) if shape else f['geometry']
                if geometry is None:
                    continue
                record = {
                    'type': 'Feature',
                    'properties': {'class_name': f['properties']['class_name']},
                    'geometry': geometry,
                }
                lines.add(json.dumps(record, separators=(',', ':')))
            if not lines:
                continue
            path = os.path.join(target, f'{prefix}_{s:+03d}_{w:+04d}.geojsonseq')
            with open(path + '.part', 'w', encoding='utf-8') as fh:
                fh.writelines(line + '\n' for line in sorted(lines))
            os.replace(path + '.part', path)
            total += len(lines)
    return total


def class_filter(names):
    return 'class_name IN (' + ','.join(f"'{name}'" for name in names) + ')'


def fetch_aca(region, out):
    """The Allen Coral Atlas reef classes the builder charts as reefs."""
    target = os.path.join(out, 'aca')
    shutil.rmtree(target, ignore_errors=True)
    if 'allen-coral-atlas' not in region.get('sources', []):
        return
    total = fetch_aca_squares(region, target, ACA_GEOMORPHIC, class_filter(build_unit.ACA_WATLEV), 'reefs')
    print(f'aca: {total} reef features in {len(os.listdir(target))} squares', flush=True)


def fetch_aca_benthic(region, out):
    """The Allen Coral Atlas bottom types the builder charts as seabed
    areas, for regions listing allen-coral-atlas-benthic. Patches smaller
    than seabed.MIN_PATCH_KM2 are left at the service."""
    target = os.path.join(out, 'aca-benthic')
    shutil.rmtree(target, ignore_errors=True)
    if 'allen-coral-atlas-benthic' not in region.get('sources', []):
        return
    where = f'{class_filter(seabed.ACA_CLASSES)} AND area_sqkm >= {seabed.MIN_PATCH_KM2}'
    total = fetch_aca_squares(region, target, ACA_BENTHIC, where, 'benthic', seabed.outline)
    print(f'aca-benthic: {total} bottom type patches in {len(os.listdir(target))} squares', flush=True)


ACA_DEPTH_RELEASE = 'https://api.github.com/repos/{repo}/releases/tags/' + aca_depth.RELEASE


def release_assets(url):
    """Asset name -> (download URL, 'sha256:<hex>'), or {} while the release does not exist."""
    token = os.environ.get('GITHUB_TOKEN')
    headers = {'Accept': 'application/vnd.github+json', **({'Authorization': f'Bearer {token}'} if token else {})}
    try:
        with shom.get(url, headers=headers) as response:
            release = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {}
        raise
    # Listed from the release's own asset list, which pages.
    assets, page = {}, 1
    while True:
        with shom.get(f'{release["assets_url"]}?per_page=100&page={page}', headers=headers) as response:
            listed = json.load(response)
        # An asset still uploading is listed too, but cannot be downloaded whole yet.
        assets.update(
            {
                a['name']: (a['browser_download_url'], a.get('digest'))
                for a in listed
                if a.get('state', 'uploaded') == 'uploaded' and a.get('size', 1) > 0
            }
        )
        if len(listed) < 100:
            return assets
        page += 1


def aca_depth_assets(release, names):
    """Download URL and digest of each listed square among names."""
    listed = release_assets(release)
    assets = {}
    for name in names:
        # While aca-depth.yml replaces a square, it may be listed only as next-<square>.
        found = listed.get(name) or listed.get(f'next-{name}')
        if found:
            assets[name] = found
    return assets


# A square replaced while a fetch lists and downloads it can move on more than once.
SQUARE_FETCH_ATTEMPTS = 3


class DigestMismatch(OSError):
    pass


def save_square(url, digest, path):
    """Replaces the square at path only with a download that matches its digest:
    a connection closing early can end a download without an error."""
    if not digest:
        raise DigestMismatch(f'{url}: the release lists no digest to check the download against')
    save_url(url, path + '.new')
    if f'sha256:{sha256_of(path + ".new")}' != digest:
        os.remove(path + '.new')
        raise DigestMismatch(f'{url}: the download does not match {digest}')
    os.replace(path + '.new', path)


def fetch_aca_depth(region, out):
    """The satellite-derived bathymetry squares under the region's units,
    for regions charting Allen Coral Atlas reefs."""
    target = os.path.join(out, 'aca-depth')
    assets = {}
    if 'allen-coral-atlas' in region.get('sources', []):
        repo = os.environ.get('GITHUB_REPOSITORY', 'dirkwa/open-data-charts')
        release = ACA_DEPTH_RELEASE.format(repo=repo)
        minlon, minlat, maxlon, maxlat = fetch_bounds(region)
        names = {
            aca_depth.square_name(s, w)
            for s in range(math.floor(minlat), math.ceil(maxlat))
            for w in range(math.floor(minlon), math.ceil(maxlon))
        }
        assets = aca_depth_assets(release, names)
    os.makedirs(target, exist_ok=True)
    for stale in set(os.listdir(target)) - set(assets):
        os.remove(os.path.join(target, stale))
    for name in sorted(assets):
        url, digest = assets[name]
        path = os.path.join(target, name)
        if os.path.exists(path) and f'sha256:{sha256_of(path)}' == digest:
            continue
        for attempt in range(SQUARE_FETCH_ATTEMPTS):
            try:
                save_square(url, digest, path)
                break
            except (urllib.error.HTTPError, DigestMismatch) as error:
                # An import may have replaced the square since it was listed: list it again.
                missing = isinstance(error, urllib.error.HTTPError)
                if (missing and error.code != 404) or attempt == SQUARE_FETCH_ATTEMPTS - 1:
                    raise
                relisted = aca_depth_assets(release, [name]).get(name)
                # A 404 can come between deleting a square and renaming its replacement
                # into place, which may list the same URL and digest again.
                if relisted is None or (relisted == (url, digest) and not missing):
                    raise
                url, digest = relisted
    print('aca-depth:', sorted(assets), flush=True)


def fetch_seagrass(region, out):
    target = os.path.join(out, 'seagrass.geojsonseq')
    if 'emodnet-seagrass' not in region.get('sources', []):
        if os.path.exists(target):
            os.remove(target)
        return
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        archive = os.path.join(tmp, 'seagrass.zip')
        save_url(seagrass.URL, archive, timeout=1800)
        # Read in place, the archive would be inflated again from the start
        # for every feature the spatial filter seeks to.
        stem = os.path.splitext(seagrass.SHAPEFILE)[0]
        with zipfile.ZipFile(archive) as zf:
            for name in zf.namelist():
                if os.path.splitext(name)[0] == stem:
                    zf.extract(name, tmp)
        os.remove(archive)
        count = seagrass.write(os.path.join(tmp, seagrass.SHAPEFILE), target, fetch_bounds(region))
    print(f'seagrass: {count} meadows', flush=True)


def fetch_dep_depth(region, out):
    """Digital Earth Pacific's satellite-derived bathymetry squares over the
    region's units, for regions listing digital-earth-pacific."""
    target = os.path.join(out, 'dep-depth')
    if 'digital-earth-pacific' not in region.get('sources', []):
        shutil.rmtree(target, ignore_errors=True)
        return
    names = dep_depth.cut(dep_depth.search(fetch_bounds(region)), target, save_url)
    print('dep-depth:', names, flush=True)


FETCHERS = {
    'wfs': fetch_wfs,
    'human-activities': fetch_human_activities,
    'chart': fetch_chart,
    'his': fetch_his,
    'ihm-lights': fetch_ihm_lights,
    'ihm-cables': fetch_ihm_cables,
    'ihm-exercise-areas': fetch_ihm_exercise_areas,
    'fis': fetch_fis,
    'aquaculture': fetch_aquaculture,
    'restrictions': fetch_restrictions,
    'navigator': fetch_navigator,
    'wrecks': fetch_wrecks,
    'dem': fetch_dem,
    'land': fetch_land,
    'osm': fetch_osm,
    'relief': fetch_relief,
    'etopo': fetch_etopo,
    'arcgis': fetch_arcgis,
    'aca': fetch_aca,
    'aca-benthic': fetch_aca_benthic,
    'aca-depth': fetch_aca_depth,
    'seagrass': fetch_seagrass,
    'dep-depth': fetch_dep_depth,
}


def uses_land(region):
    return any(dem.get('source') == 'mapa' for dem in region.get('dem', []))


def main():
    region_path, out, *names = sys.argv[1:]
    with open(region_path, encoding='utf-8') as fh:
        region = json.load(fh)
    os.makedirs(out, exist_ok=True)
    names = list(names or FETCHERS)
    # near_sea and the MAPA contours read the land.
    readers = [name for name in names if name == 'osm' or (name == 'dem' and uses_land(region))]
    if readers and ('land' in names or not os.path.exists(os.path.join(out, 'land.gpkg'))):
        if 'land' in names:
            names.remove('land')
        names.insert(names.index(readers[0]), 'land')
    mirror = input_mirror.Mirror.from_env(os.path.splitext(os.path.basename(region_path))[0], out)
    for name in names:
        print(f'== {name}', flush=True)
        try:
            mirror.run(name, lambda name=name: FETCHERS[name](region, out))
        except ServiceDown as error:
            print(f'::error::{error}', flush=True)
            sys.exit(1)


if __name__ == '__main__':
    main()
