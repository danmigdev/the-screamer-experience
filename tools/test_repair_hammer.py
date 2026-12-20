"""Asset-free checks for the Hammer adapter and an optional local export check."""

import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import car_body
import repair_hammer as repair
from cockpit3d import ray_tris
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS, Windows
from shadow_mesh import MATTE_TAG
from test_repair_shadow import PIVOTS, RALLY_PIVOTS, read_mesh


def quad(a, b, c, d, tile, pattern=5):
    pair = np.zeros((2, 3), dtype=VERTEX_DTYPE)
    pair['pos'] = [[a, b, c], [c, d, a]]
    pair['uv'] = [[(0, 0), (252, 0), (252, 252)], [(252, 252), (0, 252), (0, 0)]]
    pair['normal'] = car_body.normals(pair)[:, None]
    pair['pattern'] = pattern
    pair['tex_base'] = tile
    pair['tex_size'] = 3 | (3 << 16)
    pair['color'] = 0xFFFFFFFF
    return pair


def fixture(path, revision=0.):
    """A box car with a sunroof, a flat black rear wall and two wing charts."""
    x, y, z = 1.24, 1.4, 3.
    a, b, c, d = (-x, .12, z), (x, .12, z), (x, .12, -z), (-x, .12, -z)
    e, f, g, h = (-x, y, z), (x, y, z), (x, y, -z), (-x, y, -z)
    m, n, o, q = (-.6, y, .9), (.6, y, .9), (.6, y, -.9), (-.6, y, -.9)
    glass = quad(m, n, o, q, 4, GLASS | 5)
    wall = quad(a, b, f, e, 0, 0)
    wall['color'] = 0xFF000000
    board = wall.copy()
    board['pos'][:, :, 2] *= .5
    foil = quad((-.7, 2., 2.), (.7, 2., 2.), (.7, 2., 1.6), (-.7, 2., 1.6), 12)
    post = quad((0., y, 2.), (0., y, 1.6), (0., 2., 1.6), (0., 2., 2.), 20)
    back = np.concatenate((foil, post))[:, ::-1].copy()
    back['tex_base'] += 4
    body = np.concatenate((quad(a, d, c, b, 0), quad(c, d, h, g, 0),
                           quad(e, f, n, m, 0), quad(f, g, o, n, 0),
                           quad(g, h, q, o, 0), quad(h, e, m, q, 0),
                           quad(b, c, g, f, 8, 6), quad(d, a, e, h, 8, 6),
                           glass, quad(m, n, o, q, 28, 6), wall, board, foil, post, back)).ravel()
    vertices = np.zeros(len(body) + 3, dtype=VERTEX_DTYPE)
    vertices['pos'][:3] = [(-.12, .35, 0.), (.12, .35, 0.), (.12, 0., .35)]
    vertices[3:] = body
    parts = [[b'other', 0, 3, 1, 0, 0., 0., 0., 0.],
             [Path(repair.MEMBER).stem.lower().encode(), 3, len(body), 1, 7, 0., 0., 0., revision]]
    for kind in (2, 3):
        for px, py, pz in PIVOTS.values():
            parts.append([b'wheel', 0, 3, kind, 7, px / 256, py / 256, pz / 256, .35])
    atlas = np.full((4, 256, 4), 255, np.uint8)
    atlas[1:3, 29:31, 3] = 0
    size = len(vertices)
    header = struct.pack('<4s8I6f', b'SCRM', 5, size, size, len(parts), 256, 4, 0, 0, *([0.] * 6))
    path.write_bytes(header + b''.join(car_body.PART.pack(*p) for p in parts)
                     + vertices.tobytes() + np.arange(size, dtype='<u4').tobytes()
                     + atlas.tobytes() + b'SPNTtestSURFtest')
    return Windows(glass['pos'].copy(), (glass['tex_size'][0, 0],))


class HammerRepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / 'source.scrm'
        self.output = Path(tmp.name) / 'candidate.scrm'
        self.windows = fixture(self.source)

    def check_repair(self, pivots, windows):
        parts, vertices, indices, tail = read_mesh(self.source)
        target = car_body.identify(parts, repair.MEMBER, pivots)
        self.assertTrue(repair.repair(self.source, self.output, pivots=pivots, windows=windows))
        after, v, idx, data = read_mesh(self.output)
        self.assertEqual(parts[:target] + parts[target + 1:], after[:target] + after[target + 1:])
        self.assertEqual(vertices.tobytes(), v[:len(vertices)].tobytes())
        self.assertEqual(indices.tobytes(), idx[:len(indices)].tobytes())
        self.assertEqual(tail, data)
        _, start, size, *_, revision = after[target]
        self.assertEqual(revision, repair.REVISION)
        self.assertEqual(start, len(indices))
        self.assertEqual(start + size, len(idx))
        np.testing.assert_array_equal(idx[start:], np.arange(len(vertices), len(v)))
        body = v[idx[start:]].reshape(-1, 3)
        car_body.check_glass(body, windows)
        car_body.validate(body)
        self.assertTrue(np.any(body['pattern'] == MATTE_TAG))
        self.assertFalse(np.any((body['pattern'] & 255) == 6))
        unused = self.output.with_suffix('.unused')
        self.assertFalse(repair.repair(self.output, unused, pivots=pivots, windows=windows))
        self.assertFalse(unused.exists())
        return body

    def test_isolation_and_repeatability(self):
        body = self.check_repair(PIVOTS, self.windows)
        self.assertTrue({12, 16, 20, 24, 28} <= set(body['tex_base'].ravel()))
        # The real wall survives, while the isolated board in front of it goes.
        matte = body[(body['pattern'][:, 0] == MATTE_TAG) & (body['color'][:, 0] == repair.LINER_COLOR)]
        self.assertTrue(np.any(np.all(matte['pos'][:, :, 2] == 3., axis=1)))
        self.assertFalse(np.any(np.all(matte['pos'][:, :, 2] == 1.5, axis=1)))
        previous = self.output.read_bytes()
        self.check_repair(PIVOTS, self.windows)
        self.assertEqual(previous, self.output.read_bytes())

    def test_diagonal_follows_curved_pane_and_preserves_mask_uv(self):
        a, b, c, d = (0., 0., 0.), (2., .1, 0.), (2., 0., 2.), (0., .1, 2.)
        masks, glass = quad(a, b, c, d, 8, 6), quad(b, c, d, a, 4, GLASS | 5)
        result = repair.fit_masks(masks, glass)
        self.assertEqual(len(result), 4)
        centre = result[np.all(result['pos'] == np.float32((1., .1, 1.)), axis=2)]
        self.assertEqual(len(centre), 4)
        np.testing.assert_allclose(centre['uv'], np.full((4, 2), 126.))
        self.assertTrue(np.all(result['tex_base'] == 8))

    def test_reused_name_wrong_geometry_or_revision(self):
        with self.assertRaisesRegex(ValueError, 'Wheels'):
            repair.repair(self.source, self.output, pivots=RALLY_PIVOTS, windows=self.windows)
        with self.assertRaisesRegex(ValueError, 'Glazing'):
            repair.repair(self.source, self.output, pivots=PIVOTS,
                          windows=Windows(self.windows.patches * 1.1, self.windows.sizes))
        fixture(self.source, -99.)
        with self.assertRaisesRegex(ValueError, 'revision'):
            repair.repair(self.source, self.output, pivots=PIVOTS, windows=self.windows)
        self.assertFalse(self.output.exists())

    def test_incomplete_foil_is_rejected(self):
        panel = quad((-.7, 2., 2.), (.7, 2., 2.), (.7, 2., 1.6), (-.7, 2., 1.6), 12)
        with self.assertRaisesRegex(ValueError, 'wing'):
            repair.wing(panel)

    def test_opposed_wing_charts_can_use_different_diagonals(self):
        a, b, c, d = (-1., 2., 2.), (1., 2., 2.), (1., 2., 1.), (-1., 2., 1.)
        post = quad((0., 1., 2.), (0., 1., 1.), (0., 2., 1.), (0., 2., 2.), 20)
        surface = np.concatenate((quad(a, b, c, d, 4), quad(b, a, d, c, 8), post, post[:, ::-1]))
        result = repair.wing(surface)
        car_body.closed(result)
        car_body.normals(result)
        self.assertTrue({4, 8, 20} <= set(result['tex_base'].ravel()))
        # A visible front edge remains where the chart used to have no thickness.
        self.assertTrue(np.any((result['pos'][:, :, 1].min(axis=1) < 2.)
                               & (result['pos'][:, :, 1].max(axis=1) > 2.)))

    def test_failed_install_keeps_original_and_previous_candidate(self):
        original = self.source.read_bytes()
        self.output.write_bytes(b'previous')
        with mock.patch.object(Path, 'replace', side_effect=OSError('busy')):
            with self.assertRaisesRegex(OSError, 'busy'):
                repair.repair(self.source, self.output, pivots=PIVOTS, windows=self.windows)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(self.output.read_bytes(), b'previous')
        self.assertEqual(set(self.output.parent.iterdir()), {self.source, self.output})

    @unittest.skipUnless(os.environ.get('TSE_S1_CONTENT') and os.environ.get('TSE_S1_EXTRACT'),
                         'Set TSE_S1_CONTENT and TSE_S1_EXTRACT to matching local inputs')
    def test_local_export(self):
        self.source = Path(os.environ['TSE_S1_CONTENT']) / 'MAP1.scrm'
        body = self.check_repair(*car_body.reference(os.environ['TSE_S1_EXTRACT'], 'MAP1', repair.MEMBER))
        glass = (body['pattern'][:, 0] & GLASS) != 0
        opaque = body['pos'][~glass].astype(float)
        # A pane can be tagged as glass and still have a solid panel immediately
        # behind it. Trace short segments across the pane to check for a real opening.
        samples = np.array([(a, b, 1 - a - b) for a in np.arange(.08, 1., .1)
                            for b in np.arange(.08, 1., .1) if 1 - a - b > .025])
        for pane, normal in zip(body['pos'][glass], car_body.normals(body[glass])):
            points = samples @ pane
            directions = np.broadcast_to(normal, points.shape)
            distance, _ = ray_tris(points - .03 * normal, directions, opaque)
            self.assertTrue(np.any(distance > .06), 'Opaque backing behind glazing')


if __name__ == '__main__':
    unittest.main()
