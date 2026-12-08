"""The Balearic Government's posidonia meadows where anchoring is regulated
under Decree 25/2018 on the conservation of Posidonia oceanica (CC BY), for
regions listing `caib-posidonia`, charted as restricted areas with anchoring
restricted (RESARE, RESTRN 2): the decree lets boats anchor there only off
the meadow, on sand, and only as its rules for each meadow allow.
"""

from odc import shom
from odc.canada_aquaculture import part_id

URL = (
    'https://intranet.caib.es/opendatacataleg/files/dataset/zones-a-regular-decret-25-2018/'
    'zones-a-regular-decret-25-2018.geojson'
)
SOURCE = 'Govern de les Illes Balears, Decret 25/2018, Posidonia oceanica (CC BY)'
RESTRN_ANCHORING_RESTRICTED = 2


def fetch():
    return shom.get_json(URL, timeout=600)


def areas(collection):
    out = []
    seen = {}
    for f in collection.get('features') or ():
        if not f.get('geometry'):
            continue
        out.append(
            {
                'type': 'Feature',
                'id': part_id('caib-posidonia', f['geometry'], seen),
                'properties': {'OBJL': 'RESARE', 'RESTRN': str(RESTRN_ANCHORING_RESTRICTED), 'INFORM': SOURCE},
                'geometry': f['geometry'],
            }
        )
    return out
