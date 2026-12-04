r"""Rules against repetition for the world routes (route_builder.py lint ROUTE).

A run is one drive from leg 1-1 to a destination (5 legs, 16 runs). Checked:
- no original section piece (library, chain index) appears twice in a run;
- no landmark tag appears twice in a run (the leg's "landmarks": tags of its original sections'
  landmarks and of its scenery kit's, e.g. "pyramids", "minaret", "onion domes");
- consecutive legs (a fork leg and either child) differ in road source (library), in scenery kit
  (when both have one) and share no landmark tag;
- every leg names a region, and legs with a "kit" name one the kits know (when tools/scenery_kits
  exists and lists its regions).
Across the five routes (cross_route, `route_builder.py lint world`): no two legs of different
routes on mostly the same original section with the same scenery kit (or none on both): they would
look the same.
"""

import itertools

import route_builder as rb


def section_pieces(route, lid):
    """{(library, chain index)} of a leg's original sections."""
    leg = route.legs[lid]
    lib = route.lib(leg["library"])
    n = len(lib.chain)
    out = set()
    for seg in leg["segments"]:
        if "section" not in seg:
            continue
        a, b = seg["section"]
        idx = range(a, b + 1) if a <= b else itertools.chain(range(a, n), range(0, b + 1))
        out.update((leg["library"], k) for k in idx)
    return out


def runs(route):
    """Every path from 1-1 to a leg without children in the route."""
    out = []

    def walk(lid, path):
        path = path + [lid]
        kids = [c for c in rb.children(lid) if route.has(c)]
        if not kids:
            out.append(path)
            return
        for c in kids:
            walk(c, path)
    first = route.spec["legs"][0]["id"]
    walk(first, [])
    return out


def known_kits():
    try:
        import scenery_kits
    except ImportError:
        return None
    for name in ("REGIONS", "regions"):
        r = getattr(scenery_kits, name, None)
        if callable(r):
            r = r()
        if r:
            return set(r)
    return None


LANDMARK_SIZE = 20.0     # m: scenery models at least this big ...
LANDMARK_PLACEMENTS = 2  # ... and placed at most this often on their original track are landmarks


def auto_landmarks(route, lid):
    """Landmark tags of a built leg: "<library>:<model name>" of the big, rarely
    placed original models in its scenery (pyramids, temples, castles, bridges, towers...)."""
    from collections import Counter
    b = route.built.get(lid) or route.build(lid)
    lib = b.lib
    if not hasattr(lib, "_landmark_ok"):
        count = Counter(i.obj for i in lib.inst if i.raw[1] == 0)
        ok = {}
        for o, n in count.items():
            if n > LANDMARK_PLACEMENTS or o >= len(lib.objects) or not lib.objects[o].lods[0]:
                continue
            v = b._vertices(o)
            if len(v) and (v.max(axis=0) - v.min(axis=0)).max() / 256.0 >= LANDMARK_SIZE:
                ok[o] = lib.objects[o].lods[0][0].name.lower()
        lib._landmark_ok = ok
    return {"%s:%s" % (route.legs[lid]["library"], lib._landmark_ok[s.obj])
            for s, _pose, _host in b.scenery if s.obj in lib._landmark_ok}


def kit_landmarks(route, lid):
    """The scenery kit's landmark tags of an exported, dressed leg (<leg>_dressing.json)."""
    import json
    import os
    out = route.spec.get("out")
    if not out:
        return set()
    p = os.path.join(rb.ROOT, "work", *out.split("/"), "legs", lid + "_dressing.json")
    if not os.path.exists(p):
        return set()
    return {"kit:" + t for t in json.load(open(p)).get("landmarks", [])}


def lint(route):
    probs = []
    pieces = {lid: section_pieces(route, lid) for lid in route.legs}
    tags = {lid: set(route.legs[lid].get("landmarks", [])) | auto_landmarks(route, lid) | kit_landmarks(route, lid)
            for lid in route.legs}
    route.landmarks = tags
    kits = known_kits()
    for lid, leg in route.legs.items():
        if not leg.get("region"):
            probs.append("%s: no region" % lid)
        if kits is not None and leg.get("kit") and leg["kit"] not in kits:
            probs.append("%s: kit %s is not one of the scenery kits' regions" % (lid, leg["kit"]))
        for c in rb.children(lid):
            if not route.has(c):
                continue
            other = route.legs[c]
            if other["library"] == leg["library"]:
                probs.append("%s -> %s: same road source %s" % (lid, c, leg["library"]))
            if leg.get("kit") and other.get("kit") and leg["kit"] == other["kit"]:
                probs.append("%s -> %s: same scenery kit %s" % (lid, c, leg["kit"]))
            if tags[lid] & tags[c]:
                probs.append("%s -> %s: landmarks %s on both" % (lid, c, ", ".join(sorted(tags[lid] & tags[c]))))
    for path in runs(route):
        seen, seen_tags = {}, {}
        for lid in path:
            for p in pieces[lid]:
                if p in seen and seen[p] != lid:
                    probs.append("run %s: %s chain piece %d in %s and %s" % (" > ".join(path), p[0], p[1], seen[p], lid))
                    break
                seen[p] = lid
            for t in tags[lid]:
                if t in seen_tags and seen_tags[t] != lid:
                    probs.append("run %s: landmark %s in %s and %s" % (" > ".join(path), t, seen_tags[t], lid))
                seen_tags[t] = lid
    return sorted(set(probs))


def cross_route(routes, share=0.5):
    """Legs of different routes that would look the same: the same library, chain pieces
    overlapping by more than `share` of the shorter section, and the same scenery kit (or none
    on both). Returns problems."""
    legs = []
    for route in routes:
        for lid, leg in route.legs.items():
            legs.append((route.spec["name"], lid, leg["library"], leg.get("kit"), section_pieces(route, lid)))
    probs = []
    for a in range(len(legs)):
        for b in range(a + 1, len(legs)):
            ra_, la, liba, ka, pa = legs[a]
            rb_, lb, libb, kb, pb = legs[b]
            if ra_ == rb_ or liba != libb or ka != kb or not pa or not pb:
                continue
            if len(pa & pb) > share * min(len(pa), len(pb)):
                probs.append("%s %s and %s %s: %s, %d common chain pieces, kit %s" % (
                    ra_, la, rb_, lb, liba, len(pa & pb), ka or "none"))
    return probs
