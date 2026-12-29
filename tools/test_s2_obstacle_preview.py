"""Invented obstacle points and a synthetic S2 track for placement review."""
import math
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

import numpy as np

from test_s2_verify import write_track, write_sources
import s2_obstacle_preview as preview
import scrm_io


def point(kind=1, model=0, handle=256):
    return struct.pack("<16i", 1, 0, kind, 256, -768, model, 0, 256, -768, 0, handle, -768, 0, 0, 0, 0)


def triangle():
    vertices = np.zeros(3, scrm_io.VERTEX_DTYPE)
    vertices["pos"] = [(1, 0, 0), (0, 2, 0), (0, 0, 1)]
    vertices["normal"] = (1, 0, 0)
    return vertices, np.arange(3, dtype=np.uint32)


class ObstaclePreview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "S2MAP8D.scrm"
        self.scene = write_track(self.source)
        self.road = mock.Mock()
        self.road.heights.return_value = [510, 512]
        self.centre = [(0.0, 0, 0), (math.pi / 2, 256, -768)]

    def test_row_is_not_elevation(self):
        result = preview.placements(point(model=1), 2, self.road, self.centre)
        self.assertEqual(result, [(1, 1., 2., -3., math.pi / 2)])
        self.road.heights.assert_called_once_with(256, -768)

    def test_reject_incomplete_or_ambiguous_points(self):
        for raw in (point()[:-1], point() + b"!", point(kind=0), point(model=1), point(model=-1), point(handle=3)):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                preview.placements(raw, 1, self.road, self.centre)
        for centre in ([], [(math.inf, 0, 0)]):
            with self.assertRaises(ValueError):
                preview.placements(point(), 1, self.road, centre)
        for heights in ([], [0, 30], [math.nan]):
            self.road.heights.return_value = heights
            with self.assertRaisesRegex(ValueError, "support"):
                preview.placements(point(), 1, self.road, self.centre)

    def test_separate_draw_retains_track_faces_and_transforms_normals(self):
        scene = self.scene
        places = preview.placements(point(), 1, self.road, self.centre)
        v, i = len(scene.vertices), len(scene.indices)
        preview.append_preview(scene, [triangle()], places + places)
        self.assertEqual(scene.parts[-1][1:5], [i, 6, 7, 0xffffffff])
        np.testing.assert_array_equal(scene.indices[i:], np.arange(v, v + 6))
        np.testing.assert_allclose(scene.vertices["pos"][v:v + 3], [(1, 2, -4), (1, 4, -3), (2, 2, -3)])
        np.testing.assert_allclose(scene.vertices["normal"][v], [0, 0, -1], atol=1e-6)
        dest = self.root / "copy.scrm"
        scrm_io.save_scrm(scene, dest, trailing=True)
        a, b = map(scrm_io.load_scrm, (self.source, dest))
        self.assertEqual(a.track_range(), b.track_range())
        self.assertEqual(a.parts, b.parts[:-1])
        np.testing.assert_array_equal(a.surf.face_ids, b.surf.face_ids)
        np.testing.assert_array_equal(a.vertices, b.vertices[:v])
        np.testing.assert_array_equal(a.indices, b.indices[:i])
        self.assertEqual(a.atlas, b.atlas)
        with self.assertRaises(ValueError):
            preview.append_preview(scene, [triangle()], places)

    def test_reject_wrong_scene_nonfinite_or_excessive_geometry(self):
        places = preview.placements(point(), 1, self.road, self.centre)
        with mock.patch.object(preview, "MAX_VERTICES", 2), self.assertRaises(ValueError):
            preview.append_preview(self.scene, [triangle()], places)
        model = triangle()
        model[0]["pos"][1, 0] = math.nan
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            preview.append_preview(self.scene, [model], places)
        self.scene.surf.game = 1
        with self.assertRaises(ValueError):
            preview.append_preview(self.scene, [triangle()], places)

    def test_empty_list_is_distinct_from_missing_input(self):
        write_sources(self.root)
        folder = self.root / "DATA" / "MAP8"
        dtr = folder / "MAP8DAT.DTR"
        dtr.write_text("OSTACLES\nEND_LIST\n" + dtr.read_text())
        self.enterContext(mock.patch.dict(preview.s2_track.TRACKS, {"MAP8": ("test",)}))
        dest = self.root / "out"
        self.assertEqual(preview.preview(self.root, self.source, dest), 0)
        self.assertFalse(dest.exists())
        (folder / "MAP8OST.SPL").write_bytes(point())
        with self.assertRaisesRegex(ValueError, "without models"):
            preview.preview(self.root, self.source, dest)
        dtr.write_text("OSTACLES\nsleft sright stest\nEND_LIST\n")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            preview.preview(self.root, self.source, dest)
        self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
