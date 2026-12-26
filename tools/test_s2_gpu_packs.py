"""Opt-in GPU developer overlay tests. No hardware or original inputs needed."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "s2"))
import s2_gpu_packs as gpu


class GpuPackTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = dict(tier="cpu", units={"cpu/S2PARKD": dict(key="base", files={
            "S2PARKD.scrm": "abc", "S2PARKD_cars2.scrm": "def"})})
        self.identity = {"device": "invented"}
        self.pack = next(gpu.pack_jobs(self.source, "test", self.identity))

    def test_device_recipe_scene_and_parent_keys(self):
        def keys(recipe="test", device=self.identity):
            return [job.key for job in gpu.pack_jobs(self.source, recipe, device)]
        before = keys()
        self.assertNotEqual(before, keys("other"))
        self.assertNotEqual(before, keys(device={"device": "changed"}))
        self.source["units"]["cpu/S2PARKD"]["files"]["S2PARKD.scrm"] = "changed"
        self.assertNotEqual(keys()[0], before[0])
        self.assertEqual(keys()[1], before[1])
        self.source["units"]["cpu/S2PARKD"]["key"] = "modified"
        self.assertNotEqual(keys()[1], before[1])

    def test_cancelled_checkpoint_is_never_reused(self):
        for folder in ("cache", "scratch"):
            (self.root / folder).mkdir()

        def stopped(job, stage):
            (stage / job.names[0]).write_bytes(b"partial")
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            gpu.offline.checkpoint(self.root, self.pack, stopped)
        self.assertFalse(self.pack.slot(self.root).exists())

        def finish(job, stage):
            for name in job.names:
                (stage / name).write_bytes(b"ok")

        self.assertEqual(gpu.offline.checkpoint(self.root, self.pack, finish)[1], "built")
        self.assertEqual(gpu.offline.checkpoint(self.root, self.pack, stopped)[1], "reused")

    def test_only_hardware_failure_allows_explicit_prepared_fallback(self):
        args = ["--output", "new", "--prepared", "old", "--inventory", "list",
                "--data", "data", "--upscaler-dir", "resources"]
        with mock.patch.dict(sys.modules, {"s2dat": mock.Mock()}), \
                mock.patch.object(gpu, "verify_tools", return_value=("base", "gpu", {})), \
                mock.patch.object(gpu, "audit_source", return_value=self.source):
            for error, fallback, code, event in (
                    (gpu.Unavailable("busy"), False, 1, "error"),
                    (gpu.Unavailable("busy"), True, 0, "fallback"),
                    (ValueError("tamper"), True, 1, "error"),
                    (KeyboardInterrupt(), True, 130, "cancelled")):
                output = io.StringIO()
                with redirect_stdout(output), mock.patch.object(gpu, "run", side_effect=error):
                    self.assertEqual(gpu.main(args + (["--fallback", "prepared"] if fallback else [])), code)
                self.assertEqual(json.loads(output.getvalue())["event"], event)

    def test_no_inference_backend_change_or_wrong_device(self):
        guard, checks = mock.Mock(), mock.Mock()
        params = (guard, checks, self.root, {"model": "chosen"}, object(), self.identity,
                  self.root / "scene", self.root / "mlb", self.pack, self.root)
        checks.hd_textures.main.return_value = 0
        with self.assertRaisesRegex(ValueError, "no verified"):
            gpu.enhance(*params)
        checks.hd_textures.main.side_effect = lambda **kw: kw["upscale_runner"](self.root, "wrong", "in", "out")
        with self.assertRaisesRegex(ValueError, "backend"):
            gpu.enhance(*params)
        guard.run.assert_not_called()
        checks.hd_textures.main.side_effect = lambda **kw: kw["upscale_runner"](self.root, "chosen", "in", "out")
        guard.run.return_value = {"device": "other"}
        with self.assertRaisesRegex(ValueError, "identity"):
            gpu.enhance(*params)

    def test_missing_source_units_fail_even_if_existing_records_match(self):
        (self.root / "snapshot.json").write_text(json.dumps(self.source), encoding="utf-8")
        args = SimpleNamespace(prepared=self.root, inventory=None, data=None)
        archives = SimpleNamespace(dat=SimpleNamespace(checked_path=lambda path: path))
        offline = dict(self.source, edition="test")
        with mock.patch.object(gpu.pin, "load", return_value=offline), \
                mock.patch.object(gpu.pin, "source_inventory", return_value={}), \
                mock.patch.object(gpu.pin, "audit", return_value=({"units": {}}, {})):
            with self.assertRaisesRegex(ValueError, "complete offline"):
                gpu.audit_source(args, "base", archives)

    def test_dependency_pins(self):
        lock = gpu.pin.load(gpu.RECIPE)
        self.assertEqual(lock["base"], gpu.pin.key(gpu.pin.load(gpu.pin.RECIPE)))
        self.assertEqual(lock["runner"], gpu.pin.digest(Path(gpu.offline.__file__)))
        self.assertEqual(lock["driver"], gpu.pin.digest(Path(gpu.__file__)))
        self.assertEqual(lock["s1_recipe"], gpu.pin.digest(gpu.HERE.parent / "recipes/s1_tracks_realesrgan_v106.json"))


if __name__ == "__main__":
    unittest.main()
