"""Check complete --frame-log CSVs from fixed-length runs, including startup."""
import argparse
import csv
import math
from pathlib import Path
import statistics


def intervals(stream, frames):
    rows = csv.DictReader(stream)
    if rows.fieldnames != ['frame', 'sim_s', 'frame_ms']:
        raise ValueError('expected a --frame-log CSV')
    values = []
    for index, row in enumerate(rows, 1):
        if row['frame'] != str(index) or not row['frame_ms']:
            raise ValueError(f'missing or out-of-order interval {index}')
        ms = float(row['frame_ms'])
        if not math.isfinite(ms) or ms < 0:
            raise ValueError(f'invalid interval {index}')
        values.append(ms)
    if frames < 2 or len(values) != frames - 1:
        raise ValueError(f'expected {frames - 1} intervals, found {len(values)}')
    return values


def stalls(values):
    return [(i, ms) for i, ms in enumerate(values, 1) if ms > 100.0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frames', type=int, required=True, help='same --frames value as the engine')
    parser.add_argument('logs', nargs='+', type=Path)
    args = parser.parse_args()
    failed = False
    for path in args.logs:
        try:
            with path.open(newline='', encoding='utf-8-sig') as stream:
                times = intervals(stream, args.frames)
        except (ValueError, OSError, csv.Error) as error:
            print(f'{path}  FAIL  {error}')
            failed = True
            continue
        slow = stalls(times)
        failed |= bool(slow)
        print(f'{path}  {len(times)} intervals  median {statistics.median(times):.3f} ms  '
              f'p99 {sorted(times)[len(times) * 99 // 100]:.3f} ms  max {max(times):.3f} ms  '
              f'{len(slow)} over 100 ms')
        for index, ms in slow:
            print(f'  frame {index}  {ms:.3f} ms')
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
