"""Natural features shared by the kits: boulders (noise-displaced icospheres), granite kopjes
(boulder piles), termite mounds (cathedral spires, domes, chimneys), mesas and buttes (strata
cliffs on a talus skirt), flat-topped hills and inselbergs, volcano cones with a snow cap,
karst towers, terraced slopes (lemon groves, tea gardens, rice paddies), haystacks.

All built in a local frame with the base at y = 0 (and skirts reaching below it so slopes
never show a gap)."""

import math

import numpy as np

from .geom import Mesh, norm
from . import shells as S


def _ico(sub=2):
    t = (1 + 5 ** 0.5) / 2
    V = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
         (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    V = [np.array(v, float) / np.linalg.norm(v) for v in V]
    F = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1)]
    for _ in range(sub):
        cache = {}
        nf = []

        def mid(a, b):
            k = (min(a, b), max(a, b))
            if k not in cache:
                cache[k] = len(V)
                V.append(norm(V[a] + V[b]))
            return cache[k]
        for a, b, c in F:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        F = nf
    return np.array(V), F


def _noise3(p, seed, freq=1.0, octaves=3):
    """Cheap smooth 3D noise from summed sines (deterministic, no tables)."""
    r = np.random.default_rng(seed)
    out = np.zeros(len(p))
    amp = 1.0
    for o in range(octaves):
        for _ in range(3):
            d = norm(r.normal(size=3))
            ph = r.uniform(0, 6.3)
            out += amp * np.sin(p @ d * freq * (2 ** o) * r.uniform(0.8, 1.3) + ph)
        amp *= 0.5
    return out / 3.0


def boulder(m, centre, size, mat, seed=0, squash=0.75, rough=0.18, sub=2, tint=(1, 1, 1), tile=None, flat_bottom=True):
    """Rounded boulder: icosphere scaled (size = (sx, sy, sz) radii), displaced by smooth
    noise, uv from a box projection (one material tile per face)."""
    V, F = _ico(sub)
    sx, sy, sz = size if np.ndim(size) else (size, size * squash, size)
    d = 1.0 + rough * _noise3(V * 1.3, seed, 1.0, 3)
    P = V * d[:, None] * np.array([sx, sy, sz])
    if flat_bottom:
        P[:, 1] = np.maximum(P[:, 1], -sy * 0.35)
    P = P + np.asarray(centre, float)
    N = V / np.linalg.norm(V, axis=1, keepdims=True)
    col = tuple(tint) + (1,)
    span = 2 * max(sx, sy, sz)
    for a, b, c in F:
        pts = [P[a], P[b], P[c]]
        n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        ax = int(np.argmax(np.abs(n)))
        u_ax, v_ax = [(2, 1), (0, 2), (0, 1)][ax]
        uvs = [(((p[u_ax] - centre[u_ax]) / span + 0.5) * 256, (0.5 - (p[v_ax] - centre[v_ax]) / span) * 256) for p in pts]
        shade = [0.7 + 0.3 * max(0.0, min(1.0, (p[1] - centre[1] + sy) / (2 * sy))) for p in pts]
        m.poly(pts, uvs, mat, normal=norm(n) if np.dot(n, (P[a] + P[b] + P[c]) / 3 - centre) > 0 else -norm(n),
               colours=[(tint[0] * s, tint[1] * s, tint[2] * s, 1) for s in shade],
               normals=[N[a], N[b], N[c]])
    return m


def kopje(seed, mat, scale=1.0, scrub_mat=None):
    """Granite kopje: a pile of rounded boulders, big ones at the base, a few perched on top,
    one balanced rock on some variants."""
    r = np.random.default_rng(seed)
    m = Mesh()
    n = r.integers(5, 10)
    R = 6.0 * scale
    tops = []
    for k in range(n):
        a = r.uniform(0, 2 * math.pi)
        d = R * math.sqrt(r.uniform(0, 1)) * 0.8
        s = r.uniform(2.2, 4.5) * scale
        c = np.array([d * math.cos(a), s * 0.35, d * math.sin(a)])
        boulder(m, c, (s * r.uniform(0.9, 1.3), s * r.uniform(0.6, 0.85), s * r.uniform(0.9, 1.3)), mat, seed * 31 + k,
                rough=0.12, sub=2 if s > 3.6 * scale else 1, tint=(1, 1, 1))
        tops.append(c + np.array([0, s * 0.75, 0]))
    for k in range(r.integers(2, 4)):
        base = tops[int(r.integers(len(tops)))]
        s = r.uniform(1.3, 2.4) * scale
        boulder(m, base + np.array([0, s * 0.5, 0]), (s * 1.1, s * 0.8, s), mat, seed * 97 + k, rough=0.1, sub=1)
    if seed % 3 == 0:
        base = max(tops, key=lambda p: p[1])
        s = 1.8 * scale
        boulder(m, base + np.array([0, s * 0.9 + 0.6, 0]), (s * 1.2, s * 0.9, s), mat, seed * 7 + 3, rough=0.08, sub=2)
    return m


def termite_mound(seed, mat, kind="cathedral", height=None):
    """Termite mound of red earth: 'cathedral' (fluted main spire plus side spires),
    'dome' (low rounded heap), 'chimney' (a narrow column with a ragged top)."""
    r = np.random.default_rng(seed)
    m = Mesh()
    if kind == "dome":
        h = height or r.uniform(0.9, 1.8)
        rad = h * r.uniform(1.1, 1.6)
        prof = [(rad * (1.02 - 0.1 * t) * math.cos(t * math.pi / 2) ** 0.7, h * math.sin(t * math.pi / 2))
                for t in np.linspace(0, 1, 7)]
        prof = [(rad * 1.05, -0.4)] + prof
        m.lathe(prof, 12, mat, u_tiles=2, phase=r.uniform(0, 6))
        _rough(m, seed, 0.12 * rad)
        return m
    h = height or (r.uniform(2.5, 5.0) if kind == "cathedral" else r.uniform(1.8, 3.2))
    base_r = h * (0.2 if kind == "cathedral" else 0.16)
    spires = [(0.0, 0.0, h, base_r)]
    if kind == "cathedral":
        for k in range(int(r.integers(3, 6))):
            a = r.uniform(0, 2 * math.pi)
            d = base_r * r.uniform(0.9, 1.6)
            spires.append((d * math.cos(a), d * math.sin(a), h * r.uniform(0.3, 0.8), base_r * r.uniform(0.5, 0.85)))
    # a wide eroded skirt of earth at the foot
    m.lathe([(base_r * 3.2, -0.4), (base_r * 2.6, 0.15), (base_r * 1.6, h * 0.16), (base_r * 0.9, h * 0.24)], 12, mat,
            u_tiles=3, phase=r.uniform(0, 6))
    for (x, z, hh, rr) in spires:
        prof = []
        for t in np.linspace(0, 1, 9):
            w = rr * ((1 - t) ** 0.7 * (1 + 0.5 * (1 - t) ** 4) + 0.12) * (1 + 0.12 * math.sin(t * 9 + x))
            prof.append((w, hh * t))
        prof = [(rr * 1.4, -0.4)] + prof[:-1] + [(rr * 0.08, hh), (0.0, hh * 1.01)]
        m.lathe(prof, 9, mat, u_tiles=2, v_tiles=1, centre=(x, 0, z), phase=r.uniform(0, 6))
    _rough(m, seed, 0.28 * base_r)
    return m


def _rough(m, seed, amp):
    P = np.array(m.P)
    if not len(P):
        return
    d = _noise3(P * 0.9, seed, 1.0, 2)
    N = np.array(m.N)
    up = P[:, 1] > 0.05
    P[up] += N[up] * (d[up, None] * amp)
    m.P = [tuple(p) for p in P]


def mesa(seed, cliff_mat, top_mat=None, talus_mat=None, w=120.0, h=40.0, d=None, butte=False, skirt=30.0):
    """Mesa / butte: an irregular plan extruded as strata cliffs, a flat cap, and a talus skirt
    sloping out at the foot (down to -skirt so it sits on any ground)."""
    r = np.random.default_rng(seed)
    m = Mesh()
    d = d or w * r.uniform(0.4, 0.8)
    n = 14 if not butte else 10
    poly = []
    for k in range(n):
        a = 2 * math.pi * k / n
        rr = 1.0 + 0.18 * math.sin(a * 3 + seed) + r.uniform(-0.08, 0.08)
        poly.append((w / 2 * rr * math.cos(a), d / 2 * rr * math.sin(a)))
    talus_h = h * 0.35
    cliff_tile = (h * 1.3, h * 0.75)
    # talus: from an outer ring at y = -skirt up to the cliff foot at talus_h
    outer = [(x * (1 + talus_h * 1.8 / (w / 2)), z * (1 + talus_h * 1.8 / (d / 2))) for x, z in poly]
    S.loft(m, [(outer, -skirt * 0.2), (poly, talus_h)], talus_mat or cliff_mat, tile=(h * 0.8, h * 0.8))
    m.prism(poly, talus_h, h, cliff_mat, tile=cliff_tile, top=False)
    # cap with a slight overhang ring
    cap = [(x * 1.02, z * 1.02) for x, z in poly]
    S.loft(m, [(poly, h), (cap, h + 0.8)], cliff_mat, tile=cliff_tile)
    m.cap(cap, h + 0.8, top_mat or talus_mat or cliff_mat, tile=(w / 2, w / 2))
    # skirt below the outer ring (vertical, hides gaps on sloping ground)
    m.prism(outer, -skirt, -skirt * 0.2, talus_mat or cliff_mat, tile=(h, h), top=False)
    return m


def hill(seed, mat, w=200.0, h=45.0, kind="table", top_mat=None, skirt=25.0, segments=18):
    """Distant hill: 'table' (flat-topped with steep upper flanks: African tablelands, Andean
    mesetas), 'inselberg' (rounded dome), 'cone' (volcano, with optional snow-cap material as
    top_mat), 'karst' (tall rounded tower)."""
    r = np.random.default_rng(seed)
    m = Mesh()
    if kind == "table":
        prof = [(w / 2 * 1.15, -skirt), (w / 2, 0.0), (w / 2 * 0.85, h * 0.35), (w / 2 * 0.62, h * 0.85), (w / 2 * 0.55, h),
                (w / 2 * 0.3, h * 1.02), (0.0, h * 1.03)]
    elif kind == "inselberg":
        prof = [(w / 2 * 1.1, -skirt)] + [(w / 2 * math.cos(t * math.pi / 2) ** 0.6, h * math.sin(t * math.pi / 2) ** 1.2)
                                          for t in np.linspace(0, 1, 7)]
    elif kind == "karst":
        prof = [(w / 2 * 1.1, -skirt), (w / 2, 0.0), (w / 2 * 0.8, h * 0.3), (w / 2 * 0.7, h * 0.7), (w / 2 * 0.55, h * 0.9),
                (w / 2 * 0.3, h * 0.99), (0.0, h)]
    else:  # cone
        prof = [(w / 2 * 1.1, -skirt), (w / 2, 0.0), (w / 2 * 0.62, h * 0.4), (w / 2 * 0.3, h * 0.82), (w / 2 * 0.12, h),
                (w / 2 * 0.06, h * 0.97), (0.0, h * 0.95)]
    sx, sz = 1.0, r.uniform(0.6, 1.0)
    if top_mat and kind == "cone":
        lower = [p for p in prof if p[1] <= h * 0.62]
        upper = [p for p in prof if p[1] >= h * 0.62]
        # split at 62 % height: rock below, snow above
        y = h * 0.62
        for k in range(len(prof) - 1):
            (r0, y0), (r1, y1) = prof[k], prof[k + 1]
            if y0 <= y <= y1:
                rs = r0 + (r1 - r0) * (y - y0) / max(y1 - y0, 1e-6)
                lower = prof[:k + 1] + [(rs, y)]
                upper = [(rs, y)] + prof[k + 1:]
                break
        m.lathe(lower, segments, mat, u_tiles=6, v_tiles=2, scale_xz=(sx, sz), phase=r.uniform(0, 6))
        m.lathe(upper, segments, top_mat, u_tiles=6, v_tiles=1, scale_xz=(sx, sz), phase=0.0)
    else:
        m.lathe(prof, segments, mat, u_tiles=6, v_tiles=2, scale_xz=(sx, sz), phase=r.uniform(0, 6))
        if top_mat and kind == "table":
            pass
    _rough(m, seed, h * 0.04)
    return m


def terraces(seed, wall_mat, top_mat, w=30.0, depth=4.0, steps=4, rise=1.6, curve=0.15, wall_tint=(1, 1, 1),
             top_tint=(1, 1, 1)):
    """Terraced slope block: `steps` platforms of `depth`, each held by a retaining wall of
    `rise`, gently curved along the contour (lemon terraces, tea, rice). Front at -z, rising to
    +z; base at y = 0 (the first wall's foot)."""
    r = np.random.default_rng(seed)
    m = Mesh()
    nseg = 6
    for k in range(steps):
        y0, y1 = k * rise, (k + 1) * rise
        z0 = k * depth
        pts = []
        for i in range(nseg + 1):
            t = i / nseg
            x = (t - 0.5) * w
            z = z0 + curve * w * (t - 0.5) ** 2 * 2 + r.uniform(-0.15, 0.15)
            pts.append((x, z))
        # retaining wall (front face), from y0 - 1 (below) to y1
        for i in range(nseg):
            (xa, za), (xb, zb) = pts[i], pts[i + 1]
            o = np.array([xa, y0 - 1.2, za])
            m.tiled_quad(o, np.array([xb - xa, 0, zb - za]), np.array([0, y1 - y0 + 1.2, 0]), wall_mat, tile=(2.5, 2.5),
                         normal=(0, 0, -1), colour_fn=S.ao(y0, y1, 0.75, wall_tint))
        # platform top
        for i in range(nseg):
            (xa, za), (xb, zb) = pts[i], pts[i + 1]
            q = [np.array([xa, y1, za]), np.array([xb, y1, zb]), np.array([xb, y1, za + depth]), np.array([xa, y1, za + depth])]
            m.quad(q[0], q[1], q[2], q[3], top_mat, normal=(0, 1, 0), colour=tuple(top_tint) + (1,),
                   uv=((0, 256), (256, 256), (256, 0), (0, 0)))
    # side walls (ends)
    for sx in (-1, 1):
        x = sx * w / 2
        for k in range(steps):
            y1 = (k + 1) * rise
            z0 = k * depth
            S.tiled_poly(m, [np.array([x, -1.2, z0]), np.array([x, -1.2, z0 + depth]), np.array([x, y1, z0 + depth]),
                             np.array([x, y1, z0])], wall_mat, (2.5, 2.5), normal=(sx, 0, 0), colour=tuple(wall_tint) + (1,))
    return m


def haystack(seed, mat, kind="stack"):
    """Hay: 'stack' (Russian conical stack round a pole), 'bale' (round bale lying on its side)."""
    r = np.random.default_rng(seed)
    m = Mesh()
    if kind == "bale":
        rad, L = 0.8, 1.3
        mm = Mesh()
        mm.lathe([(0.0, -L / 2), (rad, -L / 2 + 0.02), (rad, L / 2 - 0.02), (0.0, L / 2)], 10, mat, u_tiles=3)
        R = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]], float)
        m.extend(mm, R, (0, rad, 0))
        return m
    h = r.uniform(3.0, 4.2)
    rad = h * r.uniform(0.38, 0.48)
    prof = [(rad * 0.85, -0.2), (rad, h * 0.25), (rad * 0.92, h * 0.5), (rad * 0.55, h * 0.8), (rad * 0.12, h), (0.0, h * 1.02)]
    m.lathe(prof, 10, mat, u_tiles=3, phase=r.uniform(0, 6))
    m.tube([np.array([0, h * 0.9, 0]), np.array([0, h + 0.8, 0])], [0.05, 0.04], 4, None, colour=(0.35, 0.28, 0.2, 1))
    _rough(m, seed, 0.08)
    return m
