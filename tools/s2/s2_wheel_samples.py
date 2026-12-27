"""Check a local wheel sidecar against its requested headless physics trace.

    python -B -I tools/s2/s2_wheel_samples.py probe.bin --cars 2 --seconds 12

Supply the intended duration and grid size independently of either file.
Use --race-clock for a scripted race with the standard countdown.
"""

import argparse
import json
import math
from pathlib import Path
import re
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from s2.s2_driving_probe import COUNTDOWN, HZ, read_trace


HEADER = b"frame,time_s,car,corner,on,centre_entry,tread_entry\n"
ROW = re.compile(rb"([0-9]+),([0-9.e+-]+),([0-9]+),([0-3]),([01]),(-1|[0-9]{1,3}),(-1|[0-9]{1,3})\n")


def review(trace, *, cars, seconds, race_clock=False):
    if cars < 1 or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("expected a positive grid size and duration")
    frames = int(seconds * HZ) + 1
    fields = [f"t{i}on" for i in range(4)]
    tr, _, _ = read_trace(trace, cars, frames, fields)
    clock = np.arange(frames) / HZ
    if race_clock:
        clock = np.maximum(0, (np.arange(frames) + 1) / HZ - COUNTDOWN)
    if not np.all(np.abs(tr["t"] - clock) <= np.spacing(clock.astype(np.float32))):
        raise ValueError("unexpected physics clock")
    flags = tr["d"][:, :, [tr["idx"][key] for key in fields]]
    expected = frames * cars * 4
    result = dict(frames=frames, cars=cars, rows=0, unsupported=0, missing_centre=0,
                  missing_tread=0, different_entries=0)
    with Path(str(trace) + ".surfaces.csv").open("rb") as stream:
        if stream.readline(160) != HEADER:
            raise ValueError("invalid wheel sample header")
        for frame, stamp in enumerate(tr["t"]):
            for car in range(cars):
                # Models can list their four corners in any order.
                seen = set()
                for _ in range(4):
                    row = ROW.fullmatch(stream.readline(160))
                    if not row:
                        raise ValueError(f"incomplete or invalid wheel sample at frame {frame}, car {car} "
                                         f"after {result['rows']} of {expected} expected rows")
                    index, time, slot, corner, on, centre, tread = row.groups()
                    corner, on, centre, tread = map(int, (corner, on, centre, tread))
                    if int(index) != frame or int(slot) != car or corner in seen or np.float32(time) != stamp:
                        raise ValueError(f"misaligned wheel sample at frame {frame}, car {car}")
                    if flags[frame, car, corner] != on or max(centre, tread) > 254:
                        raise ValueError(f"invalid wheel support or entry at frame {frame}, car {car}")
                    seen.add(corner)
                    result["rows"] += 1
                    result["unsupported"] += 1 - on
                    result["missing_centre"] += centre < 0
                    result["missing_tread"] += tread < 0
                    result["different_entries"] += min(centre, tread) >= 0 and centre != tread
        if stream.read(1):
            raise ValueError(f"extra data after {expected} expected wheel samples")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--cars", type=int, required=True)
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument("--race-clock", action="store_true")
    try:
        result = review(**vars(parser.parse_args(argv)))
    except (OSError, ValueError, OverflowError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
