import hashlib

import pytest

from odc import s101_catalogue

PINNED = b'<catalogue/>'


class Response:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


class Store:
    def __init__(self, assets=None):
        self.files = dict(assets or {})
        self.uploads = []

    def assets(self, fetcher):
        assert fetcher == s101_catalogue.FC_FETCHER
        return {name: {'name': name} for name in self.files}

    def download(self, asset, path):
        with open(path, 'wb') as fh:
            fh.write(self.files[asset['name']])

    def add(self, fetcher, path):
        name = path.rsplit('/', 1)[-1]
        if name in self.files:
            raise s101_catalogue.urllib.error.HTTPError('url', 422, 'already_exists', {}, None)
        with open(path, 'rb') as fh:
            self.files[name] = fh.read()
        self.uploads.append(fetcher)


@pytest.fixture(autouse=True)
def pinned(monkeypatch):
    monkeypatch.setattr(s101_catalogue, 'FC_SHA256', hashlib.sha256(PINNED).hexdigest())


def serve(monkeypatch, *answers):
    answers = list(answers)
    asked = []

    def urlopen(request, timeout):
        asked.append(request)
        answer = answers.pop(0)
        if isinstance(answer, OSError) and not isinstance(answer, ConnectionResetError):
            raise answer
        return Response(answer)

    monkeypatch.setattr(s101_catalogue.urllib.request, 'urlopen', urlopen)
    return asked


def test_a_connection_dropped_mid_body_is_asked_again(monkeypatch):
    asked = serve(monkeypatch, ConnectionResetError(104, 'reset'), PINNED)
    assert s101_catalogue.fetch_catalogue(None, wait=0) == PINNED
    assert len(asked) == 2


def test_the_catalogue_is_mirrored_once(monkeypatch):
    serve(monkeypatch, PINNED, PINNED)
    store = Store()
    s101_catalogue.fetch_catalogue(store, wait=0)
    s101_catalogue.fetch_catalogue(store, wait=0)
    assert store.uploads == [s101_catalogue.FC_FETCHER]
    assert store.files[s101_catalogue.FC_ASSET] == PINNED


def test_the_mirrored_copy_stands_in_when_opens100_is_unreachable(monkeypatch):
    asked = serve(monkeypatch, *[OSError('unreachable')] * s101_catalogue.FC_ATTEMPTS)
    store = Store({s101_catalogue.FC_ASSET: PINNED})
    assert s101_catalogue.fetch_catalogue(store, wait=0) == PINNED
    assert len(asked) == s101_catalogue.FC_ATTEMPTS


def test_a_mirrored_copy_that_differs_is_not_used(monkeypatch):
    serve(monkeypatch, *[OSError('unreachable')] * s101_catalogue.FC_ATTEMPTS)
    store = Store({s101_catalogue.FC_ASSET: b'other'})
    with pytest.raises(RuntimeError, match='unreachable'):
        s101_catalogue.fetch_catalogue(store, wait=0)


def test_changed_upstream_content_fails(monkeypatch):
    serve(monkeypatch, b'changed')
    with pytest.raises(RuntimeError, match='pinned content'):
        s101_catalogue.fetch_catalogue(None, wait=0)


def test_a_copy_another_job_mirrored_meanwhile_is_kept(monkeypatch):
    serve(monkeypatch, PINNED)
    store = Store()
    listed = store.assets
    store.assets = lambda fetcher: {}
    store.files[s101_catalogue.FC_ASSET] = b'theirs'
    assert s101_catalogue.fetch_catalogue(store, wait=0) == PINNED
    store.assets = listed
    assert store.files[s101_catalogue.FC_ASSET] == b'theirs'
    assert store.uploads == []
