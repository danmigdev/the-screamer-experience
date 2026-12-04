"""Screamer .DAT archive reader.

Archive layout (from STARTH.EXE sub_04C128):
    [member data ...][directory: N x 32-byte entries][u32 directory size]
Directory entry (32 bytes):
    char name[16]   XOR 0x3A, NUL terminated after decoding; empty name ends the list
    u32  offset     absolute file offset of the member data
    u32  packed     bytes stored in the file
    u32  size       unpacked size
    u32  flags      bit0: text member, bit1: compressed

    tools\\.venv\\Scripts\\python tools\\scrdat.py list game\\Screamer\\SCREAMER\\DATA\\MAP1.DAT
    tools\\.venv\\Scripts\\python tools\\scrdat.py extract ARCHIVE OUTDIR
    tools\\.venv\\Scripts\\python tools\\scrdat.py extract-all GAMEDIR OUTDIR
"""

import argparse
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lzw


@dataclass
class Member:
    name: str
    offset: int
    packed: int
    size: int
    flags: int

    @property
    def text(self): return bool(self.flags & 1)

    @property
    def compressed(self): return bool(self.flags & 2)


def read_directory(data: bytes):
    dir_size = struct.unpack_from("<I", data, len(data) - 4)[0]
    start = len(data) - 4 - dir_size
    if start < 0 or dir_size % 32 != 0:
        raise ValueError("not a Screamer archive (dir size %d)" % dir_size)
    members = []
    for p in range(start, start + dir_size, 32):
        raw = bytes(b ^ 0x3A for b in data[p:p + 16])
        name = raw.split(b"\0", 1)[0].decode("latin-1")
        if not name:
            break
        offset, packed, size, flags = struct.unpack_from("<4I", data, p + 16)
        members.append(Member(name, offset, packed, size, flags))
    return members


def member_data(data: bytes, m: Member) -> bytes:
    raw = data[m.offset:m.offset + m.packed]
    if m.compressed:
        out = lzw.decode(raw, m.size)
        if len(out) != m.size:
            raise ValueError("%s: decoded %d bytes, expected %d" % (m.name, len(out), m.size))
        return out
    return raw


def extract(path: str, out_dir: str) -> int:
    """Extract to a new directory only, through the bounded untrusted-data boundary."""
    from safe_scrdat import extract as safe_extract
    return len(safe_extract(path, out_dir)['members'])


def main():
    from safe_scrdat import extract as safe_extract, extract_all, read_archive
    parser = argparse.ArgumentParser(description='Inspect or safely extract S1 DAT archives; outputs must be new.')
    parser.add_argument('command', choices=('list', 'extract', 'extract-all', 'raw'))
    parser.add_argument('path')
    parser.add_argument('output', nargs='?')
    args = parser.parse_args()
    if args.command != 'list' and args.output is None:
        parser.error('Extraction requires a new output directory')
    try:
        if args.command == 'extract-all':
            for name, result in extract_all(args.path, args.output).items():
                print('%-12s %3d members' % (name, len(result['members'])))
        elif args.command in ('extract', 'raw'):
            result = safe_extract(args.path, args.output, raw=args.command == 'raw')
            print('%d members extracted' % len(result['members']))
        else:
            data, members, _ = read_archive(args.path)
            print('%s: %d members, file %d bytes' % (args.path, len(members), len(data)))
            for m in members:
                print('  %-16s off 0x%07X packed %8d size %8d flags 0x%X' %
                      (m.name, m.offset, m.packed, m.size, m.flags))
    except (OSError, ValueError) as error:
        parser.exit(1, 'DAT operation failed: '+str(error)+'\n')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
