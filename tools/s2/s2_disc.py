"""Read-only ISO 9660 and single-file MODE1/2352 support for S2 media discovery."""
from dataclasses import dataclass
import re
from typing import Callable


@dataclass(frozen=True)
class Entry:
    name: str
    size: int
    read: Callable[[], bytes] | None = None  # None for directories


class UnsafePath(ValueError):
    pass


def check_part(part):
    """Names must mean one ordinary Windows path component on every host."""
    if (not part or part.endswith((' ', '.')) or re.search(r'[<>:"/\\|?*\x00-\x1f]', part)
            or re.fullmatch(r'con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³]',
                            part.split('.')[0].rstrip(), re.I)):
        raise UnsafePath


def parse_cue(data):
    """Return a sibling BIN name and track starts. Reject unmeasured layouts."""
    name = None
    starts = []
    for line in data.decode('latin-1').splitlines():
        line = line.strip()
        if not line or line.upper().startswith('REM '):
            continue
        file = re.fullmatch(r'FILE\s+"([^"]+)"\s+BINARY', line, re.I)
        track = re.fullmatch(r'TRACK\s+(\d{1,2})\s+(\S+)', line, re.I)
        index = re.fullmatch(r'(INDEX\s+01|PREGAP)\s+(\d{1,3}):([0-5]\d):(\d\d)', line, re.I)
        if file and name is None:
            name = file[1]
            check_part(name)
            if not name.lower().endswith('.bin'):
                raise ValueError
        elif track and name and int(track[1]) == len(starts) + 1 and None not in starts:
            if track[2].upper() != ('AUDIO' if starts else 'MODE1/2352'):
                raise ValueError
            starts.append(None)
        elif index and starts and starts[-1] is None and int(index[4]) < 75:
            if index[1].upper() == 'PREGAP':
                continue
            sector = (int(index[2]) * 60 + int(index[3])) * 75 + int(index[4])
            if (len(starts) == 1 and sector != 0) or (len(starts) > 1 and sector <= starts[-2]):
                raise ValueError
            starts[-1] = sector
        else:
            raise ValueError
    if not starts or starts[-1] is None:
        raise ValueError
    return name, starts


def _both(data, offset, width=4):
    """ISO 9660 stores both byte orders. A mismatch indicates a damaged record."""
    little = int.from_bytes(data[offset:offset+width], 'little')
    if little != int.from_bytes(data[offset+width:offset+2*width], 'big'):
        raise ValueError
    return little


def entries(stream, size, tracks=None):
    """Yield names and lazy bounded reads. Never walk into the optional audio tracks."""
    stride = 2352 if tracks else 2048
    sectors, remainder = divmod(size, stride)
    if remainder or (tracks and tracks[-1] >= sectors):
        raise ValueError
    if tracks and len(tracks) > 1:
        sectors = tracks[1]

    def read(lba, length):
        if length < 0 or lba * 2048 + length > sectors * 2048:
            raise ValueError
        stream.seek(lba * stride)
        if not tracks:
            data = stream.read(length)
            if len(data) != length:
                raise ValueError
            return data
        data = bytearray()
        while len(data) < length:
            raw = stream.read(stride)
            if len(raw) != stride or raw[:12] != b'\0' + b'\xff' * 10 + b'\0' or raw[15] != 1:
                raise ValueError
            data.extend(raw[16:2064])
        return bytes(data[:length])

    volume = read(16, 2048)
    if volume[:7] != b'\x01CD001\x01' or _both(volume, 128, 2) != 2048:
        raise ValueError
    if not 16 < _both(volume, 80) <= sectors:
        raise ValueError
    sectors = _both(volume, 80)
    root = volume[156:190]
    if root[0] != 34 or not root[25] & 2 or root[32:] != b'\x01\0':
        raise ValueError
    pending = [('', _both(root, 2), _both(root, 10))]
    seen = set()
    budget = 4 << 20
    while pending:
        path, sector, length = pending.pop()
        if sector in seen or not 0 < length <= budget:
            raise ValueError
        seen.add(sector)
        budget -= length
        directory = read(sector, length)
        pos = 0
        while pos < length:
            n = directory[pos]
            if not n:
                pos += 2048 - pos % 2048
                continue
            record = directory[pos:pos+n]
            if n < 34 or len(record) != n or pos % 2048 + n > 2048 or 33 + record[32] > n:
                raise ValueError
            pos += n
            name = record[33:33+record[32]]
            if name in (b'\0', b'\x01'):
                continue
            part = name.decode('ascii').removesuffix(';1')
            check_part(part)
            full = path + part
            start, count = _both(record, 2), _both(record, 10)
            if (record[1] or record[25] & 128 or record[26:28] != b'\0\0'
                    or start * 2048 + count > sectors * 2048):
                raise ValueError
            if record[25] & 2:
                pending.append((full + '/', start, count))
                yield Entry(full, 0)
            else:
                yield Entry(full, count, lambda a=start, b=count: read(a, b))
