"""Racing lines for Screamer 2 tracks.

Screamer 2 stores ONE opponents' spline per track (DATA\\MAPn\\MAPnOPP.SPL, Screamer 1's
format) with few nodes (36 over MAP1's 4 km). Read as Screamer 1's quadratic B-spline it cuts
corners: on MAP1 it climbs the grass banks inside the hairpins and crosses a rock cutting
(the original's opponents only aim at it and keep to the road on their own). The engine
follows its lines exactly, so the lines are made from the road itself, as the track builder
makes them (tools/track_builder.py):

1. Centre line: the road centre points of the layout (MMP list 2, a point every ~2.7 m),
   chained from the opponents' start node in driving order (each next point the nearest one
   ahead), resampled every metre and smoothed over +-4 m.
2. Heights: the road pieces (MMP list 0) under the line, nearest to the previous height.
3. Drivable width, every 4 m: walking out from the centre in 0.25 m steps on road pieces of a
   carriageway kind (MAPnDAT.DTR ROAD KINDS without grass, mud, river and cliff / rock
   borders) while the cross slope stays within 10 degrees of the slope at the centre and the
   surface within 0.25 m of the centre's plane (the banks and rising sides of a lane belong to
   the road pieces too: lines on them were tilted toward the outside of the corners), and no
   further than the layout's walls (MMP list 3, the original's collision walls either side of
   the road: scenery banks reach into the road pieces), smoothed with a running minimum. Kinds
   the centre line itself runs on are carriageway even when their name says verge (MAP2's
   road fords its river: kind "Fiume").
4. Minimum-curvature line inside the width less 2.5 m a side (track_builder's solver), ten
   variants (a share of it plus a sideways offset), the grid behind the start node: rows of
   two 8 m apart (columns 1.7..2.5 m off the middle), single file 7 m apart where the road is
   too narrow for two abreast, no slot on a dip, crest or steep grade (MAP2's back rows stood in
   the river ford); each line eased in and out of its slot.
5. Heights and bank under each line: track_builder._heights_and_bank, as for its own lines.
Point 0 of line k is car k's grid slot; car 0 starts on the front row.
"""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import scrspl  # noqa: E402
import scrtrack  # noqa: E402
from track_builder import Builder, _ease, _heights_and_bank  # noqa: E402

UNITS = 256.0
SHARE = [1.0, 0.9, 0.8, 1.0, 0.85, 0.95, 0.75, 0.9, 1.0, 0.8]
SHIFT_M = [0.0, 1.0, -1.0, 1.8, -1.8, 0.6, -0.6, 2.4, -2.4, 0.0]


class RoadSurface:
    """Upward faces of the road pieces (MMP list 0) with their road kind, on a 2D grid."""

    CELL = 4 * UNITS

    def __init__(self, objects, inst, drivable):
        self.grid = {}
        self.drivable = set(drivable)
        for i in inst:
            if i.raw[1] != 1 or not objects[i.obj].lods[0]:
                continue
            kind = i.raw[15]
            for m in objects[i.obj].lods[0]:
                V = [scrtrack.transform((v[0] + m.position[0], v[1] + m.position[1], v[2] + m.position[2]), i)
                     for v in m.vertices]
                for f in m.faces:
                    P = [V[k] for k in f.indices]
                    for t in range(1, len(P) - 1):
                        tri = (P[0], P[t], P[t + 1])
                        ax, ay, az = (tri[1][c] - tri[0][c] for c in range(3))
                        bx, by, bz = (tri[2][c] - tri[0][c] for c in range(3))
                        nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
                        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
                        if ln == 0 or abs(ny) / ln < 0.5:
                            continue
                        xs, zs = [p[0] for p in tri], [p[2] for p in tri]
                        for gx in range(int(min(xs) // self.CELL), int(max(xs) // self.CELL) + 1):
                            for gz in range(int(min(zs) // self.CELL), int(max(zs) // self.CELL) + 1):
                                self.grid.setdefault((gx, gz), []).append((tri, kind))

    def heights(self, x, z, drivable_only=False):
        out = []
        for tri, kind in self.grid.get((int(x // self.CELL), int(z // self.CELL)), ()):
            if drivable_only and kind not in self.drivable:
                continue
            (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = tri
            det = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2)
            if det == 0:
                continue
            l0 = ((z1 - z2) * (x - x2) + (x2 - x1) * (z - z2)) / det
            l1 = ((z2 - z0) * (x - x2) + (x0 - x2) * (z - z2)) / det
            l2 = 1.0 - l0 - l1
            if min(l0, l1, l2) < -1e-4:
                continue
            out.append(l0 * y0 + l1 * y1 + l2 * y2)
        return out

    def near(self, x, z, y, tol, drivable_only=False):
        hs = self.heights(x, z, drivable_only)
        if not hs:
            return None
        h = min(hs, key=lambda v: abs(v - y))
        return h if abs(h - y) <= tol else None


def _closed_resample(P, step):
    seg = np.hypot(*np.diff(np.vstack([P, P[:1]]), axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    L = s[-1]
    t = np.arange(0.0, L - step * 0.5, step)
    return np.stack([np.interp(t, s, np.r_[P[:, 0], P[0, 0]]), np.interp(t, s, np.r_[P[:, 1], P[0, 1]])], 1), L


def _smooth_closed(a, r):
    if r <= 0:
        return a
    k = np.ones(2 * r + 1) / (2 * r + 1)
    if a.ndim == 1:
        return np.convolve(np.r_[a[-r:], a, a[:r]], k, "valid")
    return np.stack([_smooth_closed(a[:, c], r) for c in range(a.shape[1])], 1)


def chain_centre(points, start_xz, start_dir, log=print):
    """Orders the road centre points (units, (n, 2)) into the lap: from the point nearest the
    start, each next one the nearest unvisited point ahead (within 12 m, or 30 m when none)."""
    P = np.asarray(points, np.float64)
    n = len(P)
    cur = int(np.argmin(np.hypot(*(P - start_xz).T)))
    d = np.asarray(start_dir, np.float64)
    d /= np.linalg.norm(d)
    order = [cur]
    used = np.zeros(n, bool)
    used[cur] = True
    while True:
        rel = P - P[cur]
        dist = np.hypot(rel[:, 0], rel[:, 1])
        ahead = (rel @ d) / np.maximum(dist, 1e-9)
        nxt = None
        for reach in (12 * UNITS, 30 * UNITS):
            ok = (~used) & (dist > 1e-6) & (dist < reach) & (ahead > 0.6)
            if ok.any():
                cost = np.where(ok, dist * (2.0 - ahead), np.inf)
                nxt = int(np.argmin(cost))
                break
        if nxt is None:
            break
        step = P[nxt] - P[cur]
        d = 0.5 * d + 0.5 * step / np.linalg.norm(step)
        d /= np.linalg.norm(d)
        used[nxt] = True
        order.append(nxt)
        cur = nxt
        # Back at the start: the loop is closed.
        if len(order) > 20 and np.hypot(*(P[cur] - P[order[0]])) < 12 * UNITS and (P[order[0]] - P[cur]) @ d > 0:
            break
    log("  centre line: %d of %d road centre points chained" % (len(order), n))
    return P[order]


def centre_line(centre_pts, spline, log=print):
    """Dense centre line (x, z units, every metre) and its length, from the start node."""
    nodes = scrspl.linked_order(spline)
    start = np.array([nodes[0].p[0], nodes[0].p[2]], np.float64)
    nxt = np.array([nodes[0].h_out[0], nodes[0].h_out[2]], np.float64)
    pts = np.array([(x, z) for _, x, z in centre_pts], np.float64)
    chain = chain_centre(pts, start, nxt - start, log)
    dense, L = _closed_resample(chain, UNITS)
    dense = _smooth_closed(dense, 4)
    dense, L = _closed_resample(dense, UNITS)
    j = int(np.argmin(np.hypot(*(dense - start).T)))
    dense = np.roll(dense, -j, axis=0)
    return dense[:, 0], dense[:, 1], L


def line_heights(surf, x, z, y0=None):
    ys, prev = [], y0
    for xx, zz in zip(x, z):
        hs = surf.heights(xx, zz)
        if hs:
            y = max(hs) if prev is None else min(hs, key=lambda h: abs(h - prev))
        else:
            y = prev if prev is not None else 0.0
        ys.append(y)
        prev = y
    return np.array(ys)


def road_edges(surf, x, z, y, nx, nz, every=4, reach=20.0, step=0.25, max_dslope=math.tan(math.radians(10)),
               max_dev=0.25):
    """Offsets (units, along the right normal) of the left and right edges of the carriageway:
    the walk stops where the surface leaves the kinds of the carriageway, its cross slope
    differs from the centre's by more than max_dslope, or it lies more than max_dev metres off
    the plane of the road at the centre (the rising sides of sunken lanes, banks, kerbs)."""
    n = len(x)
    lo = np.full(n, np.nan)
    hi = np.full(n, np.nan)
    st = step * UNITS
    for k in range(0, n, every):
        hl = surf.near(x[k] - nx[k] * UNITS, z[k] - nz[k] * UNITS, y[k], 0.6 * UNITS)
        hr = surf.near(x[k] + nx[k] * UNITS, z[k] + nz[k] * UNITS, y[k], 0.6 * UNITS)
        slope0 = (hr - hl) / (2 * UNITS) if hl is not None and hr is not None else 0.0
        for sign, arr in ((-1, lo), (1, hi)):
            prev, last, bad, d = y[k], 0.0, 0, step
            while d <= reach:
                px, pz = x[k] + sign * d * UNITS * nx[k], z[k] + sign * d * UNITS * nz[k]
                h = surf.near(px, pz, prev, 0.5 * UNITS, drivable_only=True)
                if h is None:
                    break
                slope = sign * (h - prev) / st
                dev = h - (y[k] + slope0 * sign * d * UNITS)
                if abs(slope - slope0) > max_dslope or abs(dev) > max_dev * UNITS:
                    bad += 1
                    if bad >= 2:
                        break
                else:
                    bad = 0
                    last = d
                prev = h
                d += step
            arr[k] = sign * last * UNITS
    idx = np.arange(n)
    good = ~np.isnan(lo)
    lo = np.interp(idx, idx[good], lo[good], period=n)
    hi = np.interp(idx, idx[good], hi[good], period=n)
    # Conservative: running extreme over +-6 m (a narrow spot narrows its neighbours), then a
    # mean over +-6 m.
    r = 6
    ext_lo = np.max(np.stack([np.roll(lo, s) for s in range(-r, r + 1)]), axis=0)
    ext_hi = np.min(np.stack([np.roll(hi, s) for s in range(-r, r + 1)]), axis=0)
    return _smooth_closed(ext_lo, r), _smooth_closed(ext_hi, r)


def grid_slots(s, L, lo, hi, lo2, hi2, cars, front_m=4.0, row_m=8.0, gap_m=1.7, single_m=7.0, level=None):
    """(distance along the line, sideways offset) of every car's grid slot (units): rows of two
    (columns at least gap_m either side of the road's middle, at most 2.5 m, kept 2 m inside the
    edges) from front_m behind the start line back, row_m apart; where the road is too narrow
    for two abreast 2 * gap_m apart, single file single_m apart. Where `level` is False (a dip,
    a crest, a steep grade) no slot is placed: the grid goes on behind it."""
    out = []
    at = L - front_m * UNITS
    skipped = 0
    while len(out) < cars:
        sa = at % L
        j = int(np.argmin(np.abs(s - sa)))
        if level is not None and not level[j] and skipped < 400:
            at -= 2.0 * UNITS
            skipped += 1
            continue
        mid = 0.5 * (lo[j] + hi[j])
        col = max(gap_m * UNITS, min(0.25 * (hi[j] - lo[j]), 2.5 * UNITS))
        left, right = max(mid - col, lo2[j]), min(mid + col, hi2[j])
        if right - left >= 2 * gap_m * UNITS:
            out.append((sa, left))
            if len(out) < cars:
                out.append((sa, right))
            at -= row_m * UNITS
        else:
            out.append((sa, float(np.clip(mid, lo2[j], hi2[j]))))
            at -= single_m * UNITS
    return out


def _inside(tri, x, z):
    (x0, _, z0), (x1, _, z1), (x2, _, z2) = tri
    det = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2)
    if det == 0:
        return False
    l0 = ((z1 - z2) * (x - x2) + (x2 - x1) * (z - z2)) / det
    l1 = ((z2 - z0) * (x - x2) + (x0 - x2) * (z - z2)) / det
    return min(l0, l1, 1.0 - l0 - l1) >= -1e-4


def wall_distances(walls, x, z, nx, nz, every=4, reach=20.0):
    """Distances (units) to the nearest wall segment left and right of each line point (reach
    when none): the layout's wall list (MMP list 3: f32 angle, three points; segments p0-p1 and
    p1-p2) bounds the road on both sides, as the original's collision walls."""
    segs = []
    for w in walls:
        _, x0, z0, x1, z1, x2, z2 = w
        for a, b in (((x0, z0), (x1, z1)), ((x1, z1), (x2, z2))):
            if a != b:
                segs.append((a[0], a[1], b[0], b[1]))
    n = len(x)
    R = reach * UNITS
    left = np.full(n, R)
    right = np.full(n, R)
    if not segs:
        return left, right
    S = np.array(segs, np.float64)
    cell = 32 * UNITS
    grid = {}
    for k, (ax, az, bx, bz) in enumerate(S):
        for gx in range(int(min(ax, bx) // cell), int(max(ax, bx) // cell) + 1):
            for gz in range(int(min(az, bz) // cell), int(max(az, bz) // cell) + 1):
                grid.setdefault((gx, gz), []).append(k)
    for k in range(0, n, every):
        ids = set()
        for gx in range(int((x[k] - R) // cell), int((x[k] + R) // cell) + 1):
            for gz in range(int((z[k] - R) // cell), int((z[k] + R) // cell) + 1):
                ids.update(grid.get((gx, gz), ()))
        if not ids:
            continue
        T = S[sorted(ids)]
        ex, ez = T[:, 2] - T[:, 0], T[:, 3] - T[:, 1]
        for sign, arr in ((-1, left), (1, right)):
            dx, dz = sign * nx[k], sign * nz[k]
            den = dx * ez - dz * ex
            ok = np.abs(den) > 1e-9
            den = np.where(ok, den, 1.0)
            wx, wz = T[:, 0] - x[k], T[:, 1] - z[k]
            t = (wx * ez - wz * ex) / den          # along the ray
            u = (wx * dz - wz * dx) / den          # along the segment
            hit = ok & (t > 0) & (t < R) & (u >= 0) & (u <= 1)
            if hit.any():
                arr[k] = float(t[hit].min())
    idx = np.arange(n)
    good = np.zeros(n, bool)
    good[::every] = True
    for arr in (left, right):
        arr[:] = np.interp(idx, idx[good], arr[good], period=n)
    return left, right


def level_ground(y, max_grade=0.08, max_dip=0.15):
    """True where the line (1 m steps, units) is level enough for a grid slot: grade within
    max_grade over +-3 m, no dip or crest deeper than max_dip metres over +-6 m (MAP2's grid ran
    into a river ford 1.6 m deep)."""
    grade = np.abs(np.roll(y, -3) - np.roll(y, 3)) / (6.0 * UNITS)
    dip = np.abs(np.roll(y, -6) + np.roll(y, 6) - 2 * y) / UNITS
    ok = (grade < max_grade) & (dip < max_dip)
    # A slot covers a car: level for +-3 m around it.
    return np.min(np.stack([np.roll(ok, d) for d in range(-3, 4)]), axis=0).astype(bool)


def racing_lines(objects, inst, centre_pts, spline, drivable, road, cars=10, front_m=4.0, row_m=8.0,
                 margin_m=2.5, walls=(), never=(), log=print):
    """[(x, y, z, bank) metres] per car, point 0 = the car's grid slot. `road` is the
    exporter's RoadHeight (for the final heights and bank, as its own lines), `walls` the
    layout's wall list (MMP list 3)."""
    surf = RoadSurface(objects, inst, drivable)
    x, z, L = centre_line(centre_pts, spline, log)
    n = len(x)
    # Kinds the centre line itself runs on (>= 8 m) are carriageway even when their name says
    # verge: MAP2's road fords its river (kind "Fiume").
    on_line = {}
    for xx, zz in zip(x[::2], z[::2]):
        for tri, kind in surf.grid.get((int(xx // surf.CELL), int(zz // surf.CELL)), ()):
            if _inside(tri, xx, zz):
                on_line[kind] = on_line.get(kind, 0) + 2
    extra = {k for k, m in on_line.items() if m >= 8 and k not in surf.drivable and k not in never}
    if extra:
        log("  racing lines: kinds %s under the centre line count as carriageway" % sorted(extra))
        surf.drivable |= extra
    y = line_heights(surf, x, z)
    hx = np.gradient(np.r_[x[-2:], x, x[:2]])[2:-2]
    hz = np.gradient(np.r_[z[-2:], z, z[:2]])[2:-2]
    hn = np.hypot(hx, hz)
    nx, nz = hz / hn, -hx / hn            # right = up x forward (left-handed)
    lo, hi = road_edges(surf, x, z, y, nx, nz)
    if len(walls):
        wl, wr = wall_distances(walls, x, z, nx, nz)
        clipped = int(((-wl > lo + 1.0) | (wr < hi - 1.0)).sum())
        lo, hi = np.maximum(lo, -wl), np.minimum(hi, wr)
        log("  racing lines: walls (MMP list 3) narrow the carriageway at %d of %d points" % (clipped, n))
    width = (hi - lo) / UNITS
    log("  racing lines: centre line %.0f m, carriageway %.1f..%.1f m wide (median %.1f)" % (
        L / UNITS, width.min(), width.max(), float(np.median(width))))
    # Minimum-curvature offsets on a 4 m coarse line, within the edges less the margin.
    c = np.arange(0, n, 4)
    m = margin_m * UNITS
    lo_c, hi_c = lo[c] + m, hi[c] - m
    narrow = lo_c > hi_c
    mid = 0.5 * (lo[c] + hi[c])
    lo_c = np.where(narrow, mid, lo_c)
    hi_c = np.where(narrow, mid, hi_c)
    e_c = Builder.min_curvature(x[c], z[c], nx[c], nz[c], lo_c, hi_c)
    s = np.arange(n, dtype=np.float64) * (L / n)
    e = np.interp(s, np.r_[s[c], L], np.r_[e_c, e_c[0]])
    ramp_out, ramp_in = 160.0 * UNITS, 90.0 * UNITS
    lo2, hi2 = lo + 2.0 * UNITS, hi - 2.0 * UNITS
    lo2, hi2 = np.minimum(lo2, 0.5 * (lo + hi)), np.maximum(hi2, 0.5 * (lo + hi))
    slots = grid_slots(s, L, lo, hi, lo2, hi2, cars, front_m, row_m, level=level_ground(y))
    out = []
    for k in range(cars):
        ek = SHARE[k % 10] * e + SHIFT_M[k % 10] * UNITS
        s_slot, slot = slots[k]
        j = int(np.argmin(np.abs(s - s_slot)))
        fwd = (s - s_slot) % L
        back = (s_slot - s) % L
        w = np.maximum(_ease(1.0 - fwd / ramp_out), _ease(1.0 - back / ramp_in))
        ek = ek + (slot - ek) * w
        ek = np.clip(ek, lo2, hi2)
        px, pz = x + ek * nx, z + ek * nz
        order = (np.arange(n) + j) % n
        out.append(_heights_and_bank(px[order], pz[order], y[order], road))
    return out


def load_opp(path):
    sp = [s for s in scrspl.parse(open(path, "rb").read()) if len(s.points) >= 3]
    if not sp:
        raise ValueError("%s: no spline" % path)
    return sp[0]
