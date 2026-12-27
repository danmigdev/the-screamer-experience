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
