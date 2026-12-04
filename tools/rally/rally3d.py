"""Screamer Rally 3D objects (.3DX models, objects inside .UNR track files).

Same mesh and face layout as Screamer 1 (tools/scr3d.py), with a shorter object header:
    0x000 i32 radius
    0x010 i32 (-1)
    0x014 i32 block count
    0x018 i32 lod0[13]   block (mesh) offsets, 0 = none (Screamer 1: 65 slots)
    0x04C i32 lod1[13]
    0x080 i32 lod2[13]
    0x0B4 i32 (-1)
    0x0C8 first mesh (usually)
Mesh: as Screamer 1, plus +0x20 i32 offset of per-vertex normals (3 x i32 per vertex, 1.14
fixed point; -1 = none: track pieces have none, car bodies have them for shading).

    python -I tools\\rally\\rally3d.py FILE.3DX|FILE.UNR [N]
"""

import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)),
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]

import scr3d  # noqa: E402

SLOTS = 13
LOD_TABLES = (0x018, 0x018 + 4 * SLOTS, 0x018 + 8 * SLOTS)


def parse_normals(buf, obj, b, nverts):
    noff = struct.unpack_from("<i", buf, obj + b + 0x20)[0]
    if noff <= 0 or obj + noff + nverts * 12 > len(buf):
        return []
    return [tuple(v / 16384.0 for v in struct.unpack_from("<3i", buf, obj + noff + 12 * k)) for k in range(nverts)]


def parse_object(buf: bytes, obj: int = 0, normals=False) -> scr3d.Object3D:
    radius = struct.unpack_from("<i", buf, obj)[0]
    blocks = struct.unpack_from("<i", buf, obj + 0x14)[0]
    if not 0 <= blocks <= SLOTS:
        raise scr3d.FormatError("object at 0x%X: %d blocks" % (obj, blocks))
    o = scr3d.Object3D(radius, blocks)
    for t in LOD_TABLES:
        offs = struct.unpack_from("<%di" % SLOTS, buf, obj + t)
        lod = []
        for f in range(max(blocks, 1)):
            if offs[f] > 0:
                m = scr3d.parse_mesh(buf, obj, offs[f])
                if normals:
                    m.normals = parse_normals(buf, obj, offs[f], len(m.vertices))
                lod.append(m)
        o.lods.append(lod)
    return o


def parse_unr(buf: bytes):
    size, count = struct.unpack_from("<2I", buf, 0)
    offsets = struct.unpack_from("<%dI" % count, buf, 8)
    base = 8 + 4 * count
    if base + size != len(buf):
        raise scr3d.FormatError("UNR size mismatch")
    return [parse_object(buf, base + off) for off in offsets]


def main():
    path = sys.argv[1]
    buf = open(path, "rb").read()
    if path.upper().endswith(".UNR"):
        objs = parse_unr(buf)
        tv = sum(len(m.vertices) for o in objs for m in o.lods[0])
        tf = sum(len(m.faces) for o in objs for m in o.lods[0])
        print("%s: %d objects, lod0 %d vertices, %d faces" % (path, len(objs), tv, tf))
        for i, o in enumerate(objs[:int(sys.argv[2]) if len(sys.argv) > 2 else 5]):
            print("  %4d %s" % (i, scr3d.summary(o)))
    else:
        o = parse_object(buf, normals=True)
        print("%s: radius %d, %d blocks" % (path, o.radius, o.frames))
        for li, lod in enumerate(o.lods):
            for m in lod:
                print("  lod%d %-8s flags 0x%04X v%4d f%4d pos %s normals %d" % (
                    li, m.name, m.flags, len(m.vertices), len(m.faces), m.position, len(getattr(m, "normals", []))))


if __name__ == "__main__":
    main()
