# Data licences and attribution

The charts published in this repository's releases are built from the
sources below. Each chart's MBTiles metadata (`attribution`) repeats the
attribution of the sources it uses. The code in this repository is licensed
separately (Apache-2.0, see `LICENSE`).

## Licence of the published charts

Each published chart unit is a database derived from OpenStreetMap among
other sources, so every unit file is made available as a whole under the
Open Database License (ODbL) 1.0
(<https://opendatacommons.org/licenses/odbl/1-0/>). The attribution of every
source below still applies and travels with each file. A chart built on the
boat by combining units is a derived database under the same terms.

**Not for navigation.** None of these sources is a certified nautical chart,
and neither are the charts built from them.

## Shom

- **Seamarks, regulations, port information, wrecks, place names**: Shom WFS
  `https://services.data.shom.fr/INSPIRE/wfs`.
  Licence Ouverte / Open Licence Etalab 2.0
  (<https://www.etalab.gouv.fr/licence-ouverte-open-licence/>).
  Attribution: "Shom, <year>".
- **Bathymetric surveys (levés bathymétriques)**: Licence Ouverte Etalab 2.0.
  Attribution per survey: "Shom, bathymetric dataset. DOI: 10.17183/<survey>".
  Every sounding names its survey in `INFORM`. Use limitation: product not
  certified for navigation.
- **MNT bathymétrique de façade de la Nouvelle-Calédonie (LAT)**: Licence
  Ouverte Etalab 2.0. Attribution: "Shom-IRD 2021,
  doi:10.17183/MNT_NC100m_TSUCAL_WGS84".
- **Other bathymetric models of the coast (MNT bathymétriques de façade,
  LAT)**: Licence Ouverte Etalab 2.0. Each region file in `regions/` names
  the models it uses and their attribution, for example "Shom 2016, MNT
  bathymétrique de façade de La Réunion (Projet Homonim),
  doi:10.17183/MNT_REU100m_HOMONIM_WGS84". Every unit's attribution lists
  the models of its region. Corsica's model is the one Shom publishes on
  mean sea level (`_NM`); its lowest-astronomical-tide version comes only
  as BAG, which the builder cannot read.
- **Litto3D®**: Shom and IGN's coastal lidar models of mainland France and
  Corsica (Bretagne 2018-2021, Finistère 2014, Iroise 2012, Morbihan 2015,
  Normandie and Hauts-de-France 2016-2018, Nouvelle-Aquitaine 2020-2022,
  Languedoc-Roussillon 2009, 2011 and 2014-2015, PACA 2015, Corse 2017-2018),
  heights on NGF-IGN69 (NGF-IGN78 in Corsica). Licence Ouverte Etalab 2.0.
  Attribution per product: "Shom - IGN, Litto3D <product>", with the
  product's DOI where Shom gives one (for example
  doi:10.17183/L3D_BZH_2018_2021); every sounding names its product in
  `INFORM`. Use limitation: not for navigation. Modified: moved from the
  levelling datum to chart datum (zéro hydrographique), land above the
  highest astronomical tide left out, reduced to the shoalest node per chart
  grid cell. Used for the regions whose file lists `shom-litto3d` in its
  sources.
- **BathyElli v2.1**: Shom's surfaces of chart datum (ZH) and the highest
  astronomical tide (PHMA) above the ellipsoid, mainland France and Corsica.
  Licence Ouverte Etalab 2.0. Attribution: "Shom, 2023. Surfaces BATHYELLI
  2.1". Used with IGN's RAF20 (NGF-IGN69) and RAC23 (NGF-IGN78) geoid grids,
  Licence Ouverte Etalab 2.0, from the PROJ data CDN, to move Litto3D to
  chart datum.

The scanned Shom paper charts (RasterMarine) are under a commercial licence
and are not used.

## EMODnet Bathymetry

EMODnet Digital Bathymetry (DTM 2024), doi:10.12770/cf51df64-56f9-4a99-b1aa-36b8d7b743a1:
"This data product was created by EMODnet (<https://emodnet.ec.europa.eu/en/>),
and is owned by the EU and licensed under the Creative Commons Attribution
4.0 International (CC BY 4.0) license." Use limitation: do not use for
navigation. Used as the bathymetric model of the regions whose file asks
for it (`"dem": [{"source": "emodnet"}]`), outside Shom's coverage.

## Gouvernement de la Nouvelle-Calédonie

Licence Ouverte (<https://data.gouv.nc/>), via the Géorep services.

- Reef geomorphology (IRD / DINUM), mapped from satellite imagery; outlines
  are approximate (tens of metres).
- OBLIC coastal structures of Nouméa, 2016 (DIMENC / SGNC).

## Allen Coral Atlas

Allen Coral Atlas (2022), Imagery, maps and monitoring of the world's
tropical coral reefs, doi:10.5281/zenodo.3833242, Creative Commons
Attribution 4.0 International (CC BY 4.0), through its public WFS. Its
geomorphic map, mapped from satellite imagery down to about 10-15 m, gives
the reef flats, reef crests, patch reefs, back-reef slopes and shallow
lagoons of the regions whose file lists `allen-coral-atlas`, where a finer
reef map has none. Outlines are approximate.

## EMODnet Seabed Habitats

Seagrass cover (Essential Ocean Variable) in Europe and the Caribbean,
version 2025, metadata `39746d9c-4220-425c-bc26-7cb3056c36a5`, downloaded
from `https://files.emodnet-seabedhabitats.eu/data/SeagrassBeds_EOV_2025.zip`.
Its European subset is under Creative Commons Attribution 4.0 International
(CC BY 4.0); its Caribbean subset and every polygon from UNEP-WCMC's Global
Distribution of Seagrasses (map ids starting `WC`) are CC BY-NC 4.0 and are
not used. Attribution: "EMODnet Seabed Habitats (2025): Seagrass cover
(Essential Ocean Variable) in Europe, version 2025, contains information
sourced from multiple organisations through EMODnet Seabed Habitats, CC BY
4.0 (https://creativecommons.org/licenses/by/4.0/)". Modified: dead
Posidonia matte left out, outlines simplified, merged and cut back to the
OpenStreetMap coast. Gives the sea grass areas of the European regions whose
file lists `emodnet-seagrass`.

## NOAA NCEI ETOPO 2022

NOAA National Centers for Environmental Information, 2022: ETOPO 2022
15 Arc-Second Global Relief Model, doi:10.25921/fd45-gt74. NOAA NCEI
distributes it without use restrictions and asks for this citation. Its
ocean depths come largely from GEBCO. Used only for deep water (200 m and
more, away from anything shallower) that no survey or finer model covers.

## Rijkswaterstaat and NSGI (Netherlands)

- **Bathymetrie Nederland - kust en vaklodingen 20 m**: Rijkswaterstaat,
  `https://downloads.rijkswaterstaatdata.nl/bodemhoogte_20mtr/`, Creative
  Commons Zero 1.0 (<https://creativecommons.org/publicdomain/zero/1.0/>).
  Attribution (not required, given anyway): "Rijkswaterstaat, Bathymetrie
  Nederland - kust en vaklodingen 20 m (CC0 1.0)". Heights above NAP, moved
  to LAT with the surfaces below. Used as the bathymetric model of the
  regions whose file asks for it (`"dem": [{"source": "vaklodingen"}]`).
- **Fairway Information Services (FIS)**: Rijkswaterstaat, the `fis_vnds`
  WFS at `https://geo.rijkswaterstaat.nl/services/ogc/gdr/fis_vnds/ows`,
  Creative Commons Zero 1.0
  (<https://creativecommons.org/publicdomain/zero/1.0/>). Attribution (not
  required, given anyway): "Rijkswaterstaat, Fairway Information Services
  (FIS): bridge, overhead cable and lock data, CC0 1.0". Bridge openings,
  overhead cables and pipes and lock chambers of the regions listing
  `rws-fis`.
- **NLGEO2018 and NLLAT2018**: Nederlandse Samenwerking Geodetische
  Infrastructuur (NSGI), the NAP and LAT surfaces above the ellipsoid, from
  the PROJ data CDN, Creative Commons Attribution 4.0 International (CC BY
  4.0). Attribution: "NSGI, NLGEO2018 and NLLAT2018, CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/)".

## BSH and BKG (Germany)

- **Digitales Geländemodell der Nordsee (50 m) und der Ostsee (10 m)**:
  Bundesamt für Seeschifffahrt und Hydrographie (BSH), the seabed models of
  the German North Sea (50 m) and Baltic (10 m), heights above NHN, one
  GeoTIFF per sea from BSH's INSPIRE download service
  (<https://gdi.bsh.de/de/feed/Digital-Terain-Model-of-the-North-Sea-50-m.xml>,
  <https://gdi.bsh.de/de/feed/Digital-Terain-Model-of-the-Baltic-Sea-10-m.xml>),
  Creative Commons Attribution 4.0 International (CC BY 4.0), "Quelle:
  Bundesamt für Seeschifffahrt und Hydrographie". BSH does not permit their
  use for navigation. Attribution: "Quelle: Bundesamt für Seeschifffahrt und
  Hydrographie (BSH), Digitales Geländemodell der Nordsee (50 m) und der
  Ostsee (10 m) (...), CC BY 4.0 (...); modified: moved from NHN to LAT and
  resampled onto the chart grid, the Baltic to the shoalest sample per chart
  grid cell; not suitable for navigation". Moved to LAT
  with GCG2016, DKLAT(2023) and NLLAT2018. Used as the bathymetric model of
  the regions whose file asks for it (`"dem": [..., {"source": "bsh"}]`).
- **SVDB surveys**: Bundesamt für Seeschifffahrt und Hydrographie (BSH),
  the surveys of its Seevermessungsdatenbank (1 m multibeam grids and
  single-beam lines since 2012, depths below NHN), through the SVDB portal
  <https://svdb-portal.bsh.de>, Creative Commons Zero (CC0 1.0). BSH states
  the data is not suitable for navigation. No attribution is required; the
  units name it: "Bundesamt für Seeschifffahrt und Hydrographie (BSH),
  Seevermessungsdatenbank (SVDB, ...), CC0 1.0; modified: moved from NHN to
  LAT and reduced to the shoalest sounding per chart grid cell; not suitable
  for navigation". Moved to LAT as BSH's model is, for the regions whose
  file lists `bsh-surveys` in its sources.
- **DGM-W**: Wasserstraßen- und Schifffahrtsverwaltung des Bundes (WSV),
  the digital terrain models of the Ems (2015, 5 m), Jade (2018, 5 m), Weser
  (2021, 2 m) and outer Elbe (2024, 1 m) estuaries, heights above NHN, from
  the archive at <https://www.kuestendaten.de>, under the
  Geodatennutzungsverordnung (GeoNutzV,
  <https://www.geodatenzentrum.de/docpdf/geonutzv.pdf>), which allows use
  and redistribution with a source note. Attribution, with a change note:
  "© Wasserstraßen- und Schifffahrtsverwaltung des Bundes (WSV), DGM-W Ems
  2015, Jade 2018, Weser 2021 and Außenelbe 2024 (...), GeoNutzV (...);
  modified: cut to the estuaries, moved from NHN to LAT and resampled onto
  the chart grid; not suitable for navigation". Only the estuaries seaward
  of Emden, Bremerhaven and Cuxhaven are used: up the tidal rivers chart
  datum is set in steps rather than at LAT. Moved to LAT as BSH's model is,
  for the regions whose file asks for it (`"dem": [..., {"source": "wsv"}]`).
- **GCG2016**: Bundesamt für Kartographie und Geodäsie (BKG), the German
  quasigeoid (NHN above the ellipsoid), from the PROJ data CDN, Creative
  Commons Attribution 4.0 International (CC BY 4.0). Attribution:
  "© Bundesamt für Kartographie und Geodäsie (BKG), GCG2016, CC BY 4.0".
- **DKLAT(2023)**: Agency for Data Supply and Infrastructure (Denmark), LAT
  above the ellipsoid, which reaches German waters from 53.8 N, from the
  PROJ data CDN, Creative Commons Attribution 4.0 International (CC BY 4.0).
  Attribution: "Agency for Data Supply and Infrastructure, DKLAT(2023), CC BY 4.0".

## Kartverket (Norway)

Dybdedata, terrengmodell 50 m: Kartverket's seabed terrain model, depths on
sjøkartnull (the datum of Norway's charts: LAT, or 0.2 to 0.3 m below it
in the Skagerrak and the inner Oslofjord), through its WCS
`https://wms.geonorge.no/skwms1/wms.dtm2`, Creative Commons Attribution 4.0
International (CC BY 4.0). Attribution: "© Kartverket, Dybdedata
terrengmodell 50 m, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)".
Used as the bathymetric model of the regions whose file asks for it
(`"dem": [{"source": "kartverket"}]`).

## INFOMAR (Ireland)

INFOMAR's bathymetry of Irish waters (Geological Survey Ireland and the
Marine Institute), the 10 m inshore and 25 m grids on Lowest Astronomical
Tide, through the image services
`https://gsi.geodata.gov.ie/imagehost/rest/services/Marine/IE_GSI_MI_Bathymetry_10m_Inshore_IE_WGS84_LAT_GRID/ImageServer`
and `..._25m_IE_Waters_WGS84_LAT_GRID`, Creative Commons Attribution 4.0
International (CC BY 4.0), "not suitable for navigation purposes".
Attribution: "Contains Irish Public Sector Data (Geological Survey Ireland
& Marine Institute) licensed under a Creative Commons Attribution 4.0
International (CC BY 4.0) licence". Used as the bathymetric model of the
regions whose file asks for it (`"dem": [..., {"source": "infomar"}]`).

## Canadian Hydrographic Service (Canada)

The Canadian Hydrographic Service's Non-Navigational (NONNA) bathymetric
data, NONNA-10 and NONNA-100, on chart datum, through the service
`https://nonna-geoserver.data.chs-shc.ca/geoserver/wcs`, used under the
CHS NONNA Licence (<https://data.chs-shc.ca>), which allows derivative
products to be made and distributed, sold included, and asks every
derivative product to show its notice in a prominent place. CHS's
Intellectual Property and Licensing office confirmed this for these charts
(November 2026). The data shall not be used for navigation, and its
copyright stays with His Majesty the King in Right of Canada: the ODbL
under which a chart unit is published grants no rights in the depths
derived from NONNA, which stay subject to the CHS NONNA Licence. The notice
every unit built from NONNA carries in its attribution:

> This product was made by Open Data Charts and contains intellectual
> property of the Canadian Hydrographic Service (CHS) of the Department of
> Fisheries and Oceans. This product does not meet the requirements of the
> Navigation Safety Regulations, 2020 under the Canada Shipping Act, 2001.
> Charts and publications issued by or on the authority of CHS must be used
> to meet the requirements of those regulations. The copyright in the data
> are and remain the property of His Majesty the King in Right of Canada and
> shall not be sold, licensed, leased, assigned or given to a third party.
> The incorporation of CHS data in this product does not constitute an
> endorsement or an approval of this product by the Canadian Hydrographic
> Service, the Department of Fisheries and Oceans or His Majesty the King in
> Right of Canada.

Used as the bathymetric model of the regions whose file asks for it
(`"dem": [{"source": "nonna"}]`). If CHS ends the licence, the units built
from NONNA are withdrawn from the releases and the index.

## Provincial aquaculture leases (Canada)

The marine aquaculture sites of three provinces, each used under its
province's Open Government Licence, which allows the information to be
copied, modified and distributed, commercially included, with its
attribution. Only granted sites are charted, as farm outlines, for the
regions whose file lists `canada-aquaculture` in its sources.

- **Nova Scotia**: Nova Scotia Marine Aquaculture Leases
  (<https://data.novascotia.ca/d/h57h-p9mm>), Open Government Licence -
  Nova Scotia. Attribution: "Contains information licensed under the Open
  Government Licence - Nova Scotia: Nova Scotia Marine Aquaculture Leases;
  not suitable for navigation".
- **New Brunswick**: Marine Aquaculture Site Mapping Program (MASMP) -
  Shellfish (<https://gnb.socrata.com/d/2wbf-xbqy>), Open Government
  Licence - New Brunswick. Attribution: "Contains information licensed
  under the Open Government Licence - New Brunswick: Marine Aquaculture
  Site Mapping Program (MASMP) - Shellfish; not suitable for navigation".
- **British Columbia**: the aquaculture Crown land tenures of
  `WHSE_TANTALIS.TA_CROWN_TENURES_SVW` (BC Geographic Warehouse,
  <https://openmaps.gov.bc.ca/geo/pub/wfs>), Open Government Licence -
  British Columbia. Attribution: "Contains information licensed under the
  Open Government Licence - British Columbia: Crown tenures (aquaculture);
  not suitable for navigation".

## LINZ (New Zealand)

The Hydro layers of the LINZ Data Service (<https://data.linz.govt.nz>):
the New Zealand Hydrographic Authority's chart data as S-57 objects, one
layer per object class and chart scale, published April 2023, through the
service's WFS (an account key, kept as the repository secret
`LINZ_API_KEY`). Creative Commons Attribution 4.0 International (CC BY 4.0).
Attribution: "Sourced from the LINZ Data Service (https://data.linz.govt.nz)
and licensed for reuse under the CC BY 4.0 licence: New Zealand
Hydrographic Authority chart data (Hydro layers, as of April 2023)". Used
for the depths, aids, hazards and areas of the regions that list
`linz-hydro`; the layers taken are in `odc/linz_hydro_layers.json`.

## Estonian Transport Administration (Estonia)

The Estonian Transport Administration's (Transpordiamet) rocks, wrecks and
obstructions from its hydrographic information system (HIS), through its
open WFS (`https://his.vta.ee:8443/HIS/WFS`), and its spot soundings, read
from the images of its open WMS (`https://his.vta.ee:8443/HIS/WMS`). The
administration's hydrographic department allows the use of both services
for these charts with a reference to the data source, on three conditions: not for navigation, not for sale,
and not for use in derived products intended for sale (November 2026). The
ODbL under which a chart unit is published grants no rights in these
objects, which stay subject to those conditions. The notice every unit
built from them carries in its attribution:

> Source: Estonian Transport Administration (Transpordiamet), hydrographic
> information system (https://his.vta.ee:8443/HIS/WFS and /HIS/WMS): rocks,
> wrecks and obstructions, and spot soundings read from its map images. Not
> for navigation. Not for sale; not to be used in derived
> products intended for sale. The ODbL of these charts grants no rights in
> this data

Used by the regions that list `vta-his` (rocks, wrecks, obstructions) or
`vta-his-depth` (soundings). Rocks deeper than 10 m are left out; rocks of
unknown depth are kept.

## Traficom (Finland)

The Finnish Transport and Communications Agency's (Traficom) chart depths
of Finnish waters, sea and lakes: depth areas, dredged areas, depth
contours, soundings and unsurveyed areas, through its WFS
(`https://julkinen.traficom.fi/inspirepalvelu/rajoitettu/wfs`). Creative
Commons Attribution 4.0 International (CC BY 4.0), Traficom's open data
licence, as Traficom's copyright team confirmed for these charts (November
2026). Attribution: "Source: The Finnish Transport and Communications
Agency (Traficom). Not for navigational purposes. Does not meet the
requirements set for official nautical charts". This project publishes the
charts derived from them under the ODbL with that attribution. Used for the
depths of the regions that list `traficom-depths`.

The same service holds Traficom's routeing measures (traffic separation
schemes, deep-water and two-way routes, precautionary areas), which
`traficom-routeing` would chart. Its licence text counts route planning as
a navigational purpose, and the confirmation above names the depths only,
so no region lists that source until Traficom confirms the routeing
measures may be published the same way.

## Finnish Transport Infrastructure Agency (Finland)

The Finnish Transport Infrastructure Agency's (Väylävirasto) fairway areas
and the depth each is swept clear to, through its open WFS
(`https://avoinapi.vaylapilvi.fi/vaylatiedot/ows`, layer
`vesivaylatiedot:vaylaalueet_uusi`), and the rest of its fairway register
through the same service: navigation lines, leading lines, the fairway
register, restriction areas, waterway signs, the bridge register's
clearances over waterways (`taitorakenteet:silta`), canals and locks, and
the aids to navigation with their daymarks, lights, light sectors and
racons (odc.ftia). Creative Commons Attribution 4.0 International (CC BY
4.0); every layer says it is not for navigation. Attribution: "Source:
Finnish Transport Infrastructure Agency (Väylävirasto)". The fairway
areas are charted as dredged areas (`DRGARE`) at their swept depth, which
take the place of Traficom's depth areas where they overlap (Traficom's
depth areas stay everywhere else), and navigation areas also as route
parts (`TWRTPT`), in the regions that list `ftia-fairways`; the register's
objects in the regions that list `ftia-lines`, `ftia-restrictions`,
`ftia-clearances` and `ftia-aids`.

## EMODnet high-resolution DTMs (Portugal)

The Instituto Hidrográfico's (IHPT) high-resolution DTMs of Portuguese
ports, estuaries and coasts, Madeira and the Azores, on LAT, downloaded
from EMODnet Bathymetry (`https://downloads.emodnet-bathymetry.eu/high_resolution/`),
whose records give Creative Commons Attribution 4.0 International (CC BY
4.0) and "do not use for navigation". The coastal lidar models are by the
Agência Portuguesa do Ambiente (APA) and the Instituto Geográfico Português
(IGeo), distributed by IHPT. Attribution: "Instituto Hidrográfico (IHPT),
high-resolution DTMs from EMODnet Bathymetry (https://emodnet.ec.europa.eu),
CC BY 4.0", naming APA and IGeo where the lidar models are used. Used as
the bathymetric models of the regions whose file lists them
(`"dem": [..., {"source": "emodnet-hr", "dtms": [...]}]`).

## Instituto Hidrográfico: Modelo batimétrico do Estuário do Tejo (Portugal)

The Instituto Hidrográfico's (IHPT) bathymetric model of the Tagus estuary
up to Vila Franca de Xira, from IH surveys of 2000 to 2009: a 25 m grid on
PT-TM06/ETRS89 of heights above Zero Hidrográfico (ZH, Portugal's chart
datum), listed on dados.gov.pt as a High Value Dataset under Creative
Commons Attribution 4.0 International (CC BY 4.0), as IH confirmed for this
project (request 0332_2026). IH sent the file on request; it is mirrored
unchanged in this repository's release `ih-models`. Attribution: "Instituto
Hidrográfico (IHPT): Modelo batimétrico do Estuário do Tejo (surveys 2000
to 2009), CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)".
Modified: reduced to the shoalest height per grid cell, land above 5 m
left out. Used as a bathymetric model of the regions whose file asks for it
(`"dem": [{"source": "ih-tejo"}]`), under IH's EMODnet DTMs where they
reach.

## EMODnet high-resolution DTMs (United Kingdom)

The British Geological Survey's (BGS) multibeam DTMs of Scottish and North
East English waters (sea lochs, firths, Shetland, Arran, Tiree and others,
on Admiralty chart datum) and OceanWise's composite DTM of Mount's
Bay, Cornwall (on LAT), downloaded from EMODnet Bathymetry
(`https://downloads.emodnet-bathymetry.eu/high_resolution/`). Their records
publish them for public access marked "do not use for navigation", without
naming a further licence. Attribution: "British Geological Survey (BGS),
high-resolution multibeam DTMs from EMODnet Bathymetry
(https://emodnet.ec.europa.eu)" and "OceanWise, Mount's Bay composite DTM
from EMODnet Bathymetry (https://emodnet.ec.europa.eu)". Used as the
bathymetric models of the regions whose file lists them, as above.

## EMODnet high-resolution DTM (Belgium)

Vlaamse Hydrografie's (Agentschap Maritieme Dienstverlening en Kust)
composite multibeam DTM of the Belgian coastal waters, on LAT, downloaded
from EMODnet Bathymetry (`https://downloads.emodnet-bathymetry.eu/high_resolution/`).
Licence: CC BY 4.0, as the record's metadata states (alongside "do not
use for navigation"). The charts are not for navigation. Attribution:
"Vlaamse Hydrografie (Agentschap Maritieme Dienstverlening en Kust),
multibeam DTM of the Belgian coastal waters from EMODnet Bathymetry
(https://emodnet.ec.europa.eu), CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/); modified: reduced to the
shoalest depth per chart grid cell and resampled onto the chart grid; not
to be used for navigation". Used by the Belgium region and
the units of the Channel and England and Wales regions it reaches.

## ICGC (Catalonia)

Batimetria de la costa de Catalunya v2.1: the Institut Cartogràfic i
Geològic de Catalunya's topobathymetric elevation model of the Catalan coast
(1 m, heights above mean sea level at Alicante), published at
`https://datacloud.icgc.cat/datacloud/batimetria/` and mirrored unchanged,
in parts, in this repository's release `icgc`, Creative Commons
Attribution 4.0 International (CC BY 4.0). ICGC states that it may not be
used for navigation. Attribution: "Institut Cartogràfic i Geològic de
Catalunya (ICGC), Batimetria de la costa de Catalunya v2.1, CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/)". Used as the bathymetric
model of the regions whose file asks for it (`"dem": [{"source": "icgc"}]`).

## SMHI, Svenskt vattenarkiv (Sweden)

Lake Vänern depth map with 10 m contour interval (Vänern - djupkarta med
10 m ekvidistans), Liber Kartor, Stockholm 1977, compiled by Lars
Håkanson, SVAR object 647666-129906, from SMHI's Svenskt vattenarkiv,
Creative Commons Attribution 4.0 International (CC BY 4.0), as SMHI
confirmed for all its downloadable maps in December 2026. Attribution:
"Source: Svenskt vattenarkiv SMHI". Digitised by the vanern-djup project
(github.com/ericalnemar/vanern-djup, data CC BY 4.0): colour-classified,
interpolated between the map's depth classes, georeferenced to SWEREF 99
TM and aligned with Lantmäteriet's shoreline, 25 m, in metres below the
lake's mean level. Modified: resampled onto the chart grid. Used as the
bathymetric model of the regions whose file asks for it
(`"dem": [{"source": "svar-vanern"}]`).

## University of Patras (Greece)

Multibeam bathymetry of the Rion-Antirion strait, May 2019: the University
of Patras' 5 m grid of the sills between the Gulfs of Patras and Corinth
(whole metres, mean sea level), published on PANGAEA,
doi:10.1594/PANGAEA.938342, Creative Commons Attribution 4.0 International
(CC BY 4.0). Attribution: "Christodoulou, D. et al. (2021): Multibeam
bathymetry processed data surveyed in 2019 at the Rion-Antirion Bridge,
eastern Gulf of Patras and western Gulf of Corinth, University of Patras,
PANGAEA, doi:10.1594/PANGAEA.938342, CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/)". Modified: reduced to the
shoalest depth per chart grid cell. Used as a bathymetric model of the
regions whose file asks for it (`"dem": [{"source": "rion-antirion"}]`).

## MAPA (Spain)

Batimetría de la Plataforma Continental (Cartografiado Marino): the
Ministerio de Agricultura, Pesca y Alimentación's Secretaría General de
Pesca multibeam surveys of the Spanish continental shelf as 5 m depth
contours (heights above mean sea level), metadata
`b32aed3e-d6aa-4781-9efe-a94882049f41`, from its OGC API - Features at
`https://wmts.mapama.gob.es/sig-api/ogc/features/v1/collections/pesca:ccmm_batimetria_plataforma/items`,
Creative Commons Attribution 4.0 International (CC BY 4.0). Attribution:
"Ministerio de Agricultura, Pesca y Alimentación (MAPA), Secretaría General
de Pesca: Batimetría de la Plataforma Continental (Cartografiado Marino),
CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)". Modified: the
contours gridded, the water between them interpolated and moved to chart
datum. Used as a bathymetric model of the regions whose file asks for it
(`"dem": [{"source": "mapa", ...}]`).

## Geoscience Australia and AIMS (Australia)

- **AusBathyTopo**: Geoscience Australia's depth models, heights above
  approximate mean sea level, with the Australian Hydrographic Office's
  surveys in them, from `https://files.ausseabed.gov.au/survey/`, Creative
  Commons Attribution 4.0 International (CC BY 4.0), "not to be used for
  navigation":
  - AusBathyTopo (Great Barrier Reef) 30m 2020
    (<http://pid.geoscience.gov.au/dataset/ga/115066>)
  - AusBathyTopo (Northern Australia) 30m 2018
    (<http://pid.geoscience.gov.au/dataset/ga/121620>)
  - AusBathyTopo (Torres Strait) 30m 2023
    (<https://data.gov.au/data/dataset/16cc06d1-1962-477c-b738-8b4b5dcfcc8e>)
  - AusBathyTopo (Bass Strait) 30m 2022
    (<http://pid.geoscience.gov.au/dataset/ga/147043>)
  - AusBathyTopo 250m (Australia) 2026 Grid
    (<https://data.gov.au/data/dataset/ausbathytopo-250m-australia-2026-grid-a-national-scale-depth-and-elevation-dataset-and-derived->),
    the national model, under the others where a region asks for it

  The catalogue records of the first two also carry a notice that material
  in them is reproduced by permission of the Australian Hydrographic
  Service. Geoscience Australia confirmed by e-mail on 23 November 2026
  that this lineage section is there for attribution only and does not
  affect the CC BY 4.0 licence, which applies to the entire product and
  allows derivative works, commercial ones included, with attribution to
  Geoscience Australia. Attribution follows Geoscience Australia's citation
  guide, with a change note, for example: "Geoscience Australia (2020),
  AusBathyTopo (Great Barrier Reef) 30m 2020 - A High-resolution Depth
  Model, Geoscience Australia, Canberra, (...): © Commonwealth of Australia
  (Geoscience Australia) 2020, CC BY 4.0 (...); modified: moved from mean
  sea level to LAT and resampled onto the chart grid; not to be used for
  navigation". Used as the bathymetric model of the regions whose file asks
  for it (`"dem": [{"source": "ausseabed"}]`, with `"national": true` for
  the national model under the 30 m ones), only in chunks that reach water
  shallower than 300 m.
- **NSW bathymetry**: "NSW bathymetry sourced from multibeam and marine
  lidar surveys", a 5 m model of the New South Wales coast and its
  harbours on the Australian Height Datum (about mean sea level), by the
  NSW Department of Climate Change, Energy, the Environment and Water
  (<https://data.gov.au/data/dataset/nsw-nsw-bathymetry-sourced-from-multibeam-and-marine-lidar-surveys>),
  © State of New South Wales, Creative Commons Attribution 3.0 Australia
  (CC BY 3.0 AU). The portal's download is behind bot protection, so the
  archive was downloaded by hand and is mirrored unchanged in this
  repository's release `nsw-bathymetry`, from which the build reads it.
  Attribution: "NSW Department of Climate Change, Energy, the Environment
  and Water, NSW bathymetry sourced from multibeam and marine lidar surveys
  (...): © State of New South Wales, CC BY 3.0 AU (...); modified: moved
  from the Australian Height Datum to LAT and resampled onto the chart
  grid; not to be used for navigation". Used with AusBathyTopo in the
  regions whose extent it reaches.
- **AusSeabed surveys**: the survey grids Geoscience Australia publishes
  through AusSeabed (<https://www.ausseabed.gov.au>), listed with their
  licence in AusSeabed's marine data register; only those under Creative
  Commons Attribution 4.0 International (CC BY 4.0) are used, the
  restricted ones of state agencies and ports are not. © Commonwealth of
  Australia (Geoscience Australia, the Australian Hydrographic Office and
  the other custodians the register names). Heights above mean sea level
  (EGM2008 or AHD), or on LAT where a survey publishes that grid; the units
  name each survey in its soundings' INFORM. Attribution: "Geoscience
  Australia, AusSeabed survey grids (https://www.ausseabed.gov.au): ©
  Commonwealth of Australia, CC BY 4.0 (...); modified: moved from mean sea
  level to LAT and reduced to the shoalest value per chart grid cell; not
  to be used for navigation". For the regions whose file lists
  `ausseabed-surveys` in its sources.
- **Tidal statistics for Australia**: the Australian Institute of Marine
  Science's Lowest Predicted Tide over 2021 to 2025 from the EOT20 tide
  model, standing for LAT, published on eAtlas
  (doi:10.26274/z8b6-zx94), CC BY 4.0. EOT20 (Hart-Davis et al. 2021,
  SEANOE, doi:10.17882/79489) is CC BY 4.0 too. Attribution: "AIMS, Tidal
  Statistics for Australia derived from the EOT20 tidal model (NESP MaC
  3.17), doi:10.26274/z8b6-zx94, CC BY 4.0" and "Hart-Davis et al. (2021),
  EOT20 – A global Empirical Ocean Tide model from multi-mission satellite
  altimetry, SEANOE, doi:10.17882/79489, CC BY 4.0". Used to move
  AusBathyTopo to LAT.
- **Tasmania Marine Farm Leases**: the marine farm lease boundaries of the
  LIST (<https://services.thelist.tas.gov.au/arcgis/rest/services/Public/CadastreAndAdministrative/MapServer/19>),
  © State of Tasmania, Creative Commons Attribution 3.0 Australia
  (CC BY 3.0 AU). Attribution: "Tasmania Marine Farm Leases, the LIST (c)
  State of Tasmania, CC BY 3.0 AU
  (https://creativecommons.org/licenses/by/3.0/au/); not suitable for
  navigation". Charted as farm outlines for the regions whose file lists
  `tasmania-aquaculture` in its sources.

## OpenStreetMap

© OpenStreetMap contributors, Open Database License (ODbL) 1.0
(<https://opendatacommons.org/licenses/odbl/>). Used for coastlines, land,
harbour structures, reefs, buildings near the sea and peaks.

## Copernicus DEM GLO-30

"Copernicus DEM GLO-30, © DLR e.V. 2010-2014 and © Airbus Defence and Space
GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA".
Used for the land contours.
