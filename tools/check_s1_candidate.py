"""Run a private headless S1 receipt matrix. Progression is checked separately.

The default 16-second smoke run preserves its full physics trace. --full instead
runs three laps with nine rivals, verifies the finish, body and complete replay,
and retains small text logs. A checkpoint timeout is a failed completion even
when the engine correctly handled the loss and returned success. To test those
entries separately, use --retry-timeouts with the original private directory
and a new --out. This uses difficulty A (B if the original already used A).
Add --retry-inputs DIR to keep each original tier and use local timed controls
(<case>.txt) or automatic follower reference points (<case>.csv) instead.
"""
import argparse
import concurrent.futures
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess


FULL_SECONDS = 1020  # Three laps, the end screen, the entire replay and its question.
COLUMNS = ('layout', 'model', 'gearbox', 'difficulty', 'result', 'trace_sha256')
DETAILS = ('outcome', 'laps', 'total_s', 'best_s', 'position', 'replay_frames',
           'replay_ok', 'body_max_mm', 'body_over', 'exit_code', 'failures')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def cases(receipt, gearbox='all'):
    for number, track in enumerate(receipt['tracks'], 1):
        for index, paint in enumerate(receipt['paint_jobs']):
            # Filter after numbering so split runs use the same difficulties.
            if gearbox == 'all' or paint['automatic'] == (gearbox == 'auto'):
                yield number, track, paint, 'ABCDE+'[index % 6]


def case_fields(case):
    _, track, paint, level = case
    return (track['track'], paint['model'], 'auto' if paint['automatic'] else 'manual',
            'OVERDRIVE' if level == '+' else level)


def case_folder(root, case):
    _, model, gear, _ = case_fields(case)
    return root / f'{case[0]:02}-{model}-{gear}'


def validate(receipt, content, full):
    tracks, paints = receipt['tracks'], receipt['paint_jobs']
    if not tracks or not paints or (full and (len(tracks) != 12 or len(paints) != 13)):
        raise ValueError('Full coverage requires twelve layouts and thirteen paint entries')
    for key in ('track', 'driving_data'):
        names = set()
        for track in tracks:
            name = track[key]
            if (not isinstance(name, str) or Path(name).name != name or '\\' in name
                    or name.casefold() in names or not (content / name).is_file()):
                raise ValueError(f'Invalid, missing or repeated {key} file')
            names.add(name.casefold())
    seen = set()
    for paint in paints:
        model, auto = paint['model'], paint['automatic']
        if type(model) is not int or model < 0 or type(auto) is not bool or (model, auto) in seen:
            raise ValueError('Invalid or repeated paint entry')
        seen.add((model, auto))


def finish(log, driver='autopilot'):
    """Check independent end-of-race evidence, including zero-exit incomplete runs."""
    failures = []
    laps = re.findall(r'\[race\] P10 lap (\d+)/3 at the line: (\d+\.\d+) s', log)
    times = [float(t) for _, t in laps]
    crossing = re.search(r'\[race\] P10 crossed the line the first time at race time (\d+\.\d+) s', log)
    result = re.search(r'\[race\] P10 finished: total (\d+\.\d+) s from the first crossing of the line '
                       r'\(race time (\d+\.\d+) s\), position (\d+), best lap (\d+\.\d+) s', log)
    total, clock, position, best = result.groups() if result else ('', '', '', '')
    outcome = 'TIME_OVER' if '[race] P10 time over:' in log else 'FINISHED' if result else 'INCOMPLETE'
    if outcome != 'FINISHED':
        failures.append(outcome.lower())
    elif (not re.search(rf'\[race\] single player, 3 laps, 10 cars, {re.escape(driver)}\r?$', log, re.M)
          or not crossing
          or [n for n, _ in laps] != ['1', '2', '3'] or min(times) <= 0):
        failures.append('lap_sequence')
    # Each split, the race clock and the reported total round independently.
    elif (abs(sum(times) - float(total)) > 0.02001 or min(times) != float(best)
          or abs(float(clock) - float(crossing[1]) - float(total)) > 0.011
          or not 1 <= int(position) <= 10):
        failures.append('result')
    summary = next((line for line in log.splitlines() if '[s1-race] lights:' in line), '')
    if outcome == 'TIME_OVER':
        if (result or len(laps) >= 3 or '[race] classic checkpoint clock ran out' not in log
                or not re.search(rf'\[race\] P10 time over: stopped at race time [\d.]+ s, {len(laps)} laps done', log)):
            failures.append('checkpoint')
        if '(time over,' not in summary or not summary.endswith('[PASS]'):
            failures.append('end_screen')
        # A loss should offer another race directly, without replaying it.
        if not re.search(r'\[s1-replay\] .*?replay none: 0 recorded frames compared, car places off 0 .*?'
                         r"drawn bodies off 0, every car's drawn pose off in 0 frames; .*?its end not reached", log):
            failures.append('replay')
    elif (f'(finished, position {position},' not in summary or '3 laps at the line' not in summary
          or not summary.endswith('[PASS]') or not re.search(r'up [1-9]\d* frames after', summary)):
        failures.append('end_screen')
    replay = re.search(r'\[s1-replay\] recorded (\d+) frames over (\d+\.\d+) s .*?\(10 cars\): .*?'
                       r'replay from frame (\d+): (\d+) recorded frames compared, car places off 0 .*?'
                       r"drawn bodies off 0, every car's drawn pose off in 0 frames; .*?"
                       r'its end at frame (\d+), PLAY AGAIN\? next', log)
    # A short excerpt can agree with its own comparison count. Require coverage
    # through the finish and the inclusive frame range at the headless 60 Hz.
    frames = int(replay[1]) if replay else 0
    replay_ok = (outcome == 'FINISHED' and frames > 1 and float(replay[2]) >= float(clock)
                 and abs((frames - 1) / 60 - float(replay[2])) <= 0.00501
                 and frames == int(replay[4]) == int(replay[5]) - int(replay[3]) + 1)
    if outcome == 'FINISHED' and not replay_ok:
        failures.append('replay')
    body = re.search(r'Body check: .*?max (\d+\.\d+) mm .*?, (\d+) of ([1-9]\d*) '
                     r'car-frames beyond (\d+) mm \[(PASS|FAIL)\]', log)
    if (not body or body[2] != '0' or body[5] != 'PASS' or float(body[1]) > int(body[4])
            or int(body[3]) < frames * 10):
        failures.append('body')
    details = (outcome, len(laps), total, best, position, frames, int(replay_ok),
               body[1] if body else '', body[2] if body else '')
    return failures, details


def evaluate(case, data, code, full, trace=None, driver='autopilot'):
    _, _, paint, level = case
    model, auto = paint['model'], paint['automatic']
    gear = 'automatic' if auto else 'manual'
    file = 'E' if level == '+' else level
    log = data.decode('utf-8', errors='replace')
    failures = []
    if code != 0:
        failures.append('timeout' if code is None else 'exit')
    if not re.search(rf'driving model: classic S1 \(car model {model}, record \d+, {gear},', log):
        failures.append('entry')
    if f'difficulty file {file}' not in log or ('[s1] Overdrive:' in log) != (level == '+'):
        failures.append('difficulty')
    if '[race] GO:' not in log:
        failures.append('start')
    if full:
        if (not re.search(rf'\[s1\] grid {file}: 9 rivals, player slot 9 drives model {model}\b', log)
                or '[s1] individual pace for 9 opponents' not in log):
            failures.append('grid')
        problems, details = finish(log, driver)
        failures.extend(problems)
    elif not trace or not trace.is_file() or not trace.stat().st_size:
        failures.append('trace')
    row = case_fields(case) + ('FAIL' if failures else 'PASS', digest(trace) if not full and not failures else '')
    return row + details + (code, ','.join(failures)) if full else row


def timeout_cases(source, identity, checks, keep_tier=False):
    """Replay only clean checkpoint losses from a complete, matching first run."""
    if json.loads((source / 'identity.json').read_bytes()) != identity:
        raise ValueError('The engine, content, run parameters or gearbox selection differ')
    with (source / 'matrix.csv').open(encoding='utf-8', newline='') as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(COLUMNS + DETAILS):
            raise ValueError('Expected a full race report')
        rows = list(reader)
    if len(rows) != len(checks) or any(None in row or None in row.values() for row in rows):
        raise ValueError('Incomplete original report')
    retries = []
    for row, case in zip(rows, checks):
        if tuple(row[key] for key in COLUMNS[:4]) != tuple(map(str, case_fields(case))):
            raise ValueError('Original entries or difficulties differ')
        if (row['outcome'], row['failures'], row['exit_code']) != ('TIME_OVER', 'time_over', '0'):
            continue
        data = (case_folder(source, case) / 'run.log').read_bytes()
        if list(row.values()) != list(map(str, evaluate(case, data, 0, True))):
            raise ValueError('The reported timeout does not match its original log')
        retries.append(case if keep_tier else case[:3] + ('B' if case[3] == 'A' else 'A',))
    if not retries:
        raise ValueError('No isolated checkpoint timeout to retry')
    return retries


def retry_inputs(root, checks):
    inputs = {}
    for case in checks:
        stem = case_folder(root, case)
        choices = [stem.with_suffix(suffix) for suffix in ('.txt', '.csv')]
        files = [path for path in choices if path.is_file()]
        if len(files) != 1 or not files[0].stat().st_size:
            raise ValueError(f'Provide one nonempty input file for {stem.name}')
        if files[0].suffix == '.csv' and not case[2]['automatic']:
            raise ValueError(f'Manual shifts require timed controls for {stem.name}')
        inputs[stem.name] = files[0].resolve()
    return inputs


def simulate(exe, content, output, case, full=False, controls=None):
    number, track, paint, level = case
    model, auto = paint['model'], paint['automatic']
    folder = case_folder(output, case)
    folder.mkdir()
    trace = folder / 'physics.ptrc'
    command = [exe, '--track', content / track['track'], '--driving-data', content / track['driving_data'],
               '--s1-race-start', str(number), '--player', '--autopilot', '--player-car', str(model),
               '--music', 'off', '--countdown', '6', '--sim-only', str(FULL_SECONDS if full else 16),
               '--settings', folder / 'settings.json', '--records', folder / 'records.json',
               '--ghost-dir', folder / 'ghosts', '--difficulty', 'E' if level == '+' else level]
    driver = 'autopilot'
    if controls:
        command.remove('--autopilot')
        if controls.suffix == '.csv':
            command.extend(['--test-driver', 'follower', '--test-ref-points', controls])
            driver = 'test driver'
        else:
            command.extend(['--input-script', controls])
            driver = 'input script'
    if full:
        command.extend(['--laps', '3', '--opponents', '9', '--player-slot', '9'])
    else:
        command.extend(['--physics-trace', trace])
    if level == '+':
        command.append('--overdrive')
    if not auto:
        command.append('--s1-manual')
        if full and not controls:
            command.append('--autopilot-shifts')
    try:
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)
        process = subprocess.run(command, cwd=folder, timeout=420 if full else 120, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, creationflags=flags)
        data, code = process.stdout, process.returncode
    except subprocess.TimeoutExpired as exc:
        data, code = (exc.stdout or b'') + b'\nTimed out\n', None
    if data:
        (folder / 'run.log').write_bytes(data)
    return evaluate(case, data, code, full, trace, driver)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--content', type=Path, required=True, help='Local directory containing content.json')
    parser.add_argument('--out', type=Path, required=True, help='New private check directory')
    parser.add_argument('--jobs', type=int, default=2, choices=range(1, 9))
    parser.add_argument('--full', action='store_true', help='Require a three-lap finish and a complete replay')
    parser.add_argument('--retry-timeouts', type=Path, metavar='DIR',
                        help='Repeat only genuine checkpoint losses from this full run on A or B (implies --full)')
    parser.add_argument('--retry-inputs', type=Path, metavar='DIR',
                        help='Use local controls on the original tiers with --retry-timeouts')
    parser.add_argument('--gearbox', choices=('all', 'auto', 'manual'), default='all')
    args = parser.parse_args()
    if args.retry_inputs and not args.retry_timeouts:
        parser.error('--retry-inputs requires --retry-timeouts')
    if args.retry_timeouts:
        args.full = True
    exe, content, output = (p.resolve() for p in (args.exe, args.content, args.out))
    receipt = content / 'content.json'
    try:
        inventory = json.loads(receipt.read_bytes())
        validate(inventory, content, args.full)
        checks = list(cases(inventory, args.gearbox))
        recipe = inventory['recipe']['id']
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(f'Invalid S1 receipt: {exc}')
    if not checks or not exe.is_file() or output.exists():
        parser.error('Supply a local engine, matching entries and a new output directory')
    ids = {'engine': digest(exe), 'receipt': digest(receipt), 'recipe': recipe,
           'run': 'finish' if args.full else 'smoke', 'gearbox': args.gearbox,
           'seconds': FULL_SECONDS if args.full else 16}
    inputs = {}
    if args.retry_timeouts:
        try:
            checks = timeout_cases(args.retry_timeouts, ids, checks, keep_tier=bool(args.retry_inputs))
            if args.retry_inputs:
                inputs = retry_inputs(args.retry_inputs, checks)
                ids['retry_inputs'] = {path.name: digest(path) for path in inputs.values()}
            ids['retry_matrix_sha256'] = digest(args.retry_timeouts / 'matrix.csv')
        except (OSError, ValueError, csv.Error) as exc:
            parser.error(f'Cannot retry timeouts: {exc}')
    output.mkdir(parents=True)
    (output / 'identity.json').write_text(json.dumps(ids, indent=2) + '\n', encoding='utf-8')

    def run(case):
        controls = inputs.get(case_folder(output, case).name)
        return simulate(exe, content, output, case, args.full, controls)

    failures = 0
    with (output / 'matrix.csv').open('w', encoding='utf-8', newline='') as stream:
        report = csv.writer(stream)
        report.writerow(COLUMNS + DETAILS if args.full else COLUMNS)
        stream.flush()
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for i, row in enumerate(pool.map(run, checks), 1):
                report.writerow(row)
                stream.flush()
                if row[4] != 'PASS':
                    failures += 1
                    print('Failed', *row[:4], row[-1], flush=True)
                if i % 12 == 0:
                    print(f'{i}/{len(checks)} complete', flush=True)
    if any(not path.is_file() or ids['retry_inputs'][path.name] != digest(path) for path in inputs.values()):
        print('A retry input changed during the run')
        return 1
    if ids['engine'] != digest(exe) or ids['receipt'] != digest(receipt):
        print('The executable or receipt changed during the run')
        return 1
    print(f'{len(checks)} layout and paint runs, {failures} failed')
    return int(failures != 0)


if __name__ == '__main__':
    raise SystemExit(main())
