import io
import json
import urllib.parse

import pytest

pytest.importorskip('osgeo')
from osgeo import ogr  # noqa: E402

from odc import seabed, shom, sources  # noqa: E402
from odc.build_unit import bbox_polygon, seabed_areas, tiled_parts  # noqa: E402


def square(lon, lat, size=0.001):
    return {
        'type': 'Polygon',
        'coordinates': [[[lon, lat], [lon + size, lat], [lon + size, lat + size], [lon, lat + size], [lon, lat]]],
    }


def write_squares(tmp_path, squares):
    """squares: file name -> [(class name, geometry)]."""
    directory = tmp_path / 'aca-benthic'
    directory.mkdir(exist_ok=True)
    for name, patches in squares.items():
        with open(directory / name, 'w', encoding='utf-8') as fh:
            for cls, geometry in patches:
                fh.write(
                    json.dumps({'type': 'Feature', 'properties': {'class_name': cls}, 'geometry': geometry}) + '\n'
                )
    return str(directory)


def test_each_bottom_type_charts_as_its_s57_class():
    assert seabed.attributes('Sand')[1]['NATSUR'] == '4'
    assert seabed.attributes('Rock')[1]['NATSUR'] == '9'
    objl, coral = seabed.attributes('Coral/Algae')
    assert objl == 'SBDARE' and coral['NATSUR'] == '14' and 'NATQUA' not in coral
    rubble = seabed.attributes('Rubble')[1]
    assert (rubble['NATSUR'], rubble['NATQUA'], rubble['WATLEV']) == ('14', '4', '3')
    objl, grass = seabed.attributes('Seagrass')
    assert objl == 'WEDKLP' and grass['CATWED'] == '3' and 'NATSUR' not in grass
    assert 'Microalgal Mats' not in seabed.ACA_CLASSES


def test_bottom_types_merge_per_type_count_once_and_leave_out_the_land(tmp_path):
    sand = [('Sand', square(166.40, -22.35)), ('Sand', square(166.401, -22.35))]
    directory = write_squares(
        tmp_path,
        {
            'benthic_-23_+166.geojsonseq': [
                *sand,
                ('Seagrass', square(166.42, -22.35)),
                ('Rubble', square(166.44, -22.35)),
            ],
            # the same patch seen from a neighbouring square
            'benthic_-23_+165.geojsonseq': sand[:1],
        },
    )
    bbox = (166.39, -22.36, 166.45, -22.33)
    land = ogr.CreateGeometryFromJson(json.dumps(square(166.44, -22.35, 0.0005)))
    layers = seabed_areas(directory, bbox_polygon(*bbox), tiled_parts(land, bbox))
    assert sorted(layers) == ['SBDARE', 'WEDKLP']
    areas = sorted((attrs['NATSUR'], round(geom.GetArea() * 1e6, 2)) for geom, attrs, _ in layers['SBDARE'])
    assert areas == [('14', 0.75), ('4', 2.0)]
    assert all(attrs['_minzoom'] == seabed.MINZOOM for _, attrs, _ in layers['SBDARE'] + layers['WEDKLP'])
    ((grass, attrs, ident),) = layers['WEDKLP']
    assert grass.GetArea() == pytest.approx(1e-6) and ident is None


def test_a_box_without_bottom_types_charts_none(tmp_path):
    directory = write_squares(tmp_path, {'benthic_-23_+166.geojsonseq': [('Sand', square(166.9, -22.9))]})
    assert seabed_areas(directory, bbox_polygon(166.39, -22.36, 166.45, -22.33), []) == {}


def test_the_fetch_asks_only_for_charted_types_and_patches_large_enough(monkeypatch, tmp_path):
    asked = []

    def get(url, **kw):
        asked.append(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query))
        return io.BytesIO(b'numberMatched="1"')

    def get_json(url, **kw):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        assert query['typeNames'] == [sources.ACA_BENTHIC]
        return {
            'features': [
                {'id': 'x.1', 'properties': {'class_name': 'Sand', 'area_sqkm': 0.01}, 'geometry': square(166.4, -22.4)}
            ]
        }

    monkeypatch.setattr(shom, 'get', get)
    monkeypatch.setattr(shom, 'get_json', get_json)
    monkeypatch.setattr(sources, 'fetch_bounds', lambda region: (166.2, -22.6, 166.8, -22.2))
    sources.fetch_aca_benthic({'sources': ['allen-coral-atlas-benthic']}, str(tmp_path))
    files = sorted(p.name for p in (tmp_path / 'aca-benthic').iterdir())
    assert files == ['benthic_-23_+166.geojsonseq']
    (line,) = (tmp_path / 'aca-benthic' / files[0]).read_text().splitlines()
    assert json.loads(line)['properties'] == {'class_name': 'Sand'}
    cql = asked[0]['CQL_FILTER'][0]
    assert "'Microalgal Mats'" not in cql and "'Rubble'" in cql and f'area_sqkm >= {seabed.MIN_PATCH_KM2}' in cql


def test_a_region_without_the_source_fetches_no_bottom_types(tmp_path):
    (tmp_path / 'aca-benthic').mkdir()
    sources.fetch_aca_benthic({'sources': ['allen-coral-atlas']}, str(tmp_path))
    assert not (tmp_path / 'aca-benthic').exists()


def test_an_outline_loses_its_pixel_steps():
    step = 0.0000449  # the map's 5 m pixel
    ring = [[166.0, -22.0]]
    for _ in range(20):
        x, y = ring[-1]
        ring += [[x + step, y], [x + step, y + step]]
    ring += [[166.0 + 20 * step, -22.0], [166.0, -22.0]]
    simplified = seabed.outline({'type': 'Polygon', 'coordinates': [ring]})
    assert len(simplified['coordinates'][0]) < 10


def test_a_patch_comes_out_alike_in_two_boxes_that_both_hold_it(tmp_path):
    # a jagged patch over the edge of the first box, and a sliver of it inside
    ring = [[166.400 + 0.0001 * i, -22.350 + (0.00003 if i % 2 else 0)] for i in range(40)]
    ring += [[166.404, -22.346], [166.400, -22.346], ring[0]]
    patch = {'type': 'Polygon', 'coordinates': [ring]}
    directory = write_squares(tmp_path, {'benthic_-23_+166.geojsonseq': [('Sand', patch)]})
    overlap = bbox_polygon(166.399, -22.351, 166.4002, -22.345)
    pieces = []
    for box in ((166.39, -22.36, 166.4002, -22.34), (166.399, -22.351, 166.41, -22.345)):
        layers = seabed_areas(directory, bbox_polygon(*box), [])
        ((geom, _, _),) = layers['SBDARE']
        pieces.append(geom.Intersection(overlap))
    assert pieces[0].GetArea() > 0
    assert pieces[0].SymDifference(pieces[1]).GetArea() == pytest.approx(0, abs=1e-14)
