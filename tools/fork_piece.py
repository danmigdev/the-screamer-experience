r"""Generated Y junction at the end of a coast-to-coast leg (an open layout with "fork", see
track_builder.py and route_builder.py), and the details added to the exported .scrm.

The road splits into two arms. Widening part: the arms run side by side, their inner edges
together on the leg's centre line, each growing from half the road width to a full road.
Arcs: the arms turn apart by +-angle, the gore between them opens. Straights: each arm ends
with the next leg's road width (the next leg starts there, placed rigidly on the arm's end).
The surface is the library's own straight piece, copied and deformed onto the fork tile by
tile, so the fork carries the leg's road texture, markings and kerbs. Added to the exported
.scrm afterwards (Details): the gore island and ground aprons (the library's ground texture
found next to the leg's end), a sign gantry with our own destination boards (text drawn with
PIL into rows appended to the leg's atlas) and a chevron board at the nose. Leaf legs get a
finish gantry the same way.

Spec ("fork" in a leg layout):
    {"widen": 90, "radius": 420, "angle": 22, "straight": 60,      metres / degrees
     "widths": [24.1, 28.1],       end width of the left / right arm (the next legs' start
                                   widths; default: the leg's own width)
     "piece": "<straight>",        straight piece for the surface, by its block name in the
                                   library (default: the most placed level straight closest
                                   to the leg's width)
     "signs": ["SIERRA PASS", "MOJAVE RUN"],   destination boards (left arm, right arm)
     "decision": 350}              decision point, metres before the nose: the two racing-line
                                   sets are equal up to there
Everything here is generated locally from the user's copy of the game: keep it local.
"""

import copy
import math
import os

import numpy as np

from track_builder import UNITS, LayoutError, Pose, Port, points_in_polygon, _wrap

STEP = 1.0 * UNITS            # sampling of the arm curves
APRON = 60.0                  # m of ground beside each arm
GANTRY_BACK = 30.0            # m before the end of the widening part


def _ease(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


class Arm:
    """One arm sampled every STEP along u (units from the fork entry): inner edge P, outer
    edge O (x, z arrays), width w, heading h, outward normal n."""

    def __init__(self, fork, sigma, end_w):
        self.sigma = sigma          # -1 left arm, +1 right arm
        L = fork.length
        u = np.linspace(0.0, L, int(math.ceil(L / STEP)) + 1)
        theta = np.clip((u - fork.widen) / fork.radius, 0.0, fork.angle)
        h = fork.h - sigma * theta  # a right turn decreases the angle
        du = np.diff(u)
        cx, cz = np.cos(h), np.sin(h)
        self.u, self.h = u, h
        Px = fork.E[0] + np.concatenate([[0.0], np.cumsum(0.5 * (cx[1:] + cx[:-1]) * du)])
        Pz = fork.E[2] + np.concatenate([[0.0], np.cumsum(0.5 * (cz[1:] + cz[:-1]) * du)])
        nx, nz = sigma * np.sin(h), -sigma * np.cos(h)          # sigma * right(h)
        W = fork.W
        w = np.where(u < fork.widen, 0.5 * W + 0.5 * W * _ease(u / fork.widen), W)
        tail = L - fork.straight
        w = np.where(u > tail, W + (end_w - W) * _ease((u - tail) / fork.straight), w)
        self.P = np.stack([Px, Pz], 1)
        self.O = np.stack([Px + nx * w, Pz + nz * w], 1)
        self.n = np.stack([nx, nz], 1)
        self.w = w
        self.y = fork.E[1]

    def left_right(self):
        """Driver's left and right edge (x, z arrays) of this arm."""
        return (self.O, self.P) if self.sigma < 0 else (self.P, self.O)

    def at(self, arr, u):
        return np.stack([np.interp(u, self.u, arr[:, 0]), np.interp(u, self.u, arr[:, 1])], -1)

    def centre(self):
        return self.P + self.n * (self.w[:, None] / 2)

    def end_port(self):
        left, right = self.left_right()
        return Port((left[-1, 0], self.y, left[-1, 1]), (right[-1, 0], self.y, right[-1, 1]))


class Fork:
    def __init__(self, builder, spec):
        self.b, self.spec = builder, spec
        self.notes = []
        end = builder.placed[-1].exit
        self.entry = end
        self.E = end.mid()
        self.h = end.heading()
        self.W = end.width()
        self.widen = float(spec.get("widen", 90.0)) * UNITS
        self.radius = float(spec.get("radius", 420.0)) * UNITS
        self.angle = math.radians(float(spec.get("angle", 22.0)))
        self.straight = float(spec.get("straight", 60.0)) * UNITS
        self.length = self.widen + self.radius * self.angle + self.straight
        widths = spec.get("widths") or [self.W / UNITS] * 2
        self.end_w = [float(w) * UNITS for w in widths]
        self.signs = spec.get("signs") or ["", ""]
        self.decision_m = float(spec.get("decision", 350.0))

    # Geometry --------------------------------------------------------------------------------

    def build(self):
        self.arms = {"left": Arm(self, -1, self.end_w[0]), "right": Arm(self, +1, self.end_w[1])}
        a, b = self.arms["left"], self.arms["right"]
        gap = np.hypot(*(a.P - b.P).T)
        k = int(np.argmax(gap >= 1.0 * UNITS))
        self.nose_u = float(a.u[k])
        # Decision point relative to the fork entry (negative: before it), units.
        self.decision_offset = self.nose_u - self.decision_m * UNITS
        f = (math.cos(self.h), math.sin(self.h))
        nose = 0.5 * (a.P[k] + b.P[k])
        self.nose = (float(nose[0]), self.E[1], float(nose[1]))
        self.forward = f
        self._tiles()
        self._check()
        self.notes.append("fork: arms %.0f m (widen %.0f, arc %.0f deg R %.0f, straight %.0f), nose %.0f m after "
                          "the entry, gap at the ends %.0f m, %d tiles" % (
                              self.length / UNITS, self.widen / UNITS, math.degrees(self.angle),
                              self.radius / UNITS, self.straight / UNITS, self.nose_u / UNITS,
                              math.dist(a.P[-1], b.P[-1]) / UNITS, self.tile_count))

    def _straight_piece(self):
        lib = self.b.lib
        if self.spec.get("piece"):
            return lib.by_name(self.spec["piece"])
        cands = [p for p in lib.pieces.values() if p.is_road and abs(p.turn_deg()) < 0.5 and
                 abs(p.rise_m()) < 0.05 and abs(p.entry.tilt()) < 0.05 * UNITS and abs(p.exit.tilt()) < 0.05 * UNITS]
        if not cands:
            raise LayoutError("fork: %s has no level straight piece" % lib.track)
        return min(cands, key=lambda p: (round(abs(p.entry.width() - self.W) / UNITS), -p.instances))

    def _tiles(self):
        """Deformed copies of the straight piece covering both arms."""
        piece = self._straight_piece()
        self.piece = piece
        L0, R0 = np.array(piece.entry.left), np.array(piece.entry.right)
        M0, M1 = np.array(piece.entry.mid()), np.array(piece.exit.mid())
        across = (R0 - L0)[[0, 2]]
        W0 = float(np.linalg.norm(across))
        along = (M1 - M0)[[0, 2]]
        Lp = float(np.linalg.norm(along))
        a_hat, t_hat = across / W0, along / Lp
        n_tiles = max(1, int(round(self.length / Lp)))
        self.tile_count = 2 * n_tiles
        us = np.linspace(0.0, self.length, n_tiles + 1)
        src = self.b.objects[piece.obj]
        anchor = self.E
        for arm in self.arms.values():
            left, right = arm.left_right()
            for t0, t1 in zip(us[:-1], us[1:]):
                def deform(v, t0=t0, t1=t1, left=left, right=right, arm=arm):
                    d = np.array([v[0] - L0[0], v[2] - L0[2]])
                    a = float(d @ a_hat) / W0
                    t = float(np.array([v[0] - M0[0], v[2] - M0[2]]) @ t_hat) / Lp
                    u = t0 + t * (t1 - t0)
                    lw, rw = arm.at(left, u), arm.at(right, u)
                    p = lw + a * (rw - lw)
                    return (float(p[0]) - anchor[0], v[1] - M0[1], float(p[1]) - anchor[2])
                o = copy.copy(src)
                blocks = []
                for blk in src.lods[0]:
                    nb = copy.copy(blk)
                    bp = blk.position
                    nb.vertices = [tuple(c - bp[k] for k, c in enumerate(deform((v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]))))
                                   for v in blk.vertices]
                    nb.orders = list(blk.orders)
                    blocks.append(nb)
                o.lods = [blocks] + [[] for _ in src.lods[1:]]
                self.b.objects.append(o)
                self.b.extra.append((len(self.b.objects) - 1, Pose(0.0, anchor)))
                q = np.array([arm.at(left, t0), arm.at(right, t0), arm.at(right, t1), arm.at(left, t1)])
                self.b.extra_polys.append((q, anchor[1] - 0.5 * UNITS, anchor[1] + 0.5 * UNITS))

    def _check(self):
        """The arms must not run over the leg's own road (the last two pieces join them)."""
        placed = self.b.placed
        for name, arm in self.arms.items():
            c = arm.centre()[::4]
            for j, pl in enumerate(placed[:-2]):
                o = pl.outline()
                if abs(np.mean([p[1] for p in o]) - self.E[1]) > 5.0 * UNITS:
                    continue
                poly = [(p[0], p[2]) for p in o]
                if points_in_polygon(c[:, 0], c[:, 1], poly).any():
                    raise LayoutError("fork: the %s arm runs over road piece %d (%s)" % (name, j, pl.piece.name))

    def path(self, arm, step):
        """Reference line of an arm path for the racing lines (units): (ref, left, right) as
        (N, 3) arrays from the fork entry to the arm's end. The reference moves from the
        leg's centre line to the arm's centre over the widening part; left / right are the
        drivable edges: the whole fork road up to the nose, the arm alone after it."""
        A = self.arms[arm]
        other = self.arms["right" if arm == "left" else "left"]
        u = np.arange(0.0, self.length + 1e-6, step)
        if u[-1] < self.length - 1e-6:
            u = np.append(u, self.length)
        f = np.array(self.forward)
        axis = np.array([self.E[0], self.E[2]])[None, :] + u[:, None] * f[None, :]
        cen = A.at(A.centre(), u)
        b = _ease(u / self.widen)[:, None]
        ref = (1 - b) * axis + b * cen
        al, ar = A.left_right()
        ol, orr = other.left_right()
        left, right = A.at(al, u), A.at(ar, u)
        before = u < self.nose_u
        if arm == "left":
            right[before] = other.at(orr, u[before])
        else:
            left[before] = other.at(ol, u[before])
        y = np.full((len(u), 1), self.E[1])
        lift = lambda p: np.concatenate([p[:, :1], y, p[:, 1:]], 1)
        return lift(ref), lift(left), lift(right)

    def end_ports(self):
        return {k: a.end_port() for k, a in self.arms.items()}

    def child_pose(self, arm):
        """Pose of the next leg (its start port at the origin, heading +z) on this arm's end."""
        port = self.arms[arm].end_port()
        w = port.width()
        return Pose.onto(Port((-w / 2, 0.0, 0.0), (w / 2, 0.0, 0.0)), port)

    def outline_polys(self):
        """Road outlines of the arms (xz, units), one quad per tile."""
        return [q for q, _, _ in self.b.extra_polys]


# --------------------------------------------------------------------------------------------
# Details added to an exported .scrm (metres there)
# --------------------------------------------------------------------------------------------

def _rgba(r, g, b, a=255):
    return int(r) | (int(g) << 8) | (int(b) << 16) | (int(a) << 24)


class Details:
    """Triangles and textures appended to the track part of a .scrm."""

    def __init__(self, s):
        self.s = s
        self.verts = []   # (pos, normal, uv, colour, pattern, base, size)
        self.idx = []

    def image(self, img):
        """Appends an RGBA PIL image (<= 256 wide) to the atlas: returns (base, size)."""
        img = img.convert("RGBA")
        w, h = img.size
        if w > 256:
            raise ValueError("image wider than the atlas")
        row = np.zeros((h, 256, 4), np.uint8)
        row[:, :w] = np.asarray(img)
        base = self.s.atlas_h * 256
        self.s.atlas = self.s.atlas + row.tobytes()
        self.s.atlas_h += h
        return base, (w - 1) | ((h - 1) << 16)

    def tri(self, p, uv, mat, normal=None):
        """One triangle; mat = (pattern, colour, base, size); normal: the visible side
        (winding fixed so that cross(p1 - p0, p2 - p0) points there)."""
        p = [np.asarray(q, float) for q in p]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        ln = float(np.linalg.norm(n))
        if ln < 1e-9:
            return
        n /= ln
        if normal is not None and float(n @ np.asarray(normal, float)) < 0:
            p, uv, n = [p[0], p[2], p[1]], [uv[0], uv[2], uv[1]], -n
        k = len(self.verts)
        for q, t in zip(p, uv):
            self.verts.append((tuple(q), tuple(n), tuple(t), mat[1], mat[0], mat[2], mat[3]))
        self.idx += [k, k + 1, k + 2]

    def quad(self, p0, p1, p2, p3, mat, normal, uv=((0, 256), (256, 256), (256, 0), (0, 0))):
        """p0 bottom-left, p1 bottom-right, p2 top-right, p3 top-left as seen from the
        visible side (uv: image top = v 0)."""
        self.tri((p0, p1, p2), (uv[0], uv[1], uv[2]), mat, normal)
        self.tri((p0, p2, p3), (uv[0], uv[2], uv[3]), mat, normal)

    def oriented_box(self, c, ax, ay, az, colour):
        """Box with centre c and half-extent vectors ax, ay, az (outward faces, flat colour)."""
        c, ax, ay, az = (np.asarray(v, float) for v in (c, ax, ay, az))
        mat = (0, colour, 0, 0)
        for axis, s1, s2 in ((ax, ay, az), (ay, az, ax), (az, ax, ay)):
            for sgn in (-1, 1):
                fc = c + sgn * axis
                q = [fc - s1 - s2, fc + s1 - s2, fc + s1 + s2, fc - s1 + s2]
                self.quad(q[0], q[1], q[2], q[3], mat, sgn * axis, ((0, 0),) * 4)

    def apply(self, path):
        """Writes the triangles into the track part and saves the .scrm."""
        from scrm_io import VERTEX_DTYPE, save_scrm
        s = self.s
        if self.verts:
            v = np.zeros(len(self.verts), VERTEX_DTYPE)
            v["pos"] = [q[0] for q in self.verts]
            v["normal"] = [q[1] for q in self.verts]
            v["uv"] = [q[2] for q in self.verts]
            v["color"] = [q[3] for q in self.verts]
            v["pattern"] = [q[4] for q in self.verts]
            v["tex_base"] = [q[5] for q in self.verts]
            v["tex_size"] = [q[6] for q in self.verts]
            first = len(s.vertices)
            s.vertices = np.concatenate([s.vertices, v])
            add = np.array(self.idx, np.uint32) + first
            start, count = s.track_range()
            end = start + count
            s.indices = np.concatenate([s.indices[:end], add, s.indices[end:]])
            for part in s.parts:
                if part[3] == 0:
                    part[2] += len(add)
                elif part[1] >= end:
                    part[1] += len(add)
        save_scrm(s, path)


def ground_material(s, centre, half, near=(4.0, 70.0), y=None):
    """The library's ground next to a stretch of road: the textured, upward-facing material
    covering the most area between near[0] and near[1] m outside the road (centre: (N, 2)
    centre-line points in metres, half: road half width). Returns (base, size, metres per
    texture repeat, mean colour) or None."""
    start, count = s.track_range()
    tri = s.indices[start:start + count].reshape(-1, 3)
    P = s.vertices["pos"][tri].astype(np.float64)
    cen = P.mean(axis=1)
    lo, hi = centre.min(axis=0) - near[1], centre.max(axis=0) + near[1]
    sel = (cen[:, 0] > lo[0]) & (cen[:, 0] < hi[0]) & (cen[:, 2] > lo[1]) & (cen[:, 2] < hi[1])
    if y is not None:
        sel &= np.abs(cen[:, 1] - y) < 4.0
    idx = np.nonzero(sel)[0]
    if not len(idx):
        return None
    Pn = P[idx]
    n = np.cross(Pn[:, 1] - Pn[:, 0], Pn[:, 2] - Pn[:, 0])
    area = 0.5 * np.linalg.norm(n, axis=1)
    up = n[:, 1] / (2 * area + 1e-12)
    pat = s.vertices["pattern"][tri[idx, 0]] & 0xFF
    keep = (np.abs(up) > 0.9) & (pat == 5) & (area > 1.0)
    idx, area = idx[keep], area[keep]
    if not len(idx):
        return None
    c2 = cen[idx][:, [0, 2]]
    d = np.full(len(idx), np.inf)
    for k in range(0, len(centre), 64):
        blk = centre[k:k + 64]
        d = np.minimum(d, np.min(np.hypot(c2[:, None, 0] - blk[None, :, 0], c2[:, None, 1] - blk[None, :, 1]), axis=1))
    band = (d > half + near[0]) & (d < half + near[1])
    idx, area = idx[band], area[band]
    if not len(idx):
        return None
    base = s.vertices["tex_base"][tri[idx, 0]]
    size = s.vertices["tex_size"][tri[idx, 0]]
    keys = {}
    for k, (bb, ss, a) in enumerate(zip(base, size, area)):
        keys.setdefault((int(bb), int(ss)), []).append(k)
    (bb, ss), ks = max(keys.items(), key=lambda kv: sum(area[j] for j in kv[1]))
    # Texture repeat: world area against uv area of those triangles.
    reps = []
    for j in ks[:400]:
        t = tri[idx[j]]
        uv = s.vertices["uv"][t].astype(np.float64)
        auv = 0.5 * abs((uv[1, 0] - uv[0, 0]) * (uv[2, 1] - uv[0, 1]) - (uv[2, 0] - uv[0, 0]) * (uv[1, 1] - uv[0, 1]))
        if auv > 1.0:
            reps.append(math.sqrt(area[j] / auv) * 256.0)
    rep = float(np.median(reps)) if reps else 8.0
    atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)
    mu, mv = ss & 0xFFFF, ss >> 16
    texels = [atlas[bb + v * 256 + u, :3] for v in range(0, mv + 1, max(1, mv // 8)) for u in range(0, mu + 1, max(1, mu // 8))]
    colour = tuple(int(c) for c in np.mean(texels, axis=0))
    return bb, ss, max(2.0, min(rep, 32.0)), colour


def _font(size):
    from PIL import ImageFont
    for name in ("arialbd.ttf", "segoeuib.ttf", "verdanab.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def sign_image(text, arrow, w=256, h=72, bg=(18, 92, 48), fg=(245, 245, 235)):
    """A destination board of our own: green with a white border, the name and an arrow
    (arrow: -1 left, +1 right, 0 none)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (w, h), bg + (255,))
    d = ImageDraw.Draw(img)
    d.rectangle((2, 2, w - 3, h - 3), outline=fg, width=3)
    aw = 34 if arrow else 0
    size = 30
    font = _font(size)
    while size > 14 and d.textlength(text, font=font) > w - 24 - aw:
        size -= 1
        font = _font(size)
    tw = d.textlength(text, font=font)
    x = (w - tw - aw) / 2 + (aw if arrow < 0 else 0)
    d.text((x, h / 2), text, font=font, fill=fg, anchor="lm")
    if arrow:
        cx = 22 if arrow < 0 else w - 22
        cy = h / 2
        s = 12 * arrow
        d.polygon([(cx + s, cy), (cx - s * 0.2, cy - 13), (cx - s * 0.2, cy - 5), (cx - s, cy - 5),
                   (cx - s, cy + 5), (cx - s * 0.2, cy + 5), (cx - s * 0.2, cy + 13)], fill=fg)
    return img


def chevron_image(w=128, h=48):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (w, h), (250, 200, 30, 255))
    d = ImageDraw.Draw(img)
    for k in range(3):
        x = 8 + k * 16
        d.polygon([(x, h / 2), (x + 10, 6), (x + 18, 6), (x + 8, h / 2), (x + 18, h - 6), (x + 10, h - 6)], fill=(20, 20, 20))
        x = w - 8 - k * 16
        d.polygon([(x, h / 2), (x - 10, 6), (x - 18, 6), (x - 8, h / 2), (x - 18, h - 6), (x - 10, h - 6)], fill=(20, 20, 20))
    return img


def finish_image(text, w=256, h=72):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (w, h), (240, 240, 240, 255))
    d = ImageDraw.Draw(img)
    for k in range(0, w, 12):
        for r in range(2):
            if (k // 12 + r) % 2 == 0:
                d.rectangle((k, r * 12, k + 11, r * 12 + 11), fill=(20, 20, 20))
    d.text((w / 2, 24 + (h - 24) / 2), text, font=_font(26 if len(text) <= 14 else 20), fill=(180, 20, 20), anchor="mm")
    return img


def stage_image(name, region, w=256, h=72, bg=(22, 50, 118), fg=(245, 245, 235)):
    """Stage board of our own over a seam: the next leg's name and region (blue, white border)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (w, h), bg + (255,))
    d = ImageDraw.Draw(img)
    d.rectangle((2, 2, w - 3, h - 3), outline=fg, width=3)
    size = 28
    font = _font(size)
    while size > 14 and d.textlength(name, font=font) > w - 20:
        size -= 1
        font = _font(size)
    d.text((w / 2, 27), name, font=font, fill=fg, anchor="mm")
    small = 15
    sf = _font(small)
    while small > 10 and d.textlength(region, font=sf) > w - 24:
        small -= 1
        sf = _font(small)
    d.line((24, 45, w - 24, 45), fill=(150, 170, 210), width=1)
    d.text((w / 2, 57), region, font=sf, fill=(210, 222, 245), anchor="mm")
    return img


def joint_image(w=256, h=16):
    """Painted joint line across the road at a seam: off-white paint, worn at the edges, with a
    dark sealed joint along its middle (the pavement of the next leg starts there)."""
    from PIL import Image
    rng = np.random.default_rng(7)
    a = np.empty((h, w, 4), np.uint8)
    paint = 228 + rng.integers(-14, 10, (h, w))
    rows = np.arange(h)[:, None]
    edge = (rows < 2) | (rows >= h - 2)
    worn = edge & (rng.random((h, w)) < 0.45)
    v = np.where(worn, 120 + rng.integers(-10, 10, (h, w)), paint)
    joint = (rows >= h // 2 - 1) & (rows <= h // 2)
    v = np.where(joint, 46 + rng.integers(-6, 6, (h, w)), v)
    a[..., 0] = v
    a[..., 1] = v
    a[..., 2] = np.clip(v - 4, 0, 255)
    a[..., 3] = 255
    return Image.fromarray(a, "RGBA")


SEAM_GATE_BACK = (0.0, 6.0, 12.0, 18.0, 24.0, 30.0, 36.0, 42.0)   # m before the seam tried


def _gate_clear(blockers, left, right, y):
    """True when no blocker point (metres, (N, 3)) stands where a gate's posts (1.5 m outside
    left / right) or its beam and board (between them, 3.6..7.4 m up) would be."""
    if blockers is None or not len(blockers):
        return True
    left, right = np.asarray(left, float), np.asarray(right, float)
    side = (right - left) / (np.linalg.norm(right - left) + 1e-9)
    bx, bz, by = blockers[:, 0], blockers[:, 2], blockers[:, 1] - y
    for p in (left - side * 1.5, right + side * 1.5):
        # Rails and kerbs (below 1.6 m) may stand next to a post.
        if ((np.hypot(bx - p[0], bz - p[1]) < 1.2) & (by > 1.6) & (by < 8.0)).any():
            return False
    a, b = left - side * 1.5, right + side * 1.5
    ab = b - a
    t = np.clip(((bx - a[0]) * ab[0] + (bz - a[1]) * ab[1]) / float(ab @ ab), 0.0, 1.0)
    d = np.hypot(bx - (a[0] + t * ab[0]), bz - (a[1] + t * ab[1]))
    return not ((d < 1.0) & (by > 3.6) & (by < 7.6)).any()


def add_seam_marks(det, arm, y, name, region, blockers=None):
    """At the end of a fork arm (where the next leg starts): a painted joint line straight
    across the road on the seam, so the change of pavement reads as deliberate, and a stage
    gate with the next leg's name and region over it, or up to 42 m before it when the next
    leg's first metres have a structure of their own there (gate building, bridge, tunnel
    portal). Returns notes."""
    M = 1.0 / UNITS
    left, right = arm.left_right()
    L = arm.u[-1]
    h = float(arm.h[-1])
    f = np.array([math.cos(h), math.sin(h)])
    lw, rw = left[-1] * M, right[-1] * M
    side = (rw - lw) / (np.linalg.norm(rw - lw) + 1e-9)
    base, size = det.image(joint_image())
    half = 0.35
    p = [lw - f * half, rw - f * half, rw + f * half, lw + f * half]
    q = [(c[0], y + 0.02, c[1]) for c in p]
    det.quad(q[0], q[1], q[2], q[3], (5, _rgba(255, 255, 255), base, size), (0, 1, 0))
    notes = ["seam line %.1f m wide" % float(np.linalg.norm(rw - lw))]
    if not name:
        return notes
    for back in SEAM_GATE_BACK:
        u = L - back * UNITS
        gl, gr = arm.at(left, np.array([u]))[0] * M, arm.at(right, np.array([u]))[0] * M
        if _gate_clear(blockers, gl, gr, y):
            mid = 0.5 * (gl + gr)
            wd = min(10.0, 0.45 * float(np.linalg.norm(gr - gl)))
            ga = float(np.interp(u, arm.u, arm.h))
            _gantry(det, gl, gr, y, np.array([math.cos(ga), math.sin(ga)]),
                    [(mid, wd, det.image(stage_image(name.upper(), region)))])
            notes.append("stage gate \"%s\" %.0f m before the seam" % (name, back))
            return notes
    notes.append("stage gate \"%s\": no room within %.0f m of the seam" % (name, SEAM_GATE_BACK[-1]))
    return notes


def _gantry(det, left, right, y, f, boards, post=(70, 74, 82), beam=(56, 60, 68)):
    """Posts beside the road at left / right (x, z metres, road height y), a beam across at
    6.6 m, boards [(centre xz, width m, (base, size))] hanging from it facing -f (the
    approaching driver)."""
    left, right = np.asarray(left, float), np.asarray(right, float)
    f = np.asarray(f, float)
    side = (right - left) / (np.linalg.norm(right - left) + 1e-9)
    up = np.array([0.0, 1.0, 0.0])
    f3 = np.array([f[0], 0.0, f[1]])
    s3 = np.array([side[0], 0.0, side[1]])
    for p in (left - side * 1.5, right + side * 1.5):
        det.oriented_box((p[0], y + 3.6, p[1]), s3 * 0.35, up * 3.6, f3 * 0.35, _rgba(*post))
    mid = 0.5 * (left + right)
    half = 0.5 * float(np.linalg.norm(right - left)) + 1.5
    det.oriented_box((mid[0], y + 7.0, mid[1]), s3 * half, up * 0.3, f3 * 0.3, _rgba(*beam))
    for c, wd, (base, size) in boards:
        c = np.asarray(c, float)
        hgt = wd * 72.0 / 256.0
        z0 = y + 6.75 - hgt
        front = -f3
        o = np.array([c[0], 0.0, c[1]]) - f3 * 0.32
        a = s3 * (wd / 2)
        p0 = o - a + up * z0
        p1 = o + a + up * z0
        p2 = o + a + up * (z0 + hgt)
        p3 = o - a + up * (z0 + hgt)
        det.quad(p0, p1, p2, p3, (5, _rgba(255, 255, 255), base, size), front)
        back = o + f3 * 0.04
        q = [back - a + up * z0, back + a + up * z0, back + a + up * (z0 + hgt), back - a + up * (z0 + hgt)]
        det.quad(q[1], q[0], q[3], q[2], (0, _rgba(*beam), 0, 0), f3, ((0, 0),) * 4)


def add_fork_details(scrm_path, fork, centre_m, seams=None):
    """Gore island, ground aprons, sign gantry and nose chevron of a built fork, appended to
    the exported leg. centre_m: (N, 2) centre-line points (metres) of the leg's last few
    hundred metres, to find the library's ground texture next to the road. seams: {arm:
    (next leg's name, region, blocker points (N, 3) metres or None)}: seam line and stage gate
    at that arm's end (add_seam_marks)."""
    from scrm_io import load_scrm
    s = load_scrm(scrm_path)
    det = Details(s)
    M = 1.0 / UNITS
    y = fork.E[1] * M
    gm = ground_material(s, centre_m, 0.5 * fork.W * M, y=y)
    notes = []
    if gm:
        base, size, rep, colour = gm
        ground = (5, _rgba(255, 255, 255), base, size)
        notes.append("ground texture %d/%d, repeat %.1f m" % (base, size, rep))
    else:
        rep, colour = 8.0, (96, 110, 70)
        ground = (0, _rgba(*colour), 0, 0)
        notes.append("ground: flat colour")
    up = (0.0, 1.0, 0.0)
    L, R = fork.arms["left"], fork.arms["right"]
    tile = rep * UNITS
    # Aprons outside each arm (below road level: the leg's own ground tiles cover them).
    for arm in (L, R):
        us = np.arange(0.0, fork.length + 1e-6, tile)
        if us[-1] < fork.length - 1e-6:
            us = np.append(us, fork.length)
        O, n = arm.at(arm.O, us), arm.at(arm.n, us)
        nrm = n / np.linalg.norm(n, axis=1, keepdims=True)
        steps = int(math.ceil(APRON / rep))
        for i in range(len(us) - 1):
            for j in range(steps):
                d0, d1 = j * tile, (j + 1) * tile
                q = [O[i] + nrm[i] * d0, O[i + 1] + nrm[i + 1] * d0, O[i + 1] + nrm[i + 1] * d1, O[i] + nrm[i] * d1]
                q = [(p[0] * M, y - 0.15, p[1] * M) for p in q]
                det.quad(q[0], q[1], q[2], q[3], ground, up)
    # Gore island between the inner edges, from the nose to the ends.
    us = np.arange(fork.nose_u, fork.length + 1e-6, tile)
    if us[-1] < fork.length - 1e-6:
        us = np.append(us, fork.length)
    PL, PR = L.at(L.P, us), R.at(R.P, us)
    across = int(max(1, math.ceil(float(np.max(np.hypot(*(PL - PR).T))) / tile)))
    for i in range(len(us) - 1):
        for j in range(across):
            a0, a1 = j / across, (j + 1) / across
            q = [PL[i] + (PR[i] - PL[i]) * a0, PL[i] + (PR[i] - PL[i]) * a1,
                 PL[i + 1] + (PR[i + 1] - PL[i + 1]) * a1, PL[i + 1] + (PR[i + 1] - PL[i + 1]) * a0]
            q = [(p[0] * M, y + 0.03, p[1] * M) for p in q]
            det.quad(q[0], q[1], q[2], q[3], ground, up)
    # Sign gantry across the widened road before the nose.
    ug = max(10.0 * UNITS, fork.widen - GANTRY_BACK * UNITS)
    f = np.array(fork.forward)
    lo = L.at(L.O, np.array([ug]))[0] * M
    ro = R.at(R.O, np.array([ug]))[0] * M
    boards = []
    for arm, text, arrow in ((L, fork.signs[0], -1), (R, fork.signs[1], 1)):
        if not text:
            continue
        c = arm.at(arm.centre(), np.array([ug]))[0] * M
        width = float(np.interp(ug, arm.u, arm.w)) * M
        boards.append((c, min(10.0, 0.42 * width), det.image(sign_image(text.upper(), arrow))))
    if boards:
        _gantry(det, lo, ro, y, f, boards)
    # Chevron board at the nose.
    base, size = det.image(chevron_image())
    nz = np.array([fork.nose[0], fork.nose[2]]) * M + f * 4.0
    side = np.array([f[1], -f[0]])
    a3 = np.array([side[0], 0, side[1]]) * 1.3
    o = np.array([nz[0], 0, nz[1]])
    p0, p1 = o - a3 + np.array([0, y + 0.5, 0]), o + a3 + np.array([0, y + 0.5, 0])
    p2, p3 = o + a3 + np.array([0, y + 1.5, 0]), o - a3 + np.array([0, y + 1.5, 0])
    det.quad(p0, p1, p2, p3, (5, _rgba(255, 255, 255), base, size), (-f[0], 0, -f[1]))
    det.oriented_box((nz[0], y + 0.25, nz[1]), a3 * 0.08 / 1.3, (0, 0.25, 0), (f[0] * 0.08, 0, f[1] * 0.08), _rgba(60, 60, 60))
    # Seams at the arm ends.
    for key, (name, region, blockers) in (seams or {}).items():
        notes += ["%s arm: %s" % (key, n) for n in add_seam_marks(det, fork.arms[key], y, name, region, blockers)]
    det.apply(scrm_path)
    return notes + ["details: %d triangles, atlas now %d rows" % (len(det.idx) // 3, s.atlas_h)]


def add_finish(scrm_path, port, text):
    """Finish gantry (our own chequered board with the destination's name) across the road
    at a port (units, as seen driving)."""
    from scrm_io import load_scrm
    s = load_scrm(scrm_path)
    det = Details(s)
    M = 1.0 / UNITS
    left = np.array([port.left[0], port.left[2]]) * M
    right = np.array([port.right[0], port.right[2]]) * M
    y = port.mid()[1] * M
    h = port.heading()
    f = np.array([math.cos(h), math.sin(h)])
    mid = 0.5 * (left + right)
    wd = min(14.0, 0.6 * float(np.linalg.norm(right - left)))
    _gantry(det, left, right, y, f, [(mid, wd, det.image(finish_image(text.upper())))])
    # A chequered line on the road.
    base, size = det.image(finish_image(""))
    p = [left, right, right + f * 2.0, left + f * 2.0]
    q = [(c[0], y + 0.02, c[1]) for c in p]
    det.quad(q[0], q[1], q[2], q[3], (5, _rgba(255, 255, 255), base, size), (0, 1, 0),
             ((0, 24 * 256 / 72), (256, 24 * 256 / 72), (256, 0), (0, 0)))
    det.apply(scrm_path)
    return ["finish gantry \"%s\"" % text]
