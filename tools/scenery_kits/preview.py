r"""CPU previews of the regional scenery kits (no GPU):

- object sheets: every element of a kit, variant by variant, rendered one by one (front three-
  quarter view with sun shadows, and a view from behind / above), with triangle counts;
- dressed sample legs: a .scrm leg (any export with a racing line) dressed by a kit, written
  to a new .scrm, and rendered from the chase camera at several distances and from above.

    C:\Python312\python.exe tools\scenery_kits\preview.py objects savanna OUT_DIR
    C:\Python312\python.exe tools\scenery_kits\preview.py leg work\MAP6.scrm savanna OUT_DIR [--seed N]
        [--section D0 D1] [--line K] [--budget TRIS]
    C:\Python312\python.exe tools\scenery_kits\preview.py hosts SCRM[,SCRM..] REGION [--window M] [--step M] [--top N]
        ranks host sections by how well they can be dressed as the region (scenery_kits/hosts.py)
    C:\Python312\python.exe tools\scenery_kits\preview.py materials savanna OUT_DIR
    C:\Python312\python.exe tools\scenery_kits\preview.py landmarks OUT_DIR [REGION ...]
        sheets of every landmark with its companions (one region per kit family by default)
    C:\Python312\python.exe tools\scenery_kits\preview.py allot 1-1=russia_winter,2-1=russia_taiga,... [--per-leg 2]
        landmark allotment over the legs of a route (no tag twice)

Views are software rendered with the engine's conventions (atlas texels, alpha test, back-face
culling with RT, bit 14 tint, sun-facing / shadow colour, fog). Outputs derived from game
tracks stay under work\.
"""

import math
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "scenery_kits"
    import scenery_kits  # noqa: F401

from . import lib
from . import raster as R


def _font(size=12):
    for n in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _ground_scene(size, mat=None, colour=(150, 140, 120), atlas=None, placed=None):
    """A flat ground square under an object (textured with the kit ground when given)."""
    s = size
    pos = np.array([[[-s, 0, -s], [-s, 0, s], [s, 0, s]], [[-s, 0, -s], [s, 0, s], [s, 0, -s]]], float)
    uv = np.array([[[0, 0], [0, 256], [256, 256]], [[0, 0], [256, 256], [256, 0]]], float)
    sc = {"pos": pos, "uv": uv, "nrm": np.array([[0, 1, 0], [0, 1, 0]], float),
          "col": np.array([colour, colour], float), "pattern": np.array([0, 0]), "shade": np.array([False, False]),
          "base": np.array([0, 0]), "size": np.array([0, 0]), "atlas": atlas}
    if mat is not None and placed is not None and mat in placed:
        b, z = placed[mat]
        sc["pattern"] = np.array([5, 5])
        sc["base"] = np.array([b, b])
        sc["size"] = np.array([z, z])
    return sc


def render_proto(pr, W=360, H=300, views=("front", "back"), ground=None, sun=(0.5, 0.7, -0.4)):
    """Images of one prototype from the given views."""
    a = {"P": pr.P, "N": pr.N, "UV": pr.UV, "C": pr.C, "M": pr.M, "F": pr.F, "T": pr.T, "mats": pr.mats}
    names = list(pr.mats) + ([ground] if ground and ground not in pr.mats else [])
    atlas, placed = R.pack_materials(lib.MATERIALS, names)
    sc = R.scene_from_arrays(a, lib.MATERIALS, atlas, placed)
    lo, hi = pr.lo.astype(float), pr.hi.astype(float)
    centre = (lo + hi) / 2
    ext = float(np.linalg.norm(hi - lo))
    gs = _ground_scene(max(ext * 1.2, 6), ground, atlas=atlas, placed=placed)
    scene = R.scene_concat([sc, gs])
    imgs = []
    for v in views:
        if v == "front":
            d = np.array([-0.55, 0.32, -1.0])
        elif v == "back":
            d = np.array([0.7, 0.45, 0.85])
        elif v == "top":
            d = np.array([0.05, 1.0, -0.25])
        else:
            d = np.array([1.0, 0.25, -0.3])
        d /= np.linalg.norm(d)
        dist = ext / (2 * math.tan(R.FOVY / 2)) * 1.05 + 1.0
        eye = centre + d * dist
        cam = R.Camera(eye, centre, W, H)
        imgs.append(R.render(scene, cam, sun=sun, shadows=True, shadow_res=1024,
                             shadow_extent=(centre, ext * 1.3 + 4), fog_density=0.0004))
    return imgs


def object_sheet(items, path, title="", W=300, H=260, cols=4, ground=None):
    """items: [(label, proto)]; two views per item."""
    rows = (len(items) + cols - 1) // cols
    cell_w, cell_h = W * 2 + 6, H + 22
    sheet = Image.new("RGB", (cols * cell_w + 6, rows * cell_h + 30), (30, 32, 36))
    d = ImageDraw.Draw(sheet)
    f = _font(13)
    d.text((8, 6), title, fill=(240, 240, 240), font=_font(16))
    for k, (label, pr) in enumerate(items):
        imgs = render_proto(pr, W, H, ground=ground)
        x, y = 6 + (k % cols) * cell_w, 30 + (k // cols) * cell_h
        for j, im in enumerate(imgs):
            sheet.paste(Image.fromarray(im), (x + j * (W + 2), y))
        d.text((x + 2, y + H + 3), "%s  %d tris  %.1f m" % (label, pr.tris(), pr.height), fill=(230, 230, 230), font=f)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    sheet.save(path)
    return path


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    cmd = args[0]
    if cmd == "objects":
        from . import kits
        region, out = args[1], args[2]
        kit = kits.get(region)
        t0 = time.time()
        paths = kit.object_sheets(out)
        print("\n".join(paths))
        print("%.1f s" % (time.time() - t0))
        return 0
    if cmd == "materials":
        from . import kits
        from . import painter
        region, out = args[1], args[2]
        kit = kits.get(region)
        names = kit.material_names()
        p = painter.contact_sheet([lib.MATERIALS[n] for n in names], os.path.join(out, "%s_materials.png" % region),
                                  thumb=128, cols=10)
        print(p)
        return 0
    if cmd == "leg":
        from . import legview
        return legview.main(args[1:])
    if cmd == "hosts":
        from . import hosts
        return hosts.main(args[1:])
    if cmd == "landmarks":
        from . import lmsheet
        t0 = time.time()
        paths, rows = lmsheet.sheets(args[1], args[2:] or None)
        for p in paths:
            print(p)
        print("%d landmarks, %.1f s" % (len(rows), time.time() - t0))
        return 0
    if cmd == "allot":
        from . import lmsheet
        return lmsheet.allot_main(args[1:])
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
