"""Development index tests using invented S1 tracks and sidecars."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from test_installation import synthetic_cameras, synthetic_drive_data, write_json

TOOL = Path(__file__).with_name("content_index.py").resolve()


def track_bytes():
    header = struct.pack("<4s8I6f", b"SCRM", 5, 3, 3, 3, 1, 1, 10, 0, *([0.] * 6))
    parts = b"".join(struct.pack("<32s4I4f", name, 0, 3, kind, owner, 0, 0, 0, 0)
                     for name, kind, owner in [(b"road", 0, 0), (b"auto00", 1, 0), (b"extra", 1, 1)])
    line = struct.pack("<I", 4) + b"".join(struct.pack("<4f", x, 0, z, 0)
                                          for x, z in [(0, 0), (9, 0), (9, 6), (0, 6)])
    return header + parts + bytes(3 * 48) + struct.pack("<3I", 0, 1, 2) + bytes(4) + line * 10


def write_hud(root, *tracks):
    header = struct.pack("<4s5I", b"SHUD", 2, 4, 8, 8, 1)
    entries = b"".join(struct.pack("<8sI4f", name.encode("ascii"), 1, 0, 0, 1, 1) for name in tracks)
    (root / "GAME_hud.bin").write_bytes(header + bytes(56) + struct.pack("<I", len(tracks)) + entries)
    (root / "GAME_hud.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 8, 8))


def write_generated(root):
    (root / "MAP1.scrm").write_bytes(track_bytes())
    write_json(root / "MAP1_drive.json", synthetic_drive_data())
    write_json(root / "MAP1_cameras.json", synthetic_cameras())
    write_hud(root, "MAP1")
    write_json(root / "GAME_hud.json", dict(format="tse-s1-hud", version=1, track="MAP1", table="GAME_hud.bin",
                                           radar_walls=[dict(track="MAP1", segments=1)]))
    write_json(root / "content.json", dict(format="tse-local-content", schema=1, track="MAP1.scrm",
                                           driving_data="MAP1_drive.json", cameras="MAP1_cameras.json",
                                           hud="GAME_hud.bin", frontend="frontend/S1_frontend.json"))


class ContentIndexTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "stage outputs"
        self.root.mkdir()
        (self.root / "MAP1.scrm").write_bytes(track_bytes())
        self.out = self.root.parent / "index" / "dev.json"

    def command(self, *args, ok=True):
        p = subprocess.run([sys.executable, "-B", str(TOOL), *map(str, args)], cwd=self.root.parent,
                           text=True, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0 if ok else 1, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        return p.stdout + p.stderr

    def build(self):
        self.command("--work", self.root, "--out", self.out)
        return json.loads(self.out.read_bytes())

    def test_generated_and_installed_paths_from_another_directory(self):
        write_generated(self.root)
        (self.root / "frontend").mkdir()
        front = self.root / "frontend/S1_frontend.json"
        write_json(front, dict(format="tse-s1-frontend", version=1))
        index = self.build()
        self.assertEqual(index["s1_frontend"], "../stage outputs/frontend/S1_frontend.json")
        car_set = index["tracks"][0]["sets"][0]
        self.assertEqual(car_set["cars"], ["s1_auto00"])
        for key, name in [("driving_data", "MAP1_drive.json"), ("cameras", "MAP1_cameras.json"),
                          ("hud", "GAME_hud.bin")]:
            self.assertEqual(car_set[key], "../stage outputs/" + name)
        self.command("--check", self.out)
        (self.root / "content.json").unlink()
        write_json(self.root / "generation.json", dict(format="tse-generation-evidence", schema=1,
                                                       driving_data=dict(path="MAP1_drive.json")))
        self.assertEqual(self.build()["tracks"], index["tracks"])
        front.unlink()
        self.assertIn(front.name, self.command("--check", self.out, ok=False))

    def test_bare_and_partial_stages_without_frontend(self):
        index = self.build()
        self.assertNotIn("s1_frontend", index)
        car_set = index["tracks"][0]["sets"][0]
        self.assertEqual(set(car_set), {"file", "cars", "hd"})
        self.assertEqual(len(car_set["cars"]), 2)
        write_json(self.root / "MAP1_drive.json", synthetic_drive_data(version=4))
        self.assertIn("driving_data", self.build()["tracks"][0]["sets"][0])
        self.command("--check", self.out)

    def test_stage_outputs_stay_with_their_own_track(self):
        for name in ("MAP2", "MAP3", "MAP1_reverse"):
            (self.root / (name + ".scrm")).write_bytes(track_bytes())
        write_json(self.root / "MAP1_drive.json", synthetic_drive_data())
        write_json(self.root / "MAP2_cameras.json", synthetic_cameras(track="MAP2"))
        write_hud(self.root, "MAP1", "MAP2")
        index = self.build()
        keys = [set(t["sets"][0]) - {"file", "cars", "hd"} for t in index["tracks"]]
        self.assertEqual(keys, [{"driving_data", "hud"}, {"cameras", "hud"}, set(), set()])
        self.command("--check", self.out)
        index["tracks"][1]["sets"][0]["driving_data"] = index["tracks"][0]["sets"][0]["driving_data"]
        write_json(self.out, index)
        self.assertIn("MAP2_drive.json", self.command("--check", self.out, ok=False))

    def test_wrong_track_or_malformed_file_keeps_previous_index(self):
        self.build()
        original = self.out.read_bytes()
        for name, value in [("MAP1_drive.json", synthetic_drive_data(track="MAP2")),
                            ("MAP1_cameras.json", synthetic_cameras(track="MAP2")),
                            ("MAP1_drive.json", synthetic_drive_data(version=99)),
                            ("MAP1_cameras.json", [])]:
            with self.subTest(name=name):
                write_json(self.root / name, value)
                self.assertIn(name, self.command("--work", self.root, "--out", self.out, ok=False))
                self.assertEqual(self.out.read_bytes(), original)
                (self.root / name).unlink()

    def test_wrong_hud_and_damaged_table(self):
        write_hud(self.root, "MAP2")
        self.assertIn("MAP1", self.command("--work", self.root, "--out", self.out, ok=False))
        write_hud(self.root, "MAP1")
        self.build()
        table = self.root / "GAME_hud.bin"
        table.write_bytes(table.read_bytes()[:-1])
        self.assertIn(table.name, self.command("--check", self.out, ok=False))

    def test_receipt_must_name_matching_files(self):
        write_generated(self.root)
        receipt = self.root / "content.json"
        original = json.loads(receipt.read_bytes())
        write_json(receipt, dict(original, cameras="MAP2_cameras.json"))
        self.assertIn("MAP1_cameras.json", self.command("--work", self.root, "--out", self.out, ok=False))
        write_json(receipt, original)
        self.assertIn("S1_frontend.json", self.command("--work", self.root, "--out", self.out, ok=False))
        manifest = self.root / "GAME_hud.json"
        write_json(manifest, dict(json.loads(manifest.read_bytes()), track="MAP2"))
        self.assertIn(manifest.name, self.command("--work", self.root, "--out", self.out, ok=False))
        manifest.unlink()
        self.assertIn(manifest.name, self.command("--work", self.root, "--out", self.out, ok=False))
        write_json(receipt, dict(original, track=[]))
        self.assertIn(receipt.name, self.command("--work", self.root, "--out", self.out, ok=False))

    def test_check_revalidates_sidecars_after_generation(self):
        cameras = self.root / "MAP1_cameras.json"
        write_json(cameras, synthetic_cameras())
        self.build()
        write_json(cameras, synthetic_cameras(track="MAP2"))
        self.assertIn(cameras.name, self.command("--check", self.out, ok=False))
        cameras.unlink()
        self.assertIn(cameras.name, self.command("--check", self.out, ok=False))

    def test_help_explains_the_product_path(self):
        help_text = self.command("--help")
        self.assertIn("Development tool", help_text)
        self.assertIn("installer", help_text)


if __name__ == "__main__":
    unittest.main()
