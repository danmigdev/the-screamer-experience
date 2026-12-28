"""Synthetic installed race validation. No game files or GPU are required."""

import contextlib
import hashlib
import io
import json
import re
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from s2 import s2_installed_races as races, s2_race_report as reports


def position_data(wall=50, *, frames=240):
    header = "wall,clock,phase,local" + "".join(f",kind{i},x{i},y{i},z{i},delay{i}" for i in range(4))
    rows = [header]
    for i in range(1, frames + 1):
        pose = f"{wall},{{:.5f}},{1 if i <= 180 else 2},0,L,{i},0,6,0" + ",A,1,2,3,0" * 3
        rows.append(pose.format(i / 60 - 3))
    return ("\n".join(rows) + "\n").encode()


def finish_log(frames, finish, *, lap=None):
    lap = finish if lap is None else lap
    return f"""[info]  [race] single player, 1 laps, 4 cars, autopilot
[info]  [race] summary: player P1, race clock {frames / 60 - 3:.2f} s, 1/1 laps (progress 1.0), timed laps {lap:.2f}, best {lap:.2f} s, finished, wall hits 0
[info]  [race] summary: finished in {finish:.2f} s, position 2
[info]  [s2-check] replay {frames} frames, 4 cars, {4 * frames} poses [PASS]
[info]  Body check: drawn body vs chassis mean 3.0 mm, max 8.0 mm (car 1 at 0.81 s), 0 of {4 * frames} car-frames beyond 250 mm [PASS]
"""


LOG = finish_log(240, 1.00)
FINISH_EVENT = "[info]  [race] P1 finished: 1.00 s, position 2, best lap 1.00 s (autopilot takes the car)\n"

# Frames, printed finish, valid. The finish can round up past the last
# sample or down below the preceding one. The final budget tick is inclusive.
REPLAY_CLOCKS = ((241, 1.02, True), (240, 0.98, True), (12601, 207.02, True),
                 (240, 1.02, False), (180, 0.01, False), (12602, 207.02, False))

UNFINISHED = """[info]  [race] single player, 2 laps, 4 cars, autopilot
[info]  [race] summary: player P1, race clock 1.00 s, 0/2 laps (progress 0.1), timed laps -, best 0.00 s, not finished, wall hits 0
[info]  [s2-check] replay 240 frames, 4 cars, 0 poses [FAIL]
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

    def test_phase_agrees_with_clock_except_at_rounded_zero(self):
        for zero in (b"0.00000", b"-0.00000"):
            for phase in (b"1", b"2"):
                trace = self.trace.replace(b",0.00000,1,", b"," + zero + b"," + phase + b",")
                with self.subTest(zero=zero, phase=phase):
                    self.assertEqual(races.validate(LOG, trace, 1, False, 0)["position"], 2)
        for old, new in ((b",-0.01667,1,", b",-0.01667,2,"), (b",0.01667,2,", b",0.01667,1,"),
                         (b",0.50000,2,", b",0.50000,1,"), (b",0.00000,1,", b",0.00000,0,")):
            with self.subTest(sample=new), self.assertRaises(ValueError):
                races.validate(LOG, self.trace.replace(old, new), 1, False, 0)

    def test_finish_event_is_optional_and_specific_to_the_local_driver(self):
        event = FINISH_EVENT
        rival = "[info]  [race] P2 finished: 0.81 s, position 1, best lap 0.81 s (autopilot takes the car)\n"
        for events in ("", rival, event, rival + event):
            with self.subTest(events=events):
                log = (events + LOG).replace("\n", "\r\n")
                self.assertEqual(races.validate(log, self.trace, 1, False, 0), self.result)
        trace = re.sub(rb",0,(L,\d+,0,6,0),(A,1,2,3,0),", rb",1,\2,\1,", self.trace)
        log = LOG.replace("player P1", "player P2")
        self.assertEqual(races.validate(event + log, trace, 1, False, 1)["position"], 2)
        with self.assertRaises(ValueError):
            races.validate(event + rival + log, trace, 1, False, 1)

    def test_best_lap_matches_the_timed_laps_separately_from_finish_time(self):
        log = LOG.replace("1 laps,", "2 laps,").replace("1/1 laps (progress 1.0)", "2/2 laps (progress 2.0)")
        log = log.replace("timed laps 1.00, best 1.00", "timed laps 0.41 / 0.59, best 0.41")
        event = FINISH_EVENT.replace("best lap 1.00", "best lap 0.41")
        self.assertEqual(races.validate(event + log, self.trace, 2, False, 0)["lap_times"], [0.41, 0.59])
        with self.assertRaises(ValueError):
            races.validate(log.replace("best 0.41", "best 0.59"), self.trace, 2, False, 0)

    def test_conflicting_finish_or_replay_evidence_is_refused(self):
        event = FINISH_EVENT
        other = event.replace("position 2", "position 1")
        for log in (other + LOG, event.replace("finished: 1.00", "finished: 1.01") + LOG,
                    event.replace("position 2", "position 2.5") + LOG,
                    event.replace("best lap 1.00", "best lap 0.20") + LOG,
                    event * 2 + LOG, event + other + LOG, event + "[race] P1 finished: ?\n" + LOG,
                    LOG + "[race] summary: no car driven (never joined)\n",
                    LOG + "[s2-check] replay 240 frames, 4 cars, 0 poses [FAIL]\n",
                    LOG + "Body check: [FAIL]\n", LOG.replace("position 2", "position 2.5")):
            with self.subTest(log=log), self.assertRaises(ValueError):
                races.validate(log, self.trace, 1, False, 0)

    def test_robot_finish_needs_complete_replay_and_body_check(self):
        for old, new in (("960 poses", "959 poses"), ("240 frames", "239 frames"), ("0 of 960", "1 of 960"),
                         ("1/1 laps", "0/1 laps"), ("finished in 1.00", "finished in 8.00"),
                         ("finished,", "not finished,"), ("max 8.0", "max 400.0"), ("[info]", "[error]")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                races.validate(LOG.replace(old, new), self.trace, 1, False, 0)
        with self.assertRaises(ValueError):
            races.validate(LOG, self.trace, 1, True, 0)
        self.assertEqual(races.validate("HD textures:\n" + LOG, self.trace, 1, True, 0), self.result)

    def test_replay_reaches_finish_within_simulation_budget(self):
        for frames, finish, valid in REPLAY_CLOCKS:
            with self.subTest(frames=frames, finish=finish):
                log = finish_log(frames, finish)
                trace = position_data(frames=frames)
                if valid:
                    self.assertEqual(races.validate(log, trace, 1, False, 0)["finish"], finish)
                else:
                    with self.assertRaises(ValueError):
                        races.validate(log, trace, 1, False, 0)

    def test_live_finish_must_be_positive_like_a_saved_finish(self):
        with self.assertRaises(ValueError):
            races.validate(finish_log(181, 0, lap=0.01), position_data(frames=181), 1, False, 0)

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

    def test_installed_attempt_requires_the_model_actually_assigned_to_the_player(self):
        def attempt(slot, owner, evidence):
            log = LOG.replace("player P1,", f"player P{slot + 1},") + evidence
            trace = self.trace
            if slot == 1:
                trace = re.sub(rb",0,(L,\d+,0,6,0),(A,1,2,3,0),", rb",1,\2,\1,", trace)

            def run(args, cwd, **kwargs):
                self.assertEqual(args[args.index("--player-slot") + 1], str(slot))
                self.assertEqual(args[args.index("--player-car") + 1], str(owner))
                (Path(cwd) / "race.csv").write_bytes(trace)
                return mock.Mock(stdout=log.encode(), returncode=0)

            with mock.patch.object(races.subprocess, "run", side_effect=run):
                return races.attempt("engine", "grid", owner, False, 1, slot, self.root / "failed")

        for slot, owner in ((0, 0), (0, 7), (1, 1), (1, 0)):
            message = f"[info]  [s2-check] player slot {slot}, assigned model {owner}\r\n"
            with self.subTest(slot=slot, owner=owner):
                self.assertEqual(attempt(slot, owner, message)["position"], 2)
            for evidence in ("", message * 2, message.replace("[info]", "[warn]"), "extra " + message,
                             message.rstrip() + "0\n",
                             message.replace(f"slot {slot}", "slot 3"), message + "[s2-check] player slot ?\n",
                             message.replace(f"model {owner}", "model 5")):
                with self.subTest(slot=slot, owner=owner, evidence=evidence):
                    self.assertIn("error", attempt(slot, owner, evidence))

    def test_captures_failed_engine_output(self):
        def run(args, cwd, **kwargs):
            self.assertIn("--verify-s2-replay", args)
            self.assertEqual(args[args.index("--player-car")+1], "2")
            self.assertEqual(args[args.index("--laps")+1], "3")
            (Path(cwd) / "race.csv").write_bytes(self.trace)
            return mock.Mock(stdout=b"lost contact", returncode=1)
        with mock.patch.object(races.subprocess, "run", side_effect=run):
            result = races.attempt("engine", "grid", 2, False, 3, 0, self.root / "failed")
        self.assertEqual(result, {"error": "engine exit 1"})
        self.assertEqual(next(self.root.rglob("run.log")).read_bytes(), b"lost contact")
        self.assertEqual(next(self.root.rglob("race.csv")).read_bytes(), self.trace)

    def test_unfinished_race_preserves_error_only_result_and_private_evidence(self):
        output = UNFINISHED.replace("\n", "\r\n").encode()

        def run(args, cwd, **kwargs):
            (Path(cwd) / "race.csv").write_bytes(self.trace)
            return mock.Mock(stdout=output, returncode=1)
        with mock.patch.object(races.subprocess, "run", side_effect=run):
            result = races.attempt("engine", "grid", 2, False, 2, 0, self.root / "failed")
        self.assertEqual(result, {"error": "engine exit 1 (player did not finish, 0/2 laps completed, "
                                           "replay verification skipped)"})
        self.assertEqual(next(self.root.rglob("run.log")).read_bytes(), output)
        self.assertEqual(next(self.root.rglob("race.csv")).read_bytes(), self.trace)

    def test_unfinished_second_slot_with_a_completed_lap(self):
        log = "HD textures:\n" + UNFINISHED.replace("P1", "P2").replace("0/2", "1/2").replace(
            "0.1), timed laps -, best 0.00", "1.1), timed laps 0.90, best 0.90")
        self.assertEqual(races.engine_error(1, log, 2, True, 1),
                         "engine exit 1 (player did not finish, 1/2 laps completed, replay verification skipped)")

    def test_ambiguous_exit_keeps_the_engine_error(self):
        start, summary, replay = UNFINISHED.splitlines(keepends=True)
        for log in (start + replay, start + summary, start + replay + summary, summary + replay,
                    start + UNFINISHED, UNFINISHED + replay, UNFINISHED + summary,
                    UNFINISHED + "[race] summary: finished in 1.00 s, position 2\n",
                    UNFINISHED + "[error] read failed", UNFINISHED + "Body check: [FAIL]",
                    UNFINISHED + "[s2-check] replay 240 frames, 4 cars, 960 poses [PASS]",
                    UNFINISHED.replace("0/2", "2/2"), UNFINISHED.replace("0/2", "1/3"),
                    UNFINISHED.replace("0/2", "1/2").replace("timed laps -", "timed laps ..."),
                    UNFINISHED.replace("wall hits", "finished, wall hits"),
                    UNFINISHED.replace("not finished", "finished"), UNFINISHED.replace("P1", "P2"),
                    UNFINISHED.replace("0 poses", "1 poses"), UNFINISHED.replace("0/2", "1/2"),
                    UNFINISHED.replace("240 frames", "0 frames"), UNFINISHED.replace("[FAIL]", "[PASS]"),
                    UNFINISHED.replace("frames, 4 cars", "frames, 2 cars"), "HD textures:\n" + UNFINISHED):
            with self.subTest(log=log):
                self.assertEqual(races.engine_error(1, log, 2, False, 0), "engine exit 1")
        self.assertEqual(races.engine_error(2, UNFINISHED, 2, False, 0), "engine exit 2")
        failed_replay = LOG.replace("960 poses [PASS]", "0 poses [FAIL]")
        self.assertEqual(races.engine_error(1, failed_replay, 1, False, 0), "engine exit 1")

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
                previous = (dst / "results.json").read_bytes()
                win = dict(self.result, position=1)
                short = dict(win, frames=win["frames"] - 1)
                early = dict(short, poses=short["frames"] * 4)
                retry = dict(slot=1, matched=True, races=[win, win])
                for attempts in ([dict(slot=0, matched=True, races=[short, short])],
                                 [dict(slot=0, matched=True, races=[win])],
                                 [dict(slot=0, matched=False, races=[{"error": "failed"}, win]), retry],
                                 [dict(slot=0, matched=True, races=[early, early])]):
                    with self.subTest(attempts=attempts):
                        bad = dict(row["result"], attempts=attempts)
                        file.write_text(json.dumps(races.checkpoint(inputs, bad)))
                        with self.assertRaises(ValueError):
                            races.run(*params, True)
                        self.assertEqual((dst / "results.json").read_bytes(), previous)
            exe.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "different inputs"):
                races.run(*params, True)


class RaceReports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.expected = self.root / "expected.json"
        self.track = "s2_islandd"
        self.cars = ["s2_amber", "s2_blue"]
        races.publish(self.expected, dict(tracks=[self.track], cars=self.cars))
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
            row = races.paired("engine", (self.track, self.cars[i]), [(Path("input"), 1)] * 2,
                               1, folder)
        races.publish(folder / "case.json", races.checkpoint(self.inputs, row))
        return row

    def receipts(self, change=None, change_index=None):
        paths = []
        for i, recorded in enumerate(self.inputs["tiers"]):
            tier = recorded["selection"]["tier"]
            folder = self.root / tier
            folder.mkdir(exist_ok=True)
            groups, files = [], []
            for name, roster in zip(self.cars, ("", "_cars2")):
                stem = "tracks/S2ISLANDD" + roster
                groups.append(dict(file=stem + ".scrm", hd=bool(i), cars=[name]))
                files.append(dict(path=stem + ".scrm", size=5, sha256="d" * 64))
                if i:
                    for suffix in ("_hd.png", "_hd.bin"):
                        files.append(dict(path=stem.upper() + suffix, size=6, sha256="e" * 64))
            index = dict(format="openscreamer-content-index", version=1, s2_install=1,
                         games=[dict(id="s2", tracks=[self.track], cars=self.cars)],
                         cars=[dict(id=c, game="s2", part=c[3:].upper()) for c in self.cars],
                         tracks=[dict(id=self.track, game="s2", sets=groups,
                                      base="S2ISLAND", variant="day", sky="day")])
            receipt = dict(format="tse-s2-staged", schema=1, tier=tier, game="s2", tracks=1, cars=2,
                           archives="a" * 64, files=files)
            if change and i:
                change(groups, receipt)
            if change_index and i:
                change_index(index)
            races.publish(folder / "content-index.json", index)
            raw = (folder / "content-index.json").read_bytes()
            recorded["index_sha256"] = races.digest(raw)
            files.append(dict(path="content-index.json", size=len(raw), sha256=recorded["index_sha256"]))
            paths.append(folder / "receipt.json")
            races.publish(paths[-1], receipt)
            recorded["selection"]["id"] = races.digest(paths[-1].read_bytes())
        races.publish(self.root / "inputs.json", self.inputs)
        for i, row in enumerate(self.total["cases"]):
            row["owner"] = 0
            races.publish(self.root / str(i) / "case.json", races.checkpoint(self.inputs, row))
        races.publish(self.root / "results.json", self.total)
        return paths

    def test_receipt_report_requires_bound_index_and_real_owner(self):
        paths = self.receipts()
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(reports.main([str(self.root), "--expected", str(self.expected),
                                           "--receipts", *map(str, paths)]), 0)
        check = json.loads(stdout.getvalue())["receipt_check"]
        self.assertEqual((check["paired"], check["undocumented_pairs"]), (2, 2))
        self.first["owner"] = 1
        races.publish(self.root / "0/case.json", races.checkpoint(self.inputs, self.first))
        races.publish(self.root / "results.json", self.total)
        self.assertTrue(reports.summary(self.root, self.expected)["passed"])
        report = reports.summary(self.root, self.expected, paths)
        self.assertFalse(report["passed"])
        self.assertEqual(report["receipt_check"]["unmatched_checkpoints"], 1)
        index = paths[1].with_name("content-index.json")
        index.write_bytes(index.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "recorded run"):
            reports.summary(self.root, self.expected, paths)

    def test_incomplete_receipts_and_unrelated_archives(self):
        def duplicate(groups, receipt):
            groups[1]["cars"] = [self.cars[0]]

        report = reports.summary(self.root, self.expected, self.receipts(duplicate))
        self.assertFalse(report["passed"])
        hd = report["receipt_check"]["tiers"][1]
        self.assertEqual((hd["duplicates"], hd["missing"], hd["available"]), (1, 1, 0))
        paths = self.receipts(lambda groups, receipt: receipt["files"].pop())
        hd = reports.summary(self.root, self.expected, paths)["receipt_check"]["tiers"][1]
        self.assertEqual(hd["invalid"], 1)
        paths = self.receipts(lambda groups, receipt: receipt["files"][0].update(sha256="0" * 64))
        report = reports.summary(self.root, self.expected, paths)
        self.assertFalse(report["passed"])
        self.assertEqual(report["receipt_check"]["different_assignments"], 1)
        for change in (lambda g, r: r["files"].append(r["files"][0]), lambda g, r: r.update(archives="0" * 64)):
            with self.assertRaises(ValueError):
                reports.summary(self.root, self.expected, self.receipts(change))

    def test_same_scene_digest_with_a_different_declared_length(self):
        paths = self.receipts(lambda groups, receipt: receipt["files"][0].update(size=6))
        report = reports.summary(self.root, self.expected, paths)
        self.assertTrue(report["complete"])
        self.assertFalse(report["passed"])
        check = report["receipt_check"]
        self.assertEqual((check["paired"], check["different_assignments"], check["unmatched_checkpoints"]),
                         (1, 1, 1))

    def test_bound_index_must_describe_the_selected_models_and_lighting(self):
        for kind, fields, count in (("cars", dict(part="BLUE"), 1),
                                    ("tracks", dict(sky="night"), 2),
                                    ("tracks", dict(variant="night", sky="night"), 2),
                                    ("tracks", dict(base="S2HILL"), 2)):
            with self.subTest(fields=fields):
                paths = self.receipts(change_index=lambda index: index[kind][0].update(fields))
                report = reports.summary(self.root, self.expected, paths)
                self.assertFalse(report["passed"])
                self.assertEqual(report["receipt_check"]["tiers"][1]["invalid"], count)

    def test_night_scene_cannot_stand_in_for_a_day_selection(self):
        def relabel(groups, receipt):
            groups[0]["file"] = groups[0]["file"].replace("ISLANDD", "ISLANDN")
            for record in receipt["files"][:3]:
                record["path"] = record["path"].replace("ISLANDD", "ISLANDN")

        report = reports.summary(self.root, self.expected, self.receipts(relabel))
        self.assertFalse(report["passed"])
        self.assertEqual(report["receipt_check"]["tiers"][1]["invalid"], 1)

    def test_observed_variants_never_count_as_automatic_finishes(self):
        paths = self.receipts()
        observations = self.root / "observations.json"
        row = dict(track=self.track, car=self.cars[1], mode="trial", gearbox="gear-a", difficulty="level-b",
                   unlock="path-x", evidence="observation-7")
        data = dict(archives="a" * 64, cases=[row, dict(row, gearbox="gear-b", unlock="path-y")])
        races.publish(observations, data)
        report = reports.summary(self.root, self.expected, paths, observations)
        self.assertTrue(report["passed"])
        self.assertEqual(report["finished"], 4)
        cases = report["receipt_check"]["observed_cases"]
        self.assertEqual((cases["planned"], cases["undocumented_pairs"], cases["skipped"]), (2, 1, 2))
        self.assertEqual((cases["attempted"], cases["finished"]), (0, 0))
        data["cases"].extend([dict(row, evidence="other"), dict(row, car="unknown"), dict(row, unlock="")])
        races.publish(observations, data)
        report = reports.summary(self.root, self.expected, paths, observations)
        cases = report["receipt_check"]["observed_cases"]
        self.assertFalse(report["passed"])
        self.assertEqual((cases["duplicates"], cases["invalid"]), (1, 2))
        with self.assertRaisesRegex(ValueError, "both receipts"):
            reports.summary(self.root, self.expected, observations=observations)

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

    def test_account_for_the_same_finish_bounds_in_rechecks(self):
        for frames, finish, valid in REPLAY_CLOCKS:
            with self.subTest(frames=frames, finish=finish):
                win = dict(self.win, frames=frames, poses=frames * 4, finish=finish, lap_times=[finish])
                self.first["attempts"][0]["races"] = [win, win]
                races.publish(self.root / "0/case.json", races.checkpoint(self.inputs, self.first))
                races.publish(self.root / "results.json", self.total)
                report = reports.summary(self.root, self.expected)
                self.assertEqual(report["passed"], valid)
                self.assertEqual((report["finished"], report["rejected"]), (4, 0) if valid else (2, 2))

    def test_rejects_duplicate_wrong_catalogue_and_short_trace(self):
        case = self.root / "1/case.json"
        races.publish(case, races.checkpoint(self.inputs, self.first))
        self.assertEqual(reports.summary(self.root, self.expected)["rejected"], 2)
        self.last["attempts"][0]["races"] = [{"trace": "a" * 64}] * 2
        races.publish(case, races.checkpoint(self.inputs, self.last))
        self.assertEqual(reports.summary(self.root, self.expected)["rejected"], 2)
        races.publish(self.expected, dict(tracks=[self.track], cars=[self.cars[0]]))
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
