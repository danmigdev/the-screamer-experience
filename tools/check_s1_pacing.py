"""Check fixed-length --frame-log runs. CSV intervals exclude the first present.

Pair each CSV with --console LOG in the same order and supply --cache cold,
warm or unknown to include the native session timings. Keep different workloads and
cache conditions separate. A first present can show a loading image.
"""
import argparse
from collections import defaultdict
import csv
import math
from pathlib import Path
import re
import statistics

FRAME_MS = 100.0
COLD_PRESENT_MS = 45000.0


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
    return [(i, ms) for i, ms in enumerate(values, 1) if ms > FRAME_MS]


def sessions(stream, frames):
    """Parse the deferred diagnostics from Run in main.cpp, in emission order."""
    starts, waits, slow, cpu = [], [], {}, {}
    end = 0
    pending = False
    kind = None
    for line in stream:
        if line.startswith('[error]'):
            raise ValueError('native log contains an engine error')
        message = line.partition('[info]')[2].strip()
        if message.startswith('Front end: ') and ' session: tse.exe ' in message:
            match = re.match(r'Front end: ([A-Za-z0-9_-]+) session: tse\.exe ', message)
            if not match or kind or pending:
                raise ValueError('incomplete front-end handoff')
            kind = match[1]
        elif message.startswith('Session start to first present'):
            match = re.fullmatch(r'Session start to first present \(frame (\d+)\): (\d+\.\d+) ms', message)
            if not match or pending or int(match[1]) != end or not math.isfinite(float(match[2])):
                raise ValueError('invalid session start or first present')
            starts.append((end, float(match[2]), kind or 'direct'))
            kind = None
            pending = True
        elif message.startswith('Rendered ') and ' frames, final mode ' in message:
            match = re.match(r'Rendered (\d+) frames, final mode ', message)
            if not pending:
                raise ValueError('missing first present, capture console output with --frame-log')
            if not match or not end < int(match[1]) <= frames:
                raise ValueError('unexpected cumulative frame count')
            end = int(match[1])
            pending = False
        elif message.startswith('[s1-menu] the race cars read in '):
            match = re.fullmatch(r'\[s1-menu\] the race cars read in (\d+\.\d+) s '
                                 r'\(waited (\d+\.\d+) s for them at the car row\)', message)
            if not match or not all(math.isfinite(float(v) * 1000) for v in match.groups()):
                raise ValueError('invalid car loading times')
            waits.append(tuple(float(v) * 1000 for v in match.groups()))
        elif message.startswith('Frame stall '):
            match = re.match(r'Frame stall (\d+): (\d+\.\d+) ms \(main thread wall ms:', message)
            if not match or pending or not starts or not 0 < int(match[1]) < end - starts[-1][0]:
                raise ValueError('invalid session stall index')
            frame = starts[-1][0] + int(match[1])
            ms = float(match[2])
            # Tick uses the unrounded elapsed time. A reported stall can print as 100.000.
            if frame in slow or not math.isfinite(ms) or ms < FRAME_MS:
                raise ValueError('invalid or repeated stall')
            slow[frame] = ms
        elif message.startswith('Frame ') and 'whole frame main thread CPU' in message:
            match = re.match(r'Frame (\d+): update wall ms: .*whole frame main thread CPU (-?\d+\.\d+) ms ', message)
            if not match or pending or not starts:
                raise ValueError('invalid stall CPU sample')
            frame = starts[-1][0] + int(match[1])
            ms = float(match[2])
            if frame not in slow or frame in cpu or not math.isfinite(ms) or (ms < 0 and ms != -1):
                raise ValueError('unexpected stall CPU sample')
            cpu[frame] = ms
    if not starts or pending or kind or end != frames or slow.keys() != cpu.keys():
        raise ValueError('incomplete native session diagnostics')
    return starts, waits, slow, cpu


def describe(values):
    return (f'median {statistics.median(values):.3f} ms  '
            f'p99 {sorted(values)[len(values) * 99 // 100]:.3f} ms  max {max(values):.3f} ms')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frames', type=int, required=True, help='same --frames value as the engine')
    parser.add_argument('--console', action='append', type=Path, help='repeat once per CSV, in the same order')
    parser.add_argument('--cache', choices=('cold', 'warm', 'unknown'))
    parser.add_argument('logs', nargs='+', type=Path)
    args = parser.parse_args(argv)
    if bool(args.console) != bool(args.cache) or (args.console and len(args.console) != len(args.logs)):
        parser.error('supply --cache and one --console per CSV together')
    if args.console and any(len(set(p.resolve() for p in paths)) != len(paths) for paths in (args.console, args.logs)):
        parser.error('each repeat needs its own console log and CSV')
    failed = False
    series = defaultdict(list)
    for run, path in enumerate(args.logs):
        try:
            first = 0
            if args.console:
                with args.console[run].open(encoding='utf-8-sig', errors='replace') as stream:
                    starts, waits, reported, cpu = sessions(stream, args.frames)
                first = starts[-1][0]
            # Run opens the CSV in write mode at the end of each session.
            with path.open(newline='', encoding='utf-8-sig') as stream:
                times = intervals(stream, args.frames - first)
            slow = stalls(times)
            if args.console:
                if (any(i + first not in reported for i, _ in slow)
                        or any(times[i - first - 1] != ms for i, ms in reported.items() if i > first)):
                    raise ValueError('final session stalls disagree with the CSV')
                for n, (start, ms, kind) in enumerate(starts):
                    series[f'session {n + 1} {kind} first present'].append(ms)
                    late = n == 0 and args.cache != 'warm' and ms > COLD_PRESENT_MS
                    failed |= late
                    review = ('  REVIEW over 45000 ms, cache unknown' if args.cache == 'unknown'
                              else '  FAIL over 45000 ms cold target')
                    print(f'{path}  {kind} session at frame {start}  first present {ms:.3f} ms'
                          + (review if late else ''))
                for read, wait in waits:
                    series['car read'].append(read)
                    series['car row wait'].append(wait)
                for i, ms in reported.items():
                    cost = 'unavailable' if cpu[i] < 0 else f'{cpu[i]:.3f} ms'
                    print(f'  stall at global frame {i}  {ms:.3f} ms  main thread CPU {cost}')
                failed |= bool(reported)
        except (ValueError, OSError, csv.Error) as error:
            print(f'{path}  FAIL  {error}')
            failed = True
            continue
        failed |= bool(slow)
        scope = 'final session ' if first else ''
        print(f'{path}  {len(times)} {scope}intervals  {describe(times)}  {len(slow)} over 100 ms')
        if not args.console:
            for index, ms in slow:
                print(f'  frame {index}  {ms:.3f} ms')
    for metric, values in series.items():
        print(f'{args.cache}  {metric}  {len(values)} samples  {describe(values)}')
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
