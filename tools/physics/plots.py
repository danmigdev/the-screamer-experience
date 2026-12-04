"""Before / after charts of the glitch measurements (stats2.json of two traced run folders).

    python plots.py BEFORE_DIR AFTER_DIR OUT_DIR
"""
import json
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

import ptrace as T

SURFACE = '#fcfcfb'
INK = '#0b0b0b'
INK2 = '#52514e'
GRID = '#e4e3df'
BEFORE = '#eb6834'  # categorical slot 2 (orange)
AFTER = '#2a78d6'   # categorical slot 1 (blue)
MAPS = ['MAP1', 'MAP2', 'MAP3', 'MAP4', 'MAP5', 'MAP6', 'crash']


def style(ax):
    ax.set_facecolor(SURFACE)
    for s in ('top', 'right'):
        ax.spines[s].set_visible(False)
    for s in ('left', 'bottom'):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=8)
    ax.yaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)


def bars(ax, before, after, title, unit, log=False):
    x = np.arange(len(MAPS))
    w = 0.38
    b = [before.get(m, np.nan) for m in MAPS]
    a = [after.get(m, np.nan) for m in MAPS]
    ax.bar(x - w / 2 - 0.01, b, w, color=BEFORE, label='before (round 1)', edgecolor=SURFACE, linewidth=1)
    ax.bar(x + w / 2 + 0.01, a, w, color=AFTER, label='after (round 2)', edgecolor=SURFACE, linewidth=1)
    for xi, v in zip(x, a):
        if np.isfinite(v):
            ax.text(xi + w / 2, v, ('%.3g' % v), ha='center', va='bottom', fontsize=6.5, color=INK2)
    ax.set_xticks(x, MAPS)
    ax.set_title(title, fontsize=9, color=INK, loc='left')
    ax.set_ylabel(unit, fontsize=8, color=INK2)
    if log:
        ax.set_yscale('symlog', linthresh=1)
    style(ax)


def main():
    bdir, adir, out = sys.argv[1], sys.argv[2], sys.argv[3]
    sb = json.load(open(os.path.join(bdir, 'stats2.json')))
    sa = json.load(open(os.path.join(adir, 'stats2.json')))
    get = lambda st, k: {m: st[m][k] for m in st}
    panels = [
        ('wheel_pen_p99_mm', 'Tyre into the road, 99th percentile', 'mm', True),
        ('wheel_pen_max_mm', 'Tyre into the road, worst', 'mm', True),
        ('car_pen_max_mm', 'Car into car (drawn bodies), worst', 'mm', False),
        ('snap_pos_over2cm', 'One-frame position snaps over 2 cm', 'frames (all cars)', True),
        ('jitter_height_zigzag_per_car_min', 'Height shake (zig-zag > 3 mm)', 'per car-minute', False),
        ('jitter_roll_zigzag_per_car_min', 'Roll shake (zig-zag > 0.15 deg)', 'per car-minute', False),
        ('jitter_yaw_zigzag_per_car_min', 'Yaw shake (zig-zag > 0.15 deg)', 'per car-minute', False),
        ('acc_over30g_frames', 'Sideways kicks over 30 g', 'frames (all cars)', True),
    ]
    fig, axes = plt.subplots(4, 2, figsize=(12, 12.5), facecolor=SURFACE)
    for ax, (k, title, unit, log) in zip(axes.ravel(), panels):
        bars(ax, get(sb, k), get(sa, k), title, unit, log)
    axes[0, 0].legend(fontsize=8, frameon=False, labelcolor=INK)
    fig.suptitle('Physics glitches before / after, headless 3-lap races (10 cars) and --crash-test', fontsize=11,
                 color=INK, x=0.01, ha='left')
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    p = os.path.join(out, 'glitches_before_after.png')
    fig.savefig(p, dpi=100, facecolor=SURFACE)
    print(p)

    # Tyre penetration over a race: the worst car of MAP5 (banked curve without bank data).
    tb = T.load(os.path.join(bdir, 'MAP5.trc'))
    ta = T.load(os.path.join(adir, 'MAP5.trc'))
    pb = np.stack([T.col(tb, 't%dpen' % i) for i in range(4)], -1).max(-1)
    pa = np.stack([T.col(ta, 't%dpen' % i) for i in range(4)], -1).max(-1)
    car = int(np.argmax(pb.max(0)))
    fig, ax = plt.subplots(figsize=(12, 3.6), facecolor=SURFACE)
    ax.plot(tb['t'], pb[:, car] * 1000, color=BEFORE, lw=1.2, label='before')
    ax.plot(ta['t'], pa[:, car] * 1000, color=AFTER, lw=1.2, label='after')
    ax.set_yscale('symlog', linthresh=10)
    ax.set_xlabel('race time (s)', fontsize=8, color=INK2)
    ax.set_ylabel('deepest tyre point under the road (mm)', fontsize=8, color=INK2)
    ax.set_title('MAP5, car %d: tyres into the asphalt over the race' % car, fontsize=9, color=INK, loc='left')
    ax.legend(fontsize=8, frameon=False)
    style(ax)
    fig.tight_layout()
    p = os.path.join(out, 'map5_tyre_penetration_time.png')
    fig.savefig(p, dpi=100, facecolor=SURFACE)
    print(p)


if __name__ == '__main__':
    main()
