"""Reads the realistic-vegetation data back from an exported .scrm (VEG1 chunk) for checks and
statistics on the CPU: vertices, indices, atlas, paths and the chunk.

    python tools\\veg_scrm.py work\\agent_vegetation\\MAP1.scrm      prints a summary
"""

import struct
import sys

import numpy as np

VERTEX = np.dtype([("pos", "<f4", 3), ("normal", "<f4", 3), ("uv", "<f4", 2), ("color", "<u4"),
                   ("pattern", "<u4"), ("texBase", "<u4"), ("texSize", "<u4")])


def load(path):
    b = open(path, "rb").read()
    if b[:4] != b"SCRM":
        raise SystemExit("not a .scrm: " + path)
    version = struct.unpack_from("<I", b, 4)[0]
    nv, ni, nparts, aw, ah, npaths = struct.unpack_from("<6I", b, 8)
    o = 8 + 24 + 4 + 24
    parts = []
    for k in range(nparts):
        name = b[o:o + 32].split(b"\0")[0].decode()
        s, n, kind, owner = struct.unpack_from("<4I", b, o + 32)
        parts.append((name, s, n, kind, owner))
        o += 64
    V = np.frombuffer(b, VERTEX, nv, o)
    o += 48 * nv
    I = np.frombuffer(b, "<u4", ni, o)
    o += 4 * ni
    atlas = np.frombuffer(b, np.uint8, aw * ah * 4, o).reshape(ah, aw, 4)
    o += aw * ah * 4
    paths = []
    for _ in range(npaths):
        n = struct.unpack_from("<I", b, o)[0]
        o += 4
        w = 4 if version >= 5 else 3
        paths.append(np.frombuffer(b, "<f4", n * w, o).reshape(n, w))
        o += 4 * w * n
    veg = parse_veg(b, o) if b[o:o + 4] == b"VEG1" else None
    return {"V": V, "I": I, "parts": parts, "atlas": atlas, "paths": paths, "veg": veg}


def parse_veg(b, o):
    assert b[o:o + 4] == b"VEG1"
    o += 8
    nl, ls = struct.unpack_from("<2I", b, o)
    o += 8
    layers = list(struct.unpack_from("<%dI" % nl, b, o))
    o += 4 * nl
    vs, vc = struct.unpack_from("<2I", b, o)
    o += 8
    npr = struct.unpack_from("<I", b, o)[0]
    o += 4
    protos = []
    for _ in range(npr):
        kind, s0, c0, s1, c1 = struct.unpack_from("<5I", b, o)
        cx, cy, cz, r, h = struct.unpack_from("<5f", b, o + 20)
        protos.append({"kind": kind, "lod0": (s0, c0), "lod1": (s1, c1), "centre": (cx, cy, cz), "radius": r, "height": h})
        o += 40
    ni = struct.unpack_from("<I", b, o)[0]
    o += 4
    inst = np.frombuffer(b, np.dtype([("pos", "<f4", 3), ("cos", "<f4"), ("sin", "<f4"), ("scale", "<f4"),
                                      ("proto", "<u4"), ("tint", "<u4")]), ni, o)
    o += 32 * ni
    wind = np.frombuffer(b, np.uint8, vc * 8, o).reshape(vc, 8)
    o += 8 * vc
    cs, cc = struct.unpack_from("<2I", b, o)
    o += 8
    ng = struct.unpack_from("<I", b, o)[0]
    o += 4
    grass = np.frombuffer(b, "<u4", ng, o)
    o += 4 * ng
    wd = struct.unpack_from("<4f", b, o)
    return {"layers": layers, "layer_size": ls, "vertex_start": vs, "vertex_count": vc, "protos": protos,
            "instances": inst, "wind": wind, "classic": (cs, cc), "grass": grass, "wind_default": wd}


def main():
    d = load(sys.argv[1])
    v = d["veg"]
    print("%s: %d vertices, %d triangles, atlas %s" % (sys.argv[1], len(d["V"]), len(d["I"]) // 3, d["atlas"].shape))
    if v is None:
        print("  no VEG1 chunk")
        return
    print("  VEG1: %d layers, %d prototypes, %d plants, %d vegetation vertices, classic %d tris, %d grass tris, "
          "wind %s" % (len(v["layers"]), len(v["protos"]), len(v["instances"]), v["vertex_count"], v["classic"][1] // 3,
                       len(v["grass"]), tuple(round(x, 2) for x in v["wind_default"])))


if __name__ == "__main__":
    main()
