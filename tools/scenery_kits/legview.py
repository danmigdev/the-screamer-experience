r"""Dressed sample leg: dress a .scrm with a kit, write it, and render CPU views (chase camera
along the racing line, before / after pairs, and a top view).

    preview.py leg SCRM REGION OUT_DIR [--seed N] [--section S0 S1] [--budget T] [--views K] [--no-hd]
               [--out NAME.scrm] [--export TRACK --extract DIR]   (in-process export of a Screamer 1
               track instead of an existing .scrm)
"""

import json
import math
import os
import time

import numpy as np
from PIL import Image, ImageDraw

from . import raster as R


def _arg(args, name, default=None, n=1):
    if name in args:
        k = args.index(name)
        return args[k + 1] if n == 1 else args[k + 1:k + 1 + n]
    return default


def subset(sc, centre, radius):
    c = sc["pos"].mean(1)
    sel = np.linalg.norm(c[:, [0, 2]] - np.asarray(centre)[[0, 2]], axis=1) < radius
    out = {k: v[sel] for k, v in sc.items() if k != "atlas"}
    out["atlas"] = sc["atlas"]
    return out


def chase_cam(path, s, W, H, high=None):
    P = path[:, :3].astype(float)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    cs = np.concatenate([[0], np.cumsum(seg)])

    def at(d):
        d = float(np.clip(d, 0, cs[-1]))
        k = int(np.clip(np.searchsorted(cs, d) - 1, 0, len(P) - 2))
        t = (d - cs[k]) / max(cs[k + 1] - cs[k], 1e-9)
        return P[k] * (1 - t) + P[k + 1] * t
    car = at(s)
    if high:
        back = at(s - 30)
        fwd = car - back
        fwd[1] = 0
        fwd /= np.linalg.norm(fwd) + 1e-9
        return R.Camera(car - fwd * 25 + np.array([0, high, 0]), car + fwd * 80, W, H)
    eye = at(s - 9.0) + np.array([0, 2.6, 0])
    nxt = at(s + 6.0)
    return R.Camera(eye, nxt + np.array([0, 1.0, 0]), W, H)


def views(s_scrm, positions, W=800, H=450, path=0, shadows=True, high=None):
    sc = R.scene_from_scrm(s_scrm)
    sky = R.scrm_sky(s_scrm)
    fog = np.array(s_scrm.fog) * (255.0 if max(s_scrm.fog) <= 1.0 else 1.0)
    out = []
    p = s_scrm.paths[path]
    for s in positions:
        cam = chase_cam(p, s, W, H, high)
        sub = subset(sc, cam.target, 1100.0)
        img = R.render(sub, cam, sun=(0.42, 0.78, -0.45), sky=sky, fog=fog, fog_density=0.0007, shadows=shadows,
                       shadow_res=2048, shadow_extent=(cam.eye + cam.f * 70, 130.0))
        out.append(img)
    return out


def top_view(s_scrm, W=1600, section=None, path=0, centre=None, extent=None):
    sc = R.scene_from_scrm(s_scrm)
    P = s_scrm.paths[path][:, :3]
    if section is not None:
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
        cs = np.concatenate([[0], np.cumsum(seg)])
        P = P[(cs >= section[0]) & (cs <= section[1])]
    lo, hi = P.min(0) - 120, P.max(0) + 120
    if centre is None:
        centre = (lo + hi) / 2
    ext = extent or max(hi[0] - lo[0], hi[2] - lo[2])
    Hh = int(W * (hi[2] - lo[2]) / max(hi[0] - lo[0], 1)) if extent is None else W
    Hh = int(np.clip(Hh, 300, 1600))
    mpp = max((hi[0] - lo[0]) / W, (hi[2] - lo[2]) / Hh) if extent is None else ext / W
    eye = np.array([centre[0], P[:, 1].max() + 400, centre[2]])
    cam = R.Camera(eye, eye - np.array([0, 1, 0]), W, Hh, ortho=mpp)
    sub = subset(sc, centre, ext * 0.75 + 50)
    img = R.render(sub, cam, sun=(0.42, 0.78, -0.45), sky=(60, 70, 60), fog_density=0.0, cull=False)
    # distance markers along the racing line every 250 m
    im = Image.fromarray(img)
    d = ImageDraw.Draw(im)
    full = s_scrm.paths[path][:, :3]
    seg = np.linalg.norm(np.diff(full, axis=0), axis=1)
    cs = np.concatenate([[0], np.cumsum(seg)])
    for sm in np.arange(0, cs[-1], 250.0):
        k = int(np.searchsorted(cs, sm))
        p = full[min(k, len(full) - 1)]
        x = W / 2 + (p[0] - centre[0]) / mpp
        y = Hh / 2 - (p[2] - centre[2]) / mpp
        d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=(255, 40, 40))
        d.text((x + 6, y - 6), "%d" % sm, fill=(255, 255, 255))
    return np.asarray(im)


def sheet(images, labels, cols, path, title=""):
    h, w = images[0].shape[:2]
    rows = (len(images) + cols - 1) // cols
    out = Image.new("RGB", (cols * (w + 4) + 4, rows * (h + 20) + 28), (24, 26, 30))
    d = ImageDraw.Draw(out)
    d.text((6, 6), title, fill=(240, 240, 240))
    for k, (im, lb) in enumerate(zip(images, labels)):
        x, y = 4 + (k % cols) * (w + 4), 24 + (k // cols) * (h + 20)
        out.paste(Image.fromarray(im), (x, y))
        d.text((x + 4, y + h + 3), lb, fill=(230, 230, 230))
    out.save(path)
    return path


def main(args):
    from scrm_io import load_scrm
    from . import apply
    src, region, out = args[0], args[1], args[2]
    seed = int(_arg(args, "--seed", 1))
    sec = _arg(args, "--section", None, 2)
    section = (float(sec[0]), float(sec[1])) if sec else None
    budget = int(_arg(args, "--budget", 220000))
    nviews = int(_arg(args, "--views", 6))
    os.makedirs(out, exist_ok=True)
    name = _arg(args, "--out", None)
    opts = {"budget": budget}
    if "--landmarks" in args:
        opts["landmarks"] = [t for t in _arg(args, "--landmarks").split(",") if t]
    if "--avoid" in args:
        opts["avoid_landmarks"] = [t for t in _arg(args, "--avoid").split(",") if t]
    if "--max-landmarks" in args:
        opts["max_landmarks"] = int(_arg(args, "--max-landmarks"))
    t0 = time.time()
    if "--export" in args:
        track = _arg(args, "--export")
        extract = _arg(args, "--extract")
        base = os.path.join(out, "%s_base.scrm" % track)
        dst = os.path.join(out, name or "%s_%s.scrm" % (track, region))
        if not os.path.exists(base):
            import export_track
            import sys as _s
            saved = _s.argv
            _s.argv = ["export_track.py", extract, track, "AUTO00", base, "--no-veg3d"]
            try:
                export_track.main()
            finally:
                _s.argv = saved
        d, rep = apply.export_dressed(extract, track, dst, region, seed, opts, section=section,
                                      hd_in=_arg(args, "--hd-in"))
        before = load_scrm(base)
    else:
        stem = os.path.splitext(os.path.basename(src))[0]
        dst = os.path.join(out, name or "%s_%s.scrm" % (stem, region))
        d, rep = apply.dress_scrm(src, dst, region, seed, opts, section=section,
                                  hd_in=_arg(args, "--hd-in"))
        before = load_scrm(src)
    print(d.summary())
    print("written %s (%.1f s)" % (dst, time.time() - t0))
    after = load_scrm(dst)
    stem = os.path.splitext(dst)[0]
    with open(stem + "_dressing.json", "w") as f:
        json.dump({"region": region, "seed": seed, "section": section, "budget": d.budget, "landmarks": d.landmarks,
                   "removals": d.removals, "report": rep, "notes": d.notes,
                   "landmark_objects": [{"tag": o["tag"], "pos": o["pos"], "view_s": o.get("view_s"), "tris": o["tris"]}
                                        for o in d.objects if o.get("landmark")],
                   "objects": [{k: o[k] for k in ("element", "variant", "band", "tris", "category")} for o in d.objects]},
                  f, indent=1, default=float)
    # views
    p = after.paths[0]
    seg = np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1)
    L = float(seg.sum())
    a, b = section if section else (0.0, L)
    pos = [a + (b - a) * (k + 0.5) / nviews for k in range(nviews)]
    t1 = time.time()
    imgs = views(after, pos)
    sheet(imgs, ["%s  s = %.0f m" % (region, s) for s in pos], 2, stem + "_chase.png",
          "%s dressed as %s (seed %d): chase camera" % (os.path.basename(src), region, seed))
    pair_pos = [a + 120.0, a + (b - a) * 0.35, a + (b - a) * 0.6, a + (b - a) * 0.85]
    pair = []
    labels = []
    for sp in pair_pos:
        pair += views(before, [sp], W=640, H=360) + views(after, [sp], W=640, H=360)
        labels += ["before s = %.0f" % sp, "after s = %.0f" % sp]
    sheet(pair, labels, 2, stem + "_before_after.png", "before / after")
    lm = [o for o in d.objects if o.get("landmark") and "view_s" in o][:6]
    if lm:
        li = views(after, [o["view_s"] for o in lm], W=640, H=360)
        sheet(li, ["%s, seen from s = %.0f m" % (o["tag"], o["view_s"]) for o in lm], 2, stem + "_landmarks.png",
              "landmarks from the chase camera (first one within the first 300 m)")
    hi = views(after, pos[:4], W=800, H=450, high=22.0)
    sheet(hi, ["high camera s = %.0f" % s for s in pos[:4]], 2, stem + "_high.png", "raised camera (22 m)")
    top = top_view(after, 1600, section)
    Image.fromarray(top).save(stem + "_top.png")
    print("views %.1f s: %s_chase.png, _before_after.png, _high.png, _top.png" % (time.time() - t1, stem))
    return 0
