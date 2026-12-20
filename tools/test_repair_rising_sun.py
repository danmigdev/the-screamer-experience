"""Verify the body stage with invented panels and an optional matching local export."""

import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import car_body
from cockpit3d import ray_tris
import repair_rising_sun as repair
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS, UNITS_PER_METRE, Windows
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


def spoiler():
    """A folded foil with open returns and two double-sided posts."""
    a, b, c, d = (-.8, 2., 2.4), (.8, 2., 2.4), (.8, 2., 1.7), (-.8, 2., 1.7)
    e, f = (0., 1.9, 2.4), (0., 1.9, 1.7)
    upper = quad(a, b, c, d, 12)
    lower = np.concatenate((quad(a, d, f, e, 0, 0), quad(e, f, c, b, 0, 0)))
    lower['color'] = 0xFF202040
    posts = []
    for x in (-.8, .8):
        face = quad((x, 1.5, 2.4), (x, 1.5, 1.7), (x, 2., 1.7), (x, 2., 2.4), 16)
        # Reverse winding and switch diagonals, retaining the UV at every corner.
        posts.extend((face, face.ravel()[[1, 0, 4, 4, 2, 1]].reshape(2, 3)))
    return upper, lower, np.concatenate(posts)


def fixture(path, revision=0.):
    """Box shell with a skylight, masked sides and a separate internal board."""
    x, y, z = 1.25, 1.5, 2.9
    a, b, c, d = (-x, .12, z), (x, .12, z), (x, .12, -z), (-x, .12, -z)
    e, f, g, h = (-x, y, z), (x, y, z), (x, y, -z), (-x, y, -z)
    m, n, o, q = (-.5, y, 1.), (.5, y, 1.), (.5, y, -1.), (-.5, y, -1.)
    glass = quad(m, n, o, q, 4, GLASS | 5)
    board = quad(a, b, f, e, 0, 0)
    board['color'] = 0xFF000000
    board['pos'][:, :, 2] *= .5
    body = np.concatenate((quad(a, d, c, b, 0), quad(a, b, f, e, 0), quad(c, d, h, g, 0),
                           quad(e, f, n, m, 0), quad(f, g, o, n, 0), quad(g, h, q, o, 0),
                           quad(h, e, m, q, 0), quad(b, c, g, f, 8, 6), quad(d, a, e, h, 8, 6),
                           glass, quad(m, n, o, q, 20, 6), board, *spoiler())).ravel()
    vertices = np.zeros(len(body) + 3, dtype=VERTEX_DTYPE)
    vertices['pos'][:3] = [(-.12, .35, 0.), (.12, .35, 0.), (.12, 0., .35)]
    vertices[3:] = body
    parts = [[b'other', 0, 3, 1, 0, 0., 0., 0., 0.],
             [Path(repair.MEMBER).stem.lower().encode(), 3, len(body), 1, 5, 0., 0., 0., revision]]
    for kind in (2, 3):
        for pivot in PIVOTS.values():
            parts.append([b'wheel', 0, 3, kind, 5, *(p / UNITS_PER_METRE for p in pivot), .35])
    atlas = np.full((4, 256, 4), 255, np.uint8)
    atlas[1:3, 21:23, 3] = 0
    size = len(vertices)
    header = struct.pack('<4s8I6f', b'SCRM', 5, size, size, len(parts), 256, 4, 0, 0, *([0.] * 6))
    path.write_bytes(header + b''.join(car_body.PART.pack(*p) for p in parts)
                     + vertices.tobytes() + np.arange(size, dtype='<u4').tobytes()
                     + atlas.tobytes() + b'SPNTtestSURFtest')
    return Windows(glass['pos'].copy(), (glass['tex_size'][0, 0],))


class RisingSunRepairTests(unittest.TestCase):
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
        self.assertTrue({4, 8, 12, 16, 20} <= set(body['tex_base'].ravel()))
        self.assertFalse(np.any(np.all(body['pos'][:, :, 2] == np.float32(1.45), axis=1)))
        previous = self.output.read_bytes()
        self.check_repair(PIVOTS, self.windows)
        self.assertEqual(previous, self.output.read_bytes())

    def test_t_junction_on_glass_edge(self):
        def face(indices, pattern):
            return SimpleNamespace(indices=indices, material=pattern, colour=0, normal=(0, 0, -1))

        model = SimpleNamespace(position=(0, 0, 0), uvs=[],
                                vertices=[(0, 0, 0), (128, 0, 0), (128, 64, 0), (0, 64, 0),
                                          (64, 0, 0), (64, -64, 0)],
                                faces=[face([0, 1, 2, 3], 5 | GLASS), face([1, 4, 5], 5)])
        materials = SimpleNamespace(lookup=lambda pattern, colour: (pattern, colour, 0, 3))
        panes = repair.exported_windows(SimpleNamespace(lods=[[model]]), materials, (3,))
        self.assertEqual(len(panes.patches), 3)
        joint = np.asarray(model.vertices[4]) / UNITS_PER_METRE
        self.assertEqual(np.count_nonzero(np.all(panes.patches == joint, axis=2)), 2)

    def test_foil_returns_and_painted_uprights(self):
        upper, lower, posts = spoiler()
        result = repair.wing(upper, lower, posts)
        car_body.closed(result)
        car_body.normals(result)
        paint = result[result['tex_base'][:, 0] == 16]
        self.assertEqual(len(paint), len(posts))
        self.assertEqual(len(np.unique(paint['pos'][:, :, 0])), 4)
        self.assertTrue(np.any(result['pos'][:, :, 1] > 2.))
        self.assertTrue(np.any(np.all(result['pos'][:, :, 1] < 2., axis=1)))

    def test_incomplete_or_different_post_charts_are_rejected(self):
        upper, lower, posts = spoiler()
        with self.assertRaisesRegex(ValueError, 'uprights'):
            repair.wing(upper, lower, posts[:-1])
        posts['uv'][0, 0] += 1
        with self.assertRaisesRegex(ValueError, 'uprights'):
            repair.wing(upper, lower, posts)

    def test_reject_incomplete_fold(self):
        upper, lower, posts = spoiler()
        with self.assertRaisesRegex(ValueError, 'wing'):
            repair.wing(upper, lower[:-1], posts)

    def test_wrong_wheels_glass_or_revision(self):
        with self.assertRaisesRegex(ValueError, 'Wheels'):
            repair.repair(self.source, self.output, pivots=RALLY_PIVOTS, windows=self.windows)
        with self.assertRaisesRegex(ValueError, 'Glazing'):
            repair.repair(self.source, self.output, pivots=PIVOTS,
                          windows=Windows(self.windows.patches * 1.1, self.windows.sizes))
        fixture(self.source, -99.)
        with self.assertRaisesRegex(ValueError, 'revision'):
            repair.repair(self.source, self.output, pivots=PIVOTS, windows=self.windows)
        self.assertFalse(self.output.exists())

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
        body = self.check_repair(*repair.reference(os.environ['TSE_S1_EXTRACT'], 'MAP1'))
        glass = (body['pattern'][:, 0] & GLASS) != 0
        opaque = body['pos'][~glass].astype(float)
        samples = np.array([(a, b, 1 - a - b) for a in np.arange(.08, 1., .1)
                            for b in np.arange(.08, 1., .1) if 1 - a - b > .025])
        for pane, normal in zip(body['pos'][glass], car_body.normals(body[glass])):
            points = samples @ pane
            directions = np.broadcast_to(normal, points.shape)
            distance, _ = ray_tris(points - .03 * normal, directions, opaque)
            self.assertTrue(np.any(distance > .06), 'Opaque backing behind glazing')


if __name__ == '__main__':
    unittest.main()
