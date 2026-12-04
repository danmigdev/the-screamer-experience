"""Reads --physics-trace files and measures the glitches.

    python ptrace.py stats TRACE [TRACE...]     glitch statistics of --physics-trace files (JSON)
"""
import json
import struct
import sys

import numpy as np

STEP = 1.0 / 60.0


def load(path):
    with open(path, 'rb') as f:
        magic, ver, cars, nf, nb = struct.unpack('<5I', f.read(20))
        assert magic == 0x43525450, path
        names = f.read(nb).split(b'\0')[:nf]
        names = [n.decode() for n in names]
        raw = np.frombuffer(f.read(), dtype='<f4')
    rec = 1 + cars * nf
    frames = raw.size // rec
    raw = raw[:frames * rec].reshape(frames, rec)
    t = raw[:, 0].astype(np.float64)
    d = raw[:, 1:].reshape(frames, cars, nf)
    return dict(t=t, d=d, names=names, idx={n: i for i, n in enumerate(names)}, cars=cars)


def col(tr, name):
    return tr['d'][:, :, tr['idx'][name]]


def body_axes(tr):
    """Body position and orientation (yaw, pitch, roll in rad) per frame and car, as drawn."""
    g = lambda n: col(tr, n).astype(np.float64)
    pos = np.stack([g('b30'), g('b31'), g('b32')], -1)
    # Rows: 0 = model x (right, flipped by the facing), 1 = up, 2 = model z (backwards when the
    # nose is -Z). Signs do not matter for differences.
    rz = np.stack([g('b20'), g('b21'), g('b22')], -1)
    rx = np.stack([g('b00'), g('b01'), g('b02')], -1)
    yaw = np.unwrap(np.arctan2(rz[..., 0], rz[..., 2]), axis=0)
    pitch = np.arcsin(np.clip(rz[..., 1] / np.linalg.norm(rz, axis=-1), -1, 1))
    roll = np.arcsin(np.clip(rx[..., 1] / np.linalg.norm(rx, axis=-1), -1, 1))
    return pos, yaw, pitch, roll


def hf(x):
    """High-frequency residual: deviation from the mean of the neighbouring frames (axis 0)."""
    r = np.zeros_like(x)
    r[1:-1] = x[1:-1] - 0.5 * (x[:-2] + x[2:])
    return r


def zigzag(x, thr):
    """Frames where the residual alternates sign with the previous frame, both above thr."""
    r = hf(x)
    z = np.zeros(r.shape, bool)
    z[2:] = (np.abs(r[2:]) > thr) & (np.abs(r[1:-1]) > thr) & (np.sign(r[2:]) != np.sign(r[1:-1]))
    return r, z


def episodes(mask, minlen=1):
    """Runs of True along axis 0 for each column: list of (car, start, end)."""
    out = []
    for c in range(mask.shape[1]):
        m = np.concatenate([[False], mask[:, c], [False]])
        dm = np.diff(m.astype(np.int8))
        starts = np.where(dm == 1)[0]
        ends = np.where(dm == -1)[0]
        for s, e in zip(starts, ends):
            if e - s >= minlen:
                out.append((c, s, e))
    return out


def stats(tr, skip=0.0):
    t = tr['t']
    keep = t >= skip
    cars = tr['cars']
    res = {}
    # Wheels.
    pen = np.stack([col(tr, 't%dpen' % i) for i in range(4)], -1)[keep]      # frames, cars, 4
    step = np.stack([col(tr, 't%dstep' % i) for i in range(4)], -1)[keep]
    ny = np.stack([col(tr, 't%dny' % i) for i in range(4)], -1)[keep]
    ground = np.stack([col(tr, 't%dground' % i) for i in range(4)], -1)[keep]
    bank = col(tr, 'bank')[keep]
    v = col(tr, 'v')[keep]
    p = np.maximum(pen, 0.0).ravel()
    res['wheel_pen_mean_mm'] = float(p.mean() * 1000)
    res['wheel_pen_p95_mm'] = float(np.percentile(p, 95) * 1000)
    res['wheel_pen_p99_mm'] = float(np.percentile(p, 99) * 1000)
    res['wheel_pen_max_mm'] = float(p.max() * 1000)
    res['wheel_pen_over5mm_pct'] = float((p > 0.005).mean() * 100)
    res['wheel_pen_over20mm_pct'] = float((p > 0.02).mean() * 100)
    # Where: banking, steps under the tread (kerbs, seams, bumps), twisted ground (crown), flat.
    twist = (ground[..., 0] - ground[..., 1]) - (ground[..., 2] - ground[..., 3])
    twist = np.repeat(np.abs(twist)[..., None], 4, -1)
    banked = (np.abs(np.repeat(bank[..., None], 4, -1)) > 0.05) | (ny < 0.985)
    stepped = ~banked & (step > 0.02)
    crowned = ~banked & ~stepped & (twist > 0.02)
    flat = ~banked & ~stepped & ~crowned
    where = {}
    for name, m in (('banked', banked), ('kerb_step', stepped), ('crown_twist', crowned), ('flat', flat)):
        q = np.maximum(pen[m], 0.0)
        where[name] = dict(share_pct=float(m.mean() * 100),
                           mean_mm=float(q.mean() * 1000) if q.size else 0.0,
                           p95_mm=float(np.percentile(q, 95) * 1000) if q.size else 0.0,
                           max_mm=float(q.max() * 1000) if q.size else 0.0)
    res['wheel_where'] = where
    # Wheels in the air (suspension at full droop).
    on = np.stack([col(tr, 't%don' % i) for i in range(4)], -1)[keep]
    res['wheel_air_pct'] = float((on < 0.5).mean() * 100)
    travel = np.stack([col(tr, 't%dtravel' % i) for i in range(4)], -1)[keep]
    res['travel_min_mm'] = float(travel.min() * 1000)
    res['travel_max_mm'] = float(travel.max() * 1000)
    res['travel_std_mm'] = float(travel.std() * 1000)

    # Bodies: car-car and car-wall overlaps.
    minutes = keep.sum() * STEP / 60.0
    for key, name in (('carPen', 'car'), ('boxPen', 'carbox'), ('wallPen', 'wall'), ('wallBox', 'wallbox')):
        x = col(tr, key)[keep]
        res[name + '_pen_max_mm'] = float(x.max() * 1000)
        res[name + '_pen_frames_over10mm'] = int((x > 0.01).sum())
        res[name + '_pen_frames_over50mm'] = int((x > 0.05).sum())
        eps = episodes(x > 0.01)
        res[name + '_pen_episodes'] = len(eps)
        res[name + '_pen_episodes_per_car_min'] = float(len(eps) / max(minutes * cars, 1e-9))
        res[name + '_pen_episode_mean_frames'] = float(np.mean([e - s for _, s, e in eps])) if eps else 0.0
        res[name + '_pen_episode_max_frames'] = int(max([e - s for _, s, e in eps])) if eps else 0

    # Jitter and snapping of the body as drawn.
    pos, yaw, pitch, roll = body_axes(tr)
    pos, yaw, pitch, roll = pos[keep], yaw[keep], pitch[keep], roll[keep]
    moving = v > 1.0
    for name, x, thr in (('height', pos[..., 1], 0.003), ('roll', roll, np.radians(0.15)),
                         ('pitch', pitch, np.radians(0.15)), ('yaw', yaw, np.radians(0.15))):
        r, z = zigzag(x, thr)
        scale = 1000.0 if name == 'height' else np.degrees(1.0)
        res['jitter_%s_rms' % name] = float(np.sqrt(np.mean(r[moving] ** 2)) * scale)
        res['jitter_%s_p99' % name] = float(np.percentile(np.abs(r[moving]), 99) * scale)
        res['jitter_%s_zigzag_per_car_min' % name] = float(z.sum() / max(minutes * cars, 1e-9))
    # Snaps: one-frame position / yaw discontinuities. A jump shows as two opposite second
    # differences in a row (there and back), an impulse (a velocity change) as one: snap =
    # the smaller of two consecutive opposite second differences.
    a2 = np.zeros(pos.shape[:2] + (2,))
    a2[1:-1] = (pos[2:] - 2 * pos[1:-1] + pos[:-2])[..., [0, 2]]
    m0, m1 = np.linalg.norm(a2[:-1], axis=-1), np.linalg.norm(a2[1:], axis=-1)
    opp = (a2[:-1] * a2[1:]).sum(-1) < -0.5 * m0 * m1
    jump = np.zeros(pos.shape[:2])
    jump[:-1] = np.where(opp, np.minimum(m0, m1), 0.0)
    jump[t[keep] < 0.1] = 0.0
    res['snap_pos_max_m'] = float(jump.max())
    res['snap_pos_over2cm'] = int((jump > 0.02).sum())
    res['snap_pos_over5cm'] = int((jump > 0.05).sum())
    res['snap_pos_over15cm'] = int((jump > 0.15).sum())
    y2 = np.zeros_like(yaw)
    y2[1:-1] = yaw[2:] - 2 * yaw[1:-1] + yaw[:-2]
    yj = np.zeros_like(yaw)
    yj[:-1] = np.where(y2[:-1] * y2[1:] < 0, np.minimum(np.abs(y2[:-1]), np.abs(y2[1:])), 0.0)
    yj[t[keep] < 0.1] = 0.0
    res['snap_yaw_max_deg'] = float(np.degrees(yj.max()))
    res['snap_yaw_over1deg'] = int((yj > np.radians(1.0)).sum())
    res['snap_yaw_over3deg'] = int((yj > np.radians(3.0)).sum())
    # Acceleration of the body (2nd difference of xz position): impulses are legitimate, but a
    # pull back to the line shows as sustained sideways acceleration.
    acc = np.zeros(pos.shape[:2])
    acc[1:-1] = np.linalg.norm((pos[2:] - 2 * pos[1:-1] + pos[:-2])[..., [0, 2]], axis=-1) / STEP ** 2
    acc[t[keep] < 0.1] = 0.0
    res['acc_p99_ms2'] = float(np.percentile(acc[moving], 99))
    res['acc_over30g_frames'] = int((acc > 300.0).sum())
    # Crab walking: sideways motion of the body against its heading beyond the drift angle.
    vel = np.zeros_like(pos)
    vel[1:] = (pos[1:] - pos[:-1]) / STEP
    hx, hz = -np.sin(yaw), -np.cos(yaw)  # model z axis is backwards: heading = -row 2
    sp = np.hypot(vel[..., 0], vel[..., 2])
    side = vel[..., 0] * hz - vel[..., 2] * hx
    along = vel[..., 0] * hx + vel[..., 2] * hz
    beta = np.arctan2(side, np.maximum(np.abs(along), 1e-3))
    slip = col(tr, 'slip')[keep]
    fast = sp > 8.0
    crab = np.abs(np.abs(beta) - np.abs(slip))
    res['crab_p99_deg'] = float(np.degrees(np.percentile(crab[fast], 99))) if fast.any() else 0.0
    res['crab_over5deg_pct'] = float((crab[fast] > np.radians(5)).mean() * 100) if fast.any() else 0.0
    res['side_speed_p99'] = float(np.percentile(np.abs(side[fast]), 99)) if fast.any() else 0.0
    res['contacts_frames'] = int((col(tr, 'contacts')[keep] > 0).sum())
    return res


def main():
    if sys.argv[1] == 'stats':
        out = {}
        skip = 0.0
        files = sys.argv[2:]
        for f in files:
            out[f] = stats(load(f), skip)
        print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
