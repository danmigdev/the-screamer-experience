"""Reads and writes the engine's .scrm track files (format v5, see export_track.py).

    from scrm_io import load_scrm, save_scrm
    s = load_scrm("work/MAP1.scrm")
    s.paths[0]          # numpy array (n, 4): x, y, z (metres), bank (rad, + = right side lower)
    s.track_range()     # (first index, index count) of the track part
    s.surf              # surfaces.SurfData of the SURF chunk (None without one): s.surf.face_ids
                        # = surface entry per track triangle, s.surf.entries = the table
    save_scrm(s, "out.scrm")                 # VEG1 left out (geometry may have changed)
    s.blend             # raw BLND layer table, preserved with its encoded vertices
    save_scrm(s, "out.scrm", trailing=True)  # with VEG1 (callers that keep it), SURF and BLND

Chunks after the racing lines: VEG1 (vegetation), SURF (road surfaces), then BLND (terrain layers).
save_scrm writes SURF again with its per-face ids re-aligned to the current track part: triangles
that existed at load keep their id (matched by their vertex triple), new ones take their
material's entry. BLND is preserved independently of the optional VEG1 geometry.
"""

import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import surfaces  # noqa: E402

VERTEX_DTYPE = np.dtype([
    ("pos", "<f4", (3,)), ("normal", "<f4", (3,)), ("uv", "<f4", (2,)),
    ("color", "<u4"), ("pattern", "<u4"), ("tex_base", "<u4"), ("tex_size", "<u4"),
])
assert VERTEX_DTYPE.itemsize == 48

PART_KIND_TRACK = 0


class Scrm:
    """In-memory .scrm: header values, parts, vertices (structured array), indices, atlas
    bytes and racing lines."""

    def __init__(self):
        self.version = 5
        self.atlas_w = self.atlas_h = 0
        self.sky_row = 0
        self.fog = (0.0, 0.0, 0.0)
        self.sky_top = (0.0, 0.0, 0.0)
        self.parts = []      # [name, index start, index count, kind, owner, offset (3), radius]
        self.vertices = np.zeros(0, VERTEX_DTYPE)
        self.indices = np.zeros(0, np.uint32)
        self.atlas = b""
        self.paths = []      # [np.ndarray (n, 4) float32]
        # Chunks after the racing lines (feat/vegetation's VEG1: tree prototypes, placements in
        # world space, grass triangles). Read but not written back by save_scrm: a track whose
        # geometry was changed (mirrored, reversed, rebuilt) would carry trees in the wrong
        # places, and without the chunk the engine draws the classic 3D plants, which are part
        # of the track mesh.
        self.trailing = b""
        self.surf = None     # surfaces.SurfData (SURF chunk), re-aligned and written by save_scrm
        self.blend = b""    # BLND layer table stays with the vertices, even when VEG1 is omitted

    def track_range(self):
        for name, start, count, kind, *_ in self.parts:
            if kind == PART_KIND_TRACK:
                if start < 0 or count < 0 or count % 3 or start > len(self.indices) or count > len(self.indices) - start:
                    raise ValueError("invalid track index range")
                if np.any(self.indices[start:start + count] >= len(self.vertices)):
                    raise ValueError("invalid track vertex index")
                return start, count
        raise ValueError("no track part")


def load_scrm(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"SCRM":
        raise ValueError("%s: not a .scrm file" % path)
    s = Scrm()
    s.version = struct.unpack_from("<I", data, 4)[0]
    if s.version != 5:
        raise ValueError("%s: .scrm version %d, expected 5" % (path, s.version))
    nv, ni, nparts, s.atlas_w, s.atlas_h, npaths = struct.unpack_from("<6I", data, 8)
    s.sky_row = struct.unpack_from("<I", data, 32)[0]
    vals = struct.unpack_from("<6f", data, 36)
    s.fog, s.sky_top = vals[:3], vals[3:]
    p = 60
    for _ in range(nparts):
        name = data[p:p + 32].split(b"\0", 1)[0].decode("latin-1")
        start, count, kind, owner, ox, oy, oz, radius = struct.unpack_from("<4I4f", data, p + 32)
        s.parts.append([name, start, count, kind, owner, (ox, oy, oz), radius])
        p += 64
    s.vertices = np.frombuffer(data, VERTEX_DTYPE, nv, p).copy()
    p += nv * 48
    s.indices = np.frombuffer(data, np.uint32, ni, p).copy()
    p += ni * 4
    n_atlas = s.atlas_w * s.atlas_h * 4
    s.atlas = data[p:p + n_atlas]
    p += n_atlas
    for _ in range(npaths):
        n = struct.unpack_from("<I", data, p)[0]
        p += 4
        s.paths.append(np.frombuffer(data, np.float32, n * 4, p).reshape(n, 4).copy())
        p += n * 16
    if p != len(data):
        if data[p:p + 4] not in (b"VEG1", b"SURF", b"BLND"):
            raise ValueError("%s: %d trailing bytes" % (path, len(data) - p))
        keep = []
        for tag, off, size in surfaces.walk_chunks(data, p):
            if tag == "SURF":
                s.surf = surfaces.decode(data, off)[0]
            elif tag == "BLND":
                s.blend = data[off:off + size]
            else:
                keep.append(data[off:off + size])
        s.trailing = b"".join(keep)
        if s.surf is not None:
            start, count = s.track_range()
            if s.surf.track_start != start or s.surf.track_tris * 3 != count:
                raise ValueError("SURF track range does not match the track part")
            s.surf.tri_keys = s.indices[start:start + count].reshape(-1, 3).copy()
    return s


def surf_chunk(s):
    """The SURF chunk of s for its current track part (b"" without one)."""
    if s.surf is None:
        return b""
    start, count = s.track_range()
    tris = s.indices[start:start + count].reshape(-1, 3)
    sd = s.surf
    ids = surfaces.realign(sd, tris, s.vertices)
    out = surfaces.SurfData(sd.game, sd.default_tyre, start, len(tris), sd.entries, ids, sd.materials)
    return surfaces.encode(out)


def save_scrm(s, path, trailing=False):
    # Validate/remap SURF before opening a destination that may be the source file.
    encoded_surf = surf_chunk(s)
    if trailing and s.trailing:
        if any(tag != "VEG1" for tag, _, _ in surfaces.walk_chunks(s.trailing, 0)):
            raise ValueError("only VEG1 belongs in s.trailing; use s.surf and s.blend")
    if s.blend and surfaces.blnd_size(s.blend) != len(s.blend):
        raise ValueError("extra bytes after BLND layer table")
    with open(path, "wb") as f:
        f.write(b"SCRM" + struct.pack("<I", 5))
        f.write(struct.pack("<6I", len(s.vertices), len(s.indices), len(s.parts), s.atlas_w, s.atlas_h,
                            len(s.paths)))
        f.write(struct.pack("<I", s.sky_row))
        f.write(struct.pack("<6f", *s.fog, *s.sky_top))
        for name, start, count, kind, owner, offset, radius in s.parts:
            f.write(name.encode()[:31].ljust(32, b"\0") +
                    struct.pack("<4I4f", start, count, kind, owner, *offset, radius))
        f.write(np.ascontiguousarray(s.vertices, VERTEX_DTYPE).tobytes())
        f.write(np.ascontiguousarray(s.indices, np.uint32).tobytes())
        f.write(s.atlas)
        for p in s.paths:
            p = np.ascontiguousarray(p, np.float32)
            f.write(struct.pack("<I", len(p)))
            f.write(p.tobytes())
        if trailing:
            f.write(s.trailing)
        f.write(encoded_surf)
        f.write(s.blend)


def path_length(p):
    """Length (m) of a closed racing line."""
    d = np.diff(np.vstack([p[:, :3], p[:1, :3]]), axis=0)
    return float(np.sqrt((d * d).sum(1)).sum())
