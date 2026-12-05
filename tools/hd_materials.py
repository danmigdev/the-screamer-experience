r"""Material analysis for the HD texture pack (tools/hd_textures.py).

Three jobs, all driven by the original texels plus how the track uses each material:

1. classify(): one class per material (asphalt, marking, grass, dirt, concrete, brick/stone,
   metal, facade, foliage, sky/fake reflection, sign, car, wood, other) from colour statistics,
   structure (edges, grain, window-like rectangles) and usage (floor / ceiling / wall area,
   car parts, alpha test, texel density); refine() then corrects the kinds of material those
   statistics confuse (rock and concrete, timber, buildings and painted boards, grates) from
   how the painted structure runs (structure()) and how much of the track it covers.
2. regions(): per-texel masks inside a material at the original resolution: window glass,
   road paint, polished metal, and the "protect" mask (edges, lettering, small saturated
   features) where no detail may be added.
3. add_detail() / reflectivity(): procedural high-frequency detail per class on the upscaled
   tile (periodic noise, so tiles stay seamless), and the per-texel reflectivity map.

Everything is deterministic (noise seeded from the material key) and numpy-only.
"""

import numpy as np
from PIL import Image, ImageDraw

OTHER, ASPHALT, MARKING, GRASS, DIRT, CONCRETE, BRICK, METAL, FACADE, FOLIAGE, SKY, SIGN, CAR, WOOD = range(14)
CLASS_NAMES = ["other", "asphalt", "marking", "grass", "dirt", "concrete", "brick/stone", "metal",
               "facade", "foliage", "sky/reflection", "sign", "car", "wood"]
METAL_MAX = 0.4  # highest reflectivity written here (the glass pass owns >= 0.6)
NO_DETAIL = (SIGN, SKY, CAR)  # lettering, painted sky, car liveries: upscaled only

# Classification fixes no rule reproduces yet (OVERRIDES, end of the file).

CLASS_COLOURS = [(160, 160, 160), (90, 90, 255), (255, 255, 255), (40, 220, 40), (200, 140, 60),
                 (190, 190, 150), (230, 90, 60), (120, 220, 255), (60, 160, 255), (0, 140, 0),
                 (150, 200, 255), (255, 220, 0), (255, 60, 200), (170, 110, 60)]


# ----------------------------------------------------------------------------------------------
# Small image helpers (periodic: every material tiles)

def luminance(rgb):
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def hsv(rgb):
    """rgb 0..255 -> hue (degrees), saturation, value (0..1)."""
    c = rgb.astype(np.float32) / 255.0
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx = c.max(-1)
    mn = c.min(-1)
    d = mx - mn
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    dd = np.maximum(d, 1e-6)
    h = np.where(mx == r, ((g - b) / dd) % 6.0, np.where(mx == g, (b - r) / dd + 2.0, (r - g) / dd + 4.0)) * 60.0
    h = np.where(d > 1e-6, h, 0.0)
    return h, s, mx


def gauss_wrap(a, sigma):
    """Periodic gaussian blur (FFT) of a 2D or HxWxC array."""
    if sigma <= 0:
        return a
    fy = np.fft.fftfreq(a.shape[0])[:, None]
    fx = np.fft.rfftfreq(a.shape[1])[None, :]
    g = np.exp(-2.0 * (np.pi * sigma) ** 2 * (fx * fx + fy * fy))
    if a.ndim == 3:
        g = g[..., None]
    return np.fft.irfft2(np.fft.rfft2(a, axes=(0, 1)) * g, s=a.shape[:2], axes=(0, 1)).astype(np.float32)


def box_wrap(a, r):
    """Periodic (2r+1)^2 box mean."""
    out = np.zeros_like(a, dtype=np.float32)
    for dy in range(-r, r + 1):
        row = np.roll(a, dy, 0)
        for dx in range(-r, r + 1):
            out += np.roll(row, dx, 1)
    return out / float((2 * r + 1) ** 2)


def dilate(mask, r=1):
    out = mask.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out |= np.roll(np.roll(mask, dy, 0), dx, 1)
    return out


def erode(mask, r=1):
    return ~dilate(~mask, r)


def label(mask, max_iter=4000):
    """4-connected component labels (0 = background), no wrap; min-label propagation."""
    big = mask.size + 1
    lab = np.where(mask, np.arange(1, mask.size + 1, dtype=np.int64).reshape(mask.shape), big)
    for _ in range(max_iter):
        m = lab.copy()
        m[1:] = np.minimum(m[1:], lab[:-1])
        m[:-1] = np.minimum(m[:-1], lab[1:])
        m[:, 1:] = np.minimum(m[:, 1:], lab[:, :-1])
        m[:, :-1] = np.minimum(m[:, :-1], lab[:, 1:])
        m = np.where(mask, m, big)
        # Pointer jumping: follow the label of the texel the label names.
        flat = m.ravel()
        idx = np.where(flat < big, flat - 1, 0)
        m = np.where(mask, np.minimum(m, np.where(flat[idx] < big, flat[idx], big).reshape(m.shape)), big)
        if np.array_equal(m, lab):
            break
        lab = m
    return np.where(mask, lab, 0)


def boxes(mask, min_area=1):
    """Bounding boxes (x0, y0, x1, y1 inclusive) of the 4-connected components of mask."""
    if not mask.any():
        return []
    uniq, ids = np.unique(label(mask).ravel(), return_inverse=True)
    ids = ids.ravel() + (0 if uniq[0] == 0 else 1)  # 0 = background
    n = int(ids.max()) + 1
    yy, xx = np.indices(mask.shape)
    H, W = mask.shape
    y0 = np.full(n, H, np.int64)
    y1 = np.full(n, -1, np.int64)
    x0 = np.full(n, W, np.int64)
    x1 = np.full(n, -1, np.int64)
    np.minimum.at(y0, ids, yy.ravel())
    np.maximum.at(y1, ids, yy.ravel())
    np.minimum.at(x0, ids, xx.ravel())
    np.maximum.at(x1, ids, xx.ravel())
    area = np.bincount(ids, minlength=n)
    return [(int(x0[i]), int(y0[i]), int(x1[i]), int(y1[i])) for i in range(1, n) if area[i] >= min_area]


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def resize(a, w, h, resample=Image.BILINEAR):
    """Float 2D array -> resized float array (PIL 'F' mode)."""
    return np.asarray(Image.fromarray(a.astype(np.float32), "F").resize((w, h), resample), np.float32)


def upsample_wrap(a, scale, resample=Image.BILINEAR):
    """Periodic upscale of a 2D map: pad by wrap, resize, crop (no seam at the tile edge)."""
    p = 2
    pa = np.pad(a.astype(np.float32), p, mode="wrap")
    up = resize(pa, pa.shape[1] * scale, pa.shape[0] * scale, resample)
    return up[p * scale:p * scale + a.shape[0] * scale, p * scale:p * scale + a.shape[1] * scale]


# ----------------------------------------------------------------------------------------------
# Classification

def window_components(lum, h, s, blue, opaque):
    """Window-like texels: compact, roughly rectangular dark or blue blobs that repeat (dark
    panes and blue sky-reflecting panes are found separately, frames split them).
    Returns (mask, count)."""
    local = box_wrap(lum, 4)
    dark = (lum < 0.75 * local) & (lum < 120) & (s < 0.5) & ~blue
    m1, n1 = _repeated_rects(dark & opaque)
    m2, n2 = _repeated_rects(blue & opaque)
    return m1 | m2, n1 + n2


def _repeated_rects(cand):
    H, W = cand.shape
    if not cand.any():
        return np.zeros_like(cand), 0
    lab = label(cand)
    _, ids = np.unique(lab.ravel(), return_inverse=True)  # compact: 0 = background
    ids = ids.ravel()
    lab = ids.reshape(lab.shape)
    n = int(ids.max())
    area = np.bincount(ids, minlength=n + 1)
    yy, xx = np.indices(lab.shape)
    y0 = np.full(n + 1, H, np.int64)
    y1 = np.full(n + 1, -1, np.int64)
    x0 = np.full(n + 1, W, np.int64)
    x1 = np.full(n + 1, -1, np.int64)
    np.minimum.at(y0, ids, yy.ravel())
    np.maximum.at(y1, ids, yy.ravel())
    np.minimum.at(x0, ids, xx.ravel())
    np.maximum.at(x1, ids, xx.ravel())
    bh, bw = y1 - y0 + 1, x1 - x0 + 1
    fill = area / np.maximum(bh * bw, 1)
    aspect = np.maximum(bh, bw) / np.maximum(np.minimum(bh, bw), 1)
    ok = (area >= 3) & (area <= 0.08 * H * W) & (fill >= 0.55) & (bh >= 2) & (bw >= 2) & (aspect <= 30)
    ok &= (aspect <= 8) | (np.minimum(bh, bw) >= 3)  # long bands: window strips, not joints
    ok[0] = False
    # Repetition and alignment: windows come in rows or columns of the same size (rock
    # crevices and stains do not line up).
    keep = np.zeros_like(ok)
    c = np.nonzero(ok)[0]
    if len(c):
        th, tw = np.maximum(1, bh[c] // 4), np.maximum(1, bw[c] // 4)
        similar = (np.abs(bh[c][:, None] - bh[c][None, :]) <= th[:, None]) & \
                  (np.abs(bw[c][:, None] - bw[c][None, :]) <= tw[:, None])
        row = similar & (np.abs(y0[c][:, None] - y0[c][None, :]) <= 1) & (np.abs(y1[c][:, None] - y1[c][None, :]) <= 1)
        col = similar & (np.abs(x0[c][:, None] - x0[c][None, :]) <= 1) & (np.abs(x1[c][:, None] - x1[c][None, :]) <= 1)
        # Three neighbours at an equal spacing (+-1) in a row or a column.
        for group, pos, ext in ((row, x0[c], bw[c]), (col, y0[c], bh[c])):
            for i in range(len(c)):
                members = np.nonzero(group[i])[0]
                if len(members) < 3:
                    continue
                order = members[np.argsort(pos[members])]
                p = pos[order]
                gaps = np.diff(p)
                for k in range(len(gaps) - 1):
                    if abs(int(gaps[k]) - int(gaps[k + 1])) <= 1 and gaps[k] >= ext[i]:
                        keep[c[order[k:k + 3]]] = True
    mask = keep[lab]
    if mask.mean() > 0.4:  # checkerboards, stripes: a pattern, not windows in a wall
        return np.zeros_like(mask), 0
    return mask, int(keep.sum())


def features(rgba, alpha_tested, maps=None):
    """Colour / structure statistics of a material (over its opaque texels). maps: optional
    dict that receives the per-texel arrays (h, s, v, lum, grad, blue, window, opaque)."""
    rgb = rgba[..., :3].astype(np.float32)
    opaque = rgba[..., 3] > 0 if alpha_tested else np.ones(rgb.shape[:2], bool)
    if opaque.sum() < 4:
        opaque = np.ones(rgb.shape[:2], bool)
    h, s, v = hsv(rgb)
    lum = luminance(rgb)
    gx = np.roll(lum, -1, 1) - lum
    gy = np.roll(lum, -1, 0) - lum
    grad = np.hypot(gx, gy)
    hf = np.abs(lum - box_wrap(lum, 1))
    o = opaque
    n = float(o.sum())

    def frac(m):
        return float((m & o).sum()) / n

    blue = (h >= 185) & (h <= 250) & (s > 0.18) & (v > 0.22)
    win, nwin = window_components(lum, h, s, blue, o)
    q = (rgb[o] // 8).astype(np.int32)
    vivid = o & (s > 0.3) & (v > 0.25)
    hue_hist = np.bincount((h[vivid] // 30).astype(np.int32) % 12, minlength=12) / n
    f = {
        "w": rgb.shape[1], "h": rgb.shape[0],
        "blue": frac(blue),
        "window": frac(win), "nwin": nwin,
        "green": frac((h >= 60) & (h <= 170) & (s > 0.15) & (v > 0.1)),
        "brown": frac((h >= 8) & (h <= 55) & (s > 0.15) & (v > 0.1) & (v < 0.85)),
        "gray": frac(s < 0.13),
        "white": frac((s < 0.18) & (v > 0.72)),
        "dark": frac(v < 0.14),
        "sat": frac((s > 0.5) & (v > 0.3)),
        "warm_paint": frac((s > 0.45) & (v > 0.45) & ((h < 60) | (h > 330))),
        "skyish": frac(((h >= 180) & (h <= 250) & (s > 0.08)) | ((s < 0.2) & (v > 0.55))),
        "mean_v": float(v[o].mean()), "mean_s": float(s[o].mean()),
        "std": float(lum[o].std()),
        "edge": frac(grad > 48),
        "hf": float(hf[o].mean()),
        "aniso": float((np.abs(gy)[o].mean() + 1e-3) / (np.abs(gx)[o].mean() + 1e-3)),
        "colours": int(len(np.unique(q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]))),
        "opaque": n / o.size,
        "hues": int((hue_hist >= 0.04).sum()),
    }
    f.update(structure(lum, gx, gy, o, n))
    if maps is not None:
        maps.update(h=h, s=s, v=v, lum=lum, grad=grad, blue=blue, window=win, opaque=o)
    return f


def structure(lum, gx, gy, o, n):
    """How a material's painted structure runs (for refine()): built things are drawn with
    straight lines along the texture's axes, rock and wood grain are not.
      axis        share of the strong luminance steps (> 24 levels) that run along an axis
                  (one gradient component at least three times the other)
      orient_ent  spread of the gradient directions (steps > 12 levels, 8 sectors of 22.5
                  degrees, the first centred on an axis): 0 one direction .. 1 every direction
      axisbins    share of those gradients in the two sectors centred on the axes
      rect_dark   share of the texels in repeated dark rectangles of any colour (openings,
                  window holes: _repeated_rects on texels darker than 0.8 x their surroundings)"""
    mag = np.hypot(gx, gy)
    strong = (mag > 24) & o
    if strong.sum() >= 4:
        along = (np.abs(gx) > 3 * np.abs(gy)) | (np.abs(gy) > 3 * np.abs(gx))
        axis = float((along & strong).sum() / strong.sum())
    else:
        axis = 1.0
    sel = (mag > 12) & o
    if sel.sum() >= 8:
        ang = (np.degrees(np.arctan2(gy[sel], gx[sel])) + 180.0 + 11.25) % 180.0
        hist = np.bincount((ang // 22.5).astype(int) % 8, minlength=8).astype(float)
        p = hist / hist.sum()
        orient_ent = float(-(p[p > 0] * np.log(p[p > 0])).sum() / np.log(8))
        axisbins = float(p[0] + p[4])
    else:
        orient_ent, axisbins = 0.0, 1.0
    dark, _ = _repeated_rects((lum < 0.8 * box_wrap(lum, 4)) & o)
    return {"axis": axis, "orient_ent": orient_ent, "axisbins": axisbins,
            "rect_dark": float((dark & o).sum()) / n}


def classify(f, usage):
    """Material class from features() and the usage statistics of the track."""
    floor, ceil = usage["floor"], usage["ceil"]
    big = min(f["w"], f["h"]) >= 64
    # Painted sky: the original's fake reflections (car windows, MLB type 160).
    if f["skyish"] > 0.88 and f["edge"] < 0.04 and big and f["blue"] > 0.2:
        return SKY
    if usage["car"] + usage["wheel"] > 0.5:
        return CAR
    lettering = (f["sat"] > 0.25 and (f["hues"] >= 2 or f["std"] > 55)) or \
                (f["colours"] >= 70 and f["std"] > 55) or (f["std"] > 80 and f["edge"] > 0.35) or \
                (f["warm_paint"] > 0.2 and f["white"] > 0.1)  # painted stripes, hazard poles
    windows = f["window"] >= 0.012 and f["nwin"] >= 3
    if usage["alpha"]:
        if f["green"] > 0.2 and f["green"] + 0.5 * f["brown"] > 0.45 and f["hf"] > 6 and f["white"] < 0.1 \
                and 0.6 < f["aniso"] < 1.35:  # leaves have no dominant direction
            return FOLIAGE
        if f["green"] > 0.25 and f["hf"] > 12 and 0.8 < f["aniso"] < 1.3 and f["sat"] < 0.2:
            return FOLIAGE  # snow-covered firs (white between the green)
        if f["gray"] > 0.75 and f["sat"] < 0.05 and (f["aniso"] > 1.8 or f["aniso"] < 0.55):
            return METAL  # rails, fences, poles
        if windows and not lettering:
            return FACADE  # building cut-outs
        if lettering or f["sat"] > 0.2 or f["edge"] > 0.2:
            return SIGN
    elif floor > 0.6:
        if f["green"] > 0.35 and f["mean_s"] > 0.2:
            return GRASS
        if windows and f["blue"] > 0.2:
            return FACADE  # glass roofs seen from above
        if f["blue"] > 0.3:
            return OTHER  # water
        if f["edge"] > 0.35 or (f["colours"] > 70 and f["hues"] >= 3):
            return SIGN
        if f["dark"] > 0.15 and f["std"] > 50 and (f["white"] > 0.2 or f["sat"] > 0.1):
            return SIGN  # chequered start / finish lines with sponsor logos
        if (f["white"] > 0.3 or f["warm_paint"] > 0.25) and f["std"] > 40:
            return MARKING
        if min(f["w"], f["h"]) <= 13 and (f["white"] > 0.2 or f["warm_paint"] > 0.15):
            return MARKING
        if f["brown"] > 0.45:
            return DIRT
        if f["gray"] > 0.6:
            return BRICK if f["edge"] > 0.2 else ASPHALT
        return OTHER
    elif ceil > 0.6:
        return SIGN if lettering and f["edge"] > 0.2 else CONCRETE
    # Walls, slopes, the rest of the alpha-tested materials.
    if windows or (f["blue"] >= 0.3 and usage["wall"] > 0.5 and f["hf"] < 30):
        return FACADE  # windows in a regular grid, or a blue glass curtain wall
    if f["blue"] > 0.4:
        return OTHER  # water, painted sky: smooth
    if f["green"] > 0.35 and f["mean_s"] > 0.2 and f["hf"] > 6 and f["white"] < 0.1 and 0.6 < f["aniso"] < 1.35:
        return FOLIAGE
    if lettering:
        return SIGN
    if f["gray"] > 0.75 and (f["aniso"] > 3 or f["aniso"] < 0.33) and f["hf"] > 10 and f["mean_v"] > 0.3 \
            and f["blue"] < 0.05 and f["window"] < 0.005:
        return METAL  # poles, rails (not ribbon windows: blue, window-like)
    if f["brown"] > 0.4 and (f["aniso"] > 1.8 or f["aniso"] < 0.6) and f["edge"] > 0.1:
        return WOOD  # planks, boards: brown with a dominant direction
    if f["edge"] > 0.15 and f["hf"] > 8 and (f["brown"] > 0.3 or f["gray"] > 0.5):
        return BRICK
    if f["brown"] > 0.4 and usage["wall"] + ceil > 0.5:
        return BRICK  # rock faces (canyon walls): stone, not soil
    if f["gray"] > 0.45 and f["sat"] < 0.1 or f["mean_s"] < 0.2:
        return CONCRETE
    if f["brown"] > 0.4:
        return BRICK if f["edge"] > 0.08 else DIRT
    return OTHER


PANEL = 40   # texels on the short side: a painted panel or board, not a trim strip
SOLID = (CONCRETE, OTHER, BRICK, DIRT, ASPHALT, METAL)


def refine(f, usage, cls):
    """Second look at the class classify() gave, for kinds of material its colour statistics
    confuse (found on the labelled contact sheets of the six tracks). Each rule reads the
    material's texels (features(), structure()) and how the track uses it (upright, floor or
    overhead share, alpha test, area and texel density); the first that applies decides. Car
    parts and painted sky keep their class. All thresholds are this project's own design
    values."""
    if cls in (CAR, SKY):
        return cls
    alpha = usage["alpha"]
    wall, floor, ceil = usage["wall"], usage["floor"], usage["ceil"]
    area, density = usage["area"], usage["texels_per_m2"]
    w, h = f["w"], f["h"]
    panel = min(w, h) >= PANEL
    strip = w >= 4 * h                      # a long horizontal strip (a banner, a trim)
    aniso = max(f["aniso"], 1.0 / max(f["aniso"], 1e-6))
    # Building: a large upright wall painted with coarse texels (a storey in a few texels)
    # showing panes or repeated dark openings, drawn with straight lines and few colours (a
    # picture or a lettered sign has many).
    if cls in (CONCRETE, BRICK, OTHER, SIGN) and wall >= 0.9 and not strip \
            and not (alpha and f["sat"] >= 0.15) and density < 50 and area >= 500 \
            and (f["blue"] >= 0.15 or f["rect_dark"] >= 0.05) and f["axis"] >= 0.75 \
            and f["hues"] <= 2 and f["colours"] <= 46:
        return FACADE
    # Grey timber: an unsaturated board whose grain runs along one axis but wavers (its steps
    # point every way, few of them along the axes).
    if cls in SOLID and not alpha and wall >= 0.5 and panel and f["gray"] >= 0.9 and aniso >= 1.55 \
            and f["orient_ent"] >= 0.85 and f["axisbins"] <= 0.5 and f["hf"] >= 5:
        return WOOD
    # Rock: a dull, textured, irregular surface (not a floor or a ceiling) without a grain
    # direction or sharp edges.
    if cls in SOLID and not alpha and floor <= 0.6 and ceil <= 0.6 and panel and aniso < 1.35 \
            and f["orient_ent"] >= 0.82 and f["hf"] >= 5 and f["edge"] < 0.15 and f["mean_s"] < 0.25:
        return BRICK
    # Rock face: a dull, rough upright surface over a large area with coarse texels, most of
    # its steps off the axes (strata and cracks, not the courses of a wall).
    if cls in SOLID and not alpha and wall >= 0.5 and panel and f["mean_s"] < 0.15 and f["axis"] <= 0.7 \
            and f["std"] >= 20 and area >= 1500 and density < 50:
        return BRICK
    # Stone wall with a cut-out top (battlements, pinnacles): a mostly opaque see-through
    # material, dull, of at most one hue and not whitewashed, on a large upright area with
    # coarse texels.
    if alpha and wall >= 0.9 and panel and f["opaque"] >= 0.8 and f["mean_s"] < 0.25 and f["white"] < 0.5 \
            and density < 50 and area >= 300 and f["hues"] <= 1 and f["axis"] < 0.9:
        return BRICK
    # A brown wall of straight panels and seams is built, not rock (rock is irregular).
    if cls == BRICK and not alpha and wall >= 0.5 and panel and f["brown"] >= 0.4 and f["axis"] >= 0.85 \
            and f["orient_ent"] <= 0.65:
        return CONCRETE
    if cls == FACADE:
        # A painted board, not a building: fine texels on a small area, not a strip, with some
        # sharp detail (lettering, a picture).
        if density >= 60 and area < 300 and max(w, h) < 4 * min(w, h) and f["edge"] >= 0.02:
            return SIGN
        # A banner: a high-contrast horizontal strip.
        if strip and wall >= 0.9 and f["std"] >= 80:
            return SIGN
    # A banner on a material the colour rules call plain: an upright horizontal strip with
    # coloured, sharp-edged lettering.
    if cls in (OTHER, CONCRETE, BRICK) and wall >= 0.9 and strip and f["sat"] >= 0.15 and f["edge"] >= 0.2:
        return SIGN
    # A picture painted in a few greys (a poster): fine texels on a small upright area, high
    # contrast and few colours.
    if cls in (OTHER, CONCRETE, BRICK) and wall >= 0.9 and density >= 60 and area < 300 and f["std"] >= 70 \
            and f["colours"] <= 20:
        return SIGN
    # Grate or mesh: a grey see-through panel, mostly upright, at least 45 % transparent,
    # without lettering contrast or white paint.
    if alpha and cls in (SIGN, OTHER, CONCRETE, BRICK) and wall >= 0.6 and f["gray"] >= 0.95 \
            and f["opaque"] <= 0.55 and f["hues"] == 0 and f["std"] < 60 and f["white"] < 0.15:
        return METAL
    # Overhead truss or machinery: a dark, detailed ceiling material whose steps point every way.
    if cls in SOLID and not alpha and ceil >= 0.6 and f["orient_ent"] >= 0.7 and f["hf"] >= 7 \
            and f["dark"] >= 0.2:
        return METAL
    return cls


# ----------------------------------------------------------------------------------------------
# Per-material analysis at the original resolution

DEFAULT_USAGE = {"floor": 0.0, "ceil": 0.0, "wall": 1.0, "car": 0.0, "wheel": 0.0, "area": 0.0,
                 "texels_per_m2": 0.0, "alpha": False, "mixed": False}


class Material:
    """Class, region masks and reflectivity of one material (original texels).

    protect  0..1  edges, lettering, saturated details: no synthetic detail there
    glass    0..1  window panes detected on facades (left untouched, for the glass pass)
    paint    0..1  road paint inside asphalt / marking materials
    refl     0..1  reflectivity (polished metal only; see hd_textures.py for the alpha convention)
    pane_boxes     bounding boxes of the panes, original texels (x0, y0, x1, y1 inclusive)
    overridden     the class is not classify()'s: refine() or OVERRIDES changed it
    """

    def __init__(self, key, rgba, alpha_tested, usage=None, track=None):
        self.key = key
        self.alpha_tested = alpha_tested
        self.usage = usage or dict(DEFAULT_USAGE, alpha=alpha_tested)
        self.rgba = rgba
        self.maps = {}
        self.f = features(rgba, alpha_tested, self.maps)
        base = classify(self.f, self.usage)
        self.cls = refine(self.f, self.usage, base)
        forced = OVERRIDES.get(track, {}).get(tuple(key))
        if forced is not None:
            self.cls = forced
        self.overridden = self.cls != base
        tpm2 = self.usage["texels_per_m2"]
        # Original texels per metre; materials without a usable mapping assume 10 cm texels.
        self.texels_per_m = float(np.sqrt(np.clip(tpm2, 1.0, 1e5))) if tpm2 > 0 else 10.0
        self._regions()

    def _regions(self):
        m, f, cls = self.maps, self.f, self.cls
        h, s, v, lum = m["h"], m["s"], m["v"], m["lum"]
        shape = lum.shape
        # Structure to keep untouched: luminance steps (both directions, central), saturated
        # small features in an otherwise dull material (lettering, stripes, lamps).
        gx = (np.roll(lum, -1, 1) - np.roll(lum, 1, 1)) * 0.5
        gy = (np.roll(lum, -1, 0) - np.roll(lum, 1, 0)) * 0.5
        grad = np.hypot(gx, gy)
        typical = float(np.median(grad)) if grad.size else 0.0
        edge = smoothstep(max(18.0, 2.5 * typical), max(40.0, 5.0 * typical), grad)
        feature = (s > 0.45) & (v > 0.3) if f["mean_s"] < 0.3 else np.zeros(shape, bool)
        bright = lum > box_wrap(lum, 3) + 60  # lamps, highlights, thin bright lines
        hard = dilate((edge > 0.5) | feature | bright, 1)
        self.protect = np.maximum(edge, gauss_wrap(hard.astype(np.float32), 0.6)).clip(0, 1)
        if cls in (SIGN, SKY, CAR):
            self.protect = np.ones(shape, np.float32)

        self.glass = np.zeros(shape, np.float32)
        self.paint = np.zeros(shape, np.float32)
        self.refl = np.zeros(shape, np.float32)
        self.pane_boxes = []  # (x0, y0, x1, y1) per detected window pane, original texels
        if cls == FACADE:
            # Window panes: left untouched here and marked for the glass pass
            # (tools/glass_textures.py on feat/rt-reflections), which repaints them and writes
            # their reflectivity. Painted clouds inside a pane belong to the glass.
            g = m["window"] | m["blue"]
            closed = erode(dilate(g, 1), 1)
            g |= closed & (s < 0.25) & (v > 0.6)
            g &= m["opaque"]
            self.glass = g.astype(np.float32)
            self.pane_boxes = boxes(g, min_area=3)
        elif cls == METAL and not self.alpha_tested and self.usage["floor"] < 0.5:
            # Polished metal only: light, unsaturated texels of a clearly metallic material.
            # Dark (painted, rusty) and saturated texels stay matte, so do lamps (texels much
            # brighter than their surroundings) and floors (grates: dry ground never reflects).
            # 0.3 .. 0.4: below 0.45, where feat/rt-reflections treats a texel as an opaque
            # reflector (>= 0.6 is glass, 0.45 .. 0.6 is reserved).
            lamp = dilate(lum > box_wrap(lum, 3) + 40, 1)
            polished = (s < 0.15) & (v > 0.4) & ~lamp
            self.refl = np.where(polished, 0.3 + 0.1 * smoothstep(0.45, 0.9, v), 0.0)
            self.refl = gauss_wrap(self.refl.astype(np.float32), 0.5).clip(0.0, METAL_MAX)
        # Everything else stays at 0 (alpha 255): road, paint, kerbs, grass, dirt, walls, car
        # parts (car windows are ray-traced glass through pattern bit 15, not a texture
        # property), signs, painted sky.
        if cls in (ASPHALT, MARKING):
            local = box_wrap(lum, 4)
            white = (s < 0.3) & (lum > np.minimum(local + 35, 200))
            colour = (s > 0.4) & (v > 0.4) & ((h < 65) | (h > 330))  # yellow, orange, red paint
            paint = white | colour
            if cls == MARKING:
                paint |= (lum > 150) | ((s > 0.35) & (v > 0.35))
            self.paint = gauss_wrap(paint.astype(np.float32), 0.5).clip(0, 1)
        self.refl = self.refl.astype(np.float32)


# ----------------------------------------------------------------------------------------------
# Procedural detail (on the upscaled tile)

class Noise:
    """Periodic band-pass noise over one HD tile (FFT of white noise): every field tiles with
    the material, so the detail stays seamless across tile and material edges."""

    def __init__(self, shape, seed, px_per_m):
        self.shape = shape
        self.rng = np.random.default_rng(seed)
        self.ppm = px_per_m
        self.fy = np.fft.fftfreq(shape[0])[:, None].astype(np.float32)
        self.fx = np.fft.rfftfreq(shape[1])[None, :].astype(np.float32)

    def band(self, metres, bw=0.7, aniso=1.0, angle=0.0, min_px=3.5, fine=False):
        """Zero-mean unit-variance noise with features of `metres` (wavelength). Returns
        (field, gain, wavelength in px). Features smaller than min_px are drawn at min_px and
        fade out (gain < 1): on the real surface they would average out, and pixel-sized
        blotches read as noise. fine=True: natural grain that stays visible down to the pixel
        (road aggregate, soil, leaves), gentle fade below 1.5 px."""
        lam = metres * self.ppm
        if fine:
            min_px = 1.5
            gain = float(np.clip(lam / min_px, 0.0, 1.0)) ** 0.75
        else:
            gain = float(np.clip(lam / min_px, 0.0, 1.0)) ** 1.5
        lam = float(np.clip(lam, min_px, max(min_px, 0.5 * min(self.shape))))
        c, s = np.cos(angle), np.sin(angle)
        u = self.fx * c + self.fy * s
        w = -self.fx * s + self.fy * c
        f = np.sqrt((u * aniso) ** 2 + w ** 2)
        g = np.exp(-np.log2(np.maximum(f * lam, 1e-6)) ** 2 / (2.0 * bw * bw))
        g[f == 0] = 0.0
        white = self.rng.standard_normal(self.shape).astype(np.float32)
        out = np.fft.irfft2(np.fft.rfft2(white) * g, s=self.shape).astype(np.float32)
        out /= out.std() + 1e-6
        return out, gain, lam

    def gb(self, metres, bw=0.7, aniso=1.0, angle=0.0):
        """band() scaled by its gain: large-scale fields that must still fade out when the
        texel density makes them pixel-sized."""
        n, g, _ = self.band(metres, bw, aniso, angle)
        return n * g

    def blobs(self, metres, cover, soft=0.6, bw=0.5, fine=False):
        """Rounded spots (stones, tufts, pebbles) covering about `cover` of the surface:
        (0..1 field, gain)."""
        n, g, _ = self.band(metres, bw, fine=fine)
        t = float(np.quantile(n, 1.0 - cover))
        return smoothstep(t - soft, t + soft, n), g

    def lines(self, metres, width_px=1.2, aniso=1.0, angle=0.0, jagged=0.0):
        """Thin lines along the zero crossings of band noise: crack networks, scratches.
        jagged > 0 adds finer octaves to the field so the lines wander and branch."""
        n, gain, lam = self.band(metres, 0.5, aniso, angle)
        if jagged > 0:
            n = n + jagged * self.band(metres / 8.0, 0.6)[0] + 0.5 * jagged * self.band(metres / 30.0, 0.6)[0]
            n /= np.sqrt(1.0 + 1.25 * jagged * jagged)
        t = width_px * 2.0 * np.pi / lam * max(1.0, aniso) ** 0.5
        return np.exp(-(n / max(t, 1e-3)) ** 2), gain


LIGHT = (0.55, 0.85)  # baked light from the top (and a little from the left), texture space


def unit(a):
    a = a - a.mean()
    return a / (a.std() + 1e-6)


def relief(h):
    """Lambert-like shading of a periodic height field, light from the top: lit slopes facing
    the light, shadowed slopes facing away (zero mean, unit variance)."""
    hx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    hy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
    return unit(LIGHT[0] * hx + LIGHT[1] * hy)


def layered(N, octaves, bw=0.8):
    """Height field of several octaves [(metres, weight)] and its relief, each octave shaded on
    its own (the gradient of a sum would be ruled by the finest octave): (height, relief)."""
    h = np.zeros(N.shape, np.float32)
    r = np.zeros(N.shape, np.float32)
    for metres, wgt in octaves:
        n, g, lam = N.band(metres, bw)
        h += wgt * g * n
        # Shading is a gradient: it brings out the shortest wavelengths, so it fades below 6 px.
        r += wgt * g * min(1.0, lam / 6.0) * relief(n)
    return h, r


def cavity(h, sigma):
    """Ambient occlusion of a height field: <= 0 in the hollows (relative to the surroundings)."""
    c = h - gauss_wrap(h, sigma)
    return np.minimum(c, 0.0) / (np.abs(c).std() + 1e-6)


# Per class: relative luminance modulation d (zero mean, unit ~ 1 = 100 %) at detail 1.

def _asphalt(N):
    # Aggregate: stones in a darker binder, lit on top, shadowed below; voids; then wear.
    stones, g = N.blobs(0.012, 0.45, 0.5, fine=True)
    big, g2 = N.blobs(0.03, 0.12, 0.4, fine=True)
    h = stones + 1.5 * big
    d = g * (0.10 * relief(h) + 0.08 * unit(stones)) + g2 * 0.08 * unit(big)
    d += 0.10 * g * cavity(h, 2.0)
    d += 0.04 * N.gb(0.25, 0.9) + 0.035 * N.gb(1.2, 0.9)  # patches, wear
    crack, gc = N.lines(1.8, 1.2, jagged=0.7)
    d -= 0.25 * gc * crack * smoothstep(0.9, 1.6, N.band(5.0, 0.8)[0])  # sparse cracks
    return d


def _paint(N):
    """Road paint: worn through in irregular patches (the binder shows), fine grain on top."""
    wn, wg, _ = N.band(0.1, 0.7)
    wear = wn + 0.8 * N.band(0.5, 0.8)[0]
    worn = wg * smoothstep(1.1, 1.9, wear)
    stones, g = N.blobs(0.012, 0.45, 0.5, fine=True)
    return -worn * (0.18 + 0.08 * g * unit(stones)) + 0.05 * g * relief(stones)


def _grass(N):
    # Clumps lit on top with dark gaps between them, each clump a little yellower or bluer;
    # short blade strokes where the texel density allows; thicker and thinner patches.
    tufts, g = N.blobs(0.1, 0.55, 0.6)
    gaps = smoothstep(0.25, 0.0, tufts)
    h, r = layered(N, [(0.1, 1.0), (0.3, 0.6)])
    d = 0.10 * r + 0.06 * g * unit(tufts) - 0.12 * g * gaps
    for k in range(3):
        blade, gb, _ = N.band(0.03, 0.5, 5.0, N.rng.uniform(0, np.pi))
        d += 0.04 * gb * np.tanh(blade)
    return d + 0.06 * N.gb(0.8, 0.9)


def _dirt(N):
    pebbles, g = N.blobs(0.02, 0.25, 0.45, fine=True)
    grains, g2 = N.blobs(0.006, 0.4, 0.5, fine=True)
    h = pebbles + 0.4 * grains
    d = g * (0.10 * relief(h) + 0.05 * unit(pebbles)) + g2 * 0.06 * unit(grains)
    d += 0.08 * g * cavity(h, 2.5)
    return d + 0.05 * N.gb(0.4, 0.9) + 0.03 * N.gb(2.0, 0.9)


def _concrete(N, wall):
    h, r = layered(N, [(0.012, 0.6), (0.05, 0.8), (0.2, 0.5)])
    d = 0.05 * r
    pits, g2 = N.blobs(0.008, 0.06, 0.35)
    d -= 0.14 * g2 * pits  # air holes
    d += 0.06 * N.gb(0.35, 1.0) + 0.05 * N.gb(1.5, 1.0)  # mottling, stains
    if wall:  # rain streaks run down the wall from the top: long vertical stains
        streak, sg, _ = N.band(0.3, 0.7, 10.0, np.pi / 2)
        d -= 0.08 * sg * smoothstep(0.3, 1.8, streak)
    return d


def _stone(N):
    # Rough stone / rock / brick faces: relief from coarse to fine, dark hollows, a few cracks
    # and chips, weathering.
    h, r = layered(N, [(0.6, 0.7), (0.2, 1.0), (0.06, 0.8), (0.015, 0.5)])
    d = 0.08 * r + 0.07 * cavity(h, 3.0)
    crack, gc = N.lines(0.9, 1.0, jagged=0.6)
    d -= 0.18 * gc * crack * smoothstep(0.6, 1.4, N.band(3.0, 0.8)[0])
    chips, gch = N.blobs(0.03, 0.04, 0.3)
    d -= 0.10 * gch * chips
    return d + 0.05 * N.gb(0.8, 1.0)


def _metal(N, along_x):
    a = 0.0 if along_x else np.pi / 2
    brushed, g, _ = N.band(0.004, 0.7, 12.0, a)
    d = 0.04 * g * brushed
    gate = N.band(0.5, 0.8)[0]
    for k in range(2):
        sc, gs = N.lines(0.15, 0.9, 10.0, N.rng.uniform(0, np.pi))
        d += 0.08 * gs * sc * smoothstep(0.8, 1.6, gate)
    dn, dg, _ = N.band(0.3, 0.9)
    dirt = dg * smoothstep(0.5, 1.8, dn)
    return d - 0.06 * dirt + 0.03 * N.gb(0.8, 1.0)


def _wood(N, along_x):
    a = 0.0 if along_x else np.pi / 2
    fibres, g, _ = N.band(0.006, 0.6, 10.0, a)
    grain, g2, _ = N.band(0.03, 0.5, 6.0, a)
    h = np.tanh(1.5 * grain) + 0.4 * fibres
    d = 0.06 * g * fibres + 0.07 * g2 * np.tanh(1.5 * grain) + 0.05 * g2 * relief(h)
    d += 0.05 * N.gb(0.4, 1.0, 3.0, a)  # weathering along the boards
    knots, g3 = N.blobs(0.05, 0.02, 0.3)
    return d - 0.15 * g3 * knots


def _foliage(N):
    leaves, g = N.blobs(0.03, 0.55, 0.5, fine=True)
    h = leaves + 0.5 * N.gb(0.1, 0.8)
    return g * (0.10 * relief(h) + 0.06 * unit(leaves)) + 0.08 * g * cavity(h, 2.5)


def _other(N):
    a, g, _ = N.band(0.006, 0.7)
    return 0.03 * g * a + 0.03 * N.gb(0.2, 0.9) + 0.02 * N.gb(1.0, 0.9)


def material_seed(key):
    return (key[0] * 2654435761 + key[1] * 40503 + 12345) & 0xFFFFFFFF


def hd_blue(rgb):
    h, s, v = hsv(rgb)
    return (h >= 185) & (h <= 250) & (s > 0.18) & (v > 0.22)


def glass_colours(rgb, margin=1.4):
    """Texels that tools/glass_textures.py (feat/rt-reflections) can take for painted glass:
    the union of its colour classes (strict and loose glass blue, bright bluish white; keep in
    step with its classify()), with every threshold widened by `margin`: the detail scales a
    texel's chroma and brightness (not its hue), which could push it across a threshold."""
    f = rgb.astype(np.float32) / 255.0
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    mx, ch = f.max(-1), f.max(-1) - f.min(-1)
    h, _, _ = hsv(rgb)
    loose = (h >= 182) & (h <= 235) & (ch >= 0.05 / margin) & (b - r >= 0.04 / margin)
    sky = (mx >= 0.70 / margin) & (ch <= 0.32 * margin) & (b - r >= 0.03 / margin) & (b >= g - 0.02 * margin)
    return dilate(loose | sky, 1)


def synthesize(mat, up, scale, pad_px, detail):
    """Adds the class detail to the padded upscaled tile `up` (float RGB, (h + 2 pad) * scale
    square-ish) and returns (rgb, reflectivity, panes), all padded like `up`; panes is the HD
    window-pane mask of a facade (bool), else None. detail = 0 returns `up` unchanged."""
    h, w = mat.rgba.shape[:2]
    H, W = h * scale, w * scale

    def hd(a):  # low-res map -> padded HD map
        return np.pad(upsample_wrap(a, scale), pad_px, mode="wrap")

    # Reflectivity (independent of the detail amount).
    refl = hd(mat.refl).clip(0, 1) if mat.refl.any() else np.zeros(up.shape[:2], np.float32)
    # Window panes at HD: the glass mask, its edges following the HD colours.
    core = up[pad_px:pad_px + H, pad_px:pad_px + W]
    panes = None
    if mat.cls == FACADE and mat.glass.any():
        blue = np.pad(hd_blue(core), pad_px, mode="wrap")
        g = hd(mat.glass)
        panes = np.where(blue, g > 0.05, g > 0.5)

    if detail <= 0 or mat.cls in NO_DETAIL:
        return up, refl, panes
    N = Noise((H, W), material_seed(mat.key), mat.texels_per_m * scale)
    cls = mat.cls
    wall = mat.usage["wall"] > 0.5
    tint = None
    if cls == ASPHALT or cls == MARKING:
        p = upsample_wrap(mat.paint, scale)
        d = (1 - p) * _asphalt(N) * (0.7 if cls == MARKING else 1.0) + p * _paint(N)
    elif cls == GRASS:
        d = _grass(N)
        tint = N.gb(0.8, 1.0) + 0.8 * N.gb(0.1, 0.6)  # patches and single clumps
    elif cls == DIRT:
        d = _dirt(N)
    elif cls == CONCRETE:
        d = _concrete(N, wall)
    elif cls == BRICK:
        d = _stone(N)
    elif cls == METAL:
        d = _metal(N, mat.f["aniso"] >= 1.0)
    elif cls == FACADE:
        d = 0.7 * _concrete(N, True)  # the walls between the windows
    elif cls == WOOD:
        d = _wood(N, mat.f["aniso"] >= 1.0)
    elif cls == FOLIAGE:
        d = _foliage(N)
    else:
        d = _other(N)
    d = d - d.mean()  # around the local mean: hollows and cracks darken, the rest lifts a little
    # Where to add it: not on protected texels (edges, lettering, lamps), less where the
    # upscaled base already has strong texture of its own, none on the window panes.
    lum = luminance(core)
    local = np.sqrt(np.maximum(gauss_wrap(lum * lum, 2.0) - gauss_wrap(lum, 2.0) ** 2, 0.0))
    flat = 1.0 - 0.6 * smoothstep(10.0, 35.0, local)
    hh, ss, vv = hsv(core)
    # Lamps, highlights: bright and saturated, or much brighter than their surroundings (a
    # white wall is neither).
    glow = smoothstep(0.85, 0.95, vv) * smoothstep(0.4, 0.6, ss)
    spot = smoothstep(215.0, 240.0, core.max(-1)) * smoothstep(15.0, 35.0, lum - gauss_wrap(lum, 8.0))
    hot = np.maximum(glow, spot)
    if cls == GRASS:  # grass detail on the grass only (paths, kerbs painted into the texture)
        hot = np.maximum(hot, 1.0 - smoothstep(0.08, 0.2, ss) * ((hh > 45) & (hh < 175)))
    weight = detail * (1.0 - hd(mat.protect).clip(0, 1)) * np.pad(flat * (1.0 - hot), pad_px, mode="wrap")
    if cls not in (ASPHALT, MARKING, GRASS, DIRT):
        # No detail on window panes nor next to them (frames stay clean), nor on anything the
        # glass pass could take for glass: tools/glass_textures.py finds the panes again from
        # these colours (glass blues, and the light texels around them: painted clouds, white
        # panes), and modulated texels can cross its thresholds either way.
        # Judged on the whole padded tile: the gutter holds the base pack's own context texels,
        # which the glass pass reads too. Exactly untouched inside (a +-1 rounding change can
        # cross a threshold), fading in over a few texels outside.
        glassy = glass_colours(up)
        if panes is not None:
            glassy |= panes
        hard = dilate(glassy, 1)
        weight *= (1.0 - gauss_wrap(dilate(glassy, 3).astype(np.float32), 1.0).clip(0, 1)) * ~hard
    d = np.pad(d, pad_px, mode="wrap") * weight
    out = up * (1.0 + np.clip(d, -0.6, 0.6)[..., None])
    if tint is not None:  # grass: dry yellowish vs lush blue-green patches
        t = np.pad(tint, pad_px, mode="wrap")[..., None] * weight[..., None]
        out += 0.08 * luminance(up)[..., None] * t * np.array([0.9, 0.4, -0.6], np.float32)
    out = np.clip(out, 0, 255)
    if cls not in (ASPHALT, MARKING, GRASS, DIRT):  # panes, glass colours: exactly as upscaled
        out = np.where(hard[..., None], up, out)
    return out, refl, panes


# ----------------------------------------------------------------------------------------------
# Validation sheet

def contact_sheet(stem, items, thumb=128, cols=12, rows_per_page=7):
    """items: list of (rgba, class, caption lines). Labelled thumbnails grouped by class (car
    parts last, on their own pages), written as stem_0.png, stem_1.png ... Returns the paths."""
    order = sorted(range(len(items)), key=lambda i: (items[i][1], i))
    pages, page = [], []
    for i in order:
        if len(page) == cols * rows_per_page or (page and items[i][1] == CAR and items[page[-1]][1] != CAR):
            pages.append(page)
            page = []
        page.append(i)
    if page:
        pages.append(page)
    lines = max(len(it[2]) for it in items) + 1
    head = 12 * lines + 2
    cw, ch = thumb + 6, thumb + head + 4
    paths = []
    for n_page, chunk in enumerate(pages):
        rows = (len(chunk) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * cw, rows * ch), (24, 24, 28))
        d = ImageDraw.Draw(sheet)
        for n, i in enumerate(chunk):
            rgba, cls, caption = items[i]
            rgb = rgba[..., :3].copy()
            if (rgba[..., 3] == 0).any():
                chk = ((np.indices(rgb.shape[:2]).sum(0) // 2) % 2 * 50 + 90).astype(np.uint8)
                rgb[rgba[..., 3] == 0] = chk[rgba[..., 3] == 0][:, None]
            im = Image.fromarray(rgb)
            sc = thumb / max(im.width, im.height)
            im = im.resize((max(1, round(im.width * sc)), max(1, round(im.height * sc))), Image.NEAREST)
            x, y = (n % cols) * cw, (n // cols) * ch
            d.rectangle((x, y, x + cw - 2, y + head - 2), fill=CLASS_COLOURS[cls])
            for k, text in enumerate([CLASS_NAMES[cls]] + list(caption)):
                d.text((x + 3, y + 1 + 12 * k), text, fill=(0, 0, 0))
            sheet.paste(im, (x + 3, y + head))
        paths.append("%s_%d.png" % (stem, n_page))
        sheet.save(paths[-1])
    return paths


# ----------------------------------------------------------------------------------------------
# Classification fixes that no rule reproduces yet (issue #84): decisions taken one by one on the
# labelled contact sheets of MAP1..MAP6 (tools/hd_textures.py --classes-only), keyed by the
# material (texBase, texSize) of the exported track. refine() now makes the decisions it can
# reproduce exactly; these stay so that the generated packs do not change until the maintainers
# decide how to replace them (docs/plans/20261205_001029_materials_by_rule.md lists them by
# kind): light fittings, a few lettered or painted signs, buildings whose windows the rules do
# not find, timber houses and structures, carved and painted stone, grates, towers and tanks,
# cacti, night-time grass.

_OVERRIDE_KEYS = {
    "MAP1": {
        OTHER: [(693077, 1900558), (1086493, 4587528), (2320443, 2621480), (2620725, 3407918)],
        CONCRETE: [(938823, 3145754)],
        FACADE: [(2508005, 9437244)],
        SIGN: [(2537507, 4456508)],
    },
    "MAP2": {
        OTHER: [(1096357, 393316), (1785101, 9830550)],
        CONCRETE: [(637407, 10485794), (2754829, 6029422)],
        BRICK: [(969125, 3670118), (1118373, 3539042), (1498533, 2752598), (1680549, 917584), (1684901, 917584),
                 (1689253, 917584), (1790195, 1966104), (2190349, 4587670), (2555281, 917624), (2647425, 5242994),
                 (2668673, 5242994), (2779209, 6553650), (2841927, 5636146), (2864709, 5636146), (2892409, 5242930)],
        METAL: [(223485, 8650766), (393959, 4718604)],
        FACADE: [(819399, 5242948), (947877, 5242982), (984229, 3539046), (1051557, 3407972), (1065637, 2359396),
                 (1384101, 4325468), (1401765, 4325468), (1427365, 1441884), (1433765, 1441884),
                 (1440165, 1310812), (1510053, 1572950), (1733107, 6029336), (1757427, 6029336),
                 (1914277, 1572938), (2532753, 2752632), (2586637, 1835136), (2765437, 2097260),
                 (2811773, 5242936), (2831373, 5242936), (2831943, 2359348), (2834359, 3276856)],
        SIGN: [(840647, 1572932)],
        WOOD: [(342005, 6553622), (368373, 6553622), (432653, 4194506), (792333, 3276952), (1025189, 6553700),
                 (2544273, 2621560), (2622221, 1048704), (2740863, 2097264), (2929065, 3276850)],
    },
    "MAP3": {
        OTHER: [(1538261, 5243028), (2387157, 4194368)],
        MARKING: [(637397, 13107400)],
        CONCRETE: [(239811, 5636112), (2526421, 10485794), (2531363, 10485794)],
        BRICK: [(602037, 5242910), (623285, 5242910), (1459053, 3932260), (1802329, 10485840), (1862313, 4980776),
                 (2346521, 4980776), (2450361, 1703962), (2472365, 3801126), (2526065, 10485794),
                 (2526613, 10485794), (2531399, 10485794), (2532345, 10485794), (2567787, 9961506),
                 (2568149, 9961506)],
        METAL: [(262593, 5505042), (508319, 4718604), (691359, 4456466), (1701479, 1966170), (1755605, 3539078),
                 (2505069, 1310760), (2507733, 1310760)],
        FACADE: [(493751, 2883610), (784307, 2621470), (1031837, 4456502), (1084885, 3539124), (1178999, 6684762),
                 (1421677, 4980836), (1882535, 3932204), (1898663, 3932204), (1935829, 4063356),
                 (1954129, 2883664), (2204569, 4587576), (2262997, 4456560), (2366745, 4456488),
                 (2422485, 4063292), (2568335, 4587554)],
        SIGN: [(928927, 3276850), (975573, 1310920), (1239253, 6422684), (1750715, 5636120), (1760605, 10485840),
                 (2439125, 1703996)],
    },
    "MAP4": {
        GRASS: [(1257825, 6160534), (1282657, 6029462)],
        CONCRETE: [(1830449, 3407918)],
        BRICK: [(2705059, 3539008)],
        METAL: [(511841, 2097406), (529761, 2097406), (538721, 2097406), (1223223, 16646176)],
        FACADE: [(923715, 4980760), (943939, 4980760), (964163, 4980760), (1078881, 9437344), (1086521, 7208996),
                 (1116513, 6291616), (1238265, 9437244), (1415919, 3670086), (1550945, 8388736), (2495659, 4980808)],
        FOLIAGE: [(1334265, 6291516)],
        SIGN: [(212833, 16646398), (476001, 2097406), (493921, 2097406), (502881, 2097406), (695375, 4194320),
                 (839777, 6553800), (866145, 6553800), (898883, 1441818), (1001529, 6422566), (1048089, 4194320),
                 (1380705, 1179796), (1590499, 2949240), (1670371, 2359412), (1804235, 2228328),
                 (2139427, 4456508), (2157603, 4456508), (2243771, 2883672), (2419021, 4980754), (2830587, 1048592)],
        WOOD: [(1118211, 4587556)],
    },
    "MAP5": {
        OTHER: [(253361, 4587538), (2377977, 1310738)],
        DIRT: [(1705761, 2621530)],
        CONCRETE: [(2355037, 10485792)],
        BRICK: [(625605, 3145890), (676805, 5243040), (760261, 13107350), (1257523, 6946922), (1330629, 6946922),
                 (1341233, 6946922), (1358533, 6946922), (1847493, 5242964), (1973855, 4849738)],
        METAL: [(107461, 2097406), (116421, 2097406), (564627, 4849710), (1165509, 4063358), (1210681, 4849776),
                 (1598077, 1966148), (1849883, 4325460), (2033833, 2359322), (2277885, 6684724),
                 (2279277, 6684724), (2347241, 1835042)],
        FACADE: [(1742877, 2490454), (1915927, 1572944), (1919941, 7340108), (1922835, 7340108),
                 (2312901, 2621490), (2318329, 2490418), (2374959, 2359314), (2383939, 2621464), (2394947, 1835032)],
        SIGN: [(902085, 3145868), (982605, 786550), (1729821, 3145814), (2072155, 7209032)],
    },
    "MAP6": {
        BRICK: [(916025, 4587672)],
        METAL: [(270393, 2097406), (297273, 2097406), (644867, 1179666), (650243, 1179666), (1925177, 2097248),
                 (2290425, 8126526), (2367801, 6684724)],
        FACADE: [(1374651, 4325456), (1812225, 6815798), (1839617, 6029366), (1857593, 3276896),
                 (1867675, 3276896), (2066577, 3801172), (2221369, 6029384)],
        FOLIAGE: [(1124111, 5505064), (1146383, 5505064), (1715977, 8388654)],
        SIGN: [(195129, 12321022), (279353, 2097406), (527161, 3408078), (1251259, 5242960), (1449017, 4587648),
                 (1808697, 8257634), (1809309, 8257634), (1841721, 2621538), (1990039, 7209050),
                 (2244045, 4587590), (2322933, 1703996)],
        WOOD: [(704825, 2359480), (1030163, 2490404), (1430329, 4587648), (1654951, 3276908)],
    },
}

OVERRIDES = {track: {key: cls for cls, keys in by.items() for key in keys} for track, by in _OVERRIDE_KEYS.items()}
