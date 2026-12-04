r"""Flipbooks: the original's animated scenery textures (multi-frame .MLB records) for the engine.

The original (STARTH.EXE, see docs/plans/20261129_194617_waterfalls.md) picks the frame of every
face of a multi-frame material as
    frame = frame_count * phase >> 14,  texels = record[8 + 4 * frame]
with phase = the game's global animation clock & 0x3FFF for scenery: clock = 65535 x a sawtooth that
advances 0.3 per second, so every animated scenery texture runs through all its frames 1.2
times a second. Frames repeat in some records (a held frame, a ping-pong): the record's
sequence is kept as it is.

Exported (tools/export_track.py; every export: tracks, generated tracks, course legs, S2):
  * one atlas row per animated material after everything else in the atlas (the frame table):
        texel 0 'ANM1' (0x314D4E41), 1 frame-0 texBase, 2 texSize, 3 frame count n,
        4 + k: texBase of frame k - texBase of frame 0 (int32)       each texel = u32 as RGBA8
  * the faces of the track (not the cars: their lamp frames are switched by the engine) get the
    vertex colour alpha 253 and RGB = row of the table - texBase / 256 (16 bits) | (n - 1) << 16:
    the shader finds the table from texBase (also in a staged atlas page) and adds the frame's
    offset. Ground fill made from such a material keeps frame 0 (its alpha is the fill's 254).
  * the waterfall faces (tools/waterfalls.py, pattern 10) keep their table row: the engine
    turns them back into the flipbook with --original-anim.
Frames are in the atlas already (the atlas is the .MLB); nothing is copied.

    python tools\flipbook.py list MLB      the animated materials of a track (frames, sequence)
"""

import struct
import sys

MAGIC = 0x314D4E41      # 'ANM1'
FLIPBOOK_ALPHA = 253    # vertex colour alpha of a flipbook face (254 = ground fill, 255 = plain)
SHADE_FLAG = 0x4000     # baked shading uses the vertex colour: never a flipbook
# At least this many different frames: Screamer 1's scenery animations all have more; Screamer 2's
# materials with fewer frames are switched by the game (the start lights, a barrier, lights,
# lightning), not run by the clock.
MIN_DISTINCT = 4
ATLAS_WIDTH = 256
MAX_FRAMES = ATLAS_WIDTH - 4  # One row, including its four metadata texels.


def atlas_sequence(atlas, base, size, colour):
    """Validate an exported ANM1 row before any HD-frame extraction."""
    view = memoryview(atlas)
    if view.ndim != 3 or view.shape[1:] != (ATLAS_WIDTH, 4) or view.itemsize != 1:
        raise ValueError('invalid flipbook atlas layout')
    if not 0 <= base <= 0xFFFFFFFF or not 0 <= size <= 0xFFFFFFFF or colour >> 24 != FLIPBOOK_ALPHA:
        raise ValueError('invalid flipbook vertex metadata')
    row = (base >> 8) + (colour & 0xFFFF)
    if row >= view.shape[0]:
        raise ValueError('flipbook table is outside the atlas')
    raw = view.cast('B')
    start = row * ATLAS_WIDTH * 4
    magic, first, packed, count = struct.unpack_from('<4I', raw, start)
    if (magic, first, packed) != (MAGIC, base, size) or not 2 <= count <= MAX_FRAMES:
        raise ValueError('invalid flipbook table header')
    if count != ((colour >> 16) & 255) + 1:
        raise ValueError('flipbook vertex/table frame counts differ')
    width, height = (size & 0xFFFF) + 1, (size >> 16) + 1
    if width > ATLAS_WIDTH:
        raise ValueError('invalid flipbook texture width')
    offsets = struct.unpack_from('<' + str(count) + 'i', raw, start + 16)
    if offsets[0] != 0:
        raise ValueError('flipbook frame zero does not match its key')
    sequence = []
    for delta in offsets:
        address = base + delta
        if address < 0 or address + (height - 1) * ATLAS_WIDTH + width > row * ATLAS_WIDTH:
            raise ValueError('flipbook frame overlaps or exceeds its table')
        sequence.append((address, size))
    return sequence


def frames(mlb, off):
    """Frame texel offsets of the material at byte `off` (the record's sequence), or None when it
    has fewer than MIN_DISTINCT different frames or malformed metadata."""
    if not isinstance(off, int) or off < 0 or off + 16 > len(mlb):
        return None
    mtype, rec, w, h = struct.unpack_from("<4i", mlb, off)
    if mtype == 128 or rec <= 0 or rec + 8 > len(mlb):
        return None
    # Dimensions are inclusive maxima; u must fit the atlas stride, v the packed size.
    if not (0 <= w < ATLAS_WIDTH and 0 <= h <= 0xFFFF):
        return None
    n = struct.unpack_from("<i", mlb, rec)[0]
    end = rec + 8 + 4 * n
    if not 2 <= n <= MAX_FRAMES or end > len(mlb):
        return None
    if rec < off + 16 and end > off:
        return None
    bases = list(struct.unpack_from("<%di" % n, mlb, rec + 8))
    last_texel = h * ATLAS_WIDTH + w
    if len(set(bases)) < MIN_DISTINCT or any(b < 0 or b + last_texel >= len(mlb) for b in bases):
        return None
    return bases


class Flipbooks:
    """Animated materials met while the track is emitted (Materials.lookup), their tables."""

    def __init__(self, mlb):
        self.mlb = mlb
        self.tables = {}   # (texBase of frame 0, texSize) -> frame bases (sequence)
        self.order = []
        self.rows = {}     # key -> atlas row of its table (finish)

    def register(self, mat_offset, base, size):
        f = frames(self.mlb, mat_offset)
        if f is None or f[0] != base:
            return False
        w, h = struct.unpack_from("<2i", self.mlb, mat_offset + 8)
        if not isinstance(base, int) or not isinstance(size, int) or size != w | (h << 16):
            return False
        key = (base, size)
        if key in self.tables:
            return self.tables[key] == f
        self.tables[key] = f
        self.order.append(key)
        return True

    def has(self, base, size):
        return (base, size) in self.tables

    def finish(self, vertices, first_row, atlas_w=256):
        """Table rows (RGBA8 bytes) starting at atlas row first_row, and the vertex colours of
        the flipbook faces pointed at them. Returns (bytes, rows, faces' vertices patched).
        Invalid table placement raises ValueError before modifying vertices or rows."""
        if not isinstance(atlas_w, int) or atlas_w != ATLAS_WIDTH:
            raise ValueError("flipbook tables require a 256-texel atlas width")
        if not isinstance(first_row, int) or not 0 <= first_row <= 0xFFFFFFFF:
            raise ValueError("invalid flipbook table row")
        for j, key in enumerate(self.order):
            row = first_row + j
            delta = row - (key[0] >> 8)
            if row > 0xFFFFFFFF or not 0 <= delta <= 0xFFFF:
                raise ValueError("flipbook table row offset does not fit 16 bits")
            if not 2 <= len(self.tables[key]) <= MAX_FRAMES:
                raise ValueError("flipbook frame count does not fit one atlas row")
        out = bytearray()
        for j, key in enumerate(self.order):
            row = [0] * atlas_w
            f = self.tables[key]
            row[0], row[1], row[2], row[3] = MAGIC, key[0], key[1], len(f)
            for k, b in enumerate(f):
                row[4 + k] = (b - key[0]) & 0xFFFFFFFF
            out += struct.pack("<%dI" % atlas_w, *row)
            self.rows[key] = first_row + j
        patched = 0
        for i, v in enumerate(vertices):
            c = v[3]
            if (c >> 24) != FLIPBOOK_ALPHA:
                continue
            key = (v[5], v[6])
            pat = v[4]
            if key not in self.rows or (pat & 0xFF) not in (5, 6) or (pat & SHADE_FLAG):
                vertices[i] = v[:3] + ((c & 0xFFFFFF) | (255 << 24),) + v[4:]
                continue
            delta = self.rows[key] - (key[0] >> 8)
            n = len(self.tables[key])
            vertices[i] = v[:3] + ((delta & 0xFFFF) | ((n - 1) << 16) | (FLIPBOOK_ALPHA << 24),) + v[4:]
            patched += 1
        return bytes(out), len(self.order), patched

    def summary(self, offsets_by_key=None):
        parts = []
        for key in self.order:
            f = self.tables[key]
            parts.append("%d:%dx%d %d frames (%d different)" % (
                key[0], (key[1] & 0xFFFF) + 1, (key[1] >> 16) + 1, len(f), len(set(f))))
        return "%d animated material(s)%s" % (len(self.order), (": " + ", ".join(parts)) if parts else "")


def phase_frame(n, t):
    """The original's frame at time t (s): (n * (clock & 0x3FFF)) >> 14, the game's global animation
    clock = 65535 x frac(0.3 t)."""
    clock = (0.3 * t) % 1.0
    phase = int(clock * 65535.0) & 0x3FFF
    return (n * phase) >> 14


def main():
    if len(sys.argv) < 3 or sys.argv[1] != "list":
        print(__doc__)
        return
    mlb = open(sys.argv[2], "rb").read()
    end, off = len(mlb), 0
    while off < end:
        rec = struct.unpack_from("<i", mlb, off + 4)[0] if off + 8 <= len(mlb) else 0
        if 0 < rec < end:
            end = rec
        f = frames(mlb, off)
        if f:
            mtype, _, w, h = struct.unpack_from("<4i", mlb, off)
            ids = {}
            seq = "".join("%x" % ids.setdefault(b, len(ids)) if len(ids) < 16 else "+" for b in f)
            print("mat 0x%04X type %3d %3dx%-3d %3d frames (%2d different) %s" % (
                off, mtype, w + 1, h + 1, len(f), len(set(f)), seq))
        off += 16


if __name__ == "__main__":
    main()
