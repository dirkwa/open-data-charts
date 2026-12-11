import hashlib
import os
import subprocess
import textwrap

import pytest

SCRIPT = os.path.join(os.path.dirname(__file__), '..', '.github', 'scripts', 'wait-served-index.sh')

# Serves the old index for as many requests as STALE says, the new one after.
FAKE_CURL = textwrap.dedent(
    """\
    #!/bin/sh
    count=$(cat "$CURL_COUNT" 2>/dev/null || echo 0)
    count=$((count + 1))
    echo "$count" > "$CURL_COUNT"
    while [ $# -gt 0 ]; do
      [ "$1" = -o ] && out=$2
      shift
    done
    if [ "$count" -le "$STALE" ]; then printf old > "$out"; else printf new > "$out"; fi
    printf 200
    """
)


def run(tmp_path, stale, attempts):
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    curl = bin_dir / 'curl'
    curl.write_text(FAKE_CURL)
    curl.chmod(0o755)
    env = dict(
        os.environ,
        PATH=f'{bin_dir}:{os.environ["PATH"]}',
        CURL_COUNT=str(tmp_path / 'count'),
        STALE=str(stale),
        PAGES_URL='https://example.org',
        GITHUB_RUN_ID='1',
        GITHUB_RUN_ATTEMPT='1',
        SERVED_INDEX_ATTEMPTS=str(attempts),
        SERVED_INDEX_WAIT_S='0',
    )
    expected = hashlib.sha256(b'new').hexdigest()
    done = subprocess.run(['bash', SCRIPT, expected], env=env, cwd=tmp_path, capture_output=True, text=True)
    return done, int((tmp_path / 'count').read_text())


def test_it_waits_until_pages_serves_the_deployed_index(tmp_path):
    done, asked = run(tmp_path, stale=3, attempts=10)
    assert done.returncode == 0
    assert asked == 4


@pytest.mark.parametrize('attempts', [1, 3])
def test_it_fails_when_pages_keeps_serving_the_old_index(tmp_path, attempts):
    done, asked = run(tmp_path, stale=99, attempts=attempts)
    assert done.returncode == 1
    assert asked == attempts
    assert 'still serves another index' in done.stdout
