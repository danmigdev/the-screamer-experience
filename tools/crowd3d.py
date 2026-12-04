"""3D spectators on the grandstands, animated in the vertex shader.

The original draws its crowds as pictures: a see-through strip of painted half-length people
in front of the stands of MAP1 / MAP4, and opaque "crowd carpets" (a tiled picture of a crowd
on the slope of a stand: MAP1 to MAP4 and MAP6). Here every stand gets rows of low-poly people:

- figures: an ellipsoid head with a vertex-coloured face (hair, brows / eyes, cheeks) and neck,
  a lofted torso with shoulders, two-bone arms with hands and two-bone legs with shoes, posed
  by inverse kinematics (standing, seated on a bench, leaning on the rail; arms down, on the
  lap, clapping, waving, pointing, raised, holding a flag, a scarf over the head or a banner
  with a neighbour); caps, hats, beanies, neck scarves; builds and heights varied. Three
  levels of detail by distance from the racing line (the camera stays on the track);
- colours: per figure from the painted crowd (the strip's people: skin, hair, shirt; the
  carpet's texels: clothes), applied all around the body; flat vertex colours with baked
  shading (the day look is unlit: shading is what gives the volume);
- stands: strips -> two standing rows on the strip's floor; carpets -> seated rows on benches
  following the slope, the painted crowd behind them replaced by the dark stand surface.

Vertices: the exporter's format (metres, track part), pattern 9 (kPatternCrowd): flat colour,
and the free fields carry the animation data (uv and texBase / texSize are unused by flat faces):

    texBase  anchor of the figure (or of a group holding a banner) relative to the vertex:
             bits 0-10 x, 21-31 z (anchor - vertex, steps of 1/512 m, bias 1024),
             bits 11-20 y (vertex - anchor, steps of 1/256 m, the anchor is the lowest point)
    texSize  limb pivot (shoulder, neck) relative to the vertex, the same steps; y signed
             (bias 512); 0 offsets for the body
    uv.x     integer (exact in a float): bits 0-2 limb (0 body, 1 left arm, 2 right arm,
             3 group cloth, 4 head), 3-5 behaviour, 6 standing, 7-13 yaw (128 steps), 14-23 seed
    uv.y     integer: bits 0-11 rest direction of the arm (octahedral, 6 + 6 bits, model
             space), 12-16 cloth weight (0-31), 17-21 cloth phase (0-31), 22 cloth side

Vertex positions and anchors / pivots lie on a 1/512 m grid (1/256 m in y), so every vertex of
a limb rebuilds the very same pivot: limbs stay rigid. The shader hook and pose() below use the
same maths (pose() renders the CPU previews).
"""

import math
import random

import numpy as np

P_CROWD = 9            # vertex pattern of animated figures (Scene.hlsl kPatternCrowd)
Q_XZ = 1.0 / 512.0     # anchor / pivot steps (m)
Q_Y = 1.0 / 256.0

BODY, ARM_L, ARM_R, CLOTH, HEAD = 0, 1, 2, 3, 4
CALM, CLAP, WAVE, FLAG, HOLD, STILL = 0, 1, 2, 3, 4, 5
UP = np.array([0.0, 1.0, 0.0])


# ---------------------------------------------------------------------------------------------
# Encoding

def snap(p):
    """Positions on the anchor grid (x, z 1/512 m, y 1/256 m)."""
    p = np.asarray(p, float)
    q = np.array([Q_XZ, Q_Y, Q_XZ])
    return np.round(p / q) * q


def oct_encode(d):
    """Unit vector -> 12 bits (octahedral, 6 + 6, folded about y)."""
    d = np.asarray(d, float)
    d = d / (np.linalg.norm(d) or 1.0)
    l1 = abs(d[0]) + abs(d[1]) + abs(d[2])
    x, z = d[0] / l1, d[2] / l1
    if d[1] < 0:
        x, z = (1.0 - abs(z)) * math.copysign(1.0, x), (1.0 - abs(x)) * math.copysign(1.0, z)
    qx = int(round((x * 0.5 + 0.5) * 63))
    qz = int(round((z * 0.5 + 0.5) * 63))
    return qx | (qz << 6)


def oct_decode(bits):
    """12 bits -> unit vectors (numpy, vectorised): the shader's CrowdOctDecode."""
    bits = np.asarray(bits, np.int64)
    x = (bits & 63) / 63.0 * 2.0 - 1.0
    z = ((bits >> 6) & 63) / 63.0 * 2.0 - 1.0
    y = 1.0 - np.abs(x) - np.abs(z)
    neg = y < 0
    fx = np.where(neg, (1.0 - np.abs(z)) * np.where(x >= 0, 1.0, -1.0), x)
    fz = np.where(neg, (1.0 - np.abs(x)) * np.where(z >= 0, 1.0, -1.0), z)
    v = np.stack([fx, y, fz], -1)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def encode_offsets(d, signed_y):
    """Offsets (n, 3) in metres (already multiples of the steps) -> u32 fields."""
    d = np.asarray(d, float)
    x = np.round(d[:, 0] / Q_XZ).astype(np.int64) + 1024
    z = np.round(d[:, 2] / Q_XZ).astype(np.int64) + 1024
    y = np.round(d[:, 1] / Q_Y).astype(np.int64) + (512 if signed_y else 0)
    ok = (x >= 0) & (x < 2048) & (z >= 0) & (z < 2048) & (y >= 0) & (y < 1024)
    return (x | (y << 11) | (z << 21)).astype(np.uint32), ok


def decode_offsets(u, signed_y):
    u = np.asarray(u, np.int64)
    x = ((u & 2047) - 1024) * Q_XZ
    y = (((u >> 11) & 1023) - (512 if signed_y else 0)) * Q_Y
    z = (((u >> 21) & 2047) - 1024) * Q_XZ
    return np.stack([x, y, z], -1)


# ---------------------------------------------------------------------------------------------
# Meshes (figure-local metres: x right, y up, z forward = towards the track)

class Mesh:
    """Indexed triangles with smooth normals and per-vertex colours; one per figure part."""

    def __init__(self, limb=BODY):
        self.limb = limb
        self.P, self.N, self.C, self.T = [], [], [], []
        self.cloth = []  # per vertex (weight 0..1, phase 0..1, side +-1)
        self.pivot = None
        self.armdir = None

    def add(self, P, N, C, cloth=None):
        base = len(self.P)
        for k in range(len(P)):
            self.P.append(np.asarray(P[k], float))
            n = np.asarray(N[k], float)
            self.N.append(n / (np.linalg.norm(n) or 1.0))
            self.C.append(np.asarray(C[k], float))
            self.cloth.append(cloth[k] if cloth is not None else (0.0, 0.0, 1.0))
        return base

    def tri(self, a, b, c):
        """Triangle wound so that cross(b - a, c - a) faces along the vertices' normals."""
        P = self.P
        g = np.cross(P[b] - P[a], P[c] - P[a])
        if np.dot(g, self.N[a] + self.N[b] + self.N[c]) < 0:
            b, c = c, b
        self.T.append((a, b, c))

    def quad(self, a, b, c, d):
        self.tri(a, b, c)
        self.tri(a, c, d)

    def arrays(self):
        return (np.array(self.P), np.array(self.N), np.array(self.C), np.array(self.T, np.int64),
                np.array(self.cloth, float))


def frame_of(axis):
    """Two unit vectors perpendicular to axis (stable)."""
    a = np.asarray(axis, float)
    a = a / (np.linalg.norm(a) or 1.0)
    h = np.array([0.0, 0.0, 1.0]) if abs(a[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(a, h)
    u /= np.linalg.norm(u)
    v = np.cross(a, u)
    return u, v


def tube(m, pts, radii, colours, sides, phase=0.0, cap0=False, cap1=None, cap1_col=None, flat=1.0,
         ref=None):
    """Tube through pts (rings perpendicular to the averaged direction), radii per ring (r or
    (ru, rv) with ru along ref's side), colours per ring; cap0 closes the first end, cap1 = apex
    point closing the last end with a cone (hands, shoe tips)."""
    pts = [np.asarray(p, float) for p in pts]
    rings = []
    u_prev = None
    for k, p in enumerate(pts):
        if k == 0:
            d = pts[1] - pts[0]
        elif k == len(pts) - 1:
            d = pts[-1] - pts[-2]
        else:
            d = (pts[k + 1] - pts[k]) / (np.linalg.norm(pts[k + 1] - pts[k]) or 1) + \
                (pts[k] - pts[k - 1]) / (np.linalg.norm(pts[k] - pts[k - 1]) or 1)
        d = d / (np.linalg.norm(d) or 1.0)
        if u_prev is None:
            if ref is not None:
                u = np.asarray(ref, float) - d * np.dot(ref, d)
                if np.linalg.norm(u) < 1e-6:
                    u, _ = frame_of(d)
            else:
                u, _ = frame_of(d)
        else:  # parallel transport: no twist along the limb
            u = u_prev - d * np.dot(u_prev, d)
            if np.linalg.norm(u) < 1e-6:
                u, _ = frame_of(d)
        u = u / np.linalg.norm(u)
        v = np.cross(d, u)
        u_prev = u
        r = radii[k]
        ru, rv = (r, r * flat) if np.isscalar(r) else r
        P, N = [], []
        for s in range(sides):
            a = phase + 2.0 * math.pi * s / sides
            ca, sa = math.cos(a), math.sin(a)
            P.append(p + u * ru * ca + v * rv * sa)
            N.append(u * ca / max(ru, 1e-4) + v * sa / max(rv, 1e-4))
        rings.append(m.add(P, N, [colours[k]] * sides))
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        for s in range(sides):
            t = (s + 1) % sides
            m.quad(a + s, a + t, b + t, b + s)
    if cap0:
        d = pts[0] - pts[1]
        d /= np.linalg.norm(d)
        c = m.add([pts[0] + d * 0.25 * (radii[0] if np.isscalar(radii[0]) else radii[0][0])], [d], [colours[0]])
        for s in range(sides):
            m.tri(c, rings[0] + s, rings[0] + (s + 1) % sides)
    if cap1 is not None:
        d = np.asarray(cap1, float) - pts[-1]
        c = m.add([cap1], [d], [cap1_col if cap1_col is not None else colours[-1]])
        # the apex normal along the axis; the ring keeps its radial normals (rounded tip)
        for s in range(sides):
            m.tri(c, rings[-1] + s, rings[-1] + (s + 1) % sides)
    return rings


def two_bone(root, target, l1, l2, hint):
    """Joint position of a two-bone chain reaching for target (elbow / knee towards hint)."""
    root, target, hint = (np.asarray(x, float) for x in (root, target, hint))
    d = target - root
    L = np.linalg.norm(d)
    L = min(max(L, abs(l1 - l2) + 1e-3), l1 + l2 - 1e-3)
    dn = d / (np.linalg.norm(d) or 1.0)
    end = root + dn * L
    cos_a = (l1 * l1 + L * L - l2 * l2) / (2 * l1 * L)
    a = math.acos(max(-1.0, min(1.0, cos_a)))
    h = hint - dn * np.dot(hint, dn)
    if np.linalg.norm(h) < 1e-6:
        h, _ = frame_of(dn)
    h /= np.linalg.norm(h)
    joint = root + dn * (l1 * math.cos(a)) + h * (l1 * math.sin(a))
    return joint, end


def shade(n, ao=1.0):
    """Baked light: sky from above, a little from the front (the side seen from the track)."""
    n = np.asarray(n, float)
    s = 0.70 + 0.20 * n[1] + 0.10 * n[2]
    return max(0.42, min(1.0, s)) * ao


# ---------------------------------------------------------------------------------------------
# Figures

LODS = {
    # head segments and latitudes (deg; the last ring closes on the neck), torso sides and rings,
    # limb sides, arm / leg detail
    0: dict(hseg=8, lats=(52, 12, -30), neck=True, face=True, tsides=8, trings=(0, 1, 2, 3), caps=2,
            asides=4, elbow=True, tip=True, lsides=4, shoe=2, lap=False),
    1: dict(hseg=6, lats=(40, -20), neck=True, face=False, tsides=6, trings=(0, 2, 3), caps=2,
            asides=4, elbow=True, tip=True, lsides=3, shoe=1, lap=False),
    2: dict(hseg=5, lats=(30, -35), neck=False, face=False, tsides=5, trings=(0, 3), caps=1,
            asides=3, elbow=True, tip=False, lsides=3, shoe=0, lap=False),
    3: dict(hseg=4, lats=(0,), neck=False, face=False, tsides=4, trings=(0, 3), caps=1,
            asides=3, elbow=False, tip=False, lsides=3, shoe=0, lap=True),
}
HEAD_SCALE = 1.06  # a touch larger than life: faces read from the track


def _mix(a, b, t):
    return np.asarray(a, float) * (1 - t) + np.asarray(b, float) * t


class Spec:
    """Everything that makes one spectator (figure-local, metres)."""

    def __init__(self, **kw):
        self.lod = 0
        self.posture = "stand"        # stand | seat
        self.height = 1.0             # scale of the 1.74 m reference body
        self.width = 1.0
        self.belly = 1.0
        self.lean = 0.0               # torso pitch (rad, + forward)
        self.twist = 0.0              # torso yaw on the hips
        self.head_yaw = 0.0
        self.head_pitch = 0.0
        self.arms = ("down", "down")  # left, right: down lap clap wave point up rail flag scarf hold
        self.hands = (None, None)     # explicit hand targets (banners), figure-local
        self.seat_y = 0.47            # seated: hip height above the feet
        self.knee_fwd = 0.46          # seated: knees ahead of the hips
        self.feet_fwd = 0.50
        self.skin = (200, 160, 130)
        self.hair = (60, 40, 30)
        self.hair_style = "short"     # short long bald
        self.shirt = (150, 40, 40)
        self.accent = None
        self.sleeves = "long"
        self.trousers = (50, 55, 80)
        self.shoes = (40, 35, 32)
        self.headwear = None          # cap hat beanie
        self.headwear_col = (200, 30, 30)
        self.neck_scarf = None        # colours (a, b)
        self.glasses = False
        self.flag = None              # colours (a, b, c): held in the raised arm
        self.overhead = None          # scarf over the head between the hands: colours (a, b)
        self.behaviour = CALM
        for k, v in kw.items():
            setattr(self, k, v)


def build_figure(sp):
    """Meshes of one figure in its local frame: origin under the hips at the level of the soles,
    x right, y up, z forward (towards the track)."""
    L = LODS[sp.lod]
    hs, ws = sp.height, sp.width
    parts = []
    seated = sp.posture == "seat"
    skin = np.asarray(sp.skin, float)
    hair = np.asarray(sp.hair, float)
    shirt = np.asarray(sp.shirt, float)
    trousers = np.asarray(sp.trousers, float)
    shoes = np.asarray(sp.shoes, float)

    # --- legs -----------------------------------------------------------------------------
    hip_y = sp.seat_y if seated else 0.93 * hs
    hip_c = np.array([0.0, hip_y, 0.0])
    legs = Mesh(BODY)
    joints = []
    for side in (-1, 1):
        hj = hip_c + np.array([side * 0.088 * ws, 0.0, 0.0])
        if seated:
            knee = hj + np.array([side * 0.03, 0.02, sp.knee_fwd * hs])
            ankle = np.array([hj[0] + side * 0.035, 0.085, sp.feet_fwd * hs])
        else:
            spread = 0.02 + 0.03 * (ws - 0.9)
            ankle = np.array([side * (0.10 + spread), 0.085, 0.03 * side * sp.twist])
            knee, _ = two_bone(hj, ankle, 0.45 * hs, 0.43 * hs, np.array([0.0, 0.0, 1.0]))
        joints.append((hj, knee, ankle))
    tc = trousers * (0.92 if seated else 1.0)
    # soles 4 mm above the floor: the shin ends inside the shoe, or at the floor without shoes
    sole = 0.004
    if L["lap"]:
        # far: both legs as one tube (hips, knees, feet)
        hj, kn, an = (np.mean([j[k] for j in joints], 0) for k in range(3))
        an = np.array([an[0], sole, an[2]])
        tube(legs, [hj + np.array([0, 0.03, 0]), kn, an], [(0.17 * ws, 0.08), (0.13, 0.055), (0.12, 0.045)],
             [tc, tc, shoes], L["lsides"], phase=math.pi / 4, ref=[1, 0, 0])
    else:
        for side, (hj, knee, ankle) in zip((-1, 1), joints):
            foot = np.array([ankle[0], 0.05 if L["shoe"] else sole, ankle[2]])
            tube(legs, [hj + np.array([0, 0.03, 0]), knee, foot], [0.085 * ws, 0.058 * ws, 0.045],
                 [tc, tc, tc if L["shoe"] else shoes], L["lsides"], phase=math.pi / L["lsides"])
            if L["shoe"]:
                # three-sided shoe with a flat sole (the lower pair of corners at half the radius)
                rh, rt = (0.05, 0.036), (0.045, 0.03)
                heel = np.array([ankle[0], sole + 0.5 * rh[1], ankle[2] - 0.04])
                toe = np.array([ankle[0] + side * 0.01, sole + 0.5 * rt[1], ankle[2] + 0.17 * hs])
                tube(legs, [heel, toe], [rh, rt], [shoes, shoes], 3, phase=math.pi / 2,
                     cap1=(toe + np.array([0, 0.0, 0.035])) if L["shoe"] > 1 else None, ref=[1, 0, 0])
    parts.append(legs)

    # --- torso: rings pelvis, waist, chest, shoulders; cap to the neck ---------------------
    lean, tw = sp.lean, sp.twist

    def body_xf(p):
        """Torso frame: pitch forward by lean about the hips, then yaw by twist."""
        p = np.asarray(p, float) - hip_c
        c, s = math.cos(lean), math.sin(lean)
        p = np.array([p[0], p[1] * c - p[2] * s, p[1] * s + p[2] * c])
        c, s = math.cos(tw), math.sin(tw)
        p = np.array([p[0] * c + p[2] * s, p[1], -p[0] * s + p[2] * c])
        return p + hip_c

    def body_dir(v):
        return body_xf(np.asarray(v, float) + hip_c) - hip_c

    torso = Mesh(BODY)
    y0 = hip_y - 0.02
    all_rings = [  # (height above y0 / hs, half width, half depth, colour)
        (0.0, 0.165, 0.105, shirt * 0.82),
        (0.15, 0.150 * sp.belly, 0.100 * sp.belly, shirt),
        (0.34, 0.174, 0.112 * (0.5 + 0.5 * sp.belly), shirt),
        (0.47, 0.194, 0.098, shirt),
    ]
    rings = [all_rings[k] for k in L["trings"]]
    nt = L["tsides"]
    accent = np.asarray(sp.accent, float) if sp.accent is not None else None
    ids = []
    for k, (dy, hw, hd, col) in enumerate(rings):
        P, N, C = [], [], []
        for s in range(nt):
            a = math.pi / nt + 2 * math.pi * s / nt
            ca, sa = math.cos(a), math.sin(a)
            loc = np.array([hw * ws * ca, (y0 + dy * hs) - hip_y, hd * ws * sa])
            n = np.array([ca / hw, 0.25 if k == len(rings) - 1 else 0.0, sa / hd])
            P.append(body_xf(hip_c + loc))
            N.append(body_dir(n))
            c = col
            if accent is not None and dy == 0.34 and sa > 0.3:
                c = accent  # chest band / logo (front)
            C.append(c)
        ids.append(torso.add(P, N, C))
    for k in range(len(ids) - 1):
        for s in range(nt):
            t = (s + 1) % nt
            torso.quad(ids[k] + s, ids[k] + t, ids[k + 1] + t, ids[k + 1] + s)
    neck_base = body_xf(hip_c + np.array([0.0, (y0 + 0.535 * hs) - hip_y, -0.005]))
    top = torso.add([neck_base], [body_dir([0, 1, 0])], [shirt])
    for s in range(nt):
        torso.tri(top, ids[-1] + s, ids[-1] + (s + 1) % nt)
    if L["caps"] > 1:
        bottom = torso.add([body_xf(hip_c + np.array([0.0, -0.07, 0.0]))], [body_dir([0, -1, 0])], [trousers * 0.8])
        for s in range(nt):
            torso.tri(bottom, ids[0] + s, ids[0] + (s + 1) % nt)
    parts.append(torso)
    if sp.neck_scarf is not None and sp.lod < 2:
        sc = Mesh(BODY)
        a, b = (np.asarray(c, float) for c in sp.neck_scarf)
        ring_c = body_xf(hip_c + np.array([0.0, (y0 + 0.50 * hs) - hip_y, 0.0]))
        P, N, C = [], [], []
        for s in range(nt):
            ang = math.pi / nt + 2 * math.pi * s / nt
            loc = np.array([0.098 * math.cos(ang), 0.0, 0.088 * math.sin(ang)])
            P.append(ring_c + body_dir(loc))
            N.append(body_dir([math.cos(ang), 0.3, math.sin(ang)]))
            C.append(a if s % 2 else b)
        r0 = sc.add(P, N, C)
        r1 = sc.add([p + body_dir([0, 0.06, 0]) for p in P], N, C)
        for s in range(nt):
            t = (s + 1) % nt
            sc.quad(r0 + s, r0 + t, r1 + t, r1 + s)
        parts.append(sc)

    # --- head: ellipsoid by latitude rings, closed on the neck ----------------------------
    head = Mesh(HEAD)
    hc = body_xf(hip_c + np.array([0.0, (y0 + 0.69 * hs) - hip_y, 0.012]))
    head.pivot = neck_base.copy()
    k = HEAD_SCALE
    ry, rx, rz = 0.112 * hs * k, 0.079 * (0.94 + 0.12 * (ws - 1.0)) * k, 0.094 * k
    hyaw, hpitch = sp.head_yaw, sp.head_pitch + lean * 0.6

    def head_xf(v):
        v = np.asarray(v, float)
        c, s = math.cos(hpitch), math.sin(hpitch)
        v = np.array([v[0], v[1] * c - v[2] * s, v[1] * s + v[2] * c])
        c, s = math.cos(hyaw + tw), math.sin(hyaw + tw)
        return np.array([v[0] * c + v[2] * s, v[1], -v[0] * s + v[2] * c])

    hw_col = np.asarray(sp.headwear_col, float) if sp.headwear else None

    def head_colour(lat, a):
        """lat (deg), a: angle around the head (0 = front)."""
        front = math.cos(a)
        c = skin.copy()
        if sp.hair_style != "bald":
            if lat >= 45 or (lat >= 8 and front < 0.35) or (lat >= -35 and front < -0.4) or \
                    (sp.hair_style == "long" and front < 0.2 and lat > -60):
                c = hair
        elif lat >= 45:
            c = skin * 0.93
        if L["face"] is False and -25 < lat < 20 and front > 0.6:
            c = skin * 0.9  # far: a hint of eye shadow
        if sp.glasses and -10 < lat < 25 and front > 0.6:
            c = np.array([28.0, 28.0, 30.0])
        if hw_col is not None:
            if sp.headwear in ("cap", "beanie") and (lat >= 40 or (lat >= 8 and front < 0.0)):
                c = hw_col
            if sp.headwear == "hat" and lat >= 28:
                c = hw_col
        return c

    seg = L["hseg"]
    top_y = ry * (1.05 if sp.headwear == "beanie" else 1.0)
    top_id = head.add([hc + head_xf([0.0, top_y, 0.0])], [head_xf([0, 1, 0])], [head_colour(90, 0.0)])
    rows = []
    for lat in L["lats"]:
        la = math.radians(lat)
        P, N, C = [], [], []
        for s in range(seg):
            a = math.pi / seg + 2 * math.pi * s / seg  # the front pair at +-pi / seg
            sx, sz = math.sin(a), math.cos(a)
            chin = 1.0 if lat > -50 else 0.86
            loc = np.array([rx * math.cos(la) * sx, ry * math.sin(la), rz * math.cos(la) * sz * chin])
            P.append(hc + head_xf(loc))
            N.append(head_xf([sx * math.cos(la) / rx, math.sin(la) / ry, sz * math.cos(la) / rz]))
            C.append(head_colour(lat, a))
        rows.append(head.add(P, N, C))
    for s in range(seg):
        head.tri(top_id, rows[0] + s, rows[0] + (s + 1) % seg)
    for r in range(len(rows) - 1):
        for s in range(seg):
            t = (s + 1) % seg
            head.quad(rows[r] + s, rows[r] + t, rows[r + 1] + t, rows[r + 1] + s)
    if L["neck"]:
        P, N, C = [], [], []
        for s in range(seg):
            a = math.pi / seg + 2 * math.pi * s / seg
            loc = np.array([0.052 * math.sin(a), 0.0, 0.05 * math.cos(a) - 0.01])
            P.append(neck_base + body_dir(loc) - body_dir([0, 0.025, 0]))
            N.append(body_dir([math.sin(a), -0.2, math.cos(a)]))
            C.append(hair if (sp.hair_style == "long" and math.cos(a) < -0.3) else skin * 0.88)
        neck = head.add(P, N, C)
        for s in range(seg):
            t = (s + 1) % seg
            head.quad(rows[-1] + s, rows[-1] + t, neck + t, neck + s)
    else:
        chin_p = neck_base + body_dir([0, -0.01, 0.0])
        cid = head.add([chin_p], [body_dir([0, -1, 0.2])], [skin * 0.85])
        for s in range(seg):
            head.tri(cid, rows[-1] + s, rows[-1] + (s + 1) % seg)
    if L["face"]:
        # eyes (dark, with the brow) and a nose: tiny pieces just off the surface, LOD 0 only
        def on_head(lat, a, out=0.003):
            la = math.radians(lat)
            loc = np.array([rx * math.cos(la) * math.sin(a), ry * math.sin(la), rz * math.cos(la) * math.cos(a)])
            n = np.array([math.sin(a) * math.cos(la) / rx, math.sin(la) / ry, math.cos(a) * math.cos(la) / rz])
            n /= np.linalg.norm(n)
            return hc + head_xf(loc + n * out), head_xf(n)

        eye = np.array([30.0, 24.0, 22.0]) if not sp.glasses else np.array([20.0, 20.0, 22.0])
        for side in (-1, 1):
            q, n = zip(*[on_head(lat, side * a) for lat, a in ((9, 0.22), (9, 0.55), (-2, 0.52), (-2, 0.25))])
            b = head.add(list(q), list(n), [eye * 1.4, eye * 1.4, eye, eye])
            head.quad(b, b + 1, b + 2, b + 3)
        tipn, nn = on_head(-12, 0.0, out=0.024)
        q = [on_head(-2, -0.12)[0], on_head(-2, 0.12)[0], on_head(-18, 0.13)[0], on_head(-18, -0.13)[0]]
        b = head.add(q + [tipn], [nn] * 5, [skin * 0.95] * 4 + [skin * 1.04])
        head.tri(b, b + 1, b + 4)
        head.tri(b + 1, b + 2, b + 4)
        head.tri(b + 3, b, b + 4)
        mouth = [on_head(-31, -0.22), on_head(-31, 0.22), on_head(-35, 0.18), on_head(-35, -0.18)]
        b = head.add([m[0] for m in mouth], [m[1] for m in mouth], [skin * np.array([0.72, 0.5, 0.48])] * 4)
        head.quad(b, b + 1, b + 2, b + 3)
    if sp.headwear in ("cap", "hat") and sp.lod < 2:
        brim_y = 0.30 * ry
        if sp.headwear == "cap":
            pts = [[-0.08, brim_y, 0.05], [0.08, brim_y, 0.05], [0.065, brim_y - 0.012, 0.16],
                   [-0.065, brim_y - 0.012, 0.16]]
        else:
            pts = [[0.155 * math.sin(2 * math.pi * j / 8), 0.40 * ry, 0.155 * math.cos(2 * math.pi * j / 8)]
                   for j in range(8)]
        P = [hc + head_xf(p) for p in pts]
        up = head_xf([0, 1, 0])
        col = hw_col * 0.9
        a = head.add(P, [up] * len(P), [col] * len(P))
        b = head.add(P, [-up] * len(P), [col * 0.7] * len(P))
        for j in range(1, len(P) - 1):
            head.tri(a, a + j, a + j + 1)
            head.tri(b, b + j, b + j + 1)
    parts.append(head)

    # --- arms -------------------------------------------------------------------------------
    sh_y = (y0 + 0.455 * hs) - hip_y
    na = L["asides"]
    for side, pose, hand_t in ((-1, sp.arms[0], sp.hands[0]), (1, sp.arms[1], sp.hands[1])):
        arm = Mesh(ARM_L if side < 0 else ARM_R)
        S = body_xf(hip_c + np.array([side * 0.178 * ws, sh_y, -0.01]))
        arm.pivot = S.copy()
        l1, l2 = 0.29 * hs, 0.255 * hs
        F, R = body_dir([0, 0, 1]), body_dir([1, 0, 0])
        hint = -F * 0.3 + R * side * 0.6 - UP * 0.4
        if hand_t is not None:
            target = np.asarray(hand_t, float)
            hint = R * side * 0.8 - UP * 0.5
        elif pose == "down":
            target = S + R * side * 0.08 + F * 0.05 - UP * 0.52 * hs
            hint = -F * 0.5 + R * side * 0.3
        elif pose == "lap":
            target = hip_c + np.array([side * 0.11, 0.10, 0.30 * hs])
            hint = R * side * 0.7 - F * 0.3 - UP * 0.4
        elif pose == "clap":
            target = body_xf(hip_c + np.array([side * 0.02, sh_y - 0.13, 0.30]))
            hint = R * side * 0.8 - UP * 0.6
        elif pose == "rail":
            target = S + F * 0.33 + R * side * 0.05 - UP * 0.22
            hint = R * side * 0.6 - UP * 0.6
        elif pose == "point":
            target = S + F * 0.48 + UP * 0.22 + R * side * 0.05
            hint = -UP + R * side * 0.3
        elif pose in ("up", "flag"):
            target = S + UP * 0.52 * hs + R * side * 0.17 + F * 0.06
            hint = R * side + F * 0.1
        elif pose == "wave":
            target = S + UP * 0.40 * hs + R * side * 0.30 + F * 0.10
            hint = R * side - UP * 0.2
        elif pose == "scarf":
            target = S + UP * 0.47 * hs + R * side * 0.20 + F * 0.08
            hint = R * side + F * 0.1
        else:
            target = S - UP * 0.5
        elbow, wrist = two_bone(S, target, l1, l2, hint)
        fore = shirt if sp.sleeves == "long" else skin
        dirh = (wrist - elbow) / (np.linalg.norm(wrist - elbow) or 1.0)
        tip = wrist + dirh * 0.068 * hs
        r0, r1, r2 = 0.055 * ws, 0.044, 0.034
        if not L["elbow"]:
            tube(arm, [S, wrist + dirh * 0.06], [r0, r2], [shirt, skin], na)
        elif sp.sleeves == "short" and sp.lod == 0:
            mid = S + (elbow - S) * 0.6
            tube(arm, [S, mid, elbow, wrist], [r0, 0.05 * ws, r1, r2], [shirt, shirt * 0.95, skin, skin], na,
                 phase=math.pi / 4, cap1=tip if L["tip"] else None, cap1_col=skin * 0.97)
        elif L["tip"]:
            tube(arm, [S, elbow, wrist], [r0, r1, r2], [shirt, fore, fore], na, phase=math.pi / 4, cap1=tip,
                 cap1_col=skin * 0.97)
        else:  # far: the forearm ends in the hand colour
            tube(arm, [S, elbow, wrist + dirh * 0.07], [r0, r1, 0.03], [shirt, fore, skin], na, phase=math.pi / 4)
        arm.armdir = (wrist - S) / (np.linalg.norm(wrist - S) or 1.0)
        arm.hand = wrist + dirh * 0.05
        if pose == "flag" and sp.flag is not None:
            _flag(arm, wrist + dirh * 0.04, R, F, side, sp.flag, sp.lod)
        parts.append(arm)
    if sp.overhead is not None:
        hands = [p.hand for p in parts if p.limb in (ARM_L, ARM_R)]
        if len(hands) == 2:
            parts.append(_band(hands[0], hands[1], sp.overhead, 0.10, sag=0.04, lod=sp.lod))
    return parts


def _flag(m, grip, R, F, side, cols, lod):
    """Flag on a short pole held in the hand (part of the arm: it waves with it)."""
    a, b, c = (np.asarray(x, float) for x in cols)
    p0 = grip - UP * 0.10
    p1 = grip + UP * 0.80
    tube(m, [p0, p1], [0.012, 0.010], [np.array([90.0, 80, 70])] * 2, 3, cap1=p1 + UP * 0.02)
    # cloth: 3 x 2 grid, from the pole outwards (to the figure's outside), two-sided
    out = R * side * 0.85 + F * 0.15
    out /= np.linalg.norm(out)
    W, H = 0.55, 0.36
    nx = 3 if lod < 2 else 2
    grid = []
    for j in range(2):
        row = []
        for i in range(nx + 1):
            u = i / nx
            row.append(p1 - UP * (0.02 + H * j) + out * W * u - UP * 0.04 * u * u)
        grid.append(row)
    n = np.cross(UP, out)
    n /= np.linalg.norm(n)
    stripes = [a, b, c]
    for sgn in (1, -1):
        ids = []
        for j in range(2):
            P = grid[j]
            C = [stripes[min(2, int(i / (nx + 0.01) * 3))] * (1.0 if sgn > 0 else 0.85) for i in range(nx + 1)]
            cl = [(i / nx, i / nx, sgn) for i in range(nx + 1)]
            ids.append(m.add(P, [n * sgn] * len(P), C, cl))
        for i in range(nx):
            m.quad(ids[0] + i, ids[0] + i + 1, ids[1] + i + 1, ids[1] + i)


def _band(h0, h1, cols, width, sag=0.05, lod=0, limb=CLOTH):
    """A two-sided band hanging between two hands (scarf over the head, banner)."""
    m = Mesh(limb)
    a, b = (np.asarray(x, float) for x in cols)
    h0, h1 = np.asarray(h0, float), np.asarray(h1, float)
    n_seg = 4 if lod < 2 else 2
    along = h1 - h0
    L = np.linalg.norm(along)
    fwd = np.cross(along / (L or 1), UP)
    if np.linalg.norm(fwd) < 1e-6:
        fwd = np.array([0.0, 0.0, 1.0])
    fwd /= np.linalg.norm(fwd)
    top, bot = [], []
    for i in range(n_seg + 1):
        u = i / n_seg
        p = h0 + along * u - UP * sag * 4 * u * (1 - u)
        top.append(p + UP * 0.01)
        bot.append(p - UP * width)
    for sgn in (1, -1):
        n = fwd * sgn
        C = [(a if (i % 2 == 0) else b) * (1.0 if sgn > 0 else 0.85) for i in range(n_seg + 1)]
        w = [math.sin(math.pi * i / n_seg) for i in range(n_seg + 1)]
        t0 = m.add(top, [n] * len(top), C, [(w[i] * 0.6, i / n_seg, sgn) for i in range(n_seg + 1)])
        t1 = m.add(bot, [n] * len(bot), [c * 0.92 for c in C], [(w[i], i / n_seg, sgn) for i in range(n_seg + 1)])
        for i in range(n_seg):
            m.quad(t0 + i, t0 + i + 1, t1 + i + 1, t1 + i)
    return m


# ---------------------------------------------------------------------------------------------
# Colours

HAIR = [((24, 21, 19), 5), ((52, 36, 26), 6), ((92, 62, 38), 4), ((182, 150, 92), 2), ((146, 144, 140), 2),
        ((120, 52, 28), 1)]
TROUSERS = [((40, 50, 86), 6), ((28, 28, 32), 4), ((88, 88, 95), 3), ((150, 132, 102), 2), ((74, 57, 43), 2),
            ((96, 116, 156), 3)]
SHOES = [((36, 32, 30), 6), ((60, 48, 38), 2), ((200, 200, 196), 1)]
TEAM = [((200, 30, 30), (240, 240, 240)), ((30, 60, 170), (240, 240, 240)), ((240, 200, 20), (30, 30, 30)),
        ((20, 120, 50), (240, 240, 240)), ((230, 120, 20), (40, 40, 60)), ((120, 20, 120), (240, 220, 40))]


def _pick(rng, table):
    tot = sum(w for _, w in table)
    x = rng.random() * tot
    for c, w in table:
        x -= w
        if x <= 0:
            return np.array(c, float)
    return np.array(table[-1][0], float)


def _hsv(rgb):
    rgb = np.asarray(rgb, float) / 255.0
    mx, mn = rgb.max(-1), rgb.min(-1)
    v = mx
    s = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    d = np.maximum(mx - mn, 1e-6)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60.0
    return h, s, v


def skin_like(rgb):
    h, s, v = _hsv(rgb)
    return (h >= 4) & (h <= 38) & (s >= 0.2) & (s <= 0.72) & (v >= 0.35) & (v <= 0.97)


def crowd_score(rgb):
    """How much an opaque texture looks like a painted crowd: skin-toned blobs between
    saturated clothes, busy at the texel scale. (skin fraction, busyness, colour variety)."""
    rgb = np.asarray(rgb, float)
    if rgb.shape[0] < 16 or rgb.shape[1] < 16:
        return 0.0, 0.0, 0.0
    sk = float(skin_like(rgb).mean())
    L = rgb.mean(-1)
    busy = float(np.mean(np.abs(np.diff(L, axis=1))) + np.mean(np.abs(np.diff(L, axis=0)))) / max(L.mean(), 1.0)
    h, s, v = _hsv(rgb)
    sat = s > 0.35
    var = float(np.std(h[sat])) if sat.sum() > 20 else 0.0
    return sk, busy, var


def is_crowd_texture(rgb):
    """Facades score alike: the stands' carpets are told apart by lying on a slope (only faces
    looking up are carpets, see _terrace_stand)."""
    sk, busy, var = crowd_score(rgb)
    return 0.06 <= sk <= 0.6 and busy >= 0.6 and var >= 20.0


class Palette:
    """Skin, hair and clothes colours of the painted crowds of a track."""

    def __init__(self):
        self.skins, self.hairs, self.shirts = [], [], []

    def add_strip(self, rgb, alpha, people):
        rgb = rgb.astype(float)
        A = alpha
        for p in people:
            a, b = p["cols"]
            c = p["centre"]
            h0, h1 = p["head"]
            t0, t1 = p["torso"]
            sl = (slice((h0 + h1) // 2, h1 + 1), slice(max(c - 2, a), min(c + 3, b)))
            face = rgb[sl][A[sl]]
            sk = face[skin_like(face)] if len(face) else face
            if len(sk):
                self.skins.append(np.median(sk, 0))
            sl = (slice(h0, h0 + 2), slice(max(c - 3, a), min(c + 4, b)))
            top = rgb[sl][A[sl]]
            if len(top):
                dark = top[np.argsort(top.sum(1))[:max(1, len(top) // 2)]]
                self.hairs.append(np.median(dark, 0))
            sl = (slice(t0, t1 + 1), slice(a, b))
            body = rgb[sl][A[sl]]
            if len(body):
                cl = body[~skin_like(body)]
                if len(cl) >= 3:
                    self.shirts.append(cl)

    def add_carpet(self, rgb):
        rgb = rgb.reshape(-1, 3).astype(float)
        sk = rgb[skin_like(rgb)]
        if len(sk) > 10 and not self.skins:
            for q in (20, 40, 60, 80):
                self.skins.append(np.percentile(sk, q, axis=0))
        dk = rgb[rgb.sum(1) < 150]
        if len(dk) > 10 and not self.hairs:
            self.hairs.append(np.median(dk, 0))

    def skin(self, rng):
        if self.skins and rng.random() < 0.85:
            c = self.skins[rng.randrange(len(self.skins))]
        else:
            c = np.array([(232, 188, 152), (205, 160, 120), (170, 120, 85), (120, 80, 55), (85, 58, 42)][rng.randrange(5)],
                         float)
        return np.clip(c * rng.uniform(0.92, 1.06), 0, 255)

    def hair(self, rng):
        if self.hairs and rng.random() < 0.5:
            return np.clip(self.hairs[rng.randrange(len(self.hairs))] * rng.uniform(0.8, 1.1), 0, 255)
        return _pick(rng, HAIR)


def clothes_near(rgb, u, v, rng, reach=3):
    """A clothes colour of the painted crowd around texel (u, v): not skin, not near-black."""
    h, w = rgb.shape[:2]
    ys = np.arange(v - reach, v + reach + 1) % h
    xs = np.arange(u - reach, u + reach + 1) % w
    block = rgb[np.ix_(ys, xs)].reshape(-1, 3).astype(float)
    ok = ~skin_like(block) & (block.sum(1) > 90)
    cand = block[ok] if ok.any() else block
    c = cand[rng.randrange(len(cand))]
    # the painting is darker than lit cloth: lift it a little
    return np.clip(c * rng.uniform(1.0, 1.15), 0, 255)


# ---------------------------------------------------------------------------------------------
# Spectators: specs from a random stream

POSES_STAND = [("rail", 22), ("down", 22), ("clap", 13), ("up", 9), ("wave", 9), ("point", 6), ("flag", 5),
               ("scarf", 5)]
POSES_SEAT = [("lap", 40), ("clap", 16), ("down", 10), ("up", 8), ("wave", 7), ("point", 5), ("flag", 5),
              ("scarf", 5)]
BEHAVIOUR = {"rail": CALM, "down": CALM, "clap": CLAP, "up": CALM, "wave": WAVE, "point": CALM, "flag": FLAG,
             "scarf": HOLD, "lap": STILL, "banner": HOLD}


def make_spec(rng, palette, shirt, posture, lod, cold=False, allow=None):
    table = [(n, w) for n, w in (POSES_SEAT if posture == "seat" else POSES_STAND) if allow is None or n in allow]
    x = rng.random() * sum(w for _, w in table)
    pose = table[-1][0]
    for name, w in table:
        x -= w
        if x <= 0:
            pose = name
            break
    side = rng.choice((0, 1))
    arms = {"rail": ("rail", "rail"), "down": ("down", "down"), "clap": ("clap", "clap"), "up": ("up", "up"),
            "lap": ("lap", "lap"), "scarf": ("scarf", "scarf")}.get(pose)
    if pose in ("wave", "point", "flag"):
        other = "lap" if posture == "seat" else ("down" if rng.random() < 0.6 else "rail")
        arms = (pose, other) if side == 0 else (other, pose)
    team = TEAM[rng.randrange(len(TEAM))]
    sp = Spec(lod=lod, posture=posture)
    sp.height = rng.uniform(0.92, 1.07)
    sp.width = rng.uniform(0.90, 1.16)
    sp.belly = rng.choice((0.95, 1.05, 1.15, 1.25)) if rng.random() < 0.5 else 1.0
    sp.lean = rng.uniform(-0.04, 0.10) + (0.16 if pose == "rail" else 0.0)
    sp.twist = rng.uniform(-0.15, 0.15)
    sp.head_yaw = rng.uniform(-0.35, 0.35)
    sp.head_pitch = rng.uniform(-0.12, 0.08)
    sp.arms = arms
    sp.skin = palette.skin(rng)
    sp.hair = palette.hair(rng)
    sp.hair_style = "long" if rng.random() < 0.3 else ("bald" if rng.random() < 0.08 else "short")
    sp.shirt = np.asarray(shirt, float)
    if rng.random() < 0.25:
        sp.accent = np.array(team[1], float) if rng.random() < 0.5 else np.clip(sp.shirt * 0.6 + 90, 0, 255)
    sp.sleeves = "long" if (cold or rng.random() < 0.55) else "short"
    sp.trousers = _pick(rng, TROUSERS)
    sp.shoes = _pick(rng, SHOES)
    if rng.random() < (0.22 if not cold else 0.40):
        sp.headwear = rng.choice(("cap", "cap", "hat", "beanie") if not cold else ("beanie", "beanie", "cap", "hat"))
        sp.headwear_col = np.array(team[0], float) if rng.random() < 0.5 else np.clip(sp.shirt * 0.8 + 30, 0, 255)
        if sp.headwear == "hat" and rng.random() < 0.6:
            sp.headwear_col = np.array((196, 170, 108), float)
    if rng.random() < (0.08 if not cold else 0.35):
        sp.neck_scarf = (np.array(team[0], float), np.array(team[1], float))
    sp.glasses = rng.random() < 0.07
    if pose == "flag":
        sp.flag = tuple(np.array(c, float) for c in (team[0], team[1], team[0]))
    if pose == "scarf":
        sp.overhead = (np.array(team[0], float), np.array(team[1], float))
    sp.pose = pose
    sp.team = team
    sp.behaviour = BEHAVIOUR.get(pose, CALM)
    return sp


# ---------------------------------------------------------------------------------------------
# Placing and encoding figures (world metres)

def yaw_frame(yaw):
    return np.array([math.sin(yaw), 0.0, math.cos(yaw)]), np.array([math.cos(yaw), 0.0, -math.sin(yaw)])


def quant_yaw(yaw):
    yq = int(round(yaw / (2 * math.pi) * 128)) % 128
    return yq, yq * 2 * math.pi / 128


class Emitter:
    """Collects encoded vertices / triangles in the exporter's vertex format."""

    def __init__(self, out_v, out_i):
        self.v, self.i = out_v, out_i
        self.figures = 0
        self.tris = 0
        self.flat_tris = 0
        self.bad = 0
        self.records = []  # (first vertex, vertex count, first index, index count, kind)

    def figure(self, parts, O, yaw, B, seed, behaviour, standing, extra=()):
        """parts: figure-local meshes placed at O (world) turned by yaw (quantised); B: the anchor
        (world, on the grid, below every vertex). extra: meshes in world space (banners) that
        share the anchor."""
        yq, yaw = quant_yaw(yaw)
        F, R = yaw_frame(yaw)
        first, first_i = len(self.v), len(self.i)
        for m, world in [(m, False) for m in parts] + [(m, True) for m in extra]:
            if not m.P:
                continue
            P, N, C, T, CL = m.arrays()
            if world:
                Pw, Nw = P, N
                Nl = np.stack([N @ R, N[:, 1], N @ F], 1)
            else:
                Pw = O + np.outer(P[:, 0], R) + np.outer(P[:, 1], UP) + np.outer(P[:, 2], F)
                Nw = np.outer(N[:, 0], R) + np.outer(N[:, 1], UP) + np.outer(N[:, 2], F)
                Nl = N
            Pw = snap(Pw)
            Nw = Nw / np.linalg.norm(Nw, axis=1, keepdims=True)
            a_bits, ok_a = encode_offsets(np.stack([B[0] - Pw[:, 0], Pw[:, 1] - B[1], B[2] - Pw[:, 2]], 1), False)
            if m.pivot is not None and m.limb in (ARM_L, ARM_R, HEAD):
                S = m.pivot if world else O + R * m.pivot[0] + UP * m.pivot[1] + F * m.pivot[2]
                p_bits, ok_p = encode_offsets(snap(S) - Pw, True)
            else:
                p_bits = np.full(len(Pw), 1024 | (512 << 11) | (1024 << 21), np.uint32)
                ok_p = np.ones(len(Pw), bool)
            self.bad += int((~ok_a).sum() + (~ok_p).sum())
            d = UP
            if m.armdir is not None:
                d = m.armdir if world else R * m.armdir[0] + UP * m.armdir[1] + F * m.armdir[2]
            od = oct_encode(d)
            ux = float(m.limb | (behaviour << 3) | (int(standing) << 6) | (yq << 7) | ((seed & 1023) << 14))
            base = len(self.v)
            for k in range(len(Pw)):
                c = np.clip(C[k] * shade(Nl[k]), 0, 255).astype(int)
                rgba = int(c[0]) | (int(c[1]) << 8) | (int(c[2]) << 16) | (255 << 24)
                cw, cp, cs = CL[k]
                uy = float(od | (int(round(cw * 31)) << 12) | ((int(round(cp * 31)) & 31) << 17) |
                           ((1 if cs < 0 else 0) << 22))
                self.v.append(((float(Pw[k, 0]), float(Pw[k, 1]), float(Pw[k, 2])),
                               (float(Nw[k, 0]), float(Nw[k, 1]), float(Nw[k, 2])),
                               (ux, uy), rgba, P_CROWD, int(a_bits[k]), int(p_bits[k])))
            for a, b, c in T:
                self.i += [base + int(a), base + int(b), base + int(c)]
            self.tris += len(T)
        self.records.append((first, len(self.v) - first, first_i, len(self.i) - first_i, "figure"))
        self.figures += 1

    def flat(self, polys, rgb):
        """Static flat-coloured polygons (terraces, benches): pattern 0, light baked."""
        first, first_i = len(self.v), len(self.i)
        for pts, n in polys:
            pts = [tuple(map(float, p)) for p in pts]
            n = np.asarray(n, float)
            n = n / (np.linalg.norm(n) or 1.0)
            c = np.clip(np.asarray(rgb, float) * shade_world(n), 0, 255).astype(int)
            rgba = int(c[0]) | (int(c[1]) << 8) | (int(c[2]) << 16) | (255 << 24)
            g = np.cross(np.subtract(pts[1], pts[0]), np.subtract(pts[2], pts[0]))
            if np.dot(g, n) < 0:
                pts = pts[::-1]
            base = len(self.v)
            nn = tuple(float(x) for x in n)
            for p in pts:
                self.v.append((p, nn, (0.0, 0.0), rgba, 0, 0, 0))
            for t in range(1, len(pts) - 1):
                self.i += [base, base + t, base + t + 1]
            self.flat_tris += len(pts) - 2
        self.records.append((first, len(self.v) - first, first_i, len(self.i) - first_i, "flat"))


def shade_world(n):
    return max(0.5, min(1.0, 0.72 + 0.22 * n[1]))


def anchor_below(parts, O, yaw):
    _, yaw = quant_yaw(yaw)
    lo = min(min(p[1] for p in m.P) for m in parts if m.P)
    B = snap(np.array([O[0], O[1] + lo - 0.012, O[2]]))
    return B


def place(em, sp, O, yaw, seed, B=None, extra=(), parts=None):
    """Builds sp at O (world, feet level under the hips) facing yaw. Returns the parts."""
    parts = parts or build_figure(sp)
    if B is None:
        B = anchor_below(parts, O, yaw)
    em.figure(parts, np.asarray(O, float), yaw, B, seed, sp.behaviour, sp.posture != "seat", extra)
    return parts


# ---------------------------------------------------------------------------------------------
# Animation: the vertex shader's maths (Scene.hlsl CrowdPose), vectorised, for CPU previews and
# checks. Keep the two in step.

def crowd_rand(seed, k):
    """CrowdRand(seed, k) in [0, 1): integer hash of seed * 16 + k."""
    M = 0xFFFFFFFF
    x = (np.asarray(seed, np.uint64) * 16 + k) & M
    x ^= x >> 16
    x = (x * 0x7feb352d) & M
    x ^= x >> 15
    x = (x * 0x846ca68b) & M
    x ^= x >> 16
    return (x >> 8).astype(np.float64) / 16777216.0


def _smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _rot(v, axis, ang):
    """Rodrigues rotation of rows v about unit rows axis by ang (all vectorised)."""
    c, s = np.cos(ang)[:, None], np.sin(ang)[:, None]
    return v * c + np.cross(axis, v) * s + axis * np.sum(axis * v, 1, keepdims=True) * (1.0 - c)


def decode(pos, uv, tb, ts):
    pos = np.asarray(pos, np.float64)
    a = np.floor(np.asarray(uv[:, 0], np.float64) + 0.5).astype(np.int64)
    b = np.floor(np.asarray(uv[:, 1], np.float64) + 0.5).astype(np.int64)
    off = decode_offsets(tb, False)
    B = np.stack([pos[:, 0] + off[:, 0], pos[:, 1] - off[:, 1], pos[:, 2] + off[:, 2]], 1)
    S = pos + decode_offsets(ts, True)
    yaw = ((a >> 7) & 127) * (2.0 * math.pi / 128.0)
    return {
        "B": B, "S": S, "limb": a & 7, "beh": (a >> 3) & 7, "standing": (a >> 6) & 1, "seed": a >> 14,
        "F": np.stack([np.sin(yaw), np.zeros_like(yaw), np.cos(yaw)], 1),
        "R": np.stack([np.cos(yaw), np.zeros_like(yaw), -np.sin(yaw)], 1),
        "arm": oct_decode(b & 4095), "cw": ((b >> 12) & 31) / 31.0, "cp": ((b >> 17) & 31) / 31.0,
        "cs": np.where((b >> 22) & 1, -1.0, 1.0),
    }


def cheer(B, seed, cars):
    """Cheer level 0..1 and the look direction (world) of anchors B from car positions."""
    n = len(B)
    c = np.zeros(n)
    look = np.zeros((n, 3))
    reach = 55.0 + 45.0 * crowd_rand(seed, 1)
    for q in cars:
        v = np.asarray(q, float)[None, :] - B
        d = np.linalg.norm(v, axis=1)
        ck = _smoothstep(reach, 8.0, d)
        c = np.maximum(c, ck)
        look += v / np.maximum(d, 1.0)[:, None] * (ck * ck)[:, None]
    return c * (0.7 + 0.3 * crowd_rand(seed, 2)), look


def pose(pos, nrm, uv, tb, ts, t, cars, D=None):
    """Animated positions (model = world space for the track part) at time t with the cars at
    the given positions. The shader's CrowdPose for every vertex."""
    D = D or decode(pos, uv, tb, ts)
    pos = np.asarray(pos, np.float64)
    nrm = np.asarray(nrm, np.float64)
    n = len(pos)
    seed = D["seed"]
    r = [crowd_rand(seed, k) for k in range(16)]
    c, look = cheer(D["B"], seed, cars)
    two_pi = 2.0 * math.pi
    F, R = D["F"], D["R"]
    up = np.tile(UP, (n, 1))
    p = pos.copy()
    # cloth: along the cloth's own normal (both sides together)
    wav = np.sin(two_pi * (1.1 + 0.6 * r[3] + 1.2 * c) * t + D["cp"] * two_pi * 1.5 + two_pi * r[4])
    p += nrm * (D["cs"] * D["cw"] * (0.05 + 0.06 * c) * wav)[:, None]
    limb, beh = D["limb"], D["beh"]
    arm = (limb == ARM_L) | (limb == ARM_R)
    if arm.any():
        side = np.where(limb == ARM_L, -1.0, 1.0)
        A = D["arm"]
        raised = A[:, 1] > 0.55
        period = 13.0 + 15.0 * r[5]
        cyc = t / period + r[6]
        f = cyc - np.floor(cyc)
        idle = np.where(f < 0.14, np.sin(np.minimum(f / 0.14, 1.0) * math.pi) ** 2, 0.0)
        idle_limb = np.where(((np.floor(cyc).astype(np.int64) + seed) & 1) == 1, ARM_L, ARM_R)
        idle = np.where(limb == idle_limb, idle, 0.0)
        up_w = np.clip(c * 1.5 - 0.25 * r[7], 0.0, 1.0) * np.where(r[8] < 0.8, 1.0, 0.4)
        pump = 1.0 - 0.16 * c * (0.5 + 0.5 * np.sin(two_pi * (1.8 + 0.6 * r[9]) * t + two_pi * r[10]))
        w = np.zeros(n)
        clap = np.zeros(n)
        wave = np.zeros(n)
        m = beh == CALM
        w = np.where(m, np.maximum(idle, up_w) * pump, w)
        wave = np.where(m & raised, 0.18 * c * np.sin(two_pi * 1.6 * t + two_pi * r[10]), wave)
        w = np.where(beh == STILL, up_w * 0.75 * pump, w)
        m = beh == CLAP
        burst = t / (7.0 + 5.0 * r[5]) + r[6]
        burst = burst - np.floor(burst)
        gate = _smoothstep(0.0, 0.04, burst) * _smoothstep(0.38, 0.32, burst)
        amp = np.maximum(gate, np.clip(2.0 * c, 0.0, 1.0))
        clap = np.where(m, 0.24 * amp * (0.5 + 0.5 * np.sin(two_pi * (2.2 + 0.6 * r[9]) * t + two_pi * r[10])), clap)
        w = np.where(m, up_w * 0.85, w)
        m = beh == WAVE
        wave = np.where(m & raised, (0.32 + 0.25 * c) * np.sin(two_pi * (1.1 + 0.4 * r[9] + 0.9 * c) * t + two_pi * r[10]),
                        wave)
        w = np.where(m & ~raised, up_w, w)
        m = beh == FLAG
        wave = np.where(m & raised, (0.45 + 0.2 * c) * np.sin(two_pi * (0.55 + 0.25 * r[9] + 0.5 * c) * t + two_pi * r[10]),
                        wave)
        w = np.where(m & ~raised, up_w * 0.6, w)
        w = np.where(arm, w, 0.0)
        clap = np.where(arm, clap, 0.0)
        wave = np.where(arm, wave, 0.0)
        v = p - D["S"]
        v = _rot(v, up, side * clap)
        tgt = up + R * (side * (0.25 + 0.35 * r[11]))[:, None] + F * 0.15
        tgt /= np.linalg.norm(tgt, axis=1, keepdims=True)
        ax = np.cross(A, tgt)
        s = np.linalg.norm(ax, axis=1)
        ok = s > 1e-4
        ax = np.where(ok[:, None], ax / np.maximum(s, 1e-4)[:, None], up)
        ang = np.where(ok, w * np.arctan2(s, np.sum(A * tgt, 1)), 0.0)
        v = _rot(v, ax, ang)
        v = _rot(v, F, wave)
        p = np.where(arm[:, None], D["S"] + v, p)
    head = limb == HEAD
    if head.any():
        tgt = np.clip(np.arctan2(np.sum(look * R, 1), np.sum(look * F, 1)), -1.1, 1.1)
        idle = 0.3 * np.sin(two_pi * t / (9.0 + 6.0 * r[12]) + two_pi * r[13])
        psi = idle + (tgt - idle) * np.clip(1.6 * c, 0.0, 1.0)
        nod = 0.10 * c * np.sin(two_pi * 2.0 * t + two_pi * r[14])
        v = p - D["S"]
        v = _rot(v, R, nod)
        v = _rot(v, up, psi)
        p = np.where(head[:, None], D["S"] + v, p)
    # whole body (or group): sway about the feet / seat, bounce
    standing = D["standing"] == 1
    piv = D["B"] + up * np.where(standing, 0.05, 0.45)[:, None]
    al = (0.022 + 0.035 * c) * np.sin(two_pi * t / (3.2 + 2.5 * r[15]) + two_pi * r[0])
    be = (0.014 + 0.03 * c) * np.sin(two_pi * t / (4.1 + 2.5 * r[3]) + two_pi * r[7]) + 0.04 * c
    v = p - piv
    v = _rot(v, R, be)
    v = _rot(v, F, al)
    p = piv + v
    jump = np.where(standing, 0.05 + 0.07 * r[11], 0.025)
    p[:, 1] += c * jump * np.abs(np.sin(math.pi * (1.6 + 0.5 * r[12]) * t + two_pi * r[13])) ** 1.5
    return p


def mirror_x(v):
    """Animation data of pattern-9 vertices after the track was mirrored about x = 0 (positions
    and normals already negated in x, tools/track_variants.py): offsets, yaw and arm direction
    mirrored, left and right arms swapped. v: structured vertex array (tools/scrm_io.py)."""
    sel = (v["pattern"] & 0xFF) == P_CROWD
    if not sel.any():
        return 0
    tb = v["tex_base"][sel].astype(np.int64)
    ts = v["tex_size"][sel].astype(np.int64)
    v["tex_base"][sel] = (tb & ~2047) | ((2048 - (tb & 2047)) & 2047)
    v["tex_size"][sel] = (ts & ~2047) | ((2048 - (ts & 2047)) & 2047)
    uv = v["uv"][sel].astype(np.float64)
    a = np.floor(uv[:, 0] + 0.5).astype(np.int64)
    b = np.floor(uv[:, 1] + 0.5).astype(np.int64)
    limb = a & 7
    limb = np.where(limb == ARM_L, ARM_R, np.where(limb == ARM_R, ARM_L, limb))
    yq = (a >> 7) & 127
    yq = (128 - yq) % 128  # x -> -x: yaw -> -yaw
    a = (a & ~(7 | (127 << 7))) | limb | (yq << 7)
    d = oct_decode(b & 4095)
    d[:, 0] *= -1.0
    b = (b & ~4095) | np.array([oct_encode(q) for q in d], np.int64)
    v["uv"][sel] = np.stack([a, b], 1).astype(np.float32)
    return int(sel.sum())


# ---------------------------------------------------------------------------------------------
# Stands (object space, metres), placed per instance by the hook

UNITS = 256.0
LOD_DIST = (13.0, 21.0, 31.0)          # racing-line distance (m) up to LOD 0, 1, 2; LOD 3 beyond
STRIP_SPACING = 1.05                   # per row; two rows, staggered: ~1.9 people per metre seen
TERRACE_PITCH = 1.9                    # row pitch along the slope (m)
SEAT = 0.66                            # seat spacing (m); nearer rows are thinned (cost)
_tex_cache = {}


def _texture(mats, mat):
    """(rgb (h, w, 3) uint8, alpha (h, w) bool) of a material."""
    key = (id(mats), mat)
    if key in _tex_cache and _tex_cache[key][0] is mats:
        return _tex_cache[key][1]
    pattern, colour, base, size = mat
    w, h = (size & 0xFFFF) + 1, (size >> 16) + 1
    raw = np.frombuffer(mats.mlb, np.uint8)
    idx = np.zeros((h, w), np.uint8)
    for v in range(h):
        row = raw[base + v * 256: base + v * 256 + w]
        idx[v, :len(row)] = row
    pal = np.array(mats.pal, np.uint8).reshape(-1, 3)
    res = (pal[idx], (idx != 0) if (pattern & 0xFF) == 6 else np.ones_like(idx, bool))
    _tex_cache[key] = (mats, res)
    return res


class FaceM:
    """A face in object space, metres: points, uvs, material, visible-side normal."""

    def __init__(self, b, f, mats):
        bp = np.array(b.position, float)
        self.P = np.array([np.array(b.vertices[i], float) + bp for i in f.indices]) / UNITS
        self.uv = np.array([b.uvs[i][:2] if b.uvs else (0, 0) for i in f.indices], float)
        self.mat = mats.lookup(f.material, f.colour)
        self.pattern = self.mat[0] & 0xFF
        g = np.cross(self.P[1] - self.P[0], self.P[2] - self.P[0])
        for k in range(2, len(self.P) - 1):
            g = g + np.cross(self.P[k] - self.P[0], self.P[k + 1] - self.P[0])
        self.area = np.linalg.norm(g) / 2
        self.n = g / (np.linalg.norm(g) or 1.0)

    def height_at(self, x, z):
        """Height of the face over (x, z) if it covers it (vertical projection), else None."""
        P = self.P
        for t in range(1, len(P) - 1):
            a, b, c = P[0], P[t], P[t + 1]
            det = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
            if abs(det) < 1e-9:
                continue
            l0 = ((b[2] - c[2]) * (x - c[0]) + (c[0] - b[0]) * (z - c[2])) / det
            l1 = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (z - c[2])) / det
            l2 = 1 - l0 - l1
            if min(l0, l1, l2) >= -1e-4:
                return l0 * a[1] + l1 * b[1] + l2 * c[1], (l0, l1, l2, t)
        return None

    def uv_at(self, x, z):
        r = self.height_at(x, z)
        if r is None:
            return None
        _, (l0, l1, l2, t) = r
        return self.uv[0] * l0 + self.uv[t] * l1 + self.uv[t + 1] * l2


def _surface(faces, x, z, below=None):
    """Highest face over (x, z) (below a given height if set): (height, face) or (None, None)."""
    best, bf = None, None
    for f in faces:
        r = f.height_at(x, z)
        if r is None:
            continue
        y = r[0]
        if below is not None and y > below:
            continue
        if best is None or y > best:
            best, bf = y, f
    return best, bf


class Stand:
    """One stand object: kind 'strip' or 'terrace', rows of seats in object space (metres)."""

    def __init__(self, kind):
        self.kind = kind
        self.seats = []     # dicts: pos (object), fwd (object, horizontal), row, posture, colour key
        self.flat = []      # (polygon points (object), normal (object), colour key)
        self.texture = None
        self.people = None  # painted people of a strip (props3d._people)


def _strip_stand(blocks, mats):
    import props3d
    faces = [FaceM(b, f, mats) for b in blocks for f in b.faces]
    alpha = [f for f in faces if f.pattern == 6 and abs(f.n[1]) < 0.2]
    floor = [f for f in faces if f.pattern != 6 and f.n[1] > 0.5]
    if not alpha or not floor:
        return None
    rgb, A = _texture(mats, alpha[0].mat)
    tex = props3d.Tex.get(mats, alpha[0].mat)
    people = props3d._people(tex)
    if not people:
        return None
    st = Stand("strip")
    st.texture = (rgb, A)
    st.people = people
    st.uvfaces = alpha
    # main facing: area-weighted horizontal normal of the painted faces
    fwd = sum(f.n * f.area for f in alpha)
    fwd[1] = 0
    fwd /= np.linalg.norm(fwd)
    side = np.array([fwd[2], 0.0, -fwd[0]])
    P = np.concatenate([f.P for f in alpha])
    s_lo, s_hi = (P @ side).min(), (P @ side).max()
    plane = float(np.mean(P @ fwd))
    fl = np.concatenate([f.P for f in floor])
    front = float((fl @ fwd).max())  # the floor's edge towards the track (the wall)
    depth_front = min(plane + 0.85, front - 0.45)
    rows = [(depth_front, 0.0), (plane - 0.25, 0.5)]
    for r, (d, stagger) in enumerate(rows):
        s = s_lo + 0.4 + stagger * STRIP_SPACING
        while s < s_hi - 0.35:
            p = side * s + fwd * d
            y, _ = _surface(floor, p[0], p[2])
            if y is not None:
                # colour from the painted person at this place of the strip
                q = side * s + fwd * plane
                st.seats.append({"pos": np.array([p[0], y, p[2]]), "fwd": fwd, "row": r, "posture": "stand",
                                 "paint": q, "s": s})
            s += STRIP_SPACING
    st.fwd, st.side = fwd, side
    return st


def _terrace_stand(blocks, mats, crowd_mats):
    faces = [FaceM(b, f, mats) for b in blocks for f in b.faces]
    carpet = [f for f in faces if f.mat in crowd_mats and f.n[1] > 0.5]
    if not carpet:
        return None
    st = Stand("terrace")
    st.texture = _texture(mats, carpet[0].mat)
    st.carpet = carpet
    fwd = sum(f.n * f.area for f in carpet)
    fwd[1] = 0
    if np.linalg.norm(fwd) < 1e-3:
        return None
    fwd /= np.linalg.norm(fwd)
    side = np.array([fwd[2], 0.0, -fwd[0]])
    P = np.concatenate([f.P for f in carpet])
    d_all = -(P @ fwd)  # depth: grows uphill, away from the track
    s_all = P @ side
    d_lo, d_hi = d_all.min(), d_all.max()
    s_lo, s_hi = s_all.min(), s_all.max()

    def h(s, d):
        p = side * s - fwd * d
        y, _ = _surface(carpet, p[0], p[2])
        return y

    rows = []
    d = d_lo + 0.05
    while True:
        y0 = h((s_lo + s_hi) / 2, d + 0.02)
        y1 = h((s_lo + s_hi) / 2, min(d + 1.0, d_hi - 0.02))
        if y0 is None or y1 is None:
            break
        slope = math.atan2(y1 - y0, min(1.0, d_hi - 0.02 - d))
        pitch = TERRACE_PITCH * math.cos(slope)
        pitch = max(pitch, 1.15)
        if d + pitch > d_hi - 0.05:
            break
        rows.append((d, pitch))
        d += pitch
    st.rows = []
    for k, (d, pitch) in enumerate(rows):
        # the tread sits at the slope's height at the back of the row: above the slope everywhere
        segs, cur = [], None
        s = s_lo + 0.05
        while s <= s_hi - 0.05 + 1e-6:
            ok = h(s, d + 0.02) is not None and h(s, d + pitch - 0.02) is not None
            if ok and cur is None:
                cur = [s, s]
            elif ok:
                cur[1] = s
            elif cur is not None:
                segs.append(cur)
                cur = None
            s += 0.25
        if cur is not None:
            segs.append(cur)
        for sa, sb in segs:
            sm = (sa + sb) / 2
            yb = h(sm, d + pitch - 0.02)
            yf = h(sm, d + 0.02)
            st.rows.append((k, d, pitch, sa, sb, yf, yb))
    st.fwd, st.side = fwd, side
    st.nrows = len(rows)

    def at(s, d, y):
        return side * s - fwd * d + UP * y

    for k, d, pitch, sa, sb, yf, yb in st.rows:
        y = yb
        # tread, riser, ends (concrete) and the bench (seats)
        st.flat.append(([at(sa, d, y), at(sb, d, y), at(sb, d + pitch, y), at(sa, d + pitch, y)], UP, "tread"))
        if y - yf > 0.02:
            st.flat.append(([at(sa, d, yf), at(sb, d, yf), at(sb, d, y), at(sa, d, y)], fwd, "riser"))
            for s_end, sgn in ((sa, -1), (sb, 1)):
                st.flat.append(([at(s_end, d, yf), at(s_end, d, y), at(s_end, d + pitch, y)], side * sgn, "riser"))
        b0, b1, bh = d + pitch - 0.52, d + pitch - 0.12, 0.42
        st.flat.append(([at(sa, b0, y + bh), at(sb, b0, y + bh), at(sb, b1, y + bh), at(sa, b1, y + bh)], UP, "bench"))
        st.flat.append(([at(sa, b0, y), at(sb, b0, y), at(sb, b0, y + bh), at(sa, b0, y + bh)], fwd, "bench_front"))
        # seats along the bench
        s = sa + 0.35
        while s < sb - 0.3:
            st.seats.append({"pos": at(s, d + pitch - 0.30, y), "fwd": fwd, "row": k, "posture": "seat",
                             "tread": d + 0.05, "s": s, "d": d, "pitch": pitch, "y": y})
            s += SEAT
    return st


def _stand_of(blocks, mats, is_strip, cache, crowd_mats):
    key = id(blocks)
    if key in cache and cache[key][0] is blocks:
        return cache[key][1]
    st = None
    if is_strip:
        st = _strip_stand(blocks, mats)
    elif crowd_mats:
        st = _terrace_stand(blocks, mats, crowd_mats)
    cache[key] = (blocks, st)
    return st


def carries_crowd(blocks, mats, strip=None):
    """True when add_crowds puts spectators on the object: a strip of painted people (strip(blocks,
    mats), props3d.crowd_strip) or a terrace of faces looking up with a painted crowd texture."""
    if strip and strip(blocks, mats):
        return _strip_stand(blocks, mats) is not None
    cm = crowd_materials(blocks, mats)
    return bool(cm) and _terrace_stand(blocks, mats, cm) is not None


def crowd_materials(blocks, mats):
    """Opaque crowd-textured materials of an object (carpets)."""
    out = set()
    for b in blocks:
        for f in b.faces:
            m = mats.lookup(f.material, f.colour)
            if (m[0] & 0xFF) != 5 or m in out:
                continue
            key = ("crowd", id(mats), m)
            if key not in _tex_cache:
                rgb, _ = _texture(mats, m)
                _tex_cache[key] = (mats, is_crowd_texture(rgb))
            if _tex_cache[key][1]:
                out.add(m)
    return out


def racing_lines(spl_path):
    """Racing-line points (n, 2) x, z in metres from MAPnOPP.SPL, or None."""
    import os
    if not spl_path or not os.path.exists(spl_path):
        return None
    import scrspl
    pts = []
    for s in scrspl.parse(open(spl_path, "rb").read()):
        if len(s.points) < 3:
            continue
        for p in scrspl.sample(s, steps=64):
            pts.append((p[0] / UNITS, p[2] / UNITS))
    return np.array(pts, float) if pts else None


def _line_distance(line, xz):
    if line is None:
        return np.full(len(xz), 30.0)
    out = np.empty(len(xz))
    for k in range(0, len(xz), 256):
        d = xz[k:k + 256, None, :] - line[None, :, :]
        out[k:k + 256] = np.sqrt((d * d).sum(-1)).min(1)
    return out


# ---------------------------------------------------------------------------------------------
# The exporter hook

COLOURS = {"tread": (92, 90, 86), "riser": (70, 68, 66), "bench": (56, 66, 108), "bench_front": (44, 52, 88),
           "carpet": (52, 50, 48)}


def add_crowds(objects, inst, mats, out_v, out_i, spl_path=None, strip=None, cold=False, log=None):
    """Exporter hook (tools/export_track.py): spectators on every stand, appended to the vertex /
    index lists (exporter format, metres). A stand is found by its shape and texels, on every
    placed object: a strip of painted people (strip(blocks, mats) true: props3d.crowd_strip; the
    props3d build keeps its floor only), or a terrace: faces looking up whose opaque texture is a
    painted crowd (crowd_materials, _terrace_stand), which gets concrete treads, risers and
    benches over that carpet, whose emitted faces are turned into the dark stand colour.
    Returns a stats dict."""
    import scrtrack
    line = racing_lines(spl_path)
    em = Emitter(out_v, out_i)
    cache, cmats_cache = {}, {}
    pal = Palette()
    stands = []
    for n_inst, i in enumerate(inst):
        if i.obj >= len(objects) or not objects[i.obj].lods[0]:
            continue
        blocks = objects[i.obj].lods[0]
        if i.obj not in cmats_cache:
            is_strip = bool(strip and strip(blocks, mats))
            cmats_cache[i.obj] = (is_strip, crowd_materials(blocks, mats) if not is_strip else set())
        is_strip, cmats = cmats_cache[i.obj]
        st = _stand_of(blocks, mats, is_strip, cache, cmats)
        if st is not None:
            stands.append((n_inst, i, st))
    # palette: the strips' painted people first (skin, hair), then the carpets
    for _, _, st in stands:
        if st.kind == "strip" and not getattr(st, "_pal", False):
            pal.add_strip(st.texture[0], st.texture[1], st.people)
            st._pal = True
    for _, _, st in stands:
        if st.kind == "terrace":
            pal.add_carpet(st.texture[0])
    stats = {"strips": 0, "terraces": 0, "figures": 0, "by_lod": [0, 0, 0, 0], "flat_tris": 0}
    carpet_mats = set()
    for n_inst, i, st in stands:
        rng = random.Random(n_inst * 7919 + 17)

        def xf(p, i=i):
            q = scrtrack.transform((p[0] * UNITS, p[1] * UNITS, p[2] * UNITS), i)
            return np.array(q) / UNITS

        def xv(v, i=i):
            return xf(v) - xf((0.0, 0.0, 0.0))

        fwd_w = xv(st.fwd)
        yaw0 = math.atan2(fwd_w[0], fwd_w[2])
        seats = st.seats
        W = np.array([xf(s["pos"]) for s in seats]) if seats else np.zeros((0, 3))
        dist = _line_distance(line, W[:, [0, 2]]) if len(W) else np.zeros(0)
        if st.kind == "strip":
            stats["strips"] += 1
        else:
            stats["terraces"] += 1
            carpet_mats |= {f.mat for f in st.carpet}
            for pts, n, key in st.flat:
                em.flat([(([xf(p) for p in pts]), xv(n))], COLOURS[key])
        rows = max(1, getattr(st, "nrows", 2))
        k = 0
        while k < len(seats):
            seat = seats[k]
            lod = 0 if dist[k] < LOD_DIST[0] else 1 if dist[k] < LOD_DIST[1] else 2 if dist[k] < LOD_DIST[2] else 3
            if (st.kind == "strip" and seat["row"] == 1) or st.kind == "terrace":
                lod = min(3, lod + 1)  # second rows and terraces: half hidden by the people in front
            occ = 0.93 if st.kind == "strip" else \
                (0.92 - 0.34 * seat["row"] / max(rows - 1, 1)) * (0.8 if lod < 3 else 1.0)
            if rng.random() > occ:
                k += 1
                continue
            O = W[k]
            # colours
            shirt = _shirt_for(st, seat, rng, pal)
            posture = seat["posture"]
            standing_up = posture == "seat" and rng.random() < 0.10
            if standing_up:
                posture = "stand"
                O = xf(seat["pos"] + seat["fwd"] * 0.30)
            jitter = rng.uniform(-0.22, 0.22) if posture == "stand" else rng.uniform(-0.10, 0.10)
            seed = rng.randrange(1024)
            # banner pair: this seat and the next but one in the same row
            if rng.random() < 0.035 and k + 2 < len(seats) and seats[k + 2]["row"] == seat["row"]:
                O2 = W[k + 2]
                _banner_pair(em, rng, pal, st, seat, seats[k + 2], O, O2, yaw0, seed, lod, cold, posture,
                             _shirt_for(st, seats[k + 2], rng, pal))
                stats["by_lod"][lod] += 2
                k += 3
                continue
            sp = make_spec(rng, pal, shirt, posture, lod, cold=cold)
            if lod == 3:
                sp.height *= 1.06
                sp.width *= 1.08
            if posture == "stand" and st.kind == "terrace":
                sp.lean = min(sp.lean, 0.08)
                if sp.pose == "rail":
                    sp.arms = ("down", "down")
            place(em, sp, O, yaw0 + jitter, seed)
            stats["by_lod"][lod] += 1
            k += 1
    stats["figures"] = em.figures
    stats["figure_tris"] = em.tris
    stats["flat_tris"] = em.flat_tris
    stats["bad"] = em.bad
    stats["carpet_mats"] = carpet_mats
    stats["records"] = em.records
    return stats


def _shirt_for(st, seat, rng, pal):
    rgb, A = st.texture
    if st.kind == "strip":
        q = seat["paint"]
        for f in st.uvfaces:
            if np.dot(f.n, st.fwd) <= 0:
                continue
            # the painted column of this place: nearest face along the strip
            s = q @ st.side
            P = f.P @ st.side
            if P.min() - 1e-3 <= s <= P.max() + 1e-3:
                t = (s - P.min()) / max(P.max() - P.min(), 1e-6)
                k0, k1 = int(np.argmin(P)), int(np.argmax(P))
                u = f.uv[k0][0] + (f.uv[k1][0] - f.uv[k0][0]) * t
                col = int(u * rgb.shape[1] / 256.0)
                person = next((p for p in st.people if p["cols"][0] <= col < p["cols"][1]), None)
                if person is not None:
                    a, b = person["cols"]
                    t0, t1 = person["torso"]
                    sl = (slice(t0, t1 + 1), slice(a, b))
                    body = rgb[sl][A[sl]].astype(float)
                    cl = body[~skin_like(body)] if len(body) else body
                    if len(cl):
                        return np.clip(cl[rng.randrange(len(cl))] * rng.uniform(0.95, 1.1), 0, 255)
                break
        if pal.shirts:
            cl = pal.shirts[rng.randrange(len(pal.shirts))]
            return cl[rng.randrange(len(cl))]
        return np.array(TEAM[rng.randrange(len(TEAM))][0], float)
    # terrace: the painted crowd's clothes around the seat
    p = seat["pos"]
    for f in st.carpet:
        uv = f.uv_at(p[0], p[2])
        if uv is not None:
            h, w = rgb.shape[:2]
            return clothes_near(rgb, int(uv[0] * w / 256.0) % w, int(uv[1] * h / 256.0) % h, rng)
    return np.array(TEAM[rng.randrange(len(TEAM))][0], float)


def _banner_pair(em, rng, pal, st, s0, s1, O0, O1, yaw0, seed, lod, cold, posture, shirt1):
    """Two spectators holding a banner between them (one group: shared anchor and seed)."""
    _, yaw = quant_yaw(yaw0)
    F, R = yaw_frame(yaw)
    mid = (O0 + O1) / 2
    height = 1.95 if posture == "stand" else 1.62
    across = O1 - O0
    across[1] = 0
    L = np.linalg.norm(across)
    a_dir = across / (L or 1.0)
    e0 = mid - a_dir * (L / 2 - 0.12) + UP * (height - (mid[1] - O0[1]))
    e1 = mid + a_dir * (L / 2 - 0.12) + UP * (height - (mid[1] - O1[1]))
    e0 = e0 + F * 0.12
    e1 = e1 + F * 0.12
    team = TEAM[rng.randrange(len(TEAM))]
    banner = _band(e0, e1, (np.array(team[0], float), np.array(team[1], float)), 0.55, sag=0.03, lod=lod)
    specs = []
    for O, sh, end in ((O0, None, e0), (O1, shirt1, e1)):
        sp = make_spec(rng, pal, sh if sh is not None else _shirt_for(st, s0, rng, pal), posture, lod, cold=cold,
                       allow=("down", "lap") if posture == "seat" else ("down",))
        loc = lambda w, O=O: np.array([np.dot(w - O, R), w[1] - O[1], np.dot(w - O, F)])
        sp.hands = (loc(end + UP * 0.02), loc(end - UP * 0.30))
        sp.arms = ("hold", "hold")
        sp.behaviour = HOLD
        sp.overhead = sp.flag = None
        specs.append((sp, O))
    parts = [build_figure(sp) for sp, _ in specs]
    lo = min(min(min(p[1] for p in m.P) + O[1] for m in ps if m.P) for ps, (_, O) in zip(parts, specs))
    B = snap(np.array([mid[0], lo - 0.012, mid[2]]))
    em.figure(parts[0], specs[0][1], yaw, B, seed, HOLD, posture == "stand", extra=[banner])
    em.figure(parts[1], specs[1][1], yaw, B, seed, HOLD, posture == "stand")


def darken_carpets(out_v, start, carpet_mats, rgb=COLOURS["carpet"]):
    """The emitted faces of the crowd carpets (vertices from start on) become flat dark stand
    surface (pattern 0): the terraces cover them, the edges and gaps must not show the painted
    crowd."""
    if not carpet_mats:
        return 0
    keys = {(m[0] & 0xFF, m[2], m[3]) for m in carpet_mats}
    rgba = int(rgb[0]) | (int(rgb[1]) << 8) | (int(rgb[2]) << 16) | (255 << 24)
    n = 0
    for j in range(start, len(out_v)):
        p, nn, uv, color, pattern, base, size = out_v[j]
        if ((pattern & 0xFF), base, size) in keys:
            out_v[j] = (p, nn, (0.0, 0.0), rgba, (pattern & ~0xFF) & ~0x4000, 0, 0)
            n += 1
    return n
