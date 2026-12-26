"""Invented launch cases for the installed S2 probe harness."""

import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from s2 import s2_installed_smoke as smoke


class InstalledProbes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.sel = dict(id="a"*64, tier="cpu")
        self.version = self.root / "s2-local/versions" / self.sel["id"]
        (self.version / "tracks").mkdir(parents=True)
        (self.version / "tracks/grid.scrm").write_bytes(b"fixture")
        (self.version / "content-index.json").write_text('{"game":"fixture"}')
        self.case = dict(track="track", car="test", file="tracks/grid.scrm", owner=3, hd=False)
        self.trace = struct.pack("<5I", 0x43525450, 1, 4, 1, 2) + b"x\0" + b"\1" * (481*5*4)
        self.ok = b"Body check: synthetic, 0 of 1924 car-frames beyond 250 mm [PASS]"

    def test_trace_requires_complete_length_and_body_result(self):
        self.assertEqual(smoke.trace_digest(self.trace, self.ok), hashlib.sha256(self.trace).hexdigest())
        for data, log in ((self.trace[:-4], self.ok), (self.trace, b"[PASS]"),
                          (self.trace, self.ok.replace(b"0 of", b"10 of")), (self.trace, self.ok+b"\n[error]")):
            with self.assertRaises(ValueError):
                smoke.trace_digest(data, log)

    def test_probe_uses_the_resolved_owner_and_private_profile(self):
        def run(args, cwd, **kwargs):
            self.assertEqual(args[args.index("--player-car")+1], "3")
            self.assertEqual(args[args.index("--music")+1], "off")
            self.assertEqual(args[args.index("--track")+1], self.version / self.case["file"])
            self.assertFalse(Path(cwd).is_relative_to(self.root))
            (Path(cwd) / "probe.bin").write_bytes(self.trace)
            return mock.Mock(stdout=self.ok)
        with mock.patch.object(smoke.subprocess, "run", side_effect=run):
            self.assertIn("trace", smoke.probe("engine", self.version, self.case))

    def test_gpu_requires_the_hd_texture_path(self):
        state = dict(self.sel, format="tse-s2-selection", schema=1, tier="gpu")
        with mock.patch.object(smoke.subprocess, "run", return_value=mock.Mock(stdout=json.dumps(state).encode())):
            self.assertEqual(smoke.checked_selection("engine", self.root), state)
        def run(args, cwd, **kwargs):
            (Path(cwd) / "probe.bin").write_bytes(self.trace)
            return mock.Mock(stdout=self.ok)
        with mock.patch.object(smoke.subprocess, "run", side_effect=run):
            self.assertIn("error", smoke.probe("engine", self.version, dict(self.case, hd=True)))

    def test_invalid_path_and_missing_data_never_launch(self):
        (self.version / "other.scrm").write_bytes(b"fixture")
        with mock.patch.object(smoke.subprocess, "run") as run:
            for file in ("tracks/../other.scrm", "tracks/missing.scrm"):
                self.assertIn("error", smoke.probe("engine", self.version, dict(self.case, file=file)))
            run.assert_not_called()

    def test_invalid_coverage_or_tier_prevents_launch(self):
        with mock.patch.object(smoke, "checked_selection", return_value=self.sel), \
             mock.patch.object(smoke, "probe") as run:
            for preflight in (dict(passed=False, cases=[self.case]), dict(passed=True, cases=[]),
                              dict(passed=True, cases=[dict(self.case, hd=True)])):
                with mock.patch.object(smoke.s2_coverage, "coverage", return_value=preflight):
                    with self.assertRaisesRegex(ValueError, "preflight"):
                        smoke.verify("engine", self.root, b"{}", 1)
            run.assert_not_called()

    def test_concurrent_publication_invalidates_report(self):
        with mock.patch.object(smoke, "checked_selection", side_effect=[self.sel, dict(self.sel, id="b"*64)]), \
             mock.patch.object(smoke.s2_coverage, "coverage", return_value=dict(passed=True, cases=[self.case])), \
             mock.patch.object(smoke, "probe", return_value=dict(self.case, trace="ok")):
            with self.assertRaisesRegex(ValueError, "changed"):
                smoke.verify("engine", self.root, json.dumps({}).encode(), 1)


if __name__ == "__main__":
    unittest.main()
