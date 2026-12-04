"""Parametric building shells shared by the kits: tiled polygons, walls, roofs (gable, hip,
pyramid, shed, flat with parapet, cone), dome profiles (onion, Mughal bulb, hemisphere, helmet,
pointed), lofts (shikhara, pagoda, minaret), windows and doors as decal quads, arches and
arcades, columns, crosses and finials, fences, power lines, stairs, and a generic house.

Local frame of a building: origin at the centre of its footprint on the ground, front (door
side) facing -z, x to the right, y up. Walls start below the ground (plinth) so a building set
on a slope never floats.
"""

import math

import numpy as np

from .geom import Mesh, norm

PLINTH = 4.0  # metres of wall below y = 0 (buildings set on slopes or on uneven host ground)


def ao(y0, y1, lo=0.66, tint=(1.0, 1.0, 1.0), top=1.0):
    """Baked occlusion along the height: darker at the foot of a wall (dirt, bounce), full at
    the top."""
    tint = np.asarray(tint, float)

    def f(p):
        t = min(max((p[1] - y0) / max(y1 - y0, 1e-3), 0.0), 1.0)
        k = lo + (top - lo) * min(1.0, t * 1.6) ** 0.7
        return (tint[0] * k, tint[1] * k, tint[2] * k, 1.0)
    return f


# =============================================================================================
# Generic tiled polygon (any planar polygon, split into texture tiles by clipping)

def _clip(poly, axis, val, keep_greater):
    out = []
    n = len(poly)
    for k in range(n):
        a, b = poly[k], poly[(k + 1) % n]
        ina = (a[axis] >= val) if keep_greater else (a[axis] <= val)
        inb = (b[axis] >= val) if keep_greater else (b[axis] <= val)
        if ina:
            out.append(a)
        if ina != inb:
            t = (val - a[axis]) / (b[axis] - a[axis])
            out.append(a + (b - a) * t)
    return out


def tiled_poly(m, pts, mat, tile=(4.0, 4.0), normal=None, u_dir=None, colour=(1, 1, 1, 1), colour_fn=None,
               origin=None, alpha=False, layer=0, max_cells=300):
    """A planar convex or concave-free polygon (3D points) textured with a tiling material:
    in-plane axes (u along u_dir or the first edge, v up the plane), split at tile edges."""
    P = [np.asarray(p, float) for p in pts]
    if normal is None:
        normal = np.cross(P[1] - P[0], P[2] - P[0])
    n = norm(normal)
    if u_dir is None:
        # u horizontal when possible (roofs, walls), else along the first edge
        u = np.cross([0.0, 1.0, 0.0], n)
        if np.linalg.norm(u) < 1e-6:
            u = P[1] - P[0]
        u = norm(u)
    else:
        u = norm(np.asarray(u_dir, float) - n * np.dot(u_dir, n))
    v = norm(np.cross(n, u))
    if v[1] < 0 and abs(n[1]) < 0.999:
        v = -v
        u = -u
    o = np.asarray(origin, float) if origin is not None else P[0]
    q = [np.array([np.dot(p - o, u), np.dot(p - o, v)]) for p in P]
    us = [a[0] for a in q]
    vs = [a[1] for a in q]
    tu, tv = tile
    i0, i1 = math.floor(min(us) / tu), math.ceil(max(us) / tu)
    j0, j1 = math.floor(min(vs) / tv), math.ceil(max(vs) / tv)
    while (i1 - i0) * (j1 - j0) > max_cells:
        tu, tv = tu * 1.5, tv * 1.5
        i0, i1 = math.floor(min(us) / tu), math.ceil(max(us) / tu)
        j0, j1 = math.floor(min(vs) / tv), math.ceil(max(vs) / tv)
    for i in range(i0, i1):
        for j in range(j0, j1):
            c = q
            c = _clip(c, 0, i * tu, True)
            if len(c) < 3:
                continue
            c = _clip(c, 0, (i + 1) * tu, False)
            if len(c) < 3:
                continue
            c = _clip(c, 1, j * tv, True)
            if len(c) < 3:
                continue
            c = _clip(c, 1, (j + 1) * tv, False)
            if len(c) < 3:
                continue
            p3 = [o + u * a[0] + v * a[1] for a in c]
            uvs = [((a[0] / tu - i) * 256.0, 256.0 - (a[1] / tv - j) * 256.0) for a in c]
            cols = [colour_fn(p) for p in p3] if colour_fn else None
            m.poly(p3, uvs, mat, normal=n, colour=colour, colours=cols, alpha=alpha, layer=layer)
    return m


def stretched_poly(m, pts, mat, normal=None, colour=(1, 1, 1, 1), alpha=False, layer=0, flip_v=False):
    """Planar polygon with the material stretched once over its bounding box (signs, gables of
    log houses, decals)."""
    P = [np.asarray(p, float) for p in pts]
    if normal is None:
        normal = np.cross(P[1] - P[0], P[2] - P[0])
    n = norm(normal)
    u = np.cross([0.0, 1.0, 0.0], n)
    u = norm(u) if np.linalg.norm(u) > 1e-6 else norm(P[1] - P[0])
    v = norm(np.cross(n, u))
    if v[1] < 0:
        v, u = -v, -u
    q = [(np.dot(p, u), np.dot(p, v)) for p in P]
    u0, u1 = min(a for a, _ in q), max(a for a, _ in q)
    v0, v1 = min(b for _, b in q), max(b for _, b in q)
    uvs = [((a - u0) / max(u1 - u0, 1e-6) * 256, (1 - (b - v0) / max(v1 - v0, 1e-6)) * 256) for a, b in q]
    if flip_v:
        uvs = [(a, 256 - b) for a, b in uvs]
    m.poly(P, uvs, mat, normal=n, colour=colour, alpha=alpha, layer=layer)
    return m


# =============================================================================================
# Walls and roofs

def rect(W, D, cx=0.0, cz=0.0):
    return [(cx - W / 2, cz - D / 2), (cx + W / 2, cz - D / 2), (cx + W / 2, cz + D / 2), (cx - W / 2, cz + D / 2)]


def walls(m, poly, y0, y1, mat, tile=(3.0, 3.0), tint=(1, 1, 1), lo=0.68, plinth=PLINTH):
    """Side walls of a footprint polygon [(x, z)], from y0 - plinth to y1, tiled, with baked
    occlusion at the foot."""
    m.prism(poly, y0 - plinth, y1, mat, tile=tile, top=False, colour_fn=ao(y0, y1, lo, tint))
    return m


def gable_roof(m, W, D, y_eave, pitch=35.0, roof_mat=None, gable_mat=None, overhang=0.45, tile=(2.0, 2.0),
               gable_tile=(3.0, 3.0), ridge_x=True, cx=0.0, cz=0.0, tint=(1, 1, 1), gable_tint=None,
               soffit=(0.30, 0.26, 0.22), fascia=True, ridge_cap=None):
    """Gable roof over a W x D rectangle (ridge along x by default): two tiled planes, their
    undersides (seen from the street under the eaves), fascia boards, gable triangles."""
    if not ridge_x:
        # build with the ridge along x in a rotated frame
        mm = Mesh()
        hr = gable_roof(mm, D, W, y_eave, pitch, roof_mat, gable_mat, overhang, tile, gable_tile, True, 0, 0, tint,
                        gable_tint, soffit, fascia, ridge_cap)
        R = np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]], float)
        m.extend(mm, R, (cx, 0, cz))
        return hr
    t = math.tan(math.radians(pitch))
    hr = y_eave + D / 2 * t
    ox, oz = overhang, overhang
    ye = y_eave - oz * t
    x0, x1 = cx - W / 2 - ox, cx + W / 2 + ox
    col = tuple(tint) + (1.0,)
    for side in (-1, 1):
        z_e = cz + side * (D / 2 + oz)
        n = norm(np.array([0.0, 1.0, side * t]))
        n = norm(np.array([0.0, math.cos(math.atan(t)), side * math.sin(math.atan(t))]))
        pts = [np.array([x0, ye, z_e]), np.array([x1, ye, z_e]), np.array([x1, hr, cz]), np.array([x0, hr, cz])]
        if side > 0:
            pts = [pts[1], pts[0], pts[3], pts[2]]
        tiled_poly(m, pts, roof_mat, tile, normal=n, colour=col, u_dir=(1, 0, 0) if side < 0 else (-1, 0, 0))
        # underside
        dn = np.array([0.0, -0.12, 0.0])
        m.poly([p + dn for p in pts], [(0, 0)] * 4, None, normal=-n, colour=tuple(soffit) + (1.0,))
        if fascia:
            a, b = pts[0], pts[1]
            m.quad(a + dn * 1.6, b + dn * 1.6, b, a, None, normal=(0, 0, side), colour=tuple(np.array(soffit) * 0.8) + (1.0,))
    # rakes (verge boards) at both gable ends
    for sx in (-1, 1):
        x = x0 if sx < 0 else x1
        for side in (-1, 1):
            z_e = cz + side * (D / 2 + oz)
            a, b = np.array([x, ye, z_e]), np.array([x, hr, cz])
            dn = np.array([0.0, -0.18, 0.0])
            m.quad(a + dn, b + dn, b, a, None, normal=(sx, 0, 0), colour=tuple(np.array(soffit) * 0.8) + (1.0,))
    # gable triangles
    gt = tuple(gable_tint or tint) + (1.0,)
    for sx in (-1, 1):
        x = cx + sx * W / 2
        tri = [np.array([x, y_eave, cz - D / 2]), np.array([x, y_eave, cz + D / 2]), np.array([x, hr, cz])]
        tiled_poly(m, tri, gable_mat, gable_tile, normal=(sx, 0, 0), colour=gt)
    if ridge_cap:
        m.box((cx, hr - 0.08, cz), (W + 2 * ox, 0.16, 0.28), ridge_cap)
    return hr


def hip_roof(m, W, D, y_eave, pitch=30.0, roof_mat=None, overhang=0.5, tile=(2.0, 2.0), cx=0.0, cz=0.0,
             tint=(1, 1, 1), soffit=(0.3, 0.26, 0.22), apex_scale=1.0):
    """Hipped roof (pyramid when W == D): four tiled planes plus undersides."""
    t = math.tan(math.radians(pitch))
    Wo, Do = W + 2 * overhang, D + 2 * overhang
    ye = y_eave - overhang * t
    r = min(Wo, Do) / 2
    hr = ye + r * t * apex_scale
    half_ridge = max(0.0, (Wo - Do) / 2) if Wo >= Do else max(0.0, (Do - Wo) / 2)
    along_x = Wo >= Do
    c = np.array([cx, 0.0, cz])
    corners = [c + np.array([-Wo / 2, ye, -Do / 2]), c + np.array([Wo / 2, ye, -Do / 2]),
               c + np.array([Wo / 2, ye, Do / 2]), c + np.array([-Wo / 2, ye, Do / 2])]
    if along_x:
        ra, rb = c + np.array([-half_ridge, hr, 0]), c + np.array([half_ridge, hr, 0])
        planes = [[corners[0], corners[1], rb, ra], [corners[1], corners[2], rb], [corners[2], corners[3], ra, rb],
                  [corners[3], corners[0], ra]]
    else:
        ra, rb = c + np.array([0, hr, -half_ridge]), c + np.array([0, hr, half_ridge])
        planes = [[corners[0], corners[1], ra], [corners[1], corners[2], rb, ra], [corners[2], corners[3], rb],
                  [corners[3], corners[0], ra, rb]]
    col = tuple(tint) + (1.0,)
    for pl in planes:
        pl = [p for k, p in enumerate(pl) if k == 0 or np.linalg.norm(p - pl[k - 1]) > 1e-6]
        if len(pl) < 3:
            continue
        nrm = np.cross(pl[1] - pl[0], pl[2] - pl[0])
        if nrm[1] < 0:
            nrm = -nrm
        tiled_poly(m, pl, roof_mat, tile, normal=nrm, colour=col)
        dn = np.array([0.0, -0.12, 0.0])
        m.poly([p + dn for p in pl], [(0, 0)] * len(pl), None, normal=-norm(nrm), colour=tuple(soffit) + (1.0,))
    return hr


def flat_roof(m, poly, y, mat=None, parapet=0.6, wall_mat=None, tile=(3.0, 3.0), thickness=0.2, tint=(1, 1, 1),
              roof_colour=(0.55, 0.52, 0.48)):
    """Flat roof with a parapet: roof surface (flat colour or material) and the parapet's inner
    faces and coping."""
    col = tuple(tint) + (1.0,)
    m.cap(poly, y, mat, up=True, tile=tile, colour=col if mat else tuple(roof_colour) + (1.0,))
    if parapet > 0:
        # inner faces of the parapet (outer faces are the walls continued above y)
        P = [np.asarray(p, float) for p in poly]
        from .geom import _signed_area
        ccw = _signed_area(P) > 0
        for k in range(len(P)):
            a, b = P[k], P[(k + 1) % len(P)]
            e = b - a
            L = np.linalg.norm(e)
            inward = np.array([-e[1], 0.0, e[0]]) / L * (1 if ccw else -1)
            o = np.array([b[0], y, b[1]])
            m.tiled_quad(o, np.array([-e[0], 0, -e[1]]), np.array([0, parapet, 0]), wall_mat, tile=tile,
                         normal=inward, colour=tuple(np.array(tint) * 0.85) + (1.0,))
            # coping (top of the parapet)
            q = [np.array([a[0], y + parapet, a[1]]), np.array([b[0], y + parapet, b[1]])]
            m.quad(q[0], q[1], q[1] + inward * thickness, q[0] + inward * thickness, wall_mat, normal=(0, 1, 0),
                   colour=col)
    return y + parapet


def shed_roof(m, W, D, y_low, y_high, mat, overhang=0.3, tile=(2.0, 2.0), tint=(1, 1, 1), soffit=(0.3, 0.27, 0.24)):
    """Single-slope roof rising from front (-z, y_low) to back (+z, y_high)."""
    o = overhang
    pts = [np.array([-W / 2 - o, y_low, -D / 2 - o]), np.array([W / 2 + o, y_low, -D / 2 - o]),
           np.array([W / 2 + o, y_high, D / 2 + o]), np.array([-W / 2 - o, y_high, D / 2 + o])]
    nrm = np.cross(pts[1] - pts[0], pts[3] - pts[0])
    if nrm[1] < 0:
        nrm = -nrm
    tiled_poly(m, pts, mat, tile, normal=nrm, colour=tuple(tint) + (1.0,))
    dn = np.array([0, -0.1, 0])
    m.poly([p + dn for p in pts], [(0, 0)] * 4, None, normal=-norm(nrm), colour=tuple(soffit) + (1.0,))
    return y_high


def cone_roof(m, r, y_eave, height, mat, segments=14, overhang=0.5, tile=(2.0, 1.5), centre=(0, 0, 0),
              tint=(1, 1, 1), droop=0.0, soffit=(0.25, 0.2, 0.15)):
    """Conical roof (rondavel thatch, round towers): lathe from the eave ring to the apex."""
    t = height / max(r, 1e-3)
    re = r + overhang
    ye = y_eave - overhang * t
    prof = [(re, ye - droop)]
    for k in range(1, 5):
        f = k / 5
        prof.append((re * (1 - f), ye + (y_eave + height - ye) * f + droop * 0.3 * math.sin(f * math.pi)))
    prof.append((0.0, y_eave + height))
    circ = 2 * math.pi * re
    slant = math.hypot(re, y_eave + height - ye)
    m.lathe(prof, segments, mat, u_tiles=max(1, int(round(circ / tile[0]))), v_tiles=max(1, int(round(slant / tile[1]))),
            centre=centre, colour=tuple(tint) + (1.0,))
    # underside of the overhang
    c = np.asarray(centre, float)
    for i in range(segments):
        a0, a1 = 2 * math.pi * i / segments, 2 * math.pi * (i + 1) / segments
        p0 = c + np.array([re * math.cos(a0), ye - droop - 0.05, re * math.sin(a0)])
        p1 = c + np.array([re * math.cos(a1), ye - droop - 0.05, re * math.sin(a1)])
        q0 = c + np.array([r * math.cos(a0), y_eave - 0.05, r * math.sin(a0)])
        q1 = c + np.array([r * math.cos(a1), y_eave - 0.05, r * math.sin(a1)])
        m.poly([p0, p1, q1, q0], [(0, 0)] * 4, None, normal=(0, -1, 0), colour=tuple(soffit) + (1.0,))
    return y_eave + height


# =============================================================================================
# Domes, drums, lofts

def dome_profile(kind, r, h=None, steps=12):
    """Profile [(radius, y)] from the dome's springing (y = 0) to its tip. kinds: 'onion'
    (Russian), 'bulb' (Mughal), 'hemi', 'helmet' (Russian shlem), 'pointed' (chhatri), 'lantern'
    (low dome for a lantern), 'pumpkin'."""
    out = []
    if kind == "onion":
        h = h or 2.1 * r
        for k in range(steps + 1):
            t = k / steps
            rad = r * (0.92 + 0.62 * math.sin(math.pi * min(t / 0.62, 1.0) * 0.82)) if t < 0.62 else \
                r * 1.38 * (1 - ((t - 0.62) / 0.38)) ** 1.6 * (1 + 0.15 * math.sin((t - 0.62) / 0.38 * math.pi))
            if t < 0.08:
                rad = r * (0.95 - 0.1 * t / 0.08)
            out.append((max(rad, 0.0), h * t))
        out[-1] = (0.0, h)
    elif kind == "bulb":
        h = h or 1.55 * r
        for k in range(steps + 1):
            t = k / steps
            if t < 0.1:
                rad = r * (0.86 + 0.6 * t)
            elif t < 0.55:
                rad = r * (0.92 + 0.26 * math.sin((t - 0.1) / 0.45 * math.pi * 0.75))
            else:
                f = (t - 0.55) / 0.45
                rad = r * 1.14 * math.cos(f * math.pi / 2) ** 1.25
            out.append((max(rad, 0.0), h * t))
        out[-1] = (0.0, h)
    elif kind == "helmet":
        h = h or 1.25 * r
        for k in range(steps + 1):
            t = k / steps
            rad = r * math.cos(t * math.pi / 2) ** 0.8 * (1 + 0.08 * math.sin(t * math.pi))
            out.append((rad, h * (1 - (1 - t) ** 1.4)))
        out[-1] = (0.0, h)
    elif kind == "pointed":
        h = h or 1.3 * r
        for k in range(steps + 1):
            t = k / steps
            rad = r * (1 - t ** 1.6) ** 0.75
            out.append((rad, h * t))
        out[-1] = (0.0, h)
    else:  # hemi, lantern, pumpkin
        h = h or (r if kind != "lantern" else 0.6 * r)
        for k in range(steps + 1):
            a = k / steps * math.pi / 2
            out.append((r * math.cos(a), h * math.sin(a)))
        out[-1] = (0.0, h)
    return out


def dome(m, centre, r, kind, mat, segments=16, h=None, u_tiles=4, tint=(1, 1, 1), steps=12):
    prof = dome_profile(kind, r, h, steps)
    m.lathe(prof, segments, mat, u_tiles=u_tiles, centre=centre, colour=tuple(tint) + (1.0,))
    return centre[1] + prof[-1][1]


def drum(m, centre, r, h, mat, segments=16, tile=(2.5, 2.5), tint=(1, 1, 1), cornice=None, windows=None,
         window_count=0, window_size=(0.6, 1.3)):
    """Cylindrical drum under a dome (with optional narrow windows and a cornice ring)."""
    circ = 2 * math.pi * r
    m.lathe([(r, 0.0), (r, h)], segments, mat, u_tiles=max(1, int(round(circ / tile[0]))), centre=centre,
            colour=tuple(tint) + (1.0,))
    c = np.asarray(centre, float)
    if cornice:
        m.lathe([(r, h), (r + 0.18, h + 0.05), (r + 0.18, h + 0.22), (r * 0.98, h + 0.25)], segments, cornice,
                centre=centre, colour=(0.9, 0.9, 0.9, 1))
    if windows and window_count:
        ww, wh = window_size
        for k in range(window_count):
            a = 2 * math.pi * (k + 0.5) / window_count
            out = np.array([math.cos(a), 0.0, math.sin(a)])
            right = np.array([-math.sin(a), 0.0, math.cos(a)])
            base = c + out * (r + 0.03) + np.array([0, h * 0.3, 0])
            m.card(base, (0, 1, 0), right, ww, wh, windows, double=False, normal=out, alpha=None)
    return centre[1] + h


def loft(m, rings, mat, tile=(3.0, 3.0), tint=(1, 1, 1), cap=False, colour_fn=None, per_face_u=True):
    """Side surface between successive horizontal rings [(points [(x, z)], y)] with the same
    vertex count (outward normals; each face tiled in its own plane)."""
    col = tuple(tint) + (1.0,)
    for k in range(len(rings) - 1):
        (pa, ya), (pb, yb) = rings[k], rings[k + 1]
        n = len(pa)
        # orientation of ring a
        area = sum(pa[i][0] * pa[(i + 1) % n][1] - pa[(i + 1) % n][0] * pa[i][1] for i in range(n))
        for i in range(n):
            j = (i + 1) % n
            a0 = np.array([pa[i][0], ya, pa[i][1]])
            a1 = np.array([pa[j][0], ya, pa[j][1]])
            b1 = np.array([pb[j][0], yb, pb[j][1]])
            b0 = np.array([pb[i][0], yb, pb[i][1]])
            e = a1 - a0
            out = np.array([e[2], 0.0, -e[0]]) * (1 if area > 0 else -1)
            nrm = np.cross(a1 - a0, b0 - a0)
            if np.dot(nrm, out) < 0:
                nrm = -nrm
            pts = [a0, a1, b1, b0]
            pts = [p for q, p in enumerate(pts) if q == 0 or np.linalg.norm(p - pts[q - 1]) > 1e-6]
            if len(pts) >= 3:
                tiled_poly(m, pts, mat, tile, normal=nrm, colour=col, colour_fn=colour_fn,
                           u_dir=e if per_face_u else None)
    if cap:
        pts, y = rings[-1]
        m.cap(pts, y, mat, up=True, tile=tile, colour=col)
    return m


def polygon_ring(n, r, phase=0.0, sx=1.0, sz=1.0):
    return [(r * math.cos(phase + 2 * math.pi * k / n) * sx, r * math.sin(phase + 2 * math.pi * k / n) * sz)
            for k in range(n)]


def stepped_square(half, step, levels=2):
    """Cruciform 'stepped' square (temple ratha plan): a square of half size `half` with
    `levels` offsets of `step` on each side; returns [(x, z)] counter-clockwise."""
    pts = []
    for side in range(4):
        # walk along +x side from corner to corner with projections in the middle
        seg = []
        h = half
        offs = [(-h, 0.0)]
        w = h
        for lv in range(levels):
            inner = h * (0.6 - 0.2 * lv)
            offs += [(-inner, step * lv), (-inner, step * (lv + 1))]
        offs_r = [(-x, d) for x, d in reversed(offs)]
        seg = offs + offs_r
        ang = side * math.pi / 2
        ca, sa = math.cos(ang), math.sin(ang)
        for x, d in seg:
            px, pz = x, -(h + d)
            pts.append((px * ca - pz * sa, px * sa + pz * ca))
    # remove duplicates
    out = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > 1e-6:
            out.append(p)
    if math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 1e-6:
        out.pop()
    from .geom import _signed_area
    if _signed_area(out) < 0:
        out = out[::-1]
    return out


# =============================================================================================
# Openings and ornaments

def window(m, centre_bottom, right, out, w, h, mat, offset=0.04, layer=1, colour=(1, 1, 1, 1)):
    """Window / door decal: a quad just in front of the wall (depth layer), visible from out."""
    base = np.asarray(centre_bottom, float) + norm(out) * offset
    m.card(base, (0, 1, 0), right, w, h, mat, double=False, normal=norm(out), colour=colour, alpha=None)
    # the card's pattern carries the layer
    if layer:
        for k in range(1, 5):
            m.F[-k] = m.F[-k] | (layer << 8)
    return m


def facade_openings(m, o, along, length, out, floors, floor_h, win_mat, door_mat=None, n_per_floor=None,
                    win_size=(0.9, 1.4), door_size=(1.1, 2.2), sill=0.9, door_at=None, rng=None, skip=0.0,
                    ground_win_mat=None):
    """Windows (and a door) along one facade: o = left end at ground level, along = unit
    direction to the right as seen from outside, out = outward normal."""
    o, along, out = (np.asarray(x, float) for x in (o, along, out))
    along = norm(along)
    ww, wh = win_size
    if n_per_floor is None:
        n_per_floor = max(1, int(length / (ww * 2.6)))
    for f in range(floors):
        y = f * floor_h + sill
        for k in range(n_per_floor):
            u = length * (k + 0.5) / n_per_floor
            if door_mat and f == 0 and door_at is not None and abs(u - door_at) < (door_size[0] + ww) * 0.6:
                continue
            if rng is not None and skip and rng.random() < skip:
                continue
            mat = ground_win_mat if (f == 0 and ground_win_mat) else win_mat
            window(m, o + along * u + np.array([0, y, 0]), along, out, ww, wh, mat)
    if door_mat and door_at is not None:
        window(m, o + along * door_at + np.array([0, 0.0, 0]), along, out, door_size[0], door_size[1], door_mat)
    return m


def arch_wall(m, o, along, out, length, height, spring, n, pier, mat, tile=(3.0, 3.0), tint=(1, 1, 1),
              depth=0.6, inner_colour=(0.18, 0.16, 0.14), pointed=False, segs=6):
    """Arcade front: a wall face with n arched openings (semicircular or pointed), the arch
    soffits and a dark recess behind each opening (an open porch / iwan)."""
    o, along, out = (np.asarray(x, float) for x in (o, along, out))
    along = norm(along)
    up = np.array([0.0, 1.0, 0.0])
    bay = length / n
    span = bay - pier
    rad = span / 2
    col = tuple(tint) + (1.0,)
    def P(u, y):
        return o + along * u + up * y
    for k in range(n):
        u0 = k * bay
        a, b = u0 + pier / 2, u0 + bay - pier / 2
        c = (a + b) / 2
        # piers
        if k == 0:
            tiled_poly(m, [P(u0, -PLINTH), P(a, -PLINTH), P(a, spring), P(u0, spring)], mat, tile, normal=out, colour=col)
        tiled_poly(m, [P(b, -PLINTH), P(min(u0 + bay + pier / 2, length) if k == n - 1 else u0 + bay + pier / 2, -PLINTH),
                       P(min(u0 + bay + pier / 2, length) if k == n - 1 else u0 + bay + pier / 2, spring), P(b, spring)],
                   mat, tile, normal=out, colour=col)
        # arch curve
        arc = []
        for s in range(segs + 1):
            t = math.pi * (1 - s / segs)
            if pointed:
                # ogee-like pointed arch: the semicircle stretched towards an apex
                x = c + rad * math.cos(t)
                y = spring + rad * math.sin(t) * (1.25 + 0.35 * (1 - abs(math.cos(t))))
            else:
                x = c + rad * math.cos(t)
                y = spring + rad * math.sin(t)
            arc.append((x, y))
        top = spring + rad * (1.6 if pointed else 1.0) + 0.3
        top = max(top, spring + rad + 0.3)
        # spandrels: left (from the top-left corner) and right (from the top-right corner)
        mid = len(arc) // 2
        left = [P(a, top)] + [P(x, y) for x, y in arc[:mid + 1]]
        left = [P(a, top), P(a, spring)] + [P(x, y) for x, y in arc[1:mid + 1]] + [P(c, top)]
        right = [P(b, top), P(c, top)] + [P(x, y) for x, y in arc[mid:-1]] + [P(b, spring)]
        for poly in (left, right):
            m.poly(poly, [(0, 0)] * len(poly), mat, normal=out, colour=col)
            m.UV[-len(poly):] = [((np.dot(p - o, along) % tile[0]) / tile[0] * 256,
                                  256 - ((p[1] + PLINTH) % tile[1]) / tile[1] * 256) for p in poly]
        # soffit of the arch (intrados), facing inward / down
        for s in range(segs):
            x0, y0 = arc[s]
            x1, y1 = arc[s + 1]
            p0, p1 = P(x0, y0), P(x1, y1)
            mid_n = norm(np.array([0, 0, 0]) + up * (spring + rad * 0.3 - (y0 + y1) / 2) + along * (c - (x0 + x1) / 2))
            m.quad(p0, p1, p1 - out * depth, p0 - out * depth, mat, normal=mid_n, colour=tuple(np.array(col[:3]) * 0.7) + (1,))
        # recess
        back = [P(a, 0) - out * depth, P(b, 0) - out * depth, P(b, top) - out * depth, P(a, top) - out * depth]
        m.quad(*back, None, normal=out, colour=tuple(inner_colour) + (1,))
        # recess side walls
        m.quad(P(a, 0), P(a, 0) - out * depth, P(a, spring) - out * depth, P(a, spring), mat, normal=along,
               colour=tuple(np.array(col[:3]) * 0.75) + (1,))
        m.quad(P(b, 0) - out * depth, P(b, 0), P(b, spring), P(b, spring) - out * depth, mat, normal=-along,
               colour=tuple(np.array(col[:3]) * 0.75) + (1,))
    # wall above the arches
    top_all = spring + (span / 2) * (1.6 if pointed else 1.0) + 0.3
    if height > top_all:
        tiled_poly(m, [P(0, top_all), P(length, top_all), P(length, height), P(0, height)], mat, tile, normal=out,
                   colour=col)
    return top_all


def column(m, base, h, r, mat, sides=8, capital=True, tint=(1, 1, 1)):
    b = np.asarray(base, float)
    prof = [(r * 1.25, 0.0), (r * 1.25, 0.18), (r, 0.25), (r * 0.9, h - 0.3)]
    if capital:
        prof += [(r * 1.35, h - 0.1), (r * 1.35, h)]
    else:
        prof += [(r * 0.9, h)]
    m.lathe(prof, sides, mat, centre=b, colour=tuple(tint) + (1,))
    return m


def orthodox_cross(m, top, size, colour=(0.85, 0.68, 0.25), mat=None):
    """Orthodox cross (three bars, the lowest slanted) on a short post; flat colour or gold."""
    t = np.asarray(top, float)
    s = size
    th = 0.06 * s
    m.box(t, (th, s, th), mat, colour=tuple(colour) + (1,))
    m.box(t + np.array([0, s * 0.62, 0]), (s * 0.5, th, th), mat, colour=tuple(colour) + (1,))
    m.box(t + np.array([0, s * 0.82, 0]), (s * 0.28, th, th), mat, colour=tuple(colour) + (1,))
    # slanted foot bar
    mm = Mesh()
    mm.box((0, 0, 0), (s * 0.34, th, th), mat, colour=tuple(colour) + (1,))
    a = math.radians(-22)
    R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    m.extend(mm, R, t + np.array([0, s * 0.3, 0]))
    return m


def finial(m, top, size, mat=None, colour=(0.85, 0.68, 0.25), kind="kalasha", segments=10):
    """Finial on a dome: 'kalasha' (stacked pots, Indian), 'ball' (orb and spike), 'amalaka'
    (ribbed disc, shikhara)."""
    t = np.asarray(top, float)
    s = size
    if kind == "kalasha":
        prof = [(0.05 * s, 0.0), (0.25 * s, 0.1 * s), (0.28 * s, 0.25 * s), (0.08 * s, 0.4 * s), (0.2 * s, 0.5 * s),
                (0.22 * s, 0.62 * s), (0.06 * s, 0.75 * s), (0.04 * s, 1.0 * s), (0.0, 1.05 * s)]
    elif kind == "amalaka":
        prof = [(0.35 * s, 0.0), (0.55 * s, 0.08 * s), (0.6 * s, 0.17 * s), (0.55 * s, 0.26 * s), (0.3 * s, 0.32 * s),
                (0.12 * s, 0.38 * s), (0.0, 0.4 * s)]
    else:
        prof = [(0.04 * s, 0.0), (0.18 * s, 0.15 * s), (0.2 * s, 0.3 * s), (0.12 * s, 0.42 * s), (0.03 * s, 0.5 * s),
                (0.02 * s, 1.0 * s), (0.0, 1.02 * s)]
    m.lathe(prof, segments, mat, centre=t, colour=tuple(colour) + (1,))
    return t[1] + prof[-1][1]


# =============================================================================================
# Fences, poles, wires, stairs

def picket_fence(m, pts, h, mat, spacing=0.18, width=0.09, rail_colour=(0.55, 0.45, 0.35), tint=(1, 1, 1),
                 pointed=True, double=True, max_pickets=400):
    """Picket fence along a polyline (alpha-free: each picket a thin double-sided card)."""
    P = [np.asarray(p, float) for p in pts]
    count = 0
    for k in range(len(P) - 1):
        a, b = P[k], P[k + 1]
        e = b - a
        L = np.linalg.norm(e[[0, 2]])
        if L < 1e-3:
            continue
        d = e / np.linalg.norm(e)
        right = norm(np.array([d[0], 0, d[2]]))
        out = np.array([right[2], 0, -right[0]])
        n = max(1, int(L / spacing))
        for i in range(n):
            if count >= max_pickets:
                break
            c = a + e * (i + 0.5) / n
            top = h * (1.0 if not pointed else 0.92)
            q = [c - right * width / 2, c + right * width / 2, c + right * width / 2 + np.array([0, top, 0]),
                 c + np.array([0, h, 0]), c - right * width / 2 + np.array([0, top, 0])]
            if not pointed:
                q = [q[0], q[1], q[2], q[4]]
            uvs = [(0, 256), (256, 256), (256, 0), (128, 0), (0, 0)][:len(q)] if pointed else [(0, 256), (256, 256), (256, 0), (0, 0)]
            m.poly(q, uvs, mat, normal=out, colour=tuple(tint) + (1,), double=double)
            count += 1
        for y in (h * 0.25, h * 0.75):
            m.quad(a + np.array([0, y, 0]) - out * 0.03, b + np.array([0, y, 0]) - out * 0.03,
                   b + np.array([0, y + 0.08, 0]) - out * 0.03, a + np.array([0, y + 0.08, 0]) - out * 0.03, None,
                   normal=out, colour=tuple(rail_colour) + (1,), double=True)
    return m


def board_fence(m, pts, h, mat, tile=(2.0, 2.0), post_colour=(0.35, 0.3, 0.25), tint=(1, 1, 1)):
    """Solid board fence (double-sided tiled panels and posts)."""
    P = [np.asarray(p, float) for p in pts]
    for k in range(len(P) - 1):
        a, b = P[k], P[k + 1]
        e = b - a
        right = norm(np.array([e[0], 0, e[2]]))
        out = np.array([right[2], 0, -right[0]])
        for side in (1, -1):
            o = a if side > 0 else b
            m.tiled_quad(o + np.array([0, -0.2, 0]), (b - a) * side, np.array([0, h + 0.2, 0]), mat, tile=tile,
                         normal=out * side, colour=tuple(tint) + (1,))
        m.box(a + np.array([0, -0.3, 0]), (0.14, h + 0.4, 0.14), None, colour=tuple(post_colour) + (1,))
    m.box(P[-1] + np.array([0, -0.3, 0]), (0.14, h + 0.4, 0.14), None, colour=tuple(post_colour) + (1,))
    return m


def stick_fence(m, pts, h, colour=(0.42, 0.34, 0.24), spacing=0.35, rng=None, jitter=0.25):
    """Fence of irregular sticks / thorn branches (boma, Sahel enclosures): thin upright and
    leaning slats, flat colour, double-sided."""
    rng = rng or np.random.default_rng(1)
    P = [np.asarray(p, float) for p in pts]
    for k in range(len(P) - 1):
        a, b = P[k], P[k + 1]
        e = b - a
        L = np.linalg.norm(e)
        right = norm(np.array([e[0], 0, e[2]]))
        out = np.array([right[2], 0, -right[0]])
        n = max(1, int(L / spacing))
        for i in range(n):
            c = a + e * (i + rng.uniform(0.2, 0.8)) / n
            hh = h * rng.uniform(1 - jitter, 1 + jitter * 0.5)
            lean = right * rng.uniform(-0.25, 0.25) + out * rng.uniform(-0.1, 0.1)
            w = rng.uniform(0.04, 0.08)
            top = c + np.array([0, hh, 0]) + lean
            q = [c - right * w, c + right * w, top + right * w * 0.5, top - right * w * 0.5]
            cc = np.array(colour) * rng.uniform(0.8, 1.15)
            m.poly(q, [(0, 0)] * 4, None, normal=out, colour=tuple(cc) + (1,), double=True)
    return m


def power_line(m, poles, pole_h=8.0, pole_r=0.13, pole_mat=None, pole_colour=(0.42, 0.34, 0.26),
               wire_colour=(0.12, 0.12, 0.12), wires=3, arm=1.4, sag=0.8, wire_w=0.035, insulators=True):
    """Wooden poles with a cross-arm and sagging wires between them (wires as thin
    double-sided strips facing up / sideways, flat colour)."""
    P = [np.asarray(p, float) for p in poles]
    heads = []
    for k, p in enumerate(P):
        nxt = P[min(k + 1, len(P) - 1)] if k < len(P) - 1 else P[k] + (P[k] - P[k - 1])
        prv = P[k - 1] if k > 0 else P[k] - (P[k + 1] - P[k])
        d = norm(np.array([nxt[0] - prv[0], 0, nxt[2] - prv[2]]))
        side = np.array([d[2], 0, -d[0]])
        m.tube([p - np.array([0, 0.5, 0]), p + np.array([0, pole_h, 0])], [pole_r * 1.15, pole_r * 0.8], 6, pole_mat,
               colour=tuple(pole_colour) + (1,))
        top = p + np.array([0, pole_h - 0.4, 0])
        a0, a1 = top - side * arm, top + side * arm
        m.box(top - np.array([0, 0.06, 0]), (0.12, 0.12, arm * 2), None, colour=tuple(pole_colour) + (1,),
              yaw=-math.atan2(side[0], side[2]))
        hs = [top + side * arm * (2 * w / max(wires - 1, 1) - 1) + np.array([0, 0.18, 0]) for w in range(wires)]
        if insulators:
            for hpt in hs:
                m.box(hpt - np.array([0, 0.16, 0]), (0.07, 0.16, 0.07), None, colour=(0.75, 0.75, 0.72, 1))
        heads.append(hs)
    for k in range(len(P) - 1):
        for w in range(wires):
            a, b = heads[k][w], heads[k + 1][w]
            segs = 8
            pts = []
            for s in range(segs + 1):
                t = s / segs
                pts.append(a + (b - a) * t - np.array([0, sag * 4 * t * (1 - t), 0]))
            for s in range(segs):
                p0, p1 = pts[s], pts[s + 1]
                d = norm(p1 - p0)
                side = norm(np.cross(d, [0, 1, 0]))
                m.quad(p0 - side * wire_w, p1 - side * wire_w, p1 + side * wire_w, p0 + side * wire_w, None,
                       normal=(0, 1, 0), colour=tuple(wire_colour) + (1,), double=True)
                upn = norm(np.cross(side, d))
                m.quad(p0 - upn * wire_w, p1 - upn * wire_w, p1 + upn * wire_w, p0 + upn * wire_w, None,
                       normal=side, colour=tuple(wire_colour) + (1,), double=True)
    return m


def stairs(m, base, along, width, rise, run, steps, mat, tint=(1, 1, 1)):
    b = np.asarray(base, float)
    along = norm(np.asarray(along, float))
    right = np.array([along[2], 0, -along[0]])
    for s in range(steps):
        c = b + along * (run * (s + 0.5)) + np.array([0, 0, 0])
        mm = Mesh()
        mm.box((0, -0.5, 0), (width, rise * (s + 1) + 0.5, run), mat, colour=tuple(tint) + (1,))
        yaw = math.atan2(-along[0], along[2])
        from .geom import yaw_matrix
        m.extend(mm, yaw_matrix(-yaw), c)
    return m


# =============================================================================================
# Generic house

def house(m, W, D, floors=1, floor_h=3.0, wall_mat=None, roof="gable", roof_mat=None, pitch=32.0, overhang=0.45,
          win_mat=None, door_mat=None, tint=(1, 1, 1), roof_tint=(1, 1, 1), wall_tile=(3.0, 3.0),
          roof_tile=(2.0, 2.0), win_size=(0.9, 1.35), door_size=(1.1, 2.15), parapet=0.5, gable_mat=None,
          ridge_x=True, rng=None, windows_back=True, windows_sides=True, skip=0.0, ground_win_mat=None,
          roof_colour=(0.55, 0.52, 0.48), sill=0.95, n_front=None):
    """A box house: walls with baked occlusion, a roof of the given kind, windows on every
    facade, a door in the front (-z). Returns the roof top height."""
    H = floors * floor_h
    walls(m, rect(W, D), 0.0, H, wall_mat, tile=wall_tile, tint=tint)
    top = H
    if roof == "gable":
        top = gable_roof(m, W, D, H, pitch, roof_mat, gable_mat or wall_mat, overhang, roof_tile, wall_tile,
                         ridge_x=ridge_x, tint=roof_tint, gable_tint=tint)
    elif roof == "hip":
        top = hip_roof(m, W, D, H, pitch, roof_mat, overhang, roof_tile, tint=roof_tint)
    elif roof == "flat":
        top = flat_roof(m, rect(W, D), H, None, parapet, wall_mat, wall_tile, tint=tint, roof_colour=roof_colour)
        # parapet outer faces: walls continued
        if parapet > 0:
            m.prism(rect(W, D), H, H + parapet, wall_mat, tile=wall_tile, top=False, colour=tuple(tint) + (1,))
    elif roof == "shed":
        top = shed_roof(m, W, D, H, H + D * math.tan(math.radians(pitch)) * 0.5, roof_mat, overhang, roof_tile,
                        tint=roof_tint)
        # side gables of the shed (triangles)
        rise = D * math.tan(math.radians(pitch)) * 0.5
        for sx in (-1, 1):
            x = sx * W / 2
            tiled_poly(m, [np.array([x, H, -D / 2]), np.array([x, H, D / 2]), np.array([x, H + rise, D / 2])],
                       wall_mat, wall_tile, normal=(sx, 0, 0), colour=tuple(tint) + (1,))
        tiled_poly(m, [np.array([W / 2, H, D / 2]), np.array([-W / 2, H, D / 2]), np.array([-W / 2, H + rise, D / 2]),
                       np.array([W / 2, H + rise, D / 2])], wall_mat, wall_tile, normal=(0, 0, 1), colour=tuple(tint) + (1,))
    if win_mat:
        rng = rng or np.random.default_rng(0)
        door_at = W / 2 + rng.uniform(-W * 0.2, W * 0.2) if door_mat else None
        facade_openings(m, (-W / 2, 0, -D / 2), (1, 0, 0), W, (0, 0, -1), floors, floor_h, win_mat, door_mat,
                        n_per_floor=n_front, win_size=win_size, door_size=door_size, sill=sill, door_at=door_at,
                        rng=rng, skip=skip, ground_win_mat=ground_win_mat)
        if windows_back:
            facade_openings(m, (W / 2, 0, D / 2), (-1, 0, 0), W, (0, 0, 1), floors, floor_h, win_mat,
                            win_size=win_size, sill=sill, rng=rng, skip=skip + 0.2)
        if windows_sides:
            facade_openings(m, (W / 2, 0, -D / 2), (0, 0, 1), D, (1, 0, 0), floors, floor_h, win_mat,
                            win_size=win_size, sill=sill, rng=rng, skip=skip + 0.3)
            facade_openings(m, (-W / 2, 0, D / 2), (0, 0, -1), D, (-1, 0, 0), floors, floor_h, win_mat,
                            win_size=win_size, sill=sill, rng=rng, skip=skip + 0.3)
    return top
