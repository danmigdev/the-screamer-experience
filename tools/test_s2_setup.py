"""Checks for isolated S2 setup. No game media or user installation required."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import build_s2_payload as payload

INTEGRATED = (TOOLS / "s2/s2_generation.py").is_file()
if INTEGRATED:
    from s2 import s2_setup as worker

ENGINE = os.environ.get("TSE_S2_SETUP_TEST_EXE")


class SetupPayload(unittest.TestCase):
    def test_unapproved_recipe_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe = root / "s2/recipes/developer_v1.json"
            recipe.parent.mkdir(parents=True)
            recipe.write_text('{"schema":1}', encoding="ascii")
            with self.assertRaisesRegex(ValueError, "unapproved"):
                payload.files(root)

    @unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
    def test_deterministic_separate_payload(self):
        files = payload.files()
        self.assertIn("tools/s2/s2_generate.py", files)
        self.assertIn("tools/s2/s2_setup.py", files)
        self.assertNotIn("tools/s1_generate.py", files)
        self.assertTrue(all(name.startswith("tools/") and ".." not in name for name in files))
        self.assertEqual(payload.generation_zip(files), payload.generation_zip(payload.files()))


@unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
class Staging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.source = self.base / "source"
        self.source.mkdir()
        self.output = self.base / "candidate"
        self.data = b"invented geometry"
        (self.source / "grid.scrm").write_bytes(self.data)
        self.files = {"grid.scrm": hashlib.sha256(self.data).hexdigest()}
        self.snap = dict(source="from", recipe="tools", tier="cpu", units={"cpu/grid": dict(files=self.files)})
        quiet = mock.patch.object(worker, "progress")
        quiet.start()
        self.addCleanup(quiet.stop)

    def test_alias_or_escape_never_staged(self):
        for name in ("../escape", "folder/file", "drive:ads", "trailing.", "GRID.SCRM"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                worker.expected_files(dict(units={"x": dict(files={**self.files, name: "test"})}))

    def test_low_disk_preserves_previous_index(self):
        old = self.base / "current.json"
        old.write_bytes(b"previous")
        with mock.patch.object(worker.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(OSError, "disk"):
                worker.stage(self.source, self.output, self.snap)
        self.assertFalse(self.output.exists())
        self.assertEqual(old.read_bytes(), b"previous")

    def test_source_mutation_before_copy_blocks_receipt(self):
        (self.source / "grid.scrm").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            worker.stage(self.source, self.output, self.snap)
        self.assertFalse((self.output / "receipt.json").exists())

    def test_staged_copy_is_independent(self):
        index = {"tracks": ["grid"], "cars": ["one", "two"]}
        with mock.patch.object(worker, "make_index", return_value=index):
            receipt = worker.stage(self.source, self.output, self.snap)
        (self.source / "grid.scrm").write_bytes(b"different")
        self.assertEqual((self.output / "tracks/grid.scrm").read_bytes(), self.data)
        self.assertEqual(json.loads((self.output / "content-index.json").read_bytes()), index)
        self.assertEqual([x["path"] for x in receipt["files"]], ["tracks/grid.scrm", "content-index.json"])
        self.assertFalse((self.base / "current.json").exists())

    def test_source_identity_covers_each_archive(self):
        archives = mock.Mock()
        archives.media.identify.return_value.selected.root = "."
        archives.inspect_set.return_value = {"x": ([], b"one"), "y": ([], b"two")}
        first = worker.check_archives(archives, {}, None)[2]
        archives.inspect_set.return_value["y"] = ([], b"changed")
        self.assertNotEqual(first, worker.check_archives(archives, {}, None)[2])


@unittest.skipUnless(ENGINE, "requires a local s2setup build")
class NativeSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slot = self.root / "s2-local"
        self.current = self.root / "current.json"
        self.current.write_bytes(b"existing S1 selection")

    def call(self, *args, ok=False):
        result = subprocess.run([ENGINE, *args], cwd=self.root, timeout=30, capture_output=True,
                                env=dict(os.environ, LOCALAPPDATA=str(self.root), APPDATA=str(self.root)))
        self.assertEqual(result.returncode, 0 if ok else 1, (result.stdout, result.stderr))
        self.assertEqual(self.current.read_bytes(), b"existing S1 selection")

    def test_requires_explicit_root_and_source(self):
        self.call("--install-s2", "--originals", self.root)
        self.call("--install-s2", "--install-root", self.root)
        self.call("--install-s2", "--install-root", self.root, "--originals", self.root)
        self.call("--install-s2-check", "--install-root", self.root, "--s2-tier", "cpu")
        self.assertFalse(self.slot.exists())

    def test_does_not_adopt_unowned_directory(self):
        self.slot.mkdir()
        protected = self.slot / "current.json"
        protected.write_bytes(b"do not replace")
        self.call("--install-s2-detach", "--install-root", self.root)
        self.assertEqual(protected.read_bytes(), b"do not replace")

    def test_invalid_selection_and_reversible_detach(self):
        self.slot.mkdir()
        (self.slot / "owner.json").write_text('{"format":"tse-s2-root","schema":1}', encoding="ascii")
        pointer = self.slot / "current.json"
        pointer.write_text('{"format":"tse-s2-selection","schema":1,"id":"../other"}', encoding="ascii")
        self.call("--install-s2-check", "--install-root", self.root)
        folder = self.slot / "versions" / "test"
        folder.mkdir(parents=True)
        record = folder / "receipt.json"
        record.write_bytes(b"unverified")
        pointer.write_text('{"format":"tse-s2-selection","schema":1,"id":"test"}', encoding="ascii")
        self.call("--install-s2-check", "--install-root", self.root)
        self.call("--install-s2-detach", "--install-root", self.root, ok=True)
        self.assertNotIn("id", json.loads(pointer.read_bytes()))
        self.assertEqual(record.read_bytes(), b"unverified")
        self.call("--install-s2-check", "--install-root", self.root)


if __name__ == "__main__":
    unittest.main()
