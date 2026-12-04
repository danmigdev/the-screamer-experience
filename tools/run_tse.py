"""Launch the current TSE version with its validated local S1 assets."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
# Retain existing local paths and the v1 format ID without moving assets or saves.
DEFAULT_EXE = ROOT/'build/s1_demo/bin/tse.exe'
DEFAULT_BUNDLE = ROOT/'work/s1-demo/manifest.json'


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def bundle_file(root, name):
    if not isinstance(name, str) or not name or '\\' in name or ':' in name:
        raise ValueError('Bundle paths must be relative forward-slash paths')
    relative = Path(name)
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('Bundle path escapes its directory')
    path = (root / relative).resolve()
    if root not in path.parents or not path.is_file():
        raise ValueError('Missing or out-of-bundle file: ' + name)
    return path


def validate_bundle(manifest, exe):
    manifest, exe = manifest.resolve(), exe.resolve()
    data = json.loads(manifest.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or data.get('format') != 's1-demo-bundle' or type(data.get('version')) is not int or data['version'] != 1:
        raise ValueError('Unsupported local S1 manifest')
    if not exe.is_file() or digest(exe) != data.get('runtime_sha256'):
        raise ValueError('Runtime does not match the tested bundle; rebuild/stage a matching manifest')
    entries = data.get('files')
    if not isinstance(entries, list) or not entries or len(entries) > 32:
        raise ValueError('Invalid bundle file list')
    verified = {}
    for item in entries:
        name = item['path']
        if name in verified:
            raise ValueError('Duplicate bundle file: ' + name)
        path = bundle_file(manifest.parent, name)
        if digest(path) != item['sha256']:
            raise ValueError('Bundle checksum mismatch: ' + name)
        verified[name] = path
    track, cockpit = data['track'], data['cockpit']
    if track not in verified or cockpit not in verified:
        raise ValueError('Track and cockpit must both be verified bundle files')
    if Path(track).suffix.lower() != '.scrm' or Path(cockpit).suffix.lower() != '.bin':
        raise ValueError('Invalid track/cockpit file types')
    for suffix in ('_hd.bin', '_hd.png'):
        sidecar = str(Path(track).with_name(Path(track).stem + suffix)).replace('\\', '/')
        if sidecar not in verified:
            raise ValueError('Matching HD pair is required: ' + sidecar)
    return data, verified[track], verified[cockpit]


def command(exe, track, cockpit, camera='interior', night=False, autopilot=False, frames=0, record=None, profile=None):
    args = [str(exe), '--track', str(track), '--cockpit', str(cockpit), '--player', '--countdown', '0',
            '--opponents', '3', '--laps', '1', '--camera', camera, '--interior-fov', '58',
            '--width', '1920', '--height', '1080', '--music', 'off']
    if profile is not None:
        args += ['--settings', str(profile/'settings.json'), '--records', str(profile/'records.json'),
                 '--ghost-dir', str(profile/'ghosts')]
    if night:
        args += ['--time-of-day', '21']
    if autopilot:
        args += ['--autopilot']
    if frames:
        args += ['--frames', str(frames)]
    if record:
        args += ['--record', str(record)]
    return args


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument('--exe', type=Path, default=DEFAULT_EXE)
    parser.add_argument('--check', action='store_true', help='verify identities without launching the game')
    parser.add_argument('--camera', choices=('interior', 'chase', 'orbit'), default='interior')
    parser.add_argument('--night', action='store_true')
    parser.add_argument('--autopilot', action='store_true')
    parser.add_argument('--frames', type=int, default=0)
    parser.add_argument('--record', type=Path)
    args = parser.parse_args()
    if args.frames < 0 or (args.record and args.frames == 0):
        parser.error('Recording requires a positive bounded frame count')
    if args.record and args.record.exists():
        parser.error('Refusing to overwrite an existing recording')
    try:
        data, track, cockpit = validate_bundle(args.bundle, args.exe)
        bundle_root = args.bundle.resolve().parent
        profile = (bundle_root/'profile').resolve()
        if bundle_root not in profile.parents or profile not in (profile/'ghosts').resolve().parents:
            raise ValueError('Profile must stay inside the bundle directory')
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, 'TSE preflight failed: ' + str(error) + '\n')
    cmd = command(args.exe.resolve(), track, cockpit, args.camera, args.night,
                  args.autopilot, args.frames, args.record, profile)
    print(json.dumps({'bundle': str(args.bundle.resolve()), 'verified': True,
                      'notes': data.get('notes', []), 'command': cmd}, indent=2), flush=True)
    if args.check:
        return 0
    (profile/'ghosts').mkdir(parents=True, exist_ok=True)
    return subprocess.call(cmd, cwd=ROOT)


if __name__ == '__main__':
    raise SystemExit(main())
