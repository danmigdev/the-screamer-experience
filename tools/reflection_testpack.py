"""Builds a test HD pack with reflective facade windows, to check the ray-traced reflection
read path of the engine (reflectivity = 1 - alpha of opaque HD materials).

    tools\\.venv\\Scripts\\python tools\\reflection_testpack.py work\\MAP1_hd work\\agent_reflections\\MAP1_hd 44,72,...

Reads <src>.bin / <src>.png (tools/hd_textures.py), copies the .bin and writes <dst>.png where
the bluish window texels of the listed HD materials (indices into the .bin, see --list) get
alpha < 255. Only the alpha channel changes; texels of other materials are left as they are.
--list prints, per material, the share of bluish texels (likely glazed facades first).
--uniform R (instead of the list) gives every opaque material reflectivity R: a stress test
for surfaces that must never reflect when dry (upward faces such as the road).
The real masks come from the HD texture pipeline; this is only a verification aid.
"""

import shutil
import struct
import sys

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
GUTTER = 16          # HD texels around each rectangle (tools/hd_textures.py)
MAX_REFLECT = 0.85   # reflectivity of a clearly blue window texel


def read_rects(path):
    b = open(path, "rb").read()
    if b[:4] != b"SCHD":
        raise SystemExit("not an HD pack: " + path)
    ver, _scale, _w, _h, n = struct.unpack_from("<5I", b, 4)
    # Records: v1 texBase, texSize, x, y, w, h (24 bytes); v2 adds an info word (28 bytes,
    # tools/hd_textures.py of feat/photoreal-textures).
    stride = 28 if ver >= 2 else 24
    return [struct.unpack_from("<6I", b, 24 + stride * i)[2:] for i in range(n)]


def window_reflectivity(rgb):
    """Bluish glass: blue clearly above red and at least green, soft ramp."""
    r, g, b = rgb[..., 0].astype(np.float32), rgb[..., 1].astype(np.float32), rgb[..., 2].astype(np.float32)
    s = np.clip((b - r - 30.0) / 40.0, 0.0, 1.0) * (b >= g)
    return s * MAX_REFLECT


def main():
    src, dst = sys.argv[1], sys.argv[2]
    rects = read_rects(src + ".bin")
    img = np.array(Image.open(src + ".png").convert("RGBA"))
    if sys.argv[3:4] == ["--list"]:
        shares = []
        for i, (x, y, w, h) in enumerate(rects):
            shares.append((float(window_reflectivity(img[y:y + h, x:x + w, :3]).mean()), i, w, h))
        for share, i, w, h in sorted(shares, reverse=True)[:60]:
            print("material %3d  %4dx%-4d  window share %.2f" % (i, w, h, share / MAX_REFLECT))
        return
    uniform = None
    if sys.argv[3:4] == ["--uniform"]:
        uniform = float(sys.argv[4])
        ids = list(range(len(rects)))
    else:
        ids = [int(v) for v in sys.argv[3].split(",") if v]
    # Transparent texels: an alpha-tested material (alpha = coverage), never reflective.
    blocks = {}
    for i in ids:
        x, y, w, h = rects[i]
        x0, y0 = max(0, x - GUTTER), max(0, y - GUTTER)
        x1, y1 = min(img.shape[1], x + w + GUTTER), min(img.shape[0], y + h + GUTTER)
        if img[y0:y1, x0:x1, 3].min() < 255:
            print("material %d skipped: alpha-tested" % i)
            continue
        blocks[i] = (x0, y0, x1, y1)
    marked = 0
    for i, (x0, y0, x1, y1) in blocks.items():
        block = img[y0:y1, x0:x1]
        refl = np.full(block.shape[:2], uniform, np.float32) if uniform is not None else \
            window_reflectivity(block[..., :3])
        block[..., 3] = np.round(255.0 * (1.0 - refl)).astype(np.uint8)
        marked += int((refl > 0).sum())
    Image.fromarray(img, "RGBA").save(dst + ".png", compress_level=1)
    shutil.copyfile(src + ".bin", dst + ".bin")
    print("%s.png: %d materials, %d reflective texels" % (dst, len(blocks), marked))


if __name__ == "__main__":
    main()
