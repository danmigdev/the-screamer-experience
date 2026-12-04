"""Africa savanna: red earth and tall golden grass, umbrella acacias, baobabs, thorn scrub,
termite mounds (cathedral, dome, chimney), granite kopjes, rondavel compounds with thatch
roofs, granaries and thorn-branch bomas, distant flat-topped hills and inselbergs.

Also the shared Africa building blocks (rondavel, granary, boma) used by the Sahel kit."""

import math

import numpy as np

from .. import features as FT
from .. import lib
from .. import painter as P
from .. import plants as PLT
from .. import shells as S
from ..geom import Mesh
from ..placement import Element
from . import Kit, register
from . import common as C


def materials():
    d = lib.define
    M = {}
    M["grass"] = C.ground_mat("sav/dry_grass", colours=("#a8844c", "#c09a5c", "#8a6a3c", "#b0703e"), scale=4.0,
                              grass=1.3, grass_colours=("#d8bc70", "#b0904c", "#e4cc88", "#8a7040"), grass_len=0.035,
                              patches=0.35, patch_colour="#9a5432", pebbles=0.06, pebble_colour=("#8a6a58", "#5a4a40"))
    M["grass_dense"] = C.ground_mat("sav/grass_dense", colours=("#b08c50", "#c8a464", "#94743e"), scale=5.0,
                                    grass=2.0, grass_colours=("#dcc074", "#b4944e", "#e8d090", "#9a7c44"),
                                    grass_len=0.045, tufts=0.25, tuft_colour="#806434")
    M["red_earth"] = C.ground_mat("sav/red_earth", colours=("#9a4a28", "#b25a32", "#84402a", "#a8603a"), scale=4.0,
                                  pebbles=0.35, pebble_colour=("#9a7a68", "#5a4438"), cracks=0.25,
                                  crack_colour="#5a2a18", grass=0.25, grass_colours=("#c8a868", "#9a7a48"))
    M["burnt"] = C.ground_mat("sav/burnt", colours=("#6a5a40", "#8a7650", "#4a4234"), scale=4.0, grass=0.8,
                              grass_colours=("#3a3428", "#a89060", "#2a2620"), grass_len=0.03, patches=0.3,
                              patch_colour="#a07a4a")
    M["verge"] = C.ground_mat("sav/verge", colours=("#a04c2a", "#b8643a", "#8a4228"), scale=3.0, pebbles=0.5,
                              pebble_colour=("#a08a78", "#6a5448"), streaks=0.35, streak_colour="#c87a4c")
    M["granite"] = d("sav/granite", P.p_rock, size=(256, 256), cls=P.BRICK, tint=True,
                     colours=("#b09078", "#c8a88a", "#8a7062", "#a88870"), blocky=0.3, cracks=0.45, lichen=0.35,
                     lichen_colour="#a8a070")
    M["red_rock"] = d("sav/red_rock", P.p_rock, size=(128, 128), cls=P.BRICK, tint=False,
                      colours=("#9a5434", "#b46a44", "#7a4028", "#a87050"), strata=0.35, cracks=0.4, lichen=0.2,
                      lichen_colour="#8a8050")
    M["termite"] = d("sav/termite", P.p_ground, size=(128, 128), cls=P.DIRT, tint=True,
                     colours=("#b06038", "#c8784a", "#985030"), scale=3.0, cracks=0.4, crack_colour="#6a3018",
                     pebbles=0.1, pebble_colour=("#a07a60", "#6a4a38"))
    M["hill"] = d("sav/hill", P.p_rock, size=(128, 128), cls=P.DIRT, tint=True,
                  colours=("#8a7656", "#a08a62", "#6e6248"), cracks=0.2, lichen=0.6, lichen_colour="#7a7a48")
    M["mud"] = d("af/mud_wall", P.p_adobe, size=(128, 128), cls=P.FACADE, base="#b8744a", straw=0.4, cracks=0.5)
    M["mud_light"] = d("af/mud_light", P.p_adobe, size=(128, 128), cls=P.FACADE, base="#d8b890", straw=0.3, cracks=0.4,
                       wash=0.5, wash_colour="#ece2d0")
    M["band_zig"] = d("af/band_zigzag", P.p_painted_band, size=(128, 32), cls=P.FACADE, tint=False, kind="zigzag",
                      colours=("#8a2a1a", "#2a2a2a", "#e8e0d0"), base="#d8b890")
    M["band_tri"] = d("af/band_triangles", P.p_painted_band, size=(128, 32), cls=P.FACADE, tint=False, kind="triangles",
                      colours=("#3a3a3a", "#9a3a22", "#e8dcc4"), base="#c89a68")
    M["thatch"] = d("af/thatch", P.p_thatch, size=(128, 128), cls=P.WOOD, colour="#b89a62", dark="#6a5634")
    M["thatch_old"] = d("af/thatch_old", P.p_thatch, size=(128, 128), cls=P.WOOD, colour="#8a7a5a", dark="#4a4030")
    M["door"] = d("af/door", P.p_door, size=(32, 64), cls=P.WOOD, tint=False, style="planks", colour="#5a3e28",
                  frame="#6a4a30")
    M["window"] = d("af/window", P.p_window, size=(32, 32), cls=P.FACADE, tint=False, style="small", frame="#7a5034",
                    bars=True)
    M["wood"] = d("af/poles", P.p_bark, size=(32, 64), cls=P.WOOD, style="furrowed", colour="#6a5440", second="#3a2e22")
    return M


# =============================================================================================
# Africa buildings (shared with the Sahel kit)

def rondavel(seed, M, size=None, wall="mud", roof="thatch", band=None, door=True):
    """Round hut: mud wall (plinth below ground), a painted band near the base on some,
    conical thatch with an overhang, a wooden door, small barred windows, a pole finial."""
    r = np.random.default_rng(seed)
    m = Mesh()
    R = size or r.uniform(2.2, 3.4)
    H = r.uniform(2.0, 2.6)
    n = 16
    ring = S.polygon_ring(n, R)
    S.walls(m, ring, 0.0, H, M[wall], tile=(2.4, 2.4), lo=0.62)
    if band:
        # band 0.5 m tall around the hut at 0.15 m, slightly proud
        ring2 = S.polygon_ring(n, R + 0.03)
        m.prism(ring2, 0.12, 0.6, M[band], tile=(2 * math.pi * R / 6, 0.48), top=False)
    rh = R * r.uniform(0.95, 1.25)
    top = S.cone_roof(m, R, H, rh, M[roof], segments=14, overhang=r.uniform(0.5, 0.8), tile=(1.8, 1.4),
                      droop=r.uniform(0.0, 0.15))
    m.tube([np.array([0, top - 0.3, 0]), np.array([0, top + r.uniform(0.3, 0.9), 0])], [0.06, 0.04], 4, M["wood"])
    if door:
        a = -math.pi / 2
        out = np.array([0.0, 0.0, -1.0])
        S.window(m, (0, -0.05, -R), (1, 0, 0), out, 0.85, 1.75, M["door"])
        for k in range(r.integers(1, 3)):
            a = r.uniform(0.6, 2.4) * (1 if k else -1) - math.pi / 2
            out = np.array([math.cos(a), 0, math.sin(a)])
            right = np.array([-math.sin(a), 0, math.cos(a)])
            S.window(m, out * R + np.array([0, 1.0, 0]), right, out, 0.5, 0.5, M["window"])
    return m


def granary(seed, M):
    """Raised granary: a mud cylinder on four short poles under a pointed thatch cap."""
    r = np.random.default_rng(seed)
    m = Mesh()
    R = r.uniform(0.9, 1.3)
    lift = r.uniform(0.6, 1.0)
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        p = np.array([math.cos(a) * R * 0.6, 0, math.sin(a) * R * 0.6])
        m.tube([p - np.array([0, 0.4, 0]), p + np.array([0, lift + 0.1, 0])], [0.09, 0.08], 5, M["wood"])
    ring = S.polygon_ring(10, R)
    m.prism(ring, lift, lift + R * 1.6, M["mud"], tile=(2.0, 2.0), top=False, bottom=True,
            colour_fn=S.ao(lift, lift + R * 1.6, 0.75))
    S.cone_roof(m, R, lift + R * 1.6, R * 1.6, M["thatch"], segments=10, overhang=0.35, tile=(1.4, 1.2),
                centre=(0, 0, 0))
    return m


def boma_mesh(m, centre, radius, rng, gap_angle=None, h=1.6):
    pts = []
    n = 18
    a0 = gap_angle if gap_angle is not None else rng.uniform(0, 2 * math.pi)
    for k in range(n + 1):
        a = a0 + 0.35 + (2 * math.pi - 0.7) * k / n
        rr = radius * rng.uniform(0.95, 1.05)
        pts.append((centre[0] + rr * math.cos(a), centre[1], centre[2] + rr * math.sin(a)))
    S.stick_fence(m, pts, h, colour=(0.42, 0.33, 0.22), spacing=0.3, rng=rng)
    return pts


# =============================================================================================

@register
class Savanna(Kit):
    regions = ("savanna",)
    contradicts_words = ("cact", "palm", "pino", "pine", "snow", "neve", "casino", "neon", "vegas", "a2nfor",
                         "abet", "a1sky", "a2sky")
    budget_shares = {"grass": 0.24, "tree": 0.34, "building": 0.16, "rock": 0.14, "prop": 0.05, "far": 0.07}

    def ground(self):
        M = materials()
        return {"base": [(M["grass"], 0.5), (M["grass_dense"], 0.25), (M["red_earth"], 0.15), (M["burnt"], 0.1)],
                "verge": M["verge"], "verge_width": 4.5, "rock": M["red_rock"], "patch_scale": 60.0,
                "far": [(M["grass"], 0.6), (M["grass_dense"], 0.4)], "far_d": 140.0}

    def build_elements(self):
        M = materials()
        E = {}
        E["acacia"] = C.tree("acacia_umbrella", variants=4, scale=(0.95, 1.3))
        E["acacia_bare"] = C.tree("acacia_bare", variants=2)
        E["baobab"] = C.tree("baobab", variants=3, radius=4.0, scale=(0.9, 1.15))
        E["baobab_giant"] = C.tree("baobab", variants=1, radius=6.0, scale=(1.65, 1.9), landmark=True,
                                   tag="savanna/giant_baobab", seed0=7)
        E["acacia_lone"] = C.tree("acacia_umbrella", variants=1, radius=7.0, scale=(1.7, 1.9), landmark=True,
                                  tag="savanna/lone_acacia", seed0=17)
        E["fence"] = C.fence_segment("stick", None, 8.0, name="thorn_fence", h=1.5)

        def board(v):
            texts = [("KARIBU", "SAFARI CAMP  12 km"), ("MAJI SAFI", "WELL  2 km"), ("SOKO", "MARKET TUESDAY")]
            t = texts[v % len(texts)]
            mat = lib.define("sav/board_%d" % v, P.p_sign, size=(128, 48), cls=P.SIGN, tint=False, text=t[0], second=t[1],
                             bg=["#f0e0b0", "#2a6a3a", "#c8402a"][v % 3], fg=["#3a2010", "#f4f0e0", "#f8f0d8"][v % 3],
                             border=None, font_scale=0.45, second_scale=0.25, weather=0.45)
            m = Mesh()
            for sx in (-1, 1):
                m.tube([np.array([sx * 0.9, -0.4, 0]), np.array([sx * 0.9, 2.4, 0])], [0.06, 0.05], 5, M["wood"])
            m.quad((-1.2, 1.3, 0), (1.2, 1.3, 0), (1.2, 2.2, 0), (-1.2, 2.2, 0), mat, normal=(0, 0, -1))
            m.quad((1.2, 1.3, 0.03), (-1.2, 1.3, 0.03), (-1.2, 2.2, 0.03), (1.2, 2.2, 0.03), M["wood"], normal=(0, 0, 1))
            return m.proto("board")
        E["board"] = Element("roadside_board", board, 3, category="prop", radius=1.4, max_slope=20, face_road=True,
                             yaw_jitter=0.15, mirror=False, d_min=2.0)
        E["scrub"] = C.tree("acacia_scrub", variants=3, radius=1.6)
        E["grass"] = C.tufts("dry", variants=4, height=(1.0, 1.6), width=(1.3, 2.0))
        E["grass_red"] = C.tufts("dry_red", variants=3, height=(0.8, 1.3), width=(1.2, 1.8))
        E["grass_tall"] = C.tufts("dry", variants=2, height=(1.7, 2.3), width=(1.8, 2.6), name="grass_tall")
        E["grass_field"] = C.tufts("dry_field", variants=3, height=(0.9, 1.4), width=(3.0, 4.2), radius=1.2,
                                   name="grass_field")

        def mound(v):
            kind = ["cathedral", "cathedral", "dome", "chimney", "cathedral", "dome"][v % 6]
            return FT.termite_mound(v * 5 + 1, M["termite"], kind).proto("termite_" + kind)
        E["termite"] = Element("termite_mound", mound, 6, category="rock", radius=1.6, max_slope=30, scale=(0.8, 1.3),
                               sink=0.15, tints=[(1, 1, 1), (0.9, 0.85, 0.82), (1.05, 0.95, 0.9)], d_min=3.0,
                               base="min")
        E["kopje"] = C.kopjes(M["granite"], variants=5)
        E["kopje_big"] = C.kopjes(M["granite"], variants=2, scale=(1.6, 1.9), landmark=True, name="kopje_big",
                                  tag="savanna/balanced_kopje")
        E["boulder"] = C.boulders(M["granite"], variants=4)

        def hut(v):
            wall = "mud_light" if v % 3 == 1 else "mud"
            band = [None, "band_zig", "band_tri", None, "band_zig", None][v % 6]
            roof = "thatch_old" if v % 4 == 3 else "thatch"
            return rondavel(v * 3 + 2, M, wall=wall, roof=roof, band=band).proto("rondavel")
        E["rondavel"] = Element("rondavel", hut, 6, category="building", radius=3.8, max_slope=14, max_step=1.2,
                                face_road=True, yaw_jitter=0.6, scale=(0.9, 1.1),
                                tints=[(1, 1, 1), (0.92, 0.82, 0.74), (1.0, 0.92, 0.84), (0.86, 0.74, 0.66)])
        E["granary"] = Element("granary", lambda v: granary(v + 9, M).proto("granary"), 3, category="building",
                               radius=1.8, max_slope=16, max_step=0.9, scale=(0.9, 1.1))
        E["hill_table"] = C.far_hills(M["hill"], "table", variants=3, w=(160, 320), h=(28, 60))
        E["inselberg"] = C.far_hills(M["granite"], "inselberg", variants=2, w=(90, 160), h=(30, 55), name="inselberg")
        return E

    def recipe(self, P, leg, grid, opts, spots):
        E = self.elements()
        M = materials()
        rng = P.rng
        cb = P.cat_budget
        # landmarks at the best viewpoints: a giant baobab, a kopje with a balanced rock
        marks = [E["baobab_giant"], E["kopje_big"]]
        marks = [e for e in marks if e.tag not in P.avoid] or marks
        used_spots = []
        for el in marks:
            free = [s for s in spots if all(math.hypot(s[0] - u[0], s[1] - u[1]) > 150 for u in used_spots)]
            got = P.landmark(el, free)
            if got:
                used_spots.append(got)
        # villages: compounds of rondavels and granaries inside a thorn boma, a shade acacia
        n_vill = 1 + int(leg.length / 1600) + int(rng.integers(0, 2))
        cand = [s for s in spots if all(math.hypot(s[0] - u[0], s[1] - u[1]) > 120 for u in used_spots)]
        # villages want closer spots than landmarks: sample the 30-90 m band
        ii, jj = np.nonzero((grid.d_edge > 30) & (grid.d_edge < 90) & grid.in_section(grid.s_at) & (grid.slope < 10))
        tries = 0
        made = 0
        while made < n_vill and len(ii) and tries < 60:
            tries += 1
            k = int(rng.integers(len(ii)))
            x, z = grid.xz(ii[k], jj[k])
            if not grid.free(np.array([x]), np.array([z]), 14.0, d_min=22, max_slope=12, max_step=3.0)[0]:
                continue
            if any(math.hypot(x - u[0], z - u[1]) < 300 for u in used_spots):
                continue
            ring_r = rng.uniform(13, 18)
            y = float(grid.h(np.array([x]), np.array([z]))[0])
            mm = Mesh()
            (dx, dz), _ = grid.road_dir(x, z)
            boma_mesh(mm, (x, y, z), ring_r, rng, gap_angle=math.atan2(dz, dx) - 0.35)
            P.add_mesh(mm, "prop")
            P.cluster((x, z), [(E["rondavel"], 3), (E["granary"], 1)], int(rng.integers(4, 8)), ring_r - 4.0,
                      face="centre")
            P.place(E["acacia"], x + rng.uniform(-3, 3), z + rng.uniform(-3, 3), reserve=True) \
                if grid.free(np.array([x]), np.array([z]), 3.0)[0] else None
            grid.reserve(x, z, ring_r + 2)
            used_spots.append((x, z, 0, 0))
            made += 1
        # scattered huts near the road (single homesteads)
        P.scatter([(E["rondavel"], 1)], band=(18, 70), density=0.15, cat_budget=cb["building"])
        # trees: acacias near / mid / far, baobabs, bare trees, scrub
        P.scatter([(E["acacia"], 6), (E["baobab"], 0.5), (E["acacia_bare"], 0.6)], band=(5, 34), density=5.0,
                  cat_budget=cb["tree"])
        P.scatter([(E["scrub"], 1)], band=(3, 34), density=5.0, cat_budget=cb["tree"], noise=(70, 0.4))
        P.scatter([(E["acacia"], 6), (E["baobab"], 0.4), (E["acacia_bare"], 0.4)], band=(34, 85), density=3.0,
                  cat_budget=cb["tree"])
        P.scatter([(E["acacia"], 5), (E["baobab"], 0.6), (E["acacia_bare"], 0.4), (E["scrub"], 1.5)], band=(85, 400),
                  density=2.0, cat_budget=cb["tree"], noise=(120, 0.3))
        # rocks: kopjes, boulders, termite mounds
        P.scatter([(E["kopje"], 1)], band=(25, 380), density=0.06, cat_budget=cb["rock"])
        P.scatter([(E["termite"], 1)], band=(4, 70), density=3.5, cat_budget=cb["rock"])
        P.scatter([(E["boulder"], 1)], band=(3, 60), density=0.8, cat_budget=cb["rock"], noise=(50, 0.5))
        # grass: dense patchy tufts near the road, sparser further out
        P.scatter([(E["grass"], 4), (E["grass_red"], 2), (E["grass_tall"], 1), (E["grass_field"], 4)], band=(1.5, 30),
                  density=420, cat_budget=cb["grass"] * 0.75, noise=(35, 0.3), reserve=False)
        P.scatter([(E["grass_field"], 3), (E["grass_tall"], 1)], band=(30, 70), density=90, cat_budget=cb["grass"],
                  noise=(45, 0.35), reserve=False)
        # distant flat-topped hills and inselbergs
        P.scatter([(E["hill_table"], 3), (E["inselberg"], 2)], band=(230, 420), density=0.035, cat_budget=cb["far"])


def _savanna_r2(cls):
    def slot_buildings(self):
        E = self.elements()
        return [(E["rondavel"], "small"), (E["granary"], "small")]

    def line_element(self, kind):
        return self.elements()["fence"]

    def roadside_spec(self):
        E = self.elements()
        return [(E["termite"], (6.0, 11.0), 32.0, 0.6), (E["boulder"], (6.0, 9.0), 45.0, 0.4),
                (E["board"], (5.5, 7.0), 380.0, 0.6), (E["rondavel"], (10.0, 18.0), 110.0, 0.55),
                (E["granary"], (8.0, 15.0), 170.0, 0.4), (E["fence"], (5.5, 8.0), 90.0, 0.35),
                (E["kopje"], (14.0, 30.0), 260.0, 0.5)]

    def near_trees(self):
        E = self.elements()
        return [(E["acacia"], 5.0), (E["baobab"], 0.8), (E["acacia_bare"], 0.6), (E["scrub"], 1.0)]

    cls.slot_buildings = slot_buildings
    cls.line_element = line_element
    cls.roadside_spec = roadside_spec
    cls.near_trees = near_trees
    cls.large_as_cluster = True
    return cls


_savanna_r2(Savanna)


def _savanna_sign(self):
    if not hasattr(self, "_hoarding"):
        self._hoarding = C.hoarding("sav_hoarding", "KARIBU", "SAFARI LODGE  -  20 km", bg=["#e8a030", "#2a6a3a"],
                                    fg=["#3a1a0a", "#f4f0e0"])
    return self._hoarding


Savanna.sign_element = _savanna_sign
