"""Headless runs of Screamer 1's NORMAL GAME race end on generated content (S1-072 increments 5a and 5b).

The native runtime runs the classic race the S1 pages start (--s1-race-start 1 --countdown 6, the player behind nine
opponents) without window or GPU (--sim-only S), through the same race flow as the window: LOADING's recorded hold and
fades, the start lights, the end screen, the end camera on the track's replay posts, and a front end in race mode for
PLAY AGAIN? whose keys come at session times (--s1-race-keys); it checks the measured rules itself (a [PASS] line) and logs
every frame (--s1-race-log). The test checks the paths' outcomes and, from the outside, the log: the start lights on
the race's clock, the race's clock stopped under PLAY AGAIN?, the question 0.33 s after the race stops, the end screen's
5.02 s with the race running on, the end camera's fly-across and reach, YES launching the same race without LOADING, NO
and ESC leading to the S1 main page. Increment 5b: the race's clocks as the original's (TOTAL and LAP TIME from the first
crossing of the line, about 5.3 s after GO from the back of the grid; the laps at the line; TOTAL, LAP TIME, POSITION and the
lap stopped when the race is over, LAP TIME at zero after the finish), the BEST LAP clock from --s1-best-lap taking every
faster lap, and YES's next race starting its BEST LAP clock at the finished race's best lap.

The generated content is the user's own and stays local: set TSE_S1_CONTENT to a content folder holding MAP1.scrm,
MAP1_drive.json, MAP1_cameras.json and frontend/ (the local generation's output), and TSE_INSTALL_TEST_EXE to the
candidate tse.exe; otherwise skipped.
"""
import csv
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

EXE = Path(os.environ['TSE_INSTALL_TEST_EXE']).resolve() if os.environ.get('TSE_INSTALL_TEST_EXE') else None
CONTENT = Path(os.environ['TSE_S1_CONTENT']).resolve() if os.environ.get('TSE_S1_CONTENT') else None
REACH = 1500 / 256
STEP = 1 / 60


def ready():
    return (os.name == 'nt' and EXE and EXE.is_file() and CONTENT and (CONTENT/'MAP1_cameras.json').is_file()
            and (CONTENT/'MAP1_drive.json').is_file() and (CONTENT/'frontend/S1_frontend.json').is_file())


@unittest.skipUnless(ready(), 'Set TSE_INSTALL_TEST_EXE and TSE_S1_CONTENT (generated content with its driving data, '
                              'camera posts and front-end pack)')
class S1RaceEndRunTests(unittest.TestCase):
    RUNS = {
        'timeover_yes': ['--opponents', '9', '--player-slot', '9', '--sim-only', '40', '--s1-race-keys', '28.5:accept'],
        'esc_no': ['--opponents', '9', '--player-slot', '9', '--sim-only', '20', '--s1-race-keys', '12:pause,13:down,14:accept'],
        # Increment 6: a finished race's replay follows the end screen; ESC in it opens PLAY AGAIN? (ESC there: NO).
        'finish_first': ['--autopilot', '--opponents', '0', '--laps', '1', '--sim-only', '90', '--s1-race-keys',
                         '75:pause,77:back'],
        'again': ['--s1-race-again', '--opponents', '9', '--player-slot', '9', '--sim-only', '12', '--s1-race-keys',
                  '9:pause,10:accept'],
        # Increment 5b: one lap from the back of the grid, the BEST LAP clock from an invented record, then YES.
        'clocks_yes': ['--autopilot', '--opponents', '9', '--player-slot', '9', '--laps', '1', '--s1-best-lap', '75.5',
                       '--sim-only', '80', '--s1-race-keys', '70:pause,76:accept'],
    }

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='tse-s1-race-end-test-')
        cls.out, cls.rows = {}, {}
        base = ['--track', CONTENT/'MAP1.scrm', '--player', '--driving-data', CONTENT/'MAP1_drive.json', '--difficulty',
                'normal', '--countdown', '6', '--s1-race-start', '1', '--s1-front', CONTENT/'frontend/S1_frontend.json']
        for name, extra in cls.RUNS.items():
            log = Path(cls.temp.name)/(name + '.csv')
            p = subprocess.run([str(EXE), *map(str, base), *extra, '--s1-race-log', str(log)], capture_output=True, text=True,
                               timeout=1500, creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
            cls.out[name] = (p.returncode, p.stdout + p.stderr)
            with log.open(encoding='utf-8') as f:
                cls.rows[name] = list(csv.DictReader(f))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def summary(self, name):
        code, out = self.out[name]
        self.assertEqual(code, 0, out[-4000:])
        line = next((l for l in out.splitlines() if '[s1-race] lights:' in l), '')
        self.assertTrue(line.endswith('[PASS]'), out[-4000:])
        return line

    def test_runtime_checks_pass_on_every_path(self):
        self.assertIn('leaving: launch', self.summary('timeover_yes'))
        self.assertIn('leaving: menu', self.summary('esc_no'))
        self.assertIn('leaving: menu', self.summary('finish_first'))
        self.assertIn('leaving: launch', self.summary('again'))   # YES again: the same launch, still without LOADING

    def test_start_lights_on_the_race_clock(self):
        for name in ('timeover_yes', 'again'):
            rows = self.rows[name]
            changes = [(int(b['light']), float(b['race_clock'])) for a, b in zip(rows, rows[1:]) if a['light'] != b['light']]
            self.assertEqual([c[0] for c in changes], [1, 2, 3, -1], name)
            for light, clock in changes:
                want = 2.0 if light < 0 else -6.0 + 2.0 * light
                self.assertAlmostEqual(clock, want, delta=STEP + 1e-3)
            # The lights' clock starts with the race's fade-in (start phase 2) at -6 s.
            first = next(r for r in rows if r['start_phase'] == '2')
            self.assertAlmostEqual(float(first['race_clock']), -6.0, delta=STEP + 1e-3)

    def test_time_over_end_screen_and_question(self):
        self.assertIn('time over', self.summary('timeover_yes'))
        rows = self.rows['timeover_yes']
        over = next(i for i, r in enumerate(rows) if r['over'] == '1')
        asked = next(i for i, r in enumerate(rows) if r['question'].startswith('asked'))
        stop = next(i for i, r in enumerate(rows) if r['paused'] == '1')
        # The end screen: 5.02 s with the race running on, then the race stops and the question comes 0.33 s later.
        self.assertAlmostEqual((stop - over) * STEP, 5.02, delta=2 * STEP)
        self.assertGreater(float(rows[stop - 1]['race_clock']) - float(rows[over]['race_clock']), 4.9)
        self.assertAlmostEqual((asked - stop) * STEP, 0.33, delta=2 * STEP)
        self.assertTrue(all(r['race_clock'] == rows[stop]['race_clock'] for r in rows[stop:]))

    def test_end_camera_flies_to_the_replay_post_within_reach(self):
        for name in ('timeover_yes', 'finish_first'):
            rows = self.rows[name]
            over = next(i for i, r in enumerate(rows) if r['over'] == '1')
            settled = [float(r['cam_car_m']) for r in rows[over + 1:] if r['flying'] == '0' and r['paused'] == '0']
            self.assertTrue(settled, name)
            self.assertLess(max(settled), REACH + 0.01, name)
            # No cut at the switch (measured: a fly-across); every cut later is a history reset.
            self.assertEqual(rows[over + 1]['cut'], '0', name)
            self.assertTrue(all(r['cut'] == r['history_reset'] for r in rows), name)

    def test_finished_first_shows_its_line(self):
        line = self.summary('finish_first')
        self.assertIn('finished, position 1', line)
        self.assertRegex(line, r'end lines: \[[^\]]+ @120\] \[[^\]]+ @180\] \[\d\d:\d\d:\d\d @240\]')

    def race_rows(self, name):
        return [r for r in self.rows[name] if r['start_phase'] in ('2', '3') and r['paused'] == '0']

    def test_total_starts_at_the_first_crossing_of_the_line(self):
        line = self.summary('clocks_yes')
        self.assertRegex(line, r'clocks: first crossing at race clock [0-9.]+ s, 1 laps at the line')
        rows = self.race_rows('clocks_yes')
        moving = next(r for r in rows if float(r['total']) > 0.0)
        first = float(moving['race_clock']) - float(moving['total'])
        # Measured on the original: 5.34-5.43 s after GO from the last grid place on the first track.
        self.assertGreater(first, 4.5)
        self.assertLess(first, 6.5)
        self.assertTrue(all(float(r['total']) == 0.0 and float(r['lap_time']) == 0.0 for r in rows
                            if float(r['race_clock']) < first - 0.02))
        self.assertTrue(all(r['total'] == '0.0000' for r in self.race_rows('timeover_yes')))   # no crossing: TOTAL never runs

    def test_hud_stops_when_the_race_is_over(self):
        rows = self.race_rows('clocks_yes')
        over = next(i for i, r in enumerate(rows) if r['over'] == '1')
        after = rows[over:]
        self.assertTrue(all(r['lap_time'] == '0.0000' for r in after))    # restarted at the line, stopped (measured)
        for column in ('total', 'hud_position', 'hud_lap'):
            self.assertEqual(len({r[column] for r in after}), 1, column)
        self.assertGreater(float(rows[-1]['race_clock']) - float(rows[over]['race_clock']), 4.0)  # the race ran on
        # The instruments go once the end camera has arrived (measured), not before the race is over.
        self.assertTrue(all(r['instruments'] == '1' for r in rows[:over]))
        self.assertEqual(after[-1]['instruments'], '0')

    def test_best_lap_clock_is_the_lap_to_beat(self):
        rows = self.race_rows('clocks_yes')
        self.assertEqual(rows[0]['best_lap'], '75.5000')
        bests = [float(r['best_lap']) for r in rows]
        self.assertTrue(all(b <= a + 1e-6 for a, b in zip(bests, bests[1:])))
        over = next(r for r in rows if r['over'] == '1')
        lap = float(over['total'])                       # the one lap's time
        self.assertAlmostEqual(float(over['best_lap']), min(75.5, lap), places=3)
        # YES: the same race again, its BEST LAP clock starting at this race's best lap (measured).
        code, out = self.out['clocks_yes']
        self.assertIn('leaving: launch', self.summary('clocks_yes'))
        import re
        values = [float(v) for v in re.findall(r'--s1-best-lap ([0-9.]+)', out)]
        self.assertTrue(values, out[-2000:])
        self.assertAlmostEqual(values[-1], min(75.5, lap), places=3)

    def test_esc_stops_the_race_at_once(self):
        rows = self.rows['esc_no']
        stop = next(i for i, r in enumerate(rows) if r['paused'] == '1')
        self.assertAlmostEqual(stop * STEP, 12.0, delta=STEP + 1e-6)
        asked = next(i for i, r in enumerate(rows) if r['question'].startswith('asked'))
        self.assertAlmostEqual((asked - stop) * STEP, 0.33, delta=2 * STEP)
        leaving = next(i for i, r in enumerate(rows) if r['question'] == 'leaving')
        self.assertAlmostEqual(float(rows[leaving]['level']), 1.0, delta=0.05)
        self.assertAlmostEqual((len(rows) - 1 - leaving) * STEP, 0.5, delta=2 * STEP)


if __name__ == '__main__':
    unittest.main()
