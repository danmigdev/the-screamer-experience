"""3D replacements of the remaining sprite objects: road signs, chevrons and billboards on legs,
cut-out lettering and banners, cacti, fences and guard rails, lamp posts, grandstand crowds.

The original draws them as flat see-through quads (material type 64: palette index 0 is a hole).
Every part built here is textured with the object's own texels (so the HD pack applies):

- the faces of an object are grouped by plane; per plane a canvas rasterises the coverage, the
  original uv and the face of every pixel (front and back side separately), and every face gets
  an affine map from plane coordinates to uv, so any point of the plane maps back to a texel;
- signs: the narrow opaque columns under the board are legs (cylinders, or alpha-tested square
  trusses for lattice legs, standing behind the board); the board becomes a thin box: the front
  is the original face, the back is the object's own back texture when it has one, otherwise a
  neutral colour taken from the board border, like the edges;
- lettering and other cut-outs: the silhouette (marching squares of the coverage) is extruded
  into a slab: front and back are the original faces, the side walls take the edge texels,
  darker;
- fences: full-height opaque columns become posts, full-length opaque rows become rails or
  tubes; the rest (wire mesh) stays an alpha-tested panel, now visible from both sides;
- cacti: tubes along the medial axis of the silhouette (trunk and arms);
- lamp posts (crossed quads): a lathe of the silhouette around its axis;
- crowd strips: the painted people go; 3D spectators on every stand come from
  tools/crowd3d.py (add_crowds, animated in the vertex shader);
- tunnel light fixtures (added to the tunnel pieces, see add_fixtures): a housing with a lit
  diffuser over every lamp painted on a tunnel ceiling or wall, resting on the folded surface,
  and the list of their lights for the engine.

Geometry is in object units (256 per metre), polygons in the vegetation3d format, emitted per
placement by export_track.py.
"""

import math
import random

import numpy as np

import vegetation3d

UNITS = 256.0
SHADE_FLAG = vegetation3d.SHADE_FLAG
P_FLAT, P_TEX, P_ALPHA = 0, 5, 6

# Random yaw / scale per placement (plants do it): only for free-standing round things.
VARY = {"cactus": True}

# The kind of an object comes from its shape and texels (classify, below the builders); each
# builder checks the geometry again and returns None when the object does not look like what it
# expects (the original quads are then kept).


# ---------------------------------------------------------------------------------------------
# Textures

class Tex:
    """Palette indices and colours of one material (index 0 = hole for type 64)."""

    _cache = {}

    def __init__(self, mats, mat):
        self.mat = mat
        pattern, colour, base, size = mat
        self.w, self.h = (size & 0xFFFF) + 1, (size >> 16) + 1
        idx = np.zeros((self.h, self.w), np.uint8)
        for v in range(self.h):
            row = mats.mlb[base + v * 256: base + v * 256 + self.w]
            idx[v, :len(row)] = np.frombuffer(row, np.uint8)
        pal = np.array(mats.pal, np.uint8).reshape(-1, 3)
        self.idx = idx
        self.rgb = pal[idx]
        self.alpha = (idx != 0) if (pattern & 0xFF) == P_ALPHA else np.ones_like(idx, bool)

    @classmethod
    def get(cls, mats, mat):
        # The entry holds its material table: keyed by id() alone, a freed table (the previous
        # track in a checking script) could hand its address to the next one.
        key = (id(mats), mat)
        if key not in cls._cache or cls._cache[key][0] is not mats:
            cls._cache[key] = (mats, Tex(mats, mat))
        return cls._cache[key][1]

    def chroma(self):
        """Mean (max - min channel) of the opaque texels: 0 for the plain grey back plates."""
        if not hasattr(self, "_chroma"):
            rgb = self.rgb[self.alpha].astype(np.int32)
            self._chroma = float(np.mean(rgb.max(axis=1) - rgb.min(axis=1))) if len(rgb) else 0.0
        return self._chroma

    def texel(self, u, v):
        """Integer texel coordinates of normalised uvs (arrays)."""
        tu = np.clip((np.asarray(u) * self.w / 256.0).astype(np.int64), 0, self.w - 1)
        tv = np.clip((np.asarray(v) * self.h / 256.0).astype(np.int64), 0, self.h - 1)
        return tu, tv


_palette_texel = {}


def flat_material(mats, colour_index):
    """A flat-colour face as an atlas texel of its palette index (the hook passes no vertex
    colours): pattern 5, 1x1 texture at a byte of the .MLB holding that index."""
    key = (id(mats), colour_index & 255)
    if key not in _palette_texel:
        off = mats.mlb.find(bytes([colour_index & 255]), 4096)
        if off < 0:
            off = mats.mlb.find(bytes([colour_index & 255]))
        _palette_texel[key] = max(off, 0)
    return (P_TEX, 0, _palette_texel[key], 0)


# ---------------------------------------------------------------------------------------------
# Planes and faces

class Face:
    def __init__(self, block, face, mats):
        self.block, self.face = block, face
        bp = np.array(block.position, float)
        self.p3 = np.array([np.array(block.vertices[i], float) + bp for i in face.indices])
        self.uv = np.array([block.uvs[i][:2] if block.uvs else (0, 0) for i in face.indices], float)
        self.mat = mats.lookup(face.material, face.colour)
        self.pattern = self.mat[0] & 0xFF
        self.colour = face.colour
        n = -np.array(face.normal, float)  # stored normals point away from the visible side
        ln = np.linalg.norm(n)
        if ln < 1e-6:
            g = np.cross(self.p3[1] - self.p3[0], self.p3[2] - self.p3[0])
            n, ln = g, np.linalg.norm(g) or 1.0
        self.vis = n / ln
        self.side = 1
        self.p2 = None
        self.A = None

    def textured(self):
        return self.pattern in (P_TEX, P_ALPHA)

    def fit_uv(self):
        """Affine map plane (s, y) -> uv from the face corners (least squares)."""
        M = np.c_[self.p2, np.ones(len(self.p2))]
        self.A, *_ = np.linalg.lstsq(M, self.uv, rcond=None)

    def uv_at(self, s, y):
        return np.c_[np.atleast_1d(s), np.atleast_1d(y), np.ones(np.size(s))] @ self.A

    def contains(self, s, y, eps=1.0):
        P = self.p2
        n = len(P)
        sign = 0
        for k in range(n):
            a, b = P[k], P[(k + 1) % n]
            c = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (s - a[0])
            ln = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
            if abs(c) / ln <= eps:
                continue
            if sign == 0:
                sign = 1 if c > 0 else -1
            elif (c > 0) != (sign > 0):
                return False
        return True


class Plane:
    """Faces sharing a plane. N: front direction, V: up in the plane, U = V x N. Plane
    coordinates (s, y) = (p.U, p.V); depth along N from the plane."""

    def __init__(self, N, d, faces):
        self.N = N / np.linalg.norm(N)
        up = np.array([0.0, 1.0, 0.0])
        if abs(self.N[1]) > 0.95:
            up = np.array([0.0, 0.0, 1.0])
        V = up - self.N * np.dot(up, self.N)
        self.V = V / np.linalg.norm(V)
        self.U = np.cross(self.V, self.N)
        self.d = d
        self.faces = faces
        for f in faces:
            f.side = 1 if np.dot(f.vis, self.N) > 0 else -1
            f.p2 = np.c_[f.p3 @ self.U, f.p3 @ self.V]
            f.fit_uv()

    def vertical(self):
        return abs(self.N[1]) < 0.3

    def to3d(self, s, y, depth=0.0):
        return tuple(self.U * s + self.V * y + self.N * (self.d + depth))

    def side_faces(self, side):
        return [f for f in self.faces if f.side == side]

    def face_at(self, s, y, side=None, textured=True):
        for want in ((side,) if side else (1, -1)):
            for f in self.faces:
                if f.side == want and (f.textured() or not textured) and f.contains(s, y):
                    return f
        return None


def object_faces(blocks, mats):
    return [Face(b, f, mats) for b in blocks for f in b.faces]


def planes_of(faces, tol_dot=0.999, tol_d=3.0):
    groups = []
    for f in faces:
        n = f.vis
        k = int(np.argmax(np.abs(n)))
        c = n if n[k] > 0 else -n
        d = float(np.dot(c, f.p3.mean(axis=0)))
        for g in groups:
            if abs(np.dot(g[0], c)) > tol_dot and abs(g[1] - d) < tol_d:
                g[2].append(f)
                break
        else:
            groups.append([c, d, [f]])
    planes = []
    for c, d, fs in groups:
        planes.append(Plane(c, d, fs))
    return planes


def front_side(plane, mats):
    """Re-orients a plane so that N points to its main side: the side with the larger opaque
    area (texels), weighted by colour (a sign's picture against the plain grey plate on its
    back, chroma 0), then the larger texture."""
    score = {1: 0.0, -1: 0.0}
    for f in plane.faces:
        if not f.textured():
            continue
        t = Tex.get(mats, f.mat)
        score[f.side] += abs(polygon_area(f.p2)) * (0.5 + 0.5 * t.alpha.mean()) * (1.0 + t.chroma() / 16.0) \
            + 1e-3 * t.w * t.h
    if score[-1] > score[1] * 1.05:
        return Plane(-plane.N, -plane.d, plane.faces)
    return plane


def polygon_area(P):
    P = np.asarray(P, float)
    if len(P) < 3:
        return 0.0
    x, y = P[:, 0], P[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def mirrored(face, plane):
    """True if the face's texture reads mirrored for a viewer on its visible side (assuming
    the front faces of signs read correctly): sign of the uv Jacobian in viewer axes."""
    A = face.A
    du_ds, dv_ds, du_dy, dv_dy = A[0, 0], A[0, 1], A[1, 0], A[1, 1]
    # viewer's right is -side * s (U points left for a viewer in front of the plane)
    du_dr, dv_dr = -face.side * du_ds, -face.side * dv_ds
    det = du_dr * dv_dy - du_dy * dv_dr
    return det > 0


# ---------------------------------------------------------------------------------------------
# Canvas: rasterised plane

class Canvas:
    """Per side: coverage, uv, face index; pixel (i, j) centre = plane point
    (s0 + (j + .5) res, y0 + (i + .5) res + shear * s)."""

    def __init__(self, plane, mats, res=None, shear=0.0, faces=None, max_px=1600, fine=1.0):
        self.plane, self.mats, self.shear = plane, mats, shear
        faces = [f for f in (faces or plane.faces)]
        self.faces = faces
        P = np.concatenate([f.p2 for f in faces])
        s_lo, s_hi = P[:, 0].min(), P[:, 0].max()
        yy = P[:, 1] - shear * P[:, 0]
        y_lo, y_hi = yy.min(), yy.max()
        if res is None:
            res = 1e9
            for f in faces:
                if not f.textured():
                    continue
                t = Tex.get(mats, f.mat)
                du = np.array([f.A[0, 0] * t.w, f.A[0, 1] * t.h]) / 256.0
                dv = np.array([f.A[1, 0] * t.w, f.A[1, 1] * t.h]) / 256.0
                ts = max(np.linalg.norm(du), np.linalg.norm(dv), 1e-6)
                res = min(res, 1.0 / ts)
            res = min(max(res / fine, 2.0), 64.0)
        res = max(res, (s_hi - s_lo) / max_px, (y_hi - y_lo) / max_px)
        self.res = res
        self.s0, self.y0 = s_lo - res, y_lo - res
        self.W = int(math.ceil((s_hi - s_lo) / res)) + 2
        self.H = int(math.ceil((y_hi - y_lo) / res)) + 2
        self.cov = {1: np.zeros((self.H, self.W), bool), -1: np.zeros((self.H, self.W), bool)}
        self.fid = {1: np.full((self.H, self.W), -1, np.int32), -1: np.full((self.H, self.W), -1, np.int32)}
        self.uv = {1: np.zeros((self.H, self.W, 2), np.float32), -1: np.zeros((self.H, self.W, 2), np.float32)}
        for k, f in enumerate(faces):
            self._raster(k, f)
        self.mask = self.cov[1] | self.cov[-1]

    def plane_xy(self, i, j):
        s = self.s0 + (np.asarray(j, float) + 0.5) * self.res
        y = self.y0 + (np.asarray(i, float) + 0.5) * self.res + self.shear * s
        return s, y

    def pixel_of(self, s, y):
        j = (s - self.s0) / self.res - 0.5
        i = (y - self.shear * s - self.y0) / self.res - 0.5
        return i, j

    def _raster(self, k, f):
        Q = np.c_[f.p2[:, 0], f.p2[:, 1] - self.shear * f.p2[:, 0]]
        tex = Tex.get(self.mats, f.mat) if f.textured() else None
        for t in range(1, len(Q) - 1):
            a, b, c = Q[0], Q[t], Q[t + 1]
            det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if abs(det) < 1e-9:
                continue
            xs, ys = [a[0], b[0], c[0]], [a[1], b[1], c[1]]
            j0 = max(int((min(xs) - self.s0) / self.res) - 1, 0)
            j1 = min(int((max(xs) - self.s0) / self.res) + 1, self.W - 1)
            i0 = max(int((min(ys) - self.y0) / self.res) - 1, 0)
            i1 = min(int((max(ys) - self.y0) / self.res) + 1, self.H - 1)
            if j1 < j0 or i1 < i0:
                continue
            ii, jj = np.mgrid[i0:i1 + 1, j0:j1 + 1]
            px = self.s0 + (jj + 0.5) * self.res
            py = self.y0 + (ii + 0.5) * self.res
            l1 = ((px - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (py - a[1])) / det
            l2 = ((b[0] - a[0]) * (py - a[1]) - (px - a[0]) * (b[1] - a[1])) / det
            inside = (l1 >= -1e-6) & (l2 >= -1e-6) & (l1 + l2 <= 1 + 1e-6)
            if not inside.any():
                continue
            s_pl = px[inside]
            y_pl = py[inside] + self.shear * s_pl
            uv = f.uv_at(s_pl, y_pl)
            if tex is not None:
                tu, tv = tex.texel(uv[:, 0], uv[:, 1])
                opaque = tex.alpha[tv, tu]
            else:
                opaque = np.ones(len(s_pl), bool)
            I, J = ii[inside], jj[inside]
            side = f.side
            keep = opaque | (self.fid[side][I, J] < 0)
            keep &= ~(self.cov[side][I, J] & ~opaque)
            I, J = I[keep], J[keep]
            self.cov[side][I, J] |= opaque[keep]
            self.fid[side][I, J] = k
            self.uv[side][I, J] = uv[keep]

    def pixel_face(self, i, j, prefer=1):
        for side in (prefer, -prefer):
            if self.cov[side][i, j]:
                return self.faces[self.fid[side][i, j]], side
        return None, 0

    def rgb(self, side=None):
        """Colour of every pixel (front preferred)."""
        out = np.zeros((self.H, self.W, 3), np.uint8)
        for sd in ((side,) if side else (-1, 1)):
            for k, f in enumerate(self.faces):
                if not f.textured():
                    continue
                m = (self.fid[sd] == k) & self.cov[sd]
                if not m.any():
                    continue
                t = Tex.get(self.mats, f.mat)
                tu, tv = t.texel(self.uv[sd][m][:, 0], self.uv[sd][m][:, 1])
                out[m] = t.rgb[tv, tu]
        return out


# ---------------------------------------------------------------------------------------------
# 2D helpers: morphology, contours, simplification, triangulation, clipping

def erode(m, r=1):
    out = m.copy()
    for _ in range(r):
        p = np.pad(out, 1)
        out = p[1:-1, 1:-1] & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return out


def dilate(m, r=1):
    out = m.copy()
    for _ in range(r):
        p = np.pad(out, 1)
        out = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
    return out


def distance(m, limit=200):
    """City-block distance to the outside, in pixels (1 on the rim)."""
    d = np.zeros(m.shape, np.int32)
    cur = m.copy()
    k = 0
    while cur.any() and k < limit:
        k += 1
        d[cur] = k
        cur = erode(cur)
    return d


def components(m):
    """Labels of 4-connected components (numpy flood fill by label propagation)."""
    H, W = m.shape
    lab = np.where(m, np.arange(1, H * W + 1).reshape(H, W), 0)
    while True:
        p = np.pad(lab, 1)
        nb = np.stack([p[1:-1, 1:-1], p[:-2, 1:-1], p[2:, 1:-1], p[1:-1, :-2], p[1:-1, 2:]])
        nb = np.where(nb > 0, nb, np.iinfo(np.int64).max)
        new = np.where(m, nb.min(axis=0), 0)
        if np.array_equal(new, lab):
            break
        lab = new
    ids = np.unique(lab[lab > 0])
    remap = {v: k + 1 for k, v in enumerate(ids)}
    out = np.zeros_like(lab)
    for v, k in remap.items():
        out[lab == v] = k
    return out, len(ids)


# Oriented marching-squares segments (inside on the left, y up). Corner bits: bl 1, br 2,
# tr 4, tl 8. Edge midpoints: B, R, T, L.
_MS = {1: [("B", "L")], 2: [("R", "B")], 3: [("R", "L")], 4: [("T", "R")], 5: [("B", "L"), ("T", "R")],
       6: [("T", "B")], 7: [("T", "L")], 8: [("L", "T")], 9: [("B", "T")], 10: [("R", "B"), ("L", "T")],
       11: [("R", "T")], 12: [("L", "R")], 13: [("B", "R")], 14: [("L", "B")]}


def contours(mask):
    """Closed loops (pixel coordinates (x = j, y = i), inside on the left: outer loops
    counter-clockwise, holes clockwise)."""
    P = np.pad(mask, 1).astype(np.uint8)
    code = P[:-1, :-1] * 1 + P[:-1, 1:] * 2 + P[1:, 1:] * 4 + P[1:, :-1] * 8
    nxt = {}
    I, J = np.nonzero((code > 0) & (code < 15))
    for i, j in zip(I.tolist(), J.tolist()):
        mid = {"B": (2 * j + 1, 2 * i), "R": (2 * j + 2, 2 * i + 1), "T": (2 * j + 1, 2 * i + 2), "L": (2 * j, 2 * i + 1)}
        for a, b in _MS[int(code[i, j])]:
            nxt[mid[a]] = mid[b]
    loops = []
    while nxt:
        start, cur = next(iter(nxt.items()))
        loop = [start]
        del nxt[start]
        while cur != start and cur in nxt:
            loop.append(cur)
            cur = nxt.pop(cur)
        if len(loop) >= 3:
            # padded corner (j, i) = pixel (i - 1, j - 1): pixel centre coordinates
            loops.append([(x / 2.0 - 1.0, y / 2.0 - 1.0) for x, y in loop])
    return loops


def _dp(pts, tol):
    if len(pts) < 3:
        return list(pts)
    a, b = np.array(pts[0], float), np.array(pts[-1], float)
    ab = b - a
    ln = np.linalg.norm(ab)
    P = np.array(pts, float)
    if ln < 1e-9:
        dist = np.linalg.norm(P - a, axis=1)
    else:
        t = np.clip((P - a) @ ab / (ln * ln), 0.0, 1.0)
        dist = np.linalg.norm(P - (a + t[:, None] * ab), axis=1)
    k = int(np.argmax(dist))
    if dist[k] <= tol:
        return [pts[0], pts[-1]]
    left = _dp(pts[:k + 1], tol)
    right = _dp(pts[k:], tol)
    return left[:-1] + right


def simplify(loop, tol=0.45):
    if len(loop) < 8:
        return loop
    P = np.array(loop)
    k = int(np.argmax(np.linalg.norm(P - P[0], axis=1)))
    a = _dp(loop[:k + 1], tol)
    b = _dp(loop[k:] + [loop[0]], tol)
    out = a[:-1] + b[:-1]
    return out if len(out) >= 3 else loop


def triangulate(poly):
    """Ear clipping of a simple polygon (counter-clockwise). Returns index triples."""
    n = len(poly)
    idx = list(range(n))
    P = [tuple(p) for p in poly]
    if polygon_area(P) < 0:
        idx.reverse()

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= -1e-9 and cross(b, c, p) >= -1e-9 and cross(c, a, p) >= -1e-9

    tris = []
    guard = 0
    while len(idx) > 3 and guard < 10 * n:
        guard += 1
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            a, b, c = P[i0], P[i1], P[i2]
            cr = cross(a, b, c)
            if cr <= 1e-9:
                if abs(cr) <= 1e-9:  # collinear: drop the middle vertex
                    idx.pop(k)
                    break
                continue
            if any(inside(P[q], a, b, c) for q in idx if q not in (i0, i1, i2) and P[q] not in (a, b, c)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            break
        else:
            break
    if len(idx) == 3:
        tris.append(tuple(idx))
    elif len(idx) > 3:  # degenerate leftovers: fan
        for k in range(1, len(idx) - 1):
            tris.append((idx[0], idx[k], idx[k + 1]))
    return tris


def clip_half(pts, uvs, a, b, c):
    """Keeps the part of a polygon (2D points + uvs) with a*s + b*y <= c."""
    out_p, out_u = [], []
    n = len(pts)
    for k in range(n):
        p, q = pts[k], pts[(k + 1) % n]
        up, uq = uvs[k], uvs[(k + 1) % n]
        dp = a * p[0] + b * p[1] - c
        dq = a * q[0] + b * q[1] - c
        if dp <= 0:
            out_p.append(p)
            out_u.append(up)
        if (dp <= 0) != (dq <= 0):
            t = dp / (dp - dq)
            out_p.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
            out_u.append((up[0] + (uq[0] - up[0]) * t, up[1] + (uq[1] - up[1]) * t))
    return out_p, out_u


def clip_rect(pts, uvs, s0, s1, y0, y1, shear=0.0):
    """Part of the polygon inside s0 <= s <= s1, y0 <= y - shear s <= y1."""
    for a, b, c in ((-1, 0, -s0), (1, 0, s1), (shear, -1, -y0), (-shear, 1, y1)):
        if len(pts) < 3:
            return [], []
        pts, uvs = clip_half(pts, uvs, a, b, c)
    return (pts, uvs) if len(pts) >= 3 else ([], [])


def clip_outside_rects(pts, uvs, rects, shear=0.0):
    """Pieces of the polygon outside every rectangle (s0, s1, y0, y1)."""
    pieces = [(pts, uvs)]
    for s0, s1, y0, y1 in rects:
        nxt = []
        for p, u in pieces:
            for a, b, c in ((1, 0, s0), (-1, 0, -s1), (-shear, 1, y0), (shear, -1, -y1)):
                # a*s + b*y <= c is the outside half-plane on this edge; the rest goes on
                q, qu = clip_half(p, u, a, b, c)
                if len(q) >= 3 and abs(polygon_area(q)) > 1e-3:
                    nxt.append((q, qu))
                p, u = clip_half(p, u, -a, -b, -c)
                if len(p) < 3:
                    break
        pieces = nxt
    return pieces


# ---------------------------------------------------------------------------------------------
# Output

class Out:
    """Polygons in the vegetation3d format: (points, uvs, material, shades, coverages[, normals])."""

    def __init__(self):
        self.polys = []

    def add(self, pts, uvs, mat, shade=1.0, normals=None, outward=None):
        pts = [tuple(map(float, p)) for p in pts]
        # Inside the material rectangle: parts reaching past their face (legs into the ground,
        # posts at the end of a panel) take its edge texels, as the shader's clamp would.
        uvs = [(min(max(float(u[0]), 0.0), 256.0), min(max(float(u[1]), 0.0), 256.0)) for u in uvs]
        n = len(pts)
        if n < 3:
            return
        shades = list(shade) if isinstance(shade, (list, tuple)) else [shade] * n
        if outward is not None:
            g = np.cross(np.subtract(pts[1], pts[0]), np.subtract(pts[2], pts[0]))
            if np.linalg.norm(g) > 1e-9 and np.dot(g, outward) < 0:
                pts, uvs, shades = pts[::-1], uvs[::-1], shades[::-1]
                if normals is not None:
                    normals = normals[::-1]
        pattern, colour, base, size = mat
        if any(abs(s - 1.0) > 1e-3 for s in shades):
            pattern |= SHADE_FLAG
        m = (pattern, colour, base, size)
        if normals is not None:
            self.polys.append((pts, uvs, m, shades, [1.0] * n, [tuple(map(float, q)) for q in normals]))
        else:
            self.polys.append((pts, uvs, m, shades, [1.0] * n))

    def face_copy(self, plane, pts2, uvs, mat, depth, flip=False, shade=1.0):
        P = [plane.to3d(s, y, depth) for s, y in pts2]
        U = list(uvs)
        if flip:
            P, U = P[::-1], U[::-1]
        self.add(P, U, mat, shade)

    def triangles(self):
        return sum(len(p[0]) - 2 for p in self.polys)


def opaque_mat(mat):
    return ((mat[0] & ~0xFF) | P_TEX, mat[1], mat[2], mat[3])


def emit_original(out, faces, mats, plane=None, depth=0.0):
    """Faces as they are (flat colours as palette texels), optionally moved along the plane."""
    for f in faces:
        pts = f.p3
        if plane is not None and depth:
            pts = pts + plane.N * depth
        if f.pattern == P_FLAT:
            out.add(pts, [(0.0, 0.0)] * len(pts), flat_material(mats, f.colour))
        else:
            out.add(pts, f.uv, f.mat)


# ---------------------------------------------------------------------------------------------
# Building blocks

def edge_uv(cv, x, y, nx, ny, prefer=1, steps=(1.5, 2.5, 0.8, 3.5)):
    """uv and face of an opaque pixel just inside a contour point (x, y pixel coordinates,
    outward normal (nx, ny))."""
    for d in steps:
        i, j = int(round(y - ny * d)), int(round(x - nx * d))
        if 0 <= i < cv.H and 0 <= j < cv.W:
            f, side = cv.pixel_face(i, j, prefer)
            if f is not None:
                return tuple(map(float, cv.uv[side][i, j])), f
    i, j = int(round(y)), int(round(x))
    I, J = np.nonzero(cv.mask[max(i - 4, 0):i + 5, max(j - 4, 0):j + 5])
    if len(I):
        k = int(np.argmin((I - 4) ** 2 + (J - 4) ** 2))
        ii, jj = I[k] + max(i - 4, 0), J[k] + max(j - 4, 0)
        f, side = cv.pixel_face(ii, jj, prefer)
        if f is not None:
            return tuple(map(float, cv.uv[side][ii, jj])), f
    return None, None


def walls(out, cv, mask, d_front, d_back, tol=0.45, shade=0.62, uv_fixed=None, min_area=1.5):
    """Side walls along the contour of mask (pixel grid of cv) between the depths d_back and
    d_front. Texture: the texel just inside the edge (or uv_fixed = (uv, mat))."""
    pl = cv.plane
    n_walls = 0
    for loop in contours(mask):
        if abs(polygon_area(loop)) < min_area:
            continue
        loop = simplify(loop, tol)
        n = len(loop)
        for k in range(n):
            (x0, y0), (x1, y1) = loop[k], loop[(k + 1) % n]
            dx, dy = x1 - x0, y1 - y0
            ln = math.hypot(dx, dy)
            if ln < 1e-6:
                continue
            nx, ny = dy / ln, -dx / ln  # inside on the left -> outward on the right
            s0, ya = cv.plane_xy(y0, x0)
            s1, yb = cv.plane_xy(y1, x1)
            if uv_fixed is not None:
                ua = ub = uv_fixed[0]
                mat = uv_fixed[1]
            else:
                ua, fa = edge_uv(cv, x0, y0, nx, ny)
                ub, fb = edge_uv(cv, x1, y1, nx, ny)
                if ua is None and ub is None:
                    continue
                if ua is None:
                    ua, fa = ub, fb
                if ub is None or fb.mat != fa.mat:
                    ub = ua
                mat = opaque_mat(fa.mat)
            # outward normal in 3D (shear: the plane's y of a canvas row depends on s)
            o2 = np.array([nx, ny - cv.shear * nx])
            outward = pl.U * o2[0] + pl.V * o2[1]
            sh = shade * (1.25 if o2[1] > 0.7 * np.linalg.norm(o2) else 0.85 if o2[1] < -0.7 * np.linalg.norm(o2) else 1.0)
            pts = [pl.to3d(float(s0), float(ya), d_front), pl.to3d(float(s1), float(yb), d_front),
                   pl.to3d(float(s1), float(yb), d_back), pl.to3d(float(s0), float(ya), d_back)]
            out.add(pts, [ua, ub, ub, ua], mat, min(sh, 1.0), outward=outward)
            n_walls += 1
    return n_walls


def cap_polygons(out, cv, mask, depth, facing, uv, mat, shade=1.0, tol=0.45, min_area=1.5):
    """Flat cap filling the outer contours of mask (holes ignored), one uv (neutral colour)."""
    pl = cv.plane
    for loop in contours(mask):
        if polygon_area(loop) < min_area:  # holes are clockwise (negative)
            continue
        loop = simplify(loop, tol)
        tris = triangulate(loop)
        P2 = [cv.plane_xy(y, x) for x, y in loop]
        for a, b, c in tris:
            pts = [pl.to3d(float(P2[q][0]), float(P2[q][1]), depth) for q in (a, b, c)]
            out.add(pts, [uv] * 3, mat, shade, outward=pl.N * facing)


def tube(out, pl, path, radii, uv_of, sides=8, shade_of=None, depth0=0.0, mat_of=None, caps=(False, False),
         depth_scale=1.0, phase=0.0, smooth=True):
    """Tube along a path of plane points (s, y[, depth offset]) at depth depth0. The ring vertex
    at angle a lies at in-plane offset r sin(a) across the path and depth r cos(a) (times
    depth_scale), so the front half shows the front image of the plane. uv_of(k, s, y) -> uv of
    a plane point for segment k (one face map per segment keeps uvs affine); mat_of(k) ->
    material of segment k (None: skipped). phase pi/4 with 4 sides makes a box."""
    n = len(path)
    corner = 1.0 / math.cos(math.pi / sides) if phase else 1.0
    rings = []
    for k in range(n):
        p = path[k]
        s, y = p[0], p[1]
        dz = depth0 + (p[2] if len(p) > 2 else 0.0)
        a = np.array(path[min(k + 1, n - 1)][:2], float) - np.array(path[max(k - 1, 0)][:2], float)
        ln = np.linalg.norm(a)
        a = a / ln if ln > 1e-9 else np.array([0.0, 1.0])
        across = np.array([-a[1], a[0]])  # in-plane, left of the direction
        ring = []
        for q in range(sides + 1):
            ang = 2 * math.pi * q / sides + phase
            sa = max(-1.0, min(1.0, math.sin(ang) * corner))
            ca = max(-1.0, min(1.0, math.cos(ang) * corner))
            off = radii[k] * sa
            ps, py = s + across[0] * off, y + across[1] * off
            pos = pl.to3d(ps, py, dz + radii[k] * ca * depth_scale)
            nrm = pl.U * (across[0] * math.sin(ang)) + pl.V * (across[1] * math.sin(ang)) + pl.N * math.cos(ang)
            ring.append((pos, (ps, py), nrm, ang))
        rings.append(ring)
    for k in range(n - 1):
        mat = mat_of(k)
        if mat is None:
            continue
        axis_mid = np.array(pl.to3d((path[k][0] + path[k + 1][0]) / 2, (path[k][1] + path[k + 1][1]) / 2,
                                    depth0 + ((path[k][2] + path[k + 1][2]) / 2 if len(path[k]) > 2 else 0.0)))
        for q in range(sides):
            corners = [rings[k][q], rings[k + 1][q], rings[k + 1][q + 1], rings[k][q + 1]]
            pts = [c[0] for c in corners]
            uvs = [uv_of(k, c[1][0], c[1][1]) for c in corners]
            if smooth:
                sh = [shade_of(c[3]) if shade_of else 1.0 for c in corners]
                nrms = [c[2] for c in corners]
            else:
                am = (corners[0][3] + corners[3][3]) / 2
                sh = shade_of(am) if shade_of else 1.0
                nrms = None
            mid = np.mean(np.array(pts), axis=0)
            out.add(pts, uvs, mat, sh, normals=nrms, outward=mid - axis_mid)
    for end, enabled in ((0, caps[0]), (n - 1, caps[1])):
        if not enabled or n < 2:
            continue
        ring = rings[end]
        p = path[end]
        centre = pl.to3d(p[0], p[1], depth0 + (p[2] if len(p) > 2 else 0.0))
        other = path[1] if end == 0 else path[n - 2]
        tip = np.array(p[:2], float) - np.array(other[:2], float)
        tip = tip / (np.linalg.norm(tip) or 1.0)
        outward = pl.U * tip[0] + pl.V * tip[1]
        k = 0 if end == 0 else n - 2
        mat = mat_of(k)
        if mat is None:
            continue
        uvc = uv_of(k, p[0], p[1])
        for q in range(sides):
            out.add([centre, ring[q][0], ring[q + 1][0]], [uvc, uvc, uvc], mat, 0.8, outward=outward)


def snap_covered(cv, s, y, reach=8):
    """The plane point itself if its canvas pixel is covered (either side), else the centre of
    the nearest covered pixel within reach (pixels)."""
    i, j = cv.pixel_of(s, y)
    i, j = int(round(float(i))), int(round(float(j)))
    if 0 <= i < cv.H and 0 <= j < cv.W and cv.mask[i, j]:
        return s, y
    i0, j0 = max(i - reach, 0), max(j - reach, 0)
    sub = cv.mask[i0:max(i + reach + 1, 0), j0:max(j + reach + 1, 0)]
    I, J = np.nonzero(sub)
    if len(I) == 0:
        return s, y
    k = int(np.argmin((I + i0 - i) ** 2 + (J + j0 - j) ** 2))
    ss, yy = cv.plane_xy(I[k] + i0, J[k] + j0)
    return float(ss), float(yy)


def tube_shade(ang):
    """Baked roundness of a tube: front as the original, sides and back a little darker."""
    c = math.cos(ang)
    return min(1.0, 0.84 + 0.16 * max(c, 0.0) - 0.06 * max(-c, 0.0))


def face_breaks(faces, lo, hi, axis):
    """Cut positions along s (axis 0) or y (axis 1) between lo and hi: the face corners, where
    the uv mapping changes."""
    cuts = {lo, hi}
    for f in faces:
        for v in f.p2[:, axis]:
            if lo + 1.0 < v < hi - 1.0:
                cuts.add(float(v))
    out = []
    for c in sorted(cuts):
        if not out or c - out[-1] > 2.0:
            out.append(c)
    out[-1] = hi
    return out


def segment_face(side_faces, s, y):
    for f in side_faces:
        if f.textured() and f.contains(s, y, eps=2.0):
            return f
    tex = [f for f in side_faces if f.textured()]
    if not tex:
        return None
    # points just outside the faces: the nearest face (by distance to its corners' hull centre)
    return min(tex, key=lambda f: float(np.sum((f.p2.mean(axis=0) - (s, y)) ** 2)))


def bar(out, pl, p0, p1, half, kind, side_faces, alpha=False, depth0=0.0, depth_half=None, clamp=None,
        shade=1.0):
    """Straight bar between plane points p0 and p1 (s, y), half-width `half` across: round tube
    ('round'), box ('box', depth half-size depth_half) or alpha-tested square truss ('truss').
    Split at face corners; texels of every segment from its face's uv map; clamp(s, y) -> (s, y)
    restricts where texels are taken from (legs continuing behind a board)."""
    p0, p1 = np.array(p0, float), np.array(p1, float)
    d = p1 - p0
    L = float(np.linalg.norm(d))
    if L < 1.0:
        return
    axis = 0 if abs(d[0]) >= abs(d[1]) else 1
    lo, hi = sorted((p0[axis], p1[axis]))
    cuts = face_breaks(side_faces, lo, hi, axis)
    ts = sorted(set([(c - p0[axis]) / d[axis] for c in cuts] + [0.0, 1.0]))
    path = [tuple(p0 + d * t) for t in ts]
    segs = []
    for k in range(len(path) - 1):
        mid = (np.array(path[k]) + np.array(path[k + 1])) / 2
        q = clamp(*mid) if clamp else mid
        segs.append(segment_face(side_faces, q[0], q[1]))

    def uv_of(k, s, y):
        if clamp:
            s, y = clamp(s, y)
        return tuple(segs[k].uv_at(s, y)[0])

    def mat_of(k):
        f = segs[k]
        if f is None:
            return None
        return f.mat if alpha else opaque_mat(f.mat)

    radii = [half] * len(path)
    if kind == "round":
        tube(out, pl, path, radii, uv_of, sides=8, shade_of=lambda a: tube_shade(a) * shade, depth0=depth0,
             mat_of=mat_of)
    elif kind == "box":
        dh = depth_half if depth_half is not None else half
        tube(out, pl, path, radii, uv_of, sides=4, shade_of=lambda a: shade * (1.0 if math.cos(a) > 0.6 else 0.8),
             depth0=depth0, mat_of=mat_of, depth_scale=dh / half, phase=math.pi / 4, smooth=False,
             caps=(True, True))
    else:  # truss: four alpha-tested sides showing the front image, both faces of each side
        dirn = d / L
        across = np.array([-dirn[1], dirn[0]])
        for k in range(len(path) - 1):
            a, b = np.array(path[k]), np.array(path[k + 1])
            if segs[k] is None:
                continue
            m = segs[k].mat
            c2 = [a - across * half, b - across * half, b + across * half, a + across * half]
            uvs = [uv_of(k, q[0], q[1]) for q in c2]
            for sgn in (1, -1):  # front and back sides: fixed depth
                pts = [pl.to3d(q[0], q[1], depth0 + sgn * half) for q in c2]
                out.add(pts, uvs, m, 0.95 * shade)
                out.add(pts[::-1], uvs[::-1], m, 0.8 * shade)
            for sgn in (1, -1):  # left and right sides: depth mapped to the across texels
                off = across * half * sgn
                pts = [pl.to3d(a[0] + off[0], a[1] + off[1], depth0 - half),
                       pl.to3d(b[0] + off[0], b[1] + off[1], depth0 - half),
                       pl.to3d(b[0] + off[0], b[1] + off[1], depth0 + half),
                       pl.to3d(a[0] + off[0], a[1] + off[1], depth0 + half)]
                out.add(pts, uvs, m, 0.85 * shade)
                out.add(pts[::-1], uvs[::-1], m, 0.75 * shade)


# ---------------------------------------------------------------------------------------------
# Signs and billboards on legs

def _runs(row):
    """(start, end) inclusive of the True runs of a boolean row."""
    d = np.diff(np.r_[0, row.astype(np.int8), 0])
    starts = np.nonzero(d == 1)[0]
    ends = np.nonzero(d == -1)[0] - 1
    return list(zip(starts.tolist(), ends.tolist()))


def _main_plane(faces, mats):
    planes = planes_of(faces)
    area = [sum(abs(polygon_area(f.p2)) for f in p.faces if f.pattern == P_ALPHA) for p in planes]
    k = int(np.argmax(area))
    return planes, planes[k], area[k], sum(area) - area[k]


def _neutral(cv, mask, side=1):
    """uv and opaque material of a texel of the board border close to the border's median
    colour (the back and the edges of the board)."""
    rim = mask & ~erode(mask, 2)
    rgb = cv.rgb()
    I, J = np.nonzero(rim & cv.cov[side]) if (rim & cv.cov[side]).any() else np.nonzero(rim)
    if len(I) == 0:
        return None
    cols = rgb[I, J].astype(float)
    med = np.median(cols, axis=0)
    k = int(np.argmin(np.sum((cols - med) ** 2, axis=1)))
    f, sd = cv.pixel_face(I[k], J[k], side)
    if f is None:
        return None
    # take the texel a little inside the rim so filtering never reaches a hole
    i, j = I[k], J[k]
    inner = erode(mask, 2)
    if inner.any():
        II, JJ = np.nonzero(inner)
        q = int(np.argmin((II - i) ** 2 + (JJ - j) ** 2))
        if (II[q] - i) ** 2 + (JJ[q] - j) ** 2 <= 9:
            i, j = II[q], JJ[q]
            f2, sd2 = cv.pixel_face(i, j, side)
            if f2 is not None:
                f, sd = f2, sd2
    return tuple(map(float, cv.uv[sd][i, j])), opaque_mat(f.mat)


def _board_legs(A, res):
    """Board and legs of a coverage mask (rows grow upwards): (bottom, top, board_bottom, legs),
    None for fewer than six covered rows. The board starts at the first row from which three
    rows in a row hold a run wider than a leg (board_bottom None without one); the legs are the
    narrow runs under it, tracked upwards by their centre, that last at least half the rows
    under the board (dicts: rows (row, first, last column))."""
    rows = np.nonzero(A.any(axis=1))[0]
    if len(rows) < 6:
        return None
    bottom, top = int(rows[0]), int(rows[-1])
    runs = [_runs(A[i]) for i in range(A.shape[0])]
    max_w = max((b - a + 1) for rr in runs for a, b in rr)
    leg_max = max(2, int(0.42 * UNITS / res), int(0.1 * max_w))
    wide = [any(b - a + 1 > leg_max for a, b in runs[i]) for i in range(A.shape[0])]
    board_bottom = None
    for i in range(bottom, top + 1):
        if all(wide[k] for k in range(i, min(i + 3, top + 1))):
            board_bottom = i
            break
    if board_bottom is None:
        return bottom, top, None, []
    # Legs: runs under the board, tracked upwards by their centre.
    tracks = []
    for i in range(bottom, board_bottom):
        for a, b in runs[i]:
            c = (a + b) / 2.0
            for t in tracks:
                if abs(t["c"] - c) <= leg_max / 2.0 + 1 and t["last"] >= i - 2:
                    t["rows"].append((i, a, b))
                    t["c"], t["last"] = c, i
                    break
            else:
                tracks.append({"c": c, "last": i, "rows": [(i, a, b)]})
    n_leg_rows = board_bottom - bottom
    return bottom, top, board_bottom, [t for t in tracks if len(t["rows"]) >= max(2, 0.5 * n_leg_rows)]


def _chevron_board(cv, bottom, top, left, right):
    """A reflection is meaningful on a turn board. Both approaches see the
    same marks at the same points, pointing in opposite screen directions."""
    h, w = top - bottom + 1, right - left + 1
    if w < 2 * h or h < 8:
        return False
    board = np.s_[bottom:top + 1, left:right + 1]
    if not np.array_equal(cv.cov[1][board], cv.cov[-1][board]) or not np.allclose(
            cv.uv[1][board], cv.uv[-1][board], atol=1e-4):
        return False
    # Across the wings and the tips, alternating light and dark bands
    # repeat at the same pitch. Each tip shifts equally from both wings.
    rows = cv.rgb(1)[board][[h // 4, h // 2, h - 1 - h // 4]].mean(axis=2)
    if np.ptp(rows) < 64:
        return False
    light = rows > (rows.min() + rows.max()) / 2
    low, tips, high = [np.flatnonzero(np.diff(row)) for row in light]
    if len(tips) < 4:
        return False
    pitch = np.median(tips[2:] - tips[:-2])
    tolerance = max(2, 0.1 * pitch)
    if np.any(np.abs(tips[2:] - tips[:-2] - pitch) > tolerance):
        return False
    shifts = []
    for wing, row in ((low, light[0]), (high, light[2])):
        if abs(len(wing) - len(tips)) > 1:
            return False
        # A band can be clipped at the left edge. Pair like transitions
        # (light to dark or dark to light) before measuring the offset.
        start = 0
        if row[0] != light[1, 0]:
            if wing[0] < tips[0]:
                wing = wing[1:]
            else:
                start = 1
        shifts.extend(a - b for a, b in zip(tips[start:], wing))
    shift = np.median(shifts)
    return abs(shift) > tolerance and np.all(np.abs(shifts - shift) <= tolerance)


def build_sign(blocks, mats, seed=0):
    faces = object_faces(blocks, mats)
    if not any(f.pattern == P_ALPHA for f in faces):
        return None
    planes, main, a_main, a_rest = _main_plane(faces, mats)
    if not main.vertical() or a_rest > 0.15 * a_main:
        return None
    out = Out()
    for p in planes:
        if p is not main:
            emit_original(out, p.faces, mats)
    pl = front_side(main, mats)
    cv = Canvas(pl, mats, fine=1.5)
    A = cv.mask
    res = cv.res
    found = _board_legs(A, res)
    if found is None:
        return None
    bottom, top, board_bottom, legs = found
    if board_bottom is None:
        return None
    n_leg_rows = board_bottom - bottom
    if n_leg_rows >= 3 and not legs:
        return None
    # Board: everything from board_bottom up must be a solid shape.
    B = A.copy()
    B[:board_bottom] = False
    cols = np.nonzero(B.any(axis=0))[0]
    bj0, bj1 = int(cols[0]), int(cols[-1])
    fill = B[board_bottom:top + 1, bj0:bj1 + 1].mean()
    if fill < 0.62:
        return None
    s_b0, y_bb = cv.plane_xy(board_bottom - 0.5, bj0 - 0.5)
    s_b1, y_bt = cv.plane_xy(top + 0.5, bj1 + 0.5)
    s_b0, s_b1 = float(s_b0) - res, float(s_b1) + res
    y_bb, y_bt = float(y_bb), float(y_bt) + res
    width_m = (s_b1 - s_b0) / UNITS
    t = min(max(0.02 * width_m, 0.05), 0.22) * UNITS
    fronts = [f for f in pl.faces if f.side == 1 and f.textured()]
    backs = [f for f in pl.faces if f.side == -1 and f.textured()]
    front_mats = {f.mat for f in fronts}
    plate_back = bool(backs) and any(f.mat not in front_mats for f in backs)
    # the same picture readable from behind: a double-sided board, legs inside it
    double = bool(backs) and not plate_back and not any(mirrored(f, pl) for f in backs)
    chevrons = (bool(backs) and not plate_back and not double and bool(legs) and len(front_mats) == 1
                and _chevron_board(cv, board_bottom, top, bj0, bj1))
    own_back = plate_back or double or chevrons
    if double and legs:
        widest = max(float(np.median([b - a + 1 for _, a, b in leg["rows"]])) for leg in legs) * res
        t = max(t, widest * 1.15 + 0.02 * UNITS)
    # front: the original faces cut to the board
    for f in fronts:
        q, u = clip_rect([tuple(p) for p in f.p2], [tuple(x) for x in f.uv], s_b0, s_b1, y_bb, y_bt)
        if q:
            out.face_copy(pl, q, u, f.mat, t / 2)
    neutral = _neutral(cv, B)
    if neutral is None:
        return None
    if own_back:
        for f in backs:
            q, u = clip_rect([tuple(p) for p in f.p2], [tuple(x) for x in f.uv], s_b0, s_b1, y_bb, y_bt)
            if q:
                out.face_copy(pl, q, u, f.mat, -t / 2)
    else:
        cap_polygons(out, cv, B, -t / 2, -1, neutral[0], neutral[1], shade=0.9)
    walls(out, cv, B, t / 2, -t / 2, uv_fixed=neutral, shade=0.78)
    # legs behind the board, up to most of its height
    leg_rects = []
    # Keep the original footprint for the wall clearance measured along the
    # driving lines. End the posts under the strip so neither face is obscured.
    y_leg_top = y_bb if chevrons else y_bb + 0.85 * (y_bt - y_bb)
    for leg in legs:
        R = np.array(leg["rows"])
        j0, j1 = float(np.median(R[:, 1])), float(np.median(R[:, 2]))
        i0 = int(R[:, 0].min())
        half = (j1 - j0 + 1) * res / 2.0
        sc, y_low = cv.plane_xy(i0 - 0.5, (j0 + j1) / 2.0)
        sc, y_low = float(sc), float(y_low)
        region = A[i0:board_bottom, int(j0):int(j1) + 1]
        lattice = region.mean() < 0.75 and half > 0.06 * UNITS
        leg_rects.append((sc - half - res, sc + half + res, y_low - res, y_bb))
        y_cut = y_bb - 0.5 * res

        def clamp(s, y, sc=sc, half=half, y_cut=y_cut):
            return (min(max(s, sc - half * 0.98), sc + half * 0.98), min(y, y_cut))

        leg_faces = fronts or backs
        top = y_bb + 0.3 * (y_bt - y_bb) if double else y_leg_top
        depth0 = 0.0 if double else -(t / 2 + half * (1.0 if lattice else 0.9))
        if lattice:
            bar(out, pl, (sc, y_low - 0.15 * UNITS), (sc, top), half, "truss", leg_faces, alpha=True,
                depth0=depth0, clamp=clamp)
        else:
            bar(out, pl, (sc, y_low - 0.2 * UNITS), (sc, top), half, "round", leg_faces,
                depth0=depth0, clamp=clamp)
    # anything else under the board (struts, small plates) stays as it was
    rest = A.copy()
    rest[board_bottom:] = False
    for s0, s1, y0, y1 in leg_rects:
        i0, j0 = cv.pixel_of(s0, y0)
        i1, j1 = cv.pixel_of(s1, y1)
        rest[max(int(i0), 0):max(int(i1) + 1, 0), max(int(j0), 0):max(int(j1) + 1, 0)] = False
    if rest.sum() > max(8, 0.01 * A.sum()):
        for f in pl.faces:
            q, u = clip_rect([tuple(p) for p in f.p2], [tuple(x) for x in f.uv], -1e9, 1e9, -1e9, y_bb)
            if not q:
                continue
            for q2, u2 in clip_outside_rects(q, u, leg_rects):
                out.face_copy(pl, q2, u2, f.mat, 0.0)
                if not backs:
                    out.face_copy(pl, q2, u2, f.mat, 0.0, flip=True)
    return out.polys


# ---------------------------------------------------------------------------------------------
# Cut-out lettering, banners and other flat cut-outs: extruded silhouettes

def extrude_plane(out, pl, mats, faces, thickness=None, min_t=0.05, max_t=0.4, fine=2.0):
    pl = front_side(Plane(pl.N, pl.d, faces), mats)
    cv = Canvas(pl, mats, fine=fine)
    A = cv.mask
    if A.sum() < 4:
        return False
    if thickness is None:
        dist = distance(A)
        stroke = 2.0 * float(np.percentile(dist[A], 85)) * cv.res
        thickness = min(max(0.55 * stroke, min_t * UNITS), max_t * UNITS)
    t = thickness
    fronts = pl.side_faces(1)
    backs = pl.side_faces(-1)
    for f in fronts:
        out.face_copy(pl, [tuple(p) for p in f.p2], f.uv, f.mat, t / 2)
    if backs:
        for f in backs:
            out.face_copy(pl, [tuple(p) for p in f.p2], f.uv, f.mat, -t / 2)
    else:
        for f in fronts:
            out.face_copy(pl, [tuple(p) for p in f.p2], f.uv, f.mat, -t / 2, flip=True)
    walls(out, cv, A, t / 2, -t / 2, shade=0.62, min_area=4.0)
    return True


def build_letters(blocks, mats, seed=0):
    faces = object_faces(blocks, mats)
    if not any(f.pattern == P_ALPHA for f in faces):
        return None
    out = Out()
    for pl in planes_of(faces):
        alpha = [f for f in pl.faces if f.pattern == P_ALPHA]
        other = [f for f in pl.faces if f.pattern != P_ALPHA]
        emit_original(out, other, mats)
        if alpha and not extrude_plane(out, pl, mats, alpha):
            emit_original(out, alpha, mats)
    return out.polys


# ---------------------------------------------------------------------------------------------
# Fences, guard rails, railings

def _shear(faces):
    """Slope dy/ds of the near-horizontal face edges (fences following the ground)."""
    num = den = 0.0
    for f in faces:
        P = f.p2
        for k in range(len(P)):
            a, b = P[k], P[(k + 1) % len(P)]
            ds, dy = b[0] - a[0], b[1] - a[1]
            if abs(ds) > 3 * abs(dy) and abs(ds) > 1.0:
                w = abs(ds)
                num += dy / ds * w
                den += w
    k = num / den if den else 0.0
    return k if abs(k) > 0.02 else 0.0


def _groups(flags):
    out, start = [], None
    for i, v in enumerate(list(flags) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i - 1))
            start = None
    return out


def fence_plane(out, pl, mats, faces):
    pl = front_side(Plane(pl.N, pl.d, faces), mats)
    shear = _shear(pl.faces)
    cv = Canvas(pl, mats, shear=shear, fine=1.0)
    A = cv.mask
    res = cv.res
    rows = np.nonzero(A.any(axis=1))[0]
    cols = np.nonzero(A.any(axis=0))[0]
    if len(rows) < 3 or len(cols) < 3:
        return False
    ib, it = int(rows[0]), int(rows[-1])
    jl, jr = int(cols[0]), int(cols[-1])
    rowfrac = A[:, jl:jr + 1].mean(axis=1)
    fence_h = it - ib + 1
    length = jr - jl + 1
    rail_max = max(1, int(0.45 * UNITS / res), int(0.1 * fence_h))
    min_bar = max(2, int(math.ceil(0.035 * UNITS / res)))
    rails, panels = [], []
    for a, b in _groups(rowfrac >= 0.8):
        if b - a + 1 > rail_max:
            panels.append((a, b))
        elif b - a + 1 >= min_bar:
            rails.append((a, b))
    if len(rails) > 6:  # wire mesh: keep the real rails (the thickest)
        rails = sorted(sorted(rails, key=lambda g: g[0] - g[1])[:6])
    # posts: opaque in the gaps between rails and panels
    gap = np.ones(cv.H, bool)
    gap[:ib] = gap[it + 1:] = False
    for a, b in rails + panels:
        gap[a:b + 1] = False
    posts = []
    if gap.sum() >= 2:
        colfrac = A[gap].mean(axis=0)
        post_max = max(1, int(0.45 * UNITS / res), int(0.04 * length))
        cand = [(a, b) for a, b in _groups(colfrac >= 0.85) if min_bar <= b - a + 1 <= post_max]
        spacing = max(1.0 * UNITS / res, 3)
        for a, b in sorted(cand, key=lambda g: g[0] - g[1]):  # widest first
            c = (a + b) / 2.0
            if all(abs(c - (q[0] + q[1]) / 2.0) >= spacing for q in posts):
                posts.append((a, b))
        if len(posts) > max(2, length * res / UNITS / 1.2):
            posts = []  # vertical wires of a mesh, not posts
    if not posts and not rails and not panels:
        return False
    fronts = pl.side_faces(1)
    backs = pl.side_faces(-1)
    side_faces = fronts or backs
    rects = []
    s_left, _ = cv.plane_xy(0, jl - 0.5)
    s_right, _ = cv.plane_xy(0, jr + 0.5)
    s_left, s_right = float(s_left), float(s_right)
    for a, b in rails:
        h = (b - a + 1) * res
        yc = cv.y0 + (a + b + 1) / 2.0 * res  # canvas y (sheared)
        half = h / 2.0
        p0 = (s_left, yc + shear * s_left)
        p1 = (s_right, yc + shear * s_right)
        if h <= 0.16 * UNITS:
            bar(out, pl, p0, p1, half, "round", side_faces)
        else:
            bar(out, pl, p0, p1, half, "box", side_faces, depth_half=min(max(0.15 * h, 0.02 * UNITS), 0.05 * UNITS))
        rects.append((s_left - res, s_right + res, yc - half, yc + half))
    for a, b in panels:
        h = (b - a + 1) * res
        yc = cv.y0 + (a + b + 1) / 2.0 * res
        half = h / 2.0
        p0 = (s_left, yc + shear * s_left)
        p1 = (s_right, yc + shear * s_right)
        bar(out, pl, p0, p1, half, "box", side_faces, depth_half=min(max(0.08 * h, 0.04 * UNITS), 0.15 * UNITS))
        rects.append((s_left - res, s_right + res, yc - half, yc + half))
    y_lo = cv.y0 + ib * res
    y_hi = cv.y0 + (it + 1) * res
    for a, b in posts:
        w = (b - a + 1) * res
        sc = cv.s0 + (a + b + 1) / 2.0 * res
        half = w / 2.0
        p0 = (sc, y_lo - 0.03 * UNITS + shear * sc)
        p1 = (sc, y_hi + shear * sc)
        if w <= 0.16 * UNITS:
            bar(out, pl, p0, p1, half, "round", side_faces, depth0=0.0)
        else:
            bar(out, pl, p0, p1, half, "box", side_faces, depth_half=min(half, 0.1 * UNITS))
        rects.append((sc - half, sc + half, y_lo - res, y_hi + res))
    # the rest (wire mesh, panels): alpha-tested, from both sides. Cut exactly at the bars (they
    # stay in the plane and cover their own texels): a margin would cut gaps across the mesh.
    rest = A.copy()
    for s0, s1, y0, y1 in rects:  # pixels whose centre lies in a rectangle
        i0, j0 = cv.pixel_of(s0, y0 + shear * s0)
        i1, j1 = cv.pixel_of(s1, y1 + shear * s1)
        rest[max(int(math.ceil(i0)), 0):max(int(math.floor(i1)) + 1, 0),
             max(int(math.ceil(j0)), 0):max(int(math.floor(j1)) + 1, 0)] = False
    if rest.sum() > max(6, 0.01 * A.sum()):
        for f in pl.faces:
            for q, u in clip_outside_rects([tuple(p) for p in f.p2], [tuple(x) for x in f.uv], rects, shear):
                # skip pieces without any opaque texel
                qs = np.array(q)
                i0, j0 = cv.pixel_of(qs[:, 0].min(), (qs[:, 1] - shear * qs[:, 0]).min() + shear * qs[:, 0].min())
                i1, j1 = cv.pixel_of(qs[:, 0].max(), (qs[:, 1] - shear * qs[:, 0]).max() + shear * qs[:, 0].max())
                sub = rest[max(int(math.floor(i0)), 0):max(int(math.ceil(i1)) + 1, 0),
                           max(int(math.floor(j0)), 0):max(int(math.ceil(j1)) + 1, 0)]
                if sub.size and not sub.any():
                    continue
                out.face_copy(pl, q, u, f.mat, 0.0)
                if not backs:
                    out.face_copy(pl, q, u, f.mat, 0.0, flip=True)
    return True


def build_fence(blocks, mats, seed=0):
    faces = object_faces(blocks, mats)
    if not any(f.pattern == P_ALPHA for f in faces):
        return None
    out = Out()
    done = False
    for pl in planes_of(faces):
        alpha = [f for f in pl.faces if f.pattern == P_ALPHA]
        other = [f for f in pl.faces if f.pattern != P_ALPHA]
        emit_original(out, other, mats)
        if not alpha:
            continue
        if pl.vertical() and fence_plane(out, pl, mats, alpha):
            done = True
        else:
            emit_original(out, alpha, mats)
    return out.polys if done else None


# ---------------------------------------------------------------------------------------------
# Hook for export_track.py

def _solid_part(planes):
    """A plane of opaque textured faces with no see-through face: the see-through faces belong to
    a solid structure (a building, a stand, a screen), which keeps its original faces."""
    return any(any(f.pattern == P_TEX for f in p.faces) and not any(f.pattern == P_ALPHA for f in p.faces)
               for p in planes)


def _has_floor(faces):
    """An opaque face looking up: the floor a strip of painted people stands on."""
    return any(f.pattern != P_ALPHA and f.vis[1] > 0.5 for f in faces)


def _crossed(faces, aplanes):
    """Crossed quads: every face see-through, in exactly two upright planes that cross within the
    middle of each other (from 30 % to 70 % of each plane's width), the object at most 0.6 times
    as wide as it is tall: the original's tall round things drawn as two crossed cards."""
    if len(aplanes) != 2 or not all(p.vertical() for p in aplanes) or any(f.pattern != P_ALPHA for f in faces):
        return False
    a, b = aplanes
    M = np.array([[a.N[0], a.N[2]], [b.N[0], b.N[2]]])
    if abs(np.linalg.det(M)) <= 1e-6:
        return False  # parallel planes
    x, z = np.linalg.solve(M, [a.d, b.d])
    axis = np.array([x, 0.0, z])
    for pl in (a, b):
        s = np.concatenate([f.p3 @ pl.U for f in pl.faces])
        at = (float(axis @ pl.U) - s.min()) / max(float(s.max() - s.min()), 1e-6)
        if not CROSS_MIDDLE[0] <= at <= CROSS_MIDDLE[1]:
            return False
    P3 = np.concatenate([f.p3 for f in faces])
    ext = P3.max(axis=0) - P3.min(axis=0)
    return math.hypot(ext[0], ext[2]) <= CROSS_SLENDER * ext[1]


def _green_share(mats, faces):
    """Share of the opaque texels of the see-through materials that are green (green above red
    and blue by more than 8 levels)."""
    tot = green = 0
    for m in {f.mat for f in faces if f.pattern == P_ALPHA}:
        t = Tex.get(mats, m)
        rgb = t.rgb[t.alpha].astype(np.int32)
        tot += len(rgb)
        green += int(((rgb[:, 1] > rgb[:, 0] + 8) & (rgb[:, 1] > rgb[:, 2] + 8)).sum())
    return green / tot if tot else 0.0


def _plate_back(pl):
    """The main plane's back carries a material its front does not: a board with its own back
    plate (the same test build_sign makes)."""
    fronts = {f.mat for f in pl.faces if f.side == 1 and f.textured()}
    return any(f.mat not in fronts for f in pl.faces if f.side == -1 and f.textured())


def _coverage_box(A):
    """The covered rows and columns of a mask, cropped to their bounding box (None if empty)."""
    rows = np.nonzero(A.any(axis=1))[0]
    cols = np.nonzero(A.any(axis=0))[0]
    if len(rows) < 2 or len(cols) < 2:
        return None
    return A[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


class _Panel:
    """The see-through faces of one plane, rasterised as fence_plane does (the front side, the
    slope of a fence following the ground sheared away): extents (metres), rails (bands of rows
    covered for 90 % of the panel's length), posts (bands of columns covered for 90 % of its
    height, no wider than fence_plane's posts) and whether posts close both ends."""

    def __init__(self, pl, mats):
        q = front_side(Plane(pl.N, pl.d, [f for f in pl.faces if f.pattern == P_ALPHA]), mats)
        self.vertical = q.vertical()
        cv = Canvas(q, mats, shear=_shear(q.faces), fine=1.0)
        B = _coverage_box(cv.mask)
        self.ok = B is not None
        if not self.ok:
            return
        H, W = B.shape
        res = cv.res
        self.length, self.height = W * res / UNITS, H * res / UNITS
        self.row = B.mean(axis=1)
        self.rails = _groups(self.row >= 0.9)
        post_max = max(1, int(0.45 * UNITS / res), int(0.04 * W))
        self.posts = [(a, b) for a, b in _groups(B.mean(axis=0) >= 0.9) if b - a + 1 <= post_max]
        end = max(1, int(round(0.03 * W)))
        self.closed = any(a <= end for a, b in self.posts) and any(b >= W - 1 - end for a, b in self.posts)
        # thin rails (each at most 30 % of the panel's height) with see-through rows between two of them
        thin = [(a, b) for a, b in self.rails if b - a + 1 <= 0.3 * H]
        self.open_between = any((self.row[b0 + 1:a1] < 0.5).any() for (a0, b0), (a1, b1) in zip(thin, thin[1:]))


def _fence(panels):
    """A fence, guard rail or railing: upright see-through panels at least three times as long
    (all together) as they are high, each with a rail along its whole length; one panel is closed
    by posts at both ends or shows rails with gaps between them; several panels (a fence turning
    or zigzagging) are low (FENCE_LOW) and show posts or such rails."""
    if not panels or not all(p.ok and p.vertical and p.rails for p in panels):
        return False
    height = max(p.height for p in panels)
    if sum(p.length for p in panels) < 3.0 * height:
        return False
    if len(panels) == 1:
        return panels[0].closed or panels[0].open_between
    return height <= FENCE_LOW and any(p.posts or p.open_between for p in panels)


def _on_supports(pl, mats):
    """A board standing on supports, in the main plane's coverage: legs as build_sign finds them
    (one to three, under at least 20 % of the height), or a board (rows covered for 60 % of the
    width, from the top down to between 20 % and 70 % of the height) over a mostly see-through
    part (at most 35 % covered) holding one to three supports (column bands at least half
    covered)."""
    cv = Canvas(pl, mats, fine=1.5)
    found = _board_legs(cv.mask, cv.res)
    if found is None:
        return False
    bottom, top, board_bottom, legs = found
    if board_bottom is not None and board_bottom - bottom >= 3 and 1 <= len(legs) <= 3 and \
            (board_bottom - bottom) / (top - bottom + 1) >= 0.2:
        return True
    B = _coverage_box(cv.mask)
    H = B.shape[0]
    solid = B.mean(axis=1) >= 0.6
    k = H
    for i in range(H - 1, -1, -1):  # from the top down; one see-through row is allowed
        if solid[i]:
            k = i
        elif i + 1 < H and not solid[i + 1]:
            break
    if not 0.2 <= k / H <= 0.7:
        return False
    below = B[:k]
    return below.mean() <= 0.35 and 1 <= len(_groups(below.mean(axis=0) >= 0.5)) <= 3


def crowd_strip(blocks, mats):
    """A see-through strip of painted people (_crowd_like) standing on a floor, in an object that
    is not part of a solid structure: the kind "crowd" (also asked by crowd3d.add_crowds)."""
    if len(blocks) != 1 or not any(mats.lookup(f.material, f.colour)[0] == P_ALPHA for f in blocks[0].faces):
        return False
    faces = object_faces(blocks, mats)
    return not _solid_part(planes_of(faces)) and _crowd_like(blocks[0], mats) and _has_floor(faces)


# The rules' own measures (design values of this project, not values of the game's files).
CROSS_MIDDLE = (0.3, 0.7)  # where crossed cards meet, as a share of each card's width
CROSS_SLENDER = 0.6        # crossed cards: width over height at most
CACTUS_GREEN = 0.2         # crossed cards with this share of green texels are a cactus
FENCE_LOW = 2.5            # m: a fence of several panels is no higher
CUTOUT_LARGE = 15.0        # m: a cut-out at least this long and high keeps its faces (see classify)


def classify(blocks, mats):
    """Kind of a see-through object, from its shape and texels; None keeps the original faces.

    In order: an object with an opaque textured plane that has no see-through face is part of a
    solid structure (None); a strip of painted people on a floor is a crowd; crossed cards are a
    cactus when green, a lamp post otherwise; a board with its own back plate is a sign; panels
    with rails are a fence; a board on supports is a sign; what is left is a cut-out (letters)
    when it is one upright plane, unless it is CUTOUT_LARGE or more both ways (a building front, a
    big hillside picture: a slab of 5 to 40 cm adds nothing at that size). Each builder still
    checks the geometry and returns None when the object does not fit."""
    if len(blocks) != 1:
        return None  # animated / multi-part objects (windmills, cranes) stay as they are
    if not any(mats.lookup(f.material, f.colour)[0] == P_ALPHA for f in blocks[0].faces):
        return None
    faces = object_faces(blocks, mats)
    planes = planes_of(faces)
    if _solid_part(planes):
        return None
    if _crowd_like(blocks[0], mats) and _has_floor(faces):
        return "crowd"
    aplanes = [p for p in planes if any(f.pattern == P_ALPHA for f in p.faces)]
    if _crossed(faces, aplanes):
        return "cactus" if _green_share(mats, faces) >= CACTUS_GREEN else "lamp"
    _, main, a_main, a_rest = _main_plane(object_faces(blocks, mats), mats)
    single = main.vertical() and a_rest <= 0.15 * a_main
    main = front_side(main, mats)
    if single and _plate_back(main):
        return "sign"
    panels = [_Panel(p, mats) for p in aplanes]
    if _fence(panels):
        return "fence"
    if single and _on_supports(main, mats):
        return "sign"
    if len(aplanes) != 1 or not aplanes[0].vertical() or not panels[0].ok:
        return None
    if min(panels[0].length, panels[0].height) >= CUTOUT_LARGE:
        return None
    return "letters"


def build(blocks, mats, kind, seed=0):
    rng_state = random.getstate()
    try:
        if kind == "sign":
            return build_sign(blocks, mats, seed) or build_letters(blocks, mats, seed)
        if kind == "letters":
            return build_letters(blocks, mats, seed)
        if kind == "fence":
            return build_fence(blocks, mats, seed)
        if kind == "cactus":
            return build_cactus(blocks, mats, seed)
        if kind == "lamp":
            return build_lamp(blocks, mats, seed)
        if kind == "crowd":
            return build_crowd(blocks, mats, seed)
    finally:
        random.setstate(rng_state)
    return None


# ---------------------------------------------------------------------------------------------
# Cacti: tubes along the medial axis of the silhouette

def thin(mask):
    """Zhang-Suen thinning (8-connected skeleton)."""
    img = mask.astype(np.uint8).copy()
    while True:
        changed = False
        for step in (0, 1):
            P = np.pad(img, 1)
            p2, p3, p4 = P[:-2, 1:-1], P[:-2, 2:], P[1:-1, 2:]
            p5, p6, p7 = P[2:, 2:], P[2:, 1:-1], P[2:, :-2]
            p8, p9 = P[1:-1, :-2], P[:-2, :-2]
            B = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
            seq = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            A = sum(((seq[k] == 0) & (seq[k + 1] == 1)).astype(np.uint8) for k in range(8))
            if step == 0:
                c = (p2 * p4 * p6 == 0) & (p4 * p6 * p8 == 0)
            else:
                c = (p2 * p4 * p8 == 0) & (p2 * p6 * p8 == 0)
            rem = (img == 1) & (B >= 2) & (B <= 6) & (A == 1) & c
            if rem.any():
                img[rem] = 0
                changed = True
        if not changed:
            return img.astype(bool)


_N8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def skeleton_branches(skel):
    """Polylines (lists of (i, j)) between end points and junctions of a skeleton."""
    H, W = skel.shape
    pts = set(zip(*np.nonzero(skel)))

    def nbrs(p):
        return [(p[0] + di, p[1] + dj) for di, dj in _N8 if (p[0] + di, p[1] + dj) in pts]

    nodes = {p for p in pts if len(nbrs(p)) != 2}
    if not nodes and pts:
        nodes = {min(pts)}
    seen_edges = set()
    branches = []
    for n in nodes:
        for q in nbrs(n):
            if (n, q) in seen_edges:
                continue
            path = [n, q]
            seen_edges.add((n, q))
            prev, cur = n, q
            while cur not in nodes:
                nxt = [r for r in nbrs(cur) if r != prev and (cur, r) not in seen_edges]
                if not nxt:
                    break
                # prefer 4-neighbours (avoid diagonal shortcuts around corners)
                nxt.sort(key=lambda r: abs(r[0] - cur[0]) + abs(r[1] - cur[1]))
                seen_edges.add((cur, nxt[0]))
                prev, cur = cur, nxt[0]
                path.append(cur)
            seen_edges.add((path[-1], path[-2]))
            branches.append(path)
    return branches, nodes


def _collapse_junctions(branches, nodes, ends, reach=2):
    """Junction pixels close to each other (thinning leaves small clusters of them) become one
    node; the short links inside a cluster are dropped."""
    rep = {}
    junc = {p for p in nodes if p not in ends}
    for p in sorted(junc):
        if p in rep:
            continue
        rep[p] = p
        stack = [p]
        while stack:
            q = stack.pop()
            for di in range(-reach, reach + 1):
                for dj in range(-reach, reach + 1):
                    r = (q[0] + di, q[1] + dj)
                    if r in junc and r not in rep:
                        rep[r] = p
                        stack.append(r)
    out = []
    for br in branches:
        a, b = rep.get(br[0], br[0]), rep.get(br[-1], br[-1])
        if a == b and br[0] in rep and br[-1] in rep and len(br) <= 2 * reach + 2:
            continue
        path = list(br)
        if path[0] != a:
            path = [a] + path
        if path[-1] != b:
            path = path + [b]
        out.append(path)
    return out


def _merge_chains(branches):
    """Joins pixel paths that meet at a node shared by exactly two of them."""
    brs = [list(b) for b in branches]
    while True:
        deg = {}
        for b in brs:
            for node in (b[0], b[-1]):
                deg[node] = deg.get(node, 0) + 1
        for node, d in deg.items():
            if d != 2:
                continue
            ids = [k for k, b in enumerate(brs) if b[0] == node or b[-1] == node]
            if len(ids) != 2:  # a loop closing on itself
                continue
            a, b = brs[ids[0]], brs[ids[1]]
            if a[-1] != node:
                a = a[::-1]
            if b[0] != node:
                b = b[::-1]
            brs = [x for k, x in enumerate(brs) if k not in ids] + [a + b[1:]]
            break
        else:
            return brs


def _smooth(vals, k=2):
    vals = np.asarray(vals, float)
    if len(vals) < 3:
        return vals
    out = vals.copy()
    for i in range(len(vals)):
        a, b = max(0, i - k), min(len(vals), i + k + 1)
        out[i] = vals[a:b].mean(axis=0)
    out[0], out[-1] = vals[0], vals[-1]
    return out


def build_cactus(blocks, mats, seed=0):
    faces = object_faces(blocks, mats)
    if not faces or not all(f.pattern == P_ALPHA for f in faces):
        return None
    planes = [front_side(p, mats) for p in planes_of(faces) if p.vertical()]
    if not planes:
        return None
    pl = max(planes, key=lambda p: sum(abs(polygon_area(f.p2)) for f in p.faces))
    cv = Canvas(pl, mats, fine=1.5)
    A = cv.mask
    if A.sum() < 20:
        return None
    # close single-pixel notches so the skeleton has no spurs
    A = erode(dilate(A, 1), 1) & dilate(A, 1)
    dist = distance(A)
    skel = thin(A)
    branches, nodes = skeleton_branches(skel)
    res = cv.res
    out = Out()
    fronts = pl.side_faces(1) or pl.side_faces(-1)
    rng = random.Random(seed)
    # prune spurs: short branches ending in an end point
    ends = {p for p in nodes if sum(1 for di, dj in _N8 if skel[min(max(p[0] + di, 0), cv.H - 1), min(max(p[1] + dj, 0), cv.W - 1)]) <= 1}
    branches = _collapse_junctions(branches, nodes, ends)
    kept = []
    for br in branches:
        r_here = max(dist[br[0]], dist[br[-1]])
        terminal = br[0] in ends or br[-1] in ends
        if terminal and len(br) < 1.6 * r_here and len(branches) > 1:
            continue
        kept.append(br)
    # without the spurs most junction pixels join just two branches: one path through them (no
    # short tubes buried in the trunk, every arm starts on the axis inside its parent)
    kept = _merge_chains(kept)
    tris_before = 0
    for br in kept:
        P = np.array(br, float)
        R = np.array([max(dist[p] - 0.35, 0.8) for p in br], float)
        P = _smooth(P, 2)
        R = _smooth(R, 3)
        # extend free ends by their radius (thinning stops short of the rounded tips)
        for end in (0, -1):
            p = br[end]
            if p in ends and len(P) >= 3:
                d = P[end] - P[3 if end == 0 else -4]
                d /= np.linalg.norm(d) or 1.0
                ext = P[end] + d * R[end] * 0.75
                if end == 0:
                    P = np.vstack([ext, P])
                    R = np.r_[R[0] * 0.75, R]
                else:
                    P = np.vstack([P, ext])
                    R = np.r_[R, R[-1] * 0.75]
        seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        if seg[-1] < 1.0:
            continue
        # keep the points where the axis bends or the radius changes, at most ~1.2 m apart
        q = _dp([(float(a), float(b), float(c) * 1.5) for (a, b), c in zip(P, R)], 0.6)
        keep = [int(np.argmin(np.sum((P - np.array(p[:2])) ** 2, axis=1))) for p in q]
        keep = sorted(set(keep + [0, len(P) - 1]))
        step = max(2, int(1.2 * UNITS / res))
        idx = []
        for a, b in zip(keep, keep[1:]):
            n_sub = max(1, int(math.ceil((seg[b] - seg[a]) / step)))
            idx += [a + (b - a) * t // n_sub for t in range(n_sub)]
        idx.append(len(P) - 1)
        Pi, Ri = P[idx], R[idx] * res
        path = [tuple(map(float, cv.plane_xy(i, j))) for i, j in Pi]
        # one face per segment (the one under the axis)
        segf = []
        for k in range(len(path) - 1):
            m = ((path[k][0] + path[k + 1][0]) / 2, (path[k][1] + path[k + 1][1]) / 2)
            segf.append(segment_face(fronts, m[0], m[1]))
        if any(f is None for f in segf):
            continue

        def uv_of(k, s, y, segf=segf):
            # texels from the nearest covered point: ring vertices at concave corners (where
            # arms meet the trunk) would otherwise sample holes (palette colour 0, black)
            s, y = snap_covered(cv, s, y)
            return tuple(segf[k].uv_at(s, y)[0])

        def mat_of(k, segf=segf):
            return opaque_mat(segf[k].mat)

        free_end = br[-1] in ends
        tube(out, pl, path, list(Ri), uv_of, sides=7, shade_of=lambda a: tube_shade(a) * (0.97 + 0.03 * rng.random()),
             mat_of=mat_of, caps=(br[0] in ends and Pi[0][0] > Pi[-1][0], free_end))
    return out.polys if out.polys else None


# ---------------------------------------------------------------------------------------------
# Lamp posts and other crossed-quad columns: lathe of the silhouette

def build_lamp(blocks, mats, seed=0):
    faces = object_faces(blocks, mats)
    if not faces or not all(f.pattern == P_ALPHA for f in faces):
        return None
    planes = [front_side(p, mats) for p in planes_of(faces) if p.vertical()]
    if len(planes) < 2:
        return None
    pl = max(planes, key=lambda p: sum(abs(polygon_area(f.p2)) for f in p.faces))
    cv = Canvas(pl, mats, fine=1.5)
    A = cv.mask
    rows = np.nonzero(A.any(axis=1))[0]
    if len(rows) < 4:
        return None
    res = cv.res
    sc, _ = cv.plane_xy(0, 0)
    # axis: the plane's s = 0 (where the crossed quads meet) if covered, else the median centre
    i_mid = [i for i in rows]
    centre_j = float(np.median([np.nonzero(A[i])[0].mean() for i in i_mid]))
    j0 = (0.0 - cv.s0) / res - 0.5
    if 0 <= j0 < cv.W and A[:, int(round(j0))].mean() > 0.5 * len(rows) / cv.H:
        centre_j = j0
    s_axis = float(cv.plane_xy(0, centre_j)[0])
    radius = []
    for i in range(int(rows[0]), int(rows[-1]) + 1):
        J = np.nonzero(A[i])[0]
        if len(J) == 0:
            radius.append(0.0)
            continue
        # the run around the axis (other runs are detached ornaments)
        runs = _runs(A[i])
        best = min(runs, key=lambda r: 0 if r[0] - 1 <= centre_j <= r[1] + 1 else min(abs(r[0] - centre_j), abs(r[1] - centre_j)))
        radius.append(max(abs(best[0] - 0.5 - centre_j), abs(best[1] + 0.5 - centre_j)) * res)
    radius = np.array(radius)
    # rings where the radius changes
    keep = [0]
    for k in range(1, len(radius) - 1):
        if abs(radius[k] - radius[keep[-1]]) > 0.6 * res or abs(radius[k + 1] - radius[k]) > 0.6 * res:
            keep.append(k)
    keep.append(len(radius) - 1)
    keep = sorted(set(keep))
    fronts = pl.side_faces(1) or pl.side_faces(-1)
    out = Out()
    path = []
    radii = []
    for k in keep:
        i = int(rows[0]) + k
        y = float(cv.plane_xy(i, centre_j)[1])
        if k == 0:
            y -= 0.5 * res
        if k == len(radius) - 1:
            y += 0.5 * res
        path.append((s_axis, y))
        radii.append(max(float(radius[k]), 0.25 * res))
    segf = []
    for k in range(len(path) - 1):
        m = ((path[k][0] + path[k + 1][0]) / 2, (path[k][1] + path[k + 1][1]) / 2)
        segf.append(segment_face(fronts, m[0], m[1]))
    if any(f is None for f in segf):
        return None

    def uv_of(k, s, y):
        # clamp into the silhouette row so the rim texels are not holes
        return tuple(segf[k].uv_at(min(max(s, s_axis - radii[k] * 0.9), s_axis + radii[k] * 0.9), y)[0])

    tube(out, pl, path, radii, uv_of, sides=8, shade_of=tube_shade, mat_of=lambda k: opaque_mat(segf[k].mat),
         caps=(False, True))
    return out.polys


# ---------------------------------------------------------------------------------------------
# Grandstand crowds: the strip's floor here, the spectators in tools/crowd3d.py

def _crowd_like(block, mats):
    faces = [Face(block, f, mats) for f in block.faces]
    alpha = [f for f in faces if f.pattern == P_ALPHA]
    if not alpha or len(alpha) == len(faces):
        return False
    if any(abs(f.vis[1]) > 0.2 for f in alpha):
        return False
    h = (max(f.p3[:, 1].max() for f in alpha) - min(f.p3[:, 1].min() for f in alpha)) / UNITS
    if not 0.5 <= h <= 1.8:
        return False
    t = Tex.get(mats, alpha[0].mat)
    # a wide strip of colourful figures (strongly coloured; railings and frames are nearly grey)
    return t.chroma() > 30 and t.w >= 2.5 * t.h


def _people(tex):
    """Per spectator of a crowd strip texture (rows grow downwards): column range, head centre,
    head rows and torso rows. Heads are the highest points of the top silhouette, about one
    every 0.45 strip heights; uniform slots when the silhouette does not show them."""
    A = tex.alpha
    h, w = A.shape
    top = np.array([np.nonzero(A[:, j])[0].min() if A[:, j].any() else h for j in range(w)], float)
    sm = _smooth(top, 1)
    n_guess = max(1, int(round(w / (0.45 * h))))
    win = max(2, int(0.3 * w / n_guess))
    peaks = []
    for j in range(w):
        lo, hi = max(0, j - win), min(w, j + win + 1)
        if sm[j] <= sm[lo:hi].min() + 1e-6 and sm[j] < h:
            if peaks and j - peaks[-1] <= win:
                if sm[j] < sm[peaks[-1]]:
                    peaks[-1] = j
                continue
            peaks.append(j)
    if not 0.6 * n_guess <= len(peaks) <= 1.5 * n_guess:
        peaks = [int((k + 0.5) * w / n_guess) for k in range(n_guess)]
    bounds = [0] + [int(round((a + b) / 2.0)) for a, b in zip(peaks, peaks[1:])] + [w]
    out = []
    for k, c in enumerate(peaks):
        a, b = bounds[k], bounds[k + 1]
        t = int(top[c]) if top[c] < h else 0
        head_h = max(3, int(round(0.36 * h)))
        out.append({"cols": (a, b), "centre": c, "head": (t, min(t + head_h, h - 1)),
                    "torso": (min(t + head_h + 1, h - 1), h - 1)})
    return out


def build_crowd(blocks, mats, seed=0):
    """A strip of painted spectators: only its other faces (the floor) stay; the people are
    3D figures added by add_crowds() (tools/crowd3d.py) for every placement."""
    faces = object_faces(blocks, mats)
    alpha = [f for f in faces if f.pattern == P_ALPHA]
    other = [f for f in faces if f.pattern != P_ALPHA]
    if not alpha:
        return None
    out = Out()
    emit_original(out, other, mats)
    return out.polys


COLD_TRACKS = ("MAP2",)  # the alpine track: more beanies, scarves, long sleeves


def add_crowds(objects, inst, mats, out_v, out_i, spl_path=None, track=None):
    """Exporter hook (tools/export_track.py): 3D spectators on every stand (tools/crowd3d.py),
    appended to the track part; the crowd carpets' faces already emitted become the dark stand
    surface under the new terraces. Returns a one-line summary."""
    import crowd3d
    start = len(out_i)
    st = crowd3d.add_crowds(objects, inst, mats, out_v, out_i, spl_path=spl_path, strip=crowd_strip,
                            cold=(track or "").upper() in COLD_TRACKS)
    dark = crowd3d.darken_carpets(out_v, 0, st["carpet_mats"])
    return "%d figures (LOD %s) on %d strips + %d terraces, %d triangles (+%d terraces), %d carpet vertices "            "darkened%s" % (st["figures"], "/".join(map(str, st["by_lod"])), st["strips"], st["terraces"],
                          st["figure_tris"], st["flat_tris"], dark,
                          ", %d offsets out of range" % st["bad"] if st["bad"] else "")         if (len(out_i) - start) or dark else "no stands"


# ---------------------------------------------------------------------------------------------
# Tunnel light fixtures: 3D housings with lit diffusers over the lamps painted on the ceilings and
# upper walls of tunnel pieces. Unlike the kinds above they are ADDED to the pieces (the road,
# walls and roof keep the exporter's usual path: seams, depth layers, skirts); each housing
# covers its painted lamp completely, so no lamp shows twice. export_track.py calls
# add_fixtures(); the light list goes to <track>_lights.bin next to the .scrm (see write_lights).
# A tunnel piece is found by where its lamps are (tunnel_pieces): under a roof, over the road.

# Diffusers of lit lamps use the content-pack pattern (integration's src/ContentPack.*): no
# texture (texBase 0xFFFFFFFF), texSize bit 1 = unlit, drawn at their vertex colour whatever the
# time of day: the emissive marking integration's Scene.hlsl already has. Engines without
# pattern 7 draw the vertex colour like a flat face.
P_PACK = 7
PACK_UNLIT = 2
NO_TEXTURE = 0xFFFFFFFF
FIX_LIFT = 0.003 * UNITS      # housing top this far off the surface (flush, no z-fighting)
FIX_MARGIN = 0.01 * UNITS     # housing footprint beyond the painted lamp, per side
WALL_STANDOFF = 0.04 * UNITS  # wall lamps sit on two brackets in front of a back plate


ROOF_PROBE = 0.5 * UNITS   # the probe point stands this far off the lamp's surface
ROOF_REACH = 8.0 * UNITS   # a roof at most this high above the probe point
ROAD_REACH = 12.0 * UNITS  # the road at most this far below it
_ROOF_CELL = 8.0 * UNITS   # grid of the placed faces, for the vertical rays


def _placed_triangles(objects, inst):
    """Triangles of every placed face, world units: (a, b, c, normal y by the winding (the side
    the faces are seen from), on the road (MMP list 0)), bucketed on a grid of _ROOF_CELL."""
    import scrtrack
    grid = {}
    for i in inst:
        if i.obj >= len(objects) or not objects[i.obj].lods[0]:
            continue
        for b in objects[i.obj].lods[0]:
            bp = np.array(b.position, float)
            for f in b.faces:
                pts = [np.array(scrtrack.transform(tuple(np.array(b.vertices[j], float) + bp), i)) for j in f.indices]
                g = np.zeros(3)
                for t in range(1, len(pts) - 1):
                    g += np.cross(pts[t] - pts[0], pts[t + 1] - pts[0])
                ln = np.linalg.norm(g)
                if ln < 1e-6:
                    continue
                for t in range(1, len(pts) - 1):
                    tri = (pts[0], pts[t], pts[t + 1], float(g[1] / ln), i.raw[1] == 1)
                    xs = [p[0] for p in tri[:3]]
                    zs = [p[2] for p in tri[:3]]
                    for gx in range(int(math.floor(min(xs) / _ROOF_CELL)), int(math.floor(max(xs) / _ROOF_CELL)) + 1):
                        for gz in range(int(math.floor(min(zs) / _ROOF_CELL)), int(math.floor(max(zs) / _ROOF_CELL)) + 1):
                            grid.setdefault((gx, gz), []).append(tri)
    return grid


def _faces_over(grid, x, z):
    """(height, normal y, on the road) of every placed face over or under the point (x, z)."""
    out = []
    for a, b, c, ny, road in grid.get((int(math.floor(x / _ROOF_CELL)), int(math.floor(z / _ROOF_CELL))), ()):
        det = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
        if abs(det) < 1e-9:
            continue
        l0 = ((b[2] - c[2]) * (x - c[0]) + (c[0] - b[0]) * (z - c[2])) / det
        l1 = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (z - c[2])) / det
        l2 = 1 - l0 - l1
        if min(l0, l1, l2) >= -1e-6:
            out.append((l0 * a[1] + l1 * b[1] + l2 * c[1], ny, road))
    return out


def tunnel_pieces(objects, inst, mats):
    """Objects whose painted lamps are lit as tunnel lamps: {object: lamp_spots}. A tunnel piece
    is one solid block (every face opaque and textured) whose every painted lamp, in every
    placement, is under a roof over the road: straight above a point ROOF_PROBE off the lamp's
    surface there is a downward-facing face of a placed object within ROOF_REACH, and straight
    below it a face of the road (MMP list 0) within ROAD_REACH. Ceilings of tunnels and galleries
    carry their own roof; their walls stand under one."""
    import scrtrack
    grid = None
    out = {}
    placements = {}
    for i in inst:
        if i.obj < len(objects) and objects[i.obj].lods[0]:
            placements.setdefault(i.obj, []).append(i)
    for o, where in placements.items():
        blocks = objects[o].lods[0]
        if len(blocks) != 1 or not blocks[0].uvs:
            continue
        if not all((mats.lookup(f.material, f.colour)[0] & 0xFF) == P_TEX for f in blocks[0].faces):
            continue
        spots = lamp_spots(blocks, mats)
        if not spots:
            continue
        if grid is None:
            grid = _placed_triangles(objects, inst)
        covered = True
        for i in where:
            for s in spots:
                w = scrtrack.transform(tuple(s.C + s.N * ROOF_PROBE), i)
                hs = _faces_over(grid, w[0], w[2])
                if not any(ny < -0.5 and 0 < h - w[1] <= ROOF_REACH for h, ny, road in hs) or                         not any(road and ny > 0.5 and 0 <= w[1] - h <= ROAD_REACH for h, ny, road in hs):
                    covered = False
                    break
            if not covered:
                break
        if covered:
            out[o] = spots
    return out


def _luma(rgb):
    return rgb[..., :3].astype(np.float64) @ np.array([0.299, 0.587, 0.114]) / 255.0


def _local_median(L, r=7):
    p = np.pad(L, r, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(p, (2 * r + 1, 2 * r + 1))
    return np.median(win.reshape(L.shape[0], L.shape[1], -1), axis=2)


class Mark:
    """A painted lamp: footprint rect (texels, inclusive) the housing covers, lens rect, colours."""

    def __init__(self, rect, lens, lit, round_, lens_rgb, body_rgb):
        self.rect, self.lens, self.lit, self.round = rect, lens, lit, round_
        self.lens_rgb, self.body_rgb = lens_rgb, body_rgb


def _ring_rgb(tex, x0, x1, y0, y1):
    """Mean colour of the texels just outside a rect (the painted frame / slot around a lamp)."""
    m = np.zeros((tex.h, tex.w), bool)
    m[max(y0 - 1, 0):y1 + 2, max(x0 - 1, 0):x1 + 2] = True
    m[y0:y1 + 1, x0:x1 + 1] = False
    rgb = tex.rgb[m] if m.any() else tex.rgb.reshape(-1, 3)
    return rgb.astype(np.float64).mean(axis=0)


def lamp_marks(tex):
    """Lamps painted on a texture. Lit: near-white cores (luminance >= 0.88, not strongly
    coloured, at least 2 texels thick: thin chrome highlights are not lamps), grown into their
    glow; round when about as wide as long. A texture without lit lamps is searched for unlit
    fixtures: a closed bright frame around a darker diffuser."""
    if hasattr(tex, "_marks"):
        return tex._marks
    rgb = tex.rgb.astype(np.float64)
    L = _luma(tex.rgb)
    C = L - _local_median(L)
    chroma = (rgb.max(axis=2) - rgb.min(axis=2)) / 255.0
    core = (L >= 0.88) & (chroma <= 0.45)
    glow = (C > 0.1) | (L >= 0.6)
    typical = float(np.median(L))
    lab, n = components(core)
    marks = []
    for k in range(1, n + 1):
        c = lab == k
        ys, xs = np.nonzero(c)
        w, h = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
        if c.sum() < 12 or min(w, h) < 2 or c.sum() < 0.45 * w * h:
            continue
        # A lamp is much brighter than its texture (white facades and snow are not lamps).
        if L[c].mean() < 0.93 or L[c].mean() - typical < 0.4:
            continue
        region = c.copy()
        for _ in range(3):
            region |= dilate(region) & glow
        ry, rx = np.nonzero(region)
        x0, x1, y0, y1 = int(rx.min()), int(rx.max()), int(ry.min()), int(ry.max())
        # Whole inside the texture (bright patches cut by its border are pieces of something
        # else) and small against it.
        if x0 < 1 or y0 < 1 or x1 > tex.w - 2 or y1 > tex.h - 2 or                 (x1 - x0 + 1) * (y1 - y0 + 1) > 0.3 * tex.w * tex.h:
            continue
        round_ = max(w, h) < 1.5 * min(w, h) and c.sum() < 0.85 * w * h
        if round_:
            # The dark ring around a round lamp belongs to the fixture (bezel): grown side by side,
            # then made even around the disc.
            for _ in range(3):
                grown = False
                for side in range(4):
                    a = [x0, x1, y0, y1]
                    a[side] += -1 if side in (0, 2) else 1
                    if a[0] < 0 or a[2] < 0 or a[1] >= tex.w or a[3] >= tex.h:
                        continue
                    strip = L[a[2]:a[3] + 1, a[0]:a[1] + 1]
                    edge = strip[:, :1] if side == 0 else strip[:, -1:] if side == 1 else \
                        strip[:1, :] if side == 2 else strip[-1:, :]
                    if edge.mean() < 0.35:
                        x0, x1, y0, y1 = a
                        grown = True
                if not grown:
                    break
            cx0, cx1, cy0, cy1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
            ring = max(1, int(np.median([cx0 - x0, x1 - cx1, cy0 - y0, y1 - cy1])))
            x0, x1, y0, y1 = max(cx0 - ring, 0), min(cx1 + ring, tex.w - 1), max(cy0 - ring, 0), min(cy1 + ring, tex.h - 1)
        marks.append(Mark((x0, x1, y0, y1), (int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())), True,
                          round_, rgb[c].mean(axis=0), _ring_rgb(tex, x0, x1, y0, y1)))
        marks[-1].area = int(c.sum())
    # Pieces of white panels between round lamps, glints: much smaller than the texture's lamps.
    big = max((m.area for m in marks), default=0)
    marks = [m for m in marks if m.area >= 0.6 * big]
    if not marks:
        frame = C > 0.08
        frame = erode(dilate(frame), 1) | frame
        lab, n = components(frame)
        for k in range(1, n + 1):
            c = lab == k
            ys, xs = np.nonzero(c)
            x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
            w, h = x1 - x0 + 1, y1 - y0 + 1
            if min(w, h) < 5 or max(w, h) < 12 or max(w, h) > 0.8 * max(tex.w, tex.h):
                continue
            sides = [c[y0:y1 + 1, x0:x0 + 2].any(axis=1).mean(), c[y0:y1 + 1, x1 - 1:x1 + 1].any(axis=1).mean(),
                     c[y0:y0 + 2, x0:x1 + 1].any(axis=0).mean(), c[y1 - 1:y1 + 1, x0:x1 + 1].any(axis=0).mean()]
            inner = L[y0 + 2:y1 - 1, x0 + 2:x1 - 1]
            if min(sides) < 0.7 or inner.size == 0 or inner.mean() > L[c].mean() - 0.1:
                continue
            lens = (x0 + 2, x1 - 2, y0 + 2, y1 - 2)
            marks.append(Mark((x0, x1, y0, y1), lens, False, False,
                              rgb[lens[2]:lens[3] + 1, lens[0]:lens[1] + 1].reshape(-1, 3).mean(axis=0),
                              rgb[c].mean(axis=0) * 0.8))
    tex._marks = marks
    return marks


class Spot:
    """A painted lamp located on a face: centre C on the surface, unit axes A (long side), B, N
    (visible side), half extents ha, hb and the lens interval [la0, la1] x [lb0, lb1] (units)."""

    def __init__(self, mark, C, A, B, N, ha, hb, lens, cover):
        self.mark, self.C, self.A, self.B, self.N = mark, C, A, B, N
        self.ha, self.hb, self.lens, self.cover = ha, hb, lens, cover
        self.wall = abs(N[1]) <= 0.5


def _fan_maps(p3, uv):
    """Per fan triangle of a face: its uv corners and the exact affine map [u v 1] -> xyz."""
    out = []
    for t in range(1, len(p3) - 1):
        k = [0, t, t + 1]
        M = np.c_[uv[k], np.ones(3)]
        if abs(np.linalg.det(M)) < 1e-6:
            continue
        out.append((uv[k], np.linalg.solve(M, p3[k])))
    return out


def _in_tri(U, q, eps=1e-3):
    v0, v1, v2 = U[2] - U[0], U[1] - U[0], np.asarray(q, float) - U[0]
    d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
    den = d00 * d11 - d01 * d01
    if abs(den) < 1e-12:
        return False
    a = (d11 * d20 - d01 * d21) / den
    b = (d00 * d21 - d01 * d20) / den
    return a >= -eps and b >= -eps and a + b <= 1 + eps


def _uv_cover(maps, x0, x1, y0, y1, su, sv):
    """Fraction of a texel rect inside the face's uv polygon (5 x 5 samples)."""
    us = (x0 + (np.arange(5) + 0.5) / 5 * (x1 - x0 + 1)) * su
    vs = (y0 + (np.arange(5) + 0.5) / 5 * (y1 - y0 + 1)) * sv
    inside = [any(_in_tri(U, (u, v)) for U, _ in maps) for u in us for v in vs]
    return float(np.mean(inside))


def _lens_samples(maps, mk, su, sv, n=5):
    """Fan triangle holding each of n x n samples of a lamp's lens rect (None: off the face)."""
    x0, x1, y0, y1 = mk.lens
    out = []
    for u in (x0 + (np.arange(n) + 0.5) / n * (x1 - x0 + 1)) * su:
        for v in (y0 + (np.arange(n) + 0.5) / n * (y1 - y0 + 1)) * sv:
            out.append(next((k for k, (U, _) in enumerate(maps) if _in_tri(U, (u, v))), None))
    return out


def lamp_spots(blocks, mats):
    """Every painted lamp of an object's faces (ceilings and walls; floors never), placed in
    object units. A lamp belongs to the face whose uv polygon holds its centre; a lamp whose
    centre falls in no face (a hole in a portal's crown) to the face holding most of its lens,
    once (lamps continuing over several faces of one surface map to the same place)."""
    spots, partial = [], []
    for b in blocks:
        if not b.uvs:
            continue
        V = np.array(b.vertices, float) + np.array(b.position, float)
        UV = np.array([u[:2] for u in b.uvs], float)
        for f in b.faces:
            mat = mats.lookup(f.material, f.colour)
            if (mat[0] & 0xFF) not in (P_TEX, P_ALPHA) or not mat[3]:
                continue
            tex = Tex.get(mats, mat)
            marks = lamp_marks(tex)
            if not marks:
                continue
            p3, uv = V[f.indices], UV[f.indices]
            N = np.cross(p3[1] - p3[0], p3[2] - p3[0])
            if np.linalg.norm(N) < 1e-6:
                continue
            N /= np.linalg.norm(N)
            if N[1] > 0.5:
                continue
            maps = _fan_maps(p3, uv)
            su, sv = 256.0 / tex.w, 256.0 / tex.h
            for mk in marks:
                x0, x1, y0, y1 = mk.rect
                cu, cv = (x0 + x1 + 1) / 2 * su, (y0 + y1 + 1) / 2 * sv
                A3 = next((A for U, A in maps if _in_tri(U, (cu, cv))), None)
                if A3 is not None:
                    spots.append(_spot(mk, A3, N, su, sv, _uv_cover(maps, x0, x1, y0, y1, su, sv)))
                    continue
                hits = [k for k in _lens_samples(maps, mk, su, sv) if k is not None]
                if len(hits) >= 0.2 * 25:
                    k = max(set(hits), key=hits.count)
                    partial.append((len(hits), _spot(mk, maps[k][1], N, su, sv, len(hits) / 25.0)))
    out, taken = [], []
    for s in spots + [s for _, s in sorted(partial, key=lambda x: -x[0])]:
        if any(t.mark is s.mark and np.linalg.norm(s.C - t.C) < max(0.25 * min(s.ha, s.hb), 0.02 * UNITS)
               for t in taken):
            continue
        taken.append(s)
        if any(s is p for _, p in partial):
            s = _trim_to_surface(blocks, s)
            if s is None:
                continue
        out.append(s)
    return out


def _trim_to_surface(blocks, s, min_half=0.15 * UNITS):
    """A lamp cut by the edge of its surface (a portal): the fixture covers only the part over
    the object's faces, its end flush with the edge; None when too little is left."""
    tris = _surface_planes(blocks, s, reach=0.0)

    def run(samples, inside):
        best, cur = None, None
        for k, ok in enumerate(inside):
            if ok:
                cur = (cur[0], k) if cur else (k, k)
                if best is None or cur[1] - cur[0] > best[1] - best[0]:
                    best = cur
            else:
                cur = None
        return None if best is None else (samples[best[0]], samples[best[1]])

    def on(a, b):
        return any(_poly_contains(ab, a, b) for _, _, _, ab in tris)

    sa = np.linspace(-s.ha, s.ha, 81)
    ra = run(sa, [on(a, 0.0) for a in sa])
    if ra is None:
        return None
    sb = np.linspace(-s.hb, s.hb, 41)
    rb = run(sb, [on((ra[0] + ra[1]) / 2, b) for b in sb])
    if rb is None:
        return None
    ha, hb = (ra[1] - ra[0]) / 2, (rb[1] - rb[0]) / 2
    if ha < min_half or hb < 0.5 * s.hb:
        return None
    ca, cb = (ra[0] + ra[1]) / 2, (rb[0] + rb[1]) / 2
    la0, la1, lb0, lb1 = s.lens
    lens = (max(la0, ra[0]) - ca, min(la1, ra[1]) - ca, max(lb0, rb[0]) - cb, min(lb1, rb[1]) - cb)
    return Spot(s.mark, s.C + s.A * ca + s.B * cb, s.A, s.B, s.N, ha, hb, lens, s.cover)


def _spot(mk, A3, N, su, sv, cover):
    """A lamp placed through a face's affine uv -> xyz map A3."""

    def at(u, v):
        return np.array([u, v, 1.0]) @ A3

    x0, x1, y0, y1 = mk.rect
    q00, q10, q01 = at(x0 * su, y0 * sv), at((x1 + 1) * su, y0 * sv), at(x0 * su, (y1 + 1) * sv)
    eu, ev = q10 - q00, q01 - q00
    C = q00 + (eu + ev) / 2
    A = eu if np.linalg.norm(eu) >= np.linalg.norm(ev) else ev
    B = np.cross(N, A)
    B /= np.linalg.norm(B)
    A = np.cross(B, N)
    ha = (abs(eu @ A) + abs(ev @ A)) / 2 + FIX_MARGIN
    hb = (abs(eu @ B) + abs(ev @ B)) / 2 + FIX_MARGIN
    lx0, lx1, ly0, ly1 = mk.lens
    Lc = [at(u * su, v * sv) - C for u in (lx0, lx1 + 1) for v in (ly0, ly1 + 1)]
    la = [p @ A for p in Lc]
    lb = [p @ B for p in Lc]
    return Spot(mk, C, A, B, N, ha, hb, (min(la), max(la), min(lb), max(lb)), cover)


def _rgba(rgb, k=1.0):
    r, g, b = (int(max(0, min(255, round(c * k)))) for c in rgb)
    return r | (g << 8) | (b << 16) | (255 << 24)


def _fx_add(polys, pts, outward, pattern, rgb, k=1.0, base=0, size=0):
    """One convex polygon wound with its visible side towards outward (engine convention:
    cross(p1 - p0, p2 - p0) = visible side), colour rgb x k baked in (no lighting in the
    original look)."""
    pts = [np.asarray(p, float) for p in pts]
    g = np.cross(pts[1] - pts[0], pts[2] - pts[0])
    if np.dot(g, outward) < 0:
        pts = pts[::-1]
    polys.append(([tuple(map(float, p)) for p in pts], [(0.0, 0.0)] * len(pts), (pattern, _rgba(rgb, k), base, size)))


def _box_sides(polys, L, a0, a1, b0, b1, n0, n1, rgb, k, A, B):
    """The four sides of a box in the local frame (no top or bottom)."""
    _fx_add(polys, [L(a0, b0, n0), L(a1, b0, n0), L(a1, b0, n1), L(a0, b0, n1)], -B, P_FLAT, rgb, k)
    _fx_add(polys, [L(a0, b1, n0), L(a1, b1, n0), L(a1, b1, n1), L(a0, b1, n1)], B, P_FLAT, rgb, k)
    _fx_add(polys, [L(a0, b0, n0), L(a0, b1, n0), L(a0, b1, n1), L(a0, b0, n1)], -A, P_FLAT, rgb, k)
    _fx_add(polys, [L(a1, b0, n0), L(a1, b1, n0), L(a1, b1, n1), L(a1, b0, n1)], A, P_FLAT, rgb, k)


def fixture_geometry(spot):
    """Housing, diffuser (and for wall lamps back plate and brackets) of one lamp, plus its light,
    in the lamp's local frame: (a, b, n) along A, B and N, origin on the surface at the lamp's
    centre. Strip lamps: a long box with chamfered lower edges, a bezel and a lens standing
    proud of it; round lamps: an octagonal can with a bezel ring and a round lens."""
    mk = spot.mark
    A, B, N = np.eye(3)
    polys = []

    def L(a, b, n):
        return np.array([a, b, n], float)

    body = 0.5 * np.asarray(mk.body_rgb, float) + 0.5 * np.array([110.0, 110.0, 112.0])
    lens_pat, lens_base, lens_size = (P_PACK, NO_TEXTURE, PACK_UNLIT) if mk.lit else (P_FLAT, 0, 0)
    ha, hb = spot.ha, spot.hb
    n0 = FIX_LIFT
    if spot.wall:
        # back plate on the wall (covers the painted lamp), housing on two brackets in front of it
        pt = 0.006 * UNITS
        _fx_add(polys, [L(-ha, -hb, n0 + pt), L(ha, -hb, n0 + pt), L(ha, hb, n0 + pt), L(-ha, hb, n0 + pt)], N,
                P_FLAT, body, 0.9)
        _box_sides(polys, L, -ha, ha, -hb, hb, n0, n0 + pt, body, 0.7, A, B)
        n0 += pt + WALL_STANDOFF
        bw = min(0.015 * UNITS, 0.3 * hb)
        for s in (-0.6, 0.6):
            _box_sides(polys, L, s * ha - bw, s * ha + bw, -bw, bw, n0 - WALL_STANDOFF, n0, body, 0.55, A, B)
        ha, hb = ha - 0.01 * UNITS, hb * 0.85
    la0, la1, lb0, lb1 = spot.lens
    if mk.round:
        r = max(ha, hb)
        d = float(np.clip(0.3 * 2 * r, 0.04 * UNITS, 0.10 * UNITS))
        rl = min(max(la1 - la0, lb1 - lb0) / 2, r - max(0.008 * UNITS, 0.15 * r))
        t = float(np.clip(0.15 * d, 0.006 * UNITS, 0.015 * UNITS))
        ang = [(j + 0.5) * math.pi / 4 for j in range(8)]
        sec = 1.0 / math.cos(math.pi / 8)  # octagon around the circle of radius rad

        def ring(rad, n):
            return [L(rad * sec * math.cos(q), rad * sec * math.sin(q), n) for q in ang]

        top, bot, lo, lb = ring(r, n0), ring(r, n0 + d), ring(rl, n0 + d), ring(rl - t, n0 + d + t)
        for j in range(8):
            k = (j + 1) % 8
            mid = (j + 1) * math.pi / 4  # the flat between corners j and k
            out = A * math.cos(mid) + B * math.sin(mid)
            _fx_add(polys, [top[j], top[k], bot[k], bot[j]], out, P_FLAT, body, 0.62)
            _fx_add(polys, [bot[j], bot[k], lo[k], lo[j]], N, P_FLAT, body, 1.0)
            _fx_add(polys, [lo[j], lo[k], lb[k], lb[j]], out + N, lens_pat, mk.lens_rgb, 0.88, lens_base, lens_size)
        _fx_add(polys, lb, N, lens_pat, mk.lens_rgb, 1.0, lens_base, lens_size)
        half = (rl, rl)
        d += t
    else:
        d = float(np.clip(0.3 * 2 * hb, 0.05 * UNITS, 0.14 * UNITS))
        d1, c = 0.55 * d, min(0.45 * d, 0.3 * hb)
        prof = [(-hb, n0), (-hb, n0 + d1), (-hb + c, n0 + d), (hb - c, n0 + d), (hb, n0 + d1), (hb, n0)]
        for j in (0, 1, 3, 4):
            (b0, m0), (b1, m1) = prof[j], prof[j + 1]
            out = B * (m1 - m0) - N * (b1 - b0)  # perpendicular to the segment
            if np.dot(out, B * (b0 + b1) / 2 + N * ((m0 + m1) / 2 - n0 - d / 2)) < 0:
                out = -out  # away from the housing's axis
            _fx_add(polys, [L(-ha, b0, m0), L(ha, b0, m0), L(ha, b1, m1), L(-ha, b1, m1)], out, P_FLAT, body,
                    0.62 if j in (0, 4) else 0.82)
        for s in (-1, 1):
            _fx_add(polys, [L(s * ha, b, m) for b, m in prof], A * s, P_FLAT, body, 0.72)
        if spot.wall:  # its back faces the gap in front of the back plate
            _fx_add(polys, [L(-ha, -hb, n0), L(ha, -hb, n0), L(ha, hb, n0), L(-ha, hb, n0)], -N, P_FLAT, body, 0.5)
        e = max(0.008 * UNITS, 0.12 * (hb - c))
        la0, la1 = max(la0, -ha + e), min(la1, ha - e)
        lb0, lb1 = max(lb0, -hb + c + e), min(lb1, hb - c - e)
        if la1 - la0 < 2 * e or lb1 - lb0 < e:  # lens smaller than the bezel allows: centred strip
            la0, la1 = -ha + 2 * e, ha - 2 * e
            lb0, lb1 = -(hb - c) / 2, (hb - c) / 2
        nb = n0 + d
        bi = hb - c
        for q in ([(-ha, lb1), (ha, lb1), (ha, bi), (-ha, bi)], [(-ha, -bi), (ha, -bi), (ha, lb0), (-ha, lb0)],
                  [(-ha, lb0), (la0, lb0), (la0, lb1), (-ha, lb1)], [(la1, lb0), (ha, lb0), (ha, lb1), (la1, lb1)]):
            _fx_add(polys, [L(a, b, nb) for a, b in q], N, P_FLAT, body, 1.0)
        t = float(np.clip(0.15 * d, 0.006 * UNITS, 0.02 * UNITS))
        t = min(t, 0.45 * (lb1 - lb0), 0.45 * (la1 - la0))
        o = [L(la0, lb0, nb), L(la1, lb0, nb), L(la1, lb1, nb), L(la0, lb1, nb)]
        i = [L(la0 + t, lb0 + t, nb + t), L(la1 - t, lb0 + t, nb + t), L(la1 - t, lb1 - t, nb + t),
             L(la0 + t, lb1 - t, nb + t)]
        for j, out in enumerate((-B, A, B, -A)):
            k = (j + 1) % 4
            _fx_add(polys, [o[j], o[k], i[k], i[j]], out + N, lens_pat, mk.lens_rgb, 0.88, lens_base, lens_size)
        _fx_add(polys, i, N, lens_pat, mk.lens_rgb, 1.0, lens_base, lens_size)
        half = ((la1 - la0) / 2, (lb1 - lb0) / 2)
        d += t
    light = None
    if mk.lit:
        light = {"local": (0.0, 0.0, n0 + d + 0.02 * UNITS), "half": half,
                 "rgb": tuple(int(round(c)) for c in mk.lens_rgb)}
    return polys, light


def _surface_planes(blocks, spot, reach=0.5 * UNITS):
    """The triangles of the object's faces (fans, as drawn: sloping pieces have twisted quads)
    facing like the lamp's face and lying under or near its footprint, as height functions
    h = h0 + ga a + gb b along N over the lamp's (a, b) plane, with their outlines in (a, b)."""
    C, A, B, N = spot.C, spot.A, spot.B, spot.N
    out = []
    for b in blocks:
        V = np.array(b.vertices, float) + np.array(b.position, float)
        for f in b.faces:
            P = V[f.indices]
            for t in range(1, len(P) - 1):
                p3 = P[[0, t, t + 1]]
                n = np.cross(p3[1] - p3[0], p3[2] - p3[0])
                ln = np.linalg.norm(n)
                if ln < 1e-6:
                    continue
                n /= ln
                if n @ N < 0.5:
                    continue
                ab = np.c_[(p3 - C) @ A, (p3 - C) @ B]
                if ab[:, 0].max() < -spot.ha - reach or ab[:, 0].min() > spot.ha + reach or \
                        ab[:, 1].max() < -spot.hb - reach or ab[:, 1].min() > spot.hb + reach:
                    continue
                k = n @ N
                # (C + A a + B b + N h - p3[0]) . n = 0
                h0 = (p3[0] - C) @ n / k
                out.append((h0, -(A @ n) / k, -(B @ n) / k, ab))
    return out


def _poly_contains(ab, a, b, eps=1e-6):
    sign = 0
    n = len(ab)
    for k in range(n):
        p, q = ab[k], ab[(k + 1) % n]
        c = (q[0] - p[0]) * (b - p[1]) - (q[1] - p[1]) * (a - p[0])
        if abs(c) < eps:
            continue
        if sign == 0:
            sign = 1 if c > 0 else -1
        elif (c > 0) != (sign > 0):
            return False
    return True


def _clip(poly, c0, ca, cb):
    """Sutherland-Hodgman: the part of a polygon (local points a, b, n) where c0 + ca a + cb b >= 0
    (a cut by a plane parallel to N, valid for polygons of any orientation)."""
    out = []
    n = len(poly)
    for k in range(n):
        p, q = poly[k], poly[(k + 1) % n]
        fp, fq = c0 + ca * p[0] + cb * p[1], c0 + ca * q[0] + cb * q[1]
        if fp >= 0:
            out.append(p)
        if (fp >= 0) != (fq >= 0):
            out.append(p + (q - p) * (fp / (fp - fq)))
    return out


def _conform(spot, blocks, polys):
    """Rests the fixture on the real surface. Tunnel ceilings and walls are folded (crown faces,
    walls following a bend, twisted quads on slopes): each polygon is cut along the outlines of
    the triangles under the footprint and each piece is lifted by its own triangle's plane, so
    the housing follows the surface (vertices on an edge get the same position from both
    sides). Where the footprint reaches past the object's own triangles (the next piece), the
    surface is taken as the nearest plane seen from the tunnel on a hollow (max of the
    heights), the farthest on a bulge (min), whichever matches the triangles under it.
    Returns (object-space polys, height function)."""
    planes = _surface_planes(blocks, spot)
    samples = [(a, b) for a in np.linspace(-spot.ha, spot.ha, 9) for b in np.linspace(-spot.hb, spot.hb, 5)]
    actual, covered = [], True
    for a, b in samples:
        hs = [h0 + ga * a + gb * b for h0, ga, gb, ab in planes if _poly_contains(ab, a, b)]
        if hs:
            actual.append((a, b, max(hs)))
        else:
            covered = False
    flat = all(abs(h) < 0.002 * UNITS for _, _, h in actual) and all(
        abs(ga) < 1e-4 and abs(gb) < 1e-4 and abs(h0) < 0.002 * UNITS for h0, ga, gb, ab in planes
        if any(_poly_contains(ab, a, b) for a, b in samples))
    mode = None
    if planes and not flat:
        # Distinct planes only (the two triangles of a flat quad, the faces of a flat wall are
        # one plane): a cut only where the surface really folds.
        corners = [(a, b) for a in (-spot.ha, 0.0, spot.ha) for b in (-spot.hb, 0.0, spot.hb)]
        distinct = []
        for pl in planes:
            if not any(max(abs((pl[0] - q[0]) + (pl[1] - q[1]) * a + (pl[2] - q[2]) * b) for a, b in corners)
                       < 0.0005 * UNITS for q in distinct):
                distinct.append(pl)
        err = {}
        for name, pick in (("max", max), ("min", min)):
            err[name] = max(abs(pick(h0 + ga * a + gb * b for h0, ga, gb, _ in distinct) - h) for a, b, h in actual)
        mode = min(err, key=err.get)
        if err[mode] <= 0.001 * UNITS:
            planes = distinct  # a hollow or a bulge: one piece per plane
        elif covered:
            mode = "outline"  # mixed folds (twisted quads): cut along every triangle
        else:
            planes = distinct
    C, A, B, N = spot.C, spot.A, spot.B, spot.N

    def world(p, h):
        return C + A * p[0] + B * p[1] + N * (p[2] + h)

    def height(a, b):
        if mode is None:
            return 0.0
        if mode == "outline":
            hs = [h0 + ga * a + gb * b for h0, ga, gb, ab in planes if _poly_contains(ab, a, b)]
            if hs:
                return max(hs)
        vals = [h0 + ga * a + gb * b for h0, ga, gb, _ in planes]
        return min(vals) if mode == "min" else max(vals)

    out = []
    for pts, uvs, mat in polys:
        local = [np.asarray(p, float) for p in pts]
        if mode is None:
            out.append(([tuple(world(p, 0.0)) for p in local], uvs, mat))
            continue
        for i, (h0, ga, gb, ab) in enumerate(planes):
            piece = local
            if mode == "outline":
                # inside the triangle's outline (its three edges, counter-clockwise or not)
                sgn = np.sign((ab[1, 0] - ab[0, 0]) * (ab[2, 1] - ab[0, 1]) - (ab[1, 1] - ab[0, 1]) * (ab[2, 0] - ab[0, 0]))
                if sgn == 0:
                    continue
                for e in range(3):
                    p, q = ab[e], ab[(e + 1) % 3]
                    # sgn * cross(q - p, x - p) >= 0
                    ca, cb = -sgn * (q[1] - p[1]), sgn * (q[0] - p[0])
                    piece = _clip(piece, -(ca * p[0] + cb * p[1]), ca, cb)
                    if len(piece) < 3:
                        break
            else:
                for j, (k0, ka, kb, _) in enumerate(planes):
                    if j == i or len(piece) < 3:
                        continue
                    s = 1.0 if mode == "max" else -1.0  # plane i on top of plane j
                    piece = _clip(piece, s * (h0 - k0), s * (ga - ka), s * (gb - kb))
            if len(piece) < 3:
                continue
            q = _clean([world(p, h0 + ga * p[0] + gb * p[1]) for p in piece])
            if q is not None:
                out.append(([tuple(p) for p in q], [(0.0, 0.0)] * len(q), mat))
    return out, height


def _clean(q, eps=0.0005 * UNITS):
    """A cut polygon without repeated or collinear corners (no zero-area fan triangles); None
    for a sliver."""
    changed = True
    while changed and len(q) >= 3:
        changed = False
        for k in range(len(q)):
            a, b, c = q[k - 1], q[k], q[(k + 1) % len(q)]
            if np.linalg.norm(b - a) < eps or np.linalg.norm(np.cross(b - a, c - b)) < eps * max(np.linalg.norm(c - a), eps):
                del q[k]
                changed = True
                break
    if len(q) < 3:
        return None
    area = sum(np.linalg.norm(np.cross(q[t] - q[0], q[t + 1] - q[0])) for t in range(1, len(q) - 1))
    return q if area > (0.002 * UNITS) ** 2 else None


_fixture_cache = {}


def fixtures(blocks, mats, spots=None):
    """Light fixtures of a tunnel piece (see tunnel_pieces; object units): (polys, lights,
    spots), or None. spots: its painted lamps (lamp_spots) when already found.
    polys: (points, uvs, (pattern, rgba, texBase, texSize)), the vertex colour in the
    material's colour slot. lights: dicts with pos, dir (spot axis: along the lamp's normal
    under ceilings, 45 degrees down from the wall for wall lamps), normal, axis, half (lens
    half extents, units), rgb."""
    key = (id(mats), id(blocks))
    if key in _fixture_cache and _fixture_cache[key][0] is blocks:
        return _fixture_cache[key][1]
    if spots is None:
        spots = lamp_spots(blocks, mats)
    polys, lights = [], []
    for s in spots:
        local, light = fixture_geometry(s)
        placed, height = _conform(s, blocks, local)
        polys += placed
        if light is not None:
            N = s.N
            if s.wall:
                h = np.array([N[0], 0.0, N[2]])
                h /= np.linalg.norm(h) or 1.0
                direction = (h + np.array([0.0, -1.0, 0.0])) / math.sqrt(2.0)
            else:
                direction = N
            a, b, n = light["local"]
            lights.append({"pos": s.C + N * (n + height(a, b)), "dir": direction, "normal": N, "axis": s.A,
                           "half": light["half"], "rgb": light["rgb"]})
    res = (polys, lights, spots) if spots else None
    _fixture_cache[key] = (blocks, res)
    return res


def add_fixtures(objects, inst, mats, out_v, out_i, lights_path=None):
    """Exporter hook (tools/export_track.py): the fixtures of every placed tunnel piece, appended
    to the vertex / index lists in the exporter's vertex format (metres); their lights written
    to lights_path (see write_lights). Returns (fixtures, triangles, lights)."""
    import scrtrack
    lights, n_fix, n_tri = [], 0, 0
    pieces = tunnel_pieces(objects, inst, mats)
    for i in inst:
        if i.obj not in pieces:
            continue
        res = fixtures(objects[i.obj].lods[0], mats, pieces[i.obj])
        if not res:
            continue
        polys, lamps, spots = res

        def xf(p, i=i):
            q = scrtrack.transform(p, i)
            return (q[0] / UNITS, q[1] / UNITS, q[2] / UNITS)

        for pts, uvs, (pattern, rgba, base, size) in polys:
            q = [xf(p) for p in pts]
            g = np.cross(np.subtract(q[1], q[0]), np.subtract(q[2], q[0]))
            n = tuple(float(c) for c in g / (np.linalg.norm(g) or 1.0))
            start = len(out_v)
            for p, uv in zip(q, uvs):
                out_v.append((p, n, uv, rgba, pattern, base, size))
            for t in range(1, len(q) - 1):
                out_i += [start, start + t, start + t + 1]
            n_tri += len(q) - 2
        for lp in lamps:
            p = np.array(lp["pos"], float)
            P = np.array(xf(p))
            vec = lambda v: np.array(xf(p + np.asarray(v, float) * UNITS)) - P
            lights.append({"pos": P, "dir": vec(lp["dir"]), "normal": vec(lp["normal"]), "axis": vec(lp["axis"]),
                           "half": (lp["half"][0] / UNITS, lp["half"][1] / UNITS), "rgb": lp["rgb"]})
        n_fix += len(spots)
    _group_lights(lights)
    _light_throw(lights, out_v, out_i)
    if lights_path:
        write_lights(lights_path, lights)
    return n_fix, n_tri, lights


def _group_lights(lights, reach=30.0):
    """Lights closer than reach (m) to each other share a group: one per tunnel or gallery."""
    parent = list(range(len(lights)))

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    P = np.array([l["pos"] for l in lights]) if lights else np.zeros((0, 3))
    for k in range(len(lights)):
        d = np.linalg.norm(P[k + 1:] - P[k], axis=1)
        for j in np.nonzero(d < reach)[0]:
            parent[root(k + 1 + j)] = root(k)
    ids = {}
    for k, l in enumerate(lights):
        l["group"] = ids.setdefault(root(k), len(ids))


def _light_throw(lights, out_v, out_i, reach=30.0):
    """Distance (m) from each light along its axis to the first surface facing it (the road
    under a ceiling lamp): lets the engine light a high tunnel crown as brightly as a low one.
    0 when nothing is met within reach."""
    for l in lights:
        l["throw"] = 0.0
    if not lights or not out_i:
        return
    P = np.array([v[0] for v in out_v], np.float64)
    T = np.asarray(out_i, np.int64).reshape(-1, 3)
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    lo, hi = np.minimum(np.minimum(a, b), c), np.maximum(np.maximum(a, b), c)
    for l in lights:
        o, d = np.asarray(l["pos"], float), np.asarray(l["dir"], float)
        q = o + d * reach
        m = np.all((hi >= np.minimum(o, q) - 0.01) & (lo <= np.maximum(o, q) + 0.01), axis=1)
        if not m.any():
            continue
        A, e1, e2 = a[m], b[m] - a[m], c[m] - a[m]
        pv = np.cross(d, e2)
        det = (e1 * pv).sum(1)
        ok = np.abs(det) > 1e-12
        inv = 1.0 / np.where(ok, det, 1.0)
        tv = o - A
        u = (tv * pv).sum(1) * inv
        qv = np.cross(tv, e1)
        v = (qv * d).sum(1) * inv
        t = (e2 * qv).sum(1) * inv
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0.01) & (t < reach) & (np.cross(e1, e2) @ d < 0)
        if hit.any():
            l["throw"] = float(t[hit].min())


LIGHTS_MAGIC = b"SCFX"


def write_lights(path, lights):
    """<track>_lights.bin (little endian), next to the .scrm:
        char magic[4] "SCFX", u32 version (1), u32 count, u32 record size (80; readers step by
             the size given here, so later versions can append fields)
        per light: float pos[3]     light origin (world, m): 2 cm in front of the lens centre
                   float dir[3]     spot axis (unit): straight out of the lens under ceilings,
                                    45 degrees down from the wall for wall lamps
                   float normal[3]  facing of the lens (unit)
                   float axis[3]    long side of the lens (unit)
                   float half[2]    lens half length, half width (m)
                   u32   rgba       lens colour (RGBA8, alpha 255)
                   u32   group      lights closer than 30 m share it (one per tunnel / gallery)
                   float throw      distance along dir to the lit surface (m, 0 = none in 30 m)
                   float pad[3]     0
    Only lit lamps are listed. No lights: the file is removed (a stale list must not stay)."""
    import os
    import struct
    if not lights:
        if os.path.exists(path):
            os.remove(path)
        return
    with open(path, "wb") as f:
        f.write(LIGHTS_MAGIC + struct.pack("<3I", 1, len(lights), 80))
        for l in lights:
            r, g, b = l["rgb"]
            f.write(struct.pack("<14f2I4f", *l["pos"], *l["dir"], *l["normal"], *l["axis"], *l["half"],
                                r | (g << 8) | (b << 16) | (255 << 24), l["group"], l.get("throw", 0.0),
                                0.0, 0.0, 0.0))


def read_lights(path):
    """Inverse of write_lights (checks, previews)."""
    import struct
    data = open(path, "rb").read()
    if data[:4] != LIGHTS_MAGIC:
        raise ValueError("not a lights file: %s" % path)
    version, count, size = struct.unpack_from("<3I", data, 4)
    out = []
    for k in range(count):
        v = struct.unpack_from("<14f2I", data, 16 + k * size)
        throw = struct.unpack_from("<f", data, 16 + k * size + 64)[0] if size >= 68 else 0.0
        out.append({"pos": v[0:3], "dir": v[3:6], "normal": v[6:9], "axis": v[9:12], "half": v[12:14],
                    "rgb": (v[14] & 255, (v[14] >> 8) & 255, (v[14] >> 16) & 255), "group": v[15],
                    "throw": throw})
    return out
