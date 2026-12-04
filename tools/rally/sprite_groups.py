"""Placements of sprite objects whose names contain a substring (e.g. 'gtree'): do the parts of a
composite plant share one anchor? Prints anchors grouped by (x, z) and each part's vertical
extent around its anchor.

    python -I tools\\rally\\sprite_groups.py DAT_DIR N SUBSTRING
"""

import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

import rtrack  # noqa: E402


def main():
    dat, n, sub = sys.argv[1], int(sys.argv[2]), sys.argv[3].lower()
    objects, inst = rtrack.load_track(dat, n)
    groups = collections.defaultdict(list)
    for i in inst:
        b = objects[i.obj].lods[0]
        if b and sub in b[0].name.lower():
            ys = [v[1] for v in b[0].vertices]
            groups[(i.x // 64, i.z // 64)].append((b[0].name, i.y, i.angle, min(ys), max(ys)))
    sizes = collections.Counter(len(g) for g in groups.values())
    print("%d anchors; parts per anchor: %s" % (len(groups), dict(sizes)))
    for k, g in list(groups.items())[:4]:
        print(k, sorted(g))


if __name__ == "__main__":
    main()
