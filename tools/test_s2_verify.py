"""S2 verifier regressions using invented extracted members, tracks and gates."""

import contextlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "s2"))
import s2_verify as verify
import s2_export
import scrm_io
import surfaces
from test_animation_integration import synthetic_track, write_synthetic_hd


def write_sources(root, night=False):
    """One invented road piece, one cell and two valid single-frame palette tables."""
    data = root / "DATA" / "MAP8"
    data.mkdir(parents=True, exist_ok=True)
    (data / "MAP8DAT.DTR").write_text("TRACK_DATA\n* test\nd33 f1 f1 f1 d0 d0 d0 d0 d0\nEND_LIST\n")
    spline = struct.pack("<2i", 3, 0)
    for i, (x, z) in enumerate(((2560, 0), (0, 2560), (-2560, 0))):
        spline += struct.pack("<14i", 0, x, z, 0, (i + 1) % 3, 0, 0, 0, x, z + 64, 0, 0, 0, 0)
    (data / "MAP8OPP.SPL").write_bytes(spline)
    gfx, hic = (Path(verify.s2_track.gfx_dir(root, "MAP8", night, c)) for c in (1, 2))
    for folder, stride in ((gfx, 16), (hic, 32)):
        folder.mkdir(parents=True)
        record = struct.pack("<4i", 42, stride, 0, 0).ljust(stride, b"\0")
        (folder / "MAP8.MLB").write_bytes(record + struct.pack("<3i", 1, 0, stride + 12) + b"x")
    (gfx / "MAP8.COL").write_bytes(bytes(768))
    (hic / "MAP8.HIC").write_bytes(struct.pack("<2I", 512, 1) + bytes(512))
    (gfx / "MAP8.UNR").write_bytes(struct.pack("<3I", 256, 1, 0) + bytes(256))
    grid = bytearray(b"\xff" * 2048)
    struct.pack_into("<i", grid, 0, 1024)
    struct.pack_into("<i", grid, 1024, 2048)
    grid += struct.pack("<10i", 2088, 0, 2152, 0, 0, 1, 0, 3, 0, 0)
    grid += struct.pack("<16i", 0, 1, 0, 0, 0, 0, 0, 0, -1, 0, 0, 0, 0, 0, 0, 33)
    grid += b"".join(struct.pack("<f2i", 0, x, z) for x, z in ((1, 0), (0, 1), (-1, 0)))
    (gfx / "MAP8.MMP").write_bytes(grid)
    return gfx, hic


def write_track(path):
    path.write_bytes(synthetic_track())
    s = scrm_io.load_scrm(path)
    s.parts[0][3], s.parts[1][3] = 0, 1
    s.vertices["pos"][:3] = [(-140, 0, -80), (0, 0, 140), (140, 0, -80)]
    t = np.linspace(0, 2 * np.pi, 128, endpoint=False)
    s.paths = [np.column_stack((r * np.cos(t), 0 * t, r * np.sin(t), 0 * t)) for r in range(10, 50, 4)]
    s.surf = surfaces.SurfData(game=surfaces.GAMES["S2"], track_tris=1,
                               entries=[surfaces.Entry(0), surfaces.Entry(1, kind=33)], face_ids=np.array([1]))
    s.surf.tri_keys = s.indices[:3].reshape(1, 3)
    scrm_io.save_scrm(s, path)
    return s


def gates():
    return dict(finish=dict(point=[28, 0], normal=[0, 1], half_width=20),
                checkpoints=[dict(id="alpha", point=[0, 28], normal=[-1, 0], half_width=20),
                             dict(id="beta", point=[-28, 0], normal=[0, -1], half_width=20)])


class TrackVerificationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "report"
        self.path = self.root / "S2MAP8D.scrm"
        self.gfx, self.hic = write_sources(self.root)
        self.scene = write_track(self.path)
        self.enterContext(mock.patch.dict(verify.s2_track.TRACKS, {"MAP8": ("test",)}, clear=True))
        self.enterContext(mock.patch.object(verify.s2_track, "OPTIONAL_ARCHIVES", {"MAP8H11.DAT"}))

    def check_run(self, *args, failure=None, library=False):
        command = [str(self.root), str(self.root), str(self.out), "--skip-images", *args]
        if not library:
            command.append("--skip-library")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = verify.main(command)
        text = (self.out / "verify.json").read_text(encoding="utf-8")
        report = json.loads(text)
        self.assertEqual(code, int(failure is not None), text)
        self.assertEqual(report["failed"], bool(code))
        if failure is not None:
            self.assertIn(failure, text)
            self.assertIn(failure, (self.out / "verify.md").read_text(encoding="utf-8"))
        return report["entries"]

    def measured(self, evidence, failure=None):
        path = self.root / "measurements.json"
        path.write_text(json.dumps({"S2MAP8D": evidence}), encoding="utf-8")
        return self.check_run("--gates", str(path), failure=failure)

    def test_both_pairs_and_optional_omission(self):
        day, night = self.check_run()
        self.assertEqual(day["cpu"], "PASS")
        self.assertIn("SKIP", day["gates"])
        self.assertIn("optional", night["cpu"])
        self.assertFalse((self.out / "maps").exists())
        write_sources(self.root, night=True)
        self.check_run(failure="missing required export S2MAP8N")
        write_track(self.root / "S2MAP8N.scrm")
        self.assertEqual([row["cpu"] for row in self.check_run()], ["PASS", "PASS"])

    def test_required_pair_absent_or_partial(self):
        with mock.patch.object(verify.s2_track, "OPTIONAL_ARCHIVES", set()):
            self.check_run(failure="missing required export S2MAP8N")
        (self.hic / "MAP8.HIC").unlink()
        self.check_run(failure="missing or empty MAP8H02/MAP8.HIC")

    def test_unknown_duplicate_empty_and_missing(self):
        self.check_run("--only", "S2MAP8D,s2map8d", failure="duplicate --only")
        self.check_run("--only", "unknown", failure="unknown export")
        self.check_run("--only", "S2MAP8N", failure="no exports to verify")
        self.path.unlink()
        self.check_run(failure="missing required export")

    def test_failing_process_exit(self):
        result = subprocess.run([sys.executable, "-B", "-I", verify.__file__, str(self.root), str(self.root),
                                 str(self.out), "--only", "unknown", "--skip-images", "--skip-library"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown export identifier", result.stderr)
        self.assertTrue(json.loads((self.out / "verify.json").read_text())["failed"])

    def test_duplicate_gate_keys_and_orphan_hd_pack(self):
        path = self.root / "bad.json"
        path.write_text('{"S2MAP8D": {}, "S2MAP8D": {}}', encoding="utf-8")
        self.check_run("--gates", str(path), failure="duplicate gate file key")
        (self.root / "S2MAP8N_hd.bin").write_bytes(b"partial")
        self.check_run(failure="HD pack without export")

    def test_missing_object_or_texture_frame(self):
        mmp = self.gfx / "MAP8.MMP"
        valid = mmp.read_bytes()
        mmp.write_bytes(valid[:2088] + struct.pack("<i", 12) + valid[2092:])
        self.check_run(failure="MMP object 12 outside UNR")
        mmp.write_bytes(valid)
        mlb = self.hic / "MAP8.MLB"
        mlb.write_bytes(mlb.read_bytes()[:40] + struct.pack("<i", 100000))
        self.check_run(failure="frame 0 outside MLB")

    def test_broken_triangle_texture_animation_and_surface(self):
        s = self.scene
        s.indices[-1] = 32
        scrm_io.save_scrm(s, self.path)
        self.check_run(failure="triangle indices")
        s.indices[-1] = 5
        s.vertices["tex_base"][0] = 0xffffffff
        scrm_io.save_scrm(s, self.path)
        self.check_run(failure="texture extends outside atlas")
        s.vertices["tex_base"][0] = s.vertices["tex_base"][1]
        s.vertices["color"][3:] += 1
        scrm_io.save_scrm(s, self.path)
        self.check_run(failure="flipbook table")
        s.vertices["color"][3:] -= 1
        s.surf.entries[1].kind = 77
        scrm_io.save_scrm(s, self.path)
        self.check_run(failure="unknown SURF road kind")

    def test_mismatched_surface_counts_continue_to_next_track(self):
        write_sources(self.root, night=True)
        write_track(self.root / "S2MAP8N.scrm")
        data = bytearray(self.path.read_bytes())
        struct.pack_into("<I", data, data.index(b"SURF") + 24, 2)
        self.path.write_bytes(data)
        day, night = self.check_run(failure="SURF")
        self.assertEqual((day["cpu"], night["cpu"]), ("FAIL", "PASS"))

    def test_support_uses_collision_floors_without_changing_the_default(self):
        s = self.scene
        s.vertices["pattern"][:3] = 6
        self.assertIsNone(verify.track_check.Surface(s).height_near(0, 0, 0, 0.6))
        scrm_io.save_scrm(s, self.path)
        self.assertEqual(self.check_run()[0]["cpu"], "PASS")
        for pattern, colour in ((9, 0xffffffff), (11, 0xffffffff), (6, 0xfeffffff)):
            s.vertices["pattern"][:3] = pattern
            s.vertices["color"][:3] = colour
            scrm_io.save_scrm(s, self.path)
            self.check_run(failure="without road")

    def test_both_rosters_use_the_same_unmodified_track_after_cutouts(self):
        def prepare(*args):
            self.path.write_bytes(b"geometry")
            staged = self.root / "stage" / "S2MAP8DH"
            staged.mkdir(parents=True)
            (staged / "S2MAP8D.MLB").write_bytes(b"materials")
            return "S2MAP8D", [], []

        def cutout(path, *args):
            Path(path).write_bytes(b"cutout")

        def blend(source, dest, **kw):
            self.assertEqual(Path(source).read_bytes(), b"cutout")
            self.assertEqual(kw["mlb"], b"materials")
            Path(dest).write_bytes(b"blended")

        def add(path, datdir, roster, *args):
            self.assertEqual(Path(path).read_bytes(), b"blended")
            Path(path).write_bytes(bytes(roster[0]))
            return ["test"]

        self.enterContext(mock.patch.object(s2_export, "export_track_part", side_effect=prepare))
        self.enterContext(mock.patch.object(s2_export, "glow_cutout", side_effect=cutout))
        self.enterContext(mock.patch.object(s2_export.export_track, "terrain_blend", mock.Mock(apply=blend)))
        self.enterContext(mock.patch.object(s2_export, "add_cars", side_effect=add))
        opts = dict(cars=[(2, 1)], hicolour=False, flags=("--no-ground-fill",), log=lambda _: None)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            s2_export.export(self.root, "MAP8", self.path, cars2=[(2, 1)], **opts)
        s2_export.export(self.root, "MAP8", self.path, cars2=[(3, 1)], **opts)
        self.assertEqual(self.path.read_bytes(), bytes([2, 1]))
        self.assertEqual((self.root / "S2MAP8D_cars2.scrm").read_bytes(), bytes([3, 1]))

    def test_batch_refuses_unknown_duplicate_and_absent_selections(self):
        for case in (["MAP9"], ["MAP8,map8"], ["MAP8", "--night"], ["--night"]):
            with mock.patch.object(sys, "argv", ["export", str(self.root), "all", str(self.out), *case]):
                with self.assertRaises(ValueError), contextlib.redirect_stdout(io.StringIO()):
                    s2_export.main()
        with mock.patch.object(sys, "argv", ["export", str(self.root), "all", str(self.out), "--night"]):
            with mock.patch.object(verify.s2_track, "OPTIONAL_ARCHIVES", set()):
                with self.assertRaisesRegex(ValueError, "missing required"):
                    s2_export.main()
            Path(verify.s2_track.gfx_dir(self.root, "MAP8", True, 2)).mkdir()
            with self.assertRaisesRegex(ValueError, "missing required"):
                s2_export.main()
        self.assertFalse(self.out.exists())

    def test_grid_check_and_reversed_start(self):
        s = self.scene
        s.paths[1] = s.paths[0]
        scrm_io.save_scrm(s, self.path)
        self.check_run(failure="overlap")
        s.paths[0] = s.paths[0][::-1]
        scrm_io.save_scrm(s, self.path)
        self.check_run(failure="source start direction")

    def test_measured_finish_and_checkpoint_order(self):
        e = gates()
        self.assertEqual(self.measured(e)[0]["gates"], "PASS")
        e["finish"]["normal"] = [0, -1]
        self.measured(e, "reversed finish")
        e = gates()
        e["checkpoints"].reverse()
        self.measured(e, "checkpoint order")
        e["checkpoints"][1]["id"] = e["checkpoints"][0]["id"]
        self.measured(e, "duplicate checkpoint")

    def test_hd_missing_partial_valid_and_broken(self):
        self.check_run("--require-hd", failure="missing S2MAP8D_hd.bin")
        table = self.root / "S2MAP8D_hd.bin"
        table.write_bytes(b"partial")
        self.check_run(failure="missing S2MAP8D_hd.png")
        write_synthetic_hd(self.root, self.path.stem)
        self.assertEqual(self.check_run("--require-hd")[0]["hd"], "PASS (1 animated)")
        data = bytearray(table.read_bytes())
        struct.pack_into("<I", data, 24 + 28, 0xffffffff)
        table.write_bytes(data)
        self.check_run(failure="HD frame order")

    def test_library_and_engine_failures_are_fatal(self):
        with mock.patch.object(verify.s2_library, "library", side_effect=ValueError("broken pieces")):
            self.check_run(library=True, failure="library: broken pieces")
        for code, laps, body in ((1, [(1, 10)], "[PASS]"), (0, [], "[PASS]"), (0, [(1, 10)], "[FAIL]")):
            with mock.patch.object(verify, "run_engine", return_value=(code, laps, body, "", [], 1.0)):
                self.check_run("--engine", "fake", failure="simulation:")


if __name__ == "__main__":
    unittest.main()
