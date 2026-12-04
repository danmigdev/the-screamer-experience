"""Screamer spline files (*.SPL inside DATA/MAPn.DAT), loader sub_01AF70.

File = sequence of splines until EOF:
    u32 count, u32 start_node
    count x 56-byte records (14 x i32):
        [0]  type/flag      [1..3] P  = (x, z, y)   (+0x04)
        [4]  next node index (+0x10): nodes are a linked list, file order is not the
             driving order; hold time for cameras (CAM)
        [5..7]  H_in  = (x, z, y) (+0x14)    [8..10] H_out = (x, z, y) (+0x20)
        [11..13] unused
P is the midpoint of the two handles. The game's curve is a uniform quadratic B-spline over
the handle sequence H_in_0, H_out_0, H_in_1, H_out_1, ... (two pieces per node), so it passes
through every P. Start nodes of the opponent splines (OPP) are the starting grid.
(Linked order and node layout verified against the road surface; the B-spline form and the
start node are documented by OpenScreamer, https://github.com/ItsDanik/openscreamer.)

    tools\\.venv\\Scripts\\python tools\\scrspl.py work\\extract\\MAP1\\MAP1OPP.SPL
"""

import struct
import sys
from dataclasses import dataclass


@dataclass
class SplinePoint:
    kind: int
    p: tuple      # (x, y, z) world units, y as stored
    value: int    # next node index
    h_in: tuple
    h_out: tuple


@dataclass
class Spline:
    start_node: int
    points: list


def parse(data: bytes):
    splines, pos = [], 0
    while pos + 8 <= len(data):
        n, start = struct.unpack_from("<2i", data, pos)
        pos += 8
        if n <= 0 or pos + n * 56 > len(data):
            break
        pts = []
        for k in range(n):
            r = struct.unpack_from("<14i", data, pos + k * 56)
            pts.append(SplinePoint(r[0], (r[1], r[3], r[2]), r[4], (r[5], r[7], r[6]), (r[8], r[10], r[9])))
        pos += n * 56
        splines.append(Spline(start, pts))
    return splines


def linked_order(spline: Spline):
    """Follows the next-node links from the start node. Returns the nodes in driving order,
    or the file order when the links do not form a single loop over all nodes."""
    pts = spline.points
    first = spline.start_node if 0 <= spline.start_node < len(pts) else 0
    order, seen, k = [], set(), first
    while 0 <= k < len(pts) and k not in seen:
        seen.add(k)
        order.append(pts[k])
        k = pts[k].value
    if len(order) == len(pts) and k == first:
        return order
    return list(pts)


def bspline2(a, b, c, t):
    """Uniform quadratic B-spline piece: from mid(a, b) to mid(b, c)."""
    w0 = 0.5 * (1.0 - t) ** 2
    w1 = 0.5 + t * (1.0 - t)
    w2 = 0.5 * t * t
    return tuple(w0 * a[i] + w1 * b[i] + w2 * c[i] for i in range(3))


def sample(spline: Spline, steps=16):
    """Samples the closed curve (world units), starting at the start node's point."""
    nodes = linked_order(spline)
    ctrl = []
    for n in nodes:
        ctrl += [n.h_in, n.h_out]
    m = len(ctrl)
    out = []
    # Piece j runs from mid(ctrl[j], ctrl[j+1]) to mid(ctrl[j+1], ctrl[j+2]); starting at
    # j = 0 begins at mid(H_in_0, H_out_0) = P of the start node.
    for j in range(m):
        a, b, c = ctrl[j], ctrl[(j + 1) % m], ctrl[(j + 2) % m]
        for s in range(steps):
            out.append(bspline2(a, b, c, s / steps))
    return out


def main():
    data = open(sys.argv[1], "rb").read()
    for i, s in enumerate(parse(data)):
        print("spline %d: %d nodes, start node %d" % (i, len(s.points), s.start_node))
        for p in s.points[:3]:
            print("   kind %d P %s next %d in %s out %s" % (p.kind, p.p, p.value, p.h_in, p.h_out))


if __name__ == "__main__":
    main()
