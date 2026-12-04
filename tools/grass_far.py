r"""CPU port of feat/grass-far (no GPU): the grass bands, the grass-ground shading and the
vegetation fades of shaders/Vegetation.hlsl and src/Vegetation.cpp, in numpy, for previews and
checks while another process has the GPU.

    tools\.venv\Scripts\python tools\grass_far.py noise
        means of the ground shading's crevice terms (Vegetation.hlsl kCreviceMean1 / 2)
    ... find --scrm X.scrm
        racing-line positions with the most grass in view, near and in the far band
    ... preview --scrm X.scrm --at S --out DIR [--size 1920x800] [--name N]
        chase camera S m along line 0: before (blades to 55 m on the flat ground texture), after
        (continuous blades, far cards, grass-ground shading), the bands colour-coded, and the
        brightness / coverage profile of the grass against the distance (ring check)
    ... roads --scrm X.scrm --at S[,S2...]
        far cards and blade clusters around those positions against the road and kerbs, with a
        denser independent test than the engine's clearance rings
    ... flythrough --scrm X.scrm --path P.csv --out DIR [--from T] [--seconds N]
        the camera path of --check-veg --veg-path (60 Hz): per frame, appearance / disappearance
        events and the covered-pixel change from representation changes (not motion), per band,
        old (feat/vegetation) vs new (feat/grass-far); preview strips of consecutive frames at
        the band edges

The ground in the previews is the original atlas texel (nearest), unlit as the engine's original
look, with the engine's fog; blades and cards are shaded like ShadeGrass (no shadows). Coverage
is resolved as DLAA would after a few frames (alpha-weighted, order-independent blending), so
sub-pixel blades and dithered fades show as partial coverage. Pixel sizes are those of 3840 x
1600 (the reference projection, GrassDistanceScale = 1) at the preview's size.
Outputs are derived from the game data: keep them local (work\...).
"""

import argparse
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import veg_scrm  # noqa: E402

# ---- Constants (src/Vegetation.h, shaders/Vegetation.hlsl) -------------------------------------
GRASS_CELL = 0.26
TILE_CELLS = 8
GRASS_FULL = 22.0
GRASS_FALLOFF = 1.2
GRASS_MAX = 55.0
GRASS_BLADES = 7
FAR_CELL = GRASS_CELL * 3
FAR_TILE_CELLS = 8
FAR_START, FAR_FULL, FAR_END, FAR_AREA = 36.0, 50.0, 250.0, 0.18
FAR_RINGS = (0.15, 0.4, 0.85)
FAR_HALF = (0.0, 0.12, 0.36, 0.8)
FILL_REACH, FAR_FILL_REACH = 40.0, 120.0
FILL_ALPHA = 254
REF_PIXELS = 1331.4          # 0.5 * 1600 / tan(31 deg)
FOVY = math.radians(62.0)
FOG_DENSITY = 0.0008
SUN = np.array([0.45, 0.55, -0.70]) / np.linalg.norm([0.45, 0.55, -0.70])
SHADOW_STRENGTH = 0.42
SHADE = (1.0 - SHADOW_STRENGTH) * np.array([0.88, 0.93, 1.06])
CREVICE_MEAN1, CREVICE_MEAN2 = 0.3499, 0.4619  # measured by `noise` (kept in the shader)
VEG_FADE_SECONDS = 0.6
VEG_LOD_HYST, VEG_IMP_HYST = 5.0, 12.0
NEAR_FADE_WIDTH = 0.2  # Vegetation.hlsl kGrassFadeWidth (feat/vegetation: 0.12)


def u32(x):
    return np.asarray(x).astype(np.int64).astype(np.uint32)


def hash_u32(x):
    x = np.array(x, dtype=np.uint32, copy=True)
    with np.errstate(over="ignore"):
        x ^= x >> np.uint32(16)
        x *= np.uint32(0x7FEB352D)
        x ^= x >> np.uint32(15)
        x *= np.uint32(0x846CA68B)
        x ^= x >> np.uint32(16)
    return x


def mul32(a, k):
    with np.errstate(over="ignore"):
        return (u32(a) * np.uint32(k)).astype(np.uint32)


def smoothstep(e0, e1, x):
    t = np.clip((np.asarray(x, float) - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# ---- Placement ---------------------------------------------------------------------------------

def near_cell(cx, cz):
    """Jittered point (x, z) and the cell hash of near grass cells (CSGrass / GrassCellPoint)."""
    h = hash_u32(mul32(cx, 73856093) ^ mul32(cz, 19349663) ^ np.uint32(0x5BD1E995))
    x = (cx + 0.1 + 0.8 * (h & 0xFFFF) / 65536.0) * GRASS_CELL
    z = (cz + 0.1 + 0.8 * (h >> 16) / 65536.0) * GRASS_CELL
    return x, z, h


def far_cell(cx, cz):
    h = hash_u32(mul32(cx, 83492791) ^ mul32(cz, 297121507) ^ np.uint32(0x27D4EB2D))
    x = (cx + 0.1 + 0.8 * (h & 0xFFFF) / 65536.0) * FAR_CELL
    z = (cz + 0.1 + 0.8 * (h >> 16) / 65536.0) * FAR_CELL
    return x, z, h


def near_density(e):
    e = np.asarray(e, float)
    full = np.where(e < GRASS_FULL, 1.0, (GRASS_FULL / np.maximum(e, 1e-3)) ** GRASS_FALLOFF)
    return full * np.clip((GRASS_MAX - e) / (0.25 * GRASS_MAX), 0.0, 1.0)


def far_card_size(e):
    r = np.maximum(np.asarray(e, float), FAR_START) / FAR_START
    return 0.42 * r ** 0.75, 0.42 * r ** 0.12


def far_card_probability(e):
    r = np.maximum(np.asarray(e, float), FAR_START) / FAR_START
    w, h = far_card_size(e)
    return FAR_AREA / np.sqrt(r) / (np.minimum(w, 1.5) * h * 0.45) * FAR_CELL * FAR_CELL


def far_band(e):
    return smoothstep(FAR_START, FAR_FULL, e) * (1.0 - smoothstep(FAR_END - 50.0, FAR_END, e))


# ---- Ground shading (GroundGrassModulation) ----------------------------------------------------

def value_noise_d(p, seed):
    p = np.asarray(p, float)
    i = np.floor(p)
    f = p - i
    u = f * f * (3.0 - 2.0 * f)
    du = 6.0 * f * (1.0 - f)
    cx, cy = i[..., 0].astype(np.int64), i[..., 1].astype(np.int64)

    def hg(x, y):
        h = hash_u32(mul32(x, 73856093) ^ mul32(y, 19349663) ^ np.uint32(seed))
        return (h & 0xFFFF) / 65535.0
    a, b, c, d = hg(cx, cy), hg(cx + 1, cy), hg(cx, cy + 1), hg(cx + 1, cy + 1)
    k1, k2, k3 = b - a, c - a, a - b - c + d
    return (a + k1 * u[..., 0] + k2 * u[..., 1] + k3 * u[..., 0] * u[..., 1],
            du[..., 0] * (k1 + k3 * u[..., 1]), du[..., 1] * (k2 + k3 * u[..., 0]))


WIND_DIR = np.array([0.8, 0.6])
WIND_STRENGTH, WIND_GUST, TIME = 0.35, 0.5, 10.0


def gust_wave(xz, time=TIME):
    return 0.5 + 0.5 * np.sin(xz @ WIND_DIR * 0.35 - time * 2.3) * (0.7 + 0.3 * np.sin(time * 0.7 + xz @ np.array([0.13, 0.11])))


def grass_sheen(v, n, vis, xz):
    vn = np.clip((v * n).sum(-1), 0.0, 1.0)
    graze = (1.0 - vn) ** 3
    fwd = np.clip(-(v @ SUN), 0.0, 1.0) ** 2
    windy = min(WIND_STRENGTH * 2.0, 1.0)
    combed = 0.4 * value_noise_d(xz / 9.0, 0x2545F491)[0] + 0.6 * (0.5 + (gust_wave(xz) - 0.5) * windy)
    k = graze * (0.08 + 0.20 * fwd * (0.35 + 0.65 * vis)) * (0.55 + 0.9 * combed)
    return np.array([0.92, 0.97, 1.04]) * k[..., None]


def canopy_shade(e):
    return 0.88 + 0.09 * smoothstep(FAR_FULL, FAR_END, e)


def octave_weight(size, fp):
    return np.clip((size / fp - 2.0) / 3.0, 0.0, 1.0)


def ground_modulation(p, n, v, fp, d, strength=1.0):
    """Multiplier of the grass ground's colour (RGB), as PSGrassGround before the fog."""
    xz = p[..., [0, 2]]
    n0 = value_noise_d(xz / 3.2, 0x1B873593)
    n1 = value_noise_d(xz / 0.85, 0xCC9E2D51)
    n2 = value_noise_d(xz / 0.23, 0xE6546B64)
    w0, w1, w2 = octave_weight(3.2, fp), octave_weight(0.85, fp), octave_weight(0.23, fp)
    clump = (n0[0] - 0.5) * 2.0 * w0
    m = 1.0 + clump[..., None] * np.array([0.10, 0.085, 0.035])
    vn = np.clip((v * n).sum(-1), 0.0, 1.0)
    look = 0.45 + 0.55 * vn
    crev1 = CREVICE_MEAN1 + ((1.0 - smoothstep(0.18, 0.62, n1[0])) - CREVICE_MEAN1) * w1
    crev2 = CREVICE_MEAN2 + ((1.0 - smoothstep(0.25, 0.70, n2[0])) - CREVICE_MEAN2) * w2
    m = m * ((1.0 - 0.20 * look * crev1) * (1.0 - 0.12 * look * crev2))[..., None]
    sx = n1[1] * (0.09 / 0.85) * w1 + n0[1] * (0.30 / 3.2) * w0
    sz = n1[2] * (0.09 / 0.85) * w1 + n0[2] * (0.30 / 3.2) * w0
    nb = n - np.stack([sx, np.zeros_like(sx), sz], -1)
    nb /= np.linalg.norm(nb, axis=-1, keepdims=True)
    l0 = np.clip(n @ SUN * 0.7 + 0.3, 0.0, 1.0)
    l1 = np.clip(nb @ SUN * 0.7 + 0.3, 0.0, 1.0)
    m = m * np.clip(l1 / np.maximum(l0, 0.05), 0.85, 1.15)[..., None]
    m = m * canopy_shade(d)[..., None]
    m = m * (1.0 + grass_sheen(v, n, 0.8, xz))
    s = (strength * smoothstep(2.0, 14.0, d))[..., None]
    return 1.0 + (m - 1.0) * s


def shade_grass(base, n, wpos, eye, vis, along, sheen_w):
    """ShadeGrass (no environment light, the original day look)."""
    v = eye - wpos
    v /= np.linalg.norm(v, axis=-1, keepdims=True)
    ndl = n @ SUN
    wrap = np.clip((ndl + 0.6) / 1.1, 0.0, 1.0)
    lit = base * (SHADE + (1.0 - SHADE) * (vis * wrap)[..., None])
    back = np.clip(-(v @ SUN), 0.0, 1.0)
    lit = lit + base * np.array([1.0, 1.1, 0.5]) * (back ** 3 * 0.45 * vis * along)[..., None]
    lit = lit * (1.0 + grass_sheen(v, n, vis, wpos[..., [0, 2]]) * np.asarray(sheen_w)[..., None])
    return lit


def fog(color, dist):
    f = (1.0 - np.exp(-dist * FOG_DENSITY))[..., None]
    return color * (1.0 - f), f


# ---- Track data ---------------------------------------------------------------------------------

class Track:
    def __init__(self, path):
        d = veg_scrm.load(path)
        self.path = path
        self.V, self.I, self.atlas = d["V"], d["I"].astype(np.int64), d["atlas"]
        self.paths, self.veg = d["paths"], d["veg"]
        if self.veg is None:
            raise SystemExit("%s: no VEG1 chunk" % path)
        fog_rgb = np.frombuffer(open(path, "rb").read(60)[36:48], "<f4")
        self.fog_rgb = np.array(fog_rgb, float) * (255.0 if max(fog_rgb) <= 1.0 else 1.0)
        self.block_end = self.veg["classic"][0] // 3
        tri = self.I[: (len(self.I) // 3) * 3].reshape(-1, 3)
        self.tri = tri
        self.pos = self.V["pos"].astype(np.float64)
        p0, p1, p2 = self.pos[tri[:, 0]], self.pos[tri[:, 1]], self.pos[tri[:, 2]]
        nrm = np.cross(p1 - p0, p2 - p0)
        ln = np.linalg.norm(nrm, axis=1)
        self.ny = np.where(ln > 1e-9, np.abs(nrm[:, 1]) / np.maximum(ln, 1e-12), 0.0)
        col = self.V["color"][tri]
        pat = self.V["pattern"][tri]
        self.fill_tri = np.all((col >> 24) == FILL_ALPHA, axis=1) & np.all((pat & 0x4000) == 0, axis=1)
        grass = np.asarray(self.veg["grass"], np.int64)
        grass = grass[grass < len(tri)]
        self.grass = grass
        self.is_grass = np.zeros(len(tri), bool)
        self.is_grass[grass] = True
        any_fill = bool(self.fill_tri[grass].any())
        first_pat = self.V["pattern"][tri[:, 0]] & 0xFF
        rng = np.arange(len(tri)) < self.block_end
        ground = rng & (self.ny >= 0.5) & ((first_pat == 0) | (first_pat == 5))
        skip = self.is_grass & ((not any_fill) | self.fill_tri)
        self.blockers = np.nonzero(ground & ~skip & ~self.is_grass)[0]
        self.grass_over = np.nonzero(ground & ~skip & self.is_grass)[0]
        self._near_track(any_fill)

    def _near_track(self, any_fill):
        """GrassField's chamfer distance (8 m cells) from the track's own ground faces."""
        self.nd = None
        if not any_fill:
            return
        g = self.grass[self.fill_tri[self.grass]]
        pts = self.pos[self.tri[g]].reshape(-1, 3)
        cell = 8.0
        x0, z0 = pts[:, 0].min() - cell, pts[:, 2].min() - cell
        x1, z1 = pts[:, 0].max() + cell, pts[:, 2].max() + cell
        nx, nz = int((x1 - x0) / cell) + 1, int((z1 - z0) / cell) + 1
        dist = np.full((nz, nx), 0xFFFF, np.int64)
        own = np.nonzero((np.arange(len(self.tri)) < self.block_end) & ~self.fill_tri & (self.ny >= 0.5))[0]
        P = self.pos[self.tri[own]]
        i0 = np.clip(((P[:, :, 0].min(1) - x0) / cell).astype(int), 0, nx - 1)
        i1 = np.clip(((P[:, :, 0].max(1) - x0) / cell).astype(int), 0, nx - 1)
        k0 = np.clip(((P[:, :, 2].min(1) - z0) / cell).astype(int), 0, nz - 1)
        k1 = np.clip(((P[:, :, 2].max(1) - z0) / cell).astype(int), 0, nz - 1)
        ok = (i1 - i0 + 1) * (k1 - k0 + 1) <= 4096
        for a, b, c, e in zip(i0[ok], i1[ok], k0[ok], k1[ok]):
            dist[c:e + 1, a:b + 1] = 0
        # Two-pass chamfer (3 / 4), as GrassField::Build (row by row, vectorised along x where possible).
        for k in range(nz):
            row = dist[k]
            if k > 0:
                prev = dist[k - 1]
                row = np.minimum(row, prev + 3)
                row[1:] = np.minimum(row[1:], prev[:-1] + 4)
                row[:-1] = np.minimum(row[:-1], prev[1:] + 4)
            for i in range(1, nx):
                if row[i - 1] + 3 < row[i]:
                    row[i] = row[i - 1] + 3
            dist[k] = row
        for k in range(nz - 1, -1, -1):
            row = dist[k]
            if k + 1 < nz:
                nxt = dist[k + 1]
                row = np.minimum(row, nxt + 3)
                row[:-1] = np.minimum(row[:-1], nxt[1:] + 4)
                row[1:] = np.minimum(row[1:], nxt[:-1] + 4)
            for i in range(nx - 2, -1, -1):
                if row[i + 1] + 3 < row[i]:
                    row[i] = row[i + 1] + 3
            dist[k] = row
        self.nd = (dist, x0, z0, cell)

    def near_track(self, x, z, reach):
        if self.nd is None:
            return np.zeros(np.shape(x), bool)
        dist, x0, z0, cell = self.nd
        i = ((np.asarray(x) - x0) / cell).astype(int)
        k = ((np.asarray(z) - z0) / cell).astype(int)
        ok = (i >= 0) & (k >= 0) & (i < dist.shape[1]) & (k < dist.shape[0])
        out = np.zeros(np.shape(x), bool)
        out[ok] = dist[k[ok], i[ok]] <= 3 * int(math.ceil(reach / cell))
        return out


class Locator:
    """Point-in-triangle lookups (xz) over a set of triangles inside a square region."""

    def __init__(self, track, tris, centre, half, bucket=8.0):
        self.t = track
        self.bucket = bucket
        self.x0, self.z0 = centre[0] - half, centre[1] - half
        self.n = int(math.ceil(2 * half / bucket))
        P = track.pos[track.tri[tris]]
        mnx, mxx = P[:, :, 0].min(1), P[:, :, 0].max(1)
        mnz, mxz = P[:, :, 2].min(1), P[:, :, 2].max(1)
        keep = (mxx >= self.x0) & (mnx <= self.x0 + 2 * half) & (mxz >= self.z0) & (mnz <= self.z0 + 2 * half)
        self.tris = np.asarray(tris)[keep]
        P = P[keep]
        self.P = P
        i0 = np.clip(((P[:, :, 0].min(1) - self.x0) // bucket).astype(int), 0, self.n - 1)
        i1 = np.clip(((P[:, :, 0].max(1) - self.x0) // bucket).astype(int), 0, self.n - 1)
        k0 = np.clip(((P[:, :, 2].min(1) - self.z0) // bucket).astype(int), 0, self.n - 1)
        k1 = np.clip(((P[:, :, 2].max(1) - self.z0) // bucket).astype(int), 0, self.n - 1)
        self.cells = {}
        for j in range(len(self.tris)):
            for k in range(k0[j], k1[j] + 1):
                for i in range(i0[j], i1[j] + 1):
                    self.cells.setdefault(k * self.n + i, []).append(j)

    def locate(self, x, z, eps=0.0):
        """Index into self.tris (or -1), barycentrics l1, l2 and the plane height."""
        x, z = np.asarray(x, float), np.asarray(z, float)
        out = np.full(x.shape, -1, np.int64)
        L1, L2, Y = np.zeros(x.shape), np.zeros(x.shape), np.zeros(x.shape)
        i = ((x - self.x0) // self.bucket).astype(int)
        k = ((z - self.z0) // self.bucket).astype(int)
        ok = (i >= 0) & (k >= 0) & (i < self.n) & (k < self.n)
        key = np.where(ok, k * self.n + i, -1)
        order = np.argsort(key, kind="stable")
        ks = key[order]
        bounds = np.nonzero(np.diff(ks))[0] + 1
        starts = np.concatenate([[0], bounds])
        ends = np.concatenate([bounds, [len(ks)]])
        for s, e in zip(starts, ends):
            kk = ks[s]
            if kk < 0 or kk not in self.cells:
                continue
            idx = order[s:e]
            px, pz = x[idx], z[idx]
            found = np.full(len(idx), -1)
            for j in self.cells[kk]:
                a, b, c = self.P[j]
                det = (b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])
                if abs(det) < 1e-9:
                    continue
                l1 = ((px - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (pz - a[2])) / det
                l2 = ((b[0] - a[0]) * (pz - a[2]) - (px - a[0]) * (b[2] - a[2])) / det
                inside = (l1 >= -eps) & (l2 >= -eps) & (l1 + l2 <= 1.0 + eps) & (found < 0)
                if inside.any():
                    found[inside] = j
                    w = idx[inside]
                    L1[w], L2[w] = l1[inside], l2[inside]
                    Y[w] = a[1] + (b[1] - a[1]) * l1[inside] + (c[1] - a[1]) * l2[inside]
            out[idx] = found
        return out, L1, L2, Y

    def covered(self, x, z, y):
        """Another surface of this set 0 .. 2 m above (x, z, y) (GrassField's blocker test)."""
        x, z, y = np.asarray(x, float), np.asarray(z, float), np.asarray(y, float)
        hit = np.zeros(x.shape, bool)
        i = ((x - self.x0) // self.bucket).astype(int)
        k = ((z - self.z0) // self.bucket).astype(int)
        ok = (i >= 0) & (k >= 0) & (i < self.n) & (k < self.n)
        key = np.where(ok, k * self.n + i, -1)
        order = np.argsort(key, kind="stable")
        ks = key[order]
        bounds = np.nonzero(np.diff(ks))[0] + 1
        for s, e in zip(np.concatenate([[0], bounds]), np.concatenate([bounds, [len(ks)]])):
            kk = ks[s] if len(ks) else -1
            if kk < 0 or kk not in self.cells:
                continue
            idx = order[s:e]
            px, pz, py = x[idx], z[idx], y[idx]
            for j in self.cells[kk]:
                a, b, c = self.P[j]
                det = (b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])
                if abs(det) < 1e-9:
                    continue
                l1 = ((px - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (pz - a[2])) / det
                l2 = ((b[0] - a[0]) * (pz - a[2]) - (px - a[0]) * (b[2] - a[2])) / det
                inside = (l1 >= -1e-4) & (l2 >= -1e-4) & (l1 + l2 <= 1.0 + 1e-4)
                hb = a[1] + (b[1] - a[1]) * l1 + (c[1] - a[1]) * l2
                hit[idx] |= inside & (hb - py > -0.06) & (hb - py < 2.0)
        return hit


class Field:
    """Grass clusters and far cells around a point, as GrassField + CSGrass / CSGrassFar place them
    (positions, ranks, colours, clearance), independent of the camera."""

    def __init__(self, track, centre_xz, near_r=62.0, far_r=262.0, clearance=True):
        self.t = track
        half = far_r + 4.0
        c = np.asarray(centre_xz, float)
        self.clearance = clearance
        self.grass_loc = Locator(track, track.grass, c, half)
        self.block_loc = Locator(track, track.blockers, c, half + 2.0, bucket=4.0)
        self.over_loc = Locator(track, track.grass_over, c, half + 2.0, bucket=4.0)
        self.near = self._cells(c, near_r, GRASS_CELL, near_cell, TILE_CELLS * GRASS_CELL, FILL_REACH, far=False)
        self.far = self._cells(c, far_r, FAR_CELL, far_cell, FAR_TILE_CELLS * FAR_CELL, FAR_FILL_REACH, far=True)

    def _cells(self, c, r, size, cellfn, tile, reach, far):
        t = self.t
        ix = np.arange(int(math.floor((c[0] - r) / size)), int(math.ceil((c[0] + r) / size)) + 1)
        iz = np.arange(int(math.floor((c[1] - r) / size)), int(math.ceil((c[1] + r) / size)) + 1)
        CX, CZ = np.meshgrid(ix, iz)
        CX, CZ = CX.ravel(), CZ.ravel()
        x, z, h = cellfn(CX, CZ)
        keep = (x - c[0]) ** 2 + (z - c[1]) ** 2 <= r * r
        CX, CZ, x, z, h = CX[keep], CZ[keep], x[keep], z[keep], h[keep]
        j, l1, l2, y = self.grass_loc.locate(x, z)
        ok = j >= 0
        CX, CZ, x, z, h, j, l1, l2, y = (a[ok] for a in (CX, CZ, x, z, h, j, l1, l2, y))
        tri = self.grass_loc.tris[j]
        fill = t.fill_tri[tri]
        # Fill: only tiles near the track (centre of the cell's tile).
        tx = np.floor(x / tile) * tile + 0.5 * tile
        tz = np.floor(z / tile) * tile + 0.5 * tile
        near = t.near_track(tx, tz, reach)
        ok = ~fill | near
        CX, CZ, x, z, h, j, l1, l2, y, tri, fill = (a[ok] for a in (CX, CZ, x, z, h, j, l1, l2, y, tri, fill))
        cov = self.block_loc.covered(x, z, y)
        if fill.any():
            cov[fill] |= self.over_loc.covered(x[fill], z[fill], y[fill])
        out = dict(x=x, z=z, y=y, h=h, tri=tri, fill=fill)
        if not far:
            ok = ~cov
            for k in list(out):
                out[k] = out[k][ok]
        else:
            cls = np.full(len(x), 3, np.int64)
            cls[cov] = 0
            todo = ~cov if self.clearance else np.zeros(len(x), bool)
            for ring, rr in enumerate(FAR_RINGS):
                hit = np.zeros(len(x), bool)
                ns = 16 if ring else 8
                for s in range(ns):
                    ang = 2 * math.pi * s / ns + 0.19635 * (ring & 1)
                    qx, qz = x + rr * math.cos(ang), z + rr * math.sin(ang)
                    # Plane height of the cell's own triangle at the sample (extrapolated).
                    P = t.pos[t.tri[tri]]
                    a, b, cc = P[:, 0], P[:, 1], P[:, 2]
                    det = (b[:, 0] - a[:, 0]) * (cc[:, 2] - a[:, 2]) - (cc[:, 0] - a[:, 0]) * (b[:, 2] - a[:, 2])
                    m1 = ((qx - a[:, 0]) * (cc[:, 2] - a[:, 2]) - (cc[:, 0] - a[:, 0]) * (qz - a[:, 2])) / det
                    m2 = ((b[:, 0] - a[:, 0]) * (qz - a[:, 2]) - (qx - a[:, 0]) * (b[:, 2] - a[:, 2])) / det
                    qy = a[:, 1] + (b[:, 1] - a[:, 1]) * m1 + (cc[:, 1] - a[:, 1]) * m2
                    sel = todo & ~hit
                    if sel.any():
                        hit[sel] |= self.block_loc.covered(qx[sel], qz[sel], qy[sel])
                newly = todo & hit
                cls[newly] = ring
                todo &= ~hit
            out["cls"] = cls
            ok = cls > 0
            for k in list(out):
                out[k] = out[k][ok]
        # Terrain colour (original texel, nearest) and normal.
        P = t.pos[t.tri[out["tri"]]]
        L1 = None
        nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm *= np.where(nrm[:, 1:2] < 0, -1.0, 1.0)
        out["n"] = nrm
        out["col"] = self._texel(out["tri"], out["x"], out["z"])
        del L1
        return out

    def _texel(self, tri, x, z):
        t = self.t
        P = t.pos[t.tri[tri]]
        a, b, c = P[:, 0], P[:, 1], P[:, 2]
        det = (b[:, 0] - a[:, 0]) * (c[:, 2] - a[:, 2]) - (c[:, 0] - a[:, 0]) * (b[:, 2] - a[:, 2])
        l1 = ((x - a[:, 0]) * (c[:, 2] - a[:, 2]) - (c[:, 0] - a[:, 0]) * (z - a[:, 2])) / det
        l2 = ((b[:, 0] - a[:, 0]) * (z - a[:, 2]) - (x - a[:, 0]) * (b[:, 2] - a[:, 2])) / det
        l0 = 1.0 - l1 - l2
        uv = t.V["uv"][t.tri[tri]].astype(float)
        uvp = uv[:, 0] * l0[:, None] + uv[:, 1] * l1[:, None] + uv[:, 2] * l2[:, None]
        v0 = t.tri[tri][:, 0]
        size = t.V["texSize"][v0].astype(np.int64)
        base = t.V["texBase"][v0].astype(np.int64)
        mu, mv = size & 0xFFFF, size >> 16
        tcu = np.clip(np.floor((uvp[:, 0] / 256.0 - np.floor(uvp[:, 0] / 256.0)) * (mu + 1)), 0, mu).astype(np.int64)
        tcv = np.clip(np.floor((uvp[:, 1] / 256.0 - np.floor(uvp[:, 1] / 256.0)) * (mv + 1)), 0, mv).astype(np.int64)
        addr = base + tcv * 256 + tcu
        atl = t.atlas.reshape(-1, 4)
        addr = np.clip(addr, 0, len(atl) - 1)
        return atl[addr, :3].astype(float) / 255.0


# ---- Camera --------------------------------------------------------------------------------------

class Camera:
    def __init__(self, eye, target, W, H, fovy=FOVY):
        self.eye = np.asarray(eye, float)
        f = np.asarray(target, float) - self.eye
        self.f = f / np.linalg.norm(f)
        r = np.cross([0.0, 1.0, 0.0], self.f)
        self.r = r / np.linalg.norm(r)
        self.u = np.cross(self.f, self.r)
        self.W, self.H, self.fovy = W, H, fovy
        self.fy = (H / 2.0) / math.tan(fovy / 2.0)
        # Pixels per metre at 1 m of the reference projection, scaled to this image.
        self.ref = REF_PIXELS * (H / 1600.0) * (math.tan(math.radians(31.0)) / math.tan(fovy / 2.0))

    def project(self, p):
        rel = np.asarray(p, float) - self.eye
        x, y, z = rel @ self.r, rel @ self.u, rel @ self.f
        zz = np.maximum(z, 1e-3)
        return self.W / 2.0 + x / zz * self.fy, self.H / 2.0 - y / zz * self.fy, z

    def in_frustum(self, p, lift):
        sx, sy, z = self.project(p + np.array([0.0, lift, 0.0]))
        mx = self.W / 2.0 * (1.0 + 1.0 / np.maximum(z, 0.05))
        my = self.H / 2.0 * (1.0 + 1.0 / np.maximum(z, 0.05))
        return (z > 0.05) & (np.abs(sx - self.W / 2.0) <= mx) & (np.abs(sy - self.H / 2.0) <= my)


def chase_camera(track, s, line=0):
    p = track.paths[line][:, :3].astype(np.float64)
    seg = np.linalg.norm(np.diff(np.vstack([p, p[:1]]), axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    L = cum[-1]

    def at(d):
        d = d % L
        k = int(np.clip(np.searchsorted(cum, d) - 1, 0, len(p) - 1))
        t = (d - cum[k]) / max(seg[k], 1e-9)
        q = p[k] * (1 - t) + p[(k + 1) % len(p)] * t
        fw = p[(k + 1) % len(p)] - p[k]
        fw = np.array([fw[0], 0.0, fw[2]])
        return q, fw / (np.linalg.norm(fw) + 1e-12)
    car, fwd = at(s)
    eye, _ = at(s - 9.0)
    return eye + np.array([0, 2.6, 0]), car + fwd * 6.0 + np.array([0, 1.0, 0]), L


# ---- Ground raster ---------------------------------------------------------------------------------

def raster_ground(track, cam, max_dist=3000.0):
    """Track triangles (without the classic plants): depth (view z), colour 0..1 and triangle
    per pixel. Nearest atlas texels, alpha test, back faces culled as the engine."""
    W, H = cam.W, cam.H
    tri = track.tri[: track.block_end]
    P = track.pos[tri]
    rel = P - cam.eye
    C = np.stack([rel @ cam.r, rel @ cam.u, rel @ cam.f], 2)
    zmax, zmin = C[:, :, 2].max(1), C[:, :, 2].min(1)
    sel = (zmax > 0.3) & (zmin < max_dist)
    nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    sel &= (nrm * (cam.eye - P[:, 0])).sum(1) > 0
    sel &= ~((track.V["pattern"][tri[:, 0]] & 0x4000) != 0)  # rebuilt 3D plants: not ground
    idx = np.nonzero(sel)[0]
    zbuf = np.full(H * W, np.inf)
    tbuf = np.full(H * W, -1, np.int64)
    cbuf = np.zeros((H * W, 3))
    uv = track.V["uv"][tri].astype(np.float64)
    pat = (track.V["pattern"][tri[:, 0]] & 0xFF).astype(np.int64)
    base = track.V["texBase"][tri[:, 0]].astype(np.int64)
    size = track.V["texSize"][tri[:, 0]].astype(np.int64)
    c = track.V["color"][tri[:, 0]].astype(np.int64)
    vcol = np.stack([c & 255, (c >> 8) & 255, (c >> 16) & 255], 1) / 255.0
    atl = track.atlas.reshape(-1, 4)
    # Clip at z = 0.3 (whole-triangle: crossing triangles are rare at chase height on the ground).
    for chunk in np.array_split(idx, max(1, len(idx) // 20000)):
        Cc = C[chunk]
        inside = (Cc[:, :, 2] > 0.3).all(1)
        chunk, Cc = chunk[inside], Cc[inside]
        if not len(chunk):
            continue
        z = Cc[:, :, 2]
        sx = W / 2.0 + Cc[:, :, 0] / z * cam.fy
        sy = H / 2.0 - Cc[:, :, 1] / z * cam.fy
        x0 = np.clip(np.floor(sx.min(1)), 0, W).astype(np.int64)
        x1 = np.clip(np.ceil(sx.max(1)), 0, W).astype(np.int64)
        y0 = np.clip(np.floor(sy.min(1)), 0, H).astype(np.int64)
        y1 = np.clip(np.ceil(sy.max(1)), 0, H).astype(np.int64)
        bw, bh = x1 - x0, y1 - y0
        area = np.where((bw > 0) & (bh > 0), bw * bh, 0)
        order = np.nonzero(area > 0)[0]
        k = 0
        while k < len(order):
            tot, j = 0, k
            while j < len(order) and (tot == 0 or tot + area[order[j]] <= 2_000_000):
                tot += area[order[j]]
                j += 1
            T = order[k:j]
            k = j
            a = area[T]
            tt = np.repeat(np.arange(len(T)), a)
            off = np.arange(a.sum()) - np.repeat(np.cumsum(a) - a, a)
            TT = T[tt]
            px = x0[TT] + off % bw[TT]
            py = y0[TT] + off // bw[TT]
            qx, qy = px + 0.5, py + 0.5
            ax, ay, bx, by, cx, cy = sx[TT, 0], sy[TT, 0], sx[TT, 1], sy[TT, 1], sx[TT, 2], sy[TT, 2]
            den = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            with np.errstate(divide="ignore", invalid="ignore"):
                w0 = ((bx - qx) * (cy - qy) - (by - qy) * (cx - qx)) / den
                w1 = ((cx - qx) * (ay - qy) - (cy - qy) * (ax - qx)) / den
            w2 = 1.0 - w0 - w1
            ins = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (den != 0)
            TT, px, py, w0, w1, w2 = TT[ins], px[ins], py[ins], w0[ins], w1[ins], w2[ins]
            iz0, iz1, iz2 = 1.0 / z[TT, 0], 1.0 / z[TT, 1], 1.0 / z[TT, 2]
            iz = w0 * iz0 + w1 * iz1 + w2 * iz2
            depth = 1.0 / iz
            S = chunk[TT]
            rgb = vcol[S].copy()
            tex = (pat[S] == 5) | (pat[S] == 6)
            keep = np.ones(len(S), bool)
            if tex.any():
                s_ = np.nonzero(tex)[0]
                U = uv[S[s_]]
                uu = (w0[s_] * U[:, 0, 0] * iz0[s_] + w1[s_] * U[:, 1, 0] * iz1[s_] + w2[s_] * U[:, 2, 0] * iz2[s_]) / iz[s_]
                vv = (w0[s_] * U[:, 0, 1] * iz0[s_] + w1[s_] * U[:, 1, 1] * iz1[s_] + w2[s_] * U[:, 2, 1] * iz2[s_]) / iz[s_]
                mu, mv = size[S[s_]] & 0xFFFF, size[S[s_]] >> 16
                tu = np.clip(np.floor(uu * (mu + 1) / 256.0), 0, mu).astype(np.int64)
                tv = np.clip(np.floor(vv * (mv + 1) / 256.0), 0, mv).astype(np.int64)
                addr = np.clip(base[S[s_]] + tv * 256 + tu, 0, len(atl) - 1)
                texel = atl[addr].astype(np.float64)
                rgb[s_] = texel[:, :3] / 255.0
                keep[s_] = ~((pat[S[s_]] == 6) & (texel[:, 3] < 128))
            pix = py[keep] * W + px[keep]
            depth, rgb, S = depth[keep], rgb[keep], S[keep]
            o = np.lexsort((depth, pix))
            pix, depth, rgb, S = pix[o], depth[o], rgb[o], S[o]
            first = np.ones(len(pix), bool)
            first[1:] = pix[1:] != pix[:-1]
            pix, depth, rgb, S = pix[first], depth[first], rgb[first], S[first]
            win = depth < zbuf[pix]
            zbuf[pix[win]] = depth[win]
            cbuf[pix[win]] = rgb[win]
            tbuf[pix[win]] = S[win]
    return zbuf.reshape(H, W), cbuf.reshape(H, W, 3), tbuf.reshape(H, W)


def pixel_world(cam, zbuf):
    H, W = zbuf.shape
    xs = (np.arange(W) + 0.5 - W / 2.0) / cam.fy
    ys = -(np.arange(H) + 0.5 - H / 2.0) / cam.fy
    X, Y = np.meshgrid(xs, ys)
    d = X[..., None] * cam.r + Y[..., None] * cam.u + cam.f
    z = np.where(np.isfinite(zbuf), zbuf, 0.0)
    return cam.eye + d * z[..., None]


# ---- Fragments (blades, cards) and their resolve ------------------------------------------------

class Frags:
    """Order-independent, alpha-weighted resolve (as a temporal filter resolves dithered,
    sub-pixel coverage): fragments in front of the opaque ground blend over it."""

    def __init__(self, W, H, zbuf):
        self.W, self.H = W, H
        self.zbuf = zbuf.ravel()
        self.acc = np.zeros((H * W, 3))
        self.wsum = np.zeros(H * W)
        self.logT = np.zeros(H * W)

    def add(self, px, py, depth, rgb, alpha):
        px, py = np.asarray(px).astype(np.int64), np.asarray(py).astype(np.int64)
        ok = (px >= 0) & (py >= 0) & (px < self.W) & (py < self.H) & (alpha > 1e-4)
        px, py, depth, rgb, alpha = px[ok], py[ok], depth[ok], rgb[ok], np.minimum(alpha[ok], 0.999)
        pix = py * self.W + px
        front = depth < self.zbuf[pix]
        pix, depth, rgb, alpha = pix[front], depth[front], rgb[front], alpha[front]
        w = alpha * np.clip(10.0 / (1e-5 + (depth / 5.0) ** 2 + (depth / 200.0) ** 6), 1e-2, 3e3)
        n = self.W * self.H
        for c in range(3):
            self.acc[:, c] += np.bincount(pix, weights=rgb[:, c] * w, minlength=n)
        self.wsum += np.bincount(pix, weights=w, minlength=n)
        self.logT += np.bincount(pix, weights=np.log1p(-alpha), minlength=n)

    def resolve(self, background):
        bg = background.reshape(-1, 3)
        T = np.exp(self.logT)[:, None]
        c = self.acc / np.maximum(self.wsum, 1e-12)[:, None]
        return (c * (1.0 - T) + bg * T).reshape(self.H, self.W, 3)

    def coverage(self):
        return (1.0 - np.exp(self.logT)).reshape(self.H, self.W)


def blade_points(base, out2, side2, H, W, lean, curl, t, side, wind_dir, strength, gust, time, phase):
    wave = 0.5 + 0.5 * np.sin((base[:, [0, 2]] @ wind_dir) * 0.35 - time * 2.3 + phase) * \
        (0.7 + 0.3 * np.sin(time * 0.7 + base[:, [0, 2]] @ np.array([0.13, 0.11])))
    bend = strength * (0.35 + 0.65 * (1.0 + (wave * 1.5 - 1.0) * gust)) * 0.6
    horiz = out2 * (H * (lean * t + curl * t * t))[:, None] + wind_dir * (H * bend * t * t)[:, None]
    drop = H * (0.5 * (lean + curl) ** 2 + bend * bend * 0.5) * t * t
    width = W * 0.5 * (1.0 - t ** 1.3) * side
    return base + np.stack([horiz[:, 0] + side2[:, 0] * width, H * t - drop, horiz[:, 1] + side2[:, 1] * width], 1)


def blades(field, cam, mode, time=10.0, wind=(np.array([0.8, 0.6]), 0.35, 0.5), dither=1.0):
    """Blade geometry of the near band: list of per-blade arrays (mode 'old' = feat/vegetation,
    'new' = feat/grass-far). Returns dict with centre lines (4 points), widths, colours, alpha,
    band data."""
    nr = field.near
    p = np.stack([nr["x"], nr["y"], nr["z"]], 1)
    d = np.linalg.norm(p - cam.eye, axis=1)
    e = d  # reference projection
    h2 = hash_u32(nr["h"] ^ np.uint32(0x9E3779B9))
    rank = (h2 & 0xFFFF) / 65536.0
    if mode == "old":
        dens = np.where(d < GRASS_FULL, 1.0, (GRASS_FULL / np.maximum(d, 1e-3)) ** GRASS_FALLOFF) * \
            np.clip((GRASS_MAX - d) / (0.25 * GRASS_MAX), 0, 1)
    else:
        dens = near_density(e)
    sel = (rank < dens) & cam.in_frustum(p, 0.3)
    fade = np.clip((dens - rank) / (0.12 if mode == "old" else NEAR_FADE_WIDTH), 0, 1)
    rnd = ((h2 >> 16) & 255) / 255.0
    if mode == "old":
        scale = fade * (0.75 + 0.5 * rnd)
        alpha = np.ones_like(fade)
    else:
        scale = (0.6 + 0.4 * fade) * (0.75 + 0.5 * rnd)
        alpha = fade * dither
    idx = np.nonzero(sel)[0]
    out = []
    far = np.clip((e - 12.0) / 34.0, 0, 1)
    for blade in range(GRASS_BLADES):
        k = idx
        if mode == "old":
            nb = (GRASS_BLADES + (4.0 - GRASS_BLADES) * far[k] + 0.5).astype(int)
            keep = (blade < nb) & (scale[k] > 0.01)
            kf = np.ones(len(k))
        else:
            bf = GRASS_BLADES + (4.0 - GRASS_BLADES) * far[k]
            kf = np.clip(bf - blade, 0, 1)
            keep = (kf > 0) & (scale[k] > 0.01) & (alpha[k] > 0)
        k, kf = k[keep], kf[keep]
        if not len(k):
            continue
        hb = hash_u32((h2[k] + np.uint32(blade * 7919)).astype(np.uint32))
        r0, r1 = (hb & 255) / 255.0, ((hb >> 8) & 255) / 255.0
        r2, r3 = ((hb >> 16) & 255) / 255.0, (hb >> 24) / 255.0
        if mode == "old":
            nb = (GRASS_BLADES + (4.0 - GRASS_BLADES) * far[k] + 0.5).astype(int)
            az = 6.2832 * (blade + r0 * 0.8) / nb
        else:
            az = 2.3999632 * blade + 6.2832 * (h2[k] >> 24) / 255.0 + r0 * 0.6
        out2 = np.stack([np.cos(az), np.sin(az)], 1)
        side2 = np.stack([-out2[:, 1], out2[:, 0]], 1)
        Hh = (0.28 + 0.42 * r1) * scale[k] * (1.0 if mode == "old" else (0.35 + 0.65 * kf))
        Ww = (0.022 + 0.016 * r2) * (1.0 + 0.8 * far[k]) * (1.0 if mode == "old" else kf)
        lean, curl = 0.08 + 0.3 * r3, 0.1 + 0.25 * r2
        base = p[k] + np.stack([out2[:, 0], np.zeros(len(k)), out2[:, 1]], 1) * (0.02 + 0.06 * r1)[:, None]
        pts = [blade_points(base, out2, side2, Hh, Ww, lean, curl, t, 0.0, wind[0] / np.linalg.norm(wind[0]),
                            wind[1], wind[2], time, r0 * 1.3) for t in (0.0, 1 / 3, 2 / 3, 1.0)]
        terrain = nr["col"][k]
        yellow = np.where(r3 > 0.85, 0.6, 0.0)[:, None]
        tint = (1.0 + (np.array([1.12, 1.04, 0.62]) - 1.0) * yellow) * (0.85 + 0.3 * r2)[:, None]
        tn = nr["n"][k]
        nrm = tn * 0.7 + np.stack([out2[:, 0], np.full(len(k), 0.4), out2[:, 1]], 1) * 0.3
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
        out.append(dict(pts=np.stack(pts, 1), W=Ww, col=terrain * tint, n=nrm, alpha=alpha[k], e=e[k],
                        sheen=np.clip((e[k] - 10.0) / 25.0, 0, 1) if mode == "new" else np.zeros(len(k))))
    return out


def draw_blades(frags, cam, bl, band_colour=None):
    """Blades as tapered ribbons: samples every ~0.5 px along the 3 segments, coverage = width in
    px (clamped to 1) x alpha."""
    for b in bl:
        pts = b["pts"]
        n = len(pts)
        for s in range(3):
            a, c = pts[:, s], pts[:, s + 1]
            ax, ay, az = cam.project(a)
            cx, cy, cz = cam.project(c)
            ok = (az > 0.3) & (cz > 0.3)
            seglen = np.hypot(cx - ax, cy - ay)
            ns = np.clip(np.ceil(seglen * 2.0), 1, 400).astype(int) * ok
            tot = ns.sum()
            if tot == 0:
                continue
            j = np.repeat(np.arange(n), ns)
            off = (np.arange(tot) - np.repeat(np.cumsum(ns) - ns, ns) + 0.5) / ns[j]
            t0, t1 = s / 3.0, (s + 1) / 3.0
            tt = t0 + (t1 - t0) * off
            px = ax[j] + (cx[j] - ax[j]) * off
            py = ay[j] + (cy[j] - ay[j]) * off
            depth = az[j] + (cz[j] - az[j]) * off
            wpx = b["W"][j] * (1.0 - tt ** 1.3) * cam.fy / depth
            cov = np.minimum(wpx, 1.0) * b["alpha"][j]
            # Wider than a pixel: also the neighbours across.
            wpos = a[j] + (c[j] - a[j]) * off[:, None]
            if band_colour is None:
                col = shade_grass(b["col"][j] * (0.7 + 0.6 * tt)[:, None], b["n"][j], wpos, cam.eye, np.ones(len(j)), tt,
                                  b["sheen"][j] * (0.5 + 0.5 * tt))
                col, f = fog(col, depth)
                col = col
            else:
                col = band_colour(b["e"][j])
            frags.add(px, py, depth, col, cov)
            wide = wpx > 1.5
            if wide.any():
                for dx in (-1, 1):
                    frags.add(px[wide] + dx * np.minimum(wpx[wide] / 2, 3), py[wide], depth[wide], col[wide],
                              np.minimum(wpx[wide] / 2 - 0.5, 1.0) * b["alpha"][j][wide])


def cards(field, cam, time=10.0):
    fr = field.far
    p = np.stack([fr["x"], fr["y"], fr["z"]], 1)
    d = np.linalg.norm(p - cam.eye, axis=1)
    e = d
    band = far_band(e)
    h2 = hash_u32(fr["h"] ^ np.uint32(0x85EBCA6B))
    rank = (h2 & 0xFFFF) / 65536.0
    prob = far_card_probability(e)
    alpha = band * np.clip((prob - rank) / (0.25 * prob), 0, 1)
    sel = (band > 0) & (rank < prob) & (alpha >= 0.02) & cam.in_frustum(p, 0.4)
    k = np.nonzero(sel)[0]
    w = np.minimum(far_card_size(e[k])[0], 1.5) * (0.8 + 0.4 * ((h2[k] >> 16) & 255) / 255.0)
    w = np.minimum(w, 2.0 * np.array(FAR_HALF)[fr["cls"][k]])
    seed = h2[k]
    hb = hash_u32((mul32(seed, 0x9E3779B1) + np.uint32(17)).astype(np.uint32))
    r1, r2 = (hb & 255) / 255.0, ((hb >> 8) & 255) / 255.0
    Hc = far_card_size(e[k])[1] * (0.8 + 0.4 * r1)
    tint = (1.0 + (np.array([1.12, 1.04, 0.62]) - 1.0) * (0.09 + 0.12 * r2)[:, None]) * (0.92 + 0.16 * r1)[:, None]
    return dict(p=p[k], w=w, h=Hc, alpha=alpha[k], seed=seed, col=fr["col"][k] * tint, n=fr["n"][k], e=e[k],
                cls=fr["cls"][k])


def draw_cards(frags, cam, cd, band_colour=None):
    """Camera-facing cards as screen rectangles; 7 procedural blades (PSGrassFar)."""
    n = len(cd["w"])
    if n == 0:
        return
    sx, sy, z = cam.project(cd["p"] - np.array([0, 0.04, 0]))
    _, ty, _ = cam.project(cd["p"] + np.stack([np.zeros(n), cd["h"] - 0.04, np.zeros(n)], 1))
    hw = cd["w"] * 0.5 * cam.fy / np.maximum(z, 0.05)
    x0, x1 = sx - hw, sx + hw
    ok = (z > 0.5)
    x0i = np.floor(x0).astype(int)
    x1i = np.ceil(x1).astype(int)
    y0i = np.floor(ty).astype(int)
    y1i = np.ceil(sy).astype(int)
    bw = np.maximum(x1i - x0i, 1) * ok
    bh = np.maximum(y1i - y0i, 1) * ok
    area = bw * bh
    j = np.repeat(np.arange(n), area)
    off = np.arange(area.sum()) - np.repeat(np.cumsum(area) - area, area)
    px = x0i[j] + off % bw[j]
    py = y0i[j] + off // bw[j]
    u = (px + 0.5 - x0[j]) / np.maximum(x1[j] - x0[j], 1e-3)
    v = (sy[j] - (py + 0.5)) / np.maximum(sy[j] - ty[j], 1e-3)
    inside = (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
    j, px, py, u, v = j[inside], px[inside], py[inside], u[inside], v[inside]
    pxu = 1.0 / np.maximum(x1[j] - x0[j], 1e-3)
    cov = np.zeros(len(j))
    along = np.zeros(len(j))
    open_ = np.ones(len(j))
    for b in range(7):
        hk = hash_u32((mul32(cd["seed"][j] >> np.uint32(8), 31) + np.uint32(b * 7919)).astype(np.uint32))
        r0, r1 = (hk & 255) / 255.0, ((hk >> 8) & 255) / 255.0
        r2, r3 = ((hk >> 16) & 255) / 255.0, (hk >> 24) / 255.0
        top = 0.5 + 0.5 * r1
        t = v / top
        valid = t < 1.0
        centre = (b + 0.5 + 0.7 * (r0 - 0.5)) / 7.0 + (r2 - 0.5) * 0.35 * t * t
        half = (0.55 + 0.35 * r3) / 7.0 * 0.5 * (1.0 - np.clip(t, 0, 1) ** 1.3)
        c = np.clip((half - np.abs(u - centre)) / pxu + 0.5, 0, 1) * valid
        open_ = open_ * (1.0 - c)
        better = c > cov
        cov = np.where(better, c, cov)
        along = np.where(better, t, along)
    a = (1.0 - open_) * cd["alpha"][j]
    depth = z[j]
    if band_colour is None:
        wpos = cd["p"][j] + np.stack([np.zeros(len(j)), cd["h"][j] * v, np.zeros(len(j))], 1)
        col = shade_grass(cd["col"][j] * (0.7 + 0.6 * along)[:, None], cd["n"][j], wpos, cam.eye, np.ones(len(j)),
                          along, np.ones(len(j)))
        col, _ = fog(col, depth)
    else:
        col = band_colour(cd["e"][j], far=True)
    frags.add(px, py, depth, col, a)


# ---- Commands -------------------------------------------------------------------------------------

def cmd_noise(_a):
    rng = np.random.default_rng(1)
    p = rng.uniform(-5000, 5000, size=(4_000_000, 2))
    for seed, lo, hi, name in ((0xCC9E2D51, 0.18, 0.62, "kCreviceMean1"), (0xE6546B64, 0.25, 0.70, "kCreviceMean2")):
        v = value_noise_d(p, seed)[0]
        crev = 1.0 - smoothstep(lo, hi, v)
        print("%s = %.4f (noise mean %.4f, std %.4f)" % (name, crev.mean(), v.mean(), v.std()))
    # Mean of the whole modulation for a flat sunlit ground seen at 3 distances (octaves on / off).
    n = np.tile([0.0, 1.0, 0.0], (len(p), 1))
    pos = np.stack([p[:, 0], np.zeros(len(p)), p[:, 1]], 1)
    for d, fp in ((20.0, 0.02), (80.0, 0.2), (400.0, 2.0)):
        v = np.tile(np.array([0.0, 2.6, d]) / np.hypot(2.6, d), (len(p), 1))
        m = ground_modulation(pos, n, v, np.full(len(p), fp), np.full(len(p), d))
        print("distance %4.0f m, footprint %.2f m: mean multiplier %s, std %s" % (d, fp, np.round(m.mean(0), 3),
                                                                                   np.round(m.std(0), 3)))
    return 0


def view_score(track, cam_eye, cam_tgt, pts):
    cam = Camera(cam_eye, cam_tgt, 1920, 800)
    sx, sy, z = cam.project(pts)
    vis = (z > 1) & (sx >= 0) & (sx < cam.W) & (sy >= 0) & (sy < cam.H)
    d = np.linalg.norm(pts - cam.eye, axis=1)
    return int((vis & (d < 55)).sum()), int((vis & (d >= 55) & (d < 250)).sum())


def grass_samples(track, n=200000, seed=3):
    g = track.grass[~track.fill_tri[track.grass]]
    P = track.pos[track.tri[g]]
    area = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    rng = np.random.default_rng(seed)
    k = rng.choice(len(g), size=n, p=area / area.sum())
    a, b = rng.random(n), rng.random(n)
    flip = a + b > 1
    a[flip], b[flip] = 1 - a[flip], 1 - b[flip]
    return P[k, 0] + (P[k, 1] - P[k, 0]) * a[:, None] + (P[k, 2] - P[k, 0]) * b[:, None], area.sum()


def cmd_find(a):
    t = Track(a.scrm)
    pts, area = grass_samples(t)
    per = area / len(pts)
    _, _, L = chase_camera(t, 0.0)
    rows = []
    for s in np.arange(0, L, 25.0):
        eye, tgt, _ = chase_camera(t, s)
        nn, ff = view_score(t, eye, tgt, pts)
        rows.append((s, nn * per, ff * per))
    rows.sort(key=lambda r: -r[2])
    print("%s: lap %.0f m, grass %.0f m2 (track's own)" % (a.scrm, L, area))
    print("most far-band grass in view (m2): " + ", ".join("%.0f m: %.0f (near %.0f)" % (s, f, n) for s, n, f in rows[:8]))
    rows.sort(key=lambda r: -r[1])
    print("most near grass in view (m2): " + ", ".join("%.0f m: %.0f (far %.0f)" % (s, n, f) for s, n, f in rows[:8]))
    return 0


BAND_NEAR = np.array([0.25, 0.85, 0.25])
BAND_BLEND = np.array([0.95, 0.85, 0.15])
BAND_FAR = np.array([0.25, 0.5, 0.95])
BAND_GROUND = np.array([0.9, 0.25, 0.25])


def band_colour(e, far=False):
    e = np.asarray(e, float)
    if far:
        c = np.where((e < FAR_FULL)[:, None], BAND_BLEND, BAND_FAR)
    else:
        c = np.where((e > GRASS_MAX * 0.75)[:, None], BAND_BLEND, BAND_NEAR)
    return c


def render_views(t, cam, label):
    """before / after / bands images (0..1 float) and profiles."""
    zbuf, ground, tbuf = raster_ground(t, cam)
    fogc = t.fog_rgb / 255.0
    world = pixel_world(cam, zbuf)
    dist = np.linalg.norm(world - cam.eye, axis=2)
    valid = np.isfinite(zbuf)
    grass_px = valid & (tbuf >= 0) & t.is_grass[np.maximum(tbuf, 0)]
    sky = np.ones_like(ground) * fogc
    f = (1.0 - np.exp(-dist * FOG_DENSITY))[..., None]
    base = np.where(valid[..., None], ground * (1 - f) + fogc * f, sky)
    # Ground modulation (after).
    after_ground = base.copy()
    gi = np.nonzero(grass_px)
    if len(gi[0]):
        P = world[gi]
        T = tbuf[gi]
        tri = t.tri[T]
        nrm = np.cross(t.pos[tri[:, 1]] - t.pos[tri[:, 0]], t.pos[tri[:, 2]] - t.pos[tri[:, 0]])
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
        v = cam.eye - P
        dd = np.linalg.norm(v, axis=1)
        v /= dd[:, None]
        nrm *= np.where((nrm * v).sum(1) < 0, -1.0, 1.0)[:, None]
        # Footprint: the pixel's size on the ground (metres), as max(|ddx|, |ddy|) of world xz.
        fp = dd / cam.fy / np.maximum(np.abs((v * nrm).sum(1)), 0.02) * 1.0
        fp = np.maximum(fp, dd / cam.fy)
        m = ground_modulation(P, nrm, v, fp, dd)
        fogm = 1.0 - np.exp(-dd * FOG_DENSITY)
        m = m + (1.0 - m) * fogm[:, None]
        after_ground[gi] = base[gi] * m
    centre = cam.eye[[0, 2]] + cam.f[[0, 2]] * 120.0
    field = Field(t, cam.eye[[0, 2]], near_r=62.0, far_r=262.0)
    before = Frags(cam.W, cam.H, zbuf)
    draw_blades(before, cam, blades(field, cam, "old"))
    after = Frags(cam.W, cam.H, zbuf)
    draw_blades(after, cam, blades(field, cam, "new"))
    cd = cards(field, cam)
    draw_cards(after, cam, cd)
    bands = Frags(cam.W, cam.H, zbuf)
    draw_blades(bands, cam, blades(field, cam, "new"), band_colour=band_colour)
    draw_cards(bands, cam, cd, band_colour=band_colour)
    img_before = before.resolve(base)
    img_after = after.resolve(after_ground)
    luma = (img_after @ np.array([0.3, 0.59, 0.11]))[..., None]
    bg = luma * 0.55 + 0.1
    eff = dist
    tint = np.where((grass_px & (eff >= FAR_END))[..., None], BAND_GROUND,
                    np.where((grass_px & (eff >= GRASS_MAX))[..., None], BAND_FAR * 0.6, np.where(grass_px[..., None], BAND_NEAR * 0.6, 0.0)))
    bg = np.where(grass_px[..., None], bg * 0.5 + tint * 0.5, bg)
    img_bands = bands.resolve(bg)
    stats = dict(cards=len(cd["w"]), card_cls=np.bincount(cd["cls"], minlength=4).tolist() if len(cd["w"]) else [0] * 4,
                 grass_px=grass_px, dist=dist, before=img_before, after=img_after, cov_b=before.coverage(),
                 cov_a=after.coverage(), field=field, base=base)
    nb = sum(len(b["W"]) for b in blades(field, cam, "new"))
    ob = sum(len(b["W"]) for b in blades(field, cam, "old"))
    stats["blades_new"], stats["blades_old"] = nb, ob
    return img_before, img_after, img_bands, stats


def to_png(img):
    return Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))


def profile_chart(stats, path, title):
    """Mean luminance and grass coverage of grass pixels against the distance (2.5 m bins)."""
    d = stats["dist"]
    g = stats["grass_px"]
    bins = np.arange(5.0, 400.0, 2.5)
    rows = []
    lumb = stats["base"] @ np.array([0.3, 0.59, 0.11])
    for name, img, cov in (("before", stats["before"], stats["cov_b"]), ("after", stats["after"], stats["cov_a"])):
        lum = img @ np.array([0.3, 0.59, 0.11])
        k = np.digitize(d[g], bins)
        s = np.bincount(k, weights=lum[g], minlength=len(bins) + 1)
        sb = np.bincount(k, weights=lumb[g], minlength=len(bins) + 1)
        s = s / np.maximum(sb, 1e-6) * 0.5 * np.bincount(k, minlength=len(bins) + 1)  # relative, 0.5 = texture
        c = np.bincount(k, minlength=len(bins) + 1)
        cv = np.bincount(k, weights=cov[g], minlength=len(bins) + 1)
        rows.append((name, np.where(c > 30, s / np.maximum(c, 1), np.nan)[1:len(bins)],
                     np.where(c > 30, cv / np.maximum(c, 1), np.nan)[1:len(bins)]))
    W, H = 900, 420
    im = Image.new("RGB", (W, H), (250, 250, 248))
    dr = ImageDraw.Draw(im)
    x0, x1, y0, y1 = 60, W - 20, 40, H - 40
    xs = lambda v: x0 + (math.log(v) - math.log(5)) / (math.log(400) - math.log(5)) * (x1 - x0)
    ys = lambda v: y1 - v * (y1 - y0)
    for v in (10, 22, 40, 55, 100, 200, 250, 400):
        X = xs(v)
        dr.line((X, y0, X, y1), fill=(225, 225, 225))
        dr.text((X - 8, y1 + 6), "%d" % v, fill=(90, 90, 90))
    for band, col in (((40, 55), (255, 236, 170)), ((200, 250), (255, 210, 210))):
        dr.rectangle((xs(band[0]), y0, xs(band[1]), y1), outline=col)
    dr.text((x0, 12), title + "  (grass pixels: brightness / plain ground x 0.5 solid, coverage dashed; x: distance m, log)", fill=(30, 30, 30))
    colours = {"before": (150, 150, 150), "after": (30, 110, 60)}
    centres = 0.5 * (bins[:-1] + bins[1:])
    steps = {}
    for name, lum, cov in rows:
        for series, dash in ((lum, False), (cov, True)):
            pts = [(xs(c), ys(v)) for c, v in zip(centres, series) if np.isfinite(v)]
            for i in range(len(pts) - 1):
                if dash and i % 2:
                    continue
                dr.line(pts[i] + pts[i + 1], fill=colours[name], width=2)
        # Ring metric: mean luminance just inside vs just outside each band edge (relative), and
        # the same jump between two windows away from any edge (texture variation).
        lum_all = stats[name] @ np.array([0.3, 0.59, 0.11])

        lum_base = stats["base"] @ np.array([0.3, 0.59, 0.11])

        def window(lo, hi):
            # Brightness of the grass relative to the plain ground texture there (content-free).
            m = g & (d >= lo) & (d < hi)
            return lum_all[m].mean() / max(lum_base[m].mean(), 1e-3) if m.sum() > 200 else float("nan")

        def jump(a0, a1, b0, b1):
            x, y = window(a0, a1), window(b0, b1)
            return abs(y - x) / max(x, 1e-3)
        steps[name] = (jump(34.0, 42.0, 55.0, 63.0), jump(185.0, 200.0, 255.0, 270.0), jump(70.0, 85.0, 100.0, 115.0))
    im.save(path)
    return steps


def cmd_preview(a):
    t = Track(a.scrm)
    W, H = (int(v) for v in a.size.lower().split("x"))
    os.makedirs(a.out, exist_ok=True)
    name = a.name or os.path.splitext(os.path.basename(a.scrm))[0]
    for s in [float(v) for v in a.at.split(",")]:
        eye, tgt, _ = chase_camera(t, s)
        cam = Camera(eye, tgt, W, H)
        b, af, bands, st = render_views(t, cam, name)
        tag = "%s_%04d" % (name, int(s))
        for img, kind in ((b, "before"), (af, "after"), (bands, "bands")):
            to_png(img).save(os.path.join(a.out, "%s_%s.png" % (tag, kind)))
        sheet = Image.new("RGB", (W, H * 3 + 60), (0, 0, 0))
        for k, (img, kind) in enumerate(((b, "before (feat/vegetation)"), (af, "after (feat/grass-far)"),
                                         (bands, "bands: green blades, yellow blend 40-55 m, blue far cards, red ground only"))):
            sheet.paste(to_png(img), (0, k * (H + 20) + 20))
            ImageDraw.Draw(sheet).text((6, k * (H + 20) + 4), "%s at %.0f m: %s" % (name, s, kind), fill=(255, 255, 255))
        sheet.save(os.path.join(a.out, "%s_sheet.png" % tag))
        steps = profile_chart(st, os.path.join(a.out, "%s_profile.png" % tag), "%s at %.0f m" % (name, s))
        print("%s at %.0f m: blades old %d / new %d, cards %d (by road clearance class 0..3: %s); mean luminance "
              "jump across the near band's end (34-42 vs 55-63 m) before %.3f, after %.3f; across the far band's end "
              "(185-200 vs 255-270 m) before %.3f, after %.3f; reference jump inside the far band (70-85 vs "
              "100-115 m) before %.3f, after %.3f"
              % (name, s, st["blades_old"], st["blades_new"], st["cards"], st["card_cls"], steps["before"][0],
                 steps["after"][0], steps["before"][1], steps["after"][1], steps["before"][2], steps["after"][2]))
    return 0


def cmd_roads(a):
    """Independent road test: every far card's footprint (a disc of its half-width, 16 directions
    x 3 radii) and every blade cluster's point against the blockers."""
    t = Track(a.scrm)
    tot_cards = tot_bad = tot_cl = bad_cl = 0
    worst = []
    for s in [float(v) for v in a.at.split(",")]:
        eye, tgt, _ = chase_camera(t, s)
        cam = Camera(eye, tgt, 1920, 800)
        field = Field(t, eye[[0, 2]])
        # Every card at the largest width it reaches anywhere in the band (worst case: any camera).
        fr = field.far
        h2 = hash_u32(fr["h"] ^ np.uint32(0x85EBCA6B))
        wmax = np.minimum(1.5 * 1.2, 2.0 * np.array(FAR_HALF)[fr["cls"]])
        x, z, y = fr["x"], fr["z"], fr["y"]
        n = np.stack([fr["n"][:, 0], fr["n"][:, 1], fr["n"][:, 2]], 1)
        bad = np.zeros(len(x), bool)
        for frac in (0.35, 0.7, 1.0):
            for k in range(16):
                ang = 2 * math.pi * k / 16
                r = 0.5 * wmax * frac
                qx, qz = x + r * math.cos(ang), z + r * math.sin(ang)
                qy = y - (n[:, 0] * r * math.cos(ang) + n[:, 2] * r * math.sin(ang)) / np.maximum(n[:, 1], 0.3)
                bad |= field.block_loc.covered(qx, qz, qy)
        tot_cards += len(x)
        tot_bad += int(bad.sum())
        if bad.any():
            worst.append((s, int(bad.sum())))
        nr = field.near
        cl_bad = field.block_loc.covered(nr["x"], nr["z"], nr["y"])
        tot_cl += len(nr["x"])
        bad_cl += int(cl_bad.sum())
        print("at %.0f m: %d far cells able to hold a card, %d whose widest card would touch the road or a kerb; "
              "%d blade clusters, %d on the road" % (s, len(x), int(bad.sum()), len(nr["x"]), int(cl_bad.sum())))
    print("total: far cells %d, touching %d (%.3f %%); clusters %d on the road %d" %
          (tot_cards, tot_bad, 100.0 * tot_bad / max(tot_cards, 1), tot_cl, bad_cl))
    return 0


# ---- Fly-through -------------------------------------------------------------------------------

def read_path(path):
    rows = np.loadtxt(path, delimiter=",", skiprows=1)
    return rows


def tree_lod_distance(r):
    return np.clip(45.0 + 3.0 * r, 55.0, 110.0)


def tree_impostor_distance(r):
    return np.maximum(220.0, 20.0 * r)


def plant_centres(t):
    veg = t.veg
    inst = veg["instances"]
    protos = veg["protos"]
    pos = np.stack([inst["pos"][:, 0], inst["pos"][:, 1], inst["pos"][:, 2]], 1).astype(float)
    sc = inst["scale"].astype(float)
    cent = np.array([protos[p]["centre"] for p in inst["proto"]], float)
    rad = np.array([protos[p]["radius"] for p in inst["proto"]], float) * sc
    c, s = inst["cos"].astype(float), inst["sin"].astype(float)
    C = pos + np.stack([cent[:, 0] * sc * c - cent[:, 2] * sc * s, cent[:, 1] * sc, cent[:, 0] * sc * s + cent[:, 2] * sc * c], 1)
    return C, rad


def simulate_trees(t, cams, mode, fps=60.0, draw_distance=2850.0):
    """Per frame and plant: weights of LOD0 / LOD1 / impostor (old, feat/vegetation: LOD0 to LOD1
    across a 12 m distance band with a fixed screen dither; new: hysteresis, 0.6 s time fade,
    impostors, fog-tied far fade) and the projected area (px at 3840 x 1600)."""
    C, rad = plant_centres(t)
    lodD = tree_lod_distance(rad)
    impD = tree_impostor_distance(rad)
    F, N = len(cams), len(C)
    Wt = np.zeros((F, N, 3))
    area = np.zeros((F, N))
    lod = np.zeros(N, int)
    frm = np.zeros(N, int)
    tt = np.ones(N)
    last = None
    toggles = np.zeros(N, int)
    last_change = np.full(N, -1e9)
    quick = 0
    for i, (eye, tgt, fov) in enumerate(cams):
        d = np.linalg.norm(C - eye, axis=1)
        cam = Camera(eye, tgt, 3840, 1600, fov)
        sx, sy, z = cam.project(C)
        # Projected disc (radius by the distance, not the depth: a plant beside the camera is not
        # huge), clipped to the screen; about half of it is foliage.
        rpx = rad * cam.fy / np.maximum(d, rad)
        ox = np.clip(np.minimum(sx + rpx, 3840) - np.maximum(sx - rpx, 0), 0, None)
        oy = np.clip(np.minimum(sy + rpx, 1600) - np.maximum(sy - rpx, 0), 0, None)
        frac = (ox * oy) / np.maximum(4 * rpx * rpx, 1e-6)
        area[i] = np.where(z > 0.5, math.pi * rpx ** 2 * 0.5 * frac, 0.0)
        if mode == "old":
            x = np.clip((d - lodD) / 12.0, 0, 1)
            Wt[i, :, 0] = 1 - x
            Wt[i, :, 1] = x
            continue
        snap = last is None or np.linalg.norm(eye - last) > 40.0
        last = eye
        if snap:
            lod = np.where(d < lodD, 0, np.where(d < impD, 1, 2))
            frm = lod.copy()
            tt[:] = 1.0
        else:
            want = lod.copy()
            want[(lod == 0) & (d > lodD + VEG_LOD_HYST)] = 1
            want[(lod == 0) & (d > impD + VEG_IMP_HYST)] = 2
            want[(lod == 1) & (d < lodD - VEG_LOD_HYST)] = 0
            want[(lod == 1) & (d > impD + VEG_IMP_HYST)] = 2
            m2 = (lod == 2) & (d < impD - VEG_IMP_HYST)
            want[m2] = np.where(d[m2] < lodD[m2] - VEG_LOD_HYST, 0, 1)
            ch = want != lod
            quick += int((ch & (i - last_change < fps)).sum())  # flipped back within a second
            last_change[ch] = i
            toggles += ch
            rev = ch & (tt < 1) & (frm == want)
            tt = np.where(rev, 1 - tt, np.where(ch, 0.0, tt))
            frm = np.where(ch, lod, frm)
            lod = want
            tt = np.minimum(1.0, tt + 1.0 / fps / VEG_FADE_SECONDS)
        a = np.clip((draw_distance - d) / (0.2 * draw_distance), 0, 1)
        settled = (tt >= 1) | (frm == lod)
        for L in range(3):
            Wt[i, :, L] = a * np.where(settled, lod == L, (lod == L) * tt + (frm == L) * (1 - tt))
    return Wt, area, int(toggles.sum()), quick


def blade_weights(field, eye, idx, mode):
    """Drawn area (m^2) per cell and blade of the near cells idx (feat/vegetation 'old' or
    feat/grass-far 'new') for a camera at eye: what each blade contributes, so a change between
    frames at the same projection is a representation change, not motion."""
    nr = field.near
    p = np.stack([nr["x"][idx], nr["y"][idx], nr["z"][idx]], 1)
    d = np.linalg.norm(p - eye, axis=1)
    h2 = hash_u32(nr["h"][idx] ^ np.uint32(0x9E3779B9))
    rank = (h2 & 0xFFFF) / 65536.0
    dens = near_density(d)
    on = rank < dens
    fade = np.clip((dens - rank) / (0.12 if mode == "old" else NEAR_FADE_WIDTH), 0, 1) * on
    rnd = ((h2 >> 16) & 255) / 255.0
    far = np.clip((d - 12.0) / 34.0, 0, 1)
    out = np.zeros((len(d), GRASS_BLADES))
    for blade in range(GRASS_BLADES):
        hb = hash_u32((h2 + np.uint32(blade * 7919)).astype(np.uint32))
        r1, r2 = ((hb >> 8) & 255) / 255.0, ((hb >> 16) & 255) / 255.0
        if mode == "old":
            nb = (GRASS_BLADES + (4.0 - GRASS_BLADES) * far + 0.5).astype(int)
            Hh = (0.28 + 0.42 * r1) * fade * (0.75 + 0.5 * rnd)
            Ww = (0.022 + 0.016 * r2) * (1 + 0.8 * far)
            wgt = (blade < nb) * on
        else:
            kf = np.clip(GRASS_BLADES + (4.0 - GRASS_BLADES) * far - blade, 0, 1)
            Hh = (0.28 + 0.42 * r1) * (0.6 + 0.4 * fade) * (0.75 + 0.5 * rnd) * (0.35 + 0.65 * kf)
            Ww = (0.022 + 0.016 * r2) * (1 + 0.8 * far) * kf
            wgt = fade
        out[:, blade] = Hh * Ww * 0.55 * wgt
    return out, p


def card_weights(field, eye, idx):
    fr = field.far
    p = np.stack([fr["x"][idx], fr["y"][idx], fr["z"][idx]], 1)
    d = np.linalg.norm(p - eye, axis=1)
    band = far_band(d)
    h2 = hash_u32(fr["h"][idx] ^ np.uint32(0x85EBCA6B))
    rank = (h2 & 0xFFFF) / 65536.0
    prob = far_card_probability(d)
    alpha = band * np.clip((prob - rank) / (0.25 * prob), 0, 1) * (rank < prob)
    alpha = np.where(alpha >= 0.02, alpha, 0.0)
    w = np.minimum(far_card_size(d)[0], 1.5) * (0.8 + 0.4 * ((h2 >> 16) & 255) / 255.0)
    w = np.minimum(w, 2.0 * np.array(FAR_HALF)[fr["cls"][idx]])
    return w * far_card_size(d)[1] * 0.3 * alpha, p


def cmd_flythrough(a):
    t = Track(a.scrm)
    rows = read_path(a.path)
    start = a.start
    if a.near_at is not None:
        eye_s, _, _ = chase_camera(t, a.near_at)
        k = int(np.argmin(np.linalg.norm(rows[:, 1:4] - eye_s, axis=1)))
        start = max(0.0, rows[k, 0] - 3.0)
        print("closest approach to the chase camera at %.0f m: %.1f m at %.2f s" %
              (a.near_at, np.linalg.norm(rows[k, 1:4] - eye_s), rows[k, 0]))
    all_cams = [(r[1:4], r[4:7], r[7]) for r in rows]  # trees: the whole path (cheap)
    sel = (rows[:, 0] >= start) & (rows[:, 0] <= start + a.seconds)
    rows = rows[sel]
    cams = [(r[1:4], r[4:7], r[7]) for r in rows]
    os.makedirs(a.out, exist_ok=True)
    name = a.name or os.path.splitext(os.path.basename(a.scrm))[0]
    eyes = np.array([c[0] for c in cams])
    speed = np.linalg.norm(np.diff(eyes, axis=0), axis=1) * 60.0
    report = ["%s fly-through (grass): %d frames (1/60 s) from %.2f s, camera %.0f km/h mean, %.0f max; changed pixels are "
              "at 3840 x 1600 (reference projection), from representation changes only (weights at frame t-1 vs t, "
              "both projected at t)" % (name, len(cams), start, speed.mean() * 3.6, speed.max() * 3.6)]
    # Trees (whole path).
    report.append("trees: the whole path, %d frames (%.0f s)" % (len(all_cams), len(all_cams) / 60.0))
    for mode in ("old", "new"):
        Wt, area, toggles, quick = simulate_trees(t, all_cams, mode)
        dW = np.abs(np.diff(Wt, axis=0)).sum(2) * 0.5  # share of a plant's pixels changing representation
        pops = dW * area[1:]
        per_frame = pops.sum(1)
        line = "trees %s: largest single-plant change in one frame %.0f px, per frame changed pixels mean %.0f, max %.0f" % (
            mode, pops.max(), per_frame.mean(), per_frame.max())
        if mode == "old":
            band = (Wt[:, :, 0] > 0) & (Wt[:, :, 1] > 0) & (area > 0)
            line += "; plant-frames inside the 12 m band (fixed screen-space dither, not resolved by DLAA) %d" % int(band.sum())
        else:
            fading = ((Wt > 0).sum(2) > 1) & (area > 0)
            line += ("; plant-frames in a dithered fade (temporal, resolved) %d; LOD changes %d, back within 1 s %d"
                     % (int(fading.sum()), toggles, quick))
        report.append(line)
    # Grass: near cells within 58 m and far cells within 255 m of each frame's camera, from fields
    # re-centred every 60 m (the weights are a function of the cell and the eye only).
    stats = {m: dict(single=0.0, frame=[], events=[], band=np.zeros(4), cards=0.0) for m in ("old", "new")}
    field, centre = None, None
    prev = {}
    for i, (eye, tgt, fov) in enumerate(cams):
        if field is None or np.linalg.norm(eye[[0, 2]] - centre) > 50.0:
            centre = eye[[0, 2]].copy()
            field = Field(t, centre, near_r=112.0, far_r=310.0, clearance=False)
            prev = {}
        cam = Camera(eye, tgt, 3840, 1600, fov)
        nr, fr = field.near, field.far
        dn = np.hypot(nr["x"] - eye[0], nr["z"] - eye[2])
        df = np.hypot(fr["x"] - eye[0], fr["z"] - eye[2])
        nidx = np.nonzero(dn < 58.0)[0]
        fidx = np.nonzero(df < 255.0)[0]
        for mode in ("old", "new"):
            w, p = blade_weights(field, eye, nidx, mode)
            sx, sy, z = cam.project(p)
            onscr = (z > 0.5) & (sx > -50) & (sx < 3890) & (sy > -50) & (sy < 1650)
            k2 = (cam.fy / np.maximum(z, 0.5)) ** 2 * onscr
            W = np.zeros((len(nr["x"]), GRASS_BLADES))
            W[nidx] = w
            if mode == "new":
                cw, cp = card_weights(field, eye, fidx)
                csx, csy, cz = cam.project(cp)
                con = (cz > 0.5) & (csx > -50) & (csx < 3890) & (csy > -50) & (csy < 1650)
                ck2 = (cam.fy / np.maximum(cz, 0.5)) ** 2 * con
                CW = np.zeros(len(fr["x"]))
                CW[fidx] = cw
            if mode in prev:
                s = stats[mode]
                Wp = prev[mode][0]
                dpx = np.abs(w - Wp[nidx]) * k2[:, None]
                single = dpx.max() if dpx.size else 0.0
                total = dpx.sum()
                appear = ((Wp[nidx] == 0) & (w > 0)) | ((Wp[nidx] > 0) & (w == 0))
                events = int((appear & (dpx > 4.0)).sum())
                bands = np.digitize(np.linalg.norm(p - eye, axis=1), [22.0, 41.25, 55.0])
                for b in range(4):
                    if (bands == b).any():
                        s["band"][b] = max(s["band"][b], dpx[bands == b].max())
                if mode == "new":
                    dcp = np.abs(cw - prev[mode][1][fidx]) * ck2
                    s["cards"] = max(s["cards"], dcp.max() if dcp.size else 0.0)
                    single = max(single, s["cards"])
                    total += dcp.sum()
                    cap = ((prev[mode][1][fidx] == 0) & (cw > 0)) | ((prev[mode][1][fidx] > 0) & (cw == 0))
                    events += int((cap & (dcp > 4.0)).sum())
                s["single"] = max(s["single"], single)
                s["frame"].append(total)
                s["events"].append(events)
            prev[mode] = (W, CW if mode == "new" else None)
    for mode in ("old", "new"):
        s = stats[mode]
        fr_ = np.array(s["frame"]) if s["frame"] else np.zeros(1)
        report.append("grass %s: largest single blade / card change in one frame %.1f px; per frame changed pixels mean "
                      "%.0f, max %.0f; appear / vanish events > 4 px per frame mean %.2f, max %d; largest by band "
                      "(blades 0-22, 22-41, 41-55, 55+ m) %s px%s" %
                      (mode, s["single"], fr_.mean(), fr_.max(), np.mean(s["events"]) if s["events"] else 0.0,
                       max(s["events"]) if s["events"] else 0, np.round(s["band"], 1).tolist(),
                       "; far cards largest %.1f px" % s["cards"] if mode == "new" else ""))
    with open(os.path.join(a.out, "%s_flythrough.txt" % name), "w") as fh:
        fh.write("\n".join(report) + "\n")
    for line in report:
        print(line)
    if a.strips:
        tree_strip(t, all_cams, a, name)
        grass_strip(t, cams, a, name)
    return 0


def ign(px, py):
    return np.mod(52.9829189 * np.mod(px * 0.06711056 + py * 0.00583715, 1.0), 1.0)


def tree_strip(t, cams, a, name):
    """A plant crossing its LOD0 / LOD1 switch: 8 consecutive frames of its silhouette with LOD0
    green and LOD1 orange, as the temporal filter sees it (exponential history, 0.1 per frame):
    old = 12 m distance band with a fixed screen dither; new = 0.6 s time fade with the per-frame
    threshold (golden-ratio step), plus the raw dither of the frame."""
    C, rad = plant_centres(t)
    lodD = tree_lod_distance(rad)
    eyes = np.array([c[0] for c in cams])
    best = None
    for k in range(len(C)):
        d = np.linalg.norm(eyes - C[k], axis=1)
        x = np.nonzero((d[:-1] < lodD[k] + VEG_LOD_HYST) & (d[1:] >= lodD[k] + VEG_LOD_HYST))[0]
        if len(x):
            best = (k, int(x[0]))
            break
        x = np.nonzero((d[:-1] > lodD[k]) & (d[1:] <= lodD[k]))[0]
        if len(x) and best is None:
            best = (k, int(x[0]))
    if best is None:
        print("tree strip: no plant crosses its LOD distance in this window")
        return
    k, i0 = best
    proto = int(t.veg["instances"]["proto"][k])
    S = 128
    phi = 0.3
    sil0 = ortho_silhouette(t, proto, phi, S=S, lod="lod0") >= 0.5
    sil1 = ortho_silhouette(t, proto, phi, S=S, lod="lod1") >= 0.5
    yy, xx = np.mgrid[0:S, 0:S] + 0.5
    green, orange = np.array([0.25, 0.75, 0.3]), np.array([0.95, 0.55, 0.15])
    bg = np.array([0.55, 0.62, 0.75])
    frames = list(range(max(0, i0 - 2), min(len(cams), i0 + 40)))
    hist = {"old": None, "new": None}
    tiles = {"old": [], "new": [], "raw": []}
    tnew = 0.0
    for n, i in enumerate(frames):
        d = np.linalg.norm(cams[i][0] - C[k])
        fade_old = np.clip((d - lodD[k]) / 12.0, 0, 1)                     # LOD1 share
        if d > lodD[k] + VEG_LOD_HYST:
            tnew = min(1.0, tnew + 1.0 / 60.0 / VEG_FADE_SECONDS)
        for mode in ("old", "new"):
            nz = ign(xx, yy) if mode == "old" else np.mod(ign(xx, yy) + 0.61803399 * i, 1.0)
            share = fade_old if mode == "old" else tnew
            show1 = nz < share
            img = np.where((show1 & sil1)[..., None], orange, np.where((~show1 & sil0)[..., None], green, bg))
            h = hist[mode]
            hist[mode] = img if h is None else h * 0.9 + img * 0.1
            if mode == "new":
                tiles["raw"].append(img)
        if n % 5 == 0 and len(tiles["old"]) < 8:
            tiles["old"].append(hist["old"].copy())
            tiles["new"].append(hist["new"].copy())
    cols = len(tiles["old"])
    sheet = Image.new("RGB", (cols * S, 2 * S + 60), (0, 0, 0))
    for r, mode in enumerate(("old", "new")):
        for c, im in enumerate(tiles[mode]):
            sheet.paste(to_png(im), (c * S, r * (S + 25) + 25))
        ImageDraw.Draw(sheet).text((4, r * (S + 25) + 6), "%s plant %d (r %.1f m, LOD distance %.0f m), every 5th frame from "
                                   "%d, DLAA-like history: %s" % (name, k, rad[k], lodD[k], frames[0],
                                                                  "feat/vegetation fixed dither, 12 m band" if mode == "old"
                                                                  else "feat/grass-far temporal dither, 0.6 s"),
                                   fill=(255, 255, 255))
    sheet.save(os.path.join(a.out, "%s_strip_tree_lod.png" % name))
    print("tree strip: plant %d, frames %d.. -> %s_strip_tree_lod.png" % (k, frames[0], name))


def grass_strip(t, cams, a, name):
    """Consecutive frames of the near band's end and the far band's start (crop of the middle of
    the view, 960 x 400 renders), old vs new."""
    i0 = min(int(a.strip_at * 60), len(cams) - 6)
    frames = list(range(max(i0, 0), max(i0, 0) + 6))
    W, H = 960, 400
    tiles = {"old": [], "new": []}
    for i in frames:
        eye, tgt, fov = cams[i]
        cam = Camera(eye, tgt, W, H, fov)
        zbuf, ground, tbuf = raster_ground(t, cam, max_dist=400.0)
        dist = np.linalg.norm(pixel_world(cam, zbuf) - cam.eye, axis=2)
        f = (1.0 - np.exp(-dist * FOG_DENSITY))[..., None]
        valid = np.isfinite(zbuf)
        fogc = t.fog_rgb / 255.0
        base = np.where(valid[..., None], ground * (1 - f) + fogc * f, fogc)
        field = Field(t, eye[[0, 2]], near_r=62.0, far_r=130.0)
        for mode in ("old", "new"):
            fr = Frags(W, H, zbuf)
            draw_blades(fr, cam, blades(field, cam, mode))
            if mode == "new":
                draw_cards(fr, cam, cards(field, cam))
            tiles[mode].append(to_png(fr.resolve(base)).crop((W // 4, H // 3, 3 * W // 4, 2 * H // 3)))
    tw, th = tiles["old"][0].size
    sheet = Image.new("RGB", (tw * 3, (th + 20) * 4), (0, 0, 0))
    for r, mode in enumerate(("old", "new")):
        for c, im in enumerate(tiles[mode]):
            x, y = (c % 3) * tw, (r * 2 + c // 3) * (th + 20) + 20
            sheet.paste(im, (x, y))
        ImageDraw.Draw(sheet).text((4, r * 2 * (th + 20) + 4), "%s frames %d-%d (1/60 s, left to right, two rows): %s" %
                                   (name, frames[0], frames[-1], "feat/vegetation" if mode == "old" else "feat/grass-far"),
                                   fill=(255, 255, 255))
    sheet.save(os.path.join(a.out, "%s_strip_grass_%d.png" % (name, frames[0])))
    print("grass strip: frames %d-%d -> %s_strip_grass_%d.png" % (frames[0], frames[-1], name, frames[0]))


def ortho_silhouette(t, proto, phi, S=128, ss=2, lod="lod1"):
    """LOD1 of a prototype seen from azimuth phi (prototype space, from (cos, 0, sin) towards the
    centre), orthographic over the bounding square, leaves alpha-tested at mip 0: coverage
    (S x S, 2 x 2 supersampled), an independent copy of BakeImpostors' projection."""
    veg = t.veg
    pr = veg["protos"][proto]
    c = np.array(pr["centre"], float)
    r = max(pr["radius"], 0.05)
    s0, n0 = pr[lod]
    idx = t.I[s0:s0 + n0].reshape(-1, 3)
    P = t.pos[idx] - c
    dx, dz = math.cos(phi), math.sin(phi)
    rx, rz = -math.sin(phi), math.cos(phi)
    N = S * ss
    sx = (0.5 + (P[:, :, 0] * rx + P[:, :, 2] * rz) / (2 * r)) * N
    sy = (0.5 - P[:, :, 1] / (2 * r)) * N
    sz = P[:, :, 0] * dx + P[:, :, 2] * dz
    vs = veg["vertex_start"]
    wind = veg["wind"]
    flags = wind[idx[:, 0] - vs, 4]
    layer = wind[idx[:, 0] - vs, 5]
    uv = t.V["uv"][idx].astype(float)
    zb = np.full(N * N, -np.inf)
    hit = np.zeros(N * N, bool)
    x0 = np.clip(np.floor(sx.min(1)), 0, N).astype(int)
    x1 = np.clip(np.ceil(sx.max(1)), 0, N).astype(int)
    y0 = np.clip(np.floor(sy.min(1)), 0, N).astype(int)
    y1 = np.clip(np.ceil(sy.max(1)), 0, N).astype(int)
    bw, bh = x1 - x0, y1 - y0
    area = np.where((bw > 0) & (bh > 0), bw * bh, 0)
    T = np.nonzero(area > 0)[0]
    a = area[T]
    tt = np.repeat(T, a)
    off = np.arange(a.sum()) - np.repeat(np.cumsum(a) - a, a)
    px = x0[tt] + off % bw[tt]
    py = y0[tt] + off // bw[tt]
    qx, qy = px + 0.5, py + 0.5
    ax, ay, bx, by, cx, cy = sx[tt, 0], sy[tt, 0], sx[tt, 1], sy[tt, 1], sx[tt, 2], sy[tt, 2]
    den = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    with np.errstate(divide="ignore", invalid="ignore"):
        w1 = ((qx - ax) * (cy - ay) - (cx - ax) * (qy - ay)) / den
        w2 = ((bx - ax) * (qy - ay) - (qx - ax) * (by - ay)) / den
    w0 = 1 - w1 - w2
    ins = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (np.abs(den) > 1e-9)
    tt, px, py, w0, w1, w2 = tt[ins], px[ins], py[ins], w0[ins], w1[ins], w2[ins]
    z = w0 * sz[tt, 0] + w1 * sz[tt, 1] + w2 * sz[tt, 2]
    u = (w0 * uv[tt, 0, 0] + w1 * uv[tt, 1, 0] + w2 * uv[tt, 2, 0]) / 256.0
    v = (w0 * uv[tt, 0, 1] + w1 * uv[tt, 1, 1] + w2 * uv[tt, 2, 1]) / 256.0
    lay = np.array(veg["layers"], np.int64)[np.minimum(layer[tt], len(veg["layers"]) - 1)]
    tu = np.clip(((u - np.floor(u)) * 256).astype(int), 0, 255)
    tv = np.clip(((v - np.floor(v)) * 256).astype(int), 0, 255)
    rows = lay // 256 + tv
    alpha = t.atlas[np.clip(rows, 0, t.atlas.shape[0] - 1), tu, 3]
    keep = ~(((flags[tt] & 1) != 0) & (alpha < 128))
    pix = (py * N + px)[keep]
    z = z[keep]
    o = np.argsort(pix)
    pix, z = pix[o], z[o]
    hit[np.unique(pix)] = True
    cov = hit.reshape(S, ss, S, ss).mean(axis=(1, 3))
    return cov


def cmd_impostors(a):
    t = Track(a.scrm)
    P = len(t.veg["protos"])
    V, S = 8, 128
    col = np.fromfile(a.bake + "_impostor_colour.bin", np.uint8).reshape(P, V, S, S, 4)
    nrm = np.fromfile(a.bake + "_impostor_normal.bin", np.uint8).reshape(P, V, S, S, 4)
    os.makedirs(a.out, exist_ok=True)
    name = a.name or os.path.splitext(os.path.basename(a.scrm))[0]
    # Sheet: per prototype its 8 views, colour (over grey) and the crown normals lit by the sun.
    cell = 96
    sheet = Image.new("RGB", (V * cell * 2, P * cell), (40, 40, 40))
    for p in range(P):
        for k in range(V):
            c = col[p, k].astype(float) / 255.0
            a_ = c[..., 3:4]
            img = c[..., :3] * a_ + 0.35 * (1 - a_)
            n = nrm[p, k, ..., :3].astype(float) / 255.0 * 2 - 1
            lit = np.clip(0.3 + 0.7 * (n @ SUN), 0, 1)[..., None] * a_ + 0.35 * (1 - a_)
            sheet.paste(to_png(img).resize((cell, cell)), (k * cell, p * cell))
            sheet.paste(to_png(np.repeat(lit, 3, 2)).resize((cell, cell)), ((V + k) * cell, p * cell))
    sheet.save(os.path.join(a.out, "%s_impostor_views.png" % name))
    # Silhouette agreement: the independent LOD1 render at view k (same convention) and between
    # two views (the runtime blend of k and k + 1 at half way).
    ious_k, ious_mid, ious_wrong = [], [], []
    for p in range(P):
        for k in range(0, V, 2):
            phi = 2 * math.pi * k / V
            ref = ortho_silhouette(t, p, phi) >= 0.5
            bake = col[p, k, ..., 3] >= 128
            ious_k.append((ref & bake).sum() / max((ref | bake).sum(), 1))
            mirrored = bake[:, ::-1]
            ious_wrong.append((ref & mirrored).sum() / max((ref | mirrored).sum(), 1))
            mid = ortho_silhouette(t, p, phi + math.pi / V) >= 0.5
            blend = (0.5 * col[p, k, ..., 3].astype(float) + 0.5 * col[p, (k + 1) % V, ..., 3]) >= 128
            ious_mid.append((mid & blend).sum() / max((mid | blend).sum(), 1))
    print("%s: %d prototypes; silhouette IoU independent LOD1 vs baked view: mean %.3f (min %.3f); mirrored "
          "(wrong convention) %.3f; half way between views vs the runtime blend %.3f (min %.3f)" %
          (name, P, np.mean(ious_k), np.min(ious_k), np.mean(ious_wrong), np.mean(ious_mid), np.min(ious_mid)))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("noise")
    im = sub.add_parser("impostors")
    im.add_argument("--scrm", required=True)
    im.add_argument("--bake", required=True, help="prefix of --check-veg --veg-path's impostor dumps")
    im.add_argument("--out", required=True)
    im.add_argument("--name")
    f = sub.add_parser("find")
    f.add_argument("--scrm", required=True)
    p = sub.add_parser("preview")
    p.add_argument("--scrm", required=True)
    p.add_argument("--at", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--size", default="1920x800")
    p.add_argument("--name")
    r = sub.add_parser("roads")
    r.add_argument("--scrm", required=True)
    r.add_argument("--at", required=True)
    y = sub.add_parser("flythrough")
    y.add_argument("--scrm", required=True)
    y.add_argument("--path", required=True)
    y.add_argument("--out", required=True)
    y.add_argument("--start", type=float, default=0.0)
    y.add_argument("--seconds", type=float, default=10.0)
    y.add_argument("--name")
    y.add_argument("--strips", action="store_true")
    y.add_argument("--strip-at", type=float, default=2.0)
    y.add_argument("--near-at", type=float, help="start 3 s before the camera passes the chase view at this distance")
    a = ap.parse_args()
    return {"noise": cmd_noise, "find": cmd_find, "preview": cmd_preview, "roads": cmd_roads,
            "flythrough": cmd_flythrough, "impostors": cmd_impostors}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
