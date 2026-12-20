"""Asset-free validation of exported animation tables consumed by HD generation."""
import copy
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent))
import flipbook
import hd_textures as hd


# A ping-pong ending with a held frame zero, then a separate static material.
FRAMES = (48, 16, 32, 64, 32, 16, 48, 48)
STATIC = 80
SIZE = 7 | (7 << 16)


def synthetic_track(animated=True, *, contacts=False):
    """A car triangle and a scenery triangle, with invented 8x8 textures and an optional ANM1 row."""
    revision, contact = -5, b''
    indices = list(range(6))
    if contacts:
        import repair_shadow
        revision = repair_shadow.REVISION
        part = repair_shadow.contact_part(0)
        part[1:3] = [len(indices), 3]
        contact = repair_shadow.PART.pack(*part)
        indices.extend((0, 1, 2))
    header = struct.pack('<4s8I6f', b'SCRM', 5, 6, len(indices), 2 + int(contacts), 256, 9, 1, 0, *([0.0] * 6))
    car = struct.pack('<32s4I4f', b'auto00', 0, 3, 1, 0, 0, 0, 0, revision)
    scenery = struct.pack('<32s4I4f', b'track', 3, 3, 0, 0, 0, 0, 0, 0)
    vertices = np.zeros(6, dtype=hd.VERTEX)
    vertices['pos'] = [(0, 0, 0), (1, 0, 0), (0, 1, 0)] * 2
    vertices['normal'] = (0, 0, 1)
    vertices['uv'] = [(0, 0), (255, 0), (0, 255)] * 2
    vertices['color'] = 0xFFFFFFFF
    vertices['pattern'] = [5] * 3 + [6] * 3
    vertices['base'] = [STATIC] * 3 + [FRAMES[0]] * 3
    vertices['size'] = SIZE
    atlas = np.zeros((9, 256, 4), dtype=np.uint8)
    for base in set(FRAMES) | {STATIC}:
        atlas[:8, base:base + 8] = (base, 37, 127, 255)
    if animated:
        vertices['color'][3:] = (253 << 24) | ((len(FRAMES) - 1) << 16) | 8
        struct.pack_into('<4I8i', atlas.data, 8 * 1024, flipbook.MAGIC, FRAMES[0], SIZE, len(FRAMES),
                         *(base - FRAMES[0] for base in FRAMES))
    return (header + car + scenery + contact + vertices.tobytes() + struct.pack(f'<{len(indices)}I', *indices)
            + atlas.tobytes() + struct.pack('<I', 4) + bytes(4 * 16))


def write_synthetic_hd(content, track, base='cpu-bicubic', *, second_paint=None, extra_stills=()):
    """The three matching HD files for synthetic_track(), without running a converter."""
    stem = Path(content) / (track + '_hd')
    stills = (STATIC,) if second_paint is None else (STATIC, second_paint)
    stills += tuple(extra_stills)
    keys = sorted(set(FRAMES) | set(stills))
    image = Image.new('RGBA', (8192, 64))
    table = bytearray(struct.pack('<4s5I', b'SCHD', 2, 4, *image.size, len(FRAMES) + len(stills)))
    materials = []
    for index, address in enumerate((*FRAMES, *stills)):
        x = 16 + keys.index(address) * 64
        rect = [x, 16, 32, 32]
        image.paste((address, 37, 127, 255), (x, 16, x + 32, 48))
        info = hd.FLAG_COVERAGE if address not in stills else 0
        if index == 0:
            info |= hd.FLAG_FRAMES | ((len(FRAMES) - 1) << 16)
        table += struct.pack('<7I', address, SIZE, *rect, info)
        if index == 0 or index >= len(FRAMES):
            materials.append(dict(index=index, base=address, size=SIZE, rect=rect, info=info))
    metadata = dict(format='SCHD-materials', version=1, track=track, scale=4, atlas=stem.name + '.png',
                    atlas_size=list(image.size), base=base, materials=materials)
    stem.with_suffix('.bin').write_bytes(table)
    image.save(stem.with_suffix('.png'))
    (stem.parent / (stem.name + '_materials.json')).write_text(json.dumps(metadata) + '\n', encoding='utf-8')


class AtlasSequenceTests(unittest.TestCase):
    def setUp(self):
        self.atlas = np.zeros((3, 256, 4), np.uint8)
        self.base, self.size = 260, 1
        self.colour = (253 << 24) | (1 << 16) | 1
        struct.pack_into('<4I2i', self.atlas.data, 2048, flipbook.MAGIC, self.base, self.size, 2, 0, -256)

    def test_shared_classifiers_accept_animation_loader_contract(self):
        import surfaces
        import terrain_blend
        with mock.patch.object(hd, 'load_scrm', return_value=({}, self.atlas, {}, {})):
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


class HdSequenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.scrm = self.root / 'TEST.scrm'
        self.table = self.root / 'TEST_hd.bin'
        self.scrm.write_bytes(synthetic_track())
        write_synthetic_hd(self.root, 'TEST')

    def metadata(self):
        return json.loads((self.root / 'TEST_hd_materials.json').read_text(encoding='utf-8'))

    def validate(self, metadata=None):
        with Image.open(self.root / 'TEST_hd.png') as image:
            return hd.validate_animations(self.scrm, self.table, self.metadata() if metadata is None else metadata, image.size)

    def test_cpu_metadata_indexes_the_emitted_sequence_including_repeats(self):
        for animated in (True, False):
            with self.subTest(animated=animated):
                self.scrm.write_bytes(synthetic_track(animated))
                args = ['hd_textures.py', str(self.scrm), '--cpu-upscale', '--no-upscayl',
                        '--jobs', '1', '--detail', '0', '--reflect', '0']
                with mock.patch.object(sys, 'argv', args):
                    self.assertEqual(hd.main(), 0)
                self.assertEqual(self.validate(), int(animated))
                rows = list(struct.iter_unpack('<7I', self.table.read_bytes()[24:]))
                self.assertEqual([r[0] for r in rows], [*(FRAMES if animated else FRAMES[:1]), STATIC])
                materials = self.metadata()['materials']
                self.assertEqual([m['index'] for m in materials], [0, len(rows) - 1])
                for m in materials:
                    self.assertEqual(rows[m['index']], (m['base'], m['size'], *m['rect'], m['info']))

    def test_rejects_mismatched_metadata(self):
        self.assertEqual(self.validate(), 1)
        valid = self.metadata()
        for field, value in (('track', 'OTHER'), ('atlas', 'OTHER_hd.png'), ('atlas_size', [16, 16]),
                             ('scale', 2), ('materials', valid['materials'][:1])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(dict(valid, **{field: value}))
        for index, field, value in ((1, 'index', len(set(FRAMES))), (0, 'info', hd.FLAG_COVERAGE),
                                    (0, 'base', STATIC), (0, 'rect', [0, 0, 32, 32])):
            bad = copy.deepcopy(valid)
            bad['materials'][index][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(bad)

    def test_rejects_broken_frame_sequence_and_rectangles(self):
        valid = self.table.read_bytes()
        for index, field, value in ((0, 6, hd.FLAG_COVERAGE), (0, 6, hd.FLAG_FRAMES | (4 << 16)),
                                    (1, 0, FRAMES[2]), (1, 1, SIZE + 1), (2, 2, 8192), (3, 4, 33),
                                    (3, 6, hd.FLAG_COVERAGE | 1), (4, 2, 16), (5, 6, 0),
                                    (6, 6, hd.FLAG_COVERAGE | hd.FLAG_FRAMES),
                                    (7, 6, hd.FLAG_COVERAGE | 1)):
            bad = bytearray(valid)
            struct.pack_into('<I', bad, 24 + index * 28 + field * 4, value)
            self.table.write_bytes(bad)
            with self.subTest(index=index, field=field), self.assertRaises(ValueError):
                self.validate()
        for data in (valid[:8], valid[:-1], valid + bytes(28)):
            self.table.write_bytes(data)
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                self.validate()

    def test_rejects_different_source_or_png(self):
        with self.assertRaises(ValueError):
            hd.validate_animations(self.scrm, self.table, self.metadata(), (8192, 128))
        changed = bytearray(synthetic_track())
        # A valid table with the same distinct textures, but a different held frame.
        struct.pack_into('<i', changed, changed.index(b'ANM1') + 16 + 7 * 4, FRAMES[1] - FRAMES[0])
        self.scrm.write_bytes(changed)
        with self.assertRaises(ValueError):
            self.validate()
        self.scrm.write_bytes(synthetic_track(animated=False))
        with self.assertRaises(ValueError):
            self.validate()


if __name__ == '__main__':
    unittest.main(verbosity=2)
