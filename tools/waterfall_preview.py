r"""CPU preview of the waterfalls (no GPU): the scene around each fall of an exported .scrm drawn by
a numpy rasteriser, the falling sheet and the plunge pool shaded by a numpy copy of
shaders/Water.hlsli (same noise, same flow), and the mist, spray and droplets of src/Effects.cpp
(EmitFall: same rates and launch speeds, simplified air) splatted over it, with the rainbow of
shaders/Effects.hlsl when the sun is behind the camera.

    python tools\waterfall_preview.py work\MAP2.scrm OUTDIR [--times 0,0.15,0.3,0.45]
           [--light day|night|rain|all] [--size 640x360] [--views road,base,above] [--gif]
           [--sun x,y,z] [--no-mist] [--eye x:y:z --target x:y:z (view "custom")]

Outputs (derived from the game data: keep them local, under work\):
    OUTDIR\<view>_<light>.png      the frames of one view and light side by side
    OUTDIR\<view>_<light>.gif      the same as an animation (--gif, 10 frames per second of
                                   simulated time when --times is regular)
    OUTDIR\mist_<view>.png         the mist alone over the scene, day, at the last time
Lights: day = the original unlit look at noon (as the engine at noon in clear weather), night =
the lit model under a moon (ambient + moonlight, no lamps), rain = overcast light, rain rings,
the falls carrying more water. Keep the shader maths here in step with Water.hlsli.
"""

import argparse
import math
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scrm_io import load_scrm  # noqa: E402

FOVY = math.radians(62.0)
NEAR, FAR = 0.3, 3000.0

# ---- noise (Water.hlsli) ----------------------------------------------------------------------

M1, M2, M3, M4, M5 = (np.uint32(0x8da6b343), np.uint32(0xd8163841), np.uint32(0xcb1ab31f), np.uint32(0x9e3779b9),
                      np.uint32(0x5bd1e995))


def hash_u(cx, cy, cz, seed):
    with np.errstate(over="ignore"):
        h = (cx.astype(np.int64).astype(np.uint32) * M1 + cy.astype(np.int64).astype(np.uint32) * M2 +
             cz.astype(np.int64).astype(np.uint32) * M3 + (np.asarray(seed).astype(np.uint32) * M4))
        h = h ^ (h >> np.uint32(13))
        h = h * M5
        h = h ^ (h >> np.uint32(15))
    return h


def hashf(cx, cy, cz, seed):
    return (hash_u(cx, cy, cz, seed) & np.uint32(0xFFFFFF)).astype(np.float64) / 16777216.0


def quintic(f):
    return f * f * f * (f * (f * 6.0 - 15.0) + 10.0)


def noise2(px, py, seed):
    fx, fy = np.floor(px), np.floor(py)
    ix, iy = fx.astype(np.int64), fy.astype(np.int64)
    ux, uy = quintic(px - fx), quintic(py - fy)
    z = np.zeros_like(ix)
    a, b = hashf(ix, iy, z, seed), hashf(ix + 1, iy, z, seed)
    c, d = hashf(ix, iy + 1, z, seed), hashf(ix + 1, iy + 1, z, seed)
    return (a + (b - a) * ux) + ((c + (d - c) * ux) - (a + (b - a) * ux)) * uy


def noise3(px, py, pz, seed):
    fx, fy, fz = np.floor(px), np.floor(py), np.floor(pz)
    ix, iy, iz = fx.astype(np.int64), fy.astype(np.int64), fz.astype(np.int64)
    ux, uy, uz = quintic(px - fx), quintic(py - fy), quintic(pz - fz)

    def lerp(a, b, t):
        return a + (b - a) * t
    n = {}
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                n[(dx, dy, dz)] = hashf(ix + dx, iy + dy, iz + dz, seed)
    a = lerp(lerp(n[0, 0, 0], n[1, 0, 0], ux), lerp(n[0, 1, 0], n[1, 1, 0], ux), uy)
    b = lerp(lerp(n[0, 0, 1], n[1, 0, 1], ux), lerp(n[0, 1, 1], n[1, 1, 1], ux), uy)
    return lerp(a, b, uz)


def fbm2(px, py, seed, fade):
    s = 0.5 + (noise2(px, py, seed) - 0.5) * fade[0]
    s = s + 0.5 * (0.5 + (noise2(px * 2.03 + 17.1, py * 2.03 + 17.1, seed + 1) - 0.5) * fade[1])
    s = s + 0.25 * (0.5 + (noise2(px * 4.11 + 41.7, py * 4.11 + 41.7, seed + 2) - 0.5) * fade[2])
    return s / 1.75


def fbm3(px, py, pz, seed):
    s = noise3(px, py, pz, seed)
    s = s + 0.5 * noise3(px * 2.03 + 17.1, py * 2.03 + 17.1, pz * 2.03 + 17.1, seed + 1)
    return s / 1.5


def octaves(size, px):
    cells = [size / k / np.maximum(px, 1e-4) for k in (1.0, 2.03, 4.11)]
    return [np.clip((c - 2.0) / 3.0, 0.0, 1.0) for c in cells]


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# ---- the falling sheet and the pool (Water.hlsli) ----------------------------------------------

def sheet_flow(across, d, t, drop, rain, seed, fadeA, fadeB, fadeD, full=True):
    v0 = 1.2 * (1.0 + 0.6 * rain)
    tau = (np.sqrt(v0 * v0 + 19.62 * d) - v0) / 9.81
    a = fbm2(across * 1.1, (tau - t) * 2.2, seed, fadeA)
    b = fbm2(across * 4.0, (tau * 1.6 - t) * 6.0, seed + 7, fadeB)
    kk = fbm2(across * 11.0, (tau * 1.3 - t) * 16.0, seed + 9, fadeD)
    h = 0.6 * a + 0.25 * b + 0.15 * kk
    if not full:
        return h, None
    to_foot = np.maximum(drop - d, 0.0)
    bottom = np.exp(-to_foot / np.maximum(4.0, 0.12 * drop))
    c = fbm3(across * 0.6, (d + t * 3.0) * 0.45, np.full_like(d, t * 0.35), seed + 13)
    c = np.where(bottom > 0.02, c, 0.5)
    col = noise2(across * 0.3, (tau - t) * 0.4, seed + 5)
    aer = 1.0 - np.exp(-d / (3.0 + 0.05 * drop))
    density = np.clip(0.5 + 1.2 * (a - 0.5) + 0.25 * (b - 0.5) + 0.35 * (col - 0.5) + 0.45 * (kk - 0.5), 0.0, 1.0)
    foam = np.clip(aer * (0.2 + 1.15 * smoothstep(0.1, 0.8, density)) + bottom * (0.45 + 0.6 * (c - 0.5)) +
                   0.2 * rain * aer, 0.0, 1.0)
    return h, foam


def falling_sheet(P, n, across, d, drop, seed, water, t, rain, px, params):
    """-> albedo, shading normal, gloss, foam, thin, water, veil (per pixel)."""
    flow, foam_k, ripple = params
    t = t * flow
    up = np.array([0.0, 1.0, 0.0])
    A = np.cross(up, n)
    A /= np.maximum(np.linalg.norm(A, axis=1, keepdims=True), 1e-6)
    F = np.cross(A, n)
    F = np.where(F[:, 1:2] > 0, -F, F)
    fadeA, fadeB, fadeD = octaves(0.9, px), octaves(0.25, px), octaves(0.09, px)
    h, foam = sheet_flow(across, d, t, drop, rain, seed, fadeA, fadeB, fadeD)
    e = np.maximum(0.04, px)
    hx0, _ = sheet_flow(across - e, d, t, drop, rain, seed, fadeA, fadeB, fadeD, False)
    hx1, _ = sheet_flow(across + e, d, t, drop, rain, seed, fadeA, fadeB, fadeD, False)
    hd0, _ = sheet_flow(across, np.maximum(d - e, 0.0), t, drop, rain, seed, fadeA, fadeB, fadeD, False)
    hd1, _ = sheet_flow(across, d + e, t, drop, rain, seed, fadeA, fadeB, fadeD, False)
    k = 0.06 * ripple / (2.0 * e)
    ns = n - A * ((hx1 - hx0) * k)[:, None] + F * ((hd1 - hd0) * k)[:, None]
    ns /= np.linalg.norm(ns, axis=1, keepdims=True)
    thin = np.clip(1.0 - smoothstep(0.15, 0.7, water), 0, 1) * 0.7 + 0.3 * np.exp(-d / 1.5)
    foam = np.clip(foam * (1.0 + (0.35 - 1.0) * np.clip(thin, 0, 1)) * foam_k, 0.0, 1.0)
    veil = np.exp(-np.maximum(drop - d, 0.0) / 3.0) * 0.55
    glassy = np.array([0.16, 0.21, 0.22])
    white = np.array([0.9, 0.93, 0.95])[None, :] * (0.8 + 0.2 * h)[:, None]
    albedo = glassy[None, :] + (white - glassy[None, :]) * foam[:, None]
    gloss = (1.0 - foam) * 0.9 + 0.1
    wm = smoothstep(0.35, 0.65, water + 0.3 * (h - 0.5))
    return albedo, ns, gloss, foam, np.clip(thin, 0, 1), wm, veil


def pool_flow(px_, pz_, fx, fz, land, drop, t, seed, fade):
    speed = 0.35 + (1.0 + 0.12 * np.sqrt(drop)) * np.exp(-land / 5.0)
    T = 2.0
    ph0, ph1 = (t / T) % 1.0, (t / T + 0.5) % 1.0
    w0 = 1.0 - abs(2.0 * ph0 - 1.0)
    w1 = 1.0 - w0
    c0x, c0z = px_ - fx * speed * ph0 * T, pz_ - fz * speed * ph0 * T
    c1x, c1z = px_ - fx * speed * ph1 * T + 5.3, pz_ - fz * speed * ph1 * T + 2.9
    streak = w0 * fbm2(c0x * 0.9, c0z * 0.9, seed + 21, fade) + w1 * fbm2(c1x * 0.9, c1z * 0.9, seed + 21, fade)
    ripple = w0 * fbm2(c0x * 2.5, c0z * 2.5, seed + 29, fade) + w1 * fbm2(c1x * 2.5, c1z * 2.5, seed + 29, fade)
    phase = (land - 0.9 * t) / 1.4 + 1.5 * streak
    wave = np.sin(6.2831853 * phase)
    decay = np.exp(-land / 6.0)
    ring = np.clip(0.5 + 0.5 * wave, 0, 1) ** 6 * decay
    boil = np.exp(-land / (1.0 + 0.05 * drop))
    churn = fbm3(px_ * 0.8, pz_ * 0.8, np.full_like(px_, t * 1.2), seed + 33)
    churn = np.where(boil > 0.02, churn, 0.5)
    foam = np.clip(boil * (0.55 + 0.9 * (churn - 0.5)) * 1.6 + ring * (0.45 + 0.8 * (streak - 0.5)) +
                   0.3 * np.clip(streak - 0.45, 0, 1) * np.exp(-land / 10.0), 0, 1)
    h = 0.5 * ripple + 0.35 * wave * decay + 0.4 * boil * churn
    return h, foam


def rain_rings(px_, pz_, t):
    cx, cz = np.floor(px_ / 0.5), np.floor(pz_ / 0.5)
    gx = np.zeros_like(px_)
    gz = np.zeros_like(px_)
    for k in range(4):
        ox, oz = k & 1, k >> 1
        ix, iz = (cx + ox).astype(np.int64), (cz + oz).astype(np.int64)
        zero = np.zeros_like(ix)
        centre_x = (ix + hashf(ix, iz, zero, 91)) * 0.5
        centre_z = (iz + hashf(ix, iz, zero, 92)) * 0.5
        age = ((t / 0.7 + hashf(ix, iz, zero, 93)) % 1.0) * 0.7
        dx, dz = px_ - centre_x, pz_ - centre_z
        r = np.sqrt(dx * dx + dz * dz)
        x = r - age * 0.6
        amp = np.exp(-age * 5.0) * np.exp(-x * x * 900.0) * np.cos(x * 120.0)
        inv = np.where(r > 1e-4, 1.0 / np.maximum(r, 1e-4), 0.0)
        gx += dx * inv * amp
        gz += dz * inv * amp
    return gx, gz


def plunge_pool(p_obj, n, land, shore, drop, seed, flow2, t, rain, px, params):
    flow, foam_k, ripple = params
    t = t * flow
    f = flow2 / np.maximum(np.linalg.norm(flow2, axis=1, keepdims=True), 1e-4)
    fade = octaves(0.6, px)
    X, Z = p_obj[:, 0], p_obj[:, 2]
    h, foam = pool_flow(X, Z, f[:, 0], f[:, 1], land, drop, t, seed, fade)
    e = np.maximum(0.05, px)
    hx, _ = pool_flow(X + e, Z, f[:, 0], f[:, 1], land + e * f[:, 0], drop, t, seed, fade)
    hz, _ = pool_flow(X, Z + e, f[:, 0], f[:, 1], land + e * f[:, 1], drop, t, seed, fade)
    gx, gz = (hx - h) / e * 0.05 * ripple, (hz - h) / e * 0.05 * ripple
    if rain > 0:
        rx, rz = rain_rings(X, Z, t / max(flow, 1e-3))
        gx, gz = gx + rx * 0.6 * rain, gz + rz * 0.6 * rain
    ns = n.copy()
    ns[:, 0] -= gx
    ns[:, 2] -= gz
    ns /= np.linalg.norm(ns, axis=1, keepdims=True)
    foam = np.clip(foam * foam_k, 0, 1)
    deep, shallow = np.array([0.018, 0.05, 0.055]), np.array([0.07, 0.11, 0.1])
    s = np.clip(1.0 - shore / 3.0, 0, 1)[:, None]
    water_col = deep + (shallow - deep) * s
    white = np.array([0.86, 0.9, 0.93])[None, :] * (0.85 + 0.15 * h)[:, None]
    albedo = water_col + (white - water_col) * foam[:, None]
    gloss = 1.0 - foam * 0.85
    veil = np.exp(-land / 2.5) * 0.4
    wm = np.clip(shore / 1.2 + 0.4 * (noise2(X * 1.7, Z * 1.7, seed + 51) - 0.5), 0, 1)
    return albedo, ns, gloss, foam, np.zeros_like(foam), wm, veil


# ---- lights -----------------------------------------------------------------------------------

LIGHTS = {
    # blend (0 = unlit original), sun / moon colour, ambient, rain, fog density, sky zenith, sky horizon
    "day": dict(blend=0.0, sun=np.array([1.0, 0.97, 0.9]), amb=np.array([0.4, 0.45, 0.55]), rain=0.0, fog=0.0008,
                zen=np.array([0.25, 0.42, 0.78]), hor=np.array([0.72, 0.8, 0.9])),
    "night": dict(blend=1.0, sun=np.array([0.11, 0.12, 0.16]), amb=np.array([0.03, 0.035, 0.055]), rain=0.0,
                  fog=0.0008, zen=np.array([0.01, 0.015, 0.03]), hor=np.array([0.03, 0.04, 0.06])),
    "rain": dict(blend=0.65, sun=np.array([0.3, 0.31, 0.33]), amb=np.array([0.42, 0.44, 0.47]), rain=1.0,
                 fog=0.004, zen=np.array([0.42, 0.44, 0.47]), hor=np.array([0.55, 0.57, 0.6])),
}


def sky(dirs, L):
    k = np.sqrt(np.clip(dirs[:, 1], 0.0, 1.0))[:, None]
    return L["hor"] + (L["zen"] - L["hor"]) * k


# ---- scene ------------------------------------------------------------------------------------

class Scene:
    def __init__(self, s, centre, radius):
        st, cnt = s.track_range()
        tri = s.indices[st:st + cnt].reshape(-1, 3)
        v = s.vertices
        P = v["pos"][tri].astype(np.float64)
        c = P.mean(axis=1)
        keep = (c[:, 0] - centre[0]) ** 2 + (c[:, 2] - centre[2]) ** 2 < radius * radius
        tri = tri[keep]
        self.P = P[keep]
        self.N = v["normal"][tri[:, 0]].astype(np.float64)
        self.UV = v["uv"][tri].astype(np.float64)
        self.col = v["color"][tri].astype(np.int64)  # per corner (water parameters)
        self.pattern = (v["pattern"][tri[:, 0]] & 0xFF).astype(np.int64)
        self.shade = ((v["pattern"][tri[:, 0]] >> 14) & 1).astype(bool)
        self.base = v["tex_base"][tri[:, 0]].astype(np.int64)
        self.size = v["tex_size"][tri[:, 0]].astype(np.int64)
        self.atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)
        self.s = s


def falls_of(s):
    st, cnt = s.track_range()
    tri = s.indices[st:st + cnt].reshape(-1, 3)
    pat = s.vertices["pattern"][tri[:, 0]] & 0xFF
    P = s.vertices["pos"][tri[pat == 10]].astype(np.float64)
    if not len(P):
        return None
    pool = s.vertices["pos"][tri[pat == 11]].astype(np.float64)
    n = s.vertices["normal"][tri[pat == 10][:, 0]].astype(np.float64)
    out = n[:, [0, 2]].sum(axis=0)
    out /= np.linalg.norm(out)
    lo = P.reshape(-1, 3)
    centre = np.array([lo[:, 0].mean(), lo[:, 1].min(), lo[:, 2].mean()])
    top = lo[:, 1].max()
    level = float(pool[:, :, 1].mean()) if len(pool) else centre[1]
    return dict(centre=centre, outward=np.array([out[0], 0.0, out[1]]), top=top, level=level)


def rasterise(sc, eye, target, W, H):
    """Visibility buffer: per pixel source triangle (-1 = sky), depth, barycentrics (perspective
    correct), the view ray."""
    f = target - eye
    f /= np.linalg.norm(f)
    r = np.cross([0.0, 1.0, 0.0], f)
    r /= np.linalg.norm(r)
    u = np.cross(f, r)
    fy = (H / 2.0) / math.tan(FOVY / 2.0)
    fx = fy
    rel = sc.P - eye
    cam = np.stack([rel @ r, rel @ u, rel @ f], 2)
    sel = (cam[:, :, 2] > NEAR).all(axis=1)  # previews: drop triangles crossing the near plane
    e1, e2 = sc.P[:, 1] - sc.P[:, 0], sc.P[:, 2] - sc.P[:, 0]
    nrm = np.cross(e1, e2)
    sel &= ((nrm * (eye - sc.P[:, 0])).sum(1) > 0) | (sc.pattern == 6) | (sc.pattern == 10)
    idx = np.nonzero(sel)[0]
    c = cam[idx]
    z = c[:, :, 2]
    sx = W / 2.0 + c[:, :, 0] / z * fx
    sy = H / 2.0 - c[:, :, 1] / z * fy
    x0 = np.clip(np.floor(sx.min(1)), 0, W).astype(np.int64)
    x1 = np.clip(np.ceil(sx.max(1)), 0, W).astype(np.int64)
    y0 = np.clip(np.floor(sy.min(1)), 0, H).astype(np.int64)
    y1 = np.clip(np.ceil(sy.max(1)), 0, H).astype(np.int64)
    bw, bh = x1 - x0, y1 - y0
    ok = (bw > 0) & (bh > 0) & (bw * bh < W * H * 4)
    area = np.where(ok, bw * bh, 0)
    zbuf = np.full(W * H, np.inf)
    tbuf = np.full(W * H, -1, np.int64)
    bbuf = np.zeros((W * H, 3))
    order = np.nonzero(ok)[0]
    k = 0
    while k < len(order):
        tot, j = 0, k
        while j < len(order) and (tot == 0 or tot + area[order[j]] <= 2_000_000):
            tot += area[order[j]]
            j += 1
        tris = order[k:j]
        k = j
        a = area[tris]
        tt = np.repeat(np.arange(len(tris)), a)
        off = np.arange(a.sum()) - np.repeat(np.cumsum(a) - a, a)
        T = tris[tt]
        pxi = x0[T] + off % bw[T]
        pyi = y0[T] + off // bw[T]
        qx, qy = pxi + 0.5, pyi + 0.5
        ax, ay, bx, by, cx, cy = sx[T, 0], sy[T, 0], sx[T, 1], sy[T, 1], sx[T, 2], sy[T, 2]
        den = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        with np.errstate(divide="ignore", invalid="ignore"):
            w0 = ((bx - qx) * (cy - qy) - (by - qy) * (cx - qx)) / den
            w1 = ((cx - qx) * (ay - qy) - (cy - qy) * (ax - qx)) / den
        w2 = 1.0 - w0 - w1
        inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (den != 0)
        T, pxi, pyi, w0, w1, w2 = T[inside], pxi[inside], pyi[inside], w0[inside], w1[inside], w2[inside]
        iz = w0 / z[T, 0] + w1 / z[T, 1] + w2 / z[T, 2]
        depth = 1.0 / iz
        b0, b1, b2 = w0 / z[T, 0] / iz, w1 / z[T, 1] / iz, w2 / z[T, 2] / iz
        S = idx[T]
        # Alpha test (pattern 6 / 10 holes: alpha 0).
        pat = sc.pattern[S]
        texd = (pat == 6) | (pat == 10)
        if texd.any():
            uv = sc.UV[S, 0] * b0[:, None] + sc.UV[S, 1] * b1[:, None] + sc.UV[S, 2] * b2[:, None]
            mu, mv = sc.size[S] & 0xFFFF, sc.size[S] >> 16
            tu = np.clip(np.floor(uv[:, 0] * (mu + 1) / 256.0), 0, mu).astype(np.int64)
            tv = np.clip(np.floor(uv[:, 1] * (mv + 1) / 256.0), 0, mv).astype(np.int64)
            addr = np.clip(sc.base[S] + tv * 256 + tu, 0, len(sc.atlas) - 1)
            hole = texd & (sc.atlas[addr, 3] < 128)
            keep = ~hole
            T, pxi, pyi, depth, b0, b1, b2, S = (T[keep], pxi[keep], pyi[keep], depth[keep], b0[keep], b1[keep],
                                                 b2[keep], S[keep])
        pix = pyi * W + pxi
        o = np.lexsort((depth, pix))
        pix, depth, S, b0, b1, b2 = pix[o], depth[o], S[o], b0[o], b1[o], b2[o]
        first = np.ones(len(pix), bool)
        first[1:] = pix[1:] != pix[:-1]
        pix, depth, S, b0, b1, b2 = pix[first], depth[first], S[first], b0[first], b1[first], b2[first]
        win = depth < zbuf[pix]
        zbuf[pix[win]] = depth[win]
        tbuf[pix[win]] = S[win]
        bbuf[pix[win]] = np.stack([b0[win], b1[win], b2[win]], 1)[:]
    xs = (np.arange(W) + 0.5 - W / 2.0) / fx
    ys = -(np.arange(H) + 0.5 - H / 2.0) / fy
    X, Y = np.meshgrid(xs, ys)
    rays = X.reshape(-1, 1) * r + Y.reshape(-1, 1) * u + f
    rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    return dict(t=tbuf, z=zbuf, b=bbuf, rays=rays, W=W, H=H, r=r, u=u, f=f, fy=fy, eye=eye)


def texel_rgb(sc, S, uv):
    mu, mv = sc.size[S] & 0xFFFF, sc.size[S] >> 16
    tu = np.clip(np.floor(uv[:, 0] * (mu + 1) / 256.0), 0, mu).astype(np.int64)
    tv = np.clip(np.floor(uv[:, 1] * (mv + 1) / 256.0), 0, mv).astype(np.int64)
    addr = np.clip(sc.base[S] + tv * 256 + tu, 0, len(sc.atlas) - 1)
    return sc.atlas[addr, :3].astype(np.float64) / 255.0


def water_texel(sc, S, uv):
    """Bilinear water share and rock colour (WaterTexel)."""
    mu, mv = sc.size[S] & 0xFFFF, sc.size[S] >> 16
    p0 = uv[:, 0] * (mu + 1) / 256.0 - 0.5
    p1 = uv[:, 1] * (mv + 1) / 256.0 - 0.5
    i0, j0 = np.floor(p0).astype(np.int64), np.floor(p1).astype(np.int64)
    fx, fy = p0 - i0, p1 - j0
    rgb = np.zeros((len(S), 3))
    cover = np.zeros(len(S))
    water = np.zeros(len(S))
    wsum = np.zeros(len(S))
    for ox in (0, 1):
        for oy in (0, 1):
            tu, tv = np.clip(i0 + ox, 0, mu), np.clip(j0 + oy, 0, mv)
            addr = np.clip(sc.base[S] + tv * 256 + tu, 0, len(sc.atlas) - 1)
            t = sc.atlas[addr].astype(np.float64)
            w = (fx if ox else 1 - fx) * (fy if oy else 1 - fy)
            a = t[:, 3]
            c = (a > 0.5).astype(np.float64)
            cover += w * c
            water += w * np.where((a > 0.5) & (a < 254.5), (255.0 - a) / 127.0, 0.0)
            rgb += t[:, :3] / 255.0 * (w * c)[:, None]
            wsum += w * c
    return rgb / np.maximum(wsum, 1e-4)[:, None], cover, water / np.maximum(cover, 1e-4)


def shade(sc, vb, t, light, sun_dir, params, fog_col, panorama):
    W, H = vb["W"], vb["H"]
    L = LIGHTS[light]
    out = np.zeros((W * H, 3))
    S = vb["t"]
    vis = S >= 0
    rays = vb["rays"]
    # Background: the painted panorama by day, the light's sky otherwise.
    if light == "day" and panorama is not None:
        out[~vis] = panorama.reshape(-1, 3)[~vis] / 255.0
    else:
        out[~vis] = sky(rays[~vis], L)
    idx = np.nonzero(vis)[0]
    Sv = S[idx]
    b = vb["b"][idx]
    P = sc.P[Sv, 0] * b[:, 0:1] + sc.P[Sv, 1] * b[:, 1:2] + sc.P[Sv, 2] * b[:, 2:3]
    uv = sc.UV[Sv, 0] * b[:, 0:1] + sc.UV[Sv, 1] * b[:, 1:2] + sc.UV[Sv, 2] * b[:, 2:3]
    n = sc.N[Sv].copy()
    v = vb["eye"] - P
    dist = np.linalg.norm(v, axis=1)
    v /= np.maximum(dist, 1e-4)[:, None]
    n = np.where(((n * v).sum(1) < 0)[:, None], -n, n)
    pat = sc.pattern[Sv]
    colc = sc.col[Sv]  # (k, 3) per corner
    def chan(sh):
        c = ((colc >> sh) & 255).astype(np.float64) / 255.0
        return (c * b).sum(1)
    base = np.zeros((len(idx), 3))
    tex = (pat == 5) | (pat == 6)
    base[tex] = texel_rgb(sc, Sv[tex], uv[tex])
    flat = ~tex & (pat != 10) & (pat != 11)
    base[flat] = np.stack([(colc[flat, 0] >> s) & 255 for s in (0, 8, 16)], 1) / 255.0
    plant = sc.shade[Sv] & tex
    base[plant] *= np.stack([(colc[plant, 0] >> s) & 255 for s in (0, 8, 16)], 1) / 255.0
    lit_model = L["amb"] * (0.8 + 0.2 * n[:, 1:2]) + L["sun"] * smoothstep(0.0, 0.25, n @ sun_dir)[:, None]
    lit = base + (base * lit_model - base) * L["blend"]
    px = dist * (2.0 * math.tan(FOVY / 2.0) / H) * 0.7
    for kind in (10, 11):
        m = pat == kind
        if not m.any():
            continue
        Pm, nm, uvm = P[m], n[m], uv[m]
        seed = ((colc[m, 0] >> 24) & 63).astype(np.uint32)
        if kind == 10:
            rock, cover, water = water_texel(sc, Sv[m], uvm)
            d, drop = chan(0)[m] * 80.0, np.maximum(chan(8)[m] * 80.0, 1.0)
            across = uvm[:, 0] * chan(16)[m] * 0.5
            alb, ns, gloss, foam, thin, wm, veil = falling_sheet(Pm, nm, across, d, drop, seed, water, t, L["rain"],
                                                                 px[m], params)
            wet_rock = smoothstep(0.0, 0.5, water) * 0.45 + veil * 0.4
            baseW = rock * (1.0 - 0.45 * np.clip(wet_rock, 0, 1))[:, None] + (alb - rock * (1.0 - 0.45 * np.clip(
                wet_rock, 0, 1))[:, None]) * wm[:, None]
            share = wm
        else:
            land, shore, drop = chan(0)[m] * 32.0, chan(8)[m] * 8.0, chan(16)[m] * 80.0
            flow2 = uvm
            alb, ns, gloss, foam, thin, wm, veil = plunge_pool(Pm, nm, land, shore, drop, seed, flow2, t, L["rain"],
                                                               px[m], params)
            baseW = alb
            share = np.ones(len(alb))
            # Open edges, dithered (a blend in the preview): the floor shows through.
        nsh = nm + (ns - nm) * share[:, None]
        nsh /= np.linalg.norm(nsh, axis=1, keepdims=True)
        key = np.array([0.0, 1.0, 0.0]) if (L["blend"] > 0.5 and sun_dir[1] < 0) else sun_dir
        relief = np.clip(1.0 + 0.6 * (nsh @ key - nm @ key), 0.6, 1.3)
        if kind == 10:
            wr = rock * (1.0 - 0.45 * np.clip(wet_rock, 0, 1))[:, None]
            baseW = wr + (alb * relief[:, None] - wr) * wm[:, None]
        else:
            baseW = alb * relief[:, None]
        lm = L["amb"] * (0.8 + 0.2 * nsh[:, 1:2]) + L["sun"] * smoothstep(0.0, 0.25, nsh @ sun_dir)[:, None]
        litW = baseW + (baseW * lm - baseW) * L["blend"]
        sun_light = np.array([1.0, 0.97, 0.9]) + (L["sun"] - np.array([1.0, 0.97, 0.9])) * L["blend"]
        back = np.clip(-(nm @ sun_dir), 0, 1)
        litW += sun_light[None, :] * ((0.35 * thin + 0.25 * foam) * back * back * share * (1 - 0.5 * L["blend"]))[:, None]
        vv = v[m]
        fres = 0.02 + 0.98 * (1.0 - np.clip((nsh * vv).sum(1), 0, 1)) ** 5
        rdir = -vv + 2.0 * (nsh * vv).sum(1, keepdims=True) * nsh
        refl = sky(rdir, L)
        glint = np.clip(rdir @ sun_dir, 0, 1) ** 900 * 40.0 * gloss
        refl = refl + np.array([1.0, 0.95, 0.85]) * (glint * (1.0 if light == "day" else 0.15 if light == "night" else 0.3))[:, None]
        kf = np.clip(fres * gloss * share, 0, 1)[:, None]
        litW = litW + (refl - litW) * kf
        mist_light = (np.array([1.0, 1.0, 1.0]) + (L["amb"] * 0.9 + L["sun"] * 0.4 - 1.0) * L["blend"]) * \
            np.array([0.86, 0.89, 0.92])
        litW = litW + (mist_light - litW) * (veil * (1.0 if kind == 10 else 0.6))[:, None]
        if kind == 11:
            # The open edge: blended over the floor colour (the engine dithers it).
            under = np.array([0.25, 0.28, 0.22]) * (1.0 if L["blend"] == 0 else 0.3)
            litW = under + (litW - under) * wm[:, None]
        lit[m] = litW
    fk = (1.0 - np.exp(-dist * L["fog"]))[:, None]
    fogc = fog_col if light == "day" else L["hor"]
    lit = lit * (1 - fk) + fogc * fk
    out[idx] = lit
    return np.clip(out.reshape(H, W, 3), 0, 1)


# ---- mist (src/Effects.cpp EmitFall, simplified air: wind + drag + rise) ------------------------

class Mist:
    def __init__(self, fall, seed=1):
        self.rng = np.random.default_rng(seed)
        self.f = fall
        self.p = []   # [pos, vel, age, life, size0, sizeMax, tau, alpha, kind]
        self.drops = []

    def step(self, dt, wind, rain=0.0):
        f, rng = self.f, self.rng
        drop = max(f["drop"], 1.0)
        flow = np.clip(math.sqrt(drop / 20.0) * (f["width"] / 10.0), 0.3, 4.0)
        k = 1.0 + 0.6 * rain
        big = np.clip(math.sqrt(drop / 30.0), 0.6, 1.5)
        out, along = f["outward"], np.array([f["outward"][2], 0.0, -f["outward"][0]])
        up = np.array([0.0, 1.0, 0.0])
        for kind, rate in (("mist", (4 + 3 * flow)), ("spray", (8 + 6 * flow)), ("drop", (20 + 15 * flow))):
            n = rng.poisson(rate * k * dt)
            for _ in range(n):
                l = f["landing"][rng.integers(len(f["landing"]))]
                if kind == "mist":
                    pos = l + along * rng.uniform(-0.6, 0.6) + out * rng.uniform(0.2, 1.5) + up * rng.uniform(0.2, 1.2)
                    vel = out * rng.uniform(1.0, 3.5) * (0.6 + 0.06 * drop) + up * rng.uniform(0.8, 2.5) + rng.normal(0, 0.35, 3)
                    self.p.append([pos, vel, 0.0, rng.uniform(4.5, 7.5), rng.uniform(0.8, 1.6) * big,
                                   rng.uniform(4.0, 7.0) * big, rng.uniform(1.2, 2.2), rng.uniform(0.16, 0.26), 3])
                elif kind == "spray":
                    pos = l + along * rng.uniform(-0.5, 0.5) + out * rng.uniform(0, 0.8) + up * rng.uniform(0, 0.6)
                    vel = out * rng.uniform(2, 6) + up * rng.uniform(2, 5) + rng.normal(0, 0.6, 3)
                    self.p.append([pos, vel, 0.0, rng.uniform(0.9, 1.6), rng.uniform(0.5, 0.9) * big,
                                   rng.uniform(1.6, 2.8) * big, rng.uniform(0.3, 0.5), rng.uniform(0.3, 0.42), 1])
                else:
                    pos = l + along * rng.uniform(-0.6, 0.6) + up * 0.2
                    vel = out * rng.uniform(1.5, 7) + up * rng.uniform(3, 9) + along * rng.uniform(-1.5, 1.5)
                    self.drops.append([pos, vel, 0.0, rng.uniform(0.015, 0.04), rng.uniform(0.5, 0.85)])
        alive = []
        for q in self.p:
            pos, vel, age, life, s0, s1, tau, a, kind = q
            age += dt
            size = s0 + (s1 - s0) * (1 - math.exp(-age / tau))
            kk = 1 - math.exp(-((0.8 + 0.15 * size) if kind == 3 else (2.5 + 0.5 * size)) * dt)
            vel = vel + (wind - vel) * kk
            vel = vel + up * ((0.35 if kind == 3 else -2.0) * dt)
            pos = pos + vel * dt
            floor = f["level"] + 0.22 * size
            if pos[1] < floor:
                pos = pos.copy()
                pos[1] = floor
                vel[1] = max(vel[1], 0.0)
            if age < life:
                alive.append([pos, vel, age, life, s0, s1, tau, a, kind])
        self.p = alive
        dalive = []
        for d in self.drops:
            pos, vel, age, w, a = d
            age += dt
            vel = vel + (wind - vel) * (1 - math.exp(-0.7 * dt)) - up * 9.81 * dt
            pos = pos + vel * dt
            if age < 2.5 and pos[1] >= f["level"]:
                dalive.append([pos, vel, age, w, a])
        self.drops = dalive

    def splat(self, img, vb, sun_dir, light, rainbow=True):
        """Puffs as soft discs (back to front, soft against the depth), droplets as dots."""
        L = LIGHTS[light]
        W, H = vb["W"], vb["H"]
        eye, r, u, f, fy = vb["eye"], vb["r"], vb["u"], vb["f"], vb["fy"]
        zb = vb["z"].reshape(H, W)
        ys, xs = np.mgrid[0:H, 0:W]
        items = []
        for pos, vel, age, life, s0, s1, tau, a, kind in self.p:
            size = s0 + (s1 - s0) * (1 - math.exp(-age / tau))
            rel = pos - eye
            z = rel @ f
            if z < NEAR + size * 0.5:
                continue
            life01 = min(age / life, 1.0)
            fade_in = float(smoothstep(0.0, 0.6 if kind == 3 else 0.03, age))
            fade_out = 1.0 - float(smoothstep(0.45, 1.0, life01))
            dil = (s0 / size) ** (0.3 if kind == 3 else 0.45)
            items.append((z, rel, size, a * fade_in * fade_out * dil, kind))
        items.sort(key=lambda q: -q[0])
        sun_light = np.array([1.0, 0.97, 0.9]) + (L["sun"] - np.array([1.0, 0.97, 0.9])) * L["blend"]
        amb = np.array([0.55, 0.6, 0.68]) * (1 - L["blend"]) + L["amb"] * 1.4 * L["blend"]
        for z, rel, size, a, kind in items:
            cx = W / 2.0 + (rel @ r) / z * fy
            cy = H / 2.0 - (rel @ u) / z * fy
            rad = size / z * fy
            x0, x1 = int(max(cx - rad, 0)), int(min(cx + rad + 1, W))
            y0, y1 = int(max(cy - rad, 0)), int(min(cy + rad + 1, H))
            if x0 >= x1 or y0 >= y1:
                continue
            dx = (xs[y0:y1, x0:x1] - cx) / max(rad, 1e-3)
            dy = (ys[y0:y1, x0:x1] - cy) / max(rad, 1e-3)
            prof = np.exp(-3.0 * (dx * dx + dy * dy)) * (dx * dx + dy * dy < 1.0)
            soft = np.clip((zb[y0:y1, x0:x1] - z) / (0.25 * size + 0.05), 0, 1)
            alpha = np.clip(a * prof * soft * 1.6, 0, 1)
            view = rel / np.linalg.norm(rel)
            ct = float(view @ sun_dir)
            g = 0.7
            hg = (1 - g * g) / (1 + g * g - 2 * g * ct) ** 1.5
            c = np.array([0.94, 0.955, 0.97]) * (sun_light * 0.55 * min(0.75 + 0.35 * (hg - 0.75), 5.0) + amb)
            col = np.broadcast_to(c, alpha.shape + (3,)).copy()
            if kind == 3 and rainbow and light == "day":
                # Per pixel view direction: the rainbow (Effects.hlsl Rainbow).
                pxd = (xs[y0:y1, x0:x1] + 0.5 - W / 2.0) / fy
                pyd = -(ys[y0:y1, x0:x1] + 0.5 - H / 2.0) / fy
                d = pxd[..., None] * r + pyd[..., None] * u + f
                d /= np.linalg.norm(d, axis=-1, keepdims=True)
                col += rainbow_rgb(d, sun_dir) * sun_light * 0.3 * float(smoothstep(0.0, 0.08, sun_dir[1]))
            img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - alpha[..., None]) + col * alpha[..., None]
        for pos, vel, age, w, a in self.drops:
            rel = pos - eye
            z = rel @ f
            if z < NEAR:
                continue
            cx = int(W / 2.0 + (rel @ r) / z * fy)
            cy = int(H / 2.0 - (rel @ u) / z * fy)
            if 0 <= cx < W and 0 <= cy < H and z < zb[cy, cx] + 0.03:
                aa = a * min(1.0, w / z * fy / 1.5) * 0.8
                img[cy, cx] = img[cy, cx] * (1 - aa) + np.clip(sun_light * 0.9 + amb * 0.5, 0, 1.2) * aa
        return img


def rainbow_spectrum(s):
    r = smoothstep(0.45, 0.85, s) + 0.3 * (1.0 - smoothstep(0.0, 0.15, s))
    g = np.clip(1.0 - np.abs(s - 0.55) / 0.3, 0, 1)
    b = 1.0 - smoothstep(0.15, 0.5, s)
    win = smoothstep(-0.15, 0.05, s) * (1.0 - smoothstep(0.95, 1.15, s))
    return np.stack([r, g, b], -1) * win[..., None]


def rainbow_rgb(d, sun_dir):
    ang = np.degrees(np.arccos(np.clip(d @ (-sun_dir), -1, 1)))
    out = rainbow_spectrum((ang - 40.6) / 1.8) + 0.42 * rainbow_spectrum((53.5 - ang) / 3.0)
    return np.where(((ang >= 39.0) & (ang <= 55.0))[..., None], out, 0.0)


def landing_of(sc, fall):
    """Landing points along the foot (as FindWaterfalls): the lowest water per metre."""
    m = sc.pattern == 10
    P = sc.P[m]
    pts = P.reshape(-1, 3)
    out = fall["outward"]
    along = np.array([out[2], 0.0, -out[0]])
    a = pts @ along
    bins = np.floor(a).astype(np.int64)
    low = pts[:, 1].min()
    land = []
    for bidx in np.unique(bins):
        q = pts[bins == bidx]
        k = np.argmin(q[:, 1])
        if q[k, 1] <= low + 1.5:
            land.append(np.array([q[k, 0], fall["level"], q[k, 2]]) + out * 0.5)
    if len(land) < 2:  # few corners: sample along the bottom edge
        lo = pts[pts[:, 1] <= low + 1.5]
        t = np.linspace(0, 1, 12)
        a0, a1 = lo[np.argmin(lo @ along)], lo[np.argmax(lo @ along)]
        land = [a0 + (a1 - a0) * s for s in t]
        land = [np.array([p[0], fall["level"], p[2]]) + out * 0.5 for p in land]
    return np.array(land), float(a.max() - a.min())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scrm")
    ap.add_argument("out")
    ap.add_argument("--times", default="0,0.15,0.3,0.45")
    ap.add_argument("--light", default="day")
    ap.add_argument("--size", default="640x360")
    ap.add_argument("--views", default="road,base,above")
    ap.add_argument("--gif", action="store_true")
    ap.add_argument("--sun", default="0.45,0.55,-0.70")
    ap.add_argument("--no-mist", action="store_true")
    ap.add_argument("--radius", type=float, default=260.0)
    ap.add_argument("--flow", type=float, default=1.0)
    ap.add_argument("--foam", type=float, default=1.0)
    ap.add_argument("--ripple", type=float, default=1.0)
    ap.add_argument("--eye", help="x:y:z of a view named 'custom' (with --target)")
    ap.add_argument("--target", help="x:y:z the custom view looks at")
    a = ap.parse_args()
    W, H = (int(v) for v in a.size.split("x"))
    times = [float(v) for v in a.times.replace(":", ",").split(",")]
    lights = ["day", "night", "rain"] if a.light == "all" else a.light.replace(":", ",").split(",")
    sun_dir = np.array([float(v) for v in a.sun.replace(":", ",").split(",")])
    sun_dir /= np.linalg.norm(sun_dir)
    os.makedirs(a.out, exist_ok=True)
    s = load_scrm(a.scrm)
    fall = falls_of(s)
    if fall is None:
        raise SystemExit("no waterfall (pattern 10) in %s" % a.scrm)
    sc = Scene(s, fall["centre"], a.radius)
    land, width = landing_of(sc, fall)
    fall.update(landing=land, width=width, drop=fall["top"] - fall["level"])
    c, out = fall["centre"], fall["outward"]
    along = np.array([out[2], 0.0, -out[0]])
    h = fall["top"] - fall["level"]
    base = np.array([c[0], fall["level"], c[2]])
    views = {
        # from far in front, at eye height (the road side), the whole fall
        "road": (base + out * (1.25 * h + 20.0) + along * 0.15 * h + np.array([0, 2.0, 0]),
                 base + np.array([0, 0.45 * h, 0])),
        # in front of the foot, a little above the pool: the pool, the spray, the lower fall
        "base": (base + out * (0.45 * h + 6.0) + np.array([0, 0.18 * h + 2.0, 0]), base + np.array([0, 0.12 * h, 0])),
        # close to the falls at half their height: the flow itself
        "close": (base + out * (0.35 * h + 4.0) + np.array([0, 0.55 * h, 0]), base + np.array([0, 0.5 * h, 0])),
        # high above, looking down at the pool
        "above": (base + out * 0.6 * h + np.array([0, 0.9 * h, 0]), base + out * 3.0),
    }
    if a.eye and a.target:
        views["custom"] = (np.array([float(v) for v in a.eye.replace(",", ":").split(":")]),
                           np.array([float(v) for v in a.target.replace(",", ":").split(":")]))
    print("fall: centre (%.1f, %.1f, %.1f), drop %.1f m, width %.1f m, pool %.2f m, %d landing points, facing (%.2f, %.2f)"
          % (c[0], c[1], c[2], fall["drop"], width, fall["level"], len(land), out[0], out[2]))
    params = (a.flow, a.foam, a.ripple)
    fog_col = np.array(s.fog, np.float64)
    if fog_col.max() > 1.0:
        fog_col = fog_col / 255.0
    import cpu_view
    for name in a.views.replace(":", ",").split(","):
        eye, tgt = views[name]
        vb = rasterise(sc, eye, tgt, W, H)

        def dirs(vb=vb):
            return vb["rays"].reshape(H, W, 3)
        pano = cpu_view.sky_image(s, W, H, dirs) if s.sky_row else None
        for light in lights:
            mist = None if a.no_mist else Mist(fall)
            wind = np.array([1.1, 0.0, 0.5])
            frames = []
            tprev = 0.0
            if mist is not None:  # warm the mist up for 8 s before the first frame
                for _ in range(80):
                    mist.step(0.1, wind, LIGHTS[light]["rain"])
            for t in times:
                if mist is not None:
                    steps = max(1, int(round((t - tprev) / 0.05)))
                    for _ in range(steps if t > tprev else 0):
                        mist.step((t - tprev) / steps, wind, LIGHTS[light]["rain"])
                tprev = t
                img = shade(sc, vb, t, light, sun_dir, params, fog_col, pano)
                if mist is not None:
                    img = mist.splat(img, vb, sun_dir, light)
                frames.append((np.clip(img, 0, 1) * 255).astype(np.uint8))
            strip = np.concatenate(frames, axis=1)
            p = os.path.join(a.out, "%s_%s.png" % (name, light))
            Image.fromarray(strip).save(p)
            print(p)
            if a.gif:
                g = os.path.join(a.out, "%s_%s.gif" % (name, light))
                ims = [Image.fromarray(f) for f in frames]
                step = (times[1] - times[0]) if len(times) > 1 else 0.1
                ims[0].save(g, save_all=True, append_images=ims[1:], duration=int(step * 1000), loop=0)
                print(g)
        if mist is not None and "day" in lights:
            img = shade(sc, vb, times[-1], "day", sun_dir, params, fog_col, pano)
            no = (np.clip(img, 0, 1) * 255).astype(np.uint8)
            m = Mist(fall)
            for _ in range(120):
                m.step(0.1, np.array([1.1, 0.0, 0.5]))
            with_m = (np.clip(m.splat(img.copy(), vb, sun_dir, "day"), 0, 1) * 255).astype(np.uint8)
            p = os.path.join(a.out, "mist_%s.png" % name)
            Image.fromarray(np.concatenate([no, with_m], axis=1)).save(p)
            print(p, "(%d puffs, %d droplets)" % (len(m.p), len(m.drops)))


if __name__ == "__main__":
    main()
