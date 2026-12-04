"""Headless Shadow contact regressions, including model swaps and the bank/step case."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

for name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[name] = '1'
sys.path.insert(0, str(Path(__file__).resolve().parent / 'physics'))
import numpy as np
import ptrace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', required=True, type=Path)
    parser.add_argument('--track', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    args.exe, args.track, args.out = args.exe.resolve(), args.track.resolve(), args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        ctypes.windll.kernel32.SetProcessAffinityMask(ctypes.windll.kernel32.GetCurrentProcess(), 0xF0)
    with args.track.open('rb') as asset:
        digest = hashlib.file_digest(asset, 'sha256').hexdigest()
    cases = [('race', 130, [], [0, 7]), ('rear', 25, ['--crash-test'], [0, 7]),
             ('wall', 25, ['--crash-test', '--player-car', '2'], [2, 9]),
             ('tbone', 25, ['--crash-test', '--player-car', '4'], [4]),
             ('side', 25, ['--crash-test', '--player-car', '5'], [5])]
    result = dict(asset=str(args.track), sha256=digest, runs=[])
    failures = []
    for name, seconds, extra, slots in cases:
        trace = args.out / (name + '.ptrc')
        command = [str(args.exe), '--track', str(args.track), '--sim-only', str(seconds),
                   '--physics-trace', str(trace), '--music', 'off', '--no-damage', '--verbose', *extra]
        if trace.exists():
            raise FileExistsError(f'Use a new output directory to preserve earlier evidence: {trace}')
        with (args.out / (name + '.log')).open('w', encoding='utf-8') as log:
            subprocess.run(command, cwd=args.exe.parent, stdout=log, stderr=subprocess.STDOUT,
                           check=True, timeout=300)
        tr = ptrace.load(trace)
        if not np.isfinite(tr['d']).all() or not np.isfinite(tr['t']).all():
            raise ValueError(f'Non-finite physics samples: {trace}')
        row = dict(name=name, frames=len(tr['t']), shadow={})
        for slot in slots:
            values = tr['d'][:, slot]
            metrics = {field + '_max_mm': float(np.maximum(0, values[:, tr['idx'][field]]).max() * 1000)
                       for field in ('carPen', 'boxPen', 'wallPen', 'wallBox')}
            tyres = np.stack([values[:, tr['idx'][f't{i}pen']] for i in range(4)], axis=1)
            metrics['tyre_max_mm'] = float(np.maximum(0, tyres).max() * 1000)
            metrics['initial_tyre_mm'] = [float(v * 1000) for v in tyres[0]]
            metrics['contact_frames'] = int(np.count_nonzero(values[:, tr['idx']['contacts']]))
            metrics['max_closing_ms'] = float(values[:, tr['idx']['maxClosing']].max())
            row['shadow'][str(slot)] = metrics
            # Float scene coordinates and solver separation margins are not exact arithmetic.
            if any(metrics[f + '_max_mm'] > 2.0 for f in ('carPen', 'boxPen', 'wallPen', 'wallBox')):
                failures.append(f'{name}: slot {slot} body penetration exceeds 2 mm')
            if metrics['tyre_max_mm'] > 2.0:
                failures.append(f'{name}: slot {slot} tread penetration exceeds 2 mm')
            if max(abs(x) for x in metrics['initial_tyre_mm']) > 1.0:
                failures.append(f'{name}: slot {slot} initial tyre position differs by more than 1 mm')
        if name != 'race':
            target = slots[0]
            log_text = (args.out / (name + '.log')).read_text(encoding='utf-8', errors='replace')
            contact = (rf'car {target} .* (?:hits|scrapes) a wall' if name == 'wall' else
                       rf'(?:car {target} .* (?:hits|scrapes) car|car \d+ .* (?:hits|scrapes) car {target}\b)')
            if row['shadow'][str(target)]['contact_frames'] == 0 or re.search(contact, log_text) is None:
                failures.append(f'{name}: intended contact was not exercised')
        result['runs'].append(row)
        result['failures'] = failures
        (args.out / 'contacts.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(row), flush=True)
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
