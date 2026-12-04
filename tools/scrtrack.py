"""Assembles a Screamer track: .UNR pieces placed by .MMP instances (lists 0 and 1).

    tools\\.venv\\Scripts\\python tools\\scrtrack.py work\\extract MAP1 --check
"""

import math
import os
import struct
import sys
from collections import defaultdict

import scr3d
import scrmap

ANGLE_UNITS = 2048  # verified with --check: best vertex coincidence on MAP1 and MAP3
ANGLE_SIGN = -1


def load_track(extract_dir: str, name: str, hi=True):
    gfx = os.path.join(extract_dir, name + ("H" if hi else "L"))
    objects = scr3d.parse_unr(open(os.path.join(gfx, name + ".UNR"), "rb").read())
    # Placements: lists 0 (road, raw[1] = 1) and 1 (scenery, raw[1] = 0) hold only these; list 2
    # holds a few more with the same signature (raw[8] = -1), e.g. a road tile of MAP6 whose absence
    # left a hole in the road, among records of other types. Exact duplicates are dropped.
    inst, seen = [], set()
    for i in scrmap.parse_mmp(open(os.path.join(gfx, name + ".MMP"), "rb").read()):
        if not (0 <= i.obj < len(objects)) or i.raw[8] != -1 or i.raw[1] not in (0, 1):
            continue
        key = (i.obj, i.x, i.y, i.z, i.angle)
        if key in seen:
            continue
        seen.add(key)
        inst.append(i)
    return objects, inst


def transform(v, inst, units=ANGLE_UNITS, sign=ANGLE_SIGN):
    a = sign * inst.angle * 2.0 * math.pi / units
    c, s = math.cos(a), math.sin(a)
    x, y, z = v
    return (inst.x + x * c + z * s, inst.y + y, inst.z - x * s + z * c)


def coincidence(objects, inst, units, sign, q=16):
    owners = defaultdict(set)
    for k, i in enumerate(inst):
        if i.obj >= len(objects) or not objects[i.obj].lods[0]:
            continue
        for v in objects[i.obj].lods[0][0].vertices:
            p = transform(v, i, units, sign)
            owners[(round(p[0] / q), round(p[1] / q), round(p[2] / q))].add(k)
    return sum(1 for s in owners.values() if len(s) > 1)


def main():
    objects, inst = load_track(sys.argv[1], sys.argv[2])
    print("%d objects, %d instances" % (len(objects), len(inst)))
    if "--check" in sys.argv:
        for units in (2048, 4096):
            for sign in (1, -1):
                print("  angle units %d sign %+d: %d shared vertex positions" % (
                    units, sign, coincidence(objects, inst, units, sign)))


if __name__ == "__main__":
    main()
