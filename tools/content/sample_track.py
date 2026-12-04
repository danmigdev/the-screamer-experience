"""CC0 sample track "Greenhill Ring", built entirely by code (tools/content/make_samples.py).

A closed loop (centripetal Catmull-Rom through control points, ~1.4 km) with gentle elevation
and banked corners: asphalt road with edge lines, kerbs in the corners, grass verges, concrete
barriers on both sides, rolling terrain, groves of trees (instanced nodes), a grandstand with a
crowd, a start gantry, start line and grid markings. Also writes the racing line (curvature
minimised inside the road, with bank), the start grid (empties grid_01..), the sky panorama in
the engine's layout, and returns the fog / zenith colours for the manifest.

Coordinates are glTF's (metres, +Y up, right-handed). Bank: radians, + = right side of the
road (in the driving direction) lower.
"""

import json
import math
import os

import numpy as np
from PIL import Image, ImageDraw

import procgen as pg
from gltf_io import GltfBuilder

CONTROL = [(0, -20), (0, 60), (4, 130), (26, 195), (80, 236), (160, 232), (218, 186), (232, 112), (205, 62),
           (156, 38), (128, -2), (146, -52), (196, -92), (212, -158), (178, -218), (116, -236), (58, -206),
           (14, -170), (0, -110)]
HALF_WIDTH = 6.0           # asphalt half width (m)
KERB_W = 1.2
BARRIER_IN, BARRIER_OUT, BARRIER_H = 12.6, 13.0, 0.95
VERGE_OUT = 14.6
GRID_SLOTS = 8
UP = np.array([0.0, 1.0, 0.0])


# ---- centre line --------------------------------------------------------------------------

def catmull_rom(pts, per_seg=60, alpha=0.5, closed=True):
    P = np.array(pts, float)
    if closed:
        P = np.vstack((P[-1], P, P[:2]))
    else:
        P = np.vstack((2.0 * P[0] - P[1], P, 2.0 * P[-1] - P[-2]))
    out = []
    for p0, p1, p2, p3 in zip(P[:-3], P[1:-2], P[2:-1], P[3:]):
        t0 = 0.0
        t1 = t0 + np.linalg.norm(p1 - p0) ** alpha
        t2 = t1 + np.linalg.norm(p2 - p1) ** alpha
        t3 = t2 + np.linalg.norm(p3 - p2) ** alpha
        for t in np.linspace(t1, t2, per_seg, endpoint=False):
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            out.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    if not closed:
        out.append(P[-2])
    return np.array(out)


def circular_smooth(v, half):
    ker = np.ones(2 * half + 1) / (2 * half + 1)
    pad = np.concatenate([v[-half:], v, v[:half]])
    return np.convolve(pad, ker, mode="valid")


class Centre:
    """Centre line resampled every `step` metres: pos, tangent d, right r, bank b, s."""

    def __init__(self, step=1.0, control=None, bank_scale=3.0, bank_limit=0.11, closed=True):
        self.closed = closed
        # Control points are (x,z) for the original sample, or (x,y,z) for an authored grade.
        dense = catmull_rom(CONTROL if control is None else control, closed=closed)
        if closed:
            dense = np.vstack([dense, dense[:1]])
        plan = dense[:, [0, -1]]
        seg = np.linalg.norm(np.diff(plan, axis=0), axis=1)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        self.length = cum[-1]
        intervals = int(round(self.length / step))
        n = intervals if closed else intervals + 1
        self.s = np.arange(n) * self.length / intervals
        x = np.interp(self.s, cum, dense[:, 0])
        z = np.interp(self.s, cum, dense[:, -1])
        L = self.length
        if dense.shape[1] == 3:
            y = np.interp(self.s, cum, dense[:, 1])
        else:
            y = (3.0 * np.sin(2 * np.pi * self.s / L + 0.3) + 2.0 * np.sin(4 * np.pi * self.s / L + 1.2)
                 + 1.0 * np.sin(6 * np.pi * self.s / L))
        y -= y[0]
        self.pos = np.stack([x, y, z], axis=1)
        if closed:
            d = np.roll(self.pos, -1, axis=0) - np.roll(self.pos, 1, axis=0)
        else:
            d = np.gradient(self.pos, axis=0)
        d[:, 1] = 0.0
        self.d = d / np.linalg.norm(d, axis=1, keepdims=True)
        self.r = np.stack([-self.d[:, 2], np.zeros(n), self.d[:, 0]], axis=1)  # cross(d, up)
        dn = np.roll(self.d, -1, axis=0)
        k = (self.d[:, 2] * dn[:, 0] - self.d[:, 0] * dn[:, 2]) / (L / intervals)  # + = left turn
        if not closed:
            k[-1] = k[-2]
        self.k = self._smooth(k, int(10 / step), closed)
        self.bank = self._smooth(-np.clip(bank_scale * self.k, -bank_limit, bank_limit), int(15 / step), closed)
        self.n = n

    @staticmethod
    def _smooth(values, half, closed):
        if half == 0:
            return values
        if closed:
            return circular_smooth(values, half)
        return np.convolve(np.pad(values, half, mode="edge"), np.ones(2 * half + 1) / (2 * half + 1), mode="valid")

    def across(self, i):
        b = self.bank[i]
        return self.r[i] * np.cos(b)[..., None] - UP * np.sin(b)[..., None]

    def point(self, i, o):
        """Road surface point at offset o (+ = right) of sample(s) i."""
        return self.pos[i] + self.across(i) * np.asarray(o)[..., None]

    def edge(self, i, side):
        return self.point(i, side * HALF_WIDTH)

    def off_road(self, i, side, o):
        """Point beyond the asphalt (|o| >= half width): flat continuation of the edge, sloping
        down 2% (drainage)."""
        e = self.edge(i, side)
        extra = np.asarray(o) - HALF_WIDTH
        return e + self.r[i] * (side * extra)[..., None] - UP * (0.02 * extra)[..., None]

    def index_at(self, s):
        if not self.closed:
            return int(round(np.clip(s / self.length, 0.0, 1.0) * (self.n - 1)))
        return int(round((s % self.length) / self.length * self.n)) % self.n

    def tile(self, period):
        """v scale so the loop holds a whole number of texture repeats of ~period metres."""
        return round(self.length / period) / self.length


def strip(rows, cols, closed=True):
    """Quad grid triangles over rows x cols vertices (row-major)."""
    T = []
    nr = rows if closed else rows - 1
    for i in range(nr):
        i2 = (i + 1) % rows
        for j in range(cols - 1):
            a, b, c, d = i * cols + j, i2 * cols + j, i2 * cols + j + 1, i * cols + j + 1
            T += [(a, b, c), (a, c, d)]
    return np.array(T)


def closed_rows(c, step):
    """Row sample indices every `step` samples, plus the first again (texture seam)."""
    idx = list(range(0, c.n, step))
    return np.array(idx + [0]), np.array([c.s[i] for i in idx] + [c.length])


# ---- road pieces ----------------------------------------------------------------------------

def road_asphalt(c, acc, mat):
    rows, svals = closed_rows(c, 2)
    offs = np.linspace(-HALF_WIDTH, HALF_WIDTH, 5)
    P = np.concatenate([c.point(np.full(len(offs), i), offs) for i in rows])
    UV = np.array([((o + HALF_WIDTH) / (2 * HALF_WIDTH), s * c.tile(12.0)) for s in svals for o in offs])
    acc.add(mat, P, pg.orient(P, strip(len(rows), len(offs), closed=False), up_hint), None, UV)


def kerb_ranges(c):
    mask = np.abs(c.k) > 1.0 / 150.0
    grow = int(8)
    mask = np.convolve(np.concatenate([mask[-grow:], mask, mask[:grow]]).astype(float), np.ones(2 * grow + 1),
                       mode="valid") > 0
    ranges, i = [], 0
    while i < c.n:
        if mask[i]:
            j = i
            while j < c.n and mask[j]:
                j += 1
            if j - i > 20:
                ranges.append((i, j))
            i = j
        else:
            i += 1
    return ranges


VERGE_OFFS = [HALF_WIDTH, HALF_WIDTH + 2.0, BARRIER_IN, VERGE_OUT]
VERGE_DROP = [0.01, 0.03, 0.12, 0.16]


def verge_point(c, i, side, o):
    """Ground beyond the asphalt: flat continuation of the road edge, dropping slowly."""
    return c.edge(i, side) + c.r[i] * (side * (o - HALF_WIDTH)) - UP * np.interp(o, VERGE_OFFS, VERGE_DROP)


def up_hint(cen):
    return np.tile(UP, (len(cen), 1))


def road_kerbs(c, acc, mat):
    profile = [(0.0, 0.012), (0.5 * KERB_W, 0.05), (KERB_W, 0.02)]
    for a, b in kerb_ranges(c):
        idx = np.arange(a, b + 1) % c.n
        for side in (1, -1):
            P = np.array([c.edge(i, side) + c.r[i] * (side * o) + UP * h for i in idx for o, h in profile])
            UV = np.array([(o / KERB_W, c.s[i] / 4.0) for i in idx for o, _ in profile])
            T = pg.orient(P, strip(len(idx), len(profile), closed=False), up_hint)
            acc.add(mat, P, T, None, UV)


def verges(c, acc, mat):
    rows = np.arange(0, c.n, 2)
    for side in (1, -1):
        top = np.array([verge_point(c, i, side, o) for i in rows for o in VERGE_OFFS])
        acc.add(mat, top, pg.orient(top, strip(len(rows), len(VERGE_OFFS)), up_hint), None, top[:, [0, 2]] / 6.0)
        # Skirt from the outer edge down into the terrain (no gap at any terrain height).
        skirt = np.array([q for i in rows for q in (verge_point(c, i, side, VERGE_OUT),
                                                    verge_point(c, i, side, VERGE_OUT) - UP * 1.8)])
        out = np.array([c.r[i] * side for i in rows])
        T = pg.orient(skirt, strip(len(rows), 2), lambda cen: out[np.minimum(np.arange(len(cen)) // 2, len(rows) - 1)])
        acc.add(mat, skirt, T, None, skirt[:, [0, 2]] / 6.0 + skirt[:, [1, 1]] / 6.0)


def barriers(c, acc, mat):
    rows, svals = closed_rows(c, 2)
    vt = c.tile(4.0)
    n = len(rows)
    for side in (1, -1):
        base_in = np.array([verge_point(c, i, side, BARRIER_IN) for i in rows])
        base_out = np.array([verge_point(c, i, side, BARRIER_OUT) - UP * 0.01 for i in rows])
        out = np.array([c.r[i] * side for i in rows])
        top_y = np.maximum(base_in[:, 1], base_out[:, 1]) + BARRIER_H
        top_in, top_out = base_in.copy(), base_out.copy()
        top_in[:, 1] = top_y
        top_out[:, 1] = top_y
        for a, bb, normal, v0, v1 in ((base_in, top_in, -out, 1.0, 0.0), (top_in, top_out, None, 0.03, 0.0),
                                      (top_out, base_out, out, 0.0, 1.0)):
            P = np.concatenate([np.stack([a[k], bb[k]]) for k in range(n)])
            UV = np.concatenate([[(svals[k] * vt, v0), (svals[k] * vt, v1)] for k in range(n)])
            if normal is None:
                hint = up_hint
            else:
                hint = (lambda cen, nr=normal: nr[np.minimum(np.arange(len(cen)) // 2, n - 2)])
            acc.add(mat, P, pg.orient(P, strip(n, 2, closed=False), hint), None, UV)


# ---- terrain ------------------------------------------------------------------------------

def hills(x, z):
    h = (7.0 * np.sin(x / 97.0 + 0.4) * np.cos(z / 131.0 - 0.2) + 4.0 * np.sin((x - z) / 71.0)
         + 2.5 * np.cos((x + 2 * z) / 43.0))
    r2 = (x - 115.0) ** 2 + z ** 2
    return h + np.minimum(0.00003 * r2, 70.0) - 2.0


class Ground:
    """Terrain height: hills far away, the road's level near it (hidden under the verges)."""

    def __init__(self, c, flat_zones):
        sel = np.arange(0, c.n, 2)
        self.pts = c.pos[sel]
        self.c, self.sel = c, sel
        self.zones = flat_zones  # (xmin, xmax, zmin, zmax, y)

    def height(self, x, z):
        x = np.atleast_1d(np.asarray(x, float))
        z = np.atleast_1d(np.asarray(z, float))
        out = np.empty(len(x))
        for a in range(0, len(x), 4096):
            xs, zs = x[a:a + 4096], z[a:a + 4096]
            dx = xs[:, None] - self.pts[None, :, 0]
            dz = zs[:, None] - self.pts[None, :, 2]
            d2 = dx * dx + dz * dz
            k = np.argmin(d2, axis=1)
            d = np.sqrt(d2[np.arange(len(xs)), k])
            i = self.sel[k]
            side = np.sign(dx[np.arange(len(xs)), k] * self.c.r[i, 0] + dz[np.arange(len(xs)), k] * self.c.r[i, 2])
            edge_y = self.c.pos[i, 1] - side * HALF_WIDTH * np.sin(self.c.bank[i]) - 0.2
            far = hills(xs, zs)
            t = pg.smoothstep(15.0, 80.0, d)
            h = edge_y * (1 - t) + far * t
            h = np.where(d < 15.0, self.c.pos[i, 1] - 2.5, h)
            for x0, x1, z0, z1, y in self.zones:
                dd = np.maximum(np.maximum(x0 - xs, xs - x1), np.maximum(z0 - zs, zs - z1))
                tz = pg.smoothstep(2.0, 40.0, dd)
                h = np.where(dd < 40.0, y * (1 - tz) + h * tz, h)
            # The flat zone (grandstand, start area) is level while the start straight runs downhill:
            # its terrain lay 0.2-0.35 m over the asphalt beyond the grid (the tyres, which stand on
            # the top layer, climbed it; the body check failed there, integration round 4). Near
            # the road the terrain stays under it.
            h = np.where(d < 15.0, np.minimum(h, self.c.pos[i, 1] - 0.3), h)
            out[a:a + 4096] = h
        return out


def terrain(ground, acc, mat):
    xs = np.concatenate([[-2600, -1800, -1200, -800], np.arange(-560, 800.1, 12.5), [1100, 1500, 2100, 2900]])
    zs = np.concatenate([[-2700, -1900, -1300, -900], np.arange(-600, 600.1, 12.5), [900, 1300, 1900, 2700]])
    X, Z = np.meshgrid(xs, zs)
    H = ground.height(X.ravel(), Z.ravel())
    P = np.stack([X.ravel(), H, Z.ravel()], axis=1)
    rows, cols = len(zs), len(xs)
    T = strip(rows, cols, closed=False)
    T = pg.orient(P, T, lambda cen: np.tile(UP, (len(cen), 1)))
    # Large-scale colour variation (vertex colours) hides the grass tiling at a distance.
    v = np.sin(P[:, 0] / 53.0) * np.cos(P[:, 2] / 67.0) * 0.5 + np.sin((P[:, 0] + P[:, 2]) / 31.0) * 0.25
    t = np.clip(0.5 + 0.5 * v, 0, 1)
    col = np.stack([0.80 + 0.22 * t, 0.90 + 0.10 * t, 0.70 + 0.12 * t, np.ones_like(t)], axis=1)
    lin = np.concatenate([pg.srgb_to_linear(col[:, :3]), col[:, 3:]], axis=1)
    acc.add(mat, P, T, None, P[:, [0, 2]] / 6.0, lin)


# ---- props --------------------------------------------------------------------------------

def tree_prototypes(mats):
    """Three low-poly tree meshes (MeshAcc) standing at the origin."""
    protos = {}
    # Conifer: trunk + three stacked cones.
    a = pg.MeshAcc()
    for P, T, UV in pg.cylinder(0.22, -0.3, 2.2, 6, cap_top=False):
        a.add(mats["bark"], P, T, None, UV * np.array([2, 2]))
    for r, y0, h in ((2.3, 1.4, 3.6), (1.8, 3.2, 3.2), (1.2, 5.0, 2.8)):
        for P, T, UV in pg.cone(r, y0, h, 9):
            a.add(mats["conifer"], P, T, None, UV * np.array([1.5, 1.5]))
    protos["conifer"] = a
    # Tall conifer.
    b = pg.MeshAcc()
    for P, T, UV in pg.cylinder(0.25, -0.3, 3.0, 6, cap_top=False):
        b.add(mats["bark"], P, T, None, UV * np.array([2, 3]))
    for r, y0, h in ((2.0, 2.0, 3.4), (1.6, 4.0, 3.2), (1.15, 6.0, 3.0), (0.7, 7.8, 2.4)):
        for P, T, UV in pg.cone(r, y0, h, 9):
            b.add(mats["conifer"], P, T, None, UV * np.array([1.5, 1.5]))
    protos["conifer_tall"] = b
    # Broadleaf: trunk + lumpy foliage blobs.
    c = pg.MeshAcc()
    for P, T, UV in pg.cylinder(0.3, -0.3, 3.2, 7, cap_top=False):
        c.add(mats["bark"], P, T, None, UV * np.array([2, 2]))
    rng = np.random.default_rng(5)
    SP, ST = pg.icosphere(1)
    for cx, cy, cz, r in ((0.0, 4.6, 0.0, 2.6), (1.3, 4.0, 0.6, 1.7), (-1.1, 4.2, -0.8, 1.8), (0.2, 5.8, 0.3, 1.6)):
        bump = 1.0 + 0.16 * rng.standard_normal(len(SP))
        P = SP * (r * bump)[:, None] * np.array([1.0, 0.85, 1.0]) + np.array([cx, cy, cz])
        Q, TQ, NQ = pg.flat(P, ST)
        UV = np.stack([np.arctan2(Q[:, 2] - cz, Q[:, 0] - cx) / np.pi * 1.5, Q[:, 1] / 2.0], axis=1)
        c.add(mats["broadleaf"], Q, TQ, NQ, UV)
    protos["broadleaf"] = c
    return protos


def grandstand(acc, mats, base_y, x_front, z0, z1):
    """Raked stand facing +X, its front edge at x_front (negative side of the track)."""
    depth, height = 9.0, 5.0
    xb = x_front - depth
    # Plinth down into the ground.
    P, T, N, UV = pg.box(((x_front + xb) / 2, base_y - 1.5, (z0 + z1) / 2), (depth, 3.2, z1 - z0))
    acc.add(mats["concrete"], P, T, N, UV * np.array([depth / 3, 1]))
    # Crowd rake: one slanted surface, rows of spectators along it.
    y0, y1 = base_y + 1.2, base_y + 1.2 + height
    P = np.array([(x_front, y0, z0), (x_front, y0, z1), (xb + 0.6, y1, z1), (xb + 0.6, y1, z0)])
    rake = math.hypot(depth - 0.6, height)
    UV = np.array([(0, rake / 1.4), ((z1 - z0) / 6.0, rake / 1.4), ((z1 - z0) / 6.0, 0), (0, 0)])
    T = pg.orient(P, np.array([(0, 1, 2), (0, 2, 3)]), lambda c: np.tile([0.7, 0.7, 0], (len(c), 1)))
    acc.add(mats["crowd"], P, T, None, UV)
    # Front wall, back wall, side walls.
    for center, size in (((x_front - 0.15, base_y + 0.6, (z0 + z1) / 2), (0.3, 1.2, z1 - z0)),
                         ((xb + 0.3, base_y + (height + 2.6) / 2, (z0 + z1) / 2), (0.6, height + 2.6, z1 - z0)),
                         (((x_front + xb) / 2, base_y + (height + 1.2) / 2, z0 - 0.15), (depth, height + 1.2, 0.3)),
                         (((x_front + xb) / 2, base_y + (height + 1.2) / 2, z1 + 0.15), (depth, height + 1.2, 0.3))):
        P, T, N, UV = pg.box(center, size)
        acc.add(mats["concrete"], P, T, N, UV * np.array([max(size[2], size[0]) / 4, size[1] / 4]))
    # Roof on columns.
    roof_y = base_y + height + 4.2
    P, T, N, UV = pg.box(((x_front + xb) / 2 + 0.8, roof_y, (z0 + z1) / 2), (depth + 2.2, 0.25, z1 - z0 + 1.0))
    acc.add(mats["roof"], P, T, N)
    for z in np.linspace(z0 + 1, z1 - 1, 7):
        P, T, N, UV = pg.box((x_front + 0.4, (base_y + 1.2 + roof_y) / 2, z), (0.25, roof_y - base_y - 1.2, 0.25))
        acc.add(mats["steel"], P, T, N)


def gantry(c, acc, mats):
    i = 0
    y = c.pos[i, 1]
    for side in (1, -1):
        p = c.off_road(i, side, HALF_WIDTH + 3.5)
        P, T, N, UV = pg.box((p[0], y + 3.0, p[2]), (0.7, 7.0, 0.7))
        acc.add(mats["steel"], P, T, N)
    left, right = c.off_road(i, -1, HALF_WIDTH + 3.5), c.off_road(i, 1, HALF_WIDTH + 3.5)
    span = np.linalg.norm(right - left) + 0.7
    mid = (left + right) / 2
    yaw = math.atan2(c.d[i, 0], c.d[i, 2])
    P, T, N, _ = pg.box((mid[0], y + 6.4, mid[2]), (span, 1.6, 0.6), yaw=yaw)
    # Banner: the two large faces get the whole texture, the rest a corner of it.
    UV = np.zeros((len(P), 2))
    big = np.abs(N @ c.d[i]) > 0.9
    rel = P - np.array([mid[0], y + 6.4, mid[2]])
    across = rel @ c.r[i] / span + 0.5
    UV[:, 0] = np.where(N @ c.d[i] > 0, 1.0 - across, across)
    UV[:, 1] = 0.5 - rel[:, 1] / 1.6
    UV[~big] = (0.02, 0.5)
    acc.add(mats["banner"], P, T, N, UV)


def decals(c, acc, mats, slots):
    # Start line: chequered strip across the road at s = 0.
    lift = UP * 0.025
    i0 = 0
    P, UV = [], []
    for ds, v in ((-0.6, 1.0), (0.6, 0.0)):
        p0 = c.point(i0, -HALF_WIDTH) + c.d[i0] * ds + lift
        p1 = c.point(i0, HALF_WIDTH) + c.d[i0] * ds + lift
        P += [p0, p1]
        UV += [(0.0, v), (1.0, v)]
    P = np.array(P)
    T = pg.orient(P, np.array([(0, 1, 3), (0, 3, 2)]), lambda cen: np.tile(UP, (len(cen), 1)))
    acc.add(mats["chequer"], P, T, None, np.array(UV))
    # Grid boxes: a bar in front of each slot and short side bars.
    for pos, i, o in slots:
        d, a = c.d[i], c.across(i)
        front = pos + d * 2.6 + lift
        for centre, half_a, half_d in ((front, 1.2, 0.12), (front - d * 0.8 + a * 1.08, 0.12, 0.8),
                                       (front - d * 0.8 - a * 1.08, 0.12, 0.8)):
            P = np.array([centre - a * half_a - d * half_d, centre + a * half_a - d * half_d,
                          centre + a * half_a + d * half_d, centre - a * half_a + d * half_d])
            T = pg.orient(P, np.array([(0, 1, 2), (0, 2, 3)]), lambda cen: np.tile(UP, (len(cen), 1)))
            acc.add(mats["white"], P, T)


# ---- racing line, grid ---------------------------------------------------------------------

def racing_line(c, margin=1.6, iters=6000):
    """Offsets o (+ = right) minimising curvature, |o| <= half width - margin."""
    sel = np.arange(0, c.n, 4)
    base = c.pos[sel][:, [0, 2]]
    rr = c.r[sel][:, [0, 2]]
    cb = np.cos(c.bank[sel])
    o = np.zeros(len(sel))
    lim = HALF_WIDTH - margin
    for _ in range(iters):
        p = base + rr * (o * cb)[:, None]
        lap = (np.roll(p, 1, axis=0) + np.roll(p, -1, axis=0)) / 2 - p
        o = np.clip(o + 0.6 * np.einsum("ij,ij->i", lap, rr) / cb, -lim, lim)
    s_sel = c.s[sel]
    full = np.interp(c.s, np.concatenate([s_sel, [c.length]]), np.concatenate([o, o[:1]]))
    return circular_smooth(full, 6)


def grid_slots(c):
    slots = []
    for k in range(GRID_SLOTS):
        s = -(14.0 + 8.0 * k)
        i = c.index_at(s)
        o = 3.0 if k % 2 == 0 else -3.0
        slots.append((c.point(i, o), i, o))
    return slots


# ---- textures -----------------------------------------------------------------------------

def textures():
    rng = np.random.default_rng(1995)
    tex = {}
    # Asphalt (u across the 12 m road, v along 12 m): grain, aggregate, tyre-worn bands,
    # white edge lines.
    n = 512
    g = 0.6 * pg.fbm(n, n, 48, 4, rng) + 0.4 * pg.fbm(n, n, 6, 3, rng)
    speck = rng.random((n, n))
    col = pg.tint(g, (46, 47, 50), (96, 96, 98))
    col[speck > 0.985] *= 1.45
    col[speck < 0.012] *= 0.6
    u = (np.arange(n) + 0.5) / n
    wear = 1.0 - 0.10 * (np.exp(-((u - 0.33) / 0.06) ** 2) + np.exp(-((u - 0.67) / 0.06) ** 2))
    col *= wear[None, :, None]
    lines = ((u > 0.012) & (u < 0.03)) | ((u > 0.97) & (u < 0.988))
    col[:, lines] = col[:, lines] * 0.25 + np.array([0.86, 0.86, 0.84]) * 0.75
    tex["asphalt"] = (pg.to_image(col), "JPEG")
    # Grass.
    n = 256
    g = 0.5 * pg.fbm(n, n, 32, 4, rng) + 0.5 * pg.fbm(n, n, 4, 3, rng)
    blades = pg.fbm(n, n, 64, 2, rng, aspect=0.25)
    col = pg.tint(np.clip(0.65 * g + 0.35 * blades, 0, 1), (52, 86, 34), (122, 158, 70))
    tex["grass"] = (pg.to_image(col), "JPEG")
    # Kerb: red half / white half along v, rounded shading across u.
    w, h = 64, 128
    v = (np.arange(h) + 0.5) / h
    uu = (np.arange(w) + 0.5) / w
    col = np.where((v < 0.5)[:, None, None], np.array([0.80, 0.12, 0.12]), np.array([0.93, 0.93, 0.90]))
    col = col * np.ones((h, w, 3)) * (0.85 + 0.15 * np.sin(np.pi * uu))[None, :, None]
    tex["kerb"] = (pg.to_image(col), "PNG")
    # Barrier: concrete with a red / white band on top (blocks of 1 m), joints every 4 m.
    w, h = 256, 128
    g = pg.fbm(w, h, 16, 4, rng, aspect=0.5)
    col = pg.tint(g, (138, 138, 134), (182, 181, 176))
    uu = (np.arange(w) + 0.5) / w
    vv = (np.arange(h) + 0.5) / h
    band = vv < 0.38
    red = (np.floor(uu * 4) % 2 == 0)
    col[np.ix_(band, red)] = np.array([0.78, 0.12, 0.10]) * (0.9 + 0.1 * g[np.ix_(band, red)])[..., None]
    col[np.ix_(band, ~red)] = np.array([0.92, 0.92, 0.89]) * (0.92 + 0.08 * g[np.ix_(band, ~red)])[..., None]
    col *= (1.0 - 0.35 * pg.smoothstep(0.75, 1.0, vv))[:, None, None]
    col[:, (uu < 0.006) | (uu > 0.994)] *= 0.5
    tex["barrier"] = (pg.to_image(col), "PNG")
    # Concrete.
    g = pg.fbm(256, 256, 12, 5, rng)
    tex["concrete"] = (pg.to_image(pg.tint(g, (128, 126, 120), (176, 173, 166))), "JPEG")
    # Crowd: rows of spectators (u along 6 m, v = one row of seats).
    w, h = 512, 128
    im = Image.new("RGB", (w, h), (52, 56, 66))
    d = ImageDraw.Draw(im)
    for row in range(2):
        y = row * h / 2
        d.rectangle([0, y + h / 2 - 8, w, y + h / 2 - 2], fill=(34, 36, 44))
        for k in range(16):
            x = (k + 0.5) * w / 16 + rng.uniform(-5, 5)
            if rng.random() < 0.12:
                continue
            shirt = tuple(int(c) for c in rng.choice([(200, 40, 40), (40, 80, 180), (230, 200, 40), (240, 240, 235),
                                                       (40, 140, 70), (30, 30, 34), (240, 120, 30), (120, 60, 160)]))
            skin = tuple(int(c) for c in rng.choice([(236, 196, 160), (198, 150, 110), (140, 96, 64), (90, 60, 40)]))
            hair = tuple(int(c) for c in rng.choice([(40, 30, 20), (90, 60, 30), (200, 170, 100), (20, 20, 20)]))
            d.ellipse([x - 12, y + 24, x + 12, y + 59], fill=shirt)
            d.ellipse([x - 7.5, y + 8, x + 7.5, y + 25], fill=skin)
            d.chord([x - 7.5, y + 7, x + 7.5, y + 21], 180, 360, fill=hair)
    tex["crowd"] = (im, "PNG")
    # Banner: chequered ends, coloured centre with an abstract emblem.
    w, h = 512, 128
    im = Image.new("RGB", (w, h), (24, 60, 140))
    d = ImageDraw.Draw(im)
    for x in range(0, 96, 16):
        for y in range(0, h, 16):
            if (x // 16 + y // 16) % 2 == 0:
                d.rectangle([x, y, x + 15, y + 15], fill=(240, 240, 240))
                d.rectangle([w - 1 - x - 15, y, w - 1 - x, y + 15], fill=(240, 240, 240))
            else:
                d.rectangle([x, y, x + 15, y + 15], fill=(16, 16, 16))
                d.rectangle([w - 1 - x - 15, y, w - 1 - x, y + 15], fill=(16, 16, 16))
    d.rectangle([96, 18, w - 97, 26], fill=(240, 200, 30))
    d.rectangle([96, h - 27, w - 97, h - 19], fill=(240, 200, 30))
    cx = w // 2
    d.ellipse([cx - 34, 30, cx + 34, 98], fill=(240, 240, 240))
    d.polygon([(cx - 22, 82), (cx + 2, 40), (cx + 10, 40), (cx - 10, 82)], fill=(200, 30, 30))
    d.polygon([(cx - 2, 82), (cx + 22, 40), (cx + 30, 40), (cx + 6, 82)], fill=(24, 60, 140))
    for k, x in enumerate(range(120, cx - 50, 26)):
        d.polygon([(x, 98), (x + 14, 30), (x + 22, 30), (x + 8, 98)], fill=(240, 240, 240))
        d.polygon([(w - x, 98), (w - x - 14, 30), (w - x - 22, 30), (w - x - 8, 98)], fill=(240, 240, 240))
    tex["banner"] = (im, "PNG")
    # Chequer (start line): 16 x 2 squares (stretched over the 12 m x 1.2 m strip).
    im = Image.new("RGB", (256, 256), (245, 245, 245))
    d = ImageDraw.Draw(im)
    for x in range(16):
        for y in range(2):
            if (x + y) % 2:
                d.rectangle([x * 16, y * 128, x * 16 + 15, y * 128 + 127], fill=(18, 18, 18))
    tex["chequer"] = (im, "PNG")
    # Foliage and bark.
    g = 0.55 * pg.fbm(128, 128, 16, 4, rng) + 0.45 * pg.fbm(128, 128, 32, 2, rng, aspect=2.0)
    tex["conifer"] = (pg.to_image(pg.tint(g, (18, 52, 30), (66, 112, 58))), "JPEG")
    g = pg.fbm(128, 128, 12, 5, rng)
    tex["broadleaf"] = (pg.to_image(pg.tint(np.clip(g * 1.3 - 0.15, 0, 1), (46, 86, 28), (128, 168, 62))), "JPEG")
    g = 0.5 * pg.fbm(64, 128, 24, 3, rng, aspect=0.25) + 0.5 * pg.fbm(64, 128, 4, 2, rng)
    tex["bark"] = (pg.to_image(pg.tint(g, (52, 38, 28), (112, 88, 64))), "JPEG")
    return tex


def sky_panorama(seed=3):
    """512x256 panorama in the engine layout: wraps twice around the horizon (512 px = 180
    degrees, seamless), horizon at row 236, top row 35 degrees above it."""
    rng = np.random.default_rng(seed)
    w, h = 512, 256
    rows = np.arange(h)
    elev = (236.0 - rows) / 236.0  # 1 = 35 degrees
    zenith = np.array([62, 118, 196]) / 255.0
    haze = np.array([196, 212, 226]) / 255.0
    t = np.clip(elev, 0, 1) ** 0.55
    sky = haze[None, :] * (1 - t[:, None]) + zenith[None, :] * t[:, None]
    img = np.repeat(sky[:, None, :], w, axis=1)
    # Clouds: periodic fBm, flattened towards the horizon.
    cl = 0.6 * pg.fbm(w, h, 6, 5, rng, aspect=1.2) + 0.4 * pg.fbm(w, h, 14, 3, rng, aspect=1.5)
    dens = pg.smoothstep(0.52, 0.72, cl) * pg.smoothstep(0.0, 0.25, elev)[:, None] * \
        (1 - 0.5 * pg.smoothstep(0.7, 1.0, elev))[:, None]
    shade = 0.82 + 0.18 * pg.smoothstep(0.5, 0.8, cl)
    cloud = np.stack([shade, shade, shade * 1.01], axis=2)
    img = img * (1 - dens[:, :, None] * 0.9) + cloud * dens[:, :, None] * 0.9
    # Mountain ridges (far, bluish; near, green), periodic in x.
    x = np.arange(w)

    def ridge(cells, amp, base, seed2):
        r = np.random.default_rng(seed2)
        prof = 0.0
        a = 1.0
        for o in range(5):
            k = cells * 2 ** o
            g = r.random(k)
            fx = x * k / w
            i0 = np.floor(fx).astype(int)
            tt = fx - i0
            tt = tt * tt * (3 - 2 * tt)
            prof = prof + a * (g[i0 % k] * (1 - tt) + g[(i0 + 1) % k] * tt)
            a *= 0.5
        prof /= 1.9375
        return base + amp * prof
    far = ridge(3, 26, 4, 21)
    near = ridge(5, 12, 1, 22)
    for y in range(h):
        ht = 236 - y
        m_far = ht < far
        m_near = ht < near
        fade = np.clip(ht / 30.0, 0, 1)
        far_col = np.array([128, 150, 178]) / 255.0 * (0.85 + 0.15 * fade) * 0.55 + haze * 0.45
        near_col = np.array([78, 108, 84]) / 255.0 * 0.6 + haze * 0.4
        img[y, m_far] = far_col
        img[y, m_near] = near_col
    ground = np.array([92, 112, 86]) / 255.0 * 0.55 + haze * 0.45
    img[237:] = ground
    im = pg.to_image(img)
    top = np.asarray(im, float)[:16].reshape(-1, 3).mean(axis=0) / 255.0
    fog = np.asarray(im, float)[200:210].reshape(-1, 3).mean(axis=0) / 255.0
    return im, [round(float(v), 3) for v in fog], [round(float(v), 3) for v in top]


# ---- assembly -------------------------------------------------------------------------------

def build(pack_dir):
    """Writes models/track.gltf (+ .bin, textures/), lines/racing_line.json and sky/panorama.png
    under pack_dir. Returns facts for the manifest and the report."""
    rng = np.random.default_rng(42)
    c = Centre(1.0)
    b = GltfBuilder()
    tex = textures()
    timg = {}
    for name, (im, fmt) in tex.items():
        ext = ".jpg" if fmt == "JPEG" else ".png"
        timg[name] = b.add_image(pg.encode(im, fmt), "image/jpeg" if fmt == "JPEG" else "image/png", name,
                                 uri="textures/" + name + ext)
    white = (1, 1, 1, 1)
    mats = {
        "asphalt": b.add_material("asphalt", white, timg["asphalt"], roughness=0.85),
        "kerb": b.add_material("kerb", white, timg["kerb"], roughness=0.6),
        "verge": b.add_material("grass_verge", white, timg["grass"], roughness=0.95),
        "terrain": b.add_material("grass_terrain", white, timg["grass"], roughness=0.95),
        "barrier": b.add_material("barrier", white, timg["barrier"], roughness=0.8),
        "concrete": b.add_material("concrete", white, timg["concrete"], roughness=0.9),
        "crowd": b.add_material("crowd", white, timg["crowd"], roughness=0.9),
        "banner": b.add_material("banner", white, timg["banner"], roughness=0.6),
        "chequer": b.add_material("start_line", white, timg["chequer"], roughness=0.7),
        "white": b.add_material("road_paint", pg.factor((236, 236, 232)), roughness=0.7),
        "roof": b.add_material("roof_metal", pg.factor((176, 182, 190)), roughness=0.4, metallic=0.5),
        "steel": b.add_material("steel", pg.factor((70, 74, 80)), roughness=0.5, metallic=0.6),
        "bark": b.add_material("bark", white, timg["bark"], roughness=0.9),
        "conifer": b.add_material("foliage_conifer", white, timg["conifer"], roughness=0.9),
        "broadleaf": b.add_material("foliage_broadleaf", white, timg["broadleaf"], roughness=0.9),
    }

    line_o = racing_line(c)
    slots = grid_slots(c)

    def node_from(name, acc, colors=False):
        m = b.add_mesh(name, acc.to_primitives(with_colors=colors))
        return b.add_node(name, m), acc.triangle_count()

    tris = 0
    a = pg.MeshAcc()
    road_asphalt(c, a, mats["asphalt"])
    tris += node_from("road_asphalt", a)[1]
    a = pg.MeshAcc()
    road_kerbs(c, a, mats["kerb"])
    tris += node_from("road_kerbs", a)[1]
    a = pg.MeshAcc()
    verges(c, a, mats["verge"])
    tris += node_from("verges", a)[1]
    a = pg.MeshAcc()
    barriers(c, a, mats["barrier"])
    tris += node_from("barriers", a)[1]
    a = pg.MeshAcc()
    decals(c, a, mats, slots)
    tris += node_from("road_markings", a)[1]
    a = pg.MeshAcc()
    gantry(c, a, mats)
    tris += node_from("start_gantry", a)[1]

    # Grandstand on the outside of the start straight (the right side, -X there).
    base_y = float(c.pos[0, 1]) - 0.1
    stand_front = c.off_road(0, 1, VERGE_OUT + 2.5)[0]
    zone = (stand_front - 16.0, stand_front + 1.0, -58.0, 18.0, base_y - 0.3)
    a = pg.MeshAcc()
    grandstand(a, mats, base_y, stand_front, -55.0, 15.0)
    tris += node_from("grandstand", a)[1]

    ground = Ground(c, [zone])
    a = pg.MeshAcc()
    terrain(ground, a, mats["terrain"])
    tris += node_from("terrain", a, colors=True)[1]

    # Trees: three prototypes instanced by nodes (turned and scaled), in groves.
    protos = tree_prototypes(mats)
    proto_mesh = {k: b.add_mesh("tree_" + k, v.to_primitives()) for k, v in protos.items()}
    grove = pg.value_noise(256, 256, 7, 7, np.random.default_rng(9))
    placed = 0
    trees = []
    attempts = 0
    while placed < 420 and attempts < 20000:
        attempts += 1
        x, z = rng.uniform(-420, 640), rng.uniform(-460, 470)
        gx, gz = int((x + 420) / 1060 * 255), int((z + 460) / 930 * 255)
        if rng.random() > pg.smoothstep(0.35, 0.65, grove[gz, gx]) * 0.9 + 0.04:
            continue
        d = np.min(np.hypot(c.pos[::3, 0] - x, c.pos[::3, 2] - z))
        if d < 27.0:
            continue
        if zone[0] - 8 < x < zone[1] + 8 and zone[2] - 8 < z < zone[3] + 8:
            continue
        if any(math.hypot(x - tx, z - tz) < 4.5 for tx, tz in trees[-60:]):
            continue
        y = float(ground.height([x], [z])[0])
        kind = rng.choice(["conifer", "conifer", "conifer_tall", "broadleaf", "broadleaf"])
        b.add_node("tree_%s_%03d" % (kind, placed), proto_mesh[kind], translation=(x, y, z),
                   rotation=pg.quat_y(rng.uniform(0, 2 * math.pi)), scale=[rng.uniform(0.8, 1.35)] * 3)
        trees.append((x, z))
        tris += protos[kind].triangle_count()
        placed += 1

    # Start grid empties (position only: the heading follows the racing line).
    for k, (p, i, o) in enumerate(slots):
        b.add_node("grid_%02d" % (k + 1), translation=tuple(p))
    # Racing line also as a line node (reference for editors; the manifest uses the JSON).
    rl = np.array([c.point(i, line_o[i]) for i in range(c.n)])
    b.add_node("racing_line", b.add_line_mesh("racing_line", rl[::2], loop=True))

    os.makedirs(os.path.join(pack_dir, "models"), exist_ok=True)
    b.write_gltf(os.path.join(pack_dir, "models", "track.gltf"))

    os.makedirs(os.path.join(pack_dir, "lines"), exist_ok=True)
    pts = [[round(float(p[0]), 3), round(float(p[1]), 3), round(float(p[2]), 3), round(float(c.bank[i]), 4)]
           for i, p in enumerate(rl)]
    with open(os.path.join(pack_dir, "lines", "racing_line.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"closed": True, "interpolation": "linear", "columns": ["x", "y", "z", "bank"],
                   "points": pts}, f, separators=(",", ":"))
        f.write("\n")

    os.makedirs(os.path.join(pack_dir, "sky"), exist_ok=True)
    sky, fog, top = sky_panorama()
    sky.save(os.path.join(pack_dir, "sky", "panorama.png"), optimize=True)

    radius = 1.0 / max(np.abs(c.k).max(), 1e-6)
    gaps = []
    for i in range(0, c.n, 5):
        d = np.hypot(c.pos[:, 0] - c.pos[i, 0], c.pos[:, 2] - c.pos[i, 2])
        far = np.abs(((np.arange(c.n) - i + c.n // 2) % c.n) - c.n // 2) > 80
        gaps.append(d[far].min())
    return {"length": c.length, "triangles": tris, "trees": placed, "min_radius": radius,
            "closest_approach": float(min(gaps)), "fog": fog, "sky_top": top,
            "max_bank_deg": math.degrees(float(np.abs(c.bank).max())),
            "height_range": (float(c.pos[:, 1].min()), float(c.pos[:, 1].max()))}
