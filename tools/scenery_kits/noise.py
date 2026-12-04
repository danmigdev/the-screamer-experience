"""Periodic noise and small image helpers for the texture painter (numpy only, deterministic).

Every field here tiles: fBm is synthesised in the frequency domain, Worley cells use the 3 x 3
periodic copies of their seed points, blurs and gradients wrap around the edges. Values are
float32 arrays of shape (n, n) unless stated.
"""

import math

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree


def rng(seed):
    return np.random.default_rng(int(seed) & 0x7FFFFFFF)


def fbm(n, scale=8.0, octaves=5, persistence=0.55, seed=0, aniso=(1.0, 1.0)):
    """Periodic fractal noise, ~N(0, 1). scale = number of features across the tile at the
    first octave; aniso stretches the features (x, y)."""
    r = rng(seed)
    fy = np.fft.fftfreq(n)[:, None] * n
    fx = np.fft.rfftfreq(n)[None, :] * n
    out = np.zeros((n, n), np.float32)
    amp, total = 1.0, 0.0
    for o in range(octaves):
        f0 = scale * (2.0 ** o)
        rad = np.sqrt((fx * aniso[0]) ** 2 + (fy * aniso[1]) ** 2)
        band = np.exp(-((rad - f0) / (0.6 * f0 + 1e-6)) ** 2) * (rad > 0)
        spec = (r.normal(size=band.shape) + 1j * r.normal(size=band.shape)) * band
        layer = np.fft.irfft2(spec, s=(n, n)).astype(np.float32)
        layer /= layer.std() + 1e-9
        out += amp * layer
        total += amp * amp
        amp *= persistence
    return out / math.sqrt(total)


def ridged(n, scale=6.0, octaves=4, seed=0):
    """Ridged noise in 0..1 (sharp crests): cracks, veins, wind-blown grass streaks."""
    v = 1.0 - np.abs(fbm(n, scale, octaves, 0.5, seed)) / 2.5
    return np.clip(v, 0, 1) ** 3


def norm01(a):
    lo, hi = float(a.min()), float(a.max())
    return (a - lo) / (hi - lo + 1e-9)


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0 + 1e-9), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def worley(n, count, seed=0, jitter=1.0, periodic=True, grid=False):
    """Worley cells over an n x n tile with `count` seed points. Returns (F1, F2, cell id) with
    distances in pixels. grid=True: one jittered point per cell of a sqrt(count) grid (even
    stones); periodic tiles seamlessly."""
    r = rng(seed)
    if grid:
        k = max(1, int(round(math.sqrt(count))))
        gy, gx = np.mgrid[0:k, 0:k]
        pts = (np.stack([gx.ravel(), gy.ravel()], 1) + 0.5 + (r.random((k * k, 2)) - 0.5) * jitter) * (n / k)
    else:
        pts = r.random((count, 2)) * n
    ids = np.arange(len(pts))
    if periodic:
        tiles = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        pts = np.concatenate([pts + np.array([dx * n, dy * n]) for dx, dy in tiles])
        ids = np.tile(ids, 9)
    tree = cKDTree(pts)
    yy, xx = np.mgrid[0:n, 0:n]
    q = np.stack([xx.ravel() + 0.5, yy.ravel() + 0.5], 1)
    d, i = tree.query(q, k=2)
    f1 = d[:, 0].reshape(n, n).astype(np.float32)
    f2 = d[:, 1].reshape(n, n).astype(np.float32)
    cid = ids[i[:, 0]].reshape(n, n)
    return f1, f2, cid


def blur(a, sigma):
    if sigma <= 0:
        return a
    if a.ndim == 3:
        return np.stack([ndimage.gaussian_filter(a[..., c], sigma, mode="wrap") for c in range(a.shape[2])], -1)
    return ndimage.gaussian_filter(a, sigma, mode="wrap")


def relief(h, strength=1.0, light=(-0.55, -0.75)):
    """Shading (around 1.0) of a height field lit from the upper left (texture space): the
    painted-light look of the original textures. Wraps."""
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
    lx, ly = light
    s = -(gx * lx + gy * ly) * strength
    return 1.0 + s


def mix(a, b, t):
    t = np.asarray(t, np.float32)
    if t.ndim == 2 and np.ndim(a) == 3 or (t.ndim == 2 and np.ndim(b) == 3):
        t = t[..., None]
    return a * (1 - t) + b * t


def colour_field(n, colours, field, edges=None):
    """Maps a 0..1 field to a gradient through `colours` (list of RGB 0..1)."""
    cols = np.asarray(colours, np.float32)
    k = len(cols) - 1
    t = np.clip(field, 0, 1) * k
    i = np.clip(np.floor(t).astype(int), 0, k - 1)
    f = (t - i)[..., None]
    return cols[i] * (1 - f) + cols[i + 1] * f


def bleed(rgba, iterations=24):
    """Colours of transparent texels from opaque neighbours (no dark fringes in mips / filters)."""
    rgb = rgba[..., :3].astype(np.float32)
    known = rgba[..., 3] >= 0.5
    if known.all() or not known.any():
        return rgba
    for _ in range(iterations):
        acc = np.zeros_like(rgb)
        cnt = np.zeros(known.shape, np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                k = np.roll(np.roll(known, dy, 0), dx, 1)
                acc += np.roll(np.roll(rgb, dy, 0), dx, 1) * k[..., None]
                cnt += k
        grow = (~known) & (cnt > 0)
        rgb[grow] = acc[grow] / cnt[grow][:, None]
        known = known | grow
        if known.all():
            break
    rgb[~known] = rgb[known].mean(axis=0)
    out = rgba.copy()
    out[..., :3] = rgb
    return out


def tile_offsets(n, rows, seed=0, stagger=0.5):
    """Per-pixel (row index, column index, u within cell, v within cell) of a running-bond
    layout with `rows` courses (bricks, tiles, planks)."""
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    h = n / rows
    row = np.floor(yy / h)
    off = (row % 2) * stagger * h * 2
    return row, yy, xx, h, off
