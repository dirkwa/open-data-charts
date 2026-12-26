# Tile schema

What the vector tiles of a unit and of an overview hold, for anyone writing a
style for them (MapLibre, Mapbox GL, OpenLayers or their own renderer).
[index-format.md](index-format.md) covers the files and the index; this page
covers what is inside a tile.

The schema is the one GDAL's S-57 driver exports and
signalk-charts-provider-simple tiles official ENCs into, which Freeboard-SK's
S-52 renderer reads. A style written for this schema works on official ENCs
converted by the charts provider and on Open Data Charts alike. A style
written for another vector chart product (its own layer names, symbol fields
or numeric types) will mostly not match.

## Getting the tiles

Through signalk-charts-provider-simple, a chart set is one chart with one
tile URL, whatever number of units it is made of, plus the region's
overview below z9. Read the units' files directly only if you assemble the
set yourself (see [index-format.md](index-format.md)).

Every MBTiles lists its layers and their fields with types in its metadata
(`json` → `vector_layers`), as every tippecanoe file does. That list is the
authority for one file; this page describes what all of them share.

## Layers

One MVT layer per S-57 object class, named by its six-letter acronym in
upper case: `DEPARE`, `LNDARE`, `SOUNDG`, `BOYLAT`, `LIGHTS`. A layer is
present only in tiles that have such objects. A layer may hold points,
lines and polygons together (`OBSTRN`, `RESARE`); filter on
`["geometry-type"]` or `PRIM`.

The classes come from different sources per region (Shom's WFS,
OpenSeaMap, EMODnet Human Activities, a hydrographic office's chart data,
the builder itself), so the set of layers differs between regions. The base layers
below are built by Open Data Charts itself; the rest are standard S-57
classes with their standard attributes.

| Layer | Geometry | What | Attributes a style needs |
|---|---|---|---|
| `LNDARE` | polygon | land | |
| `COALNE` | line | coastline | |
| `DEPARE` | polygon, line | depth band; a line is an edge between two bands that no `DEPCNT` draws | `DRVAL1`, `DRVAL2` |
| `DEPCNT` | line | depth contour | `VALDCO` |
| `DRGARE` | polygon | dredged or swept fairway area, in place of a depth band | `DRVAL1`, `DRVAL2` |
| `SOUNDG` | point | sounding, one point each | `DEPTH` |
| `UNSARE` | polygon | water without any depth data | |
| `UWTROC`, `WRECKS`, `OBSTRN` | point, polygon | dangers | `VALSOU`, `WATLEV`, `CATWRK`, `CATOBS` |
| `LNDELV` | line | land contour | `ELEVAT` |
| `BUISGL` | polygon | building near the sea | |
| `SLCONS`, `PONTON` | line, polygon | piers, breakwaters, pontoons | `CATSLC` |
| `BRIDGE` | line, polygon | a bridge: a line across the way under it with its clearance, or OpenStreetMap's outline where it crosses water | `VERCLR`, `VERCCL`, `VERCOP`, `CATBRG`, `COMCHA` |
| `RDOCAL` | point, line | a calling-in point, where a vessel reports to traffic control | `COMCHA`, `ORIENT`, `TRAFIC`, `OBJNAM` |
| `HRBFAC` | point, polygon | a harbour | `CATHAF`, `OBJNAM`, `COMCHA` |
| `SMCFAC` | point, polygon | a small craft facility: fuel, water, slipway, club and so on | `CATSCF`, `OBJNAM` |
| `LNDRGN`, `SEAARE` | point | place names | `OBJNAM` |

Buoys, beacons, lights, anchorages, traffic separation schemes,
restricted and military areas, cables, pipelines, wind farms and so on
follow S-57: `BOYLAT` with `CATLAM`, `BOYSHP`, `COLOUR`, `COLPAT`;
`LIGHTS` with `COLOUR`, `LITCHR`, `SIGGRP`, `SIGPER`, `SECTR1`, `SECTR2`,
`VALNMR`, `HEIGHT`; and so on.

Every feature also carries `OBJL` (the class code), `RCID`, `LNAM` (an
identifier) and `PRIM` (1 point, 2 line, 3 area). Names are in `OBJNAM`,
remarks in `INFORM`.

## Values

- **Depths and heights are metres.** Depths are below the chart datum of
  their source (LAT for Shom, EMODnet and most models; the index's region
  attribution names the source). Negative depths are drying heights above
  the datum, as in S-57.
- **`DEPARE` bands** follow the edges 0, 2, 5, 10, 20, 30, 50, 100, 200,
  500, 1000, 2000, 3000 and 5000 m, so `DRVAL1` is the band's top and
  `DRVAL2` its bottom. Drying areas have `DRVAL1` = -5 and `DRVAL2` = 0.
  Chart data from a hydrographic office keeps that office's bands.
- **`DEPARE` lines** draw the edges of depth bands where no contour does:
  where a band deeper than 0 m meets the coast (`DRVAL1` -5, `DRVAL2` the
  band's top) and around rings too small to keep as contours (`DRVAL1` the
  band above the ring's level, `DRVAL2` the level). With the `DEPCNT`
  lines they close every band against land and the other bands (not
  against `UNSARE`, water without any depth, which has its own outline), so
  a plotter can draw the safety contour at any depth, as S-52 does: an edge is the safety contour where `DRVAL1` <=
  safety contour <= `DRVAL2`. They are in the tiles only, not in the S-101
  cells, which draw the safety contour from their depth areas.
- **`DRGARE` takes the place of the depth areas** (S-57 group 1): no
  `DEPARE` lies under it, and its `DRVAL1` is the depth the whole area is
  kept to. Finnish fairway areas swept to a depth come as `DRGARE` at that
  depth, with the sweep's reference level in `INFORM`; a navigation area
  among them also comes as `TWRTPT` (two-way route part) with the same
  depth in `DRVAL1`, as Finnish ENCs draw a channel. Dredged areas come only from a hydrographic or fairway
  authority's chart data (LINZ, Traficom, the FTIA).
- **A fairway authority's navigation lines are `RECTRC`**, two-way
  (`TRAFIC` 4), on fixed marks (`CATTRK` 1) where a leading line runs
  along them: `DRVAL1` is the depth the line is swept to, `INFORM` ends with
  the level below which (`… swept to 2.7 m below MW2005`), and two
  attributes S-57 has no acronym for say what the line is laid out for:
  `DRAUGHT`, the design draught in metres, and `FAIRWAY_CLASS`, the
  classes of its fairways as a list (the FTIA's VL1 to VL6: 1 to 3 for
  shipping and work boats, 4 to 6 the boating routes). A line states
  neither where its authority states none.
- **Bridges carry their vertical clearance** in metres: `VERCLR`, or for
  an opening bridge (`CATBRG` 2) `VERCCL` closed and `VERCOP` open. A
  Finnish bridge is drawn as a short line across the navigation line it
  stands on, or as a disk round it where no line passes close, and states
  no `VERDAT`: the FTIA gives the sea's clearances from mean water and the
  lakes' from high water.
- **The VHF channel to call** a bridge, lock basin (`LOKBSN`), gate
  (`GATCON`) or harbour (`HRBFAC`) on, and of a calling-in point (`RDOCAL`), is in `COMCHA`, a comma-separated list such as `18,22`
  (a channel number, with `A` or `B` for a simplex half, or the UK's
  marina channels `M` and `M2`). In the S-101 cells, whose bridges, lock
  basins and gates have no channel of their own, it is on the
  `ContactDetails` they link to; a harbour carries its own.
- **A calling-in point's direction** is in `ORIENT` (degrees) and
  `TRAFIC` (1 inbound, 2 outbound, 3 one-way, 4 two-way), each only where
  the source gives it; none is guessed. An S-101 `RadioCallingInPoint`
  without them is drawn with the generic calling-in symbol, as the IHO
  portrayal does for one whose direction is not known.
- **`SOUNDG` depth is in `DEPTH`**, one feature per sounding (GDAL's
  `SPLIT_MULTIPOINT` with `ADD_SOUNDG_DEPTH`), in metres with one decimal.
  `INFORM` says where it comes from; a depth read from a model says so
  there, which a style may show differently from a surveyed one.
- **List attributes are comma-separated strings**: `COLOUR: "2,6,2"`
  (black, yellow, black), `CATSPM: "16"`. Their order is meaningful, as in
  S-57: bands from top to bottom.
- **Enumerated attributes are numbers**: `BOYSHP: 2`, `WATLEV: 3`,
  `CATLAM: 1`, as GDAL exports them from an ENC, whatever the source gave.
  Units built before this rule may still hold some as strings (`"3"`) until
  their next build; `["to-number", ["get", "WATLEV"]]` reads both.
- **No `SCAMIN`.** A feature that would only show from a scale on is left
  out of the tiles below that zoom instead: soundings are thinned per zoom
  from z10 (rocks from z9), piers from z14, structures from z13, buildings
  from z15, land contours from z10. A style needs no scale filter of its
  own.

## Examples (MapLibre style expressions)

A depth band shallower than 5 m:

```json
["all", [">=", ["get", "DRVAL1"], 0], ["<=", ["get", "DRVAL2"], 5]]
```

A buoy whose top colour is red (`COLOUR` code 3):

```json
["==", ["slice", ["concat", ["to-string", ["get", "COLOUR"]], ","], 0, 2], "3,"]
```

Any band of a buoy is yellow (code 6):

```json
["in", ",6,", ["concat", ",", ["to-string", ["get", "COLOUR"]], ","]]
```

A sounding label with one decimal:

```json
["number-format", ["get", "DEPTH"], {"max-fraction-digits": 1}]
```

## Terrain shading

The hillshade is a separate raster MBTiles (WebP), drawn over the chart as
a layer of its own; see [index-format.md](index-format.md#terrain-shading).
