"""Assemble the Windows release from a fixed list of files, independent of the build directory contents."""
import argparse
import hashlib
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / 'third_party/streamline'


def package(version, output, engine):
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('Expected a version tag like v0.2.0')
    files = {name: ROOT / name for name in ('README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CONTRIBUTING.md')}
    files['bin/tse.exe'] = engine
    files['Install-DLSS.ps1'] = ROOT / 'tools/install-dlss.ps1'
    files['bin/nvngx_dlss.license.txt'] = SDK / 'bin/x64/nvngx_dlss.license.txt'
    for name in ('license.txt', '3rd-party-licenses.md'):
        files['licenses/nvidia-streamline/' + name] = SDK / name

    for name, source in files.items():
        if not source.is_file() or not source.stat().st_size:
            raise ValueError(f'Missing or empty release file: {name}')
    output.mkdir(parents=True, exist_ok=True)
    path = output / f'the-screamer-experience-{version}-win64.zip'
    with ZipFile(path, 'x', ZIP_DEFLATED) as archive:
        for name, source in files.items():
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
