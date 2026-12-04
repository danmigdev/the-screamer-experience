r"""CPU previews of the street lamps (no GPU): top-down maps with the lamps, their light pools
and the city sections, and street-level views by day and by night.

    tools\.venv\Scripts\python tools\street_lamps_preview.py map work\agent_lamps\exports\MAP1.scrm out.png
    tools\.venv\Scripts\python tools\street_lamps_preview.py view work\agent_lamps\exports\MAP1.scrm out.png
        --at 120,640 [--line 0] [--high H] [--back] [--lit 4|all] [--size 960x540]

The night view approximates the engine's look (src/Environment.cpp BuildLocalLights,
shaders/Scene.hlsl LocalLights): dark sky light, every lamp lens glowing (pattern 7 with the lamp
switch on), and the spot lights of the lamps (`--lit 4`: the four nearest to the point 12 m in
front of the camera, as ScreamerScene::UpdateLamps picks them; `--lit all`: every lamp, the look
with a larger light budget), with the light list's cone, range, gain and the throw-scaled
intensity of ScreamerScene::LoadFixtureLights. No shadows, no car headlights, no bloom beyond a
small glow around bright pixels. The day view shows the lenses switched off (x 0.18, the
engine's dim glass by day; x 1.6 at night).
Outputs are derived from the game data: keep them local (work\...).
"""

import argparse
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import cpu_view
import street_lamps as SL
from scrm_io import load_scrm

NIGHT_AMBIENT = np.array([0.050, 0.058, 0.085])   # sky light at night (moonless, city haze)
NIGHT_SKY = np.array([10.0, 13.0, 24.0])
NIGHT_FOG = np.array([14.0, 16.0, 24.0])
FIXTURE_INTENSITY = 1.2
LAMP_FALLOFF = 25.0
LAMP_WRAP = 0.3
DEFAULT_RANGE, DEFAULT_CONE = 16.0, 70.0


def light_params(lights):
    """Engine-side values per light (ScreamerScene::LoadFixtureLights with the street-lamp hook):
    intensity, colour, range, cos outer / inner."""
    out = []
    for l in lights:
        rng = l["range"] if l["range"] > 0 else DEFAULT_RANGE
        cone = l["cone"] if l["cone"] > 0 else DEFAULT_CONE
        gain = l["gain"] if l["gain"] > 0 else 1.0
        fall = lambda d: 1.0 + LAMP_FALLOFF * (d / rng) ** 2  # noqa: E731
        on = min(max(fall(l["throw"]) / fall(3.5), 1.0), 3.0) if l["throw"] > 0 else 1.0
        if l["kind"] == SL.KIND_TUNNEL:
            tint = np.array([1.0, 0.95, 0.85])
        else:
            c = np.array(l["rgb"], float) / 255.0
            tint = c / c.max()
        out.append({"pos": np.asarray(l["pos"], float), "dir": np.asarray(l["dir"], float), "range": rng,
                    "cos_o": math.cos(math.radians(cone)), "cos_i": math.cos(math.radians(cone * 0.5)),
                    "col": tint * FIXTURE_INTENSITY * on * gain, "kind": l["kind"]})
    return out


def pick_lit(lp, eye, target, count):
    """The lights ScreamerScene::UpdateLamps picks: nearest to the focus point 12 m ahead of the
    camera (within reach), ranked by distance / max(1, range / 16)."""
    if count is None:
        return lp
    f = np.asarray(target, float) - eye
    f /= np.linalg.norm(f)
    focus = eye + f * 12.0
    ranked = []
    for l in lp:
        d = np.linalg.norm(l["pos"] - focus)
        w = max(1.0, l["range"] / 16.0)
        if d < 80.0 * w:
            ranked.append((d / w, id(l), l))
    ranked.sort(key=lambda r: r[0])
    return [r[2] for r in ranked[:count]]


def raster(item, eye, target, W, H):
    """Per pixel: triangle index (-1 = sky), barycentrics, depth (view z)."""
    eye, target = np.asarray(eye, float), np.asarray(target, float)
    f = target - eye
    f /= np.linalg.norm(f)
    r = np.cross([0.0, 1.0, 0.0], f)
    r /= np.linalg.norm(r)
    u = np.cross(f, r)
    fy = (H / 2.0) / math.tan(cpu_view.FOVY / 2.0)
    fx = fy
    rel = item.pos - eye
    cam = np.stack([rel @ r, rel @ u, rel @ f], 2)
    zmax, zmin = cam[:, :, 2].max(1), cam[:, :, 2].min(1)
    e1, e2 = item.pos[:, 1] - item.pos[:, 0], item.pos[:, 2] - item.pos[:, 0]
    nrm = np.cross(e1, e2)
    sel = (zmax > cpu_view.NEAR) & (zmin < 1500.0) & ((nrm * (eye - item.pos[:, 0])).sum(1) > 0)
    idx = np.nonzero(sel)[0]
    zbuf = np.full(H * W, np.inf)
    tbuf = np.full(H * W, -1, np.int64)
    wbuf = np.zeros((H * W, 3))
    if not len(idx):
        return tbuf.reshape(H, W), wbuf.reshape(H, W, 3), zbuf.reshape(H, W), (r, u, f, fx, fy)
    c, _uv, src = cpu_view._clip_near(cam[idx], np.zeros((len(idx), 3, 2)))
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
    # world-space corners of the clipped pieces (for the barycentrics of the source triangle)
    cw = eye + c[:, :, 0:1] * r + c[:, :, 1:2] * u + c[:, :, 2:3] * f
    k = 0
    budget = 2_500_000
    while k < len(order):
        tot, j = 0, k
        while j < len(order) and (tot == 0 or tot + area[order[j]] <= budget):
            tot += area[order[j]]
            j += 1
        tris = order[k:j]
        a = area[tris]
        t = np.repeat(np.arange(len(tris)), a)
        off = np.arange(a.sum()) - np.repeat(np.cumsum(a) - a, a)
        T = tris[t]
        px = x0[T] + off % bw[T]
        py = y0[T] + off // bw[T]
        qx, qy = px + 0.5, py + 0.5
        ax, ay, bx, by, cx, cy = sx[T, 0], sy[T, 0], sx[T, 1], sy[T, 1], sx[T, 2], sy[T, 2]
        den = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        with np.errstate(divide="ignore", invalid="ignore"):
            w0 = ((bx - qx) * (cy - qy) - (by - qy) * (cx - qx)) / den
            w1 = ((cx - qx) * (ay - qy) - (cy - qy) * (ax - qx)) / den
        w2 = 1.0 - w0 - w1
        ins = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (den != 0)
        T, px, py, w0, w1, w2 = T[ins], px[ins], py[ins], w0[ins], w1[ins], w2[ins]
        iz = w0 / z[T, 0] + w1 / z[T, 1] + w2 / z[T, 2]
        depth = 1.0 / iz
        # perspective-correct point on the clipped piece -> barycentrics in the source triangle
        pw = ((w0 / z[T, 0])[:, None] * cw[T, 0] + (w1 / z[T, 1])[:, None] * cw[T, 1] +
              (w2 / z[T, 2])[:, None] * cw[T, 2]) / iz[:, None]
        S = src[T]
        A, B, C = item.pos[S, 0], item.pos[S, 1], item.pos[S, 2]
        v0, v1, v2 = B - A, C - A, pw - A
        d00 = (v0 * v0).sum(1)
        d01 = (v0 * v1).sum(1)
        d11 = (v1 * v1).sum(1)
        d20 = (v2 * v0).sum(1)
        d21 = (v2 * v1).sum(1)
        dd = np.where(np.abs(d00 * d11 - d01 * d01) > 1e-18, d00 * d11 - d01 * d01, 1e-18)
        bv = (d11 * d20 - d01 * d21) / dd
        bw_ = (d00 * d21 - d01 * d20) / dd
        bu = 1.0 - bv - bw_
        pix = py * W + px
        o = np.lexsort((depth, pix))
        pix, depth, S, bu, bv, bw_ = pix[o], depth[o], S[o], bu[o], bv[o], bw_[o]
        first = np.ones(len(pix), bool)
        first[1:] = pix[1:] != pix[:-1]
        pix, depth, S, bu, bv, bw_ = pix[first], depth[first], S[first], bu[first], bv[first], bw_[first]
        win = depth < zbuf[pix]
        zbuf[pix[win]] = depth[win]
        tbuf[pix[win]] = S[win]
        wbuf[pix[win]] = np.stack([bu[win], bv[win], bw_[win]], 1)
        k = j
    return tbuf.reshape(H, W), wbuf.reshape(H, W, 3), zbuf.reshape(H, W), (r, u, f, fx, fy)


class Scene:
    def __init__(self, scrm_path):
        self.s = load_scrm(scrm_path)
        self.item = cpu_view.Item(self.s, np.eye(4), True)
        start, count = self.s.track_range()
        tri = self.s.indices[start:start + count].reshape(-1, 3)
        v = self.s.vertices
        self.normal = v["normal"][tri].astype(np.float64)
        self.vcol_tri = np.stack([(v["color"][tri] >> s) & 255 for s in (0, 8, 16)], -1).astype(np.float64)
        self.pattern_full = v["pattern"][tri[:, 0]]
        self.size_full = v["tex_size"][tri[:, 0]]
        stem = os.path.splitext(scrm_path)[0]
        lp = stem + "_lights.bin"
        self.lights = SL.read_lights(lp) if os.path.exists(lp) else []

    def shade(self, eye, target, W, H, night, lit=4):
        it = self.item
        tbuf, wbuf, zbuf, (r, u, f, fx, fy) = raster(it, eye, target, W, H)
        T = tbuf.ravel()
        w = wbuf.reshape(-1, 3)
        hit = T >= 0
        Th = T[hit]
        wh = w[hit]
        # base colour: texel (nearest) or vertex colour
        uv = (it.uv[Th] * wh[:, :, None]).sum(1)
        pat = it.pattern[Th]
        tex = (pat == 5) | (pat == 6)
        base = (self.vcol_tri[Th] * wh[:, :, None]).sum(1)
        if tex.any():
            sz = it.size[Th[tex]]
            mu, mv = sz & 0xFFFF, sz >> 16
            tu = np.clip(np.floor(uv[tex, 0] * (mu + 1) / 256.0), 0, mu).astype(np.int64)
            tv = np.clip(np.floor(uv[tex, 1] * (mv + 1) / 256.0), 0, mv).astype(np.int64)
            addr = np.clip(it.base[Th[tex]] + tv * 256 + tu, 0, len(it.atlas) - 1)
            texel = it.atlas[addr, :3].astype(np.float64)
            shade = it.shade[Th[tex]]
            base[tex] = np.where(shade[:, None], texel * self.vcol_tri[Th[tex]].mean(1) / 255.0, texel)
        lensm = (pat == 7) & ((self.size_full[Th] & SL.LENS_SWITCHED) != 0)
        glow7 = (pat == 7) & ((self.size_full[Th] & 2) != 0)
        # world position and normal
        P = (it.pos[Th] * wh[:, :, None]).sum(1)
        N = (self.normal[Th] * wh[:, :, None]).sum(1)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
        V = eye - P
        dist = np.linalg.norm(V, axis=1)
        flip = (N * V).sum(1) < 0
        N[flip] *= -1
        if not night:
            col = base.copy()
            if lensm.any():  # lamps off: dim glass (Scene.hlsl PackShade: colour x 0.18 by day)
                col[lensm] = base[lensm] * 0.18
            fog = np.array(self.s.fog) * (255.0 if max(self.s.fog) <= 1.0 else 1.0)
            fk = (1.0 - np.exp(-dist * cpu_view.FOG_DENSITY))[:, None]
            col = col * (1 - fk) + fog * fk
            img = cpu_view.sky_image(self.s, W, H, lambda: _dirs(W, H, r, u, f, fx, fy)).reshape(-1, 3) \
                if self.s.sky_row else np.full((H * W, 3), 140.0)
            img[hit] = col
            return np.clip(img.reshape(H, W, 3), 0, 255).astype(np.uint8)
        # night
        b = base / 255.0
        acc = np.tile(NIGHT_AMBIENT * (0.8 + 0.2 * N[:, 1:2]).mean(), (len(b), 1)) * (0.8 + 0.2 * N[:, 1:2])
        lp = light_params(self.lights)
        chosen = pick_lit(lp, np.asarray(eye, float), target, None if lit == "all" else int(lit))
        for l in chosen:
            d = l["pos"] - P
            dl = np.linalg.norm(d, axis=1)
            near = dl < l["range"]
            if not near.any():
                continue
            ll = d[near] / np.maximum(dl[near, None], 1e-4)
            cosang = (-ll * l["dir"]).sum(1)
            cone = np.clip((cosang - l["cos_o"]) / max(l["cos_i"] - l["cos_o"], 1e-4), 0, 1)
            cone = cone * cone * (3 - 2 * cone)
            ndl = np.clip((N[near] * ll).sum(1), 0, 1)
            x = dl[near] / l["range"]
            win = np.clip(1 - x ** 4, 0, 1) ** 2
            acc[near] += l["col"][None, :] * (cone * win / (1 + LAMP_FALLOFF * x * x) * ndl ** LAMP_WRAP)[:, None]
        col = b * acc
        col[glow7] = b[glow7]           # lenses (and tunnel diffusers) glow
        col[lensm] = b[lensm] * 1.6     # night lamp lenses: x 1.6 with the city lamps on
        col = col * 255.0
        fk = (1.0 - np.exp(-dist * 0.0012))[:, None]
        col = col * (1 - fk) + NIGHT_FOG * fk
        img = np.tile(NIGHT_SKY, (H * W, 1)).astype(np.float64)
        img[hit] = col
        img = img.reshape(H, W, 3)
        # glow around the lenses
        em = np.zeros((H * W, 3))
        em[np.nonzero(hit)[0][glow7]] = col[glow7]
        em = em.reshape(H, W, 3)
        g = Image.fromarray(np.clip(em, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius=max(2, W // 240)))
        img = img + np.asarray(g, np.float64) * 0.9
        return np.clip(img, 0, 255).astype(np.uint8)


def _dirs(W, H, r, u, f, fx, fy):
    xs = (np.arange(W) + 0.5 - W / 2.0) / fx
    ys = -(np.arange(H) + 0.5 - H / 2.0) / fy
    X, Y = np.meshgrid(xs, ys)
    d = X[..., None] * r + Y[..., None] * u + f
    return d / np.linalg.norm(d, axis=2, keepdims=True)


def top_map(scrm_path, out_png, size=1600, title=None, info=None):
    """Top-down map: track surfaces, facades, racing lines, lamps by kind with their light pools
    (radius where the light falls to 10 % on the ground), the city / outskirts sections from
    <track>_lamps.json when present."""
    import json
    s = load_scrm(scrm_path)
    start, count = s.track_range()
    tri = s.indices[start:start + count].reshape(-1, 3)
    v = s.vertices
    P = v["pos"][tri].astype(np.float64)
    pat = v["pattern"][tri[:, 0]]
    alpha = v["color"][tri[:, 0]] >> 24
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ny = np.abs(n[:, 1]) / np.maximum(np.linalg.norm(n, axis=1), 1e-12)
    L = np.concatenate([p[:, :3] for p in s.paths])
    lo, hi = L.min(0) - 70, L.max(0) + 70
    scale = size / max(hi[0] - lo[0], hi[2] - lo[2])
    W, H = int((hi[0] - lo[0]) * scale) + 1, int((hi[2] - lo[2]) * scale) + 1
    img = Image.new("RGB", (W, H), (12, 14, 20))
    dr = ImageDraw.Draw(img)

    def xy(p):
        return ((p[0] - lo[0]) * scale, H - (p[2] - lo[2]) * scale)

    inside = (P[:, :, 0].max(1) > lo[0]) & (P[:, :, 0].min(1) < hi[0]) & (P[:, :, 2].max(1) > lo[2]) & (P[:, :, 2].min(1) < hi[2])
    up = np.nonzero(inside & (ny > 0.6) & ((pat >> 14) & 1 == 0))[0]
    order = up[np.argsort(P[up, :, 1].mean(1))]
    for t in order:
        fill = alpha[t] == 254
        c = (26, 30, 26) if fill else (54, 56, 60)
        dr.polygon([xy(q) for q in P[t]], fill=c)
    walls = np.nonzero(inside & (ny < 0.3) & ((pat & 0xFF) == 5) & ((pat >> 14) & 1 == 0))[0]
    for t in walls:
        if P[t, :, 1].max() - P[t, :, 1].min() > 3.0:
            dr.line([xy(P[t, 0]), xy(P[t, 1]), xy(P[t, 2])], fill=(70, 110, 160), width=1)
    for p in s.paths:
        dr.line([xy(q) for q in p[:, :3]], fill=(90, 90, 96), width=1)
    js = os.path.splitext(scrm_path)[0] + "_lamps.json"
    meta = json.load(open(js)) if os.path.exists(js) else None
    if meta:
        zc = {"city": (230, 70, 60), "outskirts": (230, 180, 40)}
        for sec in meta.get("sections", []):
            pts = [xy(q) for q in sec.get("edge", [])]
            for q in pts:
                dr.point(q, fill=zc.get(sec["zone"], (255, 255, 255)))
    lights = SL.read_lights(os.path.splitext(scrm_path)[0] + "_lights.bin") \
        if os.path.exists(os.path.splitext(scrm_path)[0] + "_lights.bin") else []
    lp = light_params(lights)
    for l, raw in zip(lp, lights):
        # pool: where the light on the ground below drops to 10 % of its peak (falloff, cone)
        thr = raw["throw"] if raw["throw"] > 0 else 6.0
        rad = 0.0
        for rr in np.linspace(0.5, l["range"], 60):
            d = math.hypot(rr, thr)
            if d > l["range"]:
                break
            x = d / l["range"]
            val = (1 - x ** 4) ** 2 / (1 + LAMP_FALLOFF * x * x)
            x0 = thr / l["range"]
            if val < 0.1 * (1 - x0 ** 4) ** 2 / (1 + LAMP_FALLOFF * x0 * x0):
                break
            rad = rr
        g = l["pos"] + l["dir"] * (thr / max(-l["dir"][1], 0.2))
        cx, cy = xy(g)
        R = rad * scale
        col = tuple(int(c) for c in np.clip(np.array(raw["rgb"]) * 0.9, 0, 255))
        if raw["kind"] == SL.KIND_TUNNEL:
            col = (120, 200, 255)
        dr.ellipse([cx - R, cy - R, cx + R, cy + R], outline=col)
    for raw in lights:
        x, y = xy(raw["pos"])
        c = {SL.KIND_TUNNEL: (120, 200, 255), SL.KIND_STREET: (255, 255, 255), SL.KIND_WALL: (0, 255, 200),
             SL.KIND_FLOOD: (255, 0, 255)}[raw["kind"]]
        rr = 4 if raw["kind"] == SL.KIND_FLOOD else 2
        dr.ellipse([x - rr, y - rr, x + rr, y + rr], fill=c)
    lab = title or os.path.basename(scrm_path)
    if info:
        lab += "  " + info
    dr.rectangle((0, 0, 9 + 6 * len(lab), 16), fill=(0, 0, 0))
    dr.text((4, 3), lab, fill=(255, 255, 255))
    leg = [("street lamp", (255, 255, 255)), ("wall lamp", (0, 255, 200)), ("floodlight mast", (255, 0, 255)),
           ("tunnel fixture", (120, 200, 255)), ("city", (230, 70, 60)), ("outskirts", (230, 180, 40))]
    for k, (name, c) in enumerate(leg):
        dr.rectangle((4, 22 + 14 * k, 14, 32 + 14 * k), fill=c)
        dr.text((18, 22 + 14 * k), name, fill=(220, 220, 220))
    img.save(out_png)
    return out_png


def model_sheet(out_png, size=360):
    """Every lamp model at LOD 0 / 1 / 2 by day (baked colours, lenses off) and LOD 0 by night
    (lenses lit), on a grey ground: what tools/street_lamps.py generates, with triangle counts."""
    import types
    rows = [("modern", "sodium", 2.6), ("modern2", "led", 3.4), ("highway", "sodium", 4.4), ("iron", "warm", None),
            ("wall_old", "warm", None), ("wall_modern", "led", None), ("flood", "flood", None)]
    tiles = []
    for name, colour, arm in rows:
        row = []
        for lod, night in ((0, False), (1, False), (2, False), (0, True)):
            m = SL.Mesh()
            if name == "flood":
                mast, spots = SL.flood_mast(lod)
                m.extend(mast)
                for sp in spots:
                    SL.flood_head(m, sp, np.array([1.0, -0.55, 0.0]) + [0.0, 0.0, sp[2] * 0.2])
                h, reach = 19.5, 2.0
            else:
                mdl = SL.model(name, lod, colour, arm)
                m.extend(mdl.mesh)
                h, reach = mdl.height, mdl.reach
            tris = m.tris()
            # ground plate
            g = SL.Mesh()
            g.poly([[-6, -0.01, -6], [6, -0.01, -6], [6, -0.01, 6], [-6, -0.01, 6]], (90, 92, 90), [0, 1, 0])
            if name.startswith("wall"):
                g.poly([[0.0, -3.0, -3], [0.0, 3.0, -3], [0.0, 3.0, 3], [0.0, -3.0, 3]], (150, 130, 110), [1, 0, 0])
            v, i = [], []
            SL.emit(m, v, i)
            SL.emit(g, v, i)
            P = np.array([x[0] for x in v])[np.asarray(i).reshape(-1, 3)]
            col = np.array([[x[3] & 255, (x[3] >> 8) & 255, (x[3] >> 16) & 255] for x in v], float)[np.asarray(i).reshape(-1, 3)]
            pat = np.array([x[4] for x in v])[np.asarray(i).reshape(-1, 3)[:, 0]]
            it = types.SimpleNamespace(pos=P)
            cy = (h * 0.55) if not name.startswith("wall") else 0.0
            span = max(h, reach * 2.0, 2.0)
            eye = np.array([reach * 0.5 + span * 0.55, cy + span * 0.12, -span * 1.05])
            tgt = np.array([reach * 0.45, cy, 0.0])
            W = H = size
            tb, wb, zb, _ = raster(it, eye, tgt, W, H)
            img = np.full((H, W, 3), 30.0 if night else 200.0)
            hit = tb >= 0
            c = (col[tb[hit]] * wb[hit][:, :, None]).sum(1)
            lens = pat[tb[hit]] == SL.P_PACK
            if night:
                c = np.where(lens[:, None], c, c * 0.18)
            else:
                c[lens] = c[lens] * 0.18
            img[hit] = c
            im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
            if night:
                em = np.zeros((H, W, 3))
                em[np.nonzero(hit)[0][lens], np.nonzero(hit)[1][lens]] = c[lens]
                gl = Image.fromarray(np.clip(em, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(4))
                im = Image.fromarray(np.clip(np.asarray(im, float) + np.asarray(gl, float), 0, 255).astype(np.uint8))
            cpu_view.label(im, "%s LOD %d %s: %d tris" % (name, lod, "night" if night else "day", tris))
            row.append(im)
        tiles.append(row)
    out = Image.new("RGB", (4 * size, len(tiles) * size))
    for r, row in enumerate(tiles):
        for c, im in enumerate(row):
            out.paste(im, (c * size, r * size))
    out.save(out_png)
    return out_png


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["map", "view", "models"])
    ap.add_argument("scrm")
    ap.add_argument("out")
    ap.add_argument("--at", default="100")
    ap.add_argument("--line", type=int, default=0)
    ap.add_argument("--high", type=float)
    ap.add_argument("--back", action="store_true")
    ap.add_argument("--lit", default="4")
    ap.add_argument("--size", default="960x540")
    ap.add_argument("--title", default="")
    ap.add_argument("--modes", default="day,night", help="views per position: day, night, all (every lamp lit)")
    a = ap.parse_args()
    if a.mode == "map":
        top_map(a.scrm, a.out, title=a.title or None)
        print(a.out)
        return 0
    if a.mode == "models":   # scrm unused: street_lamps_preview.py models - out.png
        print(model_sheet(a.out))
        return 0
    W, H = (int(x) for x in a.size.lower().split("x"))
    sc = Scene(a.scrm)
    rows = []
    for at in [float(x) for x in a.at.split(",")]:
        eye, tgt = cpu_view.chase(sc.s.paths[a.line].astype(np.float64), at, None, a.back, a.high)
        row = []
        for m in a.modes.split(","):
            if m == "day":
                im = sc.shade(eye, tgt, W, H, False)
            elif m == "night":
                im = sc.shade(eye, tgt, W, H, True, a.lit)
            else:
                im = sc.shade(eye, tgt, W, H, True, "all")
            pim = cpu_view.label(Image.fromarray(im), "%s%s at %.0f m: %s" % (
                a.title + " " if a.title else "", os.path.basename(a.scrm), at,
                {"day": "day (lamps off)", "night": "night, %s nearest lights" % a.lit,
                 "all": "night, every lamp lit"}[m]))
            row.append(pim)
        rows.append(row)
    cols = max(len(r) for r in rows)
    out = Image.new("RGB", (cols * W, len(rows) * H))
    for i, row in enumerate(rows):
        for j, im in enumerate(row):
            out.paste(im, (j * W, i * H))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    out.save(a.out)
    print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
