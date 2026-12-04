"""Mesh building blocks of the kits: a mesh with per-vertex material, tint and pattern flags,
primitives (polygons, tiled quads, boxes, prisms, lathes, tubes, cards), transforms, and the
instancing accumulator that turns prototypes into one batch of geometry.

Conventions (the engine's, see tools/export_track.py):
- metres, y up; a vertex normal points to the visible side, and every triangle is wound so that
  cross(p1 - p0, p2 - p0) points the same way (the engine culls back faces with RT on);
- uv in 0..256 over the whole material (the engine clamps uv to the material: textures repeat
  only where faces are split at tile edges, see Mesh.tiled_quad);
- pattern: 5 textured opaque, 6 textured alpha-tested, 0 flat colour; bit 14 (SHADE) = vertex
  colour multiplies the texel (tinted materials, baked occlusion); bits 8..13 depth layer
  (coplanar decals such as windows on a wall).
"""

import math

import numpy as np

from . import lib

PAT_FLAT, PAT_TEX, PAT_ALPHA = 0, 5, 6
SHADE = 1 << 14


def norm(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def yaw_matrix(yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    # x' = x c - z s, z' = x s + z c (the VEG1 / placement convention)
    return np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]], float)


class Mesh:
    """Growing mesh. Materials by name (resolved by the kit library at export time); None =
    flat colour."""

    def __init__(self):
        self.P, self.N, self.UV, self.C, self.M, self.F = [], [], [], [], [], []
        self.T = []
        self.mats = []
        self._mid = {}

    # -- low level -------------------------------------------------------------------------
    def mat_id(self, name):
        if name is None:
            return -1
        if name not in self._mid:
            self._mid[name] = len(self.mats)
            self.mats.append(name)
        return self._mid[name]

    def vert(self, p, n, uv, colour, mat, pattern):
        self.P.append((float(p[0]), float(p[1]), float(p[2])))
        self.N.append((float(n[0]), float(n[1]), float(n[2])))
        self.UV.append((float(uv[0]), float(uv[1])))
        c = tuple(colour) + (1.0,) * (4 - len(colour))
        self.C.append(c)
        self.M.append(self.mat_id(mat) if isinstance(mat, str) or mat is None else mat)
        self.F.append(pattern)
        return len(self.P) - 1

    def tri(self, a, b, c):
        self.T.append((a, b, c))

    @staticmethod
    def pattern(mat, alpha=False, shade=True, layer=0):
        """Pattern word of a face: alpha test from the material (registry) or the argument;
        bit 14 on every textured kit face (vertex colour = tint x baked occlusion)."""
        if mat is None:
            return PAT_FLAT | (layer << 8)
        m = lib.MATERIALS.get(mat)
        if m is not None:
            alpha = alpha or m.alpha
        return (PAT_ALPHA if alpha else PAT_TEX) | (SHADE if shade else 0) | (layer << 8)

    # -- faces -----------------------------------------------------------------------------
    def poly(self, pts, uvs, mat, normal=None, colour=(1, 1, 1, 1), alpha=False, shade=True, layer=0,
             double=False, colours=None, normals=None):
        """Convex polygon (fan). normal: the visible side (default: the polygon's own)."""
        pts = [np.asarray(p, float) for p in pts]
        if len(pts) < 3:
            return
        if normal is None:
            normal = _newell(pts)
        normal = norm(normal)
        pat = self.pattern(mat, alpha, shade, layer)
        for side in ((1, -1) if double else (1,)):
            nn = normal * side
            idx = [self.vert(p, (normals[k] * side if normals is not None else nn), uv,
                             colours[k] if colours is not None else colour, mat, pat)
                   for k, (p, uv) in enumerate(zip(pts, uvs))]
            for k in range(1, len(pts) - 1):
                self.tri(idx[0], idx[k], idx[k + 1])
        return self

    def quad(self, p0, p1, p2, p3, mat, uv=((0, 256), (256, 256), (256, 0), (0, 0)), **kw):
        """p0 bottom-left, p1 bottom-right, p2 top-right, p3 top-left (seen from the visible
        side); uv image top = v 0."""
        return self.poly([p0, p1, p2, p3], list(uv), mat, **kw)

    def tiled_quad(self, o, eu, ev, mat, tile=(4.0, 4.0), uv0=(0.0, 0.0), normal=None, colour=(1, 1, 1, 1),
                   colour_fn=None, alpha=False, shade=True, layer=0, max_cells=400, uv_scale=(1.0, 1.0)):
        """Rectangle o + s*eu + t*ev (s, t in 0..1), textured with a tiling material repeated
        every tile = (metres along eu, along ev): split at the tile edges so every cell maps
        uv inside 0..256. uv0 = texture offset in metres (continuity between faces).
        colour_fn(point) -> rgba per vertex (baked occlusion, dirt)."""
        o, eu, ev = (np.asarray(x, float) for x in (o, eu, ev))
        Lu, Lv = np.linalg.norm(eu), np.linalg.norm(ev)
        if Lu < 1e-6 or Lv < 1e-6:
            return self
        du, dv = eu / Lu, ev / Lv
        tu, tv = max(tile[0], 1e-3), max(tile[1], 1e-3)
        su = _cuts(uv0[0], Lu, tu)
        sv = _cuts(uv0[1], Lv, tv)
        while (len(su) - 1) * (len(sv) - 1) > max_cells:
            tu *= 1.5
            tv *= 1.5
            su = _cuts(uv0[0], Lu, tu)
            sv = _cuts(uv0[1], Lv, tv)
        if normal is None:
            normal = np.cross(dv, du)  # visible side for o at bottom-left, eu right, ev up
        for i in range(len(su) - 1):
            for j in range(len(sv) - 1):
                a, b = su[i], su[i + 1]
                c, d = sv[j], sv[j + 1]
                # texture coordinate inside the tile of this cell
                ka = math.floor((uv0[0] + a) / tu + 1e-9)
                kc = math.floor((uv0[1] + c) / tv + 1e-9)
                ua = ((uv0[0] + a) / tu - ka) * 256 * uv_scale[0]
                ub = ((uv0[0] + b) / tu - ka) * 256 * uv_scale[0]
                vc = 256 - ((uv0[1] + c) / tv - kc) * 256 * uv_scale[1]
                vd = 256 - ((uv0[1] + d) / tv - kc) * 256 * uv_scale[1]
                q = [o + du * a + dv * c, o + du * b + dv * c, o + du * b + dv * d, o + du * a + dv * d]
                uvs = [(ua, vc), (ub, vc), (ub, vd), (ua, vd)]
                cols = [colour_fn(p) for p in q] if colour_fn else None
                self.poly(q, uvs, mat, normal=normal, colour=colour, colours=cols, alpha=alpha, shade=shade,
                          layer=layer)
        return self

    def card(self, base, up, right, width, height, mat, colour=(1, 1, 1, 1), alpha=True, double=True,
             normal=None, uv=((0, 256), (256, 256), (256, 0), (0, 0)), shade=True, top_colour=None):
        """Upright textured card: bottom centre at base, height along up, width along right."""
        base, up, right = (np.asarray(x, float) for x in (base, up, right))
        up, right = norm(up) * height, norm(right) * width * 0.5
        p0, p1 = base - right, base + right
        p2, p3 = p1 + up, p0 + up
        n = normal if normal is not None else np.cross(norm(up), norm(right))
        cols = None
        if top_colour is not None:
            cols = [colour, colour, top_colour, top_colour]
        self.poly([p0, p1, p2, p3], list(uv), mat, normal=n, colour=colour, colours=cols, alpha=alpha,
                  double=double, shade=shade)
        return self

    # -- solids ----------------------------------------------------------------------------
    def box(self, centre, size, mat=None, colour=(1, 1, 1, 1), tile=None, top_mat=None, bottom=False, yaw=0.0,
            shade=True, colour_fn=None, mats=None):
        """Axis box (yawed): size (sx, sy, sz), centre of the bottom face at `centre`.
        mats: per face {'top','bottom','side','front','back','left','right'}."""
        c = np.asarray(centre, float)
        R = yaw_matrix(yaw)
        sx, sy, sz = size
        ex, ey, ez = R @ np.array([sx / 2, 0, 0]), np.array([0, sy, 0.0]), R @ np.array([0, 0, sz / 2])
        mats = mats or {}
        faces = [("front", c - ez - ex, 2 * ex, ey), ("back", c + ez + ex, -2 * ex, ey),
                 ("right", c - ez + ex, 2 * ez, ey), ("left", c + ez - ex, -2 * ez, ey)]
        for name, o, eu, ev in faces:
            m = mats.get(name, mats.get("side", mat))
            if tile:
                self.tiled_quad(o, eu, ev, m, tile=tile, colour=colour, shade=shade, colour_fn=colour_fn)
            else:
                self.quad(o, o + eu, o + eu + ev, o + ev, m, colour=colour, shade=shade)
        top = c + ey
        tm = mats.get("top", top_mat if top_mat is not None else mat)
        q = [top - ex - ez, top - ex + ez, top + ex + ez, top + ex - ez]
        if tile:
            self.tiled_quad(q[0], q[3] - q[0], q[1] - q[0], tm, tile=tile, normal=(0, 1, 0), colour=colour,
                            shade=shade)
        else:
            self.quad(q[0], q[3], q[2], q[1], tm, normal=(0, 1, 0), colour=colour, shade=shade)
        if bottom:
            b = [c - ex - ez, c + ex - ez, c + ex + ez, c - ex + ez]
            self.quad(b[0], b[1], b[2], b[3], mats.get("bottom", mat), normal=(0, -1, 0), colour=colour, shade=shade)
        return self

    def prism(self, poly, y0, y1, side_mat, top_mat=None, tile=(4.0, 4.0), colour=(1, 1, 1, 1), top=True,
              bottom=False, colour_fn=None, shade=True, top_tile=None, continuous_u=True, top_colour=None):
        """Vertical extrusion of a 2D polygon [(x, z)] from y0 to y1: tiled side walls with
        outward normals, optional top / bottom caps (ear clipping)."""
        poly = [np.asarray(p, float) for p in poly]
        ccw = _signed_area(poly) > 0
        n = len(poly)
        u = 0.0
        for k in range(n):
            a, b = poly[k], poly[(k + 1) % n]
            e = b - a
            L = np.linalg.norm(e)
            if L < 1e-6:
                continue
            # outward: for a CCW polygon in (x, z) the outward normal of edge e is (e.z, -e.x)
            out = np.array([e[1], 0.0, -e[0]]) / L * (1 if ccw else -1)
            o = np.array([a[0], y0, a[1]])
            self.tiled_quad(o, np.array([e[0], 0, e[1]]), np.array([0, y1 - y0, 0]), side_mat, tile=tile,
                            uv0=(u if continuous_u else 0.0, 0.0), normal=out, colour=colour,
                            colour_fn=colour_fn, shade=shade)
            u += L
        if top:
            self.cap(poly, y1, top_mat if top_mat is not None else side_mat, up=True, tile=top_tile or tile,
                     colour=top_colour or colour, shade=shade)
        if bottom:
            self.cap(poly, y0, side_mat, up=False, tile=top_tile or tile, colour=colour, shade=shade)
        return self

    def cap(self, poly, y, mat, up=True, tile=(4.0, 4.0), colour=(1, 1, 1, 1), shade=True, alpha=False):
        """Horizontal polygon at height y (ear clipping), uv from x / z over the tile."""
        tris = triangulate([np.asarray(p, float) for p in poly])
        nrm = (0, 1, 0) if up else (0, -1, 0)
        for t in tris:
            pts = [np.array([p[0], y, p[1]]) for p in t]
            cx = min(p[0] for p in t)
            cz = min(p[1] for p in t)
            ox, oz = math.floor(cx / tile[0]) * tile[0], math.floor(cz / tile[1]) * tile[1]
            uvs = [((p[0] - ox) / tile[0] * 256, (p[1] - oz) / tile[1] * 256) for p in t]
            if max(max(a for a, _ in uvs), max(b for _, b in uvs)) > 256.5:
                # spans more than one tile: scale into one (caps are small)
                mu = max(max(a for a, _ in uvs), max(b for _, b in uvs))
                uvs = [(a * 256 / mu, b * 256 / mu) for a, b in uvs]
            self.poly(pts, uvs, mat, normal=nrm, colour=colour, shade=shade, alpha=alpha)
        return self

    def lathe(self, profile, segments, mat, u_tiles=1, v_tiles=1, colour=(1, 1, 1, 1), centre=(0, 0, 0),
              colour_fn=None, shade=True, phase=0.0, scale_xz=(1.0, 1.0), smooth=True, cap_top=False,
              v_range=(0.0, 256.0), alpha=False):
        """Surface of revolution of profile [(r, y)] (bottom to top) around the y axis through
        centre. u around (u_tiles repeats), v along the profile (top = v 0). Smooth normals."""
        c = np.asarray(centre, float)
        prof = [(float(r), float(y)) for r, y in profile]
        seg = max(3, int(segments))
        per = max(1, seg // max(1, u_tiles))
        # arc length along the profile for v
        s = [0.0]
        for k in range(1, len(prof)):
            s.append(s[-1] + math.hypot(prof[k][0] - prof[k - 1][0], prof[k][1] - prof[k - 1][1]))
        total = max(s[-1], 1e-6)
        vt = max(1, v_tiles)
        # profile normals (r, y) at each profile point
        pn = []
        for k in range(len(prof)):
            a = prof[max(k - 1, 0)]
            b = prof[min(k + 1, len(prof) - 1)]
            dr, dy = b[0] - a[0], b[1] - a[1]
            ln = math.hypot(dr, dy) or 1.0
            pn.append((dy / ln, -dr / ln))
        sx, sz = scale_xz
        for i in range(seg):
            th0 = phase + 2 * math.pi * i / seg
            th1 = phase + 2 * math.pi * (i + 1) / seg
            u0 = (i % per) / per * 256
            u1 = u0 + 256 / per
            for j in range(len(prof) - 1):
                (r0, y0), (r1, y1) = prof[j], prof[j + 1]
                if r0 < 1e-6 and r1 < 1e-6:
                    continue
                f0, f1 = s[j] / total * vt, s[j + 1] / total * vt
                kk = math.floor(f0 + 1e-9)
                va = v_range[0] + (f0 - kk) * (v_range[1] - v_range[0])
                vb = v_range[0] + (f1 - kk) * (v_range[1] - v_range[0])
                vb = min(vb, v_range[1])
                pts, nrms, uvs = [], [], []
                for (r, y, (nr, ny), v, th, uu) in ((r0, y0, pn[j], va, th0, u0), (r0, y0, pn[j], va, th1, u1),
                                                    (r1, y1, pn[j + 1], vb, th1, u1), (r1, y1, pn[j + 1], vb, th0, u0)):
                    ct, st = math.cos(th), math.sin(th)
                    pts.append(c + np.array([r * ct * sx, y, r * st * sz]))
                    nrms.append(norm(np.array([nr * ct / max(sx, 1e-6), ny, nr * st / max(sz, 1e-6)])))
                    uvs.append((uu, 256.0 - v))
                # quad order: bottom-left, bottom-right, top-right, top-left seen from outside.
                # Going around with increasing theta (x -> z) seen from outside is right-to-left
                # in a left-handed y-up view, so the winding is fixed by the normals (poly()).
                face_n = norm(sum(nrms))
                cols = [colour_fn(p) for p in pts] if colour_fn else None
                if r0 < 1e-6 or r1 < 1e-6:
                    if r1 < 1e-6:
                        self.poly([pts[0], pts[1], pts[2]], [uvs[0], uvs[1], uvs[2]], mat, normal=face_n,
                                  colour=colour, colours=cols[:3] if cols else None,
                                  normals=nrms[:3] if smooth else None, shade=shade, alpha=alpha)
                    else:
                        self.poly([pts[0], pts[2], pts[3]], [uvs[0], uvs[2], uvs[3]], mat, normal=face_n,
                                  colour=colour, colours=[cols[0], cols[2], cols[3]] if cols else None,
                                  normals=[nrms[0], nrms[2], nrms[3]] if smooth else None, shade=shade, alpha=alpha)
                else:
                    self.poly(pts, uvs, mat, normal=face_n, colour=colour, colours=cols,
                              normals=nrms if smooth else None, shade=shade, alpha=alpha)
        if cap_top and prof[-1][0] > 1e-6:
            r, y = prof[-1]
            ring = [(c[0] + r * math.cos(phase + 2 * math.pi * i / seg) * sx,
                     c[2] + r * math.sin(phase + 2 * math.pi * i / seg) * sz) for i in range(seg)]
            self.cap(ring, c[1] + y, mat, up=True, tile=(2 * r, 2 * r), colour=colour, shade=shade)
        return self

    def tube(self, path, radii, sides, mat, colour=(1, 1, 1, 1), u_tiles=1, v_len=None, shade=True, cap=False,
             colour_fn=None):
        """Generalised cylinder along a 3D polyline (parallel-transport frames). v along the
        path: 0..256 over v_len metres (default the whole path, stretched)."""
        path = [np.asarray(p, float) for p in path]
        if len(path) < 2:
            return self
        T = [norm(path[min(k + 1, len(path) - 1)] - path[max(k - 1, 0)]) for k in range(len(path))]
        a = np.cross(T[0], [0, 1, 0]) if abs(T[0][1]) < 0.95 else np.cross(T[0], [1, 0, 0])
        A = [norm(a)]
        for k in range(1, len(path)):
            q = A[-1] - T[k] * np.dot(A[-1], T[k])
            A.append(norm(q) if np.linalg.norm(q) > 1e-6 else norm(np.cross(T[k], [1, 0, 0])))
        B = [norm(np.cross(T[k], A[k])) for k in range(len(path))]
        L = [0.0]
        for k in range(1, len(path)):
            L.append(L[-1] + np.linalg.norm(path[k] - path[k - 1]))
        vl = v_len or max(L[-1], 1e-6)
        per = max(1, sides // max(1, u_tiles))
        for k in range(len(path) - 1):
            v0 = min(L[k] / vl, 1.0) * 256
            v1 = min(L[k + 1] / vl, 1.0) * 256
            for s in range(sides):
                a0 = 2 * math.pi * s / sides
                a1 = 2 * math.pi * (s + 1) / sides
                u0 = (s % per) / per * 256
                u1 = u0 + 256 / per
                ring = []
                for (kk, ang) in ((k, a0), (k, a1), (k + 1, a1), (k + 1, a0)):
                    nn = math.cos(ang) * A[kk] + math.sin(ang) * B[kk]
                    ring.append((path[kk] + radii[kk] * nn, nn))
                pts = [p for p, _ in ring]
                nrms = [n for _, n in ring]
                uvs = [(u0, 256 - v0), (u1, 256 - v0), (u1, 256 - v1), (u0, 256 - v1)]
                cols = [colour_fn(p) for p in pts] if colour_fn else None
                self.poly(pts, uvs, mat, normal=norm(sum(nrms)), colour=colour, colours=cols, normals=nrms,
                          shade=shade)
        if cap:
            end = path[-1]
            ring = [end + radii[-1] * (math.cos(2 * math.pi * s / sides) * A[-1] + math.sin(2 * math.pi * s / sides) * B[-1])
                    for s in range(sides)]
            self.poly(ring, [(128, 128)] * sides, mat, normal=T[-1], colour=colour, shade=shade)
        return self

    # -- assembly --------------------------------------------------------------------------
    def extend(self, other, M=None, t=(0, 0, 0), colour_mul=None):
        """Appends another mesh, transformed by the 3x3 matrix M and translation t (normals by
        the inverse transpose)."""
        base = len(self.P)
        remap = [self.mat_id(n) for n in other.mats]
        P = np.asarray(other.P, float).reshape(-1, 3)
        N = np.asarray(other.N, float).reshape(-1, 3)
        if M is not None:
            M = np.asarray(M, float)
            P = P @ M.T
            Ni = np.linalg.inv(M).T
            N = N @ Ni.T
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        P = P + np.asarray(t, float)
        self.P.extend(map(tuple, P))
        self.N.extend(map(tuple, N))
        self.UV.extend(other.UV)
        if colour_mul is not None:
            cm = np.asarray(colour_mul, float)
            self.C.extend(tuple(np.asarray(c) * np.concatenate([cm, [1.0]])[:4]) for c in other.C)
        else:
            self.C.extend(other.C)
        self.M.extend(remap[m] if m >= 0 else -1 for m in other.M)
        self.F.extend(other.F)
        self.T.extend((a + base, b + base, c + base) for a, b, c in other.T)
        return self

    def tri_count(self):
        return len(self.T)

    def proto(self, name="", **info):
        return Proto.from_mesh(self, name, **info)


def _cuts(offset, L, tile):
    """Cut positions (metres from 0) of a span of length L at tile edges (offset = texture
    position of 0)."""
    cuts = [0.0]
    k = math.floor(offset / tile + 1e-9) + 1
    while True:
        x = k * tile - offset
        if x >= L - 1e-6:
            break
        if x > 1e-6:
            cuts.append(x)
        k += 1
    cuts.append(L)
    return cuts


def _newell(pts):
    n = np.zeros(3)
    for k in range(len(pts)):
        a, b = pts[k], pts[(k + 1) % len(pts)]
        n += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])])
    # Newell gives the normal of a counter-clockwise polygon (right-handed); our visible side
    # is cross(p1 - p0, p2 - p0): use that orientation.
    g = np.cross(np.asarray(pts[1]) - pts[0], np.asarray(pts[2]) - pts[0])
    if np.dot(n, g) < 0:
        n = -n
    return n


def _signed_area(poly):
    a = 0.0
    for k in range(len(poly)):
        x0, z0 = poly[k][0], poly[k][1]
        x1, z1 = poly[(k + 1) % len(poly)][0], poly[(k + 1) % len(poly)][1]
        a += x0 * z1 - x1 * z0
    return a / 2


def triangulate(poly):
    """Ear clipping of a simple 2D polygon [(x, z)] -> list of triangles (3 points each)."""
    pts = [np.asarray(p, float) for p in poly]
    if len(pts) < 3:
        return []
    if _signed_area(pts) < 0:
        pts = pts[::-1]
    idx = list(range(len(pts)))
    out = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        found = False
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cr <= 1e-12:
                continue
            ok = True
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                if _in_tri(pts[j], a, b, c):
                    ok = False
                    break
            if ok:
                out.append((a, b, c))
                idx.pop(k)
                found = True
                break
        if not found:
            break
    if len(idx) == 3:
        out.append(tuple(pts[i] for i in idx))
    return out


def _in_tri(p, a, b, c):
    def s(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1, d2, d3 = s(p, a, b), s(p, b, c), s(p, c, a)
    neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (neg and pos)


# =============================================================================================
# Prototypes and instancing

class Proto:
    """Finalised mesh arrays (numpy) of one element variant, with its footprint."""

    def __init__(self):
        self.name = ""
        self.info = {}

    @classmethod
    def from_mesh(cls, mesh, name="", **info):
        pr = cls()
        pr.name = name
        pr.info = dict(info)
        pr.P = np.asarray(mesh.P, np.float32).reshape(-1, 3)
        pr.N = np.asarray(mesh.N, np.float32).reshape(-1, 3)
        pr.UV = np.asarray(mesh.UV, np.float32).reshape(-1, 2)
        pr.C = np.clip(np.asarray(mesh.C, np.float32).reshape(-1, 4), 0, 1)
        pr.M = np.asarray(mesh.M, np.int32)
        pr.F = np.asarray(mesh.F, np.uint32)
        pr.T = np.asarray(mesh.T, np.int64).reshape(-1, 3)
        pr.mats = list(mesh.mats)
        pr.fix_winding()
        pr._bounds()
        return pr

    def fix_winding(self):
        """Every triangle wound so that cross(p1 - p0, p2 - p0) agrees with its vertex normals
        (the visible side)."""
        if not len(self.T):
            return
        p0, p1, p2 = self.P[self.T[:, 0]], self.P[self.T[:, 1]], self.P[self.T[:, 2]]
        g = np.cross(p1 - p0, p2 - p0)
        n = self.N[self.T[:, 0]] + self.N[self.T[:, 1]] + self.N[self.T[:, 2]]
        flip = (g * n).sum(1) < 0
        self.T[flip] = self.T[flip][:, [0, 2, 1]]

    def _bounds(self):
        if len(self.P):
            self.lo, self.hi = self.P.min(0), self.P.max(0)
        else:
            self.lo = self.hi = np.zeros(3, np.float32)
        r = np.hypot(self.P[:, 0], self.P[:, 2]) if len(self.P) else np.zeros(1)
        self.radius = float(r.max()) if len(r) else 0.0
        self.height = float(self.hi[1] - self.lo[1])

    def tris(self):
        return len(self.T)

    def tintable(self):
        """Vertices whose material takes the placement tint (painted neutral)."""
        if not hasattr(self, "_tint_mask"):
            ok = np.array([getattr(lib.MATERIALS.get(n), "tint", False) for n in self.mats] + [False], bool)
            self._tint_mask = ok[np.where(self.M >= 0, self.M, len(self.mats))] & ((self.F & SHADE) != 0)
        return self._tint_mask

    def footprint(self):
        """Half extents in x / z and radius (metres), for collision of placements."""
        return float(max(abs(self.lo[0]), abs(self.hi[0]))), float(max(abs(self.lo[2]), abs(self.hi[2]))), self.radius


class Batch:
    """Accumulates placed prototypes into one set of arrays with a global material table."""

    def __init__(self):
        self.parts = {k: [] for k in ("P", "N", "UV", "C", "M", "F", "T")}
        self.mats = []
        self._mid = {}
        self.nv = 0
        self.groups = []  # (category, band, first triangle, triangle count)
        self.nt = 0

    def mat_id(self, name):
        if name not in self._mid:
            self._mid[name] = len(self.mats)
            self.mats.append(name)
        return self._mid[name]

    def add(self, pr, pos, yaw=0.0, scale=1.0, tint=None, category="misc", band="near", sy=None, mirror=False):
        """Places prototype pr: scaled (uniform, or sy for height), mirrored in x, rotated by
        yaw (x' = x c - z s), moved to pos. tint (rgb) multiplies vertex colours of shaded
        (bit 14) vertices."""
        if not len(pr.T):
            return 0
        S = np.diag([scale * (-1 if mirror else 1), scale if sy is None else sy, scale])
        M = yaw_matrix(yaw) @ S
        P = pr.P.astype(np.float64) @ M.T + np.asarray(pos, float)
        Ni = np.linalg.inv(M).T
        N = pr.N.astype(np.float64) @ Ni.T
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        T = pr.T.copy()
        if mirror:
            T = T[:, [0, 2, 1]]
        C = pr.C.copy()
        if tint is not None:
            C[pr.tintable(), :3] *= np.asarray(tint, np.float32)[:3]
        remap = np.array([self.mat_id(n) for n in pr.mats] + [-1], np.int32)
        M_ = remap[np.where(pr.M >= 0, pr.M, len(pr.mats))]
        for k, a in (("P", P.astype(np.float32)), ("N", N.astype(np.float32)), ("UV", pr.UV), ("C", C),
                     ("M", M_), ("F", pr.F), ("T", T + self.nv)):
            self.parts[k].append(a)
        self.groups.append((category, band, self.nt, len(T)))
        self.nv += len(P)
        self.nt += len(T)
        return len(T)

    def add_mesh(self, mesh, category="misc", band="near"):
        pr = Proto.from_mesh(mesh)
        return self.add(pr, (0, 0, 0), category=category, band=band)

    def arrays(self):
        out = {}
        for k, lst in self.parts.items():
            if lst:
                out[k] = np.concatenate(lst)
            else:
                shape = {"P": (0, 3), "N": (0, 3), "UV": (0, 2), "C": (0, 4), "M": (0,), "F": (0,), "T": (0, 3)}[k]
                out[k] = np.zeros(shape, np.float32 if k in "PNUVC" else np.int64)
        out["mats"] = list(self.mats)
        return out
