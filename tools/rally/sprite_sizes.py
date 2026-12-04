"""Sizes of the sprite objects (every face alpha-tested, material type 64) of a Rally track:
name, placements, width, height, lowest point, how the exporter classifies them.

    python -I tools\\rally\\sprite_sizes.py DAT_DIR N [NAME_SUBSTRING]
"""

import collections
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

import rtrack  # noqa: E402
import vegetation3d  # noqa: E402


def main():
    dat, n = sys.argv[1], int(sys.argv[2])
    sub = sys.argv[3].lower() if len(sys.argv) > 3 else ""
    objects, inst = rtrack.load_track(dat, n)
    mlb = open(os.path.join(dat, "MAP%d1" % n, "MAP%d.MLB" % n), "rb").read()
    uses = collections.Counter(i.obj for i in inst)
    rows = []
    for o, c in uses.items():
        blocks = objects[o].lods[0]
        faces = [f for b in blocks for f in b.faces]
        if not faces or any(struct.unpack_from("<i", mlb, f.material)[0] != 64 for f in faces):
            continue
        name = blocks[0].name
        if sub and sub not in name.lower():
            continue
        V = [v for b in blocks for v in b.vertices]
        xs, ys, zs = [v[0] for v in V], [v[1] for v in V], [v[2] for v in V]
        rows.append((name, c, max(max(xs) - min(xs), max(zs) - min(zs)) / 256.0, (max(ys) - min(ys)) / 256.0,
                     min(ys) / 256.0, vegetation3d.classify(name)))
    for r in sorted(rows, key=lambda r: -r[1]):
        print("%-10s x%-4d width %5.1f m height %5.1f m bottom %5.1f m  kind %s" % r)


if __name__ == "__main__":
    main()
