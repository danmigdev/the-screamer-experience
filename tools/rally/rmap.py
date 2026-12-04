"""Screamer Rally track layout (.MMP): Screamer 1's grid (tools/scrmap.py) with lists of
different record sizes.

    u32 rows[256]          file offsets of row tables, -1 = empty
    row:  u32 cells[256]   file offsets of cells, -1 = empty
    cell: u32 list_ptr[5], u32 list_count[5]
    list 0  64-byte instances, road pieces      (object, flag, x, y, z, 0, angle, 0, -1, ...)
    list 1  64-byte instances, scenery          (same layout)
    list 2  12-byte records: i32 x, y, z         road centre points
    list 3  28-byte records                      wall segments (7 x i32)
    list 4  4-byte records                       i32 references (visibility / neighbour lists)
Record sizes measured from the gaps between consecutive lists on all seven tracks.

    python -I tools\\rally\\rmap.py MAPn.MMP [OBJECT_COUNT]
"""

import collections
import os
import struct
import sys
from dataclasses import dataclass

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)),
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]

RECORD_SIZE = (64, 64, 12, 28, 4)


@dataclass(frozen=True)
class Instance:
    """Same fields as scrmap.Instance, so scrtrack.transform and the exporter accept it."""
    obj: int
    x: int
    y: int
    z: int
    angle: int
    raw: tuple
    list_index: int
    cell: tuple


def cells(buf):
    rows = struct.unpack_from("<256i", buf, 0)
    for r, ro in enumerate(rows):
        if ro == -1:
            continue
        if not 0 <= ro <= len(buf) - 1024:
            raise ValueError("row %d offset %d out of range" % (r, ro))
        for c, co in enumerate(struct.unpack_from("<256i", buf, ro)):
            if co == -1:
                continue
            if not 0 <= co <= len(buf) - 40:
                raise ValueError("cell %d,%d offset %d out of range" % (r, c, co))
            yield r, c, struct.unpack_from("<5i", buf, co), struct.unpack_from("<5i", buf, co + 20)


def parse(buf):
    """Returns (instances, centre points, walls, refs). Instances are de-duplicated by record
    offset (a record is listed in every cell it overlaps)."""
    inst, centres, walls, refs = [], [], [], []
    seen = set()
    for r, c, ptrs, cnts in cells(buf):
        for li in range(5):
            n, p0, size = cnts[li], ptrs[li], RECORD_SIZE[li]
            if n <= 0:
                continue
            if not (0 <= p0 and p0 + n * size <= len(buf)):
                raise ValueError("cell %d,%d list %d: %d x %d bytes at %d out of range" % (r, c, li, n, size, p0))
            for k in range(n):
                p = p0 + k * size
                if li <= 1:
                    if p in seen:
                        continue
                    seen.add(p)
                    raw = struct.unpack_from("<16i", buf, p)
                    inst.append(Instance(raw[0], raw[2], raw[3], raw[4], raw[6], raw, li, (r, c)))
                elif li == 2:
                    if ("c", p) in seen:
                        continue
                    seen.add(("c", p))
                    centres.append(struct.unpack_from("<3i", buf, p))
                elif li == 3:
                    if ("w", p) in seen:
                        continue
                    seen.add(("w", p))
                    walls.append(struct.unpack_from("<7i", buf, p))
                else:
                    refs.append(((r, c), struct.unpack_from("<i", buf, p)[0]))
    return inst, centres, walls, refs


def main():
    buf = open(sys.argv[1], "rb").read()
    nobj = int(sys.argv[2]) if len(sys.argv) > 2 else None
    inst, centres, walls, refs = parse(buf)
    print("%d instances (list 0: %d, list 1: %d), %d centre points, %d wall records, %d refs" % (
        len(inst), sum(1 for i in inst if i.list_index == 0), sum(1 for i in inst if i.list_index == 1),
        len(centres), len(walls), len(refs)))
    for f in range(16):
        vals = [i.raw[f] for i in inst]
        cnt = collections.Counter(vals)
        print("  field %2d: min %9d max %9d distinct %5d  common %s" % (
            f, min(vals), max(vals), len(cnt), cnt.most_common(4)))
    if nobj is not None:
        bad = [i for i in inst if not 0 <= i.obj < nobj]
        print("  object refs out of range: %d" % len(bad))
    if walls:
        for f in range(7):
            vals = [w[f] for w in walls]
            print("  wall field %d: min %9d max %9d distinct %d" % (f, min(vals), max(vals), len(set(vals))))
    rv = [v for _, v in refs]
    if rv:
        print("  refs: min %d max %d distinct %d" % (min(rv), max(rv), len(set(rv))))


if __name__ == "__main__":
    main()
