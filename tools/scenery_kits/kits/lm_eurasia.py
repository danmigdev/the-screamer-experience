"""Round 3 landmarks of Russia, India, southern Italy / Mediterranean and China: builders
(seed, M, L) -> Mesh, M the kit's materials, L the shared landmark materials (lm_common.L_()).
Generic styles only, original procedural geometry; signs carry made-up text. Front at -z."""

import math

import numpy as np

from .. import shells as S
from .. import features as FT
from ..geom import Mesh
from . import lm_common as K


def _rng(seed):
    return np.random.default_rng(seed)


# =============================================================================================
# Russia

def ru_monastery(seed, M, L):
    """Walled monastery in the kremlin manner: crenellated walls with round or square corner
    towers under tent roofs, a gate tower with a tent spire, a five-domed church inside."""
    from . import russia as RU
    r = _rng(seed)
    m = Mesh()
    W, D, H = r.uniform(40, 46), r.uniform(32, 36), r.uniform(6.0, 7.0)
    white = seed % 2 == 0
    wall = M["whitewash"] if white else M["brick"]
    tr, th = 3.0, H * 1.7
    K.fort(m, W, D, H, wall, tower="round" if white else "square", crown="box" if white else "fork", tower_h=th,
           tower_r=tr, gate_mat=M["church_door"])
    roof = M["roof_green"] if white else M["roof_shingle"]
    for x, z in ((-W / 2, -D / 2), (W / 2, -D / 2), (W / 2, D / 2), (-W / 2, D / 2)):
        K.tent_spire(m, (x, 0, z), tr * 1.05, th + 0.9, tr * 2.6, roof, n=8 if white else 4,
                     finial_col=(0.85, 0.68, 0.25))
    gw = 6.0
    S.walls(m, S.rect(gw, gw, 0, -D / 2), H + 1.6, H + 9.0, wall, tile=(3, 3), plinth=0.0)
    for k in range(4):
        a = k * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        S.window(m, np.array([0, H + 5.0, -D / 2]) + out * gw / 2, right, out, 1.0, 2.0, M["church_win"])
    K.tent_spire(m, (0, 0, -D / 2), gw * 0.62, H + 9.0, 9.0, roof, n=8)
    tip = S.dome(m, (0, H + 17.5, -D / 2), 0.9, "onion", M["dome_gold"], segments=10, u_tiles=2)
    S.orthodox_cross(m, (0, tip - 0.05, -D / 2), 1.6)
    ch = RU.church(seed * 3 + 2, M, five=True, dome_mat=[M["dome_gold"], M["dome_blue"], M["dome_stars"]][seed % 3])
    K.put(m, ch, 0.0, 0.0, 5.0, 0.0, 1.15)
    return m


def ru_windmill(seed, M, L):
    """Wooden smock windmill: a tapered octagonal body of boards on a stone plinth, a gallery,
    a turning cap and four lattice sails."""
    r = _rng(seed)
    m = Mesh()
    Hb = r.uniform(9.0, 11.0)
    m.prism(S.polygon_ring(8, 4.6, math.pi / 8), -1.6, 1.4, L["fieldstone"], tile=(2.5, 2.5), top=True)
    S.loft(m, [(S.polygon_ring(8, 4.2, math.pi / 8), 1.4), (S.polygon_ring(8, 2.6, math.pi / 8), 1.4 + Hb)],
           M["planks"], tile=(2.5, 2.5))
    gy = 1.4 + Hb * 0.35
    m.prism(S.polygon_ring(8, 5.2, math.pi / 8), gy, gy + 0.25, M["planks"], tile=(2, 2), top=True, bottom=True)
    for k in range(8):
        a = 2 * math.pi * k / 8
        K.beam(m, (math.cos(a) * 5.1, gy + 0.25, math.sin(a) * 5.1), (math.cos(a) * 5.1, gy + 1.2, math.sin(a) * 5.1),
               0.06, None, (0.35, 0.28, 0.2, 1))
    for k in range(2):
        y = 1.5 + k * 4.5
        ap = (4.2 + (2.6 - 4.2) * (y + 0.8 - 1.4) / Hb) * 0.924
        S.window(m, (0, y, -ap - 0.03), (1, 0, 0), (0, 0, -1), 0.9, 1.6 if k == 0 else 1.0,
                 L["door"] if k == 0 else M["window"])
    top = 1.4 + Hb
    S.gable_roof(m, 4.2, 5.4, top, 42, M["roof_shingle"], M["planks"], overhang=0.3, ridge_x=False)
    hub = np.array([0.0, top + 1.0, -3.2])
    K.beam(m, hub + np.array([0, 0, 1.0]), hub, 0.3, None, (0.3, 0.24, 0.18, 1), sides=6)
    a0 = r.uniform(0, math.pi / 2)
    for k in range(4):
        sail = Mesh()
        Ls = r.uniform(8.0, 9.0)
        sail.box((0, 0, 0), (0.28, Ls, 0.22), None, colour=(0.38, 0.3, 0.22, 1))
        sail.tiled_quad(np.array([0.2, 1.6, -0.1]), np.array([1.7, 0, 0]), np.array([0, Ls - 1.8, 0]), L["planks_grey"],
                        tile=(1.7, 2.0), normal=(0, 0, -1))
        sail.tiled_quad(np.array([1.9, 1.6, 0.0]), np.array([-1.7, 0, 0]), np.array([0, Ls - 1.8, 0]), L["planks_grey"],
                        tile=(1.7, 2.0), normal=(0, 0, 1))
        for j in range(5):
            sail.box((0.95, 1.6 + j * (Ls - 1.8) / 4, -0.15), (1.9, 0.08, 0.08), None, colour=(0.38, 0.3, 0.22, 1))
        m.extend(sail, K.rot_z(a0 + k * math.pi / 2), hub)
    return m


def fire_tower(seed, M, L, steel=False):
    """Fire lookout: a braced lattice tower (timber or steel) with a glazed cab under a hipped
    roof."""
    r = _rng(seed)
    m = Mesh()
    H = r.uniform(24, 30)
    col = (0.62, 0.63, 0.64, 1) if steel else (0.44, 0.35, 0.26, 1)
    K.lattice_tower(m, H, 3.4, 1.5, None, col, r=0.12 if steel else 0.17, sections=6,
                    cab=(3.6, 2.6, M.get("roof_shingle", L["roof_metal"]) if not steel else L["roof_metal"],
                         L["planks"] if not steel else L["planks_white"], L["window"]))
    # zigzag stair flights inside the legs
    for k in range(6):
        y0, y1 = H * k / 6, H * (k + 1) / 6
        sx = 1 if k % 2 else -1
        K.beam(m, (sx * 1.2, y0, -1.0), (-sx * 1.2, y1, -1.0), 0.07, None, col)
    return m


def ru_mosaic_stop(seed, M, L):
    """Monumental concrete bus stop of the 1970s manner: a mosaic wall, a cantilevered wave
    roof, a bench and a tall pylon with a mosaic band and a made-up village name."""
    r = _rng(seed)
    m = Mesh()
    W = r.uniform(11, 13)
    m.box((0, -0.6, 0), (W + 2, 0.9, 6.0), L["concrete"])
    m.box((0, 0.3, 1.4), (W, 5.2, 0.5), L["concrete"])
    m.tiled_quad(np.array([-W / 2, 0.3, 1.14]), np.array([W, 0, 0]), np.array([0, 5.2, 0]), L["mosaic"], tile=(4, 4),
                 normal=(0, 0, -1))
    m.tiled_quad(np.array([W / 2, 0.3, 1.66]), np.array([-W, 0, 0]), np.array([0, 5.2, 0]), L["mosaic"], tile=(4, 4),
                 normal=(0, 0, 1))
    for k in range(6):
        x0, x1 = -W / 2 - 0.5 + (W + 1) * k / 6, -W / 2 - 0.5 + (W + 1) * (k + 1) / 6
        y0 = 5.5 + 0.7 * math.sin(k * 1.1)
        y1 = 5.5 + 0.7 * math.sin((k + 1) * 1.1)
        m.quad((x0, y0, -2.6), (x1, y1, -2.6), (x1, y1 + 0.1, 1.8), (x0, y0 + 0.1, 1.8), L["concrete"], normal=(0, 1, 0),
               double=True)
        m.quad((x0, y0 - 0.35, -2.6), (x1, y1 - 0.35, -2.6), (x1, y1, -2.6), (x0, y0, -2.6), L["concrete"],
               normal=(0, 0, -1))
    m.box((0, 0.3, 0.6), (W * 0.7, 0.45, 0.6), L["planks"])
    px = W / 2 + 2.5
    m.box((px, 0.0, 0.5), (1.6, 13.0, 1.0), L["concrete"])
    m.tiled_quad(np.array([px - 0.8, 7.0, -0.02]), np.array([1.6, 0, 0]), np.array([0, 5.0, 0]), L["mosaic"],
                 tile=(1.6, 2.5), normal=(0, 0, -1))
    sg = K.sign("ru_stop_%d" % (seed % 3), ["ЗАРЕЧНАЯ", "ЛЕСНАЯ", "ПОЛЕВАЯ"][seed % 3], bg="#f2f0ea", fg="#1a3a7a",
                size=(256, 48))
    S.window(m, (px, 13.3, 0.0), (0, 0, 1), (1, 0, 0), 2.4, 1.0, sg, offset=0.85)
    S.window(m, (px, 13.3, 1.0), (0, 0, -1), (-1, 0, 0), 2.4, 1.0, sg, offset=0.85)
    m.box((px, 13.0, 0.5), (1.9, 1.6, 1.2), L["concrete"])
    return m


def ru_birch_chapel(seed, M, L):
    """Small log chapel with a steep shingle roof, a porch and an onion on a tented cupola
    (birches around it are its companions)."""
    r = _rng(seed)
    m = Mesh()
    W, D, H = 5.0, 7.5, r.uniform(3.2, 3.8)
    S.walls(m, S.rect(W, D), 0, H, M["logs_dark"], tile=(3, 2.4), lo=0.75)
    top = S.gable_roof(m, W, D, H, 52, M["roof_shingle"], M["planks"], overhang=0.4, ridge_x=False)
    m.prism(S.polygon_ring(8, 1.0, math.pi / 8), top - 1.4, top + 1.6, M["logs_dark"], tile=(2, 2), top=False,
            colour=(1, 1, 1, 1))
    K.tent_spire(m, (0, 0, -D * 0.2), 1.15, top + 1.6, 2.6, M["roof_shingle"], n=8)
    tip = S.dome(m, (0, top + 3.6, -D * 0.2), 0.75, "onion", M["dome_shingle"], segments=10, u_tiles=2)
    S.orthodox_cross(m, (0, tip - 0.05, -D * 0.2), 1.2, colour=(0.55, 0.52, 0.48))
    m.prism(S.rect(2.6, 2.2, 0, -D / 2 - 1.1), -1.6, 2.4, M["logs_dark"], tile=(3, 2.4), top=False)
    S.gable_roof(m, 2.6, 2.2, 2.4, 40, M["roof_shingle"], M["planks"], overhang=0.25, ridge_x=False, cz=-D / 2 - 1.1)
    S.window(m, (0, 0, -D / 2 - 2.2), (1, 0, 0), (0, 0, -1), 1.0, 1.9, M["door"])
    for sx in (-1, 1):
        S.window(m, (sx * W / 2, 1.2, 0), (0, 0, -sx), (sx, 0, 0), 0.6, 0.9, M["window"])
    return m


def ru_ice_huts(seed, M, L):
    """Ice-fishing camp on a frozen lake: an ice sheet, a few small painted board huts, poles
    with flags, a sledge."""
    r = _rng(seed)
    m = Mesh()
    K.pond(m, 24, 18, L["ice"], rim_mat=M.get("snow", L["salt"]), y=0.1, seed=seed)
    cols = [(0.75, 0.25, 0.2), (0.25, 0.45, 0.7), (0.85, 0.7, 0.25), (0.35, 0.6, 0.35), (0.9, 0.9, 0.86)]
    for k in range(7):
        a = r.uniform(0, 2 * math.pi)
        d = r.uniform(3, 15)
        x, z = math.cos(a) * d * 1.2, math.sin(a) * d * 0.9
        g = Mesh()
        w, dd, h = r.uniform(1.8, 2.6), r.uniform(1.8, 2.4), r.uniform(1.9, 2.3)
        c = cols[k % len(cols)] + (1,)
        g.box((0, 0.1, 0), (w, h, dd), L["planks_white"], colour=c)
        S.shed_roof(g, w, dd, h + 0.1, h + 0.6, M["roof_metal"], overhang=0.15)
        S.window(g, (0, 0.1, -dd / 2), (1, 0, 0), (0, 0, -1), 0.7, 1.6, L["door"])
        g.tube([np.array([w * 0.3, h + 0.3, dd * 0.2]), np.array([w * 0.3, h + 1.3, dd * 0.2])], [0.08, 0.07], 5, None,
               colour=(0.2, 0.2, 0.2, 1))
        K.put(m, g, x, 0.0, z, r.uniform(0, 2 * math.pi))
    for k in range(5):
        x, z = r.uniform(-18, 18), r.uniform(-12, 12)
        K.beam(m, (x, 0, z), (x, 3.2, z), 0.04, None, (0.3, 0.25, 0.2, 1))
        m.card((x, 2.5, z), (0, 1, 0), (0.8, 0, 0.6), 0.9, 0.6, L["flag_red"])
    g = Mesh()
    g.box((0, 0.15, 0), (1.0, 0.35, 2.2), L["planks"])
    for sx in (-1, 1):
        g.box((sx * 0.45, 0.0, 0), (0.08, 0.15, 2.4), None, colour=(0.2, 0.2, 0.2, 1))
    K.put(m, g, 6.0, 0.0, -6.0, 0.6)
    return m


def ru_memorial(seed, M, L):
    """Memorial: a broad stepped plinth, a tall tapering stele with a carved band, low granite
    walls with plaques and a flame bowl."""
    r = _rng(seed)
    m = Mesh()
    for k in range(3):
        m.box((0, -1.2 + k * 0.4, 0), (16 - k * 2.4, 1.6 if k == 0 else 0.4, 12 - k * 2.0), L["concrete"],
              tile=(3, 3))
    y0 = 0.4
    Hs = r.uniform(16, 20)
    S.loft(m, [(S.rect(3.4, 1.4), y0), (S.rect(1.8, 0.9), y0 + Hs)], L["concrete"], tile=(3, 3), cap=True)
    m.tiled_quad(np.array([-1.66, y0 + Hs * 0.18, -0.72]), np.array([3.32, 0, 0]), np.array([-0.2, 2.6, 0.02]),
                 L["carved"], tile=(3.3, 2.6), normal=(0, 0, -1))
    m.lathe([(0.1, y0), (0.9, y0 + 0.5), (1.0, y0 + 0.9), (0.9, y0 + 0.95)], 12, L["steel"], centre=(0, 0, -3.5))
    m.card((0, y0 + 0.9, -3.5), (0, 1, 0), (1, 0, 0), 0.9, 1.0, L["flag_saffron"], double=True)
    for sx in (-1, 1):
        m.box((sx * 6.0, 0.0, 1.0), (5.0, 1.6, 0.7), None, colour=(0.18, 0.18, 0.2, 1))
        for k in range(3):
            S.window(m, (sx * 6.0 - 1.6 + k * 1.6, 0.4, 0.62), (1, 0, 0), (0, 0, -1), 1.1, 0.8, L["carved"])
    return m


def ru_water_tower(seed, M, L):
    """Railway water tower: a round brick shaft, a wider boarded tank housing, a conical metal
    roof with a spike."""
    r = _rng(seed)
    m = Mesh()
    H = r.uniform(13, 15)
    m.lathe([(3.4, -1.6), (3.0, H)], 16, M["brick"], u_tiles=8, v_tiles=5)
    m.lathe([(3.0, H), (4.3, H + 0.6)], 16, M["brick"], u_tiles=8)
    m.lathe([(4.3, H + 0.6), (4.3, H + 4.6)], 16, L["planks"], u_tiles=8, v_tiles=2)
    top = S.cone_roof(m, 4.3, H + 4.6, 3.2, M["roof_metal"], segments=16, overhang=0.5)
    K.beam(m, (0, top - 0.3, 0), (0, top + 1.6, 0), 0.06, None, (0.3, 0.3, 0.3, 1))
    for k in range(4):
        a = k * math.pi / 2 + math.pi / 4
        out = np.array([math.cos(a), 0, math.sin(a)])
        right = np.array([-math.sin(a), 0, math.cos(a)])
        for y in (H * 0.35, H * 0.75):
            S.window(m, out * 3.15 + np.array([0, y, 0]), right, out, 0.8, 1.4, L["window_arch"])
        S.window(m, out * 4.35 + np.array([0, H + 2.0, 0]), right, out, 1.0, 1.0, M["window"])
    S.window(m, (0, 0, -3.42), (1, 0, 0), (0, 0, -1), 1.3, 2.4, L["door_arch"])
    return m


def ru_manor(seed, M, L):
    """Country manor of the classical manner: a two-storey ochre house with a white six-column
    portico and pediment, a belvedere drum and dome, two low wings."""
    r = _rng(seed)
    m = Mesh()
    W, D, H = r.uniform(24, 28), 12.0, 7.4
    wall = L["plaster_yellow"]
    S.walls(m, S.rect(W, D), 0, H, wall, tile=(3, 3), lo=0.8)
    S.hip_roof(m, W, D, H, 22, M["roof_green"], overhang=0.5)
    S.facade_openings(m, (-W / 2, 0, -D / 2), (1, 0, 0), W, (0, 0, -1), 2, 3.6, L["window"], None, win_size=(1.0, 1.8),
                      sill=0.9)
    S.facade_openings(m, (W / 2, 0, D / 2), (-1, 0, 0), W, (0, 0, 1), 2, 3.6, L["window"], None, win_size=(1.0, 1.8))
    pw = 12.0
    m.box((0, -0.6, -D / 2 - 2.2), (pw + 1.0, 1.2, 4.4), L["stone"])
    for k in range(6):
        x = -pw / 2 + pw * (k + 0.5) / 6
        S.column(m, (x, 0.6, -D / 2 - 3.6), H - 0.6, 0.38, L["whitewash"], sides=10)
    m.box((0, H, -D / 2 - 2.0), (pw + 0.6, 0.7, 4.4), L["whitewash"])
    S.gable_roof(m, pw + 0.6, 4.4, H + 0.7, 18, M["roof_green"], L["whitewash"], overhang=0.2, ridge_x=False,
                 cz=-D / 2 - 2.0)
    S.window(m, (0, 0.6, -D / 2 - 0.02), (1, 0, 0), (0, 0, -1), 1.8, 2.8, L["door_arch"])
    y = S.drum(m, (0, H + 2.4, 0), 2.6, 2.6, L["whitewash"], segments=12, windows=L["window_arch"], window_count=6,
               window_size=(0.6, 1.4))
    tip = S.dome(m, (0, y, 0), 2.8, "hemi", M["roof_green"], segments=14)
    S.finial(m, (0, tip - 0.05, 0), 1.0, None, colour=(0.85, 0.68, 0.25), kind="ball")
    for sx in (-1, 1):
        g = Mesh()
        S.house(g, 9.0, 8.0, 1, 4.0, wall, "hip", M["roof_green"], 22, win_mat=L["window"], door_mat=None,
                windows_back=False)
        K.put(m, g, sx * (W / 2 + 4.5), 0, 2.0)
    return m


def ru_elevator(seed, M, L):
    """Grain elevator of a collective farm: two rows of concrete silos, a tall head house, an
    inclined conveyor gallery to a loading shed."""
    r = _rng(seed)
    m = Mesh()
    Hs = r.uniform(22, 26)
    for i in range(3):
        for j in range(2):
            x, z = -6 + i * 6.2, j * 6.2
            m.lathe([(3.1, -1.6), (3.1, Hs)], 14, L["concrete"], centre=(x, 0, z), u_tiles=4, v_tiles=6)
    m.box((0.2, Hs, 3.1), (18.6, 1.6, 12.6), L["concrete"])
    m.box((13.0, -1.6, 3.1), (7.0, Hs + 10.0, 7.0), L["concrete"])
    for y in np.arange(3.0, Hs + 8.0, 4.0):
        S.window(m, (13.0, y, -0.42), (1, 0, 0), (0, 0, -1), 2.4, 1.2, L["window"])
    S.gable_roof(m, 7.0, 7.0, Hs + 8.4, 25, M["roof_metal"], L["concrete"], overhang=0.3, cx=13.0, cz=3.1)
    a = np.array([16.5, Hs + 4.0, 3.1])
    b = np.array([34.0, 5.0, 3.1])
    K.beam(m, a, b, 0.9, L["corrugated"], (1, 1, 1, 1), sides=4)
    m.box((36.0, -1.6, 3.1), (8.0, 7.6, 10.0), L["corrugated"])
    S.gable_roof(m, 8.0, 10.0, 6.0, 20, M["roof_metal"], L["corrugated"], overhang=0.3, cx=36.0, cz=3.1)
    k = Mesh()
    k.extend(m, None, (-12.0, 0.0, -3.0))
    return k


# =============================================================================================
# India

def in_stepwell(seed, M, L):
    """Stepwell (baoli): a raised square stone enclosure whose inner sides step down in
    flights to a square of water, chhatris on the corners and an arcaded gallery at the back."""
    from . import india as IN
    m = Mesh()
    st = M["sandstone"]
    Hh, half = 3.4, 13.0
    for side in range(4):
        a = side * math.pi / 2
        g = Mesh()
        g.box((0, -1.6, -half + 1.0), (half * 2, Hh + 1.6, 2.0), st, tile=(3, 3))
        g.tiled_quad(np.array([-half, Hh - 0.9, -half - 0.02]), np.array([half * 2, 0, 0]), np.array([0, 0.8, 0]),
                     M["frieze"], tile=(3.0, 0.8), normal=(0, 0, -1))
        K.put(m, g, 0, 0, 0, a)
    levels = 6
    for k in range(levels):
        y = Hh - 0.45 * (k + 1)
        h = half - 2.0 - k * 1.25
        for side in range(4):
            g = Mesh()
            g.box((0, -1.6, -h + 0.62), (h * 2, y + 1.6, 1.25), st, tile=(2.5, 1.0))
            K.put(m, g, 0, 0, 0, side * math.pi / 2)
    hw = half - 2.0 - levels * 1.25
    m.quad((-hw, Hh - 0.45 * levels - 0.3, -hw), (hw, Hh - 0.45 * levels - 0.3, -hw),
           (hw, Hh - 0.45 * levels - 0.3, hw), (-hw, Hh - 0.45 * levels - 0.3, hw), L["water"],
           normal=(0, 1, 0))
    g = Mesh()
    g.box((0, Hh, half - 2.0), (18.0, 7.0, 3.6), st, tile=(3, 3))
    S.arch_wall(g, (-9.0, Hh, half - 3.82), (1, 0, 0), (0, 0, -1), 18.0, 3.4, 2.2, 5, 0.8, st, depth=0.8)
    S.arch_wall(g, (-9.0, Hh + 3.5, half - 3.82), (1, 0, 0), (0, 0, -1), 18.0, 3.4, 2.2, 5, 0.8, st, depth=0.8,
                pointed=True)
    g.box((0, Hh + 7.0, half - 2.0), (18.6, 0.4, 4.2), st)
    m.extend(g)
    for x, z in ((-half + 1.2, -half + 1.2), (half - 1.2, -half + 1.2), (-half + 1.2, half - 1.2), (half - 1.2, half - 1.2)):
        K.put(m, IN.chhatri(abs(seed + int(x * 3 + z)), M, size=2.6, base_h=0.4, mat=st), x, Hh, z)
    for x in (-6.0, 0.0, 6.0):
        K.put(m, IN.chhatri(abs(seed + int(x) + 40), M, size=2.4, base_h=0.3, mat=st), x, Hh + 7.4, half - 2.0)
    return m


def in_gopuram(seed, M, L):
    """Temple gateway tower (gopuram): a granite base storey with a tall doorway, then a
    tapering pyramid of painted tiers with niches, a wagon-vault crown and pot finials."""
    r = _rng(seed)
    m = Mesh()
    W, D = r.uniform(15, 17), r.uniform(9.5, 10.5)
    Hb = 8.0
    S.walls(m, S.rect(W, D), 0, Hb, L["stone_grey"], tile=(2.5, 2.5), lo=0.8)
    m.box((0, -0.01, -D / 2 - 0.05), (3.4, 6.6, 0.12), None, colour=(0.08, 0.07, 0.06, 1))
    m.box((0, -0.01, D / 2 + 0.05), (3.4, 6.6, 0.12), None, colour=(0.08, 0.07, 0.06, 1))
    m.tiled_quad(np.array([-W / 2, Hb - 1.0, -D / 2 - 0.03]), np.array([W, 0, 0]), np.array([0, 1.0, 0]), M["frieze"],
                 tile=(3.0, 1.0), normal=(0, 0, -1))
    pal = [(1.0, 0.72, 0.55), (0.62, 0.8, 1.0), (1.0, 0.92, 0.6), (0.85, 0.66, 0.9), (0.7, 0.95, 0.75)]
    tiers = 8
    th = 2.6
    y = Hb
    for k in range(tiers):
        f0, f1 = 1 - 0.55 * k / tiers, 1 - 0.55 * (k + 1) / tiers
        w0, d0, w1, d1 = W * f0, D * f0, W * f1, D * f1
        tint = pal[(k + seed) % len(pal)]
        S.loft(m, [(S.rect(w0, d0), y), (S.rect(w1 + 0.4, d1 + 0.2), y + th * 0.82)], L["carved"], tile=(2.4, 2.2),
               tint=tint)
        m.prism(S.rect(w1 + 0.9, d1 + 0.7), y + th * 0.82, y + th, L["carved"], tile=(2.4, 0.4), top=True,
                colour=tuple(tint) + (1,))
        n = max(2, int(w1 / 3.0))
        for i in range(n):
            x = -w1 / 2 + w1 * (i + 0.5) / n
            for sz in (-1, 1):
                m.box((x, y + 0.3, sz * (d0 / 2 - 0.1)), (0.9, th * 0.6, 0.6), L["carved"],
                      colour=tuple(pal[(k + i + 2) % len(pal)]) + (1,))
                S.finial(m, (x, y + 0.3 + th * 0.6, sz * (d0 / 2 - 0.1)), 0.6, None, colour=(0.9, 0.85, 0.75),
                         kind="kalasha")
        y += th
    wt = W * (1 - 0.55)
    K.barrel_vault(m, wt * 0.85, D * 0.45 * 0.5, y, L["carved"], colour=pal[seed % len(pal)] + (1,))
    for i in range(5):
        S.finial(m, (-wt * 0.36 + wt * 0.72 * i / 4, y + D * 0.45 * 0.5, 0), 1.3, M["gold"], kind="kalasha")
    return m


def in_ghat(seed, M, L):
    """Ghat: broad stone steps down to a walled sheet of water, small shrines and a haveli
    along the top, parasols on the steps, a shikhara shrine at one end."""
    from . import india as IN
    r = _rng(seed)
    m = Mesh()
    st = M["sandstone"]
    Lw = 42.0
    yw = 0.45
    m.box((0, -1.6, -9.0), (Lw + 2, 1.6 + yw - 0.05, 14.0), st)
    m.quad((-Lw / 2, yw, -15.5), (Lw / 2, yw, -15.5), (Lw / 2, yw, -2.5), (-Lw / 2, yw, -2.5), L["water"],
           normal=(0, 1, 0))
    for sx in (-1, 1):
        m.box((sx * (Lw / 2 + 0.5), -1.6, -9.0), (1.0, 2.6, 14.0), st)
    m.box((0, -1.6, -16.0), (Lw + 2, 2.6, 1.0), st)
    steps = 9
    for k in range(steps):
        m.box((0, -1.6, -2.5 + k * 0.9 + 0.45), (Lw, 1.6 + yw + 0.4 * (k + 1), 0.9), st, tile=(3, 1))
    ytop = yw + 0.4 * steps
    m.box((0, -1.6, 7.6), (Lw, ytop + 1.6, 4.0), st, tile=(3, 3))
    for k, x in enumerate((-15.0, -5.0, 5.0)):
        K.put(m, IN.shrine(seed + k, M), x, ytop, 8.0, 0.0, 1.6)
    K.put(m, IN.haveli(seed + 7, M), 15.0, ytop, 13.0, 0.0, 1.0)
    for k in range(4):
        x = -16 + k * 10 + r.uniform(-2, 2)
        z = 1.0 + r.uniform(0, 3)
        y = yw + 0.4 * int((z + 2.5) / 0.9 + 1)
        K.beam(m, (x, y, z), (x, y + 2.4, z), 0.04, None, (0.5, 0.42, 0.3, 1))
        m.lathe([(1.6, y + 2.2), (0.0, y + 2.75)], 10, L["awnings"][k % 4], centre=(x, 0, z), u_tiles=2)
    return m


def in_banyan_shrine(seed, M, L):
    """Raised round platform (chabutra) for a great banyan, a small painted shrine at its
    foot, saffron flags on bamboo poles (the banyan is the companion)."""
    from . import india as IN
    m = Mesh()
    m.lathe([(7.0, -1.2), (7.0, 0.7), (6.7, 0.8), (0.0, 0.8)], 20, M["plaster"], u_tiles=8,
            colour=(1.0, 0.92, 0.82, 1))
    m.lathe([(7.05, 0.15), (7.05, 0.55)], 20, None, colour=(0.8, 0.25, 0.15, 1))
    K.put(m, IN.shrine(seed + 2, M), 0.0, 0.8, -5.2, 0.0, 1.2)
    for k, a in enumerate((0.6, 2.2, 3.6, 5.0)):
        x, z = math.cos(a) * 6.3, math.sin(a) * 6.3
        K.beam(m, (x, 0.8, z), (x, 7.0, z), 0.05, None, (0.62, 0.56, 0.36, 1))
        m.card((x, 5.8, z), (0, 1, 0), (math.sin(a), 0, -math.cos(a)), 1.6, 1.1, L["flag_saffron"])
    return m


def _truck(seed, L, col):
    r = _rng(seed)
    g = Mesh()
    body = tuple(col) + (1,)
    g.box((0, 0.9, 1.4), (2.5, 2.6, 5.6), L["planks"], colour=body)
    g.tiled_quad(np.array([-1.25, 2.6, -1.36]), np.array([2.5, 0, 0]), np.array([0, 0.9, 0]), L["band"],
                 tile=(2.5, 0.9), normal=(0, 0, -1))
    g.box((0, 0.7, -2.4), (2.4, 2.0, 1.8), None, colour=(0.9, 0.55, 0.15, 1) if seed % 2 else (0.2, 0.55, 0.75, 1))
    g.quad((-1.1, 1.8, -3.31), (1.1, 1.8, -3.31), (1.0, 2.55, -3.31), (-1.0, 2.55, -3.31), None, normal=(0, 0, -1),
           colour=(0.12, 0.16, 0.2, 1))
    g.box((0, 2.7, -2.6), (2.5, 0.9, 1.0), L["band"])
    for z in (-2.3, 2.2, 3.4):
        for sx in (-1, 1):
            g.tube([np.array([sx * 1.05, 0.5, z]), np.array([sx * 1.3, 0.5, z])], [0.5, 0.5], 10, None,
                   colour=(0.08, 0.08, 0.08, 1), cap=True)
    g.box((0, 0.35, 0.0), (2.0, 0.4, 7.4), None, colour=(0.15, 0.15, 0.15, 1))
    return g


def in_truck_stop(seed, M, L):
    """Highway dhaba: a flat-roofed eatery under a tin canopy with a big painted sign, rope
    beds in front and a row of brightly painted lorries."""
    r = _rng(seed)
    m = Mesh()
    W, D = 15.0, 7.0
    S.house(m, W, D, 1, 3.4, M["plaster"], "flat", None, win_mat=M["window"], door_mat=M["door"], tint=(1.0, 0.92, 0.75),
            windows_back=False)
    for x in np.linspace(-W / 2 + 0.3, W / 2 - 0.3, 5):
        K.beam(m, (x, 0, -D / 2 - 4.2), (x, 3.0, -D / 2 - 4.2), 0.07, None, (0.3, 0.3, 0.32, 1))
    m.quad((-W / 2 - 0.3, 3.0, -D / 2 - 4.5), (W / 2 + 0.3, 3.0, -D / 2 - 4.5), (W / 2 + 0.3, 3.4, -D / 2),
           (-W / 2 - 0.3, 3.4, -D / 2), L["corrugated"], normal=(0, 1, -0.2), double=True)
    sg = K.sign("dhaba_big_%d" % (seed % 2), ["हाईवे ढाबा", "सड़क किनारे भोजनालय"][seed % 2], "शुद्ध शाकाहारी  -  24 घंटे",
                bg=["#f0c020", "#d83a2a"][seed % 2], fg=["#a0201a", "#f8f0d8"][seed % 2], size=(256, 96),
                script=_devanagari())
    m.box((0, 3.4, -D / 2 + 0.5), (W * 0.8, 3.4, 0.2), None, colour=(0.3, 0.3, 0.3, 1))
    S.window(m, (0, 3.6, -D / 2 + 0.38), (1, 0, 0), (0, 0, -1), W * 0.78, 3.0, sg, offset=0.02)
    for k in range(4):
        x = -W / 2 + 2 + k * 3.6
        m.box((x, 0.0, -D / 2 - 2.4), (1.0, 0.5, 2.0), None, colour=(0.55, 0.42, 0.28, 1))
    cols = [(0.95, 0.75, 0.2), (0.2, 0.62, 0.35), (0.85, 0.3, 0.25), (0.25, 0.45, 0.8)]
    for k in range(3):
        K.put(m, _truck(seed + k, L, cols[(seed + k) % 4]), -W / 2 - 4.0 - k * 4.0, 0.0, -D / 2 - 9.0 + k * 0.8,
              0.25 + k * 0.08)
    return m


def _devanagari():
    from . import india as IN
    return getattr(IN, "DEVANAGARI", None)


def in_clock_tower(seed, M, L):
    """Town clock tower of the colonial era: a banded square shaft, a clock stage with four
    dials, corner pavilions and a bulbous cupola."""
    from . import india as IN
    r = _rng(seed)
    m = Mesh()
    red = seed % 2 == 0
    wall = M["red_sandstone"] if red else M["plaster"]
    m.box((0, -1.6, 0), (7.5, 5.6, 7.5), wall, tile=(3, 3))
    S.window(m, (0, 0, -3.77), (1, 0, 0), (0, 0, -1), 2.2, 3.2, M["arch_door"])
    Hs = r.uniform(18, 21)
    for k in range(int(Hs / 3)):
        y0 = 4.0 + k * 3.0
        col = (1, 1, 1, 1) if k % 2 else ((0.98, 0.95, 0.88, 1) if red else (1.0, 0.85, 0.65, 1))
        m.box((0, y0, 0), (5.2, 3.0, 5.2), wall if k % 2 else M["marble_plain"], colour=col, tile=(3, 3))
    y = 4.0 + int(Hs / 3) * 3.0
    m.box((0, y, 0), (6.4, 0.6, 6.4), M["marble_plain"])
    m.box((0, y + 0.6, 0), (5.6, 5.0, 5.6), wall, tile=(3, 3))
    for k in range(4):
        a = k * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        S.window(m, np.array([0, y + 1.1, 0]) + out * 2.8, right, out, 3.6, 3.6, L["clock"], offset=0.05)
        K.put(m, IN.chhatri(seed + k, M, size=1.4, base_h=0.2, mat=M["marble_plain"]),
              *(np.array([0, y + 5.6, 0]) + (out + right) * 2.4))
    m.box((0, y + 5.6, 0), (6.2, 0.5, 6.2), M["marble_plain"])
    yd = S.drum(m, (0, y + 6.1, 0), 2.0, 1.6, wall, segments=12)
    tip = S.dome(m, (0, yd, 0), 2.3, "bulb", M["marble_plain"], segments=14)
    S.finial(m, (0, tip - 0.05, 0), 1.4, M["gold"], kind="kalasha")
    return m


def in_cenotaphs(seed, M, L):
    """Royal cenotaphs: a stepped platform carrying a cluster of domed chhatris of different
    sizes, the largest in the middle on its own plinth."""
    from . import india as IN
    r = _rng(seed)
    m = Mesh()
    mat = M["sandstone"] if seed % 2 == 0 else M["marble_plain"]
    for k in range(2):
        m.box((0, -1.6 + k * 1.0, 0), (30 - k * 3, 2.6 if k == 0 else 1.0, 20 - k * 3), mat, tile=(3, 3))
    y = 2.0
    m.box((0, y, 0), (10.0, 1.2, 10.0), mat, tile=(3, 3))
    K.put(m, IN.chhatri(seed * 3 + 1, M, size=4.6, base_h=0.6, mat=mat), 0, y + 1.2, 0)
    spots = [(-9.5, -5.0, 3.0), (9.5, -5.0, 3.2), (-9.5, 5.0, 2.6), (9.5, 5.0, 2.8), (0.0, -7.0, 2.2), (-4.0, 7.0, 2.0),
             (4.5, 7.0, 2.3)]
    for k, (x, z, s) in enumerate(spots[:5 + seed % 3]):
        K.put(m, IN.chhatri(seed * 7 + k, M, size=s, base_h=r.uniform(0.6, 1.4), mat=mat), x, y, z)
    return m


# =============================================================================================
# Southern Italy / Mediterranean

def it_trulli(seed, M, L):
    """Trulli cluster: whitewashed round cells under grey corbelled stone cones with white
    pinnacles, joined in a row, a dry-stone wall around."""
    r = _rng(seed)
    m = Mesh()
    n = 5 + seed % 3
    x = -12.0
    for k in range(n):
        rr = r.uniform(2.2, 3.1)
        z = r.uniform(-1.5, 1.5)
        h = r.uniform(2.3, 2.8)
        m.lathe([(rr + 0.15, -1.6), (rr, h)], 14, L["whitewash"], centre=(x, 0, z), u_tiles=4)
        ch = r.uniform(3.0, 4.2)
        m.lathe([(rr + 0.25, h), (rr * 0.8, h + ch * 0.35), (rr * 0.45, h + ch * 0.75), (0.25, h + ch)], 14,
                L["fieldstone"], centre=(x, 0, z), u_tiles=4, v_tiles=2)
        m.lathe([(0.3, h + ch - 0.05), (0.42, h + ch + 0.35), (0.12, h + ch + 0.75), (0.28, h + ch + 0.95),
                 (0.0, h + ch + 1.2)], 8, L["whitewash"], centre=(x, 0, z))
        S.window(m, (x, 0, z - rr - 0.02), (1, 0, 0), (0, 0, -1), 0.9, 1.9, M["door"])
        x += rr * 1.75
    W = x + 14.0
    pts = [(-15.0, -6.0), (x + 1.0, -6.0), (x + 1.0, 6.0), (-15.0, 6.0)]
    for i in range(4):
        if i == 0:
            K.seg_box(m, pts[0], (-4.0, -6.0), 0.8, 2.6, M["drystone"], y0=-1.4, tile=(2.5, 2.5))
            K.seg_box(m, (-1.0, -6.0), pts[1], 0.8, 2.6, M["drystone"], y0=-1.4, tile=(2.5, 2.5))
        else:
            K.seg_box(m, pts[i], pts[(i + 1) % 4], 0.8, 2.6, M["drystone"], y0=-1.4, tile=(2.5, 2.5))
    k = Mesh()
    k.extend(m, None, (-(x - 15.0) / 2 + 1.0, 0, 0))
    return k


def it_norman_tower(seed, M, L):
    """Coastal watchtower: a battered square base, a tall shaft of stone with few openings, a
    corbelled parapet with merlons, a raised door reached by a stair."""
    r = _rng(seed)
    m = Mesh()
    st = L["stone_ochre"] if seed % 2 else M.get("limestone", L["stone"])
    B = r.uniform(9.0, 10.0)
    S.loft(m, [(S.rect(B + 2.4, B + 2.4), -1.6), (S.rect(B, B), 5.0)], st, tile=(3, 3))
    H = r.uniform(17, 20)
    S.walls(m, S.rect(B, B), 5.0, H, st, tile=(3, 3), plinth=0.0, lo=0.9)
    m.prism(S.rect(B + 1.0, B + 1.0), H, H + 0.8, st, tile=(3, 0.8), top=True, bottom=True)
    for side in range(4):
        a = side * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        for k in range(5):
            c = out * (B / 2 + 0.3) + right * (-B / 2 + B * (k + 0.5) / 5)
            m.box((c[0], H - 1.0, c[2]), (0.5, 1.0, 0.5), st)
        S.window(m, out * B / 2 + np.array([0, H - 4.5, 0]), right, out, 0.9, 1.6, L["window_arch"])
    K.merlons(m, S.rect(B + 0.7, B + 0.7), H + 0.8, 1.2, 1.1, 0.9, 0.6, st)
    S.window(m, (0, 6.0, -B / 2 - 0.02), (1, 0, 0), (0, 0, -1), 1.2, 2.2, L["door_arch"])
    S.stairs(m, (-3.0, 0.0, -B / 2 - 1.3), (1, 0, 0), 1.4, 0.48, 0.5, 12, st)
    return m


def it_coastal_chapel(seed, M, L):
    """Seaside chapel: a whitewashed nave under a tiled roof, a bell gable with two arched
    openings and bells, a small majolica dome over the apse, a low walled forecourt."""
    r = _rng(seed)
    m = Mesh()
    W, D, H = r.uniform(6.5, 7.5), r.uniform(10, 12), r.uniform(5.0, 5.8)
    S.walls(m, S.rect(W, D), 0, H, L["whitewash"], tile=(3, 3), lo=0.85)
    top = S.gable_roof(m, W, D, H, 28, M["tiles"], L["whitewash"], overhang=0.3, ridge_x=False)
    gw = W * 0.7
    g = Mesh()
    g.box((0, top - 1.0, -D / 2 + 0.3), (gw, 4.6, 0.6), L["whitewash"])
    g.lathe([(gw / 2, top + 3.6), (0.0, top + 4.6)], 4, L["whitewash"], centre=(0, 0, -D / 2 + 0.3), phase=math.pi / 4,
            scale_xz=(1.0, 0.3))
    for sx in (-1, 1):
        g.box((sx * gw * 0.22, top + 0.6, -D / 2 - 0.02), (gw * 0.28, 2.0, 0.66), None, colour=(0.1, 0.1, 0.1, 1))
        g.lathe([(0.0, top + 1.3), (0.35, top + 1.2), (0.4, top + 0.7), (0.0, top + 0.7)], 8, None,
                centre=(sx * gw * 0.22, 0, -D / 2 + 0.3), colour=(0.55, 0.42, 0.2, 1))
    m.extend(g)
    S.window(m, (0, 0, -D / 2 - 0.02), (1, 0, 0), (0, 0, -1), 1.6, 2.6, M["door_arch"])
    S.window(m, (0, 3.6, -D / 2 - 0.02), (1, 0, 0), (0, 0, -1), 1.0, 1.0, M["church_win"])
    y = S.drum(m, (0, H - 0.4, D / 2 + 1.2), 2.2, 1.6, L["whitewash"], segments=12)
    S.dome(m, (0, y, D / 2 + 1.2), 2.4, "hemi", M["majolica"], segments=12)
    m.prism(S.rect(4.4, 2.6, 0, D / 2 + 1.2), -1.6, H - 0.4, L["whitewash"], tile=(3, 3), top=False)
    pts = [(-W / 2 - 3, -D / 2 - 6), (W / 2 + 3, -D / 2 - 6), (W / 2 + 3, -D / 2), (-W / 2 - 3, -D / 2)]
    K.seg_box(m, pts[0], (-1.2, -D / 2 - 6), 0.5, 2.4, L["whitewash"], y0=-1.4)
    K.seg_box(m, (1.2, -D / 2 - 6), pts[1], 0.5, 2.4, L["whitewash"], y0=-1.4)
    K.seg_box(m, pts[1], pts[2], 0.5, 2.4, L["whitewash"], y0=-1.4)
    K.seg_box(m, pts[3], pts[0], 0.5, 2.4, L["whitewash"], y0=-1.4)
    return m


def it_masseria(seed, M, L):
    """Fortified farm (masseria): a whitewashed walled yard with an arched gate, a two-storey
    house with an outside stair, a square watch tower (olives around are its companions)."""
    r = _rng(seed)
    m = Mesh()
    W, D = r.uniform(32, 36), r.uniform(24, 28)
    wall = L["whitewash"]
    for i, (a, b) in enumerate([((-W / 2, -D / 2), (-2.2, -D / 2)), ((2.2, -D / 2), (W / 2, -D / 2)),
                                ((W / 2, -D / 2), (W / 2, D / 2)), ((W / 2, D / 2), (-W / 2, D / 2)),
                                ((-W / 2, D / 2), (-W / 2, -D / 2))]):
        K.seg_box(m, a, b, 0.7, 5.6, wall, y0=-1.6, tile=(3, 3))
    m.box((0, -1.6, -D / 2), (5.6, 7.6, 1.0), wall)
    S.window(m, (0, 0, -D / 2 - 0.52), (1, 0, 0), (0, 0, -1), 3.2, 3.6, M["door_arch"])
    g = Mesh()
    S.house(g, 16.0, 8.0, 2, 3.4, wall, "flat", None, win_mat=M["shutter_g"], door_mat=M["door"], windows_back=False,
            tint=(1.0, 0.97, 0.9))
    S.stairs(g, (-6.0, 0.0, -4.7), (1, 0, 0), 1.3, 0.34, 0.45, 10, wall)
    K.put(m, g, -3.0, 0.0, D / 2 - 5.0)
    tw = 6.0
    S.walls(m, S.rect(tw, tw, W / 2 - 5.0, D / 2 - 5.0), 0, 11.0, wall, tile=(3, 3))
    K.merlons(m, S.rect(tw, tw, W / 2 - 5.0, D / 2 - 5.0), 11.0, 0.8, 0.7, 0.6, 0.5, wall)
    m.cap(S.rect(tw, tw, W / 2 - 5.0, D / 2 - 5.0), 11.0, wall, tile=(3, 3))
    for k in range(4):
        a = k * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        S.window(m, np.array([W / 2 - 5.0, 8.0, D / 2 - 5.0]) + out * tw / 2, right, out, 0.8, 1.3, M["shutter_g"])
    return m


def it_lighthouse(seed, M, L):
    m = Mesh()
    K.lighthouse(m, 19.0 + seed % 3, 2.8, 2.0, L["whitewash"], (0.26, 0.27, 0.3), band_n=2, glass=None,
                 cap_mat=None, house=(L["whitewash"], M.get("tiles", L["roof_tiles"])))
    return m


def it_aqueduct(seed, M, L):
    """Ruined arcade of an ancient aqueduct: tall piers and round arches in brick-faced stone, a
    channel course on top, broken at one end."""
    r = _rng(seed)
    m = Mesh()
    mat = L["brick"] if seed % 2 else L["stone_ochre"]
    n, span, pier, H, T = 6, 7.0, 2.2, r.uniform(12, 14), 2.4
    Lt = n * span + (n + 1) * pier
    x = -Lt / 2
    tops = []
    for i in range(n + 1):
        ph = H + 2.0 if i < n - 1 else H * r.uniform(0.55, 0.75)
        m.box((x + pier / 2, -1.6, 0), (pier, ph + 1.6, T + 0.4), mat, tile=(2.5, 2.5))
        tops.append(ph)
        if i < n - 1:
            xa, xb = x + pier, x + pier + span
            spring = H - span / 2
            seg = 8
            for k in range(seg):
                a0, a1 = math.pi * k / seg, math.pi * (k + 1) / seg
                p0x, p1x = xa + span / 2 - math.cos(a0) * span / 2, xa + span / 2 - math.cos(a1) * span / 2
                y0, y1 = spring + math.sin(a0) * span / 2, spring + math.sin(a1) * span / 2
                for sz, nz_ in ((-T / 2, -1), (T / 2, 1)):
                    q = [np.array([p0x, y0, sz]), np.array([p1x, y1, sz]), np.array([p1x, H + 2.0, sz]),
                         np.array([p0x, H + 2.0, sz])]
                    if nz_ > 0:
                        q = [q[1], q[0], q[3], q[2]]
                    S.tiled_poly(m, q, mat, (2.5, 2.5), normal=(0, 0, nz_))
                m.quad(np.array([p1x, y1, -T / 2]), np.array([p0x, y0, -T / 2]), np.array([p0x, y0, T / 2]),
                       np.array([p1x, y1, T / 2]), mat, normal=(0, -1, 0))
            m.box((xa + span / 2, H + 2.0, 0), (span + 0.1, 1.0, T + 0.6), mat)
        x += pier + span
    return m


# =============================================================================================
# China

def zh_pailou(seed, M, L):
    """Memorial archway (pailou): four lacquered pillars on stone drums, carved beams with a
    name board, three tiled roofs with the middle one raised."""
    r = _rng(seed)
    m = Mesh()
    xs = [-7.5, -2.8, 2.8, 7.5]
    H = r.uniform(7.5, 8.5)
    for x in xs:
        m.lathe([(0.9, -1.0), (0.9, 0.9), (0.45, 1.0)], 8, M["stone"], centre=(x, 0, 0))
        m.lathe([(0.42, 0.9), (0.4, H + 1.6)], 10, M["red_lacquer"], centre=(x, 0, 0))
    for (a, b, y) in ((-7.5, -2.8, H - 1.2), (2.8, 7.5, H - 1.2), (-2.8, 2.8, H + 0.6)):
        m.box(((a + b) / 2, y, 0), (b - a + 1.2, 1.1, 0.7), M["red_lacquer"])
        m.box(((a + b) / 2, y - 0.9, 0), (b - a, 0.5, 0.6), None, colour=(0.2, 0.45, 0.55, 1))
    sg = K.sign("pailou_%d" % (seed % 2), ["安和里", "长乐坊"][seed % 2], bg="#1a3a5a", fg="#e8c050", size=(192, 64))
    m.box((0, H - 1.6, 0), (2.8, 1.6, 0.3), None, colour=(0.1, 0.2, 0.3, 1))
    S.window(m, (0, H - 1.5, -0.17), (1, 0, 0), (0, 0, -1), 2.6, 1.4, sg, offset=0.02)
    for (cx, w, y) in ((-5.15, 6.4, H), (5.15, 6.4, H), (0.0, 7.4, H + 1.8)):
        S.hip_roof(m, w, 2.6, y, 32, M["grey_tiles"], overhang=0.9, cx=cx, cz=0.0, apex_scale=0.6)
        for sx in (-1, 1):
            K.beam(m, (cx + sx * (w / 2 + 0.6), y - 0.1, -1.6), (cx + sx * (w / 2 + 1.1), y + 0.6, -1.9), 0.09, None,
                   (0.3, 0.3, 0.32, 1))
    return m


def zh_drum_tower(seed, M, L):
    """Drum tower: a massive brick base with a vaulted passage, a two-storey hall of red
    columns under double hipped roofs of grey tiles."""
    r = _rng(seed)
    m = Mesh()
    W, D, Hb = r.uniform(22, 26), r.uniform(15, 17), r.uniform(9, 11)
    S.loft(m, [(S.rect(W + 1.2, D + 1.2), -1.6), (S.rect(W, D), Hb)], L["stone_grey"], tile=(3, 3), cap=True)
    m.box((0, -0.01, -D / 2 - 0.62), (4.4, 6.2, 0.1), None, colour=(0.06, 0.06, 0.06, 1))
    K.merlons(m, S.rect(W - 0.4, D - 0.4), Hb, 0.8, 0.8, 0.6, 0.4, L["stone_grey"])
    hw, hd = W * 0.66, D * 0.66
    for k in range(2):
        y0 = Hb + k * 5.2
        fw, fd = hw - k * 2.4, hd - k * 2.0
        nx, nz_ = 6, 4
        for i in range(nx + 1):
            for sz in (-1, 1):
                m.lathe([(0.3, y0), (0.3, y0 + 3.6)], 8, M["red_lacquer"], centre=(-fw / 2 + fw * i / nx, 0, sz * fd / 2))
        for j in range(1, nz_):
            for sx in (-1, 1):
                m.lathe([(0.3, y0), (0.3, y0 + 3.6)], 8, M["red_lacquer"], centre=(sx * fw / 2, 0, -fd / 2 + fd * j / nz_))
        S.walls(m, S.rect(fw - 1.6, fd - 1.6), y0, y0 + 3.6, M["red_lacquer"], tile=(3, 3), plinth=0.0)
        S.facade_openings(m, (-fw / 2 + 0.8, y0, -fd / 2 + 0.78), (1, 0, 0), fw - 1.6, (0, 0, -1), 1, 3.6, M["jali"],
                          None, win_size=(1.6, 2.4), sill=0.6)
        m.box((0, y0 + 3.6, 0), (fw + 0.6, 0.6, fd + 0.6), None, colour=(0.2, 0.42, 0.5, 1))
        S.hip_roof(m, fw + 3.0, fd + 3.0, y0 + 4.2, 30 if k == 0 else 36, M["grey_tiles"], overhang=0.4,
                   apex_scale=0.0 if k == 0 else 0.5)
    return m


def zh_tulou(seed, M, L):
    """Round earthen fortress house (tulou): a thick rammed-earth ring with rows of small
    windows, a wide tiled ring roof, one gate."""
    r = _rng(seed)
    m = Mesh()
    R, H = r.uniform(16, 18), r.uniform(10.5, 12)
    m.lathe([(R + 0.4, -1.6), (R, H)], 28, L["adobe"], u_tiles=12, v_tiles=4)
    m.lathe([(R - 6.0, H + 0.2), (R - 6.0, -1.0)], 24, L["planks"], u_tiles=10)
    m.lathe([(R + 1.6, H - 0.2), (R - 2.8, H + 3.0), (R - 7.2, H + 0.4)], 28, M["grey_tiles"], u_tiles=28, v_tiles=1)
    m.lathe([(R - 7.0, 0.3), (0.01, 0.3)], 20, L["mud"], u_tiles=4)
    for row, y in enumerate((5.2, 7.6, 9.6)):
        n = 22 if row else 14
        for k in range(n):
            a = 2 * math.pi * (k + 0.5 * row) / n
            out = np.array([math.cos(a), 0, math.sin(a)])
            right = np.array([-math.sin(a), 0, math.cos(a)])
            S.window(m, out * (R + 0.05) + np.array([0, y, 0]), right, out, 0.6, 0.9, M["window_small"])
    m.box((0, -0.01, -R - 0.15), (3.0, 3.8, 0.2), None, colour=(0.08, 0.07, 0.06, 1))
    m.box((0, 3.8, -R - 0.3), (4.2, 0.5, 0.8), M["stone"])
    return m


def zh_moon_garden(seed, M, L):
    """Garden court: a whitewashed wall with a round moon gate under a tiled coping, a
    hexagonal pavilion beside a pond with a zigzag bridge (bamboo is its companion)."""
    r = _rng(seed)
    m = Mesh()
    Lw, Hw, Rg = 34.0, 4.6, 2.8
    cy = Rg + 0.4
    step = 0.5
    x = -Lw / 2
    while x < Lw / 2 - 1e-6:
        x1 = min(x + step, Lw / 2)
        xm = (x + x1) / 2
        if abs(xm) < Rg:
            yl = cy - math.sqrt(max(Rg * Rg - xm * xm, 0))
            yh = cy + math.sqrt(max(Rg * Rg - xm * xm, 0))
            for (y0, y1) in ((-1.6, yl), (yh, Hw)):
                m.box((xm, y0, 0), (x1 - x, y1 - y0, 0.5), L["whitewash"])
        else:
            m.box((xm, -1.6, 0), (x1 - x, Hw + 1.6, 0.5), L["whitewash"])
        x = x1
    S.gable_roof(m, Lw + 0.4, 1.2, Hw, 30, M["grey_tiles"], L["whitewash"], overhang=0.3)
    pd = Mesh()
    K.pond(pd, 9, 6, L["water"], rim_mat=M["stone"], y=0.1, seed=seed)
    K.put(m, pd, -2.0, 0.0, 10.0)
    px, pz = 6.0, 10.0
    pm = Mesh()
    pm.prism(S.polygon_ring(6, 3.6), -1.0, 0.6, M["stone"], tile=(2, 2), top=True)
    for k in range(6):
        a = 2 * math.pi * k / 6
        pm.lathe([(0.18, 0.6), (0.18, 3.8)], 8, M["red_lacquer"], centre=(math.cos(a) * 3.0, 0, math.sin(a) * 3.0))
    pm.lathe([(4.4, 3.8), (3.0, 4.6), (0.6, 6.4), (0.0, 6.8)], 6, M["grey_tiles"], u_tiles=6)
    S.finial(pm, (0, 6.6, 0), 0.9, None, colour=(0.85, 0.68, 0.25), kind="ball")
    K.put(m, pm, px + 6.0, 0, pz)
    for k in range(4):
        z0 = 4.0 + k * 3.0
        x0 = -2.0 + (1.2 if k % 2 else -1.2)
        K.seg_box(m, (x0, z0), (-2.0 - (x0 + 2.0), z0 + 3.1), 1.2, 0.25, M["stone"], y0=0.35)
    return m


def zh_karst_pillar(seed, M, L):
    """Karst tower: a tall rounded limestone pillar with a little pavilion on its summit."""
    r = _rng(seed)
    w, h = r.uniform(34, 42), r.uniform(55, 70)
    m = FT.hill(seed + 3, M["karst"], w=w, h=h, kind="karst", skirt=10.0)
    lo = np.asarray(m.P).reshape(-1, 3) if len(m.P) else np.zeros((1, 3))
    top = float(lo[:, 1].max()) if len(lo) else h
    pm = Mesh()
    for k in range(6):
        a = 2 * math.pi * k / 6
        pm.lathe([(0.12, -0.5), (0.12, 2.4)], 6, M["red_lacquer"], centre=(math.cos(a) * 1.6, 0, math.sin(a) * 1.6))
    pm.lathe([(2.4, 2.4), (1.6, 2.9), (0.3, 3.9), (0.0, 4.1)], 6, M["grey_tiles"], u_tiles=6)
    K.put(m, pm, 0, top - 1.2, 0)
    return m


def zh_wall_tower(seed, M, L):
    """Rampart on a ridge: a stretch of battlemented wall with a walkway, broken in plan, and a
    two-storey brick watchtower with arched openings and crenellations."""
    r = _rng(seed)
    m = Mesh()
    st = L["stone_grey"]
    pts = [(-36.0, 4.0), (-8.0, -2.0), (8.0, 0.0), (34.0, 7.0)]
    Hw = 6.5
    for a, b in zip(pts[:-1], pts[1:]):
        K.seg_box(m, a, b, 5.0, Hw + 1.6, st, y0=-1.6, tile=(3, 3))
        an, bn = np.array(a), np.array(b)
        d = (bn - an) / np.linalg.norm(bn - an)
        nrm = np.array([-d[1], d[0]])
        K.merlons(m, [tuple(an + nrm * 2.3), tuple(bn + nrm * 2.3)], Hw, 1.0, 1.0, 0.7, 0.5, st, closed=False)
        K.merlons(m, [tuple(an - nrm * 2.3), tuple(bn - nrm * 2.3)], Hw, 1.0, 1.0, 0.7, 0.5, st, closed=False)
    tx, tz = pts[1][0] + 8.0, pts[1][1] + 1.0
    S.walls(m, S.rect(10.0, 10.0, tx, tz), 0, Hw + 7.0, st, tile=(3, 3))
    m.cap(S.rect(10.0, 10.0, tx, tz), Hw + 7.0, st, tile=(3, 3))
    K.merlons(m, S.rect(9.6, 9.6, tx, tz), Hw + 7.0, 1.0, 1.0, 0.7, 0.5, st)
    for k in range(4):
        a = k * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        for j in (-1, 0, 1):
            S.window(m, np.array([tx, Hw + 2.0, tz]) + out * 5.02 + right * j * 2.8, right, out, 1.2, 2.2,
                     L["window_arch"])
    return m


def zh_stone_bridge(seed, M, L):
    """Humpback stone bridge over a lotus pond: a single round arch, a curved deck between
    carved parapets, steps at both ends."""
    r = _rng(seed)
    m = Mesh()
    K.pond(m, 7, 16, L["water"], rim_mat=M["stone"], y=0.05, seed=seed)
    span, rise, T = 12.0, 5.0, 4.0
    xs = np.linspace(-span / 2 - 6.0, span / 2 + 6.0, 25)

    def deck(x):
        t = np.clip(1 - (x / (span / 2 + 6.0)) ** 2, 0, 1)
        return 0.4 + (rise + 1.4) * t

    for i in range(len(xs) - 1):
        x0, x1 = xs[i], xs[i + 1]
        y0, y1 = deck(x0), deck(x1)
        a0 = math.sqrt(max((span / 2) ** 2 - x0 * x0, 0)) * rise / (span / 2) if abs(x0) < span / 2 else -1.6
        a1 = math.sqrt(max((span / 2) ** 2 - x1 * x1, 0)) * rise / (span / 2) if abs(x1) < span / 2 else -1.6
        for sz, nz_ in ((-T / 2, -1), (T / 2, 1)):
            q = [np.array([x0, a0, sz]), np.array([x1, a1, sz]), np.array([x1, y1 + 0.9, sz]), np.array([x0, y0 + 0.9, sz])]
            if nz_ > 0:
                q = [q[1], q[0], q[3], q[2]]
            S.tiled_poly(m, q, M["stone"], (2.0, 2.0), normal=(0, 0, nz_))
        m.quad(np.array([x0, y0, -T / 2 + 0.3]), np.array([x1, y1, -T / 2 + 0.3]), np.array([x1, y1, T / 2 - 0.3]),
               np.array([x0, y0, T / 2 - 0.3]), M["stone"], normal=(0, 1, 0), double=True)
        if abs(x0) < span / 2 and abs(x1) < span / 2:
            m.quad(np.array([x1, a1, -T / 2]), np.array([x0, a0, -T / 2]), np.array([x0, a0, T / 2]),
                   np.array([x1, a1, T / 2]), M["stone"], normal=(0, -1, 0))
        for sz in (-T / 2 + 0.15, T / 2 - 0.15):
            m.box(((x0 + x1) / 2, (y0 + y1) / 2, sz), (x1 - x0 + 0.02, 0.9, 0.3), M["stone"])
    return m
