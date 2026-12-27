"""Screamer 2 archives (*.DAT): bounded reader shared with Screamer 1.

    [member data ...][directory: N x 32-byte entries][u32 directory size]
    entry: char name[16] XOR 0x3A, u32 offset, u32 packed, u32 size, u32 flags
           flags bit0 text member (.DTR), bit1 LZW (tools/lzw.py, 9..12-bit codes)

Supply an installation directory, ZIP or supported disc. The check command reads
without writing. Inventory and extraction require a new destination outside the source.

Archive naming (from the directory contents):
    GFX/MAPnRvc.DAT   track n graphics; R = H (hi-res 640x400 objects) / L (low-res);
                      v = 0 / 1 (two versions of the track's art, see the plan);
                      c = 1: 256 colours (MAPn.COL palette, .WLB, .SMG, PCX sky),
                          2: 65K colours (MAPn.HIC hi-colour palettes, 16-bit sky)
    GFX/CARSmvc.DAT   cars of class m (1..4), 5 models each (AUTO1..5 .3DX/.MLB/.COL)
    GFX/ENV*.DAT      environment-map textures (car reflections), per track / per car class
    DATA/MAPn.DAT     racing lines (.SPL), path (.PTH), cameras (.MCM), track data (.DTR)
    DATA/GAME.DAT, GEN.DAT, LOCAL.DAT   text records (cars, menus, effects)

    python -I tools\\s2\\s2dat.py list ARCHIVE
    python -I tools\\s2\\s2dat.py extract-all SOURCE OUTDIR    resource archives -> OUTDIR\\<SUBDIR>\\<NAME>\\members
    python -I tools\\s2\\s2dat.py inventory SOURCE OUT.csv    checked member inventory
    python -I tools\\s2\\s2dat.py check SOURCE                read-only, no outputs
"""

import argparse
import csv
import hashlib
from pathlib import Path
import re
import sys
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_scrdat as dat
from s2 import s2_media as media

RESOURCES = {'ANIMS', 'CONFIG', 'DATA', 'GFX'}
INPUT_ERRORS = (OSError, ValueError, zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError)


class ArchiveError(ValueError):
    """Diagnostics use validated resource names only."""


def required_members(key):
    """Expand the small discovery signatures for generation."""
    required = set(media.REQUIRED.get(key, ()))
    if re.fullmatch(r'GFX/CARS\d[01][12]\.DAT', key):
        palette = 'COL' if key.endswith('1.DAT') else 'HIC'
        required.update(f'AUTO{i}.{ext}' for i in range(1, 6) for ext in ('3DX', 'MLB', palette))
    match = re.fullmatch(r'GFX/(MAP\d+)[HL][01]([12])\.DAT', key)
    if match:
        required.update(match[1] + '.' + ext for ext in ('MMP', 'UNR', 'MLB',
                                                         'COL' if match[2] == '1' else 'HIC'))
    return required


def resource_entries(files, root):
    prefix = '' if root == '.' else root.casefold() + '/'
    entries = {}
    for key, entry in files.items():
        if not key.startswith(prefix) or not key.endswith('.dat'):
            continue
        folder, _, name = key[len(prefix):].partition('/')
        # Replay files (including DUMMY.DAT) are user state, never archive inputs.
        if folder.upper() not in RESOURCES:
            continue
        if not name.isascii():
            raise ArchiveError('Non-ASCII archive name')
        dat.member_name(name)
        archive = folder.upper() + '/' + name.upper()
        if archive in entries:
            raise ArchiveError('Duplicate archive identity')
        entries[archive] = entry
    missing = media.REQUIRED.keys() - entries.keys()
    if missing:
        raise ArchiveError('Missing required archive ' + min(missing))
    if sum(entry.size for entry in entries.values()) > dat.DEFAULT_LIMITS.total_bytes:
        raise ArchiveError('Archive input set too large')
    return entries


def inspect_set(entries):
    """Validate all directories and aggregate limits before decoding any member."""
    checked = {}
    total = count = 0
    for key, entry in sorted(entries.items()):
        try:
            data = media.read_entry(entry, media.MAX_DAT)
            members = dat.inspect(data)
        except INPUT_ERRORS as error:
            raise ArchiveError(f'{key}: invalid archive directory or extent') from error
        missing = required_members(key) - {m.name.upper() for m in members}
        if missing:
            raise ArchiveError(f'{key}: missing required member {min(missing)}')
        total += sum(m.size for m in members)
        count += len(members)
        if total > dat.DEFAULT_LIMITS.total_bytes or count > dat.DEFAULT_LIMITS.members:
            raise ArchiveError(f'{key}: aggregate decoded size or member count exceeded')
        checked[key] = (members, hashlib.sha256(data).digest())
    return checked


def process(entries, checked, staging=None):
    rows = []
    for key, (members, digest) in checked.items():
        try:
            data = media.read_entry(entries[key], media.MAX_DAT)
        except INPUT_ERRORS as error:
            raise ArchiveError(f"{key}: cannot reread archive") from error
        if hashlib.sha256(data).digest() != digest:
            raise ArchiveError(f'{key}: archive changed after validation')
        if staging:
            directory = staging / key[:-4]
            directory.mkdir(parents=True)
        for index, m in enumerate(members, 1):
            try:
                content = dat.unpack(data, m)
            except ValueError as error:
                raise ArchiveError(f'{key}: cannot decode member {index} ({m.name})') from error
            if staging:
                with (directory / m.name).open('xb') as stream:
                    stream.write(content)
            storage = ('text ' if m.flags & 1 else '') + ('lzw' if m.flags & 2 else 'stored')
            rows.append((key, m.name.upper(), Path(m.name).suffix.upper(), m.packed, m.size,
                         storage, content[:8].hex(), hashlib.sha256(content).hexdigest()))
    return rows


def run(source, target=None, *, select=None, extract=False):
    source = dat.checked_path(source)
    if extract and target is None:
        raise ArchiveError("Extraction requires an output directory")
    if target is not None:
        target = dat.checked_path(target)
        if target.exists() or target.is_relative_to(source) or source.is_relative_to(target):
            raise ArchiveError('Choose a new output outside the source')
    with media.open_media(source) as (files, disc_audio):
        result = media.identify(files, select, disc_audio)
        if result.selected is None:
            raise ArchiveError(result.message)
        entries = resource_entries(files, result.selected.root)
        checked = inspect_set(entries)
        if extract:
            with dat.Transaction(target, 'archives') as tx:
                rows = process(entries, checked, tx.staging)
                tx.commit()
        else:
            rows = process(entries, checked)
            if target:
                with target.open('x', newline='', encoding='utf-8') as stream:
                    writer = csv.writer(stream, lineterminator='\n')
                    writer.writerow(('archive', 'member', 'ext', 'packed', 'size', 'storage', 'magic', 'sha256'))
                    writer.writerows(rows)
        print(f'{len(checked)} archives, {len(rows)} members, CD audio {result.selected.audio}')
        return rows


def main():
    parser = argparse.ArgumentParser(description='Validate local Screamer 2 resources. Outputs must be new.')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('list').add_argument('source', type=Path)
    for name in ('check', 'inventory', 'extract-all'):
        p = commands.add_parser(name)
        p.add_argument('source', type=Path)
        p.add_argument('--select', help='Relative installation root when the source has multiple copies')
        if name != 'check':
            p.add_argument('target', type=Path)
        if name == 'inventory':
            p.add_argument('extracted', nargs='?', help='Legacy argument. Data is now checked directly.')
    args = parser.parse_args()
    try:
        if args.command == 'list':
            _, members, _ = dat.read_archive(args.source)
            for i, member in enumerate(members, 1):
                print(f'{i:4} {member.name:16} {member.packed:9} packed {member.size:9} decoded')
        else:
            run(args.source, getattr(args, 'target', None), select=args.select,
                extract=args.command == 'extract-all')
    except media.UnsafePath:
        parser.exit(1, 'Unsafe source path or conflicting file names.\n')
    except ArchiveError as error:
        parser.exit(1, f'Archive validation failed: {error}\n')
    except INPUT_ERRORS:
        parser.exit(1, 'Unable to read media or write the selected output.\n')


if __name__ == '__main__':
    main()
