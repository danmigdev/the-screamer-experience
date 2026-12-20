"""Fit two real reflector surfaces to an invented coupe and a closed canopy."""

from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

import add_fitted_mirrors as add
import car_body
import cockpit3d as c3
import fitted_mirrors as fit
import mirror_optics
from scrm_io import VERTEX_DTYPE
from shadow_glazing import Windows
from test_repair_shadow import PIVOTS, RALLY_PIVOTS, read_mesh


def coupe(path, revision=-9., contacts=True, backlight=True):
    points, pattern = [], []

    def panel(a, b, c, d, normal, glass=False):
        if np.dot(np.cross(np.subtract(b, a), np.subtract(c, a)), normal) < 0:
            b, d = d, b
        points.extend((a, b, c, a, c, d))
        pattern.extend([c3.PATTERN_ATLAS | (c3.PATTERN_GLASS if glass else 0)] * 6)

    def cross_panel(z, y, end, top, direction, glass=False):
        panel((-1., y, z), (1., y, z), (1., top, end), (-1., top, end), direction, glass)

    cross_panel(-2.6, .94, -.98, .94, (0, 1, 0))
    cross_panel(-.98, .94, -.28, 1.56, (0, 0, -1), True)
    cross_panel(-.28, 1.56, .8, 1.56, (0, 1, 0))
    cross_panel(.8, 1.56, 1.22, 1.04, (0, 0, 1), backlight)
    cross_panel(1.22, 1.04, 2.45, .96, (0, 1, 0))
    for x in (-1., 1.):
        panel((x, .4, -2.), (x, .94, -2.), (x, 1.04, 2.), (x, .4, 2.), (x, 0, 0))
        panel((x, .94, -.98), (x, 1.56, -.28), (x, 1.56, .8), (x, 1.04, 1.22), (x, 0, 0), True)
    v = np.zeros(len(points), VERTEX_DTYPE)
    v['pos'], v['pattern'] = points, pattern
    v['tex_base'], v['tex_size'] = 7, 3
    v['uv'] = 128
    ids = np.r_[0:3, 0:len(v)].astype('<u4')
    parts = [(b'auto01', 3, len(v), 1, 1, 0., 0., 0., revision)]
    if contacts:
        parts.append((b'collision', 0, 3, 6, 1, 0., 0., 0., -9.))
    for kind in (2, 3):
        for xyz in PIVOTS.values():
            parts.append((b'wheel', 0, 3, kind, 1, *np.divide(xyz, 256), .35))
    header = struct.pack('<4s8I6f', b'SCRM', 5, len(v), len(ids), len(parts), 256, 1, 0, 0, *([0.] * 6))
    path.write_bytes(header + b''.join(car_body.PART.pack(*p) for p in parts) +
                     v.tobytes() + ids.tobytes() + bytes([122, 91, 47, 255]) * 256 + b'opaque tail')
    return Windows(v['pos'][v['pattern'] & c3.PATTERN_GLASS != 0].reshape(-1, 3, 3), (3,))


EYE = (.44, 1.21, .46)


def cockpit(eye=EYE, name=b'auto01_seat'):
    models = bytearray(512)
    struct.pack_into('<3f', models, 256, *eye)
    return (struct.pack('<4s6I', b'SCKP', 2, 2, 1, 3, 3, 0) + models +
            struct.pack('<32s4I48x', name, 1, 1, 0, 3) + bytes(3 * 48) + struct.pack('<3I', 0, 1, 2))


class MirrorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.src, self.out, self.eye = [Path(temp.name) / p for p in ('car.scrm', 'out.scrm', 'cockpit.bin')]
        self.windows = coupe(self.src)
        self.eye.write_bytes(cockpit())

    def run_fit(self, **args):
        options = dict(member='AUTO01.3DX', pivots=PIVOTS, windows=self.windows, sidecars=False)
        return add.add_mirrors(self.src, self.out, self.eye, **(options | args))

    def test_gasket_below_the_door_edge(self):
        car = c3.Car(c3.read_scrm(self.src), 1, PIVOTS)
        # The first centre fits, but its gasket would overlap the glass.
        for side in (-1, 1):
            sill = np.array((side, .992, -.98))
            mount, normal = fit.body_mount(c3, car, side, sill, .1)
            self.assertAlmostEqual(mount[0], side)
            self.assertGreater(side * normal[0], .99)
            self.assertAlmostEqual(mount[1], .937)

    def test_append_only_and_repeat(self):
        inputs = self.src.read_bytes()
        p, v, i, tail = read_mesh(self.src)
        report = self.run_fit()
        q, w, j, new_tail = read_mesh(self.out)
        self.assertEqual(self.src.read_bytes(), inputs)
        self.assertEqual((q[1:], new_tail), (p[1:], tail))
        self.assertEqual(q[0][8], -10.)
        self.assertEqual(w[:len(v)].tobytes(), v.tobytes())
        self.assertEqual(j[:len(i)].tobytes(), i.tobytes())
        np.testing.assert_array_equal(j[len(i):len(i) + len(v)], i[3:])
        faces = w[j[len(i) + len(v):]].reshape(-1, 3)
        add.check_accessories(faces)
        with self.assertRaisesRegex(ValueError, 'Reversed'):
            add.check_accessories(faces[:, ::-1])
        dyed = w[len(v):]
        dyed = dyed[(dyed['pattern'] & 255) == c3.PATTERN_ATLAS]
        self.assertGreater(len(dyed), 0)
        self.assertTrue(np.all(dyed['tex_base'] == 7))
        self.assertTrue(np.all(dyed['tex_size'] == 3))
        self.assertEqual(report['output_sha256'], add.digest(self.out))
        self.src, self.out = self.out, self.out.with_suffix('.unused')
        self.assertEqual(self.run_fit()['status'], 'already-present')
        self.assertFalse(self.out.exists())

    def test_reflection_and_sightline(self):
        left, right = self.run_fit()['exterior']
        self.assertTrue(left['driver_side'])
        self.assertFalse(right['driver_side'])
        for report in (left, right):
            centre = np.asarray(report['centre'])
            incoming = c3.nrm(centre - np.asarray(EYE, np.float32))
            outgoing = mirror_optics.reflect_direction(incoming, report['normal'])
            np.testing.assert_allclose(outgoing, c3.nrm(report['rear_target'] - centre))
            self.assertLess(outgoing[1], 0.)
            self.assertGreater(outgoing[2], 0.)

    def test_centre_uses_real_backlight(self):
        for glass in (True, False):
            coupe(self.src, backlight=glass)
            car = c3.Car(c3.read_scrm(self.src), 1, PIVOTS)
            mirror, report = fit.build_interior_mirror(c3, car, EYE)
            if glass:
                self.assertEqual(report['centre'][0], 0.)
                self.assertGreater(report['aperture_area_coverage'], 0.)
                self.assertIn(c3.PATTERN_MIRROR, mirror.PAT)
            else:
                self.assertIsNone(mirror)
                self.assertIsNone(report['centre'])

    def test_centre_seat_uses_symmetric_shoulders(self):
        self.eye.write_bytes(cockpit((0., *EYE[1:])))
        left, right = self.run_fit()['exterior']
        for key in ('centre', 'mount', 'rear_target'):
            np.testing.assert_allclose(left[key], np.multiply(right[key], (-1, 1, 1)))

    def test_detachment_ranges_leave_the_body_intact(self):
        # CarDamage::PrepareMirrors rejects mixed sides or shared body
        # corners. Exercise its input contract at exported precision.
        original, vertices, indices, _ = read_mesh(self.src)
        self.run_fit()
        parts, w, j, _ = read_mesh(self.out)
        start, count = parts[0][1:3]
        tri = j[start:start + count].reshape(-1, 3)
        tagged = w['pattern'][tri] >> 29 == 6
        self.assertTrue(np.all(tagged == tagged[:, :1]))
        body = tri[~tagged[:, 0]]
        first, length = original[0][1:3]
        np.testing.assert_array_equal(body.ravel(), indices[first:first + length])
        extra = tri[tagged[:, 0]]
        self.assertTrue(np.all(extra >= len(vertices)))
        sides = np.sign(w['pos'][extra, 0])
        self.assertTrue(np.all(sides == sides[:, :1]))
        self.assertEqual(set(sides[:, 0]), {-1, 1})
        for side in (-1, 1):
            removable = w[extra[sides[:, 0] == side]]
            car_body.closed(removable)
            materials = set(removable['pattern'][:, 0] & 255)
            self.assertTrue({c3.PATTERN_FLAT, c3.PATTERN_ATLAS, c3.PATTERN_MIRROR} <= materials)

    def test_opaque_mount_and_paint_required(self):
        car = c3.Car(c3.read_scrm(self.src), 1, PIVOTS)
        car.glass[np.abs(car.Nf[:, 0]) > .6] = True
        with self.assertRaisesRegex(ValueError, 'opaque mirror attachment'):
            fit.build_exterior_mirrors(c3, car, np.array(EYE))
        car.pattern |= np.uint32(7 << 29)
        with self.assertRaisesRegex(ValueError, 'Missing front paint'):
            fit.front_paint(c3, car)

    def test_incomplete_or_unrelated_cockpit(self):
        for data in (cockpit()[:-1], cockpit(name=b'auto00_wheel'), cockpit((np.nan, 0, 0)), cockpit((2, 1, 0))):
            self.eye.write_bytes(data)
            with self.assertRaises(ValueError):
                self.run_fit()
            self.assertFalse(self.out.exists())

    def test_body_guards(self):
        for args in (dict(member='AUTO00.3DX'), dict(pivots=RALLY_PIVOTS),
                     dict(windows=Windows(self.windows.patches[1:], self.windows.sizes))):
            with self.assertRaises(ValueError):
                self.run_fit(**args)
        for revision, contacts in ((-9., False), (-1., True), (-4., False)):
            coupe(self.src, revision, contacts)
            with self.assertRaises(ValueError):
                self.run_fit()
        self.assertFalse(self.out.exists())

    def test_body_only_preview_and_hd_pair(self):
        coupe(self.src, -1., False)
        self.src.with_name('car_hd.bin').write_bytes(b'index')
        with self.assertRaisesRegex(ValueError, 'Incomplete HD'):
            self.run_fit(sidecars=True)
        self.src.with_name('car_hd.png').write_bytes(b'pixels')
        self.assertEqual(self.run_fit(sidecars=True)['repair_revision'], -2.)
        self.assertEqual(self.out.with_name('out_hd.bin').read_bytes(), b'index')
        self.assertEqual(self.out.with_name('out_hd.png').read_bytes(), b'pixels')
        with self.assertRaises(FileExistsError):
            self.run_fit()


if __name__ == '__main__':
    unittest.main()
