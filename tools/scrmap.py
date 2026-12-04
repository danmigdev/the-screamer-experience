"""Screamer track layout (.MMP): the spatial grid of the track's placed objects.

    u32 rows[256]                    file offsets of row tables, -1 = empty
    row:  u32 cells[256]             file offsets of cells, -1 = empty
    cell: u32 list_ptr[5]            file offsets of instance lists
          u32 list_count[5]
    instance record (64 bytes): i32 object (index into the .UNR object list),
          i32 ?, i32 x, y, z, i32 ?, i32 angle, ...

    tools\\.venv\\Scripts\\python tools\\scrmap.py work\\extract\\MAP1H MAP1
"""

import os
import struct
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Instance:
    obj: int
    x: int
    y: int
    z: int
    angle: int
    raw: tuple
    list_index: int
    cell: tuple


def parse_mmp(buf: bytes):
    instances = []
    seen = set()
    rows = struct.unpack_from("<256i", buf, 0)
    for r, roff in enumerate(rows):
        if roff == -1:
            continue
        cells = struct.unpack_from("<256i", buf, roff)
        for c, coff in enumerate(cells):
            if coff == -1:
                continue
            ptrs = struct.unpack_from("<5i", buf, coff)
            counts = struct.unpack_from("<5i", buf, coff + 20)
            for li in range(5):
                for k in range(counts[li]):
                    p = ptrs[li] + k * 64
                    raw = struct.unpack_from("<16i", buf, p)
                    if p in seen:
                        continue
                    seen.add(p)
                    instances.append(Instance(raw[0], raw[2], raw[3], raw[4], raw[6], raw, li, (r, c)))
    return instances


def main():
    d, name = sys.argv[1], sys.argv[2]
    inst = parse_mmp(open(os.path.join(d, name + ".MMP"), "rb").read())
    print("%d instances" % len(inst))
    for i in range(16):
        vals = [x.raw[i] for x in inst]
        print("  field %2d: min %8d max %8d distinct %d" % (i, min(vals), max(vals), len(set(vals))))
    for li in range(5):
        print("  list %d: %d instances" % (li, sum(1 for x in inst if x.list_index == li)))


if __name__ == "__main__":
    main()
