r"""Track builder: new circuits assembled from the original road pieces (a JSON layout per
track in tools/track_layouts/), exported as .scrm through tools/export_track.py.

    tools\.venv\Scripts\python tools\track_builder.py pieces MAP1     road-piece library
    tools\.venv\Scripts\python tools\track_builder.py chain MAP1      original layout, piece by piece
    tools\.venv\Scripts\python tools\track_builder.py preview <layout> [--out PNG]   plan view, no export
    tools\.venv\Scripts\python tools\track_builder.py build <layout> [--out-dir DIR] [--maps]
    (track_variants.py make/all/layouts builds the layouts too)

Road pieces. Every original track has its own library of pieces (.UNR objects, with the
track's .MLB textures and .COL palette); a new track uses one library, and gets that track's
cars, sky and fog. The pieces are tiles of road surface; the two ends where the road
continues (ports) are found from the geometry and the original layout: each tile's outline
is simplified into straight sides, and the original racing lines (MAPnOPP.SPL) show through
which side the road enters and leaves it. A port is the pair of corners of that side (left,
right as seen driving through), so a piece snaps exactly onto the previous one: same corners,
yaw-only rotation like the original placements. Bank (height across a port) must agree
between neighbours: banked runs are best taken as original sections.

Layout JSON (see tools/track_layouts/*.json; <piece>, <straight>, <curve> and <slope> stand
for the block names of pieces of the library track, listed by `pieces`):
    {"name": "MAP1_hills", "library": "MAP1", "title": "...",
     "segments": [                                   driven in this order from the start line
        {"piece": "<piece>"},                        one piece by its block name
        {"piece": "<straight>", "count": 6},         repeated
        {"piece": "<curve>", "count": 9, "turn": "right"},  a curve driven so that it turns right
        {"piece": "<slope>", "count": 4, "climb": "down"},  a slope driven downhill
        {"piece": "<straight>", "length": 37.5},     straight run of a given length (m): whole
                                                     pieces, uniformly stretched (0.7..1.4)
        {"piece": "<straight>", "count": 3, "stretch": true},  exactly two straight runs, not
                                                     parallel: their lengths are solved so the
                                                     loop closes exactly
        {"section": [11, 19]},                       original pieces 11..19 (driving order,
                                                     see `chain`), placed rigidly with their
                                                     own scenery; "reverse": true drives them
                                                     the other way (a climb becomes a descent)
        {"piece": "<straight>", "scenery": false}    no scenery carried for this segment
        {"piece": "<straight>", "fill": true}        route only, right before an original
                                                     section: straight pieces along the exact
                                                     line to its entry (count and stretch found)
     ],
     "scenery": "original",      or "none"
     "route": false,             true: an alternative route of the library track (tools/
                                 track_layouts/MAPn_alt.json): original sections joined by a
                                 bypass. The sections keep their original placement, the bypass
                                 is closed onto the rejoining section (heading correction on the
                                 bypass joints only, two "stretch" runs or a "fill"); scenery
                                 lining the bypassed road goes, its landmarks stay, and the
                                 bypass takes the trackside scenery of its hosts
     "crossings": false,         true: the road may pass over/under itself (5 m apart or more)
     "grid": {"front": 4.0, "row": 12.5, "column": 0.25, "margin": 3.5}}
                                 front row (m behind the start line), row spacing (m), slot
                                 offset (share of the road width), racing-line edge margin (m)
The total turn must be a multiple of 360 degrees and the climbs must balance the descents;
the builder reports what is left over, overlapping pieces and crossings.

Open layouts (coast-to-coast legs, tools/route_builder.py): "open": true. No closure: the
road runs from the start port (origin, heading +z) to the end of the last piece, or with
"fork": {...} on into a generated Y junction (tools/fork_piece.py) whose two arms end where
the next legs begin. Racing lines are open (ends pinned to the road centre, so every line
keeps its sideways offset across a seam); a fork leg gets two sets (left arm, right arm),
equal up to the fork's decision point. "grid": {"start": 100.0, ...} puts the start line
100 m into the leg with the grid behind it (the first leg only); without "start" the lines
begin at the start port.
"""

import argparse
import copy
import json
import math
import os
import sys
from collections import Counter, defaultdict

import numpy as np

import scrspl
import scrtrack

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
LAYOUT_DIR = os.path.join(TOOLS, "track_layouts")
UNITS = 256.0


# --------------------------------------------------------------------------------------------
# Geometry helpers (xz plane; angles: atan2(z, x), a right turn decreases the angle)
# --------------------------------------------------------------------------------------------

def _angle(v):
    return math.atan2(v[1], v[0])


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def to_local(p, inst):
    """World point (units) -> object coordinates of an instance (inverse of
    scrtrack.transform)."""
    a = scrtrack.ANGLE_SIGN * inst.angle * 2.0 * math.pi / scrtrack.ANGLE_UNITS
    c, s = math.cos(a), math.sin(a)
    dx, dz = p[0] - inst.x, p[2] - inst.z
    return (dx * c - dz * s, p[1] - inst.y, dx * s + dz * c)


def points_in_polygon(px, pz, poly):
    """Even-odd test of many points against one polygon (xz arrays)."""
    inside = np.zeros(len(px), bool)
    n = len(poly)
    for k in range(n):
        x1, z1 = poly[k]
        x2, z2 = poly[(k + 1) % n]
        cond = (z1 > pz) != (z2 > pz)
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = (x2 - x1) * (pz - z1) / (z2 - z1) + x1
        inside ^= cond & (px < xi)
    return inside


class Inst:
    """A placement like scrmap.Instance (the exporter reads obj, x, y, z, angle, raw[1] and
    list_index), with float position and angle."""

    __slots__ = ("obj", "x", "y", "z", "angle", "raw", "list_index", "cell")

    def __init__(self, obj, x, y, z, angle, road, kind=-1):
        self.obj, self.x, self.y, self.z, self.angle = obj, x, y, z, angle
        # raw[15]: the road kind (Screamer 2 / Rally ROAD KINDS id, -1 = none) for the surfaces.
        self.raw = (obj, 1 if road else 0, 0, 0, 0, 0, 0, 0, -1, 0, 0, 0, 0, 0, 0, kind)
        self.list_index = 0 if road else 1
        self.cell = (0, 0)


# --------------------------------------------------------------------------------------------
# Road-piece library
# --------------------------------------------------------------------------------------------

class Port:
    """One end of a piece in object units: left and right corner (x, y, z) as seen driving
    through it in the piece's forward direction."""

    def __init__(self, left, right):
        self.left, self.right = tuple(left), tuple(right)

    def mid(self):
        return tuple((self.left[c] + self.right[c]) / 2 for c in range(3))

    def width(self):
        return math.hypot(self.right[0] - self.left[0], self.right[2] - self.left[2])

    def tilt(self):
        """Height of the right corner minus the left one (units)."""
        return self.right[1] - self.left[1]

    def heading(self):
        """Driving direction through the port (angle in the xz plane)."""
        dx, dz = self.right[0] - self.left[0], self.right[2] - self.left[2]
        # right = (fz, -fx) for a heading f: f = (-dz, dx) normalised
        return _angle((-dz, dx))


class Piece:
    def __init__(self, obj, name):
        self.obj, self.name = obj, name
        self.sides = []          # outline corners [(x, y, z)] in object units, closed loop
        self.entry = self.exit = None
        self.instances = 0
        self.crossings = 0

    @property
    def is_road(self):
        return self.entry is not None

    def turn_deg(self):
        return -math.degrees(_wrap(self.exit.heading() - self.entry.heading()))

    def length_m(self):
        a, b = self.entry.mid(), self.exit.mid()
        return math.hypot(b[0] - a[0], b[2] - a[2]) / UNITS

    def rise_m(self):
        return (self.exit.mid()[1] - self.entry.mid()[1]) / UNITS

    def ports(self, reverse=False):
        """(entry, exit) for driving forward or reversed."""
        if not reverse:
            return self.entry, self.exit
        return Port(self.exit.right, self.exit.left), Port(self.entry.right, self.entry.left)


def outline(blocks):
    """Outer boundary of the object's faces (edges used once), as the longest closed loop of
    corner positions (object units), with collinear points merged."""
    edges = Counter()
    for b in blocks:
        bp = b.position
        for f in b.faces:
            P = [tuple(int(round(b.vertices[i][c] + bp[c])) for c in range(3)) for i in f.indices]
            for k in range(len(P)):
                a, c = P[k], P[(k + 1) % len(P)]
                if a != c:
                    edges[(min(a, c), max(a, c))] += 1
    nxt = defaultdict(list)
    for (a, c), n in edges.items():
        if n == 1:
            nxt[a].append(c)
            nxt[c].append(a)
    loops, used = [], set()
    for start in list(nxt):
        if start in used:
            continue
        loop, prev, cur = [start], None, start
        used.add(start)
        while True:
            cands = [n for n in nxt[cur] if n != prev and (n not in used or (n == start and len(loop) > 2))]
            if not cands:
                break
            prev, cur = cur, cands[0]
            if cur == start:
                break
            loop.append(cur)
            used.add(cur)
        if len(loop) >= 3:
            loops.append(loop)
    if not loops:
        return []
    loop = max(loops, key=lambda lp: abs(_area(lp)))
    if _area(loop) < 0:
        loop = loop[::-1]  # counter-clockwise in (x, z)
    # Merge collinear corners (direction change below 4 degrees in plan).
    out = []
    n = len(loop)
    for k in range(n):
        a, b, c = loop[k - 1], loop[k], loop[(k + 1) % n]
        d1 = (b[0] - a[0], b[2] - a[2])
        d2 = (c[0] - b[0], c[2] - b[2])
        if abs(_wrap(_angle(d2) - _angle(d1))) > math.radians(4.0):
            out.append(b)
    return out


def _area(loop):
    return 0.5 * sum(loop[k][0] * loop[(k + 1) % len(loop)][2] - loop[(k + 1) % len(loop)][0] * loop[k][2]
                     for k in range(len(loop)))


def racing_lines(extract_dir, track, spacing=UNITS):
    """Original opponent lines (x, z in world units), resampled every ~1 m."""
    path = os.path.join(extract_dir, track, track + "OPP.SPL")
    out = []
    for s in scrspl.parse(open(path, "rb").read()):
        if len(s.points) < 3:
            continue
        dense = np.array(scrspl.sample(s, steps=64))
        d = np.hypot(np.diff(dense[:, 0], append=dense[:1, 0]), np.diff(dense[:, 2], append=dense[:1, 2]))
        cum = np.concatenate([[0.0], np.cumsum(d)])
        t = np.arange(0.0, cum[-1], spacing)
        x = np.interp(t, cum, np.append(dense[:, 0], dense[0, 0]))
        z = np.interp(t, cum, np.append(dense[:, 2], dense[0, 2]))
        out.append(np.stack([x, z], axis=1))
    return out


class Library:
    """Road pieces of one original track, their ports, and the original layout as a chain
    of pieces in driving order with the scenery around each."""

    def __init__(self, extract_dir, track):
        self.track = track
        self.extract_dir = extract_dir
        self.objects, self.inst = scrtrack.load_track(extract_dir, track)
        self.lines = racing_lines(extract_dir, track)
        self.pieces = {}
        road = [i for i in self.inst if i.raw[1] == 1]
        for o in sorted(set(i.obj for i in road)):
            blocks = self.objects[o].lods[0]
            if not blocks:
                continue
            p = Piece(o, blocks[0].name)
            p.sides = outline(blocks)
            p.instances = sum(1 for i in road if i.obj == o)
            self.pieces[o] = p
        self._find_ports(road)
        self._chain(road)

    def by_name(self, name):
        for p in self.pieces.values():
            if p.name.lower() == name.lower():
                return p
        raise KeyError("%s: no road piece named %s" % (self.track, name))

    def _crossings(self, inst, piece):
        """(entry side, exit side, arc position) of every original line through the
        instance."""
        poly = [(c[0], c[2]) for c in piece.sides]
        if len(poly) < 3:
            return []
        out = []
        r = max(math.hypot(c[0], c[1]) for c in poly) + 2 * UNITS
        for li, line0 in enumerate(self.lines):
            # Closed loop: the start may lie inside a piece; the first 80 m are appended.
            n0 = len(line0)
            line = np.concatenate([line0, line0[:80]])
            near = np.nonzero(np.hypot(line[:, 0] - inst.x, line[:, 1] - inst.z) < r)[0]
            if len(near) < 2:
                continue
            loc = np.array([to_local((line[k, 0], 0.0, line[k, 1]), inst) for k in near])
            inside = points_in_polygon(loc[:, 0], loc[:, 2], poly)
            # Runs of consecutive inside samples.
            k = 0
            while k < len(near):
                if not inside[k]:
                    k += 1
                    continue
                j = k
                while j + 1 < len(near) and inside[j + 1] and near[j + 1] == near[j] + 1:
                    j += 1
                if k > 0 and j + 1 < len(near) and near[k - 1] == near[k] - 1 and near[j + 1] == near[j] + 1:
                    a = self._side_hit(poly, loc[k - 1], loc[k])
                    b = self._side_hit(poly, loc[j], loc[j + 1])
                    if a is not None and b is not None and a != b and                             (a, b, li, int(near[k]) % n0) not in out:
                        out.append((a, b, li, int(near[k]) % n0))
                k = j + 1
        return out

    @staticmethod
    def _side_hit(poly, p, q):
        """Index of the polygon side crossed by the segment p -> q (xz)."""
        best, bk = None, None
        for s in range(len(poly)):
            a, b = poly[s], poly[(s + 1) % len(poly)]
            d1 = (q[0] - p[0], q[2] - p[2])
            d2 = (b[0] - a[0], b[1] - a[1])
            den = d1[0] * d2[1] - d1[1] * d2[0]
            if abs(den) < 1e-9:
                continue
            t = ((a[0] - p[0]) * d2[1] - (a[1] - p[2]) * d2[0]) / den
            u = ((a[0] - p[0]) * d1[1] - (a[1] - p[2]) * d1[0]) / den
            if -0.01 <= t <= 1.01 and -0.01 <= u <= 1.01:
                dist = abs(t - 0.5)
                if best is None or dist < best:
                    best, bk = dist, s
        return bk

    def _find_ports(self, road):
        self.crossings = {}
        votes = defaultdict(Counter)
        for idx, i in enumerate(road):
            p = self.pieces.get(i.obj)
            if p is None:
                continue
            cr = self._crossings(i, p)
            self.crossings[idx] = cr
            for a, b, li, at in cr:
                votes[i.obj][(a, b)] += 1
        for o, p in self.pieces.items():
            v = votes.get(o)
            if not v:
                continue
            pair = Counter()
            for (a, b), n in v.items():
                pair[(min(a, b), max(a, b))] += n
            (a, b), n = pair.most_common(1)[0]
            if v[(b, a)] > v[(a, b)]:
                a, b = b, a
            p.crossings = n
            p.entry = self._port(p.sides, a, inward=True)
            p.exit = self._port(p.sides, b, inward=False)
            if abs(p.turn_deg()) > 45.0:
                p.entry = p.exit = None  # crossed sideways (a shoulder tile): not a road piece

    @staticmethod
    def _port(corners, side, inward):
        """Port of polygon side `side` (counter-clockwise corners): driving direction is the
        side's inward normal (entry) or outward normal (exit)."""
        a, b = corners[side], corners[(side + 1) % len(corners)]
        ex, ez = b[0] - a[0], b[2] - a[2]
        # Counter-clockwise loop in (x, z): the interior is on the left of a -> b, i.e. the
        # inward normal is (-ez, ex).
        n = (-ez, ex) if inward else (ez, -ex)
        right = (n[1], -n[0])
        if (b[0] - a[0]) * right[0] + (b[2] - a[2]) * right[1] > 0:
            return Port(a, b)
        return Port(b, a)

    def _chain(self, road):
        """Original road instances in driving order (by where line 0 enters them) and the
        scenery / side tiles belonging to each (nearest chain piece)."""
        first = {}
        for idx, cr in self.crossings.items():
            hits = [at for a, b, li, at in cr if li == 0]
            if hits:
                first[idx] = min(hits)
        order = sorted(first, key=lambda k: first[k])
        self.chain = []  # [(instance, reversed?)]
        for idx in order:
            i = road[idx]
            p = self.pieces[i.obj]
            if not p.is_road:
                continue
            cr = [(a, b) for a, b, li, at in self.crossings[idx] if li == 0]
            fwd = sum(1 for a, b in cr if (a, b) == self._side_pair(p))
            self.chain.append((i, fwd * 2 < len(cr)))
        # The line's crossings can get a piece's direction wrong next to a sharp street corner
        # (MAP3, piece 166): a piece whose entry is clearly further from the previous exit
        # than its exit is, is driven the other way.
        for k in range(1, len(self.chain)):
            i, rev = self.chain[k]
            pi, prev_rev = self.chain[k - 1]
            came = Pose.of(pi).port(self.pieces[pi.obj].ports(prev_rev)[1]).mid()
            keep = math.dist(came, Pose.of(i).port(self.pieces[i.obj].ports(rev)[0]).mid())
            flip = math.dist(came, Pose.of(i).port(self.pieces[i.obj].ports(not rev)[0]).mid())
            if flip + 5.0 * UNITS < keep:
                self.chain[k] = (i, not rev)
        chain_set = set(id(i) for i, _ in self.chain)
        centres = np.array([[i.x, i.z] for i, _ in self.chain])
        self.attached = defaultdict(list)  # chain index -> [instance]
        for i in self.inst:
            if id(i) in chain_set or i.obj >= len(self.objects) or not self.objects[i.obj].lods[0]:
                continue
            d = np.hypot(centres[:, 0] - i.x, centres[:, 1] - i.z)
            self.attached[int(d.argmin())].append(i)

    def _side_pair(self, p):
        """(entry side index, exit side index) of a piece's forward direction."""
        def side_of(port):
            for s in range(len(p.sides)):
                a, b = p.sides[s], p.sides[(s + 1) % len(p.sides)]
                if {tuple(a), tuple(b)} == {port.left, port.right}:
                    return s
            return None
        return side_of(p.entry), side_of(p.exit)

    def describe(self):
        lines = ["%s: %d road pieces (%d placements), chain of %d pieces" % (
            self.track, sum(1 for p in self.pieces.values() if p.is_road),
            sum(p.instances for p in self.pieces.values() if p.is_road), len(self.chain))]
        for o, p in sorted(self.pieces.items()):
            if not p.is_road:
                lines.append("  %-9s obj %3d x%-3d side tile (no road through it)" % (p.name, o, p.instances))
                continue
            lines.append("  %-9s obj %3d x%-3d width %5.1f m  length %5.1f m  turn %+6.1f deg  rise %+5.2f m  "
                         "tilt in %+5.2f out %+5.2f m" % (
                             p.name, o, p.instances, p.entry.width() / UNITS, p.length_m(), p.turn_deg(),
                             p.rise_m(), p.entry.tilt() / UNITS, p.exit.tilt() / UNITS))
        return "\n".join(lines)


# --------------------------------------------------------------------------------------------
# Placement
# --------------------------------------------------------------------------------------------

def _rot(x, z, th):
    c, s = math.cos(th), math.sin(th)
    return x * c - z * s, x * s + z * c


class Pose:
    """Yaw th (rad, counter-clockwise in the xz plane, as _angle) and translation t (units):
    world = t + R(th) local. An instance's pose: th = angle * 2 pi / 2048 (scrtrack.transform)."""

    def __init__(self, th=0.0, t=(0.0, 0.0, 0.0)):
        self.th, self.t = th, tuple(t)

    @staticmethod
    def of(inst):
        return Pose(-scrtrack.ANGLE_SIGN * inst.angle * 2.0 * math.pi / scrtrack.ANGLE_UNITS,
                    (inst.x, inst.y, inst.z))

    def angle(self):
        return -self.th * scrtrack.ANGLE_UNITS / (2.0 * math.pi * scrtrack.ANGLE_SIGN)

    def apply(self, p):
        x, z = _rot(p[0], p[2], self.th)
        return (self.t[0] + x, self.t[1] + p[1], self.t[2] + z)

    def then(self, other):
        """The pose of other(self(p))."""
        return Pose(self.th + other.th, other.apply(self.t))

    def inverse(self):
        x, z = _rot(self.t[0], self.t[2], -self.th)
        return Pose(-self.th, (-x, -self.t[1], -z))

    def port(self, port):
        return Port(self.apply(port.left), self.apply(port.right))

    @staticmethod
    def onto(port, target):
        """The pose putting `port` onto the world port `target` (heading and mid point)."""
        th = target.heading() - port.heading()
        m = Pose(th).apply(port.mid())
        tm = target.mid()
        return Pose(th, (tm[0] - m[0], tm[1] - m[1], tm[2] - m[2]))


def _turned(port, dth):
    """A port turned by dth about its mid point."""
    m = port.mid()
    return Pose(dth, m).port(Port(tuple(port.left[c] - m[c] for c in range(3)),
                                  tuple(port.right[c] - m[c] for c in range(3))))


class Stretch:
    """Scaling of a straight piece along its axis (from the entry to the exit mid point, in
    object units) about the entry mid point; scale 1 = the piece as it is."""

    def __init__(self, piece, scale):
        self.scale = scale
        a, b = piece.entry.mid(), piece.exit.mid()
        ln = math.hypot(b[0] - a[0], b[2] - a[2]) or 1.0
        self.m, self.f = a, ((b[0] - a[0]) / ln, (b[2] - a[2]) / ln)

    def point(self, p):
        if self.scale == 1.0:
            return tuple(p)
        d = (p[0] - self.m[0]) * self.f[0] + (p[2] - self.m[2]) * self.f[1]
        k = (self.scale - 1.0) * d
        return (p[0] + k * self.f[0], p[1], p[2] + k * self.f[1])

    def port(self, port):
        return Port(self.point(port.left), self.point(port.right))

    def object(self, obj):
        """Copy of a scr3d object with every LOD0 block scaled."""
        o = copy.copy(obj)
        blocks = []
        for b in obj.lods[0]:
            nb = copy.copy(b)
            bp = b.position
            nb.vertices = [tuple(c - bp[k] for k, c in enumerate(self.point((v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]))))
                           for v in b.vertices]
            nb.orders = list(b.orders)
            blocks.append(nb)
        o.lods = [blocks] + [[] for _ in obj.lods[1:]]
        return o


class Placed:
    """A road piece of the new track."""

    def __init__(self, piece, obj, pose, rev, stretch, host, segment):
        self.piece, self.obj, self.pose, self.rev, self.stretch = piece, obj, pose, rev, stretch
        self.host, self.segment = host, segment     # original chain index (scenery), layout segment
        e, x = piece.entry, piece.exit
        if stretch is not None:
            e, x = stretch.port(e), stretch.port(x)
        if rev:
            e, x = Port(x.right, x.left), Port(e.right, e.left)
        self.entry, self.exit = pose.port(e), pose.port(x)

    def outline(self):
        pts = self.piece.sides
        if self.stretch is not None:
            pts = [self.stretch.point(p) for p in pts]
        return [self.pose.apply(p) for p in pts]


class Adapted(Placed):
    """A straight piece of an open layout deformed so that its entry and exit corners meet
    given world ports exactly: the twist and taper between a level library straight and an
    original section whose end is banked, cambered or of another width (Screamer Rally's
    stages, Screamer 2's lanes). Every vertex keeps its height above the piece's own surface
    (kerbs, markings); the surface itself is the bilinear patch between the four corners."""

    def __init__(self, base, entry, exit, objects):
        self.__dict__.update(base.__dict__)
        piece, st = base.piece, base.stretch
        e, x = piece.entry, piece.exit
        if st is not None:
            e, x = st.port(e), st.port(x)
        if base.rev:
            e, x = Port(x.right, x.left), Port(e.right, e.left)
        inv = base.pose.inverse()
        self._src = (e, x)
        self._dst = (inv.port(entry), inv.port(exit))
        self.entry, self.exit = Port(entry.left, entry.right), Port(exit.left, exit.right)
        self.base_obj = getattr(base, "base_obj", base.obj)   # adapted twice: from the original object
        src = objects[self.base_obj]
        o = copy.copy(src)
        blocks = []
        for blk in src.lods[0]:
            nb = copy.copy(blk)
            bp = blk.position
            nb.vertices = [tuple(c - bp[k] for k, c in enumerate(self.deform((v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]))))
                           for v in blk.vertices]
            nb.orders = list(blk.orders)
            blocks.append(nb)
        o.lods = [blocks] + [[] for _ in src.lods[1:]]
        objects.append(o)
        self.obj = len(objects) - 1
        self.adapted = True

    @staticmethod
    def _bilinear(port_a, port_b, a, t):
        pa = [port_a.left[c] + a * (port_a.right[c] - port_a.left[c]) for c in range(3)]
        pb = [port_b.left[c] + a * (port_b.right[c] - port_b.left[c]) for c in range(3)]
        return [pa[c] + t * (pb[c] - pa[c]) for c in range(3)]

    def deform(self, v):
        (e, x), (de, dx) = self._src, self._dst
        L0, R0 = np.array(e.left), np.array(e.right)
        M0, M1 = np.array(e.mid()), np.array(x.mid())
        across = (R0 - L0)[[0, 2]]
        W0 = float(np.linalg.norm(across)) or 1.0
        along = (M1 - M0)[[0, 2]]
        Lp = float(np.linalg.norm(along)) or 1.0
        a = float(np.array([v[0] - L0[0], v[2] - L0[2]]) @ (across / W0)) / W0
        t = float(np.array([v[0] - M0[0], v[2] - M0[2]]) @ (along / Lp)) / Lp
        s = self._bilinear(e, x, a, t)
        d = self._bilinear(de, dx, a, t)
        return (v[0] + d[0] - s[0], v[1] + d[1] - s[1], v[2] + d[2] - s[2])

    def outline(self):
        pts = self.piece.sides
        if self.stretch is not None:
            pts = [self.stretch.point(p) for p in pts]
        return [self.pose.apply(self.deform(p)) for p in pts]


def _port_mismatch(a, b):
    """Largest corner distance (units) between two ports."""
    return max(math.dist(a.left, b.left), math.dist(a.right, b.right))


ADAPT_TOLERANCE = 0.01 * UNITS    # corners further apart than this get an adapter piece
GAP_FILL = 0.3                    # m: open lines bridge larger gaps between chain pieces ...
GAP_SPREAD = 3.0                  # m: ... spread over the line up to this size, on a curve beyond
GAP_SPREAD_LEN = 20.0             # m each side of a joint the spreading takes


class LayoutError(Exception):
    pass


def load_layout(name):
    path = name if os.path.isfile(name) else os.path.join(LAYOUT_DIR, name + ".json")
    if not os.path.isfile(path):
        raise LayoutError("no layout %s" % name)
    spec = json.load(open(path))
    spec.setdefault("name", os.path.splitext(os.path.basename(path))[0])
    return spec


def layout_names():
    if not os.path.isdir(LAYOUT_DIR):
        return []
    return sorted(os.path.splitext(f)[0] for f in os.listdir(LAYOUT_DIR) if f.endswith(".json"))


class Builder:
    """Places a layout's pieces (see the module documentation), closes the loop, carries the
    scenery along and makes the racing lines."""

    SCENERY_RANGE = 80.0 * UNITS     # scenery further than this from its host piece is dropped
    START_AREA = 12                  # open layouts: chain pieces around the start line not used as hosts
    INTRUSION_INSET = 1.0 * UNITS    # scenery reaching this far into another piece's road is dropped

    def __init__(self, spec, lib):
        self.spec, self.lib = spec, lib
        self.objects = list(lib.objects)
        self._stretched = {}
        self.hosts = defaultdict(list)
        for k, (i, rev) in enumerate(lib.chain):
            self.hosts[i.obj].append(k)
        self.notes = []
        self.route = bool(spec.get("route", False))
        self.open = bool(spec.get("open", False))
        self.fork = None          # fork_piece.Fork of an open layout with a "fork"
        self.extra = []           # generated road objects: [(object index, Pose)]
        self.extra_polys = []     # their road outlines: [(xz array (units), y min, y max)]
        self.post_export = None   # callable(.scrm path) run after export() (route_builder.py)
        # Original pieces placed by sections: in a route, their scenery is already there.
        self.in_sections = set(k for seg in spec["segments"] if "section" in seg
                               for k in self._section_indices(seg))

    def _section_indices(self, seg):
        """Original chain indices of a "section" segment, in the original driving order (the
        range wraps past the end of the chain when the first index is the larger)."""
        a, b = seg["section"]
        n = len(self.lib.chain)
        if not (0 <= a < n and 0 <= b < n):
            raise LayoutError("section %s: the chain has %d pieces" % (seg["section"], n))
        return list(range(a, b + 1)) if a <= b else list(range(a, n)) + list(range(0, b + 1))

    # Layout -> placements -------------------------------------------------------------------

    def _segment_pieces(self, seg):
        """(piece, reversed, count, length or None) of a "piece" segment."""
        p = self.lib.by_name(seg["piece"])
        if not p.is_road:
            raise LayoutError("%s is not a road piece" % seg["piece"])
        rev = bool(seg.get("reverse", False))
        if "turn" in seg:
            if abs(p.turn_deg()) < 1.0:
                raise LayoutError("%s does not turn" % p.name)
            rev = (p.turn_deg() > 0) != (seg["turn"] == "right")
        if "climb" in seg:
            if abs(p.rise_m()) < 0.05:
                raise LayoutError("%s does not climb" % p.name)
            rev = (p.rise_m() > 0) != (seg["climb"] == "up")
        return p, rev

    def _stretched_obj(self, piece, scale):
        key = (piece.obj, round(scale, 6))
        if key not in self._stretched:
            st = Stretch(piece, scale)
            self.objects.append(st.object(self.objects[piece.obj]))
            self._stretched[key] = (len(self.objects) - 1, st)
        return self._stretched[key]

    def _host(self, piece, rev, y, use):
        """Original placement of the piece whose scenery comes along: the originals in driving
        order, in turn, preferring those at about the same height (in the original, relative
        to the start line) so that a raised road gets the scenery of a raised road."""
        hosts = self.hosts.get(piece.obj)
        if not hosts:
            return None
        if self.route:
            hosts = [k for k in hosts if k not in self.in_sections] or hosts
        if self.open:
            # Not from the original start area (grid, gantry, grandstands, MAP2's castle gate):
            # a leg's single pieces would carry them mid-route.
            n = len(self.lib.chain)
            hosts = [k for k in hosts if min(k, n - k) >= self.START_AREA] or hosts
        y0 = Pose.of(self.lib.chain[0][0]).port(self.lib.pieces[self.lib.chain[0][0].obj].ports(self.lib.chain[0][1])[0]).mid()[1]

        def entry_y(k):
            i, r = self.lib.chain[k]
            return Pose.of(i).port(self.lib.pieces[i.obj].ports(r)[0]).mid()[1] - y0
        level = [k for k in hosts if abs(entry_y(k) - y) < 3.0 * UNITS] or hosts
        key = (piece.obj, tuple(level))
        host = level[use[key] % len(level)]
        use[key] += 1
        return host

    def place(self, lengths, dth_per_piece=0.0):
        """One pass over the layout. lengths: {segment index: run length (m)} of stretched
        runs. Returns (placements, {segment index: world heading at its start}, sections)."""
        first = self.spec["segments"][0]
        if "piece" in first:
            p0, rev0 = self._segment_pieces(first)
            w = p0.ports(rev0)[0].width()
        else:
            i, rev = self.lib.chain[first["section"][0]]
            w = self.lib.pieces[i.obj].ports(rev)[0].width()
        port = Port((-w / 2, 0.0, 0.0), (w / 2, 0.0, 0.0))   # start line: at the origin, heading +z
        placed, heading, sections = [], {}, []
        use = Counter()
        self.junction = None
        for si, seg in enumerate(self.spec["segments"]):
            heading[si] = port.heading()
            if "section" in seg:
                idx = self._section_indices(seg)
                chain = [(k, self.lib.chain[k][0], self.lib.chain[k][1]) for k in idx]
                if seg.get("reverse"):
                    chain = [(k, i, not rev) for k, i, rev in reversed(chain)]
                k0, i0, rev0 = chain[0]
                start = Pose.of(i0).port(self.lib.pieces[i0.obj].ports(rev0)[0])
                if self.route and sections:
                    # A route's original sections keep their original relative placement: this
                    # one goes where the first one put the original track, and the bypass has
                    # to arrive at its entry (the junction, closed by build()).
                    g = sections[0][2]
                    if self.junction is not None:
                        raise LayoutError("a route has one bypass: original section, bypass, original section")
                    self.junction = (g.port(start), port)
                else:
                    g = Pose.onto(start, port)
                n_before = len(placed)
                for k, i, rev in chain:
                    pl = Placed(self.lib.pieces[i.obj], i.obj, Pose.of(i).then(g), rev, None, k, si)
                    placed.append(pl)
                if self.open and n_before and "section" not in self.spec["segments"][placed[n_before - 1].segment]:
                    # A library straight into a banked / cambered / wider section start: the
                    # straight twists and tapers onto the section's entry corners.
                    prev = placed[n_before - 1]
                    if _port_mismatch(prev.exit, placed[n_before].entry) > ADAPT_TOLERANCE:
                        placed[n_before - 1] = Adapted(prev, prev.entry, placed[n_before].entry, self.objects)
                sections.append((si, [k for k, _, _ in chain], g))
                # In a route the heading correction goes to the bypass pieces only.
                port = _turned(placed[-1].exit, 0.0 if self.route else dth_per_piece * len(chain))
                continue
            piece, rev = self._segment_pieces(seg)
            if seg.get("fill"):
                port = self._fill(si, seg, piece, rev, port, sections, placed, use)
                continue
            count = int(seg.get("count", 1))
            scale, obj, st = 1.0, piece.obj, None
            length = lengths.get(si, seg.get("length"))
            if length is not None:
                if abs(piece.turn_deg()) > 0.5:
                    raise LayoutError("segment %d: only straight pieces take a length" % si)
                unit = piece.length_m()
                count = max(1, int(round(length / unit)))
                scale = length / (count * unit)
                if not 0.7 <= scale <= 1.4:
                    raise LayoutError("segment %d: %.1f m of %s needs a stretch of %.2f" % (si, length, piece.name, scale))
                if abs(scale - 1.0) > 1e-4:
                    obj, st = self._stretched_obj(piece, scale)
                else:
                    scale = 1.0
            for n_piece in range(count):
                host = self._host(piece, rev, port.mid()[1], use)
                e = piece.entry if st is None else st.port(piece.entry)
                x = piece.exit if st is None else st.port(piece.exit)
                local_entry = Port(x.right, x.left) if rev else e
                pose = Pose.onto(local_entry, port)
                pl = Placed(piece, obj, pose, rev, st, host, si)
                if self.open and n_piece == 0 and placed and "section" in self.spec["segments"][placed[-1].segment] and \
                        _port_mismatch(pl.entry, port) > ADAPT_TOLERANCE:
                    # Out of a banked / cambered / wider section end: the first straight twists
                    # and tapers from the section's exit corners to its own level exit.
                    pl = Adapted(pl, port, pl.exit, self.objects)
                placed.append(pl)
                port = _turned(pl.exit, dth_per_piece)
        return placed, heading, sections

    def _fill(self, si, seg, piece, rev, port, sections, placed, use):
        """A "fill" segment of a route: straight pieces laid along the exact line from the
        current port to the entry of the next (original) section, as the original tracks
        place their straights (positions on the line, piece axis along it). Needed where a
        bypass is one straight: there is no second direction to stretch along, and pieces
        chained port to port follow their slightly skewed ends (MAPn straights sit at 510/2048
        of a turn, not 512)."""
        segs = self.spec["segments"]
        if not (self.route and sections and si + 1 < len(segs) and "section" in segs[si + 1]):
            raise LayoutError("segment %d: \"fill\" needs a route, an original section before it "
                              "and one right after it" % si)
        if abs(piece.turn_deg()) > 0.5 or abs(piece.rise_m()) > 0.05:
            raise LayoutError("segment %d: only level straight pieces can fill" % si)
        k = self._section_indices(segs[si + 1])[0]
        i, r = self.lib.chain[k]
        target = Pose.of(i).then(sections[0][2]).port(self.lib.pieces[i.obj].ports(r)[0])
        a, b = port.mid(), target.mid()
        if abs(b[1] - a[1]) > 0.05 * UNITS:
            raise LayoutError("segment %d: the fill would have to climb %.2f m" % (si, (b[1] - a[1]) / UNITS))
        L = math.hypot(b[0] - a[0], b[2] - a[2])
        unit = piece.length_m() * UNITS
        count = max(1, int(round(L / unit)))
        scale = L / (count * unit)
        if not 0.7 <= scale <= 1.4:
            raise LayoutError("segment %d: %.1f m to fill with %s needs a stretch of %.2f" % (si, L / UNITS, piece.name, scale))
        obj, st = piece.obj, None
        if abs(scale - 1.0) > 1e-4:
            obj, st = self._stretched_obj(piece, scale)
        e = piece.entry if st is None else st.port(piece.entry)
        x = piece.exit if st is None else st.port(piece.exit)
        la, lb = (x.mid(), e.mid()) if rev else (e.mid(), x.mid())
        for n in range(count):
            wa = tuple(a[c] + (b[c] - a[c]) * n / count for c in range(3))
            wb = tuple(a[c] + (b[c] - a[c]) * (n + 1) / count for c in range(3))
            th = math.atan2(wb[2] - wa[2], wb[0] - wa[0]) - math.atan2(lb[2] - la[2], lb[0] - la[0])
            m = Pose(th).apply(la)
            pose = Pose(th, (wa[0] - m[0], wa[1] - m[1], wa[2] - m[2]))
            pl = Placed(piece, obj, pose, rev, st, self._host(piece, rev, wa[1], use), si)
            placed.append(pl)
        return placed[-1].exit

    def build(self):
        """Places the layout and closes the loop. Sets self.placed, self.sections."""
        segs = self.spec["segments"]
        stretch = [k for k, s in enumerate(segs) if s.get("stretch")]
        lengths = {}
        for k in stretch:
            p, _ = self._segment_pieces(segs[k])
            lengths[k] = float(segs[k].get("length", segs[k].get("count", 1) * p.length_m()))
        if self.route:
            self._check_route_spec()
        if self.open:
            self._build_open(stretch)
            return
        dth = 0.0
        for it in range(4):
            placed, heading, sections = self.place({k: v for k, v in lengths.items()}, dth)
            start, end = self._closing_ports(placed)
            err_th = _wrap(end.heading() - start.heading())
            if it == 0 and abs(err_th) > math.radians(3.0):
                raise LayoutError("the loop does not close: %.1f deg of heading left over" % math.degrees(err_th))
            joints = self._free_joints(placed)
            if joints:
                dth -= err_th / joints
            sm, em = start.mid(), end.mid()
            ex, ez = sm[0] - em[0], sm[2] - em[2]
            if len(stretch) == 2:
                (i, j) = stretch
                di = (math.cos(heading[i]), math.sin(heading[i]))
                dj = (math.cos(heading[j]), math.sin(heading[j]))
                det = di[0] * dj[1] - di[1] * dj[0]
                if abs(det) < 0.2:
                    raise LayoutError("stretched segments %d and %d are (nearly) parallel" % (i, j))
                a = (ex * dj[1] - ez * dj[0]) / det
                b = (di[0] * ez - di[1] * ex) / det
                lengths[i] += a / UNITS
                lengths[j] += b / UNITS
            elif stretch:
                raise LayoutError("\"stretch\" needs exactly two straight segments")
        placed, heading, sections = self.place(lengths, dth)
        start, end = self._closing_ports(placed)
        gap = max(math.dist(start.left, end.left), math.dist(start.right, end.right)) / UNITS
        self.closure = (gap, math.degrees(_wrap(end.heading() - start.heading())),
                        (end.mid()[1] - start.mid()[1]) / UNITS)
        mid_gap = math.dist(start.mid(), end.mid()) / UNITS
        # A route meets original pieces, whose own joints along a straight are up to 0.1 m off
        # at the corners (the originals sit at 510/2048 of a turn, on an axis-aligned line).
        corner_tol = 0.15 if self.route else 0.05
        if gap > corner_tol or mid_gap > 0.05 or abs(self.closure[2]) > 0.05:
            raise LayoutError("%s: corners %.2f m apart, height step %.2f m" % (
                "the bypass does not reach the original line" if self.route else "the loop does not close",
                gap, self.closure[2]))
        self.placed, self.sections, self.lengths = placed, sections, lengths
        self.notes.append("%d road pieces, closed within %.1f mm (yaw spread %.3f deg)%s" % (
            len(placed), gap * 1000, math.degrees(dth * self._free_joints(placed)),
            "".join(", segment %d: %.1f m" % (k, v) for k, v in sorted(lengths.items()))))
        if self.route:
            self.notes.append("route: bypass of %d pieces rejoins the original line, corners within %.1f mm" % (
                sum(1 for pl in placed if "section" not in segs[pl.segment]), gap * 1000))
        self._check_overlaps()
        self._scenery()

    def _build_open(self, stretch):
        """Open layout: pieces chained from the start port, no closure; then the fork."""
        if stretch or self.route:
            raise LayoutError("an open layout has no \"stretch\" segments and is not a route")
        placed, heading, sections = self.place({}, 0.0)
        self.placed, self.sections, self.lengths = placed, sections, {}
        self.closure = None
        end = placed[-1].exit
        m = end.mid()
        self.notes.append("%d road pieces, open: end at (%.1f, %.1f, %.1f) m, heading %+.1f deg, width %.1f m" % (
            len(placed), m[0] / UNITS, m[1] / UNITS, m[2] / UNITS,
            math.degrees(_wrap(end.heading() - math.pi / 2)), end.width() / UNITS))
        if abs(end.tilt()) > 0.05 * UNITS and self.spec.get("fork"):
            raise LayoutError("a fork needs a level road: the last piece ends %.2f m tilted" % (end.tilt() / UNITS))
        if self.spec.get("fork"):
            import fork_piece
            self.fork = fork_piece.Fork(self, self.spec["fork"])
            self.fork.build()
            self.notes += self.fork.notes
        self._check_overlaps()
        self._scenery()

    def _closing_ports(self, placed):
        """(where the road must arrive, where it arrives): the start line and the end of the
        last piece, or in a route the entry of the original section after the bypass and the
        end of the bypass (the route's sections close the loop as the original does)."""
        if self.route:
            if self.junction is None:
                raise LayoutError("a route needs a bypass between two original sections")
            return self.junction
        return placed[0].entry, placed[-1].exit

    def _check_route_spec(self):
        """A route: an original section first and last, the last one ending where the first
        begins in the original chain (the loop closes as the original), driven forward."""
        segs = self.spec["segments"]
        if "section" not in segs[0] or "section" not in segs[-1]:
            raise LayoutError("a route starts and ends with an original section")
        if any(s.get("reverse") for s in segs if "section" in s):
            raise LayoutError("a route drives its original sections forward")
        n = len(self.lib.chain)
        first, last = self._section_indices(segs[0])[0], self._section_indices(segs[-1])[-1]
        if (last + 1) % n != first:
            raise LayoutError("a route's last section must end where the first one begins (chain %d -> %d)" % (last, first))

    def _free_joints(self, placed):
        """Joints that take a share of the heading correction: every piece, or in a route
        only the bypass pieces (the original sections stay rigid, fills are pinned)."""
        if not self.route:
            return len(placed)
        segs = self.spec["segments"]
        return sum(1 for pl in placed if "section" not in segs[pl.segment] and not segs[pl.segment].get("fill"))

    def _check_overlaps(self):
        """Road pieces of the layout overlapping each other at a similar height (not counting
        neighbours): a layout error unless they cross at least 5 m apart in height."""
        cl = self.centreline(step=2.0 * UNITS)
        polys = [np.array([(p[0], p[2]) for p in pl.outline()]) for pl in self.placed]
        ys = [np.mean([p[1] for p in pl.outline()]) for pl in self.placed]
        n = len(self.placed)
        bad, crossed = set(), set()
        for j, pl in enumerate(self.placed):
            poly = polys[j]
            lo, hi = poly.min(axis=0), poly.max(axis=0)
            sel = (cl["x"] > lo[0]) & (cl["x"] < hi[0]) & (cl["z"] > lo[1]) & (cl["z"] < hi[1])
            idx = np.nonzero(sel)[0]
            if not len(idx):
                continue
            own = cl["piece"][idx]
            d = np.abs(own - j) if self.open else np.minimum((own - j) % n, (j - own) % n)
            idx = idx[d > 1]
            if not len(idx):
                continue
            inside = points_in_polygon(cl["x"][idx], cl["z"][idx], [tuple(q) for q in poly])
            near = np.abs(cl["y"][idx] - ys[j]) < 5.0 * UNITS
            if (inside & near).any():
                bad.add(j)
            elif inside.any():
                crossed.add(j)
        name = lambda j: "%d (%s, segment %d)" % (j, self.placed[j].piece.name, self.placed[j].segment)
        if bad:
            raise LayoutError("road pieces overlap: %s" % ", ".join(name(j) for j in sorted(bad)))
        if crossed and not self.spec.get("crossings"):
            raise LayoutError("road crosses over or under itself at %s (set \"crossings\": true if meant)" %
                              ", ".join(name(j) for j in sorted(crossed)))

    # Scenery ---------------------------------------------------------------------------------

    def _vertices(self, obj):
        if not hasattr(self, "_vcache"):
            self._vcache = {}
        if obj not in self._vcache:
            pts = []
            for b in self.objects[obj].lods[0]:
                bp = b.position
                pts += [(v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]) for v in b.vertices]
            self._vcache[obj] = np.array(pts, float).reshape(-1, 3)
        return self._vcache[obj]

    def _scenery(self):
        """Scenery of every host piece, moved with it: [(instance, pose, placement index)]."""
        if self.spec.get("scenery", "original") == "none":
            self.scenery, self.dropped = [], []
            return
        # Candidates (instance, pose, placement index, near a cut): scenery near a cut (the
        # first and last pieces of a section, the hosts of single pieces) may have lost the
        # ground it stands on, which _unsupported() tests.
        cands = []
        for k, (si, chain_idx, g) in enumerate(self.sections):
            if self.spec["segments"][si].get("scenery", True) is False:
                continue
            first = next(n for n, pl in enumerate(self.placed) if pl.segment == si)
            for off, ci in enumerate(chain_idx):
                edge = off < self.SUPPORT_EDGE or off >= len(chain_idx) - self.SUPPORT_EDGE
                for s in self.lib.attached.get(ci, ()):
                    cands.append((s, Pose.of(s).then(g), first + off, edge))
        for n, pl in enumerate(self.placed):
            seg = self.spec["segments"][pl.segment]
            if "section" in seg or pl.host is None or seg.get("scenery", True) is False:
                continue
            hi = self.lib.chain[pl.host][0]
            inv = Pose.of(hi).inverse()
            for s in self.lib.attached.get(pl.host, ()):
                if math.hypot(s.x - hi.x, s.z - hi.z) > self.SCENERY_RANGE:
                    continue
                # A route's bypass takes only the trackside scenery of its hosts: their
                # landmarks stay where they are (bypassed hosts) or are there already.
                if self.route and not self._trackside(s, [pl.host]):
                    continue
                # Open layouts: a single piece does not carry what spans its host's road (gates,
                # gantries, banners, bridges): landmarks of their place, not of a plain straight.
                if self.open and self._spans(s, Pose.of(s), [self._outline_original(pl.host)]):
                    continue
                rel = Pose.of(s).then(inv)
                if pl.stretch is not None:
                    rel = Pose(rel.th, pl.stretch.point(rel.t))
                cands.append((s, rel.then(pl.pose), n, True))
        if self.route:
            cands += [c + (False,) for c in self._bypassed_scenery()]
        # Scenery left out by name ("drop_scenery": block name patterns, e.g. palms on a leg
        # whose region has none).
        patterns = [p.lower() for p in self.spec.get("drop_scenery", [])]
        named = []
        if patterns:
            import fnmatch
            kept = []
            for c in cands:
                lods = self.objects[c[0].obj].lods[0]
                name = lods[0].name.lower() if lods else ""
                (named if any(fnmatch.fnmatchcase(name, p) for p in patterns) else kept).append(c)
            cands = kept
        # Intrusions into the road of another piece.
        polys = []
        for pl in self.placed:
            o = pl.outline()
            polys.append((np.array([(p[0], p[2]) for p in o]), min(p[1] for p in o), max(p[1] for p in o)))
        polys += self.extra_polys   # generated road (fork): no host of its own
        boxes = np.array([(p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()) for p, _, _ in polys])
        keep, drop = [], []
        for s, pose, host, edge in cands:
            v = self._vertices(s.obj)
            if not len(v):
                continue
            x, z = _rot(v[:, 0], v[:, 2], pose.th)
            x, z, y = x + pose.t[0], z + pose.t[2], v[:, 1] + pose.t[1]
            near = np.nonzero((boxes[:, 0] < x.max()) & (boxes[:, 2] > x.min()) &
                              (boxes[:, 1] < z.max()) & (boxes[:, 3] > z.min()))[0]
            hit = False
            for j in near:
                if j == host:
                    continue
                poly, y0, y1 = polys[j]
                sel = (y > y0 - 0.5 * UNITS) & (y < y1 + 4.5 * UNITS)
                if not sel.any():
                    continue
                px, pz = x[sel], z[sel]
                inside = points_in_polygon(px, pz, [tuple(q) for q in poly])
                if inside.any() and (_edge_distance(px[inside], pz[inside], poly) > self.INTRUSION_INSET).any():
                    hit = True
                    break
            (drop if hit else keep).append((s, pose, host, edge))
        floating = self._unsupported(keep, polys) if self.open else set()
        self.unsupported = [keep[k][:3] for k in sorted(floating)]
        self.named_out = [c[:3] for c in named]
        self.scenery = [c[:3] for k, c in enumerate(keep) if k not in floating]
        self.dropped = [c[:3] for c in drop]
        self.notes.append("scenery: %d placements carried along, %d dropped (on another piece's road)%s%s" % (
            len(self.scenery), len(drop),
            ", %d without ground (cut off)" % len(floating) if floating else "",
            ", %d left out by name" % len(named) if named else ""))

    # Scenery support: a placement near a cut whose base has no surface under it (its hill, rock
    # or terrain tile belonged to an original piece that was not taken) would float, e.g. trees
    # carried with a single piece's host. Objects larger than SUPPORT_MAX_RADIUS (hills,
    # backdrops, the sea) are ground themselves and are not tested.
    SUPPORT_EDGE = 8                     # pieces at each end of a section whose scenery is tested
    SUPPORT_MAX_RADIUS = 30.0 * UNITS
    SUPPORT_MIN_HEIGHT = 2.5 * UNITS     # flatter objects are ground themselves
    SUPPORT_RAISED = 1.5 * UNITS         # only bases this far above the nearest road can float
    SUPPORT_BELOW = 1.2 * UNITS          # a surface this far below the base still holds it
    SUPPORT_ABOVE = 4.0 * UNITS          # bases sunk into the ground (or a wall top) this deep are fine

    def _object_tris(self, obj):
        """Triangles of an object's first LOD (all blocks), object space (n, 3, 3)."""
        if not hasattr(self, "_tcache"):
            self._tcache = {}
        if obj not in self._tcache:
            tris = []
            for blk in self.objects[obj].lods[0]:
                bp = blk.position
                vs = [(v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]) for v in blk.vertices]
                for f in blk.faces:
                    ids = f.indices
                    for t in range(1, len(ids) - 1):
                        tris.append((vs[ids[0]], vs[ids[t]], vs[ids[t + 1]]))
            self._tcache[obj] = np.array(tris, float).reshape(-1, 3, 3)
        return self._tcache[obj]

    def _placed_tris(self, obj, pose):
        t = self._object_tris(obj)
        if not len(t):
            return t
        x, z = _rot(t[:, :, 0], t[:, :, 2], pose.th)
        return np.stack([x + pose.t[0], t[:, :, 1] + pose.t[1], z + pose.t[2]], 2)

    def _spans(self, s, pose, outlines):
        """True when instance s at pose reaches over one of the road outlines (xz arrays) more
        than 2.5 m above the road: a gate, gantry, banner or bridge."""
        v = self._vertices(s.obj)
        if not len(v):
            return False
        x, z = _rot(v[:, 0], v[:, 2], pose.th)
        x, z, y = x + pose.t[0], z + pose.t[2], v[:, 1] + pose.t[1]
        for o in outlines:
            poly = o[0] if isinstance(o, tuple) else o
            if x.max() < poly[:, 0].min() or x.min() > poly[:, 0].max() or z.max() < poly[:, 1].min() or z.min() > poly[:, 1].max():
                continue
            inside = points_in_polygon(x, z, [tuple(q) for q in poly])
            y_road = o[2] if isinstance(o, tuple) else None
            if inside.any() and (y_road is None or (y[inside] > y_road + 2.5 * UNITS).any()):
                return True
        return False

    def _unsupported(self, keep, road_polys):
        """Indices into keep [(instance, pose, host, near a cut)] of the placements near a cut
        with no surface of the leg (its pieces, the fork, the other scenery) under their base."""
        mids = np.array([pl.entry.mid() for pl in self.placed] + [self.placed[-1].exit.mid()])

        def floating_candidate(s, pose):
            # Standing (not flat: verge tiles and ground patches are ground themselves), not too
            # large, and raised above the road next to it (a base at road level reads as
            # standing on the verge even without a tile under it).
            v = self._vertices(s.obj)
            if not len(v) or self.objects[s.obj].radius >= self.SUPPORT_MAX_RADIUS:
                return False
            if v[:, 1].max() - v[:, 1].min() < self.SUPPORT_MIN_HEIGHT:
                return False
            x, z = _rot(v[:, 0], v[:, 2], pose.th)
            cx, cz = x.mean() + pose.t[0], z.mean() + pose.t[2]
            j = int(np.argmin(np.hypot(mids[:, 0] - cx, mids[:, 2] - cz)))
            return v[:, 1].min() + pose.t[1] > mids[j, 1] + self.SUPPORT_RAISED
        test = [k for k, c in enumerate(keep) if c[3] and floating_candidate(c[0], c[1]) and
                not self._spans(c[0], c[1], road_polys)]
        if not test:
            return set()
        chunks, owner = [], []
        for pl in self.placed:
            chunks.append(self._placed_tris(pl.obj, pl.pose))
            owner.append(np.full(len(chunks[-1]), -1))
        for obj, pose in self.extra:
            chunks.append(self._placed_tris(obj, pose))
            owner.append(np.full(len(chunks[-1]), -1))
        for k, (s, pose, _, _) in enumerate(keep):
            chunks.append(self._placed_tris(s.obj, pose))
            owner.append(np.full(len(chunks[-1]), k))
        ALL = np.concatenate([c for c in chunks if len(c)])
        all_own = np.concatenate([o for o, c in zip(owner, chunks) if len(c)])
        cell = 32.0 * UNITS

        def index(T):
            lo = np.floor(T[:, :, [0, 2]].min(axis=1) / cell).astype(np.int64)
            hi = np.floor(T[:, :, [0, 2]].max(axis=1) / cell).astype(np.int64)
            grid = defaultdict(list)
            for i in range(len(T)):
                for cx in range(lo[i, 0], hi[i, 0] + 1):
                    for cz in range(lo[i, 1], hi[i, 1] + 1):
                        grid[(cx, cz)].append(i)
            return grid
        # Footing: upward-ish surfaces only (a wall gives none). Sight: everything blocks.
        nrm = np.cross(ALL[:, 1] - ALL[:, 0], ALL[:, 2] - ALL[:, 0])
        flat = np.abs(nrm[:, 1]) > 0.3 * (np.linalg.norm(nrm, axis=1) + 1e-9)
        T, own = ALL[flat], all_own[flat]
        grid = index(T)
        sight = index(ALL)
        eyes_path = self.open_path(None, step=4.0 * UNITS)
        out = set()
        for k in test:
            s, pose = keep[k][0], keep[k][1]
            v = self._vertices(s.obj)
            if not len(v):
                continue
            x, z = _rot(v[:, 0], v[:, 2], pose.th)
            x, z, y = x + pose.t[0], z + pose.t[2], v[:, 1] + pose.t[1]
            base = y.min()
            foot = y < base + 0.5 * UNITS
            fx, fz = x[foot], z[foot]
            cxm, czm = fx.mean(), fz.mean()
            probes = [(cxm, czm)] + [(cxm + f * (px - cxm), czm + f * (pz - czm)) for f in (0.7, 0.95)
                                     for px, pz in ((fx.min(), czm), (fx.max(), czm), (cxm, fz.min()), (cxm, fz.max()))]
            held = False
            for px, pz in probes:
                ids = grid.get((int(math.floor(px / cell)), int(math.floor(pz / cell))), ())
                if not ids:
                    continue
                ids = np.array(ids)
                ids = ids[own[ids] != k]
                if not len(ids):
                    continue
                t = T[ids]
                ax, az = t[:, 0, 0], t[:, 0, 2]
                bx, bz = t[:, 1, 0] - ax, t[:, 1, 2] - az
                cx_, cz_ = t[:, 2, 0] - ax, t[:, 2, 2] - az
                qx, qz = px - ax, pz - az
                den = bx * cz_ - bz * cx_
                ok = np.abs(den) > 1e-6
                with np.errstate(divide="ignore", invalid="ignore"):
                    u = (qx * cz_ - qz * cx_) / den
                    w = (bx * qz - bz * qx) / den
                inside = ok & (u >= -1e-6) & (w >= -1e-6) & (u + w <= 1 + 1e-6)
                if not inside.any():
                    continue
                ti = t[inside]
                h = ti[:, 0, 1] + u[inside] * (ti[:, 1, 1] - ti[:, 0, 1]) + w[inside] * (ti[:, 2, 1] - ti[:, 0, 1])
                if ((h >= base - self.SUPPORT_BELOW) & (h <= base + self.SUPPORT_ABOVE)).any():
                    held = True
                    break
            if not held and self._seen(k, (cxm, base + 0.3 * UNITS, czm), eyes_path, ALL, all_own, sight, cell):
                out.add(k)
        return out

    def _seen(self, k, target, path, T, own, grid, cell):
        """True when the point `target` (the base of placement k) is in plain view from the
        road before it: chase-camera height on the centre line 40..160 m before the nearest
        point, and, near the leg's start, on the approach behind the start (the arm before
        the seam runs straight back along -z)."""
        tx, ty, tz = target
        d = np.hypot(path["x"] - tx, path["z"] - tz)
        j = int(np.argmin(d))
        s0 = path["s"][j]
        eyes = []
        for back in (40.0, 90.0, 160.0):
            s = s0 - back * UNITS
            if s >= 0:
                i = int(np.argmin(np.abs(path["s"] - s)))
                eyes.append((path["x"][i], path["y"][i] + 2.6 * UNITS, path["z"][i]))
            else:
                y0 = path["y"][0]
                eyes.append((0.0, y0 + 2.6 * UNITS, s))       # on the arm, behind the start
        a = np.array(target, float)
        for e in eyes:
            e = np.array(e, float)
            dvec = a - e
            n = max(2, int(np.hypot(dvec[0], dvec[2]) / (0.5 * cell)) + 2)
            cells = set()
            for f in np.linspace(0.0, 1.0, n):
                q = e + dvec * f
                cells.add((int(math.floor(q[0] / cell)), int(math.floor(q[2] / cell))))
            ids = sorted(set(i for c in cells for i in grid.get(c, ())))
            if not ids:
                return True
            ids = np.array(ids)
            ids = ids[own[ids] != k]
            t = T[ids]
            e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
            pv = np.cross(dvec[None, :], e2)
            det = (e1 * pv).sum(1)
            ok = np.abs(det) > 1e-9
            inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
            sv = e[None, :] - t[:, 0]
            u = (sv * pv).sum(1) * inv
            qv = np.cross(sv, e1)
            v = (dvec[None, :] * qv).sum(1) * inv
            tt = (e2 * qv).sum(1) * inv
            hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (tt > 1e-3) & (tt < 0.995)
            if not hit.any():
                return True
        return False

    # Route: scenery this close to a road lines it (verges, walls, barriers, signs, and the
    # cliffs of MAP6's canyon, further out but within this reach): it goes with the road, bypassed
    # or carried.
    ROUTE_TRACKSIDE = 25.0 * UNITS

    def _outline_original(self, k):
        """Outline of original chain piece k where it sits in the original track (xz array)."""
        if not hasattr(self, "_ocache"):
            self._ocache = {}
        if k not in self._ocache:
            i, _ = self.lib.chain[k]
            pose = Pose.of(i)
            self._ocache[k] = np.array([(q[0], q[2]) for q in (pose.apply(c) for c in self.lib.pieces[i.obj].sides)])
        return self._ocache[k]

    def _trackside(self, s, chain_idx):
        """True when scenery instance s (original placement) comes within ROUTE_TRACKSIDE of
        the road of one of the original chain pieces chain_idx."""
        v = self._vertices(s.obj)
        if not len(v):
            return False
        pose = Pose.of(s)
        x, z = _rot(v[:, 0], v[:, 2], pose.th)
        x, z = x + pose.t[0], z + pose.t[2]
        r = self.ROUTE_TRACKSIDE
        for k in chain_idx:
            poly = self._outline_original(k)
            if (x.min() > poly[:, 0].max() + r or x.max() < poly[:, 0].min() - r or
                    z.min() > poly[:, 1].max() + r or z.max() < poly[:, 1].min() - r):
                continue
            if points_in_polygon(x, z, [tuple(q) for q in poly]).any() or (_edge_distance(x, z, poly) < r).any():
                return True
        return False

    def _bypassed_scenery(self):
        """Route: the scenery of the bypassed original pieces stays where it was (buildings,
        trees, backdrop), except what stands along the bypassed road itself (trackside), which
        would line an empty strip. Returns candidates [(instance, pose, None)]; the intrusion
        test still applies."""
        g0 = self.sections[0][2]
        gone = [k for k in range(len(self.lib.chain)) if k not in self.in_sections]
        out, near = [], 0
        for k in gone:
            for s in self.lib.attached.get(k, ()):
                if self._trackside(s, gone):
                    near += 1
                else:
                    out.append((s, Pose.of(s).then(g0), None))
        self.notes.append("route: %d original pieces bypassed; of their scenery %d placements stay, "
                          "%d trackside ones go" % (len(gone), len(out), near))
        return out

    # Racing lines ----------------------------------------------------------------------------

    def centreline(self, step=1.0 * UNITS):
        """Dense centre line through the placed pieces (Hermite curves between the port mid
        points along the port headings): arrays x, y, z, half width, tilt (right minus left
        height per unit across), piece index, distance from the start line (units)."""
        xs, ys, zs, hw, tl, pc = [], [], [], [], [], []
        for n, pl in enumerate(self.placed):
            a, b = pl.entry, pl.exit
            pa, pb = a.mid(), b.mid()
            ln = math.hypot(pb[0] - pa[0], pb[2] - pa[2])
            ha, hb = a.heading(), b.heading()
            ta = (math.cos(ha) * ln, math.sin(ha) * ln)
            tb = (math.cos(hb) * ln, math.sin(hb) * ln)
            m = max(2, int(math.ceil(ln / step)))
            for k in range(m):
                t = k / m
                h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
                xs.append(h00 * pa[0] + h10 * ta[0] + h01 * pb[0] + h11 * tb[0])
                zs.append(h00 * pa[2] + h10 * ta[1] + h01 * pb[2] + h11 * tb[1])
                ys.append(pa[1] + (pb[1] - pa[1]) * t)
                hw.append(0.5 * (a.width() + (b.width() - a.width()) * t))
                tl.append(((a.tilt() / a.width()) * (1 - t) + (b.tilt() / b.width()) * t))
                pc.append(n)
        x, z = np.array(xs), np.array(zs)
        d = np.hypot(np.diff(x, append=x[:1]), np.diff(z, append=z[:1]))
        return {"x": x, "y": np.array(ys), "z": z, "half": np.array(hw), "tilt": np.array(tl),
                "piece": np.array(pc), "s": np.concatenate([[0.0], np.cumsum(d)[:-1]]), "length": float(d.sum())}

    @staticmethod
    def min_curvature(x, z, nx, nz, lo, hi, smooth=1e-5):
        """Lateral offsets e (along the right normals) of the minimum-curvature closed line
        within [lo, hi]: least squares on the second differences, with an active set for
        the bounds (points pushed past a bound are pinned there and the rest re-solved).
        Works in metres; `smooth` (per square metre of offset) only keeps it well posed."""
        x, z, lo, hi = x / UNITS, z / UNITS, lo / UNITS, hi / UNITS
        n = len(x)
        I = np.eye(n)
        D2 = np.roll(I, -1, axis=1) - 2 * I + np.roll(I, 1, axis=1)
        Ax, Az = D2 * nx[None, :], D2 * nz[None, :]
        H = Ax.T @ Ax + Az.T @ Az + smooth * I
        g = -(Ax.T @ (D2 @ x) + Az.T @ (D2 @ z))
        fixed = np.zeros(n, bool)
        e = np.zeros(n)
        for _ in range(60):
            free = ~fixed
            rhs = g[free] - H[np.ix_(free, fixed)] @ e[fixed]
            e[free] = np.linalg.solve(H[np.ix_(free, free)], rhs)
            over = free & ((e < lo - 1e-6) | (e > hi + 1e-6))
            if not over.any():
                break
            e[over] = np.clip(e[over], lo[over], hi[over])
            fixed |= over
        return np.clip(e, lo, hi) * UNITS

    def ideal_line(self):
        """(coarse centre line with right normals nx, nz, minimum-curvature offsets)."""
        coarse = self.centreline(step=4.0 * UNITS)
        hx = np.gradient(np.r_[coarse["x"][-2:], coarse["x"], coarse["x"][:2]])[2:-2]
        hz = np.gradient(np.r_[coarse["z"][-2:], coarse["z"], coarse["z"][:2]])[2:-2]
        hn = np.hypot(hx, hz)
        coarse["nx"], coarse["nz"] = hz / hn, -hx / hn     # right = up x forward (left-handed)
        margin = float(self.spec.get("grid", {}).get("margin", 3.5)) * UNITS
        e = self.min_curvature(coarse["x"], coarse["z"], coarse["nx"], coarse["nz"],
                               -coarse["half"] + margin, coarse["half"] - margin)
        return coarse, e

    def racing_lines(self, road, cars=10):
        """Racing lines (metres, with the exporter's heights and bank): a minimum-curvature
        line, varied per car, each starting from its grid slot behind the start line."""
        grid = self.spec.get("grid", {})
        coarse, e = self.ideal_line()
        dense = self.centreline(step=1.0 * UNITS)
        L = coarse["length"]
        # Per car: a share of the ideal line plus a sideways offset, kept on the road.
        share = [1.0, 0.9, 0.8, 1.0, 0.85, 0.95, 0.75, 0.9, 1.0, 0.8]
        shift = [0.0, 1.0, -1.0, 1.8, -1.8, 0.6, -0.6, 2.4, -2.4, 0.0]
        front = float(grid.get("front", 4.0)) * UNITS        # front row behind the start line
        row = float(grid.get("row", 12.5)) * UNITS
        col = float(grid.get("column", 0.25))                # slot offset, share of the road width
        ramp_out, ramp_in = 160.0 * UNITS, 90.0 * UNITS
        s = coarse["s"]
        out = []
        for k in range(cars):
            ek = share[k % 10] * e + shift[k % 10] * UNITS
            s_slot = (L - front - (k // 2) * row) % L
            j = int(np.argmin(np.abs(s - s_slot)))
            slot = (-1 if k % 2 == 0 else 1) * col * 2 * coarse["half"][j]
            fwd = (s - s_slot) % L
            back = (s_slot - s) % L
            w = np.maximum(_ease(1.0 - fwd / ramp_out), _ease(1.0 - back / ramp_in))
            ek = ek + (slot - ek[j]) * w
            ek = np.clip(ek, -coarse["half"] + 2.0 * UNITS, coarse["half"] - 2.0 * UNITS)
            # Dense line: offsets interpolated along the centre line, starting at the slot.
            ed = np.interp(dense["s"], np.r_[s, L], np.r_[ek, ek[0]])
            dx, dz = np.gradient(np.r_[dense["x"][-2:], dense["x"], dense["x"][:2]])[2:-2], \
                np.gradient(np.r_[dense["z"][-2:], dense["z"], dense["z"][:2]])[2:-2]
            dn = np.hypot(dx, dz)
            px = dense["x"] + ed * dz / dn
            pz = dense["z"] + ed * -dx / dn
            py = dense["y"] + ed * dense["tilt"]
            j0 = int(np.argmin(np.abs(dense["s"] - s_slot)))
            order = (np.arange(len(px)) + j0) % len(px)
            out.append(_heights_and_bank(px[order], pz[order], py[order], road))
        return out

    # Open layouts: reference line and racing lines --------------------------------------------

    def open_path(self, arm=None, step=1.0 * UNITS):
        """Dense reference line of an open layout from the start port to the end of the last
        piece or, with a fork, on to the end of arm "left" / "right": arrays x, y, z, nx, nz
        (right normal), lo, hi (offsets of the left / right drivable edges along the normal,
        units), tilt (height change per unit to the right), s (units from the start); "fork_s"
        (where the fork begins, units) and "length"."""
        xs, ys, zs, hw, tl = [], [], [], [], []
        bands = []    # (first sample, last sample + 1, lo, hi): sections on a reference line
        small = []    # (sample index, sideways jump (units)) of joints slightly out of line
        prev = None
        ref = getattr(self.lib, "ref", None)
        sec_g = {si: g for si, _, g in self.sections} if ref is not None else {}
        j, n_placed = 0, len(self.placed)
        while j < n_placed:
            pl = self.placed[j]
            gap = math.dist(prev.mid(), pl.entry.mid()) if prev is not None else 0.0
            if gap > GAP_SPREAD * UNITS:
                # A gap in the chain of an original section: a corner or junction tile the port
                # analysis does not take for a road piece (Screamer 2's street corners, Rally
                # hairpin tiles) lies there, carried along as the section's own scenery. The
                # line runs through it on a curve from the exit before to the entry after.
                self._gap_curve(prev, pl.entry, step, xs, ys, zs, hw, tl)
            elif gap > GAP_FILL * UNITS:
                # A joint of the original layout a little out of line (Screamer 1 MAP2 / MAP6:
                # sideways, more than GAP_FILL and less than GAP_SPREAD): spread over the line
                # around it (below), not a kink.
                small.append((len(xs), (pl.entry.mid()[0] - prev.mid()[0], pl.entry.mid()[2] - prev.mid()[2])))
            if pl.segment in sec_g:
                # An original section of a source with its own reference line (Screamer 2,
                # Rally: tools/world_sources.RefLine): the line follows it.
                k = j
                while k + 1 < n_placed and self.placed[k + 1].segment == pl.segment:
                    k += 1
                first = len(xs)
                lo_b, hi_b = self._ref_samples(ref, sec_g[pl.segment], self.placed[j:k + 1],
                                               bool(self.spec["segments"][pl.segment].get("reverse")), step,
                                               xs, ys, zs, hw, tl)
                bands.append((first, len(xs), lo_b, hi_b))
                prev = self.placed[k].exit
                j = k + 1
                continue
            prev = pl.exit
            j += 1
            a, b = pl.entry, pl.exit
            pa, pb = a.mid(), b.mid()
            ln = math.hypot(pb[0] - pa[0], pb[2] - pa[2])
            ha, hb = a.heading(), b.heading()
            ta = (math.cos(ha) * ln, math.sin(ha) * ln)
            tb = (math.cos(hb) * ln, math.sin(hb) * ln)
            m = max(2, int(math.ceil(ln / step)))
            for k in range(m):
                t = k / m
                h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
                xs.append(h00 * pa[0] + h10 * ta[0] + h01 * pb[0] + h11 * tb[0])
                zs.append(h00 * pa[2] + h10 * ta[1] + h01 * pb[2] + h11 * tb[1])
                ys.append(pa[1] + (pb[1] - pa[1]) * t)
                hw.append(0.5 * (a.width() + (b.width() - a.width()) * t))
                tl.append(((a.tilt() / a.width()) * (1 - t) + (b.tilt() / b.width()) * t))
        last = self.placed[-1].exit
        n_road = len(xs)
        fork = None
        if arm is None or self.fork is None:
            m = last.mid()
            xs.append(m[0])
            ys.append(m[1])
            zs.append(m[2])
            hw.append(last.width() / 2)
            tl.append(last.tilt() / last.width())
        else:
            ref, left, right = self.fork.path(arm, step)
            fork = (left, right)
            xs += list(ref[:, 0])
            ys += list(ref[:, 1])
            zs += list(ref[:, 2])
            hw += [0.0] * len(ref)
            tl += [0.0] * len(ref)
        x, y, z = np.array(xs), np.array(ys), np.array(zs)
        for g, (jx, jz) in small:
            # Half the jump taken out before the joint and half after, eased over GAP_SPREAD_LEN.
            w = max(2, int(round(GAP_SPREAD_LEN * UNITS / step)))
            for i in range(max(1, g - w), g):
                f = 0.5 * _ease((i - (g - w)) / w)
                x[i] += jx * f
                z[i] += jz * f
            for i in range(g, min(n_road - 1, g + w)):
                f = 0.5 * _ease(1.0 - (i - g) / w)
                x[i] -= jx * f
                z[i] -= jz * f
        hx, hz = np.gradient(x), np.gradient(z)
        # Exact headings at both ends (the ports'), so offsets at a seam point the same way.
        h0 = self.placed[0].entry.heading()
        h1 = (last if fork is None else self.fork.arms[arm].end_port()).heading()
        hx[0], hz[0], hx[-1], hz[-1] = math.cos(h0), math.sin(h0), math.cos(h1), math.sin(h1)
        hn = np.hypot(hx, hz) + 1e-9
        nx, nz = hz / hn, -hx / hn                     # right = up x forward (left-handed)
        hw = np.array(hw)
        lo, hi = -hw, hw.copy()
        for a0, a1, lo_b, hi_b in bands:
            lo[a0:a1], hi[a0:a1] = lo_b, hi_b
        if fork is not None:
            left, right = fork
            sl = slice(n_road, len(x))
            lo[sl] = (left[:, 0] - x[sl]) * nx[sl] + (left[:, 2] - z[sl]) * nz[sl]
            hi[sl] = (right[:, 0] - x[sl]) * nx[sl] + (right[:, 2] - z[sl]) * nz[sl]
        d = np.hypot(np.diff(x), np.diff(z))
        s = np.concatenate([[0.0], np.cumsum(d)])
        return {"x": x, "y": y, "z": z, "nx": nx, "nz": nz, "lo": lo, "hi": hi, "tilt": np.array(tl),
                "s": s, "length": float(s[-1]), "fork_s": float(s[n_road]) if n_road < len(s) else float(s[-1])}

    REF_BLEND = 60.0 * UNITS    # a section's reference line meets its end ports over this length

    def _ref_samples(self, ref, g, group, reverse, step, xs, ys, zs, hw, tl):
        """Samples (without the end point) of an original section on its source's reference
        line (tools/world_sources.RefLine) moved by the section's pose g: the line between the
        points nearest to the section's entry and exit, shifted sideways onto the port mid points
        over REF_BLEND at both ends (the straights before and after run on them), with the
        drivable band of the source around it (blended to the ports' half widths at the ends).
        Returns the band (lo, hi arrays, units along the right normal)."""
        e, x = group[0].entry, group[-1].exit
        ginv = g.inverse()
        idx = ref.span(ginv.apply(e.mid()), ginv.apply(x.mid()), reverse)
        P = ref.pts[idx]
        lo_r, hi_r = ref.lo[idx], ref.hi[idx]
        if reverse:
            lo_r, hi_r = -hi_r, -lo_r
        c, s_ = math.cos(g.th), math.sin(g.th)
        X = g.t[0] + P[:, 0] * c - P[:, 2] * s_
        Z = g.t[2] + P[:, 0] * s_ + P[:, 2] * c
        Y = P[:, 1] + g.t[1]
        d = np.hypot(np.diff(X), np.diff(Z))
        S = np.concatenate([[0.0], np.cumsum(d)])
        L = float(S[-1])
        if L < 4.0 * step:
            # Too short to follow: the Hermite of the pieces instead.
            k0 = len(xs)
            for pl in group:
                self._gap_curve(pl.entry, pl.exit, step, xs, ys, zs, hw, tl)
            h = np.array(hw[k0:])
            return -h, h
        m = max(2, int(math.ceil(L / step)))
        s = np.linspace(0.0, L, m + 1)
        px, pz, py = np.interp(s, S, X), np.interp(s, S, Z), np.interp(s, S, Y)
        blo, bhi = np.interp(s, S, lo_r), np.interp(s, S, hi_r)
        hx, hz = np.gradient(px), np.gradient(pz)
        hn = np.hypot(hx, hz) + 1e-9
        nx, nz = hz / hn, -hx / hn
        em, xm = e.mid(), x.mid()
        o_in = (em[0] - px[0]) * nx[0] + (em[2] - pz[0]) * nz[0]
        o_out = (xm[0] - px[-1]) * nx[-1] + (xm[2] - pz[-1]) * nz[-1]
        bl = min(self.REF_BLEND, L / 3.0)
        w_in = 1.0 - _ease(s / bl)
        w_out = _ease((s - (L - bl)) / bl)
        off = o_in * w_in + o_out * w_out
        px, pz = px + nx * off, pz + nz * off
        py = py + (em[1] - py[0]) * w_in + (xm[1] - py[-1]) * w_out
        mid = 1.0 - w_in - w_out
        lo = (blo - off) * mid - 0.5 * e.width() * w_in - 0.5 * x.width() * w_out
        hi = (bhi - off) * mid + 0.5 * e.width() * w_in + 0.5 * x.width() * w_out
        xs += list(px[:-1])
        zs += list(pz[:-1])
        ys += list(py[:-1])
        hw += list(0.5 * (hi - lo)[:-1])
        tl += [0.0] * m
        return lo[:-1], hi[:-1]

    @staticmethod
    def _gap_curve(a, b, step, xs, ys, zs, hw, tl):
        """Samples (without the end point) of a Hermite curve from port a to port b."""
        pa, pb = a.mid(), b.mid()
        ln = math.hypot(pb[0] - pa[0], pb[2] - pa[2])
        ha, hb = a.heading(), b.heading()
        ta = (math.cos(ha) * ln, math.sin(ha) * ln)
        tb = (math.cos(hb) * ln, math.sin(hb) * ln)
        m = max(2, int(math.ceil(ln / step)))
        for k in range(m):
            t = k / m
            h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
            xs.append(h00 * pa[0] + h10 * ta[0] + h01 * pb[0] + h11 * tb[0])
            zs.append(h00 * pa[2] + h10 * ta[1] + h01 * pb[2] + h11 * tb[1])
            ys.append(pa[1] + (pb[1] - pa[1]) * t)
            hw.append(0.5 * (a.width() + (b.width() - a.width()) * t))
            tl.append(((a.tilt() / a.width()) * (1 - t) + (b.tilt() / b.width()) * t))

    @staticmethod
    def min_curvature_open(x, z, nx, nz, lo, hi, pins, smooth=1e-5):
        """Lateral offsets of the minimum-curvature open line within [lo, hi] (units), with
        pins {index: offset} held fixed (both ends at least): least squares on the second
        differences of the interior points, active set for the bounds (as min_curvature)."""
        x, z, lo, hi = x / UNITS, z / UNITS, lo / UNITS, hi / UNITS
        n = len(x)
        D2 = np.zeros((n - 2, n))
        r = np.arange(n - 2)
        D2[r, r], D2[r, r + 1], D2[r, r + 2] = 1.0, -2.0, 1.0
        Ax, Az = D2 * nx[None, :], D2 * nz[None, :]
        H = Ax.T @ Ax + Az.T @ Az + smooth * np.eye(n)
        g = -(Ax.T @ (D2 @ x) + Az.T @ (D2 @ z))
        fixed = np.zeros(n, bool)
        e = np.zeros(n)
        for k, v in pins.items():
            fixed[k] = True
            e[k] = v / UNITS
        for _ in range(80):
            free = ~fixed
            rhs = g[free] - H[np.ix_(free, fixed)] @ e[fixed]
            e[free] = np.linalg.solve(H[np.ix_(free, free)], rhs)
            over = free & ((e < lo - 1e-6) | (e > hi + 1e-6))
            if not over.any():
                break
            e[over] = np.clip(e[over], lo[over], hi[over])
            fixed |= over
        e[~fixed] = np.clip(e[~fixed], lo[~fixed], hi[~fixed])
        return e * UNITS

    def open_ideal(self, arm=None, pins=None):
        """(coarse reference line, minimum-curvature offsets) of an open layout / arm path."""
        p = self.open_path(arm, step=4.0 * UNITS)
        margin = float(self.spec.get("grid", {}).get("margin", 3.5)) * UNITS
        lo, hi = p["lo"] + margin, p["hi"] - margin
        mid = 0.5 * (p["lo"] + p["hi"])
        bad = lo > hi
        lo[bad], hi[bad] = mid[bad], mid[bad]
        # Ends on the reference line and parallel to it (the first and last 12 m): consecutive
        # legs then meet with the same position, offset and heading.
        n = len(lo)
        allpins = {k: 0.0 for k in list(range(min(4, n))) + list(range(max(0, n - 4), n))}
        allpins.update(pins or {})
        e = self.min_curvature_open(p["x"], p["z"], p["nx"], p["nz"], lo, hi, allpins)
        return p, e

    def open_lines(self, road, cars=10):
        """Racing lines of an open layout (metres, with the exporter's heights and bank): one
        set of `cars` lines, or with a fork the left-arm set then the right-arm set, equal up
        to the fork's decision point (the right set's ideal line is pinned to the left one
        there). Every line starts and ends on the road centre plus its own sideways offset, so
        consecutive legs join; the first leg starts each line at its grid slot."""
        arms = [None] if self.fork is None else ["left", "right"]
        out, pins = [], None
        for arm in arms:
            coarse, e = self.open_ideal(arm, pins)
            if arm == "left":
                s_dec = coarse["fork_s"] + self.fork.decision_offset
                pins = {int(k): float(e[k]) for k in np.nonzero(coarse["s"] <= s_dec)[0]}
            out += self._open_set(arm, coarse, e, road, cars)
        return out

    def _open_set(self, arm, coarse, e, road, cars):
        grid = self.spec.get("grid", {})
        dense = self.open_path(arm, step=1.0 * UNITS)
        share = [1.0, 0.9, 0.8, 1.0, 0.85, 0.95, 0.75, 0.9, 1.0, 0.8]
        shift = [0.0, 1.0, -1.0, 1.8, -1.8, 0.6, -0.6, 2.4, -2.4, 0.0]
        s = coarse["s"]
        lo2, hi2 = coarse["lo"] + 2.0 * UNITS, coarse["hi"] - 2.0 * UNITS
        out = []
        for k in range(cars):
            ek = share[k % 10] * e + shift[k % 10] * UNITS
            s_slot = 0.0
            if grid.get("start") is not None:
                front = float(grid.get("front", 4.0))
                row = float(grid.get("row", 12.5))
                s_slot = (float(grid["start"]) - front - (k // 2) * row) * UNITS
                if s_slot < 0:
                    raise LayoutError("grid: slot of car %d lies before the start of the leg" % k)
                j = int(np.argmin(np.abs(s - s_slot)))
                centre, half = 0.5 * (coarse["lo"][j] + coarse["hi"][j]), 0.5 * (coarse["hi"][j] - coarse["lo"][j])
                slot = centre + (-1 if k % 2 == 0 else 1) * float(grid.get("column", 0.25)) * 2 * half
                w = _ease(1.0 - (s - s_slot) / (160.0 * UNITS))
                ek = ek + (slot - ek[j]) * w
            ek = np.clip(ek, np.minimum(lo2, hi2), np.maximum(lo2, hi2))
            ed = np.interp(dense["s"], s, ek)
            px = dense["x"] + ed * dense["nx"]
            pz = dense["z"] + ed * dense["nz"]
            py = dense["y"] + ed * dense["tilt"]
            keep = dense["s"] >= s_slot - 0.5 * UNITS
            out.append(_heights_and_bank(px[keep], pz[keep], py[keep], road, closed=False))
        return out

    # Export ----------------------------------------------------------------------------------

    def instances(self):
        # Road kinds (Screamer 2 / Rally surfaces): the library's kind per object
        # (world_sources.load_library sets kind_of_obj; Screamer 1 libraries have none).
        kinds = getattr(self.lib, "kind_of_obj", None) or {}
        # An adapted (deformed) copy takes the kind of the piece it was made from.
        inst = [Inst(pl.obj, *pl.pose.t, pl.pose.angle(), True,
                     kinds.get(pl.obj, kinds.get(getattr(getattr(pl, "piece", None), "obj", -1), -1)))
                for pl in self.placed]
        inst += [Inst(obj, *pose.t, pose.angle(), True, kinds.get(obj, -1)) for obj, pose in self.extra]
        for s, pose, _ in self.scenery:
            k = s.raw[15] if kinds and len(s.raw) > 15 else -1
            inst.append(Inst(s.obj, *pose.t, pose.angle(), s.raw[1] == 1, k))
        return inst


def _ease(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _edge_distance(px, pz, poly):
    """Distance of points to the nearest side of a polygon (xz, units)."""
    best = np.full(len(px), np.inf)
    n = len(poly)
    for k in range(n):
        ax, az = poly[k]
        bx, bz = poly[(k + 1) % n]
        dx, dz = bx - ax, bz - az
        L2 = dx * dx + dz * dz or 1.0
        t = np.clip(((px - ax) * dx + (pz - az) * dz) / L2, 0.0, 1.0)
        best = np.minimum(best, np.hypot(px - ax - t * dx, pz - az - t * dz))
    return best


def _window(vals, k, r, closed):
    """Mean of vals over k-r..k+r (wrapped on a closed line; on an open one the window
    shrinks symmetrically towards the ends, so the end values are the road's own)."""
    n = len(vals)
    if closed:
        return sum(vals[(k + d) % n] for d in range(-r, r + 1)) / (2 * r + 1)
    r = min(r, k, n - 1 - k)
    w = vals[k - r:k + r + 1]
    return sum(w) / len(w)


def _heights_and_bank(px, pz, py, road, closed=True):
    """Road heights under a line (the surface nearest to the expected height) and the bank,
    as export_track.spline_paths does for the original lines. Returns [(x, y, z, bank)] in
    metres. closed=False: an open line (smoothing windows clamped at the ends)."""
    n = len(px)
    ys = []
    for x, z, ey in zip(px, pz, py):
        hs = road.heights(x, z)
        h = min(hs, key=lambda h: abs(h - ey)) if hs else ey
        # Open lines: a point on the very edge of a piece can miss the road and find only a
        # bridge above it; the reference height is then the better value.
        if not closed and abs(h - ey) > 2.0 * UNITS:
            h = ey
        ys.append(h)
    smooth = [_window(ys, k, 3, closed) for k in range(n)]
    half = 2.0 * UNITS
    raw = []
    for k in range(n):
        if closed:
            dx, dz = px[(k + 1) % n] - px[k - 1], pz[(k + 1) % n] - pz[k - 1]
        else:
            a, b = max(0, k - 1), min(n - 1, k + 1)
            dx, dz = px[b] - px[a], pz[b] - pz[a]
        ln = math.hypot(dx, dz) or 1.0
        rx, rz = dz / ln, -dx / ln

        def side(qx, qz, yc=smooth[k]):
            hs = road.heights(qx, qz)
            h = min(hs, key=lambda v: abs(v - yc)) if hs else None
            return h if h is not None and abs(h - yc) < 0.8 * UNITS else None
        hl, hr = side(px[k] - rx * half, pz[k] - rz * half), side(px[k] + rx * half, pz[k] + rz * half)
        probe = half
        if not closed and (hl is None or hr is None):
            # Open lines (course legs): on a steep bank the road 2 m aside lies more than 0.8 m off
            # the line's height (beyond ~22 deg: 3-2's 30 deg curve got bank 0, so cars outside the
            # collision world rode flat there and the AI's room slabs were level). Closer probes
            # take banks up to ~45 deg; closed layouts keep the original tracks' rule.
            for near in (1.0 * UNITS, 0.5 * UNITS):
                a, c = side(px[k] - rx * near, pz[k] - rz * near), side(px[k] + rx * near, pz[k] + rz * near)
                if a is not None and c is not None:
                    hl, hr, probe = a, c, near
                    break
        raw.append(math.atan2(hl - hr, 2 * probe) if hl is not None and hr is not None else None)
    filled = [b if b is not None else 0.0 for b in raw]
    lim = 0.5 if closed else 0.6   # rad (an open line's steepest banks: 30 deg and more)
    bank = [max(-lim, min(lim, _window(filled, k, 6, closed))) for k in range(n)]
    return [(float(x) / UNITS, y / UNITS, float(z) / UNITS, b) for x, z, y, b in zip(px, pz, smooth, bank)]


def preview(b, png, size=1400):
    """Plan view of a placed layout (no export): road pieces, centre line, start, scenery
    kept (green) and dropped (red)."""
    from PIL import Image, ImageDraw
    outlines = [[(p[0], p[2]) for p in pl.outline()] for pl in b.placed]
    xs = [p[0] for o in outlines for p in o]
    zs = [p[1] for o in outlines for p in o]
    pad = 30 * UNITS
    x0, x1, z0, z1 = min(xs) - pad, max(xs) + pad, min(zs) - pad, max(zs) + pad
    sc = (size - 20) / max(x1 - x0, z1 - z0)
    w, h = int((x1 - x0) * sc) + 20, int((z1 - z0) * sc) + 20
    img = Image.new("RGB", (w, h), (24, 28, 24))
    d = ImageDraw.Draw(img)

    def px(x, z):
        return 10 + (x - x0) * sc, 10 + (z1 - z) * sc
    for (s, pose, _), col in [(c, (60, 160, 60)) for c in b.scenery] + [(c, (220, 50, 50)) for c in b.dropped]:
        q = px(pose.t[0], pose.t[2])
        d.ellipse((q[0] - 2, q[1] - 2, q[0] + 2, q[1] + 2), fill=col)
    for pl, o in zip(b.placed, outlines):
        fill = (110, 110, 120) if pl.stretch is None else (90, 110, 170)
        if "section" in b.spec["segments"][pl.segment]:
            fill = (130, 120, 100)
        d.polygon([px(*p) for p in o], fill=fill, outline=(200, 200, 200))
    cl, e = b.ideal_line()
    d.line([px(x, z) for x, z in zip(cl["x"], cl["z"])] + [px(cl["x"][0], cl["z"][0])], fill=(255, 220, 0), width=1)
    rx, rz = cl["x"] + e * cl["nx"], cl["z"] + e * cl["nz"]
    d.line([px(x, z) for x, z in zip(rx, rz)] + [px(rx[0], rz[0])], fill=(0, 230, 255), width=2)
    st = b.placed[0].entry
    d.line([px(st.left[0], st.left[2]), px(st.right[0], st.right[2])], fill=(255, 255, 255), width=3)
    label = "%s  %.0f m  %s" % (b.spec["name"], cl["length"] / UNITS, "  ".join(b.notes[:1]))
    d.rectangle((0, 0, 8 + 6 * len(label), 16), fill=(0, 0, 0))
    d.text((4, 3), label, fill=(255, 255, 255))
    img.save(png)


# --------------------------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------------------------

def export(b, extract_dir, out_path):
    """Writes the built track with tools/export_track.py: its track loader returns the new
    placements and its racing-line function the builder's lines; textures, palette, cars and
    sky come from the library track."""
    import export_track
    inst = b.instances()
    lines = {}

    def load_track(_extract_dir, _name, hi=True):
        return b.objects, inst

    def spline_paths(_extract_dir, _track, road):
        lines["paths"] = b.open_lines(road) if b.open else b.racing_lines(road)
        return lines["paths"]

    saved = (scrtrack.load_track, export_track.spline_paths, sys.argv)
    gf = getattr(export_track, "ground_fill", None)
    if gf is not None and b.open:
        clip = LegFillClip(b)          # a course leg: ground fill along its own road only
        gf.KEEP, gf.SINK = clip.keep, clip.sink
        gf.FAR_KEEP, gf.FAR_SINK = clip.ring_keep, clip.ring_sink  # and a far ring where the ground is its own
    export_track._poly_cache.clear()   # keyed by id(mesh): stale across builds
    export_track._lift_cache.clear()
    scrtrack.load_track = load_track
    export_track.spline_paths = spline_paths
    sys.argv = ["export_track.py", extract_dir, b.lib.track, "AUTO00", out_path]
    if b.open:
        # A course leg: no realistic vegetation (VEG1 is per track; the course draws every leg's
        # classic plants, and fork_piece's details drop the chunk anyway): saves the tree growth.
        sys.argv.append("--no-veg3d")
    try:
        export_track.main()
    finally:
        scrtrack.load_track, export_track.spline_paths, sys.argv = saved
        export_track._poly_cache.clear()
        export_track._lift_cache.clear()
        if gf is not None:
            gf.KEEP = None
            gf.SINK = None
            gf.FAR_KEEP = None
            gf.FAR_SINK = None
    if getattr(b, "post_export", None):
        b.post_export(out_path)   # generated fork / finish details added to the .scrm
    return lines.get("paths", [])


LEG_FILL_CORRIDOR = 60.0  # m always filled around a leg's reference line(s) (fork arms end ~128 m apart)
# m filled where no other leg's road is nearer (b.fill_avoid, tools/route_builder.py): the whole fill
# grid (200 m around the leg's geometry) since round 4, so that the far ring starts at its border;
# round 3 stopped at 200 m from the line and left the void between the fill and the horizon.
LEG_FILL_MAX = 1e9
LEG_FILL_OVERLAP = 10.0   # m a fill reaches past the halfway line to a neighbour's road, or past its seams
LEG_FILL_SINK = 1.0       # m it dives by over that overlap (under the neighbour's own fill)
LEG_RING_MAX = 3000.0     # m: the far ring reaches the far plane (ground_fill.FAR_RING 2600 m from the grid)


class LegFillClip:
    """Cells a course leg's ground fill covers (tools/ground_fill.py KEEP) and how far each one
    sinks (SINK); the same for its far ring (FAR_KEEP, FAR_SINK). Within LEG_FILL_CORRIDOR of its
    reference line (both arms of a fork), and out to LEG_FILL_MAX where the leg's line is nearer than
    any road of the legs drawn with it (b.fill_avoid: children at its arms, parents, siblings;
    route_builder). The fills of neighbouring legs meet at the halfway line between their roads and
    at the seams (the line's start and end planes, which the parent's end and the children's starts
    share), and overlap there by LEG_FILL_OVERLAP, each diving by up to LEG_FILL_SINK on the far side
    so the neighbour's fill lies on top: no strip without ground between two legs' terrain (the void
    showed as dark stripes; integration round 3), no fill over a neighbour's road. At 60 m alone,
    chase views of every leg looked past the fill's edge into the void at the horizon.
    The far ring (beyond the fill grid, to LEG_RING_MAX) follows the same halfway lines. The course
    draws a leg only with its parent and sibling or its children (Course::WantedLegs), all of them
    in b.fill_avoid. A finish leg's ring runs on past its end (nothing is drawn beyond it)."""

    def __init__(self, b):
        arms = [None] if b.fork is None else ["left", "right"]
        self.paths = []
        for arm in arms:
            p = b.open_path(arm, step=4.0 * UNITS)
            self.paths.append(np.stack([np.asarray(p["x"]), np.asarray(p["z"])], 1) / UNITS)
        avoid = getattr(b, "fill_avoid", None)
        self.tree = None
        if avoid is not None and len(avoid):
            from scipy.spatial import cKDTree
            self.tree = cKDTree(np.asarray(avoid, float))
        self.finish = b.fork is None
        self._key, self._val = None, None

    def _distances(self, c, open_end):
        """Distance to the nearest own line, and metres beyond that line's start / end plane."""
        own = np.full(len(c), np.inf)
        past = np.full(len(c), np.inf)
        for P in self.paths:
            best_d = np.full(len(c), np.inf)
            best_i = np.zeros(len(c), np.int64)
            for s0 in range(0, len(P), 32):
                seg = P[s0:s0 + 32]
                d = ((c[:, None, :] - seg[None, :, :]) ** 2).sum(-1)
                i = d.argmin(1)
                dm = d[np.arange(len(c)), i]
                better = dm < best_d
                best_d[better] = dm[better]
                best_i[better] = i[better] + s0
            t0 = (P[1] - P[0]) / (np.linalg.norm(P[1] - P[0]) or 1.0)
            tn = (P[-1] - P[-2]) / (np.linalg.norm(P[-1] - P[-2]) or 1.0)
            beyond = np.zeros(len(c))
            first, last = best_i == 0, best_i == len(P) - 1
            beyond[first] = np.maximum(beyond[first], -((c[first] - P[0]) @ t0))
            if not open_end:
                beyond[last] = np.maximum(beyond[last], (c[last] - P[-1]) @ tn)
            d = np.sqrt(best_d)
            better = d < own
            own[better] = d[better]
            past[better] = beyond[better]
        return own, past

    def _over(self, c, own, past, reach):
        """Metres past the nearest boundary (halfway line or seam plane), and the cells in reach."""
        over = np.maximum(past, 0.0)
        if self.tree is not None:
            far = own <= reach
            foreign = np.full(len(c), np.inf)
            if far.any():
                foreign[far], _ = self.tree.query(c[far])
            over = np.maximum(over, 0.5 * (own - foreign))   # metres past the halfway line
            near = far
        else:
            near = own <= LEG_FILL_CORRIDOR
        return over, near

    def _measure(self, cx, cz):
        """Per fill cell: kept, and metres past the nearest boundary."""
        key = (cx.shape, float(cx.flat[0]), float(cz.flat[0]))
        if key == self._key:
            return self._val
        c = np.stack([cx.ravel(), cz.ravel()], 1)
        own, past = self._distances(c, self.finish)  # a finish leg's ground runs on past its end, like its ring
        over, near = self._over(c, own, past, LEG_FILL_MAX)
        keep = near & (over <= LEG_FILL_OVERLAP)
        self._key, self._val = key, (keep.reshape(cx.shape), over.reshape(cx.shape))
        return self._val

    def keep(self, cx, cz):
        return self._measure(cx, cz)[0]

    def sink(self, cx, cz):
        over = self._measure(cx, cz)[1]
        return LEG_FILL_SINK * np.clip(over / LEG_FILL_OVERLAP, 0.0, 1.0)

    def _ring(self, cx, cz):
        c = np.stack([np.ravel(cx), np.ravel(cz)], 1).astype(float)
        own, past = self._distances(c, self.finish)
        over, near = self._over(c, own, past, LEG_RING_MAX)
        if self.tree is None:
            near = own <= LEG_RING_MAX
        return near & (over <= LEG_FILL_OVERLAP), over

    def ring_keep(self, cx, cz):
        return self._ring(cx, cz)[0].reshape(np.shape(cx))

    def ring_sink(self, cx, cz):
        over = self._ring(cx, cz)[1]
        return (LEG_FILL_SINK * np.clip(over / LEG_FILL_OVERLAP, 0.0, 1.0)).reshape(np.shape(cx))


def leg_fill_clip(b):
    """The KEEP function of LegFillClip (kept for callers that only clip)."""
    return LegFillClip(b).keep


def build_layout(name, extract_dir):
    spec = load_layout(name)
    lib = Library(extract_dir, spec["library"].upper())
    b = Builder(spec, lib)
    b.build()
    return b


def make_track(name, args):
    """track_variants.py entry point: builds a layout into args.out_dir."""
    import track_variants
    b = build_layout(name, args.extract)
    for n in b.notes:
        print("  " + n)
    os.makedirs(args.out_dir, exist_ok=True)
    out = os.path.join(args.out_dir, b.spec["name"] + ".scrm")
    export(b, args.extract, out)
    hd = track_variants.provide_hd(b.lib.track, out, args)
    print("%s: built from %s pieces%s" % (out, b.lib.track, ", HD pack" if hd else ""))
    if args.maps:
        import track_map
        from scrm_io import load_scrm
        track_map.render_map(load_scrm(out), os.path.join(args.out_dir, b.spec["name"] + "_map.png"),
                             title=b.spec["name"])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["pieces", "chain", "preview", "build"])
    ap.add_argument("name", help="original track (pieces, chain) or layout (preview, build)")
    ap.add_argument("--extract", default=os.path.join(ROOT, "work", "extract"))
    ap.add_argument("--out", help="preview: PNG file")
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "work"))
    ap.add_argument("--base-dir", default=None)
    ap.add_argument("--hd", choices=["link", "copy", "none"], default="link")
    ap.add_argument("--maps", action="store_true")
    a = ap.parse_args()
    if a.command in ("pieces", "chain"):
        lib = Library(a.extract, a.name.upper())
        if a.command == "pieces":
            print(lib.describe())
        else:
            for k, (i, rev) in enumerate(lib.chain):
                p = lib.pieces[i.obj]
                print("%4d %-9s %s turn %+6.1f  at (%7.1f, %6.1f, %7.1f) m  %d attached" % (
                    k, p.name, "rev" if rev else "fwd", -p.turn_deg() if rev else p.turn_deg(),
                    i.x / UNITS, i.y / UNITS, i.z / UNITS, len(lib.attached.get(k, ()))))
        return 0
    try:
        if a.command == "preview":
            b = build_layout(a.name, a.extract)
            for n in b.notes:
                print(n)
            png = a.out or os.path.join(a.out_dir, b.spec["name"] + "_preview.png")
            preview(b, png)
            print(png)
        else:
            if a.base_dir is None:
                a.base_dir = a.out_dir
            make_track(a.name, a)
    except LayoutError as e:
        print("layout %s: %s" % (a.name, e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
