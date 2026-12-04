"""The other regions, built from the shared blocks:

sahel        desert-edge villages: adobe houses with protruding beams, a mud mosque of the
             Sudano-Sahelian style (buttresses with beams, conical pinnacles), granaries, thorn
             fences, date palms, baobabs, acacias, sparse dry grass on laterite sand
equatorial   equatorial forest edge (Africa): dense jungle trees, bananas, palms, red earth,
             thatched huts, termite mounds
amazon_edge  the same forest edge in South America, with stilt houses on the riverside
andes        adobe villages with red tile roofs, colonial churches with twin bell towers, stone
             walls, bunch grass (ichu), eucalyptus, snow-capped volcano cones far away
atacama      salt flats, red rock outcrops and mesas, volcano cones, sparse tufts
patagonia    grass steppe (coiron tufts), wind-bent trees, wire fences, estancia houses with
             corrugated roofs, distant snowy peaks
usa_prairie  wheat and grass, red gambrel barns, grain bins, water towers with made-up town
             names, billboards with made-up texts, windmill pumps, cottonwoods, grain elevator
usa_southwest mesas and buttes, pueblo-style adobe, a chrome diner and motel signs (made-up),
             billboards, junipers, desert scrub
usa_appalachia autumn woods (red, orange, yellow), white wooden church with a steeple, barns,
             farmhouses with porches, board fences
china        pagodas with upturned eaves, rice terraces, bamboo groves, farmhouses with grey tile
             roofs and upturned ridges, karst towers far away
"""

import math

import numpy as np

from .. import features as FT
from .. import lib
from .. import painter as P
from .. import plants as PLT
from .. import shells as S
from ..geom import Mesh, norm, yaw_matrix
from ..placement import Element
from . import Kit, register
from . import common as C
from . import savanna as SAV


def M_():
    d = lib.define
    M = {}
    g = C.ground_mat
    # grounds
    M["sahel_sand"] = g("x/sahel_sand", colours=("#c89a62", "#d4aa72", "#b88a56", "#c88050"), scale=4.0, grass=0.35,
                        grass_colours=("#b8a060", "#8a7a48"), streaks=0.4, streak_colour="#e0bc88", pebbles=0.08,
                        pebble_colour=("#8a6a50", "#5a4a3a"))
    M["laterite"] = g("x/laterite", colours=("#a8582e", "#b8683a", "#8a4828"), scale=4.0, pebbles=0.3,
                      pebble_colour=("#7a5a44", "#4a3a2e"), grass=0.4, grass_colours=("#8a8a40", "#6a7034"))
    M["jungle_floor"] = g("x/jungle_floor", colours=("#3e4a24", "#4a5a2a", "#5a4a2e", "#2e3a1e"), scale=5.0, grass=1.6,
                          grass_colours=("#4a7a2a", "#6a9a38", "#2a4a1a"), tufts=0.4, tuft_colour="#2a4a1a",
                          dirt=False)
    M["red_mud"] = g("x/red_mud", colours=("#8a4a2a", "#9a5a34", "#7a3e22"), scale=4.0, cracks=0.2, crack_colour="#5a2a18",
                     wet=0.3)
    M["puna"] = g("x/puna", colours=("#a8946a", "#b8a478", "#8a7a58", "#9a8a60"), scale=4.0, grass=1.2,
                  grass_colours=("#d0bc88", "#a89460", "#c8b47c"), grass_len=0.04, pebbles=0.2,
                  pebble_colour=("#8a8070", "#5a5448"), dirt=False)
    M["salt"] = g("x/salt_flat", colours=("#ece8e0", "#e0dad0", "#f4f2ec"), scale=3.0, crust=1.0, crust_colour="#f2f0ea",
                  contrast=0.5)
    M["atacama"] = g("x/atacama", colours=("#b07a54", "#c08a62", "#9a6a48", "#a8604a"), scale=4.0, pebbles=0.5,
                     pebble_colour=("#7a5a48", "#5a4438"), streaks=0.4, streak_colour="#c8a080", cracks=0.15)
    M["pampa"] = g("x/patagonia", colours=("#a0985e", "#b0a46a", "#8a8450", "#9a8a5a"), scale=4.0, grass=1.5,
                   grass_colours=("#c4b880", "#8a8a50", "#b0a870"), grass_len=0.04, dirt=False)
    M["prairie"] = g("x/prairie", colours=("#b0a050", "#c4b060", "#9a8c48"), scale=4.0, grass=1.8,
                     grass_colours=("#d8c470", "#a89848", "#e4d088", "#8a9048"), grass_len=0.045, streaks=0.3,
                     streak_colour="#dccc8a", dirt=False)
    M["wheat"] = g("x/wheat", colours=("#d4b460", "#e0c070", "#c4a050"), scale=6.0, grass=2.4,
                   grass_colours=("#ecd080", "#c8a450", "#f0dc98"), grass_len=0.03, streaks=0.8, streak_colour="#b89848",
                   dirt=False)
    M["desert_sw"] = g("x/desert_sw", colours=("#c08458", "#d09468", "#a87048"), scale=4.0, pebbles=0.35,
                       pebble_colour=("#8a6a54", "#5a4a40"), grass=0.3, grass_colours=("#8a8a50", "#6a6a40"))
    M["leaf_litter"] = g("x/leaf_litter", colours=("#7a5a34", "#8a4a2a", "#9a7a3a", "#5a4a2e"), scale=5.0, grass=1.0,
                         grass_colours=("#c8642a", "#d89a3a", "#8a3a1a", "#e0b84a"), grass_len=0.025, dirt=False)
    M["meadow"] = g("x/meadow", colours=("#6a8a3e", "#7e9a48", "#587834"), scale=4.0, grass=1.8,
                    grass_colours=("#8aac50", "#5a7a30", "#a0b860"), grass_len=0.04, dirt=False)
    M["paddy"] = d("x/paddy", P.p_water, size=(128, 128), hd=8, cls=P.GRASS, tint=False, deep="#3a5a40", shallow="#7a9a4a",
                   sky="#c0d0c0", waves=0.4, murky=0.6, murky_colour="#7aa040")
    M["china_soil"] = g("x/china_soil", colours=("#8a6a48", "#9a7a54", "#6a5a3a"), scale=4.0, grass=1.0,
                        grass_colours=("#6a9a3a", "#4a7a2a"), dirt=False)
    M["verge_grey"] = g("x/verge_grey", colours=("#8a8278", "#9a9286", "#6e685e"), scale=3.0, pebbles=0.5,
                        pebble_colour=("#b0a89c", "#5a5650"))
    M["verge_red"] = g("x/verge_red", colours=("#9a5a3a", "#aa6a48", "#7a4a30"), scale=3.0, pebbles=0.5,
                       pebble_colour=("#a08a78", "#6a5448"))
    M["snow"] = d("x/snow_cap", P.p_ground, size=(64, 64), cls=P.OTHER, tint=False, colours=("#eef0f4", "#dfe4ec", "#f6f8fa"),
                  scale=3.0, contrast=0.5)
    M["rock_red"] = d("x/rock_red", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#a85a3a", "#c06e4a", "#8a4a30"),
                      strata=0.75, strata_scale=10.0, cracks=0.4)
    M["mesa_cliff"] = d("x/mesa_cliff", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#b0603e", "#c87650", "#8e4a30",
                                                                                   "#d89068"),
                        strata=0.9, strata_scale=6.0, cracks=0.12, streaks=0.9)
    M["rock_grey"] = d("x/rock_grey", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#7a746a", "#8e887c", "#5e5a52"),
                       cracks=0.5, lichen=0.3)
    M["rock_dark"] = d("x/rock_volcanic", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#5a4a44", "#6a5a50", "#4a3e3a"),
                       cracks=0.3, streaks=0.4)
    M["karst"] = d("x/karst", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#6a7a4a", "#8a9a5a", "#9a9488"),
                   lichen=0.8, lichen_colour="#4a6a2a", streaks=0.7)
    # walls and roofs
    M["adobe"] = d("x/adobe", P.p_adobe, size=(128, 128), cls=P.FACADE, base="#c08a5a", straw=0.5, cracks=0.5)
    M["adobe_light"] = d("x/adobe_light", P.p_adobe, size=(128, 128), cls=P.FACADE, base="#e0c49c", straw=0.3, wash=0.5)
    M["whitewash"] = d("x/whitewash", P.p_plaster, size=(128, 128), cls=P.FACADE, base="#f4f2ec", stains=0.5)
    M["tiles"] = d("x/tiles", P.p_roof, size=(128, 128), cls=P.BRICK, kind="pantile",
                   colours=("#a8583a", "#b86848", "#984c30"), moss=0.1)
    M["grey_tiles"] = d("x/grey_tiles", P.p_roof, size=(128, 128), cls=P.BRICK, kind="pantile",
                        colours=("#5a5e62", "#4e5256", "#686c70"), moss=0.2)
    M["thatch"] = SAV.materials()["thatch"]
    M["corrugated"] = lib.shared()["corrugated"]
    M["corr_red"] = d("x/corrugated_red", P.p_corrugated, size=(128, 128), cls=P.METAL, paint="#a83a2a", rust=0.3)
    M["clapboard"] = d("x/clapboard", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#c8c4b8", paint="#f2f0ea",
                       peel=0.15, boards=12)
    M["barn_red"] = d("x/barn_red", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#8a2a1e", paint="#a8301e",
                      vertical=True, peel=0.25, boards=10)
    M["shingle"] = d("x/shingle", P.p_roof, size=(128, 128), cls=P.WOOD, kind="shingle",
                     colours=("#5a5048", "#4a423a", "#6a6058"))
    M["metal"] = d("x/galvanised", P.p_metal, size=(64, 64), cls=P.METAL, colour="#b8bcc0", rust=0.15, panels=6)
    M["chrome"] = d("x/chrome", P.p_corrugated, size=(64, 64), cls=P.METAL, colour="#d8dce0", rust=0.0, ribs=20)
    M["stone"] = d("x/stone_wall", P.p_stone, size=(128, 128), cls=P.BRICK, kind="rubble",
                   colours=("#9a9284", "#8a8274", "#aaa292"), mortar="#7a7266")
    M["red_lacquer"] = d("x/red_lacquer", P.p_flat, size=(32, 32), cls=P.WOOD, colour="#9a2a1e", noise=0.06)
    M["wood"] = lib.shared()["wood"]
    M["wood_dark"] = lib.shared()["wood_dark"]
    M["window"] = d("x/window", P.p_window, size=(32, 48), cls=P.FACADE, tint=False, style="plain", frame="#ece8e0",
                    glass="#2a3440", panes=(2, 2))
    M["window_small"] = d("x/window_small", P.p_window, size=(32, 32), cls=P.FACADE, tint=False, style="small",
                          frame="#7a5034")
    M["door"] = d("x/door", P.p_door, size=(32, 64), cls=P.WOOD, tint=False, style="planks", colour="#5a3e28",
                  frame="#6a4a30")
    M["church_win"] = d("x/church_window", P.p_window, size=(32, 64), cls=P.FACADE, tint=False, style="plain", arch=True,
                        frame="#ece6da", glass="#2a3038", panes=(1, 3), alpha=True)
    M["church_door"] = d("x/church_door", P.p_door, size=(48, 96), cls=P.WOOD, tint=False, style="double",
                         colour="#4a2a1a", frame="#ece6da", arch=True, alpha=True)
    M["diner_win"] = d("x/diner_window", P.p_window, size=(64, 32), cls=P.FACADE, tint=False, style="plain",
                       frame="#e8e8e8", glass="#3a4a5a", panes=(4, 1), sill=False)
    signs = [("BIG SKY DINER", "OPEN 24 HOURS  -  PIE & COFFEE", ("#1a3a6a", "#c83a2a"), "cup"),
             ("MOONLIGHT MOTEL", "VACANCY  -  POOL  -  NEXT EXIT", ("#2a1a4a", "#6a3a8a"), "stars"),
             ("RED ROCK RANCH", "TRAIL RIDES  -  12 MILES", ("#c8642a", "#f0c050"), "sun"),
             ("HANK'S FUEL", "LAST GAS FOR 80 MILES", ("#1a5a3a", "#e8d850"), "sun"),
             ("PRAIRIE SEED CO.", "GROWING SINCE 1921", ("#3a6a2a", "#d8c060"), "mountains"),
             ("CASCADE CABINS", "LAKE VIEW  -  FISHING", ("#1a4a6a", "#8ac0d8"), "mountains")]
    M["billboards"] = [d("x/billboard_%d" % k, P.p_billboard, size=(128, 64), cls=P.SIGN, tint=False, text=t, sub=s,
                         bg=b, art=a) for k, (t, s, b, a) in enumerate(signs)]
    towns = ["MILLBROOK", "PINE HOLLOW", "GRANTVILLE", "DRY CREEK"]
    M["tower_names"] = [d("x/tower_name_%d" % k, P.p_sign, size=(128, 32), cls=P.SIGN, tint=False, text=t, bg="#d8dcd8",
                          fg="#2a3a5a", font_scale=0.6, weather=0.3) for k, t in enumerate(towns)]
    M["diner_sign"] = d("x/diner_sign", P.p_sign, size=(128, 32), cls=P.SIGN, tint=False, text="DINER", bg="#c83a2a",
                        fg="#f8f0d8", border="#f0f0f0", font_scale=0.7)
    M["hay"] = d("x/hay", P.p_thatch, size=(64, 64), cls=P.GRASS, colour="#c8aa64", dark="#8a7040", layers=4)
    M["jali"] = d("x/lattice", P.p_jali, size=(64, 64), cls=P.WOOD, tint=False, alpha=True, colour="#6a2a1e", cell=6,
                  kind="diamond")
    M["gold"] = d("x/gold", P.p_dome, size=(32, 32), cls=P.METAL, tint=False, pattern="gold", colour="#d8a830")
    return M


# =============================================================================================
# Buildings of these regions

def adobe_house(seed, M, beams=True, tiled=False):
    """Flat-roofed adobe house (Sahel, Andes, Southwest): thick mud walls, a parapet, wooden
    beams (vigas / toron) poking out under the roof line, small windows, a plank door. tiled:
    an Andean single-pitch / gable tile roof instead."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D = r.uniform(5, 9), r.uniform(4.5, 7)
    H = r.uniform(2.6, 3.4) * (2 if seed % 5 == 0 and not tiled else 1)
    wall = M["adobe_light"] if seed % 3 == 1 else M["adobe"]
    if tiled:
        S.house(m, W, D, 1, H, wall, "gable" if seed % 2 else "shed", M["tiles"], pitch=22, overhang=0.4,
                win_mat=M["window_small"], door_mat=M["door"], win_size=(0.6, 0.7), wall_tile=(2.5, 2.5), rng=r,
                windows_back=False)
        return m
    S.walls(m, S.rect(W, D), 0, H, wall, tile=(2.5, 2.5), lo=0.7)
    S.flat_roof(m, S.rect(W, D), H, None, 0.5, wall, tile=(2.5, 2.5), roof_colour=(0.62, 0.48, 0.34))
    # rounded parapet top
    m.prism(S.rect(W, D), H, H + 0.5, wall, tile=(2.5, 2.5), top=False)
    if beams:
        for k in range(int(W / 0.9)):
            x = -W / 2 + 0.45 + k * 0.9
            m.tube([np.array([x, H - 0.35, -D / 2 + 0.3]), np.array([x, H - 0.35, -D / 2 - 0.5])], [0.08, 0.07], 5,
                   M["wood_dark"])
    S.window(m, (W * 0.2, 0, -D / 2), (1, 0, 0), (0, 0, -1), 0.9, 1.9, M["door"])
    S.window(m, (-W * 0.25, 1.2, -D / 2), (1, 0, 0), (0, 0, -1), 0.6, 0.6, M["window_small"])
    for sx in (-1, 1):
        S.window(m, (sx * W / 2, 1.3, 0), (0, 0, -sx), (sx, 0, 0), 0.5, 0.5, M["window_small"])
    return m


def mud_mosque(seed, M):
    """Sudano-Sahelian mud mosque: a battered hall with buttress pillars ending in conical
    pinnacles, a tall pyramidal minaret tower studded with wooden beams (toron)."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D, H = r.uniform(16, 22), r.uniform(14, 18), r.uniform(5, 7)
    S.loft(m, [(S.rect(W + 0.8, D + 0.8), -1.6), (S.rect(W, D), H)], M["adobe"], tile=(3, 3))
    m.cap(S.rect(W, D), H, M["adobe"], tile=(3, 3))
    for side in range(4):
        L = W if side % 2 == 0 else D
        n = int(L / 2.6)
        for k in range(n + 1):
            u = -L / 2 + L * k / n
            p = {0: (u, -D / 2), 1: (W / 2, u), 2: (-u, D / 2), 3: (-W / 2, -u)}[side]
            m.lathe([(0.55, -1.0), (0.45, H), (0.32, H + 1.4), (0.0, H + 2.4)], 6, M["adobe"], centre=(p[0], 0, p[1]))
        for k in range(n * 2):
            u = -L / 2 + L * (k + 0.5) / (n * 2)
            out = {0: (0, 0, -1), 1: (1, 0, 0), 2: (0, 0, 1), 3: (-1, 0, 0)}[side]
            p = {0: (u, -D / 2), 1: (W / 2, u), 2: (-u, D / 2), 3: (-W / 2, -u)}[side]
            for y in (H * 0.45, H * 0.8):
                a = np.array([p[0], y, p[1]])
                m.tube([a - np.array(out) * 0.2, a + np.array(out) * 0.6], [0.07, 0.06], 4, M["wood_dark"])
    # minaret
    tw, th = W * 0.32, H * 2.6
    S.loft(m, [(S.rect(tw * 1.2, tw * 1.2, 0, -D / 2 + tw / 2), H), (S.rect(tw * 0.7, tw * 0.7, 0, -D / 2 + tw / 2), H + th)],
           M["adobe"], tile=(3, 3), cap=True)
    m.lathe([(tw * 0.3, H + th), (tw * 0.12, H + th + 2.2), (0, H + th + 2.6)], 6, M["adobe"], centre=(0, 0, -D / 2 + tw / 2))
    for k in range(10):
        y = H + 1.0 + k * th / 10
        f = 1.0 - 0.45 * (y - H) / th
        for sx in (-1, 0, 1):
            a = np.array([sx * tw * 0.3 * f, y, -D / 2 + tw / 2 - tw * 0.6 * f])
            m.tube([a, a + np.array([0, 0, -0.7])], [0.06, 0.05], 4, M["wood_dark"])
    S.window(m, (0, 0, -D / 2 - 0.4), (1, 0, 0), (0, 0, -1), 1.6, 2.8, M["church_door"])
    return m


def colonial_church(seed, M, tint=(1, 1, 1)):
    """Andean colonial church: a whitewashed nave with a gable roof of red tiles, a facade with
    a portal and twin bell towers with small domes and crosses."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D, H = r.uniform(10, 13), r.uniform(20, 26), r.uniform(8, 10)
    t = tuple(tint)
    S.walls(m, S.rect(W, D), 0, H, M["whitewash"], tile=(4, 4), tint=t, lo=0.8)
    S.gable_roof(m, W, D, H, 25, M["tiles"], M["whitewash"], overhang=0.4, ridge_x=False, gable_tint=t)
    S.window(m, (0, 0, -D / 2), (1, 0, 0), (0, 0, -1), 2.4, 4.2, M["church_door"], offset=0.05)
    S.window(m, (0, H * 0.65, -D / 2), (1, 0, 0), (0, 0, -1), 1.0, 1.8, M["church_win"])
    for sx in (-1, 1):
        for k in range(3):
            S.window(m, (sx * W / 2, H * 0.5, -D / 2 + D * (k + 0.5) / 3), (0, 0, -sx), (sx, 0, 0), 1.0, 2.2, M["church_win"])
    towers = (-1, 1) if seed % 3 != 2 else (1,)
    for sx in towers:
        bx, bz, bw, bh = sx * (W / 2 + 1.4), -D / 2 + 1.6, 3.4, H * 1.7
        S.walls(m, S.rect(bw, bw, bx, bz), 0, bh, M["whitewash"], tile=(3, 3), tint=t, lo=0.8)
        m.cap(S.rect(bw, bw, bx, bz), bh, M["whitewash"], tile=(3, 3))
        for side in range(4):
            a = side * math.pi / 2
            out = np.array([math.sin(a), 0, -math.cos(a)])
            right = np.array([math.cos(a), 0, math.sin(a)])
            S.window(m, np.array([bx, bh - 3.0, bz]) + out * bw / 2, right, out, 1.2, 2.2, M["church_win"])
        tip = S.dome(m, (bx, bh, bz), bw * 0.42, "hemi", M["whitewash"], segments=10, tint=t)
        S.finial(m, (bx, tip, bz), 1.0, None, kind="ball", colour=(0.3, 0.3, 0.3))
        m.box((bx, tip + 0.8, bz), (0.08, 1.4, 0.08), None, colour=(0.3, 0.3, 0.3, 1))
        m.box((bx, tip + 1.7, bz), (0.7, 0.08, 0.08), None, colour=(0.3, 0.3, 0.3, 1))
    return m


def barn(seed, M):
    """Red gambrel barn with white trim, a hay door, a cupola."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D, H = r.uniform(10, 14), r.uniform(16, 22), r.uniform(4.5, 5.5)
    S.walls(m, S.rect(W, D), 0, H, M["barn_red"], tile=(3, 3), lo=0.75)
    # gambrel profile (ridge along z): lower steep and upper gentle slopes
    k1, k2 = W * 0.36, W * 0.5
    h1, h2 = H + W * 0.3, H + W * 0.48
    prof = [(-k2, H), (-k1, h1), (0, h2), (k1, h1), (k2, H)]
    roof = M["shingle"] if seed % 2 else M["corr_red"]
    for (xa, ya), (xb, yb) in zip(prof[:-1], prof[1:]):
        q = [np.array([xa, ya, -D / 2 - 0.4]), np.array([xb, yb, -D / 2 - 0.4]), np.array([xb, yb, D / 2 + 0.4]),
             np.array([xa, ya, D / 2 + 0.4])]
        n = np.array([-(yb - ya), (xb - xa), 0.0])
        if n[1] < 0:
            n = -n
        S.tiled_poly(m, q, roof, (2, 2), normal=n)
        m.poly([p - np.array([0, 0.1, 0]) for p in q], [(0, 0)] * 4, None, normal=-norm(n), colour=(0.3, 0.25, 0.2, 1))
    for sz in (-1, 1):
        pts = [np.array([x, y, sz * D / 2]) for x, y in prof]
        for k in range(1, len(pts) - 1):
            S.tiled_poly(m, [pts[0], pts[k], pts[k + 1]], M["barn_red"], (3, 3), normal=(0, 0, sz))
    S.window(m, (0, 0, -D / 2), (1, 0, 0), (0, 0, -1), 3.6, 3.8, M["door"], offset=0.04, colour=(1, 1, 1, 1))
    S.window(m, (0, H + 0.6, -D / 2), (1, 0, 0), (0, 0, -1), 1.6, 1.6, M["door"], offset=0.04)
    m.box((0, h2, 0), (1.4, 1.2, 1.4), M["clapboard"])
    S.hip_roof(m, 1.4, 1.4, h2 + 1.2, 40, roof, overhang=0.2)
    return m


def grain_bin(seed, M):
    r = np.random.default_rng(seed)
    m = Mesh()
    rad, h = r.uniform(3.5, 5.0), r.uniform(6, 9)
    m.lathe([(rad, -0.5), (rad, h), (rad * 0.15, h + rad * 0.45), (0, h + rad * 0.5)], 16, M["metal"], u_tiles=6)
    return m


def water_tower(seed, M):
    """Water tower: a cylindrical tank on four legs with cross bracing, a conical cap, a
    made-up town name on the tank."""
    r = np.random.default_rng(seed)
    m = Mesh()
    H = r.uniform(16, 22)
    rad = r.uniform(3.5, 4.5)
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        p0 = np.array([math.cos(a) * rad * 1.1, -0.5, math.sin(a) * rad * 1.1])
        p1 = np.array([math.cos(a) * rad * 0.75, H, math.sin(a) * rad * 0.75])
        m.tube([p0, p1], [0.18, 0.15], 5, M["metal"])
    for y in (H * 0.33, H * 0.66):
        for k in range(4):
            a0, a1 = math.pi / 4 + k * math.pi / 2, math.pi / 4 + (k + 1) * math.pi / 2
            f = 1.1 - 0.35 * y / H
            p0 = np.array([math.cos(a0) * rad * f, y, math.sin(a0) * rad * f])
            p1 = np.array([math.cos(a1) * rad * f, y, math.sin(a1) * rad * f])
            m.tube([p0, p1], [0.07, 0.07], 4, M["metal"])
    m.lathe([(rad * 0.4, H - 0.6), (rad, H + 0.6), (rad, H + 6.0), (rad * 1.05, H + 6.1), (rad * 0.1, H + 8.0),
             (0, H + 8.2)], 16, M["metal"], u_tiles=6)
    name = M["tower_names"][seed % len(M["tower_names"])]
    for a in (-math.pi / 2, math.pi / 2):
        out = np.array([math.cos(a), 0, math.sin(a)])
        right = np.array([-math.sin(a), 0, math.cos(a)])
        S.window(m, out * (rad + 0.02) + np.array([0, H + 2.4, 0]), right, out, rad * 1.5, rad * 0.38, name, offset=0.02)
    return m


def billboard(seed, M):
    """Roadside billboard on posts with a catwalk: made-up advertisements."""
    m = Mesh()
    mat = M["billboards"][seed % len(M["billboards"])]
    W, H, base = 12.0, 6.0, 4.0
    for x in (-W * 0.35, 0, W * 0.35):
        m.box((x, -0.5, 0.3), (0.35, base + H + 0.5, 0.35), M["wood_dark"])
    m.quad((-W / 2, base, 0), (W / 2, base, 0), (W / 2, base + H, 0), (-W / 2, base + H, 0), mat, normal=(0, 0, -1))
    m.quad((W / 2, base, 0.08), (-W / 2, base, 0.08), (-W / 2, base + H, 0.08), (W / 2, base + H, 0.08), M["wood_dark"],
           normal=(0, 0, 1))
    m.box((0, base - 0.25, -0.5), (W, 0.12, 1.0), None, colour=(0.3, 0.3, 0.3, 1))
    return m


def diner(seed, M):
    """Roadside diner: a long rounded chrome-sided car with a band of windows, a flat roof and
    a pole sign (made-up text)."""
    m = Mesh()
    W, D, H = 16.0, 6.0, 3.6
    rr = D / 2
    pts = [(-W / 2 + rr + math.cos(a) * rr, math.sin(a) * rr) for a in np.linspace(math.pi / 2, 3 * math.pi / 2, 7)] + \
          [(W / 2 - rr + math.cos(a) * rr, math.sin(a) * rr) for a in np.linspace(-math.pi / 2, math.pi / 2, 7)]
    m.prism(pts, -1.0, H, M["chrome"], tile=(2.0, H + 1.0), top=False)
    m.cap(pts, H, None, tile=(4, 4))
    m.prism([(x * 1.03, z * 1.03) for x, z in pts], H, H + 0.4, M["red_lacquer"], tile=(2, 0.4), top=False)
    for k in range(5):
        x = -W / 2 + rr + (W - 2 * rr) * (k + 0.5) / 5
        S.window(m, (x, 1.0, -D / 2), (1, 0, 0), (0, 0, -1), 2.0, 1.2, M["diner_win"])
    S.window(m, (0, 0, -D / 2), (1, 0, 0), (0, 0, -1), 1.2, 2.2, M["door"])
    m.tube([np.array([W / 2 + 2, -0.5, -2]), np.array([W / 2 + 2, 8.5, -2])], [0.15, 0.15], 6, M["metal"])
    m.quad((W / 2 + 0.5, 7.0, -2), (W / 2 + 3.5, 7.0, -2), (W / 2 + 3.5, 8.0, -2), (W / 2 + 0.5, 8.0, -2), M["diner_sign"],
           normal=(0, 0, -1))
    m.quad((W / 2 + 3.5, 7.0, -1.98), (W / 2 + 0.5, 7.0, -1.98), (W / 2 + 0.5, 8.0, -1.98), (W / 2 + 3.5, 8.0, -1.98),
           M["diner_sign"], normal=(0, 0, 1))
    return m


def windpump(seed, M):
    """Farm windmill pump: a lattice tower of four legs and a multi-blade rotor with a tail."""
    m = Mesh()
    H = 10.0
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        m.tube([np.array([math.cos(a) * 1.6, -0.5, math.sin(a) * 1.6]), np.array([math.cos(a) * 0.3, H, math.sin(a) * 0.3])],
               [0.06, 0.05], 4, M["metal"])
    hub = np.array([0, H + 0.4, -0.5])
    for k in range(16):
        a = 2 * math.pi * k / 16
        d = np.array([math.cos(a), math.sin(a), 0])
        side = np.array([-math.sin(a), math.cos(a), 0])
        p0, p1 = hub + d * 0.4, hub + d * 2.2
        m.quad(p0 - side * 0.08, p1 - side * 0.22, p1 + side * 0.22, p0 + side * 0.08, None, normal=(0, 0, -1),
               colour=(0.75, 0.75, 0.75, 1), double=True)
    m.quad(hub + np.array([0, -0.2, 0.6]), hub + np.array([0, -0.2, 3.0]), hub + np.array([0, 0.8, 3.0]),
           hub + np.array([0, 0.5, 0.6]), None, normal=(1, 0, 0), colour=(0.7, 0.7, 0.7, 1), double=True)
    return m


def white_church(seed, M):
    """New England / Appalachian wooden church: white clapboard, a gable roof, a front tower with
    a belfry and a tall steeple."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D, H = r.uniform(9, 11), r.uniform(15, 19), r.uniform(6, 7.5)
    S.walls(m, S.rect(W, D), 0, H, M["clapboard"], tile=(3, 3), lo=0.85)
    S.gable_roof(m, W, D, H, 35, M["shingle"], M["clapboard"], overhang=0.4, ridge_x=False)
    for sx in (-1, 1):
        for k in range(4):
            S.window(m, (sx * W / 2, 1.4, -D / 2 + D * (k + 0.5) / 4), (0, 0, -sx), (sx, 0, 0), 1.1, 2.6, M["church_win"])
    tw = 3.4
    tz = -D / 2 - tw / 2 + 0.6
    S.walls(m, S.rect(tw, tw, 0, tz), 0, H + 3.5, M["clapboard"], tile=(3, 3), lo=0.85)
    S.window(m, (0, 0, tz - tw / 2), (1, 0, 0), (0, 0, -1), 1.6, 2.8, M["church_door"])
    y = H + 3.5
    m.prism(S.rect(tw * 0.8, tw * 0.8, 0, tz), y, y + 2.6, M["clapboard"], tile=(3, 3), top=False)
    for side in range(4):
        a = side * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        S.window(m, np.array([0, y + 0.4, tz]) + out * tw * 0.4, right, out, 1.0, 1.8, M["church_win"])
    m.lathe([(tw * 0.62, y + 2.6), (0.05, y + 2.6 + r.uniform(7, 10)), (0, y + 12.8)], 8, M["shingle"], centre=(0, 0, tz),
            phase=math.pi / 4, u_tiles=4, v_tiles=3)
    return m


def farmhouse_us(seed, M):
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D = r.uniform(9, 12), r.uniform(7, 9)
    S.house(m, W, D, 2, 3.0, M["clapboard"], "gable", M["shingle"], pitch=38, overhang=0.4, win_mat=M["window"],
            door_mat=M["door"], wall_tile=(3, 3), rng=r, tint=[(1, 1, 1), (1.0, 0.95, 0.82), (0.86, 0.92, 1.0)][seed % 3])
    # porch
    m.box((0, -0.3, -D / 2 - 1.3), (W, 0.6, 2.6), M["wood"])
    for k in range(5):
        m.box((-W / 2 + 0.2 + k * (W - 0.4) / 4, 0.3, -D / 2 - 2.5), (0.15, 2.6, 0.15), M["clapboard"])
    q = [np.array([-W / 2, 2.9, -D / 2 - 2.7]), np.array([W / 2, 2.9, -D / 2 - 2.7]), np.array([W / 2, 3.4, -D / 2]),
         np.array([-W / 2, 3.4, -D / 2])]
    S.tiled_poly(m, q, M["shingle"], (2, 2), normal=(0, 1, -0.2))
    return m


def pagoda(seed, M, tiers=None):
    """Pagoda: an octagonal (or square) tower of 5-9 tiers, each with walls, a lattice band and a
    wide roof with upturned eaves, a spire with rings on top."""
    r = np.random.default_rng(seed)
    m = Mesh()
    tiers = tiers or int(r.integers(5, 10))
    sides = 8 if seed % 2 == 0 else 4
    ph = math.pi / sides
    R0 = r.uniform(4.0, 5.5)
    y = 0.0
    m.prism(S.polygon_ring(sides, R0 * 1.35, ph), -1.6, 1.0, M["stone"], tile=(3, 3), top=True)
    y = 1.0
    for t in range(tiers):
        R = R0 * (1 - 0.07 * t)
        h = 3.2 - 0.12 * t
        wall = M["whitewash"] if seed % 3 else M["red_lacquer"]
        m.prism(S.polygon_ring(sides, R, ph), y, y + h, wall, tile=(3, 3), top=False)
        for k in range(sides):
            a = ph + 2 * math.pi * (k + 0.5) / sides
            out = np.array([math.cos(a), 0, math.sin(a)])
            right = np.array([-math.sin(a), 0, math.cos(a)])
            S.window(m, np.array([0, y + 0.4, 0]) + out * R * math.cos(math.pi / sides), right, out,
                     R * 0.7, h * 0.65, M["jali"])
        # roof with upturned eaves: lofted rings, the corners lifted
        ro = R * 1.55
        ring_in = S.polygon_ring(sides, R * 0.95, ph)
        ring_out = [(x * ro / R, z * ro / R) for x, z in S.polygon_ring(sides, R, ph)]
        y_eave = y + h + 0.1
        S.loft(m, [(ring_out, y_eave), (ring_in, y_eave + R * 0.35)], M["grey_tiles"], tile=(2, 2))
        # underside
        m.cap(ring_out, y_eave - 0.15, None, up=False, colour=(0.35, 0.2, 0.15, 1))
        # lifted corner tips
        for x, z in ring_out:
            p = np.array([x, y_eave, z])
            d = norm(np.array([x, 0, z]))
            m.tube([p, p + d * 0.9 + np.array([0, 0.8, 0])], [0.12, 0.04], 4, M["red_lacquer"])
        y = y_eave + R * 0.35
    m.lathe([(R0 * 0.3, y), (0.25, y + 1.0)], 8, M["grey_tiles"])
    for k in range(5):
        m.lathe([(0.45 - k * 0.05, y + 1.2 + k * 0.7), (0.5 - k * 0.05, y + 1.35 + k * 0.7), (0.45 - k * 0.05, y + 1.5 + k * 0.7)],
                8, M["gold"])
    m.tube([np.array([0, y + 0.5, 0]), np.array([0, y + 5.5, 0])], [0.12, 0.05], 5, M["gold"])
    return m


def china_house(seed, M):
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D = r.uniform(9, 13), r.uniform(6, 8)
    H = r.uniform(3.2, 4.0) * (2 if seed % 4 == 0 else 1)
    S.walls(m, S.rect(W, D), 0, H, M["whitewash"] if seed % 2 else M["stone"], tile=(3, 3), lo=0.65)
    top = S.gable_roof(m, W, D, H, 28, M["grey_tiles"], M["whitewash"], overhang=0.7)
    # upturned ridge ends
    for sx in (-1, 1):
        p = np.array([sx * (W / 2 + 0.7), top, 0])
        m.tube([p - np.array([sx * 1.2, 0, 0]), p + np.array([sx * 0.4, 0.7, 0])], [0.15, 0.06], 4, M["grey_tiles"])
    m.box((0, top - 0.1, 0), (W + 1.0, 0.3, 0.3), M["grey_tiles"])
    S.facade_openings(m, (-W / 2, 0, -D / 2), (1, 0, 0), W, (0, 0, -1), 1 if H < 5 else 2, H if H < 5 else H / 2,
                      M["jali"], M["door"], win_size=(1.2, 1.2), door_at=W / 2, rng=r)
    return m


def stilt_house(seed, M):
    """Riverside stilt house (Amazon / equatorial): planked box on posts, a steep thatched or
    corrugated roof, a ladder, a veranda."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D, lift = r.uniform(6, 9), r.uniform(5, 7), r.uniform(1.5, 2.5)
    for sx in (-1, 0, 1):
        for sz in (-1, 1):
            m.tube([np.array([sx * W / 2.1, -0.6, sz * D / 2.1]), np.array([sx * W / 2.1, lift, sz * D / 2.1])], [0.1, 0.09],
                   5, M["wood_dark"])
    m.box((0, lift, 0), (W + 1.6, 0.2, D + 1.6), M["wood"])
    S.walls(m, S.rect(W, D), lift, lift + 2.6, M["wood"], tile=(2.5, 2.5), plinth=0.0, lo=0.8)
    roof = M["thatch"] if seed % 2 else M["corrugated"]
    S.gable_roof(m, W, D, lift + 2.6, 38, roof, M["wood"], overhang=0.9, tile=(2, 1.5))
    S.window(m, (W * 0.2, lift + 0.2, -D / 2), (1, 0, 0), (0, 0, -1), 0.9, 1.9, M["door"])
    S.window(m, (-W * 0.25, lift + 1.1, -D / 2), (1, 0, 0), (0, 0, -1), 0.8, 0.8, M["window_small"])
    for k in range(5):
        y = lift * k / 5
        m.box((W * 0.2, y, -D / 2 - 0.8 - (lift - y) * 0.5), (0.9, 0.06, 0.2), M["wood"])
    return m


def estancia(seed, M):
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D = r.uniform(10, 14), r.uniform(7, 9)
    S.house(m, W, D, 1, 3.0, M["whitewash"], "gable", M["corr_red"], pitch=28, overhang=0.5, win_mat=M["window"],
            door_mat=M["door"], rng=r)
    m.box((W / 2 + 4, -0.5, 0), (5, 4.5, 7), M["corrugated"])
    S.gable_roof(m, 5, 7, 4.0, 20, M["corrugated"], M["corrugated"], overhang=0.3, cx=W / 2 + 4)
    return m


# =============================================================================================

@register
class More(Kit):
    regions = ("sahel", "equatorial", "amazon_edge", "andes", "atacama", "patagonia", "usa_prairie", "usa_southwest",
               "usa_appalachia", "china")
    contradicts_words = ("snow", "neve", "a2nfor", "casino", "neon", "vegas", "giza")
    budget_shares = {"grass": 0.18, "tree": 0.34, "building": 0.24, "rock": 0.08, "prop": 0.08, "far": 0.08}

    def contradicts(self, item):
        text = (item.name + " " + item.kind).lower()
        extra = {"sahel": ("cact", "pino", "pine"), "equatorial": ("cact", "pino", "pine"),
                 "amazon_edge": ("cact", "pino", "pine"), "andes": ("palm",), "atacama": ("palm", "tree", "strip"),
                 "patagonia": ("palm", "cact"), "usa_prairie": ("palm",), "usa_southwest": (),
                 "usa_appalachia": ("palm", "cact"), "china": ("cact", "palm")}[self.region]
        return any(w in text for w in self.contradicts_words + extra)

    def ground(self):
        M = M_()
        r = self.region
        P_ = {
            "sahel": ([(M["sahel_sand"], 0.6), (M["laterite"], 0.4)], M["verge_red"], M["rock_red"]),
            "equatorial": ([(M["jungle_floor"], 0.6), (M["red_mud"], 0.4)], M["verge_red"], M["rock_grey"]),
            "amazon_edge": ([(M["jungle_floor"], 0.7), (M["red_mud"], 0.3)], M["verge_red"], M["rock_grey"]),
            "andes": ([(M["puna"], 0.7), (M["meadow"], 0.15), (M["pampa"], 0.15)], M["verge_grey"], M["rock_grey"]),
            "atacama": ([(M["atacama"], 0.6), (M["salt"], 0.4)], M["verge_red"], M["rock_red"]),
            "patagonia": ([(M["pampa"], 0.75), (M["puna"], 0.25)], M["verge_grey"], M["rock_grey"]),
            "usa_prairie": ([(M["prairie"], 0.55), (M["wheat"], 0.45)], M["verge_grey"], M["rock_grey"]),
            "usa_southwest": ([(M["desert_sw"], 0.8), (M["atacama"], 0.2)], M["verge_red"], M["rock_red"]),
            "usa_appalachia": ([(M["leaf_litter"], 0.5), (M["meadow"], 0.5)], M["verge_grey"], M["rock_grey"]),
            "china": ([(M["paddy"], 0.4), (M["china_soil"], 0.35), (M["meadow"], 0.25)], M["verge_grey"], M["karst"]),
        }[r]
        return {"base": P_[0], "verge": P_[1], "verge_width": 4.0, "rock": P_[2], "patch_scale": 65.0}

    def build_elements(self):
        M = M_()
        r = self.region
        E = {}
        el = Element

        def bld(name, fn, n, radius, tag=None, landmark=False, cat="building", **kw):
            kw.setdefault("max_slope", 12)
            kw.setdefault("max_step", radius * 0.35)
            kw.setdefault("face_road", True)
            kw.setdefault("yaw_jitter", 0.25)
            return el(name, lambda v: fn(v * 7 + 3, M).proto(name), n, category=cat, radius=radius, landmark=landmark,
                      tag=tag, **kw)
        E["boulder"] = C.boulders(M["rock_grey"] if r not in ("sahel", "atacama", "usa_southwest") else M["rock_red"], 3)
        if r == "sahel":
            E["house"] = bld("adobe_house", adobe_house, 8, 5.0, tints=[(1, 1, 1), (0.92, 0.85, 0.78), (1.0, 0.95, 0.9)])
            E["mosque"] = bld("mud_mosque", mud_mosque, 2, 16.0, tag="sahel/mud_mosque", landmark=True, max_step=3.0)
            E["granary"] = el("granary", lambda v: SAV.granary(v + 4, SAV.materials()).proto("granary"), 3,
                              category="building", radius=1.8, max_slope=16, max_step=0.9)
            E["t1"] = C.tree("date_palm", 3, radius=1.5)
            E["t2"] = C.tree("baobab", 2, radius=4.0)
            E["t3"] = C.tree("acacia_umbrella", 3, seed0=41, scale=(0.7, 0.9))
            E["t4"] = C.tree("acacia_scrub", 2)
            E["grass"] = C.tufts("dry", 3, height=(0.6, 1.0), width=(0.9, 1.4))
            E["far"] = C.far_hills(M["rock_red"], "table", 3, w=(140, 260), h=(25, 50))
        elif r in ("equatorial", "amazon_edge"):
            E["house"] = bld("stilt_house", stilt_house, 4, 5.5) if r == "amazon_edge" else \
                el("rondavel", lambda v: SAV.rondavel(v * 5 + 1, SAV.materials(), wall="mud").proto("hut"), 4,
                   category="building", radius=3.8, max_slope=14, max_step=1.2, face_road=True)
            E["t1"] = C.tree("jungle_tree", 4, radius=7.0)
            E["giant"] = C.tree("jungle_tree", 1, radius=10.0, scale=(1.45, 1.6), landmark=True, seed0=9,
                                tag="%s/giant_tree" % r)
            E["t2"] = C.tree("banana", 3, radius=1.5)
            E["t3"] = C.tree("coconut", 2, radius=1.5)
            E["t4"] = C.tree("broad_green", 3, seed0=51)
            E["grass"] = C.tufts("green", 3, height=(0.8, 1.4), width=(1.0, 1.6))
            E["far"] = C.far_hills(M["karst"], "inselberg", 3, w=(200, 360), h=(30, 70))
            if r == "equatorial":
                E["termite"] = el("termite_mound", lambda v: FT.termite_mound(v + 1, SAV.materials()["termite"],
                                                                            ["cathedral", "dome"][v % 2]).proto("tm"),
                                  4, category="rock", radius=1.6, max_slope=30, sink=0.15, base="min")
        elif r == "andes":
            E["house"] = el("adobe_tiled", lambda v: adobe_house(v * 5 + 2, M, tiled=True).proto("house"), 6,
                            category="building", radius=5.0, max_slope=14, max_step=2.0, face_road=True, yaw_jitter=0.3)
            E["church"] = el("colonial_church", lambda v: colonial_church(v * 3 + 1, M).proto("church"), 3,
                             category="building", radius=14.0, max_slope=10, max_step=3.0, face_road=True, landmark=True,
                             tag="andes/colonial_church", mirror=False)
            E["t1"] = C.tree("eucalyptus", 3, radius=3.0)
            E["t2"] = C.tree("juniper", 2)
            E["grass"] = C.tufts("bunch", 4, height=(0.5, 0.9), width=(0.8, 1.2))
            E["far"] = C.far_hills(M["rock_dark"], "cone", 3, w=(400, 700), h=(120, 220), top_mat=M["snow"],
                                   name="volcano")
            E["wall"] = C.fence_segment("stone", M["stone"], 9.0, name="pirca_wall", h=1.2)
        elif r == "atacama":
            E["mesa"] = C.mesas(M["mesa_cliff"], M["atacama"], 4, w=(50, 130), h=(18, 45), landmark=True, name="red_mesa")
            E["mesa"].tag = "atacama/red_mesa"
            E["t2"] = C.tree("juniper", 2, scale=(0.5, 0.7))
            E["grass"] = C.tufts("bunch", 3, height=(0.4, 0.7), width=(0.6, 1.0))
            E["far"] = C.far_hills(M["rock_dark"], "cone", 3, w=(500, 800), h=(150, 260), top_mat=M["snow"],
                                   name="volcano")
            E["outcrop"] = C.kopjes(M["rock_red"], 4, scale=(0.9, 1.6), name="outcrop")
        elif r == "patagonia":
            E["house"] = bld("estancia", estancia, 3, 9.0)
            E["t1"] = C.tree("lenga_bent", 4, radius=3.0)
            E["lone"] = C.tree("lenga_bent", 1, radius=5.0, scale=(1.5, 1.7), landmark=True, seed0=13,
                               tag="patagonia/lone_tree")
            E["grass"] = C.tufts("bunch", 4, height=(0.5, 0.9), width=(0.8, 1.3))
            E["far"] = C.far_hills(M["rock_grey"], "cone", 3, w=(500, 800), h=(140, 240), top_mat=M["snow"],
                                   name="snowy_peak")
            E["fence"] = C.fence_segment("post_wire", M["wood_dark"], 12.0, name="wire_fence")
        elif r in ("usa_prairie", "usa_southwest", "usa_appalachia"):
            E["billboard"] = el("billboard", lambda v: billboard(v, M).proto("billboard"), 6, category="prop", radius=6.5,
                                max_slope=14, max_step=2.0, face_road=True, yaw_jitter=0.35, mirror=False, d_min=8.0)
            if r == "usa_prairie":
                E["barn"] = bld("barn", barn, 4, 10.0)
                E["bin"] = bld("grain_bin", grain_bin, 3, 5.0, face_road=False)
                E["tower"] = bld("water_tower", water_tower, 4, 6.0, tag="usa/water_tower", landmark=True,
                                 face_road=False, mirror=False)
                E["pump"] = bld("windpump", windpump, 1, 2.0, face_road=False, cat="prop", mirror=False)
                E["house"] = bld("farmhouse_us", farmhouse_us, 3, 7.0)
                E["t1"] = C.tree("cottonwood", 3, radius=5.0)
                E["grass"] = C.tufts("prairie", 3, height=(0.7, 1.1), width=(1.0, 1.6))
                E["far"] = C.far_hills(M["prairie"], "inselberg", 3, w=(300, 500), h=(12, 25))
            elif r == "usa_southwest":
                E["mesa"] = C.mesas(M["mesa_cliff"], M["desert_sw"], 4, w=(80, 180), h=(30, 70), landmark=True,
                                    name="sw_mesa")
                E["mesa"].tag = "usa/mesa"
                E["butte"] = C.mesas(M["mesa_cliff"], M["desert_sw"], 3, w=(25, 50), h=(30, 60), butte=True, name="butte")
                E["house"] = el("pueblo_house", lambda v: adobe_house(v * 5 + 9, M).proto("house"), 6,
                                category="building", radius=5.0, max_slope=12, max_step=1.6, face_road=True)
                E["diner"] = bld("diner", diner, 1, 10.0, tag="usa/diner", landmark=True, mirror=False)
                E["t1"] = C.tree("juniper", 3)
                E["t2"] = C.tree("acacia_scrub", 2)
                E["grass"] = C.tufts("bunch", 3, height=(0.5, 0.8), width=(0.8, 1.2))
            else:
                E["church"] = bld("white_church", white_church, 3, 11.0, tag="usa/white_church", landmark=True,
                                  mirror=False)
                E["barn"] = bld("barn", barn, 3, 10.0)
                E["house"] = bld("farmhouse_us", farmhouse_us, 4, 7.0)
                E["t1"] = C.tree("oak_red", 3)
                E["t2"] = C.tree("maple_orange", 3)
                E["t3"] = C.tree("aspen_yellow", 2)
                E["t4"] = C.tree("spruce", 2, radius=3.0)
                E["grass"] = C.tufts("green", 3, height=(0.5, 0.8), width=(0.9, 1.4))
                E["far"] = C.far_hills(M["leaf_litter"], "inselberg", 3, w=(300, 500), h=(40, 90))
                E["fence"] = C.fence_segment("board", M["wood_dark"], 10.0, name="board_fence", h=1.3)
        elif r == "china":
            E["pagoda"] = el("pagoda", lambda v: pagoda(v * 3 + 2, M).proto("pagoda"), 4, category="building", radius=9.0,
                             max_slope=12, max_step=2.0, landmark=True, tag="china/pagoda", mirror=False)
            E["house"] = bld("china_house", china_house, 6, 7.0)
            E["terrace"] = el("rice_terrace", lambda v: FT.terraces(v + 5, M["stone"], M["paddy"], w=30.0, depth=5.0,
                                                                     steps=4, rise=1.2, curve=0.25).proto("terrace"),
                              3, category="building", radius=15.0, max_slope=35, max_step=6.0, face_road=True,
                              yaw_jitter=0.15, mirror=False, base="min", sink=0.3)
            E["t1"] = C.tree("bamboo", 3, radius=2.0)
            E["t2"] = C.tree("broad_green", 3, seed0=61)
            E["t3"] = C.tree("scots_pine", 2, radius=3.0)
            E["grass"] = C.tufts("green", 3, height=(0.5, 0.9), width=(0.9, 1.4))
            E["far"] = C.far_hills(M["karst"], "karst", 4, w=(90, 160), h=(90, 160), name="karst_tower")
        return E

    def recipe(self, P, leg, grid, opts, spots):
        E = self.elements()
        rng = P.rng
        cb = P.cat_budget
        r = self.region
        marks = [e for e in E.values() if e.landmark and e.tag not in P.avoid] or [e for e in E.values() if e.landmark]
        used = []
        for el in marks[:2]:
            free = [s for s in spots if all(math.hypot(s[0] - u[0], s[1] - u[1]) > 150 for u in used)]
            got = P.landmark(el, free)
            if got:
                used.append(got)
        # settlements along the road
        houses = [E[k] for k in ("house", "barn", "bin") if k in E]
        if houses:
            sec = leg.section or (0.0, leg.length)
            for t in range(1 + int(leg.length / 1400)):
                s0 = rng.uniform(sec[0] + 40, max(sec[0] + 41, sec[1] - 260))
                for side in (1, -1):
                    for run in P.along(13.0, side=side, spacing=15.0, s_range=(s0, s0 + 220), radius=5.0, max_slope=12):
                        for (px, py, pz) in run:
                            if rng.random() < 0.75:
                                P.place(houses[int(rng.integers(len(houses)))], px, pz, cat_budget=cb["building"])
            P.scatter([(h, 1) for h in houses], band=(18, 120), density=0.2, cat_budget=cb["building"])
        for k in ("granary", "pump", "tower"):
            if k in E and not E[k].landmark:
                P.scatter([(E[k], 1)], band=(12, 100), density=0.1, cat_budget=cb["building"])
        if "billboard" in E:
            P.scatter([(E["billboard"], 1)], band=(8, 30), density=0.25, cat_budget=cb["prop"])
        if "terrace" in E:
            P.scatter([(E["terrace"], 1)], band=(10, 160), density=0.3, cat_budget=cb["building"])
        for k in ("fence", "wall"):
            if k in E:
                P.line(E[k], 5.5, spacing=E[k].radius * 2.05, side=1, cat_budget=cb["prop"])
                P.line(E[k], 5.5, spacing=E[k].radius * 2.05, side=-1, cat_budget=cb["prop"])
        if "power" not in E and r in ("usa_prairie", "patagonia", "andes"):
            for run in P.along(9.0, side=1, spacing=45.0, radius=1.0, max_slope=25):
                if len(run) >= 3:
                    mm = Mesh()
                    S.power_line(mm, [np.array(p) for p in run], pole_h=9.0, sag=1.2)
                    P.add_mesh(mm, "prop", reserve_pts=run, radius=1.2)
        # trees
        trees = [(E[k], w) for k, w in (("t1", 4), ("t2", 2), ("t3", 2), ("t4", 1.5)) if k in E]
        dens = {"equatorial": (12.0, 18.0, 26.0), "amazon_edge": (12.0, 18.0, 26.0), "usa_appalachia": (9.0, 14.0, 22.0),
                "china": (4.0, 5.0, 6.0), "atacama": (0.2, 0.2, 0.2), "usa_southwest": (1.0, 1.0, 1.2),
                "sahel": (1.6, 1.4, 1.6), "patagonia": (0.8, 1.0, 1.5)}.get(r, (2.0, 2.0, 2.5))
        if trees:
            P.scatter(trees, band=(6, 34), density=dens[0], cat_budget=cb["tree"], noise=(80, 0.25))
            P.scatter(trees, band=(34, 85), density=dens[1], cat_budget=cb["tree"], noise=(90, 0.25))
            P.scatter(trees, band=(85, 400), density=dens[2], cat_budget=cb["tree"], noise=(130, 0.25))
        for k in ("termite", "outcrop"):
            if k in E:
                P.scatter([(E[k], 1)], band=(4, 200), density=0.8 if k == "termite" else 0.08, cat_budget=cb["rock"])
        for k in ("mesa", "butte"):
            if k in E:
                P.scatter([(E[k], 1)], band=(60, 420), density=0.04, cat_budget=cb["far"])
        P.scatter([(E["grass"], 1)], band=(1.5, 30), density=220, cat_budget=cb["grass"], noise=(40, 0.35), reserve=False)
        P.scatter([(E["boulder"], 1)], band=(4, 80), density=0.3, cat_budget=cb["rock"])
        if "far" in E:
            P.scatter([(E["far"], 1)], band=(240, 420), density=0.03, cat_budget=cb["far"])
