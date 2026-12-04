"""Russia: steppe (feather grass, black earth, haystacks), taiga (spruce, pine and birch forest
edge) and winter (snow, snowy spruces, bare birches, snow on the roofs). Wooden izbas with carved
window frames (nalichniki), board and picket fences, Orthodox churches with onion domes (one or
five, gold / blue with stars / green / striped, white or tinted walls, bell towers), wooden
tented churches with shingled domes, power lines on wooden poles, village name boards (made-up
generic names in Cyrillic), concrete bus shelters with an abstract mosaic band, distant hills."""

import math

import numpy as np

from .. import features as FT
from .. import lib
from .. import painter as P
from .. import shells as S
from ..geom import Mesh
from ..placement import Element
from . import Kit, register
from . import common as C

VILLAGES = ["БЕРЁЗОВКА", "СОСНОВКА", "ЛУГОВОЕ", "КЛЮЧИ", "ЗАРЕЧЬЕ", "ОЗЁРКИ", "ПОЛЕВОЕ", "РЯБИНОВКА"]


def materials(winter=False):
    d = lib.define
    w = "_w" if winter else ""
    M = {}
    M["steppe"] = C.ground_mat("ru/steppe", colours=("#9a9858", "#b0a868", "#7e8248", "#a89a60"), scale=4.0, grass=1.6,
                               grass_colours=("#c8c084", "#8a8c50", "#d8d4a4", "#6e7440"), grass_len=0.04,
                               streaks=0.35, streak_colour="#d8d6c0", dirt=False)
    M["meadow"] = C.ground_mat("ru/meadow", colours=("#6a8a3e", "#7e9a48", "#587834"), scale=4.0, grass=1.8,
                               grass_colours=("#8aac50", "#5a7a30", "#a0b860"), grass_len=0.04, patches=0.2,
                               patch_colour="#b8b060", dirt=False)
    M["blackearth"] = C.ground_mat("ru/black_earth", colours=("#3a3028", "#4a3e32", "#2e2620"), scale=6.0, streaks=0.6,
                                   streak_colour="#5a4a3a", pebbles=0.05, pebble_colour=("#6a6058", "#4a4038"))
    M["verge"] = C.ground_mat("ru/verge", colours=("#7a7060", "#8a806e", "#5e564a"), scale=3.0, pebbles=0.45,
                              pebble_colour=("#9a948a", "#5a5650"), grass=0.4, grass_colours=("#7a8a48", "#5a6a38"))
    M["forest_floor"] = C.ground_mat("ru/forest_floor", colours=("#4a4430", "#5a5236", "#3a3628", "#6a5a38"), scale=5.0,
                                     grass=0.7, grass_colours=("#5a6a34", "#7a6a40", "#3a4a28"), tufts=0.3,
                                     tuft_colour="#4a5a2a", dirt=False)
    M["snow"] = C.ground_mat("ru/snow", colours=("#e6eaf0", "#d6dce6", "#f2f4f8"), scale=3.0, contrast=0.5,
                             streaks=0.3, streak_colour="#ffffff", dirt=False)
    M["snow_grass"] = C.ground_mat("ru/snow_grass", colours=("#dfe3ea", "#cfd6de", "#eef0f4"), scale=3.0, contrast=0.5,
                                   grass=0.5, grass_colours=("#8a8468", "#6a6450"), grass_len=0.03, dirt=False)
    M["snow_verge"] = C.ground_mat("ru/snow_verge", colours=("#b8b6b0", "#cac8c2", "#9a968e"), scale=3.0, pebbles=0.2,
                                   pebble_colour=("#7a746a", "#5a5650"), streaks=0.4, streak_colour="#e8ecf0")
    M["snow_bank"] = C.ground_mat("ru/snow_bank", colours=("#dfe3ea", "#c8ccd2", "#eef0f4"), scale=3.0, contrast=0.6,
                                  pebbles=0.12, pebble_colour=("#6a645a", "#4a4640"), streaks=0.4, streak_colour="#ffffff",
                                  dirt=False)
    M["earth_bank"] = C.ground_mat("ru/earth_bank", colours=("#6a5a44", "#7a6a50", "#54483a"), scale=4.0, grass=0.8,
                                   grass_colours=("#7a8a48", "#5a6a38"), pebbles=0.15, pebble_colour=("#8a8478", "#5a5650"))
    M["rock"] = d("ru/rock", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#7a7468", "#8e887a", "#5e5a50"),
                  cracks=0.5, lichen=0.4, lichen_colour="#8a8a5a")
    M["hill"] = d("ru/hill", P.p_ground, size=(128, 128), cls=P.GRASS, colours=("#7a8044", "#8a8a50", "#6a7040"),
                  scale=3.0, grass=0.6, grass_colours=("#9a9a5a", "#6a7040"))
    M["logs"] = d("ru/logs", P.p_logs, size=(128, 128), cls=P.WOOD, colour="#8a6a48", logs=8)
    M["logs_dark"] = d("ru/logs_dark", P.p_logs, size=(128, 128), cls=P.WOOD, colour="#5a4430", logs=8, weather=0.7)
    M["planks"] = d("ru/planks", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#8a8070", vertical=True, weather=0.6)
    M["planks_paint"] = d("ru/planks_paint", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#8a8070",
                          paint="#e8e8e0", peel=0.35, boards=10)
    M["roof_metal"] = d("ru/roof_metal" + w, P.p_roof, size=(128, 128), cls=P.METAL, kind="metal",
                        colours=("#e4e4e0",), dirt=0.3, snow=0.8 if winter else 0.0)
    M["roof_shingle"] = d("ru/roof_shingle" + w, P.p_roof, size=(128, 128), cls=P.WOOD, kind="shingle",
                          colours=("#8a8478", "#7a7468", "#9a9488"), moss=0.25, snow=0.8 if winter else 0.0)
    M["roof_slate"] = d("ru/roof_slate" + w, P.p_roof, size=(128, 128), cls=P.CONCRETE, kind="flat",
                        colours=("#a8a8a0", "#989890", "#b8b8b0"), rows=12, dirt=0.4, snow=0.8 if winter else 0.0)
    M["roof_green"] = d("ru/roof_green" + w, P.p_roof, size=(64, 64), cls=P.METAL, tint=False, kind="metal",
                        colours=("#3a7a5a",), dirt=0.2, snow=0.8 if winter else 0.0)
    M["nalichnik_w"] = d("ru/nalichnik_white", P.p_nalichnik, size=(64, 96), cls=P.WOOD, alpha=True, tint=False,
                         colour="#f2f0ea", second="#3a6ab0")
    M["nalichnik_b"] = d("ru/nalichnik_blue", P.p_nalichnik, size=(64, 96), cls=P.WOOD, alpha=True, tint=False,
                         colour="#4a7ac0", second="#f0eee8", pediment="gable")
    M["nalichnik_g"] = d("ru/nalichnik_green", P.p_nalichnik, size=(64, 96), cls=P.WOOD, alpha=True, tint=False,
                         colour="#e8e4d8", second="#3a8a5a")
    M["window"] = d("ru/window", P.p_window, size=(32, 64), cls=P.FACADE, tint=False, style="casement",
                    frame="#f0eee8", glass="#2e3c48", panes=(2, 3), curtain="#f4f0e8", sill=False)
    M["door"] = d("ru/door", P.p_door, size=(32, 64), cls=P.WOOD, tint=False, style="planks", colour="#6a5a48",
                  frame="#e8e4d8")
    M["whitewash"] = d("ru/church_wall", P.p_plaster, size=(128, 128), cls=P.FACADE, base="#f4f2ec", patches=0.25,
                       stains=0.4, cracks=0.15)
    M["church_win"] = d("ru/church_window", P.p_window, size=(32, 64), cls=P.FACADE, tint=False, style="plain",
                        arch=True, frame="#e8e0d0", glass="#24303c", panes=(2, 4), alpha=True)
    M["church_door"] = d("ru/church_door", P.p_door, size=(64, 96), cls=P.WOOD, tint=False, style="double",
                         colour="#5a3a28", frame="#e0d8c8", arch=True, alpha=True)
    M["dome_gold"] = d("ru/dome_gold", P.p_dome, size=(64, 64), cls=P.METAL, tint=False, pattern="gold",
                       colour="#d6a838", gloss=0.6)
    M["dome_stars"] = d("ru/dome_stars", P.p_dome, size=(64, 64), cls=P.METAL, tint=False, pattern="stars",
                        colour="#2a4ea0", second="#f0c850", rows=8, cols=12)
    M["dome_green"] = d("ru/dome_green", P.p_dome, size=(64, 64), cls=P.METAL, tint=False, pattern="ribs",
                        colour="#2e7a5a", cols=12)
    M["dome_stripes"] = d("ru/dome_stripes", P.p_dome, size=(64, 64), cls=P.METAL, tint=False, pattern="stripes",
                          colour="#c8402a", second="#f0e8d0")
    M["dome_blue"] = d("ru/dome_blue", P.p_dome, size=(64, 64), cls=P.METAL, tint=False, pattern="plain",
                       colour="#3a6ac8", gloss=0.5)
    M["dome_shingle"] = d("ru/dome_shingle", P.p_dome, size=(64, 64), cls=P.WOOD, tint=False, pattern="scales",
                          colour="#a8a496", second="#6a665c", rows=14, cols=18)
    M["sign"] = [d("ru/sign_%d" % k, P.p_sign, size=(128, 32), cls=P.SIGN, tint=False, text=n, bg="#f4f4f0",
                   fg="#151515", border="#151515", font_scale=0.55) for k, n in enumerate(VILLAGES)]
    M["mosaic"] = d("ru/mosaic", P.p_painted_band, size=(128, 32), cls=P.FACADE, tint=False, kind="lozenge",
                    colours=("#c83a2a", "#2a6ab0", "#e8b830", "#3a8a5a"), base="#d8d4cc")
    M["concrete"] = d("ru/concrete", P.p_plaster, size=(64, 64), cls=P.CONCRETE, base="#b8b4ac", rough=1.0, stains=0.9,
                      cracks=0.5)
    M["hay"] = d("ru/hay", P.p_thatch, size=(64, 64), cls=P.GRASS, colour="#c0a464", dark="#7a6a40", layers=4)
    M["brick"] = d("ru/brick", P.p_brick, size=(64, 64), cls=P.BRICK, courses=12)
    return M


# =============================================================================================
# Buildings

def izba(seed, M, winter=False):
    """Log house: log walls on a plinth, steep gable roof (painted metal, shingle or slate) with
    its gable to the street, planked gable with an attic window, windows in carved frames on
    every side, a porch with steps, a brick chimney; one in four is a painted plank house."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W = r.uniform(6.5, 9.0)
    D = r.uniform(6.0, 8.0)
    H = r.uniform(2.8, 3.4)
    painted = seed % 4 == 3
    wall = M["planks_paint"] if painted else (M["logs_dark"] if seed % 3 == 1 else M["logs"])
    S.walls(m, S.rect(W, D), 0.0, H, wall, tile=(3.0, 2.4), lo=0.7, plinth=1.6)
    m.prism(S.rect(W + 0.08, D + 0.08), -1.6, 0.45, M["brick"] if seed % 2 else M["concrete"], tile=(2.0, 2.0),
            top=False)
    roof = [M["roof_metal"], M["roof_shingle"], M["roof_slate"]][seed % 3]
    roof_tint = (1, 1, 1)
    if roof == M["roof_metal"] and not winter:
        roof_tint = [(0.55, 0.75, 0.62), (0.75, 0.5, 0.45), (0.55, 0.62, 0.8), (0.9, 0.9, 0.9)][int(r.integers(4))]
    pitch = r.uniform(38, 48)
    top = S.gable_roof(m, W, D, H, pitch, roof, M["planks"], overhang=0.5, tile=(2.0, 2.0), gable_tile=(2.4, 2.4),
                       ridge_x=False, tint=roof_tint)
    nal = [M["nalichnik_w"], M["nalichnik_b"], M["nalichnik_g"]][seed % 3]
    n = 3 if W > 7.2 else 2
    for k in range(n):
        x = -W / 2 + W * (k + 0.5) / n
        S.window(m, (x, 0.9, -D / 2), (1, 0, 0), (0, 0, -1), 0.8, 1.2, M["window"], offset=0.03)
        S.window(m, (x, 0.55, -D / 2), (1, 0, 0), (0, 0, -1), 1.35, 2.0, nal, offset=0.06, layer=2)
    S.window(m, (0, H + 0.6, -D / 2), (1, 0, 0), (0, 0, -1), 0.6, 0.8, M["window"], offset=0.03)
    S.window(m, (0, H + 0.4, -D / 2), (1, 0, 0), (0, 0, -1), 1.0, 1.3, nal, offset=0.06, layer=2)
    for sx in (-1, 1):
        for k in range(2):
            z = -D / 2 + D * (k + 0.5) / 2
            S.window(m, (sx * W / 2, 0.9, z), (0, 0, -sx), (sx, 0, 0), 0.8, 1.2, M["window"], offset=0.03)
            S.window(m, (sx * W / 2, 0.55, z), (0, 0, -sx), (sx, 0, 0), 1.35, 2.0, nal, offset=0.06, layer=2)
    pz = D / 2 - 1.6
    m.box((W / 2 + 1.0, -0.4, pz), (2.0, 1.0, 2.2), M["planks"], colour=(0.9, 0.9, 0.9, 1))
    S.window(m, (W / 2, 0.6, pz), (0, 0, -1), (1, 0, 0), 1.0, 2.0, M["door"], offset=0.02)
    for k in range(4):
        x = W / 2 + 0.15 + (k % 2) * 1.7
        z = pz - 1.0 + (k // 2) * 2.0
        m.box((x, 0.6, z), (0.12, 2.2, 0.12), M["planks"], colour=(0.85, 0.85, 0.85, 1))
    mm = Mesh()
    S.gable_roof(mm, 2.2, 2.4, 2.8, 35, roof, M["planks"], overhang=0.25, ridge_x=True, tint=roof_tint)
    m.extend(mm, None, (W / 2 + 1.0, 0, pz))
    cx = r.uniform(-W * 0.2, W * 0.2)
    m.box((cx, H, 0.6), (0.6, top - H + 0.9, 0.6), M["brick"])
    return m


def church(seed, M, five=None, wall_tint=(1, 1, 1), dome_mat=None):
    """Orthodox church: a nave under a hipped roof, a half-round apse, a drum with an onion
    dome (five domes on the cathedral variants), a narthex and a bell tower with an open
    octagonal belfry under a tent spire or an onion. Crosses on every dome."""
    r = np.random.default_rng(seed)
    m = Mesh()
    five = (seed % 3 == 0) if five is None else five
    W = r.uniform(10, 14)
    D = r.uniform(11, 15)
    H = r.uniform(8, 11)
    wall = M["whitewash"]
    t = tuple(wall_tint)
    S.walls(m, S.rect(W, D), 0, H, wall, tile=(4, 4), tint=t, lo=0.8)
    roof = M["roof_green"]
    S.hip_roof(m, W, D, H, 25, roof, overhang=0.4, tile=(2, 2))
    for side, (o, along, out, L) in enumerate([((-W / 2, 0, -D / 2), (1, 0, 0), (0, 0, -1), W),
                                                ((W / 2, 0, D / 2), (-1, 0, 0), (0, 0, 1), W),
                                                ((W / 2, 0, -D / 2), (0, 0, 1), (1, 0, 0), D),
                                                ((-W / 2, 0, D / 2), (0, 0, -1), (-1, 0, 0), D)]):
        o, along, out = np.array(o, float), np.array(along, float), np.array(out, float)
        for k in range(3):
            c = o + along * L * (k + 0.5) / 3
            for y in (1.6, H * 0.62):
                S.window(m, c + np.array([0, y, 0]), along, out, 1.0, 2.0 if y < 3 else 1.4, M["church_win"])
    m.prism(S.rect(W + 0.3, D + 0.3), H - 0.5, H - 0.2, wall, tile=(4, 0.3), top=False, colour=t + (1,))
    apse = [(math.cos(a) * W * 0.32, D / 2 + math.sin(a) * W * 0.32) for a in np.linspace(0, math.pi, 9)]
    m.prism(apse + [(-W * 0.32, D / 2 - 0.5), (W * 0.32, D / 2 - 0.5)], -1.6, H * 0.7, wall, tile=(3, 3), top=False,
            colour_fn=S.ao(0, H * 0.7, 0.8, t))
    m.lathe([(W * 0.33, H * 0.7), (W * 0.2, H * 0.7 + 1.4), (0.0, H * 0.7 + 1.8)], 10, roof, centre=(0, 0, D / 2))
    dm = dome_mat or [M["dome_gold"], M["dome_stars"], M["dome_green"], M["dome_blue"], M["dome_stripes"]][
        int(r.integers(5))]
    centres = [(0.0, 0.0, 1.0)]
    if five:
        q = min(W, D) * 0.3
        centres += [(sx * q, sz * q, 0.6) for sx in (-1, 1) for sz in (-1, 1)]
    for cx, cz, sc in centres:
        r_drum = min(W, D) * 0.18 * sc
        ytop = H + 1.4
        drum_h = r_drum * 1.6
        S.drum(m, (cx, ytop - 0.6, cz), r_drum, drum_h + 0.6, wall, segments=12, tint=t, windows=M["church_win"],
               window_count=4 if sc > 0.8 else 0, window_size=(0.5, 1.1))
        y = ytop + drum_h
        m.lathe([(r_drum * 1.06, y), (r_drum * 1.12, y + 0.18), (r_drum * 0.98, y + 0.3)], 12, roof, centre=(cx, 0, cz))
        tip = S.dome(m, (cx, y + 0.25, cz), r_drum, "onion", dm, segments=14, u_tiles=3)
        S.orthodox_cross(m, (cx, tip - 0.05, cz), 1.6 * sc + 0.4)
    tw = W * 0.42
    m.prism(S.rect(W * 0.7, 4.0, 0, -D / 2 - 2.0), -1.6, H * 0.55, wall, tile=(3, 3), top=False,
            colour_fn=S.ao(0, H * 0.55, 0.8, t))
    S.gable_roof(m, W * 0.7, 4.0, H * 0.55, 30, roof, wall, overhang=0.3, ridge_x=True, cz=-D / 2 - 2.0)
    tz = -D / 2 - 4.0 - tw / 2
    S.walls(m, S.rect(tw, tw, 0, tz), 0, H * 1.05, wall, tile=(3, 3), tint=t, lo=0.8)
    S.window(m, (0, 0, tz - tw / 2), (1, 0, 0), (0, 0, -1), 1.8, 3.0, M["church_door"])
    oct_r = tw * 0.55
    y0 = H * 1.05
    ring = [(x, z + tz) for x, z in S.polygon_ring(8, oct_r, math.pi / 8)]
    m.prism(ring, y0, y0 + 3.6, wall, tile=(3, 3.6), top=False, colour=t + (1,))
    for k in range(8):
        a = math.pi / 8 + 2 * math.pi * (k + 0.5) / 8
        out = np.array([math.cos(a), 0, math.sin(a)])
        right = np.array([-math.sin(a), 0, math.cos(a)])
        base = np.array([0, y0 + 0.6, tz]) + out * oct_r * math.cos(math.pi / 8)
        S.window(m, base, right, out, 1.1, 2.4, M["church_win"])
    if seed % 2:
        m.lathe([(oct_r * 1.05, y0 + 3.6), (oct_r * 0.25, y0 + 3.6 + oct_r * 3.0), (0.0, y0 + 3.6 + oct_r * 3.05)], 8,
                roof, centre=(0, 0, tz), phase=math.pi / 8)
        tip = S.dome(m, (0, y0 + 3.6 + oct_r * 2.7, tz), oct_r * 0.28, "onion", dm, segments=10, u_tiles=2)
    else:
        m.lathe([(oct_r * 1.05, y0 + 3.6), (oct_r * 0.6, y0 + 4.4), (oct_r * 0.55, y0 + 5.2)], 8, wall,
                centre=(0, 0, tz), phase=math.pi / 8, colour=t + (1,))
        tip = S.dome(m, (0, y0 + 5.2, tz), oct_r * 0.55, "onion", dm, segments=12, u_tiles=2)
    S.orthodox_cross(m, (0, tip - 0.05, tz), 1.4)
    return m


def wooden_church(seed, M):
    """Wooden church of the northern type: a log octagon on a cube, a tall tented roof, a small
    onion dome of aspen shingles, a log porch and apse."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W = r.uniform(7, 9)
    H = r.uniform(5, 6.5)
    S.walls(m, S.rect(W, W), 0, H, M["logs_dark"], tile=(3, 2.4), lo=0.75)
    oct_r = W * 0.48
    ring = S.polygon_ring(8, oct_r, math.pi / 8)
    m.lathe([(W * 0.72, H), (oct_r * 1.02, H + 1.2)], 8, M["roof_shingle"], phase=math.pi / 8)
    m.prism(ring, H + 1.2, H + 5.0, M["logs_dark"], tile=(3, 2.4), top=False, colour_fn=S.ao(H, H + 5, 0.85))
    spire_h = r.uniform(7, 10)
    m.lathe([(oct_r * 1.15, H + 5.0), (oct_r * 0.18, H + 5.0 + spire_h), (0.0, H + 5.0 + spire_h * 1.01)], 8,
            M["roof_shingle"], phase=math.pi / 8, u_tiles=4, v_tiles=3)
    tip = S.dome(m, (0, H + 5.0 + spire_h * 0.92, 0), 0.8, "onion", M["dome_shingle"], segments=10, u_tiles=2)
    S.orthodox_cross(m, (0, tip - 0.05, 0), 1.2, colour=(0.55, 0.52, 0.48))
    m.prism(S.rect(W * 0.5, 3.0, 0, -W / 2 - 1.5), -1.6, 3.0, M["logs_dark"], tile=(3, 2.4), top=False)
    S.gable_roof(m, W * 0.5, 3.0, 3.0, 40, M["roof_shingle"], M["planks"], overhang=0.3, ridge_x=False, cz=-W / 2 - 1.5)
    S.window(m, (0, 0, -W / 2 - 3.0), (1, 0, 0), (0, 0, -1), 1.2, 2.2, M["door"])
    m.prism(S.rect(W * 0.6, 3.0, 0, W / 2 + 1.5), -1.6, H * 0.8, M["logs_dark"], tile=(3, 2.4), top=False)
    S.gable_roof(m, W * 0.6, 3.0, H * 0.8, 35, M["roof_shingle"], M["planks"], overhang=0.3, ridge_x=False,
                 cz=W / 2 + 1.5)
    for sx in (-1, 1):
        S.window(m, (sx * W / 2, 1.2, 0), (0, 0, -sx), (sx, 0, 0), 0.7, 1.0, M["window"])
    return m


def bus_shelter(seed, M):
    m = Mesh()
    W, D, H = 4.5, 1.8, 2.6
    m.box((0, -0.3, 0), (W + 0.6, 0.45, D + 0.6), M["concrete"])
    m.box((0, 0.0, D / 2 - 0.1), (W, H, 0.2), M["concrete"])
    for sx in (-1, 1):
        m.box((sx * (W / 2 - 0.1), 0.0, 0), (0.2, H, D), M["concrete"])
    m.box((0, H, 0.1), (W + 0.6, 0.25, D + 0.6), M["concrete"])
    S.window(m, (0, H - 0.9, D / 2 - 0.2), (-1, 0, 0), (0, 0, -1), W - 0.4, 0.7, M["mosaic"], offset=0.01)
    m.box((0, 0.45, D / 2 - 0.5), (W - 0.6, 0.06, 0.4), None, colour=(0.45, 0.35, 0.25, 1))
    return m


def village_sign(k, M):
    m = Mesh()
    sign = M["sign"][k % len(M["sign"])]
    for sx in (-1, 1):
        m.tube([np.array([sx * 0.9, -0.4, 0]), np.array([sx * 0.9, 2.5, 0])], [0.05, 0.05], 5, None,
               colour=(0.5, 0.5, 0.52, 1))
    m.quad((-1.1, 1.6, 0), (1.1, 1.6, 0), (1.1, 2.15, 0), (-1.1, 2.15, 0), sign, normal=(0, 0, -1))
    m.quad((1.1, 1.6, 0.02), (-1.1, 1.6, 0.02), (-1.1, 2.15, 0.02), (1.1, 2.15, 0.02), None, normal=(0, 0, 1),
           colour=(0.6, 0.6, 0.62, 1))
    return m


# =============================================================================================

@register
class Russia(Kit):
    regions = ("russia_steppe", "russia_taiga", "russia_winter")
    contradicts_words = ("cact", "palm", "a2palm", "casino", "neon", "vegas", "mexins", "giza")
    budget_shares = {"grass": 0.18, "tree": 0.4, "building": 0.22, "rock": 0.03, "prop": 0.1, "far": 0.07}

    @property
    def winter(self):
        return self.region == "russia_winter"

    def ground(self):
        M = materials(self.winter)
        if self.region == "russia_winter":
            return {"base": [(M["snow"], 0.7), (M["snow_grass"], 0.3)], "verge": M["snow_verge"], "verge_width": 3.5,
                    "rock": M["snow_bank"], "patch_scale": 70.0}
        if self.region == "russia_taiga":
            return {"base": [(M["forest_floor"], 0.45), (M["meadow"], 0.4), (M["steppe"], 0.15)], "verge": M["verge"],
                    "verge_width": 4.0, "rock": M["earth_bank"], "patch_scale": 55.0}
        return {"base": [(M["steppe"], 0.55), (M["meadow"], 0.2), (M["blackearth"], 0.25)], "verge": M["verge"],
                "verge_width": 4.0, "rock": M["earth_bank"], "patch_scale": 80.0,
                "far": [(M["steppe"], 0.7), (M["meadow"], 0.3)], "far_d": 160.0}

    def build_elements(self):
        w = self.winter
        M = materials(w)
        E = {}
        sfx = "_w" if w else ""
        if w:
            E["birch"] = C.tree("birch_bare", variants=3)
            E["spruce"] = C.tree("spruce_snow", variants=3, radius=3.0)
            E["pine"] = C.tree("spruce_snow", variants=2, radius=3.0, seed0=11)
            E["birch_autumn"] = E["birch"]
        else:
            E["birch"] = C.tree("birch", variants=4)
            E["birch_autumn"] = C.tree("birch_autumn", variants=2)
            E["spruce"] = C.tree("spruce", variants=3, radius=3.0)
            E["pine"] = C.tree("scots_pine", variants=3, radius=3.0)
        E["izba"] = Element("izba" + sfx, lambda v: izba(v * 7 + 1, M, w).proto("izba"), 8, category="building",
                            radius=6.0, max_slope=12, max_step=1.4, face_road=True, yaw_jitter=0.12, scale=(0.95, 1.08),
                            tints=[(1, 1, 1), (0.9, 0.86, 0.8), (1.0, 0.96, 0.9)], mirror=True)
        tints = [(1, 1, 1), (1.0, 0.94, 0.78), (0.98, 0.86, 0.84), (0.84, 0.9, 1.0)]
        domes = [M["dome_gold"], M["dome_stars"], M["dome_blue"], M["dome_green"], M["dome_stripes"], M["dome_gold"]]
        E["church"] = Element("church" + sfx, lambda v: church(v * 5 + 2, M, five=(v % 3 == 0), wall_tint=tints[v % 4],
                                                               dome_mat=domes[v % 6]).proto(
            "church"), 6, category="building", radius=13.0, max_slope=10, max_step=2.5, face_road=True, yaw_jitter=0.2,
            scale=(1.35, 1.55), landmark=True, tag="russia/onion_church", mirror=False)
        E["wood_church"] = Element("wood_church" + sfx, lambda v: wooden_church(v * 3 + 1, M).proto("wooden_church"), 3,
                                   category="building", radius=9.0, max_slope=10, max_step=2.0, face_road=True,
                                   yaw_jitter=0.3, landmark=True, tag="russia/wooden_church", mirror=False)
        E["shelter"] = Element("bus_shelter", lambda v: bus_shelter(v, M).proto("shelter"), 1, category="prop",
                               radius=3.0, max_slope=8, max_step=0.6, face_road=True, yaw_jitter=0.05, mirror=False,
                               d_min=2.5)
        E["sign"] = Element("village_sign", lambda v: village_sign(v, M).proto("sign"), len(VILLAGES), category="prop",
                            radius=1.4, max_slope=20, face_road=True, yaw_jitter=0.1, mirror=False, d_min=1.5)
        E["fence_picket"] = C.fence_segment("picket", M["planks_paint"], 10.0, name="fence_picket")
        E["fence_board"] = C.fence_segment("board", M["planks"], 10.0, name="fence_board", h=1.8)
        E["hay"] = Element("haystack", lambda v: FT.haystack(v + 3, M["hay"]).proto("haystack"), 4, category="rock",
                           radius=2.0, max_slope=15, sink=0.1, tints=[(1, 1, 1), (0.85, 0.82, 0.75)])
        if w:
            E["grass"] = C.tufts("snowy", variants=3, height=(0.5, 0.8), width=(0.8, 1.2))
            E["grass_field"] = C.tufts("snowy", variants=2, height=(0.5, 0.8), width=(1.6, 2.4), name="grass_snow_w")
        else:
            E["feather"] = C.tufts("feather", variants=3, height=(0.7, 1.1), width=(1.0, 1.5))
            E["grass"] = C.tufts("steppe", variants=3, height=(0.6, 1.0), width=(1.0, 1.6))
            E["grass_field"] = C.tufts("steppe_field", variants=3, height=(0.6, 0.9), width=(3.0, 4.0), radius=1.2,
                                       name="grass_field")
            E["feather_field"] = C.tufts("feather_field", variants=2, height=(0.7, 1.0), width=(3.0, 4.0), radius=1.2,
                                         name="feather_field")
        E["hills"] = C.far_hills(M["snow"] if w else M["hill"], "inselberg", variants=3, w=(260, 420), h=(18, 35),
                                 name="hills_round")
        E["boulder"] = C.boulders(M["rock"], variants=3)
        return E

    def recipe(self, P, leg, grid, opts, spots):
        E = self.elements()
        rng = P.rng
        cb = P.cat_budget
        taiga = self.region == "russia_taiga"
        steppe = self.region == "russia_steppe"
        # landmark church at the best viewpoint (wooden church first in the taiga)
        marks = [E["wood_church"], E["church"]] if taiga else [E["church"], E["wood_church"]]
        marks = [e for e in marks if e.tag not in P.avoid] or marks
        got = P.landmark(marks[0], spots)
        # villages: izbas along the road on both sides, front fences, a name board, a shelter
        n_vill = 1 + int(leg.length / 1500)
        sec = leg.section or (0.0, leg.length)
        starts = sorted(rng.uniform(sec[0] + 60, max(sec[0] + 61, sec[1] - 320), n_vill * 3))
        made = 0
        for s0 in starts:
            if made >= n_vill:
                break
            houses = 0
            for side in (1, -1):
                for run in P.along(15.0, side=side, spacing=17.0, s_range=(s0, s0 + 260), radius=6.0, max_slope=12):
                    for (px, py, pz) in run:
                        if P.place(E["izba"], px, pz, cat_budget=cb["building"]):
                            houses += 1
                            (dx, dz), _ = grid.road_dir(px, pz)
                            fx, fz = px + dx * 7.5, pz + dz * 7.5
                            fe = E["fence_picket"] if rng.random() < 0.6 else E["fence_board"]
                            if grid.free(np.array([fx]), np.array([fz]), 1.0, d_min=2.0)[0]:
                                P.place(fe, fx, fz, yaw=math.atan2(dz, dx) + math.pi / 2, reserve=False)
            if houses >= 3:
                made += 1
                P.line(E["sign"], 6.0, s_range=(s0 - 40, s0 - 10), spacing=25, side=1)
                P.line(E["shelter"], 7.5, s_range=(s0 + 90, s0 + 140), spacing=45, side=-1)
        if not got:
            got = P.landmark(marks[-1], spots)
        # power line along the road
        for run in P.along(9.0, side=(-1 if taiga else 1), spacing=42.0, radius=1.0, max_slope=25):
            if len(run) >= 3:
                mm = Mesh()
                S.power_line(mm, [np.array(p) for p in run], pole_h=8.5, pole_colour=(0.4, 0.33, 0.26), sag=1.1)
                P.add_mesh(mm, "prop", reserve_pts=run, radius=1.2)
        # trees
        if taiga or self.winter:
            mix = [(E["spruce"], 4), (E["pine"], 2), (E["birch"], 3)]
            P.scatter(mix, band=(6, 34), density=9.0, cat_budget=cb["tree"], noise=(80, 0.25))
            P.scatter(mix, band=(34, 85), density=14.0, cat_budget=cb["tree"], noise=(90, 0.2))
            P.scatter(mix, band=(85, 400), density=22.0, cat_budget=cb["tree"], noise=(140, 0.25))
        else:
            # birch groves (kolki) in clumps, single birches, pines far out
            ii, jj = np.nonzero((grid.d_edge > 25) & (grid.d_edge < 260) & grid.in_section(grid.s_at))
            for k in range(int(leg.length / 300) + 2):
                if not len(ii):
                    break
                q = int(rng.integers(len(ii)))
                x, z = grid.xz(ii[q], jj[q])
                P.cluster((x, z), [(E["birch"], 4), (E["birch_autumn"], 1)], int(rng.integers(8, 18)),
                          rng.uniform(14, 30), cat_budget=cb["tree"])
            P.scatter([(E["birch"], 3), (E["birch_autumn"], 1)], band=(8, 60), density=1.0, cat_budget=cb["tree"])
            P.scatter([(E["birch"], 3), (E["pine"], 1)], band=(60, 400), density=1.5, cat_budget=cb["tree"],
                      noise=(150, 0.45))
            P.scatter([(E["hay"], 1)], band=(15, 160), density=0.7, cat_budget=cb["rock"], noise=(90, 0.5))
        # grass
        if self.winter:
            P.scatter([(E["grass"], 2), (E["grass_field"], 1)], band=(1.5, 25), density=140, cat_budget=cb["grass"],
                      noise=(40, 0.45), reserve=False)
        else:
            mix = [(E["feather"], 3), (E["grass"], 2), (E["grass_field"], 3), (E["feather_field"], 2)] if steppe else \
                [(E["grass"], 3), (E["grass_field"], 2)]
            P.scatter(mix, band=(1.5, 30), density=380, cat_budget=cb["grass"] * 0.75, noise=(40, 0.3), reserve=False)
            P.scatter([(E["grass_field"], 2)] + ([(E["feather_field"], 2)] if steppe else []), band=(30, 70),
                      density=70, cat_budget=cb["grass"], noise=(50, 0.4), reserve=False)
        P.scatter([(E["boulder"], 1)], band=(4, 60), density=0.2, cat_budget=cb["rock"])
        P.scatter([(E["hills"], 1)], band=(240, 420), density=0.03, cat_budget=cb["far"])


def _russia_r2(cls):
    def slot_buildings(self):
        E = self.elements()
        return [(E["izba"], "small"), (E["church"], "large")]

    def line_element(self, kind):
        E = self.elements()
        return E["fence_board"] if kind == "hedge" else E["fence_picket"]

    def roadside_spec(self):
        E = self.elements()
        out = [(E["izba"], (11.0, 15.0), 30.0, 0.6), (E["fence_picket"], (5.5, 8.0), 22.0, 0.45),
               (E["sign"], (5.5, 7.0), 420.0, 0.7), (E["shelter"], (6.5, 8.0), 520.0, 0.6)]
        if self.region == "russia_steppe":
            out.append((E["hay"], (10.0, 30.0), 70.0, 0.4))
        return out

    def near_trees(self):
        E = self.elements()
        if self.region == "russia_steppe":
            return [(E["birch"], 5.0), (E["birch_autumn"], 1.0), (E["pine"], 0.5)]
        return [(E["birch"], 3.0), (E["spruce"], 3.0), (E["pine"], 1.5)]

    cls.slot_buildings = slot_buildings
    cls.line_element = line_element
    cls.roadside_spec = roadside_spec
    cls.near_trees = near_trees
    cls.large_as_cluster = True
    return cls


_russia_r2(Russia)


def _russia_sign(self):
    if not hasattr(self, "_hoarding"):
        self._hoarding = C.hoarding("ru_hoarding", "СЧАСТЛИВОГО ПУТИ", "БЕРЕГИТЕ ЛЕС", bg=["#2a5ab0", "#2a7a4a"],
                                    fg="#f4f2ea")
    return self._hoarding


Russia.sign_element = _russia_sign
