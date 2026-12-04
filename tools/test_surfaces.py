"""Asset-free SURF bounds, codec and SCRM remapping regressions."""
import copy
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import scrm_io
import surfaces


def sample():
    return surfaces.SurfData(
        game=1, default_tyre=0, track_start=0, track_tris=3,
        entries=[surfaces.Entry(0, name="none"),
                 surfaces.Entry(1, grip=(1, 0.75, 0.5), grip_raw=(4, 3, 2), name="abcdefghijklmnop")],
        face_ids=np.array([1, 1, 0], np.uint8), materials={(7, 16): 1})


def patch(data, offset, fmt, *values):
    result = bytearray(data)
    struct.pack_into(fmt, result, offset, *values)
    return bytes(result)


def veg_chunk():
    return (b"VEG1" + struct.pack("<I", 1)
            + struct.pack("<3I", 1, 256, 7)
            + struct.pack("<3I", 0, 1, 1)
            + struct.pack("<5I5f", 0, 0, 3, 0, 3, 1, 2, 3, 4, 5)
            + struct.pack("<I6f2I", 1, 0, 0, 0, 1, 0, 1, 0, 0)
            + struct.pack("<2f", 0, 0)
            + struct.pack("<2I", 0, 3)
            + struct.pack("<2I", 1, 0)
            + struct.pack("<4f", 0.8, 0.6, 0.35, 0.5))


class SurfaceCodecTests(unittest.TestCase):
    def setUp(self):
        self.sd = sample()
        self.blob = surfaces.encode(self.sd)
        self.runs = 32 + 48 * len(self.sd.entries)
        self.materials = self.runs + 4 + 8

    def assert_rejected_before_expansion(self, data):
        with mock.patch.object(surfaces.np, "repeat", side_effect=AssertionError("expanded invalid data")):
            with self.assertRaises(ValueError):
                surfaces.decode(data)

    def test_roundtrip(self):
        sd, size = surfaces.decode(self.blob)
        self.assertEqual(size, len(self.blob))
        self.assertEqual(surfaces.encode(sd), self.blob)
        np.testing.assert_array_equal(sd.face_ids, self.sd.face_ids)
        self.assertEqual(sd.materials, self.sd.materials)

    def test_empty_track_roundtrip(self):
        sd = surfaces.SurfData()
        data = surfaces.encode(sd)
        self.assertEqual(surfaces.encode(surfaces.decode(data)[0]), data)

    def test_decode_offset(self):
        sd, size = surfaces.decode(b"prefix" + self.blob + b"suffix", 6)
        self.assertEqual(size, len(self.blob))
        np.testing.assert_array_equal(sd.face_ids, self.sd.face_ids)

    def test_every_truncation(self):
        for end in range(len(self.blob)):
            with self.subTest(end=end):
                self.assert_rejected_before_expansion(self.blob[:end])

    def test_invalid_chunk_bounds_and_version(self):
        for offset, value in ((4, 2), (8, 0), (8, 11), (8, 87), (8, len(self.blob) + 1), (8, 0xFFFFFFFF)):
            with self.subTest(offset=offset, value=value):
                self.assert_rejected_before_expansion(patch(self.blob, offset, "<I", value))
        with self.assertRaises(ValueError):
            surfaces.decode(self.blob, -1)

    def test_reads_cannot_escape_declared_chunk(self):
        self.assert_rejected_before_expansion(patch(self.blob, 8, "<I", 88))
        larger = patch(self.blob + b"junk", 8, "<I", len(self.blob) + 4)
        self.assert_rejected_before_expansion(larger)

    def test_invalid_counts(self):
        for offset, value in ((28, 0), (28, 256), (28, 0xFFFFFFFF),
                              (self.runs, 4), (self.runs, 0xFFFFFFFF),
                              (self.materials, 0xFFFFFFFF)):
            with self.subTest(offset=offset, value=value):
                self.assert_rejected_before_expansion(patch(self.blob, offset, "<I", value))

    def test_invalid_game_tyre_class_and_none_entry(self):
        for offset, fmt, value in ((12, "<I", 4), (16, "<I", 3), (32, "<B", 1),
                                    (80, "<B", len(surfaces.CLASSES))):
            with self.subTest(offset=offset):
                self.assert_rejected_before_expansion(patch(self.blob, offset, fmt, value))

    def test_invalid_grips(self):
        for offset in (88, 100):
            for value in (float("nan"), float("inf"), -float("inf"), -1):
                with self.subTest(offset=offset, value=value):
                    self.assert_rejected_before_expansion(patch(self.blob, offset, "<f", value))

    def test_invalid_runs(self):
        for value in (1, (2 << 8) | 2, (1 << 8) | 1, (4 << 8) | 1):
            with self.subTest(value=value):
                self.assert_rejected_before_expansion(patch(self.blob, self.runs + 4, "<I", value))

    def test_large_rle_never_allocates_faces(self):
        self.assert_rejected_before_expansion(patch(self.blob, 24, "<I", surfaces.MAX_FACES + 1))
        for total in (surfaces.MAX_FACES, 3):
            data = patch(self.blob, 24, "<I", total)
            data = patch(data, self.runs + 4, "<I", (0xFFFFFF << 8) | 1)
            self.assert_rejected_before_expansion(data)
        # Two individually bounded runs also must not exceed the aggregate cap.
        data = patch(self.blob, 24, "<I", surfaces.MAX_FACES)
        data = patch(data, self.runs + 4, "<2I", (6_000_000 << 8) | 1, 6_000_000 << 8)
        self.assert_rejected_before_expansion(data)

    def test_face_limit_is_inclusive_without_large_allocation(self):
        data = patch(self.blob, 24, "<I", surfaces.MAX_FACES)
        data = patch(data, self.runs + 4, "<2I", ((surfaces.MAX_FACES - 1) << 8) | 1, 1 << 8)
        with mock.patch.object(surfaces.np, "repeat", return_value=np.zeros(0, np.uint8)) as expand:
            sd, _ = surfaces.decode(data)
        self.assertEqual(sd.track_tris, surfaces.MAX_FACES)
        self.assertEqual(int(expand.call_args.args[1].sum()), surfaces.MAX_FACES)

    def test_invalid_material_entries_reserved_and_duplicates(self):
        for offset, value in ((self.materials + 12, 2), (self.materials + 14, 1)):
            with self.subTest(offset=offset):
                self.assert_rejected_before_expansion(patch(self.blob, offset, "<H", value))
        data = self.blob + self.blob[-12:]
        data = patch(data, 8, "<I", len(data))
        data = patch(data, self.materials, "<I", 2)
        self.assert_rejected_before_expansion(data)

    def test_encode_rejects_header_and_id_invariants(self):
        for attr, value in (("game", 4), ("default_tyre", -1), ("track_start", -1),
                            ("track_tris", surfaces.MAX_FACES + 1), ("track_tris", 2),
                            ("face_ids", [1, 1, 256]), ("face_ids", [1, -1, 0]),
                            ("face_ids", [1.0, 1.0, 0.0]), ("face_ids", [[1, 1, 0]]),
                            ("entries", []), ("entries", [surfaces.Entry(0)] * 256),
                            ("materials", {(7, 16): 2}), ("materials", {(-1, 16): 1})):
            with self.subTest(attr=attr, value=str(value)[:50]):
                sd = copy.deepcopy(self.sd)
                setattr(sd, attr, value)
                with self.assertRaises(ValueError):
                    surfaces.encode(sd)

    def test_encode_rejects_invalid_entries(self):
        for attr, value in (("cls", 255), ("grip", (1, 2)), ("grip", (1, float("nan"), 0)),
                            ("grip_raw", (-1, 0, 0)), ("grip", (1e100, 0, 0)),
                            ("flags", 256), ("kind", 128)):
            with self.subTest(attr=attr, value=value):
                sd = copy.deepcopy(self.sd)
                setattr(sd.entries[1], attr, value)
                with self.assertRaises(ValueError):
                    surfaces.encode(sd)

    def test_chunk_walk_legacy_and_combined(self):
        veg = veg_chunk()
        self.assertEqual(surfaces.veg1_size(veg, 0), len(veg))
        self.assertEqual(surfaces.walk_chunks(veg, 0), [("VEG1", 0, len(veg))])
        self.assertEqual(surfaces.walk_chunks(veg + self.blob, 0),
                         [("VEG1", 0, len(veg)), ("SURF", len(veg), len(self.blob))])
        self.assertEqual(surfaces.walk_chunks(b"", 0), [])

    def test_chunk_walk_rejects_zero_progress_duplicates_and_trailing(self):
        for data in (b"SURF" + struct.pack("<2I", 1, 0), self.blob + b"x", self.blob * 2,
                     veg_chunk() * 2, b"NOPE" + bytes(8)):
            with self.subTest(length=len(data)):
                with self.assertRaises(ValueError):
                    surfaces.walk_chunks(data, 0)
        for offset in (-1, len(self.blob) + 1):
            with self.assertRaises(ValueError):
                surfaces.walk_chunks(self.blob, offset)

    def test_veg_bounds_and_version(self):
        veg = veg_chunk()
        for end in range(len(veg)):
            with self.subTest(end=end):
                with self.assertRaises(ValueError):
                    surfaces.veg1_size(veg[:end], 0)
        for offset in (8, 24, 28, 72, 124):
            with self.subTest(offset=offset):
                with self.assertRaises(ValueError):
                    surfaces.veg1_size(patch(veg, offset, "<I", 0xFFFFFFFF), 0)
        with self.assertRaises(ValueError):
            surfaces.veg1_size(patch(veg, 4, "<I", 2), 0)


class ScrmSurfaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "track.scrm"
        self.s = scrm_io.Scrm()
        self.s.vertices = np.zeros(5, scrm_io.VERTEX_DTYPE)
        self.s.vertices["tex_base"] = 7
        self.s.vertices["tex_size"] = 16
        self.s.indices = np.array([0, 1, 2, 1, 2, 3, 2, 3, 4], np.uint32)
        self.s.parts = [["track", 0, 9, 0, 0, (0, 0, 0), 0]]
        self.s.surf = sample()
        self.s.surf.tri_keys = self.s.indices.reshape(-1, 3).copy()
        self.s.trailing = veg_chunk()

    def test_roundtrip_with_and_without_veg(self):
        for trailing in (False, True):
            with self.subTest(trailing=trailing):
                scrm_io.save_scrm(self.s, self.path, trailing=trailing)
                first = self.path.read_bytes()
                loaded = scrm_io.load_scrm(self.path)
                self.assertEqual(loaded.trailing, self.s.trailing if trailing else b"")
                scrm_io.save_scrm(loaded, self.path, trailing=trailing)
                self.assertEqual(self.path.read_bytes(), first)

    def test_mixed_chunks_roundtrip_and_keep_blnd_without_veg(self):
        row = bytes(28) + struct.pack("<4f", 1, 1, 0, 0) + bytes(4)
        self.s.blend = b"BLND" + struct.pack("<4I", 1, 68, 1, 0) + row
        scrm_io.save_scrm(self.s, self.path, trailing=True)
        first = self.path.read_bytes()
        loaded = scrm_io.load_scrm(self.path)
        self.assertEqual(loaded.trailing, self.s.trailing)
        self.assertEqual(loaded.blend, self.s.blend)
        scrm_io.save_scrm(loaded, self.path, trailing=True)
        self.assertEqual(self.path.read_bytes(), first)
        scrm_io.save_scrm(loaded, self.path)
        without_veg = scrm_io.load_scrm(self.path)
        self.assertEqual(without_veg.trailing, b"")
        self.assertEqual(without_veg.blend, self.s.blend)
        np.testing.assert_array_equal(without_veg.surf.face_ids, self.s.surf.face_ids)

    def test_malformed_blnd_does_not_truncate_destination(self):
        scrm_io.save_scrm(self.s, self.path)
        first = self.path.read_bytes()
        self.s.blend = b"BLND" + struct.pack("<4I", 1, 0, 0, 0)
        with self.assertRaises(ValueError):
            scrm_io.save_scrm(self.s, self.path)
        self.assertEqual(self.path.read_bytes(), first)

    def test_legacy_without_surf(self):
        self.s.surf = None
        for trailing in (False, True):
            scrm_io.save_scrm(self.s, self.path, trailing=trailing)
            first = self.path.read_bytes()
            loaded = scrm_io.load_scrm(self.path)
            self.assertIsNone(loaded.surf)
            scrm_io.save_scrm(loaded, self.path, trailing=trailing)
            self.assertEqual(self.path.read_bytes(), first)

    def test_load_rejects_stale_track_mapping(self):
        scrm_io.save_scrm(self.s, self.path)
        data = self.path.read_bytes()
        off = len(data) - len(surfaces.encode(self.s.surf))
        self.path.write_bytes(patch(data, off + 20, "<I", 3))
        with self.assertRaisesRegex(ValueError, "track range"):
            scrm_io.load_scrm(self.path)
        self.path.write_bytes(patch(data, 60 + 36, "<I", 6))
        with self.assertRaisesRegex(ValueError, "track range"):
            scrm_io.load_scrm(self.path)

    def test_load_rejects_invalid_track_bounds(self):
        scrm_io.save_scrm(self.s, self.path)
        data = self.path.read_bytes()
        for offset, value in ((60 + 32, 99), (60 + 36, 12), (60 + 36, 8), (124 + 5 * 48, 99)):
            with self.subTest(offset=offset, value=value):
                self.path.write_bytes(patch(data, offset, "<I", value))
                with self.assertRaises(ValueError):
                    scrm_io.load_scrm(self.path)

    def test_intentional_reorder_winding_and_new_material_remap(self):
        scrm_io.save_scrm(self.s, self.path)
        loaded = scrm_io.load_scrm(self.path)
        loaded.indices = np.array([4, 3, 2, 2, 1, 0, 0, 3, 4, 1, 2, 3], np.uint32)
        loaded.parts[0][2] = 12
        scrm_io.save_scrm(loaded, self.path)
        remapped = scrm_io.load_scrm(self.path)
        np.testing.assert_array_equal(remapped.surf.face_ids, [0, 1, 1, 1])
        self.assertEqual(remapped.surf.track_tris, 4)

    def test_invalid_surface_does_not_truncate_destination(self):
        scrm_io.save_scrm(self.s, self.path)
        first = self.path.read_bytes()
        self.s.surf.face_ids = np.array([1], np.uint8)
        with self.assertRaises(ValueError):
            scrm_io.save_scrm(self.s, self.path)
        self.assertEqual(self.path.read_bytes(), first)

    def test_bad_original_mapping_is_not_repaired_during_geometry_edit(self):
        scrm_io.save_scrm(self.s, self.path)
        first = self.path.read_bytes()
        self.s.indices = self.s.indices[:6].copy()
        self.s.parts[0][2] = 6
        self.s.surf.face_ids = np.array([1], np.uint8)
        with self.assertRaises(ValueError):
            scrm_io.save_scrm(self.s, self.path)
        self.assertEqual(self.path.read_bytes(), first)

    def test_invalid_trailing_does_not_truncate_destination(self):
        scrm_io.save_scrm(self.s, self.path)
        first = self.path.read_bytes()
        self.s.trailing = b"SURF" + struct.pack("<2I", 1, 0)
        with self.assertRaises(ValueError):
            scrm_io.save_scrm(self.s, self.path, trailing=True)
        self.assertEqual(self.path.read_bytes(), first)


if __name__ == "__main__":
    unittest.main(verbosity=2)
