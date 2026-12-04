"""Ground fill: closes the void around and inside a Screamer track (export_track.py hook).

The original tracks are a ribbon of road with a strip of terrain on each side; large areas have
no ground at all (hairpin infields, valleys below the guard rail, the land or sea beyond the
last strip, the bay under MAP5's bridge). The original hid them behind flat tree-line sprites,
walls and a short draw distance, and showed the bottom rows of the sky panorama there (green on
MAP1-3, sea blue on MAP5, sand on MAP6). With 3D trees, a 2.6 m chase camera and kilometres of
view, that "ground at infinity" showed beside the road as flat colour: the user's "verde o
azzurro dell'infinito".

The fill is a heightfield of ~7 m cells (a whole number per texture tile) under the geometry:
  - floor per cell = the lowest geometry there: sampled heights of upward faces plus the lowest
    corner of walls and cliffs, so a building or a cliff pulls its cells down to the street or
    the valley floor; occupied cells get fill 0.25 m under their floor, so a crack between two
    pieces shows ground (their own lowest material: asphalt under asphalt), not the sky;
  - empty cells: level interpolated between the "ground material" surfaces (scenery, not
    strip-shaped, >= 3 % of the upward area: a bridge deck, a kerb or a roof never sets the
    ground) with a pull-push pyramid, so a valley slopes from the verge down to its far side
    and an infield ringed by road stays flat; capped so it never rises faster than 1:2 away from
    any geometry (it cannot climb over a road edge); material of the nearest ground surface;
  - sea tracks (blue panorama bottom): open ground > 40 m from any ground, or at the level of the
    blue ground material, is sea, textured with that material's open-water rows;
  - empty cells far from geometry merge into one quad per texture tile (their edges carry the
    fine vertices of fine neighbours: no T-junctions); a flat ring (the material's average
    colour, the panorama's own colour for the sea) runs from the grid border out to the fog.
Texture borders (kerbs, dark edges) are trimmed so the tiling draws no lines.
"""

import math
import os
import pickle

import numpy as np

# Shape and look of open ground (GPU turn): see build().
ELEVATED = 3.0        # m: an occupied cell this far above the interpolated ground is a structure
FAR_MAT = 45.0        # m from geometry beyond which open ground takes the horizon material
# The far ring rises to its outer edge by FAR_RING x tan(0.25 deg): a ring flat at the border level
# ends under the horizon of any camera above it (a thin band of sky under the horizon); raised, it
# meets the horizon from cameras up to ~11 m above the border, as an endless plane would.
RING_RISE = 11.0      # m

CELL_TARGET = 7.0     # m, height grid (rounded so a whole number of cells spans one texture tile)
MARGIN = 200.0        # m of fill grid around the track geometry
UNDER = 0.25          # m below the floor of occupied cells
FAR_RING = 2600.0     # m from the grid border (far plane 3000 m)
COARSE_DIST = 40.0    # m from geometry beyond which empty cells merge into tile-sized quads
# Optional clip (tools/track_builder.py sets it for the open layouts of a coast-to-coast course):
# KEEP(cx, cz) -> bool array of the cells to fill (cell centres in metres); cells under the
# track's own geometry are always filled. A course leg is placed next to other legs: its fill
# must stop at its own seams and not spread over the neighbours' ground (their road may run lower
# than this leg's interpolated ground). FAR_RING <= 0 leaves the far ring out.
KEEP = None
# Optional with KEEP: SINK(cx, cz) -> metres to lower each open cell (a course leg's fill reaching
# past the halfway line to a neighbouring leg's road dives under that leg's fill: the two fills
# overlap there instead of leaving a strip of no ground between them).
SINK = None
# With KEEP, the far ring only where FAR_KEEP(x, z) -> bool array says the ground is this leg's,
# lowered by FAR_SINK(x, z) metres past the halfway lines like the fill (tools/track_builder.py
# LegFillClip.ring_keep / ring_sink; None: no ring, as round 3). The ring is cut into pieces that
# grow with the distance (RING_CUTS) and are halved where their corners disagree, down to
# RING_MIN_PIECE; a piece is kept when all its corners and its centre are the leg's.
FAR_KEEP = None
FAR_SINK = None
RING_CUTS = (0.0, 50.0, 150.0, 350.0, 750.0, 1500.0)  # m out from the grid border, then FAR_RING
RING_MIN_PIECE = 25.0  # m


def _clipped_ring(nx, nz, vtx, cell_mat, flat, put, R):
    """A course leg's far ring: the tracks' ring (each border edge straight out, rising by
    RING_RISE at R; corners filled), cut radially into pieces kept only where FAR_KEEP says the
    ground is this leg's (out to the halfway lines to the neighbours' roads and a little past
    them, sinking there by FAR_SINK under the neighbour's ring, as the fill does). Pieces
    straddling the boundary are halved until RING_MIN_PIECE. Returns the number of pieces."""
    cuts = [d for d in RING_CUTS if d < R] + [R]
    rise = lambda d: RING_RISE * d / R
    # Strip pieces: ("s", pa, pb, ox, oz, d0, d1, k): border edge pa-pb pushed out along (ox, oz).
    work = []
    for i in range(nx):
        for j, sz, cj in ((0, -1, 0), (nz, 1, nz - 1)):
            k = int(cell_mat[i, cj])
            for d0, d1 in zip(cuts[:-1], cuts[1:]):
                work.append(("s", vtx(i, j), vtx(i + 1, j), 0.0, float(sz), d0, d1, k))
    for j in range(nz):
        for i, sx, ci in ((0, -1, 0), (nx, 1, nx - 1)):
            k = int(cell_mat[ci, j])
            for d0, d1 in zip(cuts[:-1], cuts[1:]):
                work.append(("s", vtx(i, j), vtx(i, j + 1), float(sx), 0.0, d0, d1, k))
    # Corner pieces: ("c", p, sx, sz, a0, a1, b0, b1, k), heights rising with max(dx, dz).
    for (i, j, sx, sz) in ((0, 0, -1, -1), (nx, 0, 1, -1), (0, nz, -1, 1), (nx, nz, 1, 1)):
        k = int(cell_mat[min(i, nx - 1), min(j, nz - 1)])
        for a0, a1 in zip(cuts[:-1], cuts[1:]):
            for b0, b1 in zip(cuts[:-1], cuts[1:]):
                work.append(("c", vtx(i, j), float(sx), float(sz), a0, a1, b0, b1, k))

    def corners(w):
        """The piece's four corners and, for each, the border vertex it rises from."""
        if w[0] == "s":
            _, pa, pb, ox, oz, d0, d1, _k = w
            pts = [(pa[0] + ox * d0, pa[1] + rise(d0), pa[2] + oz * d0), (pb[0] + ox * d0, pb[1] + rise(d0), pb[2] + oz * d0),
                   (pb[0] + ox * d1, pb[1] + rise(d1), pb[2] + oz * d1), (pa[0] + ox * d1, pa[1] + rise(d1), pa[2] + oz * d1)]
            refs = [pa, pb, pb, pa]
        else:
            _, p, sx, sz, a0, a1, b0, b1, _k = w
            pts = [(p[0] + sx * a, p[1] + rise(max(a, b)), p[2] + sz * b) for a, b in ((a0, b0), (a1, b0), (a1, b1), (a0, b1))]
            refs = [p] * 4
        return pts, refs

    kept = []
    while work:
        geo = [corners(w) for w in work]
        xs = np.array([[q[0] for q in ps] + [sum(q[0] for q in ps) / 4.0] for ps, _r in geo])
        zs = np.array([[q[2] for q in ps] + [sum(q[2] for q in ps) / 4.0] for ps, _r in geo])
        ok = np.asarray(FAR_KEEP(xs, zs), bool)
        nxt = []
        for w, g, o in zip(work, geo, ok):
            if o.all():
                kept.append((g, w[-1]))
            elif o.any():
                if w[0] == "s":
                    d0, d1 = w[5], w[6]
                    if d1 - d0 > RING_MIN_PIECE:
                        m = 0.5 * (d0 + d1)
                        nxt += [w[:5] + (d0, m, w[7]), w[:5] + (m, d1, w[7])]
                else:
                    a0, a1, b0, b1 = w[4:8]
                    if max(a1 - a0, b1 - b0) > RING_MIN_PIECE:
                        am, bm = 0.5 * (a0 + a1), 0.5 * (b0 + b1)
                        for aa, bb in (((a0, am), (b0, bm)), ((am, a1), (b0, bm)), ((a0, am), (bm, b1)), ((am, a1), (bm, b1))):
                            nxt.append(w[:4] + (aa[0], aa[1], bb[0], bb[1], w[8]))
        work = nxt
    if kept and FAR_SINK is not None:
        # Past the halfway line the ring dives like the fill, relative to the border vertex it
        # starts from (the fill already lowered that one).
        q = np.array([[p[0], p[2]] for (ps, _r), _k in kept for p in ps])
        r = np.array([[p[0], p[2]] for (_p, rs), _k in kept for p in rs])
        sq = np.maximum(np.asarray(FAR_SINK(q[:, 0], q[:, 1]), float), 0.0)
        sr = np.maximum(np.asarray(FAR_SINK(r[:, 0], r[:, 1]), float), 0.0)
        drop = np.maximum(sq - sr, 0.0).reshape(-1, 4)
    else:
        drop = np.zeros((len(kept), 4))
    for ((ps, _r), k), dd in zip(kept, drop):
        put([(p[0], p[1] - float(d), p[2]) for p, d in zip(ps, dd)], [(0.0, 0.0)] * 4, flat(k))
    return len(kept)


def _tile_size(tris_p, tris_uv, sel):
    """Metres per texture repeat of a material: world area over uv area (uv 0..255 = full)."""
    if not sel.any():
        return 10.0
    a, b, c = tris_p[sel, 0], tris_p[sel, 1], tris_p[sel, 2]
    wa = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    ua, ub, uc = tris_uv[sel, 0], tris_uv[sel, 1], tris_uv[sel, 2]
    uva = 0.5 * np.abs((ub - ua)[:, 0] * (uc - ua)[:, 1] - (ub - ua)[:, 1] * (uc - ua)[:, 0])
    ok = (uva > 1.0) & (wa > 1e-4)
    if not ok.any():
        return 10.0
    return float(np.median(np.sqrt(wa[ok] / (uva[ok] / 65536.0))))


def _avg_colour(mats, base, size):
    """Average RGB of a material's texels (original palette)."""
    w, h = (size & 0xFFFF) + 1, (size >> 16) + 1
    mlb, pal = mats.mlb, mats.pal
    acc, n = [0, 0, 0], 0
    for v in range(0, h, max(1, h // 24)):
        for u in range(0, w, max(1, w // 24)):
            a = base + v * 256 + u
            if 0 <= a < len(mlb):
                k = mlb[a]
                if k == 0:
                    continue
                for c in range(3):
                    acc[c] += pal[k * 3 + c]
                n += 1
    return tuple(int(x / max(n, 1)) for x in acc)


def _interior(mats, base, size):
    """uv range (0..256 units) of a material without its borders: many terrain textures carry a
    kerb or a dark edge on one or two sides (MAP1's verge grass has grey kerbs left and right),
    which tiled across the fill drew lines. Border columns / rows differ from the texture's
    median colour; they are trimmed from the edges inwards (at most a quarter per side)."""
    w, h = (size & 0xFFFF) + 1, (size >> 16) + 1
    mlb, pal = mats.mlb, mats.pal
    img = np.zeros((h, w, 3))
    for v in range(h):
        row = mlb[base + v * 256: base + v * 256 + w]
        if len(row) < w:
            return 0.0, 256.0, 0.0, 256.0
        idx = np.frombuffer(row, np.uint8).astype(np.int64)
        img[v] = np.array(pal, np.float64).reshape(-1, 3)[idx]
    med = np.median(img.reshape(-1, 3), 0)
    spread = np.median(np.abs(img.reshape(-1, 3) - med).sum(1)) + 8.0

    def trim(profile):
        n = len(profile)
        bad = profile > 1.6 * spread
        lo, hi = 0, n
        while lo < n // 4 and bad[lo]:
            lo += 1
        while hi > n - n // 4 and bad[hi - 1]:
            hi -= 1
        # One more texel where a border was cut: its last column blends into the grass.
        return (lo + 1 if lo else 0), (hi - 1 if hi < n else n)
    cols = np.abs(img.mean(0) - med).sum(1)
    rows = np.abs(img.mean(1) - med).sum(1)
    u0, u1 = trim(cols)
    v0, v1 = trim(rows)
    return u0 * 256.0 / w, u1 * 256.0 / w, v0 * 256.0 / h, v1 * 256.0 / h


def _shift(a, dx, dz, fill):
    out = np.full_like(a, fill)
    nx, nz = a.shape[:2]
    xs = slice(max(dx, 0), nx + min(dx, 0)), slice(max(dz, 0), nz + min(dz, 0))
    xd = slice(max(-dx, 0), nx + min(-dx, 0)), slice(max(-dz, 0), nz + min(-dz, 0))
    out[xd] = a[xs]
    return out


def _nearest(src_mask, values, max_iter=4000):
    """Chamfer nearest-source propagation: per cell the value of the nearest source cell and
    the distance to it (in cells). values: (nx, nz) array."""
    dist = np.where(src_mask, 0.0, np.inf)
    val = np.where(src_mask, values, values.dtype.type(0))
    steps = [(dx, dz, math.hypot(dx, dz)) for dx in (-1, 0, 1) for dz in (-1, 0, 1) if dx or dz]
    for _ in range(max_iter):
        changed = False
        for dx, dz, w in steps:
            nd = _shift(dist, dx, dz, np.inf) + w
            better = nd < dist - 1e-9
            if better.any():
                dist = np.where(better, nd, dist)
                val = np.where(better, _shift(val, dx, dz, 0), val)
                changed = True
        if not changed:
            break
    return val, dist


def _up(a, shape):
    """Bilinear upsampling of a coarse grid to a grid twice its size (cropped to shape)."""
    nx, nz = shape
    cx, cz = a.shape
    x = np.clip((np.arange(nx) + 0.5) / 2 - 0.5, 0, cx - 1)
    z = np.clip((np.arange(nz) + 0.5) / 2 - 0.5, 0, cz - 1)
    x0, z0 = np.floor(x).astype(np.int64), np.floor(z).astype(np.int64)
    x1, z1 = np.minimum(x0 + 1, cx - 1), np.minimum(z0 + 1, cz - 1)
    fx, fz = (x - x0)[:, None], (z - z0)[None, :]
    return (a[x0][:, z0] * (1 - fx) * (1 - fz) + a[x1][:, z0] * fx * (1 - fz) +
            a[x0][:, z1] * (1 - fx) * fz + a[x1][:, z1] * fx * fz)


def _pullpush(values, known):
    """Smooth interpolation of the unknown cells from the known ones (pull-push pyramid: averages
    of the known cells per level, filled in from coarser levels with bilinear upsampling). Between
    a road verge and lower terrain far away it slopes; an infield ringed by road stays flat."""
    levels = []
    v = np.where(known, values, 0.0)
    w = known.astype(np.float64)
    while True:
        levels.append((v, w))
        if v.shape[0] <= 1 and v.shape[1] <= 1:
            break
        nx, nz = v.shape
        px, pz = nx + nx % 2, nz + nz % 2
        vp, wp = np.zeros((px, pz)), np.zeros((px, pz))
        vp[:nx, :nz], wp[:nx, :nz] = v, w
        v = vp[0::2, 0::2] + vp[1::2, 0::2] + vp[0::2, 1::2] + vp[1::2, 1::2]
        w = wp[0::2, 0::2] + wp[1::2, 0::2] + wp[0::2, 1::2] + wp[1::2, 1::2]
    v, w = levels[-1]
    est = v / np.maximum(w, 1e-9)
    for v, w in reversed(levels[:-1]):
        up = _up(est, v.shape)
        mean = np.where(w > 0, v / np.maximum(w, 1e-9), up)
        alpha = np.minimum(w, 1.0)
        est = alpha * mean + (1 - alpha) * up
    return np.where(known, values, est)


def _bluish(rgb):
    r, g, b = rgb
    return b > r + 25 and b > g + 5


def sky_bottom(bck_path):
    """Average colour of the sky panorama's bottom rows (the original's ground at infinity)."""
    try:
        from PIL import Image
        img = Image.open(bck_path).convert("RGB")
    except Exception:
        return None
    w, h = img.size
    return img.crop((0, h - 6, w, h)).resize((1, 1), Image.BOX).getpixel((0, 0))


def replay(dump_path):
    """Runs build() on inputs saved with GROUND_FILL_DUMP=path during an export; returns the
    summary and the emitted polygons (points, uvs, normal, material)."""
    import types
    with open(dump_path, "rb") as f:
        polys, mlb, pal, horizon = pickle.load(f)
    out = []
    summary = build(polys, types.SimpleNamespace(mlb=mlb, pal=pal),
                    lambda p, uv, n, m: out.append((p, uv, n, m)), horizon)
    return summary, out


def _noise(nx, nz, step, seed):
    """Smooth value noise in -1..1 on the cell grid (lattice every `step` cells, bilinear)."""
    rng = np.random.RandomState(seed)
    lat = rng.uniform(-1.0, 1.0, (nx // step + 2, nz // step + 2))
    x = (np.arange(nx) + 0.5) / step
    z = (np.arange(nz) + 0.5) / step
    x0, z0 = np.floor(x).astype(np.int64), np.floor(z).astype(np.int64)
    fx, fz = (x - x0)[:, None], (z - z0)[None, :]
    fx, fz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz)
    return (lat[x0][:, z0] * (1 - fx) * (1 - fz) + lat[x0 + 1][:, z0] * fx * (1 - fz) +
            lat[x0][:, z0 + 1] * (1 - fx) * fz + lat[x0 + 1][:, z0 + 1] * fx * fz)


def _horizon_match(colours, horizon):
    """Index of the colour that best matches the panorama's ground at infinity: hue first (MAP3's
    green horizon picks the grass, not the closer-in-RGB brown earth), then RGB distance."""
    import colorsys
    hh, hs, _ = colorsys.rgb_to_hsv(*(c / 255.0 for c in horizon))
    best, score = 0, None
    for i, c in enumerate(colours):
        ch, cs, _ = colorsys.rgb_to_hsv(*(v / 255.0 for v in c))
        dh = min(abs(ch - hh), 1.0 - abs(ch - hh)) * 2.0 if min(hs, cs) > 0.15 else 0.0
        sc = dh + sum(abs(a - b) for a, b in zip(c, horizon)) / 300.0
        if score is None or sc < score:
            best, score = i, sc
    return best


def build(polys, mats, emit, horizon=None):
    """polys: list of (points [(x, y, z) m], normal, uv list, (pattern, colour, base, size),
    is_road) of the track (no plants); mats: export_track.Materials (texels and palette);
    emit(points, uvs, normal, material) appends a polygon; horizon: sky_bottom() colour.
    Returns a summary string."""
    dump = os.environ.get("GROUND_FILL_DUMP")
    if dump:  # inputs for tuning the fill without a full export (see replay())
        with open(dump, "wb") as f:
            pickle.dump((polys, bytes(mats.mlb), list(mats.pal), horizon), f, protocol=4)
    T = []
    for pts, n, uvs, mat, road in polys:
        for t in range(1, len(pts) - 1):
            T.append((pts[0], pts[t], pts[t + 1], uvs[0], uvs[t], uvs[t + 1], mat, road))
    if not T:
        return "no geometry"
    P = np.array([[t[0], t[1], t[2]] for t in T], np.float64)
    UV = np.array([[t[3], t[4], t[5]] for t in T], np.float64)
    pattern = np.array([t[6][0] & 0xFF for t in T])
    colour = np.array([t[6][1] for t in T], np.int64)
    base = np.array([t[6][2] for t in T], np.int64)
    size = np.array([t[6][3] for t in T], np.int64)
    road = np.array([t[7] for t in T], bool)
    fin = np.isfinite(P).all((1, 2))
    nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(nrm, axis=1)
    ny = np.where(ln > 1e-12, nrm[:, 1] / np.maximum(ln, 1e-12), 0.0)
    solid = fin & (ln > 1e-9) & (pattern != 6)
    up = solid & (ny >= 0.2)
    # Walls and cliffs; cut-out faces too (fences, the flat rows of houses and trees standing in
    # for the scenery beyond: MAP3's town backdrop was buried under the fill when only solid
    # walls pulled their cells down to their foot).
    steep = fin & (ln > 1e-9) & (np.abs(ny) < 0.2)

    # Materials. Every upward textured face can serve under its own cell (asphalt under the road,
    # where only cracks show it); open ground uses "ground materials": scenery (not road pieces),
    # not strip-shaped (kerbs, lines: texel aspect > 2.5), at least 3 % of the scenery's upward
    # area (not a bridge girder or a roof).
    textured = up & (ny > 0.7) & (pattern == 5)
    key = base * (1 << 32) + size
    area = 0.5 * ln
    mats_used = {}
    for k in np.unique(key[textured]):
        sel = textured & (key == k)
        w_, h_ = (int(size[sel][0]) & 0xFFFF) + 1, (int(size[sel][0]) >> 16) + 1
        mats_used[int(k)] = dict(area=float(area[sel & ~road].sum()), aspect=max(w_, h_) / min(w_, h_),
                                 tile=_tile_size(P, UV, sel), colour=int(colour[sel][0]),
                                 base=int(base[sel][0]), size=int(size[sel][0]))
    if not mats_used:
        return "no textured ground"
    total = sum(m["area"] for m in mats_used.values() if m["aspect"] <= 2.5) or 1.0
    ground_keys = {k for k, m in mats_used.items() if m["aspect"] <= 2.5 and m["area"] >= 0.03 * total}
    if not ground_keys:
        ground_keys = {max(mats_used, key=lambda k: mats_used[k]["area"])}
    main_key = max(ground_keys, key=lambda k: mats_used[k]["area"])
    for m in mats_used.values():
        m["avg"] = _avg_colour(mats, m["base"], m["size"])
        m["uv"] = _interior(mats, m["base"], m["size"])
        # The cropped texture spans less ground: keep the original texel size.
        m["tile"] *= max((m["uv"][1] - m["uv"][0]), (m["uv"][3] - m["uv"][2])) / 256.0
    is_ground = np.isin(key, np.array(sorted(ground_keys), np.int64)) & textured & ~road

    # Grid: about CELL_TARGET, a whole number of cells per texture tile of the main material.
    allp = P[fin].reshape(-1, 3)
    lo, hi = allp.min(0), allp.max(0)
    tile_ref = mats_used[main_key]["tile"]
    C = tile_ref / max(1, round(tile_ref / CELL_TARGET))
    C = min(max(C, 3.0), 10.0)
    x0, z0 = lo[0] - MARGIN, lo[2] - MARGIN
    nx = int(math.ceil((hi[0] + MARGIN - x0) / C))
    nz = int(math.ceil((hi[2] + MARGIN - z0) / C))

    floor = np.full((nx, nz), np.inf)
    hits_cell, hits_h, hits_key, hits_ground = [], [], [], []
    if KEEP is not None:
        gcx = x0 + (np.arange(nx)[:, None] + 0.5) * C + np.zeros((1, nz))
        gcz = z0 + (np.arange(nz)[None, :] + 0.5) * C + np.zeros((nx, 1))
        keep = np.asarray(KEEP(gcx, gcz), bool)
    else:
        keep = np.ones((nx, nz), bool)

    # Upward faces: heights sampled at 5 points per cell (centre and near the corners).
    a, b, c = P[:, 0], P[:, 1], P[:, 2]
    tlo = np.minimum(np.minimum(a, b), c)
    thi = np.maximum(np.maximum(a, b), c)
    cx0 = np.floor((tlo[:, 0] - x0) / C).astype(np.int64)
    cx1 = np.floor((thi[:, 0] - x0) / C).astype(np.int64)
    cz0 = np.floor((tlo[:, 2] - z0) / C).astype(np.int64)
    cz1 = np.floor((thi[:, 2] - z0) / C).astype(np.int64)
    bw, bh = cx1 - cx0 + 1, cz1 - cz0 + 1
    ids = np.nonzero(up)[0]
    offs = [(0.5, 0.5), (0.05, 0.05), (0.95, 0.05), (0.05, 0.95), (0.95, 0.95)]
    areas = bw[ids] * bh[ids]
    lo_cap = 0
    for cap in [1 << k for k in range(0, 22)]:
        sel = ids[(areas > lo_cap) & (areas <= cap)]
        lo_cap = cap
        if len(sel) == 0:
            continue
        per = max(1, 1_000_000 // cap)
        kk = np.arange(cap)
        for s0 in range(0, len(sel), per):
            t = sel[s0:s0 + per]
            w = bw[t][:, None]
            gx, gz = cx0[t][:, None] + kk % w, cz0[t][:, None] + kk // w
            valid = (kk // w) < bh[t][:, None]
            A, B, Cc = a[t], b[t], c[t]
            det = (B[:, 2] - Cc[:, 2]) * (A[:, 0] - Cc[:, 0]) + (Cc[:, 0] - B[:, 0]) * (A[:, 2] - Cc[:, 2])
            det = np.where(det == 0, 1e-12, det)[:, None]
            hmin = np.full(gx.shape, np.inf)
            for ox, oz in offs:
                px, pz = x0 + (gx + ox) * C, z0 + (gz + oz) * C
                l0 = ((B[:, 2] - Cc[:, 2])[:, None] * (px - Cc[:, 0][:, None]) + (Cc[:, 0] - B[:, 0])[:, None] * (pz - Cc[:, 2][:, None])) / det
                l1 = ((Cc[:, 2] - A[:, 2])[:, None] * (px - Cc[:, 0][:, None]) + (A[:, 0] - Cc[:, 0])[:, None] * (pz - Cc[:, 2][:, None])) / det
                l2 = 1 - l0 - l1
                inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6) & valid
                h = l0 * A[:, 1][:, None] + l1 * B[:, 1][:, None] + l2 * Cc[:, 1][:, None]
                hmin = np.where(inside, np.minimum(hmin, h), hmin)
            r, col = np.nonzero(np.isfinite(hmin))
            fx, fz = gx[r, col], gz[r, col]
            np.minimum.at(floor, (fx, fz), hmin[r, col])
            tt = t[r]
            tex = textured[tt]
            hits_cell.append((fx * nz + fz)[tex])
            hits_h.append(hmin[r, col][tex])
            hits_key.append(key[tt][tex])
            hits_ground.append(is_ground[tt][tex])
    # Tiny upward faces between sample points: their lowest corner in their centroid cell.
    cen = (a + b + c) / 3
    gx = np.clip(np.floor((cen[up, 0] - x0) / C).astype(np.int64), 0, nx - 1)
    gz = np.clip(np.floor((cen[up, 2] - z0) / C).astype(np.int64), 0, nz - 1)
    np.minimum.at(floor, (gx, gz), tlo[up, 1])
    # Walls and cliffs: their lowest corner in every cell their footprint touches.
    for t in np.nonzero(steep)[0]:
        for gx in range(max(cx0[t], 0), min(cx1[t], nx - 1) + 1):
            for gz in range(max(cz0[t], 0), min(cz1[t], nz - 1) + 1):
                if tlo[t, 1] < floor[gx, gz]:
                    floor[gx, gz] = tlo[t, 1]
    occ = np.isfinite(floor)
    free = ~occ
    keep = keep | occ

    # Per cell: material of its lowest textured face (any) and of its lowest ground face.
    hc, hh, hk, hg = (np.concatenate(x) for x in (hits_cell, hits_h, hits_key, hits_ground))

    def lowest(mask):
        out = np.full(nx * nz, -1, np.int64)
        hgt = np.full(nx * nz, np.inf)
        if mask.any():
            o = np.lexsort((hh[mask], hc[mask]))
            cs, ks, hs = hc[mask][o], hk[mask][o], hh[mask][o]
            first = np.ones(len(cs), bool)
            first[1:] = cs[1:] != cs[:-1]
            out[cs[first]] = ks[first]
            hgt[cs[first]] = hs[first]
        return out.reshape(nx, nz), hgt.reshape(nx, nz)
    low_key, _ = lowest(np.ones(len(hc), bool))
    ground_key, ground_h = lowest(hg)

    # Heights of the empty cells: interpolated (pull-push) between the ground-material surfaces
    # (scenery: a bridge deck or a viaduct is not the level of the ground around it; nearest-
    # surface heights made plateaus at road level across valleys, hiding their far side), never
    # rising faster than 1:2 away from the floor of any geometry (open ground cannot climb over a
    # road edge), smoothed. Materials of open ground: nearest cell with a ground material.
    h_src = np.where(occ, floor - UNDER, 0.0)
    h_near, dist = _nearest(occ, h_src)
    gsrc = ground_key >= 0
    if gsrc.any():
        m_near, _ = _nearest(gsrc, np.where(gsrc, ground_key, 0))
        _, gdist = _nearest(gsrc, np.zeros((nx, nz)))
        h_ground = _pullpush(np.where(gsrc, ground_h - UNDER, 0.0), gsrc)
    else:
        m_near = np.full((nx, nz), main_key, np.int64)
        h_ground, gdist = h_near, dist
    cap = np.where(occ, floor - UNDER, np.inf)
    steps = [(dx, dz, math.hypot(dx, dz) * C * 0.5) for dx in (-1, 0, 1) for dz in (-1, 0, 1) if dx or dz]
    for _ in range(4000):
        prev = cap
        for dx, dz, w in steps:
            cap = np.minimum(cap, _shift(cap, dx, dz, np.inf) + w)
        if np.array_equal(prev, cap):
            break
    # Cells whose lowest geometry stands well above the interpolated ground (a bridge deck, an
    # overpass, MAP6's monorail: nothing under them in the data) take the ground level, not a
    # mound 0.25 m under their underside (a deck 2-3 cells wide raised a ridge of fill to it).
    # The other occupied cells (roads, the feet of buildings and walls) then join the ground
    # surfaces as known levels: where a district has no ground material (MAP3's streets), the
    # interpolation came from far away, and open ground between a road and the houses rose 10-15 m
    # over their street level, hiding them.
    elevated = occ & (floor - UNDER - h_ground > ELEVATED)
    if gsrc.any():
        known = gsrc | (occ & ~elevated)
        h_ground = _pullpush(np.where(gsrc, ground_h - UNDER, np.where(known, floor - UNDER, 0.0)), known)
    h = np.where(occ, np.where(elevated, np.minimum(h_ground, floor - UNDER), floor - UNDER),
                 np.minimum(h_ground, cap))
    open_ = free | elevated
    # Sea tracks (the panorama's ground at infinity is blue, MAP5): open ground more than 40 m
    # from any ground surface is sea at the level of the blue ground material (the bay under the
    # big bridge, between hills at deck height); nearer, open ground at or below that level is
    # water too. Still capped under the geometry around it.
    water_key, sea = None, np.zeros_like(occ)
    if horizon is not None and _bluish(horizon):
        blue = [k for k in ground_keys if _bluish(mats_used[k]["avg"])]
        if blue:
            water_key = max(blue, key=lambda k: mats_used[k]["area"])
            level = float(np.median(hh[hk == water_key])) - UNDER
            sea = open_ & (gdist * C > 40.0)
            h = np.where(sea, np.minimum(level, cap), h)
            sea |= open_ & (h <= level + 0.3)
    for _ in range(12):
        nb = [_shift(h, dx, dz, np.nan) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        cnt = sum((~np.isnan(x)).astype(np.int64) for x in nb)
        avg = sum(np.nan_to_num(x) for x in nb) / np.maximum(cnt, 1)
        h = np.where(open_, np.minimum(avg, cap), h)
    if os.environ.get("GROUND_FILL_DEBUG"):
        np.savez_compressed(os.environ["GROUND_FILL_DEBUG"], x0=x0, z0=z0, C=C, h=h, occ=occ, floor=floor,
                            cap=cap, h_ground=h_ground, gsrc=gsrc, ground_h=ground_h, ground_key=ground_key,
                            low_key=low_key, elevated=elevated)
    if SINK is not None and KEEP is not None:
        h = h - np.where(open_, np.maximum(np.asarray(SINK(gcx, gcz), float), 0.0), 0.0)
    # Corner heights: lowest of the adjacent cells (stays under every floor).
    hp = np.pad(h, 1, mode="edge")
    hv = np.minimum(np.minimum(hp[:-1, :-1], hp[1:, :-1]), np.minimum(hp[:-1, 1:], hp[1:, 1:]))   # (nx+1, nz+1)

    # Every cell gets fill: open ground, a band under the edges of the geometry, and a layer
    # under everything else (a crack between two pieces shows ground, not the sky). Interior
    # cells use their own lowest surface's material (asphalt under asphalt).
    near_free = np.zeros_like(occ)
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            near_free |= _shift(open_, dx, dz, False)
    # Strip textures (kerbs, road lines: texel aspect > 2.5) never tile the fill, even hidden.
    strip = np.isin(low_key, np.array([k for k, m in mats_used.items() if m["aspect"] > 2.5] or [-2], np.int64))
    cell_mat = np.where(occ & ~elevated & ~near_free & (low_key >= 0) & ~strip, low_key, m_near)
    if water_key is not None:
        cell_mat = np.where(sea, water_key, cell_mat)
        # Open water: only the texture rows that match the panorama's sea (MAP5's shore texture
        # runs from open sea through foam to sand; tiled whole it drew sand bars across the bay).
        m = mats_used[water_key]
        w_, h_ = (m["size"] & 0xFFFF) + 1, (m["size"] >> 16) + 1
        pal = np.array(mats.pal, np.float64).reshape(-1, 3)
        rows = []
        for v in range(h_):
            idx = np.frombuffer(mats.mlb[m["base"] + v * 256: m["base"] + v * 256 + w_], np.uint8)
            rows.append(np.abs(pal[idx].mean(0) - np.array(horizon, np.float64)).sum() < 45)
        if any(rows):
            v0 = rows.index(True)
            v1 = v0
            while v1 < h_ and rows[v1]:
                v1 += 1
            m["uv"] = (m["uv"][0], m["uv"][1], v0 * 256.0 / h_, v1 * 256.0 / h_)
    elif horizon is not None:
        # Far open ground (FAR_MAT from geometry, ragged edge) takes the ground material that
        # matches the panorama's ground at infinity (grass on MAP1-3, sand on MAP6): MAP3's
        # nearest material, paving, made a grey plain out to the horizon.
        keys = sorted(ground_keys)
        far_key = keys[_horizon_match([mats_used[k]["avg"] for k in keys], horizon)]
        ragged = dist * C + 20.0 * _noise(nx, nz, max(2, int(round(40.0 / C))), 11)
        cell_mat = np.where(free & (ragged > FAR_MAT), far_key, cell_mat)

    def put(pts, uvs, mat):
        # Every fill polygon faces up (visible side = cross(p1 - p0, p2 - p0), clockwise front).
        nyv = 0.0
        for q in range(len(pts)):
            a_, b_ = pts[q], pts[(q + 1) % len(pts)]
            nyv += (a_[2] - b_[2]) * (a_[0] + b_[0])
        if nyv < 0:
            pts, uvs = pts[::-1], uvs[::-1]
        emit(pts, uvs, (0.0, 1.0, 0.0), mat)

    info = {k: m for k, m in mats_used.items()}
    reps = {k: max(1, round(m["tile"] / C)) for k, m in info.items()}
    n_fine = n_coarse = 0

    def vtx(i, j):
        return (x0 + i * C, float(hv[i, j]), z0 + j * C)

    # Coarse quads: one texture tile (reps x reps cells) of one material, all empty and far.
    far = free & (dist * C >= COARSE_DIST)
    coarse_of = np.full((nx, nz), -1, np.int64)
    coarse_rep = np.zeros((nx, nz), np.int64)
    coarse = []
    for k, rep in reps.items():
        if rep < 2:
            continue
        for ci in range(0, nx - rep + 1, rep):
            for cj in range(0, nz - rep + 1, rep):
                blk = (slice(ci, ci + rep), slice(cj, cj + rep))
                if far[blk].all() and keep[blk].all() and (cell_mat[blk] == k).all() and (coarse_of[blk] < 0).all():
                    coarse_of[blk] = len(coarse)
                    coarse_rep[blk] = rep
                    coarse.append((ci, cj, rep, k))

    def material(k):
        m = info[k]
        return (5, m["colour"], m["base"], m["size"])

    for i in range(nx):
        for j in range(nz):
            if coarse_of[i, j] >= 0 or not keep[i, j]:
                continue
            k = int(cell_mat[i, j])
            if k not in info:
                k = main_key
            rep = reps[k]
            ua, ub, va, vb = info[k]["uv"]
            u0, v0 = ua + (i % rep) * (ub - ua) / rep, va + (j % rep) * (vb - va) / rep
            u1, v1 = u0 + (ub - ua) / rep, v0 + (vb - va) / rep
            pts = [vtx(i, j), vtx(i, j + 1), vtx(i + 1, j + 1), vtx(i + 1, j)]
            put(pts, [(u0, v0), (u0, v1), (u1, v1), (u1, v0)], material(k))
            n_fine += 1
    for idx, (ci, cj, rep, k) in enumerate(coarse):
        # Boundary walk (x0,z0) -> (x0,z1) -> (x1,z1) -> (x1,z0), with the fine vertices where
        # the neighbour across that edge is not this same coarse quad's size-aligned neighbour.
        def fine_side(ii, jj):
            # A neighbour needs our intermediate vertices unless it is a tile quad of the same
            # size (same grid of corners).
            return not (0 <= ii < nx and 0 <= jj < nz) or coarse_of[ii, jj] < 0 or coarse_rep[ii, jj] != rep
        ring = []
        for s in range(rep):            # left edge, z increasing (neighbour at i = ci - 1)
            if s == 0 or fine_side(ci - 1, cj + s) or fine_side(ci - 1, cj + s - 1):
                ring.append((ci, cj + s))
        for s in range(rep):            # top edge, x increasing (neighbour at j = cj + rep)
            if s == 0 or fine_side(ci + s, cj + rep) or fine_side(ci + s - 1, cj + rep):
                ring.append((ci + s, cj + rep))
        for s in range(rep):            # right edge, z decreasing
            if s == 0 or fine_side(ci + rep, cj + rep - s) or fine_side(ci + rep, cj + rep - s - 1):
                ring.append((ci + rep, cj + rep - s))
        for s in range(rep):            # bottom edge, x decreasing
            if s == 0 or fine_side(ci + rep - s, cj - 1) or fine_side(ci + rep - s - 1, cj - 1):
                ring.append((ci + rep - s, cj))
        pts = [vtx(i, j) for i, j in ring]
        ua, ub, va, vb = info[k]["uv"]
        uvs = [(ua + (i - ci) * (ub - ua) / rep, va + (j - cj) * (vb - va) / rep) for i, j in ring]
        if len(pts) == 4:
            put(pts, uvs, material(k))
        else:
            cp = tuple(sum(p[q] for p in pts) / len(pts) for q in range(3))
            cuv = ((ua + ub) / 2, (va + vb) / 2)
            for s in range(len(pts)):
                put([cp, pts[s], pts[(s + 1) % len(pts)]], [cuv, uvs[s], uvs[(s + 1) % len(uvs)]], material(k))
        n_coarse += 1

    # Far ring: flat colour, from each border edge straight out, corners as fans.
    def flat(k):
        r, g, b_ = info[k if k in info else main_key]["avg"]
        if k == water_key:
            r, g, b_ = horizon   # open sea: the panorama's own sea colour at the horizon
        return (0, r | (g << 8) | (b_ << 16) | (255 << 24), 0, 0)
    R = FAR_RING
    n_ring = 0
    if R <= 0 or KEEP is not None:
        nx_r, nz_r = 0, 0   # clipped fill (course leg): its own ring below, or none
    else:
        nx_r, nz_r = nx, nz
    if R > 0 and KEEP is not None and FAR_KEEP is not None:
        n_ring = _clipped_ring(nx, nz, vtx, cell_mat, flat, put, R)
    for i in range(nx_r):   # bottom (z0) and top (z1) edges
        for j, sgn in ((0, -1), (nz, 1)):
            cell_j = 0 if j == 0 else nz - 1
            k = int(cell_mat[i, cell_j])
            pa, pb = vtx(i, j), vtx(i + 1, j)
            qa, qb = (pa[0], pa[1] + RING_RISE, pa[2] + sgn * R), (pb[0], pb[1] + RING_RISE, pb[2] + sgn * R)
            quad = [pa, qa, qb, pb] if sgn < 0 else [pa, pb, qb, qa]
            put(quad, [(0.0, 0.0)] * 4, flat(k))
            n_ring += 1
    for j in range(nz_r):   # left (x0) and right (x1) edges
        for i, sgn in ((0, -1), (nx, 1)):
            cell_i = 0 if i == 0 else nx - 1
            k = int(cell_mat[cell_i, j])
            pa, pb = vtx(i, j), vtx(i, j + 1)
            qa, qb = (pa[0] + sgn * R, pa[1] + RING_RISE, pa[2]), (pb[0] + sgn * R, pb[1] + RING_RISE, pb[2])
            quad = [pa, pb, qb, qa] if sgn < 0 else [pa, qa, qb, pb]
            put(quad, [(0.0, 0.0)] * 4, flat(k))
            n_ring += 1
    for (i, j, sx, sz) in ((0, 0, -1, -1), (nx, 0, 1, -1), (0, nz, -1, 1), (nx, nz, 1, 1)) if nx_r else ():
        p = vtx(i, j)
        k = int(cell_mat[min(i, nx - 1), min(j, nz - 1)])
        a1 = (p[0] + sx * R, p[1] + RING_RISE, p[2])
        a2 = (p[0] + sx * R, p[1] + RING_RISE, p[2] + sz * R)
        a3 = (p[0], p[1] + RING_RISE, p[2] + sz * R)
        put([p, a1, a2, a3], [(0.0, 0.0)] * 4, flat(k))
        n_ring += 1
    return "%dx%d cells of %.2f m%s, %d occupied, %d fine quads, %d tile quads, %d ring quads%s, materials %s" % (
        nx, nz, C, "" if KEEP is None else " (%d kept by the clip)" % int(keep.sum()), int(occ.sum()), n_fine, n_coarse, n_ring, ", water %d" % water_key if water_key else "",
        ", ".join("%d:%dx%d tile %.1f m uv %s avg %s" % (m["base"], (m["size"] & 0xFFFF) + 1, (m["size"] >> 16) + 1, m["tile"],
                                                          tuple(int(x) for x in m["uv"]), m["avg"])
                  for k, m in sorted(info.items(), key=lambda kv: -kv[1]["area"]) if k in ground_keys))
