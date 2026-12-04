r"""Analyses the original cockpit pictures (GAME\COCKnnAH.PKC) for the 3D dashboards of
tools/dash3d.py: dial circles, colour regions, vents, small round parts, edges.

    python tools\dash_analyse.py EXTRACT_DIR OUT_DIR [--map MAPn] [--cars 0,1,...] [--dial X,Y,R ...]

Writes per car into OUT_DIR (derived from the user's game data: keep it local, never commit):
    dash_NN.json       measurements (picture pixels, 640 x 400; the picture is shown 4:3, so a
                       circle on screen is an ellipse with ry = rx / 1.2 in picture pixels)
    dash_NN_regions.png  colour classes (leather, wood, plastic, black, silver, lamp colours)
    dash_NN_marks.png  the picture at 3x with the fitted dials, vents, blobs and a 20 px grid
    dash_NN_edges.png  edge strength (Sobel of the luminance)

The generator does not read these files: the per-car layout tables in tools/dash3d.py were
written from them (the hood outline rows, vent and lamp positions; the gauges are now measured on
the user's picture by dash3d.measure_gauges) and are checked against the picture by
tools/cockpit_preview.py.
"""

import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cockpit3d as c3  # noqa: E402
import dash3d  # noqa: E402

ASPECT_Y = 1.2  # picture rows are 1.2 times as tall as columns are wide (640 x 400 shown 4:3)

# Seeds for the dial search: the gauges measured on the picture (dash3d.measure_gauges) and the small
# dials given on the command line (--dial X,Y,R).


def hsv_of(rgb):
    return np.array(Image.fromarray(rgb).convert("HSV")).astype(float)


def luminance(rgb):
    return rgb[..., :3].astype(float) @ np.array([0.3, 0.59, 0.11])


def fit_dial(lum, mask, cx, cy, r, search=6, rsearch=10):
    """Ellipse (rx = r, ry = r / 1.2) maximising the brightness step from the dark dial face
    inside to the bezel / panel outside: mean over 64 directions of lum(r + 2) - lum(r - 3)."""
    ang = np.linspace(0, 2 * math.pi, 64, endpoint=False)
    ca, sa = np.cos(ang), np.sin(ang)

    def sample(x, y):
        xi = np.clip(np.round(x).astype(int), 0, lum.shape[1] - 1)
        yi = np.clip(np.round(y).astype(int), 0, lum.shape[0] - 1)
        return lum[yi, xi]

    best = None
    for dx in range(-search, search + 1):
        for dy in range(-search, search + 1):
            x0, y0 = cx + dx, cy + dy
            for rr in range(max(8, r - rsearch), r + rsearch + 1):
                outer = sample(x0 + ca * (rr + 2), y0 + sa * (rr + 2) / ASPECT_Y)
                inner = sample(x0 + ca * (rr - 3), y0 + sa * (rr - 3) / ASPECT_Y)
                s = float(np.mean(outer - inner)) - 0.5 * float(np.std(outer - inner)) * 0.2
                if best is None or s > best[0]:
                    best = (s, x0, y0, rr)
    s, x0, y0, rr = best
    # Radial profile beyond the face: a bright ring is a chrome / silver bezel.
    prof = []
    for k in range(0, 14):
        prof.append(float(np.mean(sample(x0 + ca * (rr + k), y0 + sa * (rr + k) / ASPECT_Y))))
    face = float(np.mean(sample(x0 + ca * rr * 0.55, y0 + sa * rr * 0.55 / ASPECT_Y)))
    return dict(cx=int(x0), cy=int(y0), r=int(rr), score=round(s, 1), face_lum=round(face, 1),
                ring_profile=[round(p, 1) for p in prof])


def classes(rgb, mask):
    """Colour classes per pixel (0 none / transparent)."""
    hsv = hsv_of(rgb)
    h, s, v = hsv[..., 0] * 360 / 255, hsv[..., 1] / 255, hsv[..., 2] / 255
    lum = luminance(rgb) / 255
    out = np.zeros(rgb.shape[:2], np.uint8)
    names = ["none", "black", "plastic", "silver", "leather", "wood", "red", "orange", "green", "blue", "white"]
    out[mask & (v < 0.16)] = 1
    out[mask & (v >= 0.16) & (s < 0.25) & (v < 0.55)] = 2
    out[mask & (s < 0.25) & (v >= 0.55)] = 3
    out[mask & (s < 0.12) & (v >= 0.8)] = 10
    out[mask & (h > 20) & (h < 45) & (s > 0.25) & (v > 0.45)] = 4
    out[mask & (h > 5) & (h <= 30) & (s > 0.45) & (v > 0.18) & (v <= 0.62)] = 5
    out[mask & ((h <= 12) | (h > 340)) & (s > 0.55) & (v > 0.25)] = 6
    out[mask & (h > 12) & (h <= 40) & (s > 0.6) & (v > 0.62)] = 7
    out[mask & (h > 70) & (h < 170) & (s > 0.3) & (v > 0.25)] = 8
    out[mask & (h >= 190) & (h < 260) & (s > 0.3) & (v > 0.2)] = 9
    return out, names, lum


def stripes(lum, mask, axis, win=24, step=8, periods=(3, 12)):
    """Windows with strong periodic slats (vents): autocorrelation of the luminance across the
    slats (axis 0: horizontal slats, rows alternate). Returns (x0, y0, x1, y1, period, strength)."""
    H, W = lum.shape
    found = []
    for y0 in range(0, H - win, step):
        for x0 in range(0, W - win, step):
            blk = lum[y0:y0 + win, x0:x0 + win]
            if mask[y0:y0 + win, x0:x0 + win].mean() < 0.95:
                continue
            prof = blk.mean(1 - axis)  # mean along the slats
            prof = prof - prof.mean()
            if prof.std() < 6:
                continue
            ac = np.correlate(prof, prof, "full")[len(prof) - 1:]
            ac /= max(ac[0], 1e-6)
            p0, p1 = periods
            k = p0 + int(np.argmax(ac[p0:p1 + 1]))
            if ac[k] > 0.45 and ac[max(1, k // 2)] < 0.2:
                found.append((x0, y0, x0 + win, y0 + win, k, round(float(ac[k]), 2)))
    return found


def merge_boxes(boxes, gap=8):
    out = []
    for b in boxes:
        b = list(b[:4]) + [[b[4]], [b[5]]]
        merged = True
        while merged:
            merged = False
            for o in out:
                if b[0] <= o[2] + gap and o[0] <= b[2] + gap and b[1] <= o[3] + gap and o[1] <= b[3] + gap:
                    o[0], o[1], o[2], o[3] = min(o[0], b[0]), min(o[1], b[1]), max(o[2], b[2]), max(o[3], b[3])
                    o[4] += b[4]
                    o[5] += b[5]
                    out.remove(o)
                    b = o
                    merged = True
                    break
        out.append(b)
    return [dict(box=o[:4], period=float(np.median(o[4])), strength=float(np.median(o[5]))) for o in out
            if (o[2] - o[0]) * (o[3] - o[1]) >= 24 * 24 * 2]


def blobs(cls, lum, mask):
    """Small round parts: bright dots (bolts, 1-4 px), saturated round blobs (lamps, displays)."""
    out = []
    # Bolts: local maxima of luminance much brighter than their 7 px surround.
    bg = ndimage.uniform_filter(lum, 9)
    peak = (lum == ndimage.maximum_filter(lum, 5)) & (lum - bg > 0.18) & mask
    lab, n = ndimage.label(ndimage.binary_dilation(peak, iterations=1))
    for k, sl in enumerate(ndimage.find_objects(lab)):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if h <= 6 and w <= 6:
            out.append(dict(kind="dot", x=(sl[1].start + sl[1].stop) / 2, y=(sl[0].start + sl[0].stop) / 2))
    # Lamp-coloured regions (red, orange, green, blue): connected components.
    for c, name in ((6, "red"), (7, "orange"), (8, "green"), (9, "blue")):
        lab, n = ndimage.label(cls == c)
        for k, sl in enumerate(ndimage.find_objects(lab)):
            area = int((lab[sl] == k + 1).sum())
            if area < 12:
                continue
            out.append(dict(kind=name, box=[sl[1].start, sl[0].start, sl[1].stop, sl[0].stop], area=area))
    return out


def analyse(extract, model, pal, out_dir, extra=()):
    idx, mask = c3.read_pkc(os.path.join(extract, "GAME", "COCK%02dAH.PKC" % model))
    rgb = pal[idx].astype(np.uint8)
    cls, names, lum01 = classes(rgb, mask)
    lum = luminance(rgb)
    res = dict(model=model, dials=[], top=[int(np.nonzero(mask[:, x])[0][0]) if mask[:, x].any() else 400
                                           for x in range(0, 640, 8)])
    for name, gx, gy, grx, a0, a1, full in dash3d.gauge_rows(dash3d.measure_gauges(rgb, mask)):
        d = fit_dial(lum, mask, int(gx), int(gy), int(round(grx)))
        d["name"] = name
        res["dials"].append(d)
    for k, (gx, gy, r) in enumerate(extra):
        d = fit_dial(lum, mask, gx, gy, r, search=4, rsearch=6)
        d["name"] = "dial%d" % k
        res["dials"].append(d)
    share = {names[k]: round(float((cls == k).sum()) / max(1, mask.sum()), 4) for k in range(1, len(names))}
    res["class_share"] = share
    med = {}
    for k in range(1, len(names)):
        sel = cls == k
        if sel.sum() > 50:
            med[names[k]] = [int(x) for x in np.median(rgb[sel], 0)]
    res["class_median_rgb"] = med
    res["vents_h"] = merge_boxes(stripes(lum, mask, 0))
    res["vents_v"] = merge_boxes(stripes(lum, mask, 1))
    res["blobs"] = blobs(cls, lum01, mask)
    with open(os.path.join(out_dir, "dash_%02d.json" % model), "w") as f:
        json.dump(res, f, indent=1)
    # Images: classes, marks, edges.
    pal_cls = np.array([(0, 0, 0), (20, 20, 20), (90, 90, 95), (190, 190, 200), (210, 160, 100), (130, 60, 20),
                        (220, 30, 30), (255, 140, 0), (40, 220, 80), (60, 90, 255), (255, 255, 255)], np.uint8)
    Image.fromarray(pal_cls[cls]).resize((1280, 800), Image.NEAREST).save(os.path.join(out_dir, "dash_%02d_regions.png" % model))
    gx = ndimage.sobel(lum, 1)
    gy = ndimage.sobel(lum, 0)
    e = np.clip(np.hypot(gx, gy) / 4, 0, 255).astype(np.uint8)
    Image.fromarray(e).resize((1280, 800), Image.NEAREST).save(os.path.join(out_dir, "dash_%02d_edges.png" % model))
    S = 3
    y_from = max(0, int(min(res["top"])) - 10)
    bg = np.zeros_like(rgb)
    bg[:] = (150, 175, 210)
    comp = np.where(mask[..., None], rgb, bg)[y_from:]
    im = Image.fromarray(comp).resize((640 * S, (400 - y_from) * S), Image.NEAREST).convert("RGB")
    dr = ImageDraw.Draw(im)
    for x in range(0, 641, 20):
        dr.line([(x * S, 0), (x * S, im.size[1])], fill=(0, 255, 255) if x % 100 == 0 else (0, 90, 90), width=1)
        if x % 40 == 0:
            dr.text((x * S + 2, 2), str(x), fill=(0, 255, 255))
    for y in range((y_from // 20) * 20, 401, 20):
        yy = (y - y_from) * S
        dr.line([(0, yy), (im.size[0], yy)], fill=(255, 255, 0) if y % 100 == 0 else (90, 90, 0), width=1)
        dr.text((2, yy + 2), str(y), fill=(255, 255, 0))
    for d in res["dials"]:
        rx, ry = d["r"] * S, d["r"] / ASPECT_Y * S
        cx, cy = d["cx"] * S, (d["cy"] - y_from) * S
        dr.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=(255, 0, 255), width=2)
        dr.text((cx + 4, cy + 4), "%s %d,%d r%d" % (d["name"], d["cx"], d["cy"], d["r"]), fill=(255, 0, 255))
    for v in res["vents_h"] + res["vents_v"]:
        x0, y0, x1, y1 = v["box"]
        dr.rectangle([x0 * S, (y0 - y_from) * S, x1 * S, (y1 - y_from) * S], outline=(0, 255, 0), width=2)
    for b in res["blobs"]:
        if b["kind"] == "dot":
            x, y = b["x"] * S, (b["y"] - y_from) * S
            dr.ellipse([x - 4, y - 4, x + 4, y + 4], outline=(255, 255, 0))
        else:
            x0, y0, x1, y1 = b["box"]
            dr.rectangle([x0 * S, (y0 - y_from) * S, x1 * S, (y1 - y_from) * S], outline=(255, 128, 0))
    im.save(os.path.join(out_dir, "dash_%02d_marks.png" % model))
    return res


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) < 2:
        print(__doc__)
        return 1
    extract, out_dir = args[:2]
    opts = sys.argv[1:]
    track = opts[opts.index("--map") + 1] if "--map" in opts else "MAP1"
    cars = [int(c) for c in opts[opts.index("--cars") + 1].split(",")] if "--cars" in opts else sorted(c3.CARS)
    extra = [tuple(int(v) for v in opts[i + 1].split(",")) for i, o in enumerate(opts) if o == "--dial"]
    os.makedirs(out_dir, exist_ok=True)
    pal = c3.load_palette(os.path.join(extract, track + "H", track + ".COL"))
    for m in cars:
        r = analyse(extract, m, pal, out_dir, extra)
        print("car %02d: dials %s; vents %d+%d; blobs %d; classes %s" % (
            m, ", ".join("%s (%d, %d) r %d" % (d["name"], d["cx"], d["cy"], d["r"]) for d in r["dials"]),
            len(r["vents_h"]), len(r["vents_v"]), len(r["blobs"]),
            ", ".join("%s %.2f" % kv for kv in r["class_share"].items() if kv[1] > 0.01)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
