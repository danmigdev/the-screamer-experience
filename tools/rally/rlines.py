"""Road surfaces and racing lines of a Screamer Rally track.

The Rally data has ONE opponent spline per track (MAPnOPP.SPL); the original drivers follow it
with lateral offsets. The engine drives one car per racing line, so the exporter derives one
line per car: the opponent spline (heights and bank from the road, export_track.spline_paths)
moved sideways by a fixed offset per car, kept inside the road (the stretch of the track's main
surfaces around the line, measured every metre), and started from a grid behind the spline's
start node (two cars per row, 8 m apart).

Every road piece carries its surface: field 15 of its .MMP instance = the id of a ROAD KINDS row
of MAPnDAT.DTR (tools/rally/rdtr.py), so the surface under any point is known.
"""

import math

import numpy as np

UNITS = 256.0


class Surfaces:
    """Upward-facing triangles of the road pieces (MMP list 0) with their road kind, in metres,
    bucketed on a 4 m grid."""

    CELL = 4.0

    def __init__(self, objects, inst, transform):
        tris, kinds = [], []
        for i in inst:
            if i.raw[1] != 1 or not objects[i.obj].lods[0]:
                continue
            for m in objects[i.obj].lods[0]:
                V = [transform((v[0] + m.position[0], v[1] + m.position[1], v[2] + m.position[2]), i)
                     for v in m.vertices]
                for f in m.faces:
                    P = [V[k] for k in f.indices]
                    for t in range(1, len(P) - 1):
                        tris.append((P[0], P[t], P[t + 1]))
                        kinds.append(i.raw[15])
        T = np.array(tris, np.float64) / UNITS if tris else np.zeros((0, 3, 3))
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]) if len(T) else np.zeros((0, 3))
        ln = np.linalg.norm(n, axis=1) + 1e-12
        keep = np.abs(n[:, 1]) / ln > 0.5
        self.T = T[keep]
        self.kind = np.array(kinds, np.int64)[keep] if len(kinds) else np.zeros(0, np.int64)
        lo = np.floor(self.T[:, :, [0, 2]].min(axis=1) / self.CELL).astype(np.int64)
        hi = np.floor(self.T[:, :, [0, 2]].max(axis=1) / self.CELL).astype(np.int64)
        grid = {}
        for t in range(len(self.T)):
            for gx in range(lo[t, 0], hi[t, 0] + 1):
                for gz in range(lo[t, 1], hi[t, 1] + 1):
                    grid.setdefault((gx, gz), []).append(t)
        self.grid = {k: np.array(v) for k, v in grid.items()}

    def at(self, x, z, yref=None, tol=1.0):
        """(kind, height) of the road surface at (x, z) (nearest to yref), or (None, None)."""
        ids = self.grid.get((int(math.floor(x / self.CELL)), int(math.floor(z / self.CELL))))
        if ids is None:
            return None, None
        P = self.T[ids]
        x0, z0, x1, z1, x2, z2 = P[:, 0, 0], P[:, 0, 2], P[:, 1, 0], P[:, 1, 2], P[:, 2, 0], P[:, 2, 2]
        det = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2)
        ok = np.abs(det) > 1e-12
        det = np.where(ok, det, 1.0)
        l0 = ((z1 - z2) * (x - x2) + (x2 - x1) * (z - z2)) / det
        l1 = ((z2 - z0) * (x - x2) + (x0 - x2) * (z - z2)) / det
        l2 = 1.0 - l0 - l1
        inside = ok & (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not inside.any():
            return None, None
        h = (l0 * P[:, 0, 1] + l1 * P[:, 1, 1] + l2 * P[:, 2, 1])[inside]
        k = self.kind[ids][inside]
        if yref is None:
            j = int(np.argmax(h))
        else:
            j = int(np.argmin(np.abs(h - yref)))
            if abs(h[j] - yref) > tol:
                return None, None
        return int(k[j]), float(h[j])


def frame(P):
    """Forward and right unit vectors (xz) along a closed line; right = up x forward as in
    export_track.spline_paths."""
    d = np.roll(P, -1, axis=0) - np.roll(P, 1, axis=0)
    ln = np.hypot(d[:, 0], d[:, 2]) + 1e-9
    fx, fz = d[:, 0] / ln, d[:, 2] / ln
    return np.stack([fx, fz], 1), np.stack([fz, -fx], 1)


def kinds_along(line, surf):
    """Road kind under every point of a line (None where there is no road piece)."""
    return [surf.at(p[0], p[2], p[1])[0] for p in line]


def extents(line, surf, main_kinds, step=0.3, max_dist=15.0):
    """Distance (m) from each line point to the edge of the main surfaces, left and right."""
    P = line[:, :3]
    _, right = frame(P)
    left_e, right_e = np.zeros(len(P)), np.zeros(len(P))
    for k, p in enumerate(P):
        # The surface under the line itself always counts (a short cobbled start area).
        here = surf.at(p[0], p[2], p[1], tol=0.8)[0]
        allowed = set(main_kinds) | ({here} if here is not None else set())
        for sign, out in ((-1.0, left_e), (1.0, right_e)):
            d, y = 0.0, p[1]
            while d < max_dist:
                q = d + step
                kd, h = surf.at(p[0] + sign * right[k, 0] * q, p[2] + sign * right[k, 1] * q, y, tol=0.8)
                if kd is None or kd not in allowed:
                    break
                d, y = q, h
            out[k] = d
    return left_e, right_e


def _smooth(a, r):
    n = len(a)
    if n == 0 or r <= 0:
        return a.copy()
    k = np.ones(2 * r + 1) / (2 * r + 1)
    return np.convolve(np.concatenate([a[-r:], a, a[:r]]), k, mode="valid")[:n]


def _min_filter(a, r):
    n = len(a)
    out = a.copy()
    for d in range(1, r + 1):
        out = np.minimum(out, np.minimum(np.roll(a, d), np.roll(a, -d)))
    return out


# Racing offsets (m, + = right of the opponent spline) per car; on the grid every car is
# GRID_SIDE to its row's left or right and blends to its racing offset over BLEND metres after
# the start (and back before it, the lines being closed loops).
OFFSETS = (-1.4, 1.4, -0.4, 0.4, -2.2, 2.2, -1.0, 1.0, -1.8, 1.8)
GRID_SIDE = 1.8
BLEND = 150.0


def _smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def car_lines(main, surf, main_kinds, cars=6, grid_gap=8.0, margin=1.25, log=print):
    """One closed line per car (numpy (n, 4): x, y, z, bank), sideways from the main line,
    each starting at its grid slot (rows of two, grid_gap apart, behind the spline's start
    node). Returns (lines, left extents, right extents)."""
    main = np.asarray(main, np.float64)
    P = main[:, :3]
    n = len(P)
    _, right = frame(P)
    left_e, right_e = extents(main, surf, main_kinds)
    # Conservative and smooth room: the narrowest point within +-6 m, then averaged.
    lo = _smooth(_min_filter(left_e, 6), 4)
    ro = _smooth(_min_filter(right_e, 6), 4)
    seg = np.linalg.norm(np.roll(P, -1, axis=0) - P, axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]
    lines = []
    for j in range(cars):
        back = (j // 2) * grid_gap
        start = int(np.searchsorted(cum, (total - back) % total)) % n
        # Arc length of every point measured from this car's start.
        s = (cum[:n] - cum[start]) % total
        grid = GRID_SIDE if j % 2 else -GRID_SIDE
        race = OFFSETS[j % len(OFFSETS)]
        w = np.minimum(_smoothstep(s / BLEND), _smoothstep((total - s) / BLEND))
        want = grid + (race - grid) * w
        lo_lim, hi_lim = -(lo - margin), ro - margin
        o = np.clip(want, lo_lim, hi_lim)
        narrow = lo_lim > hi_lim
        o[narrow] = 0.5 * (ro[narrow] - lo[narrow])
        o = _smooth(o, 15)
        o = np.where(narrow, o, np.clip(o, lo_lim, hi_lim))
        o = _smooth(o, 5)
        q = main.copy()
        q[:, 0] = P[:, 0] + right[:, 0] * o
        q[:, 2] = P[:, 2] + right[:, 1] * o
        ys = []
        for k in range(n):
            _, h = surf.at(q[k, 0], q[k, 2], P[k, 1], tol=0.8)
            ys.append(h if h is not None else P[k, 1])
        q[:, 1] = _smooth(np.array(ys), 3)
        lines.append(np.roll(q, -start, axis=0).astype(np.float32))
    return lines, left_e, right_e
