"""Asset-free regressions for the materials' samples measured on a cockpit picture (tools/dash3d.py sample_regions,
measure_samples, sample_boxes, with_samples: the colours and texture boxes round 2's materials take from the picture).
Every picture here is invented: a dash, a hood, dials, vents, leather, wood and bands drawn with the Python Imaging
Library on a 640 x 480 canvas (square pixels) and squeezed to the cockpit picture's 640 x 400; no value comes from the
game's files."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

import cockpit3d as c3
import dash3d
from test_cockpit_hood import GAUGES, TOP, picture, square

HOOD = (150, 240, 490, 60)


def layout(rgb, mask, **design):
    """An invented layout with its shape measured on the picture (as cockpit3d.Art.layout does)."""
    spec = dict(dict(cluster=dict(depth=0.6), bands=[]), **design)
    cluster = dash3d.measure_cluster(rgb, mask, GAUGES)
    bands = dash3d.measure_bands(rgb, mask, len(spec["bands"]))
    return dash3d.with_shape(spec, cluster, bands)


class BoxTests(unittest.TestCase):
    def test_largest_box(self):
        region = np.zeros((100, 200), bool)
        region[20:60, 30:150] = True
        region[70:80, 10:190] = True  # a thinner, wider strip: smaller area
        self.assertEqual(dash3d.largest_box(region), (30, 20, 150, 60))
        self.assertIsNone(dash3d.largest_box(np.zeros((10, 10), bool)))

    def test_sample_boxes_alternate_halves_and_never_overlap(self):
        region = np.zeros((100, 640), bool)
        region[10:50, 20:120] = True
        region[10:30, 400:600] = True
        boxes = dash3d.sample_boxes(region)
        self.assertGreaterEqual(len(boxes), 2)
        self.assertLess(boxes[0][2], 320)
        self.assertGreaterEqual(boxes[1][0], 320)
        for k, a in enumerate(boxes):
            self.assertTrue(region[a[1]:a[3], a[0]:a[2]].all())
            self.assertGreaterEqual(a[2] - a[0], dash3d.SAMPLE_MIN[0])
            self.assertGreaterEqual(a[3] - a[1], dash3d.SAMPLE_MIN[1])
            for b in boxes[k + 1:]:
                self.assertTrue(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
        tiny = np.zeros((100, 640), bool)
        tiny[10:14, 10:200] = True  # too few rows for a sample
        self.assertEqual(dash3d.sample_boxes(tiny), [])


class SampleRegionTests(unittest.TestCase):
    def test_plastic_beside_the_hood_not_its_vents(self):
        def dash(draw):  # a smooth plastic band along the dash's top, above the hood, a slatted vent in it
            draw.rectangle([0, square(TOP), 639, square(TOP + 36)], fill=(90, 90, 96))
            draw.rectangle([20, square(TOP + 8), 120, square(TOP + 34)], fill=(10, 10, 12))
            for k in range(7):
                y = square(TOP + 10 + 3.5 * k)
                draw.line([22, y, 118, y], fill=(200, 200, 205), width=2)

        rgb, mask = picture(hood=HOOD, extras=(dash,))
        spec = layout(rgb, mask)
        regions = dash3d.sample_regions(rgb, mask, GAUGES, spec)
        plastic = regions["plastic"]
        self.assertGreater(plastic.sum(), 1000)
        self.assertLess(plastic[TOP + 12:TOP + 32, 24:116].mean(), 0.15)  # hardly any of the vent
        ys, xs = np.nonzero(plastic)  # not the hood, rim included (the dash above it is the dash's own surface)
        x0, y0, x1, r = HOOD
        self.assertTrue(np.all(dash3d.rounded_rect_distance(xs + 0.5, ys + 0.5, (x0, y0, x1, 460, r)) > 0.0))
        samples = dash3d.measure_samples(rgb, mask, GAUGES, spec)
        np.testing.assert_allclose(samples["plastic"]["colour"], (90, 90, 96), atol=3)
        for x0, y0, x1, y1 in samples["plastic"]["boxes"]:  # no sample box on the vent
            self.assertTrue(x1 <= 20 or x0 >= 121 or y1 <= TOP + 8 or y0 >= TOP + 35)

    def test_panel_colour_around_the_dials(self):
        rgb, mask = picture(hood=HOOD, hood_colour=(40, 30, 26))
        samples = dash3d.measure_samples(rgb, mask, GAUGES, layout(rgb, mask))
        np.testing.assert_allclose(samples["panel"]["colour"], (40, 30, 26), atol=3)
        self.assertTrue(samples["panel"]["boxes"])

    def test_leather_wood_and_a_band_grain(self):
        def lower(draw):  # tan leather beside the hood, rows below a band
            draw.rectangle([0, square(330), 140, 479], fill=(170, 118, 76))
            draw.rectangle([500, square(330), 639, 479], fill=(170, 118, 76))

        def veneer(draw):  # a wood panel with darker grain lines around the dials
            draw.rounded_rectangle([160, square(250), 480, 479], radius=20, fill=(120, 48, 14))
            for k in range(0, 300, 7):
                draw.line([160, square(250) + k, 480, square(250) + k + 30], fill=(92, 36, 10), width=1)

        rgb, mask = picture(hood=HOOD, extras=(lower, veneer))
        spec = layout(rgb, mask, bands=[("leather", 0.008)], leather=True, wood=True, grains=["leather"])
        samples = dash3d.measure_samples(rgb, mask, GAUGES, spec)
        np.testing.assert_allclose(samples["leather"]["colour"], (170, 118, 76), atol=4)
        self.assertGreaterEqual(len(samples["leather"]["boxes"]), 2)
        self.assertTrue(samples["wood"]["boxes"])
        self.assertEqual(samples["panel"]["colour"], samples["wood"]["colour"])  # the panel is the wood
        for x0, y0, x1, y1 in samples["wood"]["boxes"]:
            self.assertTrue(158 <= x0 and x1 <= 482 and y0 >= 248)
        self.assertTrue(samples["leather"]["boxes"])
        with self.assertRaises(ValueError):
            dash3d.measure_samples(rgb, mask, GAUGES, dict(spec, grains=["not a band"]))

    def test_with_samples(self):
        samples = {"plastic": dict(colour=[1.0, 2.0, 3.0], boxes=[(0, 0, 20, 10)]),
                   "panel": dict(colour=None, boxes=[]),
                   "leather": dict(colour=[4.0, 5.0, 6.0], boxes=[(1, 1, 21, 11)]),
                   "wood": dict(colour=[7.0, 8.0, 9.0], boxes=[(2, 2, 22, 12)]),
                   "lightgrey": dict(colour=[9.0, 9.0, 9.0], boxes=[(3, 3, 23, 13)])}
        spec = dict(cluster={}, plastic_grain=True, leather=True, wood=True, grains=["lightgrey"])
        out = dash3d.with_samples(spec, samples)
        self.assertEqual(out["sample_colours"], {"plastic": (1.0, 2.0, 3.0), "leather": (4.0, 5.0, 6.0),
                                                 "wood": (7.0, 8.0, 9.0), "lightgrey": (9.0, 9.0, 9.0)})
        self.assertEqual(out["plastic_grain"], [(0, 0, 20, 10)])
        self.assertEqual(out["leather_boxes"], [(1, 1, 21, 11)])
        self.assertEqual(out["wood_boxes"], [(2, 2, 22, 12)])
        self.assertEqual(out["grains"], {"lightgrey": [(3, 3, 23, 13)]})
        plain = dash3d.with_samples(dict(cluster={}), samples)
        for key in ("plastic_grain", "leather_boxes", "wood_boxes", "grains"):
            self.assertNotIn(key, plain)


class LayoutSampleTests(unittest.TestCase):
    def test_no_sample_boxes_in_the_layouts(self):
        for model, spec in dash3d.DASH.items():
            for key in ("plastic_boxes", "panel_boxes", "leather_boxes", "rim_boxes", "wood_boxes", "sample_colours"):
                self.assertNotIn(key, spec, model)
            self.assertIn(spec.get("plastic_grain", True), (True,), model)
            self.assertIsInstance(spec.get("grains", []), list, model)

    def test_art_layout_measures_the_samples(self):
        rgb, mask = picture(hood=HOOD)
        art = c3.Art.__new__(c3.Art)
        art.rgb, art.opaque, art.mask, art.measured_gauges, art.canopy = rgb, mask, mask, GAUGES, None
        out = art.layout(dict(cluster=dict(depth=0.6), bands=[], dials=[]), [])
        self.assertIn("plastic", out["sample_colours"])
        self.assertEqual(set(art.samples), {"plastic", "panel"})


if __name__ == "__main__":
    unittest.main()
