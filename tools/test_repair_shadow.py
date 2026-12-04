"""Asset-free regression tests for the Shadow's closed body and rolling parts.

Run with the project's numpy-enabled Python: python -I tools/test_repair_shadow.py
"""

from collections import Counter
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

# Only the repository's tools are imported, even under isolated Python (-I).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import repair_shadow as repair
import hole_finder
import shadow_mesh
from check_shadow_views import holes
from scrm_io import VERTEX_DTYPE


def fixture(path, version=5, shadow=True):
    """A cut-out fender, four original hub centres and one hollow tyre."""
    vertices = np.zeros(12, dtype=VERTEX_DTYPE)
    vertices['pos'][:6] = [(1.4, .3, -2), (1.4, 1, -2), (1.4, 1, -1),
                           (1.4, .3, -2), (1.4, 1, -1), (1.4, .3, -1)]
    vertices['pattern'][:6] = 6
    vertices['pos'][6:9] = [(.4, 0, 0), (.4, .3, 0), (.4, 0, .3)]
    vertices['pattern'][6:9] = 6
    vertices['pos'][9:] = [(-.2, .3, 0), (.4, .3, 0), (.4, 0, .3)]
    vertices['normal'] = (1, 0, 0)
    vertices['color'] = 0xFFFFFFFF
    indices = np.arange(12, dtype='<u4')
    parts = [[b'auto00', 0, 6, 1, 0, 0., 0., 0., 0.]]
    for x, y, z in [(-226, 94, -445), (-226, 109, 490), (226, 94, -445), (226, 109, 490)]:
        parts.append([b'hub', 6, 3, 3, 0, x / 256, y / 256, z / 256, .4])
    parts.append([b'tyre', 9, 3, 2, 0, -226 / 256, 94 / 256, -445 / 256, .4])
    if not shadow:
        parts[1][5] += .5
    header = struct.pack('<4s8I6f', b'SCRM', version, len(vertices), len(indices), len(parts),
                         1, 1, 0, 0, 0., 0., 0., 0., 0., 0.)
    tail = b'\x01\x02\x03\xffSURFtestVEG1testBLNDtest'
    path.write_bytes(header + b''.join(repair.PART.pack(*p) for p in parts)
                     + vertices.tobytes() + indices.tobytes() + tail)
    return parts, vertices, indices, tail


def read_mesh(path):
    data = path.read_bytes()
    _, _, nv, ni, count, *_ = repair.HEADER.unpack_from(data)
    parts = [repair.PART.unpack_from(data, 60 + i * repair.PART.size) for i in range(count)]
    offset = 60 + count * repair.PART.size
    vertices = np.frombuffer(data, dtype=VERTEX_DTYPE, count=nv, offset=offset)
    offset += nv * VERTEX_DTYPE.itemsize
    indices = np.frombuffer(data, dtype='<u4', count=ni, offset=offset)
    return parts, vertices, indices, data[offset + ni * 4:]


class ShadowRepairTests(unittest.TestCase):
    def test_fresh_glazing_drops_collapsed_faces_before_strict_classification(self):
        from test_shadow_glazing import pane
        from shadow_glazing import GLASS, restore_glazing
        front = pane()
        front['pattern'] |= GLASS
        collapsed = front[:1].copy()
        collapsed['pos'][:, 2] = collapsed['pos'][:, 1]
        vertices = np.concatenate((front, collapsed)).ravel()
        original = vertices.copy()
        indices = np.arange(len(vertices), dtype='<u4')
        parts = [[b'auto00', 0, len(indices), 1, 0, 0., 0., 0., 0.]]
        class GlazingChecked(Exception):
            pass
        def check(triangles):
            self.assertEqual(len(triangles), 2)
            _, report = restore_glazing(triangles)
            self.assertEqual(report['glass_triangles'], 2)
            raise GlazingChecked()
        with mock.patch('shadow_glazing.restore_glazing', side_effect=check), self.assertRaises(GlazingChecked):
            repair.close_shadow(parts, 0, vertices, indices)
        np.testing.assert_array_equal(vertices, original)

    def test_missing_reconstructed_normals_use_face_winding_without_geometry_edits(self):
        vertices = np.zeros((1, 3), VERTEX_DTYPE)
        vertices['pos'][0] = [(0, 0, 0), (1, 0, 0), (0, 0, 1)]
        vertices['normal'][0, 0] = (0, -2, 0)
        original = vertices.copy()
        fixed = repair.normalise_reconstructed_normals(vertices)
        np.testing.assert_array_equal(fixed['pos'], original['pos'])
        np.testing.assert_array_equal(fixed['pattern'], original['pattern'])
        np.testing.assert_allclose(fixed['normal'], np.broadcast_to([0, -1, 0], (1, 3, 3)))
        np.testing.assert_array_equal(vertices, original)

    def test_missing_normal_on_degenerate_face_is_not_fabricated(self):
        vertices = np.zeros((1, 3), VERTEX_DTYPE)
        with self.assertRaisesRegex(ValueError, 'degenerate'):
            repair.normalise_reconstructed_normals(vertices)

    def test_fresh_glazing_still_rejects_nonwindow_nondegenerate_faces(self):
        from test_shadow_glazing import pane
        from shadow_glazing import GLASS
        front = pane()
        front['pattern'] |= GLASS
        front['pos'][:, :, 1] += .2
        vertices = front.ravel()
        indices = np.arange(len(vertices), dtype='<u4')
        parts = [[b'auto00', 0, len(indices), 1, 0, 0., 0., 0., 0.]]
        with self.assertRaisesRegex(ValueError, 'outside verified Shadow window patches'):
            repair.close_shadow(parts, 0, vertices, indices)

    def test_diagonal_background_is_not_a_body_hole(self):
        mask = np.eye(3, dtype=bool)
        self.assertEqual(hole_finder.label(mask)[1], 3)
        self.assertEqual(hole_finder.label(mask, connectivity=8)[1], 1)
        self.assertEqual(hole_finder.label(np.ones((3, 3), dtype=bool), connectivity=8)[1], 1)
        with self.assertRaises(ValueError):
            hole_finder.label(mask, connectivity=6)

    def test_component_warning_hidden_by_another_part_is_not_a_visible_hole(self):
        front = np.zeros((5, 5), dtype=bool)
        back = np.zeros_like(front)
        back[3, 3] = True
        visible = np.zeros_like(front)
        visible[1, 1] = True
        self.assertEqual(holes(front, back)[:2], (1, 0))
        self.assertEqual(holes(front, back, visible)[:2], (0, 0))
        back[1, 1] = True
        self.assertEqual(holes(front, back, visible)[:2], (1, 0))

    def test_weld_closes_seam_without_losing_uv_split(self):
        vertices = np.array([(0, 0, 0), (.005, 0, 0), (0, 0, 0), (.1, 0, 0)], dtype=np.float32)
        welded = repair.weld_positions(vertices)
        np.testing.assert_array_equal(welded[0], welded[1])
        np.testing.assert_array_equal(welded[0], welded[2])
        np.testing.assert_array_equal(welded[3], vertices[3])
        np.testing.assert_array_equal(vertices[0], (0, 0, 0))
        self.assertEqual(welded.shape, vertices.shape)

    def test_tyre_is_closed_nondegenerate_and_outward(self):
        tyre = repair.closed_tyre(-.2, .4, .37)
        triangles = tyre['pos'].reshape(-1, 3, 3)
        edge_counts = Counter()
        edge_directions = Counter()
        for triangle in triangles:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                start, end = tuple(triangle[a]), tuple(triangle[b])
                key = tuple(sorted((start, end)))
                edge_counts[key] += 1
                edge_directions[key] += 1 if start < end else -1
        self.assertTrue(all(n == 2 for n in edge_counts.values()), 'tyre has open or nonmanifold edges')
        self.assertTrue(all(n == 0 for n in edge_directions.values()), 'inconsistent tyre winding')
        normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        self.assertTrue(np.all(np.linalg.norm(normal, axis=1) > 1e-8))
        outward = triangles.mean(axis=1) - (.1, 0, 0)
        self.assertTrue(np.all(np.einsum('ij,ij->i', normal, outward) > 0), 'inward tyre faces')
        self.assertTrue(np.all(tyre['pattern'] == 0))
        self.assertTrue(np.all(tyre['color'] >> 24 == 255))

    def test_repair_preserves_payload_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            for version in (4, 5):
                with self.subTest(version=version):
                    source = Path(directory) / f'original{version}.scrm'
                    target = Path(directory) / f'repaired{version}.scrm'
                    old_parts, old_vertices, old_indices, tail = fixture(source, version)
                    original = source.read_bytes()
                    self.assertTrue(repair.repair(source, target))
                    self.assertEqual(source.read_bytes(), original)
                    parts, vertices, indices, actual_tail = read_mesh(target)
                    self.assertEqual(actual_tail, tail)
                    np.testing.assert_array_equal(vertices[:len(old_vertices)], old_vertices)
                    np.testing.assert_array_equal(indices[:len(old_indices)], old_indices)
                    self.assertEqual(parts[0][8], repair.REVISION)
                    self.assertGreater(parts[0][2], old_parts[0][2])
                    for part in parts:
                        selected = indices[part[1]:part[1] + part[2]]
                        self.assertEqual(len(selected), part[2])
                        self.assertEqual(part[2] % 3, 0)
                        self.assertLess(int(selected.max()), len(vertices))
                    patched = target.read_bytes()
                    self.assertFalse(repair.repair(target))
                    self.assertEqual(target.read_bytes(), patched)

    def test_current_geometry_still_repairs_a_later_hd_pack(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'current.scrm'
            fixture(path)
            data = bytearray(path.read_bytes())
            struct.pack_into('<f', data, 60 + 60, repair.REVISION)
            path.write_bytes(data)
            keys = {(0, 64 | (34 << 16))}
            def prepared(parts, target, vertices, indices, atlas):
                return atlas, keys, np.empty(0, dtype=np.int64)
            with mock.patch.object(repair, 'prepare_bonnet_atlas', side_effect=prepared), mock.patch(
                    'shadow_bonnet_texture.repair_hd_sidecars', return_value={'status': 'repaired'}) as hd:
                self.assertTrue(repair.repair(path))
                hd.assert_called_once_with(path, path, keys, allow_inplace=True)
            self.assertEqual(path.read_bytes(), data)

    def test_bundle_failure_restores_all_previous_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            staged = [(root / 'new_mesh', root / 'mesh'), (root / 'new_hd', root / 'hd')]
            for i, (source, target) in enumerate(staged):
                source.write_bytes(f'new {i}'.encode())
                target.write_bytes(f'old {i}'.encode())
            replace = Path.replace
            def fail_second(source, target):
                if source == staged[1][0]:
                    raise OSError('simulated installation failure')
                return replace(source, target)
            with mock.patch.object(Path, 'replace', fail_second), self.assertRaises(OSError):
                repair.install_files(staged)
            for i, (source, target) in enumerate(staged):
                self.assertEqual(target.read_bytes(), f'old {i}'.encode())
                self.assertFalse(source.exists())
            self.assertFalse(list(root.glob('*.rollback.*')))

    def test_failed_rollback_retains_recovery_copies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            staged = [(root / 'new_mesh', root / 'mesh'), (root / 'new_hd', root / 'hd')]
            for i, (source, target) in enumerate(staged):
                source.write_bytes(f'new {i}'.encode())
                target.write_bytes(f'old {i}'.encode())
            replace = Path.replace
            def fail_second_and_rollback(source, target):
                if source == staged[1][0] or '.rollback.' in source.name:
                    raise OSError('simulated locked target')
                return replace(source, target)
            with mock.patch.object(Path, 'replace', fail_second_and_rollback), self.assertRaisesRegex(
                    RuntimeError, 'recovery copies retained'):
                repair.install_files(staged)
            self.assertEqual({p.read_bytes() for p in root.glob('*.rollback.*')}, {b'old 0', b'old 1'})

    def test_content_cache_rebases_buffers_without_reusing_another_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, second = root / 'first.scrm', root / 'second.scrm'
            parts, vertices, indices, tail = fixture(first)
            header = bytearray(first.read_bytes()[:60])
            struct.pack_into('<2I', header, 8, len(vertices) + 1, len(indices) + 3)
            for part in parts:
                part[1] += 3
            padded_vertices = np.concatenate((np.zeros(1, VERTEX_DTYPE), vertices))
            padded_indices = np.r_[np.zeros(3, dtype='<u4'), indices + 1].astype('<u4')
            second.write_bytes(bytes(header) + b''.join(repair.PART.pack(*p) for p in parts)
                               + padded_vertices.tobytes() + padded_indices.tobytes() + tail + b'other payload')
            cache = {}
            repair.repair(first, root / 'first_out.scrm', cache=cache)
            repair.repair(second, root / 'cached.scrm', cache=cache)
            self.assertEqual(len(cache), 1)
            repair.repair(second, root / 'uncached.scrm')
            self.assertEqual((root / 'cached.scrm').read_bytes(), (root / 'uncached.scrm').read_bytes())
            changed = bytearray(second.read_bytes())
            atlas_start = 60 + len(parts) * repair.PART.size + len(padded_vertices) * 48 + len(padded_indices) * 4
            changed[atlas_start] ^= 1
            third = root / 'third.scrm'
            third.write_bytes(changed)
            repair.repair(third, root / 'third_out.scrm', cache=cache)
            self.assertEqual(len(cache), 2)

    def test_tyre_has_a_real_rim_aperture_and_closed_rubber(self):
        tyre = repair.closed_tyre(-.2, .4, .37, rim_hole=.78)
        radial = np.linalg.norm(tyre['pos'][:, 1:], axis=1)
        self.assertAlmostEqual(float(radial.min()), .37 * .78, places=6)
        self.assertAlmostEqual(float(radial.max()), .37, places=6)
        edges = Counter()
        for triangle in tyre['pos'].reshape(-1, 3, 3):
            for a, b in ((0, 1), (1, 2), (2, 0)):
                edges[tuple(sorted((tuple(triangle[a]), tuple(triangle[b]))))] += 1
        self.assertTrue(all(n == 2 for n in edges.values()))

    def test_window_mask_becomes_geometry_without_filling_the_glass(self):
        atlas = np.zeros((256 * 4, 4), dtype=np.uint8)
        mask = np.ones((4, 4), dtype=np.uint8) * 255
        mask[1:3, 1:3] = 0
        atlas[(np.arange(4)[:, None] * 256 + np.arange(4)), 3] = mask
        vertices = np.zeros(4, dtype=VERTEX_DTYPE)
        vertices['pos'] = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        vertices['uv'] = [(0, 0), (256, 0), (256, 256), (0, 256)]
        vertices['pattern'] = 6
        vertices['tex_size'] = 3 | (3 << 16)
        faces = []
        for ids in ((0, 1, 2), (0, 2, 3)):
            faces.extend(shadow_mesh.alpha_to_geometry(vertices[list(ids)], atlas))
        faces = shadow_mesh.clean_triangles(faces)
        p = faces['pos']
        area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum() * .5
        self.assertAlmostEqual(float(area), .75, places=6)
        self.assertTrue(np.all((faces['pattern'] & 255) == 5))

    def test_rim_geometry_and_artwork_share_the_rotation_axis(self):
        source = np.zeros(4, dtype=VERTEX_DTYPE)
        source['pos'] = [(.4, -.37, -.38), (.4, -.37, .35), (.4, .37, .35), (.4, .37, -.38)]
        source['pattern'] = 6
        source['tex_size'] = 31 | (31 << 16)
        texture = np.zeros((32, 32, 4), dtype=np.uint8)
        y, x = np.indices((32, 32))
        texture[:, :, 3] = ((x + .5 - 14.2)**2 + (y + .5 - 17.4)**2 <= 12**2) * 255
        atlas = np.zeros((32 * 256, 4), dtype=np.uint8)
        atlas[np.arange(32)[:, None] * 256 + np.arange(32)] = texture
        hub = shadow_mesh.round_hub(source, (.88, .37, -1.7), .37, atlas)
        for axis in (1, 2):
            self.assertAlmostEqual(float(hub['pos'][:, axis].min()), -.96 * .37, places=6)
            self.assertAlmostEqual(float(hub['pos'][:, axis].max()), .96 * .37, places=6)
        centre = np.linalg.norm(hub['pos'][:, 1:], axis=1) < 1e-8
        fitted, _ = shadow_mesh.texture_circle(texture)
        np.testing.assert_allclose(hub['uv'][centre], np.tile(np.array(fitted) * 8, (centre.sum(), 1)), atol=1e-5)
        self.assertFalse(np.any((hub['pattern'] & 255) == 6))

    def test_wheelhouse_contains_the_motion_envelope(self):
        radius, half_width = .3671875, .225
        opening, planes = shadow_mesh.wheel_clearance_profile(radius, half_width, True, radius, .17)
        angle = np.linspace(0, 2 * np.pi, 513)
        points = np.column_stack((np.full(len(angle), half_width), radius * np.cos(angle), radius * np.sin(angle)))
        for steering in (-.55, -.31, 0., .31, .55):
            c, s = np.cos(steering), np.sin(steering)
            transformed = points @ np.array(((c, 0, s), (0, 1, 0), (-s, 0, c))).T
            for travel in (-.12, .08):
                moved = transformed + (0, travel, 0)
                valid = moved[:, 1] + radius >= .17
                self.assertLess(float(np.linalg.norm(moved[valid, 1:], axis=1).max()), opening - .003)
                for normal, distance in planes:
                    self.assertLess(float((moved[valid] @ normal).max()), distance)

    def test_opaque_wheel_art_does_not_fit_a_circle_to_square_corners(self):
        texture = np.ones((51, 51, 4), dtype=np.uint8) * 255
        centre, radius = shadow_mesh.texture_circle(texture)
        self.assertEqual(centre, (25.5, 25.5))
        self.assertEqual(radius, 25.)

    def test_solidified_panel_has_no_open_edges(self):
        pane = shadow_mesh.solid_faces([[(0, 0, 0), (1, 0, 0), (0, 1, 0)]], 0xFFFFFFFF)
        slab = shadow_mesh.solidify(pane, .004, 0xFF202020)
        edges = Counter()
        for triangle in slab['pos']:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                edges[tuple(sorted((tuple(triangle[a]), tuple(triangle[b]))))] += 1
        self.assertTrue(all(n == 2 for n in edges.values()))

    def test_auto00_name_does_not_modify_another_game(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rally.scrm'
            fixture(path, shadow=False)
            original = path.read_bytes()
            self.assertFalse(repair.repair(path))
            self.assertEqual(path.read_bytes(), original)

    def test_glass_stays_glass_on_both_sides_of_the_pane(self):
        pane = shadow_mesh.solid_faces([[(0, 0, 0), (1, 0, 0), (0, 1, 0)]], 0xFFFFFFFF)
        pane['pattern'] = 0x8005
        shell = shadow_mesh.glass_shell(pane)
        glass = (shell['pattern'][:, 0] & 0x8000) != 0
        self.assertEqual(int(glass.sum()), 2)
        self.assertAlmostEqual(float(np.ptp(shell['pos'][:, :, 2])), .003, places=6)
        self.assertTrue(np.all(shell['color'][glass] == 0xFFFFFFFF))
        self.assertTrue(np.all(shell['pattern'][glass] == 0x8005))


if __name__ == '__main__':
    unittest.main()
