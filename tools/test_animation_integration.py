"""Asset-free validation of exported animation tables consumed by HD generation."""
from pathlib import Path
import struct
import sys
import unittest
from unittest import mock
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import flipbook


class AtlasSequenceTests(unittest.TestCase):
    def setUp(self):
        self.atlas = np.zeros((3, 256, 4), np.uint8)
        self.base, self.size = 260, 1
        self.colour = (253 << 24) | (1 << 16) | 1
        struct.pack_into('<4I2i', self.atlas.data, 2048, flipbook.MAGIC, self.base, self.size, 2, 0, -256)

    def test_shared_classifiers_accept_animation_loader_contract(self):
        import hd_textures
        import surfaces
        import terrain_blend
        with mock.patch.object(hd_textures, 'load_scrm', return_value=({}, self.atlas, {}, {})):
            self.assertEqual(surfaces._material_classes('synthetic.scrm', 'SYNTHETIC'), {})
            self.assertEqual(terrain_blend.hd_classes('synthetic.scrm', 'SYNTHETIC', sidecar=False)[0], {})

    def test_menu_preserves_animation_controls(self):
        source = (Path(__file__).resolve().parents[1] / 'src/main.cpp').read_text(encoding='utf-8')
        keep = source.split('FrontendBaseArgs(int argc', 1)[1].split('std::vector<std::wstring> out;', 1)[0]
        for name in ('--no-anim', '--original-anim', '--no-waterfalls', '--waterfall-flow', '--camera-fix'):
            self.assertIn('L"' + name + '"', keep)

    def test_signed_offsets_and_legacy_bytes(self):
        before = self.atlas.tobytes()
        self.assertEqual(flipbook.atlas_sequence(self.atlas, self.base, self.size, self.colour), [(260, 1), (4, 1)])
        self.assertEqual(self.atlas.tobytes(), before)

    def test_table_header_and_frame_bounds(self):
        for offset, value in ((2048, 0), (2052, 99), (2056, 0), (2060, 0), (2060, 253),
                              (2064, 1), (2068, 252), (2068, 0xfffffed4)):
            with self.subTest(offset=offset, value=value):
                bad = self.atlas.copy()
                struct.pack_into('<I', bad.data, offset, value)
                with self.assertRaises(ValueError):
                    flipbook.atlas_sequence(bad, self.base, self.size, self.colour)

    def test_vertex_metadata_and_dimensions(self):
        for colour in (self.colour + 1, self.colour + (1 << 16), 0xffffffff):
            with self.assertRaises(ValueError):
                flipbook.atlas_sequence(self.atlas, self.base, self.size, colour)
        with self.assertRaises(ValueError):
            flipbook.atlas_sequence(self.atlas[:, :255], self.base, self.size, self.colour)

    def test_frame_can_cross_atlas_row_with_linear_addressing(self):
        struct.pack_into('<I', self.atlas.data, 2056, 255)
        struct.pack_into('<i', self.atlas.data, 2068, -240)
        # Base 250 plus width 256 crosses a row but remains before the table.
        struct.pack_into('<I', self.atlas.data, 2052, 250)
        self.assertEqual(flipbook.atlas_sequence(self.atlas, 250, 255, (253 << 24) | (1 << 16) | 2),
                         [(250, 255), (10, 255)])


if __name__ == '__main__':
    unittest.main(verbosity=2)
