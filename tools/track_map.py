"""Top-down map of a .scrm track: upward-facing track triangles coloured from the texture
atlas (painter's order by height, so bridges cover what runs below), the racing lines, and
each car's start point with an arrow in its driving direction.

    tools\\.venv\\Scripts\\python tools\\track_map.py work\\MAP1.scrm map.png [--size 1600]

The image shows x to the right and z up (the engine's left-handed space seen from above).
The output is derived from the game data: keep it local.
"""

import argparse
import math
import sys

import numpy as np
from PIL import Image, ImageDraw

from scrm_io import load_scrm

LINE_COLOURS = [(255, 40, 40), (255, 160, 0), (255, 255, 0), (60, 255, 60), (0, 220, 255),
                (60, 100, 255), (200, 80, 255), (255, 80, 200), (255, 255, 255), (140, 140, 140)]


def triangle_colours(s, tri_idx):
    """RGB per triangle: the atlas texel under the centroid's uv (textured patterns) or the
    vertex colour (flat patterns)."""
    v = s.vertices
    pattern = v["pattern"][tri_idx[:, 0]] & 0xFF
    uv = v["uv"][tri_idx].mean(axis=1)
    base = v["tex_base"][tri_idx[:, 0]].astype(np.int64)
    size = v["tex_size"][tri_idx[:, 0]].astype(np.int64)
    max_u, max_v = size & 0xFFFF, size >> 16
    tu = np.clip(np.floor(uv[:, 0] * (max_u + 1) / 256.0).astype(np.int64), 0, max_u)
    tv = np.clip(np.floor(uv[:, 1] * (max_v + 1) / 256.0).astype(np.int64), 0, max_v)
    addr = base + tv * 256 + tu
    atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)
    addr = np.clip(addr, 0, len(atlas) - 1)
    tex = atlas[addr, :3].astype(np.int64)
    col = v["color"][tri_idx[:, 0]].astype(np.int64)
    flat = np.stack([col & 255, (col >> 8) & 255, (col >> 16) & 255], axis=1)
    textured = (pattern == 5) | (pattern == 6) | (pattern == 10)  # 10: waterfalls (their texels)
    flat = np.where((pattern == 11)[:, None], np.array([22, 38, 42]), flat)  # 11: plunge pools
    return np.where(textured[:, None], tex, flat)


def render_map(s, out_png, size=1600, margin=24, title=None, extra_lines=None):
    start, count = s.track_range()
    tri_idx = s.indices[start:start + count].reshape(-1, 3)
    pos = s.vertices["pos"][tri_idx]                     # (n, 3, 3)
    e1, e2 = pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0]
    nrm = np.cross(e1, e2)
    ln = np.linalg.norm(nrm, axis=1) + 1e-12
    # Front faces are clockwise seen from the visible side (left-handed space): cross(e1, e2)
    # points to the visible side.
    up = nrm[:, 1] / ln
    pattern = s.vertices["pattern"][tri_idx[:, 0]] & 0xFF
    keep = (up > 0.25) & (pattern != 6)
    tri_idx, pos = tri_idx[keep], pos[keep]
    cols = triangle_colours(s, tri_idx)
    xs, zs = pos[:, :, 0], pos[:, :, 2]
    x0, x1, z0, z1 = xs.min(), xs.max(), zs.min(), zs.max()
    for p in s.paths:
        x0, x1 = min(x0, p[:, 0].min()), max(x1, p[:, 0].max())
        z0, z1 = min(z0, p[:, 2].min()), max(z1, p[:, 2].max())
    scale = (size - 2 * margin) / max(x1 - x0, z1 - z0, 1.0)
    w = int((x1 - x0) * scale) + 2 * margin
    h = int((z1 - z0) * scale) + 2 * margin

    def px(x, z):
        return margin + (x - x0) * scale, margin + (z1 - z) * scale

    img = Image.new("RGB", (w, h), (24, 28, 24))
    d = ImageDraw.Draw(img)
    order = np.argsort(pos[:, :, 1].max(axis=1))
    sx = margin + (xs - x0) * scale
    sy = margin + (z1 - zs) * scale
    for k in order:
        d.polygon([(sx[k, 0], sy[k, 0]), (sx[k, 1], sy[k, 1]), (sx[k, 2], sy[k, 2])],
                  fill=tuple(int(c) for c in cols[k]))
    for k, p in enumerate(s.paths):
        c = LINE_COLOURS[k % len(LINE_COLOURS)]
        pts = [px(q[0], q[2]) for q in p] + [px(p[0][0], p[0][2])]
        d.line(pts, fill=c, width=1)
    for k, p in enumerate(s.paths):
        c = LINE_COLOURS[k % len(LINE_COLOURS)]
        ax, ay = px(p[0][0], p[0][2])
        j = min(8, len(p) - 1)
        bx, by = px(p[j][0], p[j][2])
        ang = math.atan2(by - ay, bx - ax)
        r = 4
        d.ellipse((ax - r, ay - r, ax + r, ay + r), outline=(0, 0, 0), fill=c)
        tip = (ax + math.cos(ang) * 14, ay + math.sin(ang) * 14)
        d.line([(ax, ay), tip], fill=c, width=2)
        for da in (2.6, -2.6):
            d.line([tip, (tip[0] + math.cos(ang + da) * 6, tip[1] + math.sin(ang + da) * 6)], fill=c, width=2)
    for line, c in (extra_lines or ()):
        d.line([px(x, z) for x, z in line], fill=c, width=2)
    lengths = []
    for p in s.paths:
        dd = np.diff(np.vstack([p[:, :3], p[:1, :3]]), axis=0)
        lengths.append(float(np.sqrt((dd * dd).sum(1)).sum()))
    label = (title + "  " if title else "") + "%.0f x %.0f m, line %.0f m" % (x1 - x0, z1 - z0, lengths[0] if lengths else 0)
    d.rectangle((0, 0, 8 + 6 * len(label), 16), fill=(0, 0, 0))
    d.text((4, 3), label, fill=(255, 255, 255))
    img.save(out_png)
    return img.size


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scrm")
    ap.add_argument("png")
    ap.add_argument("--size", type=int, default=1600)
    a = ap.parse_args()
    s = load_scrm(a.scrm)
    w, h = render_map(s, a.png, a.size, title=a.scrm.replace("\\", "/").split("/")[-1])
    print("%s: %dx%d" % (a.png, w, h))


if __name__ == "__main__":
    sys.exit(main())
