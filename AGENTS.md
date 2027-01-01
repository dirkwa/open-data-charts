# AGENTS.md

Guidance for AI coding agents and human contributors. `CONTRIBUTING.md` is
the shorter walk-through for people.

## What this is

A data pipeline: GitHub Actions build vector nautical charts from open data
(Shom, EMODnet, LINZ, Gouvernement de la Nouvelle-Calédonie, OpenStreetMap,
Copernicus) as one MBTiles per *unit*, a z9 Web-Mercator tile, and publish
them as release assets with an index on GitHub Pages. The consumer is the "Open Data Charts"
tab of signalk-charts-provider-simple. **Not for navigation**: every chart,
the index and the docs say so.

## Layout

- `regions/<id>.json`: a region's bbox, its sources, its bathymetric
  models (`dem`, none or several: Shom prepackages, or
  `{"source": "emodnet-hr", "dtms": [...]}` for EMODnet's high-resolution DTMs (each an `id`, its `cells_per_degree` and `"heights": true` where its depth columns hold heights, negative below the surface) on top of every other model, the later on top, or
  `{"source": "emodnet"}` for the EMODnet DTM over the region (`"microtidal": true` charts its shore cells, ports included, as unknown depth where no drying bank can be), or
  `{"source": "ddm"}` for Denmark's Depth Model on LAT with EMODnet beyond it and where no LAT separation reaches it, or
  `{"source": "vaklodingen"}` for Rijkswaterstaat's Dutch coastal bathymetry the same way, or
  `{"source": "bsh"}` for BSH's seabed model of German waters, moved from NHN to LAT, on top of the region's earlier models (or EMODnet without them), or
  `{"source": "wsv"}` for WSV's 1 to 5 m models of the Ems, Jade, Weser and Elbe estuaries (DGM-W), cut to where LAT is the chart datum and moved there the same way, no data beyond them so the mosaic lays them over the region's other models, or
  `{"source": "kartverket"}` for Kartverket's Norwegian seabed model, kept on sjøkartnull (Norway's chart datum, LAT or up to 0.3 m below), with EMODnet beyond it, or
  `{"source": "infomar"}` for INFOMAR's Irish bathymetry on LAT, its 25 m and 10 m grids on top of the region's EMODnet, or
  `{"source": "nonna"}` for the Canadian Hydrographic Service's NONNA-100 and NONNA-10 models on chart datum, NONNA-10 on top, water between close NONNA-100 survey lines interpolated, no data beyond them (every region using it carries CHS's clause 7 notice in its attribution, tested), or
  `{"source": "mapa"}` for the Spanish Fisheries Secretariat's 5 m depth contours of the mainland and Balearic shelf (MAPA, CC BY 4.0, from its OGC API - Features), moved from mean sea level to LAT (`odc/msl_lat.py`), gridded with the water between two contours of different depths interpolated and land stopping it, over the region's EMODnet, or
  `{"source": "icgc"}` for ICGC's 1 m topobathymetric model of the Catalan coast, mirrored in the release `icgc` and moved from mean sea level to LAT, beside the region's EMODnet, or
  `{"source": "svar-vanern"}` for Lake Vänern's depths, SMHI's 1977 depth map (Svenskt vattenarkiv) as digitised at 25 m by ericalnemar/vanern-djup, read at a pinned commit, kept on the lake's mean level (the region's `vertical_datum` 24, local datum); a unit whose only water is the lake is charted where it reaches, or
  `{"source": "ih-tejo"}` for the Instituto Hidrográfico's 25 m model of the Tagus estuary, mirrored in the release `ih-models` and kept on Zero Hidrográfico, over the region's EMODnet and under IH's EMODnet DTMs, or
  `{"source": "rion-antirion"}` for the University of Patras' 5 m multibeam model of the Rion-Antirion strait, read from PANGAEA and moved from mean sea level to LAT, beside the region's EMODnet, or
  `{"source": "ausseabed"}` for Geoscience Australia's 30 m AusBathyTopo models of northern Australia, the Torres Strait, the Great Barrier Reef and Bass Strait and the NSW 5 m marine lidar and multibeam model (mirrored in the release `nsw-bathymetry`), each read by range out of its zip and, if projected, warped onto the chart grid, with `"national": true` the 250 m national model under them, moved from mean sea level to LAT with AIMS' lowest predicted tide, only where they reach water shallower than 300 m), the Litto3D products charted over them (`litto3d`, with `shom-litto3d` in its sources), its OpenStreetMap extracts (`osm`, each a
  list of alternative URLs; their water areas are cut out of the land, and with `openseamap` in its sources their seamarks are charted too) and the attribution of its own sources. Adding a
  region starts here; no unit may belong to two regions (tested).
- `odc/attribution.py`: the shared attribution, Shom's for regions built
  from Shom data, plus each region's, with the dates some licences ask for
  (`{name}` in a region's attribution, from the inputs' `dataset-dates.json`).
- `odc/grid.py`: the global 0.000125° chart grid, the z9 units and
  `MAX_ZOOM` (17 for every unit). Every grid computation happens on this
  grid, so neighbouring units agree on their shared edge.
- `odc/shom.py`: Shom's download services (footprints, listings, ranged
  downloads over a few connections).
- `odc/reduce_survey.py`: one survey's XYZ (streamed out of its 7z) to the
  shoalest sounding per grid cell.
- `odc/svdb.py`: BSH's survey database (SVDB) through its public portal,
  for regions listing `bsh-surveys`: each dataset (1 m multibeam grid or
  single-beam lines, CC0) packed by the portal's download service, moved
  from NHN to LAT and reduced like a Shom survey.
- `odc/ausseabed.py`: Geoscience Australia's AusSeabed survey grids, for
  regions listing `ausseabed-surveys`: the CC BY 4.0 surveys of AusSeabed's
  marine data register, their depth GeoTIFFs read by range out of each
  archive, reduced to the shoalest sample per chart grid cell and moved from
  mean sea level to LAT like the AusBathyTopo models.
- `odc/litto3d.py`: Shom and IGN's Litto3D lidar models, for regions
  listing `shom-litto3d` and their products in `litto3d`: each 5 km
  package's finest model, measured nodes only (its source and distance
  masks), moved from NGF to chart datum with Shom's BathyElli surfaces and
  IGN's geoid grids, land above the highest tide left out, reduced like a
  survey.
- `odc/mirror.py`: the survey mirror (Shom's, SVDB's, AusSeabed's, HIS's and Litto3D's), one reduced `.npz` per survey,
  named `<survey>.<md5-12>.npz`, in the draft releases `mirror-0` to
  `mirror-f` by the md5's first digit (GitHub allows 1000 assets per
  release); the draft release `mirror` holds the index.
- `odc/human_activities.py`: EMODnet Human Activities' wind farms,
  platforms, cables, pipelines, military areas, munitions, UKHO
  wrecks, lighthouses, aquaculture, spoil grounds, extraction areas and
  wells, for regions listing `emodnet-human-activities`, as S-57 objects
  that give way to Shom's and a chart's.
- `odc/seamarks.py`: aids to navigation from OpenStreetMap's `seamark:*`
  tags (OpenSeaMap), as S-57 objects, for regions listing `openseamap`
  (those without Shom's WFS, and the Channel and Corsica beside it, where
  an OSM aid gives way to Shom's); the other Shom regions list
  `openseamap-structures` and take only the bridges, overhead cables and
  pipelines, locks and gates, which Shom's WFS lacks, the wind
  turbines it does not chart, and harbours and small craft facilities,
  which give way to Shom's.
- `odc/osm_offshore.py` and `offshore/<id>.json`: a sea's OpenStreetMap
  seamarks, submarine cables, pipelines and wind turbines from the
  Overpass API, as one extract (`<id>.osm.pbf` in the release
  `osm-offshore`) that the sea's regions list beside their country
  extracts, which end about 12 nm offshore.
- `odc/ftia.py`: the Finnish Transport Infrastructure Agency's fairway
  register, for regions listing `ftia-lines`, `ftia-restrictions`,
  `ftia-clearances` and `ftia-aids`, as S-57 objects in the chart squares:
  navigation lines (`RECTRC` with `DRAUGHT` and `FAIRWAY_CLASS`), leading
  lines, restriction areas, bridges at their lowest stated clearance drawn
  across the line under them and named after the register's bridge over
  water near them, opening bridges, locks, and the aids, lights
  and racons in service, which OpenSeaMap's give way to. Lines,
  restrictions and clearances are a contract with signalk-underkeel:
  `tests/data/ftia-contract.json` is a fixture in both repositories.
- `odc/rws_fis.py`: Rijkswaterstaat's Fairway Information Services (FIS,
  CC0) for regions listing `rws-fis`: each bridge opening with its
  clearances above design high water, drawn across the FIS route through
  it (or a point where no route passes), overhead cables and pipes, lock
  chambers, and calling-in points (`RDOCAL`) with their VHF channels;
  OpenSeaMap's give way to the lines and chambers and to a calling-in
  point within 150 m, not to the other points (`fis.geojsonseq`).
- `odc/canada_aquaculture.py`: the marine aquaculture leases of Nova
  Scotia, New Brunswick and British Columbia (each under its province's Open
  Government Licence), for regions listing `canada-aquaculture`: granted
  sites only, as farm outlines (`MARCUL`) that OpenSeaMap's give way to.
- `odc/tasmania_aquaculture.py`: Tasmania's marine farm leases from the
  LIST (CC BY 3.0 AU), for regions listing `tasmania-aquaculture`, as farm
  outlines (`MARCUL`) the same way.
- `odc/gbrmpa.py`: the Great Barrier Reef Marine Park Authority's
  no-anchoring areas of the Whitsundays and Hinchinbrook plans of management
  (CC BY 4.0), for regions listing `gbrmpa-no-anchoring`, as restricted
  areas closed to anchoring (`RESARE`, `RESTRN` 1) that an OpenSeaMap area
  restricting anchoring alone gives way to (`restrictions.geojsonseq`).
- `odc/caib_posidonia.py`: the Balearic Government's posidonia meadows
  where Decree 25/2018 regulates anchoring (CC BY), for regions listing
  `caib-posidonia`, as restricted areas with anchoring restricted
  (`RESARE`, `RESTRN` 2) in `restrictions.geojsonseq`. An OpenSeaMap area
  forbidding anchoring stands beside them.
- `odc/navigator.py`: ProtectedSeas Navigator's verified marine area
  regulations (CC BY 4.0), for regions listing `protectedseas-navigator`
  (every region), from the regional FlatGeobuf extracts of
  dirkwa/restricted-areas-data: the areas closing the water to anchoring,
  entry, transit or stopping, as restricted areas (`RESARE` with `RESTRN` 1,
  7, 25) cut to the water, giving way to a charted area that closes it to as
  much (`navigator.geojsonseq`). Navigator's `restricted` codes are left out,
  except anchoring: an area only restricting it is `RESTRN` 2 from zoom 12,
  its `INFORM` carrying the sentence of its regulations that names anchoring.
  Every protected area (categories 1, 2 and 12), with its regulations, also
  goes to `navigator-sites.geojsonseq` for `odc/s122.py`, which maps them as
  ProtectedSeas' own S-122 encoding does.
- `odc/heritage_wrecks.py`: the Finnish Heritage Agency's register of
  cultural heritage sites (CC BY 4.0), for regions listing
  `museovirasto-wrecks`: its underwater wrecks as wreck points without a
  depth, giving way to a charted wreck within 150 m.
- `odc/ihm_lights.py`: the Instituto Hidrográfico de la Marina's List of
  Lights from its WFS (CC BY 4.0), for regions listing `ihm-lights`: one
  S-57 LIGHTS per sector, lights out of service left out; an OSM light
  within 100 m of a listed one, in service or not, gives way to it, its
  structure stays, and EMODnet's lighthouses give way to the list as to
  OSM.
- `odc/ihm_cables.py`: the Instituto Hidrográfico de la Marina's
  submarine cables and cable areas from its ENC WFS (CC BY 4.0), for
  regions listing `ihm-cables`, each usage band's at its zooms, giving way
  to a larger-scale band where the ENC catalogue has a cell of it; inside
  IHM's cells EMODnet's and OpenSeaMap's cables give way to its.
- `odc/ihm_exercise_areas.py`: the Spanish Navy's exercise areas from
  IHM's carta OF WFS (CC BY 4.0), for regions listing `ihm-exercise-areas`:
  those in force as `MIPARE`, a former explosives dump as `DMPGRD`;
  EMODnet's and OpenSeaMap's outlines of the class give way to them.
- `odc/vta_his.py`: the Estonian Transport Administration's rocks, wrecks
  and obstructions from its HIS WFS (GML on EPSG:3301, at most 10000
  objects a request, so asked box by box), as S-57 points, for regions
  listing `vta-his`; rocks thinned per zoom like soundings.
- `odc/his_depth.py`: the same administration's spot soundings, for regions
  listing `vta-his-depth`. HIS publishes them only as WMS images (`sea_dp`),
  so they are read back from its `black` style by exact glyph matching,
  readings that disagree with their neighbours dropped. Each 10 km square
  HIS draws in is a mirror survey; `EDITION` is its identity, since HIS
  gives no dates.
- `odc/sources.py`, `odc/osm.py`: a region's other inputs (Shom WFS, the
  region's bathymetric models from Shom or EMODnet, OpenStreetMap, New Caledonia's reefs and
  structures, the Allen Coral Atlas's reefs and satellite depths, Copernicus DEM, ETOPO 2022
  for deep water).
- `odc/input_mirror.py`: the last good copy of each region's inputs, one
  per fetcher of `odc.sources`, in the draft releases `inputs-<fetcher>`.
  A fetch that fails restores that copy with a warning, so a source that is
  down or gone keeps its regions built from what it last gave.
- `odc/msl_lat.py`: LAT below mean sea level for the models on mean sea
  level (MAPA, ICGC, Rion-Antirion, and a Shom prepackage marked
  `"msl": true`, Corsica's): IHM's SRVH (LAT below the EGM08-REDNAP geoid)
  in Spanish waters, BathyElli's NM minus ZH in French waters, else
  the surface in the release `lat-surface`, EOT20's lowest tide over 19
  years scaled to the TICON-3 gauges and enlarged by a margin, so a depth
  reads shallower rather than deeper (`lat-surface.yml`, run by hand).
  Every region using it credits EOT20 and TICON-3, and SRVH where it
  reaches Spanish waters (tested).
- `odc/lat_model.py`: a national model moved from its datum (mean sea
  level, NAP) to LAT with the national surfaces of both above the
  ellipsoid (Denmark's DKMSL and DKLAT, NSGI's NLGEO2018 and NLLAT2018, BKG's GCG2016);
  where they give no separation, the EMODnet fill stands instead of a depth
  on another datum. A model already on its chart datum (Kartverket's) is written the
  same way without a separation.
- `odc/chart.py`: chart objects as published vector layers (LINZ's New
  Zealand Hydro layers, listed in `odc/linz_hydro_layers.json`, for regions
  with `linz-hydro`), each chart scale from its zoom and giving way to a
  larger scale where that one has coverage. Such a unit takes its depths
  from the chart; a region that also lists a model fills only the water
  no chart covers from it.
- `odc/depth_bands.py`: Traficom's wide depth areas (0-10, 10-20 m) split
  at the 3 and 6 m contours drawn inside them, each part's band from the
  contours on its edge, its soundings, the areas beside it and the parts
  across its contours; a part nothing decides keeps the area's band.
- `odc/aca_depth.py`: an Allen Coral Atlas download package's satellite-derived
  bathymetry, cut into 1-degree squares on the chart grid for the release
  `aca-depth`.
- `odc/seagrass.py`: EMODnet Seabed Habitats' seagrass cover of European
  waters (CC BY 4.0; its CC BY-NC UNEP-WCMC polygons left out), for regions
  listing `emodnet-seagrass`, merged into sea grass areas (`WEDKLP`,
  `CATWED` 3) with the land cut out.
- `odc/seabed.py`: the Allen Coral Atlas benthic map (CC BY 4.0, 5 m,
  down to about 10 to 15 m), for regions listing
  `allen-coral-atlas-benthic`: sand, rock, coral and rubble as seabed areas
  always under water (`SBDARE`, `NATSUR`, rubble with `NATQUA` broken) and
  seagrass as sea grass areas (`WEDKLP`, `CATWED` 3), patches under
  1000 m2 left at the service, charted from zoom 13. The anchoring ground.
- `odc/dep_depth.py`: Digital Earth Pacific's Sentinel-2 bathymetry (the
  Pacific Community's, CC BY 4.0) for regions listing
  `digital-earth-pacific`: its STAC tiles over the region, cut into the
  same squares, read with band limits of their own (`SATELLITE_SOURCES`),
  set from where surveys show the ground under it can be shallowest.
- `odc/units.py`: which units a region has (those with land or model data)
  and each unit's version, a hash of the builder and of every input reaching
  the unit's build box.
- `odc/build_unit.py`: one unit's S-57-shaped GeoJSON layers, built on the
  unit plus a margin (`Unit.build_box`).
- `odc/tile.py`: tippecanoe, cut to the unit's bounds, `type=S-57`. A
  layer file `<OBJL>~<part>.geojson` joins the OBJL layer in the tiles only
  (the depth band edges, `DEPARE~edges`); `odc/s101.py` leaves it out.
- `odc/hillshade.py`: the unit's terrain shading from the Copernicus DEM, a
  second, raster MBTiles (z9 to z12, WebP) shaded per zoom on the global
  Web-Mercator pixel grid.
- `odc/s101.py`: the unit as S-101 ENC cells (ISO 8211) in one zip: an
  overview cell over the z9 tile (1:1 500 000 to 1:90 000) and a detail
  cell per z12 tile with more than land in it (1:90 000 to 1:4 000), written from
  `build_unit`'s S-57 layers with the S-101 feature catalogue 2.0, which it
  downloads pinned by hash and never ships (IHO material). A unit build
  fails when it cannot have the catalogue: a unit published without its
  cells would keep that version, and so lack them, until it next changes.
- `odc/s101_overview.py`: the overview cell's depth, unsurveyed and land
  areas, burnt onto the chart grid, generalised so water only ever reads
  shallower (a deep pocket takes a shallower neighbour's depth, narrow gaps
  between shoals close), simplified as one coverage, with the contours
  taken from its edges.
- `odc/s101_catalogue.py`: fetches that catalogue once per build job before
  its units are built, asking OpenS100 again when the connection drops, else
  taking the copy it keeps in the draft release `inputs-s101-fc` (not
  public, so the catalogue still never ships).
- `odc/s102.py`: the unit's depths as S-102 surfaces (HDF5) in one zip, an
  overview over the z9 tile (0.0005°) and a detail surface on the chart
  grid per z12 tile where surveys give depths, from the grids `build_unit`
  writes, for a region with a `vertical_datum` (S-100 code), each node
  with an uncertainty and each surface with a quality coverage assumed from
  where its depth comes from (`build_unit.depth_sources`). It runs in
  GDAL's full image, as the builder's GDAL has no HDF5.
- `odc/s122.py`: the Navigator sites reaching the unit as one IHO S-122 2.0
  marine protected areas dataset (GML) in a zip, each site whole (not cut to
  the unit, so neighbouring units carry it under the same `gml:id`) with its
  restrictions in S-122 codes, its IUCN category, texts, links and authority.
- `odc/run_unit.py`: builds and tiles the units of one CI job.
- `odc/overview.py` and `overviews/<id>.json`: a sea's overview chart,
  zooms 4 to 8, made from the z9 tiles of its regions' published units.
- `odc/index.py`: the published index with the slim index and region files,
  coverage and the retirement ledger.
- `odc/publish_check.py`: the check a build passes before publishing: every
  built unit has all zooms, land or depth areas and at least half the size
  it replaces, few published units leave the region, and every S-101 cell
  reads whole and portrays without errors in tile57 (MIT, a reader apart
  from ours and GDAL's), built at a fixed commit by
  `.github/scripts/build-tile57.sh` and cached.
- `schema/open-data-index.schema.json` and `docs/index-format.md`: the
  index contract. `docs/pipeline.md`: pipeline notes and measurements.
- `builder/Dockerfile`: the build runtime, the charts-toolbox image
  (GDAL Python, numpy, tippecanoe) plus 7z and osmium.

## Workflows

- `mirror-surveys.yml` (weekly): reduces new or changed Shom, SVDB,
  AusSeabed and HIS surveys and Litto3D packages into the `mirror` release, at most
  `MAX_SHARDS` shards a run.
- `build-units.yml` (daily, one region a day in turn, once all of the
  region's surveys are mirrored): plans the units whose version changed, builds
  them in a matrix and, when publishing is on (`ODC_PUBLISH` or a manual
  run with `publish`) and the publish check passes (a manual run with `force`
  publishes anyway), uploads them to `units-<region>-<0-f>` (by the
  version's first hex digit) and deploys the index to Pages. An asset
  already released is never replaced (`.github/scripts/upload-units.sh`);
  where its bytes differ from a rebuild, the index takes the released copy.
- `aca-depth.yml` (manual, with the link of an Allen Coral Atlas download
  package): adds the package's satellite depths to the `aca-depth` release.
- `build-overview.yml` (weekly, one sea a week in turn): rebuilds a sea's
  overview when one of its units changed, uploads it to `overview-<id>`
  and sets it as the overview of the sea's regions in the index.
- `osm-offshore.yml` (weekly): rebuilds each sea's offshore OSM extract and
  replaces it in `osm-offshore` once whole.
- `lat-surface.yml` (manual): rebuilds the LAT surface of `odc.msl_lat`
  into the release `lat-surface`.
- `builder-image.yml`: builds the builder image. `ci.yml`: lint and tests.

Scheduled runs are no-ops when nothing changed. A run that stops halfway
must never leave an index that lists an asset missing from the release:
assets go up first, the index after, and retired assets are deleted only
14 days after the served index stopped listing them.

## Rules that keep units seamless

- Anything computed per cell must be the same in two units that both see
  the cell: work on `Unit.build_box`, keep windows, averaging blocks and
  thinning squares on global positions, never relative to a box origin.
- A unit only emits point features it owns (`Unit.owns`), and tippecanoe
  clips everything else to the unit's bounds.
- A unit's version covers everything it is built from. When a change to
  the builder or an input changes the output, it must change the version,
  or boats keep the old unit.

## Index contract

The index is read by plotters on boats that update rarely. Follow the
compatibility policy in `docs/index-format.md`: additive changes keep
`schemaVersion`, consumers skip what they cannot read. Change the schema
file and the doc with the code.

## Outside services

Requests carry the generic User-Agent
`open-data-charts/<version> (+https://github.com/dirkwa/open-data-charts)`
and no personal data. Use only sources whose licence allows redistribution;
Shom's RasterMarine charts are not used.

## Commands

- `ruff check` and `ruff format --check`: lint (CI).
- `docker build -f builder/Dockerfile -t odc-builder .` then
  `docker run --rm -v "$PWD:/src" -w /src odc-builder python3 -m pytest -q`:
  tests (GDAL comes from the image).

## Code style

- Code explains itself. A comment says why, never what; no docstrings for
  their own sake.
- Docs describe the code as it is now; history belongs in commits and PRs.

## Workflow

- Conventional commits and PR titles: `<type>(<scope>): <subject>`.
- One logical change per PR. Branch names `feat/…`, `fix/…`, `chore/…`.
- Rebase on `main`, never merge it in. PRs are squash-merged.
- No AI attribution in commits or PRs.
