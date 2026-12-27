"""Synthetic installed race validation. No game files or GPU are required."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from s2 import s2_installed_races as races, s2_race_report as reports


def position_data(wall=50):
    header = "wall,clock,phase,local" + "".join(f",kind{i},x{i},y{i},z{i},delay{i}" for i in range(4))
    rows = [header]
    for i in range(1, 241):
        pose = f"{wall},{{:.5f}},{1 if i <= 180 else 2},0,L,{i},0,6,0" + ",A,1,2,3,0" * 3
        rows.append(pose.format(i / 60 - 3))
    return ("\n".join(rows) + "\n").encode()


LOG = """[info]  [race] single player, 1 laps, 4 cars, autopilot
[info]  [race] summary: player P1, race clock 1.00 s, 1/1 laps (progress 1.0), timed laps 1.00, best 1.00 s, finished, wall hits 0
[info]  [race] summary: finished in 1.00 s, position 2
[info]  [s2-check] replay 240 frames, 4 cars, 960 poses [PASS]
[info]  Body check: drawn body vs chassis mean 3.0 mm, max 8.0 mm (car 1 at 0.81 s), 0 of 960 car-frames beyond 250 mm [PASS]
"""


class InstalledRaces(unittest.TestCase):
    def setUp(self):
        self.trace = position_data()
        self.result = races.validate(LOG, self.trace, 1, False, 0)
        self.inputs = [(Path("pack1"), 2), (Path("pack2"), 2)]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_only_host_clock_is_excluded(self):
        self.assertEqual(self.result, races.validate(LOG, position_data(61), 1, False, 0))
        changed = races.validate(LOG, self.trace.replace(b"L,6,", b"L,7,"), 1, False, 0)
        self.assertNotEqual(changed["trace"], self.result["trace"])
        self.assertEqual(changed["final"], self.result["final"])
        self.assertEqual(self.result["position"], 2)

    def test_rejects_missing_time_nonfinite_coordinate_and_wrong_owner(self):
        for data in (self.trace[:-130], self.trace.replace(b",L,", b",A,"), self.trace.replace(b",L,1,", b",L,nan,"),
                     self.trace.replace(b"1.00000,2", b"2.00000,2"), self.trace.replace(b",z2,", b",x2,")):
            with self.subTest(data=data[-62:]), self.assertRaises(ValueError):
                races.validate(LOG, data, 1, False, 0)

    def test_robot_finish_needs_complete_replay_and_body_check(self):
        for old, new in (("960 poses", "959 poses"), ("240 frames", "239 frames"), ("0 of 960", "1 of 960"),
                         ("1/1 laps", "0/1 laps"), ("finished in 1.00", "finished in 8.00"),
                         ("finished,", "not finished,"), ("max 8.0", "max 400.0"), ("[info]", "[error]")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                races.validate(LOG.replace(old, new), self.trace, 1, False, 0)
        with self.assertRaises(ValueError):
            races.validate(LOG, self.trace, 1, True, 0)
        self.assertEqual(races.validate("HD textures:\n" + LOG, self.trace, 1, True, 0), self.result)

    def test_retry_cannot_erase_a_failure(self):
        win = dict(self.result, position=1)
        for previous in (dict(self.result, trace="different"), {"error": "failed"}):
            with mock.patch.object(races, "attempt", side_effect=[previous, self.result, win, win]) as run:
                row = races.paired("engine", ("grid", "test"), self.inputs, 1, self.root)
            self.assertFalse(row["passed"])
            self.assertEqual([c.args[5] for c in run.call_args_list], [0, 0, 1, 1])
            self.assertTrue(row["attempts"][1]["matched"])

    def test_alternate_grid_is_a_separate_paired_result(self):
        with mock.patch.object(races, "attempt", return_value=self.result):
            row = races.paired("engine", ("grid", "test"), self.inputs, 1, self.root)
        self.assertTrue(row["passed"])
        self.assertEqual([entry["slot"] for entry in row["attempts"]], [0, 1])

    def test_captures_failed_engine_output(self):
        def run(args, cwd, **kwargs):
            self.assertIn("--verify-s2-replay", args)
            self.assertEqual(args[args.index("--player-car")+1], "2")
            self.assertEqual(args[args.index("--laps")+1], "3")
            (Path(cwd) / "race.csv").write_bytes(self.trace)
            return mock.Mock(stdout=b"lost contact", returncode=1)
        with mock.patch.object(races.subprocess, "run", side_effect=run):
            result = races.attempt("engine", "grid", 2, False, 3, 0, self.root / "failed")
        self.assertIn("error", result)
        self.assertEqual(next(self.root.rglob("run.log")).read_bytes(), b"lost contact")
        self.assertEqual(next(self.root.rglob("race.csv")).read_bytes(), self.trace)

    def test_invalid_installed_case_refused(self):
        state = dict(id="w", tier="cpu")
        folder = self.root / "s2-local/versions/w"
        (folder / "tracks").mkdir(parents=True)
        (folder / "content-index.json").write_text('{"game":"invented"}')
        (folder / "outside.scrm").write_bytes(b"fixture")
        case = dict(track="grid", car="test", file="outside.scrm", hd=False, owner=1)
        with mock.patch.object(races.smoke, "checked_selection", return_value=state), \
                mock.patch.object(races.coverage, "coverage", return_value=dict(passed=True, cases=[case])):
            with self.assertRaisesRegex(ValueError, "invalid"):
                races.preflight("engine", self.root, {}, "cpu")

    def test_offline_hd_cannot_substitute_for_gpu(self):
        state = dict(id="w", tier="offline-hd")
        folder = self.root / "s2-local/versions/w"
        (folder / "tracks").mkdir(parents=True)
        (folder / "content-index.json").write_text('{"game":"invented"}')
        (folder / "tracks/grid.scrm").write_bytes(b"fixture")
        case = dict(track="grid", car="test", file="tracks/grid.scrm", owner=3, hd=True)
        with mock.patch.object(races.smoke, "checked_selection", return_value=state), \
             mock.patch.object(races.coverage, "catalogue", return_value=(None, None, {("grid", "test")})), \
             mock.patch.object(races.coverage, "coverage", return_value=dict(passed=True, counts={}, cases=[case])):
            with self.assertRaises(ValueError):
                races.preflight("engine", self.root, {}, "gpu")
            state["tier"] = "gpu"
            self.assertEqual(races.preflight("engine", self.root, {}, "gpu")[1][("grid", "test")][1], 3)
            with self.assertRaises(ValueError):
                races.preflight("engine", self.root, {}, "offline-hd")

    def test_changed_selection_and_changed_inputs_block_report(self):
        exe, expected = self.root / "engine", self.root / "expected"
        exe.write_bytes(b"build")
        expected.write_text('{"game":"invented"}')
        dst = self.root / "out"
        params = (exe, [self.root / "a", self.root / "b"], expected, dst, 1, 1)
        case = ("grid", "test")
        stub = dict(selection={"id": "test"}), {case: self.inputs[0]}
        with mock.patch.object(races, "preflight", return_value=stub), \
                mock.patch.object(races, "attempt", return_value=dict(self.result, position=1)), \
                mock.patch.object(races.smoke, "checked_selection", return_value={"id": "changed"}):
            with self.assertRaisesRegex(ValueError, "changed"):
                races.run(*params, False)
            self.assertFalse((dst / "results.json").exists())
            inputs = json.loads((dst / "inputs.json").read_bytes())
            self.assertEqual(inputs["exe"], hashlib.sha256(b"build").hexdigest())
            with mock.patch.object(races.smoke, "checked_selection", return_value={"id": "test"}), \
                    mock.patch.object(races, "attempt", side_effect=AssertionError("ran a cached case")):
                report = races.run(*params, True)
                self.assertEqual((report["attempted"], report["finished"], report["failed_pairs"]), (2, 2, 0))
                file = dst / "0/case.json"
                row = json.loads(file.read_bytes())
                row["result"]["attempts"][0]["races"][0]["frames"] -= 1
                file.write_text(json.dumps(row))
                with self.assertRaisesRegex(ValueError, "stale case"):
                    races.run(*params, True)
            exe.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "different inputs"):
                races.run(*params, True)


class RaceReports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.expected = self.root / "expected.json"
        races.publish(self.expected, dict(tracks=["grid"], cars=["amber", "blue"]))
        self.inputs = dict(schema=1, mode="offline arcade autopilot with three rivals", laps=1,
                           expected=races.digest(self.expected.read_bytes()), exe="a" * 64,
                           harness=["b" * 64] * 3, tiers=[
                               dict(selection=dict(id=key * 64, tier=tier), index_sha256="e" * 64)
                               for key, tier in (("c", "cpu"), ("d", "offline-hd"))])
        races.publish(self.root / "inputs.json", self.inputs)
        self.loss = races.validate(LOG, position_data(), 1, False, 0)
        self.win = dict(self.loss, position=1)
        self.first = self.case(0, [self.win, self.win])
        self.last = self.case(1, [self.win, self.win])
        self.total = dict(inputs=self.inputs, planned=4, attempted=4, finished=4, skipped=0,
                          rejected=0, failed=0, failed_pairs=0, cases=[self.first, self.last])

    def case(self, i, results):
        folder = self.root / str(i)
        folder.mkdir(exist_ok=True)
        with mock.patch.object(races, "attempt", side_effect=results):
            row = races.paired("engine", ("grid", ["amber", "blue"][i]), [(Path("input"), 1)] * 2,
                               1, folder)
        races.publish(folder / "case.json", races.checkpoint(self.inputs, row))
        return row

    def test_incomplete_run_needs_checkpoints_and_final_report(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(reports.main([str(self.root), "--expected", str(self.expected)]), 1)
        races.publish(self.root / "results.json", self.total)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(reports.main([str(self.root), "--expected", str(self.expected)]), 0)
        (self.root / "0/case.json").unlink()
        report = reports.summary(self.root, self.expected)
        self.assertEqual((report["attempted"], report["skipped"], report["rejected"]), (2, 2, 0))
        self.assertEqual((report["planned_pairs"], report["recorded_pairs"]), (2, 1))
        self.assertFalse(report["complete"])
        self.assertEqual(report["publication"], "inconsistent")

    def test_stale_or_truncated_report_never_overrides_checkpoint_counts(self):
        result = self.root / "results.json"
        races.publish(result, dict(self.total, attempted=8))
        report = reports.summary(self.root, self.expected)
        self.assertEqual(report["attempted"], 4)
        self.assertFalse(report["complete"])
        self.assertEqual(report["publication"], "inconsistent")
        result.write_text('{"attempted":', encoding="utf-8")
        report = reports.summary(self.root, self.expected)
        self.assertEqual(report["finished"], 4)
        self.assertFalse(report["passed"])
        self.assertEqual(report["publication"], "unreadable")

    def test_rejects_changed_checksums_and_malformed_finishes(self):
        case = self.root / "0/case.json"
        races.publish(case, dict(result=self.first, checksum="0" * 64))
        self.assertEqual(reports.summary(self.root, self.expected)["rejected"], 2)
        for invalid in (dict(position=True), dict(lap_times=[-1]), dict(poses=1), dict(peak_mm=True),
                        dict(poses=float(self.win['poses'])), dict(lap_times=[self.win['finish'] + 1]),
                        dict(frames=self.win['frames'] + 60, poses=self.win['poses'] + 240)):
            self.first["attempts"][0]["races"] = [dict(self.win, **invalid)] * 2
            races.publish(case, races.checkpoint(self.inputs, self.first))
            self.assertEqual(reports.summary(self.root, self.expected)["rejected"], 2)

    def test_rejects_duplicate_wrong_catalogue_and_short_trace(self):
        case = self.root / "1/case.json"
        races.publish(case, races.checkpoint(self.inputs, self.first))
        self.assertEqual(reports.summary(self.root, self.expected)["rejected"], 2)
        self.last["attempts"][0]["races"] = [{"trace": "a" * 64}] * 2
        races.publish(case, races.checkpoint(self.inputs, self.last))
        self.assertEqual(reports.summary(self.root, self.expected)["rejected"], 2)
        races.publish(self.expected, dict(tracks=["grid"], cars=["amber"]))
        with self.assertRaisesRegex(ValueError, "catalogue"):
            reports.summary(self.root, self.expected)

    def test_retries_preserve_errors_and_surface_remaining_losses(self):
        first = self.case(0, [{"error": "did not finish"}, self.loss, self.win, self.win])
        second = self.case(1, [self.loss] * 4)
        self.total.update(cases=[first, second], attempted=8, finished=7, failed=1, failed_pairs=1)
        races.publish(self.root / "results.json", self.total)
        report = reports.summary(self.root, self.expected)
        self.assertTrue(report["complete"])
        self.assertFalse(report["passed"])
        self.assertEqual((report["planned"], report["attempted"], report["finished"], report["failed"]),
                         (4, 8, 7, 1))
        self.assertEqual((report["retry_pairs"], report["nonwinning_pairs"]), (2, 1))


if __name__ == "__main__":
    unittest.main()
