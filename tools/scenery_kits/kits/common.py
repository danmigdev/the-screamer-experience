"""Element factories shared by the kits (trees, grass, rocks, distant hills, fences, poles)."""

import math

import numpy as np

from .. import features as FT
from .. import lib
from .. import plants as PLT
from .. import painter as P
from .. import shells as S
from ..geom import Mesh
from ..placement import Element


def tree(species, variants=3, radius=None, landmark=False, scale=(0.85, 1.15), tag=None, d_min=4.0, tints=None,
         seed0=1):
    """Tree element: near / mid grown by trees.py, far = the species' impostor."""
    def build(v):
        g = PLT.grow(species, seed0 + v)
        far = PLT.impostor_proto(species, [PLT.grow(species, seed0)["near"]])
        return {"near": g["near"], "mid": g["mid"], "far": far}
    sp = PLT.SPECIES[species]
    hmax = sp.get("H", (10, 10))[1]
    if radius is None:
        radius = max(1.0, hmax * sp.get("R", 0.25) * 0.55)
    return Element(species, build, variants, category="tree", radius=radius, max_slope=32.0, scale=scale, lateral=0.8,
                   landmark=landmark, tag=tag, d_min=d_min, tints=tints or [(1, 1, 1), (0.92, 0.95, 0.88), (1.04, 1.0, 0.92)],
                   mirror=True, base="centre", sink=0.15)


def tufts(style, variants=3, height=(0.9, 1.4), width=(1.2, 1.9), radius=0.6, tints=None, cards=2, name=None):
    def build(v):
        r = np.random.default_rng(v + 11)
        near = PLT.tuft_proto(style, r.uniform(*height), r.uniform(*width), cards=cards, seed=v)
        mid = PLT.tuft_proto(style, r.uniform(*height) * 1.1, r.uniform(*width) * 1.4, cards=1, seed=v)
        return {"near": near, "mid": mid, "far": mid}
    return Element(name or ("grass_" + style), build, variants, category="grass", radius=radius, max_slope=40.0, lateral=0.5,
                   scale=(0.75, 1.25), tints=tints or [(1, 1, 1), (0.9, 0.88, 0.82), (1.05, 1.0, 0.9)], d_min=1.2,
                   base="centre", sink=0.05)


def boulders(mat, variants=4, size=(0.6, 1.6), name="boulder", tints=None):
    def build(v):
        r = np.random.default_rng(v + 5)
        m = Mesh()
        s = r.uniform(*size)
        FT.boulder(m, (0, s * 0.3, 0), (s * r.uniform(0.9, 1.4), s * 0.7, s), mat, seed=v + 40, sub=1)
        return m.proto(name)
    return Element(name, build, variants, category="rock", radius=1.0, max_slope=40, scale=(0.7, 1.4), sink=0.1,
                   tints=tints, base="centre", d_min=2.5)


def kopjes(mat, variants=5, scale=(0.8, 1.3), landmark=False, name="kopje", tag=None):
    def build(v):
        return FT.kopje(v * 13 + 3, mat, scale=1.0 + 0.15 * (v % 3)).proto(name)
    return Element(name, build, variants, category="rock", radius=8.0, max_slope=30, scale=scale, sink=0.6,
                   landmark=landmark, tag=tag or name, base="min", d_min=8.0)


def far_hills(mat, kind="table", variants=3, w=(140, 260), h=(30, 70), name=None, top_mat=None, tints=None):
    def build(v):
        r = np.random.default_rng(v * 7 + 1)
        return FT.hill(v * 7 + 1, mat, r.uniform(*w), r.uniform(*h), kind, top_mat=top_mat).proto(name or kind)
    return Element(name or ("hill_" + kind), build, variants, category="far", radius=max(w) * 0.55, max_slope=60,
                   scale=(0.8, 1.2), base="min", sink=2.0, d_min=60.0, classes=(1, 2, 3, 4), tints=tints)


def mesas(cliff, talus, variants=4, name="mesa", butte=False, w=(60, 160), h=(25, 60), landmark=False):
    def build(v):
        r = np.random.default_rng(v * 11 + 2)
        return FT.mesa(v * 11 + 2, cliff, talus, talus, r.uniform(*w), r.uniform(*h), butte=butte).proto(name)
    return Element(name, build, variants, category="far", radius=max(w) * 0.6, max_slope=60, scale=(0.8, 1.2),
                   base="min", sink=1.0, d_min=50.0, landmark=landmark, tag=name, classes=(1, 2, 3, 4))


def fence_segment(kind, mat=None, length=12.0, variants=3, name=None, h=1.3, colour=(0.45, 0.36, 0.26)):
    """Straight fence segment along local x (placed tangent to the road)."""
    def build(v):
        r = np.random.default_rng(v + 3)
        m = Mesh()
        L = length * r.uniform(0.8, 1.2)
        pts = [(-L / 2, 0, 0), (0, 0, r.uniform(-0.3, 0.3)), (L / 2, 0, 0)]
        if kind == "picket":
            S.picket_fence(m, pts, h, mat, spacing=0.16, width=0.09, double=True)
        elif kind == "board":
            S.board_fence(m, pts, h, mat)
        elif kind == "stick":
            S.stick_fence(m, pts, h, colour=colour, rng=r)
        elif kind == "post_wire":
            for k in range(5):
                x = -L / 2 + L * k / 4
                m.box((x, -0.3, 0), (0.12, h + 0.3, 0.12), mat, colour=(0.9, 0.9, 0.9, 1))
            for y in (h * 0.45, h * 0.8):
                m.quad((-L / 2, y, 0), (L / 2, y, 0), (L / 2, y + 0.025, 0), (-L / 2, y + 0.025, 0), None,
                       normal=(0, 0, -1), colour=(0.25, 0.25, 0.25, 1), double=True)
        elif kind == "stone":
            S.walls(m, [(-L / 2, -0.3), (L / 2, -0.3), (L / 2, 0.3), (-L / 2, 0.3)], 0.0, h * 0.75, mat, tile=(2.0, 2.0),
                    plinth=0.4, lo=0.8)
            m.cap([(-L / 2, -0.3), (L / 2, -0.3), (L / 2, 0.3), (-L / 2, 0.3)], h * 0.75, mat, tile=(1.5, 1.5))
        return m.proto(name or kind)
    return Element(name or ("fence_" + kind), build, variants, category="prop", radius=length * 0.5, max_slope=30, lateral=0.5,
                   scale=(1.0, 1.0), d_min=2.5, mirror=False, base="centre", sink=0.0, yaw_jitter=0.0)


def power_pole(name="power_pole", h=8.0, colour=(0.42, 0.34, 0.26), wires=True, span=45.0):
    """One pole with its wire span to the next (placed along the road every `span` m, tangent)."""
    def build(v):
        m = Mesh()
        S.power_line(m, [(0, 0, 0), (span, 0, 0)], pole_h=h, pole_colour=colour, wires=3 if wires else 0, sag=1.0)
        return m.proto(name)
    return Element(name, build, 1, category="prop", radius=1.0, max_slope=40, scale=(1.0, 1.0), d_min=4.0,
                   mirror=False, base="centre", sink=0.0, yaw_jitter=0.0)


def ground_mat(name, **kw):
    return lib.define(name, P.p_ground, size=(128, 128), hd=8, cls=P.DIRT if kw.pop("dirt", True) else P.GRASS,
                      tint=False, **kw)


def hoarding(name, text, second=None, bg="#f0c020", fg="#a0201a", script=None, w=7.0, h=3.2, base=3.0,
             post=(0.35, 0.32, 0.3)):
    """Roadside hoarding on two posts, made-up generic text (the region's script)."""
    def build(v):
        mat = lib.define("sign/%s_%d" % (name, v), P.p_sign, size=(256, 112), cls=P.SIGN, tint=False, text=text,
                         second=second, bg=bg if isinstance(bg, str) else bg[v % len(bg)],
                         fg=fg if isinstance(fg, str) else fg[v % len(fg)], border="#f0f0f0", font_scale=0.42,
                         second_scale=0.22, script=script, weather=0.35)
        m = Mesh()
        for sx in (-1, 1):
            m.box((sx * w * 0.32, -0.5, 0.15), (0.25, base + h + 0.5, 0.25), None, colour=tuple(post) + (1,))
        m.quad((-w / 2, base, 0), (w / 2, base, 0), (w / 2, base + h, 0), (-w / 2, base + h, 0), mat, normal=(0, 0, -1))
        m.quad((w / 2, base, 0.06), (-w / 2, base, 0.06), (-w / 2, base + h, 0.06), (w / 2, base + h, 0.06), None,
               normal=(0, 0, 1), colour=(0.4, 0.4, 0.42, 1))
        return m.proto(name)
    return Element(name, build, 3, category="prop", radius=w * 0.5, max_slope=20, face_road=True, yaw_jitter=0.25, lateral=0.6,
                   mirror=False, d_min=4.0)
