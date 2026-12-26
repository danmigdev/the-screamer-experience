"""Compare a release and candidate built on the same runner using the public CC0 sample packs."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile


def check_recipes(repo, base):
    # Compare against the PR base to include recipes introduced after the release.
    # Treat a rename as deletion plus addition. Only new files are allowed.
    result = subprocess.run(
        ['git', 'diff', '--name-only', '--no-renames', '--diff-filter=a', base, '--', 'tools/recipes/'],
        cwd=repo, check=True, stdout=subprocess.PIPE, text=True)
    if result.stdout:
        raise ValueError('Existing recipes are immutable. Publish a new revision instead.\n' + result.stdout)


def trace_digest(exe, track, car):
    with tempfile.TemporaryDirectory(prefix='tse-baseline-') as scratch:
        path = Path(scratch) / 'drive.ptrc'
        subprocess.run([exe.resolve(), '--track-pack', track.resolve(), '--car-pack', car.resolve(),
                        '--sim-only', '8', '--physics-trace', path], cwd=scratch,
                       check=True, timeout=90, stdout=subprocess.DEVNULL)
        data = path.read_bytes()
    # Eight seconds at 60 Hz includes the initial pose. A truncated drive must
    # fail even if the same truncation happened in both comparisons.
    magic, version, cars, fields, names = struct.unpack_from('<4s4I', data)
    if (magic != b'PTRC' or version != 1 or not cars or not fields or not names
            or len(data) != 20 + names + 481 * (1 + cars * fields) * 4):
        raise ValueError('Incomplete eight-second physics trace')
    return hashlib.sha256(data).hexdigest()


def check_traces(reference, candidate, packs):
    track = packs / 'tracks/cc0_greenhill_ring.scpk'
    car = packs / 'cars/cc0_roadster.scpk'
    expected = trace_digest(reference, track, car)
    print('Release trace SHA-256', expected)
    for run in (1, 2):
        actual = trace_digest(candidate, track, car)
        print('Candidate run', run, 'SHA-256', actual)
        if expected != actual:
            raise ValueError('CLI physics trace changed against the matched release build')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True, help='Base commit for historical recipe checks')
    parser.add_argument('--reference', type=Path, required=True, help='Release executable built on this runner')
    parser.add_argument('--candidate', type=Path, default=Path('build/release/bin/tse.exe'))
    parser.add_argument('--packs', type=Path, default=Path('content/build'))
    args = parser.parse_args()
    try:
        check_recipes(Path(__file__).resolve().parents[1], args.base)
        check_traces(args.reference, args.candidate, args.packs)
    except (OSError, ValueError, struct.error, subprocess.SubprocessError) as error:
        parser.exit(1, f'Release baseline failed: {error}\n')
