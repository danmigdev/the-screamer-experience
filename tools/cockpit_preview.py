r"""CPU previews of the 3D dashboards (cockpit round 2): the driver's view by day and at night,
next to the original picture and round 1's dashboard. No GPU needed.

    python tools\cockpit_preview.py TRACK.scrm COCKPIT.bin OUT_DIR --extract work\extract [--track MAP1]
        [--round1 ROUND1_COCKPIT.bin] [--cars 0,1,...] [--views eye,wide,off,night,nightwide,out]
        [--scale 1.0]

Per car (OUT_DIR, derived from the game data: keep it local):
    eye43_NN.png     4:3 from the eye (640 x 480), day
    wide_NN.png      2.4:1 from the eye (1152 x 480), day
    off_NN.png       4:3 with the head 10 cm to the right (what exposed round 1's flat relief)
    night43_NN.png   4:3 at night (23:00, clear): instrument glow, needles, lamps, the instrument
                     light, the cabin in the lit model's ambient
    nightwide_NN.png 2.4:1 at night
    out_NN.png       three-quarter view from the passenger side through the windscreen frame
    cmp_NN.png       original picture | round 1 | round 2 (4:3), and round 1 / round 2 off axis
Sheets: sheet_eye43.png, sheet_off.png, sheet_night.png, sheet_wide.png.

Shading follows Scene.hlsl: by day the original look (texels and baked vertex colours, no ray-
traced shadows here); at night base x (ambient (0.8 + 0.2 n.y)) + base x the instrument light
(LocalLights: cone, range window, 1 / (1 + 25 x^2), n.l^0.3) + emission (overlay colour x
strength x emissive gain, saturation 1.3, highlight roll-off above 1). The moon is left out
inside the cabin (the roof shadows it).
"""

import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cockpit3d as ck  # noqa: E402
import cockpit_check as cc  # noqa: E402
import softraster as sr  # noqa: E402

# Night values of lighting-weather's Environment at 23:00, clear (envdump MAP1).
NIGHT_AMBIENT = np.array([0.087, 0.097, 0.147])
NIGHT_FOG = np.array([0.024, 0.042, 0.118])
GAIN_NIGHT, GAIN_DAY = 2.0, 0.6
EMISSIVE_SAT = 1.3
LAMP_FALLOFF, LAMP_WRAP = 25.0, 0.3
# Instrument light cone (src/Cockpit.cpp kDashLightOuter / Inner).
DASH_OUTER, DASH_INNER = 80.0, 35.0

BASE_KINDS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)


def camera(m, offset=(0.0, 0.0, 0.0)):
    R, eye = cc.ref_camera(m)
    return R, eye + np.asarray(offset, float)


def white_atlas(atlas):
    w = atlas.copy()
    w[..., :3] = 255
    return w


def luma(c):
    return c @ np.array([0.3, 0.59, 0.11])


def highlight(c):
    m = c.max(-1, keepdims=True)
    big = m > 1.0
    out = np.where(big, (c / np.maximum(m, 1e-6)) + (1.0 - c / np.maximum(m, 1e-6)) * ((1.0 - 1.0 / np.maximum(m, 1e-6)) * 0.6), c)
    return out


class View:
    def __init__(self, scrm, cp, model):
        self.sc = cc.Scene(scrm, cp, model)
        self.cp, self.model = cp, model
        self.m = cp["models"][model]
        self.parts = [p for p in cp["parts"] if p["model"] == model]

    def posed(self, speed=150.0, rpm=5200.0, gear=4):
        posed, _ = cc.pose(self.cp, self.model, wheel_angle=0.0, speed=speed, rpm=rpm, aux=0.55, wiper=0.0)
        self.gear = gear
        return posed

    def lamp_on(self, p, night):
        fn, arg = int(round(p["p"][6])), int(round(p["p"][7]))
        if fn == 0:
            return night
        if fn == 1:
            return night
        if fn == 2:
            return arg == self.gear
        if fn == 3:
            return True
        if fn == 4:
            return False
        return False

    def render(self, posed, cam, W, H, night=False, bg=(150, 178, 205)):
        sc, fovy = self.sc, self.m["fov"]
        bg_n = tuple(NIGHT_FOG * 255) if night else bg
        cv = sr.Canvas(W, H, bg_n).with_positions()
        P, N, C, UV, PAT, TB, TS, T = sc.arrays(posed, True, False, kinds=BASE_KINDS)
        sr.draw(cv, P, T, C, UV, PAT, TB, TS, sc.atlas, cam, fovy=fovy, bilinear=True)
        base = cv.img.copy() / 255.0
        hit = cv.T >= 0
        # Normals: the same triangles with the encoded vertex normal as colour (white texels).
        nv = sr.Canvas(W, H, (128, 128, 128))
        PAT = PAT.astype(np.int64)
        PAT2 = (PAT & 0x3F00) | np.where(np.isin(PAT & 0xFF, (5, 6)), PAT & 0xFF, 0) | 0x4000
        sr.draw(nv, P, T, (N * 0.5 + 0.5) * 255.0, UV, PAT2, TB, TS, white_atlas(sc.atlas), cam, fovy=fovy)
        n = nv.img / 127.5 - 1.0
        n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-6)
        Pw = cv.P
        eye = cam[1]
        v = eye[None, None] - Pw
        v /= np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-6)
        flip = (n * v).sum(-1) < 0
        n[flip] = -n[flip]
        # Emission: glow overlay (night), lamps that are on, glowing needles.
        ev = sr.Canvas(W, H, (0, 0, 0))
        ev.z = cv.z * (1.0 + 2e-4)
        emis = np.zeros((H, W, 3))
        gain = GAIN_NIGHT if night else GAIN_DAY
        level = 1.0 if night else 0.0
        for p in self.parts:
            k = p["kind"]
            strength = 0.0
            if k == ck.KIND_GLOW and night:
                strength = p["p"][6] * level
            elif k == ck.KIND_LAMP and self.lamp_on(p, night):
                strength = p["p"][8]
            elif k in (8, 9, 10) and night:
                strength = p["p"][8] * level
            if strength <= 0:
                continue
            sub = {k: [x for x in posed.get(k, []) if x[3]["name"] == p["name"]]}
            if not sub[k]:
                continue
            Pp, Np, Cp, UVp, PATp, TBp, TSp, Tp = sc.arrays(sub, False, False)
            ev.img[:] = 0
            mask_before = ev.z.copy()
            sr.draw(ev, Pp, Tp, Cp, UVp, PATp, TBp, TSp, sc.atlas, cam, fovy=fovy, bilinear=True, zbias=2e-4)
            drawn = ev.z < mask_before
            e = ev.img / 255.0 * strength * gain
            le = luma(e)[..., None]
            e = np.maximum(le + (e - le) * EMISSIVE_SAT, 0.0)
            emis[drawn] += e[drawn]
            if k in (ck.KIND_GLOW, ck.KIND_LAMP):
                base[drawn] = ev.img[drawn] / 255.0  # the overlay replaces the face under it
            ev.z = np.minimum(ev.z, mask_before)
        if night:
            amb = NIGHT_AMBIENT[None, None] * (0.8 + 0.2 * n[..., 1:2])
            lit = base * amb
            lp = self.m.get("dash_light")
            if lp is not None and np.linalg.norm(self.m["dash_light_color"]) > 0:
                d = np.asarray(lp)[None, None] - Pw
                dist = np.linalg.norm(d, axis=-1)
                l = d / np.maximum(dist[..., None], 1e-4)
                cosA = (-(l * np.asarray(self.m["dash_light_dir"])[None, None]).sum(-1))
                co, ci = math.cos(math.radians(DASH_OUTER)), math.cos(math.radians(DASH_INNER))
                t = np.clip((cosA - co) / (ci - co), 0, 1)
                cone = t * t * (3 - 2 * t)
                x = dist / self.m["dash_light_range"]
                window = np.clip(1 - x ** 4, 0, 1) ** 2
                ndl = np.clip((n * l).sum(-1), 0, 1)
                c = cone * window / (1 + LAMP_FALLOFF * x * x) * ndl ** LAMP_WRAP
                lit = lit + base * c[..., None] * np.asarray(self.m["dash_light_color"])[None, None]
            lit = lit + emis
            lit[~hit] = NIGHT_FOG
        else:
            lit = base + emis
        lit = highlight(lit)
        # Dial glass: a faint reflection over the dials.
        cov_parts = {14: posed.get(14, [])}
        if cov_parts[14]:
            gv = sr.Canvas(W, H, (0, 0, 0))
            gv.z = cv.z * (1.0 + 2e-4)
            z0 = gv.z.copy()
            Pp, Np, Cp, UVp, PATp, TBp, TSp, Tp = sc.arrays(cov_parts, False, False)
            sr.draw(gv, Pp, Tp, Cp, UVp, PATp, TBp, TSp, sc.atlas, cam, fovy=fovy, cull=False)
            g = gv.z < z0
            refl = (NIGHT_FOG * 1.5) if night else np.array([0.80, 0.84, 0.88])
            lit[g] = lit[g] * 0.94 + refl * 0.05
        return (np.clip(lit, 0, 1) * 255).astype(np.uint8)


def label(img, text):
    im = Image.fromarray(img) if not isinstance(img, Image.Image) else img
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 8 + 7 * len(text), 16], fill=(0, 0, 0))
    d.text((4, 2), text, fill=(255, 255, 255))
    return im


def art_43(extract, track, model):
    pal = ck.load_palette(os.path.join(extract, track + "H", track + ".COL"))
    idx, mask = ck.read_pkc(os.path.join(extract, "GAME", "COCK%02dAH.PKC" % model))
    rgb = pal[idx].astype(np.uint8)
    bg = np.zeros_like(rgb)
    bg[:] = (150, 178, 205)
    comp = np.where(mask[..., None], rgb, bg)
    return np.array(Image.fromarray(comp).resize((640, 480), Image.NEAREST))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = sys.argv[1:]

    def opt(name, default=None):
        return opts[opts.index(name) + 1] if name in opts else default

    if len(args) < 3:
        print(__doc__)
        return 1
    scrm_path, cp_path, out = args[:3]
    os.makedirs(out, exist_ok=True)
    extract = opt("--extract", "work/extract")
    track = opt("--track", "MAP1")
    r1_path = opt("--round1")
    views = opt("--views", "eye,wide,off,night,nightwide,out").split(",")
    S = float(opt("--scale", "1.0"))
    scrm = ck.read_scrm(scrm_path)
    cp = cc.read_cockpit(cp_path)
    r1 = cc.read_cockpit(r1_path) if r1_path else None
    models = sorted(set(p["model"] for p in cp["parts"]))
    if opt("--cars"):
        models = [m for m in models if m in [int(c) for c in opt("--cars").split(",")]]
    sheets = {k: [] for k in ("eye43", "off", "night", "wide")}
    W43, H43 = int(640 * S), int(480 * S)
    WW = int(1152 * S)
    for model in models:
        name = "%02d" % model
        v = View(scrm, cp, model)
        posed = v.posed()
        imgs = {}
        if "eye" in views:
            imgs["eye"] = v.render(posed, camera(v.m), W43, H43)
            Image.fromarray(imgs["eye"]).save(os.path.join(out, "eye43_%s.png" % name))
        if "wide" in views:
            imgs["wide"] = v.render(posed, camera(v.m), WW, H43)
            Image.fromarray(imgs["wide"]).save(os.path.join(out, "wide_%s.png" % name))
        if "off" in views:
            imgs["off"] = v.render(posed, camera(v.m, (-0.10, 0.0, 0.0)), W43, H43)
            Image.fromarray(imgs["off"]).save(os.path.join(out, "off_%s.png" % name))
        if "night" in views:
            imgs["night"] = v.render(posed, camera(v.m), W43, H43, night=True)
            Image.fromarray(imgs["night"]).save(os.path.join(out, "night43_%s.png" % name))
        if "nightwide" in views:
            imgs["nightwide"] = v.render(posed, camera(v.m), WW, H43, night=True)
            Image.fromarray(imgs["nightwide"]).save(os.path.join(out, "nightwide_%s.png" % name))
        if "out" in views:
            c = v.m["eye"]
            cam_o = sr.look_at(c + np.array([-1.6, 0.55, -1.9]), c + np.array([0.15, -0.3, -0.55]))
            fov_saved = v.m["fov"]
            v.m["fov"] = 50.0
            imgs["out"] = v.render(posed, cam_o, int(800 * S), int(500 * S))
            v.m["fov"] = fov_saved
            Image.fromarray(imgs["out"]).save(os.path.join(out, "out_%s.png" % name))
        # Comparison: original | round 1 | round 2 at 4:3; off axis round 1 | round 2.
        if "eye" in views:
            art = np.array(Image.fromarray(art_43(extract, track, model)).resize((W43, H43), Image.NEAREST))
            row = [label(art, "original COCK%sAH" % name)]
            r1v = None
            if r1 is not None and any(p["model"] == model for p in r1["parts"]):
                r1v = View(scrm, r1, model)
                row.append(label(r1v.render(r1v.posed(), camera(r1v.m), W43, H43), "round 1"))
            row.append(label(imgs["eye"], "round 2"))
            rows = [row]
            if "off" in views:
                row2 = []
                if r1v is not None:
                    row2.append(label(r1v.render(r1v.posed(), camera(r1v.m, (-0.10, 0.0, 0.0)), W43, H43),
                                      "round 1, head 10 cm right"))
                row2.append(label(imgs["off"], "round 2, head 10 cm right"))
                if "night" in views:
                    row2.append(label(imgs["night"], "round 2, night"))
                rows.append(row2)
            cw = max(len(r) for r in rows)
            sheet = Image.new("RGB", (cw * W43 + (cw - 1) * 6, len(rows) * H43 + (len(rows) - 1) * 6), (0, 0, 0))
            for j, r in enumerate(rows):
                for i, im in enumerate(r):
                    sheet.paste(im, (i * (W43 + 6), j * (H43 + 6)))
            sheet.save(os.path.join(out, "cmp_%s.png" % name))
            sheets["eye43"].append(np.array(sheet))
        if "night" in views and "eye" in views:
            sheets["night"].append(np.concatenate([imgs["eye"], np.zeros((H43, 6, 3), np.uint8), imgs["night"]], 1))
        if "wide" in views:
            pair = [imgs["wide"]]
            if "nightwide" in views:
                pair += [np.zeros((6, WW, 3), np.uint8), imgs["nightwide"]]
            sheets["wide"].append(np.concatenate(pair, 0))
        print("car %s: views %s" % (name, ", ".join(sorted(imgs))))
    for k, lst in sheets.items():
        if lst and len(models) > 1:
            w = max(a.shape[1] for a in lst)
            lst = [np.pad(a, ((0, 6), (0, w - a.shape[1]), (0, 0))) for a in lst]
            Image.fromarray(np.concatenate(lst, 0)).save(os.path.join(out, "sheet_%s.png" % k))
    return 0


if __name__ == "__main__":
    sys.exit(main())
