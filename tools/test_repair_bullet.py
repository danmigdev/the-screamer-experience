"""Body adapter checks using a fictional centre-seat car and an optional local export."""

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
from cockpit3d import ray_tris
import repair_bullet as repair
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


def fixture(path, revision=0., screen=True):
    """Make an open-ended body, recessed wall, screen and a pair of aft skirts."""
    x, y, z = 1.25, 1.5, 2.9
    a, b, c, d = (-x, .12, z), (x, .12, z), (x, .12, -z), (-x, .12, -z)
    e, f, g, h = (-x, y, z), (x, y, z), (x, y, -z), (-x, y, -z)
    i, j, k, l = (-x, .12, .25), (x, .12, .25), (x, y, .25), (-x, y, .25)
    m, n, o, q = (-.5, y, 1.), (.5, y, 1.), (.5, y, -1.), (-.5, y, -1.)
    glass = quad(m, n, o, q, 4, GLASS | 5)
    wall = quad(a, b, f, e, 12)
    wall['pos'][:, :, 2] -= .2
    body = [quad(a, d, c, b, 0), quad(c, d, h, g, 0), quad(e, f, n, m, 0),
            quad(f, g, o, n, 0), quad(g, h, q, o, 0), quad(h, e, m, q, 0),
            quad(b, j, k, f, 8, 6), quad(j, c, g, k, 8, 6),
            quad(d, i, l, h, 8, 6), quad(i, a, e, l, 8, 6), glass, quad(m, n, o, q, 20, 6), wall]
    if screen:
        body.append(quad(a, b, f, e, 16, 6))
    vertices = np.zeros(3 + sum(pair.size for pair in body), dtype=VERTEX_DTYPE)
    vertices['pos'][:3] = [(-.12, .35, 0.), (.12, .35, 0.), (.12, 0., .35)]
    vertices[3:] = np.concatenate(body).ravel()
    size = len(vertices)
    parts = [[b'other', 0, 3, 1, 0, 0., 0., 0., 0.],
             [Path(repair.MEMBER).stem.lower().encode(), 3, size - 3, 1, 5, 0., 0., 0., revision]]
    for kind in (2, 3):
        for pivot in PIVOTS.values():
            parts.append([b'wheel', 0, 3, kind, 5, *(p / UNITS_PER_METRE for p in pivot), .35])
    atlas = np.full((4, 256, 4), 255, np.uint8)
    atlas[1:3, 17:19, 3] = 0
    atlas[1:3, 21:23, 3] = 0
    header = struct.pack('<4s8I6f', b'SCRM', 5, size, size, len(parts), 256, 4, 0, 0, *([0.] * 6))
    path.write_bytes(header + b''.join(car_body.PART.pack(*p) for p in parts)
                     + vertices.tobytes() + np.arange(size, dtype='<u4').tobytes()
                     + atlas.tobytes() + b'SPNTtestSURFtest')
    return Windows(glass['pos'].copy(), (glass['tex_size'][0, 0],))


class BulletRepairTests(unittest.TestCase):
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
        previous = self.output.read_bytes()
        self.check_repair(PIVOTS, self.windows)
        self.assertEqual(previous, self.output.read_bytes())

    def test_rear_skirts_cover_hubs_and_front_arch_stays_open(self):
        body = self.check_repair(PIVOTS, self.windows)
        sides = body[body['tex_base'][:, 0] == 8]
        for pivot in PIVOTS.values():
            point = np.array(pivot) / UNITS_PER_METRE
            direction = np.array([[np.sign(point[0]), 0., 0.]])
            distance, _ = ray_tris(point[None, :], direction, sides['pos'].astype(float))
            self.assertEqual(bool(distance[0] < 1.), bool(point[2] > 0))

    def test_recess_behind_open_grille(self):
        body = self.check_repair(PIVOTS, self.windows)
        for base, hit in ((16, False), (12, True)):
            panel = body[body['tex_base'][:, 0] == base]
            distance, _ = ray_tris(np.array([[0., .8, 4.]]), np.array([[0., 0., -1.]]),
                                   panel['pos'].astype(float))
            self.assertEqual(bool(distance[0] < 2.), hit)

    def test_only_a_flared_sill_can_extend_the_floor(self):
        a, b, c = (-1., .1, 0.), (1., .1, 0.), (0., .1, 2.)
        d, q = (0., 1.4, 0.), (0., .1, -.2)
        sheet = np.zeros((5, 3), dtype=VERTEX_DTYPE)
        sheet['pos'] = [[a, b, c], [c, b, d], [a, c, d], [b, q, d], [q, a, d]]
        sheet['pattern'] = 5
        sheet['uv'][0, 1] = (200, 80)
        with self.assertRaisesRegex(ValueError, 'seam'):
            repair.join_panels(sheet, .3)
        sheet['pattern'][3:] = 6
        shell = repair.join_panels(sheet, .3)
        car_body.closed(shell)
        corner = np.all(shell['pos'] == np.float32(q), axis=2) & (shell['pattern'] == 5)
        np.testing.assert_array_equal(shell['uv'][corner], [[100, 40], [100, 40]])

    def test_model_with_multiple_paint_entries_is_rejected(self):
        root = self.source.parent
        (root / 'GEN').mkdir()
        (root / 'GEN' / 'CARS.DTR').write_text('invented record', encoding='ascii')
        row = dict(model=int(Path(repair.MEMBER).stem.removeprefix('AUTO')))
        with mock.patch.object(car_body, 'reference', return_value=(PIVOTS, self.windows)), \
                mock.patch.object(repair.s1_drive_data, 'parse_cars', return_value=[row, row]):
            with self.assertRaisesRegex(ValueError, 'single paint'):
                repair.reference(root, 'MAP1')

    def test_reject_missing_screen(self):
        fixture(self.source, screen=False)
        with self.assertRaisesRegex(ValueError, 'grille'):
            repair.repair(self.source, self.output, pivots=PIVOTS, windows=self.windows)
        self.assertFalse(self.output.exists())

    def test_wrong_wheels_off_centre_canopy_or_revision(self):
        with self.assertRaisesRegex(ValueError, 'Wheels'):
            repair.repair(self.source, self.output, pivots=RALLY_PIVOTS, windows=self.windows)
        wrong = Windows(self.windows.patches + (.1, 0., 0.), self.windows.sizes)
        with self.assertRaisesRegex(ValueError, 'centred canopy'):
            repair.repair(self.source, self.output, pivots=PIVOTS, windows=wrong)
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
