"""Track variants and new tracks, generated locally from the original game data as .scrm.

    tools\\.venv\\Scripts\\python tools\\track_variants.py all              every variant + new track
    tools\\.venv\\Scripts\\python tools\\track_variants.py make MAP1_reverse  one track by name
    tools\\.venv\\Scripts\\python tools\\track_variants.py list             names that can be made

Names:
    MAPn_reverse          the original circuit driven the other way: racing lines reversed,
                          the grid reflected about the start line, cars facing the other way
    MAPn_mirror           mirrored layout (x -> -x): geometry, front faces kept front (winding
                          reversed), textures flipped back inside each texture patch so
                          lettering stays readable, racing lines and bank mirrored
    MAPn_mirror_reverse   both
    <layout>              new circuits (MAP1_hills, ...) and alternative routes (MAPn_alt:
                          the original track with a bypass) from tools/track_layouts/*.json,
                          assembled by tools/track_builder.py

The demo runs any of them: demo.bat MAP1_reverse (made on first use), demo.bat list.

Options:
    --out-dir DIR         where the tracks are written (default work)
    --base-dir DIR        where the exported originals MAPn.scrm are read from, and exported to
                          when missing or outdated (default: same as --out-dir)
    --extract DIR         extracted game data (default work/extract)
    --hd link|copy|none   HD texture pack of the base track (work/MAPn_hd.png + .bin) made
                          available next to each generated track (default link: hard link,
                          copy when linking fails)
    --maps                also write a top-down map <name>_map.png next to each track
    --no-unmirror         keep the mirrored textures (arrows on chevron boards then point
                          into the mirrored corners, lettering reads backwards)

Every output is derived from the game data: keep it local, never redistribute it.
"""

import argparse
import math
import os
import shutil
import subprocess
import sys

import numpy as np

from scrm_io import load_scrm, save_scrm, path_length

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
TRACKS = ["MAP%d" % k for k in range(1, 7)]
VARIANTS = ("reverse", "mirror", "mirror_reverse")

# Direction signs (turn arrows, chevron boards) keep the mirror when the layout is mirrored:
# their corners turn the other way too. Materials by texel offset in MAPn.MLB, found on
# contact sheets of every wall / sign texture of the six tracks.
DIRECTION_SIGNS = {
    "MAP1": (827237, 842567, 2580697),
    "MAP2": (2135973, 2301857),
    "MAP3": (313301, 660659, 695987, 1612137, 2403205),
    "MAP4": (753761, 770371, 1784673, 1941035, 2706273),
    "MAP5": (335557, 1386437, 2147913),
    "MAP6": (1144013,),
}


# --------------------------------------------------------------------------------------------
# Mirror
# --------------------------------------------------------------------------------------------

class _UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, a):
        p = self.parent
        root = a
        while p[root] != root:
            root = p[root]
        while p[a] != root:
            p[a], a = root, p[a]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def _polygons(tri):
    """Polygons of a fan-triangulated index list: the exporter emits every polygon with its
    own consecutive vertices as a fan from its first vertex. Returns (first triangle of each
    polygon, polygon of each triangle, first and last vertex of each polygon)."""
    starts, first_tri, tri_poly = np.unique(tri[:, 0], return_index=True, return_inverse=True)
    last = np.zeros(len(starts), np.int64)
    np.maximum.at(last, tri_poly, tri.max(axis=1).astype(np.int64))
    return first_tri, tri_poly, starts.astype(np.int64), last


class TexturePatches:
    """Textured polygons of a track part grouped into texture patches: polygons of one
    material joined through shared vertex positions (a sign or a road tile mapped over
    several polygons). tri: the part's triangles, front faces clockwise (as exported).
    Materials in `keep` (texel offsets) are left out."""

    def __init__(self, s, tri, keep=()):
        self.s = s
        v = s.vertices
        pattern = v["pattern"][tri[:, 0]] & 0xFF
        sel = (pattern == 5) | (pattern == 6)
        if keep:
            sel &= ~np.isin(v["tex_base"][tri[:, 0]], np.array(keep, np.uint32))
        tri = tri[sel]
        self.count = 0
        if not len(tri):
            return
        first_tri, _, pstart, plast = _polygons(tri)
        npoly = len(pstart)
        counts = plast - pstart + 1
        offsets = np.cumsum(counts) - counts
        self.vert = np.arange(counts.sum()) - np.repeat(offsets, counts) + np.repeat(pstart, counts)
        self.vert_poly = np.repeat(np.arange(npoly), counts)

        # The key also holds the facing (dominant axis of the polygon normal and its sign):
        # the two faces of a double-sided sign share their corners but are separate patches.
        tex_key = (v["tex_base"][pstart].astype(np.uint64) << np.uint64(32)) | v["tex_size"][pstart].astype(np.uint64)
        n0 = v["normal"][pstart]
        dom = np.abs(n0).argmax(axis=1)
        facing = (dom * 2 + (n0[np.arange(npoly), dom] < 0)).astype(np.uint64)
        _, tex_id = np.unique(np.stack([tex_key, facing], axis=1), axis=0, return_inverse=True)
        tex_id = tex_id.ravel()
        q = np.round(v["pos"][self.vert] * 1000.0).astype(np.int64)
        _, pos_id = np.unique(q, axis=0, return_inverse=True)
        pos_id = pos_id.ravel()
        order = np.lexsort((pos_id, tex_id[self.vert_poly]))
        key_t = tex_id[self.vert_poly][order]
        key_p = pos_id[order]
        polys = self.vert_poly[order]
        same = (key_t[1:] == key_t[:-1]) & (key_p[1:] == key_p[:-1]) & (polys[1:] != polys[:-1])
        uf = _UnionFind(npoly)
        for a, b in zip(polys[:-1][same].tolist(), polys[1:][same].tolist()):
            uf.union(a, b)
        self.group = np.array([uf.find(k) for k in range(npoly)], np.int64)
        self.npoly = npoly
        self.count = len(np.unique(self.group))

        # Texture gradients of every polygon (first triangle): dP/du, dP/dv.
        t0 = tri[first_tri]
        P = v["pos"][t0].astype(np.float64)
        U = v["uv"][t0].astype(np.float64)
        e1, e2 = P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]
        d1, d2 = U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]
        det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
        self.ok = np.abs(det) > 1e-6
        sdet = np.where(self.ok, det, 1.0)
        self.dpdu = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) / sdet[:, None]
        self.dpdv = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) / sdet[:, None]
        # Clockwise fronts: the cross product points to the visible side.
        nrm = np.cross(e1, e2)
        self.area = 0.5 * np.linalg.norm(nrm, axis=1)
        self.normal = nrm / (2.0 * self.area[:, None] + 1e-12)
        self.ground = np.abs(self.normal[:, 1]) > 0.7

    def horizontal_axis(self):
        """Per polygon: True when v is the more horizontal texture axis."""
        nu = self.dpdu / (np.linalg.norm(self.dpdu, axis=1, keepdims=True) + 1e-12)
        nv = self.dpdv / (np.linalg.norm(self.dpdv, axis=1, keepdims=True) + 1e-12)
        return np.abs(nv[:, 1]) < np.abs(nu[:, 1])

    def mirrored_reading(self):
        """Per polygon: +1 when its texture reads mirrored seen from its visible side (u not
        to the viewer's right with v downwards, up to a rotation), -1 when it reads right, 0
        for the ground and degenerate mappings."""
        up = np.array([0.0, 1.0, 0.0])
        right = np.cross(np.broadcast_to(up, self.normal.shape), -self.normal)  # LH: up x view
        right /= np.linalg.norm(right, axis=1, keepdims=True) + 1e-12
        a, b = (self.dpdu * right).sum(1), (self.dpdv * right).sum(1)
        c, d = self.dpdu[:, 1], self.dpdv[:, 1]
        h = np.sign(a * d - b * c)  # u right and v down: negative
        return np.where(self.ok & ~self.ground, h, 0.0)

    def flip(self, poly_vote_axis, poly_vote_flip):
        """Flips one texture axis inside the UV box of every patch whose area-weighted
        poly_vote_flip is positive; the axis is v where the area-weighted poly_vote_axis is
        positive, else u. Returns the number of patches flipped."""
        if not self.count:
            return 0
        gvote = np.zeros(self.npoly)
        np.add.at(gvote, self.group, np.where(self.ok, poly_vote_axis * self.area, 0.0))
        gflip = np.zeros(self.npoly)
        np.add.at(gflip, self.group, poly_vote_flip * self.area)
        v = self.s.vertices
        g = self.group[self.vert_poly]
        sel = gflip[g] > 0
        vert, g = self.vert[sel], g[sel]
        uv = v["uv"][vert].astype(np.float64)
        lo = np.full((self.npoly, 2), np.inf)
        hi = np.full((self.npoly, 2), -np.inf)
        np.minimum.at(lo, g, uv)
        np.maximum.at(hi, g, uv)
        a = (gvote[g] > 0).astype(np.int64)
        rows = np.arange(len(vert))
        uv[rows, a] = lo[g, a] + hi[g, a] - uv[rows, a]
        v["uv"][vert] = uv.astype(np.float32)
        return int((gflip[np.unique(self.group)] > 0).sum())


def unmirror_uvs(s, tri, keep=()):
    """Flips the texture coordinates of the mirrored textured polygons back, so that
    lettering reads as in the original. A mirrored surface shows its texture mirrored; one
    flip of a texture axis makes the mapping orientation-preserving again. The flip happens
    inside the UV box of each texture patch, so that a sign or a road tile mapped over several
    polygons stays continuous. Axis: for walls and signs the more horizontal texture axis
    (text stays upright); for the ground always u (the across-the-road axis of the road
    tiles), consistent between neighbouring tiles. Materials in `keep` (texel offsets:
    direction signs) stay mirrored."""
    p = TexturePatches(s, tri, keep)
    if not p.count:
        return 0
    axis = np.where(p.ground, -1.0, np.where(p.horizontal_axis(), 1.0, -1.0))
    return p.flip(axis, np.ones(p.npoly))


def readable_backs(s, keep=()):
    """Signs over and beside the road are often two faces back to back with one mapping: the
    back one reads mirrored. Driven the other way, the backs face the cars: their texture is
    flipped (horizontal axis) so that every wall and sign texture reads right. Direction
    signs (`keep`) stay as they are: seen from behind, a turn arrow points the way of the
    reversed corner."""
    start, count = s.track_range()
    tri = s.indices[start:start + count].reshape(-1, 3).astype(np.int64)
    p = TexturePatches(s, tri, keep)
    if not p.count:
        return 0
    axis = np.where(p.horizontal_axis(), 1.0, -1.0)
    return p.flip(axis, p.mirrored_reading())


def mirror(s, unmirror=True, keep=()):
    """Mirrors the track part of a .scrm about x = 0 (cars are untouched: the engine places
    them on the racing lines). keep: materials whose texture stays mirrored."""
    start, count = s.track_range()
    tri = s.indices[start:start + count].reshape(-1, 3).astype(np.int64)
    used = np.unique(tri)
    others = np.concatenate([s.indices[p[1]:p[1] + p[2]] for p in s.parts if p[3] != 0] or [np.zeros(0, np.uint32)])
    if len(others) and np.isin(others, used).any():
        raise ValueError("track and car parts share vertices")
    v = s.vertices
    v["pos"][used, 0] *= -1.0
    v["normal"][used, 0] *= -1.0
    try:  # animated spectators (pattern 9): their pose data mirrored too (tools/crowd3d.py)
        import crowd3d
        crowd3d.mirror_x(v)
    except ImportError:
        pass
    try:  # plunge pools (pattern 11): their flow directions mirrored too (tools/waterfalls.py)
        import waterfalls
        waterfalls.mirror_x(v)
    except ImportError:
        pass
    tri = tri[:, [0, 2, 1]]  # a mirror turns clockwise into counter-clockwise: keep fronts
    s.indices[start:start + count] = tri.ravel().astype(np.uint32)
    patches = unmirror_uvs(s, tri, keep) if unmirror else 0
    for p in s.paths:
        p[:, 0] *= -1.0
        p[:, 3] *= -1.0  # bank: + = right side lower; left and right swap
    return patches


# --------------------------------------------------------------------------------------------
# Reverse
# --------------------------------------------------------------------------------------------

def _cumulative(p):
    d = np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1)
    return np.concatenate([[0.0], np.cumsum(d)])


def straight_ahead(p, max_turn_deg=6.0, max_off=2.5):
    """Distance (m) the first racing line runs straight from its start."""
    cum = _cumulative(p)
    h0 = p[min(4, len(p) - 1), [0, 2]] - p[0, [0, 2]]
    h0 = h0 / (np.linalg.norm(h0) + 1e-9)
    side = np.array([h0[1], -h0[0]])
    for k in range(1, len(p) - 1):
        d = p[k, [0, 2]] - p[0, [0, 2]]
        h = p[k + 1, [0, 2]] - p[k - 1, [0, 2]]
        h = h / (np.linalg.norm(h) + 1e-9)
        if abs(float(d @ side)) > max_off or float(h @ h0) < math.cos(math.radians(max_turn_deg)):
            return float(cum[k])
    return float(cum[-1])


GRID_MIN_ALONG = 6.0   # m: two cars closer than this along the grid's direction ...
GRID_MIN_SIDE = 3.2    # m: ... must be at least this far apart sideways


def grid_overlaps(paths, cars=10):
    """Pairs (j, k) of cars whose start points (point 0 of their lines) are too close."""
    p0 = paths[0]
    h = p0[min(4, len(p0) - 1), [0, 2]] - p0[0, [0, 2]]
    h = h / (np.linalg.norm(h) + 1e-9)
    side = np.array([h[1], -h[0]])
    st = np.array([p[0, [0, 2]] for p in paths[:cars]])
    out = []
    for j in range(len(st)):
        for k in range(j + 1, len(st)):
            d = st[k] - st[j]
            if abs(float(d @ h)) < GRID_MIN_ALONG and abs(float(d @ side)) < GRID_MIN_SIDE:
                out.append((j, k))
    return out


def separate_grid(paths, cars=10):
    """Racing lines move across the road, so slots placed along each line can end up side by
    side on top of each other. Front to back, a car overlapping one already placed moves back
    along its own line (1 m at a time) until it is clear. Returns the number of cars moved."""
    p0 = paths[0]
    h = p0[min(4, len(p0) - 1), [0, 2]] - p0[0, [0, 2]]
    h = h / (np.linalg.norm(h) + 1e-9)
    side = np.array([h[1], -h[0]])
    n = min(cars, len(paths))
    order = sorted(range(n), key=lambda k: -float((paths[k][0, [0, 2]] - p0[0, [0, 2]]) @ h))
    placed, moved = [], 0
    for k in order:
        p = paths[k]
        for step in range(200):
            q = p[0, [0, 2]]
            if all(abs(float((q - r) @ h)) >= GRID_MIN_ALONG or abs(float((q - r) @ side)) >= GRID_MIN_SIDE
                   for r in placed):
                break
            p = np.roll(p, 1, axis=0)  # the point just behind becomes the start
        if step:
            moved += 1
            paths[k] = p
        placed.append(p[0, [0, 2]])
    return moved


def reverse(s, gap=5.0, car_length=6.0):
    """Racing lines driven the other way. The grid is reflected about a start line `gap`
    metres ahead of the front row, so the cars line up on the other side of it facing back;
    when the straight beyond the line is too short, the line moves back into the grid (at
    worst the cars just turn round where they stand). Bank changes sign (left and right
    swap). Returns the line position used (m ahead of the original front row)."""
    p0 = s.paths[0]
    h = p0[min(4, len(p0) - 1), [0, 2]] - p0[0, [0, 2]]
    h = h / (np.linalg.norm(h) + 1e-9)
    along = [float((p[0, [0, 2]] - p0[0, [0, 2]]) @ h) for p in s.paths]
    front = max(along)
    grid = front - min(along)
    room = straight_ahead(p0) - front
    g = min(gap, (room - grid - car_length) / 2.0)
    g = max(g, -grid / 2.0)
    line = front + g
    out = []
    for p, a in zip(s.paths, along):
        cum = _cumulative(p)
        # Reflection of a about the line, measured along the path (backwards when negative).
        shift = (2.0 * (line - a)) % cum[-1]
        j = int(np.searchsorted(cum, shift)) % len(p)
        n = len(p)
        q = p[(j - np.arange(n)) % n].copy()
        q[:, 3] *= -1.0
        out.append(q)
    separate_grid(out)
    s.paths = out
    return g


# --------------------------------------------------------------------------------------------
# Generation
# --------------------------------------------------------------------------------------------

def python_exe():
    return sys.executable


def scrm_ok(path):
    try:
        with open(path, "rb") as f:
            head = f.read(8)
        return head[:4] == b"SCRM" and int.from_bytes(head[4:8], "little") == 5
    except OSError:
        return False


def base_track(track, args):
    """Path of the exported original track (exported when missing or older than v5)."""
    path = os.path.join(args.base_dir, track + ".scrm")
    if not scrm_ok(path):
        os.makedirs(args.base_dir, exist_ok=True)
        print("exporting %s -> %s" % (track, path))
        subprocess.check_call([python_exe(), "-W", "ignore", os.path.join(TOOLS, "export_track.py"),
                               args.extract, track, "AUTO00", path])
    return path


def provide_hd(track, out_scrm, args):
    """Makes the base track's HD texture pack (<work>/MAPn_hd.png + .bin) available next to
    the generated track under its own stem: every material keeps its texture."""
    if args.hd == "none":
        return False
    stem = os.path.splitext(out_scrm)[0] + "_hd"
    done = False
    for d in dict.fromkeys([args.base_dir, os.path.join(ROOT, "work")]):
        src = os.path.join(d, track + "_hd")
        if not (os.path.exists(src + ".png") and os.path.exists(src + ".bin")):
            continue
        for ext in (".bin", ".png"):
            dst = stem + ext
            if os.path.abspath(src + ext) == os.path.abspath(dst):
                continue
            if os.path.exists(dst):
                if os.path.samefile(src + ext, dst):
                    continue
                os.remove(dst)
            try:
                if args.hd != "link":
                    raise OSError
                os.link(src + ext, dst)
            except OSError:
                shutil.copyfile(src + ext, dst)
        done = True
        break
    return done


def make_variant(track, variant, args):
    src = base_track(track, args)
    s = load_scrm(src)
    name = "%s_%s" % (track, variant)
    out = os.path.join(args.out_dir, name + ".scrm")
    info = []
    if "mirror" in variant:
        info.append("mirrored, %d texture patches flipped back" % mirror(s, not args.no_unmirror,
                                                                         DIRECTION_SIGNS.get(track, ())))
    if "reverse" in variant:
        g = reverse(s)
        info.append("reversed, start line %+.1f m from the original front row" % g)
        if not args.no_unmirror:
            info.append("%d sign backs made readable" % readable_backs(s, DIRECTION_SIGNS.get(track, ())))
    os.makedirs(args.out_dir, exist_ok=True)
    save_scrm(s, out)
    hd = provide_hd(track, out, args)
    print("%s: %s; %d racing lines, %.0f m%s" % (out, "; ".join(info), len(s.paths), path_length(s.paths[0]),
                                                  ", HD pack" if hd else ""))
    if args.maps:
        import track_map
        track_map.render_map(s, os.path.join(args.out_dir, name + "_map.png"), title=name)
    return out


def layout_names():
    try:
        import track_builder
    except ImportError:
        return []
    return track_builder.layout_names()


def all_names():
    return ["%s_%s" % (t, v) for t in TRACKS for v in VARIANTS] + layout_names()


def make(name, args):
    for t in TRACKS:
        for v in VARIANTS:
            if name.upper() == ("%s_%s" % (t, v)).upper():
                return make_variant(t, v, args)
    import track_builder
    if name in track_builder.layout_names():
        return track_builder.make_track(name, args)
    raise SystemExit("unknown track %s (see: track_variants.py list)" % name)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["all", "make", "list", "variants", "layouts"])
    ap.add_argument("names", nargs="*")
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "work"))
    ap.add_argument("--base-dir", default=None)
    ap.add_argument("--extract", default=os.path.join(ROOT, "work", "extract"))
    ap.add_argument("--hd", choices=["link", "copy", "none"], default="link")
    ap.add_argument("--maps", action="store_true")
    ap.add_argument("--no-unmirror", action="store_true")
    args = ap.parse_args(argv)
    if args.base_dir is None:
        args.base_dir = args.out_dir
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.command == "list":
        for n in all_names():
            print(n)
        return 0
    if args.command == "make":
        names = args.names
    elif args.command == "variants":
        tracks = [n.upper() for n in args.names] or TRACKS
        names = ["%s_%s" % (t, v) for t in tracks for v in VARIANTS]
    elif args.command == "layouts":
        names = args.names or layout_names()
    else:
        names = all_names()
    if not names:
        raise SystemExit("nothing to make")
    if len(names) == 1:
        make(names[0], args)
        return 0
    # Several tracks: one that fails does not stop the others; summary at the end.
    import time
    import traceback
    done, failed = [], []
    for n in names:
        t0 = time.time()
        try:
            out = make(n, args)
            done.append((n, out, time.time() - t0))
        except (Exception, SystemExit) as e:  # a layout error, a missing file, ...
            traceback.print_exc()
            failed.append((n, str(e) or type(e).__name__))
    print("\n%d of %d tracks made in %s:" % (len(done), len(names), args.out_dir))
    for n, out, dt in done:
        print("  %-22s %s (%.0f s)" % (n, out, dt))
    for n, err in failed:
        print("  %-22s FAILED: %s" % (n, err))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
