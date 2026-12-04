r"""Coast-to-coast route: a pyramid of point-to-point legs with forks, built from the original
road pieces (tools/track_builder.py, open layouts) and exported as one .scrm per leg, plus the
course file the engine reads (--course).

    tools\.venv\Scripts\python tools\route_builder.py plan  [route] [--legs 1-1,2-1] [--out DIR]
        place the legs, cross-leg checks, plan views (no export, fast)
    tools\.venv\Scripts\python tools\route_builder.py build [route] [--legs ...] [--out DIR] [--maps]
        export the legs (work\agent_coast\legs\<id>.scrm), write course.txt
    tools\.venv\Scripts\python tools\route_builder.py maps  [route] [--out DIR]
        top-down maps of the exported legs and of every fork with its two next legs
    tools\.venv\Scripts\python tools\route_builder.py course [route] [--out DIR]
        rewrite course.txt from the exported legs (no export)

Route JSON (tools/route_layouts/coast_to_coast.json):
    {"name": ..., "title": ...,
     "clock": {"speed": 38.0, "extra": 8.0},   time per leg = length / speed (+ extra on the
                                               first leg); every checkpoint adds the next leg's
     "fork": {...},                            defaults of every fork (see fork_piece.py)
     "drop_scenery": ["<pattern>", ...],       original objects left out on every leg (block
                                               name patterns; a leg may add its own)
     "legs": [{"id": "1-1", "name": ..., "region": ..., "library": "MAP5",
               "segments": [...],              as in track layouts (sections and pieces)
               "grid": {"start": 168},         first leg: start line, grid behind it
               "finish": {"text": ..., "before_end": 120},   last stage: the destination
               "map": [lon, lat]}, ...],       where the leg ends on the route map
     "start": {"name": ..., "map": [lon, lat]}}
Stage k has k legs "k-1".."k-k"; leg (k, i) forks into (k+1, i) (left) and (k+1, i+1)
(right). A leg whose children are not in the route yet ends at its fork (for testing).

Legs are placed at run time where the arm driven ends (route dependent), so the checks are
local: for every fork leg F with children A (left arm) and B (right arm), the roads of F, A
and B (A and B placed at the arms) must not overlap, and scenery of any of them standing on
another's road is dropped (in every context a leg appears in: as a child of each parent, next
to each sibling, before its own children).
Outputs are derived from the game data: keep them local (work\agent_coast).
"""

import argparse
import json
import math
import os
import sys
import time

import numpy as np

import track_builder as tb
from track_builder import UNITS, Builder, Library, LayoutError, Pose, points_in_polygon, _edge_distance, _rot

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
ROUTE_DIR = os.path.join(TOOLS, "route_layouts")
OUT = os.path.join(ROOT, "work", "agent_coast")


def leg_key(lid):
    k, i = lid.split("-")
    return int(k), int(i)


def children(lid):
    k, i = leg_key(lid)
    return "%d-%d" % (k + 1, i), "%d-%d" % (k + 1, i + 1)


def parents(lid):
    k, i = leg_key(lid)
    out = []
    if i - 1 >= 1:
        out.append(("%d-%d" % (k - 1, i - 1), "right"))
    if i <= k - 1:
        out.append(("%d-%d" % (k - 1, i), "left"))
    return out


class Route:
    def __init__(self, path, extract, only=None):
        self.path = path if os.path.isfile(path) else os.path.join(ROUTE_DIR, path + ".json")
        self.spec = json.load(open(self.path))
        self.extract = extract
        self.legs = {l["id"]: l for l in self.spec["legs"]}
        self.only = only
        self.libs = {}
        self.built = {}       # id -> Builder
        self.notes = {}

    def lib(self, name):
        """Piece library of a source: "MAPn" (Screamer 1, from self.extract), "S2:MAPn"
        (Screamer 2), "SR:n" (Screamer Rally); see tools/world_sources.py."""
        if name not in self.libs:
            import world_sources
            if world_sources.game(name) == "S1" and os.path.abspath(self.extract) == os.path.abspath(world_sources.S1_EXTRACT):
                lib = world_sources.load_library(name)
            elif world_sources.game(name) == "S1":
                lib = Library(self.extract, name)
                lib.source, lib.game, lib.straight = name, "S1", world_sources.default_straight(lib)
            else:
                lib = world_sources.load_library(name)
            self.libs[name] = lib
        return self.libs[name]

    def has(self, lid):
        return lid in self.legs

    def leaf(self, lid):
        a, b = children(lid)
        return not (self.has(a) and self.has(b))

    def segments(self, lid):
        """A leg's segments with the shorthands resolved: {"straight": n} = n of the library's
        default level straight (no scenery carried from its host on Screamer 2 / Rally, where a
        piece has one or few placements and would carry the same scenery every time), "piece":
        "STRAIGHT" the same piece by name. A Screamer 2 / Rally leg whose first section starts
        banked or cambered gets two straights before it (the seam on the arm end is level)."""
        leg = self.legs[lid]
        lib = self.lib(leg["library"])
        out = []
        # A leg not laid out yet (route_autolayout.py): its lead-in straights give its width.
        for seg in leg.get("segments") or [{"straight": 2}]:
            seg = dict(seg)
            if "straight" in seg:
                n = int(seg.pop("straight"))
                seg["piece"], seg["count"] = "STRAIGHT", n
            if seg.get("piece", "").upper() == "STRAIGHT":
                if not lib.straight:
                    raise LayoutError("%s: %s has no level straight piece" % (lid, leg["library"]))
                seg["piece"] = lib.straight
                if lib.game != "S1":
                    seg.setdefault("scenery", False)
            out.append(seg)
        if lib.game != "S1" and "section" in out[0] and lib.straight:
            # The seam on a straight: the section's own line meets its entry port at an angle.
            out.insert(0, {"piece": lib.straight, "count": 2, "scenery": False})
        return out

    def layout(self, lid):
        """Open layout spec of a leg (with its fork, if the route has its children)."""
        leg = self.legs[lid]
        spec = {"name": lid, "library": leg["library"], "open": True, "segments": self.segments(lid),
                "grid": dict(leg.get("grid", {})), "scenery": leg.get("scenery", "original"),
                "crossings": leg.get("crossings", False), "drop_scenery": list(self.spec.get("drop_scenery", [])) + list(leg.get("drop_scenery", []))}
        if not self.leaf(lid):
            a, b = children(lid)
            fork = dict(self.spec.get("fork", {}))
            fork.update(leg.get("fork", {}))
            fork["widths"] = [self.start_width(a), self.start_width(b)]
            fork["signs"] = [self.legs[a]["name"], self.legs[b]["name"]]
            lib = self.lib(leg["library"])
            if lib.game != "S1" and lib.straight and "piece" not in fork:
                fork["piece"] = lib.straight     # the levelled / flat straight (world_sources)
            spec["fork"] = fork
        return spec

    def start_width(self, lid):
        leg = self.legs[lid]
        lib = self.lib(leg["library"])
        first = self.segments(lid)[0]
        if "piece" in first:
            b = Builder({"segments": [first], "library": leg["library"]}, lib)
            p, rev = b._segment_pieces(first)
            return p.ports(rev)[0].width() / UNITS
        i, rev = lib.chain[first["section"][0] if not first.get("reverse") else first["section"][1]]
        rev = rev if not first.get("reverse") else not rev
        return lib.pieces[i.obj].ports(rev)[0].width() / UNITS

    def build(self, lid):
        if lid in self.built:
            return self.built[lid]
        leg = self.legs[lid]
        t0 = time.time()
        lib = self.lib(leg["library"])
        spec = self.layout(lid)
        # Sections must not span a sideways / backwards gap of the chain, unless the source has a
        # reference line of its own (Screamer 2, Rally: the line follows the original there).
        bad = getattr(lib, "bad_gaps", []) if getattr(lib, "ref", None) is None else []
        if bad:
            n = len(lib.chain)
            for seg in spec["segments"]:
                if "section" not in seg:
                    continue
                a, c = seg["section"]
                idx = list(range(a, c + 1)) if a <= c else list(range(a, n)) + list(range(0, c + 1))
                pairs = set(zip(idx, idx[1:]))
                for k0, k1, d in bad:
                    if (k0, k1) in pairs:
                        raise LayoutError("section %s spans the gap %d -> %d (%.1f m sideways or backwards)" %
                                          (seg["section"], k0, k1, d))
        b = Builder(spec, lib)
        b.build()
        b.leg = leg
        if not b.fork and leg.get("finish"):
            # Finish line: a port before_end metres before the end of the last piece.
            b.finish_s = self._finish_s(b, float(leg["finish"].get("before_end", 120.0)))
        self.built[lid] = b
        self.notes.setdefault(lid, []).extend(b.notes)
        print("%s %s (%s): %s [%.1f s]" % (lid, leg["name"], leg["library"], "; ".join(b.notes), time.time() - t0))
        return b

    FINISH_SIDE = 30.0   # m: the engine's finish test (src/Course.cpp): beyond the line, within this
    FINISH_MARGIN = 15.0  # m more for cars off the reference line

    @staticmethod
    def _finish_s(b, before_end):
        """s of the finish line, before_end metres before the end of the last piece. The engine
        takes a car as finished as soon as it is beyond the finish plane and within FINISH_SIDE
        m of the line's middle, wherever on the leg it is: a twisty leg that passes there
        earlier (Asia 5-1 and 5-5: right after their start) would finish at once. The first
        before_end (the wanted one, then nearer and further) whose plane no earlier part of the
        leg reaches wins."""
        p = b.open_path(None, step=1.0 * UNITS)
        x, z, s = p["x"] / UNITS, p["z"] / UNITS, p["s"] / UNITS
        length = p["length"] / UNITS
        reach = Route.FINISH_SIDE + Route.FINISH_MARGIN
        tries = [before_end] + [v for d in range(10, 200, 10) for v in (before_end - d, before_end + d)]
        for be in tries:
            if be < 40.0 or be > length - 300.0:
                continue
            fs = length - be
            k = int(np.argmin(np.abs(s - fs)))
            dx, dz = -p["nz"][k], p["nx"][k]          # forward = (-nz, nx)
            n = np.hypot(dx, dz)
            dx, dz = dx / n, dz / n
            early = s < fs - 20.0
            along = (x - x[k]) * dx + (z - z[k]) * dz
            side = (x - x[k]) * dz - (z - z[k]) * dx
            if not np.any(early & (along > -5.0) & (np.abs(side) < reach)):
                if be != before_end:
                    b.notes.append("finish %.0f m before the end (%.0f m: the leg passes the finish plane earlier)" %
                                   (be, before_end))
                return fs * UNITS
        b.notes.append("finish: no clear plane found, kept %.0f m before the end" % before_end)
        return max(0.0, (length - before_end) * UNITS)

    # Cross-leg geometry ------------------------------------------------------------------------

    @staticmethod
    def road_polys(b):
        """Road outlines of a leg in its own frame: [(xz array, y min, y max)]."""
        out = []
        for pl in b.placed:
            o = pl.outline()
            out.append((np.array([(p[0], p[2]) for p in o]), min(p[1] for p in o), max(p[1] for p in o)))
        return out + list(b.extra_polys)

    @staticmethod
    def moved(polys, pose):
        out = []
        for poly, y0, y1 in polys:
            x, z = _rot(poly[:, 0], poly[:, 1], pose.th)
            out.append((np.stack([x + pose.t[0], z + pose.t[2]], 1), y0 + pose.t[1], y1 + pose.t[1]))
        return out

    def contexts(self, lid):
        """Foreign roads around a leg, in its own frame: [(label, polys)] from its children
        (at its arms), and for each parent context the parent and the sibling."""
        b = self.built[lid]
        out = []
        if b.fork:
            for arm, c in zip(("left", "right"), children(lid)):
                if c in self.built:
                    out.append(("child %s" % c, self.moved(self.road_polys(self.built[c]), b.fork.child_pose(arm))))
        for p, arm in parents(lid):
            if p not in self.built or not self.built[p].fork:
                continue
            pb = self.built[p]
            mine = pb.fork.child_pose(arm)
            inv = mine.inverse()
            out.append(("parent %s" % p, self.moved(self.road_polys(pb), inv)))
            other = "left" if arm == "right" else "right"
            sib = children(p)[0 if other == "left" else 1]
            if sib in self.built:
                rel = pb.fork.child_pose(other).then(inv)
                out.append(("sibling %s (via %s)" % (sib, p), self.moved(self.road_polys(self.built[sib]), rel)))
        return out

    def check_overlaps(self, lid):
        """Roads of a fork leg and its two children (at the arms) must not overlap; the seams
        (child start on its arm end) are not counted. Returns problems."""
        b = self.built[lid]
        if not b.fork:
            return []
        a_id, b_id = children(lid)
        if a_id not in self.built and b_id not in self.built:
            return []
        F = self.road_polys(b)
        A = self.moved(self.road_polys(self.built[a_id]), b.fork.child_pose("left")) if a_id in self.built else None
        B = self.moved(self.road_polys(self.built[b_id]), b.fork.child_pose("right")) if b_id in self.built else None
        n_fork = len(b.extra_polys)
        probs = []
        for name, P, Q, skip in (("%s/%s" % (lid, a_id), F, A, "left"), ("%s/%s" % (lid, b_id), F, B, "right"),
                                 ("%s/%s" % (a_id, b_id), A, B, None)):
            if P is None or Q is None:
                continue     # a child not built yet (route_autolayout.py places legs one by one)
            hits = self._poly_overlaps(P, Q, skip, n_fork, len(F))
            if hits:
                probs.append("roads overlap: %s (%d pairs, e.g. %s)" % (name, len(hits), hits[0]))
        return probs

    @staticmethod
    def _poly_overlaps(P, Q, skip, n_fork, n_f):
        """Pairs (i, j) of overlapping outlines (sample points of one inside the other)."""
        hits = []
        boxes_q = [(q[:, 0].min(), q[:, 1].min(), q[:, 0].max(), q[:, 1].max()) for q, _, _ in Q]
        for i, (p, _, _) in enumerate(P):
            pb = (p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max())
            # Interior sample points of p (shrunk towards its centre, so touching edges do not count).
            c = p.mean(axis=0)
            pts = np.concatenate([c[None, :], c + (p - c) * 0.8, c + (p - c) * 0.4])
            for j, (q, _, _) in enumerate(Q):
                bq = boxes_q[j]
                if pb[2] < bq[0] or pb[0] > bq[2] or pb[3] < bq[1] or pb[1] > bq[3]:
                    continue
                if skip is not None and i >= n_f - n_fork and j < 3:
                    continue   # the arm's end tiles meet the child's first pieces
                qc = q.mean(axis=0)
                qpts = np.concatenate([qc[None, :], qc + (q - qc) * 0.8, qc + (q - qc) * 0.4])
                if points_in_polygon(pts[:, 0], pts[:, 1], [tuple(v) for v in q]).any() or \
                        points_in_polygon(qpts[:, 0], qpts[:, 1], [tuple(v) for v in p]).any():
                    hits.append((i, j))
        return hits

    @staticmethod
    def _points(b, items, pose, near, y_min, radius=60.0 * UNITS, spacing=0.75 * UNITS):
        """Points (units) on the surfaces of [(object, pose)] of builder b, moved by pose, every
        `spacing` (vertices alone miss the middle of a long beam): only triangles within radius
        of `near` (xz, after the move) reaching above y_min."""
        out = []
        for obj, p in items:
            t = b._placed_tris(obj, p)
            if not len(t):
                continue
            x, z = _rot(t[:, :, 0], t[:, :, 2], pose.th)
            t = np.stack([x + pose.t[0], t[:, :, 1] + pose.t[1], z + pose.t[2]], 2)
            keep = (np.hypot(t[:, :, 0] - near[0], t[:, :, 2] - near[1]).min(axis=1) < radius) & (t[:, :, 1].max(axis=1) > y_min)
            for tri in t[keep]:
                n = int(min(40, max(1, math.ceil(max(np.linalg.norm(tri[1] - tri[0]), np.linalg.norm(tri[2] - tri[0]),
                                                     np.linalg.norm(tri[2] - tri[1])) / spacing))))
                i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
                m = (i + j) <= n
                a, c = i[m] / n, j[m] / n
                out.append(tri[0] + a[:, None] * (tri[1] - tri[0]) + c[:, None] * (tri[2] - tri[0]))
        return out

    def seams(self, lid):
        """Seam marks of a fork leg's arms (fork_piece.add_seam_marks): {arm: (next leg's name,
        region, blocker points (N, 3) metres)}; the blockers are what stands near the arm end:
        the next leg's first pieces and scenery, and the leg's own scenery."""
        b = self.built[lid]
        if not b.fork:
            return {}
        out = {}
        for arm, c in zip(("left", "right"), children(lid)):
            if c not in self.built:
                continue
            cb = self.built[c]
            pose = b.fork.child_pose(arm)
            end = pose.t
            near, y_min = (end[0], end[2]), end[1] + 1.5 * UNITS
            pts = self._points(cb, [(pl.obj, pl.pose) for pl in cb.placed[:8]], pose, near, y_min)
            pts += self._points(cb, [(s.obj, sp) for s, sp, _ in cb.scenery], pose, near, y_min)
            pts += self._points(b, [(s.obj, sp) for s, sp, _ in b.scenery], Pose(), near, y_min)
            blockers = np.concatenate(pts) / UNITS if pts else None
            out[arm] = (self.legs[c]["name"], self.legs[c].get("region", ""), blockers)
        return out

    def drop_foreign_scenery(self, lid):
        """Drops scenery of a leg standing on a road of another leg loaded with it."""
        b = self.built[lid]
        ctx = self.contexts(lid)
        if not ctx:
            return []
        polys = [p for _, ps in ctx for p in ps]
        boxes = np.array([(p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()) for p, _, _ in polys])
        keep, gone = [], []
        for s, pose, host in b.scenery:
            v = b._vertices(s.obj)
            if not len(v):
                keep.append((s, pose, host))
                continue
            x, z = _rot(v[:, 0], v[:, 2], pose.th)
            x, z, y = x + pose.t[0], z + pose.t[2], v[:, 1] + pose.t[1]
            near = np.nonzero((boxes[:, 0] < x.max()) & (boxes[:, 2] > x.min()) &
                              (boxes[:, 1] < z.max()) & (boxes[:, 3] > z.min()))[0]
            hit = False
            for j in near:
                poly, y0, y1 = polys[j]
                sel = (y > y0 - 0.5 * UNITS) & (y < y1 + 4.5 * UNITS)
                if not sel.any():
                    continue
                px, pz = x[sel], z[sel]
                inside = points_in_polygon(px, pz, [tuple(q) for q in poly])
                if inside.any() and (_edge_distance(px[inside], pz[inside], poly) > Builder.INTRUSION_INSET).any():
                    hit = True
                    break
            (gone if hit else keep).append((s, pose, host))
        b.scenery = keep
        b.dropped = list(b.dropped) + gone
        note = "cross-leg: %d scenery placements dropped (%s)" % (len(gone), ", ".join(l for l, _ in ctx))
        self.notes.setdefault(lid, []).append(note)
        return note

    # Engine data -------------------------------------------------------------------------------

    def leg_info(self, lid):
        """Distances and poses the engine needs (leg frame, metres)."""
        b = self.built[lid]
        M = 1.0 / UNITS
        info = {"length": b.open_path(None if not b.fork else "left", step=2.0 * UNITS)["length"] * M}
        if b.fork:
            p = b.open_path("left", step=1.0 * UNITS)
            s_dec = p["fork_s"] + b.fork.decision_offset
            k = int(np.argmin(np.abs(p["s"] - s_dec)))
            info["decision"] = (p["x"][k] * M, p["z"][k] * M, -p["nz"][k], p["nx"][k])   # forward = (-nz, nx)
            f = b.fork.forward
            info["nose"] = (b.fork.nose[0] * M, b.fork.nose[2] * M, f[0], f[1])
            info["arms"] = {}
            for arm in ("left", "right"):
                pose = b.fork.child_pose(arm)
                info["arms"][arm] = pose
        if getattr(b, "finish_s", None) is not None:
            p = b.open_path(None, step=1.0 * UNITS)
            k = int(np.argmin(np.abs(p["s"] - b.finish_s)))
            info["finish"] = (p["x"][k] * M, p["z"][k] * M, -p["nz"][k], p["nx"][k])
            info["finish_port"] = self._port_at(b, p, k)
        return info

    @staticmethod
    def _port_at(b, p, k):
        from track_builder import Port
        x, y, z = p["x"][k], p["y"][k], p["z"][k]
        nx, nz = p["nx"][k], p["nz"][k]
        return Port((x + nx * p["lo"][k], y, z + nz * p["lo"][k]), (x + nx * p["hi"][k], y, z + nz * p["hi"][k]))


def pose_matrix(pose):
    """Row-vector 4x4 (DirectXMath convention) of a Pose, in metres: child-local -> leg."""
    c, s = math.cos(pose.th), math.sin(pose.th)
    t = [v / UNITS for v in pose.t]
    return [c, 0.0, s, 0.0, 0.0, 1.0, 0.0, 0.0, -s, 0.0, c, 0.0, t[0], t[1], t[2], 1.0]


# --------------------------------------------------------------------------------------------
# Plan views (no export)
# --------------------------------------------------------------------------------------------

def plan_view(route, lids, png, size=1600, title=""):
    """Road outlines of a group of legs in the first leg's frame (children at its arms),
    scenery kept (green) / dropped (red), centre lines, seams and the fork nose."""
    from PIL import Image, ImageDraw
    root = lids[0]
    b0 = route.built[root]
    frames = {root: Pose()}
    if b0.fork:
        for arm, c in zip(("left", "right"), children(root)):
            if c in route.built and c in lids:
                frames[c] = b0.fork.child_pose(arm)
    groups = []
    for lid, pose in frames.items():
        b = route.built[lid]
        groups.append((lid, b, pose, route.moved(route.road_polys(b), pose)))
    xs = np.concatenate([p[:, 0] for _, _, _, ps in groups for p, _, _ in ps])
    zs = np.concatenate([p[:, 1] for _, _, _, ps in groups for p, _, _ in ps])
    pad = 60 * UNITS
    x0, x1, z0, z1 = xs.min() - pad, xs.max() + pad, zs.min() - pad, zs.max() + pad
    sc = (size - 20) / max(x1 - x0, z1 - z0)
    img = Image.new("RGB", (int((x1 - x0) * sc) + 20, int((z1 - z0) * sc) + 20), (24, 28, 24))
    d = ImageDraw.Draw(img)

    def px(x, z):
        return 10 + (x - x0) * sc, 10 + (z1 - z) * sc
    colours = [(150, 150, 160), (120, 150, 200), (200, 150, 110)]
    for (lid, b, pose, polys), col in zip(groups, colours):
        for (s, sp, _), c in [(q, (60, 160, 60)) for q in b.scenery] + [(q, (220, 50, 50)) for q in b.dropped]:
            t = sp.then(pose).t
            q = px(t[0], t[2])
            d.ellipse((q[0] - 1.5, q[1] - 1.5, q[0] + 1.5, q[1] + 1.5), fill=c)
        for k, (poly, _, _) in enumerate(polys):
            fill = col if k < len(b.placed) else (230, 200, 90)
            d.polygon([px(*p) for p in poly], fill=fill, outline=(40, 40, 40))
    for lid, b, pose, polys in groups:
        arms = ["left", "right"] if b.fork else [None]
        for arm in arms:
            p = b.open_path(arm, step=8.0 * UNITS)
            pts = [pose.apply((x, 0.0, z)) for x, z in zip(p["x"], p["z"])]
            d.line([px(q[0], q[2]) for q in pts], fill=(255, 220, 0), width=1)
        st = pose.port(b.placed[0].entry)
        d.line([px(st.left[0], st.left[2]), px(st.right[0], st.right[2])], fill=(255, 255, 255), width=3)
        c = pose.apply(b.placed[len(b.placed) // 2].entry.mid())
        d.text(px(c[0], c[2]), lid, fill=(255, 255, 255))
        if b.fork:
            n = pose.apply(b.fork.nose)
            q = px(n[0], n[2])
            d.ellipse((q[0] - 4, q[1] - 4, q[0] + 4, q[1] + 4), outline=(255, 60, 60), width=2)
    label = title or " + ".join(lids)
    d.rectangle((0, 0, 8 + 6 * len(label), 16), fill=(0, 0, 0))
    d.text((4, 3), label, fill=(255, 255, 255))
    img.save(png)
    return png


# --------------------------------------------------------------------------------------------
# Export and course file
# --------------------------------------------------------------------------------------------

def export_leg(route, lid, out_dir, hd="link"):
    import fork_piece
    import track_variants
    import world_sources
    b = route.built[lid]
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, lid + ".scrm")
    info = route.leg_info(lid)

    def post(scrm):
        notes = []
        if b.fork:
            p = b.open_path(None, step=4.0 * UNITS)
            tail = p["s"] > p["length"] - 400 * UNITS
            centre = np.stack([p["x"][tail], p["z"][tail]], 1) / UNITS
            notes += fork_piece.add_fork_details(scrm, b.fork, centre, route.seams(lid))
        if "finish_port" in info:
            notes += fork_piece.add_finish(scrm, info["finish_port"], b.leg["finish"].get("text", b.leg["name"]))
        route.notes.setdefault(lid, []).extend(notes)
    b.post_export = post
    if b.leg.get("kit"):
        # Original scenery the leg's scenery kit contradicts is left out before the export.
        import leg_dressing
        route.notes.setdefault(lid, []).extend(leg_dressing.remove_contradicting(route, lid, b))
    if world_sources.game(b.lib.source) != "S1":
        _set_fill_avoid(route, lid, b)
        t0 = time.time()
        first = route.spec["legs"][0]["id"]
        world_sources.export_leg(b, path, cars=(lid == first))
        world_sources.provide_hd(b.lib, path, hd)
        print("%s: exported %s [%.0f s]" % (lid, path, time.time() - t0))
        _dress(route, lid, b, path)
        return path
    _set_fill_avoid(route, lid, b)
    t0 = time.time()
    tb.export(b, route.extract, path)
    if hd == "copy" or route.spec.get("hd") == "copy":
        world_sources.provide_hd(b.lib, path, "copy")
    else:
        args = argparse.Namespace(hd=hd, base_dir=os.path.join(ROOT, "work"))
        track_variants.provide_hd(b.lib.track, path, args)
    print("%s: exported %s [%.0f s]" % (lid, path, time.time() - t0))
    _dress(route, lid, b, path)
    return path


def _dress(route, lid, b, path):
    """The leg's scenery kit (tools/leg_dressing.py), after the fork / finish details and the
    HD pack (the dressing appends its paintings to the leg's pack)."""
    if not b.leg.get("kit"):
        return
    import leg_dressing
    t0 = time.time()
    notes = leg_dressing.dress(route, lid, b, path)
    route.notes.setdefault(lid, []).extend(notes)
    print("%s: %s [%.0f s]" % (lid, "; ".join(notes), time.time() - t0))


def _set_fill_avoid(route, lid, b):
    """The roads drawn with this leg (children at its arms, parents and siblings, in its frame):
    its ground fill stops short of the halfway line to them (track_builder.leg_fill_clip)."""
    pts = []
    for _label, polys in route.contexts(lid):
        for poly, _y0, _y1 in polys:
            q = np.asarray(poly, float) / UNITS
            for a, c in zip(q, np.roll(q, -1, 0)):
                n = max(1, int(np.ceil(np.linalg.norm(c - a) / 4.0)))
                pts.extend(a + (c - a) * (k / n) for k in range(n))
    b.fill_avoid = np.array(pts) if pts else None


def line_time(p, top=60.0, grip=20.0, v0=0.0, dt=1.0 / 30.0):
    """Seconds the engine's kinematic AI (ScreamerScene::Step without traffic: top speed, grip,
    the look-ahead of four curvature samples, banking, accel 12 * (1 - v / 1.05 top) + 0.5,
    braking 22 m/s2) needs along a racing line [(x, y, z, bank)] in metres from speed v0."""
    p = np.asarray(p, np.float64)
    xz = p[:, [0, 2]]
    d = np.hypot(*np.diff(xz, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(d)])
    L = float(s[-1])
    f = np.gradient(xz, axis=0)
    f /= np.linalg.norm(f, axis=1, keepdims=True) + 1e-12

    def fwd(q):
        q = min(max(q, 0.0), L)
        return np.interp(q, s, f[:, 0]), np.interp(q, s, f[:, 1])

    def kap(q):
        a, b = fwd(q - 5.0), fwd(q + 5.0)
        return math.atan2(a[1] * b[0] - a[0] * b[1], a[0] * b[0] + a[1] * b[1]) / 10.0
    v, x, t = v0, 0.0, 0.0
    while x < L and t < 3000.0:
        vt = top
        look = 0.6 + v / 40.0
        for ah in (6.0, 18.0, 32.0, 50.0):
            sa = x + ah * look
            k = kap(sa)
            if abs(k) < 1e-4:
                continue
            b = float(np.interp(min(max(sa, 0.0), L), s, p[:, 3]))
            avail = grip + 9.81 * math.sin(b) * (1.0 if k > 0 else -1.0)
            vt = min(vt, math.sqrt(max(avail, 0.25 * grip) / (abs(k) * math.cos(b))))
        acc = 12.0 * (1.0 - v / (top * 1.05)) + 0.5
        dv = vt - v
        a = min(acc, dv / dt) if dv > 0 else max(-22.0, dv / dt)
        v = max(0.0, v + a * dt)
        x += v * dt
        t += dt
    return t


def clock_times(route, infos, legs_dir=None):
    """Seconds per leg: its length at the clock's reference speed (+ extra on the first), or
    with "clock": {"model": "line", "factor": f} the time the AI's speed model needs on the leg's
    racing line 0 (line_time, from the exported .scrm) times f: the roads of Screamer 2 and
    Rally are narrower and twistier than Screamer 1's (the AI averages 30..40 m/s there, 45 on
    Screamer 1's), so one reference speed would be unfair on some legs."""
    ck = route.spec.get("clock", {})
    v = float(ck.get("speed", 42.0))
    first = route.spec["legs"][0]["id"]
    out = {}
    for lid, info in infos.items():
        extra = float(ck.get("extra", 10.0)) if lid == first else 0.0
        if ck.get("model") == "line" and legs_dir:
            from scrm_io import load_scrm
            p = load_scrm(os.path.join(legs_dir, lid + ".scrm")).paths[0]
            t = line_time(p, v0=0.0 if lid == first else 40.0)
            out[lid] = t * float(ck.get("factor", 1.1)) + extra
        else:
            out[lid] = info["length"] / v + extra
    return out


def write_course(route, out_dir, lids):
    """course.txt for the engine (see src/Course.h): legs, arms, transforms, distances."""
    infos = {lid: route.leg_info(lid) for lid in lids}
    times = clock_times(route, infos, out_dir)
    index = {lid: k for k, lid in enumerate(lids)}
    import world_sources
    lines = ["# %s course for OpenScreamer RTX (tools/route_builder.py); leg frames in metres" %
             route.spec.get("title", "Coast to Coast"),
             "course 1 %s" % route.spec.get("title", "Coast to Coast")]
    st = route.spec.get("start", {})
    lines.append("start %.6f %.6f %s" % (st.get("map", [0, 0])[0], st.get("map", [0, 0])[1], st.get("name", "Start")))
    for lid in lids:
        leg = route.legs[lid]
        b = route.built[lid]
        info = infos[lid]
        k, i = leg_key(lid)
        mp = leg.get("map", [0, 0])
        lines.append("leg %d %s %d %d %s %s %.3f %.3f %d %.6f %.6f" % (
            index[lid], lid, k, i, world_sources.short(leg["library"]), lid + ".scrm", info["length"], times[lid],
            2 if b.fork else 1, mp[0], mp[1]))
        lines.append("  name %s" % leg["name"])
        lines.append("  region %s" % leg.get("region", ""))
        if "grid" in leg and leg["grid"].get("start") is not None:
            lines.append("  grid %.3f" % float(leg["grid"]["start"]))
        if b.fork:
            lines.append("  decision %.4f %.4f %.6f %.6f" % info["decision"])
            lines.append("  nose %.4f %.4f %.6f %.6f" % info["nose"])
            for arm, c in zip(("left", "right"), children(lid)):
                m = pose_matrix(info["arms"][arm])
                lines.append("  arm %s %d %s" % (arm, index.get(c, -1), " ".join("%.6f" % v for v in m)))
        if "finish" in info:
            lines.append("  finish %.4f %.4f %.6f %.6f" % info["finish"])
        lines.append("end")
    path = os.path.join(out_dir, "course.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    summary = {lid: {"name": route.legs[lid]["name"], "region": route.legs[lid].get("region"),
                     "library": route.legs[lid]["library"], "source": world_sources.label(route.legs[lid]["library"]),
                     "kit": route.legs[lid].get("kit"), "landmarks": route.legs[lid].get("landmarks", []),
                     "length_m": round(infos[lid]["length"], 1),
                     "time_s": round(times[lid], 1), "notes": route.notes.get(lid, [])} for lid in lids}
    json.dump(summary, open(os.path.join(out_dir, "route_summary.json"), "w"), indent=1)
    print("%s: %d legs" % (path, len(lids)))
    return path


# --------------------------------------------------------------------------------------------
# Maps of exported legs
# --------------------------------------------------------------------------------------------

def group_map(route, lid, out_dir, size=1800):
    """Top-down map of a fork leg and its two children placed at the arms (exported .scrm
    triangles coloured from their atlases), seams marked."""
    from PIL import Image, ImageDraw
    from scrm_io import load_scrm
    import track_map
    b = route.built[lid]
    members = [(lid, np.eye(4))]
    for arm, c in zip(("left", "right"), children(lid)):
        if c in route.built and os.path.exists(os.path.join(out_dir, c + ".scrm")):
            members.append((c, np.array(pose_matrix(b.fork.child_pose(arm))).reshape(4, 4)))
    layers = []
    for name, m in members:
        s = load_scrm(os.path.join(out_dir, name + ".scrm"))
        start, count = s.track_range()
        tri = s.indices[start:start + count].reshape(-1, 3)
        pos = s.vertices["pos"][tri].astype(np.float64)
        e1, e2 = pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0]
        nrm = np.cross(e1, e2)
        up = nrm[:, 1] / (np.linalg.norm(nrm, axis=1) + 1e-12)
        pattern = s.vertices["pattern"][tri[:, 0]] & 0xFF
        keep = (up > 0.25) & (pattern != 6)
        tri, pos = tri[keep], pos[keep]
        cols = track_map.triangle_colours(s, tri)
        hp = np.concatenate([pos, np.ones(pos.shape[:2] + (1,))], 2) @ m
        paths = [np.concatenate([p[:, :3], np.ones((len(p), 1))], 1) @ m for p in s.paths]
        layers.append((name, hp[:, :, :3], cols, paths))
    allp = np.concatenate([l[1].reshape(-1, 3) for l in layers])
    x0, x1 = allp[:, 0].min() - 20, allp[:, 0].max() + 20
    z0, z1 = allp[:, 2].min() - 20, allp[:, 2].max() + 20
    sc = (size - 40) / max(x1 - x0, z1 - z0)
    img = Image.new("RGB", (int((x1 - x0) * sc) + 40, int((z1 - z0) * sc) + 40), (24, 28, 24))
    d = ImageDraw.Draw(img)

    def px(x, z):
        return 20 + (x - x0) * sc, 20 + (z1 - z) * sc
    tris = np.concatenate([l[1] for l in layers])
    cols = np.concatenate([l[2] for l in layers])
    order = np.argsort(tris[:, :, 1].max(axis=1))
    sx, sy = 20 + (tris[:, :, 0] - x0) * sc, 20 + (z1 - tris[:, :, 2]) * sc
    for k in order:
        d.polygon([(sx[k, 0], sy[k, 0]), (sx[k, 1], sy[k, 1]), (sx[k, 2], sy[k, 2])], fill=tuple(int(c) for c in cols[k]))
    line_cols = [(255, 60, 60), (60, 200, 255), (255, 200, 0)]
    for (name, _, _, paths), c in zip(layers, line_cols):
        for p in paths[:1] + (paths[10:11] if len(paths) > 10 else []):
            d.line([px(q[0], q[2]) for q in p], fill=c, width=2)
        q = px(paths[0][0][0], paths[0][0][2])
        d.ellipse((q[0] - 5, q[1] - 5, q[0] + 5, q[1] + 5), outline=(255, 255, 255), width=2)
        d.text((q[0] + 7, q[1] - 7), name, fill=(255, 255, 255))
    label = "%s with %s" % (lid, ", ".join(n for n, _ in members[1:]))
    d.rectangle((0, 0, 8 + 6 * len(label), 16), fill=(0, 0, 0))
    d.text((4, 3), label, fill=(255, 255, 255))
    png = os.path.join(out_dir, "maps", "group_%s.png" % lid)
    os.makedirs(os.path.dirname(png), exist_ok=True)
    img.save(png)
    return png


# --------------------------------------------------------------------------------------------

def run(a):
    route = Route(a.route, a.extract)
    lids = [l["id"] for l in route.spec["legs"]]
    want = a.legs.split(",") if a.legs else lids
    # Build the requested legs and their neighbours (children, parents, siblings): the
    # cross-leg checks need them placed.
    need = set(want)
    for lid in want:
        need.update(c for c in children(lid) if route.has(c))
        for p, _ in parents(lid):
            if route.has(p):
                need.add(p)
                need.update(c for c in children(p) if route.has(c))
    order = [l for l in lids if l in need]
    problems = []
    for lid in order:
        try:
            route.build(lid)
        except LayoutError as e:
            problems.append("%s: %s" % (lid, e))
            print("%s: LAYOUT ERROR %s" % (lid, e))
    if problems:
        return route, order, problems
    for lid in order:
        problems += ["%s: %s" % (lid, p) for p in route.check_overlaps(lid)]
    for lid in order:
        n = route.drop_foreign_scenery(lid)
        if n:
            print("%s: %s" % (lid, n))
    return route, order, problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "build", "maps", "course", "lint"])
    ap.add_argument("route", nargs="?", default="coast_to_coast")
    ap.add_argument("--legs", help="comma-separated leg ids (default: all)")
    ap.add_argument("--extract", default=os.path.join(ROOT, "work", "extract"))
    ap.add_argument("--out", default=None, help="default: the route's \"out\" under work\\ (coast_to_coast: work\\agent_coast)")
    ap.add_argument("--hd", choices=["link", "copy", "none"], default="link")
    ap.add_argument("--maps", action="store_true")
    a = ap.parse_args()
    if a.command == "lint" and a.route == "world":
        # The five world routes, each on its own and against each other (route_rules.cross_route).
        import route_rules
        names = ("usa", "europe", "asia", "samerica", "africa")
        routes = [Route(n, a.extract) for n in names]
        probs = []
        for n, r in zip(names, routes):
            probs += ["%s: %s" % (n, p) for p in route_rules.lint(r)]
        probs += route_rules.cross_route(routes)
        print("\n".join(probs) if probs else "lint world: OK (%s, and across them)" % ", ".join(names))
        return 1 if probs else 0
    if a.out is None:
        spec = json.load(open(a.route if os.path.isfile(a.route) else os.path.join(ROUTE_DIR, a.route + ".json")))
        a.out = os.path.join(ROOT, "work", *spec["out"].replace("\\", "/").split("/")) if spec.get("out") else OUT
        if spec.get("out") and a.hd == "link":
            a.hd = "copy"    # world routes: never hard links to the shared work\MAPn_hd.*
    t0 = time.time()
    if a.command == "lint":
        import route_rules
        probs = route_rules.lint(Route(a.route, a.extract))
        print("\n".join(probs) if probs else "lint: OK")
        return 1 if probs else 0
    route, order, problems = run(a)
    want = a.legs.split(",") if a.legs else order
    os.makedirs(a.out, exist_ok=True)
    if a.command == "plan":
        pdir = os.path.join(a.out, "plan")
        os.makedirs(pdir, exist_ok=True)
        for lid in want:
            if lid not in route.built:
                continue
            group = [lid] + [c for c in children(lid) if c in route.built]
            print(plan_view(route, group, os.path.join(pdir, "plan_%s.png" % lid)))
    legs_dir = os.path.join(a.out, "legs")
    if a.command == "build" and not problems:
        for lid in want:
            export_leg(route, lid, legs_dir, a.hd)
    if a.command in ("build", "course") and not problems:
        # The course lists every exported leg (also those not built in this run).
        done = [l["id"] for l in route.spec["legs"] if os.path.exists(os.path.join(legs_dir, l["id"] + ".scrm"))]
        for lid in done:
            route.build(lid)
        write_course(route, legs_dir, done)
    if a.command == "maps" or (a.command == "build" and a.maps):
        import track_map
        from scrm_io import load_scrm
        os.makedirs(os.path.join(legs_dir, "maps"), exist_ok=True)
        for lid in want:
            p = os.path.join(legs_dir, lid + ".scrm")
            if not os.path.exists(p):
                continue
            track_map.render_map(load_scrm(p), os.path.join(legs_dir, "maps", lid + ".png"), title=lid)
            if route.built[lid].fork:
                print(group_map(route, lid, legs_dir))
    for lid in want:
        for n in route.notes.get(lid, [])[len(route.built[lid].notes) if lid in route.built else 0:]:
            print("  %s: %s" % (lid, n))
    print("%s in %.0f s: %s" % (a.command, time.time() - t0, "OK" if not problems else "; ".join(problems)))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
