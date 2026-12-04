"""CPU preview of cars seen from above: drawn body outlines (convex hull of the body and wheels,
transformed by the body matrix as drawn), the footprint boxes (chassis frame) and the walls near
them, for a frame of a --physics-trace.

    python topview.py TRACE SCRM OUT.png time:carA[,carB...][:label] [...]
"""
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from scipy.spatial import ConvexHull

import scrm_read as scrm
import ptrace as T

COL = ['#2a78d6', '#eb6834', '#1baf7a', '#6250d6', '#e34948']


def models_of(path):
    m = scrm.load(path, with_paths=False)
    cars = {}
    track = None
    for p in m['parts']:
        if p['kind'] == 0:
            track = scrm.part_tris(m, p)
        else:
            cars.setdefault(p['owner'], []).append(p)
    out = {}
    for k, parts in cars.items():
        body = scrm.part_tris(m, next(p for p in parts if p['kind'] == 1))
        pts = []
        wpts = []
        for p in parts:
            if p['kind'] in (2, 3):
                w = scrm.part_tris(m, p).reshape(-1, 3) + p['offset']
                wpts.append(w)
        wpts = np.vstack(wpts)
        lo, hi = wpts.min(0) - 2.0, wpts.max(0) + 2.0
        inside = np.all((body[..., 0] >= lo[0]) & (body[..., 0] <= hi[0]) & (body[..., 2] >= lo[2]) & (body[..., 2] <= hi[2]), axis=1)
        allp = np.vstack([body[inside].reshape(-1, 3), wpts])
        bx0, bx1 = allp[:, 0].min(), allp[:, 0].max()
        bz0, bz1 = allp[:, 2].min(), allp[:, 2].max()
        out[k] = dict(points=allp, box=(bx0, bx1, bz0, bz1))
    return out, track


def main():
    tr = T.load(sys.argv[1])
    models, track = models_of(sys.argv[2])
    cases = [a.split(':') for a in sys.argv[4:]]
    fig, axes = plt.subplots(1, len(cases), figsize=(6.2 * len(cases), 6.2), squeeze=False)
    tn = np.cross(track[:, 1] - track[:, 0], track[:, 2] - track[:, 0])
    tn /= np.maximum(np.linalg.norm(tn, axis=1, keepdims=True), 1e-9)
    steep = track[np.abs(tn[:, 1]) < 0.6]
    for ax, case in zip(axes[0], cases):
        t = float(case[0])
        cars = [int(c) for c in case[1].split(',')]
        label = case[2] if len(case) > 2 else ''
        f = int(np.argmin(np.abs(tr['t'] - t)))
        g = lambda n, c: float(T.col(tr, n)[f, c])
        centre = np.mean([[g('px', c), g('pz', c)] for c in cars], axis=0)
        ys = np.mean([g('py', c) for c in cars])
        # Walls: steep faces near, from 0.2 m over the road to above the tallest roof, as their xz footprint.
        near = np.all(np.abs(steep[..., [0, 2]] - centre) < 9, axis=(1, 2)) & (steep[..., 1].max(1) > ys + 0.2) & (steep[..., 1].min(1) < ys + 2.5)
        for tri in steep[near]:
            ax.fill(tri[:, 0], tri[:, 2], color='#9a9890', alpha=0.5, lw=0.6, ec='#52514e')
        for i, c in enumerate(cars):
            md = models[c % len(models)]
            B = np.array([[g('b%d%d' % (a, b), c) for b in range(3)] for a in range(4)])
            w = md['points'] @ B[:3] + B[3]
            h = ConvexHull(w[:, [0, 2]])
            hp = w[h.vertices][:, [0, 2]]
            ax.fill(hp[:, 0], hp[:, 1], color=COL[i % len(COL)], alpha=0.35, lw=1.2, ec=COL[i % len(COL)])
            # Footprint box from the chassis frame.
            P = np.array([g('px', c), g('py', c), g('pz', c)])
            R = np.array([g('rx', c), g('ry', c), g('rz', c)])
            F = np.array([g('fx', c), g('fy', c), g('fz', c)])
            x0, x1, z0, z1 = md['box']
            # model -> chassis: x, z negated (cars face -Z)
            corners = [P + R * (-x) + F * (-z) for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1), (x0, z0))]
            corners = np.array(corners)
            ax.plot(corners[:, 0], corners[:, 2], color=COL[i % len(COL)], lw=1.0, ls='--')
            ax.text(P[0], P[2], str(c), ha='center', va='center', fontsize=9, color='#0b0b0b')
            ax.annotate('', xy=(P[0] + F[0] * 2.5, P[2] + F[2] * 2.5), xytext=(P[0], P[2]),
                        arrowprops=dict(arrowstyle='->', color=COL[i % len(COL)]))
        ax.set_aspect('equal')
        ax.set_xlim(centre[0] - 8, centre[0] + 8)
        ax.set_ylim(centre[1] - 8, centre[1] + 8)
        ax.grid(alpha=0.25)
        pens = ' '.join('%d: car %.0f / box %.0f / wall %.0f mm' % (c, g('carPen', c) * 1000, g('boxPen', c) * 1000,
                                                                   g('wallPen', c) * 1000) for c in cars)
        ax.set_title('t %.2f s %s\n%s' % (tr['t'][f], label, pens), fontsize=8)
    fig.tight_layout()
    fig.savefig(sys.argv[3], dpi=90)
    print(sys.argv[3])


if __name__ == '__main__':
    main()
