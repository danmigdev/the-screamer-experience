"""Build a wrapping HD sky from the user's generated S1 track.

The original panorama fills the lower two thirds. The extra third
continues its cloud field up to the pole (Scene.hlsl, SkyTextureV).
No network, downloaded models or external artwork are used.
"""
import argparse
import hashlib
from pathlib import Path
import struct

import numpy as np
from PIL import Image
from scipy import ndimage


SCALE = 8
WIDTH, HEIGHT = 512, 256
CAP = HEIGHT // 2
HEADER = struct.Struct("<4s8I6f")


def read_sky(path):
    """Reassemble the two consecutive atlas tiles written by export_track."""
    with Path(path).open("rb") as stream:
        header = stream.read(HEADER.size)
        if len(header) != HEADER.size:
            raise ValueError("truncated SCRM header")
        magic, version, vertices, indices, parts, width, height, _, row = HEADER.unpack(header)[:9]
        if magic != b"SCRM" or version != 5:
            raise ValueError("expected an exported SCRM version 5 track")
        if width != WIDTH // 2 or not row or row + 2 * HEIGHT > height:
            raise ValueError("track has no complete sky panorama")
        atlas = HEADER.size + 64 * parts + 48 * vertices + 4 * indices
        stream.seek(atlas + row * width * 4)
        tiles = stream.read(WIDTH * HEIGHT * 4)
    if len(tiles) != WIDTH * HEIGHT * 4:
        raise ValueError("truncated sky panorama")
    halves = np.frombuffer(tiles, np.uint8).reshape(2, HEIGHT, width, 4)
    return np.concatenate(halves, axis=1)[:, :, :3]


def _smooth(value):
    t = np.clip(value, 0, 1)
    return t * t * (3 - 2 * t)


def _blur(field, y, x):
    return ndimage.gaussian_filter(field, (y, x), mode=("reflect", "wrap"))


def _resize(field, size):
    """The bicubic kernel must see the opposite edge at both ends of a row."""
    w, h = size
    step = w // field.shape[1]
    padded = np.pad(field.astype(np.float32, copy=False), ((0, 0), (2, 2)), mode="wrap")
    large = Image.fromarray(padded).resize((w + 4 * step, h), Image.Resampling.BICUBIC)
    return np.asarray(large)[:, 2 * step:2 * step + w]


def _extend(plane, phase):
    # Keep the distribution of cloud sizes and orientations from the upper
    # sky. Randomise the phases together across RGB so the dome neither
    # mirrors a recognisable cloud nor repeats its edge all the way up.
    strip = plane[:CAP // 2]
    texture = strip - _blur(strip, 16, 40)
    spectrum = np.fft.rfft2(np.concatenate((texture, texture[::-1])))
    clouds = np.fft.irfft2(spectrum * phase).astype(np.float32)
    t = np.arange(CAP, dtype=np.float32)[:, None] / CAP
    # Sample a disk near the zenith. Opposite directions converge to
    # one point without creating a featureless circular patch.
    theta = np.arange(WIDTH, dtype=np.float32) * (2 * np.pi / WIDTH)
    r = t * (2.1 - 1.1 * t)
    polar = ndimage.map_coordinates(
        clouds, [CAP * (0.5 + 0.62 * r * np.sin(theta)), WIDTH * (0.5 + 0.33 * r * np.cos(theta))],
        order=1, mode="grid-wrap")
    cap = polar + (clouds - polar) * _smooth((t - 0.16) / 0.38)
    mean = plane[:24].mean()
    cap = mean + cap * (0.55 + 0.35 * t)
    cap[:2] = cap[0, 0]
    # Only the last few rows need to meet the exact painted contour.
    edge = plane[:2].mean(axis=0)
    cap += (edge - cap) * _smooth((t - 0.91) / 0.09)
    full = np.concatenate((cap, plane))
    # Close small palette mismatches at the two ends of the painting.
    correction = 0.5 * (full[:, :1] - full[:, -1:])
    taper = _smooth(1 - np.arange(7, dtype=np.float32) / 7)
    full[:, :7] -= correction * taper
    full[:, -7:] += correction * taper[::-1]
    return full


def _noise(rng, size):
    """Periodic, horizontally elongated billows down to the finest wisps."""
    w, h = size
    field = np.zeros((h, w), np.float32)
    for level in range(8):
        ny, nx = 24 << level, 16 << level
        if nx > w or ny > h:
            break
        lattice = rng.standard_normal((ny, nx), dtype=np.float32)
        field += _resize(lattice, size) * (0.66 ** level)
    return field


def _lighting(guide, band, rng, size):
    # Estimate cloud thickness relative to open sky at the same elevation.
    # Keep the direction and placement of the painted clouds. In clear air
    # and towards the skyline the procedural light must fade to zero.
    sky = _blur(guide, 0.95, 0.82)
    floor = ndimage.percentile_filter(sky, 12, size=(1, 69), mode="wrap")
    amount = _smooth((sky - _blur(floor, 4, 8) + 2) / 29)
    haze = _smooth((sky - 55) / 105) * 0.23
    variation = _blur(np.abs(sky - _blur(sky, 5, 6)), 6, 4)
    support = _smooth(variation / 3) * np.clip(1.7 * _blur(amount, 3, 1.5) + haze, 0, 1) * band
    density = np.clip(amount + 0.4 * haze, 0, 1)
    # Two independent scales of edge breakup. Warp the smaller field with
    # the larger one to avoid a regular grid in the thin, backlit edges.
    w, h = size
    scale = w // WIDTH
    billow = _noise(rng, size)
    wisp = _noise(rng, size)
    for y in range(0, h, 128):
        rows = slice(y, min(y + 128, h))
        dx = np.arange(w, dtype=np.float32) + scale * 1.45 * billow[rows]
        dy = np.arange(y, rows.stop, dtype=np.float32)[:, None] + scale * 0.65 * billow[rows]
        # Sample a separate field so each strip sees the same cloud edges.
        billow[rows] += 0.78 * ndimage.map_coordinates(wisp, [dy, dx], order=1, mode="grid-wrap")
    cloud = _smooth(_resize(density, size) + 0.29 * billow + 0.10 * wisp)
    light = 6 * billow + 5 * wisp
    del billow, wisp
    # Approximate self-shadowing at several distances along the light.
    # Each difference is signed, retaining both bright rims and dark bases.
    for offset, gain in ((1, 24), (3, 14), (8, 6)):
        step = scale * offset
        light += gain * (cloud - np.roll(cloud, (step, step // 2), axis=(0, 1)))
    del cloud
    # Remove the local bias introduced by shadowing before modulating
    # the source colours so the broad colour gradients do not drift.
    light -= ndimage.uniform_filter(light, (5 * scale, 9 * scale), mode=("reflect", "wrap")) * 0.76
    light += _resize(0.35 * (sky - _blur(sky, 6, 6)), size)
    light *= _resize(support, size)
    return light


def render(panorama, scale=SCALE):
    """Return one opaque RGBA panorama with an upper sky cap."""
    if panorama.shape != (HEIGHT, WIDTH, 3) or panorama.dtype != np.uint8:
        raise ValueError("expected a 512 by 256 RGB panorama")
    seed = int.from_bytes(hashlib.sha256(panorama.tobytes()).digest()[:8], "little")
    rng = np.random.default_rng(seed)
    spectrum = np.fft.rfft2(rng.standard_normal((CAP, WIDTH)))
    phase = spectrum / np.maximum(np.abs(spectrum), 1e-12)
    size = WIDTH * scale, (CAP + HEIGHT) * scale
    y = np.arange(-CAP, HEIGHT, dtype=np.float32)[:, None]
    # No detail at the pole, on the painted skyline, or below the horizon.
    band = _smooth((y + CAP - 3) / 55) * _smooth((208 - y) / 56)
    channels = panorama.astype(np.float32)
    guide = channels @ np.array([0.25, 0.6, 0.15], dtype=np.float32)
    day = float(_smooth((float(guide[:HEIGHT // 2].mean()) - 15) / 45))
    light = _lighting(_extend(guide, phase), band, rng, size) * day
    result = np.empty((size[1], size[0], 4), dtype=np.uint8)
    for i, weight in enumerate((1.0, 0.96, 0.68)):
        plane = _extend(channels[:, :, i], phase)
        plane += band * (_blur(plane, 1.0, 0.9) - plane)
        layer = _resize(plane, size) + light * weight
        result[:, :, i] = np.clip(np.rint(layer), 0, 255)
    result[:, :, 3] = 255
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        sky = render(read_sky(args.track))
        Image.fromarray(sky).save(args.out, format="PNG", compress_level=3)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"HD sky {args.out.name} ({sky.shape[1]}x{sky.shape[0]})")


if __name__ == "__main__":
    main()
