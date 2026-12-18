"""Invented surfaces for the Shadow wheel clearance measurements."""

from pathlib import Path
import math
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_shadow_clearance as clearance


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
