"""CPU previews and mesh checks of the environment damage dumps (OpenScreamerRTX --env-damage-dump DIR).

Reads the PLY files written by EnvironmentDamage::DumpPatch (patch<NN>_<label>.ply: every
vertex with its deformed and rest position, one colour per face from the wall's texel) and
writes, without any GPU:
  - patch<NN>_<label>.png: the wall patch before (rest) and after (deformed), seen from the road
    side and from above at an angle, a heat map of how far each part moved, and a horizontal
    section through the dent (rest grey, deformed red);
  - checks.txt: per dump, watertightness (vertices that coincide at rest still coincide after the
    deformation; open edges matched by position, before and after), faces turned over, the
    longest stretch of an edge, the largest displacement and where the patch meets the untouched
    track (displacement on its open boundary: must be ~0, or a crack would open).
The trample previews (trample_overview.png, trample_closeup.png) are written by the engine.

Space is Direct3D's left-handed one (+y up); images are rendered with tools/softraster.py.

Usage: python env_damage_preview.py DUMP_DIR [--out OUT_DIR]
"""

import argparse
import glob
import os
import re

import numpy as np
from PIL import Image, ImageDraw

import softraster as sr


class Patch:
    def __init__(self, path):
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        with open(path, "r") as f:
            header = []
            while True:
                line = f.readline()
                header.append(line.strip())
                if line.strip() == "end_header":
                    break
            nv = int(next(h for h in header if h.startswith("element vertex")).split()[2])
            nf = int(next(h for h in header if h.startswith("element face")).split()[2])
            comments = [h[8:] for h in header if h.startswith("comment ")]
            vtx = np.loadtxt(f, max_rows=nv, dtype=np.float64, ndmin=2)
            fac = np.loadtxt(f, max_rows=nf, dtype=np.int64, ndmin=2)
        self.comment = " | ".join(comments)
        self.pos = vtx[:, 0:3]
        self.normal = vtx[:, 3:6]
        self.rest = vtx[:, 6:9]
        self.scuff = vtx[:, 9]
        self.faces = fac[:, 1:4]
        self.color = fac[:, 4:7].astype(np.float64)
        m = re.search(r"kind (\S+) centre (\S+) (\S+) (\S+) normal (\S+) (\S+) (\S+)", self.comment)
        self.kind = m.group(1) if m else "?"
        self.centre = np.array([float(m.group(2)), float(m.group(3)), float(m.group(4))]) if m else self.rest.mean(0)
        self.wall_normal = np.array([float(m.group(5)), float(m.group(6)), float(m.group(7))]) if m else np.array([1.0, 0, 0])
        m = re.search(r"severity (\S+) depth (\S+) radius (\S+) ground (\S+) top (\S+) broken (\d)", self.comment)
        self.severity, self.depth, self.radius, self.ground, self.top = (
            (float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5))) if m else (0, 0, 1, 0, 1))
        self.broken = bool(int(m.group(6))) if m else False


def key(p):
    return tuple(np.round(p * 4000.0).astype(np.int64))


def checks(p):
    """Mesh checks of one dump (see the module docstring)."""
    out = {}
    disp = np.linalg.norm(p.pos - p.rest, axis=1)
    out["max displacement (m)"] = float(disp.max()) if len(disp) else 0.0
    # Coincident at rest -> coincident deformed.
    groups = {}
    for i, r in enumerate(p.rest):
        groups.setdefault(key(r), []).append(i)
    worst = 0.0
    for ids in groups.values():
        if len(ids) > 1:
            q = p.pos[ids]
            worst = max(worst, float(np.abs(q - q[0]).max()))
    out["coincident vertices apart after (m)"] = worst
    # Open edges by rest position (an edge used by one triangle): the patch's boundary and the
    # wall's own open edges; the deformation must not move the boundary where it meets the track.
    edges = {}
    for t, f in enumerate(p.faces):
        for k in range(3):
            a, b = key(p.rest[f[k]]), key(p.rest[f[(k + 1) % 3]])
            e = (a, b) if a < b else (b, a)
            edges.setdefault(e, []).append((f[k], f[(k + 1) % 3]))
    open_edges = [v[0] for v in edges.values() if len(v) == 1]
    out["open edges (by position)"] = len(open_edges)
    bd = [max(disp[a], disp[b]) for a, b in open_edges]
    out["largest displacement on an open edge (m)"] = float(max(bd)) if bd else 0.0
    # Boundary of the copy region: open edges far from the dent's reach must not move.
    # Faces turned over and stretched edges.
    a0, b0, c0 = p.rest[p.faces[:, 0]], p.rest[p.faces[:, 1]], p.rest[p.faces[:, 2]]
    a1, b1, c1 = p.pos[p.faces[:, 0]], p.pos[p.faces[:, 1]], p.pos[p.faces[:, 2]]
    n0 = np.cross(b0 - a0, c0 - a0)
    n1 = np.cross(b1 - a1, c1 - a1)
    area = np.linalg.norm(n0, axis=1)
    big = area > 1e-6
    out["faces"] = int(len(p.faces))
    out["faces turned over"] = int(np.sum((np.einsum("ij,ij->i", n0, n1) < 0) & big))
    stretch = 1.0
    for (u0, v0, u1, v1) in ((a0, b0, a1, b1), (b0, c0, b1, c1), (c0, a0, c1, a1)):
        l0 = np.linalg.norm(v0 - u0, axis=1)
        l1 = np.linalg.norm(v1 - u1, axis=1)
        ok = l0 > 0.02
        if ok.any():
            stretch = max(stretch, float((l1[ok] / l0[ok]).max()))
    out["longest edge stretch (x)"] = stretch
    out["longest edge at rest (m)"] = float(max(np.linalg.norm(b0 - a0, axis=1).max(), np.linalg.norm(c0 - b0, axis=1).max(),
                                               np.linalg.norm(a0 - c0, axis=1).max()))
    return out


def shade(p, pos, base):
    """Per-vertex colour: face colour x a little N.L (preview only; the engine draws the original look)."""
    a, b, c = pos[p.faces[:, 0]], pos[p.faces[:, 1]], pos[p.faces[:, 2]]
    n = np.cross(b - a, c - a)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    L = np.array([0.4, 0.8, -0.45])
    L /= np.linalg.norm(L)
    k = 0.45 + 0.55 * np.abs(n @ L)
    col = np.repeat((base * k[:, None]), 3, axis=0)
    return col


def render(p, pos, colors, view, size=(420, 340), extent=None):
    """view: 'front' (from the road along the wall normal) or 'top' (from above, at an angle)."""
    c = p.centre
    n = p.wall_normal / max(np.linalg.norm(p.wall_normal), 1e-9)
    if view == "front":
        eye = c + n * 6.0 + np.array([0, 0.4, 0])
    else:
        eye = c + n * 3.5 + np.array([0, 5.0, 0])
    cam = sr.look_at(eye, c)
    canvas = sr.Canvas(size[0], size[1], bg=(26, 28, 34))
    tri = np.arange(len(pos)).reshape(-1, 3)
    sr.draw(canvas, pos, tri, colors, cam=cam, ortho=extent or max(1.2, p.radius * 1.15), cull=False)
    return Image.fromarray(canvas.image())


def heat(p, size=(420, 340)):
    disp = np.linalg.norm(p.pos - p.rest, axis=1)
    m = max(disp.max(), 1e-6)
    t = disp / m
    col = np.stack([255 * np.clip(t * 2, 0, 1), 255 * np.clip(2 - t * 2, 0, 1) * np.clip(t * 2, 0.15, 1), 60 * (1 - t)], 1)
    return render(p, p.rest, col, "front", size), m


def section(p, size=(420, 340)):
    """Horizontal cut through the dent at its height: rest (grey) and deformed (red) outlines."""
    y = p.centre[1]
    if p.kind in ("fence", "post"):
        y = p.ground + 0.8 * max(p.top - p.ground, 0.5)
    img = Image.new("RGB", size, (26, 28, 34))
    dr = ImageDraw.Draw(img)
    n = p.wall_normal / max(np.linalg.norm(p.wall_normal), 1e-9)
    along = np.cross([0, 1, 0], n)
    along /= max(np.linalg.norm(along), 1e-9)
    scale = size[0] / (2.4 * max(p.radius, 0.6))
    def to_px(q):
        d = q - p.centre
        return (size[0] / 2 + np.dot(d, along) * scale, size[1] * 0.35 - np.dot(d, n) * scale)
    for pts, col, w in ((p.rest, (150, 150, 150), 1), (p.pos, (240, 70, 60), 2)):
        segs = []
        for f in p.faces:
            # Cut of the rest triangle with the plane y (rest heights decide, both shapes drawn).
            ys = p.rest[f, 1] - y
            cut = []
            for k in range(3):
                i, j = f[k], f[(k + 1) % 3]
                a, b = ys[k], ys[(k + 1) % 3]
                if (a < 0) != (b < 0):
                    s = a / (a - b)
                    cut.append(pts[i] + (pts[j] - pts[i]) * s)
            if len(cut) == 2:
                segs.append(cut)
        for a, b in segs:
            dr.line([to_px(a), to_px(b)], fill=col, width=w)
    dr.text((6, size[1] - 16), f"section at y = {y:.2f} m (road side up, 1 m = {scale:.0f} px)", fill=(220, 220, 220))
    return img


def sheet(p, out_dir):
    base = p.color
    before = render(p, p.rest, shade(p, p.rest, base), "front")
    after = render(p, p.pos, shade(p, p.pos, base), "front")
    before_top = render(p, p.rest, shade(p, p.rest, base), "top")
    after_top = render(p, p.pos, shade(p, p.pos, base), "top")
    hm, m = heat(p)
    sec = section(p)
    W, H = 420, 340
    img = Image.new("RGB", (W * 3 + 40, H * 2 + 70), (16, 17, 20))
    dr = ImageDraw.Draw(img)
    dr.text((10, 8), f"{p.name}: {p.kind}, severity {p.severity:.1f} m/s, "
                     f"{'lean %.2f rad' % p.depth if p.kind in ('fence', 'post') else 'depth %.3f m' % p.depth}"
                     f"{' (broken)' if p.broken else ''}, radius {p.radius:.2f} m, {len(p.faces)} triangles", fill=(235, 235, 235))
    for (im, x, y, cap) in ((before, 10, 30, "before (rest), from the road"), (after, 20 + W, 30, "after, from the road"),
                            (hm, 30 + 2 * W, 30, f"moved: 0 .. {m:.3f} m (green .. red)"),
                            (before_top, 10, 50 + H, "before, from above"), (after_top, 20 + W, 50 + H, "after, from above"),
                            (sec, 30 + 2 * W, 50 + H, "section: rest grey, deformed red")):
        img.paste(im, (x, y))
        dr.text((x + 4, y + 4), cap, fill=(250, 250, 120))
    path = os.path.join(out_dir, p.name + ".png")
    img.save(path)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dump_dir")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    out_dir = a.out or os.path.join(a.dump_dir, "previews")
    os.makedirs(out_dir, exist_ok=True)
    lines = []
    for path in sorted(glob.glob(os.path.join(a.dump_dir, "patch*.ply"))):
        p = Patch(path)
        c = checks(p)
        png = sheet(p, out_dir)
        lines.append(f"{p.name} ({p.kind}, {p.severity:.1f} m/s): " + ", ".join(
            f"{k} {v:.4f}" if isinstance(v, float) else f"{k} {v}" for k, v in c.items()) + f" -> {os.path.basename(png)}")
        print(lines[-1])
    with open(os.path.join(out_dir, "checks.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    path = swatches(out_dir)
    print("decal swatches ->", path)


# ---- Decal patterns on the CPU (a port of PSDecal in shaders/EnvDamage.hlsl) ---------------------

def _frac(x):
    return x - np.floor(x)


def _smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _hash21(x, y):
    x = _frac(x * 123.34)
    y = _frac(y * 456.21)
    d = x * (x + 45.32) + y * (y + 45.32)
    return _frac((x + d) * (y + d))


def _noise2(x, y):
    ix, iy = np.floor(x), np.floor(y)
    fx, fy = x - ix, y - iy
    fx = fx * fx * (3 - 2 * fx)
    fy = fy * fy * (3 - 2 * fy)
    a, b = _hash21(ix, iy), _hash21(ix + 1, iy)
    c, e = _hash21(ix, iy + 1), _hash21(ix + 1, iy + 1)
    return (a + (b - a) * fx) * (1 - fy) + (c + (e - c) * fx) * fy


def _fbm2(x, y):
    return 0.55 * _noise2(x, y) + 0.3 * _noise2(x * 2.13 + 7.3, y * 2.13 + 7.3) + 0.15 * _noise2(x * 4.37 + 1.7, y * 4.37 + 1.7)


def _over(c, albedo):
    return np.clip(np.asarray(c) / np.maximum(np.asarray(albedo), 0.06), 0.05, 4.0)


def decal_factor(kind, u, v, half_u, half_v, paint, paint_amount, albedo, rubber=0.0, gouge=0.5, seed=13.0):
    """Factor m (H, W, 3) the decal multiplies the surface colour with (weight 1, facing the camera)."""
    s, t = u * half_u, v * half_v
    m = np.ones(u.shape + (3,))
    lerp = lambda a, b, w: a + (b - a) * w[..., None]
    if kind == 0:  # scrape
        end_u = 1 - _smooth(0.75, 1.0, np.abs(u))
        band = 1 - _smooth(0.45, 1.0, np.abs(v))
        streak = _fbm2(s * 0.7 + seed, t * 42.0 + seed * 0.3)
        m = lerp(m, _over(paint, albedo), paint_amount * _smooth(0.4, 0.56, streak) * band * end_u * 0.9)
        rub = _fbm2(s * 0.5 - seed, t * 16.0 + 3.1)
        m = lerp(m, 0.2, rubber * _smooth(0.45, 0.72, rub) * band * end_u)
        groove = np.abs(_frac(t * 7.0 + _noise2(s * 0.7, np.full_like(s, seed)) * 0.8 + seed) - 0.5) * 2
        line = (1 - _smooth(0.0, 0.12, groove)) * _smooth(0.35, 0.6, _noise2(s * 2.0 + seed, t * 3.0))
        rim = np.clip((1 - _smooth(0.12, 0.3, groove)) - (1 - _smooth(0.0, 0.12, groove)), 0, 1)
        m = lerp(m, 0.42, gouge * line * band * end_u)
        m = lerp(m, 1.35, gouge * rim * 0.5 * band * end_u)
    elif kind == 3:  # crumple
        r = np.hypot(u, v)
        core = 1 - _smooth(0.35, 1.0, r)
        crumple = _fbm2(u * 5 + seed, v * 5 + seed)
        m = m * (1 + ((0.55 + 0.8 * crumple) - 1) * core * 0.7)[..., None]
        scratch = np.abs(_frac(t * 9 + s * 0.6 + _noise2(s * 1.3, t * 2 + seed) * 0.7) - 0.5) * 2
        m = m * (1 + 0.45 * (1 - _smooth(0.0, 0.1, scratch)) * core * gouge)[..., None]
        smear = _smooth(0.4, 0.7, _fbm2(s * 2 + seed, t * 18)) * (1 - _smooth(0.5, 1.0, r))
        m = lerp(m, _over(paint, albedo) * m, smear * paint_amount * 0.85)
    elif kind == 4:  # crack
        qx, qy = s / half_u, t / half_u
        r = np.hypot(qx, qy)
        crush_r = 0.32 + 0.06 * _noise2(qx * 6 + seed, qy * 6 + seed)
        crushed = 1 - _smooth(crush_r - 0.05, crush_r, r)
        specks = _smooth(0.62, 0.8, _noise2(qx * 40 + seed, qy * 40 + seed))
        m = m * (1 + ((1.32 + (0.55 - 1.32) * specks) - 1) * crushed)[..., None]
        ring = (1 - _smooth(0.0, 0.05, np.abs(r - crush_r - 0.02))) * (0.6 + 0.4 * _noise2(qx * 20, qy * 20))
        m = m * (1 - 0.55 * ring)[..., None]
        crack = np.zeros_like(r)
        for k in range(7):
            a = 6.2832 * (k + _hash21(np.array(seed), np.array(float(k))) * 0.8) / 7.0
            dx, dy = np.cos(a), np.sin(a)
            length = 0.55 + 0.4 * _hash21(np.array(float(k)), np.array(seed + 3.0))
            along = qx * dx + qy * dy
            off = (_noise2(along * 9.0, np.full_like(along, k + seed)) - 0.5) * 0.08
            px, py = qx + dy * off, qy - dx * off
            al = np.clip(px * dx + py * dy, 0, length)
            dd = np.hypot(px - dx * al, py - dy * al)
            width = 0.008 * (1 - al / length) + 0.0025
            crack = np.maximum(crack, (1 - _smooth(width, width * 2.2, dd)) * (al >= crush_r * 0.8))
        m = m * (1 - 0.62 * crack)[..., None]
        smear = _smooth(0.45, 0.7, _fbm2(s * 3 + seed, t * 14)) * (1 - _smooth(0.2, 0.7, r))
        m = lerp(m, _over(paint, albedo) * m, smear * paint_amount * 0.6)
    else:  # mud
        edge = 1 - _smooth(0.55, 1.0, np.abs(v))
        end_u = 1 - _smooth(0.8, 1.0, np.abs(u))
        tread = _smooth(0.3, 0.55, _frac(s * 14 + np.abs(t) * 6 + seed))
        breakup = _smooth(0.2, 0.65, _fbm2(s * 2.5 + seed, t * 11))
        cover = paint_amount * edge * end_u * (0.45 + 0.55 * breakup) * (0.85 + 0.15 * tread)
        m = lerp(m, _over(paint, albedo), cover)
        m = lerp(m, 0.6, gouge * edge * end_u * breakup * 0.5)
    return m


def swatches(out_dir):
    """The four decal kinds on flat surfaces (surface colour x the decal's factor), as the decal pass
    would leave them on a sunlit wall / verge: a CPU reference for the GPU turn."""
    W, H = 480, 240
    specs = [
        ("scrape: red paint, rubber, gouges on a grey wall (2.4 x 0.36 m)", 0, 1.2, 0.18, (0.75, 0.08, 0.06), 0.8,
         (0.55, 0.55, 0.53), 0.6, 0.7),
        ("scrape: blue paint on a galvanised rail", 0, 1.2, 0.14, (0.1, 0.2, 0.7), 0.9, (0.62, 0.64, 0.66), 0.2, 0.5),
        ("crumple: metal barrier hit at 21 m/s (1.6 x 0.9 m)", 3, 0.8, 0.45, (0.75, 0.08, 0.06), 0.7, (0.6, 0.62, 0.64), 0.2, 0.7),
        ("crack: concrete wall hit at 22 m/s (1.6 x 1.6 m)", 4, 0.8, 0.8, (0.9, 0.85, 0.1), 0.7, (0.62, 0.6, 0.55), 0.2, 0.7),
        ("mud: tyre track over grass, sliding (1.4 x 0.5 m)", 5, 0.7, 0.25, (0.16, 0.12, 0.08), 0.8, (0.3, 0.45, 0.18), 0.0, 0.6),
        ("mud: tyre track over sand", 5, 0.7, 0.22, (0.4, 0.3, 0.2), 0.7, (0.72, 0.6, 0.42), 0.0, 0.2),
    ]
    img = Image.new("RGB", (W * 2 + 30, (H + 30) * 3 + 10), (16, 17, 20))
    dr = ImageDraw.Draw(img)
    for i, (cap, kind, hu, hv, paint, amount, albedo, rubber, gouge) in enumerate(specs):
        # Box a little larger than the mark: the surface around it shows through.
        uu, vv = np.meshgrid(np.linspace(-1.15, 1.15, W), np.linspace(1.15, -1.15, H))
        m = decal_factor(kind, uu, vv, hu, hv, paint, amount, albedo, rubber, gouge)
        inside = (np.abs(uu) <= 1) & (np.abs(vv) <= 1)
        m[~inside] = 1.0
        # A little texture on the surface (so the factor's effect reads as it would on a wall).
        grain = 0.9 + 0.2 * _fbm2(uu * hu * 6 + 3, vv * hv * 6 + 5)
        col = np.asarray(albedo)[None, None, :] * grain[..., None] * m
        tile = Image.fromarray(np.clip(col * 255, 0, 255).astype(np.uint8))
        x, y = 10 + (i % 2) * (W + 10), 10 + (i // 2) * (H + 30)
        img.paste(tile, (x, y + 18))
        dr.text((x, y + 2), cap, fill=(235, 235, 235))
    path = os.path.join(out_dir, "decal_swatches.png")
    img.save(path)
    return path


if __name__ == "__main__":
    main()
