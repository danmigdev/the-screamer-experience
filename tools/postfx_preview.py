#!/usr/bin/env python3
"""CPU port of shaders/PostFx.hlsl (feat/postfx): the motion-blur reconstruction filter, the bloom
pyramid and the final composite, in numpy, to check the math and tune the look without a GPU.

Every function mirrors the shader function of the same name (float32 arithmetic, the same taps,
jitter, hashes and constants as src/PostFx.cpp). Inputs are what the GPU passes get: the display
colour (scene-linear; the engine writes it to the 8-bit back buffer as it is, so a screenshot's
values / 255 are that colour up to 1), the view distance per render pixel, the motion vectors
(UV, previous minus current position, like Scene.hlsl) and the camera-car mask.

Usage:
  python tools/postfx_preview.py tests OUTDIR            synthetic checks + images (radial field,
                                                         rotating wheel, edges, bloom energy)
  python tools/postfx_preview.py chase COLOR DEPTH OUTDIR [--kmh 200]
        a chase screenshot and its --view depth screenshot (same frame): camera motion from the
        depth, the camera car and the car ahead from the depth and the colour
  python tools/postfx_preview.py interior COLOR OUTDIR    cockpit view: the dashboard and pillars
        (dark, low saturation, below / beside the windscreen) as the camera car, the outside on a
        ground plane and facades
  python tools/postfx_preview.py bloom COLOR OUTDIR [--night 1]   bloom only (night shots)
Options: --motion-blur S --samples N --car-blur S --bloom S --vignette S --chromatic S --grain S
"""

import argparse
import json
import math
import os
import sys

import numpy as np
from PIL import Image

F = np.float32

# ---- Look constants (src/PostFx.cpp) ------------------------------------------------------------
BLOOM_GAIN = 0.6
THRESHOLD_DAY = 1.0
KNEE = 0.2
SCATTER = 0.65
VIGNETTE_GAIN = 0.4
CHROMA_PIXELS = 3.0
GRAIN_GAIN = 0.08
MAX_LEVELS = 6
NEAR_Z, FAR_Z = 0.1, 3000.0


class Settings:
    def __init__(self, **kw):
        self.motion_blur = 0.5
        self.samples = 10
        self.blur_radius = 1.2           # % of the display height
        self.bloom_night_threshold = 0.5
        self.bloom_night_gain = 2.5
        self.car_blur = 0.15
        self.bloom = 0.5
        self.vignette = 0.25
        self.chroma = 0.0
        self.grain = 0.0
        self.blur_on = True
        self.bloom_on = True
        for k, v in kw.items():
            setattr(self, k, v)


def smooth(e0, e1, x):
    t = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


def frame_constants(s, W, H, rw=None, rh=None, dt=1.0 / 60.0, night=0.0, speed=0.0, frame=0, has_mask=True):
    """PostFx::Resize + PostFx::Record: the PostCB values of a frame."""
    rw = rw or W
    rh = rh or H
    max_radius = min(max(round(0.01 * s.blur_radius * H), 4.0), 64.0)
    tile = int(max_radius)
    shutter = 0.5 * min(max(s.motion_blur, 0.0), 1.0)
    share = min(1.0, shutter * (1.0 / 60.0) / dt) if dt > 0 else shutter
    levels = []
    w, h = W, H
    while len(levels) < MAX_LEVELS and (len(levels) < 2 or h // 2 >= 8):
        w, h = max(1, w // 2), max(1, h // 2)
        levels.append((w, h))
    return dict(
        W=W, H=H, rw=rw, rh=rh, vel_scale=0.5 * share, max_radius=max_radius, tile=tile,
        tiles=((W + tile - 1) // tile, (H + tile - 1) // tile),
        car_scale=min(max(s.car_blur, 0.0), 1.0), has_mask=1.0 if has_mask else 0.0,
        samples=max(4, min(16, int(s.samples))) & ~1,
        blur=1.0 if (s.blur_on and s.motion_blur > 0) else 0.0,
        bloom=BLOOM_GAIN * min(max(s.bloom, 0.0), 1.0) if (s.bloom_on and s.bloom > 0) else 0.0,
        threshold=THRESHOLD_DAY + (s.bloom_night_threshold - THRESHOLD_DAY) * night, knee=KNEE, scatter=SCATTER,
        source_gain=1.0 + (max(s.bloom_night_gain, 0.0) - 1.0) * night,
        vignette=VIGNETTE_GAIN * min(max(s.vignette, 0.0), 1.0),
        chroma=min(max(s.chroma, 0.0), 1.0) * smooth(25.0, 70.0, speed) * CHROMA_PIXELS * H / 1080.0,
        grain=GRAIN_GAIN * min(max(s.grain, 0.0), 1.0), frame=frame, levels=levels)


# ---- Sampling (D3D12 clamp addressing; texel i covers [i, i + 1)) -------------------------------

def sample_bilinear(img, x, y):
    """img (h, w, c); x, y in texel units of img (centres at i + 0.5)."""
    h, w = img.shape[:2]
    u = x.astype(F) - F(0.5)
    v = y.astype(F) - F(0.5)
    x0 = np.floor(u)
    y0 = np.floor(v)
    fx = (u - x0)[..., None]
    fy = (v - y0)[..., None]
    x0 = x0.astype(np.int64)
    y0 = y0.astype(np.int64)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    x0 = np.clip(x0, 0, w - 1)
    y0 = np.clip(y0, 0, h - 1)
    a = img[y0, x0] * (1 - fx) + img[y0, x1] * fx
    b = img[y1, x0] * (1 - fx) + img[y1, x1] * fx
    return (a * (1 - fy) + b * fy).astype(F)


def sample_point(img, x, y):
    h, w = img.shape[:2]
    xi = np.clip(np.floor(x).astype(np.int64), 0, w - 1)
    yi = np.clip(np.floor(y).astype(np.int64), 0, h - 1)
    return img[yi, xi]


def linear_depth(d):
    return np.where(d > 0, NEAR_Z * FAR_Z / (NEAR_Z + d * (FAR_Z - NEAR_Z)), FAR_Z).astype(F)


# ---- Motion blur ----------------------------------------------------------------------------------

def blur_vector(motion_uv, mask, c):
    """BlurVector: half blur length in display pixels, the camera car's share, clamped."""
    scale = (c['vel_scale'] * (1.0 + (c['car_scale'] - 1.0) * mask)).astype(F)[..., None]
    v = motion_uv.astype(F) * np.array([c['W'], c['H']], F) * scale
    ln = np.sqrt((v * v).sum(-1, keepdims=True))
    return np.where(ln > c['max_radius'], v * (c['max_radius'] / np.maximum(ln, 1e-9)), v).astype(F)


def prepare(motion_uv, view_z, mask, c):
    """CSPrepare: packed (blur vector, distance, mask) per render pixel and the tile maxima."""
    m = mask if c['has_mask'] > 0.5 else np.zeros_like(mask)
    v = blur_vector(np.clip(motion_uv, -1, 1), m, c)
    packed = np.concatenate([v, view_z[..., None].astype(F), m[..., None].astype(F)], -1)
    # Tile of each render pixel: its display-space centre.
    rh, rw = view_z.shape
    tx = np.floor((np.arange(rw) + 0.5) * (c['W'] / rw) / c['tile']).astype(np.int64)
    ty = np.floor((np.arange(rh) + 0.5) * (c['H'] / rh) / c['tile']).astype(np.int64)
    ntx, nty = c['tiles']
    l2 = (v * v).sum(-1)
    tile_max = np.zeros((nty, ntx, 2), F)
    flat = (ty[:, None] * ntx + tx[None, :]).ravel()
    order = np.argsort(l2.ravel(), kind='stable')  # the largest written last wins
    bx = np.zeros(nty * ntx, np.int64) - 1
    bx[flat[order]] = order
    vv = v.reshape(-1, 2)
    ok = bx >= 0
    tile_max.reshape(-1, 2)[ok] = vv[bx[ok]]
    return packed, tile_max


def neighbor_max(tile_max):
    nty, ntx = tile_max.shape[:2]
    best = np.zeros_like(tile_max)
    best_l2 = np.full((nty, ntx), -1.0, F)
    pad = np.pad(tile_max, ((1, 1), (1, 1), (0, 0)), mode='edge')
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            v = pad[1 + dy:1 + dy + nty, 1 + dx:1 + dx + ntx]
            l2 = (v * v).sum(-1)
            take = l2 > best_l2
            best[take] = v[take]
            best_l2 = np.where(take, l2, best_l2)
    return best


def ign(px, py):
    """Interleaved gradient noise (float32 like the shader)."""
    d = np.floor(px).astype(F) * F(0.06711056) + np.floor(py).astype(F) * F(0.00583715)
    d = d - np.floor(d)
    e = F(52.9829189) * d
    return (e - np.floor(e)).astype(F)


def pcg_hash(px, py, frame):
    """pcg3d -> [0, 1) (x component), uint32 wrap-around like the shader."""
    with np.errstate(over='ignore'):
        x = (np.floor(px).astype(np.int64) + 65536).astype(np.uint32)
        y = (np.floor(py).astype(np.int64) + 65536).astype(np.uint32)
        z = np.full_like(x, np.uint32(frame & 0xFFFFFFFF))
        a, m = np.uint32(1013904223), np.uint32(1664525)
        x = x * m + a
        y = y * m + a
        z = z * m + a
        x = x + y * z
        y = y + z * x
        z = z + x * y
        x ^= x >> np.uint32(16)
        y ^= y >> np.uint32(16)
        z ^= z >> np.uint32(16)
        x = x + y * z
        y = y + z * x
        z = z + x * y
    return ((x & np.uint32(0xFFFFFF)).astype(F) / F(16777216.0))


def depth_compare(zx, zy, mx, my):
    ext = np.maximum(F(0.1), F(0.04) * np.minimum(zx, zy))
    f = np.clip(1.0 + (zx - zy) / ext, 0, 1)
    b = np.clip(1.0 + (zy - zx) / ext, 0, 1)
    m = my - mx
    return np.clip(f + m, 0, 1), np.clip(b - m, 0, 1)


def cone(dist, ln):
    return np.clip(1.0 - dist / ln, 0, 1)


def cylinder(dist, ln):
    t = np.clip((dist - 0.95 * ln) / (0.1 * ln), 0, 1)
    return 1.0 - t * t * (3.0 - 2.0 * t)


def color_fetch(color, x, y, ca):
    if ca is None:
        return sample_bilinear(color, x, y)
    r = sample_bilinear(color, x + ca[..., 0], y + ca[..., 1])[..., 0]
    g = sample_bilinear(color, x, y)[..., 1]
    b = sample_bilinear(color, x - ca[..., 0], y - ca[..., 1])[..., 2]
    return np.stack([r, g, b], -1)


def motion_blur(color, packed, nmax, c, ca=None, stats=None):
    """MotionBlur for every display pixel; returns the blurred colour."""
    H, W = color.shape[:2]
    py0, px0 = np.mgrid[0:H, 0:W].astype(F)
    px0 += F(0.5)
    py0 += F(0.5)
    sx, sy = c['rw'] / W, c['rh'] / H  # display -> render texels (point sampling of the packed)
    cX = color_fetch(color, px0, py0, ca)
    tiles = nmax[(np.floor(py0) // c['tile']).astype(np.int64), (np.floor(px0) // c['tile']).astype(np.int64)]
    lenN = np.sqrt((tiles * tiles).sum(-1))
    pX = sample_point(packed, px0 * sx, py0 * sy)
    own = np.sqrt((pX[..., :2] ** 2).sum(-1))
    lenX = np.maximum(own, 0.5)
    weight = 1.0 / lenX
    acc = cX * weight[..., None]
    j = ign(px0, py0) - F(0.5)
    # One pair per 3 px of the neighbour max, up to the setting (as the shader).
    pairs_px = np.clip(np.ceil(lenN / 3.0), 1, max(c['samples'] // 2, 1))
    for k in range(max(c['samples'] // 2, 1)):
        active = k < pairs_px
        use_own = (k & 1) == 1
        dvec = np.where(((own > 0.5) & use_own)[..., None], pX[..., :2], tiles)
        t = (k + j + 1.0) / (pairs_px + 1.0)
        for s in (-1.0, 1.0):
            qx = np.floor(px0 + s * t * dvec[..., 0]) + F(0.5)  # pixel centres, as the shader
            qy = np.floor(py0 + s * t * dvec[..., 1]) + F(0.5)
            dist = np.sqrt((qx - px0) ** 2 + (qy - py0) ** 2)
            pY = sample_point(packed, qx * sx, qy * sy)
            lenY = np.maximum(np.sqrt((pY[..., :2] ** 2).sum(-1)), 0.5)
            f, b = depth_compare(pX[..., 2], pY[..., 2], pX[..., 3], pY[..., 3])
            a = f * cone(dist, lenY) + b * cone(dist, lenX) + cylinder(dist, lenY) * cylinder(dist, lenX) * 2.0
            a = np.where(active, a, 0.0)
            weight = weight + a
            acc = acc + a[..., None] * color_fetch(color, qx, qy, ca)
    out = acc / weight[..., None]
    moving = lenN >= 0.5
    if stats is not None:
        stats['blurred_share'] = float(moving.mean())
    return np.where(moving[..., None], out, cX).astype(F)


# ---- Bloom ---------------------------------------------------------------------------------------

def bright_part(col, c):
    lum = (col * np.array([0.2126, 0.7152, 0.0722], F)).sum(-1, keepdims=True)
    b = np.maximum(lum, 0.5 * col.max(-1, keepdims=True))
    soft = np.clip(b - c['threshold'] + c['knee'], 0, 2 * c['knee'])
    soft = soft * soft / (4 * c['knee'] + 1e-5)
    return (col * (np.maximum(soft, b - c['threshold']) / np.maximum(b, 1e-5))).astype(F)


def bloom_tap(src, u, v):
    h, w = src.shape[:2]
    return np.clip(sample_bilinear(src, u * w, v * h), 0, 64)


def bloom_down(src, dw, dh, prefilter, c):
    v, u = np.mgrid[0:dh, 0:dw].astype(F)
    u = (u + 0.5) / dw
    v = (v + 0.5) / dh
    ox, oy = 1.0 / src.shape[1], 1.0 / src.shape[0]
    acc = None
    for (a, b), wgt in zip(((0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)), (4, 1, 1, 1, 1)):
        t = bloom_tap(src, u + a * ox, v + b * oy)
        if prefilter:
            t = bright_part(t, c) * c['source_gain']
        acc = wgt * t if acc is None else acc + wgt * t
    return (acc / 8.0).astype(F)


def bloom_up(src, level, c):
    dh, dw = level.shape[:2]
    v, u = np.mgrid[0:dh, 0:dw].astype(F)
    u = (u + 0.5) / dw
    v = (v + 0.5) / dh
    hx, hy = 0.5 / src.shape[1], 0.5 / src.shape[0]
    up = (bloom_tap(src, u - 2 * hx, v) + bloom_tap(src, u + 2 * hx, v) + bloom_tap(src, u, v - 2 * hy) +
          bloom_tap(src, u, v + 2 * hy))
    up = up + 2.0 * (bloom_tap(src, u - hx, v - hy) + bloom_tap(src, u + hx, v - hy) + bloom_tap(src, u - hx, v + hy) +
                     bloom_tap(src, u + hx, v + hy))
    up = up / 12.0
    return (level + (up - level) * c['scatter']).astype(F)


def bloom_pyramid(color, c):
    downs = []
    src = color
    for k, (w, h) in enumerate(c['levels']):
        src = bloom_down(src, w, h, k == 0, c)
        downs.append(src)
    up = downs[-1]
    for k in range(len(downs) - 2, -1, -1):
        up = bloom_up(up, downs[k], c)
    return up, downs


def bloom_sample(up0, H, W):
    v, u = np.mgrid[0:H, 0:W].astype(F)
    u = (u + 0.5) / W
    v = (v + 0.5) / H
    hx, hy = 0.5 / up0.shape[1], 0.5 / up0.shape[0]
    hh, ww = up0.shape[:2]
    s = lambda a, b: sample_bilinear(up0, (u + a) * ww, (v + b) * hh)
    return 0.25 * (s(-hx, -hy) + s(hx, -hy) + s(-hx, hy) + s(hx, hy))


# ---- Final composite -------------------------------------------------------------------------------

def final(color, motion_uv, view_z, mask, c, stats=None, dither=True):
    """PSFinal over the whole frame. Returns (output 0..1, dict of intermediate layers)."""
    H, W = color.shape[:2]
    v, u = np.mgrid[0:H, 0:W].astype(F)
    px, py = u + 0.5, v + 0.5
    uv_x, uv_y = px / W, py / H
    aspect = W / H
    qx = (uv_x - 0.5) * 2 * aspect
    qy = (uv_y - 0.5) * 2
    r2 = (qx * qx + qy * qy) / (aspect * aspect + 1)
    ca = None
    if c['chroma'] > 0:
        k = c['chroma'] * r2 / math.sqrt(aspect * aspect + 1)
        ca = np.stack([qx * k, qy * k], -1).astype(F)
    layers = {}
    out = color_fetch(color, px, py, ca)
    if c['blur'] > 0.5:
        packed, tile_max = prepare(motion_uv, view_z, mask, c)
        nmax = neighbor_max(tile_max)
        out = motion_blur(color, packed, nmax, c, ca, stats)
        layers['packed'], layers['nmax'] = packed, nmax
    if c['bloom'] > 0:
        up0, downs = bloom_pyramid(color, c)
        bl = bloom_sample(up0, H, W)
        layers['bloom'] = bl
        layers['bright'] = bright_part(out, c)
        out = out + c['bloom'] * (bl - layers['bright'])
    out = out * (1.0 - c['vignette'] * r2 * r2)[..., None]
    if c['grain'] > 0:
        out = out * (1.0 + c['grain'] * (2.0 * pcg_hash(px, py, c['frame']) - 1.0))[..., None]
    o = np.clip(out, 0, 1)
    if dither:
        o = o + ((pcg_hash(px, py, c['frame'] + 7) + pcg_hash(px + 4099.0, py + 4099.0, c['frame']) - 1.0) / 255.0)[..., None]
    return np.clip(o, 0, 1).astype(F), layers


# ---- Scenes ----------------------------------------------------------------------------------------

def camera_motion(view_z, W, H, fov_y_deg, forward, yaw=0.0, lateral=0.0):
    """Motion vectors (prev UV - cur UV) of static world points for a camera that moved `forward`
    metres along its view axis, `lateral` metres to the right and turned by `yaw` radians (to the
    right) since the previous frame. view_z: view-space depth per pixel."""
    v, u = np.mgrid[0:H, 0:W].astype(np.float64)
    nx = (u + 0.5) / W * 2 - 1
    ny = 1 - (v + 0.5) / H * 2
    ty = math.tan(math.radians(fov_y_deg) / 2)
    tx = ty * W / H
    z = view_z.astype(np.float64)
    P = np.stack([nx * tx * z, ny * ty * z, z], -1)
    # Previous camera: position (-lateral, 0, -forward) in today's view space, turned by -yaw.
    C = np.array([-lateral, 0.0, -forward])
    cy, sy = math.cos(-yaw), math.sin(-yaw)
    R = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])  # previous camera axes (columns) in today's
    Q = (P - C) @ R  # coordinates in the previous camera
    qz = np.maximum(Q[..., 2], 1e-3)
    pnx = Q[..., 0] / (qz * tx)
    pny = Q[..., 1] / (qz * ty)
    return np.stack([0.5 * (pnx - nx), -0.5 * (pny - ny)], -1).astype(F)


def synthetic_road(W=960, H=540, kmh=220.0):
    """Driving forward: a checker road plane, striped walls at both sides, a sky gradient and a
    flat-shaded camera car in front (moves with the camera: no motion, masked)."""
    fov = 62.0
    v, u = np.mgrid[0:H, 0:W].astype(np.float64)
    nx = (u + 0.5) / W * 2 - 1
    ny = 1 - (v + 0.5) / H * 2
    ty = math.tan(math.radians(fov) / 2)
    tx = ty * W / H
    dx, dy = nx * tx, ny * ty  # ray direction (dx, dy, 1)
    cam_h, wall = 1.6, 7.0
    z = np.full((H, W), FAR_Z)
    col = np.zeros((H, W, 3))
    sky = np.stack([0.35 + 0.3 * (1 - ny), 0.55 + 0.25 * (1 - ny), 0.95 + 0 * ny], -1) * 0.9
    col[:] = np.clip(sky, 0, 1)
    with np.errstate(divide='ignore', invalid='ignore'):
        tg = np.where(dy < -1e-4, cam_h / -dy, np.inf)  # ground plane at y = -cam_h
        tw = np.where(np.abs(dx) > 1e-4, wall / np.abs(dx), np.inf)
    ground = (tg < tw) & np.isfinite(tg)
    walls = (tw <= tg) & np.isfinite(tw) & (dy * np.where(np.isfinite(tw), tw, 0.0) < 4.0)
    gz = np.where(ground, tg, 0.0)
    gx = dx * gz
    check = ((np.floor(gz / 4.0) + np.floor(gx / 2.0)) % 2 == 0)
    road = np.abs(gx) < 5.0
    line = (np.abs(np.abs(gx) - 1.8) < 0.08) & (np.floor(gz / 3.0) % 2 == 0)
    gcol = np.where(road[..., None], np.where(check[..., None], 0.38, 0.30) * np.ones(3), np.array([0.25, 0.45, 0.2]))
    gcol = np.where(line[..., None], np.array([0.95, 0.95, 0.9]), gcol)
    col = np.where(ground[..., None], gcol, col)
    z = np.where(ground, tg, z)
    wz = np.where(walls, tw, 0.0)
    wy = dy * wz
    stripe = (np.floor(wz / 2.5) % 2 == 0)
    window = (np.floor(wy / 0.8) % 3 == 1) & (np.floor(wz / 1.25) % 2 == 0)
    wcol = np.where(stripe[..., None], np.array([0.75, 0.6, 0.45]), np.array([0.55, 0.42, 0.35]))
    wcol = np.where(window[..., None], np.array([0.2, 0.3, 0.45]), wcol)
    col = np.where(walls[..., None], wcol, col)
    z = np.where(walls, tw, z)
    # Camera car: a rounded box 6 m ahead, magenta-red body, dark glass, two tail lights.
    car = (np.abs(nx) < 0.22) & (ny > -0.75) & (ny < -0.30) & ~((np.abs(nx) > 0.17) & (ny > -0.38))
    glass = car & (ny > -0.42) & (np.abs(nx) < 0.15)
    lights = car & (ny > -0.58) & (ny < -0.52) & (np.abs(np.abs(nx) - 0.15) < 0.035)
    ccol = np.where(glass[..., None], np.array([0.1, 0.12, 0.16]), np.array([0.85, 0.05, 0.35]))
    ccol = np.where(lights[..., None], np.array([1.0, 0.15, 0.1]), ccol)
    col = np.where(car[..., None], ccol, col)
    z = np.where(car, 6.0, z)
    mask = car.astype(np.float64)
    d = kmh / 3.6 / 60.0
    motion = camera_motion(z, W, H, fov, d, yaw=0.004)
    motion[car] = 0.0  # moves with the camera
    return col.astype(F), z.astype(F), motion, mask.astype(F)


def wheel_scene(W=480, H=270):
    """A spoked wheel 1.2 m away rotating fast and crossing the screen to the left over a striped
    background 20 m away that does not move (object blur)."""
    v, u = np.mgrid[0:H, 0:W].astype(np.float64)
    x, y = u + 0.5, v + 0.5
    col = np.where(((np.floor(x / 12) + np.floor(y / 12)) % 2 == 0)[..., None], np.array([0.7, 0.75, 0.8]),
                   np.array([0.45, 0.5, 0.6]))
    z = np.full((H, W), 20.0)
    motion = np.zeros((H, W, 2))
    cx, cy, R = W * 0.5, H * 0.5, H * 0.32
    rx, ry = x - cx, y - cy
    r = np.hypot(rx, ry)
    ang = np.arctan2(ry, rx)
    wheel = r < R
    tyre = wheel & (r > 0.78 * R)
    spokes = wheel & ~tyre & ((np.abs(((ang * 5 / (2 * np.pi)) % 1.0) - 0.5) < 0.12) | (r < 0.18 * R))
    rim = wheel & ~tyre & ~spokes
    wc = np.where(tyre[..., None], np.array([0.08, 0.08, 0.08]),
                  np.where(spokes[..., None], np.array([0.85, 0.85, 0.9]), np.array([0.25, 0.25, 0.28])))
    col = np.where(wheel[..., None], wc, col)
    z = np.where(wheel, 1.2, z)
    omega = 0.12  # rad per frame (rim point at R: 0.12 R px per frame)
    trans = np.array([-14.0, 0.0])  # px per frame
    # Previous position of a wheel point: rotated back by omega, moved back by -trans.
    prx = np.cos(-omega) * rx - np.sin(-omega) * ry
    pry = np.sin(-omega) * rx + np.cos(-omega) * ry
    mvx = (prx - rx - trans[0]) / W
    mvy = (pry - ry - trans[1]) / H
    motion = np.where(wheel[..., None], np.stack([mvx, mvy], -1), motion)
    return col.astype(F), z.astype(F), motion.astype(F), np.zeros((H, W), F), wheel


def edge_scene(W=480, H=200):
    """Left half: a static near bar (2 m) over a far background (30 m) moving 40 px / frame to the
    left. Right half: a near bar moving 40 px / frame over a static far background."""
    v, u = np.mgrid[0:H, 0:W].astype(np.float64)
    x, y = u + 0.5, v + 0.5
    bg = np.where(((np.floor(x / 6) % 2) == 0)[..., None], np.array([0.2, 0.6, 0.9]), np.array([0.9, 0.85, 0.2]))
    col = bg.copy()
    z = np.full((H, W), 30.0)
    motion = np.zeros((H, W, 2))
    left = x < W / 2
    bar_l = left & (np.abs(x - W * 0.25) < 22) & (np.abs(y - H / 2) < 60)
    bar_r = ~left & (np.abs(x - W * 0.75) < 22) & (np.abs(y - H / 2) < 60)
    motion[left & ~bar_l] = [40.0 / W, 0.0]   # moving background (left half)
    motion[bar_r] = [40.0 / W, 0.0]           # moving bar (right half)
    col[bar_l | bar_r] = [0.9, 0.1, 0.5]
    z[bar_l | bar_r] = 2.0
    return col.astype(F), z.astype(F), motion.astype(F), np.zeros((H, W), F), bar_l, bar_r


# ---- Screenshots -------------------------------------------------------------------------------------

def load_rgb(path):
    return (np.asarray(Image.open(path).convert('RGB')).astype(F) / 255.0)


def save(path, img):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    Image.fromarray(np.clip(img * 255.0 + 0.5, 0, 255).astype(np.uint8)).save(path)


def decode_depth_view(path):
    """--view depth screenshot (Blit.hlsl: log scale between near and far) -> view distance."""
    d = np.asarray(Image.open(path).convert('L')).astype(np.float64) / 255.0
    return (NEAR_Z * (FAR_Z / NEAR_Z) ** d).astype(F)


def fill_holes(mask, iters=3):
    m = mask.copy()
    for _ in range(iters):  # close: dilate then erode (4-neighbourhood)
        d = m.copy()
        d[1:] |= m[:-1]; d[:-1] |= m[1:]; d[:, 1:] |= m[:, :-1]; d[:, :-1] |= m[:, 1:]
        m = d
    for _ in range(iters):
        e = m.copy()
        e[1:] &= m[:-1]; e[:-1] &= m[1:]; e[:, 1:] &= m[:, :-1]; e[:, :-1] &= m[:, 1:]
        m = e
    return m


def chase_inputs(color_path, depth_path, kmh):
    col = load_rgb(color_path)
    z = decode_depth_view(depth_path)
    H, W = z.shape
    # The road plane's distance per row: the median of the outer columns (no cars there).
    road = np.median(np.concatenate([z[:, :W // 8], z[:, -W // 8:]], 1), 1)
    v, u = np.mgrid[0:H, 0:W]
    # Camera car: lower middle, nearer than the road of its row (or red and not farther).
    red = (col[..., 0] > 0.35) & (col[..., 0] > 1.6 * col[..., 1]) & (col[..., 0] > 1.6 * col[..., 2])
    box = (u > W * 0.36) & (u < W * 0.64) & (v > H * 0.5) & (v < H * 0.78)
    near = z < 0.93 * road[:, None]
    own = fill_holes(box & (near | (red & (z <= road[:, None] * 1.01))), 4)
    # Cars ahead: nearer than the road of their row and closer than 60 m, not the camera car.
    ahead = fill_holes((z < 0.8 * road[:, None]) & (z < 60.0) & (v < H * 0.6) & ~own & (v > H * 0.3) &
                       (u > W * 0.42) & (u < W * 0.68), 2)
    d = kmh / 3.6 / 60.0
    motion = camera_motion(z, W, H, 62.0, d, yaw=0.002)
    # The camera car moves with the camera, sliding a little across the racing line (the chase
    # camera follows the line, not the car): 5 cm per frame and a slight turn.
    car_mv = camera_motion(z, W, H, 62.0, 0.0, yaw=0.0015, lateral=0.05)
    motion[own] = car_mv[own]
    # A car ahead at 90 % of the speed: it closes in by 10 % of the camera's travel.
    rel = camera_motion(z, W, H, 62.0, 0.1 * d)
    motion[ahead] = rel[ahead]
    return col, z, motion, own.astype(F), ahead


# Glass openings of work/agent_cockpit/gpu/interior_2.png (MAP1 car 0 cockpit, 1600x900), normalised
# polygons (the rest of the frame is the cabin); the cars seen through it, and the mirror.
INTERIOR_OUTSIDE = (
    ((0.395, 0.27), (0.94, 0.27), (0.94, 0.52), (0.33, 0.56), (0.36, 0.42)),            # windscreen
    ((0.13, 0.0), (0.355, 0.0), (0.40, 0.27), (0.36, 0.42), (0.33, 0.56), (0.235, 0.56),
     (0.15, 0.30), (0.10, 0.2)),                                                        # front-left glass
    ((0.0, 0.27), (0.06, 0.18), (0.17, 0.56), (0.0, 0.58)),                              # side window
)
INTERIOR_CARS = ((0.40, 0.42, 0.53, 0.53), (0.61, 0.39, 0.79, 0.49))
INTERIOR_MIRROR = (0.745, 0.335, 0.935, 0.43)


def interior_inputs(color_path, kmh, hud_boxes=()):
    """Cockpit view without a depth image: the cabin is everything but the glass openings (polygons
    above); the outside lies on a ground plane 1.1 m below the eye with facades 14 m to the sides;
    the cars ahead drive at 90 % of the speed."""
    from PIL import ImageDraw
    col = load_rgb(color_path)
    H, W = col.shape[:2]
    v, u = np.mgrid[0:H, 0:W].astype(np.float64)
    nx = (u + 0.5) / W * 2 - 1
    ny = 1 - (v + 0.5) / H * 2
    fov = 58.0
    ty = math.tan(math.radians(fov) / 2)
    tx = ty * W / H
    dx, dy = nx * tx, ny * ty
    with np.errstate(divide='ignore', invalid='ignore'):
        tg = np.where(dy < -1e-3, 1.1 / -dy, np.inf)
        tw = np.where(np.abs(dx) > 1e-3, 14.0 / np.abs(dx), np.inf)
    z = np.minimum(np.minimum(tg, tw), 400.0)
    img = Image.new('L', (W, H), 0)
    draw = ImageDraw.Draw(img)
    for poly in INTERIOR_OUTSIDE:
        draw.polygon([(x * W, y * H) for x, y in poly], fill=255)
    m = INTERIOR_MIRROR
    draw.rectangle([m[0] * W, m[1] * H, m[2] * W, m[3] * H], fill=0)
    outside = np.asarray(img) > 127
    cabin = ~outside
    cars = np.zeros((H, W), bool)
    for (x0, y0, x1, y1) in INTERIOR_CARS:
        cars[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)] = True
    cars &= outside
    z = np.where(cabin, 0.9, z)
    z = np.where(cars, np.minimum(z, 25.0), z).astype(F)
    d = kmh / 3.6 / 60.0
    motion = camera_motion(z, W, H, fov, d, yaw=0.003)
    head = camera_motion(z, W, H, fov, 0.0, lateral=0.004)  # head sway with the g-forces
    motion[cabin] = head[cabin]
    ahead = camera_motion(z, W, H, fov, 0.1 * d, yaw=0.003)
    motion[cars] = ahead[cars]
    hud = np.zeros((H, W), bool)
    for (x0, y0, x1, y1) in hud_boxes:
        hud[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)] = True
    return col, z, motion, cabin.astype(F), hud


# ---- Checks and images -------------------------------------------------------------------------------

def vis_motion(motion_uv, W, H, scale):
    v = motion_uv * np.array([W, H], F)
    rg = np.clip(0.5 + v / (2 * scale), 0, 1)
    return np.concatenate([rg, np.full(rg.shape[:2] + (1,), 0.5, F)], -1)


def stack_h(*imgs):
    h = max(i.shape[0] for i in imgs)
    return np.concatenate([np.pad(i, ((0, h - i.shape[0]), (0, 0), (0, 0))) for i in imgs], 1)


def stack_v(*imgs):
    w = max(i.shape[1] for i in imgs)
    return np.concatenate([np.pad(i, ((0, 0), (0, w - i.shape[1]), (0, 0))) for i in imgs], 0)


def run_tests(out):
    report = {}
    os.makedirs(out, exist_ok=True)
    s = Settings()

    # 1. Driving forward (radial field) with the camera car.
    col, z, motion, mask = synthetic_road()
    H, W = z.shape
    blur_only = Settings(bloom=0, vignette=0)
    c = frame_constants(blur_only, W, H)
    stats = {}
    res, layers = final(col, motion, z, mask, c, stats, dither=False)
    res_nomask, _ = final(col, motion, z, mask, frame_constants(blur_only, W, H, has_mask=False), dither=False)
    inner = mask > 0.5
    er = inner.copy()
    for _ in range(2):
        e = er.copy(); e[1:] &= er[:-1]; e[:-1] &= er[1:]; e[:, 1:] &= er[:, :-1]; e[:, :-1] &= er[:, 1:]; er = e
    car_change = float(np.abs(res - col)[er].max())
    # Car colour (magenta body: r high, b high, g low) leaking outside the car beyond 2 px.
    di = inner.copy()
    for _ in range(3):
        d = di.copy(); d[1:] |= di[:-1]; d[:-1] |= di[1:]; d[:, 1:] |= di[:, :-1]; d[:, :-1] |= di[:, 1:]; di = d
    magenta = lambda img: np.clip(np.minimum(img[..., 0], img[..., 2]) - img[..., 1] - 0.15, 0, 1)
    leak = float(np.maximum(magenta(res) - magenta(col), 0)[~di].max())
    # Blur grows towards the edges: high-frequency energy kept per ring of radius.
    rr = np.hypot((np.mgrid[0:H, 0:W][1] + 0.5 - W / 2) / (H / 2), (np.mgrid[0:H, 0:W][0] + 0.5 - H / 2) / (H / 2))
    def grad(img):  # gradient magnitude of the luminance (central differences)
        l = img.mean(-1)
        g = np.zeros_like(l)
        g[1:-1, 1:-1] = np.hypot(l[1:-1, 2:] - l[1:-1, :-2], l[2:, 1:-1] - l[:-2, 1:-1])
        return g
    ring = {}
    g0, g1 = grad(col), grad(res)
    for lo, hi in ((0.0, 0.4), (0.4, 0.8), (0.8, 1.2), (1.2, 2.5)):
        sel = (rr >= lo) & (rr < hi) & ~di
        ring[f'{lo}-{hi}'] = round(float(g1[sel].sum() / max(g0[sel].sum(), 1e-6)), 3)
    report['radial'] = dict(size=[W, H], kmh=220, max_radius_px=c['max_radius'], tile=c['tile'],
                            blurred_share=round(stats['blurred_share'], 3),
                            car_interior_max_change=round(car_change, 5),
                            car_colour_leak_outside_2px=round(leak, 5),
                            gradient_kept_by_radius=ring,
                            car_interior_max_change_without_mask=round(float(np.abs(res_nomask - col)[er].max()), 4))
    vm = vis_motion(motion, W, H, c['max_radius'] / c['vel_scale'] / 2)
    save(os.path.join(out, 'radial_before_after.png'), stack_v(stack_h(col, res), stack_h(vm, np.repeat(mask[..., None], 3, -1))))
    save(os.path.join(out, 'radial_after_nomask.png'), res_nomask)

    # 2. Rotating wheel crossing the screen (object blur).
    col, z, motion, mask, wheel = wheel_scene()
    H, W = z.shape
    c = frame_constants(Settings(motion_blur=1.0, bloom=0, vignette=0), W, H)
    res, _ = final(col, motion, z, mask, c, dither=False)
    di = wheel.copy()
    for _ in range(int(c['max_radius']) + 2):
        d = di.copy(); d[1:] |= di[:-1]; d[:-1] |= di[1:]; d[:, 1:] |= di[:, :-1]; d[:, :-1] |= di[:, 1:]; di = d
    bg_change = float(np.abs(res - col)[~di].max())
    spoke_contrast = lambda img: float(img[wheel].mean(-1).std())
    report['wheel'] = dict(size=[W, H], shutter=0.5, omega_rad_per_frame=0.12, translate_px=-14,
                           background_change_far_from_wheel=round(bg_change, 5),
                           spoke_contrast_before=round(spoke_contrast(col), 4),
                           spoke_contrast_after=round(spoke_contrast(res), 4))
    save(os.path.join(out, 'wheel_before_after.png'), stack_h(col, res))

    # 3. Foreground over background, both ways.
    col, z, motion, mask, bar_l, bar_r = edge_scene()
    H, W = z.shape
    c = frame_constants(Settings(motion_blur=1.0, bloom=0, vignette=0), W, H)
    res, _ = final(col, motion, z, mask, c, dither=False)
    er = bar_l.copy()
    e = er.copy(); e[:, 1:] &= er[:, :-1]; e[:, :-1] &= er[:, 1:]; er = e
    static_bar_change = float(np.abs(res - col)[er].max())
    # Moving bar: magenta coverage along its centre row, width of the smear.
    row = H // 2  # magenta coverage: r - g is 0.8 on the bar, at most 0.05 on the background
    cov = np.clip((res[row, :, 0] - res[row, :, 1] - 0.05) / 0.75, 0, 1)
    cov0 = np.clip((col[row, :, 0] - col[row, :, 1] - 0.05) / 0.75, 0, 1)
    rhalf = slice(W // 2, W)
    report['edges'] = dict(size=[W, H], half_blur_px=float(min(40 * c['vel_scale'], c['max_radius'])),
                           static_bar_interior_max_change=round(static_bar_change, 5),
                           moving_bar_coverage_sum_before=round(float(cov0[rhalf].sum()), 2),
                           moving_bar_coverage_sum_after=round(float(cov[rhalf].sum()), 2),
                           moving_bar_smear_width_px=int(((cov[rhalf] > 0.02) & (cov[rhalf] < 0.98)).sum()))
    save(os.path.join(out, 'edges_before_after.png'), stack_v(col, res))

    # 4. Bloom energy: HDR points and a sun disc on black; and an LDR night case.
    H, W = 270, 480
    img = np.zeros((H, W, 3), F)
    v, u = np.mgrid[0:H, 0:W]
    img[(u - 120) ** 2 + (v - 90) ** 2 < 12 ** 2] = [4.0, 3.6, 3.0]  # sun disc
    for (x, y) in ((300, 60), (330, 200), (420, 140)):
        img[y - 1:y + 2, x - 1:x + 2] = [8.0, 6.0, 4.0]
    img[200:260, 20:200] = [0.5, 0.5, 0.5]  # a grey wall under the threshold
    c = frame_constants(Settings(motion_blur=0, vignette=0), W, H, night=0.0)
    res, layers = final(img, np.zeros((H, W, 2), F), np.full((H, W), 10.0, F), np.zeros((H, W), F), c, dither=False)
    pre = img + c['bloom'] * (layers['bloom'] - layers['bright'])  # before the display clamp
    report['bloom_energy'] = dict(threshold=c['threshold'], strength=c['bloom'],
                                  energy_in=round(float(img.sum()), 2), energy_out=round(float(pre.sum()), 2),
                                  ratio=round(float(pre.sum() / img.sum()), 5),
                                  bright_in=round(float(layers['bright'].sum()), 2),
                                  bloom_out=round(float(layers['bloom'].sum()), 2),
                                  wall_unchanged=bool(np.abs(pre - img)[205:255, 30:190].max() < 1e-4))
    save(os.path.join(out, 'bloom_hdr_before_after.png'), stack_h(np.clip(img, 0, 1), res, np.clip(layers['bloom'] * 4, 0, 1)))
    with open(os.path.join(out, 'tests.json'), 'w') as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))
    return report


def sheet(path, before, after, labels=None, crop=None):
    if crop:
        x0, y0, x1, y1 = crop
        before, after = before[y0:y1, x0:x1], after[y0:y1, x0:x1]
    save(path, stack_h(before, after))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('mode', choices=['tests', 'chase', 'interior', 'bloom'])
    ap.add_argument('args', nargs='+')
    ap.add_argument('--kmh', type=float, default=200.0)
    ap.add_argument('--night', type=float, default=0.0)
    ap.add_argument('--motion-blur', type=float, default=0.5)
    ap.add_argument('--motion-blur-radius', type=float, default=1.2)
    ap.add_argument('--bloom-night-threshold', type=float, default=0.5)
    ap.add_argument('--bloom-night-gain', type=float, default=2.5)
    ap.add_argument('--samples', type=int, default=10)
    ap.add_argument('--car-blur', type=float, default=0.15)
    ap.add_argument('--bloom', type=float, default=0.5)
    ap.add_argument('--vignette', type=float, default=0.25)
    ap.add_argument('--chromatic', type=float, default=0.0)
    ap.add_argument('--grain', type=float, default=0.0)
    ap.add_argument('--tag', default='')
    a = ap.parse_args()
    s = Settings(motion_blur=a.motion_blur, blur_radius=a.motion_blur_radius, bloom_night_threshold=a.bloom_night_threshold,
                 bloom_night_gain=a.bloom_night_gain, samples=a.samples, car_blur=a.car_blur, bloom=a.bloom, vignette=a.vignette,
                 chroma=a.chromatic, grain=a.grain)
    if a.mode == 'tests':
        run_tests(a.args[0])
        return
    if a.mode == 'chase':
        color_path, depth_path, out = a.args
        col, z, motion, mask, ahead = chase_inputs(color_path, depth_path, a.kmh)
        H, W = z.shape
        c = frame_constants(s, W, H, night=a.night, speed=a.kmh / 3.6)
        stats = {}
        res, layers = final(col, motion, z, mask, c, stats)
        res_nomask, _ = final(col, motion, z, mask, frame_constants(s, W, H, night=a.night, speed=a.kmh / 3.6,
                                                                   has_mask=False))
        tag = a.tag or 'chase'
        save(os.path.join(out, f'{tag}_before.png'), col)
        save(os.path.join(out, f'{tag}_after.png'), res)
        save(os.path.join(out, f'{tag}_after_nomask.png'), res_nomask)
        dbg = col * 0.5 + 0.5 * np.stack([mask, ahead.astype(F), np.zeros_like(mask)], -1)
        save(os.path.join(out, f'{tag}_masks.png'), dbg)
        save(os.path.join(out, f'{tag}_motion.png'), vis_motion(motion, W, H, 60.0))
        x0, y0 = int(W * 0.3), int(H * 0.45)
        sheet(os.path.join(out, f'{tag}_crop_car.png'), col, res, crop=(x0, y0, x0 + W // 3, y0 + H // 3))
        sheet(os.path.join(out, f'{tag}_crop_edge.png'), col, res, crop=(0, int(H * 0.55), W // 3, int(H * 0.55) + H // 3))
        own = mask > 0.5
        print(json.dumps(dict(size=[W, H], kmh=a.kmh, blurred_share=round(stats.get('blurred_share', 0), 3),
                              car_px=int(own.sum()), car_mean_change=round(float(np.abs(res - col)[own].mean()), 4),
                              car_mean_change_without_mask=round(float(np.abs(res_nomask - col)[own].mean()), 4),
                              rest_mean_change=round(float(np.abs(res - col)[~own].mean()), 4)), indent=2))
        return
    if a.mode == 'interior':
        color_path, out = a.args
        col, z, motion, mask, hud = interior_inputs(color_path, a.kmh,
                                                    hud_boxes=((0.0, 0.0, 0.1, 0.32), (0.92, 0.0, 1.0, 0.1),
                                                               (0.02, 0.7, 0.16, 0.98), (0.91, 0.84, 0.97, 0.93)))
        H, W = z.shape
        c = frame_constants(s, W, H, speed=a.kmh / 3.6)
        res, _ = final(col, motion, z, mask, c)
        res = np.where(hud[..., None], col, res)  # the HUD is drawn after the post passes
        tag = a.tag or 'interior'
        save(os.path.join(out, f'{tag}_before.png'), col)
        save(os.path.join(out, f'{tag}_after.png'), res)
        save(os.path.join(out, f'{tag}_masks.png'), col * 0.5 + 0.5 * np.stack([mask, hud.astype(F), 0 * mask], -1))
        x0, y0 = int(W * 0.15), int(H * 0.2)
        sheet(os.path.join(out, f'{tag}_crop.png'), col, res, crop=(x0, y0, x0 + int(W * 0.45), y0 + int(H * 0.4)))
        return
    if a.mode == 'bloom':
        color_path, out = a.args
        col = load_rgb(color_path)
        H, W = col.shape[:2]
        c = frame_constants(Settings(motion_blur=0, bloom=s.bloom, vignette=s.vignette), W, H, night=a.night)
        res, layers = final(col, np.zeros((H, W, 2), F), np.full((H, W), 50.0, F), np.zeros((H, W), F), c)
        tag = a.tag or 'bloom'
        save(os.path.join(out, f'{tag}_before.png'), col)
        save(os.path.join(out, f'{tag}_after.png'), res)
        save(os.path.join(out, f'{tag}_layer_x4.png'), np.clip(c['bloom'] * layers['bloom'] * 4, 0, 1))
        print(json.dumps(dict(size=[W, H], threshold=c['threshold'], strength=c['bloom'],
                              mean_change=round(float(np.abs(res - col).mean()), 4),
                              max_add=round(float((res - col).max()), 3)), indent=2))


if __name__ == '__main__':
    main()
