r"""Builds the 3D cockpits, drivers and wipers of the Screamer cars (cockpit.bin for the engine).

    python tools\cockpit3d.py EXTRACT_DIR MAPn TRACK.scrm OUT_cockpit.bin [--cars 0,1,..] [--round1]
        [--dial-hd UPSCALED_DIR]

EXTRACT_DIR: the extracted game archives (work\extract); MAPn: the track whose palette colours the
dashboards (MAPnH\MAPn.COL); TRACK.scrm: a track exported by tools/export_track.py (the car
bodies, their glass and decals, and the texture atlas); the engine loads OUT next to the track
(<track>_cockpit.bin) or through --cockpit FILE. Everything written is derived from the user's
copy of the game: keep it local (work\), never commit or redistribute it.

Per car model (AUTO00..06) the tool writes:
- the dashboard, modelled in 3D after the car's original cockpit picture (GAME\COCKnnAH.PKC, the
  in-car view of the game) by tools/dash3d.py: a dash body across the whole cabin, the binnacle
  hood, recessed dial tubes with bezels, faces (the picture's dials, upscaled) and glass, vents,
  knobs, lamps, displays, consoles, glovebox, door cards. From the eye it lines up with the
  picture; from anywhere else it is a real volume. Night parts: the dial glow overlay, switched
  lamps and displays, dial glass, the instrument light (model fields 54..63). --round1 builds
  round 1's dashboard instead (the picture projected from the eye onto a relief).
- the cabin seen from inside: every body face that the eye sees from behind (roof, pillars,
  doors, floor, bulkhead) duplicated inwards in the interior trim (dark grey, the headliner a
  lighter fabric grey); the alpha-tested window-frame decals keep their outline, so the window
  openings from inside are the ones seen from outside (their alpha is blurred so that the
  engine's bilinear cut draws smooth edges at close range instead of the texel staircase).
- seats, centre console and gear lever, rear-view mirror (pattern 8: ray-traced mirror, aimed
  through the rear window and over the engine cover),
  steering wheel with gloved hands, the driver (helmet with visor, suit, legs), arm segments
  for the engine's two-bone IK, gauge needles, wipers (pivot at the windscreen base).
Animated parts are separate parts with their pivot and axis; the engine turns them.

cockpit.bin (little endian):
    char magic[4] "SCKP", u32 version (2; version 1 = round 1: no night parts, fields 0..53)
    u32 modelCount, u32 partCount, u32 vertexCount, u32 indexCount, u32 atlasRows
    models[modelCount]: 64 floats (see MODEL_FIELDS)
    parts[partCount]: char name[32], u32 model, u32 kind, u32 indexStart, u32 indexCount, float p[12]
        (kinds: src/Cockpit.h; 12 glow p[6] emission, 13 lamp p[6] function / p[7] gear / p[8]
        emission, 14 dial glass; needles p[8] = glow at night)
    vertices[vertexCount]: the engine Vertex (48 bytes); patterns 5 / 6 address the cockpit atlas
        (texBase relative to its first row: the engine appends the atlas below its own)
    u32 indices[indexCount] (relative to these vertices)
    u8 atlas[atlasRows * 256 * 4] (RGBA8, 256 texels wide, .MLB addressing)
Model space as the .scrm cars: metres, +X = the car's left, +Y up, -Z = forward. Rotations follow
DirectXMath (XMMatrixRotationAxis, row vectors): a positive angle turns clockwise when seen from
the tip of the axis.
"""

from contextlib import nullcontext
import io
import json
import math
import os
import re
import struct
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dash3d  # noqa: E402  (the 3D dashboards, round 2)
import scr3d  # noqa: E402  (the cars' own models: their wheel pivots identify the Shadow)

VERTEX = np.dtype([("pos", "<f4", 3), ("n", "<f4", 3), ("uv", "<f4", 2), ("color", "<u4"), ("pattern", "<u4"),
                   ("tb", "<u4"), ("ts", "<u4")])
PATTERN_FLAT, PATTERN_ATLAS, PATTERN_ALPHA, PATTERN_MIRROR = 0, 5, 6, 8  # 7: content packs
PATTERN_SHADE, PATTERN_GLASS = 0x4000, 0x8000
INNER_SKIN_RGBA = 26 | (26 << 8) | (28 << 16) | (255 << 24)  # tools/export_track.py (glitch-fixes)

# Part kinds (engine: src/Cockpit.h).
KIND_STATIC, KIND_WHEEL, KIND_DRIVER = 1, 2, 3
KIND_UPPER_L, KIND_UPPER_R, KIND_FORE_L, KIND_FORE_R = 4, 5, 6, 7
KIND_NEEDLE_SPEED, KIND_NEEDLE_RPM, KIND_NEEDLE_AUX, KIND_WIPER = 8, 9, 10, 11
# Round 2 (tools/dash3d.py): instrument glow overlay, switched lamps, dial glass.
KIND_GLOW, KIND_LAMP, KIND_COVER = 12, 13, 14

MODEL_FIELDS = [
    ("eye", 3), ("pitch", 1), ("fov", 1),                         # 0..4
    ("wiper_normal", 3), ("wiper_count", 1), ("wiper_sweep", 1),  # 5..9
    ("wiper_r0", 1), ("wiper_r1", 1),                             # 10, 11
    ("wiper_pivot_a", 3), ("wiper_pivot_b", 3), ("wiper_park", 3),  # 12..20
    ("hip", 3), ("shoulder_l", 3), ("shoulder_r", 3),             # 21..29
    ("upper_len", 1), ("fore_len", 1), ("pole_l", 3),             # 30..34
    ("wheel_centre", 3), ("wheel_axis", 3), ("steer_ratio", 1), ("wheel_max", 1),  # 35..42
    ("wrist_l", 3), ("wrist_r", 3),                               # 43..48
    ("speed_full", 1), ("rpm_full", 1), ("redline", 1),           # 49..51
    ("cabin_floor", 1), ("cabin_roof", 1),                        # 52, 53
    # version 2 (round 2): the instrument light (one local light at night), model space
    ("dash_light", 3), ("dash_light_dir", 3), ("dash_light_color", 3), ("dash_light_range", 1),  # 54..63
]
FILE_VERSION = 2

# Reference projection of the original pictures: 640x400 shown 4:3, vertical field of view 58
# degrees (74 horizontal: the engine's interior camera), pitched down per car (see Cockpit.pitch).
REF_VFOV = 58.0
ART_W, ART_H = 640, 400

# Per car, the remaster's own design of the cabin: the driver's seat (the seat's centre across the
# car) and eye (height and fore-aft position), model space, and the wipers (a tandem pair or one
# central blade; the original has none). The gauges (each dial's pivot, face radius, the angles of
# its zero and full-scale marks and its full scale), the rows above which the picture is not dash
# (canopy struts and the car's body seen through the canopy) and round 1's binnacle (the instrument
# hood as a rounded rectangle, when round 1 is built) are measured on the user's own picture
# (Art.gauges, Art.canopy, Art.binnacle; dash3d.measure_gauges, measure_canopy, measure_hood); no
# picture value is written here.
CARS = {
    0: dict(seat_x=0.55, eye=(1.10, 0.38), wipers=2),
    1: dict(seat_x=0.50, eye=(1.26, 0.80), wipers=1),
    2: dict(seat_x=0.52, eye=(1.13, 0.30), wipers=1),
    3: dict(seat_x=0.52, eye=(1.35, 0.42), wipers=2),
    4: dict(seat_x=0.45, eye=(1.32, 0.40), wipers=1),
    5: dict(seat_x=0.55, eye=(1.15, 0.80), wipers=2),
    6: dict(seat_x=0.00, eye=(1.38, 0.72), wipers=1),
}


# ---- input ------------------------------------------------------------------------------------

def read_scrm(path):
    with open(path, "rb") as source:
        b = source.read()
    if b[:4] != b"SCRM":
        raise SystemExit("%s is not a .scrm file" % path)
    nv, ni, nparts, aw, ah, npaths = struct.unpack_from("<6I", b, 8)
    o = 8 + 24 + 4 + 24
    parts = []
    for _ in range(nparts):
        name = b[o:o + 32].split(b"\0")[0].decode()
        s, n, kind, owner = struct.unpack_from("<4I", b, o + 32)
        off = struct.unpack_from("<3f", b, o + 48)
        radius, = struct.unpack_from("<f", b, o + 60)
        parts.append(dict(name=name, start=s, count=n, kind=kind, owner=owner, offset=off, radius=radius))
        o += 64
    v = np.frombuffer(b, VERTEX, nv, o).copy()
    o += 48 * nv
    idx = np.frombuffer(b, "<u4", ni, o).astype(np.int64)
    o += 4 * ni
    atlas = np.frombuffer(b, np.uint8, aw * ah * 4, o).reshape(ah, aw, 4).copy()
    return dict(parts=parts, v=v, idx=idx, atlas=atlas)


def load_palette(path):
    c = open(path, "rb").read()
    return np.array([(x * 255 + 31) // 63 for x in c[:768]], np.uint8).reshape(256, 3)


def read_pkc(path, width=ART_W):
    """Full-screen run-length picture: i32 stream, negative = skip, positive = count + indices."""
    b = open(path, "rb").read()
    o = pos = 0
    runs = []
    while o + 4 <= len(b):
        n = struct.unpack_from("<i", b, o)[0]
        o += 4
        if n < 0:
            pos -= n
        else:
            runs.append((pos, b[o:o + n]))
            pos += n
            o += n
    h = max(ART_H, (pos + width - 1) // width)
    idx = np.zeros(width * h, np.uint8)
    mask = np.zeros(width * h, bool)
    for p, d in runs:
        idx[p:p + len(d)] = np.frombuffer(d, np.uint8)
        mask[p:p + len(d)] = True
    return idx.reshape(h, width)[:ART_H], mask.reshape(h, width)[:ART_H]


# ---- math -------------------------------------------------------------------------------------

def nrm(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def rot_axis(axis, angle):
    """3x3 of DirectXMath's XMMatrixRotationNormal (row vectors: v' = v @ M)."""
    x, y, z = nrm(axis)
    s, c = math.sin(angle), math.cos(angle)
    t = 1.0 - c
    return np.array([[t * x * x + c, s * z + t * x * y, t * z * x - s * y],
                     [t * x * y - s * z, t * y * y + c, s * x + t * y * z],
                     [s * y + t * z * x, t * y * z - s * x, t * z * z + c]])


def frame_from(fwd, up_hint):
    """Orthonormal rows (right, up, fwd), left-handed (right = up x fwd)."""
    f = nrm(fwd)
    r = nrm(np.cross(up_hint, f))
    u = np.cross(f, r)
    return np.stack([r, u, f])


def ray_tris(o, d, T):
    """Möller-Trumbore, all rays o (N,3), d (N,3) against triangles T (M,3,3): nearest t (inf)."""
    e1 = T[:, 1] - T[:, 0]
    e2 = T[:, 2] - T[:, 0]
    o = np.atleast_2d(o)[:, None, :]
    d = np.atleast_2d(d)[:, None, :]
    p = np.cross(d, e2[None])
    det = (e1[None] * p).sum(-1)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = o - T[None, :, 0]
    u = (s * p).sum(-1) * inv
    q = np.cross(s, e1[None])
    v = (d * q).sum(-1) * inv
    t = (e2[None] * q).sum(-1) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6)
    t = np.where(hit, t, np.inf)
    return t.min(1), t.argmin(1)


# ---- mesh -------------------------------------------------------------------------------------

def rgba(c, a=255):
    r, g, b = [int(max(0, min(255, round(x)))) for x in c[:3]]
    return r | (g << 8) | (b << 16) | (a << 24)


def blur(a, sigma, axes=(0, 1)):
    """Separable Gaussian blur (edge texels repeated) along the given axes."""
    r = max(1, int(math.ceil(3 * sigma)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    out = np.asarray(a, float)
    for ax in axes:
        pad = [(0, 0)] * out.ndim
        pad[ax] = (r, r)
        p = np.pad(out, pad, mode="edge")
        out = sum(k[i] * np.take(p, range(i, i + out.shape[ax]), axis=ax) for i in range(2 * r + 1))
    return out


def smooth_alpha(alpha, sigma=0.9, widen=1.3):
    """Alpha-tested edges for magnification: the binary mask blurred, so that the engine's
    bilinear coverage cut at 0.5 follows the outline's mean line instead of its texel staircase
    (the window-frame copies are seen from 0.5 m: a texel spans dozens of pixels). Scaled by
    `widen`: integration's exporter backs every see-through decal with a reversed copy of itself
    (the original sharp cut, 1.2 cm behind this copy from the eye); x1.3 moves the smooth cut just
    far enough out to cover that staircase on every car (MAP1: up to 6 texels of it showed at
    x1.0, none at x1.3; the copy grows by 2 % of the texture)."""
    return np.clip(np.round(blur(alpha.astype(float), sigma) * widen), 0, 255).astype(np.uint8)


class Mesh:
    """Triangles with the engine's vertex layout. Front faces are clockwise seen from outside,
    i.e. cross(p1 - p0, p2 - p0) points out of the surface."""

    def __init__(self):
        self.P, self.N, self.UV, self.C, self.PAT, self.TB, self.TS, self.T = [], [], [], [], [], [], [], []
        self.bake = []  # per vertex: True = flat colour gets the baked light term
        self.G = []     # per vertex: gloss of the baked sheen (dash3d materials; 0 = matt)
        self.A = []     # per vertex: ambient occlusion factor of the bake (1 = open)

    def vert(self, p, n, color, uv=(0.0, 0.0), pat=PATTERN_FLAT, tb=0, ts=0, bake=True, gloss=0.0, ao=1.0):
        self.P.append(np.asarray(p, float))
        self.N.append(nrm(n))
        self.UV.append(uv)
        self.C.append(np.asarray(color, float))
        self.PAT.append(pat)
        self.TB.append(tb)
        self.TS.append(ts)
        self.bake.append(bake)
        self.G.append(gloss)
        self.A.append(ao)
        return len(self.P) - 1

    def tri(self, a, b, c, out=None):
        if out is not None:
            n = np.cross(self.P[b] - self.P[a], self.P[c] - self.P[a])
            if np.dot(n, out) < 0:
                b, c = c, b
        self.T.append((a, b, c))

    def quad(self, a, b, c, d, out=None):
        self.tri(a, b, c, out)
        self.tri(a, c, d, out)

    def add(self, other):
        base = len(self.P)
        for k in range(len(other.P)):
            self.vert(other.P[k], other.N[k], other.C[k], other.UV[k], other.PAT[k], other.TB[k], other.TS[k],
                      other.bake[k], other.G[k], other.A[k])
        self.T += [(a + base, b + base, c + base) for a, b, c in other.T]

    def transformed(self, M, t):
        m = Mesh()
        m.add(self)
        m.P = [p @ M + t for p in m.P]
        m.N = [nrm(n @ M) for n in m.N]
        return m

    def tris(self):
        return len(self.T)


def superellipsoid(m, centre, half, color, rot=np.eye(3), e1=0.35, e2=0.35, nu=8, nv=6, vmin=-0.5, vmax=0.5):
    """Rounded box / ellipsoid: half extents (x, y, z) in the local frame rot (rows = local axes in
    model space); e = 1 sphere, 0.2 box with rounded edges. vmin / vmax: latitude range (x pi)."""
    def sp(c, e):
        return np.sign(c) * np.abs(c) ** e

    centre = np.asarray(centre, float)
    a, b, c = half
    ring = []
    for j in range(nv + 1):
        v = math.pi * (vmin + (vmax - vmin) * j / nv)
        row = []
        for i in range(nu):
            u = 2 * math.pi * i / nu - math.pi
            cv, sv, cu, su = math.cos(v), math.sin(v), math.cos(u), math.sin(u)
            p = np.array([a * sp(cv, e1) * sp(cu, e2), b * sp(sv, e1), c * sp(cv, e1) * sp(su, e2)])
            n = np.array([sp(cv, 2 - e1) * sp(cu, 2 - e2) / a, sp(sv, 2 - e1) / b, sp(cv, 2 - e1) * sp(su, 2 - e2) / c])
            if np.linalg.norm(n) < 1e-9:
                n = np.array([0.0, 1.0 if v > 0 else -1.0, 0.0])
            row.append(m.vert(centre + p @ rot, nrm(n) @ rot, color))
        ring.append(row)
    for j in range(nv):
        for i in range(nu):
            i2 = (i + 1) % nu
            a0, a1, b0, b1 = ring[j][i], ring[j][i2], ring[j + 1][i], ring[j + 1][i2]
            out = (m.N[a0] + m.N[a1] + m.N[b0] + m.N[b1])
            if np.linalg.norm(m.P[a0] - m.P[a1]) > 1e-7:
                m.tri(a0, a1, b1, out)
            if np.linalg.norm(m.P[b0] - m.P[b1]) > 1e-7:
                m.tri(a0, b1, b0, out)
    return m


def tube(m, pts, radii, color, sides=8, up=(0.0, 1.0, 0.0), caps=True, flat=1.0):
    """Tube through points with radii (circular, or flattened by `flat` along the side axis)."""
    pts = [np.asarray(p, float) for p in pts]
    rings = []
    for k, (p, r) in enumerate(zip(pts, radii)):
        d = nrm(pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)])
        s = np.cross(d, up)
        if np.linalg.norm(s) < 1e-6:
            s = np.cross(d, (1.0, 0.0, 0.0))
        s = nrm(s)
        w = np.cross(s, d)
        row = []
        for i in range(sides):
            a = 2 * math.pi * i / sides
            off = s * math.cos(a) * r * flat + w * math.sin(a) * r
            row.append(m.vert(p + off, s * math.cos(a) / flat + w * math.sin(a), color))
        rings.append(row)
    for k in range(len(rings) - 1):
        for i in range(sides):
            i2 = (i + 1) % sides
            out = m.N[rings[k][i]] + m.N[rings[k][i2]]
            m.quad(rings[k][i], rings[k][i2], rings[k + 1][i2], rings[k + 1][i], out)
    if caps:
        for k, sgn in ((0, -1.0), (len(rings) - 1, 1.0)):
            d = nrm(pts[-1] - pts[0]) * sgn
            c = m.vert(pts[k] + d * radii[k] * 0.35, d, color)
            for i in range(sides):
                m.tri(c, rings[k][i], rings[k][(i + 1) % sides], d)
    return m


def torus(m, centre, axis, R, r, color, nu=24, nv=6, up_hint=(0.0, 1.0, 0.0), arc=(0.0, 2 * math.pi)):
    axis = nrm(axis)
    e1 = nrm(np.cross(axis, np.cross(up_hint, axis)))  # in-plane "up"
    e2 = np.cross(axis, e1)
    closed = abs(arc[1] - arc[0] - 2 * math.pi) < 1e-6
    count = nu if closed else nu + 1
    ring = []
    for i in range(count):
        a = arc[0] + (arc[1] - arc[0]) * i / nu
        radial = e1 * math.cos(a) + e2 * math.sin(a)
        row = []
        for j in range(nv):
            b = 2 * math.pi * j / nv
            n = radial * math.cos(b) + axis * math.sin(b)
            row.append(m.vert(centre + radial * R + n * r, n, color))
        ring.append(row)
    for i in range(nu if closed else nu):
        i2 = (i + 1) % count if closed else i + 1
        for j in range(nv):
            j2 = (j + 1) % nv
            out = m.N[ring[i][j]] + m.N[ring[i2][j2]]
            m.quad(ring[i][j], ring[i2][j], ring[i2][j2], ring[i][j2], out)
    return m


def disc(m, centre, normal, radius, color, sides=12, ry=None, up_hint=(0.0, 1.0, 0.0), pat=PATTERN_FLAT):
    n = nrm(normal)
    u = nrm(np.cross(n, np.cross(up_hint, n)))
    s = np.cross(n, u)
    c = m.vert(centre, n, color, pat=pat)
    ring = [m.vert(centre + s * math.cos(2 * math.pi * i / sides) * radius +
                   u * math.sin(2 * math.pi * i / sides) * (radius if ry is None else ry), n, color, pat=pat)
            for i in range(sides)]
    for i in range(sides):
        m.tri(c, ring[i], ring[(i + 1) % sides], n)
    return m


def box(m, centre, half, color, rot=np.eye(3)):
    return superellipsoid(m, centre, half, color, rot, e1=0.12, e2=0.12, nu=8, nv=4)


# ---- atlas ------------------------------------------------------------------------------------

class Atlas:
    """Rows of 256 RGBA8 texels holding materials of at most 256 texels wide (.MLB addressing:
    texel = base + v * 256 + u). add() returns a placeholder texBase (-1 - id) resolved by pack():
    all materials are packed together, tallest first, into shelves, side by side when they fit."""

    def __init__(self):
        self.images = []
        self.base = []

    def add(self, img):
        h, w = img.shape[:2]
        assert w <= 256
        self.images.append(img)
        return -1 - (len(self.images) - 1), (w - 1) | ((h - 1) << 16)

    def pack(self):
        order = sorted(range(len(self.images)), key=lambda i: (-self.images[i].shape[0], -self.images[i].shape[1]))
        shelves = []  # [y, height, used width]
        self.base = [0] * len(self.images)
        height = 0
        for i in order:
            h, w = self.images[i].shape[:2]
            for sh in shelves:
                if sh[2] + w <= 256 and h <= sh[1]:
                    break
            else:
                sh = [height, h, 0]
                shelves.append(sh)
                height += h
            self.base[i] = (sh[0], sh[2])
            sh[2] += w
        self.rows = np.zeros((height, 256, 4), np.uint8)
        for i, img in enumerate(self.images):
            y, x = self.base[i]
            self.rows[y:y + img.shape[0], x:x + img.shape[1]] = img
        return self.rows

    def resolve(self, tb):
        if tb >= 0:
            return tb
        y, x = self.base[-1 - tb]
        return y * 256 + x

    def data(self):
        return self.rows


# ---- car analysis -----------------------------------------------------------------------------

def model_pivots(extract, track, name):
    """The wheel pivots (scr3d.wheel_pivots) of the car model whose exported body is NAME, read from the user's
    extraction: tools/export_track.py exports the member AUTOnn.3DX of the track's graphics archive (the folder
    <track>H) as the body autonn. None when NAME is not such a body or the extraction has no such member."""
    if re.fullmatch(r"auto[0-9]{2}", name, re.IGNORECASE) is None:
        return None
    path = os.path.join(extract, track + "H", name.upper() + ".3DX")
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as source:
        return scr3d.wheel_pivots(scr3d.parse_object(source.read()))


def model_title(extract, name):
    """The name of the car model whose exported body is NAME (autonn), as the user's files give it: its first entry in
    LOCAL/CARDAT.TXT of the extraction, read by the engine's rules (src/S1Select.cpp): lines starting with '*' are
    comments, the rest are trimmed of spaces and tabs and blank ones skipped; six lines per car (name, gearbox, top
    speed, grip, acceleration, bonus flag), each model listed as an automatic then a manual, so model nn's first entry
    is entry 2 * nn; the list ends at the first group that is not well formed. None when NAME is not such a body, the
    text is missing or holds no such entry, or the name is not printable ASCII (the dial's font draws ASCII)."""
    match = re.fullmatch(r"auto([0-9]{2})", name, re.IGNORECASE)
    path = os.path.join(extract, "LOCAL", "CARDAT.TXT")
    if match is None or not os.path.isfile(path):
        return None
    with open(path, "rb") as source:
        lines = []
        for raw in source.read().split(b"\n"):
            raw = raw[:-1] if raw.endswith(b"\r") else raw
            line = raw.rstrip(b" \t\r").lstrip(b" \t")
            if line and not raw.startswith(b"*"):
                lines.append(line)

    def integer(text, low, high):
        return 0 < len(text) <= 6 and text.isdigit() and low <= int(text) <= high

    entry = 2 * int(match.group(1))
    for start in range(0, 6 * (entry + 1), 6):
        group = lines[start:start + 6]
        if (len(group) < 6 or integer(group[0], 0, 999999) or not integer(group[1], 0, 1)
                or not integer(group[2], 1, 9999) or not integer(group[3], 0, 4) or not integer(group[4], 0, 4)
                or not integer(group[5], 0, 1)):
            return None
    title = lines[6 * entry]
    return title.decode("ascii") if all(0x20 <= c < 0x7F for c in title) else None


class Car:
    def __init__(self, scrm, model, source_pivots=None, title=None):
        self.model = model
        # The wheel pivots of the car's own model in the user's files (model_pivots), when known: the Shadow's identity
        # guard (tools/shadow_interior.py) compares the exported wheels with them.
        self.source_pivots = source_pivots
        # The car's name in the user's files (model_title), when known: the Shadow's dials carry it.
        self.title = title
        body = next(p for p in scrm["parts"] if p["kind"] == 1 and p["owner"] == model)
        self.name = body["name"]
        self.parts = scrm["parts"]
        self.body_revision = body.get("radius", 0.)
        v, idx = scrm["v"], scrm["idx"]
        tri = idx[body["start"]:body["start"] + body["count"]].reshape(-1, 3)
        # feat/glitch-fixes' exporter adds a dark inner skin to car bodies (every body polygon
        # again, reversed, flat colour 26/26/28): not body for the cockpit's ray tests.
        first = v[tri[:, 0]]
        skin = ((first["pattern"] & 0xFF) == PATTERN_FLAT) & (first["color"] == INNER_SKIN_RGBA)
        tri = tri[~skin]
        self.skin_faces = int(skin.sum())
        self.tri_v = tri
        self.T = v["pos"][tri].astype(float)
        pat = v["pattern"][tri[:, 0]]
        self.pattern = pat
        self.glass = (pat & PATTERN_GLASS) != 0
        self.decal = ((pat & 0xFF) == PATTERN_ALPHA)
        self.layer = (pat >> 8) & 0x3F
        n = np.cross(self.T[:, 1] - self.T[:, 0], self.T[:, 2] - self.T[:, 0])
        self.area = np.linalg.norm(n, axis=1) / 2
        self.Nf = nrm(n)
        self.v = v
        self.atlas = scrm["atlas"]
        self.wheels = [p for p in scrm["parts"] if p["kind"] == 2 and p["owner"] == model]

    def texel_colour(self, t, bary=(1 / 3, 1 / 3, 1 / 3)):
        vv = self.v[self.tri_v[t]]
        p = int(vv["pattern"][0]) & 0xFF
        if p not in (5, 6):
            c = int(vv["color"][0])
            return np.array([c & 255, (c >> 8) & 255, (c >> 16) & 255], float)
        uv = (vv["uv"] * np.asarray(bary)[:, None]).sum(0)
        tb, ts = int(vv["tb"][0]), int(vv["ts"][0])
        mu, mv = ts & 0xFFFF, ts >> 16
        u = min(max(int(uv[0] * (mu + 1) / 256), 0), mu)
        w = min(max(int(uv[1] * (mv + 1) / 256), 0), mv)
        a = tb + w * 256 + u
        return self.atlas[a >> 8, a & 255, :3].astype(float)

    def paint(self):
        """Dominant paint colour and an accent colour, from texels sampled on the body's top and
        side faces (glass and decals excluded)."""
        rng = np.random.default_rng(self.model)
        cols, wts = [], []
        upper = ((self.T[:, :, 1].mean(1) > 0.55) & ((self.Nf[:, 1] > 0.3) | (np.abs(self.Nf[:, 0]) > 0.6))
                 & ((self.pattern >> 29) != 6))  # Accessories must not change the car's livery/driver colours.
        for t in np.nonzero(~self.glass & ~self.decal & (self.area > 1e-4) & upper)[0]:
            for _ in range(max(1, int(self.area[t] * 40))):
                b = rng.dirichlet((1, 1, 1))
                cols.append(self.texel_colour(t, b))
                wts.append(1.0)
        cols = np.array(cols)
        q = (cols // 32).astype(int)
        keys = q[:, 0] * 64 + q[:, 1] * 8 + q[:, 2]
        lit = cols.max(1) > 40  # panel lines and shadows painted in black do not count as paint
        uniq, cnt = np.unique(keys[lit], return_counts=True)
        order = uniq[np.argsort(-cnt)]
        dom = cols[keys == order[0]].mean(0) if lit.mean() > 0.5 else cols[~lit].mean(0)

        def sat(c):
            return (c.max() - c.min()) / max(c.max(), 1)

        accent = None
        for k in order[1:]:
            c = cols[keys == k].mean(0)
            if sat(c) > 0.45 and c.max() > 90 and np.abs(c - dom).sum() > 120:
                accent = c
                break
        if accent is None:
            accent = np.array([200.0, 30.0, 25.0])
        return dom, accent

    def glass_info(self):
        g = self.T[self.glass]
        gn = self.Nf[self.glass]
        ws = (gn[:, 2] < -0.15) & (np.abs(gn[:, 0]) < 0.45)  # windscreen: faces looking forward-up
        return g, gn, ws


def roof_above(car, x, z):
    """Lowest body / glass surface above (x, z) seen from inside (ray up from y = 0.5)."""
    t, _ = ray_tris(np.array([[x, 0.5, z]]), np.array([[0.0, 1.0, 0.0]]), car.T)
    return 0.5 + t[0]


def floor_below(car, x, z, y=0.9):
    t, _ = ray_tris(np.array([[x, y, z]]), np.array([[0.0, -1.0, 0.0]]), car.T)
    return y - t[0]


# ---- the original picture -----------------------------------------------------------------------

class Art:
    read_panel = staticmethod(read_pkc)

    def __init__(self, extract, model, pal, spec):
        idx, mask = read_pkc(os.path.join(extract, "GAME", "COCK%02dAH.PKC" % model))
        self.extract = extract
        self.palette = pal
        self.rgb = pal[idx].astype(np.uint8)
        self.mask = mask.copy()
        self.opaque = mask.copy()
        # The gauges, measured on the whole picture: (name, X, Y, face radius, zero and full-scale
        # angles, full scale), dash3d.gauge_rows.
        self.measured_gauges = dash3d.measure_gauges(self.rgb, mask)
        self.gauges = dash3d.gauge_rows(self.measured_gauges)
        # Not dash: the rows above the canopy's line, measured on the picture (canopy struts and the
        # car's body seen through the canopy; none on most pictures).
        self.canopy = dash3d.measure_canopy(self.rgb, mask, self.measured_gauges)
        if self.canopy is not None:
            self.mask &= np.arange(ART_H)[:, None] >= self.canopy[None, :]
        # Bonnet paint along the top of the dash (the car seen over the dash): cut, the real bonnet
        # shows there. Saturated, not tan leather, within the first rows of each column.
        hsv = np.array(Image.fromarray(self.rgb).convert("HSV")).astype(float)
        paint = (hsv[..., 1] > 120) & (hsv[..., 2] > 60) & ~((hsv[..., 0] > 12) & (hsv[..., 0] < 32) & (hsv[..., 1] < 175))
        self.cut = np.zeros_like(self.mask)
        for x in range(ART_W):
            col = np.nonzero(self.mask[:, x])[0]
            if not len(col):
                continue
            y = col[0]
            while y < min(col[0] + 34, ART_H) and paint[y, x]:
                self.mask[y, x] = False
                self.cut[y, x] = True
                y += 1
        self.top = np.array([np.nonzero(self.mask[:, x])[0][0] if self.mask[:, x].any() else ART_H for x in range(ART_W)])

    def layout(self, spec, gauges):
        """A car's round 2 layout (dash3d.DASH) on this picture: its gauge dials on the measured
        gauges (gauge rows), its shape measured (dash3d.measure_cluster on the whole picture,
        dash3d.measure_bands on the dash), its materials' sample boxes measured on the dash
        (dash3d.measure_samples)."""
        cluster = dash3d.measure_cluster(self.rgb, self.opaque, self.measured_gauges)
        bands = dash3d.measure_bands(self.rgb, self.mask, len(spec.get("bands", [])))
        self.shape = dict(brow=cluster["brow"], lip_skip=cluster["lip_skip"], bands=bands,
                          canopy=self.canopy is not None)
        shaped = dash3d.with_shape(dash3d.with_gauges(spec, gauges), cluster, bands)
        self.samples = dash3d.measure_samples(self.rgb, self.mask, self.measured_gauges, shaped)
        self.shape["samples"] = {name: None if v["colour"] is None else [int(round(c)) for c in v["colour"]]
                                 for name, v in self.samples.items()}
        return dash3d.with_samples(shaped, self.samples)

    def binnacle(self):
        """Round 1's binnacle (a rounded rectangle x0, y0, x1, y1, corner radius): the instrument hood
        measured on the whole picture around the gauges (dash3d.measure_hood, dash3d.fit_binnacle)."""
        outline = dash3d.measure_hood(self.rgb, self.opaque, self.measured_gauges)
        return dash3d.fit_binnacle(outline, self.measured_gauges, ART_H)

    def colour_region(self, test):
        hsv = np.array(Image.fromarray(self.rgb).convert("HSV")).astype(float)
        sel = self.mask & test(hsv)
        return self.rgb[sel].astype(float), sel.mean()

    def materials(self):
        """Opaque dash pixels as RGBA materials, split in 256-wide columns (0-255, 256-511,
        512-639), rows from the highest dash pixel to the bottom."""
        y0 = int(self.top.min())
        y0 = max(0, y0 - 2)
        rgba = np.zeros((ART_H - y0, ART_W, 4), np.uint8)
        rgba[..., :3] = self.rgb[y0:]
        rgba[..., 3] = np.where(self.mask[y0:], 255, 0)
        # Colour bleed into transparent texels (bilinear filtering never mixes in black).
        coloured = rgba[..., 3] > 0
        for _ in range(4):
            grown = coloured.copy()
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                sh = np.roll(np.roll(rgba[..., :3], dy, 0), dx, 1)
                shc = np.roll(np.roll(coloured, dy, 0), dx, 1)
                fill = ~grown & shc
                rgba[fill, :3] = sh[fill]
                grown |= fill
            coloured = grown
        out = []
        for x0 in (0, 256, 512):
            x1 = min(x0 + 256, ART_W)
            yk = max(0, int(self.top[x0:x1].min()) - 2)  # each column band from its own top
            out.append((x0, x1, yk, rgba[yk - y0:, x0:x1]))
        return y0, out


# ---- builder ----------------------------------------------------------------------------------

class Cockpit:
    def __init__(self, car, art, spec, atlas):
        self.car, self.art, self.spec, self.atlas = car, art, spec, atlas
        sx = spec["seat_x"]
        ey, ez = spec["eye"]
        self.E = np.array([sx, ey, ez])
        self.parts = []  # (name, kind, mesh, params)
        self.info = {}
        dom, accent = car.paint()
        self.paint, self.accent = dom, accent
        # Interior colours from the picture: dash plastic (dark, unsaturated), leather (tan).
        plastic, _ = art.colour_region(lambda h: (h[..., 1] < 60) & (h[..., 2] > 25) & (h[..., 2] < 110))
        self.trim = np.median(plastic, 0) if len(plastic) else np.array([45.0, 45.0, 48.0])
        tan, share = art.colour_region(lambda h: (h[..., 0] > 12) & (h[..., 0] < 32) & (h[..., 1] > 70) &
                                       (h[..., 2] > 90))
        self.leather = np.median(tan, 0) if share > 0.02 else None
        # Cabin trim seen from inside (pillars, door tops, rear bulkhead) and the headliner: the
        # dash plastic is near black in most pictures (it carries painted highlights the flat
        # copies cannot have); flat copies in that colour read as a black void around the windows
        # once the roof's shadow darkens them, so the trim is lifted towards a dark grey and the
        # headliner is a lighter fabric grey, as in the period's cars.
        self.wall = self.trim * 0.6 + np.array([42.0, 42.0, 44.0])
        self.head = self.trim * 0.5 + np.array([74.0, 73.0, 72.0])
        self.floor_y = floor_below(car, sx, ez - 0.4) + 0.06
        self.roof_y = roof_above(car, sx, ez)
        self.pitch = 0.0

    # -- reference camera ------------------------------------------------------------------------
    def basis(self):
        p = self.pitch
        fwd = np.array([0.0, -math.sin(p), -math.cos(p)])
        up = np.array([0.0, math.cos(p), -math.sin(p)])
        right = np.array([-1.0, 0.0, 0.0])
        return right, up, fwd

    def art_dir(self, X, Y):
        """Model-space direction through picture position (X, Y) (pixels, continuous); its
        component along the camera axis is 1."""
        right, up, fwd = self.basis()
        ty = math.tan(math.radians(REF_VFOV) / 2)
        tx = ty * 4.0 / 3.0
        X = np.asarray(X, float)
        Y = np.asarray(Y, float)
        a = (X / (ART_W / 2) - 1.0) * tx
        b = (1.0 - Y / (ART_H / 2)) * ty
        return a[..., None] * right + b[..., None] * up + fwd

    def to_art(self, P):
        right, up, fwd = self.basis()
        d = np.asarray(P, float) - self.E
        z = d @ fwd
        ty = math.tan(math.radians(REF_VFOV) / 2)
        tx = ty * 4.0 / 3.0
        return np.stack([((d @ right) / z / tx + 1) * ART_W / 2, (1 - (d @ up) / z / ty) * ART_H / 2, z], -1)

    def solve_pitch(self):
        """Pitch the reference camera so the top of the dash in the picture (driver's straight-ahead
        column) lines up with the bottom of the windscreen seen from the eye."""
        car = self.car
        # Lowest point of the glass straight ahead: march down from the horizon.
        E = self.E
        best = None
        for deg in np.arange(0.0, 25.0, 0.25):
            a = math.radians(deg)
            d = np.array([[0.0, -math.sin(a), -math.cos(a)]])
            tg, _ = ray_tris(E[None], d, car.T[car.glass])
            tb, kb = ray_tris(E[None], d, car.T[~car.glass & ~car.decal])
            if tg[0] < tb[0] or tb[0] == np.inf:
                best = deg
            else:
                # body in front of the glass (frame decal or cowl): keep looking only past frames
                if best is not None:
                    break
        beta = math.radians(best if best is not None else 5.0)
        row = float(np.median(self.art.top[300:340])) + 0.5
        gamma = math.atan((row - ART_H / 2) / (ART_H / 2) * math.tan(math.radians(REF_VFOV) / 2))
        self.pitch = float(np.clip(beta - gamma, 0.0, math.radians(10.0)))
        self.info["glass_bottom_deg"] = round(math.degrees(beta), 2)
        self.info["pitch_deg"] = round(math.degrees(self.pitch), 2)

    # -- depth of the dash relief (distance along the camera axis) --------------------------------
    def depth(self, X, Y):
        sp = self.spec
        X = np.asarray(X, float)
        Y = np.asarray(Y, float)
        top = np.interp(np.clip(X, 0, ART_W - 1), np.arange(ART_W), self.art.top.astype(float))
        below = np.clip((Y - top) / 150.0, 0.0, 1.6)
        z = 0.70 - 0.11 * below  # facia leaning towards the knees
        # The binnacle (measured: Art.binnacle): rounded-rectangle signed distance (pixels, y scaled to x units).
        sd = dash3d.rounded_rect_distance(X, Y, sp["binnacle"])
        inside = np.clip(-sd / 14.0, 0.0, 1.0)
        rim = np.exp(-(sd / 9.0) ** 2)
        z = z + 0.04 * inside - 0.018 * rim
        for name, gx, gy, grx, a0, a1, full in sp["gauges"]:
            d = np.hypot((X - gx) / grx, (Y - gy) * 1.2 / grx)
            face = np.clip((1.06 - d) / 0.08, 0.0, 1.0)
            z = z + 0.015 * face
        return z

    def relief_point(self, X, Y, T_walls):
        d = self.art_dir(X, Y)
        z = self.depth(X, Y)
        # Never through the body: stop 2 cm before the cabin wall along the ray.
        t, _ = ray_tris(np.repeat(self.E[None], len(d), 0), nrm(d), T_walls)
        L = np.linalg.norm(d, axis=-1)
        z = np.minimum(z, (t - 0.045) / L)
        return self.E + d * z[:, None], z

    def art_colour(self, X, Y):
        """Mean picture colour around (X, Y) (opaque texels only): the relief's vertex colour, used
        by the engine if the atlas has no room for the picture."""
        x0, x1 = int(max(0, X - 8)), int(min(ART_W, X + 8))
        y0, y1 = int(max(0, min(Y, ART_H - 1) - 8)), int(min(ART_H, Y + 8))
        blk = self.art.rgb[y0:y1, x0:x1][self.art.mask[y0:y1, x0:x1]]
        return blk.mean(0) if len(blk) else self.trim

    def edge_colours(self, side, band=48):
        """Per picture row, the colour the dash continues in beyond the picture's left (0) or
        right (1) edge, towards the doors (wide screens see it): the median of the opaque pixels
        of the outer band, smoothed down the rows and never darker than the dash plastic (the
        outermost columns are mostly the black outlines of vents and binnacles)."""
        art = self.art
        xs = slice(0, band) if side == 0 else slice(ART_W - band, ART_W)
        rgb, msk = art.rgb[:, xs].astype(float), art.mask[:, xs]
        out = np.zeros((ART_H, 3))
        valid = np.zeros(ART_H, bool)
        for y in range(ART_H):
            px = rgb[y][msk[y]]
            if len(px) >= band // 4:
                out[y] = np.median(px, 0)
                valid[y] = True
        if not valid.any():
            return np.repeat(self.wall[None], ART_H, 0)
        idx = np.nonzero(valid)[0]
        nearest = idx[np.clip(np.searchsorted(idx, np.arange(ART_H)), 0, len(idx) - 1)]
        out = blur(out[nearest], 6.0, axes=(0,))
        floor = self.trim.mean() * 1.25
        lum = np.maximum(out.mean(1), 1.0)
        out = out * np.maximum(1.0, floor / lum)[:, None]
        return np.clip(out, 0, 255)

    # -- dash: relief, top, lower panel ----------------------------------------------------------
    def build_dash(self):
        art, car = self.art, self.car
        m = Mesh()
        y0, mats = art.materials()
        edge_l = self.edge_colours(0)
        edge_r = self.edge_colours(1)
        matinfo = []
        fade = 24
        ramp = (1.0 - np.arange(fade) / fade) ** 2  # 1 at the picture's edge
        for x0, x1, yk, img in mats:
            # The picture's outer columns fade into the colours the dash continues in beyond it:
            # no seam where wide screens see past the original 4:3 frame.
            rows = np.arange(yk, yk + img.shape[0])
            px = img[..., :3].astype(float)
            if x0 == 0:
                px[:, :fade] += (edge_l[rows][:, None, :] - px[:, :fade]) * ramp[None, :, None]
            if x1 == ART_W:
                px[:, -fade:] += (edge_r[rows][:, None, :] - px[:, -fade:]) * ramp[::-1][None, :, None]
            img = img.copy()
            img[..., :3] = np.clip(np.round(px), 0, 255).astype(np.uint8)
            tb, ts = self.atlas.add(img)
            matinfo.append((x0, x1, tb, ts, img.shape[0], yk))
        self.info["dash_rows"] = int(ART_H - y0)
        walls = car.T  # body + glass
        step = 16
        cols = list(range(-320, 0, 64)) + list(range(0, ART_W + 1, step)) + list(range(ART_W + 64, 961, 64))
        nrow = 16
        bottom = ART_H + 16
        # Top of each column: highest dash pixel within the neighbouring columns (the alpha test
        # cuts the exact outline).
        tops = []
        for X in cols:
            if X < 0 or X > ART_W:
                xe = 0 if X < 0 else ART_W - 1
                tops.append(float(art.top[max(0, xe - 6):xe + 7].min()))
            else:
                tops.append(float(art.top[max(0, X - step):min(ART_W, X + step + 1)].min()))
        G = np.zeros((len(cols), nrow + 1, 3))
        Yg = np.zeros((len(cols), nrow + 1))
        for i, (X, top) in enumerate(zip(cols, tops)):
            Yg[i] = top + (bottom - top) * (np.linspace(0.0, 1.0, nrow + 1) ** 1.15)
            G[i], _ = self.relief_point(np.full(nrow + 1, float(X)), Yg[i], walls)
        # Dash top: from each column's top point forward to the body, continuing the eye's line of
        # sight over the top edge (a little lower): seen edge-on from the eye, the picture's outline
        # stays exact; from outside it is a real surface.
        far = np.zeros((len(cols), 3))
        for i, X in enumerate(cols):
            p = G[i, 0]
            d = nrm(nrm(p - self.E) + np.array([0.0, -0.025, 0.0]))
            t, _ = ray_tris(p[None] + d * 0.01, d[None], walls)
            reach = 1.4 if 0 <= X <= ART_W else 0.6
            far[i] = p + d * max(0.0, min(t[0] - 0.07, reach))
        # Lower panel: from the bottom row down to the floor, ahead of the knees.
        low = np.zeros((len(cols), 3))
        for i in range(len(cols)):
            a0 = G[i, -1]
            target = np.array([a0[0], self.floor_y, a0[2] - 0.08])
            d = target - a0
            L = np.linalg.norm(d)
            t, _ = ray_tris(a0[None], (d / L)[None], walls)
            low[i] = a0 + d / L * max(0.0, min(L, t[0] - 0.04))
        # Keep every edge inside the car: an edge between two points inside a concave part of the
        # body can still cut through it. Points of crossing edges move towards a safe anchor (the
        # eye for the relief, the top edge for the dash top, the bottom row for the lower panel).
        def edges():
            for i in range(len(cols) - 1):
                for j in range(nrow + 1):
                    yield ("g", i, j), ("g", i + 1, j)
                yield ("f", i), ("f", i + 1)
                yield ("l", i), ("l", i + 1)
            for i in range(len(cols)):
                for j in range(nrow):
                    yield ("g", i, j), ("g", i, j + 1)
                yield ("g", i, 0), ("f", i)
                yield ("g", i, nrow), ("l", i)
            for i in range(len(cols) - 1):
                for j in range(nrow):
                    yield ("g", i, j), ("g", i + 1, j + 1)
                yield ("g", i, 0), ("f", i + 1)
                yield ("g", i, nrow), ("l", i + 1)

        def get(k):
            return G[k[1], k[2]] if k[0] == "g" else (far[k[1]] if k[0] == "f" else low[k[1]])

        moved = 0
        for _ in range(12):
            E_list = list(edges())
            A = np.array([get(a) for a, b in E_list])
            B = np.array([get(b) for a, b in E_list])
            d = B - A
            hitk = np.zeros(len(A), bool)
            for k0 in range(0, len(walls), 48):
                Tk = walls[k0:k0 + 48]
                e1, e2 = Tk[:, 1] - Tk[:, 0], Tk[:, 2] - Tk[:, 0]
                pp = np.cross(d[:, None], e2[None])
                det = (e1[None] * pp).sum(-1)
                ok = np.abs(det) > 1e-14
                inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
                sv = A[:, None] - Tk[None, :, 0]
                u = (sv * pp).sum(-1) * inv
                q = np.cross(sv, e1[None])
                v = (d[:, None] * q).sum(-1) * inv
                tt = (e2[None] * q).sum(-1) * inv
                hitk |= (ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (tt > 1e-6) & (tt < 1 - 1e-6)).any(1)
            if not hitk.any():
                break
            bad = set()
            for (a, b), h in zip(E_list, hitk):
                if h:
                    bad.add(a)
                    bad.add(b)
            for k in bad:
                moved += 1
                if k[0] == "g":
                    G[k[1], k[2]] = self.E + (G[k[1], k[2]] - self.E) * 0.93
                elif k[0] == "f":
                    far[k[1]] = G[k[1], 0] + (far[k[1]] - G[k[1], 0]) * 0.85
                else:
                    low[k[1]] = G[k[1], -1] + (low[k[1]] - G[k[1], -1]) * 0.85
        self.info["dash_points_pulled_in"] = moved
        grid = [(X, Yg[i], G[i]) for i, X in enumerate(cols)]
        # Quads: textured inside the picture, flat edge colours outside.
        for i in range(len(cols) - 1):
            Xa, Xb = cols[i], cols[i + 1]
            for j in range(nrow):
                corners = [G[i, j], G[i + 1, j], G[i + 1, j + 1], G[i, j + 1]]
                xy = [(Xa, Yg[i, j]), (Xb, Yg[i + 1, j]), (Xb, Yg[i + 1, j + 1]), (Xa, Yg[i, j + 1])]
                n = nrm(np.cross(corners[1] - corners[0], corners[3] - corners[0]))
                if np.dot(n, self.E - corners[0]) < 0:
                    n = -n
                if Xa >= 0 and Xb <= ART_W:
                    mi = next(k for k, (x0, x1, *_r) in enumerate(matinfo) if x0 <= Xa and Xb <= x1)
                    x0, x1, tb, ts, h, yk = matinfo[mi]
                    w = x1 - x0
                    vs = [m.vert(c, n, self.art_colour(X, Y),
                                 uv=((X - x0) * 256.0 / w, (min(max(Y, yk), ART_H - 0.5) - yk) * 256.0 / h),
                                 pat=PATTERN_ALPHA, tb=tb, ts=ts, bake=False)
                          for c, (X, Y) in zip(corners, xy)]
                else:
                    e = edge_l if Xa < 0 else edge_r
                    # unbaked, like the picture's texels next to it (their light is painted)
                    vs = [m.vert(c, n, e[int(min(max(Y, 0), ART_H - 1))], bake=False) for c, (X, Y) in zip(corners, xy)]
                m.quad(vs[0], vs[1], vs[2], vs[3], n)
        col_top = self.trim * 0.8
        for i in range(len(cols) - 1):
            vs = [m.vert(p, (0, 1, 0), col_top) for p in (G[i, 0], G[i + 1, 0], far[i + 1], far[i])]
            m.quad(vs[0], vs[1], vs[2], vs[3], np.array([0.0, 1.0, 0.0]))
        for i in range(len(cols) - 1):
            c = self.wall * 0.7
            vs = [m.vert(p, (0, 0, 1), c) for p in (G[i, -1], G[i + 1, -1], low[i + 1], low[i])]
            m.quad(vs[0], vs[1], vs[2], vs[3], np.array([0.0, 0.3, 1.0]))
        self.dash_grid = grid
        return m

    # -- cabin seen from inside -------------------------------------------------------------------
    def build_shell(self):
        car, E = self.car, self.E
        m = Mesh()
        # Smoothed outward normals per position (1 mm grid) for a continuous inset.
        key = lambda p: tuple(np.round(p * 1000).astype(int))
        acc = {}
        for t in range(len(car.T)):
            if car.glass[t]:
                continue
            for k in range(3):
                acc.setdefault(key(car.T[t, k]), np.zeros(3))
                acc[key(car.T[t, k])] += car.Nf[t] * car.area[t]
        decal_mats = {}
        # Decals over glass (the window frames): their copies keep the window openings. Other
        # decals (numbers, stickers) lie on body faces, which are copied anyway; free-standing
        # ones (pillar strips with no body face behind them) are copied like the frames: from
        # inside they showed the sky through the pillar, and with integration's inner skin (each
        # see-through decal backed by a reversed copy of itself) their outside paint.
        gplanes = [(car.Nf[g], float(car.Nf[g] @ car.T[g, 0])) for g in np.nonzero(car.glass)[0]]
        def over_glass(t):
            n, d = car.Nf[t], float(car.Nf[t] @ car.T[t, 0])
            return any(abs(n @ gn) > 0.999 and abs(d - gd * np.sign(n @ gn)) < 0.01 for gn, gd in gplanes)
        body_faces = car.T[~car.glass & ~car.decal]
        def on_body(t):
            o = car.T[t].mean(0) + car.Nf[t] * 0.01
            tt, _ = ray_tris(o[None], (-car.Nf[t])[None], body_faces)
            return bool(np.isfinite(tt[0]) and tt[0] < 0.02)
        dirs6 = np.concatenate([np.eye(3), -np.eye(3)])
        def copy_inside(t, inset):
            # A free-standing decal belongs to the cabin wall only if its inside copy is enclosed
            # by the body (rays in six directions all meet it, as tools/cockpit_check.py tests):
            # wings, mirrors and fins seen through the glass are not copied.
            pts = car.T[t] - car.Nf[t] * inset
            for p in pts:
                tt, _ = ray_tris(np.repeat(p[None], 6, 0), dirs6, car.T)
                if not np.isfinite(tt).all():
                    return False
            return True
        trim = self.wall
        head = self.head
        # Faces the eye sees from inside: back faces whose sample points are the first body face
        # met by a ray from the eye (glass and window decals let rays through). Faces hidden
        # under the bonnet or behind other faces are not copied (they would only cross the shell).
        occluders = ~car.glass & ~car.decal
        occ_idx = np.nonzero(occluders)[0]
        eyes = [E + np.array(o) for o in ((0, 0, 0), (0.06, 0.03, 0.05), (-0.06, -0.03, -0.05), (0, -0.25, 0.1))]
        def seen(t):
            pts = [car.T[t].mean(0)] + [car.T[t].mean(0) * 0.35 + car.T[t, k] * 0.65 for k in range(3)]
            for e in eyes:
                for q in pts:
                    d = q - e
                    L = np.linalg.norm(d)
                    if L < 1e-6:
                        continue
                    tt, kk = ray_tris(e[None], (d / L)[None], car.T[occluders])
                    if not np.isfinite(tt[0]) or tt[0] > L - 0.01 or occ_idx[kk[0]] == t:
                        return True
            return False
        # Faces of overlapping body blocks that cut through other faces: their copies would cut
        # through the shell too (the original bodies overlap like the track pieces).
        T = car.T
        A = np.concatenate([T[:, 0], T[:, 1], T[:, 2]])
        B = np.concatenate([T[:, 1], T[:, 2], T[:, 0]])
        cuts = np.zeros(len(T), bool)
        dAB = B - A
        for k0 in range(0, len(T), 48):
            Tk = T[k0:k0 + 48]
            e1, e2 = Tk[:, 1] - Tk[:, 0], Tk[:, 2] - Tk[:, 0]
            pp = np.cross(dAB[:, None], e2[None])
            det = (e1[None] * pp).sum(-1)
            ok = np.abs(det) > 1e-14
            inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
            sv = A[:, None] - Tk[None, :, 0]
            u = (sv * pp).sum(-1) * inv
            q = np.cross(sv, e1[None])
            v = (dAB[:, None] * q).sum(-1) * inv
            tt = (e2[None] * q).sum(-1) * inv
            L = np.linalg.norm(dAB, axis=1)[:, None]
            deep = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (np.minimum(tt, 1 - tt) * L > 0.01) & (tt > 0) & (tt < 1)
            cuts |= deep.any(1).reshape(3, -1).any(0)
        self.info["shell_skipped_overlapping"] = int(cuts.sum())
        for t in np.nonzero(~car.glass & (car.area > 1e-6))[0]:
            c = car.T[t].mean(0)
            if cuts[t]:
                continue
            # Back face seen from the eye.
            if np.dot(car.Nf[t], E - c) >= -1e-4:
                continue
            if car.decal[t] and not over_glass(t) and (on_body(t) or not copy_inside(t, 0.012)):
                continue
            # Not the underside (the carpet floor below replaces it), nothing under the dash or
            # far behind the seats.
            if c[1] < self.floor_y + 0.15 or car.T[t, :, 1].min() < self.floor_y - 0.02 or c[2] > E[2] + 1.0 or                     (c[2] < E[2] - 0.9 and c[1] < E[1] - 0.12):
                continue
            if not seen(t):
                continue
            inset = 0.012 if car.decal[t] else 0.016
            pts = [car.T[t, k] - car.Nf[t] * inset for k in range(3)]
            n_in = -car.Nf[t]
            vv = car.v[car.tri_v[t]]
            if car.decal[t]:
                tb, ts = int(vv["tb"][0]), int(vv["ts"][0])
                if (tb, ts) not in decal_mats:
                    mu, mv = ts & 0xFFFF, ts >> 16
                    flat = car.atlas.reshape(-1, 4)
                    img = np.stack([flat[tb + y * 256: tb + y * 256 + mu + 1] for y in range(mv + 1)]).copy()
                    lum = img[..., :3].astype(float).mean(-1, keepdims=True) / 255.0
                    col = trim * (0.8 + 0.4 * lum)
                    img[..., :3] = np.clip(col, 0, 255).astype(np.uint8)
                    img[..., 3] = smooth_alpha(img[..., 3])
                    decal_mats[(tb, ts)] = self.atlas.add(img)
                ntb, nts = decal_mats[(tb, ts)]
                ids = [m.vert(p, n_in, (255, 255, 255), uv=tuple(vv["uv"][k]), pat=PATTERN_ALPHA, tb=ntb, ts=nts,
                              bake=False) for k, p in enumerate(pts)]
            else:
                col = head if c[1] > E[1] + 0.05 else trim
                ids = [m.vert(p, n_in, col) for p in pts]
            m.tri(ids[0], ids[2], ids[1], n_in)
        # Carpet floor across the cabin, from the footwell to behind the seats.
        y = self.floor_y
        zs = np.linspace(E[2] - 1.35, E[2] + 0.45, 7)
        ext = []
        for z in zs:
            o = np.array([[0.0, y + 0.01, z]])
            tl, _ = ray_tris(o, np.array([[1.0, 0.0, 0.0]]), car.T)
            tr, _ = ray_tris(o, np.array([[-1.0, 0.0, 0.0]]), car.T)
            ext.append((min(tl[0], 2.0) - 0.07, min(tr[0], 2.0) - 0.07))
        rows = []
        for k, z in enumerate(zs):
            # the narrower of the neighbouring rows: edges between rows stay inside a narrowing body
            xl = min(e[0] for e in ext[max(0, k - 1):k + 2])
            xr = min(e[1] for e in ext[max(0, k - 1):k + 2])
            rows.append((m.vert((xl, y, z), (0, 1, 0), self.wall * 0.6), m.vert((-xr, y, z), (0, 1, 0), self.wall * 0.6)))
        for (a0, b0), (a1, b1) in zip(rows[:-1], rows[1:]):
            m.quad(a0, b0, b1, a1, np.array([0.0, 1.0, 0.0]))
        self.info["shell_tris"] = m.tris()
        self.info["decal_copies"] = len(decal_mats)
        return m

    # -- seats, console, mirror -------------------------------------------------------------------
    def seat(self, m, x, colour, insert):
        """Bucket seat: shell, fabric insert, side bolsters and integrated headrest, reclined 22
        degrees, on a frame down to the floor."""
        H = self.E + np.array([0.0, -0.72, -0.095])
        H[0] = x
        back_base = H + np.array([0.0, -0.02, 0.14])
        recline = math.radians(22)
        bdir = np.array([0.0, math.cos(recline), math.sin(recline)])
        R = np.stack([np.array([1.0, 0.0, 0.0]), bdir, np.cross(np.array([1.0, 0.0, 0.0]), bdir)])
        I = np.eye(3)

        def blob(c, half, col, rot, e=0.4):
            superellipsoid(m, c, half, col, rot, e, e, 8, 4)

        blob(back_base + bdir * 0.33 + R[2] * 0.03, (0.21, 0.33, 0.06), colour, R, 0.3)
        blob(back_base + bdir * 0.30, (0.15, 0.27, 0.035), insert, R)
        for sd in (-1, 1):
            blob(back_base + bdir * 0.27 + R[0] * 0.19 * sd - R[2] * 0.03, (0.05, 0.26, 0.08), colour, R)
        blob(back_base + bdir * 0.74 + R[2] * 0.02, (0.12, 0.10, 0.06), colour, R)
        cush = H + np.array([0.0, -0.06, -0.12])
        blob(cush, (0.21, 0.06, 0.25), colour, I, 0.3)
        blob(cush + np.array([0.0, 0.03, 0.0]), (0.14, 0.035, 0.2), insert, I)
        for sd in (-1, 1):
            blob(cush + np.array([0.19 * sd, 0.05, -0.03]), (0.05, 0.06, 0.2), colour, I)
        box(m, np.array([x, (self.floor_y + cush[1]) / 2, cush[2]]), (0.17, max(0.02, (cush[1] - self.floor_y) / 2), 0.2),
            self.trim * 0.4)

    def build_interior(self):
        if getattr(self.kit, 'interior', None) is not None:
            return self.kit.interior()
        m = Mesh()
        E = self.E
        seat_col = self.leather if self.leather is not None else np.array([38.0, 38.0, 40.0])
        insert = self.leather * 0.85 if self.leather is not None else (self.accent * 0.45 + 30)
        self.seat(m, E[0], seat_col, insert)
        single = abs(E[0]) < 0.05
        if not single:
            self.seat(m, -E[0], seat_col, insert)
            # centre console with the gear lever
            H = E + np.array([0.0, -0.72, -0.095])
            zc0, zc1 = H[2] - 0.75, H[2] + 0.05
            top = H[1] + 0.12
            box(m, np.array([0.0, (self.floor_y + top) / 2, (zc0 + zc1) / 2]), (0.13, (top - self.floor_y) / 2, (zc1 - zc0) / 2),
                self.trim * 0.8)
            gx = 0.0 + (0.06 if E[0] > 0 else -0.06)
            base = np.array([gx, top + 0.005, H[2] - 0.30])
            box(m, base, (0.07, 0.008, 0.09), np.array([170.0, 172.0, 178.0]))  # gate plate
            knob = base + np.array([0.0, 0.17, 0.03])
            tube(m, [base, knob], [0.010, 0.008], np.array([150.0, 152.0, 158.0]), sides=6)
            superellipsoid(m, knob, (0.024, 0.024, 0.024), np.array([20.0, 20.0, 22.0]), np.eye(3), 1.0, 1.0, 8, 6)
            self.info["gear_lever"] = [round(float(x), 3) for x in knob]
        # Rear-view mirror: hanging from the top of the windscreen, on the car's centre line (two
        # seaters; the single seater's canopy has none in its line of sight).
        car = self.car
        if single:
            return m
        roof_max = max(roof_above(car, 0.0, z) for z in np.arange(E[2] - 0.2, E[2] + 0.3, 0.05))
        mz = E[2] - 0.2
        for z in np.arange(E[2] - 0.2, E[2] - 1.8, -0.02):
            if roof_above(car, 0.0, z) < roof_max - 0.035:
                mz = z
                break
        mz = min(mz, E[2] - 0.5)  # at least half a metre ahead of the eye (canopies)
        my = roof_above(car, 0.0, mz) - 0.11
        M = np.array([0.0, my, mz])
        # Aim: through the rear window (centre of the glass facing back), raised until the ray
        # clears the bodywork (mid-engined cars look over their engine covers): the road and the
        # cars behind fill the mirror, the deck shows along its lower edge.
        rear = car.glass & (car.Nf[:, 2] > 0.3)
        if rear.any():
            w = car.area[rear][:, None]
            aim = nrm((car.T[rear].mean(1) * w).sum(0) / w.sum() - M)
        else:
            aim = nrm(np.array([0.0, -0.15, E[2] + 4.0 - mz]))
        solid = car.T[~car.glass & ~car.decal]  # window-frame decals cover whole panes
        lift = 0.0
        for k in range(41):
            lift = math.radians(0.5 * k)
            d = nrm(aim + np.array([0.0, math.tan(lift), 0.0]))
            t, _ = ray_tris(M[None] + d[None] * 0.05, d[None], solid)
            if not np.isfinite(t[0]):
                break
        d = nrm(aim + np.array([0.0, math.tan(lift + math.radians(1.0)), 0.0]))
        back = M + d * 4.0
        self.info["mirror_aim_up_deg"] = round(math.degrees(math.asin(d[1])), 1)
        normal = nrm(nrm(E - M) + nrm(back - M))
        R = frame_from(-normal, (0.0, 1.0, 0.0))  # local z points into the mirror (away from the driver)
        superellipsoid(m, M + normal * -0.012, (0.13, 0.042, 0.018), np.array([25.0, 25.0, 27.0]), R, 0.25, 0.25, 10, 4)
        tube(m, [M + np.array([0.0, 0.02, 0.0]), np.array([0.0, roof_above(car, 0.0, mz) - 0.01, mz])], [0.008, 0.012],
             np.array([25.0, 25.0, 27.0]), sides=6)
        # Mirror glass (pattern 7): a quad 5 mm in front of the housing.
        c = M + normal * 0.008
        hw, hh = 0.115, 0.032
        q = [c + R[0] * sx * hw + R[1] * sy * hh for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        ids = [m.vert(p, normal, (200, 205, 210), pat=PATTERN_MIRROR, bake=False) for p in q]
        m.quad(ids[0], ids[1], ids[2], ids[3], normal)
        self.info["mirror"] = [round(float(x), 3) for x in M]
        return m

    # -- steering wheel, hands, arms, driver --------------------------------------------------------
    def _padded_wheel(self, mesh, hub, column_length, grips):
        """Sculpt the three-spoke centre and wrap the gloves around the existing grip circles."""
        C, axis, up, R = (self.wheel[k] for k in ('C', 'axis', 'wup', 'R'))
        across = np.cross(up, axis)
        leather = self.leather if getattr(self, 'leather', None) is not None else self.wall
        charcoal = self.trim * .68
        boot = hub - axis * column_length
        # A visible centre can still leave a stroke behind the rim or shaft.
        # Test the edges of the fitted display artwork after the reach fit.
        round_row = any('indicator' in lamp for lamp in getattr(self.kit, 'spec', {}).get('lamps', ()))
        marks = []
        for name, fn, _, _, lamp in self.kit.lamps:
            if fn != dash3d.LAMP_GEAR or not (round_row or name.startswith('indicator_')):
                continue
            points = np.asarray(lamp.P)
            marks.append(points.mean(axis=0))
            marks.extend(points)
            marks.extend((points + np.roll(points, 1, axis=0)) * .5)
        slim = False
        if marks:
            rays = np.asarray(marks) - self.E
            # At this stage the wheel mesh contains only its rim. Roll the
            # padding back at the crown without touching the gripped sides.
            if mesh.T and np.any(ray_tris(self.E, rays, np.asarray(mesh.P)[np.asarray(mesh.T)])[0] < 1.):
                for p, n in zip(mesh.P, mesh.N):
                    crown = np.clip(((p - C) @ up / R - .5) * 3., 0., 1.)
                    p -= n * (.004 * crown)
            shaft = tube(Mesh(), [hub, boot], [.13*R, .16*R], charcoal*.52, sides=16, up=up)
            hits, _ = ray_tris(self.E, rays, np.asarray(shaft.P)[np.asarray(shaft.T)])
            slim = np.any(hits < 1.)
        # Leave the shaft coaxial under steering. Taper it inside the boot
        # and flatten the cushion to clear the lower edge of the digit too.
        taper = .10 if round_row else .035
        bearing = getattr(self.kit, 'shaft_depth', None)
        end_radius = .13 if bearing else (taper if slim else .16)
        tube(mesh, [hub, boot], [.13*R, end_radius*R], charcoal*.52, sides=16, up=up)
        # Short bellows fit between the padded hub and the fixed bearing.
        ribs = np.linspace(.12*R+.007, bearing-.007, 3) if bearing else np.linspace(.22, .58, 6)*R
        for back in ribs:
            torus(mesh, hub - axis*back, axis, .134*R, .022*R, charcoal, nu=14, nv=6, up_hint=up)
        for direction in (across, -across, -up):
            tube(mesh, [hub + direction*.32*R, C + (.71*direction - .06*axis)*R,
                        C + direction*.91*R, C + direction*.985*R],
                 [.106*R, .068*R, .079*R, .086*R], charcoal*.91, sides=12, up=axis, flat=1.65)

        # A shallow cushion rolls over a shadow line at the three spoke roots.
        # The inset welt follows the entire perimeter, including the two waists.
        half = np.array([(.10, .26), (.28, .254), (.41, .235), (.51, .21), (.54, .194), (.555, .165),
                         (.557, .096), (.555, .016), (.542, -.016), (.52, -.04), (.39, -.11),
                         (.32, -.16), (.26, -.22), (.19, -.35), (.15, -.52), (.11, -.56)])
        # A flatter crown clears the low indicators on the fitted dashboard.
        if slim or getattr(self.kit, 'low_pad', False):
            half[half[:, 1] > 0, 1] *= .60
        outline = np.vstack([half, half[::-1]*(-1, 1)])
        offset = (outline[:, :1]*across + outline[:, 1:]*up)*R
        edges = np.roll(offset, -1, axis=0) - np.roll(offset, 1, axis=0)
        outward = nrm(np.cross(axis, edges))
        rings = []
        for scale, depth, roll, shade in ((.93, -.12, -.75, .42), (1., -.026, 0., .75),
                                         (.982, .098, .64, .98), (.935, .14, 1.8, 1.1),
                                         (.914, .138, 2., .57), (.891, .15, 2.4, 1.08), (.57, .17, 5., 1.)):
            rings.append([mesh.vert(hub + axis*depth*R + p*scale, n + axis*roll, leather*shade)
                          for p, n in zip(offset, outward)])
        for front, rear in zip(rings[1:], rings):
            for i in range(len(front)):
                mesh.quad(rear[i-1], rear[i], front[i], front[i-1], mesh.N[front[i]] + mesh.N[rear[i]])
        for ring, depth, sign in ((rings[0], -.12, -1), (rings[-1], .18, 1)):
            mid = mesh.vert(hub + axis*depth*R, axis*sign, leather*(1. if sign > 0 else .42))
            for i in range(len(ring)):
                mesh.tri(mid, ring[i-1], ring[i], axis*sign)

        # Each finger bends around its own section of the torus. The palm
        # meets the cuff at the existing wrist, which still drives the arm IK.
        for grip, wrist, side in grips:
            radial = nrm(grip - C)
            along = nrm(np.cross(axis, radial))*side
            fore = nrm(wrist - grip)
            frame = np.array([along, radial, axis])
            glove = self.trim*.82
            superellipsoid(mesh, grip + .017*radial + .031*axis, (.043, .021, .017),
                           glove, frame, .74, .74, 12, 6)
            for shift, size in ((.030, 1.), (.010, 1.04), (-.010, 1.), (-.029, .86)):
                turn = shift/R
                normal = math.cos(turn)*radial + math.sin(turn)*along
                centre = C + R*normal
                curl = [centre + normal*x + axis*z for x, z in
                        ((.015, .035), (.028, .021), (.028, -.001), (.020, -.020), (.004, -.027), (-.011, -.022))]
                tube(mesh, curl, np.array([.011, .0105, .010, .0095, .009, .008])*size,
                     glove, sides=8, up=along)
                # Raised leather knuckles with a darker gap between fingers.
                superellipsoid(mesh, centre + .018*normal + .046*axis, (.009*size, .015, .010),
                               glove*1.6, frame, .72, .72, 8, 5)
            thumb = [grip + along*t + radial*x + axis*z for t, x, z in
                     ((.008, .004, .034), (.023, -.010, .029), (.037, -.023, .020),
                      (.047, -.030, .006), (.053, -.028, -.005))]
            tube(mesh, thumb, [.016, .015, .013, .012, .010], glove*1.14, sides=10, up=along)
            # Raised seam along the thumb gusset, with its ends let into the glove.
            seam = [p + along*x + axis*z for p, x, z in zip(thumb, (.002, .007, .008, .009, .005),
                                                          (.012, .012, .010, .007, .003))]
            tube(mesh, seam, [.0015]*len(seam), self.head, sides=6, up=radial)
            cuff = self.accent*.84
            tube(mesh, [grip + fore*t for t in (.034, .052, .059)] + [wrist],
                 [.028, .033, .036, .038], glove*.72, sides=16, up=along)
            tube(mesh, [wrist - fore*t for t in (.019, .015, .005, .002)],
                 [.033, .037, .039, .037], cuff, sides=16, up=along)
            torus(mesh, wrist - fore*.009, fore, .038, .0016, self.head*1.7, nu=20, nv=6, up_hint=along)

    @staticmethod
    def _suit_panels(mesh, rings, colour):
        """Close a stack of cloth sections. Split colours at seams, share normals across them."""
        rings = np.asarray(rings)
        count = rings.shape[1]
        along = np.gradient(rings, axis=0)
        across = np.roll(rings, -1, axis=1) - np.roll(rings, 1, axis=1)
        normals = nrm(np.cross(along, across))
        # The right sleeve mirrors one axis.
        if np.sum((rings[0] - rings[0].mean(0)) * normals[0]) < 0:
            normals *= -1
        verts = {}

        def corner(row, col, tint):
            key = row, col, tuple(tint)
            if key not in verts:
                verts[key] = mesh.vert(rings[row, col], normals[row, col], tint)
            return verts[key]

        for k in range(len(rings)-1):
            for i in range(count):
                j = (i+1) % count
                tint = colour(k, i)
                mesh.quad(corner(k, i, tint), corner(k+1, i, tint),
                          corner(k+1, j, tint), corner(k, j, tint), normals[k, i] + normals[k+1, j])
        for k, other in ((0, 1), (-1, -2)):
            centre = rings[k].mean(0)
            n = nrm(centre - rings[other].mean(0))
            fabric = colour(0 if k == 0 else len(rings)-2, 0)
            cap = mesh.vert(centre, n, fabric)
            for i in range(count):
                mesh.tri(cap, corner(k, i, fabric), corner(k, (i+1) % count, fabric), n)

    def _sleeve(self, mesh, kind, length, fabric, panel, piping):
        """Sleeve in the solver's segment frame. The closed ends overlap through elbow flexion."""
        upper = kind in (KIND_UPPER_L, KIND_UPPER_R)
        side = 1 if kind in (KIND_UPPER_L, KIND_FORE_L) else -1
        # Fraction along the animated bone, fitted radius (m). Gather cloth at
        # the inside of the elbow and ease it into the ribbed wrist closure.
        if upper:
            section = [(-.175, .017), (-.143, .044), (-.08, .061), (.03, .069), (.14, .070), (.27, .064),
                       (.31, .061), (.33, .062), (.40, .059), (.54, .058), (.63, .055), (.68, .056),
                       (.72, .050), (.74, .054), (.79, .051), (.82, .046), (.85, .052), (.89, .049),
                       (.92, .045), (.97, .046), (1.02, .042), (1.08, .026)]
        else:
            section = [(-.132, .014), (-.105, .029), (-.047, .042), (.025, .047), (.083, .048), (.11, .044),
                       (.15, .052), (.24, .054), (.38, .051), (.53, .047), (.59, .043), (.62, .046),
                       (.68, .041), (.72, .045), (.77, .039), (.81, .043), (.85, .037), (.87, .037),
                       (.885, .039), (.90, .038), (.93, .034), (.96, .034), (1.02, .030)]
        angle = np.arange(24) * (2*math.pi/24)
        rings = []
        for t, radius in section:
            if hasattr(self.kit, 'arm_fit'):
                radius *= 1. + (.07 if upper else .05*np.clip((.85-t)*2, 0., 1.))
            folds = np.clip(min(t, .88-t)*10, 0., 1.)
            a = angle + .18 * math.sin(t*4)
            r = radius * (1. + folds * (.036*np.cos(a*3 + 7*t) + .022*np.sin(5*a - 13*t)))
            y = t*length + folds * (.011*np.sin(a + 3*t) + .006*np.cos(2*a - 8*t))
            rings.append(np.column_stack((side*r*np.cos(a), y, r*np.sin(a)*1.06)))

        def colour(k, i):
            t = section[k][0]
            if not upper and t >= .87:
                if k == 18:
                    return piping
                return panel * (1.4 if k == 20 else .82)
            if upper and .27 <= t < .33:
                return piping if k == 6 else panel
            # The black gusset and narrow contrasting tape run down the
            # outside seam, visible from the side window and the driver's eye.
            if i in (9, 15):
                return piping*.87
            if 9 < i < 15:
                return panel * (1.45 if i in (11, 12) else 1.)
            if i in (1, 2, 3):
                return panel
            # Recessed folds receive less of the broad daylight bake.
            recessed = (12, 15, 18) if upper else (5, 10, 12, 14)
            return fabric*.75 if k in recessed else fabric

        self._suit_panels(mesh, rings, colour)
        # A raised narrow seam follows the edge of the inset from shoulder
        # to elbow and stops at the ribbed end of the forearm.
        for i in (9, 16):
            ridge = [row[i] for row in rings[3:18]]
            tube(mesh, ridge, [.00125]*len(ridge), piping*.66, sides=5, up=(0., 0., 1.))

    def _racing_suit(self, mesh, hip, shoulders, fabric, panel, piping):
        """Seated driver with a shaped waist, quilted collar and four-point webbing."""
        spine = nrm(shoulders - hip)
        across = np.array([1., 0., 0.])
        back = np.cross(across, spine)
        # Horizontal sections in the reclined seat frame. Flatten the back
        # against the cushion, leaving clearance at the side bolsters.
        sections = [(.018, .111, .075), (.052, .147, .106), (.108, .158, .112), (.145, .153, .102),
                    (.171, .146, .100), (.186, .150, .105), (.205, .143, .098), (.227, .151, .105),
                    (.244, .142, .096), (.292, .149, .105), (.353, .168, .117), (.407, .183, .124),
                    (.463, .191, .116), (.500, .204, .102), (.531, .209, .092), (.562, .204, .081),
                    (.588, .169, .069), (.604, .122, .058), (.612, .075, .047)]
        if hasattr(self.kit, 'arm_fit'):
            # Fill the jacket across the shoulder blades and chest while
            # leaving the pelvis and legs seated between the same bolsters.
            sections = [(y, w*(1.+.065*t), d*(1.+.075*t)) for y,w,d in sections
                        for t in (np.clip((y-.22)*4.,0.,1.),)]
        def point(k, x):
            y, w, depth = sections[k]
            z = -.033 - depth * math.sqrt(max(0., 1.-(x/w)**2))
            return hip + spine*y + across*x + back*z

        angle = np.arange(32) * (2*math.pi/32)
        rings = []
        for y, w, depth in sections:
            x = w * np.cos(angle)
            z = -.033 + depth*np.sin(angle)
            z = np.minimum(z, .078 - .07*np.clip((np.abs(x)-.105)/.053, 0., 1.))
            rings.append(hip + spine*y + np.outer(x, across) + np.outer(z, back))

        def colour(k, i):
            if k < 4 or i in (0, 1, 14, 15, 16, 17, 30, 31):
                return panel
            if k == 13:
                return piping
            return fabric

        self._suit_panels(mesh, rings, colour)
        shift = getattr(self.kit, 'head_offset', np.zeros(3))
        collar = self.E + (0., -.180, .083) + shift
        tube(mesh, [shoulders, collar, self.E + (0., -.095, .085) + shift],
             [.065, .066, .058], panel*.68, sides=18, up=across)
        torus(mesh, collar, spine, .067, .016, fabric, nu=24, nv=8)
        torus(mesh, collar + spine*.013, spine, .072, .003, piping, nu=24, nv=5)
        zip_line = [point(i, 0.) for i in range(3, len(sections))]
        tube(mesh, zip_line, [.005]*len(zip_line), panel, sides=6, up=across)
        steel = piping*.79
        latch = point(3, 0.) - back*.017
        # Use the same chest sections to fit both belts over the shoulders.
        # Tuck their ends behind the seat, with narrow woven borders.
        for side in (-1, 1):
            strap = []
            for k in range(3, len(sections)-1):
                y = sections[k][0]
                x = np.interp(y, [.145, .28, .455, .54, .604], [.028, .071, .116, .122, .087])
                row = [point(k, side*(x+dx))-back*.007 for dx in (-.03, -.026, .026, .03)]
                strap.append(np.array(row))
            # The tensioned straps bridge wrinkles at the waist.
            for k in range(1, 6):
                strap[k] = .25*(strap[k-1] + 2*strap[k] + strap[k+1]) - .002*back
            strap.append(strap[-1] + spine*.004 + back*.053)
            strap.append(strap[-1] - spine*.059 + back*.060)
            for i, row in enumerate(strap):
                normal = nrm(np.cross(across, strap[max(0, i-1)][1] -
                                      strap[min(i+1, len(strap)-1)][1]))
                current = []
                for j, tint in enumerate((panel*2., panel*.77, panel*2.)):
                    pair = [mesh.vert(p, normal, tint) for p in row[j:j+2]]
                    if i:
                        mesh.quad(prev[j][0], prev[j][1], pair[1], pair[0], normal)
                    current.append(pair)
                prev = current
            # Shoulder adjuster with a webbing slot.
            top, bottom = strap[10], strap[9]
            frame = [top[0], top[-1], bottom[-1], bottom[0], top[0]]
            tube(mesh, frame, [.004]*5, steel, sides=6, up=back, caps=False)
            tube(mesh, [latch, point(2, side*.11), hip + spine*.083 + across*side*.155],
                 [.009, .009, .009], panel, sides=8, up=back, flat=3.)
        disc(mesh, latch-back*.009, -back, .037, panel, sides=20)
        disc(mesh, latch-back*.010, -back, .026, steel, sides=20)
        box(mesh, latch-back*.014, (.022, .008, .006), fabric, np.array([across, spine, back]))

        # Bent knees and tapered boots follow the existing pedal positions.
        for side in (-1, 1):
            root = hip + (side*.083, .076, -.047)
            knee = hip + (side*.128, .148, -.46)
            ankle = np.array([hip[0] + side*.12, self.floor_y + .12, knee[2] - .40])
            points = [root, root*.68+knee*.32, root*.28+knee*.72, root*.14+knee*.86,
                      root*.09+knee*.91, knee, knee*.91+ankle*.09, knee*.77+ankle*.23,
                      knee*.60+ankle*.40, knee*.20+ankle*.80, ankle]
            radii = [.073, .075, .066, .062, .066, .064, .057, .055, .057, .042, .038]
            tube(mesh, points, radii, fabric*.84, sides=14, flat=.91)
            seam = [p + across*side*r*.90 for p, r in zip(points[:6], radii)]
            tube(mesh, seam, [.003]*6, piping, sides=6)
            superellipsoid(mesh, ankle + (0., -.016, -.059), (.05, .056, .117), panel,
                           e1=.63, e2=.66, nu=12, nv=6)

    def _racing_helmet(self, drv, hc, suit):
        """One opaque driver mesh, with a fitted smoke shield and body-colour striping.

        Work in millimetres around the head anchor. The suit only colours paint,
        keeping both liveries on exactly the same mesh and animation pivots.
        """
        white = np.array([233., 235., 231.])
        trim = np.array([23., 26., 31.])
        steel = np.array([162., 173., 186.])
        gasket = np.array([10., 12., 15.])
        paint = np.asarray(suit, float)
        paint = np.clip(paint * (222. / max(80., paint.max())), 0., 255.)

        def vertex(p, n, colour, gloss=0.):
            return drv.vert(hc + p * .001, n, colour, bake=2, gloss=gloss)

        def bands(rows, colours, closed=True, gloss=0., bevel=False):
            # Smooth through the section, keeping a hard colour break at
            # each paint boundary. Both edges share the same position.
            rows = np.array(rows)
            tangent = (np.roll(rows, -1, axis=1) - np.roll(rows, 1, axis=1)
                       if closed else np.gradient(rows, axis=1))
            normals = nrm(np.cross(nrm(np.gradient(rows, axis=0)), nrm(tangent)))
            count = rows.shape[1]
            for j, colour in enumerate(colours):
                faces = normals[j:j+2]
                if bevel:
                    faces = nrm(np.cross(rows[j+1]-rows[j], tangent[j:j+2]))
                ids = [[vertex(p, n, c, gloss) for p, n in zip(row, ns)]
                       for row, ns, c in zip(rows[j:j+2], faces, colour)]
                for i in range(count if closed else count-1):
                    nxt = (i+1) % count
                    drv.quad(ids[0][i], ids[1][i], ids[1][nxt], ids[0][nxt], faces[0,i])

        # Forehead, cheeks and extended chin share a single continuous shell.
        # Each station gives its elevation, half breadth and fore/aft reach.
        heights, breadth, nose, back = np.array([
            (-128, 72, 131, 73), (-118, 87, 147, 84), (-89, 103, 151, 110),
            (-50, 114, 150, 131), (-24, 118, 144, 139), (16, 120, 139, 144),
            (47, 118, 135, 141), (70, 111, 130, 131), (88, 102, 119, 118),
            (105, 88, 103, 104), (120, 67, 76, 80), (132, 39, 43, 46),
            (136, 18, 19, 20)]).T

        def skin(angle, y, lift=0.):
            c, s = math.cos(angle), math.sin(angle)
            x = np.interp(y, heights, breadth)
            z = np.interp(y, heights, nose if c >= 0 else back)
            return np.array([s*(x+lift), y, -c*(z+lift)])

        # Shift the band boundaries up towards the nape, carrying the paint
        # right around the shell with a continuous join on the chin.
        sections = [(-126,-84,trim), (-120,-77,gasket), (-116,-73,white),
                    (-110,-62,paint), (-105,-56,white), (-95,-44,trim),
                    (-87,-28,white), (-83,-21,paint), (-58,10,trim),
                    (-53,16,white), (-26,27,white), (6,38,white),
                    (31,49,white), (55,61,trim), (63,67,paint),
                    (75,83,white), (79,88,trim), (83,92,white),
                    (99,105,white), (111,115,white), (122,124,white),
                    (131,132,white), (136,136,white)]
        angles = np.linspace(-math.pi, math.pi, 56, endpoint=False)
        rings = [[skin(a, lo+(hi-lo)*(.5-.5*math.cos(a))) for a in angles]
                 for lo, hi, _ in sections]
        bands(rings, [(c, c) for _, _, c in sections[:-1]], gloss=.17)
        pole = vertex(np.array([0., 137., 0.]), (0,1,0), white)
        edge = [vertex(p, nrm(p), white) for p in rings[-1]]
        for k in range(len(edge)):
            drv.tri(edge[k-1], edge[k], pole, (0,1,0))

        # Rolled lower edge turning in to a fluted neck seal over the balaclava.
        seal = [rings[0]]
        for x, y, z, slope in ((81,-122,95,15), (71,-122,77,8), (69,-131,75,5),
                              (64,-134,71,4), (63,-136,67,3), (54,-136,53,2)):
            seal.append([np.array([x*math.sin(a), y-slope*math.cos(a), 5-z*math.cos(a)]) for a in angles])
        bands(seal[::-1], [(c,c) for c in (trim,gasket,trim,gasket,trim,gasket)])

        # Shield narrows into the side pivots. A thick black lip surrounds
        # a convex blue smoke lens with a narrow, cool sky band near its top.
        shield = []
        lens = [(0., -3., trim), (.035, 4., gasket), (.08, 7., trim*2),
                (.115, 8., (15,23,36)), (.30, 11., (23,34,52)),
                (.55, 12., (38,59,86)), (.65, 12., (64,102,137)),
                (.70, 12., (92,134,168)), (.78, 11., (44,68,99)),
                (.87, 10., (22,34,52)), (.90, 8., trim*2),
                (.955, 6., gasket), (1., -3., trim)]
        for t, lift, _ in lens:
            row = []
            for u in np.linspace(-1., 1., 41):
                angle = u*(1.46 - .11*(2*t-1)**4)
                y0 = -25 + 15*u*u + 9*u**6
                y1 = 58 - 9*u*u - 19*u**6
                row.append(skin(angle, y0+(y1-y0)*t, lift*(1-.65*u*u)))
            shield.append(row)
        bands(shield, [(a[2],b[2]) for a,b in zip(lens,lens[1:])], closed=False, gloss=.31)

        # Leading edge of the aerodynamic chin lip. The lower return
        # blends back into the shell before it reaches the neck roll.
        chin = []
        for offset, lift in ((0.,-3.), (3.,5.), (9., 7.), (12.,3.), (18.,-3.)):
            row = []
            for u in np.linspace(-1.,1.,33):
                y = -107 + 39*u*u + (offset-9.)*(1.-.85*u**4)
                row.append(skin(1.34*u, y, (lift+1.)*(1.-u**6)-3.))
            chin.append(row)
        bands(chin, [(trim,trim),(trim,trim*2),(steel*.83,steel),(white,white)], False, .15)

        def port(angle, y, span, half, rake):
            # A tapered intake seated in the shell, with a raised outer
            # lip, rolled edge and shadowed throat. Angles run around Y.
            shape = [(-1.,-.66),(-.78,-1.),(.78,-1.),(1.,-.66),
                     (1.,.66),(.78,1.),(-.78,1.),(-1.,.66)]
            lips = []
            for size, lift in ((1.05,-2.), (1.,2.), (.77,4.), (.68,1.)):
                lips.append([skin(angle+size*x*span, y+size*(v*half+x*rake), lift) for x,v in shape])
            bands(lips, [(trim,trim),(steel*.65,trim),(gasket,gasket)], bevel=True)
            face = np.array([math.sin(angle),0.,-math.cos(angle)])
            point = vertex(skin(angle,y,1.), face, gasket)
            lip = [vertex(p, face, gasket) for p in lips[-1]]
            for j in range(len(lip)):
                drv.tri(lip[j-1], lip[j], point, face)

        for s in (-1, 1):
            # Two-stage aluminium pivot, dark ratchet, socket head and
            # a contrasting release tab on each side of the visor.
            normal = nrm((s, .025, -.115))
            axis = np.cross(normal, (0.,1.,0.))
            up = np.cross(axis, normal)
            axis = -axis
            pivot = skin(s*1.436, 15.)
            sockets = [(21,-4),(22,1),(20,4),(16,5),(14,7),(9,7),(7,5),(4,5)]
            rings = [[pivot + normal*h + r*(up*math.cos(a)+axis*math.sin(a))
                      for a in np.linspace(0,2*math.pi,20,endpoint=False)] for r,h in sockets]
            bands(rings, [(c,c) for c in (trim,steel*.64,gasket,trim,steel,steel*.5,trim)], gloss=.25)
            disc(drv, hc+(pivot+normal*5)*.001, normal, .004, gasket, sides=20)
            latch = hc + (pivot - 20*up + 1.4*normal + 7*s*axis)*.001
            box(drv, latch, (.007, .011, .004), trim, np.stack((axis,up,normal)))
            box(drv, latch + normal*.004, (.004, .006, .0015), paint, np.stack((axis,up,normal)))
            # Forward and side vents follow the local curvature and rake.
            port(s*.155,-57,.125,12.,s*1.5)
            for y in (-60., -54.):
                lip = [hc + skin(s*a, y+1.5*(a-.155)/.125, 3.)*.001 for a in (.06,.155,.25)]
                tube(drv, lip, [.0013]*3, steel*.6, sides=6)
            for k in range(3):
                port(s*(.87+.115*k), -65+5*k, .038, 11., -s*2.)
            port(s*.39, 89., .145, 5., s*1.5)
            port(s*2.42, 44., .16, 5., s*3.)

    def build_wheel_and_driver(self):
        E, sp = self.E, self.spec
        right, up, fwd = self.basis()
        # Rim top just below the lowest gauge in the picture.
        low_row = max(g[2] + g[3] / 1.2 for g in sp["gauges"]) + 10
        rim_top = self.E + nrm(self.art_dir(np.array(ART_W / 2), np.array(low_row))) * 0.56
        tilt = math.radians(22)
        axis = np.array([0.0, math.sin(tilt), math.cos(tilt)])  # towards the driver
        wup = np.array([0.0, math.cos(tilt), -math.sin(tilt)])
        R = 0.185
        C = rim_top - wup * R
        if hasattr(self.kit, 'wheel_centre'):
            C = self.kit.wheel_centre.copy()
            R = self.kit.wheel_radius
            tilt = self.kit.wheel_tilt
            axis = np.array([0.0, math.sin(tilt), math.cos(tilt)])
            wup = np.array([0.0, math.cos(tilt), -math.sin(tilt)])
        left = np.array([1.0, 0.0, 0.0])
        shoulder_l = E + np.array([0.20, -0.215, 0.11])
        shoulder_r = E + np.array([-0.20, -0.215, 0.11])
        L1, L2 = 0.33, 0.31
        if hasattr(self.kit, 'arm_fit'):
            width, height, setback, L1, L2 = self.kit.arm_fit
            shoulder_l = E + (width, height, setback)
            shoulder_r = E + (-width, height, setback)
        # Use the same hand position for the reach sweep, posed wrists and meshes.
        grip_angle = getattr(self.kit, "grip_angle", math.radians(60))
        # Move the wheel towards the driver until the hands reach it comfortably.
        for _ in range(40):
            grip_l = C + R * (math.cos(grip_angle) * wup + math.sin(grip_angle) * left)
            wrist_l = grip_l + nrm(shoulder_l - grip_l) * 0.07
            if np.linalg.norm(wrist_l - shoulder_l) <= 0.90 * (L1 + L2):
                break
            C = C + axis * 0.01 + wup * 0.004
        if hasattr(self.kit, 'wheel_centre'):
            # Fit both wrists over the whole steering/torso-lean envelope, not only
            # straight ahead. Hands remain on the rim without stretching the IK.
            hip = E + np.array([0.0, -0.72, -0.095])
            maximum = math.inf
            for _ in range(64):
                grip_l = C + R * (math.cos(grip_angle) * wup + math.sin(grip_angle) * left)
                grip_r = C + R * (math.cos(grip_angle) * wup - math.sin(grip_angle) * left)
                wrist_l = grip_l + nrm(shoulder_l - grip_l) * 0.07
                wrist_r = grip_r + nrm(shoulder_r - grip_r) * 0.07
                maximum = 0.0
                for lean in (-.08, 0., .08):
                    shoulders = (np.array([shoulder_l, shoulder_r]) - hip) @ rot_axis((0,0,1),lean) + hip
                    for steering in np.linspace(-2.4, 2.4, 33):
                        wrists = (np.array([wrist_l,wrist_r]) - C) @ rot_axis(axis,steering) + C
                        maximum = max(maximum, float(np.linalg.norm(wrists-shoulders,axis=1).max()))
                if maximum <= L1 + L2 - .006:
                    break
                C = C + np.array([0.0, 0.0, .005])
                if E[2] - C[2] < .30:
                    raise ValueError('Steering reach would put the rim too close to the driver')
            if maximum > L1 + L2 - .006:
                raise ValueError('Cannot fit the steering reach inside its cabin')
            self.info['wheel_reach'] = dict(max_distance=maximum, arm_length=L1+L2,
                                           steering_limits=[-2.4,2.4], lean_limits=[-.08,.08])
        grip_r = C + R * (math.cos(grip_angle) * wup - math.sin(grip_angle) * left)
        wrist_r = grip_r + nrm(shoulder_r - grip_r) * 0.07
        self.wheel = dict(C=C, axis=axis, wup=wup, R=R)
        wheel = Mesh()
        detailed_wheel = hasattr(self.kit, 'wheel_centre')
        black = self.trim*.56 if detailed_wheel else np.array([22.0, 22.0, 24.0])
        torus(wheel, C, axis, R, 0.017, black, nu=80 if detailed_wheel else 24,
              nv=12 if detailed_wheel else 6, up_hint=wup)
        hub = C + axis * -0.04
        column_length = .30 + (getattr(self.kit, 'dash_recess', 0.) / axis[2] if detailed_wheel else 0.)
        if hasattr(self.kit, 'column_length'):
            if not np.allclose(C, self.kit.wheel_centre):
                raise ValueError('Steering reach would pull the wheel out of its bearing')
            column_length = self.kit.column_length
        grips = ((grip_l, wrist_l, 1), (grip_r, wrist_r, -1))
        if detailed_wheel:
            self._padded_wheel(wheel, hub, column_length, grips)
            self.info['steering_column_end'] = (hub - axis * column_length).tolist()
        else:
            superellipsoid(wheel, hub, (0.055, 0.055, 0.03), black, frame_from(-axis, wup), 0.5, 0.5, 10, 4)
            disc(wheel, hub + axis * 0.031, axis, 0.03, self.accent, sides=10, up_hint=wup)
            for a in (90, -90, 180):  # three spokes: left, right, down
                d = (math.cos(math.radians(a)) * wup + math.sin(math.radians(a)) * left)
                tube(wheel, [hub + d * 0.04, C + d * (R - 0.012)], [0.012, 0.010], np.array([60.0, 60.0, 64.0]), sides=4,
                     up=axis, flat=2.2)
            tube(wheel, [hub, hub - axis * column_length], [0.022, 0.026], black, sides=8, up=wup)
            glove = np.array([18.0, 18.0, 20.0])
            cuff = self.accent * 0.9
            for grip, wrist, s in grips:
                tang = nrm(np.cross(axis, grip - C))
                Rg = frame_from(tang, axis)
                superellipsoid(wheel, grip + axis * 0.012, (0.045, 0.03, 0.05), glove, Rg, 0.5, 0.5, 8, 5)
                superellipsoid(wheel, grip + axis * 0.02 + tang * 0.045 * s, (0.012, 0.012, 0.025), glove, Rg, 0.8, 0.8, 6, 4)
                tube(wheel, [grip + nrm(wrist - grip) * 0.03, wrist], [0.032, 0.036], cuff, sides=8)
        self.parts.append(("wheel", KIND_WHEEL, wheel, list(C) + list(axis) + [8.0, 2.4] + [0.0] * 4))
        # Driver: helmet, suit, legs (one rigid part, leaning about the hip).
        suit = self.paint if self.paint.max() - self.paint.min() > 50 and self.paint.max() > 80 else self.accent
        self.info["suit"] = [int(x) for x in suit]
        drv = Mesh()
        H = E + np.array([0.0, -0.72, -0.095])
        if detailed_wheel:
            fabric = np.minimum(.88*suit + self.trim*.32, 255.)
            panel, piping = self.trim*.87, np.minimum(self.head*1.95, 255.)
            self._racing_suit(drv, H, (shoulder_l + shoulder_r)*.5, fabric, panel, piping)
            hc = E + np.array([0., -.025, .085]) + getattr(self.kit, 'head_offset', np.zeros(3))
            self._racing_helmet(drv, hc, suit)
            crown = max(p[1] for p in drv.P)
            self.info['driver_headroom'] = float(self.roof_y - crown)
            if self.info['driver_headroom'] < .02:
                raise ValueError('Driver has less than 2 cm of head clearance')
        else:
            recl = math.radians(22)
            tdir = np.array([0.0, math.cos(recl), math.sin(recl)])
            Rt = np.stack([np.array([1.0, 0.0, 0.0]), tdir, np.cross(np.array([1.0, 0.0, 0.0]), tdir)])
            superellipsoid(drv, H + tdir * 0.12, (0.17, 0.13, 0.12), suit * 0.8, Rt, 0.6, 0.6, 10, 6)   # pelvis
            superellipsoid(drv, H + tdir * 0.40, (0.20, 0.19, 0.125), suit, Rt, 0.6, 0.6, 10, 6)         # chest
            Sc = (shoulder_l + shoulder_r) / 2
            for sh in (shoulder_l, shoulder_r):
                superellipsoid(drv, sh, (0.06, 0.06, 0.06), suit, np.eye(3), 1.0, 1.0, 8, 5)
            neck_top = E + np.array([0.0, -0.09, 0.10])
            tube(drv, [Sc + np.array([0.0, 0.0, 0.0]), neck_top], [0.065, 0.058], np.array([30.0, 30.0, 32.0]), sides=8)
            superellipsoid(drv, Sc + np.array([0.0, 0.035, 0.0]), (0.085, 0.03, 0.08), suit * 0.85, np.eye(3), 0.6, 0.6, 8, 4)  # collar
            hc = E + np.array([0.0, 0.02, 0.085])
            white = np.array([228.0, 228.0, 225.0])
            superellipsoid(drv, hc, (0.125, 0.135, 0.145), white, np.eye(3), 1.0, 1.0, 14, 9)
            # stripe over the top in the accent colour, visor in front of the eyes
            superellipsoid(drv, hc + np.array([0.0, 0.004, 0.0]), (0.04, 0.136, 0.147), self.accent, np.eye(3), 1.0, 0.5, 8, 5,
                           vmin=0.05, vmax=0.5)
            Rv = frame_from(np.array([0.0, 0.0, -1.0]), (0.0, 1.0, 0.0))
            # visor: the front of a slightly larger shell, cut to a band at eye height
            superellipsoid(drv, hc + np.array([0.0, -0.022, -0.006]), (0.128, 0.052, 0.150), np.array([14.0, 16.0, 22.0]),
                           np.eye(3), 0.5, 1.0, 14, 4, vmin=-0.5, vmax=0.5)
            # legs to the pedals
            for s in (1, -1):
                hip = H + np.array([0.11 * s, 0.0, 0.0])
                knee = H + np.array([0.13 * s, 0.13, -0.46])
                ankle = np.array([H[0] + 0.12 * s, self.floor_y + 0.12, knee[2] - 0.40])
                tube(drv, [hip, knee], [0.085, 0.065], suit * 0.9, sides=8)
                tube(drv, [knee, ankle], [0.06, 0.045], suit * 0.9, sides=8)
                superellipsoid(drv, ankle + np.array([0.0, 0.0, -0.06]), (0.05, 0.05, 0.12), np.array([20.0, 20.0, 22.0]),
                               np.eye(3), 0.5, 0.5, 8, 4)
        self.parts.append(("driver", KIND_DRIVER, drv, list(H) + [0.0] * 9))
        # Arm segments: canonical, along +Y from 0 to their length (the engine places them).
        for kind, name, L, r0, r1 in ((KIND_UPPER_L, "upper_l", L1, 0.055, 0.045), (KIND_UPPER_R, "upper_r", L1, 0.055, 0.045),
                                      (KIND_FORE_L, "fore_l", L2, 0.045, 0.034), (KIND_FORE_R, "fore_r", L2, 0.045, 0.034)):
            seg = Mesh()
            if detailed_wheel:
                self._sleeve(seg, kind, L, fabric, panel, piping)
            else:
                # 12 sides: the sleeves cross the view when the wheel turns far (8 showed facets)
                sleeve = suit * 0.88
                tube(seg, [np.zeros(3), np.array([0.0, L * 0.5, 0.0]), np.array([0.0, L, 0.0])], [r0, (r0 + r1) / 2, r1],
                     sleeve, sides=12, up=(0.0, 0.0, 1.0))
                superellipsoid(seg, np.zeros(3), (r0, r0, r0), sleeve, np.eye(3), 1.0, 1.0, 12, 6)
            self.parts.append((name, kind, seg, [L] + [0.0] * 11))
        self.arms = dict(shoulder_l=shoulder_l, shoulder_r=shoulder_r, L1=L1, L2=L2,
                         wrist_l=wrist_l - C, wrist_r=wrist_r - C, H=H)

    # -- gauge needles ------------------------------------------------------------------------------
    def build_needles(self):
        right, up, fwd = self.basis()
        kit = getattr(self, "kit", None)
        for name, gx, gy, grx, a0, a1, full in self.spec["gauges"]:
            if kit is not None and name in kit.dials:
                # Round 2: on the modelled dial face (recessed in its tube).
                dl = kit.dials[name]
                pivot = dl["centre"]
                axis = nrm(dl["normal"])
                d_up = nrm(up - axis * np.dot(up, axis))
                d_right = nrm(np.cross(axis, d_up))
                radius = dl["radius"]
            else:
                P, z = self.relief_point(np.array([float(gx)]), np.array([float(gy)]), self.car.T)
                pivot = P[0]
                axis = nrm(self.E - pivot)  # towards the driver
                d_up = nrm(up - axis * np.dot(up, axis))
                d_right = nrm(np.cross(axis, d_up))  # the driver's right on the dial
                # Radius of the dial in metres: the picture radius at the dial's depth.
                px = self.art_dir(np.array([gx + grx]), np.array([gy]))[0] * z[0] + self.E
                radius = np.linalg.norm(px - pivot)
            ang0 = math.radians(a0)
            zero = math.cos(ang0) * d_up + math.sin(ang0) * d_right
            side = np.cross(axis, zero)
            m = Mesh()
            col = np.array([255.0, 110.0, 30.0]) if name != "aux" else np.array([235.0, 235.0, 230.0])
            if kit is not None and "needle" in kit.spec:
                col = np.asarray(kit.spec["needle"], float) if name != "aux" else col
            front = pivot + axis * 0.006
            tip = front + zero * radius * 0.86
            tail = front - zero * radius * 0.16
            ids = [m.vert(tail + side * 0.004, axis, col, bake=False), m.vert(tip + side * 0.0012, axis, col, bake=False),
                   m.vert(tip - side * 0.0012, axis, col, bake=False), m.vert(tail - side * 0.004, axis, col, bake=False)]
            m.quad(ids[0], ids[1], ids[2], ids[3], axis)
            disc(m, front + axis * 0.002, axis, radius * 0.09, np.array([16.0, 16.0, 18.0]), sides=10)
            sweep = math.radians(a1 - a0)
            kind = {"speed": KIND_NEEDLE_SPEED, "rpm": KIND_NEEDLE_RPM, "aux": KIND_NEEDLE_AUX}[name]
            # p[8]: the needle's glow at night (emission at full instrument lights; 0 = none)
            glow = 0.9 if kit is not None else 0.0
            self.parts.append(("needle_" + name, kind, m, list(pivot) + list(axis) + [sweep, float(full), glow] + [0.0] * 3))
            self.info.setdefault("gauges", []).append(dict(name=name, pivot=[round(float(x), 4) for x in pivot],
                                                          radius=round(float(radius), 4), sweep_deg=a1 - a0))

    # -- wipers -------------------------------------------------------------------------------------
    def build_wipers(self):
        car = self.car
        g, gn, ws = car.glass_info()
        if not ws.any():
            self.wiper = None
            return
        W = g[ws]
        area = car.area[car.glass][ws]
        # Main windscreen plane: the largest windscreen face orientation.
        k = int(np.argmax(area))
        N = gn[ws][k]
        dk = float(W[k, 0] @ N)
        same = (np.abs(gn[ws] @ N) > 0.9995) & (np.abs(W[:, 0] @ N - dk) < 0.01)  # coplanar with it
        P = W[same].reshape(-1, 3)
        d0 = float(np.mean(P @ N))
        # In-plane axes: across (model +X projected) and up the glass.
        across = nrm(np.array([1.0, 0.0, 0.0]) - N * N[0])
        upg = nrm(np.cross(N, across))
        if upg[1] < 0:
            upg = -upg
        s = P @ across
        t = P @ upg
        smin, smax, tmin, tmax = s.min(), s.max(), t.min(), t.max()
        width, height = smax - smin, tmax - tmin
        # Keep 6 % margins: the decal frame covers the glass edges.
        smin += 0.06 * width
        smax -= 0.06 * width
        tmin += 0.04 * height
        width = smax - smin
        count = self.spec.get("wipers", 2)
        lift = getattr(self.kit, 'wiper_standoff', .022)
        Ws = W[same]

        def bottom(sv):
            """Lowest point of the main windscreen faces at this position across the glass (the
            bottom edge is not always straight)."""
            for tv in np.linspace(tmin - 0.04 * height, tmax, 120):
                q = across * sv + upg * tv + N * (d0 + 0.05)
                tt, _ = ray_tris(q[None], -N[None], Ws)
                if np.isfinite(tt[0]):
                    return tv
            return tmin

        base = lambda sv, tv: across * sv + upg * (bottom(sv) + 0.05) + N * (d0 + lift)
        park = -across  # blades rest along the base, pointing to the car's right (passenger side)
        # Blades rest along the base pointing to the passenger side and sweep up: a tandem pair
        # with pivots at the driver's end of each blade, or one long central wiper.
        if count == 2:
            pivots = [base(smin + 0.93 * width, tmin + 0.03), base(smin + 0.47 * width, tmin + 0.03)]
            reach = min(0.45 * width, 0.92 * height)
            sweep = math.radians(92)
        else:
            pivots = [base(smin + 0.53 * width, tmin + 0.03)]
            reach = min(0.50 * width, 0.95 * height)
            sweep = math.radians(140)
        # Sign: positive rotation about N must lift the blade up the glass.
        test = park @ rot_axis(N, 0.3)
        sgn = 1.0 if test @ upg > 0 else -1.0
        # Shorter blades until every blade point stays over the windscreen, 5..40 mm above it, over
        # the whole sweep (curved screens: the plane is the largest face's).
        Wg = car.T[car.glass]

        def blade_ok(r):
            for pv in pivots:
                for f in np.linspace(0.0, 1.0, 9):
                    R = rot_axis(N, sweep * sgn * f)
                    for rr in np.linspace(r * 0.3, r, 6):
                        q = pv + (park * rr) @ R - N * 0.012  # bottom of the rubber
                        t, _ = ray_tris(q[None] + N * 0.05, -N[None], Wg)
                        if not 0.052 < t[0] < 0.08:
                            return False
            return True

        while reach > 0.2 and not blade_ok(reach):
            reach *= 0.95
        r1 = reach
        r0 = reach * 0.30
        self.wiper = dict(N=N, pivots=pivots, park=park, sweep=sweep * sgn, r0=r0, r1=r1, count=count,
                          plane=(across, upg, d0, smin, smax, tmin, tmax))
        black = np.array([18.0, 18.0, 20.0])
        for i, pv in enumerate(pivots):
            m = Mesh()
            side = np.cross(N, park)
            tube(m, [pv, pv + park * (r0 + 0.05) + N * 0.012, pv + park * ((r0 + r1) / 2) + N * 0.016],
                 [0.010, 0.008, 0.007], black, sides=4, up=N, flat=1.6)
            disc(m, pv + N * 0.012, N, 0.022, black, sides=8)
            # blade: frame on top, rubber below, spanning [r0, r1]
            a, b = pv + park * r0, pv + park * r1
            tube(m, [a + N * 0.008, b + N * 0.008], [0.009, 0.009], black, sides=4, up=N, flat=1.2)
            tube(m, [a - N * 0.008, b - N * 0.008], [0.004, 0.004], np.array([10.0, 10.0, 10.0]), sides=4, up=N)
            self.parts.append(("wiper%d" % i, KIND_WIPER, m, list(pv) + list(N) + [self.wiper["sweep"], r0, r1] + [0.0] * 3))
        self.info["wipers"] = dict(count=count, reach=round(float(r1), 3), sweep_deg=round(math.degrees(sweep), 1),
                                   glass_w=round(float(width), 3), glass_h=round(float(height), 3))

    # -- shading and model record -------------------------------------------------------------------
    def bake(self, m):
        """Baked light on flat colours: a soft key light from above the windscreen, bounce light on
        surfaces facing down, darker low in the cabin (the engine draws colours unlit; ray-traced
        shadows darken them further)."""
        L = nrm(np.array([0.0, 0.85, -0.5]))
        S = nrm(np.array([0.0, 0.55, -0.85]))  # the windscreen seen in glossy trim from the seat
        span = max(self.roof_y - self.floor_y, 0.5)
        for i in range(len(m.P)):
            if not m.bake[i]:
                continue
            n = m.N[i]
            if m.bake[i] == 2:
                # dash3d surfaces: a flatter curve (the pictures' dashes are lit softly, highlights
                # come from the sheen below)
                k = 0.78 + 0.15 * max(0.0, float(n @ L)) + 0.05 * float(n[1]) + 0.1 * max(0.0, -float(n[1]))
                ao = 0.86 + 0.14 * min(max((m.P[i][1] - self.floor_y) / span, 0.0), 1.0)
            else:
                # light bounced off the road and the seats reaches surfaces facing down (headliner)
                k = 0.62 + 0.38 * max(0.0, float(n @ L)) + 0.08 * float(n[1]) + 0.22 * max(0.0, -float(n[1]))
                ao = 0.72 + 0.28 * min(max((m.P[i][1] - self.floor_y) / span, 0.0), 1.0)
            c = m.C[i] * k * ao * m.A[i]
            g = m.G[i]
            if g > 0.0:
                # Sheen (dash3d materials): the bright windscreen mirrored in glossy plastic, leather
                # and chrome as the driver sees it, the highlights the original artists painted.
                v = nrm(m.P[i] - self.E)
                r = v - 2.0 * float(v @ n) * n
                s = max(0.0, float(r @ S)) ** 10 * g
                c = c + (np.array([235.0, 238.0, 245.0]) - c) * min(s, 0.6)
            m.C[i] = np.clip(c, 0, 255)

    def record(self):
        w = self.wiper
        a = self.arms
        full = {g[0]: float(g[6]) for g in self.spec["gauges"]}  # the gauges' full scales
        rec = dict(eye=self.E, pitch=[self.pitch], fov=[REF_VFOV])
        if w:
            rec.update(wiper_normal=w["N"], wiper_count=[w["count"]], wiper_sweep=[w["sweep"]], wiper_r0=[w["r0"]],
                       wiper_r1=[w["r1"]], wiper_pivot_a=w["pivots"][0],
                       wiper_pivot_b=w["pivots"][1] if w["count"] > 1 else w["pivots"][0], wiper_park=w["park"])
        rec.update(hip=a["H"], shoulder_l=a["shoulder_l"], shoulder_r=a["shoulder_r"], upper_len=[a["L1"]],
                   fore_len=[a["L2"]], pole_l=nrm(np.array([1.0, -0.7, 0.35])), wheel_centre=self.wheel["C"],
                   wheel_axis=self.wheel["axis"], steer_ratio=[8.0], wheel_max=[2.4], wrist_l=a["wrist_l"],
                   wrist_r=a["wrist_r"], speed_full=[full["speed"]], rpm_full=[full.get("rpm", 10000.0)], redline=[8000.0],
                   cabin_floor=[self.floor_y], cabin_roof=[self.roof_y])
        if getattr(self, "dash_light", None):
            dl = self.dash_light
            rec.update(dash_light=dl["pos"], dash_light_dir=dl["dir"], dash_light_color=dl["color"],
                       dash_light_range=[dl["range"]])
        out = []
        for name, n in MODEL_FIELDS:
            vals = list(np.asarray(rec.get(name, [0.0] * n), float).reshape(-1))
            assert len(vals) == n, name
            out += vals
        out += [0.0] * (64 - len(out))
        return out

    def build(self, dial_hd=None, round1=False):
        from shadow_interior import ShadowInterior, is_shadow_car
        custom_shadow = not round1 and is_shadow_car(self.car)
        if custom_shadow:
            # Keep the dashboard fixed in the car; adjust the real seat/eye and
            # steering position together, following the period cockpit reference.
            self.E = ShadowInterior.nominal_eye(self.spec)
            self.floor_y = floor_below(self.car, self.E[0], self.E[2]-.4) + .06
            self.roof_y = roof_above(self.car, self.E[0], self.E[2])
            self.pitch = math.radians(8.0)
            self.info['pitch_deg'] = 8.0
            self.info['camera_basis'] = 'raised, forward driver seat; fixed dashboard; period mid-engined supercar reference'
        else:
            self.solve_pitch()
        static = Mesh()
        self.kit = None
        if custom_shadow:
            # The bespoke pod now carries the user's original dial faces.
            # Keep their measured zero angles, sweeps and scales.
            self.kit = ShadowInterior(self).build(dial_hd)
            self.trim, self.wall, self.head = np.array([61., 63., 66.]), np.array([130., 101., 73.]), np.array([105., 101., 95.])
            static.add(self.kit.mesh)
            self.info['dash3d'] = self.kit.info
        elif not round1 and self.car.model in dash3d.DASH:
            # Round 2: the dashboard modelled in 3D (tools/dash3d.py), its dials on the measured gauges,
            # its shape (the cluster's outline, the lip, the bands) measured on the picture.
            from fitted_cabin import dashboard
            self.kit = dashboard(self, self.art.layout(dash3d.DASH[self.car.model], self.spec["gauges"])).build(dial_hd)
            static.add(self.kit.mesh)
            self.info["dash3d"] = self.kit.info
            self.info["shape"] = self.art.shape
        else:
            static.add(self.build_dash())
        self.info["dash_tris"] = static.tris()
        static.add(self.kit.shell() if hasattr(self.kit, 'shell') else self.build_shell())
        interior = self.build_interior()
        self.info["interior_tris"] = interior.tris()
        static.add(interior)
        self.build_wheel_and_driver()
        self.build_needles()
        self.build_wipers()
        self.bake(static)
        for _, kind, m, _ in self.parts:
            if kind in (KIND_WHEEL, KIND_DRIVER, KIND_UPPER_L, KIND_UPPER_R, KIND_FORE_L, KIND_FORE_R, KIND_WIPER):
                self.bake(m)
        self.parts.insert(0, ("cockpit", KIND_STATIC, static, [0.0] * 12))
        kit = self.kit
        if kit is not None:
            # Night: the instrument glow (dial markings in the car's tint), switched lamps and
            # displays, the dial glass; the instrument light between the dials, towards the
            # driver's hands.
            if kit.glow.tris():
                self.parts.append(("glow", KIND_GLOW, kit.glow, [0.0] * 6 + [kit.spec.get("glow", 0.55)] + [0.0] * 5))
            for name, fn, arg, emis, lm in kit.lamps:
                self.parts.append((name, KIND_LAMP, lm, [0.0] * 6 + [float(fn), float(arg), float(emis)] + [0.0] * 3))
            if kit.cover.tris():
                self.parts.append(("dial_glass", KIND_COVER, kit.cover, [0.0] * 12))
            if kit.dials:
                cs = np.array([d["centre"] for d in kit.dials.values()])
                ns = np.array([d["normal"] for d in kit.dials.values()])
                pos = cs.mean(0) + nrm(ns.mean(0)) * 0.06
                aim = self.wheel["C"] + np.array([0.0, 0.05, 0.10])
                tint = np.asarray(kit.spec.get("tint", (1.0, 0.8, 0.55)), float)
                col = (tint * 0.75 + 0.25) * kit.spec.get("light", 2.0)
                self.dash_light = dict(pos=pos, dir=nrm(aim - pos), color=col, range=kit.spec.get("light_range", 0.95))
        self.info["tris"] = {name: m.tris() for name, _, m, _ in self.parts}
        self.info["tris_total"] = sum(m.tris() for _, _, m, _ in self.parts)
        self.info["eye"] = [round(float(x), 3) for x in self.E]
        self.info["paint"] = [int(x) for x in self.paint]
        self.info["accent"] = [int(x) for x in self.accent]
        self.info["leather"] = None if self.leather is None else [int(x) for x in self.leather]
        self.info["trim"] = [int(x) for x in self.trim]
        self.info["floor_y"] = round(float(self.floor_y), 3)
        self.info["roof_y"] = round(float(self.roof_y), 3)


def write_bin(path, cockpits, atlas):
    verts, inds, parts = [], [], []
    # One record per model index (models without a cockpit keep zeros and have no parts).
    models = [[0.0] * 64 for _ in range(max([ck.car.model for ck in cockpits] + [-1]) + 1)]
    for ck in cockpits:
        models[ck.car.model] = ck.record()
        for name, kind, m, params in ck.parts:
            start = len(inds)
            base = len(verts)
            for k in range(len(m.P)):
                c = m.C[k]
                verts.append((tuple(np.asarray(m.P[k], np.float32)), tuple(np.asarray(m.N[k], np.float32)),
                              tuple(m.UV[k]), rgba(c), int(m.PAT[k]), int(m.TB[k]), int(m.TS[k])))
            for a, b, c in m.T:
                inds += [a + base, b + base, c + base]
            p = list(params) + [0.0] * (12 - len(params))
            parts.append(("%s_%s" % (ck.car.name, name), ck.car.model, kind, start, len(inds) - start, p[:12]))
    data = atlas.pack()
    verts = [(p, n, uv, c, pat, atlas.resolve(tb) if pat & 0xFF in (5, 6) else 0, ts)
             for p, n, uv, c, pat, tb, ts in verts]
    with nullcontext(path) if hasattr(path, 'write') else open(path, "wb") as f:
        f.write(b"SCKP" + struct.pack("<I", FILE_VERSION))
        f.write(struct.pack("<5I", len(models), len(parts), len(verts), len(inds), data.shape[0]))
        for rec in models:
            f.write(struct.pack("<64f", *rec))
        for name, model, kind, s, n, p in parts:
            f.write(name.encode()[:31].ljust(32, b"\0") + struct.pack("<4I12f", model, kind, s, n, *p))
        arr = np.zeros(len(verts), VERTEX)
        for i, (p, n, uv, c, pat, tb, ts) in enumerate(verts):
            arr[i] = (p, n, uv, c, pat, tb, ts)
        f.write(arr.tobytes())
        f.write(np.asarray(inds, "<u4").tobytes())
        f.write(np.ascontiguousarray(data).tobytes())
    return len(verts), len(inds), data.shape[0]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) < 4:
        print(__doc__)
        return 1
    extract, track, scrm_path, out = args[:4]
    opts = sys.argv[1:]
    preview_dir = opts[opts.index("--previews") + 1] if "--previews" in opts else None
    only = [int(c) for c in opts[opts.index("--cars") + 1].split(",")] if "--cars" in opts else None
    round1 = "--round1" in opts
    dial_hd = dash3d.load_dial_hd(opts[opts.index("--dial-hd") + 1]) if "--dial-hd" in opts else None
    pal = load_palette(os.path.join(extract, track + "H", track + ".COL"))
    scrm = read_scrm(scrm_path)
    atlas = Atlas()
    cockpits = []
    models = sorted(set(p["owner"] for p in scrm["parts"] if p["kind"] == 1))
    for model in models:
        if model not in CARS:
            print("model %d: no cockpit table, skipped" % model)
            continue
        if only is not None and model not in only:
            continue
        name = next(p["name"] for p in scrm["parts"] if p["kind"] == 1 and p["owner"] == model)
        car = Car(scrm, model, model_pivots(extract, track, name), model_title(extract, name))
        g, gn, ws = car.glass_info()
        if not ws.any():
            print("%s: no windscreen glass in this export, no cockpit" % car.name)
            continue
        art = Art(extract, model, pal, CARS[model])
        spec = dict(CARS[model], gauges=art.gauges)
        if round1:
            spec["binnacle"] = art.binnacle()
        ck = Cockpit(car, art, spec, atlas)
        ck.build(dial_hd, round1)
        if round1:
            ck.info["binnacle"] = [round(float(v), 2) for v in spec["binnacle"]]
        cockpits.append(ck)
        print("%s: %d triangles (%s), eye %s, pitch %.1f deg, wipers %s" % (
            car.name, ck.info["tris_total"], ", ".join("%s %d" % kv for kv in ck.info["tris"].items()), ck.info["eye"],
            math.degrees(ck.pitch), ck.info.get("wipers")))
    if not cockpits:
        print('No selected vehicle has usable windscreen glazing; no cockpit file written', file=sys.stderr)
        return 1
    nv, ni, rows = write_bin(out, cockpits, atlas)
    if "--manual-paint" in opts:
        import s1_paint

        if not only or only[0] != 0 or [ck.car.model for ck in cockpits] != only or round1:
            raise ValueError("Second paint requires every selected cockpit")
        combined = len(only) > 1
        result = s1_paint.apply(extract, track, scrm, only[0], rivals='--rival-paint' in opts,
                                cockpit_models=only if combined else None)
        pairs, paired = result if combined else (result, None)
        # Rebuild in identical order to preserve global vertex indices and the
        # shared dashboard atlas. The single-entry car retains its stock paint.
        alt_atlas = Atlas()
        alternates = []
        for original in cockpits:
            spec = dict(CARS[original.car.model], gauges=original.art.gauges)
            alternate = Cockpit(original.car, original.art, spec, alt_atlas)
            alternate.build(dial_hd)
            alternates.append(alternate)
        stream = io.BytesIO()
        write_bin(stream, alternates, alt_atlas)
        height, width = scrm['atlas'].shape[:2]
        with open(out, "rb") as source:
            data = s1_paint.encode(track, only[0], width, height, pairs, source.read(), stream.getvalue(),
                                   cockpit_models=paired)
        with open(os.path.join(os.path.dirname(out), track + "_hd_paint.bin"), "xb") as target:
            target.write(data)
    info = {ck.car.name: ck.info for ck in cockpits}
    info["_file"] = dict(vertices=nv, triangles=ni // 3, atlas_rows=rows)
    with open(os.path.splitext(out)[0] + ".json", "w") as f:
        json.dump(info, f, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    print("%s: %d models, %d vertices, %d triangles, atlas %d rows" % (out, len(cockpits), nv, ni // 3, rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
