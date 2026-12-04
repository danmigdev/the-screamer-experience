"""Checks that an HD pack restores the textures the exporter had to halve: for every
full-resolution source in <scrm stem>_fullres (texBase_texSize.png), the pack's rectangle must
be 4 x the source (8 x the halved atlas texture) instead of 4 x the atlas texture.

    python -I tools\\rally\\hd_check.py TRACK.scrm [PACK_STEM]
"""

import os
import struct
import sys

from PIL import Image


def read_bin(stem):
    b = open(stem + ".bin", "rb").read()
    version, scale, w, h, n = struct.unpack_from("<5I", b, 4)
    rs = 6 if version == 1 else 7
    rects = {}
    for i in range(n):
        r = struct.unpack_from("<%dI" % rs, b, 24 + 4 * rs * i)
        rects[(r[0], r[1])] = r[2:6]
    return scale, rects


def main():
    scrm = sys.argv[1]
    stem = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(scrm)[0] + "_hd"
    full = os.path.splitext(scrm)[0] + "_fullres"
    scale, rects = read_bin(stem)
    files = [f for f in os.listdir(full) if f.endswith(".png")] if os.path.isdir(full) else []
    restored = missing = short = 0
    for f in files:
        base, size = (int(x) for x in f[:-4].split("_"))
        w, h = Image.open(os.path.join(full, f)).size
        r = rects.get((base, size))
        if r is None:
            missing += 1
        elif (r[2], r[3]) == (w * scale, h * scale):
            restored += 1
        else:
            short += 1
            print("  %s: HD %dx%d, source %dx%d" % (f, r[2], r[3], w, h))
    halved_rows = sum(1 for (b, s), r in rects.items() if r[2] > scale * ((s & 0xFFFF) + 1))
    print("%s: %d halved textures, %d restored at x%d of the original, %d not restored, %d not in the pack; "
          "%d pack rectangles larger than x%d of their atlas texture" % (
              os.path.basename(scrm), len(files), restored, scale, short, missing, halved_rows, scale))


if __name__ == "__main__":
    main()
