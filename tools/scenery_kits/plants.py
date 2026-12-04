r"""Vegetation of the kits: tree species grown with tools/trees.py (space colonisation, conifer
whorls, palm fronds) from synthetic "sprite" measurements (height, crown envelope, colours)
instead of an original sprite, converted to kit prototypes with the kits' own leaf and bark
textures; grass tufts (crossed cards); impostors (pre-rendered crossed cards for the far band).

Every species has three levels for the bands of a leg (the dressing is baked into the track
part: the course draws no VEG1 instancing):
    near  trees.py LOD1 (unfolded cards, thick limbs), leaf cards double-sided
    mid   the near crown with half the cards (each 1.35x larger), limbs >= 8 cm
    far   impostor: two crossed double-sided cards with the near tree rendered on them
Grown prototypes are cached on disk (work\agent_scenery\cache) by species, seed and version.
"""

import hashlib
import math
import os
import pickle
import random

import numpy as np

import trees
import veg_textures as vtex

from . import lib
from . import painter as P
from .geom import Mesh, Proto, SHADE, PAT_TEX, PAT_ALPHA

VERSION = 8
CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "work",
                         "agent_scenery", "cache")


# =============================================================================================
# Materials (leaves and barks painted here; trees.py's neutral layers reused for needles,
# snow clumps and palm fronds)

def _vtex_layer(w, h, seed, layer="needles"):
    img = vtex.layer(layer).astype(np.float32) / 255.0
    return P.p_image(w, h, seed, array=img)


def leaf(name, **kw):
    kw.setdefault("count", 70)
    return lib.define("veg/leaf_" + name, P.p_leaves, size=(128, 128), alpha=True, cls=P.FOLIAGE, tint=True, **kw)


def bark(name, **kw):
    return lib.define("veg/bark_" + name, P.p_bark, size=(64, 128), cls=P.WOOD, tint=True, **kw)


def vlayer(name):
    return lib.define("veg/" + name, _vtex_layer, size=(128, 128), alpha=name not in vtex.OPAQUE, cls=P.FOLIAGE,
                      tint=True, layer=name)


LEAVES = {}
BARKS = {}


def _materials():
    if LEAVES:
        return
    L, B = LEAVES, BARKS
    L["acacia"] = leaf("acacia", shape="tiny", count=46, leaf_size=0.3, light="#a8b060", dark="#56602e", flat=0.7, spread=1.2)
    L["olive"] = leaf("olive", shape="narrow", count=150, leaf_size=0.22, light="#b6bea0", dark="#56644a", mid="#8a9478")
    L["birch"] = leaf("birch", shape="birch", count=140, leaf_size=0.13, light="#b8d070", dark="#5a8a38")
    L["birch_autumn"] = leaf("birch_autumn", shape="birch", count=140, leaf_size=0.13, light="#f0d050", dark="#b08a28")
    L["broad"] = leaf("broad", shape="oval", count=95, leaf_size=0.2, light="#8ab050", dark="#3a5a28")
    L["broad_dark"] = leaf("broad_dark", shape="oval", count=95, leaf_size=0.2, light="#6a8a40", dark="#2a4220")
    L["autumn_red"] = leaf("autumn_red", shape="palmate", count=80, leaf_size=0.2, light="#e85a2a", dark="#8a2a18")
    L["autumn_orange"] = leaf("autumn_orange", shape="palmate", count=80, leaf_size=0.2, light="#f0a030", dark="#a85a1a")
    L["autumn_yellow"] = leaf("autumn_yellow", shape="oval", count=90, leaf_size=0.19, light="#f0d860", dark="#a89030")
    L["lemon"] = leaf("lemon", shape="oval", count=90, leaf_size=0.17, light="#5a8a38", dark="#22401a", fruit="#f2d42a")
    L["orange_tree"] = leaf("orange_tree", shape="oval", count=90, leaf_size=0.17, light="#5a8a38", dark="#22401a",
                            fruit="#f08a1a")
    L["banyan"] = leaf("banyan", shape="large", count=40, leaf_size=0.26, light="#6a9a3a", dark="#2a4a1c")
    L["neem"] = leaf("neem", shape="tiny", count=60, leaf_size=0.32, light="#7aa848", dark="#3a6024", spread=1.0)
    L["eucalyptus"] = leaf("eucalyptus", shape="lanceolate", count=90, leaf_size=0.24, light="#a8b898", dark="#5a6a58")
    L["lenga"] = leaf("lenga", shape="oval", count=110, leaf_size=0.13, light="#7a9a40", dark="#3a5a22")
    L["bamboo"] = leaf("bamboo", shape="lanceolate", count=70, leaf_size=0.3, light="#a0c060", dark="#4a7a2a",
                       spread=1.4)
    L["tea"] = leaf("tea", shape="oval", count=130, leaf_size=0.11, light="#6aa040", dark="#2a5020")
    L["jungle"] = leaf("jungle", shape="large", count=45, leaf_size=0.28, light="#5a9a30", dark="#1e4018")
    L["oleander"] = leaf("oleander", shape="narrow", count=110, leaf_size=0.2, light="#6a8a48", dark="#2a4a24",
                         fruit="#f07aa0", fruit_size=0.03)
    L["scrub"] = leaf("scrub", shape="tiny", count=60, leaf_size=0.22, light="#8a9050", dark="#4a5030")
    L["cottonwood"] = leaf("cottonwood", shape="birch", count=120, leaf_size=0.15, light="#a8c060", dark="#4a7030")
    L["needles"] = vlayer("needles")
    L["snow"] = vlayer("snow")
    L["frond"] = vlayer("frond")
    B["acacia"] = bark("acacia", style="furrowed", colour="#4a3e34", second="#2a221c")
    B["baobab"] = bark("baobab", style="smooth", colour="#9a8c7e", second="#6a5c50")
    B["birch"] = bark("birch", style="birch", colour="#ecebe4", second="#3a3430")
    B["pine"] = bark("pine", style="plates", colour="#8a5a3a", second="#3a2a1e")
    B["olive"] = bark("olive", style="twisted", colour="#7a7468", second="#4a443a")
    B["broad"] = bark("broad", style="furrowed", colour="#5a4c40", second="#2e2620")
    B["eucalyptus"] = bark("eucalyptus", style="smooth", colour="#c8c0b0", second="#8a7a68")
    B["palm"] = bark("palm", style="rings", colour="#8a7660", second="#4a3c30")
    B["bamboo"] = bark("bamboo", style="bamboo", colour="#9ab050", second="#5a6a30")
    B["spruce"] = bark("spruce", style="furrowed", colour="#5a4a3e", second="#2a2018")


# =============================================================================================
# Synthetic sprite

class FakeSprite:
    """What trees.py reads from a measured sprite, synthesised: a straight (optionally leaning)
    trunk on the axis, a crown envelope radius(y), colours."""

    def __init__(self, H, crown0, radius_fn, foliage, bark_rgb, trunk_r, lean=(0.0, 0.0)):
        self.h = np.array([1.0, 0.0, 0.0])
        self.nrm = np.cross(self.h, [0.0, 1.0, 0.0])
        self.y_ground, self.y_top, self.height = 0.0, H, H
        self.axis_s = 0.0
        self.y_crown0 = crown0
        self.has_trunk = True
        self._r = radius_fn
        n = 16
        self.trunk = [(H * 0.5 * k / n * crown0 / (H * 0.5) if H > 0 else 0, lean[0] * (k / n) ** 2, trunk_r)
                      for k in range(n + 1)]
        self.trunk = [(crown0 * k / n, lean[0] * (k / n) ** 1.6, trunk_r) for k in range(n + 1)]
        self.trunk_radius = trunk_r
        ys = np.linspace(crown0, H, 40)
        self.max_radius = float(max(radius_fn(y)[0] for y in ys))
        f = np.asarray(foliage, float)
        self.foliage, self.foliage_dark, self.foliage_light = f, f * 0.75, np.clip(f * 1.2, 0, 1)
        self.green, self.green_light = f, np.clip(f * 1.15, 0, 1)
        self.bark = np.asarray(bark_rgb, float)

    def to3d(self, s, y, depth=0.0):
        return self.h * s + np.array([0.0, y, 0.0]) + self.nrm * depth

    def radius_at(self, y):
        return self._r(y)

    def colour_at(self, p):
        return self.foliage


def _profile(kind, H, c0, R, offset=0.0):
    span = max(H - c0, 1e-3)

    def fn(y):
        t = (y - c0) / span
        if t < 0 or t > 1:
            return 0.0, 0.0
        if kind == "umbrella":
            r = R * min(1.0, (t / 0.35) ** 0.5) * (1 - t ** 4) ** 0.5
        elif kind == "dome":
            r = R * (1 - (t * 0.95) ** 2.2) ** 0.55 * min(1.0, (t + 0.08) / 0.25) ** 0.4
        elif kind == "oval":
            r = R * math.sin(math.pi * min(t ** 0.85, 1.0)) ** 0.75
        elif kind == "cone":
            r = R * (1 - t) ** 0.9
        elif kind == "spread":
            r = R * min(1.0, (t / 0.3) ** 0.5) * (1 - t ** 2.5) ** 0.6
        else:  # round
            r = R * math.sin(math.pi * t) ** 0.6
        return r, offset * t
    return fn


# =============================================================================================
# Species

SPECIES = {
    # name: kind, height range, crown base (fraction of H), crown radius (fraction of H), profile,
    #       leaf, bark, extra
    "acacia_umbrella": dict(cards=170, kind="broad", H=(6.5, 10.0), c0=0.6, R=0.62, prof="umbrella", leaf="acacia", bark="acacia",
                            trunk=0.022, detail=0.22, lean=0.12),
    "acacia_bare": dict(cards=0, kind="broad", H=(5.5, 8.5), c0=0.6, R=0.6, prof="umbrella", leaf="acacia",
                        bark="acacia", trunk=0.022, detail=0.24, lean=0.15),
    "acacia_scrub": dict(cards=60, kind="bush", H=(2.0, 3.6), c0=0.08, R=0.55, prof="round", leaf="scrub", bark="acacia",
                         detail=0.18),
    "baobab": dict(cards=40, kind="baobab", H=(11.0, 16.0), c0=0.5, R=0.42, prof="spread", leaf="neem", bark="baobab",
                   trunk=0.17, detail=0.14),
    "birch": dict(cards=120, kind="broad", H=(13.0, 19.0), c0=0.35, R=0.2, prof="oval", leaf="birch", bark="birch", trunk=0.012,
                  detail=0.22),
    "birch_autumn": dict(cards=120, kind="broad", H=(13.0, 18.0), c0=0.35, R=0.2, prof="oval", leaf="birch_autumn", bark="birch",
                         trunk=0.012, detail=0.22),
    "birch_bare": dict(cards=0, kind="broad", H=(12.0, 17.0), c0=0.32, R=0.2, prof="oval", leaf="birch", bark="birch",
                       trunk=0.012, detail=0.24),
    "spruce": dict(kind="conifer", H=(14.0, 24.0), R=0.2, leaf="needles", bark="spruce", colour="#2e4a2a", detail=0.55),
    "spruce_snow": dict(kind="conifer", H=(12.0, 22.0), R=0.2, leaf="needles", bark="spruce", colour="#2e4a2a",
                        detail=0.55, snowy=True),
    "scots_pine": dict(kind="pinetop", H=(16.0, 24.0), c0=0.62, R=0.2, prof="round", leaf="needles", bark="pine",
                       colour="#3a5a30", trunk=0.016, detail=0.3),
    "umbrella_pine": dict(cards=200, kind="broad", H=(11.0, 17.0), c0=0.74, R=0.5, prof="umbrella", leaf="needles", bark="pine",
                          colour="#3e5a2e", trunk=0.022, detail=0.26, lean=0.18),
    "cypress": dict(kind="cypress", H=(10.0, 17.0), R=0.09, leaf="needles", bark="broad", colour="#2c4226",
                    detail=0.7),
    "olive": dict(cards=90, kind="broad", H=(4.0, 6.5), c0=0.32, R=0.5, prof="round", leaf="olive", bark="olive", trunk=0.05,
                  detail=0.22, lean=0.2),
    "lemon": dict(cards=70, kind="broad", H=(3.0, 4.5), c0=0.22, R=0.5, prof="round", leaf="lemon", bark="broad", trunk=0.03,
                  detail=0.22),
    "orange_tree": dict(cards=70, kind="broad", H=(3.0, 4.5), c0=0.22, R=0.5, prof="round", leaf="orange_tree", bark="broad",
                        trunk=0.03, detail=0.22),
    "oleander": dict(cards=70, kind="bush", H=(2.2, 3.4), c0=0.08, R=0.5, prof="round", leaf="oleander", bark="broad",
                     detail=0.2),
    "banyan": dict(cards=260, kind="banyan", H=(13.0, 18.0), c0=0.42, R=0.85, prof="spread", leaf="banyan", bark="broad",
                   trunk=0.06, detail=0.2),
    "neem": dict(cards=150, kind="broad", H=(9.0, 14.0), c0=0.38, R=0.42, prof="round", leaf="neem", bark="broad", trunk=0.025,
                 detail=0.22),
    "coconut": dict(kind="palm", H=(10.0, 17.0), crown=0.38, bark="palm", colour="#5a8030", lean=0.16),
    "date_palm": dict(kind="palm", H=(6.0, 11.0), crown=0.4, bark="palm", colour="#6a7a40", squat=False, lean=0.05),
    "mango": dict(cards=170, kind="broad", H=(8.0, 12.0), c0=0.3, R=0.45, prof="round", leaf="broad_dark", bark="broad",
                  trunk=0.03, detail=0.22),
    "eucalyptus": dict(cards=110, kind="broad", H=(16.0, 26.0), c0=0.45, R=0.26, prof="oval", leaf="eucalyptus",
                       bark="eucalyptus", trunk=0.016, detail=0.2),
    "lenga_bent": dict(cards=100, kind="broad", H=(6.0, 10.0), c0=0.3, R=0.45, prof="umbrella", leaf="lenga", bark="broad",
                       trunk=0.03, detail=0.22, lean=0.55, offset=0.6),
    "jungle_tree": dict(cards=210, kind="broad", H=(20.0, 30.0), c0=0.55, R=0.38, prof="umbrella", leaf="jungle", bark="broad",
                        trunk=0.022, detail=0.2),
    "broad_green": dict(cards=160, kind="broad", H=(12.0, 18.0), c0=0.3, R=0.36, prof="round", leaf="broad", bark="broad",
                        trunk=0.024, detail=0.22),
    "oak_red": dict(cards=160, kind="broad", H=(12.0, 18.0), c0=0.3, R=0.38, prof="round", leaf="autumn_red", bark="broad",
                    trunk=0.024, detail=0.22),
    "maple_orange": dict(cards=150, kind="broad", H=(11.0, 16.0), c0=0.3, R=0.36, prof="round", leaf="autumn_orange",
                         bark="broad", trunk=0.022, detail=0.22),
    "aspen_yellow": dict(cards=120, kind="broad", H=(12.0, 17.0), c0=0.35, R=0.24, prof="oval", leaf="autumn_yellow",
                         bark="birch", trunk=0.014, detail=0.22),
    "cottonwood": dict(cards=160, kind="broad", H=(14.0, 20.0), c0=0.32, R=0.42, prof="round", leaf="cottonwood", bark="broad",
                       trunk=0.03, detail=0.2),
    "juniper": dict(cards=60, kind="bush", H=(2.5, 4.5), c0=0.06, R=0.45, prof="oval", leaf="olive", bark="olive", detail=0.18),
    "tea_bush": dict(cards=30, kind="bush", H=(1.0, 1.3), c0=0.05, R=0.75, prof="round", leaf="tea", bark="broad", detail=0.16),
    "bamboo": dict(kind="bamboo", H=(8.0, 13.0), leaf="bamboo", bark="bamboo"),
    "banana": dict(kind="banana", H=(3.5, 5.0), leaf="jungle", bark="palm"),
}


def _hex(c):
    return P._c(c)


def _species_colour(sp):
    _materials()
    if "colour" in sp:
        return _hex(sp["colour"])
    return lib.get(LEAVES[sp["leaf"]]).mean_colour()


def _grow(name, seed):
    """trees.py meshes [near, (unused)] of one variant, in metres (base at the origin)."""
    _materials()
    sp = SPECIES[name]
    rng = random.Random(seed * 7919 + int(hashlib.md5(name.encode()).hexdigest()[:6], 16) % 1000)
    H = rng.uniform(*sp["H"])
    kind = sp["kind"]
    fol = _species_colour(sp) * rng.uniform(0.92, 1.08)
    bark_rgb = lib.get(BARKS[sp["bark"]]).mean_colour()
    saved = trees.BARK_TILE
    trees.BARK_TILE = max(H * 1.3, 4.0)  # one bark tile around and along the trunk: uv stays in 0..256
    try:
        if kind in ("broad", "bush", "banyan", "baobab"):
            c0 = sp.get("c0", 0.3) * H
            R = sp["R"] * H * rng.uniform(0.88, 1.12)
            lean = sp.get("lean", 0.0) * H * rng.uniform(-1, 1)
            fs = FakeSprite(H, c0, _profile(sp["prof"], H, c0, R, sp.get("offset", 0.0) * R),
                            fol, bark_rgb, max(sp.get("trunk", 0.02) * H, 0.05), (lean, 0.0))
            k = "bush" if kind == "bush" else "tree"
            r2 = random.Random(seed)
            spec = trees.broadleaf_spec(fs, r2, seed, k, detail=sp.get("detail", 0.22))
            if kind == "baobab":
                spec.r_base = sp["trunk"] * H * 0.45
            # near cards = LOD1 cards (every third, 1.65x larger): ask for three times as many
            target = int(sp.get("cards", 140) * rng.uniform(0.9, 1.1))
            spec.n_cards = max(0, target * 3)
            skel = trees.grow_broadleaf(spec, random.Random(seed), np.random.default_rng(seed))
            colour = spec.colour_fn or fs.colour_at
            bark_t = trees._tint(fs.bark, "bark_broad", trees.BARK_GAIN)
            layer_leaf = "leaf_small" if k == "bush" else "leaf_broad"
            wood = trees.broadleaf_mesh(skel, spec, colour, bark_t, 0, random.Random(seed), layer_leaf)
            mesh = _only(wood, trees.F_BARK)
            if target > 0:
                leaves = trees.broadleaf_mesh(skel, spec, colour, bark_t, 1, random.Random(seed), layer_leaf)
                mesh.extend(_only(leaves, trees.F_LEAF))
            extra = None
            if kind == "baobab":
                return _baobab(H, sp["trunk"] * H, c0, rng, fol, target), None, H
            elif kind == "banyan":
                extra = _aerial_roots(mesh, H, c0, R, rng)
            return mesh, extra, H
        if kind in ("conifer", "cypress", "pinetop"):
            R = sp["R"] * H * rng.uniform(0.85, 1.15)
            if kind == "pinetop":
                c0 = sp["c0"] * H
                fs = FakeSprite(H, c0, _profile("round", H, c0, R), fol, bark_rgb, sp.get("trunk", 0.016) * H)
                meshes = trees.build_conifer(fs, seed, radius_fn=lambda y: _profile("round", H, c0, R)(y)[0],
                                             y_c0=c0, colour=fol, detail=sp.get("detail", 0.4))
            else:
                c0 = 0.1 * H if kind == "conifer" else 0.04 * H
                prof = "cone" if kind == "conifer" else "oval"
                fs = FakeSprite(H, c0, _profile(prof, H, c0, R), fol, bark_rgb, max(0.016 * H, 0.08))
                meshes = trees.build_conifer(fs, seed, snowy=sp.get("snowy", False),
                                             radius_fn=lambda y: _profile(prof, H, c0, R)(y)[0], y_c0=c0, colour=fol,
                                             detail=sp.get("detail", 0.5), columnar=(kind == "cypress"))
            return meshes[1], None, H
        if kind == "palm":
            lean = sp.get("lean", 0.1) * rng.uniform(-1, 1)
            fs = FakeSprite(H, 0.78 * H, _profile("round", H, 0.78 * H, sp["crown"] * H), fol, bark_rgb, 0.012 * H)
            fs.trunk = []
            meshes = trees.build_palm(fs, seed, base_s=0.0, height=H, crown_r=sp["crown"] * H * rng.uniform(0.85, 1.1),
                                      colour=fol, squat=sp.get("squat", False))
            return meshes[1], None, H
        if kind == "bamboo":
            return _bamboo(H, rng, fol, bark_rgb), None, H
        if kind == "banana":
            return _banana(H, rng, fol, bark_rgb), None, H
    finally:
        trees.BARK_TILE = saved
    raise ValueError(name)


def _only(tm, flag):
    """Copy of a trees.Mesh with only the triangles whose vertices carry `flag`."""
    out = trees.Mesh()
    a = tm.arrays()
    if a is None:
        return out
    sel = (a["F"][a["T"][:, 0]] & flag) != 0
    T = a["T"][sel]
    used = np.unique(T)
    remap = {int(v): k for k, v in enumerate(used)}
    for v in used:
        out.vertex(tuple(a["P"][v]), tuple(a["N"][v]), tuple(a["UV"][v]), tuple(a["C"][v]), int(a["L"][v]),
                   tuple(a["W"][v]), int(a["F"][v]))
    for t in T:
        out.tri(remap[int(t[0])], remap[int(t[1])], remap[int(t[2])])
    return out


def _baobab(H, r, c0, rng, fol, cards):
    """Baobab: a massive, slightly bottle-shaped trunk and a crown of thick stubby branches
    forking twice ('upside-down tree'), a few leaf clusters at the tips (dry season)."""
    m = _baobab_trunk(H, r, c0, rng)
    bl = trees.LAYER["bark_broad"]
    ll = trees.LAYER["leaf_broad"]
    top = np.array([0.0, c0 * 1.02, 0.0])
    tips = []

    def branch(p0, d, L, rad, depth):
        pts = [p0]
        for k in range(1, 4):
            bend = np.array([rng.uniform(-0.1, 0.1), 0.06 * k, rng.uniform(-0.1, 0.1)])
            pts.append(pts[-1] + trees._norm(d + bend) * L / 3)
        trees.tube(m, pts, [rad, rad * 0.85, rad * 0.7, rad * 0.55], 6 if rad > 0.3 else (4 if rad > 0.12 else 3), (0.85, 0.85, 0.85),
                   bl, lambda j: (0, 0, 0, 0), lambda j: 0.85)
        if depth < 2:
            for _ in range(rng.randint(2, 3)):
                nd = trees._norm(d + np.array([rng.uniform(-0.7, 0.7), rng.uniform(0.0, 0.5), rng.uniform(-0.7, 0.7)]))
                branch(pts[-1], nd, L * rng.uniform(0.5, 0.7), rad * 0.5, depth + 1)
        else:
            tips.append(pts[-1])

    nb = rng.randint(6, 9)
    for k in range(nb):
        a = 2 * math.pi * k / nb + rng.uniform(-0.25, 0.25)
        d = trees._norm(np.array([math.cos(a), rng.uniform(0.35, 0.9), math.sin(a)]))
        p0 = top + np.array([math.cos(a), 0, math.sin(a)]) * r * 0.45
        branch(p0, d, H * rng.uniform(0.16, 0.24), r * rng.uniform(0.28, 0.38), 0)
    col = np.clip(fol / np.maximum(vtex.mean_colour("leaf_broad"), 1e-3), 0, 1)
    for k in range(min(cards, len(tips) * 3)):
        p = tips[k % len(tips)] + np.array([rng.uniform(-0.5, 0.5), rng.uniform(-0.2, 0.4), rng.uniform(-0.5, 0.5)])
        out = trees._norm(np.array([rng.uniform(-1, 1), rng.uniform(0.2, 1.0), rng.uniform(-1, 1)]))
        side = trees._norm(np.cross(out, [0, 1, 0]))
        sz = rng.uniform(1.0, 1.6)
        trees.card(m, p - out * 0.3, out, side, sz, sz, col, ll, (0.5, 0.5, 0.5), 1.0, trees.F_LEAF, nrm_vol=out)
    return m


def _baobab_trunk(H, r, c0, rng):
    """Bottle-shaped baobab trunk (lathe), bark material, as a trees.Mesh."""
    m = trees.Mesh()
    lay = trees.LAYER["bark_broad"]
    prof = []
    n = 10
    top = c0 * 1.05
    for k in range(n + 1):
        t = k / n
        rr = r * (1.12 - 0.12 * t + 0.10 * math.sin(math.pi * t * 0.9) - 0.32 * t ** 4)
        prof.append((max(rr, r * 0.25), top * t))
    sides = 16
    col = (1.0, 1.0, 1.0, 1.0)
    rings = []
    for k, (rr, y) in enumerate(prof):
        ring = []
        for s in range(sides + 1):
            a = 2 * math.pi * s / sides
            bump = 1.0 + 0.06 * math.sin(a * 5 + k * 0.7) + 0.04 * math.sin(a * 9)
            p = (rr * bump * math.cos(a), y, rr * bump * math.sin(a))
            nrm = (math.cos(a), 0.15, math.sin(a))
            ln = math.sqrt(sum(c * c for c in nrm))
            ring.append(m.vertex(p, tuple(c / ln for c in nrm), (256.0 * s / sides, 256.0 * (1 - y / max(top, 1e-3))),
                                 (0.85, 0.85, 0.85, 1.0), lay, (0, 0, 0, 0), trees.F_BARK))
        rings.append(ring)
    for k in range(n):
        for s in range(sides):
            m.tri(rings[k][s], rings[k + 1][s], rings[k + 1][s + 1])
            m.tri(rings[k][s], rings[k + 1][s + 1], rings[k][s + 1])
    return m


def _aerial_roots(mesh, H, c0, R, rng):
    """Banyan aerial roots: thin vertical tubes from under the crown to the ground, some thick
    pillar roots."""
    m = trees.Mesh()
    lay = trees.LAYER["bark_broad"]
    for k in range(rng.randint(14, 22)):
        a = rng.uniform(0, 2 * math.pi)
        d = rng.uniform(0.3, 0.85) * R
        x, z = d * math.cos(a), d * math.sin(a)
        top = c0 + rng.uniform(0.0, 0.25) * (H - c0)
        r = rng.uniform(0.03, 0.08) if k > 4 else rng.uniform(0.15, 0.3)
        path = [np.array([x, top, z]), np.array([x + rng.uniform(-0.2, 0.2), top * 0.5, z + rng.uniform(-0.2, 0.2)]),
                np.array([x, -0.2, z])]
        trees.tube(m, path, [r * 0.7, r * 0.85, r * 1.1], 5 if r > 0.1 else 3, (0.9, 0.85, 0.8), lay,
                   lambda j: (0, 0, 0, 0), lambda j: 0.8)
    return m


def _bamboo(H, rng, fol, bark_rgb):
    """A bamboo clump: curved culms (tubes) with leaf cards along the upper two thirds."""
    m = trees.Mesh()
    bl = trees.LAYER["bark_broad"]
    ll = trees.LAYER["leaf_broad"]
    n = rng.randint(9, 15)
    for k in range(n):
        a = rng.uniform(0, 2 * math.pi)
        d = rng.uniform(0.0, 0.9)
        base = np.array([d * math.cos(a), 0.0, d * math.sin(a)])
        h = H * rng.uniform(0.7, 1.0)
        lean = np.array([math.cos(a), 0, math.sin(a)]) * rng.uniform(0.08, 0.25) * h
        path = [base + lean * (t ** 2) + np.array([0, h * t, 0]) for t in np.linspace(0, 1, 6)]
        r = rng.uniform(0.04, 0.07)
        trees.tube(m, path, [r * (1 - 0.4 * t) for t in np.linspace(0, 1, 6)], 4, (1, 1, 1), bl,
                   lambda j: (0, 0, 0, 0), lambda j: 0.9)
        for c in range(int(h * 1.6)):
            t = rng.uniform(0.35, 1.0)
            p = base + lean * t ** 2 + np.array([0, h * t, 0])
            out = np.array([math.cos(rng.uniform(0, 6.3)), rng.uniform(-0.2, 0.4), math.sin(rng.uniform(0, 6.3))])
            out = trees._norm(out)
            side = trees._norm(np.cross(out, [0, 1, 0]))
            sz = rng.uniform(0.7, 1.1)
            col = np.clip(fol * rng.uniform(0.85, 1.1) / np.maximum(vtex.mean_colour("leaf_broad"), 1e-3), 0, 1)
            trees.card(m, p, out, side, sz, sz, col, ll, (t, 0.5, 0.5), 1.0, trees.F_LEAF, nrm_vol=out)
    return m


def _banana(H, rng, fol, bark_rgb):
    """Banana plant: a pseudo-stem and 6-9 long arching leaves (cards along a curve)."""
    m = trees.Mesh()
    bl = trees.LAYER["bark_palm"]
    ll = trees.LAYER["leaf_broad"]
    h = H * 0.55
    trees.tube(m, [np.array([0, 0, 0]), np.array([0, h, 0])], [0.16, 0.11], 6, (1, 1, 1), bl,
               lambda j: (0, 0, 0, 0), lambda j: 0.85)
    for k in range(rng.randint(6, 9)):
        a = 2 * math.pi * k / 7 + rng.uniform(-0.3, 0.3)
        out = np.array([math.cos(a), 0, math.sin(a)])
        L = H * rng.uniform(0.45, 0.6)
        prev = np.array([0, h, 0])
        for s in range(3):
            t = (s + 1) / 3
            p = np.array([0, h, 0]) + out * L * t + np.array([0, L * (0.5 * t - 0.75 * t * t), 0])
            v = trees._norm(p - prev)
            side = trees._norm(np.cross(v, [0, 1, 0]))
            col = np.clip(fol / np.maximum(vtex.mean_colour("leaf_broad"), 1e-3), 0, 1)
            trees.card(m, prev, v, side, L * 0.38, np.linalg.norm(p - prev) * 1.15, col, ll, (t, t, 0.5), 1.0,
                       trees.F_LEAF, nrm_vol=trees._norm(np.array([0, 1, 0]) + out * 0.3))
            prev = p
    return m


# =============================================================================================
# trees.Mesh -> kit prototypes

def _convert(tm, sp, drop=1, enlarge=1.0, min_wood=0.0):
    """trees.Mesh -> geom.Mesh: layers -> the species' materials, leaf cards double-sided,
    vertex colours re-normalised to the kit textures. drop: keep every n-th leaf card
    (enlarged), min_wood: drop bark rings thinner than this (metres)."""
    _materials()
    a = tm.arrays()
    m = Mesh()
    if a is None:
        return m
    leaf_name = LEAVES[sp.get("leaf", "needles")]
    bark_name = BARKS[sp["bark"]]
    frond_name = LEAVES["frond"]
    snow_name = LEAVES["snow"]
    needles_name = LEAVES["needles"]
    layer_mat = {}
    for li, ln in enumerate(vtex.LAYERS):
        if ln in vtex.OPAQUE:
            layer_mat[li] = bark_name
        elif ln == "frond":
            layer_mat[li] = frond_name
        elif ln == "snow":
            layer_mat[li] = snow_name
        elif ln == "needles":
            layer_mat[li] = needles_name if sp.get("leaf") in (None, "needles") else leaf_name
        else:
            layer_mat[li] = leaf_name
    renorm = {}
    for li, ln in enumerate(vtex.LAYERS):
        mine = lib.get(layer_mat[li]).mean_colour()
        renorm[li] = np.clip(vtex.mean_colour(ln) / np.maximum(mine, 1e-3), 0.2, 4.0)
    Pp, N, UV, C, L, F, T = a["P"], a["N"], a["UV"], a["C"], a["L"], a["F"], a["T"]
    # leaf cards are 2-triangle (LOD1) or 4-triangle (folded) groups of consecutive triangles
    # sharing vertices: group triangles by their first vertex's card id = connected vertex run
    leafy = (F[T[:, 0]] & trees.F_LEAF) != 0
    keep = np.ones(len(T), bool)
    if drop > 1:
        card_id = T[:, 0] // 4
        sel = leafy & ((card_id % drop) != 0)
        keep &= ~sel
    if min_wood > 0:
        # remove thin bark: triangles whose edge length is tiny relative to min_wood
        wood = ~leafy
        e = np.linalg.norm(Pp[T[:, 1]] - Pp[T[:, 0]], axis=1)
        keep &= ~(wood & (e < min_wood * 0.9) & (Pp[T[:, 0], 1] > 0.3))
    T = T[keep]
    leafy = leafy[keep]
    used = np.unique(T)
    remap = -np.ones(len(Pp), np.int64)
    remap[used] = np.arange(len(used))
    Pp, N, UV, C, L, F = Pp[used], N[used], UV[used], C[used], L[used], F[used]
    T = remap[T]
    if enlarge != 1.0 and leafy.any():
        # grow the kept leaf cards around their centroids (coverage kept with fewer cards)
        Pp = Pp.copy()
        lt = T[leafy]
        card = lt[:, 0]
        acc = np.zeros((len(Pp), 3))
        cnt = np.zeros(len(Pp))
        owner = -np.ones(len(Pp), np.int64)
        for j in range(3):
            owner[lt[:, j]] = card
        vs = np.nonzero(owner >= 0)[0]
        np.add.at(acc, owner[vs], Pp[vs])
        np.add.at(cnt, owner[vs], 1)
        cen = acc[owner[vs]] / np.maximum(cnt[owner[vs]], 1)[:, None]
        Pp[vs] = cen + (Pp[vs] - cen) * enlarge
    col = C.copy()
    for li in np.unique(L):
        sel = L == li
        col[sel, :3] = np.clip(C[sel, :3] * renorm[int(li)], 0, 1)
    base = len(m.P)
    mids = [m.mat_id(layer_mat[int(li)]) for li in L]
    is_leaf = (F & trees.F_LEAF) != 0
    pat = np.where(is_leaf, PAT_ALPHA, PAT_TEX) | SHADE
    for k in range(len(Pp)):
        m.P.append(tuple(map(float, Pp[k])))
        m.N.append(tuple(map(float, N[k])))
        uv = UV[k]
        if not is_leaf[k]:
            uv = (min(max(float(uv[0]), 0.0), 256.0), min(max(float(uv[1]), 0.0), 256.0))
        m.UV.append((float(uv[0]), float(uv[1])))
        m.C.append(tuple(map(float, col[k])))
        m.M.append(mids[k])
        m.F.append(int(pat[k]))
    for t in T:
        m.T.append((base + int(t[0]), base + int(t[1]), base + int(t[2])))
    # double-sided leaves: a reversed copy with negated normals
    leaf_tris = [t for t, lf in zip(T, leafy) if lf]
    if leaf_tris:
        vids = np.unique(np.array(leaf_tris).ravel())
        dup = {}
        for v in vids:
            dup[int(v)] = len(m.P)
            m.P.append(m.P[base + int(v)])
            n = m.N[base + int(v)]
            m.N.append((-n[0], -n[1], -n[2]))
            m.UV.append(m.UV[base + int(v)])
            m.C.append(m.C[base + int(v)])
            m.M.append(m.M[base + int(v)])
            m.F.append(m.F[base + int(v)])
        for t in leaf_tris:
            m.T.append((dup[int(t[0])], dup[int(t[2])], dup[int(t[1])]))
    return m


def _mesh_key(name, seed):
    return "%s_%d_v%d" % (name, seed, VERSION)


def grow(name, seed):
    """Prototypes {'near', 'mid'} of one variant (cached)."""
    _materials()
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, "tree_" + _mesh_key(name, seed) + ".pkl")
    if os.path.exists(path):
        try:
            with open(path, "rb") as f:
                return pickle.load(f)
        except Exception:
            pass
    sp = SPECIES[name]
    tm, extra, H = _grow(name, seed)
    if extra is not None:
        tm.extend(extra)
    near = _convert(tm, sp).proto(name + "_near", species=name, height=H)
    cards = sp["kind"] not in ("palm", "banana")
    mid = _convert(tm, sp, drop=2 if cards else 1, enlarge=1.35 if cards else 1.0).proto(
        name + "_mid", species=name, height=H)
    out = {"near": near, "mid": mid, "height": H}
    with open(path, "wb") as f:
        pickle.dump(out, f)
    return out


# =============================================================================================
# Impostors

def impostor_material(name, protos, res=(64, 96)):
    """Material of a species' impostor: the near prototypes rendered side by side would mix
    trees; one view of the first variant from the side, lit from the front-left, alpha =
    coverage."""
    key = "veg/imp_" + name
    if key in lib.MATERIALS:
        return key
    from . import raster as R
    pr = protos[0]
    a = {"P": pr.P, "N": pr.N, "UV": pr.UV, "C": pr.C, "M": pr.M, "F": pr.F, "T": pr.T, "mats": pr.mats}
    atlas, placed = R.pack_materials(lib.MATERIALS, pr.mats)
    sc = R.scene_from_arrays(a, lib.MATERIALS, atlas, placed)
    lo, hi = pr.lo.astype(float), pr.hi.astype(float)
    w = max(hi[0] - lo[0], hi[2] - lo[2])
    h = hi[1] - lo[1]
    ss = 4
    W, H = res[0] * ss, res[1] * ss
    mpp = max(w / W, h / H) * 1.02
    centre = np.array([(lo[0] + hi[0]) / 2, lo[1] + H * mpp / 2, (lo[2] + hi[2]) / 2])
    cam = R.Camera(centre + np.array([0, 0, -200.0]), centre, W, H, ortho=mpp)
    img_a = R.render(sc, cam, sun=(0.45, 0.65, -0.6), sky=(0, 0, 0), fog_density=0.0, cull=False)
    img_b = R.render(sc, cam, sun=(0.45, 0.65, -0.6), sky=(255, 255, 255), fog_density=0.0, cull=False)
    cov = 1.0 - (img_b.astype(float) - img_a.astype(float)).mean(-1) / 255.0
    rgba = np.concatenate([img_a.astype(float) / 255.0, np.clip(cov, 0, 1)[..., None]], -1)
    from PIL import Image
    im = Image.fromarray((rgba * 255).astype(np.uint8), "RGBA")
    pre = np.asarray(im).astype(np.float32) / 255.0
    pre[..., :3] *= pre[..., 3:4]
    small = np.asarray(Image.fromarray((pre * 255).astype(np.uint8), "RGBA").resize(res, Image.BOX)).astype(np.float32) / 255.0
    a_ = small[..., 3:4]
    small[..., :3] = np.where(a_ > 1e-3, small[..., :3] / np.maximum(a_, 1e-3), 0)
    hd = np.asarray(Image.fromarray((pre * 255).astype(np.uint8), "RGBA").resize((res[0] * 4, res[1] * 4), Image.BOX)).astype(np.float32) / 255.0
    a2 = hd[..., 3:4]
    hd[..., :3] = np.where(a2 > 1e-3, hd[..., :3] / np.maximum(a2, 1e-3), 0)
    big = hd
    lib.define(key, P.p_image, size=res, alpha=True, cls=P.FOLIAGE, tint=True, array=big)
    lib.get(key).info = {"width": w, "height": h, "mpp": mpp * ss}
    return key


def impostor_proto(name, protos, cards=2):
    mat = impostor_material(name, protos)
    info = lib.get(mat).info
    W, H = lib.get(mat).size
    mpp = info["mpp"]
    width, height = W * mpp, H * mpp
    m = Mesh()
    for k in range(cards):
        a = math.pi * k / cards
        right = np.array([math.cos(a), 0, math.sin(a)])
        m.card((0, 0, 0), (0, 1, 0), right, width, height, mat, colour=(1, 1, 1, 1))
    return m.proto(name + "_far", species=name)


# =============================================================================================
# Grass tufts and ground cover

GRASS = {}


def grass_material(style, **kw):
    key = "veg/grass_" + style
    if key not in lib.MATERIALS:
        params = {
            "dry": dict(style="dry", light="#e2c878", dark="#9a7a40", head_colour="#f2e2b0", blades=70),
            "dry_red": dict(style="dry", light="#d8b070", dark="#8a6038", head_colour="#e8c890", blades=70),
            "feather": dict(style="feather", light="#c8c8a0", dark="#7a8050", head_colour="#f4f2ea", blades=55, heads=0.7),
            "steppe": dict(style="dry", light="#b8b878", dark="#6a7040", head_colour="#d8d0a0", blades=80, heads=0.25),
            "green": dict(style="green", light="#8ab048", dark="#3a6024", heads=0.15, head_colour="#c8c080", blades=80),
            "bunch": dict(style="bunch", light="#d8c890", dark="#9a8858", head_colour="#e8dcb0", blades=90, heads=0.3,
                          width=0.009),
            "reed": dict(style="reed", light="#a8a868", dark="#5a6a38", head_colour="#6a4a30", blades=45, heads=0.5),
            "snowy": dict(style="dry", light="#c8c0a0", dark="#7a7058", head_colour="#f0f0f0", blades=50, heads=0.3),
            "prairie": dict(style="dry", light="#d8c070", dark="#8a8040", head_colour="#e8d8a0", blades=80, heads=0.4),
            "dry_field": dict(style="dry", light="#e0c474", dark="#9a7a40", head_colour="#f0dfaa", blades=190, heads=0.5,
                              spread=0.5, curl=0.2),
            "steppe_field": dict(style="dry", light="#bcbc7c", dark="#6a7040", head_colour="#dcd4a4", blades=190,
                                 heads=0.3, spread=0.5, curl=0.2),
            "feather_field": dict(style="feather", light="#c8c8a0", dark="#7a8050", head_colour="#f4f2ea", blades=120,
                                  heads=0.7, spread=0.5),
            "green_field": dict(style="green", light="#8ab048", dark="#3a6024", heads=0.12, head_colour="#c8c080",
                                blades=190, spread=0.5),
        }[style]
        params.update(kw)
        lib.define(key, P.p_grass, size=(128, 128), alpha=True, cls=P.GRASS, tint=True, **params)
    return key


def tuft_proto(style, height=1.2, width=1.6, cards=2, seed=0):
    mat = grass_material(style)
    m = Mesh()
    rng = np.random.default_rng(seed)
    a0 = rng.uniform(0, math.pi)
    for k in range(cards):
        a = a0 + math.pi * k / cards
        right = np.array([math.cos(a), 0, math.sin(a)])
        m.card((0, -0.05, 0), (0, 1, 0), right, width, height, mat, colour=(0.8, 0.8, 0.8, 1),
               top_colour=(1, 1, 1, 1))
    return m.proto("tuft_" + style, height=height)


def flower_material(colour, name):
    key = "veg/flowers_" + name
    if key not in lib.MATERIALS:
        lib.define(key, P.p_leaves, size=(128, 128), alpha=True, cls=P.FOLIAGE, tint=False, shape="narrow", count=40,
                   leaf_size=0.18, light="#7a9a48", dark="#3a5a28", fruit=colour, fruit_size=0.045, spread=1.4)
    return key
