"""Lists the parts of a .scrm (track, car bodies, wheels, lamps) with triangle counts per vertex
pattern and their bounds: a quick check of what the exporter wrote.

    python -I tools\\rally\\scrm_parts.py TRACK.scrm [--cars]
"""

import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

import numpy as np  # noqa: E402

from scrm_io import load_scrm  # noqa: E402

KINDS = {0: "track", 1: "body", 2: "tyre", 3: "hub", 4: "lamps", 5: "exhaust"}


def main():
    s = load_scrm(sys.argv[1])
    cars_only = "--cars" in sys.argv
    for name, start, count, kind, owner, offset, radius in s.parts:
        if cars_only and kind == 0:
            continue
        tri = s.indices[start:start + count].reshape(-1, 3)
        v = s.vertices
        pat = v["pattern"][tri[:, 0]]
        P = v["pos"][tri].reshape(-1, 3)
        n = np.cross(v["pos"][tri[:, 1]] - v["pos"][tri[:, 0]], v["pos"][tri[:, 2]] - v["pos"][tri[:, 0]])
        # Outward-facing share: front side (cross product) pointing away from the part's centre.
        c = P.mean(0)
        out = ((v["pos"][tri].mean(1) - c) * n).sum(1) > 0
        hist = collections.Counter(int(p & 0xFF) for p in pat)
        print("%-18s %-6s owner %2d: %6d tris, patterns %s, flags %s, outward %.0f%%, y %.2f..%.2f, z %.2f..%.2f" % (
            name, KINDS.get(kind, kind), owner, len(tri), dict(hist),
            dict(collections.Counter(int(p >> 14) & 3 for p in pat)), 100.0 * out.mean() if len(out) else 0,
            P[:, 1].min() if len(P) else 0, P[:, 1].max() if len(P) else 0, P[:, 2].min() if len(P) else 0,
            P[:, 2].max() if len(P) else 0))


if __name__ == "__main__":
    main()
