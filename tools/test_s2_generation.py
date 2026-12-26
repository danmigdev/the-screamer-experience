"""S2 developer reproducibility checks with invented byte streams and metadata."""

import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import safe_scrdat
from s2 import s2_generation as generation


class GenerationChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.inventory = self.root / "inventory.csv"
        self.data = self.root / "data"
        self.members = {"ONE.BIN": b"first", "TWO.BIN": b"second"}
        self.archives = SimpleNamespace(dat=safe_scrdat, RESOURCES={"GFX"},
                                        media=SimpleNamespace(REQUIRED={"GFX/TEST.DAT": ()}),
                                        required_members=lambda archive: set(self.members))
        folder = self.data / "GFX" / "TEST"
        folder.mkdir(parents=True)
        for name, value in self.members.items():
            (folder / name).write_bytes(value)
        self.write_rows(list(self.members))

    def write_rows(self, names):
        with self.inventory.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow("archive member ext packed size storage magic sha256".split())
            for name in names:
                data = self.members[name]
                writer.writerow(("GFX/TEST.DAT", name, ".BIN", len(data), len(data), "stored", data[:8].hex(),
                                 hashlib.sha256(data).hexdigest()))

    def sources(self):
        return generation.source_inventory(self.inventory, self.data, self.archives)

    def test_inventory_order_and_extracted_bytes(self):
        first = generation.key(self.sources())
        self.write_rows(sorted(self.members, reverse=True))
        self.assertEqual(generation.key(self.sources()), first)
        (self.data / "GFX/TEST/ONE.BIN").write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.sources()

    def test_duplicate_missing_and_extra_members(self):
        self.write_rows(["ONE.BIN", "ONE.BIN"])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.sources()
        self.write_rows(["ONE.BIN"])
        with self.assertRaisesRegex(ValueError, "missing"):
            self.sources()
        self.write_rows(list(self.members))
        (self.data / "extra.bin").write_bytes(b"unexpected")
        with self.assertRaisesRegex(ValueError, "unexpected"):
            self.sources()

    def test_layout_and_tier_invalidation(self):
        files = {"GFX/CARSX/SHARED": "abc", "GFX/LOOPH01/A": "day", "GFX/LOOPH11/A": "night",
                 "DATA/LOOP/B": "shared", "GFX/OTHERH01/C": "other"}

        def cpu(recipe="v1", edition="abc", roster="first", night=False):
            return generation.cpu_key(recipe, edition, files, "LOOP", night, roster)

        first = cpu()
        files["GFX/OTHERH01/C"] = "unrelated"
        self.assertEqual(cpu(), first)
        night = cpu(night=True)
        files["GFX/LOOPH01/A"] = "modified"
        self.assertEqual(cpu(night=True), night)
        self.assertNotEqual(cpu(), first)
        self.assertEqual(len({cpu(), cpu(recipe="v2"), cpu(edition="def"), cpu(roster="second")}), 4)
        hd = generation.hd_key("v1", first, "original")
        self.assertNotEqual(generation.hd_key("v1", first, "changed"), hd)
        self.assertNotEqual(generation.hd_key("v1", cpu(), "original"), hd)
        files["GFX/CARSX/SHARED"] = "modified"
        self.assertNotEqual(cpu(night=True), night)

    def test_interrupted_hd_leaves_cpu_reusable(self):
        (self.root / "scene").write_bytes(b"invented")
        (self.root / "table").write_bytes(b"first")
        cpu = generation.record(self.root, ["scene"], "cpu")
        previous = dict(format=generation.FORMAT, version=1, game="s2", units={"cpu": cpu})
        with self.assertRaisesRegex(ValueError, "missing"):
            generation.record(self.root, ["table", "atlas"], "hd")
        (self.root / "atlas").write_bytes(b"second")
        hd = generation.record(self.root, ["table", "atlas"], "hd")
        complete = dict(previous, units={"cpu": cpu, "hd": hd})
        self.assertEqual(generation.compare(complete, previous), {"hd": "no reference"})
        self.assertFalse(generation.compare(complete, json.loads(generation.canonical(complete))))
        (self.root / "table").write_bytes(b"damaged")
        changed = generation.record(self.root, ["table", "atlas"], "hd")
        self.assertEqual(generation.compare(dict(previous, units={"cpu": cpu, "hd": changed}), complete),
                         {"hd": "output bytes changed"})
        with self.assertRaisesRegex(ValueError, "reference"):
            generation.compare(complete, dict(previous, game="other"))

    def test_interrupted_hd_does_not_invalidate_checked_cpu_pair(self):
        track = SimpleNamespace(__file__=str(self.root / "tools/s2/s2_track.py"), TRACKS=["PARK"],
                                optional_night_absent=lambda *args: True)
        cars = SimpleNamespace(DEFAULT_CARS=[(7, 1)], TEAMS=[7], MODELS=[1])
        first = "S2PARKD"
        for suffix in (".scrm", "_cars2.scrm", "_lamps.json", "_lights.bin", "_surf.json"):
            (self.root / (first + suffix)).write_bytes(b"fixture")

        def header(path, outline):
            slot = "2" if path.stem.endswith("_cars2") else "1"
            return {"model_by_owner": {0: "s2_7" + slot}}

        checks = SimpleNamespace(check_sources=lambda *a: (), check_export=lambda *a: None,
                                 content_index=SimpleNamespace(read_header=header),
                                 check_hd=mock.Mock(side_effect=ValueError("incomplete pack")))
        with mock.patch.dict(sys.modules, {"s2_cars": cars, "s2_track": track, "s2_checks": checks}):
            inputs = (self.data, self.root, "fixture", self.sources(), "test-recipe")
            cpu, errors = generation.audit(*inputs, "cpu")
            self.assertEqual(errors, {})
            hd, failures = generation.audit(*inputs, "offline-hd")
            self.assertEqual(set(failures), {"offline-hd/" + first, "offline-hd/" + first + "_cars2"})
            self.assertEqual(hd["units"], cpu["units"])
            self.assertEqual(list(hd["units"]), ["cpu/" + first])
            (self.root / (first + "_cars2.scrm")).unlink()
            stale, failures = generation.audit(*inputs, "offline-hd")
            self.assertFalse(stale["units"])
            self.assertEqual(list(failures), ["cpu/" + first])
            self.assertEqual(checks.check_hd.call_count, 2)

    def test_transitive_imports_and_pins(self):
        tools = self.root / "tools"
        (tools / "s2").mkdir(parents=True)
        (tools / "s2/worker.py").write_text("from s2 import child\n", encoding="utf-8")
        (tools / "s2/child.py").write_text("def lazy():\n    import helper\n", encoding="utf-8")
        (tools / "helper.py").write_text("import json\n", encoding="utf-8")
        (tools / "requirements.txt").write_text("fixture\n", encoding="utf-8")
        stages = {"cpu": ["s2/worker.py"]}
        names = generation.closure(tools, stages["cpu"])
        self.assertEqual(names, {"s2/worker.py", "s2/child.py", "helper.py"})
        lock = generation.load(generation.RECIPE)
        lock.update(stages=stages, toolchain={"fixture": 1},
                    tools={name: generation.digest(tools / name) for name in names | {"requirements.txt"}})
        with mock.patch.object(generation, "STAGES", stages), mock.patch.object(
                generation, "environment", return_value={"fixture": 1}):
            self.assertEqual(generation.verify_lock(tools, lock), generation.key(lock))
            with self.assertRaisesRegex(ValueError, "environment"):
                generation.verify_lock(tools, dict(lock, toolchain={"fixture": 2}))
            (tools / "helper.py").write_text("import sys\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "differs from pin"):
                generation.verify_lock(tools, lock)
            (tools / "helper.py").write_text("import absent_module\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing dependency"):
                generation.verify_lock(tools, lock)

    def test_committed_lock_integrates_with_candidate_tools(self):
        tools = generation.HERE.parent
        lock = generation.load(generation.RECIPE)
        self.assertEqual(lock["driver"], generation.digest(Path(generation.__file__)))
        self.assertEqual(lock["stages"], generation.STAGES)
        self.assertEqual(lock["tools"]["requirements.txt"], generation.digest(tools / "requirements.txt"))
        # The independent branch is based on the S1 tag. The full candidate
        # contains all three prerequisite contributions.
        if not (tools / "s2/s2_checks.py").is_file() or not (tools / "s2/s2_media.py").is_file():
            self.skipTest("integrate #347, #348 and #352 to validate the candidate lock")
        with mock.patch.object(generation, "environment", return_value=lock["toolchain"]):
            self.assertEqual(generation.verify_lock(tools, lock), generation.key(lock))


if __name__ == "__main__":
    unittest.main()
