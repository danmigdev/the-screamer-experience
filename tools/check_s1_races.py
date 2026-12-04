"""Opt-in six-track S1 AI regression: normal races must not introduce wall contacts."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


def wall_counts(text):
    matches = re.findall(r'Physics:.*?contacts: \d+ car-car impacts, (\d+) car-wall impacts, \d+ car-car and (\d+) car-wall scrapes', text)
    if not matches:
        raise ValueError('Missing final physics/contact summary')
    return tuple(map(int, matches[-1]))


def limit_cpu():
    if os.name == 'nt':
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        kernel.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        handle = kernel.GetCurrentProcess()
        if not kernel.SetPriorityClass(handle, 0x4000) or not kernel.SetProcessAffinityMask(handle, 0xF0):
            raise ctypes.WinError(ctypes.get_last_error())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--tracks', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--maps', nargs='+', choices=[f'MAP{n}' for n in range(1, 7)], default=[f'MAP{n}' for n in range(1, 7)])
    args = parser.parse_args()
    exe, tracks, out = args.exe.resolve(), args.tracks.resolve(), args.out.resolve()
    assets = {name: tracks/(name+'.scrm') for name in args.maps}
    if not exe.is_file() or any(not asset.is_file() for asset in assets.values()):
        parser.error('Runtime and every selected S1 export must exist')
    limit_cpu()
    out.mkdir(parents=True, exist_ok=False)
    report = dict(runtime_sha256=hashlib.sha256(exe.read_bytes()).hexdigest(), seconds=130, runs=[])
    for name, asset in assets.items():
        command = [str(exe), '--track', str(asset), '--sim-only', '130', '--verbose', '--music', 'off']
        log = out/(name+'.log')
        with log.open('x') as output:
            result = subprocess.run(command, cwd=exe.parent, stdout=output, stderr=subprocess.STDOUT, timeout=300)
        row = dict(track=name, exit_code=result.returncode, command=command, status='FAIL')
        with asset.open('rb') as source:
            row['asset_sha256'] = hashlib.file_digest(source, 'sha256').hexdigest()
        try:
            row['wall_impacts'], row['wall_scrapes'] = wall_counts(log.read_text(errors='replace'))
            if result.returncode == 0 and row['wall_impacts'] == row['wall_scrapes'] == 0:
                row['status'] = 'PASS'
        except ValueError as error:
            row['error'] = str(error)
        report['runs'].append(row)
        (out/'results.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({key: value for key, value in row.items() if key != 'command'}), flush=True)
    report['status'] = 'PASS' if all(row['status'] == 'PASS' for row in report['runs']) else 'FAIL'
    (out/'results.json').write_text(json.dumps(report, indent=2)+'\n')
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
