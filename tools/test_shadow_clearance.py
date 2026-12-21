"""Invented surfaces for the Shadow wheel clearance measurements."""

from pathlib import Path
import math
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_shadow_clearance as clearance
import scrm_io
import shadow_mesh as mesh


class FrontArchTests(unittest.TestCase):
    def test_round_lip_retains_swept_volume_and_panel_mapping(self):
        radius, half = .4, .21
        # A vertical wing with a T-junction on the diagonal between
        # two materials. The glass occupies the same space on purpose.
        points = np.array([[.18, -.25, -.95], [.18, .8, -.95], [.18, .8, .95],
                           [.18, -.25, .95], [.18, .275, 0.]])
        for side in (-1, 1):
            pivot = np.array((side * 1.08, .42, -1.5))
            wall = np.zeros((4, 3), dtype=scrm_io.VERTEX_DTYPE)
            wall['pos'] = points[[[0, 1, 2], [0, 4, 3], [4, 2, 3], [0, 1, 2]]] * (side, 1, 1) + pivot
            wall['uv'] = wall['pos'][:, :, 1:]
            wall['pattern'][:3] = 5
            wall['tex_base'][1:3] = 7
            wall['pattern'][3] = 0x8005
            size, swept = mesh.wheel_clearance_profile(radius, half, True, pivot[1], .2,
                                                        axle=(pivot[0], pivot[2]))
            pressed, profile = mesh.form_front_arch(wall, pivot, swept, radius, half)
            for (normal, bound), (old, lower) in zip(profile, swept, strict=True):
                np.testing.assert_array_equal(normal, old)
                self.assertGreaterEqual(bound, lower)
                if normal[0] == 0:
                    self.assertEqual(bound, lower)
            glass = pressed['pattern'][:, 0] == 0x8005
            np.testing.assert_array_equal(pressed[glass], wall[3:])
            skin = pressed[~glass]
            np.testing.assert_allclose(skin['pos'][:, :, 1:], skin['uv'], atol=3e-6)
            p = skin['pos'].astype(float)
            area = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])[:, 0]
            self.assertTrue(np.all(area > 0))
            self.assertAlmostEqual(area.sum() / 2, 1.05 * 1.9, places=5)

            # The forward return blends into the lip without a single
            # hard corner between the two panels.
            q = (p.reshape(-1, 3) - pivot) * (side, 1, 1)
            lower = q[abs(q[:, 1] + .25) < 3e-6]
            lower = lower[lower[:, 2].argsort()]
            z = np.linspace(-.86, -.45, 83)
            x = np.interp(z, lower[:, 2], lower[:, 0])
            turn = np.arctan(np.diff(x) / np.diff(z))
            self.assertGreater(turn[0], math.radians(15))
            self.assertAlmostEqual(turn[-1], 0., places=4)
            self.assertLess(np.abs(np.diff(turn)).max(), math.radians(10))

            # Compare the long edge with both short edges after pressing.
            joins = []
            for base in (0, 7):
                q = p[skin['tex_base'][:, 0] == base].reshape(-1, 3) - pivot
                y, z = q[:, 1], q[:, 2]
                seam = q[abs((y - .275) * 1.9 - z * 1.05) < 3e-6]
                seam = seam[seam[:, 2].argsort()]
                joins.append(np.interp(np.linspace(-.95, .95, 31), seam[:, 2], seam[:, 0]))
            np.testing.assert_allclose(*joins, atol=4e-6)

            cut, _ = mesh.wheel_opening(skin, pivot, size, .6, 0, profile)
            pos = (cut['pos'].reshape(-1, 3) - pivot) * (side, 1, 1)
            signed = np.maximum.reduce([pos @ n - d for n, d in profile])
            edge = pos[(abs(signed) < 3e-6) & (pos[:, 1] > 0)]
            self.assertGreater(len(edge), 20)
            self.assertLess(edge[:, 2].min(), -radius)
            self.assertGreater(edge[:, 2].max(), radius)
            gap = np.linalg.norm(edge[:, 1:], axis=1) - radius
            self.assertGreater(gap.min(), 0.)
            self.assertLess(gap.max(), .25 * radius)
            self.assertLess(np.ptp(gap), .1 * radius)

    def test_liner_clears_full_droop_below_floor(self):
        radius, half = .4, .18
        _, profile = mesh.wheel_clearance_profile(radius, half, True, .42, .2, axle=(1., -1.4))
        low_point = np.array((half, -radius - .12, 0.))
        self.assertTrue(all(low_point @ normal < d for normal, d in profile))


class ShadowInputTests(unittest.TestCase):
    """Two revisions of the same invented car, stored in the actual SCRM format."""

    def scene(self, mirrored):
        repair = clearance.repair_shadow
        s = scrm_io.Scrm()
        origin = (0, 0, 0)
        proxy = repair.CONTACT_KIND
        # A visible shell and a window. Only the fitted revision moves the
        # body past the independent contact triangle and adds two housings.
        revision = repair.MIRROR_REVISION if mirrored else repair.REVISION
        body = [0, clearance.PATTERN_GLASS]
        if mirrored:
            pod = clearance.EXTERIOR_MIRROR
            body += [pod, pod | clearance.PATTERN_MIRROR] * 2
        s.parts = [['auto00', 3 if mirrored else 0, len(body)*3, 1, 0, origin, revision],
                   ['proxy', 0 if mirrored else len(body)*3, 3, proxy, 0, origin, repair.REVISION]]
        tags = [0] + body if mirrored else body + [0]
        self.pivots = {}
        for x in (-1, 1):
            for z in (-2, 2):
                pivot = (x, .5, z)
                self.pivots[x, z] = tuple(round(v * 256) for v in pivot)
                for kind in (2, 3):
                    s.parts.append(['wheel', len(tags)*3, 3, kind, 0, pivot, .5])
                    tags.append(0)
        s.vertices = np.zeros(len(tags)*3, scrm_io.VERTEX_DTYPE)
        s.vertices['pattern'] = np.repeat(tags, 3)
        points = s.vertices['pos'].reshape(-1, 3, 3)
        points[:] = [[1, 0, 0], [1, 1, 0], [1, 0, 1]]
        points[s.parts[1][1]//3, :, 0] = 0  # nearer proxy must never enter the measured body
        if mirrored:
            points[5:7, :, 0] = -1
        s.indices = np.arange(len(s.vertices), dtype=np.uint32)
        return s

    def load(self, scene):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(clearance.repair_shadow, 'source_pivots', return_value=self.pivots):
            path = Path(folder)/'scene.scrm'
            scrm_io.save_scrm(scene, path)
            return clearance.load_shadow(path, Path(folder), 'course')

    def test_exact_revisions_and_visible_surfaces(self):
        for mirrored in (False, True):
            s = self.scene(mirrored)
            body, wheels = self.load(s)
            start, count = s.parts[0][1:3]
            np.testing.assert_array_equal(body.tri, s.vertices['pos'][start:start+count].reshape(-1, 3, 3))
            self.assertEqual(len(wheels), 4)
            self.assertTrue(all(set(pair) == {2, 3} for pair in wheels.values()))

    def test_other_owners_do_not_supply_missing_parts(self):
        s = self.scene(False)
        s.parts.append(['other', 0, 3, 1, 1, (0, 0, 0), clearance.repair_shadow.MIRROR_REVISION])
        self.load(s)
        s.parts[1][4] = 1
        with self.assertRaisesRegex(ValueError, 'Missing Shadow contact shell'):
            self.load(s)

    def test_stale_or_mislabeled_body(self):
        repair = clearance.repair_shadow
        for mirrored, wrong in ((False, repair.LEGACY_REVISION), (False, repair.MIRROR_REVISION),
                                (True, repair.REVISION), (True, repair.MIRROR_REVISION - 1)):
            s = self.scene(mirrored)
            s.parts[0][-1] = wrong
            with self.assertRaises(ValueError):
                self.load(s)

    def test_invalid_glass_and_accessory_tags(self):
        pod = clearance.EXTERIOR_MIRROR
        for face, pattern in ((2, 0), (3, pod | clearance.PATTERN_GLASS), (4, clearance.PATTERN_MIRROR),
                              (5, 0), (6, pod)):
            s = self.scene(True)
            s.vertices['pattern'][face*3:face*3+3] = pattern
            with self.assertRaises(ValueError):
                self.load(s)
        s = self.scene(True)
        s.vertices['pattern'][3] = clearance.PATTERN_GLASS
        with self.assertRaisesRegex(ValueError, 'Mixed'):
            self.load(s)

    def test_missing_wrong_or_overlapping_proxy(self):
        for field, value in ((1, 3), (2, 2), (3, 0), (4, 1), (5, (1, 0, 0)),
                             (6, clearance.repair_shadow.MIRROR_REVISION)):
            s = self.scene(True)
            s.parts[1][field] = value
            with self.assertRaises(ValueError):
                self.load(s)
        s = self.scene(True)
        s.vertices['pattern'][:3] = clearance.PATTERN_GLASS
        with self.assertRaisesRegex(ValueError, 'contact shell'):
            self.load(s)

    def test_bad_vertex_and_wrong_wheel(self):
        s = self.scene(True)
        s.indices[-1] = len(s.vertices)
        with self.assertRaisesRegex(ValueError, 'vertex index'):
            self.load(s)
        s = self.scene(True)
        s.parts[-1][5] = (1, 2, 3)
        with self.assertRaisesRegex(ValueError, 'matching extraction'):
            self.load(s)
        s = self.scene(True)
        s.vertices['pattern'][-3:] = clearance.EXTERIOR_MIRROR
        with self.assertRaisesRegex(ValueError, 'wheel'):
            self.load(s)


class ClearanceTests(unittest.TestCase):
    def setUp(self):
        self.face = np.array([[[0., 0, 0], [4, 0, 0], [0, 4, 0]]])

    def check_distance(self, points, expected):
        for a, b in ((self.face, points), (points, self.face)):
            for winding in (-1, 1):
                gap, _, _ = clearance.Body(a).closest(np.array(b)[:, ::winding, :])
                self.assertAlmostEqual(gap, expected)

    def test_distances_on_face_edge_and_vertex(self):
        self.check_distance([[[1, 1, 2], [1, 2, 4], [2, 1, 4]]], 2)
        self.check_distance([[[1, -1, 0], [3, -1, 0], [1, -4, 0]]], 1)
        self.check_distance([[[-3, -4, 0], [-4, -4, 0], [-4, -5, 0]]], 5)

    def test_skew_edges(self):
        self.check_distance([[[2, -2, 1], [2, 2, 1], [2, -2, 3]]], 1)

    def test_face_crossing_and_coplanar_overlap(self):
        self.check_distance([[[1, 1, -1], [1, 1, 2], [5, 1, 3]]], 0)
        self.check_distance([[[1, -1, 0], [1, 5, 0], [2, 5, 0]]], 0)
        self.check_distance([[[1, 1, 0], [2, 1, 0], [1, 2, 0]]], 0)

    def test_nearest_triangle_after_broad_phase(self):
        body = np.concatenate((np.repeat(self.face + [0, 0, 1], 300, axis=0), self.face))
        needle = np.array([[[1., 1, .1], [1.01, 1, .1], [1, 1.01, .1]]])
        gap, i, j = clearance.Body(body).closest(np.concatenate((needle + 20, needle)))
        self.assertAlmostEqual(gap, .1)
        self.assertEqual((i, j), (300, 1))

    def test_collapsed_triangle_and_invalid_inputs(self):
        self.check_distance([[[1, 1, 3]] * 3], 3)
        for points in ([], self.face * np.nan):
            with self.assertRaises(ValueError):
                clearance.Body(points)

    def test_pose_spins_only_the_hub_and_steers_only_the_front(self):
        wheel = np.array([[[0., 1, 0], [0, 0, 1], [1, 0, 0]]])
        for z, x, direction in ((-2, 1, 0), (2, 0, 1)):
            tyre, disc = clearance.pose(wheel, wheel, (3, .5, z), math.pi/2, -.25, math.pi/2)
            np.testing.assert_allclose(tyre[0, 0], [3, 1.25, z])
            np.testing.assert_allclose(tyre[0, 1], [3 + x, .25, z + direction])
            np.testing.assert_allclose(disc[0, 0], tyre[0, 1])

    def test_recorded_tyre_respects_body_roll_and_slot(self):
        points = np.array([[[0., 0, 0], [1, 0, 0], [0, 1, 0]]])
        pivot = np.array([2., 1, -3])
        origin = np.array([6., 0, 7])
        centre = origin + [-2, 1, 3]
        body = np.array([[0., 1, 0], [1, 0, 0], [0, 0, -1], origin])
        args = np.eye(3), origin, body, 0
        actual = clearance.tyre_in_body(points, pivot, centre, *args)
        np.testing.assert_allclose(actual, [[[1, -2, -3], [1, -3, -3], [2, -2, -3]]])
        with self.assertRaisesRegex(ValueError, 'pivots'):
            clearance.tyre_in_body(points, pivot, centre + [1, 0, 0], *args)

    def test_paired_recording_checks_physical_slot_and_measures_displayed_tyre(self):
        from physics import ptrace
        fields = dict(px=0., py=0., pz=0., rx=-1., ry=0., rz=0., ux=0., uy=1., uz=0.,
                      fx=0., fy=0., fz=-1., steer=0., t0x=1., t0y=1., t0z=-1., t0pen=-.1,
                      t2x=1., t2y=1., t2z=1., t2travel=.08, t2pen=.02)
        fields.update({f'b{i}{j}': float(i == j) for i in range(4) for j in range(3)})

        def sample(**changes):
            return dict(d=np.array([[list((fields | changes).values())]]), cars=1, t=[0.],
                        idx={key: i for i, key in enumerate(fields)})

        # A vertical panel beside the tyre. The displayed shift leaves a
        # smaller gap and the recorded tread touches a higher piece of road.
        panel = np.array([[[1.25, 0., -2.], [1.25, 2., -2.], [1.25, 1., 1.]]])
        tyre = np.array([[[0., 0., 0.], [0., .1, 0.], [0., 0., .1]]])
        wheels = {(1., 1., -1.): {2: tyre}}
        args = clearance.Body(panel), wheels, 'control', 0, [0], 'view'
        with patch.object(ptrace, 'load', side_effect=[sample(), sample(t0x=1.08, t0pen=.001)]):
            row, = clearance.recorded(*args)
        self.assertAlmostEqual(row['tyre_body_m'], .17)
        self.assertAlmostEqual(row['tyre_road_m'], -.001)
        with patch.object(ptrace, 'load', side_effect=[sample(), sample(t0x=1.08, t2y=1.04, b30=.01)]):
            row, = clearance.recorded(*args)
        self.assertAlmostEqual(row['tyre_body_m'], .18)
        for control, view, error in (
                (sample(), sample(), 'No front wheel movement'),
                (sample(), sample(t0x=1.08, steer=.4), 'simulation pose'),
                (sample(), sample(t0x=1.08, t2travel=.11), 'simulation pose'),
                (sample(), sample(t0x=1.08, t2x=1.1), 'suspension axis'),
                (sample(), sample(t0x=1.08, t2pen=0.), 'without a lift'),
                (sample(), sample(t0x=1.08, b30=.01), 'without lifting'),
                (sample(), sample(t0x=1.08, t0pen=np.nan), 'Invalid wheel'),
                (sample(), dict(sample(t0x=1.08), t=[1.]), 'timing'),
                (sample(t0x=1.08), sample(), 'pivots')):
            with self.subTest(error=error), patch.object(ptrace, 'load', side_effect=[control, view]):
                with self.assertRaisesRegex(ValueError, error):
                    list(clearance.recorded(*args))

    def test_trace_reports_crossing_despite_sufficient_road_clearance(self):
        from physics import ptrace
        # Chassis at the origin, facing -Z. The tyre intersects the body
        # but the road is below the wheel. The hub phase is not recorded.
        fields = dict(px=0, py=0, pz=0, rx=-1, ry=0, rz=0, ux=0, uy=1, uz=0,
                      fx=0, fy=0, fz=-1, steer=0, t0x=1, t0y=1, t0z=-1, t0pen=-.1)
        fields.update({f'b{i}{j}': int(i == j) for i in range(4) for j in range(3)})
        trace = dict(d=np.array([[list(fields.values())]]), cars=1, t=[0],
                     idx={k: i for i, k in enumerate(fields)})
        tyre = np.array([[[0., 0, -1], [0, 0, 2], [4, 0, 3]]])
        wheels = {(1, 1, -1): {2: tyre}}
        with patch.object(ptrace, 'load', return_value=trace):
            args = clearance.Body(self.face), wheels, 'invented'
            row, = clearance.recorded(*args, 0, [0])
            self.assertEqual(row['tyre_body_m'], 0)
            self.assertAlmostEqual(row['tyre_road_m'], .1)
            with self.assertRaisesRegex(ValueError, 'Sample'):
                list(clearance.recorded(*args, 0, [1]))

    def test_another_model_is_rejected(self):
        with patch.object(clearance.hole_finder, 'Scrm') as scrm, \
                patch.object(clearance.repair_shadow, 'source_pivots', return_value={}):
            scrm.return_value.parts = [dict(name='auto00', start=0, count=3, kind=1, owner=2,
                                            offset=(0, 0, 0), radius=clearance.repair_shadow.REVISION)]
            with self.assertRaisesRegex(ValueError, 'matching extraction'):
                clearance.load_shadow(Path('invented.scrm'), Path('invented'), 'track')


if __name__ == '__main__':
    unittest.main()
