import hashlib
import os
import subprocess
import sys
import textwrap

SCRIPT = os.path.join(os.path.dirname(__file__), '..', '.github', 'scripts', 'upload-units.sh')

FAKE_GH = textwrap.dedent(
    """\
    import os, shutil, sys
    args = sys.argv[1:]
    with open(os.environ['GH_LOG'], 'a') as log:
        log.write(' '.join(args) + '\\n')
    if args[:1] == ['api'] and args[1].endswith('/releases/tags/units-x-3'):
        print(7)
    elif args[:2] == ['api', '--paginate']:
        print(open(os.environ['GH_ASSETS']).read(), end='')
    elif args[:2] == ['release', 'download']:
        name, folder = args[args.index('--pattern') + 1], args[args.index('--dir') + 1]
        shutil.copy(os.path.join(os.environ['GH_RELEASED'], name), os.path.join(folder, name))
    """
)


def digest(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def run(tmp_path, built, released, incomplete=()):
    bin_dir, built_dir, released_dir = (tmp_path / d for d in ('bin', 'built', 'released'))
    for d in (bin_dir, built_dir, released_dir):
        d.mkdir()
    (bin_dir / 'gh_fake.py').write_text(FAKE_GH)
    gh = bin_dir / 'gh'
    gh.write_text(f'#!/bin/sh\nexec {sys.executable} {bin_dir / "gh_fake.py"} "$@"\n')
    gh.chmod(0o755)
    for name, data in built.items():
        (built_dir / name).write_bytes(data)
    lines = []
    for i, (name, data) in enumerate(released.items()):
        (released_dir / name).write_bytes(data)
        lines.append(f'{name} {digest(data)} uploaded {i}')
    lines += [f'{name} - starter {100 + i}' for i, name in enumerate(incomplete)]
    (tmp_path / 'assets').write_text(''.join(line + '\n' for line in lines))
    env = dict(
        os.environ,
        PATH=f'{bin_dir}:{os.environ["PATH"]}',
        GH_LOG=str(tmp_path / 'log'),
        GH_ASSETS=str(tmp_path / 'assets'),
        GH_RELEASED=str(released_dir),
        GITHUB_REPOSITORY='o/r',
        RELEASE='units-x-3',
    )
    files = [str(built_dir / name) for name in built]
    subprocess.run(['bash', SCRIPT, *files], env=env, check=True)
    calls = (tmp_path / 'log').read_text().splitlines()
    return built_dir, calls


def test_only_assets_the_release_lacks_are_uploaded(tmp_path):
    built_dir, calls = run(tmp_path, {'a.3f.mbtiles': b'a', 'b.3f.mbtiles': b'b'}, {'a.3f.mbtiles': b'a'})
    uploads = [c for c in calls if c.startswith('release upload')]
    assert uploads == [f'release upload units-x-3 {built_dir / "b.3f.mbtiles"}']
    assert not [c for c in calls if '--clobber' in c and 'upload' in c]


def test_a_released_asset_with_other_bytes_replaces_the_built_file(tmp_path):
    built_dir, calls = run(tmp_path, {'a.3f.s102.h5': b'rebuilt'}, {'a.3f.s102.h5': b'served'})
    assert not [c for c in calls if c.startswith('release upload')]
    assert (built_dir / 'a.3f.s102.h5').read_bytes() == b'served'


def test_an_incomplete_upload_is_dropped_and_uploaded_again(tmp_path):
    built_dir, calls = run(tmp_path, {'a.3f.mbtiles': b'a'}, {}, incomplete=['a.3f.mbtiles'])
    assert 'api -X DELETE repos/o/r/releases/assets/100' in calls
    assert f'release upload units-x-3 {built_dir / "a.3f.mbtiles"}' in calls


def test_nothing_is_uploaded_when_the_release_holds_every_asset(tmp_path):
    _, calls = run(tmp_path, {'a.3f.mbtiles': b'a'}, {'a.3f.mbtiles': b'a'})
    assert not [c for c in calls if c.startswith('release')]
