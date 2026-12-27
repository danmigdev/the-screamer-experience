"""Engine-facing checks on the verifier's invented S2 scene."""

from pathlib import Path
import struct
import tempfile
import unittest

import scrm_io
import surfaces
from s2.s2_scene_checks import check_scene
from test_s2_verify import write_track


class SceneChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "invented.scrm"
        write_track(path)
        self.scene = scrm_io.load_scrm(path)
        self.surf = self.scene.surf
        self.kinds = {self.surf.entries[1].kind}
        vertex = self.scene.vertices[0]
        self.key = int(vertex["tex_base"]), int(vertex["tex_size"])

    def test_material_only_road_kind_must_exist(self):
        self.surf.entries.append(surfaces.Entry(1))  # A derived material has no DTR kind.
        self.surf.materials[self.key] = 2
        check_scene(self.scene, self.kinds)
        self.surf.entries[2].kind = 77
        with self.assertRaisesRegex(ValueError, "unknown road kind"):
            check_scene(self.scene, self.kinds)

    def test_fallback_does_not_replace_a_tagged_face(self):
        self.surf.materials[self.key] = 1
        self.surf.face_ids[0] = 0
        with self.assertRaisesRegex(ValueError, "no SURF face"):
            check_scene(self.scene, self.kinds)
        self.surf.entries[0].kind = self.surf.entries[1].kind
        with self.assertRaisesRegex(ValueError, "entry zero"):
            check_scene(self.scene, self.kinds)

    def test_fallback_atlas_extent(self):
        width = self.scene.atlas_w
        end = width * self.scene.atlas_h
        self.surf.materials = {(width - 1, 1): 1, (end - 1, 0): 1}
        check_scene(self.scene, self.kinds)
        for key in ((end, 0), (end - 1, 1), (0, width), (0, self.scene.atlas_h << 16)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "outside atlas"):
                self.surf.materials = {key: 1}
                check_scene(self.scene, self.kinds)

    def test_first_valid_animation_row_wins(self):
        scene = self.scene
        stride = scene.atlas_w * 4
        scene.atlas += scene.atlas[-stride:]
        scene.atlas_h += 1
        check_scene(scene, self.kinds)
        # Both rows are valid. The engine resolves the earlier one by key,
        # even though the duplicate passes validation in isolation.
        scene.vertices["color"][3:] += 1
        with self.assertRaisesRegex(ValueError, "first valid ANM1"):
            check_scene(scene, self.kinds)
        # Leave the magic intact but invalidate the first frame offset.
        atlas = bytearray(scene.atlas)
        struct.pack_into("<i", atlas, len(atlas) - 2 * stride + 16, 1)
        scene.atlas = bytes(atlas)
        check_scene(scene, self.kinds)


if __name__ == "__main__":
    unittest.main()
