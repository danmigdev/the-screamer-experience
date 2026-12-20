"""Synthetic car paint, lamp states, cockpit colours and HD material validation."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_track
import hd_textures as hd
import s1_paint as paint
from test_animation_integration import FRAMES, SIZE, STATIC, synthetic_track, write_synthetic_hd

ALTERNATE = 96


def cockpit(colour):
    head = struct.pack('<4s6I', b'SCKP', 2, 1, 1, 3, 3, 0)
    part = struct.pack('<32s4I12f', b'synthetic', 0, 1, 0, 3, *([0.] * 12))
    vertices = bytearray(48 * 3)
    struct.pack_into('<I', vertices, 48 + 32, colour)
    return head + bytes(256) + part + vertices + struct.pack('<3I', 0, 1, 2)


def write_synthetic_paint(content, track):
    base = cockpit(0xff2671af)
    (content / (track + '_cockpit.bin')).write_bytes(base)
    data = paint.encode(track, 0, 256, 9, [(STATIC, SIZE, ALTERNATE)], base, cockpit(0xff77c923))
    (content / (track + '_hd_paint.bin')).write_bytes(data)
    return data


class PaintTests(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name)
        self.path = self.root / 'MAP1_hd_paint.bin'
        self.cockpit = self.root / 'MAP1_cockpit.bin'
        self.data = write_synthetic_paint(self.root, 'MAP1')

    def test_frame_groups_preserve_lamp_state(self):
        tables = [[11] * 4 + [27] * 4, [41, 41, 42, 42, 49, 49, 50, 50],
                  [65, 65, 66, 67, 69, 69, 70, 71], [79] * 4, [81] * 8]
        data = bytearray(384)
        offsets = []
        for i, frames in enumerate(tables):
            offsets.append(i * 16)
            row = 96 + i * 40
            struct.pack_into('<4i', data, offsets[-1], export_track.MAT_SOLID, row, 7, 7)
            struct.pack_into('<2i' + 'i' * len(frames), data, row, len(frames), 0, *frames)
        materials = export_track.Materials(data, bytes(768))
        self.assertEqual(paint.frame_pairs(materials, offsets),
                         {(11, SIZE): 27, (41, SIZE): 49, (42, SIZE): 50, (65, SIZE): 69, (66, SIZE): 70})
        struct.pack_into('<i', data, 96 + 4 * 40 + 8, 11)
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            paint.frame_pairs(materials, offsets)

    def test_paired_bodies_share_one_ordered_table(self):
        cars = [dict(model=m, automatic=mode) for m, mode in
                [(2, True), (7, False), (4, True), (7, True), (2, False)]]
        self.assertEqual(paint.paired_models(cars), {2, 7})
        # Two ordinary bodies with a shared destination, one lamp and one unpaired body. Wheels stay out.
        parts = [(0, 3, 1, 2), (3, 3, 1, 7), (6, 3, 4, 7), (9, 3, 1, 4), (12, 3, 2, 2)]
        bases = np.repeat([41, 15, 25, 30, 45], 3)
        owners = paint.material_owners(parts, np.arange(15), bases, np.full(15, SIZE), np.ones(15, bool))
        self.assertNotIn((45, SIZE), owners)
        pairs = {2: {(41, SIZE): 61}, 7: {(15, SIZE): 61, (25, SIZE): 62}}
        self.assertEqual(paint.material_union(owners, pairs),
                         [(15, SIZE, 61), (25, SIZE, 62), (41, SIZE, 61)])
        self.assertEqual(paint.material_union(owners, {2: pairs[2]}), [(41, SIZE, 61)])
        with self.assertRaisesRegex(ValueError, 'No usable'):
            paint.material_union(owners, {7: {(51, SIZE): 16}})
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            paint.material_union(owners, {2: pairs[2], 7: {(41, SIZE): 63}})
        bases[9:12] = 41
        shared = paint.material_owners(parts, np.arange(15), bases, np.full(15, SIZE), np.ones(15, bool))
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            paint.material_union(shared, pairs)

    def test_multiple_cockpits_share_the_atlas_but_only_paired_rows_can_change(self):
        def cabins(colours):
            head = struct.pack('<4s6I', b'SCKP', 2, 4, 3, 9, 9, 0)
            parts = bytearray()
            vertices = bytearray(9 * 48)
            for i, owner in enumerate((0, 3, 1)):
                parts.extend(struct.pack('<32s4I12f', b'panel', owner, 1, i * 3, 3, *([0.] * 12)))
                struct.pack_into('<I', vertices, 3 * i * 48 + 32, colours[i])
            return head + bytes(4 * 256) + parts + vertices + struct.pack('<9I', *range(9))

        original = cabins([41, 52, 63])
        self.cockpit.write_bytes(original)
        keys = [(STATIC, SIZE, ALTERNATE)]
        def encode(changed, owners):
            return paint.encode('MAP1', 0, 256, 9, keys, original, cabins(changed), cockpit_models=owners)

        data = encode([23, 45, 63], {0, 3})
        self.assertEqual(paint.HEADER.unpack_from(data)[1:4:2], (2, 9))
        self.path.write_bytes(data)
        self.assertEqual(paint.read(self.path, 'MAP1I', 256, 9, self.cockpit),
                         [((STATIC, SIZE), (ALTERNATE, SIZE))])
        for mask in (0, 1, 5, 1 << 16):
            bad = bytearray(data)
            struct.pack_into('<I', bad, 16, mask)
            self.path.write_bytes(bad)
            with self.subTest(mask=mask), self.assertRaises(ValueError):
                paint.read(self.path, 'MAP1', 256, 9, self.cockpit)
        for owners in (set(), {0, 2, 3}, {0, 17}, {False, 3}, {True, 3}):
            with self.subTest(owners=owners), self.assertRaises(ValueError):
                encode([23, 45, 63], owners)
        with self.assertRaisesRegex(ValueError, 'outside a paired cockpit'):
            encode([23, 45, 97], {0, 3})

    def test_paired_layout_keys_and_sparse_colour(self):
        self.assertEqual(len(self.data), paint.HEADER.size + 2 * paint.ROW.size)
        self.assertEqual(paint.ROW.unpack_from(self.data, -paint.ROW.size), (1, 0xff2671af, 0xff77c923))
        for track in ('MAP1', 'MAP1I'):
            self.assertEqual(paint.read(self.path, track, 256, 9, self.cockpit),
                             [((STATIC, SIZE), (ALTERNATE, SIZE))])
        for track, width, height in (('MAP2', 256, 9), ('MAP1', 255, 9), ('MAP1', 256, 10)):
            with self.assertRaisesRegex(ValueError, 'header'):
                paint.read(self.path, track, width, height, self.cockpit)

    def test_rejects_malformed_and_mismatched_cockpit_changes(self):
        for pos, value in ((4, 9), (16, 1), (28, 0), (32, 99), (36, 0xffffffff), (48, 9 * 256),
                           (48, STATIC), (52, 3), (56, 1), (60, 0xff2671af)):
            data = bytearray(self.data)
            struct.pack_into('<I', data, pos, value)
            self.path.write_bytes(data)
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                paint.read(self.path, 'MAP1', 256, 9, self.cockpit)
        for data in (self.data[:5], self.data[:-1], self.data + b'x'):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                paint.read(self.path, 'MAP1', 256, 9, self.cockpit)
        base = cockpit(44)
        for pos in (70, 28 + 256 + 96, len(base) - 1):
            changed = bytearray(base)
            changed[pos] ^= 1
            with self.assertRaisesRegex(ValueError, 'geometry'):
                paint.encode('MAP1', 0, 256, 9, [(STATIC, SIZE, ALTERNATE)], base, changed)

    def test_hd_usage_excludes_replaced_faces_and_contact_geometry(self):
        scene = self.root / 'MAP1.scrm'
        raw = synthetic_track()
        scene.write_bytes(raw)
        mats, _, expected, frames = hd.load_scrm(scene, self.path)
        # Keep the original car triangle twice more, once unreferenced
        # and once indexed only by the collision mesh.
        header = struct.Struct('<4s8I6f')
        part = struct.Struct('<32s4I4f')
        fields = list(header.unpack_from(raw))
        vertices, indices, parts = fields[2:5]
        table_end = header.size + parts * part.size
        index_end = table_end + vertices * hd.VERTEX.itemsize + indices * 4
        fields[3] += 6
        fields[4] += 1
        contact = part.pack(b'contact', indices + 3, 3, 6, 0, 0, 0, 0, 0)
        scene.write_bytes(header.pack(*fields) + raw[header.size:table_end] + contact
                          + raw[table_end:index_end] + struct.pack('<6I', 0, 1, 2, 0, 1, 2) + raw[index_end:])
        keys, _, actual, animations = hd.load_scrm(scene, self.path)
        self.assertEqual(keys, mats)
        self.assertEqual(animations, frames)
        self.assertEqual(actual, expected)
        for base in (STATIC, ALTERNATE):
            self.assertEqual(actual[(base, SIZE)]['car'], 1.0)

    def test_hd_includes_the_second_paint_only_when_requested(self):
        scene = self.root / 'MAP1.scrm'
        scene.write_bytes(synthetic_track())
        old, _, _, sequences = hd.load_scrm(scene)
        new, _, usage, animations = hd.load_scrm(scene, self.path)
        self.assertEqual(set(new) - set(old), {(ALTERNATE, SIZE)})
        self.assertEqual(usage[(STATIC, SIZE)], usage[(ALTERNATE, SIZE)])
        self.assertEqual(sequences, animations)
        write_synthetic_hd(self.root, 'MAP1', second_paint=ALTERNATE)
        metadata = json.loads((self.root / 'MAP1_hd_materials.json').read_bytes())
        args = (scene, self.root / 'MAP1_hd.bin', metadata, metadata['atlas_size'])
        jobs = set()
        self.assertEqual(hd.validate_animations(*args, paint=self.path, paint_jobs=jobs), 1)
        self.assertEqual(jobs, {(0, True), (0, False)})
        with self.assertRaisesRegex(ValueError, 'HD'):
            hd.validate_animations(*args)
        # A valid sidecar alone is insufficient. Neither paint can be
        # reported after a failed HD check.
        jobs.clear()
        write_synthetic_hd(self.root, 'MAP1')
        with self.assertRaisesRegex(ValueError, 'HD'):
            hd.validate_animations(*args, paint=self.path, paint_jobs=jobs)
        self.assertEqual(jobs, set())

    def test_refuses_unrelated_or_animated_replacement_keys(self):
        scene = self.root / 'MAP1.scrm'
        scene.write_bytes(synthetic_track())
        for base, alternate in ((122, ALTERNATE), (FRAMES[0], ALTERNATE), (STATIC, FRAMES[1])):
            data = bytearray(self.data)
            paint.ROW.pack_into(data, paint.HEADER.size, base, SIZE, alternate)
            self.path.write_bytes(data)
            with self.subTest(base=base, target=alternate), self.assertRaisesRegex(ValueError, 'scene car'):
                hd.load_scrm(scene, self.path)


if __name__ == '__main__':
    unittest.main()
