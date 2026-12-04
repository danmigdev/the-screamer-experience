"""CPU previews of exported Screamer 2 tracks and cars (no GPU): tools/cpu_view.py's software
rasteriser (z-buffer, original texels, alpha test, back-face culling as the engine).

    python -I tools\\s2\\s2_preview.py cars SCRM OUT.png          every car model: front 3/4, side,
                                                               rear 3/4, top; brake lamps lit in
                                                               the last column
    python -I tools\\s2\\s2_preview.py cars DATDIR OUT.png [T]    every S2 car (team T only), built
                                                               in memory without a track
    python -I tools\\s2\\s2_preview.py map SCRM OUT.png [--size N] top-down map of the track only
                                                               (tools/track_map.py without the
                                                               ground fill's ring to the horizon)
    python -I tools\\s2\\s2_preview.py views SCRM OUT.png [--n 6] chase views spread over the lap
    python -I tools\\s2\\s2_preview.py art DATDIR N OUT.png        the game's loading picture of track N
                                                               next to views of the export (--scrm)
Outputs are derived from the game data: keep them local (work\\agent_s2\\preview).
"""

import argparse
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import cpu_view  # noqa: E402
import track_map  # noqa: E402
from scrm_io import Scrm, load_scrm  # noqa: E402

GROUND_FILL_ALPHA = 254


class PartItem:
    """cpu_view item from index ranges of a .scrm, moved by a translation (car parts)."""

    def __init__(self, s, ranges, cull=True):
        self.s = s
        tris = [s.indices[a:a + n].reshape(-1, 3) for a, n, _ in ranges]
        offs = [np.repeat(np.asarray(o, np.float64)[None, :], n // 3, 0) for a, n, o in ranges]
        tri = np.concatenate(tris)
        off = np.concatenate(offs)
        v = s.vertices
        self.pos = v["pos"][tri].astype(np.float64) + off[:, None, :]
        self.uv = v["uv"][tri].astype(np.float64)
        self.pattern = (v["pattern"][tri[:, 0]] & 0xFF).astype(np.int64)
        self.shade = ((v["pattern"][tri[:, 0]] >> 14) & 1).astype(bool)
        self.base = v["tex_base"][tri[:, 0]].astype(np.int64)
        self.size = v["tex_size"][tri[:, 0]].astype(np.int64)
        c = v["color"][tri[:, 0]].astype(np.int64)
        self.vcol = np.stack([c & 255, (c >> 8) & 255, (c >> 16) & 255], 1).astype(np.float64)
        self.atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)
        self.cull = cull
        # Simple light (the CPU rasteriser draws texels unlit): darken by the facing.
        e1, e2 = self.pos[:, 1] - self.pos[:, 0], self.pos[:, 2] - self.pos[:, 0]
        n = np.cross(e1, e2)
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        light = np.array([0.4, 0.8, -0.45])
        light /= np.linalg.norm(light)
        self.lambert = 0.55 + 0.45 * np.clip(n @ light, 0, 1)


class _Sky:
    sky_row = 0
    fog = (0.55, 0.58, 0.62)
    sky_top = (0.5, 0.6, 0.7)


def car_models(s):
    models = {}
    for name, start, count, kind, owner, offset, radius in s.parts:
        if kind == 0:
            continue
        m = models.setdefault(owner, {"name": name.rsplit("_", 1)[0], "body": [], "lamps": [], "wheels": []})
        if kind == 1:
            m["body"].append((start, count, (0.0, 0.0, 0.0)))
            m["name"] = name.split("|")[0] if "|" in name else (name[:-len("_body")] if name.endswith("_body") else name)
        elif kind in (4, 5):
            m["lamps"].append((start, count, (0.0, 0.0, 0.0)))
        elif kind in (2, 3):
            m["wheels"].append((start, count, tuple(offset)))
    return models


def cars_sheet(scrm, out, cell=(320, 220)):
    s = load_scrm(scrm) if isinstance(scrm, str) else scrm
    models = car_models(s)
    W, H = cell
    views = [("front 3/4", (-4.2, 1.9, -5.0)), ("side", (6.5, 1.2, 0.0)), ("rear 3/4", (4.0, 2.2, 5.5)),
             ("top", (0.01, 9.0, 0.6)), ("brake lamps", (2.5, 1.4, 6.5))]
    sheet = Image.new("RGB", (W * len(views), H * len(models)), (30, 30, 34))
    d = ImageDraw.Draw(sheet)
    for r, (owner, m) in enumerate(sorted(models.items())):
        for c, (label, eye) in enumerate(views):
            ranges = m["body"] + m["wheels"] + (m["lamps"] if label == "brake lamps" else [])
            items = [PartItem(s, ranges)]
            for it in items:
                # Lambert tint: white vertex colour times the factor (flat faces keep their colour).
                white = np.full_like(it.vcol, 255.0)
                flat = (it.pattern != 5) & (it.pattern != 6)
                it.vcol = np.where(flat[:, None], it.vcol, white) * it.lambert[:, None]
                it.shade = np.ones_like(it.shade)
            img = cpu_view.render(items, np.array(eye), np.array([0.0, 0.6, 0.0]), W, H, sky_from=_Sky())
            sheet.paste(Image.fromarray(img), (c * W, r * H))
            if r == 0:
                d.text((c * W + 4, 4), label, fill=(255, 255, 0))
        d.text((4, r * H + H - 14), "model %d: %s" % (owner, m["name"]), fill=(255, 255, 255))
    sheet.save(out)
    return len(models)


def track_only(s):
    """A copy of s whose track part has no ground-fill triangles (vertex alpha 254)."""
    start, count = s.track_range()
    tri = s.indices[start:start + count].reshape(-1, 3)
    alpha = (s.vertices["color"][tri[:, 0]] >> 24) & 255
    pattern = s.vertices["pattern"][tri[:, 0]] & 0xFF
    keep = ~((alpha == GROUND_FILL_ALPHA) & ((pattern == 5) | (pattern == 0)))
    t = Scrm()
    t.__dict__.update(s.__dict__)
    t.indices = tri[keep].reshape(-1).astype(np.uint32)
    t.parts = [["track", 0, len(t.indices), 0, 0, (0, 0, 0), 0.0]]
    return t


def map_png(scrm, out, size=1400):
    s = track_only(load_scrm(scrm))
    return track_map.render_map(s, out, size, title=os.path.basename(scrm))


def views_png(scrm, out, n=6, W=480, H=270):
    s = load_scrm(scrm)
    L = cpu_view._cum(s.paths[0])[-1]
    ats = [L * k / n for k in range(n)]
    item = cpu_view.Item(s, np.eye(4))
    cols = 3
    rows = (n + cols - 1) // cols
    sheet = Image.new("RGB", (W * cols, H * rows))
    for k, at in enumerate(ats):
        eye, target = cpu_view.chase(s.paths[0], at)
        img = Image.fromarray(cpu_view.render([item], eye, target, W, H))
        cpu_view.label(img, "%s  %.0f m" % (os.path.basename(scrm), at))
        sheet.paste(img, ((k % cols) * W, (k // cols) * H))
    sheet.save(out)
    return ats


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["cars", "map", "views", "art"])
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("c", nargs="?")
    ap.add_argument("--size", type=int, default=1400)
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--scrm")
    a = ap.parse_args()
    if a.cmd == "cars":
        src = a.a
        if os.path.isdir(src):  # DATDIR: every car of every team, built in memory
            import s2_cars
            import s2_export
            team = a.c
            cars = [(t, m) for t in s2_cars.TEAMS for m in range(1, 6) if not team or str(t) == team]
            src = s2_export.cars_only(src, cars)
        print("%s: %d car models" % (a.b, cars_sheet(src, a.b)))
    elif a.cmd == "map":
        print("%s: %dx%d" % ((a.b,) + map_png(a.a, a.b, a.size)))
    elif a.cmd == "views":
        print("%s: views at %s m" % (a.b, ", ".join("%.0f" % x for x in views_png(a.a, a.b, a.n))))
    elif a.cmd == "art":
        import s2_tex
        n = int(a.b)
        pic = s2_tex.load_bkk(os.path.join(a.a, "GFX", "GRAF2", "LOAD_%dH.BKK" % n)).resize((480, 300))
        sheet = Image.new("RGB", (480 * 2, 300), (0, 0, 0))
        sheet.paste(pic, (0, 0))
        if a.scrm:
            s = load_scrm(a.scrm)
            eye, target = cpu_view.chase(s.paths[0], 0.0)
            img = Image.fromarray(cpu_view.render([cpu_view.Item(s, np.eye(4))], eye, target, 480, 300))
            sheet.paste(img, (480, 0))
        sheet.save(a.c)
        print(a.c)


if __name__ == "__main__":
    main()
