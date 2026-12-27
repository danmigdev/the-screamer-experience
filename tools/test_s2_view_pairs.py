"""Matched scene and camera checks using invented inputs and no renderer."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from s2 import s2_view_pairs as pairs
from test_s2_coverage import write_set


class ViewPairsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        expected = dict(tracks=["loop"], cars=["s2_sample"])
        self.expected = root / "expected.json"
        self.expected.write_text(json.dumps(expected), encoding="utf-8")
        self.indices, self.views = [], []
        for tier in ("cpu", "hd"):
            folder = root / tier
            folder.mkdir()
            scene = folder / "sample.scrm"
            write_set(scene, ["sample"])
            if tier == "hd":
                for suffix in ("_hd.bin", "_hd.png"):
                    (folder / ("sample" + suffix)).write_bytes(b"presence check")
            group = dict(file=scene.name, hd=tier == "hd", cars=expected["cars"])
            index = dict(format="openscreamer-content-index", version=1, games=[dict(id="s2", **expected)],
                         tracks=[dict(game="s2", id="loop", sets=[group])],
                         cars=[dict(game="s2", id="s2_sample", part="sample")])
            self.indices.append(folder / "content-index.json")
            self.indices[-1].write_text(json.dumps(index), encoding="utf-8")
            digest = hashlib.sha256(scene.read_bytes()).hexdigest()
            poses = {"near": [0, 1, 2, 0, 0, 0], "mid": [0, 1, 5, 0, 0, 0],
                     "far": [0, 1, 9, 0, 0, 0], "pan": [-1, 1, 5, 0, 0, 0, 1, 1, 5, 0.5]}
            views = [dict(track="loop", scene_sha256=digest, view=label, camera_fix=pose,
                          size=[640, 360], frames=60) for label, pose in poses.items()]
            self.views.append(folder / "views.json")
            self.views[-1].write_text(json.dumps(dict(tier=tier, views=views)), encoding="utf-8")

    def run_check(self, *args, failure=None):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = pairs.main([str(arg) for arg in (*self.indices, self.expected, *args)])
        self.assertEqual(code, int(failure is not None), output.getvalue())
        self.assertIn(failure or "Matched", output.getvalue())
        return output.getvalue()

    def test_explicit_skip_and_complete_pairs(self):
        self.assertIn("SKIP camera", self.run_check())
        self.assertIn("4 reported camera pairs", self.run_check("--views", *self.views))
        self.run_check("--views", self.views[0], self.views[0], failure="expected hd")

    def test_mismatched_scene_and_missing_enhancement(self):
        scene = self.indices[1].parent / "sample.scrm"
        data = bytearray(scene.read_bytes())
        data[-1] ^= 1
        scene.write_bytes(data)
        self.run_check(failure="scene bytes")
        (scene.parent / "sample_hd.bin").unlink()
        self.run_check(failure="incomplete coverage")

    def test_explicit_clock_and_camera_settings(self):
        data = [json.loads(path.read_bytes()) for path in self.views]
        data[1]["views"][0].update(time=0.0, camera="chase", camera_pitch=0, paused=False)
        self.views[1].write_text(json.dumps(data[1]), encoding="utf-8")
        self.run_check("--views", *self.views)
        for path, entry in zip(self.views, data):
            entry["views"][1].update(time=1.5, camera="orbit", camera_pitch=-8, paused=True)
            path.write_text(json.dumps(entry), encoding="utf-8")
        self.run_check("--views", *self.views)

    def test_pan_must_run_through_the_requested_motion_at_sixty_hz(self):
        for count, paused in ((30, False), (29, False), (60, True)):
            with self.subTest(count=count, paused=paused):
                for path in self.views:
                    data = json.loads(path.read_bytes())
                    data["views"][3].update(frames=count, paused=paused)
                    path.write_text(json.dumps(data), encoding="utf-8")
                error = "paused or incomplete pan" if paused or count == 29 else None
                self.run_check("--views", *self.views, failure=error)

    def test_invalid_or_unmatched_views(self):
        source = self.views[1].read_text(encoding="utf-8")
        for error, change in (
                ("missing views", lambda rows: rows.pop()),
                ("duplicate view", lambda rows: rows.append(rows[0])),
                ("scene differs", lambda rows: rows[0].update(scene_sha256="a" * 64)),
                ("repeated fixed", lambda rows: rows[0].update(camera_fix=rows[1]["camera_fix"])),
                ("invalid camera pose", lambda rows: rows[0].update(camera_fix=[0, True, 2, 0, 0, 0])),
                ("invalid camera pose", lambda rows: rows[0].update(camera_fix=[0, float("nan"), 2, 0, 0, 0])),
                ("invalid camera movement", lambda rows: rows[3].update(camera_fix=[1, 1, 2, 0, 0, 0, 2, 2, 4, 1])),
                ("invalid camera movement", lambda rows: rows[3].update(camera_fix=[1, 1, 2, 0, 0, 0, 2, 1, 2, 0])),
                ("records differ", lambda rows: rows[0].update(size=[800, 600])),
                ("records differ", lambda rows: rows[0].update(frames=100)),
                ("records differ", lambda rows: rows[0].update(camera_pitch=7)),
                ("records differ", lambda rows: rows[0].update(camera="interior")),
                ("records differ", lambda rows: rows[0].update(time=1.5)),
                ("records differ", lambda rows: rows[0].update(paused=True)),
                ("invalid camera or clock", lambda rows: rows[0].update(time=True)),
                ("invalid camera or clock", lambda rows: rows[0].update(camera_pitch=float("inf"))),
                ("invalid camera or clock", lambda rows: rows[0].update(paused=1)),
                ("records differ", lambda rows: rows[3].update(camera_fix=[-1, 1, 5, 0, 0, 0, 1, 1, 5, 1]))):
            with self.subTest(error=error):
                data = json.loads(source)
                change(data["views"])
                self.views[1].write_text(json.dumps(data), encoding="utf-8")
                self.run_check("--views", *self.views, failure=error)


if __name__ == "__main__":
    unittest.main()
