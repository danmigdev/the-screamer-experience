"""Fitted body guard, lining and local cockpit regressions."""

import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cockpit3d as c3
import fitted_cabin as cabin


def example(slot=1, revision=-1.):
    """Invented canopy with different slopes on the left and right."""
    pivots = dict(a=(160, 88, -300), b=(-169, 91, -300),
                  c=(169, 93, 325), d=(-162, 85, 329))
    parts = [dict(kind=1, owner=slot)]
    for kind in (2, 3):
        for p in pivots.values():
            parts.append(dict(kind=kind, owner=slot, count=3, offset=np.array(p) / 256))
    panes = []
    for side in (-1, 1):
        a = (side * .89, .74, -.88)
        b = (side * .58, 1.56, .02 * side)
        panes += [(a, b, (0., .76, -.96)), (a, b, (side * .68, 1.44, .75))]
    g = np.array(panes)
    n = c3.nrm(np.cross(g[:, 1] - g[:, 0], g[:, 2] - g[:, 0]))
    return SimpleNamespace(name=Path(cabin.MEMBERS[slot - 1]).stem.lower(), model=slot,
                           body_revision=revision, parts=parts, source_pivots=pivots, T=g,
                           glass_info=lambda: (g, n, np.array([True, False, True, False])))


def fixture(single=False):
    kit = cabin.FittedCabin.__new__(cabin.FittedCabin)
    kit.knob_mounts = []
    kit.single, kit.car, kit.c3 = single, example(), c3
    kit.E = np.array([0. if single else .38, 1.3, .61])
    kit.ck = SimpleNamespace(wall=np.array([70., 80., 88.]), head=np.array([85., 92., 102.]))
    kit.rubber = kit.ck.wall*.5
    return kit


class KnobClearanceTests(unittest.TestCase):
    knob = dict(c=(262., 210.), r=8., length=.017)

    def make(self, depth, width=.6):
        kit = fixture()
        kit.mesh = c3.Mesh()
        kit.right, kit.up, kit.fwd = np.diag([-1., 1., -1.])
        kit.tx, kit.ty = .8, .6
        kit.M = {name: cabin.dash3d.Mat([42., 48., 54.])
                 for name in ('dark', 'rim', 'black', 'silver', 'chrome', 'bolt')}

        def surface(z, w):
            return kit.E + np.array([[-w, -.4, -z], [w, -.4, -z], [w, .4, -z], [-w, .4, -z]])

        kit.place_T = [surface(.74, .6)[[[0, 1, 2], [0, 2, 3]]]]
        for point in surface(depth, width):
            kit.mesh.vert(point, -kit.fwd, (0., 0., 0.))
        kit.mesh.quad(0, 1, 2, 3)
        kit.cluster = dict(D=depth)
        kit.ranges = [('cluster', 0), ('dials', 2)]
        return kit

    def test_projected_control_clears_the_rim_and_stays_seated(self):
        kit = self.make(.58)
        kit.build_knob(self.knob)
        shape = kit.mesh_tris(kit.mesh, 2)
        x, y = self.knob['c']
        rays = kit.at(x + np.arange(-5, 6), np.full(11, y), 1.) - kit.E
        hit, _ = c3.ray_tris(kit.E, rays, shape)
        self.assertTrue(np.all(hit < kit.cluster['D']))
        depth = (shape - kit.E) @ kit.fwd
        self.assertGreater(depth.max(), .74)
        self.assertGreater(depth.min(), .55)
        np.testing.assert_allclose(np.linalg.norm(kit.mesh.N, axis=1), 1., atol=1e-6)

    def test_keep_the_original_control_mount_for_the_door_fit(self):
        kit = self.make(.62)
        frame = self.make(.62)
        kit.build_knob(self.knob)
        cabin.dash3d.DashKit.build_knob(frame, self.knob)
        (start, stop, footprint), = kit.knob_mounts
        self.assertEqual((start, stop), (4, len(kit.mesh.P)))
        np.testing.assert_array_equal(footprint, frame.mesh.P[4:])
        self.assertEqual(kit.mesh.tris(), frame.mesh.tris())

    def test_clear_or_unrelated_rims_keep_the_standard_knob(self):
        for depth, width in ((.8, .6), (.59, .04)):
            expected, actual = self.make(depth, width), self.make(depth, width)
            cabin.dash3d.DashKit.build_knob(expected, self.knob)
            actual.build_knob(self.knob)
            self.assertFalse(actual.knob_mounts)
            for key in ('P', 'N', 'T', 'C'):
                np.testing.assert_array_equal(getattr(expected.mesh, key), getattr(actual.mesh, key))


class IndicatorTests(unittest.TestCase):
    def setUp(self):
        self.palette = np.zeros((256, 3), np.uint8)
        self.palette[2] = (5, 6, 8)
        self.palette[3] = (232, 198, 104)
        self.mask = np.ones((21, 21), bool)
        self.bank = [dict(w=3, h=2, dx=0, dy=0, idx=np.array([[0, i, 0], [i, 0, i]], np.uint8))
                     for i in range(1, 5)]
        self.inset = dict(box=(3, 5, 10, 15))
        self.rows = [[8, 1], [1, 2], [4, 7], [5, 6], [5, 9], [5, 12], [1, 1]]

    def frames(self, gears=2):
        return cabin.indicator_frames(self.rows, gears, self.bank, self.palette, [self.inset], self.mask)

    def test_strip_uses_selected_bank_and_exact_gear_count(self):
        panel, frames = self.frames()
        self.assertIs(panel, self.inset)
        self.assertEqual([(x, y) for x, y, _ in frames], [(5, 6), (5, 9), (5, 12)])
        self.assertEqual(frames[0][2][0, 0, 3], 0)
        np.testing.assert_array_equal(frames[0][2][0, 1], (5, 6, 8, 255))
        np.testing.assert_array_equal(frames[1][2][0, 1], (232, 198, 104, 255))

    def test_repeated_anchor_has_independent_symbols(self):
        self.rows[4] = self.rows[3]
        _, frames = self.frames(1)
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[0][:2], frames[1][:2])
        self.assertFalse(np.array_equal(frames[0][2], frames[1][2]))

    def test_no_borrowing_another_inset_or_another_bank(self):
        with self.assertRaises(ValueError):
            self.frames(3)
        with self.assertRaises(ValueError):
            cabin.indicator_frames(self.rows, 2, self.bank, self.palette,
                                   [self.inset, dict(self.inset)], self.mask)
        self.rows[4] = [1, 1]
        with self.assertRaises(ValueError):
            self.frames()

    def test_rejects_bad_anchors_or_unusable_images(self):
        for row in ([], [1], [-1, 4], [19, 5], [5, 21], [4.1, 5]):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.rows[4] = row
                self.frames()
        self.rows[4] = [5, 9]
        self.mask[9, 6] = False
        with self.assertRaises(ValueError):
            self.frames()
        self.mask.fill(True)
        self.bank[1]['idx'].fill(0)
        with self.assertRaises(ValueError):
            self.frames()

    def test_inactive_pixels_belong_only_to_their_own_panel_and_entry(self):
        self.rows[4] = self.rows[3]
        _, frames = self.frames(1)
        original = np.zeros(self.mask.shape + (3,), np.uint8)
        alternate = original.copy()
        alternate[0, 0] = 60
        alternate[6, 6] = 90
        alternate[6, 7] = 100
        self.mask[6, 7] = False
        self.assertEqual(cabin.inactive_marks(frames, original, original, self.mask), [])
        marks = cabin.inactive_marks(frames, original, alternate, self.mask)
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0][:2], (5, 6))
        self.assertEqual(np.count_nonzero(marks[0][2][:, :, 3]), 1)
        np.testing.assert_array_equal(marks[0][2][0, 1], (90, 90, 90, 255))

    def test_round_gear_lenses_do_not_get_two_sets(self):
        lenses = [dict(func=(cabin.dash3d.LAMP_GEAR, g), c=(6.5, 7 + 3*g), r=2.1)
                  for g in (2, 0, 1)]
        spec = dict(lamps=lenses, insets=[self.inset])
        art = SimpleNamespace(extract='.', mask=self.mask, palette=self.palette)
        with mock.patch.object(Path, 'read_text', return_value=''), \
                mock.patch('s1_drive_data.parse_cars', return_value=[dict(model=1, gears=2)]), \
                mock.patch('s1_drive_data._value_lines', return_value=enumerate(self.rows)), \
                mock.patch('scrspr.read_spr', return_value=self.bank):
            cabin.fit_indicators(art, 1, spec)
        self.assertNotIn('indicators', self.inset)
        self.assertEqual(len(lenses), 3)
        _, frames = self.frames()
        for lamp in lenses:
            frame = frames[lamp['func'][1]]
            self.assertEqual(lamp['indicator'][:2], frame[:2])
            np.testing.assert_array_equal(lamp['indicator'][2], frame[2])

    def test_round_lenses_reject_partial_duplicate_or_misregistered_symbols(self):
        _, frames = self.frames(1)
        lamps = [dict(func=(cabin.dash3d.LAMP_GEAR, g), c=(6.5, 7 + 3*g), r=2.1) for g in (0, 1)]
        for invalid in (lamps[:1], lamps[:1]*2, [lamps[0], dict(lamps[1], c=(7.5, 10))]):
            with self.assertRaises(ValueError):
                cabin.fit_lenses(invalid, frames)
            self.assertFalse(any('indicator' in lamp for lamp in invalid))


class CabinTests(unittest.TestCase):
    def test_stack_lip_clears_the_vent_from_the_driver_eye(self):
        kit = fixture()
        kit.E = np.array([.4, 1.4, .8])
        # A vertical blade straddles the leading edge of a sloped stack.
        blade = np.array([[.07, .96, .05], [.07, .96, .16], [.07, 1.08, .1]])
        kit.mesh = SimpleNamespace(P=blade, T=[(0, 1, 2)])
        kit.info = dict(vents=[dict(faces=[0, 1])])
        lip = np.array([[-.2, 1., .1], [.2, 1., .1], [.2, .92, -.1], [-.2, .92, -.1]])
        stack = np.stack([lip, lip - (0., .2, .05), lip - (0., .4, .1)])
        original = stack.copy()
        kit.fit_console_lip(stack)
        np.testing.assert_array_equal(stack[1:], original[1:])
        self.assertLess(stack[0, :, 1].max(), blade[:, 1].min())
        self.assertGreater(stack[0, 0, 1], stack[1, 0, 1])
        def sight(p):
            return (kit.E[1] - p[:, 1]) / (kit.E[2] - p[:, 2])

        self.assertGreater(sight(stack[0, :2]).min(), sight(blade).max())
        adjusted = stack.copy()
        kit.fit_console_lip(stack)
        np.testing.assert_array_equal(stack, adjusted)

    def test_stack_ignores_outboard_and_detached_vents(self):
        kit = fixture()
        stack = np.array([[[-.2, 1., .1], [.2, 1., .1]], [[-.18, .8, .05], [.18, .8, .05]]])
        original = stack.copy()
        kit.info = {}
        kit.fit_console_lip(stack)
        kit.info['vents'] = [dict(faces=[0, 1])]
        blade = np.array([[.07, .96, .05], [.07, .96, .16], [.07, 1.08, .1]])
        for offset in ((.3, 0., 0.), (0., 0., .2), (0., .1, 0.)):
            kit.mesh = SimpleNamespace(P=blade + offset, T=[(0, 1, 2)])
            kit.fit_console_lip(stack)
        np.testing.assert_array_equal(stack, original)

    def test_stack_does_not_move_the_radio_when_no_lip_fits(self):
        kit = fixture()
        kit.info = dict(vents=[dict(faces=[0, 1])])
        kit.mesh = SimpleNamespace(P=[[.07, .96, .05], [.07, .96, .16], [.07, 1.08, .1]],
                                   T=[(0, 1, 2)])
        for height, depth in ((.98, .09), (1.01, .09), (.94, -.25)):
            stack = np.array([[[-.2, 1., .1], [.2, 1., .1]], [[-.18, height, depth], [.18, height, depth]]])
            original = stack.copy()
            with self.assertRaises(ValueError):
                kit.fit_console_lip(stack)
            np.testing.assert_array_equal(stack, original)

    def test_column_and_rim_clear_the_edges_of_live_symbols(self):
        ck = c3.Cockpit.__new__(c3.Cockpit)
        ck.E = np.array([0., .08, .42])
        ck.wall = ck.trim = np.array([50., 52., 55.])
        ck.wheel = dict(C=np.array([0., 0., .04]), axis=np.array([0., 0., 1.]),
                        wup=np.array([0., 1., 0.]), R=.20)

        def display(y, name):
            lamp = c3.Mesh()
            for dx, dy in ((-.006, -.008), (.006, -.008), (.006, .008), (-.006, .008)):
                lamp.vert((dx, y+dy, -.33), (0., 0., 1.), ck.wall)
            return (name, cabin.dash3d.LAMP_GEAR, 0, 1., lamp)

        def wheel(lamps, fitted=False):
            spec = dict(lamps=[dict(indicator=True)] if fitted else [])
            ck.kit = SimpleNamespace(lamps=lamps, spec=spec, low_pad=True)
            mesh = c3.torus(c3.Mesh(), ck.wheel['C'], ck.wheel['axis'], .20, .017, ck.trim,
                            nu=80, nv=12, up_hint=ck.wheel['wup'])
            ck._padded_wheel(mesh, np.zeros(3), .40, ())
            return np.asarray(mesh.P)[np.asarray(mesh.T)]

        low = display(.035, 'round')
        high = display(.278, 'indicator_upper')
        before = wheel([])
        np.testing.assert_array_equal(wheel([low]), before)
        np.testing.assert_array_equal(wheel([display(.14, 'indicator_middle')]), before)
        for lamp, fitted in ((low, True), (high, False)):
            corners = lamp[-1].P
            rays = np.vstack([np.mean(corners, axis=0), corners]) - ck.E
            hits = c3.ray_tris(ck.E, rays, before)[0]
            self.assertGreater(hits[0], 1.)
            self.assertTrue(np.any(hits[1:] < 1.))
            after = wheel([lamp], fitted)
            self.assertTrue(np.all(c3.ray_tris(ck.E, rays, after)[0] > 1.))

    def test_column_clears_the_lowest_live_digit_only_when_needed(self):
        ck = c3.Cockpit.__new__(c3.Cockpit)
        ck.E = np.array([0., .08, .42])
        ck.wall = ck.trim = np.array([50., 52., 55.])
        ck.wheel = dict(C=np.array([0., 0., .04]), axis=np.array([0., 0., 1.]),
                        wup=np.array([0., 1., 0.]), R=.20)

        def display(x, y, role=cabin.dash3d.LAMP_GEAR):
            lamp = c3.Mesh()
            for dx in (-.006, .006):
                for dy in (-.005, .005):
                    lamp.vert((x+dx, y+dy, -.33), (0., 0., 1.), ck.wall)
            return ('indicator_test', role, 0, 1., lamp)

        def wheel(*lamps):
            ck.kit = SimpleNamespace(lamps=lamps)
            mesh = c3.Mesh()
            ck._padded_wheel(mesh, np.zeros(3), .40, ())
            return np.asarray(mesh.P)[np.asarray(mesh.T)]

        high, low = display(0., .12), display(0., .021)
        original = wheel()
        np.testing.assert_array_equal(wheel(high, display(.12, .021)), original)
        np.testing.assert_array_equal(wheel(display(0., .021, cabin.dash3d.LAMP_MANUAL)), original)
        corners = low[-1].P
        rays = np.vstack([np.mean(corners, axis=0), corners]) - ck.E
        self.assertLess(c3.ray_tris(ck.E, rays, original)[0][0], 1.)
        self.assertTrue(np.all(c3.ray_tris(ck.E, rays, wheel(high, low))[0] > 1.))

    def test_requires_members_and_both_axles(self):
        for slot in range(1, len(cabin.MEMBERS) + 1):
            car = example(slot)
            self.assertTrue(cabin.matches_body(car))
            car.name = 'different'
            self.assertFalse(cabin.matches_body(car))
        for rev in (-10., -9., -2., -1.):
            self.assertTrue(cabin.matches_body(example(revision=rev)))
        self.assertFalse(cabin.matches_body(example(revision=0.)))
        self.assertFalse(cabin.matches_body(example(revision=-99.)))
        car = example()
        car.parts[-1]['offset'][0] += .04
        self.assertFalse(cabin.matches_body(car))
        car = example()
        car.source_pivots['c'] = (169, 93, 321)
        self.assertFalse(cabin.matches_body(car))
        car = example()
        car.glass_info = lambda: (None, None, np.zeros(2, bool))
        self.assertFalse(cabin.matches_body(car))
        with self.assertRaisesRegex(ValueError, 'matching rebuilt'):
            cabin.FittedCabin(SimpleNamespace(car=car), {})

    def test_designs_leave_picture_details_to_local_measurement(self):
        measured = {'bolts', 'lamps', 'insets', 'vents', 'knobs', 'pods', 'hoses', 'blocks'}
        for model, spec in cabin.dash3d.DASH.items():
            with self.subTest(model=model):
                self.assertFalse(measured.intersection(spec))
                for dial in spec['dials']:
                    self.assertIn(dial['name'], cabin.dash3d.GAUGE_KINDS)
                    self.assertFalse({'c', 'r'}.intersection(dial))

    def test_original_export_measures_controls_before_using_existing_builder(self):
        art = SimpleNamespace(rgb=object(), mask=object(), measured_gauges=[])
        ck = SimpleNamespace(car=example(revision=0.), art=art)
        gauge = dict(name='speed', c=(30, 50), r=15)
        clock = dict(name='clock', c=(91, 52), r=8)
        spec = dict(cluster={}, dials=[gauge])
        controls = dict(dials=[clock], lamps=[], knobs=[], pods=[], bolts=[(12, 19)])
        boxes = dict(vents=[], insets=[dict(box=(23, 45, 28, 54))])
        with mock.patch('measured_details.measure_details', return_value=controls) as details, \
                mock.patch('measured_details.measure_boxes', return_value=boxes), \
                mock.patch('measured_details.recover_edges'), \
                mock.patch.object(cabin, 'fit_indicators') as indicators, \
                mock.patch.object(cabin.dash3d, 'DashKit') as original:
            self.assertIs(cabin.dashboard(ck, spec), original.return_value)
            details.assert_called_once_with(art.rgb, art.mask, art.measured_gauges, spec['cluster'])
            indicators.assert_not_called()
            original.assert_called_once_with(ck, mock.ANY)
            layout = original.call_args.args[1]
            self.assertEqual(layout['dials'], [gauge, clock])
            self.assertEqual(layout['bolts'], [(12, 19)])
            self.assertEqual(layout['insets'], boxes['insets'])
            self.assertEqual(spec['dials'], [gauge])

    def test_fitted_cabin_uses_the_same_layout_for_indicators_and_builder(self):
        ck = SimpleNamespace(car=example(), art=object())
        spec, layout = object(), object()
        with mock.patch('measured_details.layout', return_value=layout) as measure, \
                mock.patch.object(cabin, 'fit_indicators') as indicators, \
                mock.patch.object(cabin, 'FittedCabin') as fitted:
            self.assertIs(cabin.dashboard(ck, spec), fitted.return_value)
            measure.assert_called_once_with(ck.art, spec)
            indicators.assert_called_once_with(ck.art, ck.car.model, layout)
            fitted.assert_called_once_with(ck, layout)

    def test_windscreen_sides_and_centre_seat(self):
        for single in (True, False):
            kit = fixture(single)
            corners = kit.window_edges()
            self.assertEqual(len(corners), 2)
            mesh = c3.Mesh()
            for side, (foot, header, normal) in corners.items():
                self.assertGreater(header[0]*side, 0)
                self.assertLess(foot[1], header[1])
                self.assertAlmostEqual(np.linalg.norm(normal), 1.)
                kit.pillar(mesh, side, (foot, header, normal))
            self.assertGreater(mesh.tris(), 0)
            self.assertTrue(np.all(np.isfinite(mesh.P)))
            np.testing.assert_allclose(np.linalg.norm(mesh.N, axis=1), 1., atol=1e-6)
            self.assertLess(np.max(mesh.T), len(mesh.P))

    def test_glass_clearance_checks_all_surfaces(self):
        kit, mesh = fixture(), c3.Mesh()
        kit.car.T = np.array([[[-3.,-4.,-1.], [3.,-4.,-1.], [0.,3.,-1.]],
                              [[-3.,-4.,-2.], [3.,-4.,-2.], [0.,3.,-2.]]])
        for z in (-.6, -1.2, -2.4):
            mesh.vert([0.,0.,z], (0.,0.,1.), kit.rubber)
        self.assertEqual(kit.line_inside(mesh, np.zeros(3), .05), 2)
        np.testing.assert_allclose(np.array(mesh.P)[:,2], [-.6, -.95, -.95])

    def test_only_a_continuous_quarter_light_gets_a_divider(self):
        kit = fixture()
        anchors = kit.window_edges()[1]
        a, b = [v + (0., 0., .18) for v in anchors[:2]]
        c, d = [v + (0., 0., .07) for v in (a, b)]
        kit.car.T = np.array([[a,b,c], [b,c,d]])
        kit.car.pattern = np.full(2, (7 << 29) | 5, np.uint32)
        mesh = c3.Mesh()
        self.assertTrue(kit.quarter_light(mesh, 1, anchors))
        self.assertGreater(mesh.tris(), 0)
        self.assertFalse(kit.quarter_light(mesh, -1, anchors))
        kit.car.pattern[:] = 5
        self.assertFalse(kit.quarter_light(mesh, 1, anchors))

    def test_upholstery_roles_and_clearance(self):
        kit = fixture()
        kit.mesh = c3.Mesh()
        kit.info = dict(ranges=dict(dash_body=(0,0), details=(0,0)))
        kit.ck.floor_y = .16
        kit.hide = np.array([85., 90., 77.])
        kit.piping = kit.hide * 1.15
        kit.stations = np.linspace(.92, -.92, 12)
        kit.lip = lambda x: (.97, -.21)
        kit.corners = kit.window_edges()
        walls = np.array([[(1.12,0.,-2.), (1.12,0.,2.), (1.12,2.,2.)],
                          [(1.12,2.,2.), (1.12,2.,-2.), (1.12,0.,-2.)]])
        kit.car.T = np.concatenate((walls, walls * (-1.,1.,1.)))
        for side in (-1, 1):
            panel = c3.Mesh()
            panel.vert((0.,0.,0.), (0.,0.,1.), kit.hide, pat=c3.PATTERN_ATLAS, tb=4, ts=8)
            kit.door(panel, side)
            self.assertEqual((panel.PAT[0], panel.TB[0], panel.TS[0]), (c3.PATTERN_ATLAS, 4, 8))
            self.assertEqual(set(panel.PAT[1:]), {c3.PATTERN_FLAT})
            self.assertEqual(set(panel.TB[1:]), {0})
            self.assertEqual(set(panel.TS[1:]), {cabin.LEATHER, cabin.RUBBER, cabin.TEXTILE,
                                                 cabin.SATIN, cabin.PLASTIC})
            roles = np.asarray(panel.TS)[np.asarray(panel.T)]
            self.assertTrue((roles == roles[:, :1]).all())
            p = np.asarray(panel.P)[1:]
            self.assertTrue(np.isfinite(p).all())
            self.assertLess(float((p[:,0]*side).max()), 1.12)
            np.testing.assert_allclose(np.linalg.norm(panel.N, axis=1), 1., atol=1e-6)
            # The panel returns outwards under the belt, past the driver's elbow.
            near = (abs(p[:,2] - kit.E[2]) < .16) & (p[:,1] < kit.E[1] - .32)
            self.assertTrue(near.any())
            self.assertGreater((p[near,0]*side).min(), kit.E[0] + .42)
        kit.single = True
        kit.E[0] = 0.
        tub = c3.Mesh()
        kit.door(tub, 1)
        self.assertEqual(set(tub.TS), {0})

    def test_slats_and_bezel_clear_the_driver_door(self):
        kit = fixture()
        kit.mesh = c3.Mesh()
        kit.info = dict(vents=[])
        kit.ck.floor_y = .2
        kit.M = {key: cabin.dash3d.Mat(col) for key,col in (
            ('black', (21,22,23)), ('slat', (65,64,61)), ('dark', (41,42,45)))}
        kit.hide = np.array([84., 96., 77.])
        kit.piping = kit.hide * 1.2
        kit.stations = np.linspace(.92, -.92, 12)
        kit.lip = lambda x: (.97, -.21)
        kit.corners = kit.window_edges()
        # A narrow wall makes an oversized door pull obscure the bezel.
        kit.car.T = np.array([[(.97,0.,-2.), (.97,0.,2.), (.97,2.,2.)],
                              [(.97,2.,2.), (.97,2.,-2.), (.97,0.,-2.)]])
        kit.local = lambda x,y: dict(p=np.array([.86,.8,-.2]), n=np.array([0.,0.,1.]),
                                     right=np.array([-1.,0.,0.]), up=np.array([0.,1.,0.]), s=.001)
        vent = dict(kind='oval', c=(33.,212.), w=120., h=52., frame=4., slats=5)
        kit.build_vent(vent)
        kit.info['ranges'] = dict(details=[0,kit.mesh.tris()])
        self.assertEqual(len(kit.info['vents']), 1)
        self.assertEqual(kit.info['vents'][0]['picture'], vent['c'])
        self.assertGreater(np.ptp(np.asarray(kit.mesh.P)[:,2]), .01)
        door = c3.Mesh()
        kit.door(door, 1)
        points = np.asarray(door.P)
        self.assertTrue(np.all(points[:,0] < .97))
        controls = np.asarray(kit.mesh.P)
        self.assertGreater(np.min(points[:,2]), np.max(controls[:,2]))
        for i in range(0,len(controls),48):
            hits, _ = c3.ray_tris(kit.E, controls[i:i+48] - kit.E, points[np.asarray(door.T)])
            self.assertTrue(np.all(hits > 1.), 'Door panel covers the vent')
        kit.local = lambda x,y: None
        with self.assertRaisesRegex(ValueError, 'supporting'):
            kit.build_vent(vent)

    def test_passenger_return_clears_the_far_grille(self):
        kit = fixture()
        kit.mesh = c3.Mesh()
        kit.ck.floor_y = .2
        kit.hide = np.array([84., 96., 77.])
        kit.stations = np.linspace(.92, -.92, 12)
        kit.lip = lambda x: (1.15, -.02)
        kit.corners = kit.window_edges()
        kit.car.T = np.array([[(-1.05,0.,-2.), (-1.05,0.,2.), (-1.05,2.,2.)],
                              [(-1.05,2.,2.), (-1.05,2.,-2.), (-1.05,0.,-2.)]])
        # The grille ends before the door. Its far lip still disappears
        # behind the padding when seen across the cabin from the driver's eye.
        grille = np.array([[-.82,1.05,0.], [-.81,1.08,0.], [-.79,1.03,0.]])
        for p in grille:
            kit.mesh.vert(p, (0.,0.,1.), kit.hide)
        kit.mesh.tri(0, 1, 2)
        kit.info = dict(ranges=dict(details=[0, 1]))
        door = c3.Mesh()
        kit.door(door, -1)
        points = np.asarray(door.P)
        hits, _ = c3.ray_tris(kit.E, grille - kit.E, points[np.asarray(door.T)])
        self.assertTrue(np.all(hits > 1.), 'Passenger door covers the grille')
        self.assertGreater(float(points[:,0].min()), -1.05)

    def test_braided_cable_ends_seat_in_the_fascia(self):
        kit = fixture()
        mesh = c3.Mesh()
        kit.to_pic = lambda p: p
        kit.place = lambda x,y: (np.array((x,y,0.)), np.array([0.,0.,1.]))
        pts = [np.array([x,.66,.03]) for x in (.12,.16,.19)]
        kit.tube_path(mesh, pts, .008, [(36,41,52), (49,57,67)])
        vertices = np.asarray(mesh.P)
        for end in (pts[0],pts[-1]):
            near = np.linalg.norm(vertices[:,:2] - end[:2], axis=1) < .014
            self.assertLessEqual(vertices[near,2].min(), 0.)
            self.assertGreater(vertices[near,2].max(), .03)
        self.assertTrue(np.isfinite(vertices).all())
        np.testing.assert_allclose(np.linalg.norm(mesh.N,axis=1), 1., atol=1e-6)

    def check_instruments(self, ck, kit):
        # The hub, rim and thumbs must leave both needle pivots visible.
        wheel = next(mesh for _, kind, mesh, _ in ck.parts if kind == c3.KIND_WHEEL)
        triangles = np.asarray(wheel.P)[np.asarray(wheel.T)]
        directions = []
        for dial in kit.dials.values():
            centre = dial['centre'] - ck.E
            directions.append(centre)
            for axis in (dial['right'], dial['up']):
                for side in (-1, 1):
                    directions.append(centre + axis * side * .25 * dial['radius'])
        for _, fn, _, _, mesh in kit.lamps:
            if fn in (cabin.dash3d.LAMP_GEAR, cabin.dash3d.LAMP_SHIFT, cabin.dash3d.LAMP_HIGHBEAM):
                directions.append(np.mean(mesh.P, axis=0) - ck.E)
        hits, _ = c3.ray_tris(ck.E, np.asarray(directions), triangles)
        self.assertTrue(np.all(hits > 1.), 'Wheel obstructs an instrument')
        self.assertLess(np.max(np.asarray(wheel.P)[:,1]), ck.E[1])

    def test_steering_centre_and_reach_follow_each_seat(self):
        for single in (True, False):
            kit = fixture(single)
            ck = c3.Cockpit.__new__(c3.Cockpit)
            ck.kit = kit
            ck.E = kit.E.copy()
            ck.pitch = .08
            ck.floor_y = .19
            ck.roof_y = 1.57
            ck.spec = dict(gauges=[('speed',235,335,54)])
            ck.info, ck.parts = {}, []
            ck.paint, ck.accent = np.array([170.,50.,90.]), np.array([180.,166.,74.])
            ck.trim, ck.head = np.array([43.,51.,45.]), np.array([96.,102.,118.])
            ck.wall = kit.ck.wall
            kit.dials = {
                name: dict(centre=kit.E+(dx, -.27, -.68), up=np.array([0.,1.,0.]),
                           right=np.array([-1.,0.,0.]), radius=.085)
                for name,dx in (('speed',.12), ('rpm',-.12))
            }
            kit.lamps = []
            if not single:
                lamp = c3.Mesh()
                lamp.vert(kit.E+(0.,-.405,-.69), (0.,0.,1.), ck.head)
                kit.lamps.append(('display', cabin.dash3d.LAMP_GEAR, 0, 1., lamp))
                lamp = c3.Mesh()
                lamp.vert(kit.E+(.06,-.17,-.70), (0.,0.,1.), ck.head)
                kit.lamps.append(('warning', cabin.dash3d.LAMP_SHIFT, 0, 1., lamp))
            with mock.patch.object(cabin.dash3d.DashKit, 'build'):
                kit.build()
            ck.build_wheel_and_driver()
            self.check_instruments(ck, kit)
            self.assertEqual(ck.wheel['C'][0], ck.E[0])
            self.assertEqual(ck.arms['H'][0], ck.E[0])
            shoulders = np.array([ck.arms['shoulder_l'], ck.arms['shoulder_r']])
            wrists = np.array([ck.arms['wrist_l'], ck.arms['wrist_r']])
            for lean in np.linspace(-.08,.08,5):
                origin = (shoulders - ck.arms['H']) @ c3.rot_axis((0,0,1),lean) + ck.arms['H']
                for angle in np.linspace(-2.4,2.4,65):
                    hand = wrists @ c3.rot_axis(ck.wheel['axis'], angle) + ck.wheel['C']
                    reach = np.linalg.norm(hand-origin,axis=1)
                    self.assertLessEqual(reach.max(), ck.arms['L1'] + ck.arms['L2'] - .005)

    @unittest.skipUnless(os.environ.get('TSE_S1_FITTED_SCRM') and os.environ.get('TSE_S1_EXTRACT')
                         and os.environ.get('TSE_S1_FITTED_SLOT'), 'Opt into one local fitted MAP1 body')
    def test_local_cabin(self):
        slot = int(os.environ['TSE_S1_FITTED_SLOT'])
        extract = Path(os.environ['TSE_S1_EXTRACT'])
        scene = c3.read_scrm(os.environ['TSE_S1_FITTED_SCRM'])
        name = next(p['name'] for p in scene['parts'] if p['kind'] == 1 and p['owner'] == slot)
        car = c3.Car(scene, slot, c3.model_pivots(extract, 'MAP1', name))
        self.assertTrue(cabin.matches_body(car))
        spec = c3.CARS[slot]
        art = c3.Art(extract, slot, c3.load_palette(extract/'MAP1H/MAP1.COL'), spec)
        ck = c3.Cockpit(car, art, dict(spec, gauges=art.gauges), c3.Atlas())
        ck.build()
        kit = ck.kit
        self.assertIsInstance(kit, cabin.FittedCabin)
        self.check_instruments(ck, kit)
        np.testing.assert_array_equal(ck.E, [spec['seat_x'], *spec['eye']])
        self.assertEqual(len(kit.info['seat_centres']), 1 if kit.single else 2)
        self.assertAlmostEqual(ck.wheel['C'][0], spec['seat_x'])
        self.assertLessEqual(ck.info['wheel_reach']['max_distance'], ck.info['wheel_reach']['arm_length']-.006)
        self.assertEqual(len(kit.info['vents']), len(kit.spec.get('vents', [])))
        self.assertTrue({g[0] for g in art.gauges}.issubset(kit.dials))
        for name, kind, mesh, params in ck.parts:
            self.assertTrue(np.all(np.isfinite(mesh.P)), name)
            np.testing.assert_allclose(np.linalg.norm(mesh.N, axis=1), 1., atol=1e-5, err_msg=name)
            self.assertGreaterEqual(np.min(mesh.T), 0)
            self.assertLess(np.max(mesh.T), len(mesh.P))
        static = ck.parts[0][2]
        triangles = np.asarray(static.P)[np.asarray(static.T)]
        road = np.array([[-.1,0.,-1.], [0.,0.,-1.], [.1,0.,-1.]])
        hits, _ = c3.ray_tris(ck.E, road, triangles)
        self.assertTrue(np.isinf(hits).all())
        start = ck.info['dash_tris'] + ck.info['shell_tris']
        lo, hi = kit.info['ranges']['details']
        controls = triangles[lo:hi].reshape(-1, 3)
        for a,b in kit.info['door_tris']:
            door = triangles[start+a:start+b]
            side = np.sign(door[0,0,0])
            delta = controls - ck.E
            slope = side*delta[:,0] / -delta[:,2]
            possible = slope * (ck.E[2] - door[:,:,2].min()) >= (door[:,:,0]*side).min() - ck.E[0]*side
            rays = np.unique(delta[possible], axis=0)
            for i in range(0, len(rays), 64):
                hits, _ = c3.ray_tris(ck.E, rays[i:i+64], door)
                self.assertTrue(np.all(hits > 1.), 'Door obstructs a control')


if __name__ == '__main__':
    unittest.main()
