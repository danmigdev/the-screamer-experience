"""3D vegetation built from the original sprites (trees, palms, pines, bushes, forest strips).

The original draws plants as crossed textured quads (the "sprites"). Every generated part is
textured with the sprite's own texels (and so with the HD pack too):

- sprite_canvas(): one plane of the sprite's quads rasterised in object space: per pixel the
  colour, coverage and the original uv, so any point of the silhouette maps back to the
  texture;
- the silhouette gives the trunk (centre line and width per row) and the crown (radius per
  row around the trunk axis);
- tree: tapered trunk + a few branches wrapped in the trunk texels, a darker opaque core and
  a volume of crossed leaf cards (alpha-tested windows of the crown) filling the crown shape
  revolved around the trunk;
- palm: curved trunk following the sprite's lean, arched fronds cut from the frond region;
- forest strip: a row of crowns following the strip's skyline, staggered in depth.

Geometry is in object units (256 per metre), emitted per instance by export_track.py.
"""

import math
import random

import numpy as np

UNITS = 256.0
SHADE_FLAG = 1 << 14  # pattern bit: multiply the texture by the vertex colour (baked shading)

# Block-name stems (after the 'a', 'a1', 'n' ... prefixes) of the original sprite plants.
KIND_BY_STEM = {
    "tree": "tree", "albe": "tree", "pinop": "pine", "pinom": "pine", "pinog": "pine",
    "palm": "palm", "cesp": "bush", "for": "strip", "jung": "strip", "sherw": "strip",
}


# Objects named like plants that are cut-out lettering: MAP2 a17albe ("Timber"), MAP6 asherw
# (vertical "Sherwood" sign). They stay sprites (or go to the props builder).
NOT_PLANTS = {"a17albe", "asherw"}


def classify(name):
    if name.lower() in NOT_PLANTS:
        return None
    stem = name.lower().lstrip("a").lstrip("0123456789")
    if stem.startswith("n") and stem[1:] in KIND_BY_STEM:  # snowy versions (neve)
        stem = stem[1:]
    return KIND_BY_STEM.get(stem)


def _rgba(r, g, b, a=255):
    return int(r) | (int(g) << 8) | (int(b) << 16) | (int(a) << 24)


class Texture:
    """Texel access for one material of the .MLB (palette index 0 = transparent)."""

    def __init__(self, mats, mat):
        self.pattern, self.color, self.base, self.size = mat
        self.w, self.h = (self.size & 0xFFFF) + 1, (self.size >> 16) + 1
        self.mlb, self.pal = mats.mlb, mats.pal

    def texel(self, uv):
        u = min(max(int(uv[0] * self.w / 256.0), 0), self.w - 1)
        v = min(max(int(uv[1] * self.h / 256.0), 0), self.h - 1)
        a = self.base + v * 256 + u
        k = self.mlb[a] if a < len(self.mlb) else 0
        return (self.pal[k * 3], self.pal[k * 3 + 1], self.pal[k * 3 + 2], 0 if k == 0 else 255)


def sprite_canvas(blocks, mats, res=8.0):
    """Rasterises the front plane of the sprite. Returns dict with the plane axes and per
    pixel rgba, uv and texture index; pixel (i, j) = (s0 + j*res, y0 + i*res)."""
    faces = [(b, f) for b in blocks for f in b.faces]
    b0, f0 = faces[0]
    n = np.array(f0.normal, float)
    n /= np.linalg.norm(n) or 1.0
    h = np.cross([0.0, 1.0, 0.0], n)
    if np.linalg.norm(h) < 1e-6:
        return None
    h /= np.linalg.norm(h)
    front = []
    for b, f in faces:
        fn = np.array(f.normal, float)
        if np.dot(fn, n) / (np.linalg.norm(fn) or 1.0) > 0.99:
            P = [np.array(b.vertices[i], float) + np.array(b.position, float) for i in f.indices]
            UV = [tuple(b.uvs[i][:2]) for i in f.indices]
            front.append((P, UV, mats.lookup(f.material, f.colour)))
    if not front:
        return None
    S = [float(np.dot(p, h)) for P, _, _ in front for p in P]
    Y = [p[1] for P, _, _ in front for p in P]
    s0, s1, y0, y1 = min(S), max(S), min(Y), max(Y)
    W, H = int((s1 - s0) / res) + 1, int((y1 - y0) / res) + 1
    rgba = np.zeros((H, W, 4), np.uint8)
    uvs = np.full((H, W, 2), -1.0, np.float32)
    tex = np.full((H, W), -1, np.int32)
    textures = []
    for P, UV, mat in front:
        ti = len(textures)
        textures.append(Texture(mats, mat))
        q = [(float(np.dot(p, h)), p[1]) for p in P]
        for t in range(1, len(q) - 1):
            a, b, c = q[0], q[t], q[t + 1]
            ua, ub, uc = UV[0], UV[t], UV[t + 1]
            det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if abs(det) < 1e-9:
                continue
            j0, j1 = int((min(a[0], b[0], c[0]) - s0) / res), int((max(a[0], b[0], c[0]) - s0) / res) + 1
            i0, i1 = int((min(a[1], b[1], c[1]) - y0) / res), int((max(a[1], b[1], c[1]) - y0) / res) + 1
            for i in range(max(i0, 0), min(i1, H)):
                py = y0 + (i + 0.5) * res
                for j in range(max(j0, 0), min(j1, W)):
                    px = s0 + (j + 0.5) * res
                    l1 = ((px - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (py - a[1])) / det
                    l2 = ((b[0] - a[0]) * (py - a[1]) - (px - a[0]) * (b[1] - a[1])) / det
                    if l1 < -1e-6 or l2 < -1e-6 or l1 + l2 > 1 + 1e-6:
                        continue
                    uv = (ua[0] + (ub[0] - ua[0]) * l1 + (uc[0] - ua[0]) * l2,
                          ua[1] + (ub[1] - ua[1]) * l1 + (uc[1] - ua[1]) * l2)
                    col = textures[ti].texel(uv)
                    if col[3] == 0 and rgba[i, j, 3] > 0:
                        continue  # keep an opaque texel of an overlapping quad
                    rgba[i, j] = col
                    uvs[i, j] = uv
                    tex[i, j] = ti
    return {"rgba": rgba, "uv": uvs, "tex": tex, "textures": textures, "h": h, "s0": s0, "y0": y0,
            "res": res, "W": W, "H": H}


def analyse(cv):
    """Trunk rows, trunk centre/width per row, crown rows and crown radius per row."""
    A = cv["rgba"][..., 3] > 0
    H, W, res = cv["H"], cv["W"], cv["res"]
    rows = []
    for i in range(H):
        cols = np.nonzero(A[i])[0]
        rows.append((cols.min(), cols.max(), cols.mean()) if len(cols) else None)
    filled = [i for i in range(H) if rows[i]]
    if len(filled) < 4:
        return None
    bottom, top = filled[0], filled[-1]
    ext = np.array([(rows[i][1] - rows[i][0] + 1) if rows[i] else 0 for i in range(H)], float)
    nb = max(2, (top - bottom) // 10)
    base_w = float(np.median([ext[i] for i in range(bottom, bottom + nb) if rows[i]]))
    max_w = float(ext.max())
    crown_start = bottom
    if base_w < 0.35 * max_w:
        for i in range(bottom, top + 1):
            if rows[i] and ext[i] > max(2.5 * base_w, 0.25 * max_w):
                crown_start = i
                break
    has_trunk = crown_start > bottom + 1
    crown_rows = [i for i in range(crown_start, top + 1) if rows[i]]
    centre = float(np.median([rows[i][2] for i in crown_rows]))
    radius = {i: max(abs(rows[i][0] - centre), abs(rows[i][1] - centre)) + 0.5 for i in crown_rows}
    trunk = [(i, rows[i][2], (rows[i][1] - rows[i][0] + 1) / 2.0) for i in range(bottom, crown_start) if rows[i]]
    return {"bottom": bottom, "top": top, "crown_start": crown_start, "has_trunk": has_trunk,
            "centre": centre, "radius": radius, "trunk": trunk, "rows": rows, "max_w": max_w}


class Builder:
    """Collects polygons: (points in object units, uvs, material tuple, per-vertex shade,
    per-vertex coverage). Coverage (vertex colour alpha) cuts leaf cards into organic shapes
    in the shader; 1 = solid."""

    def __init__(self):
        self.polys = []

    def quad(self, pts, uvs, mat, shade=1.0, double=False):
        n = len(pts)
        self.polys.append((pts, uvs, mat, [shade] * n, [1.0] * n))
        if double:
            self.polys.append((pts[::-1], uvs[::-1], mat, [shade] * n, [1.0] * n))

    def card(self, centre, ud, vd, size, uvs, mat, shade, rng):
        """Leaf card: an octagon fan, coverage 1 at the centre and 0 on the rim (the shader
        cuts it along the foliage texture), both sides. uvs: window corners bl, tl, tr, br."""
        bl, tl, tr, br = uvs

        def uv_at(a, b):
            lo = (bl[0] + (br[0] - bl[0]) * a, bl[1] + (br[1] - bl[1]) * a)
            hi = (tl[0] + (tr[0] - tl[0]) * a, tl[1] + (tr[1] - tl[1]) * a)
            return (lo[0] + (hi[0] - lo[0]) * b, lo[1] + (hi[1] - lo[1]) * b)

        centre = np.array(centre)
        pts, uvl, sh, cov = [tuple(centre)], [uv_at(0.5, 0.5)], [shade], [1.0]
        rim = []
        for k in range(6):
            th = 2 * math.pi * (k + rng.uniform(-0.15, 0.15)) / 6
            rr = rng.uniform(0.9, 1.15)
            a = min(max(0.5 + 0.5 * rr * math.cos(th), 0.0), 1.0)
            b = min(max(0.5 + 0.5 * rr * math.sin(th), 0.0), 1.0)
            rim.append((tuple(centre + ud * (a - 0.5) * size + vd * (b - 0.5) * size), uv_at(a, b)))
        ring = rim + [rim[0]]
        for order in (ring, ring[::-1]):
            self.polys.append(([pts[0]] + [p for p, _ in order], [uvl[0]] + [u for _, u in order], mat,
                               [shade * 1.0] + [shade * 0.9] * len(order), [1.0] + [0.0] * len(order)))


def _mat(tex, pattern, shade):
    flag = SHADE_FLAG if shade else 0
    return (pattern | flag, tex.color, tex.base, tex.size)


def _canvas_pos(cv, i, j):
    """Object-space horizontal offset (units, along the plane) and height of canvas pixel."""
    return cv["s0"] + (j + 0.5) * cv["res"], cv["y0"] + (i + 0.5) * cv["res"]


def _opaque_window(cv, an, rng, frac=0.18, tries=60):
    """A uv window of the crown that is fully opaque (for the core), or None."""
    A = cv["rgba"][..., 3] > 0
    H, W = A.shape
    rows = list(an["radius"].keys())
    k = max(2, int(frac * an["max_w"]))
    for _ in range(tries):
        i = rng.choice(rows)
        j = int(an["centre"] + rng.uniform(-0.5, 0.5) * an["radius"][i])
        if i + k >= H or j + k >= W or i < 0 or j < 0:
            continue
        if A[i:i + k, j:j + k].all() and (cv["tex"][i:i + k, j:j + k] == cv["tex"][i, j]).all():
            return cv["tex"][i, j], cv["uv"][i, j], cv["uv"][i + k - 1, j + k - 1]
    return None


def _leaf_window(cv, an, rng, size_px):
    """A uv window centred on an opaque crown pixel (alpha-tested card)."""
    A = cv["rgba"][..., 3] > 0
    rows = list(an["radius"].keys())
    for _ in range(40):
        i = rng.choice(rows)
        r = an["radius"][i]
        j = int(an["centre"] + rng.uniform(-r, r))
        if 0 <= j < cv["W"] and A[i, j]:
            ti = cv["tex"][i, j]
            half = size_px / 2.0
            i0, i1 = int(max(i - half, 0)), int(min(i + half, cv["H"] - 1))
            j0, j1 = int(max(j - half, 0)), int(min(j + half, cv["W"] - 1))
            corners = [(i1, j0), (i1, j1), (i0, j1), (i0, j0)]
            uvs = []
            for ci, cj in corners:
                if cv["tex"][ci, cj] != ti:
                    break
                uvs.append(tuple(cv["uv"][ci, cj]))
            if len(uvs) == 4:
                return ti, uvs
    return None


def _tube(bld, path, radii, tex_mat, uv_strip, sides=8, shade_bottom=0.55):
    """Tube along path (list of 3D points) with radius per point; uv_strip(t, a) -> uv."""
    rings = []
    d_prev = np.array([0.0, 1.0, 0.0])
    for k, p in enumerate(path):
        d = np.array(path[min(k + 1, len(path) - 1)]) - np.array(path[max(k - 1, 0)])
        ln = np.linalg.norm(d)
        # Repeated path points (a palm trunk's last sample, MAP5 a1palm) gave d = 0 and NaN rings.
        d = d / ln if ln > 1e-9 else d_prev
        d_prev = d
        a = np.cross(d, [1.0, 0.0, 0.0])
        if np.linalg.norm(a) < 0.1:
            a = np.cross(d, [0.0, 0.0, 1.0])
        a /= np.linalg.norm(a)
        b = np.cross(d, a)
        rings.append([tuple(np.array(p) + radii[k] * (math.cos(2 * math.pi * s / sides) * a +
                                                        math.sin(2 * math.pi * s / sides) * b))
                      for s in range(sides + 1)])
    n = len(path)
    for k in range(n - 1):
        t0, t1 = k / (n - 1), (k + 1) / (n - 1)
        sh = shade_bottom + (1.0 - shade_bottom) * min(1.0, t0 * 1.5)
        for s in range(sides):
            a0, a1 = s / sides, (s + 1) / sides
            pts = [rings[k][s], rings[k + 1][s], rings[k + 1][s + 1], rings[k][s + 1]]
            uvs = [uv_strip(t0, a0), uv_strip(t1, a0), uv_strip(t1, a1), uv_strip(t0, a1)]
            bld.quad(pts, uvs, tex_mat, sh)


def _trunk_uv(cv, an):
    """uv along the trunk: t = 0 bottom .. 1 crown base, a = around (front half mirrored)."""
    trunk = an["trunk"]

    def f(t, a):
        k = min(int(t * (len(trunk) - 1)), len(trunk) - 1)
        i, c, half = trunk[k]
        x = c + (abs(((a * 2.0) % 2.0) - 1.0) * 2.0 - 1.0) * half * 0.6
        j = int(min(max(x, 0), cv["W"] - 1))
        uv = cv["uv"][i, j]
        if uv[0] < 0:
            uv = cv["uv"][i, int(c)]
        return (float(uv[0]), float(uv[1]))
    return f


def _foliage_colour(cv, rows, cols=None):
    """Median colour of the opaque crown texels (upper three quarters: no branches)."""
    rgba = cv["rgba"]
    A = rgba[..., 3] > 0
    if cols is not None:
        mask = np.zeros_like(A)
        mask[:, cols[0]:cols[1]] = True
        A = A & mask
    rows = sorted(rows)
    px = [rgba[i][A[i]][:, :3] for i in rows[len(rows) // 4:] if A[i].any()]
    return np.median(np.concatenate(px), axis=0).astype(np.float32) if px else None


def _find_windows(cv, rows, cols, k, med, cov_lo, cov_hi, rng, want, tries=400):
    """Windows of k x k canvas pixels inside one texture, coverage within [cov_lo, cov_hi] and
    mean colour close to the foliage colour. Returns [(tex index, [bl, tl, tr, br] uvs)]."""
    rgba, A, tex, uv = cv["rgba"], cv["rgba"][..., 3] > 0, cv["tex"], cv["uv"]
    H, W = A.shape
    k = max(2, int(k))
    out = []
    rows = list(rows)
    for _ in range(tries):
        if len(out) >= want or not rows:
            break
        i = rng.choice(rows)
        j = rng.randint(max(cols[0], 0), max(min(cols[1], W) - 1, 0))
        i0, j0 = i - k // 2, j - k // 2
        i1, j1 = i0 + k - 1, j0 + k - 1
        if i0 < 0 or j0 < 0 or i1 >= H or j1 >= W:
            continue
        t = tex[i0:i1 + 1, j0:j1 + 1]
        if t.min() < 0 or t.max() != t.min():
            continue
        a = A[i0:i1 + 1, j0:j1 + 1]
        cov = a.mean()
        if not (cov_lo <= cov <= cov_hi) or not a.any():
            continue
        if med is not None and np.linalg.norm(rgba[i0:i1 + 1, j0:j1 + 1][a][:, :3].mean(axis=0) - med) > 55:
            continue
        corners = [(i0, j0), (i1, j0), (i1, j1), (i0, j1)]  # bl, tl, tr, br
        out.append((int(t[0, 0]), [tuple(map(float, uv[ci, cj])) for ci, cj in corners]))
    return out


def _lumps(rng):
    waves = [(rng.randint(2, 4), rng.randint(1, 3), rng.uniform(0, 6.3), rng.uniform(0, 6.3), rng.uniform(0.5, 1.0))
             for _ in range(3)]
    norm = sum(w[4] for w in waves)

    def f(theta, t):
        return sum(a * math.sin(fq * theta + p) * math.sin(gq * math.pi * t + q) for fq, gq, p, q, a in waves) / norm
    return f


def _crown(bld, rng, cv, to3d, axis_s, axis_depth, y0, y1, profile, core_wins, edge_wins, kind, card_scale):
    """Lumpy textured crown volume (radius profile(t), t = 0 bottom .. 1 top) with fringe
    cards cut from the sprite's silhouette edge."""
    if not core_wins:
        return
    lump = _lumps(rng)
    rings, segs = 7, 11
    grid = []
    for r_i in range(rings + 1):
        t = 0.04 + 0.92 * r_i / rings
        row = []
        for s_i in range(segs + 1):
            th = 2 * math.pi * s_i / segs
            l = lump(th, t)
            rad = profile(t) * (0.9 + 0.14 * l)
            y = y0 + t * (y1 - y0) + 0.06 * (y1 - y0) * l
            p = to3d(axis_s + rad * math.cos(th), y, axis_depth + rad * math.sin(th))
            shade = (0.5 + 0.5 * t) * (0.86 + 0.22 * l)
            row.append((p, min(shade, 1.0), th, t, rad))
        grid.append(row)
    centre = np.array(to3d(axis_s, (y0 + y1) / 2, axis_depth))

    def put(pts, uvs, shades):
        n = np.cross(np.array(pts[1]) - pts[0], np.array(pts[2]) - pts[0])
        mid = np.mean(np.array(pts), axis=0)
        if np.dot(n, mid - centre) < 0:
            pts, uvs, shades = pts[::-1], uvs[::-1], shades[::-1]
        ti, _ = core_wins[0]
        # Smooth normals (from the crown centre, flattened vertically): a rounded volume
        # under the ray-traced sun instead of facets.
        nrms = []
        for p in pts:
            d = np.array(p) - centre
            d[1] *= 0.6
            nrms.append(tuple(d / (np.linalg.norm(d) or 1.0)))
        bld.polys.append((pts, uvs, _mat(cv["textures"][ti], 5, True), shades, [1.0] * len(pts), nrms))

    for r_i in range(rings):
        for s_i in range(segs):
            ti, w = core_wins[rng.randrange(len(core_wins))]
            bl, tl, tr, br = w if (r_i + s_i) % 2 == 0 else [w[3], w[2], w[1], w[0]]
            q = [grid[r_i][s_i], grid[r_i + 1][s_i], grid[r_i + 1][s_i + 1], grid[r_i][s_i + 1]]
            put([c[0] for c in q], [bl, tl, tr, br], [c[1] for c in q])
    # caps
    for cap_row, cap_t in ((0, 0.0), (rings, 1.0)):
        pole = to3d(axis_s, y0 + cap_t * (y1 - y0) + (0.03 if cap_t else -0.02) * (y1 - y0), axis_depth)
        ti, w = core_wins[0]
        uc = tuple((np.array(w[0]) + np.array(w[2])) / 2)
        for s_i in range(segs):
            a, b = grid[cap_row][s_i], grid[cap_row][s_i + 1]
            put([pole, a[0], b[0]], [uc, w[1], w[2]], [0.45 if cap_t == 0 else 1.0, a[1], b[1]])

    # Fringe cards on the surface, cut from the silhouette edge of the sprite crown.
    if not edge_wins:
        return
    r_avg = sum(profile(t / 8) for t in range(9)) / 9
    n_cards = int(min(80, max(20, 15 * (r_avg / UNITS) ** 1.2 * max(1.0, (y1 - y0) / (2 * r_avg + 1)) ** 0.5)))
    for c in range(n_cards):
        t = rng.uniform(0.15, 0.97)
        th = rng.random() * 2 * math.pi
        rad = profile(t) * (0.92 + 0.14 * lump(th, t))
        y = y0 + t * (y1 - y0)
        p = np.array(to3d(axis_s + rad * math.cos(th), y, axis_depth + rad * math.sin(th)))
        nrm = p - np.array(to3d(axis_s, y, axis_depth))
        nrm[1] += rad * (t - 0.4) * 0.8
        nrm /= np.linalg.norm(nrm) or 1.0
        nrm = nrm + np.array([rng.uniform(-0.5, 0.5), rng.uniform(-0.3, 0.3), rng.uniform(-0.5, 0.5)])
        nrm /= np.linalg.norm(nrm)
        up = np.array([0.0, 1.0, 0.0])
        u_dir = np.cross(up, nrm)
        if np.linalg.norm(u_dir) < 1e-3:
            u_dir = np.array([1.0, 0.0, 0.0])
        u_dir /= np.linalg.norm(u_dir)
        v_dir = np.cross(nrm, u_dir)
        if kind == "pine":
            v_dir = v_dir * 0.8 - nrm * 0.4
            v_dir /= np.linalg.norm(v_dir)
        size = r_avg * card_scale * rng.uniform(0.8, 1.2)
        ti, w = edge_wins[rng.randrange(len(edge_wins))]
        shade = min(1.0, (0.55 + 0.5 * t) * 1.05)
        bld.card(tuple(p + nrm * size * 0.15), u_dir, v_dir, size, w, _mat(cv["textures"][ti], 6, True), shade, rng)


def build_tree(blocks, mats, kind, seed=0):
    cv = sprite_canvas(blocks, mats)
    if cv is None:
        return None
    an = analyse(cv)
    if an is None:
        return None
    rng = random.Random(seed)
    bld = Builder()
    h = cv["h"]
    res = cv["res"]

    def to3d(s, y, depth=0.0):
        # s along the sprite plane, depth across it (the plane normal is h x up)
        nrm = np.cross(h, [0.0, 1.0, 0.0])
        return tuple(h * s + np.array([0.0, y, 0.0]) + nrm * depth)

    axis_s, _ = _canvas_pos(cv, 0, an["centre"])
    crown_rows = sorted(an["radius"].keys())
    y_crown0 = _canvas_pos(cv, crown_rows[0], 0)[1]
    y_top = _canvas_pos(cv, crown_rows[-1], 0)[1]
    r_max = max(an["radius"].values()) * res

    # Trunk: centre line of the sprite's trunk, continued into the lower crown.
    if an["has_trunk"] and kind != "bush":
        tex_i = cv["tex"][an["trunk"][0][0], int(an["trunk"][0][1])]
        tex = cv["textures"][tex_i]
        pts, radii = [], []
        step = max(1, len(an["trunk"]) // 6)
        for k in range(0, len(an["trunk"]), step):
            i, c, half = an["trunk"][k]
            s, y = _canvas_pos(cv, i, c)
            pts.append(to3d(s, y))
            radii.append(max(half * res * 0.9, 8.0))
        i, c, half = an["trunk"][-1]
        s, y = _canvas_pos(cv, i, c)
        y_in = y + 0.45 * (y_top - y_crown0)
        pts.append(to3d(axis_s + (s - axis_s) * 0.3, y_in))
        radii.append(radii[-1] * 0.55)
        _tube(bld, pts, radii, _mat(tex, 5, True), _trunk_uv(cv, an))
        # A few branches from the crown base into the crown.
        for b in range(4 if kind == "tree" else 0):
            ang = 2 * math.pi * (b + rng.random() * 0.5) / 4
            y0 = y + (y_in - y) * rng.uniform(0.0, 0.5)
            yi = (y0 - y_crown0) / max(y_top - y_crown0, 1.0)
            reach = 0.55 * r_max
            end = (axis_s + math.cos(ang) * reach, y0 + 0.3 * (y_top - y_crown0), math.sin(ang) * reach)
            p0 = to3d(axis_s, y0)
            p1 = to3d(end[0], end[1], end[2])
            _tube(bld, [p0, tuple((np.array(p0) + np.array(p1)) / 2), p1],
                  [radii[-1] * 0.7, radii[-1] * 0.5, radii[-1] * 0.25], _mat(tex, 5, True),
                  _trunk_uv(cv, an), sides=5, shade_bottom=0.7)

    # Crown: lumpy textured volume following the sprite's crown profile + fringe cards.
    k_core = max(4, int(0.22 * an["max_w"]))
    med = _foliage_colour(cv, crown_rows)
    cols = (int(an["centre"] - an["max_w"] / 2), int(an["centre"] + an["max_w"] / 2) + 1)
    upper = crown_rows[len(crown_rows) // 4:]
    core_wins = _find_windows(cv, upper, cols, k_core, med, 1.0, 1.0, rng, 3)
    if not core_wins:
        core_wins = _find_windows(cv, upper, cols, k_core, med, 0.9, 1.0, rng, 3)
    edge_wins = _find_windows(cv, upper, cols, max(4, int(0.35 * an["max_w"])), med, 0.35, 0.8, rng, 6)
    rows_sorted = crown_rows

    def profile(t):
        i = rows_sorted[min(int(t * (len(rows_sorted) - 1)), len(rows_sorted) - 1)]
        return an["radius"][i] * res * 0.88

    _crown(bld, rng, cv, to3d, axis_s, 0.0, y_crown0, y_top, profile, core_wins, edge_wins, kind, 0.7)
    return bld.polys


def build_palm(blocks, mats, seed=0):
    cv = sprite_canvas(blocks, mats)
    if cv is None:
        return None
    an = analyse(cv)
    if an is None or not an["has_trunk"]:
        return build_tree(blocks, mats, "tree", seed)
    rng = random.Random(seed)
    bld = Builder()
    h, res = cv["h"], cv["res"]
    nrm = np.cross(h, [0.0, 1.0, 0.0])

    def to3d(s, y, depth=0.0):
        return tuple(h * s + np.array([0.0, y, 0.0]) + nrm * depth)

    # Trunk along the sprite's (leaning) centre line.
    tex_i = cv["tex"][an["trunk"][0][0], int(an["trunk"][0][1])]
    tex = cv["textures"][tex_i]
    pts, radii = [], []
    step = max(1, len(an["trunk"]) // 10)
    for k in list(range(0, len(an["trunk"]), step)) + [len(an["trunk"]) - 1]:
        i, c, half = an["trunk"][k]
        s, y = _canvas_pos(cv, i, c)
        pts.append(to3d(s, y))
        radii.append(max(half * res * 0.85, 8.0))
    _tube(bld, pts, radii, _mat(tex, 5, True), _trunk_uv(cv, an), sides=7, shade_bottom=0.6)
    top = np.array(pts[-1])

    # Fronds: arched strips from the crown top, textured with half-crown windows.
    crown_rows = sorted(an["radius"].keys())
    i_mid = crown_rows[len(crown_rows) // 2]
    r_max = max(an["radius"].values()) * res
    n_fronds = 8
    for k in range(n_fronds):
        phi = 2 * math.pi * (k + rng.uniform(-0.2, 0.2)) / n_fronds
        side = 1 if k % 2 == 0 else -1  # left or right half of the sprite crown
        j_c = int(an["centre"])
        j_far = int(an["centre"] + side * an["radius"][i_mid] * 0.95)
        i_lo = crown_rows[0]
        i_hi = crown_rows[-1]
        length = r_max * rng.uniform(0.9, 1.15)
        width = (i_hi - i_lo) * res * 0.55
        segs = 5
        out = np.array([math.cos(phi), 0.0, math.sin(phi)])
        tang = np.array([-math.sin(phi), 0.0, math.cos(phi)])
        prev = None
        for sgi in range(segs + 1):
            t = sgi / segs
            elev = math.radians(35 - 85 * t * t)
            p = top + out * length * t * math.cos(elev * 0.5) + np.array([0.0, length * 0.35 * math.sin(math.pi * t * 0.8) - length * 0.25 * t * t, 0.0])
            w = width * (1.0 - 0.7 * t) * 0.5
            j = int(j_c + (j_far - j_c) * t)
            j = min(max(j, 0), cv["W"] - 1)
            uv_a = cv["uv"][i_hi, j] if cv["uv"][i_hi, j][0] >= 0 else cv["uv"][i_mid, j]
            uv_b = cv["uv"][i_lo, j] if cv["uv"][i_lo, j][0] >= 0 else cv["uv"][i_mid, j]
            cur = (tuple(p - tang * w), tuple(p + tang * w), tuple(map(float, uv_a)), tuple(map(float, uv_b)))
            if prev is not None:
                ptex = cv["textures"][cv["tex"][i_mid, int(an["centre"])]]
                pts4 = [prev[0], cur[0], cur[1], prev[1]]
                uvs4 = [prev[2], cur[2], cur[3], prev[3]]
                bld.quad(pts4, uvs4, _mat(ptex, 6, True), 0.65 + 0.35 * t, double=True)
            prev = cur
    return bld.polys


def build_strip(blocks, mats, seed=0):
    """Forest / jungle strip: a row of crowns along the strip's skyline."""
    cv = sprite_canvas(blocks, mats)
    if cv is None:
        return None
    A = cv["rgba"][..., 3] > 0
    H, W, res = cv["H"], cv["W"], cv["res"]
    rng = random.Random(seed)
    bld = Builder()
    h = cv["h"]
    nrm = np.cross(h, [0.0, 1.0, 0.0])
    tops = [int(np.nonzero(A[:, j])[0].max()) if A[:, j].any() else -1 for j in range(W)]
    bottoms = [int(np.nonzero(A[:, j])[0].min()) if A[:, j].any() else -1 for j in range(W)]
    spacing = int(max(3.5 * UNITS / res, 6))
    nrm_plane = np.cross(h, [0.0, 1.0, 0.0])

    def to3d(s_, y_, depth=0.0):
        return tuple(h * s_ + np.array([0.0, y_, 0.0]) + nrm_plane * depth)

    all_rows = range(H)
    j = rng.randint(0, spacing // 2)
    while j < W:
        if tops[j] > 0:
            top_y = cv["y0"] + tops[j] * res
            bot_y = cv["y0"] + max(bottoms[j], 0) * res
            hgt = top_y - bot_y
            r = min(hgt * 0.5, spacing * res * 0.85)
            s_ = cv["s0"] + j * res
            depth = rng.uniform(-1.5, 1.5) * UNITS
            cols = (max(j - spacing, 0), min(j + spacing, W))
            rows = [i for i in all_rows if A[i, cols[0]:cols[1]].any()]
            med = _foliage_colour(cv, rows, cols)
            k_core = max(4, int(0.5 * r / res))
            core_wins = _find_windows(cv, rows, cols, k_core, med, 1.0, 1.0, rng, 3) or \
                _find_windows(cv, rows, cols, k_core, med, 0.9, 1.0, rng, 3)
            edge_wins = _find_windows(cv, rows, cols, max(4, int(0.7 * r / res)), med, 0.35, 0.8, rng, 4)
            y0 = bot_y  # the original strips are foliage down to the ground

            def profile(t, r=r):
                return r * max(0.25, math.sin(math.pi * min(max(t, 0.0), 1.0)) ** 0.7)

            _crown(bld, rng, cv, to3d, s_, depth, y0, top_y, profile, core_wins, edge_wins, "tree", 0.6)
        j += spacing + rng.randint(-spacing // 4, spacing // 4)
    return bld.polys


def build(blocks, mats, kind, seed=0):
    if kind == "palm":
        return build_palm(blocks, mats, seed)
    if kind == "strip":
        return build_strip(blocks, mats, seed)
    return build_tree(blocks, mats, kind, seed)
