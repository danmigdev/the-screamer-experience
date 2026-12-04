r"""Landmark sheets (round 3): every landmark of the kits rendered on the CPU with its
companions (trees round it), two views each, one sheet per kit family.

    preview.py landmarks OUT [REGION ...]      (default: one region per kit family)
    preview.py allot ROUTE_SPEC [--per-leg 2] [--seed 0]
        ROUTE_SPEC: leg=region,leg=region,...  (region '-' for an undressed leg)
"""

import os
import time

import numpy as np

from . import kits
from .geom import Batch, Proto

FAMILY_REGIONS = ["russia_steppe", "russia_winter", "india_plains", "southern_italy", "china", "savanna", "sahel",
                  "equatorial", "amazon_edge", "andes", "atacama", "patagonia", "usa_prairie", "usa_southwest",
                  "usa_appalachia"]


def composite(el, v=0, seed=0):
    """Proto of a landmark with its companions as the placer would set them (yaw 0)."""
    b = Batch()
    b.add(el.proto(v, "near"), (0, 0, 0))
    comps = getattr(el, "companions", None)
    if comps is not None:
        rng = np.random.default_rng(seed)
        for cel, dx, dz, sc in comps(v, rng):
            b.add(cel.proto(0, "near"), (dx, 0, dz), yaw=float(rng.uniform(0, 6.28)), scale=sc)
    a = b.arrays()
    pr = Proto()
    pr.name = el.name
    pr.info = {}
    pr.P, pr.N, pr.UV, pr.C = a["P"], a["N"], a["UV"], a["C"]
    pr.M, pr.F, pr.T, pr.mats = a["M"], a["F"], a["T"], a["mats"]
    pr._bounds()
    return pr


def sheets(out, regions=None, per_sheet=8, log=print):
    from .preview import object_sheet
    os.makedirs(out, exist_ok=True)
    regions = regions or FAMILY_REGIONS
    seen = set()
    paths = []
    rows = []
    for region in regions:
        kit = kits.get(region)
        items = []
        for el in kit.landmark_elements():
            if el.tag in seen:
                continue
            seen.add(el.tag)
            t0 = time.time()
            pr = composite(el)
            rows.append((region, el.tag, el.category, pr.tris(), pr.height, 2 * pr.radius))
            label = el.tag + ("" if el.category != "far" else " (far)")
            items.append((label, pr))
            log("  %-34s %7d tris  h %5.1f m  w %5.1f m  (%.1f s)" % (el.tag, pr.tris(), pr.height, 2 * pr.radius,
                                                                    time.time() - t0))
        ground = kit.ground()["base"][0][0]
        for k in range(0, len(items), per_sheet):
            p = os.path.join(out, "landmarks_%s_%d.png" % (region, k // per_sheet + 1))
            object_sheet(items[k:k + per_sheet], p, "%s: landmarks (with companions), sheet %d" % (region, k // per_sheet + 1),
                         cols=2, ground=ground)
            paths.append(p)
            log("  sheet %s" % p)
    return paths, rows


def allot_main(args):
    import scenery_kits as SK
    spec = args[0]
    per = int(args[args.index("--per-leg") + 1]) if "--per-leg" in args else 2
    seed = int(args[args.index("--seed") + 1]) if "--seed" in args else 0
    legs = []
    for item in spec.split(","):
        lid, reg = item.split("=")
        legs.append((lid, None if reg in ("-", "") else reg))
    out = SK.allot_landmarks(legs, per_leg=per, seed=seed)
    allt = [t for v in out.values() for t in v]
    for lid, reg in legs:
        print("%-5s %-16s %s" % (lid, reg or "-", ", ".join(out[lid]) or "-"))
    print("tags %d, distinct %d" % (len(allt), len(set(allt))))
    return 0
