"""3D vegetation built from the original sprites (trees, palms, pines, bushes, forest strips).

The original draws plants as crossed textured quads (the "sprites"). classify() recognises them
by their shape and texels (below). Every generated part is textured with the sprite's own texels
(and so with the HD pack too):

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

# ---------------------------------------------------------------------------------------------
# Plants recognised by their shape and texels
#
# A plant is one block whose faces are all see-through, drawn on one or two upright planes, whose
# coloured texels are mostly green (snow and shadow are grey). Two planes that cross are a plant
# drawn as crossed cards; one plane is a forest strip when it is a row of crowns standing on the
# ground. The kind comes from the silhouette of the front card (canvas()): a bush is wider than
# tall without a bare trunk, a pine narrows to a point, a palm carries its crown on a tall bare
# trunk or has a crown of thin fronds, anything else is a tree. The thresholds are this project's
# design values (the rules' measures), not values of the game's files.

ALPHA_PATTERN = 6          # see-through (alpha-tested) atlas faces
FOLIAGE_CHROMA = 16        # a texel is coloured when its channels are at least this many levels apart
FOLIAGE_COLOURED = 0.1     # a plant has at least this share of coloured opaque texels ...
FOLIAGE_GREEN = 0.45       # ... and green is the strongest channel in at least this share of them
CROWN_FILL = 0.6           # crossed cards: the widest rows are covered at least this much between their
                           # outer edges (a cactus's arms leave them mostly see-through)
STRIP_HEIGHT = 8.0         # m: a forest strip is at least this tall,
STRIP_WIDE = 1.1           # at least this many times as wide as tall,
STRIP_GROUND = 0.6         # its lowest tenth covered at least this much (foliage down to the ground)
STRIP_SKYLINE = 0.9        # and its row at 90 % of the height covered for at most this share of its
                           # widest row (the gaps between crowns, not the straight top of a picture)
CONE_TOP = 0.25            # a pine: at 90 % of its height at most this share of its widest row, which
                           # is in its lower half
PALM_CROWN = 0.5           # a palm: its crown starts above this share of its height (a tall bare trunk)
PALM_FRONDS = 0.2          # or this share of the opaque pixels of its upper half lies on the outline
                           # (a crown of thin fronds)
SNOW_SHARE = 0.2           # snowy: this share of the opaque texels lighter than most (above the 60th
                           # percentile) and nearly colourless (saturation below 0.15)


def _planes(blocks):
    """The planes of the object's faces: [(unit normal, offset, [face corner arrays])], the
    normal's largest component positive; faces whose normals agree within 0.999 and whose offsets
    within 3 units share a plane."""
    groups = []
    for b in blocks:
        bp = np.array(b.position, float)
        for f in b.faces:
            P = np.array([np.array(b.vertices[i], float) + bp for i in f.indices])
            n = np.array(f.normal, float)
            ln = np.linalg.norm(n)
            if ln < 1e-6:
                n = np.cross(P[1] - P[0], P[2] - P[0])
                ln = np.linalg.norm(n) or 1.0
            n = n / ln
            if n[int(np.argmax(np.abs(n)))] < 0:
                n = -n
            d = float(np.dot(n, P.mean(axis=0)))
            for g in groups:
                if abs(np.dot(g[0], n)) > 0.999 and abs(g[1] - d) < 3.0:
                    g[2].append(P)
                    break
            else:
                groups.append([n, d, [P]])
    return groups


def _crossing(planes):
    """Two upright planes that cross within each other's horizontal extent."""
    (na, da, Pa), (nb, db, Pb) = planes
    M = np.array([[na[0], na[2]], [nb[0], nb[2]]])
    if abs(np.linalg.det(M)) <= 1e-6:
        return False  # parallel
    x, z = np.linalg.solve(M, [da, db])
    for n, P in ((na, Pa), (nb, Pb)):
        u = np.array([-n[2], 0.0, n[0]])
        s = np.concatenate([p @ u for p in P])
        if not s.min() - 1.0 <= float(np.dot([x, 0.0, z], u)) <= s.max() + 1.0:
            return False
    return True


def _foliage(cv):
    """The opaque texels are a plant's: enough of them coloured, and green the strongest channel
    in most of the coloured ones."""
    A = cv["rgba"][..., 3] > 0
    rgb = cv["rgba"][..., :3][A].astype(np.int32)
    if not len(rgb):
        return False
    coloured = rgb.max(axis=1) - rgb.min(axis=1) >= FOLIAGE_CHROMA
    if coloured.mean() < FOLIAGE_COLOURED:
        return False
    c = rgb[coloured]
    return float(((c[:, 1] >= c[:, 0]) & (c[:, 1] >= c[:, 2])).mean()) >= FOLIAGE_GREEN


def _outline(A):
    """Opaque pixels with a see-through 4-neighbour (outside the canvas counts as opaque)."""
    P = np.pad(A, 1, constant_values=True)
    inner = P[:-2, 1:-1] & P[2:, 1:-1] & P[1:-1, :-2] & P[1:-1, 2:]
    return A & ~inner


def silhouette(cv):
    """Measures of the canvas's silhouette (rows grow upwards), from each row's span (its outer
    edges) and covered pixels: w and h, its width and height (m); crown_fill, the covered share of
    the spans of the rows at least 70 % as wide as the widest; base, the median span of the lowest
    tenth over the widest; ground, the covered share of the lowest tenth of the bounding box; top
    and skyline, the span and the covered pixels of the row at 90 % of the height over the widest
    span; widest, the height of the widest row; crown, where analyse() starts the crown; fronds,
    the share of the upper half's opaque pixels on the outline. Heights are shares of h. None for
    fewer than 4 rows."""
    A = cv["rgba"][..., 3] > 0
    rows = [np.nonzero(A[i])[0] for i in range(cv["H"])]
    filled = [i for i, J in enumerate(rows) if len(J)]
    if len(filled) < 4:
        return None
    bottom, top = filled[0], filled[-1]
    hgt = top - bottom + 1
    span = np.array([(J[-1] - J[0] + 1) if len(J) else 0 for J in rows], float)
    cov = np.array([len(J) for J in rows], float)
    widest = span.max()
    j0 = min(int(rows[i][0]) for i in filled)
    j1 = max(int(rows[i][-1]) for i in filled)
    box = A[bottom:top + 1, j0:j1 + 1]
    wide = span >= 0.7 * widest
    upper = np.zeros_like(A)
    upper[bottom + hgt // 2:top + 1] = True
    an = analyse(cv)
    row90 = bottom + int(0.9 * (hgt - 1))
    return {"w": (j1 - j0 + 1) * cv["res"] / UNITS, "h": hgt * cv["res"] / UNITS,
            "crown_fill": float(cov[wide].sum() / span[wide].sum()),
            "base": float(np.median(span[bottom:bottom + max(2, (top - bottom) // 10)]) / widest),
            "ground": float(box[:max(1, hgt // 10)].mean()),
            "top": float(span[row90] / widest), "skyline": float(cov[row90] / widest),
            "widest": float((int(np.argmax(span)) - bottom) / hgt),
            "crown": float((an["crown_start"] - an["bottom"]) / hgt) if an else 0.0,
            "fronds": float((_outline(A) & upper).sum() / max((A & upper).sum(), 1))}


def classify(blocks, mats):
    """Plant kind of an object (tree, pine, palm, bush, strip) from its shape and texels, or None
    (see the rules above). Each builder still checks the sprite and returns None when it does not
    fit."""
    if len(blocks) != 1 or not blocks[0].faces:
        return None
    if not all(mats.lookup(f.material, f.colour)[0] == ALPHA_PATTERN for f in blocks[0].faces):
        return None
    planes = _planes(blocks)
    if not 1 <= len(planes) <= 2 or any(abs(n[1]) >= 0.3 for n, _, _ in planes):
        return None
    if len(planes) == 2 and not _crossing(planes):
        return None
    cv = canvas(blocks, mats)
    if cv is None or not _foliage(cv):
        return None
    s = silhouette(cv)
    if s is None:
        return None
    if len(planes) == 1:
        if s["h"] >= STRIP_HEIGHT and s["w"] >= STRIP_WIDE * s["h"] and s["ground"] >= STRIP_GROUND and \
                s["skyline"] <= STRIP_SKYLINE:
            return "strip"
        return None
    if s["crown_fill"] < CROWN_FILL:
        return None
    if s["w"] > s["h"] and s["base"] >= 1.0 / 3.0:
        return "bush"
    if s["top"] <= CONE_TOP and s["widest"] <= 0.5:
        return "pine"
    if s["crown"] >= PALM_CROWN or s["fronds"] >= PALM_FRONDS:
        return "palm"
    return "tree"


def snowy(cv):
    """Snow on the plant: many of its lighter texels are nearly colourless."""
    A = cv["rgba"][..., 3] > 0
    rgb = cv["rgba"][..., :3][A].astype(np.float64)
    if not len(rgb):
        return False
    mx, mn = rgb.max(axis=1), rgb.min(axis=1)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    return float(((mx > np.percentile(mx, 60)) & (sat < 0.15)).mean()) >= SNOW_SHARE


def canvas(blocks, mats, res=8.0):
    """Vectorised sprite_canvas: the front plane of the sprite rasterised in object space (res
    units per pixel): rgba, original uv and texture index per pixel."""
    faces = [(b, f) for b in blocks for f in b.faces]
    if not faces:
        return None
    n = np.array(faces[0][1].normal, float)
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
    pal = np.array(mats.pal, np.uint8).reshape(-1, 3)
    mlb = np.frombuffer(mats.mlb, np.uint8)
    jj, ii = np.meshgrid(np.arange(W), np.arange(H))
    px, py = s0 + (jj + 0.5) * res, y0 + (ii + 0.5) * res
    for P, UV, mat in front:
        ti = len(textures)
        textures.append(Texture(mats, mat))
        tx = textures[ti]
        q = [(float(np.dot(p, h)), p[1]) for p in P]
        for t in range(1, len(q) - 1):
            a, b, c = q[0], q[t], q[t + 1]
            ua, ub, uc = np.array(UV[0], float), np.array(UV[t], float), np.array(UV[t + 1], float)
            det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if abs(det) < 1e-9:
                continue
            j0 = max(int((min(a[0], b[0], c[0]) - s0) / res), 0)
            j1 = min(int((max(a[0], b[0], c[0]) - s0) / res) + 1, W)
            i0 = max(int((min(a[1], b[1], c[1]) - y0) / res), 0)
            i1 = min(int((max(a[1], b[1], c[1]) - y0) / res) + 1, H)
            X, Yp = px[i0:i1, j0:j1], py[i0:i1, j0:j1]
            l1 = ((X - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (Yp - a[1])) / det
            l2 = ((b[0] - a[0]) * (Yp - a[1]) - (X - a[0]) * (b[1] - a[1])) / det
            inside = (l1 >= -1e-6) & (l2 >= -1e-6) & (l1 + l2 <= 1 + 1e-6)
            if not inside.any():
                continue
            u = ua[0] + (ub[0] - ua[0]) * l1 + (uc[0] - ua[0]) * l2
            v = ua[1] + (ub[1] - ua[1]) * l1 + (uc[1] - ua[1]) * l2
            ui = np.clip((u * tx.w / 256.0).astype(int), 0, tx.w - 1)
            vi = np.clip((v * tx.h / 256.0).astype(int), 0, tx.h - 1)
            addr = tx.base + vi * 256 + ui
            k = np.where(addr < len(mlb), mlb[np.minimum(addr, len(mlb) - 1)], 0)
            sub_rgba = rgba[i0:i1, j0:j1]
            opaque_new = k != 0
            # keep an opaque texel of an overlapping quad
            write = inside & (opaque_new | (sub_rgba[..., 3] == 0))
            col = np.zeros(k.shape + (4,), np.uint8)
            col[..., :3] = pal[k]
            col[..., 3] = np.where(opaque_new, 255, 0)
            sub_rgba[write] = col[write]
            uvs[i0:i1, j0:j1][write] = np.stack([u, v], -1)[write]
            tex[i0:i1, j0:j1][write] = ti
    return {"rgba": rgba, "uv": uvs, "tex": tex, "textures": textures, "h": h, "s0": s0, "y0": y0,
            "res": res, "W": W, "H": H}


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
        # Repeated path points (a palm trunk whose last sample repeats, on MAP5) gave d = 0 and NaN rings.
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
