r"""Measures gaps between track pieces: from every open edge of an upward-facing polygon
(edges not shared inside its own object), steps outward in the polygon's plane and finds the
distance to the next surface. Gaps of a few millimetres to centimetres show as cracks with
the sky behind them at high resolution.

Usage: gap_probe.py MAP1 [--list N]
"""
import collections
import math
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
import scrtrack  # noqa: E402

UNITS = 256.0
OFFSETS = [0.002, 0.005, 0.01, 0.02, 0.035, 0.05, 0.075, 0.1]  # metres


def polygons(track):
    objects, inst = scrtrack.load_track("work/extract", track)
    out = []
    for ii, i in enumerate(inst):
        if i.obj >= len(objects) or not objects[i.obj].lods[0]:
            continue
        for bi, mesh in enumerate(objects[i.obj].lods[0]):
            bp = mesh.position
            edge_use = collections.Counter()
            for f in mesh.faces:
                n = len(f.indices)
                for k in range(n):
                    a, b = f.indices[k], f.indices[(k + 1) % n]
                    edge_use[(min(a, b), max(a, b))] += 1
            for f in mesh.faces:
                P = [scrtrack.transform((mesh.vertices[v][0] + bp[0], mesh.vertices[v][1] + bp[1],
                                         mesh.vertices[v][2] + bp[2]), i) for v in f.indices]
                P = [(p[0] / UNITS, p[1] / UNITS, p[2] / UNITS) for p in P]
                n = len(P)
                open_edges = [k for k in range(n)
                              if edge_use[(min(f.indices[k], f.indices[(k + 1) % n]),
                                           max(f.indices[k], f.indices[(k + 1) % n]))] == 1]
                out.append((P, open_edges, (ii, bi)))
    return out


def normal(P):
    a, b, c = P[0], P[1], P[2]
    u = [b[k] - a[k] for k in range(3)]
    v = [c[k] - a[k] for k in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    ln = math.sqrt(sum(x * x for x in n)) or 1.0
    return tuple(x / ln for x in n)


def covers(P, x, z, y, tol=0.3):
    """Point (x, z) inside the xz projection of convex polygon P, at a height near y."""
    sgn = 0
    n = len(P)
    for k in range(n):
        a, b = P[k], P[(k + 1) % n]
        c = (b[0] - a[0]) * (z - a[2]) - (b[2] - a[2]) * (x - a[0])
        if abs(c) < 1e-12:
            continue
        s = 1 if c > 0 else -1
        if sgn == 0:
            sgn = s
        elif s != sgn:
            return False
    # height of the plane at (x, z)
    nn = normal(P)
    if abs(nn[1]) < 1e-6:
        return False
    h = P[0][1] - (nn[0] * (x - P[0][0]) + nn[2] * (z - P[0][2])) / nn[1]
    return abs(h - y) < tol


def main():
    track = sys.argv[1]
    listing = int(sys.argv[sys.argv.index("--list") + 1]) if "--list" in sys.argv else 0
    polys = [p for p in polygons(track) if abs(normal(p[0])[1]) > 0.7]
    cell = 2.0
    grid = collections.defaultdict(list)
    for k, (P, _, _) in enumerate(polys):
        for gx in range(int(math.floor(min(p[0] for p in P) / cell)), int(math.floor(max(p[0] for p in P) / cell)) + 1):
            for gz in range(int(math.floor(min(p[2] for p in P) / cell)), int(math.floor(max(p[2] for p in P) / cell)) + 1):
                grid[(gx, gz)].append(k)
    hist = collections.Counter()
    samples = []
    for k, (P, open_edges, owner) in enumerate(polys):
        cx = sum(p[0] for p in P) / len(P)
        cz = sum(p[2] for p in P) / len(P)
        for e in open_edges:
            a, b = P[e], P[(e + 1) % len(P)]
            L = math.hypot(b[0] - a[0], b[2] - a[2])
            if L < 1e-3:
                continue
            nx, nz = (b[2] - a[2]) / L, -(b[0] - a[0]) / L  # perpendicular in xz
            mx, mz = (a[0] + b[0]) / 2, (a[2] + b[2]) / 2
            if nx * (mx - cx) + nz * (mz - cz) < 0:
                nx, nz = -nx, -nz  # outward
            steps = max(1, int(L / 0.25))
            for s in range(steps):
                t = (s + 0.5) / steps
                x, y, z = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
                found = None
                for off in OFFSETS:
                    qx, qz = x + nx * off, z + nz * off
                    for j in grid.get((int(math.floor(qx / cell)), int(math.floor(qz / cell))), ()):
                        if j != k and covers(polys[j][0], qx, qz, y):
                            found = off
                            break
                    if found is not None:
                        break
                key = "border (>10 cm)" if found is None else ("closed" if found <= 0.002 else "gap <=%.1f cm" % (found * 100))
                hist[key] += 1
                if found is not None and found > 0.002:
                    samples.append((found, (x, y, z)))
    total = sum(hist.values())
    print("%s: %d edge samples (25 cm apart) on upward surfaces" % (track, total))
    for key in sorted(hist, key=lambda s: (s[0] != "c", s)):
        print("  %-18s %6d" % (key, hist[key]))
    samples.sort(reverse=True)
    for off, p in samples[:listing]:
        print("  gap %.1f cm at (%.1f, %.1f, %.1f)" % (off * 100, *p))


if __name__ == "__main__":
    main()
