r"""3D dashboards of the Screamer cars, modelled from the original cockpit pictures (cockpit round
2; used by tools/cockpit3d.py).

The original in-car view of each car (GAME\COCKnnAH.PKC) is the reference for layout, shapes and
colours. Round 1 projected that picture onto a relief: right from the driver's eye only, and
beyond the picture's sides (wide screens) a smoothed surface in the edge colours. Here every part
is geometry:

- the dash body: a loft across the whole cabin, door to door (stations every ~5 cm), its profile
  from the windscreen base over the dash top, a rounded lip, the facia leaning towards the knees,
  down to a knee roll and the underside; the lip line comes from the picture's dash top (seen from
  the eye it is the picture's silhouette), the passenger half mirrors it; material bands (leather,
  wood) as proud panels with a seam;
- the instrument cluster: binnacle hood (rolled rim, inner walls, outer shell; pod, cowl or brow),
  the recessed panel behind it with real holes, one recessed tube per dial with a bezel ring, a
  flat dial face (the picture's dial, upscaled, as its texture) and a glass cover;
- details placed where the picture has them: vents with slats, knobs, bolts, lamps (lens textures
  from the picture), lamp strips and displays (inset, textured), switch panels; per car extras
  (phone cable, hoses, canopy struts);
- what the picture does not show, in the same style: the passenger side (mirrored vents, glovebox
  line), the centre stack down to the console, door cards meeting the dash.

Placement rule ("faithful from the eye"): a part seen in the picture at (X, Y) is placed on the
eye's sight line through (X, Y), at its design depth; depth offsets (rims, tube walls, hood
shells) run along sight lines. From the driver's eye the 3D dash lines up with the picture; from
anywhere else it is a real volume (parallax, shadows, reflections).

Night: the dial numbers and ticks (the face texture's alpha) are drawn again as a glow overlay in
the car's instrument tint (kind 12), lamps and displays are switched overlays (kind 13), dial
glass is kind 14 (drawn in the engine's glass pass), needles glow; the model record carries one
instrument light (position, direction, colour, range) for the engine's local lights.

Picture coordinates: 640 x 400 shown 4:3 (rows 1.2 times as tall as columns are wide). The gauges
(the dials with needles: centre, face radius, scale) are measured on the user's own picture during
the generation (measure_gauges), and so are the hood around them (measure_hood; round 1's binnacle)
and the dash's shape (measure_cluster, measure_bands, measure_canopy: the cluster's outline, the lip,
the material bands, the canopy), its materials' samples (measure_samples) and its round details
(measure_details: lamps, a small plain dial, knobs, pods, bolts). The other picture positions of the
per-car tables below (the boxes of insets and displays, blocks and vents, the hoses' paths) were
measured by hand with tools/dash_analyse.py (grids, colour classes) and are to be measured on the
user's picture in the same way (issue #79); depths, materials, colours, tints and the dials' bezels
and tubes are the remaster's design.
"""

import math
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

PATTERN_FLAT, PATTERN_ATLAS, PATTERN_ALPHA = 0, 5, 6
PATTERN_SHADE = 0x4000
ASPECT_Y = 1.2


def layer(n):
    """Depth layer bits of the vertex pattern (Scene.hlsl: pulls coplanar overlays forward)."""
    return (int(n) & 0x3F) << 8


# Part kinds added by round 2 (engine: src/Cockpit.h).
KIND_GLOW, KIND_LAMP, KIND_COVER = 12, 13, 14
# Lamp functions (CockpitPart p[6]); p[7] = argument (gear), p[8] = emission.
LAMP_INSTRUMENT, LAMP_HIGHBEAM, LAMP_GEAR, LAMP_ALWAYS, LAMP_SHIFT = 0, 1, 2, 3, 4


def nrm(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def smoothstep(e0, e1, x):
    t = np.clip((np.asarray(x, float) - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# ---- 2D helpers -------------------------------------------------------------------------------

def resample(pts, n, closed=False, tension=0.5):
    """Catmull-Rom curve through the points, n samples evenly spaced by arc length."""
    P = np.asarray(pts, float)
    if closed:
        ext = np.concatenate([P[-1:], P, P[:2]])
    else:
        ext = np.concatenate([2 * P[:1] - P[1:2], P, 2 * P[-1:] - P[-2:-1]])
    dense = []
    segs = len(P) if closed else len(P) - 1
    for i in range(segs):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for t in np.linspace(0.0, 1.0, 24, endpoint=False):
            t2, t3 = t * t, t * t * t
            dense.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 +
                                (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    dense.append(P[0] if closed else P[-1])
    dense = np.array(dense)
    seg = np.linalg.norm(np.diff(dense, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    target = np.linspace(0.0, s[-1], n, endpoint=not closed)
    return np.stack([np.interp(target, s, dense[:, k]) for k in range(P.shape[1])], -1)


def poly_area(p):
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _cross2(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _seg_hit(p, q, a, b):
    """Proper intersection of segments pq and ab (touching ends excluded)."""
    d1, d2 = _cross2(a, b, p), _cross2(a, b, q)
    d3, d4 = _cross2(p, q, a), _cross2(p, q, b)
    return ((d1 > 1e-12 and d2 < -1e-12) or (d1 < -1e-12 and d2 > 1e-12)) and \
           ((d3 > 1e-12 and d4 < -1e-12) or (d3 < -1e-12 and d4 > 1e-12))


def earcut(outer, holes=()):
    """Triangulates a simple polygon with holes (2D). Returns (points (K, 2), triangles (T, 3)),
    counter-clockwise triangles. Holes are bridged into the outline, then ears are clipped."""
    outer = np.asarray(outer, float)
    if poly_area(outer) < 0:
        outer = outer[::-1]
    pts = [tuple(p) for p in outer]
    poly = list(range(len(pts)))
    hs = []
    for h in holes:
        h = np.asarray(h, float)
        if poly_area(h) > 0:
            h = h[::-1]
        hs.append(h)
    hs.sort(key=lambda h: -h[:, 0].max())
    for h in hs:
        base = len(pts)
        pts += [tuple(p) for p in h]
        hi = int(np.argmax(h[:, 0]))
        hp = pts[base + hi]
        # Bridge to the nearest outline vertex the hole point sees.
        edges = [(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly))]
        rest = []
        for h2 in hs:
            if h2 is h:
                continue
            rest += [(tuple(h2[i]), tuple(h2[(i + 1) % len(h2)])) for i in range(len(h2))]
        hedges = [(tuple(h[i]), tuple(h[(i + 1) % len(h)])) for i in range(len(h))]
        order = sorted(range(len(poly)), key=lambda i: (pts[poly[i]][0] - hp[0]) ** 2 + (pts[poly[i]][1] - hp[1]) ** 2)
        k = order[0]
        for i in order:
            q = pts[poly[i]]
            ok = True
            for a, b in edges:
                if _seg_hit(hp, q, pts[a], pts[b]):
                    ok = False
                    break
            if ok:
                for a, b in rest + hedges:
                    if _seg_hit(hp, q, a, b):
                        ok = False
                        break
            if ok:
                k = i
                break
        ring = [base + (hi + j) % len(h) for j in range(len(h) + 1)]
        poly = poly[:k + 1] + ring + [poly[k]] + poly[k + 1:]
    P = np.array(pts)
    tris = []
    idx = list(poly)
    guard = 0
    while len(idx) > 3 and guard < 20000:
        guard += 1
        n = len(idx)
        clipped = False
        for i in range(n):
            a, b, c = idx[(i - 1) % n], idx[i], idx[(i + 1) % n]
            pa, pb, pc = P[a], P[b], P[c]
            cr = _cross2(pa, pb, pc)
            if cr <= 1e-14:
                continue
            inside = False
            for j in idx:
                if j in (a, b, c):
                    continue
                q = P[j]
                if (abs(q[0] - pa[0]) < 1e-12 and abs(q[1] - pa[1]) < 1e-12) or \
                   (abs(q[0] - pb[0]) < 1e-12 and abs(q[1] - pb[1]) < 1e-12) or \
                   (abs(q[0] - pc[0]) < 1e-12 and abs(q[1] - pc[1]) < 1e-12):
                    continue
                if _cross2(pa, pb, q) >= -1e-14 and _cross2(pb, pc, q) >= -1e-14 and _cross2(pc, pa, q) >= -1e-14:
                    inside = True
                    break
            if inside:
                continue
            tris.append((a, b, c))
            del idx[i]
            clipped = True
            break
        if not clipped:
            # Degenerate remainder (collinear points): drop the flattest vertex.
            areas = [abs(_cross2(P[idx[(i - 1) % n]], P[idx[i]], P[idx[(i + 1) % n]])) for i in range(n)]
            del idx[int(np.argmin(areas))]
    if len(idx) == 3 and _cross2(P[idx[0]], P[idx[1]], P[idx[2]]) > 0:
        tris.append(tuple(idx))
    return P, np.array(tris, int).reshape(-1, 3)


def segments_cross(A, B, T, chunk=48):
    """For segments A->B (N, 3): whether each crosses one of the triangles T (M, 3, 3) between its
    end points."""
    d = B - A
    hit = np.zeros(len(A), bool)
    for k0 in range(0, len(T), chunk):
        Tk = T[k0:k0 + chunk]
        e1, e2 = Tk[:, 1] - Tk[:, 0], Tk[:, 2] - Tk[:, 0]
        pp = np.cross(d[:, None], e2[None])
        det = (e1[None] * pp).sum(-1)
        ok = np.abs(det) > 1e-14
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        sv = A[:, None] - Tk[None, :, 0]
        u = (sv * pp).sum(-1) * inv
        q = np.cross(sv, e1[None])
        v = (d[:, None] * q).sum(-1) * inv
        tt = (e2[None] * q).sum(-1) * inv
        hit |= (ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (tt > 1e-6) & (tt < 1 - 1e-6)).any(1)
    return hit


def pull_in(G, anchors, T, iters=30, step=0.88):
    """Grid of points G (nu, nv, 3): while an edge of the grid (rows, columns, diagonals) crosses
    the body, its end points move towards their anchors (concave corners of the low-poly bodies:
    each point can be inside while an edge between two of them cuts a corner). Returns the number
    of moves."""
    nu, nv = G.shape[:2]
    idx = np.arange(nu * nv).reshape(nu, nv)
    pairs = [np.stack([idx[:-1, :].ravel(), idx[1:, :].ravel()], -1),
             np.stack([idx[:, :-1].ravel(), idx[:, 1:].ravel()], -1),
             np.stack([idx[:-1, :-1].ravel(), idx[1:, 1:].ravel()], -1),
             np.stack([idx[1:, :-1].ravel(), idx[:-1, 1:].ravel()], -1)]
    E = np.concatenate([p for p in pairs if len(p)])
    flat = G.reshape(-1, 3)
    anc = np.broadcast_to(anchors, G.shape).reshape(-1, 3)
    moved = 0
    for _ in range(iters):
        bad = segments_cross(flat[E[:, 0]], flat[E[:, 1]], T)
        if not bad.any():
            break
        pts = np.unique(E[bad].ravel())
        flat[pts] = anc[pts] + (flat[pts] - anc[pts]) * step
        moved += len(pts)
    G[:] = flat.reshape(G.shape)
    return moved


# ---- the gauges, measured on the picture --------------------------------------------------------
#
# The instruments with needles (the speedometer, the rev counter, an auxiliary gauge) are found and
# measured on the user's own cockpit picture during the local generation: only the rules are written
# here, never a particular picture's numbers. The work is done on the picture with its rows stretched
# by ASPECT_Y, where a dial that is round on the screen is a circle; the results are in picture
# pixels: X to the right, Y down, continuous (pixel (i, j) covers [i, i + 1) x [j, j + 1)), radii in
# picture columns. Angles are degrees clockwise from 12 o'clock, as the driver sees the dial.
#
# - A dial's scale is a ring of short bright radial marks (ticks), or a coloured arc. Every short,
#   straight bright line of the picture votes along itself for the point it points at; ticks point
#   at their dial's pivot, so the pivots collect the votes. Curved marks that fit a circle (arcs) give
#   centres too.
# - At each candidate the ticks are the radial lines within the ring where most of them lie; the
#   pivot is refined as the point closest to all their lines. The scale is what is left of the circle
#   once its largest gap is taken out (at the bottom, where the needle never goes): its first mark is
#   the zero, its last the full-scale mark. An arc scale runs as far as it is coloured.
# - The face's radius is where the dark face ends: the inner edge of the brightest ring just outside
#   its marks (the bezel, a chrome ring).
# - A gauge lies wholly in the picture and dials do not overlap.
# - The numbers painted along the scale (0, s, 2s, ...) give the full scale: their count, and their
#   digit counts, which fix the step among the steps dial makers use (LABEL_STEPS). A dial whose
#   numbers reach 100 or more is the speedometer (km/h); one whose numbers stay below 100 is the rev
#   counter (thousands of rpm); a dial with a scale but no numbers is an auxiliary gauge (its needle
#   follows a fraction, full scale 1).

GAUGE_KINDS = ("speed", "rpm", "aux")
LABEL_STEPS = (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000)
GAUGE_RADII = (24.0, 100.0)  # picture columns: smaller round parts (lamps, knobs, a clock) carry no needle
TICK_LENGTH = 16             # a straight bright line longer than this (pixels) is not a tick mark


def stretched(a, order=1):
    """The picture (H, W) or (H, W, C) with its rows stretched by ASPECT_Y (bilinear; nearest with
    order 0). Pixel (i, j) of the result is centred on picture X = i + 0.5, Y = (j + 0.5) / ASPECT_Y."""
    a = np.asarray(a)
    H, W = a.shape[:2]
    rows = (np.arange(int(round(H * ASPECT_Y))) + 0.5) / ASPECT_Y - 0.5
    grid = np.meshgrid(rows, np.arange(W, dtype=float), indexing="ij")
    planes = a.reshape(H, W, -1).astype(float)
    out = np.stack([ndimage.map_coordinates(planes[..., c], grid, order=order, mode="nearest")
                    for c in range(planes.shape[2])], -1)
    return out[..., 0] if a.ndim == 2 else out


def to_picture(x, y):
    """Stretched pixel position (centres at integers) -> continuous picture X, Y."""
    return float(x) + 0.5, (float(y) + 0.5) / ASPECT_Y


def bright_lines(L, valid, sigma=1.0, floor=6.0):
    """Thin bright lines (ticks, strokes): pixels whose Hessian says 'bright ridge' (strength above
    floor) inside valid, the strength, and the unit direction along the line."""
    Lxx = ndimage.gaussian_filter(L, sigma, order=(0, 2))
    Lyy = ndimage.gaussian_filter(L, sigma, order=(2, 0))
    Lxy = ndimage.gaussian_filter(L, sigma, order=(1, 1))
    half = (Lxx + Lyy) / 2
    disc = np.sqrt(np.maximum(half ** 2 - (Lxx * Lyy - Lxy ** 2), 0.0))
    across, along = half - disc, half + disc
    strength = np.maximum(-across, 0.0) - np.abs(along)
    # eigenvector of `along`, from whichever row of (H - along I) is better conditioned
    ax, ay = Lxy, along - Lxx
    bx, by = along - Lyy, Lxy
    first = np.hypot(ax, ay) >= np.hypot(bx, by)
    vx, vy = np.where(first, ax, bx), np.where(first, ay, by)
    n = np.hypot(vx, vy)
    vx, vy = np.where(n > 1e-12, vx / np.maximum(n, 1e-12), 1.0), np.where(n > 1e-12, vy / np.maximum(n, 1e-12), 0.0)
    return (strength > floor) & valid, strength, vx, vy


def short_lines(lines, vx, vy, longest=TICK_LENGTH):
    """The line pixels whose straight line through them (same direction within ~25 degrees) is at
    most `longest` pixels long: tick marks and strokes, not edges, slats or frames."""
    H, W = lines.shape
    ys, xs = np.nonzero(lines)
    ux, uy = vx[ys, xs], vy[ys, xs]
    run = np.zeros(len(xs))
    for sign in (-1.0, 1.0):
        alive = np.ones(len(xs), bool)
        for k in range(1, longest + 2):
            px = np.round(xs + sign * ux * k).astype(int)
            py = np.round(ys + sign * uy * k).astype(int)
            inside = (px >= 0) & (px < W) & (py >= 0) & (py < H)
            hit = np.zeros(len(xs), bool)
            q = (py[inside], px[inside])
            hit[inside] = lines[q] & (np.abs(vx[q] * ux[inside] + vy[q] * uy[inside]) > 0.9)
            alive &= hit
            run += alive
    keep = run <= longest
    return xs[keep], ys[keep], ux[keep], uy[keep]


def pivot_votes(xs, ys, ux, uy, w, shape, near=10, far=GAUGE_RADII[1]):
    """Every line pixel votes along its line, both ways, from `near` to `far` pixels away."""
    H, W = shape
    acc = np.zeros(H * W)
    for d in range(int(near), int(far) + 1):
        for sign in (-1.0, 1.0):
            px = np.round(xs + sign * ux * d).astype(int)
            py = np.round(ys + sign * uy * d).astype(int)
            ok = (px >= 0) & (px < W) & (py >= 0) & (py < H)
            np.add.at(acc, py[ok] * W + px[ok], w[ok])
    return ndimage.gaussian_filter(acc.reshape(H, W), 1.2)


def circular_gap(angles):
    """Largest gap (degrees) between sorted angles on the circle: (gap, index of the angle that
    ends the gap clockwise)."""
    a = np.sort(np.asarray(angles, float) % 360.0)
    gaps = np.diff(np.concatenate([a, a[:1] + 360.0]))
    k = int(np.argmax(gaps))
    return float(gaps[k]), (k + 1) % len(a), a


def signed(angle):
    """Angle in (-180, 180]."""
    a = (float(angle) + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


def arc_centres(L, valid):
    """Centres of curved bright marks that follow a circle of a gauge's size over at least a quarter
    turn (a gauge's coloured arc): (x, y, radius) in stretched pixels."""
    marks = (L - ndimage.grey_opening(L, size=(9, 9)) > 30) & valid
    lab, _ = ndimage.label(marks)
    out = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        ys, xs = np.nonzero(lab[sl] == k)
        if len(xs) < 60:
            continue
        x = xs + float(sl[1].start)
        y = ys + float(sl[0].start)
        D, E, F = np.linalg.lstsq(np.stack([x, y, np.ones_like(x)], 1), -(x * x + y * y), rcond=None)[0]
        cx, cy = -D / 2, -E / 2
        r2 = cx * cx + cy * cy - F
        if r2 <= 0:
            continue
        d = np.hypot(x - cx, y - cy)
        if not GAUGE_RADII[0] <= math.sqrt(r2) <= GAUGE_RADII[1] or np.std(d) > 3.0:
            continue
        gap, _, _ = circular_gap(np.degrees(np.arctan2(x - cx, cy - y)))
        if 360.0 - gap >= 90.0:
            out.append((cx, cy, math.sqrt(r2)))
    return out


def polar(img, cx, cy, radii, angles):
    """img sampled (bilinear) at radius r and angle a (degrees clockwise from up) around (cx, cy);
    (len(radii), len(angles)) or (..., C)."""
    R, T = np.meshgrid(np.asarray(radii, float), np.radians(np.asarray(angles, float)), indexing="ij")
    coords = [cy - R * np.cos(T), cx + R * np.sin(T)]
    if img.ndim == 2:
        return ndimage.map_coordinates(img, coords, order=1, mode="nearest")
    return np.stack([ndimage.map_coordinates(img[..., c], coords, order=1, mode="nearest")
                     for c in range(img.shape[2])], -1)


def tick_scale(p, xs, ys, ux, uy, w):
    """The ticks around a candidate pivot p (stretched pixels): refined pivot, the ring (r0, r1)
    where the ticks lie and the ticks' angles (weighted mean per tick), or None."""
    p = np.asarray(p, float)
    for _ in range(5):
        dx, dy = xs - p[0], ys - p[1]
        d = np.hypot(dx, dy)
        radial = (d > 8.0) & (d < GAUGE_RADII[1]) & (np.abs(dx * uy - dy * ux) < d * math.sin(math.radians(10.0)))
        if radial.sum() < 24:
            return None
        hist = np.bincount(np.round(d[radial]).astype(int), weights=w[radial], minlength=int(GAUGE_RADII[1]) + 2)
        hist = np.convolve(hist, np.ones(3) / 3.0, mode="same")
        peak = int(np.argmax(hist))
        r0 = r1 = peak
        while r0 > 0 and hist[r0 - 1] >= 0.25 * hist[peak]:
            r0 -= 1
        while r1 + 1 < len(hist) and hist[r1 + 1] >= 0.25 * hist[peak]:
            r1 += 1
        tick = radial & (d >= r0 - 0.5) & (d <= r1 + 0.5)
        if tick.sum() < 24:
            return None
        # the point closest to every tick pixel's line (weighted least squares)
        nx, ny, ww = -uy[tick], ux[tick], w[tick]
        M = np.array([[np.sum(ww * nx * nx), np.sum(ww * nx * ny)], [np.sum(ww * nx * ny), np.sum(ww * ny * ny)]])
        b = np.array([np.sum(ww * nx * (nx * xs[tick] + ny * ys[tick])), np.sum(ww * ny * (nx * xs[tick] + ny * ys[tick]))])
        if abs(np.linalg.det(M)) < 1e-9:
            return None
        q = np.linalg.solve(M, b)
        if np.hypot(*(q - p)) > 12.0:
            return None
        moved, p = float(np.hypot(*(q - p))), q
        if moved < 0.01:
            break
    ang = np.degrees(np.arctan2(xs[tick] - p[0], p[1] - ys[tick])) % 360.0
    order = np.argsort(ang)
    a, ww = ang[order], w[tick][order]
    # ticks: runs of tick pixels without a gap of more than 2 degrees (closing the circle)
    cut = np.nonzero(np.diff(a) > 2.0)[0] + 1
    groups = np.split(np.arange(len(a)), cut)
    if len(groups) > 1 and a[0] + 360.0 - a[-1] <= 2.0:
        groups = [np.concatenate([groups[-1], groups[0]])] + groups[1:-1]
    ticks = []
    for g in groups:
        if len(g) < 3:
            continue
        t = np.radians(a[g])
        ticks.append(math.degrees(math.atan2(np.sum(ww[g] * np.sin(t)), np.sum(ww[g] * np.cos(t)))) % 360.0)
    return p, (r0, r1), ticks


def arc_scale(p, RGB, r_arc):
    """A coloured arc around p: its ring (r0, r1) and the angles it covers (degrees), or None. A
    pixel is coloured when its strongest channel exceeds 20 and its weakest is below 55 % of it (a
    grey shading or a white mark is not); the ring is where most of the coloured pixels lie, and the
    arc must be one continuous band over at least a quarter turn."""
    angles = np.arange(0.0, 360.0, 0.5)
    radii = np.arange(max(6.0, r_arc - 12.0), r_arc + 12.0, 0.5)
    P = polar(RGB, p[0], p[1], radii, angles)
    hi, lo = P.max(-1), P.min(-1)
    coloured = (hi > 20.0) & (lo < 0.55 * hi)
    ring = coloured.mean(1)
    k = int(np.argmax(ring))
    r0 = r1 = k
    while r0 > 0 and ring[r0 - 1] >= 0.5 * ring[k]:
        r0 -= 1
    while r1 + 1 < len(ring) and ring[r1 + 1] >= 0.5 * ring[k]:
        r1 += 1
    on = coloured[r0:r1 + 1].any(0)
    if on.mean() < 0.25 or on.all():
        return None
    gap, start, a = circular_gap(angles[on])
    span = 360.0 - gap
    if span < 90.0 or on.sum() * 0.5 < 0.9 * span:
        return None  # not one continuous arc
    return (radii[r0], radii[r1]), [float(x) for x in a]


def face_radius(L, p, r_out, span, reach=12.0):
    """Where the dark face ends outside its marks (radius r_out): the inner edge (half-way up) of
    the brightest ring within `reach` pixels outside them (the bezel, a chrome ring), on the median
    brightness over the scale's angles (the median ignores what covers part of the face)."""
    radii = np.arange(max(4.0, r_out - 2.0), r_out + reach, 0.5)
    prof = np.median(polar(L, p[0], p[1], radii, span), 1)
    k = int(np.argmax(prof))
    half = prof[:k + 1].min() + 0.5 * (prof[k] - prof[:k + 1].min())
    j = k
    while j > 0 and prof[j - 1] >= half:
        j -= 1
    if j == 0 or prof[j] <= prof[j - 1]:
        return float(radii[j])
    return float(radii[j - 1] + 0.5 * (half - prof[j - 1]) / (prof[j] - prof[j - 1]))


def otsu(values, bins=64):
    """Otsu's threshold: the level that best splits the values into a dark and a bright class."""
    h, edges = np.histogram(np.asarray(values, float), bins)
    c = (edges[:-1] + edges[1:]) / 2
    w0 = np.cumsum(h)[:-1]
    w1 = h.sum() - w0
    m0 = np.cumsum(h * c)[:-1] / np.maximum(w0, 1)
    m1 = ((h * c).sum() - np.cumsum(h * c)[:-1]) / np.maximum(w1, 1)
    return float(edges[1 + int(np.argmax(w0 * w1 * (m0 - m1) ** 2))])


def scale_labels(L, valid, p, r_face, r_ticks, zero, sweep, exclude):
    """The numbers painted along the scale, clockwise from the zero mark: [(angle from the zero
    mark, digits)], or [] when the dial has no numbers that follow its scale.

    Glyphs: inside the tick ring, the pixels brighter than Otsu's threshold there (the face against
    its markings), without the `exclude` pixels (the ticks, long lines such as a painted gloss). A
    number: glyphs on one text line at most two empty columns apart (or stacked: a broken glyph).
    Its digits: the runs of columns it covers that are as tall as the numbers, each counted as
    round((width + 1) / pitch) digits and at least one (touching digits make one run), the pitch
    being the median width of the runs as wide as a single digit, plus one. The numbers must sit at
    one distance from the pivot, the first at the zero mark, the last at the full-scale mark and the
    others evenly between them."""
    H, W = L.shape
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.hypot(xx - p[0], yy - p[1])
    ring = valid & (d >= 0.25 * r_face) & (d <= r_ticks - 0.5)
    if ring.sum() < 50:
        return []
    marks = ring & (L > otsu(L[ring])) & ~exclude

    def text_groups(marks):
        comp, _ = ndimage.label(marks, np.ones((3, 3), bool))
        boxes = []
        for k, sl in enumerate(ndimage.find_objects(comp), 1):
            if np.sum(comp[sl] == k) >= 3:
                boxes.append((k, sl[1].start, sl[1].stop, sl[0].start, sl[0].stop))
        parent = {k: k for k, *_ in boxes}

        def root(k):
            while parent[k] != k:
                parent[k] = parent[parent[k]]
                k = parent[k]
            return k
        for i, (ka, ax0, ax1, ay0, ay1) in enumerate(boxes):
            for kb, bx0, bx1, by0, by1 in boxes[i + 1:]:
                vert = min(ay1, by1) - max(ay0, by0)
                horiz = min(ax1, bx1) - max(ax0, bx0)
                line = vert >= 0.5 * min(ay1 - ay0, by1 - by0) and -horiz <= 2
                stacked = horiz >= 0.5 * min(ax1 - ax0, bx1 - bx0) and -vert <= 2
                if line or stacked:
                    parent[root(ka)] = root(kb)
        groups = {}
        for k, *_ in boxes:
            groups.setdefault(root(k), []).append(k)
        return [np.isin(comp, ks) for ks in groups.values()]
    groups = text_groups(marks)
    # A group taller than the numbers joins them through something dimmer (a painted gloss): split
    # it at its own Otsu level, once.
    heights = [np.ptp(np.nonzero(g)[0]) + 1 for g in groups]
    if heights:
        tall = 1.6 * float(np.median(heights))
        for g, h in zip(groups, heights):
            if h > tall:
                marks &= ~(g & (L <= otsu(L[g])))
        groups = text_groups(marks)
    labels = []
    for sel in groups:
        ys, xs = np.nonzero(sel)
        cols = np.unique(xs)
        runs = []
        for r in np.split(cols, np.nonzero(np.diff(cols) > 1)[0] + 1):
            rows = ys[(xs >= r[0]) & (xs <= r[-1])]
            runs.append((len(r), int(rows.max() - rows.min() + 1)))
        cx, cy = xs.mean(), ys.mean()
        labels.append(dict(rel=(math.degrees(math.atan2(cx - p[0], p[1] - cy)) - zero) % 360.0,
                           dist=math.hypot(cx - p[0], cy - p[1]), height=ys.max() - ys.min() + 1, size=len(xs),
                           runs=runs))
    if len(labels) < 3:
        return []
    height = float(np.median([lb["height"] for lb in labels]))
    size = float(np.median([lb["size"] for lb in labels]))
    labels = [lb for lb in labels if lb["height"] >= 0.5 * height and lb["size"] >= 0.25 * size]
    for lb in labels:
        lb["rel"] = lb["rel"] - 360.0 if lb["rel"] >= 345.0 else lb["rel"]
    labels = [lb for lb in labels if -15.0 <= lb["rel"] <= sweep + 15.0]
    if len(labels) < 3:
        return []
    dist = float(np.median([lb["dist"] for lb in labels]))
    labels = sorted((lb for lb in labels if abs(lb["dist"] - dist) <= 0.25 * dist), key=lambda lb: lb["rel"])
    for lb in labels:
        lb["runs"] = [w for w, h in lb["runs"] if h >= 0.6 * height]  # full-height glyphs only
    single = [w for lb in labels for w in lb["runs"] if 0.4 * height <= w <= 1.0 * height]
    if len(labels) < 3 or not single:
        return []
    pitch = float(np.median(single)) + 1.0
    rel = np.array([lb["rel"] for lb in labels])
    step = sweep / (len(labels) - 1)
    if abs(rel[0]) > 15.0 or abs(rel[-1] - sweep) > 15.0 or np.any(np.abs(rel - step * np.arange(len(rel))) > 0.3 * step):
        return []
    return [(lb["rel"], sum(max(1, int(round((w + 1.0) / pitch))) for w in lb["runs"])) for lb in labels]


def label_step(digits):
    """The step s of LABEL_STEPS whose labels 0, s, 2s, ... best match the counted digits (the
    first label, 0, is not checked): the best fit must be the only best one and miss by at most one
    digit per four labels; else None."""
    if len(digits) < 3:
        return None
    errors = sorted((sum(abs(len(str(k * s)) - n) for k, n in enumerate(digits) if k), s) for s in LABEL_STEPS)
    (best, s), (second, _) = errors[0], errors[1]
    return s if best <= max(1, (len(digits) - 1) // 4) and second > best else None


def measure_gauges(rgb, mask):
    """The picture's gauges, by the rules above: a list of dict(name (GAUGE_KINDS), centre (X, Y),
    radius (the face's, picture columns), zero, full (the scale's first and last marks, degrees
    clockwise from 12 o'clock), full_scale (km/h, rpm, or 1 for an auxiliary gauge), ticks (count),
    labels (the numbers read, [] for an auxiliary gauge)), in GAUGE_KINDS order. A ring of ticks
    without numbers that follow it is not a gauge (a vent, a bezel's bolts); an auxiliary gauge is a
    coloured arc without numbers. Raises ValueError without a speedometer or when two dials read as
    the same kind."""
    L = stretched(np.asarray(rgb, float)[..., :3] @ np.array([0.3, 0.59, 0.11]))
    RGB = stretched(np.asarray(rgb, float)[..., :3])
    valid = ndimage.binary_erosion(stretched(np.asarray(mask, float), 0) > 0.5, iterations=3)
    lines, strength, vx, vy = bright_lines(L, valid)
    xs, ys, ux, uy = short_lines(lines, vx, vy)
    short = np.zeros(L.shape, bool)
    short[ys, xs] = True
    long_px = ndimage.binary_dilation(lines & ~short, iterations=1)
    w = np.minimum(strength[ys, xs], 40.0) / 40.0
    acc = pivot_votes(xs, ys, ux, uy, w, L.shape)
    peaks = (acc == ndimage.maximum_filter(acc, 31)) & (acc > 0.25 * acc.max())
    py, px = np.nonzero(peaks)
    candidates = [("ticks", (float(x), float(y))) for y, x in sorted(zip(py, px), key=lambda q: -acc[q])]
    candidates += [("arc", c) for c in arc_centres(L, valid)]
    found, unread = [], []
    for kind, c in candidates:
        if kind == "ticks":
            ts = tick_scale(c, xs, ys, ux, uy, w)
            if ts is None or len(ts[2]) < 8:
                continue
            p, (r0, r1), ticks = ts
            gap, first, a = circular_gap(ticks)
        else:
            p = np.asarray(c[:2], float)
            sc = arc_scale(p, RGB, c[2])
            if sc is None:
                continue
            (r0, r1), a = sc
            ticks = []
            gap, first, a = circular_gap(a)
        zero, full = a[first], a[first - 1]
        if gap < 40.0 or abs(signed(full + gap / 2.0 - 180.0)) > 70.0:
            continue  # a scale opens at the bottom
        sweep = (full - zero) % 360.0
        r_face = face_radius(L, p, r1, (zero + np.arange(0.0, sweep + 0.25, 0.5)) % 360.0)
        if not GAUGE_RADII[0] <= r_face <= GAUGE_RADII[1]:
            continue
        if p[0] - r_face < 0 or p[0] + r_face > L.shape[1] or p[1] - r_face < 0 or p[1] + r_face > L.shape[0]:
            continue  # a gauge lies wholly in the picture
        if any(math.hypot(g["_p"][0] - p[0], g["_p"][1] - p[1]) < 0.9 * (g["radius"] + r_face) for g in found):
            continue  # dials do not overlap: the first found (most votes, ticks before arcs) stays
        if ticks:
            dx, dy = xs - p[0], ys - p[1]
            dd = np.hypot(dx, dy)
            on = (dd >= r0 - 0.5) & (dd <= r1 + 0.5) & (np.abs(dx * uy - dy * ux) < dd * math.sin(math.radians(10.0)))
            tick_px = np.zeros(L.shape, bool)
            tick_px[ys[on], xs[on]] = True
            labels = scale_labels(L, valid, p, r_face, r0, zero, sweep, ndimage.binary_dilation(tick_px) | long_px)
            step = label_step([n for _, n in labels])
            if step is None:
                if labels:
                    unread.append("(%.0f, %.0f): %d numbers, digits %s" % (*to_picture(*p), len(labels), [n for _, n in labels]))
                continue
            values = [k * step for k in range(len(labels))]
            name, full_scale = ("speed", float(values[-1])) if values[-1] >= 100 else ("rpm", values[-1] * 1000.0)
        else:
            values, name, full_scale = [], "aux", 1.0
        X, Y = to_picture(*p)
        found.append(dict(name=name, centre=(X, Y), radius=r_face, zero=signed(zero), full=signed(full),
                          full_scale=full_scale, ticks=len(ticks), labels=values, _p=(float(p[0]), float(p[1]))))
    names = [g["name"] for g in found]
    if "speed" not in names:
        raise ValueError("no speedometer found on the cockpit picture" +
                         ("; numbered dials not read: " + "; ".join(unread) if unread else ""))
    for kind in GAUGE_KINDS:
        if names.count(kind) > 1:
            raise ValueError("two dials read as the %s gauge" % kind)
    for g in found:
        del g["_p"]
    return sorted(found, key=lambda g: GAUGE_KINDS.index(g["name"]))


def gauge_rows(gauges):
    """measure_gauges' result as rows (name, X, Y, face radius, zero, full, full scale): picture
    pixels and degrees, as tools/cockpit3d.py builds its needles from them."""
    return [(g["name"], g["centre"][0], g["centre"][1], g["radius"], g["zero"], g["full"], g["full_scale"])
            for g in gauges]


def with_gauges(spec, rows):
    """A car's layout (DASH) with its gauge dials on the measured gauges (gauge_rows): each dial
    named like a gauge takes the gauge's centre and face radius; the dial's other entries are the
    remaster's design. A gauge dial the picture does not have is an error."""
    measured = {r[0]: r for r in rows}
    dials = []
    for d in spec.get("dials", []):
        if d["name"] in GAUGE_KINDS:
            if d["name"] not in measured:
                raise ValueError("the layout has a %s dial the cockpit picture does not have" % d["name"])
            r = measured[d["name"]]
            d = dict(d, c=(r[1], r[2]), r=r[3])
        dials.append(d)
    return dict(spec, dials=dials)


# ---- the instrument hood, measured on the picture --------------------------------------------------
#
# The hood that frames the dials (a pod, a cowl, a brow, a panel's frame) is found on the user's own
# picture by rules, as the gauges are (on the stretched picture, results in picture pixels):
#
# - Its outline is the strongest smooth arch over the gauges. Rays leave a point centred below the
#   gauges (level with the lowest dial's bottom), from 100 degrees left of 12 o'clock to 100 degrees
#   right of it; along each ray the colour edges count (the change of the luminance or of either
#   colour-opponent channel), outside the dials' bezels (HOOD_BEZEL face radii) and below the dash's
#   silhouette (the picture's own top edge, where the picture ends, is not the hood). The outline
#   takes one point per ray, crossing as much edge as possible, and turns no more than about 45
#   degrees away from the circle around the rays' origin between two rays: it stays on one smooth
#   contour and bridges the gaps where a dark part (a vent, a panel) touches the hood.
# - Round 1's binnacle is the rounded rectangle closest to that outline above the gauges' centres
#   (least absolute distances, rows stretched as on the screen); lower down the hood meets vents and
#   panels. It runs below the picture (HOOD_BELOW rows, the remaster's design: every hood continues
#   below the picture's bottom edge).

HOOD_BEZEL = 1.3                  # face radii around a dial: its bezel and the bezel's shadow
HOOD_SKIP = 4                     # stretched rows below the dash's silhouette
HOOD_RAYS = (-100.0, 100.0, 0.5)  # degrees clockwise from 12 o'clock: first ray, last ray, step
HOOD_BELOW = 20                   # picture rows the binnacle runs below the picture (design)


def opponent(rgb):
    """The luminance and the two colour-opponent channels (red-green, yellow-blue) of an RGB picture,
    on one scale (an orthonormal change of the RGB axes)."""
    a = np.asarray(rgb, float)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return np.stack([(r + g + b) / math.sqrt(3.0), (r - g) / math.sqrt(2.0), (r + g - 2.0 * b) / math.sqrt(6.0)], -1)


def measure_hood(rgb, mask, gauges):
    """The hood's outline over the gauges (measure_gauges' result) by the rules above: picture points
    (X, Y), one per ray from the left over the top to the right (a ray whose point lies beyond the
    picture's sides or bottom gives none). Raises ValueError without gauges or when no outline fits
    under the picture's transparent part."""
    rays = hood_rays(rgb, mask, gauges)
    return [to_picture(x, y) for x, y in rays["points"] if rays["in_picture"](x, y)]


def hood_rays(rgb, mask, gauges):
    """measure_hood's arch as rays (stretched pixels): dict(origin (cx, cy), angles (degrees clockwise
    from 12 o'clock), rho (each ray's point), points (x, y), in_picture (x, y) -> bool)."""
    if not gauges:
        raise ValueError("no gauges to find the hood around")
    C = stretched(opponent(np.asarray(rgb)[..., :3]))
    C = np.stack([ndimage.gaussian_filter(C[..., k], 1.2) for k in range(3)], -1)
    valid = stretched(np.asarray(mask, float), 0) > 0.5
    H, W = valid.shape
    first = np.where(valid.any(0), np.argmax(valid, 0), H)
    usable = valid & (np.arange(H)[:, None] >= first[None, :] + HOOD_SKIP)
    dials = [(g["centre"][0] - 0.5, g["centre"][1] * ASPECT_Y - 0.5, float(g["radius"])) for g in gauges]
    ys, xs = np.mgrid[0:H, 0:W]
    for gx, gy, gr in dials:
        usable &= np.hypot(xs - gx, ys - gy) > HOOD_BEZEL * gr
    cx = float(np.mean([d[0] for d in dials]))
    cy = max(d[1] + d[2] for d in dials)
    angles = np.arange(HOOD_RAYS[0], HOOD_RAYS[1] + HOOD_RAYS[2] / 2.0, HOOD_RAYS[2])
    radii = np.arange(0.0, math.hypot(W, H))
    R, T = np.meshgrid(radii, np.radians(angles), indexing="ij")
    py, px = cy - R * np.cos(T), cx + R * np.sin(T)
    frame = (px >= 0.0) & (px <= W - 1.0) & (py >= 0.0) & (py <= H - 1.0)
    sky = frame & (ndimage.map_coordinates(valid.astype(float), [py, px], order=0, mode="constant", cval=0.0) < 0.5)
    on = ndimage.map_coordinates(usable.astype(float), [py, px], order=0, mode="constant", cval=0.0) > 0.5
    E = np.abs(np.gradient(polar(C, cx, cy, radii, angles), axis=0)).max(-1)
    E = np.where(on, E, 0.0)
    if on.any():
        E = np.minimum(E / max(float(np.percentile(E[on], 99)), 1e-6), 1.0)  # one very strong mark counts as an edge
    # Allowed: from outside every bezel along the ray up to the picture's transparent part (the hood may
    # run on beyond the picture's sides and bottom, where it gives no point).
    allowed = np.cumprod(~sky, axis=0).astype(bool)
    for j, a in enumerate(np.radians(angles)):
        ux, uy = math.sin(a), -math.cos(a)
        lo = 0.0
        for gx, gy, gr in dials:
            fx, fy = cx - gx, cy - gy
            b = fx * ux + fy * uy
            disc = b * b - (fx * fx + fy * fy - (HOOD_BEZEL * gr) ** 2)
            if disc > 0.0:
                lo = max(lo, -b + math.sqrt(disc))
        allowed[:int(math.ceil(lo)), j] = False
    score = np.where(allowed, E, -np.inf)
    n = len(radii)
    idx = np.arange(n)
    reach = np.maximum(1, np.ceil(radii * math.radians(HOOD_RAYS[2]))).astype(int)  # 45 degrees at most
    total = score[:, 0].copy()
    back = np.zeros((len(angles), n), int)
    for j in range(1, len(angles)):
        best = np.full(n, -np.inf)
        arg = idx.copy()
        for d in range(-int(reach.max()), int(reach.max()) + 1):
            src = idx - d
            ok = (src >= 0) & (src < n) & (abs(d) <= reach)
            cand = np.full(n, -np.inf)
            cand[ok] = total[src[ok]]
            better = cand > best
            best[better] = cand[better]
            arg[better] = src[better]
        total = best + score[:, j]
        back[j] = arg
    if not np.isfinite(total.max()):
        raise ValueError("no hood outline fits around the gauges in the picture")
    rho = np.zeros(len(angles), int)
    rho[-1] = int(np.argmax(total))
    for j in range(len(angles) - 1, 0, -1):
        rho[j - 1] = back[j][rho[j]]
    points = [(cx + r * math.sin(t), cy - r * math.cos(t)) for r, t in zip(rho, np.radians(angles))]
    return dict(origin=(cx, cy), angles=angles, rho=rho.astype(float), points=points,
                in_picture=lambda x, y: 0.0 <= x <= W - 1.0 and 0.0 <= y <= H - 1.0)


def rounded_rect_distance(X, Y, rect):
    """Signed distance (picture columns; rows stretched by ASPECT_Y) of picture points to a rounded
    rectangle (x0, y0, x1, y1, corner radius), negative inside: the binnacle as round 1's relief
    reads it (tools/cockpit3d.py, Cockpit.depth)."""
    x0, y0, x1, y1, r = rect
    X, Y = np.asarray(X, float), np.asarray(Y, float)
    hx, hy = (x1 - x0) / 2.0 - r, (y1 - y0) / 2.0 * ASPECT_Y - r
    qx = np.abs(X - (x0 + x1) / 2.0) - hx
    qy = np.abs(Y - (y0 + y1) / 2.0) * ASPECT_Y - hy
    return np.hypot(np.maximum(qx, 0.0), np.maximum(qy, 0.0)) + np.minimum(np.maximum(qx, qy), 0.0) - r


def fit_binnacle(outline, gauges, height):
    """Round 1's binnacle: the rounded rectangle (x0, y0, x1, y1, corner radius) closest to the hood's
    outline (measure_hood) above the gauges' centres, its bottom HOOD_BELOW rows below a picture
    `height` rows tall (its corner radius at most half its width and height). Least absolute
    distances, by a pattern search from the outline's extent."""
    level = float(np.mean([g["centre"][1] for g in gauges]))
    P = np.array([p for p in outline if p[1] <= level], float)
    if len(P) < 8:
        raise ValueError("the hood's outline does not rise over the gauges")
    X, Y = P[:, 0], P[:, 1]
    y1 = float(height + HOOD_BELOW)

    def clamp(p):
        x0, y0, x1, r = p
        return x0, y0, x1, y1, min(max(r, 0.0), (x1 - x0) / 2.0, (y1 - y0) * ASPECT_Y / 2.0)

    def cost(p):
        return float(np.abs(rounded_rect_distance(X, Y, clamp(p))).mean())

    # Pattern search: each side, the corner, and the joint moves an arch needs (wider and rounder at once).
    moves = [(1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1), (-1, 0, 1, 0), (1, 0, 1, 0), (-1, 0, 1, 1),
             (0, 1, 0, 1)]
    half = (X.max() - X.min()) / 2.0
    best = None
    for share in (0.1, 0.4, 0.7, 1.0):
        p = [float(X.min()), float(Y.min()), float(X.max()), share * half]
        c = cost(p)
        for step in (8.0, 4.0, 2.0, 1.0, 0.5, 0.25, 0.125):
            moved = True
            while moved:
                moved = False
                for move in moves:
                    for sign in (-1.0, 1.0):
                        q = [a + sign * step * m for a, m in zip(p, move)]
                        if q[2] - q[0] < 8.0 or q[3] < 0.0:
                            continue
                        cq = cost(q)
                        if cq < c - 1e-9:
                            p, c, moved = q, cq, True
        if best is None or c < best[0] - 1e-9:
            best = (c, clamp(p))
    return tuple(float(v) for v in best[1])


# ---- the dash's shape in the picture, measured ------------------------------------------------------
#
# Round 2 builds the instrument cluster (rim, inner walls, shell, recessed panel) along the hood's
# outline, lays the dash body's lip along the picture's silhouette and its material bands at the rows
# where the picture's materials change. These are measured on the user's picture by rules (on the
# stretched picture, results in picture pixels):
#
# - The cluster's outline is the hood's arch (measure_hood) above the gauges' centres, smoothed along
#   the rays (a running median over SMOOTH_RAYS rays, then a Gaussian). A hood wider than BROW_WIDTH
#   of the picture is the dash's own brow, not a separate hood: the cluster is then the panel under
#   it, and its outline is where the panel's colour ends going out from the dials (panel_rays).
#   Otherwise, over the hood's top (the rays within TOP_RAYS of 12 o'clock) the rim between the panel
#   and the arch has one width: where the arch strays farther from the panel's edge than the rim's
#   usual width there (the median) plus RIM_SLACK, it follows the panel's edge at that width (the
#   arch strayed onto a brow beyond the hood).
# - Down each side, from half-way down the outline's height to the dials' centres, the side turns
#   outwards by at most SIDE_STEP columns per stretched row (a vent or a panel the arch strays onto
#   beside the hood is not followed); below the dials' centres it runs straight on as it leans just
#   above them (never inwards, at most SIDE_FLARE outwards) to OUTLINE_BELOW rows below the picture,
#   where the panel closes (CLOSURE_BELOW; both the remaster's design: the hoods continue below the
#   picture). The cluster's centre (which side of the outline is inside) is the gauges' centre.
# - A separate hood whose top comes within SILHOUETTE_REACH stretched rows of the dash's silhouette
#   forms the silhouette over its width: the dash's lip is not read there (lip_skip).
# - The panel's texture box (for a layout whose panel shows the picture) is the outline's extent in
#   the picture, down to the picture's bottom.
# - The material bands: in a strip of columns at the picture's left (BAND_STRIP, design: beside every
#   hood), the strip's mean colour per row, from BAND_WINDOW rows below its silhouette to the bottom,
#   split into one run more than the layout has bands, each at least BAND_WINDOW rows, as uniform as
#   possible (least squares); each band begins where the colour changes fastest within BAND_WINDOW
#   rows of its run's start.
# - The canopy: when opaque parts rise more than CANOPY_RISE of the picture's height above the
#   silhouette over the gauges (canopy struts), the opaque parts above that silhouette are the car's
#   body, and so is all they reach before the dials and the picture's bottom row do, flooding over the
#   colour edges (a watershed): above it the picture is not dash.

OUTLINE_BELOW = 25        # picture rows below the picture where the cluster's outline ends (design)
CLOSURE_BELOW = 40        # picture rows below the picture where the cluster's panel closes (design)
BROW_WIDTH = 0.75         # share of the picture's width: a hood this wide is the dash's own brow
SIDE_STEP = 0.35          # columns per stretched row: the steepest outward turn down a hood's side
SIDE_FLARE = 0.2          # columns per stretched row: the steepest outward lean below the dials' centres
SMOOTH_RAYS = 15          # rays (7.5 degrees) of the outline's running median
RIM_SLACK = 4.0           # stretched pixels the hood's rim may widen beyond its usual width
TOP_RAYS = 60.0           # degrees either side of 12 o'clock: the hood's top (its sides lean, above)
SILHOUETTE_REACH = 20.0   # stretched rows between a hood's top and the silhouette it forms
BAND_STRIP = (24, 56)     # picture columns where the material bands are read (design)
BAND_WINDOW = 12          # picture rows: the shortest run of one material in the strip
CANOPY_RISE = 0.1         # share of the picture's height that canopy struts rise above the dash


def silhouette(mask):
    """Per picture column, the first opaque row (the dash's silhouette; the height where none)."""
    mask = np.asarray(mask, bool)
    return np.where(mask.any(0), np.argmax(mask, 0), mask.shape[0])


def smooth_rays(rho):
    """The arch's distances along its rays, smoothed: a running median over SMOOTH_RAYS rays (a
    stray of a few degrees goes), then a Gaussian of a third of that."""
    r = ndimage.median_filter(np.asarray(rho, float), SMOOTH_RAYS, mode="nearest")
    return ndimage.gaussian_filter1d(r, SMOOTH_RAYS / 5.0, mode="nearest")


def panel_rays(rgb, mask, gauges, rays):
    """Per ray of the hood's arch (hood_rays), where the panel's colour ends going out from the dials
    (stretched pixels): the panel's colour is the median just outside the bezel zones and inside the
    arch (a colour within twice the median distance there, at least 12, is the panel's); a ray's
    edge is its last panel-coloured point between the last bezel zone it crosses and the arch (the
    arch where there is none)."""
    C = stretched(opponent(np.asarray(rgb)[..., :3]))
    C = np.stack([ndimage.gaussian_filter(C[..., k], 1.5) for k in range(3)], -1)
    H, W = C.shape[:2]
    cx, cy = rays["origin"]
    ys, xs = np.mgrid[0:H, 0:W]
    bezel = np.zeros((H, W), bool)
    ring = np.zeros((H, W), bool)
    for g in gauges:
        d = np.hypot(xs - (g["centre"][0] - 0.5), ys - (g["centre"][1] * ASPECT_Y - 0.5))
        bezel |= d <= HOOD_BEZEL * g["radius"]
        ring |= d <= HOOD_BEZEL * g["radius"] + 8.0
    theta = np.degrees(np.arctan2(xs - cx, cy - ys))
    reach = np.interp(theta, rays["angles"], rays["rho"], left=0.0, right=0.0)
    ring &= ~bezel & (np.hypot(xs - cx, ys - cy) < reach - 3.0)
    ring &= stretched(np.asarray(mask, float), 0) > 0.5
    if not ring.any():
        return rays["rho"].copy()
    dist = np.linalg.norm(C - np.median(C[ring], 0), axis=-1)
    limit = max(12.0, 2.0 * float(np.median(dist[ring])))
    edge = []
    for a, r_arch in zip(np.radians(rays["angles"]), rays["rho"]):
        rs = np.arange(0.0, r_arch, 0.5)
        at = [cy - rs * math.cos(a), cx + rs * math.sin(a)]
        inb = np.nonzero(ndimage.map_coordinates(bezel.astype(float), at, order=0, mode="nearest") > 0.5)[0]
        beyond = rs > (rs[inb[-1]] if len(inb) else -1.0)  # past the last bezel zone the ray crosses
        k = np.nonzero((ndimage.map_coordinates(dist, at, order=1, mode="nearest") < limit) & beyond)[0]
        edge.append(rs[k[-1]] if len(k) else r_arch)  # no panel between the bezels and the arch: the arch
    return ndimage.median_filter(np.array(edge), 21, mode="nearest")


def measure_cluster(rgb, mask, gauges):
    """Round 2's instrument cluster in the picture, by the rules above: dict(outline (picture points
    from below the picture's bottom on the left, over the hood, to below it on the right), closure,
    centre, brow (the dash's own brow, not a separate hood), lip_skip (column ranges), extent (the
    outline's box in the picture: x0, y0, x1, bottom row))."""
    rays = hood_rays(rgb, mask, gauges)
    H, W = np.asarray(mask).shape
    cx, cy = rays["origin"]
    a = np.radians(rays["angles"])
    level = float(np.mean([g["centre"][1] for g in gauges])) * ASPECT_Y - 0.5
    rho = smooth_rays(rays["rho"])
    x, y = cx + rho * np.sin(a), cy - rho * np.cos(a)
    upper = np.nonzero((y <= level) & (x >= 0.0) & (x <= W - 1.0))[0]
    if len(upper) < 8:
        raise ValueError("the hood's outline does not rise over the gauges")
    upper = np.arange(upper[0], upper[-1] + 1)
    brow = float(x[upper].max() - x[upper].min()) >= BROW_WIDTH * W
    panel = smooth_rays(panel_rays(rgb, mask, gauges, rays))
    if brow:
        rho = panel
    else:
        top_rays = np.abs(rays["angles"]) <= TOP_RAYS
        width = float(np.median((rho - panel)[top_rays])) if top_rays.any() else 0.0
        rho = np.where(top_rays, np.minimum(rho, panel + max(width, 0.0) + RIM_SLACK), rho)
    x, y = cx + rho * np.sin(a), cy - rho * np.cos(a)
    top_y = float(y[upper].min())
    shoulder = level - (level - top_y) / 2.0
    y_end = (H + OUTLINE_BELOW) * ASPECT_Y
    x = x.copy()
    ends = []
    for side in (0, 1):
        order = upper[:len(upper) // 2][::-1] if side == 0 else upper[len(upper) // 2:]
        order = [j for j in order if y[j] >= shoulder]
        out = -1.0 if side == 0 else 1.0
        for i, j in enumerate(order[1:], 1):
            p = order[i - 1]
            reach = x[p] + out * SIDE_STEP * max(y[j] - y[p], 0.0)
            x[j] = min(x[j], reach) if side else max(x[j], reach)
        last = upper[0] if side == 0 else upper[-1]
        k = [j for j in order if y[j] >= level - (level - shoulder) / 2.0]
        lean = float(np.polyfit(y[k], x[k], 1)[0]) if len(k) >= 3 and np.ptp(y[k]) > 1.0 else 0.0
        lean = out * min(max(out * lean, 0.0), SIDE_FLARE)
        ends.append((x[last] + lean * (y_end - y[last]), y_end))
    step = max(1, int(round(2.5 / float(rays["angles"][1] - rays["angles"][0]))))
    keep = list(upper[::step]) + ([upper[-1]] if (len(upper) - 1) % step else [])
    outline = [(ends[0][0] + 0.5, ends[0][1] / ASPECT_Y)] + [to_picture(x[j], y[j]) for j in keep] +               [(ends[1][0] + 0.5, ends[1][1] / ASPECT_Y)]
    closure = [(outline[-1][0], float(H + CLOSURE_BELOW)), (outline[0][0], float(H + CLOSURE_BELOW))]
    centre = (float(np.mean([g["centre"][0] for g in gauges])), float(np.mean([g["centre"][1] for g in gauges])))
    # In the picture: the outline down to the picture's bottom row (the sides cut there).
    inside = []
    for (xa, ya), (xb, yb) in zip(outline[:-1], outline[1:]):
        for (xp, yp) in ((xa, ya), (xb, yb)):
            if yp <= H:
                inside.append((xp, yp))
        if (ya - H) * (yb - H) < 0:
            inside.append((xa + (xb - xa) * (H - ya) / (yb - ya), float(H)))
    xs_in = [min(max(p[0], 0.0), float(W)) for p in inside]
    extent = (min(xs_in), min(p[1] for p in inside), max(xs_in), float(H - 1))
    lip_skip = []
    if not brow:
        sil = silhouette(mask)
        near = [j for j in upper if abs(rays["angles"][j]) <= 30.0]  # the hood's top
        gap = [y[j] - (sil[int(min(max(round(x[j]), 0), W - 1))] * ASPECT_Y) for j in near]
        if gap and float(np.median(gap)) <= SILHOUETTE_REACH:
            lip_skip = [(int(math.floor(max(0.0, min(xs_in)))), int(math.ceil(min(float(W), max(xs_in)))))]
    return dict(outline=outline, closure=closure, centre=centre, brow=brow, lip_skip=lip_skip, extent=extent)


def measure_bands(rgb, mask, count):
    """The rows (picture) where the layout's `count` material bands begin, by the rule above, top to
    bottom; [] for none. Raises ValueError when the strip is too short for them."""
    if count <= 0:
        return []
    x0, x1 = BAND_STRIP
    C = opponent(np.asarray(rgb)[:, x0:x1, :3])
    M = np.asarray(mask, bool)[:, x0:x1]
    first = int(silhouette(M).max()) + BAND_WINDOW
    rows = [r for r in range(first, C.shape[0]) if M[r].mean() >= 0.5]
    if len(rows) < (count + 1) * BAND_WINDOW:
        raise ValueError("the picture's strip is too short for the layout's bands")
    V = np.array([C[r][M[r]].mean(0) for r in rows])
    n = len(V)
    # Optimal segmentation into count + 1 runs of at least BAND_WINDOW rows (least squares).
    S1 = np.vstack([np.zeros(3), np.cumsum(V, 0)])
    S2 = np.concatenate([[0.0], np.cumsum((V * V).sum(1))])

    def sse(i, j):
        d = S1[j] - S1[i]
        return float(S2[j] - S2[i] - (d * d).sum() / (j - i))

    w = BAND_WINDOW
    cost = {(0, j): sse(0, j) for j in range(w, n + 1)}
    cut = {}
    for k in range(1, count + 1):
        for j in range((k + 1) * w, n + 1):
            best = None
            for i in range(k * w, j - w + 1):
                c = cost[(k - 1, i)] + sse(i, j)
                if best is None or c < best[0]:
                    best = (c, i)
            cost[(k, j)], cut[(k, j)] = best
    bounds, j = [], n
    for k in range(count, 0, -1):
        j = cut[(k, j)]
        bounds.append(j)
    # Each boundary where the colour changes fastest within BAND_WINDOW rows of it (a run's shading
    # moves the least-squares boundary).
    step = np.linalg.norm(np.diff(ndimage.uniform_filter1d(V, 3, axis=0, mode="nearest"), axis=0), axis=1)
    out = []
    for b in sorted(bounds):
        lo, hi = max(1, b - w), min(n - 1, b + w)
        out.append(float(rows[lo + int(np.argmax(step[lo - 1:hi]))]))
    return out


def measure_canopy(rgb, mask, gauges):
    """Per picture column, the row above which the picture is not dash (the canopy and the car's body
    seen through it), by the rule above; None when no part of the picture rises that far."""
    mask = np.asarray(mask, bool)
    H, W = mask.shape
    sil = silhouette(mask)
    xs = [g["centre"][0] for g in gauges]
    horizon = float(np.median(sil[int(min(xs)):int(max(xs)) + 1]))
    rows = np.arange(H)[:, None]
    if not (mask & (rows < horizon - CANOPY_RISE * H)).any():
        return None
    F = opponent(np.asarray(rgb, float)[..., :3])
    G = np.sqrt(sum(ndimage.gaussian_gradient_magnitude(F[..., k], 1.0) ** 2 for k in range(3)))
    G[~mask] = 0.0
    ys, xx = np.mgrid[0:H, 0:W]
    dash = np.zeros((H, W), bool)
    for g in gauges:
        dash |= np.hypot(xx + 0.5 - g["centre"][0], (ys + 0.5 - g["centre"][1]) * ASPECT_Y) <= g["radius"]
    dash[H - 1, :] = True
    markers = np.zeros((H, W), np.int16)
    markers[dash & mask] = 1
    markers[mask & (rows < horizon)] = 2
    level = np.clip(G / max(float(np.percentile(G[mask], 99.5)), 1e-6) * 65000.0, 0, 65000).astype(np.uint16)
    body = (ndimage.watershed_ift(level, markers, structure=np.ones((3, 3), int)) == 2) & mask
    return np.array([np.nonzero(body[:, c])[0].max() + 1 if body[:, c].any() else 0 for c in range(W)])


def with_shape(spec, cluster, bands):
    """A car's layout (DASH) with the dash's shape measured on its picture (measure_cluster,
    measure_bands): the cluster's outline, closure and centre (and the panel's texture box when the
    layout's panel shows the picture), the lip's skipped columns and the bands' rows; the layout's
    other entries are the remaster's design."""
    cl = dict(spec["cluster"], outline=cluster["outline"], closure=cluster["closure"], centre=cluster["centre"])
    if cl.get("panel_tex"):
        cl["panel_tex"] = cluster["extent"]
    out = dict(spec, cluster=cl, lip_skip=cluster["lip_skip"], band_ref_x=sum(BAND_STRIP) / 2.0)
    if spec.get("bands"):
        out["bands"] = [(name, row, step) for (name, step), row in zip(spec["bands"], bands)]
    return out


# ---- the materials' samples, measured on the picture ----------------------------------------------
#
# A layout's materials take their colours, and their grain or veneer textures, from the picture
# (DashKit.setup_materials): each material's region is found on the user's picture by rules (picture
# pixels; the dash as cockpit3d.Art cuts it), its colour is the region's median and its texture is
# made from the texels of the largest boxes inside it:
#
# - plastic: the dash's own surface beside and above the hood: at least SAMPLE_CLEAR pixels clear of
#   the cluster's outline (and so of the hood's rim), from SAMPLE_ROWS[0] to SAMPLE_ROWS[1] rows below
#   the dash's top, unsaturated (HSV saturation below SAMPLE_GREY of 255) and smooth (the luminance's
#   spread in 5 x 5 pixels below SAMPLE_SMOOTH: a surface, not a vent's slats, a grille or lettering);
# - panel: inside the cluster's outline, outside the dials' bezel zones (HOOD_BEZEL), the pixels within
#   SAMPLE_NEAR of the panel's colour: the most common colour (in bins of SAMPLE_BIN on the luminance
#   and colour-opponent channels) within SAMPLE_RING of the bezel zones, where the dials sit;
# - leather (a layout with leather): the tan pixels beside the hood (hue 12 to 32 of 255, saturation
#   above 70, value above 90: the rule cockpit3d uses for the cabin's leather);
# - wood (a layout whose panel is wood): inside the cluster's outline, outside the bezel zones, the
#   warm saturated pixels (hue below 32 of 255, saturation above 120; closed over the grain's darker
#   lines); the panel is then the wood;
# - a band's grain (a layout that names it): below the band's row (above the next band's), beside the
#   hood, the pixels within SAMPLE_NEAR of the band's colour (its run in the band strip, BAND_STRIP).
#
# The boxes are the largest rectangles wholly inside the region (at least SAMPLE_MIN columns by rows),
# SAMPLE_COUNT of them, alternating between the picture's halves when both have room, never
# overlapping. An empty region leaves the material its design colour (and no texture).

SAMPLE_CLEAR = 8          # picture pixels between the samples beside the hood and the cluster's outline
SAMPLE_ROWS = (8, 48)     # picture rows below the dash's top where its own surface is sampled
SAMPLE_GREY = 60          # HSV saturation (of 255) below which a pixel is unsaturated
SAMPLE_SMOOTH = 12.0      # luminance spread (5 x 5 pixels) below which a pixel is part of a smooth surface
SAMPLE_BIN = 10.0         # colour bins for the panel's most common colour
SAMPLE_RING = 20.0        # stretched pixels around the dials' bezel zones where the panel's colour is read
SAMPLE_NEAR = 20.0        # colour distance to a region's colour
SAMPLE_MIN = (12, 6)      # picture columns, rows: the smallest sample box
SAMPLE_COUNT = 4          # sample boxes per material


def largest_box(region):
    """The largest axis-aligned rectangle (x0, y0, x1, y1, end-exclusive) wholly inside a boolean
    region, by area (the histogram method, row by row, on 2 x 2 cells all inside it); None for an
    empty region."""
    region = np.asarray(region, bool)
    h2, w2 = region.shape[0] // 2, region.shape[1] // 2
    cells = region[:2 * h2, :2 * w2].reshape(h2, 2, w2, 2).all(axis=(1, 3))
    box = _largest_box(cells)
    return None if box is None else tuple(2 * v for v in box)


def _largest_box(region):
    H, W = region.shape
    heights = np.zeros(W, int)
    best = (0, None)
    for y in range(H):
        heights = np.where(region[y], heights + 1, 0)
        stack = []
        for x in range(W + 1):
            h = heights[x] if x < W else 0
            start = x
            while stack and stack[-1][1] >= h:
                s, sh = stack.pop()
                area = sh * (x - s)
                if area > best[0]:
                    best = (area, (s, y - sh + 1, x, y + 1))
                start = s
            stack.append((start, h))
    return best[1]


def sample_boxes(region, count=SAMPLE_COUNT):
    """Up to `count` sample boxes in a region by the rule above."""
    region = np.asarray(region, bool).copy()
    W = region.shape[1]
    halves = [np.zeros_like(region), np.zeros_like(region)]
    halves[0][:, :W // 2] = True
    halves[1][:, W // 2:] = True
    boxes = []
    for k in range(count):
        found = None
        for half in (halves[k % 2], halves[(k + 1) % 2]):
            box = largest_box(region & half)
            if box and box[2] - box[0] >= SAMPLE_MIN[0] and box[3] - box[1] >= SAMPLE_MIN[1]:
                found = box
                break
        if found is None:
            break
        boxes.append(tuple(int(v) for v in found))
        x0, y0, x1, y1 = found
        region[max(0, y0 - 1):y1 + 1, max(0, x0 - 1):x1 + 1] = False
    return boxes


def outline_region(outline, closure, shape):
    """The picture's pixels inside the cluster's outline (and its closure)."""
    img = Image.new("L", (shape[1], shape[0]), 0)
    ImageDraw.Draw(img).polygon([(float(x), float(y)) for x, y in list(outline) + list(closure)], fill=1)
    return np.asarray(img, bool)


def sample_regions(rgb, mask, gauges, spec):
    """The materials' regions of a layout (with its shape measured: with_shape) on the picture, by the
    rules above: dict(material name -> boolean picture mask) for plastic, panel, and, when the layout
    asks for them, leather, wood and the bands' grains (spec["grains"], material names)."""
    rgb = np.asarray(rgb)[..., :3]
    mask = np.asarray(mask, bool)
    H, W = mask.shape
    cl = spec["cluster"]
    inside = outline_region(cl["outline"], cl["closure"], mask.shape)
    beside = ~ndimage.binary_dilation(inside, np.ones((2 * SAMPLE_CLEAR + 1, 2 * SAMPLE_CLEAR + 1), bool))  # and its rim
    hsv = np.asarray(Image.fromarray(rgb.astype(np.uint8)).convert("HSV"), float)
    F = opponent(rgb)
    ys, xs = np.mgrid[0:H, 0:W]
    bezel = np.zeros((H, W), bool)
    ring = np.zeros((H, W), bool)
    for g in gauges:
        d = np.hypot(xs + 0.5 - g["centre"][0], (ys + 0.5 - g["centre"][1]) * ASPECT_Y)
        bezel |= d <= HOOD_BEZEL * g["radius"]
        ring |= d <= HOOD_BEZEL * g["radius"] + SAMPLE_RING
    top = silhouette(mask)
    band = (ys >= top[None, :] + SAMPLE_ROWS[0]) & (ys < top[None, :] + SAMPLE_ROWS[1])
    lum = F[..., 0]
    spread = np.sqrt(np.maximum(ndimage.uniform_filter(lum * lum, 5) - ndimage.uniform_filter(lum, 5) ** 2, 0.0))
    smooth = spread < SAMPLE_SMOOTH  # a surface, not a vent's slats, a grille or lettering
    out = {"plastic": mask & beside & band & smooth & (hsv[..., 1] < SAMPLE_GREY)}
    panel = mask & inside & ~bezel
    ring &= panel
    out["panel"] = np.zeros((H, W), bool)
    if ring.any():
        q = np.round(F[ring] / SAMPLE_BIN).astype(int)
        keys, inv, cnt = np.unique(q, axis=0, return_inverse=True, return_counts=True)
        colour = F[ring][inv.ravel() == int(np.argmax(cnt))].mean(0)
        out["panel"] = panel & (np.linalg.norm(F - colour, axis=-1) < SAMPLE_NEAR)
    if spec.get("leather"):
        out["leather"] = mask & beside & (hsv[..., 0] > 12) & (hsv[..., 0] < 32) & (hsv[..., 1] > 70) & (hsv[..., 2] > 90)
    if spec.get("wood"):
        warm = ndimage.binary_closing((hsv[..., 0] < 32) & (hsv[..., 1] > 120), np.ones((3, 3), bool))  # the grain's lines
        out["wood"] = mask & inside & ~bezel & warm
        out["panel"] = out["wood"]  # the panel is the wood
    rows = {name: row for name, row, _ in spec.get("bands", [])}
    for name in spec.get("grains", []):
        if name not in rows:
            raise ValueError("the layout's grain %s is not one of its bands" % name)
        below = [r for r in rows.values() if r > rows[name]]
        lo, hi = int(round(rows[name])) + BAND_WINDOW // 2, int(round(min(below))) if below else H
        x0, x1 = BAND_STRIP
        strip = mask[lo:hi, x0:x1]
        out[name] = np.zeros((H, W), bool)
        if strip.any():
            colour = np.median(F[lo:hi, x0:x1][strip], 0)
            out[name] = mask & beside & (ys >= lo) & (ys < hi) & (np.linalg.norm(F - colour, axis=-1) < SAMPLE_NEAR)
    return out


def measure_samples(rgb, mask, gauges, spec):
    """The materials' samples of a layout on the picture: dict(material name -> dict(colour (the
    region's median RGB; None for an empty region), boxes (sample_boxes: for the textures))), from
    sample_regions."""
    rgb = np.asarray(rgb)[..., :3]
    out = {}
    for name, region in sample_regions(rgb, mask, gauges, spec).items():
        colour = [float(v) for v in np.median(rgb[region], 0)] if region.any() else None
        out[name] = dict(colour=colour, boxes=sample_boxes(region, count=5 if name == "wood" else SAMPLE_COUNT))
    return out


def with_samples(spec, samples):
    """A layout with its materials' samples measured on the picture (measure_samples): the colours of
    plastic, panel and leather (sample_colours) and the boxes the textures are made from
    (plastic_grain when the layout asks for it, leather_boxes, wood_boxes, the bands' grains); the
    layout's own entries (gains, gloss, colours) are the remaster's design."""
    colours = {name: tuple(v["colour"]) for name, v in samples.items() if v["colour"] is not None}
    out = dict(spec, sample_colours=colours)
    if spec.get("plastic_grain"):
        out["plastic_grain"] = samples["plastic"]["boxes"]
    if spec.get("leather"):
        out["leather_boxes"] = samples["leather"]["boxes"]
    if spec.get("wood"):
        out["wood_boxes"] = samples["wood"]["boxes"]
    if spec.get("grains"):
        out["grains"] = {name: samples[name]["boxes"] for name in spec["grains"]}
    return out

# ---- the round details, measured on the picture ----------------------------------------------------
#
# The dash's round details (lamps, a small plain dial, knobs, pods, bolts) are found on the user's
# picture by rules, as the gauges are, and precision comes first: a detail the rules do not find is
# not built (it stays painted on the dash, flat, as it is in the picture), and no rule may build a
# detail where the picture has none. On the stretched picture (results in picture pixels; radii in
# picture columns), on the dash as cockpit3d.Art cuts it:
#
# - round outlines: blobs of the colour-opponent channels (opponent; the scale-normalised Laplacian's
#   extremes at the radii ROUND_SCALES, at least ROUND_BLOB) seed circles of ROUND_SEEDS times the
#   blob's radius (those already holding on ROUND_TRY of the rays are refined); along
#   ROUND_RAYS rays from a circle's centre the strongest colour step is found, and the circle is an
#   outline when that step lies at its radius (within ROUND_TOL: pixels, share of the radius) and is
#   at least ROUND_EDGE (opponent levels per pixel) on ROUND_SUPPORT of the rays whose point on the
#   circle is on the dash (refined to those steps by least squares; the dials' faces are left out);
# - lamps: outlines of at least LAMP_RADIUS whose inside (0.8 of the radius) is at least LAMP_COLOUR
#   lamp-coloured (CHROMA: the brightest channel's lead over the darkest at least 0.3 of it and at
#   least CHROMA[1] levels), with ROUND_WHOLE of their rim on the dash, not inside another lamp, and
#   in a row with at least one like lamp (centres within LAMP_ROW stretched rows, radii within
#   LAMP_LIKE of each other). A row of at least GEAR_ROW lamps is the gear lamps (neutral, then the
#   gears, left to right); of the other lamps the rightmost is the shift lamp and the others, left to
#   right, the high beam lamp and the instruments' lamps (the remaster's choice of what they show);
# - a small plain dial (a face without a needle, as a clock's): an outline of DIAL_RADIUS[0] to
#   GAUGE_RADII[0] whose inside is plain (luminance spread below DIAL_PLAIN) and not lamp-coloured,
#   inside the cluster's outline, between the gauges (the remaster builds it as a dial with SMALL_DIAL's
#   bezel and tube);
# - knobs: outlines of KNOB_RADIUS whose steps hold on KNOB_SUPPORT of the rays, unsaturated inside
#   (lamp-coloured at most KNOB_COLOUR), the cap at least KNOB_LIGHT brighter than the ring around it
#   (1.25 to 1.25 + 3 pixels of the radius out);
# - pods: dark round floors beside the cluster (outside its outline and the dials): the dash's pixels
#   darker than POD_DARK of the dash's median outside the cluster, or lamp-coloured (a display on the
#   floor), opened over 3 x 3 pixels and filled, at least POD_RADIUS across and clear of the picture's
#   edges; the floor's rim is found along ROUND_RAYS rays from its centre (the strongest rise in
#   luminance) and an oval (axis-aligned ellipse) fitted to it, which must hold on POD_SUPPORT of the
#   rays (within POD_TOL), be at most POD_ASPECT wider than tall (or taller than wide) and hold a
#   lamp-coloured display (at least POD_DISPLAY of its floor). The pod's housing frame (POD_FRAME
#   picture pixels around the floor) and how proud it stands are the remaster's design;
# - bolts: small heads inside the cluster's outline, clear of the dials (BOLT_CLEAR face radii) and
#   of the round details above (BOLT_AWAY of their radii) and BOLT_MARGIN pixels inside the dash: the
#   colour Laplacian's peaks (sigma 1.5; centred on the response's centroid within 5 x 5 pixels, as a
#   slot splits a head) whose 7 x 7 pixel disc stands out of the ring around it (5
#   and 6.5 pixels out) by at least BOLT_CONTRAST times the ring's own spread (plus 4 levels), whose
#   ring is even (its 90th percentile distance from the ring's median at most BOLT_EVEN of the
#   head's contrast), and whose head (the pixels at least half as far from the ring's colour,
#   connected to the centre) is compact: at most BOLT_LONG times longer than wide, wholly inside the
#   11 x 11 pixels around it.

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


def with_details(spec, details):
    """A layout with its round details measured on the picture (measure_details): the lamps, knobs,
    pods and bolts, and the small plain dials after the gauge dials."""
    return dict(spec, lamps=details["lamps"], knobs=details["knobs"], pods=details["pods"],
                bolts=[tuple(b) for b in details["bolts"]], dials=list(spec.get("dials", [])) + details["dials"])


# ---- textures ---------------------------------------------------------------------------------

def bicubic(img, X, Y):
    """img (H, W, C) float sampled at picture coordinates X, Y (arrays), cubic, edges clamped."""
    out = np.stack([ndimage.map_coordinates(img[..., c], [Y - 0.5, X - 0.5], order=3, mode="nearest")
                    for c in range(img.shape[2])], -1)
    return out


def clean_dial(rgb, mask, cx, cy, r, res=256, hd=None):
    """The picture's dial face as a square texture: the ellipse (r, r / 1.2) around (cx, cy) maps
    to the inscribed circle. Upscaled cleanly: the face colour behind, the markings (numbers,
    ticks, red zones) as crisp antialiased shapes in their own colours; alpha = the markings (the
    night glow overlay draws them again, tinted). hd: an optional upscaled crop (Upscayl x4 of
    dial_input(), the GPU turn) used instead of the cubic upscale."""
    src = rgb.astype(float)
    u = (np.arange(res) + 0.5) / res * 2.0 - 1.0
    U, V = np.meshgrid(u, u)
    ext = 1.0
    X = cx + U * r * ext
    Y = cy + V * r * ext / ASPECT_Y
    if hd is not None:
        img, (hx0, hy0, scale) = hd
        col = bicubic(np.asarray(img, float), (X - hx0) * scale, (Y - hy0) * scale)
    else:
        col = bicubic(src, X, Y)
    col = np.clip(col, 0, 255)
    # Face colour: the darker half of the face's texels; markings: whatever stands out from it
    # (distance in colour: white numbers, red zones, an auxiliary gauge's coloured arc).
    yy, xx = np.mgrid[0:rgb.shape[0], 0:rgb.shape[1]]
    inside = (((xx + 0.5 - cx) / r) ** 2 + ((yy + 0.5 - cy) * ASPECT_Y / r) ** 2 < 0.92) & mask
    flum = (src @ np.array([0.3, 0.59, 0.11]))[inside]
    face_c = np.median(src[inside][flum <= np.percentile(flum, 50)], 0)
    fdist = np.linalg.norm(src[inside] - face_c[None], axis=1)
    mark_d = float(np.percentile(fdist, 99))
    dist = np.linalg.norm(col - face_c[None, None], axis=-1)
    w = np.clip(dist / max(mark_d, 40.0), 0.0, 1.0)
    # Sharpen the marking coverage: the cubic upscale blurs edges over ~2 texels.
    k = smoothstep(0.22, 0.55, w)
    # Marking colour: chroma of the texel, brought to full marking brightness.
    sat = col - face_c[None, None]
    mc = face_c[None, None] + sat / np.maximum(w[..., None], 0.15)
    mc = np.clip(mc, 0, 255)
    out = face_c[None, None] * (1 - k[..., None]) + mc * k[..., None]
    rr = np.hypot(U, V)
    out[rr > 1.0] = face_c
    a = np.where((k > 0.5) & (rr < 0.995), 255, 0).astype(np.uint8)
    rgba = np.dstack([np.clip(np.round(out), 0, 255).astype(np.uint8), a])
    return rgba, face_c


def dial_input(rgb, cx, cy, r, pad=1.12):
    """Crop of a dial for an external x4 upscale (Upscayl, GPU turn): returns the image and
    (x0, y0) of its top-left in picture pixels."""
    x0 = int(math.floor(cx - r * pad))
    x1 = int(math.ceil(cx + r * pad))
    y0 = int(math.floor(cy - r * pad / ASPECT_Y))
    y1 = int(math.ceil(cy + r * pad / ASPECT_Y))
    return rgb[max(0, y0):y1, max(0, x0):x1], (max(0, x0), max(0, y0))


def write_dial_inputs(c3, extract, track, out_dir):
    """Dial crops (x1, nearest) for the external x4 upscale of the GPU turn, and index.json with
    their placement; Upscayl's outputs (same file names, x4) go to another folder that
    load_dial_hd() reads (cockpit3d.py --dial-hd DIR)."""
    import json
    import os
    os.makedirs(out_dir, exist_ok=True)
    pal = c3.load_palette(os.path.join(extract, track + "H", track + ".COL"))
    index = {}
    for model, spec in sorted(DASH.items()):
        idx, mask = c3.read_pkc(os.path.join(extract, "GAME", "COCK%02dAH.PKC" % model))
        rgb = pal[idx].astype(np.uint8)
        spec = with_gauges(spec, gauge_rows(measure_gauges(rgb, mask)))
        for d in spec.get("dials", []):
            img, (x0, y0) = dial_input(rgb, d["c"][0], d["c"][1], d["r"])
            name = "dial_%02d_%s.png" % (model, d["name"])
            # rows doubled -> 1.2 aspect is restored later; keep the picture's own pixels here
            Image.fromarray(img).save(os.path.join(out_dir, name))
            index[name] = dict(model=model, dial=d["name"], x0=x0, y0=y0)
    with open(os.path.join(out_dir, "index.json"), "w") as f:
        json.dump(index, f, indent=1)
    return index


def load_dial_hd(hd_dir, inputs_dir=None):
    """Upscaled dial crops: {(model, dial): (image, (x0, y0, scale))}. The index comes from the
    inputs folder (default: hd_dir/../dial_inputs or hd_dir itself)."""
    import json
    import os
    for d in ([inputs_dir] if inputs_dir else []) + [hd_dir, os.path.join(os.path.dirname(hd_dir.rstrip("\\/")), "dial_inputs")]:
        if d and os.path.exists(os.path.join(d, "index.json")):
            index = json.load(open(os.path.join(d, "index.json")))
            src_dir = d
            break
    else:
        print("dial HD: no index.json next to %s" % hd_dir)
        return {}
    out = {}
    for name, e in index.items():
        p = os.path.join(hd_dir, name)
        if not os.path.exists(p):
            continue
        hd = np.array(Image.open(p).convert("RGB")).astype(float)
        src = Image.open(os.path.join(src_dir, name))
        scale = hd.shape[1] / src.size[0]
        out[(e["model"], e["dial"])] = (hd, (e["x0"], e["y0"], scale))
    print("dial HD: %d upscaled dials from %s" % (len(out), hd_dir))
    return out


def crop_texture(rgb, mask, box, w, h, fill=None):
    """Picture rectangle (X0, Y0, X1, Y1) resampled to w x h texels (rows stretched by 1.2)."""
    X0, Y0, X1, Y1 = box
    xs = X0 + (np.arange(w) + 0.5) / w * (X1 - X0)
    ys = Y0 + (np.arange(h) + 0.5) / h * (Y1 - Y0)
    Xg, Yg = np.meshgrid(xs, ys)
    src = rgb.astype(float)
    if fill is not None:
        src = src.copy()
        src[~mask] = fill
    col = bicubic(src, Xg, Yg)
    return np.dstack([np.clip(np.round(col), 0, 255).astype(np.uint8), np.full((h, w), 255, np.uint8)])


def grain_texture(rgb, mask, boxes, size=128, seed=0):
    """Detail texture for a material (leather grain, plastic speckle, wood): the picture's texels
    in the given boxes with their slow shading removed (divided by a blur), mirrored into a
    size x size tile; mean ~200 so that the vertex colour (baked light x material / 0.78) can
    scale it (pattern bit 14)."""
    patches = []
    for X0, Y0, X1, Y1 in boxes:
        p = rgb[Y0:Y1, X0:X1].astype(float)
        m = mask[Y0:Y1, X0:X1]
        if p.size == 0 or m.mean() < 0.9:
            continue
        lum = p @ np.array([0.3, 0.59, 0.11])
        slow = ndimage.gaussian_filter(lum, 4.0)
        patches.append((lum / np.maximum(slow, 1.0), p / np.maximum(p.mean((0, 1)), 1.0)))
    if not patches:
        t = np.full((size, size), 1.0)
    else:
        rng = np.random.default_rng(seed)
        t = np.zeros((size, size))
        n = np.zeros((size, size))
        for k in range(12):
            d, _ = patches[k % len(patches)]
            ph, pw = d.shape
            ry = int(rng.integers(0, size))
            rx = int(rng.integers(0, size))
            tile = np.tile(np.concatenate([d, d[:, ::-1]], 1), (size // ph + 2, size // (2 * pw) + 2))
            tile = np.concatenate([tile, tile[::-1]], 0)
            t += np.roll(np.roll(tile[:size, :size], ry, 0), rx, 1)
            n += 1
        t /= n
    t = 1.0 + (t - t.mean()) * 1.4
    g = np.clip(200.0 * t, 120, 255)
    img = np.dstack([g, g, g, np.full_like(g, 255)]).astype(np.uint8)
    return img


def wood_texture(rgb, mask, boxes, size=256):
    """Burl walnut from the picture's wood texels: the dial-free patches mirrored (book-matched)
    into a size x size tile, slow shading removed; colour kept (pattern bit 14 with a grey vertex
    colour carries the baked light)."""
    patches = []
    for X0, Y0, X1, Y1 in boxes:
        p = rgb[Y0:Y1, X0:X1].astype(float)
        if p.size:
            lum = p @ np.array([0.3, 0.59, 0.11])
            slow = ndimage.gaussian_filter(lum, 6.0)
            p = p * (lum.mean() / np.maximum(slow, 1.0))[..., None]
            p = np.repeat(p, 2, 0)  # rows are 1.2 x taller; stretch the veneer back towards round
            patches.append(p)
    tile = np.zeros((size, size, 3))
    y = 0
    k = 0
    while y < size:
        p = patches[k % len(patches)]
        x = 0
        row_h = min(p.shape[0], size - y)
        flip = False
        while x < size:
            q = p[:row_h, ::-1] if flip else p[:row_h]
            w = min(q.shape[1], size - x)
            tile[y:y + row_h, x:x + w] = q[:, :w]
            x += w
            flip = not flip
        y += row_h
        k += 1
    tile = ndimage.zoom(tile, (1, 1, 1), order=1)
    img = np.dstack([np.clip(tile, 0, 255), np.full((size, size), 255)]).astype(np.uint8)
    return img


# ---- materials --------------------------------------------------------------------------------

class Mat:
    """A surface: flat colour (baked light, optional sheen) or a texture (pattern 5 / 6, with bit 14
    the vertex colour carries the baked light)."""

    def __init__(self, colour, gloss=0.0, tex=None, shade=True, alpha=False):
        self.colour = np.asarray(colour, float)
        self.gloss = gloss
        self.tex = tex       # (tb, ts) or None
        self.shade = shade   # textured: vertex colour multiplies the texel (pattern bit 14)
        self.alpha = alpha

    def pattern(self):
        if self.tex is None:
            return PATTERN_FLAT
        return (PATTERN_ALPHA if self.alpha else PATTERN_ATLAS) | (PATTERN_SHADE if self.shade else 0)


BAKE_GAIN = 1.0  # occlusion factor of dash vertices (cockpit3d.bake: dash curve, bake flag 2)


def fit_colour(c, k=0.76):
    """Material colour whose baked look (x k) matches a picture colour; hue kept below 255."""
    c = np.asarray(c, float) / k
    m = c.max()
    return c * (255.0 / m) if m > 255.0 else c


# ---- the kit ----------------------------------------------------------------------------------

class DashKit:
    def __init__(self, ck, spec):
        self.c3 = sys.modules[type(ck).__module__]
        c3 = self.c3
        self.ck, self.spec = ck, spec
        self.car, self.art = ck.car, ck.art
        self.E = np.asarray(ck.E, float)
        self.right, self.up, self.fwd = [np.asarray(v, float) for v in ck.basis()]
        self.ty = math.tan(math.radians(c3.REF_VFOV) / 2)
        self.tx = self.ty * 4.0 / 3.0
        self.T = ck.car.T
        self.mesh = c3.Mesh()
        self.glow = c3.Mesh()
        self.cover = c3.Mesh()
        self.lamps = []         # (name, function, argument, emission, Mesh)
        self.place_T = []       # (M, 3, 3) arrays: surfaces details are placed on
        self.dials = {}         # name -> dict(centre, normal, up, right, radius)
        self.info = {}
        self.single = abs(self.E[0]) < 0.05
        self.setup_materials()

    # -- projection --------------------------------------------------------------------------------
    def plane(self, X, Y, D):
        """Picture position -> coordinates (metres) on the plane perpendicular to the view axis at
        depth D: (right, up)."""
        X = np.asarray(X, float)
        Y = np.asarray(Y, float)
        return np.stack([(X / 320.0 - 1.0) * self.tx * D, (1.0 - Y / 200.0) * self.ty * D], -1)

    def sight(self, p2, D0, D):
        """Point on the sight line through plane point p2 (coordinates at depth D0) at depth D."""
        p2 = np.asarray(p2, float)
        d = self.fwd + (p2[..., 0:1] * self.right + p2[..., 1:2] * self.up) / D0
        return self.E + d * np.asarray(D, float)[..., None] if np.ndim(D) else self.E + d * D

    def at(self, X, Y, D):
        return self.sight(self.plane(X, Y, 1.0), 1.0, D)

    def to_pic(self, P):
        a = self.ck.to_art(P)
        return a[..., 0], a[..., 1], a[..., 2]

    def px(self, D):
        """Metres per picture column at depth D."""
        return D * self.tx / 320.0

    # -- body clearance ---------------------------------------------------------------------------
    def clip_towards(self, A, P, margin=0.03):
        """Moves P (N, 3) towards anchors A (N, 3) until the segment stays margin clear of the body."""
        A = np.atleast_2d(np.asarray(A, float))
        P = np.atleast_2d(np.asarray(P, float)).copy()
        A = np.broadcast_to(A, P.shape)
        d = P - A
        L = np.linalg.norm(d, axis=1)
        ok = L > 1e-6
        if not ok.any():
            return P
        t, _ = self.c3.ray_tris(A[ok], d[ok] / L[ok, None], self.T)
        lim = np.maximum(t - margin, 0.0)
        s = np.minimum(L[ok], lim) / L[ok]
        P[ok] = A[ok] + d[ok] * s[:, None]
        return P

    # -- materials --------------------------------------------------------------------------------
    def tex(self, img):
        return self.ck.atlas.add(img)

    def setup_materials(self):
        """Materials in picture terms: each has the colour it shows in the picture (measured on
        the picture: with_samples, or set in the layout's `colours`, picture colour and gloss),
        turned into a vertex colour whose baked look matches it; grain textures (pattern bit 14)
        from the picture's own texels in the measured sample boxes where the layout asks for them."""
        sp, art = self.spec, self.art
        measured = sp.get("sample_colours", {})  # measured on the picture (with_samples)

        def sampled(name, default):
            return np.asarray(measured[name], float) if name in measured else np.asarray(default, float)

        plastic = sampled("plastic", self.ck.trim) * sp.get("plastic_gain", 1.0)
        pc = {  # picture colour, gloss
            "plastic": (plastic, sp.get("plastic_gloss", 0.35)),
            "dark": (plastic * 0.62, 0.25),
            "black": (np.array([11.0, 11.0, 12.0]), 0.3),
            "panel": (sampled("panel", (14, 14, 16)) * 0.9, 0.4),
            "rim": (plastic * 2.0, 0.9),
            "chrome": (np.array([150.0, 152.0, 156.0]), 1.0),
            "silver": (np.array([110.0, 111.0, 115.0]), 0.8),
            "bolt": (np.array([86.0, 88.0, 90.0]), 0.6),
            "rubber": (np.array([7.0, 7.0, 8.0]), 0.05),
            "slat": (plastic * 0.75, 0.2),
            "seam": (np.array([6.0, 6.0, 7.0]), 0.0),
            "lightgrey": (np.array([93.0, 93.0, 95.0]), 0.5),
        }
        if "leather" in measured:
            pc["leather"] = (sampled("leather", (0, 0, 0)) * sp.get("leather_gain", 1.0), 0.18)
        for name, c in sp.get("colours", {}).items():
            pc[name] = (np.asarray(c[0], float), c[1] if len(c) > 1 else 0.2)
        grains = dict(sp.get("grains", {}))
        if sp.get("plastic_grain"):
            grains["plastic"] = sp["plastic_grain"]
        if sp.get("leather_boxes"):
            grains.setdefault("leather", sp["leather_boxes"])
        M = {}
        for name, (c, g) in pc.items():
            if name in grains:
                img = grain_texture(art.rgb, art.mask, grains[name], 128, seed=len(M))
                M[name] = Mat(fit_colour(c, 0.76 * 0.78), gloss=g, tex=self.tex(img))
            else:
                M[name] = Mat(fit_colour(c), gloss=g)
        if "leather" not in M:
            M["leather"] = M["plastic"]
        if sp.get("wood_boxes"):
            w = wood_texture(art.rgb, art.mask, sp["wood_boxes"], 256)
            M["wood"] = Mat((255, 255, 255), gloss=0.55, tex=self.tex(w))
        self.M = M

    # -- vertices ---------------------------------------------------------------------------------
    def V(self, m, p, n, mat, uv=(0.0, 0.0), ao=1.0, colour=None, lay=0):
        mat = self.M[mat] if isinstance(mat, str) else mat
        c = mat.colour if colour is None else colour
        pat = mat.pattern() | layer(lay)
        tb, ts = mat.tex if mat.tex is not None else (0, 0)
        bake = 2 if (mat.tex is None or mat.shade) else False  # 2: the dash bake curve (cockpit3d.bake)
        return m.vert(p, n, c, uv=uv, pat=pat, tb=tb, ts=ts, bake=bake, gloss=mat.gloss, ao=ao * BAKE_GAIN)

    def grid(self, m, P, mat, out, uv=None, ao=None, closed=False, normals=None, colour=None, lay=0, both=False):
        """Quads over a grid of points P (nu, nv, 3); smooth normals from the grid, oriented
        towards `out` (a vector, an (nu, nv, 3) array or a callable of the point)."""
        P = np.asarray(P, float)
        nu, nv = P.shape[:2]
        if normals is None:
            if closed:
                du = np.roll(P, -1, 0) - np.roll(P, 1, 0)
            else:
                du = np.zeros_like(P)
                du[1:-1] = P[2:] - P[:-2]
                du[0] = P[1] - P[0]
                du[-1] = P[-1] - P[-2]
            dv = np.zeros_like(P)
            dv[:, 1:-1] = P[:, 2:] - P[:, :-2]
            dv[:, 0] = P[:, 1] - P[:, 0]
            dv[:, -1] = P[:, -1] - P[:, -2]
            N = np.cross(du, dv)
            bad = np.linalg.norm(N, axis=-1) < 1e-12
            if bad.any():
                N2 = np.cross(du + 1e-9, dv + np.array([0, 1e-9, 0]))
                N[bad] = N2[bad]
            N = nrm(N)
        else:
            N = nrm(np.broadcast_to(normals, P.shape))
        if callable(out):
            O = np.array([[out(P[i, j]) for j in range(nv)] for i in range(nu)])
        else:
            O = np.broadcast_to(np.asarray(out, float), P.shape)
        flip = (N * O).sum(-1) < 0
        N = np.where(flip[..., None], -N, N)
        ids = np.zeros((nu, nv), int)
        for i in range(nu):
            for j in range(nv):
                ids[i, j] = self.V(m, P[i, j], N[i, j], mat, uv=(0, 0) if uv is None else tuple(uv[i, j]),
                                   ao=1.0 if ao is None else float(np.broadcast_to(ao, (nu, nv))[i, j]),
                                   colour=None if colour is None else np.broadcast_to(colour, (nu, nv, 3))[i, j], lay=lay)
        for i in range(nu if closed else nu - 1):
            i2 = (i + 1) % nu
            for j in range(nv - 1):
                a, b, c, d = ids[i, j], ids[i2, j], ids[i2, j + 1], ids[i, j + 1]
                o = N[i, j] + N[i2, j] + N[i2, j + 1] + N[i, j + 1]
                if np.linalg.norm(P[i, j] - P[i2, j]) < 1e-9 and np.linalg.norm(P[i, j + 1] - P[i2, j + 1]) < 1e-9:
                    continue
                m.quad(a, b, c, d, o)
                if both:
                    m.quad(a, d, c, b, -o)
        return ids, N

    def fan(self, m, pts3, n, mat, uv=None, lay=0, colour=None):
        """Planar polygon (K, 3) facing n, triangulated in its plane."""
        n = nrm(n)
        u = nrm(np.cross(n, [0.0, 1.0, 0.0]) if abs(n[1]) < 0.9 else np.cross(n, [1.0, 0.0, 0.0]))
        v = np.cross(n, u)
        q = np.stack([(pts3 - pts3[0]) @ u, (pts3 - pts3[0]) @ v], -1)
        if poly_area(q) < 0:
            q, pts3 = q[::-1], pts3[::-1]
            uv = None if uv is None else list(uv)[::-1]
        P2, tris = earcut(q)
        ids = []
        for k in range(len(P2)):
            # no holes: earcut keeps the (counter-clockwise) input points in order
            ids.append(self.V(m, pts3[k], n, mat, uv=(0, 0) if uv is None else uv[k], lay=lay, colour=colour))
        for a, b, c in tris:
            m.tri(ids[a], ids[b], ids[c], n)

    def register(self, P_tris):
        if len(P_tris):
            self.place_T.append(np.asarray(P_tris, float).reshape(-1, 3, 3))

    def mesh_tris(self, m, start_tri=0):
        P = np.array(m.P)
        T = np.array(m.T[start_tri:], int)
        return P[T] if len(T) else np.zeros((0, 3, 3))

    def place(self, X, Y):
        """Point and normal (towards the driver) of the first registered surface on the sight line
        through picture position (X, Y)."""
        if not self.place_T:
            return None, None
        T = np.concatenate(self.place_T)
        d = nrm(self.at(X, Y, 1.0) - self.E)
        t, k = self.c3.ray_tris(self.E[None], d[None], T)
        if not np.isfinite(t[0]):
            return None, None
        p = self.E + d * t[0]
        tri = T[k[0]]
        n = nrm(np.cross(tri[1] - tri[0], tri[2] - tri[0]))
        if n @ (self.E - p) < 0:
            n = -n
        return p, n

    def frame_at(self, p, n):
        """Local frame on a surface: right (driver's right), up, normal (towards the driver)."""
        up = nrm(self.up - n * (self.up @ n))
        right = nrm(np.cross(up, n))
        if right @ self.right < 0:
            right = -right
        return right, up, n

    # -- dash body --------------------------------------------------------------------------------
    def lip_observations(self):
        sp, art = self.spec, self.art
        D0 = sp.get("lip_depth", 0.72)
        skip = sp.get("lip_skip", [])
        obs = []
        for X in range(0, 641, 4):
            if any(a <= X <= b for a, b in skip):
                continue
            xc = min(max(X, 0), 639)
            Y = float(art.top[max(0, xc - 2):xc + 3].min()) + 0.5 + sp.get("lip_row_offset", 0.0)
            if Y >= 395:
                continue
            wrap = sp.get("wrap", 0.0) * max(0.0, (sp.get("wrap_from", 120) - X) / sp.get("wrap_from", 120)) ** 2
            obs.append(self.at(X, Y, D0 - wrap))
        return np.array(obs)

    def build_dash_body(self):
        sp, E, c3 = self.spec, self.E, self.c3
        m = self.mesh
        start_tris = len(m.T)
        obs = self.lip_observations()
        ax_o = np.abs(obs[:, 0])
        sig = sp.get("lip_sigma", 0.035)

        def lip(ax):
            w = np.exp(-0.5 * ((ax_o - ax) / sig) ** 2) + 1e-12
            # far from any observation: the nearest observations dominate (hold)
            if w.sum() < 1e-6:
                k = int(np.argmin(np.abs(ax_o - ax)))
                return obs[k, 1], obs[k, 2]
            return float((obs[:, 1] * w).sum() / w.sum()), float((obs[:, 2] * w).sum() / w.sum())

        # Cabin width at the dash: the narrowest of several probes (the low-poly bodies have
        # openings: a single ray can leave through a gap).
        zp = float(np.median(obs[:, 2]))
        yp = float(np.median(obs[:, 1]))
        o, d = [], []
        for dy in (-0.05, -0.12, -0.2, -0.3):
            for dz in (-0.05, 0.05, 0.15):
                o += [[0.0, yp + dy, zp + dz]] * 2
                d += [[1.0, 0, 0], [-1.0, 0, 0]]
        t, _ = c3.ray_tris(np.array(o), np.array(d), self.T)
        t = np.minimum(t, 1.4).reshape(-1, 2)
        WL, WR = float(np.percentile(t[:, 0], 25)) - 0.03, float(np.percentile(t[:, 1], 25)) - 0.03
        if "half_width" in sp:  # the single seater's tub: narrower than the body around it
            WL, WR = min(WL, sp["half_width"]), min(WR, sp["half_width"])
        self.info["dash_width"] = [round(float(WL), 3), round(float(WR), 3)]
        n_st = sp.get("stations", 44)
        xs = np.linspace(WL, -WR, n_st)
        drop = sp.get("drop", 0.52)
        lean = sp.get("lean", 0.10)
        bulge = sp.get("bulge", 0.015)
        r_lip = sp.get("lip_radius", 0.022)
        bands = sp.get("bands", [])
        # Band boundaries as fractions of the facia (from the picture rows at the reference column).
        band_t = []
        for name, row, step in bands:
            X = sp.get("band_ref_x", 40)
            Pr = self.at(X, row, sp.get("lip_depth", 0.72))
            yl, zl = lip(abs(Pr[0]))
            # facia line from the lip down: find t where the sight line meets it
            L = np.array([Pr[0], yl, zl])
            B = np.array([Pr[0], E[1] - drop, zl + lean])
            d = nrm(Pr - E)
            # intersect the sight line with the line L-B in the vertical plane through x = Pr.x
            best, bt = 1e9, 0.5
            for tt in np.linspace(0, 1, 401):
                q = L + (B - L) * tt
                qq = E + d * ((q[0] - E[0]) / d[0] if abs(d[0]) > 1e-6 else np.linalg.norm(q - E))
                pp = E + d * np.linalg.norm(q - E)
                dist = np.linalg.norm(np.cross(q - E, d))
                if dist < best:
                    best, bt = dist, tt
            band_t.append((name, bt, step))
        self.info["band_t"] = [(n, round(t, 3)) for n, t, s in band_t]
        self.band_t = band_t
        n_f = sp.get("facia_rows", 12)
        profiles = []   # per station: list of segments (material, (k, 3) points, step flags)
        tops = []
        for x in xs:
            ax = abs(x)
            yl, zl = lip(ax)
            L = np.array([x, yl, zl])
            B = np.array([x, E[1] - drop, zl + lean])
            dvec = B - L
            nf = nrm(np.array([0.0, dvec[2], -dvec[1]]))
            if nf[2] < 0:
                nf = -nf
            fdir = nrm(dvec)
            # Dash top: forward from the lip, kept on the lip's picture row (a little below): seen
            # edge-on from the eye, so the picture's silhouette stays the lip; a surface from
            # anywhere else.
            upv, fv = self.up, self.fwd
            rL = float((L - E) @ upv) / float((L - E) @ fv) - math.tan(math.radians(2.0))

            def topq(u, x=x, zl=zl, rL=rL):
                z = zl - u
                dz = z - E[2]
                yy = E[1] + dz * (rL * fv[2] - upv[2]) / (upv[1] - rL * fv[1])
                return np.array([x, yy, z])
            far = topq(0.9)
            far = self.clip_towards(L + np.array([0, -0.005, -0.01]), far[None], 0.06)[0]
            U = max(0.05, zl - far[2])
            us = np.linspace(U, r_lip, 6)
            top_pts = [topq(u) for u in us]
            # curl down at the windscreen base (defroster lip)
            curl = top_pts[0] + np.array([0.0, -0.035, 0.012])
            top_pts = [curl] + top_pts
            tdir = nrm(topq(0.0) - topq(r_lip))  # backwards along the top (towards the lip)
            # Lip fillet: quadratic Bezier from the top to the facia.
            a0 = L - tdir * r_lip
            a1 = L + fdir * r_lip
            fil = [(1 - t) ** 2 * a0 + 2 * (1 - t) * t * L + t * t * a1 for t in np.linspace(0, 1, 5)[1:-1]]
            segs = []
            pts = top_pts + fil
            tvals = list(np.linspace(0.0, 1.0, n_f))
            cuts = sorted(set([bt for _, bt, _ in band_t]))
            for bt in cuts:
                tvals += [bt]
            tvals = sorted(set([round(v, 5) for v in tvals]))
            r_f = r_lip / max(np.linalg.norm(dvec), 1e-6)

            rec = self.recess_at(x)

            def facia(t, rec=rec):
                t = max(t, r_f)
                # behind the instrument cluster the facia steps back (the cluster's tubes need room)
                return L + dvec * t + nf * (bulge * math.sin(math.pi * t) - rec * smoothstep(0.02, 0.12, t))

            cur_mat, cur_pts = "plastic", pts
            band_i = -1
            step_now = 0.0
            for t in tvals:
                # entering a band?
                while band_i + 1 < len(band_t) and t >= band_t[band_i + 1][1] - 1e-9:
                    band_i += 1
                    name, bt, step = band_t[band_i]
                    q = facia(bt) + nf * step_now
                    cur_pts.append(q)
                    segs.append((cur_mat, cur_pts))
                    # seam: a dark groove between the materials, then the band proud by `step`
                    segs.append(("seam", [q, facia(bt) + nf * (step * 0.3) + fdir * 0.002]))
                    step_now = step
                    cur_mat = name
                    cur_pts = [facia(bt) + nf * step_now + fdir * 0.004]
                    continue
                cur_pts.append(facia(t) + nf * step_now)
            # knee roll and underside
            Bq = facia(1.0) + nf * step_now
            cur_pts += [Bq + fdir * 0.02 - nf * 0.01, Bq + fdir * 0.03 - nf * 0.04]
            segs.append((cur_mat, cur_pts))
            under = [Bq + fdir * 0.03 - nf * 0.04, Bq + np.array([0.0, -0.04, -0.20]), Bq + np.array([0.0, -0.05, -0.40])]
            segs.append(("dark", under))
            profiles.append(segs)
            tops.append(L)
        # Keep everything inside the body: profile points pulled towards the station's lip.
        for i, segs in enumerate(profiles):
            L = tops[i]
            anchor = L + np.array([0.0, -0.05, 0.08])
            for k, (mat, pts) in enumerate(segs):
                P = np.array(pts)
                P = self.clip_towards(np.repeat(anchor[None], len(P), 0), P, 0.035)
                segs[k] = (mat, list(P))
        # And inside the side walls (doors, side glass): points past the wall at their height move
        # in to 2.5 cm inside it.
        for i, segs in enumerate(profiles):
            for k, (mat, pts) in enumerate(segs):
                P = np.array(pts)
                sgn = 1.0 if xs[i] >= 0 else -1.0
                o = P.copy()
                o[:, 0] = 0.0
                t, _ = c3.ray_tris(o, np.repeat(np.array([[sgn, 0.0, 0.0]]), len(P), 0), self.T)
                lim = np.minimum(t, 1.4) - 0.025
                P[:, 0] = sgn * np.minimum(np.abs(P[:, 0]), lim)
                segs[k] = (mat, list(P))
        # Edges between stations can still cut a concave corner of the body (windscreen base,
        # A-pillar feet): pull such points towards their station's anchor.
        counts = [len(pts) for mat, pts in profiles[0]]
        G = np.array([np.concatenate([np.array(pts) for mat, pts in segs]) for segs in profiles])
        anchors = np.array([tops[i] * np.array([0.0, 1.0, 1.0]) + np.array([np.sign(xs[i]) * max(abs(xs[i]) - 0.3, 0.0),
                                                                               -0.05, 0.08]) for i in range(len(xs))])[:, None, :]
        self.info["dash_points_pulled_in"] = pull_in(G, anchors, self.T)
        for i, segs in enumerate(profiles):
            o = 0
            for k, (mat, pts) in enumerate(segs):
                segs[k] = (mat, list(G[i, o:o + counts[k]]))
                o += counts[k]
        # Loft each segment across the stations (same segment structure everywhere).
        nseg = len(profiles[0])
        out_fn = lambda q: (self.E + np.array([0.0, -0.1, 0.0])) - q
        for k in range(nseg):
            mat = profiles[0][k][0]
            P = np.array([profiles[i][k][1] for i in range(len(xs))])
            # outward: towards the cabin (the eye) for the top / facia; down for the underside
            if mat == "dark" and k == nseg - 1:
                out = np.array([0.0, -1.0, 0.3])
            else:
                out = out_fn
            uv = None
            M = self.M[mat]
            if M.tex is not None:
                arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P[len(xs) // 2], axis=0), axis=1))])
                uvs = np.zeros(P.shape[:2] + (2,))
                uvs[..., 0] = np.clip(np.abs(P[..., 0]) / 1.25 * 255.0, 0, 255)
                uvs[..., 1] = np.clip((arc[None, :] / 1.4) * 255.0 + 8, 0, 255)
                uv = uvs
            ao = None
            self.grid(m, P, mat, out, uv=uv, ao=ao)
        self.info["dash_body_loft_tris"] = len(m.T) - start_tris
        # End caps at the doors.
        for i, sgn in ((0, 1.0), (len(xs) - 1, -1.0)):
            ring = []
            for mat, pts in profiles[i]:
                ring += list(pts)
            # the facia's profile only (from the lip down): the long thin top would make chords
            # that cut the body's corner at the A-pillar foot
            ring = np.array(ring[7:])
            # drop duplicates
            keep = [0]
            for j in range(1, len(ring)):
                if np.linalg.norm(ring[j] - ring[keep[-1]]) > 1e-4:
                    keep.append(j)
            ring = ring[keep]
            if len(ring) >= 3:
                q = np.stack([ring[:, 2], ring[:, 1]], -1)
                try:
                    P2, tris = earcut(q)
                except Exception:
                    tris = []
                n = np.array([sgn, 0.0, 0.0])
                if len(tris):
                    # chords of a concave profile can cut the body: those triangles are left out
                    tr = ring[np.asarray(tris)]
                    ok = ~segments_cross(np.concatenate([tr[:, 0], tr[:, 1], tr[:, 2]]),
                                         np.concatenate([tr[:, 1], tr[:, 2], tr[:, 0]]), self.T).reshape(3, -1).any(0)
                    tris = np.asarray(tris)[ok]
                ids = [self.V(m, ring[j], n, "dark") for j in range(len(ring))]
                for a, b, c in tris:
                    m.tri(ids[a], ids[b], ids[c], n)
        self.stations = xs
        self.profiles = profiles
        self.lip = lip
        self.facia_frame = dict(drop=drop, lean=lean, bulge=bulge)
        self.register(self.mesh_tris(m, start_tris))
        self.info["dash_body_tris"] = len(m.T) - start_tris

    def recess_at(self, x):
        """How far the facia steps back behind the instrument cluster at model x (m)."""
        cl = self.spec.get("cluster")
        if not cl or cl.get("recess", 0.09) <= 0:
            return 0.0
        if not hasattr(self, "_cl_x"):
            P = self.at(*np.array(cl["outline"], float).T, cl.get("depth", 0.62))
            self._cl_x = (float(P[:, 0].min()), float(P[:, 0].max()))
        x0, x1 = self._cl_x
        m = cl.get("recess_margin", 0.03)
        w = smoothstep(x0 + m * 0.3, x0 + m, x) * (1.0 - smoothstep(x1 - m, x1 - m * 0.3, x))
        return float(w) * cl.get("recess", 0.09)

    def facia_point(self, x, t):
        """Point and normal on the (unbanded) facia at model x, fraction t from the lip."""
        yl, zl = self.lip(abs(x))
        E = self.E
        L = np.array([x, yl, zl])
        B = np.array([x, E[1] - self.facia_frame["drop"], zl + self.facia_frame["lean"]])
        dvec = B - L
        nf = nrm(np.array([0.0, dvec[2], -dvec[1]]))
        if nf[2] < 0:
            nf = -nf
        p = L + dvec * t + nf * self.facia_frame["bulge"] * math.sin(math.pi * t)
        return p, nf

    # -- instrument cluster -----------------------------------------------------------------------
    def build_cluster(self):
        cl = self.spec.get("cluster")
        if not cl:
            return
        m = self.mesh
        start_tris = len(m.T)
        D = cl.get("depth", 0.62)
        rho = cl.get("rho", 0.012)
        dp = cl.get("panel_depth", 0.06)
        n = cl.get("samples", 64)
        O = resample(self.plane(*np.array(cl["outline"], float).T, D), n)  # plane coords at D
        # In-plane normals pointing away from the cluster's inside.
        tang = np.gradient(O, axis=0)
        nrm2 = nrm(np.stack([tang[:, 1], -tang[:, 0]], -1))
        cen = self.plane(*np.array(cl.get("centre", (320, 330)), float), D)
        if ((O - cen) * nrm2).sum(-1).mean() < 0:
            nrm2 = -nrm2
        # Hood profile (offset in the plane, depth behind the rim front), per outline point:
        # inner wall back to the panel, rolled rim, outer shell back along the sight lines.
        flare = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(cl.get("flare", [0.0]))), cl.get("flare", [0.0]))
        back = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(cl.get("back", [0.12]))), cl.get("back", [0.12]))
        prof = [(-rho, dp), (-rho, dp * 0.5), (-rho, rho * 1.2)]
        for th in np.linspace(math.pi, 0.0, 9):
            prof.append((rho * math.cos(th), rho * (1.0 - math.sin(th))))
        rows = []
        for i in range(n):
            pr = list(prof)
            pr.append((rho + flare[i] * 0.4, rho + back[i] * 0.35))
            pr.append((rho + flare[i], back[i]))
            rows.append([self.sight(O[i] + nrm2[i] * off, D, D + dep) for off, dep in pr])
        P = np.array(rows)
        # Clamp the outer shell inside the body (towards the rim).
        for i in range(n):
            P[i, -2:] = self.clip_towards(np.repeat(P[i, len(prof) - 1][None], 2, 0), P[i, -2:], 0.04)
        nin = len(prof)
        rim_mat = cl.get("rim", "rim")
        shell_mat = cl.get("shell", "plastic")
        # inner wall (panel material), rim, shell: three lofts sharing rows
        out_in = lambda q: self.E - q
        self.grid(m, P[:, 0:4], cl.get("wall", "panel"), self.cluster_inward(O, nrm2, D), ao=np.linspace(0.55, 0.9, 4)[None, :])
        self.grid(m, P[:, 2:nin], rim_mat, self.cluster_outward(P[:, 2:nin], O, nrm2, D))
        self.grid(m, P[:, nin - 1:], shell_mat, self.cluster_outward(P[:, nin - 1:], O, nrm2, D))
        # End caps at the two feet.
        for i, sgn in ((0, -1), (n - 1, 1)):
            ring = P[i]
            tng = nrm(P[min(i + 1, n - 1), 5] - P[max(i - 1, 0), 5]) * sgn
            q = np.stack([(ring - ring[0]) @ nrm(np.cross(tng, self.up)), (ring - ring[0]) @ self.up], -1)
            try:
                P2, tris = earcut(q)
                ids = [self.V(m, ring[j], tng, shell_mat) for j in range(len(ring))]
                for a, b, c in tris:
                    m.tri(ids[a], ids[b], ids[c], tng)
            except Exception:
                pass
        # Panel: the inner wall's back edge, closed along the given closure, with dial holes.
        Dp = D + dp
        inner = O - nrm2 * rho
        closure = cl.get("closure")
        if closure:
            cpts = self.plane(*np.array(closure, float).T, D)
            poly = np.concatenate([inner, cpts])
        else:
            poly = inner
        holes = []
        dial_specs = self.spec.get("dials", [])
        for dsp in dial_specs:
            if dsp.get("in_panel", True):
                c2 = self.plane(dsp["c"][0], dsp["c"][1], D)
                R = (dsp["r"] + dsp.get("bezel", 3)) * self.tx / 320.0 * D
                k = 40
                holes.append(np.stack([c2[0] + R * np.cos(np.linspace(0, 2 * np.pi, k, endpoint=False)),
                                       c2[1] + R * np.sin(np.linspace(0, 2 * np.pi, k, endpoint=False))], -1))
        P2, tris = earcut(poly, holes)
        pm = self.M[cl.get("panel", "panel")]
        uvp = None
        if cl.get("panel_tex"):
            X0, Y0, X1, Y1 = cl["panel_tex"]
            tw = 256
            th = min(256, int(round(tw * (Y1 - Y0) * ASPECT_Y / (X1 - X0))))
            img = crop_texture(self.art.rgb, self.art.mask, (X0, Y0, X1, Y1), tw, th)
            pm = Mat((255, 255, 255), tex=self.tex(img), shade=False)
            Xp = (P2[:, 0] / (self.tx * D) + 1.0) * 320.0
            Yp = (1.0 - P2[:, 1] / (self.ty * D)) * 200.0
            uvp = [(float(np.clip((x - X0) / (X1 - X0) * 255.0, 0, 255)), float(np.clip((y - Y0) / (Y1 - Y0) * 255.0, 0, 255)))
                   for x, y in zip(Xp, Yp)]
        elif pm.tex is not None:
            lo, hi = P2.min(0), P2.max(0)
            uvp = [(float((p[0] - lo[0]) / max(hi[0] - lo[0], 1e-6) * 255), float((hi[1] - p[1]) / max(hi[1] - lo[1], 1e-6) * 255))
                   for p in P2]
        ids = []
        npanel = -self.fwd
        for k, p in enumerate(P2):
            w = self.sight(p, D, Dp)
            ids.append(self.V(m, w, npanel, pm, uv=(0, 0) if uvp is None else uvp[k]))
        pstart = len(m.T)
        for a, b, c in tris:
            m.tri(ids[a], ids[b], ids[c], npanel)
        self.register(self.mesh_tris(m, pstart))
        # Walls behind the closure (the panel's free edges run back into the dash).
        if closure:
            wd = cl.get("closure_wall", 0.10)
            Cl = np.concatenate([inner[-1:], cpts, inner[:1]])
            Wp = np.array([[self.sight(p, D, Dp), self.sight(p, D, Dp + wd)] for p in Cl])
            self.grid(m, Wp, cl.get("wall", "panel"), lambda q: self.E - q)
        self.cluster = dict(D=D, Dp=Dp, O=O, n=nrm2)
        self.info["cluster_tris"] = len(m.T) - start_tris

    def cluster_inward(self, O, n2, D):
        cen = self.sight(O.mean(0), D, D)

        def f(q):
            return (cen - q) + (self.E - q) * 0.3
        return f

    def cluster_outward(self, P, O, n2, D):
        cen = self.sight(O.mean(0), D, D + 0.05)

        def f(q):
            return (q - cen) + (self.E - q) * 0.6
        return f

    # -- dials ------------------------------------------------------------------------------------
    def build_dials(self, dial_hd=None):
        sp = self.spec
        cl = getattr(self, "cluster", None)
        art = self.art
        for dsp in sp.get("dials", []):
            name = dsp["name"]
            gx, gy, r = dsp["c"][0], dsp["c"][1], dsp["r"]
            if cl and dsp.get("in_panel", True):
                D, Dp = cl["D"], cl["Dp"]
                c2 = self.plane(gx, gy, D)
                C = self.sight(c2, D, Dp)
                scale = Dp / D
                R = r * self.tx / 320.0 * D * scale
                bw = dsp.get("bezel", 3) * self.tx / 320.0 * D * scale
                n = -self.fwd
                right, up = self.right, self.up
            else:
                p, nn = self.place(gx, gy)
                if p is None:
                    continue
                right, up, n = self.frame_at(p, nn)
                C = p + n * dsp.get("lift", 0.0)
                Dz = (C - self.E) @ self.fwd
                R = r * self.px(Dz)
                bw = dsp.get("bezel", 3) * self.px(Dz)
            fwd_in = -n
            tube = dsp.get("tube", 0.03)
            proud = dsp.get("proud", 0.006)
            seg = dsp.get("segments", 48)
            ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
            ca, sa = np.cos(ang), np.sin(ang)
            radial = ca[:, None] * right[None] + sa[:, None] * up[None]
            m = self.mesh
            # Bezel ring (rounded): from the hole edge, proud, out to the panel.
            bz = dsp.get("bezel_mat", "rim")
            rp = [(R, 0.0015), (R + 0.15 * bw, -proud * 0.8), (R + 0.5 * bw, -proud), (R + 0.85 * bw, -proud * 0.7),
                  (R + bw, 0.0005)]
            Pz = np.array([[C + radial[i] * rr + fwd_in * dd for rr, dd in rp] for i in range(seg)])
            # outward from the ring's core (a torus-like solid on the panel)
            core = np.array([C + radial[i] * (R + bw * 0.5) + fwd_in * 0.002 for i in range(seg)])
            self.grid(m, Pz, bz, Pz - core[:, None, :], closed=True)
            # Tube wall: from the bezel back to the face.
            tz = [0.0015, tube * 0.5, tube]
            Pt = np.array([[C + radial[i] * R + fwd_in * dd for dd in tz] for i in range(seg)])
            ao = np.array([[0.9, 0.7, 0.5]] * seg)
            self.grid(m, Pt, dsp.get("tube_mat", "black"), lambda q, C=C: C - q + 0 * q, closed=True, ao=ao)
            # Face: the picture's dial as texture.
            res = dsp.get("res", 256)
            hd = dial_hd.get((self.car.model, name)) if dial_hd else None
            img, face_c = clean_dial(art.rgb, art.mask, gx, gy, r, res, hd)
            tb, ts = self.tex(img)
            face_mat = Mat((255, 255, 255), tex=(tb, ts), shade=False)
            Fc = C + fwd_in * tube
            ring = [Fc + radial[i] * R for i in range(seg)]
            uv_r = [(128.0 + 127.5 * ca[i], 128.0 - 127.5 * sa[i]) for i in range(seg)]
            # face, glow overlay (same texture's alpha, tinted vertex colour, pattern 6 | 14)
            tint = np.asarray(sp.get("tint", (1.0, 0.8, 0.55)), float)
            glow_mat = Mat(np.clip(tint * 255.0, 0, 255), tex=(tb, ts), shade=True, alpha=True)
            for mesh, mat, lay in ((m, face_mat, 0), (self.glow, glow_mat, 2)):
                c_id = self.V(mesh, Fc, n, mat, uv=(128.0, 128.0), lay=lay)
                ids = [self.V(mesh, ring[i], n, mat, uv=uv_r[i], lay=lay) for i in range(seg)]
                for i in range(seg):
                    mesh.tri(c_id, ids[i], ids[(i + 1) % seg], n)
            # Glass cover at the bezel's front.
            gc = C - fwd_in * proud * 0.9
            gr = R + bw * 0.45
            c_id = self.cover.vert(gc, n, (255, 255, 255), bake=False)
            ids = [self.cover.vert(gc + radial[i] * gr, n, (255, 255, 255), bake=False) for i in range(0, seg, 2)]
            for i in range(len(ids)):
                self.cover.tri(c_id, ids[i], ids[(i + 1) % len(ids)], n)
            self.dials[name] = dict(centre=Fc, normal=n, up=up, right=right, radius=R, face=face_c)
        self.info["dials"] = {k: dict(radius=round(float(v["radius"]), 4)) for k, v in self.dials.items()}

    # -- details ----------------------------------------------------------------------------------
    def local(self, X, Y, lift=0.0):
        p, nn = self.place(X, Y)
        if p is None:
            return None
        right, up, n = self.frame_at(p, nn)
        Dz = (p - self.E) @ self.fwd
        return dict(p=p + n * lift, right=right, up=up, n=n, s=self.px(Dz))

    def box(self, m, c, ax, half, mat, ao=1.0, skip_back=True):
        """Box with centre c, axes ax (3 rows: right, up, out), half extents."""
        r, u, o = ax
        hx, hy, hz = half
        corners = {}
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    corners[(sx, sy, sz)] = c + r * sx * hx + u * sy * hy + o * sz * hz
        faces = [((1, 0, 0), [(1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)]),
                 ((-1, 0, 0), [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)]),
                 ((0, 1, 0), [(-1, 1, -1), (-1, 1, 1), (1, 1, 1), (1, 1, -1)]),
                 ((0, -1, 0), [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]),
                 ((0, 0, 1), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),
                 ((0, 0, -1), [(-1, -1, -1), (-1, 1, -1), (1, 1, -1), (1, -1, -1)])]
        for (fx, fy, fz), cs in faces:
            if skip_back and fz == -1:
                continue
            nn = r * fx + u * fy + o * fz
            ids = [self.V(m, corners[k], nn, mat, ao=ao) for k in cs]
            m.quad(ids[0], ids[1], ids[2], ids[3], nn)

    def ring_frame(self, m, f, w, h, rad, fw, proud, mat, inner_mat, depth_in=0.004, seg=6, ellipse=False):
        """A housing on a surface: rounded rectangle (or ellipse) w x h (m), frame width fw, front
        `proud` off the surface, the inside floor `depth_in` off it. Returns the inner outline."""
        def outline(ww, hh, rr):
            if ellipse:
                a = np.linspace(0, 2 * np.pi, 4 * seg, endpoint=False)
                return np.stack([np.cos(a) * ww / 2, np.sin(a) * hh / 2], -1)
            rr = min(rr, ww / 2 - 1e-4, hh / 2 - 1e-4)
            pts = []
            for cx, cy, a0 in ((ww / 2 - rr, hh / 2 - rr, 0), (-ww / 2 + rr, hh / 2 - rr, 90),
                               (-ww / 2 + rr, -hh / 2 + rr, 180), (ww / 2 - rr, -hh / 2 + rr, 270)):
                for a in np.linspace(a0, a0 + 90, seg):
                    pts.append((cx + rr * math.cos(math.radians(a)), cy + rr * math.sin(math.radians(a))))
            return np.array(pts)
        o_out = outline(w, h, rad)
        o_in = outline(w - 2 * fw, h - 2 * fw, max(rad - fw, 0.001))
        r, u, n = f["right"], f["up"], f["n"]
        p0 = f["p"]
        W = lambda q, d: p0 + r * q[0] + u * q[1] + n * d
        # outer side wall, front face (frame), inner wall, floor
        rows = np.array([[W(q, -0.003), W(q, proud * 0.8), W(q * 0.995, proud)] for q in o_out])
        self.grid(m, rows, mat, lambda q: (q - p0) + n * 0.01, closed=True)
        fr = np.array([[W(o_out[i] * 0.995, proud), W(o_in[i], proud)] for i in range(len(o_out))])
        self.grid(m, fr, mat, n, closed=True)
        iw = np.array([[W(o_in[i], proud), W(o_in[i], depth_in)] for i in range(len(o_in))])
        self.grid(m, iw, inner_mat, lambda q: p0 - q + n * 0.002, closed=True, ao=np.array([[0.8, 0.5]] * len(o_in)))
        return o_in, W

    def build_vent(self, v):
        f = self.local(*v["c"])
        if f is None:
            return
        s = f["s"]
        m = self.mesh
        w = v["w"] * s
        h = v["h"] * s * ASPECT_Y
        proud = v.get("proud", 0.012)
        fw = v.get("frame", 3) * s
        ell = v.get("kind") == "oval"
        o_in, W = self.ring_frame(m, f, w, h, v.get("radius", 4) * s, fw, proud, v.get("mat", "dark"), "black",
                                  depth_in=0.003, ellipse=ell)
        # floor
        self.fan(m, np.array([W(q, 0.003) for q in o_in]), f["n"], "black")
        # slats
        n_sl = v.get("slats", 6)
        orient = v.get("orient", "h")
        iw, ih = w - 2 * fw, h - 2 * fw
        tilt = math.radians(v.get("tilt", 25))
        for k in range(n_sl):
            fr = (k + 0.5) / n_sl - 0.5
            if orient == "h":
                cpos = np.array([0.0, fr * ih])
                length = iw * (math.sqrt(max(0.0, 1 - (2 * fr) ** 2)) if ell else 1.0) * 0.98
                along = f["right"]
                across = nrm(f["up"] * math.cos(tilt) + f["n"] * math.sin(tilt))
                thick = ih / n_sl * 0.75
            else:
                cpos = np.array([fr * iw, 0.0])
                length = ih * (math.sqrt(max(0.0, 1 - (2 * fr) ** 2)) if ell else 1.0) * 0.98
                along = f["up"]
                across = nrm(f["right"] * math.cos(tilt) + f["n"] * math.sin(tilt))
                thick = iw / n_sl * 0.75
            c = W(cpos, proud * 0.55)
            ax = (along, nrm(np.cross(f["n"], along)) if orient == "h" else nrm(np.cross(along, f["n"])), f["n"])
            # thin blade: two quads (front and back), both visible
            a = c - along * length / 2 - across * thick / 2
            b = c + along * length / 2 - across * thick / 2
            cc = c + along * length / 2 + across * thick / 2
            d = c - along * length / 2 + across * thick / 2
            nn = nrm(np.cross(along, across))
            if nn @ f["n"] < 0:
                nn = -nn
            ids = [self.V(m, q, nn, "slat") for q in (a, b, cc, d)]
            m.quad(ids[0], ids[1], ids[2], ids[3], nn)
            ids2 = [self.V(m, q, -nn, "slat", ao=0.6) for q in (a, b, cc, d)]
            m.quad(ids2[0], ids2[3], ids2[2], ids2[1], -nn)

    def build_knob(self, k):
        f = self.local(*k["c"])
        if f is None:
            return
        s = f["s"]
        m = self.mesh
        r = k["r"] * s
        L = k.get("length", 0.018)
        seg = 12
        ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
        rad = np.cos(ang)[:, None] * f["right"] + np.sin(ang)[:, None] * f["up"]
        p0, n = f["p"], f["n"]
        prof = [(r * 1.05, -0.002), (r, L * 0.3), (r * 0.97, L * 0.9), (r * 0.85, L), (r * 0.4, L * 1.04), (0.0, L * 1.05)]
        P = np.array([[p0 + rad[i] * rr + n * dd for rr, dd in prof] for i in range(seg)])
        self.grid(m, P, k.get("mat", "black"), lambda q: (q - p0) * 0.5 + n * 0.01, closed=True)
        if k.get("marker", True):
            a = p0 + n * (L * 1.06) + f["up"] * r * 0.15
            b = p0 + n * (L * 1.06) + f["up"] * r * 0.8
            w = f["right"] * r * 0.08
            ids = [self.V(m, q, n, Mat((200, 200, 200))) for q in (a - w, b - w, b + w, a + w)]
            m.quad(ids[0], ids[1], ids[2], ids[3], n)

    def build_bolt(self, X, Y, r=2.6):
        f = self.local(X, Y)
        if f is None:
            return
        s = f["s"]
        m = self.mesh
        rr = r * s
        seg = 6
        ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
        rad = np.cos(ang)[:, None] * f["right"] + np.sin(ang)[:, None] * f["up"]
        p0, n = f["p"], f["n"]
        prof = [(rr, -0.001), (rr * 0.8, rr * 0.45), (0.0, rr * 0.6)]
        P = np.array([[p0 + rad[i] * a + n * b for a, b in prof] for i in range(seg)])
        self.grid(m, P, "bolt", lambda q: (q - p0) + n * 0.002, closed=True)

    def textured_disc(self, mesh, c, right, up, n, R, img_box, lay=0, mat_shade=False, emis=None, seg=20):
        art = self.art
        res = 32 if img_box[2] - img_box[0] < 40 else 64
        img = crop_texture(art.rgb, art.mask, img_box, res, res)
        tb, ts = self.tex(img)
        mat = Mat((255, 255, 255), tex=(tb, ts), shade=False)
        ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
        c_id = self.V(mesh, c, n, mat, uv=(128, 128), lay=lay)
        ids = [self.V(mesh, c + (math.cos(a) * right + math.sin(a) * up) * R, n, mat,
                      uv=(128 + 127 * math.cos(a), 128 - 127 * math.sin(a)), lay=lay) for a in ang]
        for i in range(seg):
            mesh.tri(c_id, ids[i], ids[(i + 1) % seg], n)
        return (tb, ts)

    def build_lamp(self, L):
        X, Y, r = L["c"][0], L["c"][1], L["r"]
        f = self.local(X, Y)
        if f is None:
            return
        s = f["s"]
        R = r * s
        m = self.mesh
        p0, n = f["p"], f["n"]
        proud = L.get("proud", 0.003)
        # bezel ring
        seg = 20
        ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
        rad = np.cos(ang)[:, None] * f["right"] + np.sin(ang)[:, None] * f["up"] * 1.0
        prof = [(R * 1.25, -0.001), (R * 1.18, proud * 1.3), (R * 1.02, proud * 1.2), (R, proud)]
        P = np.array([[p0 + rad[i] * a + n * b for a, b in prof] for i in range(seg)])
        core = np.array([p0 + rad[i] * R * 1.12 - n * 0.002 for i in range(seg)])
        self.grid(m, P, L.get("bezel_mat", "black"), P - core[:, None, :], closed=True)
        box = (X - r, Y - r / ASPECT_Y, X + r, Y + r / ASPECT_Y)
        c = p0 + n * proud
        self.textured_disc(m, c, f["right"], f["up"], n, R, box, seg=seg)
        func = L.get("func")
        if func is not None:
            lm = self.c3.Mesh()
            self.textured_disc(lm, c, f["right"], f["up"], n, R, box, lay=2, seg=seg)
            fn, arg = func if isinstance(func, tuple) else (func, 0)
            self.lamps.append((L.get("name", "lamp%d" % len(self.lamps)), fn, arg, L.get("emission", 2.2), lm))

    def build_inset(self, P):
        """Inset textured panel (lamp strip, display, switch panel): a frame on the surface with
        the picture's rectangle as the recessed face; optional glow / lamp overlay."""
        X0, Y0, X1, Y1 = P["box"]
        f = self.local((X0 + X1) / 2, (Y0 + Y1) / 2, lift=P.get("lift", 0.0))
        if f is None:
            return
        s = f["s"]
        m = self.mesh
        w, h = (X1 - X0) * s, (Y1 - Y0) * s * ASPECT_Y
        fw = P.get("frame", 1.5) * s
        proud = P.get("proud", 0.005)
        o_in, W = self.ring_frame(m, f, w + 2 * fw, h + 2 * fw, P.get("radius", 2) * s, fw, proud,
                                  P.get("mat", "black"), "black", depth_in=proud * 0.3)
        tw = P.get("tex_w", 128)
        th = max(8, min(256, int(round(tw * (Y1 - Y0) * ASPECT_Y / max(X1 - X0, 1)))))
        img = crop_texture(self.art.rgb, self.art.mask, P["box"], tw, th, fill=(10, 10, 10))
        tb, ts = self.tex(img)
        mat = Mat((255, 255, 255), tex=(tb, ts), shade=False)
        lo, hi = o_in.min(0), o_in.max(0)
        uv = [((q[0] - lo[0]) / (hi[0] - lo[0]) * 255.0, (hi[1] - q[1]) / (hi[1] - lo[1]) * 255.0) for q in o_in]
        pts = np.array([W(q, proud * 0.3) for q in o_in])
        self.fan(m, pts, f["n"], mat, uv=uv)
        if P.get("glow") or P.get("func") is not None:
            if P.get("glow_tex") == "alpha":
                lum = img[..., :3].astype(float) @ np.array([0.3, 0.59, 0.11])
                img2 = img.copy()
                img2[..., 3] = np.where(lum > P.get("glow_cut", 90), 255, 0)
                tb2, ts2 = self.tex(img2)
                tint = np.asarray(self.spec.get("tint", (1, 0.8, 0.55)), float) * 255
                gm = Mat(tint, tex=(tb2, ts2), shade=True, alpha=True)
            else:
                gm = mat
            lm = self.glow if P.get("glow") else self.c3.Mesh()
            self.fan(lm, pts, f["n"], gm, uv=uv, lay=2)
            if P.get("func") is not None:
                fn, arg = P["func"] if isinstance(P["func"], tuple) else (P["func"], 0)
                self.lamps.append((P.get("name", "panel%d" % len(self.lamps)), fn, arg, P.get("emission", 1.5), lm))

    # -- extras from the picture -------------------------------------------------------------------
    def tube_path(self, m, pts, radius, colours, sides=8, period=1):
        """Tube through 3D points with alternating ring colours (braided hoses, coiled cables)."""
        pts = [np.asarray(p, float) for p in pts]
        rings = []
        for k, p in enumerate(pts):
            d = nrm(pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)])
            s = np.cross(d, [0.0, 1.0, 0.0])
            if np.linalg.norm(s) < 1e-6:
                s = np.cross(d, [1.0, 0.0, 0.0])
            s = nrm(s)
            w = np.cross(s, d)
            col = colours[(k // period) % len(colours)]
            row = []
            for i in range(sides):
                a = 2 * math.pi * i / sides
                nn = s * math.cos(a) + w * math.sin(a)
                row.append(self.V(m, p + nn * radius, nn, Mat(col, gloss=0.5)))
            rings.append(row)
        for k in range(len(rings) - 1):
            for i in range(sides):
                i2 = (i + 1) % sides
                o = m.N[rings[k][i]] + m.N[rings[k][i2]]
                m.quad(rings[k][i], rings[k][i2], rings[k + 1][i2], rings[k + 1][i], o)

    def build_hose(self, h):
        pts = []
        for X, Y in resample(h["pts"], h.get("samples", 24)):
            f = self.local(X, Y, lift=h.get("lift", 0.02))
            if f is not None:
                pts.append(f["p"])
        if len(pts) < 2:
            return
        s = self.px(float((pts[0] - self.E) @ self.fwd))
        r = h["r"] * s
        if h.get("coil"):
            # Coiled cable: a helix around the path.
            path = resample(np.array(pts), h.get("turns", 14) * 8)
            out = []
            for k, p in enumerate(path):
                d = nrm(path[min(k + 1, len(path) - 1)] - path[max(k - 1, 0)])
                a1 = nrm(np.cross(d, [0.0, 1.0, 0.0]) if abs(d[1]) < 0.9 else np.cross(d, [1.0, 0.0, 0.0]))
                a2 = np.cross(d, a1)
                ang = 2 * math.pi * k / 8
                out.append(p + (a1 * math.cos(ang) + a2 * math.sin(ang)) * r)
            self.tube_path(self.mesh, out, h.get("wire", 0.0035), [np.asarray(c, float) for c in h["colours"]], sides=5)
        else:
            dense = resample(np.array(pts), h.get("rings", 40))
            self.tube_path(self.mesh, dense, r, [np.asarray(c, float) for c in h["colours"]], sides=8,
                           period=h.get("period", 1))

    def build_block(self, b):
        """A proud block on the dash (console tower, switch-panel housing): its front on the sight
        lines through the picture rectangle, `proud` in front of the surface, the sides back into
        the dash; registered so details can sit on it."""
        X0, Y0, X1, Y1 = b["box"]
        lift = b.get("proud", 0.04)
        corners = [(X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1)]
        front, back = [], []
        for X, Y in corners:
            p, nn = self.place(X, Y)
            if p is None:
                p = self.at(X, Y, self.spec.get("lip_depth", 0.72))
            d = nrm(p - self.E)
            front.append(p - d * lift)
            back.append(p + d * 0.06)
        front, back = np.array(front), np.array(back)
        m = self.mesh
        t0 = len(m.T)
        mat = b.get("mat", "plastic")
        nf = nrm(np.cross(front[1] - front[0], front[3] - front[0]))
        if nf @ (self.E - front.mean(0)) < 0:
            nf = -nf
        ids = [self.V(m, q, nf, mat) for q in front]
        m.quad(ids[0], ids[1], ids[2], ids[3], nf)
        self.register(self.mesh_tris(m, t0))
        cen = (front.mean(0) + back.mean(0)) / 2
        for i in range(4):
            j = (i + 1) % 4
            quad = np.array([front[i], front[j], back[j], back[i]])
            n = nrm(np.cross(quad[1] - quad[0], quad[3] - quad[0]))
            if n @ (quad.mean(0) - cen) < 0:
                n = -n
            ids = [self.V(m, q, n, mat, ao=0.85) for q in quad]
            m.quad(ids[0], ids[1], ids[2], ids[3], n)

    def build_pod(self, pd):
        """Round housing on the dash (car 03's display pods): an oval ring with a dark floor."""
        f = self.local(*pd["c"])
        if f is None:
            return
        s = f["s"]
        w, h = pd["w"] * s, pd["h"] * s * ASPECT_Y
        o_in, W = self.ring_frame(self.mesh, f, w, h, 0, pd.get("frame", 5) * s, pd.get("proud", 0.02),
                                  pd.get("mat", "plastic"), "black", depth_in=0.004, ellipse=True)
        t0 = len(self.mesh.T)
        self.fan(self.mesh, np.array([W(q, 0.004) for q in o_in]), f["n"], "black")
        self.register(self.mesh_tris(self.mesh, t0))

    # -- generic parts the picture does not show ---------------------------------------------------
    def band_offset(self, t):
        off = 0.0
        for name, bt, step in self.band_t:
            if t >= bt:
                off = step
        return off

    def facia_at(self, x, t, lift=0.0):
        p, n = self.facia_point(x, t)
        return p + n * (self.band_offset(t) + lift), n

    def build_glovebox(self):
        """Passenger side: the glovebox lid's outline (a groove) and its handle."""
        if self.single or self.spec.get("glovebox") is False:
            return
        m = self.mesh
        xc = -self.E[0] * self.spec.get("glovebox_x", 1.0)
        t0, t1 = self.spec.get("glovebox_t", (0.30, 0.62))
        w = self.spec.get("glovebox_w", 0.40)
        n_u, n_v = 10, 6
        pts = []
        for k in range(2 * (n_u + n_v)):
            # rectangle walk in (u, t)
            if k < n_u:
                u, t = -w / 2 + w * k / n_u, t0
            elif k < n_u + n_v:
                u, t = w / 2, t0 + (t1 - t0) * (k - n_u) / n_v
            elif k < 2 * n_u + n_v:
                u, t = w / 2 - w * (k - n_u - n_v) / n_u, t1
            else:
                u, t = -w / 2, t1 - (t1 - t0) * (k - 2 * n_u - n_v) / n_v
            pts.append((xc - u, t))
        ring = [self.facia_at(x, t, 0.0015) for x, t in pts]
        cx = np.mean([q for q, _ in ring], 0)
        G = np.array([[p, p + nrm(cx - p) * 0.004] for p, nn in ring])
        self.grid(m, G, "seam", lambda q: self.E - q, closed=True)
        # handle: a small pull at the top middle
        p, nn = self.facia_at(xc, t0 + 0.08, 0.004)
        right, up, n = self.frame_at(p, nn)
        self.box(m, p, (right, up, n), (0.055, 0.008, 0.008), self.spec.get("handle_mat", "silver"))

    def build_console(self):
        """Centre stack from the facia down to the console between the seats (two-seaters): a
        tapered housing with a radio and three climate knobs."""
        if self.single or self.spec.get("stack") is False:
            return
        E = self.E
        m = self.mesh
        H = E + np.array([0.0, -0.72, -0.095])
        zc0 = H[2] - 0.75
        top_y = H[1] + 0.12
        p_top, n_top = self.facia_at(0.0, self.spec.get("stack_t", 0.32))
        p_bot = np.array([0.0, top_y, zc0 + 0.02])
        secs = []
        for a in np.linspace(0.0, 1.0, 5):
            c = p_top * (1 - a) + p_bot * a
            front = nrm(np.array([0.0, 0.35 + 0.4 * a, 1.0]))
            w = 0.27 - 0.04 * a
            d = 0.22
            right = np.array([-1.0, 0.0, 0.0])
            secs.append([c + right * (w / 2) + front * 0.01, c - right * (w / 2) + front * 0.01,
                         c - right * (w / 2) - front * d, c + right * (w / 2) - front * d])
        S = np.array(secs)  # (5, 4, 3)
        mat = self.spec.get("stack_mat", "plastic")
        t0 = len(m.T)
        self.grid(m, S[:, 0:2], mat, np.array([0.0, 0.3, 1.0]))
        self.register(self.mesh_tris(m, t0))
        self.grid(m, np.stack([S[:, 1], S[:, 2]], 1), mat, np.array([1.0, 0.0, 0.0]))
        self.grid(m, np.stack([S[:, 3], S[:, 0]], 1), mat, np.array([-1.0, 0.0, 0.0]))
        # radio (upper) and climate knobs (lower) on the front
        right = np.array([-1.0, 0.0, 0.0])
        for a, kind in ((0.28, "radio"), (0.6, "climate")):
            k = a * 4
            i0 = int(math.floor(k))
            fr_ = k - i0
            c = (S[i0, 0] + S[i0, 1]) / 2 * (1 - fr_) + (S[i0 + 1, 0] + S[i0 + 1, 1]) / 2 * fr_
            f0 = nrm(np.cross(S[i0 + 1, 0] - S[i0, 0], S[i0, 1] - S[i0, 0]))
            if f0 @ np.array([0.0, 0.3, 1.0]) < 0:
                f0 = -f0
            up = nrm(np.cross(f0, right))
            if up[1] < 0:
                up = -up
            fr = dict(p=c + f0 * 0.001, right=right, up=up, n=f0, s=0.0015)
            if kind == "radio":
                o_in, W = self.ring_frame(m, fr, 0.19, 0.055, 0.004, 0.006, 0.006, "black", "black", depth_in=0.002)
                self.fan(m, np.array([W(q, 0.0025) for q in o_in]), f0, Mat((26, 28, 30), gloss=0.5))
                self.box(m, W((0.0, 0.0), 0.0045), (right, up, f0), (0.06, 0.003, 0.001), "seam")
            else:
                for dx in (-0.065, 0.0, 0.065):
                    self.knob_at(c + right * dx + f0 * 0.001, right, up, f0, 0.016, 0.014, "black")

    def knob_at(self, p0, right, up, n, r, L, mat):
        m = self.mesh
        seg = 12
        ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
        rad = np.cos(ang)[:, None] * right + np.sin(ang)[:, None] * up
        prof = [(r * 1.05, -0.002), (r, L * 0.3), (r * 0.97, L * 0.9), (r * 0.85, L), (r * 0.4, L * 1.04), (0.0, L * 1.05)]
        P = np.array([[p0 + rad[i] * rr + n * dd for rr, dd in prof] for i in range(seg)])
        self.grid(m, P, mat, lambda q: (q - p0) * 0.5 + n * 0.01, closed=True)
        a = p0 + n * (L * 1.06) + up * r * 0.15
        b = p0 + n * (L * 1.06) + up * r * 0.8
        w = right * r * 0.08
        ids = [self.V(m, q, n, Mat((200, 200, 200))) for q in (a - w, b - w, b + w, a + w)]
        m.quad(ids[0], ids[1], ids[2], ids[3], n)

    def build_door_cards(self):
        """Door trim on both sides, from the dash's ends back past the seats: a panel 3.5 cm inside
        the body's wall up to the window line, an armrest and a door pull."""
        if self.single or self.spec.get("doors") is False:
            return
        c3, car, E = self.c3, self.car, self.E
        m = self.mesh
        floor = self.ck.floor_y
        for sgn in (1.0, -1.0):
            x_end = self.stations[0] if sgn > 0 else self.stations[-1]
            yl, zl = self.lip(abs(x_end))
            zs = np.linspace(zl + 0.03, E[2] + 0.38, 8)
            tops = []
            for z in zs:
                belt = E[1] - 0.27
                ys = np.arange(E[1] - 0.6, E[1] + 0.05, 0.02)
                o = np.stack([np.zeros_like(ys), ys, np.full_like(ys, z)], -1)
                t, k = c3.ray_tris(o, np.repeat(np.array([[sgn, 0.0, 0.0]]), len(ys), 0), car.T)
                for j in range(len(ys)):
                    if np.isfinite(t[j]) and (car.glass[k[j]] or car.decal[k[j]]):
                        belt = ys[j] - 0.04
                        break
                tops.append(min(belt, E[1] - 0.22))
            ny = 6
            G = np.zeros((len(zs), ny, 3))
            for i, z in enumerate(zs):
                ys = np.linspace(tops[i], floor + 0.07, ny)
                o = np.stack([np.zeros(ny), ys, np.full(ny, z)], -1)
                t, _ = c3.ray_tris(o, np.repeat(np.array([[sgn, 0.0, 0.0]]), ny, 0), car.T)
                t = np.where(np.isfinite(t), t, 1.1)
                G[i] = np.stack([sgn * (np.minimum(t, 1.4) - 0.035), ys, np.full(ny, z)], -1)
            # smooth the wall offsets along z (low-poly bodies), then keep every edge inside
            G[..., 0] = ndimage.median_filter(G[..., 0], size=(3, 1), mode="nearest")
            anc = G.copy()
            anc[..., 0] = sgn * 0.3
            self.info.setdefault("door_points_pulled_in", 0)
            self.info["door_points_pulled_in"] += pull_in(G, anc, car.T)
            upper = self.spec.get("door_upper", "plastic")
            lower = self.spec.get("door_lower", "leather" if self.spec.get("leather_boxes") else "dark")
            self.grid(m, G[:, :3], upper, np.array([-sgn, 0.0, 0.0]))
            self.grid(m, G[:, 2:], lower, np.array([-sgn, 0.0, 0.0]))
            # armrest
            ya = (G[:, 2, 1].mean() + G[:, 3, 1].mean()) / 2 + 0.02
            for i in range(1, len(zs) - 2):
                z0, z1 = zs[i], zs[i + 1]
                xw = (G[i, 2, 0] + G[i + 1, 2, 0]) / 2
                c = np.array([xw - sgn * 0.03, ya, (z0 + z1) / 2])
                self.box(m, c, (np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0]), np.array([-sgn, 0.0, 0.0])),
                         ((z1 - z0) / 2 + 0.001, 0.022, 0.03), upper)
            # door pull
            c = np.array([G[1, 1, 0] - sgn * 0.012, (G[1, 1, 1] + G[1, 2, 1]) / 2, zs[1] + 0.06])
            self.box(m, c, (np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0]), np.array([-sgn, 0.0, 0.0])),
                     (0.05, 0.012, 0.01), "silver")

    # -- all --------------------------------------------------------------------------------------
    def mirror_into(self, src_start_v, src_start_t, m):
        """Appends a mirrored copy (x -> -x) of the vertices / triangles added since the marks."""
        nv = len(m.P)
        base = nv
        for k in range(src_start_v, nv):
            p = m.P[k].copy()
            p[0] = -p[0]
            q = m.N[k].copy()
            q[0] = -q[0]
            m.vert(p, q, m.C[k], m.UV[k], m.PAT[k], m.TB[k], m.TS[k], m.bake[k], m.G[k], m.A[k])
        for a, b, c in list(m.T[src_start_t:]):
            m.T.append((a - src_start_v + base, c - src_start_v + base, b - src_start_v + base))

    def mark(self, name):
        """Triangle ranges of the static mesh per element (checks attribute shell crossings)."""
        self.ranges.append((name, len(self.mesh.T)))

    def build(self, dial_hd=None):
        sp = self.spec
        self.ranges = []
        self.mark("dash_body")
        self.build_dash_body()
        self.mark("cluster")
        self.build_cluster()
        self.mark("dials")
        self.build_dials(dial_hd)
        self.mark("details")
        for b in sp.get("blocks", []):
            self.build_block(b)
        for pd in sp.get("pods", []):
            self.build_pod(pd)
        for d in sp.get("bolts", []):
            self.build_bolt(*d)
        for L in sp.get("lamps", []):
            self.build_lamp(L)
        for P in sp.get("insets", []):
            self.build_inset(P)
        for k in sp.get("knobs", []):
            self.build_knob(k)
        for h in sp.get("hoses", []):
            self.build_hose(h)
        for v in sp.get("vents", []):
            v0, t0 = len(self.mesh.P), len(self.mesh.T)
            self.build_vent(v)
            if v.get("mirror") and not self.single:
                self.mirror_into(v0, t0, self.mesh)
        self.mark("glovebox")
        self.build_glovebox()
        self.mark("console")
        self.build_console()
        self.mark("doors")
        self.build_door_cards()
        self.mark("end")
        self.info["ranges"] = {self.ranges[i][0]: [self.ranges[i][1], self.ranges[i + 1][1]] for i in range(len(self.ranges) - 1)}
        self.info["tris"] = len(self.mesh.T)
        self.info["glow_tris"] = len(self.glow.T)
        self.info["cover_tris"] = len(self.cover.T)
        self.info["lamp_parts"] = len(self.lamps)
        return self


# ---- per-car layouts (picture pixels; depths in metres) -----------------------------------------
# A gauge dial ("speed", "rpm", "aux") names the measured gauge it sits on (with_gauges); its own
# entries (bezel width, bezel material, tube depth, how proud) are the remaster's design. The dash's
# shape in the picture is measured too (with_shape): the cluster's outline, closure and centre (and,
# with panel_tex=True, the panel's texture box), the lip's skipped columns and the bands' rows; a
# layout gives only each band's material and step, top to bottom. The cluster's depths and profile,
# and where the lip starts to wrap towards the door (wrap_from, picture columns: a modelling choice,
# no feature of the picture marks it), are the remaster's design. The round details (lamps and their
# functions, a small plain dial, knobs, pods, bolts) are measured as well (with_details); the
# rectangular and linear ones (insets and displays, blocks, vents, hoses) are still the tables'.

DASH = {
    # 00: a rounded black pod with a dark grey rim, two dials and a small clock, a lamp strip, a row of
    # gear lamps; tan leather lower dash, eyeball vents at both ends.
    0: dict(
        lip_depth=0.72, lean=0.03, drop=0.52, bulge=0.012, wrap=0.05, wrap_from=110,
        colours={"rim": ((112, 112, 118), 1.0)},
        leather=True,
        bands=[("leather", 0.008)],
        tint=(1.0, 0.72, 0.42), needle=(255, 110, 30),
        cluster=dict(
            depth=0.615, rho=0.011, panel_depth=0.06,
            flare=[0.004, 0.004, 0.0, 0.0, 0.004, 0.004], back=[0.10, 0.12, 0.2, 0.2, 0.12, 0.10],
            rim="rim", shell="plastic", panel="panel", wall="panel"),
        dials=[dict(name="speed", bezel=3, bezel_mat="dark", tube=0.03),
               dict(name="rpm", bezel=3, bezel_mat="dark", tube=0.03)],
        insets=[dict(box=(281, 336, 359, 349), radius=6, frame=2, glow=True, glow_tex="alpha", glow_cut=40)],
        vents=[dict(kind="oval", c=(570, 290), w=104, h=40, frame=6, slats=5, orient="h", proud=0.014),
               dict(kind="oval", c=(4, 276), w=60, h=48, frame=7, slats=4, orient="v", proud=0.014, mirror=True)],
        door_upper="plastic", door_lower="leather",
    ),
    # 01: a wide hooded binnacle in a light grey glossy dash, two silver-ringed dials, two amber lamps
    # above, a row of red lamps below, slatted vents, tan leather.
    1: dict(
        lip_depth=0.72, lean=0.03, drop=0.52, bulge=0.012, wrap=0.04, wrap_from=100,
        plastic_gloss=0.7, plastic_gain=0.8,
        plastic_grain=True,
        colours={"rim": ((48, 48, 51), 1.0), "dark": ((32, 32, 34), 0.35)},
        leather=True,
        bands=[("dark", 0.004), ("leather", 0.008)],
        tint=(1.0, 0.66, 0.30), needle=(255, 120, 30),
        cluster=dict(
            depth=0.62, rho=0.014, panel_depth=0.065,
            flare=[0.012, 0.01, 0.0, 0.0, 0.01, 0.012], back=[0.10, 0.12, 0.22, 0.22, 0.12, 0.10],
            rim="rim", shell="plastic", panel="panel", wall="panel"),
        dials=[dict(name="speed", bezel=3, bezel_mat="silver", tube=0.03),
               dict(name="rpm", bezel=3, bezel_mat="silver", tube=0.03)],
        insets=[dict(box=(0, 350, 122, 361), radius=2, frame=1.5, glow=True, glow_tex="alpha", glow_cut=120),
                dict(box=(553, 350, 640, 361), radius=2, frame=1.5, glow=True, glow_tex="alpha", glow_cut=120)],
        vents=[dict(kind="rect", c=(74, 328), w=88, h=33, frame=4, slats=5, orient="h", proud=0.012, mirror=True),
               dict(kind="rect", c=(10, 328), w=36, h=33, frame=4, slats=5, orient="h", proud=0.012, mirror=True),
               dict(kind="rect", c=(596, 328), w=88, h=33, frame=4, slats=5, orient="h", proud=0.012),
               dict(kind="oval", c=(565, 405), w=52, h=44, frame=6, slats=3, orient="h", proud=0.014),
               dict(kind="oval", c=(632, 405), w=52, h=44, frame=6, slats=3, orient="h", proud=0.014)],
        door_upper="plastic", door_lower="leather",
    ),
    # 02: a burr walnut panel under a glossy brow, two chrome-ringed dials with thick black bezels, a
    # column of lamps; a console tower with red displays, two knobs, an orange switch and a coiled
    # cable.
    2: dict(
        lip_depth=0.72, lean=0.03, drop=0.52, bulge=0.012, wrap=0.04, wrap_from=90, lip_radius=0.035,
        plastic_gloss=0.6,
        colours={"rim": ((52, 52, 56), 1.0)},
        wood=True,
        tint=(1.0, 0.86, 0.62), needle=(255, 120, 40),
        cluster=dict(
            depth=0.64, rho=0.008, panel_depth=0.03, closure_wall=0.08,
            flare=[0.004, 0.006, 0.0, 0.0, 0.004], back=[0.08, 0.12, 0.2, 0.2, 0.08],
            rim="rim", shell="plastic", panel="wood", wall="dark", panel_tex=True),
        dials=[dict(name="speed", bezel=6, bezel_mat="black", tube=0.028),
               dict(name="rpm", bezel=6, bezel_mat="black", tube=0.028)],
        insets=[dict(box=(300, 250, 320, 362), radius=1, frame=1.5, glow=True, glow_tex="alpha", glow_cut=30),
                dict(box=(533, 243, 588, 257), radius=1, frame=1.5, func=(LAMP_ALWAYS, 0), emission=1.6,
                     name="display0"),
                dict(box=(593, 243, 640, 257), radius=1, frame=1.5, func=(LAMP_ALWAYS, 0), emission=1.6,
                     name="display1"),
                dict(box=(533, 261, 588, 276), radius=1, frame=1.5, func=(LAMP_ALWAYS, 0), emission=1.6,
                     name="display2"),
                dict(box=(593, 261, 640, 276), radius=1, frame=1.5, func=(LAMP_ALWAYS, 0), emission=1.6,
                     name="display3"),
                dict(box=(513, 337, 552, 362), radius=2, frame=2, proud=0.008, glow=True),
                dict(box=(485, 380, 625, 400), radius=1, frame=2, func=(LAMP_ALWAYS, 0), emission=1.2,
                     name="radio")],
        blocks=[dict(box=(505, 207, 648, 398), proud=0.03, mat="plastic")],
        hoses=[dict(pts=[(566, 286), (585, 312), (605, 335), (625, 352), (648, 362)], r=7, coil=True, turns=16,
                    wire=0.0035, colours=[(30, 30, 32), (80, 80, 84)], lift=0.012)],
        vents=[dict(kind="oval", c=(8, 312), w=80, h=50, frame=8, slats=4, orient="h", proud=0.016, mirror=True)],
        stack=False, glovebox_t=(0.25, 0.6),
    ),
    # 03: a sweeping hood over the dials (printed on the black panel), a lamp column, two knobs at
    # each end of the hood, a round pod with an orange display, light grey lower dash.
    3: dict(
        lip_depth=0.72, lean=0.03, drop=0.52, bulge=0.012, wrap=0.04, wrap_from=80,
        plastic_gloss=0.55, plastic_gain=1.3,
        colours={"rim": ((60, 60, 63), 1.0), "lightgrey": ((96, 96, 98), 0.45)},
        grains=["lightgrey"],
        bands=[("lightgrey", 0.006)],
        tint=(0.55, 1.0, 0.62), needle=(255, 110, 30),
        cluster=dict(
            depth=0.62, rho=0.016, panel_depth=0.06,
            flare=[0.02, 0.01, 0.0, 0.0, 0.01, 0.02], back=[0.10, 0.14, 0.22, 0.22, 0.14, 0.10],
            rim="rim", shell="plastic", panel="panel", wall="panel"),
        dials=[dict(name="speed", bezel=2, bezel_mat="black", tube=0.03, proud=0.003),
               dict(name="rpm", bezel=2, bezel_mat="black", tube=0.03, proud=0.003)],
        insets=[dict(box=(283, 283, 312, 387), radius=2, frame=1.5, glow=True, glow_tex="alpha", glow_cut=45),
                dict(box=(558, 333, 592, 348), radius=1, frame=1.5, func=(LAMP_ALWAYS, 0), emission=1.4,
                     name="display")],
        vents=[dict(kind="rect", c=(586, 392), w=108, h=22, frame=4, slats=3, orient="h", proud=0.012)],
    ),
    # 04: a big rounded brow over a flat black instrument area, two dials with thick dark bezels and
    # white ticks, a grey window between them, a slatted vent on the right.
    4: dict(
        lip_depth=0.72, lean=0.03, drop=0.52, bulge=0.012, wrap=0.04, wrap_from=80, lip_radius=0.05,
        plastic_gloss=0.9,
        colours={"plastic": ((30, 30, 32), 0.9), "dark": ((22, 22, 24), 0.5)},
        tint=(1.0, 0.42, 0.20), needle=(255, 120, 40),
        cluster=dict(
            depth=0.63, rho=0.03, panel_depth=0.06,
            flare=[0.01, 0.02, 0.03, 0.03, 0.02, 0.01], back=[0.10, 0.16, 0.22, 0.22, 0.16, 0.10],
            rim="plastic", shell="plastic", panel="panel", wall="panel"),
        dials=[dict(name="speed", bezel=8, bezel_mat="dark", tube=0.03, proud=0.012),
               dict(name="rpm", bezel=8, bezel_mat="dark", tube=0.03, proud=0.012)],
        insets=[dict(box=(302, 297, 337, 352), radius=3, frame=2, proud=0.006, glow=True, glow_tex="alpha",
                     glow_cut=20)],
        vents=[dict(kind="rect", c=(625, 335), w=60, h=50, frame=4, slats=4, orient="h", proud=0.012)],
    ),
    # 05: long vertically slatted vents across the top, a hood over two dials and a grey bar, round
    # knobs on a lower left panel, a switch panel and a green display on the right.
    5: dict(
        lip_depth=0.72, lean=0.03, drop=0.52, bulge=0.012, wrap=0.04, wrap_from=80, lip_radius=0.03,
        plastic_gloss=0.55,
        plastic_grain=True,
        colours={"rim": ((52, 52, 55), 1.0), "plastic": ((30, 30, 32), 0.75), "slat": ((78, 78, 82), 0.35),
                 "dark": ((40, 40, 42), 0.35)},
        tint=(0.5, 1.0, 0.56), needle=(255, 110, 30),
        cluster=dict(
            depth=0.63, rho=0.016, panel_depth=0.06,
            flare=[0.01, 0.008, 0.0, 0.0, 0.008, 0.01], back=[0.10, 0.14, 0.2, 0.2, 0.14, 0.10],
            rim="rim", shell="plastic", panel="panel", wall="panel"),
        dials=[dict(name="speed", bezel=2, bezel_mat="black", tube=0.03, proud=0.003),
               dict(name="rpm", bezel=2, bezel_mat="black", tube=0.03, proud=0.003)],
        insets=[dict(box=(310, 293, 330, 385), radius=2, frame=1.5, glow=True, glow_tex="alpha", glow_cut=60),
                dict(box=(492, 314, 575, 368), radius=2, frame=2, glow=True, glow_tex="alpha", glow_cut=150),
                dict(box=(606, 372, 640, 392), radius=1, frame=1.5, func=(LAMP_ALWAYS, 0), emission=1.5,
                     name="display")],
        blocks=[dict(box=(0, 308, 142, 400), proud=0.02, mat="plastic"),
                dict(box=(580, 308, 648, 400), proud=0.02, mat="plastic")],
        vents=[dict(kind="rect", c=(90, 285), w=180, h=34, frame=4, slats=10, orient="v", proud=0.012, mirror=True),
               dict(kind="rect", c=(550, 285), w=180, h=34, frame=4, slats=10, orient="v", proud=0.012)],
    ),
    # 06: a single seater: a cowl over the chrome-ringed speedometer and an auxiliary gauge, a red
    # display, three lamps, braided hoses (blue, orange), switch panels in both lower corners; the
    # canopy struts are the car's body.
    6: dict(
        lip_depth=0.72, lean=0.03, drop=0.50, bulge=0.012, wrap=0.0, half_width=0.62,
        plastic_gloss=0.4,
        colours={"rim": ((50, 50, 54), 1.0), "chrome": ((150, 152, 156), 1.0)},
        tint=(0.55, 0.85, 1.0), needle=(255, 110, 30),
        cluster=dict(
            depth=0.60, rho=0.014, panel_depth=0.06,
            flare=[0.008, 0.006, 0.0, 0.0, 0.006, 0.008], back=[0.10, 0.12, 0.2, 0.2, 0.12, 0.10],
            rim="rim", shell="plastic", panel="panel", wall="panel"),
        dials=[dict(name="speed", bezel=4, bezel_mat="chrome", tube=0.03),
               dict(name="aux", bezel=4, bezel_mat="chrome", tube=0.025)],
        insets=[dict(box=(370, 362, 477, 383), radius=2, frame=2, func=(LAMP_ALWAYS, 0), emission=1.4,
                     name="display"),
                dict(box=(0, 338, 108, 400), radius=3, frame=3, proud=0.01, glow=True, glow_tex="alpha", glow_cut=80),
                dict(box=(530, 338, 640, 400), radius=3, frame=3, proud=0.01, glow=True, glow_tex="alpha",
                     glow_cut=80)],
        blocks=[dict(box=(135, 386, 232, 412), proud=0.015, mat="dark")],
        hoses=[dict(pts=[(152, 282), (112, 288), (82, 306), (76, 332), (95, 352), (110, 372)], r=5, lift=0.012,
                    colours=[(40, 60, 190), (25, 35, 120)]),
               dict(pts=[(152, 296), (126, 302), (102, 322), (106, 346), (117, 366)], r=5, lift=0.012,
                    colours=[(50, 75, 200), (28, 40, 130)]),
               dict(pts=[(488, 282), (528, 292), (558, 312), (574, 334)], r=5, lift=0.012,
                    colours=[(40, 60, 190), (25, 35, 120)]),
               dict(pts=[(518, 352), (528, 322), (553, 300), (584, 294), (602, 306)], r=5, lift=0.016,
                    colours=[(170, 105, 45), (110, 60, 25)]),
               dict(pts=[(538, 362), (553, 332), (574, 316), (600, 310), (616, 322)], r=5, lift=0.016,
                    colours=[(170, 105, 45), (110, 60, 25)])],
        glovebox=False, stack=False, doors=False,
    ),
}


def main():
    r"""python tools\dash3d.py dial-inputs EXTRACT_DIR MAPn OUT_DIR
    Writes the dial crops for the GPU turn's x4 upscale (Upscayl) and their index.json; then
    tools\cockpit3d.py ... --dial-hd UPSCALED_DIR uses the upscaled dials for the faces."""
    import os
    args = sys.argv[1:]
    if len(args) == 4 and args[0] == "dial-inputs":
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import cockpit3d as c3
        index = write_dial_inputs(c3, args[1], args[2], args[3])
        print("%d dial crops in %s" % (len(index), args[3]))
        return 0
    print(main.__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
