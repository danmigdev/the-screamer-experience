"""Region kits: registry and the common Kit base (ground palette and retexture, removal rules,
landmarks, the dressing recipe, object sheets)."""

import hashlib
import math
import os

import numpy as np

from .. import lib
from .. import placement as PL
from .. import terrain as terrain_mod
from ..geom import Proto

_KITS = {}


def register(cls):
    for r in cls.regions:
        _KITS[r] = cls
    return cls


def get(region):
    if not _KITS:
        _load()
    if region not in _KITS:
        raise KeyError("unknown region %r (known: %s)" % (region, ", ".join(sorted(_KITS))))
    return _KITS[region](region)


def regions():
    if not _KITS:
        _load()
    return sorted(_KITS)


def _load():
    from . import savanna, russia, india, italy, more  # noqa: F401
    from . import landmarks
    landmarks.install()


PLANT_KINDS = ("tree", "pine", "palm", "bush", "strip", "cactus")


def is_plant(item):
    """Scenery item classified as a plant (vegetation3d / props3d kinds)."""
    return any(k in (item.kind or "").split(",") for k in PLANT_KINDS)


class Kit:
    regions = ()
    # keywords of original scenery that contradicts the region (object names / kinds)
    contradicts_words = ()
    budget_shares = {"grass": 0.2, "tree": 0.34, "building": 0.2, "rock": 0.12, "prop": 0.08, "far": 0.06}

    def __init__(self, region):
        self.region = region
        self._elements = None

    # -- to be provided by the kits --------------------------------------------------------
    def ground(self):
        """{'base': [(material, weight)], 'verge': material, 'verge_width': m, 'rock': material,
        'patch_scale': m}"""
        raise NotImplementedError

    def build_elements(self):
        """{name: placement.Element}"""
        raise NotImplementedError

    def recipe(self, P, leg, grid, opts, spots):
        """Places the elements (P: placement.Placer, spots: viewpoints for landmarks)."""
        raise NotImplementedError

    # -- common ----------------------------------------------------------------------------
    def elements(self):
        if self._elements is None:
            self._elements = self.build_elements()
        return self._elements

    def contradicts(self, item):
        text = (item.name + " " + item.kind).lower()
        return any(w in text for w in self.contradicts_words)

    # host object classes replaced by the region's own (hostscan.py)
    replace_classes = ("building", "hedge", "wall", "plantlike", "sign")

    def dress(self, leg, grid, seed, opts, slots=None):
        from .. import Dressing, terrain, sky
        log = opts.get("log", print)
        rng = np.random.default_rng(int(hashlib.md5(("%s/%d" % (self.region, int(seed))).encode()).hexdigest()[:8], 16))
        budget = int(opts.get("budget", 220000))
        P = PL.Placer(grid, rng, budget=budget, log=log)
        P.cat_budget = {k: int(v * budget) for k, v in self.budget_shares.items()}
        P.density = float(opts.get("density", 1.0))
        P.avoid = set(opts.get("avoid_landmarks", ()))
        ml = opts.get("max_landmarks", 2)
        P.max_landmarks = None if ml is None else int(ml)
        P.allow_repeat = bool(opts.get("allow_repeat_landmarks", False))
        P.prefer = list(opts.get("landmarks", ()))
        P.bands = opts.get("bands", (("near", 0.0, 34.0), ("mid", 34.0, 85.0), ("far", 85.0, 1e9)))
        spots = terrain.viewpoints(grid, count=8, spacing=300.0, rng=rng)
        d = Dressing(self.region, seed)
        P.slots = slots or {"building": [], "line": [], "tree": [], "sign": []}
        # round 2: host buildings / walls replaced in place, landmarks scheduled along the leg,
        # roadside rows and near trees, then the kit's own recipe
        if any(P.slots.values()):
            self.fill_slots(P, leg, grid)
        if opts.get("schedule_landmarks", True):
            self.schedule_landmarks(P, leg, grid, rng)
        self.roadside(P, leg, grid)
        self.recipe(P, leg, grid, opts, spots)
        lines = getattr(leg, "lines", None)
        if lines:
            arr, ndrop = P.drop_near_lines(lines, safe=float(opts.get("line_clearance", 6.5)))
            log("  within car reach of the racing lines: %d placed groups dropped" % ndrop)
        else:
            arr = P.batch.arrays()
        d.geometry = arr
        d.objects = P.objects
        d.landmarks = P.landmarks
        d.budget = P.report()
        replace = bool(opts.get("replace_host_plants", True))
        d.drop_host_plants = replace
        d.removals = [it.id for it in leg.scenery if self.contradicts(it) or (replace and is_plant(it))]
        if not opts.get("no_retexture"):
            d.retexture = self.retexture(leg, grid, rng)
        names = set(arr["mats"])
        if d.retexture[1] is not None:
            names |= set(d.retexture[1])
        d.materials = {n: lib.MATERIALS[n] for n in sorted(names)}
        d.plants = [o for o in P.objects if o["category"] == "tree"]
        if opts.get("repaint_sky", True):
            d.sky = sky.paint(self.region, int(seed))
        d.notes.append("viewpoints: %s" % ", ".join("(%.0f, %.0f) s %.0f score %.0f" % (x, z, s, sc)
                                                    for x, z, sc, s, *_ in spots[:6]))
        return d

    def retexture(self, leg, grid, rng):
        """New ground material per ground triangle (terrain, fill, rock classes): rock where
        steep, the verge material near the road, else a patchy mix of the base materials (low-
        frequency noise, so neighbouring triangles agree and patches are tens of metres)."""
        pal = self.ground()
        g = leg.ground
        if not len(g):
            return (None, None)
        sel = np.isin(g.cls, ["terrain", "fill", "rock"])
        # road-material shoulders and verges beyond the drivable width (all three corners)
        roadc = np.nonzero(g.cls == "road")[0]
        if len(roadc):
            V = g.tris[roadc]
            de = grid.sample(grid.d_edge, V[:, :, 0].ravel(), V[:, :, 2].ravel(), -1.0).reshape(-1, 3)
            shoulder = (de > terrain_mod.VERGE_MARGIN + 0.3).all(1)
            sel = sel.copy()
            sel[roadc[shoulder]] = True
        T = g.tris[sel]
        if not len(T):
            return (None, None)
        cen = T.mean(1)
        s_at = grid.sample(grid.s_at, cen[:, 0], cen[:, 2], -1.0)
        ins = grid.in_section(s_at) | (leg.section is None)
        T, cen, ids, cls = T[ins], cen[ins], g.ids[sel][ins], g.cls[sel][ins]
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        ny = np.abs(n[:, 1]) / np.maximum(np.linalg.norm(n, axis=1), 1e-12)
        slope = np.degrees(np.arccos(np.clip(ny, 0, 1)))
        d = grid.sample(grid.d_edge, cen[:, 0], cen[:, 2], 1e9)
        base = pal["base"]
        mats = [m for m, _ in base]
        w = np.array([w for _, w in base], float)
        cum = np.cumsum(w / w.sum())
        f = PL.value_noise(cen[:, 0], cen[:, 2], pal.get("patch_scale", 45.0), int(rng.integers(0, 1 << 30)))
        # spread the noise to uniform 0..1 (rank) so the weights hold
        f = np.argsort(np.argsort(f)) / max(len(f) - 1, 1)
        k = np.searchsorted(cum, f)
        names = np.array(mats + [pal["verge"], pal["rock"]], dtype=object)
        idx = np.clip(k, 0, len(mats) - 1)
        if "far" in pal:
            # far from the road the coarse fill quads are large: a calmer mix of similar tones
            fm = [m for m, _ in pal["far"]]
            fw = np.array([w for _, w in pal["far"]], float)
            fk = np.clip(np.searchsorted(np.cumsum(fw / fw.sum()), f), 0, len(fm) - 1)
            far_idx = np.array([mats.index(m) if m in mats else len(mats) for m in fm])
            names = np.array(mats + [pal["verge"], pal["rock"]] + [m for m in fm if m not in mats], dtype=object)
            extra = {m: len(mats) + 2 + j for j, m in enumerate([m for m in fm if m not in mats])}
            far_idx = np.array([mats.index(m) if m in mats else extra[m] for m in fm])
            idx = np.where(d > pal.get("far_d", 150.0), far_idx[fk], idx)
        vw = pal.get("verge_width", 5.0)
        idx = np.where(d < vw, len(mats), idx)
        idx = np.where((cls == "rock") | (slope > pal.get("rock_slope", 33.0)), len(mats) + 1, idx)
        return ids, names[idx]

    # -- round 2: host replacement, landmarks in view, roadside -----------------------------
    def slot_buildings(self):
        """[(Element, 'small' / 'large')] used to fill the slots of removed host buildings;
        default: every building element of the kit (landmarks for the large slots)."""
        out = []
        for e in self.elements().values():
            if e.category == "building":
                out.append((e, "large" if e.landmark else "small"))
        return out

    large_as_cluster = False

    def sign_element(self):
        """Element replacing the host's billboards (made-up texts), or None."""
        return None

    def line_element(self, kind):
        """Element repeated along a removed wall / hedge (local x along the line), or None."""
        return None

    def fill_slots(self, P, leg, grid):
        """Region buildings where the host's stood (similar position, footprint and height),
        region walls / fences along removed walls and hedges."""
        bslots, lslots = P.slots["building"], P.slots["line"]
        cands = self.slot_buildings()
        small = [e for e, c in cands if c == "small" and not e.landmark]
        # landmarks are scheduled where the chase camera sees them, never in slots
        large = [e for e, c in cands if c == "large" and not e.landmark]
        rng = P.rng
        placed = 0
        for sl in sorted(bslots, key=lambda q: -q["radius"]):
            big = sl["radius"] > 11.0 or sl["height"] > 14.0
            if big and (self.large_as_cluster or not large) and small:
                # a big host building becomes a group of the region's houses
                n = int(np.clip(sl["radius"] / 5.0, 2, 6))
                placed += P.cluster((sl["x"], sl["z"]), [(e, 1) for e in small], n, sl["radius"] * 0.9, face="road",
                                    min_gap=0.5)
                continue
            pool = large if big else small
            if not pool:
                continue
            el = pool[int(rng.integers(len(pool)))]
            sc = float(np.clip(sl["radius"] / max(el.radius, 1e-3), 0.85, 1.6 if el.landmark else 1.35))
            x, z = sl["x"], sl["z"]
            de = float(grid.sample(grid.d_edge, np.array([x]), np.array([z]), 1e9)[0])
            need = el.d_min + el.radius * sc * 0.8
            if de < need:
                # too close to the drivable road for this element: move it out along the normal
                (dx, dz), _ = grid.road_dir(x, z)
                push = need - de + 0.5
                x, z = x - dx * push, z - dz * push
            ok = grid.free(np.array([x]), np.array([z]), el.radius * sc * 0.6, d_min=el.d_min, max_slope=30,
                           classes=(1, 2, 3, 5), max_step=3.2)[0]
            if not ok:
                continue
            if P.place(el, x, z, scale=sc):
                placed += 1
        lines = 0
        for sl in lslots:
            el = self.line_element(sl["kind"])
            if el is None:
                continue
            a, b = np.asarray(sl["a"]), np.asarray(sl["b"])
            L = float(np.linalg.norm(b - a))
            if L < 2.0:
                continue
            n = max(1, int(round(L / (el.radius * 2.0))))
            d = (b - a) / L
            yaw = math.atan2(d[1], d[0])
            for k in range(n):
                q = a + d * (k + 0.5) * L / n
                de = float(grid.sample(grid.d_edge, np.array([q[0]]), np.array([q[1]]), 1e9)[0])
                if de < 1.5:
                    continue
                if P.place(el, q[0], q[1], yaw=yaw, scale=1.0, reserve=False):
                    lines += 1
        # host plants made of plain faces (box trees, tree walls): the region's trees
        trees = self.near_trees()
        nt = 0
        if trees:
            els = [e for e, _ in trees]
            w = np.array([w for _, w in trees], float)
            w /= w.sum()
            for sl in P.slots["tree"]:
                el = els[int(rng.choice(len(els), p=w))]
                n = 1 if sl["span"] < 12 else 2
                for k in range(n):
                    x = sl["x"] + rng.uniform(-0.3, 0.3) * sl["span"] * (k > 0)
                    z = sl["z"] + rng.uniform(-0.3, 0.3) * sl["span"] * (k > 0)
                    if grid.free(np.array([x]), np.array([z]), 1.2, d_min=el.d_min, max_slope=35)[0]:
                        nt += P.place(el, x, z, scale=float(rng.uniform(1.0, 1.3))) > 0
        ns = 0
        sign = self.sign_element()
        if sign is not None:
            done = []
            for sl in sorted(P.slots["sign"], key=lambda q: -q["span"] * q["height"]):
                if sl["span"] < 4.0 or sl["height"] < 3.0 or len(done) >= 8:
                    continue
                if any(math.hypot(sl["x"] - a, sl["z"] - b) < 150.0 for a, b in done):
                    continue
                done.append((sl["x"], sl["z"]))
                if grid.free(np.array([sl["x"]]), np.array([sl["z"]]), sign.radius * 0.6, d_min=sign.d_min,
                             max_slope=30)[0]:
                    ns += P.place(sign, sl["x"], sl["z"]) > 0
        P.log("  host slots: %d of %d buildings, %d wall / fence pieces on %d lines, %d of %d trees, %d of %d signs" % (
            placed, len(bslots), lines, len(lslots), nt, len(P.slots["tree"]), ns, len(P.slots["sign"])))

    def landmark_elements(self):
        """Every landmark of the kit, one element per tag (catalogue ones included)."""
        out, seen = [], set()
        for e in self.elements().values():
            if e.landmark and e.tag not in seen:
                seen.add(e.tag)
                out.append(e)
        return out

    def landmark_order(self, P, rng):
        """Landmarks this leg may use, the preferred (allotted) tags first in their order,
        then the others in a seeded random order."""
        els = [e for e in self.landmark_elements() if P.allow_repeat or e.tag not in P.avoid]
        by_tag = {e.tag: e for e in els}
        first = [by_tag[t] for t in P.prefer if t in by_tag]
        rest = [e for e in els if e not in first]
        rest = [rest[i] for i in rng.permutation(len(rest))]
        # far features (hill towns, forts, mesas) last: they need big free spots
        rest.sort(key=lambda e: e.category == "far")
        return first + rest

    def schedule_landmarks(self, P, leg, grid, rng, first=300.0, every=650.0):
        """Landmarks in view along the leg: the first within `first` metres, the others in
        equal windows over the rest of the leg (one per `every` metres at most, and no more
        than the leg's quota P.max_landmarks), each at the spot the chase camera sees longest
        from its window. A landmark of a previous leg (P.avoid) is never used again unless
        repeats are allowed."""
        order = self.landmark_order(P, rng)
        if not order:
            P.log("  landmarks: none left for this leg (all %d avoided)" % len(self.landmark_elements()))
            return
        sec = leg.section or (0.0, leg.s[-1])
        Ltot = sec[1] - sec[0]
        n_win = 1 + int(max(0.0, Ltot - first - every * 0.4) // every) + (1 if Ltot > first + every * 0.4 else 0)
        n_win = max(1, n_win)
        quota = P.max_landmarks if P.max_landmarks is not None else n_win
        n = max(1, min(n_win, quota - len(P.landmarks), len(order)))
        windows = [(sec[0], sec[0] + first)]
        if n > 1:
            span = (sec[1] - (sec[0] + first)) / (n - 1)
            for k in range(n - 1):
                windows.append((sec[0] + first + k * span, sec[0] + first + (k + 1) * span))
        used = []
        cache = {}
        tried = set()
        for w in windows:
            excl = None
            if used:
                U = np.array(used)

                def excl(x, z, U=U):
                    d = np.hypot(x[:, None] - U[None, :, 0], z[:, None] - U[None, :, 1])
                    return (d < 120.0).any(1)
            got = None
            tries = 0
            for el in order:
                if got or tries >= 6:
                    break
                if el.tag in P.landmarks or not P.landmark_ok(el):
                    continue
                tries += 1
                if el.category == "far":
                    key = ("far", w, int(el.radius // 10), len(used))
                    if key not in cache:
                        cache[key] = terrain_mod.viewpoints(grid, count=4, spacing=150.0,
                                                            d_range=(max(el.d_min, 40.0) + el.radius * 0.4, 420.0),
                                                            min_size=min(el.radius, 40.0), rng=rng, step=24.0,
                                                            window=w, exclude=excl, max_slope=30.0)
                else:
                    sz = max(el.radius * 2.0 * el.scale[1], 14.0)
                    key = (w, int(sz // 8), len(used))
                    if key not in cache:
                        cache[key] = terrain_mod.viewpoints(grid, count=4, spacing=60.0,
                                                            d_range=(12.0 + el.radius * el.scale[1], 150.0 + el.radius),
                                                            min_size=sz, rng=rng, step=12.0, window=w, exclude=excl,
                                                            max_slope=26.0)
                for sp in cache[key]:
                    if P.place(el, sp[0], sp[1]):
                        got = sp
                        for o in reversed(P.objects):
                            if o["tag"] == el.tag and o["landmark"]:
                                o["view_s"] = float(sp[4]) if len(sp) > 4 else float(w[0])
                                break
                        break
            if got:
                used.append((got[0], got[1]))
        P.log("  landmarks: %d windows, %d placed (%s)" % (len(windows), len(used), ", ".join(P.landmarks)))

    def roadside_spec(self):
        """[(Element, offset range (m beyond the drivable edge), spacing m, probability)]."""
        return []

    def near_trees(self):
        """[(Element, weight)] planted in rows 7-24 m from the road on both sides."""
        return []

    def roadside(self, P, leg, grid):
        rng = P.rng
        n = 0
        for el, (o0, o1), spacing, prob in self.roadside_spec():
            for side in (1, -1):
                off = float(rng.uniform(o0, o1))
                for run in P.along(off, side=side, spacing=spacing * float(rng.uniform(0.8, 1.2)),
                                   radius=el.radius * 0.6, max_slope=el.max_slope, jitter=(o1 - o0) * 0.4, min_run=1):
                    for (px, py, pz) in run:
                        if rng.random() < prob and P.place(el, px, pz):
                            n += 1
        trees = self.near_trees()
        if trees:
            els = [e for e, _ in trees]
            w = np.array([w for _, w in trees], float)
            w /= w.sum()
            for side in (1, -1):
                for off, spacing in ((rng.uniform(7, 11), rng.uniform(22, 32)), (rng.uniform(14, 22), rng.uniform(26, 40))):
                    for run in P.along(float(off), side=side, spacing=float(spacing), radius=1.2, max_slope=30,
                                       jitter=3.0, min_run=1):
                        for (px, py, pz) in run:
                            el = els[int(rng.choice(len(els), p=w))]
                            if rng.random() < 0.8 and P.place(el, px, pz, scale=float(rng.uniform(1.0, 1.3)),
                                                               cat_budget=P.cat_budget.get("tree")):
                                n += 1
        P.log("  roadside: %d objects and trees" % n)

    # -- sheets ----------------------------------------------------------------------------
    def material_names(self):
        names = set()
        for el in self.elements().values():
            for v in range(el.variants):
                for lod in ("near", "mid", "far"):
                    names |= set(el.proto(v, lod).mats)
        pal = self.ground()
        names |= {m for m, _ in pal["base"]} | {pal["verge"], pal["rock"]}
        return sorted(names)

    def object_sheets(self, out, per_sheet=12, variants=None):
        from ..preview import object_sheet
        os.makedirs(out, exist_ok=True)
        items = []
        for name, el in self.elements().items():
            nv = el.variants if variants is None else min(variants, el.variants)
            for v in range(nv):
                pr = el.proto(v, "near")
                if el.tints:
                    # show the placement tint this variant would typically get
                    import copy
                    pr = copy.copy(pr)
                    pr.C = pr.C.copy()
                    t = np.asarray(el.tints[v % len(el.tints)], np.float32)[:3]
                    pr.C[pr.tintable(), :3] *= t
                items.append(("%s v%d" % (name, v), pr))
        paths = []
        ground = self.ground()["base"][0][0]
        for k in range(0, len(items), per_sheet):
            p = os.path.join(out, "%s_objects_%02d.png" % (self.region, k // per_sheet))
            object_sheet(items[k:k + per_sheet], p, "%s: elements (near LOD), sheet %d" % (self.region, k // per_sheet + 1),
                         cols=3, ground=ground)
            paths.append(p)
        return paths

    # -- helpers for recipes ---------------------------------------------------------------
    def cb(self, P, cat):
        return P.cat_budget.get(cat)

    def pick_landmark(self, P, choices, rng):
        """First landmark element whose tag was not used by the previous legs."""
        free = [c for c in choices if c.tag not in P.avoid]
        return free if (free or not P.allow_repeat) else list(choices)
