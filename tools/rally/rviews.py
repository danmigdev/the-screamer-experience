"""CPU previews of exported Rally tracks (.scrm), no GPU: top-down maps cropped to the racing
lines, chase-camera views along the line, and every car model from four sides. Uses the
software rasteriser of tools/cpu_view.py and the map renderer of tools/track_map.py.

    python -I tools\\rally\\rviews.py map   TRACK.scrm OUT.png [--margin 60] [--size 1400]
    python -I tools\\rally\\rviews.py views TRACK.scrm OUT.png [--at 0,500,1000,...] [--line 0]
    python -I tools\\rally\\rviews.py cars  TRACK.scrm OUT.png
Outputs are derived from the game data: keep them local (work\\agent_rally\\).
"""

import argparse
import copy
import math
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import cpu_view  # noqa: E402
import track_map  # noqa: E402
from scrm_io import load_scrm  # noqa: E402


def cropped(s, margin):
    """Copy of s whose track part keeps only triangles within the lines' box + margin (the
    ground fill reaches kilometres beyond the track)."""
    P = np.concatenate([p[:, :3] for p in s.paths])
    x0, x1 = P[:, 0].min() - margin, P[:, 0].max() + margin
    z0, z1 = P[:, 2].min() - margin, P[:, 2].max() + margin
    start, count = s.track_range()
    tri = s.indices[start:start + count].reshape(-1, 3)
    c = s.vertices["pos"][tri].mean(axis=1)
    keep = (c[:, 0] >= x0) & (c[:, 0] <= x1) & (c[:, 2] >= z0) & (c[:, 2] <= z1)
    t = copy.copy(s)
    t.indices = tri[keep].reshape(-1)
    t.parts = [["track", 0, len(t.indices), 0, 0, (0, 0, 0), 0.0]]
    return t


def car_item(s, owner):
    """cpu_view.Item-like triangles of one car model (body + wheels at their offsets)."""
    tris, offs = [], []
    for name, start, count, kind, own, offset, radius in s.parts:
        if own != owner or kind not in (1, 2, 3):
            continue
        t = s.indices[start:start + count].reshape(-1, 3)
        tris.append(t)
        offs.append(np.repeat(np.array([offset if kind in (2, 3) else (0, 0, 0)], np.float64), len(t), axis=0))
    tri = np.concatenate(tris)
    off = np.concatenate(offs)
    v = s.vertices
    it = types.SimpleNamespace()
    it.s = s
    it.pos = v["pos"][tri].astype(np.float64) + off[:, None, :]
    it.uv = v["uv"][tri].astype(np.float64)
    it.pattern = (v["pattern"][tri[:, 0]] & 0xFF).astype(np.int64)
    it.shade = ((v["pattern"][tri[:, 0]] >> 14) & 1).astype(bool)
    it.base = v["tex_base"][tri[:, 0]].astype(np.int64)
    it.size = v["tex_size"][tri[:, 0]].astype(np.int64)
    c = v["color"][tri[:, 0]].astype(np.int64)
    it.vcol = np.stack([c & 255, (c >> 8) & 255, (c >> 16) & 255], 1).astype(np.float64)
    it.atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)
    it.cull = True
    return it


def cars_sheet(s, out, cell=(360, 240)):
    owners = sorted({p[4] for p in s.parts if p[3] == 1})
    bg = types.SimpleNamespace(sky_row=0, fog=(0.55, 0.6, 0.65), sky_top=(0.5, 0.6, 0.7))
    views = [("front 3/4", (-4.2, 1.6, -5.2)), ("rear 3/4", (4.6, 1.8, 5.0)), ("side", (-7.0, 0.9, 0.0)),
             ("top", (0.01, 8.5, 0.5))]
    W, H = cell
    sheet = Image.new("RGB", (W * len(views), (H + 16) * len(owners)), (30, 30, 34))
    d = ImageDraw.Draw(sheet)
    for r, owner in enumerate(owners):
        it = car_item(s, owner)
        P = it.pos.reshape(-1, 3)
        size = P.max(0) - P.min(0)
        centre = (P.max(0) + P.min(0)) / 2
        for c, (vname, e) in enumerate(views):
            eye = centre + np.array(e)
            img = cpu_view.render([it], eye, centre, W, H, sky_from=bg)
            sheet.paste(Image.fromarray(img), (c * W, r * (H + 16) + 16))
        d.text((4, r * (H + 16) + 2), "model %d: %.2f m long, %.2f m wide, %.2f m high (nose = -z)" % (
            owner, size[2], size[0], size[1]), fill=(255, 255, 0))
    sheet.save(out)
    return sheet.size


def views_sheet(s, out, at, line=0, size=(640, 360)):
    item = cpu_view.Item(s, np.eye(4), True)
    p = s.paths[line].astype(np.float64)
    L = cpu_view._cum(p)[-1]
    W, H = size
    cols = 2
    rows = (len(at) + cols - 1) // cols
    sheet = Image.new("RGB", (W * cols, H * rows), (0, 0, 0))
    for k, a in enumerate(at):
        a = a % L
        eye, tgt = cpu_view.chase(p, max(a, 10.0))
        img = Image.fromarray(cpu_view.render([item], eye, tgt, W, H))
        cpu_view.label(img, "%s  %.0f m of %.0f" % (os.path.basename(out).split("_views")[0], a, L))
        sheet.paste(img, ((k % cols) * W, (k // cols) * H))
    sheet.save(out)
    return sheet.size


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["map", "views", "cars"])
    ap.add_argument("scrm")
    ap.add_argument("out")
    ap.add_argument("--margin", type=float, default=60.0)
    ap.add_argument("--size", type=int, default=1400)
    ap.add_argument("--at", default="")
    ap.add_argument("--line", type=int, default=0)
    a = ap.parse_args()
    s = load_scrm(a.scrm)
    if a.cmd == "map":
        print(a.out, track_map.render_map(cropped(s, a.margin), a.out, a.size,
                                          title=os.path.basename(a.scrm)))
    elif a.cmd == "cars":
        print(a.out, cars_sheet(s, a.out))
    else:
        L = float(cpu_view._cum(s.paths[a.line].astype(np.float64))[-1])
        at = [float(x) for x in a.at.split(",")] if a.at else [L * k / 8 for k in range(8)]
        print(a.out, views_sheet(s, a.out, at, a.line))


if __name__ == "__main__":
    main()
