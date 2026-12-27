"""Reconcile an automatic headless grid's physics log and PTRC recording.

    python -I tools/s2/s2_opponent_probe.py run.log probe.bin --cars 10 \
        --seconds 215 --window-s 10 --min-progress-m 1

The caller supplies a diagnostic limit for the simulator. The report
does not establish original opponent behaviour or classify driving rules.
"""

import argparse
import json
import math
from pathlib import Path
import re
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from physics import ptrace
from s2.s2_driving_probe import HZ, digest, read_trace


def contact_counts(log, cars, samples):
    starts = re.findall(r"Start: (\d+) cars,", log)
    summaries = re.findall(r"Physics: .*?\((\d+) frames, .*?contacts: (\d+) car-car impacts, "
                           r"(\d+) car-wall impacts, (\d+) car-car and (\d+) car-wall scrapes", log)
    if "[error]" in log.lower() or starts != [str(cars)] or len(summaries) != 1:
        raise ValueError("expected one grid and one final physics summary")
    frames, car_hits, wall_hits, car_scrapes, wall_scrapes = map(int, summaries[0])
    if frames != samples:
        raise ValueError("log and trace frame counts differ")
    return dict(car_impacts=car_hits, car_scrapes=car_scrapes, wall_impacts=wall_hits, wall_scrapes=wall_scrapes)


def review(log, trace, *, cars, seconds, window_s, min_progress_m):
    if (cars < 2 or not 0 < window_s <= seconds or not math.isfinite(min_progress_m)
            or min_progress_m <= 0):
        raise ValueError("expected an opponent grid, a valid window and a positive progress limit")
    samples = seconds * HZ + 1
    counts = contact_counts(log.read_text(encoding="utf-8", errors="replace"), cars, samples)
    tr, _, _ = read_trace(trace, cars, samples, ("path", "s", "contacts", "maxClosing"))
    # Automatic grids include the initial pose. Allow one float32 rounding
    # step at each timestamp for the engine's accumulated clock.
    clock = np.arange(samples) / HZ
    if not np.all(np.abs(tr["t"] - clock) <= np.spacing(clock.astype(np.float32))):
        raise ValueError("trace is off the automatic grid clock")
    along = ptrace.col(tr, "s").astype(float)
    if np.any(along[0] != 0) or not np.all(ptrace.col(tr, "path") == np.arange(cars)):
        raise ValueError("expected a fixed racing line per slot starting at zero")

    contacts = ptrace.col(tr, "contacts").astype(float)
    closing = ptrace.col(tr, "maxClosing")
    if (np.any(contacts < 0) or np.any(contacts != np.floor(contacts))
            or np.any(closing < 0) or np.any(closing[contacts == 0] != 0)):
        raise ValueError("invalid contact or closing speed")
    # CarCollision emits both sides of each car pair. The final physics
    # summary counts the pair once. An unmatched event must be a wall.
    walls = counts["wall_impacts"] + counts["wall_scrapes"]
    pairs = counts["car_impacts"] + counts["car_scrapes"]
    total = contacts.sum(axis=1)
    unmatched = np.maximum(total % 2, 2 * contacts.max(axis=1) - total)
    if total.sum() != 2 * pairs + walls or unmatched.sum() > walls:
        raise ValueError("physics totals cannot account for recorded contacts")

    # A single active car makes the strongest closing speed attributable
    # to a wall. Leave the peak type unknown in every mixed frame.
    active = contacts > 0
    isolated = active & (active.sum(axis=1, keepdims=True) == 1)
    span = window_s * HZ
    progress = along[span:] - along[:-span]
    below = progress < min_progress_m
    # Adjacent windows overlap. Count each additional frame only once.
    longest = [0] * cars
    for k, start, end in ptrace.episodes(below):
        longest[k] = max(longest[k], span + int(end - start) - 1)
    rows = []
    for k in range(cars):
        worst = int(np.argmin(progress[:, k]))
        wall = isolated[:, k]
        peak = int(np.argmax(np.where(wall, closing[:, k], -1))) if wall.any() else None
        rows.append(dict(slot=k, progress_m=float(along[-1, k]), min_progress_m=float(progress[worst, k]),
                         window_start_s=worst / HZ, below_limit_windows=int(below[:, k].sum()),
                         longest_below_limit_span_s=longest[k] / HZ,
                         events=int(contacts[:, k].sum()), max_closing_m_s=float(closing[:, k].max()),
                         isolated_wall_events=int(contacts[wall, k].sum()),
                         isolated_peak_s=None if peak is None else peak / HZ,
                         isolated_peak_m_s=None if peak is None else float(closing[peak, k])))
    return dict(scope="automatic grid progress", trace_sha256=digest(trace), log_sha256=digest(log),
                seconds=seconds, samples=samples, window_s=window_s, required_progress_m=min_progress_m,
                contacts=counts, slots=rows, passed=not below.any())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--cars", type=int, required=True)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--window-s", type=int, required=True)
    parser.add_argument("--min-progress-m", type=float, required=True)
    try:
        result = review(**vars(parser.parse_args(argv)))
    except (OSError, ValueError, OverflowError) as error:
        print("Cannot review opponent evidence:", error, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(not result["passed"])


if __name__ == "__main__":
    sys.exit(main())
