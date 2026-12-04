r"""Realistic procedural trees for the original plant sprites (feat/vegetation).

Every plant object of a track (the same objects tools/vegetation3d.py rebuilds: classified by
block name, all faces alpha-tested) is measured on its sprite, and K variant trees are grown
for it, each one a prototype with two levels of detail:

- measurement (Sprite): the sprite's front plane rasterised in object space (vectorised
  version of vegetation3d.sprite_canvas): crown half-widths per height (left and right of the
  axis), trunk centre line and width, crown base, colours (blurred foliage colour field, bark
  colour), all in metres;
- broadleaf trees and bushes: space colonisation (Runions et al. 2007) inside the crown
  envelope revolved from the sprite profile (lumpy, shell-biased attraction points), pipe-model
  radii scaled to the sprite's trunk width, Laplacian-smoothed limbs;
- conifers: Weber-Penn style whorls on a straight trunk, branch reach from the sprite's cone,
  drooping and up-turned branches carrying needle-spray cards, snow cards on snowy pines;
- palms: trunk along the sprite's (leaning) centre line, ring bark, a crown of arched
  V-folded pinnate fronds plus a few hanging dead fronds; squat date palms get a diamond bark;
- forest strips: rows of varied small trees (broadleaf, conifer, jungle mix with palms) along
  the sprite's skyline, staggered in depth, with undergrowth;
- wood: generalised cylinders along the limbs (parallel-transport frames, sides by radius,
  tiling bark uv in metres); foliage: leaf-cluster cards anchored on twig nodes and oriented
  along the twig, with crown normals for volumetric shading and a baked crown occlusion;
- LOD0 (near): everything; LOD1 (far raster and every ray-traced shadow ray): thick limbs
  only, every other card enlarged to keep the coverage;
- wind attributes per vertex (GPU Gems 3, ch. 16): main bend weight (height / tree height),
  branch weight (path length from the trunk), branch phase (per first-level limb), flutter
  (card rim, frond leaflets), flags (leaf, bark, frond, snow), texture layer.

Coordinates: metres, prototype space = the plant object's own space (placement transform of
the original object applies unchanged). y up.

    python tools\trees.py work\extract MAP1 OUT_DIR [--object N] [--variants K]
        writes CPU preview sheets (tools/veg_preview.py) of every species of the track
"""

import math
import os
import random
import sys

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

import veg_textures as vtex
import vegetation3d as v3d

UNITS = 256.0
F_LEAF, F_BARK, F_FROND, F_SNOW = 1, 2, 4, 8
LAYER = {n: k for k, n in enumerate(vtex.LAYERS)}
BARK_TILE = 0.9  # metres of bark per texture tile (around and along)
# The original look is "texture as painted"; lighting here only darkens (shadow colour 0.58),
# so the measured sprite colours are lifted a little to keep the crown as bright on average.
LEAF_GAIN = 1.25
BARK_GAIN = 1.15
# Conifer needles: darker and bluer than broadleaf foliage (with LEAF_GAIN they came out lime on
# screen, lighter than the painted pines).
NEEDLE_GAIN = 1.08
NEEDLE_HUE = np.array([0.9, 1.0, 1.12])

NOT_PLANTS = v3d.NOT_PLANTS


def classify(blocks, mats):
    """Plant kind of an object (tree, pine, palm, bush, strip) or None; same rule as the
    exporter's classic path (vegetation3d) minus the lettering above."""
    names = set(b.name.lower() for b in blocks)
    if names & NOT_PLANTS:
        return None
    kinds = set(v3d.classify(b.name) for b in blocks)
    if len(kinds) != 1 or None in kinds:
        return None
    if not all(mats.lookup(f.material, f.colour)[0] == 6 for b in blocks for f in b.faces):
        return None
    return kinds.pop()


def is_snowy(blocks):
    return any(b.name.lower().lstrip("a").lstrip("0123456789").startswith("n") for b in blocks)


# ---------------------------------------------------------------------------------------
# Sprite measurement

def sprite_canvas(blocks, mats, res=8.0):
    """Vectorised vegetation3d.sprite_canvas: front plane of the sprite rasterised in object
    space (res units per pixel): rgba, original uv and texture index per pixel."""
    faces = [(b, f) for b in blocks for f in b.faces]
    if not faces:
        return None
    n = np.array(faces[0][1].normal, float)
    n /= np.linalg.norm(n) or 1.0
    h = np.cross([0.0, 1.0, 0.0], n)
    if np.linalg.norm(h) < 1e-6:
        return None
    h /= np.linalg.norm(h)
    front = []
    for b, f in faces:
        fn = np.array(f.normal, float)
        if np.dot(fn, n) / (np.linalg.norm(fn) or 1.0) > 0.99:
            P = [np.array(b.vertices[i], float) + np.array(b.position, float) for i in f.indices]
            UV = [tuple(b.uvs[i][:2]) for i in f.indices]
            front.append((P, UV, mats.lookup(f.material, f.colour)))
    if not front:
        return None
    S = [float(np.dot(p, h)) for P, _, _ in front for p in P]
    Y = [p[1] for P, _, _ in front for p in P]
    s0, s1, y0, y1 = min(S), max(S), min(Y), max(Y)
    W, H = int((s1 - s0) / res) + 1, int((y1 - y0) / res) + 1
    rgba = np.zeros((H, W, 4), np.uint8)
    uvs = np.full((H, W, 2), -1.0, np.float32)
    tex = np.full((H, W), -1, np.int32)
    textures = []
    pal = np.array(mats.pal, np.uint8).reshape(-1, 3)
    mlb = np.frombuffer(mats.mlb, np.uint8)
    jj, ii = np.meshgrid(np.arange(W), np.arange(H))
    px, py = s0 + (jj + 0.5) * res, y0 + (ii + 0.5) * res
    for P, UV, mat in front:
        ti = len(textures)
        textures.append(v3d.Texture(mats, mat))
        tx = textures[ti]
        q = [(float(np.dot(p, h)), p[1]) for p in P]
        for t in range(1, len(q) - 1):
            a, b, c = q[0], q[t], q[t + 1]
            ua, ub, uc = np.array(UV[0], float), np.array(UV[t], float), np.array(UV[t + 1], float)
            det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if abs(det) < 1e-9:
                continue
            j0 = max(int((min(a[0], b[0], c[0]) - s0) / res), 0)
            j1 = min(int((max(a[0], b[0], c[0]) - s0) / res) + 1, W)
            i0 = max(int((min(a[1], b[1], c[1]) - y0) / res), 0)
            i1 = min(int((max(a[1], b[1], c[1]) - y0) / res) + 1, H)
            X, Yp = px[i0:i1, j0:j1], py[i0:i1, j0:j1]
            l1 = ((X - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (Yp - a[1])) / det
            l2 = ((b[0] - a[0]) * (Yp - a[1]) - (X - a[0]) * (b[1] - a[1])) / det
            inside = (l1 >= -1e-6) & (l2 >= -1e-6) & (l1 + l2 <= 1 + 1e-6)
            if not inside.any():
                continue
            u = ua[0] + (ub[0] - ua[0]) * l1 + (uc[0] - ua[0]) * l2
            v = ua[1] + (ub[1] - ua[1]) * l1 + (uc[1] - ua[1]) * l2
            ui = np.clip((u * tx.w / 256.0).astype(int), 0, tx.w - 1)
            vi = np.clip((v * tx.h / 256.0).astype(int), 0, tx.h - 1)
            addr = tx.base + vi * 256 + ui
            k = np.where(addr < len(mlb), mlb[np.minimum(addr, len(mlb) - 1)], 0)
            sub_rgba = rgba[i0:i1, j0:j1]
            opaque_new = k != 0
            # keep an opaque texel of an overlapping quad
            write = inside & (opaque_new | (sub_rgba[..., 3] == 0))
            col = np.zeros(k.shape + (4,), np.uint8)
            col[..., :3] = pal[k]
            col[..., 3] = np.where(opaque_new, 255, 0)
            sub_rgba[write] = col[write]
            uvs[i0:i1, j0:j1][write] = np.stack([u, v], -1)[write]
            tex[i0:i1, j0:j1][write] = ti
    return {"rgba": rgba, "uv": uvs, "tex": tex, "textures": textures, "h": h, "s0": s0, "y0": y0,
            "res": res, "W": W, "H": H}


class Sprite:
    """Measurements of a plant sprite, in metres. s = position along the sprite plane (h axis),
    y = height; both from the object's own coordinates."""

    def __init__(self, blocks, mats, res=8.0):
        cv = sprite_canvas(blocks, mats, res)
        if cv is None:
            raise ValueError("no front plane")
        an = v3d.analyse(cv)
        if an is None:
            raise ValueError("sprite too small")
        self.cv, self.an = cv, an
        self.h = np.array(cv["h"], float)
        self.nrm = np.cross(self.h, [0.0, 1.0, 0.0])
        self.res_m = cv["res"] / UNITS
        A = cv["rgba"][..., 3] > 0
        self.A = A
        H, W = A.shape
        self.H, self.W = H, W
        self.s0, self.y0 = cv["s0"] / UNITS, cv["y0"] / UNITS
        self.y_ground = self.y_of(an["bottom"]) - 0.5 * self.res_m
        self.y_top = self.y_of(an["top"]) + 0.5 * self.res_m
        self.height = self.y_top - self.y_ground
        self.axis_s = self.s_of(an["centre"])
        self.y_crown0 = self.y_of(an["crown_start"])
        self.has_trunk = an["has_trunk"]
        self._find_trunk(A, an)
        # Per row: left / right half-extents of the silhouette from the axis.
        self.left = np.zeros(H)
        self.right = np.zeros(H)
        for i in range(H):
            cols = np.nonzero(A[i])[0]
            if len(cols):
                self.left[i] = max(0.0, an["centre"] - cols.min() + 0.5) * self.res_m
                self.right[i] = max(0.0, cols.max() - an["centre"] + 0.5) * self.res_m
        k = max(1, int(0.35 / self.res_m))
        self.left = ndimage.uniform_filter1d(self.left, k)
        self.right = ndimage.uniform_filter1d(self.right, k)
        self.max_radius = float(np.max((self.left + self.right) / 2))
        # Trunk centre line and radius (metres), bottom to crown base.
        self.trunk = [(self.y_of(i), self.s_of(c), half * self.res_m) for i, c, half in self.trunk_rows]
        if self.trunk:
            rs = sorted(t[2] for t in self.trunk[: max(2, len(self.trunk) * 2 // 3)])
            self.trunk_radius = max(rs[len(rs) // 2] * 0.9, 0.05)
        else:
            self.trunk_radius = max(0.012 * self.height, 0.05)
        # Colours: blurred foliage colour field over the opaque pixels; bark colour.
        rgb = cv["rgba"][..., :3].astype(np.float32) / 255.0
        # Leaf colours: the painted gaps between leaf clumps (darkest quarter) are left out; the
        # 3D crown makes its own gaps and shadows.
        lum_all = rgb @ np.array([0.3, 0.55, 0.15])
        crown = A.copy()
        crown[: self.row_of(self.y_crown0)] = False
        if not crown.any():
            crown = A
        cut = np.percentile(lum_all[crown], 25)
        leafm = crown & (lum_all > cut)
        if not leafm.any():
            leafm = crown
        sig = max(1.0, 0.6 / self.res_m)
        wsum = ndimage.gaussian_filter(leafm.astype(np.float32), sig)
        self.field = np.stack([ndimage.gaussian_filter(rgb[..., c] * leafm, sig) for c in range(3)], -1) /             np.maximum(wsum, 1e-4)[..., None]
        # Pixels far from any leaf pixel: fall back to the median leaf colour.
        px = rgb[leafm]
        self.foliage = np.median(px, axis=0)
        self.field[wsum < 0.02] = self.foliage
        lum = px @ np.array([0.3, 0.55, 0.15])
        self.foliage_dark = np.median(px[lum <= np.percentile(lum, 30)], axis=0)
        self.foliage_light = np.median(px[lum >= np.percentile(lum, 80)], axis=0)
        # Green leaf pixels only (palm crowns enclose the trunk top, whose colour must not tint
        # the fronds).
        g = (rgb[..., 1] > rgb[..., 0] * 1.04) & (rgb[..., 1] >= rgb[..., 2] * 0.9) & leafm
        self.green = np.median(rgb[g], axis=0) if g.sum() > 20 else self.foliage
        self.green_light = np.median(rgb[g][(rgb[g] @ np.array([0.3, 0.55, 0.15])) >=
                                            np.percentile(rgb[g] @ np.array([0.3, 0.55, 0.15]), 70)], axis=0)             if g.sum() > 20 else self.foliage_light
        bark = []
        for i, c, half in self.trunk_rows:
            j0, j1 = int(c - half * 0.6), int(c + half * 0.6) + 1
            row = rgb[i, max(j0, 0):min(j1, W)][A[i, max(j0, 0):min(j1, W)]]
            if len(row):
                bark.append(row)
        self.bark = np.median(np.concatenate(bark), axis=0) if bark else np.array([0.40, 0.37, 0.33])

    def _find_trunk(self, A, an):
        """Trunk rows (row, centre column, half width in pixels) between an optional grass tuft
        at the foot of the sprite and the crown: the narrow zone of the lower 60 %."""
        H = A.shape[0]
        bottom, top = an["bottom"], an["top"]
        spans = []
        for i in range(H):
            cols = np.nonzero(A[i])[0]
            spans.append((cols.min(), cols.max(), cols.mean()) if len(cols) else None)
        ext = np.array([(sp[1] - sp[0] + 1) if sp else 0 for sp in spans], float)
        lo = [i for i in range(bottom, bottom + int(0.6 * (top - bottom)) + 1) if spans[i]]
        rows = []
        if lo:
            w_min = max(ext[lo].min(), 1.0)
            narrow = [i for i in lo if ext[i] <= max(2.6 * w_min, 3.0) and ext[i] < 0.3 * ext.max()]
            if len(narrow) >= max(4, int(0.08 * (top - bottom))):
                # The longest contiguous run of narrow rows is the trunk.
                runs, run = [], [narrow[0]]
                for i in narrow[1:]:
                    if i - run[-1] <= 2:
                        run.append(i)
                    else:
                        runs.append(run)
                        run = [i]
                runs.append(run)
                run = max(runs, key=len)
                for i in range(run[0], run[-1] + 1):
                    if spans[i]:
                        rows.append((i, spans[i][2], (spans[i][1] - spans[i][0] + 1) / 2.0))
                # Below the run (grass tuft): continue the trunk straight down to the bottom row.
                if rows and rows[0][0] > bottom:
                    i0, c0, h0 = rows[0]
                    rows = [(i, c0, h0) for i in range(bottom, i0)] + rows
                if rows:
                    crown = run[-1] + 1
                    self.y_crown0 = self.y_of(crown)
                    self.has_trunk = True
        self.trunk_rows = rows
        if not rows:
            self.has_trunk = False

    def y_of(self, i):
        return self.y0 + (i + 0.5) * self.res_m

    def s_of(self, j):
        return self.s0 + (j + 0.5) * self.res_m

    def row_of(self, y):
        return int(np.clip((y - self.y0) / self.res_m - 0.5, 0, self.H - 1))

    def col_of(self, s):
        return int(np.clip((s - self.s0) / self.res_m - 0.5, 0, self.W - 1))

    def to3d(self, s, y, depth=0.0):
        return self.h * s + np.array([0.0, y, 0.0]) + self.nrm * depth

    def radius_at(self, y):
        i = self.row_of(y)
        return 0.5 * (self.left[i] + self.right[i]), 0.5 * (self.right[i] - self.left[i])

    def colour_at(self, p):
        """Foliage colour of the sprite where the 3D point projects on its plane."""
        s = float(np.dot(p, self.h))
        return self.field[self.row_of(p[1]), self.col_of(s)]

    def skyline(self):
        """Per column: top and bottom heights (metres) of the silhouette, -1 where empty."""
        A = self.A
        tops = np.array([self.y_of(np.nonzero(A[:, j])[0].max()) if A[:, j].any() else -1.0 for j in range(self.W)])
        bots = np.array([self.y_of(np.nonzero(A[:, j])[0].min()) if A[:, j].any() else -1.0 for j in range(self.W)])
        return tops, bots


# ---------------------------------------------------------------------------------------
# Mesh with per-vertex wind attributes

class Mesh:
    def __init__(self):
        self.P, self.N, self.UV, self.C, self.L, self.W, self.F = [], [], [], [], [], [], []
        self.T = []

    def vertex(self, p, n, uv, colour, layer, wind, flags):
        self.P.append(p)
        self.N.append(n)
        self.UV.append(uv)
        self.C.append(colour)
        self.L.append(layer)
        self.W.append(wind)
        self.F.append(flags)
        return len(self.P) - 1

    def tri(self, a, b, c):
        self.T.append((a, b, c))

    def extend(self, other):
        base = len(self.P)
        for name in ("P", "N", "UV", "C", "L", "W", "F"):
            getattr(self, name).extend(getattr(other, name))
        self.T.extend((a + base, b + base, c + base) for a, b, c in other.T)

    def arrays(self):
        if not self.P:
            return None
        return {
            "P": np.array(self.P, np.float32), "N": np.array(self.N, np.float32),
            "UV": np.array(self.UV, np.float32), "C": np.clip(np.array(self.C, np.float32), 0, 1),
            "L": np.array(self.L, np.uint8), "W": np.clip(np.array(self.W, np.float32), 0, 1),
            "F": np.array(self.F, np.uint8), "T": np.array(self.T, np.int32).reshape(-1, 3),
        }


def _norm(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def _frames(path):
    """Parallel-transport frames (tangent, a, b) along a polyline."""
    path = np.asarray(path, float)
    n = len(path)
    T = np.zeros_like(path)
    for k in range(n):
        d = path[min(k + 1, n - 1)] - path[max(k - 1, 0)]
        T[k] = _norm(d)
    a = np.cross(T[0], [0.0, 1.0, 0.0]) if abs(T[0][1]) < 0.95 else np.cross(T[0], [1.0, 0.0, 0.0])
    a = _norm(a)
    A, B = [a], [_norm(np.cross(T[0], a))]
    for k in range(1, n):
        a = A[-1] - T[k] * np.dot(A[-1], T[k])
        a = _norm(a) if np.linalg.norm(a) > 1e-6 else _norm(np.cross(T[k], [1.0, 0.0, 0.0]))
        A.append(a)
        B.append(_norm(np.cross(T[k], a)))
    return T, np.array(A), np.array(B)


def tube(mesh, path, radii, sides, tint, layer, wind_of, ao_of, v_start=0.0, cap=False):
    """Bark-textured generalised cylinder. wind_of(k) -> (w0, w1, w2, w3) per ring,
    ao_of(k) -> occlusion per ring. Returns the bark v at the end (metres)."""
    path = np.asarray(path, float)
    if len(path) < 2:
        return v_start
    T, A, B = _frames(path)
    circ = 2 * math.pi * max(float(np.mean(radii)), 1e-3)
    tiles_around = max(1, int(round(circ / BARK_TILE)))
    v = v_start
    rings = []
    for k in range(len(path)):
        if k:
            v += float(np.linalg.norm(path[k] - path[k - 1]))
        ring = []
        ao = ao_of(k)
        w = wind_of(k)
        col = (tint[0] * ao, tint[1] * ao, tint[2] * ao, 1.0)
        for s in range(sides + 1):
            ang = 2 * math.pi * s / sides
            nrm = math.cos(ang) * A[k] + math.sin(ang) * B[k]
            p = path[k] + radii[k] * nrm
            uv = (256.0 * tiles_around * s / sides, 256.0 * v / BARK_TILE)
            ring.append(mesh.vertex(tuple(p), tuple(nrm), uv, col, layer, w, F_BARK))
        rings.append(ring)
    for k in range(len(path) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for s in range(sides):
            # Front faces clockwise in the engine's left-handed space; cards and bark are drawn
            # without culling anyway, the order only matters for consistent normals.
            mesh.tri(r0[s], r1[s], r1[s + 1])
            mesh.tri(r0[s], r1[s + 1], r0[s + 1])
    return v


def card(mesh, base, vdir, udir, width, length, tint, layer, wind_base, flutter, flags, nrm_vol=None,
         fold=0.0, uv_rect=(0.0, 0.0, 256.0, 256.0)):
    """Leaf card: texture bottom (image row 255) at `base`, top at base + vdir * length,
    width along udir. fold > 0: V-folded along its centre line (4 triangles). nrm_vol: shading
    normal (crown normal) for all vertices; default the card normal."""
    vdir, udir = _norm(np.asarray(vdir, float)), _norm(np.asarray(udir, float))
    cn = _norm(np.cross(udir, vdir))
    n = tuple(nrm_vol) if nrm_vol is not None else tuple(cn)
    u0, v0, u1, v1 = uv_rect
    base = np.asarray(base, float)
    w0, w1, w2 = wind_base
    col = (tint[0], tint[1], tint[2], 1.0)

    def vtx(a, b, lift=0.0):  # a in [-0.5, 0.5] across, b in [0, 1] along
        p = base + udir * (a * width) + vdir * (b * length) + cn * lift
        uv = (u0 + (a + 0.5) * (u1 - u0), v1 - b * (v1 - v0))
        fl = flutter * min(1.0, (abs(a) * 1.2 + b) ** 1.2)
        return mesh.vertex(tuple(p), n, uv, col, layer, (w0, w1, w2, fl), flags)

    if fold <= 0.0:
        a, b, c, d = vtx(-0.5, 0.0), vtx(-0.5, 1.0), vtx(0.5, 1.0), vtx(0.5, 0.0)
        mesh.tri(a, b, c)
        mesh.tri(a, c, d)
    else:
        lift = fold * width * 0.5
        a, b = vtx(-0.5, 0.0, lift), vtx(-0.5, 1.0, lift)
        m0, m1 = vtx(0.0, 0.0), vtx(0.0, 1.0)
        c, d = vtx(0.5, 1.0, lift), vtx(0.5, 0.0, lift)
        mesh.tri(a, b, m1)
        mesh.tri(a, m1, m0)
        mesh.tri(m0, m1, c)
        mesh.tri(m0, c, d)


def _tint(colour, layer_name, gain=1.0):
    m = vtex.mean_colour(layer_name)
    return np.clip(np.asarray(colour, float) / np.maximum(m, 1e-3) * gain, 0.02, 1.0)


# ---------------------------------------------------------------------------------------
# Envelope and space colonisation

class Envelope:
    """Crown volume: radius r(y) around a centre line c(y) (offset along the sprite plane),
    with azimuthal lumps."""

    def __init__(self, y0, y1, radius_fn, axis, h, rng, lump=0.14):
        self.y0, self.y1 = y0, y1
        self.radius_fn = radius_fn  # y -> (r, offset along h)
        self.axis = np.asarray(axis, float)  # (x, z) of the trunk axis
        self.h = h
        self.waves = [(rng.randint(2, 5), rng.randint(1, 3), rng.uniform(0, 6.3), rng.uniform(0, 6.3),
                       rng.uniform(0.5, 1.0)) for _ in range(3)]
        self.lump = lump

    def lumpf(self, th, t):
        s = sum(a * math.sin(f * th + p) * math.sin(g * math.pi * t + q) for f, g, p, q, a in self.waves)
        return s / sum(w[4] for w in self.waves)

    def centre(self, y):
        r, off = self.radius_fn(y)
        return np.array([self.axis[0] + self.h[0] * off, y, self.axis[1] + self.h[2] * off]), r

    def sample(self, n, rng_np, shell=0.32):
        """n attraction points, biased towards the surface (radial fraction ~ U^shell)."""
        out = []
        tries = 0
        while len(out) < n and tries < n * 30:
            tries += 1
            y = rng_np.uniform(self.y0, self.y1)
            c, r = self.centre(y)
            if r <= 1e-3:
                continue
            th = rng_np.uniform(0, 2 * math.pi)
            t = (y - self.y0) / max(self.y1 - self.y0, 1e-3)
            rr = r * (1.0 + self.lump * self.lumpf(th, t))
            f = rng_np.uniform(0, 1) ** shell
            out.append(c + np.array([math.cos(th) * rr * f, 0.0, math.sin(th) * rr * f]))
        return np.array(out) if out else np.zeros((0, 3))

    def surface_fraction(self, p):
        c, r = self.centre(p[1])
        d = math.hypot(p[0] - c[0], p[2] - c[2])
        return d / max(r, 1e-3)


class Skeleton:
    def __init__(self):
        self.pos = []
        self.parent = []

    def add(self, p, parent):
        self.pos.append(np.asarray(p, float))
        self.parent.append(parent)
        return len(self.pos) - 1


def colonise(skel, env, attractors, D, di, dk, max_iter, tropism=(0.0, 0.12, 0.0), rng=None):
    """Space colonisation from the existing nodes of skel."""
    attr = attractors.copy()
    trop = np.array(tropism)
    for it in range(max_iter):
        if len(attr) == 0:
            break
        nodes = np.array(skel.pos)
        tree = cKDTree(nodes)
        d, idx = tree.query(attr, distance_upper_bound=di)
        ok = np.isfinite(d)
        if not ok.any():
            break
        dirs = attr[ok] - nodes[idx[ok]]
        dirs /= np.maximum(np.linalg.norm(dirs, axis=1, keepdims=True), 1e-9)
        acc = np.zeros_like(nodes)
        np.add.at(acc, idx[ok], dirs)
        cnt = np.bincount(idx[ok], minlength=len(nodes))
        grow = np.nonzero(cnt)[0]
        new = []
        for g in grow:
            dvec = acc[g] / cnt[g] + trop
            if rng is not None:
                dvec = dvec + rng.normal(0, 0.08, 3)
            nd = np.linalg.norm(dvec)
            if nd < 1e-6:
                continue
            p = nodes[g] + dvec / nd * D
            new.append((p, g))
        if not new:
            break
        newp = np.array([p for p, _ in new])
        dd, _ = tree.query(newp)
        added = []
        for (p, g), dist in zip(new, dd):
            if dist < 0.4 * D:  # would retrace an existing node: oscillation
                continue
            skel.add(p, g)
            added.append(p)
        if not added:
            break
        t2 = cKDTree(np.array(added))
        kd, _ = t2.query(attr, distance_upper_bound=dk)
        attr = attr[~np.isfinite(kd) | (kd >= dk)]
    return skel


def finish_skeleton(skel, r_base, n_exp=2.4, smooth=2, flare=1.35, flare_h=0.5):
    """Children, pipe-model radii (scaled to r_base at the root), smoothing, chains."""
    n = len(skel.pos)
    pos = np.array(skel.pos)
    parent = np.array(skel.parent)
    children = [[] for _ in range(n)]
    for i in range(1, n):
        children[parent[i]].append(i)
    area = np.zeros(n)
    for i in range(n - 1, -1, -1):
        if not children[i]:
            area[i] += 1.0
        if i > 0:
            area[parent[i]] += area[i]
    rad = area ** (1.0 / n_exp)
    rad *= r_base / max(rad[0], 1e-9)
    # Laplacian smoothing of chain nodes (one parent, one child).
    for _ in range(smooth):
        newp = pos.copy()
        for i in range(1, n):
            if len(children[i]) == 1:
                newp[i] = 0.5 * pos[i] + 0.25 * (pos[parent[i]] + pos[children[i][0]])
        pos = newp
    # Root flare.
    y0 = pos[0][1]
    for i in range(n):
        dy = pos[i][1] - y0
        if dy < flare_h and rad[i] > 0.5 * r_base:
            rad[i] *= 1.0 + (flare - 1.0) * (1.0 - dy / flare_h) ** 2
    skel.pos = list(pos)
    skel.rad = rad
    skel.children = children
    # Chains: follow the thickest child; other children start new chains at their parent.
    chains = []
    stack = [(0, None)]
    while stack:
        start, par = stack.pop()
        chain = ([par] if par is not None else []) + [start]
        cur = start
        while children[cur]:
            ch = sorted(children[cur], key=lambda c: -rad[c])
            for other in ch[1:]:
                stack.append((other, cur))
            cur = ch[0]
            chain.append(cur)
        chains.append(chain)
    skel.chains = chains
    # Path length from the trunk (chain 0) and the first-level limb of every node.
    on_trunk = set(chains[0])
    dist = np.zeros(n)
    limb = np.zeros(n, int)
    for i in range(1, n):
        p = parent[i]
        if i in on_trunk:
            dist[i] = 0.0
            limb[i] = 0
        else:
            dist[i] = dist[p] + np.linalg.norm(pos[i] - pos[p])
            limb[i] = i if p in on_trunk else limb[p]
    skel.trunk_dist = dist
    skel.limb = limb
    return skel


def _hash01(k):
    x = (k * 2654435761 + 0x9E3779B9) & 0xFFFFFFFF
    x ^= x >> 15
    x = (x * 2246822519) & 0xFFFFFFFF
    x ^= x >> 13
    return (x & 0xFFFF) / 65535.0


# ---------------------------------------------------------------------------------------
# Broadleaf trees and bushes

class TreeSpec:
    """Parameters of one grown tree (broadleaf / bush)."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


def grow_broadleaf(spec, rng, rng_np):
    """spec: base (3), trunk path (list of 3D points from the base), env (Envelope), height,
    r_base, n_attr, D, stems (extra root points for bushes)."""
    skel = Skeleton()
    prev = None
    for p in spec.trunk:
        prev = skel.add(p, prev if prev is not None else -1)
    skel.parent[0] = -1
    roots = [prev]
    for st in getattr(spec, "stems", []):  # bushes: several stems from the ground
        a = skel.add(st[0], 0)
        for p in st[1:]:
            a = skel.add(p, a)
        roots.append(a)
    att = spec.env.sample(spec.n_attr, rng_np, shell=spec.shell)
    D = spec.D
    colonise(skel, spec.env, att, D, spec.di * D, spec.dk * D, int(4 * spec.height / D) + 40,
             tropism=(0.0, spec.tropism, 0.0), rng=rng_np)
    skel.parent[0] = 0
    finish_skeleton(skel, spec.r_base, flare=spec.flare)
    skel.parent[0] = -1
    return skel


def broadleaf_mesh(skel, spec, sprite_colour, bark_tint, lod, rng, layer_leaf="leaf_broad"):
    """Wood and leaf cards of a colonised skeleton. sprite_colour(p) -> foliage colour."""
    mesh = Mesh()
    pos = skel.pos
    rad = skel.rad
    H = spec.height
    yb = spec.base[1]
    r_tip = float(np.min(rad))
    crown_c = np.array([spec.base[0], (spec.env.y0 + spec.env.y1) / 2, spec.base[2]])
    R_crown = max(spec.env.centre((spec.env.y0 + spec.env.y1) / 2)[1], 0.3)
    min_r = (3.4 if lod == 0 else 7.0) * r_tip
    if lod == 1:
        min_r = max(min_r, 0.035)
    stride = 1 if lod == 0 else 3

    def sides_for(r):
        if lod == 1:
            return 6 if r > 0.15 else (4 if r > 0.05 else 3)
        return 10 if r > 0.25 else (8 if r > 0.12 else (6 if r > 0.05 else (4 if r > 0.02 else 3)))

    def node_wind(i):
        w0 = (pos[i][1] - yb) / max(H, 1e-3)
        w1 = min(1.0, skel.trunk_dist[i] / max(0.9 * R_crown, 0.3))
        w2 = _hash01(int(skel.limb[i]) + 17)
        return (w0, w1, w2, 0.0)

    def node_ao(i):
        f = spec.env.surface_fraction(pos[i]) if pos[i][1] > spec.env.y0 else 1.2
        return float(np.clip(0.55 + 0.4 * min(f, 1.0) ** 1.5, 0.45, 1.0))

    for chain in skel.chains:
        rs = [rad[i] for i in chain]
        if max(rs) < min_r:
            continue
        keep = [chain[0]] + [chain[k] for k in range(1, len(chain) - 1) if k % stride == 0] + [chain[-1]]
        keep = [i for i in keep if rad[i] >= min_r * 0.6] or keep[:2]
        if len(keep) < 2:
            continue
        path = [pos[i] for i in keep]
        radii = [max(rad[keep[1]] if k == 0 else rad[i], 0.004) for k, i in enumerate(keep)]
        tube(mesh, path, radii, sides_for(max(radii)), bark_tint, LAYER["bark_broad"],
             lambda k, keep=keep: node_wind(keep[k]), lambda k, keep=keep: node_ao(keep[k]))

    # Leaf cards on twig nodes: thin nodes, tips weighted, any number of cards per node (each
    # slid along its twig), so the count follows the crown surface and not the twig count.
    leafy = [i for i in range(1, len(pos)) if rad[i] <= spec.leaf_r * r_tip and pos[i][1] > spec.env.y0 + 0.1]
    if not leafy:
        leafy = [i for i in range(1, len(pos)) if not skel.children[i]]
    rng_l = random.Random(spec.seed * 7 + 1)
    weights = np.array([(2.0 if not skel.children[i] else 1.0) *
                        (0.35 + min(spec.env.surface_fraction(pos[i]), 1.1)) for i in leafy])
    weights /= weights.sum()
    n_cards = spec.n_cards
    pick_rng = np.random.default_rng(spec.seed * 7 + 2)
    picks = pick_rng.choice(len(leafy), size=n_cards, p=weights)
    if lod == 1:
        picks = picks[::3]
    size = spec.card * (1.0 if lod == 0 else 1.65)
    for pi in picks:
        i = leafy[pi]
        par = skel.parent[i]
        seg = (pos[i] - pos[par]) if par >= 0 else np.array([0.0, spec.D, 0.0])
        t = _norm(seg)
        anchor = pos[i] - seg * rng_l.uniform(0.0, 0.9)
        out = anchor - np.array([spec.base[0], anchor[1], spec.base[2]])
        out = _norm(out) if np.linalg.norm(out) > 1e-3 else np.array([1.0, 0.0, 0.0])
        vdir = _norm(t * 0.5 + out * 0.4 + np.array([0.0, 0.3, 0.0]) +
                     np.array([rng_l.uniform(-0.35, 0.35), rng_l.uniform(-0.25, 0.3), rng_l.uniform(-0.35, 0.35)]))
        roll = rng_l.uniform(0, 2 * math.pi)
        a = _norm(np.cross(vdir, [0.0, 1.0, 0.0]) if abs(vdir[1]) < 0.97 else np.cross(vdir, [1.0, 0.0, 0.0]))
        b = np.cross(vdir, a)
        udir = math.cos(roll) * a + math.sin(roll) * b
        if np.cross(udir, vdir)[1] < -0.3 and rng_l.random() < 0.6:
            udir = -udir  # leaves turn to the light
        sz = size * rng_l.uniform(0.8, 1.2)
        base = anchor - vdir * 0.15 * sz
        frac = spec.env.surface_fraction(anchor)
        hfrac = (anchor[1] - spec.env.y0) / max(spec.env.y1 - spec.env.y0, 1e-3)
        ao = float(np.clip(0.55 + 0.45 * min(frac, 1.05) ** 1.4, 0.5, 1.0)) * (0.86 + 0.14 * min(max(hfrac, 0), 1))
        col = np.asarray(sprite_colour(anchor), float) * rng_l.uniform(0.88, 1.12)
        tint = _tint(col, layer_leaf, LEAF_GAIN) * ao
        vol = _norm((anchor - crown_c) * np.array([1.0, 0.7, 1.0]) + np.cross(udir, vdir) * 0.25)
        w = node_wind(i)
        card(mesh, base, vdir, udir, sz, sz, tint, LAYER[layer_leaf], w[:3], 1.0, F_LEAF, nrm_vol=vol,
             fold=0.35 if lod == 0 else 0.0)
    return mesh


def broadleaf_spec(sprite, rng, seed, kind="tree", base_s=None, depth=0.0, height=None, radius=None,
                   profile=None, colour_fn=None, detail=1.0):
    """Spec of a broadleaf tree / bush measured on the sprite (or synthesised for strips)."""
    sp = sprite
    s_axis = sp.axis_s if base_s is None else base_s
    yb = sp.y_ground
    H = (sp.height if height is None else height)
    if profile is None:
        y_c0 = sp.y_crown0 if sp.has_trunk else yb + 0.22 * H
        if kind == "bush":
            y_c0 = yb + 0.08 * H

        def radius_fn(y):
            r, off = sp.radius_at(y)
            return r * 1.04, off
        r_max = sp.max_radius
    else:
        y_c0, radius_fn, r_max = profile
    y_top = yb + H
    base = sp.to3d(s_axis, yb, depth)
    axis = (base[0], base[2])
    env = Envelope(y_c0, y_top, radius_fn, axis, sp.h, rng)
    # Trunk path: the sprite's centre line (single trees) up into the lower crown.
    trunk = []
    if kind != "bush":
        if base_s is None and sp.trunk:
            step = max(1, len(sp.trunk) // 8)
            for k in range(0, len(sp.trunk), step):
                y, s, _ = sp.trunk[k]
                trunk.append(sp.to3d(s, y, depth))
        else:
            trunk.append(base)
        top_y = y_c0 + 0.12 * (y_top - y_c0)
        last = trunk[-1]
        steps = max(1, int((top_y - last[1]) / max(H / 30, 0.15)))
        for k in range(1, steps + 1):
            trunk.append(last + np.array([rng.uniform(-0.03, 0.03), (top_y - last[1]) * k / steps,
                                          rng.uniform(-0.03, 0.03)]))
        if trunk[0][1] > yb + 0.01:
            trunk.insert(0, np.array([trunk[0][0], yb, trunk[0][2]]))
    else:
        trunk = [base]
    stems = []
    if kind == "bush":
        nst = rng.randint(5, 8)
        for k in range(nst):
            a = 2 * math.pi * (k + rng.uniform(-0.3, 0.3)) / nst
            rr = r_max * rng.uniform(0.05, 0.25)
            p0 = base + np.array([math.cos(a) * rr * 0.3, 0.0, math.sin(a) * rr * 0.3])
            p1 = base + np.array([math.cos(a) * rr, 0.25 * H, math.sin(a) * rr])
            stems.append([p0, p1])
    # Detail by size: segment length, attraction points, card size.
    vol = math.pi * r_max ** 2 * (y_top - y_c0) * 0.6
    D = float(np.clip(H / 38.0, 0.12, 0.42)) / math.sqrt(detail)
    n_attr = int(np.clip(vol / (D ** 3) * 0.10 * detail, 180, 2600 * detail))
    card_sz = float(np.clip(0.125 * H ** 0.8, 0.5, 1.7))
    if kind == "bush":
        card_sz *= 0.8
    r_base = sp.trunk_radius if (base_s is None and sp.has_trunk) else max(0.02 * H, 0.05)
    if kind == "bush":
        r_base = max(0.012 * H, 0.03)
    # Card count: crown surface x layering / card area / texture coverage.
    surf = 2 * math.pi * r_max * (y_top - y_c0) * 0.9 + math.pi * r_max ** 2
    cov = vtex.coverage("leaf_broad")
    n_cards = int(np.clip(surf * 2.6 / (card_sz ** 2) / max(cov / 0.34, 0.5) * detail ** 0.5, 80, 1800 * detail))
    if kind == "bush":
        n_cards = int(n_cards * 1.8)
    return TreeSpec(kind=kind, base=base, trunk=trunk, env=env, height=H, r_base=r_base, n_attr=n_attr, D=D,
                    di=11.0, dk=1.9, shell=0.30 if kind != "bush" else 0.45, tropism=0.10 if kind != "bush" else 0.05,
                    flare=1.35 if kind != "bush" else 1.0, stems=stems, card=card_sz, n_cards=n_cards,
                    leaf_r=2.4, seed=seed, colour_fn=colour_fn)


def build_broadleaf(sprite, seed, lod_meshes=True, kind="tree", spec=None):
    rng = random.Random(seed)
    rng_np = np.random.default_rng(seed)
    if spec is None:
        spec = broadleaf_spec(sprite, rng, seed, kind)
    skel = grow_broadleaf(spec, rng, rng_np)
    colour = spec.colour_fn or sprite.colour_at
    bark = _tint(sprite.bark, "bark_broad", BARK_GAIN)
    layer_leaf = "leaf_small" if kind == "bush" else "leaf_broad"
    return [broadleaf_mesh(skel, spec, colour, bark, lod, rng, layer_leaf) for lod in (0, 1)], skel


# ---------------------------------------------------------------------------------------
# Conifers

def build_conifer(sprite, seed, snowy=False, base_s=None, depth=0.0, height=None, radius_fn=None,
                  y_c0=None, colour=None, detail=1.0, columnar=False):
    rng = random.Random(seed)
    sp = sprite
    yb = sp.y_ground
    H = sp.height if height is None else height
    s_axis = sp.axis_s if base_s is None else base_s
    base = sp.to3d(s_axis, yb, depth)
    if radius_fn is None:
        def radius_fn(y):
            return sp.radius_at(y)[0]
    if y_c0 is None:
        y_c0 = sp.y_crown0 if sp.has_trunk else yb + 0.12 * H
    y_top = yb + H
    r_base = sp.trunk_radius if (base_s is None and sp.has_trunk) else max(0.016 * H, 0.05)
    lean = np.array([rng.uniform(-0.015, 0.015), 0.0, rng.uniform(-0.015, 0.015)]) * H
    fol = np.asarray(colour if colour is not None else sp.foliage, float)
    fol_dark = sp.foliage_dark if colour is None else fol * 0.8
    fol_light = sp.foliage_light if (colour is None or snowy) else fol * 1.2
    if snowy:
        # Snowy sprites: needles = the darker colours, snow = the light ones (a little frost only:
        # with more the whole tree read pale grey on screen).
        needle_col = np.minimum(fol_dark, np.array([0.25, 0.33, 0.25]) + 0.15) * 0.88 + 0.12 * np.array([0.8, 0.84, 0.86])
    else:
        needle_col = fol
    needle_gain = LEAF_GAIN
    if not columnar:  # pines and conifer rows (cypresses keep the sprite's teal)
        needle_col = np.asarray(needle_col, float) * NEEDLE_HUE
        needle_gain = NEEDLE_GAIN
    bark = _tint(sp.bark if base_s is None else sp.bark * 0.9, "bark_pine", BARK_GAIN)
    lods = []
    for lod in (0, 1):
        mesh = Mesh()
        rngl = random.Random(seed * 13 + 5)
        # Trunk to the top.
        nseg = 10 if lod == 0 else 5
        path = [base + lean * (k / nseg) ** 2 + np.array([0.0, H * k / nseg, 0.0]) for k in range(nseg + 1)]
        radii = [r_base * (1.0 - 0.92 * k / nseg) * (1.3 if k == 0 else 1.0) for k in range(nseg + 1)]

        def twind(k, nseg=nseg):
            return (k / nseg, 0.0, 0.0, 0.0)
        tube(mesh, path, radii, 9 if lod == 0 else 5, bark, LAYER["bark_pine"], twind,
             lambda k, nseg=nseg: 0.6 + 0.4 * k / nseg)
        # Whorls.
        dz = float(np.clip(H / 26.0, 0.28, 0.7)) / math.sqrt(detail) * (1.0 if lod == 0 else 1.6)
        if columnar:
            dz *= 0.6
        card_sz = float(np.clip(0.085 * H ** 0.85, 0.4, 1.4)) * (1.0 if lod == 0 else 1.45)
        y = y_c0
        k_whorl = 0
        golden = math.pi * (3 - math.sqrt(5))
        az0 = rngl.uniform(0, 6.28)
        while y < y_top - 0.5 * dz:
            t = (y - yb) / H
            tc = (y - y_c0) / max(y_top - y_c0, 1e-3)
            reach = radius_fn(y) * rngl.uniform(1.0, 1.2)
            nbr = rngl.randint(4, 6) if lod == 0 else 4
            trunk_p = base + lean * t ** 2 + np.array([0.0, y - yb, 0.0])
            for b in range(nbr):
                az = az0 + k_whorl * golden + 2 * math.pi * b / nbr + rngl.uniform(-0.25, 0.25)
                out = np.array([math.cos(az), 0.0, math.sin(az)])
                pitch = math.radians(-22 + 50 * tc) + rngl.uniform(-0.12, 0.12)
                L = max(reach, 0.25)
                if columnar:  # upright branches reaching the crown's surface
                    pitch = math.radians(rngl.uniform(55, 70))
                    L = max(reach / math.cos(pitch), 0.3) * 0.9
                pts = []
                for j in range(5):
                    s = j / 4
                    sag = 0.12 * L * (1 - tc) * math.sin(math.pi * s)
                    up = L * math.sin(pitch) * s - sag + 0.06 * L * s ** 3
                    pts.append(trunk_p + out * (L * math.cos(pitch) * s) + np.array([0.0, up, 0.0]))
                r0 = max(0.30 * r_base * (1.0 - t), 0.012)
                phase = _hash01(seed * 131 + k_whorl * 7 + b)
                wind = (lambda j, t=t, phase=phase: (t, j / 4, phase, 0.0))
                if lod == 0 or r0 > 0.03:
                    tube(mesh, pts[:4], [r0, r0 * 0.7, r0 * 0.45, r0 * 0.25], 4 if lod == 0 else 3, bark,
                         LAYER["bark_pine"], wind, lambda j: 0.7)
                # Needle sprays along the branch: a flat card (the frond plane) and tilted ones, so
                # the branch has volume from the side too (seen edge-on, flat sprays left the
                # pines skeletal at track level, more so in the distance). LOD1: one steep card.
                ncards = max(1, int(L / (0.6 * card_sz))) if lod == 0 else max(1, int(L / (0.75 * card_sz)))
                for c in range(ncards):
                    s0 = 0.05 + 0.95 * c / ncards
                    j = min(int(s0 * 4), 3)
                    f = s0 * 4 - j
                    p0 = pts[j] * (1 - f) + pts[j + 1] * f
                    tang = _norm(pts[j + 1] - pts[j])
                    side = _norm(np.cross([0.0, 1.0, 0.0], tang))
                    if lod == 1:
                        tilts = (rngl.choice((-0.85, 0.85)),)
                    elif columnar:
                        tilts = (0.0, rngl.choice((-0.9, 0.9)))
                    else:
                        tilts = (0.0, 0.9, -0.9)
                    for tilt in tilts:
                        udir = _norm(side * math.cos(tilt) + np.cross(tang, side) * math.sin(tilt))
                        sz = card_sz * rngl.uniform(0.85, 1.15) * (1.0 - 0.35 * tc)
                        hn = _norm(out * 0.6 + np.array([0.0, 0.8, 0.0]))
                        ao = 0.55 + 0.45 * min(1.0, s0 + 0.3) * (0.8 + 0.2 * tc)
                        col = needle_col * rngl.uniform(0.9, 1.1)
                        wsc = 0.95 if lod == 0 else 1.5
                        card(mesh, p0 - tang * 0.1 * sz, tang, udir, sz * wsc, sz * 1.1, _tint(col, "needles", needle_gain) * ao,
                             LAYER["needles"], (t, s0, phase), 0.7, F_LEAF, nrm_vol=hn)
                        if snowy and (tilt == 0.0 or lod == 1) and rngl.random() < 0.75:
                            # Snow lies on the upper side of the spray: a clump card just above it.
                            cn = np.cross(udir, tang)
                            if cn[1] < 0:
                                cn = -cn
                            lift = cn * 0.06 * sz + np.array([0.0, 0.03 * sz, 0.0])
                            card(mesh, p0 - tang * 0.02 * sz + lift, tang, udir, sz * 0.66 * wsc / 0.95, sz * 0.8,
                                 _tint(np.clip(np.asarray(fol_light) * 1.1, 0.3, 1.0), "snow") * (0.85 + 0.15 * tc), LAYER["snow"],
                                 (t, s0, phase), 0.3, F_LEAF | F_SNOW, nrm_vol=np.array([0.0, 1.0, 0.0]))
            y += dz * rngl.uniform(0.85, 1.15)
            k_whorl += 1
        # Leader: crossed cards around the top.
        top = base + lean + np.array([0.0, H, 0.0])
        for a in range(3 if lod == 0 else 2):
            ang = math.pi * a / (3 if lod == 0 else 2)
            udir = np.array([math.cos(ang), 0.0, math.sin(ang)])
            card(mesh, top - np.array([0.0, card_sz * 1.1, 0.0]), np.array([0.0, 1.0, 0.0]), udir, card_sz * 0.7,
                 card_sz * 1.2, _tint(needle_col, "needles"), LAYER["needles"], (1.0, 0.3, 0.5), 0.5, F_LEAF,
                 nrm_vol=np.array([0.0, 1.0, 0.0]))
            if snowy:
                card(mesh, top - np.array([0.0, card_sz * 0.8, 0.0]) + udir * 0.02, np.array([0.0, 1.0, 0.0]), udir,
                     card_sz * 0.6, card_sz * 0.9, _tint(np.clip(np.asarray(fol_light) * 1.1, 0.3, 1.0), "snow"), LAYER["snow"],
                     (1.0, 0.3, 0.5), 0.3, F_LEAF | F_SNOW, nrm_vol=np.array([0.0, 1.0, 0.0]))
        lods.append(mesh)
    return lods


# ---------------------------------------------------------------------------------------
# Palms

def build_palm(sprite, seed, base_s=None, depth=0.0, height=None, crown_r=None, colour=None, squat=None,
               detail=1.0):
    rng = random.Random(seed)
    sp = sprite
    yb = sp.y_ground
    H = sp.height if height is None else height
    single = base_s is None
    # Trunk centre line (single palms: the sprite's, with its lean).
    if single and sp.trunk:
        tr = sp.trunk
        step = max(1, len(tr) // 12)
        cl = [(tr[k][0], tr[k][1], tr[k][2]) for k in range(0, len(tr), step)] + [tr[-1]]
        y_crown = sp.y_crown0
        # The fronds spring from inside the painted crown: continue the trunk (same lean) into it.
        top_y = y_crown + 0.3 * (sp.y_top - y_crown)
        if len(cl) >= 2:
            (ya, sa, ra), (yb_, sb, rb) = cl[max(0, len(cl) - 4)], cl[-1]
            slope = (sb - sa) / max(yb_ - ya, 1e-3)
        else:
            slope, sb, rb = 0.0, cl[-1][1], cl[-1][2]
        for k in range(1, 4):
            y = y_crown + (top_y - y_crown) * k / 3
            cl.append((y, sb + slope * (y - y_crown), rb))
    else:
        s_axis = sp.axis_s if base_s is None else base_s
        y_crown = yb + H * 0.78
        lean = rng.uniform(-0.12, 0.12) * H
        cl = [(yb + (y_crown - yb) * k / 8, s_axis + lean * (k / 8) ** 1.6, 0.0) for k in range(9)]
    if squat is None:
        squat = single and (y_crown - yb) < 0.45 * H
    pts = np.array([sp.to3d(s, y, depth) for y, s, _ in cl])
    # Smooth the centre line.
    for _ in range(3):
        pts[1:-1] = 0.5 * pts[1:-1] + 0.25 * (pts[:-2] + pts[2:])
    if single and sp.trunk:
        lower = sorted(r for _, _, r in sp.trunk[: max(2, int(len(sp.trunk) * 0.7))])
        r_med = max(lower[len(lower) // 2] * 0.95, 0.09)
        rads = np.array([r_med * (1.08 - 0.16 * k / max(len(cl) - 1, 1)) for k in range(len(cl))])
    else:
        rads = np.full(len(pts), max(0.018 * H, 0.1))
    if squat:
        rads = np.maximum(rads, 0.035 * H)
    rads[0] *= 1.3
    trunk_h = pts[-1][1] - yb
    top = pts[-1]
    if crown_r is None:
        crown_r = sp.max_radius if single else 0.4 * H
    fol = np.asarray(colour if colour is not None else sp.foliage, float)
    fol_l = sp.foliage_light if colour is None else fol * 1.15
    bark_layer = "bark_palm_diamond" if squat else "bark_palm"
    bark = _tint(sp.bark if single else np.array([0.45, 0.38, 0.30]), bark_layer, BARK_GAIN)
    dead_col = np.array([0.42, 0.33, 0.20])
    lods = []
    for lod in (0, 1):
        mesh = Mesh()
        rngl = random.Random(seed * 17 + 3)
        tube(mesh, pts if lod == 0 else pts[::2] if len(pts) > 4 else pts, list(rads if lod == 0 else rads[::2] if len(pts) > 4 else rads),
             10 if lod == 0 else 5, bark, LAYER[bark_layer],
             lambda k, n=len(pts): ((pts[min(k, n - 1)][1] - yb) / H, 0.0, 0.0, 0.0), lambda k: 0.85)
        nf = (34 if squat else 26) if lod == 0 else (14 if squat else 12)
        L0 = crown_r * (1.15 if not squat else 1.1)
        if single:
            L0 = min(max(L0, (sp.y_top - top[1]) / 0.95), crown_r * 1.45)
        golden = math.pi * (3 - math.sqrt(5))
        segs = 9 if lod == 0 else 4
        fronds = []
        for f in range(nf):
            frac = f / max(nf - 1, 1)  # 0 = young inner fronds (up), 1 = old outer (drooping)
            elev = (math.radians(72 - 95 * frac) if not squat else math.radians(55 - 60 * frac)) + rngl.uniform(-0.12, 0.12)
            fronds.append((golden * f * (1 if lod == 0 else 1.6) + rngl.uniform(-0.1, 0.1), elev, frac, False))
        if lod == 0:
            for d in range(rngl.randint(2, 4)):
                fronds.append((rngl.uniform(0, 6.28), math.radians(-75) + rngl.uniform(-0.1, 0.1), 1.0, True))
        for fi, (az, elev, frac, dead) in enumerate(fronds):
            L = L0 * rngl.uniform(0.85, 1.05) * (0.8 if dead else 1.0)
            out = np.array([math.cos(az), 0.0, math.sin(az)])
            droop = (0.75 + 0.45 * frac) if not squat else (0.25 + 0.3 * frac)
            rach = []
            for j in range(segs + 1):
                t = j / segs
                horiz = L * math.cos(elev) * t
                vert = L * math.sin(elev) * t - droop * L * t * t * max(0.2, math.cos(elev))
                rach.append(top + out * horiz + np.array([0.0, vert, 0.0]))
            rach = np.array(rach)
            W = L * (0.62 if not squat else 0.48) * (1.0 if lod == 0 else 1.25)
            phase = _hash01(seed * 31 + fi)
            mid = top + out * L * 0.5 * math.cos(elev)
            fcol = (0.6 * sp.green + 0.4 * sp.green_light) * rngl.uniform(0.85, 1.12) if colour is None else fol
            col = (dead_col if dead else np.asarray(fcol) * rngl.uniform(0.9, 1.1)) * (0.85 + 0.15 * (1 - frac))
            tint = _tint(col, "frond", LEAF_GAIN)
            fold = math.radians(-22 if not squat else 18)  # coconut leaflets hang, date palms V-fold up
            rows = []
            for j in range(segs + 1):
                t = j / segs
                tang = _norm(rach[min(j + 1, segs)] - rach[max(j - 1, 0)])
                side = _norm(np.cross([0.0, 1.0, 0.0], tang)) if abs(tang[1]) < 0.98 else out
                up = _norm(np.cross(tang, side))
                w = W * (math.sin(math.pi * min(0.08 + 0.88 * t, 1.0)) ** 0.6) * 0.5
                ln = side * math.cos(fold) + up * math.sin(fold)
                rn = -side * math.cos(fold) + up * math.sin(fold)
                droop_l = np.array([0.0, -0.15 * w * t, 0.0])
                v = 256.0 * (1.0 - t)
                hn = _norm(up * 0.7 + out * 0.3)
                wn = ((rach[j][1] - yb) / H, t, phase)
                ao = 0.65 + 0.35 * t
                c4 = tint * ao
                rows.append((
                    mesh.vertex(tuple(rach[j] + ln * w + droop_l), tuple(hn), (0.0, v), (*c4, 1.0), LAYER["frond"],
                                (*wn, 1.0), F_LEAF | F_FROND),
                    mesh.vertex(tuple(rach[j]), tuple(hn), (128.0, v), (*c4, 1.0), LAYER["frond"],
                                (*wn, 0.2 * t), F_LEAF | F_FROND),
                    mesh.vertex(tuple(rach[j] + rn * w + droop_l), tuple(hn), (256.0, v), (*c4, 1.0), LAYER["frond"],
                                (*wn, 1.0), F_LEAF | F_FROND)))
            for j in range(segs):
                a, b = rows[j], rows[j + 1]
                for k in range(2):
                    mesh.tri(a[k], b[k], b[k + 1])
                    mesh.tri(a[k], b[k + 1], a[k + 1])
        lods.append(mesh)
    return lods


# ---------------------------------------------------------------------------------------
# Forest strips

def strip_style(sprite, blocks):
    names = " ".join(b.name.lower() for b in blocks)
    if "jung" in names:
        return "jungle"
    tops, _ = sprite.skyline()
    valid = tops > 0
    if valid.sum() < 8:
        return "broadleaf"
    t = ndimage.uniform_filter1d(np.where(valid, tops, tops[valid].min()), 3)
    # Conifer rows: sharp peaks (a cone drops ~3 m within 1.5 m of its top; a round crown of 4 m
    # radius drops 0.3 m).
    k = max(1, int(1.5 / sprite.res_m))
    drops = []
    w = max(1, int(1.0 / sprite.res_m))
    for j in range(k, len(t) - k):
        if valid[j] and t[j] >= t[max(j - w, 0):j + w + 1].max():
            drops.append(t[j] - 0.5 * (t[j - k] + t[j + k]))
    return "conifer" if drops and np.median(drops) > 1.4 else "broadleaf"


def build_strip(sprite, blocks, seed, snowy=False, detail=0.45):
    """A row of varied trees along the strip's skyline, in two staggered rows, plus undergrowth.
    Returns [lod0, lod1] meshes."""
    rng = random.Random(seed)
    sp = sprite
    style = strip_style(sp, blocks)
    tops, bots = sp.skyline()
    W = sp.W
    lods = [Mesh(), Mesh()]
    spacing = 4.2 if style != "conifer" else 3.4
    s = sp.s0 + rng.uniform(0.3, 1.0) * spacing * 0.5
    s_end = sp.s0 + W * sp.res_m
    k = 0
    while s < s_end - 0.5:
        j = sp.col_of(s)
        j0, j1 = max(j - int(1.0 / sp.res_m), 0), min(j + int(1.0 / sp.res_m) + 1, W)
        top = tops[j0:j1].max()
        if top <= 0:
            s += spacing
            continue
        H = (top - sp.y_ground) * rng.uniform(0.88, 1.0)
        back = k % 2 == 1
        depth = rng.uniform(1.0, 3.0) * (-1 if back else 1) + rng.uniform(-0.5, 0.5)
        if back:
            H *= rng.uniform(1.0, 1.08)
        cols = sp.cv["rgba"][:, j0:j1, :3][sp.A[:, j0:j1]]
        colour = np.median(cols, axis=0) / 255.0 if len(cols) else sp.foliage
        colour = colour * rng.uniform(0.9, 1.1)
        sub_seed = seed * 1000 + k
        kind = style
        if style == "jungle":
            kind = "palm" if rng.random() < 0.55 else "broadleaf"
        if kind == "conifer":
            r_c = min(spacing * rng.uniform(1.0, 1.25), 0.3 * H)
            meshes = build_conifer(sp, sub_seed, snowy=snowy, base_s=s, depth=depth, height=H,
                                   radius_fn=lambda y, H=H, r_c=r_c: r_c * max(0.0, 1.0 - (y - sp.y_ground) / H) ** 0.9,
                                   y_c0=sp.y_ground + 0.08 * H, colour=colour, detail=max(detail, 0.75))
        elif kind == "palm":
            meshes = build_palm(sp, sub_seed, base_s=s, depth=depth, height=H * 0.95, crown_r=min(0.38 * H, 4.5),
                                colour=colour, detail=detail)
        else:
            r_c = min(spacing * rng.uniform(0.85, 1.1), 0.48 * H)
            y_c0 = sp.y_ground + H * (rng.uniform(0.06, 0.16) if not back else rng.uniform(0.2, 0.3))
            y_t = sp.y_ground + H

            def rfn(y, r_c=r_c, y_c0=y_c0, y_t=y_t):
                t = (y - y_c0) / max(y_t - y_c0, 1e-3)
                return r_c * max(0.0, math.sin(math.pi * min(max(t, 0.0), 1.0))) ** 0.6, 0.0
            spec = broadleaf_spec(sp, rng, sub_seed, "tree", base_s=s, depth=depth, height=H,
                                  profile=(y_c0, rfn, r_c), colour_fn=lambda p, c=colour: c, detail=detail)
            meshes, _ = build_broadleaf(sp, sub_seed, kind="tree", spec=spec)
        for l in (0, 1):
            lods[l].extend(meshes[l])
        # Undergrowth bush in front of the gaps (the sprite's foliage reaches the ground).
        if not back and style != "conifer":
            bh = rng.uniform(1.8, 3.4)
            bs = s + spacing * 0.5
            rb = rng.uniform(1.4, 2.2)

            def bfn(y, rb=rb, bh=bh):
                t = (y - sp.y_ground) / bh
                return rb * max(0.0, math.sin(math.pi * min(max(t * 0.85 + 0.12, 0.0), 1.0))) ** 0.5, 0.0
            spec = broadleaf_spec(sp, rng, sub_seed + 500, "bush", base_s=bs, depth=depth + 1.5, height=bh,
                                  profile=(sp.y_ground + 0.05, bfn, rb), colour_fn=lambda p, c=colour: c * 0.85,
                                  detail=detail * 0.7)
            meshes, _ = build_broadleaf(sp, sub_seed + 500, kind="bush", spec=spec)
            for l in (0, 1):
                lods[l].extend(meshes[l])
        s += spacing * rng.uniform(0.75, 1.2) * (0.6 if back else 1.0) + (0 if back else 0)
        k += 1
    return lods


# ---------------------------------------------------------------------------------------
# Entry points

def build_species(blocks, mats, kind, seed, sprite=None):
    """[lod0 Mesh, lod1 Mesh] for one variant of a plant object."""
    sp = sprite or Sprite(blocks, mats)
    snowy = is_snowy(blocks)
    if kind == "pine":
        return build_conifer(sp, seed, snowy=snowy)
    if kind == "palm":
        return build_palm(sp, seed)
    if kind == "strip":
        return build_strip(sp, blocks, seed, snowy=snowy)
    if kind == "bush":
        meshes, _ = build_broadleaf(sp, seed, kind="bush")
        return meshes
    # Columnar trees (Italian cypress): crown much taller than wide -> dense upright sprays.
    crown_h = sp.y_top - sp.y_crown0
    if sp.max_radius < 0.17 * crown_h:
        return build_conifer(sp, seed, columnar=True)
    meshes, _ = build_broadleaf(sp, seed, kind="tree")
    return meshes


def mesh_stats(m):
    a = m.arrays()
    if a is None:
        return {"tris": 0, "verts": 0}
    return {"tris": len(a["T"]), "verts": len(a["P"]), "leaf_tris": int(np.sum(a["F"][a["T"][:, 0]] & F_LEAF > 0)),
            "bounds": (a["P"].min(axis=0).round(2).tolist(), a["P"].max(axis=0).round(2).tolist())}


def main():
    import export_track
    import scrtrack
    import veg_preview
    args = sys.argv[1:]
    extract, track, out = args[0], args[1], args[2]
    only = int(args[args.index("--object") + 1]) if "--object" in args else None
    K = int(args[args.index("--variants") + 1]) if "--variants" in args else 1
    gfx = os.path.join(extract, track + "H")
    pal = export_track.load_palette(os.path.join(gfx, track + ".COL"))
    mlb = open(os.path.join(gfx, track + ".MLB"), "rb").read()
    mats = export_track.Materials(mlb, pal)
    objects, inst = scrtrack.load_track(extract, track)
    os.makedirs(out, exist_ok=True)
    import time
    for o in sorted(set(i.obj for i in inst)):
        if only is not None and o != only:
            continue
        blocks = objects[o].lods[0]
        if not blocks:
            continue
        kind = classify(blocks, mats)
        if not kind:
            continue
        sp = Sprite(blocks, mats)
        for var in range(K):
            t0 = time.time()
            lods = build_species(blocks, mats, kind, seed=o * 101 + var, sprite=sp)
            st0, st1 = mesh_stats(lods[0]), mesh_stats(lods[1])
            name = "%s_obj%03d_%s_%s_v%d" % (track, o, kind, blocks[0].name, var)
            print("%s: lod0 %d tris, lod1 %d tris (%.1fs)" % (name, st0["tris"], st1["tris"], time.time() - t0))
            veg_preview.species_sheet(sp, lods, os.path.join(out, name + ".png"), title=name)


if __name__ == "__main__":
    main()
