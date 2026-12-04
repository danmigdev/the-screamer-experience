r"""Finds z-fighting candidates in an exported .scrm: triangles of the track that lie in the
same plane, face the same way and overlap with a positive area (different objects drawn
over each other, which the original painter's renderer resolved by drawing order).

Usage: zfight_probe.py work\MAP1.scrm [--list N]
"""
import collections
import math
import struct
import sys


def load(path):
    b = open(path, "rb").read()
    assert b[:4] == b"SCRM"
    nv, ni, np_, aw, ah, npaths = struct.unpack_from("<6I", b, 8)
    o = 8 + 24 + 4 + 24
    parts = []
    for _ in range(np_):
        name = b[o:o + 32].split(b"\0")[0].decode()
        s, n, kind, owner = struct.unpack_from("<4I", b, o + 32)
        parts.append((name, s, n, kind))
        o += 64
    verts = [struct.unpack_from("<3f", b, o + 48 * k) for k in range(nv)]
    pattern = [struct.unpack_from("<I", b, o + 48 * k + 36)[0] for k in range(nv)]
    o += 48 * nv
    idx = struct.unpack_from("<%dI" % ni, b, o)
    return parts, verts, pattern, idx


def clip(poly, a, b):
    """Keeps the part of poly left of the directed edge a->b (2D)."""
    out = []
    def side(p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    for k in range(len(poly)):
        p, q = poly[k], poly[(k + 1) % len(poly)]
        sp, sq = side(p), side(q)
        if sp >= 0:
            out.append(p)
        if (sp >= 0) != (sq >= 0):
            t = sp / (sp - sq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def area(poly):
    return 0.5 * sum(poly[k][0] * poly[(k + 1) % len(poly)][1] - poly[(k + 1) % len(poly)][0] * poly[k][1]
                     for k in range(len(poly)))


def overlap(t1, t2):
    if area(t1) < 0:
        t1 = t1[::-1]
    poly = list(t2)
    for k in range(3):
        if not poly:
            return 0.0
        poly = clip(poly, t1[k], t1[(k + 1) % 3])
    return abs(area(poly)) if len(poly) >= 3 else 0.0


def main():
    parts, verts, pattern, idx = load(sys.argv[1])
    listing = int(sys.argv[sys.argv.index("--list") + 1]) if "--list" in sys.argv else 0
    kind = 1 if "--cars" in sys.argv else 0
    for part in [p for p in parts if p[3] == kind]:
        report(part, verts, pattern, idx, listing)


def report(track, verts, pattern, idx, listing):
    tris = []
    for t in range(track[1] // 3, (track[1] + track[2]) // 3):
        a, b, c = (verts[idx[3 * t + k]] for k in range(3))
        u = [b[k] - a[k] for k in range(3)]
        v = [c[k] - a[k] for k in range(3)]
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        ln = math.sqrt(sum(x * x for x in n))
        if ln < 1e-6:
            continue
        n = tuple(x / ln for x in n)
        tris.append((t, (a, b, c), n, sum(n[k] * a[k] for k in range(3)), pattern[idx[3 * t]]))
    # Grid on the dominant plane of each triangle, keyed by axis too.
    cell = 4.0 if track[3] == 0 else 0.5
    grid = collections.defaultdict(list)
    for k, (t, p, n, d, pat) in enumerate(tris):
        ax = max(range(3), key=lambda j: abs(n[j]))
        i0, i1 = [j for j in range(3) if j != ax]
        lo0, hi0 = min(q[i0] for q in p), max(q[i0] for q in p)
        lo1, hi1 = min(q[i1] for q in p), max(q[i1] for q in p)
        for g0 in range(int(math.floor(lo0 / cell)), int(math.floor(hi0 / cell)) + 1):
            for g1 in range(int(math.floor(lo1 / cell)), int(math.floor(hi1 / cell)) + 1):
                grid[(ax, g0, g1)].append(k)
    seen = set()
    hits = []
    for (ax, _, _), ks in grid.items():
        i0, i1 = [j for j in range(3) if j != ax]
        for x in range(len(ks)):
            ta = tris[ks[x]]
            for y in range(x + 1, len(ks)):
                tb = tris[ks[y]]
                key = (min(ta[0], tb[0]), max(ta[0], tb[0]))
                if key in seen:
                    continue
                if sum(ta[2][j] * tb[2][j] for j in range(3)) < 0.9995:
                    continue
                # Really coplanar: every vertex of each within 4 mm of the other's plane
                # (tilted planes only meet along a line, which renders cleanly).
                if max(abs(sum(ta[2][j] * q[j] for j in range(3)) - ta[3]) for q in tb[1]) > 0.004 or                    max(abs(sum(tb[2][j] * q[j] for j in range(3)) - tb[3]) for q in ta[1]) > 0.004:
                    continue
                seen.add(key)
                a2 = [(q[i0], q[i1]) for q in ta[1]]
                b2 = [(q[i0], q[i1]) for q in tb[1]]
                ov = overlap(a2, b2)
                if ov > 1e-4:
                    hits.append((ov, ta, tb))
    hits.sort(key=lambda h: -h[0])
    total = sum(h[0] for h in hits)
    # Pairs with different depth layers (pattern bits 8..15) are resolved by the depth bias.
    open_hits = [h for h in hits if (h[1][4] >> 8) == (h[2][4] >> 8)]
    print("%s %s: %d triangles, %d overlapping coplanar pairs (%.2f m^2), unresolved %d (%.4f m^2)"
          % (sys.argv[1], track[0], len(tris), len(hits), total, len(open_hits), sum(h[0] for h in open_hits)))
    hits = open_hits
    for ov, ta, tb in hits[:listing]:
        c = [sum(q[j] for q in ta[1]) / 3 for j in range(3)]
        print("  %.2f m^2 at (%.1f, %.1f, %.1f) n=(%.2f,%.2f,%.2f) tri %d/%d pattern %d/%d"
              % (ov, *c, *ta[2], ta[0], tb[0], ta[4], tb[4]))


if __name__ == "__main__":
    main()
