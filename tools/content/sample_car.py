"""CC0 sample car: a low-poly sports car built entirely by code (tools/content/make_samples.py).

The body is a loft of cross-sections along the car (nose at +Z, glTF convention), with wheel
arches cut into the lower sides, glass areas, a painted texture (racing stripes, door roundel
with a number) and separate parts: lamps, grille, spoiler, mirrors, exhaust. The wheels are
lathed tyres with a tread texture and a spoked rim disc, one node per corner with its pivot at
the axle centre. A second, lit copy of the tail lamps ("lamp_brake") is drawn while braking.
"""

import math

import numpy as np
from PIL import Image, ImageDraw

import procgen as pg
from gltf_io import GltfBuilder

# Dimensions (metres)
LENGTH = 4.30
Z_FRONT, Z_REAR = LENGTH / 2, -LENGTH / 2
WHEEL_R = 0.33
WHEEL_W = 0.25
WHEEL_X = 0.785
AXLE_F, AXLE_R = 1.33, -1.25
ARCH_R = 0.37
PAINT_RGB = (196, 24, 30)

# Profile keys along the car: u = 0 at the nose, 1 at the tail.
KEYS = {
    "w": [(0, 0.50), (0.02, 0.70), (0.06, 0.84), (0.14, 0.915), (0.20, 0.93), (0.5, 0.915), (0.78, 0.93),
          (0.9, 0.925), (0.97, 0.88), (1.0, 0.80)],
    "yb": [(0, 0.28), (0.03, 0.18), (0.08, 0.14), (0.9, 0.14), (0.96, 0.20), (1.0, 0.30)],
    "ys": [(0, 0.38), (0.03, 0.50), (0.08, 0.64), (0.16, 0.78), (0.22, 0.80), (0.30, 0.77), (0.45, 0.76),
           (0.62, 0.79), (0.74, 0.84), (0.82, 0.86), (0.92, 0.86), (0.98, 0.84), (1.0, 0.76)],
    "yt": [(0, 0.44), (0.03, 0.56), (0.10, 0.68), (0.28, 0.80), (0.31, 0.83), (0.45, 1.15), (0.50, 1.20),
           (0.62, 1.19), (0.70, 1.12), (0.80, 0.96), (0.86, 0.93), (0.96, 0.92), (1.0, 0.80)],
}
WINDSCREEN = (0.305, 0.465)
REAR_WINDOW = (0.655, 0.80)
SIDE_WINDOW = (0.335, 0.735)
B_PILLAR = (0.545, 0.565)


def _curve(keys):
    """Smooth interpolation through key points (dense table, then a light Gaussian blur)."""
    ku = np.array([k[0] for k in keys])
    kv = np.array([k[1] for k in keys])
    xs = np.linspace(0, 1, 2001)
    ys = np.interp(xs, ku, kv)
    sig = 12
    ker = np.exp(-0.5 * (np.arange(-3 * sig, 3 * sig + 1) / sig) ** 2)
    ker /= ker.sum()
    padded = np.concatenate([np.full(3 * sig, ys[0]), ys, np.full(3 * sig, ys[-1])])
    ys = np.convolve(padded, ker, mode="valid")
    return lambda u: float(np.interp(u, xs, ys))


PROFILE = {k: _curve(v) for k, v in KEYS.items()}


def cabin(u):
    return float(pg.smoothstep(0.27, 0.33, u) * (1 - pg.smoothstep(0.78, 0.86, u)))


def z_of(u):
    return Z_FRONT - LENGTH * u


def section(u):
    """Half cross-section (x >= 0) at u: 10 points from the bottom centre to the top centre."""
    w, yb, ys, yt = (PROFILE[k](u) for k in ("w", "yb", "ys", "yt"))
    f = cabin(u)
    z = z_of(u)
    ya, xin = yb + 0.03, w - 0.06
    for zw in (AXLE_F, AXLE_R):
        dz = abs(z - zw)
        if dz < ARCH_R:
            ya = WHEEL_R + math.sqrt(ARCH_R * ARCH_R - dz * dz)
            xin = WHEEL_X - WHEEL_W / 2 - 0.03
    c4 = ya + 0.03
    c5 = max(ys - 0.12, c4 + 0.01)
    c6 = max(ys, c5 + 0.01)
    hood7 = (w - 0.12, ys + (yt - ys) * 0.5)
    cab7 = (w - 0.10, ys + 0.03)
    hood8 = (w * 0.5, yt - 0.005)
    cab8 = (0.66, yt - 0.04)
    p7 = (hood7[0] + (cab7[0] - hood7[0]) * f, hood7[1] + (cab7[1] - hood7[1]) * f)
    p8 = (hood8[0] + (cab8[0] - hood8[0]) * f, hood8[1] + (cab8[1] - hood8[1]) * f)
    return [(0.0, yb), (xin, yb), (xin, ya), (w - 0.035, ya), (w, c4), (w, c5), (w - 0.03, c6), p7, p8, (0.0, yt)]


def stations():
    us = list(np.linspace(0, 1, 76))
    for zw in (AXLE_F, AXLE_R):
        for edge in (zw + ARCH_R, zw - ARCH_R):
            ue = (Z_FRONT - edge) / LENGTH
            us += [ue - 0.0006, ue + 0.0006]
    return sorted(set(round(u, 6) for u in us if 0 <= u <= 1))


S_TOP_RANGE = 3.2  # metres of section arc mapped to one half of the paint texture


def material_of(seg, u):
    """Material key of section segment `seg` (between points seg and seg+1) at u."""
    if seg == 0:
        return "under"
    if seg in (1, 2):
        return "liner"
    in_ = lambda r: r[0] <= u <= r[1]  # noqa: E731
    if seg == 7 and in_(SIDE_WINDOW) and not in_(B_PILLAR):
        return "glass"
    if seg == 8 and (in_(WINDSCREEN) or in_(REAR_WINDOW)):
        return "glass"
    return "paint"


SMOOTH_GROUP = {0: 0, 1: 1, 2: 1, 3: 2, 4: 3, 5: 3, 6: 3, 7: 4, 8: 4}


def build_body(acc, mats):
    us = stations()
    secs = [section(u) for u in us]
    n_k = len(secs[0])
    # s_top: arc length from the top centre down the section (paint texture v).
    s_top = []
    for sec in secs:
        acc_len = [0.0] * n_k
        for k in range(n_k - 2, -1, -1):
            acc_len[k] = acc_len[k + 1] + math.dist(sec[k], sec[k + 1])
        s_top.append(acc_len)

    for side in (1, -1):
        groups = {}  # (material, group) -> {(i, k): vertex index}, positions, uvs, tris
        for i in range(len(us) - 1):
            um = (us[i] + us[i + 1]) / 2
            for seg in range(n_k - 1):
                mat = material_of(seg, um)
                key = (mat, SMOOTH_GROUP[seg])
                g = groups.setdefault(key, {"index": {}, "P": [], "UV": [], "T": []})

                def vid(ii, kk, g=g):
                    if (ii, kk) not in g["index"]:
                        x, y = secs[ii][kk]
                        g["index"][(ii, kk)] = len(g["P"])
                        g["P"].append((side * x, y, z_of(us[ii])))
                        tu = us[ii] if side > 0 else 1.0 - us[ii]
                        tv = min(s_top[ii][kk], S_TOP_RANGE) / S_TOP_RANGE * 0.5 + (0.0 if side > 0 else 0.5)
                        g["UV"].append((tu, tv))
                    return g["index"][(ii, kk)]
                a, b = vid(i, seg), vid(i + 1, seg)
                c, d = vid(i + 1, seg + 1), vid(i, seg + 1)
                # Left half (x > 0): (i,k) (i+1,k) (i+1,k+1) faces outward; mirrored on the right.
                if side > 0:
                    g["T"] += [(a, b, c), (a, c, d)]
                else:
                    g["T"] += [(a, c, b), (a, d, c)]
        for (mat, _), g in groups.items():
            P, T = np.array(g["P"]), np.array(g["T"])
            N = pg.vertex_normals(P, T)
            # Vertices on the centre plane: symmetric normal, no crease along the roof line.
            centre = np.abs(P[:, 0]) < 1e-6
            N[centre, 0] = 0.0
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
            uv = np.array(g["UV"]) if mat == "paint" else None
            acc.add(mats[mat], P, T, N, uv)

    # End caps: black nose (grille opening), painted tail panel (plain paint texel).
    for i, outward, mat in ((0, 1.0, "trim"), (len(us) - 1, -1.0, "paint")):
        ring = [(x, y) for x, y in secs[i]] + [(-x, y) for x, y in reversed(secs[i])]
        pts = [(x, y, z_of(us[i])) for x, y in ring]
        cen = tuple(np.mean(pts, axis=0))
        P = np.array([cen] + pts)
        T = np.array([(0, 1 + k, 1 + (k + 1) % len(pts)) for k in range(len(pts))])
        T = pg.orient(P, T, lambda c, o=outward: np.tile([0, 0, o], (len(c), 1)))
        Q, TQ, NQ = pg.flat(P, T)
        uv = np.tile([0.004, 0.07], (len(Q), 1)) if mat == "paint" else None
        acc.add(mats[mat], Q, TQ, NQ, uv)
    door_u = (SIDE_WINDOW[0] + B_PILLAR[0]) / 2
    k_door = min(range(len(us)), key=lambda j: abs(us[j] - door_u))
    return {"door_u": us[k_door], "door_s": (s_top[k_door][4] + s_top[k_door][6]) / 2}


def surface_y(u):
    """Approximate top-surface height at u (hood / deck centre)."""
    return PROFILE["yt"](u)


def add_box(acc, mat, center, size, yaw=0.0, pitch=0.0, uv=None):
    P, T, N, UV = pg.box(center, size, yaw)
    if pitch:
        c = np.array(center)
        cp, sp = math.cos(pitch), math.sin(pitch)
        R = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
        P = (P - c) @ R.T + c
        N = N @ R.T
    acc.add(mat, P, T, N, uv if uv is not None else UV)


def build_details(acc, lamp_acc, mats):
    # Headlights: flat lenses on the sloping nose.
    u_h = 0.045
    zh, yh = z_of(u_h), surface_y(u_h)
    slope = math.atan2(surface_y(0.07) - surface_y(0.02), LENGTH * 0.05)
    for sx in (1, -1):
        add_box(acc, mats["headlight"], (sx * 0.56, yh - 0.01, zh), (0.34, 0.05, 0.20), pitch=slope)
    # Grille / intake under the nose, side air intake ducts.
    add_box(acc, mats["trim"], (0, 0.24, Z_FRONT - 0.04), (1.10, 0.12, 0.10))
    # Tail: lamps (unlit lenses), lit copy for braking, diffuser, exhaust.
    zt = Z_REAR - 0.012
    for sx in (1, -1):
        add_box(acc, mats["taillight"], (sx * 0.54, 0.64, zt), (0.42, 0.09, 0.03))
        add_box(lamp_acc, mats["brake_lit"], (sx * 0.54, 0.64, zt - 0.006), (0.43, 0.10, 0.03))
    add_box(acc, mats["trim"], (0, 0.24, Z_REAR - 0.03), (1.30, 0.14, 0.08))
    for sx in (1, -1):
        P, T, UV = pg.lathe([(0.045, 0.0), (0.045, 0.16)], 10, axis="x")
        P = P[:, [1, 2, 0]] * np.array([1, 1, -1])  # axis along -Z
        P += np.array([sx * 0.36, 0.22, Z_REAR + 0.05])
        T = pg.orient_global(P, T, lambda c, sx=sx: (c - np.array([sx * 0.36, 0.22, 0.0])) * np.array([1, 1, 0]))
        acc.add(mats["chrome"], P, T)
    # Rear wing on two struts.
    u_w = 0.955
    yd = surface_y(u_w)
    add_box(acc, mats["trim"], (0, yd + 0.17, z_of(u_w) + 0.02), (1.56, 0.035, 0.30), pitch=-0.10)
    for sx in (1, -1):
        add_box(acc, mats["trim"], (sx * 0.52, yd + 0.08, z_of(u_w) + 0.03), (0.04, 0.17, 0.12))
        add_box(acc, mats["trim"], (sx * 0.79, yd + 0.20, z_of(u_w) + 0.02), (0.02, 0.12, 0.34))
    # Door mirrors at the A-pillar base.
    u_m = 0.345
    for sx in (1, -1):
        add_box(acc, mats["trim"], (sx * 0.93, PROFILE["ys"](u_m) + 0.10, z_of(u_m)), (0.14, 0.08, 0.13))


def build_wheel(side, mats):
    """One wheel around its own centre (axle along X); side +1 = left (outer face +X)."""
    acc = pg.MeshAcc()
    hw = WHEEL_W / 2
    # Tyre profile from the outer rim lip over the tread to the inner lip: (radius, x).
    prof = [(0.215, hw * 0.84), (0.27, hw), (0.312, hw * 0.96), (WHEEL_R, hw * 0.80), (WHEEL_R, 0.0),
            (WHEEL_R, -hw * 0.80), (0.312, -hw * 0.96), (0.27, -hw), (0.215, -hw * 0.84)]
    P, T, UV = pg.lathe([(r, x) for r, x in prof], 32, axis="x", v_repeat=6.0)
    T = pg.orient_global(P, T, lambda c: c * np.array([0.0, 1, 1]))
    UV = UV[:, [1, 0]]  # u across the profile, v around
    acc.add(mats["tyre"], P, T, None, UV)
    # Rim face (dished: centre recessed) with the spoke texture, edge on the tyre lip.
    seg = 32
    ring = [(hw * 0.84, 0.216 * math.cos(2 * math.pi * s / seg), 0.216 * math.sin(2 * math.pi * s / seg))
            for s in range(seg)]
    RP = np.array([(hw * 0.55, 0.0, 0.0)] + ring)
    RT = np.array([(0, 1 + s, 1 + (s + 1) % seg) for s in range(seg)])
    RT = pg.orient(RP, RT, lambda c: np.tile([1, 0, 0], (len(c), 1)))
    RUV = np.stack([0.5 + RP[:, 2] / 0.43, 0.5 - RP[:, 1] / 0.43], axis=1)
    RN = np.tile([1.0, 0.0, 0.0], (len(RP), 1))
    acc.add(mats["rim"], RP, RT, RN, RUV)
    # Inner disc (dark), so nothing shows through from inside the arch.
    IP = np.array([(-hw * 0.84, 0.0, 0.0)] + [(-hw * 0.84, y, z) for _, y, z in ring])
    IT = pg.orient(IP, RT.copy(), lambda c: np.tile([-1, 0, 0], (len(c), 1)))
    acc.add(mats["liner"], IP, IT)
    if side < 0:
        mirrored = pg.MeshAcc()

        def mirror(p, n):
            return p * np.array([-1, 1, 1]), n * np.array([-1, 1, 1])
        for mat, part in acc.parts.items():
            pos = np.concatenate(part["positions"])
            nrm = np.concatenate(part["normals"])
            tri = np.concatenate(part["indices"])[:, [0, 2, 1]]
            pos, nrm = mirror(pos, nrm)
            mirrored.add(mat, pos, tri, nrm, np.concatenate(part["uvs"]))
        acc = mirrored
    return acc


# ---- textures -------------------------------------------------------------------------------

def paint_texture(door_u, door_s, size=512):
    """Body paint: red with two white racing stripes over the top and a number roundel on each
    door. Top half of the image = left side, bottom half = right side (see build_body)."""
    ss = 2
    W = H = size * ss
    rng = np.random.default_rng(7)
    noise = pg.fbm(W // 4, H // 4, 8, 3, rng)
    base = np.asarray(PAINT_RGB, float) / 255.0
    img = np.ones((H // 4, W // 4, 3)) * base[None, None, :] * (0.97 + 0.06 * noise[:, :, None])
    im = pg.to_image(img).resize((W, H), Image.BICUBIC)
    d = ImageDraw.Draw(im)
    px_u = W  # pixels per unit u
    px_s = (H / 2) / S_TOP_RANGE  # pixels per metre of section arc
    white, black = (242, 240, 232), (16, 16, 18)
    for half in (0, 1):
        y0 = half * H / 2
        d.rectangle([0, y0 + 0.055 * px_s, W, y0 + 0.195 * px_s], fill=white)
        d.rectangle([0, y0 + 0.215 * px_s, W, y0 + 0.235 * px_s], fill=white)
        cu = door_u if half == 0 else 1.0 - door_u
        cx, cy = cu * px_u, y0 + door_s * px_s
        rx, ry = 0.25 / LENGTH * px_u, 0.25 * px_s
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=white)
        rx2, ry2 = 0.235 / LENGTH * px_u, 0.235 * px_s
        d.ellipse([cx - rx2, cy - ry2, cx + rx2, cy + ry2], outline=black, width=2 * ss)
        # Number 7 (polygon in a box of 0.3 m x 0.36 m, x right, y down).
        bw, bh = 0.30, 0.36
        poly = [(0.10, 0.06), (0.92, 0.06), (0.92, 0.22), (0.52, 0.95), (0.30, 0.95), (0.66, 0.24), (0.10, 0.24)]
        pts = [(cx + (px - 0.5) * bw / LENGTH * px_u, cy + (py - 0.5) * bh * px_s) for px, py in poly]
        d.polygon(pts, fill=black)
    return im.resize((size, size), Image.LANCZOS)


def tyre_texture(size=128):
    """u across the tyre (outer lip .. tread .. inner lip), v around (repeats 6 times)."""
    rng = np.random.default_rng(11)
    n = pg.fbm(size, size, 16, 3, rng)
    u = (np.arange(size) + 0.5) / size
    tread = (u > 0.30) & (u < 0.70)
    col = np.ones((size, size, 3)) * (0.13 + 0.03 * n)[:, :, None]
    side = ~tread
    col[:, side] *= 0.85
    v = (np.arange(size) + 0.5) / size
    U, V = np.meshgrid(u, v)
    groove = (np.abs(U - 0.42) < 0.018) | (np.abs(U - 0.58) < 0.018)
    sipe = tread[None, :] & (np.abs(((V * 8 + np.abs(U - 0.5) * 3) % 1.0) - 0.5) < 0.06)
    col[groove | sipe] *= 0.45
    ring = (np.abs(U - 0.12) < 0.01) | (np.abs(U - 0.88) < 0.01)
    col[ring] *= 1.5
    return pg.to_image(col)


def rim_texture(size=256):
    """Five-spoke rim seen face on, radius 1 = rim edge."""
    c = (np.arange(size) + 0.5) / size * 2 - 1
    X, Y = np.meshgrid(c, c)
    r = np.hypot(X, Y)
    a = np.arctan2(Y, X)
    spoke_a = np.abs(((a / (2 * np.pi) * 5) % 1.0) - 0.5)  # 0.5 at a spoke centre
    width = 0.5 - (0.10 + 0.07 * (1 - r))
    spoke = spoke_a > width
    silver = np.array([0.80, 0.81, 0.83])
    dark = np.array([0.10, 0.10, 0.11])
    col = np.ones((size, size, 3)) * dark
    face = (r < 0.93) & (spoke | (r < 0.30))
    shade = (0.85 + 0.15 * np.cos(a - 0.8))[:, :, None]
    col[face] = (silver * shade)[face]
    col[(r >= 0.93)] = silver * 0.9
    col[(r > 0.87) & (r < 0.93)] = silver * 0.55
    col[r < 0.13] = np.array([0.18, 0.18, 0.2])
    col[(r > 0.11) & (r < 0.13)] = silver
    # Brake disc behind the gaps.
    disc = (~face) & (r > 0.35) & (r < 0.80)
    col[disc] = np.array([0.30, 0.30, 0.31])
    return pg.to_image(col)


# ---- assembly -------------------------------------------------------------------------------

def build(out_glb):
    """Writes the car .glb; returns stats for the manifest and the report."""
    b = GltfBuilder()
    acc = pg.MeshAcc()
    lamp = pg.MeshAcc()
    # Geometry first with material keys (the body tells where the doors are, for the paint
    # texture), then the glTF materials; remap() swaps the keys for material indices.
    mats = {k: k for k in ("paint", "glass", "trim", "under", "liner", "headlight", "taillight", "chrome",
                           "brake_lit", "tyre", "rim")}
    info = build_body(acc, mats)
    build_details(acc, lamp, mats)
    wheels = {c: build_wheel(1 if c.endswith("L") else -1, mats) for c in ("FL", "FR", "RL", "RR")}

    paint = paint_texture(info["door_u"], info["door_s"])
    tex_paint = b.add_image(pg.encode(paint), "image/png", "paint")
    tex_tyre = b.add_image(pg.encode(tyre_texture()), "image/png", "tyre")
    tex_rim = b.add_image(pg.encode(rim_texture()), "image/png", "rim")
    real = {
        "paint": b.add_material("paint", (1, 1, 1, 1), tex_paint, roughness=0.28, metallic=0.0),
        "glass": b.add_material("glass", pg.factor((16, 20, 26)), roughness=0.05),
        "trim": b.add_material("trim_black", pg.factor((22, 22, 24)), roughness=0.45),
        "under": b.add_material("underbody", pg.factor((12, 12, 12)), roughness=0.9),
        "liner": b.add_material("arch_liner", pg.factor((14, 14, 15)), roughness=0.9),
        "headlight": b.add_material("headlight_lens", pg.factor((226, 232, 238)), roughness=0.08),
        "taillight": b.add_material("taillight_lens", pg.factor((120, 10, 12)), roughness=0.1),
        "chrome": b.add_material("chrome", pg.factor((205, 207, 212)), roughness=0.15, metallic=1.0),
        "brake_lit": b.add_material("brake_lamp_lit", pg.factor((255, 40, 28)), roughness=0.3,
                                    emissive=[1.0, 0.08, 0.04]),
        "tyre": b.add_material("tyre", (1, 1, 1, 1), tex_tyre, roughness=0.85),
        "rim": b.add_material("rim", (1, 1, 1, 1), tex_rim, roughness=0.3, metallic=0.6),
    }

    def remap(a):
        out = pg.MeshAcc()
        for k, p in a.parts.items():
            out.add(real[k], np.concatenate(p["positions"]), np.concatenate(p["indices"]),
                    np.concatenate(p["normals"]), np.concatenate(p["uvs"]))
        return out

    body_mesh = b.add_mesh("body", remap(acc).to_primitives())
    lamp_mesh = b.add_mesh("lamp_brake", remap(lamp).to_primitives())
    children = [b.add_node("body", body_mesh, root=False), b.add_node("lamp_brake", lamp_mesh, root=False)]
    tris = acc.triangle_count() + lamp.triangle_count()
    for corner, w in wheels.items():
        x = WHEEL_X if corner.endswith("L") else -WHEEL_X
        z = AXLE_F if corner.startswith("F") else AXLE_R
        m = b.add_mesh("wheel_" + corner, remap(w).to_primitives())
        children.append(b.add_node("wheel_" + corner, m, translation=(x, WHEEL_R, z), root=False))
        tris += w.triangle_count()
    b.add_node("cc0_roadster", children=children)
    b.write_glb(out_glb)
    return {"triangles": tris, "length": LENGTH, "width": 2 * PROFILE["w"](0.2), "height": PROFILE["yt"](0.5),
            "wheelbase": AXLE_F - AXLE_R}
