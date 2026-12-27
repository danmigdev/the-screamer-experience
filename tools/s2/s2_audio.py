"""Read-only inventory of Screamer 2 sound references and optional disc indexes.

    python -I tools/s2/s2_audio.py SOURCE [--select RELATIVE_ROOT]

Only the selected edition's text metadata is decoded. No samples, songs or
programs are loaded for playback. An invalid companion index fails the check
but still reports the bank. Missing optional tracks leave unassigned slots.
Keep inventory results local.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import zipfile
import zlib

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lzw
import safe_scrdat
from s2 import s2_disc, s2_media


TABLES = ('GAME.DTR', 'MENU.DTR') + tuple(f'AMBIENT{i}.DTR' for i in range(7))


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
            text = lzw.decode(text, entry.size, strict_limit=True)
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


def _samples(rows, raw):
    if len(rows) % 2:
        raise ValueError('Incomplete sound reference')
    seen = set()
    samples = []
    for record, fmt in zip(rows[::2], rows[1::2]):
        if len(record) != 5 or len(fmt) != 4 or not record[0].startswith('s'):
            raise ValueError('Malformed sound reference')
        name = record[0][1:].upper()
        if name not in raw:
            raise ValueError('Missing RAW member')
        index, size = raw[name]
        sample, loop_length, repeats, volume = (_number(x, 'x') for x in record[1:])
        rate, bits, channel_code, format_code = (_number(x, 'd') for x in fmt)
        if sample in seen or not 0 <= sample <= 65535:
            raise ValueError('Invalid or duplicate sample ID')
        seen.add(sample)
        if not 0 < rate <= 192000 or bits != 8 or channel_code != 0 or format_code != 0:
            raise ValueError('Unsupported RAW declaration')
        if not 0 <= loop_length <= size or not -1 <= repeats <= 65535 or not 0 <= volume <= 65535:
            raise ValueError('Invalid sample loop or level')
        samples.append(dict(id=sample, member=index, bytes=size, rate_hz=rate, bits=bits,
                            channel_code=channel_code, format_code=format_code,
                            loop_length=loop_length, loop_count=repeats, volume=volume))
    return samples


def sound_bank(data):
    members = _directory(data)
    raw = {}
    for index, (name, entry) in enumerate(members.items()):
        if name.endswith('.RAW'):
            if entry.flags != 0:
                raise ValueError('Expected stored RAW samples')
            raw[name] = index, entry.size
    tables = {name: _samples(_section(data, members, name, 'SOUND_DATA'), raw) for name in TABLES}
    # The historical car inventory identifies the first eight GAME rows as
    # engine references. Preserve the observed order without assigning cars.
    engines = [row['member'] for row in tables['GAME.DTR'][:8]]
    if len(engines) < 8:
        raise ValueError('Incomplete engine references')
    referenced = {row['member'] for rows in tables.values() for row in rows}
    return dict(raw_members=len(raw), referenced_members=len(referenced),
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
    if type(size) is not int:
        raise ValueError('Invalid disc byte count')
    _, starts = s2_disc.parse_cue(cue)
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


def _disc(source, files, prefix, disc_audio, state, order):
    def unavailable(reason):
        return dict(status=reason, tracks=[], slots=[None] * len(order))

    if state != 'indexed':
        return unavailable(state)
    if disc_audio is not None:
        # A standalone disc has already passed #347's data-track check.
        path = Path(source)
        cue = path if path.suffix.casefold() == '.cue' else s2_media._sibling(path, path.stem + '.cue')
        data = s2_media.read_entry(s2_media._file(cue), s2_media.MAX_CUE)
        image, _ = s2_disc.parse_cue(data)
        size = s2_media._sibling(cue, image).stat().st_size
    else:
        # For an installation, inspect only the companion CUE and BIN size.
        # The catalog has already checked path safety and uniqueness.
        parent = prefix.rstrip('/').rpartition('/')[0]
        folders = {prefix.rstrip('/'), prefix + 'cd', (parent + '/' if parent else '') + 'cd'}
        cue, = [name for name in files if name.endswith('.cue') and name.rpartition('/')[0] in folders]
        data = s2_media.read_entry(files[cue], s2_media.MAX_CUE)
        image, _ = s2_disc.parse_cue(data)
        folder, sep, _ = cue.rpartition('/')
        image_entry = files.get(folder + sep + image.casefold())
        if not image_entry:
            return unavailable('missing')
        size = image_entry.size
    try:
        return disc_index(order, data, size)
    except ValueError:
        # A companion can pass the intake size check but place its first
        # audio index inside the required data descriptor.
        return unavailable('invalid')


def inventory(source, select=None):
    """Read one selected source. Never combine tables from separate installations."""
    with s2_media.open_media(source) as (files, disc_audio):
        result = s2_media.identify(files, select, disc_audio)
        if not result.selected:
            raise ValueError(result.message)
        root = result.selected.root
        prefix = '' if root == '.' else root.casefold() + '/'

        def read(name):
            return s2_media.read_entry(files[prefix + name], s2_media.MAX_DAT)

        bank = sound_bank(read('data/sound.dat'))
        order = disc_order(read('data/game.dat'))
        disc = _disc(source, files, prefix, disc_audio, result.selected.audio, order)
        setup = {}
        if prefix + 'config/setup.dat' in files:
            names = _directory(read('config/setup.dat'))
            setup = Counter(Path(name).suffix for name in names if name.endswith(('.BNK', '.HMP', '.RAW')))
        # Standard CD-DA format. Indexes alone cannot establish that a companion
        # image contains this edition or that the referenced tracks are audible.
        disc.update(sectors_per_second=75, rate_hz=44100, channels=2, bits=16,
                    data_track_checked=disc_audio == 'indexed')
        return dict(bank=bank, disc_order=order, disc=disc, setup_only=setup)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--select')
    args = parser.parse_args()
    try:
        report = inventory(args.source, args.select)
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
