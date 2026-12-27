"""Recognize the documented S2 installation and its matching data disc, read-only.

    python -I tools/s2/s2_media.py SOURCE [--select RELATIVE_ROOT]

Return setup diagnostics as JSON. This checks required archive directories only.
It never unpacks a file, decodes a member, or starts a program from the media.
"""
import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import stat
import struct
import sys
import zipfile
import zlib

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import safe_scrdat
from s2 import s2_disc
from s2.s2_disc import Entry, UnsafePath, check_part


MAX_ENTRIES = 4096
MAX_DAT = 16 << 20
MAX_CUE = 64 << 10
MAX_SOURCE = 1 << 30


def _required():
    """Names of the data files used to distinguish this layout from S1 and Rally."""
    yield 'DATA/GAME.DAT', ('CARS.DTR', 'MISC.DTR')
    yield 'DATA/GEN.DAT', ('MENU.DTR',)
    yield 'DATA/LOCAL.DAT', ('STRINGS.TXT',)
    yield 'DATA/SOUND.DAT', ()
    for palette in (1, 2):
        yield f'GFX/GAME{palette}.DAT', ('GAMEH.SPR',)
        yield f'GFX/GRAF{palette}.DAT', ('MENUH.SPR',)
        for team in range(1, 5):
            yield f'GFX/MENU{team}{palette}.DAT', (f'P_{team}.MCM',)
            for lighting in (0, 1):
                yield f'GFX/CARS{team}{lighting}{palette}.DAT', ('AUTO1.3DX', 'AUTO5.3DX')
    for number in range(1, 8):
        name = f'MAP{number}'
        yield f'DATA/{name}.DAT', (name + 'DAT.DTR', name + 'OPP.SPL')
        for lighting in ((0,) if number in (5, 7) else (0, 1)):
            for palette in (1, 2):
                yield f'GFX/{name}H{lighting}{palette}.DAT', (name + '.MMP', name + '.UNR')


REQUIRED = dict(_required())


@dataclass(frozen=True)
class Candidate:
    root: str
    audio: str


@dataclass(frozen=True)
class Result:
    status: str
    message: str
    choices: tuple[Candidate, ...] = ()
    selected: Candidate | None = None


class UnsupportedMedia(ValueError):
    pass


def _local(path):
    try:
        return safe_scrdat.checked_path(path)
    except ValueError as exc:
        raise UnsafePath from exc


def _file(path):
    path = _local(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise UnsafePath

    def read():
        with _local(path).open('rb') as stream:
            return stream.read(info.st_size + 1)

    return Entry(path.name, info.st_size, read)


def _directory(root):
    pending = [root]
    while pending:
        folder = pending.pop()
        for path in _local(folder).iterdir():
            relative = path.relative_to(root).as_posix()
            if _local(path).is_dir():
                pending.append(path)
                yield Entry(relative, 0)
            else:
                file = _file(path)
                yield Entry(relative, file.size, file.read)


def _check_zip(stream, size):
    # Bound central directory allocation before ZipFile constructs its member list.
    # The supported edition is a single-volume, non-ZIP64 archive.
    # Maximum ZIP comment, end record and room to detect a ZIP64 locator.
    tail_size = 65535 + 22 + 20
    stream.seek(max(0, size - tail_size))
    tail = stream.read(tail_size)
    pos = tail.rfind(b'PK\x05\x06')
    if pos < 0 or len(tail) - pos < 22 or (pos >= 20 and tail[pos-20:pos-16] == b'PK\x06\x07'):
        raise ValueError
    disk, start, here, total, length, offset, comment = struct.unpack_from('<4H2IH', tail, pos + 4)
    if (disk or start or here != total or total > MAX_ENTRIES or length > 2 << 20
            or offset + length + 22 + comment != size or len(tail) - pos != 22 + comment):
        raise ValueError
    return total


def _zip_entries(archive):
    def read(item):
        with archive.open(item) as stream:
            return stream.read(item.file_size + 1)

    for item in archive.infolist():
        if stat.S_ISLNK(item.external_attr >> 16) or item.external_attr & 0x400:
            raise UnsafePath
        if item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or item.flag_bits & 1:
            raise ValueError
        name = item.orig_filename.replace('\\', '/')
        yield Entry(name.removesuffix('/'), item.file_size,
                    None if name.endswith('/') else lambda i=item: read(i))


def _catalog(entries):
    files, seen, types = {}, set(), {}
    for count, item in enumerate(entries, 1):
        parts = item.name.split('/')
        if count > MAX_ENTRIES or len(parts) > 16 or len(item.name) > 512:
            raise ValueError
        for i, part in enumerate(parts, 1):
            check_part(part)
            prefix = '/'.join(parts[:i])
            key = prefix.casefold()
            kind = (prefix, i == len(parts) and item.read is not None)
            if types.setdefault(key, kind) != kind:
                raise UnsafePath
        if key in seen:
            raise UnsafePath
        seen.add(key)
        if item.read is not None:
            files[key] = item
    return files


def read_entry(entry, limit):
    """Read one catalog file within an explicit byte budget. Use inside open_media."""
    if not 0 < entry.size <= limit:
        raise ValueError
    data = entry.read()
    if len(data) != entry.size:
        raise ValueError
    return data


def _audio(files, prefix):
    # The data installation and its optional CD can be siblings inside one ZIP.
    parent = prefix.rstrip('/').rpartition('/')[0]
    folders = {prefix.rstrip('/'), prefix + 'cd', (parent + '/' if parent else '') + 'cd'}
    cues = [item for key, item in files.items()
            if key.endswith('.cue') and key.rpartition('/')[0] in folders]
    if not cues:
        return 'missing'
    if len(cues) > 1:
        return 'ambiguous'
    cue = cues[0]
    try:
        name, starts = s2_disc.parse_cue(read_entry(cue, MAX_CUE))
        folder, sep, _ = cue.name.rpartition('/')
        image = files.get((folder + sep + name).casefold())
        if len(starts) == 1 or not image:
            return 'missing'
        if image.size % 2352 or starts[-1] >= image.size // 2352:
            return 'invalid'
        return 'indexed'
    except UnsafePath:
        raise
    except (OSError, ValueError, zipfile.BadZipFile, zlib.error, EOFError):
        return 'invalid'


def identify(files, select=None, disc_audio=None):
    """Resolve installation roots in a catalog. Select only a listed relative root."""
    anchors = {'gfx/map1h01.dat', 'gfx/cars401.dat', 'gfx/menu41.dat'}
    roots = {item.name.rsplit('/', 2)[0] + '/' if key.count('/') > 1 else ''
             for key, item in files.items() if '/'.join(key.split('/')[-2:]) in anchors}
    if not roots:
        return Result('wrong-game', 'Choose the Screamer 2 installation or its original data disc.')
    budget = 512 << 20
    choices = []
    damaged = None
    for root in sorted(roots, key=str.casefold):
        prefix = root.casefold()
        for name, expected in REQUIRED.items():
            item = files.get(prefix + name.casefold())
            if not item:
                damaged = damaged or name
                break
            budget -= item.size
            if budget < 0:
                raise ValueError
            try:
                members = {m.name.upper() for m in safe_scrdat.inspect(read_entry(item, MAX_DAT))}
                if not members.issuperset(expected):
                    raise ValueError
            except UnsafePath:
                raise
            except (ValueError, zipfile.BadZipFile, zlib.error):
                damaged = damaged or name
                break
        else:
            choices.append(Candidate(root.rstrip('/') or '.', disc_audio or _audio(files, prefix)))
    if not choices:
        return Result('invalid-data', f'Check {damaged} and select a complete, undamaged Screamer 2 copy.')
    if select is None and len(choices) > 1:
        return Result('choose', 'Select one Screamer 2 installation.', tuple(choices))
    match = next((c for c in choices if select is None or c.root.casefold() == select.casefold()), None)
    if match is None:
        return Result('bad-choice', 'Select a listed installation and retry.', tuple(choices))
    message = 'Screamer 2 data recognized.'
    if match.audio != 'indexed':
        message += ' Continue without CD music or supply the matching CUE and BIN together.'
    return Result('ok', message, tuple(choices), match)


def _sibling(path, name):
    matches = [p for p in path.parent.iterdir() if p.name.casefold() == name.casefold()]
    if len(matches) != 1:
        raise ValueError
    return _local(matches[0])


@contextmanager
def open_media(path):
    """Yield (files, disc_audio). Files use casefolded relative paths with '/'.

    The catalog is only valid while the source stays open. Use identify before
    consuming an installation. Source errors can carry private paths. Use probe
    for setup-safe diagnostics.
    """
    path = _local(path)
    if path.is_dir():
        yield _catalog(_directory(path)), None
        return
    suffix = path.suffix.casefold()
    tracks = None
    if suffix in ('.cue', '.bin'):
        cue = path if suffix == '.cue' else _sibling(path, path.stem + '.cue')
        name, tracks = s2_disc.parse_cue(read_entry(_file(cue), MAX_CUE))
        if suffix == '.bin' and name.casefold() != path.name.casefold():
            raise ValueError
        path = _sibling(cue, name)
    elif suffix not in ('.iso', '.zip'):
        raise UnsupportedMedia
    size = _file(path).size
    if not 0 < size <= MAX_SOURCE:
        raise ValueError
    with path.open('rb') as stream:
        if suffix == '.zip':
            total = _check_zip(stream, size)
            with zipfile.ZipFile(stream) as archive:
                if len(archive.infolist()) != total:
                    raise ValueError
                yield _catalog(_zip_entries(archive)), None
        else:
            audio = 'indexed' if tracks and len(tracks) > 1 else 'missing'
            yield _catalog(s2_disc.entries(stream, size, tracks)), audio


def probe(source, select=None):
    """Inspect one user-selected source. Diagnostics contain no absolute paths."""
    try:
        with open_media(source) as (files, audio):
            return identify(files, select, audio)
    except UnsupportedMedia:
        return Result('unsupported', 'Choose a game folder, installation ZIP, ISO or MODE1 BIN/CUE pair.')
    except UnsafePath:
        return Result('unsafe-path', 'Choose a local copy without links, unsafe names or conflicting paths.')
    except OSError:
        return Result('unreadable', 'Check that the selected copy exists and is readable, then retry.')
    except (ValueError, zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError):
        return Result('invalid-data', 'Select an intact installation or disc. Keep the matching BIN and CUE together.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--select')
    args = parser.parse_args()
    result = probe(args.source, args.select)
    print(json.dumps(asdict(result), sort_keys=True))
    return 0 if result.status == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
