"""Yankee adapter regressions with invented geometry and optional real content."""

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
import repair_yankee as repair
from cockpit3d import ray_tris
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS, Windows
from shadow_mesh import MATTE_TAG
from test_repair_shadow import PIVOTS, RALLY_PIVOTS, read_mesh


def quad(a, b, c, d, tile=0, pattern=5):
    pair = np.zeros((2, 3), dtype=VERTEX_DTYPE)
    pair['pos'] = [[a, b, c], [c, d, a]]
    pair['uv'] = [[(0, 252), (252, 252), (252, 0)], [(252, 0), (0, 0), (0, 252)]]
    pair['normal'] = car_body.normals(pair)[:, None]
    pair['pattern'] = pattern
    pair['tex_base'] = tile
    pair['tex_size'] = 3 | (3 << 16)
    pair['color'] = 0xFFFFFFFF
    return pair


def fixture(path, revision=0., trim=True):
    """Extrude a small three-section hull with a glazed centre section."""
    def ring(z):
        return (-1.24, .12, z), (1.24, .12, z), (1.24, 1.15, z), (-1.24, 1.15, z)

    ribs = [ring(z) for z in (-3., -.75, .85, 3.)]
    faces = [quad(*reversed(ribs[0])), quad(*ribs[-1])]
    for i, ((a, b, c, d), (e, f, g, h)) in enumerate(zip(ribs, ribs[1:])):
        faces.extend((quad(e, a, b, f), quad(f, b, c, g, 4, 6), quad(a, e, h, d, 8, 6)))
        if i == 1:
            glass = quad(h, g, c, d, 12, GLASS | 5)
            faces.append(glass)
            if trim:
                faces.append(quad(h, g, c, d, 16, 6))
        else:
            faces.append(quad(h, g, c, d))
    body = np.concatenate(faces).ravel()
    vertices = np.zeros(len(body) + 3, dtype=VERTEX_DTYPE)
    vertices['pos'][:3] = [(-.12, .35, 0.), (.12, .35, 0.), (.12, 0., .35)]
    vertices[3:] = body
    parts = [[b'other', 0, 3, 1, 0, 0., 0., 0., 0.],
             [Path(repair.MEMBER).stem.lower().encode(), 3, len(body), 1, 7, 0., 0., 0., revision]]
    for kind in (2, 3):
        for px, py, pz in PIVOTS.values():
            parts.append([b'wheel', 0, 3, kind, 7, px / 256, py / 256, pz / 256, .35])
    atlas = np.full((4, 256, 4), 255, np.uint8)
    atlas[1:3, 17:19, 3] = 0
    size = len(vertices)
    header = struct.pack('<4s8I6f', b'SCRM', 5, size, size, len(parts), 256, 4, 0, 0, *([0.] * 6))
    path.write_bytes(header + b''.join(car_body.PART.pack(*p) for p in parts)
                     + vertices.tobytes() + np.arange(size, dtype='<u4').tobytes()
                     + atlas.tobytes() + b'SPNTtestSURFtest')
    return Windows(glass['pos'].copy(), (glass['tex_size'][0, 0],))


class YankeeRepairTests(unittest.TestCase):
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
        first, count = parts[target][1:3]
        original = vertices[indices[first:first + count]].reshape(-1, 3)
        self.check_windows(original, np.frombuffer(tail, dtype=np.uint8)[3::4], body)
        for part in parts:
            if part[3:5] == (2, parts[target][4]):
                tyre = vertices['pos'][indices[part[1]:part[1] + part[2]]]
                self.check_tread_cover(body, part[5:8], tyre)
        unused = self.output.with_suffix('.unused')
        self.assertFalse(repair.repair(self.output, unused, pivots=pivots, windows=windows))
        self.assertFalse(unused.exists())
        return body

    def check_tread_cover(self, body, pivot, tyre):
        # A closed wheel well can still poke through the top of a sloping
        # bonnet. Check the paint or glass above the rotating tread envelope.
        exterior = (body['pattern'][:, 0] & MATTE_TAG) != MATTE_TAG
        roof = body['pos'][exterior & (body['normal'][:, 0, 1] > 0)].astype(float)
        ceiling = roof[:, :, 1].max() + 1.
        x = np.linspace(tyre[:, 0].min(), tyre[:, 0].max(), 11)[1:-1] + pivot[0]
        radius = np.linalg.norm(tyre[:, 1:], axis=1).max()
        offsets = np.linspace(-.65, .65, 9) * radius
        points = np.array([(u, ceiling, pivot[2] + z) for u in x for z in offsets])
        distance, _ = ray_tris(points, np.broadcast_to((0., -1., 0.), points.shape), roof)
        top = pivot[1] + np.tile(np.sqrt(radius**2 - offsets**2), len(x))
        self.assertTrue(np.all(ceiling - distance > top))

    def check_windows(self, original, alpha, body):
        # Some reflection faces lie entirely behind painted pillars. Compare
        # every probe to the source mask, including edges of the actual panes.
        decals = original[(original['pattern'][:, 0] & 255) == 6]
        masks = {frozenset(map(tuple, f['pos'])): f for f in decals}
        glass = (body['pattern'][:, 0] & GLASS) != 0
        opaque = body['pos'][~glass].astype(float)
        samples = np.array([(a, b, 1 - a - b) for a in np.arange(.08, 1., .1)
                            for b in np.arange(.08, 1., .1) if 1 - a - b > .025])
        for pane, normal in zip(body['pos'][glass], car_body.normals(body[glass])):
            mask = masks[frozenset(map(tuple, pane))]
            chart = dict(zip(map(tuple, mask['pos']), mask['uv']))
            uv = samples @ np.array([chart[tuple(p)] for p in pane])
            tile = int(mask['tex_size'][0])
            dimensions = (1 + (tile & 65535), 1 + (tile >> 16))
            u, v = np.floor(uv * dimensions / 256).astype(int).T
            expected = alpha[int(mask['tex_base'][0]) + 256 * v + u] < 128
            points = samples @ pane
            directions = np.broadcast_to(normal, points.shape)
            distance, _ = ray_tris(points - .03 * normal, directions, opaque)
            np.testing.assert_array_equal(distance > .06, expected)

    def test_isolation_and_repeatability(self):
        body = self.check_repair(PIVOTS, self.windows)
        self.assertTrue({4, 8, 12, 16} <= set(body['tex_base'].ravel()))
        previous = self.output.read_bytes()
        self.check_repair(PIVOTS, self.windows)
        self.assertEqual(previous, self.output.read_bytes())

    @staticmethod
    def pointed_panel():
        left, right = (-1., .9, -2.), (1., .9, -2.)
        top = quad((-.78, 1., -.4), (.83, 1., -.4), right, left, 17)
        nose = top[:1].copy()
        nose['pos'][0] = [left, right, (0., .7, -2.7)]
        nose['uv'][0] = [(26., 180.), (226., 180.), (126., 250.)]
        for i, point in enumerate((left, right)):
            top['uv'][np.all(top['pos'] == np.asarray(point, dtype=np.float32), axis=2)] = nose['uv'][0, i]
        return np.concatenate((top, nose))

    def test_bonnet_uses_one_scale_behind_the_lamps(self):
        panel = self.pointed_panel()
        rear = panel.copy()
        rear['pos'][:, :, 2] += 4.
        glass = panel.copy()
        glass['pattern'] |= GLASS
        shell = np.concatenate((panel, rear, glass))
        before = shell.copy()
        repair.align_bonnet(shell, -1.2)
        np.testing.assert_array_equal(shell[2:], before[2:])
        np.testing.assert_allclose(shell[:2]['uv'][:, :, 0], 126. + 100. * shell[:2]['pos'][:, :, 0])
        before['uv'][:, :, 0] = shell['uv'][:, :, 0]
        self.assertEqual(shell.tobytes(), before.tobytes())
        repair.align_bonnet(shell, -1.2)
        self.assertEqual(shell.tobytes(), before.tobytes())

    def test_unreliable_bonnet_reference_keeps_original_mapping(self):
        panel = self.pointed_panel()
        other = panel.copy()
        other['tex_base'] += 2
        sloped = panel.copy()
        sloped['pos'][-1, 0, 2] += .2
        offset = panel.copy()
        offset['pos'][-1, 2, 0] += .2
        too_wide = panel.copy()
        too_wide['pos'][0, 1, 0] += 1.
        for shell in (panel[:2], np.concatenate((panel, other)), sloped, offset, too_wide):
            original = shell.tobytes()
            repair.align_bonnet(shell, -1.2)
            self.assertEqual(shell.tobytes(), original)

    def test_side_reprojection_tracks_vertical_motion_only(self):
        side = quad((1., 0., 1.), (1., 0., -1.), (1., 1., -1.), (1., 1., 1.), 4, 6)
        original = side.copy()
        raised = side['pos'][:, :, 1].copy()
        moved = (raised == 0) & (side['pos'][:, :, 2] == 1)
        raised[moved] = .25
        repair.raise_shoulders(side, raised)
        np.testing.assert_array_equal(side['uv'][:, :, 0], original['uv'][:, :, 0])
        np.testing.assert_array_equal(side[~moved], original[~moved])
        np.testing.assert_allclose(side['uv'][:, :, 1][moved], 189.)
        np.testing.assert_array_equal(side['pos'][:, :, 1], raised)

    def test_front_lip_covers_tread_and_keeps_low_crease(self):
        a, b, c, d = (0., .15, -1.9), (1., .15, -1.9), (1., .9, -1.9), (0., .9, -1.9)
        e, f, g, h = (0., .15, -1.7), (1., .15, -1.7), (1., .9, -1.7), (0., .9, -1.7)
        shell = np.concatenate([quad(d, c, b, a), quad(e, f, g, h), quad(e, a, b, f),
                                quad(f, b, c, g, 4, 6), quad(a, e, h, d), quad(h, g, c, d)])
        tyre = np.array([(-.1, .34, 0.), (.17, .34, 0.), (0., -.34, 0.)])
        wheels = [(np.array(p) / 256, tyre) for p in PIVOTS.values()]
        fitted = repair.shoulders(shell, wheels)
        x, y, _ = fitted['pos'][fitted['pattern'] == 6].T
        self.assertTrue(np.all(x[y > .5] > PIVOTS['fl'][0] / 256 + tyre[:, 0].max()))
        np.testing.assert_array_equal(x[y < .5], 1.)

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

    def test_missing_window_mask_is_refused(self):
        fixture(self.source, trim=False)
        with self.assertRaisesRegex(ValueError, 'trim mask'):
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
        self.check_repair(*car_body.reference(os.environ['TSE_S1_EXTRACT'], 'MAP1', repair.MEMBER))


if __name__ == '__main__':
    unittest.main()
