r"""Host choice helper for the world-routes builder: ranks the sections of an exported track (or
of several) by how well they can be dressed as a region.

    preview.py hosts SCRM[,SCRM...] REGION [--window 1500] [--step 250] [--top 5]

Per window of the racing line (default 1.5 km every 250 m), measured on the host itself:
- free ground: share of a lattice of points 5-120 m from the drivable road where a 3 m object
  can stand (natural ground or ground fill, slope under 30 deg, nothing there);
- contradicting objects: footprint area of the host's buildings, walls, hedges, box trees and
  billboards (hostscan classes the kit replaces) per 100 m of road: everything the kit has to
  remove and rebuild (scored against 3000 m2 per 100 m, a town street);
- ground colour: distance between the host's natural-ground texels and the region's ground
  palette (0 = same colour, 1 = far apart);
- snow: share of snowy ground (wanted only by russia_winter);
- water: share of water cells within 300 m (wanted by southern_italy, amazon_edge);
- relief: standard deviation of the ground height within 150 m (hills wanted by india_hills,
  southern_italy, andes, mediterranean; flat by usa_prairie, russia_steppe, savanna, atacama).
Score (higher is better) = 1.2 free + 0.9 (1 - colour) + 0.8 (1 - contradiction) + region
terms; returned with every metric so the builder can apply its own weights.
"""

import json
import math
import sys

import numpy as np

from . import hostscan, kits, lib, terrain

WANT_WATER = {"southern_italy": 0.6, "amazon_edge": 0.4, "mediterranean": 0.2}
WANT_HILLS = {"india_hills": 1.0, "southern_italy": 0.8, "andes": 0.8, "mediterranean": 0.4, "china": 0.6,
              "usa_appalachia": 0.4}
WANT_FLAT = {"usa_prairie": 0.8, "russia_steppe": 0.8, "savanna": 0.5, "atacama": 0.6, "sahel": 0.5,
             "patagonia": 0.5}


def _palette_colour(region):
    kit = kits.get(region)
    pal = kit.ground()
    cols, ws = [], []
    for m, w in pal["base"]:
        cols.append(lib.get(m).mean_colour())
        ws.append(w)
    return np.average(np.array(cols), axis=0, weights=ws)


def rank(scrm_path, region, window=1500.0, step=250.0, log=print):
    leg = terrain.Leg.from_scrm(scrm_path, ignore_plants=True)
    grid = terrain.Grid(leg)
    scan = hostscan.scan(leg, grid, log=lambda *a: None)
    kit = kits.get(region)
    replace = set(kit.replace_classes)
    target = _palette_colour(region)
    atlas = np.frombuffer(leg.source.atlas, np.uint8).reshape(-1, 4)
    g = leg.ground
    nat = np.isin(g.cls, ["terrain", "fill"])
    cen = g.tris.mean(1)
    s_tri = grid.sample(grid.s_at, cen[:, 0], cen[:, 2], -1.0)
    # texel colour per natural ground material
    mcol = {}
    for b, z in np.unique(g.mats[nat], axis=0):
        w, h = (int(z) & 0xFFFF) + 1, (int(z) >> 16) + 1
        vv, uu = np.mgrid[0:h:4, 0:w:4]
        mcol[(int(b), int(z))] = atlas[np.clip(int(b) + vv * 256 + uu, 0, len(atlas) - 1), :3].reshape(-1, 3).mean(0) / 255
    tri_col = np.zeros((len(g), 3))
    tri_snow = np.zeros(len(g), bool)
    area = 0.5 * np.linalg.norm(np.cross(g.tris[:, 1] - g.tris[:, 0], g.tris[:, 2] - g.tris[:, 0]), axis=1)
    for k in np.nonzero(nat)[0]:
        c = mcol[(int(g.mats[k, 0]), int(g.mats[k, 1]))]
        tri_col[k] = c
        tri_snow[k] = c.min() > 0.63 and c.max() - c.min() < 0.16
    # objects to replace: centre s and footprint area
    objs = [o for o in (scan or {}).get("objects", []) if o["class"] in replace]
    o_s = np.array([grid.sample(grid.s_at, np.array([(o["lo"][0] + o["hi"][0]) / 2]),
                                np.array([(o["lo"][2] + o["hi"][2]) / 2]), -1.0)[0] for o in objs])
    o_a = np.array([max(1.0, (o["hi"][0] - o["lo"][0]) * (o["hi"][2] - o["lo"][2])) for o in objs])
    # lattice of candidate points in the band
    ii, jj = np.mgrid[0:grid.nz:4, 0:grid.nx:4]
    ii, jj = ii.ravel(), jj.ravel()
    band = (grid.d_edge[ii, jj] > 5) & (grid.d_edge[ii, jj] < 120)
    ii, jj = ii[band], jj[band]
    px, pz = grid.xz(ii, jj)
    p_s = grid.s_at[ii, jj]
    free = grid.free(px, pz, 3.0, d_min=4.0, max_slope=30.0)
    water = grid.cls[ii, jj] == 4
    hgt = grid.height[ii, jj]
    L = leg.s[-1]
    out = []
    s0 = 0.0
    while s0 + window * 0.5 < L:
        s1 = min(s0 + window, L)
        m = (p_s >= s0) & (p_s < s1)
        sel = nat & (s_tri >= s0) & (s_tri < s1)
        if m.sum() < 10 or not sel.any():
            s0 += step
            continue
        f_free = float(free[m].mean())
        col = np.average(tri_col[sel], axis=0, weights=area[sel])
        c_dist = float(np.clip(np.linalg.norm(col - target) / 0.6, 0, 1))
        snow = float(np.average(tri_snow[sel], weights=area[sel]))
        wat = float(water[m].mean())
        near = m & (grid.d_edge[ii, jj] < 150)
        relief = float(np.nanstd(hgt[near])) if near.any() else 0.0
        om = (o_s >= s0) & (o_s < s1)
        contra = float(o_a[om].sum() / max(s1 - s0, 1.0) * 100.0) if len(o_a) else 0.0
        contra_n = float(np.clip(contra / 3000.0, 0, 1))     # 3000 m2 of footprints per 100 m: a town street
        score = 1.2 * f_free + 0.9 * (1 - c_dist) + 0.8 * (1 - contra_n)
        score += WANT_WATER.get(region, 0.0) * min(wat * 5, 1.0)
        score += WANT_HILLS.get(region, 0.0) * min(relief / 12.0, 1.0)
        score += WANT_FLAT.get(region, 0.0) * (1 - min(relief / 12.0, 1.0))
        score -= (1.5 * snow) if region != "russia_winter" else -1.5 * (snow - 0.5)
        out.append({"track": scrm_path, "s0": round(s0, 0), "s1": round(s1, 0), "score": round(score, 3),
                    "free": round(f_free, 3), "colour_distance": round(c_dist, 3), "contradicting_m2_per_100m": round(contra, 1),
                    "snow": round(snow, 3), "water": round(wat, 3), "relief_m": round(relief, 1)})
        s0 += step
    out.sort(key=lambda r: -r["score"])
    return out


def main(args):
    tracks = args[0].split(",")
    region = args[1]
    window = float(args[args.index("--window") + 1]) if "--window" in args else 1500.0
    step = float(args[args.index("--step") + 1]) if "--step" in args else 250.0
    top = int(args[args.index("--top") + 1]) if "--top" in args else 5
    rows = []
    for t in tracks:
        rows += rank(t, region, window, step)
    rows.sort(key=lambda r: -r["score"])
    print("host sections for %s (window %.0f m):" % (region, window))
    print("%-48s %6s %6s %6s %6s %6s %8s %6s %6s %6s" % ("track", "s0", "s1", "score", "free", "colour", "contra", "snow",
                                                        "water", "relief"))
    for r in rows[:top]:
        print("%-48s %6.0f %6.0f %6.2f %6.2f %6.2f %8.1f %6.2f %6.2f %6.1f" % (
            r["track"][-48:], r["s0"], r["s1"], r["score"], r["free"], r["colour_distance"],
            r["contradicting_m2_per_100m"], r["snow"], r["water"], r["relief_m"]))
    if "--json" in args:
        json.dump(rows, open(args[args.index("--json") + 1], "w"), indent=1)
    return 0
