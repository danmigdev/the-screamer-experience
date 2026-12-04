"""Southern Italy (Amalfi-like coast) and Mediterranean Europe.

southern_italy: pastel and white cubic houses stacked on the slopes (flat roofs, small barrel
vaults, louvred shutters, balconies, pergolas), churches with majolica-tiled domes and bell
towers with tiled cusps, terraced lemon groves held by dry-stone walls, umbrella pines,
cypresses, olives, oleanders, dry-stone walls along the road, roadside shrines (edicole), and on
coastal legs (water in the leg) fishing boats and a small harbour with a breakwater.

mediterranean: olive groves in rows, vineyards (posts, wires, vine rows), stone farmhouses with
terracotta roofs, hill towns (a cluster of stone houses round a bell tower) as landmarks,
cypress avenues, dry-stone walls."""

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


def materials():
    d = lib.define
    M = {}
    M["garrigue"] = C.ground_mat("it/garrigue", colours=("#9a8a5a", "#a89868", "#7a7048", "#b0a070"), scale=4.0,
                                 grass=1.0, grass_colours=("#8a8a4a", "#b8a868", "#6a7038"), grass_len=0.03,
                                 pebbles=0.25, pebble_colour=("#d0c8b8", "#a09888"), tufts=0.3, tuft_colour="#5a6a38")
    M["dry_grass"] = C.ground_mat("it/dry_grass", colours=("#b8a468", "#c8b478", "#a08a58"), scale=4.0, grass=1.4,
                                  grass_colours=("#d8c488", "#a89458", "#c0b070"), grass_len=0.035, dirt=False)
    M["terra"] = C.ground_mat("it/terra_rossa", colours=("#9a5a3a", "#aa6a48", "#8a4e34"), scale=5.0, pebbles=0.3,
                              pebble_colour=("#d8d0c4", "#a8a090"), streaks=0.4, streak_colour="#b07a58")
    M["verge"] = C.ground_mat("it/verge", colours=("#b8b0a0", "#c8c0b0", "#9a9284"), scale=3.0, pebbles=0.6,
                              pebble_colour=("#e0dcd4", "#8a8478"), grass=0.3, grass_colours=("#8a8a50", "#6a6a40"))
    M["limestone"] = d("it/limestone", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#a89878", "#b8a888", "#8a7c64"),
                       cracks=0.6, lichen=0.3, lichen_colour="#a8a880", streaks=0.6)
    M["plaster"] = d("it/plaster", P.p_plaster, size=(128, 128), cls=P.FACADE, base="#f4f0e6", stains=0.6, patches=0.35,
                     cracks=0.2)
    M["stone"] = d("it/stone_wall", P.p_stone, size=(128, 128), cls=P.BRICK, kind="rubble",
                   colours=("#c8bca4", "#b0a48c", "#d4c8b0", "#9c907a"), mortar="#a89c88")
    M["drystone"] = d("it/drystone", P.p_stone, size=(128, 128), cls=P.BRICK, kind="dry",
                      colours=("#d0c8b8", "#b8ae9c", "#c4baa8", "#a8a090"), mortar="#5a5248")
    M["tiles"] = d("it/coppi", P.p_roof, size=(128, 128), cls=P.BRICK, kind="pantile",
                   colours=("#b8643e", "#a85836", "#c8744a", "#9a4e30"), moss=0.15)
    M["shutter_g"] = d("it/win_green", P.p_window, size=(48, 80), cls=P.FACADE, tint=False, style="shutters",
                       frame="#f0ece0", shutter="#3a6a48")
    M["shutter_b"] = d("it/win_blue", P.p_window, size=(48, 80), cls=P.FACADE, tint=False, style="shutters",
                       frame="#f0ece0", shutter="#2a5a8a")
    M["shutter_open"] = d("it/win_open", P.p_window, size=(48, 80), cls=P.FACADE, tint=False, style="shutters",
                          frame="#f0ece0", shutter="#3a6a48", open_shutters=True, glass="#2a3440")
    M["door_arch"] = d("it/door_arch", P.p_door, size=(48, 96), cls=P.WOOD, tint=False, style="panel", colour="#4a3a2c",
                       frame="#e8e2d6", arch=True, alpha=True)
    M["door"] = d("it/door", P.p_door, size=(48, 96), cls=P.WOOD, tint=False, style="panel", colour="#2a4a6a",
                  frame="#e8e2d6")
    M["majolica"] = d("it/majolica", P.p_majolica, size=(64, 64), cls=P.FACADE, tint=False,
                      colours=("#e8b828", "#2a8a4a", "#2a5aa8", "#f0ece0"), motif="chevron")
    M["majolica2"] = d("it/majolica_diamond", P.p_majolica, size=(64, 64), cls=P.FACADE, tint=False,
                       colours=("#2a8a5a", "#e8c030", "#f0ece0"), motif="diamond")
    M["church_win"] = d("it/church_window", P.p_window, size=(32, 64), cls=P.FACADE, tint=False, style="plain",
                        arch=True, frame="#ece6da", glass="#2a3038", panes=(1, 3), alpha=True)
    M["rose"] = d("it/rose_window", P.p_jali, size=(64, 64), cls=P.FACADE, tint=False, alpha=True, colour="#ece6da",
                  cell=4)
    M["railing"] = d("it/railing", P.p_jali, size=(64, 32), cls=P.METAL, tint=False, alpha=True, colour="#2a2a2a",
                     cell=6, kind="diamond")
    M["shrine_panel"] = d("it/shrine_panel", P.p_painted_band, size=(32, 48), cls=P.SIGN, tint=False, kind="dots",
                          colours=("#2a4a9a", "#e8c040", "#f0e8d8"), base="#5a7ab8")
    M["boat"] = d("it/boat_planks", P.p_planks, size=(64, 64), cls=P.WOOD, colour="#e8e8e0", paint="#f2f2ec",
                  peel=0.2, boards=6)
    M["boat_band"] = d("it/boat_band", P.p_planks, size=(64, 64), cls=P.WOOD, colour="#2a5a9a", paint="#2a5aa8",
                       peel=0.15, boards=3)
    M["pergola"] = d("it/pergola_leaves", P.p_leaves, size=(64, 64), cls=P.FOLIAGE, alpha=True, shape="palmate",
                     count=50, leaf_size=0.22, light="#7aa040", dark="#3a5a22", spread=2.0)
    M["vine"] = d("it/vine_leaves", P.p_hedge, size=(128, 64), cls=P.FOLIAGE, shape="palmate", count=90,
                  leaf_size=0.16, light="#7aa040", dark="#3a5a22", spread=2.0, base="#2a3e1e")
    M["hill"] = d("it/hill", P.p_rock, size=(128, 128), cls=P.DIRT, colours=("#8a8a5a", "#9a9a68", "#6a7048"),
                  lichen=0.5, lichen_colour="#6a7a40", cracks=0.3)
    return M


PASTELS = [(1.0, 0.86, 0.8), (1.0, 0.94, 0.62), (0.98, 0.78, 0.6), (1.0, 1.0, 1.0), (0.82, 0.9, 1.0), (1.0, 0.8, 0.7),
           (0.96, 0.9, 0.8), (1.0, 0.72, 0.6), (0.9, 0.96, 0.86)]


def amalfi_house(seed, M, tint=None):
    """Cubic coastal house: 1-4 storeys, a deep plinth for stacking on a slope, flat roof with
    a low parapet or a small barrel vault, louvred shutters, a balcony with a railing, a
    terrace pergola on some."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W = r.uniform(5.5, 9.0)
    D = r.uniform(5.5, 8.0)
    floors = int(r.integers(1, 4)) + (1 if seed % 5 == 0 else 0)
    fh = 3.0
    H = floors * fh
    t = tint or (1, 1, 1)
    S.walls(m, S.rect(W, D), 0.0, H, M["plaster"], tile=(3, 3), tint=t, lo=0.72, plinth=5.0)
    vault = seed % 3 == 1
    if vault:
        # barrel vault along x
        rv = D / 2
        prof = []
        for k in range(9):
            a = math.pi * k / 8
            prof.append((math.cos(a) * rv, H + math.sin(a) * rv * 0.45))
        for k in range(8):
            (z0, y0), (z1, y1) = prof[k], prof[k + 1]
            q = [np.array([-W / 2, y0, z0]), np.array([W / 2, y0, z0]), np.array([W / 2, y1, z1]), np.array([-W / 2, y1, z1])]
            n = np.cross(q[1] - q[0], q[3] - q[0])
            if np.dot(n, np.array([0, 1, 0]) + np.array([0, 0, (z0 + z1) / 2])) < 0:
                n = -n
            S.tiled_poly(m, q, M["plaster"], (3, 3), normal=n, colour=tuple(np.array(t) * 0.95) + (1,))
        for sx in (-1, 1):
            pts = [np.array([sx * W / 2, p[1], p[0]]) for p in prof]
            m.poly([np.array([sx * W / 2, H, 0.0])] + pts, [(128, 256)] + [(128 + p[0] / D * 256, 256 - (p[1] - H) / rv * 256)
                                                                       for p in prof], M["plaster"], normal=(sx, 0, 0),
                   colour=tuple(t) + (1,))
    else:
        S.flat_roof(m, S.rect(W, D), H, None, 0.6, M["plaster"], tile=(3, 3), tint=t, roof_colour=(0.78, 0.74, 0.68))
        m.prism(S.rect(W, D), H, H + 0.6, M["plaster"], tile=(3, 3), top=False, colour=tuple(t) + (1,))
    win = [M["shutter_g"], M["shutter_b"], M["shutter_open"]][seed % 3]
    S.facade_openings(m, (-W / 2, 0, -D / 2), (1, 0, 0), W, (0, 0, -1), floors, fh, win, M["door_arch"] if seed % 2 else M["door"],
                      win_size=(0.95, 1.5), door_size=(1.2, 2.3), sill=0.9, door_at=W * r.uniform(0.25, 0.75), rng=r)
    S.facade_openings(m, (W / 2, 0, -D / 2), (0, 0, 1), D, (1, 0, 0), floors, fh, win, win_size=(0.9, 1.4), rng=r,
                      skip=0.3)
    S.facade_openings(m, (-W / 2, 0, D / 2), (0, 0, -1), D, (-1, 0, 0), floors, fh, win, win_size=(0.9, 1.4), rng=r,
                      skip=0.3)
    # balcony with railing on the upper floor
    if floors >= 2:
        y = (floors - 1) * fh
        m.box((0, y - 0.15, -D / 2 - 0.55), (W * 0.6, 0.15, 1.1), M["plaster"], colour=tuple(t) + (1,))
        for side in (1, -1):
            m.quad((-W * 0.3, y, -D / 2 - 1.1), (W * 0.3, y, -D / 2 - 1.1), (W * 0.3, y + 1.0, -D / 2 - 1.1),
                   (-W * 0.3, y + 1.0, -D / 2 - 1.1), M["railing"], normal=(0, 0, -side), double=False)
    if seed % 4 == 2 and not vault:
        # pergola on the roof terrace: posts, beams, a leafy top
        for sx in (-1, 1):
            for sz in (-1, 1):
                m.box((sx * W * 0.35, H, sz * D * 0.3), (0.15, 2.3, 0.15), M["plaster"], colour=tuple(t) + (1,))
        m.quad((-W * 0.4, H + 2.3, -D * 0.35), (W * 0.4, H + 2.3, -D * 0.35), (W * 0.4, H + 2.3, D * 0.35),
               (-W * 0.4, H + 2.3, D * 0.35), M["pergola"], normal=(0, 1, 0), double=True)
    return m


def majolica_church(seed, M, tint=(1, 1, 1)):
    """Church of the coast: a nave with a gabled facade (pediment, rose window, portal), a
    transept dome on an octagonal drum clad in majolica tiles with a lantern, and a bell tower
    of stacked stages ending in a small tiled cusp."""
    r = np.random.default_rng(seed)
    m = Mesh()
    W = r.uniform(10, 13)
    D = r.uniform(18, 24)
    H = r.uniform(9, 12)
    t = tuple(tint)
    S.walls(m, S.rect(W, D), 0, H, M["plaster"], tile=(4, 4), tint=t, lo=0.8, plinth=3.0)
    S.gable_roof(m, W, D, H, 22, M["tiles"], M["plaster"], overhang=0.4, ridge_x=False, gable_tint=t)
    # facade pilasters and pediment band
    for sx in (-1, 0.33, -0.33, 1):
        m.box((sx * W * 0.46, -1.0, -D / 2 - 0.15), (0.6, H + 1.0, 0.3), M["plaster"], colour=tuple(np.array(t) * 0.92) + (1,))
    S.window(m, (0, 0, -D / 2), (1, 0, 0), (0, 0, -1), 2.2, 3.8, M["door_arch"], offset=0.2)
    S.window(m, (0, H * 0.62, -D / 2), (1, 0, 0), (0, 0, -1), 2.2, 2.2, M["rose"], offset=0.2)
    for sx in (-1, 1):
        for k in range(3):
            z = -D / 2 + D * (k + 0.5) / 3
            S.window(m, (sx * W / 2, H * 0.45, z), (0, 0, -sx), (sx, 0, 0), 1.1, 2.6, M["church_win"])
    # dome over the crossing
    dz = D * 0.15
    dr = W * 0.32
    ring = S.polygon_ring(8, dr * 1.08, math.pi / 8)
    ring = [(x, z + dz) for x, z in ring]
    m.prism(ring, H - 0.5, H + 2.6, M["plaster"], tile=(3, 3), top=False, colour=t + (1,))
    for k in range(8):
        a = math.pi / 8 + 2 * math.pi * (k + 0.5) / 8
        out = np.array([math.cos(a), 0, math.sin(a)])
        right = np.array([-math.sin(a), 0, math.cos(a)])
        S.window(m, np.array([0, H + 0.6, dz]) + out * dr * 1.0, right, out, 0.6, 1.3, M["church_win"])
    dm = M["majolica"] if seed % 2 == 0 else M["majolica2"]
    tip = S.dome(m, (0, H + 2.6, dz), dr, "hemi", dm, segments=16, h=dr * 1.05, u_tiles=4)
    S.drum(m, (0, tip - 0.1, dz), dr * 0.25, 1.2, M["plaster"], segments=8, tint=t)
    tip2 = S.dome(m, (0, tip + 1.1, dz), dr * 0.28, "pointed", dm, segments=8, u_tiles=2)
    S.finial(m, (0, tip2, dz), 0.9, None, kind="ball", colour=(0.3, 0.3, 0.32))
    # bell tower beside the facade
    bx, bz = W / 2 + 2.2, -D / 2 + 2.2
    bw = 3.6
    bh = H * 1.6
    S.walls(m, S.rect(bw, bw, bx, bz), 0, bh, M["plaster"], tile=(3, 3), tint=t, lo=0.8, plinth=3.0)
    for k in range(int(bh / 4)):
        m.prism(S.rect(bw + 0.2, bw + 0.2, bx, bz), 4 * (k + 1) - 0.3, 4 * (k + 1), M["plaster"], tile=(3, 0.3),
                top=False, colour=tuple(np.array(t) * 0.9) + (1,))
    for side in range(4):
        a = side * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        S.window(m, np.array([bx, bh - 3.2, bz]) + out * bw / 2, right, out, 1.4, 2.6, M["church_win"])
    m.cap(S.rect(bw, bw, bx, bz), bh, M["plaster"], tile=(3, 3), colour=t + (1,))
    oc = [(x + bx, z + bz) for x, z in S.polygon_ring(8, bw * 0.45, math.pi / 8)]
    m.prism(oc, bh, bh + 2.0, M["plaster"], tile=(2, 2), top=False, colour=t + (1,))
    tip3 = S.dome(m, (bx, bh + 2.0, bz), bw * 0.45, "pointed", dm, segments=8, h=bw * 0.8, u_tiles=2)
    S.finial(m, (bx, tip3, bz), 1.0, None, kind="ball", colour=(0.3, 0.3, 0.32))
    return m


def edicola(seed, M):
    """Roadside shrine: a plastered pillar with a niche under a small tiled roof, a painted
    panel in the niche, a little shelf of flowers."""
    m = Mesh()
    m.box((0, -0.8, 0), (1.0, 3.0, 0.6), M["plaster"])
    S.window(m, (0, 1.2, -0.3), (1, 0, 0), (0, 0, -1), 0.6, 0.85, M["shrine_panel"], offset=0.01)
    S.gable_roof(m, 1.2, 0.8, 2.2, 30, M["tiles"], M["plaster"], overhang=0.1, ridge_x=False)
    m.box((0, 1.05, -0.4), (0.7, 0.08, 0.25), None, colour=(0.6, 0.5, 0.4, 1))
    return m


def boat(seed, M):
    """Wooden fishing boat (gozzo): a lofted hull (white planks, coloured band), a small cabin
    on some."""
    r = np.random.default_rng(seed)
    m = Mesh()
    L = r.uniform(5.5, 8.0)
    B = L * 0.32
    Hh = 1.0
    rings = []
    n = 9
    for k in range(n):
        t = k / (n - 1)
        x = (t - 0.5) * L
        w = B / 2 * math.sin(math.pi * min(max(t, 0.03), 0.97)) ** 0.6
        sheer = Hh + 0.25 * (2 * abs(t - 0.5)) ** 2
        rings.append([(x, -0.3, 0.0), (x, 0.0, w * 0.55), (x, sheer * 0.6, w), (x, sheer, w * 0.98)])
    for k in range(n - 1):
        for j in range(3):
            for side in (1, -1):
                a0, a1 = rings[k][j], rings[k][j + 1]
                b0, b1 = rings[k + 1][j], rings[k + 1][j + 1]
                q = [np.array([a0[0], a0[1], a0[2] * side]), np.array([b0[0], b0[1], b0[2] * side]),
                     np.array([b1[0], b1[1], b1[2] * side]), np.array([a1[0], a1[1], a1[2] * side])]
                nrm = np.cross(q[1] - q[0], q[3] - q[0])
                if nrm[2] * side < 0:
                    nrm = -nrm
                m.quad(q[0], q[1], q[2], q[3], M["boat_band"] if j == 2 else M["boat"], normal=nrm)
    # deck
    for k in range(n - 1):
        a, b = rings[k][3], rings[k + 1][3]
        q = [np.array([a[0], a[1] - 0.15, -a[2]]), np.array([b[0], b[1] - 0.15, -b[2]]), np.array([b[0], b[1] - 0.15, b[2]]),
             np.array([a[0], a[1] - 0.15, a[2]])]
        m.quad(q[0], q[1], q[2], q[3], None, normal=(0, 1, 0), colour=(0.55, 0.42, 0.3, 1))
    if seed % 2:
        m.box((L * 0.1, Hh - 0.15, 0), (1.4, 1.1, B * 0.6), M["boat"])
    return m


def vineyard_row(seed, M, length=30.0):
    m = Mesh()
    n = int(length / 5)
    for k in range(n + 1):
        x = -length / 2 + length * k / n
        m.box((x, -0.3, 0), (0.08, 2.0, 0.08), None, colour=(0.45, 0.38, 0.3, 1))
    # leafy band along the wires, both sides
    for side in (1, -1):
        q = [np.array([-length / 2, 0.6, 0.18 * side]), np.array([length / 2, 0.6, 0.18 * side]),
             np.array([length / 2, 1.6, 0.06 * side]), np.array([-length / 2, 1.6, 0.06 * side])]
        S.tiled_poly(m, q, M["vine"], (2.5, 1.0), normal=(0, 0.2, side))
    m.quad((-length / 2, 1.6, -0.06), (length / 2, 1.6, -0.06), (length / 2, 1.6, 0.06), (-length / 2, 1.6, 0.06),
           M["vine"], normal=(0, 1, 0))
    return m


def farmhouse(seed, M):
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D = r.uniform(10, 15), r.uniform(7, 9)
    S.house(m, W, D, int(r.integers(1, 3)), 3.2, M["stone"], "gable", M["tiles"], pitch=22, overhang=0.35,
            win_mat=M["shutter_g"], door_mat=M["door_arch"], wall_tile=(3, 3), roof_tile=(2, 2), rng=r)
    # a lower annex
    mm = Mesh()
    S.house(mm, D * 0.8, D * 0.9, 1, 2.8, M["stone"], "shed" if seed % 2 else "gable", M["tiles"], pitch=18, overhang=0.3,
            win_mat=M["shutter_g"], rng=r)
    m.extend(mm, None, (W / 2 + D * 0.4, 0, 0))
    return m


def hill_town(seed, M):
    """Hill town: a dense cluster of stone and plaster houses with terracotta roofs at several
    heights round a church bell tower (landmark on a rise)."""
    r = np.random.default_rng(seed)
    m = Mesh()
    for k in range(int(r.integers(14, 22))):
        a = r.uniform(0, 2 * math.pi)
        d = 22 * math.sqrt(r.uniform(0.05, 1))
        x, z = d * math.cos(a), d * math.sin(a)
        y = (1 - d / 22) * 6.0
        mm = Mesh()
        W, D = r.uniform(6, 10), r.uniform(6, 9)
        S.house(mm, W, D, int(r.integers(2, 4)), 3.0, M["stone"] if k % 3 else M["plaster"], "gable" if k % 4 else "hip",
                M["tiles"], pitch=20, overhang=0.3, win_mat=M["shutter_g"], rng=r, windows_back=False,
                tint=PASTELS[k % len(PASTELS)] if k % 3 == 0 else (1, 1, 1))
        from ..geom import yaw_matrix
        m.extend(mm, yaw_matrix(r.uniform(0, 2 * math.pi)), (x, y, z))
    bw = 4.0
    bh = 26.0
    S.walls(m, S.rect(bw, bw), 6.0, 6.0 + bh, M["stone"], tile=(3, 3), plinth=8.0)
    for side in range(4):
        a = side * math.pi / 2
        out = np.array([math.sin(a), 0, -math.cos(a)])
        right = np.array([math.cos(a), 0, math.sin(a)])
        S.window(m, np.array([0, 6.0 + bh - 4.0, 0]) + out * bw / 2, right, out, 1.4, 2.8, M["church_win"])
    S.hip_roof(m, bw, bw, 6.0 + bh, 35, M["tiles"], overhang=0.3)
    return m


# =============================================================================================

@register
class Italy(Kit):
    regions = ("southern_italy", "mediterranean")
    contradicts_words = ("cact", "snow", "neve", "a2nfor", "casino", "neon", "vegas", "giza", "mexins", "abet")
    budget_shares = {"grass": 0.12, "tree": 0.32, "building": 0.36, "rock": 0.05, "prop": 0.09, "far": 0.06}

    def ground(self):
        M = materials()
        if self.region == "mediterranean":
            return {"base": [(M["dry_grass"], 0.4), (M["terra"], 0.35), (M["garrigue"], 0.25)], "verge": M["verge"],
                    "verge_width": 4.0, "rock": M["limestone"], "patch_scale": 70.0}
        return {"base": [(M["garrigue"], 0.55), (M["dry_grass"], 0.25), (M["terra"], 0.2)], "verge": M["verge"],
                "verge_width": 4.0, "rock": M["limestone"], "patch_scale": 55.0, "rock_slope": 28.0}

    def build_elements(self):
        M = materials()
        E = {}
        E["pine"] = C.tree("umbrella_pine", variants=4, radius=5.0)
        E["cypress"] = C.tree("cypress", variants=3, radius=1.2)
        E["olive"] = C.tree("olive", variants=4, radius=2.5)
        E["lemon"] = C.tree("lemon", variants=3, radius=1.6)
        E["oleander"] = C.tree("oleander", variants=2, radius=1.4)
        E["house"] = Element("amalfi_house", lambda v: amalfi_house(v * 7 + 1, M).proto("house"), 10, category="building",
                             radius=4.8, max_slope=32, max_step=4.5, face_road=True, yaw_jitter=0.25, tints=PASTELS,
                             mirror=True)
        E["church"] = Element("majolica_church", lambda v: majolica_church(v * 5 + 3, M, PASTELS[v * 2 % 9]).proto(
            "church"), 3, category="building", radius=13.0, max_slope=14, max_step=3.0, face_road=True, yaw_jitter=0.2,
            landmark=True, tag="italy/majolica_church", mirror=False, scale=(1.15, 1.3))
        E["farmhouse"] = Element("farmhouse", lambda v: farmhouse(v * 3 + 1, M).proto("farmhouse"), 3,
                                 category="building", radius=9.0, max_slope=10, max_step=2.0, face_road=True,
                                 yaw_jitter=0.4)
        E["town"] = Element("hill_town", lambda v: hill_town(v * 11 + 4, M).proto("town"), 2, category="far",
                            radius=30.0, max_slope=18, landmark=True, tag="italy/hill_town", mirror=False, base="min",
                            sink=1.0, d_min=50.0)
        E["edicola"] = Element("edicola", lambda v: edicola(v, M).proto("edicola"), 1, category="prop", radius=1.0,
                               max_slope=20, face_road=True, yaw_jitter=0.1, mirror=False, d_min=1.8)
        E["boat"] = Element("boat", lambda v: boat(v + 1, M).proto("boat"), 4, category="prop", radius=4.0,
                            max_slope=50, classes=(4,), base="centre", sink=0.35, d_min=5.0)
        E["wall"] = C.fence_segment("stone", M["drystone"], 9.0, name="drystone_wall", h=1.3)
        E["terrace"] = Element("lemon_terrace", lambda v: FT.terraces(v + 2, M["drystone"], M["terra"], w=26.0, depth=4.5,
                                                                       steps=4, rise=1.5).proto("terrace"),
                               3, category="building", radius=13.0, max_slope=40, max_step=8.0, face_road=True,
                               yaw_jitter=0.15, mirror=False, base="min", sink=0.3)
        E["vines"] = Element("vineyard_row", lambda v: vineyard_row(v, M).proto("vines"), 2, category="grass",
                             radius=15.0, max_slope=18, face_road=True, yaw_jitter=0.05, mirror=False, base="centre",
                             sink=0.0)
        E["grass"] = C.tufts("dry", variants=3, height=(0.5, 0.9), width=(0.9, 1.4))
        E["grass_field"] = C.tufts("dry_field", variants=2, height=(0.5, 0.8), width=(2.6, 3.6), radius=1.2,
                                   name="grass_field")
        E["hills"] = C.far_hills(M["hill"], "inselberg", variants=3, w=(240, 420), h=(35, 80), name="hills_med")
        E["boulder"] = C.boulders(M["limestone"], variants=3)
        return E

    def recipe(self, P, leg, grid, opts, spots):
        E = self.elements()
        rng = P.rng
        cb = P.cat_budget
        coast = self.region == "southern_italy"
        marks = [E["church"], E["town"]] if coast else [E["town"], E["church"]]
        marks = [e for e in marks if e.tag not in P.avoid] or marks
        got = P.landmark(marks[0], spots)
        if coast:
            # stacked houses: clusters on the slopes beside the road (steeper is better)
            ii, jj = np.nonzero((grid.d_edge > 12) & (grid.d_edge < 140) & grid.in_section(grid.s_at) &
                                (grid.slope > 8) & (grid.slope < 32))
            for k in range(int(leg.length / 450) + 2):
                if not len(ii):
                    break
                q = int(rng.integers(len(ii)))
                x, z = grid.xz(ii[q], jj[q])
                P.cluster((x, z), [(E["house"], 1)], int(rng.integers(6, 14)), rng.uniform(25, 45),
                          cat_budget=cb["building"], min_gap=0.5)
            P.scatter([(E["terrace"], 1)], band=(10, 120), density=0.25, cat_budget=cb["building"])
            # lemon trees in rows on the terrace platforms
            from ..geom import yaw_matrix
            for o in [o for o in P.objects if o["element"] == "lemon_terrace"]:
                R = yaw_matrix(o["yaw"])
                pos = np.array(o["pos"])
                for k in range(4):
                    for i in range(5):
                        local = np.array([-10.4 + i * 5.2 + rng.uniform(-0.6, 0.6), (k + 1) * 1.5, k * 4.5 + 2.2]) * o["scale"]
                        w = R @ local + pos
                        P.place(E["lemon"], w[0], w[2], y=w[1], reserve=False, cat_budget=cb["tree"])
            P.scatter([(E["house"], 1)], band=(10, 60), density=0.5, cat_budget=cb["building"])
            # harbour things on water
            P.scatter([(E["boat"], 1)], band=(8, 200), density=0.6, cat_budget=cb["prop"])
            trees = [(E["pine"], 3), (E["cypress"], 1.5), (E["olive"], 2), (E["lemon"], 2), (E["oleander"], 1)]
        else:
            # olive groves on a grid and vineyards in rows
            for k in range(int(leg.length / 500) + 1):
                ii, jj = np.nonzero((grid.d_edge > 15) & (grid.d_edge < 160) & grid.in_section(grid.s_at) &
                                    (grid.slope < 14))
                if not len(ii):
                    break
                q = int(rng.integers(len(ii)))
                x0, z0 = grid.xz(ii[q], jj[q])
                yaw = rng.uniform(0, math.pi)
                d1, d2 = np.array([math.cos(yaw), math.sin(yaw)]), np.array([-math.sin(yaw), math.cos(yaw)])
                if k % 2 == 0:
                    for a in range(-4, 5):
                        for b in range(-4, 5):
                            p = np.array([x0, z0]) + d1 * a * 8.0 + d2 * b * 8.0 + rng.uniform(-0.8, 0.8, 2)
                            if grid.free(np.array([p[0]]), np.array([p[1]]), 2.0, d_min=6.0, max_slope=16)[0]:
                                P.place(E["olive"], p[0], p[1], cat_budget=cb["tree"])
                else:
                    for b in range(-6, 7):
                        p = np.array([x0, z0]) + d2 * b * 2.6
                        if grid.free(np.array([p[0]]), np.array([p[1]]), 6.0, d_min=6.0, max_slope=16)[0]:
                            P.place(E["vines"], p[0], p[1], yaw=yaw, cat_budget=cb["grass"])
            P.scatter([(E["farmhouse"], 1)], band=(20, 120), density=0.12, cat_budget=cb["building"])
            trees = [(E["olive"], 3), (E["cypress"], 2), (E["pine"], 1.5), (E["oleander"], 0.5)]
        if not got:
            P.landmark(marks[-1], spots)
        # dry-stone walls along the road
        for side in (1, -1):
            for run in P.along(5.0, side=side, spacing=9.0, radius=1.0, max_slope=22):
                if len(run) >= 2:
                    mm = Mesh()
                    pts = [np.array(p) for p in run]
                    for a, b in zip(pts[:-1], pts[1:]):
                        if rng.random() < 0.75:
                            e = b - a
                            L = np.linalg.norm(e[[0, 2]])
                            if L < 1:
                                continue
                            yaw = math.atan2(e[2], e[0])
                            seg = Mesh()
                            S.walls(seg, [(-L / 2, -0.3), (L / 2, -0.3), (L / 2, 0.3), (-L / 2, 0.3)], 0.0,
                                    rng.uniform(0.8, 1.2), materials()["drystone"], tile=(2.0, 2.0), plinth=0.8, lo=0.8)
                            seg.cap([(-L / 2, -0.3), (L / 2, -0.3), (L / 2, 0.3), (-L / 2, 0.3)], 1.0,
                                    materials()["drystone"], tile=(1.5, 1.5))
                            from ..geom import yaw_matrix
                            mm.extend(seg, yaw_matrix(yaw), (a + b) / 2)
                    P.add_mesh(mm, "prop", reserve_pts=run, radius=1.0)
        P.scatter([(E["edicola"], 1)], band=(2.0, 8), density=0.08, cat_budget=cb["prop"])
        P.scatter(trees, band=(6, 40), density=2.6, cat_budget=cb["tree"])
        P.scatter(trees, band=(40, 400), density=2.2, cat_budget=cb["tree"], noise=(110, 0.3))
        P.scatter([(E["grass"], 3), (E["grass_field"], 2)], band=(1.5, 30), density=200, cat_budget=cb["grass"],
                  noise=(40, 0.4), reserve=False)
        P.scatter([(E["boulder"], 1)], band=(4, 60), density=0.3, cat_budget=cb["rock"])
        P.scatter([(E["hills"], 1)], band=(240, 420), density=0.03, cat_budget=cb["far"])


def _italy_r2(cls):
    def slot_buildings(self):
        E = self.elements()
        if self.region == "mediterranean":
            return [(E["farmhouse"], "small"), (E["church"], "large")]
        return [(E["house"], "small"), (E["church"], "large")]

    def line_element(self, kind):
        return self.elements()["wall"]

    def roadside_spec(self):
        E = self.elements()
        out = [(E["edicola"], (5.5, 7.0), 320.0, 0.75), (E["boulder"], (6.0, 9.0), 70.0, 0.3)]
        if self.region == "southern_italy":
            out += [(E["house"], (8.0, 14.0), 40.0, 0.5), (E["terrace"], (10.0, 22.0), 120.0, 0.45)]
        else:
            out += [(E["farmhouse"], (12.0, 22.0), 160.0, 0.45)]
        return out

    def near_trees(self):
        E = self.elements()
        if self.region == "southern_italy":
            return [(E["pine"], 3.0), (E["cypress"], 2.0), (E["olive"], 2.0), (E["lemon"], 1.0), (E["oleander"], 1.0)]
        return [(E["cypress"], 3.0), (E["olive"], 3.0), (E["pine"], 1.5)]

    cls.slot_buildings = slot_buildings
    cls.line_element = line_element
    cls.roadside_spec = roadside_spec
    cls.near_trees = near_trees
    cls.large_as_cluster = True
    return cls


_italy_r2(Italy)


def _italy_sign(self):
    if not hasattr(self, "_hoarding"):
        self._hoarding = C.hoarding("it_hoarding", "BUON VIAGGIO", "LIMONI  -  OLIO  -  VINO", bg=["#f0e0a0", "#2a5a8a"],
                                    fg=["#7a2a10", "#f4f0e0"])
    return self._hoarding


Italy.sign_element = _italy_sign
