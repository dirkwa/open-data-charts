import json

import pytest

pytest.importorskip('osgeo')
from osgeo import ogr, osr  # noqa: E402

from odc import seagrass, sources  # noqa: E402
from odc.build_unit import bbox_polygon, seagrass_areas, tiled_parts  # noqa: E402


def write_shapefile(path, meadows):
    """meadows: (wkt, map_id, hab_origin)."""
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    data = ogr.GetDriverByName('ESRI Shapefile').CreateDataSource(str(path))
    layer = data.CreateLayer('meadows', srs, ogr.wkbPolygon25D)
    layer.CreateField(ogr.FieldDefn('map_id', ogr.OFTString))
    layer.CreateField(ogr.FieldDefn('hab_origin', ogr.OFTString))
    for wkt, map_id, origin in meadows:
        feature = ogr.Feature(layer.GetLayerDefn())
        feature.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
        feature.SetField('map_id', map_id)
        if origin is not None:
            feature.SetField('hab_origin', origin)
        layer.CreateFeature(feature)
    data = None


def square(lon, lat, size=0.01, z=None):
    corners = [(lon, lat), (lon + size, lat), (lon + size, lat + size), (lon, lat + size), (lon, lat)]
    if z is None:
        return 'POLYGON((' + ','.join(f'{x} {y}' for x, y in corners) + '))'
    return 'POLYGON Z((' + ','.join(f'{x} {y} {z}' for x, y in corners) + '))'


def written(path):
    return [json.loads(line) for line in open(path, encoding='utf-8')]


def test_meadows_are_written_flat_inside_the_bounds_once(tmp_path):
    shp = tmp_path / 'meadows.shp'
    write_shapefile(
        shp,
        [
            (square(23.0, 37.0, z=0), 'GR005001', 'MB252'),
            (square(23.0, 37.0, z=0), 'EU001', 'Posidonia oceanica meadows'),  # the same meadow from another map
            (square(23.995, 37.0), 'GB100350', None),  # crosses the bounds' east edge
            (square(25.0, 37.0), 'GR005001', 'MB252'),  # outside
        ],
    )
    target = tmp_path / 'seagrass.geojsonseq'
    assert seagrass.write(str(shp), str(target), (22.5, 36.5, 24.0, 37.5)) == 2
    features = written(target)
    assert all(f['geometry']['type'] == 'MultiPolygon' and f['properties'] == {} for f in features)
    assert all(len(xy) == 2 for f in features for ring in f['geometry']['coordinates'][0] for xy in ring)
    assert max(xy[0] for f in features for xy in f['geometry']['coordinates'][0][0]) == pytest.approx(24.0)


@pytest.mark.parametrize(
    'map_id, origin',
    [
        ('WC000001', 'Seagrass'),  # UNEP-WCMC's polygons are CC BY-NC
        ('FR004035', 'Association de la matte morte de Posidonia oceanica'),
        ('FR004035', 'III.5.1.b. - Association de la matte morte de Posidonia oceanica'),
        ('IT003000', 'Posidonia degradata-matte morta'),
        ('IT003004', 'Biocenosi a Corallo Bianco'),
    ],
)
def test_non_commercial_maps_and_classes_without_living_seagrass_are_left_out(tmp_path, map_id, origin):
    shp = tmp_path / 'meadows.shp'
    write_shapefile(shp, [(square(23.0, 37.0), map_id, origin)])
    assert seagrass.write(str(shp), str(tmp_path / 'seagrass.geojsonseq'), (22.5, 36.5, 24.0, 37.5)) == 0


@pytest.mark.parametrize(
    'origin',
    [
        'Prateria di Posidonia oceanica a fasci isolati su matte morta',
        'Mosaico di praterie a Posidonia oceanica vive e morte',
        "Biocenose de l'herbier a Posidonia oceanica",
        'A5.5331',
    ],
)
def test_meadows_on_dead_matte_are_kept(tmp_path, origin):
    shp = tmp_path / 'meadows.shp'
    write_shapefile(shp, [(square(23.0, 37.0), 'IT003000', origin)])
    assert seagrass.write(str(shp), str(tmp_path / 'seagrass.geojsonseq'), (22.5, 36.5, 24.0, 37.5)) == 1


def test_specks_of_a_pixel_map_are_left_out(tmp_path):
    shp = tmp_path / 'meadows.shp'
    # About 7 m² off the Scillies, and about 1,200 m².
    write_shapefile(
        shp,
        [(square(-6.3, 49.95, 0.00003), 'GB100234', 'A5.5331'), (square(-6.31, 49.95, 0.0004), 'GB100234', 'A5.5331')],
    )
    target = tmp_path / 'seagrass.geojsonseq'
    assert seagrass.write(str(shp), str(target), (-6.4, 49.9, -6.2, 50.0)) == 1


def test_a_meadow_is_judged_whole_not_by_the_strip_inside_the_bounds(tmp_path):
    shp = tmp_path / 'meadows.shp'
    write_shapefile(shp, [(square(23.0, 37.0), 'GR005001', 'MB252')])
    # The bounds keep about 20 m² of the meadow's 1 km².
    target = tmp_path / 'seagrass.geojsonseq'
    assert seagrass.write(str(shp), str(target), (22.5, 36.5, 23.0000002, 37.5)) == 1


def test_a_ring_crossing_itself_is_written_as_valid_polygons(tmp_path):
    shp = tmp_path / 'meadows.shp'
    write_shapefile(shp, [('POLYGON((23 37,23.01 37.01,23.01 37,23 37.01,23 37))', 'GR005001', 'MB252')])
    target = tmp_path / 'seagrass.geojsonseq'
    assert seagrass.write(str(shp), str(target), (22.5, 36.5, 24.0, 37.5)) == 1
    geom = ogr.CreateGeometryFromJson(json.dumps(written(target)[0]['geometry']))
    assert geom.IsValid() and geom.GetGeometryCount() == 2


def test_regions_without_the_source_drop_an_old_file(tmp_path):
    (tmp_path / 'seagrass.geojsonseq').write_text('{}\n')
    sources.fetch_seagrass({'sources': ['osm']}, str(tmp_path))
    assert not (tmp_path / 'seagrass.geojsonseq').exists()


def write_meadows(tmp_path, wkts):
    path = tmp_path / 'seagrass.geojsonseq'
    with open(path, 'w', encoding='utf-8') as fh:
        for wkt in wkts:
            geometry = json.loads(ogr.CreateGeometryFromWkt(wkt).ExportToJson())
            fh.write(json.dumps({'type': 'Feature', 'properties': {}, 'geometry': geometry}) + '\n')
    return str(path)


def test_sea_grass_areas_merge_overlapping_maps_and_leave_out_the_land(tmp_path):
    bbox = (23.0, 37.0, 23.1, 37.1)
    path = write_meadows(
        tmp_path,
        [
            square(23.01, 37.01, 0.02),
            square(23.02, 37.01, 0.02),  # another map's outline of the same meadow, half over it
            square(23.5, 37.5),  # beyond the box
        ],
    )
    land = ogr.CreateGeometryFromWkt(square(23.0, 37.0, 0.02))  # covers the first outline's south-west quarter
    items = seagrass_areas(path, bbox, tiled_parts(land, bbox))
    assert len(items) == 1
    geom, attrs, ident = items[0]
    assert geom.GetArea() == pytest.approx(0.03 * 0.02 - 0.01 * 0.01)
    assert not geom.Intersects(land.Buffer(-1e-9))
    assert bbox_polygon(*bbox).Contains(geom)
    assert ident is None
    assert attrs == {'CATWED': '3', 'INFORM': seagrass.SOURCE}


def test_a_box_without_meadows_has_no_sea_grass(tmp_path):
    path = write_meadows(tmp_path, [square(23.5, 37.5)])
    assert seagrass_areas(path, (23.0, 37.0, 23.1, 37.1), []) == []
