"""Round 3 landmarks of Africa (savanna, Sahel, equatorial), South America (Amazon edge, Andes,
Atacama, Patagonia) and the USA: builders (seed, M, L) -> Mesh (M: the kit's materials, L: the
shared landmark materials). Generic styles, original procedural geometry, made-up texts."""

import math

import numpy as np

from .. import features as FT
from .. import lib
from .. import painter as PT
from .. import shells as S
from ..geom import Mesh
from . import lm_common as K


def _rng(seed):
    return np.random.default_rng(seed)


def _salt_block():
    return lib.define("lm/salt_block", PT.p_stone, size=(128, 128), cls=PT.BRICK, kind="ashlar",
                      colours=("#ece6da", "#e0d8ca", "#f4f0e8", "#d4ccbc"), mortar="#b8b0a0", courses=8)


# =============================================================================================
# Savanna

def sv_avenue_sign(seed, M, L):
    """Head of a baobab avenue: a stone cairn and a weathered board (the baobabs in two rows
    are its companions)."""
    m = Mesh()
    FT.boulder(m, (0, -0.4, 0), (1.6, 1.1, 1.4), L["rock_tan"], seed=seed, sub=1)
    FT.boulder(m, (0.3, 0.6, 0.1), (0.9, 0.7, 0.8), L["rock_tan"], seed=seed + 1, sub=1)
    for sx in (-1, 1):
        K.beam(m, (2.6 + sx * 1.0, -0.3, 0), (2.6 + sx * 1.0, 2.6, 0), 0.08, None, (0.4, 0.32, 0.22, 1))
    sg = K.sign("sv_avenue", "NJIA YA MIBUYU", bg="#e8d8b0", fg="#4a2a14", size=(256, 48))
    m.box((2.6, 1.8, 0), (2.6, 0.7, 0.08), None, colour=(0.5, 0.4, 0.28, 1))
    S.window(m, (2.6, 1.82, -0.05), (1, 0, 0), (0, 0, -1), 2.5, 0.64, sg, offset=0.01)
    return m


def sv_water_hole(seed, M, L):
    """Water hole: a murky pool with a trampled mud rim, elephants and zebras drinking, a dead
    tree."""
    r = _rng(seed)
    m = Mesh()
    K.pond(m, 17, 11, L["water"], rim_mat=L["mud"], y=0.08, seed=seed)
    for k in range(3):
        a = r.uniform(-0.6, 0.6) + (0 if k < 2 else math.pi)
        K.animal(m, "elephant", math.cos(a) * 15 + r.uniform(-2, 2), math.sin(a) * 9, yaw=a + math.pi / 2 + 0.3,
                 s=r.uniform(1.0, 1.2), col=(0.36, 0.33, 0.31, 1))
    for k in range(6):
        a = r.uniform(2.0, 4.2)
        K.animal(m, "zebra", math.cos(a) * 18 + r.uniform(-1, 1), math.sin(a) * 12 + r.uniform(-1, 1),
                 yaw=a + math.pi / 2 + r.uniform(-0.4, 0.4), s=1.0, col=(0.82, 0.8, 0.76, 1) if k % 2 else
                 (0.22, 0.21, 0.2, 1))
    p = [np.array([-12.0, -0.5, 8.0]), np.array([-12.4, 4.0, 8.2]), np.array([-11.6, 7.0, 7.8])]
    m.tube(p, [0.5, 0.35, 0.2], 6, None, colour=(0.55, 0.52, 0.48, 1))
    for a in (0.5, 2.4, 4.0):
        K.beam(m, p[1] + np.array([0, 1.0, 0]), p[1] + np.array([math.cos(a) * 3.2, 3.6, math.sin(a) * 3.2]), 0.14,
               None, (0.55, 0.52, 0.48, 1))
    return m


def sv_herd(seed, M, L):
    """Giraffes and zebras grazing round a flat-topped acacia (the acacia is the companion)."""
    r = _rng(seed)
    m = Mesh()
    for k in range(4):
        a = r.uniform(0, 2 * math.pi)
        d = r.uniform(5, 11)
        K.animal(m, "giraffe", math.cos(a) * d, math.sin(a) * d, yaw=r.uniform(0, 2 * math.pi), s=r.uniform(1.0, 1.2),
                 col=(0.62, 0.44, 0.24, 1))
    for k in range(4):
        x, z = r.uniform(-14, 14), r.uniform(-8, 8)
        K.animal(m, "zebra", x, z, yaw=r.uniform(0, 2 * math.pi), col=(0.24, 0.23, 0.22, 1) if k % 2 else
                 (0.85, 0.84, 0.8, 1))
    return m


def sv_lodge(seed, M, L):
    """Safari lodge: a great conical thatched pavilion on poles over a raised deck, round guest
    huts, a water tank on a timber stand."""
    from . import savanna as SV
    r = _rng(seed)
    m = Mesh()
    SM = SV.materials()
    m.prism(S.polygon_ring(12, 10.0), -1.6, 1.0, L["planks"], tile=(2, 2), top=True)
    for k in range(10):
        a = 2 * math.pi * k / 10
        K.beam(m, (math.cos(a) * 8.6, 1.0, math.sin(a) * 8.6), (math.cos(a) * 8.6, 4.6, math.sin(a) * 8.6), 0.2, None,
               (0.4, 0.3, 0.2, 1), sides=6)
    S.cone_roof(m, 8.6, 4.6, 9.5, L["thatch"], segments=16, overhang=1.8, tile=(2.0, 1.6))
    for k, a in enumerate((2.2, 3.2, 4.2, 5.2)):
        K.put(m, SV.rondavel(seed + k, SM, size=3.0), math.cos(a) * 18, 0.0, math.sin(a) * 18 + 4.0, a)
    m2 = Mesh()
    K.lattice_tower(m2, 6.0, 1.4, 1.2, None, (0.42, 0.33, 0.24, 1), r=0.12, sections=2)
    m2.lathe([(1.8, 6.2), (1.8, 8.6), (0.0, 9.0)], 12, L["corrugated"])
    K.put(m, m2, 14.0, 0.0, -2.0)
    sg = K.sign("sv_lodge", "TWIGA LODGE", "KARIBU", bg="#5a3a1e", fg="#f0e0b0", size=(256, 64))
    K.beam(m, (-9.0, 0, -12.0), (-9.0, 2.6, -12.0), 0.08, None, (0.4, 0.3, 0.2, 1))
    K.beam(m, (-5.0, 0, -12.0), (-5.0, 2.6, -12.0), 0.08, None, (0.4, 0.3, 0.2, 1))
    m.box((-7.0, 1.6, -12.0), (4.4, 1.2, 0.1), None, colour=(0.3, 0.2, 0.12, 1))
    S.window(m, (-7.0, 1.62, -12.06), (1, 0, 0), (0, 0, -1), 4.2, 1.1, sg, offset=0.0)
    return m


# =============================================================================================
# Sahel

def sh_minaret(seed, M, L):
    """Mosque with one great tapering mud minaret bristling with wooden beams, a battered
    prayer hall with pinnacles along the parapet, a walled court."""
    r = _rng(seed)
    m = Mesh()
    ad = M["adobe"]
    W, D, H = r.uniform(18, 22), r.uniform(12, 15), 5.0
    S.loft(m, [(S.rect(W + 0.8, D + 0.8), -1.6), (S.rect(W, D), H)], ad, tile=(3, 3), cap=True)
    K.merlons(m, S.rect(W - 0.2, D - 0.2), H, 1.6, 0.7, 1.2, 0.5, ad, kind="cone")
    tw, th = 7.0, r.uniform(15, 18)
    z = -D / 2 - 2.0
    S.loft(m, [(S.rect(tw, tw, 0, z), -1.6), (S.rect(tw * 0.5, tw * 0.5, 0, z), th)], ad, tile=(3, 3), cap=True)
    for k in range(4):
        m.lathe([(0.5, th), (0.3, th + 1.4), (0.0, th + 2.4)], 6, ad, centre=((k % 2 - 0.5) * tw * 0.4, 0,
                                                                             z + (k // 2 - 0.5) * tw * 0.4))
    for k in range(12):
        y = 1.2 + k * (th - 2) / 12
        f = 1 - 0.5 * (y + 1.6) / (th + 1.6)
        for side in range(4):
            a = side * math.pi / 2
            out = np.array([math.sin(a), 0, -math.cos(a)])
            right = np.array([math.cos(a), 0, math.sin(a)])
            for j in (-1, 1):
                p = np.array([0, y, z]) + out * tw * 0.5 * f + right * j * tw * 0.2 * f
                K.beam(m, p - out * 0.3, p + out * 0.8, 0.07, M.get("wood_dark", L["planks"]), (1, 1, 1, 1))
    S.window(m, (0, 0, z - tw / 2 - 0.02), (1, 0, 0), (0, 0, -1), 1.8, 2.6, M.get("church_door", L["door_arch"]))
    for i, (a, b) in enumerate([((-W / 2 - 6, -D / 2 - 8), (-3, -D / 2 - 8)), ((3, -D / 2 - 8), (W / 2 + 6, -D / 2 - 8)),
                                ((W / 2 + 6, -D / 2 - 8), (W / 2 + 6, D / 2)), ((-W / 2 - 6, D / 2), (-W / 2 - 6, -D / 2 - 8))]):
        K.seg_box(m, a, b, 0.8, 4.2, ad, y0=-1.6)
        K.merlons(m, [a, b], 2.6, 1.0, 0.5, 1.6, 0.4, ad, closed=False, kind="cone")
    return m


def sh_ksar(seed, M, L):
    """Fortified village (ksar): battered mud walls with tapering corner towers crowned by
    pinnacles, flat-roofed houses of several heights showing above the walls."""
    r = _rng(seed)
    m = Mesh()
    ad = M.get("red_mud", M["adobe"])
    W, D = r.uniform(38, 44), r.uniform(28, 32)
    K.fort(m, W, D, 7.0, ad, tower="square", crown="cone", tower_h=11.0, tower_r=3.0, batter=1.0,
           gate_mat=L["door_arch"])
    for k in range(9):
        w, d, h = r.uniform(5, 8), r.uniform(5, 8), r.uniform(6, 11)
        x, z = r.uniform(-W / 2 + 6, W / 2 - 6), r.uniform(-D / 2 + 6, D / 2 - 6)
        m.prism(S.rect(w, d, x, z), -1.6, h, ad, tile=(3, 3), top=True)
        for j in range(2):
            S.window(m, (x - w / 4 + j * w / 2, h - 2.4, z - d / 2 - 0.02), (1, 0, 0), (0, 0, -1), 0.5, 0.7,
                     M.get("window_small", L["window"]))
    return m


def sh_granaries(seed, M, L):
    """Granary village: a crowd of raised mud granaries under pointed thatch caps, round huts
    and a woven fence (a shade tree is the companion)."""
    from . import savanna as SV
    r = _rng(seed)
    m = Mesh()
    SM = SV.materials()
    for k in range(11):
        a = r.uniform(0, 2 * math.pi)
        d = r.uniform(3.5, 12)
        K.put(m, SV.granary(seed + k * 3, SM), math.cos(a) * d, 0.0, math.sin(a) * d * 0.8, 0.0, r.uniform(1.2, 1.6))
    for k in range(3):
        a = r.uniform(0, 2 * math.pi)
        K.put(m, SV.rondavel(seed + 50 + k, SM, size=r.uniform(2.6, 3.2)), math.cos(a) * 15, 0.0, math.sin(a) * 11, a)
    pts = [(math.cos(a) * 19, 0.0, math.sin(a) * 14) for a in np.linspace(0.3, 2 * math.pi - 0.3, 26)]
    S.stick_fence(m, [np.array(p) for p in pts], 1.7, rng=r)
    return m


def sh_rock_arch(seed, M, L):
    m = Mesh()
    K.rock_arch(m, 22.0, 20.0, 4.2, L["rock_tan"], seed=seed)
    r = _rng(seed)
    for k in range(5):
        FT.boulder(m, (r.uniform(-18, 18), -0.6, r.uniform(-6, 8)), (r.uniform(1.5, 3.5),) * 3, L["rock_tan"],
                   seed=seed + 90 + k, sub=1)
    return m


def sh_well(seed, M, L):
    """Desert well: a stone well head under a timber frame with a pulley, troughs, a camel
    caravan resting, two dark tents."""
    r = _rng(seed)
    m = Mesh()
    m.lathe([(1.8, -1.0), (1.8, 0.9), (1.4, 0.9), (1.4, 0.2)], 14, L["fieldstone"])
    for sx in (-1, 1):
        K.beam(m, (sx * 1.6, 0.6, 0), (sx * 1.0, 3.6, 0), 0.12, None, (0.4, 0.3, 0.2, 1))
    K.beam(m, (-1.4, 3.5, 0), (1.4, 3.5, 0), 0.12, None, (0.4, 0.3, 0.2, 1))
    m.lathe([(0.35, -0.1), (0.35, 0.1)], 10, None, centre=(0, 3.3, 0), colour=(0.3, 0.25, 0.2, 1))
    for k in range(3):
        m.box((3.2 + k * 2.6, -0.4, -1.0), (2.2, 0.9, 0.8), L["planks"])
    K.beam(m, (-3.0, -0.5, 0.0), (-3.0, 5.0, 0.0), 0.2, None, (0.4, 0.3, 0.2, 1))
    K.beam(m, (-8.5, 2.2, 0.0), (1.5, 8.6, 0.0), 0.12, None, (0.45, 0.35, 0.24, 1))
    m.box((-8.5, 1.5, 0.0), (1.0, 1.0, 1.0), L["fieldstone"])
    for k in range(7):
        K.animal(m, "camel", -14 + k * 4.2 + r.uniform(-0.8, 0.8), 6 + r.uniform(-1.5, 1.5),
                 yaw=-math.pi / 2 + r.uniform(-0.3, 0.3), s=r.uniform(1.0, 1.15), col=(0.72, 0.58, 0.4, 1))
    for k, (x, z) in enumerate(((10.0, 9.0), (-8.0, 13.0))):
        g = Mesh()
        cloth = (0.28, 0.2, 0.15, 1)
        g.quad((-6, 0.9, -4.0), (6, 0.9, -4.0), (6, 3.6, 0), (-6, 3.6, 0), None, normal=(0, 0.8, -0.6), colour=cloth,
               double=True)
        g.quad((6, 0.9, 4.0), (-6, 0.9, 4.0), (-6, 3.6, 0), (6, 3.6, 0), None, normal=(0, 0.8, 0.6), colour=cloth,
               double=True)
        for gx in (-5.6, 0.0, 5.6):
            K.beam(g, (gx, 0, 0), (gx, 3.7, 0), 0.08, None, (0.4, 0.3, 0.2, 1))
            for gz in (-4.0, 4.0):
                K.beam(g, (gx, 0, gz), (gx, 0.95, gz), 0.06, None, (0.4, 0.3, 0.2, 1))
        K.put(m, g, x, 0.0, z, r.uniform(-0.3, 0.3))
    return m


def market(seed, M, L, rows=3, cols=4, roof=None):
    """Open market: rows of stalls under striped awnings (or tin roofs), big parasols."""
    r = _rng(seed)
    m = Mesh()
    for i in range(rows):
        for j in range(cols):
            x = -cols * 2.4 + j * 4.8 + r.uniform(-0.4, 0.4)
            z = -rows * 2.5 + i * 5.0
            K.stall(m, x, z, r.uniform(-0.1, 0.1), L["awnings"][(i + j + seed) % 4] if roof is None else roof,
                    L["crates"], seed=seed + i * 7 + j)
    for k in range(4):
        x, z = r.uniform(-12, 12), r.uniform(-9, 9)
        K.beam(m, (x, 0, z), (x, 2.8, z), 0.05, None, (0.4, 0.4, 0.4, 1))
        m.lathe([(2.4, 2.6), (0.0, 3.3)], 10, L["awnings"][k % 4], centre=(x, 0, z), u_tiles=2)
    return m


def sh_market(seed, M, L):
    return market(seed, M, L)


# =============================================================================================
# Equatorial Africa

def eq_mission(seed, M, L):
    """Mission church: a red-brick nave with pointed windows under a red tin roof and a tall
    front tower with a spire."""
    r = _rng(seed)
    m = Mesh()
    W, D, H = 12.0, r.uniform(22, 26), 8.0
    S.walls(m, S.rect(W, D), 0, H, L["brick"], tile=(2.5, 2.5))
    S.gable_roof(m, W, D, H, 38, L["roof_red"], L["brick"], overhang=0.5, ridge_x=False)
    for side in (-1, 1):
        for k in range(5):
            z = -D / 2 + D * (k + 0.5) / 5
            S.window(m, (side * W / 2, 1.8, z), (0, 0, -side), (side, 0, 0), 1.2, 3.4, L["window_arch"])
    tw, th = 5.6, r.uniform(18, 21)
    tz = -D / 2 - tw / 2 + 0.3
    S.walls(m, S.rect(tw, tw, 0, tz), 0, th, L["brick"], tile=(2.5, 2.5))
    for k in range(4):
        a = k * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        S.window(m, np.array([0, th - 4.0, tz]) + out * tw / 2, right, out, 1.4, 2.6, L["window_arch"])
        S.window(m, np.array([0, th - 8.0, tz]) + out * tw / 2, right, out, 2.0, 2.0, L["clock"])
    S.window(m, (0, 0, tz - tw / 2 - 0.02), (1, 0, 0), (0, 0, -1), 2.0, 3.2, L["door_arch"])
    tip = K.tent_spire(m, (0, 0, tz), tw * 0.72, th, r.uniform(9, 11), L["roof_red"], n=4)
    S.finial(m, (0, tip - 0.3, tz), 1.6, None, colour=(0.8, 0.78, 0.7), kind="ball")
    return m


def eq_granite_dome(seed, M, L):
    """Granite dome (inselberg): a huge smooth rounded rock with exfoliating slabs and boulders
    at its foot."""
    r = _rng(seed)
    m = Mesh()
    FT.boulder(m, (0, -4.0, 0), (22.0, 17.0, 18.0), L["rock_grey"], seed=seed, sub=3, rough=0.08)
    for k in range(7):
        a = r.uniform(0, 2 * math.pi)
        FT.boulder(m, (math.cos(a) * 21, -0.6, math.sin(a) * 17), (r.uniform(2, 4.5),) * 3, L["rock_grey"],
                   seed=seed + 20 + k, sub=1)
    return m


def eq_tea_factory(seed, M, L):
    """Tea factory on an estate: a long four-storey white block with rows of windows under a
    red tin roof, withering sheds, a brick chimney."""
    r = _rng(seed)
    m = Mesh()
    W, D = r.uniform(36, 42), 12.0
    S.house(m, W, D, 4, 3.2, L["whitewash"], "gable", L["roof_red"], 22, win_mat=L["window"], door_mat=L["door"],
            n_front=int(W / 2.6), windows_sides=True)
    sg = K.sign("eq_tea", "KIWANDA CHA CHAI", bg="#2a5a3a", fg="#f0ecd8", size=(256, 40))
    for sx in (-1, 1):
        K.beam(m, (sx * W * 0.2, 12.6, -D / 2 + 1.0), (sx * W * 0.2, 15.6, -D / 2 + 1.0), 0.1, None, (0.3, 0.3, 0.3, 1))
    m.box((0, 13.4, -D / 2 + 1.0), (W * 0.5, 2.0, 0.15), None, colour=(0.2, 0.2, 0.2, 1))
    S.window(m, (0, 13.5, -D / 2 + 0.92), (1, 0, 0), (0, 0, -1), W * 0.5 - 0.2, 1.8, sg, offset=0.0)
    for k in range(2):
        g = Mesh()
        S.house(g, 14.0, 7.0, 1, 3.0, L["planks"], "gable", L["corrugated"], 18, win_mat=None)
        K.put(m, g, -W / 2 + 7 + k * 16.0, 0.0, D / 2 + 6.0)
    m.lathe([(1.4, -1.0), (0.9, 22.0)], 10, L["brick"], centre=(W / 2 + 3.0, 0, 2.0), u_tiles=4, v_tiles=8)
    return m


def eq_long_house(seed, M, L):
    """Long house: a steep thatched roof coming low over a raised plank floor on stilts, open
    gable ends, a ladder."""
    r = _rng(seed)
    m = Mesh()
    W, D = r.uniform(24, 28), 8.0
    for i in range(7):
        for sz in (-1, 1):
            K.beam(m, (-W / 2 + W * i / 6, -0.5, sz * D / 2), (-W / 2 + W * i / 6, 4.0, sz * D / 2), 0.16, None,
                   (0.38, 0.3, 0.22, 1), sides=5)
    m.box((0, 1.6, 0), (W, 0.3, D), L["planks"])
    S.walls(m, S.rect(W - 1.0, D - 1.0), 1.9, 4.0, L["planks"], tile=(3, 3), plinth=0.0)
    S.gable_roof(m, W, D, 4.0, 44, L["thatch_dark"], L["planks"], overhang=0.7)
    m.tiled_quad(np.array([-W / 2 + 0.5, 2.6, -D / 2 + 0.47]), np.array([W - 1.0, 0, 0]), np.array([0, 0.7, 0]),
                 L["band"], tile=(4.0, 0.7), normal=(0, 0, -1))
    for k in range(7):
        y = k * 0.27
        m.box((0, y, -D / 2 - 1.6 + k * 0.22), (1.2, 0.06, 0.12), None, colour=(0.4, 0.32, 0.24, 1))
    for sx in (-1, 1):
        K.beam(m, (sx * 0.6, 0, -D / 2 - 1.7), (sx * 0.6, 1.9, -D / 2 + 0.1), 0.06, None, (0.4, 0.32, 0.24, 1))
    return m


def eq_coral_fort(seed, M, L):
    """Coast fort of whitewashed coral stone: thick walls with square corner bastions and
    merlons, a gate, a house inside."""
    m = Mesh()
    K.fort(m, 36, 28, 8.0, L["whitewash"], tower="square", crown="box", tower_h=11.0, tower_r=4.2, batter=0.8,
           gate_mat=L["door_arch"], tint=(0.95, 0.92, 0.85))
    g = Mesh()
    S.house(g, 12.0, 8.0, 2, 3.4, L["whitewash"], "flat", None, win_mat=L["shutters"], door_mat=L["door"])
    K.put(m, g, 4.0, 0.0, 4.0)
    return m


def eq_station(seed, M, L):
    """Railway station of the colonial lines: a long single-storey building behind a deep
    veranda, a name board, a water tank on a stand, rails and a small steam engine."""
    r = _rng(seed)
    m = Mesh()
    W, D = 26.0, 8.0
    S.house(m, W, D, 1, 4.0, L["plaster_yellow"], "hip", L["roof_red"], 24, win_mat=L["shutters"], door_mat=L["door"],
            windows_back=False)
    for x in np.linspace(-W / 2, W / 2, 9):
        K.beam(m, (x, 0, -D / 2 - 3.6), (x, 3.6, -D / 2 - 3.6), 0.12, None, (0.92, 0.9, 0.85, 1))
    m.quad((-W / 2 - 0.3, 3.6, -D / 2 - 3.9), (W / 2 + 0.3, 3.6, -D / 2 - 3.9), (W / 2 + 0.3, 4.2, -D / 2),
           (-W / 2 - 0.3, 4.2, -D / 2), L["roof_red"], normal=(0, 1, -0.2), double=True)
    m.box((0, -1.0, -D / 2 - 1.8), (W + 2, 1.4, 3.8), L["concrete"])
    sg = K.sign("eq_station", "MAKUTANO", bg="#f2efe6", fg="#1a1a1a", size=(256, 48), border="#1a1a1a")
    for sx in (-1, 1):
        K.beam(m, (sx * 3.0, 0, -D / 2 - 6.4), (sx * 3.0, 3.0, -D / 2 - 6.4), 0.08, None, (0.2, 0.2, 0.2, 1))
    m.box((0, 2.2, -D / 2 - 6.4), (6.6, 1.3, 0.12), None, colour=(0.2, 0.2, 0.2, 1))
    S.window(m, (0, 2.25, -D / 2 - 6.47), (1, 0, 0), (0, 0, -1), 6.4, 1.2, sg, offset=0.0)
    for sz in (-D / 2 - 9.0, -D / 2 - 7.6):
        m.box((0, 0.0, sz), (W + 30, 0.18, 0.12), None, colour=(0.3, 0.28, 0.26, 1))
    g = Mesh()
    K.lattice_tower(g, 7.0, 1.6, 1.4, None, (0.25, 0.25, 0.27, 1), r=0.14, sections=2)
    g.lathe([(2.4, 7.2), (2.4, 10.4)], 14, L["steel"])
    g.lathe([(2.5, 10.4), (0.0, 11.2)], 14, L["steel"])
    K.put(m, g, W / 2 + 6.0, 0, -2.0)
    loco = Mesh()
    loco.lathe([(1.0, 0.0), (1.0, 6.0)], 12, None, colour=(0.1, 0.1, 0.11, 1))
    lk = Mesh()
    lk.extend(loco, K.rot_x(math.pi / 2), (0, 2.2, -3.0))
    lk.box((0, 1.2, 3.8), (2.6, 3.0, 3.0), None, colour=(0.12, 0.25, 0.15, 1))
    lk.box((0, 0.4, 0.5), (2.4, 0.8, 9.0), None, colour=(0.15, 0.12, 0.1, 1))
    lk.lathe([(0.35, 3.0), (0.45, 4.4)], 8, None, centre=(0, 0, -2.0), colour=(0.08, 0.08, 0.08, 1))
    K.put(m, lk, -6.0, 0.0, -D / 2 - 8.3, math.pi / 2)
    return m


# =============================================================================================
# Amazon edge

def am_maloca(seed, M, L):
    """Maloca: a communal house under one great thatched roof sweeping to the ground, a
    painted front panel round the low doorway."""
    r = _rng(seed)
    m = Mesh()
    R, H = r.uniform(11, 13), r.uniform(13, 15)
    m.lathe([(R + 0.6, -1.0), (R * 0.92, H * 0.35), (R * 0.6, H * 0.7), (R * 0.2, H * 0.94), (0.0, H)], 18,
            L["thatch_dark"], u_tiles=14, v_tiles=5, scale_xz=(1.0, 0.82))
    m.quad((-2.6, -0.2, -R * 0.82 - 0.4), (2.6, -0.2, -R * 0.82 - 0.4), (2.2, 4.2, -R * 0.82 + 0.5),
           (-2.2, 4.2, -R * 0.82 + 0.5), L["band"], normal=(0, 0.2, -1))
    m.box((0, -0.1, -R * 0.82 - 0.45), (1.6, 2.4, 0.1), None, colour=(0.08, 0.06, 0.05, 1))
    K.beam(m, (0, H - 0.4, 0), (0, H + 1.4, 0), 0.08, None, (0.35, 0.28, 0.2, 1))
    return m


def am_canopy_tower(seed, M, L):
    """Canopy tower: a tall timber lattice tower with a platform, a rope bridge sagging over to
    a giant tree (the companion)."""
    m = Mesh()
    H = 26.0
    K.lattice_tower(m, H, 3.2, 1.6, None, (0.4, 0.31, 0.22, 1), r=0.16, sections=6)
    for k in range(6):
        y0, y1 = H * k / 6, H * (k + 1) / 6
        sx = 1 if k % 2 else -1
        K.beam(m, (sx * 1.2, y0, -0.9), (-sx * 1.2, y1, -0.9), 0.07, None, (0.4, 0.31, 0.22, 1))
    a = np.array([2.6, H + 0.2, 0.0])
    b = np.array([12.5, H - 3.0, 0.0])
    n = 16
    deck = []
    for k in range(n + 1):
        t = k / n
        p = a + (b - a) * t
        p[1] -= math.sin(math.pi * t) * 2.2
        deck.append(p)
    for k in range(n):
        p, q = deck[k], deck[k + 1]
        m.quad(p + np.array([0, 0, -0.45]), q + np.array([0, 0, -0.45]), q + np.array([0, 0, 0.45]),
               p + np.array([0, 0, 0.45]), L["planks"], normal=(0, 1, 0), double=True)
    for sz in (-0.5, 0.5):
        m.tube([p + np.array([0, 1.1, sz]) for p in deck], [0.03] * len(deck), 4, None, colour=(0.55, 0.5, 0.4, 1))
        for p in deck[::2]:
            K.beam(m, p + np.array([0, 0, sz]), p + np.array([0, 1.1, sz]), 0.02, None, (0.55, 0.5, 0.4, 1))
    return m


def am_river_church(seed, M, L):
    """Riverside wooden church on stilts: white boards with blue trim, a front bell tower with
    a pyramid roof, steps up to the door."""
    r = _rng(seed)
    m = Mesh()
    W, D = 9.0, 16.0
    for i in range(5):
        for sx in (-1, 1):
            K.beam(m, (sx * W / 2, -0.6, -D / 2 + D * i / 4), (sx * W / 2, 1.6, -D / 2 + D * i / 4), 0.14, None,
                   (0.3, 0.25, 0.2, 1))
    m.box((0, 1.4, 0), (W + 0.4, 0.3, D + 0.4), L["planks"])
    S.walls(m, S.rect(W, D), 1.7, 6.2, L["planks_white"], tile=(3, 3), plinth=0.0)
    m.box((0, 1.7, 0), (W + 0.1, 0.35, D + 0.1), None, colour=(0.2, 0.42, 0.72, 1))
    S.gable_roof(m, W, D, 6.2, 34, L["roof_metal"], L["planks_white"], overhang=0.5, ridge_x=False)
    for side in (-1, 1):
        for k in range(4):
            S.window(m, (side * W / 2, 3.0, -D / 2 + D * (k + 0.5) / 4), (0, 0, -side), (side, 0, 0), 1.0, 1.9,
                     L["window_arch"])
    tw = 4.0
    tz = -D / 2 - tw / 2
    S.walls(m, S.rect(tw, tw, 0, tz), 0, 12.0, L["planks_white"], tile=(3, 3))
    for k in range(4):
        a = k * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        S.window(m, np.array([0, 9.4, tz]) + out * tw / 2, right, out, 1.4, 2.0, L["window_arch"])
    K.tent_spire(m, (0, 0, tz), tw * 0.75, 12.0, 5.0, L["roof_metal"], n=4)
    S.finial(m, (0, 17.0, tz), 1.4, None, colour=(0.9, 0.9, 0.9), kind="ball")
    S.window(m, (0, 0, tz - tw / 2 - 0.02), (1, 0, 0), (0, 0, -1), 1.4, 2.6, L["door"])
    return m


def am_sawmill(seed, M, L):
    """Sawmill clearing: a big open shed on posts, stacks of logs and boards, a brick chimney."""
    r = _rng(seed)
    m = Mesh()
    W, D = 22.0, 11.0
    for i in range(6):
        for sz in (-1, 1):
            K.beam(m, (-W / 2 + W * i / 5, -0.5, sz * D / 2), (-W / 2 + W * i / 5, 5.0, sz * D / 2), 0.18, None,
                   (0.35, 0.27, 0.2, 1))
    S.gable_roof(m, W, D, 5.0, 20, L["corr_rust"], L["planks_grey"], overhang=0.6)
    for k in range(3):
        for j in range(4 - k):
            z = -D / 2 - 5.0 + j * 0.9 + k * 0.45
            m.tube([np.array([-8.0, 0.45 + k * 0.8, z]), np.array([2.0, 0.45 + k * 0.8, z])], [0.42, 0.42], 8, None,
                   colour=(0.45, 0.32, 0.22, 1))
    for k in range(4):
        m.box((7.0 + (k % 2) * 3.2, 0.0, -D / 2 - 4.0 + (k // 2) * 2.4), (2.6, 1.6, 2.0), L["planks"])
    m.lathe([(1.1, -1.0), (0.7, 16.0)], 10, L["brick_dark"], centre=(W / 2 + 2.5, 0, 0), u_tiles=4, v_tiles=6)
    return m


def am_mansion(seed, M, L):
    """Mansion of the rubber era: two storeys of pastel boards with verandas on columns all
    round both floors, a hipped tile roof."""
    r = _rng(seed)
    m = Mesh()
    W, D = 18.0, 13.0
    tint = [(1.0, 0.86, 0.8), (0.82, 0.92, 1.0), (1.0, 0.95, 0.75)][seed % 3]
    S.walls(m, S.rect(W, D), 0, 7.6, L["planks_white"], tile=(3, 3), tint=tint)
    S.facade_openings(m, (-W / 2, 0, -D / 2), (1, 0, 0), W, (0, 0, -1), 2, 3.8, L["shutters"], L["door"],
                      win_size=(1.1, 2.2))
    m.box((0, 3.6, 0), (W + 5.0, 0.3, D + 5.0), L["planks"])
    for i in range(9):
        for sz in (-1, 1):
            x = -W / 2 - 2.4 + (W + 4.8) * i / 8
            S.column(m, (x, 0.0, sz * (D / 2 + 2.4)), 3.6, 0.16, L["planks_white"], sides=6)
            S.column(m, (x, 3.9, sz * (D / 2 + 2.4)), 3.6, 0.14, L["planks_white"], sides=6)
    for sz in (-1, 1):
        m.box((0, 3.9, sz * (D / 2 + 2.4)), (W + 4.8, 1.0, 0.08), None, colour=(0.92, 0.9, 0.86, 1))
    S.hip_roof(m, W + 5.0, D + 5.0, 7.6, 26, M.get("tiles", L["roof_tiles"]), overhang=0.4)
    return m


# =============================================================================================
# Andes

def adobe_church(seed, M, L, side_tower=True, gable="stepped", wall=None, roof=None, tower_top="dome"):
    """Adobe church: a thick-walled nave with buttresses, a bell tower (beside the facade or a
    separate campanile), a walled atrium with an arched gate. gable: 'stepped' (curved parapet
    with bell niches, the mission manner) or 'plain'."""
    r = _rng(seed)
    m = Mesh()
    wall = wall or L["adobe_white"]
    roof = roof or M.get("tiles", L["roof_tiles"])
    W, D, H = r.uniform(10, 12), r.uniform(22, 26), r.uniform(7.0, 8.0)
    S.walls(m, S.rect(W, D), 0, H, wall, tile=(3, 3), lo=0.85)
    S.gable_roof(m, W, D, H, 24, roof, wall, overhang=0.4, ridge_x=False)
    for side in (-1, 1):
        for k in range(4):
            z = -D / 2 + D * (k + 0.5) / 4
            S.loft(m, [(S.rect(1.6, 1.4, side * (W / 2 + 0.7), z), -1.6), (S.rect(1.0, 1.0, side * (W / 2 + 0.5), z),
                                                                             H - 0.6)], wall, tile=(3, 3), cap=True)
    if gable == "stepped":
        g = Mesh()
        g.box((0, H, -D / 2 + 0.4), (W, 3.0, 0.8), wall)
        g.box((0, H + 3.0, -D / 2 + 0.4), (W * 0.6, 2.4, 0.8), wall)
        g.lathe([(W * 0.3, H + 5.4), (0.0, H + 6.6)], 4, wall, centre=(0, 0, -D / 2 + 0.4), phase=math.pi / 4,
                scale_xz=(1.0, 0.25))
        for x in (-W * 0.15, W * 0.15):
            g.box((x, H + 3.4, -D / 2 - 0.02), (1.0, 1.5, 0.84), None, colour=(0.1, 0.1, 0.1, 1))
        m.extend(g)
        K.beam(m, (0, H + 6.4, -D / 2 + 0.4), (0, H + 8.0, -D / 2 + 0.4), 0.08, None, (0.3, 0.25, 0.2, 1))
        K.beam(m, (-0.5, H + 7.4, -D / 2 + 0.4), (0.5, H + 7.4, -D / 2 + 0.4), 0.08, None, (0.3, 0.25, 0.2, 1))
    S.window(m, (0, 0, -D / 2 - 0.02), (1, 0, 0), (0, 0, -1), 2.2, 3.6, L["door_arch"])
    S.window(m, (0, H - 2.4, -D / 2 - 0.02), (1, 0, 0), (0, 0, -1), 1.4, 1.4, L["window_arch"])
    tw = 4.6
    tx, tz = (W / 2 + tw / 2 - 0.4, -D / 2 + tw / 2) if side_tower else (W / 2 + 8.0, -D / 2 - 4.0)
    th = H + 5.0
    S.walls(m, S.rect(tw, tw, tx, tz), 0, th, wall, tile=(3, 3))
    m.prism(S.rect(tw + 0.4, tw + 0.4, tx, tz), th, th + 0.4, wall, tile=(3, 0.4), top=True)
    S.walls(m, S.rect(tw * 0.8, tw * 0.8, tx, tz), th + 0.4, th + 3.6, wall, tile=(3, 3), plinth=0.0)
    for k in range(4):
        a = k * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        S.window(m, np.array([tx, th + 0.8, tz]) + out * tw * 0.4, right, out, 1.4, 2.2, L["window_arch"])
    if tower_top == "stepped":
        y = th + 3.6
        for k, f in enumerate((0.8, 0.6, 0.42)):
            m.prism(S.rect(tw * f, tw * f, tx, tz), y, y + 0.9, wall, tile=(2, 1), top=True)
            y += 0.9
        tip = y
    else:
        tip = S.dome(m, (tx, th + 3.6, tz), tw * 0.42, "hemi", wall, segments=12)
    K.beam(m, (tx, tip - 0.2, tz), (tx, tip + 1.6, tz), 0.07, None, (0.3, 0.25, 0.2, 1))
    K.beam(m, (tx - 0.5, tip + 1.0, tz), (tx + 0.5, tip + 1.0, tz), 0.07, None, (0.3, 0.25, 0.2, 1))
    aw, ad = W + 14.0, 14.0
    az = -D / 2 - ad
    K.seg_box(m, (-aw / 2, az), (-2.2, az), 0.7, 3.4, wall, y0=-1.6)
    K.seg_box(m, (2.2, az), (aw / 2, az), 0.7, 3.4, wall, y0=-1.6)
    K.seg_box(m, (-aw / 2, az), (-aw / 2, -D / 2), 0.7, 3.4, wall, y0=-1.6)
    K.seg_box(m, (aw / 2, az), (aw / 2, -D / 2), 0.7, 3.4, wall, y0=-1.6)
    m.box((0, -1.6, az), (5.2, 6.4, 0.9), wall)
    S.window(m, (0, 0, az - 0.47), (1, 0, 0), (0, 0, -1), 2.6, 3.4, L["door_arch"])
    return m


def an_chapel(seed, M, L):
    return adobe_church(seed, M, L, side_tower=True, gable="plain")


def an_terraces(seed, M, L):
    """Farming terraces climbing a slope, held by dry-stone walls, a stone hut with a thatch
    roof on the top step."""
    m = FT.terraces(seed + 2, L["fieldstone"], M.get("puna", M.get("meadow")), w=56.0, depth=5.0, steps=7, rise=1.7,
                    curve=0.2)
    g = Mesh()
    S.walls(g, S.rect(4.0, 4.0), 0, 2.4, L["fieldstone"], tile=(2.5, 2.5))
    S.hip_roof(g, 4.0, 4.0, 2.4, 40, L["thatch"], overhang=0.5)
    K.put(m, g, 14.0, 7 * 1.7, 6 * 5.0 + 2.0)
    k = Mesh()
    k.extend(m, None, (0.0, 0.0, -17.0))
    return k


def an_hacienda(seed, M, L):
    """Hacienda: whitewashed wings with tiled roofs round a court, an arcade along the front
    wing, a chapel bell gable on the corner, a gate."""
    r = _rng(seed)
    m = Mesh()
    roof = M.get("tiles", L["roof_tiles"])
    W, D = r.uniform(30, 34), r.uniform(24, 28)
    for (cx, cz, w, d, ridge) in ((0, -D / 2 + 4, W, 8, True), (0, D / 2 - 4, W, 8, True),
                                  (-W / 2 + 4, 0, 8, D - 16, False), (W / 2 - 4, 0, 8, D - 16, False)):
        S.walls(m, S.rect(w, d, cx, cz), 0, 4.2, L["whitewash"], tile=(3, 3))
        S.gable_roof(m, w, d, 4.2, 22, roof, L["whitewash"], overhang=0.5, ridge_x=ridge, cx=cx, cz=cz)
    S.arch_wall(m, (-W / 2 + 2, 0, -D / 2 - 0.02), (1, 0, 0), (0, 0, -1), W - 4, 3.6, 2.4, 9, 0.7, L["whitewash"],
                depth=0.9)
    g = Mesh()
    g.box((0, 4.0, 0), (4.4, 4.2, 0.7), L["whitewash"])
    g.box((0, 5.2, -0.02), (1.2, 1.8, 0.74), None, colour=(0.1, 0.1, 0.1, 1))
    g.lathe([(2.2, 8.2), (0.0, 9.0)], 4, L["whitewash"], phase=math.pi / 4, scale_xz=(1.0, 0.3))
    K.put(m, g, W / 2 - 3.0, 0, -D / 2 - 0.4)
    return m


def an_apacheta(seed, M, L):
    """Mountain pass shrine (apacheta): a tall cairn of piled stones with a wooden cross,
    strings of coloured flags on poles, small cairns and a stone niche."""
    r = _rng(seed)
    m = Mesh()
    y = -0.6
    for k in range(6):
        s = 3.2 - k * 0.45
        FT.boulder(m, (r.uniform(-0.3, 0.3), y, r.uniform(-0.3, 0.3)), (s, s * 0.6, s), L["fieldstone"],
                   seed=seed + k, sub=1, rough=0.3)
        y += s * 0.85
    K.beam(m, (0, y - 0.5, 0), (0, y + 3.2, 0), 0.12, None, (0.35, 0.27, 0.2, 1))
    K.beam(m, (-1.0, y + 2.2, 0), (1.0, y + 2.2, 0), 0.1, None, (0.35, 0.27, 0.2, 1))
    poles = [(-8.0, -3.0), (8.0, -3.0), (-6.0, 6.0), (6.0, 6.0)]
    for x, z in poles:
        K.beam(m, (x, -0.3, z), (x, 6.0, z), 0.07, None, (0.4, 0.33, 0.25, 1))
    for (a, b) in ((poles[0], (0, 0)), (poles[1], (0, 0)), (poles[2], (0, 0)), (poles[3], (0, 0))):
        for k in range(5):
            t = (k + 0.5) / 5
            x, z = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            yy = 6.0 + (y + 1.5 - 6.0) * t - math.sin(math.pi * t) * 0.8
            rv = np.array([b[0] - a[0], 0.0, b[1] - a[1]]) / max(1e-3, math.hypot(b[0] - a[0], b[1] - a[1]))
            m.card((x, yy - 0.5, z), (0, 1, 0), rv, 1.2, 0.5, L["flag_prayer"])
    for k in range(6):
        a = r.uniform(0, 2 * math.pi)
        x, z = math.cos(a) * r.uniform(5, 11), math.sin(a) * r.uniform(5, 9)
        for j in range(3):
            FT.boulder(m, (x, -0.2 + j * 0.45, z), (0.7 - j * 0.18,) * 3, L["fieldstone"], seed=seed + 30 + k * 3 + j,
                       sub=1)
    m.box((4.0, -0.8, -6.0), (2.4, 3.0, 1.8), L["fieldstone"])
    S.window(m, (4.0, 0.6, -6.92), (1, 0, 0), (0, 0, -1), 0.9, 1.2, L["door_arch"])
    return m


def an_chullpas(seed, M, L):
    """Burial towers (chullpas): round towers of fitted stone, wider at the top, with a low
    doorway and a domed cap."""
    r = _rng(seed)
    m = Mesh()
    for k, (x, z) in enumerate(((-7.0, 0.0), (2.0, 3.0), (9.0, -2.0))):
        h = r.uniform(9, 13)
        rb = r.uniform(2.0, 2.6)
        m.lathe([(rb, -1.6), (rb * 1.15, h * 0.85), (rb * 1.25, h), (rb * 1.3, h + 0.4)], 12, L["stone_grey"],
                centre=(x, 0, z), u_tiles=4, v_tiles=4)
        S.dome(m, (x, h + 0.4, z), rb * 1.28, "hemi", L["stone_grey"], segments=12)
        S.window(m, (x, 0, z - rb - 0.03), (1, 0, 0), (0, 0, -1), 0.8, 1.0, L["door_arch"])
    return m


def an_rope_bridge(seed, M, L):
    """Rope suspension bridge between two stone pylons: a sagging plank deck, hand ropes, and
    stone ramps at both ends."""
    m = Mesh()
    span = 44.0
    for sx in (-1, 1):
        m.box((sx * span / 2, -1.6, -1.6), (3.0, 12.6, 1.2), L["fieldstone"])
        m.box((sx * span / 2, -1.6, 1.6), (3.0, 12.6, 1.2), L["fieldstone"])
        m.box((sx * span / 2, 9.0, 0.0), (3.0, 1.2, 4.4), L["fieldstone"])
        S.loft(m, [(S.rect(8.0, 4.0, sx * (span / 2 + 5.0), 0), -1.6), (S.rect(6.0, 3.0, sx * (span / 2 + 4.0), 0), 6.0)],
               L["fieldstone"], tile=(2.5, 2.5), cap=True)
    m.quad((-4.0, 0.1, -14.0), (4.0, 0.1, -14.0), (4.0, 0.1, 14.0), (-4.0, 0.1, 14.0), L["water"], normal=(0, 1, 0))
    n = 22
    deck = []
    for k in range(n + 1):
        t = k / n
        x = -span / 2 + span * t
        deck.append(np.array([x, 6.0 - math.sin(math.pi * t) * 2.6, 0.0]))
    for k in range(n):
        p, q = deck[k], deck[k + 1]
        m.quad(p + np.array([0, 0, -1.1]), q + np.array([0, 0, -1.1]), q + np.array([0, 0, 1.1]),
               p + np.array([0, 0, 1.1]), L["planks_grey"], normal=(0, 1, 0), double=True)
        for sz in (-1.1, 1.1):
            m.quad(p + np.array([0, -0.2, sz]), q + np.array([0, -0.2, sz]), q + np.array([0, 0.9, sz]),
                   p + np.array([0, 0.9, sz]), L["planks"], normal=(0, 0, sz), double=True)
    for sz in (-1.0, 1.0):
        hand = [np.array([-span / 2, 10.2, sz * 1.6])] + [p + np.array([0, 1.2, sz * 0.75]) for p in deck[1:-1]] + \
               [np.array([span / 2, 10.2, sz * 1.6])]
        m.tube(hand, [0.09] * len(hand), 4, None, colour=(0.62, 0.52, 0.34, 1))
        for p in deck[1:-1:2]:
            K.beam(m, p + np.array([0, 0, sz * 0.75]), p + np.array([0, 1.2, sz * 0.75]), 0.025, None,
                   (0.62, 0.52, 0.34, 1))
    return m


def an_corral(seed, M, L):
    """Llama corral: a round dry-stone wall, a stone hut with a thatch roof, llamas inside and
    out."""
    r = _rng(seed)
    m = Mesh()
    pts = [(math.cos(a) * 11, math.sin(a) * 9) for a in np.linspace(0.25, 2 * math.pi - 0.25, 20)]
    for a, b in zip(pts[:-1], pts[1:]):
        K.seg_box(m, a, b, 0.7, 2.8, L["fieldstone"], y0=-1.4, tile=(2.5, 2.5))
    g = Mesh()
    S.walls(g, S.rect(5.0, 4.0), 0, 2.4, L["fieldstone"], tile=(2.5, 2.5))
    S.gable_roof(g, 5.0, 4.0, 2.4, 42, L["thatch"], L["fieldstone"], overhang=0.5)
    S.window(g, (0, 0, -2.02), (1, 0, 0), (0, 0, -1), 0.9, 1.6, L["door"])
    K.put(m, g, -15.0, 0.0, 4.0, 0.3)
    cols = [(0.92, 0.9, 0.85, 1), (0.45, 0.32, 0.22, 1), (0.2, 0.18, 0.16, 1), (0.7, 0.55, 0.38, 1)]
    for k in range(10):
        inside = k < 7
        a = r.uniform(0, 2 * math.pi)
        d = r.uniform(1, 7) if inside else r.uniform(13, 18)
        K.animal(m, "llama", math.cos(a) * d, math.sin(a) * d * 0.8, yaw=r.uniform(0, 2 * math.pi), s=1.1,
                 col=cols[k % 4])
    K.beam(m, (-17.5, 0, 6.5), (-17.5, 7.0, 6.5), 0.06, None, (0.4, 0.33, 0.25, 1))
    m.card((-17.5, 5.6, 6.5), (0, 1, 0), (1, 0, 0), 1.6, 1.0, L["flag_prayer"])
    return m


# =============================================================================================
# Atacama

def at_church(seed, M, L):
    """Altiplano church: whitewashed adobe nave with buttresses under a mud-and-straw roof, a
    separate stepped bell tower, a walled atrium."""
    return adobe_church(seed + 5, M, L, side_tower=False, gable="plain", wall=L["adobe_white"], roof=L["thatch"],
                        tower_top="stepped")


def at_salt_hotel(seed, M, L):
    """Hotel built of salt blocks: low white wings with flat roofs and terraces on a crust of
    salt, flags on poles, a painted name board."""
    r = _rng(seed)
    m = Mesh()
    sb = _salt_block()
    K.pond(m, 28, 18, L["salt"], y=0.06, seed=seed)
    for (cx, cz, w, d, h) in ((0, 0, 22, 9, 4.0), (-14, 5, 9, 14, 3.4), (14, 5, 9, 14, 3.4), (0, 9, 8, 6, 6.0)):
        S.walls(m, S.rect(w, d, cx, cz), 0, h, sb, tile=(3, 3))
        S.flat_roof(m, S.rect(w, d, cx, cz), h, None, 0.6, sb, (3, 3))
        m.prism(S.rect(w, d, cx, cz), h, h + 0.6, sb, tile=(3, 0.6), top=False)
    S.facade_openings(m, (-11, 0, -4.52), (1, 0, 0), 22.0, (0, 0, -1), 1, 4.0, L["window"], L["door"],
                      win_size=(1.2, 1.4))
    sg = K.sign("at_salt", "HOSTAL BLANCO", bg="#1a5a8a", fg="#f4f0e8", size=(256, 48))
    S.window(m, (0, 4.7, -4.6), (1, 0, 0), (0, 0, -1), 7.0, 1.3, sg, offset=0.02)
    for k, x in enumerate((-18, -12, 12, 18)):
        K.beam(m, (x, 0, -10), (x, 6.0, -10), 0.06, None, (0.6, 0.6, 0.6, 1))
        m.card((x, 4.8, -10), (0, 1, 0), (1, 0, 0), 1.6, 1.0, L["flag_prayer"] if k % 2 else L["flag_red"])
    return m


def at_geysers(seed, M, L):
    """Geyser field: crusts of white and orange minerals round steaming vents and hot pools,
    tall plumes of steam."""
    r = _rng(seed)
    m = Mesh()
    K.pond(m, 26, 18, L["mineral"], y=0.05, seed=seed)
    for k in range(9):
        x, z = r.uniform(-18, 18), r.uniform(-12, 12)
        g = Mesh()
        if k % 3 == 0:
            K.pond(g, r.uniform(2, 3.5), r.uniform(1.5, 2.5), L["water"], y=0.1, seed=seed + k)
        g.lathe([(1.4, -0.3), (0.9, 0.5), (0.4, 0.7), (0.0, 0.6)], 8, L["salt"])
        K.steam(g, 0, 0, r.uniform(7, 14), r.uniform(4, 6), L["steam"], y=0.4)
        K.put(m, g, x, 0.0, z)
    return m


def at_cardones(seed, M, L):
    """Cardon field: tall columnar cacti with upturned arms among boulders."""
    r = _rng(seed)
    m = Mesh()
    for k in range(15):
        a = r.uniform(0, 2 * math.pi)
        d = math.sqrt(r.uniform(0.02, 1.0)) * 17
        K.column_cactus(m, math.cos(a) * d, math.sin(a) * d * 0.8, r.uniform(5, 9), L["cactus"], r,
                        arms=int(r.integers(1, 5)), r=0.38, curve="cardon")
    for k in range(6):
        FT.boulder(m, (r.uniform(-16, 16), -0.5, r.uniform(-12, 12)), (r.uniform(1, 2.4),) * 3, L["rock_tan"],
                   seed=seed + 60 + k, sub=1)
    return m


def at_observatory(seed, M, L):
    """Observatory on a ridge: white domes on round drums with dark shutter slits, a long
    control building, a mast."""
    r = _rng(seed)
    m = Mesh()
    for k, (x, z, rr) in enumerate(((-14.0, 0.0, 5.5), (0.0, 3.0, 6.5), (14.0, 0.0, 5.0))):
        m.lathe([(rr, -1.6), (rr, 5.0)], 18, L["whitewash"], centre=(x, 0, z), u_tiles=6)
        S.dome(m, (x, 5.0, z), rr * 1.02, "hemi", L["whitewash"], segments=18)
        m.box((x, 5.0, z - rr * 0.4), (1.6, rr * 0.95, rr * 1.2), None, colour=(0.15, 0.15, 0.17, 1))
    m.box((0, -1.0, -12.0), (26.0, 4.6, 7.0), L["concrete"])
    S.facade_openings(m, (-13, 0, -15.52), (1, 0, 0), 26.0, (0, 0, -1), 1, 3.6, L["window"], L["door"])
    K.beam(m, (18.0, -0.5, -10.0), (18.0, 18.0, -10.0), 0.12, None, (0.7, 0.7, 0.72, 1))
    return m


def at_saltpeter(seed, M, L):
    """Ruined saltpeter works: a tall brick chimney, roofless sheds of rusted iron frames,
    an embankment with ore wagons."""
    r = _rng(seed)
    m = Mesh()
    m.lathe([(2.0, -1.6), (1.3, 24.0), (1.5, 24.4), (1.3, 25.0)], 12, L["brick"], u_tiles=5, v_tiles=10)
    for k in range(3):
        cx = -16.0 + k * 11.0
        for i in range(4):
            for sz in (-1, 1):
                K.beam(m, (cx - 4.5 + i * 3.0, -0.5, sz * 4.0), (cx - 4.5 + i * 3.0, 6.0, sz * 4.0), 0.14, None,
                       (0.42, 0.25, 0.15, 1))
            K.beam(m, (cx - 4.5 + i * 3.0, 6.0, -4.0), (cx - 4.5 + i * 3.0, 7.6, 0.0), 0.1, None, (0.42, 0.25, 0.15, 1))
            K.beam(m, (cx - 4.5 + i * 3.0, 6.0, 4.0), (cx - 4.5 + i * 3.0, 7.6, 0.0), 0.1, None, (0.42, 0.25, 0.15, 1))
        if k != 1:
            m.tiled_quad(np.array([cx - 4.5, 0.0, -4.05]), np.array([9.0, 0, 0]), np.array([0, 4.0 + k, 0]),
                         L["corr_rust"], tile=(3, 3), normal=(0, 0, -1))
    m.box((0, -1.6, -11.0), (44.0, 3.2, 4.0), L["rock_tan"])
    for k in range(4):
        m.box((-12 + k * 6.0, 1.8, -11.0), (3.6, 1.6, 2.2), L["corr_rust"])
    return m


# =============================================================================================
# Patagonia

def pa_estancia(seed, M, L):
    """Estancia: the main house with its corrugated roof, a windpump, red-roofed sheds, a wire
    paddock fence."""
    from . import more as MO
    r = _rng(seed)
    m = Mesh()
    MM = MO.M_()
    K.put(m, MO.estancia(seed + 3, MM), 0.0, 0.0, 0.0)
    K.put(m, MO.windpump(seed + 1, MM), 14.0, 0.0, 6.0, 0.0, 1.6)
    for k in range(2):
        g = Mesh()
        S.house(g, 12.0, 7.0, 1, 3.4, L["corr_red"], "gable", L["roof_metal"], 20, win_mat=None)
        K.put(m, g, -16.0 - k * 4.0, 0.0, 8.0 + k * 10.0, 0.3)
    return m


def pa_shearing_shed(seed, M, L):
    """Shearing shed: a long red iron shed with a white-trimmed gable roof, pens and sheep."""
    r = _rng(seed)
    m = Mesh()
    W, D = r.uniform(38, 44), 15.0
    S.walls(m, S.rect(W, D), 0, 5.0, L["corr_red"], tile=(3, 3))
    S.gable_roof(m, W, D, 5.0, 22, L["roof_metal"], L["corr_red"], overhang=0.5)
    m.box((0, 5.0, -D / 2 - 0.1), (W + 1.0, 0.25, 0.1), None, colour=(0.95, 0.95, 0.92, 1))
    for k in range(4):
        S.window(m, (-W / 2 + W * (k + 0.5) / 4, 0, -D / 2 - 0.02), (1, 0, 0), (0, 0, -1), 3.2, 3.6, L["planks_white"])
    for k in range(20):
        K.animal(m, "cow", r.uniform(-W / 2, W / 2), -D / 2 - r.uniform(4, 12), yaw=r.uniform(0, 2 * math.pi), s=0.62,
                 col=(0.9, 0.88, 0.82, 1))
    S.picket_fence(m, [np.array([-W / 2, 0, -D / 2 - 14]), np.array([W / 2, 0, -D / 2 - 14])], 1.2, L["planks_grey"])
    return m


def pa_shingle_church(seed, M, L):
    """Wooden church of the southern islands: shingled walls painted bright, a portico of
    arches on posts, a tall front tower of stacked stages under a slender spire."""
    r = _rng(seed)
    m = Mesh()
    tint = [(1.0, 0.85, 0.35), (0.55, 0.75, 1.0), (1.0, 0.7, 0.6)][seed % 3]
    W, D, H = 12.0, r.uniform(24, 28), 7.0
    wall = L["roof_shingle"]
    S.walls(m, S.rect(W, D), 0, H, wall, tile=(2, 2), tint=tint)
    S.gable_roof(m, W, D, H, 32, L["roof_metal"], wall, overhang=0.5, ridge_x=False, gable_tint=tint)
    for side in (-1, 1):
        for k in range(5):
            S.window(m, (side * W / 2, 2.2, -D / 2 + D * (k + 0.5) / 5), (0, 0, -side), (side, 0, 0), 1.0, 2.2,
                     L["window_arch"])
    for k in range(6):
        x = -W / 2 + W * k / 5
        S.column(m, (x, 0, -D / 2 - 3.0), 4.0, 0.2, L["planks_white"], sides=6)
    m.box((0, 4.0, -D / 2 - 1.5), (W + 0.4, 0.6, 3.4), L["planks_white"])
    y = H + 2.0
    for k, w in enumerate((5.4, 4.2, 3.2)):
        S.walls(m, S.rect(w, w, 0, -D / 2 + 2.8), y, y + 3.2, wall, tile=(2, 2), plinth=0.0, tint=tint)
        m.prism(S.rect(w + 0.6, w + 0.6, 0, -D / 2 + 2.8), y + 3.2, y + 3.5, L["planks_white"], tile=(2, 0.3), top=True)
        for j in range(4):
            a = j * math.pi / 2
            out = np.array([math.sin(a), 0, -math.cos(a)])
            right = np.array([math.cos(a), 0, math.sin(a)])
            S.window(m, np.array([0, y + 0.8, -D / 2 + 2.8]) + out * w / 2, right, out, 0.8, 1.6, L["window_arch"])
        y += 3.5
    K.tent_spire(m, (0, 0, -D / 2 + 2.8), 1.8, y, r.uniform(8, 10), L["roof_metal"], n=8)
    return m


def pa_lighthouse(seed, M, L):
    m = Mesh()
    K.lighthouse(m, 17.0 + seed % 3, 2.6, 1.9, L["whitewash"], (0.78, 0.16, 0.12), band_n=3, glass=None,
                 cap_mat=None, house=(L["planks_white"], L["roof_red"]))
    return m


def pa_spires(seed, M, L):
    """Granite spires: three sheer needles of grey rock above a talus of boulders."""
    r = _rng(seed)
    m = Mesh()
    for k, (x, z, h, w) in enumerate(((-12.0, 4.0, r.uniform(48, 60), 9.0), (2.0, 0.0, r.uniform(62, 76), 11.0),
                                      (15.0, 6.0, r.uniform(40, 52), 8.0))):
        rings = []
        n = 7
        for j in range(7):
            t = j / 6
            rad = w * (1 - 0.85 * t ** 1.3)
            pts = [(x + math.cos(2 * math.pi * i / n + j * 0.3) * rad * (0.8 + 0.3 * r.random()),
                    z + math.sin(2 * math.pi * i / n + j * 0.3) * rad * (0.8 + 0.3 * r.random())) for i in range(n)]
            rings.append((pts, -4.0 + (h + 4.0) * t))
        S.loft(m, rings, L["rock_grey"], tile=(6, 6), cap=True)
    for k in range(10):
        FT.boulder(m, (r.uniform(-24, 24), -1.0, r.uniform(-10, 14)), (r.uniform(2, 5),) * 3, L["rock_grey"],
                   seed=seed + 40 + k, sub=1)
    return m


def pa_guanacos(seed, M, L):
    """Guanaco herd grazing by a wire fence, a lone tin shelter hut."""
    r = _rng(seed)
    m = Mesh()
    for k in range(11):
        K.animal(m, "llama", r.uniform(-18, 18), r.uniform(-10, 10), yaw=r.uniform(0, 2 * math.pi),
                 s=r.uniform(1.05, 1.2), col=(0.66, 0.46, 0.28, 1))
    for i in range(12):
        x = -24 + i * 4.4
        K.beam(m, (x, -0.3, 13.0), (x, 1.3, 13.0), 0.05, None, (0.4, 0.33, 0.25, 1))
    for y in (0.5, 0.9, 1.2):
        K.beam(m, (-24, y, 13.0), (24.4, y, 13.0), 0.01, None, (0.6, 0.6, 0.6, 1))
    g = Mesh()
    S.house(g, 5.0, 4.0, 1, 2.6, L["corrugated"], "shed", L["corr_rust"], 14, win_mat=None)
    K.put(m, g, 18.0, 0.0, 16.0, 0.4)
    return m


# =============================================================================================
# USA

def us_elevator(seed, M, L):
    """Country grain elevator: a tall iron-clad elevator with a head house, a row of round
    bins, a railway siding and a made-up town name."""
    r = _rng(seed)
    m = Mesh()
    H = r.uniform(26, 30)
    m.box((0, -1.6, 0), (10.0, H + 1.6, 12.0), L["corrugated"], tile=(3, 3))
    S.gable_roof(m, 10.0, 12.0, H, 30, L["roof_metal"], L["corrugated"], overhang=0.3, ridge_x=False)
    m.box((0, H + 1.6, 0), (4.0, 4.2, 4.0), L["corrugated"])
    S.gable_roof(m, 4.0, 4.0, H + 5.8, 30, L["roof_metal"], L["corrugated"], overhang=0.2)
    name = ["MILLBROOK", "CEDAR FLATS", "PRAIRIE VIEW"][seed % 3]
    sg = K.sign("us_elev_%d" % (seed % 3), name, bg="#d8d8d4", fg="#2a2a2a", size=(256, 40))
    S.window(m, (0, H - 4.6, -6.02), (1, 0, 0), (0, 0, -1), 9.4, 1.6, sg, offset=0.0)
    for k in range(4):
        m.lathe([(3.0, -1.6), (3.0, H * 0.6)], 14, L["corrugated"], centre=(9.0 + k * 6.2, 0, 1.0), u_tiles=6)
        m.lathe([(3.1, H * 0.6), (0.4, H * 0.6 + 2.2)], 14, L["roof_metal"], centre=(9.0 + k * 6.2, 0, 1.0))
    for sz in (-9.0, -7.6):
        m.box((8.0, 0.0, sz), (60.0, 0.18, 0.12), None, colour=(0.3, 0.28, 0.26, 1))
    k = Mesh()
    k.extend(m, None, (-10.0, 0, 0))
    return k


def us_red_barn(seed, M, L):
    """Dairy farm: a big red gambrel barn with white trim and cross-braced doors, two tall
    silos with domed caps, a fenced yard."""
    r = _rng(seed)
    m = Mesh()
    W, D, H = r.uniform(14, 16), r.uniform(24, 28), 5.0
    S.walls(m, S.rect(W, D), 0, H, L["planks_red"], tile=(3, 3))
    h1, h2 = 3.6, 2.4
    prof = [(-W / 2 - 0.4, H - 0.2), (-W * 0.3, H + h1), (0.0, H + h1 + h2), (W * 0.3, H + h1), (W / 2 + 0.4, H - 0.2)]
    for i in range(4):
        (xa, ya), (xb, yb) = prof[i], prof[i + 1]
        nrm = np.array([-(yb - ya), xb - xa, 0.0])
        m.tiled_quad(np.array([xa, ya, -D / 2 - 0.4]), np.array([xb - xa, yb - ya, 0]), np.array([0, 0, D + 0.8]),
                     L["roof_metal"], tile=(2, 2), normal=tuple(nrm / np.linalg.norm(nrm)))
    for sz, nz_ in ((-D / 2, -1), (D / 2, 1)):
        pts = [np.array([x, y, sz]) for x, y in [(-W / 2, H), (-W * 0.3, H + h1), (0, H + h1 + h2), (W * 0.3, H + h1),
                                                 (W / 2, H)]]
        m.poly(pts if nz_ < 0 else pts[::-1], [(0, 256), (60, 100), (128, 0), (196, 100), (256, 256)] if nz_ < 0 else
               [(256, 256), (196, 100), (128, 0), (60, 100), (0, 256)], L["planks_red"], normal=(0, 0, nz_))
    for sz in (-1, 1):
        z = sz * (D / 2 + 0.03)
        S.window(m, (0, 0, z), (sz * -1, 0, 0) if sz > 0 else (1, 0, 0), (0, 0, sz), 4.2, 4.0, L["planks_white"])
        K.beam(m, (-2.0, 0.1, z + sz * 0.06), (2.0, 3.9, z + sz * 0.06), 0.06, None, (0.6, 0.15, 0.12, 1))
        K.beam(m, (2.0, 0.1, z + sz * 0.06), (-2.0, 3.9, z + sz * 0.06), 0.06, None, (0.6, 0.15, 0.12, 1))
    for k in range(2):
        x = W / 2 + 4.0 + k * 6.6
        m.lathe([(3.0, -1.6), (3.0, 20.0)], 14, L["concrete"], centre=(x, 0, D * 0.25), u_tiles=6, v_tiles=6)
        S.dome(m, (x, 20.0, D * 0.25), 3.05, "hemi", L["roof_metal"], segments=14)
    S.picket_fence(m, [np.array([-W / 2 - 10, 0, -D / 2 - 12]), np.array([W / 2 + 14, 0, -D / 2 - 12])], 1.3,
                   L["planks_white"])
    return m


def us_wind_farm(seed, M, L):
    """Three wind turbines on tall white towers, rotors frozen at different angles."""
    r = _rng(seed)
    m = Mesh()
    for k, x in enumerate((-40.0, 0.0, 40.0)):
        H = r.uniform(52, 58)
        z = r.uniform(-4, 4)
        m.lathe([(2.2, -3.0), (1.3, H)], 12, None, centre=(x, 0, z), colour=(0.94, 0.94, 0.93, 1))
        m.box((x, H, z + 1.0), (2.6, 2.6, 7.0), None, colour=(0.94, 0.94, 0.93, 1))
        hub = np.array([x, H + 1.3, z - 2.8])
        g = Mesh()
        g.lathe([(1.0, 0.0), (0.0, 1.6)], 10, None, colour=(0.94, 0.94, 0.93, 1))
        m.extend(g, K.rot_x(-math.pi / 2), hub)
        a0 = r.uniform(0, 2 * math.pi / 3)
        for j in range(3):
            b = Mesh()
            b.quad((-0.9, 0.8, 0), (0.9, 0.8, 0), (0.25, 26.0, 0), (-0.15, 26.0, 0), None, normal=(0, 0, -1),
                   colour=(0.95, 0.95, 0.94, 1), double=True)
            m.extend(b, K.rot_z(a0 + j * 2 * math.pi / 3), hub)
    return m


def us_motel(seed, M, L):
    """Roadside motel: an L of single-storey rooms with doors in a row, an office, and a tall
    sign on a pole with a made-up name and an arrow."""
    r = _rng(seed)
    m = Mesh()
    tint = [(1.0, 0.86, 0.7), (0.8, 0.95, 0.9), (1.0, 0.8, 0.8)][seed % 3]
    for (cx, cz, w, d) in ((0, 6, 34, 8), (-13, -6, 8, 16)):
        S.walls(m, S.rect(w, d, cx, cz), 0, 3.2, L["whitewash"], tile=(3, 3), tint=tint)
        S.flat_roof(m, S.rect(w + 1.6, d + 1.6, cx, cz), 3.2, None, 0.3, L["whitewash"], (3, 3))
    for k in range(10):
        x = -15 + k * 3.3
        S.window(m, (x, 0, 1.98), (1, 0, 0), (0, 0, -1), 1.0, 2.1, L["door"])
        S.window(m, (x + 1.3, 1.0, 1.98), (1, 0, 0), (0, 0, -1), 1.0, 1.0, L["window"])
    name = ["DESERT ROSE MOTEL", "BLUE MESA MOTEL", "SUNDOWN MOTOR INN"][seed % 3]
    sg = K.sign("us_motel_%d" % (seed % 3), name, "VACANCY", bg=["#1a6a6a", "#2a3a8a", "#8a2a3a"][seed % 3],
                fg="#f8e8a8", size=(256, 96), border="#f0f0e8")
    x0, z0 = 10.0, -10.0
    K.beam(m, (x0, -0.5, z0), (x0, 11.0, z0), 0.25, None, (0.7, 0.7, 0.72, 1), sides=8)
    m.box((x0, 9.0, z0), (8.0, 4.0, 0.5), None, colour=(0.2, 0.2, 0.22, 1))
    S.window(m, (x0, 9.1, z0 - 0.27), (1, 0, 0), (0, 0, -1), 7.8, 3.8, sg, offset=0.0)
    S.window(m, (x0, 9.1, z0 + 0.27), (-1, 0, 0), (0, 0, 1), 7.8, 3.8, sg, offset=0.0)
    m.box((x0 - 2.0, 7.4, z0), (5.0, 1.0, 0.4), None, colour=(0.95, 0.75, 0.2, 1))
    m.lathe([(0.8, 0.0), (0.0, 1.2)], 4, None, centre=(x0 - 4.8, 7.4, z0), colour=(0.95, 0.75, 0.2, 1))
    return m


def us_round_barn(seed, M, L):
    """Round barn: a tall drum of red boards under a conical roof with a cupola, a silo."""
    r = _rng(seed)
    m = Mesh()
    R = r.uniform(10, 11.5)
    m.lathe([(R, -1.6), (R, 7.0)], 24, L["planks_red"], u_tiles=12, v_tiles=3)
    m.lathe([(R + 0.8, 6.8), (R * 0.55, 11.5), (2.0, 13.2)], 24, L["roof_shingle"], u_tiles=16, v_tiles=3)
    m.lathe([(2.0, 13.0), (2.0, 15.0)], 10, L["planks_white"], u_tiles=4)
    S.cone_roof(m, 2.0, 15.0, 2.0, L["roof_metal"], segments=10, overhang=0.3)
    for k in range(10):
        a = 2 * math.pi * k / 10
        out = np.array([math.cos(a), 0, math.sin(a)])
        right = np.array([-math.sin(a), 0, math.cos(a)])
        S.window(m, out * (R + 0.03) + np.array([0, 4.2, 0]), right, out, 0.9, 1.3, L["window"])
    S.window(m, (0, 0, -R - 0.03), (1, 0, 0), (0, 0, -1), 4.0, 4.2, L["planks_white"])
    m.lathe([(3.0, -1.6), (3.0, 18.0)], 14, L["concrete"], centre=(R + 4.0, 0, 3.0), u_tiles=6, v_tiles=6)
    S.dome(m, (R + 4.0, 18.0, 3.0), 3.05, "hemi", L["roof_metal"], segments=14)
    return m


def us_ghost_town(seed, M, L):
    """Ghost town main street: false-front board buildings with painted names, a covered
    boardwalk, a small water tank on legs."""
    r = _rng(seed)
    m = Mesh()
    names = [("SALOON", "#6a2a1a"), ("GENERAL STORE", "#2a3a4a"), ("ASSAY OFFICE", "#3a4a2a"), ("HOTEL", "#5a3a5a"),
             ("LIVERY", "#4a3a2a")]
    x = -20.0
    for k, (nm, bg) in enumerate(names):
        w = r.uniform(7, 9)
        h = r.uniform(4.0, 7.0)
        g = Mesh()
        S.walls(g, S.rect(w, 10.0), 0, h, L["planks_grey"], tile=(3, 3))
        S.gable_roof(g, w, 10.0, h, 25, L["roof_metal"], L["planks_grey"], overhang=0.2, ridge_x=False)
        g.box((0, 0, -5.05), (w, h + 2.6, 0.12), L["planks_grey"])
        sg = K.sign("us_ghost_%d" % k, nm, bg="#d8ccb0", fg=bg, size=(256, 40))
        S.window(g, (0, h + 0.6, -5.12), (1, 0, 0), (0, 0, -1), w * 0.85, 1.4, sg, offset=0.0)
        S.window(g, (-w * 0.25, 0, -5.12), (1, 0, 0), (0, 0, -1), 1.3, 2.4, L["door"])
        S.window(g, (w * 0.22, 1.0, -5.12), (1, 0, 0), (0, 0, -1), 1.6, 1.6, L["window"])
        for j in range(3):
            K.beam(g, (-w / 2 + w * j / 2, 0, -7.4), (-w / 2 + w * j / 2, 3.0, -7.4), 0.08, None, (0.4, 0.34, 0.27, 1))
        g.quad((-w / 2, 3.0, -7.6), (w / 2, 3.0, -7.6), (w / 2, 3.3, -5.1), (-w / 2, 3.3, -5.1), L["planks_grey"],
               normal=(0, 1, -0.1), double=True)
        g.box((0, -0.4, -6.3), (w, 0.7, 2.6), L["planks_grey"])
        K.put(m, g, x + w / 2, 0.0, 0.0)
        x += w + r.uniform(0.5, 2.5)
    t = Mesh()
    K.lattice_tower(t, 5.0, 1.2, 1.0, None, (0.4, 0.33, 0.25, 1), r=0.1, sections=2)
    t.lathe([(1.8, 5.2), (1.8, 7.6)], 12, L["planks"])
    t.lathe([(1.9, 7.6), (0.0, 8.6)], 12, L["roof_metal"])
    K.put(m, t, x + 5.0, 0.0, 6.0)
    k2 = Mesh()
    k2.extend(m, None, (-(x - 20.0) / 2 - 2.0, 0, 0))
    return k2


def us_rock_arch(seed, M, L):
    m = Mesh()
    K.rock_arch(m, 26.0, 22.0, 4.8, L["rock_red"], seed=seed)
    return m


def us_saguaros(seed, M, L):
    r = _rng(seed)
    m = Mesh()
    for k in range(16):
        a = r.uniform(0, 2 * math.pi)
        d = math.sqrt(r.uniform(0.02, 1.0)) * 18
        K.column_cactus(m, math.cos(a) * d, math.sin(a) * d * 0.8, r.uniform(7, 12), L["cactus"], r,
                        arms=int(r.integers(0, 4)), r=0.42, curve="saguaro")
    for k in range(5):
        FT.boulder(m, (r.uniform(-16, 16), -0.5, r.uniform(-12, 12)), (r.uniform(1, 2.2),) * 3, L["rock_red"],
                   seed=seed + 70 + k, sub=1)
    return m


def us_mission(seed, M, L):
    return adobe_church(seed, M, L, side_tower=False, gable="stepped", wall=L["adobe"], roof=L["roof_tiles"])


def us_radio_dish(seed, M, L):
    """Radio telescope: a great white dish on a turning mount and pedestal, a low control
    building."""
    r = _rng(seed)
    m = Mesh()
    m.box((0, -1.6, 0), (6.0, 9.6, 6.0), L["concrete"])
    m.box((0, 8.0, 0), (8.0, 4.0, 4.0), None, colour=(0.9, 0.9, 0.9, 1))
    dish = Mesh()
    Rd = r.uniform(13, 15)
    prof = [(0.5, 0.0)] + [(Rd * t, (Rd * t) ** 2 / (4 * Rd * 0.45)) for t in np.linspace(0.15, 1.0, 7)]
    dish.lathe(prof, 24, None, colour=(0.93, 0.93, 0.92, 1))
    dish.lathe([(p[0] * 0.995, p[1] - 0.05) for p in prof[::-1]], 24, None, colour=(0.7, 0.7, 0.72, 1))
    for k in range(4):
        a = k * math.pi / 2 + math.pi / 4
        K.beam(dish, (math.cos(a) * Rd * 0.9, Rd * 0.45, math.sin(a) * Rd * 0.9), (0, Rd * 0.9, 0), 0.12, None,
               (0.85, 0.85, 0.85, 1))
    dish.box((0, Rd * 0.9, 0), (1.2, 1.2, 1.2), None, colour=(0.8, 0.8, 0.8, 1))
    tilt = math.radians(r.uniform(35, 55))
    m.extend(dish, K.rot_x(-tilt), (0, 12.5, 0))
    g = Mesh()
    S.house(g, 16.0, 7.0, 1, 3.4, L["whitewash"], "flat", None, win_mat=L["window"], door_mat=L["door"],
            windows_back=False)
    K.put(m, g, 18.0, 0.0, 8.0)
    return m


def us_covered_bridge(seed, M, L):
    """Covered bridge: a red board tunnel under a gable roof on stone abutments over a stream."""
    r = _rng(seed)
    m = Mesh()
    Lb, W, H = r.uniform(30, 36), 6.0, 4.6
    m.quad((-3.5, 0.1, -10.0), (3.5, 0.1, -10.0), (3.5, 0.1, 12.0), (-3.5, 0.1, 12.0), L["water"], normal=(0, 1, 0))
    for sx in (-1, 1):
        m.box((sx * (Lb / 2 - 2.0), -1.6, 0), (4.0, 4.4, W + 2.0), L["fieldstone"])
    m.box((0, 2.6, 0), (Lb, 0.4, W), L["planks_grey"])
    for sz in (-1, 1):
        m.box((0, 3.0, sz * (W / 2)), (Lb, H, 0.15), L["planks_red"])
        for k in range(6):
            S.window(m, (-Lb / 2 + Lb * (k + 0.5) / 6, 4.6, sz * (W / 2 + 0.08)), (-sz, 0, 0) if sz > 0 else (1, 0, 0),
                     (0, 0, sz), 1.2, 0.8, L["window"])
    S.gable_roof(m, Lb + 1.0, W + 0.6, 3.0 + H, 35, L["roof_shingle"], L["planks_red"], overhang=0.4)
    for sx in (-1, 1):
        g = Mesh()
        g.box((0, 3.0, 0), (0.2, H, W), L["planks_red"])
        m.extend(g, None, (sx * Lb / 2, 0, 0))
        m.box((sx * (Lb / 2 + 0.11), 3.0, 0), (0.02, H - 0.6, W - 1.6), None, colour=(0.06, 0.05, 0.05, 1))
    return m


def us_grist_mill(seed, M, L):
    """Grist mill: a three-storey stone mill under a shingle gable roof, a big wooden water
    wheel fed by a flume, a mill pond."""
    r = _rng(seed)
    m = Mesh()
    W, D = 12.0, 10.0
    S.house(m, W, D, 3, 3.2, L["rubble"], "gable", L["roof_shingle"], 38, win_mat=L["shutters"], door_mat=L["door"],
            ridge_x=True)
    pd = Mesh()
    K.pond(pd, 10, 6, L["water"], rim_mat=L["mud"], y=0.08, seed=seed)
    K.put(m, pd, W / 2 + 7.0, 0.0, 13.0)
    wheel = Mesh()
    Rw = 4.5
    for side in (-0.9, 0.9):
        pts = [np.array([math.cos(a) * Rw, math.sin(a) * Rw, side]) for a in np.linspace(0, 2 * math.pi, 25)]
        wheel.tube(pts, [0.18] * 25, 5, None, colour=(0.36, 0.28, 0.2, 1))
        for k in range(8):
            a = 2 * math.pi * k / 8
            K.beam(wheel, (0, 0, side), (math.cos(a) * Rw, math.sin(a) * Rw, side), 0.1, None, (0.36, 0.28, 0.2, 1))
    for k in range(16):
        a = 2 * math.pi * k / 16
        wheel.box((math.cos(a) * Rw, math.sin(a) * Rw - 0.4, 0), (0.12, 0.8, 1.9), None, colour=(0.32, 0.25, 0.18, 1))
    m.extend(wheel, K.rot_y(math.pi / 2), (W / 2 + 1.2, Rw - 0.6, 0.0))
    m.box((W / 2 + 1.2, 8.6, 6.0), (1.2, 0.6, 12.0), L["planks"])
    k2 = Mesh()
    k2.extend(m, None, (0, 0, 6.0))
    return k2


def us_fire_lookout(seed, M, L):
    from .lm_eurasia import fire_tower
    return fire_tower(seed, M, L, steel=True)
