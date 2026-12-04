"""Leg analysis for the dressing: the Leg data model (what the route builder passes in), a height
grid rasterised from the leg's ground triangles, distance to the road edge and position along
the leg per cell, slopes, an occupancy mask of existing scenery, viewpoints for landmarks, and
the reader that builds a Leg from any exported .scrm (racing line = road centre line).

Ground classes (Leg.ground.cls): 'road', 'terrain' (natural ground the leg already has),
'fill' (tools/ground_fill.py, vertex alpha 254), 'rock' (steep natural ground), 'water',
'other' (pavements, roofs, anything not to be dressed or retextured).
"""

import math

import numpy as np
from scipy import ndimage

CLASSES = ("road", "terrain", "fill", "rock", "water", "other")
VERGE_MARGIN = 1.0  # m beyond the drivable width (racing-line spread + margins) still road
GROUND_FILL_ALPHA = 254


class GroundSet:
    """Ground triangles of a leg: positions (m, 3, 3) metres, class per triangle, caller ids
    (e.g. the triangle's first index / 3 in the .scrm), optional material keys."""

    def __init__(self, tris, cls, ids=None, mats=None):
        self.tris = np.asarray(tris, np.float64).reshape(-1, 3, 3)
        self.cls = np.asarray(cls)
        self.ids = np.arange(len(self.tris)) if ids is None else np.asarray(ids)
        self.mats = mats

    def __len__(self):
        return len(self.tris)


class SceneryItem:
    """Existing scenery of the leg: id (caller's), world box lo / hi (metres), the original
    object name and kind (vegetation3d / props3d classification), when known."""

    def __init__(self, id, lo, hi, name="", kind=""):
        self.id, self.lo, self.hi, self.name, self.kind = id, np.asarray(lo, float), np.asarray(hi, float), name, kind


class Leg:
    """A route leg as the dressing sees it.

    centres  list of (n, 3) arrays: road centre lines in metres (several for a fork's arms)
    widths   list of (n,) arrays: road width (m, edge to edge) at each centre point
    banks    list of (n,) arrays (rad), optional
    ground   GroundSet
    scenery  [SceneryItem]
    length   metres along the (first) centre line
    closed   True for a closed circuit (the sample tracks)
    section  optional (s0, s1): only this stretch of the first centre line is dressed
    """

    def __init__(self, centres, widths, ground, scenery=(), banks=None, length=None, closed=False, name="",
                 section=None):
        self.centres = [np.asarray(c, np.float64).reshape(-1, 3) for c in centres]
        self.widths = [np.asarray(w, np.float64).reshape(-1) for w in widths]
        self.banks = banks
        self.ground = ground
        self.scenery = list(scenery)
        self.closed = closed
        self.name = name
        self.section = section
        c = self.centres[0]
        seg = np.linalg.norm(np.diff(c, axis=0), axis=1)
        self.s = np.concatenate([[0.0], np.cumsum(seg)])
        self.length = float(length if length is not None else self.s[-1])
        self.source = None  # set by from_scrm (the Scrm object) for apply()

    @staticmethod
    def from_scrm(path_or_scrm, section=None, line=0, hd_classes=None, name=None, ignore_plants=False):
        """A Leg from an exported .scrm: centre line = racing line `line` (smoothed lateral
        position is close enough to the road centre for the dressing's margins), road width
        measured on the road triangles across the line, ground classes from the materials (see
        classify_ground)."""
        from scrm_io import load_scrm
        s = load_scrm(path_or_scrm) if isinstance(path_or_scrm, str) else path_or_scrm
        lines = [p[:, :3].astype(np.float64) for p in s.paths]
        main = lines[min(line, len(lines) - 1)]
        start, count = s.track_range()
        tri = s.indices[start:start + count].reshape(-1, 3)
        v = s.vertices
        P = v["pos"][tri].astype(np.float64)
        pat = v["pattern"][tri[:, 0]].astype(np.int64)
        col = v["color"][tri].astype(np.int64)
        alpha = (col >> 24) & 255
        base = v["tex_base"][tri[:, 0]].astype(np.int64)
        size = v["tex_size"][tri[:, 0]].astype(np.int64)
        n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        ln = np.linalg.norm(n, axis=1)
        ny = np.abs(n[:, 1]) / np.maximum(ln, 1e-12)
        area = 0.5 * ln
        cls, road_keys, widths = classify_ground(P, ny, area, pat, alpha, base, size, lines, s)
        # the centre line: the mean of all racing lines (they spread across the road)
        if len(lines) > 1 and all(len(l) == len(main) for l in lines):
            centre = np.mean(np.stack(lines), axis=0)
        else:
            centre = main
        ids = np.arange(len(tri)) + start // 3
        keep = cls != "skip"
        g = GroundSet(P[keep], cls[keep], ids[keep], mats=np.stack([base, size], 1)[keep])
        wid = _lines_width(centre, lines) if len(lines) >= 3 else None
        if wid is None:
            wid = _measure_width(centre, P[cls == "road"]) if (cls == "road").any() else np.full(len(centre), 12.0)
        # existing scenery: footprints of everything that is not ground (walls, plants, props);
        # flat surfaces of other materials (pavements, kerbs) are excluded by their class anyway
        other = ~keep
        if ignore_plants:
            # host plants that the dressing replaces (apply.drop_host_plants): not obstacles
            other &= ~host_plant_mask(s, start, count)
        leg = Leg([centre], [wid], g, [], closed=_is_closed(centre), name=name or "", section=section)
        leg.obstacles = P[other]
        leg.source = s
        leg.road_keys = road_keys
        leg.path = path_or_scrm if isinstance(path_or_scrm, str) else None
        leg.lines = lines   # racing lines: the dressing keeps everything out of the cars' reach
        # everything the host scan (scenery_kits/hostscan.py) needs about the track part
        plant = host_plant_mask(s, start, count) if ignore_plants else np.zeros(len(tri), bool)
        leg.track = {"P": P, "cls": cls, "pat": pat, "base": base, "size": size, "ny": ny, "area": area,
                     "ids": ids, "other": other, "plant_dropped": plant}
        return leg

    def set_removed(self, removed_ids):
        """Frees the footprints of host triangles the dressing removes (global triangle ids)."""
        if not hasattr(self, "track"):
            return
        t = self.track
        rem = np.isin(t["ids"], np.asarray(removed_ids, np.int64))
        self.obstacles = t["P"][t["other"] & ~rem]
        # removed roofs and floors are no ground any more
        g = self.ground
        keep = ~np.isin(g.ids, np.asarray(removed_ids, np.int64))
        self.ground = GroundSet(g.tris[keep], g.cls[keep], g.ids[keep], mats=None if g.mats is None else g.mats[keep])


def host_plant_mask(s, start, count):
    """Track-part triangles that are the host's plants: the classic-plant range (VEG1), or
    without VEG1 the trailing run of baked-shading (bit 14) plant triangles that export_track
    appends last to the track part."""
    from .apply import _veg1_classic
    tri = s.indices[start:start + count].reshape(-1, 3)
    mask = np.zeros(len(tri), bool)
    cl = _veg1_classic(s.trailing)
    if cl is not None:
        a = (cl[0] - start) // 3
        mask[a:a + cl[1] // 3] = True
        return mask
    pat = s.vertices["pattern"][tri[:, 0]].astype(np.int64)
    plant = (((pat >> 14) & 1) == 1) & np.isin(pat & 0xFF, (5, 6))
    k = len(tri)
    while k > 0 and plant[k - 1]:
        k -= 1
    mask[k:] = True
    return mask


def _is_closed(c):
    return float(np.linalg.norm(c[0] - c[-1])) < 30.0


def classify_ground(P, ny, area, pat, alpha, base, size, lines, s=None):
    """Class per track triangle: 'road' (material crossed by the racing lines, near them),
    'fill' (ground fill), 'terrain' (the fill's own ground materials anywhere, i.e. the
    original natural ground), 'rock' (natural ground steeper than ~40 deg), 'water' (bluish
    ground materials: the sea of the fill), 'other' (upward faces of other materials:
    pavements, roofs, kerbs) and 'skip' (walls, plants, props: not ground)."""
    m = len(P)
    cls = np.full(m, "skip", dtype=object)
    textured = ((pat & 0xFF) == 5)
    plant = ((pat >> 14) & 1) == 1
    upward = ny > 0.55
    key = base * 65536 * 4 + (size & 0x3FFFFFFF)
    cen = P.mean(1)
    # road materials: hit by the racing lines
    from scipy.spatial import cKDTree
    pts = np.concatenate(lines)
    tree = cKDTree(cen[:, [0, 2]])
    hits = {}
    cand = textured & upward & ~plant
    ci = np.nonzero(cand)[0]
    sub = cKDTree(cen[ci][:, [0, 2]])
    for p in pts[::2]:
        for j in sub.query_ball_point([p[0], p[2]], 6.0):
            t = ci[j]
            if abs(cen[t, 1] - p[1]) < 1.0 and _inside_xz(P[t], p):
                hits[int(key[t])] = hits.get(int(key[t]), 0) + 1
    total = max(1, len(pts[::2]))
    road_keys = {k for k, c in hits.items() if c >= max(3, 0.002 * total)}
    # distance of every triangle centroid to the racing lines (xz)
    ltree = cKDTree(pts[:, [0, 2]])
    dl, _ = ltree.query(cen[:, [0, 2]])
    is_road_mat = np.array([int(k) in road_keys for k in key])
    fill = (alpha == GROUND_FILL_ALPHA).all(1) & ~plant
    ground_keys = set(int(k) for k in key[fill & textured])
    ground_keys -= road_keys
    is_ground_mat = np.array([int(k) in ground_keys for k in key])
    cls[upward & ~plant & ~textured] = "other"
    cls[upward & ~plant & textured] = "other"
    cls[is_road_mat & upward & ~plant & (dl < 22.0)] = "road"
    cls[is_ground_mat & ~plant & (ny > 0.25)] = "terrain"
    cls[is_ground_mat & ~plant & (ny > 0.25) & (ny < 0.76)] = "rock"
    cls[fill] = "fill"
    # natural strips beside the road with their own textures (sand, grass, dirt verges of the
    # road pieces): saturated, not bluish, near the level of the surrounding ground
    if s is not None:
        atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)
        cand = np.nonzero((cls == "other") & textured & ~plant & upward)[0]
        natural = {}
        for k in set(int(x) for x in key[cand]):
            sel = cand[key[cand] == k]
            b, z = int(base[sel[0]]), int(size[sel[0]])
            w, h = (z & 0xFFFF) + 1, (z >> 16) + 1
            vv, uu = np.mgrid[0:h:3, 0:w:3]
            rgb = atlas[np.clip(b + vv * 256 + uu, 0, len(atlas) - 1), :3].reshape(-1, 3).astype(float) / 255.0
            mx, mn = rgb.max(1), rgb.min(1)
            sat = float(np.mean((mx - mn) / np.maximum(mx, 1e-3)))
            m_rgb = rgb.mean(0)
            edges = float(np.mean(np.abs(np.diff(rgb.mean(1).reshape(vv.shape), axis=1)))) if vv.shape[1] > 1 else 0.0
            bluish = m_rgb[2] > m_rgb[0] * 1.1
            natural[k] = sat > 0.16 and not bluish and edges < 0.08 and area[sel].sum() > 40.0
        nat = np.array([natural.get(int(k), False) for k in key[cand]], bool)
        if nat.any() and fill.any():
            from scipy.spatial import cKDTree as _T
            ft = _T(cen[fill][:, [0, 2]])
            dd, ii = ft.query(cen[cand[nat]][:, [0, 2]])
            fy = cen[fill][ii, 1]
            near_ground = (cen[cand[nat], 1] < fy + 1.6) & (dd < 60.0)
            cls[cand[nat][near_ground]] = "terrain"
    # water: bluish ground materials (the sea of a coastal fill)
    if s is not None and len(ground_keys):
        atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)
        for k in ground_keys:
            sel = np.nonzero(key == k)[0]
            if not len(sel):
                continue
            b, z = int(base[sel[0]]), int(size[sel[0]])
            w, h = (z & 0xFFFF) + 1, (z >> 16) + 1
            vv, uu = np.mgrid[0:h:4, 0:w:4]
            rgb = atlas[np.clip(b + vv * 256 + uu, 0, len(atlas) - 1), :3].reshape(-1, 3).astype(float).mean(0)
            if rgb[2] > rgb[0] * 1.15 and rgb[2] > rgb[1] * 1.0:
                cls[sel] = np.where(np.isin(cls[sel], ["fill", "terrain", "rock"]), "water", cls[sel])
    widths = None
    return cls, road_keys, widths


def _inside_xz(tri, p):
    a, b, c = tri[0][[0, 2]], tri[1][[0, 2]], tri[2][[0, 2]]
    q = np.array([p[0], p[2]])

    def s(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1, d2, d3 = s(q, a, b), s(q, b, c), s(q, c, a)
    neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (neg and pos)


def _lines_width(centre, lines, margin=2.6):
    """Road width per centre point from the spread of the racing lines across it (the lines
    keep ~2.5 m inside the drivable surface): max - min lateral offset + 2 x margin."""
    from scipy.spatial import cKDTree
    n = len(centre)
    t = np.zeros((n, 2))
    t[1:-1] = centre[2:, [0, 2]] - centre[:-2, [0, 2]]
    t[0] = centre[1, [0, 2]] - centre[0, [0, 2]]
    t[-1] = centre[-1, [0, 2]] - centre[-2, [0, 2]]
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
    nrm = np.stack([t[:, 1], -t[:, 0]], 1)
    offs = []
    for l in lines:
        tree = cKDTree(l[:, [0, 2]])
        d, i = tree.query(centre[:, [0, 2]])
        off = ((l[i][:, [0, 2]] - centre[:, [0, 2]]) * nrm).sum(1)
        off[d > 25.0] = np.nan
        offs.append(off)
    O = np.stack(offs, 1)
    w = np.nanmax(O, 1) - np.nanmin(O, 1) + 2 * margin
    w = np.where(np.isfinite(w), w, np.nanmedian(w))
    w = ndimage.median_filter(w, 15, mode="nearest")
    return np.clip(w, 8.0, 30.0)


def _measure_width(centre, road_tris, step=4):
    """Road width per centre point: extent of road triangle centroids across the line within
    3 m along it (median-filtered)."""
    from scipy.spatial import cKDTree
    if not len(road_tris):
        return np.full(len(centre), 12.0)
    pts = road_tris.reshape(-1, 3)
    tree = cKDTree(pts[:, [0, 2]])
    w = np.full(len(centre), np.nan)
    for k in range(0, len(centre), step):
        a = centre[max(k - 1, 0)]
        b = centre[min(k + 1, len(centre) - 1)]
        d = b - a
        d = np.array([d[0], d[2]])
        ln = np.linalg.norm(d)
        if ln < 1e-6:
            continue
        d /= ln
        nrm = np.array([d[1], -d[0]])
        idx = tree.query_ball_point([centre[k][0], centre[k][2]], 25.0)
        if not idx:
            continue
        q = pts[idx][:, [0, 2]] - np.array([centre[k][0], centre[k][2]])
        along = q @ d
        side = q @ nrm
        near = (np.abs(along) < 3.0) & (np.abs(pts[idx][:, 1] - centre[k][1]) < 3.0)
        if near.sum() < 2:
            continue
        lo, hi = side[near].min(), side[near].max()
        w[k] = max(hi, 0) - min(lo, 0)
    ok = ~np.isnan(w)
    if not ok.any():
        return np.full(len(centre), 12.0)
    w = np.interp(np.arange(len(w)), np.nonzero(ok)[0], w[ok])
    w = ndimage.median_filter(w, 9, mode="nearest")
    return np.clip(w, 6.0, 40.0)


# =============================================================================================
# Height grid

class Grid:
    """Rasterised leg: per cell the top ground height, its class, the slope, the distance to
    the road edge (metres, negative on the road), the position along the leg (s), and the
    occupancy by existing scenery."""

    def __init__(self, leg, res=1.0, margin=420.0, log=print):
        self.leg = leg
        self.res = res
        allc = np.concatenate(leg.centres)
        lo = allc[:, [0, 2]].min(0) - margin
        hi = allc[:, [0, 2]].max(0) + margin
        self.x0, self.z0 = float(lo[0]), float(lo[1])
        self.nx = int(math.ceil((hi[0] - lo[0]) / res))
        self.nz = int(math.ceil((hi[1] - lo[1]) / res))
        self.height = np.full((self.nz, self.nx), np.nan, np.float32)
        self.cls = np.full((self.nz, self.nx), -1, np.int8)
        g = leg.ground
        # the ground fill lies under everything (0.25 m under the lowest geometry of a cell): with
        # the road and water it gives the ground level even under roofs textured like the terrain
        nat = np.isin(g.cls, ["road", "fill", "water"])
        self._raster_ground(GroundSet(g.tris[nat], g.cls[nat], g.ids[nat]))
        self._fill_holes()
        self.hlow = self.height.copy()       # natural ground: what buildings stand on
        self.height = np.full((self.nz, self.nx), np.nan, np.float32)
        self.cls = np.full((self.nz, self.nx), -1, np.int8)
        self._raster_ground(leg.ground)
        self._fill_holes()
        self._road_distance()
        self.slope = self._slope()
        self.occupied = np.zeros((self.nz, self.nx), bool)
        self.top = np.full((self.nz, self.nx), -1e9, np.float32)   # highest obstacle point per cell
        self._raster_obstacles()
        self.reserved = np.zeros((self.nz, self.nx), bool)
        # occluders for the view tests: obstacle tops widened by 2 m (thin walls and cliff
        # faces are a line of cells, easy to step over with sparse ray samples)
        self.top_wide = ndimage.maximum_filter(self.top, size=5)

    # -- coordinates -----------------------------------------------------------------------
    def ij(self, x, z):
        i = np.floor((np.asarray(z) - self.z0) / self.res).astype(np.int64)
        j = np.floor((np.asarray(x) - self.x0) / self.res).astype(np.int64)
        return i, j

    def inside(self, i, j):
        return (i >= 0) & (i < self.nz) & (j >= 0) & (j < self.nx)

    def xz(self, i, j):
        return self.x0 + (j + 0.5) * self.res, self.z0 + (i + 0.5) * self.res

    def sample(self, arr, x, z, default=np.nan):
        i, j = self.ij(x, z)
        ok = self.inside(i, j)
        out = np.full(np.shape(x), default, dtype=np.float64)
        out[ok] = arr[i[ok], j[ok]]
        return out

    def h(self, x, z):
        return self.sample(self.height, x, z)

    def ground_h(self, x, z):
        """Natural ground height (road, terrain, fill, rock, water: no roofs or pavements)."""
        return self.sample(self.hlow, x, z)

    # -- building --------------------------------------------------------------------------
    def _raster_ground(self, g):
        if not len(g):
            return
        cid = np.array([CLASSES.index(c) if c in CLASSES else 5 for c in g.cls], np.int8)
        P = g.tris
        n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        up = np.abs(n[:, 1]) > 0.2 * np.linalg.norm(n, axis=1)
        P, cid = P[up], cid[up]
        sx = (P[:, :, 0] - self.x0) / self.res
        sz = (P[:, :, 2] - self.z0) / self.res
        x0 = np.clip(np.floor(sx.min(1)), 0, self.nx).astype(np.int64)
        x1 = np.clip(np.ceil(sx.max(1)) + 1, 0, self.nx).astype(np.int64)
        z0 = np.clip(np.floor(sz.min(1)), 0, self.nz).astype(np.int64)
        z1 = np.clip(np.ceil(sz.max(1)) + 1, 0, self.nz).astype(np.int64)
        bw, bh = x1 - x0, z1 - z0
        ok = (bw > 0) & (bh > 0)
        area = np.where(ok, bw * bh, 0)
        order = np.nonzero(ok)[0]
        flat_h = self.height.ravel()
        flat_c = self.cls.ravel()
        # priority so that the top surface wins; road wins over the fill under it
        budget = 4_000_000
        k = 0
        while k < len(order):
            tot, j = 0, k
            while j < len(order) and (tot == 0 or tot + area[order[j]] <= budget):
                tot += area[order[j]]
                j += 1
            T = order[k:j]
            a = area[T]
            t = np.repeat(np.arange(len(T)), a)
            off = np.arange(a.sum()) - np.repeat(np.cumsum(a) - a, a)
            TT = T[t]
            px = x0[TT] + off % bw[TT]
            pz = z0[TT] + off // bw[TT]
            qx, qz = px + 0.5, pz + 0.5
            ax, az, bx, bz, cx, cz = sx[TT, 0], sz[TT, 0], sx[TT, 1], sz[TT, 1], sx[TT, 2], sz[TT, 2]
            den = (bx - ax) * (cz - az) - (bz - az) * (cx - ax)
            with np.errstate(divide="ignore", invalid="ignore"):
                w0 = ((bx - qx) * (cz - qz) - (bz - qz) * (cx - qx)) / den
                w1 = ((cx - qx) * (az - qz) - (cz - qz) * (ax - qx)) / den
            w2 = 1 - w0 - w1
            eps = -0.02
            ins = (w0 >= eps) & (w1 >= eps) & (w2 >= eps) & (den != 0)
            TT, px, pz, w0, w1, w2 = TT[ins], px[ins], pz[ins], w0[ins], w1[ins], w2[ins]
            y = w0 * P[TT, 0, 1] + w1 * P[TT, 1, 1] + w2 * P[TT, 2, 1]
            # the fill lies 0.25 m under everything: it never wins against a real surface
            y_rank = y - np.where(cid[TT] == 2, 0.6, 0.0)
            pix = pz * self.nx + px
            order2 = np.lexsort((-y_rank, pix))
            pix, y, c, yr = pix[order2], y[order2], cid[TT][order2], y_rank[order2]
            first = np.ones(len(pix), bool)
            first[1:] = pix[1:] != pix[:-1]
            pix, y, c, yr = pix[first], y[first], c[first], yr[first]
            cur = flat_h[pix]
            cur_rank = cur - np.where(flat_c[pix] == 2, 0.6, 0.0)
            win = np.isnan(cur) | (yr > cur_rank)
            flat_h[pix[win]] = y[win]
            flat_c[pix[win]] = c[win]
            k = j

    def _fill_holes(self):
        """Cells without ground (voids under bridges, beyond the fill): nearest known height."""
        known = ~np.isnan(self.height)
        if not known.any():
            self.height[:] = 0.0
            return
        if known.all():
            return
        idx = ndimage.distance_transform_edt(~known, return_distances=False, return_indices=True)
        self.height = self.height[idx[0], idx[1]]
        self.void = ~known

    def _road_distance(self):
        """Distance (m) of every cell to the nearest road edge (centre-line distance minus the
        half width there) and the leg position s of the nearest centre point."""
        mask = np.ones((self.nz, self.nx), bool)
        hw = np.zeros((self.nz, self.nx), np.float32)
        sidx = np.zeros((self.nz, self.nx), np.float32)
        branch = np.zeros((self.nz, self.nx), np.int8)
        for b, (c, w) in enumerate(zip(self.leg.centres, self.leg.widths)):
            # densify the polyline to the grid resolution
            seg = np.linalg.norm(np.diff(c[:, [0, 2]], axis=0), axis=1)
            s = np.concatenate([[0.0], np.cumsum(seg)])
            ss = np.arange(0.0, s[-1], self.res * 0.7)
            xs = np.interp(ss, s, c[:, 0])
            zs = np.interp(ss, s, c[:, 2])
            ws = np.interp(ss, s, w)
            i, j = self.ij(xs, zs)
            ok = self.inside(i, j)
            mask[i[ok], j[ok]] = False
            hw[i[ok], j[ok]] = ws[ok] / 2
            sidx[i[ok], j[ok]] = ss[ok] if b == 0 else -1.0
            branch[i[ok], j[ok]] = b
        d, idx = ndimage.distance_transform_edt(mask, sampling=self.res, return_indices=True)
        self.d_centre = d.astype(np.float32)
        self.d_edge = (d - hw[idx[0], idx[1]]).astype(np.float32)
        self.s_at = sidx[idx[0], idx[1]]
        self.branch = branch[idx[0], idx[1]]
        # The drivable road: road-material cells within the drivable width (racing-line spread
        # plus margins, Leg.widths) of the centre line. Road material beyond it is the road
        # pieces' own shoulder or verge (Screamer 2 pieces carry 5-15 m of grass verge and
        # their hedge lines; MAP6 its sandy shoulders): retextured and dressed like terrain.
        self.hw = hw[idx[0], idx[1]]
        drivable = (self.cls == 0) & (self.d_edge < VERGE_MARGIN)
        self.road_material = (self.cls == 0) & (self.d_centre < 60.0)
        self.road = drivable
        if self.road.any():
            d2 = ndimage.distance_transform_edt(~self.road, sampling=self.res).astype(np.float32)
            self.d_edge = np.where(self.road, np.minimum(self.d_edge, -0.5), np.minimum(self.d_edge, d2))
        # shoulders (road material beyond the drivable width) count as terrain from here on
        self.cls = np.where(self.road_material & ~self.road, np.int8(1), self.cls)

    def _slope(self):
        hs = ndimage.uniform_filter(self.height, 3, mode="nearest")
        gz, gx = np.gradient(hs, self.res)
        return np.degrees(np.arctan(np.hypot(gx, gz))).astype(np.float32)

    def _raster_obstacles(self):
        leg = self.leg
        P = getattr(leg, "obstacles", None)
        if P is not None and len(P):
            # the xz footprint of every non-ground triangle (points sampled over the triangle at
            # the grid resolution, so a long wall blocks a strip, not its bounding box), grown
            # by one cell; triangles high above the ground (bridges, tunnel roofs) are skipped
            self._stamp_triangles(P)
            self.occupied = ndimage.binary_dilation(self.occupied, iterations=1)
        # scenery boxes: the small ones whole; large objects (canyon walls, long fences, rows of
        # houses) only through their triangles' footprints above, when the caller gave them
        have_tris = P is not None and len(P)
        for it in leg.scenery:
            ext = it.hi - it.lo
            if have_tris and (ext[0] > 30.0 or ext[2] > 30.0):
                continue
            self._stamp_boxes(np.array([[it.lo[0], it.lo[2]]]), np.array([[it.hi[0], it.hi[2]]]), pad=1.0)

    def _stamp_triangles(self, P):
        e = np.maximum(np.linalg.norm(P[:, 1] - P[:, 0], axis=1), np.linalg.norm(P[:, 2] - P[:, 0], axis=1))
        n = np.clip(np.ceil(e / (self.res * 0.8)), 1, 60).astype(np.int64)
        cen = P.mean(1)
        gh = self.h(cen[:, 0], cen[:, 2])
        low = P[:, :, 1].min(1) < np.nan_to_num(gh, nan=-1e9) + 6.0
        for k in np.unique(n):
            sel = np.nonzero((n == k) & low)[0]
            if not len(sel):
                continue
            a, b = np.meshgrid(np.arange(k + 1), np.arange(k + 1))
            keep = (a + b) <= k
            u, v = a[keep] / k, b[keep] / k
            T = P[sel]
            pts = T[:, None, 0] + (T[:, None, 1] - T[:, None, 0]) * u[None, :, None] +                 (T[:, None, 2] - T[:, None, 0]) * v[None, :, None]
            x, z = pts[..., 0].ravel(), pts[..., 2].ravel()
            y = pts[..., 1].ravel()
            i, j = self.ij(x, z)
            ok = self.inside(i, j)
            self.occupied[i[ok], j[ok]] = True
            np.maximum.at(self.top, (i[ok], j[ok]), y[ok])

    def _stamp_boxes(self, lo, hi, pad=1.0):
        if not len(lo):
            return
        i0, j0 = self.ij(lo[:, 0] - pad, lo[:, 1] - pad)
        i1, j1 = self.ij(hi[:, 0] + pad, hi[:, 1] + pad)
        i0, i1 = np.clip(i0, 0, self.nz - 1), np.clip(i1, 0, self.nz - 1)
        j0, j1 = np.clip(j0, 0, self.nx - 1), np.clip(j1, 0, self.nx - 1)
        acc = np.zeros((self.nz + 1, self.nx + 1), np.int32)
        np.add.at(acc, (i0, j0), 1)
        np.add.at(acc, (i0, j1 + 1), -1)
        np.add.at(acc, (i1 + 1, j0), -1)
        np.add.at(acc, (i1 + 1, j1 + 1), 1)
        cov = acc.cumsum(0).cumsum(1)[:self.nz, :self.nx] > 0
        self.occupied |= cov

    # -- queries ---------------------------------------------------------------------------
    def in_section(self, s_vals):
        sec = self.leg.section
        if sec is None:
            return np.ones(np.shape(s_vals), bool)
        s0, s1 = sec
        return (s_vals >= s0) & (s_vals <= s1)

    def free(self, x, z, radius, d_min=0.0, d_max=1e9, max_slope=35.0, classes=(1, 2, 3, 5), max_step=None,
             allow_occupied=False):
        """Mask of candidate points whose footprint (radius) is clear: ground of the given
        classes, outside the road by d_min, within d_max, slope, not occupied / reserved."""
        x, z = np.asarray(x, float), np.asarray(z, float)
        i, j = self.ij(x, z)
        ok = self.inside(i, j)
        ii, jj = np.clip(i, 0, self.nz - 1), np.clip(j, 0, self.nx - 1)
        de = self.d_edge[ii, jj]
        ok &= (de - radius >= d_min) & (de <= d_max)
        ok &= np.isin(self.cls[ii, jj], classes)
        ok &= self.slope[ii, jj] <= max_slope
        ok &= self.in_section(self.s_at[ii, jj]) | (self.s_at[ii, jj] < 0)
        if hasattr(self, "void"):
            ok &= ~self.void[ii, jj]
        # footprint samples
        r = max(radius, self.res)
        hs = [self.height[ii, jj]]
        for a in range(8):
            ang = a * math.pi / 4
            xi, zi = x + math.cos(ang) * r, z + math.sin(ang) * r
            i2, j2 = self.ij(xi, zi)
            in2 = self.inside(i2, j2)
            i2c, j2c = np.clip(i2, 0, self.nz - 1), np.clip(j2, 0, self.nx - 1)
            ok &= in2
            if not allow_occupied:
                ok &= ~self.occupied[i2c, j2c] & ~self.reserved[i2c, j2c]
            ok &= ~self.road[i2c, j2c]
            ok &= self.d_edge[i2c, j2c] >= d_min * 0.7
            hs.append(self.height[i2c, j2c])
        if not allow_occupied:
            ok &= ~self.occupied[ii, jj] & ~self.reserved[ii, jj]
        if max_step is not None:
            H = np.stack(hs)
            ok &= (H.max(0) - H.min(0)) <= max_step
        return ok

    def footprint_heights(self, x, z, radius):
        hs = [self.h(np.array([x]), np.array([z]))[0]]
        for a in range(8):
            ang = a * math.pi / 4
            hs.append(self.h(np.array([x + math.cos(ang) * radius]), np.array([z + math.sin(ang) * radius]))[0])
        return min(hs), max(hs), hs[0]

    def reserve(self, x, z, radius):
        i, j = self.ij(np.array([x]), np.array([z]))
        r = int(math.ceil(radius / self.res))
        i0, i1 = max(int(i[0]) - r, 0), min(int(i[0]) + r + 1, self.nz)
        j0, j1 = max(int(j[0]) - r, 0), min(int(j[0]) + r + 1, self.nx)
        if i0 >= i1 or j0 >= j1:
            return
        ii, jj = np.mgrid[i0:i1, j0:j1]
        cx, cz = self.xz(ii, jj)
        self.reserved[i0:i1, j0:j1] |= (cx - x) ** 2 + (cz - z) ** 2 <= radius * radius

    def road_dir(self, x, z):
        """Unit xz direction from the point to the nearest road centre point, and that point."""
        best = None
        for c in self.leg.centres:
            d = (c[:, 0] - x) ** 2 + (c[:, 2] - z) ** 2
            k = int(np.argmin(d))
            if best is None or d[k] < best[0]:
                best = (d[k], c[k], c, k)
        _, p, c, k = best
        v = np.array([p[0] - x, p[2] - z])
        n = np.linalg.norm(v)
        return (v / n if n > 1e-6 else np.array([0.0, 1.0])), p


# =============================================================================================
# Viewpoints (landmarks)

def viewpoints(grid, count=4, spacing=350.0, d_range=(45.0, 420.0), min_size=14.0, rng=None, step=24.0,
               classes=(1, 2, 3), max_slope=22.0, prefer_high=True, exclude=None, window=None):
    """Spots where a landmark is seen for long from the chase camera: outside of bends, on
    hills, across valleys. Candidate cells on a coarse lattice in the band d_range from the
    road; score = time in the camera's view cone over the leg (sampled every 25 m, 60-700 m
    away, within +-30 deg of the heading, terrain occlusion tested at 7 points) x distance
    weight + height above the road. Returns [(x, z, score, s)] spaced along the leg."""
    leg = grid.leg
    rng = rng or np.random.default_rng(0)
    ii, jj = np.mgrid[0:grid.nz:int(step / grid.res), 0:grid.nx:int(step / grid.res)]
    ii, jj = ii.ravel(), jj.ravel()
    x, z = grid.xz(ii, jj)
    x = x + rng.uniform(-step / 3, step / 3, len(x))
    z = z + rng.uniform(-step / 3, step / 3, len(z))
    ok = grid.free(x, z, min_size / 2, d_min=d_range[0], d_max=d_range[1], max_slope=max_slope, classes=classes,
                   max_step=min_size * 0.35)
    if exclude is not None:
        ok &= ~exclude(x, z)
    x, z = x[ok], z[ok]
    if not len(x):
        return []
    hq = grid.h(x, z)
    c = leg.centres[0]
    ss = np.arange(0.0, leg.s[-1], 25.0)
    if leg.section is not None:
        ss = ss[(ss >= leg.section[0] - 150) & (ss <= leg.section[1])]
    near = 60.0
    if window is not None:
        # only the chase camera along this window of the leg counts (a landmark per window)
        ss = np.arange(window[0], window[1], 12.0)
        near = 35.0
    cx = np.interp(ss, leg.s, c[:, 0])
    cz = np.interp(ss, leg.s, c[:, 2])
    cy = np.interp(ss, leg.s, c[:, 1]) + 2.6
    hx = np.interp(ss + 6, leg.s, c[:, 0]) - cx
    hz = np.interp(ss + 6, leg.s, c[:, 2]) - cz
    hn = np.hypot(hx, hz) + 1e-9
    hx, hz = hx / hn, hz / hn
    score = np.zeros(len(x))
    best_s = np.zeros(len(x))
    best_w = np.zeros(len(x))
    cos_lim = math.cos(math.radians(30))
    for k in range(len(ss)):
        vx, vz = x - cx[k], z - cz[k]
        d = np.hypot(vx, vz) + 1e-9
        vis = (d > near) & (d < 700) & ((vx * hx[k] + vz * hz[k]) / d > cos_lim)
        if not vis.any():
            continue
        idx = np.nonzero(vis)[0]
        target_y = hq[idx] + min_size * 0.6
        blocked = np.zeros(len(idx), bool)
        for t in np.linspace(0.06, 0.94, 20):
            px, pz = cx[k] + vx[idx] * t, cz[k] + vz[idx] * t
            ly = cy[k] + (target_y - cy[k]) * t
            # terrain and the host's own objects (buildings, rocks, cliff faces) hide the spot
            blocked |= np.maximum(grid.h(px, pz), grid.sample(grid.top_wide, px, pz, -1e9)) > ly + 1.5
        if window is not None:
            # landmarks for a window: the apparent size counts, not only the time in view
            w = np.where(blocked, 0.0, 1.0) * np.clip(90.0 / d[idx], 0.1, 1.5)
        else:
            w = np.where(blocked, 0.0, 1.0) * np.clip(1.2 - d[idx] / 700.0, 0.3, 1.0)
        score[idx] += w
        better = w > best_w[idx]
        best_w[idx[better]] = w[better]
        best_s[idx[better]] = ss[k]
    road_y = np.interp(grid.sample(grid.s_at, x, z, 0), leg.s, c[:, 1])
    if prefer_high:
        score *= 1.0 + np.clip((hq - road_y) / 25.0, -0.3, 0.8)
    s_at = grid.sample(grid.s_at, x, z, 0)
    order = np.argsort(-score)
    out = []
    for o in order:
        if score[o] <= (0.5 if window is not None else 2):
            break
        if all(math.hypot(x[o] - a, z[o] - b) > spacing * 0.6 and abs(s_at[o] - s) > spacing * 0.5
               for a, b, _, s, _ in out):
            out.append((float(x[o]), float(z[o]), float(score[o]), float(s_at[o]), float(best_s[o])))
        if len(out) >= count:
            break
    return out
