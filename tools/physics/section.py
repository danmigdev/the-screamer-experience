"""CPU preview of a car's wheels against the road: vertical sections of the track mesh through
each tyre (along the car, in the tyre's plane) and across both axles, with the tyres and the
body outline as drawn (from a --physics-trace).

    python section.py TRACE SCRM OUT.png car:time[:label] [car:time[:label] ...]
"""
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

import scrm_read as scrm
import ptrace as T

_mesh = {}


def track_tris(path):
    if path not in _mesh:
        m = scrm.load(path, with_paths=False)
        tri = None
        cars = {}
        for p in m['parts']:
            if p['kind'] == 0:
                tri = scrm.part_tris(m, p)
            else:
                cars.setdefault(p['owner'], []).append(p)
        models = {}
        for k, parts in cars.items():
            body = next(p for p in parts if p['kind'] == 1)
            tyres = [p for p in parts if p['kind'] == 2]
            models[k] = dict(body=scrm.part_tris(m, body), tyres=[(p, scrm.part_tris(m, p)) for p in tyres])
        _mesh[path] = (tri, models)
    return _mesh[path]


def section(tri, origin, axis, reach=4.0):
    """Segments of the triangles cut by the vertical plane through origin containing the
    horizontal unit axis: returned as (u0, y0, u1, y1) with u along axis."""
    n = np.array([axis[2], 0.0, -axis[0]])
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    r2 = reach + 1.0
    near = (lo[:, 0] < origin[0] + r2) & (hi[:, 0] > origin[0] - r2) & (lo[:, 2] < origin[2] + r2) & (hi[:, 2] > origin[2] - r2)
    t = tri[near]
    d = (t - origin) @ n
    segs = []
    for tr, dd in zip(t, d):
        pts = []
        for i in range(3):
            j = (i + 1) % 3
            if (dd[i] <= 0) != (dd[j] <= 0):
                a = dd[i] / (dd[i] - dd[j])
                pts.append(tr[i] + a * (tr[j] - tr[i]))
        if len(pts) == 2:
            u = [(p - origin) @ axis for p in pts]
            if min(u) < reach and max(u) > -reach:
                segs.append((u[0], pts[0][1], u[1], pts[1][1]))
    return segs


def draw(ax, segs, title):
    for u0, y0, u1, y1 in segs:
        ax.plot([u0, u1], [y0, y1], color='#555', lw=1.2)
    ax.set_title(title, fontsize=8)
    ax.set_aspect('equal')
    ax.grid(alpha=0.25)


def frame(tr, t):
    return int(np.argmin(np.abs(tr['t'] - t)))


def main():
    tr = T.load(sys.argv[1])
    tri, models = track_tris(sys.argv[2])
    out = sys.argv[3]
    cases = [a.split(':') for a in sys.argv[4:]]
    fig, axes = plt.subplots(len(cases), 3, figsize=(15, 3.6 * len(cases)), squeeze=False)
    for row, case in enumerate(cases):
        car, t = int(case[0]), float(case[1])
        label = case[2] if len(case) > 2 else ''
        f = frame(tr, t)
        g = lambda n: float(T.col(tr, n)[f, car])
        B = np.array([[g('b%d%d' % (i, j)) for j in range(3)] for i in range(4)])
        model = models[car % len(models)]
        heading = -B[2] / np.linalg.norm(B[2])  # model z is backwards
        hflat = np.array([heading[0], 0.0, heading[2]])
        hflat /= np.linalg.norm(hflat)
        right = np.array([hflat[2], 0.0, -hflat[0]])
        centres = [np.array([g('t%dx' % i), g('t%dy' % i), g('t%dz' % i)]) for i in range(4)]
        pens = [g('t%dpen' % i) for i in range(4)]
        # Side sections through the left and right tyres (FL/RL, FR/RR), across the axles.
        for col_, (name, pair, axis) in enumerate((('left side', (0, 2), hflat), ('right side', (1, 3), hflat),
                                                   ('across front axle', (0, 1), right))):
            ax = axes[row, col_]
            origin = 0.5 * (centres[pair[0]] + centres[pair[1]])
            draw(ax, section(tri, origin, axis), '%s  car %d  t %.2f s  %s' % (name, car, tr['t'][f], label))
            # Body outline in this section plane: body triangles as drawn, cut by the plane.
            bt = model['body'].reshape(-1, 3)
            bw = bt @ B[:3] + B[3]
            for s_ in section(bw.reshape(-1, 3, 3), origin, axis, reach=5.0):
                ax.plot([s_[0], s_[2]], [s_[1], s_[3]], color='#d08020', lw=0.8)
            for i in pair:
                cu = (centres[i] - origin) @ axis
                r = None
                for p, tt in model['tyres']:
                    off = p['offset']
                    corner = (0 if off[2] < 0 else 2) + (0 if off[0] > 0 else 1)
                    if corner == i:
                        r = np.sqrt(tt[..., 1] ** 2 + tt[..., 2] ** 2).max()
                        x0, x1 = tt[..., 0].min(), tt[..., 0].max()
                if r is None:
                    continue
                if col_ < 2:
                    circ = plt.Circle((cu, centres[i][1]), r, fill=False, color='#1060c0', lw=1.5)
                    ax.add_patch(circ)
                else:
                    ax.add_patch(plt.Rectangle((cu - 0.5 * (x1 - x0), centres[i][1] - r), x1 - x0, 2 * r, fill=False,
                                               color='#1060c0', lw=1.5))
                ax.text(cu, centres[i][1] + r + 0.08, '%+.0f mm' % (pens[i] * 1000), ha='center', fontsize=8,
                        color='#c02020' if pens[i] > 0.005 else '#208020')
            ax.set_xlim(-3.5, 3.5)
            ys = [c[1] for c in centres]
            ax.set_ylim(min(ys) - 1.0, max(ys) + 1.6)
    fig.tight_layout()
    fig.savefig(out, dpi=90)
    print(out)


if __name__ == '__main__':
    main()
