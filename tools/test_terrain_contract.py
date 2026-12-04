"""Pure synthetic terrain tag, BLND bounds and metadata compatibility tests."""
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
import terrain_blend as tb
from test_surfaces import patch, veg_chunk


def blend_chunk():
    row = struct.pack("<4I12B4f4B", 1, 0, 0, 0, 1, 1, 1, 3,
                      90, 100, 110, 128, 120, 130, 140, 0,
                      2.0, 3.0, 0.0, 0.0, 0, 255, 0, 255)
    return b"BLND" + struct.pack("<4I", 1, 20 + len(row), 1, 0) + row


def fixture():
    s = scrm_io.Scrm()
    s.vertices = np.zeros(18, scrm_io.VERTEX_DTYPE)
    s.vertices["pos"] = [(0, 0, 0), (1, 0, 0), (1, 0, 1),
                         (0, 0, 0), (1, 0, 1), (0, 0, 1),
                         (1, 0, 0), (2, 0, 0), (2, 0, 1),
                         (1, 0, 0), (2, 0, 1), (1, 0, 1),
                         (0, 1, 0), (1, 1, 0), (1, 1, 1),
                         (0, 2, 0), (1, 2, 0), (1, 2, 1)]
    s.vertices["normal"][:, 1] = 1
    s.vertices["uv"] = np.tile([(0, 0), (255, 0), (255, 255)], (6, 1))
    s.vertices["pattern"] = 5 | (0x1234 << 16)
    s.vertices["pattern"][12:15] |= np.uint32(6 << 29)
    s.vertices["pattern"][15:] |= np.uint32(7 << 29)
    s.vertices["color"] = 0xFFAABBCC
    s.vertices["tex_base"][6:12] = 1
    s.indices = np.arange(18, dtype=np.uint32)
    s.parts = [["track", 0, 12, 0, 0, (0, 0, 0), 0],
               ["car", 12, 6, 1, 0, (0, 0, 0), 0]]
    s.atlas_w, s.atlas_h = 2, 1
    s.atlas = bytes([80, 80, 80, 255, 40, 100, 40, 255])
    s.surf = surfaces.SurfData(game=1, track_tris=4,
                              entries=[surfaces.Entry(0), surfaces.Entry(1)],
                              face_ids=np.ones(4, np.uint8), materials={(0, 0): 1, (1, 0): 1})
    s.surf.tri_keys = s.indices[:12].reshape(-1, 3).copy()
    return s


class BlendCodecTests(unittest.TestCase):
    def setUp(self):
        self.blob = blend_chunk()

    def test_valid_table_and_offset(self):
        self.assertEqual(surfaces.blnd_size(b"pre" + self.blob + b"post", 3), len(self.blob))
        row = tb.read_blnd(self.blob)[0]
        self.assertEqual(row["tile"], (2, 3))
        self.assertEqual(row["nbr"], (1, 0))
        self.assertEqual(row["own_class"], 1)
        self.assertEqual(row["nbr_class"], 3)

    def test_empty_layer_table(self):
        data = b"BLND" + struct.pack("<4I", 1, 20, 0, 0)
        self.assertEqual(tb.read_blnd(data), [])

    def test_every_truncation(self):
        for size in range(len(self.blob)):
            with self.subTest(size=size):
                for reader in (surfaces.blnd_size, tb.read_blnd, tb.split_chunks):
                    # No chunks is legal to the splitter, but not a BLND table.
                    if size or reader != tb.split_chunks:
                        with self.assertRaises(ValueError):
                            reader(self.blob[:size])

    def test_bad_header_size_count_and_reserved(self):
        for offset, value in ((4, 2), (8, 0), (8, 19), (8, 21), (8, len(self.blob) + 1),
                              (8, 0xFFFFFFFF), (12, 0), (12, 256), (12, 0xFFFFFFFF), (16, 1)):
            with self.subTest(offset=offset, value=value):
                data = patch(self.blob, offset, "<I", value)
                for reader in (surfaces.blnd_size, tb.read_blnd, tb.split_chunks):
                    with self.assertRaises(ValueError):
                        reader(data)

    def test_bad_layer_fields(self):
        for offset, fmt, value in ((36, "<B", 5), (37, "<B", 4), (38, "<B", 10),
                                    (39, "<B", 10), (47, "<B", 1), (48, "<f", 0),
                                    (52, "<f", -1), (48, "<f", 65505), (52, "<f", 65505),
                                    (56, "<f", float("inf")),
                                    (60, "<f", float("nan"))):
            with self.subTest(offset=offset):
                with self.assertRaises(ValueError):
                    tb.read_blnd(patch(self.blob, offset, fmt, value))

    def test_duplicate_unknown_and_stray_bytes(self):
        for data in (self.blob * 2, self.blob + b"x", b"NOPE" + bytes(8)):
            with self.assertRaises(ValueError):
                tb.split_chunks(data)
        with self.assertRaises(ValueError):
            tb.read_blnd(self.blob + b"x")

    def test_three_chunk_walk(self):
        surf = surfaces.encode(fixture().surf)
        veg = veg_chunk()
        data = veg + surf + self.blob
        self.assertEqual(tb.split_chunks(data), [(b"VEG1", veg), (b"SURF", surf), (b"BLND", self.blob)])

    def test_surface_remap_uses_bounded_codec(self):
        sd = fixture().surf
        data = surfaces.encode(sd)
        changed = tb.surf_remap(data, 0, 6, [0, 3])
        loaded, _ = surfaces.decode(changed)
        np.testing.assert_array_equal(loaded.face_ids, [1] * 6)
        self.assertEqual(loaded.materials, sd.materials)
        for start, ins, parents in ((1, 6, [0]), (0, 5, [0]), (0, 99, [0]), (0, 6, [-1]), (0, 6, [4])):
            with self.assertRaises(ValueError):
                tb.surf_remap(data, start, ins, parents)
        with mock.patch.object(surfaces.np, "repeat", side_effect=AssertionError("expanded invalid data")):
            with self.assertRaises(ValueError):
                tb.surf_remap(patch(data, 24, "<I", surfaces.MAX_FACES + 1), 0, 6, [0])


class TerrainTagTests(unittest.TestCase):
    def test_exact_tag_detection_and_clearing_preserve_hd_field(self):
        v = np.zeros(8, scrm_io.VERTEX_DTYPE)
        low = 5 | (0x1FFF << 16)
        original = (np.arange(8, dtype=np.uint32) << 29) | low
        v["pattern"] = original
        np.testing.assert_array_equal(tb.is_blended(v["pattern"]), [False] * 4 + [True] + [False] * 3)
        tb.clear_blend_tags(v)
        expected = original.copy()
        expected[4] = low
        np.testing.assert_array_equal(v["pattern"], expected)
        self.assertEqual(int(v["pattern"][6] >> 29), 6)
        self.assertEqual(int(v["pattern"][7] >> 29), 7)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = str(Path(self.temp.name) / "source.scrm")
        self.target = str(Path(self.temp.name) / "target.scrm")

    def test_report_and_check_ignore_car_tags(self):
        s = fixture()
        # Non-textured car records must not trigger the terrain check's flag test.
        s.vertices["pattern"][12:] &= ~np.uint32(0xFF)
        s.vertices["pattern"][12:] |= np.uint32(1)
        s.blend = blend_chunk()
        scrm_io.save_scrm(s, self.source)
        ok, report = tb.check(self.source, self.source, log=lambda *_: None)
        self.assertTrue(ok, report)
        self.assertEqual(report["blended_triangles"], 0)
        with mock.patch("builtins.print") as output:
            self.assertEqual(tb.main(["report", self.source]), 0)
        self.assertEqual(output.call_args.args[0], "0 blended vertices of 18")

    def test_apply_and_reblend_preserve_car_records(self):
        s = fixture()
        cars = s.vertices[12:].copy()
        scrm_io.save_scrm(s, self.source)
        mapping = {(0, 0): 1, (1, 0): 3}
        with mock.patch.object(tb, "hd_classes", return_value=(mapping, "synthetic fixture")), \
             mock.patch.object(tb, "ground_class", side_effect=lambda cls, _stats: cls):
            report = tb.apply(self.source, self.target, subdivide=False, sidecar=False, log=lambda *_: None)
            self.assertGreater(report.get("vertices_blended", 0), 0, report)
            first = scrm_io.load_scrm(self.target)
            part = first.parts[1]
            np.testing.assert_array_equal(first.vertices[first.indices[part[1]:part[1] + part[2]]], cars)
            self.assertTrue(first.blend)
            report2 = tb.apply(self.target, self.source, subdivide=False, sidecar=False, log=lambda *_: None)
            self.assertGreater(report2.get("vertices_blended", 0), 0, report2)
        second = scrm_io.load_scrm(self.source)
        part = second.parts[1]
        np.testing.assert_array_equal(second.vertices[second.indices[part[1]:part[1] + part[2]]], cars)
        flags = second.vertices["pattern"]
        self.assertTrue(np.all(((flags >> 16) & 0x1FFF) == 0x1234))
        self.assertEqual(len(tb.read_blnd(second.blend)), report2["layers"])

    def test_track_wrapper_mixed_roundtrip_and_bad_tail(self):
        s = fixture()
        s.trailing, s.blend = veg_chunk(), blend_chunk()
        scrm_io.save_scrm(s, self.source, trailing=True)
        data = Path(self.source).read_bytes()
        tr = tb.Track(self.source)
        tr.save(self.target)
        self.assertEqual(Path(self.target).read_bytes(), data)
        Path(self.source).write_bytes(data + b"bad")
        with self.assertRaises(ValueError):
            tb.Track(self.source)

    def test_stale_surface_rejected_by_terrain_reader(self):
        s = fixture()
        scrm_io.save_scrm(s, self.source)
        data = Path(self.source).read_bytes()
        offset = len(data) - len(surfaces.encode(s.surf))
        Path(self.source).write_bytes(patch(data, offset + 20, "<I", 3))
        with self.assertRaises(ValueError):
            tb.Track(self.source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
