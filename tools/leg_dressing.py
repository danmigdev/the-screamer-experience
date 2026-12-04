r"""Regional dressing of a route leg by the scenery kits of feat/regional-scenery.

Interface (that branch's tools/scenery_kits/__init__.py):
    from scenery_kits import Leg, SceneryItem, dress_leg, REGIONS, kits, apply
    kits.get(region).contradicts(SceneryItem(id, lo, hi, name, kind))   original scenery that
                                                                        contradicts the region
    apply.dress_scrm(scrm_in, scrm_out, region, seed, options)          Leg.from_scrm + dress_leg
                                                                        + apply_dressing
    options["landmarks"]: tags wanted on the leg; options["avoid_landmarks"]: tags never placed
    on it; options["max_landmarks"]: the leg's quota (round 3)
    allot_landmarks([(leg, region)], avoid, per_leg, seed)               tags per leg, none twice
Dressing: geometry, materials (atlas rows and HD paintings), ground retexture, removals,
landmarks (tags).

Here, for a leg with a "kit" (its region) in the route JSON:
1. before the export (remove_contradicting): the leg's scenery placements the kit contradicts
   (a palm in the taiga, a pagoda in the savanna) are left out, as the coast-to-coast route's
   "drop_scenery" does by name;
2. after it (dress, the post-export hook of route_builder.export_leg, after the fork and finish
   details): dress_leg on the exported leg (one centre line per fork arm, branch_leg) and
   apply.apply_dressing in place. Landmarks (route_allotment): the kits' allot_landmarks over
   all kit legs of the route gives every leg two tags of its own (three on legs of 2 km or
   more where the pool has tags left), none used twice on the route; a leg is dressed with
   landmarks=<its tags>, avoid_landmarks=<every other leg's tags and what its ancestors
   placed>, max_landmarks=<its count>. The placed tags go to <leg>_dressing.json next to the
   .scrm (route_rules reads them), the allotment to landmarks_allot.json.
The kits are merged into this branch (tools/scenery_kits, feat/regional-scenery 20f052f); the
environment variable WORLD_ROUTES_KITS can point at another copy (a folder holding scenery_kits).
Without an importable package both steps are stubs and the leg keeps its original scenery.
"""

import json
import os
import sys
import zlib

TOOLS = os.path.dirname(os.path.abspath(__file__))


def kits():
    """The scenery_kits package, or None."""
    extra = os.environ.get("WORLD_ROUTES_KITS")
    if extra and extra not in sys.path and os.path.isdir(extra):
        sys.path.insert(0, extra)
    try:
        import scenery_kits
    except ImportError:
        return None
    return scenery_kits if hasattr(scenery_kits, "dress_leg") else None


def leg_seed(route, lid):
    return zlib.crc32(("%s/%s" % (route.spec.get("name", ""), lid)).encode()) & 0x7FFFFFFF


def remove_contradicting(route, lid, b):
    """Drops the builder's scenery placements the leg's kit contradicts. Returns notes."""
    region = route.legs[lid].get("kit")
    mod = kits() if region else None
    if mod is None:
        return []
    try:
        from scenery_kits import kits as kit_registry
        kit = kit_registry.get(region)
        import numpy as np
        import vegetation3d
        keep, gone = [], []
        for k, (s, pose, host) in enumerate(b.scenery):
            v = b._vertices(s.obj)
            blocks = b.objects[s.obj].lods[0]
            if not len(v) or not blocks or s.raw[1] == 1:
                keep.append((s, pose, host))
                continue
            c, sn = np.cos(pose.th), np.sin(pose.th)
            x = pose.t[0] + v[:, 0] * c - v[:, 2] * sn
            z = pose.t[2] + v[:, 0] * sn + v[:, 2] * c
            y = pose.t[1] + v[:, 1]
            lo = np.array([x.min(), y.min(), z.min()]) / 256.0
            hi = np.array([x.max(), y.max(), z.max()]) / 256.0
            name = blocks[0].name.lower()
            kind = vegetation3d.classify(name) or ""
            item = mod.SceneryItem(k, lo, hi, name, kind)
            (gone if kit.contradicts(item) else keep).append((s, pose, host))
        b.scenery = keep
        b.dropped = list(b.dropped) + gone
        return ["kit %s: %d original placements contradict the region, left out" % (region, len(gone))]
    except Exception as e:  # noqa: BLE001 - the kits are another branch's work in progress
        return ["kit %s: removal pass failed (%s), original scenery kept" % (region, e)]


def ancestor_landmarks(route, lid, legs_dir):
    import route_autolayout
    out = []
    for a in route_autolayout.ancestors(lid):
        p = os.path.join(legs_dir, a + "_dressing.json")
        if os.path.exists(p):
            out += json.load(open(p)).get("landmarks", [])
    return sorted(set(out))


def branch_leg(scrm, lines_per_set=10):
    """The kits' Leg of an exported leg (Leg.from_scrm, the host's plants left to the kit) with one
    centre line and width per branch: a fork leg has two line sets (left arm, right arm, equal up
    to the decision point); from_scrm's single centre line is the mean of all lines, which runs
    down the gore between the arms, so the kit planted trees on the arms (Europe 3-3: a car
    stopped 20 m before the seam)."""
    import numpy as np
    from scenery_kits import terrain
    leg = terrain.Leg.from_scrm(scrm, ignore_plants=True)
    paths = [np.asarray(p[:, :3], np.float64) for p in leg.source.paths]
    if len(paths) < 2 * lines_per_set:
        return leg
    centres, widths = [], []
    for k in range(2):
        ls = paths[k * lines_per_set:(k + 1) * lines_per_set]
        c = np.mean(np.stack(ls), axis=0) if all(len(q) == len(ls[0]) for q in ls) else ls[0]
        centres.append(c)
        widths.append(terrain._lines_width(c, ls))
    out = terrain.Leg(centres, widths, leg.ground, leg.scenery, closed=False, name=leg.name, section=leg.section)
    # everything else from_scrm attaches (obstacles, source, road_keys, and since the kits' round
    # 2 the racing lines, the path and the host scan's track data)
    for attr, value in vars(leg).items():
        if attr not in vars(out) or attr in ("obstacles", "source"):
            setattr(out, attr, value)
    return out


LONG_LEG = 2000.0   # m: legs at least this long get a third landmark where the pool allows


def route_allotment(route, legs_dir=None):
    """{leg id: [tags]} for the route's kit legs (allot_landmarks, seeded by the route's name):
    two each, none twice on the route; then a third for legs of LONG_LEG metres or more, from
    what the pools have left. Cached on the route; written to <legs_dir>/landmarks_allot.json."""
    cached = getattr(route, "_landmark_allot", None)
    if cached is not None:
        return cached
    mod = kits()
    if mod is None or not hasattr(mod, "allot_landmarks"):
        route._landmark_allot = {}
        return route._landmark_allot
    legs = [(l["id"], l.get("kit")) for l in route.spec["legs"]]
    seed = zlib.crc32(route.spec.get("name", "").encode()) & 0x7FFFFFFF
    out = {k: list(v) for k, v in mod.allot_landmarks(legs, per_leg=2, seed=seed).items()}
    lengths = {}
    for lid, region in legs:   # pyramid order: parents are built before their children
        try:
            if lid not in route.built:
                route.build(lid)   # a partial build (--legs) still allots like a full one
            if region:
                lengths[lid] = route.leg_info(lid)["length"]
        except Exception:  # noqa: BLE001 - lengths only decide the third landmark
            pass
    long_legs = [(lid, region) for lid, region in legs if region and lengths.get(lid, 0.0) >= LONG_LEG]
    if long_legs:
        used = [t for v in out.values() for t in v]
        extra = mod.allot_landmarks(long_legs, avoid=used, per_leg=1, seed=seed + 1)
        for lid, tags in extra.items():
            out[lid] += tags
    route._landmark_allot = out
    if legs_dir:
        with open(os.path.join(legs_dir, "landmarks_allot.json"), "w", encoding="utf-8") as f:
            json.dump({"seed": seed, "long_leg_m": LONG_LEG,
                       "lengths": {k: round(v, 1) for k, v in lengths.items()}, "allotment": out}, f, indent=1)
    return out


def dress(route, lid, b, scrm):
    """Dresses an exported leg in place (post-export hook of route_builder.export_leg). Returns
    notes."""
    leg = route.legs[lid]
    region = leg.get("kit")
    if not region:
        return []
    mod = kits()
    if mod is None:
        return ["dressing: kit %s not available yet (stub, original scenery kept)" % region]
    legs_dir = os.path.dirname(os.path.abspath(scrm))
    allot = route_allotment(route, legs_dir)
    mine = list(allot.get(lid, []))
    others = {t for k, v in allot.items() if k != lid for t in v}
    avoid = sorted((others | set(ancestor_landmarks(route, lid, legs_dir))) - set(mine))
    try:
        from scenery_kits import apply
        options = {"landmarks": mine, "avoid_landmarks": avoid, "max_landmarks": max(2, len(mine)), "log": print}
        leg_obj = branch_leg(scrm)
        d = mod.dress_leg(leg_obj, region, leg_seed(route, lid), dict(options))
        rep = apply.apply_dressing(scrm, d, scrm, hd_in=None, log=print, scrm=leg_obj.source)
        hd_v1(scrm)
    except Exception as e:  # noqa: BLE001
        return ["dressing: kit %s failed (%s), leg left undressed" % (region, e)]
    clear = lines_clear(scrm, int((rep or {}).get("triangles_added", 0)))
    info = {"region": region, "seed": leg_seed(route, lid), "landmarks": list(getattr(d, "landmarks", [])),
            "allotted": mine, "on_lines": clear,
            "landmark_objects": [{"tag": o.get("tag"), "element": o.get("element"),
                                  "pos": [round(float(v), 1) for v in o.get("pos", (0, 0, 0))],
                                  "view_s": round(float(o["view_s"]), 1) if "view_s" in o else None}
                                 for o in getattr(d, "objects", []) if o.get("landmark")],
            "avoided": avoid, "summary": d.summary() if hasattr(d, "summary") else "",
            "report": {k: v for k, v in (rep or {}).items() if isinstance(v, (int, float, str))}}
    with open(os.path.join(legs_dir, lid + "_dressing.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    return ["dressing: kit %s, %d landmarks %s, %d of its triangles within 2.5 m of a racing line at car height" % (
        region, len(info["landmarks"]), info["landmarks"], clear)]


def lines_clear(scrm, added, reach=2.5, car_height=4.0):
    """Dressing triangles (the last `added` of the track part) within `reach` m of a racing line
    and between 0.5 m and `car_height` above it: things a car could hit (0 expected; power
    lines and branches overhead do not count)."""
    import numpy as np
    from scipy.spatial import cKDTree
    from scrm_io import load_scrm
    if added <= 0:
        return 0
    s = load_scrm(scrm)
    st, cnt = s.track_range()
    tri = s.indices[st:st + cnt].reshape(-1, 3)[-added:]
    P = s.vertices["pos"][tri].astype(np.float64)
    pts = np.concatenate([np.asarray(p[::2, :3], np.float64) for p in s.paths])
    tree = cKDTree(pts[:, [0, 2]])
    c = P.mean(axis=1)
    d, j = tree.query(c[:, [0, 2]])
    y = pts[j, 1]
    return int(((d < reach) & (P[:, :, 1].max(axis=1) > y + 0.5) & (P[:, :, 1].min(axis=1) < y + car_height)).sum())



def hd_v1(scrm):
    """Rewrites a leg's HD pack index (<leg>_hd.bin) as SCHD version 1: the course loader
    (src/CourseScene.cpp) reads version 1 only, and the version-2 info word the kits write is
    not used by the renderer (ScreamerScene skips it). Returns True when rewritten."""
    import struct
    path = os.path.splitext(scrm)[0] + "_hd.bin"
    if not os.path.exists(path):
        return False
    data = open(path, "rb").read()
    if data[:4] != b"SCHD":
        return False
    version, scale, w, h, count = struct.unpack_from("<5I", data, 4)
    if version != 2:
        return False
    recs = [struct.unpack_from("<7I", data, 24 + 28 * k)[:6] for k in range(count)]
    with open(path, "wb") as f:
        f.write(b"SCHD" + struct.pack("<5I", 1, scale, w, h, count))
        for r in recs:
            f.write(struct.pack("<6I", *r))
    return True


def trim_hd(scrm, keep, width=4096, log=print):
    """Rewrites a leg's HD pack with only its last `keep` records (the current dressing's
    paintings; the records before them were appended by earlier dressings of the leg and point
    at atlas rows of older exports), re-packed from the top; keep = 0 removes the pack.
    Returns (old size, new size)."""
    import numpy as np
    from PIL import Image
    import struct
    from scenery_kits import apply
    stem = os.path.splitext(scrm)[0] + "_hd"
    pack = apply.read_hd(stem)
    if pack is None:
        return None
    old = (pack["w"], pack["h"], len(pack["recs"]))
    if keep <= 0:
        for ext in (".bin", ".png"):
            os.remove(stem + ext)
        return old, None
    G = apply.HD_GUTTER
    recs = pack["recs"][-keep:]
    img = pack["img"]
    tiles = [img[r[3] - G:r[3] + r[5] + G, r[2] - G:r[2] + r[4] + G] for r in recs]
    pos, H = apply.pack_rows([(t.shape[1], t.shape[0]) for t in tiles], width)
    out = np.zeros((H, width, 4), np.uint8)
    new_recs = []
    for r, t, (x, y) in zip(recs, tiles, pos):
        out[y:y + t.shape[0], x:x + t.shape[1]] = t
        new_recs.append([r[0], r[1], x + G, y + G, r[4], r[5], r[6]])
    Image.fromarray(out, "RGBA").save(stem + ".png", compress_level=1)
    with open(stem + ".bin", "wb") as f:
        f.write(b"SCHD" + struct.pack("<5I", 1, pack["scale"], width, H, len(new_recs)))
        for r in new_recs:
            f.write(struct.pack("<6I", *r[:6]))
    return old, (width, H, len(new_recs))


def main(argv):
    """leg_dressing.py trim-hd ROUTE...: every leg's HD index as version 1 (hd_v1); HD packs of
    the Screamer 2 / Rally legs cut to the current dressing's paintings (packs of legs dressed
    before world_sources.provide_hd removed stale ones); undressed Screamer 2 / Rally legs lose a
    stale pack."""
    import route_builder as rb
    import world_sources
    if not argv or argv[0] != "trim-hd":
        print(main.__doc__)
        return 2
    for name in argv[1:]:
        spec = json.load(open(os.path.join(rb.ROUTE_DIR, name + ".json")))
        legs_dir = os.path.join(rb.ROOT, "work", *spec["out"].replace("\\", "/").split("/"), "legs")
        for l in spec["legs"]:
            scrm = os.path.join(legs_dir, l["id"] + ".scrm")
            if hd_v1(scrm):
                print("%s %s: HD index rewritten as version 1" % (name, l["id"]))
            if world_sources.game(l["library"]) == "S1":
                continue
            info = os.path.join(legs_dir, l["id"] + "_dressing.json")
            keep = json.load(open(info))["report"].get("materials", 0) if l.get("kit") and os.path.exists(info) else 0
            r = trim_hd(scrm, keep)
            if r:
                print("%s %s: %s -> %s" % (name, l["id"], r[0], r[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
