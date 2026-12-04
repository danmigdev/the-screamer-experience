"""Host scan: finds the host track's buildings, walls, hedges and other objects in an exported
.scrm (no object names needed), so a kit can remove the ones that contradict its region and put
its own buildings in their place at similar positions and sizes.

1. Material class per track triangle: the HD pack's class (`<scrm>_hd.bin` v2), else
   feat/photoreal-textures' sidecar (`work/agent_textures/packs/<TRACK>_hd_materials.json`), else a
   colour test on the texels (green -> foliage, low saturation -> concrete / stone, warm ->
   brick, ...).
2. Objects: connected components of the non-ground triangles (walls, roofs, props; plants and
   ground excluded) through shared vertex positions (2 cm).
3. Class per object: 'structure' (touches the road surface in plan: bridges, tunnels, gantries,
   guard rails, kerbs: always kept), 'terrain' (larger than 160 m or rock-like: cliffs,
   mountains), 'building' (tall, mostly upright planar walls of facade / brick / wood /
   concrete, or roofs), 'hedge' (foliage walls), 'wall' (low long walls and fences), 'sign',
   'vehicle' (long metal objects: trains, boats), 'prop' (small).
4. Slots: every removed building leaves a slot (centre, footprint radius, height, yaw of its
   long axis, distance to the road); every removed wall / hedge a polyline along its long
   axis. The kits fill them (kits.Kit.fill_slots).
"""

import json
import math
import os
import struct

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

# hd_materials classes
OTHER, ASPHALT, MARKING, GRASS, DIRT, CONCRETE, BRICK, METAL, FACADE, FOLIAGE, SKY, SIGN, CAR, WOOD = range(14)
BUILDING_CLASSES = (CONCRETE, BRICK, FACADE, WOOD, METAL)


def material_classes(leg):
    """{(base, size): class} for the host's materials."""
    out = {}
    path = getattr(leg, "path", None)
    if path:
        base_name = os.path.basename(os.path.splitext(path)[0])
        cand = [os.path.splitext(path)[0] + "_hd.bin",
                os.path.join(os.path.dirname(path), base_name.split("_")[0] + "_hd.bin")]
        for c in cand:
            if os.path.exists(c):
                b = open(c, "rb").read()
                if b[:4] == b"SCHD":
                    v, sc, w, h, n = struct.unpack_from("<5I", b, 4)
                    if v >= 2:
                        for k in range(n):
                            r = struct.unpack_from("<7I", b, 24 + 28 * k)
                            out[(r[0], r[1])] = r[6] & 0xFF
                        return out
        # photoreal sidecar of the Screamer 1 tracks
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        for name in (base_name.split("_")[0],):
            side = os.path.join(root, "work", "agent_textures", "packs", name + "_hd_materials.json")
            if os.path.exists(side):
                d = json.load(open(side))
                for m in d.get("materials", []):
                    out[(m["base"], m["size"])] = int(m.get("class_id", 0))
                return out
    return out


def _colour_class(rgb):
    """Fallback class from a material's mean texel colour."""
    r, g, b = rgb
    mx, mn = max(rgb), min(rgb)
    sat = (mx - mn) / max(mx, 1e-3)
    if g > r * 1.08 and g > b * 1.1 and sat > 0.2:
        return FOLIAGE
    if sat < 0.12:
        return CONCRETE
    if r > g * 1.15 and r > b * 1.3:
        return BRICK
    return FACADE


def scan(leg, grid, log=print):
    """Objects of the host (see the module docstring). Returns a dict with per-object arrays and
    the triangle membership."""
    t = leg.track
    P, cls, pat, base, size = t["P"], t["cls"], t["pat"], t["base"], t["size"]
    ny, area, ids = t["ny"], t["area"], t["ids"]
    plant = (((pat >> 14) & 1) == 1) | t["plant_dropped"]
    cen = P.mean(1)
    gh = grid.ground_h(cen[:, 0], cen[:, 2])
    above = cen[:, 1] - np.nan_to_num(gh, nan=cen[:, 1])
    cand = ((cls == "skip") | ((cls == "other") & (above > 1.2)) |
            (np.isin(cls, ["terrain", "rock"]) & (above > 2.0))) & ~plant
    idx = np.nonzero(cand)[0]
    if not len(idx):
        return None
    # material class per candidate triangle
    mc = material_classes(leg)
    atlas = np.frombuffer(leg.source.atlas, np.uint8).reshape(-1, 4)
    keys = list(zip(base[idx].tolist(), size[idx].tolist()))
    uniq = {}
    for k in set(keys):
        b, z = k
        w, h = (z & 0xFFFF) + 1, (z >> 16) + 1
        vv, uu = np.mgrid[0:h:4, 0:w:4]
        rgb = atlas[np.clip(b + vv * 256 + uu, 0, len(atlas) - 1), :3].reshape(-1, 3).astype(float).mean(0) / 255
        col = _colour_class(tuple(rgb))
        if k in mc:
            uniq[k] = mc[k]
            # the HD classifier's "other": green ones are foliage (box trees, tree walls)
            if uniq[k] == OTHER and col == FOLIAGE:
                uniq[k] = FOLIAGE
        else:
            uniq[k] = col
    tcls = np.array([uniq[k] for k in keys], np.int64)
    flat = (pat[idx] & 0xFF) == 0
    tcls[flat] = OTHER
    # connectivity through shared positions (2 cm)
    Q = np.round(P[idx] / 0.02).astype(np.int64).reshape(-1, 3)
    _, pid = np.unique(Q, axis=0, return_inverse=True)
    pid = pid.ravel()
    n_t = len(idx)
    rows = np.repeat(np.arange(n_t), 3)
    g = coo_matrix((np.ones(len(rows)), (rows, pid + n_t)), shape=(n_t + pid.max() + 1,) * 2)
    ncomp, lab = connected_components(g, directed=False)
    comp = lab[:n_t]
    # per component statistics
    order = np.argsort(comp, kind="stable")
    comp_s = comp[order]
    starts = np.concatenate([[0], np.nonzero(np.diff(comp_s))[0] + 1, [len(comp_s)]])
    objs = []
    d_edge_pts = None
    for a, b in zip(starts[:-1], starts[1:]):
        tri = idx[order[a:b]]
        cl = tcls[order[a:b]]
        PP = P[tri]
        pts = PP.reshape(-1, 3)
        lo, hi = pts.min(0), pts.max(0)
        ext = hi - lo
        ar = area[tri]
        up = ny[tri]
        vert = up < 0.25
        g_here = grid.ground_h(np.array([(lo[0] + hi[0]) / 2]), np.array([(lo[2] + hi[2]) / 2]))[0]
        g_here = lo[1] if np.isnan(g_here) else g_here
        height = hi[1] - max(min(lo[1], g_here), g_here - 3.0)
        # plan footprint: triangle vertices and centroids
        fx = np.concatenate([pts[:, 0], PP.mean(1)[:, 0]])
        fz = np.concatenate([pts[:, 2], PP.mean(1)[:, 2]])
        de = grid.sample(grid.d_edge, fx, fz, 1e9)
        on_road = float(np.mean(de < 0.3)) if len(de) else 0.0
        hist = np.bincount(cl, weights=ar, minlength=14)
        tot = max(hist.sum(), 1e-6)
        share = hist / tot
        vert_area = ar[vert].sum()
        planar_vert = ar[vert & (up < 0.08)].sum() / max(vert_area, 1e-6)
        span = float(max(ext[0], ext[2]))
        thin = float(min(ext[0], ext[2]))
        objs.append({"tris": ids[tri], "lo": lo, "hi": hi, "height": float(height), "span": span, "thin": thin,
                     "on_road": on_road, "d_edge": float(np.min(de)) if len(de) else 1e9, "share": share,
                     "planar": float(planar_vert), "area": float(tot), "n": int(b - a),
                     "pts": np.stack([fx, fz], 1)})
    # classes
    for o in objs:
        sh = o["share"]
        bshare = sh[list(BUILDING_CLASSES)].sum()
        if o["on_road"] > 0.25 or (o["d_edge"] < 1.5 and o["thin"] < 1.5 and sh[FOLIAGE] < 0.3) or                 (o["on_road"] > 0.02 and o["span"] > 40.0 and o["height"] < 8.0):
            # spans or hugs the drivable road: bridges, tunnels, gantries, guard rails, kerbs
            o["class"] = "structure"
        elif o["n"] >= 12 and o["planar"] > 0.7 and bshare > 0.6 and o["height"] > 2.6 and o["span"] < 60.0:
            o["class"] = "building"  # castles and towers: many upright faces of masonry
        elif o["span"] > 160.0 or (o["n"] < 12 and o["span"] > 25.0) or (o["height"] > 25.0 and o["n"] < 40
                                                                            and o["span"] > 20.0):
            o["class"] = "terrain"   # cliffs, backdrop walls of hills: few large faces
        elif sh[FOLIAGE] + sh[GRASS] > 0.45 and o["height"] < 6.0:
            o["class"] = "hedge"
        elif sh[FOLIAGE] + sh[GRASS] > 0.45:
            o["class"] = "plantlike"   # box trees, tree walls: plants made of plain textured faces
        elif sh[SIGN] > 0.45:
            o["class"] = "sign"
        elif sh[METAL] > 0.5 and o["span"] > 15 and o["thin"] < 6 and o["height"] < 7:
            o["class"] = "vehicle"
        elif o["height"] > 2.6 and o["span"] > 3.0 and bshare > 0.45 and o["planar"] > 0.45:
            o["class"] = "building"
        elif (o["height"] > 2.6 and 3.0 < o["span"] < 45.0 and o["planar"] > 0.6 and o["n"] >= 6
              and (o["thin"] > 2.0 or o["span"] < 15.0) and sh[FOLIAGE] < 0.3 and sh[SIGN] < 0.5):
            o["class"] = "building"  # upright boxes of any plaster / ground-like material
        elif o["height"] <= 3.2 and o["span"] > 4.0 and o["thin"] < 3.0 and bshare + sh[OTHER] > 0.4:
            o["class"] = "wall"
        elif o["height"] > 6.0 and o["span"] > 8.0 and o["planar"] < 0.45:
            o["class"] = "terrain"
        elif o["span"] < 4.0 and o["height"] < 4.0:
            o["class"] = "prop"
        else:
            o["class"] = "other"
    counts = {}
    for o in objs:
        counts[o["class"]] = counts.get(o["class"], 0) + 1
    log("  host scan: %d objects: %s" % (len(objs), ", ".join("%s %d" % kv for kv in sorted(counts.items()))))
    return {"objects": objs, "counts": counts}


def plan_replacements(scan_result, grid, replace=("building", "hedge", "wall", "plantlike", "sign"),
                      section_only=True):
    """Objects to remove and the slots they leave. Buildings are grouped: every non-structure
    object standing mostly inside a removed building's footprint (roofs, chimneys, porches,
    signs on the walls) goes with it, and touching buildings make one slot. Returns (removed
    triangle ids, slots dict: 'building', 'line', 'tree', 'sign')."""
    empty = {"building": [], "line": [], "tree": [], "sign": []}
    if not scan_result:
        return np.zeros(0, np.int64), empty
    objs = scan_result["objects"]

    def in_section(o):
        if not section_only or grid.leg.section is None:
            return True
        c = (o["lo"] + o["hi"]) / 2
        s_at = grid.sample(grid.s_at, np.array([c[0]]), np.array([c[2]]), -1)[0]
        return bool(grid.in_section(np.array([s_at]))[0])

    def cells(o):
        i, j = grid.ij(o["pts"][:, 0], o["pts"][:, 1])
        ok = grid.inside(i, j)
        return i[ok], j[ok]

    rem = []
    slots = {"building": [], "line": [], "tree": [], "sign": []}
    # buildings: footprint mask, grown by 2 m, labelled into groups
    blds = [o for o in objs if o["class"] == "building" and "building" in replace and in_section(o)]
    mask = np.zeros((grid.nz, grid.nx), bool)
    for o in blds:
        i, j = cells(o)
        mask[i, j] = True
    if blds:
        mask = ndimage.binary_closing(mask, iterations=2)
        grown = ndimage.binary_dilation(mask, iterations=2)
        lab, nlab = ndimage.label(grown)
    else:
        grown, lab, nlab = mask, np.zeros_like(mask, np.int32), 0
    groups = {}
    for o in objs:
        if o["class"] in ("structure", "vehicle") or not in_section(o):
            continue
        i, j = cells(o)
        if not len(i):
            continue
        inside = grown[i, j]
        if o["class"] == "terrain":
            # long roofs and gables are few large faces: part of the building when they stand
            # inside its footprint, above the ground and not much larger than it
            gl = grid.ground_h(np.array([(o["lo"][0] + o["hi"][0]) / 2]), np.array([(o["lo"][2] + o["hi"][2]) / 2]))[0]
            if not (nlab and inside.mean() > 0.6 and o["span"] < 60.0 and o["lo"][1] > np.nan_to_num(gl) + 1.0):
                continue
        if o["class"] == "building" or (nlab and inside.mean() > 0.6):
            g = np.bincount(lab[i, j][inside], minlength=nlab + 1)[1:].argmax() + 1 if inside.any() else 0
            groups.setdefault(g, []).append(o)
            rem.append(o["tris"])
            o["removed"] = True
    # loose parts left floating next to removed buildings (roof slabs, chimneys, gutters)
    if nlab:
        near = ndimage.binary_dilation(grown, iterations=12)
        for o in objs:
            if o.get("removed") or o["class"] in ("structure", "vehicle") or not in_section(o) or o["span"] > 60.0:
                continue
            i, j = cells(o)
            if not len(i) or near[i, j].mean() < 0.5:
                continue
            gl = grid.ground_h(np.array([(o["lo"][0] + o["hi"][0]) / 2]), np.array([(o["lo"][2] + o["hi"][2]) / 2]))[0]
            if o["lo"][1] > np.nan_to_num(gl) + 1.5:
                g = np.bincount(lab[i, j][grown[i, j]], minlength=nlab + 1)[1:].argmax() + 1 if grown[i, j].any() else 0
                groups.setdefault(g, []).append(o)
                rem.append(o["tris"])
                o["removed"] = True
    # orphans: parts left floating over the footprint of anything removed (roof slabs of houses
    # whose walls went, gables, balconies), two passes
    for _ in range(2):
        rmask = np.zeros((grid.nz, grid.nx), bool)
        for o in objs:
            if o.get("removed"):
                i, j = cells(o)
                rmask[i, j] = True
        rmask = ndimage.binary_dilation(rmask, iterations=6)
        for o in objs:
            if o.get("removed") or o["class"] in ("structure", "vehicle") or not in_section(o) or o["span"] > 80.0:
                continue
            i, j = cells(o)
            if not len(i) or rmask[i, j].mean() < 0.25:
                continue
            gl = grid.ground_h(np.array([(o["lo"][0] + o["hi"][0]) / 2]), np.array([(o["lo"][2] + o["hi"][2]) / 2]))[0]
            if o["lo"][1] > np.nan_to_num(gl) + 2.0:
                groups.setdefault(0, []).append(o)
                rem.append(o["tris"])
                o["removed"] = True
    groups.pop(0, None) if 0 in groups and not any(o["class"] == "building" for o in groups[0]) else None
    for g, members in groups.items():
        pts = np.concatenate([o["pts"] for o in members])
        lo = pts.min(0)
        hi = pts.max(0)
        mu = (lo + hi) / 2
        cov = np.cov((pts - pts.mean(0)).T) if len(pts) > 2 else np.eye(2)
        _, v = np.linalg.eigh(cov)
        axis = v[:, 1]
        slots["building"].append({"x": float(mu[0]), "z": float(mu[1]),
                                  "radius": float(0.5 * math.hypot(*(hi - lo)) * 0.75),
                                  "height": float(max(o["height"] for o in members)),
                                  "yaw": float(math.atan2(axis[1], axis[0])),
                                  "d_edge": float(min(o["d_edge"] for o in members)),
                                  "parts": len(members)})
    for o in objs:
        if o.get("removed") or o["class"] not in replace or o["class"] == "building" or not in_section(o):
            continue
        if o["class"] == "sign" and o["d_edge"] < 4.0 and o["height"] < 6.0:
            continue        # road signs and chevrons stay (big billboards go)
        rem.append(o["tris"])
        pts = o["pts"]
        mu = pts.mean(0)
        if o["class"] == "plantlike":
            slots["tree"].append({"x": float(mu[0]), "z": float(mu[1]), "height": o["height"], "span": o["span"]})
        elif o["class"] == "sign":
            slots["sign"].append({"x": float(mu[0]), "z": float(mu[1]), "height": o["height"], "span": o["span"]})
        else:
            cov = np.cov((pts - mu).T) if len(pts) > 2 else np.eye(2)
            _, v = np.linalg.eigh(cov)
            axis = v[:, 1]
            proj = (pts - mu) @ axis
            slots["line"].append({"a": mu + axis * proj.min(), "b": mu + axis * proj.max(), "kind": o["class"],
                                  "height": o["height"], "d_edge": o["d_edge"]})
    ids = np.concatenate(rem) if rem else np.zeros(0, np.int64)
    return ids, slots
