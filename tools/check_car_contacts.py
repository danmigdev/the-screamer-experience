"""Headless contact regressions for one car, including model swaps and the bank/step case."""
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import car_identity
from hole_finder import Scrm
from physics import ptrace


def scenarios(model):
    """Put the chosen model into the same five roles as the original Shadow commands."""
    for name, target in [('race', 0), ('rear', 0), ('wall', 2), ('tbone', 4), ('side', 5)]:
        extra = [] if name == 'race' else ['--crash-test']
        # --player-car swaps a model with zero. Other pairs require an explicit crash-test slot.
        if model and target:
            extra += ['--player-car', str(model), '--crash-test-slot', str(target)]
        elif model or target:
            extra += ['--player-car', str(model or target)]
        yield name, 130 if name == 'race' else 25, extra, target


def main(argv=None, *, shadow=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    if shadow:
        parser.add_argument('--track', dest='file', required=True, type=Path)
        parser.set_defaults(slot=0)
    else:
        parser.add_argument('file', type=Path)
        car_identity.add_arguments(parser)
    args = parser.parse_args(argv)
    args.exe, args.file, args.out = args.exe.resolve(), args.file.resolve(), args.out.resolve()
    if os.name == 'nt':
        # BelowNormal, on cores 4-7 or on the upper cores of a smaller machine (affinity_mask below).
        limit_cpu()
    scene = Scrm(args.file)
    if not shadow:
        car_identity.identify(scene, args)
    # The AI grid repeats the model list after the swap. Derive its length
    # from the SCRM owners as ScreamerScene::Load does.
    models = 1 + max(p['owner'] for p in scene.parts if p['kind'] and p['owner'] < 16)
    del scene
    if models <= 5:
        parser.error('the scripted contacts need model slots 0 through 5')
    if not shadow and args.out.exists() and any(args.out.iterdir()):
        parser.error('use a new output directory to preserve earlier evidence')
    args.out.mkdir(parents=True, exist_ok=True)
    with args.file.open('rb') as asset:
        digest = hashlib.file_digest(asset, 'sha256').hexdigest()
    result = dict(asset=str(args.file), sha256=digest, runs=[])
    if not shadow:
        result.update(member=args.member, slot=args.slot)
    key = 'shadow' if shadow else 'slots'
    failures = []
    for name, seconds, extra, target in scenarios(args.slot):
        trace = args.out / (name + '.ptrc')
        command = [str(args.exe), '--track', str(args.file), '--sim-only', str(seconds),
                   '--physics-trace', str(trace), '--music', 'off', '--no-damage', '--verbose', *extra]
        if trace.exists():
            raise FileExistsError(f'Use a new output directory to preserve earlier evidence: {trace}')
        with (args.out / (name + '.log')).open('w', encoding='utf-8') as log:
            subprocess.run(command, cwd=args.exe.parent, stdout=log, stderr=subprocess.STDOUT,
                           check=True, timeout=300)
        tr = ptrace.load(trace)
        if not np.isfinite(tr['d']).all() or not np.isfinite(tr['t']).all():
            raise ValueError(f'Non-finite physics samples: {trace}')
        if tr['cars'] < 7 or not len(tr['t']):
            raise ValueError(f'Empty trace or incomplete crash grid: {trace}')
        row = {'name': name, 'frames': len(tr['t']), key: {}}
        for slot in range(target, tr['cars'], models):
            values = tr['d'][:, slot]
            metrics = {field + '_max_mm': float(np.maximum(0, values[:, tr['idx'][field]]).max() * 1000)
                       for field in ('carPen', 'boxPen', 'wallPen', 'wallBox')}
            tyres = np.stack([values[:, tr['idx'][f't{i}pen']] for i in range(4)], axis=1)
            metrics['tyre_max_mm'] = float(np.maximum(0, tyres).max() * 1000)
            metrics['initial_tyre_mm'] = [float(v * 1000) for v in tyres[0]]
            metrics['contact_frames'] = int(np.count_nonzero(values[:, tr['idx']['contacts']]))
            metrics['max_closing_ms'] = float(values[:, tr['idx']['maxClosing']].max())
            row[key][str(slot)] = metrics
            # Float scene coordinates and solver separation margins are not exact arithmetic.
            if any(metrics[f + '_max_mm'] > 2.0 for f in ('carPen', 'boxPen', 'wallPen', 'wallBox')):
                failures.append(f'{name}: slot {slot} body penetration exceeds 2 mm')
            if metrics['tyre_max_mm'] > 2.0:
                failures.append(f'{name}: slot {slot} tread penetration exceeds 2 mm')
            if max(abs(x) for x in metrics['initial_tyre_mm']) > 1.0:
                failures.append(f'{name}: slot {slot} initial tyre position differs by more than 1 mm')
        if name != 'race':
            log_text = (args.out / (name + '.log')).read_text(encoding='utf-8', errors='replace')
            contact = (rf'car {target} .* (?:hits|scrapes) a wall' if name == 'wall' else
                       rf'(?:car {target} .* (?:hits|scrapes) car|car \d+ .* (?:hits|scrapes) car {target}\b)')
            if row[key][str(target)]['contact_frames'] == 0 or re.search(contact, log_text) is None:
                failures.append(f'{name}: intended contact was not exercised')
        result['runs'].append(row)
        result['failures'] = failures
        (args.out / 'contacts.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(row), flush=True)
    return int(bool(failures))


def affinity_mask(available, preferred=0xF0):
    """The cores of the constrained process (bit n = logical core n), chosen from AVAILABLE, the process's current
    affinity mask: the preferred cores 4-7 it may use; if it may use none of them (a machine with 4 or fewer logical
    cores), the upper half of the available cores, or all of them when only 1 or 2 are available. The same choice as
    tools/s1_generate.py affinity_mask."""
    if available <= 0:
        raise ValueError('No CPU core is available to this process')
    if available & preferred:
        return available & preferred
    cores = [bit for bit in range(available.bit_length()) if available >> bit & 1]
    return available if len(cores) <= 2 else sum(1 << bit for bit in cores[len(cores)//2:])


def limit_cpu():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    kernel.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
    kernel.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    handle = kernel.GetCurrentProcess()
    available, system = ctypes.c_size_t(), ctypes.c_size_t()
    if not kernel.SetPriorityClass(handle, 0x4000) or not kernel.GetProcessAffinityMask(
            handle, ctypes.byref(available), ctypes.byref(system)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.SetProcessAffinityMask(handle, affinity_mask(available.value)):
        raise ctypes.WinError(ctypes.get_last_error())


if __name__ == '__main__':
    raise SystemExit(main())
