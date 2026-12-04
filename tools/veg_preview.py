"""CPU previews of the procedural vegetation (no GPU): a small vectorised software rasteriser
with alpha-tested textured cards, a sun shadow map rendered from LOD1 (as the engine's
ray-traced shadows use LOD1), and the shading of shaders/Vegetation.hlsl (texture x tint,
crown-normal wrap lighting, shadow colour of Scene.hlsl, leaf translucency).

Used by tools/trees.py (species sheets) and tools/veg_export.py (track sheets).
"""

import math

import numpy as np
from PIL import Image, ImageDraw

import veg_textures as vtex

SUN = np.array([0.45, 0.55, -0.70])
SUN = SUN / np.linalg.norm(SUN)
SHADE = (1.0 - 0.42) * np.array([0.88, 0.93, 1.06])
F_LEAF, F_BARK, F_FROND, F_SNOW = 1, 2, 4, 8
SKY = np.array([0.62, 0.72, 0.84])

_LAYERS = None


def layers():
    global _LAYERS
    if _LAYERS is None:
        _LAYERS = np.stack([vtex.layer(n) for n in vtex.LAYERS]).astype(np.float32) / 255.0
    return _LAYERS


def visibility(xy, z, T, uv, tri_layer, W, H):
    """Visibility buffer: per pixel the nearest triangle (after the alpha test) and its
    barycentrics. xy: (n, 2) pixel coordinates, z: (n,) depth (smaller = nearer)."""
    L = layers()
    alpha_layer = np.array([n not in vtex.OPAQUE for n in vtex.LAYERS])
    A = xy[T]  # (m, 3, 2)
    Z = z[T]
    UV = uv[T]
    x0 = np.floor(A[..., 0].min(axis=1) - 0.5).astype(int)
    x1 = np.ceil(A[..., 0].max(axis=1) - 0.5).astype(int)
    y0 = np.floor(A[..., 1].min(axis=1) - 0.5).astype(int)
    y1 = np.ceil(A[..., 1].max(axis=1) - 0.5).astype(int)
    x0, y0 = np.maximum(x0, 0), np.maximum(y0, 0)
    x1, y1 = np.minimum(x1, W - 1), np.minimum(y1, H - 1)
    ok = (x1 >= x0) & (y1 >= y0)
    span = np.maximum(x1 - x0, y1 - y0) + 1
    frags = []
    prev = 0
    for K in (4, 8, 16, 32, 64, 128, 256, 512, 1 << 30):
        sel = np.nonzero(ok & (span > prev) & (span <= K))[0]
        prev = K
        if len(sel) == 0:
            continue
        K = int(min(K, span[sel].max()))
        chunk = max(1, 3_000_000 // (K * K))
        oy, ox = np.mgrid[0:K, 0:K]
        ox, oy = ox.ravel(), oy.ravel()
        for c0 in range(0, len(sel), chunk):
            ids = sel[c0:c0 + chunk]
            px = x0[ids][:, None] + ox[None, :]
            py = y0[ids][:, None] + oy[None, :]
            inb = (px <= x1[ids][:, None]) & (py <= y1[ids][:, None])
            a, b, c = A[ids, 0], A[ids, 1], A[ids, 2]
            det = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
            good = np.abs(det) > 1e-9
            det = np.where(good, det, 1.0)[:, None]
            fx, fy = px + 0.5, py + 0.5
            l1 = ((fx - a[:, 0:1]) * (c[:, 1:2] - a[:, 1:2]) - (c[:, 0:1] - a[:, 0:1]) * (fy - a[:, 1:2])) / det
            l2 = ((b[:, 0:1] - a[:, 0:1]) * (fy - a[:, 1:2]) - (fx - a[:, 0:1]) * (b[:, 1:2] - a[:, 1:2])) / det
            inside = inb & good[:, None] & (l1 >= -1e-5) & (l2 >= -1e-5) & (l1 + l2 <= 1 + 1e-5)
            ti, ki = np.nonzero(inside)
            if len(ti) == 0:
                continue
            tid = ids[ti]
            b1, b2 = l1[ti, ki], l2[ti, ki]
            b0 = 1 - b1 - b2
            zz = Z[tid, 0] * b0 + Z[tid, 1] * b1 + Z[tid, 2] * b2
            lay = tri_layer[tid]
            amask = alpha_layer[lay]
            if amask.any():
                u = UV[tid, 0, 0] * b0 + UV[tid, 1, 0] * b1 + UV[tid, 2, 0] * b2
                v = UV[tid, 0, 1] * b0 + UV[tid, 1, 1] * b1 + UV[tid, 2, 1] * b2
                tu = np.clip(u.astype(int), 0, 255)
                tv = np.clip(v.astype(int), 0, 255)
                alpha = L[lay, tv, tu, 3]
                keep = ~amask | (alpha > 0.5)
            else:
                keep = np.ones(len(tid), bool)
            pix = py[ti, ki] * W + px[ti, ki]
            frags.append((pix[keep], zz[keep], tid[keep], b1[keep], b2[keep]))
    tri = np.full(W * H, -1, np.int64)
    B1 = np.zeros(W * H, np.float32)
    B2 = np.zeros(W * H, np.float32)
    D = np.full(W * H, np.inf, np.float32)
    if frags:
        pix = np.concatenate([f[0] for f in frags])
        zz = np.concatenate([f[1] for f in frags])
        tid = np.concatenate([f[2] for f in frags])
        b1 = np.concatenate([f[3] for f in frags])
        b2 = np.concatenate([f[4] for f in frags])
        order = np.lexsort((zz, pix))
        pix, zz, tid, b1, b2 = pix[order], zz[order], tid[order], b1[order], b2[order]
        first = np.ones(len(pix), bool)
        first[1:] = pix[1:] != pix[:-1]
        tri[pix[first]] = tid[first]
        B1[pix[first]] = b1[first]
        B2[pix[first]] = b2[first]
        D[pix[first]] = zz[first]
    return tri.reshape(H, W), B1.reshape(H, W), B2.reshape(H, W), D.reshape(H, W)


class View:
    """Orthographic view: right / up axes, depth along fwd, metres -> pixels."""

    def __init__(self, right, up, fwd, centre, scale, W, H):
        self.right, self.up, self.fwd = (np.asarray(a, float) for a in (right, up, fwd))
        self.centre = np.asarray(centre, float)
        self.scale, self.W, self.H = scale, W, H

    def project(self, P):
        d = P - self.centre
        x = d @ self.right * self.scale + self.W / 2
        y = -(d @ self.up) * self.scale + self.H / 2
        return np.stack([x, y], -1), d @ self.fwd


def render(mesh_arrays, view, shadow_arrays=None, background=None, ground_y=None):
    """Shaded RGB image (H, W, 3) floats of a mesh dict (trees.Mesh.arrays())."""
    m = mesh_arrays
    W, H = view.W, view.H
    img = np.ones((H, W, 3), np.float32) * (SKY if background is None else background)
    if m is None or len(m["T"]) == 0:
        return img
    xy, z = view.project(m["P"])
    T = m["T"]
    tri_layer = m["L"][T[:, 0]]
    tri, b1, b2, _ = visibility(xy, z, T, m["UV"], tri_layer, W, H)
    hit = tri >= 0
    if ground_y is not None:
        # Ground plane under the plant (shadow receiver) where nothing else is drawn.
        pass
    if not hit.any():
        return img
    t = tri[hit]
    w1, w2 = b1[hit], b2[hit]
    w0 = 1 - w1 - w2
    ia, ib, ic = T[t, 0], T[t, 1], T[t, 2]

    def interp(a):
        return a[ia] * w0[:, None] + a[ib] * w1[:, None] + a[ic] * w2[:, None]
    P = interp(m["P"])
    N = interp(m["N"])
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    UV = interp(m["UV"])
    C = interp(m["C"][:, :3])
    lay = m["L"][ia]
    flags = m["F"][ia]
    Lr = layers()
    tex = Lr[lay, np.clip(UV[:, 1].astype(int) % 256, 0, 255), np.clip(UV[:, 0].astype(int) % 256, 0, 255), :3]
    base = tex * C
    leaf = (flags & F_LEAF) > 0
    # Shadow map from LOD1 (what the engine's ray-traced shadow rays see).
    vis = np.ones(len(t), np.float32)
    vis_back = np.ones(len(t), np.float32)
    if shadow_arrays is not None:
        vis, vis_back = shadow_lookup(shadow_arrays, P, N, leaf)
    ndl = N @ SUN
    wrap = np.where(leaf, np.clip((ndl + 0.45) / 1.45, 0, 1), np.clip(ndl * 5.0, 0, 1))
    sun = vis * wrap
    lit = base * (SHADE[None, :] + (1 - SHADE[None, :]) * sun[:, None])
    # Translucency: the sun behind the leaf (seen from the camera).
    vdir = -view.fwd  # towards the viewer
    back = np.clip(-(vdir @ SUN), 0, 1)
    trans = leaf & ((flags & F_SNOW) == 0)
    tr = (back ** 3 * 0.55 + 0.15 * np.clip(-ndl, 0, 1)) * vis_back
    lit = lit + np.where(trans[:, None], base * np.array([1.05, 1.15, 0.6])[None, :] * tr[:, None], 0.0)
    img[hit] = np.clip(lit, 0, 1)
    return img


def shadow_lookup(sh, P, N, leaf):
    """sh: dict with the LOD1 shadow map. Leaves: bias 0.35 m (engine: TMin for leaf pixels)."""
    v = sh["view"]
    xy, z = v.project(P)
    px = np.clip(xy[:, 0].astype(int), 0, v.W - 1)
    py = np.clip(xy[:, 1].astype(int), 0, v.H - 1)
    occ = sh["depth"][py, px]
    bias = np.where(leaf, 0.35, 0.06)
    vis = (z - bias <= occ).astype(np.float32)
    return vis, vis


def shadow_map(mesh_arrays, bounds_min, bounds_max, res=384):
    centre = (np.asarray(bounds_min) + np.asarray(bounds_max)) / 2
    ext = float(np.max(np.asarray(bounds_max) - np.asarray(bounds_min))) * 1.2 + 1.0
    fwd = -SUN
    right = np.cross([0.0, 1.0, 0.0], fwd)
    right /= np.linalg.norm(right)
    up = np.cross(fwd, right)
    v = View(right, up, fwd, centre, res / ext, res, res)
    xy, z = v.project(mesh_arrays["P"])
    T = mesh_arrays["T"]
    _, _, _, D = visibility(xy, z, T, mesh_arrays["UV"], mesh_arrays["L"][T[:, 0]], res, res)
    return {"view": v, "depth": D}


def panel_views(sprite, extent_m, size):
    """Front (sprite plane), side and top orthographic views around the plant."""
    h = sprite.h
    nrm = sprite.nrm
    if np.dot(nrm, SUN) < 0:  # look at the sunlit side
        nrm = -nrm
        h = -h
    up = np.array([0.0, 1.0, 0.0])
    cy = sprite.y_ground + sprite.height / 2
    c = sprite.to3d(sprite.axis_s, cy)
    scale = size / extent_m
    front = View(h, up, -nrm, c, scale, size, size)
    front.flipped = bool(np.dot(h, sprite.h) < 0)
    side = View(nrm, up, h, c, scale, size, size)
    ctop = sprite.to3d(sprite.axis_s, cy)
    top = View(h, -nrm, -up, ctop, scale, size, size)
    return front, side, top


def sprite_panel(sprite, extent_m, size, mirror=False):
    rgba = sprite.cv["rgba"][::-1].astype(np.float32) / 255.0
    sc = size / extent_m * sprite.res_m
    w, h = max(1, int(rgba.shape[1] * sc)), max(1, int(rgba.shape[0] * sc))
    im = Image.fromarray((rgba * 255).astype(np.uint8), "RGBA").resize((w, h), Image.NEAREST)
    out = Image.new("RGB", (size, size), tuple(int(c * 255) for c in SKY))
    # Place so that the sprite plane coordinates match the front view.
    scale = size / extent_m
    x = int(size / 2 + (sprite.s0 - sprite.axis_s) * scale)
    y = int(size / 2 - ((sprite.y0 + sprite.H * sprite.res_m) - (sprite.y_ground + sprite.height / 2)) * scale)
    out.paste(im, (x, y), im)
    if mirror:
        out = out.transpose(Image.FLIP_LEFT_RIGHT)
    return np.asarray(out).astype(np.float32) / 255.0


def species_sheet(sprite, lods, path, title="", size=300):
    import trees
    a0, a1 = lods[0].arrays(), lods[1].arrays()
    allp = a0["P"]
    bmin, bmax = allp.min(axis=0), allp.max(axis=0)
    extent = max(float(np.max(bmax - bmin)), sprite.height, sprite.W * sprite.res_m) * 1.08
    front, side, top = panel_views(sprite, extent, size)
    sh = shadow_map(a1, bmin, bmax)
    panels = [sprite_panel(sprite, extent, size, getattr(front, 'flipped', False)), render(a0, front, sh), render(a0, side, sh), render(a0, top, sh),
              render(a1, front, sh)]
    st0, st1 = trees.mesh_stats(lods[0]), trees.mesh_stats(lods[1])
    labels = ["sprite %.1f x %.1f m" % (sprite.W * sprite.res_m, sprite.height),
              "LOD0 front %d tris" % st0["tris"], "LOD0 side", "LOD0 top", "LOD1 front %d tris" % st1["tris"]]
    sheet = np.concatenate(panels, axis=1)
    im = Image.fromarray((np.clip(sheet, 0, 1) * 255).astype(np.uint8))
    canvas = Image.new("RGB", (im.width, im.height + 16), (30, 30, 30))
    canvas.paste(im, (0, 16))
    d = ImageDraw.Draw(canvas)
    d.text((4, 2), title, fill=(255, 255, 255))
    for k, lab in enumerate(labels):
        d.text((k * size + 4, 18), lab, fill=(255, 255, 255))
    canvas.save(path)
    return canvas
