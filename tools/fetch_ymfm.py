"""Fetch the reviewed ymfm sources once. Check the archive and local files on every build."""
import hashlib
import io
from pathlib import Path
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

REVISION = '7c14828549bcfc0fde5347aa32518eb25386d68b'
URL = f'https://codeload.github.com/aaronsgiles/ymfm/zip/{REVISION}'
SHA256 = 'd042ca6cc9885f6f208379ab639d91346b228553ee8e8b2b7ef7d58995ac0c08'
FILES = ('LICENSE', 'src/ymfm.h', 'src/ymfm_fm.h', 'src/ymfm_fm.ipp',
         'src/ymfm_opl.h', 'src/ymfm_opl.cpp', 'src/ymfm_adpcm.h', 'src/ymfm_adpcm.cpp',
         'src/ymfm_pcm.h', 'src/ymfm_pcm.cpp')


def sources(data):
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError('SHA-256 mismatch for the pinned ymfm archive')
    with ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(f'ymfm-{REVISION}/{name}') for name in FILES}


def prepare(dest):
    if not dest.exists():
        print(f'Downloading {URL}', flush=True)
        with urlopen(URL, timeout=60) as response:
            data = response.read(1024 * 1024)
        files = sources(data)
        dest.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            tree = Path(tmp) / 'ymfm'
            (tree / 'src').mkdir(parents=True)
            (tree / 'archive.zip').write_bytes(data)
            for name, contents in files.items():
                (tree / name).write_bytes(contents)
            try:
                tree.rename(dest)
            except FileExistsError:
                pass  # Another build finished first. Validate its files below.
    for name, contents in sources((dest / 'archive.zip').read_bytes()).items():
        if (dest / name).read_bytes() != contents:
            raise ValueError(f'Unexpected changes in ymfm/{name}')


if __name__ == '__main__':
    try:
        prepare(Path(__file__).resolve().parents[1] / 'third_party/ymfm')
    except (OSError, ValueError) as error:
        raise SystemExit(f'Cannot prepare ymfm: {error}. Check the cache in third_party/ymfm.')
