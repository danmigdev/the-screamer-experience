"""Measure cockpit controls on local pictures for the fitted DashKit builder.

The outline, window and slat detectors build on this project's #152 and
#153 experiments. All positions are in picture pixels. Circle radii use
picture columns, with the original display aspect applied to the rows.
"""

import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dash3d import (ASPECT_Y, GAUGE_KINDS, GAUGE_RADII, HOOD_BEZEL, LAMP_ALWAYS, LAMP_GEAR,
                    LAMP_HIGHBEAM, LAMP_INSTRUMENT, LAMP_SHIFT, opponent, outline_region,
                    sample_regions, silhouette, stretched, to_picture)


ROUND_RAYS = 48
ROUND_SCALES = tuple(5.0 * 1.2 ** k for k in range(14))   # stretched pixels: blob radii, 5 to ~45
ROUND_SEEDS = (0.8, 1.0, 1.25, 2.0, 3.0, 4.0)
ROUND_BLOB = 3.0          # opponent levels: the weakest blob that seeds circles
ROUND_TRY = 0.15          # share of the rays a seeded circle must already hold to be refined
ROUND_EDGE = 4.0          # opponent levels per pixel: the weakest step that counts as an outline
ROUND_TOL = (1.5, 0.12)   # pixels, share of the radius: how far the step may lie from the circle
ROUND_SUPPORT = 0.7       # share of the rays on the dash that must find the outline
ROUND_WHOLE = 0.9         # share of a lamp's or knob's rim that must lie on the dash
CHROMA = (0.3, 14.0)      # lamp colour: the channels' spread, as a share of the brightest and in levels
LAMP_RADIUS = 8.0         # picture columns: the smallest lamp
LAMP_COLOUR = 0.2         # share of a lamp's inside that is lamp-coloured
LAMP_ROW = 3.0            # stretched rows between the centres of lamps in a row
LAMP_LIKE = 0.15          # share of the radius two lamps of a row may differ by
GEAR_ROW = 5              # lamps: the shortest row of gear lamps
DIAL_RADIUS = (12.0, GAUGE_RADII[0])
DIAL_PLAIN = 3.0          # opponent levels: the luminance spread of a plain face
KNOB_RADIUS = (5.0, 9.0)
KNOB_SUPPORT = 0.9
KNOB_COLOUR = 0.05
KNOB_LIGHT = 100.0        # opponent levels
POD_DARK = 0.5
POD_RADIUS = 18.0         # stretched pixels: the smallest floor (as a disc of the same area)
POD_TOL = (2.0, 0.08)
POD_SUPPORT = 0.6         # share of the rays that must find the floor's rim (its lit side fades)
POD_ASPECT = 1.67
POD_DISPLAY = 0.05
POD_DEPTH = 40.0          # opponent levels: how much darker the floor is than its rim
BOLT_CLEAR = 1.08
BOLT_AWAY = 1.3
BOLT_MARGIN = 8
BOLT_CONTRAST = 3.0
BOLT_EVEN = 0.6
BOLT_LONG = 3.0

# The remaster's design for what the rules find (not measured).
LAMP_EMISSION = {LAMP_GEAR: 2.4, LAMP_SHIFT: 2.4, LAMP_HIGHBEAM: 2.2, LAMP_INSTRUMENT: 2.2}
SMALL_DIAL = dict(bezel=3, bezel_mat="dark", tube=0.02)
KNOB_LENGTH = 0.014       # metres
POD_FRAME = 8             # picture pixels
POD_PROUD = 0.02          # metres


def lamp_coloured(rgb):
    """Pixels of a lamp's colour (CHROMA): the brightest channel leads the darkest by at least
    CHROMA[0] of it and by at least CHROMA[1] levels."""
    a = np.asarray(rgb, float)
    hi, lo = a.max(-1), a.min(-1)
    return (hi - lo >= CHROMA[0] * hi) & (hi - lo >= CHROMA[1])


def round_seeds(F, dash):
    """Circles to try (stretched x, y, radius): the scale-space extremes of the colour-opponent
    channels' normalised Laplacian (its magnitude over the three channels) at ROUND_SCALES."""
    stack = []
    for r in ROUND_SCALES:
        s = r / math.sqrt(2.0)
        stack.append(np.sqrt(sum(((s * s) * ndimage.gaussian_laplace(F[..., k], s)) ** 2 for k in range(3))))
    stack = np.stack(stack)
    stack[:, ~dash] = 0.0
    peak = (stack == ndimage.maximum_filter(stack, (3, 5, 5))) & (stack > ROUND_BLOB)
    k, y, x = np.nonzero(peak)
    return [(float(x[i]), float(y[i]), ROUND_SCALES[k[i]]) for i in range(len(x))]


def ray_steps(F, dash, cx, cy, reach, inner=0.0):
    """Along ROUND_RAYS rays from (cx, cy) (stretched), out to `reach` pixels: the distance of the
    strongest colour step (opponent levels per pixel) and its size, and the samples' positions."""
    H, W = dash.shape
    a = np.linspace(0.0, 2.0 * np.pi, ROUND_RAYS, endpoint=False)
    t = np.arange(max(1.5, inner), reach, 0.5)
    X = np.clip(cx + np.cos(a)[:, None] * t, 0.0, W - 1.0)
    Y = np.clip(cy + np.sin(a)[:, None] * t, 0.0, H - 1.0)
    P = np.stack([ndimage.map_coordinates(F[..., k], [Y, X], order=1) for k in range(3)], -1)
    step = np.zeros(P.shape[:2])
    step[:, 1:-1] = np.sqrt(((P[:, 2:] - P[:, :-2]) ** 2).sum(-1))  # over one pixel
    j = np.argmax(step, 1)
    return a, t[j], step[np.arange(len(a)), j]


def on_dash(dash, x, y):
    H, W = dash.shape
    xi, yi = np.round(x).astype(int), np.round(y).astype(int)
    ok = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
    out = np.zeros(len(xi), bool)
    out[ok] = dash[yi[ok], xi[ok]]
    return out


def circle_support(F, dash, cx, cy, r):
    """A circle's outline evidence (ROUND_RAYS rays): (share of the rays whose point on the circle is
    on the dash, share of those whose strongest step lies on the circle and is at least ROUND_EDGE,
    the steps' points on the circle (x, y))."""
    a, d, s = ray_steps(F, dash, cx, cy, 1.5 * r + 2.0, 0.5 * r)
    tol = max(ROUND_TOL[0], ROUND_TOL[1] * r)
    rim = on_dash(dash, cx + np.cos(a) * (r + tol), cy + np.sin(a) * (r + tol))
    hold = rim & (s >= ROUND_EDGE) & (np.abs(d - r) <= tol)
    return rim.mean(), hold.sum() / max(1, rim.sum()), np.stack([cx + np.cos(a[hold]) * d[hold], cy + np.sin(a[hold]) * d[hold]], 1)


def fit_circle(x, y):
    A = np.stack([x, y, np.ones_like(x)], 1)
    p = np.linalg.lstsq(A, -(x * x + y * y), rcond=None)[0]
    cx, cy = -p[0] / 2.0, -p[1] / 2.0
    return cx, cy, math.sqrt(max(cx * cx + cy * cy - p[2], 0.0))


def refine_circle(F, dash, cx, cy, r):
    """A seeded circle refined to its outline steps (least squares, at most four rounds, each moving
    it by less than half its radius): (cx, cy, r, rim share, support)."""
    for _ in range(4):
        rim, hold, pts = circle_support(F, dash, cx, cy, r)
        if len(pts) < 6:
            break
        nx, ny, nr = fit_circle(pts[:, 0], pts[:, 1])
        if math.hypot(nx - cx, ny - cy) > 0.5 * r or abs(nr - r) > 0.3 * r:
            break
        cx, cy, r = nx, ny, nr
    rim, hold, _ = circle_support(F, dash, cx, cy, r)
    return cx, cy, r, rim, hold


def round_outlines(rgb, mask, gauges):
    """The picture's round outlines (the rules above), the dials' faces left out: dicts with
    c (picture X, Y), r (picture columns), rim (share on the dash), support, colour (lamp-coloured
    share of the inside), light (the inside's mean luminance), spread (its spread), ring (the mean
    luminance 1.25 to 1.25 + 3 pixels of the radius out)."""
    rgb = np.asarray(rgb)[..., :3].astype(float)
    S = stretched(rgb)
    F = opponent(S)
    dash = stretched(np.asarray(mask, float), 0) > 0.5
    H, W = dash.shape
    face = [(g["centre"][0] - 0.5, g["centre"][1] * ASPECT_Y - 0.5, g["radius"]) for g in gauges]
    found = []
    for x, y, r in round_seeds(F, dash):
        if any(math.hypot(x - fx, y - fy) < 1.05 * fr + 0.5 * r for fx, fy, fr in face):
            continue
        best = None
        for k in ROUND_SEEDS:
            rim, hold, _ = circle_support(F, dash, x, y, r * k)
            if hold < ROUND_TRY:
                continue
            c = refine_circle(F, dash, x, y, r * k)
            if best is None or c[4] > best[4]:
                best = c
        if best is None or best[4] < ROUND_SUPPORT or best[3] < 0.45 or not 4.5 <= best[2] <= 60.0:
            continue
        if any(math.hypot(best[0] - fx, best[1] - fy) < fr + best[2] for fx, fy, fr in face):
            continue
        found.append(best)
    found.sort(key=lambda c: -c[4])
    kept = []
    for c in found:  # one outline per place and size: the best supported
        if all(math.hypot(c[0] - k[0], c[1] - k[1]) > 0.5 * max(c[2], k[2]) or abs(c[2] - k[2]) > 0.5 * max(c[2], k[2])
               for k in kept):
            kept.append(c)
    ys, xs = np.mgrid[0:H, 0:W]
    col = lamp_coloured(S)
    L = F[..., 0]
    out = []
    for cx, cy, r, rim, hold in kept:
        d = np.hypot(xs - cx, ys - cy)
        inside = (d <= 0.8 * r) & dash
        ring = (d >= 1.25 * r) & (d <= 1.25 * r + 3.0) & dash
        if not inside.any():
            continue
        X, Y = to_picture(cx, cy)
        out.append(dict(c=(X, Y), r=float(r), rim=float(rim), support=float(hold),
                        colour=float(col[inside].mean()), light=float(L[inside].mean()),
                        spread=float(L[inside].std()), ring=float(L[ring].mean()) if ring.any() else 0.0))
    return out


def lamp_functions(lamps):
    """Each lamp's function (lamp function, argument) and name, by the rules above (rows by centre,
    left to right)."""
    rows = []
    for L in sorted(lamps, key=lambda L: L["c"][0]):
        for row in rows:
            if abs(row[0]["c"][1] - L["c"][1]) * ASPECT_Y <= LAMP_ROW:
                row.append(L)
                break
        else:
            rows.append([L])
    singles = []
    for row in rows:
        if len(row) >= GEAR_ROW:
            for g, L in enumerate(row):
                L.update(func=(LAMP_GEAR, g), name="gear%d" % g)
        else:
            singles += row
    singles.sort(key=lambda L: L["c"][0])
    for i, L in enumerate(singles):
        if i == len(singles) - 1:
            L.update(func=(LAMP_SHIFT, 0), name="shift")
        elif i == 0:
            L.update(func=(LAMP_HIGHBEAM, 0), name="highbeam")
        else:
            L.update(func=(LAMP_INSTRUMENT, 0), name="instruments%d" % i)
    for L in lamps:
        L["emission"] = LAMP_EMISSION[L["func"][0]]
    rows.sort(key=lambda row: row[0]["c"][1])
    return [L for row in rows for L in row]  # rows top to bottom, each left to right


def measure_lamps(parts):
    """The lamps among the round outlines (the rules above), with their functions."""
    cand = [p for p in parts if p["r"] >= LAMP_RADIUS and p["colour"] >= LAMP_COLOUR and p["rim"] >= ROUND_WHOLE]
    cand = [p for p in cand if not any(q is not p and q["r"] > p["r"] and
                                       math.hypot(p["c"][0] - q["c"][0], (p["c"][1] - q["c"][1]) * ASPECT_Y) < q["r"]
                                       for q in cand)]
    lamps = [dict(c=p["c"], r=p["r"]) for p in cand
             if any(q is not p and abs(q["c"][1] - p["c"][1]) * ASPECT_Y <= LAMP_ROW
                    and abs(q["r"] - p["r"]) <= LAMP_LIKE * max(q["r"], p["r"]) for q in cand)]
    return lamp_functions(lamps)


def measure_small_dials(parts, gauges, inside):
    """Small plain dials among the round outlines (the rules above)."""
    if len(gauges) < 2:
        return []
    xs = sorted(g["centre"][0] for g in gauges)
    out = []
    for p in parts:
        x, y = p["c"]
        if not DIAL_RADIUS[0] <= p["r"] < DIAL_RADIUS[1] or p["spread"] >= DIAL_PLAIN or p["colour"] > 0.0:
            continue
        if not xs[0] < x < xs[-1] or not inside[min(int(y), inside.shape[0] - 1), min(int(x), inside.shape[1] - 1)]:
            continue
        out.append(dict(SMALL_DIAL, name="clock" if not out else "clock%d" % len(out), c=(x, y), r=p["r"]))
    return out


def measure_knobs(parts):
    """The knobs among the round outlines (the rules above)."""
    return [dict(c=p["c"], r=p["r"], length=KNOB_LENGTH) for p in parts
            if KNOB_RADIUS[0] <= p["r"] < KNOB_RADIUS[1] and p["support"] >= KNOB_SUPPORT and p["rim"] >= ROUND_WHOLE
            and p["colour"] <= KNOB_COLOUR and p["light"] - p["ring"] >= KNOB_LIGHT]


def fit_oval(x, y):
    """An axis-aligned ellipse through points (least squares): (cx, cy, half width, half height) or
    None."""
    mx, my = x.mean(), y.mean()
    u, v = x - mx, y - my
    p = np.linalg.lstsq(np.stack([u * u, v * v, u, v], 1), np.ones_like(u), rcond=None)[0]
    if p[0] <= 0.0 or p[1] <= 0.0:
        return None
    cu, cv = -p[2] / (2.0 * p[0]), -p[3] / (2.0 * p[1])
    g = 1.0 + p[0] * cu * cu + p[1] * cv * cv
    return cu + mx, cv + my, math.sqrt(g / p[0]), math.sqrt(g / p[1])


def rim_steps(L, cx, cy, far, floor):
    """Along ROUND_RAYS rays from (cx, cy) (stretched), out to `far` pixels: the first points where
    the luminance rises halfway from the floor's (`floor`) to the ray's brightest (a dark floor's lit
    rim); rays whose brightest is not POD_DEPTH above the floor find none."""
    H, W = L.shape
    a = np.linspace(0.0, 2.0 * np.pi, ROUND_RAYS, endpoint=False)
    t = np.arange(0.0, far, 0.5)
    X = np.clip(cx + np.cos(a)[:, None] * t, 0.0, W - 1.0)
    Y = np.clip(cy + np.sin(a)[:, None] * t, 0.0, H - 1.0)
    P = ndimage.map_coordinates(L, [Y, X], order=1)
    top = P.max(1)
    above = P > (0.5 * (floor + top))[:, None]
    j = np.argmax(above, 1)
    ok = (top - floor >= POD_DEPTH) & above[np.arange(len(a)), j]
    return cx + np.cos(a[ok]) * t[j[ok]], cy + np.sin(a[ok]) * t[j[ok]]


def measure_pods(rgb, mask, gauges, inside):
    """The pods beside the cluster (the rules above): dicts c, w, h (picture pixels, the housing's
    outer size), frame, proud."""
    rgb = np.asarray(rgb)[..., :3].astype(float)
    S = stretched(rgb)
    F = opponent(S)
    L = F[..., 0]
    dash = stretched(np.asarray(mask, float), 0) > 0.5
    H, W = dash.shape
    ys, xs = np.mgrid[0:H, 0:W]
    beside = dash & ~(stretched(inside.astype(float), 0) > 0.5)
    for g in gauges:
        beside &= np.hypot(xs + 0.5 - g["centre"][0], ys + 0.5 - g["centre"][1] * ASPECT_Y) > HOOD_BEZEL * g["radius"]
    if not beside.any():
        return []
    col = lamp_coloured(S)
    floor = ((L < POD_DARK * np.median(L[beside])) | col) & beside
    floor = ndimage.binary_fill_holes(ndimage.binary_opening(floor, np.ones((3, 3), bool)))
    lab, n = ndimage.label(floor)
    out = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        comp = lab == k
        if comp.sum() < math.pi * POD_RADIUS ** 2:
            continue
        if sl[0].start <= 1 or sl[1].start <= 1 or sl[0].stop >= H - 1 or sl[1].stop >= W - 1:
            continue
        cy, cx = ndimage.center_of_mass(comp)
        r0 = math.sqrt(comp.sum() / math.pi)
        dark = comp & ~col
        if not dark.any():
            continue
        level = float(np.median(L[dark]))
        Lf = np.where(col, level, ndimage.gaussian_filter(L, 1.0))  # the display is floor
        oval = None
        for _ in range(2):  # rays from the floor's centre, then from the fitted oval's
            px, py = rim_steps(Lf, cx, cy, 2.0 * r0, level)
            fit = fit_oval(px, py) if len(px) >= 12 else None
            for _ in range(2):  # drop the steps far from the oval, fit again
                if fit is None:
                    break
                ox, oy, rx, ry = fit
                e = np.abs(np.hypot((px - ox) / rx, (py - oy) / ry) - 1.0) * min(rx, ry)
                keep = e <= max(POD_TOL[0], POD_TOL[1] * min(rx, ry))
                if keep.sum() < 12:
                    break
                fit = fit_oval(px[keep], py[keep]) or fit
            if fit is None:
                break
            oval = fit
            cx, cy, r0 = fit[0], fit[1], math.sqrt(fit[2] * fit[3])
        if oval is None:
            continue
        ox, oy, rx, ry = oval
        e = np.abs(np.hypot((px - ox) / rx, (py - oy) / ry) - 1.0) * min(rx, ry)
        hold = (e <= max(POD_TOL[0], POD_TOL[1] * min(rx, ry))).sum() / ROUND_RAYS
        inner = ((xs - ox) / rx) ** 2 + ((ys - oy) / ry) ** 2 <= 0.8 ** 2
        rimband = (((xs - ox) / rx) ** 2 + ((ys - oy) / ry) ** 2 >= 1.1 ** 2) & \
                  (((xs - ox) / rx) ** 2 + ((ys - oy) / ry) ** 2 <= 1.3 ** 2) & dash
        if hold < POD_SUPPORT or max(rx, ry) > POD_ASPECT * min(rx, ry) or min(rx, ry) < POD_RADIUS:
            continue
        floor_light = L[inner & ~col].mean() if (inner & ~col).any() else L[inner].mean()
        if col[inner].mean() < POD_DISPLAY or not rimband.any() or L[rimband].mean() - floor_light < POD_DEPTH:
            continue
        X, Y = to_picture(ox, oy)
        out.append(dict(c=(X, Y), w=2.0 * rx + 2 * POD_FRAME, h=2.0 * ry / ASPECT_Y + 2 * POD_FRAME,
                        frame=POD_FRAME, proud=POD_PROUD))
    return out


def measure_bolts(rgb, mask, gauges, inside, parts):
    """The bolts inside the cluster's outline (the rules above): picture points (X, Y)."""
    rgb = np.asarray(rgb)[..., :3].astype(float)
    F = opponent(stretched(rgb))
    dash = stretched(np.asarray(mask, float), 0) > 0.5
    H, W = dash.shape
    ys, xs = np.mgrid[0:H, 0:W]
    look = ndimage.binary_erosion(dash, iterations=BOLT_MARGIN) & (stretched(inside.astype(float), 0) > 0.5)
    for g in gauges:
        look &= np.hypot(xs + 0.5 - g["centre"][0], ys + 0.5 - g["centre"][1] * ASPECT_Y) > BOLT_CLEAR * g["radius"]
    for p in parts:
        look &= np.hypot(xs + 0.5 - p["c"][0], ys + 0.5 - p["c"][1] * ASPECT_Y) > BOLT_AWAY * p["r"]
    resp = np.sqrt(sum(((1.5 ** 2) * ndimage.gaussian_laplace(F[..., k], 1.5)) ** 2 for k in range(3)))
    resp[~look] = 0.0
    py, px = np.nonzero((resp == ndimage.maximum_filter(resp, 7)) & (resp > 6.0))
    a = np.linspace(0.0, 2.0 * np.pi, 24, endpoint=False)
    dy, dx = np.mgrid[-3:4, -3:4]
    disc = np.hypot(dx, dy) <= 3.0
    out, heads = [], []
    for y, x in zip(py, px):
        if y < 7 or x < 7 or y >= H - 7 or x >= W - 7:
            continue
        w = resp[y - 2:y + 3, x - 2:x + 3]  # the head's centre: the response's centroid (a slot splits it)
        y = int(round(y + (w.sum(1) @ np.arange(-2, 3)) / max(w.sum(), 1e-9)))
        x = int(round(x + (w.sum(0) @ np.arange(-2, 3)) / max(w.sum(), 1e-9)))
        if any(abs(x - u) <= 3 and abs(y - v) <= 3 for u, v in heads):  # one head, two peaks
            continue
        ring = np.concatenate([np.stack([ndimage.map_coordinates(F[..., k], [y + t * np.sin(a), x + t * np.cos(a)], order=1)
                                         for k in range(3)], 1) for t in (5.0, 6.5)])
        mean = ring.mean(0)
        spread = math.sqrt(((ring - mean) ** 2).sum(1).mean())
        head = np.percentile(np.sqrt(((F[y - 3:y + 4, x - 3:x + 4][disc] - mean) ** 2).sum(1)), 75)
        if head < BOLT_CONTRAST * (spread + 4.0):
            continue
        if np.percentile(np.sqrt(((ring - np.median(ring, 0)) ** 2).sum(1)), 90) > BOLT_EVEN * head:
            continue
        near = np.sqrt(((F[y - 5:y + 6, x - 5:x + 6] - mean) ** 2).sum(-1)) > 0.5 * head
        lab, _ = ndimage.label(near)
        if lab[5, 5] == 0:
            continue
        blob = lab == lab[5, 5]
        if blob[0].any() or blob[-1].any() or blob[:, 0].any() or blob[:, -1].any() or blob.sum() < 3:
            continue
        v, u = np.nonzero(blob)
        ev = np.linalg.eigvalsh(np.cov(np.stack([u, v]).astype(float)) + 1e-6 * np.eye(2))
        if math.sqrt(ev[1] / max(ev[0], 1e-3)) > BOLT_LONG:
            continue
        heads.append((x, y))
        out.append(to_picture(x, y))
    return out


def measure_details(rgb, mask, gauges, cluster):
    """The round details of the picture (the rules above): dict(lamps, dials (small plain dials),
    knobs, pods, bolts), in the layout's terms."""
    inside = outline_region(cluster["outline"], cluster["closure"], np.asarray(mask).shape)
    parts = round_outlines(rgb, mask, gauges)
    lamps = measure_lamps(parts)
    dials = measure_small_dials(parts, gauges, inside)
    knobs = measure_knobs(parts)
    pods = measure_pods(rgb, mask, gauges, inside)
    taken = [dict(c=d["c"], r=d["r"]) for d in lamps + dials + knobs] + \
            [dict(c=p["c"], r=0.5 * max(p["w"], p["h"] * ASPECT_Y)) for p in pods]
    bolts = measure_bolts(rgb, mask, gauges, inside, taken)
    return dict(lamps=lamps, dials=dials, knobs=knobs, pods=pods, bolts=bolts)


WINDOW_CHROMA = (0.3, 14.0)
WINDOW_SIZE = (12, 8)
WINDOW_FILL = 0.85
WINDOW_CORNER = 0.4
WINDOW_RING = 0.1
WINDOW_LIGHT = 60.0
VENT_BLOCK = (36, 16)
VENT_STEP = 4
VENT_COHERENCE = 0.75
VENT_REPEAT = 0.35
VENT_PERIODS = (4, 18)
VENT_BLOCKS = 20
VENT_AGREE = 0.8
VENT_SLATS = 3

# The remaster's design for what the rules find (not measured).
DISPLAY_EMISSION = 1.4
WINDOW_GLOW_CUT = 40
WINDOW_INSET = dict(radius=2, frame=1.5)
VENT_FRAME = 4
VENT_PROUD = 0.012


def window_colour(rgb):
    """Lamp-coloured pixels that are not the tan leather (WINDOW_CHROMA; cockpit3d's leather rule)."""
    a = np.asarray(rgb, float)
    hi, lo = a.max(-1), a.min(-1)
    hsv = np.asarray(Image.fromarray(np.asarray(rgb, np.uint8)).convert("HSV"), float)
    leather = (hsv[..., 0] > 12) & (hsv[..., 0] < 32) & (hsv[..., 1] > 70) & (hsv[..., 2] > 90)
    return (hi - lo >= WINDOW_CHROMA[0] * hi) & (hi - lo >= WINDOW_CHROMA[1]) & ~leather


def rectangles(sel, close):
    """Boxes (x0, y0, x1, y1; picture pixels, exclusive ends) of the regions of `sel` (closed over
    close x close pixels and filled) that are rectangles by the window rules above."""
    H, W = sel.shape
    region = ndimage.binary_fill_holes(ndimage.binary_closing(sel, np.ones((close, close), bool)))
    lab, _ = ndimage.label(region)
    out = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        comp = lab[sl] == k
        h, w = comp.shape
        if w < WINDOW_SIZE[0] or h < WINDOW_SIZE[1] or comp.mean() < WINDOW_FILL:
            continue
        cw, ch = max(1, w // 5), max(1, h // 5)
        if min(comp[:ch, :cw].mean(), comp[:ch, -cw:].mean(), comp[-ch:, :cw].mean(), comp[-ch:, -cw:].mean()) < WINDOW_CORNER:
            continue
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        ring = np.zeros((H, W), bool)
        ring[max(0, y0 - 3):y1 + 3, max(0, x0 - 3):x1 + 3] = True
        ring[y0:y1, x0:x1] = False
        if ring.any() and (region & ring).sum() / ring.sum() > WINDOW_RING:
            continue
        out.append((x0, y0, x1, y1))
    return out


def measure_windows(rgb, mask, gauges, inside):
    """The displays and light windows of the picture (the rules above), as insets of a layout."""
    rgb = np.asarray(rgb)[..., :3]
    mask = np.asarray(mask, bool)
    H, W = mask.shape
    ys, xs = np.mgrid[0:H, 0:W]
    usable = mask.copy()
    for g in gauges:
        usable &= np.hypot(xs + 0.5 - g["centre"][0], (ys + 0.5 - g["centre"][1]) * ASPECT_Y) > 1.05 * g["radius"]
    colour = window_colour(rgb) & usable
    L = rgb.astype(float) @ np.array([0.3, 0.59, 0.11])
    panel = inside & usable
    out = []
    for box in rectangles(colour, 5):
        out.append(dict(WINDOW_INSET, box=box, func=(LAMP_ALWAYS, 0), emission=DISPLAY_EMISSION,
                        name="display%d" % len(out)))
    if panel.any():
        light = (L > np.median(L[panel]) + WINDOW_LIGHT) & ~window_colour(rgb) & usable & inside
        for box in rectangles(light, 3):
            out.append(dict(WINDOW_INSET, box=box, glow=True, glow_tex="alpha", glow_cut=WINDOW_GLOW_CUT))
    return out


def repeats(profile, period, i):
    """How well the profile around i repeats one period on or back (the better correlation)."""
    best = -1.0
    lo = max(0, i - period)
    a = profile[lo:i + period + 1]
    for shift in (period, -period):
        j = lo + shift
        if j < 0 or j + len(a) > len(profile):
            continue
        b = profile[j:j + len(a)]
        a2, b2 = a - a.mean(), b - b.mean()
        den = math.sqrt((a2 ** 2).sum() * (b2 ** 2).sum())
        if den > 1e-6 and a2.std() > 4.0:
            best = max(best, float((a2 * b2).sum() / den))
    return best


def runs(flags, shortest, gap=0):
    """Runs of True (start, stop) at least `shortest` long, bridging gaps of at most `gap`."""
    out, start, last = [], None, None
    for i, f in enumerate(list(flags) + [False] * (gap + 1)):
        if f:
            if start is None:
                start = i
            last = i
        elif start is not None and i - last > gap:
            if last + 1 - start >= shortest:
                out.append((start, last + 1))
            start = None
    return out


def measure_vents(rgb, mask, gauges, inside):
    """The vents with slats beside the cluster (the rules above), as vents of a layout."""
    L = stretched(np.asarray(rgb)[..., :3].astype(float) @ np.array([0.3, 0.59, 0.11]))
    ok = (stretched(np.asarray(mask, float), 0) > 0.5) & ~(stretched(inside.astype(float), 0) > 0.5)
    H, W = L.shape
    Ls = ndimage.gaussian_filter(L, 0.7)
    gx, gy = ndimage.sobel(Ls, 1), ndimage.sobel(Ls, 0)
    out = []
    for orient in ("h", "v"):
        bh, bw = VENT_BLOCK if orient == "h" else VENT_BLOCK[::-1]
        hits = np.zeros((H, W), bool)
        blocks = []
        for y in range(0, H - bh + 1, VENT_STEP):
            for x in range(0, W - bw + 1, VENT_STEP):
                if not ok[y:y + bh, x:x + bw].all():
                    continue
                ex, ey = (gx[y:y + bh, x:x + bw] ** 2).sum(), (gy[y:y + bh, x:x + bw] ** 2).sum()
                if (ey if orient == "h" else ex) < VENT_COHERENCE * (ex + ey + 1e-9):
                    continue
                blk = Ls[y:y + bh, x:x + bw]
                p = blk.mean(1) if orient == "h" else blk.mean(0)
                p = p - p.mean()
                if p.std() < 6.0:
                    continue
                ac = np.correlate(p, p, "full")[len(p) - 1:] / max((p * p).sum(), 1e-9)
                k = VENT_PERIODS[0] + int(np.argmax(ac[VENT_PERIODS[0]:VENT_PERIODS[1] + 1]))
                if ac[k] >= VENT_REPEAT and ac[1:k].min() <= -0.2 and len(p) // k >= 2:
                    hits[y:y + bh, x:x + bw] = True
                    blocks.append((y, x, k))
        lab, _ = ndimage.label(hits)
        for n, sl in enumerate(ndimage.find_objects(lab), 1):
            y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
            ps = np.array([k for y, x, k in blocks if lab[y, x] == n], float)
            if len(ps) < VENT_BLOCKS:
                continue
            period = float(np.median(ps))
            if (np.abs(ps - period) <= 1.0).mean() < VENT_AGREE:
                continue
            sub = Ls[y0:y1, x0:x1] if orient == "h" else Ls[y0:y1, x0:x1].T  # rows across the slats
            prof = sub.mean(1)
            step = max(2, int(round(period)))
            for a0, a1 in runs([repeats(prof, step, i) >= 0.6 for i in range(len(prof))], int(VENT_SLATS * period), step):
                # the slats: the profile's light lines, at least half its range above their neighbourhood's
                # darkest; the vent spans them, half a period beyond the first and the last
                seg = prof[a0:a1]
                lit = [i for i in range(1, len(seg) - 1) if seg[i] >= seg[i - 1] and seg[i] > seg[i + 1]
                       and seg[i] - seg[max(0, i - step // 2):i + step // 2 + 1].min() >= 0.5 * np.ptp(seg)]
                tol = max(1.5, 0.2 * period)
                best = (0, 0)
                for first in lit:  # evenly spaced: the longest lattice of one period through the lines, one
                    last, k, missed = first, 1, 0  # slat at a time missing at most (hidden by a tab); lines
                    while missed < 2:                 # off the lattice (the tab's own) are left out
                        if any(abs(q - first - k * period) <= tol for q in lit):
                            last, missed = first + k * period, 0
                        else:
                            missed += 1
                        k += 1
                    if last - first > best[1] - best[0]:
                        best = (first, last)
                slats = int(round((best[1] - best[0]) / period)) + 1
                if slats < VENT_SLATS:
                    continue
                lit = [int(round(best[0])), int(round(best[1]))]
                a0, a1 = max(a0, a0 + lit[0] - step // 2), min(a1, a0 + lit[-1] + (step + 1) // 2 + 1)
                core = sub[a0:a1]
                ref = core.mean(1) - core.mean()
                cols = core - core.mean(0)
                corr = (cols * ref[:, None]).sum(0) / (np.sqrt((cols ** 2).sum(0) * (ref ** 2).sum()) + 1e-9)
                for b0, b1 in runs(corr >= 0.45, VENT_BLOCK[1]):  # lines that follow at least loosely,
                    strong = np.nonzero(corr[b0:b1] >= 0.6)[0]           # trimmed to those that follow well
                    if len(strong) < VENT_BLOCK[1]:
                        continue
                    b0, b1 = b0 + strong[0], b0 + strong[-1] + 1
                    if orient == "h":
                        X0, X1, Y0, Y1 = x0 + b0, x0 + b1, (y0 + a0) / ASPECT_Y, (y0 + a1) / ASPECT_Y
                    else:
                        X0, X1, Y0, Y1 = x0 + a0, x0 + a1, (y0 + b0) / ASPECT_Y, (y0 + b1) / ASPECT_Y
                    out.append(dict(kind="rect", c=((X0 + X1) / 2.0, (Y0 + Y1) / 2.0), w=X1 - X0 + 2 * VENT_FRAME,
                                    h=Y1 - Y0 + 2 * VENT_FRAME, frame=VENT_FRAME, slats=slats,
                                    orient=orient, proud=VENT_PROUD, mirror=(X0 + X1) / 2.0 < W / 2.0))
    return out


def measure_boxes(rgb, mask, gauges, cluster):
    """The rectangular details of the picture (the rules above): dict(insets, vents), in the layout's terms."""
    inside = outline_region(cluster["outline"], cluster["closure"], np.asarray(mask).shape)
    return dict(insets=measure_windows(rgb, mask, gauges, inside), vents=measure_vents(rgb, mask, gauges, inside))


def components(selection, minimum):
    """Connected pixel boxes, using exclusive upper bounds."""
    lab, _ = ndimage.label(selection, np.ones((3, 3)))
    for i, (ys, xs) in enumerate(ndimage.find_objects(lab), 1):
        blob = lab[ys, xs] == i
        if blob.sum() >= minimum:
            yield (xs.start, ys.start, xs.stop, ys.stop), blob


def paired_bolts(light, gauges, bolts):
    """Match two known screw heads reflected across the measured dial.

    An uneven surround can hide a slotted head from the plain-ring test.
    Require two separate template hits at the same spot near a gauge corner.
    """
    height, width = light.shape
    result = list(bolts)
    for gauge in gauges:
        x, y = gauge["centre"]
        r = gauge["radius"]
        corners = [(a, b) for a, b in bolts if .65 * r < abs(a - x) < 1.17 * r
                   and .63 * r < abs(b - y) * ASPECT_Y < 1.17 * r]
        if len(corners) < 2:
            continue
        hits = []
        for a, b in corners:
            if not (3 <= a < width - 3 and 3 <= b < height - 3):
                continue
            template = light[int(b) - 3:int(b) + 4, int(a) - 3:int(a) + 4]
            template = template - template.mean()
            contrast = np.linalg.norm(template)
            if contrast < 1:
                continue
            for dx, dy in ((1, -1), (-1, 1), (-1, -1)):
                u, v = int(x + dx * (a - x)), int(y + dy * (b - y))
                if not (9 <= u < width - 9 and 9 <= v < height - 9):
                    continue
                if any(math.hypot(u - p, v - q) < 9 for p, q in result):
                    continue
                region = light[v - 9:v + 10, u - 9:u + 10]
                patches = np.lib.stride_tricks.sliding_window_view(region, (7, 7))
                centred = patches - patches.mean(axis=(-1, -2), keepdims=True)
                level = np.linalg.norm(centred, axis=(-1, -2))
                score = (centred * template).sum(axis=(-1, -2)) / np.maximum(contrast * level, 1.)
                score[(level < .38 * contrast) | (level > 2.7 * contrast)] = 0.
                i, j = np.unravel_index(score.argmax(), score.shape)
                if score[i, j] < .55:
                    continue
                p, q = float(u + j - 5.5), float(v + i - 5.5)
                for other, mx, my, quality in hits:
                    if (other != (a, b) and math.hypot(p - mx, q - my) < 2.5
                            and max(quality, score[i, j]) > .65):
                        result.append(((p + mx) / 2, (q + my) / 2))
                        break
                hits.append(((a, b), p, q, score[i, j]))
    return result


def clipped_lamps(rgb, mask, light):
    """Recover a dashboard lamp row whose bottom halves lie off the sheet."""
    height, width = mask.shape
    selected = (np.ptp(rgb, axis=-1) >= CHROMA[1]) & mask
    boxes = sorted(box for box, _ in components(selected, 24)
                   if box[3] == height and 3 <= height - box[1] < 2 * LAMP_RADIUS
                   and LAMP_RADIUS <= box[2] - box[0] <= 3 * LAMP_RADIUS)
    if len(boxes) < 3 or np.ptp([b[1] for b in boxes]) > LAMP_ROW:
        return [], [], []
    centres = np.array([(b[0] + b[2]) / 2 for b in boxes])
    gaps = np.diff(centres)
    pitch = float(np.median(gaps))
    radius = float(max((b[2] - b[0]) / 2 for b in boxes))
    if np.ptp(gaps) > .2 * pitch or not 2.2 * radius < pitch < 4 * radius:
        return [], [], []
    # Look for the top lip of the shared housing, above the coloured arcs.
    top = min(b[1] for b in boxes)
    left, right = max(0, round(centres[0] - .6 * pitch)), min(width, round(centres[-1] + .6 * pitch))
    start = max(top - int(2 * radius), 0)
    steps = np.diff(light[start:top - 1, left:right], axis=0)
    if not len(steps) or steps.mean(axis=1).max() < ROUND_EDGE:
        return [], [], []
    upper = start + int(steps.mean(axis=1).argmax()) + 1
    bolts = []
    for x in (left, right - int(.4 * pitch)):
        rim = light[upper:top, x:x + int(.4 * pitch)]
        if rim.max() - np.median(rim) > WINDOW_LIGHT:
            i, j = np.unravel_index(rim.argmax(), rim.shape)
            bolts.append((float(x + j + .5), float(upper + i + .5)))
    cy = min(height - .5, top + radius / ASPECT_Y)
    lamps = lamp_functions([dict(c=(float(x), cy), r=radius) for x in centres])
    carrier = dict(box=(left, upper, right, height), mat="dark", proud=.015)
    return lamps, [carrier], bolts


def slider_windows(rgb, mask, light, vents):
    """White stops under neighbouring horizontal grilles mark a slider strip."""
    dots = [box for box, _ in components(mask & (light > 95) & (np.ptp(rgb, axis=-1) < 40), 7)
            if 2 <= box[2] - box[0] <= 8 and 2 <= box[3] - box[1] <= 8]
    groups = []
    for vent in sorted(vents, key=lambda v: v["c"][0]):
        if vent["orient"] != "h":
            continue
        x, y = vent["c"]
        left, right = x - vent["w"] / 2, x + vent["w"] / 2
        edge = y + vent["h"] / 2
        if groups and left - groups[-1][1] <= VENT_FRAME and abs(edge - groups[-1][2]) <= 2 * VENT_FRAME:
            groups[-1][1] = right
        else:
            groups.append([left, right, edge])
    out = []
    for left, right, edge in groups:
        near = [(a, b, c, d) for a, b, c, d in dots
                if left <= a <= right and abs(b - edge) <= 2 * VENT_FRAME]
        if len(near) < 2 or np.ptp([b for a, b, c, d in near]) > LAMP_ROW:
            continue
        box = (max(0, round(left)), min(b[1] for b in near) - 3,
               min(mask.shape[1], round(right)), max(b[3] for b in near) + 3)
        out.append(dict(WINDOW_INSET, box=box, glow=True, glow_tex="alpha", glow_cut=95))
    return out


def clipped_vents(light, mask):
    """Fit the upper arcs of paired outlets clipped by the bottom of the picture."""
    height, width = mask.shape
    arcs = []
    for (a, b, c, d), blob in components((light < 42) & mask, 80):
        if d != height or not 8 < d - b < 35 or not 15 < c - a < 100:
            continue
        y, x = np.where(blob & ~ndimage.binary_erosion(blob))
        keep = (x + a > 0) & (x + a < width - 1) & (y + b < height - 1)
        if keep.sum() < 12:
            continue
        x, y = x[keep] + a + .5, (y[keep] + b + .5) * ASPECT_Y
        cx, cy, radius = fit_circle(x, y)
        error = np.sqrt(np.mean((np.hypot(x - cx, y - cy) - radius) ** 2))
        if error < 2 and radius > 10:
            arcs.append((a, b, c, cx, cy / ASPECT_Y, radius))
    out = []
    for left, top, right, x, y, radius in arcs:
        if not any(abs(t - top) <= LAMP_ROW and 0 < abs(px - x) < 3 * max(radius, r)
                   for _, t, _, px, _, r in arcs):
            continue
        if left == 0 or right == width:
            peers = [p for p in arcs if p[0] and p[2] < width and abs(p[1] - top) <= LAMP_ROW]
            if not peers:
                continue
            a, _, c, cx, y, radius = min(peers, key=lambda p: abs(p[3] - x))
            x = left + cx - a if right == width else right - (c - cx)
        span = 2 * (radius + VENT_FRAME)
        out.append(dict(kind="oval", c=(x, y), w=span, h=span / ASPECT_Y,
                        frame=VENT_FRAME, orient="h", slats=0, proud=VENT_PROUD))
    return out


def corner_panels(rgb, mask):
    """Dense mirrored groups of cool-lit symbols belong to raised corner panels."""
    height, width = mask.shape
    red, green, blue = rgb.astype(float).transpose(2, 0, 1)
    symbols = mask & (green > red * 1.2) & (green > blue * .8) & (green - red > 15)
    symbols &= symbols[:, ::-1]
    y, x = np.where(symbols[:, :width // 5])
    if len(x) < 100 or np.ptp(x) < 32 or np.ptp(y) < 24 or y.min() < height * .8:
        return []
    pad = round(float(np.ptp(x)) * .15)
    left, right = max(0, int(x.min()) - pad), int(x.max()) + 1 + pad
    top, bottom = int(y.min()) - pad, min(height, int(y.max()) + 1 + pad)
    return [dict(WINDOW_INSET, box=(a, top, b, bottom), proud=.01, glow=True, glow_tex="alpha")
            for a, b in ((left, right), (width - right, width - left))]


def hose_segments(selection):
    """Split touching ribbed sleeves and follow their centres along the bend."""
    distance = ndimage.distance_transform_edt(selection)
    segments = []
    for (a, b, _, _), blob in components(distance > 1, 45):
        y, x = np.where(blob)
        depth = distance[y + b, x + a]
        radius = float(np.percentile(depth, 95))
        if not 3 < radius < 10:
            continue
        # A wavefront along the sleeve separates its two ends even when it
        # doubles back. Average cross-sections, giving the edges less weight.
        def travel(start):
            reached = np.zeros_like(blob)
            front = np.zeros_like(blob)
            front[y[start], x[start]] = True
            order = np.zeros_like(blob, dtype=int)
            step = 0
            while front.any():
                order[front] = step
                reached |= front
                front = ndimage.binary_dilation(front, np.ones((3, 3))) & blob & ~reached
                step += 1
            return order[y, x]

        t = travel(travel(0).argmax())
        if t.max() < 2 * radius:
            continue
        points = []
        for u in np.linspace(0, t.max(), 1 + round(t.max() / radius)):
            w = np.exp(-.5 * ((t - u) / (radius * .55)) ** 2) * depth ** 2
            points.append((float(a + .5 + w @ x / w.sum()), float(b + .5 + w @ y / w.sum())))
        if sum(points[0]) > sum(points[-1]):
            points.reverse()
        segments.append((points, radius, y + b, x + a))
    return segments


def braided_hoses(rgb, mask, gauges):
    """Paired blue sleeves, partly hidden by a crossing pair of warm sleeves."""
    if len(gauges) < 2:
        return []
    left = min(g["centre"][0] - g["radius"] for g in gauges)
    right = max(g["centre"][0] + g["radius"] for g in gauges)
    x = np.arange(mask.shape[1])
    r, g, b = rgb.astype(float).transpose(2, 0, 1)
    cool = mask & (b > 1.35 * r) & (b > 1.15 * g) & (b - r >= 10)
    if not (cool[:, x < left].any() and cool[:, x > right].any()):
        return []
    warm = mask & (r > 1.4 * b) & (g > 1.2 * b) & (r - b > 12)
    exposed = hose_segments(cool & (x < left))
    crossed = hose_segments(cool & (x > right))
    over = hose_segments(warm & (x > right))
    count = len(exposed)
    if count < 2 or len(crossed) != 2 * count or len(over) < 2:
        return []

    def sleeve(sections, lift):
        path = [p for points, _, _, _ in sections for p in points]
        radius = float(np.median([s[1] for s in sections]))
        samples = np.concatenate([rgb[y, x] for _, _, y, x in sections])
        colours = np.percentile(samples, (85, 25), axis=0).tolist()
        return dict(pts=path, r=radius, colours=colours, lift=lift)

    # Preserve the lane order on both sides of the crossing. Join pieces
    # only if the other material actually covers the intervening segment.
    crossed.sort(key=lambda s: sum(s[0][0]))

    def lane(section):
        return np.mean(section[3] - section[2])

    behind = []
    for a, b in zip(sorted(crossed[:count], key=lane), sorted(crossed[count:], key=lane)):
        trace = np.linspace(a[0][-1], b[0][0], 24).astype(int)
        if warm[trace[:, 1], trace[:, 0]].mean() < .3:
            return []
        behind.append(sleeve((a, b), .012))
    return ([sleeve((s,), .012) for s in exposed] + behind
            + [sleeve((s,), .028) for s in over])


def cross_heads(light, usable):
    """A cross recess separates four bright quadrants on a small dark rim."""
    heads = usable.copy()
    heads[:4, :] = heads[-4:, :] = heads[:, :4] = heads[:, -4:] = False
    axis = np.maximum.reduce([np.roll(light, k, axis=i) for i in (0, 1) for k in range(-2, 3)])
    for dx in (-1, 1):
        for dy in (-1, 1):
            corner = sum(np.roll(light, (dx * i, dy * j), (1, 0))
                         for i in (1, 2) for j in (1, 2)) / 4.
            outside = np.roll(light, (dx * 4, dy * 4), (1, 0))
            heads &= corner > np.maximum(axis, outside) + 10
    y, x = np.where(heads)
    return [(float(a + .5), float(b + .5)) for a, b in zip(x, y)]


def stacked_windows(rgb, centre):
    """Read the whole vertical indicator strip, retaining its original symbols."""
    r, g, b = rgb.transpose(2, 0, 1)
    tinted = centre & (np.ptp(rgb, axis=-1) >= 4) & (g >= r) & (g >= b) & (g < 40)
    cells = [box for box, _ in components(tinted, 20)
             if 6 < box[2] - box[0] and 6 < box[3] - box[1] < 24]
    if len(cells) < 3:
        return []
    starts = np.array([y for _, y, _, _ in cells])
    if (np.ptp(np.diff(starts)) > 2 or np.ptp([box[0] for box in cells]) > 2
            or np.ptp([box[2] for box in cells]) > 2):
        return []
    left = min(p[0] for p in cells) - 2
    right = max(p[2] for p in cells) + 2
    box = (left, cells[0][1] - 2, right, cells[-1][3] + 2)
    return [dict(WINDOW_INSET, box=box, glow=True, glow_tex="alpha", glow_cut=WINDOW_GLOW_CUT)]


def pod_displays(rgb, pods):
    """Find a warm display and the illuminated buttons on its pod floor."""
    r, g, b = rgb.astype(float).transpose(2, 0, 1)
    y, x = np.indices(r.shape)
    out = []
    for pod in pods:
        a, c = pod["c"]
        inside = ((x - a) / pod["w"]) ** 2 + ((y - c) / pod["h"]) ** 2 < .25
        bright = inside & (r > 1.35 * g) & (r - b > 10)
        if bright.sum() < WINDOW_SIZE[0] * WINDOW_SIZE[1]:
            continue
        v, u = np.where(bright)
        box = (int(u.min()), int(v.min()), int(u.max()) + 1, int(v.max()) + 1)
        out.append(dict(WINDOW_INSET, box=box, func=(LAMP_ALWAYS, 0), emission=DISPLAY_EMISSION,
                        name="pod%d" % len(out)))
    return out


def edge_grilles(light, outside, lower):
    """Measure slat peaks and frame spans on grilles clipped at one edge."""
    height, width = light.shape
    out = []
    for (a, b, c, d), blob in components((light < 30) & outside, 100):
        w, h = c - a, d - b
        if b < lower or not 12 <= h < 70 or w < 30 or blob.mean() < .25:
            continue
        if a != 0 and c != width and d != height:
            continue
        # A clipped horizontal grille contains parallel specular strips.
        profile = light[b:d, a:c].mean(axis=1)
        peaks = np.flatnonzero((profile == ndimage.maximum_filter1d(profile, 5))
                               & (profile > max(38, profile.min() + 24)))
        peaks = peaks[(peaks > 1) & (peaks < h - 1)]
        if len(peaks) >= 2 and np.diff(peaks).min() >= 4 and np.ptp(np.diff(peaks)) < 3:
            if d == height or c == width:
                out.append(dict(kind="rect", c=((a + c) / 2, (b + d) / 2), w=w, h=h,
                                frame=VENT_FRAME, slats=len(peaks), orient="h", proud=VENT_PROUD))
        elif a == 0 and .75 * h < w < 1.25 * h and len(peaks) == 1 and h / 4 < peaks[0] < h * .75:
            # One blade across an oval outlet. Fit the aperture with the
            # visible top and bottom ends of the rim at the clipped edge.
            x = max(0., w - h * ASPECT_Y * .75)
            out.append(dict(kind="oval", c=(x, (b + d) / 2), w=(w - x) * 2 + 2 * VENT_FRAME,
                            h=h + 2 * VENT_FRAME, frame=VENT_FRAME, slats=1, orient="h", proud=VENT_PROUD))
    return out


def switch_bank(light, outside, vents, details):
    """Find a row of dark rotary switches below vertical grilles."""
    height, width = outside.shape
    pair = sorted((v for v in vents if v["orient"] == "v"), key=lambda v: v["c"][0])
    if len(pair) != 2 or not pair[0]["c"][0] < width / 2 < pair[1]["c"][0]:
        return
    y, x = np.indices(outside.shape)
    top = round(max(v["c"][1] + v["h"] / 2 for v in pair))
    lower = outside & (y > top)
    dark = lower & (x < width / 2) & (light < 26)
    caps = sorted(box for box, _ in components(dark, 80)
                  if 12 < box[2] - box[0] < 36 and 12 < box[3] - box[1] < 36)
    if len(caps) < 3 or np.ptp([p[3] for p in caps]) > 4:
        return
    centres = [(a + c) / 2 for a, b, c, d in caps]
    pitch = float(np.median(np.diff(centres)))
    if np.ptp(np.diff(centres)) > .2 * pitch:
        return
    cy = float(np.median([(b + d) / 2 for a, b, c, d in caps]))
    radius = float(np.median([(c - a) / 2 for a, b, c, d in caps]))
    details["knobs"].extend(dict(c=(cx, cy), r=radius, length=KNOB_LENGTH) for cx in centres)
    end = round(centres[-1] + 1.5 * pitch)
    details["blocks"].append(dict(box=(0, top, end, height), proud=.02, mat="plastic"))
    lamps = [box for box, _ in components(lower & (x > width / 2) & (light > 160), 60)
             if box[2] - box[0] >= 12 and box[3] - box[1] >= 6]
    if len(lamps) != 4:
        return
    lamps.sort(key=lambda box: box[1])
    if any(abs(a[1] - b[1]) > 2 for a, b in (lamps[:2], lamps[2:])):
        return
    step = lamps[2][1] - lamps[0][1]
    if step < 8:
        return
    left = min(p[0] for p in lamps) - step
    right = max(p[2] for p in lamps) + step // 2
    if not 0 <= left < right < width:
        return
    box = (left, lamps[0][1] - step // 2, right, min(height, lamps[-1][3] + round(1.5 * step)))
    details["insets"].append(dict(WINDOW_INSET, box=box, glow=True, glow_tex="alpha", glow_cut=150))
    details["blocks"].append(dict(box=(right, top, width, height), proud=.02, mat="plastic"))


def radio_rows(amber):
    """Two lines of coloured digits separated by the same wide vertical break."""
    rows = []
    for (_, y0, _, y1), _ in components((amber.sum(axis=1) > 4)[:, None], 6):
        x = np.flatnonzero(amber[y0:y1].any(axis=0))
        if np.ptp(x) < 5 * (y1 - y0):
            continue
        gap = int(np.diff(x).argmax())
        if gap < 6 or gap > len(x) - 7 or x[gap + 1] - x[gap] < y1 - y0:
            continue
        rows.append((y0, y1, int((x[gap + 1] + x[gap]) // 2), int(x[0]), int(x[-1])))
    if len(rows) != 2 or abs(rows[0][2] - rows[1][2]) > 6:
        return []
    pitch = rows[1][0] - rows[0][0]
    if not all(1.5 * (b - a) <= pitch <= 3 * (b - a) for a, b, *_ in rows):
        return []
    return rows


def coiled_lead(rgb, light, left, top, spacing):
    """A chain of separated highlights describes the centre and turns of a coiled cable."""
    y, x = np.indices(light.shape)
    search = (x > left) & (y >= top) & (y < light.shape[0] - spacing)
    glints = []
    for (a, b, c, d), _ in components(search & (light > 30), 6):
        if not (3 <= c - a < spacing and 2 <= d - b < spacing):
            continue
        point = ((a + c) / 2, (b + d) / 2)
        if not glints and point[0] - left > spacing:
            continue
        if glints and math.dist(point, glints[-1]) > .8 * spacing:
            continue
        glints.append(point)
    if len(glints) < 6 or np.ptp([x for x, _ in glints]) < spacing:
        return []
    path = [(glints[0][0], top), *glints]
    pitch = float(np.median(np.linalg.norm(np.diff(path, axis=0), axis=1)))
    samples = rgb[[int(y) for _, y in glints], [int(x) for x, _ in glints]]
    colours = np.percentile(samples, (30, 80), axis=0).tolist()
    return [dict(pts=path, r=.8 * pitch, coil=True, turns=len(path), colours=colours, lift=.012)]


def radio_stack(rgb, outside, light, details):
    """Measure a raised console with two rows of displays and controls above."""
    height, width = light.shape
    r, g, b = rgb.astype(float).transpose(2, 0, 1)
    y, x = np.indices(light.shape)
    amber = outside & (x > width / 2) & (r > 1.35 * g) & (r > 1.4 * b) & (r - b > 10)
    rows = radio_rows(amber)
    if not rows:
        return
    top, _, split, _, _ = rows[0]
    pitch = rows[1][0] - top
    half = max(max(m - a, b - m) for _, _, m, a, b in rows)
    rims = ((x >= split - half) & (x <= split + half) & (light > 35)
            & (y > top - 1.5 * pitch) & (y < top - .2 * pitch))
    knobs = [box for box, _ in components(ndimage.binary_closing(rims), 60)
             if .7 * pitch < box[2] - box[0] < 1.5 * pitch and .7 * pitch < box[3] - box[1] < 1.5 * pitch]
    if len(knobs) != 2:
        return
    for a, b, c, d in knobs:
        details["knobs"].append(dict(c=((a + c) / 2, (b + d) / 2),
                                     r=(c - a + ASPECT_Y * (d - b)) / 4, length=KNOB_LENGTH))
    pad = max(1, pitch // 6)
    screens = []
    for y0, y1, m, _, _ in rows:
        screens.extend([(m - half, y0 - pad, m - pad, y1 + pad),
                        (m + pad, y0 - pad, min(width, m + half), y1 + pad)])
    for (a, b, c, d), _ in components((light < 10) & outside, 100):
        if d == height and a > width / 2 and c - a > 2 * half and d - b < pitch:
            screens.append((a, b, c, d))
    for i, box in enumerate(screens):
        details["insets"].append(dict(WINDOW_INSET, box=box, func=(LAMP_ALWAYS, 0), emission=DISPLAY_EMISSION,
                                      name="radio%d" % i))
    # A lit switch bank below the radio is a backlit panel, separate from
    # the four displays. Preserve the artwork for all switches in its inset.
    for panel in details["insets"]:
        a, b, c, d = panel["box"]
        if b > rows[-1][1] and len(list(components(amber[b:d, a:c], 20))) == 4:
            panel.clear()
            panel.update(WINDOW_INSET, box=(a, b, c, d), glow=True)
    details["blocks"].append(dict(box=(split - half - 2 * pitch, top - 2 * pitch, width, height),
                                  mat="plastic", proud=.03))
    details["hoses"].extend(coiled_lead(rgb, light, split - 1.5 * pitch, rows[-1][1] + 2 * pad, pitch))


def recover_edges(art, details):
    rgb, mask = art.rgb, art.mask
    light = rgb.astype(float) @ np.array([.3, .59, .11])
    details["bolts"] = paired_bolts(light, art.measured_gauges, details["bolts"])
    details["insets"].extend(slider_windows(rgb, mask, light, details["vents"]))
    details["insets"].extend(corner_panels(rgb, mask))
    details["vents"].extend(clipped_vents(light, mask))
    details["hoses"] = braided_hoses(rgb, mask, art.measured_gauges)
    gauges = sorted(art.measured_gauges, key=lambda g: g["centre"][0])
    if len(gauges) >= 2:
        left, right = gauges[0], gauges[-1]
        x = np.arange(mask.shape[1])
        centre = mask & (x > left["centre"][0] + left["radius"]) & (x < right["centre"][0] - right["radius"])
        outside = mask & ((x < left["centre"][0] - 1.5 * left["radius"])
                          | (x > right["centre"][0] + 1.5 * right["radius"]))
        strip = stacked_windows(rgb, centre)
        details["insets"].extend(strip)
        details["insets"].extend(pod_displays(rgb, details["pods"]))
        if not details["vents"]:
            lower = min(g["centre"][1] - g["radius"] * .6 for g in gauges)
            details["vents"].extend(edge_grilles(light, outside, lower))
        switch_bank(light, outside, details["vents"], details)
        radio_stack(rgb, outside, light, details)
        if not details["bolts"]:
            usable = mask & ~outside
            y = np.arange(mask.shape[0])[:, None]
            for gauge in gauges:
                a, b = gauge["centre"]
                usable &= np.hypot(x - a, (y - b) * ASPECT_Y) > gauge["radius"] * BOLT_CLEAR
            details["bolts"] = cross_heads(light, usable)
    if not details["lamps"]:
        lamps, carriers, bolts = clipped_lamps(rgb, mask, light)
        details["lamps"] = lamps
        details["blocks"].extend(carriers)
        for x, y in bolts:
            if all(math.hypot(x - a, y - b) > 5 for a, b in details["bolts"]):
                details["bolts"].append((x, y))


def wood_brow(wood, outline, gauges):
    """Align the top of a twin-dial frame to the continuous wood edge.

    A highlight on the padded dash can be stronger than the seam above
    one dial. Fit the top of the measured veneer across breaks at bezels
    and lamps. Keep the existing shoulders and the original texture box.
    """
    if len(gauges) != 2:
        return outline
    left, right = sorted(gauges, key=lambda g: g["centre"][0])
    a, b = left["centre"][0], right["centre"][0]
    radius = min(left["radius"], right["radius"])
    lo, hi = a - radius, b + radius
    x, y = np.asarray(outline, float).T
    band = (x > lo) & (x < hi)
    if radius <= 0 or band.sum() < 5 or np.any(np.diff(x[band]) <= 0):
        return outline

    # Only use wood close to the rim. A clear majority of the span,
    # including both dials, must support a single shallow curve.
    u = np.arange(wood.shape[1]) + .5
    top = silhouette(wood) + .5
    height = radius / ASPECT_Y
    rim = np.interp(u, x[band], y[band])
    near = (u > lo) & (u < hi) & wood.any(0) & (np.abs(top - rim) < .45 * height)
    if near.sum() < .6 * (hi - lo):
        return outline
    edge = np.polynomial.Polynomial.fit(u[near], top[near], 2)
    good = near & (np.abs(top - edge(u)) < .06 * height)
    if good.sum() < .6 * (hi - lo) or not good[u < a].any() or not good[u > b].any():
        return outline
    edge = np.polynomial.Polynomial.fit(u[good], top[good], 2)
    gap = edge(x[band]) - y[band]
    if np.ptp(gap) < .18 * height or np.max(np.abs(edge.deriv()(np.array([lo, hi])))) > .45:
        return outline

    # Allow for the rolled rim above the veneer. Fade into the unchanged
    # sides over the outer half of each dial.
    t = np.clip(np.minimum(x - lo, hi - x) / radius, 0., 1.)
    adjusted = y + t * t * (3 - 2 * t) * (edge(x) - .12 * height - y)
    # A missing strip of veneer above a dial must not allow the fit
    # to cut across its bezel. Check the interpolated rim too.
    rim = np.interp(u, x[band], adjusted[band])
    for gauge in gauges:
        cx, cy = gauge["centre"]
        if np.any(np.hypot(u - cx, np.maximum(cy - rim, 0.) * ASPECT_Y) < 1.2 * gauge["radius"]):
            return outline
    return list(zip(x, adjusted))


def layout(art, spec):
    """Replace all hand positions while keeping the fitted gauges and materials."""
    rgb, mask, gauges = art.rgb, art.mask, art.measured_gauges
    cluster = spec["cluster"]
    details = measure_details(rgb, mask, gauges, cluster)
    details.update(measure_boxes(rgb, mask, gauges, cluster))
    details["dials"] = [d for d in spec.get("dials", []) if d["name"] in GAUGE_KINDS] + details["dials"]
    details["blocks"] = []
    details["hoses"] = []
    recover_edges(art, details)
    if spec.get("wood"):
        wood = sample_regions(rgb, mask, gauges, spec)["wood"]
        details["cluster"] = dict(cluster, outline=wood_brow(wood, cluster["outline"], gauges))
    return dict(spec, **details)
