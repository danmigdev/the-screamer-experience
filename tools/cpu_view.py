r"""CPU perspective view of .scrm tracks, no GPU: a z-buffered software rasteriser with the
original atlas texels (nearest), the alpha test of material type 64, back-face culling as in
the engine (clockwise = front), the sky from the atlas sky rows and the engine's exponential
fog. The camera is the engine's chase camera on a racing line (9 m back, 2.6 m up, looking
6 m ahead of the car). For checking a leg's look, seams and scenery while another process has
the GPU.

    tools\.venv\Scripts\python tools\cpu_view.py --course work\agent_coast\legs\course.txt --leg 2-1 --at 300 --out v.png
        camera 300 m into leg 2-1 (the leg alone)
    ... --leg 2-1 --from 1-1 --at -120 --out v.png
        1-1 with 2-1 placed at its arm (as loaded in the engine), camera on 1-1's line set for
        that arm 120 m before the seam (--at >= 0: on 2-1's line after the seam)
    ... --leg 2-1 --sheet 0,400,800,1200 --out sheet.png      several views in one image
    tools\.venv\Scripts\python tools\cpu_view.py --scrm work\MAP1.scrm --at 500 --out v.png

Options: --line N (racing line, default 0), --size 960x540, --no-cull (draw back faces),
--back (look backwards), --high H (camera H m above the line instead of the chase camera).
Outputs are derived from the game data: keep them local (work\...).
"""

import argparse
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

from scrm_io import load_scrm

FOVY = math.radians(62.0)
NEAR, FAR = 0.3, 3000.0
FOG_DENSITY = 0.0008
# Animated textures (tools/flipbook.py): the frame the original shows at this time (s); None =
# frame 0 (as before the flipbooks).
FLIP_TIME = None


def flip_bases(base, col, shade, atlas):
    """texBase of the current frame (FLIP_TIME) of flipbook faces (colour alpha 253), else base."""
    if FLIP_TIME is None:
        return base
    fl = ((col >> 24) == 253) & ~shade
    if not fl.any():
        return base
    import flipbook
    base = base.copy()
    ptr = col[fl] & 0xFFFFFF
    n = ((ptr >> 16) & 0xFF) + 1
    k = np.array([flipbook.phase_frame(int(c), FLIP_TIME) for c in n])
    addr = np.clip(((base[fl] >> 8) + (ptr & 0xFFFF)) * 256 + 4 + k, 0, len(atlas) - 1)
    t = atlas[addr].astype(np.int64)
    d = t[:, 0] | (t[:, 1] << 8) | (t[:, 2] << 16) | (t[:, 3] << 24)
    d = np.where(d >= (1 << 31), d - (1 << 32), d)
    base[fl] = base[fl] + d
    return base


class Item:
    """Track triangles of one .scrm placed by a row-vector 4x4 matrix (leg -> scene)."""

    def __init__(self, s, m, cull=True):
        self.s, self.m = s, m
        start, count = s.track_range()
        tri = s.indices[start:start + count].reshape(-1, 3)
        v = s.vertices
        pos = v["pos"][tri].astype(np.float64)
        hp = np.concatenate([pos, np.ones(pos.shape[:2] + (1,))], 2) @ m
        self.pos = hp[:, :, :3]
        self.uv = v["uv"][tri].astype(np.float64)
        self.pattern = (v["pattern"][tri[:, 0]] & 0xFF).astype(np.int64)
        self.shade = ((v["pattern"][tri[:, 0]] >> 14) & 1).astype(bool)
        self.base = v["tex_base"][tri[:, 0]].astype(np.int64)
        self.size = v["tex_size"][tri[:, 0]].astype(np.int64)
        col = v["color"][tri].astype(np.int64).mean(axis=1)
        c = v["color"][tri[:, 0]].astype(np.int64)
        self.vcol = np.stack([c & 255, (c >> 8) & 255, (c >> 16) & 255], 1).astype(np.float64)
        self.col0 = c  # raw colour (flipbook pointer, tools/flipbook.py)
        self.atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)
        self.cull = cull


def sky_image(s, W, H, eye_dir_fn):
    """Sky as the engine draws it (atlas rows at sky_row: 512 x 256, two 256-wide halves)."""
    atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 256, 4)
    dirs = eye_dir_fn()
    yaw = np.arctan2(dirs[..., 0], dirs[..., 2])
    elev = np.arcsin(np.clip(dirs[..., 1], -1, 1))
    x = np.mod(yaw / (2 * math.pi) * 2.0, 1.0) * 512.0
    y = 236.0 - elev / math.radians(35.0) * 236.0
    tx = np.clip(x, 0, 511).astype(np.int64)
    ty = np.clip(y, 0, 255).astype(np.int64)
    row = s.sky_row + ty + np.where(tx >= 256, 256, 0)
    row = np.clip(row, 0, len(atlas) - 1)
    c = atlas[row, tx & 255, :3].astype(np.float64)
    top = np.array(s.sky_top, np.float64) * (255.0 if max(s.sky_top) <= 1.0 else 1.0)
    k = np.clip(-y / 120.0, 0, 1)[..., None]
    c = np.where((y < 0)[..., None], c * (1 - k) + top * k, c)
    return c


def render(items, eye, target, W=960, H=540, sky_from=None):
    eye, target = np.asarray(eye, float), np.asarray(target, float)
    f = target - eye
    f /= np.linalg.norm(f)
    r = np.cross([0.0, 1.0, 0.0], f)
    r /= np.linalg.norm(r)
    u = np.cross(f, r)
    fy = (H / 2.0) / math.tan(FOVY / 2.0)
    fx = fy

    def dirs():
        xs = (np.arange(W) + 0.5 - W / 2.0) / fx
        ys = -(np.arange(H) + 0.5 - H / 2.0) / fy
        X, Y = np.meshgrid(xs, ys)
        d = X[..., None] * r + Y[..., None] * u + f
        return d / np.linalg.norm(d, axis=2, keepdims=True)
    s0 = sky_from or items[0].s
    img = sky_image(s0, W, H, dirs) if s0.sky_row else np.full((H, W, 3), 140.0)
    fog = np.array(s0.fog, np.float64) * (255.0 if max(s0.fog) <= 1.0 else 1.0)
    zbuf = np.full(H * W, np.inf)
    cbuf = img.reshape(-1, 3).copy()
    for it in items:
        _raster_item(it, eye, r, u, f, fx, fy, W, H, zbuf, cbuf, fog)
    return np.clip(cbuf.reshape(H, W, 3), 0, 255).astype(np.uint8)


def _clip_near(cam, uv):
    """Triangles in camera space (n, 3, 3) with uvs (n, 3, 2), clipped at z = NEAR. Returns
    (cam, uv, source triangle index) of the visible pieces."""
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


def _raster_item(it, eye, r, u, f, fx, fy, W, H, zbuf, cbuf, fog):
    rel = it.pos - eye
    cam = np.stack([rel @ r, rel @ u, rel @ f], 2)
    # Rough culls: behind, beyond the far plane, outside the view cone.
    zmax, zmin = cam[:, :, 2].max(1), cam[:, :, 2].min(1)
    sel = (zmax > NEAR) & (zmin < FAR)
    if it.cull:
        e1, e2 = it.pos[:, 1] - it.pos[:, 0], it.pos[:, 2] - it.pos[:, 0]
        nrm = np.cross(e1, e2)
        sel &= (nrm * (eye - it.pos[:, 0])).sum(1) > 0
    idx = np.nonzero(sel)[0]
    if not len(idx):
        return
    c, uvs, src = _clip_near(cam[idx], it.uv[idx])
    src = idx[src]
    z = c[:, :, 2]
    sx = W / 2.0 + c[:, :, 0] / z * fx
    sy = H / 2.0 - c[:, :, 1] / z * fy
    x0 = np.clip(np.floor(sx.min(1)), 0, W).astype(np.int64)
    x1 = np.clip(np.ceil(sx.max(1)), 0, W).astype(np.int64)
    y0 = np.clip(np.floor(sy.min(1)), 0, H).astype(np.int64)
    y1 = np.clip(np.ceil(sy.max(1)), 0, H).astype(np.int64)
    bw, bh = x1 - x0, y1 - y0
    ok = (bw > 0) & (bh > 0)
    area = np.where(ok, bw * bh, 0)
    order = np.nonzero(ok)[0]
    budget = 3_000_000
    k = 0
    while k < len(order):
        tot, j = 0, k
        while j < len(order) and (tot == 0 or tot + area[order[j]] <= budget):
            tot += area[order[j]]
            j += 1
        _raster_batch(it, order[k:j], src, sx, sy, z, uvs, x0, y0, bw, area, W, zbuf, cbuf, fog, eye)
        k = j


def _raster_batch(it, tris, src, sx, sy, z, uvs, x0, y0, bw, area, W, zbuf, cbuf, fog, eye):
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
    iz0, iz1, iz2 = 1.0 / z[T, 0], 1.0 / z[T, 1], 1.0 / z[T, 2]
    iz = w0 * iz0 + w1 * iz1 + w2 * iz2
    depth = 1.0 / iz
    S = src[T]
    pat = it.pattern[S]
    # Waterfalls (tools/waterfalls.py): the falls as their original texels (alpha-tested), the
    # pool a flat dark water colour (their vertex colours hold flow data).
    pat = np.where(pat == 10, 6, pat)
    tex = (pat == 5) | (pat == 6)
    rgb = np.where((pat == 11)[:, None], np.array([22.0, 38.0, 42.0]), it.vcol[S])
    if tex.any():
        sel = np.nonzero(tex)[0]
        Ts = T[sel]
        uu = (w0[sel] * uvs[Ts, 0, 0] * iz0[sel] + w1[sel] * uvs[Ts, 1, 0] * iz1[sel] + w2[sel] * uvs[Ts, 2, 0] * iz2[sel]) / iz[sel]
        vv = (w0[sel] * uvs[Ts, 0, 1] * iz0[sel] + w1[sel] * uvs[Ts, 1, 1] * iz1[sel] + w2[sel] * uvs[Ts, 2, 1] * iz2[sel]) / iz[sel]
        size = it.size[S[sel]]
        mu, mv = size & 0xFFFF, size >> 16
        tu = np.clip(np.floor(uu * (mu + 1) / 256.0), 0, mu).astype(np.int64)
        tv = np.clip(np.floor(vv * (mv + 1) / 256.0), 0, mv).astype(np.int64)
        bases = flip_bases(it.base[S[sel]], it.col0[S[sel]], it.shade[S[sel]], it.atlas)
        addr = np.clip(bases + tv * 256 + tu, 0, len(it.atlas) - 1)
        texel = it.atlas[addr].astype(np.float64)
        col = texel[:, :3]
        shade = it.shade[S[sel]]
        col = np.where(shade[:, None], col * it.vcol[S[sel]] / 255.0, col)
        rgb[sel] = col
        alpha_ok = np.ones(len(T), bool)
        alpha_ok[sel] = ~((pat[sel] == 6) & (texel[:, 3] < 128))
        keep = alpha_ok
        T, px, py, depth, rgb, S = T[keep], px[keep], py[keep], depth[keep], rgb[keep], S[keep]
    # Distance fog as the engine (exponential, from the camera).
    dist = depth  # close enough for a preview (view-space depth)
    fk = (1.0 - np.exp(-dist * FOG_DENSITY))[:, None]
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


# --------------------------------------------------------------------------------------------
# Cameras on racing lines
# --------------------------------------------------------------------------------------------

def _cum(p):
    d = np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1)
    return np.concatenate([[0.0], np.cumsum(d)])


def sample(p, s, m=None):
    """Point and flat forward direction at distance s along line p (n, 4), optionally moved by
    a row-vector matrix."""
    cs = _cum(p)
    s = float(np.clip(s, 0.0, cs[-1]))
    k = int(np.clip(np.searchsorted(cs, s) - 1, 0, len(p) - 2))
    t = (s - cs[k]) / max(cs[k + 1] - cs[k], 1e-9)
    q = p[k, :3] * (1 - t) + p[k + 1, :3] * t
    fwd = p[k + 1, :3] - p[k, :3]
    if m is not None:
        q = (np.concatenate([q, [1.0]]) @ m)[:3]
        fwd = (np.concatenate([fwd, [0.0]]) @ m)[:3]
    fwd = np.array([fwd[0], 0.0, fwd[2]])
    return q, fwd / (np.linalg.norm(fwd) + 1e-12), cs[-1]


def chase(p, s, m=None, back=False, high=None):
    car, fwd, _ = sample(p, s, m)
    if high is not None:
        eye = car + np.array([0, high, 0]) - fwd * 20.0
        return eye, car + fwd * (-60.0 if back else 60.0)
    if back:
        eye, _, _ = sample(p, s + 9.0, m)
        return eye + np.array([0, 2.6, 0]), car - fwd * 6.0 + np.array([0, 1.0, 0])
    eye, _, _ = sample(p, s - 9.0, m)
    return eye + np.array([0, 2.6, 0]), car + fwd * 6.0 + np.array([0, 1.0, 0])


def read_course(path):
    import track_check
    return track_check.read_course(path)


def course_view(course, leg_id, at, frm=None, line=0, cull=True, back=False, high=None, cache=None):
    """(items, eye, target) for a view at distance `at` into leg_id (from `frm` across the
    seam when given: the scene is in frm's frame, frm's arm towards leg_id holds leg_id)."""
    legs = read_course(course)
    by_id = {l["id"]: l for l in legs}
    by_index = {l["index"]: l for l in legs}
    cache = {} if cache is None else cache

    def get(lid):
        if lid not in cache:
            cache[lid] = load_scrm(by_id[lid]["scrm"])
        return cache[lid]
    leg = by_id[leg_id]
    if frm is None:
        s = get(leg_id)
        items = [Item(s, np.eye(4), cull)]
        eye, tgt = chase(s.paths[line].astype(np.float64), at, None, back, high)
        return items, eye, tgt
    parent = by_id[frm]
    k_arm, M = None, None
    for k, (arm, child, m) in enumerate(parent["arms"]):
        if child in by_index and by_index[child]["id"] == leg_id:
            k_arm, M = k, m
    if M is None:
        raise SystemExit("%s does not lead to %s" % (frm, leg_id))
    sp, sc = get(frm), get(leg_id)
    items = [Item(sp, np.eye(4), cull), Item(sc, M, cull)]
    if at < 0:
        p = sp.paths[k_arm * 10 + line].astype(np.float64)
        L = _cum(p)[-1]
        eye, tgt = chase(p, L + at, None, back, high)
    else:
        eye, tgt = chase(sc.paths[line].astype(np.float64), at, M, back, high)
    return items, eye, tgt


def label(img, text):
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 8 + 6 * len(text), 16), fill=(0, 0, 0))
    d.text((4, 3), text, fill=(255, 255, 255))
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--course")
    ap.add_argument("--leg")
    ap.add_argument("--from", dest="frm")
    ap.add_argument("--scrm")
    ap.add_argument("--at", type=float, default=0.0)
    ap.add_argument("--sheet", help="comma-separated distances: one view each, in a grid")
    ap.add_argument("--line", type=int, default=0)
    ap.add_argument("--size", default="960x540")
    ap.add_argument("--no-cull", action="store_true")
    ap.add_argument("--back", action="store_true")
    ap.add_argument("--high", type=float)
    ap.add_argument("--title", default="")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    W, H = (int(v) for v in a.size.lower().split("x"))
    ats = [float(v) for v in a.sheet.split(",")] if a.sheet else [a.at]
    imgs, cache = [], {}
    for at in ats:
        if a.scrm:
            s = cache.get(a.scrm) or load_scrm(a.scrm)
            cache[a.scrm] = s
            items = [Item(s, np.eye(4), not a.no_cull)]
            eye, tgt = chase(s.paths[a.line].astype(np.float64), at, None, a.back, a.high)
            name = os.path.basename(a.scrm)
        else:
            items, eye, tgt = course_view(a.course, a.leg, at, a.frm, a.line, not a.no_cull, a.back, a.high, cache)
            name = a.leg + (" from %s" % a.frm if a.frm else "")
        sky = items[-1].s if (a.frm and at >= 0) else items[0].s
        img = Image.fromarray(render(items, eye, tgt, W, H, sky_from=sky))
        imgs.append(label(img, "%s%s at %+.0f m%s" % (a.title + " " if a.title else "", name, at, " (back)" if a.back else "")))
        print("view %s at %.0f m" % (name, at))
    if len(imgs) == 1:
        out = imgs[0]
    else:
        cols = 2 if len(imgs) <= 4 else 3
        rows = (len(imgs) + cols - 1) // cols
        out = Image.new("RGB", (cols * W, rows * H), (0, 0, 0))
        for k, im in enumerate(imgs):
            out.paste(im, ((k % cols) * W, (k // cols) * H))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    out.save(a.out)
    print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
