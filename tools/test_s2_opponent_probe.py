"""Reconcile invented automatic grid logs and physics traces."""

import contextlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from s2 import s2_opponent_probe as probe


class OpponentProbeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.trace = Path(temp.name) / "probe.bin"
        self.log = Path(temp.name) / "run.log"
        self.options = dict(cars=2, seconds=3, window_s=1, min_progress_m=15)
        self.data = np.zeros((181, 9), dtype="<f4")
        self.data[:, 0] = np.arange(181) / 60
        self.data[:, 5] = 1
        self.data[:, 2] = self.data[:, 6] = np.arange(181) / 4
        self.data[30, [3, 7]] = 1
        self.data[30, [4, 8]] = 8
        self.data[60, 7:9] = (1, 3)
        self.summary = ("Start: 2 cars, on the grid\n"
                        "Physics: measured (181 frames, test); contacts: 1 car-car impacts, "
                        "0 car-wall impacts, 0 car-car and 1 car-wall scrapes\n")
        self.write()

    def write(self, names=b"path\0s\0contacts\0maxClosing\0"):
        self.log.write_text(self.summary, encoding="utf-8")
        header = struct.pack("<4s4I", b"PTRC", 1, 2, 4, len(names))
        self.trace.write_bytes(header + names + self.data.tobytes())

    def review(self, **changes):
        return probe.review(self.log, self.trace, **(self.options | changes))

    def test_pair_count_and_isolated_wall_peak(self):
        result = self.review()
        self.assertTrue(result["passed"])
        self.assertEqual(result["contacts"]["wall_scrapes"], 1)
        first, rival = result["slots"]
        self.assertEqual(first["events"], 1)
        self.assertIsNone(first["isolated_peak_s"])
        self.assertEqual(rival["events"], 2)
        self.assertEqual(rival["max_closing_m_s"], 8)
        self.assertEqual(rival["isolated_wall_events"], 1)
        self.assertEqual((rival["isolated_peak_s"], rival["isolated_peak_m_s"]), (1, 3))

    def test_stalled_rival_and_overlapping_windows(self):
        self.data[60:, 6] = self.data[60, 6]
        self.write()
        result = self.review(min_progress_m=.25)
        self.assertFalse(result["passed"])
        first, rival = result["slots"]
        self.assertEqual(first["below_limit_windows"], 0)
        self.assertEqual(rival["window_start_s"], 1)
        self.assertEqual(rival["below_limit_windows"], 61)
        self.assertEqual(rival["longest_below_limit_span_s"], 2)

    def test_final_window_and_exit_status(self):
        args = [str(self.log), str(self.trace), "--cars", "2", "--seconds", "3",
                "--window-s", "1", "--min-progress-m", "15"]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(probe.main(args), 0)
        self.data[-1, 6] -= .25
        self.write()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(probe.main(args), 1)
        self.assertEqual(json.loads(out.getvalue())["slots"][1]["below_limit_windows"], 1)
        self.trace.write_bytes(self.trace.read_bytes()[:-1])
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(probe.main(args), 1)

    def test_unpaired_events_across_frames_are_not_a_car_pair(self):
        self.data[30, 7:9] = 0
        self.data[31, 7:9] = (1, 8)
        self.write()
        with self.assertRaisesRegex(ValueError, "totals"):
            self.review()

    def test_invalid_records_and_clock(self):
        for field, value in ((0, 0), (0, np.nan), (1, 1), (2, np.inf), (3, .5), (3, -1), (4, 6)):
            previous = self.data[1, field]
            self.data[1, field] = value
            self.write()
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.review()
            self.data[1, field] = previous
        self.write(b"path\0s\0contacts\0s\0")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.review()

    def test_wrong_grid_log_totals_and_requested_span(self):
        for changes in (dict(cars=3), dict(seconds=1), dict(window_s=4), dict(window_s=0),
                        dict(min_progress_m=0), dict(min_progress_m=float("nan"))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.review(**changes)
        for log in (self.summary * 2, self.summary.replace("1 car-wall", "2 car-wall"),
                    self.summary + "[error] incomplete"):
            self.log.write_text(log, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.review()


if __name__ == "__main__":
    unittest.main()
