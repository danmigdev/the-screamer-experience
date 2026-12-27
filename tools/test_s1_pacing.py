"""Synthetic frame sequences for the local performance check."""
import contextlib
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from check_s1_pacing import intervals, main, sessions, stalls


class FrameLogTests(unittest.TestCase):
    def log(self, *rows):
        return StringIO('frame,sim_s,frame_ms\n' + '\n'.join(rows))

    def test_startup_threshold_and_late_interval(self):
        rows = [f'{i},{i / 60:.4f},16.6' for i in range(1, 21)]
        rows[1] = '2,0.0333,100.0'
        rows[2] = '3,0.0500,100.001'
        rows[-1] = '20,0.3333,125.5'
        self.assertEqual(stalls(intervals(self.log(*rows), 21)), [(3, 100.001), (20, 125.5)])

    def test_missing_duplicate_and_short_output(self):
        for rows in [(), ('1,0,16',), ('1,0,16', '1,0,16'), ('1,0,16', '3,0,16')]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                intervals(self.log(*rows), 3)

    def test_invalid_times(self):
        for value in ('nan', 'inf', '-1', '', 'unknown'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                intervals(self.log(f'1,0,{value}'), 2)


def rendered(start, end, ms, kind='menu'):
    return (f'[info]  Front end: {kind} session: tse.exe --example private\n'
            f'[info]  Session start to first present (frame {start}): {ms:.3f} ms\n'
            f'[info]  Rendered {end} frames, final mode fixture, render 50x30\n')


def stall(frame, ms, cpu=-1):
    return (f'[info]  Frame stall {frame}: {ms:.3f} ms (main thread wall ms: update 4.500, events 0.000)\n'
            f'[info]  Frame {frame}: update wall ms: controls 0.000, whole frame main thread CPU '
            f'{cpu:.3f} ms (coarse, -1 if unavailable)\n')


class SessionTests(unittest.TestCase):
    def check(self, *logs, frames=3, cache='cold', last_ms=100):
        with tempfile.TemporaryDirectory() as temp:
            args = ['--frames', str(frames)]
            files = []
            if cache:
                args.extend(['--cache', cache])
            for i, log in enumerate(logs):
                path = Path(temp)/f'run{i}.csv'
                path.write_text(f'frame,sim_s,frame_ms\n1,0,16.0\n2,0.016,{last_ms}\n', encoding='ascii')
                files.append(str(path))
                if log:
                    console = path.with_suffix('.log')
                    console.write_text(log, encoding='ascii')
                    args.extend(['--console', str(console)])
            output = StringIO()
            with contextlib.redirect_stdout(output):
                code = main(args + files)
            return code, output.getvalue()

    def test_smooth_frames_do_not_certify_cold_start(self):
        self.assertEqual(self.check(None, cache=None)[0], 0)
        self.assertEqual(self.check(rendered(0, 3, 45000))[0], 0)
        slow = rendered(0, 3, 45000.001)
        code, result = self.check(slow)
        self.assertEqual(code, 1)
        self.assertIn('over 45000 ms cold target', result)
        self.assertEqual(self.check(slow, cache='warm')[0], 0)
        code, result = self.check(slow, cache='unknown')
        self.assertEqual(code, 1)
        self.assertIn('REVIEW over 45000 ms, cache unknown', result)

    def test_direct_single_session_and_rounded_stall(self):
        direct = rendered(0, 3, 500).partition('\n')[2]
        self.assertIn('direct first present', self.check(direct)[1])
        code, result = self.check(direct + stall(2, 100.000))
        self.assertEqual(code, 1)
        self.assertIn('CPU unavailable', result)
        with contextlib.redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main(['--frames', '3', '--cache', 'cold', '--console', 'one.log', '--console', 'one.log',
                  'one.csv', 'two.csv'])

    def test_handoff_keeps_earlier_stalls_and_separates_cpu_from_wall(self):
        log = rendered(0, 4, 800) + stall(2, 150, 8) + rendered(4, 7, 1200, 'race')
        code, output = self.check(log, frames=7)
        self.assertEqual(code, 1)
        self.assertIn('2 final session intervals', output)
        self.assertIn('race session at frame 4  first present 1200.000 ms', output)
        self.assertIn('stall at global frame 2  150.000 ms  main thread CPU 8.000 ms', output)
        self.assertNotIn('private', output)
        self.assertEqual(self.check(log + stall(2, 100), frames=7)[1].count('CPU unavailable'), 1)

    def test_repeated_starts_and_car_waits_do_not_mix(self):
        car = '[info]  [s1-menu] the race cars read in 1.80 s (waited 0.08 s for them at the car row)\n'
        code, output = self.check(car + rendered(0, 3, 500), rendered(0, 3, 900))
        self.assertEqual(code, 0)
        self.assertIn('menu first present  2 samples  median 700.000 ms  p99 900.000 ms', output)
        self.assertIn('car read  1 samples  median 1800.000 ms', output)
        self.assertIn('car row wait  1 samples  median 80.000 ms', output)

    def test_missing_inconsistent_or_unpaired_diagnostics_fail(self):
        start = rendered(0, 3, 10)
        for log in ('', start + start, rendered(1, 3, 10), start.split('Rendered')[0],
                    start + stall(3, 120), start + stall(1, 130).split('CPU')[0],
                    start.replace('10.000 ms', 'nan ms'), start + '[error] native failure'):
            with self.subTest(log=log), self.assertRaises(ValueError):
                sessions(StringIO(log), 3)
        self.assertEqual(self.check(start, last_ms=125)[0], 1)
        self.assertIn('disagree with the CSV', self.check(start + stall(2, 130), last_ms=125)[1])
        with contextlib.redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            self.check(start, None)


if __name__ == '__main__':
    unittest.main()
