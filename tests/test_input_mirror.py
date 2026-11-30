import json
import os
import shutil

import pytest

from odc import input_mirror, sources


class FakeStore:
    def __init__(self, directory):
        self.directory = directory
        self.files = {}
        self.uploads = []
        self.failing = set()

    def manifest(self, fetcher, region):
        path = self.files.get((fetcher, f'{region}.json')) or self.files.get((fetcher, f'{region}.json.new'))
        if path is None:
            return None
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)

    def fetch_part(self, fetcher, name, directory):
        path = os.path.join(directory, name)
        shutil.copy(self.files[(fetcher, name)], path)
        return path

    def upload(self, fetcher, path, name=None):
        name = name or os.path.basename(path)
        if name in self.failing:
            raise OSError(f'upload of {name} failed')
        kept = os.path.join(self.directory, f'{fetcher}--{name}')
        shutil.copy(path, kept)
        self.files[(fetcher, name)] = kept
        self.uploads.append(name)

    def replace(self, fetcher, region, manifest_path, parts):
        self.upload(fetcher, manifest_path, f'{region}.json.new')
        self.files[(fetcher, f'{region}.json')] = self.files.pop((fetcher, f'{region}.json.new'))
        keep = set(parts) | {f'{region}.json'}
        for key in [k for k in self.files if k[0] == fetcher and input_mirror.owned(region, k[1]) and k[1] not in keep]:
            del self.files[key]


def write(out, path, text):
    os.makedirs(os.path.dirname(os.path.join(out, path)) or out, exist_ok=True)
    with open(os.path.join(out, path), 'w', encoding='utf-8') as fh:
        fh.write(text)


def test_the_same_files_pack_to_the_same_parts_and_unpack_whole(tmp_path):
    out = tmp_path / 'out'
    write(out, 'dem/a.tif', 'a' * 5000)
    write(out, 'dem/b.tif', os.urandom(3000).hex())
    packed = []
    for run in ('one', 'two'):
        directory = tmp_path / run
        directory.mkdir()
        parts = []
        input_mirror.pack(str(out), ['dem/a.tif', 'dem/b.tif'], str(directory), 'r', parts.append, part_bytes=1000)
        packed.append([open(p, 'rb').read() for p in parts])
    assert len(packed[0]) > 1
    assert packed[0] == packed[1]

    restored = tmp_path / 'restored'
    directory = tmp_path / 'one'
    names = sorted(os.listdir(directory))

    def fetch(name):
        copy = tmp_path / f'copy-{name}'
        shutil.copy(directory / name, copy)
        return str(copy)

    input_mirror.unpack(names, fetch, str(restored))
    assert (restored / 'dem/a.tif').read_text() == (out / 'dem/a.tif').read_text()
    assert (restored / 'dem/b.tif').read_text() == (out / 'dem/b.tif').read_text()


def test_a_fetch_is_mirrored_once_and_again_only_when_it_changes(tmp_path):
    out = str(tmp_path / 'out')
    os.makedirs(out)
    write(out, 'land.gpkg', 'land')
    store = FakeStore(str(tmp_path / 'store'))
    os.makedirs(store.directory)
    mirror = input_mirror.Mirror(store, 'denmark', out)

    mirror.run('dem', lambda: write(out, 'dem/bsh.tif', 'one'))
    assert store.manifest('dem', 'denmark')['paths'] == ['dem/bsh.tif']
    assert len(store.uploads) == 2

    mirror.run('dem', lambda: write(out, 'dem/bsh.tif', 'one'))
    assert len(store.uploads) == 2

    mirror.run('dem', lambda: write(out, 'dem/bsh.tif', 'two'))
    assert len(store.uploads) == 4
    assert [k for k in store.files if k[0] == 'dem' and k[1].endswith('.000')] == [
        ('dem', f'denmark.{store.manifest("dem", "denmark")["content"][:12]}.tgz.000')
    ]


def test_a_failed_fetch_is_built_from_the_mirrored_copy(tmp_path, capsys):
    out = str(tmp_path / 'out')
    os.makedirs(out)
    store = FakeStore(str(tmp_path / 'store'))
    os.makedirs(store.directory)
    mirror = input_mirror.Mirror(store, 'denmark', out)
    mirror.run('dem', lambda: write(out, 'dem/bsh.tif', 'last good'))
    os.remove(os.path.join(out, 'dem/bsh.tif'))

    def down():
        write(out, 'dem/half.tif', 'half')
        raise RuntimeError('Service Raster is disabled')

    mirror.run('dem', down)
    assert sorted(os.listdir(os.path.join(out, 'dem'))) == ['bsh.tif']
    assert open(os.path.join(out, 'dem/bsh.tif')).read() == 'last good'
    warning = capsys.readouterr().out
    assert '::warning::denmark: dem failed (Service Raster is disabled)' in warning
    assert '0 days old' in warning


def test_a_failed_fetch_without_a_mirrored_copy_still_fails(tmp_path):
    store = FakeStore(str(tmp_path))

    def down():
        raise RuntimeError('down')

    with pytest.raises(RuntimeError, match='down'):
        input_mirror.Mirror(store, 'denmark', str(tmp_path)).run('dem', down)
    with pytest.raises(RuntimeError, match='down'):
        input_mirror.Mirror(None, 'denmark', str(tmp_path)).run('dem', down)


def test_the_fetch_runs_without_a_mirror_where_no_token_is_given(monkeypatch, tmp_path):
    monkeypatch.delenv('GITHUB_TOKEN', raising=False)
    assert input_mirror.Mirror.from_env('denmark', str(tmp_path)).store is None


def test_the_sources_name_the_region_by_its_file(monkeypatch, tmp_path):
    region = tmp_path / 'denmark.json'
    region.write_text('{}')
    seen = []

    class Recording(input_mirror.Mirror):
        def run(self, fetcher, fetch):
            seen.append((self.region, fetcher))
            fetch()

    monkeypatch.setattr(input_mirror, 'Mirror', Recording)
    monkeypatch.setattr(sources, 'FETCHERS', {'dem': lambda region, out: None})
    monkeypatch.setattr(sources.sys, 'argv', ['sources', str(region), str(tmp_path / 'inputs'), 'dem'])
    sources.main()
    assert seen == [('denmark', 'dem')]


def make_store(tmp_path):
    store = FakeStore(str(tmp_path / 'store'))
    os.makedirs(store.directory)
    out = str(tmp_path / 'out')
    os.makedirs(out)
    return store, out


def test_a_file_the_fetcher_left_untouched_stays_in_its_copy(tmp_path):
    store, out = make_store(tmp_path)
    mirror = input_mirror.Mirror(store, 'tuamotu', out)

    def both():
        write(out, 'aca-depth/a.tif', 'a')
        write(out, 'aca-depth/b.tif', 'b')

    mirror.run('aca-depth', both)
    mirror.run('aca-depth', lambda: write(out, 'aca-depth/b.tif', 'b2'))
    assert store.manifest('aca-depth', 'tuamotu')['paths'] == ['aca-depth/a.tif', 'aca-depth/b.tif']


def test_a_fetch_that_now_writes_nothing_empties_its_copy(tmp_path, capsys):
    store, out = make_store(tmp_path)
    mirror = input_mirror.Mirror(store, 'denmark', out)
    mirror.run('dem', lambda: write(out, 'dem/old.tif', 'old'))
    os.remove(os.path.join(out, 'dem/old.tif'))
    mirror.run('dem', lambda: None)
    assert store.manifest('dem', 'denmark')['parts'] == []

    def down():
        raise RuntimeError('down')

    mirror.run('dem', down)
    assert os.listdir(os.path.join(out, 'dem')) == []
    assert '::warning::denmark: dem failed (down)' in capsys.readouterr().out


def test_a_copy_that_fails_to_upload_leaves_the_last_one_restorable(tmp_path, capsys):
    store, out = make_store(tmp_path)
    mirror = input_mirror.Mirror(store, 'denmark', out)
    mirror.run('dem', lambda: write(out, 'dem/bsh.tif', 'last good'))
    os.remove(os.path.join(out, 'dem/bsh.tif'))
    store.failing.add('denmark.json.new')
    mirror.run('dem', lambda: write(out, 'dem/bsh.tif', 'newer'))
    assert 'could not be mirrored' in capsys.readouterr().out
    os.remove(os.path.join(out, 'dem/bsh.tif'))

    def down():
        raise RuntimeError('down')

    mirror.run('dem', down)
    assert open(os.path.join(out, 'dem/bsh.tif')).read() == 'last good'


def test_the_content_hash_tells_files_apart_from_their_bytes(tmp_path):
    two, one = tmp_path / 'two', tmp_path / 'one'
    write(str(two), 'dem/a.tif', 'x')
    write(str(two), 'dem/b.tif', 'y')
    write(str(one), 'dem/a.tif', 'x\0dem/b.tif\0y')
    assert input_mirror.content_hash(str(two), ['dem/a.tif', 'dem/b.tif']) != input_mirror.content_hash(
        str(one), ['dem/a.tif']
    )


def test_a_restore_drops_what_the_failed_fetch_wrote_beyond_the_copy(tmp_path):
    store, out = make_store(tmp_path)
    mirror = input_mirror.Mirror(store, 'denmark', out)
    mirror.run('dem', lambda: write(out, 'dem/bsh.tif', 'last good'))
    write(out, 'dem/half.tif', 'from an earlier run')

    def down():
        write(out, 'dem/half.tif', 'half')
        write(out, 'dem/bsh.tif', 'half')
        raise RuntimeError('down')

    mirror.run('dem', down)
    assert os.listdir(os.path.join(out, 'dem')) == ['bsh.tif']
    assert open(os.path.join(out, 'dem/bsh.tif')).read() == 'last good'


class MemoryReleaseStore(input_mirror.ReleaseStore):
    def __init__(self, names):
        super().__init__('owner/repo', 'token')
        self.listed = {name: {'id': name, 'name': name} for name in names}
        self.failing = set()

    def assets(self, fetcher):
        return dict(self.listed)

    def delete(self, asset):
        del self.listed[asset['name']]

    def upload(self, fetcher, path, name=None):
        if name in self.listed:
            self.delete(self.listed[name])
        if name in self.failing:
            raise OSError(f'upload of {name} failed')
        self.listed[name] = {'id': name, 'name': name}
        return self.listed[name]

    def _rename(self, asset, name):
        del self.listed[asset['name']]
        self.listed[name] = {'id': name, 'name': name}


def test_a_manifest_left_staged_stays_listed_through_a_failed_save(tmp_path):
    store = MemoryReleaseStore(['denmark.json.new', 'denmark.0123456789ab.tgz.000'])
    store.failing.add('denmark.json.new')
    with pytest.raises(OSError):
        store.replace('dem', 'denmark', str(tmp_path / 'manifest.json'), ['denmark.fedcba987654.tgz.000'])
    assert 'denmark.json' in store.listed


def test_a_region_prunes_only_its_own_assets(tmp_path):
    names = ['north.json', 'north.0123456789ab.tgz.000', 'north.east.json', 'north.east.0123456789ab.tgz.000']
    store = MemoryReleaseStore(names)
    store.replace('dem', 'north', str(tmp_path / 'manifest.json'), ['north.fedcba987654.tgz.000'])
    assert sorted(store.listed) == ['north.east.0123456789ab.tgz.000', 'north.east.json', 'north.json']
