"""Asset-free regressions for the candidate checker."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_s1_candidate as check


TRACK = {'track': 'invented.scrm', 'driving_data': 'invented.json'}
CASE = (2, TRACK, {'model': 3, 'automatic': False}, '+')
LOG = b"""
[race] driving model: classic S1 (car model 3, record 7, manual, 5 gears)
[race] classic checkpoint clock (difficulty file E)
[s1] grid E: 9 rivals, player slot 9 drives model 3
[s1] individual pace for 9 opponents
[s1] Overdrive: rival target speed
[race] single player, 3 laps, 10 cars, autopilot
[race] GO: race clock
[race] P10 crossed the line the first time at race time 2.000 s
[race] P10 lap 1/3 at the line: 42.07 s
[race] P10 lap 2/3 at the line: 41.00 s
[race] P10 lap 3/3 at the line: 40.17 s
[race] P10 finished: total 123.24 s from the first crossing of the line (race time 125.24 s), position 6, best lap 40.17 s
[s1-replay] recorded 8177 frames over 136.27 s (10 cars): file not written; replay from frame 8300: 8177 recorded frames compared, car places off 0 (largest 0 m), drawn bodies off 0, every car's drawn pose off in 0 frames; camera 4 cuts; its end at frame 16476, PLAY AGAIN? next
[s1-race] lights: over (finished, position 6, total 02:03:24), up 19 frames after the race stopped, 3 laps at the line [PASS]
Body check: drawn body vs chassis mean 3.2 mm, max 123.1 mm (car 1 at 100.1 s), 0 of 100000 car-frames beyond 250 mm [PASS]
"""
LOSS = (LOG.split(b'P10 lap')[0] + b'classic checkpoint clock ran out\n'
        b'[race] P10 time over: stopped at race time 38.12 s, 0 laps done\n'
        b"[s1-replay] recorded; replay none: 0 recorded frames compared, car places off 0 (largest 0 m), "
        b"drawn bodies off 0, every car's drawn pose off in 0 frames; camera 0 cuts; its end not reached\n"
        b'[s1-race] lights: over (time over, total 00:00:00) [PASS]\n'
        b'Body check:' + LOG.split(b'Body check:')[1])


class CandidateTests(unittest.TestCase):
    def full(self, data=LOG, code=0):
        row = check.evaluate(CASE, data, code, True)
        self.assertEqual(len(row), len(check.COLUMNS + check.DETAILS))
        return dict(zip(check.COLUMNS + check.DETAILS, row))

    def test_complete_replay_and_race(self):
        row = self.full()
        self.assertEqual((row['result'], row['outcome'], row['replay_frames']), ('PASS', 'FINISHED', 8177))
        self.assertEqual((row['gearbox'], row['difficulty'], row['position']), ('manual', 'OVERDRIVE', '6'))

    def test_zero_exit_never_proves_completion(self):
        start = LOG.split(b'P10 lap')[0]
        self.assertEqual(self.full(start)['outcome'], 'INCOMPLETE')
        loss = self.full(LOSS)
        self.assertEqual((loss['result'], loss['outcome'], loss['failures']), ('FAIL', 'TIME_OVER', 'time_over'))
        self.assertEqual(self.full(LOG, None)['result'], 'FAIL')

    def test_mismatch_and_partial_replay_are_rejected(self):
        for before, after in ((b'manual,', b'automatic,'), (b'file E', b'file A'), (b'Overdrive:', b''),
                              (b'grid E', b'grid D'), (b'pace for 9', b'pace for 8'),
                              (b'GO:', b''), (b'lap 2/3', b'lap 1/3'), (b'total 123.24', b'total 128.00'),
                              (b'best lap 40.17', b'best lap 41.00'), (b'up 19 frames', b'up -1 frames'),
                              (b'125.24 s', b'124.24 s'), (b'136.27 s', b'136.35 s'),
                              (b'8177 recorded', b'8176 recorded'), (b'pose off in 0', b'pose off in 1'),
                              (b'its end at frame 16476', b'its end not reached'), (b'Body check:', b''),
                              (b'100000 car-frames', b'10 car-frames'), (b'max 123.1', b'max 310.1')):
            with self.subTest(field=before):
                self.assertEqual(self.full(LOG.replace(before, after))['result'], 'FAIL')

    def test_self_consistent_replay_excerpt_is_not_a_complete_race(self):
        excerpt = LOG.replace(b'8177', b'601').replace(b'136.27', b'10.00').replace(b'16476', b'8900')
        self.assertEqual(self.full(excerpt)['failures'], 'replay')

    def test_body_failure_does_not_hide_finish(self):
        row = self.full(LOG.replace(b'0 of 100000', b'5 of 100000').replace(b'mm [PASS]', b'mm [FAIL]'), 1)
        self.assertEqual((row['result'], row['outcome'], row['body_over']), ('FAIL', 'FINISHED', '5'))
        self.assertIn('body', row['failures'])

    def test_retry_uses_the_same_entries_and_only_isolated_timeouts(self):
        identity = {'engine': 'one', 'receipt': 'two', 'gearbox': 'all', 'run': 'finish'}
        logs = (LOG, LOSS, LOSS.replace(b'max 123.1', b'max 351.0'),
                LOSS.replace(b'pose off in 0', b'pose off in 1'),
                LOSS.replace(b'file E', b'file A').replace(b'grid E', b'grid A').replace(b'Overdrive:', b''))
        cases = [(i, dict(TRACK, track=f'invented{i}.scrm'), CASE[2], 'A' if i == 5 else '+')
                 for i in range(1, len(logs) + 1)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'identity.json').write_text(json.dumps(identity), encoding='utf-8')
            with (root / 'matrix.csv').open('w', encoding='utf-8', newline='') as stream:
                report = csv.writer(stream)
                report.writerow(check.COLUMNS + check.DETAILS)
                for case, log in zip(cases, logs):
                    folder = check.case_folder(root, case)
                    folder.mkdir()
                    (folder / 'run.log').write_bytes(log)
                    report.writerow(check.evaluate(case, log, 0, True))
            self.assertEqual(check.timeout_cases(root, identity, cases),
                             [cases[1][:3] + ('A',), cases[4][:3] + ('B',)])
            self.assertEqual(check.timeout_cases(root, identity, cases, keep_tier=True), [cases[1], cases[4]])
            for ids, entries in [(dict(identity, **{key: 'changed'}), cases) for key in identity] + [
                    (identity, cases[:-1]), (identity, cases[::-1])]:
                with self.assertRaises(ValueError):
                    check.timeout_cases(root, ids, entries)
            (check.case_folder(root, cases[1]) / 'run.log').write_bytes(LOG)
            with self.assertRaises(ValueError):
                check.timeout_cases(root, identity, cases)

    def test_smoke_keeps_trace_and_manual_shifts_are_opt_in(self):
        for full in (False, True):
            with self.subTest(full=full), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)

                def run(cmd, **kwargs):
                    self.assertIn('--s1-manual', cmd)
                    self.assertIn('--overdrive', cmd)
                    self.assertEqual('--autopilot-shifts' in cmd, full)
                    self.assertEqual('--physics-trace' in cmd, not full)
                    if not full:
                        cmd[cmd.index('--physics-trace') + 1].write_bytes(b'synthetic trace')
                    return subprocess.CompletedProcess(cmd, 0, LOG)

                with mock.patch.object(check.subprocess, 'run', side_effect=run):
                    row = check.simulate(root / 'engine.exe', root, root, CASE, full)
                self.assertEqual(row[4], 'PASS')
                self.assertEqual(len(row[5]), 0 if full else 64)

    def test_original_tier_retry_requires_one_compatible_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            stem = check.case_folder(root, CASE)
            with self.assertRaises(ValueError):
                check.retry_inputs(root, [CASE])
            stem.with_suffix('.csv').write_bytes(b'invented points')
            with self.assertRaises(ValueError):
                check.retry_inputs(root, [CASE])
            auto = CASE[:2] + (dict(CASE[2], automatic=True), '+')
            points = check.case_folder(root, auto).with_suffix('.csv')
            points.write_bytes(b'invented points')
            self.assertEqual(check.retry_inputs(root, [auto])[points.stem], points.resolve())
            points.with_suffix('.txt').write_bytes(b'controls')
            with self.assertRaises(ValueError):
                check.retry_inputs(root, [auto])

    def test_original_tier_driver_and_replay_are_checked(self):
        for suffix, driver, flag in [('.txt', b'input script', '--input-script'),
                                     ('.csv', b'test driver', '--test-ref-points')]:
            with self.subTest(driver=driver), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                auto = suffix == '.csv'
                case = CASE[:2] + (dict(CASE[2], automatic=auto), '+')
                path = check.case_folder(root, case).with_suffix(suffix)
                path.write_bytes(b'private controls')
                log = LOG.replace(b'autopilot', driver)
                if auto:
                    log = log.replace(b'manual,', b'automatic,')
                result = subprocess.CompletedProcess([], 0, log)
                with mock.patch.object(check.subprocess, 'run', return_value=result) as process:
                    row = check.simulate(root / 'engine.exe', root, root, case, True, path)
                cmd = process.call_args.args[0]
                self.assertEqual(cmd[cmd.index(flag) + 1], path)
                self.assertIn('--overdrive', cmd)
                self.assertNotIn('--autopilot', cmd)
                self.assertNotIn('--autopilot-shifts', cmd)
                self.assertEqual('--s1-manual' in cmd, not auto)
                self.assertEqual(row[4], 'PASS')
                self.assertEqual(check.evaluate(case, log, 0, True)[4], 'FAIL')
                bad = log.replace(b'8177 recorded', b'8176 recorded')
                self.assertEqual(check.evaluate(case, bad, 0, True, driver=driver.decode())[-1], 'replay')

    def test_matrix_requires_distinct_inputs_and_preserves_level_order(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tracks = [{'track': f't{i}.scrm', 'driving_data': f'd{i}.json'} for i in range(12)]
            for entry in tracks:
                for name in entry.values():
                    (root / name).write_bytes(b'fixture')
            paints = [{'model': i // 2, 'automatic': i % 2 == 0} for i in range(13)]
            receipt = {'tracks': tracks, 'paint_jobs': paints}
            check.validate(receipt, root, True)
            runs = list(check.cases(receipt))
            self.assertEqual(len(runs), 156)
            self.assertEqual(list(check.cases(receipt, 'manual')), [r for r in runs if not r[2]['automatic']])
            for broken in (dict(receipt, tracks=tracks[:-1]), dict(receipt, paint_jobs=paints[:-1] + [paints[0]]),
                           dict(receipt, tracks=tracks[:-1] + [dict(TRACK, track='../escaping.scrm')])):
                with self.assertRaises(ValueError):
                    check.validate(broken, root, True)


if __name__ == '__main__':
    unittest.main()
