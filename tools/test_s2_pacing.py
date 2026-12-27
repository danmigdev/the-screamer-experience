"""Synthetic, headless evidence checks. No renderer or installed content."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest

from s2 import s2_pacing as pacing


class PacingEvidence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_folder(self, name="sample", *, gpu=True, first=100.0, trace=b"sample trace", **overrides):
        root = self.root / name
        root.mkdir()
        (root / "frames.csv").write_text(f"frame,sim_s,frame_ms\n1,0.01,{first}\n2,0.02,12\n3,0.03,14\n")
        extra = (",gpuLocalMiB", ",8", ",12") if gpu else ("", "", "")
        (root / "resources.csv").write_text(
            f"s,privateMiB,workingMiB,handles{extra[0]},cpuMs\n0.1,22,32,14{extra[1]},8\n"
            f"0.15,20,30,17{extra[1]},14\n0.22,19,32,17{extra[2]},38\n0.3,18,42,18{extra[2]},40\n")
        (root / "run.log").write_text("[info]  Race geometry in local video memory: 2.5 MiB\n")
        record = dict(engine="f" * 64, driver="10.45", frames=4, split=False, peak_handles=18, peak_private=22,
                      times_ms=dict(median=14, p99=first, max=first), stalls=[[1, first]] if first > 100 else [],
                      render_window_s=[0.11, 0.27], trace=None)
        if trace is not None:
            names = trace + b"\0"
            trace = struct.pack("<4s4I", b"PTRC", 1, 1, 1, len(names)) + names + bytes(5 * 8)
            (root / "race.ptrc").write_bytes(trace)
            record.update(trace=hashlib.sha256(trace).hexdigest())
        record.update(overrides)
        (root / "summary.json").write_text(json.dumps(record))
        return root

    def test_includes_first_interval_and_separates_memory_samples(self):
        result = pacing.compare(self.run_folder())
        self.assertTrue(result["passed"])
        row = result["runs"][0]
        self.assertEqual((row["intervals"], row["first_ms"], row["over_100_ms"]), (3, 100, 0))
        usage = row["resources"]
        self.assertEqual((usage["peak_private_mib"], usage["peak_handles"], usage["samples"]), (22, 18, 4))
        self.assertAlmostEqual(usage["longest_gap_s"], 0.08)
        self.assertEqual((usage["render_samples"], usage["sampled_cpu_ms"]), (2, 32))
        self.assertEqual((usage["peak_local_gpu_mib"], row["largest_geometry_upload_mib"]), (12, 2.5))
        result = pacing.compare(self.run_folder("stall", first=100.001))
        self.assertFalse(result["passed"])
        self.assertEqual(result["runs"][0]["stalls"], [[1, 100.001]])

    def test_isolated_or_disjoint_samples_cannot_establish_render_coverage(self):
        run = self.run_folder()
        samples = run / "resources.csv"
        samples.write_text("s,privateMiB,workingMiB,handles,gpuLocalMiB,cpuMs\n0.2,22,30,18,8,7\n")
        self.assertFalse(pacing.compare(run)["complete"])
        for i, window in enumerate((None, [0.31, 0.45], [0.01, 0.25], [0.12, 0.35], [0.11, 0.12])):
            with self.subTest(window=window):
                result = pacing.compare(self.run_folder(str(i), render_window_s=window))
                self.assertFalse(result["complete"])
        # Both endpoints alone could span the whole drive without sampling a single frame.
        samples.write_text("s,privateMiB,workingMiB,handles,gpuLocalMiB,cpuMs\n"
                           "0.01,22,30,18,8,7\n0.4,18,31,16,5,20\n")
        self.assertFalse(pacing.compare(run)["complete"])

    def test_rejects_reversed_window_or_decreasing_process_cpu_time(self):
        with self.assertRaises(ValueError):
            pacing.capture(self.run_folder(render_window_s=[0.30, 0.15]))
        with self.assertRaises(ValueError):
            pacing.memory(io.StringIO("s,privateMiB,workingMiB,handles,cpuMs\n0.01,1,1,2,12\n0.04,2,2,3,7\n"))

    def test_missing_gpu_and_split_parent_are_incomplete(self):
        for folder in (self.run_folder(gpu=False, driver=None), self.run_folder("split", split=True)):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(pacing.main([str(folder)]), 1)
            self.assertNotIn(str(folder), output.getvalue())
            result = json.loads(output.getvalue())
            self.assertFalse(result["complete"])
            self.assertIn("renderer local GPU samples", result["runs"][0]["missing"])
        self.assertEqual(result["runs"][0]["resources"]["process"], "split parent")
        self.assertIn("renderer private memory", result["runs"][0]["missing"])

    def test_inconsistent_rows_and_headers_fail(self):
        header = "s,privateMiB,workingMiB,handles\n"
        for text in (header, header + "0.1,1,1,1\n0.1,1,1,1\n", header + "0.1,inf,2,1",
                     header + "0.1,-1,2,1", header + "0.1,1,2", header + "0,1,2,3,4",
                     "s,privateMiB,geometryMiB,handles\n0,1,2,3\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                pacing.memory(io.StringIO(text))

    def test_changed_summary_or_missing_interval_is_rejected(self):
        for i, change in enumerate((dict(peak_private=42), dict(peak_handles=10), dict(stalls=[[2, 200]]),
                                    dict(frames=5), dict(times_ms=dict(median=12, max=100, p99=100)))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                pacing.capture(self.run_folder(str(i), **change))

    def test_requires_matching_engine_and_independent_trace_for_repeat(self):
        run = self.run_folder()
        self.assertTrue(pacing.compare(run, self.run_folder("repeat"))["traces_match"])
        self.assertFalse(pacing.compare(run, self.run_folder("changed", trace=b"different"))["passed"])
        missing = pacing.compare(run, self.run_folder("absent", trace=None))
        self.assertIsNone(missing["traces_match"])
        self.assertFalse(missing["complete"])
        for other in (run, self.run_folder("alternate", engine="a" * 64), self.run_folder("parent", split=True)):
            with self.assertRaises(ValueError):
                pacing.compare(run, other)
        (run / "race.ptrc").write_bytes(b"stale")
        with self.assertRaisesRegex(ValueError, "trace"):
            pacing.capture(run)

    def test_matching_digest_does_not_replace_missing_initial_pose(self):
        run = self.run_folder()
        trace = run / "race.ptrc"
        trace.write_bytes(trace.read_bytes()[:-8])
        summary = run / "summary.json"
        record = json.loads(summary.read_bytes())
        record["trace"] = hashlib.sha256(trace.read_bytes()).hexdigest()
        summary.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            pacing.capture(run)

    def test_does_not_count_backend_log_allocations_as_renderer_samples(self):
        root = self.run_folder()
        (root / "run.log").write_text("[info]  private 55 MiB allocated\n[error] fallback\n")
        result = pacing.compare(root)
        self.assertIsNone(result["runs"][0]["largest_geometry_upload_mib"])
        self.assertEqual(result["runs"][0]["engine_errors"], 1)
        self.assertFalse(result["passed"])


if __name__ == "__main__":
    unittest.main()
