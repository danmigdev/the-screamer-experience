r"""Street lamps and floodlights for the city sections of the tracks (procedural, original geometry).

Exporter hook (tools/export_track.py, after the tunnel fixtures and the crowd, before
resolve_coplanar): add_street_lamps() finds the city sections of the track from its own
geometry, places lamps along both sides of the road, floodlight masts at the start / finish and
around the stands, appends their geometry to the track part (exporter vertex format, metres)
and writes every light into <track>_lights.bin together with the tunnel fixtures (SCFX v1,
records of 96 bytes: the 80 bytes of tools/props3d.py write_lights plus kind, cone, range, gain).

    tools\.venv\Scripts\python tools\export_track.py work\extract MAP1 AUTO00 work\MAP1.scrm
        [--no-street-lamps]

1. Racing-line corridor. The drivable width at each station of a reference line is the spread
   of all racing lines across it plus LINE_MARGIN (the scenery kits' rule: the lines keep about
   2.5 m inside the surface). Every lamp part at car height keeps CLEARANCE beyond that edge
   and LINE_SAFE (plan) from every racing-line point in the generic export.
   For S1, use the visible edge of the road and the classic collision walls instead.
   The player can leave the asphalt and knock down street lamps on the shoulder.
2. City sections. Per station and side: the wall area of buildings (upright faces of facade,
   brick, concrete and wood materials, classes of tools/hd_materials.py) within BUILD_BAND
   metres of the drivable edge, rising at least 4 m above the road, plus raised pavements
   (kerbed walkways beside the road). Stations above the threshold, closed over gaps and
   opened against short runs, are the city; up to OUTSKIRTS metres around them the outskirts.
   The start / finish (point 0 of the closed lines, the end of a finish leg) and the stands
   (crowd strips and terraces with their roofs, walls and fences, original_objects) get
   floodlights.
3. Placement. Every SPACING metres per side (staggered), the post stands on the real surface
   beside the road (pavement or verge, within the height of the road), CLEARANCE beyond the
   edge; the spot slides along and outwards until the post, arm and head are clear of every
   existing triangle and nothing hangs over it. Where a facade rises at the edge and no post
   fits (old town), a wall lantern hangs on the facade instead. Original lamp posts (crossed
   cards that props3d builds as lamp posts) keep their stretch: none is added within DUP_REACH
   of one.
4. Styles: modern city (tall octagonal post, single or double curved arm, sodium or LED head),
   old town (cast-iron post with a lantern, wall lanterns on brackets), highway / outskirts
   (tall post with a long arm, slim head), floodlight masts (lattice-like mast, frame of four
   floods). Three levels of detail, chosen once per placement by its distance to the nearest
   racing line (the track is one draw). Structure faces are flat colours with baked shading
   (pattern 0); lenses are pattern 7 without texture, texSize 0x6 = unlit | switched (flag bits
   1 and 2), vertex colour = the lit colour: lit by the city lamps' switch on an engine with the
   lens hook (Scene.hlsl PackShade, g_miscLook.w; feat/lighting-tuning's contract), always lit
   on an engine without it (bit 1).
5. Lights. One SCFX record per lamp head: origin 2 cm below the lens, spot axis down (tilted
   towards the road by the arm), lens normal / axis / half size, lens colour, group = one id
   per street (section and side), throw = distance to the surface it lights; kind 1 street
   lamp, 2 wall lantern, 3 floodlight; cone (outer half angle, degrees), range (m) and gain
   for the engine (ScreamerScene::LoadFixtureLights). Floodlight masts at the stands carry two
   records (the crowd and the road in front of it), at the start / finish one (the road).

Nothing derived from the game data is stored: the geometry is generated at export time.
"""

import math
import os
import struct

import numpy as np

# ---------------------------------------------------------------------------------------------
# Constants (metres)

LINE_MARGIN = 2.6       # drivable edge: racing-line spread + this (tools/scenery_kits: _lines_width)
CLEARANCE = 4.5         # lamp posts keep this much ground beyond the drivable edge
LINE_SAFE = 6.5         # ... and this far (plan) from every racing-line point at car height
SHOULDER_SAFE = 2.0    # S1 street posts leave this clearance to the AI lines for a passing car
CAR_LOW, CAR_HIGH = -0.6, 2.6   # car height band above a racing-line point
SPACING = 30.0          # between lamps along one side (25-35 m: SPACING_JITTER)
SPACING_JITTER = 5.0
BUILD_BAND = 45.0       # buildings counted up to this far beyond the drivable edge
OUTSKIRTS = 160.0       # highway / outskirts lamps this far around the city sections
DUP_REACH = 18.0        # no new lamp within this of an original lamp post
STATION = 4.0           # analysis step along the reference lines

# Material classes (tools/hd_materials.py)
OTHER, ASPHALT, MARKING, GRASS, DIRT, CONCRETE, BRICK, METAL, FACADE, FOLIAGE, SKY, SIGN, CAR, WOOD = range(14)
# Buildings: facades with windows count fully; brick / stone, concrete and wood walls a little (canyon
# and mountain rock faces are 'brick / stone' too: they alone never make a city).
BUILDING_WEIGHT = {FACADE: 1.0, BRICK: 0.3, CONCRETE: 0.3, WOOD: 0.3}

# Exporter patterns
P_FLAT = 0
P_PACK = 7              # content-pack material: texBase 0xFFFFFFFF = no texture (vertex colour)
NO_TEXTURE = 0xFFFFFFFF
LENS_UNLIT = 2          # texSize flag bit 1: unlit (always lit on engines without the switch)
LENS_SWITCHED = 4       # texSize flag bit 2: lit with the lamp switch, a frosted lens by day
LENS_FLAGS = LENS_UNLIT | LENS_SWITCHED   # 0x6: the lens contract of feat/lighting-tuning
CROWD_PATTERN = 9
GROUND_FILL_ALPHA = 254

# SCFX light records
KIND_TUNNEL, KIND_STREET, KIND_WALL, KIND_FLOOD = 0, 1, 2, 3
RECORD_SIZE = 96
GROUP_STREETS = 100     # group ids: tunnel fixtures 0.., streets 100 + section x 2 + side, floods 900..
GROUP_FLOODS = 900


# ---------------------------------------------------------------------------------------------
# Track geometry at hook time

class TrackGeo:
    """Triangles of the track part (metres) with per-triangle pattern, material key and class,
    bucketed on a plan grid for queries (boxes, rays, distances)."""

    CELL = 4.0

    def __init__(self, P, pattern, base, size, alpha, classes=None):
        self.P = np.asarray(P, np.float64).reshape(-1, 3, 3)
        self.pattern = np.asarray(pattern, np.uint32)
        self.pat = self.pattern & 0xFF
        self.base = np.asarray(base, np.uint32)
        self.size = np.asarray(size, np.uint32)
        self.alpha = np.asarray(alpha, np.uint32)
        a, b, c = self.P[:, 0], self.P[:, 1], self.P[:, 2]
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n, axis=1)
        self.area = 0.5 * ln
        self.n = n / np.maximum(ln, 1e-12)[:, None]
        self.ny = np.abs(self.n[:, 1])
        self.lo = self.P.min(1)
        self.hi = self.P.max(1)
        self.cen = self.P.mean(1)
        self.plant = ((self.pattern >> 14) & 1) == 1
        self.fill = self.alpha == GROUND_FILL_ALPHA
        self.crowd = self.pat == CROWD_PATTERN
        self.see = self.pat == 6   # alpha-tested (fences, signs, foliage)
        self.cls = np.full(len(self.P), OTHER, np.int32) if classes is None else np.asarray(classes, np.int32)
        # plan grid of the triangle boxes
        self.x0 = float(self.lo[:, 0].min()) if len(self.P) else 0.0
        self.z0 = float(self.lo[:, 2].min()) if len(self.P) else 0.0
        i0 = np.floor((self.lo[:, 0] - self.x0) / self.CELL).astype(np.int64)
        i1 = np.floor((self.hi[:, 0] - self.x0) / self.CELL).astype(np.int64)
        k0 = np.floor((self.lo[:, 2] - self.z0) / self.CELL).astype(np.int64)
        k1 = np.floor((self.hi[:, 2] - self.z0) / self.CELL).astype(np.int64)
        self.nx = int(i1.max()) + 1 if len(self.P) else 1
        cells, ids = [], []
        span = (i1 - i0 + 1) * (k1 - k0 + 1)
        small = span <= 64          # huge triangles (ground fill, sea) go to a list of their own
        for t in np.nonzero(small)[0]:
            for i in range(i0[t], i1[t] + 1):
                for k in range(k0[t], k1[t] + 1):
                    cells.append(k * self.nx + i)
                    ids.append(t)
        cells = np.asarray(cells, np.int64)
        ids = np.asarray(ids, np.int64)
        order = np.argsort(cells, kind="stable")
        self.cell_keys = cells[order]
        self.cell_ids = ids[order]
        self.big = np.nonzero(~small)[0]

    def query(self, x0, z0, x1, z1):
        """Triangle ids whose plan box may overlap the rectangle."""
        i0 = int(math.floor((x0 - self.x0) / self.CELL))
        i1 = int(math.floor((x1 - self.x0) / self.CELL))
        k0 = int(math.floor((z0 - self.z0) / self.CELL))
        k1 = int(math.floor((z1 - self.z0) / self.CELL))
        out = [self.big]
        for k in range(k0, k1 + 1):
            if i1 < 0 or i0 >= self.nx:
                continue
            a = k * self.nx + max(i0, 0)
            b = k * self.nx + min(i1, self.nx - 1)
            lo = np.searchsorted(self.cell_keys, a, "left")
            hi = np.searchsorted(self.cell_keys, b, "right")
            if hi > lo:
                out.append(self.cell_ids[lo:hi])
        ids = np.unique(np.concatenate(out)) if len(out) > 1 else self.big
        if len(ids):
            ids = ids[(self.hi[ids, 0] >= x0) & (self.lo[ids, 0] <= x1) & (self.hi[ids, 2] >= z0) & (self.lo[ids, 2] <= z1)]
        return ids

    def ray(self, o, d, tmax, ids=None, mask=None):
        """First hit along o + d t (0 < t < tmax): (t, triangle id) or (None, None)."""
        o = np.asarray(o, float)
        d = np.asarray(d, float)
        if ids is None:
            q = o + d * tmax
            ids = self.query(min(o[0], q[0]) - 0.1, min(o[2], q[2]) - 0.1, max(o[0], q[0]) + 0.1, max(o[2], q[2]) + 0.1)
        if mask is not None and len(ids):
            ids = ids[mask[ids]]
        if not len(ids):
            return None, None
        A = self.P[ids, 0]
        e1 = self.P[ids, 1] - A
        e2 = self.P[ids, 2] - A
        pv = np.cross(d, e2)
        det = (e1 * pv).sum(1)
        ok = np.abs(det) > 1e-12
        inv = 1.0 / np.where(ok, det, 1.0)
        tv = o - A
        u = (tv * pv).sum(1) * inv
        qv = np.cross(tv, e1)
        v = (qv * d).sum(1) * inv
        t = (e2 * qv).sum(1) * inv
        hit = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (t > 1e-4) & (t < tmax)
        if not hit.any():
            return None, None
        j = np.argmin(np.where(hit, t, np.inf))
        return float(t[j]), int(ids[j])

    def ground(self, x, z, y_ref, below=2.0, above=2.5, ids=None):
        """Height of the highest upward surface at (x, z) within [y_ref - below, y_ref + above]:
        (y, triangle id) or (None, None). Plants, crowd and see-through faces are no ground."""
        if ids is None:
            ids = self.query(x - 0.01, z - 0.01, x + 0.01, z + 0.01)
        if not len(ids):
            return None, None
        ids = ids[(self.ny[ids] > 0.6) & ~self.plant[ids] & ~self.crowd[ids] & ~self.see[ids]]
        if not len(ids):
            return None, None
        P = self.P[ids]
        x0, z0 = P[:, 0, 0], P[:, 0, 2]
        x1, z1 = P[:, 1, 0], P[:, 1, 2]
        x2, z2 = P[:, 2, 0], P[:, 2, 2]
        det = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2)
        ok = np.abs(det) > 1e-12
        det = np.where(ok, det, 1.0)
        l0 = ((z1 - z2) * (x - x2) + (x2 - x1) * (z - z2)) / det
        l1 = ((z2 - z0) * (x - x2) + (x0 - x2) * (z - z2)) / det
        l2 = 1.0 - l0 - l1
        inside = ok & (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        y = l0 * P[:, 0, 1] + l1 * P[:, 1, 1] + l2 * P[:, 2, 1]
        sel = inside & (y >= y_ref - below) & (y <= y_ref + above)
        if not sel.any():
            return None, None
        j = np.argmax(np.where(sel, y, -np.inf))
        return float(y[j]), int(ids[j])

    def near_segment(self, a, b, radius, ids=None, skip=None):
        """True when a triangle comes within radius of the segment a-b (sampled every 0.25 m)."""
        a = np.asarray(a, float)
        b = np.asarray(b, float)
        if ids is None:
            lo = np.minimum(a, b) - radius
            hi = np.maximum(a, b) + radius
            ids = self.query(lo[0], lo[2], hi[0], hi[2])
            if len(ids):
                ids = ids[(self.hi[ids, 1] >= lo[1]) & (self.lo[ids, 1] <= hi[1])]
        if skip is not None and len(ids):
            ids = ids[~skip[ids]]
        if not len(ids):
            return False
        n = max(2, int(math.ceil(np.linalg.norm(b - a) / 0.25)) + 1)
        pts = a + (b - a) * np.linspace(0.0, 1.0, n)[:, None]
        return bool((point_triangle_distance(pts, self.P[ids]) < radius).any())


def point_triangle_distance(pts, tris):
    """Distance from every point (m, 3) to the nearest of the triangles (n, 3, 3): (m,)."""
    pts = np.asarray(pts, float)
    A, B, C = tris[:, 0], tris[:, 1], tris[:, 2]
    out = np.full(len(pts), np.inf)
    AB, AC = B - A, C - A
    for k, p in enumerate(pts):
        AP = p - A
        d1 = (AB * AP).sum(1)
        d2 = (AC * AP).sum(1)
        BP = p - B
        d3 = (AB * BP).sum(1)
        d4 = (AC * BP).sum(1)
        CP = p - C
        d5 = (AB * CP).sum(1)
        d6 = (AC * CP).sum(1)
        va = d3 * d6 - d5 * d4
        vb = d5 * d2 - d1 * d6
        vc = d1 * d4 - d3 * d2
        denom = np.where(np.abs(va + vb + vc) > 1e-18, va + vb + vc, 1e-18)
        v = vb / denom
        w = vc / denom
        Q = A + AB * v[:, None] + AC * w[:, None]          # inside the face
        # edges and vertices
        t_ab = np.clip(d1 / np.maximum((AB * AB).sum(1), 1e-18), 0, 1)
        t_ac = np.clip(d2 / np.maximum((AC * AC).sum(1), 1e-18), 0, 1)
        BC = C - B
        t_bc = np.clip((BC * BP).sum(1) / np.maximum((BC * BC).sum(1), 1e-18), 0, 1)
        Qab = A + AB * t_ab[:, None]
        Qac = A + AC * t_ac[:, None]
        Qbc = B + BC * t_bc[:, None]
        inside = (va >= 0) & (vb >= 0) & (vc >= 0)
        dq = np.where(inside, np.linalg.norm(p - Q, axis=1), np.inf)
        de = np.minimum(np.minimum(np.linalg.norm(p - Qab, axis=1), np.linalg.norm(p - Qac, axis=1)),
                        np.linalg.norm(p - Qbc, axis=1))
        out[k] = float(np.minimum(dq, de).min()) if len(A) else np.inf
    return out


def material_classes(geo, atlas_rgba, track=None, log=None, mlb=None):
    """Class per triangle of the textured upright and upward faces (tools/hd_materials.py
    classify and refine, from the original texels and how the track uses each material, or the
    remaster's own class of the material, named by its index in the track's .MLB, mlb)."""
    import hd_materials as hm
    fixes = hm.design_classes(track, mlb)
    tex = (geo.pat == 5) | (geo.pat == 6)
    key = (geo.base.astype(np.uint64) << np.uint64(32)) | geo.size.astype(np.uint64)
    keys, inv = np.unique(key[tex], return_inverse=True)
    inv = inv.ravel()
    ids = np.nonzero(tex)[0]
    area = geo.area[ids]
    ny = geo.n[ids, 1]
    up = np.abs(ny)
    tot = np.bincount(inv, area, len(keys))
    floor = np.bincount(inv, area * (up > 0.6) * (ny > 0), len(keys))
    ceil = np.bincount(inv, area * (up > 0.6) * (ny < 0), len(keys))
    wall = np.bincount(inv, area * (up < 0.4), len(keys))
    # Texel density as tools/hd_textures.py measures it (uv 0..256 spans the material).
    texels = np.zeros(len(keys))
    uv = getattr(geo, "uv", None)
    if uv is not None:
        e1, e2 = uv[ids, 1] - uv[ids, 0], uv[ids, 2] - uv[ids, 0]
        texels = np.bincount(inv, 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 65536.0, len(keys))
    alpha_keys = set(np.unique(key[geo.pat == 6]).tolist())
    opaque_keys = set(np.unique(key[geo.pat == 5]).tolist())
    cls_of = np.zeros(len(keys), np.int32)
    for j, k in enumerate(keys.tolist()):
        b, z = k >> 32, k & 0xFFFFFFFF
        w, h = (z & 0xFFFF) + 1, (z >> 16) + 1
        rgba = atlas_rgba(b, w, h)
        if rgba is None:
            continue
        a = max(float(tot[j]), 1e-9)
        usage = {"floor": float(floor[j] / a), "ceil": float(ceil[j] / a), "wall": float(wall[j] / a), "car": 0.0,
                 "wheel": 0.0, "area": float(tot[j]),
                 "texels_per_m2": float(texels[j] * w * h / tot[j]) if tot[j] > 0 else 0.0,
                 "alpha": k in alpha_keys, "mixed": k in alpha_keys and k in opaque_keys}
        try:
            f = hm.features(rgba, k in alpha_keys)
            cls_of[j] = hm.refine(f, usage, hm.classify(f, usage))
        except Exception:  # an odd material: no class
            cls_of[j] = OTHER
        if (b, z) in fixes:
            cls_of[j] = fixes[(b, z)]
    cls = np.full(len(geo.P), OTHER, np.int32)
    cls[ids] = cls_of[inv]
    return cls


# ---------------------------------------------------------------------------------------------
# Racing-line corridor and city sections

def _resample(line, step):
    """Polyline (n, 3) resampled every `step` metres along its plan length (open)."""
    p = np.asarray(line, float)[:, :3]
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p[:, [0, 2]], axis=0), axis=1))]
    if d[-1] <= step:
        return p, d
    s = np.arange(0.0, d[-1], step)
    out = np.stack([np.interp(s, d, p[:, c]) for c in range(3)], 1)
    return out, s


def is_closed(lines):
    """Closed loops (the original tracks) or open lines (course legs: ends apart)."""
    return all(np.linalg.norm(np.asarray(l)[0, [0, 2]] - np.asarray(l)[-1, [0, 2]]) < 6.0 for l in lines)


class Reference:
    """A reference line with stations every STATION metres: position, plan tangent, right
    normal, the drivable corridor [lo, hi] across it (lateral metres, right positive)."""

    def __init__(self, pts, closed, lines_tree, lines_pts):
        self.closed = closed
        if closed:
            pts = np.vstack([pts, pts[:1]])
        self.p, self.s = _resample(pts, STATION)
        n = len(self.p)
        t = np.zeros((n, 2))
        if closed:
            t = self.p[(np.arange(n) + 1) % n][:, [0, 2]] - self.p[np.arange(n) - 1][:, [0, 2]]
        else:
            t[1:-1] = self.p[2:, [0, 2]] - self.p[:-2, [0, 2]]
            t[0] = self.p[1, [0, 2]] - self.p[0, [0, 2]]
            t[-1] = self.p[-1, [0, 2]] - self.p[-2, [0, 2]]
        t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
        self.t = t
        self.r = np.stack([t[:, 1], -t[:, 0]], 1)   # right = up x forward (export_track.spline_paths)
        lo = np.zeros(n)
        hi = np.zeros(n)
        for k in range(n):
            c = self.p[k]
            idx = lines_tree.query_ball_point([c[0], c[2]], 40.0)
            if not idx:
                continue
            q = lines_pts[idx]
            dq = q[:, [0, 2]] - c[[0, 2]]
            along = dq @ t[k]
            lat = dq @ self.r[k]
            sel = (np.abs(along) < STATION) & (np.abs(q[:, 1] - c[1]) < 4.0)
            if sel.any():
                lo[k] = min(0.0, lat[sel].min())
                hi[k] = max(0.0, lat[sel].max())
        from scipy import ndimage
        self.lo = ndimage.minimum_filter1d(lo, 5, mode="wrap" if closed else "nearest") - LINE_MARGIN
        self.hi = ndimage.maximum_filter1d(hi, 5, mode="wrap" if closed else "nearest") + LINE_MARGIN

    def edge(self, k, side):
        """Lateral offset of the drivable edge on a side (+1 right, -1 left)."""
        return self.hi[k] if side > 0 else self.lo[k]

    def point(self, k, lateral):
        c = self.p[k]
        return np.array([c[0] + self.r[k, 0] * lateral, c[1], c[2] + self.r[k, 1] * lateral])


def references(lines, closed):
    """Reference lines: line 0, plus the stretches of other lines more than 30 m away from every
    reference so far (the other arm of a fork) when they run for at least 60 m."""
    from scipy.spatial import cKDTree
    refs = [np.asarray(lines[0], float)[:, :3]]
    for l in lines[1:]:
        l = np.asarray(l, float)[:, :3]
        tree = cKDTree(np.concatenate(refs)[:, [0, 2]])
        d, _ = tree.query(l[:, [0, 2]])
        far = d > 30.0
        k = 0
        while k < len(l):
            if not far[k]:
                k += 1
                continue
            j = k
            while j < len(l) and far[j]:
                j += 1
            seg = l[max(k - 20, 0):min(j + 20, len(l))]
            if np.linalg.norm(np.diff(seg[:, [0, 2]], axis=0), axis=1).sum() >= 60.0:
                refs.append(seg)
            k = j
    return [(r, closed and i == 0) for i, r in enumerate(refs)]


# ---------------------------------------------------------------------------------------------
# Meshes (local frame: y up, x towards the road along the arm, z along the road; metres)

SUN = np.array([0.45, 0.55, -0.70]) / np.linalg.norm([0.45, 0.55, -0.70])  # the original day light


def baked(rgb, n):
    """Flat colour with baked shading (the day look draws flat faces unlit)."""
    n = np.asarray(n, float)
    k = 0.56 + 0.30 * max(0.0, float(n @ SUN)) + 0.14 * (0.5 + 0.5 * float(n[1]))
    return tuple(int(max(0, min(255, round(c * k)))) for c in rgb)


def rgba(rgb, a=255):
    r, g, b = (int(max(0, min(255, round(c)))) for c in rgb)
    return r | (g << 8) | (b << 16) | (a << 24)


class Mesh:
    """Convex planar polygons: (points (k, 3), normals (k, 3) or None, rgb, kind) with kind
    'flat' (pattern 0, baked shading per vertex) or 'lens' (pattern 7, the colour as it is).
    Points wind with cross(p1 - p0, p2 - p0) on the visible side (the engine's convention)."""

    def __init__(self):
        self.polys = []

    def poly(self, pts, rgb, outward=None, normals=None, kind="flat"):
        pts = np.asarray(pts, float)
        if len(pts) < 3:
            return
        g = np.zeros(3)
        for j in range(1, len(pts) - 1):
            g = g + np.cross(pts[j] - pts[0], pts[j + 1] - pts[0])
        if np.linalg.norm(g) < 1e-10:
            return
        if outward is not None and np.dot(g, outward) < 0:
            pts = pts[::-1]
            if normals is not None:
                normals = np.asarray(normals, float)[::-1]
        self.polys.append((pts, None if normals is None else np.asarray(normals, float), tuple(rgb), kind))

    def extend(self, other, M=None, t=None):
        """Adds another mesh moved by x -> M x + t (M a rotation, or a reflection: the winding
        is then reversed so the visible side stays outside)."""
        M = np.eye(3) if M is None else np.asarray(M, float)
        t = np.zeros(3) if t is None else np.asarray(t, float)
        flip = np.linalg.det(M) < 0
        for pts, nl, rgb, kind in other.polys:
            q = pts @ M.T + t
            m = None if nl is None else nl @ M.T
            if flip:
                q = q[::-1]
                m = None if m is None else m[::-1]
            self.polys.append((q, m, rgb, kind))

    def tris(self):
        return sum(len(p[0]) - 2 for p in self.polys)


def _frame(d):
    """Two unit vectors perpendicular to d."""
    d = np.asarray(d, float) / np.linalg.norm(d)
    a = np.array([1.0, 0.0, 0.0]) if abs(d[0]) < 0.9 else np.array([0.0, 0.0, 1.0])
    u = np.cross(d, a)
    u /= np.linalg.norm(u)
    return u, np.cross(d, u)


def lathe(m, profile, sides, rgb, centre=(0.0, 0.0, 0.0), cap_top=True, cap_bottom=False, phase=0.0):
    """Solid of revolution about the vertical through centre: profile = [(radius, y), ...]
    from bottom to top; side quads with smooth normals, flat caps where asked."""
    c = np.asarray(centre, float)
    ang = phase + np.arange(sides) * 2 * math.pi / sides
    ca, sa = np.cos(ang), np.sin(ang)
    for (r0, y0), (r1, y1) in zip(profile[:-1], profile[1:]):
        if r0 < 1e-6 and r1 < 1e-6:
            continue
        dr, dy = r1 - r0, y1 - y0
        ln = math.hypot(dr, dy) or 1.0
        ny, nr = -dr / ln, dy / ln
        for k in range(sides):
            k2 = (k + 1) % sides
            p = [c + [r0 * ca[k], y0, r0 * sa[k]], c + [r0 * ca[k2], y0, r0 * sa[k2]],
                 c + [r1 * ca[k2], y1, r1 * sa[k2]], c + [r1 * ca[k], y1, r1 * sa[k]]]
            nl = [[nr * ca[k], ny, nr * sa[k]], [nr * ca[k2], ny, nr * sa[k2]],
                  [nr * ca[k2], ny, nr * sa[k2]], [nr * ca[k], ny, nr * sa[k]]]
            out = np.array([nr * (ca[k] + ca[k2]), 2 * ny, nr * (sa[k] + sa[k2])])
            if r0 < 1e-6:
                m.poly([p[0], p[2], p[3]], rgb, out, [nl[0], nl[2], nl[3]])
            elif r1 < 1e-6:
                m.poly([p[0], p[1], p[2]], rgb, out, [nl[0], nl[1], nl[2]])
            else:
                m.poly(p, rgb, out, nl)
    if cap_top and profile[-1][0] > 1e-6:
        r, y = profile[-1]
        m.poly([c + [r * ca[k], y, r * sa[k]] for k in range(sides)], rgb, [0, 1, 0])
    if cap_bottom and profile[0][0] > 1e-6:
        r, y = profile[0]
        m.poly([c + [r * ca[k], y, r * sa[k]] for k in range(sides)], rgb, [0, -1, 0])


def tube(m, path, radius, sides, rgb, caps=(True, True)):
    """Round tube along a polyline (parallel-transported rings), smooth normals, flat caps."""
    path = np.asarray(path, float)
    rad = np.broadcast_to(np.asarray(radius, float), (len(path),))
    n = len(path)
    tang = np.zeros((n, 3))
    tang[1:-1] = path[2:] - path[:-2]
    tang[0] = path[1] - path[0]
    tang[-1] = path[-1] - path[-2]
    tang /= np.linalg.norm(tang, axis=1, keepdims=True)
    u, v = _frame(tang[0])
    rings, norms = [], []
    ang = np.arange(sides) * 2 * math.pi / sides
    for k in range(n):
        if k:
            u = u - tang[k] * (u @ tang[k])
            u /= np.linalg.norm(u)
            v = np.cross(tang[k], u)
        nk = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v
        rings.append(path[k] + rad[k] * nk)
        norms.append(nk)
    for k in range(n - 1):
        for j in range(sides):
            j2 = (j + 1) % sides
            pts = [rings[k][j], rings[k][j2], rings[k + 1][j2], rings[k + 1][j]]
            nl = [norms[k][j], norms[k][j2], norms[k + 1][j2], norms[k + 1][j]]
            m.poly(pts, rgb, np.sum(nl, 0), nl)
    if caps[0]:
        m.poly(list(rings[0]), rgb, -tang[0])
    if caps[1]:
        m.poly(list(rings[-1]), rgb, tang[-1])


def box(m, lo, hi, rgb, M=None, t=None, skip=()):
    """Box lo..hi in a local frame moved by x -> M x + t; skip: faces left out ('-y', ...)."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    c = [[lo[0], hi[0]], [lo[1], hi[1]], [lo[2], hi[2]]]
    M = np.eye(3) if M is None else np.asarray(M, float)
    t = np.zeros(3) if t is None else np.asarray(t, float)
    for axis in range(3):
        for s, sign in ((0, "-"), (1, "+")):
            if (sign + "xyz"[axis]) in skip:
                continue
            a1, a2 = [x for x in range(3) if x != axis]
            pts = []
            for i, j in ((0, 0), (1, 0), (1, 1), (0, 1)):
                p = [0.0, 0.0, 0.0]
                p[axis] = c[axis][s]
                p[a1] = c[a1][i]
                p[a2] = c[a2][j]
                pts.append(M @ np.array(p) + t)
            nrm = np.zeros(3)
            nrm[axis] = 1.0 if s else -1.0
            m.poly(pts, rgb, M @ nrm)


def extrude(m, outline, z0, z1, rgb):
    """Convex outline [(x, y), ...] in the x-y plane extruded from z0 to z1 (closed solid)."""
    o = np.asarray(outline, float)
    cen = o.mean(0)
    m.poly([[p[0], p[1], z0] for p in o], rgb, [0, 0, -1])
    m.poly([[p[0], p[1], z1] for p in o], rgb, [0, 0, 1])
    for k in range(len(o)):
        a, b = o[k], o[(k + 1) % len(o)]
        mid = 0.5 * (a + b) - cen
        m.poly([[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1]], rgb, [mid[0], mid[1], 0])


def lens(m, centre, normal, axis, half, rgb):
    """Emissive lens (pattern 7): a rectangle facing `normal`, long side along `axis`."""
    c, n, a = (np.asarray(x, float) for x in (centre, normal, axis))
    b = np.cross(n, a)
    corners = [c + a * sa * half[0] + b * sb * half[1] for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    m.poly(corners, rgb, n, kind="lens")


def bowl(m, centre, half, depth, rgb, taper=(0.72, 0.6)):
    """Drop-bowl lens under a head (pattern 7): rim rectangle at centre (y = rim height), half
    sizes half (along x, z), a smaller bottom `depth` below, four slanted sides. Seen from
    afar the sides glow (a flat lens is seen edge on). Returns (bottom centre, bottom half)."""
    c = np.asarray(centre, float)
    a, b = half
    ba, bb = a * taper[0], b * taper[1]
    R = [c + [x * a, 0.0, z * b] for x, z in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    Bt = [c + [x * ba, -depth, z * bb] for x, z in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    m.poly(Bt, rgb, [0, -1, 0], kind="lens")
    for k in range(4):
        k2 = (k + 1) % 4
        quad = [R[k], R[k2], Bt[k2], Bt[k]]
        out = np.mean(quad, 0) - c
        out[1] = -depth
        m.poly(quad, rgb, out, kind="lens")
    return c + [0.0, -depth, 0.0], (ba, bb)


# ---------------------------------------------------------------------------------------------
# Lamp models (local frame: post foot at the origin, the arm along +x towards the road)

COLOURS = {
    "sodium": (255, 176, 92),      # high-pressure sodium, ~2000 K
    "led": (232, 240, 255),        # LED, ~4500 K
    "warm": (255, 206, 142),       # old-town lanterns, ~2700 K
    "flood": (250, 248, 236),      # floodlights, ~5500 K
}
FINISH = {
    "modern": (78, 84, 86),        # dark grey powder coat
    "iron": (40, 46, 42),          # cast iron, black green
    "galv": (150, 154, 152),       # galvanised steel (highway posts, masts)
    "flood": (124, 128, 132),
    "dark": (34, 34, 36),
}
LOD_SIDES = ({"pole": 12, "arm": 8, "ring": 12}, {"pole": 8, "arm": 6, "ring": 8}, {"pole": 5, "arm": 4, "ring": 5})
LOD_REACH = (28.0, 60.0)   # LOD 0 nearer than this to a racing line, LOD 1 nearer than that


class Model:
    """A lamp model: mesh (local frame), light specs (local frame), footprint radius, height,
    reach of the head along +x (the arm's tip), height of the head's underside."""

    def __init__(self, mesh, lights, radius, height, reach, head_y):
        self.mesh, self.lights = mesh, lights
        self.radius, self.height, self.reach, self.head_y = radius, height, reach, head_y


def _light(centre, normal, axis, half, rgb, tilt):
    return {"centre": np.asarray(centre, float), "normal": np.asarray(normal, float),
            "axis": np.asarray(axis, float), "half": tuple(half), "rgb": rgb, "tilt": tilt}


def _cobra_head(m, x0, y, rgb, lens_rgb, length=0.78, width=0.34, depth=0.17):
    """Street light head from x0 along +x, its top at y; a lens under it. Returns (centre, half)."""
    L, w, d = length, width / 2, depth
    prof = [(0.0, -0.40 * d), (0.14 * L, -0.92 * d), (0.86 * L, -d), (L, -0.55 * d), (0.97 * L, -0.12 * d),
            (0.72 * L, 0.0), (0.16 * L, 0.04 * d), (0.0, -0.06 * d)]
    extrude(m, [(x0 + px, y + py) for px, py in prof], -w, w, rgb)
    lx0, lx1 = x0 + 0.20 * L, x0 + 0.84 * L
    lyb = y - d - 0.012
    box(m, (lx0 - 0.02, lyb + 0.004, -w * 0.86), (lx1 + 0.02, y - 0.9 * d, w * 0.86), rgb, skip=("+y",))
    c, half = bowl(m, ((lx0 + lx1) / 2, lyb + 0.004, 0.0), ((lx1 - lx0) / 2 - 0.01, w * 0.80), 0.075, lens_rgb)
    return tuple(c), half


def modern(lod, height=9.0, arm=2.2, double=False, colour="sodium", metal="modern"):
    """Modern city lamp: base plinth, tapered round post, quarter-bent arm(s), cobra head(s)."""
    S = LOD_SIDES[lod]
    m = Mesh()
    rgb = FINISH[metal]
    lathe(m, [(0.24, -0.45), (0.24, 0.45), (0.17, 0.62), (0.13, 0.70)], S["ring"], rgb, cap_top=False)
    lathe(m, [(0.13, 0.70), (0.075, height)], S["pole"], rgb, cap_top=True)
    if lod == 0:
        lathe(m, [(0.105, 2.2), (0.105, 2.32)], S["ring"], rgb, cap_top=True, cap_bottom=True)  # door collar
    lights = []
    r = 0.75
    y_arm = height - 0.30
    y_end = y_arm + r + 0.16
    for sgn in ((1.0, -1.0) if double else (1.0,)):
        segs = (6, 3, 2)[lod]
        pts = [(sgn * (r - r * math.cos(a)), y_arm + r * math.sin(a), 0.0)
               for a in np.linspace(0.0, math.pi / 2, segs + 1)]
        pts.append((sgn * (arm - 0.02), y_end, 0.0))
        tube(m, pts, 0.045, S["arm"], rgb, caps=(False, True))
        sub = Mesh()
        c, half = _cobra_head(sub, 0.0, 0.0, rgb, COLOURS[colour])
        M = np.diag([sgn, 1.0, 1.0])
        t = np.array([sgn * (arm - 0.08), y_end + 0.06, 0.0])
        m.extend(sub, M, t)
        lights.append(_light(M @ np.array(c) + t, (0, -1, 0), (sgn, 0, 0), half, COLOURS[colour], 0.30))
    return Model(m, lights, 0.30, y_end + 0.2, arm + 0.8, y_end)


def highway(lod, height=12.0, arm=4.0, colour="sodium"):
    """Highway / outskirts: tall galvanised post, long raked arm, slim LED-style head."""
    S = LOD_SIDES[lod]
    m = Mesh()
    rgb = FINISH["galv"]
    lathe(m, [(0.30, -0.45), (0.30, 0.25), (0.16, 0.32)], S["ring"], rgb, cap_top=False)
    lathe(m, [(0.16, 0.32), (0.085, height)], S["pole"], rgb, cap_top=True)
    rise = 0.55
    segs = (4, 2, 1)[lod]
    pts = [(0.0, height - 0.25, 0.0)] + [(arm * k / segs, height - 0.25 + rise * (k / segs) ** 0.8, 0.0)
                                         for k in range(1, segs + 1)]
    tube(m, pts, 0.05, S["arm"], rgb, caps=(True, True))
    x0, y = arm - 0.12, height - 0.25 + rise + 0.03
    L, W, D = 0.95, 0.36, 0.11
    box(m, (x0, y - D, -W / 2), (x0 + L, y, W / 2), FINISH["modern"])
    box(m, (x0 + L * 0.08, y - D - 0.010, -W * 0.42), (x0 + L * 0.94, y - D, W * 0.42), FINISH["dark"], skip=("+y",))
    c, half = bowl(m, (x0 + L * 0.51, y - D - 0.010, 0.0), (L * 0.41, W * 0.40), 0.04, COLOURS[colour], (0.85, 0.7))
    return Model(m, [_light(c, (0, -1, 0), (1, 0, 0), half, COLOURS[colour], 0.25)], 0.32, y + 0.2, arm + 1.0, y)


def _lantern(m, c, s, rgb, lens_rgb, lod):
    """Old-town lantern around centre c (glass box of size s): four flared glass panes (lenses),
    corner bars, a bottom plate, a pyramid roof and a finial. Returns the light."""
    c = np.asarray(c, float)
    h = s * 1.1
    rb, rt = s * 0.40, s * 0.52
    yb = c[1] - h / 2
    sq = ((-1, -1), (1, -1), (1, 1), (-1, 1))
    B = [c + [x * rb, -h / 2, z * rb] for x, z in sq]
    T = [c + [x * rt, h / 2, z * rt] for x, z in sq]
    for k in range(4):
        k2 = (k + 1) % 4
        quad = [B[k], B[k2], T[k2], T[k]]
        out = np.mean(quad, 0) - c
        out[1] = 0.0
        out /= np.linalg.norm(out)
        m.poly(quad, lens_rgb, out, kind="lens")
        if lod < 2:
            e = T[k] - B[k]
            corner_out = np.array([B[k][0] - c[0], 0.0, B[k][2] - c[2]])
            corner_out /= np.linalg.norm(corner_out)
            side = np.cross(e, corner_out)
            side = side / np.linalg.norm(side) * 0.018
            o = corner_out * 0.010
            m.poly([B[k] - side + o, B[k] + side + o, T[k] + side + o, T[k] - side + o], rgb, corner_out)
    m.poly(B, rgb, [0, -1, 0])
    rr = rt * 1.28
    E = [c + [x * rr, h / 2, z * rr] for x, z in sq]
    m.poly(E, rgb, [0, -1, 0])
    apex = c + [0.0, h / 2 + s * 0.45, 0.0]
    for k in range(4):
        a, b = E[k], E[(k + 1) % 4]
        out = (a + b) / 2 - c
        out[1] = 0.4 * s
        m.poly([a, b, apex], rgb, out)
    if lod < 2:
        ya = apex[1]
        lathe(m, [(0.03, ya - 0.03), (0.03, ya + 0.04), (0.045, ya + 0.08), (0.0, ya + 0.15)], 6 if lod == 0 else 4,
              rgb, centre=(c[0], 0.0, c[2]), cap_top=False)
    # the light sits at the bottom of the glass box (it lights the ground around the lantern)
    return _light((c[0], yb - 0.02, c[2]), (0, -1, 0), (1, 0, 0), (rb, rb), lens_rgb, 0.0)


def iron_post(lod, height=4.8, colour="warm"):
    """Old-town cast-iron post: fluted base, slender shaft with collars, lantern on top."""
    S = LOD_SIDES[lod]
    m = Mesh()
    rgb = FINISH["iron"]
    base = [(0.26, -0.45), (0.26, 0.10), (0.22, 0.16), (0.22, 0.40), (0.16, 0.52), (0.13, 0.75), (0.10, 0.95)]
    if lod == 2:
        base = [(0.24, -0.45), (0.24, 0.40), (0.10, 0.95)]
    lathe(m, base, S["ring"], rgb, cap_top=False)
    lathe(m, [(0.10, 0.95), (0.065, height - 0.45)], S["pole"], rgb, cap_top=False)
    if lod < 2:
        for y in (1.6, height - 1.1):
            lathe(m, [(0.066, y), (0.09, y + 0.04), (0.09, y + 0.10), (0.066, y + 0.14)], S["ring"], rgb, cap_top=False)
    lathe(m, [(0.065, height - 0.45), (0.11, height - 0.30), (0.16, height - 0.22), (0.16, height - 0.18)],
          S["ring"], rgb, cap_top=True)
    if lod == 0:
        tube(m, [(-0.34, height - 0.95, 0.0), (0.34, height - 0.95, 0.0)], 0.018, 4, rgb)  # ladder rest
    light = _lantern(m, (0.0, height + 0.13, 0.0), 0.52, rgb, COLOURS[colour], lod)
    light["tilt"] = 0.6     # a lantern lights all round: the spot leans towards the road
    return Model(m, [light], 0.30, height + 1.0, 0.45, height)


def wall_lamp(lod, colour="warm", style="old"):
    """Lamp hung from a facade: wall plate at x = 0 (the wall), bracket out along +x, and an
    old-town lantern or a modern box light. The bracket is at y = 0 (the caller lifts it)."""
    S = LOD_SIDES[lod]
    m = Mesh()
    rgb = FINISH["iron"] if style == "old" else FINISH["modern"]
    box(m, (0.0, -0.40, -0.12), (0.035, 0.30, 0.12), rgb)
    out = 0.95
    segs = (6, 3, 1)[lod]
    tube(m, [(0.035, 0.18, 0.0), (out, 0.18, 0.0)], 0.022, S["arm"], rgb, caps=(False, True))
    brace = [(0.035 + 0.55 * (1 - math.cos(a)), -0.30 + 0.48 * math.sin(a), 0.0)
             for a in np.linspace(0.0, math.pi / 2, segs + 1)]
    tube(m, brace, 0.016, max(3, S["arm"] - 2), rgb, caps=(False, False))
    if style == "old":
        tube(m, [(out - 0.07, 0.18, 0.0), (out - 0.07, 0.02, 0.0)], 0.012, 4, rgb, caps=(False, False))
        light = _lantern(m, (out - 0.07, -0.25, 0.0), 0.44, rgb, COLOURS[colour], lod)
        light["tilt"] = 0.5
        bottom = -0.25 - 0.44 * 0.55
    else:
        x0 = out - 0.60
        box(m, (x0, 0.05, -0.16), (out + 0.12, 0.21, 0.16), rgb)
        c = (x0 + 0.36, 0.038, 0.0)
        half = (0.28, 0.11)
        lens(m, c, (0, -1, 0), (1, 0, 0), half, COLOURS[colour])
        light = _light(c, (0, -1, 0), (1, 0, 0), half, COLOURS[colour], 0.35)
        bottom = 0.03
    return Model(m, [light], 0.2, 0.6, out + 0.35, bottom)


def flood_mast(lod, height=18.0):
    """Floodlight mast: tapered galvanised mast with rings, a frame of two bars across (z) at
    the top. Returns (mesh, flood centres): the floods are added by flood_head, aimed per
    placement."""
    S = LOD_SIDES[lod]
    m = Mesh()
    rgb = FINISH["galv"]
    lathe(m, [(0.48, -0.5), (0.48, 0.35), (0.26, 0.45)], S["ring"], rgb, cap_top=False)
    lathe(m, [(0.26, 0.45), (0.13, height)], S["pole"], rgb, cap_top=True)
    if lod < 2:
        for f in (0.35, 0.7):
            y = height * f
            r = 0.26 - 0.13 * f
            lathe(m, [(r, y), (r + 0.05, y + 0.10), (r, y + 0.20)], S["ring"], rgb, cap_top=False)
    yb = height + 0.15
    box(m, (-0.08, yb - 0.08, -1.7), (0.08, yb + 0.08, 1.7), rgb)
    box(m, (-0.08, yb + 1.12, -1.7), (0.08, yb + 1.28, 1.7), rgb)
    for z in (-1.7, 1.7):
        box(m, (-0.06, yb + 0.08, z - 0.06), (0.06, yb + 1.12, z + 0.06), rgb)
    if lod == 0:
        box(m, (-0.75, height - 0.65, -0.95), (0.18, height - 0.57, 0.95), FINISH["dark"])  # service platform
    return m, [(0.16, yb + 0.6 + dy, dz) for dy in (-0.3, 0.3) for dz in (-0.85, 0.85)]


def flood_head(m, centre, aim, size=0.62):
    """One flood: a box facing `aim` (unit) with a lens on its front. Returns the light."""
    f = np.asarray(aim, float) / np.linalg.norm(aim)
    u = np.cross([0.0, 1.0, 0.0], f)
    if np.linalg.norm(u) < 1e-6:
        u = np.array([0.0, 0.0, 1.0])
    u /= np.linalg.norm(u)
    v = np.cross(f, u)
    M = np.stack([f, v, u], 1)
    c = np.asarray(centre, float)
    h = size / 2
    box(m, (-0.34, -h, -h), (0.0, h, h), FINISH["flood"], M=M, t=c)
    lc = c + f * 0.012
    half = (h * 0.86, h * 0.86)
    lens(m, lc, f, u, half, COLOURS["flood"])
    return _light(lc, f, u, half, COLOURS["flood"], None)


# ---------------------------------------------------------------------------------------------
# Styles per library track (the course legs carry their library track's name)

STYLES = {
    # zone -> (post model, lens colour); "wall": wall lamp style; "city_score": building score
    "MAP1": {"city": ("modern", "sodium"), "outskirts": ("highway", "sodium"), "wall": "modern"},   # city
    "MAP4": {"city": ("modern2", "led"), "outskirts": ("highway", "led"), "wall": "modern"},        # night city
    "MAP3": {"city": ("iron", "warm"), "outskirts": ("modern", "sodium"), "wall": "old"},           # old town
    "MAP5": {"city": ("modern", "led"), "outskirts": ("highway", "sodium"), "wall": "modern"},      # coastal city
    "MAP2": {"city": ("iron", "warm"), "outskirts": None, "wall": "old"},                          # alpine village
    "MAP6": {"city": ("iron", "warm"), "outskirts": None, "wall": "old"},                          # desert town
}
DEFAULT_STYLE = {"city": ("modern", "sodium"), "outskirts": ("highway", "sodium"), "wall": "modern"}
CITY_SCORE = 120.0      # weighted building wall area (m2) within +-20 m along, both sides ...
CITY_FACADE = 60.0      # ... of which at least this much facade with windows
CITY_GAP = 90.0         # gaps shorter than this between city stretches are city too
CITY_MIN = 70.0         # shorter city stretches are dropped (a lone building is no street)
# Stands (original_objects; this project's design values): crowd placements of one rotation whose
# plan boxes come this close make one stand; the placements of that rotation lying, in plan, within
# STAND_REACH of its crowd are its roof, end walls and fences; parts at least STAND_LONG long and
# STAND_HIGH high count.
STAND_TOUCH = 0.5       # m
STAND_REACH = 6.0       # m
STAND_LONG, STAND_HIGH = 20.0, 1.0

LIGHT_SPECS = {         # kind -> (cone: outer half angle deg, range / throw, min range m, max range m, gain)
    KIND_STREET: (62.0, 2.6, 16.0, 40.0, 1.0),
    KIND_WALL: (68.0, 2.6, 14.0, 24.0, 1.1),
    KIND_FLOOD: (75.0, 2.4, 30.0, 60.0, 0.9),
}


_models = {}


ARMS = {"modern": (2.0, 4.6, 1.0), "modern2": (2.2, 5.0, 1.0), "highway": (3.0, 5.6, 1.1)}  # min, max, head


def arm_for(name, reach_to_edge):
    """Arm length (0.4 m steps) that puts the head's tip just outside the drivable edge,
    reach_to_edge metres from the post (None: the model has no arm)."""
    if name not in ARMS:
        return None
    lo, hi, head = ARMS[name]
    a = min(max(reach_to_edge - head, lo), hi)
    return round(a / 0.4) * 0.4


def model(name, lod, colour, arm=None):
    key = (name, lod, colour, arm)
    if key not in _models:
        if name == "modern":
            _models[key] = modern(lod, arm=arm or 2.2, colour=colour)
        elif name == "modern2":     # night city: taller, a longer arm
            _models[key] = modern(lod, height=10.0, arm=arm or 2.6, colour=colour)
        elif name == "double":
            _models[key] = modern(lod, double=True, colour=colour)
        elif name == "highway":
            _models[key] = highway(lod, arm=arm or 4.0, colour=colour)
        elif name == "iron":
            _models[key] = iron_post(lod, colour=colour)
        elif name == "wall_old":
            _models[key] = wall_lamp(lod, colour=colour, style="old")
        elif name == "wall_modern":
            _models[key] = wall_lamp(lod, colour=colour, style="modern")
        else:
            raise KeyError(name)
    return _models[key]


def _runs(flags):
    """[start, end) index runs where flags is true."""
    out, k, n = [], 0, len(flags)
    while k < n:
        if flags[k]:
            j = k
            while j < n and flags[j]:
                j += 1
            out.append((k, j))
            k = j
        else:
            k += 1
    return out


def building_scores(geo, ref):
    """Wall area of buildings per station and side (left, right): (weighted, facade only)."""
    from scipy.spatial import cKDTree
    w = np.zeros(len(geo.P))
    for c, k in BUILDING_WEIGHT.items():
        w[geo.cls == c] = k
    sel = np.nonzero((geo.ny < 0.35) & (w > 0) & ~geo.plant & ~geo.see & ~geo.crowd & ~geo.fill & (geo.area > 0.05))[0]
    S = np.zeros((len(ref.p), 2, 2))     # station, side (left, right), (weighted total, facade)
    if not len(sel):
        return S
    tree = cKDTree(geo.cen[sel][:, [0, 2]])
    for k in range(len(ref.p)):
        c = ref.p[k]
        idx = tree.query_ball_point([c[0], c[2]], BUILD_BAND + 45.0)
        if not idx:
            continue
        t = sel[idx]
        dq = geo.cen[t][:, [0, 2]] - c[[0, 2]]
        along = dq @ ref.t[k]
        lat = dq @ ref.r[k]
        top = geo.hi[t, 1] - c[1]
        for j, side in enumerate((-1, 1)):
            beyond = (lat - ref.edge(k, side)) * side
            m = (np.abs(along) < 20.0) & (beyond > 0.5) & (beyond < BUILD_BAND) & (top > 4.0) & (geo.lo[t, 1] - c[1] < 6.0)
            S[k, j, 0] = (geo.area[t][m] * w[t][m]).sum()
            S[k, j, 1] = (geo.area[t][m] * (geo.cls[t][m] == FACADE)).sum()
    return S


def zones(ref, S, style):
    """Zone per station: 2 city, 1 outskirts, 0 none (stations every STATION metres)."""
    n = len(ref.p)
    T = S.sum(1)
    city = ((T[:, 0] >= CITY_SCORE) & (T[:, 1] >= CITY_FACADE)).astype(np.uint8)
    gap = int(round(CITY_GAP / STATION))
    mn = int(round(CITY_MIN / STATION))
    if ref.closed and city.all():
        z = np.full(n, 2, np.uint8)
        return z
    # close short gaps, drop short runs (on the loop for closed lines)
    def runs_of(flags):
        if not ref.closed or not flags.any() or flags.all():
            return _runs(flags)
        k0 = int(np.argmin(flags))      # a station outside: rotate so the loop starts there
        rot = np.roll(flags, -k0)
        return [((a + k0) % n, (a + k0) % n + (b - a)) for a, b in _runs(rot)]
    for a, b in runs_of(1 - city):
        if b - a < gap and (ref.closed or (a > 0 and b < n)):
            for k in range(a, b):
                city[k % n] = 1
    for a, b in runs_of(city):
        if b - a < mn:
            for k in range(a, b):
                city[k % n] = 0
    z = city * 2
    if style.get("outskirts") and city.any():
        reach = int(round(OUTSKIRTS / STATION))
        idx = np.nonzero(city)[0]
        for k in range(n):
            if z[k]:
                continue
            d = np.abs(idx - k)
            if ref.closed:
                d = np.minimum(d, n - d)
            if d.min() <= reach:
                z[k] = 1
    return z


def original_objects(objects, inst, mats):
    """(original lamp posts [centre], stand parts [(lo, hi, vertices)]), metres, in placement
    order, recognised by their shape and texels. A lamp post is an object props3d builds as one
    (crossed cards, not green) that vegetation3d does not take as a plant. A stand is the
    placements carrying a crowd (crowd3d.carries_crowd) of one rotation whose plan boxes touch
    (STAND_TOUCH); its parts are every scenery placement of that rotation lying, in plan, within
    STAND_REACH of them (the crowd, roof, end walls, fences), plan boxes taken in the frame of the
    rotation; parts at least STAND_LONG long and STAND_HIGH high count."""
    import crowd3d
    import props3d
    import scrtrack
    import vegetation3d
    old_lamps, stands = [], []
    kinds = {}

    def kind_of(o):
        if o not in kinds:
            blocks = objects[o].lods[0]
            if vegetation3d.classify(blocks, mats) is None and props3d.classify(blocks, mats) == "lamp":
                kinds[o] = "lamp"
            elif crowd3d.carries_crowd(blocks, mats, props3d.crowd_strip):
                kinds[o] = "crowd"
            else:
                kinds[o] = None
        return kinds[o]

    placed = [(n, i) for n, i in enumerate(inst) if i.obj < len(objects) and objects[i.obj].lods[0]]
    world, plan = {}, {}

    def boxes(n, i):
        if n not in world:
            V = []
            for m in objects[i.obj].lods[0]:
                bp = m.position
                V += [scrtrack.transform((v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]), i) for v in m.vertices]
            V = np.array(V, float) / 256.0
            a = scrtrack.ANGLE_SIGN * i.angle * 2.0 * math.pi / scrtrack.ANGLE_UNITS
            c, s = math.cos(a), math.sin(a)
            x, z = V[:, 0] * c - V[:, 2] * s, V[:, 0] * s + V[:, 2] * c  # into the rotation's frame
            world[n] = V
            plan[n] = (np.array([x.min(), z.min()]), np.array([x.max(), z.max()]))
        return world[n], plan[n]

    # stands: crowd placements (scenery) of one rotation whose plan boxes touch
    crowd = [(n, i) for n, i in placed if i.raw[1] == 0 and kind_of(i.obj) == "crowd"]
    stand = {n: n for n, _ in crowd}

    def root(n):
        while stand[n] != n:
            n = stand[n]
        return n

    for a, (na, ia) in enumerate(crowd):
        la, ha = boxes(na, ia)[1]
        for nb, ib in crowd[a + 1:]:
            lb, hb = boxes(nb, ib)[1]
            if ia.angle == ib.angle and np.all(lb <= ha + STAND_TOUCH) and np.all(hb >= la - STAND_TOUCH):
                stand[root(na)] = root(nb)
    reach = {}
    for n, i in crowd:
        lo, hi = boxes(n, i)[1]
        r = root(n)
        reach[r] = (np.minimum(reach[r][0], lo), np.maximum(reach[r][1], hi), i.angle) if r in reach else \
            (lo, hi, i.angle)
    for n, i in placed:
        if kind_of(i.obj) == "lamp":
            V = boxes(n, i)[0]
            old_lamps.append((V.min(0) + V.max(0)) / 2)
            continue
        if i.raw[1] != 0:
            continue
        part = False
        for lo, hi, angle in reach.values():
            if i.angle == angle:
                plo, phi = boxes(n, i)[1]
                if np.all(plo >= lo - STAND_REACH) and np.all(phi <= hi + STAND_REACH):
                    part = True
                    break
        if not part:
            continue
        V = world[n]
        lo, hi = V.min(0), V.max(0)
        if max(hi[0] - lo[0], hi[2] - lo[2]) >= STAND_LONG and hi[1] - lo[1] >= STAND_HIGH:
            stands.append((lo, hi, V))
    return old_lamps, stands


class Roadside:
    """The actual wall boundary can be well outside the racing-line envelope.

    Use the same walls, drivable polygons and road-side test as classic driving.
    All coordinates and distances here are in metres.
    """

    def __init__(self, area, lines, sides):
        segments = [(a, b, side) for line, signs in zip(lines, sides)
                    for a, b, side in zip(line, line[1:], signs) if side]
        if not segments:
            raise ValueError("No oriented walls for roadside placement")
        self.area = area
        a, b, direction = map(np.asarray, zip(*segments))
        self.start = a
        self.delta = b - a
        self.length2 = np.sum(self.delta ** 2, axis=1)
        # A positive side means the road lies to the left of the segment.
        self.outward = np.column_stack((self.delta[:, 1], -self.delta[:, 0])) * (
            direction / np.sqrt(self.length2))[:, None]

    @classmethod
    def from_layout(cls, objects, inst, layout):
        import s1_drive_data as drive
        area = drive.Area(drive.road_polygons(objects, inst))
        with open(layout, "rb") as source:
            segments, directions = drive.layout_lists(source.read())
        lines = drive.wall_polylines(segments)
        sides, _ = drive.road_sides(area, lines, [(x / drive.UNITS_PER_METRE, z / drive.UNITS_PER_METRE)
                                                  for x, z, _ in directions])
        return cls(area, lines, sides)

    def _nearest(self, x, z):
        p = np.array([x, z])
        t = np.clip(np.sum((p - self.start) * self.delta, axis=1) / self.length2, 0, 1)
        gap = p - (self.start + t[:, None] * self.delta)
        distances = np.sum(gap ** 2, axis=1)
        k = distances.argmin()
        return distances[k], gap[k] @ self.outward[k], self.outward[k]

    def correction(self, x, z, radius):
        """Keep tree trunks and fixed scenery clear of the driving side."""
        distance2, along, normal = self._nearest(x, z)
        margin = radius + 0.20
        if distance2 >= margin ** 2 and (along >= 0 or self.area.surface(x, z) is None):
            return None
        return normal * (margin - along + 0.01)

    def reachable(self, x, z, radius):
        # ClassicKnockPropSpot needs a drivable surface and over half a metre
        # to every wall. PushOut uses the segment with the nearest midpoint.
        distance2, along, _ = self._nearest(x, z)
        if distance2 <= max(0.52, radius + 0.10) ** 2 or along > -radius:
            return False
        delta = np.array([x, z]) - self.start
        mid = np.sum((delta - 0.5 * self.delta) ** 2, axis=1).argmin()
        return delta[mid] @ self.outward[mid] < -radius and self.area.surface(x, z) is not None

    def shoulder(self, geo, ref, k, side, radius):
        """First grass or dirt adjoining the pavement, in lateral metres.

        Intersect the actual ground triangles with the cross section, so a wide
        verge never pushes the post out to the wall. A grass material might
        also occur on the other side of a wall or on a different road layer.
        """
        origin = ref.p[k]
        axis = side * ref.r[k]
        end = ref.point(k, side * BUILD_BAND)
        lo, hi = np.minimum(origin, end), np.maximum(origin, end)
        ids = geo.query(lo[0], lo[2], hi[0], hi[2])
        ids = ids[(geo.ny[ids] > 0.6) & ~geo.fill[ids] & ~geo.plant[ids] & ~geo.see[ids]]
        soil = ids[(geo.cls[ids] == GRASS) | (geo.cls[ids] == DIRT)]
        if not len(soil):
            return None
        q = geo.P[soil] - origin
        along = q[:, :, 0] * axis[0] + q[:, :, 2] * axis[1]
        across = q[:, :, 0] * axis[1] - q[:, :, 2] * axis[0]
        other = np.roll(across, -1, axis=1)
        hit = (across > 0) != (other > 0)
        t = across[hit] / (across[hit] - other[hit])
        dist = along[hit] + t * (np.roll(along, -1, axis=1)[hit] - along[hit])
        height = q[:, :, 1]
        dy = height[hit] + t * (np.roll(height, -1, axis=1)[hit] - height[hit])
        edges = dist[(dist > radius) & (dist < BUILD_BAND) & (np.abs(dy) < 3.0)]
        if not len(edges):
            return None
        edge = edges.min()
        # A patch of soil across a wall or an unmapped gap is not a verge.
        x0, y0, z0 = ref.point(k, side * (edge - 0.20))
        road, face = geo.ground(x0, z0, y0)
        if (face is None or geo.fill[face] or geo.cls[face] in (GRASS, DIRT)
                or self.area.surface(x0, z0) is None):
            return None
        # Sit just past the asphalt. Check the whole foot against the visible
        # surface, including bends, road markings and the ends of dividers.
        offset = edge + radius + 0.15
        x, y, z = ref.point(k, side * offset)
        if not self.reachable(x, z, radius):
            return None
        for dx in (-radius, 0, radius):
            for dz in (-radius, 0, radius):
                ground, face = geo.ground(x + dx, z + dz, y)
                if (face is None or geo.fill[face] or geo.cls[face] not in (GRASS, DIRT)
                        or abs(ground - road) > 0.40):
                    return None
        return side * offset


class Placed:
    def __init__(self, name, lod, colour, pos, x_axis, kind, group, zone, s, side, aim=None, arm=None):
        self.name, self.lod, self.colour, self.arm = name, lod, colour, arm
        self.pos, self.x_axis, self.kind, self.group = np.asarray(pos, float), np.asarray(x_axis, float), kind, group
        self.zone, self.s, self.side, self.aim = zone, s, side, aim
        self.lights_to = None     # floodlights: one light record per target point


class Planner:
    """Lamp placement on one track: geometry, racing lines, existing lamp posts and stands."""

    def __init__(self, geo, lines, track, objects=None, inst=None, log=print, mats=None):
        from scipy.spatial import cKDTree
        self.geo, self.track, self.log = geo, (track or "").upper(), log
        self.roadside = None
        self.shoulders = {}
        self.style = STYLES.get(self.track, DEFAULT_STYLE)
        self.lines = [np.asarray(l, float)[:, :3] for l in lines if len(l) > 2]
        self.closed = is_closed(self.lines)
        self.L = np.concatenate(self.lines)
        self.ltree = cKDTree(self.L[:, [0, 2]])
        self.refs = [Reference(r, c, self.ltree, self.L) for r, c in references(self.lines, self.closed)]
        self.placed = []
        self.solid = ~geo.fill            # what a lamp must not touch (the fill is only ground)
        self.no_up = (geo.ny > 0.6) & ~geo.plant & ~geo.see   # ground and kerb tops: skipped by the post test
        self.wall_mask = self.solid & ~geo.plant & ~geo.see & ~geo.crowd & (geo.ny < 0.3) & (geo.pat == 5)
        self.old_lamps, self.stands = [], []
        if objects is not None and inst is not None and mats is not None:
            self._objects(objects, inst, mats)
        self.stats = {"sections": [], "rejected": {}}

    # -- existing objects -----------------------------------------------------------------
    def _objects(self, objects, inst, mats):
        self.old_lamps, self.stands = original_objects(objects, inst, mats)

    # -- tests ----------------------------------------------------------------------------
    def _reject(self, why):
        self.stats["rejected"][why] = self.stats["rejected"].get(why, 0) + 1
        return False

    def line_clear(self, x, z, y_lo, y_hi, safe=LINE_SAFE):
        """No racing-line point within `safe` (plan) whose car band overlaps [y_lo, y_hi]."""
        idx = self.ltree.query_ball_point([x, z], safe)
        if not idx:
            return True
        ly = self.L[idx, 1]
        return not np.any((y_lo < ly + CAR_HIGH) & (y_hi > ly + CAR_LOW))

    def post_ok(self, mdl, x, z, y_road, d_in):
        """Ground height when a post of model mdl fits at (x, z) with its arm along d_in (plan),
        else False (the reason counted in stats["rejected"])."""
        geo = self.geo
        if self.roadside and not self.roadside.reachable(x, z, mdl.radius):
            return self._reject("road or wall")
        for p in self.placed:
            if np.hypot(p.pos[0] - x, p.pos[2] - z) < 11.0:
                return self._reject("other lamp")
        for q in self.old_lamps:
            if np.hypot(q[0] - x, q[2] - z) < DUP_REACH:
                return self._reject("original lamp")
        near = geo.query(x - 3.0, z - 3.0, x + 3.0, z + 3.0)
        if len(near) and geo.crowd[near].any():
            return self._reject("spectators")
        y, _ = geo.ground(x, z, y_road, below=3.0, above=2.5)
        if y is None:
            return self._reject("no ground")
        clearance = SHOULDER_SAFE if self.roadside else LINE_SAFE
        if not self.line_clear(x, z, y - 0.5, y + mdl.head_y - 0.5, clearance + mdl.radius):
            return self._reject("racing line")
        base = np.array([x, y, z])
        top = base + [0, mdl.height, 0]
        r = mdl.radius + 0.25
        lo = np.array([x - mdl.reach - r, y, z - mdl.reach - r])
        hi = np.array([x + mdl.reach + r, y + mdl.height + 4.0, z + mdl.reach + r])
        ids = geo.query(lo[0], lo[2], hi[0], hi[2])
        if len(ids):
            ids = ids[(geo.hi[ids, 1] >= lo[1] - 0.5) & (geo.lo[ids, 1] <= hi[1]) & self.solid[ids]]
        post_ids = ids[~self.no_up[ids]] if len(ids) else ids
        if geo.near_segment(base + [0, 0.5, 0], top, r, ids=post_ids):
            return self._reject("post blocked")
        head = base + [d_in[0] * mdl.reach, mdl.head_y, d_in[1] * mdl.reach]
        if geo.near_segment(base + [0, mdl.head_y, 0], head, 0.45, ids=ids):
            return self._reject("arm blocked")
        if geo.near_segment(head + [0, -0.6, 0], head + [0, 0.3, 0], 0.5, ids=ids):
            return self._reject("head blocked")
        t, _ = geo.ray(base + [0, 0.5, 0], np.array([0.0, 1.0, 0.0]), mdl.height + 3.5, ids=ids)
        if t is not None:
            return self._reject("overhead")
        # the head lights the road: the first surface under it is near the road's height (not a
        # tunnel roof, a bridge deck, a building beside a covered road)
        t, _ = geo.ray(head + [0, -0.3, 0], np.array([0.0, -1.0, 0.0]), mdl.head_y + 8.0)
        if t is None or head[1] - 0.3 - t > y_road + 2.0:
            return self._reject("head over a roof")
        return y

    def wall_spot(self, ref, k, side, y_road):
        """Facade at the drivable edge: (mount point, normal towards the road) or None."""
        geo = self.geo
        d = np.array([ref.r[k, 0] * side, 0.0, ref.r[k, 1] * side])
        e = ref.point(k, ref.edge(k, side) + side * 0.5)
        hits = []
        for h in (3.4, 5.0, 6.4):
            o = np.array([e[0], y_road + h, e[2]])
            t, tid = geo.ray(o, d, 12.0, mask=self.wall_mask)
            if t is None:
                return None
            hits.append((t, tid))
        ts = [h[0] for h in hits]
        if max(ts) - min(ts) > 0.6 or ts[1] < 0.7:
            return self._reject("wall: not upright")
        mount = np.array([e[0], y_road + 5.0, e[2]]) + d * (ts[1] - 0.01)
        if not self.line_clear(mount[0], mount[2], y_road + 3.8, y_road + 5.4, 1.0):
            return self._reject("wall: racing line")
        # bracket and lantern (0.3 .. 1.3 m out, 0.7 m below the bracket) clear of everything
        a = mount - d * 0.3 + [0, -0.1, 0]
        b = mount - d * 1.3 + [0, -0.7, 0]
        if geo.near_segment(a, b, 0.3, skip=~self.solid):
            return self._reject("wall: lantern blocked")
        return mount, -d

    # -- placement ------------------------------------------------------------------------
    def plan(self, roadside=None):
        self.roadside = roadside
        geo = self.geo
        st = self.style
        for ri, ref in enumerate(self.refs):
            S = building_scores(geo, ref)
            z = zones(ref, S, st)
            self.stats.setdefault("scores", []).append(S)
            self.stats.setdefault("zones", []).append(z)
            n = len(ref.p)
            length = ref.s[-1] + (STATION if ref.closed else 0.0)
            # sections: runs of the same non-zero zone
            secs = []
            k = 0
            while k < n:
                if z[k] == 0:
                    k += 1
                    continue
                j = k
                while j < n and z[j] == z[k]:
                    j += 1
                secs.append((k, j, int(z[k])))
                k = j
            if ref.closed and len(secs) > 1 and secs[0][0] == 0 and secs[-1][1] == n and secs[0][2] == secs[-1][2]:
                a = secs.pop()
                secs[0] = (a[0] - n, secs[0][1], a[2])
            for si, (a, b, zone) in enumerate(secs):
                sec_id = len(self.stats["sections"])
                self.stats["sections"].append({"ref": ri, "s0": float(a * STATION), "s1": float(b * STATION),
                                               "zone": "city" if zone == 2 else "outskirts", "lamps": [0, 0],
                                               "wall": [0, 0]})
                for j, side in enumerate((-1, 1)):
                    s = a * STATION + (SPACING / 2 if side > 0 else 0.0) + 4.0
                    count = 0
                    while s < b * STATION - 2.0:
                        if self._place_one(ref, s % length if ref.closed else s, side, zone, sec_id, j):
                            count += 1
                        h = (int(s * 7.0) * 2654435761 + j * 97 + ri * 31) & 0xFFFF
                        s += SPACING + (h / 65535.0 - 0.5) * 2 * SPACING_JITTER
                    # (counts kept per section in stats)
        self._floods()
        return self.placed

    def _place_one(self, ref, s, side, zone, sec_id, j):
        n = len(ref.p)
        st = self.style
        name, colour = st["city"] if zone == 2 else st["outskirts"]
        if not self.roadside and zone == 2 and st["wall"] == "old" and self._try_wall(ref, s, side, zone, sec_id, j, colour):
            return True
        stations = (0.0, 3.0, -3.0, 6.0, -6.0, 9.0, -9.0)
        if self.roadside:
            stations = (0.0, STATION, -STATION, 2 * STATION, -2 * STATION, 3 * STATION, -3 * STATION)
        for ds in stations:
            ss = s + ds
            k = int(round(ss / STATION))
            if ref.closed:
                k %= n
            elif not 0 <= k < n:
                continue
            y_road = ref.p[k, 1]
            d_in = -side * ref.r[k]
            if self.roadside:
                # A wall flush with the road leaves no room for a freestanding post.
                # Try nearby stations on this side, then a facade fixture.
                radius = model(name, 0, colour).radius
                key = (ref, k, side, radius)
                if key not in self.shoulders:
                    self.shoulders[key] = self.roadside.shoulder(self.geo, ref, k, side, radius)
                lat = self.shoulders[key]
                if lat is None:
                    continue
                choices = [(lat, arm_for(name, radius))]
            else:
                edge = ref.edge(k, side)
                choices = []
                for extra in (0.0, 1.2, 2.5, 4.0, 6.0):
                    arm = arm_for(name, CLEARANCE + 0.3 + extra)
                    radius = model(name, 0, colour, arm).radius
                    choices.append((edge + side * (CLEARANCE + radius + extra), arm))
            for lat, arm in choices:
                mdl = model(name, 0, colour, arm)
                p = ref.point(k, lat)
                y = self.post_ok(mdl, p[0], p[2], y_road, d_in)
                if y is False or y is None:
                    continue
                lod = self._lod(p[0], p[2])
                if not self._accept(Placed(name, lod, colour, (p[0], y, p[2]), (d_in[0], 0.0, d_in[1]), KIND_STREET,
                                           GROUP_STREETS + 2 * sec_id + j, zone, ss, side, arm=arm)):
                    continue
                self.stats["sections"][sec_id]["lamps"][j] += 1
                return True
        # no room for a post: a lamp on the facade at the edge (city only)
        if zone == 2 and (self.roadside or st["wall"] != "old"):
            return self._try_wall(ref, s, side, zone, sec_id, j, colour)
        return False

    def _try_wall(self, ref, s, side, zone, sec_id, j, colour):
        n = len(ref.p)
        k = int(round(s / STATION)) % n if ref.closed else min(max(int(round(s / STATION)), 0), n - 1)
        w = self.wall_spot(ref, k, side, ref.p[k, 1])
        if not w:
            return False
        mount, normal = w
        if any(np.hypot(p.pos[0] - mount[0], p.pos[2] - mount[2]) < 9.0 for p in self.placed) or                 any(np.hypot(q[0] - mount[0], q[2] - mount[2]) < DUP_REACH for q in self.old_lamps):
            return self._reject("wall: other lamp")
        wname = "wall_old" if self.style["wall"] == "old" else "wall_modern"
        lod = self._lod(mount[0], mount[2])
        if not self._accept(Placed(wname, lod, colour, mount, normal, KIND_WALL, GROUP_STREETS + 2 * sec_id + j,
                                   zone, s, side)):
            return False
        self.stats["sections"][sec_id]["wall"][j] += 1
        return True

    def _accept(self, p):
        """Check the built mesh at car height against the racing lines."""
        mesh, _ = build_placed(p)
        pts = []
        for q, _n, _c, _k in mesh.polys:
            pts.extend(q)
            pts.extend((q[0] + q[t] + q[t + 1]) / 3.0 for t in range(1, len(q) - 1))
        pts = np.asarray(pts)
        clearance = SHOULDER_SAFE if self.roadside and p.kind == KIND_STREET else LINE_SAFE
        d, k = self.ltree.query(pts[:, [0, 2]], distance_upper_bound=clearance)
        hit = np.isfinite(d)
        if hit.any():
            dy = pts[hit, 1] - self.L[k[hit], 1]
            if np.any((dy > CAR_LOW) & (dy < CAR_HIGH)):
                return self._reject("mesh in reach")
        self.placed.append(p)
        return True

    def _lod(self, x, z):
        d, _ = self.ltree.query([x, z])
        return 0 if d < LOD_REACH[0] else (1 if d < LOD_REACH[1] else 2)

    # -- floodlights ------------------------------------------------------------------------
    def _mast_ok(self, x, z, y_road, height=18.0):
        geo = self.geo
        if self.roadside and self.roadside.correction(x, z, 0.6) is not None:
            return self._reject("flood: road or wall")
        y, _ = geo.ground(x, z, y_road, below=3.0, above=3.0)
        if y is None:
            return self._reject("flood: no ground")
        if not self.line_clear(x, z, y - 0.5, y + height, LINE_SAFE + 0.6):
            return self._reject("flood: racing line")
        r = 2.2
        ids = geo.query(x - r, z - r, x + r, z + r)
        if len(ids):
            ids = ids[(geo.hi[ids, 1] >= y - 0.5) & (geo.lo[ids, 1] <= y + height + 2.0) & self.solid[ids]]
        if geo.near_segment([x, y + 0.6, z], [x, y + height, z], 0.75, ids=ids[~self.no_up[ids]] if len(ids) else ids):
            return self._reject("flood: mast blocked")
        if geo.near_segment([x, y + height + 0.1, z], [x, y + height + 1.5, z], 1.9, ids=ids):
            return self._reject("flood: frame blocked")
        t, _ = geo.ray([x, y + 0.6, z], np.array([0.0, 1.0, 0.0]), height + 3.0, ids=ids)
        if t is not None:
            return self._reject("flood: overhead")
        for p in self.placed:
            if np.hypot(p.pos[0] - x, p.pos[2] - z) < (14.0 if p.kind == KIND_FLOOD else 3.5):
                return self._reject("flood: other")
        return y

    def _mast_near(self, ref, k, side, targets, label, lights_to=None, outward=(0.0, 2.0, 4.0, 7.0, 10.0, 14.0),
                   along=(0.0, 4.0, -4.0, 8.0, -8.0)):
        """A floodlight mast near station k on a side: its four floods aimed at `targets`, one
        light record per point of `lights_to` (default: one along the floods' mean aim)."""
        n = len(ref.p)
        for da in along:
            kk = k + int(round(da / STATION))
            kk = kk % n if ref.closed else min(max(kk, 0), n - 1)
            for extra in outward:
                lat = ref.edge(kk, side) + side * (CLEARANCE + 0.6 + extra)
                p = ref.point(kk, lat)
                y = self._mast_ok(p[0], p[2], ref.p[kk, 1])
                if y is False or y is None:
                    continue
                gid = GROUP_FLOODS + sum(1 for q in self.placed if q.kind == KIND_FLOOD)
                d_in = -side * ref.r[kk]
                mast = Placed("flood", self._lod(p[0], p[2]), "flood", (p[0], y, p[2]), (d_in[0], 0.0, d_in[1]),
                              KIND_FLOOD, gid, 3, float(kk * STATION), side, aim=[np.asarray(t, float) for t in targets])
                mast.lights_to = None if lights_to is None else [np.asarray(t, float) for t in lights_to]
                if not self._accept(mast):
                    continue
                self.stats.setdefault("floods", []).append(label)
                return True
        return False

    def _floods(self):
        ref = self.refs[0]
        n = len(ref.p)
        sites = []
        # start / finish: point 0 of the closed lines; the end of a finish leg (open lines that
        # end together: no fork)
        if self.closed:
            sf = np.mean([l[0] for l in self.lines], 0)
            sites.append(("start/finish", sf))
        else:
            ends = np.array([l[-1] for l in self.lines])
            if np.linalg.norm(ends[:, [0, 2]] - ends[:, [0, 2]].mean(0), axis=1).max() < 30.0:
                sites.append(("finish", ends.mean(0)))
        # stands: one site per stand cluster (stands within 40 m)
        clusters = []
        for lo, hi, V in self.stands:
            c = (lo + hi) / 2
            for cl in clusters:
                if np.linalg.norm(cl["c"][[0, 2]] - c[[0, 2]]) < 45.0:
                    cl["V"].append(V)
                    cl["c"] = np.concatenate(cl["V"]).mean(0)
                    break
            else:
                clusters.append({"c": c, "V": [V]})
        for cl in clusters:
            sites.append(("stand", cl["c"], np.concatenate(cl["V"])))
        for site in sites:
            label, c = site[0], np.asarray(site[1], float)
            d = np.linalg.norm(ref.p[:, [0, 2]] - c[[0, 2]], axis=1)
            k = int(np.argmin(d))
            if d[k] > 120.0:
                continue
            if label == "stand":
                V = site[2]
                dq = V[:, [0, 2]] - ref.p[k, [0, 2]]
                along = dq @ ref.t[k]
                lat = dq @ ref.r[k]
                side = 1 if np.median(lat) > 0 else -1
                ends = (along.min() - 6.0, along.max() + 6.0)
                # the crowd: the stand's centre (and the half towards each mast) at its mean
                # height; the road in front of it
                crowd = V.mean(0)
                crowd[1] = min(crowd[1], ref.p[k, 1] + 8.0)   # the people, not a stand's backdrop top
                for e in ends:
                    kk = k + int(round(e / STATION))
                    kk = kk % n if ref.closed else min(max(kk, 0), n - 1)
                    near_end = V[np.argmin(np.abs(along - e))]
                    half = 0.5 * (crowd + np.array([near_end[0], crowd[1], near_end[2]]))
                    road = ref.point(k, ref.edge(k, side) * 0.5)
                    tgt = [crowd, half, road, ref.point(kk, ref.edge(kk, side) * 0.5)]
                    self._mast_near(ref, kk, side, tgt, "stand", lights_to=[crowd, road])
            else:
                for side in (-1, 1):
                    for e in (-18.0, 18.0):
                        kk = k + int(round(e / STATION))
                        kk = kk % n if ref.closed else min(max(kk, 0), n - 1)
                        tgt = [ref.point(k, ref.edge(k, sd) * f) for sd, f in ((side, 0.7), (side, 0.25), (-side, 0.25),
                                                                                  (-side, 0.7))]
                        self._mast_near(ref, kk, side, tgt, label)


# ---------------------------------------------------------------------------------------------
# Emission (exporter vertex format) and lights

def _rotation(x_axis):
    """Columns: local x (towards the road), y up, z = x cross y (a rotation)."""
    x = np.asarray(x_axis, float)
    x = x / np.linalg.norm(x)
    y = np.array([0.0, 1.0, 0.0])
    z = np.cross(x, y)
    return np.stack([x, y, z], 1)


def build_placed(p):
    """(mesh in world space, lights in world space) of one placement."""
    lights = []
    if p.kind == KIND_FLOOD:
        mast, spots = flood_mast(p.lod)
        M = _rotation(p.x_axis)
        m = Mesh()
        m.extend(mast, M, p.pos)
        heads = Mesh()
        for spot, tgt in zip(spots, p.aim):
            c = M @ np.asarray(spot) + p.pos
            lights.append(flood_head(heads, c, tgt - c))
        m.extend(heads)
        # light records from the frame centre: one per target (stands: the crowd and the road in
        # front of it), else one along the floods' mean axis (start / finish)
        P = np.mean([l["centre"] for l in lights], 0)
        to = getattr(p, "lights_to", None)
        dirs = [t - P for t in to] if to else [np.mean([l["normal"] for l in lights], 0)]
        out = []
        for D in dirs:
            D = D / np.linalg.norm(D)
            A = np.cross([0.0, 1.0, 0.0], D)
            A /= np.linalg.norm(A) if np.linalg.norm(A) > 1e-6 else 1.0
            out.append({"pos": P + D * 0.02, "dir": D, "normal": D, "axis": A, "half": (1.6, 0.6),
                        "rgb": COLOURS["flood"], "kind": KIND_FLOOD})
        return m, out
    mdl = model(p.name, p.lod, p.colour, p.arm)
    M = _rotation(p.x_axis)
    m = Mesh()
    m.extend(mdl.mesh, M, p.pos)
    for l in mdl.lights:
        c = M @ l["centre"] + p.pos
        n = M @ l["normal"]
        a = M @ l["axis"]
        t = l["tilt"] or 0.0
        d = np.array([0.0, -1.0, 0.0]) * math.cos(t) + (M @ np.array([1.0, 0.0, 0.0])) * math.sin(abs(t))
        lights.append({"pos": c + n * 0.02, "dir": d / np.linalg.norm(d), "normal": n, "axis": a,
                       "half": l["half"], "rgb": l["rgb"], "kind": p.kind})
    return m, lights


def emit(mesh, out_v, out_i):
    """Appends a world-space mesh in the exporter's vertex format; returns the triangle count."""
    tris = 0
    for pts, nl, rgb, kind in mesh.polys:
        g = np.zeros(3)
        for j in range(1, len(pts) - 1):
            g += np.cross(pts[j] - pts[0], pts[j + 1] - pts[0])
        gn = g / (np.linalg.norm(g) or 1.0)
        start = len(out_v)
        for j, p in enumerate(pts):
            n = gn if nl is None else nl[j] / (np.linalg.norm(nl[j]) or 1.0)
            pp = tuple(float(c) for c in p)
            nn = tuple(float(c) for c in n)
            if kind == "lens":
                out_v.append((pp, nn, (0.0, 0.0), rgba(rgb), P_PACK, NO_TEXTURE, LENS_FLAGS))
            else:
                out_v.append((pp, nn, (0.0, 0.0), rgba(baked(rgb, n)), P_FLAT, 0, 0))
        for t in range(1, len(pts) - 1):
            out_i += [start, start + t, start + t + 1]
        tris += len(pts) - 2
    return tris


def light_throw(geo, lights, reach=60.0):
    """Distance along each light's axis to the first surface (the road or pavement it lights),
    and the light's cone, range and gain for the engine: the range grows with the height (the
    shader's falloff 1 / (1 + 25 (d / range)^2) then gives every pool the same foot), the gain
    sets the brightness there (with the engine's throw factor, ScreamerScene::LoadFixtureLights)."""
    for l in lights:
        t, _ = geo.ray(np.asarray(l["pos"], float), np.asarray(l["dir"], float), reach)
        l["throw"] = float(t) if t is not None else 0.0
        cone, k, lo, hi, gain = LIGHT_SPECS.get(l.get("kind", KIND_STREET), LIGHT_SPECS[KIND_STREET])
        thr = l["throw"] if l["throw"] > 0 else 8.0
        l["cone"], l["range"], l["gain"] = cone, float(min(max(k * thr, lo), hi)), gain


def write_lights(path, lights):
    """<track>_lights.bin: SCFX v1 with 96-byte records. The first 80 bytes are exactly those
    of tools/props3d.py write_lights (pos, dir, normal, axis, half, rgba, group, throw, pad[3]);
    then u32 kind (0 tunnel fixture, 1 street lamp, 2 wall lamp, 3 floodlight), float cone
    (outer half angle, degrees; 0 = the engine's default), float range (m; 0 = default),
    float gain (intensity factor; 0 = 1). Readers step by the record size in the header (the
    engine reads the first 68 bytes on builds without the street-lamp hook). No lights: the
    file is removed (no stale list)."""
    if not lights:
        if os.path.exists(path):
            os.remove(path)
        return
    with open(path, "wb") as f:
        f.write(b"SCFX" + struct.pack("<3I", 1, len(lights), RECORD_SIZE))
        for l in lights:
            r, g, b = (int(c) for c in l["rgb"])
            kind = int(l.get("kind", KIND_TUNNEL))
            cone, rng, gain = (float(l.get(x, 0.0)) for x in ("cone", "range", "gain"))
            f.write(struct.pack("<14f2I4f", *[float(c) for c in l["pos"]], *[float(c) for c in l["dir"]],
                                *[float(c) for c in l["normal"]], *[float(c) for c in l["axis"]],
                                *[float(c) for c in l["half"]], r | (g << 8) | (b << 16) | (255 << 24),
                                int(l.get("group", 0)), float(l.get("throw", 0.0)), 0.0, 0.0, 0.0))
            f.write(struct.pack("<I3f", kind, cone, rng, gain))


def read_lights(path):
    """Inverse of write_lights; also reads props3d's 80-byte records (kind 0)."""
    data = open(path, "rb").read()
    if data[:4] != b"SCFX":
        raise ValueError("not a lights file: %s" % path)
    version, count, size = struct.unpack_from("<3I", data, 4)
    out = []
    for k in range(count):
        o = 16 + k * size
        v = struct.unpack_from("<14f2If", data, o)
        l = {"pos": np.array(v[0:3]), "dir": np.array(v[3:6]), "normal": np.array(v[6:9]), "axis": np.array(v[9:12]),
             "half": v[12:14], "rgb": (v[14] & 255, (v[14] >> 8) & 255, (v[14] >> 16) & 255), "group": v[15],
             "throw": v[16], "kind": KIND_TUNNEL, "cone": 0.0, "range": 0.0, "gain": 0.0}
        if size >= 96:
            kind, cone, rng, gain = struct.unpack_from("<I3f", data, o + 80)
            l.update(kind=kind, cone=cone, range=rng, gain=gain)
        out.append(l)
    return out


# ---------------------------------------------------------------------------------------------
# Exporter hook

def _atlas_from_mats(mats):
    mlb, pal = mats.mlb, mats.pal
    lut = np.array([[pal[k * 3], pal[k * 3 + 1], pal[k * 3 + 2], 0 if k == 0 else 255] for k in range(256)], np.uint8)
    buf = np.frombuffer(mlb, np.uint8)

    def atlas_rgba(b, w, h):
        vv, uu = np.mgrid[0:h, 0:w]
        a = b + vv * 256 + uu
        if a.max() >= len(buf):
            return None
        return lut[buf[a]]
    return atlas_rgba


def geo_from_lists(out_v, out_i, extra_i=()):
    """TrackGeo from the exporter's vertex tuples and index lists (track part + extra ranges)."""
    idx = np.asarray(list(out_i) + list(extra_i), np.int64).reshape(-1, 3)
    if not len(idx):
        return None
    used = np.unique(idx)
    remap = np.zeros(int(used.max()) + 1, np.int64)
    remap[used] = np.arange(len(used))
    P = np.array([out_v[k][0] for k in used], np.float64)
    col = np.array([out_v[k][3] for k in used], np.uint64)
    pat = np.array([out_v[k][4] for k in used], np.uint64)
    base = np.array([out_v[k][5] & 0xFFFFFFFF for k in used], np.uint64)
    size = np.array([out_v[k][6] & 0xFFFFFFFF for k in used], np.uint64)
    uv = np.array([out_v[k][2] for k in used], np.float64)
    t = remap[idx]
    v0 = t[:, 0]
    geo = TrackGeo(P[t], pat[v0].astype(np.uint32), base[v0].astype(np.uint32), size[v0].astype(np.uint32),
                   (col[v0] >> np.uint64(24)).astype(np.uint32))
    geo.uv = uv[t]   # texel coordinates of each triangle's corners (material_classes' density)
    return geo


def lamp_set(geo, lines, track, objects=None, inst=None, log=print, mats=None, roadside=None):
    """Plans and builds the lamps of a track: (planner, [(placement, world mesh, lights)])."""
    pl = Planner(geo, lines, track, objects, inst, log, mats)
    out = []
    for p in pl.plan(roadside):
        mesh, ls = build_placed(p)
        for l in ls:
            l["group"] = p.group
        out.append((p, mesh, ls))
    light_throw(geo, [l for _, _, ls in out for l in ls])
    return pl, out


def summary(pl, built):
    """Counts per model (placements / triangles), sections, lights."""
    by = {}
    for p, mesh, _ in built:
        v = by.setdefault(p.name, [0, 0])
        v[0] += 1
        v[1] += mesh.tris()
    secs = pl.stats["sections"]
    return {"lamps": len(built), "lights": sum(len(ls) for _, _, ls in built),
            "triangles": sum(m.tris() for _, m, _ in built), "by_model": by,
            "city_m": sum(s["s1"] - s["s0"] for s in secs if s["zone"] == "city"),
            "outskirts_m": sum(s["s1"] - s["s0"] for s in secs if s["zone"] == "outskirts"),
            "sections": len(secs), "floods": len(pl.stats.get("floods", [])),
            "wall": sum(1 for p, _, _ in built if p.kind == KIND_WALL)}


def write_meta(path, pl, built, track):
    """<track>_lamps.json (local, for previews and reports): sections with their edge points,
    placements, counts."""
    import json
    secs = []
    for sec in pl.stats["sections"]:
        ref = pl.refs[sec["ref"]]
        n = len(ref.p)
        edge = []
        for k in range(int(sec["s0"] / STATION), int(sec["s1"] / STATION), 2):
            kk = k % n
            for side in (-1, 1):
                edge.append([round(float(c), 2) for c in ref.point(kk, ref.edge(kk, side))])
        secs.append(dict(sec, edge=edge))
    data = {"track": track, "summary": summary(pl, built), "sections": secs,
            "placements": [{"model": p.name, "lod": p.lod, "kind": p.kind, "group": p.group, "zone": int(p.zone),
                            "pos": [round(float(c), 3) for c in p.pos], "side": p.side, "s": round(float(p.s), 1),
                            "tris": m.tris()} for p, m, _ in built],
            "rejected": pl.stats["rejected"]}
    with open(path, "w") as f:
        json.dump(data, f, indent=1)


def add_street_lamps(objects, inst, mats, out_v, out_i, lines, track, lights_path=None, fixture_lights=(),
                     extra_i=(), meta_path=None, log=print, roadside=None):
    """Exporter hook: lamps and floodlights of the city sections appended to the track part
    (out_v / out_i), their lights written with the tunnel fixtures' (fixture_lights) to
    lights_path. extra_i: more triangles to keep clear of (the classic plants, emitted later).
    Returns a one-line summary."""
    import time
    t0 = time.time()
    geo = geo_from_lists(out_v, out_i, extra_i) if lines else None
    if geo is None:
        if lights_path:
            write_lights(lights_path, list(fixture_lights))
        return "no racing lines" if not lines else "no track"
    geo.cls = material_classes(geo, _atlas_from_mats(mats), (track or "").upper(), mlb=mats.mlb)
    pl, built = lamp_set(geo, lines, track, objects, inst, log, mats, roadside)
    for _, mesh, _ in built:
        emit(mesh, out_v, out_i)
    lights = [l for _, _, ls in built for l in ls]
    if lights_path:
        write_lights(lights_path, [dict(l, kind=KIND_TUNNEL) for l in fixture_lights] + lights)
    if meta_path:
        write_meta(meta_path, pl, built, track)
    sm = summary(pl, built)
    return "%d lamps (%s), %d lights, %d triangles; city %.0f m, outskirts %.0f m in %d sections; %.1f s" % (
        sm["lamps"], ", ".join("%s %d / %d tris" % (k, v[0], v[1]) for k, v in sorted(sm["by_model"].items())),
        sm["lights"], sm["triangles"], sm["city_m"], sm["outskirts_m"], sm["sections"], time.time() - t0)
