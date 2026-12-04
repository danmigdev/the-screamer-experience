"""CPU rasteriser for the kit previews (no GPU): z-buffer, atlas texels (nearest, the engine's
uv mapping: uv 0..256 over the material rectangle, clamped), alpha test, back-face culling as
the engine with RT (clockwise = front), vertex colour x texel for shaded faces (bit 14), and the
engine's lighting convention: the texel as painted where the sun reaches it, darkened towards
the shadow colour (1 - 0.42) x (0.88, 0.93, 1.06) where the face turns away or (optional sun
shadow map) something blocks the sun. Exponential fog as tools/cpu_view.py.

Scenes are triangle soups: dict with pos (n, 3, 3), uv (n, 3, 2), nrm (n, 3), col (n, 3) 0..255,
pattern (n,), shade (n,) bool, base (n,), size (n,), and atlas (rows * 256, 4) uint8.
"""

import math

import numpy as np

FOVY = math.radians(62.0)
NEAR, FAR = 0.3, 4000.0
SHADOW = (1.0 - 0.42) * np.array([0.88, 0.93, 1.06])


class Camera:
    def __init__(self, eye, target, W=960, H=540, fovy=FOVY, ortho=None):
        self.eye, self.target = np.asarray(eye, float), np.asarray(target, float)
        f = self.target - self.eye
        self.f = f / np.linalg.norm(f)
        up = np.array([0.0, 1.0, 0.0]) if abs(self.f[1]) < 0.99 else np.array([0.0, 0.0, 1.0])
        r = np.cross(up, self.f)
        self.r = r / np.linalg.norm(r)
        self.u = np.cross(self.f, self.r)
        self.W, self.H = W, H
        self.fy = (H / 2.0) / math.tan(fovy / 2.0)
        self.fx = self.fy
        self.ortho = ortho  # metres per pixel for an orthographic camera

    def project(self, pos):
        rel = pos - self.eye
        cam = np.stack([rel @ self.r, rel @ self.u, rel @ self.f], -1)
        return cam


def scene_concat(scenes):
    keys = ["pos", "uv", "nrm", "col", "pattern", "shade", "base", "size"]
    out = {k: np.concatenate([s[k] for s in scenes]) for k in keys}
    out["atlas"] = scenes[0]["atlas"]
    return out


def render(scene, cam, sun=(0.45, 0.75, -0.35), sky=None, fog=(190, 200, 210), fog_density=0.0008, cull=True,
           shadows=False, shadow_res=2048, shadow_extent=None, lit=True):
    """Image (H, W, 3) uint8 of the scene."""
    W, H = cam.W, cam.H
    sun = np.asarray(sun, float)
    sun /= np.linalg.norm(sun)
    if sky is None:
        t = np.linspace(0, 1, H)[:, None, None]
        img = (np.array([150, 185, 225]) * (1 - t) + np.array([215, 225, 232]) * t) * np.ones((1, W, 1))
    elif callable(sky):
        img = sky(cam)
    else:
        img = np.broadcast_to(np.asarray(sky, float), (H, W, 3)).copy()
    zbuf = np.full(H * W, np.inf)
    cbuf = img.reshape(-1, 3).astype(np.float64).copy()
    smap = None
    if shadows and lit:
        smap = _shadow_map(scene, cam, sun, shadow_res, shadow_extent)
    _raster(scene, cam, zbuf, cbuf, np.asarray(fog, float), fog_density, cull, sun if lit else None, smap)
    return np.clip(cbuf.reshape(H, W, 3), 0, 255).astype(np.uint8)


def _shadow_map(scene, cam, sun, res, extent):
    """Orthographic depth map from the sun around the camera's view (or the given extent)."""
    pos = scene["pos"]
    if extent is None:
        c = cam.target
        ext = float(np.linalg.norm(cam.target - cam.eye)) * 1.6 + 30
    else:
        c, ext = np.asarray(extent[0], float), float(extent[1])
    d = -sun
    up = np.array([0.0, 1.0, 0.0]) if abs(d[1]) < 0.99 else np.array([1.0, 0.0, 0.0])
    r = np.cross(up, d)
    r /= np.linalg.norm(r)
    u = np.cross(d, r)
    rel = pos - c
    sx = (rel @ r) / ext * (res / 2) + res / 2
    sy = -(rel @ u) / ext * (res / 2) + res / 2
    sz = rel @ d
    zb = np.full(res * res, np.inf)
    # alpha-tested triangles still cast solid shadows here (fine for previews)
    x0 = np.clip(np.floor(sx.min(1)), 0, res).astype(np.int64)
    x1 = np.clip(np.ceil(sx.max(1)), 0, res).astype(np.int64)
    y0 = np.clip(np.floor(sy.min(1)), 0, res).astype(np.int64)
    y1 = np.clip(np.ceil(sy.max(1)), 0, res).astype(np.int64)
    bw, bh = x1 - x0, y1 - y0
    ok = (bw > 0) & (bh > 0) & (scene["pattern"] != 6)
    area = np.where(ok, bw * bh, 0)
    order = np.nonzero(ok)[0]
    budget = 4_000_000
    k = 0
    while k < len(order):
        tot, j = 0, k
        while j < len(order) and (tot == 0 or tot + area[order[j]] <= budget):
            tot += area[order[j]]
            j += 1
        T = order[k:j]
        a = area[T]
        t = np.repeat(np.arange(len(T)), a)
        off = np.arange(a.sum()) - np.repeat(np.cumsum(a) - a, a)
        TT = T[t]
        px = x0[TT] + off % bw[TT]
        py = y0[TT] + off // bw[TT]
        qx, qy = px + 0.5, py + 0.5
        ax, ay, bx, by, cx, cy = sx[TT, 0], sy[TT, 0], sx[TT, 1], sy[TT, 1], sx[TT, 2], sy[TT, 2]
        den = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        with np.errstate(divide="ignore", invalid="ignore"):
            w0 = ((bx - qx) * (cy - qy) - (by - qy) * (cx - qx)) / den
            w1 = ((cx - qx) * (ay - qy) - (cy - qy) * (ax - qx)) / den
        w2 = 1 - w0 - w1
        ins = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (den != 0)
        TT, px, py, w0, w1, w2 = TT[ins], px[ins], py[ins], w0[ins], w1[ins], w2[ins]
        z = w0 * sz[TT, 0] + w1 * sz[TT, 1] + w2 * sz[TT, 2]
        pix = py * res + px
        np.minimum.at(zb, pix, z)
        k = j
    return {"c": c, "ext": ext, "r": r, "u": u, "d": d, "res": res, "z": zb}


def _in_shadow(smap, P, N):
    res, ext = smap["res"], smap["ext"]
    rel = P + N * 0.15 - smap["c"]
    sx = ((rel @ smap["r"]) / ext * (res / 2) + res / 2).astype(np.int64)
    sy = (-(rel @ smap["u"]) / ext * (res / 2) + res / 2).astype(np.int64)
    sz = rel @ smap["d"]
    inside = (sx >= 0) & (sx < res) & (sy >= 0) & (sy < res)
    z = np.full(len(P), np.inf)
    z[inside] = smap["z"][sy[inside] * res + sx[inside]]
    bias = 0.08 + ext / res * 1.5
    return sz > z + bias


def _clip_near(cam, uv):
    inside = cam[:, :, 2] > NEAR
    n_in = inside.sum(1)
    keep = n_in == 3
    out_c, out_u, out_i = [cam[keep]], [uv[keep]], [np.nonzero(keep)[0]]
    for t in np.nonzero((n_in > 0) & (n_in < 3))[0]:
        poly_c, poly_u = [], []
        for a in range(3):
            b = (a + 1) % 3
            pa, pb = cam[t, a], cam[t, b]
            if inside[t, a]:
                poly_c.append(pa)
                poly_u.append(uv[t, a])
            if inside[t, a] != inside[t, b]:
                k = (NEAR - pa[2]) / (pb[2] - pa[2])
                poly_c.append(pa + (pb - pa) * k)
                poly_u.append(uv[t, a] + (uv[t, b] - uv[t, a]) * k)
        for j in range(1, len(poly_c) - 1):
            out_c.append(np.array([[poly_c[0], poly_c[j], poly_c[j + 1]]]))
            out_u.append(np.array([[poly_u[0], poly_u[j], poly_u[j + 1]]]))
            out_i.append(np.array([t]))
    return np.concatenate(out_c), np.concatenate(out_u), np.concatenate(out_i)


def _raster(sc, cam, zbuf, cbuf, fog, fog_density, cull, sun, smap):
    pos = sc["pos"]
    W, H = cam.W, cam.H
    if cam.ortho:
        rel = pos - cam.eye
        c = np.stack([rel @ cam.r, rel @ cam.u, rel @ cam.f], 2)
        sel = np.ones(len(pos), bool)
        if cull:
            nrm = np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0])
            sel &= (nrm @ (-cam.f)) > 0
        idx = np.nonzero(sel)[0]
        cc = c[idx]
        uvs = sc["uv"][idx]
        src = idx
        sx = W / 2.0 + cc[:, :, 0] / cam.ortho
        sy = H / 2.0 - cc[:, :, 1] / cam.ortho
        z = cc[:, :, 2]
        persp = False
    else:
        rel = pos - cam.eye
        c = np.stack([rel @ cam.r, rel @ cam.u, rel @ cam.f], 2)
        zmax, zmin = c[:, :, 2].max(1), c[:, :, 2].min(1)
        sel = (zmax > NEAR) & (zmin < FAR)
        if cull:
            nrm = np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0])
            sel &= (nrm * (cam.eye - pos[:, 0])).sum(1) > 0
        idx = np.nonzero(sel)[0]
        if not len(idx):
            return
        cc, uvs, src = _clip_near(c[idx], sc["uv"][idx])
        src = idx[src]
        z = cc[:, :, 2]
        sx = W / 2.0 + cc[:, :, 0] / z * cam.fx
        sy = H / 2.0 - cc[:, :, 1] / z * cam.fy
        persp = True
    x0 = np.clip(np.floor(sx.min(1)), 0, W).astype(np.int64)
    x1 = np.clip(np.ceil(sx.max(1)), 0, W).astype(np.int64)
    y0 = np.clip(np.floor(sy.min(1)), 0, H).astype(np.int64)
    y1 = np.clip(np.ceil(sy.max(1)), 0, H).astype(np.int64)
    bw, bh = x1 - x0, y1 - y0
    ok = (bw > 0) & (bh > 0)
    area = np.where(ok, bw * bh, 0)
    order = np.nonzero(ok)[0]
    # per-triangle lighting
    tri_col = sc["col"].astype(np.float64)
    if sun is not None:
        n = sc["nrm"].astype(np.float64)
        # two-sided like the engine: face the camera
        to_eye = cam.eye - pos.mean(1) if not cam.ortho else -cam.f[None, :]
        n = np.where(((n * to_eye).sum(1) < 0)[:, None], -n, n)
        ndl = n @ sun
        sunf = np.clip(ndl / 0.2, 0, 1)
        sunf = sunf * sunf * (3 - 2 * sunf)
    else:
        sunf = None
    budget = 3_000_000
    k = 0
    while k < len(order):
        tot, j = 0, k
        while j < len(order) and (tot == 0 or tot + area[order[j]] <= budget):
            tot += area[order[j]]
            j += 1
        _batch(sc, order[k:j], src, sx, sy, z, uvs, x0, y0, bw, area, W, zbuf, cbuf, fog, fog_density, tri_col,
               sunf, smap, cam, persp, c)
        k = j


def _batch(sc, tris, src, sx, sy, z, uvs, x0, y0, bw, area, W, zbuf, cbuf, fog, fog_density, tri_col, sunf, smap,
           cam, persp, camspace):
    a = area[tris]
    t = np.repeat(np.arange(len(tris)), a)
    off = np.arange(a.sum()) - np.repeat(np.cumsum(a) - a, a)
    T = tris[t]
    px = x0[T] + off % bw[T]
    py = y0[T] + off // bw[T]
    qx, qy = px + 0.5, py + 0.5
    ax, ay = sx[T, 0], sy[T, 0]
    bx, by = sx[T, 1], sy[T, 1]
    cx, cy = sx[T, 2], sy[T, 2]
    den = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    with np.errstate(divide="ignore", invalid="ignore"):
        w0 = ((bx - qx) * (cy - qy) - (by - qy) * (cx - qx)) / den
        w1 = ((cx - qx) * (ay - qy) - (cy - qy) * (ax - qx)) / den
    w2 = 1.0 - w0 - w1
    inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (den != 0)
    if not inside.any():
        return
    T, px, py, w0, w1, w2 = T[inside], px[inside], py[inside], w0[inside], w1[inside], w2[inside]
    if persp:
        iz0, iz1, iz2 = 1.0 / z[T, 0], 1.0 / z[T, 1], 1.0 / z[T, 2]
        iz = w0 * iz0 + w1 * iz1 + w2 * iz2
        depth = 1.0 / iz
        k0, k1, k2 = w0 * iz0 / iz, w1 * iz1 / iz, w2 * iz2 / iz
    else:
        depth = w0 * z[T, 0] + w1 * z[T, 1] + w2 * z[T, 2]
        k0, k1, k2 = w0, w1, w2
    S = src[T]
    pat = sc["pattern"][S] & 0xFF
    tex = (pat == 5) | (pat == 6)
    rgb = tri_col[S].copy()
    keep = np.ones(len(T), bool)
    atlas = sc["atlas"]
    if tex.any():
        sel = np.nonzero(tex)[0]
        Ts = T[sel]
        uu = k0[sel] * uvs[Ts, 0, 0] + k1[sel] * uvs[Ts, 1, 0] + k2[sel] * uvs[Ts, 2, 0]
        vv = k0[sel] * uvs[Ts, 0, 1] + k1[sel] * uvs[Ts, 1, 1] + k2[sel] * uvs[Ts, 2, 1]
        size = sc["size"][S[sel]].astype(np.int64)
        mu, mv = size & 0xFFFF, size >> 16
        tu = np.clip(np.floor(uu * (mu + 1) / 256.0), 0, mu).astype(np.int64)
        tv = np.clip(np.floor(vv * (mv + 1) / 256.0), 0, mv).astype(np.int64)
        addr = np.clip(sc["base"][S[sel]].astype(np.int64) + tv * 256 + tu, 0, len(atlas) - 1)
        texel = atlas[addr].astype(np.float64)
        col = texel[:, :3]
        shade = sc["shade"][S[sel]]
        col = np.where(shade[:, None], col * tri_col[S[sel]] / 255.0, col)
        rgb[sel] = col
        keep[sel] = ~((pat[sel] == 6) & (texel[:, 3] < 128))
    T, px, py, depth, rgb, S = T[keep], px[keep], py[keep], depth[keep], rgb[keep], S[keep]
    k0, k1, k2 = k0[keep], k1[keep], k2[keep]
    if sunf is not None:
        lightk = sunf[S].copy()
        if smap is not None and len(S):
            P = (k0[:, None] * sc["pos"][S, 0] + k1[:, None] * sc["pos"][S, 1] + k2[:, None] * sc["pos"][S, 2])
            n = sc["nrm"][S].astype(np.float64)
            sh = _in_shadow(smap, P, n * np.sign((n @ (-smap["d"]))[:, None] + 1e-9))
            lightk = np.where(sh, 0.0, lightk)
        mul = SHADOW[None, :] * (1 - lightk[:, None]) + lightk[:, None]
        rgb = rgb * mul
    dist = depth
    fk = (1.0 - np.exp(-dist * fog_density))[:, None]
    rgb = rgb * (1 - fk) + fog * fk
    pix = py * W + px
    order = np.lexsort((depth, pix))
    pix, depth, rgb = pix[order], depth[order], rgb[order]
    first = np.ones(len(pix), bool)
    first[1:] = pix[1:] != pix[:-1]
    pix, depth, rgb = pix[first], depth[first], rgb[first]
    win = depth < zbuf[pix]
    zbuf[pix[win]] = depth[win]
    cbuf[pix[win]] = rgb[win]


# =============================================================================================
# Scenes from kit geometry

def pack_materials(materials, names):
    """Small atlas of the named materials (atlas versions): returns (atlas rows x 256 RGBA,
    {name: (base, size)})."""
    rows = []
    placed = {}
    shelf_h, shelf_x, row0 = 0, 0, 0
    images = {n: materials[n].atlas_image() for n in names}
    # shelf packing in a 256-wide atlas
    cur = []
    y = 0
    x = 0
    sh = 0
    layout = {}
    for n in sorted(names, key=lambda k: -images[k].shape[0]):
        img = images[n]
        h, w = img.shape[:2]
        if x + w > 256:
            y += sh
            x, sh = 0, 0
        layout[n] = (x, y)
        x += w
        sh = max(sh, h)
    total = y + sh
    atlas = np.zeros((max(total, 1), 256, 4), np.uint8)
    for n, (x, y) in layout.items():
        img = images[n]
        h, w = img.shape[:2]
        atlas[y:y + h, x:x + w] = img
        placed[n] = (y * 256 + x, (w - 1) | ((h - 1) << 16))
    return atlas.reshape(-1, 4), placed


def scene_from_arrays(a, materials, atlas=None, placed=None):
    """Triangle-soup scene from Batch / Proto arrays (P, N, UV, C, M, F, T, mats)."""
    names = a["mats"]
    if atlas is None:
        atlas, placed = pack_materials(materials, names)
    T = a["T"]
    P = a["P"][T]
    N = a["N"][T].mean(1)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    UV = a["UV"][T]
    C = (a["C"][T][:, :, :3].mean(1) * 255.0)
    m = a["M"][T[:, 0]]
    F = a["F"][T[:, 0]].astype(np.int64)
    base = np.array([placed[names[i]][0] if i >= 0 else 0 for i in m], np.int64)
    size = np.array([placed[names[i]][1] if i >= 0 else 0 for i in m], np.int64)
    pattern = np.where(m >= 0, F & 0xFF, 0)
    return {"pos": P.astype(np.float64), "uv": UV.astype(np.float64), "nrm": N, "col": C, "pattern": pattern,
            "shade": ((F >> 14) & 1).astype(bool) & (m >= 0), "base": base, "size": size, "atlas": atlas}


def scene_from_scrm(s, ranges=None):
    """Scene of a .scrm's track part (or the given index ranges)."""
    if ranges is None:
        ranges = [s.track_range()]
    tri = np.concatenate([s.indices[a:a + n] for a, n in ranges]).reshape(-1, 3)
    v = s.vertices
    pos = v["pos"][tri].astype(np.float64)
    nrm = v["normal"][tri].astype(np.float64).mean(1)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    c = v["color"][tri[:, 0]].astype(np.int64)
    col = np.stack([c & 255, (c >> 8) & 255, (c >> 16) & 255], 1).astype(np.float64)
    pat = v["pattern"][tri[:, 0]].astype(np.int64)
    return {"pos": pos, "uv": v["uv"][tri].astype(np.float64), "nrm": nrm, "col": col, "pattern": pat & 0xFF,
            "shade": ((pat >> 14) & 1).astype(bool), "base": v["tex_base"][tri[:, 0]].astype(np.int64),
            "size": v["tex_size"][tri[:, 0]].astype(np.int64),
            "atlas": np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)}


def scrm_sky(s):
    """Sky function for render(): the .scrm's panorama as the engine draws it."""
    def fn(cam):
        W, H = cam.W, cam.H
        xs = (np.arange(W) + 0.5 - W / 2.0) / cam.fx
        ys = -(np.arange(H) + 0.5 - H / 2.0) / cam.fy
        X, Y = np.meshgrid(xs, ys)
        d = X[..., None] * cam.r + Y[..., None] * cam.u + cam.f
        d /= np.linalg.norm(d, axis=2, keepdims=True)
        if not s.sky_row:
            return np.full((H, W, 3), 160.0)
        atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 256, 4)
        yaw = np.arctan2(d[..., 0], d[..., 2])
        elev = np.arcsin(np.clip(d[..., 1], -1, 1))
        x = np.mod(yaw / (2 * math.pi) * 2.0, 1.0) * 512.0
        y = 236.0 - elev / math.radians(35.0) * 236.0
        tx = np.clip(x, 0, 511).astype(np.int64)
        ty = np.clip(y, 0, 255).astype(np.int64)
        row = np.clip(s.sky_row + ty + np.where(tx >= 256, 256, 0), 0, len(atlas) - 1)
        c = atlas[row, tx & 255, :3].astype(np.float64)
        top = np.array(s.sky_top, np.float64) * (255.0 if max(s.sky_top) <= 1.0 else 1.0)
        k = np.clip(-y / 120.0, 0, 1)[..., None]
        return np.where((y < 0)[..., None], c * (1 - k) + top * k, c)
    return fn
