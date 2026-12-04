r"""CPU hole finder: renders an exported .scrm with a software rasteriser (numpy) that follows
the engine's camera, projection and culling, and counts background pixels that should have
been covered by geometry ("see-through" glitches: the sky panorama's bottom rows - green or
light blue - showing through the track or a car).

The rasteriser emulates the GPU, not an ideal renderer: positions are snapped to 1/256 pixel
(D3D fixed point), pixel centres are tested with integer edge functions and the D3D top-left
rule, clockwise triangles are front faces (CULL_MODE_BACK), near / far planes at 0.1 / 3000 m,
62 degree vertical field of view, alpha test of material type 64 (pattern 6) with nearest
texels and the leaf-card cut of rebuilt plants. Shared edges are watertight exactly as on the
GPU; T-junctions and real gaps leak exactly where pixel centres fall into them.

Track views (racing line 0, as the engine computes it):
    chase    eye 9 m behind on the line + 2.6 m, looking 6 m ahead of the car + 1 m (engine)
    low      0.9 m above the line looking ahead, 3 degrees down (bumper view)
    side     1.4 m above the line looking left / right across the road edge, 12 degrees down
    static   the engine's trackside camera (9 m right, 4 m up, every 160 m)
Every background pixel below the horizon is classified by its view ray:
    backface  a back face is the nearest surface with culling off: we look through a missing
              or inverted face into the underside / inside of the world        -> hole
    crack     the ray dives under the surface map (1 m cells, 3x3 floor) right where the
              surrounding surface is (within 1.5x + 1 m of its depth): a gap between pieces
                                                                                 -> hole
    void      the ray dives under the surface map much farther away: it fell through an area
              with no ground at all (infields, valleys, behind walls)           -> hole
    alpha     covered by an alpha-tested surface, every fragment cut away (fences, foliage)
    edge      the ray leaves the end of the terrain while above it: the edge of the world
              (binned by the distance where it leaves the terrain: < 150 m, farther)
Car views: each model alone at the origin (body + wheels, lamps off), cameras at the in-game
heights 1.7 / 2.6 / 4 m and 5.8 / 9 / 16 m away, 24 directions:
    inside    pixels whose nearest surface is a back face: we see into the car (open mesh)
    enclosed  background pixels enclosed by the car's own pixels (not reachable from the image
              border through background): see-through slits, or legit gaps (wing, arches)

Usage (from the project root, tools\.venv python):
    hole_finder.py track work\MAP1.scrm [--label L] [--out DIR] [--step 20] [--res 480x270]
                   [--jobs 6] [--kinds chase,low,side,static] [--sheet 12]
    hole_finder.py cars work\MAP1.scrm [--label L] [--out DIR] [--res 480x270] [--jobs 6]
    hole_finder.py view work\MAP1.scrm --eye X,Y,Z --target X,Y,Z [--png out.png]
    hole_finder.py selftest
Writes DIR/<label>_track.json (per view counts and clusters) and DIR/<label>_track.png (contact
sheet of the worst views; magenta backface, red crack, dark red void, orange alpha, yellow
edge < 150 m, olive edge farther, sky blue sky). Track views run in worker processes at
below-normal priority. Validated by `selftest` (watertight shared edges and fans, top-left ties
on pixel centres, culling direction) and on MAP1 seams (see the glitch-fixes plan).
"""

import json
import math
import os
import struct
import sys

import numpy as np

NEAR, FAR = 0.1, 3000.0
SUB = 256              # sub-pixel steps per pixel (D3D: 8 bits of fixed point)
GUARD = 16.0           # guard band (NDC units) for clipping huge triangles near the camera
FOVY = math.radians(62.0)
CHUNK = 3_000_000      # candidate pixels evaluated at once

VERT = np.dtype([("pos", "<f4", 3), ("nrm", "<f4", 3), ("uv", "<f4", 2), ("color", "<u4"),
                 ("pattern", "<u4"), ("base", "<u4"), ("size", "<u4")])

KIND_TRACK, KIND_BODY, KIND_TYRE, KIND_HUB = 0, 1, 2, 3


def below_normal_priority():
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


# ---------------------------------------------------------------------------------------------
# .scrm

class Scrm:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            head = f.read(60)
            assert head[:4] == b"SCRM", path
            self.version = struct.unpack_from("<I", head, 4)[0]
            nv, ni, np_, aw, ah, npaths = struct.unpack_from("<6I", head, 8)
            self.sky_row = struct.unpack_from("<I", head, 32)[0]
            self.fog = struct.unpack_from("<3f", head, 36)
            self.parts = []
            for _ in range(np_):
                b = f.read(64)
                name = b[:32].split(b"\0")[0].decode()
                s, n, kind, owner = struct.unpack_from("<4I", b, 32)
                off = struct.unpack_from("<4f", b, 48)
                self.parts.append(dict(name=name, start=s, count=n, kind=kind, owner=owner,
                                       offset=off[:3], radius=off[3]))
            o = 60 + 64 * np_
        self.V = np.fromfile(path, dtype=VERT, count=nv, offset=o)
        o += 48 * nv
        self.I = np.fromfile(path, dtype="<u4", count=ni, offset=o)
        o += 4 * ni
        self.atlas = np.fromfile(path, dtype=np.uint8, count=aw * ah * 4, offset=o).reshape(ah * aw, 4)
        o += aw * ah * 4
        self.paths = []
        with open(path, "rb") as f:
            f.seek(o)
            for _ in range(npaths):
                n = struct.unpack("<I", f.read(4))[0]
                k = 4 if self.version >= 5 else 3
                self.paths.append(np.frombuffer(f.read(4 * k * n), dtype="<f4").reshape(n, k).astype(np.float64))

    def part(self, kind, owner=0):
        return [p for p in self.parts if p["kind"] == kind and (kind == KIND_TRACK or p["owner"] == owner)]

    def tris(self, part):
        t = self.I[part["start"]:part["start"] + part["count"]].reshape(-1, 3)
        return t


# ---------------------------------------------------------------------------------------------
# Camera (DirectXMath LookAtLH + PerspectiveFovLH, reversed Z with near 0.1 / far 3000)

class Camera:
    def __init__(self, eye, target, W, H, fovy=FOVY):
        eye, target = np.asarray(eye, np.float64), np.asarray(target, np.float64)
        z = target - eye
        z /= np.linalg.norm(z)
        x = np.cross((0.0, 1.0, 0.0), z)
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        self.eye, self.R = eye, np.stack([x, y, z])
        self.W, self.H = W, H
        self.ch = 1.0 / math.tan(fovy / 2)
        self.cw = self.ch / (W / H)

    def to_view(self, P):
        """World -> view space, elementwise (identical inputs give identical outputs)."""
        d0, d1, d2 = P[:, 0] - self.eye[0], P[:, 1] - self.eye[1], P[:, 2] - self.eye[2]
        R = self.R
        return np.stack([d0 * R[0, 0] + d1 * R[0, 1] + d2 * R[0, 2],
                         d0 * R[1, 0] + d1 * R[1, 1] + d2 * R[1, 2],
                         d0 * R[2, 0] + d1 * R[2, 1] + d2 * R[2, 2]], axis=1)

    def rays(self):
        """World-space unit ray through every pixel centre, (H*W, 3)."""
        px = (np.arange(self.W) + 0.5) / self.W * 2 - 1
        py = 1 - (np.arange(self.H) + 0.5) / self.H * 2
        gx, gy = np.meshgrid(px / self.cw, py / self.ch)
        d = gx.reshape(-1, 1) * self.R[0] + gy.reshape(-1, 1) * self.R[1] + self.R[2]
        return d / np.linalg.norm(d, axis=1, keepdims=True)


# ---------------------------------------------------------------------------------------------
# Rasteriser

def _clip_poly(poly, plane):
    out = []
    n = len(poly)
    for i in range(n):
        P, Q = poly[i], poly[(i + 1) % n]
        dp, dq = plane(P), plane(Q)
        if dp >= 0:
            out.append(P)
        if (dp >= 0) != (dq >= 0):
            # Canonical direction: the neighbouring triangle gets the very same point.
            A, B, da, db = (P, Q, dp, dq) if P < Q else (Q, P, dq, dp)
            t = da / (da - db)
            out.append(tuple(a + (b - a) * t for a, b in zip(A, B)))
    return out


def setup(cam, Pw, attr, tris, tri_ids, flags):
    """Transforms, culls and clips triangles. Pw: (N,3) world positions; attr: (N,3) per-vertex
    (u, v, alpha); tris: (T,3) vertex indices; tri_ids: (T,) ids; flags: (T,) per-triangle bits
    (1 = alpha test, 2 = leaf card). Returns screen triangles: X, Y (T,3) int64 sub-pixels,
    Z (T,3) view depth, UVA (T,3,3), ids, flags, front (bool)."""
    W, H, cw, ch = cam.W, cam.H, cam.cw, cam.ch
    Pv = cam.to_view(Pw)
    a, b, c = Pv[tris[:, 0]], Pv[tris[:, 1]], Pv[tris[:, 2]]
    tv = np.stack([a, b, c], axis=1)                                  # (T,3,3)
    x, y, z = tv[..., 0], tv[..., 1], tv[..., 2]
    out = ((z < NEAR).all(1) | (z > FAR).all(1) |
           (x * cw > z).all(1) | (-x * cw > z).all(1) | (y * ch > z).all(1) | (-y * ch > z).all(1))
    keep = ~out & np.isfinite(tv).all((1, 2))   # NaN vertices: the GPU drops the triangle
    tv, tris, tri_ids, flags = tv[keep], tris[keep], tri_ids[keep], flags[keep]
    x, y, z = tv[..., 0], tv[..., 1], tv[..., 2]
    need = ((z < NEAR) | (z > FAR) | (np.abs(x * cw) > GUARD * z) | (np.abs(y * ch) > GUARD * z)).any(1)
    ua = attr[tris]                                                    # (T,3,3)

    def project(xv, yv, zv):
        sx = np.rint(((xv * cw / zv) * 0.5 + 0.5) * W * SUB).astype(np.int64)
        sy = np.rint((0.5 - (yv * ch / zv) * 0.5) * H * SUB).astype(np.int64)
        return sx, sy

    s = ~need
    X, Y = project(x[s], y[s], z[s])
    Z, UVA, IDS, FL = z[s], ua[s], tri_ids[s], flags[s]
    # Triangles crossing the near / far planes or the guard band: clipped in view space.
    cx, cy, cz, cuva, cid, cfl = [], [], [], [], [], []
    planes = (lambda p: p[2] - NEAR, lambda p: FAR - p[2],
              lambda p: GUARD * p[2] + p[0] * cw, lambda p: GUARD * p[2] - p[0] * cw,
              lambda p: GUARD * p[2] + p[1] * ch, lambda p: GUARD * p[2] - p[1] * ch)
    for k in np.nonzero(need)[0]:
        poly = [tuple(tv[k, j]) + tuple(ua[k, j]) for j in range(3)]
        for pl in planes:
            poly = _clip_poly(poly, pl)
            if len(poly) < 3:
                break
        if len(poly) < 3:
            continue
        for t in range(1, len(poly) - 1):
            tri = (poly[0], poly[t], poly[t + 1])
            cx.append([p[0] for p in tri])
            cy.append([p[1] for p in tri])
            cz.append([p[2] for p in tri])
            cuva.append([p[3:6] for p in tri])
            cid.append(tri_ids[k])
            cfl.append(flags[k])
    if cx:
        cxx, cyy = project(np.array(cx), np.array(cy), np.array(cz))
        X, Y = np.concatenate([X, cxx]), np.concatenate([Y, cyy])
        Z = np.concatenate([Z, np.array(cz)])
        UVA = np.concatenate([UVA, np.array(cuva)])
        IDS = np.concatenate([IDS, np.array(cid, dtype=IDS.dtype)])
        FL = np.concatenate([FL, np.array(cfl, dtype=FL.dtype)])
    A = (X[:, 1] - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (Y[:, 1] - Y[:, 0])
    front = A > 0       # clockwise on screen (y down) = front face (D3D default)
    nz = A != 0
    X, Y, Z, UVA, IDS, FL, front, A = X[nz], Y[nz], Z[nz], UVA[nz], IDS[nz], FL[nz], front[nz], A[nz]
    # Back faces: reversed so the edge functions have one sign; rasterised for classification.
    back = ~front
    for arr in (X, Y, Z, UVA):
        arr[back, 1], arr[back, 2] = arr[back, 2].copy(), arr[back, 1].copy()
    return X, Y, Z, UVA, IDS, FL, front


def rasterise(cam, X, Y, Z, UVA, FL, atlas_alpha, atlas_rgb, base, size):
    """Fragments of all triangles: returns pix, inv_z, tri (row in the inputs), b1, b2 for the
    fragments that pass the alpha test, and the pixels of fragments the alpha test cut."""
    W, H = cam.W, cam.H
    xmin, xmax = X.min(1), X.max(1)
    ymin, ymax = Y.min(1), Y.max(1)
    px0 = np.maximum(0, -((-(xmin - SUB // 2)) // SUB))
    px1 = np.minimum(W - 1, (xmax - SUB // 2) // SUB)
    py0 = np.maximum(0, -((-(ymin - SUB // 2)) // SUB))
    py1 = np.minimum(H - 1, (ymax - SUB // 2) // SUB)
    bw, bh = px1 - px0 + 1, py1 - py0 + 1
    ok = (bw > 0) & (bh > 0)
    area = np.where(ok, bw * bh, 0)
    # Edge a->b: E = (bx-ax)(py-ay) - (by-ay)(px-ax); inside: E > 0, or E == 0 on a top / left
    # edge (top: dy == 0 and dx > 0; left: dy < 0) - the D3D rule, watertight on shared edges.
    ex = [X[:, (k + 1) % 3] - X[:, k] for k in range(3)]
    ey = [Y[:, (k + 1) % 3] - Y[:, k] for k in range(3)]
    bias = [np.where((ey[k] < 0) | ((ey[k] == 0) & (ex[k] > 0)), 0, 1) for k in range(3)]
    A = (ex[0] * (Y[:, 2] - Y[:, 0]) - ey[0] * (X[:, 2] - X[:, 0])).astype(np.float64)
    frags, cut = [], []
    caps = [1 << k for k in range(0, 18)] + [W * H]
    lo = 0
    for cap in caps:
        sel = np.nonzero((area > lo) & (area <= cap))[0]
        lo = cap
        if len(sel) == 0:
            continue
        per = max(1, CHUNK // cap)
        kk = np.arange(cap)
        for c0 in range(0, len(sel), per):
            t = sel[c0:c0 + per]
            w = bw[t][:, None]
            kx, ky = kk[None, :] % w, kk[None, :] // w
            valid = ky < bh[t][:, None]
            pxi = px0[t][:, None] + kx
            pyi = py0[t][:, None] + ky
            cxs, cys = pxi * SUB + SUB // 2, pyi * SUB + SUB // 2
            e = []
            for k in range(3):
                ek = ex[k][t][:, None] * (cys - Y[t, k][:, None]) - ey[k][t][:, None] * (cxs - X[t, k][:, None])
                valid &= ek - bias[k][t][:, None] >= 0
                e.append(ek)
            r, col = np.nonzero(valid)
            if len(r) == 0:
                continue
            ti = t[r]
            # Barycentric weights of vertices 0, 1, 2 = edge functions opposite each vertex.
            b0 = e[1][r, col] / A[ti]
            b1 = e[2][r, col] / A[ti]
            b2 = 1.0 - b0 - b1
            iz = b0 / Z[ti, 0] + b1 / Z[ti, 1] + b2 / Z[ti, 2]
            pix = pyi[r, col] * W + pxi[r, col]
            fl = FL[ti]
            m = (fl & 1) != 0
            if m.any():
                # Alpha test: perspective-correct uv, nearest texel of the material rectangle.
                q = np.nonzero(m)[0]
                tq = ti[q]
                wq = np.stack([b0[q] / Z[tq, 0], b1[q] / Z[tq, 1], b2[q] / Z[tq, 2]], 1) / iz[q][:, None]
                uva = (UVA[tq] * wq[:, :, None]).sum(1)
                mu, mv = size[tq] & 0xFFFF, size[tq] >> 16
                tu = np.clip(np.floor(uva[:, 0] * (mu + 1) / 256.0), 0, mu).astype(np.int64)
                tv = np.clip(np.floor(uva[:, 1] * (mv + 1) / 256.0), 0, mv).astype(np.int64)
                addr = base[tq].astype(np.int64) + tv * 256 + tu
                addr = np.clip(addr, 0, len(atlas_alpha) - 1)
                passed = atlas_alpha[addr] >= 128
                leaf = (fl[q] & 2) != 0
                if leaf.any():
                    rgb = atlas_rgb[addr[leaf]].astype(np.float64) / 255.0
                    lum = rgb @ np.array([0.3, 0.5, 0.2])
                    cutv = 0.06 + 0.3 * np.clip(1.0 - lum * 3.0, 0.0, 1.0)
                    passed[leaf] &= uva[leaf, 2] >= cutv
                drop = q[~passed]
                cut.append(pix[drop])
                keepm = np.ones(len(r), bool)
                keepm[drop] = False
                pix, iz, ti, b1, b2 = pix[keepm], iz[keepm], ti[keepm], b1[keepm], b2[keepm]
            frags.append((pix, iz, ti, b1.astype(np.float32), b2.astype(np.float32)))
    if frags:
        pix, iz, ti, b1, b2 = (np.concatenate([f[k] for f in frags]) for k in range(5))
    else:
        pix = ti = np.zeros(0, np.int64)
        iz = b1 = b2 = np.zeros(0)
    cutpix = np.concatenate(cut) if cut else np.zeros(0, np.int64)
    return pix, iz, ti, b1, b2, cutpix


def nearest(pix, iz, n):
    """Index of the nearest fragment per pixel (-1 = none) and its inverse depth."""
    win = np.full(n, -1, np.int64)
    best = np.zeros(n)
    if len(pix):
        order = np.lexsort((-iz, pix))
        p = pix[order]
        first = np.ones(len(p), bool)
        first[1:] = p[1:] != p[:-1]
        win[p[first]] = order[first]
        best[p[first]] = iz[order[first]]
    return win, best


class Scene:
    """Draw list for one view: world positions per vertex, triangles, per-triangle data."""

    def __init__(self, scrm):
        self.s = scrm
        V = scrm.V
        self.P = V["pos"].astype(np.float64)
        alpha = (V["color"] >> 24).astype(np.float64) / 255.0
        self.attr = np.concatenate([V["uv"].astype(np.float64), alpha[:, None]], 1)
        self.atlas_alpha = scrm.atlas[:, 3]
        self.atlas_rgb = scrm.atlas[:, :3]

    def tri_data(self, tris):
        V = self.s.V
        pat = V["pattern"][tris[:, 0]]
        cut = np.isin(pat & 0xFF, (6, 10))  # alpha-tested (10: waterfalls, tools/waterfalls.py)
        flags = np.where(cut, 1, 0) | np.where(cut & ((pat & 0x4000) != 0), 2, 0)
        return flags.astype(np.int64), V["base"][tris[:, 0]].astype(np.int64), V["size"][tris[:, 0]].astype(np.int64)


def render(scene, cam, groups, want_color=False):
    """groups: list of (positions (N,3) world, tris (T,3) into those positions, attr rows, tri
    data (flags, base, size), group id). Returns per-pixel arrays: front winner info, back
    coverage (nearest back-face inverse depth), alpha-cut coverage, colour image (optional)."""
    n = cam.W * cam.H
    allX, allY, allZ, allUVA, allF, allB, allS, allFront, allG, allTri = [], [], [], [], [], [], [], [], [], []
    for P, tris, attr, (flags, base, size), gid in groups:
        ids = np.arange(len(tris))
        X, Y, Z, UVA, IDS, FL, front = setup(cam, P, attr, tris, ids, flags)
        allX.append(X); allY.append(Y); allZ.append(Z); allUVA.append(UVA); allF.append(FL)
        allB.append(base[IDS]); allS.append(size[IDS]); allFront.append(front)
        allG.append(np.full(len(IDS), gid)); allTri.append(IDS)
    X, Y, Z, UVA = (np.concatenate(a) for a in (allX, allY, allZ, allUVA))
    FL, B, S, FR, G, TR = (np.concatenate(a) for a in (allF, allB, allS, allFront, allG, allTri))
    pix, iz, ti, b1, b2, cutpix = rasterise(cam, X, Y, Z, UVA, FL, scene.atlas_alpha, scene.atlas_rgb, B, S)
    fr = FR[ti]
    winF, izF = nearest(pix[fr], iz[fr], n)
    idxF = np.nonzero(fr)[0]
    winF = np.where(winF >= 0, idxF[np.maximum(winF, 0)], -1)
    winB, izB = nearest(pix[~fr], iz[~fr], n)
    cutcov = np.zeros(n, bool)
    cutcov[cutpix] = True
    res = dict(front=winF >= 0, izF=izF, back=winB >= 0, izB=izB, cut=cutcov,
               tri=np.where(winF >= 0, TR[ti[np.maximum(winF, 0)]], -1),
               group=np.where(winF >= 0, G[ti[np.maximum(winF, 0)]], -1))
    if want_color:
        img = np.zeros((n, 3), np.uint8)
        k = np.nonzero(winF >= 0)[0]
        f = winF[k]
        t = ti[f]
        bb1, bb2 = b1[f].astype(np.float64), b2[f].astype(np.float64)
        bb0 = 1.0 - bb1 - bb2
        izz = iz[f]
        w = np.stack([bb0 / Z[t, 0], bb1 / Z[t, 1], bb2 / Z[t, 2]], 1) / izz[:, None]
        uva = (UVA[t] * w[:, :, None]).sum(1)
        mu, mv = S[t] & 0xFFFF, S[t] >> 16
        tu = np.clip(np.floor(uva[:, 0] * (mu + 1) / 256.0), 0, mu).astype(np.int64)
        tv = np.clip(np.floor(uva[:, 1] * (mv + 1) / 256.0), 0, mv).astype(np.int64)
        addr = np.clip(B[t] + tv * 256 + tu, 0, len(scene.atlas_rgb) - 1)
        col = scene.atlas_rgb[addr].astype(np.float64)
        flat = B[t] == 0
        col[flat] = 150.0
        # Distance shading so shapes read in the contact sheets.
        d = 1.0 / np.maximum(izz, 1e-9)
        col *= (0.55 + 0.45 * np.exp(-d / 400.0))[:, None]
        img[k] = np.clip(col, 0, 255).astype(np.uint8)
        res["img"] = img
    return res


# ---------------------------------------------------------------------------------------------
# Ground surface map (for the ray classification of background pixels)

class GroundMap:
    """Lowest / highest upward surface (normal.y > 0.25) of the track per 1 m cell; floor =
    3x3 minimum, interior = all 3x3 cells occupied."""

    def __init__(self, scrm, cell=1.0):
        part = scrm.part(KIND_TRACK)[0]
        tris = scrm.tris(part)
        P = scrm.V["pos"].astype(np.float64)
        a, b, c = P[tris[:, 0]], P[tris[:, 1]], P[tris[:, 2]]
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n, axis=1)
        up = (ln > 1e-9) & (np.abs(n[:, 1]) > 0.25 * ln)
        # Leaf cards and alpha cut-outs are not ground.
        pat = scrm.V["pattern"][tris[:, 0]] & 0xFF
        up &= pat != 6
        a, b, c = a[up], b[up], c[up]
        self.cell = cell
        lo = np.minimum(np.minimum(a, b), c)
        hi = np.maximum(np.maximum(a, b), c)
        self.x0, self.z0 = lo[:, 0].min() - 2, lo[:, 2].min() - 2
        nx = int((hi[:, 0].max() - self.x0) / cell) + 3
        nz = int((hi[:, 2].max() - self.z0) / cell) + 3
        mn = np.full(nx * nz, np.inf)
        cx0 = np.floor((lo[:, 0] - self.x0) / cell).astype(np.int64)
        cx1 = np.floor((hi[:, 0] - self.x0) / cell).astype(np.int64)
        cz0 = np.floor((lo[:, 2] - self.z0) / cell).astype(np.int64)
        cz1 = np.floor((hi[:, 2] - self.z0) / cell).astype(np.int64)
        bw, bh = cx1 - cx0 + 1, cz1 - cz0 + 1
        area = bw * bh
        # Every cell a triangle overlaps (bbox cells tested at 5 points: centre + corners).
        offs = [(0.5, 0.5), (0.02, 0.02), (0.98, 0.02), (0.02, 0.98), (0.98, 0.98)]
        lo_cap = 0
        for cap in [1 << k for k in range(0, 20)]:
            sel = np.nonzero((area > lo_cap) & (area <= cap))[0]
            lo_cap = cap
            if len(sel) == 0:
                continue
            per = max(1, 2_000_000 // cap)
            kk = np.arange(cap)
            for s0 in range(0, len(sel), per):
                t = sel[s0:s0 + per]
                w = bw[t][:, None]
                gx, gz = cx0[t][:, None] + kk % w, cz0[t][:, None] + kk // w
                valid = (kk // w) < bh[t][:, None]
                best = np.full(gx.shape, np.inf)
                for ox, oz in offs:
                    px, pz = self.x0 + (gx + ox) * cell, self.z0 + (gz + oz) * cell
                    A, B, C = a[t], b[t], c[t]
                    det = (B[:, 2] - C[:, 2]) * (A[:, 0] - C[:, 0]) + (C[:, 0] - B[:, 0]) * (A[:, 2] - C[:, 2])
                    det = np.where(det == 0, 1e-12, det)[:, None]
                    l0 = ((B[:, 2] - C[:, 2])[:, None] * (px - C[:, 0][:, None]) + (C[:, 0] - B[:, 0])[:, None] * (pz - C[:, 2][:, None])) / det
                    l1 = ((C[:, 2] - A[:, 2])[:, None] * (px - C[:, 0][:, None]) + (A[:, 0] - C[:, 0])[:, None] * (pz - C[:, 2][:, None])) / det
                    l2 = 1 - l0 - l1
                    inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
                    h = l0 * A[:, 1][:, None] + l1 * B[:, 1][:, None] + l2 * C[:, 1][:, None]
                    best = np.where(inside & valid, np.minimum(best, h), best)
                ok = np.isfinite(best)
                np.minimum.at(mn, (gx[ok] * nz + gz[ok]), best[ok])
        # Tiny triangles inside one cell that no sample point hit: their own lowest corner.
        cc = np.floor((((a + b + c) / 3)[:, 0] - self.x0) / cell).astype(np.int64) * nz + \
            np.floor((((a + b + c) / 3)[:, 2] - self.z0) / cell).astype(np.int64)
        np.minimum.at(mn, cc, lo[:, 1])
        grid = mn.reshape(nx, nz)
        occ = np.isfinite(grid)
        floor = grid.copy()
        interior = occ.copy()
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                sh = np.full_like(grid, np.inf)
                so = np.zeros_like(occ)
                xs = slice(max(dx, 0), nx + min(dx, 0)), slice(max(dz, 0), nz + min(dz, 0))
                xd = slice(max(-dx, 0), nx + min(-dx, 0)), slice(max(-dz, 0), nz + min(-dz, 0))
                sh[xd] = grid[xs]
                so[xd] = occ[xs]
                floor = np.minimum(floor, sh)
                interior &= so
        self.nx, self.nz, self.occ, self.floor, self.interior = nx, nz, occ, floor, interior

    def classify(self, eye, dirs, tol=0.05):
        """Per ray: (t where it dives under the ground floor, or inf; last t above an occupied
        cell, or 0)."""
        t = np.concatenate([np.arange(0.3, 12.5, 0.25), 12.5 * np.exp(np.arange(0, math.log(FAR / 12.5), 0.02))])
        under_t = np.full(len(dirs), np.inf)
        last_t = np.zeros(len(dirs))
        step = 4096
        for s0 in range(0, len(dirs), step):
            d = dirs[s0:s0 + step]
            p = eye[None, None, :] + d[:, None, :] * t[None, :, None]
            gx = np.floor((p[..., 0] - self.x0) / self.cell).astype(np.int64)
            gz = np.floor((p[..., 2] - self.z0) / self.cell).astype(np.int64)
            inb = (gx >= 0) & (gx < self.nx) & (gz >= 0) & (gz < self.nz)
            gxc, gzc = np.clip(gx, 0, self.nx - 1), np.clip(gz, 0, self.nz - 1)
            occ = self.occ[gxc, gzc] & inb
            under = self.interior[gxc, gzc] & inb & (p[..., 1] < self.floor[gxc, gzc] - tol)
            anyu = under.any(1)
            first = np.argmax(under, 1)
            under_t[s0:s0 + step] = np.where(anyu, t[first], np.inf)
            anyo = occ.any(1)
            lastk = occ.shape[1] - 1 - np.argmax(occ[:, ::-1], 1)
            last_t[s0:s0 + step] = np.where(anyo, t[lastk], 0.0)
        return under_t, last_t


# ---------------------------------------------------------------------------------------------
# Connected components without scipy: runs per row + union-find

def label(mask, connectivity=4):
    if connectivity not in (4, 8):
        raise ValueError("connectivity must be 4 or 8")
    diagonal = int(connectivity == 8)
    H, W = mask.shape
    runs = []  # (row, x0, x1)
    for y in range(H):
        row = mask[y]
        if not row.any():
            continue
        d = np.diff(np.concatenate([[0], row.astype(np.int8), [0]]))
        starts, ends = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
        for s, e in zip(starts, ends):
            runs.append((y, s, e))
    parent = list(range(len(runs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    by_row = {}
    for i, (y, s, e) in enumerate(runs):
        by_row.setdefault(y, []).append(i)
    for i, (y, s, e) in enumerate(runs):
        for j in by_row.get(y - 1, ()):
            _, s2, e2 = runs[j]
            if s2 < e + diagonal and s < e2 + diagonal:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[ri] = rj
    lab = np.zeros((H, W), np.int32)
    roots = {}
    for i, (y, s, e) in enumerate(runs):
        r = find(i)
        lab[y, s:e] = roots.setdefault(r, len(roots) + 1)
    return lab, len(roots)


# ---------------------------------------------------------------------------------------------
# Track views

def path_sampler(path):
    pts = path[:, :3]
    n = len(pts)
    seg = np.linalg.norm(np.roll(pts, -1, 0) - pts, axis=1)
    dist = np.concatenate([[0.0], np.cumsum(seg)])
    L = dist[-1]

    def at(d):
        d = d % L
        k = min(int(np.searchsorted(dist, d, side="right")) - 1, n - 1)
        a = (d - dist[k]) / seg[k] if seg[k] > 0 else 0.0
        return pts[k] + (pts[(k + 1) % n] - pts[k]) * a
    return at, L


def track_views(scrm, step=20.0, kinds=("chase", "low", "side", "static")):
    at, L = path_sampler(scrm.paths[0])
    up = np.array([0.0, 1.0, 0.0])
    views = []

    def flat_fwd(s, half=6.0):
        f = at(s + half) - at(s - half)
        f[1] = 0
        return f / (np.linalg.norm(f) or 1.0)
    s = 0.0
    while s < L:
        fwd = flat_fwd(s)
        right = np.cross(up, fwd)
        car = at(s)
        if "chase" in kinds:
            views.append(("chase", s, at(s - 9.0) + up * 2.6, car + fwd * 6.0 + up * 1.0))
        if "low" in kinds and int(round(s / step)) % 2 == 0:
            eye = car + up * 0.9
            views.append(("low", s, eye, eye + fwd * 10.0 - up * 10.0 * math.tan(math.radians(3))))
        if "side" in kinds and int(round(s / step)) % 2 == 1:
            eye = car + up * 1.4
            for sg, nm in ((-1, "left"), (1, "right")):
                d = right * sg + fwd * 0.25
                d /= np.linalg.norm(d)
                views.append(("side-" + nm, s, eye, eye + d * 10.0 - up * 10.0 * math.tan(math.radians(12))))
        s += step
    if "static" in kinds:
        spacing = 160.0
        s = spacing
        while s < L:
            fwd = flat_fwd(s)
            right = np.cross(up, fwd)
            eye = at(s) + right * 9.0 + up * 4.0
            for back in (35.0, 12.0):   # the engine looks at the approaching car
                views.append(("static", s - back, eye, at(s - back) + up * 0.8))
            s += spacing
    return views


_W = {}


def _init_worker(path, res):
    below_normal_priority()
    s = Scrm(path)
    _W["scrm"] = s
    _W["scene"] = Scene(s)
    _W["ground"] = GroundMap(s)
    _W["res"] = res
    part = s.part(KIND_TRACK)[0]
    tris = s.tris(part).astype(np.int64)
    _W["tris"] = tris
    _W["tdata"] = _W["scene"].tri_data(tris)


CLASS_NAMES = ["covered", "backface", "crack", "alpha", "edge<150m", "edge-far", "void"]
HOLES = (1, 2, 6)
PALETTE = {1: (255, 0, 255), 2: (255, 0, 0), 3: (255, 150, 0), 4: (255, 235, 0), 5: (120, 120, 40), 6: (150, 0, 0)}


def classify_view(cam, res, ground):
    """Per pixel: 0 covered / sky, 1 backface, 2 crack, 3 alpha, 4 edge < 150 m, 5 edge farther,
    6 void. Crack vs void: a ray through a crack dives under the ground right where the
    surrounding surface is (view depth within 1.5x + 1 m of the median surface depth in a 9x9
    window); a ray that falls through an area with no ground at all dives much farther away."""
    W, H = cam.W, cam.H
    dirs = cam.rays()
    bg = ~res["front"]
    below = dirs[:, 1] < -0.004          # ~0.25 degrees under the horizon
    cand = np.nonzero(bg & below)[0]
    cls = np.zeros(W * H, np.int8)
    cls[cand[res["back"][cand]]] = 1
    rest = cand[~res["back"][cand]]
    cls[rest[res["cut"][rest]]] = 3
    rest = rest[~res["cut"][rest]]
    if len(rest):
        under_t, last_t = ground.classify(cam.eye, dirs[rest])
        g = np.isfinite(under_t)
        e = rest[~g]
        cls[e] = np.where(last_t[~g] < 150.0, 4, 5)
        gi = rest[g]
        if len(gi):
            under_z = under_t[g] * (dirs[gi] @ cam.R[2])
            depth = np.where(res["front"], 1.0 / np.maximum(res["izF"], 1e-12), np.nan).reshape(H, W)
            r = 4
            pad = np.pad(depth, r, constant_values=np.nan)
            ys, xs = gi // W, gi % W
            win = np.stack([pad[ys + dy, xs + dx] for dy in range(2 * r + 1) for dx in range(2 * r + 1)], 1)
            with np.errstate(all="ignore"):
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    near = np.nanmedian(win, 1)
            crack = np.isfinite(near) & (under_z <= near * 1.5 + 1.0)
            cls[gi] = np.where(crack, 2, 6)
    return cls


def run_view(view):
    kind, s, eye, target = view
    W, H = _W["res"]
    cam = Camera(eye, target, W, H)
    sc = _W["scene"]
    res = render(sc, cam, [(sc.P, _W["tris"], sc.attr, _W["tdata"], 0)])
    cls = classify_view(cam, res, _W["ground"])
    counts = [int((cls == k).sum()) for k in range(len(CLASS_NAMES))]
    # Hole clusters, with a world point from the surrounding surface depth.
    clusters = []
    holes = np.isin(cls, HOLES).reshape(H, W)
    if holes.any():
        lab, n = label(holes)
        dirs = cam.rays()
        dep = np.where(res["front"], 1.0 / np.maximum(res["izF"], 1e-12), np.nan).reshape(H, W)
        cl2 = cls.reshape(H, W)
        for k in range(1, n + 1):
            ys, xs = np.nonzero(lab == k)
            y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
            ring = dep[max(0, y0 - 2):y1 + 3, max(0, x0 - 2):x1 + 3]
            dmed = float(np.nanmedian(ring)) if np.isfinite(ring).any() else float("nan")
            c = (int(ys.mean()), int(xs.mean()))
            d = dirs[c[0] * W + c[1]]
            t = dmed / max(float(d @ cam.R[2]), 1e-6) if math.isfinite(dmed) else float("nan")
            p = (cam.eye + d * t).tolist() if math.isfinite(t) else None
            kinds = np.bincount(cl2[ys, xs], minlength=len(CLASS_NAMES))
            clusters.append(dict(px=len(ys), bbox=[int(x0), int(y0), int(x1), int(y1)],
                                 cls=CLASS_NAMES[int(np.argmax(kinds))],
                                 world=[round(v, 2) for v in p] if p else None, depth=round(dmed, 2)))
        clusters.sort(key=lambda c: -c["px"])
    return dict(kind=kind, s=round(float(s), 1), eye=[round(float(v), 3) for v in eye],
                target=[round(float(v), 3) for v in target], counts=counts, clusters=clusters[:20])


def holes_of(counts):
    return sum(counts[k] for k in HOLES)


def render_view_image(scrm_scene, ground, tris, tdata, view, W, H, scale=1):
    kind, s, eye, target = view
    cam = Camera(eye, target, W, H)
    res = render(scrm_scene, cam, [(scrm_scene.P, tris, scrm_scene.attr, tdata, 0)], want_color=True)
    cls = classify_view(cam, res, ground)
    img = res["img"].copy()
    bg = ~res["front"]
    dirs = cam.rays()
    img[bg & (dirs[:, 1] >= -0.004)] = (120, 170, 230)
    for k, col in PALETTE.items():
        img[cls == k] = col
    return img.reshape(H, W, 3), cls


def contact_sheet(images, labels, path, cols=4):
    from PIL import Image, ImageDraw
    H, W = images[0].shape[:2]
    rows = (len(images) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * W, rows * (H + 14)), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    for k, (im, lb) in enumerate(zip(images, labels)):
        x, y = (k % cols) * W, (k // cols) * (H + 14)
        sheet.paste(Image.fromarray(im), (x, y + 14))
        d.text((x + 3, y + 1), lb, fill=(230, 230, 230))
    sheet.save(path)



def cmd_track(args):
    path = args[0]
    opt = _opts(args[1:])
    label_ = opt.get("label", os.path.splitext(os.path.basename(path))[0])
    out = opt.get("out", ".")
    os.makedirs(out, exist_ok=True)
    W, H = (int(v) for v in opt.get("res", "480x270").split("x"))
    step = float(opt.get("step", 20))
    jobs = int(opt.get("jobs", 6))
    kinds = tuple(opt.get("kinds", "chase,low,side,static").split(","))
    nsheet = int(opt.get("sheet", 12))
    below_normal_priority()
    scrm = Scrm(path)
    views = track_views(scrm, step, kinds)
    if "max-views" in opt:
        views = views[:int(opt["max-views"])]
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(jobs, initializer=_init_worker, initargs=(path, (W, H))) as ex:
        results = list(ex.map(run_view, views, chunksize=4))
    totals = {}
    nc = len(CLASS_NAMES)
    for r in results:
        t = totals.setdefault(r["kind"].split("-")[0], [0] * nc)
        for k in range(nc):
            t[k] += r["counts"][k]
    tot = [sum(r["counts"][k] for r in results) for k in range(nc)]
    print("%s: %d views %dx%d, hole pixels %d (backface %d, crack %d, void %d); alpha %d, edge<150m %d, edge far %d" % (
        label_, len(results), W, H, holes_of(tot), tot[1], tot[2], tot[6], tot[3], tot[4], tot[5]))
    for k, t in sorted(totals.items()):
        n = sum(1 for r in results if r["kind"].split("-")[0] == k)
        bad = sum(1 for r in results if r["kind"].split("-")[0] == k and holes_of(r["counts"]) > 0)
        print("  %-7s %4d views (%3d with holes): backface %6d crack %6d void %7d | alpha %6d edge<150m %7d edge-far %7d" % (
            k, n, bad, t[1], t[2], t[6], t[3], t[4], t[5]))
    with open(os.path.join(out, label_ + "_track.json"), "w") as f:
        json.dump(dict(file=path, res=[W, H], step=step, totals=totals, views=results), f)
    worst = sorted(results, key=lambda r: -holes_of(r["counts"]))[:nsheet]
    worst = [r for r in worst if holes_of(r["counts"]) > 0]
    if worst:
        sc = Scene(scrm)
        ground = GroundMap(scrm)
        tris = scrm.tris(scrm.part(KIND_TRACK)[0]).astype(np.int64)
        td = sc.tri_data(tris)
        ims, lbs = [], []
        for r in worst:
            im, _ = render_view_image(sc, ground, tris, td, (r["kind"], r["s"], np.array(r["eye"]), np.array(r["target"])), W, H)
            ims.append(im)
            c = r["counts"]
            lbs.append("%s s=%.0f bf %d crack %d void %d" % (r["kind"], r["s"], c[1], c[2], c[6]))
        contact_sheet(ims, lbs, os.path.join(out, label_ + "_track.png"))
    return results


# ---------------------------------------------------------------------------------------------
# Car orbits

def car_groups(scrm, scene, model):
    """Body + wheels of a car model at the origin (lamps off), as render() groups."""
    key = ("cargroups", model)
    if key in _W:
        return _W[key]
    groups = []
    for p in scrm.parts:
        if p["owner"] != model or p["kind"] not in (KIND_BODY, KIND_TYRE, KIND_HUB):
            continue
        tris = scrm.tris(p).astype(np.int64)
        if len(tris) == 0:
            continue
        vi, local = np.unique(tris, return_inverse=True)
        P = scene.P[vi].copy()
        if p["kind"] in (KIND_TYRE, KIND_HUB):
            P += np.array(p["offset"])
        groups.append((P, local.reshape(-1, 3), scene.attr[vi], scene.tri_data(tris), p["kind"]))
    _W[key] = groups
    return groups


def car_views(model_height=0.6):
    """In-game camera heights (orbit 1.7 m, chase 2.6 m, trackside 4 m) at 5.8 / 9 / 16 m,
    looking at the car's centre 0.6 m above the road; 24 directions. Elevation 4..30 degrees:
    no engine camera looks at a car from below its roof line."""
    views = []
    for height in (1.7, 2.6, 4.0):
        for dist in (5.8, 9.0, 16.0):
            el = math.degrees(math.atan2(height - model_height, dist))
            for az in range(0, 360, 15):
                a = math.radians(az)
                eye = np.array([math.sin(a) * dist, height, math.cos(a) * dist])
                views.append((dist, round(el, 1), az, eye, np.array([0.0, model_height, 0.0])))
    return views


def _init_car_worker(path, res):
    below_normal_priority()
    s = Scrm(path)
    _W["scrm"] = s
    _W["scene"] = Scene(s)
    _W["res"] = res


def run_car_view(job):
    model, (radius, el, az, eye, target) = job
    W, H = _W["res"]
    cam = Camera(eye, target, W, H)
    res = render(_W["scene"], cam, car_groups(_W["scrm"], _W["scene"], model))
    front = res["front"].reshape(H, W)
    inside = (~res["front"] & res["back"]).reshape(H, W)
    # Back faces nearer than the front surface: seen through a gap onto the inside of the car.
    nearer = (res["front"] & res["back"] & (res["izB"] > res["izF"] * 1.002)).reshape(H, W)
    bgm = ~front & ~inside
    lab, n = label(bgm)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    enclosed = np.isin(lab, [k for k in range(1, n + 1) if k not in border])
    return dict(model=model, radius=radius, el=el, az=az, inside=int(inside.sum()), nearer=int(nearer.sum()),
                enclosed=int(enclosed.sum()), coverage=int(front.sum()))


def cmd_cars(args):
    path = args[0]
    opt = _opts(args[1:])
    label_ = opt.get("label", os.path.splitext(os.path.basename(path))[0])
    out = opt.get("out", ".")
    os.makedirs(out, exist_ok=True)
    W, H = (int(v) for v in opt.get("res", "480x270").split("x"))
    jobs = int(opt.get("jobs", 6))
    below_normal_priority()
    scrm = Scrm(path)
    models = sorted({p["owner"] for p in scrm.parts if p["kind"] == KIND_BODY})
    work = [(m, v) for m in models for v in car_views()]
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(jobs, initializer=_init_car_worker, initargs=(path, (W, H))) as ex:
        results = list(ex.map(run_car_view, work, chunksize=8))
    summary = {}
    for m in models:
        rs = [r for r in results if r["model"] == m]
        summary[m] = dict(inside=sum(r["inside"] for r in rs), nearer=sum(r["nearer"] for r in rs),
                          enclosed=sum(r["enclosed"] for r in rs),
                          views_inside=sum(1 for r in rs if r["inside"]), views=len(rs))
        # ("nearer", in the JSON only: back faces in front of the nearest front face; with inner
        # skins every panel has one at the same depth, so it means little.)
        print("%s auto%02d: %d views, inside (back faces, see-through) %6d px in %3d views; enclosed background %6d" % (
            label_, m, len(rs), summary[m]["inside"], summary[m]["views_inside"], summary[m]["enclosed"]))
    with open(os.path.join(out, label_ + "_cars.json"), "w") as f:
        json.dump(dict(file=path, res=[W, H], summary=summary, views=results), f)
    # Contact sheet: the worst view of each model.
    sc = Scene(scrm)
    ims, lbs = [], []
    for m in models:
        rs = sorted([r for r in results if r["model"] == m], key=lambda r: -(r["inside"] * 4 + r["enclosed"]))
        r = rs[0]
        v = next(v for v in car_views() if v[0] == r["radius"] and v[1] == r["el"] and v[2] == r["az"])
        ims.append(car_image(scrm, sc, m, v[3], v[4], W, H))
        lbs.append("auto%02d r%.1f el%d az%d in %d enc %d" % (m, r["radius"], r["el"], r["az"], r["inside"], r["enclosed"]))
    contact_sheet(ims, lbs, os.path.join(out, label_ + "_cars.png"))
    return summary


def car_image(scrm, sc, model, eye, target, W, H):
    cam = Camera(eye, target, W, H)
    res = render(sc, cam, car_groups(scrm, sc, model), want_color=True)
    img = res["img"].copy()
    img[~res["front"]] = (120, 170, 230)
    img[~res["front"] & res["back"]] = (255, 0, 255)
    return img.reshape(H, W, 3)


# ---------------------------------------------------------------------------------------------

def cmd_view(args):
    path = args[0]
    opt = _opts(args[1:])
    W, H = (int(v) for v in opt.get("res", "960x540").split("x"))
    eye = np.array([float(v) for v in opt["eye"].split(",")])
    target = np.array([float(v) for v in opt["target"].split(",")])
    scrm = Scrm(path)
    sc = Scene(scrm)
    ground = GroundMap(scrm)
    tris = scrm.tris(scrm.part(KIND_TRACK)[0]).astype(np.int64)
    im, cls = render_view_image(sc, ground, tris, sc.tri_data(tris), ("view", 0, eye, target), W, H)
    print("classes:", {CLASS_NAMES[k]: int((cls == k).sum()) for k in range(1, len(CLASS_NAMES))})
    if "png" in opt:
        from PIL import Image
        Image.fromarray(im).save(opt["png"])


def cmd_selftest():
    """Rasteriser checks: watertight shared edges and fans, top-left rule, culling direction."""
    W, H = 64, 48
    cam = Camera((0, 0, -5), (0, 0, 0), W, H)
    rng = np.random.default_rng(1)
    # A plane through the view made of a jittered triangle grid (shared edges, many vertices
    # landing on pixel centres): every pixel exactly once.
    n = 13
    gx, gy = np.meshgrid(np.linspace(-8, 8, n), np.linspace(-6, 6, n))
    P = np.stack([gx + rng.uniform(-0.3, 0.3, gx.shape), gy + rng.uniform(-0.3, 0.3, gy.shape), np.zeros_like(gx)], -1).reshape(-1, 3)
    # Snap some vertices onto pixel centres to exercise the tie rule.
    tris = []
    for j in range(n - 1):
        for i in range(n - 1):
            a, b, c, d = j * n + i, j * n + i + 1, (j + 1) * n + i, (j + 1) * n + i + 1
            tris += [(a, c, b), (b, c, d)]
    tris = np.array(tris)
    # Orientation: visible side = cross(p1 - p0, p2 - p0) towards the camera (-z here).
    nrm = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    if nrm[0, 2] > 0:
        tris = tris[:, [0, 2, 1]]
    attr = np.zeros((len(P), 3))
    td = (np.zeros(len(tris), np.int64), np.zeros(len(tris), np.int64), np.zeros(len(tris), np.int64))

    class S:
        atlas_alpha = np.full(1, 255, np.uint8)
        atlas_rgb = np.zeros((1, 3), np.uint8)
    X, Y, Z, UVA, IDS, FL, front = setup(cam, P, attr, tris, np.arange(len(tris)), td[0])
    assert front.all(), "cross(p1-p0, p2-p0) towards the eye must be a front face"
    pix, iz, ti, b1, b2, cut = rasterise(cam, X, Y, Z, UVA, FL, S.atlas_alpha, S.atlas_rgb, td[1][IDS], td[2][IDS])
    cnt = np.bincount(pix, minlength=W * H)
    assert cnt.min() == 1 and cnt.max() == 1, "shared edges not watertight: %s" % np.bincount(cnt)
    # The same with every vertex exactly on a pixel centre: horizontal, vertical and diagonal
    # edges through pixel centres (top-left rule ties everywhere).
    kx = np.array([-3, 0, 5, 9, 17, 30, 44, 52, 63, 70])
    ky = np.array([-4, 0, 7, 13, 24, 31, 47, 55])
    X3, Y3 = np.meshgrid(((kx + 0.5) / W - 0.5) * 2 * 5 / cam.cw, (0.5 - (ky + 0.5) / H) * 2 * 5 / cam.ch)
    P3 = np.stack([X3, Y3, np.zeros_like(X3)], -1).reshape(-1, 3)
    nx3, t3 = len(kx), []
    for j in range(len(ky) - 1):
        for i in range(nx3 - 1):
            a, b, c, d = j * nx3 + i, j * nx3 + i + 1, (j + 1) * nx3 + i, (j + 1) * nx3 + i + 1
            t3 += [(a, b, d), (a, d, c)] if (i + j) % 2 else [(a, b, c), (b, d, c)]
    t3 = np.array(t3)
    nrm = np.cross(P3[t3[:, 1]] - P3[t3[:, 0]], P3[t3[:, 2]] - P3[t3[:, 0]])
    t3 = np.where((nrm[:, 2] > 0)[:, None], t3[:, [0, 2, 1]], t3)
    X, Y, Z, UVA, IDS, FL, front = setup(cam, P3, np.zeros((len(P3), 3)), t3, np.arange(len(t3)), np.zeros(len(t3), np.int64))
    assert front.all()
    pix, *_ = rasterise(cam, X, Y, Z, UVA, FL, S.atlas_alpha, S.atlas_rgb, np.zeros(len(t3), np.int64), np.zeros(len(t3), np.int64))
    cnt = np.bincount(pix, minlength=W * H)
    assert cnt.min() == 1 and cnt.max() == 1, "ties on pixel centres: %s" % np.bincount(cnt)
    # Fan around a vertex exactly on a pixel centre (and edges through pixel centres).
    centre = np.array([0.0, 0.0, 0.0])
    ring = [np.array([math.cos(a) * 3, math.sin(a) * 3, 0.0]) for a in np.linspace(0, 2 * math.pi, 9)[:-1]]
    P2 = np.array([centre] + ring)
    t2 = np.array([(0, 1 + (k + 1) % 8, 1 + k) for k in range(8)])
    nrm = np.cross(P2[t2[:, 1]] - P2[t2[:, 0]], P2[t2[:, 2]] - P2[t2[:, 0]])
    if nrm[0, 2] > 0:
        t2 = t2[:, [0, 2, 1]]
    camc = Camera((0, 0, -5), (0, 0, 0), 64, 64)
    X, Y, Z, UVA, IDS, FL, front = setup(camc, P2, np.zeros((9, 3)), t2, np.arange(8), np.zeros(8, np.int64))
    pix, *_ = rasterise(camc, X, Y, Z, UVA, FL, S.atlas_alpha, S.atlas_rgb, np.zeros(8, np.int64), np.zeros(8, np.int64))
    cnt = np.bincount(pix, minlength=64 * 64)
    assert cnt.max() == 1, "fan pixels drawn twice"
    # Back faces: same plane seen from behind is culled (front all False).
    cam2 = Camera((0, 0, 5), (0, 0, 0), W, H)
    X, Y, Z, UVA, IDS, FL, front = setup(cam2, P, attr, tris, np.arange(len(tris)), td[0])
    assert not front.any(), "back faces must not be front"
    print("selftest OK: watertight grid (%d px once each), fan, culling direction" % (W * H))


def _opts(args):
    o, k = {}, 0
    while k < len(args):
        a = args[k]
        if a.startswith("--"):
            if k + 1 < len(args) and not args[k + 1].startswith("--"):
                o[a[2:]] = args[k + 1]
                k += 2
            else:
                o[a[2:]] = True
                k += 1
        else:
            k += 1
    return o


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    if cmd == "track":
        cmd_track(sys.argv[2:])
    elif cmd == "cars":
        cmd_cars(sys.argv[2:])
    elif cmd == "view":
        cmd_view(sys.argv[2:])
    elif cmd == "selftest":
        cmd_selftest()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
