"""Numeric checks of a .scrm track (variants and built tracks, see track_variants.py):

    tools\\.venv\\Scripts\\python tools\\track_check.py work\\MAP1_reverse.scrm [...]

- grid: the cars' start points (point 0 of racing lines 0..9): no two overlapping (closer
  than 6 m along and 3.2 m across), all facing the same way, car 0 in front;
- road: share of racing-line points with drivable track surface under them (within 0.6 m
  of the line's height), and the largest gap without road;
- bank: the stored bank (+ = right side lower) against the bank measured on the track
  geometry 2 m left and right of the line, and against the turn direction (a banked corner
  is lower on its inside). Sign errors of mirrored or reversed lines show up here;
- lines: closed, no step longer than 3 m.
Prints one summary line per track (and OK / problems); exit code 1 when a check fails.

Open lines (coast-to-coast legs, tools/route_builder.py) are recognised by their ends being
apart: no closing step; a fork leg's two line sets (left arm, right arm) are all checked;
the grid is checked only where the lines start from one (the first leg).
With --course work\\agent_coast\\legs\\course.txt every leg of the course is checked, and every
seam (a fork arm's end and the next leg's start, the next leg placed by the arm's transform):
line positions, heights, headings and bank across the seam, and the road surface on both
sides of it (centre and both halves), in millimetres.

With --engine EXE --shots DIR every track also runs in the engine (short scripted runs,
1280x720): <name>_grid.png from behind the last car at the start (the whole grid ahead),
<name>_race.png after about two and a half laps (HUD lap counter), <name>_shots.png both
side by side, and the engine log; the summary says whether the followed car completed a lap.
With --laps as well, a race from the grid runs until the followed car completes lap 1 (fixed
1/60 s steps, 640x360, no DLSS): lap time and average speed in the summary, <name>_laps.log.
"""

import argparse
import math
import os
import re
import subprocess
import sys

import numpy as np

from scrm_io import load_scrm
from track_variants import grid_overlaps

MAX_CARS = 10   # the engine drives one car per racing line, at most 10


class Surface:
    """Upward-facing triangles of the track part, bucketed on a 2D grid (metres)."""

    CELL = 4.0

    def __init__(self, s, min_up=0.5, *, collision_floors=False):
        start, count = s.track_range()
        tri = s.indices[start:start + count].reshape(-1, 3)
        P = s.vertices["pos"][tri].astype(np.float64)
        n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        ln = np.linalg.norm(n, axis=1)
        pattern = s.vertices["pattern"][tri[:, 0]] & 0xFF
        # Not the ground fill (feat/glitch-fixes; vertex colour alpha 254 on every corner, bit 14
        # clear), as in the engine's collision world: it is no road, and since its street-level
        # revision it lies within 0.25 m of some roads' sides (a leg's bank read off it: 2-1).
        corner = s.vertices[tri]
        if collision_floors:
            # CollisionWorld accepts support before testing opacity on steep walls.
            # This includes horizontal cutouts such as planks. Exclude spectators
            # and water, and use the same area, incline and ground-fill rules.
            keep = (ln >= 2e-5) & (np.abs(n[:, 1]) >= 0.6 * ln) & (pattern != 9) & (pattern != 11)
            fill = ((corner["pattern"][:, 0] & 0x4000) == 0) & np.all((corner["color"] >> 24) == 254, axis=1)
        else:
            keep = (np.abs(n[:, 1]) / (ln + 1e-12) > min_up) & (pattern != 6)  # no see-through foliage
            fill = np.all(((corner["color"] >> 24) == 254) & ((corner["pattern"] & 0x4000) == 0), axis=1)
        keep &= ~fill
        self.P = P[keep]
        lo = np.floor(self.P[:, :, [0, 2]].min(axis=1) / self.CELL).astype(np.int64)
        hi = np.floor(self.P[:, :, [0, 2]].max(axis=1) / self.CELL).astype(np.int64)
        self.grid = {}
        for t in range(len(self.P)):
            for gx in range(lo[t, 0], hi[t, 0] + 1):
                for gz in range(lo[t, 1], hi[t, 1] + 1):
                    self.grid.setdefault((gx, gz), []).append(t)
        self.grid = {k: np.array(v) for k, v in self.grid.items()}

    def heights(self, x, z):
        ids = self.grid.get((int(math.floor(x / self.CELL)), int(math.floor(z / self.CELL))))
        if ids is None:
            return np.zeros(0)
        P = self.P[ids]
        x0, z0 = P[:, 0, 0], P[:, 0, 2]
        x1, z1 = P[:, 1, 0], P[:, 1, 2]
        x2, z2 = P[:, 2, 0], P[:, 2, 2]
        det = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2)
        ok = np.abs(det) > 1e-12
        det = np.where(ok, det, 1.0)
        l0 = ((z1 - z2) * (x - x2) + (x2 - x1) * (z - z2)) / det
        l1 = ((z2 - z0) * (x - x2) + (x0 - x2) * (z - z2)) / det
        l2 = 1.0 - l0 - l1
        inside = ok & (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        return (l0 * P[:, 0, 1] + l1 * P[:, 1, 1] + l2 * P[:, 2, 1])[inside]

    def height_near(self, x, z, y, tol):
        h = self.heights(x, z)
        if not len(h):
            return None
        h = h[np.abs(h - y) <= tol]
        return float(h[np.argmin(np.abs(h - y))]) if len(h) else None


def headings(p, closed=True):
    if closed:
        d = np.roll(p[:, [0, 2]], -2, axis=0) - p[:, [0, 2]]
        d = np.roll(d, 1, axis=0)
    else:
        n = len(p)
        k = np.arange(n)
        d = p[np.minimum(k + 1, n - 1)][:, [0, 2]] - p[np.maximum(k - 1, 0)][:, [0, 2]]
    return d / (np.linalg.norm(d, axis=1, keepdims=True) + 1e-9)


def curvature(p, half=5, closed=True):
    """Signed curvature (1/m) per point: > 0 turning right (engine convention, LH y up)."""
    h = headings(p, closed)
    if closed:
        a, b = np.roll(h, half, axis=0), np.roll(h, -half, axis=0)
    else:
        k = np.arange(len(h))
        a, b = h[np.maximum(k - half, 0)], h[np.minimum(k + half, len(h) - 1)]
    cross = a[:, 1] * b[:, 0] - a[:, 0] * b[:, 1]   # y of (a x b) for (x, z) vectors in LH space
    dot = (a * b).sum(1)
    return np.arctan2(cross, dot) / (2.0 * half)


def is_open(paths):
    """Open lines (point-to-point legs): the ends of line 0 are far apart."""
    p = paths[0]
    return float(np.linalg.norm(p[-1, :3] - p[0, :3])) > 20.0


def check(path, step=3, exe=None, shots=None, laps=False, *, collision_floors=False):
    s = load_scrm(path)
    problems = []
    cars = min(len(s.paths), MAX_CARS)
    surf = Surface(s, collision_floors=collision_floors)
    open_lines = is_open(s.paths)
    nlines = len(s.paths) if open_lines else cars

    # Grid.
    starts = np.array([p[0, :3] for p in s.paths[:cars]])
    closed = not open_lines
    h0 = headings(s.paths[0], closed)[0]
    facing = [float(headings(p, closed)[0] @ h0) for p in s.paths[:cars]]
    d = np.linalg.norm(starts[:, None, [0, 2]] - starts[None, :, [0, 2]], axis=2) + np.eye(cars) * 1e9
    closest = float(d.min()) if cars > 1 else float("inf")
    along = (starts[:, [0, 2]] - starts[0, [0, 2]]) @ h0
    # An open leg without a grid: every line starts on the seam (side by side, no rows).
    grid = not open_lines or float(along.max() - along.min()) > 5.0
    if min(facing) < 0.8:
        problems.append("grid: a car faces %.0f deg off" % math.degrees(math.acos(max(-1.0, min(facing)))))
    for j, k in (grid_overlaps(s.paths, cars) if grid else []):
        problems.append("grid: cars %d and %d overlap" % (j, k))
    if grid and along.max() > 3.0:  # car 0 in the front row (a side-by-side row is not exactly level)
        problems.append("grid: car %d starts %.1f m ahead of car 0" % (int(along.argmax()), along.max()))

    # Road under the lines, bank.
    on, total, worst_gap = 0, 0, 0.0
    bank_err, bank_n, sign_bad = [], 0, 0
    for p in s.paths[:nlines]:
        hd = headings(p, closed)
        cum = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1))])
        gap_start = None
        for k in range(0, len(p), step):
            x, y, z, b = (float(c) for c in p[k])
            total += 1
            h = surf.height_near(x, z, y, 0.6)
            if h is not None:
                on += 1
                if gap_start is not None:
                    worst_gap = max(worst_gap, cum[k] - gap_start)
                    gap_start = None
            elif gap_start is None:
                gap_start = cum[k]
            # Measured bank: heights 2 m to each side on the same surface.
            rx, rz = hd[k, 1], -hd[k, 0]          # right = up x forward (LH)
            hl = surf.height_near(x - 2 * rx, z - 2 * rz, y, 0.9)
            hr = surf.height_near(x + 2 * rx, z + 2 * rz, y, 0.9)
            if hl is not None and hr is not None:
                meas = math.atan2(hl - hr, 4.0)
                if abs(meas) > math.radians(4.0):
                    bank_n += 1
                    bank_err.append(b - meas)
                    if b * meas < 0 and abs(b) > math.radians(1.0):   # a stored bank of ~0 has no sign
                        sign_bad += 1
        if gap_start is not None:
            worst_gap = max(worst_gap, cum[-1] - gap_start)
    # Turn direction vs bank (only clearly banked corners).
    turn_n, turn_bad = 0, 0
    for p in s.paths[:nlines]:
        kap = curvature(p, closed=closed)
        sel = (np.abs(p[:, 3]) > math.radians(5.0)) & (np.abs(kap) > 0.004)
        turn_n += int(sel.sum())
        turn_bad += int((p[sel, 3] * kap[sel] < 0).sum())
    road_share = on / max(total, 1)
    if road_share < 0.97:
        problems.append("road: only %.1f%% of the line points on the road" % (100 * road_share))
    if worst_gap > 12.0:
        problems.append("road: %.0f m of a line without road under it" % worst_gap)
    if bank_n and sign_bad > 0.1 * bank_n:
        problems.append("bank: sign opposite to the road on %d of %d banked points" % (sign_bad, bank_n))
    if turn_n and turn_bad > 0.15 * turn_n:
        problems.append("bank: lower on the outside of %d of %d banked corner points" % (turn_bad, turn_n))
    lengths, max_step = [], 0.0
    for p in s.paths[:nlines]:
        q = p[:, :3] if open_lines else np.vstack([p[:, :3], p[:1, :3]])
        steps = np.linalg.norm(np.diff(q, axis=0), axis=1)
        lengths.append(float(steps.sum()))
        max_step = max(max_step, float(steps.max()))
    if max_step > 3.0:
        problems.append("lines: a step of %.1f m" % max_step)
    err = np.degrees(np.abs(bank_err)) if bank_err else np.zeros(1)
    name = path.replace("\\", "/").split("/")[-1]
    engine = ""
    if exe:
        t_race, err_msg = engine_shots(path, exe, shots, cars, lengths[0])
        engine = " | engine: %s" % (err_msg or "lap completed (race shot at %d s)" % t_race)
        if err_msg:
            problems.append("engine: " + err_msg)
        if laps:
            lap, err_msg = engine_lap(path, exe, shots, lengths[0])
            engine += "; from the grid: %s" % (err_msg or "lap 1 in %.1f s (%.0f m/s)" % (lap, lengths[0] / lap))
            if err_msg:
                problems.append("engine: " + err_msg)
    kind = ("open, %d set%s" % (nlines // cars, "s" if nlines // cars > 1 else "")) if open_lines else "closed"
    gtxt = "grid: closest %4.1f m, depth %5.1f m" % (closest, -along.min()) if grid else "no grid (seam start)"
    print("%-28s %2d lines (%s) %5.0f..%5.0f m | %s | road %5.1f%%, gap %4.1f m | "
          "bank: %4d measured, median err %4.1f deg, wrong sign %d; corners %d, outside-low %d%s | %s" % (
              name, len(s.paths), kind, min(lengths), max(lengths), gtxt, 100 * road_share, worst_gap,
              bank_n, float(np.median(err)), sign_bad, turn_n, turn_bad, engine,
              "OK" if not problems else "; ".join(problems)))
    return not problems


def _run_engine(exe, scrm, png, extra):
    cmd = [exe, "--track", scrm, "--width", "1280", "--height", "720", "--frames", "20", "--no-vsync",
           "--screenshot", png] + extra
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    lines = [ln for ln in (r.stdout + r.stderr).splitlines() if "[sl]" not in ln and "signed by NVIDIA" not in ln]
    return r.returncode, lines


def engine_shots(scrm, exe, out_dir, cars, length):
    """Grid and race screenshots of a track in the engine. Returns (race time, error)."""
    from PIL import Image
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.join(out_dir, os.path.splitext(os.path.basename(scrm))[0])
    t_race = round(2.5 * length / 35.0)  # cars average 35..50 m/s: two laps or more
    log = []
    for tag, extra in (("grid", ["--time", "0.3", "--follow", str(cars - 1)]), ("race", ["--time", str(t_race)])):
        code, lines = _run_engine(exe, scrm, stem + "_%s.png" % tag, extra)
        log += ["== %s: %s" % (tag, " ".join(extra))] + lines
        if code != 0 or not any("Screenshot saved" in ln for ln in lines):
            _write_lines(stem + "_engine.log", log)
            return t_race, "%s run failed (exit %d)" % (tag, code)
    _write_lines(stem + "_engine.log", log)
    shots = [Image.open(stem + "_%s.png" % t).convert("RGB").resize((640, 360)) for t in ("grid", "race")]
    sheet = Image.new("RGB", (1280, 360))
    for k, im in enumerate(shots):
        sheet.paste(im, (640 * k, 0))
    sheet.save(stem + "_shots.png")
    # The race run jumps straight to t_race: the engine logs the followed car's lap change
    # once; the lap counter on the race screenshot shows how many.
    if not any(re.search(r"Lap \d+ of the followed car", ln) for ln in log):
        return t_race, "no lap completed in %d s" % t_race
    return t_race, None


def engine_lap(scrm, exe, out_dir, length):
    """Races from the grid (fixed 1/60 s steps, small window, no DLSS) until the followed car
    has completed its first lap. Writes <name>_laps.log. Returns (lap time, error)."""
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.join(out_dir, os.path.splitext(os.path.basename(scrm))[0])
    t_max = length / 28.0 + 10.0  # cars average 35..50 m/s
    cmd = [exe, "--track", scrm, "--width", "640", "--height", "360", "--frames", str(int(t_max * 60)),
           "--no-vsync", "--mode", "off"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    lines = [ln for ln in (r.stdout + r.stderr).splitlines() if "[sl]" not in ln and "signed by NVIDIA" not in ln]
    _write_lines(stem + "_laps.log", ["== laps: " + " ".join(cmd[3:])] + lines)
    m = next((re.search(r"Lap 1 of the followed car: ([\d.]+) s", ln) for ln in lines
              if "Lap 1 of the followed car" in ln), None)
    if r.returncode != 0:
        return None, "lap run failed (exit %d)" % r.returncode
    if m is None:
        return None, "no lap completed from the grid in %.0f s" % t_max
    lap = float(m.group(1))
    if not 20.0 <= length / lap <= 80.0:
        return lap, "lap 1 in %.1f s: %.0f m/s on average" % (lap, length / lap)
    return lap, None


def read_course(path):
    """Legs of a course file (tools/route_builder.py): [{index, id, scrm, sets, arms:
    [(arm, child index, 4x4 child-to-leg matrix)]}]."""
    legs, cur = [], None
    base = os.path.dirname(os.path.abspath(path))
    for ln in open(path, encoding="utf-8"):
        t = ln.split()
        if not t or t[0].startswith("#"):
            continue
        if t[0] == "leg":
            cur = {"index": int(t[1]), "id": t[2], "scrm": os.path.join(base, t[6]), "length": float(t[7]),
                   "sets": int(t[9]), "arms": []}
            legs.append(cur)
        elif t[0] == "arm" and cur is not None:
            cur["arms"].append((t[1], int(t[2]), np.array([float(v) for v in t[3:19]]).reshape(4, 4)))
    return legs


def _heading(p, k):
    a, b = (p[k], p[k + 1]) if k == 0 else (p[k - 1], p[k])
    d = b[[0, 2]] - a[[0, 2]]
    return math.atan2(d[1], d[0])


def _surface_half(height, p, d, y0, step=0.25, limit=16.0):
    """Half width (m) of the continuous surface across a point p (xz) along direction d: the
    nearer of the two sides where the surface ends or steps by more than 0.15 m."""
    out = []
    for sign in (-1.0, 1.0):
        prev, x = y0, 0.0
        while x < limit:
            q = x + step
            h = height(p[0] + d[0] * q * sign, p[1] + d[1] * q * sign)
            if h is None or abs(h - prev) > 0.15:
                break
            prev, x = h, q
        out.append(x)
    return min(out)


def check_seams(course):
    """Every fork arm end against the next leg's start (placed by the arm's matrix): racing
    lines (position, height, heading, bank) and the road surface across the seam."""
    legs = read_course(course)
    by_index = {l["index"]: l for l in legs}
    cache = {}

    def get(leg):
        if leg["id"] not in cache:
            s = load_scrm(leg["scrm"])
            cache[leg["id"]] = (s, Surface(s))
        return cache[leg["id"]]
    ok = True
    for leg in legs:
        for k_arm, (arm, child, M) in enumerate(leg["arms"]):
            if child not in by_index:
                continue
            c = by_index[child]
            s_f, surf_f = get(leg)
            s_c, surf_c = get(c)
            dpos = dy = dh = db = 0.0
            for k in range(min(10, len(s_c.paths))):
                pf = s_f.paths[k_arm * 10 + k]
                pc = s_c.paths[k].astype(np.float64)
                q = np.concatenate([pc[:, :3], np.ones((len(pc), 1))], 1) @ M
                e, st = pf[-1, :3].astype(np.float64), q[0, :3]
                dpos = max(dpos, float(np.linalg.norm((e - st)[[0, 2]])))
                dy = max(dy, abs(float(e[1] - st[1])))
                dh = max(dh, abs(math.degrees(math.remainder(_heading(pf, len(pf) - 1) - _heading(q, 0), 2 * math.pi))))
                db = max(db, abs(math.degrees(float(pf[-1, 3] - pc[0, 3]))))
            # Road surface: 5 cm before the seam (leg) and 5 cm after (next leg), across it, at
            # 0, +-0.4 and +-0.8 of the narrower road's continuous surface (at most +-8 m: 24 m
            # roads as before; Screamer 2 / Rally roads are 14.4 m).
            o = np.array([0.0, 0.0, 0.0, 1.0]) @ M
            fwd = np.array([0.0, 0.0, 1.0, 0.0]) @ M
            right = np.array([1.0, 0.0, 0.0, 0.0]) @ M
            inv = np.linalg.inv(M)
            steps = []
            half = min(_surface_half(lambda x, z: surf_c.height_near(x, z, 0.0, 0.3), (0.0, 0.05), (1.0, 0.0), 0.0),
                       _surface_half(lambda x, z: surf_f.height_near(x, z, o[1], 0.3), (o[0] - fwd[0] * 0.05, o[2] - fwd[2] * 0.05),
                                     (right[0], right[2]), o[1]))
            span = min(8.0, 0.8 * half) if half > 0.5 else 8.0
            for off in (-span, -0.5 * span, 0.0, 0.5 * span, span):
                a = o[:3] + right[:3] * off - fwd[:3] * 0.05
                b = o[:3] + right[:3] * off + fwd[:3] * 0.05
                ha = surf_f.height_near(a[0], a[2], o[1], 1.0)
                bl = np.concatenate([b, [1.0]]) @ inv
                hb = surf_c.height_near(bl[0], bl[2], 0.0, 1.0)
                if ha is not None and hb is not None:
                    steps.append(abs(ha - (hb + o[1])))
            road = max(steps) if steps else float("nan")
            bad = dpos > 0.05 or dy > 0.05 or dh > 1.0 or db > 0.5 or not steps or road > 0.02
            ok &= not bad
            print("seam %s %-5s -> %s: lines: position %5.1f mm, height %5.1f mm, heading %.2f deg, bank %.2f deg | "
                  "road surface step %5.1f mm (%d of 5 points) | %s" % (
                      leg["id"], arm, c["id"], dpos * 1000, dy * 1000, dh, db, road * 1000, len(steps),
                      "OK" if not bad else "PROBLEM"))
    return ok


def _write_lines(path, lines):
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scrm", nargs="*")
    ap.add_argument("--course", help="course.txt (tools/route_builder.py): every leg and every seam")
    ap.add_argument("--engine", help="tse.exe: also run every track in the engine")
    ap.add_argument("--shots", default=None, help="screenshot directory (default: next to each track)")
    ap.add_argument("--laps", action="store_true", help="with --engine: also race from the grid until "
                    "the followed car completes lap 1 (lap time in the summary, <name>_laps.log)")
    a = ap.parse_args()
    ok = True
    scrms = list(a.scrm)
    if a.course:
        scrms += [l["scrm"] for l in read_course(a.course)]
    for p in scrms:
        ok &= check(p, exe=a.engine, shots=a.shots or os.path.join(os.path.dirname(p), "shots"), laps=a.laps)
    if a.course:
        ok &= check_seams(a.course)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
