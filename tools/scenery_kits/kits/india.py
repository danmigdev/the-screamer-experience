"""India: plains (dusty laterite and green paddies, banyan, neem and coconut palms, colourful
two- and three-storey row houses with balconies and roof tanks, bazaar stalls under striped
awnings, roadside shrines with saffron flags, shikhara temples, Mughal-style tombs with
bulbous domes, iwan arches, corner chhatris and minarets), hills (tea gardens in rows on the
slopes, bamboo, hill temples) and Rajasthan (sand, khejri and date palms, sandstone havelis with
jharokha balconies, hilltop forts with round bastions and crenellations, chhatri groups).
Texts on boards are generic words, not names of real places or businesses."""

import math

import numpy as np

from .. import features as FT
from .. import lib
from .. import painter as P
from .. import shells as S
from ..geom import Mesh, norm
from ..placement import Element
from . import Kit, register
from . import common as C

DEVANAGARI = "Nirmala.ttf"


def materials():
    d = lib.define
    M = {}
    M["laterite"] = C.ground_mat("in/laterite", colours=("#a8603a", "#b87048", "#8a4e30", "#c08458"), scale=4.0,
                                 pebbles=0.2, pebble_colour=("#9a7a62", "#6a4e3e"), grass=0.5,
                                 grass_colours=("#8a9a48", "#6a7a38", "#b8a868"), grass_len=0.03)
    M["dust"] = C.ground_mat("in/dust", colours=("#b89a6a", "#c8aa7a", "#a08458"), scale=4.0, grass=0.4,
                             grass_colours=("#9aa050", "#7a8040"), streaks=0.3, streak_colour="#d8c49a")
    M["field"] = C.ground_mat("in/field_green", colours=("#6a9a3a", "#7aaa48", "#5a8a30"), scale=5.0, grass=2.0,
                              grass_colours=("#8ac050", "#5a8a2a", "#a0c860"), grass_len=0.035, streaks=0.4,
                              streak_colour="#9ac860", dirt=False)
    M["paddy"] = lib.define("in/paddy", P.p_water, size=(128, 128), hd=8, cls=P.GRASS, tint=False, deep="#3a5a3a",
                            shallow="#6a8a4a", sky="#b8c8b8", waves=0.4, murky=0.5, murky_colour="#6a9a3a")
    M["verge"] = C.ground_mat("in/verge", colours=("#9a6a48", "#aa7a54", "#7a5038"), scale=3.0, pebbles=0.5,
                              pebble_colour=("#a08a78", "#6a5a4a"), streaks=0.3, streak_colour="#c09068")
    M["tea"] = d("in/tea_rows", P.p_ground, size=(128, 128), hd=8, cls=P.GRASS, tint=False,
                 colours=("#3a6a2a", "#4a7a30", "#2e5a22"), scale=6.0, grass=1.2,
                 grass_colours=("#5a9a3a", "#3a6a24", "#7aaa48"), grass_len=0.02, streaks=0.9, streak_colour="#2a4a1c")
    M["sand"] = C.ground_mat("in/thar_sand", colours=("#d8b47c", "#e4c48c", "#c8a06a"), scale=3.0, streaks=0.6,
                             streak_colour="#ecd2a0", pebbles=0.05, pebble_colour=("#a08060", "#806048"), grass=0.15,
                             grass_colours=("#a09858", "#807840"))
    M["rock"] = d("in/rock", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#a8784a", "#b88a5a", "#8a6038"),
                  strata=0.4, cracks=0.5)
    M["sandstone"] = d("in/sandstone", P.p_stone, size=(128, 128), cls=P.BRICK, kind="ashlar",
                       colours=("#c89058", "#d4a068", "#b8804a", "#c89a68"), mortar="#a07848", courses=8)
    M["red_sandstone"] = d("in/red_sandstone", P.p_stone, size=(128, 128), cls=P.BRICK, kind="ashlar",
                           colours=("#a0503a", "#b05e44", "#904634"), mortar="#7a3a2a", courses=7)
    M["marble"] = d("in/marble", P.p_marble, size=(128, 128), cls=P.FACADE, border=0.1, border_colour="#8a5a3a")
    M["marble_plain"] = d("in/marble_plain", P.p_marble, size=(128, 128), cls=P.FACADE)
    M["shikhara"] = d("in/shikhara", P.p_shikhara, size=(64, 128), cls=P.BRICK, base="#c89a68")
    M["shikhara_w"] = d("in/shikhara_white", P.p_shikhara, size=(64, 128), cls=P.FACADE, base="#f0ece4", dark=0.3)
    M["frieze"] = d("in/frieze", P.p_carved, size=(128, 32), cls=P.BRICK, base="#c89a68")
    M["plaster"] = d("in/plaster", P.p_plaster, size=(128, 128), cls=P.FACADE, base="#f0ece4", stains=0.7,
                     patches=0.4, cracks=0.3)
    M["jharokha"] = d("in/jharokha", P.p_window, size=(64, 96), cls=P.FACADE, tint=True, style="jharokha",
                      frame="#e8e0d4", glass="#2a2a2e", panes=(2, 2), arch=True, alpha=True)
    M["window"] = d("in/window", P.p_window, size=(32, 48), cls=P.FACADE, tint=False, style="plain", frame="#3a6a8a",
                    glass="#22282e", panes=(2, 2), bars=True, open_shutters=True, shutter="#2a7a6a")
    M["shutter"] = d("in/shop_shutter", P.p_corrugated, size=(64, 64), cls=P.METAL, tint=True, colour="#9a9ea2",
                     rust=0.3, ribs=24)
    M["door"] = d("in/door", P.p_door, size=(32, 64), cls=P.WOOD, tint=False, style="studs", colour="#6a3a22",
                  frame="#d8c8a8", studs=True, arch=True, alpha=True)
    M["arch_door"] = d("in/arch_door", P.p_door, size=(64, 96), cls=P.WOOD, tint=False, style="double",
                       colour="#4a2a1a", frame="#efe8dc", arch=True, alpha=True)
    M["awning"] = [d("in/awning_%d" % k, P.p_awning, size=(64, 32), cls=P.OTHER, tint=False, alpha=True, colours=c)
                   for k, c in enumerate([("#e8a020", "#f0e8d8"), ("#2a7ab0", "#f0f0e8"), ("#c83a50", "#f0d8a0"),
                                          ("#3a9a5a", "#f0e8c8")])]
    M["crates"] = [d("in/crates_%d" % k, P.p_crates, size=(64, 32), cls=P.OTHER, tint=False, fruits=f)
                   for k, f in enumerate([("#f08a1a", "#f0d020", "#7ab030", "#d83a2a"),
                                          ("#e84a6a", "#9a3a8a", "#f0c040", "#58a030")])]
    M["fabric"] = d("in/fabric", P.p_awning, size=(32, 32), cls=P.OTHER, tint=True, colours=("#f0f0f0", "#d8d8d8"),
                    stripes=2, scallop=False)
    M["flag"] = d("in/flag_saffron", P.p_flag, size=(32, 32), cls=P.OTHER, tint=False, alpha=True, colour="#f08a20")
    M["band"] = d("in/band", P.p_painted_band, size=(128, 32), cls=P.FACADE, tint=False, kind="lozenge",
                  colours=("#c83a2a", "#f0b020", "#2a7ab0", "#3a9a5a"), base="#f0e8dc")
    M["tank"] = d("in/water_tank", P.p_metal, size=(32, 32), cls=P.OTHER, tint=False, colour="#2a2a2c", rust=0.0,
                  streaks=0.3)
    M["sign_dhaba"] = d("in/sign_dhaba", P.p_sign, size=(128, 32), cls=P.SIGN, tint=False, text="ढाबा",
                        script=DEVANAGARI, bg="#f0c020", fg="#a0201a", border="#a0201a", font_scale=0.7)
    M["sign_yatra"] = d("in/sign_yatra", P.p_sign, size=(128, 32), cls=P.SIGN, tint=False, text="शुभ यात्रा",
                        script=DEVANAGARI, bg="#1a6a3a", fg="#f4f0e0", border="#f4f0e0", font_scale=0.6)
    M["dome_white"] = d("in/dome_white", P.p_marble, size=(64, 64), cls=P.FACADE, tint=False)
    M["gold"] = d("in/gold", P.p_dome, size=(32, 32), cls=P.METAL, tint=False, pattern="gold", colour="#d8a830")
    M["hill"] = d("in/hill", P.p_rock, size=(128, 128), cls=P.DIRT, colours=("#7a7a48", "#8a8a52", "#5e6a3a"),
                  lichen=0.6, lichen_colour="#5a7a38", cracks=0.2)
    return M


# =============================================================================================
# Temples, tombs, pavilions

def shikhara_temple(seed, M, painted=False, tint=(1, 1, 1)):
    """Nagara temple: a stepped plinth with a carved frieze, a mandapa (porch hall) with a
    pyramidal tiered roof, the sanctum's curvilinear shikhara (stepped-square rings shrinking
    on a convex curve), the amalaka disc, a kalasha finial and a saffron flag."""
    r = np.random.default_rng(seed)
    m = Mesh()
    mat = M["shikhara_w"] if painted else M["shikhara"]
    wall = M["plaster"] if painted else M["sandstone"]
    t = tuple(tint)
    half = r.uniform(2.6, 3.6)
    tower_h = r.uniform(9.0, 14.0)
    # plinth
    m.prism(S.rect(half * 2 + 6.0, half * 2 + 9.0, 0, -1.5), -1.6, 1.0, wall, tile=(3, 3), top=True, colour=t + (1,))
    m.prism(S.rect(half * 2 + 6.4, half * 2 + 9.4, 0, -1.5), 0.55, 0.95, M["frieze"], tile=(4, 0.4), top=False)
    S.stairs(m, (0, 0.0, -half - 6.3), (0, 0, 1), 2.4, 0.25, 0.35, 4, wall)
    # sanctum cube
    y0 = 1.0
    cube_h = half * 1.3
    sq = S.stepped_square(half, half * 0.18, 2)
    m.prism(sq, y0, y0 + cube_h, wall, tile=(2.5, 2.5), top=False, colour_fn=S.ao(y0, y0 + cube_h, 0.8, t))
    # curvilinear tower: rings of the stepped square shrinking on a convex curve
    rings = []
    n = 9
    for k in range(n + 1):
        f = k / n
        sc = (1.0 - f ** 1.6) * 0.92 + 0.08
        bulge = 1.0 + 0.08 * math.sin(math.pi * f)
        rings.append(([(x * sc * bulge, z * sc * bulge) for x, z in sq], y0 + cube_h + tower_h * f))
    S.loft(m, rings, mat, tile=(2.0, tower_h / 3), tint=t)
    top_y = y0 + cube_h + tower_h
    am_r = half * 0.55
    m.lathe([(am_r * 0.5, top_y - 0.1), (am_r * 0.5, top_y + 0.2)], 12, wall, colour=t + (1,))
    S.finial(m, (0, top_y + 0.1, 0), am_r * 2.2, wall, kind="amalaka", colour=t)
    tip = S.finial(m, (0, top_y + am_r * 0.95, 0), am_r * 1.6, M["gold"], kind="kalasha")
    m.tube([np.array([0.3, tip - 0.5, 0]), np.array([0.3, tip + 2.2, 0])], [0.03, 0.03], 4, None, colour=(0.4, 0.3, 0.2, 1))
    m.card((0.3, tip + 1.3, 0), (0, 1, 0), (1, 0, 0.3), 1.2, 0.8, M["flag"], uv=((0, 256), (256, 256), (256, 0), (0, 0)))
    # mandapa in front: pillars and a pyramidal roof of stacked slabs
    mz = -half - 3.0
    mw = half * 2.0
    for sx in (-1, 1):
        for sz in (-1, 1):
            S.column(m, (sx * (mw / 2 - 0.3), 1.0, mz + sz * 2.1), 3.0, 0.22, wall, sides=8, tint=t)
    for k in range(4):
        w_ = mw + 0.8 - k * 0.7
        d_ = 5.2 - k * 0.7
        m.box((0, 4.0 + k * 0.55, mz), (w_, 0.45, d_), mat, colour=t + (1,))
    S.finial(m, (0, 4.0 + 4 * 0.55, mz), 1.2, M["gold"], kind="kalasha")
    # small subsidiary towers at the corners of the plinth (some variants)
    if seed % 2 == 0:
        for sx in (-1, 1):
            c = np.array([sx * (half + 2.2), 1.0, half + 1.2])
            sq2 = [(x * 0.3 + c[0], z * 0.3 + c[2]) for x, z in sq]
            m.prism(sq2, 1.0, 2.6, wall, tile=(2, 2), top=False, colour=t + (1,))
            rings2 = [([(c[0] + (x - c[0]) * (1 - (k / 5) ** 1.5 * 0.9), c[2] + (z - c[2]) * (1 - (k / 5) ** 1.5 * 0.9))
                        for x, z in sq2], 2.6 + 3.5 * k / 5) for k in range(6)]
            S.loft(m, rings2, mat, tile=(1.5, 1.5), tint=t)
            S.finial(m, (c[0], 6.1, c[2]), 0.8, wall, kind="amalaka", colour=t)
    return m


def chhatri(seed, M, size=None, base_h=None, mat=None, dome_mat=None):
    """Chhatri: a raised square platform, four (or eight) slender columns with brackets, a
    projecting eave slab and a small bulbous dome with a finial."""
    r = np.random.default_rng(seed)
    m = Mesh()
    s = size or r.uniform(2.2, 3.2)
    bh = base_h if base_h is not None else r.uniform(0.6, 1.6)
    mat = mat or M["sandstone"]
    m.box((0, -1.6, 0), (s * 1.5, bh + 1.6, s * 1.5), mat)
    eight = seed % 3 == 0
    cols = [(math.cos(a) * s * 0.55, math.sin(a) * s * 0.55) for a in
            (np.linspace(0, 2 * math.pi, 9)[:-1] + math.pi / 8 if eight else np.array([1, 3, 5, 7]) * math.pi / 4)]
    for x, z in cols:
        S.column(m, (x, bh, z), s * 0.95, s * 0.06, mat, sides=6)
    y = bh + s * 0.95
    ring = S.polygon_ring(8 if eight else 4, s * 0.85, math.pi / 8 if eight else math.pi / 4)
    m.prism(ring, y, y + s * 0.12, mat, tile=(2, 2), top=True)
    m.lathe([(s * 0.85, y), (s * 0.95, y - s * 0.12), (s * 0.7, y)], 8 if eight else 4, mat,
            phase=math.pi / 8 if eight else math.pi / 4)
    tip = S.dome(m, (0, y + s * 0.1, 0), s * 0.55, "bulb", dome_mat or mat, segments=12, u_tiles=2)
    S.finial(m, (0, tip - 0.05, 0), s * 0.35, M["gold"], kind="kalasha")
    return m


def mughal_tomb(seed, M, red=None):
    """Mughal-style tomb / pavilion: a broad plinth with arched niches, a cubic hall with an iwan
    (tall arch) on each face, a central bulbous dome on a drum, corner chhatris, and on some
    variants four minarets at the plinth corners."""
    r = np.random.default_rng(seed)
    m = Mesh()
    red = (seed % 2 == 1) if red is None else red
    wall = M["red_sandstone"] if red else M["marble"]
    plinth_mat = M["red_sandstone"]
    W = r.uniform(14, 20)
    H = W * r.uniform(0.6, 0.75)
    PW = W * 1.8
    ph = r.uniform(2.0, 3.0)
    m.prism(S.rect(PW, PW), -1.6, ph, plinth_mat, tile=(3, 3), top=True)
    for side in range(4):
        a = side * math.pi / 2
        R = np.array([[math.cos(a), 0, -math.sin(a)], [0, 1, 0], [math.sin(a), 0, math.cos(a)]])
        o = R @ np.array([-PW / 2, 0, -PW / 2])
        along = R @ np.array([1.0, 0, 0])
        out = R @ np.array([0, 0, -1.0])
        S.arch_wall(m, o + out * 0.01, along, out, PW, ph, ph * 0.45, max(3, int(PW / 4)), 1.4, plinth_mat,
                    tile=(3, 3), depth=0.6, pointed=True, segs=6)
    S.stairs(m, (0, 0, -PW / 2 - ph / 0.35 * 0.3), (0, 0, 1), 4.0, ph / 7, 0.35, 7, plinth_mat)
    # hall with an iwan on each face (pointed arch, dark recess), chamfered corners
    y0 = ph
    for side in range(4):
        a = side * math.pi / 2
        R = np.array([[math.cos(a), 0, -math.sin(a)], [0, 1, 0], [math.sin(a), 0, math.cos(a)]])
        o = R @ np.array([-W / 2, 0, -W / 2]) + np.array([0, y0, 0])
        along = R @ np.array([1.0, 0, 0])
        out = R @ np.array([0, 0, -1.0])
        S.arch_wall(m, o, along, out, W, H, H * 0.42, 3, W * 0.12, wall, tile=(4, 4), depth=1.6, pointed=True, segs=8)
    m.cap(S.rect(W, W), y0 + H, wall, tile=(4, 4))
    # parapet band
    m.prism(S.rect(W + 0.2, W + 0.2), y0 + H - 0.1, y0 + H + 0.8, wall, tile=(4, 0.9), top=True)
    # drum and dome
    dr = W * 0.3
    S.drum(m, (0, y0 + H, 0), dr, dr * 0.7, wall, segments=16)
    tip = S.dome(m, (0, y0 + H + dr * 0.7, 0), dr, "bulb", M["dome_white"] if not red else M["marble_plain"],
                 segments=18, u_tiles=4)
    S.finial(m, (0, tip - 0.1, 0), dr * 0.6, M["gold"], kind="ball")
    # corner chhatris on the roof
    for sx in (-1, 1):
        for sz in (-1, 1):
            cm = chhatri(seed * 3 + sx + 2 * sz, M, size=W * 0.12, base_h=0.4, mat=wall,
                         dome_mat=M["dome_white"] if not red else wall)
            m.extend(cm, None, (sx * W * 0.38, y0 + H + 0.8, sz * W * 0.38))
    if seed % 3 != 2:
        for sx in (-1, 1):
            for sz in (-1, 1):
                c = (sx * (PW / 2 - 1.2), ph, sz * (PW / 2 - 1.2))
                mh = H * 1.5
                m.lathe([(1.1, 0), (0.9, mh * 0.33), (1.15, mh * 0.34), (1.15, mh * 0.37), (0.8, mh * 0.38), (0.7, mh * 0.7),
                         (0.95, mh * 0.71), (0.95, mh * 0.74), (0.6, mh * 0.75), (0.55, mh)], 10, wall, centre=c)
                cm = chhatri(seed + 17, M, size=1.4, base_h=0.0, mat=wall, dome_mat=M["dome_white"] if not red else wall)
                m.extend(cm, None, (c[0], ph + mh, c[2]))
    return m


def row_house(seed, M, tint=(1, 1, 1)):
    """Town house of the plains: 2-3 storeys, flat roof with a parapet and a black water tank,
    a shop shutter or a door on the ground floor, balconies (jharokha windows) above, a painted
    band, sometimes a cloth awning."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W = r.uniform(5.0, 8.0)
    D = r.uniform(7.0, 10.0)
    floors = int(r.integers(2, 4))
    fh = 3.1
    H = floors * fh
    S.walls(m, S.rect(W, D), 0, H, M["plaster"], tile=(3, 3), tint=tint, lo=0.6)
    S.flat_roof(m, S.rect(W, D), H, None, 0.9, M["plaster"], tile=(3, 3), tint=tint, roof_colour=(0.6, 0.56, 0.5))
    m.prism(S.rect(W, D), H, H + 0.9, M["plaster"], tile=(3, 3), top=False, colour=tuple(tint) + (1,))
    # painted band under the parapet
    S.window(m, (0, H - 0.5, -D / 2), (1, 0, 0), (0, 0, -1), W, 0.45, M["band"], offset=0.02)
    if seed % 3 == 0:
        S.window(m, (0, 0.0, -D / 2), (1, 0, 0), (0, 0, -1), W * 0.8, 2.6, M["shutter"], offset=0.03,
                 colour=(0.8, 0.85, 0.9, 1))
    else:
        S.window(m, (W * 0.25, 0.0, -D / 2), (1, 0, 0), (0, 0, -1), 1.1, 2.3, M["door"], offset=0.03)
        S.window(m, (-W * 0.2, 0.9, -D / 2), (1, 0, 0), (0, 0, -1), 0.9, 1.3, M["window"], offset=0.03)
    for f in range(1, floors):
        n = 2 if W > 6 else 1
        for k in range(n):
            x = -W / 2 + W * (k + 0.5) / n
            S.window(m, (x, f * fh + 0.3, -D / 2), (1, 0, 0), (0, 0, -1), 1.5, 2.3, M["jharokha"], offset=0.35,
                     colour=tuple(np.clip(np.array(tint) * 1.05, 0, 1)) + (1,))
            # balcony slab
            m.box((x, f * fh + 0.1, -D / 2 - 0.35), (1.9, 0.2, 0.75), M["plaster"], colour=tuple(tint) + (1,))
    for sx in (-1, 1):
        for f in range(floors):
            S.window(m, (sx * W / 2, f * fh + 1.0, 0), (0, 0, -sx), (sx, 0, 0), 0.8, 1.2, M["window"])
    # roof tank
    tx, tz = r.uniform(-W * 0.25, W * 0.25), r.uniform(0, D * 0.3)
    m.lathe([(0.7, H), (0.7, H + 1.3), (0.6, H + 1.45), (0.0, H + 1.5)], 10, M["tank"], centre=(tx, 0, tz))
    if seed % 2 == 1:
        m.quad((-W / 2, 2.9, -D / 2 - 0.02), (W / 2, 2.9, -D / 2 - 0.02), (W / 2, 2.6, -D / 2 - 1.6),
               (-W / 2, 2.6, -D / 2 - 1.6), M["awning"][seed % 4], normal=(0, 1, -0.2), double=True,
               uv=((0, 0), (256, 0), (256, 256), (0, 256)))
    return m


def bazaar_stall(seed, M):
    """Market stall: a wooden frame, a striped cloth awning, a counter of produce crates."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W = r.uniform(2.8, 4.2)
    D = r.uniform(1.8, 2.6)
    H = r.uniform(2.3, 2.7)
    wood = lib.shared()["wood_dark"]
    for sx in (-1, 1):
        for sz in (-1, 1):
            m.box((sx * (W / 2 - 0.08), -0.3, sz * (D / 2 - 0.08)), (0.1, H + 0.3 + (0.3 if sz > 0 else 0), 0.1), wood)
    aw = M["awning"][seed % len(M["awning"])]
    m.quad((-W / 2 - 0.2, H - 0.1, -D / 2 - 0.6), (W / 2 + 0.2, H - 0.1, -D / 2 - 0.6), (W / 2 + 0.2, H + 0.4, D / 2),
           (-W / 2 - 0.2, H + 0.4, D / 2), aw, normal=(0, 1, -0.3), double=True,
           uv=((0, 256), (256, 256), (256, 0), (0, 0)))
    m.box((0, 0.0, -D / 2 + 0.45), (W, 0.9, 0.9), M["crates"][seed % 2], mats={"top": M["crates"][seed % 2]})
    S.window(m, (0, 0.0, -D / 2 - 0.01), (1, 0, 0), (0, 0, -1), W, 0.9, M["crates"][(seed + 1) % 2], offset=0.0)
    m.box((0, 0.0, D / 2 - 0.2), (W, 1.6, 0.25), M["fabric"], colour=(0.85, 0.75, 0.6, 1))
    return m


def shrine(seed, M):
    """Roadside shrine: a whitewashed stepped plinth with a small niche shrine under a
    miniature shikhara or dome, painted saffron, with a flag on a bamboo pole."""
    r = np.random.default_rng(seed)
    m = Mesh()
    tint = [(1, 1, 1), (1.0, 0.75, 0.45), (1.0, 0.86, 0.7)][seed % 3]
    m.box((0, -1.0, 0), (2.4, 1.3, 2.4), M["plaster"], colour=tint + (1,))
    m.box((0, 0.3, 0), (1.6, 1.4, 1.6), M["plaster"], colour=tint + (1,))
    S.window(m, (0, 0.5, -0.8), (1, 0, 0), (0, 0, -1), 0.7, 0.9, M["arch_door"])
    if seed % 2 == 0:
        sq = S.stepped_square(0.8, 0.12, 1)
        rings = [([(x * (1 - (k / 5) ** 1.4 * 0.85), z * (1 - (k / 5) ** 1.4 * 0.85)) for x, z in sq], 1.7 + 1.8 * k / 5)
                 for k in range(6)]
        S.loft(m, rings, M["plaster"], tile=(1, 1), tint=tint)
        S.finial(m, (0, 3.5, 0), 0.6, M["gold"], kind="kalasha")
    else:
        tip = S.dome(m, (0, 1.7, 0), 0.75, "bulb", M["plaster"], segments=10, u_tiles=2, tint=tint)
        S.finial(m, (0, tip - 0.05, 0), 0.5, M["gold"], kind="kalasha")
    m.tube([np.array([1.0, 0.3, 1.0]), np.array([1.0, 5.5, 1.0])], [0.04, 0.03], 4, None, colour=(0.6, 0.55, 0.35, 1))
    m.card((1.0, 4.6, 1.0), (0, 1, 0), (0.8, 0, 0.6), 1.3, 0.9, M["flag"])
    return m


def haveli(seed, M):
    """Rajasthani haveli: a sandstone block of 3-4 storeys, rows of jharokha balconies, a
    carved band per floor, a crenellated parapet with corner chhatris, an arched doorway."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W = r.uniform(12, 18)
    D = r.uniform(12, 16)
    floors = int(r.integers(3, 5))
    fh = 3.3
    H = floors * fh
    wall = M["sandstone"]
    S.walls(m, S.rect(W, D), 0, H, wall, tile=(3, 3), lo=0.7)
    m.cap(S.rect(W, D), H, wall, tile=(3, 3))
    for f in range(1, floors + 1):
        m.prism(S.rect(W + 0.25, D + 0.25), f * fh - 0.35, f * fh - 0.05, M["frieze"], tile=(4, 0.3), top=False)
    for side, (o, along, out, L) in enumerate([((-W / 2, 0, -D / 2), (1, 0, 0), (0, 0, -1), W),
                                                ((W / 2, 0, -D / 2), (0, 0, 1), (1, 0, 0), D),
                                                ((-W / 2, 0, D / 2), (0, 0, -1), (-1, 0, 0), D)]):
        o, along, out = np.array(o, float), np.array(along, float), np.array(out, float)
        n = max(2, int(L / 3.2))
        for f in range(floors):
            for k in range(n):
                if side == 0 and f == 0 and abs(k - (n - 1) / 2) < 0.6:
                    continue
                c = o + along * L * (k + 0.5) / n + np.array([0, f * fh + (0.3 if f else 0.9), 0])
                if f == 0:
                    S.window(m, c, along, out, 0.9, 1.4, M["window"])
                else:
                    S.window(m, c, along, out, 1.5, 2.4, M["jharokha"], offset=0.4)
    S.window(m, (0, 0, -D / 2), (1, 0, 0), (0, 0, -1), 2.4, 3.6, M["arch_door"])
    # crenellated parapet
    for side in range(4):
        a = side * math.pi / 2
        R = np.array([[math.cos(a), 0, -math.sin(a)], [0, 1, 0], [math.sin(a), 0, math.cos(a)]])
        L = W if side % 2 == 0 else D
        L2 = D if side % 2 == 0 else W
        n = int(L / 1.2)
        for k in range(n):
            c = R @ np.array([-L / 2 + L * (k + 0.5) / n, H, -L2 / 2])
            m.box(c, (0.7, 0.9, 0.35), wall, yaw=-a)
    for sx in (-1, 1):
        for sz in (-1, 1):
            cm = chhatri(seed + 5 + sx + sz * 2, M, size=1.8, base_h=0.2, mat=wall)
            m.extend(cm, None, (sx * (W / 2 - 1.4), H, sz * (D / 2 - 1.4)))
    return m


def fort(seed, M):
    """Hill fort: an irregular ring of crenellated curtain walls with round tapering bastions,
    a gate tower, and a palace block with chhatris inside (landmark on a rise)."""
    r = np.random.default_rng(seed)
    m = Mesh()
    R = r.uniform(30, 45)
    n = int(r.integers(6, 9))
    pts = []
    for k in range(n):
        a = 2 * math.pi * k / n + r.uniform(-0.2, 0.2)
        rr = R * r.uniform(0.75, 1.1)
        pts.append((rr * math.cos(a), rr * math.sin(a)))
    wall_h = r.uniform(9, 13)
    wall = M["sandstone"]
    # curtain walls (thick: outer and inner faces), battered slightly
    outer = pts
    inner = [(x * 0.92, z * 0.92) for x, z in pts]
    S.loft(m, [(outer, -6.0), ([(x * 0.985, z * 0.985) for x, z in outer], wall_h)], wall, tile=(4, 4))
    S.loft(m, [([(x * 0.985, z * 0.985) for x, z in inner][::-1], wall_h), (inner[::-1], -2.0)], wall, tile=(4, 4))
    # wall walk
    for k in range(n):
        a, b = np.array(outer[k]) * 0.985, np.array(outer[(k + 1) % n]) * 0.985
        c, d = np.array(inner[(k + 1) % n]) * 0.985, np.array(inner[k]) * 0.985
        q = [np.array([p[0], wall_h, p[1]]) for p in (a, b, c, d)]
        m.quad(q[0], q[1], q[2], q[3], wall, normal=(0, 1, 0))
        # merlons
        L = np.linalg.norm(b - a)
        e = (b - a) / L
        for j in range(int(L / 1.6)):
            p = a + e * (j + 0.5) * 1.6
            m.box((p[0], wall_h, p[1]), (0.8, 1.1, 0.5), wall, yaw=-math.atan2(e[1], e[0]))
    # bastions at the corners
    for k, (x, z) in enumerate(pts):
        br = r.uniform(4.0, 6.0)
        m.lathe([(br * 1.15, -6.0), (br, wall_h + 1.0), (br * 1.05, wall_h + 1.3), (br * 1.05, wall_h + 2.2)], 12, wall,
                centre=(x, 0, z), u_tiles=4)
        ring = [(x + px, z + pz) for px, pz in S.polygon_ring(12, br * 1.05)]
        m.cap(ring, wall_h + 2.2, wall, tile=(4, 4))
        if k % 2 == 0:
            cm = chhatri(seed + k, M, size=2.4, base_h=0.0, mat=wall)
            m.extend(cm, None, (x, wall_h + 2.2, z))
    # palace block with chhatris
    pw, pd, ph = R * 0.6, R * 0.45, wall_h + r.uniform(6, 10)
    S.walls(m, S.rect(pw, pd, 0, 0), 0, ph, wall, tile=(3, 3), lo=0.75)
    m.cap(S.rect(pw, pd), ph, wall, tile=(3, 3))
    for k in range(int(pw / 3.5)):
        for f in range(2):
            c = np.array([-pw / 2 + pw * (k + 0.5) / int(pw / 3.5), wall_h + 1.0 + f * 3.4, -pd / 2])
            S.window(m, c, (1, 0, 0), (0, 0, -1), 1.5, 2.4, M["jharokha"], offset=0.4)
    for sx in (-1, 1):
        cm = chhatri(seed + 31 + sx, M, size=3.0, base_h=0.0, mat=wall)
        m.extend(cm, None, (sx * pw * 0.3, ph, 0))
    return m


def tea_rows(seed, M, length=24.0, rows=5, gap=1.6):
    """A block of tea-bush hedges: rounded rows (lofted half-ellipses) along local x, the
    leaf texture on top, cut ends."""
    m = Mesh()
    r = np.random.default_rng(seed)
    mat = lib.define("in/tea_hedge", P.p_hedge, size=(128, 128), cls=P.FOLIAGE, tint=True, shape="oval", count=260,
                     leaf_size=0.08, light="#6aa848", dark="#2a5022", spread=2.0, base="#24401a")
    for k in range(rows):
        z = (k - (rows - 1) / 2) * gap
        h = r.uniform(0.9, 1.15)
        w = 0.55
        prof = [(-w, -0.2), (-w * 0.95, h * 0.55), (-w * 0.6, h * 0.92), (0.0, h), (w * 0.6, h * 0.92), (w * 0.95, h * 0.55),
                (w, -0.2)]
        nseg = max(2, int(length / 2.0))
        for i in range(nseg):
            x0 = -length / 2 + length * i / nseg
            x1 = x0 + length / nseg
            wob = [r.uniform(-0.06, 0.06) for _ in prof]
            for j in range(len(prof) - 1):
                (za, ya), (zb, yb) = prof[j], prof[j + 1]
                p = [np.array([x0, ya + wob[j], z + za]), np.array([x1, ya + wob[j], z + za]),
                     np.array([x1, yb + wob[j + 1], z + zb]), np.array([x0, yb + wob[j + 1], z + zb])]
                nrm = np.array([0, zb - za, -(yb - ya)])
                nrm = norm(nrm) if nrm[1] >= 0 else -norm(nrm)
                m.quad(p[0], p[1], p[2], p[3], mat, normal=nrm, colour=(0.75 + 0.25 * j / 6,) * 3 + (1,),
                       uv=((0, 256), (256, 256), (256, 0), (0, 0)), alpha=False)
    return m


# =============================================================================================

@register
class India(Kit):
    regions = ("india_plains", "india_hills", "rajasthan")
    contradicts_words = ("cact", "pino", "pine", "snow", "neve", "a2nfor", "casino", "neon", "vegas", "giza", "abet")
    budget_shares = {"grass": 0.12, "tree": 0.32, "building": 0.36, "rock": 0.05, "prop": 0.09, "far": 0.06}

    def ground(self):
        M = materials()
        if self.region == "rajasthan":
            return {"base": [(M["sand"], 0.6), (M["dust"], 0.4)], "verge": M["verge"], "verge_width": 4.0,
                    "rock": M["rock"], "patch_scale": 90.0}
        if self.region == "india_hills":
            return {"base": [(M["tea"], 0.55), (M["field"], 0.25), (M["laterite"], 0.2)], "verge": M["verge"],
                    "verge_width": 4.0, "rock": M["rock"], "patch_scale": 70.0}
        return {"base": [(M["field"], 0.35), (M["laterite"], 0.3), (M["paddy"], 0.15), (M["dust"], 0.2)],
                "verge": M["verge"], "verge_width": 5.0, "rock": M["rock"], "patch_scale": 60.0,
                "far": [(M["field"], 0.6), (M["dust"], 0.4)], "far_d": 160.0}

    def build_elements(self):
        M = materials()
        E = {}
        tints_house = [(1.0, 0.62, 0.72), (0.55, 0.85, 0.85), (1.0, 0.78, 0.4), (0.7, 0.9, 0.55), (0.6, 0.72, 1.0),
                       (1.0, 0.95, 0.85), (0.95, 0.55, 0.45)]
        E["banyan"] = C.tree("banyan", variants=2, radius=9.0, scale=(0.9, 1.1))
        E["banyan"].lateral = 9.0   # aerial roots reach out under the whole crown
        E["neem"] = C.tree("neem", variants=3)
        E["coconut"] = C.tree("coconut", variants=3, radius=1.5)
        E["date"] = C.tree("date_palm", variants=2, radius=1.5)
        E["mango"] = C.tree("mango", variants=2)
        E["khejri"] = C.tree("acacia_umbrella", variants=2, seed0=31, scale=(0.7, 0.9))
        E["scrub"] = C.tree("acacia_scrub", variants=2)
        E["bamboo"] = C.tree("bamboo", variants=3, radius=2.0)
        E["banana"] = C.tree("banana", variants=2, radius=1.5)
        E["temple"] = Element("shikhara_temple", lambda v: shikhara_temple(v * 7 + 3, M, painted=(v % 3 == 2),
                                                                              tint=[(1, 1, 1), (1, 1, 1), (1, 0.82, 0.55)][v % 3]
                                                                              ).proto("temple"),
                              4, category="building", radius=12.0, max_slope=10, max_step=2.5, face_road=True,
                              yaw_jitter=0.15, landmark=True, tag="india/shikhara_temple", mirror=False,
                              scale=(1.5, 1.8))
        E["tomb"] = Element("mughal_tomb", lambda v: mughal_tomb(v * 5 + 1, M).proto("tomb"), 3, category="building",
                            radius=22.0, max_slope=8, max_step=3.0, face_road=True, yaw_jitter=0.1, landmark=True,
                            tag="india/mughal_tomb", mirror=False, scale=(1.05, 1.2))
        E["milestone"] = Element("milestone", lambda v: _milestone(v, M).proto("milestone"), 4, category="prop",
                                 radius=0.6, max_slope=25, face_road=True, yaw_jitter=0.1, mirror=False, d_min=1.5)
        E["lowwall"] = Element("low_wall", lambda v: _low_wall(v, M).proto("low_wall"), 3, category="prop", radius=4.0, lateral=0.5,
                               max_slope=20, mirror=False, d_min=2.0, base="centre", sink=0.0, yaw_jitter=0.0)
        E["chhatri"] = Element("chhatri", lambda v: chhatri(v * 3 + 1, M).proto("chhatri"), 4, category="building",
                               radius=2.6, max_slope=14, max_step=1.0, scale=(0.9, 1.3))
        E["house"] = Element("row_house", lambda v: row_house(v * 11 + 2, M).proto("house"), 8, category="building",
                             radius=5.5, max_slope=10, max_step=1.5, face_road=True, yaw_jitter=0.06, tints=tints_house,
                             mirror=True)
        E["stall"] = Element("bazaar_stall", lambda v: bazaar_stall(v + 1, M).proto("stall"), 6, category="prop",
                             radius=2.6, max_slope=10, max_step=0.8, face_road=True, yaw_jitter=0.1, d_min=3.0)
        E["shrine"] = Element("roadside_shrine", lambda v: shrine(v, M).proto("shrine"), 3, category="prop", radius=1.8,
                              max_slope=14, max_step=0.8, face_road=True, yaw_jitter=0.2, d_min=3.0, mirror=False)
        E["haveli"] = Element("haveli", lambda v: haveli(v * 3 + 2, M).proto("haveli"), 3, category="building",
                              radius=10.0, max_slope=8, max_step=2.0, face_road=True, yaw_jitter=0.08,
                              tints=[(1, 1, 1), (1.0, 0.9, 0.8), (0.95, 0.85, 0.85)], mirror=False)
        E["fort"] = Element("hill_fort", lambda v: fort(v * 13 + 5, M).proto("fort"), 2, category="far", radius=50.0,
                            max_slope=25, landmark=True, tag="india/hill_fort", mirror=False, base="min", sink=2.0,
                            d_min=60.0)
        E["dhaba"] = Element("sign_dhaba", lambda v: _sign(M["sign_dhaba" if v == 0 else "sign_yatra"]).proto("sign"), 2,
                             category="prop", radius=1.5, face_road=True, yaw_jitter=0.1, mirror=False, d_min=2.0)
        E["tea"] = Element("tea_rows", lambda v: tea_rows(v + 1, M).proto("tea"), 3, category="grass", radius=12.0,
                           max_slope=24, face_road=True, yaw_jitter=0.1, mirror=False, d_min=3.0, base="centre")
        E["grass"] = C.tufts("green", variants=3, height=(0.5, 0.9), width=(0.9, 1.4))
        E["grass_dry"] = C.tufts("dry", variants=2, height=(0.6, 1.0), width=(1.0, 1.5))
        E["grass_field"] = C.tufts("green_field", variants=2, height=(0.5, 0.8), width=(3.0, 4.0), radius=1.2,
                                   name="grass_field")
        E["hills"] = C.far_hills(M["hill"], "inselberg", variants=3, w=(220, 380), h=(25, 60), name="hills_green")
        E["boulder"] = C.boulders(M["rock"], variants=3)
        return E

    def recipe(self, P, leg, grid, opts, spots):
        E = self.elements()
        rng = P.rng
        cb = P.cat_budget
        raj = self.region == "rajasthan"
        hills = self.region == "india_hills"
        # landmarks: temple, tomb or fort (not the ones of the previous legs)
        choices = [E["fort"], E["temple"], E["tomb"]] if raj else ([E["temple"], E["tomb"]] if hills else
                                                                    [E["tomb"], E["temple"]])
        choices = [e for e in choices if e.tag not in P.avoid] or choices
        used = []
        for el in choices[:2]:
            free = [s for s in spots if all(math.hypot(s[0] - u[0], s[1] - u[1]) > 160 for u in used)]
            got = P.landmark(el, free)
            if got:
                used.append(got)
        # a town / bazaar stretch: houses both sides close to the road, stalls in front, shrine
        sec = leg.section or (0.0, leg.length)
        n_town = 1 + int(leg.length / 1700)
        for t in range(n_town):
            s0 = rng.uniform(sec[0] + 50, max(sec[0] + 51, sec[1] - 300))
            for side in (1, -1):
                el = E["haveli"] if raj else E["house"]
                for run in P.along(11.0 if not raj else 16.0, side=side, spacing=9.5 if not raj else 21.0,
                                   s_range=(s0, s0 + 240), radius=5.0, max_slope=10):
                    for (px, py, pz) in run:
                        P.place(el, px, pz, cat_budget=cb["building"])
                for run in P.along(7.5, side=side, spacing=7.0, s_range=(s0 + 10, s0 + 200), radius=2.4, max_slope=10):
                    for (px, py, pz) in run:
                        if rng.random() < 0.6:
                            P.place(E["stall"], px, pz, cat_budget=cb["prop"])
            P.line(E["dhaba"], 6.0, s_range=(s0 - 60, s0 - 20), spacing=40, side=1)
        P.scatter([(E["shrine"], 1)], band=(3, 14), density=0.25, cat_budget=cb["prop"])
        P.scatter([(E["chhatri"], 1)], band=(20, 140), density=0.15 if raj else 0.04, cat_budget=cb["building"])
        P.scatter([(E["house"] if not raj else E["haveli"], 1)], band=(20, 90), density=0.25, cat_budget=cb["building"])
        # trees
        if raj:
            P.scatter([(E["khejri"], 3), (E["date"], 1), (E["scrub"], 2)], band=(6, 400), density=1.5,
                      cat_budget=cb["tree"], noise=(110, 0.35))
        elif hills:
            for off in (5.0, 7.5):
                for side in (1, -1):
                    for run in P.along(off + 12.0, side=side, spacing=26.0, radius=11.0, max_slope=24):
                        for (px, py, pz) in run:
                            P.place(E["tea"], px, pz, cat_budget=cb["grass"])
            P.scatter([(E["bamboo"], 2), (E["neem"], 2), (E["banyan"], 0.4), (E["banana"], 1)], band=(6, 60),
                      density=2.0, cat_budget=cb["tree"], noise=(80, 0.3))
            P.scatter([(E["neem"], 2), (E["bamboo"], 1)], band=(60, 400), density=3.0, cat_budget=cb["tree"],
                      noise=(120, 0.3))
        else:
            P.scatter([(E["banyan"], 0.6), (E["neem"], 3), (E["coconut"], 3), (E["mango"], 2), (E["banana"], 1)],
                      band=(6, 40), density=2.6, cat_budget=cb["tree"])
            P.scatter([(E["coconut"], 3), (E["neem"], 2), (E["mango"], 2)], band=(40, 400), density=2.2,
                      cat_budget=cb["tree"], noise=(120, 0.3))
        # grass and fields
        mix = [(E["grass_dry"], 3)] if raj else [(E["grass"], 3), (E["grass_field"], 2), (E["grass_dry"], 1)]
        P.scatter(mix, band=(1.5, 30), density=220 if not raj else 60, cat_budget=cb["grass"], noise=(40, 0.35),
                  reserve=False)
        P.scatter([(E["boulder"], 1)], band=(4, 60), density=0.3 if raj else 0.1, cat_budget=cb["rock"])
        P.scatter([(E["hills"], 1)], band=(240, 420), density=0.03, cat_budget=cb["far"])


def _sign(mat):
    m = Mesh()
    for sx in (-1, 1):
        m.tube([np.array([sx * 1.0, -0.4, 0]), np.array([sx * 1.0, 2.6, 0])], [0.05, 0.05], 5, None,
               colour=(0.45, 0.42, 0.4, 1))
    m.quad((-1.3, 1.7, 0), (1.3, 1.7, 0), (1.3, 2.35, 0), (-1.3, 2.35, 0), mat, normal=(0, 0, -1))
    m.quad((1.3, 1.7, 0.02), (-1.3, 1.7, 0.02), (-1.3, 2.35, 0.02), (1.3, 2.35, 0.02), None, normal=(0, 0, 1),
           colour=(0.55, 0.55, 0.55, 1))
    return m


def _milestone(v, M):
    """Indian roadside milestone: a white stone with a rounded saffron / yellow top and a painted
    distance in Devanagari (generic: a number and the word for km)."""
    m = Mesh()
    top = ["#f0a020", "#e8c030", "#d84a2a", "#f0a020"][v % 4]
    face = lib.define("in/milestone_%d" % v, P.p_sign, size=(32, 48), cls=P.SIGN, tint=False,
                      text="%d" % (12 + 17 * v), second="किमी", script=DEVANAGARI, bg="#f2f0ea", fg="#1a1a1a",
                      font_scale=0.36, second_scale=0.22, weather=0.4)
    m.box((0, -0.3, 0), (0.55, 1.0, 0.22), M["plaster"], colour=(1, 1, 1, 1))
    m.lathe([(0.27, 0.0), (0.27, 0.05), (0.2, 0.22), (0.0, 0.3)], 8, None, centre=(0, 0.7, 0), scale_xz=(1.0, 0.42),
            colour=tuple(P._c(top)) + (1,))
    m.quad((-0.24, 0.05, -0.115), (0.24, 0.05, -0.115), (0.24, 0.65, -0.115), (-0.24, 0.65, -0.115), face,
           normal=(0, 0, -1))
    return m


def _low_wall(v, M):
    """Low whitewashed boundary wall with a painted band and pillars every few metres."""
    m = Mesh()
    L = 8.0
    tint = [(1.0, 0.97, 0.9), (1.0, 0.84, 0.66), (1.0, 0.75, 0.62)][v % 3]
    S.walls(m, [(-L / 2, -0.15), (L / 2, -0.15), (L / 2, 0.15), (-L / 2, 0.15)], 0.0, 1.0, M["plaster"],
            tile=(2.5, 2.5), plinth=0.5, lo=0.75, tint=tint)
    m.cap([(-L / 2, -0.15), (L / 2, -0.15), (L / 2, 0.15), (-L / 2, 0.15)], 1.0, M["plaster"], tile=(2, 2))
    S.window(m, (0, 0.55, -0.15), (1, 0, 0), (0, 0, -1), L, 0.3, M["band"], offset=0.01)
    for k in range(3):
        x = -L / 2 + L * k / 2
        m.box((x, -0.3, 0), (0.45, 1.6, 0.45), M["plaster"], colour=tuple(tint) + (1,))
    return m


def _india_r2(cls):
    def slot_buildings(self):
        E = self.elements()
        if self.region == "rajasthan":
            return [(E["house"], "small"), (E["haveli"], "large"), (E["chhatri"], "small")]
        return [(E["house"], "small"), (E["haveli"], "large"), (E["temple"], "large")]

    def line_element(self, kind):
        return self.elements()["lowwall"]

    def roadside_spec(self):
        E = self.elements()
        return [(E["house"], (10.5, 15.0), 34.0, 0.55), (E["stall"], (7.0, 9.0), 42.0, 0.45),
                (E["shrine"], (6.5, 9.0), 150.0, 0.65), (E["milestone"], (5.0, 5.6), 230.0, 0.95),
                (E["dhaba"], (5.5, 7.0), 420.0, 0.6), (E["lowwall"], (5.0, 7.0), 70.0, 0.35),
                (E["chhatri"], (9.0, 22.0), 260.0, 0.45)]

    def near_trees(self):
        E = self.elements()
        if self.region == "rajasthan":
            return [(E["khejri"], 3.0), (E["date"], 1.0), (E["neem"], 1.0)]
        return [(E["neem"], 3.0), (E["banyan"], 1.2), (E["coconut"], 3.0), (E["mango"], 2.0)]

    cls.slot_buildings = slot_buildings
    cls.line_element = line_element
    cls.roadside_spec = roadside_spec
    cls.near_trees = near_trees
    return cls


_india_r2(India)


def _india_sign(self):
    if not hasattr(self, "_hoarding"):
        self._hoarding = C.hoarding("in_hoarding", "शुभ यात्रा", "धीरे चलें", bg=["#f0c020", "#2a7ab0", "#d83a5a"],
                                    fg=["#a0201a", "#f4f0e0", "#f8f0d8"], script=DEVANAGARI)
    return self._hoarding


India.sign_element = _india_sign
