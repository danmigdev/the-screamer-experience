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
