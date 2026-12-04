"""Road-piece library of a Screamer 2 track for the track builder (tools/track_builder.py):
pieces, their ports (entry / exit), width, length, turn, rise and tilt, and the original
layout as a chain, with track_builder.Library itself.

The builder finds the ports where the original opponent lines cross each piece; the S2
spline cuts corners (see s2_lines.py), so line 0 of the exported track (on the road) is used
instead.

    python -I tools\\s2\\s2_library.py DATDIR MAP1 work\\agent_s2\\tracks\\S2MAP1D.scrm [--night] [--out FILE]
"""

import argparse
import os
import sys
from collections import Counter

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import scrtrack  # noqa: E402
import s2_track  # noqa: E402
import track_builder  # noqa: E402
from scrm_io import load_scrm  # noqa: E402

UNITS = 256.0


def library(datdir, track, scrm, night=False):
    objects, inst = s2_track.load_track(datdir, track, night)
    line = load_scrm(scrm).paths[0][:, [0, 2]].astype(np.float64) * UNITS
    saved = (scrtrack.load_track, track_builder.racing_lines)
    scrtrack.load_track = lambda _d, _t, hi=True: (objects, inst)
    track_builder.racing_lines = lambda _d, _t, spacing=UNITS: [line]
    try:
        return track_builder.Library(datdir, track)
    finally:
        scrtrack.load_track, track_builder.racing_lines = saved


def summary(lib):
    road = [p for p in lib.pieces.values() if p.is_road]
    kinds = Counter()
    for p in road:
        t = abs(p.turn_deg())
        r = abs(p.rise_m())
        k = "straight" if t < 3 else ("gentle curve" if t < 20 else ("curve" if t < 60 else "hairpin / tight"))
        if r > 0.5:
            k += ", climbs" if p.rise_m() > 0 else ", descends"
        kinds[k] += 1
    widths = [p.entry.width() / UNITS for p in road]
    return ("%s: %d road pieces with ports (%d side tiles), chain of %d placements; widths %.0f..%.0f m; %s" % (
        lib.track, len(road), len(lib.pieces) - len(road), len(lib.chain), min(widths) if widths else 0,
        max(widths) if widths else 0, ", ".join("%d %s" % (n, k) for k, n in sorted(kinds.items()))))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("datdir")
    ap.add_argument("track")
    ap.add_argument("scrm")
    ap.add_argument("--night", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    lib = library(a.datdir, a.track.upper(), a.scrm, a.night)
    text = summary(lib) + "\n" + lib.describe()
    print(text if not a.out else summary(lib))
    if a.out:
        open(a.out, "w").write(text + "\n")


if __name__ == "__main__":
    main()
