# Open Data Charts index

The pipeline publishes one index of every chart unit on GitHub Pages:

    https://dirkwa.github.io/open-data-charts/open-data-index.json

with its JSON Schema at `schema/open-data-index.schema.json` (also served
next to the index as `open-data-index.schema.json`). Consumers fetch it with
`If-None-Match` (Pages sends an ETag) and keep the last good copy for offline
use.

Most of the index is the dataset lists of the units' S-100 zips, more
than a consumer with little memory can parse. So the same deployment
writes two smaller files beside it:

- `open-data-index-slim.json`: the index without the `cells`, `surfaces`
  and `datasets` lists of `s101Cells`, `s102Tiles` and `s122`. Each zip
  keeps its other fields. Its schema, `open-data-index-slim.schema.json`,
  is served beside it and is the index schema without those lists.
- `open-data-index/<region>.json`: the index with only the region's units,
  in full.

A consumer reads the slim index, and the region files of the units whose
S-100 datasets it takes. While Pages deploys, or with a cached slim index,
a region file can list another version of a unit: then refresh the slim
index and try again, rather than mix the two.

**Not for navigation.** Every unit, this index and every consumer UI must
say so.

## Compatibility policy

- Additive changes (new optional fields, new quality categories, new
  regions) keep `schemaVersion`. Consumers ignore fields they do not know.
- A consumer skips a unit or region entry it cannot read, never the whole
  file.
- `schemaVersion` changes only for a change existing consumers would read
  wrongly. A consumer that sees a higher major version than it knows shows
  the index as unsupported and keeps its installed charts.

## Units

A unit is the z9 Web-Mercator tile `x`, `y` (XYZ scheme, y from the north),
about 0.7° wide. Its MBTiles holds tiles z9 to `maxzoom` (17 for every
unit; a set never mixes max zooms, as plotters do not overzoom a missing
vector tile) that all lie inside that tile, so no tile at z ≥ 9 belongs to two units. A chart set
on the boat is the union of its units' `tiles` rows, plus the region
overview's rows for z < 9 when the index has one. An overview covers a whole
sea (`overviews/<id>.json`), so the regions of one sea list the same file:
a set takes it once. A set with regions of two seas takes both overviews;
near the seas' edge both hold the same z4 to z8 tiles, so a tile in both is
merged, its layers' features joined, rather than one replacing the other.
A unit of a region both seas share can be in both overviews, each time
simplified a little differently. Every overview feature carries the
property `x-odc-unit`, the unit it comes from, so a merged tile keeps all
features of the first overview and only those of the second whose
`x-odc-unit` none of the first one's features in that tile has: each unit's
objects are drawn once. An overview built before the property has none, so
its features are all joined and a shared unit's objects can show twice until
that overview is rebuilt; the overview's version covers its builder, so the
next run of each sea rebuilds it. Serve a set as that one chart, not as
one chart per unit: a renderer draws a label from the tile that holds its
point and clips each chart to its own bounds, so labels next to a unit edge
would be cut in half.

The unit MBTiles is a normal vector MBTiles (`format=pbf`, `type=S-57`,
TMS row order in `tiles`), one MVT layer per S-57 object class. Its
metadata also carries `x-odc-unit` (the unit id) and `x-odc-version`. The
layers and their attributes are in [tile-schema.md](tile-schema.md).

## File

```jsonc
{
  "schemaVersion": 1,
  "generated": "2026-12-01T03:00:00Z",
  "disclaimer": "Not for navigation. …",
  "attribution": "Shom, Licence Ouverte Etalab 2.0; …; (c) OpenStreetMap contributors, ODbL; …",  // every region's sources
  "license": "odbl-1.0",                    // licence of every unit file as a whole
  "licenses": [
    { "id": "etalab-2.0", "name": "Licence Ouverte Etalab 2.0", "url": "https://…", "attribution": "Shom, <year>" }
  ],
  "regions": [
    {
      "id": "new-caledonia",
      "name": "New Caledonia",
      "bbox": [158.0, -26.0, 172.0, -17.0],
      "overview": null,                       // or { "url", "sha256", "size", "version", "minzoom", "maxzoom" }
      "sources": ["shom-wfs", "shom-surveys", "shom-ird-dem", "osm", "nc-reefs", "nc-oblic", "copernicus"],
      "attribution": "Shom, Licence Ouverte Etalab 2.0; …"   // the attribution of this region's units
    }
  ],
  "units": [
    {
      "id": "z9-492-288",
      "region": "new-caledonia",
      "z": 9, "x": 492, "y": 288,
      "bbox": [165.9375, -22.593726, 166.640625, -21.943046],   // [west, south, east, north]
      "version": "3f9a0c1d2e4b5a67",          // changes when, and only when, the unit's inputs or the builder change
      "url": "https://github.com/dirkwa/open-data-charts/releases/download/units-new-caledonia/z9-492-288.3f9a0c1d2e4b5a67.mbtiles",
      "size": 34567890,                       // bytes
      "sha256": "…",                          // of the file at url
      "minzoom": 9,
      "maxzoom": 17,
      "built": "2026-12-01",
      "quality": {
        "best": "multibeam",
        "share": { "multibeam": 0.18, "survey-recent": 0.22, "survey-old": 0.35, "model": 0.25 }
      },
      "surveys": 41,
      "changes": "Seamarks updated",          // optional, short note for the update badge
      "hillshade": {                          // optional, see Terrain shading
        "url": "https://github.com/dirkwa/open-data-charts/releases/download/units-new-caledonia/z9-492-288.3f9a0c1d2e4b5a67.hillshade.mbtiles",
        "size": 1417216,
        "sha256": "…",
        "minzoom": 9,
        "maxzoom": 12
      },
      "s101Cells": {                          // optional, see S-101 cells
        "url": "https://github.com/dirkwa/open-data-charts/releases/download/units-new-caledonia-3/z9-492-288.3f9a0c1d2e4b5a67.s101.zip",
        "size": 10640651,
        "sha256": "…",
        "cells": [
          {
            "dataset": "101ODCXZ9-492-288.000",
            "bbox": [165.9375, -22.593726, 166.640625, -21.943046],
            "minimumDisplayScale": 1500000,
            "optimumDisplayScale": 180000,
            "maximumDisplayScale": 90000,
            "size": 12527317,
            "sha256": "…"
          },
          {
            "dataset": "101ODCXZ12-3941-2307.000",
            "bbox": [166.376953, -22.268764, 166.464844, -22.187405],
            "minimumDisplayScale": 90000,
            "optimumDisplayScale": 22000,
            "maximumDisplayScale": 4000,
            "size": 2692754,
            "sha256": "…"
          }
        ]
      },
      "s102Tiles": {                          // optional, see S-102 surfaces
        "url": "https://github.com/dirkwa/open-data-charts/releases/download/units-new-caledonia/z9-492-288.3f9a0c1d2e4b5a67.s102.zip",
        "size": 31457280,
        "sha256": "…",
        "verticalDatum": 23,
        "surfaces": [
          {
            "dataset": "102ODCXZ9-492-288.h5",
            "bbox": [165.9375, -22.593726, 166.640625, -21.943046],
            "minimumDisplayScale": 1500000,
            "optimumDisplayScale": 180000,
            "maximumDisplayScale": 90000,
            "size": 3145728,
            "sha256": "…"
          },
          {
            "dataset": "102ODCXZ12-3939-2306.h5",
            "bbox": [166.201172, -22.187405, 166.289062, -22.105999],
            "minimumDisplayScale": 90000,
            "optimumDisplayScale": 22000,
            "maximumDisplayScale": 4000,
            "size": 1048576,
            "sha256": "…"
          }
        ]
      },
      "s122": {                               // optional, see S-122 marine protected areas
        "url": "https://github.com/dirkwa/open-data-charts/releases/download/units-new-caledonia-3/z9-492-288.3f9a0c1d2e4b5a67.s122.zip",
        "size": 48213,
        "sha256": "…",
        "datasets": [
          {
            "dataset": "122ODCXZ9-492-288.gml",
            "bbox": [165.9375, -22.593726, 166.640625, -21.943046],
            "minimumDisplayScale": 1500000,
            "optimumDisplayScale": 180000,
            "maximumDisplayScale": 4000,
            "size": 412377,
            "sha256": "…"
          }
        ]
      }
    }
  ]
}
```

### Quality categories

Shares of the unit's water area, by where its depths come from:

| id | label | meaning |
|---|---|---|
| `multibeam` | Multibeam survey | multibeam or lidar survey ended 2005 or later |
| `survey-recent` | Survey since 1990 | any other survey ended 1990 or later |
| `survey-old` | Survey before 1990 | single-beam or lead-line survey before 1990 |
| `chart` | Official chart | depth areas, contours and soundings taken from a hydrographic office's chart data (LINZ's for New Zealand, the Estonian Transport Administration's soundings) |
| `model` | Model only | no survey; depths from a bathymetric model (100 m or coarser) |
| `satellite` | Satellite-derived | no survey or model; coarse depth bands from satellite-derived bathymetry (Allen Coral Atlas, 10 m pixels, to about 20 m) |
| `model-coarse` | Deep water, coarse model | no survey or finer model; deep water (200 m and more) from a global model at about 460 m |
| `none` | No depth data | neither a survey nor a model; charted as unsurveyed |

`best` is the first of these, in this order, whose share is above zero.
Consumers show an unknown category as "Other".

## Overviews

A region's `overview` is a vector MBTiles like a unit's (`type=S-57`, one
MVT layer per class) with zooms 4 to 8 over every published unit of its
sea, for planning a passage between regions. It holds the land, the depth
areas, unsurveyed areas and every danger, traffic separation scheme,
restricted, military and wind farm area; contours and point dangers from
z6, lights, cables, pipelines and fishing gear from z7. Soundings, buoys
and buildings are left to the units. Its metadata carries `x-odc-overview`
(the sea's id) and `x-odc-version`, which changes when, and only when, one
of its units' versions does. An overview may also draw the part of another
sea's region that faces its own sea (Jutland's west coast in the North Sea
overview); that region's `overview` stays its own sea's. A region indexed for the first time has
`overview: null` until its sea's next overview build; a region whose units
change keeps its overview until then, so an overview may lag its units.

## Terrain shading

A unit with land carries `hillshade`: a raster MBTiles (`format=webp`,
`type=overlay`, 256 px tiles, TMS row order) of the land's relief from the
Copernicus DEM GLO-30, lit from the north-west. Shadows are black and lit
slopes white, each partly transparent; flat ground and water are fully
transparent. A plotter draws it over the chart as its own layer, which the
user can switch off. Like the unit, every tile lies inside the unit's z9 tile,
so a set is the union of its units' rows, served as one layer. Tiles stop at
`maxzoom` (12, the DEM's 30 m); a plotter enlarges z12 tiles beyond it. A
tile without any shading is left out, so a missing tile inside the set is
transparent. The file shares the unit's `version` and is replaced with it.

## S-101 cells

A unit may carry `s101Cells` (units built before it, or whose cells are missing, have none, so consumers must not require it): the same chart as IHO S-101 2.0 ENC datasets
(ISO 8211, S-100 Part 10a), in one zip at `url` that holds each cell under
its `dataset` name. Earlier indexes listed a single cell per unit as `s101`;
the zip has a key of its own so that a consumer of those indexes does not
take it for a cell, and `s101` is no longer written. Two kinds of cell, told apart by their display scales:

- one **overview** cell over the unit's z9 tile, `101ODCXZ9-<x>-<y>.000`,
  shown from 1:1 500 000 to 1:90 000 (about zoom 9 to 12). It holds what
  the tiles show up to zoom 12, generalised for that scale: soundings at the
  density of zoom 12, other lines and areas simplified, and its depth,
  dredged, unsurveyed and land areas redrawn from the chart grid, where
  water is only ever made shallower: a depth pocket under about 4 ha takes
  the depth of a shallower neighbour, gaps under about 55 m between areas
  of one depth or shallower close, and a shoal stays however small. The
  areas are then simplified together, which moves their edges by up to
  about 20 m either way. Its depth contours are the edges between those
  areas, without pieces shorter than 250 m; a contour is measured before
  it is cut at the unit's edge, so a piece there can be shorter, and
  neighbouring units' pieces join up.
- a **detail** cell over each z12 tile of the unit with more than land in
  it (water, or features on land such as buildings and landmarks),
  `101ODCXZ12-<x>-<y>.000`, shown from 1:90 000 to 1:4 000 (about zoom 13
  to 17), in full detail. A tile of bare land has none; the overview
  stands for it.

A plotter portrays the cells of the scale it shows, over the area it shows,
so it reads a few small cells, never the whole unit. Each entry of `cells`
gives a cell's `bbox` (its tile), its S-100 `minimumDisplayScale`,
`optimumDisplayScale` and `maximumDisplayScale` (scale denominators, as an
exchange set's catalogue lists them), and the cell's own `size` and
`sha256`.

The features are the unit's S-57 objects mapped to the S-101 feature
catalogue 2.0 (`RESARE` to `RestrictedArea`, `ACHARE` to `AnchorageArea`,
one sectored light per position with all its sectors, a topmark as an
attribute of what carries it), cut to the cell's tile; a point belongs to
the one tile it lies in. A feature the tiles hold back to a minimum zoom
carries `scaleMinimum` where its S-101 feature type has that attribute, the first S-101 display scale band at or larger than that
zoom's scale; a feature the tiles show at every zoom, and the meta features,
have none, so consumers must not expect it on every feature. Soundings stop at
the density of zoom 15, and a chart object that gives way to a larger scale
chart's below the last zoom is left out for the one replacing it. A danger
without a sounding carries the clearance depth S-52 gives it, and every danger
the depth around it as the S-101 DCEG takes it (0 outside every depth area; an
area danger lies in the depth areas it overlaps, not in one it only touches),
from the unit's full-detail depth areas in both kinds of cell.
The pieces of a coral reef (cut where the depths show water over it) are one
reef in the cells, as S-101 marks each danger area in water deeper than the
safety contour as an isolated danger; the MBTiles keep the pieces. A reef of
2,500 m² or more with no sounding, whose every piece covers and uncovers or
stays under water, is a depth area: drying (-5 to 0 m) where it covers and
uncovers, 0 to 2 m where it stays under water, cut out of the depth areas
around it, and its pieces as dangers where a cell cannot hold it as one
surface. Any other reef, including one with a missing water level, is a
danger, drying if any piece dries. `DataCoverage` covers the cell's tile, with the
cell's display scales; `SoundingDatum` and `VerticalDatumOfData` name the
region's `vertical_datum` (local datum where it has none). Feature
identifiers are unique across all cells. Put the cells in an exchange set
under their `dataset` names; neighbouring cells' features meet on the tile
edges. Like the rest of the unit, they are not for navigation.

## S-102 surfaces

A unit of a region with a vertical datum, whose depths come from surveys
and models, carries `s102Tiles`: IHO S-102 3.0 bathymetric surfaces (HDF5),
written with GDAL, in one zip, each listed in `surfaces` like the S-101
cells. An overview surface covers the unit's z9 tile on a WGS 84 grid of
0.0005° (about 55 m), for scales from 1:1 500 000 to 1:90 000; each node
holds the shoalest depth of the unit's depth grid under it, rounded down
to the decimetre (never deeper). A detail
surface covers each z12 tile where surveys give depths, measured or
interpolated between survey lines, on the chart grid itself (0.000125°,
about 14 m), for scales from 1:90 000 to 1:4 000; elsewhere the overview
is the only surface. Depths are in metres below `verticalDatum` (an S-100
vertical datum code: 23 LAT, 24 local datum, the mean level of a lake, 27
lower low water large tide, 44 Baltic Sea Chart Datum 2000), negative where
the ground dries. Land and water without a depth have no value. A plotter
draws them as an S-102 chart: depth shades and its own safety contour.
Each node also has an uncertainty (metres, 95 %) and each surface a
quality coverage (`QualityOfBathymetryCoverage`) naming where the node's
depth comes from, the least reliable source under it: `sourceSurveyID` is
its category as in `quality` (`multibeam`, `survey-recent`, `survey-old`,
`chart`, `model`, `satellite`, `model-coarse`), and `dataAssessment` 1 and
`bathyCoverage` true only for survey categories. No source states its own
uncertainty, so both are assumed from the CATZOC such data would have on a
chart: A1 for `multibeam` (0.5 m + 1 % of depth, 5 m horizontally, full
seafloor coverage), B for `survey-recent` (1 m + 2 %, 50 m), C for
`survey-old` and `chart` (2 m + 5 %, 500 m), and for everything else twice
C, since CATZOC D gives no figures (4 m + 10 %, 1000 m). Put
the surfaces in an exchange set under their `dataset` names, with their
display scales. Units with depths from an official chart (any `chart`
share) have none. Every grid's nodes are multiples of its spacing, so
neighbouring surfaces share theirs (a surface reaches a node past its
edges, which its neighbour holds too, with the same depth). A
region's datum is part of its units' version, so a new datum replaces the
surfaces. The zip shares the unit's `version` and is replaced with it. Like
the rest of the unit, they are not for navigation.

## S-122 marine protected areas

A unit of a region listing `protectedseas-navigator` carries `s122` where
a ProtectedSeas Navigator protected area reaches it (Navigator's marine
protected areas, other effective area-based conservation measures and locally
managed marine areas; its fisheries, vessel and reporting areas are not
protected areas): one IHO S-122 2.0 dataset (GML,
S-100 Part 10b with the S-100 GML 5.0 profile, EPSG:4326 latitude first) in a
zip, listed in `datasets`.
Each site is a `MarineProtectedArea`, written whole (not cut to the unit),
so a site reaching several units is in each of their datasets with the same
`gml:id`; a plotter draws it once. A site carries its name, its
`designation`, Navigator's summary and season as text, its source links, its
IUCN category (`categoryOfMarineProtectedArea`), the activities Navigator
lists as prohibited or restricted (`restriction`, the S-122 codes, each with
its label, mapped as ProtectedSeas' own S-122 encoding maps them: the most
restrictive level of a group wins; levels S-122 has no code for are listed
as text) and its managing authority as text (S-122's `Authority` needs the
kind of authority, which Navigator does not give). The areas closing the water to
anchoring, entry, transit or stopping are in the unit's S-101 cells as well,
as restricted areas; S-122 adds the other protected areas and the regulations. Put
the dataset in an exchange set under its `dataset` name, with its display
scales (from the overview cells' smallest to the detail cells' largest). The zip shares the
unit's `version` and is replaced with it. Like the rest of the unit, it is
not for navigation.

## Coverage

`coverage.geojson`, next to the index, holds the simplified survey
footprints (properties `region`, `name`, `end` (YYYYMMDD), `category`), for an
optional map overlay. It can be large; fetch it only when shown.

## Assets and versions

Unit files are assets of a region's long-lived releases
`units-<region>-<digit>`, by the first hex digit of the version (GitHub allows
1000 assets per release), named `<unit id>.<version>.mbtiles`, their
terrain shading `<unit id>.<version>.hillshade.mbtiles`, their S-101
cells `<unit id>.<version>.s101.zip` (one zip, as a unit has up to 65 cells)
their S-102 surfaces `<unit id>.<version>.s102.zip` (one zip, as for the
S-101 cells) and their S-122 dataset `<unit id>.<version>.s122.zip`. Units published
before that split stay in `units-<region>` until they are replaced; read each
unit's `url` rather than building it. A new version is
uploaded before the index points to it; the old asset stays at least 14 days,
so a download that started before an update still completes.
