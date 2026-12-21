"""Assemble the Windows release from a fixed list of files, independent of the build directory contents."""
import argparse
import hashlib
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile

from build_generation_payload import generation_files, generation_zip

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / 'third_party/streamline'
YMFM_LICENSE = '2d2e9213c170a9866c616fa85b6da993a6724e10befc61f468ed9bfb84c4691c'


def package(version, output, engine):
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('Expected a version tag like v0.2.0')
    files = {name: ROOT / name for name in ('README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CONTRIBUTING.md')}
    files['bin/tse.exe'] = engine
    files['bin/tse-setup.exe'] = engine.with_name('tse-setup.exe')
    files['Install-DLSS.ps1'] = ROOT / 'tools/install-dlss.ps1'
    files['bin/nvngx_dlss.license.txt'] = SDK / 'bin/x64/nvngx_dlss.license.txt'
    for name in ('license.txt', '3rd-party-licenses.md'):
        files['licenses/nvidia-streamline/' + name] = SDK / name
    files['licenses/ymfm/LICENSE'] = engine.parent.parent / 'licenses/ymfm/LICENSE'

    for name, source in files.items():
        if not source.is_file() or not source.stat().st_size:
            raise ValueError(f'Missing or empty release file: {name}')
        if name == 'licenses/ymfm/LICENSE' and hashlib.sha256(source.read_bytes()).hexdigest() != YMFM_LICENSE:
            raise ValueError('Incorrect ymfm licence. Rebuild before packaging.')
        if name == 'bin/tse-setup.exe':
            # Package the bytes checked here so an older setup build cannot slip into the ZIP.
            setup = source.read_bytes()
            if generation_zip(generation_files()) not in setup:
                raise ValueError('tse-setup.exe lacks the current generation payload. Rebuild before packaging.')
    output.mkdir(parents=True, exist_ok=True)
    path = output / f'the-screamer-experience-{version}-win64.zip'
    with ZipFile(path, 'x', ZIP_DEFLATED) as archive:
        for name, source in files.items():
            if name == 'bin/tse-setup.exe':
                archive.writestr(name, setup)
            else:
                archive.write(source, name)
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    (output / 'SHA256SUMS.txt').write_text(f'{digest}  {path.name}\n', encoding='ascii', newline='\r\n')
    return path


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    parser.add_argument('--engine', type=Path, default=ROOT / 'build/release/bin/tse.exe')
    args = parser.parse_args()
    print(package(args.version, args.output, args.engine))
