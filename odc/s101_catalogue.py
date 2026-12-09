"""The pinned S-101 feature catalogue for a build job, fetched before its
units are built (python -m odc.s101_catalogue <path>, then ODC_S101_FC=<path>
for odc.s101), so a dropped connection is asked again instead of failing a
unit. OpenS100 first, else the copy in the draft release `inputs-s101-fc`,
which is not public: the catalogue is IHO material."""

import hashlib
import http.client
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

from odc import input_mirror
from odc.s101 import FC_SHA256, FC_URL
from odc.shom import USER_AGENT

FC_FETCHER = 's101-fc'
FC_ASSET = f'S-101_FC.{FC_SHA256[:12]}.xml'
FC_ATTEMPTS = 4
FC_RETRY_WAIT_S = 15


def mirror_store():
    token, repo = os.environ.get('GITHUB_TOKEN'), os.environ.get('GITHUB_REPOSITORY')
    return input_mirror.ReleaseStore(repo, token) if token and repo else None


def fetch_catalogue(store, wait=FC_RETRY_WAIT_S):
    """Asked again when the connection drops, also mid-body."""
    error = None
    for attempt in range(1, FC_ATTEMPTS + 1):
        try:
            request = urllib.request.Request(FC_URL, headers={'User-Agent': USER_AGENT})
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
        except (OSError, http.client.HTTPException) as caught:
            error = caught
            print(f'S-101 feature catalogue: {caught}, attempt {attempt} of {FC_ATTEMPTS}', flush=True)
            if attempt < FC_ATTEMPTS:
                time.sleep(wait * attempt)
            continue
        if hashlib.sha256(data).hexdigest() != FC_SHA256:
            raise RuntimeError(f'{FC_URL} does not have the pinned content')
        if store is not None:
            keep_catalogue(store, data)
        return data
    if store is not None:
        asset = store.assets(FC_FETCHER).get(FC_ASSET)
        if asset is not None:
            with tempfile.TemporaryDirectory() as tmp:
                copy = os.path.join(tmp, FC_ASSET)
                store.download(asset, copy)
                with open(copy, 'rb') as fh:
                    data = fh.read()
            if hashlib.sha256(data).hexdigest() == FC_SHA256:
                print('S-101 feature catalogue: OpenS100 unreachable, using the mirrored copy', flush=True)
                return data
    raise RuntimeError(f'S-101 feature catalogue unreachable: {error}') from error


def keep_catalogue(store, data):
    """Mirrors the catalogue once, never replacing a copy another job put
    there; a failure here never fails the build."""
    try:
        if FC_ASSET in store.assets(FC_FETCHER):
            return
        with tempfile.TemporaryDirectory() as tmp:
            copy = os.path.join(tmp, FC_ASSET)
            with open(copy, 'wb') as fh:
                fh.write(data)
            store.add(FC_FETCHER, copy)
    except urllib.error.HTTPError as error:
        if error.code != 422:
            print(f'S-101 feature catalogue: not mirrored ({error})', flush=True)
    except Exception as error:
        print(f'S-101 feature catalogue: not mirrored ({error})', flush=True)


def main():
    path = sys.argv[1]
    data = fetch_catalogue(mirror_store())
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or '.', prefix='.odc-s101-fc-')
    with os.fdopen(fd, 'wb') as fh:
        fh.write(data)
    os.replace(tmp, path)


if __name__ == '__main__':
    main()
