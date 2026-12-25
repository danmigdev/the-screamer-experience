"""Headless runs of Screamer 1's replay on generated content (S1-072 increment 6).

The native runtime runs the classic race the S1 pages start (--s1-race-start 1 --countdown 6) without window or GPU
(--sim-only S), records it frame by frame as drawn, and after a finished race's end screen shows it again through the same
flow as the window: the 0.5 s fade-out and 0.1 s black hold, the whole race on the replay posts (every post change a cut and a history reset),
the blinking R, the end screen's lines from the race's end; ENTER in it does nothing, ESC and its last frame open PLAY
AGAIN?. It compares the replay with the race at every recorded frame (the cars' places, their drawn bodies, every car's drawn
pose) and checks the rest itself (an [s1-replay] line and the race's [PASS] line). A kept replay (--s1-replay FILE) plays in a
new process: its LOADING, the replay, its way out (ESC or its end: the picture stops, 0.33 s later the 0.5 s fade). The test
checks the outcomes, compares the two processes' pose logs (--s1-pose-log) row by row, and checks the refusals: a replay of
another version, a damaged or truncated one, one of another grid: refused cleanly (no crash).

The generated content is the user's own and stays local: set TSE_S1_CONTENT to a content folder holding MAP1.scrm,
MAP1_drive.json, MAP1_cameras.json and frontend/ (the local generation's output), and TSE_INSTALL_TEST_EXE to the
candidate tse.exe; otherwise skipped.
"""
import csv
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

EXE = Path(os.environ['TSE_INSTALL_TEST_EXE']).resolve() if os.environ.get('TSE_INSTALL_TEST_EXE') else None
CONTENT = Path(os.environ['TSE_S1_CONTENT']).resolve() if os.environ.get('TSE_S1_CONTENT') else None
STEP = 1 / 60
FLAGS = getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)


def ready():
    return (os.name == 'nt' and EXE and EXE.is_file() and CONTENT and (CONTENT/'MAP1_cameras.json').is_file()
            and (CONTENT/'MAP1_drive.json').is_file() and (CONTENT/'frontend/S1_frontend.json').is_file())


@unittest.skipUnless(ready(), 'Set TSE_INSTALL_TEST_EXE and TSE_S1_CONTENT (generated content with its driving data, '
                              'camera posts and front-end pack)')
class S1ReplayRunTests(unittest.TestCase):
    RACES = {
        # From the back of the grid, one lap: ENTER in the replay (nothing), ESC (PLAY AGAIN?), NO.
        # (session time: LOADING's 1 s, the race's clock -6 s at 1 s; the replay 0.6 s after the end screen's 5 s)
        'esc': ['--autopilot', '--opponents', '9', '--player-slot', '9', '--sim-only', '80', '--s1-race-keys',
                '62:accept,70:pause,72:down,73:accept'],
        # Alone from the pole, one lap: the whole replay to its end, PLAY AGAIN? after it, NO; its file kept for the next runs.
        'end': ['--autopilot', '--opponents', '0', '--sim-only', '112', '--s1-race-keys', '108:down,109:accept'],
        # Out of time (nobody drives): no replay.
        'timeover': ['--opponents', '9', '--player-slot', '9', '--sim-only', '30', '--s1-race-keys', '28.5:accept'],
    }

    @classmethod
    def run_exe(cls, args, name):
        p = subprocess.run([str(EXE), *map(str, args)], capture_output=True, text=True, timeout=1500, creationflags=FLAGS)
        cls.out[name] = (p.returncode, p.stdout + p.stderr)
        return p.returncode

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='tse-s1-replay-test-')
        cls.dir = Path(cls.temp.name)
        cls.out = {}
        base = ['--track', CONTENT/'MAP1.scrm', '--player', '--driving-data', CONTENT/'MAP1_drive.json', '--difficulty', 'B',
                '--countdown', '6', '--s1-race-start', '1', '--s1-front', CONTENT/'frontend/S1_frontend.json', '--laps', '1']
        for name, extra in cls.RACES.items():
            cls.run_exe([*base, *extra, '--s1-race-log', cls.dir/(name + '.csv'), '--s1-replay-out', cls.dir/(name + '.s1rp'),
                         '--s1-pose-log', cls.dir/(name + '_poses.csv')], name)
        # The kept replay of the 'end' race in a new process, to its end and left with ESC.
        kept = ['--track', CONTENT/'MAP1.scrm', '--s1-replay', cls.dir/'end.s1rp', '--opponents', '0', '--player-slot', '0',
                '--s1-race-start', '1', '--s1-front', CONTENT/'frontend/S1_frontend.json']
        cls.run_exe([*kept, '--sim-only', '70', '--s1-pose-log', cls.dir/'kept_poses.csv'], 'kept')
        cls.run_exe([*kept, '--sim-only', '20', '--s1-race-keys', '10:pause'], 'kept_esc')
        # Refusals: copies spoilt in their version, their data, cut short; a replay of another grid.
        good = (cls.dir/'end.s1rp').read_bytes() if (cls.dir/'end.s1rp').is_file() else b''
        cls.spoilt = {}
        if good:
            versions = bytearray(good)
            versions[8] = 9
            data = bytearray(good)
            data[-30] ^= 0x5A
            for name, blob in (('version', bytes(versions)), ('data', bytes(data)), ('short', good[:len(good) // 2]),
                               ('noise', bytes((i * 131 + 7) % 256 for i in range(4096)))):
                path = cls.dir/('spoilt_' + name + '.s1rp')
                path.write_bytes(blob)
                cls.spoilt[name] = cls.run_exe([*[a if a != cls.dir/'end.s1rp' else path for a in kept], '--sim-only', '5'],
                                               'spoilt_' + name)
            grid = [a for a in kept]
            grid[grid.index('--opponents') + 1] = '3'
            cls.spoilt['grid'] = cls.run_exe([*grid, '--sim-only', '5'], 'spoilt_grid')

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def line(self, name, tag):
        code, out = self.out[name]
        return next((l for l in out.splitlines() if tag in l), '')

    def test_races_pass_their_own_checks(self):
        for name in self.RACES:
            code, out = self.out[name]
            self.assertEqual(code, 0, out[-4000:])
            self.assertTrue(self.line(name, '[s1-race] lights:').endswith('[PASS]'), out[-4000:])
        self.assertIn('leaving: menu', self.line('esc', '[s1-race] lights:'))
        self.assertIn('leaving: menu', self.line('end', '[s1-race] lights:'))

    def test_replay_is_the_race_exactly(self):
        for name in ('esc', 'end'):
            line = self.line(name, '[s1-replay] recorded')
            m = re.search(r'(\d+) recorded frames compared, car places off (\d+) \(largest ([0-9.]+) m\), drawn bodies off (\d+), '
                          r"every car's drawn pose off in (\d+) frames", line)
            self.assertTrue(m, line)
            self.assertGreater(int(m.group(1)), 500 if name == 'esc' else 2000, line)
            self.assertEqual((m.group(2), m.group(4), m.group(5)), ('0', '0', '0'), line)
            self.assertEqual(float(m.group(3)), 0.0)

    def test_replay_flow_and_cuts(self):
        rows = list(csv.DictReader((self.dir/'end.csv').open(encoding='utf-8')))
        replay = [i for i, r in enumerate(rows) if r['replay'] in ('2', '3')]   # Playing, Over
        self.assertTrue(replay)
        fade = [i for i, r in enumerate(rows) if r['replay'] == '1']          # the race's fade-out
        black = [i for i in fade if float(rows[i]['replay_level']) == 0.0]
        self.assertAlmostEqual((len(fade) - len(black)) * STEP, 0.5, delta=2 * STEP)
        self.assertEqual(black, list(range(replay[0] - 6, replay[0])))
        self.assertAlmostEqual(len(black) * STEP, 0.1, places=6)
        first = rows[replay[0]]
        self.assertAlmostEqual(float(first['replay_clock']), -6.0 + STEP, delta=2 * STEP)  # from the race's first frame
        self.assertAlmostEqual(float(first['replay_level']), 0.0, delta=0.05)
        # The mark follows the session clock, including the time before playback.
        clocks = {r['race_clock'] for r in (rows[i] for i in replay)}
        self.assertEqual(len(clocks), 1)
        # The final exit row clears the prompt text while playback is still paused.
        # Measure a contiguous playback span so the prompt cannot shorten a blink.
        visible = []
        for i in replay:
            if rows[i]['question']:
                break
            visible.append(rows[i])
        lit = [row['mark_lit'] for row in visible]
        # The CSV rounds the clock. Ignore exact transition boundaries.
        for row in visible:
            half = float(row['session_s']) / 1.28
            if abs(half - round(half)) > 0.0001:
                self.assertEqual(row['mark_lit'], '1' if int(half) % 2 == 0 else '0')
        edges = [k for k in range(1, len(lit)) if lit[k] != lit[k - 1]]
        self.assertGreater(len(edges), 2)
        self.assertTrue(all(abs((b - a) * STEP - 1.28) < 2 * STEP for a, b in zip(edges, edges[1:])), edges[:6])
        # The end screen's lines on its last 5 s; at its end PLAY AGAIN?.
        lines = [row for row in visible if row['end_lines'] == '1']
        self.assertAlmostEqual(len(lines) * STEP, 5.02, delta=3 * STEP)
        line = self.line('end', '[s1-replay] recorded')
        m = re.search(r'camera (\d+) cuts \((\d+) post changes\), (\d+) history resets', line)
        self.assertTrue(m and int(m.group(1)) == int(m.group(3)) and int(m.group(1)) == int(m.group(2)) + 1, line)
        self.assertGreater(int(m.group(2)), 5)
        self.assertIn('PLAY AGAIN? next', line)

    def test_no_replay_after_time_over(self):
        self.assertIn('time over', self.line('timeover', '[s1-race] lights:'))
        self.assertIn('replay none', self.line('timeover', '[s1-replay] recorded'))
        rows = list(csv.DictReader((self.dir/'timeover.csv').open(encoding='utf-8')))
        self.assertTrue(all(r['replay'] == '0' for r in rows))

    def test_file_size_per_minute(self):
        line = self.line('end', '[s1-replay] recorded')
        m = re.search(r'file (\d+) bytes, ([0-9.]+) MB per minute', line)
        self.assertTrue(m, line)
        self.assertLess(float(m.group(2)), 4.0, line)   # one car alone and ten cars both well under 4 MB a minute
        self.assertTrue((self.dir/'end.s1rp').is_file())
        self.assertTrue((self.dir/'esc.s1rp').is_file())       # ESC in the replay: the replay was kept all the same
        self.assertFalse((self.dir/'timeover.s1rp').exists())  # out of time: none

    def test_kept_replay_in_a_new_process_is_the_race(self):
        code, out = self.out['kept']
        self.assertEqual(code, 0, out[-3000:])
        line = self.line('kept', '[s1-replay] played')
        self.assertTrue(line.endswith('[PASS]'), line)
        self.assertIn('the end reached; left by end', line)
        self.assertRegex(line, r'\(0 car places off\)')

        def poses(path, phase):
            with path.open(encoding='utf-8') as f:
                return [tuple(v for k, v in r.items() if k != 'phase')
                        for r in csv.DictReader(f) if r['phase'] == phase]

        # A solo fixed-step replay must compare every sample once, including
        # the opening pose held behind LOADING before playback starts.
        race = poses(self.dir/'end_poses.csv', 'race')
        kept = poses(self.dir/'kept_poses.csv', 'replay')
        self.assertGreater(len(race), 1)
        self.assertEqual(len(kept), len(race))
        self.assertIn(f'LOADING: {len(race)} recorded frames drawn and compared', line)
        for i, (actual, expected) in enumerate(zip(kept, race)):
            self.assertEqual(actual, expected, f'kept replay sample {i}')

    def test_kept_replay_left_with_esc(self):
        line = self.line('kept_esc', '[s1-replay] played')
        self.assertTrue(line.endswith('[PASS]'), line)
        m = re.search(r'left by esc at frame (\d+) \((\d+) frames after the stop\)', line)
        self.assertTrue(m, line)
        self.assertAlmostEqual(int(m.group(2)) * STEP, 0.83, delta=2 * STEP)

    def test_spoilt_replays_are_refused_cleanly(self):
        self.assertEqual(set(self.spoilt), {'version', 'data', 'short', 'noise', 'grid'})
        for name, code in self.spoilt.items():
            out = self.out['spoilt_' + name][1]
            self.assertEqual(code, 1, name + ': ' + out[-1500:])                 # an exit, not a crash
            self.assertIn('(refused)', out, name)
        self.assertIn('version 9', self.out['spoilt_version'][1])


if __name__ == '__main__':
    unittest.main()
