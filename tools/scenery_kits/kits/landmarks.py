"""Round 3: the landmark catalogue. Every kit gets several distinct landmarks (4-12 per region,
original procedural models in generic regional styles) besides the ones its own module
defines; a landmark may come with companions (trees planted round it: the baobabs of an
avenue, the birches round a chapel, the olives round a farm).

Tags are '<family>/<name>'; a family is shared by the regions of one kit (russia/* for the
steppe, taiga and winter kits, india/* for the plains, hills and Rajasthan, italy/* for
southern Italy and the Mediterranean, usa/* for the three American kits) so a run never sees
the same model twice under two names. Imported by kits._load(), which installs the elements."""

import math

import numpy as np

from ..placement import Element
from . import common as C
from . import lm_common as K
from . import lm_eurasia as EU
from . import lm_world as WO

RU3 = ("russia_steppe", "russia_taiga", "russia_winter")
IN3 = ("india_plains", "india_hills", "rajasthan")
IT2 = ("southern_italy", "mediterranean")


class Spec:
    """One catalogue landmark: build(seed, M, L) -> Mesh; radius = footprint radius (m) for
    spacing and the viewpoint search; companions(v, rng) -> [(species, dx, dz, scale)]."""

    def __init__(self, family, key, regions, build, radius, variants=2, category="building", companions=None,
                 base="max", sink=0.05, max_slope=14.0, max_step=None, face_road=True, d_min=8.0, scale=1.0):
        self.family, self.key, self.regions, self.build = family, key, tuple(regions), build
        self.radius, self.variants, self.category, self.companions = radius, variants, category, companions
        self.base, self.sink, self.max_slope, self.face_road, self.d_min = base, sink, max_slope, face_road, d_min
        self.max_step = max_step if max_step is not None else max(1.2, radius * 0.22)
        self.tag = "%s/%s" % (family, key)
        self.scale = scale


def _ring(species, n, r0, r1, scale=(1.0, 1.2), phase=0.0, skip_front=True):
    def f(v, rng):
        out = []
        for k in range(n):
            a = phase + 2 * math.pi * (k + rng.uniform(-0.2, 0.2)) / n
            if skip_front and abs(math.sin(a) + 1) < 0.25:
                continue
            d = rng.uniform(r0, r1)
            out.append((species, math.cos(a) * d, math.sin(a) * d, rng.uniform(*scale)))
        return out
    return f


def _fixed(items):
    return lambda v, rng: [(sp, dx, dz, s) for sp, dx, dz, s in items]


def _avenue(v, rng):
    out = []
    for i in range(5):
        for sz in (-1, 1):
            out.append(("baobab", -24 + i * 12 + rng.uniform(-1.5, 1.5), sz * 6.5 + rng.uniform(-0.8, 0.8),
                        rng.uniform(1.05, 1.3)))
    return out


def _bamboo(v, rng):
    return [("bamboo", x + rng.uniform(-1, 1), z, rng.uniform(0.9, 1.2)) for x, z in
            ((-13.0, 3.0), (-15.0, 6.0), (13.0, 3.0), (15.5, 5.0), (-6.0, 17.0))] + [("scots_pine", 12.0, 15.0, 1.0)]


def _olives(v, rng):
    pts = [(-24, -6), (-24, 6), (-22, 18), (24, -6), (24, 7), (22, 18), (-10, 20), (8, 21)]
    return [("olive", x + rng.uniform(-1.5, 1.5), z + rng.uniform(-1.5, 1.5), rng.uniform(1.0, 1.25)) for x, z in pts]


def _date_ring(v, rng):
    return [("date_palm", math.cos(a) * rng.uniform(11, 14), math.sin(a) * rng.uniform(8, 10), rng.uniform(1.0, 1.25))
            for a in np.linspace(0.3, 2 * math.pi - 0.3, 9)]


CATALOGUE = [
    # Russia (steppe, taiga, winter)
    Spec("russia", "walled_monastery", RU3, EU.ru_monastery, 26.0, max_step=3.5),
    Spec("russia", "windmill", RU3, EU.ru_windmill, 6.0, max_step=1.6),
    Spec("russia", "fire_tower", RU3, lambda s, M, L: EU.fire_tower(s, M, L), 5.0, max_step=2.0),
    Spec("russia", "mosaic_bus_stop", RU3, EU.ru_mosaic_stop, 9.0, max_step=1.4),
    Spec("russia", "birch_chapel", RU3, EU.ru_birch_chapel, 6.0,
         companions=_ring("birch", 8, 8.5, 12.0, scale=(1.0, 1.15))),
    Spec("russia", "ice_huts", ("russia_winter",), EU.ru_ice_huts, 24.0, base="min", max_step=2.0, max_slope=8.0,
         face_road=False),
    Spec("russia", "memorial", RU3, EU.ru_memorial, 9.0, max_step=1.6),
    Spec("russia", "water_tower", RU3, EU.ru_water_tower, 5.0, max_step=1.6),
    Spec("russia", "manor", RU3, EU.ru_manor, 22.0, max_step=2.5),
    Spec("russia", "grain_elevator", ("russia_steppe", "russia_taiga"), EU.ru_elevator, 26.0, max_step=3.0),
    # India (plains, hills, Rajasthan)
    Spec("india", "stepwell", IN3, EU.in_stepwell, 14.0, max_step=2.0),
    Spec("india", "gopuram", IN3, EU.in_gopuram, 9.5, max_step=2.0),
    Spec("india", "ghat", IN3, EU.in_ghat, 22.0, base="min", max_step=2.5, max_slope=10.0),
    Spec("india", "banyan_shrine", IN3, EU.in_banyan_shrine, 8.0, companions=_fixed([("banyan", 0.0, 1.5, 1.35)])),
    Spec("india", "truck_stop", IN3, EU.in_truck_stop, 16.0, max_step=1.6),
    Spec("india", "clock_tower", IN3, EU.in_clock_tower, 5.0, max_step=1.6),
    Spec("india", "cenotaphs", IN3, EU.in_cenotaphs, 15.0, max_step=2.2),
    # southern Italy / Mediterranean
    Spec("italy", "trulli", IT2, EU.it_trulli, 14.0, max_step=2.0, scale=1.35),
    Spec("italy", "norman_tower", IT2, EU.it_norman_tower, 7.0, max_step=2.2),
    Spec("italy", "coastal_chapel", IT2, EU.it_coastal_chapel, 9.0, max_step=1.8,
         companions=_fixed([("cypress", -7.0, 2.0, 1.1), ("cypress", 7.5, 4.0, 1.2)])),
    Spec("italy", "masseria", IT2, EU.it_masseria, 19.0, max_step=2.4, companions=_olives),
    Spec("italy", "lighthouse", IT2, EU.it_lighthouse, 6.0, max_step=1.8),
    Spec("italy", "aqueduct", IT2, EU.it_aqueduct, 27.0, max_step=4.0, face_road=True),
    # China
    Spec("china", "pailou", ("china",), EU.zh_pailou, 10.0, max_step=1.4),
    Spec("china", "drum_tower", ("china",), EU.zh_drum_tower, 14.0, max_step=2.4),
    Spec("china", "tulou", ("china",), EU.zh_tulou, 18.0, max_step=2.6),
    Spec("china", "moon_gate_garden", ("china",), EU.zh_moon_garden, 18.0, base="min", max_step=2.0,
         companions=_bamboo),
    Spec("china", "karst_pillar", ("china",), EU.zh_karst_pillar, 22.0, category="rock", base="min", sink=2.0,
         max_step=8.0, max_slope=30.0, d_min=20.0),
    Spec("china", "wall_tower", ("china",), EU.zh_wall_tower, 30.0, max_step=4.0),
    Spec("china", "stone_bridge", ("china",), EU.zh_stone_bridge, 16.0, base="min", max_step=1.6, max_slope=8.0),
    # savanna
    Spec("savanna", "baobab_avenue", ("savanna",), WO.sv_avenue_sign, 28.0, variants=1, companions=_avenue,
         max_step=3.0),
    Spec("savanna", "water_hole", ("savanna",), WO.sv_water_hole, 20.0, base="min", max_step=1.6, max_slope=8.0,
         face_road=False),
    Spec("savanna", "giraffe_herd", ("savanna",), WO.sv_herd, 14.0, face_road=False, max_step=2.0,
         companions=_fixed([("acacia_umbrella", 2.0, 3.0, 1.6)])),
    Spec("savanna", "safari_lodge", ("savanna",), WO.sv_lodge, 20.0, max_step=2.4),
    Spec("savanna", "termite_field", ("savanna",), None, 14.0, category="rock", base="min", max_step=3.0,
         face_road=False),
    # Sahel
    Spec("sahel", "minaret_mosque", ("sahel",), WO.sh_minaret, 16.0, max_step=2.4),
    Spec("sahel", "ksar", ("sahel",), WO.sh_ksar, 22.0, max_step=3.0),
    Spec("sahel", "granary_village", ("sahel",), WO.sh_granaries, 18.0, face_road=False, max_step=2.4,
         companions=_fixed([("acacia_umbrella", 0.0, 0.0, 1.25)])),
    Spec("sahel", "rock_arch", ("sahel",), WO.sh_rock_arch, 14.0, category="rock", base="min", sink=0.8,
         max_step=4.0, max_slope=22.0),
    Spec("sahel", "caravan_well", ("sahel",), WO.sh_well, 16.0, face_road=False, max_step=1.8,
         companions=_fixed([("date_palm", -12.0, -6.0, 1.2), ("date_palm", 9.0, -7.0, 1.1), ("date_palm", 16.0, 2.0, 1.25)])),
    Spec("sahel", "market", ("sahel",), WO.sh_market, 14.0, max_step=1.4, companions=_fixed([("baobab", 17.0, 2.0, 1.1)])),
    Spec("sahel", "date_oasis", ("sahel",), None, 15.0, base="min", max_step=1.6, max_slope=8.0, face_road=False,
         companions=_date_ring),
    # equatorial Africa
    Spec("equatorial", "mission_church", ("equatorial",), WO.eq_mission, 14.0, max_step=2.0),
    Spec("equatorial", "granite_dome", ("equatorial",), WO.eq_granite_dome, 22.0, category="rock", base="min",
         sink=1.0, max_step=6.0, max_slope=24.0),
    Spec("equatorial", "tea_factory", ("equatorial",), WO.eq_tea_factory, 22.0, max_step=2.4),
    Spec("equatorial", "long_house", ("equatorial",), WO.eq_long_house, 14.0, max_step=1.8),
    Spec("equatorial", "coral_fort", ("equatorial",), WO.eq_coral_fort, 21.0, max_step=2.6),
    Spec("equatorial", "railway_station", ("equatorial",), WO.eq_station, 20.0, max_step=1.6),
    Spec("equatorial", "coast_mosque", ("equatorial",), None, 12.0, max_step=1.8),
    # Amazon edge
    Spec("amazon_edge", "maloca", ("amazon_edge",), WO.am_maloca, 12.0, max_step=1.8),
    Spec("amazon_edge", "canopy_tower", ("amazon_edge",), WO.am_canopy_tower, 9.0, max_step=2.4,
         companions=_fixed([("jungle_tree", 15.5, 0.0, 1.3)])),
    Spec("amazon_edge", "river_church", ("amazon_edge",), WO.am_river_church, 11.0, max_step=2.0),
    Spec("amazon_edge", "sawmill", ("amazon_edge",), WO.am_sawmill, 15.0, max_step=1.8),
    Spec("amazon_edge", "rubber_mansion", ("amazon_edge",), WO.am_mansion, 13.0, max_step=1.8,
         companions=_fixed([("coconut", -14.0, -9.0, 1.1), ("coconut", 14.0, -8.0, 1.2)])),
    # Andes
    Spec("andes", "adobe_chapel", ("andes",), WO.an_chapel, 16.0, max_step=2.4),
    Spec("andes", "terraces", ("andes",), WO.an_terraces, 28.0, base="min", sink=0.3, max_step=12.0, max_slope=30.0,
         face_road=True),
    Spec("andes", "hacienda", ("andes",), WO.an_hacienda, 18.0, max_step=2.4),
    Spec("andes", "apacheta", ("andes",), WO.an_apacheta, 10.0, max_step=2.4, max_slope=20.0),
    Spec("andes", "chullpa_towers", ("andes",), WO.an_chullpas, 11.0, max_step=2.4, max_slope=20.0),
    Spec("andes", "rope_bridge", ("andes",), WO.an_rope_bridge, 26.0, base="min", max_step=10.0, max_slope=30.0),
    Spec("andes", "llama_corral", ("andes",), WO.an_corral, 16.0, face_road=False, max_step=2.0),
    # Atacama
    Spec("atacama", "adobe_church", ("atacama",), WO.at_church, 18.0, max_step=2.4),
    Spec("atacama", "salt_hotel", ("atacama",), WO.at_salt_hotel, 22.0, base="min", max_step=1.6, max_slope=8.0),
    Spec("atacama", "geyser_field", ("atacama",), WO.at_geysers, 22.0, base="min", max_step=2.4, max_slope=12.0,
         face_road=False),
    Spec("atacama", "cardon_field", ("atacama",), WO.at_cardones, 18.0, base="centre", max_step=6.0, max_slope=24.0,
         face_road=False),
    Spec("atacama", "observatory", ("atacama",), WO.at_observatory, 20.0, max_step=2.4),
    Spec("atacama", "saltpeter_works", ("atacama",), WO.at_saltpeter, 22.0, max_step=3.0),
    # Patagonia
    Spec("patagonia", "estancia", ("patagonia",), WO.pa_estancia, 20.0, max_step=2.4),
    Spec("patagonia", "shearing_shed", ("patagonia",), WO.pa_shearing_shed, 22.0, max_step=2.4),
    Spec("patagonia", "shingle_church", ("patagonia",), WO.pa_shingle_church, 15.0, max_step=2.0),
    Spec("patagonia", "lighthouse", ("patagonia",), WO.pa_lighthouse, 6.0, max_step=1.8),
    Spec("patagonia", "granite_spires", ("patagonia",), WO.pa_spires, 24.0, category="rock", base="min", sink=2.0,
         max_step=10.0, max_slope=30.0, d_min=25.0),
    Spec("patagonia", "guanaco_herd", ("patagonia",), WO.pa_guanacos, 22.0, face_road=False, max_step=3.0),
    # USA (prairie, southwest, appalachia)
    Spec("usa", "grain_elevator", ("usa_prairie",), WO.us_elevator, 24.0, max_step=2.4),
    Spec("usa", "red_barn_farm", ("usa_prairie", "usa_appalachia"), WO.us_red_barn, 18.0, max_step=2.4),
    Spec("usa", "wind_farm", ("usa_prairie",), WO.us_wind_farm, 44.0, max_step=8.0, max_slope=18.0),
    Spec("usa", "motel", ("usa_prairie", "usa_southwest"), WO.us_motel, 20.0, max_step=1.8),
    Spec("usa", "round_barn", ("usa_prairie", "usa_appalachia"), WO.us_round_barn, 15.0, max_step=2.0),
    Spec("usa", "ghost_town", ("usa_southwest",), WO.us_ghost_town, 24.0, max_step=2.2),
    Spec("usa", "rock_arch", ("usa_southwest",), WO.us_rock_arch, 16.0, category="rock", base="min", sink=0.8,
         max_step=4.0, max_slope=22.0),
    Spec("usa", "saguaro_field", ("usa_southwest",), WO.us_saguaros, 18.0, base="centre", max_step=6.0,
         max_slope=24.0, face_road=False),
    Spec("usa", "adobe_mission", ("usa_southwest",), WO.us_mission, 18.0, max_step=2.4),
    Spec("usa", "radio_dish", ("usa_southwest",), WO.us_radio_dish, 20.0, max_step=2.4),
    Spec("usa", "covered_bridge", ("usa_appalachia",), WO.us_covered_bridge, 18.0, base="min", max_step=3.0),
    Spec("usa", "grist_mill", ("usa_appalachia",), WO.us_grist_mill, 14.0, max_step=2.4),
    Spec("usa", "fire_lookout", ("usa_appalachia",), WO.us_fire_lookout, 5.0, max_step=2.0),
]


# --- three more builders that need other kits' materials ------------------------------------

def sv_termites(seed, M, L):
    """Field of giant cathedral termite mounds (6-8 m) among dry grass."""
    from .. import features as FT
    from ..geom import Mesh
    r = np.random.default_rng(seed)
    m = Mesh()
    for k in range(9):
        a = r.uniform(0, 2 * math.pi)
        d = math.sqrt(r.uniform(0.0, 1.0)) * 12
        g = FT.termite_mound(seed + k, M["termite"], kind="cathedral", height=r.uniform(4.5, 8.0) if k < 5 else None)
        K.put(m, g, math.cos(a) * d, -0.3, math.sin(a) * d, r.uniform(0, 2 * math.pi), r.uniform(1.0, 1.3))
    return m


def sh_oasis(seed, M, L):
    """Oasis: a pool among date palms (the companions), a mud house with a palm-frond shade."""
    from .. import shells as S
    from ..geom import Mesh
    r = np.random.default_rng(seed)
    m = Mesh()
    K.pond(m, 9, 6, L["water"], rim_mat=L["mud"], y=0.08, seed=seed)
    g = Mesh()
    S.house(g, 6.0, 5.0, 1, 3.0, M["adobe"], "flat", None, win_mat=M.get("window_small", L["window"]),
            door_mat=L["door"], windows_back=False)
    for x in (-2.5, 2.5):
        K.beam(g, (x, 0, -4.5), (x, 2.6, -4.5), 0.08, None, (0.4, 0.32, 0.22, 1))
    g.quad((-3.2, 2.6, -5.0), (3.2, 2.6, -5.0), (3.2, 2.9, -2.5), (-3.2, 2.9, -2.5), L["thatch"], normal=(0, 1, 0),
           double=True)
    K.put(m, g, 0.0, 0.0, 15.0, math.pi)
    for k in range(3):
        K.animal(m, "camel", r.uniform(-12, 12), -9.5 + r.uniform(-1, 1), yaw=r.uniform(0, 2 * math.pi),
                 col=(0.72, 0.58, 0.4, 1))
    return m


def eq_coast_mosque(seed, M, L):
    """Coast mosque: a whitewashed prayer hall with a flat roof and a crenellated parapet, a
    slender round minaret with a balcony and a small dome."""
    from .. import shells as S
    from ..geom import Mesh
    r = np.random.default_rng(seed)
    m = Mesh()
    W, D, H = r.uniform(14, 17), r.uniform(12, 14), 5.0
    S.walls(m, S.rect(W, D), 0, H, L["whitewash"], tile=(3, 3))
    m.cap(S.rect(W, D), H, L["whitewash"], tile=(3, 3))
    K.merlons(m, S.rect(W - 0.3, D - 0.3), H, 0.8, 0.6, 0.6, 0.3, L["whitewash"], kind="fork")
    S.arch_wall(m, (-W / 2 + 1, 0, -D / 2 - 0.02), (1, 0, 0), (0, 0, -1), W - 2, 3.6, 2.4, 5, 0.6, L["whitewash"],
                depth=0.8, pointed=True)
    x, z = W / 2 - 1.6, -D / 2 - 1.8
    Hm = r.uniform(17, 20)
    m.lathe([(1.5, -1.6), (1.15, Hm)], 12, L["whitewash"], centre=(x, 0, z), u_tiles=3)
    m.lathe([(1.15, Hm), (1.9, Hm + 0.3), (1.9, Hm + 0.6), (1.0, Hm + 0.7)], 12, L["whitewash"], centre=(x, 0, z))
    m.lathe([(0.9, Hm + 0.7), (0.9, Hm + 3.0)], 10, L["whitewash"], centre=(x, 0, z))
    tip = S.dome(m, (x, Hm + 3.0, z), 1.0, "bulb", L["whitewash"], segments=10)
    S.finial(m, (x, tip - 0.05, z), 0.9, None, colour=(0.85, 0.75, 0.4), kind="ball")
    for k in range(4):
        a = 2 * math.pi * k / 4
        out = np.array([math.cos(a), 0, math.sin(a)])
        right = np.array([-math.sin(a), 0, math.cos(a)])
        S.window(m, np.array([x, Hm - 4.0, z]) + out * 1.2, right, out, 0.5, 1.2, L["window_arch"])
    return m


for _s in CATALOGUE:
    if _s.key == "termite_field":
        _s.build = sv_termites
    elif _s.key == "date_oasis":
        _s.build = sh_oasis
    elif _s.key == "coast_mosque":
        _s.build = eq_coast_mosque


# =============================================================================================
# Installation into the kits

def kit_materials(kit):
    """The kit's own material dict (winter variants for the Russian winter kit)."""
    name = type(kit).__name__
    if name == "Russia":
        from . import russia
        return russia.materials(kit.region == "russia_winter")
    if name == "India":
        from . import india
        return india.materials()
    if name == "Italy":
        from . import italy
        return italy.materials()
    if name == "Savanna":
        from . import savanna
        return savanna.materials()
    from . import more
    return more.M_()


_L = None


def shared():
    global _L
    if _L is None:
        _L = K.L_()
    return _L


def specs_for(region):
    return [s for s in CATALOGUE if region in s.regions]


def _element(spec, kit, M, L, trees):
    sfx = "_w" if kit.region == "russia_winter" else ""

    def build(v, spec=spec):
        return spec.build(v * 7 + 3, M, L).proto(spec.key)
    el = Element("lm_" + spec.key + sfx, build, spec.variants, category=spec.category, radius=spec.radius,
                 max_slope=spec.max_slope, max_step=spec.max_step, face_road=spec.face_road, yaw_jitter=0.2,
                 scale=(spec.scale, spec.scale), landmark=True, tag=spec.tag, mirror=False, base=spec.base,
                 sink=spec.sink,
                 d_min=spec.d_min)
    if spec.companions is not None:
        def comps(v, rng, spec=spec):
            out = []
            for sp, dx, dz, s in spec.companions(v, rng):
                if kit.region == "russia_winter" and sp == "birch":
                    sp = "birch_bare"
                if sp not in trees:
                    trees[sp] = C.tree(sp, variants=2, seed0=31)
                out.append((trees[sp], dx, dz, s))
            return out
        el.companions = comps
    return el


def install():
    """Adds the catalogue's elements to every kit class (wrapping build_elements)."""
    from . import _KITS
    done = set()
    for cls in set(_KITS.values()):
        if cls in done or getattr(cls, "_lm_installed", False):
            continue
        done.add(cls)
        orig = cls.build_elements

        def build_elements(self, orig=orig):
            E = orig(self)
            specs = specs_for(self.region)
            if specs:
                M = kit_materials(self)
                L = shared()
                trees = {}
                for s in specs:
                    E["lm_" + s.key] = _element(s, self, M, L, trees)
            return E
        cls.build_elements = build_elements
        cls._lm_installed = True
