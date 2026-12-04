r"""Checks the exported track for cracks: steps just outside every triangle edge of the
upward-facing surfaces that is not shared by another triangle (by position) and tests
whether some other upward triangle covers that point. Uncovered points next to another
surface (within 10 cm) are cracks; the rest are real borders.

Usage: crack_probe.py work\MAP1.scrm [--list N]
"""
import collections
import math
import struct
import sys

sys.path.insert(0, __file__.replace("\\", "/").rsplit("/", 1)[0])
from zfight_probe import load  # noqa: E402


def main():
    parts, verts, pattern, idx = load(sys.argv[1])
    listing = int(sys.argv[sys.argv.index("--list") + 1]) if "--list" in sys.argv else 0
    track = next(p for p in parts if p[3] == 0)
    tris = []
    for t in range(track[1] // 3, (track[1] + track[2]) // 3):
        P = [verts[idx[3 * t + k]] for k in range(3)]
        u = [P[1][k] - P[0][k] for k in range(3)]
        v = [P[2][k] - P[0][k] for k in range(3)]
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        ln = math.sqrt(sum(x * x for x in n))
        if ln < 1e-8 or abs(n[1]) / ln < 0.7 or (pattern[idx[3 * t]] & 0xFF) == 6:
            continue
        tris.append(P)
    key = lambda p: (round(p[0], 3), round(p[1], 3), round(p[2], 3))
    edge_use = collections.Counter()
    for P in tris:
        for k in range(3):
            a, b = key(P[k]), key(P[(k + 1) % 3])
            edge_use[(min(a, b), max(a, b))] += 1
    cell = 2.0
    grid = collections.defaultdict(list)
    for j, P in enumerate(tris):
        for gx in range(int(math.floor(min(p[0] for p in P) / cell)), int(math.floor(max(p[0] for p in P) / cell)) + 1):
            for gz in range(int(math.floor(min(p[2] for p in P) / cell)), int(math.floor(max(p[2] for p in P) / cell)) + 1):
                grid[(gx, gz)].append(j)

    def covered(x, z, y, skip):
        for j in grid.get((int(math.floor(x / cell)), int(math.floor(z / cell))), ()):
            if j == skip:
                continue
            P = tris[j]
            s = []
            for k in range(3):
                a, b = P[k], P[(k + 1) % 3]
                s.append((b[0] - a[0]) * (z - a[2]) - (b[2] - a[2]) * (x - a[0]))
            if not (all(c >= -1e-9 for c in s) or all(c <= 1e-9 for c in s)):
                continue
            # height of the triangle plane at (x, z)
            u = [P[1][k] - P[0][k] for k in range(3)]
            v = [P[2][k] - P[0][k] for k in range(3)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            h = P[0][1] - (n[0] * (x - P[0][0]) + n[2] * (z - P[0][2])) / n[1]
            if abs(h - y) < 0.3:
                return True
        return False

    hist = collections.Counter()
    cracks = []
    for j, P in enumerate(tris):
        cx = sum(p[0] for p in P) / 3
        cz = sum(p[2] for p in P) / 3
        for k in range(3):
            a, b = P[k], P[(k + 1) % 3]
            ka, kb = key(a), key(b)
            if edge_use[(min(ka, kb), max(ka, kb))] > 1:
                continue
            L = math.hypot(b[0] - a[0], b[2] - a[2])
            if L < 1e-3:
                continue
            nx, nz = (b[2] - a[2]) / L, -(b[0] - a[0]) / L
            mx, mz = (a[0] + b[0]) / 2, (a[2] + b[2]) / 2
            if nx * (mx - cx) + nz * (mz - cz) < 0:
                nx, nz = -nx, -nz
            steps = max(1, int(L / 0.25))
            for s in range(steps):
                t = (s + 0.5) / steps
                x, y, z = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
                if covered(x + nx * 0.002, z + nz * 0.002, y, j):
                    hist["covered"] += 1
                elif covered(x + nx * 0.1, z + nz * 0.1, y, j):
                    hist["CRACK"] += 1
                    cracks.append((x, y, z))
                else:
                    hist["border"] += 1
    print("%s: %d upward triangles; open-edge samples: %s" % (sys.argv[1], len(tris), dict(hist)))
    for c in cracks[:listing]:
        print("  crack at (%.2f, %.2f, %.2f)" % c)


if __name__ == "__main__":
    main()
