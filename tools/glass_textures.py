r"""Glass panes for an HD texture pack: finds the window panes of building facades, repaints them
as real glass and writes their reflectivity into alpha for the ray-traced glass of the engine.

    python tools\glass_textures.py work\MAP1.scrm OUT_DIR [--hd STEM] [--sheet FILE.png]
                                   [--include 12,34] [--exclude 56] [--list] [--mlb FILE]

Reads the track (.scrm, tools/export_track.py) and its HD pack (<track>_hd.bin / .png from
tools/hd_textures.py, SCHD v1 or v2, or --hd STEM), writes OUT_DIR\<track>_hd.png, the .bin
(unchanged, except that SCHD v2 info words of glazed materials get the reflectivity bits
0x200 | 0x400) and a copy of the .scrm, so the engine finds the pack next to the track:
    tse.exe --track OUT_DIR\MAP1.scrm
The pack is generated locally from the user's game data and is never redistributed.

This is a post-pass: every other texture pass (upscaling, photoreal retouching) runs before it,
leaves the painted window panes of facades alone and keeps alpha 255 on opaque materials except
its own reflective ones (those are skipped here).

Facade materials: opaque (pattern 5) materials of the track (not cars, not plants) whose faces
are mostly vertical. In each, the panes are found from the painted art, since the original
paints a sky reflection into every window with the palette's sky blues: components of strict
glass blue (hue 195-228 degrees; signs and posters use deeper blues), merged when their boxes
overlap (a pane split by a painted cloud), grown over the loose blue and cloud texels of their
box, holes filled (painted reflections of other buildings), cut along light mullions; fully
white panes count when they line up with blue ones. A material is glazed when its panes repeat
(pairs of the same size holding a good part of the glass, or many pairs), or when it is a single
long window strip; one or a few blue shapes of different sizes (logos, posters) are not. For a
few materials the remaster decides instead (GLASS_CHOICES: chosen by eye on the contact sheets of
the six tracks), named by their index in the track's .MLB, which --mlb gives (without it those
choices are not applied, and a warning says so).
Frames, mullions, lettering and signs keep their original texels and alpha 255.

Each pane is repainted: dark glass (one tint per material, as bright as the original panes so
night tracks stay dark; slight per-pane variation in tint and brightness), faint dirt, rain
streaks and a grime line, about one pane in ten with blinds and one in twenty with curtains
(brighter than plain glass: the shader shows them instead of the room behind). Its alpha is
255 - round(255 * reflectivity) with reflectivity 0.62..0.86, one value per pane (the engine
reads 1 - alpha as reflectivity; values >= 0.6 mark glass, and the exact value seeds the
per-pane tilt of the glass shader and its coating, F0 0.12..0.24).

--sheet writes a contact sheet (original | detected panes | repainted) of every glazed material,
then of the rejected candidates; --list only prints the candidates and the decision for each;
--include / --exclude force the decision for HD material indices of this pack.
"""

import os
import shutil
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

import hd_materials

Image.MAX_IMAGE_PIXELS = None
GUTTER = 16                 # HD texels of context around each rectangle (tools/hd_textures.py)
# The remaster's own glazing choices (issue #84): this project's decisions, made by eye on the
# contact sheets of the six tracks, for materials whose painted panes the automatic test reads
# differently from how the remaster wants them. True: glazed even when its panes do not repeat
# (facades whose windows are cut by the texture's edge or are single strips); False: never
# glazed (lettered signs and banners over blue, a plain wall with a blue cap). A material is
# named by its index in the track's material file: the n-th 16-byte entry of the material table
# at the start of <track>.MLB (tools/hd_materials.py material_indices, as for DESIGN_CLASSES).
GLASS_CHOICES = {
    "MAP1": {35: True, 151: True},
    "MAP4": {152: False, 195: False},
    "MAP5": {52: False, 221: False},
}


def glass_choices(track, mlb):
    """{(texBase, texSize): glazed} of the remaster's own choices (GLASS_CHOICES) for a track's
    materials, with mlb the bytes of the track's .MLB; empty without it or for another track."""
    by_index = GLASS_CHOICES.get(track, {})
    if not by_index or mlb is None:
        return {}
    return {key: by_index[n] for key, n in hd_materials.material_indices(mlb).items() if n in by_index}
REFLECT_RANGE = (0.62, 0.86)
PATTERN_ATLAS = 5
KIND_TRACK = 0


# ---- Track: which materials are facades -------------------------------------------------------

def facade_stats(scrm):
    """Per (texBase, texSize): track area, vertical share, used by cars / plants / alpha test."""
    b = open(scrm, "rb").read()
    if b[:4] != b"SCRM":
        raise SystemExit("not a .scrm file: " + scrm)
    nv, ni, nparts = struct.unpack_from("<3I", b, 8)
    o = 60
    kinds = []
    for _ in range(nparts):
        start, count, kind = struct.unpack_from("<3I", b, o + 32)
        kinds.append((start, count, kind))
        o += 64
    vt = np.dtype([("pos", "<f4", 3), ("nrm", "<f4", 3), ("uv", "<f4", 2), ("col", "<u4"),
                   ("pat", "<u4"), ("base", "<u4"), ("size", "<u4")])
    verts = np.frombuffer(b, vt, nv, o)
    idx = np.frombuffer(b, "<u4", ni, o + 48 * nv).reshape(-1, 3)
    tri_kind = np.zeros(len(idx), np.int32)
    for start, count, kind in kinds:
        tri_kind[start // 3:(start + count) // 3] = kind
    v0 = verts[idx[:, 0]]
    p = [verts["pos"][idx[:, k]].astype(np.float64) for k in range(3)]
    n = np.cross(p[1] - p[0], p[2] - p[0])
    area = 0.5 * np.linalg.norm(n, axis=1)
    ny = np.abs(n[:, 1]) / np.maximum(2.0 * area, 1e-12)
    keys = (v0["base"].astype(np.uint64) << np.uint64(32)) | v0["size"].astype(np.uint64)
    pat = v0["pat"]
    stats = {}
    order = np.argsort(keys, kind="stable")
    ks = keys[order]
    bounds = np.flatnonzero(np.diff(ks)) + 1
    for grp in np.split(order, bounds):
        if len(grp) == 0:
            continue
        k = int(keys[grp[0]])
        track = grp[tri_kind[grp] == KIND_TRACK]
        a = area[track]
        stats[(k >> 32, k & 0xFFFFFFFF)] = {
            "track_area": float(a.sum()),
            "vertical": float(a[ny[track] < 0.35].sum() / max(a.sum(), 1e-9)),
            "cars": bool((tri_kind[grp] != KIND_TRACK).any()),
            "plant": bool(((pat[grp] >> 14) & 1).any()),
            "opaque": bool(((pat[grp] & 0xFF) == PATTERN_ATLAS).all()),
            # An animated texture (tools/flipbook.py, colour alpha 253): screens, the sea; never glass.
            "animated": bool(((v0["col"][grp] >> 24) == 253).any()),
        }
    return stats


def read_pack(stem):
    """SCHD v1 (6 x u32 per material) or v2 (7: + info word, feat/photoreal-textures) ->
    (raw .bin bytes, version, records (texBase, texSize, x, y, w, h), RGBA atlas)."""
    b = open(stem + ".bin", "rb").read()
    if b[:4] != b"SCHD":
        raise SystemExit("not an HD pack: " + stem + ".bin")
    version, n = struct.unpack_from("<I", b, 4)[0], struct.unpack_from("<5I", b, 4)[4]
    if version not in (1, 2):
        raise SystemExit("unsupported SCHD version %d: %s.bin" % (version, stem))
    rec = 24 if version == 1 else 28
    recs = [struct.unpack_from("<6I", b, 24 + rec * i) for i in range(n)]
    img = np.array(Image.open(stem + ".png").convert("RGBA"))
    return b, version, recs, img


SCHD2_REFLECTIVITY = 0x200  # v2 info bits: alpha holds reflectivity / some texel reflects
SCHD2_REFLECTIVE = 0x400


def write_bin(path, raw, version, glazed):
    """Writes the pack's .bin unchanged, except (v2) the info word of the glazed materials,
    which now hold reflectivity in alpha."""
    if version == 1:
        open(path, "wb").write(raw)
        return
    b = bytearray(raw)
    for i in glazed:
        o = 24 + 28 * i + 24
        info = struct.unpack_from("<I", b, o)[0]
        struct.pack_into("<I", b, o, info | SCHD2_REFLECTIVITY | SCHD2_REFLECTIVE)
    open(path, "wb").write(bytes(b))


# ---- Connected components (numpy + plain Python, no SciPy needed) ---------------------------

def label(mask):
    """4-connected components of a bool image -> (int32 labels, 0 = background, count)."""
    h, w = mask.shape
    d = np.diff(np.pad(mask.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    parent = [0]

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    runs = []          # per row: arrays (start, end, id)
    prev = None
    for y in range(h):
        s = np.flatnonzero(d[y] == 1)
        e = np.flatnonzero(d[y] == -1)
        ids = np.empty(len(s), np.int64)
        j = 0
        for k in range(len(s)):
            rid = len(parent)
            parent.append(rid)
            ids[k] = rid
            if prev is not None:
                ps, pe, pid = prev
                while j < len(ps) and pe[j] <= s[k]:
                    j += 1
                jj = j
                while jj < len(ps) and ps[jj] < e[k]:
                    a, c = find(rid), find(int(pid[jj]))
                    if a != c:
                        parent[max(a, c)] = min(a, c)
                    jj += 1
        runs.append((s, e, ids))
        prev = (s, e, ids)
    roots = {}
    out = np.zeros((h, w), np.int32)
    for y, (s, e, ids) in enumerate(runs):
        for k in range(len(s)):
            r = find(int(ids[k]))
            lab = roots.setdefault(r, len(roots) + 1)
            out[y, s[k]:e[k]] = lab
    return out, len(roots)


def fill_holes(mask):
    """Fills the background regions of a bool image that do not touch its border."""
    lab, n = label(~mask)
    if n == 0:
        return mask
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    holes = ~np.isin(lab, edge) & (lab > 0)
    return mask | holes


def dilate(mask, r=1):
    out = mask.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx or dy:
                out |= np.roll(np.roll(mask, dy, 0), dx, 1)
    return out


def erode(mask, r=1):
    return ~dilate(~mask, r)


def box_blur(a, r):
    """Separable box blur with edge clamping (float image, 2D)."""
    k = 2 * r + 1
    p = np.pad(a, r, mode="edge")
    c = np.cumsum(np.pad(p, ((1, 0), (0, 0))), axis=0)
    a = (c[k:] - c[:-k]) / k
    c = np.cumsum(np.pad(a, ((0, 0), (1, 0))), axis=1)
    return (c[:, k:] - c[:, :-k]) / k


# ---- Pane detection ---------------------------------------------------------------------------

def classify(rgb):
    """Texel classes of the painted windows. The original paints a sky reflection into every
    pane with the palette's sky blues (hue ~200-215 degrees); signs and posters use deeper,
    more violet blues. Returns strict glass blue, loose blue and bright bluish-white (clouds)."""
    f = rgb.astype(np.float32) / 255.0
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    mx = f.max(axis=2)
    mn = f.min(axis=2)
    ch = mx - mn
    hue = np.zeros_like(mx)
    nz = ch > 1e-5
    rr = nz & (mx == r)
    gg = nz & (mx == g) & ~rr
    bb = nz & ~rr & ~gg
    hue[rr] = (60.0 * (g - b)[rr] / ch[rr]) % 360.0
    hue[gg] = 60.0 * (2.0 + (b - r)[gg] / ch[gg])
    hue[bb] = 60.0 * (4.0 + (r - g)[bb] / ch[bb])
    strict = (hue >= 195) & (hue <= 228) & (ch >= 0.10) & (b - r >= 0.10)
    loose = (hue >= 185) & (hue <= 232) & (ch >= 0.05) & (b - r >= 0.04)
    sky = (mx >= 0.70) & (ch <= 0.32) & (b - r >= 0.03) & (b >= g - 0.02)
    return strict, loose, sky


def boxes(lab, n):
    """Per label 1..n: size, x0, y0, x1, y1 (inclusive)."""
    h, w = lab.shape
    flat = lab.ravel()
    size = np.bincount(flat, minlength=n + 1)
    ys, xs = np.indices((h, w))
    x0 = np.full(n + 1, w)
    y0 = np.full(n + 1, h)
    x1 = np.full(n + 1, -1)
    y1 = np.full(n + 1, -1)
    np.minimum.at(x0, flat, xs.ravel())
    np.minimum.at(y0, flat, ys.ravel())
    np.maximum.at(x1, flat, xs.ravel())
    np.maximum.at(y1, flat, ys.ravel())
    return size, x0, y0, x1, y1


def cut_mullions(m, strict):
    """Removes from a pane region the rows and columns where strict glass blue drops below a
    quarter of the region's typical density all across (mullions and transoms of a curtain
    wall). Regions smaller than two panes stay as they are."""
    h, w = m.shape
    if h < 12 and w < 12:
        return m
    out = m.copy()
    for axis in (1, 0):
        inside = m.sum(axis=axis).astype(np.float32)
        dens = (strict & m).sum(axis=axis) / np.maximum(inside, 1.0)
        valid = inside >= 0.5 * inside.max()
        if valid.sum() < 8:
            continue
        typical = np.median(dens[valid])
        low = valid & (dens < 0.25 * typical)
        # Only interior lines (not the region border) of at most 1/8 of the extent.
        idx = np.flatnonzero(low)
        if len(idx) == 0 or len(idx) > len(dens) / 8:
            continue
        idx = idx[(idx > 1) & (idx < len(dens) - 2)]
        if axis == 1:
            out[idx, :] = False
        else:
            out[:, idx] = False
    return out


def detect_panes(rgb):
    """Pane labels (0 = not glass) of a material block (rect + gutter) and a description.

    Panes start as components of strict glass blue (light mullions between panes stay out);
    components whose bounding boxes overlap (one pane split by a painted cloud) are merged.
    Each pane is grown over the loose blue and cloud texels of its bounding box when it is
    nearly rectangular, and its holes (painted reflections) are filled. Fully white panes count
    when they line up with a blue pane (same row or column)."""
    h, w = rgb.shape[:2]
    strict, loose, sky = classify(rgb)
    min_area = max(48, int(0.0008 * h * w))
    lab, n = label(strict)
    if n == 0:
        return np.zeros((h, w), np.int32), "no blue panes"
    size, x0, y0, x1, y1 = boxes(lab, n)
    comps = [i for i in range(1, n + 1) if size[i] >= min_area // 4]
    # Merge components with overlapping boxes (union-find on the box overlap).
    parent = {i: i for i in comps}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for a_i, a in enumerate(comps):
        for b in comps[a_i + 1:]:
            ix = min(x1[a], x1[b]) - max(x0[a], x0[b]) + 1
            iy = min(y1[a], y1[b]) - max(y0[a], y0[b]) + 1
            if ix > 0 and iy > 0:
                small = min((x1[a] - x0[a] + 1) * (y1[a] - y0[a] + 1), (x1[b] - x0[b] + 1) * (y1[b] - y0[b] + 1))
                if ix * iy >= 0.3 * small:
                    parent[find(b)] = find(a)
    groups = {}
    for i in comps:
        groups.setdefault(find(i), []).append(i)
    panes = np.zeros((h, w), np.int32)
    rects = []
    for members in groups.values():
        if sum(size[i] for i in members) < min_area:
            continue
        ya, yb = min(y0[i] for i in members), max(y1[i] for i in members) + 1
        xa, xb = min(x0[i] for i in members), max(x1[i] for i in members) + 1
        if min(yb - ya, xb - xa) < 4:
            continue
        m = np.isin(lab[ya:yb, xa:xb], members)
        grow = loose[ya:yb, xa:xb] | sky[ya:yb, xa:xb]
        m = fill_holes(m | (grow & dilate(m, 2)))
        if m.mean() >= 0.6:
            m = fill_holes(m | grow)
        m = erode(dilate(m, 1), 1) | m
        # Curtain walls: one region over several panes. Light mullions show as rows / columns
        # where the strict blue nearly vanishes across the whole region: cut along them.
        m = cut_mullions(m, strict[ya:yb, xa:xb])
        sl, sn = label(m)
        ss, sx0, sy0, sx1, sy1 = boxes(sl, sn)
        for k in range(1, sn + 1):
            if ss[k] < min_area:
                continue
            sub = panes[ya:yb, xa:xb]
            sub[(sl == k) & (sub == 0)] = len(rects) + 1
            rects.append((ya + sy0[k], ya + sy1[k] + 1, xa + sx0[k], xa + sx1[k] + 1))
    if not rects:
        return panes, "no blue panes"
    # White panes (bright sky painted in the window) lined up with a blue pane.
    wl, wn = label(sky & (panes == 0))
    if wn:
        ws, wx0, wy0, wx1, wy1 = boxes(wl, wn)
        tol = max(3, int(0.02 * max(h, w)))
        for i in range(1, wn + 1):
            bw, bh = wx1[i] - wx0[i] + 1, wy1[i] - wy0[i] + 1
            if ws[i] < min_area or ws[i] < 0.8 * bw * bh:
                continue
            for (ya, yb, xa, xb) in rects:
                row = abs(wy0[i] - ya) <= tol and abs(wy1[i] + 1 - yb) <= tol
                col = abs(wx0[i] - xa) <= tol and abs(wx1[i] + 1 - xb) <= tol
                if row or col:
                    m = wl[wy0[i]:wy1[i] + 1, wx0[i]:wx1[i] + 1] == i
                    sub = panes[wy0[i]:wy1[i] + 1, wx0[i]:wx1[i] + 1]
                    sub[m & (sub == 0)] = len(rects) + 1
                    rects.append((wy0[i], wy1[i] + 1, wx0[i], wx1[i] + 1))
                    break
    return panes, "%d panes" % len(rects)


def accept_material(panes):
    """Glazed facade or not. Windows repeat: panes come in twins of the same size (at least
    one pair, holding a good part of the glass, or many); a single pane counts only as a long
    window strip. Signs, posters and logos (a few blue shapes of different sizes) fail."""
    h, w = panes.shape
    n = int(panes.max())
    area = h * w
    size, x0, y0, x1, y1 = boxes(panes, n)
    bw, bh = (x1 - x0 + 1)[1:], (y1 - y0 + 1)[1:]
    size = size[1:]
    keep = size > 0
    bw, bh, size = bw[keep], bh[keep], size[keep]
    share = size.sum() / area
    if share < 0.03:
        return False, "glass share %.3f too small" % share
    if share > 0.92:
        return False, "glass share %.2f: whole material bluish" % share
    if size.max() > 0.6 * area:
        return False, "one region covers %.0f%%" % (100.0 * size.max() / area)
    if len(size) == 1:
        fill = size[0] / (bw[0] * bh[0])
        aspect = max(bw[0], bh[0]) / max(1, min(bw[0], bh[0]))
        if fill >= 0.85 and aspect >= 4.0:
            return True, "1 window strip, glass %.0f%%" % (100.0 * share)
        return False, "single pane, not a window strip"
    twin = np.zeros(len(size), bool)
    for k in range(len(size)):
        dw = np.abs(bw - bw[k]) <= np.maximum(3, 0.15 * bw[k])
        dh = np.abs(bh - bh[k]) <= np.maximum(3, 0.15 * bh[k])
        same = dw & dh
        same[k] = False
        twin[k] = same.any()
    if twin.sum() < 2 or (size[twin].sum() < 0.4 * size.sum() and twin.sum() < 6):
        return False, "panes not repeated (%d of %d twinned)" % (twin.sum(), len(size))
    return True, "%d panes, glass %.0f%%" % (len(size), 100.0 * share)


# ---- Repaint ----------------------------------------------------------------------------------

def value_noise(h, w, cell, rng):
    gh, gw = h // cell + 3, w // cell + 3
    g = rng.random((gh, gw)).astype(np.float32)
    im = Image.fromarray((g * 255).astype(np.uint8)).resize((gw * cell, gh * cell), Image.BICUBIC)
    a = np.asarray(im).astype(np.float32) / 255.0
    oy, ox = rng.integers(0, cell, 2)
    return a[oy:oy + h, ox:ox + w]


GLASS_TINTS = [  # dark architectural glass as the texture shows it (neutral, green, blue, bronze grey)
    (0.215, 0.240, 0.250),
    (0.195, 0.240, 0.225),
    (0.190, 0.220, 0.255),
    (0.240, 0.225, 0.210),
    (0.205, 0.225, 0.235),
]


def repaint(block, panes, material, seed):
    """Repaints the panes of one material block in place (rgb + alpha). Returns pane count."""
    h, w = panes.shape
    rng = np.random.default_rng(seed * 7919 + material)
    tint = np.array(GLASS_TINTS[rng.integers(len(GLASS_TINTS))], np.float32)
    rgb = block[..., :3].astype(np.float32) / 255.0
    mask = panes > 0
    # The glass is as bright as the scene the art was painted for: day windows (painted sky,
    # luma ~0.45) get the full tint, night windows (dark navy) a darker one.
    luma = (rgb[mask] @ np.array([0.299, 0.587, 0.114], np.float32)).mean() if mask.any() else 0.45
    tint = tint * float(np.clip(luma / 0.40, 0.3, 1.0))
    # Soft pane mask: the 1-texel anti-aliased rim of the art blends into the frame.
    soft = np.clip(box_blur(dilate(mask, 1).astype(np.float32), 1), 0.0, 1.0)
    soft = np.maximum(soft, mask)
    grow = dilate(mask, 2)
    near, _ = nearest_label(panes, grow)
    glass = np.zeros_like(rgb)
    refl = np.zeros((h, w), np.float32)
    dirt = value_noise(h, w, 24, rng) * 0.6 + value_noise(h, w, 7, rng) * 0.4
    ys, xs = np.indices((h, w))
    n = int(panes.max())
    for k in range(1, n + 1):
        m = near == k
        if not m.any():
            continue
        py, px = ys[m], xs[m]
        ya, yb, xa, xb = py.min(), py.max() + 1, px.min(), px.max() + 1
        ph, pw = yb - ya, xb - xa
        v = (py - ya) / max(ph - 1, 1)          # 0 top .. 1 bottom
        u = (px - xa) / max(pw - 1, 1)
        bright = rng.uniform(0.82, 1.18)
        hue = 1.0 + rng.uniform(-0.05, 0.05, 3)
        c = tint * bright * hue
        col = np.repeat(c[None, :], len(py), 0)
        # Faint gradient (lighter towards the top) and low-frequency dirt.
        col *= (1.04 - 0.08 * v)[:, None]
        col *= (0.93 + 0.14 * dirt[py, px])[:, None]
        # Rain streaks: a few lighter vertical trails running down from the top frame.
        for _ in range(rng.integers(0, 4)):
            sx = rng.uniform(0.05, 0.95)
            sw = rng.uniform(0.01, 0.035)
            length = rng.uniform(0.25, 0.9)
            s = np.clip(1.0 - np.abs(u - sx) / sw, 0.0, 1.0) * np.clip(1.0 - v / length, 0.0, 1.0)
            col += (s * rng.uniform(0.025, 0.06))[:, None]
        # Grime line along the bottom edge.
        col *= (1.0 - 0.18 * np.clip((v - 0.9) / 0.1, 0.0, 1.0))[:, None]
        # A few panes with blinds or curtains behind the glass (seen through the tint).
        roll = rng.random()
        if roll < 0.10 and ph >= 12:
            cover = rng.uniform(0.3, 1.0)
            slats = max(6, int(ph / 7))
            phase = (v * slats) % 1.0
            slat = (0.78 + 0.22 * np.clip(np.sin(phase * np.pi), 0.0, 1.0)) * (phase < 0.85)
            base = np.array(rng.choice([(0.62, 0.60, 0.55), (0.55, 0.56, 0.57), (0.66, 0.63, 0.56)]), np.float32)
            b = (base * 0.62)[None, :] * slat[:, None]
            on = (v < cover)[:, None]
            col = np.where(on, b + 0.02, col)
        elif roll < 0.15 and pw >= 12:
            base = np.array(rng.choice([(0.66, 0.57, 0.46), (0.66, 0.42, 0.36), (0.58, 0.58, 0.58),
                                        (0.64, 0.62, 0.53)]), np.float32)
            folds = 0.78 + 0.22 * np.sin(u * pw / rng.uniform(3.0, 6.0))
            side = rng.uniform(0.2, 0.45)
            on = (u < side) | (u > 1.0 - side) if rng.random() < 0.6 else (u < 2 * side)
            col = np.where(on[:, None], (base * 0.72)[None, :] * folds[:, None], col)
        glass[py, px] = np.clip(col, 0.0, 1.0)
        if not (roll < 0.15):
            # Plain glass stays below the shader's blinds threshold (luma 0.28).
            l = glass[py, px] @ np.array([0.299, 0.587, 0.114], np.float32)
            glass[py, px] *= np.minimum(1.0, 0.27 / np.maximum(l, 1e-4))[:, None]
        refl[py, px] = rng.uniform(*REFLECT_RANGE)
    out = rgb * (1.0 - soft[..., None]) + glass * soft[..., None]
    block[..., :3] = np.round(np.clip(out, 0.0, 1.0) * 255.0).astype(np.uint8)
    block[..., 3] = (255 - np.round(255.0 * refl * soft)).astype(np.uint8)
    return n


def nearest_label(panes, region):
    """Pane label for every texel of region: its own, or the nearest pane's (rims)."""
    lab = panes.copy()
    for _ in range(4):
        todo = region & (lab == 0)
        if not todo.any():
            break
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            nb = np.roll(np.roll(lab, dy, 0), dx, 1)
            take = todo & (lab == 0) & (nb > 0)
            lab[take] = nb[take]
    return lab, int(lab.max())


# ---- Contact sheet ----------------------------------------------------------------------------

def contact_sheet(path, entries, title):
    cell = 220
    rows = []
    for mid, orig, panes, new, note in entries:
        tiles = []
        for im in (orig, None, new):
            if im is None:
                ov = orig[..., :3].astype(np.float32) * 0.35
                m = panes > 0
                hue = (panes * 97 % 255).astype(np.float32)
                ov[m] = np.stack([255 - hue[m] * 0.5, 120 + hue[m] * 0.4, hue[m]], -1) * 0.9
                im = ov.astype(np.uint8)
            t = Image.fromarray(np.ascontiguousarray(im[..., :3]))
            s = min(cell / t.width, cell / t.height)
            tiles.append(t.resize((max(1, int(t.width * s)), max(1, int(t.height * s))), Image.LANCZOS))
        rows.append((mid, tiles, note))
    cols = 2
    W = cols * (3 * (cell + 4) + 12)
    nrow = (len(rows) + cols - 1) // cols
    sheet = Image.new("RGB", (W, 24 + nrow * (cell + 18)), (36, 36, 36))
    d = ImageDraw.Draw(sheet)
    d.text((6, 6), title, fill=(255, 255, 255))
    for k, (mid, tiles, note) in enumerate(rows):
        ox = (k % cols) * (3 * (cell + 4) + 12)
        oy = 24 + (k // cols) * (cell + 18)
        d.text((ox + 2, oy), "mat %d: %s" % (mid, note), fill=(255, 220, 80))
        x = ox
        for t in tiles:
            sheet.paste(t, (x, oy + 14))
            x += cell + 4
    sheet.save(path)


# ---- Main -------------------------------------------------------------------------------------

def main():
    args = sys.argv[1:]
    if len(args) < 2:
        print(__doc__)
        return 1
    scrm, out_dir = args[0], args[1]

    def opt(name, default=None):
        return args[args.index(name) + 1] if name in args else default

    def ids(name):
        v = opt(name, "")
        return {int(x) for x in v.split(",") if x}

    stem_in = opt("--hd", os.path.splitext(scrm)[0] + "_hd")
    sheet = opt("--sheet")
    include, exclude = ids("--include"), ids("--exclude")
    list_only = "--list" in args
    track = os.path.splitext(os.path.basename(scrm))[0]
    mlb = open(opt("--mlb"), "rb").read() if opt("--mlb") else None
    if mlb is None and GLASS_CHOICES.get(track.upper()):
        print("WARNING: no --mlb: the remaster's own glazing choices of %d materials of %s are not applied"
              % (len(GLASS_CHOICES[track.upper()]), track.upper()))
    choices = glass_choices(track.upper(), mlb)

    stats = facade_stats(scrm)
    raw, version, recs, img = read_pack(stem_in)
    entries = []
    rejected = []  # candidates with blue panes that failed the facade test (for the sheet)
    glazed = 0
    for i, (base, size, x, y, w, h) in enumerate(recs):
        st = stats.get((base, size))
        if st is None:
            continue
        override = choices.get((base, size))
        forced = i in include or override is True
        if i in exclude or override is False:
            if list_only:
                print("mat %3d: excluded (%s)" % (i, "--exclude" if i in exclude else "the remaster's choice"))
            continue
        if not forced:
            if st["cars"] or st["plant"] or st.get("animated") or not st["opaque"] or st["track_area"] <= 0.0:
                continue
            if st["vertical"] < 0.6:
                continue
        x0, y0 = max(0, x - GUTTER), max(0, y - GUTTER)
        x1, y1 = min(img.shape[1], x + w + GUTTER), min(img.shape[0], y + h + GUTTER)
        block = img[y0:y1, x0:x1]
        if block[..., 3].min() < 255:
            if list_only:
                print("mat %3d: skipped, alpha already used (alpha test or another reflective pass)" % i)
            continue
        panes, why = detect_panes(block[..., :3])
        ok, note = accept_material(panes) if panes.any() else (False, why)
        if forced and panes.any():
            ok, note = True, note + ", forced" + (" (the remaster's choice)" if override is True else "")
        if list_only:
            print("mat %3d %4dx%-4d vertical %.2f: %s (%s)" % (i, w, h, st["vertical"], "GLASS" if ok else "no", note))
            continue
        inner = (slice(y - y0, y - y0 + h), slice(x - x0, x - x0 + w))
        if not ok:
            if panes.any():
                rejected.append((i, block[inner].copy(), panes[inner], block[inner].copy(), "REJECTED, " + note))
            continue
        orig = block.copy()
        repaint(block, panes, i, seed=sum(map(ord, track)))
        glazed += 1
        entries.append((i, orig[inner], panes[inner], block[inner].copy(), note))
        print("mat %3d %4dx%-4d: %s" % (i, w, h, note))
    if list_only:
        return 0
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, track)
    Image.fromarray(img, "RGBA").save(dst + "_hd.png", compress_level=1)
    write_bin(dst + "_hd.bin", raw, version, [e[0] for e in entries])
    if os.path.abspath(scrm) != os.path.abspath(dst + ".scrm"):
        shutil.copyfile(scrm, dst + ".scrm")
    print("%s_hd.png: %d glazed materials" % (dst, glazed))
    if sheet and (entries or rejected):
        contact_sheet(sheet, entries + rejected, "%s: %d glazed facade materials (original | panes | glass), "
                      "then %d rejected candidates" % (track, glazed, len(rejected)))
        print("contact sheet: " + sheet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
