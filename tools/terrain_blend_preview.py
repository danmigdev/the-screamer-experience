r"""CPU previews of the terrain blend (no GPU): a numpy port of Scene.hlsl's TerrainBlend (mask,
noise, looks, rain) on a small z-buffered rasteriser with the HD textures (trilinear-ish: the mip
of the pixel's footprint, bilinear), the original unlit look and the engine's fog.

    python tools\terrain_blend_preview.py TRACK.scrm --out DIR [--hd STEM] [--name NAME]
        [--auto STYLE[,N]]            views where the style blends most (dust, worn, patchy, snow)
        [--chase LINE:S]...           chase camera at s metres along racing line LINE
        [--top X,Z,SIZE]...           orthographic view from above, SIZE metres across
        [--size WxH] [--rain 0..1] [--both-weathers] [--share-map]
Each view is written as NAME_<view>.png: before (blend off) | after, with labels; --share-map
adds a third panel with the share (red) and the layer's style (hue). STEM: the HD pack
(<STEM>_hd.png / .bin), default next to the track. Outputs derive from the game data: keep them
under work\.
"""

import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
from PIL import Image, ImageDraw

import terrain_blend as tb

Image.MAX_IMAGE_PIXELS = None
FOVY = math.radians(62.0)
NEAR, FAR = 0.3, 1500.0
FOG_DENSITY = 0.0008


# ----------------------------------------------------------------------------------------------
# Shader port (Scene.hlsl): hashes, noise, mask, looks

def hashu(x):
    x = np.asarray(x, np.uint32).copy()
    x ^= x >> np.uint32(16)
    x *= np.uint32(0x7FEB352D)
    x ^= x >> np.uint32(15)
    x *= np.uint32(0x846CA68B)
    x ^= x >> np.uint32(16)
    return x


def hash01(x):
    return (hashu(x) >> np.uint32(8)).astype(np.float64) * (1.0 / 16777216.0)


def _u32(a):
    return (np.asarray(a, np.int64) & 0xFFFFFFFF).astype(np.uint32)


def lattice(cx, cz, seed):
    a = _u32(cx) * np.uint32(0x8DA6B343)
    b = hashu(_u32(cz) * np.uint32(0xD8163841) + np.asarray(seed, np.uint32))
    return hash01(a ^ b)


def value(p, seed):
    i = np.floor(p)
    f = p - i
    u = f * f * (3.0 - 2.0 * f)
    cx, cz = i[..., 0].astype(np.int64), i[..., 1].astype(np.int64)
    a, b = lattice(cx, cz, seed), lattice(cx + 1, cz, seed)
    c, d = lattice(cx, cz + 1, seed), lattice(cx + 1, cz + 1, seed)
    return (a + (b - a) * u[..., 0]) * (1 - u[..., 1]) + (c + (d - c) * u[..., 0]) * u[..., 1]


def fbm(p, fp, seed):
    n = 0.0
    for k, (size, wt) in enumerate(zip((7.0, 2.6, 0.95, 0.35), (0.42, 0.30, 0.18, 0.10))):
        s = (np.asarray(seed, np.uint64) + np.uint64(k) * np.uint64(0x9E3779B9)) & np.uint64(0xFFFFFFFF)
        v = value(p / size + k * 17.13, s.astype(np.uint32))
        w = np.clip((size / fp - 2.0) / 3.0, 0.0, 1.0)
        n = n + wt * (0.5 + (v - 0.5) * w)
    return n


def mask(c, t, soft):
    return np.clip((c - np.clip(t, 0.15, 0.85)) / soft + 0.5, 0.0, 1.0)


def lum3(c):
    return c[..., 0] * 0.3 + c[..., 1] * 0.59 + c[..., 2] * 0.11


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def terrain_blend(own, nbr, share, L, p, fp, fws):
    """Scene.hlsl TerrainBlend for pixels of one layer. own, nbr: (n, 3) 0..1; share, fp, fws:
    (n,); L: layer dict (terrain_blend.read_blnd); p: (n, 2) object xz. Returns (rgb, dust)."""
    nbr_cover = bool(L["flags"] & tb.FLAG_NBR_COVER)
    s = np.clip(share, 0, 1)
    c = s if nbr_cover else 1.0 - s
    nm = np.array(L["nbr_mean"], float) / 255.0
    om = np.array(L["own_mean"], float) / 255.0
    B, C = (own, nbr) if nbr_cover else (nbr, own)
    Bm, Cm = (om, nm) if nbr_cover else (nm, om)
    hB = lum3(B) - lum3(Bm[None])
    hC = lum3(C) - lum3(Cm[None])
    soft = np.clip(2.5 * fws, 0.08, 0.3)
    a, b = min(L["own_class"], L["nbr_class"]), max(L["own_class"], L["nbr_class"])
    seed = np.uint32((0x51ED27 + a * 977 + b * 131) & 0xFFFFFFFF)
    n = fbm(p, fp, seed)
    n2 = fbm(p * 1.7 + 31.7, fp, np.uint32(int(seed) ^ 0xA511E9B3))
    dust = np.zeros(len(s))
    st = L["style"]
    if st == 1:
        wind = 0.7 + 0.5 * value(p / 11.0, np.uint32(int(seed) ^ 0x1234567))
        k = np.clip(smoothstep(0.0, 0.55, c) * wind, 0, 1) * 0.88
        dust_col = (Cm[None] + (C - Cm[None]) * 0.3) * 0.97
        dusty = B + (dust_col + (B - Bm[None]) * 0.2 - B) * k[:, None]
        grain_w = np.clip((0.12 / fp - 2.0) / 3.0, 0, 1)
        grain = 1.0 + (0.9 + 0.2 * value(p / 0.12, np.uint32(int(seed) ^ 0x2468ACE)) - 1.0) * grain_w
        d0 = (Cm[None] + (C - Cm[None]) * 0.35) * grain[:, None]
        drift = d0 + (C - d0) * smoothstep(0.75, 1.0, c)[:, None]
        m = mask(c, 0.5 + 1.5 * (n - 0.5) + 1.5 * hB - 0.4 * hC, np.maximum(soft, 0.12))
        r = dusty + (drift - dusty) * m[:, None]
        dust = np.maximum(k, m)
    elif st == 2:
        lc = np.clip(lum3(C) / max(float(lum3(Cm[None])[0]), 0.05), 0.6, 1.4)
        soil = np.array([0.33, 0.27, 0.20])[None] * (lc * (0.85 + 0.3 * n2))[:, None]
        md = mask(c, 0.3 + 1.2 * (n2 - 0.5), soft)
        mg = mask(c, 0.66 + 1.2 * (n - 0.5) - 1.5 * hC, soft)
        edge = B * (1.0 - 0.3 * smoothstep(0.05, 0.3, c) * smoothstep(0.45, 0.65, n))[:, None]
        r1 = edge + (soil - edge) * md[:, None]
        r = r1 + (C - r1) * mg[:, None]
        dust = 0.5 * md * (1.0 - mg)
    elif st == 4:
        m = mask(c, 0.5 + 1.5 * (n - 0.5) - 1.2 * (hC - hB), soft)
        band = np.clip(1.0 - np.abs(c - 0.5) * 1.6, 0, 1)
        wetB = B * (1.0 - 0.35 * smoothstep(0.0, 0.5, c))[:, None]
        slush = C * np.array([0.78, 0.80, 0.84])[None] + (Bm[None] * 0.55 + 0.1 - C * np.array([0.78, 0.80, 0.84])[None]) * 0.3
        top = C + (slush - C) * (band * 0.55)[:, None]
        r = wetB + (top - wetB) * m[:, None]
    else:
        m = mask(c, 0.5 + 1.6 * (n - 0.5) - 1.5 * (hC - hB), soft)
        r = (B + (C - B) * m[:, None]) * (1.0 - 0.4 * m * (1.0 - m))[:, None]
    return r, dust


def terrain_like(c):
    mx = c.max(-1)
    mn = c.min(-1)
    chroma = mx - mn
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    cr = np.maximum(chroma, 1e-6)
    hue = np.where(mx == r, 60.0 * (g - b) / cr, np.where(mx == g, 60.0 * (2.0 + (b - r) / cr), 60.0 * (4.0 + (r - g) / cr)))
    green = smoothstep(62.0, 75.0, hue) * (1.0 - smoothstep(165.0, 180.0, hue))
    soil = smoothstep(12.0, 22.0, hue) * (1.0 - smoothstep(50.0, 58.0, hue)) * (1.0 - smoothstep(0.7, 0.85, mx))
    return np.where(chroma < 0.04, 0.0, smoothstep(0.04, 0.12, chroma) * np.maximum(green, soil))


# ----------------------------------------------------------------------------------------------
# Textures

class Textures:
    def __init__(self, tr, hd_stem):
        self.atlas = tr.atlas.astype(np.float64) / 255.0  # (n, 4) linear texel addresses
        self.rects = {}
        self.levels = []
        if hd_stem and os.path.exists(hd_stem + "_hd.bin") and os.path.exists(hd_stem + "_hd.png"):
            b = open(hd_stem + "_hd.bin", "rb").read()
            ver, _scale, w, h, count = struct.unpack_from("<5I", b, 4)
            rec = 28 if ver >= 2 else 24
            for i in range(count):
                base, size, x, y, rw, rh = struct.unpack_from("<6I", b, 24 + rec * i)
                self.rects[(base, size)] = (x, y, rw, rh)
            img = np.asarray(Image.open(hd_stem + "_hd.png").convert("RGB"), np.uint8)
            self.levels.append(img)
            for _ in range(4):
                a = self.levels[-1].astype(np.uint16)
                hh, ww = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
                a = a[:hh, :ww]
                self.levels.append(((a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2] + 2) // 4).astype(np.uint8))

    def hd(self, key):
        return self.rects.get(key)

    def sample_hd(self, rect, uv, texels_per_px):
        """Bilinear in the mip of the footprint, clamped inside the rectangle. uv (n, 2) in 0..256
        units; texels_per_px (n,) HD texels per pixel."""
        x0, y0, rw, rh = rect
        lod = np.clip(np.floor(np.log2(np.maximum(texels_per_px, 1e-6)) + 0.5), 0, 4).astype(int)
        out = np.zeros((len(uv), 3))
        for l in np.unique(lod):
            m = lod == l
            img = self.levels[l]
            sc = 0.5 ** l
            px = np.clip(uv[m] / 256.0 * np.array([rw, rh]), 0.5, np.array([rw, rh]) - 0.5)
            fx = (x0 + px[:, 0]) * sc - 0.5
            fy = (y0 + px[:, 1]) * sc - 0.5
            ix, iy = np.floor(fx).astype(int), np.floor(fy).astype(int)
            ax, ay = fx - ix, fy - iy
            ix = np.clip(ix, 0, img.shape[1] - 2)
            iy = np.clip(iy, 0, img.shape[0] - 2)
            c00 = img[iy, ix].astype(float)
            c10 = img[iy, ix + 1].astype(float)
            c01 = img[iy + 1, ix].astype(float)
            c11 = img[iy + 1, ix + 1].astype(float)
            out[m] = ((c00 * (1 - ax)[:, None] + c10 * ax[:, None]) * (1 - ay)[:, None] +
                      (c01 * (1 - ax)[:, None] + c11 * ax[:, None]) * ay[:, None]) / 255.0
        return out

    def sample_atlas(self, base, size, uv):
        mu = (size & 0xFFFF).astype(np.int64)
        mv = (size >> 16).astype(np.int64)
        u = np.clip(np.floor(uv[:, 0] * (mu + 1) / 256.0), 0, mu).astype(np.int64)
        v = np.clip(np.floor(uv[:, 1] * (mv + 1) / 256.0), 0, mv).astype(np.int64)
        a = np.clip(base.astype(np.int64) + v * 256 + u, 0, len(self.atlas) - 1)
        return self.atlas[a]


# ----------------------------------------------------------------------------------------------
# Raster: triangle id and perspective-correct barycentrics per pixel

class Camera:
    def __init__(self, eye, fwd, W, H, ortho=None):
        self.eye = np.asarray(eye, float)
        f = np.asarray(fwd, float)
        f /= np.linalg.norm(f)
        up0 = np.array([0.0, 1.0, 0.0]) if abs(f[1]) < 0.99 else np.array([0.0, 0.0, 1.0])
        r = np.cross(up0, f)
        r /= np.linalg.norm(r)
        u = np.cross(f, r)
        self.R = np.stack([r, u, f])
        self.W, self.H, self.ortho = W, H, ortho
        self.focal = H / 2.0 / math.tan(FOVY / 2.0)

    def view(self, P):
        return (P - self.eye) @ self.R.T

    def screen(self, Q):
        if self.ortho:
            s = self.H / self.ortho
            return Q[..., 0] * s + self.W / 2.0, -Q[..., 1] * s + self.H / 2.0
        z = np.maximum(Q[..., 2], 1e-6)
        return Q[..., 0] / z * self.focal + self.W / 2.0, -Q[..., 1] / z * self.focal + self.H / 2.0


def rasterise(cam, P, tris, cull_far=FAR):
    """-> (tri id (H, W) -1 = none, barycentrics (H, W, 3), view depth (H, W))."""
    W, H = cam.W, cam.H
    T = np.full((H, W), -1, np.int64)
    Bc = np.zeros((H, W, 3))
    Z = np.full((H, W), np.inf)
    Q = cam.view(P[tris].reshape(-1, 3)).reshape(-1, 3, 3)
    zq = Q[..., 2]
    if cam.ortho:
        keep = np.ones(len(tris), bool)
    else:
        keep = (zq.max(1) > NEAR) & (zq.min(1) < cull_far)
    eye_b = np.eye(3)
    for t in np.nonzero(keep)[0]:
        q = Q[t]
        polys = []
        if not cam.ortho and (q[:, 2] < NEAR).any():
            # Clip against the near plane, keeping barycentrics of the parent.
            pts = []
            for k in range(3):
                a, b = k, (k + 1) % 3
                if q[a, 2] >= NEAR:
                    pts.append((q[a], eye_b[a]))
                if (q[a, 2] >= NEAR) != (q[b, 2] >= NEAR):
                    f = (NEAR - q[a, 2]) / (q[b, 2] - q[a, 2])
                    pts.append((q[a] + (q[b] - q[a]) * f, eye_b[a] + (eye_b[b] - eye_b[a]) * f))
            for k in range(1, len(pts) - 1):
                polys.append((np.array([pts[0][0], pts[k][0], pts[k + 1][0]]), np.array([pts[0][1], pts[k][1], pts[k + 1][1]])))
        else:
            polys.append((q, eye_b))
        for qq, bb in polys:
            sx, sy = cam.screen(qq)
            x0, x1 = int(max(0, math.floor(sx.min()))), int(min(W - 1, math.ceil(sx.max())))
            y0, y1 = int(max(0, math.floor(sy.min()))), int(min(H - 1, math.ceil(sy.max())))
            if x1 < x0 or y1 < y0:
                continue
            d = (sx[1] - sx[0]) * (sy[2] - sy[0]) - (sy[1] - sy[0]) * (sx[2] - sx[0])
            if abs(d) < 1e-12:
                continue
            xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            w1 = ((xs - sx[0]) * (sy[2] - sy[0]) - (ys - sy[0]) * (sx[2] - sx[0])) / d
            w2 = ((sx[1] - sx[0]) * (ys - sy[0]) - (sy[1] - sy[0]) * (xs - sx[0])) / d
            w0 = 1 - w1 - w2
            m = (w0 >= -1e-7) & (w1 >= -1e-7) & (w2 >= -1e-7)
            if not m.any():
                continue
            if cam.ortho:
                pw = np.stack([w0, w1, w2], -1)
                depth = pw @ qq[:, 2]
            else:
                iz = np.stack([w0 / qq[0, 2], w1 / qq[1, 2], w2 / qq[2, 2]], -1)
                depth = 1.0 / iz.sum(-1)
                pw = iz * depth[..., None]
            sub = Z[y0:y1 + 1, x0:x1 + 1]
            m &= depth < sub
            if not m.any():
                continue
            sub[m] = depth[m]
            T[y0:y1 + 1, x0:x1 + 1][m] = t
            Bc[y0:y1 + 1, x0:x1 + 1][m] = (pw @ bb)[m]
    return T, Bc, Z


# ----------------------------------------------------------------------------------------------
# Shading

class Scene:
    def __init__(self, path, hd_stem=None):
        self.tr = tb.Track(path)
        tr = self.tr
        kp = tr.track_part()
        st, cnt = tr.parts[kp][1], tr.parts[kp][2]
        self.tris = tr.indices[st:st + cnt].reshape(-1, 3).astype(np.int64)
        V = tr.vertices
        self.V = V
        self.P = V["pos"].astype(np.float64)
        b = tr.chunk(b"BLND")
        self.layers = tb.read_blnd(b) if b is not None else []
        stem = hd_stem or os.path.splitext(path)[0]
        self.tex = Textures(tr, stem)
        h = struct.unpack_from("<6f", bytes(tr.head), 36)
        self.fog = np.array(h[:3])
        self.sky_top = np.array(h[3:])
        pat = V["pattern"][self.tris[:, 0]]
        self.kind = pat & 0xFF
        self.shade = (pat & tb.PATTERN_SHADE) != 0
        ok = np.isfinite(self.P[self.tris]).all((1, 2))
        self.tris, self.kind, self.shade = self.tris[ok], self.kind[ok], self.shade[ok]
        Pt = self.P[self.tris]
        self.cent = Pt.mean(1)
        self.ext = np.linalg.norm(Pt - self.cent[:, None], axis=2).max(1)

    def select(self, centre, radius):
        d = np.linalg.norm(self.cent[:, [0, 2]] - np.asarray(centre)[[0, 2]], axis=1) - self.ext
        return np.nonzero((d < radius) & (self.kind != 7) & (self.kind != 9) & (self.ext < 400))[0]

    def render(self, cam, sel, blend=True, rain=0.0, share_map=False):
        T, Bc, Z = rasterise(cam, self.P, self.tris[sel])
        W, H = cam.W, cam.H
        img = np.zeros((H, W, 3))
        # Sky: fog colour below, the track's zenith colour above.
        yy = np.linspace(0, 1, H)[:, None, None]
        img[:] = self.sky_top[None, None] + (self.fog[None, None] - self.sky_top[None, None]) * np.clip(yy * 2.0, 0, 1)
        hit = T >= 0
        if not hit.any():
            return img, None
        t = sel[T[hit]]
        bc = Bc[hit]
        tri = self.tris[t]
        V = self.V
        i0 = tri[:, 0]
        w = bc[:, :, None]
        pos = (self.P[tri] * w).sum(1)
        uv = (V["uv"][tri].astype(np.float64) * w).sum(1)
        col = V["color"][tri].astype(np.int64)
        rgb_v = np.stack([col & 255, (col >> 8) & 255, (col >> 16) & 255], -1).astype(np.float64) / 255.0
        vcol = (rgb_v * w).sum(1)
        pat = V["pattern"][i0]
        kind = pat & 0xFF
        base_k = V["tex_base"][i0]
        size_k = V["tex_size"][i0]
        # Pixel footprint: view distance over the focal length (perspective) or fixed (ortho).
        dist = np.linalg.norm(pos - cam.eye, axis=1)
        if cam.ortho:
            fp_minor = np.full(len(t), cam.ortho / cam.H)
            fp_major = fp_minor
        else:
            Pt = self.P[tri]
            nrm = np.cross(Pt[:, 1] - Pt[:, 0], Pt[:, 2] - Pt[:, 0])
            nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
            vdir = (pos - cam.eye) / np.maximum(dist[:, None], 1e-6)
            cosv = np.maximum(np.abs((nrm * vdir).sum(1)), 0.02)
            fp_minor = Z[hit] / cam.focal
            fp_major = fp_minor / cosv
        fp_aniso = np.maximum(fp_major / 16.0, fp_minor)
        # Own texel.
        rgb = vcol.copy()
        tex = (kind == 5) | (kind == 6)
        Pt = self.P[tri]
        UVt = V["uv"][tri].astype(np.float64)
        wa = 0.5 * np.linalg.norm(np.cross(Pt[:, 1] - Pt[:, 0], Pt[:, 2] - Pt[:, 0]), axis=1)
        e1, e2 = UVt[:, 1] - UVt[:, 0], UVt[:, 2] - UVt[:, 0]
        uva = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
        uv_per_m = np.sqrt(uva / np.maximum(wa, 1e-9))
        keys = list(zip(base_k.tolist(), size_k.tolist()))
        rect_of = {}
        for k in set(keys):
            rect_of[k] = self.tex.hd(k)
        has_hd = np.array([rect_of[k] is not None for k in keys]) & tex
        for k in set(keys):
            r = rect_of[k]
            m = np.array([kk == k for kk in keys]) & tex
            if not m.any():
                continue
            if r is not None:
                tpp = uv_per_m[m] * fp_aniso[m] * (r[2] / 256.0)
                rgb[m] = self.tex.sample_hd(r, uv[m], tpp)
            else:
                rgb[m] = self.tex.sample_atlas(base_k[m], size_k[m], uv[m])[:, :3]
        shade = (pat & tb.PATTERN_SHADE) != 0
        rgb[shade] *= vcol[shade]
        before = rgb.copy()
        dust = np.zeros(len(t))
        share = np.zeros(len(t))
        layer = np.zeros(len(t), np.int64)
        blend_px = tb.is_blended(pat) & (kind == 5)
        if blend and self.layers and blend_px.any():
            layer = np.where(blend_px, (V["color"][i0].astype(np.int64) >> 8) & 255, 0)
            share = np.where(blend_px, vcol[:, 0], 0.0)
            # fwidth(share): gradient of the (linear) share over the triangle times the footprint.
            sv = rgb_v[:, :, 0]
            for lid in np.unique(layer[layer > 0]).tolist():
                if lid > len(self.layers):
                    continue
                L = self.layers[lid - 1]
                m = layer == lid
                Pt = self.P[tri[m]]
                e1, e2 = Pt[:, 1] - Pt[:, 0], Pt[:, 2] - Pt[:, 0]
                ds1, ds2 = sv[m, 1] - sv[m, 0], sv[m, 2] - sv[m, 0]
                n = np.cross(e1, e2)
                nn = np.maximum((n * n).sum(1), 1e-12)
                grad = (np.cross(n, e1) * ds2[:, None] - np.cross(n, e2) * ds1[:, None]) / nn[:, None]
                fws = np.linalg.norm(grad, axis=1) * fp_major[m] * 1.4
                p = pos[m][:, [0, 2]]
                tile = np.maximum(np.array(L["tile"], float), 0.05)
                tt = (p - np.array(L["phase"])) / tile
                if L["flags"] & tb.FLAG_STRAIGHT:
                    ww = tt - np.floor(tt)
                else:
                    ww = 1.0 - np.abs(1.0 - 2.0 * (tt * 0.5 - np.floor(tt * 0.5)))
                uvr = np.array(L["uv"], float)
                uvr[1] = 256.0 if uvr[1] >= 255 else uvr[1]
                uvr[3] = 256.0 if uvr[3] >= 255 else uvr[3]
                lo, hi = uvr[[0, 2]], uvr[[1, 3]]
                uvn = lo + (hi - lo) * ww
                per_m = float(np.max((hi - lo) / tile))
                r = self.tex.hd(tuple(L["nbr"]))
                if r is not None:
                    nbr = self.tex.sample_hd(r, uvn, per_m * fp_aniso[m] * (r[2] / 256.0))
                else:
                    nbr = self.tex.sample_atlas(np.full(m.sum(), L["nbr"][0]), np.full(m.sum(), L["nbr"][1]), uvn)[:, :3]
                fp = np.maximum(fp_major[m], 1e-4)
                out, du = terrain_blend(rgb[m], nbr, share[m], L, p, fp, fws)
                rgb[m] = out
                dust[m] = du
        lit = rgb
        if rain > 0:
            ny = np.abs(np.cross(self.P[tri][:, 1] - self.P[tri][:, 0], self.P[tri][:, 2] - self.P[tri][:, 0]))[:, 1]
            ln = np.linalg.norm(np.cross(self.P[tri][:, 1] - self.P[tri][:, 0], self.P[tri][:, 2] - self.P[tri][:, 0]), axis=1)
            ground = smoothstep(0.55, 0.7, ny / np.maximum(ln, 1e-12))
            puddle = smoothstep(0.3, 0.7, value(pos[:, [0, 2]] * 0.35, np.uint32(77)))
            wet = rain * ground * (0.6 + 0.4 * puddle)
            # Wet dust and bare earth turn to mud.
            lit = lit + (lit * np.array([0.52, 0.45, 0.38]) - lit) * (np.clip(wet * 1.5, 0, 1) * dust)[:, None]
            lit = lit * (1.0 - 0.35 * wet)[:, None]
            # Water film: a stand-in for the RT reflection (sky colour by Fresnel), less on dust.
            film = wet * (1.0 - terrain_like(lit)) * (1.0 - 0.85 * dust)
            vdir = (pos - cam.eye) / np.maximum(dist[:, None], 1e-6)
            cosv = np.abs(vdir[:, 1])
            fres = 0.03 + 0.67 * (1.0 - cosv) ** 5
            lit = lit + (self.fog[None] * 0.9 - lit) * (film * fres)[:, None]
            before_wet = before * (1.0 - 0.35 * wet)[:, None]
            film0 = wet * (1.0 - terrain_like(before))
            before = before_wet + (self.fog[None] * 0.9 - before_wet) * (film0 * fres)[:, None]
        f = 1.0 - np.exp(-dist * FOG_DENSITY)
        lit = lit + (self.fog[None] - lit) * f[:, None]
        before = before + (self.fog[None] - before) * f[:, None]
        out_after = img.copy()
        out_after[hit] = lit
        out_before = img.copy()
        out_before[hit] = before
        smap = None
        if share_map:
            smap = np.zeros((H, W, 3)) + 0.08
            hues = {1: (1.0, 0.75, 0.3), 2: (0.3, 1.0, 0.3), 3: (0.3, 0.6, 1.0), 4: (0.9, 0.9, 1.0)}
            sm = np.zeros((len(t), 3)) + 0.15 * before.mean(1, keepdims=True)
            for lid in np.unique(layer[layer > 0]).tolist():
                if lid <= len(self.layers):
                    m = layer == lid
                    sm[m] = np.array(hues.get(self.layers[lid - 1]["style"], (1, 0, 1)))[None] * share[m][:, None]
            smap[hit] = sm
        return (out_before, out_after, smap), dict(pixels=int(hit.sum()), blended=int((layer > 0).sum()))


# ----------------------------------------------------------------------------------------------
# Views

def line_frame(path, s):
    p = path[:, :3].astype(np.float64)
    seg = np.linalg.norm(np.diff(np.vstack([p, p[:1]]), axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(seg)])
    s = s % cum[-1]
    k = int(np.searchsorted(cum, s, "right") - 1)
    a, b = p[k], p[(k + 1) % len(p)]
    f = (s - cum[k]) / max(seg[k], 1e-9)
    pos = a + (b - a) * f
    fwd = b - a
    fwd[1] = 0
    return pos, fwd / max(np.linalg.norm(fwd), 1e-9), cum[-1]


def chase_camera(scene, line, s, W, H):
    path = scene.tr.paths[line]
    car, fwd, _ = line_frame(path, s)
    ahead, _, _ = line_frame(path, s + 6.0)
    eye = car - fwd * 9.0 + np.array([0, 2.6, 0])
    look = ahead + np.array([0, 0.6, 0])
    return Camera(eye, look - eye, W, H), car


def top_camera(x, z, size, W, H, y=None):
    cam = Camera(np.array([x, (y if y is not None else 0.0) + 400.0, z]), np.array([0.0, -1.0, 0.0]), W, H, ortho=size)
    # Up on screen = +z (north).
    cam.R = np.stack([np.array([1.0, 0, 0]), np.array([0, 0, 1.0]), np.array([0, -1.0, 0])])
    return cam


def auto_views(scene, style, count, spacing=250.0):
    """Racing-line positions with the most blended triangles of this style within 30 m ahead."""
    V = scene.V
    blend = tb.is_blended(V["pattern"])
    lid = (V["color"].astype(np.int64) >> 8) & 255
    want = {L["layer"] for L in scene.layers if tb.STYLES[L["style"]] == style}
    sel = blend & np.isin(lid, list(want)) & ((V["color"] & 255) > 40)
    if not sel.any():
        return []
    from scipy.spatial import cKDTree
    tree = cKDTree(V["pos"][sel][:, [0, 2]].astype(np.float64))
    path = scene.tr.paths[0]
    _, _, total = line_frame(path, 0.0)
    cands = []
    for s in np.arange(0.0, total, 10.0):
        car, fwd, _ = line_frame(path, s)
        c = car + fwd * 20.0
        cands.append((len(tree.query_ball_point(c[[0, 2]], 22.0)), s))
    cands.sort(reverse=True)
    picked = []
    for n, s in cands:
        if n == 0:
            break
        if all(min(abs(s - q), total - abs(s - q)) > spacing for q in picked):
            picked.append(s)
        if len(picked) >= count:
            break
    return picked


def to_img(a):
    return Image.fromarray(np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8))


def label(img, text):
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 8 + 7 * len(text), 16), fill=(0, 0, 0))
    d.text((4, 2), text, fill=(255, 255, 255))
    return img


def save_panels(panels, titles, path):
    ims = [label(to_img(p), t) for p, t in zip(panels, titles) if p is not None]
    W, H = ims[0].size
    out = Image.new("RGB", (W * len(ims) + 4 * (len(ims) - 1), H), (255, 255, 255))
    for k, im in enumerate(ims):
        out.paste(im, (k * (W + 4), 0))
    out.save(path)
    return path


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 1
    path = argv[0]

    def opt(name, default=None, many=False):
        vals = [argv[k + 1] for k in range(len(argv) - 1) if argv[k] == name]
        return vals if many else (vals[-1] if vals else default)
    out = opt("--out", ".")
    os.makedirs(out, exist_ok=True)
    name = opt("--name", os.path.splitext(os.path.basename(path))[0])
    W, H = (int(x) for x in opt("--size", "960x540").split("x"))
    rain = float(opt("--rain", "0"))
    share_map = "--share-map" in argv
    scene = Scene(path, opt("--hd"))
    print("%s: %d layers, HD %s" % (path, len(scene.layers), "yes" if scene.tex.levels else "no"))
    views = []
    for spec in opt("--chase", many=True):
        line, s = spec.split(":")
        views.append(("chase", int(line), float(s)))
    for spec in opt("--top", many=True):
        x, z, size = (float(v) for v in spec.split(","))
        views.append(("top", x, z, size))
    a = opt("--auto")
    if a:
        style, _, n = a.partition(",")
        for s in auto_views(scene, style, int(n or 2)):
            views.append(("chase", 0, float(s)))
            car, fwd, _ = line_frame(scene.tr.paths[0], s + 20.0)
            views.append(("top", float(car[0]), float(car[2]), 60.0))
    weathers = [rain] if "--both-weathers" not in argv else [0.0, max(rain, 0.8)]
    for v in views:
        if v[0] == "chase":
            cam, car = chase_camera(scene, v[1], v[2], W, H)
            sel = scene.select(car, 420.0)
            tag = "chase_l%d_s%04d" % (v[1], int(v[2]))
        else:
            cam = top_camera(v[1], v[2], v[3], H, H)
            sel = scene.select(np.array([v[1], 0, v[2]]), v[3] * 0.75)
            # Camera above the highest selected point.
            cam.eye[1] = scene.P[scene.tris[sel]].reshape(-1, 3)[:, 1].max() + 50.0 if len(sel) else 400.0
            tag = "top_%d_%d_%dm" % (v[1], v[2], v[3])
        for wr in weathers:
            panels, info = scene.render(cam, sel, rain=wr, share_map=share_map)
            if info is None:
                continue
            wtag = "_rain" if wr > 0 else ""
            titles = ["before (blend off)%s" % (" rain" if wr else ""), "after (terrain blend)%s" % (" rain" if wr else ""),
                      "share (dust orange, worn green, patchy blue, snow white)"]
            p = save_panels(list(panels), titles, os.path.join(out, "%s_%s%s.png" % (name, tag, wtag)))
            print("  %s: %d pixels, %d blended" % (p, info["pixels"], info["blended"]))
    return 0


def below_normal_priority():
    """Run light on the CPU (other jobs share the machine): below-normal priority on Windows."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


if __name__ == "__main__":
    below_normal_priority()
    sys.exit(main(sys.argv[1:]))
