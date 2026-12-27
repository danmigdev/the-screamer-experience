"""Reconcile an installed race run against its independent catalogue, without starting races.

    python -I tools/s2/s2_race_report.py RUN --expected EXPECTED.json
        [--receipts CPU_RECEIPT HD_RECEIPT [--observations CASES.json]]

The summary covers recorded autopilot runs only. It cannot certify original
eligibility, other game modes or the contents of the underlying recordings.
Provide both saved receipt files beside their respective content-index.json
files to audit the recorded model owners. Optional observations describe
explicit variants only. See test_s2_installed_races.py for the input shape.
"""
import argparse
import json
import math
from pathlib import Path
import re
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from s2 import s2_installed_races as races, s2_race_cases


def sha(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def seconds(value):
    return type(value) in (float, int) and value > 0 and math.isfinite(value)


def read_case(path, inputs, key):
    saved = races.read(path)
    row = saved['result']
    if (races.checkpoint(inputs, row) != saved or (row['track'], row['car']) != key
            or type(row['owner']) is not int or not 0 <= row['owner'] <= 15):
        raise ValueError('Changed or misplaced race checkpoint')
    attempts = row['attempts']
    if not isinstance(attempts, list) or not 1 <= len(attempts) <= 2:
        raise ValueError('Missing or unexpected attempt')
    for slot, attempt in enumerate(attempts):
        runs = attempt['races']
        if (type(attempt['slot']) is not int or attempt['slot'] != slot
                or not isinstance(runs, list) or len(runs) != 2):
            raise ValueError('Expected both tiers for the same grid position')
        # A smoke trace has no timed laps, final position or full replay.
        for race in runs:
            if 'error' in race:
                if set(race) != {'error'} or not isinstance(race['error'], str):
                    raise ValueError('Conflicting race outcome')
                continue
            if (not all(sha(race[k]) for k in ('trace', 'final', 'summary'))
                    or type(race['position']) is not int or not 1 <= race['position'] <= 4
                    or not seconds(race['finish']) or not isinstance(race['lap_times'], list)
                    or len(race['lap_times']) != inputs['laps'] or not all(map(seconds, race['lap_times']))
                    or type(race['frames']) is not int or race['frames'] <= 0
                    or type(race['poses']) is not int or race['poses'] != 4 * race['frames']
                    or type(race['peak_mm']) not in (int, float) or not 0 <= race['peak_mm'] <= 250):
                raise ValueError('Incomplete race result')
            # Keep the runner's rounding allowances for printed times and
            # the three-second countdown in its 60 Hz replay frame count.
            if (abs(sum(race['lap_times']) - race['finish']) > (inputs['laps'] + 1) * .006
                    or abs(race['frames'] / 60 - 3 - race['finish']) > .023):
                raise ValueError('Inconsistent finish, lap times or replay duration')
        matched = 'error' not in runs[0] and runs[0] == runs[1]
        if attempt['matched'] is not matched:
            raise ValueError('Inconsistent comparison')
    first = attempts[0]
    won = first['matched'] and first['races'][0]['position'] == 1
    if (len(attempts) == 1) != won or row['passed'] is not all(a['matched'] for a in attempts):
        raise ValueError('Inconsistent retry or pair status')
    return row


def summary(root, expected, receipts=None, observations=None):
    if observations and not receipts:
        raise ValueError('Observations require both receipts')
    inputs = races.read(root / 'inputs.json')
    raw = expected.read_bytes()
    if inputs['expected'] != races.digest(raw):
        raise ValueError('Expected catalogue differs from the original run')
    catalogue = races.coverage.catalogue(json.loads(raw, object_pairs_hook=races.coverage.unique_object))
    keys = sorted(catalogue[2])
    tiers = inputs['tiers']
    if (type(inputs['schema']) is not int or inputs['schema'] != 1
            or inputs['mode'] != 'offline arcade autopilot with three rivals'
            or type(inputs['laps']) is not int or not 1 <= inputs['laps'] <= 5 or not sha(inputs['exe'])
            or not isinstance(inputs['harness'], list) or len(inputs['harness']) != 3
            or not all(map(sha, inputs['harness']))
            or not isinstance(tiers, list) or len(tiers) != 2 or tiers[0]['selection']['tier'] != 'cpu'
            or tiers[1]['selection']['tier'] not in ('offline-hd', 'gpu')
            or any(not sha(t['selection']['id']) or not sha(t['index_sha256']) for t in tiers)):
        raise ValueError('Expected an installed CPU and HD race run')

    paths = [root / str(i) / 'case.json' for i in range(len(keys))]
    if set(root.glob('*/case.json')) - set(paths):
        raise ValueError('Unexpected checkpoint outside the catalogue')
    rows = []
    skipped = rejected = 0
    for path, key in zip(paths, keys):
        if not path.exists():
            skipped += 2
            continue
        try:
            rows.append(read_case(path, inputs, key))
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            rejected += 2

    runs = [r for row in rows for a in row['attempts'] for r in a['races']]
    counts = dict(planned=len(keys) * 2, attempted=len(runs), finished=sum('finish' in r for r in runs),
                  rejected=rejected, skipped=skipped, failed=sum('error' in r for r in runs),
                  failed_pairs=sum(not row['passed'] for row in rows))
    # The runner publishes only after rechecking both active installations.
    # A full set of checkpoints alone does not establish that final check.
    result = root / 'results.json'
    publication = 'absent'
    if result.exists():
        try:
            report = races.read(result)
            publication = 'matched' if report == dict(inputs=inputs, cases=rows, **counts) else 'inconsistent'
        except (OSError, ValueError):
            publication = 'unreadable'
    complete = not (skipped or rejected) and publication == 'matched'
    result = dict(scope='installed autopilot catalogue', inputs=inputs, **counts, publication=publication,
                  planned_pairs=len(keys), recorded_pairs=len(rows), complete=complete,
                  retry_pairs=sum(len(row['attempts']) == 2 for row in rows),
                  nonwinning_pairs=sum(row['passed'] and row['attempts'][-1]['races'][0]['position'] != 1
                                       for row in rows),
                  passed=complete and not counts['failed_pairs'])
    if receipts:
        check = s2_race_cases.reconcile(receipts, tiers, catalogue, rows, observations)
        result.update(receipt_check=check, passed=result['passed'] and check['passed'])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--expected', required=True, type=Path)
    parser.add_argument('--receipts', nargs=2, type=Path, metavar=('CPU', 'HD'))
    parser.add_argument('--observations', type=Path)
    args = parser.parse_args(argv)
    try:
        report = summary(args.run, args.expected, args.receipts, args.observations)
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print('Cannot reconcile installed race evidence:', error, file=sys.stderr)
        return 1
    return int(not report['passed'])


if __name__ == '__main__':
    sys.exit(main())
