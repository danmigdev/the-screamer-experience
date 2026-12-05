"""Asset-free regressions for the dash's shape measured on a cockpit picture (tools/dash3d.py measure_cluster,
measure_bands, measure_canopy, with_shape: round 2's instrument cluster, the dash's lip and bands and the canopy, read
by tools/cockpit3d.py). Every picture here is invented: a dash, a hood, dials, bands and struts drawn with the Python
Imaging Library on a 640 x 480 canvas (square pixels) and squeezed to the cockpit picture's 640 x 400; no value comes
from the game's files."""
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image, ImageDraw

import cockpit3d as c3
import dash3d
from test_cockpit_hood import GAUGES, TOP, picture, square

HOOD = (150, 240, 490, 60)


def outline_distance(cluster, hood, level):
    """Distances (stretched pixels) of the measured outline's points above `level` to the drawn hood."""
    x0, y0, x1, r = hood
    pts = [p for p in cluster["outline"] if p[1] <= level]
    return dash3d.rounded_rect_distance([p[0] for p in pts], [p[1] for p in pts], (x0, y0, x1, 400 + 60, r))


class MeasureClusterTests(unittest.TestCase):
    def test_hood_outline_closure_and_centre(self):
        rgb, mask = picture(hood=HOOD)
        cl = dash3d.measure_cluster(rgb, mask, GAUGES)
        self.assertFalse(cl["brow"])
        d = outline_distance(cl, HOOD, 320.0)
        self.assertGreater(len(d), 20)
        self.assertTrue(np.all(d <= 1.5) and np.all(d >= -4.0 - 1.5))  # on the rim, 4 pixels wide
        (xl, yl), (xr, yr) = cl["outline"][0], cl["outline"][-1]
        self.assertEqual((yl, yr), (400 + dash3d.OUTLINE_BELOW, 400 + dash3d.OUTLINE_BELOW))
        self.assertTrue(140 <= xl <= 156 and 484 <= xr <= 500)  # the sides run on below the picture
        self.assertEqual(cl["closure"], [(xr, 400.0 + dash3d.CLOSURE_BELOW), (xl, 400.0 + dash3d.CLOSURE_BELOW)])
        self.assertEqual(cl["centre"], (320.0, 320.0))
        x0, y0, x1, bottom = cl["extent"]
        self.assertTrue(146 <= x0 <= 156 and 238 <= y0 <= 246 and 484 <= x1 <= 494 and bottom == 399)
        self.assertEqual(cl["lip_skip"], [])  # the hood stays well below the dash's silhouette

    def test_a_hood_on_the_silhouette_skips_the_lip_over_its_width(self):
        rgb, mask = picture(hood=(150, TOP - 10, 490, 60))
        cl = dash3d.measure_cluster(rgb, mask, GAUGES)
        self.assertEqual(len(cl["lip_skip"]), 1)
        a, b = cl["lip_skip"][0]
        self.assertTrue(140 <= a <= 156 and 484 <= b <= 500)

    def test_vents_beside_the_hood_are_not_followed(self):
        clean = dash3d.measure_cluster(*picture(hood=HOOD), GAUGES)

        def vents(draw):  # dark slatted vents touching the hood's sides around the dials' centres
            for left, right in ((40, 150), (490, 600)):
                draw.rectangle([left, square(290), right, square(345)], fill=(10, 10, 12))
                for k in range(6):
                    y = square(296 + 8 * k)
                    draw.line([left + 4, y, right - 4, y], fill=(190, 190, 196), width=2)

        cl = dash3d.measure_cluster(*picture(hood=HOOD, extras=(vents,)), GAUGES)
        for a, b in ((clean["outline"][0], cl["outline"][0]), (clean["outline"][-1], cl["outline"][-1])):
            self.assertAlmostEqual(a[0], b[0], delta=6.0)

    def test_a_brow_across_the_dash_gives_the_panel_under_it(self):
        def panel(draw):  # the instrument panel under the brow, darker than the brow
            draw.rounded_rectangle([170, square(268), 470, 520], radius=40, fill=(4, 4, 6))

        rgb, mask = picture(hood=(30, 236, 610, 80), rim=6, hood_colour=(70, 70, 76), extras=(panel,))
        cl = dash3d.measure_cluster(rgb, mask, GAUGES)
        self.assertTrue(cl["brow"])
        self.assertEqual(cl["lip_skip"], [])
        d = outline_distance(cl, (170, 268, 470, 40), 320.0)
        self.assertLess(float(np.median(np.abs(d))), 3.0)

    def test_no_outline_over_the_gauges(self):
        rgb, mask = picture()
        with self.assertRaises(ValueError):
            dash3d.measure_cluster(rgb, mask, [])


def banded(rows, colours, strip_top=TOP):
    """An invented picture whose left part shows horizontal bands: colours[i] from rows[i - 1] (the dash's top for
    the first) to rows[i]."""
    canvas = Image.new("RGB", (640, 480), colours[-1])
    draw = ImageDraw.Draw(canvas)
    edges = [strip_top] + list(rows) + [400]
    for (a, b), colour in zip(zip(edges[:-1], edges[1:]), colours):
        draw.rectangle([0, square(a), 639, square(b)], fill=colour)
    rgb = np.asarray(canvas.resize((640, 400), Image.BILINEAR), np.uint8)
    mask = np.zeros((400, 640), bool)
    mask[strip_top:] = True
    return rgb, mask


class MeasureBandsTests(unittest.TestCase):
    def test_band_rows(self):
        rgb, mask = banded([280, 340], [(200, 200, 204), (40, 40, 42), (190, 130, 80)])
        rows = dash3d.measure_bands(rgb, mask, 2)
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(rows[0], 280, delta=2.0)
        self.assertAlmostEqual(rows[1], 340, delta=2.0)
        self.assertAlmostEqual(dash3d.measure_bands(rgb, mask, 1)[0], 280, delta=2.0)  # the strongest boundary

    def test_shading_inside_a_band_does_not_move_it(self):
        canvas = Image.new("RGB", (640, 480))
        draw = ImageDraw.Draw(canvas)
        for y in range(int(square(TOP)), 480):  # dark plastic, then leather brightening downwards
            row = y / 1.2
            colour = (30, 30, 32) if row < 300 else (int(120 + (row - 300) * 0.8), int(80 + (row - 300) * 0.5), 50)
            draw.line([0, y, 639, y], fill=colour)
        rgb = np.asarray(canvas.resize((640, 400), Image.BILINEAR), np.uint8)
        mask = np.zeros((400, 640), bool)
        mask[TOP:] = True
        self.assertAlmostEqual(dash3d.measure_bands(rgb, mask, 1)[0], 300, delta=2.0)

    def test_no_bands_and_too_short(self):
        rgb, mask = banded([280], [(200, 200, 204), (40, 40, 42)])
        self.assertEqual(dash3d.measure_bands(rgb, mask, 0), [])
        with self.assertRaises(ValueError):
            dash3d.measure_bands(rgb, mask, 20)


class MeasureCanopyTests(unittest.TestCase):
    def test_no_struts_no_canopy(self):
        rgb, mask = picture()
        self.assertIsNone(dash3d.measure_canopy(rgb, mask, GAUGES))

    def test_struts_and_the_body_beside_the_hood(self):
        def body(draw):  # the car's light body beside the hood, below the struts
            draw.rectangle([0, square(TOP), 150, square(TOP + 30)], fill=(200, 200, 204))
            draw.rectangle([490, square(TOP), 639, square(TOP + 30)], fill=(200, 200, 204))

        def struts(draw, fill=(36, 36, 40)):  # two dark struts from the picture's top corners to the hood's corners
            draw.polygon([(0, 0), (40, 0), (170, square(TOP + 4)), (130, square(TOP + 4))], fill=fill)
            draw.polygon([(600, 0), (639, 0), (510, square(TOP + 4)), (470, square(TOP + 4))], fill=fill)

        rgb, mask = picture(hood=(150, TOP, 490, 60), extras=(body, struts))
        canvas = Image.new("L", (640, 480), 0)
        draw = ImageDraw.Draw(canvas)
        struts(draw, 255)
        mask |= np.asarray(canvas.resize((640, 400), Image.NEAREST)) > 0
        rows = dash3d.measure_canopy(rgb, mask, GAUGES)
        self.assertIsNotNone(rows)
        self.assertEqual(rows.shape, (640,))
        for x in (20, 60, 100, 560, 600):  # the body beside the hood is not dash, the dash below it is
            self.assertAlmostEqual(rows[x], TOP + 30, delta=3.0)
        for x in (250, 320, 390):  # over the hood nothing is cut
            self.assertLessEqual(rows[x], TOP)


class LayoutTests(unittest.TestCase):
    def test_no_picture_values_in_the_layouts(self):
        for model, spec in dash3d.DASH.items():
            cl = spec["cluster"]
            for key in ("outline", "closure", "centre"):
                self.assertNotIn(key, cl, model)
            self.assertIn(cl.get("panel_tex", True), (True,), model)
            for key in ("lip_skip", "band_ref_x", "lip_row_offset"):
                self.assertNotIn(key, spec, model)
            for band in spec.get("bands", []):
                self.assertEqual(len(band), 2, model)  # (material, step): the row is measured
        for model, spec in c3.CARS.items():
            self.assertNotIn("dash_top", spec, model)

    def test_with_shape(self):
        cluster = dict(outline=[(1.0, 425.0), (2.0, 300.0), (3.0, 425.0)], closure=[(3.0, 440.0), (1.0, 440.0)],
                       centre=(2.0, 330.0), lip_skip=[(1, 3)], extent=(1.0, 300.0, 3.0, 399.0), brow=False)
        spec = dict(cluster=dict(depth=0.6), bands=[("leather", 0.008), ("dark", 0.004)])
        out = dash3d.with_shape(spec, cluster, [300.0, 350.0])
        self.assertEqual(out["cluster"]["outline"], cluster["outline"])
        self.assertEqual(out["cluster"]["closure"], cluster["closure"])
        self.assertEqual(out["cluster"]["centre"], cluster["centre"])
        self.assertNotIn("panel_tex", out["cluster"])
        self.assertEqual(out["lip_skip"], [(1, 3)])
        self.assertEqual(out["bands"], [("leather", 300.0, 0.008), ("dark", 350.0, 0.004)])
        self.assertEqual(out["band_ref_x"], sum(dash3d.BAND_STRIP) / 2.0)
        textured = dash3d.with_shape(dict(spec, cluster=dict(depth=0.6, panel_tex=True)), cluster, [300.0, 350.0])
        self.assertEqual(textured["cluster"]["panel_tex"], cluster["extent"])
        self.assertEqual(spec["bands"], [("leather", 0.008), ("dark", 0.004)])  # the layout itself is unchanged

    def test_art_measures_the_layout(self):
        rgb, mask = picture(hood=HOOD)
        art = c3.Art.__new__(c3.Art)
        art.rgb, art.opaque, art.mask, art.measured_gauges, art.canopy = rgb, mask, mask, GAUGES, None
        spec = dict(cluster=dict(depth=0.6), bands=[("leather", 0.008)], dials=[])
        with mock.patch.object(c3.dash3d, "measure_bands", return_value=[300.0]) as bands:
            out = art.layout(spec, [])
            bands.assert_called_once_with(rgb, mask, 1)
        self.assertEqual(out["cluster"]["outline"], dash3d.measure_cluster(rgb, mask, GAUGES)["outline"])
        self.assertEqual(out["bands"], [("leather", 300.0, 0.008)])
        self.assertEqual({k: v for k, v in art.shape.items() if k not in ("samples", "details")},
                         dict(brow=False, lip_skip=[], bands=[300.0], canopy=False))
        # The round details are measured too (dash3d.measure_details): none on this plain hood.
        self.assertEqual(art.shape["details"], dict(lamps=0, dials=0, knobs=0, pods=0, bolts=0))
        self.assertEqual((out["lamps"], out["knobs"], out["pods"], out["bolts"], out["dials"]), ([], [], [], [], []))


if __name__ == "__main__":
    unittest.main()
