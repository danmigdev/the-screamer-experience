"""Procedural helpers for the sample content (tools/content/make_samples.py): noise textures,
mesh accumulation per material, primitive shapes. Everything here is generated from code and
random seeds only - no external asset is read.

Coordinates are glTF's: metres, right-handed, +Y up, front faces counter-clockwise.
"""

import io
import math

import numpy as np
from PIL import Image


# ---- colour -------------------------------------------------------------------------------

def srgb_to_linear(c):
    """sRGB display value (0..1) -> linear, for glTF colour factors."""
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def factor(rgb8, alpha=1.0):
    """glTF baseColorFactor from an sRGB colour given as 0..255 values."""
    lin = srgb_to_linear(np.asarray(rgb8, dtype=np.float64) / 255.0)
    return [float(v) for v in lin] + [float(alpha)]


def smoothstep(e0, e1, x):
    t = np.clip((np.asarray(x, dtype=np.float64) - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# ---- noise --------------------------------------------------------------------------------

def value_noise(w, h, cells_x, cells_y, rng):
    """Smooth value noise in 0..1, periodic over the image (tiles seamlessly)."""
    grid = rng.random((cells_y, cells_x))
    fx = np.arange(w) * cells_x / w
    fy = np.arange(h) * cells_y / h
    ix, iy = np.floor(fx).astype(int), np.floor(fy).astype(int)
    tx, ty = fx - ix, fy - iy
    tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
    x0, x1 = ix % cells_x, (ix + 1) % cells_x
    y0, y1 = iy % cells_y, (iy + 1) % cells_y
    a = grid[np.ix_(y0, x0)] * (1 - tx)[None, :] + grid[np.ix_(y0, x1)] * tx[None, :]
    b = grid[np.ix_(y1, x0)] * (1 - tx)[None, :] + grid[np.ix_(y1, x1)] * tx[None, :]
    return a * (1 - ty)[:, None] + b * ty[:, None]


def fbm(w, h, cells, octaves, rng, persistence=0.5, aspect=1.0):
    """Fractal sum of periodic value noise, normalised to 0..1."""
    total = np.zeros((h, w))
    amp, norm = 1.0, 0.0
    for o in range(octaves):
        cx = max(1, int(round(cells * 2 ** o)))
        cy = max(1, int(round(cells * 2 ** o * aspect)))
        total += amp * value_noise(w, h, cx, cy, rng)
        norm += amp
        amp *= persistence
    return total / norm


def to_image(rgb):
    """float array (h, w, 3|4) in 0..1 -> PIL image."""
    arr = np.clip(np.asarray(rgb) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA" if arr.shape[2] == 4 else "RGB")


def encode(img, fmt="PNG", quality=88):
    buf = io.BytesIO()
    if fmt == "JPEG":
        img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True)
    else:
        img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def tint(noise, dark, light):
    """Maps a 0..1 noise field to a colour ramp between two sRGB 0..255 colours."""
    d = np.asarray(dark, dtype=np.float64) / 255.0
    l_ = np.asarray(light, dtype=np.float64) / 255.0
    return d[None, None, :] + (l_ - d)[None, None, :] * noise[:, :, None]


# ---- meshes -------------------------------------------------------------------------------

class MeshAcc:
    """Accumulates triangles per material; to_primitives() feeds GltfBuilder.add_mesh."""

    def __init__(self):
        self.parts = {}

    def add(self, material, positions, tris, normals=None, uvs=None, colors=None):
        positions = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
        tris = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
        if len(tris) == 0:
            return
        if normals is None:
            normals = vertex_normals(positions, tris)
        if uvs is None:
            uvs = np.zeros((len(positions), 2))
        if colors is None:
            colors = np.ones((len(positions), 4))
        p = self.parts.setdefault(material, {"positions": [], "normals": [], "uvs": [], "colors": [],
                                             "indices": [], "count": 0})
        p["indices"].append(tris + p["count"])
        p["positions"].append(positions)
        p["normals"].append(np.asarray(normals, dtype=np.float64).reshape(-1, 3))
        p["uvs"].append(np.asarray(uvs, dtype=np.float64).reshape(-1, 2))
        p["colors"].append(np.asarray(colors, dtype=np.float64).reshape(-1, 4))
        p["count"] += len(positions)

    def merge(self, other, transform=None):
        for mat, p in other.parts.items():
            pos = np.concatenate(p["positions"])
            nrm = np.concatenate(p["normals"])
            if transform is not None:
                pos, nrm = transform(pos, nrm)
            self.add(mat, pos, np.concatenate(p["indices"]), nrm, np.concatenate(p["uvs"]),
                     np.concatenate(p["colors"]))

    def triangle_count(self):
        return sum(sum(len(t) for t in p["indices"]) for p in self.parts.values())

    def to_primitives(self, with_colors=False):
        prims = []
        for mat, p in self.parts.items():
            prims.append({
                "material": mat,
                "positions": np.concatenate(p["positions"]),
                "normals": np.concatenate(p["normals"]),
                "uvs": np.concatenate(p["uvs"]),
                "colors": np.concatenate(p["colors"]) if with_colors else None,
                "indices": np.concatenate(p["indices"]),
            })
        return prims


def face_normals(P, T):
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    return np.cross(b - a, c - a)


def vertex_normals(P, T):
    """Area-weighted smooth normals over shared vertices."""
    n = np.zeros_like(P)
    fn = face_normals(P, T)
    for k in range(3):
        np.add.at(n, T[:, k], fn)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    return n / np.maximum(ln, 1e-12)


def orient(P, T, outward):
    """Flips triangles whose normal points against outward(centroids) -> (m, 3) vectors."""
    T = np.array(T, dtype=np.int64).reshape(-1, 3)
    fn = face_normals(P, T)
    cen = (P[T[:, 0]] + P[T[:, 1]] + P[T[:, 2]]) / 3.0
    flip = np.einsum("ij,ij->i", fn, outward(cen)) < 0
    T[flip] = T[flip][:, [0, 2, 1]]
    return T


def orient_global(P, T, outward):
    """Like orient, but for surfaces with a consistent winding (lathes): flips all triangles
    or none, by the area-weighted vote of outward(centroids)."""
    T = np.array(T, dtype=np.int64).reshape(-1, 3)
    fn = face_normals(P, T)
    cen = (P[T[:, 0]] + P[T[:, 1]] + P[T[:, 2]]) / 3.0
    if np.einsum("ij,ij->i", fn, outward(cen)).sum() < 0:
        T = T[:, [0, 2, 1]]
    return T


def flat(P, T):
    """Unshared vertices per triangle (flat shading): positions, tris, normals."""
    P = np.asarray(P, dtype=np.float64)
    T = np.asarray(T, dtype=np.int64).reshape(-1, 3)
    Q = P[T.reshape(-1)]
    fn = face_normals(P, T)
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
    return Q, np.arange(len(Q)).reshape(-1, 3), np.repeat(fn, 3, axis=0)


def box(center, size, yaw=0.0, uv_scale=None):
    """Axis-aligned box (rotated about Y), 24 vertices, flat faces, outward CCW.
    uv_scale: metres per texture repeat (world-scale UVs), None = 0..1 per face."""
    cx, cy, cz = center
    sx, sy, sz = (s / 2.0 for s in size)
    faces = [  # normal, u axis, v axis (v points down the texture)
        ((1, 0, 0), (0, 0, -1), (0, -1, 0)), ((-1, 0, 0), (0, 0, 1), (0, -1, 0)),
        ((0, 1, 0), (1, 0, 0), (0, 0, 1)), ((0, -1, 0), (1, 0, 0), (0, 0, -1)),
        ((0, 0, 1), (1, 0, 0), (0, -1, 0)), ((0, 0, -1), (-1, 0, 0), (0, -1, 0)),
    ]
    half = np.array([sx, sy, sz])
    P, N, UV, T = [], [], [], []
    c, s = math.cos(yaw), math.sin(yaw)
    rot = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    for n, u, v in faces:
        n, u, v = np.array(n, float), np.array(u, float), np.array(v, float)
        base = len(P)
        hu, hv = np.abs(u) @ half, np.abs(v) @ half
        for du, dv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = n * half + u * du * hu + v * dv * hv
            P.append(rot @ p + np.array([cx, cy, cz]))
            N.append(rot @ n)
            if uv_scale:
                UV.append(((du * hu + hu) / uv_scale, (dv * hv + hv) / uv_scale))
            else:
                UV.append(((du + 1) / 2, (dv + 1) / 2))
        # (-1,-1) -> (1,-1) -> (1,1): u x v' where v' = -v (texture v runs down) gives n.
        T += [(base, base + 2, base + 1), (base, base + 3, base + 2)]
    P, T = np.array(P), np.array(T)
    T = orient(P, T, lambda cen: cen - np.array([cx, cy, cz]))
    return P, T, np.array(N), np.array(UV)


def lathe(profile, segments, axis="y", v_repeat=1.0, closed_top=False):
    """Surface of revolution. profile: list of (radius, height). Returns P, T, UV (u around,
    v along the profile). Outward orientation is resolved by the caller (orient)."""
    P, UV = [], []
    n = len(profile)
    for s in range(segments + 1):
        a = 2 * math.pi * s / segments
        ca, sa = math.cos(a), math.sin(a)
        for k, (r, h) in enumerate(profile):
            if axis == "y":
                P.append((r * ca, h, r * sa))
            else:  # axis x
                P.append((h, r * ca, r * sa))
            UV.append((s / segments * v_repeat, k / max(1, n - 1)))
    T = []
    for s in range(segments):
        for k in range(n - 1):
            a, b = s * n + k, (s + 1) * n + k
            T += [(a, b, b + 1), (a, b + 1, a + 1)]
    return np.array(P, float), np.array(T), np.array(UV, float)


def cylinder(radius, y0, y1, segments=8, cap_top=True):
    """Vertical cylinder (Y axis) with an optional top cap, smooth sides."""
    P, T, UV = lathe([(radius, y0), (radius, y1)], segments)
    T = orient_global(P, T, lambda c: c * np.array([1, 0, 1]))
    out = [(P, T, UV)]
    if cap_top:
        ring = [(radius * math.cos(2 * math.pi * s / segments), y1, radius * math.sin(2 * math.pi * s / segments))
                for s in range(segments)]
        CP = np.array([(0, y1, 0)] + ring)
        CT = np.array([(0, 1 + s, 1 + (s + 1) % segments) for s in range(segments)])
        CT = orient(CP, CT, lambda c: np.tile([0, 1, 0], (len(c), 1)))
        out.append((CP, CT, np.zeros((len(CP), 2))))
    return out


def cone(radius, y0, height, segments=8, uv_repeat=2.0):
    """Cone with its base at y0 (base disc facing down), flat-ish faceted look."""
    P, T, UV = lathe([(radius, y0), (radius * 0.04, y0 + height)], segments, v_repeat=uv_repeat)
    T = orient_global(P, T, lambda c: c * np.array([1, 0, 1]))
    ring = [(radius * math.cos(2 * math.pi * s / segments), y0, radius * math.sin(2 * math.pi * s / segments))
            for s in range(segments)]
    BP = np.array([(0, y0, 0)] + ring)
    BT = np.array([(0, 1 + s, 1 + (s + 1) % segments) for s in range(segments)])
    BT = orient(BP, BT, lambda c: np.tile([0, -1, 0], (len(c), 1)))
    return [(P, T, UV), (BP, BT, np.zeros((len(BP), 2)))]


def icosphere(subdiv=1):
    t = (1 + 5 ** 0.5) / 2
    V = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
         (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    F = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1)]
    V = [np.array(v, float) / np.linalg.norm(v) for v in V]
    for _ in range(subdiv):
        cache, F2 = {}, []

        def mid(a, b):
            key = (min(a, b), max(a, b))
            if key not in cache:
                m = V[a] + V[b]
                V.append(m / np.linalg.norm(m))
                cache[key] = len(V) - 1
            return cache[key]
        for a, b, c in F:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            F2 += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        F = F2
    P = np.array(V)
    T = orient(P, np.array(F), lambda c: c)
    return P, T


def rotation_y(yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def quat_y(yaw):
    """glTF rotation quaternion [x, y, z, w] about +Y."""
    return [0.0, math.sin(yaw / 2), 0.0, math.cos(yaw / 2)]
