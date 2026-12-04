"""CPU preview of built packs (.scpk), no GPU: a small painter's-algorithm renderer with the
engine's conventions (left-handed, XMMatrixLookAtLH-style camera, back faces culled with
clockwise = front, the car placed on its path like ScreamerScene: nose -Z turned to the
travel direction). Flat shading with the texture colour at each triangle's centre, so it shows
orientation, winding, placement and materials, not the final look.

    python tools/content/preview.py car CAR.scpk OUT.png
    python tools/content/preview.py track TRACK.scpk OUT.png [CAR.scpk]
"""

import io
import math
import sys

import numpy as np
from PIL import Image, ImageDraw

import scpk

SUN = np.array([0.45, 0.55, -0.70]) / np.linalg.norm([0.45, 0.55, -0.70])  # Renderer.cpp sunDir


def textures(pack):
    return [np.asarray(Image.open(io.BytesIO(p)).convert("RGBA"), dtype=np.float64) / 255.0 for p in pack["textures"]]


def tri_colors(pack, tris, tex):
    """Per-triangle base colour: vertex colour x texel at the centre UV (wrapping)."""
    v = pack["vertices"]
    c = v["color"][tris[:, 0]]
    rgb = np.stack([c & 255, (c >> 8) & 255, (c >> 16) & 255], axis=1) / 255.0
    layer = v["texBase"][tris[:, 0]]
    uv = v["uv"][tris].mean(axis=1)
    for k, t in enumerate(tex):
        sel = layer == k
        if sel.any():
            h, w = t.shape[:2]
            x = (np.floor((uv[sel, 0] % 1.0) * w)).astype(int) % w
            y = (np.floor((uv[sel, 1] % 1.0) * h)).astype(int) % h
            rgb[sel] *= t[y, x, :3]
    unlit = (v["texSize"][tris[:, 0]] & scpk.FLAG_UNLIT) != 0
    return rgb, unlit


class Camera:
    def __init__(self, eye, at, fov=62.0, size=(640, 400)):
        self.eye = np.asarray(eye, float)
        z = np.asarray(at, float) - self.eye
        z /= np.linalg.norm(z)
        x = np.cross([0.0, 1.0, 0.0], z)
        x /= np.linalg.norm(x)
        self.axes = (x, np.cross(z, x), z)
        self.f = 1.0 / math.tan(math.radians(fov) / 2)
        self.size = size

    def project(self, p):
        x, y, z = self.axes
        rel = p - self.eye
        vx, vy, vz = rel @ x, rel @ y, rel @ z
        w, h = self.size
        safe = np.maximum(vz, 1e-3)
        sx = (vx / safe * self.f / (w / h) + 1) / 2 * w
        sy = (1 - vy / safe * self.f) / 2 * h
        return np.stack([sx, sy], axis=-1), vz


def draw(img, cam, P, tris, rgb, unlit, sky=(150, 180, 215)):
    """Painter's algorithm with D3D12 culling: keep triangles clockwise in render-target space."""
    d = ImageDraw.Draw(img)
    px, vz = cam.project(P)
    tp, tz = px[tris], vz[tris]
    ok = (tz > 0.1).all(axis=1)
    a, b, c = tp[:, 0], tp[:, 1], tp[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    w, h = cam.size
    inside = (tp[:, :, 0].max(axis=1) > 0) & (tp[:, :, 0].min(axis=1) < w) & (tp[:, :, 1].max(axis=1) > 0) & \
        (tp[:, :, 1].min(axis=1) < h)
    keep = ok & (area > 0) & inside
    n = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    light = np.clip(n @ SUN, 0, 1)[:, None] * 0.75 + (0.30 + 0.12 * n[:, 1:2])
    col = np.where(unlit[:, None], rgb, rgb * light)
    dist = tz.mean(axis=1)
    fog = 1 - np.exp(-dist * 0.0012)
    col = col * (1 - fog[:, None]) + np.array(sky)[None, :] / 255.0 * fog[:, None]
    order = np.argsort(-dist[keep])
    idx = np.nonzero(keep)[0][order]
    for k in idx:
        fill = tuple(int(v) for v in np.clip(col[k] * 255, 0, 255))
        d.polygon([tuple(q) for q in tp[k]], fill=fill)
    return int(keep.sum())


def car_mesh(pack, place=None):
    """Car triangles (body, wheels at their offsets, lamps) in engine space; place = (pos, fwd)
    puts it on the road like ScreamerScene (model -Z turned to fwd)."""
    v = pack["vertices"]
    P = v["pos"].astype(np.float64).copy()
    idx = pack["indices"].reshape(-1, 3)
    for part in pack["parts"]:
        if part["kind"] == scpk.KIND_WHEEL:
            sel = np.unique(idx[part["start"] // 3:(part["start"] + part["count"]) // 3])
            P[sel] += np.array(part["offset"])
    if place is not None:
        pos, fwd = place
        fwd = fwd / np.linalg.norm(fwd)
        right = np.array([fwd[2], 0.0, -fwd[0]])
        up = np.cross(fwd, right)
        Q = P * np.array([-1, 1, -1])  # face = RotationY(pi)
        P = pos[None, :] + Q[:, :1] * right[None, :] + Q[:, 1:2] * up[None, :] + Q[:, 2:3] * fwd[None, :]
    return P, idx


def car_sheet(path, out):
    pack = scpk.read(path)
    tex = textures(pack)
    P, tris = car_mesh(pack)
    rgb, unlit = tri_colors(pack, tris, tex)
    views = [("front left (nose is -Z)", (4.0, 1.8, -5.0)), ("rear right", (-4.5, 1.6, 4.5)),
             ("left side (+X)", (7.0, 0.8, 0.0)), ("above (nose at the bottom)", (0.0, 9.0, -0.01))]
    sheet = Image.new("RGB", (1280, 800), (40, 40, 44))
    for k, (name, eye) in enumerate(views):
        img = Image.new("RGB", (640, 400), (150, 180, 215))
        ImageDraw.Draw(img).rectangle([0, 230, 640, 400], fill=(95, 110, 90))
        cam = Camera(eye, (0, 0.55, 0), fov=40)
        drawn = draw(img, cam, P, tris, rgb, unlit)
        ImageDraw.Draw(img).text((8, 6), "%s - %d front faces" % (name, drawn), fill=(0, 0, 0))
        sheet.paste(img, ((k % 2) * 640, (k // 2) * 400))
    sheet.save(out)
    print("wrote", out)


def track_sheet(path, out, car_path=None):
    pack = scpk.read(path)
    tex = textures(pack)
    P = pack["vertices"]["pos"].astype(np.float64)
    tris = pack["indices"].reshape(-1, 3)
    rgb, unlit = tri_colors(pack, tris, tex)
    sheet = Image.new("RGB", (1280, 800), (40, 40, 44))
    # 1. Map: top view of everything near the line, racing line, grid slots, direction.
    line = pack["paths"][0][:, :3]
    lo, hi = line.min(axis=0) - 60, line.max(axis=0) + 60
    scale = min(620 / (hi[0] - lo[0]), 780 / (hi[2] - lo[2]))
    img = Image.new("RGB", (640, 800), (70, 90, 60))
    d = ImageDraw.Draw(img)
    cen = P[tris].mean(axis=1)
    near = (cen[:, 0] > lo[0]) & (cen[:, 0] < hi[0]) & (cen[:, 2] > lo[2]) & (cen[:, 2] < hi[2])
    order = np.nonzero(near)[0][np.argsort(cen[near, 1])]

    def m(p):  # engine x right, z up the image (left-handed seen from above)
        return (10 + (p[..., 0] - lo[0]) * scale, 790 - (p[..., 2] - lo[2]) * scale)

    for k in order:
        x, y = m(P[tris[k]])
        d.polygon(list(zip(x, y)), fill=tuple(int(c) for c in np.clip(rgb[k] * 255, 0, 255)))
    x, y = m(line)
    d.line(list(zip(x, y)) + [(x[0], y[0])], fill=(255, 220, 0), width=1)
    for k, path in enumerate(pack["paths"]):
        x, y = m(path[:60, :3])
        d.line(list(zip(x, y)), fill=(255, 60, 200), width=1)
    for k, g in enumerate(pack["grid"]):
        gx, gy = m(np.array(g[:3]))
        d.ellipse([gx - 3, gy - 3, gx + 3, gy + 3], fill=(255, 255, 255))
        d.text((gx + 4, gy - 4), str(k + 1), fill=(255, 255, 255))
    a, b = m(line[0]), m(line[40])
    d.line([a, b], fill=(255, 0, 0), width=3)
    d.text((8, 6), "top view (x right, z up): line yellow, start red arrow, grid white", fill=(255, 255, 255))
    sheet.paste(img, (0, 0))
    # 2. Perspective from behind the grid, cars on their slots facing along their paths.
    p0, p1 = pack["paths"][0][0, :3], pack["paths"][0][12, :3]
    fwd = (p1 - p0) / np.linalg.norm(p1 - p0)
    allP, allT, allC, allU = [P], [tris], [rgb], [unlit]
    if car_path:
        car = scpk.read(car_path)
        ctex = textures(car)
        base = len(P)
        for path in pack["paths"]:
            f = path[4, :3] - path[0, :3]
            f[1] = 0
            CP, CT = car_mesh(car, (path[0, :3].astype(np.float64), f.astype(np.float64)))
            c_rgb, c_unlit = tri_colors(car, CT, ctex)
            allP.append(CP)
            allT.append(CT + base)
            allC.append(c_rgb)
            allU.append(c_unlit)
            base += len(CP)
    AP, AT = np.concatenate(allP), np.concatenate(allT)
    AC, AU = np.concatenate(allC), np.concatenate(allU)
    for row, (eye, at) in enumerate((
            (p0 - fwd * 70 + np.array([0, 9.0, 0]), p0 + fwd * 30),
            (p0 - fwd * 9 + np.array([3.5, 2.2, 0]), p0 + fwd * 4 + np.array([0, 0.6, 0])))):
        img = Image.new("RGB", (640, 400), (150, 180, 215))
        cam = Camera(eye, at)
        near = np.linalg.norm(AP[AT].mean(axis=1) - eye[None, :], axis=1) < 700
        drawn = draw(img, cam, AP, AT[near], AC[near], AU[near])
        ImageDraw.Draw(img).text((8, 6), "%s - %d front faces" % ("behind the grid" if row == 0 else "grid close-up",
                                                                  drawn), fill=(0, 0, 0))
        sheet.paste(img, (640, row * 400))
    sheet.save(out)
    print("wrote", out)


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "car":
        car_sheet(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 4 and sys.argv[1] == "track":
        track_sheet(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    else:
        print(__doc__)
        sys.exit(2)
