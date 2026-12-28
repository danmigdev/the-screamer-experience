"""Repeatability checks on invented single-car PTRC records."""

import contextlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "s2"))
import s2_driving_probe as probe


class DrivingProbeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "probe.bin"
        self.data = np.zeros((probe.SAMPLES, 1 + len(probe.FIELDS)), dtype="<f4")
        self.data[:, 0] = np.maximum(0, np.arange(1, probe.SAMPLES + 1) / 60 - 3)
        self.data[:, 1] = self.data[:, 0] * 2
        self.write()

    def write(self, fields=probe.FIELDS, cars=1):
        names = ("\0".join(fields) + "\0").encode()
        header = struct.pack("<4s4I", b"PTRC", 1, cars, len(fields), len(names))
        self.path.write_bytes(header + names + self.data.tobytes())

    def run_record(self, controls="same"):
        return dict(data=probe.samples(self.path), trace=probe.digest(self.path), input=controls)

    def test_exact_repeat_and_measurable_variance(self):
        a = self.run_record()
        self.assertTrue(probe.compare([a, a])["passed"])
        self.data[350, 1] += 2
        self.write()
        report = probe.compare([a, self.run_record()])
        self.assertFalse(report["passed"])
        self.assertAlmostEqual(report["max_abs_delta"]["v"], 2, places=5)
        self.assertAlmostEqual(report["max_population_variance"]["v"], 1, places=5)
        self.assertFalse(probe.compare([a, dict(a, trace="different")])["passed"])

    def test_controls_cannot_be_confused_with_simulation_deviation(self):
        with self.assertRaisesRegex(ValueError, "input histories"):
            probe.compare([self.run_record("A"), self.run_record("B")])
        with self.assertRaisesRegex(ValueError, "two repetitions"):
            probe.compare([self.run_record()])

    def test_only_one_identical_render_setup_record_can_be_removed(self):
        baseline = probe.capture(self.path)
        with self.assertRaisesRegex(ValueError, "sample count"):
            probe.capture(self.path, rendered=True)
        self.data = np.vstack((self.data[0], self.data))
        self.write()
        with self.assertRaisesRegex(ValueError, "sample count"):
            probe.capture(self.path)
        rendered = probe.capture(self.path, rendered=True)
        self.assertEqual(rendered["raw_trace"], probe.digest(self.path))
        self.assertNotEqual(rendered["raw_trace"], baseline["trace"])
        self.assertEqual(rendered["trace"], baseline["trace"])
        np.testing.assert_array_equal(rendered["data"], baseline["data"])
        self.data[0, 3] = 1
        self.write()
        with self.assertRaisesRegex(ValueError, "setup pose"):
            probe.capture(self.path, rendered=True)
        self.data[0] = self.data[1]
        self.data[310, 0] = self.data[309, 0]
        self.write()
        with self.assertRaisesRegex(ValueError, "clock"):
            probe.capture(self.path, rendered=True)

    def test_renderer_must_confirm_every_frame(self):
        done = mock.Mock(returncode=0, stdout=b"input script\nRendered 720 frames, final mode Off")
        with mock.patch.object(probe.subprocess, "run", return_value=done) as run:
            with self.assertRaisesRegex(ValueError, "frame count"):
                probe.attempt(self.path, self.path, 0, probe.PROBES["brake"], rendered=True)
        command = run.call_args.args[0]
        self.assertNotIn("--sim-only", command)
        self.assertEqual(command[command.index("--frames") + 1], str(probe.SAMPLES))
        self.assertEqual(command[command.index("--music") + 1], "off")

    def test_require_the_complete_script_and_scripted_race(self):
        commands = probe.PROBES["brake"]
        start = b"[info]  [race] single player, 1 laps, 1 cars, input script"

        def result(command, **kwargs):
            script = command[command.index("--input-script") + 1]
            receipt = f"[info]  Input script {script}: {len(commands)} lines".encode()
            lines = {
                "valid": [receipt, start],
                "partial": [f"[info]  Input script {script}: {len(commands) - 1} lines".encode(), start],
                "wrong file": [receipt.replace(b"controls.txt", b"other.txt"), start],
                "duplicate": [receipt, receipt, start],
                "absent": [start],
                "unconfirmed": [receipt],
                "different driver": [receipt, start.replace(b"input script", b"autopilot")],
                "conflicting": [receipt, start, start.replace(b"input script", b"autopilot")],
            }[case]
            lines.append(f"[info]  Rendered {probe.SAMPLES} frames, final mode Off".encode())
            return mock.Mock(returncode=0, stdout=b"\r\n".join(lines))

        with mock.patch.object(probe.subprocess, "run", side_effect=result), \
                mock.patch.object(probe, "capture", return_value={"trace": "same"}) as capture:
            for rendered in (False, True):
                case = "valid"
                row = probe.attempt(self.path, self.path, 0, commands, rendered=rendered)
                self.assertEqual(row["trace"], "same")
                for case in ("partial", "wrong file", "duplicate", "absent", "unconfirmed",
                             "different driver", "conflicting"):
                    with self.subTest(case=case, rendered=rendered), self.assertRaisesRegex(ValueError, "script"):
                        probe.attempt(self.path, self.path, 0, commands, rendered=rendered)
            self.assertEqual(capture.call_count, 2)

    def test_render_difference_fails_even_when_all_headless_repeats_pass(self):
        a = self.run_record()
        self.data[310, 1] += 1
        self.write()
        b = dict(self.run_record(), raw_trace="raw")
        target = self.root / "result"
        def fake_run(*args, rendered=False):
            return b if rendered else a
        with mock.patch.object(probe.content_index, "read_header", return_value={"model_by_owner": {0: "test"}}), \
                mock.patch.object(probe, "attempt", side_effect=fake_run), contextlib.redirect_stdout(io.StringIO()):
            code = probe.main([str(self.path), str(self.path), str(target), "--owner", "0", "--compare-rendered"])
        report = json.loads((target / "probe.json").read_bytes())
        self.assertEqual(code, 1)
        self.assertFalse(report["passed"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(set(report["rendered"]["results"]), set(probe.PROBES))
        for name, result in report["rendered"]["results"].items():
            self.assertTrue(report["results"][name]["passed"])
            self.assertFalse(result["passed"])
            self.assertAlmostEqual(result["max_abs_delta"]["v"], 1, places=5)
            self.assertEqual(result["raw_rendered_sha256"], "raw")

    def test_report_rejects_truncation_or_an_extra_partial_record(self):
        original = self.path.read_bytes()
        for data in (original[:15], original[:-1], original[:-4], original + b"more"):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                probe.samples(self.path)

    def test_metadata_and_clock_are_checked(self):
        self.write(cars=2)
        with self.assertRaisesRegex(ValueError, "single-car"):
            probe.samples(self.path)
        self.write(fields=probe.FIELDS[:-1] + ("v",))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            probe.samples(self.path)
        self.data[310, 0] = self.data[309, 0]
        self.write()
        with self.assertRaisesRegex(ValueError, "clock"):
            probe.samples(self.path)
        self.data[-1, 1] = np.nan
        self.write()
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            probe.samples(self.path)

    def test_unavailable_owner_never_launches(self):
        target = self.root / "out"
        with mock.patch.object(probe.content_index, "read_header", return_value={"model_by_owner": {0: "test"}}), \
                mock.patch.object(probe, "attempt") as attempt, contextlib.redirect_stdout(io.StringIO()):
            code = probe.main([str(self.path), str(self.path), str(target), "--owner", "1"])
        self.assertEqual(code, 1)
        attempt.assert_not_called()
        self.assertFalse(json.loads((target / "probe.json").read_bytes())["passed"])


if __name__ == "__main__":
    unittest.main()
