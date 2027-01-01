# Data sources by region

Where each region's depths, seamarks, land and terrain come from, and the
datum its depths are on. Each region is a file in [`regions/`](../regions/);
the licences and attribution are in [`LICENSE-DATA.md`](../LICENSE-DATA.md).

The regions are mainland France (the Channel and North Sea coast, the
Atlantic coast, the Mediterranean coast and Corsica) and the French overseas
territories with Shom open data: New Caledonia, French Polynesia, Wallis and
Futuna, Réunion, Mayotte, Guadeloupe, Martinique, Saint-Martin and
Saint-Barthélemy, French Guiana and Saint-Pierre and Miquelon. Each is built
from Shom's surveys, seamarks and, where Shom publishes one, its bathymetric
model of the coast, together with OpenStreetMap and the Copernicus DEM.
Over the mainland and Corsican coast, Shom and IGN's Litto3D lidar models
(1 m, from the foreshore to about 20 m deep where the water is clear) are
charted like a survey, newest on top: each 5 km package is moved from the
NGF levelling datum to chart datum with Shom's BathyElli surfaces, keeps
only measured nodes below the highest astronomical tide (not the flattened
water surfaces of ports and estuaries) and gives the shoalest node per chart
cell, so a rock between soundings shows.
Every unit with land comes with terrain shading from the Copernicus DEM, a
separate layer the plotter can show over the chart or leave off.
Shom publishes Corsica's model on mean sea level rather than on the lowest
astronomical tide; it is moved to chart datum with BathyElli's mean sea
level above ZH, a few tens of centimetres there.
New Caledonia adds the Gouvernement de la Nouvelle-Calédonie's reef map and
coastal structures, and the tropical regions the Allen Coral Atlas's reef
map, which charts reef flats, crests and shallow lagoons where no finer reef
map has them. Both are traced from satellite images, so their outlines are
approximate: a reef flat is charted as covering and uncovering except where
a multibeam or recent survey shows 2 m of water or more over it, which is
charted as a reef always under water. A model or an old survey is too coarse
to tell: its cells straddle the reef edge and read the deep water beside it.
The atlas's reef flats are the exception: classed by machine rather than
mapped reef by reef, they can cover whole bays an old survey sounded deep, so
an old survey showing 2 m or more charts them under water too (its crests and
microatolls keep the rule). An OpenStreetMap reef the maps lack rarely says
whether it dries, so any
survey or model showing 2 m of water or more over it charts it under water.
The S-102 depths over a reef are no deeper than the reef is charted: 0 m
where it covers and uncovers, 2 m where it is always under water. In the units charted for their land or model, water that the
atlas's satellite-derived bathymetry covers and no survey or model does is
charted in coarse depth bands (0-2, 2-5 and over 5 m) without soundings or
contours. The bands are set shallower than the satellite reads: against
Shom's soundings in the Tuamotus its median reads 1 to 4 m too deep,
depending on the depth, and single readings differ more. The index marks
the water as satellite-derived.

The European regions chart seagrass meadows as sea grass areas from
EMODnet Seabed Habitats' seagrass cover product, which collates national
and research habitat maps: Posidonia oceanica meadows along the French,
Italian, Greek and Cypriot coasts, Zostera beds in the United Kingdom,
Ireland, France, Norway, Germany and Denmark. Dead Posidonia matte is left
out, and so are the product's UNEP-WCMC polygons, which may not be used
commercially. The maps were made by different surveys over decades, from
satellite images to diver transects, so coverage is uneven and outlines are
approximate; where a coast has no meadow charted, none may have been mapped.

The United Kingdom (the Isles of Scilly and Land's End, England and Wales
with the Irish Sea, and Scotland with Northern Ireland and North East
England) is built for coasts without Shom data: its depths come from the
EMODnet Bathymetry DTM (a model at about 115 m), with the British
Geological Survey's multibeam DTMs (about 14 m, on chart datum) on top
where it surveyed: Scottish sea lochs and firths, Shetland, Arran, Tiree
and the Northumberland coast. Its DTM of Lewis is left out: EMODnet's
archive of it is corrupt (its compressed data does not inflate). Mount's Bay in Cornwall takes its
depths from OceanWise's composite DTM there (about 29 m, on LAT), in the
units of both the Land's End and the Channel regions. Both come from
EMODnet's high-resolution DTMs, which lie on top of every other model of a
region.
Belgium takes its depths in the coastal waters from Vlaamse Hydrografie's
multibeam DTM of the Belgian coast (1/512', taken to the shoalest depth in
each chart cell, on LAT), also an EMODnet high-resolution DTM, and from
the EMODnet DTM beyond it, which also charts the Flemish Banks off
Dunkirk; the western end of the coast, in the Channel and England and
Wales regions' units, takes the same DTM. Ireland (its Atlantic
coast from Kerry to Mayo, and Cork, the Shannon Estuary and Galway Bay; its
east and north coasts lie in the two UK regions) and those UK regions take
their depths in Irish waters from INFOMAR's surveys, gridded at 10 m inshore
and 25 m beyond, on LAT. The Dutch Wadden
Sea takes its depths from Rijkswaterstaat's coastal and Wadden surveys
(the latest measured bed, gridded at 20 m), moved from NAP to LAT with
NSGI's NLGEO2018 and NLLAT2018 surfaces, and from EMODnet beyond them.
Denmark takes its depths from the Danish Geodata Agency's Denmark's Depth
Model (50 m), moved from mean sea level to LAT with the agency's DKMSL and
DKLAT surfaces, and from EMODnet beyond it and where no LAT separation
reaches. The German North Sea and Baltic, and the German waters inside the
Denmark region, take theirs from BSH's seabed models (50 m in the North Sea,
10 m in the Baltic, each chart cell taking its shoalest 10 m sample), moved
from NHN to LAT with BKG's GCG2016 and the Danish and Dutch LAT surfaces. In the
German North Sea, BSH's model lies over Rijkswaterstaat's grid around the
Ems, and WSV's models of the Ems, Jade, Weser and outer Elbe estuaries
(DGM-W, 1 to 5 m) lie on top of both, kept to where LAT is the chart datum:
seaward of Emden, Bremerhaven and Cuxhaven. EMODnet fills beyond them.
Over these models, BSH's surveys from its survey database (SVDB, CC0,
2012 on: 1 m multibeam grids and single-beam lines) are charted like Shom's
surveys, newest on top, moved from NHN to LAT the same way.
Estonia, with the Latvian shore of the Gulf of Riga, takes its depths from the
EMODnet DTM, its shore charted as microtidal like the Mediterranean's, and
from the Estonian Transport Administration's spot soundings on top of it,
charted like a survey. HIS shows its soundings only as WMS images, so they
are read back from them: every digit is drawn as the same bitmap, which is
matched exactly, at 1 m a pixel, where HIS draws a sounding about every
30 m; a reading more than 2 m (or 15 %) from the median of its neighbours
within 40 m is dropped, which removes labels half-hidden under another.
On a test square off Pirita, 99.6 % of the readings next to a depth contour
agree with it within 1 m. Labels hidden under others are lost, roughly one
in ten. The depths are on EH2000, Estonia's chart datum. HIS gives no survey
dates, so these soundings carry no SORDAT, count as chart depths in the
index, and are read again when `EDITION` in `odc/his_depth.py` changes.
Its rocks, wrecks and obstructions come from the Estonian Transport
Administration's hydrographic information system: every wreck and
obstruction, and the rocks up to 10 m deep or of unknown depth (charted as
if shallow), which surveys found by the hundred thousand along the shore, so each zoom shows the shoalest rock of
each area the way soundings are thinned, all of them only from close in.
Panama has no open national depth data: its reefs (San Blas, Bocas del Toro,
Las Perlas) come from the Allen Coral Atlas, its coast and seamarks from
OpenStreetMap and OpenSeaMap, and its deep water from ETOPO; the atlas's
satellite-derived depths join once they are published for it. Southern Norway, from the Oslofjord to Stad, takes its depths from Kartverket's seabed terrain model (50 m) on sjøkartnull, the datum of Norway's own charts: LAT, except 0.2 m below LAT from the Swedish border to Utsira and 0.3 m below it in the inner Oslofjord, where depths read that much shallower than on LAT; EMODnet fills beyond it. England's south coast lies in the Channel region and
takes its depths from Shom's model there. The rest of the Mediterranean, from Gibraltar to the Levant, is built the
same way from the EMODnet DTM alone, in nine regions by sea area, and so
are Atlantic Iberia (Galicia, Portugal and the Gulf of Cadiz to Huelva),
the Asturian coast around Avilés and Gijón,
the Canary Islands, Madeira and the Azores. In Portugal, Madeira and the
Azores, the Instituto Hidrográfico's high-resolution models from EMODnet
(surveys of ports and estuaries, and the coastal lidar, 14 to 29 m, on
LAT) lie on top of the DTM where they reach. Upstream of Lisbon, where they
do not reach (the Mar da Palha, Montijo, Alcochete and Vila Franca de
Xira), IH's 25 m model of the Tagus estuary (surveys of 2000 to 2009, on
Zero Hidrográfico, the datum of its EMODnet models) lies between the DTM
and them. On the Spanish shelf of
Galicia, Asturias, Andalusia, Murcia and the Balearics, the Fisheries
Secretariat's multibeam bathymetry (MAPA, 5 m contours from 5 or 10 m down
to the shelf edge) lies on top of the DTM: the water between two contours of
different depths is interpolated up to about 1 km from either contour
(36 cells of the grid), beyond which the DTM stays, land stops it, and between two crossings
of one contour, as between the shallowest contour and the shore, the DTM
stays. Its contours are on mean sea level; each cell is moved to LAT by
how far LAT lies below mean sea level there (see below).
Along the Catalan coast, out to
about 50 m, the western Mediterranean takes its depths from ICGC's
topobathymetric model (lidar and multibeam, 1 m) instead, each chart cell
keeping the model's shoalest value. ICGC's model is on mean sea level and
moved to LAT the same way.
In the Aegean region, the Rion-Antirion strait between the Gulfs of Patras
and Corinth takes its depths from the University of Patras' 2019 multibeam
survey (5 m, whole metres, 8 to 170 m deep) where it reaches, each chart
cell keeping its shoalest value; the survey is on mean sea level, moved to
LAT like the ICGC model.
Australian waters, from the Kimberley and the Top End to the Torres Strait
and the Great Barrier Reef down to the Gold Coast, take their depths from
Geoscience Australia's AusBathyTopo models (30 m, compiled from the
Australian Hydrographic Office's multibeam, singlebeam and lidar surveys,
research cruises and satellite-derived bathymetry: Northern Australia 2018,
Great Barrier Reef 2020, Torres Strait 2023, Bass Strait 2022), moved from
mean sea level to LAT with AIMS' lowest predicted tide from the EOT20 tide
model. New South Wales, from the Gold Coast to Eden, adds the NSW
government's 5 m model from marine lidar and multibeam surveys, which covers
the shore, the harbours and estuaries and the first few kilometres out. New
South Wales, Victoria and Tasmania lay these over Geoscience Australia's
national 250 m model of 2026, which fills the water between the coastal
models and the shelf edge. Chunks with no water shallower than 300 m are
left to ETOPO. Over these models, the surveys Geoscience Australia
publishes through AusSeabed under CC BY 4.0 (multibeam and lidar grids of
0.25 to 20 m: harbours such as Darwin, Sydney and Jervis Bay, Port Phillip,
Tasmania's coasts, marine parks and the reefs of the Great Barrier Reef and
the Coral Sea) are charted like Shom's surveys, newest on top, each cell
its shoalest value, moved from mean sea level to LAT the same way.
Tasmania's marine farm leases (salmon pens and shellfish lines in the
Derwent, the D'Entrecasteaux Channel, Macquarie Harbour and the east coast)
come from the LIST's register (odc.tasmania_aquaculture, State of Tasmania,
CC BY 3.0 AU), charted as their lease outlines (`MARCUL`); an OpenSeaMap
farm gives way to a lease where both chart it. Farms elsewhere in Australia
come from OpenStreetMap alone.
The reefs the Great Barrier Reef Marine Park Authority closes to anchoring
under its plans of management (the fringing reefs of the Whitsundays and the
Brook Islands) come from its geoportal (odc.gbrmpa, CC BY 4.0), charted as
restricted areas with anchoring prohibited (`RESARE`, `RESTRN` 1); an
OpenSeaMap area that restricts anchoring alone gives way to them where both
chart it, one that closes more (entry, fishing) stands as mapped.
The Balearic posidonia meadows where the Balearic Government's Decree 25/2018
regulates anchoring come from its open data catalogue (odc.caib_posidonia, CC
BY), charted as restricted areas with anchoring restricted (`RESARE`,
`RESTRN` 2); an OpenSeaMap area restricting anchoring gives way to them, one
forbidding it stands.
Every region charts the areas ProtectedSeas Navigator (a global database of
verified marine area regulations, CC BY 4.0) closes to anchoring, entry,
transit or stopping, read from the regional extracts dirkwa/restricted-areas-data
publishes (odc.navigator): restricted areas with those restrictions (`RESTRN`
1, 7, 25), cut to the water. Navigator's `restricted` codes are not charted,
as it gives them to anything with conditions attached, except for anchoring:
an area where anchoring is only restricted (to some vessels, or outside
designated anchorages) is charted with anchoring restricted (`RESTRN` 2) from
zoom 12, with the sentence of its regulations that names anchoring in
`INFORM`, so that a reader can tell whether the condition applies to them. An
OpenSeaMap area restricting anchoring stands beside those. A charted area that
closes the water to as much (Shom's, a chart's, an authority's) stands over
Navigator's, and an OpenSeaMap area restricting anchoring alone gives way to
Navigator's like to an authority's. Boundaries Navigator may not pass on
(WDPA's, MarViva's, the CBD's) are not in the extracts.
Canada's waters take their depths from the Canadian Hydrographic Service's
NONNA models (non-navigational bathymetry compiled from CHS surveys, about
10 m where surveys are dense and 100 m elsewhere, on chart datum), NONNA-10
over NONNA-100, each chart cell keeping the shoalest sample: in British
Columbia from the Salish Sea and the west coast of Vancouver Island to the
Central Coast, Haida Gwaii and Dixon Entrance, and on the Atlantic side the
Gulf of St. Lawrence, Nova Scotia and the Bay of Fundy, and Newfoundland.
Offshore, NONNA-100 often holds only the lines of single-beam surveys; water
between two lines up to about 2.5 to 3.5 km apart is interpolated along the gap,
in two passes so that a grid of lines leaves no holes. US waters inside
these regions (Washington, southeast Alaska, Maine) have no model depths;
only their deep water takes ETOPO's, as everywhere (below). The Canadian
water in Saint-Pierre and Miquelon's units is charted from Shom's data only.
Marine fish, shellfish and seaweed farms in Canadian waters come from the
provinces' lease registers (odc.canada_aquaculture, each under its
province's Open Government Licence): Nova Scotia's marine aquaculture
leases, New Brunswick's shellfish sites and British Columbia's aquaculture
Crown tenures, charted as their lease outlines (`MARCUL`). Only granted
sites are charted, not applications, expired or reserved areas; an
OpenSeaMap farm gives way to a lease where both chart it. Farms in
Newfoundland, Prince Edward Island and Quebec come from OpenStreetMap
alone.
In Spain's regions (asturias, iberia-atlantic, med-west, canary-islands)
submarine cables and cable areas come from the Instituto Hidrográfico de
la Marina's ENCs (`ihm-cables`, CC BY 4.0), each usage band's from its
zoom (general from 9, coastal 11, approach 13, harbour 15) until a
larger-scale band has a cell there, as the ENC catalogue's cell limits
say. Where IHM has a cell of any band, EMODnet's and OpenSeaMap's cables
and cable areas give way to its; beyond its cells they stay.
The Spanish Navy's exercise areas in force come from IHM's carta OF
(`ihm-exercise-areas`, CC BY 4.0; iberia-atlantic, med-west,
canary-islands) as military practice areas (`MIPARE`) with the exercises
their description names (torpedo, submarine, mine laying), and a
deactivated area that served as an explosives dump as a dumping ground
(`DMPGRD`, explosives). EMODnet's and OpenSeaMap's outlines of the same
class give way to them where both chart one.
Outside Shom's waters and New Zealand, buoys,
beacons, lights and other aids to navigation come from OpenStreetMap's
seamark tags (the OpenSeaMap scheme), which volunteers keep and which can
lag behind changes at sea. In Spain's regions (asturias, iberia-atlantic,
med-west, canary-islands) the lights come from the Instituto Hidrográfico
de la Marina's List of Lights (`ihm-lights`, CC BY 4.0) instead: one
`LIGHTS` per sector with its character, colour, range and elevation, a
light the list marks out of service left out; an OpenSeaMap light within
100 m of a listed one, in service or not, gives way to it, while the buoy
or beacon it sits on stays. Bridges and overhead cables and pipelines tagged
there come with the clearances the tags state, in metres (a value in feet
or another unit cut to the centimetre below, one in a unit not read left
out), where no chart has them; an overhead cable
mapped on a node at the crossing is charted as a point. Lock basins
(`LOKBSN`) and gates (`GATCON`, with their clearances) come from the same
tags. A bridge, lock basin or gate keeps the VHF channel to call it on
(`COMCHA`, from `vhf` or the seamark's `channel`), as do OpenStreetMap's
bridge outlines and lock gates charted without seamark tags. Calling-in
points (`RDOCAL`), where a vessel reports to traffic control, come with
their channel, direction (`ORIENT`) and traffic flow (`TRAFIC`). Harbours
(`HRBFAC`, with their category and VHF channel; a marina mapped as
`leisure=marina` alone counts as one) and small craft facilities
(`SMCFAC`) come from the same tags; one gives way to a charted harbour or
facility within 300 m of it or meeting its outline (a chart's only where it
is shown at every zoom; the OSM object whole,
the charted ones read a mile past the unit, so every unit decides alike;
an OSM one about 1.5 km across or more is always kept, as no unit could
see all the charted ones near it), and the nearest such OSM one names the
charted one where it has no name or channel (found by its id; one without
an id, or about 1.5 km across or more, is left unnamed). Shom's WFS has no bridges, overhead cables or locks, so French waters
take these from OpenStreetMap too, with the wind turbines
Shom does not chart as landmarks and the harbours and small craft
facilities, which give way to Shom's. Dutch bridges,
overhead cables and lock chambers come from Rijkswaterstaat's Fairway
Information Services (FIS, CC0): each opening of a bridge with its
clearance above the waterway's design high water (closed and open for a
movable one) and its width, drawn across the FIS route through it or as a
point where none passes. An OpenSeaMap bridge or cable gives way to a FIS
line across it; beside a FIS point it stays, since a point covers nothing.
FIS's calling-in points (meldpunten, `RDOCAL`) come with their VHF
channels, traffic direction and orientation; an OpenSeaMap calling-in
point gives way to one within 150 m. In every region,
OpenStreetMap's overhead power lines mapped without seamark tags are
charted (`CBLOHD`, with no clearance) over the water they cross, where no
other source charts a cable, and its lock gates (`GATCON`), weirs and dams
(`DAMCON`) where they meet water and no other source charts the same one at
every zoom; a gate tagged as a seamark is charted with the seamarks where
a region charts them. New Zealand is charted from LINZ's chart data
(the New Zealand Hydrographic Authority's Hydro layers, as of April 2023):
its depth areas, contours, soundings, aids, hazards and areas come from the
charts themselves, each chart scale from its own zoom, with land and
buildings from OpenStreetMap. Finland's sea and lakes take their depth
areas, contours, soundings and unsurveyed areas from Traficom's chart
depths the same way, at one scale from the first zoom. Its fairways,
fairway rules and aids come from the Finnish Transport Infrastructure
Agency's register (odc.ftia): the fairway areas swept to a depth, the
navigation lines each fairway is laid out along (`RECTRC`, with the depth
swept and the draught designed for), leading lines (`NAVLNE`), speed,
wake, anchoring and motor-power restrictions (`RESARE`), bridge
clearances from the bridge register and the waterway signs (`BRIDGE`,
drawn across the navigation line under the bridge, or as a disk round it
off the lines, and named after the register's bridge over water within
300 m, or else after its signs where they name more than their fairway),
opening bridges, locks, and the buoys, beacons, daymarks, lights by
sector and racons in service, which OpenSeaMap's marks within a mile give
way to. Traficom charts Finnish waters only:
the Swedish side of the Bothnian Bay, the Quark and the Åland Sea, and
open water beyond Traficom's depth areas, take their depths from the
EMODnet model, like any model region, and the unit's quality counts that
water as `model`. Water neither reaches stays unsurveyed.
Lake Vänern takes its depths from SMHI's 1977 depth map (Svenskt
vattenarkiv, CC BY 4.0) as digitised at 25 m by the vanern-djup project:
the map's 10 m depth classes, the depth between two contours interpolated,
in metres below the lake's mean level, which is the region's datum (S-100
local datum). OpenStreetMap's land polygons count a lake as land, so a
unit whose only water is a lake is charted where a lake model reaches it.
Wrecks in Finnish waters, sea and lakes, come from the Finnish Heritage
Agency's register of cultural heritage sites as well (odc.heritage_wrecks,
CC BY 4.0): some 930 underwater wrecks, mostly old wooden hulls, charted
without a depth, since the register gives none. One within 150 m of a wreck
EMODnet or another source charts gives way to it.

The models on mean sea level (MAPA's contours, ICGC's and the Rion-Antirion
models, Shom's Corsican model) move to LAT by how far LAT lies below mean
sea level in each cell (odc.msl_lat). In Spanish waters that is IHM's
hydrographic vertical reference surface (SRVH, CC BY 4.0), LAT below the
EGM08-REDNAP geoid, the zero of Spain's levelling at Alicante to which
ICGC's heights refer and MAPA's contours are taken to refer; it is the
chart datum IHM defines, so it takes no margin. In French waters it is Shom's
BathyElli mean sea level above ZH. Elsewhere it is the lowest tide the
EOT20 model (DGFI-TUM, CC BY 4.0) predicts hourly over 19 years, scaled to
the lowest tide of the TICON-3 tide gauges (CC BY 4.0) within 100 km and
enlarged by a margin, so a depth reads a little shallower rather than
deeper than on the gauges' LAT: with each of 2,193 gauges predicted from
the others, the separation falls short of the gauge's by more than 0.1 m at
4 % of them and by more than 0.3 m at 2 %, and lies 0.3 m on the shallow
side on average.

Where no survey sounding is near, depth numbers come from the bathymetric
model's own pixels, the shoalest of each area thinned per zoom like the
surveys' soundings but at most one per zoom-14 square (about 230 m wide at
55 degrees); each says in its INFORM that it is a model depth, not a
surveyed sounding. Satellite bands and ETOPO's deep water carry none.

Everywhere, deep water (200 m and more) that no survey or finer model
covers takes its depths from NOAA's ETOPO 2022 global model (about 460 m),
kept well clear of reefs and shores. The index marks it as a coarse model.
