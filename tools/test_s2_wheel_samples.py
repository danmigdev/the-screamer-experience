"""Headless countdown and wheel samples on an invented step with two surface tags."""

import csv
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from physics import ptrace
from s2 import s2_driving_probe as driving
from s2 import s2_wheel_samples as samples
import scrm_io
import surfaces


ENGINE = os.environ.get("TSE_S2_SETUP_TEST_EXE")
RACE_ENGINE = ENGINE or os.environ.get("TSE_INSTALL_TEST_EXE")
FLAG = "--wheel-surface-trace"


def example(path):
    s = scrm_io.Scrm()
    s.atlas_w, s.atlas_h = 256, 1
    s.atlas = bytes(1024)
    points = []
    for left, right, y in [(-40, 10, 0), (10, 40, .3)]:
        points.extend([(left, y, -40), (left, y, 40), (right, y, 40), (right, y, -40)])
    points.extend([(-1, .2, -2), (-1, 1, 2), (1, 1, 2), (1, .2, -2)])
    points.extend([(-.15, -.4, 0), (-.15, .4, 0), (.15, .4, 0), (.15, -.4, 0)])
    s.vertices = np.zeros(len(points), scrm_io.VERTEX_DTYPE)
    s.vertices["pos"] = points
    s.vertices["normal"] = (0, 1, 0)
    s.vertices["color"] = 0xffffffff
    s.indices = np.array([i + j for i in range(0, 16, 4) for j in (0, 1, 2, 0, 2, 3)], np.uint32)
    s.parts = [["road", 0, 12, 0, 0, (0, 0, 0), 0], ["block", 12, 6, 1, 0, (0, 0, 0), 0]]
    for z in (-1.2, 1.2):
        for x in (-.8, .8):
            s.parts.append(["tyre", 18, 6, 2, 0, (x, .4, z), .4])
    angle = np.linspace(0, 2 * np.pi, 160, endpoint=False)
    s.paths = [np.column_stack((r * np.cos(angle), angle * 0, r * np.sin(angle), angle * 0))
               for r in (10, 18)]
    s.surf = surfaces.SurfData(game=surfaces.GAMES["S2"], track_tris=4,
                               entries=[surfaces.Entry(i) for i in range(3)],
                               face_ids=np.array([1, 1, 2, 2], np.uint8))
    s.surf.tri_keys = s.indices[:12].reshape(4, 3)
    scrm_io.save_scrm(s, path)
    return s


class CompleteSamples(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.trace = Path(tmp.name) / "probe.bin"
        self.csv = Path(str(self.trace) + ".surfaces.csv")
        names = b"t0on\0t1on\0t2on\0t3on\0"
        self.data = struct.pack("<4s4I", b"PTRC", 1, 2, 4, len(names)) + names
        self.rows = [samples.HEADER]
        for frame in range(3):
            self.data += struct.pack("<9f", frame / 60, *(1, 1, 1, 0) * 2)
            for car in range(2):
                for corner in (2, 0, 3, 1):
                    self.rows.append(f"{frame},{frame / 60:.9g},{car},{corner},{int(corner != 3)},-1,12\n".encode())
        self.trace.write_bytes(self.data)
        self.csv.write_bytes(b"".join(self.rows))

    def check(self):
        return samples.review(self.trace, cars=2, seconds=2 / 60)

    def test_interrupted_pair_and_partial_row(self):
        self.assertEqual(self.check(), dict(frames=3, cars=2, rows=24, unsupported=6,
                                           missing_centre=24, missing_tread=0, different_entries=0))
        # A partial final entry "1" still parses as a number without a newline.
        for tail in (1, 2, len(self.rows[-1]), len(self.rows[-1]) + 3):
            self.csv.write_bytes(b"".join(self.rows)[:-tail])
            with self.subTest(tail=tail), self.assertRaisesRegex(ValueError, "incomplete.*of 24 expected rows"):
                self.check()
        self.csv.write_bytes(b"".join(self.rows[:-8]))
        for tail in (1, 36):
            self.trace.write_bytes(self.data[:-tail])
            with self.subTest(tail=tail), self.assertRaisesRegex(ValueError, "sample count"):
                self.check()
        result = subprocess.run([sys.executable, "-B", "-I", samples.__file__, self.trace, "--cars", "2",
                                 "--seconds", str(2 / 60)], capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"sample count", result.stderr)

    def test_gap_duplicate_wrong_clock_and_wrong_slot(self):
        # The ninth observation belongs to the first car of frame one.
        for replacement in (self.rows[1], self.rows[10], self.rows[13], b"1,0,0,2,1,-1,12\n",
                            self.rows[9].replace(b",2,1,", b",2,0,"),
                            self.rows[9].replace(b",12\n", b",255\n"), b""):
            self.csv.write_bytes(b"".join(self.rows[:9] + [replacement] + self.rows[10:]))
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                self.check()
        self.csv.write_bytes(b"".join(self.rows + self.rows[-1:]))
        with self.assertRaisesRegex(ValueError, "extra data"):
            self.check()
        self.csv.write_bytes(b"".join(self.rows))
        self.trace.write_bytes(self.data[:-36] + self.data[-72:-36])
        with self.assertRaisesRegex(ValueError, "physics clock"):
            self.check()


@unittest.skipUnless(os.name == "nt" and RACE_ENGINE, "needs a Windows engine build")
class ScriptedCountdown(unittest.TestCase):
    def drive(self, prefix):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            example(root / "example.scrm")
            (root / "controls.txt").write_text(prefix + "0.5 0.25 0 0\n1 0 0 0\n", encoding="ascii")
            env = os.environ.copy()
            for key in ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOME", "TEMP", "TMP"):
                env[key] = tmp
            p = subprocess.run([RACE_ENGINE, "--track", "example.scrm", "--input-script", "controls.txt",
                                "--player-car", "0", "--player-slot", "0", "--opponents", "0", "--laps", "2",
                                "--countdown", "3", "--sim-only", "5", "--physics-trace", "motion.bin",
                                "--settings", "settings.json", "--records", "records.json", "--ghost-dir", "ghosts",
                                "--music", "off", "--music-cue", "absent.cue"], cwd=root, env=env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
            self.assertEqual(p.returncode, 0)
            self.assertNotIn(b"[error]", p.stdout.lower())
            self.assertIn(b"input script", p.stdout.lower())
            path = root / "motion.bin"
            trace, _, _ = driving.read_trace(path, 1, 5 * 60 + 1, driving.FIELDS + ("fx", "fy", "fz"))
            # Each record follows an advance, including the final step.
            clock = np.maximum(0, np.arange(1, len(trace["t"]) + 1) / 60 - 3)
            np.testing.assert_allclose(trace["t"], clock, rtol=0, atol=1e-6)
            self.assertFalse(trace["t"][clock == 0].any())
            return trace, driving.digest(path)

    def test_steering_held_through_start_or_released_on_grid(self):
        neutral, baseline = self.drive("-2 0.25 0 0\n")
        # Both requests start before GO. Only one is cancelled on the grid.
        request = "-2 0.25 0 0.25\n"
        _, released = self.drive(request + "-0.5 0.25 0 0\n")
        held, _ = self.drive(request)
        self.assertEqual(released, baseline)

        first = 3 * 60
        np.testing.assert_array_equal(held["d"][:first], neutral["d"][:first])
        for field in ("steer", "v"):
            self.assertFalse(ptrace.col(neutral, field)[:first].any())
        for field in ("px", "py", "pz"):
            self.assertEqual(np.ptp(ptrace.col(neutral, field)[:first]), 0)

        # A steering value alone does not establish that the driver used it.
        self.assertGreater(ptrace.col(neutral, "v")[first, 0], 0)
        self.assertEqual(ptrace.col(neutral, "steer")[first, 0], 0)
        steer = ptrace.col(held, "steer")[:, 0]
        self.assertGreater(steer[first], 0)
        self.assertTrue(any(ptrace.col(held, f)[first, 0] != ptrace.col(neutral, f)[first, 0]
                            for f in ("fx", "fy", "fz")))
        active = (held["t"] > 0) & (held["t"] < 0.5)
        self.assertTrue(any(np.any(ptrace.col(held, f)[active] != ptrace.col(neutral, f)[active])
                            for f in ("px", "py", "pz")))

        # A one-frame pulse also changes the pose. The arcade driver's smoothed
        # steering grows past its initial deflection under continued input and
        # settles back toward centre after release, while throttle is unchanged.
        self.assertGreater(np.min(steer[active][1:]), steer[first])
        settled = (held["t"] >= 0.75) & (held["t"] < 1)
        self.assertLess(np.max(np.abs(steer[settled])), steer[first])


@unittest.skipUnless(ENGINE, "needs a native s2setup build")
class WheelSamples(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.track = self.root / "example.scrm"
        self.scene = example(self.track)
        self.trace = self.root / "motion.bin"
        self.sidecar = self.root / "motion.bin.surfaces.csv"

    def drive(self, *args, ok=True, seconds=2):
        env = dict(os.environ, USERPROFILE=str(self.root), LOCALAPPDATA=str(self.root), APPDATA=str(self.root))
        p = subprocess.run([ENGINE, "--track", self.track, "--music", "off", "--settings", "settings.json",
                            "--sim-only", str(seconds), *args], cwd=self.root, env=env,
                           capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0 if ok else 1, (p.returncode, p.stdout[-500:], p.stderr[-500:]))

    def test_explicit_sidecar_matches_physical_trace(self):
        ordinary = self.root / "control.bin"
        self.drive("--physics-trace", ordinary)
        self.assertFalse(Path(str(ordinary) + ".surfaces.csv").exists())
        self.drive("--physics-trace", self.trace, FLAG)
        self.assertEqual(self.trace.read_bytes(), ordinary.read_bytes())
        self.assertEqual(samples.review(self.trace, cars=2, seconds=2)["rows"], 968)
        tr = ptrace.load(self.trace)
        self.assertEqual((len(tr["t"]), tr["cars"]), (121, 2))
        with self.sidecar.open(newline="") as stream:
            rows = csv.DictReader(stream)
            self.assertEqual(rows.fieldnames, ["frame", "time_s", "car", "corner", "on", "centre_entry", "tread_entry"])
            keys, observed, supported = set(), set(), set()
            for row in rows:
                stamp = np.float32(row.pop("time_s"))
                frame, car, corner, on, centre, tread = map(int, row.values())
                self.assertEqual(stamp, tr["t"][frame])
                key = frame, car, corner
                self.assertNotIn(key, keys)
                keys.add(key)
                self.assertEqual(on, ptrace.col(tr, f"t{corner}on")[frame, car])
                supported.add(on)
                x = ptrace.col(tr, f"t{corner}x")[frame, car]
                if abs(x - 10) > .02:
                    self.assertEqual(centre, 1 if x < 10 else 2)
                if abs(x - 10) > 1:
                    self.assertEqual(tread, centre)
                observed.add((centre, tread))
            self.assertEqual(observed, {(1, 1), (2, 2), (1, 2)})
            self.assertEqual(supported, {0, 1})
            self.assertEqual(keys, {(f, c, w) for f in range(121) for c in range(2) for w in range(4)})

    def test_missing_probe_is_separate_from_suspension_support(self):
        # Move one panel out of the height query's reach.
        self.scene.vertices["pos"][4:8, 1] = -5
        scrm_io.save_scrm(self.scene, self.track)
        self.drive("--physics-trace", self.trace, FLAG)
        with self.sidecar.open(newline="") as stream:
            samples = {(row["centre_entry"], row["tread_entry"], row["on"]) for row in csv.DictReader(stream)}
        self.assertIn(("-1", "-1", "1"), samples)
        self.assertIn(("-1", "1", "1"), samples)

    def test_existing_sidecar_preserves_both_files(self):
        self.sidecar.write_bytes(b"earlier samples")
        self.drive("--physics-trace", self.trace, FLAG, ok=False)
        self.assertEqual(self.sidecar.read_bytes(), b"earlier samples")
        self.assertFalse(self.trace.exists())
        self.trace.write_bytes(b"earlier trace")
        self.drive("--physics-trace", self.trace, FLAG, ok=False)
        self.assertEqual(self.sidecar.read_bytes(), b"earlier samples")
        self.assertEqual(self.trace.read_bytes(), b"earlier trace")

    def test_existing_or_unusable_binary_path_leaves_no_sidecar(self):
        self.trace.write_bytes(b"existing binary")
        self.drive("--physics-trace", self.trace, FLAG, ok=False)
        self.assertEqual(self.trace.read_bytes(), b"existing binary")
        self.assertFalse(self.sidecar.exists())
        folder = self.root / "folder.bin"
        folder.mkdir()
        self.drive("--physics-trace", folder, FLAG, ok=False)
        self.assertTrue(folder.is_dir())
        self.assertFalse(Path(str(folder) + ".surfaces.csv").exists())

    def test_race_clock_includes_countdown(self):
        controls = self.root / "controls.txt"
        controls.write_text("0 1 0 0\n", encoding="ascii")
        self.drive("--input-script", controls, "--player-car", "0", "--player-slot", "0", "--opponents", "0",
                   "--laps", "1", "--physics-trace", self.trace, FLAG, seconds=5)
        with self.assertRaisesRegex(ValueError, "physics clock"):
            samples.review(self.trace, cars=1, seconds=5)
        self.assertEqual(samples.review(self.trace, cars=1, seconds=5, race_clock=True)["rows"], 1204)

    def test_missing_track_tags_or_physical_trace(self):
        self.drive(FLAG, ok=False)
        self.drive("--wheel-view-trace", self.trace, FLAG, ok=False)
        self.scene.surf = None
        scrm_io.save_scrm(self.scene, self.track)
        self.drive("--physics-trace", self.trace, FLAG, ok=False)
        self.assertFalse(self.trace.exists())
        self.assertFalse(self.sidecar.exists())

    def test_missing_tyre_cannot_produce_a_partial_trace(self):
        self.scene.parts.pop()
        scrm_io.save_scrm(self.scene, self.track)
        self.drive("--physics-trace", self.trace, FLAG, ok=False)
        self.assertFalse(self.trace.exists())
        self.assertFalse(self.sidecar.exists())


if __name__ == "__main__":
    unittest.main()
