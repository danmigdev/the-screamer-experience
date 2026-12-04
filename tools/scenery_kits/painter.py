"""Texture painter: every texture of the regional kits is painted here by code.

A Material names a painter function and its parameters. Painters are resolution independent:
the same call paints the atlas version (small, e.g. 128 x 128) and the HD version (4x, for the
HD pack), so the HD texture is the same picture with more detail, not an upscale.

Conventions (match the engine's atlas path):
- RGBA float arrays (h, w, 4) in 0..1, row 0 = top of the image (uv v = 0).
- Tinted materials (tint=True) are painted near white / neutral: the geometry multiplies them by
  a vertex colour (pattern bit 14), so one plaster serves a pink, an ochre and a white house.
- Alpha-tested materials (alpha=True): alpha is coverage, thresholded at 0.5 for the atlas;
  transparent texels carry the colour of the nearest opaque texel.
- Tiling materials (tile=True) are periodic. The engine clamps uv to the material rectangle (no
  hardware tiling): geometry repeats them by splitting faces at tile edges.
- No logos, no brand imagery; texts are made-up names.
"""

import hashlib
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import noise as nz

# HD pack classes (tools/hd_materials.py CLASS_NAMES)
OTHER, ASPHALT, MARKING, GRASS, DIRT, CONCRETE, BRICK, METAL, FACADE, FOLIAGE, SKY, SIGN, CAR, WOOD = range(14)


def _c(rgb):
    """'#rrggbb' or (r, g, b) in 0..255 or 0..1 -> float array 0..1."""
    if isinstance(rgb, str):
        rgb = rgb.lstrip("#")
        return np.array([int(rgb[i:i + 2], 16) / 255.0 for i in (0, 2, 4)], np.float32)
    a = np.asarray(rgb, np.float32)
    return a / 255.0 if a.max() > 1.0 else a


def _seed(name, extra=0):
    h = hashlib.md5(("%s/%d" % (name, extra)).encode()).digest()
    return int.from_bytes(h[:4], "little")


class Material:
    """A texture of the kits. size = (w, h) in the atlas; hd = scale of the HD version."""

    def __init__(self, name, painter, size=(128, 128), hd=4, alpha=False, tile=True, cls=OTHER, tint=True,
                 hd_cap=1024, **params):
        self.name, self.painter, self.params = name, painter, params
        self.size, self.hd, self.alpha, self.tile, self.cls, self.tint = tuple(size), hd, alpha, tile, cls, tint
        self.hd_cap = hd_cap
        self._cache = {}

    def key(self):
        return (self.painter.__name__, tuple(sorted((k, repr(v)) for k, v in self.params.items())), self.size)

    def paint(self, w, h):
        k = (w, h)
        if k not in self._cache:
            img = self.painter(w, h, _seed(self.name), **self.params).astype(np.float32)
            if img.shape[2] == 3:
                img = np.concatenate([img, np.ones(img.shape[:2] + (1,), np.float32)], 2)
            img = np.clip(img, 0, 1)
            if self.alpha:
                img = nz.bleed(img)
            else:
                img[..., 3] = 1.0
            self._cache[k] = img
        return self._cache[k]

    def hd_size(self, scale=None):
        s = self.hd if scale is None else scale
        w, h = self.size[0] * s, self.size[1] * s
        f = min(1.0, self.hd_cap / max(w, h))
        return max(8, int(w * f)), max(8, int(h * f))

    def hd_image(self, scale=None):
        return self.paint(*self.hd_size(scale))

    def atlas_image(self, w=None, h=None):
        """RGBA uint8 at atlas size (or a smaller one when the atlas is short of rows): reduced
        from the HD painting (area average), alpha thresholded."""
        w = w or self.size[0]
        h = h or self.size[1]
        src = self.hd_image()
        if src.shape[1] == w and src.shape[0] == h:
            img = src
        else:
            pre = src.copy()
            pre[..., :3] *= pre[..., 3:4] if self.alpha else 1.0
            im = Image.fromarray((np.nan_to_num(np.clip(pre, 0, 1)) * 255 + 0.5).astype(np.uint8), "RGBA").resize((w, h), Image.BOX)
            img = np.asarray(im).astype(np.float32) / 255.0
            if self.alpha:
                a = img[..., 3:4]
                img[..., :3] = np.where(a > 1e-3, img[..., :3] / np.maximum(a, 1e-3), img[..., :3])
        out = img.copy()
        if self.alpha:
            out[..., 3] = (out[..., 3] >= 0.5).astype(np.float32)
            out = nz.bleed(out)
        return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)

    def mean_colour(self):
        img = self.paint(*self.size)
        if self.alpha:
            m = img[..., 3] > 0.5
            return img[..., :3][m].mean(0) if m.any() else img[..., :3].mean((0, 1))
        return img[..., :3].mean((0, 1))

    def coverage(self):
        return float((self.paint(*self.size)[..., 3] > 0.5).mean())


# =============================================================================================
# Helpers

def _canvas(w, h, ss=1, bg=(0, 0, 0, 0)):
    return Image.new("RGBA", (w * ss, h * ss), tuple(int(c * 255) for c in bg))


def _to_arr(img, w, h):
    if img.size != (w, h):
        img = img.resize((w, h), Image.LANCZOS)
    return np.asarray(img).astype(np.float32) / 255.0


def _rgb255(c, a=1.0):
    c = _c(c)
    return (int(c[0] * 255), int(c[1] * 255), int(c[2] * 255), int(a * 255))


def _grain(w, h, seed, amount=0.06, scale=None):
    n = max(w, h)
    g = nz.fbm(n, scale or n / 6.0, 3, 0.5, seed)
    return 1.0 + amount * g[:h, :w]


def _field(w, h, seed, scale, octaves=5, aniso=(1.0, 1.0)):
    """Periodic noise for a non-square tile: painted on the larger square and cropped (only the
    square tiles; non-square materials are stretched per face, so they need not tile)."""
    n = max(w, h)
    f = nz.fbm(n, scale, octaves, 0.55, seed, aniso)
    if w == h:
        return f
    return np.asarray(Image.fromarray(f).resize((w, h), Image.BILINEAR))


def _font(size, bold=True):
    names = ["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else ["arial.ttf", "DejaVuSans.ttf"]
    for n in names:
        for d in ("", "C:\\Windows\\Fonts\\"):
            try:
                return ImageFont.truetype(d + n, size)
            except OSError:
                pass
    return ImageFont.load_default()


# =============================================================================================
# Ground, rock, sand, snow, water

def p_ground(w, h, seed, colours=("#9a5a34", "#b06a3c", "#7d4a2c"), scale=5.0, contrast=1.0,
             pebbles=0.0, pebble_colour=("#8a7a6a", "#5d5048"), grass=0.0, grass_colours=("#b49a5a", "#8a7440"),
             grass_len=0.05, cracks=0.0, crack_colour="#4a3020", patches=0.0, patch_colour="#c8b070",
             streaks=0.0, streak_colour="#d8c8a0", crust=0.0, crust_colour="#f2f0ea", tufts=0.0,
             tuft_colour="#7a6a38", snow=0.0, wet=0.0):
    """Generic soil / grass ground (tiles): colour mix of noise octaves, optional pebbles,
    grass blades, cracks, lighter patches, wind streaks, salt crust, dark tufts, snow cover."""
    n = max(w, h)
    f1 = _field(w, h, seed, scale, 6)
    f2 = _field(w, h, seed + 1, scale * 2.7, 4)
    t = nz.norm01(f1 * 0.7 + f2 * 0.3 * contrast)
    img = nz.colour_field(n, [_c(c) for c in colours], t)
    detail = _field(w, h, seed + 2, n / 10.0, 3)
    img *= (1.0 + 0.07 * detail * contrast)[..., None]
    hgt = f1 * 0.6 + detail * 0.4
    if patches:
        pm = nz.smoothstep(0.55, 0.8, nz.norm01(_field(w, h, seed + 3, scale * 0.8, 4)))
        img = nz.mix(img, _c(patch_colour) * (0.92 + 0.08 * detail[..., None]), pm * patches)
    if streaks:
        st = nz.norm01(_field(w, h, seed + 4, scale * 1.5, 4, aniso=(0.25, 1.6)))
        img = nz.mix(img, _c(streak_colour), nz.smoothstep(0.6, 0.9, st) * streaks)
    if cracks:
        f1w, f2w, _ = nz.worley(n, int(18 * cracks + 6), seed + 5)
        edge = 1.0 - nz.smoothstep(0.0, n * 0.006 + 0.6, f2w - f1w)
        img = nz.mix(img, _c(crack_colour), edge * 0.8)
        hgt = hgt - edge * 0.8
    if crust:
        f1w, f2w, cid = nz.worley(n, int(60 * crust + 10), seed + 6, jitter=0.9, grid=True)
        ridge = 1.0 - nz.smoothstep(0.0, n * 0.012, f2w - f1w)
        cell_tone = (cid * 7919 % 97) / 97.0
        crust_col = _c(crust_colour)[None, None, :] * (0.93 + 0.07 * cell_tone[..., None])
        img = nz.mix(img, crust_col, 0.85)
        img = nz.mix(img, crust_col * 1.04, ridge * 0.9)
        img *= (1.0 - 0.10 * ridge * (1 - ridge))[..., None]
        hgt = hgt + ridge * 1.5
    if grass:
        # seen from above: blades in every direction, half transparent, in clumps
        clump = nz.smoothstep(0.3, 0.7, nz.norm01(_field(w, h, seed + 11, n / 24.0, 3)))
        g_img = _grass_blades(img, seed + 7, grass, [_c(c) for c in grass_colours], grass_len, any_dir=True,
                              opacity=(90, 190))
        img = nz.mix(img, g_img, 0.45 + 0.55 * clump)
    if tufts:
        tm = nz.smoothstep(0.62, 0.8, nz.norm01(_field(w, h, seed + 8, n / 14.0, 3)))
        img = nz.mix(img, _c(tuft_colour) * (0.9 + 0.2 * detail[..., None]), tm * tufts)
    if pebbles:
        img, hgt = _pebbles(img, hgt, seed + 9, pebbles, [_c(c) for c in pebble_colour])
    if snow:
        sm = nz.smoothstep(0.35 - snow * 0.5, 0.6 - snow * 0.5, nz.norm01(hgt + 0.3 * _field(w, h, seed + 10, n / 16.0, 3)))
        snow_col = np.array([0.93, 0.95, 0.98], np.float32) * (0.95 + 0.05 * detail[..., None])
        img = nz.mix(img, snow_col, sm)
    img *= nz.relief(nz.blur(hgt, 1.0) * 6.0, 0.6)[..., None]
    if wet:
        img *= 1.0 - 0.25 * wet
    return img


def _grass_blades(img, seed, density, cols, length, any_dir=False, opacity=(150, 235)):
    h, w = img.shape[:2]
    ss = 2
    im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = nz.rng(seed)
    count = int(density * w * h / 40)
    L = length * h * ss
    for _ in range(count):
        x, y = r.random() * w * ss, r.random() * h * ss
        ang = r.uniform(0, 2 * math.pi) if any_dir else -math.pi / 2 + r.normal(0, 0.45)
        ln = L * r.uniform(0.4, 1.0)
        col = cols[r.integers(len(cols))] * r.uniform(0.8, 1.15)
        x2, y2 = x + math.cos(ang) * ln, y + math.sin(ang) * ln
        cc = tuple(int(min(1, v) * 255) for v in col) + (int(r.uniform(*opacity)),)
        for ox in (-w * ss, 0, w * ss):
            for oy in (-h * ss, 0, h * ss):
                d.line((x + ox, y + oy, x2 + ox, y2 + oy), fill=cc, width=max(1, ss))
    a = np.asarray(im.resize((w, h), Image.BOX)).astype(np.float32) / 255.0
    return img * (1 - a[..., 3:4]) + a[..., :3] * a[..., 3:4]


def _pebbles(img, hgt, seed, amount, cols):
    h, w = img.shape[:2]
    n = max(w, h)
    f1, f2, cid = nz.worley(n, int(400 * amount + 20), seed)
    tone = (cid * 2654435761 % 1000) / 1000.0
    keep = ((cid * 40503) % 100) / 100.0 < 0.55 * min(1.0, amount * 2)
    size = n * 0.012 * (0.5 + tone)
    m = (f1 < size) & keep
    col = np.where((tone > 0.5)[..., None], cols[0], cols[-1]) * (0.85 + 0.3 * tone[..., None])
    dome = np.clip(1.0 - f1 / np.maximum(size, 1e-3), 0, 1)
    img = np.where(m[..., None], col * (0.75 + 0.35 * dome[..., None]), img)
    # contact shadow around pebbles
    ring = (f1 < size * 1.5) & keep & ~m
    img = np.where(ring[..., None], img * 0.82, img)
    hgt = hgt + np.where(m, dome * 1.2, 0)
    return img, hgt


def p_rock(w, h, seed, colours=("#8c7c6c", "#a89888", "#6c5c50"), strata=0.0, strata_scale=9.0, cracks=0.6,
           lichen=0.0, lichen_colour="#9a9a60", blocky=0.0, streaks=0.0):
    """Rock face (tiles): fractured surface, optional sedimentary strata (mesas, red rock),
    blocky joints (granite kopjes), lichen, rain streaks."""
    n = max(w, h)
    f = _field(w, h, seed, 4.0, 6)
    g = _field(w, h, seed + 1, 11.0, 4)
    hgt = f * 0.7 + g * 0.3
    t = nz.norm01(hgt)
    if strata:
        yy = np.mgrid[0:h, 0:w][0].astype(np.float32) / h
        band = np.sin((yy * strata_scale + 0.15 * f) * 2 * math.pi)
        band2 = np.sin((yy * strata_scale * 2.7 + 0.1 * g) * 2 * math.pi)
        t = np.clip(t * (1 - strata) + strata * nz.norm01(band * 0.7 + band2 * 0.3), 0, 1)
        hgt = hgt + strata * (band * 0.5 + nz.smoothstep(0.7, 1.0, band) * 1.5)
    img = nz.colour_field(n, [_c(c) for c in colours], t)
    if blocky:
        f1, f2, cid = nz.worley(n, int(14 + 10 * blocky), seed + 2, jitter=0.7, grid=True)
        joint = 1.0 - nz.smoothstep(0.0, n * 0.012, f2 - f1)
        tone = ((cid * 7919) % 100) / 100.0
        img *= (0.9 + 0.2 * tone[..., None])
        img = nz.mix(img, img * 0.45, joint * blocky)
        hgt = hgt + (1 - joint) * blocky * 2.0
    if cracks:
        r = nz.ridged(n, 7.0, 4, seed + 3)
        img = nz.mix(img, img * 0.4, nz.smoothstep(0.55, 0.85, r) * cracks)
        hgt = hgt - r * cracks
    if lichen:
        lm = nz.smoothstep(0.6, 0.75, nz.norm01(_field(w, h, seed + 4, 18.0, 4)))
        img = nz.mix(img, _c(lichen_colour), lm * lichen)
    if streaks:
        st = nz.norm01(_field(w, h, seed + 5, 6.0, 4, aniso=(0.15, 1.8)))
        img *= (1.0 - streaks * 0.25 * nz.smoothstep(0.5, 0.9, st))[..., None]
    img *= nz.relief(nz.blur(hgt, 0.8) * 8.0, 0.8)[..., None]
    return img


def p_water(w, h, seed, deep="#1d4d6a", shallow="#3f8a9a", foam=0.0, sky="#a8c8e0", waves=1.0, murky=0.0,
            murky_colour="#6a7a40"):
    """Sea / lake / paddy water (tiles): wave glints and sky reflection painted in."""
    n = max(w, h)
    f = _field(w, h, seed, 3.0, 4)
    wv = _field(w, h, seed + 1, 14.0, 4, aniso=(1.5, 0.35))
    t = nz.norm01(f)
    img = nz.mix(np.broadcast_to(_c(deep), (h, w, 3)).copy(), _c(shallow), t * 0.6)
    glint = nz.smoothstep(0.75, 0.95, nz.norm01(wv)) * waves
    img = nz.mix(img, _c(sky), glint * 0.55)
    img *= (1.0 - 0.10 * nz.smoothstep(0.0, 0.3, nz.norm01(-wv)) * waves)[..., None]
    if murky:
        img = nz.mix(img, _c(murky_colour), murky * (0.6 + 0.4 * t[..., None]))
    if foam:
        fm = nz.smoothstep(0.82, 0.92, nz.norm01(wv + 0.4 * f)) * foam
        img = nz.mix(img, np.array([0.93, 0.95, 0.96], np.float32), fm)
    return img


# =============================================================================================
# Walls

def p_plaster(w, h, seed, base="#f2eee6", stains=0.5, cracks=0.25, rough=0.5, patches=0.3, dirt=0.35,
              patch_colour="#d8cfc0"):
    """Plaster / whitewash / stucco (tiles; neutral, tinted per house)."""
    n = max(w, h)
    f = _field(w, h, seed, 3.0, 5)
    img = np.broadcast_to(_c(base), (h, w, 3)).copy() * (1.0 + 0.035 * f[..., None])
    g = _field(w, h, seed + 1, n / 5.0, 3)
    img *= (1.0 + 0.04 * rough * g[..., None])
    if patches:
        pm = nz.smoothstep(0.62, 0.72, nz.norm01(_field(w, h, seed + 2, 4.0, 5)))
        img = nz.mix(img, _c(patch_colour) * (1 + 0.05 * g[..., None]), pm * patches)
    if stains:
        sm = nz.norm01(_field(w, h, seed + 3, 5.0, 4, aniso=(0.2, 2.0)))
        img *= (1.0 - 0.10 * stains * nz.smoothstep(0.45, 0.85, sm))[..., None]
    if cracks:
        r = nz.ridged(n, 5.0, 4, seed + 4)
        r = r[:h, :w] if r.shape != (h, w) else r
        img *= (1.0 - 0.35 * cracks * nz.smoothstep(0.8, 0.95, r))[..., None]
    if dirt:
        yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        img *= (1.0 - dirt * 0.08 * nz.smoothstep(0.6, 1.0, yy))[..., None]
    img *= nz.relief(g * 0.6, 0.5)[..., None]
    return img


def p_stone(w, h, seed, kind="dry", colours=("#b8ac98", "#a09078", "#c8bcaa", "#8c8070"), mortar="#7a7064",
            courses=7, mortar_width=0.012, moss=0.0, moss_colour="#6a7040", tint_spread=0.18):
    """Stone walls (tiles): 'dry' irregular stones without mortar (dark gaps), 'ashlar' cut
    blocks in courses, 'rubble' rounded fieldstones in mortar, 'cobble' small setts."""
    n = max(w, h)
    cols = [_c(c) for c in colours]
    if kind == "ashlar":
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        ch = h / courses
        row = np.floor(yy / ch)
        r = nz.rng(seed)
        widths = r.uniform(1.2, 2.2, int(courses) + 1) * ch
        off = (row * 0.5 + (row % 2) * 0.37) * ch * 1.7
        bw = widths[row.astype(int) % len(widths)]
        col = np.floor((xx + off) / bw)
        cid = (row * 131 + col * 17).astype(np.int64)
        u = ((xx + off) % bw) / bw
        v = (yy % ch) / ch
        edge = np.minimum(np.minimum(u, 1 - u) * bw, np.minimum(v, 1 - v) * ch)
        f1 = edge
        joint = 1.0 - nz.smoothstep(0.0, n * mortar_width * 1.2, edge)
        dome = nz.smoothstep(0.0, n * 0.03, edge)
    else:
        count = {"dry": 46, "rubble": 60, "cobble": 140}.get(kind, 50)
        f1, f2, cid = nz.worley(n, count, seed, jitter=0.85, grid=True)
        if kind == "dry":
            # flatten stones horizontally: squash the y distance (layered field walls)
            f1b, f2b, cid = nz.worley(n, count, seed, jitter=0.9, grid=True)
            f1, f2 = f1b, f2b
        gap = f2 - f1
        joint = 1.0 - nz.smoothstep(0.0, n * mortar_width * (1.8 if kind == "dry" else 1.2), gap)
        dome = nz.smoothstep(0.0, n * 0.04, gap)
        if h != n or w != n:
            joint, dome, cid = joint[:h, :w], dome[:h, :w], cid[:h, :w]
    tone = ((cid * 2654435761) % 1000) / 1000.0
    ci = ((cid * 40503) % len(cols)).astype(int)
    base = np.stack([c for c in cols])[ci]
    base *= (1.0 - tint_spread / 2 + tint_spread * tone)[..., None]
    f = _field(w, h, seed + 7, n / 9.0, 3)
    base *= (1.0 + 0.06 * f[..., None])
    mcol = _c(mortar) if kind != "dry" else _c(mortar) * 0.45
    img = nz.mix(base, mcol, joint)
    img *= nz.relief(dome * 3.0 + f * 0.3, 0.8)[..., None]
    if moss:
        mm = nz.smoothstep(0.6, 0.78, nz.norm01(_field(w, h, seed + 8, 6.0, 4)))
        img = nz.mix(img, _c(moss_colour), mm * moss * (0.4 + 0.6 * joint[..., None]))
    return img


def p_brick(w, h, seed, colours=("#9a4a32", "#a85a3c", "#8a3e2c", "#b06848"), mortar="#c8c0b0", courses=16,
            ratio=2.1, soot=0.0):
    n = max(w, h)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ch = h / courses
    row = np.floor(yy / ch)
    bw = ch * ratio * (w / h) * (h / w)
    off = (row % 2) * bw * 0.5
    col = np.floor((xx + off) / bw)
    u = ((xx + off) % bw)
    v = yy % ch
    mw = max(1.0, n * 0.006)
    joint = ((u < mw) | (v < mw)).astype(np.float32)
    cid = (row * 977 + col * 31).astype(np.int64)
    tone = ((cid * 2654435761) % 1000) / 1000.0
    cols = np.stack([_c(c) for c in colours])
    base = cols[(cid * 40503 % len(cols)).astype(int)] * (0.88 + 0.24 * tone[..., None])
    f = _field(w, h, seed, n / 8.0, 3)
    base *= (1 + 0.07 * f[..., None])
    img = nz.mix(base, _c(mortar) * (0.95 + 0.05 * f[..., None]), joint)
    img *= nz.relief(-joint * 1.5, 0.7)[..., None]
    if soot:
        sm = nz.norm01(_field(w, h, seed + 1, 3.0, 4, aniso=(0.3, 2.5)))
        img *= (1 - soot * 0.35 * sm)[..., None]
    return img


def p_adobe(w, h, seed, base="#c49a6c", straw=0.5, cracks=0.5, smooth=0.5, wash=0.0, wash_colour="#e8dcc8",
            erosion=0.4):
    """Mud plaster / adobe (tiles; can be tinted): straw flecks, shrinkage cracks, rain-eroded
    bottom, optional limewash patches."""
    n = max(w, h)
    f = _field(w, h, seed, 3.5, 5)
    g = _field(w, h, seed + 1, n / 6.0, 3)
    img = np.broadcast_to(_c(base), (h, w, 3)).copy() * (1 + 0.06 * f[..., None] + 0.05 * (1 - smooth) * g[..., None])
    if straw:
        img = _grass_blades(img, seed + 2, straw * 1.5, [_c(base) * 1.25, np.array([0.85, 0.75, 0.5])], 0.012)
    if cracks:
        f1w, f2w, _ = nz.worley(n, int(10 + 20 * cracks), seed + 3)
        edge = 1.0 - nz.smoothstep(0.0, n * 0.004 + 0.5, (f2w - f1w)[:h, :w])
        img = nz.mix(img, img * 0.55, edge * 0.7 * cracks)
    if wash:
        wm = nz.smoothstep(0.4, 0.6, nz.norm01(_field(w, h, seed + 4, 2.5, 5)))
        img = nz.mix(img, _c(wash_colour) * (1 + 0.03 * f[..., None]), wm * wash)
    if erosion:
        yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        rr = nz.norm01(_field(w, h, seed + 5, 8.0, 4, aniso=(0.2, 1.0)))
        img *= (1 - erosion * 0.18 * nz.smoothstep(0.75, 1.0, yy + 0.15 * rr))[..., None]
    img *= nz.relief(g * (1.2 - smooth), 0.6)[..., None]
    return img


def p_planks(w, h, seed, colour="#8a6a48", vertical=False, boards=8, gap=0.02, paint=None, peel=0.0,
             weather=0.4, knots=0.3):
    """Wooden boards (tiles): grain, gaps, knots, optional peeling paint."""
    n = max(w, h)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a, b = (xx, yy) if vertical else (yy, xx)
    L = (w if vertical else h)
    bh = L / boards
    idx = np.floor(a / bh)
    along = b
    r = nz.rng(seed)
    tone = r.uniform(0.85, 1.12, boards + 2)[idx.astype(int) % (boards + 2)]
    grain_f = _field(w, h, seed, 18.0, 3, aniso=(0.08, 1.0) if vertical else (1.0, 0.08))
    img = np.broadcast_to(_c(colour), (h, w, 3)).copy() * tone[..., None] * (1 + 0.10 * grain_f[..., None])
    within = (a % bh) / bh
    gapm = (within < gap * boards) .astype(np.float32)
    img = nz.mix(img, img * 0.35, gapm)
    if knots:
        f1, _, cid = nz.worley(n, int(20 * knots + 2), seed + 3)
        km = (f1[:h, :w] < n * 0.008) & (((cid[:h, :w] * 31) % 3) == 0)
        img = np.where(km[..., None], img * 0.55, img)
    if paint is not None:
        pc = _c(paint)
        pm = np.ones((h, w), np.float32)
        if peel:
            pm = 1.0 - nz.smoothstep(0.6, 0.66, nz.norm01(_field(w, h, seed + 4, 6.0, 5))) * peel
        img = nz.mix(img, pc * (0.95 + 0.06 * grain_f[..., None]), pm * 0.92)
    if weather:
        wf = nz.norm01(_field(w, h, seed + 5, 4.0, 4))
        img *= (1 - weather * 0.15 * wf)[..., None]
    img *= nz.relief(-gapm * 1.2, 0.8)[..., None]
    return img


def p_logs(w, h, seed, colour="#7a5a3a", logs=7, weather=0.5, chinks="#5a4a3a"):
    """Horizontal log wall (izba): rounded logs with grain and dark caulked seams (tiles)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    lh = h / logs
    v = (yy % lh) / lh
    idx = np.floor(yy / lh).astype(int)
    r = nz.rng(seed)
    tone = r.uniform(0.82, 1.15, logs + 1)[idx]
    round_ = np.sin(np.clip(v, 0, 1) * math.pi) ** 0.6
    grain = _field(w, h, seed, 22.0, 3, aniso=(1.0, 0.06))
    cracks = nz.ridged(max(w, h), 10.0, 3, seed + 1)[:h, :w]
    img = np.broadcast_to(_c(colour), (h, w, 3)).copy() * tone[..., None]
    img *= (0.55 + 0.5 * round_)[..., None] * (1 + 0.12 * grain[..., None])
    img = nz.mix(img, img * 0.5, nz.smoothstep(0.82, 0.95, cracks) * 0.6)
    seam = (v < 0.07) | (v > 0.95)
    img = np.where(seam[..., None], _c(chinks) * 0.7, img)
    if weather:
        wf = nz.norm01(_field(w, h, seed + 2, 3.0, 4))
        img = nz.mix(img, img.mean(-1, keepdims=True) * np.array([1.0, 0.98, 0.95]), weather * 0.5 * wf[..., None])
    return img


# =============================================================================================
# Roofs

def p_roof(w, h, seed, kind="pantile", colours=("#b05a38", "#a04c30", "#c06a44", "#904428"), rows=10,
           moss=0.0, moss_colour="#5a6038", snow=0.0, dirt=0.2):
    """Roof coverings (tiles, v = down the slope): 'pantile' curved clay tiles, 'flat' clay /
    slate / shingle rows, 'slate', 'shingle' (wood), 'metal' standing seam."""
    n = max(w, h)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rh = h / rows
    row = np.floor(yy / rh)
    v = (yy % rh) / rh
    cols = np.stack([_c(c) for c in colours])
    if kind == "pantile":
        tw = rh * 1.1 * (w / h) * (h / w) * 1.0
        k = 9
        tw = w / k
        u = (xx % tw) / tw
        cid = (row * 31 + np.floor(xx / tw) * 7).astype(np.int64)
        curve = np.clip(np.cos((u - 0.5) * math.pi), 0, 1) ** 0.8
        img = cols[(cid * 40503 % len(cols)).astype(int)] * (0.55 + 0.55 * curve[..., None])
        overlap = nz.smoothstep(0.75, 1.0, v)
        img *= (1.0 - 0.45 * overlap)[..., None]
        img *= (0.9 + 0.2 * (((cid * 2654435761) % 1000) / 1000.0))[..., None]
    elif kind == "metal":
        k = 10
        tw = w / k
        u = (xx % tw) / tw
        seam = nz.smoothstep(0.85, 0.95, u) - nz.smoothstep(0.95, 1.0, u)
        img = np.broadcast_to(cols[0], (h, w, 3)).copy() * (0.95 + 0.25 * seam[..., None])
        img *= (1 - 0.1 * u)[..., None]
    else:
        stag = (row % 2) * 0.5
        k = {"slate": 7, "shingle": 9, "flat": 7}.get(kind, 7)
        tw = w / k
        r = nz.rng(seed)
        jitter = r.uniform(-0.15, 0.15, (rows + 1, k * 2 + 2))
        col_i = np.floor(xx / tw + stag)
        u = (xx / tw + stag) % 1.0
        cid = (row * 97 + col_i * 13).astype(np.int64)
        img = cols[(cid * 40503 % len(cols)).astype(int)] * (0.85 + 0.3 * (((cid * 2654435761) % 1000) / 1000.0))[..., None]
        edge = (u < 0.04) | (u > 0.97)
        img = np.where(edge[..., None], img * 0.55, img)
        img *= (1.0 - 0.4 * nz.smoothstep(0.8, 1.0, v))[..., None]
        if kind == "shingle":
            grain = _field(w, h, seed + 3, 30.0, 2, aniso=(0.1, 1.0))
            img *= (1 + 0.12 * grain[..., None])
    f = _field(w, h, seed + 1, n / 7.0, 3)
    img *= (1 + 0.06 * f[..., None])
    if dirt:
        df = nz.norm01(_field(w, h, seed + 2, 3.0, 4, aniso=(0.3, 1.5)))
        img *= (1 - dirt * 0.25 * df)[..., None]
    if moss:
        mm = nz.smoothstep(0.62, 0.78, nz.norm01(_field(w, h, seed + 4, 5.0, 5)))
        img = nz.mix(img, _c(moss_colour), mm * moss)
    if snow:
        sm = nz.smoothstep(0.3, 0.55, nz.norm01(_field(w, h, seed + 5, 3.0, 5)) + snow * 0.6 - 0.3)
        img = nz.mix(img, np.array([0.92, 0.94, 0.97]) * (0.97 + 0.03 * f[..., None]), sm)
    return img


def p_thatch(w, h, seed, colour="#b89a62", dark="#6a5634", layers=6, wet=0.0):
    """Grass thatch (tiles, v = down the slope): straw strands in overlapping courses."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    lh = h / layers
    v = (yy % lh) / lh
    strands = _field(w, h, seed, 60.0, 3, aniso=(0.03, 1.0))
    strands2 = _field(w, h, seed + 1, 25.0, 3, aniso=(0.05, 1.0))
    img = nz.mix(np.broadcast_to(_c(colour), (h, w, 3)).copy(), _c(dark), nz.norm01(strands2) * 0.5)
    img *= (1 + 0.22 * strands[..., None])
    img *= (0.62 + 0.45 * nz.smoothstep(0.0, 0.85, v))[..., None]
    img *= (1 - 0.3 * nz.smoothstep(0.9, 1.0, v))[..., None]
    f = _field(w, h, seed + 2, 4.0, 4)
    img *= (1 + 0.08 * f[..., None])
    if wet:
        img *= 1 - 0.3 * wet
    return img


def p_corrugated(w, h, seed, colour="#9aa0a4", rust=0.3, rust_colour="#8a4a24", ribs=16, paint=None):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = xx / w * ribs
    wave = np.sin(u * 2 * math.pi)
    base = _c(paint) if paint is not None else _c(colour)
    img = np.broadcast_to(base, (h, w, 3)).copy() * (0.82 + 0.2 * wave[..., None])
    if rust:
        rm = nz.smoothstep(0.55, 0.8, nz.norm01(_field(w, h, seed, 4.0, 5) + 0.4 * yy / h))
        rs = nz.norm01(_field(w, h, seed + 1, 5.0, 4, aniso=(0.2, 2.0)))
        img = nz.mix(img, _c(rust_colour) * (0.7 + 0.4 * rs[..., None]), np.clip(rm * rust + rs * rust * 0.3, 0, 1))
    return img


# =============================================================================================
# Domes, tiles, ornaments

def p_dome(w, h, seed, pattern="plain", colour="#2a5aa8", second="#e8c050", gloss=0.5, rows=12, cols=16):
    """Dome / onion cladding (u around, v from the top): 'plain' painted metal, 'gold' leaf,
    'stars' (blue with gold stars), 'stripes' (spiral colour bands), 'scales' (shingle scales),
    'diamond' (lozenge pattern), 'ribs' (vertical ribs)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / w, yy / h
    c1, c2 = _c(colour), _c(second)
    f = _field(w, h, seed, 6.0, 4)
    if pattern == "gold":
        img = np.broadcast_to(c1, (h, w, 3)).copy() * (0.85 + 0.25 * nz.norm01(_field(w, h, seed + 1, 2.0, 5))[..., None])
        sheen = nz.smoothstep(0.6, 0.95, nz.norm01(_field(w, h, seed + 2, 1.5, 3, aniso=(1.0, 0.3))))
        img = nz.mix(img, np.array([1.0, 0.95, 0.75]), sheen * gloss * 0.6)
    elif pattern == "stars":
        img = np.broadcast_to(c1, (h, w, 3)).copy() * (0.95 + 0.06 * f[..., None])
        im = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        r = nz.rng(seed)
        for i in range(rows):
            for j in range(cols // 2):
                cx = (j + 0.5 * (i % 2) + r.uniform(-0.1, 0.1)) / (cols // 2) * w * 2
                cy = (i + 0.5) / rows * h * 2
                s = h * 2 / rows * 0.22
                pts = []
                for k in range(10):
                    rr = s if k % 2 == 0 else s * 0.42
                    a = k * math.pi / 5 - math.pi / 2
                    pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
                d.polygon(pts, fill=_rgb255(c2))
        a = np.asarray(im.resize((w, h), Image.BOX)).astype(np.float32) / 255.0
        img = img * (1 - a[..., 3:4]) + a[..., :3] * a[..., 3:4]
    elif pattern == "stripes":
        band = np.floor((u * 6 + v * 3.0) % 2)
        img = np.where(band[..., None] > 0.5, c1, c2) * (0.95 + 0.06 * f[..., None])
        edge = np.abs(((u * 6 + v * 3.0) % 1.0) - 0.5)
        img *= (0.9 + 0.1 * nz.smoothstep(0.42, 0.5, 0.5 - edge + 0.42))[..., None]
    elif pattern == "scales":
        rh = h / rows
        row = np.floor(yy / rh)
        cw = w / cols
        uu = ((xx + (row % 2) * cw * 0.5) % cw) / cw - 0.5
        vv = (yy % rh) / rh
        dd = np.sqrt(uu ** 2 + (vv * 0.8) ** 2)
        img = np.broadcast_to(c1, (h, w, 3)).copy() * (0.7 + 0.45 * (1 - np.clip(dd * 1.6, 0, 1)))[..., None]
        img = nz.mix(img, c2, nz.smoothstep(0.42, 0.5, dd) * 0.5)
    elif pattern == "diamond":
        a = (u * cols + v * rows) % 2.0
        b = (u * cols - v * rows) % 2.0
        cell = (np.floor(a) + np.floor(b)) % 2
        img = np.where(cell[..., None] > 0.5, c1, c2) * (0.95 + 0.05 * f[..., None])
        edge = np.minimum(np.abs((a % 1) - 0.5), np.abs((b % 1) - 0.5))
        img *= (0.75 + 0.25 * nz.smoothstep(0.0, 0.08, 0.5 - np.maximum(np.abs((a % 1) - 0.5), np.abs((b % 1) - 0.5))))[..., None]
    elif pattern == "ribs":
        rib = np.abs(((u * cols) % 1.0) - 0.5)
        img = np.broadcast_to(c1, (h, w, 3)).copy() * (0.8 + 0.3 * nz.smoothstep(0.35, 0.5, rib))[..., None]
    else:
        img = np.broadcast_to(c1, (h, w, 3)).copy() * (0.92 + 0.08 * f[..., None])
    # gloss band and weathering
    img *= (1 + gloss * 0.25 * nz.smoothstep(0.2, 0.35, v) * (1 - nz.smoothstep(0.35, 0.6, v)))[..., None]
    return img


def p_majolica(w, h, seed, colours=("#e8c030", "#2a8a4a", "#2a5aa8", "#f0ece0"), motif="chevron", cells=16):
    """Majolica (glazed tiles) for domes and bell-tower cusps (u around, v down): chevrons /
    diamonds of glazed tiles with grout and glaze sheen."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    k = cells
    tu, tv = xx / w * k, yy / h * k
    iu, iv = np.floor(tu), np.floor(tv)
    fu, fv = tu - iu, tv - iv
    cols = np.stack([_c(c) for c in colours])
    if motif == "chevron":
        ci = ((np.abs((iu % 8) - 3.5) + iv) // 2 % len(cols)).astype(int)
    elif motif == "diamond":
        ci = ((np.abs((iu % 6) - 3) + np.abs((iv % 6) - 3)) // 2 % len(cols)).astype(int)
    else:
        ci = ((iu + iv) % len(cols)).astype(int)
    img = cols[ci]
    grout = ((fu < 0.06) | (fv < 0.06)).astype(np.float32)
    img = nz.mix(img, np.array([0.85, 0.83, 0.78]), grout * 0.8)
    sheen = nz.smoothstep(0.55, 0.9, 1 - np.hypot(fu - 0.3, fv - 0.3))
    img = nz.mix(img, np.array([1, 1, 1]), sheen * 0.25)
    img *= (0.95 + 0.06 * _field(w, h, seed, 4.0, 3)[..., None])
    return img


def p_marble(w, h, seed, base="#f2efe8", vein="#b8b0a8", border=None, border_colour="#8a5a3a", inlay=None):
    """Marble / white stone (Mughal): faint veins, optional inlaid border band at the top and
    bottom (geometric, generic)."""
    n = max(w, h)
    f = _field(w, h, seed, 3.0, 6)
    r = nz.ridged(n, 3.0, 5, seed + 1)[:h, :w]
    img = np.broadcast_to(_c(base), (h, w, 3)).copy() * (1 + 0.03 * f[..., None])
    img = nz.mix(img, _c(vein), nz.smoothstep(0.7, 0.95, r) * 0.35)
    if border:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        bh = h * border
        band = (yy < bh) | (yy > h - bh)
        pat = ((np.floor(xx / bh) + np.floor(yy / (bh / 2))) % 2) > 0.5
        img = np.where((band & pat)[..., None], _c(border_colour) * (0.9 + 0.1 * f[..., None]), img)
        line = (np.abs(yy - bh) < max(1, h * 0.006)) | (np.abs(yy - (h - bh)) < max(1, h * 0.006))
        img = np.where(line[..., None], img * 0.6, img)
    return img


def p_shikhara(w, h, seed, base="#c8a070", courses=14, niches=4, dark=0.45, painted=None):
    """Shikhara facet cladding (u across a facet, v from the top): horizontal mouldings
    (courses) with small niches and a central offset band: the ribbed look of a curvilinear
    temple tower. Sandstone or painted."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / w, yy / h
    c = _c(painted if painted else base)
    f = _field(w, h, seed, 5.0, 4)
    vc = (v * courses) % 1.0
    mould = 0.75 + 0.35 * np.sin(vc * math.pi) ** 0.5 - 0.3 * nz.smoothstep(0.85, 1.0, vc)
    img = np.broadcast_to(c, (h, w, 3)).copy() * mould[..., None] * (1 + 0.06 * f[..., None])
    # central projecting band (rathas): lighter, edges shadowed
    central = (np.abs(u - 0.5) < 0.18).astype(np.float32)
    img *= (1 + 0.10 * central - 0.25 * ((np.abs(np.abs(u - 0.5) - 0.18) < 0.015)))[..., None]
    # niches: small dark arches in every other course
    row = np.floor(v * courses)
    ni = np.floor(u * niches)
    nu = (u * niches) % 1.0
    niche = (np.abs(nu - 0.5) < 0.16) & (vc > 0.25) & (vc < 0.8) & (row % 2 == 1)
    img = np.where(niche[..., None], img * (1 - dark), img)
    # vertical rib edges at the facet sides
    img *= (1 - 0.3 * nz.smoothstep(0.92, 1.0, np.abs(u - 0.5) * 2))[..., None]
    return img


def p_carved(w, h, seed, base="#c8a070", rows=3, kind="frieze"):
    """Carved stone frieze / balustrade band (tiles horizontally): repeated lotus / arch motifs
    in relief (temple plinths, haveli bands)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / w, yy / h
    c = _c(base)
    reps = 6
    uu = (u * reps) % 1.0
    if kind == "frieze":
        arch = (np.hypot(uu - 0.5, (v * rows % 1.0) - 0.75) < 0.38) & (np.hypot(uu - 0.5, (v * rows % 1.0) - 0.75) > 0.26)
        h_ = arch.astype(np.float32)
    else:
        h_ = (np.abs(uu - 0.5) < 0.12).astype(np.float32)
    f = _field(w, h, seed, 6.0, 3)
    img = np.broadcast_to(c, (h, w, 3)).copy() * (1 + 0.05 * f[..., None])
    img *= nz.relief(nz.blur(h_, 1.2) * 4, 0.9)[..., None]
    bands = ((v * rows) % 1.0)
    img *= (1 - 0.3 * (bands < 0.06))[..., None]
    return img


# =============================================================================================
# Windows, doors, frames (opaque or alpha; mapped once per quad)

def p_window(w, h, seed, style="shutters", frame="#f0ece4", glass="#3a4a58", shutter="#3a6a48", panes=(2, 3),
             arch=False, sill=True, open_shutters=False, curtain=None, lit=False, bars=False):
    """A window as seen from outside (mapped on its own quad in front of the wall). Styles:
    'shutters' (Mediterranean louvred), 'plain', 'arched', 'jharokha' (Indian projecting
    balcony window, painted), 'casement', 'small' (adobe opening), 'shopfront'."""
    ss = 3
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fr, gl, sh = _rgb255(frame), _rgb255(glass), _rgb255(shutter)
    r = nz.rng(seed)
    if style == "small":
        d.rectangle((0, 0, W, H), fill=_rgb255(_c(frame) * 0.9))
        d.rectangle((W * 0.12, H * 0.12, W * 0.88, H * 0.88), fill=(28, 22, 18, 255))
        if bars:
            for k in range(1, 4):
                x = W * (0.12 + 0.76 * k / 4)
                d.line((x, H * 0.12, x, H * 0.88), fill=_rgb255(_c(frame) * 0.5), width=ss * 2)
    else:
        ah = W * 0.5 if arch else 0
        # frame / surround
        if arch:
            d.rectangle((0, ah, W, H), fill=fr)
            d.pieslice((0, 0, W, 2 * ah), 180, 360, fill=fr)
        else:
            d.rectangle((0, 0, W, H), fill=fr)
        m = W * 0.08
        ix0, iy0, ix1, iy1 = m, m, W - m, H - (m * 1.6 if sill else m)
        if style == "shutters" and not open_shutters:
            # closed louvred shutters (two leaves)
            for leaf in (0, 1):
                x0 = ix0 + leaf * (ix1 - ix0) / 2
                x1 = x0 + (ix1 - ix0) / 2
                d.rectangle((x0, iy0 + ah * 0.3, x1 - ss, iy1), fill=sh)
                y = iy0 + ah * 0.3 + ss * 3
                while y < iy1 - ss * 2:
                    d.line((x0 + ss * 2, y, x1 - ss * 3, y), fill=_rgb255(_c(shutter) * 0.6), width=ss)
                    y += ss * 4
            if arch:
                d.pieslice((ix0, iy0, ix1, iy0 + (ix1 - ix0)), 180, 360, fill=_rgb255(_c(glass) * 0.8))
        else:
            # glass with panes and a sky reflection gradient
            d.rectangle((ix0, iy0 + (ah * 0.5 if arch else 0), ix1, iy1), fill=gl)
            if arch:
                d.pieslice((ix0, iy0, ix1, iy0 + (ix1 - ix0)), 180, 360, fill=gl)
            px, py = panes
            for k in range(1, px):
                x = ix0 + (ix1 - ix0) * k / px
                d.line((x, iy0, x, iy1), fill=fr, width=ss * 2)
            for k in range(1, py):
                y = iy0 + (iy1 - iy0) * k / py
                d.line((ix0, y, ix1, y), fill=fr, width=ss * 2)
            if curtain:
                d.rectangle((ix0, iy0, ix0 + (ix1 - ix0) * 0.3, iy1), fill=_rgb255(curtain, 0.9))
            if open_shutters:
                # shutters folded open beside the window (inside the quad's margins)
                d.rectangle((0, iy0, m * 0.9, iy1), fill=sh)
                d.rectangle((W - m * 0.9, iy0, W, iy1), fill=sh)
        if style == "jharokha":
            # projecting balcony: canopy on top, brackets below, painted bands
            d.rectangle((0, 0, W, H * 0.12), fill=_rgb255(_c(frame) * 0.8))
            d.polygon([(0, H * 0.12), (W, H * 0.12), (W * 0.9, H * 0.2), (W * 0.1, H * 0.2)], fill=_rgb255(_c(frame) * 0.65))
            for k in range(4):
                x = W * (0.12 + 0.76 * k / 3)
                d.rectangle((x - ss * 2, H * 0.78, x + ss * 2, H), fill=_rgb255(_c(frame) * 0.7))
            d.rectangle((0, H * 0.74, W, H * 0.8), fill=_rgb255(_c(frame) * 0.75))
        if sill:
            d.rectangle((0, H - m * 1.4, W, H), fill=_rgb255(_c(frame) * 0.85))
        if style == "shopfront":
            d.rectangle((0, 0, W, H * 0.18), fill=sh)
    img = np.asarray(im.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255.0
    # glass gradient: sky reflection at the top
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    glassy = (np.abs(img[..., :3] - _c(glass)).sum(-1, keepdims=True) < 0.12)
    img[..., :3] = np.where(glassy, img[..., :3] * (1.25 - 0.45 * yy), img[..., :3])
    if lit:
        img[..., :3] = np.where(glassy, np.array([0.95, 0.8, 0.45]), img[..., :3])
    return img


def p_door(w, h, seed, style="panel", colour="#5a3a24", frame="#e8e2d8", arch=False, studs=False, glass=False):
    ss = 3
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fr, dc = _rgb255(frame), _rgb255(colour)
    ah = W * 0.5 if arch else 0
    if arch:
        d.rectangle((0, ah, W, H), fill=fr)
        d.pieslice((0, 0, W, 2 * ah), 180, 360, fill=fr)
    else:
        d.rectangle((0, 0, W, H), fill=fr)
    m = W * 0.1
    if arch:
        d.rectangle((m, ah, W - m, H), fill=dc)
        d.pieslice((m, m, W - m, W - m), 180, 360, fill=dc)
    else:
        d.rectangle((m, m, W - m, H), fill=dc)
    # planks / panels
    if style == "planks":
        k = 5
        for i in range(1, k):
            x = m + (W - 2 * m) * i / k
            d.line((x, m + ah * 0.5, x, H), fill=_rgb255(_c(colour) * 0.6), width=ss)
    elif style == "panel":
        for (a, b) in ((0.15, 0.45), (0.55, 0.9)):
            for (c0, c1) in ((0.18, 0.47), (0.53, 0.82)):
                d.rectangle((W * c0, H * a, W * c1, H * b), outline=_rgb255(_c(colour) * 0.6), width=ss * 2)
    elif style == "double":
        d.line((W / 2, m + ah * 0.5, W / 2, H), fill=_rgb255(_c(colour) * 0.5), width=ss * 2)
    if glass:
        d.rectangle((W * 0.25, H * 0.12 + ah * 0.4, W * 0.75, H * 0.45), fill=(50, 64, 76, 255))
    if studs:
        for yi in range(6):
            for xi in range(4):
                x = m + (W - 2 * m) * (xi + 0.5) / 4
                y = ah + m + (H - ah - 2 * m) * (yi + 0.5) / 6
                d.ellipse((x - ss * 2, y - ss * 2, x + ss * 2, y + ss * 2), fill=(40, 34, 28, 255))
    img = np.asarray(im.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255.0
    f = _field(w, h, seed, 8.0, 3)
    img[..., :3] *= (1 + 0.05 * f[..., None])
    return img


def p_nalichnik(w, h, seed, colour="#f4f2ee", second="#3a6aa8", pediment="kokoshnik"):
    """Carved window surround of a Russian log house (alpha-tested fretwork), drawn mirrored:
    a pediment (kokoshnik arch or gable) with sawn ornament, side boards with drops, a carved
    apron under the sill. The opening itself is transparent (the window quad shows through)."""
    ss = 4
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c1, c2 = _rgb255(colour), _rgb255(second)
    r = nz.rng(seed)
    side = W * 0.15
    top = H * 0.28
    bottom = H * 0.82
    # side boards
    d.rectangle((0, top, side, bottom), fill=c1)
    d.rectangle((W - side, top, W, bottom), fill=c1)
    # pediment
    if pediment == "kokoshnik":
        d.pieslice((-W * 0.05, top * 0.1, W * 1.05, top * 2.0), 180, 360, fill=c1)
        d.pieslice((W * 0.18, top * 0.45, W * 0.82, top * 1.6), 180, 360, fill=c2)
        d.ellipse((W * 0.44, top * 0.05, W * 0.56, top * 0.3), fill=c1)
    else:
        d.polygon([(-W * 0.04, top + ss), (W / 2, 0), (W * 1.04, top + ss)], fill=c1)
        d.polygon([(W * 0.2, top - ss * 2), (W / 2, top * 0.35), (W * 0.8, top - ss * 2)], fill=c2)
    d.rectangle((0, top - ss * 3, W, top + H * 0.035), fill=c1)
    # sawn holes in the pediment and side boards (fretwork)
    for k in range(5):
        x = W * (0.12 + 0.76 * k / 4)
        rr = W * 0.03
        d.ellipse((x - rr, top * 0.75 - rr, x + rr, top * 0.75 + rr), fill=(0, 0, 0, 0))
    for yk in range(4):
        y = top + (bottom - top) * (yk + 0.6) / 4.5
        for x in (side / 2, W - side / 2):
            rr = side * 0.22
            d.polygon([(x, y - rr * 1.6), (x + rr, y), (x, y + rr * 1.6), (x - rr, y)], fill=(0, 0, 0, 0))
    # sill and apron with drops
    d.rectangle((-ss, bottom, W + ss, bottom + H * 0.04), fill=c1)
    ap_top, ap_bot = bottom + H * 0.04, H * 0.98
    d.rectangle((side * 0.6, ap_top, W - side * 0.6, ap_top + (ap_bot - ap_top) * 0.45), fill=c1)
    drops = 7
    for k in range(drops):
        x0 = side * 0.6 + (W - side * 1.2) * k / drops
        x1 = side * 0.6 + (W - side * 1.2) * (k + 1) / drops
        d.pieslice((x0, ap_top + (ap_bot - ap_top) * 0.2, x1, ap_bot), 0, 180, fill=c1)
        xm = (x0 + x1) / 2
        d.ellipse((xm - ss * 3, ap_top + (ap_bot - ap_top) * 0.15, xm + ss * 3, ap_top + (ap_bot - ap_top) * 0.15 + ss * 6), fill=c2)
    img = np.asarray(im.resize((w, h), Image.BOX)).astype(np.float32) / 255.0
    return img


def p_jali(w, h, seed, colour="#f0ebe0", cell=8, kind="star"):
    """Pierced stone lattice screen (alpha): Mughal jali, generic geometric."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    k = cell
    u, v = (xx / w * k) % 1.0 - 0.5, (yy / h * k * h / w) % 1.0 - 0.5
    if kind == "star":
        rr = np.hypot(u, v)
        ang = np.arctan2(v, u)
        star = 0.28 + 0.08 * np.cos(ang * 8)
        hole = rr < star
    else:
        hole = (np.abs(u) + np.abs(v)) < 0.36
    img = np.zeros((h, w, 4), np.float32)
    img[..., :3] = _c(colour)
    img[..., 3] = (~hole).astype(np.float32)
    border = (xx < w * 0.06) | (xx > w * 0.94) | (yy < h * 0.06) | (yy > h * 0.94)
    img[..., 3] = np.maximum(img[..., 3], border)
    return img


# =============================================================================================
# Fabric, market, signs, billboards, flags

def p_awning(w, h, seed, colours=("#c83a2a", "#f0e8d8"), stripes=8, scallop=True, fade=0.2):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    band = (np.floor(xx / w * stripes) % len(colours)).astype(int)
    cols = np.stack([_c(c) for c in colours])
    img = cols[band]
    img *= (1 + 0.05 * _field(w, h, seed, 6.0, 3)[..., None])
    img *= (1 - fade * 0.3 * nz.norm01(_field(w, h, seed + 1, 2.0, 3)))[..., None]
    a = np.ones((h, w), np.float32)
    if scallop:
        u = (xx / w * stripes) % 1.0
        edge = h * (0.86 + 0.1 * np.sqrt(np.clip(1 - (2 * u - 1) ** 2, 0, 1)))
        a = (yy < edge).astype(np.float32)
    return np.concatenate([img, a[..., None]], -1)


def p_crates(w, h, seed, fruits=("#e84a2a", "#f0a020", "#58a030", "#e8d040"), wood="#a07850"):
    """Market produce in crates seen from the front (stall fronts)."""
    img = p_planks(w, h, seed, colour=wood, vertical=True, boards=6, weather=0.3, knots=0.0)
    ss = 2
    im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = nz.rng(seed)
    cols = [_c(c) for c in fruits]
    ncrates = 4
    for c in range(ncrates):
        x0 = c * w * ss / ncrates
        col = cols[c % len(cols)]
        for _ in range(int(60 * ss)):
            x = x0 + r.uniform(0.05, 0.95) * w * ss / ncrates
            y = r.uniform(0.02, 0.5) * h * ss
            rr = r.uniform(0.025, 0.045) * w * ss
            cc = np.clip(col * r.uniform(0.75, 1.15), 0, 1)
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=_rgb255(cc))
            d.ellipse((x - rr * 0.4, y - rr * 0.6, x, y - rr * 0.2), fill=_rgb255(np.clip(cc * 1.3, 0, 1)))
    a = np.asarray(im.resize((w, h), Image.BOX)).astype(np.float32) / 255.0
    return img * (1 - a[..., 3:4]) + a[..., :3] * a[..., 3:4]


def p_sign(w, h, seed, text="", bg="#f0f0f0", fg="#202020", border=None, font_scale=0.55, script=None,
           second=None, second_scale=0.3, weather=0.2, bold=True):
    """Painted sign / board with made-up text (one or two lines)."""
    ss = 3
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), _rgb255(bg))
    d = ImageDraw.Draw(im)
    if border:
        bw = max(ss * 2, int(H * 0.06))
        d.rectangle((bw // 2, bw // 2, W - bw // 2, H - bw // 2), outline=_rgb255(border), width=bw)
    lines = [(text, font_scale)] + ([(second, second_scale)] if second else [])
    total = sum(H * s for _, s in lines) * 1.1
    y = (H - total) / 2
    for t, s in lines:
        size = max(8, int(H * s))
        f = _font(size, bold)
        if script:
            for name in (script, "C:\\Windows\\Fonts\\" + script):
                try:
                    f = ImageFont.truetype(name, size)
                    break
                except OSError:
                    pass
        tw = d.textlength(t, font=f)
        if tw > W * 0.92:
            size = int(size * W * 0.92 / tw)
            f = f.font_variant(size=size) if hasattr(f, "font_variant") else f
            tw = d.textlength(t, font=f)
        d.text(((W - tw) / 2, y), t, font=f, fill=_rgb255(fg))
        y += H * s * 1.1
    img = np.asarray(im.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255.0
    if weather:
        wf = nz.norm01(_field(w, h, seed, 4.0, 4))
        img[..., :3] *= (1 - weather * 0.2 * wf)[..., None]
    return img


def p_billboard(w, h, seed, text="BIG SKY DINER", sub="OPEN 24 HOURS  -  NEXT EXIT", bg=("#1a3a6a", "#c83a2a"),
                fg="#f8f0d8", art="sun", weather=0.25):
    """Roadside billboard with made-up text and a simple painted motif (sun, mountains, cup,
    car-free road, stars)."""
    ss = 2
    W, H = w * ss, h * ss
    b1, b2 = _c(bg[0]), _c(bg[1])
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    grad = b1 * (1 - yy) + b2 * yy
    im = Image.fromarray((np.broadcast_to(grad, (H, W, 3)) * 255).astype(np.uint8), "RGB").convert("RGBA")
    d = ImageDraw.Draw(im)
    if art == "sun":
        d.ellipse((W * 0.68, H * 0.12, W * 0.92, H * 0.12 + W * 0.24), fill=(250, 200, 60, 255))
        d.polygon([(W * 0.55, H), (W * 0.75, H * 0.55), (W * 0.95, H)], fill=(120, 60, 50, 255))
    elif art == "mountains":
        d.polygon([(W * 0.5, H), (W * 0.68, H * 0.35), (W * 0.82, H * 0.6), (W * 0.9, H * 0.45), (W, H)], fill=(230, 235, 240, 255))
    elif art == "cup":
        d.rectangle((W * 0.72, H * 0.35, W * 0.86, H * 0.75), fill=(245, 240, 230, 255))
        d.arc((W * 0.83, H * 0.42, W * 0.93, H * 0.62), 270, 90, fill=(245, 240, 230, 255), width=ss * 4)
        for k in range(3):
            x = W * (0.75 + 0.04 * k)
            d.arc((x, H * 0.12, x + W * 0.03, H * 0.32), 90, 270, fill=(240, 240, 240, 255), width=ss * 2)
    elif art == "stars":
        r = nz.rng(seed)
        for _ in range(12):
            x, y = r.uniform(0.55, 0.95) * W, r.uniform(0.1, 0.8) * H
            d.regular_polygon((x, y, H * 0.05), 5, fill=(250, 230, 120, 255))
    f = _font(int(H * 0.28))
    tw = d.textlength(text, font=f)
    size = int(H * 0.28 * min(1.0, W * 0.62 / max(tw, 1)))
    f = _font(size)
    d.text((W * 0.05, H * 0.18), text, font=f, fill=_rgb255(fg))
    f2 = _font(int(size * 0.42))
    d.text((W * 0.05, H * 0.18 + size * 1.25), sub, font=f2, fill=_rgb255(fg))
    d.rectangle((0, 0, W - 1, H - 1), outline=(240, 240, 240, 255), width=ss * 3)
    img = np.asarray(im.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255.0
    if weather:
        wf = nz.norm01(_field(w, h, seed, 3.0, 4, aniso=(1.0, 0.3)))
        img[..., :3] *= (1 - weather * 0.25 * wf)[..., None]
    return img


def p_flag(w, h, seed, colour="#f08020", kind="pennant", second=None):
    ss = 3
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if kind == "pennant":
        d.polygon([(0, 0), (W, H * 0.5), (0, H)], fill=_rgb255(colour))
    elif kind == "prayer":
        cols = ["#2a5ab8", "#f0f0f0", "#c83a2a", "#3a9a4a", "#f0c020"]
        k = len(cols)
        for i in range(k):
            d.rectangle((W * i / k + ss, 0, W * (i + 1) / k - ss, H * 0.8), fill=_rgb255(cols[i]))
    else:
        d.rectangle((0, 0, W, H), fill=_rgb255(colour))
        if second:
            d.rectangle((0, H / 3, W, 2 * H / 3), fill=_rgb255(second))
    img = np.asarray(im.resize((w, h), Image.BOX)).astype(np.float32) / 255.0
    return img


def p_metal(w, h, seed, colour="#b8bcc0", rust=0.2, rust_colour="#8a4a24", panels=0, rivets=False, streaks=0.4):
    """Painted / galvanised metal (tanks, silos, poles): streaks, rust, optional panel seams."""
    n = max(w, h)
    img = np.broadcast_to(_c(colour), (h, w, 3)).copy()
    f = _field(w, h, seed, 4.0, 4)
    img *= (1 + 0.04 * f[..., None])
    if streaks:
        st = nz.norm01(_field(w, h, seed + 1, 7.0, 4, aniso=(0.1, 2.5)))
        img *= (1 - streaks * 0.2 * st)[..., None]
    if panels:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        seam = (((yy / h * panels) % 1.0) < 0.02) | (((xx / w * panels) % 1.0) < 0.01)
        img = np.where(seam[..., None], img * 0.7, img)
    if rust:
        rm = nz.smoothstep(0.62, 0.8, nz.norm01(_field(w, h, seed + 2, 5.0, 5)))
        img = nz.mix(img, _c(rust_colour), rm * rust)
    return img


def p_flat(w, h, seed, colour="#808080", noise=0.04):
    img = np.broadcast_to(_c(colour), (h, w, 3)).copy()
    if noise:
        img *= (1 + noise * _field(w, h, seed, 5.0, 3))[..., None]
    return img


def p_painted_band(w, h, seed, colours=("#c83a2a", "#f0c020", "#2a5aa8", "#f0ece4"), kind="zigzag", base="#f2eee6"):
    """Painted decorative band (tiles horizontally): zigzags, triangles, dots, lozenges; generic
    folk patterns for rondavels, Indian houses, Andean walls."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / w, yy / h
    cols = np.stack([_c(c) for c in colours])
    img = np.broadcast_to(_c(base), (h, w, 3)).copy()
    reps = 8
    uu = (u * reps) % 1.0
    if kind == "zigzag":
        zig = np.abs(uu - 0.5) * 2
        m1 = np.abs(v - (0.3 + 0.4 * zig)) < 0.12
        img = np.where(m1[..., None], cols[0], img)
        m2 = (v < 0.1) | (v > 0.9)
        img = np.where(m2[..., None], cols[1], img)
    elif kind == "triangles":
        tri = v > np.abs(uu - 0.5) * 2
        ci = (np.floor(u * reps) % len(cols)).astype(int)
        img = np.where(tri[..., None], cols[ci], img)
    elif kind == "lozenge":
        lz = (np.abs(uu - 0.5) * 2 + np.abs(v - 0.5) * 2) < 0.8
        ci = (np.floor(u * reps) % len(cols)).astype(int)
        img = np.where(lz[..., None], cols[ci], img)
        img = np.where(((v < 0.08) | (v > 0.92))[..., None], cols[-1] * 0.4, img)
    else:
        rr = np.hypot(uu - 0.5, v - 0.5)
        ci = (np.floor(u * reps) % len(cols)).astype(int)
        img = np.where((rr < 0.25)[..., None], cols[ci], img)
    img *= (1 + 0.05 * _field(w, h, seed, 6.0, 3)[..., None])
    return img


# =============================================================================================
# Vegetation textures (alpha): leaves, grass, barks

def p_leaves(w, h, seed, shape="oval", count=60, leaf_size=0.2, light="#a8c070", dark="#4a6a30", fruit=None,
             fruit_size=0.035, twig="#5a4a38", spread=0.9, flat=0.0, mid=None):
    """Leaf cluster card (alpha): leaves radiating from a twig rising from the bottom centre
    (texture bottom = the card's base on its twig). Shapes: 'oval', 'narrow' (olive), 'tiny'
    (acacia / pinnate leaflets), 'birch' (small triangular), 'large' (banyan / banana),
    'lanceolate' (bamboo), 'palmate' (vine), 'needle' (sprays), 'scale' (cypress)."""
    ss = 3
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = nz.rng(seed)
    cl, cd = _c(light), _c(dark)
    cm = _c(mid) if mid is not None else (cl + cd) / 2
    # twig skeleton
    tw = _rgb255(twig)
    stems = []
    nst = 5 if shape not in ("needle", "scale") else 7
    for k in range(nst):
        a = -math.pi / 2 + (k - (nst - 1) / 2) * spread / max(nst - 1, 1) * 1.6 + r.normal(0, 0.12)
        L = H * r.uniform(0.55, 0.92)
        x0, y0 = W / 2, H
        pts = [(x0, y0)]
        for s in range(1, 6):
            t = s / 5
            pts.append((x0 + math.cos(a) * L * t + r.normal(0, W * 0.01), y0 + math.sin(a) * L * t))
        stems.append(pts)
        d.line(pts, fill=tw, width=max(1, int(ss * (2.2 if shape == "large" else 1.4))))
    for i in range(count):
        st = stems[r.integers(len(stems))]
        t = r.uniform(0.2, 1.0) ** 0.7
        j = min(int(t * 5), 4)
        f = t * 5 - j
        x = st[j][0] * (1 - f) + st[j + 1][0] * f
        y = st[j][1] * (1 - f) + st[j + 1][1] * f
        L = leaf_size * H * r.uniform(0.7, 1.15) * (1.0 - 0.25 * t)
        ang = r.uniform(0, 2 * math.pi)
        if flat:
            ang = -math.pi / 2 + r.normal(0, 1.2 * (1 - flat) + 0.3)
        tone = r.uniform(0, 1)
        col = cd * (1 - tone) + cl * tone
        if r.random() < 0.3:
            col = cm * r.uniform(0.85, 1.1)
        col = np.clip(col * r.uniform(0.9, 1.1), 0, 1)
        _leaf(d, x, y, L, ang, shape, col, ss, r)
    if fruit:
        fc = _c(fruit)
        for _ in range(int(count * 0.12) + 2):
            x, y = r.uniform(0.2, 0.8) * W, r.uniform(0.15, 0.75) * H
            rr = fruit_size * W * r.uniform(0.8, 1.2)
            d.ellipse((x - rr, y - rr * 1.2, x + rr, y + rr * 1.2), fill=_rgb255(np.clip(fc * r.uniform(0.85, 1.1), 0, 1)))
            d.ellipse((x - rr * 0.5, y - rr * 0.8, x - rr * 0.05, y - rr * 0.2), fill=_rgb255(np.clip(fc * 1.3, 0, 1)))
    img = np.asarray(im.resize((w, h), Image.BOX)).astype(np.float32) / 255.0
    return img


def _leaf(d, x, y, L, ang, shape, col, ss, r):
    ca, sa = math.cos(ang), math.sin(ang)
    c255 = _rgb255(col)
    if shape == "tiny":
        # pinnate leaf: a rachis with paired leaflets (acacia, neem, tamarind)
        n = 8
        for k in range(n):
            t = (k + 0.5) / n
            px, py = x + ca * L * t, y + sa * L * t
            lw = L * 0.13
            for sgn in (-1, 1):
                qx = px + (-sa) * lw * sgn + ca * lw * 0.3
                qy = py + ca * lw * sgn + sa * lw * 0.3
                d.ellipse((qx - lw * 0.55, qy - lw * 0.55, qx + lw * 0.55, qy + lw * 0.55), fill=c255)
        d.line((x, y, x + ca * L, y + sa * L), fill=c255, width=max(1, ss))
        return
    if shape == "needle":
        for k in range(9):
            t = (k + 0.5) / 9
            px, py = x + ca * L * t * 0.6, y + sa * L * t * 0.6
            for sgn in (-1, 1):
                a2 = ang + sgn * 0.7
                d.line((px, py, px + math.cos(a2) * L * 0.35, py + math.sin(a2) * L * 0.35), fill=c255, width=max(1, ss))
        return
    if shape == "scale":
        for k in range(6):
            t = k / 6
            px, py = x + ca * L * t, y + sa * L * t
            rr = L * 0.16 * (1 - 0.4 * t)
            d.ellipse((px - rr, py - rr, px + rr, py + rr), fill=c255)
        return
    width = {"oval": 0.42, "narrow": 0.16, "birch": 0.55, "large": 0.48, "lanceolate": 0.14, "palmate": 0.8}.get(shape, 0.4)
    steps = 12
    pts_l, pts_r = [], []
    for k in range(steps + 1):
        t = k / steps
        if shape == "birch":
            wd = width * L * (t ** 0.7) * (1 - t) * 1.6
        elif shape == "palmate":
            wd = width * L * math.sin(math.pi * t) ** 0.6 * (0.7 + 0.3 * math.cos(t * 5 * math.pi))
        else:
            wd = width * L * math.sin(math.pi * min(t * 1.1, 1.0)) ** 0.8 * 0.5
        px, py = x + ca * L * t, y + sa * L * t
        pts_l.append((px - sa * wd, py + ca * wd))
        pts_r.append((px + sa * wd, py - ca * wd))
    d.polygon(pts_l + pts_r[::-1], fill=c255)
    vein = _rgb255(np.clip(col * 1.18, 0, 1))
    d.line((x, y, x + ca * L * 0.9, y + sa * L * 0.9), fill=vein, width=max(1, ss // 2))


def p_grass(w, h, seed, style="dry", blades=70, light="#e0c070", dark="#9a7a40", heads=0.5, head_colour="#f0e0b0",
            curl=0.25, width=0.012, lean=0.0, spread=None):
    """Grass tuft card (alpha, coverage kept under ~45 % so the collision world lets cars
    through): blades from the bottom centre fanning out. Styles: 'dry' (savanna, seed heads),
    'feather' (feather grass with long silky plumes), 'green', 'bunch' (ichu / coiron),
    'reed' (tall with plumes), 'tea' (not a grass: low rounded bush rows)."""
    ss = 3
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = nz.rng(seed)
    cl, cd, ch = _c(light), _c(dark), _c(head_colour)
    for i in range(blades):
        sp = spread if spread is not None else (0.09 if style != "bunch" else 0.06)
        base_x = W / 2 + r.normal(0, W * sp)
        if spread is not None and spread > 0.2:
            base_x = r.uniform(0.04, 0.96) * W
        ang = -math.pi / 2 + r.normal(lean, 0.38 if style != "feather" else 0.5)
        L = H * r.uniform(0.45, 0.97)
        bend = r.normal(0, curl) + (0.25 if style == "feather" else 0)
        pts = []
        for s in range(9):
            t = s / 8
            a = ang + bend * t * t * (1 if math.cos(ang) >= 0 else -1)
            if s == 0:
                px, py = base_x, H
            else:
                px += math.cos(a) * L / 8
                py += math.sin(a) * L / 8
            pts.append((px, py))
        tone = r.uniform(0, 1)
        col = cd * (1 - tone) + cl * tone
        wd = max(1, int(W * width * r.uniform(0.6, 1.2)))
        for s in range(8):
            ww = max(1, int(wd * (1 - s / 9)))
            seg_col = col * (0.75 + 0.3 * s / 8)
            d.line((pts[s], pts[s + 1]), fill=_rgb255(np.clip(seg_col, 0, 1)), width=ww)
        if heads and r.random() < heads:
            x, y = pts[-1]
            if style == "feather":
                # long silky plume trailing from the tip
                a = ang + bend + 0.6
                q = [(x, y)]
                for s in range(1, 7):
                    q.append((x + math.cos(a) * L * 0.08 * s, y + math.sin(a) * L * 0.08 * s + s * s * H * 0.004))
                d.line(q, fill=_rgb255(ch, 0.85), width=max(2, int(wd * 2.2)))
            elif style == "reed":
                d.ellipse((x - wd * 3, y - L * 0.08, x + wd * 3, y + L * 0.02), fill=_rgb255(ch))
            else:
                for k in range(5):
                    t = k / 5
                    hx = x - math.cos(ang) * L * 0.12 * t
                    hy = y - math.sin(ang) * L * 0.12 * t
                    rr = wd * 1.6
                    d.ellipse((hx - rr, hy - rr * 1.8, hx + rr, hy + rr * 1.8), fill=_rgb255(ch * r.uniform(0.85, 1.05)))
    img = np.asarray(im.resize((w, h), Image.BOX)).astype(np.float32) / 255.0
    return img


def p_bark(w, h, seed, style="furrowed", colour="#5a4a3c", second="#2a2420", lenticels=0.0):
    """Bark (opaque; u around the trunk, v along it, stretched over the whole trunk). Styles:
    'birch' (white with black lenticels and dark base), 'furrowed' (acacia, oak), 'smooth'
    (baobab: grey-brown with folds), 'plates' (umbrella pine), 'twisted' (olive), 'rings'
    (palms), 'bamboo' (green culm with nodes)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / w, yy / h
    c1, c2 = _c(colour), _c(second)
    f = _field(w, h, seed, 4.0, 5)
    if style == "birch":
        img = np.broadcast_to(c1, (h, w, 3)).copy() * (0.95 + 0.05 * f[..., None])
        r = nz.rng(seed)
        im = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for _ in range(int(70 * (1 + lenticels))):
            x, y = r.random() * w * 2, r.random() * h * 2
            L = r.uniform(0.05, 0.25) * w * 2
            th = r.uniform(1, 3)
            d.rectangle((x, y, x + L, y + th), fill=(30, 26, 24, int(r.uniform(160, 255))))
        for _ in range(10):
            x, y = r.random() * w * 2, r.random() * h * 2
            d.ellipse((x, y, x + r.uniform(0.15, 0.4) * w * 2, y + r.uniform(4, 12)), fill=(40, 36, 32, 220))
        a = np.asarray(im.resize((w, h), Image.BOX)).astype(np.float32) / 255.0
        img = img * (1 - a[..., 3:4]) + a[..., :3] * a[..., 3:4]
        base = nz.smoothstep(0.82, 1.0, v + 0.05 * f)
        img = nz.mix(img, c2 * (0.8 + 0.3 * f[..., None]), base)
    elif style == "smooth":
        fold = nz.norm01(_field(w, h, seed + 1, 6.0, 4, aniso=(0.12, 1.0)))
        img = nz.mix(np.broadcast_to(c1, (h, w, 3)).copy(), c2, fold * 0.35)
        img *= nz.relief(fold * 4.0, 0.8)[..., None]
    elif style == "plates":
        f1, f2, cid = nz.worley(max(w, h), 40, seed + 2, jitter=0.8, grid=True)
        f1, f2, cid = f1[:h, :w], f2[:h, :w], cid[:h, :w]
        tone = ((cid * 7919) % 100) / 100.0
        img = nz.mix(np.broadcast_to(c1, (h, w, 3)).copy(), c2, 1.0 - nz.smoothstep(0, max(w, h) * 0.02, f2 - f1))
        img *= (0.85 + 0.3 * tone[..., None])
    elif style == "rings":
        ring = np.abs(np.sin(v * math.pi * 26))
        img = nz.mix(np.broadcast_to(c1, (h, w, 3)).copy(), c2, nz.smoothstep(0.85, 1.0, ring) * 0.7)
        img *= (1 + 0.08 * f[..., None])
    elif style == "bamboo":
        node = np.abs(((v * 7) % 1.0) - 0.5) > 0.47
        img = np.broadcast_to(c1, (h, w, 3)).copy() * (0.9 + 0.2 * np.cos((u - 0.3) * 2 * math.pi)[..., None] * 0.5)
        img = np.where(node[..., None], c2, img)
    else:  # furrowed / twisted
        aniso = (0.1, 1.0) if style == "furrowed" else (0.3, 1.0)
        fur = nz.ridged(max(w, h), 8.0, 4, seed + 3)
        fur = np.asarray(Image.fromarray(fur).resize((w, h), Image.BILINEAR)) if fur.shape != (h, w) else fur
        fr = nz.norm01(_field(w, h, seed + 4, 9.0, 4, aniso=aniso))
        img = nz.mix(np.broadcast_to(c1, (h, w, 3)).copy(), c2, nz.smoothstep(0.55, 0.85, fr) * 0.8)
        img *= (1 + 0.12 * f[..., None])
        if style == "twisted":
            img *= nz.relief(fr * 3.0, 0.7)[..., None]
    return img


def p_image(w, h, seed, array=None):
    """A pre-rendered RGBA image (impostors): resampled to (w, h)."""
    a = np.asarray(array, np.float32)
    if a.shape[0] == h and a.shape[1] == w:
        return a
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "RGBA").resize((w, h), Image.LANCZOS)
    return np.asarray(im).astype(np.float32) / 255.0


# =============================================================================================
# Sheets

def contact_sheet(materials, path, thumb=128, cols=8, hd=False):
    """PNG of materials (atlas versions by default) with their names."""
    mats = list(materials)
    rows = (len(mats) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (thumb + 8) + 8, rows * (thumb + 22) + 8), (40, 40, 44))
    d = ImageDraw.Draw(sheet)
    f = _font(10, False)
    for k, m in enumerate(mats):
        img = m.hd_image() if hd else m.atlas_image().astype(np.float32) / 255.0
        a = img[..., 3:4]
        chk = ((np.indices(img.shape[:2]).sum(0) // 8) % 2)[..., None] * 0.15 + 0.35
        rgb = img[..., :3] * a + chk * (1 - a) if m.alpha else img[..., :3]
        im = Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8), "RGB")
        im.thumbnail((thumb, thumb), Image.LANCZOS)
        x, y = 8 + (k % cols) * (thumb + 8), 8 + (k // cols) * (thumb + 22)
        sheet.paste(im, (x, y))
        d.text((x, y + thumb + 2), m.name[:22], fill=(230, 230, 230), font=f)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    sheet.save(path)
    return path


def p_hedge(w, h, seed, base="#2a4a1e", **leaf):
    """Opaque foliage surface (hedges, tea rows, clipped bushes): leaf clusters over a dark
    leafy base."""
    lv = p_leaves(w, h, seed, **leaf)
    f = _field(w, h, seed + 3, 6.0, 4)
    bg = np.broadcast_to(_c(base), (h, w, 3)).copy() * (0.85 + 0.15 * nz.norm01(f)[..., None])
    lv2 = p_leaves(w, h, seed + 7, **leaf)
    out = bg * (1 - lv2[..., 3:4]) + lv2[..., :3] * lv2[..., 3:4] * 0.85
    out = out * (1 - lv[..., 3:4]) + lv[..., :3] * lv[..., 3:4]
    return out
