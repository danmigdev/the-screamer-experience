"""Screamer 3D object format (.3DX models and the objects inside .UNR track files).

Object (offsets relative to the object start):
    0x000 i32 radius
    0x010 i32 (-1)
    0x014 i32 block count
    0x018 i32 lod0[65]   block (mesh) offsets, 0 = none. Blocks are PARTS of the object:
    0x11C i32 lod1[65]   a car has body centre / front / rear, four tyres, four hub discs
    0x220 i32 lod2[65]   and lights, each placed by its position record
Mesh at offset B:
    B+0x00 i32 radius        B+0x0C i32 position record offset (object relative):
                             i32 at +16 = part position (x, y, z) in object coordinates
    B+0x10 i32 vertex count  B+0x14 i32 face count
    B+0x18 i32 flags (0x200 body, 0x1 tyre, 0x800 hub, 0x2000 reflective)
    B+0x1C i32 vertex offset (object relative)
    B+0x24 i32 uv offset (object relative, -1 = none)
    B+0x28 i32 order[16]     painter's-algorithm face orders (B relative)
    B+0x68 char name[8]      B+0x78 faces[face count], 36 bytes each
Vertex: int16 x, y, z (list terminated by 32767 x3).  UV: u16 u, v, w per vertex.
Face (36 bytes):
    +0 u16 a   +2 u16 flat colour (palette index, used by material type 128)
    +4 u16 material (byte offset into the .MLB table)
    +6 u16 n   +8 u16 vtx[5] (byte offsets into the vertex list, closed loop)
    +20 i32 nx, ny, nz (1.14 fixed point)   +32 i32 d
"""

import struct
import sys
from dataclasses import dataclass, field

LOD_TABLES = (0x018, 0x11C, 0x220)


@dataclass
class Face:
    material: int
    colour: int  # flat colour (palette index), +0x02
    a: int
    indices: list
    normal: tuple
    d: int


@dataclass
class Mesh:
    name: str
    radius: int
    flags: int
    vertices: list
    uvs: list
    faces: list
    position: tuple = (0, 0, 0)  # part position in object coordinates
    # Painter's-algorithm face orders of the original renderer (one per view direction),
    # as face indices in drawing order: a later face is drawn over an earlier one.
    orders: list = field(default_factory=list)


@dataclass
class Object3D:
    radius: int
    frames: int
    lods: list = field(default_factory=list)  # lods[l][frame] -> Mesh


class FormatError(Exception):
    pass


def parse_mesh(buf: bytes, obj: int, b: int) -> Mesh:
    radius, _, _, posoff, nverts, nfaces, flags, voff, _, uvoff = struct.unpack_from("<10i", buf, obj + b)
    if not (0 < nverts < 20000 and 0 <= nfaces < 20000):
        raise FormatError("bad counts %d/%d at 0x%X" % (nverts, nfaces, obj + b))
    position = (0, 0, 0)
    if 0 < posoff and obj + posoff + 28 <= len(buf):
        position = struct.unpack_from("<3i", buf, obj + posoff + 16)
    name = buf[obj + b + 0x68: obj + b + 0x70].split(b"\0", 1)[0].decode("latin-1")
    verts = [struct.unpack_from("<3h", buf, obj + voff + i * 6) for i in range(nverts)]
    uvs = []
    if uvoff > 0:
        uvs = [struct.unpack_from("<3H", buf, obj + uvoff + i * 6) for i in range(nverts)]
    faces = []
    for k in range(nfaces):
        p = obj + b + 0x78 + k * 36
        a, colour, mat, n = struct.unpack_from("<4H", buf, p)
        if not (3 <= n <= 4):
            raise FormatError("face %d of %s has %d vertices" % (k, name, n))
        idx = struct.unpack_from("<%dH" % n, buf, p + 8)
        if any(i % 6 or i // 6 >= nverts for i in idx):
            raise FormatError("face %d of %s: bad vertex offsets %s" % (k, name, idx))
        nx, ny, nz, d = struct.unpack_from("<4i", buf, p + 20)
        faces.append(Face(mat, colour, a, [i // 6 for i in idx], (nx, ny, nz), d))
    # Face order lists: 16 B-relative offsets to int16 lists of B-relative face offsets,
    # terminated by -1.
    orders = []
    for off in struct.unpack_from("<16i", buf, obj + b + 0x28):
        if off <= 0 or obj + b + off + 2 > len(buf):
            continue
        lst, p = [], obj + b + off
        while p + 2 <= len(buf) and len(lst) <= nfaces:
            fo = struct.unpack_from("<h", buf, p)[0]
            p += 2
            if fo < 0:
                break
            k = (fo - 0x78) // 36
            if (fo - 0x78) % 36 == 0 and 0 <= k < nfaces:
                lst.append(k)
        if lst:
            orders.append(lst)
    return Mesh(name, radius, flags, verts, uvs, faces, position, orders)


def parse_object(buf: bytes, obj: int = 0) -> Object3D:
    radius = struct.unpack_from("<i", buf, obj)[0]
    frames = struct.unpack_from("<i", buf, obj + 0x14)[0]
    o = Object3D(radius, frames)
    for t in LOD_TABLES:
        offs = struct.unpack_from("<65i", buf, obj + t)
        lod = []
        for f in range(max(frames, 1)):
            if offs[f] > 0:
                lod.append(parse_mesh(buf, obj, offs[f]))
        o.lods.append(lod)
    return o


def wheel_pivots(o: Object3D) -> dict:
    """The wheel pivots of a car model, as tools/export_track.py places the car's wheels: {corner: (x, y, z)} in object
    coordinates, the corner 'f' (front, z < 0) or 'b', then 'l' (left, x > 0) or 'r'. The blocks placed off the origin
    are the wheels' (tyres and hub discs); a corner's pivot is the position of its tyre block (flag 0x1), else of its
    first block. Identity guards compare an exported car's wheels with the pivots of the user's own model."""
    corners = {}
    for block in (o.lods[0] if o.lods else []):
        x, _, z = block.position
        if tuple(block.position) != (0, 0, 0):
            corners.setdefault(("f" if z < 0 else "b") + ("l" if x > 0 else "r"), []).append(block)
    return {corner: tuple(next((b for b in blocks if b.flags & 0x1), blocks[0]).position)
            for corner, blocks in sorted(corners.items())}


def parse_unr(buf: bytes):
    """Returns the list of objects of a .UNR track file."""
    size, count = struct.unpack_from("<2I", buf, 0)
    offsets = struct.unpack_from("<%dI" % count, buf, 8)
    base = 8 + 4 * count
    if base + size != len(buf):
        raise FormatError("UNR size mismatch")
    return [parse_object(buf, base + off) for off in offsets]


def summary(o: Object3D) -> str:
    parts = []
    for i, lod in enumerate(o.lods):
        if lod:
            m = lod[0]
            parts.append("lod%d %s v%d f%d x%d" % (i, m.name, len(m.vertices), len(m.faces), len(lod)))
    return "r=%d frames=%d " % (o.radius, o.frames) + ", ".join(parts)


def main():
    path = sys.argv[1]
    buf = open(path, "rb").read()
    if path.upper().endswith(".UNR"):
        objs = parse_unr(buf)
        tv = sum(len(o.lods[0][0].vertices) for o in objs if o.lods[0])
        tf = sum(len(o.lods[0][0].faces) for o in objs if o.lods[0])
        print("%s: %d objects, lod0 %d vertices, %d faces" % (path, len(objs), tv, tf))
        for i, o in enumerate(objs[:int(sys.argv[2]) if len(sys.argv) > 2 else 5]):
            print("  %3d %s" % (i, summary(o)))
    else:
        print("%s: %s" % (path, summary(parse_object(buf))))


if __name__ == "__main__":
    main()
