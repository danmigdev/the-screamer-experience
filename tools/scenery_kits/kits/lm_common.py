"""Round 3 landmarks: shared materials (prefix lm/) and parts used by several landmark builders
(battlements, lattice towers, lighthouses, forts, market stalls, rock arches, columnar cacti,
animal silhouettes, ponds, steam). Everything procedural and generic; texts are made up."""

import math

import numpy as np
from PIL import Image, ImageDraw

from .. import features as FT
from .. import lib
from .. import noise as nz
from .. import painter as P
from .. import shells as S
from ..geom import Mesh, yaw_matrix


# =============================================================================================
# Painters only the landmarks use

def p_steam(w, h, seed, colour="#f2f4f6", shade="#b8c0c8"):
    """Rising steam plume cut-out (alpha): soft blobs stacked and widening upwards."""
    r = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / w, 1.0 - yy / h
    f = np.zeros((h, w), np.float32)
    for k in range(40):
        t = r.uniform(0, 1) ** 0.7
        cx = 0.5 + r.normal(0, 0.05 + 0.14 * t)
        cy = 0.05 + 0.75 * t
        rad = 0.1 + 0.28 * t
        f = np.maximum(f, np.clip(1 - np.hypot((u - cx) / rad, (v - cy) / (rad * 1.1)), 0, 1))
    n = P._field(w, h, seed, 5.0, 3)
    a = (f + 0.18 * n > 0.35).astype(np.float32)
    col = P._c(shade) + (P._c(colour) - P._c(shade)) * np.clip(v * 1.4 + 0.2 * f, 0, 1)[..., None]
    return np.concatenate([col, a[..., None]], 2)


def p_clock(w, h, seed, face="#f2eee2", ring="#2a2622", hands="#1a1816"):
    """Round clock face (alpha outside the dial): ring, twelve marks, two hands."""
    ss = 4
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c, R = (W / 2, H / 2), min(W, H) * 0.47
    d.ellipse((c[0] - R, c[1] - R, c[0] + R, c[1] + R), fill=P._rgb255(face), outline=P._rgb255(ring),
              width=int(R * 0.1))
    for k in range(12):
        a = 2 * math.pi * k / 12
        r0 = R * (0.72 if k % 3 == 0 else 0.8)
        d.line((c[0] + math.sin(a) * r0, c[1] - math.cos(a) * r0, c[0] + math.sin(a) * R * 0.86,
                c[1] - math.cos(a) * R * 0.86), fill=P._rgb255(ring), width=int(R * (0.07 if k % 3 == 0 else 0.04)))
    for a, L, wd in ((math.radians(305), 0.5, 0.08), (math.radians(60), 0.72, 0.05)):
        d.line((c[0], c[1], c[0] + math.sin(a) * R * L, c[1] - math.cos(a) * R * L), fill=P._rgb255(hands),
               width=int(R * wd))
    return np.asarray(im.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255.0


# =============================================================================================
# Materials (only those of placed landmarks reach a track's atlas)

def L_():
    d = lib.define
    L = {}
    L["stone"] = d("lm/stone", P.p_stone, size=(128, 128), cls=P.BRICK, kind="ashlar",
                   colours=("#b8ac98", "#a89c88", "#c4b8a4", "#9c907c"), courses=6)
    L["stone_ochre"] = d("lm/stone_ochre", P.p_stone, size=(128, 128), cls=P.BRICK, kind="ashlar",
                         colours=("#c8a878", "#b89868", "#d4b488", "#a88858"), courses=6)
    L["stone_grey"] = d("lm/stone_grey", P.p_stone, size=(128, 128), cls=P.BRICK, kind="ashlar",
                        colours=("#9a9894", "#8a8884", "#a8a6a0", "#7c7a76"), courses=7)
    L["rubble"] = d("lm/rubble", P.p_stone, size=(128, 128), cls=P.BRICK, kind="rubble",
                    colours=("#a89a84", "#988a74", "#b8aa94", "#8c7e6a"))
    L["fieldstone"] = d("lm/fieldstone", P.p_stone, size=(128, 128), cls=P.BRICK, kind="dry",
                        colours=("#8a8680", "#9a968e", "#7a766e", "#a8a49a"))
    L["brick"] = d("lm/brick", P.p_brick, size=(64, 64), cls=P.BRICK, courses=12)
    L["brick_dark"] = d("lm/brick_dark", P.p_brick, size=(64, 64), cls=P.BRICK, courses=12,
                        colours=("#6a3426", "#7a3e2c", "#5c2c20", "#843e2c"), mortar="#9a9080")
    L["whitewash"] = d("lm/whitewash", P.p_plaster, size=(128, 128), cls=P.FACADE, base="#f6f4ee", patches=0.2,
                       stains=0.35, cracks=0.1)
    L["plaster_yellow"] = d("lm/plaster_yellow", P.p_plaster, size=(128, 128), cls=P.FACADE, base="#e6c478",
                            patches=0.25, stains=0.35, tint=False)
    L["adobe"] = d("lm/adobe", P.p_adobe, size=(128, 128), cls=P.FACADE, base="#c49a6c")
    L["adobe_white"] = d("lm/adobe_white", P.p_adobe, size=(128, 128), cls=P.FACADE, base="#d8c8b0", wash=0.85,
                         wash_colour="#f0ebe0")
    L["mud_red"] = d("lm/mud_red", P.p_adobe, size=(128, 128), cls=P.FACADE, base="#a8643c", straw=0.6)
    L["thatch"] = d("lm/thatch", P.p_thatch, size=(64, 64), cls=P.GRASS, colour="#b89a62", dark="#6a5634")
    L["thatch_dark"] = d("lm/thatch_dark", P.p_thatch, size=(64, 64), cls=P.GRASS, colour="#8a7448", dark="#4a3c26",
                         wet=0.3)
    L["planks"] = d("lm/planks", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#8a6a48", vertical=True)
    L["planks_grey"] = d("lm/planks_grey", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#8a8478", vertical=True,
                         weather=0.8)
    L["planks_red"] = d("lm/planks_red", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#8a6a48", vertical=True,
                        paint="#a8322a", peel=0.2, tint=False)
    L["planks_white"] = d("lm/planks_white", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#8a8070", paint="#eeece4",
                          peel=0.15)
    L["logs"] = d("lm/logs", P.p_logs, size=(128, 128), cls=P.WOOD, colour="#7a5a3a")
    L["roof_tiles"] = d("lm/roof_tiles", P.p_roof, size=(128, 128), cls=P.BRICK, kind="pantile")
    L["roof_slate"] = d("lm/roof_slate", P.p_roof, size=(128, 128), cls=P.CONCRETE, kind="flat",
                        colours=("#5a5e64", "#4e5258", "#666a70"), rows=14)
    L["roof_shingle"] = d("lm/roof_shingle", P.p_roof, size=(128, 128), cls=P.WOOD, kind="shingle",
                          colours=("#7a6a58", "#6a5a4a", "#8a7a66"))
    L["roof_metal"] = d("lm/roof_metal", P.p_roof, size=(128, 128), cls=P.METAL, kind="metal", colours=("#b8bcbe",))
    L["roof_green"] = d("lm/roof_green", P.p_roof, size=(64, 64), cls=P.METAL, kind="metal", colours=("#3a7a5a",),
                        tint=False)
    L["roof_red"] = d("lm/roof_red", P.p_roof, size=(64, 64), cls=P.METAL, kind="metal", colours=("#9a3a2a",),
                      tint=False)
    L["corrugated"] = d("lm/corrugated", P.p_corrugated, size=(128, 128), cls=P.METAL)
    L["corr_rust"] = d("lm/corr_rust", P.p_corrugated, size=(128, 128), cls=P.METAL, rust=0.8)
    L["corr_red"] = d("lm/corr_red", P.p_corrugated, size=(128, 128), cls=P.METAL, paint="#a83a2a", rust=0.25,
                      tint=False)
    L["metal"] = d("lm/metal", P.p_metal, size=(64, 64), cls=P.METAL)
    L["steel"] = d("lm/steel", P.p_metal, size=(64, 64), cls=P.METAL, colour="#5a5e62", rust=0.15)
    L["concrete"] = d("lm/concrete", P.p_plaster, size=(128, 128), cls=P.CONCRETE, base="#b4b0a8", rough=1.0,
                      patches=0.4, stains=0.9, cracks=0.4)
    L["window"] = d("lm/window", P.p_window, size=(32, 64), cls=P.FACADE, tint=False, style="plain", sill=False)
    L["window_arch"] = d("lm/window_arch", P.p_window, size=(32, 64), cls=P.FACADE, tint=False, style="plain",
                         arch=True, panes=(2, 4), alpha=True)
    L["shutters"] = d("lm/shutters", P.p_window, size=(32, 64), cls=P.FACADE, tint=False, style="shutters")
    L["door"] = d("lm/door", P.p_door, size=(32, 64), cls=P.WOOD, tint=False, style="planks", colour="#5a4430")
    L["door_arch"] = d("lm/door_arch", P.p_door, size=(64, 96), cls=P.WOOD, tint=False, style="double",
                       colour="#5a3a28", arch=True, alpha=True)
    L["water"] = d("lm/water", P.p_water, size=(128, 128), cls=P.OTHER, tint=False)
    L["water_murky"] = d("lm/water_murky", P.p_water, size=(128, 128), cls=P.OTHER, tint=False, deep="#4a4a30",
                         shallow="#7a7448", murky=0.7)
    L["ice"] = d("lm/ice", P.p_ground, size=(128, 128), cls=P.OTHER, colours=("#d8e4ec", "#c4d4e0", "#e8eef4"),
                 scale=6.0, contrast=0.6, streaks=0.6, streak_colour="#f4f8fc")
    L["salt"] = d("lm/salt", P.p_ground, size=(128, 128), cls=P.DIRT, colours=("#ece8e0", "#dcd6cc", "#f4f2ec"),
                  scale=3.0, contrast=0.5)
    L["mineral"] = d("lm/mineral", P.p_ground, size=(128, 128), cls=P.DIRT, colours=("#e8dcc0", "#d8a858", "#c8784a",
                                                                                    "#f0ece0"), scale=4.0)
    L["mud"] = d("lm/mud", P.p_ground, size=(128, 128), cls=P.DIRT, colours=("#6a5038", "#7a5e42", "#584430"),
                 scale=4.0)
    L["mosaic"] = d("lm/mosaic", P.p_majolica, size=(128, 128), cls=P.FACADE, tint=False,
                    colours=("#c83a2a", "#2a6ab0", "#e8b830", "#3a8a5a", "#f0ece0"), motif="diamond", cells=24)
    L["carved"] = d("lm/carved", P.p_carved, size=(128, 128), cls=P.BRICK, base="#d8d0c0", rows=3)
    L["clock"] = d("lm/clock", p_clock, size=(64, 64), cls=P.SIGN, tint=False, alpha=True)
    L["steam"] = d("lm/steam", p_steam, size=(64, 128), cls=P.OTHER, tint=False, alpha=True)
    L["cactus"] = d("lm/cactus", P.p_planks, size=(64, 128), cls=P.FOLIAGE, colour="#5a7a48", vertical=True, boards=10,
                    gap=0.05, weather=0.2)
    L["rock_red"] = d("lm/rock_red", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#a45a3a", "#b86e48", "#8a4a30"),
                      strata=0.5, cracks=0.4)
    L["rock_grey"] = d("lm/rock_grey", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#8a8884", "#9e9a94", "#6e6c68"),
                       cracks=0.5, lichen=0.3)
    L["rock_tan"] = d("lm/rock_tan", P.p_rock, size=(128, 128), cls=P.BRICK, colours=("#c4a47a", "#d4b48a", "#a8885e"),
                      strata=0.6, cracks=0.3)
    L["flag_prayer"] = d("lm/flag_prayer", P.p_flag, size=(64, 32), cls=P.OTHER, tint=False, alpha=True, kind="prayer")
    L["flag_red"] = d("lm/flag_red", P.p_flag, size=(32, 32), cls=P.OTHER, tint=False, alpha=True, kind="pennant",
                      colour="#c83a2a")
    L["flag_saffron"] = d("lm/flag_saffron", P.p_flag, size=(32, 32), cls=P.OTHER, tint=False, alpha=True,
                          kind="pennant", colour="#f08020")
    L["awnings"] = [d("lm/awning_%d" % k, P.p_awning, size=(64, 64), cls=P.OTHER, tint=False, colours=c)
                    for k, c in enumerate([("#c83a2a", "#f0e8d8"), ("#2a6ab0", "#f0e8d8"), ("#e8a020", "#3a7a3a"),
                                           ("#8a3a8a", "#f0c020")])]
    L["crates"] = d("lm/crates", P.p_crates, size=(64, 64), cls=P.OTHER, tint=False)
    L["band"] = d("lm/band", P.p_painted_band, size=(128, 32), cls=P.FACADE, tint=False, kind="triangles")
    return L


def sign(name, text, second=None, bg="#f0e6c8", fg="#3a2010", size=(256, 64), script=None, border=None):
    return lib.define("lm/sign_" + name, P.p_sign, size=size, cls=P.SIGN, tint=False, text=text, second=second, bg=bg,
                      fg=fg, border=border, font_scale=0.5 if second else 0.62, second_scale=0.24, script=script,
                      weather=0.3)


# =============================================================================================
# Small geometry helpers

def rot_y(a):
    return yaw_matrix(a)


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], float)


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], float)


def put(m, part, x=0.0, y=0.0, z=0.0, yaw=0.0, scale=1.0):
    """Adds a sub-mesh, rotated about y and scaled, at (x, y, z)."""
    m.extend(part, rot_y(yaw) * scale, (x, y, z))
    return m


def seg_box(m, a, b, w, h, mat=None, colour=(1, 1, 1, 1), y0=None, tile=None):
    """A wall-like box from plan point a to b (x, z), width w, from y0 (default 0) up h."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    L = float(np.linalg.norm(b - a))
    if L < 1e-3:
        return m
    c = (a + b) / 2
    yaw = math.atan2(b[1] - a[1], b[0] - a[0])
    m.box((c[0], y0 or 0.0, c[1]), (L, h, w), mat, colour=colour, yaw=yaw, tile=tile)
    return m


def beam(m, a, b, r, mat=None, colour=(0.4, 0.32, 0.24, 1), sides=4):
    m.tube([np.asarray(a, float), np.asarray(b, float)], [r, r], sides, mat, colour=colour)
    return m


def merlons(m, pts, y, h=0.9, w=0.8, gap=0.7, depth=0.6, mat=None, colour=(1, 1, 1, 1), closed=True, kind="box"):
    """Battlements along a polyline at height y: square merlons ('box'), swallowtails ('fork')
    or Sahelian pinnacles ('cone')."""
    pts = [np.asarray(p, float) for p in pts]
    n = len(pts)
    segs = [(pts[i], pts[(i + 1) % n]) for i in range(n if closed else n - 1)]
    for a, b in segs:
        L = float(np.linalg.norm(b - a))
        k = max(1, int(L / (w + gap)))
        dvec = (b - a) / L
        yaw = math.atan2(dvec[1], dvec[0])
        for i in range(k):
            c = a + dvec * (L * (i + 0.5) / k)
            if kind == "cone":
                m.lathe([(w * 0.5, y - 0.1), (w * 0.38, y + h * 0.6), (0.0, y + h)], 5, mat, centre=(c[0], 0, c[1]),
                        colour=colour)
            else:
                m.box((c[0], y, c[1]), (w, h, depth), mat, colour=colour, yaw=yaw)
                if kind == "fork":
                    m.box((c[0], y + h, c[1]), (w * 0.3, h * 0.45, depth), mat, colour=colour, yaw=yaw)
    return m


def tent_spire(m, centre, r, y, h, mat, n=8, colour=(1, 1, 1, 1), finial_col=None):
    m.lathe([(r * 1.1, y), (r * 0.12, y + h), (0.0, y + h * 1.02)], n, mat, centre=centre, colour=colour,
            phase=math.pi / n, u_tiles=max(1, n // 2), v_tiles=2)
    if finial_col:
        m.lathe([(0.12, y + h), (0.22, y + h + 0.3), (0.0, y + h + 0.8)], 6, None, centre=centre,
                colour=tuple(finial_col) + (1,))
    return y + h


def lattice_tower(m, H, base, top, mat=None, colour=(0.42, 0.34, 0.26, 1), r=0.14, sections=5, cab=None, L=None):
    """Four-legged lattice tower (timber or steel), braced in sections, with a platform and an
    optional cab (W, h, roof_mat, wall_mat, window_mat)."""
    leg = []
    for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        a = np.array([sx * base, -0.5, sz * base])
        b = np.array([sx * top, H, sz * top])
        beam(m, a, b, r, mat, colour, sides=5)
        leg.append((a, b))
    for k in range(sections):
        t0, t1 = k / sections, (k + 1) / sections
        for i in range(4):
            a0 = leg[i][0] + (leg[i][1] - leg[i][0]) * t0
            a1 = leg[i][0] + (leg[i][1] - leg[i][0]) * t1
            b0 = leg[(i + 1) % 4][0] + (leg[(i + 1) % 4][1] - leg[(i + 1) % 4][0]) * t0
            b1 = leg[(i + 1) % 4][0] + (leg[(i + 1) % 4][1] - leg[(i + 1) % 4][0]) * t1
            beam(m, a0, b1, r * 0.55, mat, colour)
            beam(m, b0, a1, r * 0.55, mat, colour)
            beam(m, a1, b1, r * 0.6, mat, colour)
    m.box((0, H, 0), (top * 2 + 1.6, 0.25, top * 2 + 1.6), mat, colour=colour)
    if cab:
        W, ch, roof_mat, wall_mat, win = cab
        m.box((0, H + 0.25, 0), (W, 1.0, W), wall_mat, colour=(1, 1, 1, 1))
        for k in range(4):
            a = k * math.pi / 2
            out = np.array([math.sin(a), 0, -math.cos(a)])
            right = np.array([math.cos(a), 0, math.sin(a)])
            m.card(np.array([0, H + 1.25, 0]) + out * W / 2, (0, 1, 0), right, W * 0.9, ch - 1.0, win, double=False,
                   normal=out, alpha=None)
        for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            beam(m, (sx * W / 2, H + 1.2, sz * W / 2), (sx * W / 2, H + ch, sz * W / 2), 0.08, None, (0.3, 0.3, 0.3, 1))
        S.hip_roof(m, W, W, H + ch, 28, roof_mat, overhang=0.5, tile=(2, 2))
    else:
        for sx in (-1, 1):
            seg_box(m, (sx * (top + 0.8), -(top + 0.8)), (sx * (top + 0.8), top + 0.8), 0.06, 1.0, None, colour,
                    y0=H + 0.25)
            seg_box(m, (-(top + 0.8), sx * (top + 0.8)), (top + 0.8, sx * (top + 0.8)), 0.06, 1.0, None, colour,
                    y0=H + 0.25)
    return m


def lighthouse(m, H, r0, r1, wall_mat, band_colour, band_n=3, glass=None, cap_mat=None, house=None):
    """Tapered round tower with painted bands, a gallery, a glazed lantern and a dome cap; an
    optional keeper's house (wall_mat, roof_mat) beside it."""
    n = band_n * 2
    for k in range(n):
        y0, y1 = H * k / n, H * (k + 1) / n
        ra, rb = r0 + (r1 - r0) * k / n, r0 + (r1 - r0) * (k + 1) / n
        col = (tuple(band_colour) if k % 2 else (1, 1, 1)) + (1,)
        m.lathe([(ra, y0 - (1.5 if k == 0 else 0)), (rb, y1)], 16, wall_mat, centre=(0, 0, 0), colour=col, u_tiles=4)
    m.lathe([(r1 + 0.9, H), (r1 + 0.9, H + 0.3), (r1 * 0.9, H + 0.35)], 16, None, colour=(0.25, 0.25, 0.27, 1))
    for k in range(16):
        a = 2 * math.pi * k / 16
        beam(m, (math.cos(a) * (r1 + 0.85), H + 0.3, math.sin(a) * (r1 + 0.85)),
             (math.cos(a) * (r1 + 0.85), H + 1.3, math.sin(a) * (r1 + 0.85)), 0.04, None, (0.2, 0.2, 0.22, 1))
    m.lathe([(r1 + 0.85, H + 1.25), (r1 + 0.85, H + 1.32)], 16, None, colour=(0.2, 0.2, 0.22, 1))
    rl = r1 * 0.6
    m.lathe([(rl, H + 0.3), (rl, H + 2.6)], 10, glass, colour=(0.75, 0.85, 0.9, 1))
    tip = S.dome(m, (0, H + 2.6, 0), rl * 1.15, "hemi", cap_mat, segments=12, u_tiles=2, tint=(0.25, 0.27, 0.3))
    m.lathe([(0.1, tip - 0.1), (0.2, tip + 0.2), (0.0, tip + 0.9)], 6, None, colour=(0.2, 0.2, 0.2, 1))
    if house:
        wm, rm = house
        g = Mesh()
        S.house(g, 9.0, 6.5, 1, 3.0, wm, "hip" if rm else "flat", rm, 26, win_mat=house_window(), door_mat=None,
                windows_back=False)
        put(m, g, 0.0, 0.0, -r0 - 4.0)
    return H + 4


def house_window():
    return lib.define("lm/window", P.p_window, size=(32, 64), cls=P.FACADE, tint=False, style="plain", sill=False)


def fort(m, W, D, H, wall_mat, tower="round", crown="box", tower_h=None, tower_r=None, tint=(1, 1, 1), gate_mat=None,
         batter=0.6):
    """Walled enclosure with corner towers (round, square or tapered) and battlements or
    pinnacles; a gate in the front (-z) wall."""
    t = tuple(tint) + (1,)
    tr = tower_r or max(2.2, min(W, D) * 0.08)
    th = tower_h or H * 1.45
    corners = [(-W / 2, -D / 2), (W / 2, -D / 2), (W / 2, D / 2), (-W / 2, D / 2)]
    wt = 1.4
    for i in range(4):
        a, b = corners[i], corners[(i + 1) % 4]
        seg_box(m, a, b, wt, H + 1.6, wall_mat, t, y0=-1.6, tile=(3, 3))
        merlons(m, [a, b], H, 0.9 if crown != "cone" else 1.6, 0.9, 0.8, wt * 0.9, wall_mat, t, closed=False, kind=crown)
    for x, z in corners:
        if tower == "round":
            m.lathe([(tr * (1 + batter * 0.25), -1.6), (tr, th)], 14, wall_mat, centre=(x, 0, z), colour=t, u_tiles=4)
            ring = [(x + px, z + pz) for px, pz in S.polygon_ring(10, tr)]
            m.cap(ring, th, wall_mat, tile=(3, 3), colour=t)
            merlons(m, ring, th, 0.9 if crown != "cone" else 1.6, 0.8, 0.7, 0.6, wall_mat, t, closed=True, kind=crown)
        else:
            sq0 = S.rect(tr * 2 * (1 + batter * 0.3), tr * 2 * (1 + batter * 0.3), x, z)
            sq1 = S.rect(tr * 2, tr * 2, x, z)
            S.loft(m, [(sq0, -1.6), (sq1, th)], wall_mat, tile=(3, 3), tint=tint)
            m.cap(sq1, th, wall_mat, tile=(3, 3), colour=t)
            merlons(m, sq1, th, 0.9 if crown != "cone" else 1.6, 0.8, 0.7, 0.6, wall_mat, t, closed=True, kind=crown)
    # gate: a taller block with a dark arch
    m.box((0, -1.6, -D / 2), (5.0, H + 3.2, wt * 1.6), wall_mat, colour=t, tile=(3, 3))
    if gate_mat:
        S.window(m, (0, 0, -D / 2 - wt * 0.8), (1, 0, 0), (0, 0, -1), 2.6, 3.6, gate_mat, offset=0.04)
    return m


def stall(m, x, z, yaw, awning, crates, seed=0, W=3.4, D=2.2, H=2.5, wood_colour=(0.36, 0.28, 0.2, 1)):
    """Market stall (wooden frame, striped awning, produce crates)."""
    g = Mesh()
    for sx in (-1, 1):
        for sz in (-1, 1):
            g.box((sx * (W / 2 - 0.08), -0.3, sz * (D / 2 - 0.08)), (0.1, H + 0.3 + (0.3 if sz > 0 else 0), 0.1), None,
                  colour=wood_colour)
    g.quad((-W / 2 - 0.2, H - 0.1, -D / 2 - 0.6), (W / 2 + 0.2, H - 0.1, -D / 2 - 0.6), (W / 2 + 0.2, H + 0.4, D / 2),
           (-W / 2 - 0.2, H + 0.4, D / 2), awning, normal=(0, 1, -0.3), double=True)
    g.box((0, 0.0, -D / 2 + 0.45), (W, 0.9, 0.9), crates, mats={"top": crates})
    put(m, g, x, 0.0, z, yaw)
    return m


def rock_arch(m, span, height, thick, mat, seed=0, tint=(1, 1, 1)):
    """Natural arch: two rough pillars of stacked boulders joined by a thick rock span."""
    r = np.random.default_rng(seed)
    for sx in (-1, 1):
        y = 0.0
        while y < height * 0.75:
            s = thick * r.uniform(0.75, 1.0)
            FT.boulder(m, (sx * span / 2 + r.uniform(-0.6, 0.6), y - (1.5 if y == 0 else 0.4), r.uniform(-0.5, 0.5)),
                       (s * 1.1, s * 0.9, s), mat, seed=seed + int(y * 7) + (3 if sx > 0 else 0), sub=2, tint=tint,
                       rough=0.25)
            y += s * 1.3
    path, radii = [], []
    for k in range(13):
        a = math.pi * k / 12
        path.append(np.array([-math.cos(a) * span / 2, height * 0.68 + math.sin(a) * height * 0.32, 0.0]))
        radii.append(thick * (0.9 - 0.25 * math.sin(a)))
    m.tube(path, radii, 9, mat, colour=tuple(tint) + (1,), u_tiles=2, v_len=6.0)
    for k in range(3, 10, 2):
        p = path[k]
        FT.boulder(m, (p[0], p[1] - radii[k] * 0.4, 0), (radii[k] * 1.2, radii[k] * 0.8, radii[k] * 1.05), mat,
                   seed=seed + 50 + k, sub=1, tint=tint, rough=0.22, flat_bottom=False)
    return m


def column_cactus(m, x, z, h, mat, rng, arms=None, r=0.35, curve="saguaro"):
    """Columnar cactus (saguaro / cardon): a ribbed trunk and upturned arms."""
    m.lathe([(r * 1.05, -0.3), (r, h * 0.5), (r * 0.92, h - r * 0.6), (r * 0.6, h - r * 0.15), (0.0, h)], 10, mat,
            centre=(x, 0, z), u_tiles=1, v_tiles=max(1, int(h / 2)), colour=(1, 1, 1, 1))
    n = arms if arms is not None else int(rng.integers(1, 4))
    for k in range(n):
        a = rng.uniform(0, 2 * math.pi)
        y0 = h * rng.uniform(0.35, 0.6)
        out = rng.uniform(0.8, 1.4) if curve == "saguaro" else rng.uniform(0.4, 0.8)
        up = h * rng.uniform(0.25, 0.4)
        dx, dz = math.cos(a), math.sin(a)
        pts = [np.array([x, y0, z]), np.array([x + dx * out * 0.7, y0 + 0.1, z + dz * out * 0.7]),
               np.array([x + dx * out, y0 + 0.5, z + dz * out]), np.array([x + dx * out, y0 + up, z + dz * out])]
        rr = r * 0.62
        m.tube(pts, [rr, rr, rr, rr * 0.7], 7, mat, colour=(1, 1, 1, 1), v_len=2.0)
        m.lathe([(rr * 0.7, 0.0), (0.0, rr * 0.6)], 7, mat, centre=(pts[-1][0], pts[-1][1], pts[-1][2]))
    return m


# ---- animal silhouettes (dark low-poly figures, read at distance) --------------------------

def _limb(m, a, b, r, col):
    m.tube([np.asarray(a, float), np.asarray(b, float)], [r, r * 0.8], 4, None, colour=col)


def animal(m, kind, x, z, yaw=0.0, s=1.0, col=(0.22, 0.2, 0.18, 1), y=0.0):
    """Elephant, giraffe, zebra, camel, llama (guanaco) or cow as a few boxes and tubes."""
    g = Mesh()
    if kind == "elephant":
        g.box((0, 1.5, 0), (1.6, 1.9, 3.2), None, colour=col)
        for sx in (-1, 1):
            for sz in (-1, 1):
                _limb(g, (sx * 0.5, 0, sz * 1.0), (sx * 0.5, 1.7, sz * 1.0), 0.32, col)
            g.box((sx * 0.85, 2.1, -1.6), (0.12, 1.3, 1.0), None, colour=col)
        g.box((0, 2.0, -1.85), (1.0, 1.2, 0.9), None, colour=col)
        g.tube([np.array([0, 2.3, -2.3]), np.array([0, 1.4, -2.6]), np.array([0, 0.3, -2.4])], [0.2, 0.16, 0.1], 5, None,
               colour=col)
        for sx in (-1, 1):
            _limb(g, (sx * 0.3, 2.0, -2.3), (sx * 0.45, 1.7, -2.9), 0.06, (0.85, 0.82, 0.74, 1))
    elif kind == "giraffe":
        for sx in (-1, 1):
            for sz in (-1, 1):
                _limb(g, (sx * 0.25, 0, sz * 0.7), (sx * 0.25, 2.2, sz * 0.6), 0.08, col)
        g.box((0, 2.0, 0), (0.7, 0.9, 1.8), None, colour=col)
        _limb(g, (0, 2.6, -0.7), (0, 4.9, -1.5), 0.17, col)
        g.box((0, 4.8, -1.75), (0.3, 0.35, 0.75), None, colour=col)
    elif kind == "zebra" or kind == "cow":
        for sx in (-1, 1):
            for sz in (-1, 1):
                _limb(g, (sx * 0.22, 0, sz * 0.6), (sx * 0.22, 0.85, sz * 0.6), 0.07, col)
        g.box((0, 0.8, 0), (0.6, 0.65, 1.6), None, colour=col)
        _limb(g, (0, 1.2, -0.75), (0, 1.55, -1.05), 0.14, col)
        g.box((0, 1.25, -1.2), (0.26, 0.3, 0.55), None, colour=col)
    elif kind == "camel":
        for sx in (-1, 1):
            for sz in (-1, 1):
                _limb(g, (sx * 0.25, 0, sz * 0.7), (sx * 0.25, 1.4, sz * 0.65), 0.08, col)
        g.box((0, 1.35, 0), (0.75, 0.75, 1.9), None, colour=col)
        g.lathe([(0.45, 2.05), (0.3, 2.45), (0.0, 2.6)], 6, None, centre=(0, 0, 0.1), colour=col)
        g.tube([np.array([0, 1.7, -0.9]), np.array([0, 1.4, -1.35]), np.array([0, 2.15, -1.65])], [0.13, 0.12, 0.11],
               5, None, colour=col)
        g.box((0, 2.05, -1.85), (0.25, 0.28, 0.55), None, colour=col)
    else:  # llama / guanaco
        for sx in (-1, 1):
            for sz in (-1, 1):
                _limb(g, (sx * 0.18, 0, sz * 0.45), (sx * 0.18, 0.95, sz * 0.42), 0.06, col)
        g.box((0, 0.9, 0), (0.5, 0.55, 1.2), None, colour=col)
        _limb(g, (0, 1.3, -0.5), (0, 2.0, -0.62), 0.11, col)
        g.box((0, 1.95, -0.8), (0.2, 0.24, 0.4), None, colour=col)
    put(m, g, x, y, z, yaw, s)
    return m


def pond(m, rx, rz, mat, rim_mat=None, y=0.12, n=18, seed=0):
    """Irregular pond: a water fan at y, a muddy rim ring just above the ground."""
    r = np.random.default_rng(seed)
    k = 1 + 0.12 * r.standard_normal(n)
    pts = [np.array([math.cos(2 * math.pi * i / n) * rx * k[i], y, math.sin(2 * math.pi * i / n) * rz * k[i]])
           for i in range(n)]
    c = np.array([0.0, y, 0.0])
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        m.poly([c, b, a], [(128, 128), (128 + 128 * (b[0] / rx) * 0.9, 128 + 128 * (b[2] / rz) * 0.9),
                           (128 + 128 * (a[0] / rx) * 0.9, 128 + 128 * (a[2] / rz) * 0.9)], mat, normal=(0, 1, 0))
    if rim_mat:
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            ao, bo = a * np.array([1.25, 1, 1.25]), b * np.array([1.25, 1, 1.25])
            ao[1] = bo[1] = y + 0.05
            m.quad(a + np.array([0, 0.02, 0]), b + np.array([0, 0.02, 0]), bo, ao, rim_mat, normal=(0, 1, 0))
    return m


def steam(m, x, z, h, w, mat, y=0.0):
    for k in range(3):
        a = k * math.pi / 3 + 0.3
        m.card((x, y, z), (0, 1, 0), (math.cos(a), 0, math.sin(a)), max(w, h * 0.85), h, mat, double=True)
    return m


def barrel_vault(m, L, r, y, mat, segments=10, colour=(1, 1, 1, 1), cx=0.0, cz=0.0):
    """Half cylinder along x (wagon roof of a gopuram, an arch bridge's shape)."""
    for k in range(segments):
        a0, a1 = math.pi * k / segments, math.pi * (k + 1) / segments
        p = lambda x, a: np.array([cx + x, y + math.sin(a) * r, cz + math.cos(a) * r])
        nrm = np.array([0, math.sin((a0 + a1) / 2), math.cos((a0 + a1) / 2)])
        m.quad(p(-L / 2, a0), p(L / 2, a0), p(L / 2, a1), p(-L / 2, a1), mat, normal=nrm, colour=colour)
    for sx in (-1, 1):
        pts = [np.array([cx + sx * L / 2, y + math.sin(math.pi * k / segments) * r, cz + math.cos(math.pi * k / segments) * r])
               for k in range(segments + 1)]
        m.poly(pts, [(128 + 128 * math.cos(math.pi * k / segments), 256 - 256 * math.sin(math.pi * k / segments))
                     for k in range(segments + 1)], mat, normal=(sx, 0, 0), colour=colour)
    return m
