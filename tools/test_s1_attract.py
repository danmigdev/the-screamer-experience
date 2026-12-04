"""Headless run of the original S1 attract cameras on generated content (S1-072 increment 2).

The native runtime runs the intro's attract race without window or GPU (--s1-intro --sim-only S --s1-attract-log), with
the track's camera posts, and logs every frame's shot. The test reads the log and checks the measured rules again from
the outside: the filmed car changes every 10.02 s from 9.38 s (to the next car at another post), every change of car or
post is a cut, each cut restarts the picture's history, the picture never jumps without a cut, the tenth grid slot is
never filmed, and close-in shots keep the camera near the car.

The generated content is the user's own and stays local: set TSE_S1_CONTENT to a content folder holding MAP1.scrm and
MAP1_cameras.json (the local generation's output), and TSE_INSTALL_TEST_EXE to the candidate tse.exe; otherwise skipped.
"""
import csv
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

EXE = Path(os.environ['TSE_INSTALL_TEST_EXE']).resolve() if os.environ.get('TSE_INSTALL_TEST_EXE') else None
CONTENT = Path(os.environ['TSE_S1_CONTENT']).resolve() if os.environ.get('TSE_S1_CONTENT') else None
FIRST, PERIOD, CLOSE_IN = 9.38, 10.02, 1490 / 256


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file() and CONTENT and (CONTENT/'MAP1_cameras.json').is_file(),
                     'Set TSE_INSTALL_TEST_EXE and TSE_S1_CONTENT (generated content with MAP1_cameras.json)')
class AttractCameraRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='tse-s1-attract-test-')
        cls.log = Path(cls.temp.name)/'attract.csv'
        cls.proc = subprocess.run([str(EXE), '--track', str(CONTENT/'MAP1.scrm'), '--s1-intro', '--s1-cameras',
                                  str(CONTENT/'MAP1_cameras.json'), '--sim-only', '62', '--s1-attract-log', str(cls.log)],
                                 capture_output=True, text=True, timeout=1200,
                                 creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
        with cls.log.open(encoding='utf-8') as f:
            cls.rows = list(csv.DictReader(f))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_runtime_checks_pass(self):
        out = self.proc.stdout + self.proc.stderr
        self.assertEqual(self.proc.returncode, 0, out[-4000:])
        self.assertRegex(out, r'\[s1-attract\] .* \[PASS\]')

    def test_car_changes_every_10_02_s(self):
        times, last = [], None
        for r in self.rows:
            if last is not None and r['chosen_car'] != last:
                times.append(float(r['race_time']))
            last = r['chosen_car']
        # A slot passes when the nine filmed cars all stand at one post (the engine's pack can still be together at
        # 9.38 s); every change lies on the grid.
        self.assertGreaterEqual(len(times), 4, times)
        for t in times:
            n = round((t - FIRST) / PERIOD)
            self.assertAlmostEqual(t, FIRST + n * PERIOD, delta=1 / 60 + 1e-6)

    def test_every_change_is_a_cut_with_a_history_reset(self):
        cuts = 0
        for a, b in zip(self.rows, self.rows[1:]):
            if b['shown_car'] != a['shown_car'] or b['post'] != a['post']:
                self.assertEqual(b['cut'], '1', b)
            self.assertEqual(b['cut'], b['history_reset'], b)
            cuts += b['cut'] == '1'
        self.assertGreater(cuts, 5)

    def test_no_jump_without_a_cut(self):
        for a, b in zip(self.rows, self.rows[1:]):
            if b['cut'] == '1':
                continue
            step = sum((float(b[k]) - float(a[k])) ** 2 for k in ('eye_x', 'eye_y', 'eye_z')) ** 0.5
            self.assertLess(step, 3.0, b)

    def test_tenth_slot_never_filmed_and_close_ins_stay_near(self):
        self.assertTrue(all(int(r['shown_car']) < 9 for r in self.rows))
        near = [float(r['eye_to_car']) for r in self.rows if r['close_in'] == '1' and r['flying'] == '0']
        self.assertTrue(near)
        self.assertLess(max(near), CLOSE_IN + 3.0)


if __name__ == '__main__':
    unittest.main()
