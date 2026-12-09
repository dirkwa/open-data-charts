"""The last good copy of each region's inputs, by fetcher (odc.sources).

A fetch that succeeds packs the files it wrote and, when they differ from the
mirrored copy, replaces that copy in the draft release `inputs-<fetcher>`:

  <region>.json                   the manifest: content hash, parts, date
  <region>.<hash-12>.tgz.NNN      the packed files, in parts GitHub accepts

A fetch that fails, a source that is down or gone for good, restores the
mirrored copy instead, with a warning naming its date, so the region is
still built and published from the last inputs its sources gave. The unit
versions hash the inputs, so units built from the same copy are not built
again, and they are once the source answers with something new.
"""

import datetime
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from odc import shom

RELEASE_PREFIX = 'inputs-'
API = 'https://api.github.com'
# GitHub takes release assets under 2 GiB.
PART_BYTES = 1536 << 20
CHUNK = 8 << 20


def tree(out):
    """Every file under out: relative path -> (size, mtime)."""
    files = {}
    for root, _, names in os.walk(out):
        for name in names:
            path = os.path.join(root, name)
            stat = os.stat(path)
            files[os.path.relpath(path, out)] = (stat.st_size, stat.st_mtime_ns)
    return files


def written(before, after):
    return sorted(path for path, stat in after.items() if before.get(path) != stat and not path.endswith('.part'))


def file_hash(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def content_hash(out, paths):
    records = sorted([path, file_hash(os.path.join(out, path))] for path in paths)
    return hashlib.sha256(json.dumps(records).encode('utf-8')).hexdigest()


class PartWriter(io.RawIOBase):
    """Bytes written cut into files of at most part_bytes; on_part(path) gets
    each one once it is whole."""

    def __init__(self, directory, stem, part_bytes, on_part):
        self.directory, self.stem, self.part_bytes, self.on_part = directory, stem, part_bytes, on_part
        self.count, self.fh, self.left = 0, None, 0

    def writable(self):
        return True

    def _finish(self):
        if self.fh is not None:
            self.fh.close()
            self.on_part(self.fh.name)
            self.fh = None

    def write(self, data):
        view = memoryview(data)
        while view:
            if self.fh is None:
                self.fh = open(os.path.join(self.directory, f'{self.stem}.tgz.{self.count:03d}'), 'wb')
                self.count += 1
                self.left = self.part_bytes
            n = min(self.left, len(view))
            self.fh.write(view[:n])
            view, self.left = view[n:], self.left - n
            if not self.left:
                self._finish()
        return len(data)

    def close(self):
        self._finish()
        super().close()


def pack(out, paths, directory, stem, on_part, part_bytes=PART_BYTES):
    """The same files always pack to the same bytes."""
    with PartWriter(directory, stem, part_bytes, on_part) as parts:
        with gzip.GzipFile(fileobj=parts, mode='wb', compresslevel=1, mtime=0) as zipped:
            with tarfile.open(fileobj=zipped, mode='w|', format=tarfile.PAX_FORMAT) as tar:
                for path in paths:
                    info = tarfile.TarInfo(path)
                    info.size = os.path.getsize(os.path.join(out, path))
                    info.mode = 0o644
                    with open(os.path.join(out, path), 'rb') as fh:
                        tar.addfile(info, fh)


class PartReader(io.RawIOBase):
    """The parts read back to back, each one fetched as it is reached and
    deleted once read, so a restore needs room for one part at a time."""

    def __init__(self, names, fetch):
        self.names, self.fetch = list(names), fetch
        self.fh = None

    def readable(self):
        return True

    def readinto(self, buffer):
        while True:
            if self.fh is None:
                if not self.names:
                    return 0
                path = self.fetch(self.names.pop(0))
                self.fh = open(path, 'rb')
                os.remove(path)
            n = self.fh.readinto(buffer)
            if n:
                return n
            self.fh.close()
            self.fh = None


def unpack(names, fetch, out):
    with PartReader(names, fetch) as parts, tarfile.open(fileobj=io.BufferedReader(parts, CHUNK), mode='r|gz') as tar:
        tar.extractall(out, filter='data')


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class ReleaseStore:
    """The mirror in draft releases, through the REST API: a draft cannot be
    looked up by its tag, and an asset of one downloads only with the token,
    from a redirect that must not carry it."""

    def __init__(self, repo, token):
        self.repo, self.token = repo, token
        self.releases = {}

    def _request(self, url, method=None, data=None, headers=None):
        headers = {
            'Accept': 'application/vnd.github+json',
            'Authorization': f'Bearer {self.token}',
            'User-Agent': shom.USER_AGENT,
            **(headers or {}),
        }
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        return urllib.request.urlopen(request, timeout=1800)

    def _json(self, url, method=None, body=None):
        data = None if body is None else json.dumps(body).encode('utf-8')
        headers = {} if body is None else {'Content-Type': 'application/json'}
        with self._request(url, method, data, headers) as response:
            text = response.read()
        return json.loads(text) if text else None

    def release(self, fetcher, create=False):
        tag = RELEASE_PREFIX + fetcher
        if tag not in self.releases:
            page = 1
            while tag not in self.releases:
                listed = self._json(f'{API}/repos/{self.repo}/releases?per_page=100&page={page}')
                self.releases.update({r['tag_name']: r for r in listed if r['tag_name'] == tag})
                if len(listed) < 100:
                    break
                page += 1
        if tag not in self.releases and create:
            self.releases[tag] = self._json(
                f'{API}/repos/{self.repo}/releases',
                'POST',
                {
                    'tag_name': tag,
                    'name': f'Input mirror (internal, {tag})',
                    'body': f'The last good {fetcher} inputs of each region, for a failed fetch (odc.input_mirror).',
                    'draft': True,
                },
            )
        return self.releases.get(tag)

    def assets(self, fetcher):
        release = self.release(fetcher)
        if release is None:
            return {}
        assets, page = {}, 1
        while True:
            listed = self._json(f'{release["assets_url"]}?per_page=100&page={page}')
            assets.update({a['name']: a for a in listed if a.get('state', 'uploaded') == 'uploaded'})
            if len(listed) < 100:
                return assets
            page += 1

    def download(self, asset, path):
        url = f'{API}/repos/{self.repo}/releases/assets/{asset["id"]}'
        opener = urllib.request.build_opener(_NoRedirect)
        headers = {
            'Accept': 'application/octet-stream',
            'Authorization': f'Bearer {self.token}',
            'User-Agent': shom.USER_AGENT,
        }
        try:
            response = opener.open(urllib.request.Request(url, headers=headers), timeout=1800)
        except urllib.error.HTTPError as redirect:
            if redirect.code not in (301, 302, 303, 307, 308):
                raise
            response = shom.get(redirect.headers['Location'], timeout=1800)
        with response, open(path, 'wb') as fh:
            shutil.copyfileobj(response, fh, CHUNK)

    def manifest(self, fetcher, region):
        assets = self.assets(fetcher)
        # A manifest staged by a run that stopped before renaming it is the newer copy.
        asset = assets.get(f'{region}.json') or assets.get(f'{region}.json.new')
        if asset is None:
            return None
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'manifest.json')
            self.download(asset, path)
            with open(path, encoding='utf-8') as fh:
                return json.load(fh)

    def fetch_part(self, fetcher, name, directory):
        path = os.path.join(directory, name)
        self.download(self.assets(fetcher)[name], path)
        return path

    def delete(self, asset):
        self._json(f'{API}/repos/{self.repo}/releases/assets/{asset["id"]}', 'DELETE')

    def upload(self, fetcher, path, name=None):
        name = name or os.path.basename(path)
        existing = self.assets(fetcher).get(name)
        if existing is not None:
            self.delete(existing)
        return self.add(fetcher, path, name)

    def add(self, fetcher, path, name=None):
        """Uploads without replacing: an asset of that name already there
        answers 422."""
        name = name or os.path.basename(path)
        release = self.release(fetcher, create=True)
        url = release['upload_url'].split('{', 1)[0] + '?' + urllib.parse.urlencode({'name': name})
        with open(path, 'rb') as fh:
            headers = {'Content-Type': 'application/octet-stream', 'Content-Length': str(os.path.getsize(path))}
            with self._request(url, 'POST', fh, headers) as response:
                return json.load(response)

    def replace(self, fetcher, region, manifest_path, parts):
        """The manifest goes up after its parts, beside the one it replaces
        until it takes that one's name, and the parts it replaces go last:
        whichever step fails, a whole copy stays listed."""
        assets = self.assets(fetcher)
        if f'{region}.json' not in assets and f'{region}.json.new' in assets:
            # A rename that failed last time leaves the copy only under the
            # staged name, which the upload below would replace first.
            self._rename(assets[f'{region}.json.new'], f'{region}.json')
        staged = self.upload(fetcher, manifest_path, f'{region}.json.new')
        old = self.assets(fetcher).get(f'{region}.json')
        if old is not None:
            self.delete(old)
        self._rename(staged, f'{region}.json')
        keep = set(parts) | {f'{region}.json'}
        for name, asset in self.assets(fetcher).items():
            if owned(region, name) and name not in keep:
                self.delete(asset)

    def _rename(self, asset, name):
        self._json(f'{API}/repos/{self.repo}/releases/assets/{asset["id"]}', 'PATCH', {'name': name})


def owned(region, name):
    # By the names it writes, so that a region `north` keeps off `north.east`'s.
    return re.fullmatch(rf'{re.escape(region)}\.(json(\.new)?|[0-9a-f]{{12}}\.tgz\.\d{{3}})', name) is not None


def warn(message):
    print(f'::warning::{message}', flush=True)


def age_days(manifest, now=None):
    packed = datetime.datetime.fromisoformat(manifest['packed'])
    return ((now or datetime.datetime.now(datetime.UTC)) - packed).days


class Mirror:
    def __init__(self, store, region, out):
        self.store, self.region, self.out = store, region, out

    @classmethod
    def from_env(cls, region, out):
        token, repo = os.environ.get('GITHUB_TOKEN'), os.environ.get('GITHUB_REPOSITORY')
        return cls(ReleaseStore(repo, token) if token and repo else None, region, out)

    def run(self, fetcher, fetch):
        before = tree(self.out)
        try:
            fetch()
        except Exception as error:
            if not self._restore(fetcher, before, error):
                raise
            return
        if self.store is not None:
            try:
                self._keep(fetcher, written(before, tree(self.out)))
            except Exception as error:
                # A copy that could not be kept costs only the next fallback.
                warn(f'{self.region}: the {fetcher} inputs could not be mirrored ({error})')

    def _restore(self, fetcher, before, error):
        if self.store is None:
            return False
        try:
            manifest = self.store.manifest(fetcher, self.region)
        except Exception as lookup:
            warn(f'{self.region}: no mirrored {fetcher} inputs could be looked up ({lookup})')
            return False
        if manifest is None:
            return False
        saved = set(manifest['paths'])
        for path in written(before, tree(self.out)):
            if path not in saved:
                os.remove(os.path.join(self.out, path))
        if manifest['parts']:
            with tempfile.TemporaryDirectory() as tmp:
                unpack(manifest['parts'], lambda name: self.store.fetch_part(fetcher, name, tmp), self.out)
        warn(
            f'{self.region}: {fetcher} failed ({error}); built from its mirrored inputs of '
            f'{manifest["packed"][:10]}, {age_days(manifest)} days old'
        )
        return True

    def _keep(self, fetcher, written_paths):
        mirrored = self.store.manifest(fetcher, self.region)
        # A fetcher can leave a file it finds already whole untouched; it is
        # still part of its output.
        present = tree(self.out)
        kept = [path for path in (mirrored or {}).get('paths', []) if path in present]
        paths = sorted(set(written_paths) | set(kept))
        if not paths and not (mirrored and mirrored['paths']):
            return
        digest = content_hash(self.out, paths)
        if mirrored is not None and mirrored['content'] == digest:
            return
        stem = f'{self.region}.{digest[:12]}'
        parts = []

        def upload(path):
            self.store.upload(fetcher, path)
            parts.append(os.path.basename(path))
            os.remove(path)

        with tempfile.TemporaryDirectory() as tmp:
            if paths:
                pack(self.out, paths, tmp, stem, upload)
            manifest = {
                'content': digest,
                'parts': parts,
                'packed': datetime.datetime.now(datetime.UTC).isoformat(timespec='seconds'),
                'paths': paths,
            }
            path = os.path.join(tmp, 'manifest.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(manifest, fh)
            self.store.replace(fetcher, self.region, path, parts)
        print(f'{fetcher}: mirrored {len(paths)} files in {len(parts)} parts', flush=True)
