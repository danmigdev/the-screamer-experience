"""Repacks a Screamer Rally material library into a compact .MLB-like buffer and its RGBA atlas
rows, so a track, its sky, the vegetation layers and the five cars fit the engine's 256 x 16384
atlas (Rally textures are up to 255 x 255; one track's library alone has more rows than the atlas).

The result is an ordinary Screamer 1 style library (same table, same record layout, texel
offsets rewritten, max u / max v shrunk for downscaled materials): every tool written for
Screamer 1 (export_track.Materials, vegetation3d, props3d, ground_fill, veg_export) works on it
unchanged. Faces keep their material offsets; UVs are normalised (0..255) so a downscaled
material only changes its texel extent.

Colours: the atlas rows come from the 65k-colour library when it is given (per-material
RGB565 palettes from the .HIC; same table order and texture sizes as the 256-colour library,
checked per material), else from the 256-colour library and its .COL palette. Downscaling
averages colours (premultiplied by coverage); the 8-bit buffer keeps every second texel.
"""

import math
import struct

import numpy as np

MAT_FLAT = 128


def rgb565(raw):
    raw = raw.astype(np.int32)
    return np.stack([((raw >> 11) & 31) * 255 // 31, ((raw >> 5) & 63) * 255 // 63, (raw & 31) * 255 // 31],
                    axis=-1).astype(np.uint8)


class Library:
    """A material library: the 8-bit .MLB (16-byte table), its palette (256, 3), and optionally
    the 65k .MLB (32-byte table) with its .HIC palettes."""

    def __init__(self, mlb8, pal8, mlb16=None, hic=None, label=""):
        self.mlb8, self.pal8, self.label = mlb8, np.asarray(pal8, np.uint8).reshape(256, 3), label
        self.mats = self._table(mlb8, 16)
        self.mlb16 = mlb16
        self.hic = None
        self.mats16 = None
        if mlb16 is not None and hic is not None:
            nbytes = struct.unpack_from("<i", hic, 0)[0]
            self.hic = rgb565(np.frombuffer(hic, "<u2", offset=8, count=nbytes // 2)).reshape(-1, 256, 3)
            self.mats16 = self._table(mlb16, 32)
        bases = [b for m in self.mats for b in m["frames"]]
        self.texel_start = min(bases) if bases else len(mlb8)

    @staticmethod
    def _table(data, entry):
        first = None
        k = 0
        mats = []
        while (k + 1) * entry <= len(data):
            if first is not None and k * entry >= first:
                break
            mtype, rec, mu, mv = struct.unpack_from("<4i", data, k * entry)
            pal = struct.unpack_from("<i", data, k * entry + 16)[0] if entry == 32 else 0
            frames = []
            if rec > 0 and rec + 8 <= len(data):
                first = rec if first is None else min(first, rec)
                if mtype != MAT_FLAT:
                    n = struct.unpack_from("<i", data, rec)[0]
                    if 1 <= n <= 256 and rec + 8 + 4 * n <= len(data):
                        frames = list(struct.unpack_from("<%di" % n, data, rec + 8))
            mats.append(dict(offset=k * entry, type=mtype, rec=rec, w=mu + 1, h=mv + 1, pal=pal, frames=frames))
            k += 1
        return mats

    def index_of(self, offset):
        return offset // 16

    # -- texels ---------------------------------------------------------------------------

    @staticmethod
    def _rect(data, base, w, h):
        if base < 0 or w <= 0 or h <= 0 or base + (h - 1) * 256 + w > len(data):
            return None
        a = np.frombuffer(data, np.uint8, count=(h - 1) * 256 + w, offset=base)
        return np.concatenate([a, np.zeros(256 - w, np.uint8)]).reshape(h, 256)[:, :w]

    def rgba(self, k, j, w, h):
        """RGBA texels of frame j of material k (65k when available and matching)."""
        m = self.mats[k]
        if self.mats16 is not None and k < len(self.mats16):
            m16 = self.mats16[k]
            if m16["w"] >= w and m16["h"] >= h and j < len(m16["frames"]):
                t = self._rect(self.mlb16, m16["frames"][j], w, h)
                p = m16["pal"] // 512
                if t is not None and 0 <= p < len(self.hic):
                    rgb = self.hic[p][t]
                    return np.dstack([rgb, np.where(t == 0, 0, 255).astype(np.uint8)]), "65k"
        t = self._rect(self.mlb8, m["frames"][j], w, h)
        if t is None:
            return None, None
        return np.dstack([self.pal8[t], np.where(t == 0, 0, 255).astype(np.uint8)]), "256"

    # -- packing ------------------------------------------------------------------------------

    def rects(self, used_offsets):
        """{old base: [w, h, [(material index, frame index)]]} of the used materials."""
        out = {}
        for k, m in enumerate(self.mats):
            if m["offset"] not in used_offsets or not m["frames"] or m["type"] == MAT_FLAT:
                continue
            for j, b in enumerate(m["frames"]):
                r = out.setdefault(b, [m["w"], m["h"], []])
                r[0], r[1] = max(r[0], m["w"]), max(r[1], m["h"])
                r[2].append((k, j))
        # Rects reaching past the data are clipped (they read zeros in the original as well).
        for b, r in out.items():
            while r[1] > 1 and b + (r[1] - 1) * 256 + r[0] > len(self.mlb8):
                r[1] -= 1
        return out

    def pack(self, used_offsets, budget_rows=None, keep_full=(), log=print):
        """Returns a Packed library within budget_rows atlas rows (None: no limit). The largest
        textures are halved first (then quartered) until the packed rows fit."""
        rects = self.rects(used_offsets)
        scale = {b: 1 for b in rects}
        header_rows = (self.texel_start + 255) // 256
        order = sorted(rects, key=lambda b: -rects[b][0] * rects[b][1])
        for _ in range(64):
            pos, rows = shelf_pack({b: (math.ceil(r[0] / scale[b]), math.ceil(r[1] / scale[b])) for b, r in rects.items()})
            total = header_rows + rows
            if budget_rows is None or total <= budget_rows:
                break
            # Halve the biggest remaining textures worth the overflow (by area), keeping
            # protected ones (signs, banners) when possible.
            need = (total - budget_rows) * 256 * 1.15
            freed = 0
            for b in order:
                if freed >= need:
                    break
                if scale[b] >= 4 or (b in keep_full and any(scale[x] < 4 for x in order if x not in keep_full)):
                    continue
                w, h = rects[b][0] / scale[b], rects[b][1] / scale[b]
                if w * h < 64 * 64:
                    continue
                scale[b] *= 2
                freed += w * h * 0.75
            if freed == 0:
                break
        if budget_rows is not None:
            # The halving overshoots: give textures back their resolution, smallest first,
            # while the packing still fits.
            def packed_rows():
                return header_rows + shelf_pack({b: (math.ceil(r[0] / scale[b]), math.ceil(r[1] / scale[b]))
                                                 for b, r in rects.items()})[1]
            for b in sorted((b for b in rects if scale[b] > 1), key=lambda b: rects[b][0] * rects[b][1]):
                while scale[b] > 1:
                    scale[b] //= 2
                    if packed_rows() > budget_rows:
                        scale[b] *= 2
                        break
            pos, rows = shelf_pack({b: (math.ceil(r[0] / scale[b]), math.ceil(r[1] / scale[b])) for b, r in rects.items()})
        return Packed(self, rects, scale, pos, rows, header_rows, log)


def shelf_pack(sizes):
    """Shelf packing of rectangles (w <= 256) into a 256-wide area. Returns ({key: (x, y)},
    rows used)."""
    order = sorted(sizes, key=lambda k: (-sizes[k][1], -sizes[k][0]))
    shelves = []  # [y, height, x used]
    pos, top = {}, 0
    for k in order:
        w, h = sizes[k]
        best = None
        for s in shelves:
            if s[1] >= h and 256 - s[2] >= w and (best is None or s[1] < best[1]):
                if s[1] <= max(h * 1.6, h + 8):
                    best = s
        if best is None:
            best = [top, h, 0]
            shelves.append(best)
            top += h
        pos[k] = (best[2], best[0])
        best[2] += w
    return pos, top


class Packed:
    """A repacked library: .mlb (bytes, Screamer 1 layout), .rows, rgba(): atlas rows."""

    def __init__(self, lib, rects, scale, pos, rows, header_rows, log=print):
        self.lib, self.rects, self.scale, self.pos = lib, rects, scale, pos
        self.r0 = header_rows * 256
        self.rows = header_rows + rows
        buf = bytearray(lib.mlb8[:lib.texel_start])
        buf += b"\0" * (self.rows * 256 - len(buf))
        self.new_base = {}
        for b, (w, h, users) in rects.items():
            x, y = pos[b]
            nb = self.r0 + y * 256 + x
            self.new_base[b] = nb
            s = scale[b]
            t = lib._rect(lib.mlb8, b, w, h)
            if t is None:
                continue
            t = t[::s, ::s]
            for v in range(t.shape[0]):
                buf[nb + v * 256: nb + v * 256 + t.shape[1]] = t[v].tobytes()
        # Rewrite the records and the table extents. Unused materials point at a 1 x 1 texel.
        for k, m in enumerate(lib.mats):
            if not m["frames"]:
                continue
            used = any(b in self.new_base for b in m["frames"])
            for j, b in enumerate(m["frames"]):
                struct.pack_into("<i", buf, m["rec"] + 8 + 4 * j, self.new_base.get(b, self.r0))
            if used:
                s = max(scale.get(b, 1) for b in m["frames"] if b in scale)
                mu, mv = math.ceil(m["w"] / s) - 1, math.ceil(m["h"] / s) - 1
            else:
                mu = mv = 0
            struct.pack_into("<2i", buf, m["offset"] + 8, mu, mv)
        self.mlb = bytes(buf)
        halved = sum(1 for s in scale.values() if s > 1)
        src = {}
        self._rgba_cache = None
        log("  %s: %d textures packed into %d rows (%d downscaled), from %d rows" % (
            lib.label, len(rects), self.rows, halved, (len(lib.mlb8) + 255) // 256))

    def rgba(self):
        """Atlas rows (rows, 256, 4) uint8 of this library."""
        lut = np.concatenate([self.lib.pal8, np.full((256, 1), 255, np.uint8)], 1)
        lut[0, 3] = 0
        out = lut[np.frombuffer(self.mlb, np.uint8)].reshape(self.rows, 256, 4).copy()
        sources = {"65k": 0, "256": 0}
        for b, (w, h, users) in self.rects.items():
            k, j = users[0]
            img, src = self.lib.rgba(k, j, w, h)
            if img is None:
                continue
            sources[src] += 1
            s = self.scale[b]
            if s > 1:
                img = downscale(img, s)
            nb = self.new_base[b]
            y, x = (nb // 256), nb % 256
            out[y:y + img.shape[0], x:x + img.shape[1]] = img
        self.sources = sources
        return out


def downscale(img, s):
    """Box filter by s, premultiplied by coverage; coverage thresholded at one half."""
    h, w = img.shape[:2]
    H, W = math.ceil(h / s), math.ceil(w / s)
    pad = np.zeros((H * s, W * s, 4), np.float64)
    pad[:h, :w] = img
    a = pad[..., 3:4] / 255.0
    rgb = (pad[..., :3] * a).reshape(H, s, W, s, 3).sum(axis=(1, 3))
    cov = a.reshape(H, s, W, s, 1).sum(axis=(1, 3))
    plain = pad[..., :3].reshape(H, s, W, s, 3).mean(axis=(1, 3))
    rgb = np.where(cov > 1e-6, rgb / np.maximum(cov, 1e-6), plain)
    # Fraction of the box that is inside the image (edge boxes are partly padding).
    inside = np.zeros((H * s, W * s, 1))
    inside[:h, :w] = 1
    n = inside.reshape(H, s, W, s, 1).sum(axis=(1, 3))
    alpha = np.where(cov / np.maximum(n, 1) >= 0.5, 255, 0)
    return np.concatenate([np.clip(np.round(rgb), 0, 255), alpha], -1).astype(np.uint8)
