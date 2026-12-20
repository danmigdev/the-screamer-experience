"""Body adapter regressions on an invented box car with a glazed roof and a wing."""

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
import repair_tiger as repair
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS, Windows
from shadow_mesh import MATTE_TAG
from test_repair_shadow import PIVOTS, RALLY_PIVOTS, read_mesh


def fixture(path, revision=0.):
    """Make an export with unrelated parts on both sides of the target part."""
    def quad(a, b, c, d, base, pattern=5):
        triangles = np.zeros((2, 3), dtype=VERTEX_DTYPE)
        triangles['pos'] = [[a, b, c], [c, d, a]]
        triangles['uv'] = [[(0, 0), (255, 0), (255, 255)], [(255, 255), (0, 255), (0, 0)]]
        triangles['color'] = 0xFFFFFFFF
        triangles['pattern'] = pattern
        triangles['tex_base'] = base
        triangles['tex_size'] = 3 | (3 << 16)
        triangles['normal'] = car_body.normals(triangles)[:, None]
        return triangles

    x, y, z = 1.24, 1.4, 3.
    a, b, c, d = (-x, .12, z), (x, .12, z), (x, .12, -z), (-x, .12, -z)
    e, f, g, h = (-x, y, z), (x, y, z), (x, y, -z), (-x, y, -z)
    pane = quad(e, f, g, h, 0, GLASS | 5)
    windows = Windows(pane['pos'].copy(), (pane['tex_size'][0, 0],))
    foil = quad((-.7, 2., 2.), (.7, 2., 2.), (.7, 2., 1.6), (-.7, 2., 1.6), 12)
    post = quad((0., y, 2.), (0., y, 1.6), (0., 2., 1.6), (0., 2., 2.), 12)
    wing = np.concatenate((foil, post))
    back = wing[:, ::-1].copy()
    back['tex_base'] = 16
    body = np.concatenate((quad(a, d, c, b, 0), quad(a, b, f, e, 0),
                           quad(b, c, g, f, 8, 6), quad(c, d, h, g, 0), quad(d, a, e, h, 8, 6),
                           pane, quad(e, f, g, h, 4, 6), wing, back)).ravel()
    tyre = np.zeros(3, dtype=VERTEX_DTYPE)
    tyre['pos'] = [(-.12, .35, 0.), (.12, .35, 0.), (.12, 0., .35)]
    vertices = np.concatenate((tyre, body))
    name = Path(repair.MEMBER).stem.lower().encode()
    parts = [[b'other', 0, 3, 1, 0, 0., 0., 0., 0.],
             [name, 3, len(body), 1, 8, 0., 0., 0., revision]]
    for kind in (2, 3):
        for px, py, pz in PIVOTS.values():
            parts.append([b'wheel', 0, 3, kind, 8, px / 256, py / 256, pz / 256, .35])
    atlas = np.full((4, 256, 4), 255, np.uint8)
    atlas[1:3, 5:7, 3] = 0
    size = len(vertices)
    header = struct.pack('<4s8I6f', b'SCRM', 5, size, size, len(parts), 256, 4, 0, 0, *([0.] * 6))
    path.write_bytes(header + b''.join(car_body.PART.pack(*p) for p in parts)
                     + vertices.tobytes() + np.arange(size, dtype='<u4').tobytes()
                     + atlas.tobytes() + b'SPNTtestSURFtest')
    return windows


class TigerRepairTests(unittest.TestCase):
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
        before = vertices[indices[parts[target][1]:sum(parts[target][1:3])]]

        def tiles(mesh):
            return set(zip(mesh['tex_base'].ravel(), mesh['tex_size'].ravel())) - {(0, 0)}

        self.assertEqual(tiles(body), tiles(before))
        self.assertTrue(np.any(body['pattern'] == MATTE_TAG))
        self.assertFalse(np.any((body['pattern'] & 255) == 6))
        unused = self.output.with_suffix('.unused')
        self.assertFalse(repair.repair(self.output, unused, pivots=pivots, windows=windows))
        self.assertFalse(unused.exists())

    def test_closed_repair_isolated_and_repeatable(self):
        self.check_repair(PIVOTS, self.windows)
        previous = self.output.read_bytes()
        self.check_repair(PIVOTS, self.windows)
        self.assertEqual(previous, self.output.read_bytes())

    def test_wrong_wheels_and_glazing_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'Wheels'):
            repair.repair(self.source, self.output, pivots=RALLY_PIVOTS, windows=self.windows)
        with self.assertRaisesRegex(ValueError, 'Glazing'):
            repair.repair(self.source, self.output, pivots=PIVOTS,
                          windows=Windows(self.windows.patches * 1.1, self.windows.sizes))
        self.assertFalse(self.output.exists())

    def test_unrelated_or_ambiguous_car(self):
        parts, *_ = read_mesh(self.source)
        for group in (parts[:1] + parts[2:], parts + [parts[1]], parts[:-1]):
            with self.assertRaises(ValueError):
                car_body.identify(group, repair.MEMBER, PIVOTS)

    def test_unknown_revision_and_damaged_current_body(self):
        for revision in (-99., repair.REVISION):
            fixture(self.source, revision)
            with self.assertRaises(ValueError):
                repair.repair(self.source, self.output, pivots=PIVOTS, windows=self.windows)
        self.assertFalse(self.output.exists())

    def test_subdivision_interpolates_uv_on_the_unsplit_panel(self):
        # A tetrahedron with a split edge opposite a continuous paint chart.
        a, b, d, e = (0., 0., 0.), (4., 0., 0.), (0., 2., 0.), (0., 0., 2.)
        m = (1., 0., 0.)
        model = np.zeros((5, 3), dtype=VERTEX_DTYPE)
        model['pos'] = [[a, b, d], [b, m, e], [m, a, e], [d, b, e], [a, d, e]]
        model['tex_base'][0] = 9
        model['uv'][0] = [[8., 4.], [88., 44.], [0., 90.]]
        repaired = car_body.stitch(model)
        self.assertEqual(len(repaired), 6)
        copies = repaired[(repaired['pos'] == m).all(axis=2) & (repaired['tex_base'] == 9)]
        np.testing.assert_array_equal(copies['uv'], [[28., 14.], [28., 14.]])
        model['pos'][1, 1] = model['pos'][2, 0] = (1., 1., 0.)
        with self.assertRaisesRegex(ValueError, 'seam tolerance'):
            car_body.stitch(model)

    def test_corrupt_textures_indices_and_source_as_output(self):
        with self.assertRaisesRegex(ValueError, 'separate candidate'):
            repair.repair(self.source, self.source, pivots=PIVOTS, windows=self.windows)
        parts, vertices, indices, _ = read_mesh(self.source)
        vertex_start = 60 + len(parts) * car_body.PART.size
        index_start = vertex_start + vertices.nbytes
        original = self.source.read_bytes()
        start = parts[1][1]
        damaged = bytearray(original)
        struct.pack_into('<I', damaged, index_start + start * 4, len(vertices))
        self.source.write_bytes(damaged)
        with self.assertRaisesRegex(ValueError, 'vertex index'):
            repair.repair(self.source, self.output, pivots=PIVOTS, windows=self.windows)
        damaged = bytearray(original)
        v = np.frombuffer(damaged, dtype=VERTEX_DTYPE, count=len(vertices), offset=vertex_start)
        v['tex_base'][indices[start:start + 3]] = 0xFFFFFFFF
        self.source.write_bytes(damaged)
        with self.assertRaisesRegex(ValueError, 'outside atlas'):
            repair.repair(self.source, self.output, pivots=PIVOTS, windows=self.windows)
        self.assertFalse(self.output.exists())

    def test_failed_install_keeps_previous_candidate_and_original(self):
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
        self.check_repair(*car_body.reference(os.environ['TSE_S1_EXTRACT'], 'MAP1', repair.MEMBER))


if __name__ == '__main__':
    unittest.main()
