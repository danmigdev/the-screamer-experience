"""Small numpy z-buffer rasteriser for CPU previews of engine meshes (no GPU needed).

Renders triangles with the engine's vertex conventions (tools/export_track.py, .scrm): flat
vertex colour (pattern 0), atlas texels (patterns 5 / 6, 256-wide atlas addressed linearly,
uv 0..255 over the material), alpha test (pattern 6), baked shading (pattern bit 14 multiplies
the texel by the vertex colour), glass (bit 15) and mirror (pattern 8) as flat stand-ins.
Perspective (vertical field of view in degrees) or orthographic cameras, left-handed space
(x right, y up, z forward), like the engine.
"""

import numpy as np

PATTERN_GLASS = 0x8000
PATTERN_SHADE = 0x4000


def look_at(eye, target, up=(0.0, 1.0, 0.0)):
    """Camera rotation (rows: right, up, forward) and position, left-handed."""
    eye = np.asarray(eye, float)
    f = np.asarray(target, float) - eye
    f /= np.linalg.norm(f)
    r = np.cross(np.asarray(up, float), f)
    r /= np.linalg.norm(r)
    u = np.cross(f, r)
    return np.stack([r, u, f]), eye


def camera_from_basis(eye, right, up, fwd):
    return np.stack([np.asarray(right, float), np.asarray(up, float), np.asarray(fwd, float)]), np.asarray(eye, float)


class Canvas:
    def __init__(self, w, h, bg=(28, 30, 38)):
        self.w, self.h = w, h
        self.img = np.empty((h, w, 3), np.float32)
        self.img[:] = bg
        self.z = np.full((h, w), np.inf, np.float32)
        self.P = None  # optional position buffer (with_positions)
        self.T = None

    def with_positions(self):
        self.P = np.zeros((self.h, self.w, 3), np.float32)
        self.T = np.full((self.h, self.w), -1, np.int64)
        return self

    def image(self):
        return np.clip(self.img, 0, 255).astype(np.uint8)


def _texel(atlas, base, size, uv):
    """Nearest atlas texel(s): base, size per pixel (arrays), uv (...,2) in 0..255 units."""
    mu = size & 0xFFFF
    mv = size >> 16
    u = np.clip(np.floor(uv[..., 0] * (mu + 1) / 256.0), 0, mu).astype(np.int64)
    v = np.clip(np.floor(uv[..., 1] * (mv + 1) / 256.0), 0, mv).astype(np.int64)
    a = base.astype(np.int64) + v * 256 + u
    a = np.clip(a, 0, atlas.shape[0] * 256 - 1)
    return atlas[a >> 8, a & 255]


def _texel_bilinear(atlas, base, size, uv):
    """Bilinear texels clamped to the material rectangle, as Scene.hlsl SampleAtlas: colours
    weighted by coverage, alpha = the covered share (0..255)."""
    mu = (size & 0xFFFF).astype(np.int64)
    mv = (size >> 16).astype(np.int64)
    u = uv[..., 0] * (mu + 1) / 256.0 - 0.5
    v = uv[..., 1] * (mv + 1) / 256.0 - 0.5
    u0 = np.floor(u).astype(np.int64)
    v0 = np.floor(v).astype(np.int64)
    fu, fv = u - u0, v - v0
    acc = np.zeros(uv.shape[:-1] + (3,))
    cov = np.zeros(uv.shape[:-1])
    flat = atlas.reshape(-1, 4)
    for du, dv, w in ((0, 0, (1 - fu) * (1 - fv)), (1, 0, fu * (1 - fv)), (0, 1, (1 - fu) * fv), (1, 1, fu * fv)):
        uu = np.clip(u0 + du, 0, mu)
        vv = np.clip(v0 + dv, 0, mv)
        a = np.clip(base.astype(np.int64) + vv * 256 + uu, 0, len(flat) - 1)
        t = flat[a].astype(float)
        wa = w * t[..., 3] / 255.0
        acc += t[..., :3] * wa[..., None]
        cov += wa
    rgb_cov = acc / np.maximum(cov[..., None], 1e-4)
    # opaque materials: plain bilinear
    acc2 = np.zeros(uv.shape[:-1] + (3,))
    for du, dv, w in ((0, 0, (1 - fu) * (1 - fv)), (1, 0, fu * (1 - fv)), (0, 1, (1 - fu) * fv), (1, 1, fu * fv)):
        uu = np.clip(u0 + du, 0, mu)
        vv = np.clip(v0 + dv, 0, mv)
        a = np.clip(base.astype(np.int64) + vv * 256 + uu, 0, len(flat) - 1)
        acc2 += flat[a][..., :3].astype(float) * w[..., None]
    return acc2, rgb_cov, cov * 255.0


def draw(canvas, pos, tri, color, uv=None, pattern=None, texbase=None, texsize=None, atlas=None, cam=None,
         fovy=60.0, ortho=None, cull=True, light=None, glass=(70, 110, 130), mirror=(150, 165, 180), near=0.03,
         tri_mask=None, bilinear=False, zbias=0.0):
    """Draws an indexed mesh. pos (V,3), tri (T,3) int, color (V,3) or (V,4) 0..255, uv (V,2),
    pattern/texbase/texsize (V,) uint32 (taken from each triangle's first vertex, as the engine's
    nointerpolation does). cull: skip back faces (clockwise = front, as the engine). light: optional
    direction for a preview N.L term (None = unlit, as the engine's original look)."""
    R, eye = cam
    pos = np.asarray(pos, float)
    P = (pos - eye) @ R.T
    if ortho is None:
        # Near-plane clipping: triangles crossing z = near are cut, with their attributes.
        tri = np.asarray(tri)
        zt = P[tri][:, :, 2]
        cross = (zt < near).any(1) & (zt >= near).any(1)
        if cross.any():
            col_a = np.asarray(color, float)[:, :3]
            uv_a = np.zeros((len(pos), 2)) if uv is None else np.asarray(uv, float)
            extra_p, extra_pos, extra_c, extra_uv, extra_v, new_tris = [], [], [], [], [], []
            base = len(pos)
            for t in np.nonzero(cross)[0]:
                poly = []
                idx = list(tri[t])
                for k in range(3):
                    a, b = idx[k], idx[(k + 1) % 3]
                    za, zb = P[a, 2], P[b, 2]
                    if za >= near:
                        poly.append((a, None, 0.0))
                    if (za >= near) != (zb >= near):
                        poly.append((a, b, (near - za) / (zb - za)))
                vids = []
                for a, b, f in poly:
                    if b is None:
                        vids.append(a)
                        continue
                    extra_p.append(P[a] + (P[b] - P[a]) * f)
                    extra_pos.append(pos[a] + (pos[b] - pos[a]) * f)
                    extra_c.append(col_a[a] + (col_a[b] - col_a[a]) * f)
                    extra_uv.append(uv_a[a] + (uv_a[b] - uv_a[a]) * f)
                    extra_v.append(a)  # flat attributes (pattern, material) from an end point
                    vids.append(base + len(extra_p) - 1)
                for k in range(1, len(vids) - 1):
                    new_tris.append((vids[0], vids[k], vids[k + 1]))
            if extra_p:
                ev = np.array(extra_v)
                P = np.concatenate([P, np.array(extra_p)])
                pos = np.concatenate([pos, np.array(extra_pos)])
                color = np.concatenate([col_a, np.array(extra_c)])
                uv = np.concatenate([uv_a, np.array(extra_uv)])
                if pattern is not None:
                    pattern = np.concatenate([np.asarray(pattern), np.asarray(pattern)[ev]])
                    texbase = np.concatenate([np.asarray(texbase), np.asarray(texbase)[ev]])
                    texsize = np.concatenate([np.asarray(texsize), np.asarray(texsize)[ev]])
            keep = ~cross & tri_mask if tri_mask is not None else ~cross
            tri = np.concatenate([tri[keep], np.array(new_tris, dtype=tri.dtype).reshape(-1, 3)])
            tri_mask = None
    W, H = canvas.w, canvas.h
    if ortho is not None:
        s = H / (2.0 * ortho)
        sx = P[:, 0] * s + W / 2.0
        sy = -P[:, 1] * s + H / 2.0
    else:
        f = H / 2.0 / np.tan(np.radians(fovy) / 2.0)
        zz = np.maximum(P[:, 2], near)
        sx = P[:, 0] / zz * f + W / 2.0
        sy = -P[:, 1] / zz * f + H / 2.0
    z = P[:, 2]
    col = np.asarray(color, float)[:, :3]
    textured = atlas is not None and pattern is not None
    if light is not None:
        L = np.asarray(light, float)
        L /= np.linalg.norm(L)
    if tri_mask is None:
        tri_mask = np.ones(len(tri), bool)
    for t in np.nonzero(tri_mask)[0]:
        i0, i1, i2 = tri[t]
        if ortho is None and (z[i0] < near or z[i1] < near or z[i2] < near):
            continue
        ax, ay, bx, by, cx, cy = sx[i0], sy[i0], sx[i1], sy[i1], sx[i2], sy[i2]
        d = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(d) < 1e-9:
            continue
        # Screen y points down: clockwise in the world (front face) is d > 0 here.
        if cull and d < 0:
            continue
        x0 = int(max(0, np.floor(min(ax, bx, cx))))
        x1 = int(min(W - 1, np.ceil(max(ax, bx, cx))))
        y0 = int(max(0, np.floor(min(ay, by, cy))))
        y1 = int(min(H - 1, np.ceil(max(ay, by, cy))))
        if x1 < x0 or y1 < y0:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        w1 = ((xs - ax) * (cy - ay) - (ys - ay) * (cx - ax)) / d
        w2 = ((bx - ax) * (ys - ay) - (by - ay) * (xs - ax)) / d
        w0 = 1.0 - w1 - w2
        m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not m.any():
            continue
        if ortho is None:
            pw = np.stack([w0 / z[i0], w1 / z[i1], w2 / z[i2]], -1)
            depth = 1.0 / pw.sum(-1)
            pw *= depth[..., None]
        else:
            pw = np.stack([w0, w1, w2], -1)
            depth = pw[..., 0] * z[i0] + pw[..., 1] * z[i1] + pw[..., 2] * z[i2]
        sub = canvas.z[y0:y1 + 1, x0:x1 + 1]
        # zbias: layered overlays (pattern bits 8..13) win against the surface they lie on
        lay = ((int(pattern[i0]) >> 8) & 0x3F) if pattern is not None else 0
        m &= depth * (1.0 - zbias * lay) < sub
        if not m.any():
            continue
        c = pw[..., 0:1] * col[i0] + pw[..., 1:2] * col[i1] + pw[..., 2:3] * col[i2]
        if textured:
            pat = int(pattern[i0])
            kind = pat & 0xFF
            if pat & PATTERN_GLASS:
                c = np.broadcast_to(np.asarray(glass, float), c.shape).copy()
            elif kind == 8:  # cockpit mirror
                c = np.broadcast_to(np.asarray(mirror, float), c.shape).copy()
            elif kind in (5, 6):
                uvp = pw[..., 0:1] * uv[i0] + pw[..., 1:2] * uv[i1] + pw[..., 2:3] * uv[i2]
                bb = np.full(uvp.shape[:2], texbase[i0])
                ss = np.full(uvp.shape[:2], texsize[i0])
                if bilinear:
                    rgb_o, rgb_c, cov = _texel_bilinear(atlas, bb, ss, uvp)
                    if kind == 6:
                        m &= cov > 127
                        if not m.any():
                            continue
                        rgb = rgb_c
                    else:
                        rgb = rgb_o
                else:
                    tex = _texel(atlas, bb, ss, uvp)
                    if kind == 6:
                        m &= tex[..., 3] > 127
                        if not m.any():
                            continue
                    rgb = tex[..., :3].astype(float)
                c = rgb * (c / 255.0) if pat & PATTERN_SHADE else rgb
        if light is not None:
            n = np.cross(pos[i1] - pos[i0], pos[i2] - pos[i0])
            ln = np.linalg.norm(n)
            if ln > 0:
                c = c * (0.55 + 0.45 * abs(float(n @ L)) / ln)
        sub[m] = depth[m]
        canvas.img[y0:y1 + 1, x0:x1 + 1][m] = c[m]
        if canvas.P is not None:  # interpolated positions (and the triangle) per pixel
            canvas.P[y0:y1 + 1, x0:x1 + 1][m] = (pw[..., 0:1] * pos[i0] + pw[..., 1:2] * pos[i1] +
                                                pw[..., 2:3] * pos[i2])[m]
            canvas.T[y0:y1 + 1, x0:x1 + 1][m] = t
    return canvas


def project(points, cam, W, H, fovy=60.0):
    """World points -> pixel coordinates and depth (perspective)."""
    R, eye = cam
    P = (np.asarray(points, float) - eye) @ R.T
    f = H / 2.0 / np.tan(np.radians(fovy) / 2.0)
    return np.stack([P[:, 0] / P[:, 2] * f + W / 2.0, -P[:, 1] / P[:, 2] * f + H / 2.0, P[:, 2]], -1)
