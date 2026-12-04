"""Placement of kit elements on a leg: elements (prototype variants with LODs and footprints),
scatter layers by distance band, clusters (villages, groves, compounds), lines along the road
(fences, walls, power lines), landmarks at viewpoints, far features; budget accounting.

Bands (distance from the road edge): near < 40 m (full models), mid 40-120 m (lighter
models), far > 120 m (impostors / low models). The dressing is baked geometry, so the band
decides the LOD once, by distance from the road.
"""

import math

import numpy as np

from .geom import Batch, Proto

BANDS = (("near", 0.0, 40.0), ("mid", 40.0, 120.0), ("far", 120.0, 1e9))
# Every object keeps this much ground between the drivable edge (racing-line spread + margins)
# and its footprint: room for a car (half width ~1.5 m) running ~3 m off its line. Grass cards
# too: the collision world tests the opaque share per triangle, and the lower triangle of a tuft
# card (the dense base) is over 50 %: it is a wall.
SOLID_CLEARANCE = 4.5


def band_of(d):
    for name, a, b in BANDS:
        if a <= d < b:
            return name
    return "far"


class Element:
    """One kind of object of a kit with `variants` parametric variants.
    build(seed) -> {'near': Proto, 'mid': Proto?, 'far': Proto?} (missing LODs fall back to the
    next finer one). radius: footprint radius (m) for spacing and clearance; max_slope (deg),
    max_step (m over the footprint); face_road: the front (-z) turns to the road; sink: metres
    below the ground at the base (rocks, mounds); tints: vertex-colour multipliers picked per
    placement (tintable materials only)."""

    def __init__(self, name, build, variants=4, category="prop", radius=2.0, max_slope=25.0, max_step=None,
                 face_road=False, yaw_jitter=math.pi, scale=(0.9, 1.1), tints=None, sink=0.05, landmark=False,
                 tag=None, d_min=3.0, classes=(1, 2, 3, 5), mirror=True, base="max", lateral=None):
        self.name, self.build, self.variants, self.category = name, build, variants, category
        self.radius, self.max_slope = radius, max_slope
        self.max_step = max_step if max_step is not None else (radius * 0.45 if category == "building" else None)
        self.face_road, self.yaw_jitter, self.scale = face_road, yaw_jitter, scale
        self.tints, self.sink, self.landmark, self.tag = tints, sink, landmark, tag or name
        self.d_min, self.classes, self.mirror, self.base = d_min, classes, mirror, base
        self.lateral = lateral  # solid half-extent across the road (default: the radius)
        self._cache = {}

    def protos(self, v):
        v = v % max(1, self.variants)
        if v not in self._cache:
            lods = self.build(v)
            if isinstance(lods, Proto):
                lods = {"near": lods}
            near = lods.get("near")
            lods.setdefault("mid", near)
            lods.setdefault("far", lods["mid"])
            self._cache[v] = lods
        return self._cache[v]

    def proto(self, v, band):
        return self.protos(v)[band]


class Placer:
    """Places elements on a terrain.Grid into one Batch, keeps the object list and the
    triangle budget."""

    def __init__(self, grid, rng, budget=220000, log=print):
        self.g = grid
        self.rng = rng
        self.batch = Batch()
        self.objects = []
        self.budget = budget
        self.used = {}
        self.log = log
        self.landmarks = []
        self.bands = BANDS
        self.density = 1.0
        self.cat_budget = {}
        self.avoid = set()
        self.max_landmarks = None     # landmarks per leg (None: no limit)
        self.allow_repeat = False     # place avoided landmarks again (off: a run never repeats one)
        self.prefer = []              # landmark tags wanted first (an allotment for this leg)

    def band_of(self, d):
        for name, a, b in self.bands:
            if a <= d < b:
                return name
        return "far"

    def tris(self):
        return self.batch.nt

    def room(self, cat_budget, cat):
        return self.used.get(cat, 0) < cat_budget and self.batch.nt < self.budget

    def place(self, el, x, z, variant=None, yaw=None, scale=None, band=None, tint=None, reserve=True, y=None,
              sy=None, cat_budget=None):
        """Places one element at (x, z); returns the triangle count (0 if refused)."""
        g = self.g
        rng = self.rng
        if el.landmark and not self.landmark_ok(el):
            return 0
        if variant is None:
            variant = int(rng.integers(0, max(1, el.variants)))
        if scale is None:
            scale = float(rng.uniform(*el.scale))
        d = float(g.sample(g.d_edge, np.array([x]), np.array([z]), 1e9)[0])
        lat = el.lateral if el.lateral is not None else el.radius
        if d - lat * scale < SOLID_CLEARANCE:
            return 0
        if band is None:
            band = self.band_of(d)
        pr = el.proto(variant, band)
        if cat_budget is not None and self.used.get(el.category, 0) + pr.tris() > cat_budget:
            return 0
        if self.batch.nt + pr.tris() > self.budget:
            return 0
        if yaw is None:
            if el.face_road:
                (dx, dz), _ = g.road_dir(x, z)
                yaw = math.atan2(dx, -dz) + rng.uniform(-1, 1) * el.yaw_jitter
            else:
                yaw = rng.uniform(0, 2 * math.pi)
        r = el.radius * scale
        if y is None:
            lo, hi, c = g.footprint_heights(x, z, r * 0.8)
            y = {"max": hi, "min": lo, "centre": c}[el.base] - el.sink * scale
        if tint is None and el.tints:
            t = el.tints[int(rng.integers(0, len(el.tints)))]
            tint = np.asarray(t, float) * rng.uniform(0.94, 1.04)
        mirror = bool(el.mirror and rng.random() < 0.5)
        n = self.batch.add(pr, (x, y, z), yaw, scale, tint, category=el.category, band=band, sy=sy, mirror=mirror)
        group = len(self.batch.groups) - 1
        self.used[el.category] = self.used.get(el.category, 0) + n
        if reserve:
            g.reserve(x, z, r)
        self.objects.append({"element": el.name, "variant": variant, "pos": (float(x), float(y), float(z)),
                             "yaw": float(yaw), "scale": float(scale), "band": band, "tris": n,
                             "category": el.category, "landmark": el.landmark, "tag": el.tag, "group": group})
        if el.landmark and el.tag not in self.landmarks:
            self.landmarks.append(el.tag)
        comps = getattr(el, "companions", None)
        if comps is not None:
            c, s_ = math.cos(yaw), math.sin(yaw)
            for cel, dx, dz, sc in comps(variant, rng):
                dx, dz = dx * scale, dz * scale
                n += self.place(cel, x + dx * c - dz * s_, z + dx * s_ + dz * c, scale=sc * float(rng.uniform(0.95, 1.05)),
                                reserve=False)
        return n

    def landmark_ok(self, el):
        """A landmark may go on this leg: not used by the previous legs (unless repeats are
        allowed), not on this leg yet, and the leg's quota not reached."""
        if el.tag in self.landmarks:
            return False
        if el.tag in self.avoid and not self.allow_repeat:
            return False
        if self.max_landmarks is not None and len(self.landmarks) >= self.max_landmarks:
            return False
        return True

    # -- layers ----------------------------------------------------------------------------
    def scatter(self, choices, band=(3.0, 40.0), density=1.0, cat_budget=None, noise=None, reserve=True,
                spacing_mul=1.0, max_count=100000, lod=None, along_mask=None):
        """Scatters weighted elements [(Element, weight)] in the band of distances from the road
        edge, `density` objects per hectare (jittered lattice), optionally patchy (noise =
        (scale m, threshold 0..1)). Returns the number placed."""
        g = self.g
        rng = self.rng
        els = [e for e, _ in choices]
        w = np.array([w for _, w in choices], float)
        w /= w.sum()
        step = 100.0 / math.sqrt(max(density * self.density, 1e-6))
        # candidate lattice over the cells of the band
        m = (g.d_edge >= band[0]) & (g.d_edge < band[1]) & g.in_section(g.s_at)
        ii, jj = np.nonzero(m)
        if not len(ii):
            return 0
        x, z = g.xz(ii, jj)
        # snap to a jittered lattice: keep one cell per lattice square
        # one random band cell per lattice square (the square's other cells are not candidates),
        # jittered inside its cell: points stay in the band however narrow it is
        kx = np.floor((x - g.x0) / step).astype(np.int64)
        kz = np.floor((z - g.z0) / step).astype(np.int64)
        perm = rng.permutation(len(x))
        key = (kx * 1000003 + kz)[perm]
        _, first = np.unique(key, return_index=True)
        first = perm[first]
        cx = x[first] + rng.uniform(-0.5, 0.5, len(first)) * g.res
        cz = z[first] + rng.uniform(-0.5, 0.5, len(first)) * g.res
        if step < 2 * g.res:
            # dense layers (grass): several points per cell
            reps = int(min(16, (2 * g.res / step) ** 2))
            cx = np.repeat(cx, reps) + rng.uniform(-0.5, 0.5, len(cx) * reps) * g.res
            cz = np.repeat(cz, reps) + rng.uniform(-0.5, 0.5, len(cz) * reps) * g.res
        if noise is not None:
            from . import noise as nz
            scale, thr = noise
            f = _value_noise(cx, cz, scale, int(rng.integers(0, 1 << 30)))
            keep = f > thr
            cx, cz = cx[keep], cz[keep]
        if along_mask is not None:
            keep = along_mask(cx, cz)
            cx, cz = cx[keep], cz[keep]
        order = rng.permutation(len(cx))
        cx, cz = cx[order], cz[order]
        pick = rng.choice(len(els), size=len(cx), p=w)
        placed = 0
        for el_i in range(len(els)):
            el = els[el_i]
            sel = pick == el_i
            if not sel.any():
                continue
            xs, zs = cx[sel], cz[sel]
            ok = g.free(xs, zs, el.radius * spacing_mul, d_min=max(el.d_min, band[0]), d_max=band[1],
                        max_slope=el.max_slope, classes=el.classes, max_step=el.max_step)
            for x, z in zip(xs[ok], zs[ok]):
                if placed >= max_count:
                    break
                if reserve and not g.free(np.array([x]), np.array([z]), el.radius, d_min=el.d_min,
                                          max_slope=el.max_slope, classes=el.classes, max_step=el.max_step)[0]:
                    continue
                n = self.place(el, x, z, reserve=reserve, cat_budget=cat_budget,
                               band=lod if lod else None)
                if n == 0 and (cat_budget is not None and self.used.get(el.category, 0) >= cat_budget * 0.98):
                    break
                placed += n > 0
        return placed

    def cluster(self, centre, choices, count, radius, face=None, cat_budget=None, ring=False, min_gap=1.0,
                tries=40):
        """A group of objects around a centre (village compound, grove, hamlet): positions
        sampled in a disc (or a ring), each must be free; face='centre' turns fronts inwards,
        'road' to the road."""
        g = self.g
        rng = self.rng
        cx, cz = centre
        els = [e for e, _ in choices]
        w = np.array([w for _, w in choices], float)
        w /= w.sum()
        placed = 0
        for k in range(count):
            el = els[int(rng.choice(len(els), p=w))]
            for _ in range(tries):
                if ring:
                    a = rng.uniform(0, 2 * math.pi)
                    r = radius * rng.uniform(0.75, 1.0)
                else:
                    a = rng.uniform(0, 2 * math.pi)
                    r = radius * math.sqrt(rng.uniform(0, 1))
                x, z = cx + r * math.cos(a), cz + r * math.sin(a)
                if not g.free(np.array([x]), np.array([z]), el.radius + min_gap, d_min=el.d_min,
                              max_slope=el.max_slope, classes=el.classes, max_step=el.max_step)[0]:
                    continue
                yaw = None
                if face == "road":
                    (dx, dz), _ = g.road_dir(x, z)
                    yaw = math.atan2(dx, -dz) + rng.uniform(-0.3, 0.3)
                if face == "centre":
                    dx, dz = cx - x, cz - z
                    yaw = math.atan2(dx, -dz) + rng.uniform(-0.25, 0.25)
                n = self.place(el, x, z, yaw=yaw, cat_budget=cat_budget)
                placed += n > 0
                break
        return placed

    def line(self, el, offset, s_range=None, spacing=None, side=1, cat_budget=None, jitter=0.0, follow=True):
        """Objects along the road at a lateral offset from the edge (posts, poles, walls in
        segments): returns positions used."""
        g = self.g
        leg = g.leg
        c = leg.centres[0]
        w = leg.widths[0]
        s0, s1 = s_range if s_range else (0.0, leg.s[-1])
        if leg.section is not None:
            s0, s1 = max(s0, leg.section[0]), min(s1, leg.section[1])
        spacing = spacing or el.radius * 2.2
        out = []
        s = s0
        while s < s1:
            x = np.interp(s, leg.s, c[:, 0])
            z = np.interp(s, leg.s, c[:, 2])
            x2 = np.interp(s + 2, leg.s, c[:, 0])
            z2 = np.interp(s + 2, leg.s, c[:, 2])
            d = np.array([x2 - x, z2 - z])
            d /= np.linalg.norm(d) + 1e-9
            n = np.array([d[1], -d[0]]) * side
            hw = np.interp(s, leg.s, w) / 2
            o = hw + offset + self.rng.uniform(-jitter, jitter)
            px, pz = x + n[0] * o, z + n[1] * o
            ok = g.free(np.array([px]), np.array([pz]), el.radius, d_min=offset * 0.6, max_slope=el.max_slope,
                        classes=el.classes, max_step=el.max_step)[0]
            if ok:
                yaw = math.atan2(d[1], d[0]) if follow else None  # local x along the road
                if self.place(el, px, pz, yaw=yaw, cat_budget=cat_budget):
                    out.append((px, pz, s))
            s += spacing
        return out

    def along(self, offset, side=1, spacing=40.0, s_range=None, radius=1.0, max_slope=35.0, branch=0, jitter=0.0,
              d_min=None, min_run=2):
        """Runs of free points along the road at `offset` m beyond the edge (power lines,
        walls, fences built as one mesh): [[(x, y, z), ...], ...]."""
        g = self.g
        leg = g.leg
        c = leg.centres[branch]
        w = leg.widths[branch]
        sv = leg.s if branch == 0 else np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))])
        s0, s1 = s_range if s_range else (0.0, sv[-1])
        if leg.section is not None and branch == 0:
            s0, s1 = max(s0, leg.section[0]), min(s1, leg.section[1])
        runs, cur = [], []
        s = s0
        while s < s1:
            x = np.interp(s, sv, c[:, 0])
            z = np.interp(s, sv, c[:, 2])
            x2 = np.interp(min(s + 2, sv[-1]), sv, c[:, 0])
            z2 = np.interp(min(s + 2, sv[-1]), sv, c[:, 2])
            d = np.array([x2 - x, z2 - z])
            d /= np.linalg.norm(d) + 1e-9
            n = np.array([d[1], -d[0]]) * side
            hw = np.interp(s, sv, w) / 2
            o = hw + offset + self.rng.uniform(-jitter, jitter)
            px, pz = x + n[0] * o, z + n[1] * o
            dm = d_min if d_min is not None else max(0.8, offset - radius - 2.0)
            ok = g.free(np.array([px]), np.array([pz]), radius, d_min=dm, max_slope=max_slope)[0]
            if ok:
                cur.append((float(px), float(g.h(np.array([px]), np.array([pz]))[0]), float(pz)))
            elif len(cur) >= min_run:
                runs.append(cur)
                cur = []
            else:
                cur = []
            s += spacing
        if len(cur) >= min_run:
            runs.append(cur)
        return runs

    def add_mesh(self, mesh, category, band="near", reserve_pts=None, radius=1.0):
        from .geom import Proto
        pr = Proto.from_mesh(mesh)
        n = self.batch.add(pr, (0, 0, 0), 0.0, 1.0, None, category=category, band=band)
        self.used[category] = self.used.get(category, 0) + n
        for p in reserve_pts or ():
            self.g.reserve(p[0], p[2], radius)
        return n

    def landmark(self, el, spots, variant=None):
        """Places a landmark at the first free viewpoint; returns the spot used (None when the
        landmark is already on this leg: the schedule placed it)."""
        if el.landmark and el.tag in self.landmarks:
            return None
        for x, z, score, s, *_ in spots:
            if self.g.free(np.array([x]), np.array([z]), el.radius, d_min=el.d_min, max_slope=el.max_slope + 5,
                           classes=el.classes, max_step=None)[0]:
                if self.place(el, x, z, variant=variant):
                    return (x, z, score, s)
        return None

    # -- budget report ---------------------------------------------------------------------
    def drop_near_lines(self, lines, safe=6.5, below=0.6, above=2.6):
        """Drops every placed group with a triangle within `safe` metres (plan) of a racing line
        point at the height a car occupies there: what the AI cars can reach (base runs: up to
        ~4 m off their line, plus half a car) stays empty, so driving is unchanged. Returns
        the arrays without those groups and the number of groups dropped."""
        from scipy.spatial import cKDTree
        a = self.batch.arrays()
        T = a["T"]
        if not len(T):
            return a, 0
        L = np.concatenate([np.asarray(l, float)[:, :3] for l in lines])
        tree = cKDTree(L[:, [0, 2]])
        P = a["P"][T].astype(float)
        bad = np.zeros(len(T), bool)
        for c in range(3):
            d, k = tree.query(P[:, c][:, [0, 2]], distance_upper_bound=safe)
            hit = np.isfinite(d)
            dy = np.where(hit, P[:, c, 1] - L[np.minimum(k, len(L) - 1), 1], 1e9)
            bad |= hit & (dy > -below) & (dy < above)
        cen = P.mean(1)
        d, k = tree.query(cen[:, [0, 2]], distance_upper_bound=safe)
        hit = np.isfinite(d)
        dy = np.where(hit, cen[:, 1] - L[np.minimum(k, len(L) - 1), 1], 1e9)
        bad |= hit & (dy > -below) & (dy < above)
        drop = set()
        for gi, (cat, band, t0, n) in enumerate(self.batch.groups):
            if n and bad[t0:t0 + n].any():
                drop.add(gi)
        if not drop:
            return a, 0
        keep = np.ones(len(T), bool)
        for gi in drop:
            _, _, t0, n = self.batch.groups[gi]
            keep[t0:t0 + n] = False
        a["T"] = T[keep]
        self.batch.groups = [g if i not in drop else (g[0], g[1], g[2], 0) for i, g in enumerate(self.batch.groups)]
        self.batch.nt = int(keep.sum())
        self.objects = [o for o in self.objects if o.get("group") not in drop]
        self.landmarks = [t for t in self.landmarks if any(o["tag"] == t and o["landmark"] for o in self.objects)]
        return a, len(drop)

    def report(self):
        by_cat, by_band = {}, {}
        for cat, band, _, n in self.batch.groups:
            by_cat[cat] = by_cat.get(cat, 0) + n
            by_band[band] = by_band.get(band, 0) + n
        return {"total": self.batch.nt, "limit": self.budget, "by_category": by_cat, "by_band": by_band,
                "objects": len(self.objects)}


def _value_noise(x, z, scale, seed):
    """Smooth value noise in 0..1 at world positions (patches of vegetation, fields)."""
    r = np.random.default_rng(seed)
    perm = r.permutation(4096)
    gx, gz = np.asarray(x) / scale, np.asarray(z) / scale
    ix, iz = np.floor(gx).astype(np.int64), np.floor(gz).astype(np.int64)
    fx, fz = gx - ix, gz - iz

    def h(a, b):
        return perm[(perm[(a * 7) % 4096] + b * 13) % 4096] / 4095.0
    sx, sz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz)
    v00, v10, v01, v11 = h(ix, iz), h(ix + 1, iz), h(ix, iz + 1), h(ix + 1, iz + 1)
    a = v00 + (v10 - v00) * sx
    b = v01 + (v11 - v01) * sx
    v = a + (b - a) * sz
    # second octave
    gx2, gz2 = gx * 2.3 + 17.1, gz * 2.3 + 5.3
    ix, iz = np.floor(gx2).astype(np.int64), np.floor(gz2).astype(np.int64)
    fx, fz = gx2 - ix, gz2 - iz
    sx, sz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz)
    v00, v10, v01, v11 = h(ix, iz), h(ix + 1, iz), h(ix, iz + 1), h(ix + 1, iz + 1)
    a = v00 + (v10 - v00) * sx
    b = v01 + (v11 - v01) * sx
    v2 = a + (b - a) * sz
    return 0.7 * v + 0.3 * v2


value_noise = _value_noise
