"""Synthetic Shadow glazing regressions; no original game assets required."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS, INNER_SKIN_COLOR, MATTE, WINDOW_SIZE, restore_glazing


def pane():
    p = np.array([[-.4,0,-1.3],[-.4,0,-.6],[.4,0,-.6],[.4,0,-1.3]])
    p[:, 1] = 238/256 + (p[:, 2]+443/256)*92/336
    vertices = np.zeros(4, VERTEX_DTYPE)
    vertices['pos'] = p
    vertices['uv'] = np.column_stack((p[:, 0]*60+110, p[:, 2]*80+150))
    vertices['color'] = 0xFF1C45E3
    vertices['pattern'] = 5
    vertices['tex_base'] = 987654
    vertices['tex_size'] = WINDOW_SIZE
    return faces(vertices, [[0,1,2],[0,2,3]])


def faces(vertices, indices):
    out = vertices[np.array(indices)].copy()
    p = out['pos'].astype(float)
    n = np.cross(p[:, 1]-p[:, 0], p[:, 2]-p[:, 0])
    out['normal'] = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-20))[:, None]
    return out


def backing(front, thickness=.004, split=True, tangential=0.):
    vertices = np.concatenate((front[0], front[1, 2:3]))
    vertices['pos'] -= thickness*vertices['normal']
    vertices['pos'][:, 0] += tangential
    vertices['color'] = INNER_SKIN_COLOR
    vertices['pattern'] = MATTE
    vertices['tex_base'] = vertices['tex_size'] = 0
    indices = [[3,1,0],[3,2,1]] if split else [[2,1,0],[3,2,0]]
    return faces(vertices, indices)


def opaque_triangle(points, color=INNER_SKIN_COLOR, pattern=MATTE):
    v = np.zeros(3, VERTEX_DTYPE)
    v['pos'] = points
    v['pattern'], v['color'] = pattern, color
    return faces(v, [[0,1,2]])


class GlazingTests(unittest.TestCase):
    def test_fresh_legacy_material_uses_shape_and_size_not_atlas_address(self):
        front = pane()
        original = front.copy()
        fixed, report = restore_glazing(front)
        self.assertEqual(report['glass_triangles'], 2)
        self.assertEqual(report['removed_backings'], 0)
        self.assertTrue(np.all(fixed['pattern'] == (5 | GLASS)))
        np.testing.assert_array_equal(front, original)
        fixed['pattern'] &= ~GLASS
        np.testing.assert_array_equal(fixed, original)

    def test_split_backing_removed_but_roof_bonnet_and_frame_retained(self):
        front = pane()
        back = backing(front)
        roof = opaque_triangle([[-.3,1.33,0],[.3,1.33,0],[0,1.33,.5]])
        bonnet = opaque_triangle([[-.3,.8,-2.4],[.3,.8,-2.4],[0,.8,-1.9]])
        frame = opaque_triangle([[.4,1.1,-.8],[.4,1.2,-.8],[.4,1.2,-.7]])
        rest = np.concatenate((roof, bonnet, frame))
        fixed, report = restore_glazing(np.concatenate((front, back, rest)))
        self.assertEqual(report['removed_backings'], 2)
        self.assertEqual(len(fixed), 5)
        np.testing.assert_array_equal(fixed[2:], rest)

    def test_tangential_offset_uses_original_uv_mapping(self):
        front = pane()
        fixed, report = restore_glazing(np.concatenate((front, backing(front, .0037, tangential=.001))))
        self.assertEqual(report['removed_backings'], 2)
        self.assertEqual(len(fixed), 2)

    def test_unrelated_uv_mapping_and_excess_depth_are_not_deleted(self):
        front = pane()
        unrelated = backing(front)
        unrelated['uv'] += 60
        distant = backing(front, .006)
        rest = np.concatenate((unrelated, distant))
        fixed, report = restore_glazing(np.concatenate((front, rest)))
        self.assertEqual(report['removed_backings'], 0)
        np.testing.assert_array_equal(fixed[2:], rest)

    def test_same_tile_on_opaque_roof_does_not_make_it_glass(self):
        front = pane()
        roof = front[:1].copy()
        roof['pos'][0] = [[-.3,1.33,0],[.3,1.33,0],[0,1.33,.5]]
        roof['normal'] = [0,-1,0]
        fixed, report = restore_glazing(np.concatenate((front, roof)))
        self.assertEqual(report['glass_triangles'], 2)
        np.testing.assert_array_equal(fixed[-1], roof[0])

    def test_isolated_reversed_panes_are_oriented_outward(self):
        front = pane()
        reverse = front[:, ::-1].copy()
        reverse['normal'] *= -1
        reverse['pattern'] |= GLASS
        fixed, report = restore_glazing(reverse)
        self.assertEqual(report['reversed_panes'], 2)
        np.testing.assert_allclose(fixed['pos'], front['pos'])
        np.testing.assert_allclose(fixed['normal'], front['normal'])

    def test_reversed_and_offset_glass_copies_collapse_to_single_panes(self):
        front = pane()
        front['pattern'] |= GLASS
        back = backing(front, .003, split=False)
        back['pattern'] = front['pattern']
        back['color'] = front['color']
        back['tex_base'], back['tex_size'] = front['tex_base'], front['tex_size']
        fixed, report = restore_glazing(np.concatenate((back, front, front[:, ::-1])))
        self.assertEqual(report['removed_duplicate_glass'], 4)
        self.assertEqual(len(fixed), 2)
        np.testing.assert_array_equal(fixed, front)

    def test_explicit_flat_glass_without_uv_is_canonicalized(self):
        front = pane()
        front['pattern'] = GLASS
        front['uv'] = 0
        back = front[:, ::-1].copy()
        back['pos'] -= .003*back['normal']
        back['normal'] *= -1
        fixed, report = restore_glazing(np.concatenate((back, front)))
        self.assertEqual(report['removed_duplicate_glass'], 2)
        np.testing.assert_array_equal(fixed, front)

    def test_idempotence(self):
        front = pane()
        first, _ = restore_glazing(np.concatenate((front, backing(front))))
        second, report = restore_glazing(first)
        self.assertEqual(first.tobytes(), second.tobytes())
        self.assertEqual(report['removed_backings'], 0)
        self.assertEqual(report['removed_duplicate_glass'], 0)

    def test_invalid_input_and_ambiguous_tiles_fail(self):
        with self.assertRaises(ValueError):
            restore_glazing(np.zeros((2,3,3)))
        bad = pane()
        bad['pos'][0,0,0] = np.nan
        with self.assertRaises(ValueError):
            restore_glazing(bad)
        bad = pane()
        bad['tex_base'][0,0] += 1
        with self.assertRaises(ValueError):
            restore_glazing(bad)
        bad = pane()
        bad['tex_base'][1] += 1
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            restore_glazing(bad)
        bad = pane()
        bad['pos'][:, :, 1] += 1
        bad['pattern'] |= GLASS
        with self.assertRaisesRegex(ValueError, 'outside'):
            restore_glazing(bad)

    def test_partial_backing_match_fails_without_mutating_input(self):
        front = pane()
        back = backing(front)
        back['uv'][0,0] += [8,0]
        combined = np.concatenate((front, back))
        original = combined.copy()
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            restore_glazing(combined)
        np.testing.assert_array_equal(combined, original)


if __name__ == '__main__':
    unittest.main()
