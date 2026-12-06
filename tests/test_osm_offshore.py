import http.client
import shutil
import subprocess

import pytest

from odc import osm_offshore


def test_squares_lie_on_whole_multiples_and_cover_the_box():
    found = list(osm_offshore.squares([-4.0, 51.0, 1.0, 54.3]))
    assert found[0] == (-4.0, 51.0, -2.0, 52.0)
    assert found[-1] == (0.0, 54.0, 1.0, 54.3)
    assert len(found) == 3 * 3
    assert sum((e - w) * (n - s) for w, s, e, n in found) == pytest.approx(5.0 * 3.3)


def test_the_query_asks_for_every_selector_with_what_it_is_made_of():
    query = osm_offshore.query((2.0, 54.0, 4.0, 56.0))
    assert '[bbox:54.0,2.0,56.0,4.0]' in query
    assert all(f'{selector};' in query for selector in osm_offshore.SELECTORS)
    assert query.endswith('(._;>;);out meta;')


def test_an_answer_that_ran_out_of_time_is_not_complete(tmp_path):
    whole = tmp_path / 'whole.osm'
    whole.write_text('<?xml version="1.0"?><osm version="0.6"><node id="1" lat="0" lon="0"/></osm>\n')
    cut = tmp_path / 'cut.osm'
    cut.write_text('<?xml version="1.0"?><osm version="0.6"><remark> runtime error: Query timed out </remark></osm>')
    truncated = tmp_path / 'truncated.osm'
    truncated.write_text('<?xml version="1.0"?><osm version="0.6"><node id="1"')
    assert osm_offshore.complete(str(whole))
    assert not osm_offshore.complete(str(cut))
    assert not osm_offshore.complete(str(truncated))


def test_an_incomplete_answer_says_what_went_wrong(tmp_path):
    cut = tmp_path / 'cut.osm'
    cut.write_text('<osm version="0.6"><remark> runtime error: Query timed out </remark></osm>')
    down = tmp_path / 'down.osm'
    down.write_text(
        '<html><body><p><strong style="color:#FF0000">Error</strong>: runtime error: open64: 2 No such file'
        ' or directory /opt/osm/db//osm3s_osm_base Unix_Socket::7 </p></body></html>'
    )
    truncated = tmp_path / 'truncated.osm'
    truncated.write_text('<osm version="0.6"><node id="1"')
    assert osm_offshore.problem(str(cut)) == 'runtime error: Query timed out'
    assert osm_offshore.problem(str(down)).startswith('runtime error: open64: 2 No such file')
    assert osm_offshore.problem(str(truncated)) == 'cut off'
    empty = tmp_path / 'empty.osm'
    empty.write_text('<osm version="0.6"><remark></remark></osm>')
    assert osm_offshore.problem(str(empty)) == 'cut off'


def test_past_the_deadline_no_instance_is_asked(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(osm_offshore.shom, 'get', lambda url, **_: asked.append(url))
    with pytest.raises(RuntimeError):
        osm_offshore.fetch_square((0, 0, 1, 1), str(tmp_path / 'square.osm'), wait=0, deadline=0)
    assert asked == []


def test_a_failing_instance_is_followed_by_the_next(tmp_path, monkeypatch):
    asked = []

    class Answer:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return self.body

    def get(url, timeout, tries):
        asked.append(url.split('?')[0])
        if url.startswith('https://a'):
            raise OSError('reset')
        return Answer(b'<osm version="0.6"></osm>')

    monkeypatch.setattr(osm_offshore.shom, 'get', get)
    path = tmp_path / 'square.osm'
    osm_offshore.fetch_square((0, 0, 1, 1), str(path), endpoints=('https://a', 'https://b'), wait=0)
    assert asked == ['https://a', 'https://b']
    assert path.read_bytes().endswith(b'</osm>')


def test_an_answer_cut_off_mid_read_tries_the_next_instance(tmp_path, monkeypatch):
    class Cut:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            raise http.client.IncompleteRead(b'<osm')

    class Whole(Cut):
        def read(self):
            return b'<osm version="0.6"></osm>'

    monkeypatch.setattr(osm_offshore.shom, 'get', lambda url, **_: Cut() if url.startswith('https://a') else Whole())
    path = tmp_path / 'square.osm'
    osm_offshore.fetch_square((0, 0, 1, 1), str(path), endpoints=('https://a', 'https://b'), wait=0)
    assert path.read_bytes().endswith(b'</osm>')


OSM_NODE = (
    '<node id="{id}" version="1" timestamp="2026-01-01T00:00:00Z" lat="{lat}" lon="{lon}">'
    '<tag k="seamark:type" v="buoy_lateral"/></node>'
)


def osm(*nodes):
    body = ''.join(OSM_NODE.format(id=i, lat=lat, lon=lon) for i, lat, lon in nodes)
    return f'<?xml version="1.0"?><osm version="0.6">{body}</osm>\n'


def node_ids(path):
    found = subprocess.run(['osmium', 'cat', '-f', 'opl', path], check=True, capture_output=True, text=True).stdout
    return sorted(int(line.split()[0][1:]) for line in found.splitlines() if line.startswith('n'))


@pytest.mark.skipif(not shutil.which('osmium'), reason='needs osmium')
def test_a_square_no_instance_answers_is_kept_from_the_published_extract(tmp_path, monkeypatch):
    published = tmp_path / 'published.osm'
    published.write_text(osm((1, 0.5, 0.5), (2, 0.5, 2.5), (3, 0.5, 4.5)))

    def fetch_square(square, path, deadline):
        if square[0] == 2.0:
            raise RuntimeError('no Overpass instance answered')
        with open(path, 'w') as fh:
            fh.write(osm((10 + int(square[0]), 0.5, square[0] + 0.5)))

    monkeypatch.setattr(osm_offshore, 'fetch_square', fetch_square)
    out = tmp_path / 'out.osm.pbf'
    osm_offshore.build({'bbox': [0.0, 0.0, 6.0, 1.0]}, str(out), str(published))
    assert node_ids(str(out)) == [2, 10, 14]


def test_without_a_published_extract_a_square_no_instance_answers_fails(tmp_path, monkeypatch):
    def fetch_square(square, path, deadline):
        raise RuntimeError('no Overpass instance answered')

    monkeypatch.setattr(osm_offshore, 'fetch_square', fetch_square)
    with pytest.raises(RuntimeError):
        osm_offshore.build({'bbox': [0.0, 0.0, 2.0, 1.0]}, str(tmp_path / 'out.osm.pbf'))


@pytest.mark.skipif(not shutil.which('osmium'), reason='needs osmium')
def test_a_relation_crossing_the_kept_square_keeps_all_its_members(tmp_path):
    published = tmp_path / 'published.osm'
    published.write_text(
        '<?xml version="1.0"?><osm version="0.6">'
        '<node id="1" version="1" timestamp="2026-01-01T00:00:00Z" lat="0.5" lon="2.5"/>'
        '<node id="2" version="1" timestamp="2026-01-01T00:00:00Z" lat="0.5" lon="4.5"/>'
        '<relation id="7" version="1" timestamp="2026-01-01T00:00:00Z">'
        '<member type="node" ref="1" role=""/><member type="node" ref="2" role=""/>'
        '<tag k="type" v="seamark"/><tag k="seamark:type" v="light_minor"/></relation>'
        '</osm>\n'
    )
    path = tmp_path / 'square.osm.pbf'
    osm_offshore.published_square((2.0, 0.0, 4.0, 1.0), str(published), str(path))
    assert node_ids(str(path)) == [1, 2]
