"""Run a private race on loopback via both transports and check the whole grid.

Use --exe with the actual Windows engine, --track with a local .scrm file and
--out with a new private directory. No separate lobby or GUI is required.
Use --impaired to exercise the engine's seeded 8 percent message loss and
60 ms receive delay, followed by host loss and offline AI takeover.
"""
import argparse
import contextlib
import csv
import math
from pathlib import Path
import re
import socket
import subprocess
import sys
import time


def check_trace(trace, players):
    """Return the driving slot on a full grid and seconds continued with AI."""
    slot = None
    offline_at = None
    continued = 0.0
    if not trace.is_file():
        return None, continued
    with trace.open(newline='') as stream:
        for row in csv.DictReader(stream):
            if row['phase'] != '2':
                continue
            clock = float(row['clock'])
            if not math.isfinite(clock) or any(not math.isfinite(float(row[f'{axis}{k}']))
                                               for k in range(players) for axis in 'xyz'):
                return None, 0.0
            local = int(row['local'])
            kinds = [row[f'kind{k}'] for k in range(players)]
            if not 0 <= local < players or kinds[local] != 'L' or (slot is not None and slot != local):
                return None, 0.0
            if kinds.count('R') == players - 1 and clock >= 12:
                # The host sees remote players only in occupied slots. Clients
                # also see remote AI, so check the host AND distinct slots.
                slot = local
            if slot is not None and kinds.count('A') == players - 1:
                if offline_at is None:
                    offline_at = clock
                continued = clock - offline_at
            else:
                offline_at = None
                continued = 0.0
    return slot, continued


def race(exe, track, directory, players, relay, impaired=False):
    directory.mkdir()
    with contextlib.ExitStack() as stack:
        def spawn(name, args):
            stream = stack.enter_context((directory / f'{name}.log').open('wb'))
            process = subprocess.Popen(args, cwd=directory, stdout=stream, stderr=subprocess.STDOUT,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            stack.callback(process.wait)
            stack.callback(process.kill)
            return process

        with socket.socket(type=socket.SOCK_STREAM if relay else socket.SOCK_DGRAM) as probe:
            probe.bind(('127.0.0.1', 0))
            port = str(probe.getsockname()[1])
        endpoint = '127.0.0.1:' + port
        if relay:
            script = Path(__file__).resolve().with_name('race_lobby.py')
            server = spawn('relay', [sys.executable, '-B', script, '--port', port])
            deadline = time.monotonic() + 10
            while b'Lobby listening' not in (directory / 'relay.log').read_bytes():
                if server.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError('Loopback relay did not start')
                time.sleep(.05)
        runs = []
        for i in range(players):
            name = f'p{i}'
            network = ['--match', endpoint + '/grid'] if relay else ['--join' if i else '--host', endpoint]
            seconds = 23 + 2 * (players - i - 1)
            if impaired:
                network.extend(['--net-sim', '8,60'])
                if i == 0:
                    network.append('--net-no-bye')
                else:
                    # The UDP timeout is five seconds. Keep each client alive
                    # past that and check that its race clock resumes.
                    seconds += 12
            cmd = [exe, '--track', track, '--autopilot', '--autostart', str(players),
                   '--sim-only', str(seconds), '--music', 'off',
                   '--trace', name + '.csv', '--settings', name + '.json', '--records', name + '-records.json']
            runs.append(spawn(name, cmd + network))
            if i == 0:
                marker = b'[match] hosting' if relay else b'[net] hosting on UDP'
                deadline = time.monotonic() + 30
                while marker not in (directory / 'p0.log').read_bytes():
                    if runs[0].poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError('Loopback host did not start')
                    time.sleep(.05)
            time.sleep(1.6)
        results = [process.wait(timeout=120) for process in runs]
    success = True
    slots = set()
    for i, status in enumerate(results):
        name = f'p{i}'
        log = (directory / f'{name}.log').read_text(errors='replace')
        check = next((line for line in log.splitlines() if 'Body check:' in line), '')
        slot, continued = check_trace(directory / f'{name}.csv', players)
        slots.add(slot)
        ok = not status and slot is not None and '[PASS]' in check and '[FAIL]' not in log
        if i == 0:
            ok &= slot == 0 and f'countdown started with {players} player(s)' in log
        details = ''
        if impaired:
            rtt = max((float(v) for v in re.findall(r'\brtt ([\d.]+) ms', log)), default=0.0)
            dropped = 'sim dropped some' in log
            ok &= dropped and rtt >= 100
            details = f'max_rtt={rtt:.1f}ms dropped={dropped}'
            if i:
                reason = '[match] lobby connection closed' if relay else '[net] host timed out'
                ok &= reason in log and 'continuing offline with the AI' in log and continued >= 2
                details += f' AI_continuation={continued:.2f}s'
        if not ok:
            success = False
        print(directory.name, name, status, f'slot={slot}', 'passed' if ok else 'incomplete', details, check)
    if slots != set(range(players)):
        print(directory.name, 'incomplete or duplicate driver slots', slots)
        return False
    return success


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--track', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--players', type=int, default=7, choices=range(2, 8))
    parser.add_argument('--impaired', action='store_true', help='simulate loss, latency and host departure')
    args = parser.parse_args()
    exe, track, output = (p.resolve() for p in (args.exe, args.track, args.out))
    if not exe.is_file() or not track.is_file():
        parser.error('Supply the Windows executable and a generated track.')
    output.mkdir(parents=True)
    results = [race(exe, track, output / mode, args.players, mode == 'online', args.impaired)
               for mode in ('lan', 'online')]
    return int(not all(results))


if __name__ == '__main__':
    raise SystemExit(main())
