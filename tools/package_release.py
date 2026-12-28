"""Assemble the Windows release from a fixed list of files, independent of the build directory contents."""
import argparse
import hashlib
import os
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile

from build_generation_payload import generation_files, generation_zip

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / 'third_party/streamline'
# The build and release checks cover the same upstream notice revisions.
NOTICE_HASHES = {
    'licenses/ymfm/LICENSE': '2d2e9213c170a9866c616fa85b6da993a6724e10befc61f468ed9bfb84c4691c',
    'licenses/nvidia-streamline/license.txt': '7b6f23e7d6f3ad6292f9308d2b42cdc3d82ae4e9b2abb55f230279d83bedd43d',
    'licenses/nvidia-streamline/3rd-party-licenses.md': 'cb251639994465f31d2178c16acedf1ff4f9cef1c370a09782ed36d4c86c1dca',
    'bin/nvngx_dlss.license.txt': '3027f23ca5a46dd9cb8183fbd522983a86f64d7daac5982912bf9f214671f294',
}


def check_generation_payloads(engine, setup) -> bool:
    """Validate both executables and report whether they embed the S2 developer worker."""
    s1 = generation_zip(generation_files())
    if setup.count(s1) != 1:
        raise ValueError('tse-setup.exe must contain one current generation payload. Rebuild before packaging.')

    def has_archive(data):
        # A ZIP local header and its central directory survive embedding in a PE.
        return b'PK\x03\x04' in data and b'PK\x01\x02' in data

    # The standard build has no other workers. In the opt-in build both
    # executables carry the same S2 archive, separate from the S1 setup ZIP.
    remaining = engine, setup.replace(s1, b'', 1)
    if not any(has_archive(data) or b'tools/s2/s2_setup.py' in data for data in remaining):
        return False
    from build_s2_payload import files, gpu_files
    s2 = generation_zip(gpu_files(files()))
    for data in remaining:
        if data.count(s2) != 1 or has_archive(data.replace(s2, b'', 1)):
            raise ValueError('Unexpected generation payload. Rebuild the engine and setup together.')
    return True


def package(version, output, engine, *, private_qa=False):
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('Expected a version tag like v0.2.0')
    if private_qa:
        # Check both the requested path and the destination of any directory links.
        # Win32 also folds trailing dots on names that do not exist yet.
        dist = ROOT / 'dist'
        requested = Path(os.path.abspath(output))
        resolved = Path(os.path.abspath(output.resolve()))
        if requested.is_relative_to(dist) or resolved.is_relative_to(dist.resolve()):
            raise ValueError('Private QA requires --output outside the repository dist tree.')
    files = {name: ROOT / name for name in ('README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CONTRIBUTING.md')}
    files['bin/tse.exe'] = engine
    files['bin/tse-setup.exe'] = engine.with_name('tse-setup.exe')
    files['Install-DLSS.ps1'] = ROOT / 'tools/install-dlss.ps1'
    files['bin/nvngx_dlss.license.txt'] = SDK / 'bin/x64/nvngx_dlss.license.txt'
    for name in ('license.txt', '3rd-party-licenses.md'):
        files['licenses/nvidia-streamline/' + name] = SDK / name
    files['licenses/ymfm/LICENSE'] = engine.parent.parent / 'licenses/ymfm/LICENSE'

    checked = {}
    for name, source in files.items():
        if not source.is_file() or not source.stat().st_size:
            raise ValueError(f'Missing or empty release file: {name}')
        if name in NOTICE_HASHES or name in ('bin/tse.exe', 'bin/tse-setup.exe'):
            # Write exactly the verified bytes, even if an SDK refresh or rebuild starts later.
            checked[name] = source.read_bytes()
            if name in NOTICE_HASHES:
                if hashlib.sha256(checked[name]).hexdigest() != NOTICE_HASHES[name]:
                    raise ValueError(f'Incorrect release notice: {name}. Check the dependency version.')
            elif name == 'bin/tse-setup.exe':
                developer = check_generation_payloads(checked['bin/tse.exe'], checked[name])
                if developer and not private_qa:
                    raise ValueError('The S2 developer worker requires --private-qa and --output outside dist.')
    output.mkdir(parents=True, exist_ok=True)
    path = output / f'the-screamer-experience-{version}-win64.zip'
    with ZipFile(path, 'x', ZIP_DEFLATED) as archive:
        for name, source in files.items():
            if name in checked:
                archive.writestr(name, checked[name])
            else:
                archive.write(source, name)
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    (output / 'SHA256SUMS.txt').write_text(f'{digest}  {path.name}\n', encoding='ascii', newline='\r\n')
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('version')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    parser.add_argument('--engine', type=Path, default=ROOT / 'build/release/bin/tse.exe')
    parser.add_argument('--private-qa', action='store_true',
                        help='Allow a verified S2 developer pair for private tests. Requires --output outside dist.')
    args = parser.parse_args(argv)
    return package(args.version, args.output, args.engine, private_qa=args.private_qa)


if __name__ == '__main__':
    print(main())
