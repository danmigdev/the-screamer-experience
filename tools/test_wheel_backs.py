"""Wheel picture coverage and append-only repair on an invented export."""

from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wheel_backs as wb
from scrm_io import VERTEX_DTYPE


def wheel(side):
    wall = np.zeros((1, 3), VERTEX_DTYPE)
    wall['normal'] = (side, 0, 0)
    wall['color'] = 0xff232425
    front = np.zeros((2, 3), VERTEX_DTYPE)
    order = np.array([[0, 1, 2], [0, 2, 3]])
    if side < 0:
        order = order[:, [0, 2, 1]]
    front['pos'][:, :, 0] = side * .17
    front['pos'][:, :, 1:] = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])[order] * .28
    front['normal'] = (side, 0, 0)
    front['uv'] = np.array([[0, 0], [255, 0], [255, 255], [0, 255]])[order]
    front['pattern'] = wb.ATLAS_ALPHA
    front['tex_base'] = 17
    front['tex_size'] = 3 | (3 << 16)
    return front, wall


class CoverageTests(unittest.TestCase):
    def test_reverse_preserves_coverage_spin_and_material(self):
        for side in (-1, 1):
            front, tyre = wheel(side)
            back = wb.reverse_faces(front, tyre, side)
            self.assertEqual(front.tobytes(), wheel(side)[0].tobytes())
            for field in ('pos', 'uv', 'tex_base', 'tex_size'):
                self.assertEqual(back[field][:, [0, 2, 1]].tobytes(), front[field].tobytes())
            self.assertTrue(np.all(back['pattern'] == (wb.ATLAS_ALPHA | wb.BAKED_SHADE)))
            self.assertTrue(np.all(back['color'] == tyre['color'][0, 0]))
            self.assertTrue(np.all(back['normal'] == -front['normal']))

    def test_wrong_side_invalid_texture_and_missing_sidewall_are_rejected(self):
        front, tyre = wheel(1)
        with self.assertRaises(ValueError):
            wb.reverse_faces(front, tyre, -1)
        for field, value in (('pattern', 5), ('uv', np.nan), ('tex_size', 99)):
            other = front.copy()
            other[field][0, 1] = value
            with self.assertRaises(ValueError):
                wb.reverse_faces(other, tyre, 1)
        tyre['pattern'] = wb.ATLAS_ALPHA
        with self.assertRaises(ValueError):
            wb.reverse_faces(front, tyre, 1)


def fixture(members=(wb.MEMBERS[0],)):
    parts, groups, pivots = [], [], {}

    def add(name, kind, pos, radius, triangles):
        start = sum(t.size for t in groups)
        groups.append(triangles)
        parts.append(wb.PART.pack(name, start, triangles.size, kind, owner, *pos, radius))

    spare = np.zeros((1, 3), VERTEX_DTYPE)
    for owner, member in enumerate(members, 7):
        add(Path(member).stem.lower().encode(), 1, (0, 0, 0), -10. if owner % 2 else -9., spare)
        add(b'contacts', 6, (0, 0, 0), -9., spare)
        for x in (-1, 1):
            for z in (-1, 1):
                pivot = (x * 184, 72, z * 391)
                pivots[(x, z)] = pivot
                front, tyre = wheel(x)
                for kind, group in ((2, tyre), (3, front)):
                    add(b'wheel', kind, np.array(pivot) / 256, .28, group)
    vertices = np.concatenate(groups).ravel()
    header = struct.pack('<4s8I6f', b'SCRM', 5, len(vertices), len(vertices), len(parts),
                         256, 8, 0, 0, *([0.] * 6))
    blob = header + b''.join(parts) + vertices.tobytes() + np.arange(len(vertices), dtype='<u4').tobytes()
    return blob + bytes(8 * 1024) + b'trailer', pivots


class StageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.src, self.out, self.again = (Path(folder.name) / n for n in ('before', 'after', 'again'))
        self.original, self.pivots = fixture()
        self.src.write_bytes(self.original)

    def test_only_hub_ranges_change_and_repeat_never_writes(self):
        import car_contacts as cc
        self.assertTrue(wb.repair(self.src, self.out, wb.MEMBERS[0], pivots=self.pivots))
        a = cc.Scene(self.original)
        b = cc.Scene(self.out.read_bytes())
        self.assertEqual(self.original, self.src.read_bytes())
        for p, q in zip(a.parts, b.parts, strict=True):
            if p[3] != 3:
                self.assertEqual(p, q)
                continue
            self.assertEqual(q[3:], p[3:])
            self.assertEqual(q[2], 2 * p[2])
            self.assertGreaterEqual(q[1], a.ni)
        cc.unchanged(a, b, a.vertices, b.vertices, a.indices - a.vertices)
        cc.unchanged(a, b, a.indices, b.indices, a.ni * 4)
        self.assertEqual(a.data[a.atlas:], b.data[b.atlas:])
        self.assertFalse(wb.repair(self.out, self.again, wb.MEMBERS[0], pivots=self.pivots))
        self.assertFalse(self.again.exists())
        stale = bytearray(b.data)
        stale[b.indices - VERTEX_DTYPE.itemsize] ^= 1
        self.out.write_bytes(stale)
        with self.assertRaisesRegex(ValueError, 'Unrecognised'):
            wb.repair(self.out, self.again, wb.MEMBERS[0], pivots=self.pivots)
        self.assertFalse(self.again.exists())

    def test_each_car_is_isolated_and_combined_pass_preserves_excluded_models(self):
        import car_body
        import car_contacts as cc
        excluded = ('AUTO00.3DX', 'AUTO01.3DX')
        members = excluded + wb.MEMBERS
        raw, pivots = fixture(members)
        self.src.write_bytes(raw)
        original = cc.Scene(raw)
        for owner, member in enumerate(members, 7):
            with self.subTest(member=member):
                if member in excluded:
                    with self.assertRaisesRegex(ValueError, 'Unsupported wheel model'):
                        wb.repair(self.src, self.out, member, pivots=pivots)
                    continue
                self.assertTrue(wb.repair(self.src, self.out, member, pivots=pivots))
                staged = cc.Scene(self.out.read_bytes())
                for a, b in zip(original.parts, staged.parts, strict=True):
                    self.assertEqual(a != b, a[3:5] == (3, owner))
                self.assertFalse(wb.repair(self.out, self.again, member, pivots=pivots))
        with mock.patch.object(car_body, 'reference', return_value=(pivots, None)):
            self.assertTrue(wb.repair_all(self.out, self.again, '.', 'MAP9'))
            self.assertFalse(wb.repair_all(self.again, self.out, '.', 'MAP9'))
        combined = cc.Scene(self.again.read_bytes())
        for a, b in zip(original.parts, combined.parts, strict=True):
            self.assertEqual(a != b, a[3] == 3 and members[a[4] - 7] in wb.MEMBERS)

    def test_rejects_reused_names_other_models_and_unsafe_output(self):
        with self.assertRaises(ValueError):
            wb.repair(self.src, self.out, 'AUTO11.3DX', pivots=self.pivots)
        with self.assertRaises(ValueError):
            wb.repair(self.src, self.src, wb.MEMBERS[0], pivots=self.pivots)
        changed = {k: (x, y + 1, z) for k, (x, y, z) in self.pivots.items()}
        with self.assertRaises(ValueError):
            wb.repair(self.src, self.out, wb.MEMBERS[0], pivots=changed)
        with mock.patch.object(Path, 'replace', side_effect=OSError('busy')):
            with self.assertRaises(OSError):
                wb.repair(self.src, self.out, wb.MEMBERS[0], pivots=self.pivots)
        self.assertEqual(self.src.read_bytes(), self.original)
        self.assertFalse(self.out.exists())


if __name__ == '__main__':
    unittest.main()
