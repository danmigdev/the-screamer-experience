"""Restart tests for the S2 developer runner. Workers and source data are invented."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import safe_scrdat
from s2 import s2_generate as runner


class OfflineRunnerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root, self.data, self.tools = base / "out", base / "data", base / "tools"
        self.inventory = base / "inventory.csv"
        self.inventory.write_text("invented inventory\n", encoding="utf-8")
        self.tools.mkdir()
        self.data.mkdir()
        self.rows = {"DATA/ALPHA/TEST": "first", "DATA/BETA/TEST": "second"}
        self.enterContext(mock.patch.object(runner.pin, "source_inventory", side_effect=lambda *a: dict(self.rows)))
        self.enterContext(mock.patch.dict(sys.modules, {
            "s2dat": SimpleNamespace(dat=safe_scrdat),
            "s2_cars": SimpleNamespace(DEFAULT_CARS=[(8, 1)], MODELS=[1], TEAMS=[8]),
            "s2_track": SimpleNamespace(TRACKS=["ALPHA", "BETA"], optional_night_absent=lambda *a: True),
            "s2_checks": SimpleNamespace(),
        }))
        self.built = []

    def make(self, tier="offline-hd", edition="fixture", jobs=1):
        args = SimpleNamespace(edition=edition, data=self.data, tier=tier, jobs=jobs, inventory=self.inventory,
                               output=self.root)
        obj = runner.Runner(args, self.tools, "fixture-recipe")

        def worker(job, stage):
            self.built.append(job.label)
            for name in job.names:
                (stage / name).write_bytes((job.key + name).encode("ascii"))

        def audit(tracks):
            for record in obj.records.values():
                for name, digest in record["files"].items():
                    self.assertEqual(runner.pin.digest(tracks / name), digest)
            return {"units": obj.records, "tier": obj.tier}, {}

        obj.build, obj.verify = worker, audit
        return obj

    def execute(self, obj):
        stream = io.StringIO()
        with redirect_stdout(stream):
            obj.run()
        return [json.loads(line) for line in stream.getvalue().splitlines()]

    def test_warm_and_selective_invalidation(self):
        events = self.execute(self.make(jobs=2))
        self.assertEqual(events[-1]["event"], "complete")
        self.assertEqual(events[-1]["total"], 6)
        self.assertEqual(len(self.built), 6)
        old = (self.root / "snapshot.json").read_bytes()
        self.built.clear()
        warm = self.execute(self.make())
        self.assertEqual(sum(event["event"] == "reused" for event in warm), 6)
        self.assertFalse(self.built)
        self.assertEqual(old, (self.root / "snapshot.json").read_bytes())
        self.rows["DATA/ALPHA/TEST"] = "modified"
        self.execute(self.make())
        self.assertEqual(self.built, ["cpu/S2ALPHAD", "offline-hd/S2ALPHAD", "offline-hd/S2ALPHAD_cars2"])
        self.built.clear()
        self.execute(self.make(edition="other"))
        self.assertEqual(len(self.built), 6)

    def test_interrupted_pack_and_explicit_cpu_fallback(self):
        obj = self.make()
        worker = obj.build

        def interrupt(job, stage):
            if job.stem == "S2BETAD_cars2":
                (stage / job.names[0]).write_bytes(b"partial")
                raise ValueError("interrupted")
            worker(job, stage)

        obj.build = interrupt
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.execute(obj)
        self.assertFalse((self.root / "snapshot.json").exists())
        self.assertFalse((self.root / "tracks").exists())
        self.built.clear()
        self.execute(self.make())
        self.assertEqual(self.built, ["offline-hd/S2BETAD_cars2"])
        self.assertEqual(len(list((self.root / "tracks").glob("*_hd.bin"))), 4)
        self.built.clear()
        self.execute(self.make(tier="cpu"))
        self.assertFalse(self.built)
        self.assertFalse(list((self.root / "tracks").glob("*_hd.bin")))
        self.assertEqual(len(list((self.root / "tracks").glob("*.scrm"))), 4)
        self.execute(self.make())
        self.assertFalse(self.built)

    def test_truncated_record_and_corrupt_pack_are_rebuilt(self):
        obj = self.make()
        self.execute(obj)
        self.built.clear()
        (obj.cpu[0].slot(self.root) / "record.json").write_text("{")
        (self.root / "cache/offline-hd-S2BETAD/S2BETAD_hd.png").write_bytes(b"corrupt")
        self.execute(self.make())
        self.assertEqual(self.built, ["cpu/S2ALPHAD", "offline-hd/S2BETAD"])

    def test_audit_failure_preserves_prior_publication(self):
        self.execute(self.make(tier="cpu"))
        previous = (self.root / "snapshot.json").read_bytes()
        obj = self.make()
        obj.verify = lambda *a: ({}, {"bad": "validator rejected"})
        with self.assertRaisesRegex(ValueError, "validator rejected"):
            self.execute(obj)
        self.assertEqual((self.root / "snapshot.json").read_bytes(), previous)
        self.assertFalse(list((self.root / "tracks").glob("*_hd.bin")))

    def test_snapshot_rename_failure_restores_tracks_and_completion_signal(self):
        self.execute(self.make(tier="cpu"))
        old = (self.root / "snapshot.json").read_bytes()
        original = Path.rename

        def fail_snapshot(path, target):
            if path.name == "snapshot.json" and target.name == "snapshot.json":
                raise OSError("injected snapshot failure")
            return original(path, target)

        with mock.patch.object(Path, "rename", fail_snapshot), self.assertRaisesRegex(OSError, "snapshot failure"):
            self.execute(self.make())
        self.assertEqual(old, (self.root / "snapshot.json").read_bytes())
        self.assertFalse(list((self.root / "tracks").glob("*_hd.bin")))
        self.built.clear()
        self.execute(self.make())
        self.assertFalse(self.built)

    def test_source_change_after_worker_prevents_checkpoint(self):
        obj = self.make()
        obj.build = runner.Runner.build.__get__(obj)
        job = obj.cpu[0]

        def mutate(*args):
            self.rows["DATA/ALPHA/TEST"] = "changed while running"

        with mock.patch.object(runner, "execute", side_effect=mutate), self.assertRaisesRegex(ValueError, "source changed"):
            runner.checkpoint(self.root, job, obj.build)
        self.assertFalse(job.slot(self.root).exists())

    def test_unowned_root_overlaps_and_unknown_checkpoint_files(self):
        self.root.mkdir()
        private = self.root / "private.txt"
        private.write_text("preserve")
        with self.assertRaisesRegex(ValueError, "runner-owned"):
            self.make()
        self.assertEqual(private.read_text(), "preserve")
        for path in (self.tools / "target", self.data / "target", self.data.parent):
            with self.assertRaisesRegex(ValueError, "separate"):
                runner.private_root(path, self.data, self.inventory, self.tools, safe_scrdat)
        self.root = self.root.parent / "valid"
        obj = self.make(tier="cpu")
        self.execute(obj)
        unowned = obj.cpu[0].slot(self.root) / "unexpected.txt"
        unowned.write_text("preserve")
        with self.assertRaisesRegex(RuntimeError, "unmanaged"):
            self.execute(self.make())
        self.assertEqual(unowned.read_text(), "preserve")

    def test_lock_released_after_exception(self):
        self.make()
        marker = self.root / ".owner"
        with self.assertRaisesRegex(RuntimeError, "interruption"):
            with runner.exclusive(marker):
                with self.assertRaises((ValueError, OSError)):
                    with runner.exclusive(marker):
                        self.fail("concurrent lock")
                raise RuntimeError("interruption")
        with runner.exclusive(marker):
            self.assertTrue(marker.exists())

    def test_frozen_commands_bind_source_palette_and_roster(self):
        cpu = runner.Job("ALPHA", True, "S2ALPHAN", "key")
        args = runner.command(self.tools, self.data, cpu, self.root, [(8, 1), (8, 2)])
        self.assertEqual(args[:4], [sys.executable, "-B", "-I", "-u"])
        self.assertEqual(args[-3:], ["--cars2", "8.1,8.2", "--night"])
        pack = runner.Job("ALPHA", True, "S2ALPHAN", "key", "S2ALPHAN_cars2")
        args = runner.command(self.tools, self.data, pack, self.root, [], "scene.scrm")
        self.assertIn("--cpu-upscale", args)
        self.assertEqual(args[args.index("--mlb") + 1], str(self.data / "GFX/ALPHAH11/ALPHA.MLB"))
        self.assertNotIn("--upscayl", args)


if __name__ == "__main__":
    unittest.main()
