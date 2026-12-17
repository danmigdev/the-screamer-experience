"""Headless runs of Screamer 1's TIME ATTACK on generated content (S1-072 increment 7a).

The native runtime runs the run the SPECIAL MODES page starts (--s1-race-start 1 --s1-attack: the classic race of one lap,
alone with --opponents 0 from a grid place of --grid-line, the start lights of --countdown 6) without window or GPU
(--sim-only S), through the same race flow as the window: the ghost of --s1-attack-ghost drawn at its recorded pose, the run
recorded as drawn, its end text, a run that beats the ghost kept in --s1-attack-out at the finish, PLAY AGAIN?
(no replay) whose keys come at session times (--s1-race-keys); it checks the measured rules itself (a [PASS] line) and logs
every frame (--s1-race-log) and every car's and the ghost's drawn body (--s1-pose-log). The test checks the paths' outcomes
and, from the outside: NEW from the 9th place without a ghost (YOU MADE IT!, kept from there, the BEST LAP clock at 0 to the
end, YES against it from the 10th place with the clock at its time); RESUME against it (the ghost drawn exactly as its run
drew its car at every frame of it, POSITION 2 while it leads, the run kept when it is faster); the ghost touches nothing (the
same run without it drives the same to the bit); a slower run (TRY AGAIN, not kept, YES against the same ghost from the same
place); a run out of time (TIME OVER, not kept); ESC in the run (PLAY AGAIN? at once, NO: the main page on SPECIAL MODES).

The generated content is the user's own and stays local: set TSE_S1_CONTENT to a content folder holding MAP1.scrm,
MAP1_drive.json, MAP1_cameras.json and frontend/ (the local generation's output), and TSE_INSTALL_TEST_EXE to the
candidate tse.exe; otherwise skipped. The ghost of a slower run is a copy of a real one with an invented time in its header.
"""
import csv
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

EXE = Path(os.environ['TSE_INSTALL_TEST_EXE']).resolve() if os.environ.get('TSE_INSTALL_TEST_EXE') else None
CONTENT = Path(os.environ['TSE_S1_CONTENT']).resolve() if os.environ.get('TSE_S1_CONTENT') else None
STEP = 1 / 60
TOTAL_AT = 28  # the ghost file's time: after its mark, version, header length, track, car model and slot


def ready():
    return (os.name == 'nt' and EXE and EXE.is_file() and CONTENT and (CONTENT/'MAP1_cameras.json').is_file()
            and (CONTENT/'MAP1_drive.json').is_file() and (CONTENT/'frontend/S1_frontend.json').is_file())


def ghost_total(path):
    return struct.unpack_from('<d', Path(path).read_bytes(), TOTAL_AT)[0]


def ghost_slot(path):
    return struct.unpack_from('<I', Path(path).read_bytes(), TOTAL_AT - 4)[0]


@unittest.skipUnless(ready(), 'Set TSE_INSTALL_TEST_EXE and TSE_S1_CONTENT (generated content with its driving data, '
                              'camera posts and front-end pack)')
class S1AttackRunTests(unittest.TestCase):
    # name, arguments, ghost, retry answer ('early' opens the prompt with Escape during the result)
    RUNS = [
        ('new', ['--autopilot', '--grid-line', '8', '--s1-best-lap', '0', '--sim-only', '95'], None, 'yes'),
        ('early', ['--autopilot', '--grid-line', '8', '--s1-best-lap', '0', '--sim-only', '95'], None, 'early'),
        ('resume', ['--autopilot', '--grid-line', '9', '--sim-only', '95'], 'new', 'no'),
        ('alone9', ['--autopilot', '--grid-line', '9', '--s1-best-lap', '0', '--sim-only', '95'], None, 'no'),
        ('slower', ['--autopilot', '--grid-line', '9', '--sim-only', '95'], 'fast', 'yes'),
        ('manual', ['--autopilot', '--grid-line', '9', '--sim-only', '95'], 'manual_fast', 'yes'),
        ('timeover', ['--grid-line', '9', '--sim-only', '40'], 'new', 'no'),
        ('esc', ['--grid-line', '9', '--sim-only', '20', '--s1-race-keys', '12:pause,13:back'], 'new', None),
    ]

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='tse-s1-attack-test-')
        d = Path(cls.temp.name)
        cls.out, cls.rows, cls.poses, cls.args = {}, {}, {}, {}
        base = ['--track', CONTENT/'MAP1.scrm', '--player', '--driving-data', CONTENT/'MAP1_drive.json', '--difficulty', 'B',
                '--countdown', '6', '--s1-race-start', '1', '--s1-front', CONTENT/'frontend/S1_frontend.json', '--opponents', '0',
                '--laps', '1', '--s1-attack', '--music', 'off']
        for name, extra, ghost, answer in cls.RUNS:
            args = [*map(str, base), *extra, '--s1-race-log', str(d/(name + '.csv')), '--s1-pose-log', str(d/(name + '_pose.csv')),
                    '--settings', str(d/(name + '_settings.json')), '--s1-attack-out', str(d/(name + '.s1gh'))]
            if ghost == 'fast':  # the first run's ghost with an invented 1 s time: every finished run is slower
                data = bytearray((d/'new.s1gh').read_bytes())
                struct.pack_into('<d', data, TOTAL_AT, 1.0)
                (d/'fast.s1gh').write_bytes(bytes(data))
            if ghost == 'manual_fast':
                # The optional last header word identifies the manual car's paint.
                data = bytearray((d/'fast.s1gh').read_bytes())
                size = struct.unpack_from('<I', data, 12)[0]
                struct.pack_into('<I', data, 12, size + 4)
                data[16+size:16+size] = struct.pack('<I', 1)
                (d/'manual_fast.s1gh').write_bytes(data)
            if ghost:
                g = d/(ghost + '.s1gh')
                if name in ('slower', 'manual', 'timeover', 'esc'):
                    # The menu reads and writes the same file. Keep the original to compare after the run.
                    target = d/(name + '.s1gh')
                    target.write_bytes(g.read_bytes())
                    g = target
                args += ['--s1-attack-ghost', str(g), '--s1-best-lap', '%.6f' % ghost_total(g)]
            if answer == 'early':
                finish = next(float(r['session_s']) for r in cls.rows['new'] if r['over'] == '1')
                args += ['--s1-race-keys', '%.4f:pause,%.4f:accept' % (finish + 0.9, finish + 1.4)]
            elif answer:
                t = float(extra[extra.index('--sim-only') + 1]) - 4.0
                keys = ['%.2f:accept' % t] if answer == 'yes' else ['%.2f:down' % t, '%.2f:accept' % (t + 0.5)]
                args += ['--s1-race-keys', ','.join(keys)]
            cls.args[name] = args
            p = subprocess.run([str(EXE), *args], capture_output=True, text=True, timeout=1500, cwd=d,
                               creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
            cls.out[name] = (p.returncode, p.stdout + p.stderr)
            with (d/(name + '.csv')).open(encoding='utf-8') as f:
                cls.rows[name] = list(csv.DictReader(f))
            poses = {'race': {}, 'ghost': {}}
            with (d/(name + '_pose.csv')).open(encoding='utf-8') as f:
                for r in csv.DictReader(f):
                    poses.setdefault(r['phase'], {})[r['clock']] = [r[k] for k in ('m11', 'm12', 'm13', 'm21', 'm22', 'm23', 'm31',
                                                                                   'm32', 'm33', 'm41', 'm42', 'm43')]
            cls.poses[name] = poses
        cls.dir = d

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def summary(self, name):
        code, out = self.out[name]
        self.assertEqual(code, 0, out[-4000:])
        line = next((l for l in out.splitlines() if '[s1-race] lights:' in l), '')
        self.assertTrue(line.endswith('[PASS]'), out[-4000:])
        attack = next((l for l in out.splitlines() if '[s1-attack] ghost ' in l), '')
        return line, attack

    def test_runtime_checks_pass_on_every_path(self):
        for name, _, _, _ in self.RUNS:
            self.summary(name)
        self.assertIn('leaving: launch', self.summary('new')[0])
        self.assertIn('leaving: menu', self.summary('resume')[0])
        self.assertIn('leaving: launch', self.summary('slower')[0])
        self.assertIn('leaving: menu', self.summary('timeover')[0])
        self.assertIn('leaving: menu', self.summary('esc')[0])

    def test_new_alone_from_the_ninth_place_is_kept(self):
        line, attack = self.summary('new')
        self.assertIn('[YOU MADE IT! @180]', line)
        self.assertIn('ghost none; the run beat it and was kept', attack)
        g = self.dir/'new.s1gh'
        self.assertTrue(g.is_file())
        self.assertEqual(ghost_slot(g), 8)
        rows = self.rows['new']
        over = next(r for r in rows if r['over'] == '1')
        self.assertAlmostEqual(ghost_total(g), float(over['total']), delta=1e-3)
        # The BEST LAP clock: 0 without a ghost, and no lap takes it (measured).
        self.assertTrue(all(float(r['best_lap']) == 0.0 for r in rows))
        # One lap, alone: POSITION 1 throughout; no replay after it (the special modes have none).
        self.assertTrue(all(r['hud_position'] == '1' for r in rows))
        self.assertTrue(all(r['replay'] == '0' for r in rows))

    def test_resume_draws_the_ghost_as_its_run_drew_its_car(self):
        ghost, run = self.poses['resume']['ghost'], self.poses['new']['race']
        self.assertGreater(len(ghost), 1000)
        self.assertEqual(set(ghost), set(run))  # from the run's first frame (the grid, the lights) to its finish
        self.assertTrue(all(ghost[c] == run[c] for c in ghost))
        line, attack = self.summary('resume')
        self.assertIn('ghost from grid place 9', attack)
        self.assertIn('(0 draws off', attack)
        # POSITION 2 while the ghost leads, 1 once the run is ahead (MAP1: the run from the 10th place drives faster here).
        positions = [r['hud_position'] for r in self.rows['resume'] if r['paused'] == '0']
        self.assertIn('2', positions)
        self.assertIn('1', positions)
        # The BEST LAP clock starts at the ghost's time.
        self.assertAlmostEqual(float(self.rows['resume'][0]['best_lap']), ghost_total(self.dir/'new.s1gh'), delta=1e-3)

    def test_the_ghost_touches_nothing(self):
        # The same run from the same place without the ghost drives the same, to the bit.
        self.assertEqual(self.poses['resume']['race'], self.poses['alone9']['race'])
        self.assertGreater(len(self.poses['alone9']['race']), 1000)

    def test_a_faster_run_is_kept_from_its_own_place(self):
        line, attack = self.summary('resume')
        rows = self.rows['resume']
        over = next(r for r in rows if r['over'] == '1')
        if float(over['total']) < ghost_total(self.dir/'new.s1gh'):
            self.assertIn('[YOU MADE IT! @180]', line)
            self.assertIn('the run beat it and was kept', attack)
            self.assertEqual(ghost_slot(self.dir/'resume.s1gh'), 9)
        else:
            self.assertIn('[TRY AGAIN @180]', line)
            self.assertFalse((self.dir/'resume.s1gh').exists())

    def test_a_slower_run_tries_again_and_is_not_kept(self):
        line, attack = self.summary('slower')
        self.assertIn('[TRY AGAIN @180]', line)
        self.assertIn('the run did not beat it', attack)
        self.assertEqual((self.dir/'slower.s1gh').read_bytes(), (self.dir/'fast.s1gh').read_bytes())
        # YES: the same run again against the same ghost from the same place.
        _, out = self.out['slower']
        launch = next(l for l in out.splitlines() if 'PLAY AGAIN? YES' in l and 'tse.exe' in l)
        self.assertIn('--grid-line 9', launch)
        self.assertIn('slower.s1gh', launch.split('--s1-attack-ghost', 1)[1])
        self.assertIn('--s1-race-again', launch)

    def test_faster_manual_ghost_survives_with_or_without_the_second_paint(self):
        _, attack = self.summary('manual')
        self.assertIn('the run did not beat it', attack)
        self.assertEqual(self.poses['manual']['ghost'], self.poses['resume']['ghost'])
        self.assertEqual((self.dir/'manual.s1gh').read_bytes(), (self.dir/'manual_fast.s1gh').read_bytes())
        _, out = self.out['manual']
        self.assertEqual("using the same car's standard paint" in out, not (CONTENT/'MAP1_hd_paint.bin').exists())
        launch = next(l for l in out.splitlines() if 'PLAY AGAIN? YES' in l and 'tse.exe' in l)
        self.assertIn('manual.s1gh', launch.split('--s1-attack-ghost', 1)[1])

    def test_escape_during_result_keeps_the_same_lap(self):
        line, attack = self.summary('early')
        self.assertIn('leaving: launch', line)
        self.assertIn('ghost none; the run beat it and was kept', attack)
        stop = next(r for r in self.rows['early'] if r['paused'] == '1')
        self.assertEqual(stop['over'], '1')
        self.assertAlmostEqual(float(stop['end_s']), 0.9, delta=2 * STEP)
        self.assertEqual((self.dir/'early.s1gh').read_bytes(), (self.dir/'new.s1gh').read_bytes())

    def test_yes_after_a_kept_run_races_against_it_from_the_other_place(self):
        for name in ('new', 'early'):
            with self.subTest(name=name):
                _, out = self.out[name]
                self.assertEqual(out.count("the run is kept as the track's ghost"), 1)
                launch = next(l for l in out.splitlines() if 'PLAY AGAIN? YES' in l and 'tse.exe' in l)
                self.assertIn('--grid-line 9', launch)
                self.assertIn('--s1-attack-ghost', launch)
                self.assertIn(name + '.s1gh', launch.split('--s1-attack-ghost', 1)[1])
                self.assertIn('--s1-best-lap %.6f' % ghost_total(self.dir/(name + '.s1gh')), launch)

    def test_time_over_is_not_kept(self):
        line, attack = self.summary('timeover')
        self.assertIn('[TIME OVER @180]', line)
        self.assertIn('the run did not beat it', attack)
        self.assertEqual((self.dir/'timeover.s1gh').read_bytes(), (self.dir/'new.s1gh').read_bytes())

    def test_esc_opens_play_again_without_a_replay(self):
        line, attack = self.summary('esc')
        self.assertIn('not over', attack)
        rows = self.rows['esc']
        stop = next(i for i, r in enumerate(rows) if r['paused'] == '1')
        asked = next(i for i, r in enumerate(rows) if r['question'].startswith('asked'))
        self.assertAlmostEqual((asked - stop) * STEP, 0.33, delta=2 * STEP)
        self.assertTrue(all(r['replay'] == '0' for r in rows))
        self.assertEqual((self.dir/'esc.s1gh').read_bytes(), (self.dir/'new.s1gh').read_bytes())


if __name__ == '__main__':
    unittest.main()
