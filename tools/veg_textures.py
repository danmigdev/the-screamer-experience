"""Procedural vegetation textures (no game data): leaf clusters, needle sprays, snow clumps,
palm fronds and barks, 256 x 256 RGBA each.

Colours are near neutral (mean about 0.8): the exporter tints every vertex with the colours
measured on the original sprite (foliage, bark), so one set of layers serves every species.
Alpha = coverage (leaves, needles, leaflets); opaque layers (barks) tile in both directions.
Transparent texels carry the colour of the nearest leaf (no dark fringes in the mips).

    python tools\\veg_textures.py OUT_DIR      writes every layer as PNG plus a contact sheet
"""

import math
import os
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SIZE = 256
SS = 4  # supersampling for the drawn layers

# Layer order is part of the VEG1 chunk (engine texture array index = position here).
LAYERS = ["leaf_broad", "leaf_small", "needles", "snow", "frond", "bark_broad", "bark_pine",
          "bark_palm", "bark_palm_diamond"]
OPAQUE = {"bark_broad", "bark_pine", "bark_palm", "bark_palm_diamond"}


def _bleed(rgba, iterations=48):
    """Fills the colour of transparent texels from their opaque neighbours (outward)."""
    rgb = rgba[..., :3].astype(np.float32)
    known = rgba[..., 3] >= 8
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
    out[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    return out


def _periodic_noise(rng, size, scale_x, scale_y, octaves=4, persistence=0.55):
    """Seamless fBm from random low-frequency spectra (FFT), values ~N(0, 1)."""
    out = np.zeros((size, size), np.float32)
    amp, total = 1.0, 0.0
    fy = np.fft.fftfreq(size)[:, None] * size
    fx = np.fft.fftfreq(size)[None, :] * size
    for o in range(octaves):
        f0x, f0y = scale_x * (2 ** o), scale_y * (2 ** o)
        r = np.sqrt((fx / max(f0x, 1e-3)) ** 2 + (fy / max(f0y, 1e-3)) ** 2)
        filt = np.exp(-(r - 1.0) ** 2 * 2.0) * (r > 0)
        spec = (rng.standard_normal((size, size)) + 1j * rng.standard_normal((size, size))) * filt
        n = np.real(np.fft.ifft2(spec))
        n /= n.std() + 1e-9
        out += amp * n
        total += amp
        amp *= persistence
    return out / total


def _lowpass_noise(rng, size, fx_cut, fy_cut):
    """Seamless Gaussian low-pass noise, ~N(0, 1): fx_cut / fy_cut = cycles per tile."""
    fy = np.fft.fftfreq(size)[:, None] * size
    fx = np.fft.fftfreq(size)[None, :] * size
    filt = np.exp(-((fx / fx_cut) ** 2 + (fy / fy_cut) ** 2))
    spec = (rng.standard_normal((size, size)) + 1j * rng.standard_normal((size, size))) * filt
    n = np.real(np.fft.ifft2(spec)).astype(np.float32)
    return n / (n.std() + 1e-9)


def _canvas():
    big = SIZE * SS
    return Image.new("RGBA", (big, big), (0, 0, 0, 0))


def _finish(img, bleed=True):
    small = img.resize((SIZE, SIZE), Image.LANCZOS)
    a = np.asarray(small).copy()
    # Alpha: premultiplied downsampling keeps edges clean; un-premultiply happens in _bleed.
    if bleed:
        a = _bleed(a)
    return a


def _leaf_polygon(cx, cy, length, width, angle, tip=0.25, steps=18):
    """Ovate leaf outline: base at (cx, cy), pointing along angle (radians, image coords)."""
    pts_l, pts_r = [], []
    ca, sa = math.cos(angle), math.sin(angle)
    for k in range(steps + 1):
        t = k / steps
        # Width profile: rounded base, widest at 40 %, pointed tip.
        w = width * 0.5 * (math.sin(math.pi * min(t / 0.85, 1.0)) ** (0.7 + tip)) * (1.0 - 0.15 * t)
        x, y = t * length, w
        pts_l.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
        pts_r.append((cx + x * ca + y * sa, cy + x * sa - y * ca))
    return pts_l + pts_r[::-1]


def _shade(lum, warm):
    """Neutral leaf colour with a slight warm (yellow) / cool (blue) shift."""
    r = lum * (1.0 + 0.10 * warm)
    g = lum * (1.0 + 0.03 * warm)
    b = lum * (1.0 - 0.14 * warm)
    return tuple(int(max(0, min(255, c * 255))) for c in (r, g, b))


def leaf_cluster(seed=1, leaves=56, leaf_len=(0.17, 0.25), twigs=5):
    """A twig rising from the bottom centre, forking into side twigs that fill the card, with
    ovate leaves on short stalks; back leaves darker (self-shading inside the cluster)."""
    rng = random.Random(seed)
    img = _canvas()
    d = ImageDraw.Draw(img)
    S = SS
    W = SIZE * S
    base = (W / 2, W - 2)

    def curve(p0, ang, length, bend, n=12):
        pts = [p0]
        a = ang
        for k in range(n):
            a += bend / n
            p = pts[-1]
            pts.append((p[0] + math.cos(a) * length / n, p[1] + math.sin(a) * length / n))
        return pts

    main = curve(base, -math.pi / 2 + rng.uniform(-0.1, 0.1), W * 0.78, rng.uniform(-0.3, 0.3))
    branches = [(main, 3.2 * S, 1.2 * S)]
    for k in range(twigs):
        side = -1 if k % 2 == 0 else 1
        j = int(2 + (len(main) - 5) * (k + rng.uniform(0.2, 0.8)) / twigs)
        branches.append((curve(main[j], -math.pi / 2 + side * rng.uniform(0.55, 1.0), W * rng.uniform(0.28, 0.42),
                               -side * rng.uniform(0.2, 0.7), 8), 2.2 * S, 0.9 * S))
    spots = []
    for pts, _, _ in branches:
        n = len(pts)
        for k in range(1, n):
            for side in (-1, 1):
                spots.append((pts, k, side))
    rng.shuffle(spots)
    spots = spots[:leaves]
    for rank, (pts, k, side) in enumerate(spots):
        p, q = pts[k], pts[k - 1]
        tang = math.atan2(p[1] - q[1], p[0] - q[0])
        ang = tang + side * rng.uniform(0.35, 1.1)
        length = rng.uniform(*leaf_len) * W * (0.8 + 0.2 * k / len(pts))
        width = length * rng.uniform(0.42, 0.56)
        stalk = length * 0.12
        bx, by = p[0] + math.cos(ang) * stalk, p[1] + math.sin(ang) * stalk
        depth = rank / max(len(spots) - 1, 1)  # 0 = back, 1 = front
        lum = 0.52 + 0.42 * depth + rng.uniform(-0.05, 0.05)
        warm = rng.uniform(-0.3, 1.0)
        d.line([p, (bx, by)], fill=_shade(lum * 0.8, warm) + (255,), width=int(1.2 * S))
        poly = _leaf_polygon(bx, by, length, width, ang)
        d.polygon(poly, fill=_shade(lum, warm) + (255,))
        d.line(poly + [poly[0]], fill=_shade(lum * 0.8, warm) + (255,), width=int(0.8 * S))
        tip = (bx + math.cos(ang) * length * 0.92, by + math.sin(ang) * length * 0.92)
        d.line([(bx, by), tip], fill=_shade(min(lum * 1.12, 1.0), warm) + (255,), width=int(0.7 * S))
        for v in range(1, 4):
            t = v / 4.5
            mx, my = bx + math.cos(ang) * length * t, by + math.sin(ang) * length * t
            for s2 in (-1, 1):
                va = ang + s2 * 0.75
                d.line([(mx, my), (mx + math.cos(va) * width * 0.38, my + math.sin(va) * width * 0.38)],
                       fill=_shade(lum * 1.05, warm) + (255,), width=int(0.4 * S))
        if rank == len(spots) // 2:  # twigs between the back and the front leaves
            for pts2, w0, w1 in branches:
                for kk in range(len(pts2) - 1):
                    w = w0 + (w1 - w0) * kk / (len(pts2) - 1)
                    d.line([pts2[kk], pts2[kk + 1]], fill=(92, 84, 76, 255), width=max(1, int(w)))
    return _finish(img)


def needle_spray(seed=3):
    """Conifer branchlet seen from above: a central axis with side shoots, all covered with
    short needles (bottlebrush). The card lies along the branch: v = towards the tip."""
    rng = random.Random(seed)
    img = _canvas()
    d = ImageDraw.Draw(img)
    S = SS
    W = SIZE * S
    axis = [(W / 2 + rng.uniform(-4, 4) * S, W - 4)]
    n = 24
    for k in range(n):
        x, y = axis[-1]
        axis.append((x + rng.uniform(-3, 3) * S, y - (W * 0.94) / n))
    shoots = [(axis, 2.2 * S)]
    for k in range(3, n - 1, 2):
        for side in (-1, 1):
            if rng.random() < 0.9:
                p0 = axis[k]
                L = W * 0.42 * (1.0 - 0.6 * (k / n)) * rng.uniform(0.8, 1.1)
                a = -math.pi / 2 + side * rng.uniform(0.75, 1.05)
                pts = [p0]
                for j in range(8):
                    a -= side * 0.03
                    pts.append((pts[-1][0] + math.cos(a) * L / 8, pts[-1][1] + math.sin(a) * L / 8))
                shoots.append((pts, 1.3 * S))
    # Needles: dark underneath, lighter on top (two passes). Dense enough that a spray reads as a
    # mass of needles in the distance (coverage ~0.5; 0.36 looked like bare twigs on screen).
    for pass_, lum0 in ((0, 0.45), (1, 0.78)):
        for pts, _ in shoots:
            for k in range(len(pts) - 1):
                x0, y0 = pts[k]
                x1, y1 = pts[k + 1]
                ang = math.atan2(y1 - y0, x1 - x0)
                for m in range(12 if pass_ else 7):
                    t = rng.random()
                    px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                    for side in (-1, 1):
                        na = ang + side * rng.uniform(0.6, 1.2) * (1 if pass_ else 1.3)
                        L = rng.uniform(12, 21) * S
                        lum = lum0 + rng.uniform(-0.08, 0.08)
                        d.line([(px, py), (px + math.cos(na) * L, py + math.sin(na) * L)],
                               fill=_shade(lum, rng.uniform(-0.4, 0.4)) + (255,), width=int(2.4 * S))
    for pts, w in shoots:
        d.line(pts, fill=(96, 82, 70, 255), width=int(w))
    return _finish(img)


def snow_clumps(seed=5):
    """White clumps of snow lying on a branch (card seen from above / from the side)."""
    rng = np.random.default_rng(seed)
    big = SIZE * SS
    yy, xx = np.mgrid[0:big, 0:big].astype(np.float32) / big
    field = np.zeros((big, big), np.float32)
    for _ in range(26):
        cx, cy = rng.uniform(0.15, 0.85), rng.uniform(0.1, 0.92)
        r = rng.uniform(0.06, 0.16) * (1.0 - 0.3 * abs(cx - 0.5))
        field += np.exp(-(((xx - cx) / (r * 1.4)) ** 2 + ((yy - cy) / r) ** 2))
    noise = np.asarray(Image.fromarray((rng.random((64, 64)) * 255).astype(np.uint8)).resize((big, big), Image.BICUBIC),
                       np.float32) / 255.0
    field = field * (0.8 + 0.4 * noise)
    alpha = np.clip((field - 0.55) * 6.0, 0, 1)
    lum = 0.86 + 0.14 * np.clip(field - 0.55, 0, 1) - 0.12 * (yy - 0.5)
    rgb = np.stack([lum * 0.97, lum * 0.99, lum * 1.04], -1)
    rgba = np.concatenate([np.clip(rgb, 0, 1), alpha[..., None]], -1)
    img = Image.fromarray((rgba * 255).astype(np.uint8), "RGBA")
    return _finish(img)


def palm_frond(seed=7):
    """Pinnate frond: rachis along the centre (u = 0.5), leaflets to both sides angled towards
    the tip (v = 1 at the top of the image, image y = 0), longest in the middle."""
    rng = random.Random(seed)
    img = _canvas()
    d = ImageDraw.Draw(img)
    S = SS
    W = SIZE * S
    pairs = 30
    for k in range(pairs):
        t = (k + 0.5) / pairs  # 0 at the base (image bottom), 1 at the tip
        y = W - t * W
        L = W * 0.5 * (math.sin(math.pi * min(t * 1.05, 1.0)) ** 0.55) * rng.uniform(0.92, 1.0)
        for side in (-1, 1):
            ang = -math.pi / 2 + side * (math.pi / 2 - rng.uniform(0.55, 0.8))  # towards the tip
            bx, by = W / 2, y
            w = W * 0.030 * rng.uniform(0.85, 1.15)
            lum = rng.uniform(0.7, 0.92)
            warm = rng.uniform(-0.4, 0.8)
            ca, sa = math.cos(ang), math.sin(ang)
            pts_l, pts_r = [], []
            for j in range(10):
                s = j / 9
                ww = w * math.sin(math.pi * min(0.15 + s, 1.0)) * (1.0 - 0.8 * s)
                # Leaflets droop slightly towards their tip.
                x = s * L
                yv = 0.08 * L * s * s * side * 0
                pts_l.append((bx + x * ca - (ww + yv) * sa, by + x * sa + (ww + yv) * ca))
                pts_r.append((bx + x * ca + (ww - yv) * sa, by + x * sa - (ww - yv) * ca))
            poly = pts_l + pts_r[::-1]
            d.polygon(poly, fill=_shade(lum, warm) + (255,))
            d.line([(bx, by), (bx + L * 0.95 * ca, by + L * 0.95 * sa)], fill=_shade(lum * 1.1, warm) + (255,),
                   width=int(0.6 * S))
    d.line([(W / 2, W), (W / 2, 0)], fill=(200, 196, 170, 255), width=int(3.0 * S))
    return _finish(img)


def bark(kind, seed=11):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32) / SIZE
    if kind == "bark_broad":
        # Vertical furrows: warped stripes (7 per tile), crack width and depth varying along y.
        warp = _lowpass_noise(rng, SIZE, 2.0, 1.5) * 0.018 + _lowpass_noise(rng, SIZE, 8.0, 6.0) * 0.004
        phase = (xx + warp) * 7.0
        stripe = np.abs(((phase % 1.0) - 0.5) * 2.0)  # 0 in a furrow, 1 on a ridge
        width = 0.35 + 0.2 * _lowpass_noise(rng, SIZE, 4.0, 3.0)
        cracks = np.clip(1.0 - stripe / np.clip(width, 0.15, 0.8), 0, 1) ** 0.8
        plates = _lowpass_noise(rng, SIZE, 12.0, 3.0)
        fine = _lowpass_noise(rng, SIZE, 40.0, 10.0)
        lum = 0.74 - 0.48 * cracks + 0.07 * plates + 0.05 * fine
        warm = 0.2 + 0.2 * _periodic_noise(rng, SIZE, 2.0, 2.0, 2)
    elif kind == "bark_pine":
        # Plates: Voronoi cells stretched along the trunk, dark cracks between.
        pts = rng.random((60, 2)) * np.array([1.0, 1.0])
        best = np.full((SIZE, SIZE), 9.0, np.float32)
        second = np.full((SIZE, SIZE), 9.0, np.float32)
        for px, py in pts:
            for ox in (-1, 0, 1):
                for oy in (-1, 0, 1):
                    dx = (xx - px - ox) * 1.0
                    dy = (yy - py - oy) * 0.45
                    dd = np.sqrt(dx * dx + dy * dy)
                    second = np.where(dd < best, best, np.minimum(second, dd))
                    best = np.minimum(best, dd)
        edge = np.clip((second - best) * 28.0, 0, 1)
        fine = _periodic_noise(rng, SIZE, 18.0, 10.0, 3)
        lum = 0.38 + 0.5 * edge + 0.07 * fine
        warm = 0.9 + 0.3 * edge
    elif kind == "bark_palm":
        rings = 8
        ring = np.cos(yy * rings * 2 * np.pi) * 0.5 + 0.5
        scar = np.clip((ring - 0.82) * 6.0, 0, 1)
        fibre = _periodic_noise(rng, SIZE, 20.0, 2.0, 3)
        lum = 0.72 - 0.35 * scar + 0.08 * fibre
        warm = 0.3 + 0.0 * xx
    else:  # bark_palm_diamond: leaf-base scars of a date palm
        u, v = xx * 6.0, yy * 6.0
        a = np.abs(((u + v) % 1.0) - 0.5) * 2
        b = np.abs(((u - v) % 1.0) - 0.5) * 2
        cell = np.minimum(a, b)
        lum = 0.45 + 0.45 * np.clip(cell * 2.2, 0, 1) + 0.06 * _periodic_noise(rng, SIZE, 16.0, 16.0, 3)
        warm = 0.8 + 0.2 * cell
    lum = np.clip(lum, 0.05, 1.0)
    r = lum * (1.0 + 0.10 * warm)
    g = lum * (1.0 + 0.0 * warm)
    b = lum * (1.0 - 0.12 * warm)
    rgb = np.clip(np.stack([r, g, b], -1), 0, 1)
    rgba = np.concatenate([rgb, np.ones((SIZE, SIZE, 1), np.float32)], -1)
    return (rgba * 255).astype(np.uint8)


_CACHE = {}


def layer(name):
    """RGBA uint8 (256, 256, 4) of one layer (cached, deterministic)."""
    if name not in _CACHE:
        if name == "leaf_broad":
            img = leaf_cluster(seed=1)
        elif name == "leaf_small":
            img = leaf_cluster(seed=2, leaves=110, leaf_len=(0.10, 0.14), twigs=7)
        elif name == "needles":
            img = needle_spray()
        elif name == "snow":
            img = snow_clumps()
        elif name == "frond":
            img = palm_frond()
        else:
            img = bark(name)
        _CACHE[name] = img
    return _CACHE[name]


def mean_colour(name):
    """Mean colour (0..1) over the covered texels: the tint divides by it."""
    a = layer(name).astype(np.float32) / 255.0
    m = a[..., 3] > 0.5
    return a[..., :3][m].mean(axis=0) if m.any() else np.array([0.8, 0.8, 0.8])


def coverage(name):
    a = layer(name)[..., 3]
    return float((a > 127).mean())


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    tiles = []
    for n in LAYERS:
        img = layer(n)
        Image.fromarray(img, "RGBA").save(os.path.join(out, "veg_layer_%s.png" % n))
        bg = np.zeros_like(img)
        bg[..., :3] = (70, 90, 120)
        bg[..., 3] = 255
        a = img[..., 3:4].astype(np.float32) / 255.0
        comp = (img[..., :3] * a + bg[..., :3] * (1 - a)).astype(np.uint8)
        tiles.append(comp)
        print("%-18s mean %s coverage %.2f" % (n, np.round(mean_colour(n), 2), coverage(n)))
    sheet = np.concatenate(tiles, axis=1)
    Image.fromarray(sheet).save(os.path.join(out, "veg_layers_sheet.png"))


if __name__ == "__main__":
    main()
