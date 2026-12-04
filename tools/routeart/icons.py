r"""Node icons: one monument per route node, rendered on the CPU in one illustrated style (3/4
view from above, orthographic, sun and shadows, a dark outline and a soft shadow).

- Kit legs: one of the leg's allotted landmarks (landmarks_allot.json), the kit's own model
  (tools/scenery_kits, original procedural geometry).
- Original-track legs: the leg's most landmark-like structure, found in its own geometry: the
  host scan of tools/scenery_kits/hostscan.py (connected objects with classes), objects grouped
  into structures by their footprints, scored by size, height, detail and distance to the road
  (towers, castles, bridges, pyramids). Rendered from the leg's .scrm atlas: derived from the
  game data, so these icons stay under work\ and are never committed.
"""

import math
import os

import numpy as np
from PIL import Image, ImageFilter

from scenery_kits import raster as R

SUN = (0.55, 0.72, -0.42)
OUTLINE = (44, 32, 24)


# =============================================================================================
# Rendering

def _camera_for(P, d, W, H, fill=0.86):
    """Orthographic camera looking along -d at the points P, framed to fill the image."""
    d = np.asarray(d, float)
    d /= np.linalg.norm(d)
    c = P.mean(0)
    cam = R.Camera(c + d * 10.0, c, W, H)
    rel = P - c
    pr, pu = rel @ cam.r, rel @ cam.u
    depth = rel @ cam.f
    mr, mu = (pr.min() + pr.max()) / 2, (pu.min() + pu.max()) / 2
    ext_r, ext_u = max(pr.max() - pr.min(), 1e-3), max(pu.max() - pu.min(), 1e-3)
    eye = c + cam.r * mr + cam.u * mu - cam.f * (depth.max() - depth.min() + 50.0)
    cam = R.Camera(eye, eye + cam.f, W, H)
    cam.ortho = max(ext_r / (W * fill), ext_u / (H * fill))
    return cam


def render_scene_rgba(scene, d, size=512, ss=2, shadows=True, cull=True, fill=0.86, sun=SUN):
    """RGBA uint8 (size, size, 4) of a raster scene seen along -d (orthographic 3/4 view)."""
    W = H = size * ss
    P = scene["pos"].reshape(-1, 3)
    cam = _camera_for(P, d, W, H, fill)
    sun = np.asarray(sun, float)
    sun /= np.linalg.norm(sun)
    zbuf = np.full(H * W, np.inf)
    cbuf = np.zeros((H * W, 3))
    smap = None
    if shadows:
        lo, hi = P.min(0), P.max(0)
        smap = R._shadow_map(scene, cam, sun, 1536, ((lo + hi) / 2, float(np.linalg.norm(hi - lo)) * 0.75 + 2.0))
    R._raster(scene, cam, zbuf, cbuf, np.zeros(3), 0.0, cull, sun, smap)
    a = np.isfinite(zbuf).reshape(H, W).astype(np.float64)
    c = np.clip(cbuf.reshape(H, W, 3), 0, 255) * a[..., None]
    # box filter down to the target size (premultiplied)
    c = c.reshape(size, ss, size, ss, 3).mean((1, 3))
    a = a.reshape(size, ss, size, ss).mean((1, 3))
    rgb = np.where(a[..., None] > 1e-6, c / np.maximum(a[..., None], 1e-6), 0)
    out = np.concatenate([rgb, a[..., None] * 255], 2)
    return np.clip(out + 0.5, 0, 255).astype(np.uint8), cam


def stylise(rgba, outline=3, shadow=True, sat=1.18, contrast=1.06):
    """Illustrated look: a little more saturation and contrast, a dark outline around the
    silhouette, a soft contact shadow under it. Input / output RGBA uint8 (same size)."""
    img = rgba.astype(np.float64)
    rgb, a = img[..., :3], img[..., 3:] / 255.0
    grey = rgb.mean(2, keepdims=True)
    rgb = grey + (rgb - grey) * sat
    rgb = (rgb - 128.0) * contrast + 128.0 + 4.0
    rgb = np.clip(rgb, 0, 255)
    H, W = a.shape[:2]
    alpha = Image.fromarray((a[..., 0] * 255).astype(np.uint8))
    ol = alpha.filter(ImageFilter.MaxFilter(2 * outline + 1)).filter(ImageFilter.GaussianBlur(0.8))
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if shadow:
        # contact shadow: an ellipse under the lowest opaque rows, and the silhouette offset
        ys = np.nonzero(a[..., 0].max(1) > 0.5)[0]
        xs = np.nonzero(a[..., 0].max(0) > 0.5)[0]
        if len(ys) and len(xs):
            sh = Image.new("L", (W, H), 0)
            from PIL import ImageDraw
            dr = ImageDraw.Draw(sh)
            cx = (xs[0] + xs[-1]) / 2
            hw = (xs[-1] - xs[0]) * 0.52
            y1 = ys[-1]
            dr.ellipse((cx - hw, y1 - hw * 0.16, cx + hw, y1 + hw * 0.12), fill=120)
            off = alpha.transform(alpha.size, Image.AFFINE, (1, 0, -W * 0.025, 0, 1, -H * 0.02))
            sh = Image.fromarray(np.maximum(np.asarray(sh), (np.asarray(off) * 0.32).astype(np.uint8)))
            sh = sh.filter(ImageFilter.GaussianBlur(W * 0.018))
            base.paste((20, 14, 10, 255), (0, 0), sh.point(lambda v: int(v * 0.75)))
    o = Image.new("RGBA", (W, H), OUTLINE + (255,))
    base = Image.alpha_composite(base, Image.merge("RGBA", (*o.split()[:3], ol)))
    top = Image.fromarray(np.concatenate([rgb, a * 255], 2).astype(np.uint8), "RGBA")
    return np.asarray(Image.alpha_composite(base, top))


# =============================================================================================
# Kit landmarks

# Landmarks that read poorly as a single icon (groups of animals, fields, far features) are
# chosen last.
WEAK_WORDS = ("herd", "field", "corral", "farm", "huts", "terraces", "avenue", "garden", "village", "spires",
              "dome", "kopje", "tree", "hole", "wind_farm", "geyser", "cardon", "flats")


def kit_landmark_score(tag, category, proto):
    s = 1.0
    if category == "far":
        s *= 0.25
    if any(w in tag for w in WEAK_WORDS):
        s *= 0.45
    h = float(proto.hi[1] - proto.lo[1])
    w = float(max(proto.hi[0] - proto.lo[0], proto.hi[2] - proto.lo[2]))
    s *= min(1.6, 0.6 + h / 14.0)               # taller reads better
    s *= 1.0 if w < 60 else 0.6                 # wide spreads read small
    s *= 0.8 + 0.2 * min(1.0, proto.tris() / 3000.0)
    return s


def kit_proto(region, tag):
    from scenery_kits import kits
    kit = kits.get(region)
    for el in kit.landmark_elements():
        if el.tag == tag:
            return el, el.proto(0, "near")
    raise KeyError("%s: no landmark %s" % (region, tag))


def pick_kit_landmark(region, tags):
    """(tag, element, proto) of the allotted landmark that makes the best icon."""
    best = None
    for t in tags:
        try:
            el, pr = kit_proto(region, t)
        except KeyError:
            continue
        sc = kit_landmark_score(t, el.category, pr)
        if best is None or sc > best[0]:
            best = (sc, t, el, pr)
    return None if best is None else best[1:]


def render_proto_icon(pr, size=512, view=(-0.62, 0.52, -1.0)):
    from scenery_kits import lib
    a = {"P": pr.P, "N": pr.N, "UV": pr.UV, "C": pr.C, "M": pr.M, "F": pr.F, "T": pr.T, "mats": pr.mats}
    atlas, placed = R.pack_materials(lib.MATERIALS, list(pr.mats))
    sc = R.scene_from_arrays(a, lib.MATERIALS, atlas, placed)
    img, _ = render_scene_rgba(sc, view, size)
    return img


# =============================================================================================
# Original-track legs: host scan

def _scene_from_tris(s, ids):
    """Raster scene of the given track triangles (global triangle ids) of a loaded .scrm."""
    ids = np.asarray(ids, np.int64)
    tri = s.indices.reshape(-1, 3)[ids]
    v = s.vertices
    pos = v["pos"][tri].astype(np.float64)
    nrm = v["normal"][tri].astype(np.float64).mean(1)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    c = v["color"][tri[:, 0]].astype(np.int64)
    col = np.stack([c & 255, (c >> 8) & 255, (c >> 16) & 255], 1).astype(np.float64)
    pat = v["pattern"][tri[:, 0]].astype(np.int64)
    return {"pos": pos, "uv": v["uv"][tri].astype(np.float64), "nrm": nrm, "col": col, "pattern": pat & 0xFF,
            "shade": ((pat >> 14) & 1).astype(bool), "base": v["tex_base"][tri[:, 0]].astype(np.int64),
            "size": v["tex_size"][tri[:, 0]].astype(np.int64),
            "atlas": np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)}


class HostScan:
    """The structures of a leg's own geometry, grouped and scored as icon candidates.

    The scan (Leg.from_scrm, terrain grid, hostscan) is cached per leg (`cache`: a .pkl with
    the candidate objects and their triangles only), so the scoring can be tuned without
    scanning again; the .scrm is read again only to render the icon."""

    VERSION = 2

    def __init__(self, scrm_path, cache=None, log=print):
        import pickle
        self.path = scrm_path
        self.log = log
        self._scrm = None
        data = None
        if cache and os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(scrm_path):
            try:
                data = pickle.load(open(cache, "rb"))
                if data.get("version") != self.VERSION:
                    data = None
            except Exception:
                data = None
        if data is None:
            data = self._scan(scrm_path)
            if cache:
                os.makedirs(os.path.dirname(cache), exist_ok=True)
                pickle.dump(data, open(cache, "wb"), protocol=4)
        self.objects = data["objects"]
        self.ids = data["ids"]          # sorted global triangle ids of the candidates
        self.P, self.area, self.nrm, self.pat = data["P"], data["area"], data["nrm"], data["pat"]
        self.cen = self.P.mean(1)
        self.line = data["line"]
        self.clusters = self._clusters()

    @classmethod
    def _scan(cls, scrm_path):
        from scenery_kits import terrain, hostscan
        leg = terrain.Leg.from_scrm(scrm_path)
        grid = terrain.Grid(leg, res=1.0, log=lambda *a: None)
        # flat-colour triangles carry no texture rectangle (their size word can be anything):
        # hostscan samples every material's texels, so give them the empty one (they are class
        # OTHER there in any case)
        t = dict(leg.track)
        flat = (t["pat"] & 0xFF) == 0
        t["base"] = np.where(flat, 0, t["base"])
        t["size"] = np.where(flat, 0, t["size"])
        big = ((t["size"] & 0xFFFF) > 255) | ((t["size"] >> 16) > 16383)
        t["size"] = np.where(big, 0, t["size"])
        leg.track = t
        r = hostscan.scan(leg, grid, log=lambda *a: None)
        objs = r["objects"] if r else []
        id0 = int(t["ids"][0])
        key = t["base"] * 65536 * 4 + (t["size"] & 0x3FFFFFFF)
        road = np.isin(key, np.array(sorted(leg.road_keys), np.int64))
        pat = t["pat"] & 0xFF
        keep = []
        for o in objs:
            if o["class"] in ("plantlike", "hedge", "prop", "sign", "wall"):
                continue
            k = np.asarray(o["tris"], np.int64) - id0
            k = k[~road[k]]                       # road decks out
            if len(k) < 4:
                continue
            if t["area"][k][pat[k] == 6].sum() > 0.6 * max(t["area"][k].sum(), 1e-6):
                continue     # cut-outs: palms and trees made of cards, fences
            if o["class"] == "structure" and o["height"] < 6.0:
                continue     # guard rails, kerbs, low road furniture
            if o["class"] == "terrain" and o["span"] > 70.0:
                continue     # cliffs, backdrops of hills
            o = {kk: v for kk, v in o.items() if kk != "pts"}
            o["tris"] = k + id0
            keep.append(o)
        ids = np.unique(np.concatenate([o["tris"] for o in keep])) if keep else np.zeros(0, np.int64)
        loc = ids - id0
        P = t["P"][loc]
        n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        nrm = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        return {"version": cls.VERSION, "objects": keep, "ids": ids, "P": P.astype(np.float32),
                "area": t["area"][loc].astype(np.float32), "nrm": nrm.astype(np.float32), "pat": pat[loc],
                "line": leg.centres[0].astype(np.float32)}

    def scrm(self):
        if self._scrm is None:
            from scrm_io import load_scrm
            self._scrm = load_scrm(self.path)
        return self._scrm

    def _local(self, ids):
        return np.searchsorted(self.ids, np.asarray(ids, np.int64))

    def _shape(self, ids):
        """Shape measures of a set of triangles: facing directions of the walls, sloped roof
        share, pyramid test."""
        k = self._local(ids)
        area = self.area[k].astype(np.float64)
        nrm = self.nrm[k].astype(np.float64)
        ny = np.abs(nrm[:, 1])
        tot = max(area.sum(), 1e-6)
        vert = ny < 0.3
        ang = np.arctan2(nrm[:, 2], nrm[:, 0])
        bins = ((ang + math.pi) / (2 * math.pi) * 16).astype(int) % 16
        hist = np.bincount(bins[vert], weights=area[vert], minlength=16)
        n_dirs = int((hist > 0.04 * max(hist.sum(), 1e-6)).sum())
        sloped = (ny > 0.3) & (ny < 0.93)
        slope_share = float(area[sloped].sum() / tot)
        hs = np.bincount(bins[sloped], weights=area[sloped], minlength=16)
        quads = hs.reshape(4, 4).sum(1)
        P = self.P[k].reshape(-1, 3).astype(np.float64)
        lo, hi = P.min(0), P.max(0)
        h = hi[1] - lo[1]
        top = P[P[:, 1] > hi[1] - 0.15 * h]
        top_w = max(np.ptp(top[:, 0]), np.ptp(top[:, 2])) if len(top) else 0.0
        base_w = max(hi[0] - lo[0], hi[2] - lo[2])
        thin = min(hi[0] - lo[0], hi[2] - lo[2])
        pyramid = bool(len(k) <= 120 and h > 12 and slope_share > 0.7 and (quads > 0.08 * hs.sum()).sum() >= 3
                       and top_w < 0.3 * base_w and thin > 0.55 * base_w)
        upright = float(area[ny < 0.08].sum() / tot)     # walls: high; rocks, trees: low
        return {"n_dirs": n_dirs, "slope": slope_share, "pyramid": pyramid, "thin": float(thin),
                "base_w": float(base_w), "h": float(h), "upright": upright}

    def _clusters(self):
        objs = self.objects
        if not objs:
            return []
        # union of objects whose plan boxes touch: buildings grown 8 m (a castle's walls on both
        # sides of its gate), other pairs 3 m; long structures (roads, bridges, walls over
        # 150 m) join nothing; a terrain-class object (roof slabs, cones, rocks) only joins a
        # building whose grown box holds most of it
        lo = np.array([[o["lo"][0], o["lo"][2]] for o in objs])
        hi = np.array([[o["hi"][0], o["hi"][2]] for o in objs])
        long_ = np.array([o["span"] > 150.0 for o in objs])
        terr = np.array([o["class"] == "terrain" for o in objs])
        bld = np.array([o["class"] == "building" for o in objs])
        struct = np.array([o["class"] == "structure" for o in objs])
        parent = list(range(len(objs)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def inside(a, b, g):
            """Share of a's plan box inside b's box grown by g."""
            ix = max(0.0, min(hi[a, 0], hi[b, 0] + g) - max(lo[a, 0], lo[b, 0] - g))
            iz = max(0.0, min(hi[a, 1], hi[b, 1] + g) - max(lo[a, 1], lo[b, 1] - g))
            return ix * iz / max((hi[a, 0] - lo[a, 0]) * (hi[a, 1] - lo[a, 1]), 1e-6)
        G = 8.0
        order = np.argsort(lo[:, 0])
        for a_i, i in enumerate(order):
            if long_[i]:
                continue
            for j in order[a_i + 1:]:
                if lo[j, 0] > hi[i, 0] + G:
                    break
                if long_[j] or (terr[i] and terr[j]) or struct[i] != struct[j]:
                    continue      # road structures (stands, gantries, bridges) stay apart
                g = G if (bld[i] and bld[j]) else 3.0
                if not (lo[j, 0] <= hi[i, 0] + g and lo[j, 1] <= hi[i, 1] + g and hi[j, 1] >= lo[i, 1] - g):
                    continue
                if terr[i] and inside(i, j, 3.0) < 0.6 or terr[j] and inside(j, i, 3.0) < 0.6:
                    continue
                parent[find(i)] = find(j)
        groups = {}
        for i in range(len(objs)):
            groups.setdefault(find(i), []).append(objs[i])
        out = []
        for members in groups.values():
            c = self._stats(members)
            if c is not None:
                out.append(c)
        out.sort(key=lambda c: -c["score"])
        return out

    def _crop(self, ids, radius):
        """Triangles within `radius` (plan) of the highest point."""
        k = self._local(ids)
        cen = self.cen[k]
        top = cen[np.argmax(self.P[k][:, :, 1].max(1))]
        keep = np.hypot(cen[:, 0] - top[0], cen[:, 2] - top[2]) < radius
        return ids[keep]

    def _stats(self, members):
        tris = np.unique(np.concatenate([o["tris"] for o in members]))
        classes = {o["class"] for o in members}
        height = max(o["height"] for o in members)
        P = self.P[self._local(tris)].reshape(-1, 3)
        lo, hi = P.min(0), P.max(0)
        span = float(math.hypot(hi[0] - lo[0], hi[2] - lo[2]))
        bridge = any(o["class"] == "structure" and o["on_road"] > 0.15 and o["span"] > 25
                     for o in members) and height > 15
        if span > 150.0:
            if not bridge:
                return None
            tris = self._crop(tris, max(50.0, 1.3 * height))
            P = self.P[self._local(tris)].reshape(-1, 3)
            lo, hi = P.min(0), P.max(0)
            span = float(math.hypot(hi[0] - lo[0], hi[2] - lo[2]))
        if len(tris) < 6:
            return None
        if classes <= {"structure"} and not bridge:
            return None      # tunnels, gantries, road furniture alone
        sh = self._shape(tris)
        if classes == {"terrain"} and not sh["pyramid"]:
            return None      # rocks alone
        d_edge = min(o["d_edge"] for o in members)
        tall = height > 12.0 and height > 1.6 * max(4.0, sh["thin"])
        round_ = sh["n_dirs"] >= 7
        kinds = []
        if sh["pyramid"]:
            kinds.append("pyramid" if classes != {"terrain"} or len(tris) < 30 else "rock spire")
        if tall:
            kinds.append("round tower" if round_ else "tower")
        if bridge:
            kinds.append("bridge" if classes <= {"structure"} else "bridge and buildings")
        if sh["slope"] > 0.2 and not sh["pyramid"]:
            kinds.append("pitched roofs")
        if "building" in classes and not kinds:
            kinds.append("building")
        n = len(tris)
        share = np.sum([o["share"] * o["area"] for o in members], 0)
        n_cls = int((share / max(share.sum(), 1e-6) > 0.08).sum())
        s = height ** 0.8 * max(span, 4.0) ** 0.4
        s *= 1.0 + min(math.log1p(n), 7.0) / 5.0
        s *= 1.0 + 0.12 * n_cls
        d = max(0.0, d_edge)
        s *= 1.0 if d < 50 else max(0.25, 1.0 - (d - 50) / 260.0)
        elong = span / max(sh["h"], 1.0)
        if elong > 3.0:
            s *= (3.0 / elong) ** 0.8    # long low things read as lines in a medallion
        if span > 110:
            s *= 0.6           # town blocks, long walls
        if classes <= {"structure"}:
            s *= 0.75 if height > 30 else 0.35   # tunnel portals, galleries, stands; tall bridges
        elif "building" in classes:
            s *= 1.25
        if tall:
            s *= 1.3
        if round_ and tall:
            s *= 1.5           # lighthouses, minarets, silos, round keeps
        if sh["pyramid"]:
            s *= 1.6
        s *= 1.0 + 0.6 * min(1.0, sh["slope"] / 0.35)   # pitched roofs, spires, domes
        if sh["n_dirs"] <= 4 and sh["slope"] < 0.08:
            s *= 0.7           # plain boxes: blocks of flats, office towers
        if height < 5.0:
            s *= 0.3
        rock = sh["upright"] < 0.15 and not sh["pyramid"]
        if rock:
            s *= 0.3           # boulders and cliff pieces cut from the hillside
            kinds.append("rock")
        top = max(members, key=lambda o: o["height"])
        if (height > 25.0 and sh["base_w"] < height / 7.0) or (top["height"] > 20.0 and top["span"] < top["height"] / 5.0):
            s *= 0.25          # poles, trunks (their leaves are cut-outs), masts
            kinds.append("pole")
        area_all = sum(o["area"] for o in members)
        # mostly terrain-class faces: rock formations (a castle's roof cones are ~0.4 of its tower)
        terr_share = sum(o["area"] for o in members if o["class"] == "terrain") / max(area_all, 1e-6)
        if terr_share > 0.55 and not sh["pyramid"]:
            s *= 0.25          # rock formations with a few upright faces
            if "rock" not in kinds:
                kinds.append("rocky")
        sig = (int(round(height)), int(round(span)), n)
        return {"tris": tris, "lo": lo, "hi": hi, "height": float(height), "span": span, "d_edge": float(d_edge),
                "n": n, "kinds": kinds, "classes": sorted(classes), "score": float(s), "shape": sh, "sig": sig}

    def view_dir(self, c):
        """3/4 view from the road side: from the nearest road point towards the structure,
        turned by 32 degrees, 30 degrees above the horizon."""
        cen = (c["lo"] + c["hi"]) / 2
        line = self.line
        k = int(np.argmin(np.hypot(line[:, 0] - cen[0], line[:, 2] - cen[2])))
        v = np.array([line[k, 0] - cen[0], 0.0, line[k, 2] - cen[2]], float)
        if np.linalg.norm(v) < 1e-3:
            v = np.array([0.0, 0.0, -1.0])
        v /= np.linalg.norm(v)
        a = math.radians(32)
        v = np.array([v[0] * math.cos(a) - v[2] * math.sin(a), 0.0, v[0] * math.sin(a) + v[2] * math.cos(a)])
        return v * math.cos(math.radians(30)) + np.array([0, math.sin(math.radians(30)), 0])

    def render(self, c, size=512):
        sc = _scene_from_tris(self.scrm(), c["tris"])
        d = self.view_dir(c)
        img, _ = render_scene_rgba(sc, d, size)
        if img[..., 3].mean() < 255 * 0.05:     # single-sided faces seen from behind
            img, _ = render_scene_rgba(sc, d, size, cull=False)
        return img


def describe(c):
    return "%s h %.0f m, %.0f m wide, %d tris, %.0f m from the road, score %.0f" % (
        "/".join(c["kinds"]) or "/".join(c["classes"]), c["height"], c["span"], c["n"], c["d_edge"], c["score"])
