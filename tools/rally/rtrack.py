"""Assembles a Screamer Rally track: .UNR pieces placed by the .MMP instances (lists 0, 1).

Archives (extracted by tools/rally/rdat.py into DAT_DIR):
    MAPn1\\  256-colour set: MAPnH.UNR / MAPnL.UNR, MAPnH.MMP / MAPnL.MMP, MAPn.COL, MAPn.MLB,
             MAPn.WLB, MAPn0.BCK, MAPn1.BCK, MAPn.SMG, DEPTH1/2.DPT, MISC.COL / MISC.MLB, smoke
             and shadow objects
    MAPn2\\  65k-colour set: the same geometry, MAPn.HIC + 16-bit-palette MLB / WLB, raw RGB565
             skies
    MAPn\\   (DATA\\MAPn.DAT) MAPnOPP.SPL racing lines, MAPnDIR.SPL, MAPnOST.SPL, MAPn.PTH,
             CAMERASn.MCM, MAPnDAT.DTR (animations, road kinds)

    python -I tools\\rally\\rtrack.py DAT_DIR N [--check] [--low]
"""

import math
import os
import sys
from collections import defaultdict

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)),
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]

import rally3d  # noqa: E402
import rmap  # noqa: E402
import scrtrack  # noqa: E402

NAMES = {1: "Wales", 2: "Sweden", 3: "China", 4: "Canada", 5: "Italy", 6: "Arizona", 7: "Stadium"}


def gfx_dir(dat_dir, n, colours=256):
    return os.path.join(dat_dir, "MAP%d%d" % (n, 1 if colours == 256 else 2))


def load_track(dat_dir, n, hi=True, colours=256):
    g = gfx_dir(dat_dir, n, colours)
    tag = "H" if hi else "L"
    objects = rally3d.parse_unr(open(os.path.join(g, "MAP%d%s.UNR" % (n, tag)), "rb").read())
    inst_all, centres, walls, refs = rmap.parse(open(os.path.join(g, "MAP%d%s.MMP" % (n, tag)), "rb").read())
    inst, seen = [], set()
    for i in inst_all:
        if not (0 <= i.obj < len(objects)) or i.raw[8] != -1 or i.raw[1] not in (0, 1):
            continue
        key = (i.obj, i.x, i.y, i.z, i.angle)
        if key in seen:
            continue
        seen.add(key)
        inst.append(i)
    return objects, inst


def coincidence(objects, inst, units, sign, q=16):
    owners = defaultdict(set)
    for k, i in enumerate(inst):
        if not objects[i.obj].lods[0]:
            continue
        for m in objects[i.obj].lods[0]:
            for v in m.vertices:
                p = scrtrack.transform((v[0] + m.position[0], v[1] + m.position[1], v[2] + m.position[2]), i, units, sign)
                owners[(round(p[0] / q), round(p[1] / q), round(p[2] / q))].add(k)
    return sum(1 for s in owners.values() if len(s) > 1)


def main():
    dat, n = sys.argv[1], int(sys.argv[2])
    objects, inst = load_track(dat, n, hi="--low" not in sys.argv)
    print("MAP%d (%s): %d objects, %d instances (%d road, %d scenery)" % (
        n, NAMES.get(n, "?"), len(objects), len(inst), sum(1 for i in inst if i.raw[1] == 1),
        sum(1 for i in inst if i.raw[1] == 0)))
    blocks = [len(o.lods[0]) for o in objects]
    print("  blocks per object: max %d, objects with >1 block %d" % (max(blocks), sum(1 for b in blocks if b > 1)))
    moved = sum(1 for o in objects for m in o.lods[0] if tuple(m.position) != (0, 0, 0))
    print("  blocks with a non-zero position: %d" % moved)
    if "--check" in sys.argv:
        for units in (2048, 4096):
            for sign in (1, -1):
                print("  angle units %d sign %+d: %d shared vertex positions" % (
                    units, sign, coincidence(objects, inst, units, sign)))


if __name__ == "__main__":
    main()
