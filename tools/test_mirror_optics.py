"""CPU-only unit tests; direct execution also works under python -I."""
import importlib.util
from pathlib import Path
import unittest

import numpy as np

spec = importlib.util.spec_from_file_location('mirror_optics', Path(__file__).with_name('mirror_optics.py'))
optics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(optics)


class MirrorOpticsTests(unittest.TestCase):
    def setUp(self):
        self.eye = np.array((0., 0., 1.))
        self.centre = np.zeros(3)
        self.aperture = np.array(((-.6, -.2, 3.), (.6, -.2, 3.),
                                  (.6, .2, 3.), (-.6, .2, 3.)))

    def assertReflection(self, eye, result, aperture):
        q = optics.project_to_mirror(eye, result['centre'], result['normal'], aperture)
        incident = q - eye
        reflected = optics.reflect_direction(incident, result['normal'])
        outgoing = aperture - q
        np.testing.assert_allclose(reflected/np.linalg.norm(reflected, axis=1)[:, None],
                                   outgoing/np.linalg.norm(outgoing, axis=1)[:, None], atol=2e-10)
        np.testing.assert_allclose((q-result['centre']) @ result['normal'], 0, atol=1e-12)
        return q

    def test_reflection_law_and_nonunit_normal(self):
        direction = np.array(((1., 2., -3.), (-2., .1, -4.)))
        reflected = optics.reflect_direction(direction, (0, 0, 4))
        np.testing.assert_allclose(reflected, direction*(1, 1, -1))
        np.testing.assert_allclose(np.linalg.norm(reflected, axis=1), np.linalg.norm(direction, axis=1))
        np.testing.assert_allclose(optics.reflect_direction(reflected, (0, 0, 1)), direction)

    def test_closed_form_virtual_eye_projection(self):
        q = optics.project_to_mirror(self.eye, self.centre, (0, 0, 1), self.aperture)
        np.testing.assert_allclose(q[:, :2], self.aperture[:, :2]/4)
        np.testing.assert_allclose(q[:, 2], 0)
        np.testing.assert_allclose(optics.project_to_mirror(self.eye, self.centre, (0, 0, -2), self.aperture), q)
        self.assertEqual(optics.project_to_mirror(self.eye, self.centre, (0, 0, 1), self.aperture[0]).shape, (3,))

    def test_symmetric_exact_fit(self):
        result = optics.fit_aperture(self.eye, self.centre, self.aperture)
        np.testing.assert_allclose(result['half_size'], (.15, .05), atol=1e-12)
        np.testing.assert_allclose(result['normal'], (0, 0, 1), atol=1e-12)
        self.assertTrue(result['fit']['converged'])
        self.assertTrue(result['metrics']['full_coverage'])
        self.assertAlmostEqual(result['metrics']['aperture_area_coverage'], 1)
        np.testing.assert_allclose(np.cross(result['right'], result['up']), result['normal'])
        self.assertReflection(self.eye, result, self.aperture)

    def test_every_perimeter_edge_is_covered(self):
        result = optics.fit_aperture(self.eye, self.centre, self.aperture)
        samples = np.vstack([a+(b-a)*np.linspace(0, 1, 41)[:, None]
                             for a, b in zip(self.aperture, np.roll(self.aperture, -1, axis=0))])
        q = self.assertReflection(self.eye, result, samples)
        uv = (q-result['centre']) @ np.stack((result['right'], result['up'])).T
        self.assertTrue(np.all(np.abs(uv) <= result['half_size']+1e-9))
        self.assertEqual(result['metrics']['complete_edge_coverage'], 1)

    def test_off_axis_eyes_and_asymmetric_trapezoid(self):
        aperture = self.aperture.copy()
        aperture[2, :2] = (.35, .3)
        for eye in ((.7, .3, 1), (-.8, -.4, .8), (.2, 1.1, .6)):
            with self.subTest(eye=eye):
                eye = np.array(eye)
                result = optics.fit_aperture(eye, self.centre, aperture, max_half_size=(1, 1))
                self.assertTrue(result['fit']['converged'])
                self.assertTrue(result['metrics']['full_coverage'])
                np.testing.assert_allclose(result['metrics']['footprint_centre'], 0, atol=1e-8)
                samples = np.vstack([a+(b-a)*np.linspace(0, 1, 21)[:, None]
                                     for a, b in zip(aperture, np.roll(aperture, -1, axis=0))])
                q = self.assertReflection(eye, result, samples)
                uv = (q-result['centre']) @ np.stack((result['right'], result['up'])).T
                self.assertTrue(np.all(np.abs(uv) <= result['half_size']+1e-9))

    def test_small_size_reports_real_failure(self):
        result = optics.fit_aperture(self.eye, self.centre, self.aperture, max_half_size=(.075, .025))
        self.assertFalse(result['metrics']['full_coverage'])
        self.assertAlmostEqual(result['metrics']['aperture_area_coverage'], .25)
        self.assertAlmostEqual(result['metrics']['footprint_area_coverage'], .25)
        np.testing.assert_allclose(result['metrics']['shortfall_half_size'], (.075, .025))
        self.assertEqual(result['metrics']['vertex_coverage'], 0)
        self.assertEqual(result['metrics']['complete_edge_coverage'], 0)
        self.assertFalse(result['fit']['convex_mirror'])

    def test_centre_aim_does_not_imply_coverage(self):
        result = optics.evaluate_aperture(self.eye, self.centre, (0, 0, 1), self.aperture, (.01, .01))
        np.testing.assert_allclose(optics.project_to_mirror(self.eye, self.centre, (0, 0, 1), self.aperture.mean(0)), 0)
        self.assertLess(result['metrics']['aperture_area_coverage'], .02)
        self.assertFalse(result['metrics']['full_coverage'])

    def test_overscan_is_not_aperture_coverage(self):
        result = optics.evaluate_aperture(self.eye, self.centre, (0, 0, 1), self.aperture, (.3, .1))
        self.assertEqual(result['metrics']['aperture_area_coverage'], 1)
        self.assertAlmostEqual(result['metrics']['overscan_area_fraction'], .75)
        np.testing.assert_allclose(result['metrics']['overscan_half_size'], (.15, .05))

    def test_duplicate_unordered_triangle_vertices(self):
        repeated = self.aperture[[2, 1, 0, 0, 3, 2]]
        a = optics.fit_aperture(self.eye, self.centre, self.aperture)
        b = optics.fit_aperture(self.eye, self.centre, repeated)
        np.testing.assert_allclose(a['normal'], b['normal'])
        np.testing.assert_allclose(a['half_size'], b['half_size'])

    def test_vertical_normal_has_stable_fallback_basis(self):
        aperture = self.aperture[:, (0, 2, 1)]
        result = optics.fit_aperture((0, 1, 0), self.centre, aperture, max_half_size=(1, 1))
        self.assertTrue(result['metrics']['full_coverage'])
        np.testing.assert_allclose(np.cross(result['right'], result['up']), result['normal'], atol=1e-12)

    def test_rigid_transform_invariance(self):
        rotation = np.array(((.8, 0, .6), (0, 1, 0), (-.6, 0, .8)))
        translation = np.array((2, 3, 4))
        result = optics.fit_aperture(self.eye@rotation+translation, translation,
                                     self.aperture@rotation+translation, up_hint=np.array((0, 1, 0))@rotation)
        np.testing.assert_allclose(result['half_size'], (.15, .05), atol=1e-10)
        np.testing.assert_allclose(result['normal'], np.array((0, 0, 1))@rotation, atol=1e-10)

    def test_oblique_coverage_matches_independent_aperture_grid(self):
        eye = np.array((.8, .3, 1.))
        fitted = optics.fit_aperture(eye, self.centre, self.aperture, max_half_size=(1, 1))
        half = fitted['half_size'] * (.65, .8)
        measured = optics.evaluate_aperture(eye, self.centre, fitted['normal'], self.aperture, half)
        x = -.6+(np.arange(400)+.5)*(1.2/400)
        y = -.2+(np.arange(200)+.5)*(.4/200)
        xx, yy = np.meshgrid(x, y)
        points = np.column_stack((xx.ravel(), yy.ravel(), np.full(xx.size, 3.)))
        q = optics.project_to_mirror(eye, self.centre, fitted['normal'], points)
        uv = q @ np.stack((fitted['right'], fitted['up'])).T
        sampled_area = np.all(np.abs(uv) <= half, axis=1).mean()
        self.assertAlmostEqual(measured['metrics']['aperture_area_coverage'], sampled_area, delta=.002)
        self.assertLess(measured['metrics']['aperture_area_coverage'], 1)

    def test_no_rectangle_overlap_has_zero_coverage(self):
        shifted = self.aperture+np.array((10, 0, 0))
        result = optics.evaluate_aperture(self.eye, self.centre, (0, 0, 1), shifted, (.1, .1))
        self.assertEqual(result['metrics']['aperture_area_coverage'], 0)
        self.assertEqual(result['metrics']['footprint_area_coverage'], 0)
        self.assertEqual(len(result['clipped_footprint']), 0)

    def test_random_off_axis_reflection_and_edge_coverage(self):
        rng = np.random.default_rng(42)
        for _ in range(30):
            eye = rng.uniform((-1, -.5, .3), (1, .5, 2))
            centre = rng.uniform((-.2, -.2, -.2), (.2, .2, .1))
            result = optics.fit_aperture(eye, centre, self.aperture, max_half_size=(2, 2))
            self.assertTrue(result['fit']['converged'])
            self.assertTrue(result['metrics']['full_coverage'])
            self.assertReflection(eye, result, self.aperture)

    def test_bad_vectors_and_sizes(self):
        for kwargs in (dict(eye=(0, 0, np.nan)), dict(centre=(0, 0)), dict(up_hint=(0, 0, 0)),
                       dict(max_half_size=(0, 1)), dict(max_half_size=(-1, 1)),
                       dict(max_half_size=(np.inf, 1)), dict(max_half_size=(1,))):
            args = dict(eye=self.eye, centre=self.centre, aperture_vertices=self.aperture)
            args.update(kwargs)
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                optics.fit_aperture(**args)
        for direction, normal in (((0, 0, 0), (0, 0, 1)), ((0, 0, 1), (0, 0, 0)),
                                  ((np.nan, 0, 1), (0, 0, 1))):
            with self.assertRaises(ValueError):
                optics.reflect_direction(direction, normal)

    def test_bad_apertures(self):
        for points in ([], [(0, 0, 2)], [(0, 0, 2)]*4,
                       [(0, 0, 2), (1, 0, 2), (2, 0, 2)],
                       [(0, 0, 2), (1, 0, 2), (0, 1, 2), (1, 1, 3)]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                optics.fit_aperture(self.eye, self.centre, points)

    def test_nonphysical_projection_rejected(self):
        for eye, points in (((0, 0, 0), self.aperture), (self.eye, -self.aperture),
                            (self.eye, [(1, 1, 0)]), (self.eye, [(np.nan, 0, 3)])):
            with self.assertRaises(ValueError):
                optics.project_to_mirror(eye, self.centre, (0, 0, 1), points)
        with self.assertRaises(ValueError):
            optics.fit_aperture(self.centre, self.centre, self.aperture)

    def test_selector_uses_geometry_not_quarter_panes(self):
        backlight = self.aperture[[0, 1, 2, 0, 2, 3]].reshape(-1, 3, 3)
        quarter = np.array((((2, -.2, 1), (2, .2, 1), (2.5, .2, 2)),))
        # Quarter normal has a rear component but is predominantly lateral.
        triangles = np.concatenate((quarter, backlight, backlight+np.array((0, 0, 4))))
        selected = optics.select_rear_aperture(triangles, (True, True, True, False, False))
        np.testing.assert_array_equal(selected['face_indices'], (1, 2))
        self.assertAlmostEqual(selected['plane_offset'], 3)
        self.assertEqual(len(selected['vertices']), 4)
        with self.assertRaises(ValueError):
            optics.select_rear_aperture(triangles, np.ones(5, bool))
        with self.assertRaises(ValueError):
            optics.select_rear_aperture(quarter, [True])


if __name__ == '__main__':
    unittest.main(verbosity=2)
