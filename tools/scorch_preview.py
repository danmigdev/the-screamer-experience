"""CPU previews of the jet scorch (feat/jet-scorch): char on paint and soot on glass behind the
Bullet's thruster, from the damage dumps (OpenScreamerRTX --damage-dump DIR, CarDamage::DumpCar's
PLY with the `heat` and `scorch` columns), without any GPU.

Writes into OUT (default DUMP/previews):
  - sheet_scorch_progress.png: the car held behind the Bullet (--scorch-test) at each checkpoint,
    the look (the shader's mapping, per face) over the dose map;
  - sheet_scorch_before_after.png: before / after from four sides, the look, the char dose and the
    soot dose;
  - sheet_scorch_cars.png: every car of the run that took any dose (car<K>_end.ply), look and dose;
  - char_mapping.png: the colour mapping of shaders/Damage.hlsli (ScorchPaint, DamageSoot,
    SootRadiance) rendered per pixel on the CPU: swatches of several paints over the dose, a bonnet
    patch under a jet-shaped dose field (heat tint, temper ring, char, crazing and blisters), and the
    soot film over glass from outside and inside;
  - scorch_checks.txt: per dump the dose statistics (max, area tinted / charred / sooted).

The noise functions are float32 ports of Damage.hlsli (DamageHash, DamageNoise,
DamageCrackDistance): the patterns match the shader's in kind, not bit for bit (GPU float maths).

Usage: python scorch_preview.py DUMP_DIR [--out OUT_DIR] [--size 300x210]
"""

import argparse
import glob
import math
import os
import re
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import damage_preview as dp  # noqa: E402  (VIEWS, camera, fonts, sheets)

F32 = np.float32


# ---- PLY with the scorch columns ---------------------------------------------------------------

class ScorchMesh:
    def __init__(self, path):
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        props = []
        with open(path, "r") as f:
            header = []
            while True:
                line = f.readline()
                header.append(line.strip())
                if line.strip() == "end_header":
                    break
            mode = None
            for h in header:
                if h.startswith("element vertex"):
                    nv = int(h.split()[2])
                    mode = "v"
                elif h.startswith("element face"):
                    nf = int(h.split()[2])
                    mode = "f"
                elif h.startswith("property") and mode == "v":
                    props.append(h.split()[-1])
            self.comment = " ".join(h[8:] for h in header if h.startswith("comment OpenScreamer"))
            vtx = np.loadtxt(f, max_rows=nv, dtype=np.float64, ndmin=2)
            fac = np.loadtxt(f, max_rows=nf, dtype=np.int64, ndmin=2)
        col = {p: i for i, p in enumerate(props)}
        self.pos = vtx[:, 0:3]
        self.rest = vtx[:, 6:9]
        self.normal = vtx[:, 3:6]
        self.flags = vtx[:, col["flags"]].astype(np.int64)
        self.lit = vtx[:, col["lit"]].astype(np.int64)
        self.heat = vtx[:, col["heat"]] if "heat" in col else np.zeros(nv)
        self.scorch = vtx[:, col["scorch"]] if "scorch" in col else np.zeros(nv)
        self.scuff = vtx[:, col["scuff"]]
        self.crack = vtx[:, col["crack"]]
        self.dark = vtx[:, col["dark"]]
        self.lamp = vtx[:, col["lamp"]].astype(np.int64)
        self.faces = fac[:, 1:4]
        self.part = fac[:, 4]
        self.color = fac[:, 5:8] / 255.0
        m = re.search(r"car (\d+) model (\d+) (\S+) t ([0-9.]+)", self.comment)
        self.car, self.model, self.label, self.time = (int(m.group(1)), int(m.group(2)), m.group(3), float(m.group(4))) \
            if m else (-1, -1, "?", 0.0)
        f = self.faces
        self.glass = ((self.flags[f] & 1) != 0).all(axis=1)
        self.face_dose = self.scorch[f].mean(axis=1)
        self.centroid = self.rest[f].mean(axis=1)
        a, b, c = self.rest[f[:, 0]], self.rest[f[:, 1]], self.rest[f[:, 2]]
        self.area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)


# ---- Damage.hlsli, float32 ---------------------------------------------------------------------

def frac(x):
    return x - np.floor(x)


def smoothstep(e0, e1, x):
    t = np.clip((x - F32(e0)) / F32(e1 - e0), 0, 1).astype(F32)
    return t * t * (F32(3) - F32(2) * t)


def dhash(p):
    p = frac(p * F32(0.3183099) + F32(0.1)).astype(F32)
    p = p * F32(17.0)
    return frac(p[..., 0] * p[..., 1] * p[..., 2] * (p[..., 0] + p[..., 1] + p[..., 2]))


def dnoise(p):
    p = np.asarray(p, F32)
    i = np.floor(p)
    f = frac(p)
    f = f * f * (F32(3) - F32(2) * f)
    fx, fy, fz = f[..., 0], f[..., 1], f[..., 2]

    def h(dx, dy, dz):
        return dhash(i + np.array([dx, dy, dz], F32))

    def lerp(a, b, t):
        return a + (b - a) * t

    return lerp(lerp(lerp(h(0, 0, 0), h(1, 0, 0), fx), lerp(h(0, 1, 0), h(1, 1, 0), fx), fy),
                lerp(lerp(h(0, 0, 1), h(1, 0, 1), fx), lerp(h(0, 1, 1), h(1, 1, 1), fx), fy), fz)


def crack_distance(p):
    p = np.asarray(p, F32)
    cell = np.floor(p)
    d1 = np.full(p.shape[:-1], 1e9, F32)
    d2 = np.full(p.shape[:-1], 1e9, F32)
    for z in (-1, 0, 1):
        for y in (-1, 0, 1):
            for x in (-1, 0, 1):
                c = cell + np.array([x, y, z], F32)
                site = c + np.stack([dhash(c), dhash(c + F32(17.1)), dhash(c + F32(31.7))], axis=-1)
                d = ((p - site) ** 2).sum(axis=-1)
                d2 = np.where(d < d1, d1, np.minimum(d2, d))
                d1 = np.minimum(d1, d)
    return np.sqrt(d2) - np.sqrt(d1)


def mix(a, b, t):
    t = np.asarray(t, F32)
    if t.ndim == a.ndim - 1:
        t = t[..., None]
    return a + (b - a) * t


SUN_MODEL = np.array([0.35, 0.80, -0.48], F32)  # light for the blisters in the previews (model space)
SUN_MODEL /= np.linalg.norm(SUN_MODEL)


def blisters(p, amount):
    q = p * F32(34.0)
    e = F32(0.3)
    h = smoothstep(0.55, 0.85, dnoise(q))
    g = np.stack([smoothstep(0.55, 0.85, dnoise(q + np.array([e, 0, 0], F32))),
                  smoothstep(0.55, 0.85, dnoise(q + np.array([0, e, 0], F32))),
                  smoothstep(0.55, 0.85, dnoise(q + np.array([0, 0, e], F32)))], axis=-1) - h[..., None]
    slope = g * F32(0.002 * 34.0 / 0.3)
    lit = np.clip(1.0 - 2.5 * (slope @ SUN_MODEL), 0.6, 1.35) * (0.92 + 0.16 * h)
    return 1.0 + (lit - 1.0) * amount


def scorch_paint(base, dose, p):
    """ScorchPaint of Damage.hlsli: base (..., 3), dose (...), p model space (..., 3)."""
    base = np.asarray(base, F32)
    p = np.asarray(p, F32)
    n1 = dnoise(p * F32(6.0))
    n2 = dnoise(p * F32(21.0) + F32(7.3))
    e = np.clip(dose * (0.78 + 0.32 * n1 + 0.14 * n2), 0, 1).astype(F32)
    lum = base @ np.array([0.30, 0.55, 0.15], F32)
    brown = smoothstep(0.03, 0.32, e)
    tinted = mix(base, lum[..., None] * np.ones(3, F32), 0.45) * np.array([0.95, 0.74, 0.50], F32) + \
        np.array([0.035, 0.018, 0.0], F32)
    c = mix(base, tinted, brown * 0.8)
    band = smoothstep(0.24, 0.36, e) * (1.0 - smoothstep(0.42, 0.56, e))
    temper = mix(np.broadcast_to(np.array([0.36, 0.24, 0.34], F32), c.shape),
                 np.broadcast_to(np.array([0.17, 0.22, 0.42], F32), c.shape),
                 np.clip((e - 0.30) * 7.0 + 0.4 * (n2 - 0.5), 0, 1))
    c = mix(c, temper * (0.55 + 0.6 * lum)[..., None], band * (0.35 + 0.25 * n1))
    charred = smoothstep(0.40, 0.82, e)
    soot = mix(np.broadcast_to(np.array([0.050, 0.038, 0.030], F32), c.shape),
               np.broadcast_to(np.array([0.105, 0.080, 0.058], F32), c.shape), n2)
    c = mix(c, soot, charred)
    burnt = smoothstep(0.80, 0.98, e)
    if np.any(burnt > 0):
        lines = 1.0 - smoothstep(0.0, 0.035, crack_distance(p * F32(19.0)))
        c = mix(c, np.broadcast_to(np.array([0.30, 0.29, 0.27], F32), c.shape), lines * burnt * 0.5)
        c = c * blisters(p, burnt)[..., None]
    return np.clip(c, 0, 1)


def soot_cover(dose, p):
    """DamageSoot: film coverage 0..0.3."""
    p = np.asarray(p, F32)
    streak = dnoise(p * np.array([7.0, 2.5, 1.6], F32)) * 0.6 + dnoise(p * F32(23.0)) * 0.4
    return np.where(dose > 0, 0.30 * np.clip(dose * (0.7 + 0.6 * streak), 0, 1), 0.0)


FOG = np.array([0.62, 0.70, 0.78], F32)  # a clear noon's fog / horizon colour (MAP1-like)
SUN = np.array([1.0, 0.97, 0.90], F32)


def soot_radiance(n_dot_sun, view_dot_sun, inside):
    """SootRadiance: from outside (n.sun), from inside (forward scattering along -v.sun)."""
    albedo = np.array([0.24, 0.20, 0.16], F32)
    if not inside:
        return albedo * (0.75 * FOG + 0.6 * max(n_dot_sun, 0.0) * SUN)
    forward = max(view_dot_sun, 0.0) ** 8
    return albedo * (0.9 * FOG + 1.4 * forward * SUN) + 0.06 * FOG


GLASS_OUTSIDE = np.array([0.20, 0.24, 0.27], F32)  # dark cabin through tinted glass plus the sky's reflection


def face_look(m):
    """Per-face colour of a dump as the shader would make it (original look, unlit)."""
    col = m.color.astype(F32).copy()
    paint = ~m.glass & (m.face_dose > 0)
    if paint.any():
        col[paint] = scorch_paint(col[paint], m.face_dose[paint].astype(F32), m.centroid[paint].astype(F32))
    g = m.glass
    if g.any():
        s = soot_cover(m.face_dose[g], m.centroid[g])
        rad = soot_radiance(0.5, 0.0, False)
        col[g] = GLASS_OUTSIDE * (1 - s[:, None]) + rad * s[:, None]
    return np.clip(col, 0, 1)


def face_heatmap(m, value, vmax, glass_only=None):
    import matplotlib
    cmap = matplotlib.colormaps["inferno"]
    v = np.clip(value / vmax, 0, 1)
    out = cmap(0.12 + 0.88 * v)[:, :3]
    out = np.where((v > 0.004)[:, None], out, np.array([0.80, 0.80, 0.82]))
    if glass_only is True:
        out = np.where(m.glass[:, None], out, np.array([0.88, 0.88, 0.9]))
    elif glass_only is False:
        out = np.where(m.glass[:, None], np.array([0.62, 0.78, 0.86]), out)
    return out


def render(m, view, size, scale, centre, face_rgb, title=None, ss=2):
    p = (m.pos - centre) * np.array([1.0, 1.0, -1.0])  # left-handed model space -> right-handed
    d = dp.VIEWS[view] if isinstance(view, str) else (view[0], view[1], -view[2])
    R = dp.camera(d)
    q = p @ R.T
    W, H = size[0] * ss, size[1] * ss
    sx = W / 2 + q[:, 0] * scale * ss
    sy = H / 2 - q[:, 1] * scale * ss
    f = m.faces
    n = dp.face_normals(q, f)
    nl = np.linalg.norm(n, axis=1)
    n = n / np.maximum(nl, 1e-12)[:, None]
    light = np.array([-0.35, 0.55, 0.76])
    light /= np.linalg.norm(light)
    shade = 0.45 + 0.55 * np.abs(n @ light)
    rgb = np.clip(face_rgb * shade[:, None], 0, 1)
    hidden = ((m.flags[f] & 4) != 0).all(axis=1)
    # Back faces culled by their vertex normals (the exporter's point out of the body; the inner
    # skin of feat/glitch-fixes is every body polygon again, reversed): what the GPU shows.
    vn = (m.normal[f].mean(axis=1) * np.array([1.0, 1.0, -1.0])) @ R.T
    hidden |= vn[:, 2] < 0.0
    # Painter's order; glass a little in front of the dark faces coplanar with it (what the depth
    # layers do on the GPU).
    order = np.argsort(q[f, 2].mean(axis=1) + 0.05 * m.glass)
    img = Image.new("RGB", (W, H), (236, 238, 242))
    dr = ImageDraw.Draw(img)
    for i in order:
        if hidden[i] or nl[i] < 1e-12:
            continue
        a, b, c = f[i]
        r, g, bl = (rgb[i] * 255).astype(int)
        dr.polygon([(sx[a], sy[a]), (sx[b], sy[b]), (sx[c], sy[c])], fill=(r, g, bl))
    img = img.resize(size, Image.LANCZOS)
    if title:
        ImageDraw.Draw(img).text((6, 4), title, fill=(20, 20, 30), font=dp.FONT)
    return img


def stats(m):
    paint = ~m.glass & (m.part == 0)
    glass = m.glass & (m.part == 0)
    d = m.face_dose
    # Packed dose bits against the float dose (what the shader gets: round(dose x 31)).
    bits = (m.flags >> 3) & 31
    err = np.abs(bits / 31.0 - m.scorch).max() if len(bits) else 0.0
    return {
        "char_max": float(m.scorch[(m.flags & 1) == 0].max()) if ((m.flags & 1) == 0).any() else 0.0,
        "soot_max": float(m.scorch[(m.flags & 1) != 0].max()) if ((m.flags & 1) != 0).any() else 0.0,
        "heat_now_max": float(m.heat.max()),
        "tinted_m2": float(m.area[paint & (d >= 0.1)].sum()),
        "charred_m2": float(m.area[paint & (d >= 0.6)].sum()),
        "sooted_m2": float(m.area[glass & (d >= 0.1)].sum()),
        "dose_bits_max": int(bits.max()),
        "bits_vs_dose_max_err": float(err),
    }


def framing(meshes):
    allp = np.concatenate([x.pos for x in meshes])
    centre = (allp.min(axis=0) + allp.max(axis=0)) / 2
    radius = np.linalg.norm(allp - centre, axis=1).max()
    return centre, radius


# ---- The colour mapping, per pixel ---------------------------------------------------------------

PAINTS = [("red", (0.62, 0.08, 0.06)), ("yellow", (0.86, 0.70, 0.10)), ("blue", (0.10, 0.22, 0.62)),
          ("white", (0.86, 0.86, 0.84)), ("silver", (0.62, 0.64, 0.66)), ("black", (0.06, 0.06, 0.07)),
          ("green", (0.10, 0.42, 0.18))]


def mapping_sheet(path):
    sw, sh = 46, 46
    doses = np.linspace(0.0, 1.0, 21)
    left = 70
    W = left + sw * len(doses) + 20
    rows = len(PAINTS)
    patch_h = 260
    H = 40 + rows * sh + 30 + patch_h + 40 + 150 + 20
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((8, 6), "Jet scorch colour mapping (Damage.hlsli ScorchPaint, CPU port): dose 0 -> 1 left to right",
           fill=(0, 0, 0), font=dp.FONT)
    for j, dv in enumerate(doses):
        d.text((left + j * sw + 8, 24), f"{dv:.2f}", fill=(60, 60, 60), font=dp.FONT)
    # Swatches: a 46x46 patch of a panel (4.6 cm per pixel... 1 cm per pixel), uniform dose.
    yy, xx = np.mgrid[0:sh, 0:sw].astype(F32)
    for r, (name, rgb) in enumerate(PAINTS):
        d.text((6, 40 + r * sh + 16), name, fill=(0, 0, 0), font=dp.FONT)
        for j, dv in enumerate(doses):
            p = np.stack([xx * 0.01 + j * 0.7, np.full_like(xx, 1.0), yy * 0.01 + r * 0.9], axis=-1)
            base = np.broadcast_to(np.array(rgb, F32), p.shape)
            c = scorch_paint(base, np.full(xx.shape, dv, F32), p) if dv > 0 else base
            img.paste(Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8)), (left + j * sw, 40 + r * sh))
    # A bonnet patch (2.4 m x 0.9 m, 3 mm per pixel) under a jet-shaped dose field: hottest where the
    # jet meets the nose, falling off across and along it.
    y0 = 40 + rows * sh + 30
    d.text((8, y0 - 18), "Bonnet patch, jet from the left (4 mm per pixel): tint, temper ring, char, crazing, blisters",
           fill=(0, 0, 0), font=dp.FONT)
    pw = (W - 30) // 2
    ph = patch_h
    yy, xx = np.mgrid[0:ph, 0:pw].astype(F32)
    u = xx * F32(0.004)
    v = (yy - ph / 2) * F32(0.004)
    dose = np.clip(1.25 * np.exp(-(v / (0.18 + 0.12 * u)) ** 2) * (1.0 / (1.0 + (np.maximum(u - 0.3, 0) / 0.9) ** 2)),
                   0, 1).astype(F32)
    p = np.stack([v, np.full_like(u, 1.0), -2.5 + u], axis=-1)
    for k, rgb in enumerate([(0.62, 0.08, 0.06), (0.62, 0.64, 0.66)]):
        base = np.broadcast_to(np.array(rgb, F32), p.shape)
        c = scorch_paint(base, dose, p)
        img.paste(Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8)), (10 + k * (pw + 10), y0))
    # Soot film on glass: coverage over the dose (outside: over the dark glass; inside: over a bright
    # sky view, with the haze; the last two: looking into the sun from inside).
    y1 = y0 + ph + 40
    d.text((8, y1 - 18), "Soot film on glass (DamageSoot, SootRadiance): outside, inside, inside towards the sun",
           fill=(0, 0, 0), font=dp.FONT)
    bands = [("outside", GLASS_OUTSIDE, soot_radiance(0.5, 0.0, False), 0.0),
             ("inside", np.array([0.55, 0.62, 0.70], F32) * 0.84, soot_radiance(0.0, 0.0, True), 0.0),
             ("into sun", np.array([0.80, 0.82, 0.84], F32) * 0.84, soot_radiance(0.0, 1.0, True), 0.0)]
    bh = 46
    yy, xx = np.mgrid[0:bh, 0:sw].astype(F32)
    for r, (name, behind, rad, _) in enumerate(bands):
        d.text((6, y1 + r * bh + 16), name, fill=(0, 0, 0), font=dp.FONT)
        for j, dv in enumerate(doses):
            p = np.stack([xx * 0.01 + j * 0.5, 1.2 + yy * 0.01, np.full_like(xx, -0.8)], axis=-1)
            s = soot_cover(np.full(xx.shape, dv, F32), p)[..., None]
            # PSGlass: the film takes 90% of its coverage off the view through the glass, adds its haze.
            c = behind * (1 - 0.9 * s) + rad * s if name != "outside" else behind * (1 - s) + rad * s
            img.paste(Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8)), (left + j * sw, y1 + r * bh))
    img.save(path)
    return path


# ---- Main ----------------------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dump")
    ap.add_argument("--out", default=None)
    ap.add_argument("--size", default="300x210")
    args = ap.parse_args()
    out = args.out or os.path.join(args.dump, "previews")
    os.makedirs(out, exist_ok=True)
    dp.FONT = dp.load_font()
    cell = tuple(int(v) for v in args.size.split("x"))
    lines = ["Jet scorch dump checks: " + os.path.abspath(args.dump), ""]

    seq = sorted(glob.glob(os.path.join(args.dump, "scorch_car*_*_t*.ply")),
                 key=lambda s: int(re.search(r"scorch_car\d+_(\d+)_", os.path.basename(s)).group(1)))
    ends = sorted(glob.glob(os.path.join(args.dump, "car*_end.ply")),
                  key=lambda s: int(re.search(r"car(\d+)_end", os.path.basename(s)).group(1)))
    views = ["front 3/4 left", "front", "front 3/4 right", "top"]

    if seq:
        meshes = [ScorchMesh(p) for p in seq]
        for m in meshes:
            s = stats(m)
            lines.append(f"{m.name} (car {m.car}, t {m.time:.2f} s): " + ", ".join(
                f"{k} {v:.3f}" if isinstance(v, float) else f"{k} {v}" for k, v in s.items()))
        centre, radius = framing(meshes)
        scale = 0.5 * min(cell) / radius * 1.05
        # Progress: the held car at each checkpoint, front 3/4 left: look, char / soot dose.
        sh = dp.sheet(3, len(meshes), cell, f"Scorch test: car {meshes[0].car} held behind the Bullet - look (top), "
                                            "dose on paint (middle, inferno 0..1; glass light blue), soot on glass (bottom)")
        for i, m in enumerate(meshes):
            sh.paste(render(m, "front 3/4 left", cell, scale, centre, face_look(m), title=f"t {m.time:.1f} s - look"),
                     (i * cell[0], 30))
            sh.paste(render(m, "front 3/4 left", cell, scale, centre, face_heatmap(m, m.face_dose, 1.0, False),
                            title=f"char max {stats(m)['char_max']:.2f}"), (i * cell[0], 30 + cell[1]))
            sh.paste(render(m, "front 3/4 left", cell, scale, centre, face_heatmap(m, m.face_dose, 0.6, True),
                            title=f"soot max {stats(m)['soot_max']:.2f}"), (i * cell[0], 30 + 2 * cell[1]))
        name = os.path.join(out, "sheet_scorch_progress.png")
        sh.save(name)
        lines.append(f"sheet: {name}")
        # Before / after.
        before, after = meshes[0], meshes[-1]
        sh = dp.sheet(4, len(views), cell, f"Scorch test: car {after.car} before (t {before.time:.1f} s) and after "
                                           f"(t {after.time:.1f} s) - look, char dose, soot dose")
        for c, v in enumerate(views):
            sh.paste(render(before, v, cell, scale, centre, face_look(before), title=f"before - {v}"), (c * cell[0], 30))
            sh.paste(render(after, v, cell, scale, centre, face_look(after), title=f"after - {v}"),
                     (c * cell[0], 30 + cell[1]))
            sh.paste(render(after, v, cell, scale, centre, face_heatmap(after, after.face_dose, 1.0, False),
                            title=f"char dose 0..1 - {v}"), (c * cell[0], 30 + 2 * cell[1]))
            sh.paste(render(after, v, cell, scale, centre, face_heatmap(after, after.face_dose, 0.6, True),
                            title=f"soot dose 0..0.6 - {v}"), (c * cell[0], 30 + 3 * cell[1]))
        name = os.path.join(out, "sheet_scorch_before_after.png")
        sh.save(name)
        lines.append(f"sheet: {name}")
        # Close-ups of the nose and the windscreen (after), look only.
        zoom_c = after.rest[after.scorch > 0.5 * max(after.scorch.max(), 1e-6)].mean(axis=0) \
            if after.scorch.max() > 0 else centre
        zoom = 0.5 * min(cell) / 1.6
        sh = dp.sheet(1, 3, (cell[0] * 2, cell[1] * 2), f"Scorch test: close-ups of car {after.car} after (look, per face)")
        for k, v in enumerate([(0.55, 0.45, -1.0), (0.0, 0.35, -1.0), (-0.6, 0.8, -0.6)]):
            sh.paste(render(after, v, (cell[0] * 2, cell[1] * 2), zoom * 2, zoom_c, face_look(after),
                            title=f"look from {tuple(round(x, 2) for x in v)}"), (k * cell[0] * 2, 30))
        name = os.path.join(out, "sheet_scorch_closeups.png")
        sh.save(name)
        lines.append(f"sheet: {name}")

    if ends:
        cars = [ScorchMesh(p) for p in ends]
        hit = [m for m in cars if m.scorch.max() > 0]
        for m in cars:
            s = stats(m)
            lines.append(f"{m.name} (end): " + ", ".join(
                f"{k} {v:.3f}" if isinstance(v, float) else f"{k} {v}" for k, v in s.items()))
        if hit:
            cols = min(5, len(hit))
            rows = 2 * math.ceil(len(hit) / cols)
            sh = dp.sheet(rows, cols, cell, "Cars with any jet scorch dose at the end of the run (look, then dose: paint "
                                            "inferno 0..1, glass light blue)")
            for i, m in enumerate(hit):
                centre, radius = framing([m])
                scale = 0.5 * min(cell) / radius * 1.05
                hot = m.rest[m.scorch >= 0.5 * m.scorch.max()].mean(axis=0) - centre
                view = ("front" if hot[2] < 0 else "rear") + " 3/4 " + ("left" if hot[0] > 0 else "right")
                r, c = 2 * (i // cols), i % cols
                s = stats(m)
                sh.paste(render(m, view, cell, scale, centre, face_look(m),
                                title=f"car {m.car}: char {s['char_max']:.2f} soot {s['soot_max']:.2f}"),
                         (c * cell[0], 30 + r * cell[1]))
                sh.paste(render(m, view, cell, scale, centre, face_heatmap(m, m.face_dose, 1.0, False),
                                title=f"{view}"), (c * cell[0], 30 + (r + 1) * cell[1]))
            name = os.path.join(out, "sheet_scorch_cars.png")
            sh.save(name)
            lines.append(f"sheet: {name}")
        else:
            lines.append("no car took any jet scorch dose")

    name = mapping_sheet(os.path.join(out, "char_mapping.png"))
    lines.append(f"mapping: {name}")
    text = "\n".join(lines) + "\n"
    with open(os.path.join(out, "scorch_checks.txt"), "w") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
