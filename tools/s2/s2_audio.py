"""Read-only inventory of Screamer 2 sound references and optional disc indexes.

    python -I tools/s2/s2_audio.py SOURCE [--select RELATIVE_ROOT]

Only the selected edition's text metadata is decoded. No samples, songs or
programs are loaded for playback. An invalid companion index fails the check
but still reports the bank. Missing optional tracks leave unassigned slots.
Slots describe the declared index only. The data-track check applies to a
standalone source, never to a size-only companion. CD-DA format values are
standard parameters. No inventory result verifies playback. Keep it local.
"""
import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from functools import partial
from hashlib import sha256
import json
import mmap
import os
from pathlib import Path
import re
import stat
import sys
import zipfile
import zlib

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lzw
import safe_scrdat
from s2 import s2_disc, s2_media


TABLES = ('GAME.DTR', 'MENU.DTR') + tuple(f'AMBIENT{i}.DTR' for i in range(7))


@contextmanager
def _mapped_bank(path, size):
    """Expose the real archive to the directory validator without copying its payload."""
    path = s2_media._local(path)
    with path.open('rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != size:
            raise ValueError('Bank changed before inspection')
        with mmap.mmap(stream.fileno(), size, access=mmap.ACCESS_READ) as data:
            yield data
        after = s2_media._local(path).stat()
        if not os.path.samestat(info, after) or after.st_size != size or after.st_mtime_ns != info.st_mtime_ns:
            raise ValueError('Bank changed during inspection')


def _bank_entries(folder, files, views):
    # Keep intake's checked names, size budgets and DAT inspector. Both
    # discovery and inventory can read the original directory through a view.
    opened = {}

    def read(entry):
        if entry.name not in opened:
            opened[entry.name] = views.enter_context(_mapped_bank(folder / entry.name, entry.size))
        return opened[entry.name]

    entries = files.copy()
    for key, entry in files.items():
        if '/'.join(key.split('/')[-2:]) in ('data/sound.dat', 'data/game.dat', 'config/setup.dat'):
            entries[key] = s2_media.Entry(entry.name, entry.size, partial(read, entry))
    return entries


def _directory(data):
    """Keep the original directory order for private inventory references."""
    return {entry.name.upper(): entry for entry in safe_scrdat.inspect(data)}


def _section(data, members, name, section):
    """Read one bounded text list. RAW, HMP and BNK members never go to the decoder."""
    entry = members.get(name)
    if not entry or not entry.flags & 1 or max(entry.size, entry.packed) > 256 << 10:
        raise ValueError('Missing or unsupported sound table')
    text = data[entry.offset:entry.offset + entry.packed]
    if entry.flags & 2:
        try:
            # The decoder stops at the limit even when another literal follows.
            # One byte of lookahead catches overflow at an exact code boundary.
            text = lzw.decode(text, entry.size + 1, strict_limit=True)
        except lzw.LzwError as exc:
            raise ValueError('Invalid compressed sound table') from exc
    if len(text) != entry.size:
        raise ValueError('Incorrect sound table length')
    rows = []
    reading = found = False
    for line in text.decode('latin-1').splitlines():
        fields = line.partition('*')[0].split()
        if fields == [section]:
            if found:
                raise ValueError('Duplicate sound list')
            reading = found = True
        elif reading and fields == ['END_LIST']:
            reading = False
        elif reading and fields:
            rows.append(fields)
    if reading or not rows:
        raise ValueError('Missing or unterminated sound list')
    return rows


def _number(token, tag):
    pattern = r'x-?[0-9a-fA-F]{1,8}' if tag == 'x' else r'd[0-9]{1,9}'
    if not re.fullmatch(pattern, token):
        raise ValueError('Invalid sound field')
    return int(token[1:], 16 if tag == 'x' else 10)


class UnresolvedSample(ValueError):
    """Only the fixed table name and row number are safe to report."""


def _samples(table, rows, raw):
    if len(rows) % 2:
        raise ValueError('Incomplete sound reference')
    seen = set()
    samples = []
    for row, (record, fmt) in enumerate(zip(rows[::2], rows[1::2]), 1):
        if len(record) != 5 or len(fmt) != 4 or not record[0].startswith('s'):
            raise ValueError('Malformed sound reference')
        # DAT names are ASCII. Latin-1 case folding can alias a different name.
        name = record[0][1:]
        if not name.isascii() or name.upper() not in raw:
            raise UnresolvedSample(f'Unresolved RAW reference in {table} row {row}')
        index, size = raw[name.upper()]
        sample, loop_length, repeats, volume = (_number(x, 'x') for x in record[1:])
        rate, bits, channel_code, format_code = (_number(x, 'd') for x in fmt)
        if sample in seen or not 0 <= sample <= 65535:
            raise ValueError('Invalid or duplicate sample ID')
        seen.add(sample)
        if not 0 < rate <= 192000 or bits != 8 or channel_code != 0 or format_code != 0:
            raise ValueError('Unsupported RAW declaration')
        if not 0 <= loop_length <= size or not -1 <= repeats <= 65535 or not 0 <= volume <= 65535:
            raise ValueError('Invalid sample loop or level')
        # A length alone does not establish a loop start or audible behaviour.
        extent = 'zero' if not loop_length else 'full' if loop_length == size else 'partial'
        samples.append(dict(id=sample, member=index, bytes=size, rate_hz=rate, bits=bits,
                            channel_code=channel_code, format_code=format_code,
                            loop_length=loop_length, loop_extent=extent, loop_count=repeats, volume=volume))
    return samples


def sound_bank(data):
    members = _directory(data)
    raw = {}
    ranges = {}
    for index, (name, entry) in enumerate(members.items()):
        if name.endswith('.RAW'):
            if entry.flags != 0:
                raise ValueError('Expected stored RAW samples')
            raw[name] = index, entry.size
            ranges[index] = dict(member=index, first_byte=entry.offset,
                                 end_byte_exclusive=entry.offset + entry.size, references=[])
    tables = {}
    for name in TABLES:
        rows = _samples(name, _section(data, members, name, 'SOUND_DATA'), raw)
        tables[name] = rows
        for row in rows:
            ranges[row['member']]['references'].append(dict(table=name, id=row['id']))
    # The historical car inventory identifies the first eight GAME rows as
    # engine references. Preserve the observed order without assigning cars.
    engines = [row['member'] for row in tables['GAME.DTR'][:8]]
    if len(engines) < 8:
        raise ValueError('Incomplete engine references')
    referenced = sum(bool(span['references']) for span in ranges.values())
    return dict(raw_members=len(raw), referenced_members=referenced, raw_ranges=list(ranges.values()),
                engine_references=engines, tables=tables)


def _audio_tracks(order):
    # Track one contains computer data. Never treat it as missing audio.
    tracks = list(order)
    if any(type(number) is not int or not 2 <= number <= 99 for number in tracks):
        raise ValueError('Invalid audio track number')
    return tracks


def disc_order(game):
    rows = _section(game, _directory(game), 'MISC.DTR', 'CD_TRACKS')
    order = [_number(item, 'd') for row in rows for item in row]
    if len(order) != 7:
        raise ValueError('Invalid disc order')
    return _audio_tracks(order)


def disc_index(order, cue, size):
    """Use physical INDEX 01 offsets. A declared PREGAP adds no bytes to the BIN."""
    order = _audio_tracks(order)
    if type(size) is not int or not 0 < size <= s2_media.MAX_SOURCE:
        raise ValueError('Invalid disc byte count')
    if not isinstance(cue, (bytes, bytearray)) or not 0 < len(cue) <= s2_media.MAX_CUE:
        raise ValueError('Invalid cue byte count')
    _, starts = s2_disc.parse_cue(cue)
    # The intake parser ignores virtual gaps. Two declarations for the
    # same track are ambiguous even when the physical starts are valid.
    seen_gap = False
    for line in cue.decode('latin-1').splitlines():
        directive = line.lstrip().upper()
        if directive.startswith('TRACK'):
            seen_gap = False
        elif directive.startswith('PREGAP'):
            if seen_gap:
                raise ValueError('Repeated track pregap')
            seen_gap = True
    sectors, partial = divmod(size, 2352)
    # Even the minimum supported ISO must include its descriptor at LBA 16.
    data_end = starts[1] if len(starts) > 1 else sectors
    if partial or sectors <= starts[-1] or data_end <= 16:
        raise ValueError('Truncated or partial disc sector')
    tracks = []
    for number, (start, end) in enumerate(zip(starts[1:], starts[2:] + [sectors]), 2):
        tracks.append(dict(number=number, first_sector=start, sectors=end-start))
    indexes = {track['number'] for track in tracks}
    slots = [number if number in indexes else None for number in order]
    status = 'indexed' if tracks else 'missing'
    if tracks and None in slots:
        status = 'missing-tracks'
    return dict(status=status, tracks=tracks, slots=slots)


def _standalone_metadata(path, selected=None):
    cue = path if path.suffix.casefold() == '.cue' else s2_media._sibling(path, path.stem + '.cue')
    data = s2_media.read_entry(s2_media._file(cue), s2_media.MAX_CUE)
    if selected is not None and data != selected[0]:
        raise ValueError('Disc index changed during inspection')
    image, _ = s2_disc.parse_cue(data)
    if path.suffix.casefold() == '.bin' and image.casefold() != path.name.casefold():
        raise ValueError('Disc index no longer matches the selected image')
    size = s2_media._file(s2_media._sibling(cue, image)).size
    if selected is not None and size != selected[1]:
        raise ValueError('Disc size changed during inspection')
    return data, size


def _companion_entries(files):
    # Intake may check multiple installations before one is selected. Keep
    # a digest per sheet it actually reads, without loading unrelated CUEs.
    seen = {}

    def read(entry):
        data = entry.read()
        digest = sha256(data).digest()
        if seen.setdefault(entry.name, digest) != digest:
            raise ValueError('Companion index changed during inspection')
        return data

    return {key: s2_media.Entry(entry.name, entry.size, partial(read, entry)) if key.endswith('.cue') else entry
            for key, entry in files.items()}


def _companion_metadata(files, prefix, directory):
    # For an installation, inspect only the companion CUE and BIN size.
    # The catalog has already checked path safety and uniqueness.
    parent = prefix.rstrip('/').rpartition('/')[0]
    folders = {prefix.rstrip('/'), prefix + 'cd', (parent + '/' if parent else '') + 'cd'}
    cues = [name for name in files if name.endswith('.cue') and name.rpartition('/')[0] in folders]
    if not cues:
        return None, None
    cue, = cues
    data = s2_media.read_entry(files[cue], s2_media.MAX_CUE)
    image, _ = s2_disc.parse_cue(data)
    folder, sep, _ = cue.rpartition('/')
    image_entry = files.get(folder + sep + image.casefold())
    if image_entry is None:
        return data, None
    if directory is not None and s2_media._file(directory / image_entry.name).size != image_entry.size:
        raise ValueError('Companion size changed during inspection')
    return data, image_entry.size


def _disc(source, files, prefix, disc_audio, state, order, selected=None, directory=None):
    def unavailable(reason):
        return dict(status=reason, tracks=[], slots=[None] * len(order))

    # Intake also calls a data-only pair missing. Recheck a companion
    # or a selected standalone sheet. A plain ISO has no sheet to check.
    data_only = state == 'missing' and (disc_audio is None or selected is not None)
    if state != 'indexed' and not data_only:
        return unavailable(state)
    try:
        if disc_audio is not None:
            data, size = _standalone_metadata(Path(source), selected)
        else:
            data, size = _companion_metadata(files, prefix, directory)
        if size is None:
            return unavailable('missing' if data_only else 'invalid')
        index = disc_index(order, data, size)
        if (index['status'] == 'missing') != data_only:
            return unavailable('invalid')
        return index
    except (OSError, ValueError, zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError):
        # A damaged or changed companion must not discard the bank report.
        return unavailable('invalid')


def inventory(source, select=None):
    """Read one selected source. Never combine tables from separate installations."""
    # Intake verifies a standalone data track but returns no CUE identity.
    # Compare its metadata before and after the check, without reading audio.
    selected = None
    path = Path(source)
    directory = s2_media._local(path).is_dir()
    if path.suffix.casefold() in ('.cue', '.bin') and not directory:
        selected = _standalone_metadata(path)
    with s2_media.open_media(source) as (files, disc_audio), ExitStack() as views:
        if directory:
            files = _bank_entries(path, files, views)
        if disc_audio is None:
            files = _companion_entries(files)
        result = s2_media.identify(files, select, disc_audio)
        if not result.selected:
            raise ValueError(result.message)
        root = result.selected.root
        prefix = '' if root == '.' else root.casefold() + '/'

        def read(name):
            return s2_media.read_entry(files[prefix + name], s2_media.MAX_DAT)

        bank = sound_bank(read('data/sound.dat'))
        order = disc_order(read('data/game.dat'))
        disc = _disc(source, files, prefix, disc_audio, result.selected.audio, order, selected,
                     directory=path if directory else None)
        setup = {}
        if prefix + 'config/setup.dat' in files:
            names = _directory(read('config/setup.dat'))
            setup = Counter(Path(name).suffix for name in names if name.endswith(('.BNK', '.HMP', '.RAW')))
        # A standalone source passes intake's data-track checks even when
        # no audio is indexed. A ZIP or folder supplies only companion metadata.
        disc.update(sectors_per_second=75, rate_hz=44100, channels=2, bits=16, format_source='cd-da-standard',
                    data_track_checked=disc_audio is not None,
                    index_validated=disc['status'] in ('indexed', 'missing-tracks'),
                    playback_verified=False)
        return dict(bank=bank, disc_order=order, disc=disc, setup_only=setup)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--select')
    args = parser.parse_args()
    try:
        report = inventory(args.source, args.select)
    except UnresolvedSample as exc:
        print(exc, file=sys.stderr)
        return 1
    except (OSError, ValueError, zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError):
        print('Check the selected Screamer 2 data, sound tables and disc index.', file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    if report['disc']['status'] == 'invalid':
        print('Invalid disc index. Check the CUE and matching BIN.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
