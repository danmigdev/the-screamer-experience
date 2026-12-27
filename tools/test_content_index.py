"""Development index tests using invented S1 tracks and sidecars."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from test_installation import synthetic_cameras, synthetic_drive_data, write_json
from test_s1_poses import synthetic_poses

TOOL = Path(__file__).with_name("content_index.py").resolve()


def track_bytes():
    header = struct.pack("<4s8I6f", b"SCRM", 5, 3, 3, 3, 256, 1, 10, 0, *([0.] * 6))
    parts = b"".join(struct.pack("<32s4I4f", name, 0, 3, kind, owner, 0, 0, 0, 0)
                     for name, kind, owner in [(b"road", 0, 0), (b"auto00", 1, 0), (b"extra", 1, 1)])
    line = struct.pack("<I", 4) + b"".join(struct.pack("<4f", x, 0, z, 0)
                                          for x, z in [(0, 0), (9, 0), (9, 6), (0, 6)])
    return header + parts + bytes(3 * 48) + struct.pack("<3I", 0, 1, 2) + bytes(1024) + line * 10


def motion(track):
    header = struct.pack("<4sI8s6I", b"SMOT", 1, track.encode("ascii"), 256, 1, 0, 3, 3, 1)
    triangle = b"".join(struct.pack("<8f4I", x, y, 0, 0, 0, 1, 0, 0, 0xFFFFFFFF, 0, 0, 0)
                        for x, y in ((0, 0), (1, 0), (0, 1)))
    return (header + triangle + struct.pack("<3I", 0, 1, 2) + struct.pack("<IIIf", 0, 3, 2, 1)
            + struct.pack("<14f", 0, 0, 0, -1, 0, 1, 0, 0, 0, 2, 1, 2, -1, 2))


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


def write_layout(root, name, scenery=True):
    forward = name.removesuffix("I")
    (root / (name + ".scrm")).write_bytes(track_bytes())
    write_json(root / (name + "_drive.json"), synthetic_drive_data(track=name))
    write_json(root / (name + "_cameras.json"), synthetic_cameras(track=name))
    write_hud(root, name)
    for suffix in ("_hud.bin", "_hud.png"):
        (root / ("GAME" + suffix)).rename(root / (name + suffix))
    write_json(root / (name + "_hud.json"), dict(format="tse-s1-hud", version=1, track=name,
               table=name + "_hud.bin", radar_walls=[dict(track=name, segments=1)]))
    if name == forward:
        for suffix in ("_hd.bin", "_hd.png"):
            (root / (name + suffix)).write_bytes(b"fixture")
    (root / (name + "_cockpit.bin")).write_bytes(b"fixture")
    row = dict(track=name + ".scrm", hd_table=forward + "_hd.bin", hd_texture=forward + "_hd.png",
               cockpit=name + "_cockpit.bin", driving_data=name + "_drive.json",
               cameras=name + "_cameras.json", hud=name + "_hud.bin")
    if scenery:
        row.update(motion=name + "_motion.bin", poses=name + "_poses.bin")
        (root / row["motion"]).write_bytes(motion(name))
        (root / row["poses"]).write_bytes(synthetic_poses(name))
    return row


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

    def test_ordered_receipt_and_installed_generation_use_per_track_hud(self):
        rows = [write_layout(self.root, name, scenery=False) for name in ("MAP2", "MAP1")]
        receipt = self.root / "content.json"
        doc = dict(format="tse-local-content", schema=2, tracks=rows)
        write_json(receipt, doc)
        (self.root / "MAP3.scrm").write_bytes(track_bytes())
        tracks = self.build()["tracks"]
        self.assertEqual([t["base"] for t in tracks], ["MAP2", "MAP1"])
        for t in tracks:
            self.assertEqual(t["sets"][0]["hud"], "../stage outputs/" + t["base"] + "_hud.bin")
            self.assertEqual(t["sets"][0]["cars"], ["s1_auto00"])
        self.command("--check", self.out)
        for bad in ([], [None], rows * 2, [dict(rows[0], hud=rows[1]["hud"])], [dict(rows[0], cockpit=None)]):
            write_json(receipt, dict(doc, tracks=bad))
            self.assertIn(receipt.name, self.command("--work", self.root, "--out", self.out, ok=False))
        receipt.unlink()
        evidence = self.root / "generation.json"
        generation = dict(format="tse-generation-evidence", schema=1,
                          tracks=[dict(driving_data=dict(path=row["driving_data"])) for row in rows])
        write_json(evidence, generation)
        self.assertEqual(self.build()["tracks"], tracks)
        for bad in ([], [None], [{}], dict(), [dict(driving_data=dict(path=[]))]):
            write_json(evidence, dict(generation, tracks=bad))
            self.assertIn(evidence.name, self.command("--work", self.root, "--out", self.out, ok=False))

    def test_ready_cars_keep_sparse_owners_in_both_indexes(self):
        track = write_layout(self.root, "MAP1", scenery=False)
        receipt = self.root / "content.json"
        doc = dict(format="tse-local-content", schema=2, tracks=[track], ready_cars=[0, 2])
        write_json(receipt, doc)
        self.assertIn("ready car body", self.command("--work", self.root, "--out", self.out, ok=False))
        source = bytearray(track_bytes())
        struct.pack_into("<32s4I", source, 60 + 2 * 64, b"auto02", 0, 3, 1, 2)
        (self.root / track["track"]).write_bytes(source)
        ix = self.build()
        row = ix["tracks"][0]["sets"][0]
        self.assertEqual(row["cars"], ["s1_auto00", "s1_auto02"])
        self.assertEqual(row["s1_models"], [0, 2])
        self.command("--check", self.out)
        for bad in (None, [], [False], [0, 0], [2, 0], [0, 6]):
            write_json(receipt, dict(doc, ready_cars=bad))
            self.assertIn("ready car list", self.command("--work", self.root, "--out", self.out, ok=False))
        receipt.unlink()
        write_json(self.root / "generation.json", dict(format="tse-generation-evidence", schema=1,
                   ready_cars=[0, 2], tracks=[dict(driving_data=dict(path=track["driving_data"]))]))
        self.assertEqual(self.build()["tracks"], ix["tracks"])

    def test_twelve_original_layouts_share_only_the_forward_hd_pack(self):
        names = [f"MAP{n}{suffix}" for suffix in ("", "I") for n in range(1, 7)]
        rows = [write_layout(self.root, name) for name in names]
        receipt = self.root / "content.json"
        write_json(receipt, dict(format="tse-local-content", schema=2, tracks=rows))
        index = self.build()
        tracks = index["tracks"]
        self.assertEqual([track["base"] for track in tracks], names)
        self.assertEqual(index["games"][0]["tracks"], ["s1_" + name.lower() for name in names])
        for i, (entry, row) in enumerate(zip(tracks, rows)):
            self.assertEqual(entry["variant"], "original")
            self.assertEqual(entry["sky"], tracks[i % 6]["sky"])
            car_set = entry["sets"][0]
            self.assertTrue(car_set["hd"])
            self.assertEqual(car_set["cars"], ["s1_auto00"])
            for key, path in row.items():
                self.assertEqual(car_set["file" if key == "track" else key], "../stage outputs/" + path)
        self.command("--check", self.out)
        receipt.unlink()
        # Installed evidence retains the record identities after the receipt is removed.
        records = [dict(track=name, driving_data=dict(path=row["driving_data"]),
                        motion=dict(path=row["motion"]), poses=dict(path=row["poses"]))
                   for name, row in zip(names, rows)]
        evidence = self.root / "generation.json"
        write_json(evidence, dict(format="tse-generation-evidence", schema=1, tracks=records))
        self.assertEqual(self.build()["tracks"], tracks)
        records[-1]["motion"] = records[0]["motion"]
        write_json(evidence, dict(format="tse-generation-evidence", schema=1, tracks=records))
        self.assertIn("MAP6I_motion.bin", self.command("--work", self.root, "--out", self.out, ok=False))

    def test_prop_sidecar_in_receipt_and_installed_evidence(self):
        from test_s1_props import synthetic_props
        row = write_layout(self.root, "MAP2")
        row["props"] = "MAP2_props.bin"
        data = bytearray(synthetic_props("MAP2"))
        struct.pack_into("<I", data, 20, 1)
        (self.root / row["props"]).write_bytes(data)
        receipt = self.root / "content.json"
        write_json(receipt, dict(format="tse-local-content", schema=2, tracks=[row]))
        index = self.build()
        self.assertEqual(index["tracks"][0]["sets"][0]["props"], "../stage outputs/MAP2_props.bin")
        self.command("--check", self.out)
        receipt.unlink()
        record = dict(track="MAP2", driving_data=dict(path=row["driving_data"]), props=dict(path=row["props"]))
        evidence = self.root / "generation.json"
        write_json(evidence, dict(format="tse-generation-evidence", schema=1, tracks=[record]))
        self.assertEqual(self.build()["tracks"], index["tracks"])
        record["props"] = dict(path="MAP1_props.bin")
        write_json(evidence, dict(format="tse-generation-evidence", schema=1, tracks=[record]))
        self.assertIn("MAP2_props.bin", self.command("--work", self.root, "--out", self.out, ok=False))

    def test_reverse_receipt_requires_forward_partner_and_layout_specific_sidecars(self):
        forward, reverse = [write_layout(self.root, name) for name in ("MAP1", "MAP1I")]
        receipt = self.root / "content.json"
        doc = dict(format="tse-local-content", schema=2, tracks=[forward, reverse])
        write_json(receipt, doc)
        self.assertEqual([t["base"] for t in self.build()["tracks"]], ["MAP1", "MAP1I"])
        original = self.out.read_bytes()
        missing = {k: v for k, v in reverse.items() if k not in ("motion", "poses")}
        for bad in ([reverse], [forward, missing], [forward, dict(missing, poses=reverse["poses"])],
                    [forward, dict(reverse, hd_table="MAP1I_hd.bin")],
                    [forward, dict(reverse, hd_texture="MAP2_hd.png")],
                    [forward, dict(reverse, motion=forward["motion"])],
                    [forward, dict(reverse, cockpit=forward["cockpit"])],
                    [forward, dict(reverse, hud=forward["hud"])],
                    [forward, dict(reverse, cameras=forward["cameras"])],
                    [forward, dict(reverse, driving_data=forward["driving_data"])]):
            write_json(receipt, dict(doc, tracks=bad))
            self.assertIn(receipt.name, self.command("--work", self.root, "--out", self.out, ok=False))
            self.assertEqual(self.out.read_bytes(), original)
        write_json(receipt, doc)
        (self.root / "MAP1I_hd.bin").write_bytes(b"stale")
        self.assertIn("forward HD", self.command("--work", self.root, "--out", self.out, ok=False))

    def test_bare_layouts_validate_motion_and_pose_headers_on_build_and_check(self):
        write_layout(self.root, "MAP1")
        reverse = write_layout(self.root, "MAP1I")
        tracks = self.build()["tracks"]
        self.assertEqual([t["base"] for t in tracks], ["MAP1", "MAP1I"])
        self.assertEqual(tracks[1]["sets"][0]["hd_table"], "../stage outputs/MAP1_hd.bin")
        self.command("--check", self.out)
        for key, replacement in (("poses", synthetic_poses("MAP1")), ("poses", synthetic_poses("MAP1I", 6)),
                                 ("motion", motion("MAP1")), ("motion", motion("MAP1I")[:-1]),
                                 ("motion", b"SMOT"), ("poses", b"SPOS")):
            path = self.root / reverse[key]
            previous = path.read_bytes()
            path.write_bytes(replacement)
            self.assertIn(path.name, self.command("--check", self.out, ok=False))
            self.assertIn(path.name, self.command("--work", self.root, "--out", self.out, ok=False))
            path.write_bytes(previous)
        (self.root / "MAP1.scrm").unlink()
        self.assertIn("paired forward", self.command("--work", self.root, "--out", self.out, ok=False))

    def test_bare_and_partial_stages_without_frontend(self):
        index = self.build()
        self.assertNotIn("s1_frontend", index)
        car_set = index["tracks"][0]["sets"][0]
        self.assertEqual(set(car_set), {"file", "cars", "hd"})
        self.assertEqual(len(car_set["cars"]), 2)
        for version in (3, 4, 5):
            with self.subTest(version=version):
                write_json(self.root / "MAP1_drive.json", synthetic_drive_data(version=version))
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

    def test_game_identity_in_mixed_install(self):
        other = self.root / "agent_s2" / "tracks"
        other.mkdir(parents=True)
        (other / "S2MAP1D.scrm").write_bytes(track_bytes())
        index = self.build()
        self.assertEqual([track["game"] for track in index["tracks"]], ["s1", "s2"])
        self.command("--check", self.out)
        for games in (None, [], [None], [{"id": []}]):
            write_json(self.out, dict(index, games=games))
            self.assertIn("problem:", self.command("--check", self.out, ok=False))
        for section, key, value in (("games", "id", None), ("games", "id", "future"),
                                    ("games", "id", "s2"), ("cars", "game", "s2"),
                                    ("tracks", "game", "future"), ("tracks", "game", None),
                                    ("games", "tracks", [index["tracks"][1]["id"]]),
                                    ("games", "cars", [index["cars"][-1]["id"]])):
            with self.subTest(section=section, key=key, value=value):
                doc = json.loads(json.dumps(index))
                if value is None:
                    del doc[section][0][key]
                else:
                    doc[section][0][key] = value
                write_json(self.out, doc)
                self.assertIn("problem:", self.command("--check", self.out, ok=False))
        index["tracks"][0]["sets"][0]["cars"] = [index["cars"][-1]["id"]]
        write_json(self.out, index)
        self.assertIn("wrong game", self.command("--check", self.out, ok=False))

    def test_help_explains_the_product_path(self):
        help_text = self.command("--help")
        self.assertIn("Development tool", help_text)
        self.assertIn("installer", help_text)


if __name__ == "__main__":
    unittest.main()
