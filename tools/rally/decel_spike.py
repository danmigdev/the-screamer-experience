"""Where do the sharpest speed changes of a --sim-only run happen? Reads a --physics-trace file
(tools/physics/ptrace.py) and prints the frames with the largest deceleration per car (from the
drawn body's position), with time and place, to match against the contact lines of the sim log.

    python -I tools\\rally\\decel_spike.py TRACE.trc [N]
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(os.path.dirname(HERE), "physics"), HERE]

import numpy as np  # noqa: E402

import ptrace  # noqa: E402


def main():
    tr = ptrace.load(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    pos, yaw, pitch, roll = ptrace.body_axes(tr)
    t = tr["t"]
    dt = np.diff(t)[:, None]
    dt[dt <= 0] = 1.0 / 60.0
    v = np.linalg.norm(np.diff(pos[..., [0, 2]], axis=0), axis=-1) / dt  # (frames-1, cars) m/s
    acc = np.diff(v, axis=0) / dt[1:]
    order = np.dstack(np.unravel_index(np.argsort(acc, axis=None), acc.shape))[0]
    print("fields: %s" % ", ".join(tr["names"][:40]))
    print("largest decelerations (m/s2): frame, time, car, speed before -> after, position")
    for f, c in order[:n]:
        print("  %6d %8.2f s car %d: %7.1f  %5.1f -> %5.1f m/s at (%.1f, %.1f, %.1f)" % (
            f + 1, t[f + 1], c, acc[f, c], v[f, c], v[f + 1, c], *pos[f + 1, c]))
    print("p99.9 |accel| %.1f m/s2" % float(np.percentile(np.abs(acc), 99.9)))


if __name__ == "__main__":
    main()
