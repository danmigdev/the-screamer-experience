"""Synthetic regressions for the paired black bonnet breaks; no original game data."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import repair_shadow as repair
from scrm_io import VERTEX_DTYPE
from shadow_bonnet import restore_bonnet_paint
from shadow_bonnet_texture import clean_atlas
from shadow_mesh import MATTE_TAG
from test_repair_shadow import PIVOTS, fixture, read_mesh


def surfaces():
    atlas = np.zeros((35 * 256, 4), dtype=np.uint8)
    texture = np.zeros((35, 65, 4), dtype=np.uint8)
    texture[:] = (231, 16, 16, 255)
    texture[6:8, 54:59] = (12, 8, 4, 255)
    atlas[np.arange(35)[:, None] * 256 + np.arange(65)] = texture
    faces = []
    for side in (-1, 1):
        for x0, x1, z0, z1, lift, paint, reverse in [
            (.9, 1.4, -2.1, -1.7, 0., True, False),
            (1.20, 1.32, -1.98, -1.85, .008, False, False),
            (1.20, 1.32, -1.98, -1.85, .004, False, True),
        ]:
            vertices = np.zeros(4, dtype=VERTEX_DTYPE)
            for i, (x, z) in enumerate(((x0, z0), (x0, z1), (x1, z1), (x1, z0))):
                vertices['pos'][i] = (side * x, .85 + .3 * (z + 1.9) - .1 * (x - 1.08) + lift, z)
                vertices['uv'][i] = ((32 * x + 22) * 256 / 65, 32 * (z + 2.1) * 256 / 35)
            vertices['pattern'] = 5 if paint else MATTE_TAG
            vertices['tex_size'] = 64 | (34 << 16)
            vertices['color'] = 0xFF000000 if paint else repair.LINER_COLOR
            for indices in ((0, 1, 2), (0, 2, 3)):
                face = vertices[list(indices)].copy()
                if (side < 0) != reverse:
                    face = face[::-1].copy()
                p = face['pos']
                n = np.cross(p[1] - p[0], p[2] - p[0])
                face['normal'] = n / np.linalg.norm(n)
                faces.append(face)
    return np.array(faces, dtype=VERTEX_DTYPE), atlas


def hit(faces, atlas, x, z):
    found = []
    for face in faces:
        p = face['pos'].astype(float)
        n = np.cross(p[1] - p[0], p[2] - p[0])
        if n[1] <= 0:
            continue
        matrix = np.column_stack((p[:, 0], p[:, 2], np.ones(3)))
        if abs(np.linalg.det(matrix)) < 1e-12:
            continue
        bary = np.linalg.solve(matrix.T, (x, z, 1.))
        if bary.min() < -1e-5:
            continue
        y = float(bary @ p[:, 1])
        if int(face['pattern'][0]) & 255 == 5:
            uv = bary @ face['uv']
            size = int(face['tex_size'][0])
            w, h = (size & 65535) + 1, (size >> 16) + 1
            tx, ty = np.clip(np.floor(uv * (w / 256, h / 256)).astype(int), (0, 0), (w - 1, h - 1))
            color = atlas[int(face['tex_base'][0]) + ty * 256 + tx, :3]
        else:
            c = int(face['color'][0])
            color = np.array((c & 255, (c >> 8) & 255, (c >> 16) & 255))
        found.append((y, color))
    return max(found, key=lambda value: value[0])


class BonnetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original, cls.atlas = surfaces()
        cls.atlas_before = cls.atlas.copy()
        cls.fixed_atlas, cls.allowed_texels = clean_atlas(cls.atlas, {(0, 64 | (34 << 16))})
        cls.fixed = restore_bonnet_paint(cls.original, cls.fixed_atlas)

    def test_both_texture_stripes_and_exposed_liners_become_paint(self):
        for side in (-1, 1):
            for x, z in ((1.08, -1.90), (1.232, -1.929)):
                old_y, old = hit(self.original, self.atlas, side * x, z)
                new_y, new = hit(self.fixed, self.fixed_atlas, side * x, z)
                self.assertLess(int(old.max()), 60)
                self.assertGreater(int(new[0]), 180)
                self.assertLess(int(new[1]), 60)
                self.assertAlmostEqual(old_y, new_y, places=5)

    def test_paint_blend_does_not_create_a_new_dark_outline(self):
        for side in (-1, 1):
            for x in np.linspace(.98, 1.38, 9):
                for z in np.linspace(-2.02, -1.78, 5):
                    _, color = hit(self.fixed, self.fixed_atlas, side * x, z)
                    self.assertGreater(int(color[0]), 180, (side, x, z, color))

    def test_unrelated_surface_and_atlas_are_unchanged(self):
        np.testing.assert_array_equal(self.atlas, self.atlas_before)
        for side in (-1, 1):
            old = hit(self.original, self.atlas, side * .92, -1.95)
            new = hit(self.fixed, self.fixed_atlas, side * .92, -1.95)
            self.assertAlmostEqual(old[0], new[0], places=5)
            np.testing.assert_array_equal(old[1], new[1])

    def test_inside_of_wheelhouse_stays_dark(self):
        p = self.fixed['pos']
        n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        inside = n[:, 1] < -.8 * np.linalg.norm(n, axis=1)
        self.assertTrue(inside.any())
        self.assertTrue(np.all(self.fixed['color'][inside] == repair.LINER_COLOR))
        self.assertTrue(np.all(self.fixed['pattern'][inside] == MATTE_TAG))

    def test_complete_panel_keeps_spatial_uv_mapping(self):
        painted = self.fixed[(self.fixed['pattern'][:, 0] & 255) == 5]
        for face in painted:
            x, z = np.abs(face['pos'][:, 0]), face['pos'][:, 2]
            expected = np.column_stack(((32 * x + 22) * 256 / 65,
                                        32 * (z + 2.1) * 256 / 35))
            np.testing.assert_allclose(face['uv'], expected, atol=2e-4)
        self.assertGreater(float(np.ptp(painted['uv'][:, :, 0])), 40)
        self.assertGreater(float(np.ptp(painted['uv'][:, :, 1])), 40)

    def test_shared_exterior_vertices_have_consistent_unit_normals(self):
        painted = self.fixed[(self.fixed['pattern'][:, 0] & 255) == 5]
        shared = {}
        for vertex in painted.reshape(-1):
            key = tuple(np.round(vertex['pos'], 5))
            normal = vertex['normal']
            self.assertAlmostEqual(float(np.linalg.norm(normal)), 1., places=5)
            if key in shared:
                np.testing.assert_allclose(normal, shared[key], atol=1e-6)
            shared[key] = normal

    def test_existing_clearance_geometry_is_preserved(self):
        def area(faces):
            p = faces['pos'].astype(float)
            return np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum() * .5
        self.assertAlmostEqual(area(self.original), area(self.fixed), places=4)
        np.testing.assert_allclose(self.original['pos'].min((0, 1)), self.fixed['pos'].min((0, 1)), atol=1e-5)
        np.testing.assert_allclose(self.original['pos'].max((0, 1)), self.fixed['pos'].max((0, 1)), atol=1e-5)
        self.assertTrue(np.isfinite(self.fixed['pos']).all())

    def test_texture_cleanup_rejects_non_shadow_material_alias(self):
        vertices = self.original.reshape(-1)
        indices = np.arange(len(vertices), dtype='<u4')
        parts = [[b'auto00', 0, len(indices), 1, 0, 0., 0., 0., -2.],
                 [b'other', 0, 3, 1, 1, 0., 0., 0., 0.]]
        with self.assertRaisesRegex(ValueError, 'shared with another surface'):
            repair.prepare_bonnet_atlas(parts, 0, vertices, indices, self.atlas)
        np.testing.assert_array_equal(self.atlas, self.atlas_before)

    def test_revision_two_upgrade_does_not_rebuild_wheels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'old.scrm'
            fixture(path)
            data = bytearray(path.read_bytes())
            struct.pack_into('<f', data, 60 + 60, -2.)
            path.write_bytes(data)
            before, _, _, tail = read_mesh(path)
            output = Path(directory) / 'new.scrm'
            self.assertTrue(repair.repair(path, output, pivots=PIVOTS))
            after, _, _, new_tail = read_mesh(output)
            self.assertEqual(before[1:], after[1:])
            self.assertEqual(after[0][8], repair.REVISION)
            self.assertEqual(tail, new_tail)
            self.assertFalse(repair.repair(output, pivots=PIVOTS))


if __name__ == '__main__':
    unittest.main()
