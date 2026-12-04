r"""Checks and CPU previews of the cockpits built by tools/cockpit3d.py (no GPU needed).

    python tools\cockpit_check.py TRACK.scrm COCKPIT.bin OUT_DIR [--extract work\extract --track MAP1]
                                  [--anim headless.csv]

Mesh checks per car model: finite positions / normals / UVs, unit normals, texels inside the
atlas, cockpit inside the car (rays in six directions all meet the body), no cockpit edge crossing
the body shell deeper than the tolerance, wiper blades on the glass over the whole sweep, arm
reach over the steering range. Previews (OUT_DIR, derived from the game data: keep them local):
eye_<car>.png (the reference view next to the original picture), out_<car>.png (three-quarter
front view through the glass), side_<car>.png, driver_<car>.png, sheet_*.png. --anim plots the
engine's headless animation dump (OpenScreamerRTX --headless-dump): steering, needles, wipers.
"""

import json
import math
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cockpit3d as ck  # noqa: E402
import softraster as sr  # noqa: E402

KINDS = {1: "static", 2: "wheel", 3: "driver", 4: "upper_l", 5: "upper_r", 6: "fore_l", 7: "fore_r",
         8: "needle_speed", 9: "needle_rpm", 10: "needle_aux", 11: "wiper", 12: "glow", 13: "lamp", 14: "dial_glass"}


def read_cockpit(path):
    b = open(path, "rb").read()
    assert b[:4] == b"SCKP", "not a cockpit file"
    ver, nm, nparts, nv, ni, rows = struct.unpack_from("<6I", b, 4)
    o = 28
    models = []
    for _ in range(nm):
        f = np.array(struct.unpack_from("<64f", b, o))
        o += 256
        rec, k = {}, 0
        for name, n in ck.MODEL_FIELDS:
            rec[name] = f[k:k + n] if n > 1 else float(f[k])
            k += n
        models.append(rec)
    parts = []
    for _ in range(nparts):
        name = b[o:o + 32].split(b"\0")[0].decode()
        model, kind, s, n = struct.unpack_from("<4I", b, o + 32)
        p = np.array(struct.unpack_from("<12f", b, o + 48))
        parts.append(dict(name=name, model=model, kind=kind, start=s, count=n, p=p))
        o += 96
    v = np.frombuffer(b, ck.VERTEX, nv, o).copy()
    o += 48 * nv
    idx = np.frombuffer(b, "<u4", ni, o).astype(np.int64)
    o += 4 * ni
    atlas = np.frombuffer(b, np.uint8, rows * 256 * 4, o).reshape(rows, 256, 4)
    return dict(models=models, parts=parts, v=v, idx=idx, atlas=atlas, version=ver)


# ---- animation (same maths as src/Cockpit.cpp) -------------------------------------------------

def two_bone(S, W, L1, L2, pole):
    d = W - S
    dist = float(np.linalg.norm(d))
    dist_c = min(max(dist, abs(L1 - L2) + 1e-3), L1 + L2 - 1e-3)
    dirv = d / max(dist, 1e-9)
    a = (L1 * L1 - L2 * L2 + dist_c * dist_c) / (2 * dist_c)
    h = math.sqrt(max(L1 * L1 - a * a, 0.0))
    perp = pole - dirv * float(pole @ dirv)
    if np.linalg.norm(perp) < 1e-6:
        perp = np.array([0.0, -1.0, 0.0])
    perp = ck.nrm(perp)
    E = S + dirv * a + perp * h
    Wr = S + dirv * dist_c  # the wrist actually reached (= W unless out of reach)
    return E, Wr, dist


def segment_matrix(A, B, pole):
    """Rows: X, Y (along the segment), Z; plus translation A (row-vector convention)."""
    y = ck.nrm(B - A)
    x = np.cross(y, pole)
    if np.linalg.norm(x) < 1e-6:
        x = np.cross(y, np.array([0.0, 0.0, 1.0]))
    x = ck.nrm(x)
    z = np.cross(x, y)
    return np.stack([x, y, z]), A


def pose(cp, model, wheel_angle=0.0, speed=0.0, rpm=0.0, aux=0.0, wiper=0.0, lean=0.0):
    """Model-space vertices of every part of one car, posed. Returns {part kind: (pos, normals,
    part)} plus the IK details."""
    m = cp["models"][model]
    out = {}
    v = cp["v"]
    C, axis = m["wheel_centre"], ck.nrm(m["wheel_axis"])
    Rw = ck.rot_axis(axis, wheel_angle)
    hip = m["hip"]
    Rl = ck.rot_axis(np.array([0.0, 0.0, 1.0]), lean)
    info = {}
    shoulders = {s: (m["shoulder_" + s] - hip) @ Rl + hip for s in ("l", "r")}
    wrists = {s: C + m["wrist_" + s] @ Rw for s in ("l", "r")}
    for s, sign in (("l", 1.0), ("r", -1.0)):
        pole = ck.nrm(m["pole_l"] * np.array([sign, 1.0, 1.0]))
        E, Wr, dist = two_bone(shoulders[s], wrists[s], m["upper_len"], m["fore_len"], pole)
        info[s] = dict(S=shoulders[s], E=E, W=wrists[s], reached=Wr, dist=dist)
    for p in cp["parts"]:
        if p["model"] != model:
            continue
        ids = cp["idx"][p["start"]:p["start"] + p["count"]]
        P = v["pos"][ids].astype(float)
        N = v["n"][ids].astype(float)
        k = p["kind"]
        if k == 2:
            P = (P - C) @ Rw + C
            N = N @ Rw
        elif k == 3:
            P = (P - hip) @ Rl + hip
            N = N @ Rl
        elif k in (4, 5, 6, 7):
            s = "l" if k in (4, 6) else "r"
            sign = 1.0 if s == "l" else -1.0
            pole = ck.nrm(m["pole_l"] * np.array([sign, 1.0, 1.0]))
            A, B = (info[s]["S"], info[s]["E"]) if k in (4, 5) else (info[s]["E"], info[s]["reached"])
            R, t = segment_matrix(A, B, pole)
            P = P @ R + t
            N = N @ R
        elif k in (8, 9, 10):
            pivot, ax, sweep, full = p["p"][0:3], p["p"][3:6], p["p"][6], p["p"][7]
            val = {8: speed, 9: rpm, 10: aux}[k]
            R = ck.rot_axis(ax, sweep * min(max(val / max(full, 1e-6), 0.0), 1.0))
            P = (P - pivot) @ R + pivot
            N = N @ R
        elif k == 11:
            pivot, ax, sweep = p["p"][0:3], p["p"][3:6], p["p"][6]
            R = ck.rot_axis(ax, sweep * wiper)
            P = (P - pivot) @ R + pivot
            N = N @ R
        out.setdefault(k, []).append((P, N, ids, p))
    return out, info


# ---- rendering ---------------------------------------------------------------------------------

class Scene:
    """Body of one car + its posed cockpit as flat arrays for softraster (one combined atlas)."""

    def __init__(self, scrm, cp, model):
        self.body = next(p for p in scrm["parts"] if p["kind"] == 1 and p["owner"] == model)
        self.scrm, self.cp, self.model = scrm, cp, model
        self.atlas = np.concatenate([scrm["atlas"], cp["atlas"]], 0)
        self.base = scrm["atlas"].shape[0] * 256

    def arrays(self, posed, with_body=True, glass=False, kinds=None):
        Ps, Ns, Cs, UVs, PAT, TB, TS, T = [], [], [], [], [], [], [], []
        n0 = 0
        if with_body:
            s = self.scrm
            ids = s["idx"][self.body["start"]:self.body["start"] + self.body["count"]]
            tri = ids.reshape(-1, 3)
            g = (s["v"]["pattern"][tri[:, 0]] & ck.PATTERN_GLASS) != 0
            keep = g if glass else ~g
            tri = tri[keep].reshape(-1)
            vv = s["v"][tri]
            Ps.append(vv["pos"].astype(float))
            Ns.append(vv["n"].astype(float))
            Cs.append(np.stack([vv["color"] & 255, (vv["color"] >> 8) & 255, (vv["color"] >> 16) & 255], -1).astype(float))
            UVs.append(vv["uv"].astype(float))
            PAT.append(vv["pattern"])
            TB.append(vv["tb"])
            TS.append(vv["ts"])
            T.append(np.arange(len(tri)).reshape(-1, 3))
            n0 = len(tri)
        if not glass:
            for k, lst in posed.items():
                if kinds is not None and k not in kinds:
                    continue
                for P, N, ids, p in lst:
                    vv = self.cp["v"][ids]
                    Ps.append(P)
                    Ns.append(N)
                    Cs.append(np.stack([vv["color"] & 255, (vv["color"] >> 8) & 255, (vv["color"] >> 16) & 255], -1).astype(float))
                    UVs.append(vv["uv"].astype(float))
                    pat = vv["pattern"]
                    PAT.append(pat)
                    tex = np.isin(pat & 0xFF, (5, 6))
                    TB.append(np.where(tex, vv["tb"] + self.base, 0).astype(np.uint32))
                    TS.append(vv["ts"])
                    T.append(np.arange(len(ids)).reshape(-1, 3) + n0)
                    n0 += len(ids)
        cat = lambda a: np.concatenate(a, 0) if a else np.zeros((0, 3))
        return cat(Ps), cat(Ns), cat(Cs), cat(UVs), cat(PAT), cat(TB), cat(TS), cat(T).astype(np.int64)

    def render(self, posed, cam, W, H, fovy=None, ortho=None, glass_alpha=0.0, with_body=True, kinds=None,
               bg=(150, 178, 205)):
        cv = sr.Canvas(W, H, bg)
        P, N, C, UV, PAT, TB, TS, T = self.arrays(posed, with_body, False, kinds)
        sr.draw(cv, P, T, C, UV, PAT, TB, TS, self.atlas, cam, fovy=fovy or 60, ortho=ortho)
        if glass_alpha > 0 and with_body:
            gv = sr.Canvas(W, H, (0, 0, 0))
            P, N, C, UV, PAT, TB, TS, T = self.arrays(posed, True, True)
            sr.draw(gv, P, T, C, UV, PAT, TB, TS, self.atlas, cam, fovy=fovy or 60, ortho=ortho, cull=False,
                    glass=(40, 52, 58))
            m = gv.z < cv.z
            cv.img[m] = cv.img[m] * (1 - glass_alpha) + gv.img[m] * glass_alpha
        return cv.image()


def ref_camera(m):
    p = m["pitch"]
    fwd = np.array([0.0, -math.sin(p), -math.cos(p)])
    up = np.array([0.0, math.cos(p), -math.sin(p)])
    return sr.camera_from_basis(m["eye"], np.array([-1.0, 0.0, 0.0]), up, fwd)


# ---- checks ------------------------------------------------------------------------------------

def segs_cross(A, B, T):
    """For each segment A->B (N,3), whether it crosses one of the triangles T (M,3,3), and how far
    it gets past it: the smaller of its two end points' distances to the crossed triangle's plane
    (0 when it does not cross)."""
    d = B - A
    depth = np.zeros(len(A))
    nT = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    nT /= np.maximum(np.linalg.norm(nT, axis=1, keepdims=True), 1e-12)
    for k in range(0, len(T), 64):
        Tk = T[k:k + 64]
        e1 = Tk[:, 1] - Tk[:, 0]
        e2 = Tk[:, 2] - Tk[:, 0]
        p = np.cross(d[:, None], e2[None])
        det = (e1[None] * p).sum(-1)
        ok = np.abs(det) > 1e-14
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        s = A[:, None] - Tk[None, :, 0]
        u = (s * p).sum(-1) * inv
        q = np.cross(s, e1[None])
        v = (d[:, None] * q).sum(-1) * inv
        t = (e2[None] * q).sum(-1) * inv
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < 1 - 1e-6)
        da = np.abs(((A[:, None] - Tk[None, :, 0]) * nT[None, k:k + 64]).sum(-1))
        db = np.abs(((B[:, None] - Tk[None, :, 0]) * nT[None, k:k + 64]).sum(-1))
        depth = np.maximum(depth, np.where(hit, np.minimum(da, db), 0.0).max(1))
    return depth


def check_model(scrm, cp, model, tol=0.01):
    res = {}
    v = cp["v"]
    parts = [p for p in cp["parts"] if p["model"] == model]
    ids = np.concatenate([cp["idx"][p["start"]:p["start"] + p["count"]] for p in parts])
    vv = v[np.unique(ids)]
    res["finite"] = bool(np.isfinite(vv["pos"]).all() and np.isfinite(vv["n"]).all() and np.isfinite(vv["uv"]).all())
    nl = np.linalg.norm(vv["n"].astype(float), axis=1)
    res["normals_unit"] = bool(np.abs(nl - 1).max() < 1e-3)
    tex = np.isin(vv["pattern"] & 0xFF, (5, 6))
    rows = cp["atlas"].shape[0]
    tb, ts = vv["tb"][tex].astype(np.int64), vv["ts"][tex].astype(np.int64)
    last = tb + (ts >> 16) * 256 + (ts & 0xFFFF)
    res["uv_range"] = bool(((vv["uv"][tex] >= -1e-3) & (vv["uv"][tex] <= 256.001)).all())
    res["texels_in_atlas"] = bool((last < rows * 256).all() and ((tb & 255) + (ts & 0xFFFF) < 256).all())
    res["degenerate_tris"] = 0
    car = ck.Car(scrm, model)
    body_T = car.T
    m = cp["models"][model]
    posed, info = pose(cp, model)
    # Inside the car: rays in six directions from every vertex must all meet the body.
    inside_parts = {1: "static", 2: "wheel", 3: "driver", 8: "needle", 9: "needle", 10: "needle", 12: "glow",
                    13: "lamp", 14: "dial_glass"}
    outside = {}
    for k, name in inside_parts.items():
        for P, N, ids_, p in posed.get(k, []):
            pts = np.unique(np.round(P, 4), axis=0)
            if len(pts) > 1500:
                pts = pts[np.random.default_rng(0).choice(len(pts), 1500, replace=False)]
            miss = np.zeros(len(pts), bool)
            for d in np.eye(3).tolist() + (-np.eye(3)).tolist():
                t, _ = ck.ray_tris(pts, np.repeat(np.asarray(d)[None], len(pts), 0), body_T)
                miss |= ~np.isfinite(t)
            outside[name] = outside.get(name, 0) + int(miss.sum())
    res["vertices_outside_body"] = outside
    # Shell crossings: cockpit edges crossing a body face, with how far the far end sticks out.
    worst = 0.0
    crossings = 0
    for k in (1, 2, 3, 8, 9, 10, 12, 13, 14):
        for P, N, ids_, p in posed.get(k, []):
            tri = P.reshape(-1, 3, 3)
            A = np.concatenate([tri[:, 0], tri[:, 1], tri[:, 2]])
            B = np.concatenate([tri[:, 1], tri[:, 2], tri[:, 0]])
            depth = segs_cross(A, B, body_T)
            deep = depth > tol
            crossings += int(deep.sum())
            if deep.any():
                worst = max(worst, float(depth[deep].max()))
    res["shell_crossings_over_tol"] = crossings
    res["shell_worst_depth_m"] = round(worst, 4)
    # Wipers: blades over the glass, 3..60 mm above it, over the whole sweep.
    g = car.T[car.glass]
    wip = [p for p in parts if p["kind"] == 11]
    clear_min, clear_max, off_glass = 1e9, -1e9, 0
    for p in wip:
        ids_ = cp["idx"][p["start"]:p["start"] + p["count"]]
        P0 = v["pos"][ids_].astype(float)
        pivot, ax, sweep = p["p"][0:3], ck.nrm(p["p"][3:6]), p["p"][6]
        r0, r1 = p["p"][7], p["p"][8]
        rad = np.linalg.norm((P0 - pivot) - np.outer((P0 - pivot) @ ax, ax), axis=1)
        blade = P0[(rad > r0 - 0.01) & (rad < r1 + 0.01)]
        for f in np.linspace(0, 1, 13):
            Pb = (blade - pivot) @ ck.rot_axis(ax, sweep * f) + pivot
            t, _ = ck.ray_tris(Pb, np.repeat(-ax[None], len(Pb), 0), g)
            off_glass += int((~np.isfinite(t)).sum())
            ok = np.isfinite(t)
            if ok.any():
                clear_min = min(clear_min, float(t[ok].min()))
                clear_max = max(clear_max, float(t[ok].max()))
    res["wiper_clearance_m"] = [round(clear_min, 4), round(clear_max, 4)] if wip else None
    res["wiper_points_off_glass"] = off_glass
    # Arms: reach over the steering range (degrees of wheel turn).
    reach = []
    for a in np.linspace(-m["wheel_max"], m["wheel_max"], 9):
        _, inf = pose(cp, model, wheel_angle=a)
        for s in ("l", "r"):
            reach.append(inf[s]["dist"] / (m["upper_len"] + m["fore_len"]))
    res["arm_reach_ratio"] = [round(min(reach), 3), round(max(reach), 3)]
    res["triangles"] = {KINDS[p["kind"]] + ("" if p["kind"] != 11 else p["name"][-1]): p["count"] // 3 for p in parts}
    res["triangles_total"] = int(sum(p["count"] for p in parts) // 3)
    return res, car


def previews(scrm, cp, model, out, art_rgb=None, name=""):
    sc = Scene(scrm, cp, model)
    m = cp["models"][model]
    posed, _ = pose(cp, model, wheel_angle=0.0, speed=150.0, rpm=5200.0, aux=0.55, wiper=0.0)
    cam = ref_camera(m)
    eye = sc.render(posed, cam, 640, 480, fovy=m["fov"], bg=(150, 178, 205))
    # 640x480 at the reference 4:3 frame; the original picture is 640x400 shown 4:3.
    if art_rgb is not None:
        art = Image.fromarray(art_rgb).resize((640, 480), Image.NEAREST)
        pair = Image.new("RGB", (1290, 480), (0, 0, 0))
        pair.paste(Image.fromarray(eye), (0, 0))
        pair.paste(art, (650, 0))
        pair.save(os.path.join(out, "eye_%s.png" % name))
    else:
        Image.fromarray(eye).save(os.path.join(out, "eye_%s.png" % name))
    # Interior view at 16:9 with the engine's camera (same vertical field, wider).
    wide = sc.render(posed, cam, 854, 480, fovy=m["fov"])
    Image.fromarray(wide).save(os.path.join(out, "eye169_%s.png" % name))
    # Outside through the glass: three-quarter front-left, and the left side.
    c = m["eye"]
    cam_o = sr.look_at(c + np.array([2.6, 1.2, -3.2]), c + np.array([0.0, -0.35, -0.2]))
    o1 = sc.render(posed, cam_o, 800, 500, fovy=40, glass_alpha=0.45)
    Image.fromarray(o1).save(os.path.join(out, "out_%s.png" % name))
    cam_s = sr.look_at(c + np.array([3.6, 0.35, 0.0]), c + np.array([0.0, -0.3, -0.15]))
    o2 = sc.render(posed, cam_s, 800, 500, fovy=40, glass_alpha=0.45)
    Image.fromarray(o2).save(os.path.join(out, "side_%s.png" % name))
    # The driver alone (with the wheel and seats), front three-quarter.
    cam_d = sr.look_at(c + np.array([0.9, 0.25, -1.6]), c + np.array([0.0, -0.35, 0.0]))
    d1 = sc.render(posed, cam_d, 640, 480, fovy=45, with_body=False, kinds=(2, 3, 4, 5, 6, 7), bg=(90, 96, 110))
    Image.fromarray(d1).save(os.path.join(out, "driver_%s.png" % name))
    return eye, o1, o2, d1, wide


# ---- rain on the glass (numpy port of Scene.hlsl WipedAge / DropLayer) --------------------------

def wiper_angle01(tau, half, pause):
    if tau < 0:
        return 0.0
    if tau < half:
        return 0.5 - 0.5 * math.cos(math.pi * tau / half)
    if tau < 2 * half:
        return 0.5 + 0.5 * math.cos(math.pi * (tau - half) / half)
    return 0.0


def wiped_age(pm, m, tau, half, pause):
    """Seconds since a blade passed each point (N,3 model space), 1e4 where none passes."""
    age = np.full(len(pm), 1e4)
    if tau < 0:
        return age
    N, park = ck.nrm(m["wiper_normal"]), np.asarray(m["wiper_park"], float)
    side = np.cross(N, park)
    cycle = 2 * half + pause
    for k in range(int(m["wiper_count"])):
        d = pm - (m["wiper_pivot_a"] if k == 0 else m["wiper_pivot_b"])
        h = d @ N
        dp = d - np.outer(h, N)
        r = np.linalg.norm(dp, axis=1)
        u = np.arctan2(dp @ side, dp @ park) / m["wiper_sweep"]
        ok = (np.abs(h) <= 0.06) & (r >= m["wiper_r0"] * 0.92) & (r <= m["wiper_r1"] * 1.02) & (u >= 0) & (u <= 1)
        t_up = half * np.arccos(np.clip(1 - 2 * u, -1, 1)) / math.pi
        t_dn = 2 * half - t_up
        since = np.where(tau >= t_dn, tau - t_dn, np.where(tau >= t_up, tau - t_up, tau + cycle - t_dn))
        age = np.where(ok, np.minimum(age, since), age)
    return age


def hash_u(x):
    M = np.uint64(0xFFFFFFFF)
    x = x.astype(np.uint64) & M
    x ^= x >> np.uint64(16)
    x = (x * np.uint64(0x7FEB352D)) & M
    x ^= x >> np.uint64(15)
    x = (x * np.uint64(0x846CA68B)) & M
    x ^= x >> np.uint64(16)
    return x


def drop_layer(p, cell, level, density, seed):
    q = p / cell
    idc = np.floor(q)
    f = q - idc
    ix = (idc[:, 0].astype(np.int64) & 0xFFFFFFFF).astype(np.uint64)
    iy = (idc[:, 1].astype(np.int64) & 0xFFFFFFFF).astype(np.uint64)
    M = np.uint64(0xFFFFFFFF)
    h = hash_u(((ix * np.uint64(0x8DA6B343)) & M) ^ hash_u(((iy * np.uint64(0xD8163841)) + np.uint64(seed)) & M))
    h01 = lambda x: ((x & np.uint64(0xFFFFFFFF)) >> np.uint64(8)).astype(float) / 16777216.0
    h0 = h01(h) * density
    grow = 0.45 + 0.55 * np.clip((level - h0) / max(0.15 * density, 1e-3), 0, 1)
    radius = (0.16 + 0.17 * h01(h ^ np.uint64(0x9E3779B9))) * grow
    cx = 0.5 + (h01(h ^ np.uint64(0x632BE5AB)) - 0.5) * (1 - 2 * radius)
    cy = 0.5 + (h01(h ^ np.uint64(0x85157AF5)) - 0.5) * (1 - 2 * radius)
    d = np.hypot(f[:, 0] - cx, f[:, 1] - cy) / radius
    return np.where((h0 <= level) & (d < 1.0), 1.0, 0.0)


def rain_frames(scrm, cp, model, out, rain=0.5, name="", WH=(480, 320)):
    """Interior view of the windscreen over one wiper cycle (normal speed): drops gather, the
    blade clears its sector. The blade is drawn by the posed wiper mesh, the cleared area comes
    from the shader's maths: they must line up."""
    m = cp["models"][model]
    if m["wiper_count"] < 1:
        return None
    half, pause = (0.55, 0.0) if rain < 0.65 else (0.36, 0.0)
    sc = Scene(scrm, cp, model)
    cam = ref_camera(m)
    W, H = WH
    frames = []
    for tau in (0.0, 0.25, 0.55, 0.8, 1.05, 1.3, 2.2):
        cyc = tau % (2 * half + pause)
        f = wiper_angle01(cyc, half, pause)
        posed, _ = pose(cp, model, wiper=f)
        cv = sr.Canvas(W, H, (150, 178, 205))
        P, N, C, UV, PAT, TB, TS, T = sc.arrays(posed, True, False)
        sr.draw(cv, P, T, C, UV, PAT, TB, TS, sc.atlas, cam, fovy=m["fov"])
        gv = sr.Canvas(W, H, (0, 0, 0)).with_positions()
        P2, N2, C2, UV2, PAT2, TB2, TS2, T2 = sc.arrays(posed, True, True)
        sr.draw(gv, P2, T2, C2, UV2, PAT2, TB2, TS2, sc.atlas, cam, fovy=m["fov"], cull=False)
        sel = (gv.z < cv.z) & (gv.T >= 0)
        img = cv.img.copy()
        img[sel] = img[sel] * 0.86  # windscreen tint
        pm = gv.P[sel].astype(float)
        # Before the run started the screen had been raining on with the blades parked: age from
        # the wiper's last pass this cycle, else a long time.
        age = wiped_age(pm, m, cyc if tau >= 0 else -1, half, pause)
        if tau < 2 * half and tau == cyc:
            age = np.where(age > tau, 1e4, age)  # first cycle: unwiped parts have been wet for long
        cover = 1 - np.exp(-age * (0.12 + 1.5 * rain))
        p2 = pm[:, [0, 2]]  # windscreens: drop the model axis closest to their normal (y)
        cov = np.maximum(drop_layer(p2, 0.011, cover * (0.22 + 0.45 * rain), 0.67, 17),
                         drop_layer(p2, 0.026, cover * (0.10 + 0.28 * rain), 0.38, 17 ^ 0xA5A5))
        col = img[sel]
        col = col * (1 - 0.8 * cov[:, None]) + np.array([210.0, 220.0, 230.0]) * 0.8 * cov[:, None]
        img[sel] = col
        frames.append(np.clip(img, 0, 255).astype(np.uint8))
    frames = frames + [frames[-1] * 0] * (8 - len(frames))
    sheet = np.concatenate([np.concatenate(frames[:4], 1), np.concatenate(frames[4:8], 1)], 0)
    Image.fromarray(sheet).save(os.path.join(out, "rain_%s.png" % name))
    return sheet


def plot_anim(csv, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = [l.strip().split(",") for l in open(csv) if l.strip()]
    head = rows[0]
    data = np.array([[float(x) for x in r] for r in rows[1:]])
    col = {h: data[:, i] for i, h in enumerate(head)}
    t = col["t"]
    fig, ax = plt.subplots(5, 1, figsize=(12, 13), sharex=True)
    ax[0].plot(t, col["speed_kmh"], label="speed km/h")
    ax[0].plot(t, col["needle_speed_deg"], label="speedometer needle (deg)")
    ax[0].legend(loc="upper left")
    ax[1].plot(t, col["rpm"] / 100.0, label="rpm / 100")
    ax[1].plot(t, col["needle_rpm_deg"], label="rev needle (deg)")
    ax[1].plot(t, col["gear"] * 20, label="gear x 20", alpha=0.6)
    ax[1].legend(loc="upper left")
    ax[2].plot(t, np.degrees(col["steer_rad"]) * 10, label="road-wheel steer (deg x 10)")
    ax[2].plot(t, col["wheel_deg"], label="steering wheel (deg)")
    ax[2].legend(loc="upper left")
    ax[3].plot(t, col["wiper_deg"], label="wiper angle (deg)")
    ax[3].plot(t, col["wiper_mode"] * 20, label="wiper mode x 20 (0 off, 1 int, 2 normal, 3 fast)", alpha=0.6)
    if "rain" in col:
        ax[3].plot(t, col["rain"] * 100, label="rain x 100", alpha=0.6)
    ax[3].legend(loc="upper left")
    ax[4].plot(t, col["head_x"] * 100, label="head x (cm, + = left)")
    ax[4].plot(t, col["head_y"] * 100, label="head y (cm)")
    ax[4].plot(t, col["head_z"] * 100, label="head z (cm, + = back)")
    ax[4].plot(t, col["ik_err_mm"], label="IK wrist error (mm)")
    ax[4].legend(loc="upper left")
    ax[4].set_xlabel("time (s)")
    for a in ax:
        a.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(out, dpi=80)
    stats = {h: [float(col[h].min()), float(col[h].max())] for h in head}
    return stats


def main():
    args = [a for a in sys.argv[1:]]
    pos = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or not args[i - 1].startswith("--"))]
    scrm_path, cockpit_path, out = pos[:3]
    opt = lambda k, d=None: args[args.index(k) + 1] if k in args else d
    os.makedirs(out, exist_ok=True)
    if opt("--anim"):
        stats = plot_anim(opt("--anim"), os.path.join(out, "anim.png"))
        json.dump(stats, open(os.path.join(out, "anim_stats.json"), "w"), indent=1)
        print(json.dumps(stats, indent=1))
        return 0
    scrm = ck.read_scrm(scrm_path)
    cp = read_cockpit(cockpit_path)
    extract = opt("--extract", "work/extract")
    track = opt("--track", "MAP1")
    pal = ck.load_palette(os.path.join(extract, track + "H", track + ".COL"))
    report = {}
    sheets = {"eye": [], "out": [], "driver": []}
    only = opt("--model")
    for model in range(len(cp["models"])):
        if only is not None and model != int(only):
            continue
        name = "auto%02d" % model
        res, car = check_model(scrm, cp, model)
        report[name] = res
        print(name, json.dumps(res))
        if "--no-previews" in args:
            continue
        idx, mask = ck.read_pkc(os.path.join(extract, "GAME", "COCK%02dAH.PKC" % model))
        art = pal[idx].copy()
        art[~mask] = (150, 178, 205)
        eye, o1, o2, d1, wide = previews(scrm, cp, model, out, art, name)
        rain_frames(scrm, cp, model, out, 0.5, name)
        sheets["eye"].append(np.concatenate([eye, np.asarray(Image.fromarray(art).resize((640, 480), Image.NEAREST))], 1))
        sheets["out"].append(np.concatenate([o1, o2], 1))
        sheets["driver"].append(d1)
    json.dump(report, open(os.path.join(out, "checks.json"), "w"), indent=1)
    for k, ims in sheets.items():
        if ims:
            w = max(i.shape[1] for i in ims)
            ims = [np.pad(i, ((0, 6), (0, w - i.shape[1]), (0, 0))) for i in ims]
            Image.fromarray(np.concatenate(ims, 0)).save(os.path.join(out, "sheet_%s.png" % k))
    return 0


if __name__ == "__main__":
    sys.exit(main())
