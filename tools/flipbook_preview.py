r"""CPU preview of the animated textures of an exported .scrm (tools/flipbook.py; no GPU): for each
animated material a view of its biggest group of faces, drawn by tools/cpu_view.py at several
times with the frame the original shows then (frame count x clock phase >> 14), side by side.

    python tools\flipbook_preview.py work\MAP2.scrm OUTDIR [--times 0:0.1:0.2:0.3:0.4] [--size 400x240]
           [--only BASE[:BASE...]]

Writes OUTDIR\flipbook_<track>_<texBase>.png (one strip per material, frame index in the corner)
and OUTDIR\flipbook_<track>.png (all of them). Outputs are derived from the game data: keep them
local (work\...).
"""

import argparse
import copy
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cpu_view  # noqa: E402
import flipbook  # noqa: E402
from scrm_io import load_scrm  # noqa: E402


def tables(s):
    a = np.frombuffer(s.atlas, np.uint8).reshape(-1, 256, 4).astype(np.int64)
    first = a[:, 0, 0] | (a[:, 0, 1] << 8) | (a[:, 0, 2] << 16) | (a[:, 0, 3] << 24)
    out = {}
    for row in np.nonzero(first == flipbook.MAGIC)[0]:
        t = a[row, :8]
        u = t[:, 0] | (t[:, 1] << 8) | (t[:, 2] << 16) | (t[:, 3] << 24)
        out[(int(u[1]), int(u[2]))] = {"row": int(row), "n": int(u[3])}
    return out


def crop(it, keep):
    for k in ("pos", "uv", "pattern", "shade", "base", "size", "vcol", "col0"):
        setattr(it, k, getattr(it, k)[keep])
    return it


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scrm")
    ap.add_argument("out")
    ap.add_argument("--times", default="0:0.1:0.2:0.3:0.4")
    ap.add_argument("--size", default="400x240")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    W, H = (int(v) for v in a.size.split("x"))
    times = [float(v) for v in a.times.replace(",", ":").split(":")]
    only = {int(v) for v in a.only.replace(",", ":").split(":") if v}
    os.makedirs(a.out, exist_ok=True)
    s = load_scrm(a.scrm)
    track = os.path.splitext(os.path.basename(a.scrm))[0]
    tabs = tables(s)
    print("%s: %d animated textures" % (a.scrm, len(tabs)))
    full = cpu_view.Item(s, np.eye(4), cull=False)
    col = full.col0
    centres = full.pos.mean(axis=1)
    strips = []
    for key, tb in sorted(tabs.items()):
        if only and key[0] not in only:
            continue
        sel = ((col >> 24) == 253) & (full.base == key[0]) & (full.size == key[1])
        if not sel.any():
            print("  %d: no flipbook faces (a waterfall: --original-anim in the engine)" % key[0])
            continue
        P = full.pos[sel]
        c = P.mean(axis=1)
        # The biggest group: faces within 12 m of the densest face centre.
        d = np.linalg.norm(c[:, None, [0, 2]] - c[None, :, [0, 2]], axis=2) if len(c) < 3000 else None
        k0 = int(np.argmax((d < 12.0).sum(1))) if d is not None else 0
        grp = np.linalg.norm(c[:, [0, 2]] - c[k0, [0, 2]], axis=1) < 12.0
        Pg = P[grp].reshape(-1, 3)
        centre = Pg.mean(axis=0)
        r = max(float(np.linalg.norm(Pg.max(0) - Pg.min(0))) * 0.5, 0.5)
        e1, e2 = P[grp][:, 1] - P[grp][:, 0], P[grp][:, 2] - P[grp][:, 0]
        nn = np.cross(e1, e2)
        # The dominant plane (sign-free: banners and flags have faces back to back).
        _, _, vt = np.linalg.svd(nn, full_matrices=False)
        n = vt[0] / max(np.linalg.norm(vt[0]), 1e-9)
        if abs(n[1]) > 0.7:  # lying (the sea): from above and aside
            eye = centre + np.array([0.0, 0.9 * r + 4.0, 0.0]) + np.array([1.0, 0.0, 0.6]) * (1.2 * r + 6.0)
        else:
            nh = np.array([n[0], 0.0, n[2]])
            nh /= max(np.linalg.norm(nh), 1e-9)
            eye = centre + nh * (1.6 * r + 3.0) + np.array([0.0, 0.25 * r, 0.0])
        it = crop(copy.copy(full), np.linalg.norm(centres - centre, axis=1) < 4.0 * r + 80.0)
        frames = []
        for t in times:
            cpu_view.FLIP_TIME = t
            img = Image.fromarray(cpu_view.render([it], eye, centre, W, H))
            ImageDraw.Draw(img).text((4, 4), "t %.2f s frame %d/%d" % (t, flipbook.phase_frame(tb["n"], t), tb["n"]),
                                     fill=(255, 255, 0))
            frames.append(np.asarray(img))
        cpu_view.FLIP_TIME = None
        strip = np.concatenate(frames, axis=1)
        p = os.path.join(a.out, "flipbook_%s_%d.png" % (track, key[0]))
        Image.fromarray(strip).save(p)
        strips.append(strip)
        print("  %d (%dx%d, %d frames): %d faces, view from (%.1f, %.1f, %.1f) -> %s" % (
            key[0], (key[1] & 0xFFFF) + 1, (key[1] >> 16) + 1, tb["n"], int(sel.sum()), eye[0], eye[1], eye[2], p))
    if strips:
        Image.fromarray(np.concatenate(strips, axis=0)).save(os.path.join(a.out, "flipbook_%s.png" % track))


if __name__ == "__main__":
    main()
