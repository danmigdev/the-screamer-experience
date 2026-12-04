r"""Waterfalls: the original's animated water textures drawn by the engine's waterfall shaders
(Scene.hlsl: pattern 10 falling sheet, pattern 11 plunge pool), and a plunge pool at the foot
of every fall. Called by tools/export_track.py (every export: the original tracks, the
generated tracks and route legs through tools/track_builder.py, Screamer 2 through
tools/s2/s2_export.py); numpy only.

What the original does (verified in STARTH.EXE, see docs/plans/*_waterfalls.md):
  * a material record holds several texture frames (MLB: frame count, flat colour, frame texel
    offsets); the span fillers pick one per face as
        frame = frames * phase >> 14,   texels = record[8 + 4 * frame]
    (0x0CDBB4, 0x0D5C42, 0x0DCA68);
  * phase = the placement's word +0x20 >> 2, or for scenery (word -1) the global clock
    [0x12153C] & 0x3FFF (sub_08ADAC). The clock (sub_01FC38) is 65535 * a sawtooth that
    advances 0.3 per second of smoothed frame time: the low 14 bits wrap 1.2 times a second, so
    every animated scenery texture runs through all its frames in 0.83 s.
  * Screamer 1 MAP2: material 0x730 (type 64, 22 frames of 151 x 151: water flowing down a
    rock face, the rock still) on the fall a2mcasc (12 faces, 47 m high, 38 m wide) and the
    cascade in front of its foot a1mriv (4 faces, 14 m), a looping "watfall" sound on an
    invisible animation object (MAP2DAT.DTR ANIMATIONS: akknulla on spline 1 of MAP2ANM.SPL,
    at the foot). Screamer 2 Columbia: material 0x7A0 (type 64, 23 frames of 51 x 91, white
    water) on a(04casc (one 47 m sheet), the same frame selection in its STARTH.EXE.

What is exported here:
  * A water material: a multi-frame record whose changing texels are light and stay light in
    every frame (water, not a waving chequered flag or a sign). Per texel its share of water
    (the texels that change between frames) goes into the atlas alpha of frame 0:
        0 = transparent (palette index 0 of type 64), 255 = rock, 255 - 127 * water for water
    (128..254: every reader that thresholds alpha at 128 still sees an opaque texel).
  * Faces of a water material in a group that has standing faces (|n.y| < 0.8) become pattern 10
    (a water material only lying flat, such as MAP5's sea, is left as it was). Per vertex
    colour of a falling sheet (pattern 10):
        R  depth below the lip of its sheet, 0..80 m       G  drop of the sheet (lip to pool)
        B  metres per u unit across the sheet, 0..0.5      A  0x80 | seed (never the ground
                                                              fill's 254)
  * Plunge pool (pattern 11, layer 1): a water surface at the foot of each fall, flooded on a
    0.5 m grid from where the water lands over ground lower than the water level, stopped by
    walls and rock (steep opaque faces) and by distance; its edges tuck under the walls and
    the rising ground. uv = the outward flow direction (unit, track frame); colour
        R  distance to where the water lands, 0..32 m      G  distance to an open edge, 0..8 m
        B  drop of the fall, 0..80 m                       A  0x80 | seed
    texBase = texSize = 0 (no atlas texels).
  * A sheet whose foot stays above the pool is carried down to it (a strip under its water).

    python tools\waterfalls.py survey MLB COL          classify every multi-frame material
    python tools\waterfalls.py mask MLB COL MAT OUT.png  frames, mean and water mask of one
"""

import math
import os
import struct
import sys

import numpy as np

PATTERN_OPAQUE = 5
PATTERN_ALPHA = 6
PATTERN_WATERFALL = 10
PATTERN_POOL = 11
DEPTH_RANGE = 80.0   # m: fall depth and drop, colour 0..255
ACROSS_RANGE = 0.5   # m per u unit (u = 0..255 over a material)
LANDING_RANGE = 32.0  # m: pool distance to where the water lands
SHORE_RANGE = 8.0    # m: pool distance to an open edge
TAG = 0x80           # vertex colour alpha: 0x80 | seed
POOL_LAYER = 1       # depth layer of the pool (pattern bits 8..13): wins against coplanar ground
CELL = 0.5           # m: pool grid
POOL_DEPTH = 0.35    # m: water level above the floor where the water lands
STEEP_NY = 0.8       # |n.y| below this: a standing face (sheet), else lying (pool / stream)


def material_frames(mlb, off):
    """(type, max u, max v, [frame texel offsets]) of the material at byte `off`, or None."""
    if off < 0 or off + 16 > len(mlb):
        return None
    mtype, rec, w, h = struct.unpack_from("<4i", mlb, off)
    if mtype == 128 or rec <= 0 or rec + 12 > len(mlb) or not (0 <= w < 256 and 0 <= h < 512):
        return None
    n = struct.unpack_from("<i", mlb, rec)[0]
    if not 1 <= n <= 128 or rec + 8 + 4 * n > len(mlb):
        return None
    bases = list(struct.unpack_from("<%di" % n, mlb, rec + 8))
    if any(b < 0 or b + h * 256 + w >= len(mlb) for b in bases):
        return None
    return mtype, w, h, bases


def _frames(mlb, w, h, bases):
    a = np.frombuffer(mlb, np.uint8)
    rows = np.arange(h + 1)[:, None] * 256 + np.arange(w + 1)[None, :]
    return np.stack([a[b + rows] for b in bases])  # frames x (h+1) x (w+1) palette indices


def _box3(m):
    """3 x 3 box mean (edges clamped)."""
    p = np.pad(m.astype(np.float32), 1, mode="edge")
    return sum(p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9.0


def classify(mlb, pal, off):
    """Water analysis of one material: dict(mtype, frames, w, h, base, mask (h+1, w+1) float32
    water share 0..1, opaque bool, water texels, why) or None (not a multi-frame material)."""
    mf = material_frames(mlb, off)
    if mf is None:
        return None
    mtype, w, h, bases = mf
    distinct = len(set(bases))
    res = {"mtype": mtype, "frames": len(bases), "distinct": distinct, "w": w, "h": h, "base": bases[0]}
    if distinct < 6:
        res["why"] = "fewer than 6 distinct frames"
        return res
    idx = _frames(mlb, w, h, bases)
    palf = np.asarray(pal[:768], np.float32).reshape(256, 3) / 255.0
    rgb = palf[idx]                                  # F x H x W x 3
    lum = rgb.mean(axis=3)
    opaque = idx[0] != 0 if mtype == 64 else np.ones(idx[0].shape, bool)
    changed = (idx != idx[0:1]).mean(axis=0)         # share of frames differing from frame 0
    std = lum.std(axis=0)
    mean = rgb.mean(axis=0)
    mx, mn = mean.max(axis=2), mean.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    animated = ((std > 0.02) | (changed > 0.3)) & opaque
    # Water stays light in every frame (a chequered flag goes black), is pale and not warm.
    waterish = animated & (lum.min(axis=0) > 0.3) & (lum.mean(axis=0) > 0.45) & (sat < 0.45) & \
        (mean[..., 2] >= mean[..., 0] - 0.03)
    share = _box3(waterish) * opaque
    mask = np.clip((share - 0.2) / 0.6, 0.0, 1.0)  # majority of the 3 x 3 neighbourhood
    n_open = int(opaque.sum())
    n_water = int((mask > 0.5).sum())
    res.update(mask=mask.astype(np.float32), opaque=opaque, water=n_water, opaque_texels=n_open,
               animated=int(animated.sum()))
    if n_water < 60 or n_water < 0.1 * max(n_open, 1):
        res["why"] = "too little water (%d of %d texels)" % (n_water, n_open)
    elif n_water < 0.6 * max(int(animated.sum()), 1):
        res["why"] = "animated texels mostly not water-coloured (%d of %d)" % (n_water, int(animated.sum()))
    else:
        res["why"] = None
    return res


class WaterMaterials:
    """Water analysis per material offset of a track's .MLB (cached); keys by the exporter's
    (texBase, texSize) of frame 0."""

    def __init__(self, mlb, pal):
        self.mlb, self.pal = mlb, pal
        self._by_off = {}

    def water(self, off):
        if off not in self._by_off:
            self._by_off[off] = classify(self.mlb, self.pal, off)
        r = self._by_off[off]
        return r if r is not None and r.get("why") is None else None

    def by_key(self, offsets):
        out = {}
        for off in offsets:
            r = self.water(off)
            if r is not None:
                out[(r["base"], (r["w"] & 0xFFFF) | (r["h"] << 16))] = (off, r)
        return out


# ---- geometry ---------------------------------------------------------------------------------

def _unit(v):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def _texel_mask(info, uv):
    """Water share at normalised uvs (n x 2, 0..255 over the material), nearest texel."""
    w, h = info["w"], info["h"]
    tu = np.clip(np.floor(uv[:, 0] * (w + 1) / 256.0), 0, w).astype(np.int64)
    tv = np.clip(np.floor(uv[:, 1] * (h + 1) / 256.0), 0, h).astype(np.int64)
    return info["mask"][tv, tu], info["opaque"][tv, tu]


def _components(tris, pos):
    """Connected triangle groups (shared corner positions, 1 cm)."""
    key = np.round(pos[tris.reshape(-1)] * 100.0).astype(np.int64)
    _, corner = np.unique(key, axis=0, return_inverse=True)
    corner = corner.reshape(-1, 3)
    parent = list(range(len(tris)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    first = {}
    for t in range(len(tris)):
        for c in corner[t]:
            c = int(c)
            if c in first:
                ra, rb = find(t), find(first[c])
                if ra != rb:
                    parent[ra] = rb
            else:
                first[c] = t
    groups = {}
    for t in range(len(tris)):
        groups.setdefault(find(t), []).append(t)
    return list(groups.values())


def _samples(P, UV, info, spacing=0.5):
    """Water sample points on triangles: (points, water share, triangle index)."""
    out_p, out_w, out_t = [], [], []
    for t in range(len(P)):
        a, b, c = P[t]
        size = max(np.linalg.norm(b - a), np.linalg.norm(c - a), np.linalg.norm(c - b))
        n = int(min(max(math.ceil(size / spacing), 1), 160))
        i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
        keep = i + j <= n
        wa, wb = (i[keep] + 1.0 / 3.0) / (n + 1.0), (j[keep] + 1.0 / 3.0) / (n + 1.0)
        wc = 1.0 - wa - wb
        p = wa[:, None] * a + wb[:, None] * b + wc[:, None] * c
        uv = wa[:, None] * UV[t, 0] + wb[:, None] * UV[t, 1] + wc[:, None] * UV[t, 2]
        m, _ = _texel_mask(info, uv)
        out_p.append(p)
        out_w.append(m)
        out_t.append(np.full(len(p), t))
    return np.concatenate(out_p), np.concatenate(out_w), np.concatenate(out_t)


class _Terrain:
    """Ground under points: the highest lying face (|n.y| >= 0.5, not water) below a ceiling."""

    def __init__(self, P, cell=4.0):
        self.P = P
        lo = P[:, :, [0, 2]].min(axis=1)
        hi = P[:, :, [0, 2]].max(axis=1)
        self.cell = cell
        self.origin = lo.min(axis=0) - cell
        self.grid = {}
        a = np.floor((lo - self.origin) / cell).astype(np.int64)
        b = np.floor((hi - self.origin) / cell).astype(np.int64)
        for t in range(len(P)):
            for x in range(a[t, 0], b[t, 0] + 1):
                for z in range(a[t, 1], b[t, 1] + 1):
                    self.grid.setdefault((x, z), []).append(t)

    def height(self, x, z, ceiling):
        k = tuple(np.floor((np.array([x, z]) - self.origin) / self.cell).astype(np.int64))
        best = None
        for t in self.grid.get(k, ()):
            a, b, c = self.P[t]
            d = (b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])
            if abs(d) < 1e-9:
                continue
            u = ((x - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (z - a[2])) / d
            v = ((b[0] - a[0]) * (z - a[2]) - (x - a[0]) * (b[2] - a[2])) / d
            if u < -1e-6 or v < -1e-6 or u + v > 1 + 1e-6:
                continue
            y = a[1] + u * (b[1] - a[1]) + v * (c[1] - a[1])
            if y <= ceiling and (best is None or y > best):
                best = y
        return best


def _barrier_cells(Pw, level, x0, z0, nx, nz):
    """Grid cells crossed by standing faces at the water level (supercover of the cut)."""
    blocked = np.zeros((nz, nx), bool)
    for a, b, c in Pw:
        ys = (a[1] - level, b[1] - level, c[1] - level)
        if min(ys) > 0 or max(ys) < 0:
            continue
        pts = []
        for p, q, yp, yq in ((a, b, ys[0], ys[1]), (b, c, ys[1], ys[2]), (c, a, ys[2], ys[0])):
            if (yp <= 0 <= yq or yq <= 0 <= yp) and yp != yq:
                s = yp / (yp - yq)
                pts.append(p + (q - p) * s)
        if len(pts) < 2:
            continue
        p, q = pts[0], pts[1]
        steps = int(max(abs(q[0] - p[0]), abs(q[2] - p[2])) / (CELL * 0.2)) + 2
        for s in np.linspace(0.0, 1.0, steps):
            x = p[0] + (q[0] - p[0]) * s
            z = p[2] + (q[2] - p[2]) * s
            i, k = int((x - x0) / CELL), int((z - z0) / CELL)
            if 0 <= i < nx and 0 <= k < nz:
                blocked[k, i] = True
    return blocked


def _bfs(start_mask, passable):
    """4-connected distance (cells) from start cells through passable cells (-1 unreached)."""
    nz, nx = passable.shape
    dist = np.full((nz, nx), -1, np.int32)
    frontier = list(zip(*np.nonzero(start_mask & passable)))
    for k, i in frontier:
        dist[k, i] = 0
    d = 0
    while frontier:
        d += 1
        nxt = []
        for k, i in frontier:
            for dk, di in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                kk, ii = k + dk, i + di
                if 0 <= kk < nz and 0 <= ii < nx and passable[kk, ii] and dist[kk, ii] < 0:
                    dist[kk, ii] = d
                    nxt.append((kk, ii))
        frontier = nxt
    return dist


def _dist_to(mask):
    """Euclidean-ish (chamfer 3-4) distance in cells to the nearest True cell."""
    nz, nx = mask.shape
    d = np.where(mask, 0.0, 1e9)
    for _ in range(2):
        for k in range(nz):
            for i in range(nx):
                v = d[k, i]
                if k > 0:
                    v = min(v, d[k - 1, i] + 1.0)
                    if i > 0:
                        v = min(v, d[k - 1, i - 1] + 1.4142)
                    if i + 1 < nx:
                        v = min(v, d[k - 1, i + 1] + 1.4142)
                if i > 0:
                    v = min(v, d[k, i - 1] + 1.0)
                d[k, i] = v
        for k in range(nz - 1, -1, -1):
            for i in range(nx - 1, -1, -1):
                v = d[k, i]
                if k + 1 < nz:
                    v = min(v, d[k + 1, i] + 1.0)
                    if i > 0:
                        v = min(v, d[k + 1, i - 1] + 1.4142)
                    if i + 1 < nx:
                        v = min(v, d[k + 1, i + 1] + 1.4142)
                if i + 1 < nx:
                    v = min(v, d[k, i + 1] + 1.0)
                d[k, i] = v
    return d


def _byte(v, rng):
    return int(max(0, min(255, round(v / rng * 255.0))))


def apply(vertices, indices, first, water_keys, log=print):
    """Turns the water faces of the track part (indices[first:]) into waterfall sheets and adds
    a plunge pool at the foot of each fall. vertices: exporter tuples (pos, normal, uv, colour,
    pattern, texBase, texSize); water_keys: {(texBase, texSize): (material offset, analysis)}.
    Returns ({atlas texel address: alpha}, summary text)."""
    if not water_keys:
        return {}, "no water materials"
    nv = len(vertices)
    pat = np.fromiter((v[4] for v in vertices), np.uint32, nv)
    base = np.fromiter((v[5] for v in vertices), np.uint32, nv)
    size = np.fromiter((v[6] for v in vertices), np.uint32, nv)
    tri = np.asarray(indices[first:], np.int64).reshape(-1, 3)
    if len(tri) == 0:
        return {}, "no track triangles"
    v0 = tri[:, 0]
    key = (base[v0].astype(np.uint64) << np.uint64(32)) | size[v0].astype(np.uint64)
    wanted = np.array([(b << 32) | s for b, s in water_keys], np.uint64)
    cand = np.nonzero(np.isin(pat[v0] & 0xFF, (PATTERN_ALPHA, PATTERN_OPAQUE)) & np.isin(key, wanted))[0]
    # Alpha of the frame-0 texels of the materials whose faces become falls (only those: a water
    # material left as it was, such as MAP5's animated sea, keeps its texels untouched).
    patches = {}
    converted = set()

    def patch(b, s):
        if (b, s) in converted:
            return
        converted.add((b, s))
        info = water_keys[(b, s)][1]
        a = np.where(info["opaque"], 255 - np.round(127.0 * info["mask"]), 0).astype(np.int64)
        for v in range(info["h"] + 1):
            for u in range(info["w"] + 1):
                patches[b + v * 256 + u] = int(a[v, u])
    if len(cand) == 0:
        return patches, "water materials %d, no faces" % len(water_keys)
    pos = np.array([vertices[i][0] for i in range(nv)], np.float64)

    sheets_done, sheet_tris, pool_tris = 0, 0, 0
    sites = []  # per sheet: dict(points of landing, normal, lip, foot, tris)
    seed = 0
    used_vertices = set()
    for group in _components(tri[cand], pos):
        T = tri[cand[group]]
        P = pos[T]
        nrm = _unit(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]))
        standing = np.abs(nrm[:, 1]) < STEEP_NY
        if not standing.any():
            continue  # a lying stream of a water material: left as it was
        UV = np.array([[vertices[i][2] for i in t] for t in T], np.float64)
        info = water_keys[(int(base[T[0, 0]]), int(size[T[0, 0]]))][1]
        sp, sw, st = _samples(P[standing], UV[standing], info)
        wet = sw >= 0.5
        if wet.sum() < 4:
            continue
        lip = float(sp[wet, 1].max())
        foot = float(sp[wet, 1].min())
        # Outward (visible side) horizontal normal: the face normals (cross(p1 - p0, p2 - p0)
        # = the visible side, clockwise front), area weighted over the water.
        area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
        nh = (nrm[standing] * area[standing, None]).sum(axis=0)
        nh[1] = 0.0
        nh = nh / max(np.linalg.norm(nh), 1e-9)
        tangent = np.array([nh[2], 0.0, -nh[0]])
        # Landing line: the lowest water sample per 1 m across the sheet, where the water reaches
        # the foot (near the sides the band can end higher up: not where it lands).
        across = sp[wet] @ tangent
        bins = np.floor((across - across.min()) / 1.0).astype(np.int64)
        landing = []
        for bidx in np.unique(bins):
            sel = np.nonzero(bins == bidx)[0]
            k = sel[np.argmin(sp[wet][sel, 1])]
            if sp[wet][k, 1] <= foot + max(1.5, 0.12 * (lip - foot)):
                landing.append(sp[wet][k])
        landing = np.array(landing)
        # Metres per u unit: horizontal edge length over its du (median of the edges).
        ratios = []
        for t in range(len(T)):
            for e0, e1 in ((0, 1), (1, 2), (2, 0)):
                du = abs(UV[t, e1, 0] - UV[t, e0, 0])
                if du > 8.0:
                    dp = P[t, e1] - P[t, e0]
                    ratios.append(abs(dp @ tangent) / du)
        scale = float(np.median(ratios)) if ratios else 0.15
        sites.append({"key": (int(base[T[0, 0]]), int(size[T[0, 0]])),
                      "T": T, "P": P, "UV": UV, "standing": standing, "nh": nh, "tangent": tangent,
                      "lip": lip, "foot": foot, "landing": landing, "scale": scale, "info": info,
                      "seed": seed, "width": float(across.max() - across.min())})
        seed += 1

    if not sites:
        return patches, "water materials %d, %d faces, no falling water" % (len(water_keys), len(cand))

    # Sites: sheets whose landing lines come within 8 m share one pool.
    group_of = list(range(len(sites)))
    for a in range(len(sites)):
        for b in range(a + 1, len(sites)):
            la, lb = sites[a]["landing"], sites[b]["landing"]
            d = np.min(np.linalg.norm((la[:, None, [0, 2]] - lb[None, :, [0, 2]]), axis=2))
            if d < 8.0:
                ga, gb = group_of[a], group_of[b]
                group_of = [ga if g == gb else g for g in group_of]

    # Ground and walls near the falls (everything of the track part except the water faces).
    allP = pos[tri]
    alln = _unit(np.cross(allP[:, 1] - allP[:, 0], allP[:, 2] - allP[:, 0]))
    water_tri = np.zeros(len(tri), bool)
    water_tri[cand] = True
    pat_t = pat[v0] & 0xFF
    shade_t = (pat[v0] >> 14) & 1
    summary = []
    new_v, new_i = [], []
    for g in sorted(set(group_of)):
        members = [sites[k] for k in range(len(sites)) if group_of[k] == g]
        land = np.concatenate([m["landing"] for m in members])
        lo = land[:, [0, 2]].min(axis=0)
        hi = land[:, [0, 2]].max(axis=0)
        width = max(m["width"] for m in members)
        drop = max(m["lip"] for m in members) - min(m["foot"] for m in members)
        radius = float(np.clip(0.35 * width + 0.15 * drop, 5.0, 16.0))
        x0, z0 = lo[0] - radius - 2.0, lo[1] - radius - 2.0
        x1, z1 = hi[0] + radius + 2.0, hi[1] + radius + 2.0
        near = (allP[:, :, 0].max(axis=1) > x0) & (allP[:, :, 0].min(axis=1) < x1) & \
               (allP[:, :, 2].max(axis=1) > z0) & (allP[:, :, 2].min(axis=1) < z1)
        ground = near & (np.abs(alln[:, 1]) >= 0.5) & ~water_tri & (pat_t != PATTERN_POOL) & (shade_t == 0)
        # Walls: standing opaque faces and the falls themselves (their rock, and the cliff behind
        # the water); the pool starts 0.75 m in front of the water.
        walls = near & (np.abs(alln[:, 1]) < 0.5) & (shade_t == 0) & (pat_t != 9) & \
            ((pat_t != PATTERN_ALPHA) | water_tri)
        terrain = _Terrain(allP[ground]) if ground.any() else None
        # Floor where the water lands (the highest ground under the landing points, below them).
        floors = []
        for p in land:
            h = terrain.height(p[0], p[2], p[1] + 1.0) if terrain else None
            floors.append(p[1] if h is None else h)
        floor = float(np.median(floors))
        level = floor + POOL_DEPTH
        nx, nz = int((x1 - x0) / CELL) + 1, int((z1 - z0) / CELL) + 1
        cx = x0 + (np.arange(nx) + 0.5) * CELL
        cz = z0 + (np.arange(nz) + 0.5) * CELL
        height = np.full((nz, nx), np.nan)
        for k in range(nz):
            for i in range(nx):
                h = terrain.height(cx[i], cz[k], level + 2.0) if terrain else None
                if h is not None:
                    height[k, i] = h
        blocked = _barrier_cells(allP[walls], level + 0.02, x0, z0, nx, nz)
        # Distance to the landing lines (cells), seeds 0.75 m in front of them.
        landing_cells = np.zeros((nz, nx), bool)
        seeds = np.zeros((nz, nx), bool)
        for m in members:
            for p in m["landing"]:
                for off, arr in ((0.0, landing_cells), (0.75, seeds)):
                    q = p + m["nh"] * off
                    i, k = int((q[0] - x0) / CELL), int((q[2] - z0) / CELL)
                    if 0 <= i < nx and 0 <= k < nz:
                        arr[k, i] = True
        to_landing = _dist_to(landing_cells) * CELL
        low = ~np.isnan(height) & (np.nan_to_num(height, nan=1e9) < level - 0.02)
        passable = low & ~blocked & (to_landing <= radius)
        reach = _bfs(seeds, passable)
        wet = reach >= 0
        if wet.sum() < 4:
            summary.append("site %d: no room for a pool (floor %.2f m)" % (g, floor))
            continue
        # Edges: under a wall or rising ground the surface runs on one cell (hidden), at the
        # distance limit or over no ground it is an open edge (faded by the shader).
        region = wet.copy()
        open_edge = np.zeros_like(wet)
        for k, i in zip(*np.nonzero(wet)):
            for dk, di in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                kk, ii = k + dk, i + di
                if not (0 <= kk < nz and 0 <= ii < nx):
                    open_edge[k, i] = True
                    continue
                if wet[kk, ii]:
                    continue
                hidden = blocked[kk, ii] or (not np.isnan(height[kk, ii]) and height[kk, ii] >= level - 0.02)
                if hidden and to_landing[kk, ii] <= radius + 1.0:
                    region[kk, ii] = True
                else:
                    open_edge[k, i] = True
        shore = _dist_to(open_edge) * CELL
        if os.environ.get("WATERFALLS_DEBUG"):
            _debug_grid(os.environ["WATERFALLS_DEBUG"], g, height, level, blocked, wet, region, seeds, landing_cells)
        # Corner grid of the region's cells.
        corner_id = {}
        outward = np.zeros(3)
        for m in members:
            outward += m["nh"]
        outward /= max(np.linalg.norm(outward), 1e-9)
        sseed = members[0]["seed"]
        tag = TAG | (sseed & 0x3F)

        def corner(k, i):
            if (k, i) in corner_id:
                return corner_id[(k, i)]
            ks = [kk for kk in (k - 1, k) if 0 <= kk < nz]
            iis = [ii for ii in (i - 1, i) if 0 <= ii < nx]
            cells = [(kk, ii) for kk in ks for ii in iis if region[kk, ii]]
            land_d = float(np.mean([to_landing[c] for c in cells]))
            sh = float(np.mean([shore[c] if wet[c] else 0.0 for c in cells]))
            x, z = x0 + i * CELL, z0 + k * CELL
            # Flow away from the nearest landing point.
            d = land[:, [0, 2]] - np.array([x, z])
            j = int(np.argmin((d * d).sum(axis=1)))
            f = np.array([x - land[j, 0], z - land[j, 2]])
            fl = np.linalg.norm(f)
            f = f / fl if fl > 0.2 else np.array([outward[0], outward[2]])
            colour = _byte(land_d, LANDING_RANGE) | (_byte(sh, SHORE_RANGE) << 8) | \
                (_byte(drop, DEPTH_RANGE) << 16) | (tag << 24)
            vid = len(vertices) + len(new_v)
            new_v.append(((x, level, z), (0.0, 1.0, 0.0), (float(f[0]), float(f[1])), colour,
                          PATTERN_POOL | (POOL_LAYER << 8), 0, 0))
            corner_id[(k, i)] = vid
            return vid
        cells = 0
        for k, i in zip(*np.nonzero(region)):
            a, b, c, d = corner(k, i), corner(k + 1, i), corner(k + 1, i + 1), corner(k, i + 1)
            # (x0, z0) -> (x0, z1) -> (x1, z1): cross = +y, the visible side up.
            new_i.extend((a, b, c, a, c, d))
            cells += 1
        pool_tris += 2 * cells
        # Sheets: fall depth below the lip, drop to the pool; a foot above the pool is carried down.
        for m in members:
            lip = m["lip"]
            fall = max(lip - level, 1.0)
            tag_s = TAG | (m["seed"] & 0x3F)
            scale_b = _byte(m["scale"], ACROSS_RANGE)
            for t, standing in zip(m["T"], m["standing"]):
                for vi in t:
                    if vi in used_vertices:
                        continue
                    used_vertices.add(int(vi))
                    p, n, uv, _c, pt, b, s = vertices[vi]
                    d = min(max(lip - p[1], 0.0), fall)
                    colour = _byte(d, DEPTH_RANGE) | (_byte(fall, DEPTH_RANGE) << 8) | (scale_b << 16) | (tag_s << 24)
                    new_pat = (pt & ~0xFF) | PATTERN_WATERFALL  # (a lying face of a fall flows too)
                    vertices[vi] = (p, n, uv, colour, new_pat, b, s)
            sheet_tris += len(m["T"])
            sheets_done += 1
            patch(*m["key"])
            gap = m["foot"] - level
            if gap > 0.3:
                new_i.extend(_carry_down(m, vertices, new_v, level - 0.3, lip, fall, tag_s, scale_b))
        summary.append("site %d: %d sheet(s), drop %.1f m, width %.1f m, floor %.2f m, pool %d cells (%.0f m2), "
                       "radius %.1f m" % (g, len(members), drop, width, floor, cells, cells * CELL * CELL, radius))
    vertices.extend(new_v)
    indices.extend(new_i)
    return patches, "%d sheet(s) (%d triangles) -> pattern 10, pools %d triangles; %s" % (
        sheets_done, sheet_tris, pool_tris, "; ".join(summary))


def _carry_down(m, vertices, new_v, bottom, lip, fall, tag, scale_b):
    """Strip under the bottom edges of a sheet whose foot stays above the pool: the water falls
    on to it. Returns the new triangle indices (vertices appended to new_v)."""
    T, standing = m["T"], m["standing"]
    edges = {}
    for t in T:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            k = (min(a, b), max(a, b))
            edges[k] = edges.get(k, 0) + 1
    out = []
    foot = m["foot"]
    for t in T:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if edges[(min(a, b), max(a, b))] != 1:
                continue
            pa, pb = vertices[a], vertices[b]
            if max(pa[0][1], pb[0][1]) > foot + 0.6:
                continue
            ids = []
            for src in (pa, pb):
                p, n, uv, _c, pt, bb, s = src
                q = (p[0], bottom, p[2])
                d = min(max(lip - bottom, 0.0), fall)
                colour = _byte(d, DEPTH_RANGE) | (_byte(fall, DEPTH_RANGE) << 8) | (scale_b << 16) | (tag << 24)
                ids.append(len(vertices) + len(new_v))
                new_v.append((q, n, uv, colour, (pt & ~0xFF) | PATTERN_WATERFALL, bb, s))
            # Same winding as the sheet: the edge runs a -> b on the triangle, the strip below
            # goes a -> b -> b' -> a' reversed.
            out.extend((b, a, ids[0], b, ids[0], ids[1]))
    return out


def _debug_grid(folder, site, height, level, blocked, wet, region, seeds, landing):
    """Pool grid of one site as a picture (WATERFALLS_DEBUG=folder): ground below the level dark
    green, above it grey, no ground black, walls red, flooded blue, edge cells light blue, the
    landing line white, seeds yellow; north up."""
    from PIL import Image
    nz, nx = height.shape
    img = np.zeros((nz, nx, 3), np.uint8)
    has = ~np.isnan(height)
    h = np.nan_to_num(height, nan=level)
    img[has & (h < level)] = (20, 70, 30)
    img[has & (h >= level)] = (110, 110, 110)
    img[region & ~wet] = (120, 180, 255)
    img[wet] = (0, 70, 220)
    img[blocked] = (230, 40, 30)
    img[landing] = (255, 255, 255)
    img[seeds] = (255, 230, 0)
    os.makedirs(folder, exist_ok=True)
    Image.fromarray(img[::-1]).resize((nx * 4, nz * 4), Image.NEAREST).save(
        os.path.join(folder, "pool_site%d.png" % site))


def mirror_x(v):
    """Mirrored tracks (tools/track_variants.py): the pools' flow directions (uv, track frame)
    mirrored with the positions. v: the .scrm vertex array (tools/scrm_io.py)."""
    pool = (v["pattern"] & 0xFF) == PATTERN_POOL
    v["uv"][pool, 0] *= -1.0
    return int(pool.sum())


def patch_atlas(atlas, patches):
    """Writes the water shares into the atlas alpha (bytes RGBA8, 256 texels per row)."""
    if not patches:
        return atlas
    buf = bytearray(atlas)
    for addr, a in patches.items():
        if 0 <= addr * 4 + 3 < len(buf):
            buf[addr * 4 + 3] = a
    return bytes(buf)


# ---- command line -----------------------------------------------------------------------------

def _load_pal(path):
    col = open(path, "rb").read()
    return [(c * 255 + 31) // 63 for c in col[:768]]


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return
    cmd, mlb_path, col_path = sys.argv[1:4]
    mlb = open(mlb_path, "rb").read()
    pal = _load_pal(col_path)
    if cmd == "survey":
        end, off = len(mlb), 0
        while off < end:  # the material table ends where the first record starts
            rec = struct.unpack_from("<i", mlb, off + 4)[0] if off + 8 <= len(mlb) else 0
            if 0 < rec < end:
                end = rec
            mf = material_frames(mlb, off)
            off += 16
            if mf is None or len(mf[3]) < 2:
                continue
            r = classify(mlb, pal, off - 16)
            if r is None:
                continue
            print("mat 0x%04X type %3d frames %3d (%3d distinct) %3dx%-3d %s" % (
                off - 16, r["mtype"], r["frames"], r["distinct"], r["w"] + 1, r["h"] + 1,
                "WATER (%d water texels)" % r["water"] if r.get("why") is None else r["why"]))
    elif cmd == "mask":
        from PIL import Image
        off = int(sys.argv[4], 16)
        r = classify(mlb, pal, off)
        idx = _frames(mlb, r["w"], r["h"], material_frames(mlb, off)[3])
        palf = np.asarray(pal, np.uint8).reshape(256, 3)
        f0 = palf[idx[0]]
        mean = palf[idx].astype(np.float32).mean(axis=0).astype(np.uint8)
        m = (np.dstack([r["mask"]] * 3) * 255).astype(np.uint8)
        img = np.concatenate([f0, mean, m], axis=1)
        Image.fromarray(img).resize((img.shape[1] * 3, img.shape[0] * 3), Image.NEAREST).save(sys.argv[5])
        print(sys.argv[5], r.get("why") or "water", r["water"], "water texels")


if __name__ == "__main__":
    main()
