"""Matched scene and camera checks using invented inputs and no renderer."""

import contextlib
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import tempfile
import unittest

import content_index
from s2 import s2_view_pairs as pairs
from test_s2_coverage import scene_bytes, write_set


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
        output = self.run_check()
        self.assertIn("SKIP camera", output)
        self.assertIn("SKIP CPU installed map checks", output)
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

    def installed_maps(self, change_second=lambda points: points, *, variant="day", tid=None, points=None, lines=1):
        # Replace the four empty line samples in the coverage fixture with
        # an asymmetric loop. Both tiers have identical scene bytes, no HUD art.
        if points is None:
            points = [(0, 0), (1, 0), (3, 1), (6, 2), (6, 4), (5, 6), (2, 6), (1, 5), (0, 4), (0, 2)]
        stem = "S2LOOPN" if variant == "night" else "S2LOOPD"
        tid = tid or "s2_" + stem[2:].lower()
        expected = dict(tracks=[tid], cars=["s2_sample", "s2_rival"])
        self.expected.write_text(json.dumps(expected), encoding="utf-8")
        for hd, path in enumerate(self.indices):
            builder = content_index.Index(str(path.parent))
            files = []
            folder = path.parent / "tracks"
            folder.mkdir(exist_ok=True)
            for name, line in (("sample", points), ("rival", change_second(points))):
                scene = folder / (stem + ("_cars2" if files else "") + ".scrm")
                head = bytearray(scene_bytes([name])[:-struct.calcsize("<I16f")])
                struct.pack_into("<I", head, struct.calcsize("<4s6I"), lines)
                path_data = struct.pack("<I", len(line)) + b"".join(struct.pack("<4f", x, 0, z, 0) for x, z in line)
                scene.write_bytes(head + path_data * lines)
                files.append(str(scene))
                if hd:
                    for suffix in ("_hd.bin", "_hd.png"):
                        (folder / (scene.stem + suffix)).write_bytes(b"presence check")
            self.assertTrue(builder.add_track("s2", tid, "Épreuve" if hd else "Loop", "", files,
                                              base="S2LOOP", variant=variant, extra={"sky": variant}))
            if hd:
                builder.tracks[0]["sets"].reverse()
            index = dict(format="openscreamer-content-index", version=1, s2_install=1,
                         games=[dict(id="s2", **expected)], tracks=builder.tracks, cars=list(builder.cars.values()))
            path.write_text(json.dumps(index), encoding="utf-8")
            cameras = json.loads(self.views[hd].read_bytes())
            digest = hashlib.sha256(Path(files[0]).read_bytes()).hexdigest()
            for row in cameras["views"]:
                row.update(track=tid, scene_sha256=digest)
            self.views[hd].write_text(json.dumps(cameras), encoding="utf-8")

    def test_installed_views_require_the_selected_lighting_on_each_tier(self):
        self.installed_maps(variant="night")
        self.assertIn("4 reported camera pairs", self.run_check("--views", *self.views))
        for path in self.indices:
            original = path.read_bytes()
            for field, change in (
                    ("sky", lambda t: t.pop("sky")),
                    ("variant", lambda t: t.pop("variant")),
                    ("base", lambda t: t.pop("base")),
                    ("conflict", lambda t: t.update(sky="day")),
                    ("day", lambda t: t.update(variant="day", sky="day"))):
                with self.subTest(tier=path.parent.name, field=field):
                    data = json.loads(original)
                    change(data["tracks"][0])
                    path.write_text(json.dumps(data), encoding="utf-8")
                    self.run_check("--views", *self.views, failure="lighting")
            path.write_bytes(original)

    def test_installed_views_reject_a_shared_day_id_for_night_scenes(self):
        self.installed_maps(variant="night", tid="s2_loopd")
        self.run_check("--views", *self.views, failure="lighting")

    def test_installed_views_check_both_scene_names_even_with_matching_bytes(self):
        self.installed_maps()
        path = self.indices[0]
        original = path.read_bytes()
        for slot in (0, 1):
            with self.subTest(slot=slot):
                data = json.loads(original)
                group = data["tracks"][0]["sets"][slot]
                scene = path.parent / group["file"]
                group["file"] = group["file"].replace("S2LOOPD", "S2LOOPN")
                (path.parent / group["file"]).write_bytes(scene.read_bytes())
                path.write_text(json.dumps(data), encoding="utf-8")
                self.run_check("--views", *self.views, failure="lighting")

    def test_installed_maps_allow_reordered_sets_and_localized_titles_without_art(self):
        self.installed_maps()
        output = self.run_check()
        self.assertIn("2 car selections", output)
        self.assertEqual(output.count("against both rosters"), 2)

    def test_installed_maps_require_a_line_drawn_by_the_generic_hud(self):
        for n in (4, 8, 9, 2 * content_index.OUTLINE_POINTS + 1):
            with self.subTest(points=n):
                points = [(math.cos(math.tau * i / n), math.sin(math.tau * i / n)) for i in range(n)]
                self.installed_maps(points=points)
                self.run_check(failure="too short for HUD" if n <= 8 else None)
        self.installed_maps(lambda p: p[:8])
        self.run_check(failure="roster 2: line too short for HUD")

    def test_installed_map_grid_matches_the_header_or_uses_the_default(self):
        for lines in (1, 10, 12):
            self.installed_maps(lines=lines)
            self.run_check()
            for path in self.indices:
                original = path.read_bytes()
                data = json.loads(original)
                track = data["tracks"][0]
                self.assertEqual(track.pop("grid"), min(lines, 10))
                path.write_text(json.dumps(data), encoding="utf-8")
                self.run_check()
                for wrong in (True, 0, 2, 12):
                    with self.subTest(lines=lines, tier=path.parent.name, grid=wrong):
                        track["grid"] = wrong
                        path.write_text(json.dumps(data), encoding="utf-8")
                        self.run_check(failure="grid differs")
                path.write_bytes(original)

    def test_installed_maps_require_both_rosters(self):
        path = self.indices[0]
        data = json.loads(path.read_bytes())
        for marker, error in ((True, "invalid S2 install version"), (1, "two installed rosters")):
            data["s2_install"] = marker
            path.write_text(json.dumps(data), encoding="utf-8")
            self.run_check(failure=error)

    def test_installed_paths_require_the_marker_after_lexical_normalization(self):
        cpu, hd = self.indices
        version = cpu.parent / "s2-local/versions/one"
        nested = hd.parent / "S2-Local/Versions/two/sub"
        version.mkdir(parents=True)
        nested.mkdir(parents=True)
        self.indices = [version / cpu.name, nested / ".." / hd.name]
        self.installed_maps()
        self.assertEqual(self.run_check().count("against both rosters"), 2)
        for path in self.indices:
            original = path.read_bytes()
            with self.subTest(path=path):
                data = json.loads(original)
                del data["s2_install"]
                path.write_text(json.dumps(data), encoding="utf-8")
                self.run_check(failure="invalid S2 install version")
            path.write_bytes(original)

    def test_similar_loose_directories_do_not_require_the_marker(self):
        cpu, hd = self.indices
        self.indices = [cpu.parent / "loose/versions/one" / cpu.name,
                        hd.parent / "s2-local/snapshots/two" / hd.name]
        for path in self.indices:
            path.parent.mkdir(parents=True)
        self.installed_maps()
        for path in self.indices:
            data = json.loads(path.read_bytes())
            del data["s2_install"]
            path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.run_check().count("installed map checks (loose index)"), 2)

    def test_identical_tiers_can_hide_an_inconsistent_second_roster(self):
        for field, change in (("outline", lambda p: p[:1] + p[:0:-1]),
                              ("length", lambda p: [(x / 2, z / 2) for x, z in p])):
            with self.subTest(field=field):
                self.installed_maps(change)
                self.run_check(failure=f"roster 2: {field}")

    def test_installed_map_must_match_each_index(self):
        self.installed_maps()
        for path in self.indices:
            original = path.read_bytes()
            for error, change in (
                    ("outline", lambda t: t.pop("outline")),
                    ("outline", lambda t: t.update(outline=[[0, 0]] * len(t["outline"]))),
                    ("outline", lambda t: t["outline"][0].append(0)),
                    ("outline", lambda t: t.update(outline=[[False, 1]] + t["outline"][1:])),
                    ("outline", lambda t: t.update(outline=[[float("nan"), 1]] + t["outline"][1:])),
                    ("outline", lambda t: t["outline"].append(t["outline"].pop(0))),
                    ("length", lambda t: t.update(length_m=t["length_m"] + 0.1)),
                    ("line count", lambda t: t.update(lines=True))):
                with self.subTest(tier=path.parent.name, field=error):
                    data = json.loads(original)
                    change(data["tracks"][0])
                    path.write_text(json.dumps(data), encoding="utf-8")
                    self.run_check(failure=error)
            path.write_bytes(original)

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

    def test_fixed_views_compare_eye_and_directed_ray_at_engine_precision(self):
        for path in self.views:
            data = json.loads(path.read_bytes())
            near, mid, far, _ = data["views"]
            near.update(camera_fix=[0, 1, 5, 0, 1, 4])
            mid.update(camera_fix=[0, 1, 5, 0, 1, 3])
            far.update(camera_fix=[0, 1, 5, 0, 1, 2])
            path.write_text(json.dumps(data), encoding="utf-8")
        self.run_check("--views", *self.views, failure="repeated fixed")
        # Looking the other way or moving the eye by one float step still counts.
        for path in self.views:
            data = json.loads(path.read_bytes())
            data["views"][1].update(camera_fix=[0, 1, 5, 0, 1, 6])
            data["views"][2].update(camera_fix=[0, 1, 5 + 2**-21, 0, 1, 2])
            path.write_text(json.dumps(data), encoding="utf-8")
        self.run_check("--views", *self.views)
        for path in self.views:
            data = json.loads(path.read_bytes())
            data["views"][2]["camera_fix"][2] = 5 + 2**-23
            path.write_text(json.dumps(data), encoding="utf-8")
        self.run_check("--views", *self.views, failure="repeated fixed")

    def test_pan_requires_different_displayed_directions(self):
        for end, seconds, error in (
                (1.00000001, 1, "invalid camera movement"),
                (1 + 2**-23, 1, None),
                (2, 1 / 60, "invalid camera movement"),
                (2, 2 / 60, None),
                (2, 1e-50, "invalid camera movement")):
            with self.subTest(end=end, seconds=seconds):
                for path in self.views:
                    data = json.loads(path.read_bytes())
                    data["views"][3].update(camera_fix=[1, 1, 5, 0, 0, 0, end, 1, 5, seconds])
                    path.write_text(json.dumps(data), encoding="utf-8")
                self.run_check("--views", *self.views, failure=error)

    def test_negative_start_resets_travel_until_the_first_nonnegative_frame(self):
        # The double clock is still just below zero after 30 ticks from -0.5.
        for start, count, complete in ((-2, 60, False), (-0.5, 60, False),
                                       (-0.5, 61, True), (-1 / 60, 31, True)):
            with self.subTest(start=start, frames=count):
                for path in self.views:
                    data = json.loads(path.read_bytes())
                    data["views"][3].update(time=start, frames=count)
                    path.write_text(json.dumps(data), encoding="utf-8")
                self.run_check("--views", *self.views, failure=None if complete else "paused or incomplete pan")

    def test_pan_clock_matches_repeated_double_ticks(self):
        for start in (-17.0, -0.5, -1 / 60, 0.0, 0.1, 2**45, 2**50):
            now = origin = float(start)
            for frame in range(1, 1201):
                now += 1 / 60
                if origin < 0:
                    origin = now
                if frame in (1, 30, 31, 60, 61, 1024, 1200):
                    observed = struct.unpack("f", struct.pack("f", now - origin))[0]
                    self.assertEqual(pairs.pan_elapsed(start, frame), observed, (start, frame))

    def test_invalid_or_unmatched_views(self):
        source = self.views[1].read_text(encoding="utf-8")
        for error, change in (
                ("missing views", lambda rows: rows.pop()),
                ("duplicate view", lambda rows: rows.append(rows[0])),
                ("scene differs", lambda rows: rows[0].update(scene_sha256="a" * 64)),
                ("repeated fixed", lambda rows: rows[0].update(camera_fix=rows[1]["camera_fix"])),
                ("invalid camera pose", lambda rows: rows[0].update(camera_fix=[0, True, 2, 0, 0, 0])),
                ("invalid camera pose", lambda rows: rows[0].update(camera_fix=[0, float("nan"), 2, 0, 0, 0])),
                ("invalid camera pose", lambda rows: rows[0].update(camera_fix=[0, 1, 1e99, 0, 0, 0])),
                ("view comparison failed", lambda rows: rows[0].update(camera_fix=[0, 1, 10**400, 0, 0, 0])),
                ("invalid camera pose", lambda rows: rows[0].update(camera_fix=[1, 1, 2, 1.00000001, 1, 2])),
                ("invalid camera movement", lambda rows: rows[3].update(camera_fix=[1, 1, 2, 0, 0, 0, 2, 2, 4, 1])),
                ("invalid camera movement", lambda rows: rows[3].update(camera_fix=[1, 1, 2, 0, 0, 0, 2, 1, 2, 0])),
                ("records differ", lambda rows: rows[0].update(size=[800, 600])),
                ("records differ", lambda rows: rows[0].update(camera_fix=[0, 1.00000001, 2, 0, 0, 0])),
                ("records differ", lambda rows: rows[0].update(frames=100)),
                ("records differ", lambda rows: rows[0].update(camera_pitch=7)),
                ("records differ", lambda rows: rows[0].update(camera="interior")),
                ("records differ", lambda rows: rows[0].update(time=1.5)),
                ("records differ", lambda rows: rows[0].update(paused=True)),
                ("invalid camera or clock", lambda rows: rows[0].update(time=True)),
                ("invalid camera or clock", lambda rows: rows[0].update(camera_pitch=float("inf"))),
                ("invalid camera or clock", lambda rows: rows[0].update(camera_pitch=1e99)),
                ("invalid camera or clock", lambda rows: rows[0].update(paused=1)),
                ("records differ", lambda rows: rows[3].update(camera_fix=[-1, 1, 5, 0, 0, 0, 1, 1, 5, 1]))):
            with self.subTest(error=error):
                data = json.loads(source)
                change(data["views"])
                self.views[1].write_text(json.dumps(data), encoding="utf-8")
                self.run_check("--views", *self.views, failure=error)


if __name__ == "__main__":
    unittest.main()
