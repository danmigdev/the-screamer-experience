"""Synthetic regressions for the paired black bonnet breaks; no original game data. The car, its front tyres, its bonnet
panels and their mapping are invented; the tile's frame and the repaired region are the texture repair's own
(tools/shadow_bonnet_texture.py), read from that module."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import repair_shadow as repair
import shadow_bonnet_texture as texture
from scrm_io import VERTEX_DTYPE
from shadow_bonnet import bonnet_reference, restore_bonnet_paint
from shadow_mesh import MATTE_TAG
from test_repair_shadow import NO_WINDOWS, PIVOTS, fixture, read_mesh

SIZE = texture.BONNET_SIZE
W, H = (SIZE & 65535) + 1, (SIZE >> 16) + 1
MASK = texture.repair_mask(W, H)
ROWS, COLUMNS = np.nonzero(MASK)
# An invented car (metres, +x = left, -z = forward): the front tyres' tread centre (|x|, z), the bonnet panel over it
# and a pair of exposed dark liners on the panel (|x| from, to, z from, to), and the panel's height.
TREAD = (.80, -2.35)
PANEL = (.55, 1.05, -2.60, -2.10)
LINER = (.95, 1.02, -2.25, -2.15)


def height(x, z):
    return .80 + .25 * (z + 2.35) - .08 * (x - .80)


# The panel's spatial mapping in texels (both sides mirrored): its |x| spans the columns from a little before the
# repaired region to the tile's edge, its z the rows from the top to a little below the region.
U_LOW, U_HIGH = max(0., COLUMNS.min() - 4.), W - .5
V_LOW, V_HIGH = .5, min(H - .5, ROWS.max() + 4.)
U_A = (U_HIGH - U_LOW) / (PANEL[1] - PANEL[0])
U_B = U_LOW - U_A * PANEL[0]
V_A = (V_HIGH - V_LOW) / (PANEL[3] - PANEL[2])
V_B = V_LOW - V_A * PANEL[2]


def texels(x, z):
    return U_A * x + U_B, V_A * z + V_B


# A dark stripe in the middle of the repaired region, and the point of the panel that shows it.
CENTRE_ROW, CENTRE_COLUMN = int(round(ROWS.mean())), int(round(COLUMNS.mean()))
_yy, _xx = np.mgrid[:H, :W]
DARK = MASK & (np.abs(_yy - CENTRE_ROW) <= 1) & (np.abs(_xx - CENTRE_COLUMN) <= 2)
STRIPE = ((CENTRE_COLUMN + .5 - U_B) / U_A, (CENTRE_ROW + .5 - V_B) / V_A)
LINER_MIDDLE = ((LINER[0] + LINER[1]) / 2, (LINER[2] + LINER[3]) / 2)


def treads():
    return {side: (side * TREAD[0], TREAD[1]) for side in (-1, 1)}


def surfaces():
    atlas = np.zeros((H * 256, 4), dtype=np.uint8)
    tile = np.zeros((H, W, 4), dtype=np.uint8)
    tile[:] = (231, 16, 16, 255)
    tile[DARK] = (12, 8, 4, 255)
    atlas[np.arange(H)[:, None] * 256 + np.arange(W)] = tile
    faces = []
    for side in (-1, 1):
        for x0, x1, z0, z1, lift, paint, reverse in [
            (*PANEL, 0., True, False),
            (*LINER, .008, False, False),
            (*LINER, .004, False, True),
        ]:
            vertices = np.zeros(4, dtype=VERTEX_DTYPE)
            for i, (x, z) in enumerate(((x0, z0), (x0, z1), (x1, z1), (x1, z0))):
                vertices['pos'][i] = (side * x, height(x, z) + lift, z)
                u, v = texels(x, z)
                vertices['uv'][i] = (u * 256 / W, v * 256 / H)
            vertices['pattern'] = 5 if paint else MATTE_TAG
            vertices['tex_size'] = SIZE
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


def with_front_tyres(faces):
    """The car's parts and buffers: the body (FACES, revision 2) and two front tyre parts whose treads are at TREAD."""
    tyres = np.zeros(6, dtype=VERTEX_DTYPE)
    tyres['pos'][:, 0] = [-.2, .2, 0., -.2, .2, 0.]
    vertices = np.concatenate((faces.reshape(-1), tyres))
    indices = np.arange(len(vertices), dtype='<u4')
    body = len(faces) * 3
    parts = [[b'auto00', 0, body, 1, 0, 0., 0., 0., -2.]]
    for k, side in enumerate((-1, 1)):
        parts.append([b'auto00_f', body + 3 * k, 3, 2, 0, side * TREAD[0], .35, TREAD[1], .35])
    return parts, vertices, indices


class BonnetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original, cls.atlas = surfaces()
        cls.atlas_before = cls.atlas.copy()
        cls.fixed_atlas, cls.allowed_texels = texture.clean_atlas(cls.atlas, {(0, SIZE)})
        cls.fixed = restore_bonnet_paint(cls.original, cls.fixed_atlas, treads())

    def test_fixture_shows_the_stripe_and_the_liners(self):
        self.assertTrue(DARK.any())
        for side in (-1, 1):
            for x, z in (STRIPE, LINER_MIDDLE):
                self.assertTrue(PANEL[0] < x < PANEL[1] and PANEL[2] < z < PANEL[3])
                self.assertLess(int(hit(self.original, self.atlas, side * x, z)[1].max()), 60)

    def test_both_texture_stripes_and_exposed_liners_become_paint(self):
        for side in (-1, 1):
            for x, z in (STRIPE, LINER_MIDDLE):
                old_y, old = hit(self.original, self.atlas, side * x, z)
                new_y, new = hit(self.fixed, self.fixed_atlas, side * x, z)
                self.assertLess(int(old.max()), 60)
                self.assertGreater(int(new[0]), 180)
                self.assertLess(int(new[1]), 60)
                self.assertAlmostEqual(old_y, new_y, places=5)

    def test_paint_blend_does_not_create_a_new_dark_outline(self):
        for side in (-1, 1):
            for x in np.linspace(PANEL[0] + .05, PANEL[1] - .03, 9):
                for z in np.linspace(PANEL[2] + .05, PANEL[3] - .05, 5):
                    _, color = hit(self.fixed, self.fixed_atlas, side * x, z)
                    self.assertGreater(int(color[0]), 180, (side, x, z, color))

    def test_unrelated_surface_and_atlas_are_unchanged(self):
        np.testing.assert_array_equal(self.atlas, self.atlas_before)
        for side in (-1, 1):
            old = hit(self.original, self.atlas, side * (PANEL[0] + .02), PANEL[2] + .02)
            new = hit(self.fixed, self.fixed_atlas, side * (PANEL[0] + .02), PANEL[2] + .02)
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
            u, v = texels(np.abs(face['pos'][:, 0]), face['pos'][:, 2])
            np.testing.assert_allclose(face['uv'], np.column_stack((u * 256 / W, v * 256 / H)), atol=2e-4)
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

    def test_panel_is_found_over_the_front_tyre(self):
        for side in (-1, 1):
            reference = bonnet_reference(self.original, side, (side * TREAD[0], TREAD[1]))
            self.assertIsNotNone(reference)
            self.assertEqual(int(reference[0]['pattern']) & 255, 5)
            self.assertEqual(int(reference[0]['tex_size']), SIZE)
            # The fitted plane is the panel's height.
            a, b, c = reference[1][:, 0]
            self.assertAlmostEqual(a * side * TREAD[0] + b * TREAD[1] + c, height(*TREAD), places=5)
            # No tyre, or a tyre with no panel over it: no panel.
            self.assertIsNone(bonnet_reference(self.original, side, None))
            self.assertIsNone(bonnet_reference(self.original, side, (side * (PANEL[1] + .5), TREAD[1])))
        # Without the tyres the panels are not found, and a short body is left as it is.
        np.testing.assert_array_equal(restore_bonnet_paint(self.original, self.atlas, {}), self.original)

    def test_highest_textured_face_over_the_tyre_is_the_panel(self):
        # Another upward textured face (another material) higher up over the tyre wins: the rule has no height window.
        roof = self.original[:1].copy()
        x, z = TREAD
        roof['pos'][0] = [(x - .1, 1.6, z - .1), (x - .1, 1.6, z + .1), (x + .1, 1.6, z + .1)]
        roof['uv'][0] = [(0, 0), (0, 200), (200, 200)]
        roof['tex_base'] = 4096
        reference = bonnet_reference(np.concatenate((self.original, roof)), 1, TREAD)
        self.assertEqual(int(reference[0]['tex_base']), 4096)
        self.assertEqual(int(bonnet_reference(self.original, 1, TREAD)[0]['tex_base']), 0)

    def test_texture_cleanup_rejects_non_shadow_material_alias(self):
        parts, vertices, indices = with_front_tyres(self.original)
        parts.append([b'other', 0, 3, 1, 1, 0., 0., 0., 0.])
        with self.assertRaisesRegex(ValueError, 'shared with another surface'):
            repair.prepare_bonnet_atlas(parts, 0, vertices, indices, self.atlas)
        np.testing.assert_array_equal(self.atlas, self.atlas_before)
        # The car's own front tyres find its panels: the same atlas is cleaned without the alias.
        cleaned, keys, _ = repair.prepare_bonnet_atlas(parts[:-1], 0, vertices, indices, self.atlas)
        self.assertEqual(keys, {(0, SIZE)})
        np.testing.assert_array_equal(cleaned, self.fixed_atlas)

    def test_revision_two_upgrade_does_not_rebuild_wheels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'old.scrm'
            fixture(path)
            data = bytearray(path.read_bytes())
            struct.pack_into('<f', data, 60 + 60, -2.)
            path.write_bytes(data)
            before, _, _, tail = read_mesh(path)
            output = Path(directory) / 'new.scrm'
            self.assertTrue(repair.repair(path, output, pivots=PIVOTS, windows=NO_WINDOWS))
            after, _, _, new_tail = read_mesh(output)
            self.assertEqual(before[1:], after[1:])
            self.assertEqual(after[0][8], repair.REVISION)
            self.assertEqual(tail, new_tail)
            self.assertFalse(repair.repair(output, pivots=PIVOTS, windows=NO_WINDOWS))


if __name__ == '__main__':
    unittest.main()
