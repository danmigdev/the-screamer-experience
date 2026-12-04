r"""Road-piece sources of the world routes: Screamer 1, Screamer 2 and Screamer Rally.

A route leg names its library as
    "MAP5"         Screamer 1 track MAP5 (work\extract, as the coast-to-coast route)
    "S2:MAP3"      Screamer 2 track MAP3 (day set; work\agent_s2\extract\dat, the track's export in
                   work\agent_s2\tracks gives the on-road line for the chain)
    "SR:6"         Screamer Rally stage 6 (work\agent_rally\dat, export in work\agent_rally\scrm)
Every source becomes a track_builder.Library (pieces, ports, the original layout as a chain with
its scenery), so sections, piece runs, forks and seams work the same for the three games. All
three games use 256 units per metre and the same yaw convention (see the plan); Screamer 2 and
Rally roads are laid on a 14.4 m grid (Screamer 1: 24.1 / 28.1 m), the fork arms taper to the next
leg's width.

Export of a built leg (one exporter run per leg, the textures, palette and sky of its source):
    S1   track_builder.export (tools/export_track.py)
    S2   tools/s2/s2_export.py's stage + export_track.main + type-208 cut-outs + 65K colours
    SR   tools/rally/export_rally.py with the leg's placements and racing lines (hook LEG)
Cars only where asked (the route's first leg: the cars of the whole course).

    python tools\world_sources.py list                 sources and their libraries
    python tools\world_sources.py pieces SR:6          road pieces of a source (track_builder pieces)
    python tools\world_sources.py chain S2:MAP3        its chain (track_builder chain)
Outputs are derived from the game data: keep them local (work\agent_routes).
"""

import math
import os
import sys
import time

import numpy as np

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
for p in (TOOLS, os.path.join(TOOLS, "s2"), os.path.join(TOOLS, "rally")):
    if p not in sys.path:
        sys.path.append(p)

import scrtrack  # noqa: E402
import track_builder as tb  # noqa: E402

UNITS = tb.UNITS
WORK = os.path.join(ROOT, "work")
S1_EXTRACT = os.path.join(WORK, "extract")
S2_DAT = os.path.join(WORK, "agent_s2", "extract", "dat")
S2_TRACKS = os.path.join(WORK, "agent_s2", "tracks")
SR_DAT = os.path.join(WORK, "agent_rally", "dat")
SR_SCRM = os.path.join(WORK, "agent_rally", "scrm")

S1_NAMES = {"MAP1": "city", "MAP2": "alpine", "MAP3": "old town", "MAP4": "night city", "MAP5": "coast",
            "MAP6": "desert"}
S2_NAMES = {"MAP1": "England", "MAP2": "Columbia", "MAP3": "Egypt", "MAP4": "California", "MAP5": "Finland",
            "MAP6": "Switzerland", "MAP7": "The Tunnel"}
SR_NAMES = {1: "WALES", 2: "SWEDEN", 3: "CHINA", 4: "CANADA", 5: "ITALY", 6: "ARIZONA", 7: "STADIUM"}


def parse(lib_id):
    """("S1", "MAP5") / ("S2", "MAP3") / ("SR", 6)."""
    s = lib_id.strip().upper()
    if s.startswith("S2:"):
        return "S2", s[3:]
    if s.startswith("SR:"):
        t = s[3:]
        if t.isdigit():
            return "SR", int(t)
        for n, name in SR_NAMES.items():
            if name == t:
                return "SR", n
        raise ValueError("unknown Rally stage %s" % lib_id)
    if s.startswith("S1:"):
        s = s[3:]
    return "S1", s


def game(lib_id):
    return parse(lib_id)[0]


def label(lib_id):
    g, t = parse(lib_id)
    if g == "S1":
        return "Screamer %s (%s)" % (t, S1_NAMES.get(t, "?"))
    if g == "S2":
        return "Screamer 2 %s (%s)" % (t, S2_NAMES.get(t, "?"))
    return "Screamer Rally %d (%s)" % (t, SR_NAMES[t].title())


def short(lib_id):
    """Library name written to course.txt (one token)."""
    g, t = parse(lib_id)
    return t if g == "S1" else ("S2%s" % t if g == "S2" else "SR%d" % t)


def rally_scrm(n):
    return os.path.join(SR_SCRM, "RALLY%d_%s.scrm" % (n, SR_NAMES[n]))


def s2_scrm(track):
    return os.path.join(S2_TRACKS, "S2%sD.scrm" % track)


def _patched_library(objects, inst, line, extract_dir, track):
    saved = (scrtrack.load_track, tb.racing_lines)
    scrtrack.load_track = lambda _d, _t, hi=True: (objects, inst)
    tb.racing_lines = lambda _d, _t, spacing=UNITS: [line]
    try:
        return tb.Library(extract_dir, track)
    finally:
        scrtrack.load_track, tb.racing_lines = saved


def load_library(lib_id):
    """track_builder.Library of a source, with .source (the id), .game and .straight (the
    default level straight piece for lead-ins, joins and the fork)."""
    from scrm_io import load_scrm
    g, t = parse(lib_id)
    if g == "S1":
        lib = tb.Library(S1_EXTRACT, t)
    elif g == "S2":
        import s2_track
        objects, inst = s2_track.load_track(S2_DAT, t, False)
        line = load_scrm(s2_scrm(t)).paths[0][:, [0, 2]].astype(np.float64) * UNITS
        lib = _patched_library(objects, inst, line, S2_DAT, t)
        lib.track = "S2" + t
    else:
        import rtrack
        objects, inst = rtrack.load_track(SR_DAT, t)
        line = load_scrm(rally_scrm(t)).paths[0][:, [0, 2]].astype(np.float64) * UNITS
        lib = _patched_library(objects, inst, line, SR_DAT, "RALLY%d" % t)
    lib.source, lib.game = lib_id, g
    if g != "S1":
        # Road kind per object (surfaces of the legs): the kind most road placements of the
        # object carry (Rally pieces are unique; Screamer 2 reuses a few).
        from collections import Counter
        votes = {}
        for i in inst:
            if i.raw[1] == 1 and len(i.raw) > 15:
                votes.setdefault(i.obj, Counter())[i.raw[15]] += 1
        lib.kind_of_obj = {o: c.most_common(1)[0][0] for o, c in votes.items()}
        clean_chain(lib)
        surface_ports(lib)
        lib.ref = RefLine(load_scrm(s2_scrm(t) if g == "S2" else rally_scrm(t)).paths)
    lib.gaps, lib.bad_gaps = chain_gaps(lib)
    lib.straight = default_straight(lib)
    return lib


class RefLine:
    """The source track's own racing lines (its export: every line on the road, 100 % in
    track_check) as the reference line of a section: Screamer 2 and Rally roads are laid as lane
    strips and irregular tiles, so a centre line from port to port runs off them where the road
    widens or the line moves to another strip (the chain jumps sideways there). Line 0 is the
    reference (x, y, z in units, closed loop, original track's frame); lo / hi per point: the
    drivable band around it (units along its right normal), the envelope of the other lines
    plus BAND_MARGIN, never narrower than +-BAND_MIN."""

    BAND_MARGIN = 1.5
    BAND_MIN = 3.0

    def __init__(self, paths_m):
        from scipy.spatial import cKDTree
        p0 = np.asarray(paths_m[0], np.float64)
        self.pts = p0[:, :3] * UNITS
        n = len(self.pts)
        fwd = np.roll(self.pts, -1, 0) - np.roll(self.pts, 1, 0)
        hn = np.hypot(fwd[:, 0], fwd[:, 2]) + 1e-9
        self.nx, self.nz = fwd[:, 2] / hn, -fwd[:, 0] / hn          # right normal, as open_path
        offs = [np.zeros(n)]
        for p in paths_m[1:]:
            q = np.asarray(p, np.float64)[:, :3] * UNITS
            d, j = cKDTree(q[:, [0, 2]]).query(self.pts[:, [0, 2]])
            o = (q[j, 0] - self.pts[:, 0]) * self.nx + (q[j, 2] - self.pts[:, 2]) * self.nz
            offs.append(np.where(d < 15.0 * UNITS, o, 0.0))
        offs = np.array(offs)
        self.lo = np.minimum(offs.min(axis=0) - self.BAND_MARGIN * UNITS, -self.BAND_MIN * UNITS)
        self.hi = np.maximum(offs.max(axis=0) + self.BAND_MARGIN * UNITS, self.BAND_MIN * UNITS)
        self.tree = cKDTree(self.pts)

    def span(self, a, b, reverse=False):
        """Indices from the point nearest to a to the one nearest to b (3D, units), in driving
        order (backwards along the line for a reversed section)."""
        n = len(self.pts)
        ia, ib = int(self.tree.query(a)[1]), int(self.tree.query(b)[1])
        if not reverse:
            return [(ia + k) % n for k in range((ib - ia) % n + 1)]
        return [(ia - k) % n for k in range((ia - ib) % n + 1)]


def clean_chain(lib):
    """Drops chain pieces driven against the flow (a piece of the other carriageway or a side
    road that the on-road line crosses, e.g. Screamer 2 Egypt's dual carriageway: heading more
    than 100 degrees off both neighbours) and re-attaches every non-chain placement to its
    nearest chain piece (as track_builder.Library does)."""
    def heading_in(k):
        i, r = lib.chain[k]
        return tb.Pose.of(i).port(lib.pieces[i.obj].ports(r)[0]).heading()

    def heading_out(k):
        i, r = lib.chain[k]
        return tb.Pose.of(i).port(lib.pieces[i.obj].ports(r)[1]).heading()
    n = len(lib.chain)
    drop = set()
    for k in range(n):
        a = abs(tb._wrap(heading_in(k) - heading_out((k - 1) % n)))
        b = abs(tb._wrap(heading_in((k + 1) % n) - heading_out(k)))
        if a > math.radians(100.0) and b > math.radians(100.0):
            drop.add(k)
    if not drop:
        return 0
    lib.chain = [c for k, c in enumerate(lib.chain) if k not in drop]
    chain_set = set(id(i) for i, _ in lib.chain)
    centres = np.array([[i.x, i.z] for i, _ in lib.chain])
    from collections import defaultdict
    lib.attached = defaultdict(list)
    for i in lib.inst:
        if id(i) in chain_set or i.obj >= len(lib.objects) or not lib.objects[i.obj].lods[0]:
            continue
        d = np.hypot(centres[:, 0] - i.x, centres[:, 1] - i.z)
        lib.attached[int(d.argmin())].append(i)
    lib.dropped_chain = sorted(drop)
    return len(drop)


def _surface_height(tris, x, z, y_ref):
    """Height of the highest upward face over (x, z) within -1..+1.5 m of y_ref (units), or None."""
    if not len(tris):
        return None
    P = tris
    x0, z0, x1, z1, x2, z2 = P[:, 0, 0], P[:, 0, 2], P[:, 1, 0], P[:, 1, 2], P[:, 2, 0], P[:, 2, 2]
    det = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2)
    ok = np.abs(det) > 1e-9
    det = np.where(ok, det, 1.0)
    l0 = ((z1 - z2) * (x - x2) + (x2 - x1) * (z - z2)) / det
    l1 = ((z2 - z0) * (x - x2) + (x0 - x2) * (z - z2)) / det
    l2 = 1.0 - l0 - l1
    inside = ok & (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
    if not inside.any():
        return None
    h = (l0 * P[:, 0, 1] + l1 * P[:, 1, 1] + l2 * P[:, 2, 1])[inside]
    h = h[(h > y_ref - 1.0 * UNITS) & (h < y_ref + 1.5 * UNITS)]
    return float(h.max()) if len(h) else None


def surface_ports(lib):
    """Puts the corners of every road piece's ports on its road surface. The ports come from the
    piece's outline; Rally tiles have side faces down from the road edge, so their outline (and
    every port) lies ~0.3 m under the surface: a leg placed on a port would start that much off
    the road it continues. Sampled just inside each corner."""
    moved = []
    for p in lib.pieces.values():
        if not p.is_road:
            continue
        tris = []
        for blk in lib.objects[p.obj].lods[0]:
            bp = blk.position
            vs = [(v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]) for v in blk.vertices]
            for f in blk.faces:
                ids = f.indices
                for t in range(1, len(ids) - 1):
                    tris.append((vs[ids[0]], vs[ids[t]], vs[ids[t + 1]]))
        T = np.array(tris, float).reshape(-1, 3, 3)
        if len(T):
            nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
            up = np.abs(nrm[:, 1]) / (np.linalg.norm(nrm, axis=1) + 1e-12)
            T = T[up > 0.6]
        ports = []
        for port, sign in ((p.entry, 1.0), (p.exit, -1.0)):
            h = port.heading()
            f = (math.cos(h) * sign, math.sin(h) * sign)
            corners = []
            for c, o in ((port.left, port.right), (port.right, port.left)):
                q = (c[0] + 0.08 * (o[0] - c[0]) + f[0] * 0.6 * UNITS, c[2] + 0.08 * (o[2] - c[2]) + f[1] * 0.6 * UNITS)
                y = _surface_height(T, q[0], q[1], c[1])
                corners.append((c[0], c[1] if y is None else y, c[2]))
                if y is not None:
                    moved.append(y - c[1])
            ports.append(tb.Port(corners[0], corners[1]))
        p.entry, p.exit = ports
    lib.port_lift = float(np.median(moved)) / UNITS if moved else 0.0
    return lib.port_lift


def chain_gaps(lib):
    """Gaps between consecutive chain pieces (exit -> next entry over 0.3 m): [(k, k + 1, metres)],
    and the bad ones a section must not span: the next piece starts beside or behind the exit
    (forward distance under half the sideways one) or turns more than 100 degrees there."""
    gaps, bad = [], []
    n = len(lib.chain)
    for k in range(n):
        i, r = lib.chain[k]
        j, s = lib.chain[(k + 1) % n]
        x = tb.Pose.of(i).port(lib.pieces[i.obj].ports(r)[1])
        e = tb.Pose.of(j).port(lib.pieces[j.obj].ports(s)[0])
        d = math.dist(x.mid(), e.mid())
        if d < 0.3 * UNITS:
            continue
        h = x.heading()
        fwd = (e.mid()[0] - x.mid()[0]) * math.cos(h) + (e.mid()[2] - x.mid()[2]) * math.sin(h)
        side = math.sqrt(max(0.0, d * d - fwd * fwd))
        gaps.append((k, (k + 1) % n, d / UNITS))
        if d > 2.0 * UNITS and (fwd < 0.5 * side or abs(tb._wrap(e.heading() - h)) > math.radians(100.0)):
            bad.append((k, (k + 1) % n, d / UNITS))
    return gaps, bad


def default_straight(lib):
    """The level straight piece placed most often, of about the chain's usual width; on a
    library without one (Rally stages: every tile is banked or cambered a little) a levelled
    copy of its straightest tile (levelled_piece)."""
    cands = [p for p in lib.pieces.values() if p.is_road and abs(p.turn_deg()) < 0.5 and abs(p.rise_m()) < 0.05
             and abs(p.entry.tilt()) < 0.05 * UNITS and abs(p.exit.tilt()) < 0.05 * UNITS and p.length_m() > 4.0]
    widths = [lib.pieces[i.obj].entry.width() for i, _ in lib.chain]
    w = float(np.median(widths)) if widths else UNITS * 14.4
    if getattr(lib, "game", "S1") == "SR":
        # Rally: even its "level straights" carry a crown of a few cm or turn a fraction of a
        # degree (a 42 mm step and a 1 deg kink at seams): always the levelled copy.
        cands = []
    if not cands:
        near = [p for p in lib.pieces.values() if p.is_road and abs(p.turn_deg()) < 2.0 and p.length_m() > 8.0
                and abs(p.rise_m()) < 0.6 and abs(p.entry.width() - w) < 1.5 * UNITS]
        if not near:
            return None
        best = min(near, key=lambda p: abs(p.entry.tilt()) + abs(p.exit.tilt()) + abs(p.rise_m() * UNITS) +
                   abs(p.turn_deg()) * 0.2 * UNITS)
        return levelled_piece(lib, best).name
    return min(cands, key=lambda p: (round(abs(p.entry.width() - w) / UNITS), -p.instances, -p.length_m())).name


def levelled_piece(lib, piece):
    """A copy of a nearly straight road piece deformed so that both ends are level, at the
    entry's height, parallel and of the entry's width (bilinear patch between the corners, every
    vertex keeping its height above the surface): added to the library as "<name>~lvl"."""
    e, x = piece.entry, piece.exit
    L0, R0 = np.array(e.left, float), np.array(e.right, float)
    M0, M1 = np.array(e.mid(), float), np.array(x.mid(), float)
    across = (R0 - L0)[[0, 2]]
    W0 = float(np.linalg.norm(across))
    a_hat = across / W0
    f_hat = np.array([-a_hat[1], a_hat[0]])        # forward: perpendicular to the entry (left-handed: right = (fz, -fx))
    if float(f_hat @ (M1 - M0)[[0, 2]]) < 0:
        f_hat = -f_hat
    Lp = float(f_hat @ (M1 - M0)[[0, 2]])
    y = float(M0[1])
    dst_e = tb.Port((M0[0] - a_hat[0] * W0 / 2, y, M0[2] - a_hat[1] * W0 / 2), (M0[0] + a_hat[0] * W0 / 2, y, M0[2] + a_hat[1] * W0 / 2))
    c1 = M0[[0, 2]] + f_hat * Lp
    dst_x = tb.Port((c1[0] - a_hat[0] * W0 / 2, y, c1[1] - a_hat[1] * W0 / 2), (c1[0] + a_hat[0] * W0 / 2, y, c1[1] + a_hat[1] * W0 / 2))
    fake = tb.Placed.__new__(tb.Placed)
    fake.piece, fake.stretch, fake.rev, fake.pose = piece, None, False, tb.Pose()
    fake.obj, fake.host, fake.segment = piece.obj, None, 0
    objects = list(lib.objects)
    ad = tb.Adapted(fake, dst_e, dst_x, objects)
    # Flat: a gravel road's crown and ruts (within 0.6 m of the corners' plane) are levelled, so
    # the joins, the fork and the seams meet a plane road.
    for blk in objects[ad.obj].lods[0]:
        by = blk.position[1]
        blk.vertices = [(v[0], y - by, v[2]) if abs(v[1] + by - y) < 0.6 * UNITS else v for v in blk.vertices]
    obj = len(lib.objects)
    lib.objects = objects
    kinds = getattr(lib, "kind_of_obj", None)
    if kinds is not None and piece.obj in kinds:
        kinds[obj] = kinds[piece.obj]   # the levelled copy keeps the original's road kind
    p = tb.Piece(obj, piece.name + "~lvl")
    p.sides = [ad.deform(c) for c in piece.sides]
    p.entry, p.exit = dst_e, dst_x
    p.instances = 0
    lib.pieces[obj] = p
    return p


# --------------------------------------------------------------------------------------------
# Export of a built leg
# --------------------------------------------------------------------------------------------

def _leg_paths(b, lines):
    def spline_paths(_extract_dir, _track, road):
        lines["paths"] = b.open_lines(road) if b.open else b.racing_lines(road)
        return lines["paths"]
    return spline_paths


def export_leg(b, out_path, cars=False, log=print):
    """Exports a built leg (track_builder.Builder of an open layout) with its source's
    exporter; runs b.post_export (fork / finish details, dressing) at the end."""
    g, t = parse(b.lib.source)
    t0 = time.time()
    if g == "S1":
        tb.export(b, S1_EXTRACT, out_path)
    elif g == "S2":
        _export_s2(b, t, out_path, cars, log)
    else:
        _export_rally(b, t, out_path, cars, log)
    log("  %s exported in %.0f s" % (os.path.basename(out_path), time.time() - t0))
    return out_path


def _export_s2(b, track, out_path, cars, log):
    import export_track
    import s2_cars
    import s2_export
    stage_root = os.path.join(os.path.dirname(os.path.abspath(out_path)), "stage")
    tag = s2_export.stage(S2_DAT, track, False, stage_root)
    inst = b.instances()
    lines = {}
    saved = (scrtrack.load_track, export_track.spline_paths, sys.argv)
    gf = getattr(export_track, "ground_fill", None)
    if gf is not None:
        gf.KEEP = tb.leg_fill_clip(b)
    export_track._poly_cache.clear()
    export_track._lift_cache.clear()
    scrtrack.load_track = lambda _e, _n, hi=True: (b.objects, inst)
    export_track.spline_paths = _leg_paths(b, lines)
    sys.argv = ["export_track.py", stage_root, tag, "none", out_path, "--no-veg3d"]
    export_track.SURFACE_SOURCE = s2_export.surface_source(S2_DAT, track, tag)
    try:
        export_track.main()
    finally:
        scrtrack.load_track, export_track.spline_paths, sys.argv = saved
        export_track.SURFACE_SOURCE = None
        export_track._poly_cache.clear()
        export_track._lift_cache.clear()
        if gf is not None:
            gf.KEEP = None
    s2_export.glow_cutout(out_path, S2_DAT, track, False, log)
    s2_export.hicolour_track(out_path, S2_DAT, track, False, tag, stage_root, log)
    if cars:
        s2_export.add_cars(out_path, S2_DAT, s2_cars.DEFAULT_CARS, True, (), log)
    if getattr(b, "post_export", None):
        b.post_export(out_path)
    return lines.get("paths", [])


class _RallyLeg:
    """export_rally.LEG: the leg's placements and racing lines instead of the whole stage."""

    def __init__(self, b, cars):
        import rmap
        self.b = b
        self.objects = b.objects
        # The Rally reader's placement type (a frozen dataclass): the exporter edits placements
        # with dataclasses.replace (shrink_sprites, feat/screamer-rally a350e7d).
        self.inst = [rmap.Instance(i.obj, i.x, i.y, i.z, i.angle, tuple(i.raw), i.list_index, i.cell)
                     for i in b.instances()]
        self.cars = cars
        self.reserve_rows = 1536     # atlas rows kept free for the fork / finish details and dressing
        self.lines = None

    def paths(self, road):
        self.lines = self.b.open_lines(road) if self.b.open else self.b.racing_lines(road)
        return self.lines


def _export_rally(b, n, out_path, cars, log):
    import export_rally
    import export_track
    gf = getattr(export_track, "ground_fill", None)
    if gf is not None:
        gf.KEEP = tb.leg_fill_clip(b)
    export_track._poly_cache.clear()
    export_track._lift_cache.clear()
    leg = _RallyLeg(b, cars)
    export_rally.LEG = leg
    stage = os.path.join(os.path.dirname(os.path.abspath(out_path)), "stage", "RALLY%d" % n)
    try:
        # No far ground ring (feat/screamer-rally a350e7d): around a leg it would cover the legs
        # loaded with it; the leg's ground fill is clipped to its own corridor instead.
        export_rally.main([SR_DAT, str(n), out_path, "--no-veg3d", "--no-ground-ring", "--cars", "10", "--stage", stage])
    finally:
        export_rally.LEG = None
        export_track._poly_cache.clear()
        export_track._lift_cache.clear()
        if gf is not None:
            gf.KEEP = None
    if getattr(b, "post_export", None):
        b.post_export(out_path)
    return leg.lines or []


def provide_hd(lib, out_path, mode):
    """HD pack next to a leg: Screamer 1's work\\MAPn_hd.* (copied, never linked); Screamer 2
    and Rally have no HD packs yet (made in their GPU turns): a stale leg pack is removed, the
    dressing writes a new one with its paintings only."""
    import argparse
    import track_variants
    if game(lib.source) != "S1":
        # No pack of its own: a pack left by an earlier dressing of this leg would get the new
        # dressing's paintings appended to its stale records (atlas rows of an older export).
        stem = os.path.splitext(out_path)[0] + "_hd"
        for ext in (".bin", ".png"):
            if os.path.exists(stem + ext):
                os.remove(stem + ext)
        return False
    if mode == "none":
        return False
    args = argparse.Namespace(hd="copy", base_dir=WORK)
    return track_variants.provide_hd(lib.track, out_path, args)


# --------------------------------------------------------------------------------------------

def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "list":
        ids = ["MAP%d" % k for k in range(1, 7)] + ["S2:MAP%d" % k for k in range(1, 8)] + \
              ["SR:%d" % k for k in range(1, 8)]
        for lid in ids:
            t0 = time.time()
            lib = load_library(lid)
            road = [p for p in lib.pieces.values() if p.is_road]
            L = sum(math.dist(*(tb.Pose.of(i).port(p).mid() for p in lib.pieces[i.obj].ports(r))) for i, r in lib.chain)
            print("%-8s %-34s %3d road pieces, chain %3d (%5.0f m), straight %-9s [%.1f s]" % (
                lid, label(lid), len(road), len(lib.chain), L / UNITS, lib.straight, time.time() - t0))
        return 0
    lib = load_library(sys.argv[2])
    if cmd == "pieces":
        print(lib.describe())
    elif cmd == "chain":
        for k, (i, rev) in enumerate(lib.chain):
            p = lib.pieces[i.obj]
            e = tb.Pose.of(i).port(p.ports(rev)[0])
            print("%4d %-9s %s turn %+6.1f  at (%7.1f, %6.1f, %7.1f) m  tilt %+5.2f m  %d attached" % (
                k, p.name, "rev" if rev else "fwd", -p.turn_deg() if rev else p.turn_deg(),
                i.x / UNITS, i.y / UNITS, i.z / UNITS, e.tilt() / UNITS, len(lib.attached.get(k, ()))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
