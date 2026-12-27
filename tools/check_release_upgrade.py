"""Exercise two trusted local Windows release packages without touching a player's installation.

Pass the previous and candidate directories containing a release ZIP and SHA256SUMS.txt.
A sibling package/ extraction, if present, must match the archive. Keep the two input
packages, generated content and original files separate from the disposable QA workspace.
Use --previous-content to install an older recipe first, then upgrade to --content.
The two receipts must refer to inputs available under --originals.
The checks deliberately alter a disposable ZIP and each inactive test manifest.
"""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from build_generation_payload import generation_files, generation_zip
from package_release import NOTICE_HASHES, ROOT


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def release(folder, scratch, *, current):
    archives = list(folder.glob('*.zip'))
    require(len(archives) == 1, 'Expected one Windows ZIP in each release folder')
    archive = archives[0]
    sha = digest(archive)
    require((folder/'SHA256SUMS.txt').read_text('ascii').split() == [sha, archive.name],
            'The ZIP and SHA256SUMS.txt disagree')
    expected = {'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CONTRIBUTING.md',
                'bin/tse.exe', 'bin/tse-setup.exe', 'Install-DLSS.ps1', *NOTICE_HASHES}
    with ZipFile(archive) as z:
        require(len(z.namelist()) == len(expected) and set(z.namelist()) == expected,
                'Unexpected, duplicated or missing package member')
        require(not z.comment and all(i.file_size and not i.comment and not i.extra for i in z.infolist()),
                'Empty package member or unexpected archive metadata')
        # Reading every member verifies its CRC. Extract only this exact, fixed list.
        files = {name: z.read(name) for name in expected}
    if current:
        for name, pin in NOTICE_HASHES.items():
            require(hashlib.sha256(files[name]).hexdigest() == pin, f'Wrong notice for {name}')
        for name in ('README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CONTRIBUTING.md'):
            require(files[name] == (ROOT/name).read_bytes(), f'Stale package file {name}')
        require(files['Install-DLSS.ps1'] == (ROOT/'tools/install-dlss.ps1').read_bytes(), 'Stale DLSS installer')
        require(files['bin/tse-setup.exe'].count(generation_zip(generation_files())) == 1,
                'Wrong embedded generation payload')
    package = folder/'package'
    if package.exists():
        require({p.relative_to(package).as_posix() for p in package.rglob('*') if p.is_file()} == expected,
                'Unexpected or missing extracted file')
        for name, data in files.items():
            require((package/name).read_bytes() == data, f'Extracted {name} differs from archive')
    # Run only disposable copies, even if a package has already been extracted.
    package = scratch/('candidate' if current else 'previous')
    for name, data in files.items():
        target = package/name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            stream.write(data)
    print(f'{archive.name}  sha256={sha}  files={len(files)}', flush=True)
    return package


def reject_changed_zip(folder, scratch):
    """Keep the original checksum and change only a disposable archive copy."""
    damaged = scratch/'changed package'
    damaged.mkdir()
    archive, = folder.glob('*.zip')
    shutil.copyfile(folder/'SHA256SUMS.txt', damaged/'SHA256SUMS.txt')
    target = damaged/archive.name
    with archive.open('rb') as src, target.open('xb') as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)
        dst.write(b'QA change')
    try:
        release(damaged, damaged, current=True)
    except ValueError as exc:
        require('ZIP and SHA256SUMS.txt disagree' in str(exc) and not (damaged/'candidate').exists(),
                'Changed ZIP did not fail before extraction on its checksum')
        print('Changed candidate ZIP refused before extraction', flush=True)
        return
    raise ValueError('Changed candidate ZIP accepted')


def copy_inputs(source, target, records):
    # Windows TEMP can spell the parent with an 8.3 alias. Compare canonical paths.
    source = source.resolve(strict=True)
    for entry in records:
        name = Path(entry['path'])
        require(not name.anchor and '..' not in name.parts and ':' not in str(name), 'Invalid receipt path')
        src, dst = source/name, target/name
        require(src.resolve(strict=True).is_relative_to(source) and src.is_file(), 'Invalid receipt source')
        dst.parent.mkdir(parents=True, exist_ok=True)
        with src.open('rb') as original, dst.open('xb') as copy:
            shutil.copyfileobj(original, copy, length=1024 * 1024)


@dataclass(frozen=True)
class LocalContent:
    directory: Path
    originals: Path
    manifest: dict
    receipt: str


def prepare_content(source, originals, scratch, name):
    # Setup stages beside its content input. Give each recipe a separate private
    # copy of exactly the generated files and original inputs in its own receipt.
    directory, inputs = scratch/name, scratch/(name + '-inputs')
    directory.mkdir()
    raw = (source/'content.json').read_bytes()
    manifest = json.loads(raw)
    copy_inputs(source, directory, manifest['files'])
    (directory/'content.json').write_bytes(raw)
    copy_inputs(originals, inputs, manifest['originals'])
    receipt = hashlib.sha256(raw).hexdigest()
    print(f"{name} {manifest['recipe']['id']}, layouts={len(manifest['tracks'])}, "
          f"files={len(manifest['files'])}, inputs={len(manifest['originals'])}, sha256={receipt}", flush=True)
    return LocalContent(directory, inputs, manifest, receipt)


def verify_content(label, version, installed, content):
    # The native --install-check has hashed the active files. Match its inventory
    # against the expected source, including files added or retired by this recipe.
    manifest = content.manifest
    require(installed['content_manifest_sha256'] == content.receipt, f'{label} wrong content receipt')
    for key in ('recipe', 'originals', 'ready_cars'):
        require(installed.get(key) == manifest.get(key), f'{label} changed {key}')
    index_name = 'content/_tse_index.json'
    expected = {'content/' + f['path']: (f['size'], f['sha256']) for f in manifest['files']}
    actual = {f['path']: (f['size'], f['sha256']) for f in installed['files']
              if f['path'].startswith('content/') and f['path'] != index_name}
    require(actual == expected, f'{label} changed the generated content inventory')
    require({p.relative_to(version).as_posix() for p in (version/'content').rglob('*') if p.is_file()}
            == set(expected) | {index_name}, f'{label} unexpected or missing installed content')
    index = json.loads((version/index_name).read_bytes())
    require(len(index['tracks']) == len(manifest['tracks']), f'{label} lost a layout')


def profile_snapshot(profile):
    return {p.relative_to(profile).as_posix(): digest(p) for p in profile.rglob('*') if p.is_file()}


@contextmanager
def changed_inactive_manifest(root, state, saved):
    """Invalidate only the disposable switch target. Restore it even on a failed check."""
    target = state['previous']
    version = root/'versions'/target['id']
    path = version/'version.json'
    require(target['id'] != state['current']['id'] and path.resolve(strict=True) == path
            and path.parent.parent == root/'versions' and path.stat().st_nlink == 1
            and digest(path) == target['sha256'], 'Expected a separate inactive test version')
    pointer = root/'current.json'
    require(json.loads(pointer.read_bytes()) == state, 'Unexpected active version before switch')
    controls = {p: digest(p) for p in (pointer, root/'installation.json', root/'tse.exe')}

    def unchanged():
        require(all(digest(p) == sha for p, sha in controls.items()),
                'Refused switch changed the selection, installation metadata or launcher')
        require(profile_snapshot(root/'profiles') == saved, 'Refused switch changed a player profile')

    unchanged()
    original = path.read_bytes()
    changed = original + b'\n'
    try:
        path.write_bytes(changed)
        yield unchanged
        unchanged()
        require(path.read_bytes() == changed, 'Refused switch modified its destination')
    finally:
        path.write_bytes(original)
    require(digest(path) == target['sha256'], 'Failed to restore the inactive test manifest')


def seed_profile(profile):
    # The previous executable wrote the settings through its own save path.
    # Recordings are opaque fixtures. This verifies preservation, not playback.
    require(json.loads((profile/'settings.json').read_bytes())['audio']['enhanced_audio'] is False,
            'Previous executable did not save its settings')
    (profile/'s1_profile.json').write_bytes(b'{"format":"tse-s1-profile","version":1,"name":"QA","tracks":4}')
    (profile/'records.json').write_bytes(b'{"format":"openscreamer-records","version":1,"records":{}}')
    for name in ('s1_ghost_t1.s1gh', 's1_ghost_t1.s1gh.bak', 's1_replay_t1_1.s1rp', 'ghosts/test.bin'):
        (profile/name).write_bytes(b'Installation QA fixture ' + name.encode('ascii'))
    return profile_snapshot(profile)


def exercise_slots(engine, scratch, profiles):
    """Create real optional slots and repair one in a disposable installation."""
    isolated = scratch/'slot check'
    isolated.mkdir()
    home = isolated/'home'
    home.mkdir()
    env = dict(os.environ, **{key: str(home) for key in ('APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP', 'USERPROFILE')})
    legacy = profile_snapshot(profiles/'default')
    slots = profiles/'optional'
    slots.mkdir()
    # Management commands verify index membership without loading a race.
    index = isolated/'index.json'
    data = dict(format='openscreamer-content-index', games=[], tracks=[], cars=[])
    for game in ('s1', 's2'):
        track, car = game + '_island', game + '_blue'
        (isolated/(track + '.scrm')).write_bytes(b'Invented catalogue target.')
        data['games'].append(dict(id=game, tracks=[track], cars=[car]))
        data['tracks'].append(dict(id=track, game=game, sets=[dict(file=track + '.scrm', cars=[car])]))
        data['cars'].append(dict(id=car, game=game))
    index.write_text(json.dumps(data), encoding='ascii')

    def run(game, slot, *options, refusal=None):
        args = [engine, '--content-index', index, '--profile-root', slots, '--profile-slot', str(slot),
                '--profile-game', game, '--profile-track', game + '_island', '--profile-car', game + '_blue']
        r = subprocess.run([*args, *options], cwd=isolated, env=env, capture_output=True, timeout=30,
                           text=True, errors='replace', creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        require(profile_snapshot(profiles/'default') == legacy and not profile_snapshot(home),
                'Optional command changed default profile files')
        if refusal:
            require(r.returncode != 0 and refusal in r.stderr, 'Expected visible refusal of incompatible slot')
            return
        require(r.returncode == 0, f'Profile command failed: {r.stderr[-500:]}')
        return json.loads(r.stdout.splitlines()[-1])

    require(not run('s2', 7, '--profile-show')['stored'] and not profile_snapshot(slots),
            'Inspecting a new slot wrote files')
    run('s1', 7, '--profile-set', '--profile-key', 'accelerate=Q', '--profile-vsync', 'off')
    run('s2', 8, '--profile-set', '--profile-pad', 'brake=LB', '--profile-fullscreen', 'on')
    other = profile_snapshot(profiles)
    run('s2', 7, '--profile-set', '--profile-camera', 'interior', '--profile-key', 'accelerate=Z')
    primary = slots/'slot-s2-7.json'
    original = primary.read_bytes()
    run('s2', 7, '--profile-set', '--profile-camera', 'orbit')
    previous = slots/'slot-s2-7.json.previous'
    require(previous.read_bytes() == original, 'Prior slot was not backed up')
    require(run('s1', 7, '--profile-show')['controls']['accelerate']['key'] == ord('Q') and
            run('s2', 8, '--profile-show')['graphics']['fullscreen'] and
            run('s2', 7, '--profile-show')['camera'] == 'orbit', 'Incorrect game or slot after switch')

    future = json.loads(original)
    future['version'] += 1
    primary.write_bytes(json.dumps(future, separators=(',', ':')).encode('ascii'))
    before = profile_snapshot(profiles)
    run('s2', 7, '--profile-set', '--profile-vsync', 'off', refusal='incompatible')
    require(profile_snapshot(profiles) == before, 'Downgrade modified a save or backup')
    damaged = original[:len(original)//2]
    primary.write_bytes(damaged)
    before = profile_snapshot(profiles)
    run('s2', 7, '--profile-show', refusal='--profile-recover')
    require(profile_snapshot(profiles) == before, 'Inspection repaired a save without confirmation')
    restored = run('s2', 7, '--profile-recover')
    require(restored['camera'] == 'interior' and restored['controls']['accelerate']['key'] == ord('Z')
            and restored.get('message') and primary.read_bytes() == previous.read_bytes() == original
            and (slots/'slot-s2-7.json.bak').read_bytes() == damaged, 'Slot repair lost data')
    saved = profile_snapshot(profiles)
    changed = {'optional/slot-s2-7.json' + suffix for suffix in ('', '.previous', '.bak')}
    require({k: v for k, v in saved.items() if k not in changed} == other,
            'Switching, downgrade or recovery changed unrelated files')
    return saved


def exercise(args, scratch):
    candidate = release(args.candidate, scratch, current=True)
    reject_changed_zip(args.candidate, scratch)
    previous = release(args.previous, scratch, current=False)
    require(digest(candidate/'bin/tse.exe') != digest(previous/'bin/tse.exe'),
            'Choose different engines to exercise launcher replacement')
    content = prepare_content(args.content, args.originals, scratch, 'content')
    prior = (prepare_content(args.previous_content, args.originals, scratch, 'previous-content')
             if args.previous_content else content)
    env = os.environ.copy()
    for key in ('APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP', 'USERPROFILE'):
        (scratch/key).mkdir()
        env[key] = str(scratch/key)

    def call(engine, *options, refusal=None):
        proc = subprocess.run([engine, *options], cwd=scratch, env=env, capture_output=True,
                              text=True, errors='replace', timeout=600,
                              creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        if refusal:
            require(proc.returncode == 1 and refusal in proc.stdout + proc.stderr,
                    f'{options[0]} did not refuse the changed manifest as expected')
            return
        require(proc.returncode == 0, f'{options[0]} failed: {proc.stdout[-600:]} {proc.stderr[-600:]}')
        return proc.stdout

    def install(package, root, inputs):
        return json.loads(call(package/'bin/tse.exe', '--install-generated', '--local-content', inputs.directory,
                               '--originals', inputs.originals, '--install-root', root))

    def verify(label, root, package, launcher, state, inputs, *, save_settings=False):
        active = state['current']
        require(json.loads((root/'current.json').read_bytes()) == state, f'{label} state not published')
        check = json.loads(call(root/'tse.exe', '--install-check'))
        require(check['current'] == active and check.get('previous') == state.get('previous'),
                f'{label} selection mismatch')
        require(digest(root/'tse.exe') == digest(launcher/'bin/tse.exe'), f'{label} launcher mismatch')
        version = root/'versions'/active['id']
        require(digest(version/'version.json') == active['sha256'], f'{label} version hash mismatch')
        installed = json.loads((version/'version.json').read_bytes())
        verify_content(label, version, installed, inputs)
        require(check.get('ready_cars') == inputs.manifest.get('ready_cars')
                and len(check.get('tracks', [])) == len(inputs.manifest['tracks']),
                f'{label} installed car or track report differs from the selected content')
        runtime = version/'runtime'
        files = {'bin/tse.exe', 'LICENSE', 'THIRD_PARTY_NOTICES.md', *NOTICE_HASHES}
        require({p.relative_to(runtime).as_posix() for p in runtime.rglob('*') if p.is_file()} == files,
                f'{label} wrong installed files')
        for name in files:
            require(digest(runtime/name) == digest(package/name), f'{label} changed {name}')
        # --menu-test intentionally isolates profile writes unless a settings
        # path is passed. Only the baseline should write our test settings.
        options = ('--settings', root/'profiles/default/settings.json') if save_settings else ()
        output = call(root/'tse.exe', '--menu-test', ROOT/'tests/menu/s1_audio.txt', *options)
        require(re.search(r'\b[1-9]\d* checks, 0 failed\b', output), f'{label} installed menu script failed')
        require('Menu test: content index ' in output
                and f'{version.name}/content/_tse_index.json' in output.replace('\\', '/'),
                f'{label} menu did not load the selected version index')
        print(f"{label} passed, {installed['recipe']['id']}, runtime sha256={digest(runtime/'bin/tse.exe')}",
              flush=True)

    fresh = scratch/'clean install'
    clean = install(candidate, fresh, content)
    require(not clean.get('previous'), 'Fresh install unexpectedly has a predecessor')
    verify('Clean candidate', fresh, candidate, candidate, clean, content)

    root = scratch/'upgrade test'
    baseline = install(previous, root, prior)
    verify('Previous release', root, previous, previous, baseline, prior, save_settings=True)
    profile = root/'profiles'
    seed_profile(profile/'default')
    saved = exercise_slots(candidate/'bin/tse.exe', scratch, profile)
    updated = install(candidate, root, content)
    require(updated['previous'] == baseline['current'], 'Upgrade lost rollback selection')
    verify('Upgrade', root, candidate, candidate, updated, content)
    require(profile_snapshot(profile) == saved, 'Upgrade changed the player profile')
    with changed_inactive_manifest(root, updated, saved) as unchanged:
        call(root/'tse.exe', '--install-rollback', refusal='Installed version manifest changed')
        unchanged()
        verify('After refused rollback', root, candidate, candidate, updated, content)
    rolled = json.loads(call(root/'tse.exe', '--install-rollback'))
    require(rolled['current'] == baseline['current'] and rolled['previous'] == updated['current'],
            'Rollback did not exchange active and previous releases')
    verify('Rollback', root, previous, candidate, rolled, prior)
    require(profile_snapshot(profile) == saved, 'Rollback changed the player profile')
    with changed_inactive_manifest(root, rolled, saved) as unchanged:
        call(root/'tse.exe', '--install-activate', updated['current']['id'], refusal='Installed version manifest changed')
        unchanged()
        verify('After refused reactivation', root, previous, candidate, rolled, prior)
    restored = json.loads(call(root/'tse.exe', '--install-activate', updated['current']['id']))
    require(restored == updated, 'Reactivation did not restore the upgrade selection')
    verify('Reactivation', root, candidate, candidate, restored, content)
    require(profile_snapshot(profile) == saved, 'Reactivation changed the player profile')
    print(f'{len(saved)} profile files unchanged across upgrade, rollback and reactivation', flush=True)
    require(not list(scratch.glob('.tse-setup-*')), 'Setup left unpublished staging files')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('candidate', 'previous', 'content', 'originals'):
        parser.add_argument('--' + key, type=lambda s: Path(s).resolve(strict=True), required=True)
    parser.add_argument('--previous-content', type=lambda s: Path(s).resolve(strict=True),
                        help='Generated content for the previous release and rollback. Defaults to --content.')
    args = parser.parse_args()
    base = ROOT/'work/rc-install'
    require(base.resolve() == base, 'The release QA directory must not redirect outside this checkout')
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='qa-', dir=base) as run:
        scratch = Path(run).resolve(strict=True)
        require(scratch.parent == base, 'Unexpected QA workspace')
        exercise(args, scratch)


if __name__ == '__main__':
    main()
