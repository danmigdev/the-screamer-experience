r"""Candidate layouts for one coast-to-coast leg: original sections (each forward or reversed,
in either order) joined by straights, built in the route's context and scored. Used to pick
the sections of a leg by its scenery (tools/cpu_view.py for the look) and check them against
the neighbours it is loaded with (parents, sibling, children).

    tools\.venv\Scripts\python tools\route_search.py 3-1 --library MAP2 --sections 12-59,156-176,60-77
        [--single] [--min 1500 --max 2800] [--start left|right|straight] [--top 12]

Shape rule (see the coast-to-coast plan): a left child starts straight or with a left bend,
a right child straight or right, a middle leg (child of two parents) straight. Every candidate
starts with a straight (two straight pieces are added when the first section does not) and
ends with six straights into its fork. Reported per candidate: length to the end of the left
arm, first bend, heading change, height change, cross-leg problems (road overlaps with the
fork's children, with its parents' other child), layout errors.
"""

import argparse
import copy
import itertools
import math
import sys

import numpy as np

import route_builder as rb
from track_builder import UNITS, LayoutError, _wrap


def first_bend(b, within=250.0):
    """'left', 'right' or 'straight': the first heading change over 8 degrees in the first
    `within` metres (a right turn decreases the angle)."""
    p = b.open_path(None, step=2.0 * UNITS)
    h = np.unwrap(np.arctan2(np.gradient(p["z"]), np.gradient(p["x"])))
    sel = p["s"] <= within * UNITS
    d = np.degrees(h[sel] - h[0])
    k = np.nonzero(np.abs(d) > 8.0)[0]
    if not len(k):
        return "straight"
    return "left" if d[k[0]] > 0 else "right"


def straight_run(b):
    """Metres from the start before the heading changes by 3 degrees."""
    p = b.open_path(None, step=2.0 * UNITS)
    h = np.unwrap(np.arctan2(np.gradient(p["z"]), np.gradient(p["x"])))
    k = np.nonzero(np.abs(np.degrees(h - h[0])) > 3.0)[0]
    return float(p["s"][k[0]] / UNITS) if len(k) else float(p["length"] / UNITS)


def role(lid):
    ps = [arm for _, arm in rb.parents(lid)]
    if not ps:
        return "first"
    if len(ps) == 2:
        return "straight"
    return "left" if ps[0] == "left" else "right"


def evaluate(route, lid, segments, library=None):
    leg = route.legs[lid]
    leg["segments"] = segments
    if library:
        leg["library"] = library
    route.built.pop(lid, None)
    route.notes.pop(lid, None)
    try:
        b = route.build(lid)
    except LayoutError as e:
        return {"error": str(e)}
    out = {"length": route.leg_info(lid)["length"], "bend": first_bend(b), "straight": straight_run(b)}
    p = b.open_path(None, step=4.0 * UNITS)
    h = np.unwrap(np.arctan2(np.gradient(p["z"]), np.gradient(p["x"])))
    out["turn"] = math.degrees(h[-1] - h[0])
    out["rise"] = float((p["y"][-1] - p["y"][0]) / UNITS)
    probs = []
    try:
        probs += route.check_overlaps(lid)
        for par, _ in rb.parents(lid):
            if par in route.built:
                probs += route.check_overlaps(par)
    except LayoutError as e:
        probs.append(str(e))
    out["problems"] = probs
    return out


def candidates(lib, sections, single, pieces_between=4):
    segs = []
    opts = []
    for a, b in sections:
        for rev in (False, True):
            opts.append({"section": [a, b], "reverse": rev} if rev else {"section": [a, b]})
    if single:
        combos = [(o,) for o in opts]
    else:
        combos = [(o,) for o in opts]
        for o1, o2 in itertools.permutations(opts, 2):
            if o1["section"] == o2["section"]:
                continue
            combos.append((o1, o2))
    for combo in combos:
        body = []
        for k, o in enumerate(combo):
            if k:
                body.append({"piece": "ax1sa", "count": pieces_between})
            body.append(dict(o))
        segs.append(body)
    return segs


def starts_straight(lib, seg):
    idx = list(range(seg["section"][0], seg["section"][1] + 1)) if seg["section"][0] <= seg["section"][1] else \
        list(range(seg["section"][0], len(lib.chain))) + list(range(0, seg["section"][1] + 1))
    if seg.get("reverse"):
        idx = idx[::-1]
    i, _ = lib.chain[idx[0]]
    p = lib.pieces[i.obj]
    return abs(p.turn_deg()) < 0.5 and abs(p.rise_m()) < 0.05 and abs(p.entry.tilt()) < 0.05 * UNITS


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("leg")
    ap.add_argument("--route", default="coast_to_coast")
    ap.add_argument("--library")
    ap.add_argument("--sections", required=True, help="a-b,c-d,...")
    ap.add_argument("--single", action="store_true", help="one section only")
    ap.add_argument("--min", type=float, default=1500.0)
    ap.add_argument("--max", type=float, default=2900.0)
    ap.add_argument("--start", choices=["left", "right", "straight", "any"])
    ap.add_argument("--lead", type=int, default=2, help="straights before a section that starts curved")
    ap.add_argument("--set", action="append", default=[], help="other legs' layouts first: ID=json file")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--extract", default=rb.os.path.join(rb.ROOT, "work", "extract"))
    a = ap.parse_args()
    route = rb.Route(a.route, a.extract)
    import json
    for s in a.set:
        lid, path = s.split("=", 1)
        spec = json.load(open(path))
        route.legs[lid].update(spec)
    lids = [l["id"] for l in route.spec["legs"]]
    lid = a.leg
    need = {lid}
    need.update(c for c in rb.children(lid) if route.has(c))
    for p, _ in rb.parents(lid):
        need.add(p)
        need.update(c for c in rb.children(p) if route.has(c))
    for l in lids:
        if l in need and l != lid:
            route.build(l)
    lib = route.lib(a.library or route.legs[lid]["library"])
    sections = [tuple(int(v) for v in s.split("-")) for s in a.sections.split(",")]
    want = a.start or role(lid)
    rows = []
    tail = [{"piece": "ax1sa", "count": 6}] if not route.leaf(lid) else [{"piece": "ax1sa", "count": 10}]
    for body in candidates(lib, sections, a.single):
        lead = [] if starts_straight(lib, body[0]) else [{"piece": "ax1sa", "count": a.lead}]
        segs = lead + body + tail
        r = evaluate(route, lid, copy.deepcopy(segs), a.library)
        desc = " + ".join(("%d..%d%s" % (s["section"][0], s["section"][1], " rev" if s.get("reverse") else "")) if "section" in s
                          else "%dx%s" % (s.get("count", 1), s["piece"]) for s in segs)
        if "error" in r:
            rows.append((9, 0, desc, "error: " + r["error"][:90]))
            continue
        ok_len = a.min <= r["length"] <= a.max
        ok_bend = want in ("any", "first") or r["bend"] == want or r["bend"] == "straight"
        if want == "straight":
            ok_bend = r["straight"] >= 60.0
        bad = (0 if ok_len else 1) + (0 if ok_bend else 1) + (2 if r["problems"] else 0)
        rows.append((bad, -r["length"], desc, "%6.0f m  bend %-8s straight %4.0f m  turn %+6.0f  rise %+5.1f m  %s" % (
            r["length"], r["bend"], r["straight"], r["turn"], r["rise"],
            "; ".join(r["problems"]) if r["problems"] else "no overlaps")))
    rows.sort(key=lambda t: (t[0], t[1]))
    print("%s (%s, wants %s start), %d candidates" % (lid, a.library or route.legs[lid]["library"], want, len(rows)))
    for bad, _, desc, txt in rows[:a.top]:
        print("%s %-60s %s" % ("OK " if bad == 0 else "-- ", desc, txt))
    return 0


if __name__ == "__main__":
    sys.exit(main())
