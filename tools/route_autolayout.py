r"""Automatic layouts for world-route legs: one original section per leg (forward or reversed),
chosen within hints, placed in the route's context and checked like a hand-made layout.

    python tools\route_autolayout.py ROUTE [--legs 2-1,2-2] [--write] [--tries 40]

A leg of the route JSON with an "auto" block gets its "segments" from here:
    "auto": {"length": [1500, 2300],       section length (m) wanted
             "within": [[40, 200]],        chain ranges the section must lie in (default: all)
             "avoid": [[0, 12]],           chain ranges it must not touch (default: the original
                                           start area, 12 pieces each side of chain index 0)
             "reverse": "any",             "no" / "yes": direction of the section
             "lead": 2, "tail": 6,         straights before / after (a destination: tail 10)
             "seed": 3}                    other candidates first (default from the leg id)
Candidates (every 2nd chain piece as a start, three lengths each) are sorted by how far the
section swings towards its sibling and by the shape rule (a left child starts straight or bending
left, a right child straight or right, a leg with two parents straight), and rejected when they
reuse a chain piece or a landmark model of a leg on a common run with the same library, cut at a
gap of the chain over 1 m (its corner tile would be lost), fail to build (overlapping roads, a
fork over the road) or overlap the parent's fork, the sibling or the leg's placed children.
Legs are placed in pyramid order (1-1, 2-1, 2-2, ...); a leg without a layout sends the search
back to its parent, or to the ancestor sharing its library when only that library's room or
landmarks are the problem (limited backtracking).
--write stores the segments (and keeps the "auto" block) in the route JSON.
"""

import argparse
import copy
import json
import math
import os
import random
import sys
import time

import numpy as np

import route_builder as rb
from route_search import first_bend, role, straight_run
from track_builder import UNITS, LayoutError, Pose


def ancestors(lid):
    k, i = rb.leg_key(lid)
    out = []
    for k2 in range(1, k):
        for i2 in range(max(1, i - (k - k2)), min(i, k2) + 1):
            out.append("%d-%d" % (k2, i2))
    return out


def piece_lengths(lib):
    out = []
    for i, r in lib.chain:
        e, x = (Pose.of(i).port(q) for q in lib.pieces[i.obj].ports(r))
        out.append(math.dist(e.mid(), x.mid()) / UNITS)
    return np.array(out)


def in_ranges(k, ranges, n):
    for a, b in ranges:
        if (a <= b and a <= k <= b) or (a > b and (k >= a or k <= b)):
            return True
    return False


def windows(lib, auto, used, rng):
    n = len(lib.chain)
    L = piece_lengths(lib)
    lo, hi = auto.get("length", [1500.0, 2300.0])
    within = auto.get("within")
    avoid = auto.get("avoid", [[n - 12, 12]])
    gap_ends = set()
    for a, b, d in getattr(lib, "gaps", []):
        if d > 1.0:      # a corner / junction tile there (smaller gaps are misaligned joints)
            gap_ends.update((a, b))
    out = []
    seen = set()
    for a in range(0, n, 2):
        for frac in (0.15, 0.5, 0.85):
            target = lo + (hi - lo) * min(1.0, max(0.0, frac + rng.uniform(-0.1, 0.1)))
            s, m = 0.0, 0
            while s < target and m < n - 1:
                s += L[(a + m) % n]
                m += 1
            if s < lo:
                continue
            idx = [(a + j) % n for j in range(m)]
            if (idx[0], idx[-1]) in seen:
                continue
            seen.add((idx[0], idx[-1]))
            if within and not all(in_ranges(k, within, n) for k in idx):
                continue
            if any(in_ranges(k, avoid, n) for k in idx):
                continue
            if used & set(idx):
                continue
            if idx[0] in gap_ends or idx[-1] in gap_ends:
                continue
            for rev in ((False, True) if auto.get("reverse", "any") == "any" else ((auto["reverse"] == "yes"),)):
                out.append((idx[0], idx[-1], rev, s))
    rng.shuffle(out)
    return out


def segments_for(route, lid, cand):
    leg = route.legs[lid]
    auto = leg["auto"]
    a, b, rev, _s = cand[:4]
    sec = {"section": [a, b]}
    if rev:
        sec["reverse"] = True
    lead = int(cand[4]) if len(cand) > 4 else int(auto.get("lead", 2))
    tail = int(auto.get("tail", 6 if not route.leaf(lid) else 10))
    segs = []
    if lead:
        segs.append({"straight": lead})
    segs.append(sec)
    segs.append({"straight": tail})
    return segs


def chain_bend(lib, cand, within=200.0):
    """First heading change over 8 degrees within `within` metres of a section, from the
    chain's ports (no build): "left", "right" or "straight"."""
    a, b, rev, _s = cand
    n = len(lib.chain)
    idx = [(a + j) % n for j in range((b - a) % n + 1)]
    if rev:
        idx = idx[::-1]
    h0, s = None, 0.0
    for k in idx:
        i, r = lib.chain[k]
        e, x = (Pose.of(i).port(q) for q in lib.pieces[i.obj].ports(r != rev))
        if h0 is None:
            h0 = e.heading()
        d = math.degrees(math.remainder(x.heading() - h0, 2 * math.pi))
        if abs(d) > 8.0:
            return "left" if d > 0 else "right"
        s += math.dist(e.mid(), x.mid()) / UNITS
        if s > within:
            break
    return "straight"


def chain_drift(lib, cand):
    """(most left, most right) sideways offset (m) of a section's road, in the frame of its
    entry (at the origin, heading +z; right = +x... as Pose: right of the heading): how far it
    swings towards either sibling. From the chain's port mid points, no build."""
    a, b, rev, _s = cand[:4]
    n = len(lib.chain)
    idx = [(a + j) % n for j in range((b - a) % n + 1)]
    if rev:
        idx = idx[::-1]
    i0, r0 = lib.chain[idx[0]]
    e0 = Pose.of(i0).port(lib.pieces[i0.obj].ports(r0 != rev)[0])
    h = e0.heading()
    m = e0.mid()
    rx, rz = math.sin(h), -math.cos(h)          # right of the heading (left-handed, as Port)
    lo = hi = 0.0
    for k in idx:
        i, r = lib.chain[k]
        x = Pose.of(i).port(lib.pieces[i.obj].ports(r != rev)[1]).mid()
        side = ((x[0] - m[0]) * rx + (x[2] - m[2]) * rz) / UNITS
        lo, hi = min(lo, side), max(hi, side)
    return lo, hi


def drift_penalty(lib, cand, want):
    lo, hi = chain_drift(lib, cand)
    if want == "left":
        return hi            # towards the right sibling
    if want == "right":
        return -lo
    if want == "straight":
        return max(hi, -lo)
    return 0.0


def try_leg(route, lid, segs, strict_shape=False):
    leg = route.legs[lid]
    leg["segments"] = segs
    route.built.pop(lid, None)
    route.notes.pop(lid, None)
    try:
        b = route.build(lid)
    except LayoutError as e:
        return "layout: %s" % str(e)[:80]
    want = role(lid)
    # The shape rule (a left child first bends left or runs straight, ...) only keeps a leg off
    # its sibling; the overlaps are checked below, so it is a preference (candidates are sorted
    # by it) unless strict_shape.
    if strict_shape and want in ("left", "right"):
        bend = first_bend(b)
        if bend not in (want, "straight"):
            return "first bend %s (wants %s)" % (bend, want)
    elif strict_shape and want == "straight" and straight_run(b) < 60.0:
        return "straight for %.0f m only" % straight_run(b)
    # No landmark model of an ancestor again (route_rules: the same big original model twice in
    # one run), nor of a descendant placed already.
    import route_rules
    mine = route_rules.auto_landmarks(route, lid)
    if mine:
        k, i = rb.leg_key(lid)
        relatives = set(ancestors(lid)) | {d for d in route.built if d != lid and lid in ancestors(d)}
        for a in relatives:
            if a in route.built and route.legs[a]["library"] == leg["library"]:
                shared = mine & route_rules.auto_landmarks(route, a)
                if shared:
                    return "landmark: %s also in %s" % (sorted(shared)[0], a)
    probs = []
    for p, _ in rb.parents(lid):
        if p in route.built:
            probs += route.check_overlaps(p)
    probs += route.check_overlaps(lid)     # with its children, when they are placed already
    if probs:
        return "; ".join(probs)[:120]
    return None


def used_pieces(route, lid):
    """Chain pieces of the same library used by the leg's ancestors."""
    import route_rules
    lib = route.legs[lid]["library"]
    out = set()
    for a in ancestors(lid):
        if a in route.legs and route.legs[a]["library"] == lib and route.legs[a].get("segments"):
            out |= {k for _lib, k in route_rules.section_pieces(route, a)}
    return out


def candidates(route, lid):
    """Candidate sections of a leg, those whose first bend suits its role first."""
    leg = route.legs[lid]
    auto = leg["auto"]
    lib = route.lib(leg["library"])
    rng = random.Random(auto.get("seed", sum(ord(c) * (k + 1) for k, c in enumerate(lid + leg["library"]))))
    if role(lid) == "straight":
        auto = dict(auto)
        auto.setdefault("lead", 4)
        leg["auto"] = auto
    cands = windows(lib, auto, used_pieces(route, lid), rng)
    want = role(lid)
    good = ("left", "straight") if want == "left" else (("right", "straight") if want == "right" else
                                                         (("straight",) if want == "straight" else None))
    if good:
        # Least swing towards the sibling first (a left child staying left, a middle leg narrow),
        # then the first bend by the shape rule.
        cands.sort(key=lambda c: max(0.0, drift_penalty(lib, c, want)) + (0.0 if chain_bend(lib, c) in good else 120.0))
    if "lead" not in leg["auto"] and want != "first":
        # Every other candidate with a longer lead-in: the section starts further out along the
        # arm, away from the sibling.
        base = int(auto.get("lead", 2))
        cands = [c + (base if k % 2 == 0 else base + 5,) for k, c in enumerate(cands)]
    return cands


def clear_leg(route, lid):
    route.legs[lid]["segments"] = None
    route.built.pop(lid, None)
    route.notes.pop(lid, None)


def solve(route, order, tries=40, backtracks=8, budget=1500.0, log=print):
    """Lays out the legs in order; a leg without a layout sends the search back to its latest
    parent laid out here (its next candidate, the legs after it again), at most `backtracks`
    times per leg and within `budget` seconds. Returns the legs left without a layout."""
    t_start = time.time()
    state = {}             # lid -> [candidates, next position]
    back_count = {}
    failed = []
    j = 0
    while j < len(order):
        lid = order[j]
        leg = route.legs[lid]
        if lid not in state:
            state[lid] = [candidates(route, lid), 0]
        cands, pos = state[lid]
        t0 = time.time()
        reasons = {}
        ok = False
        while pos < min(len(cands), tries):
            cand = cands[pos]
            pos += 1
            why = try_leg(route, lid, segments_for(route, lid, cand))
            if why is None:
                ok = True
                log("%s %-22s %-8s section %d..%d%s (%.0f m): OK, candidate %d [%.0f s]" % (
                    lid, leg["name"], leg["library"], cand[0], cand[1], " reversed" if cand[2] else "", cand[3],
                    pos, time.time() - t0))
                break
            reasons[why.split(":")[0]] = reasons.get(why.split(":")[0], 0) + 1
        state[lid][1] = pos
        if ok:
            j += 1
            continue
        log("%s %-22s %-8s: no layout in %d candidates (%s) [%.0f s]" % (
            lid, leg["name"], leg["library"], pos, ", ".join("%s %d" % kv for kv in reasons.items()), time.time() - t0))
        clear_leg(route, lid)
        mine = [order.index(p) for p, _ in rb.parents(lid) if p in order[:j]]
        if not cands or set(reasons) == {"landmark"}:
            # Nothing left of the library on this run, or only its landmarks clash: back to the
            # ancestor that uses it.
            same = [order.index(a) for a in ancestors(lid) if a in order[:j] and
                    route.legs[a]["library"] == leg["library"]]
            mine = same or mine
        if not mine or back_count.get(lid, 0) >= backtracks or time.time() - t_start > budget:
            failed.append(lid)
            del state[lid]
            j += 1
            continue
        back_count[lid] = back_count.get(lid, 0) + 1
        jb = max(mine)
        log("  back to %s (%d of %d)" % (order[jb], back_count[lid], backtracks))
        for jj in range(jb, j + 1):
            clear_leg(route, order[jj])
            if jj > jb:
                state.pop(order[jj], None)
        j = jb
    return failed


def layout_leg(route, lid, tries=40, log=print):
    return None if solve(route, [lid], tries, 0, log=log) else route.legs[lid]["segments"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("route")
    ap.add_argument("--legs", help="only these legs (the others keep their segments)")
    ap.add_argument("--tries", type=int, default=40)
    ap.add_argument("--backtracks", type=int, default=8)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--extract", default=os.path.join(rb.ROOT, "work", "extract"))
    a = ap.parse_args()
    route = rb.Route(a.route, a.extract)
    order = [l["id"] for l in route.spec["legs"]]
    want = set(a.legs.split(",")) if a.legs else {l for l in order if "auto" in route.legs[l]}
    failed = []
    # The legs kept first (so a leg laid out sees its children too), then the others in order.
    for lid in order:
        leg = route.legs[lid]
        if not (lid in want and "auto" in leg) and leg.get("segments"):
            try:
                route.build(lid)
            except LayoutError as e:
                print("%s: %s" % (lid, e))
                failed.append(lid)
    failed += solve(route, [l for l in order if l in want and "auto" in route.legs[l]], a.tries, a.backtracks)
    if a.write:
        spec = json.load(open(route.path))
        for l in spec["legs"]:
            if l["id"] in want and route.legs[l["id"]].get("segments"):
                l["segments"] = route.legs[l["id"]]["segments"]
        with open(route.path, "w", encoding="utf-8") as f:
            f.write(dump_route(spec))
        print("written %s" % route.path)
    print("autolayout: %s" % ("OK" if not failed else "no layout for " + ", ".join(failed)))
    return 1 if failed else 0


def dump_route(spec):
    """The route JSON with one leg per block and short segment lists on one line each."""
    head = {k: v for k, v in spec.items() if k != "legs"}
    lines = ["{"]
    for k, v in head.items():
        lines.append(" %s: %s," % (json.dumps(k), json.dumps(v)))
    lines.append(' "legs": [')
    for n, leg in enumerate(spec["legs"]):
        body = []
        for k, v in leg.items():
            if k == "segments" and v:
                body.append('   "segments": [\n    ' + ",\n    ".join(json.dumps(s) for s in v) + "\n   ]")
            else:
                body.append("   %s: %s" % (json.dumps(k), json.dumps(v)))
        lines.append("  {\n" + ",\n".join(body) + "\n  }" + ("," if n + 1 < len(spec["legs"]) else ""))
    lines.append(" ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
