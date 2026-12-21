"""The Spanish Navy's exercise areas from the Instituto Hidrográfico de la
Marina's carta OF (CC BY 4.0), through its WFS, for regions listing
`ihm-exercise-areas`: the submarine, surface and amphibious exercise areas
in force as military practice areas (`MIPARE`), and a deactivated area
that served as an explosives dump as a dumping ground (`DMPGRD`), since
what was dumped stays. Charted outlines of the same class elsewhere (EMODnet's
military areas, OpenSeaMap's) give way to these where both chart one
(odc.seamarks.outlined_in).
"""

from odc import ihm_cables, seamarks

WFS = 'https://ideihm.covam.es/wfs/CartaOF'
LAYERS = ('ze:submarinos', 'ze:superficie', 'ze:anfibios')
SOURCE = 'IHM carta OF'
ATTRIBUTION = (
    'Zonas de ejercicios IHM CC BY 4.0 ideihm.covam.es: exercise areas of the carta OF, Instituto Hidrográfico '
    'de la Marina, https://ideihm.covam.es/wfs/CartaOF (https://creativecommons.org/licenses/by/4.0/); '
    'modified: areas in force as military practice areas, former explosives dumps as dumping grounds'
)
IN_FORCE = 'ACTIVADA'
CATMPA_GENERAL = 1
CATMPA_TORPEDO = 2
CATMPA_SUBMARINE = 3
CATMPA_MINE_LAYING = 5
CATDPG_EXPLOSIVES = 4
# Words of an area's description that name the exercise S-57 has a category for.
EXERCISES = {'torpedo': CATMPA_TORPEDO, 'submarino': CATMPA_SUBMARINE, 'minas': CATMPA_MINE_LAYING}
EXPLOSIVES_DUMP = 'vertedero de explosivos'


def categories(layer, inform):
    if layer == 'ze:submarinos':
        return [CATMPA_SUBMARINE]
    found = {CATMPA_GENERAL} | {code for word, code in EXERCISES.items() if word in inform.lower()}
    return sorted(found) if layer == 'ze:superficie' else [CATMPA_GENERAL]


def area(layer, row):
    """(class, S-57 attributes) of one area, or None for one not charted."""
    inform = (row.get('INFORM') or '').strip()
    attrs = {'INFORM': f'{inform} ({SOURCE})' if inform else SOURCE}
    seamarks.put(attrs, 'OBJNAM', (row.get('OBJNAM') or '').strip() or None)
    if row.get('STATUS') == IN_FORCE:
        attrs['CATMPA'] = ','.join(str(code) for code in categories(layer, inform))
        return 'MIPARE', attrs
    if EXPLOSIVES_DUMP in inform.lower():
        attrs['CATDPG'] = str(CATDPG_EXPLOSIVES)
        return 'DMPGRD', attrs
    return None


def features(bounds, get=ihm_cables.get_page, matched=ihm_cables.get_matched):
    """GeoJSON features with OBJL of the areas meeting bounds (minlon,
    minlat, maxlon, maxlat)."""
    window = ihm_cables.box(bounds)
    out = []
    for layer in LAYERS:
        for row in ihm_cables.rows(WFS, layer, get, matched):
            found = area(layer, row)
            if found is None or row['geom'].IsEmpty() or not row['geom'].Intersects(window):
                continue
            objl, attrs = found
            key = 'ID' if 'ID' in row else 'id'
            ident = f'{SOURCE} {layer.split(":")[1]}.{ihm_cables.identifier(row, key)}'
            out.append(ihm_cables.feature(ident, row['geom'], {'OBJL': objl, **attrs}))
    return out
