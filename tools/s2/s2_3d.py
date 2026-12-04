"""Screamer 2 3D objects (.3DX models, objects inside .UNR track files).

Same mesh layout as Screamer 1 (tools/scr3d.py: counts, vertex / uv offsets, 16 painter's
face orders, name, 36-byte faces); only the object header is shorter:

    0x000 i32 radius
    0x010 i32 -1
    0x014 i32 block (part) count, at most 13
    0x018 i32 lod0[13]  block offsets (object relative, 0 = none)   Screamer 1: 65 entries
    0x04C i32 lod1[13]                                               at 0x018 / 0x11C / 0x220
    0x080 i32 lod2[13]
    0x0B4 i32 ?, 0x0B8 i32 ?, 0x0BC i32 -1, 0x0C0 i32 ?
    0x0C4 i32 a value per object, not an offset: 0 on cars, 200 / 300 / ... on track pieces
    0x0C8 first mesh (cars, most pieces)

UNR container unchanged: u32 data size, u32 count, u32 offsets[count], object data.
Validated by `check` on every .UNR and .3DX of the installed game (strict: vertex
offsets inside the vertex list, 3..4 vertices per face, sizes consistent).

    python -I tools\\s2\\s2_3d.py check DATDIR        every .UNR / .3DX under the extracted archives
    python -I tools\\s2\\s2_3d.py info FILE [N]
"""

import glob
import os
import struct
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import scr3d  # noqa: E402

LOD_TABLES = (0x018, 0x04C, 0x080)
LOD_ENTRIES = 13
EXTRA = 0x0C4

FormatError = scr3d.FormatError
Object3D = scr3d.Object3D
Mesh = scr3d.Mesh
Face = scr3d.Face


def parse_object(buf: bytes, obj: int = 0, end: int = None) -> Object3D:
    """One object at `obj`. Every block of the three LODs is parsed with Screamer 1's mesh
    reader; o.header holds the five words at 0xB4."""
    radius = struct.unpack_from("<i", buf, obj)[0]
    blocks = struct.unpack_from("<i", buf, obj + 0x14)[0]
    if not 0 <= blocks <= LOD_ENTRIES:
        raise FormatError("block count %d at 0x%X" % (blocks, obj))
    o = Object3D(radius, blocks)
    for t in LOD_TABLES:
        offs = struct.unpack_from("<%di" % LOD_ENTRIES, buf, obj + t)
        o.lods.append([scr3d.parse_mesh(buf, obj, off) for off in offs[:max(blocks, 1)] if off > 0])
    o.header = struct.unpack_from("<5i", buf, obj + 0xB4)
    return o


def parse_unr(buf: bytes):
    size, count = struct.unpack_from("<2I", buf, 0)
    offsets = struct.unpack_from("<%dI" % count, buf, 8)
    base = 8 + 4 * count
    if base + size != len(buf):
        raise FormatError("UNR size mismatch")
    return [parse_object(buf, base + off) for off in offsets]


def load_3dx(path):
    return parse_object(open(path, "rb").read())


def summary(o: Object3D) -> str:
    parts = []
    for i, lod in enumerate(o.lods):
        if lod:
            parts.append("lod%d %d blocks v%d f%d [%s]" % (
                i, len(lod), sum(len(m.vertices) for m in lod), sum(len(m.faces) for m in lod),
                " ".join(m.name for m in lod)))
    return "r=%d blocks=%d hdr=%s %s" % (o.radius, o.frames, o.header, "; ".join(parts))


def check(datdir):
    files = sorted(glob.glob(os.path.join(datdir, "**", "*.UNR"), recursive=True) +
                   glob.glob(os.path.join(datdir, "**", "*.3DX"), recursive=True))
    hdr = Counter()
    bad = 0
    nobj = 0
    for f in files:
        try:
            buf = open(f, "rb").read()
            objs = parse_unr(buf) if f.upper().endswith(".UNR") else [parse_object(buf)]
        except Exception as e:  # noqa: BLE001 - report and go on
            print("FAIL %s: %r" % (os.path.relpath(f, datdir), e))
            bad += 1
            continue
        nobj += len(objs)
        for o in objs:
            h = o.header
            hdr[h] += 1
    print("%d files, %d objects, %d failures" % (len(files), nobj, bad))
    for k, v in hdr.most_common(12):
        print("  header 0xB4.. %s: %d" % (k, v))
    return bad


def main():
    if sys.argv[1] == "check":
        sys.exit(1 if check(sys.argv[2]) else 0)
    path = sys.argv[2]
    buf = open(path, "rb").read()
    if path.upper().endswith(".UNR"):
        objs = parse_unr(buf)
        n = int(sys.argv[3]) if len(sys.argv) > 3 else 5
        print("%s: %d objects" % (path, len(objs)))
        for i, o in enumerate(objs[:n]):
            print("  %3d %s" % (i, summary(o)))
    else:
        print("%s: %s" % (path, summary(parse_object(buf))))


if __name__ == "__main__":
    main()
