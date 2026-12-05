"""Asset-free regressions for the instrument hood measured on a cockpit picture (tools/dash3d.py measure_hood and
fit_binnacle: round 1's binnacle, read by tools/cockpit3d.py). Every picture here is invented: a dash, a hood and dials
drawn with the Python Imaging Library on a 640 x 480 canvas (square pixels, as the screen shows the picture) and
squeezed to the cockpit picture's 640 x 400; no value comes from the game's files."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image, ImageDraw

import cockpit3d as c3
import dash3d

DASH, HOOD, RIM, FACE, BEZEL = (112, 112, 118), (22, 22, 24), (176, 176, 182), (8, 8, 10), (150, 150, 156)
TOP = 200  # the invented dash's silhouette (picture row): transparent above
GAUGES = [dict(centre=(250.0, 320.0), radius=50.0), dict(centre=(390.0, 320.0), radius=50.0)]


def square(y):
    """Picture row -> row of the square canvas."""
    return y * dash3d.ASPECT_Y


def picture(hood=(150, 240, 490, 60), rim=4, hood_colour=HOOD, dash_colour=DASH, gauges=GAUGES, extras=()):
    """The cockpit picture (rgb (400, 640, 3), mask) of an invented dash: a hood (x0, y0, x1, corner radius; picture
    pixels, the corner in columns as on the screen) running below the picture, its rim `rim` pixels wide (0: none),
    the dials inside it; `extras` draw on the square canvas after the hood, before the dials."""
    canvas = Image.new("RGB", (640, 480), dash_colour)
    draw = ImageDraw.Draw(canvas)
    if hood is not None:
        x0, y0, x1, r = hood
        if rim:
            draw.rounded_rectangle([x0, square(y0), x1 - 1, 480 + r], radius=r, fill=RIM)
        draw.rounded_rectangle([x0 + rim, square(y0) + rim, x1 - 1 - rim, 480 + r], radius=max(r - rim, 0),
                               fill=hood_colour)
    for extra in extras:
        extra(draw)
    for g in gauges:
        X, Y, R = g["centre"][0], square(g["centre"][1]), g["radius"]
        draw.ellipse([X - R - 6, Y - R - 6, X + R + 6, Y + R + 6], fill=BEZEL)
        draw.ellipse([X - R, Y - R, X + R, Y + R], fill=FACE)
        for k in range(9):  # a few ticks: the dial's own edges must not pull the hood
            a = np.radians(-130 + 260 * k / 8)
            draw.line([X + 0.8 * R * np.sin(a), Y - 0.8 * R * np.cos(a), X + 0.95 * R * np.sin(a),
                       Y - 0.95 * R * np.cos(a)], fill=(230, 230, 226), width=2)
    rgb = np.asarray(canvas.resize((640, 400), Image.BILINEAR), np.uint8)
    mask = np.zeros((400, 640), bool)
    mask[TOP:] = True
    return rgb, mask


def binnacle(rgb, mask, gauges=GAUGES):
    return dash3d.fit_binnacle(dash3d.measure_hood(rgb, mask, gauges), gauges, mask.shape[0])


class MeasureHoodTests(unittest.TestCase):
    def assertOnRim(self, value, outer, inner, slack=1.5):
        """The measured side lies on the hood's rim: between its outer and inner edges."""
        lo, hi = min(outer, inner), max(outer, inner)
        self.assertGreaterEqual(value, lo - slack)
        self.assertLessEqual(value, hi + slack)

    def test_rounded_hood_with_a_rim(self):
        rgb, mask = picture()
        x0, y0, x1, y1, r = binnacle(rgb, mask)
        self.assertOnRim(x0, 150, 154)
        self.assertOnRim(x1, 490, 486)
        self.assertOnRim(y0, 240, 240 + 4 / 1.2)
        self.assertEqual(y1, 400 + dash3d.HOOD_BELOW)
        self.assertAlmostEqual(r, 58.0, delta=8.0)

    def test_outline_follows_the_hood_over_the_gauges(self):
        rgb, mask = picture()
        outline = dash3d.measure_hood(rgb, mask, GAUGES)
        self.assertGreater(len(outline), 300)
        xs = np.array([p[0] for p in outline])
        self.assertTrue(np.all(np.diff(xs) > -2.0))  # one point per ray, from the left over the top to the right
        hood = (150, 240, 490, 400 + dash3d.HOOD_BELOW, 60)
        over = [p for p in outline if p[1] < 320]
        d = dash3d.rounded_rect_distance([p[0] for p in over], [p[1] for p in over], hood)
        self.assertTrue(-4.0 - 1.5 <= np.median(d) <= 1.5)  # on the rim (4 pixels wide)

    def test_arch(self):
        # A hood whose rounded top runs down to the dials' centres (a corner as large as the rectangle allows).
        x0, y0, x1, y1, r = binnacle(*picture(hood=(140, 230, 500, 110), rim=5))
        self.assertOnRim(x0, 140, 145)
        self.assertOnRim(x1, 500, 495)
        self.assertOnRim(y0, 230, 230 + 5 / 1.2)
        self.assertAlmostEqual(r, 107.0, delta=6.0)

    def test_panel_by_colour_alone(self):
        # A wood-coloured panel on a grey dash of about the same brightness, no rim: the colour edge finds it.
        rgb, mask = picture(hood=(160, 250, 480, 30), rim=0, hood_colour=(118, 52, 18), dash_colour=(64, 64, 64))
        lum = rgb.astype(float).mean(2)
        self.assertLess(abs(lum[340, 120] - lum[340, 170]), 8.0)
        x0, y0, x1, y1, r = binnacle(rgb, mask)
        self.assertAlmostEqual(x0, 160, delta=2.0)
        self.assertAlmostEqual(x1, 480, delta=2.0)
        self.assertAlmostEqual(y0, 250, delta=2.0)
        self.assertLess(r, 45.0)

    def test_clutter_around_and_inside_does_not_move_it(self):
        clean = binnacle(*picture())

        def vents(draw):  # slatted vents beside the hood, below the dials' centres, and a seam across the dash
            for left in (20, 520):
                draw.rectangle([left, square(330), left + 100, square(385)], fill=(10, 10, 12))
                for k in range(8):
                    draw.line([left + 6 + 12 * k, square(332), left + 6 + 12 * k, square(383)], fill=(200, 200, 205),
                              width=2)
            draw.line([0, square(300), 146, square(300)], fill=(30, 30, 32), width=3)
            draw.line([494, square(300), 640, square(300)], fill=(30, 30, 32), width=3)

        def details(draw):  # bolts, lamps and a display inside the hood
            for x, y in ((180, 262), (460, 262), (170, 380), (470, 380)):
                draw.ellipse([x - 4, square(y) - 4, x + 4, square(y) + 4], fill=(200, 200, 200))
            for k in range(5):
                draw.ellipse([255 + 30 * k, square(385) - 9, 273 + 30 * k, square(385) + 9], fill=(150, 20, 15))
            draw.rectangle([290, square(255), 350, square(268)], fill=(220, 120, 30))

        cluttered = binnacle(*picture(extras=(vents, details)))
        for a, b in zip(clean, cluttered):
            self.assertAlmostEqual(a, b, delta=2.0)

    def test_the_silhouette_is_not_the_hood(self):
        # The hood's top well below the dash's silhouette (a strong edge: the picture ends there).
        rgb, mask = picture(hood=(150, 262, 490, 50))
        self.assertOnRim(binnacle(rgb, mask)[1], 262, 262 + 4 / 1.2)
        # A hood that rises to the silhouette (a pod on top of the dash): its top just under it.
        rgb, mask = picture(hood=(150, TOP - 10, 490, 60))
        self.assertLessEqual(binnacle(rgb, mask)[1], TOP + 6)

    def test_no_gauges_or_no_hood_over_them(self):
        rgb, mask = picture()
        with self.assertRaises(ValueError):
            dash3d.measure_hood(rgb, mask, [])
        low = [(x, 380.0) for x in np.linspace(100, 540, 50)]
        with self.assertRaises(ValueError):
            dash3d.fit_binnacle(low, GAUGES, 400)

    def test_rounded_rect_distance(self):
        rect = (100, 100, 300, 200, 20)
        d = dash3d.rounded_rect_distance([200, 100, 300, 200, 200, 90], [150, 150, 150, 100, 200 + 10 / 1.2, 150], rect)
        self.assertLess(d[0], 0.0)
        self.assertAlmostEqual(d[1], 0.0, places=9)
        self.assertAlmostEqual(d[2], 0.0, places=9)
        self.assertAlmostEqual(d[3], 0.0, places=9)
        self.assertAlmostEqual(d[4], 10.0, places=9)  # rows are stretched as on the screen
        self.assertAlmostEqual(d[5], 10.0, places=9)
        corner = dash3d.rounded_rect_distance(100, 100, rect)  # the corner is rounded: outside by r (sqrt 2 - 1)
        self.assertAlmostEqual(float(corner), 20 * (2 ** 0.5 - 1), places=9)


class CockpitBinnacleTests(unittest.TestCase):
    def test_no_binnacle_in_the_tables(self):
        for model, spec in c3.CARS.items():
            self.assertNotIn("binnacle", spec, model)

    def test_art_measures_round_1s_binnacle(self):
        rgb, mask = picture()
        art = c3.Art.__new__(c3.Art)
        art.rgb, art.opaque, art.measured_gauges = rgb, mask, GAUGES
        rect = art.binnacle()
        self.assertEqual(len(rect), 5)
        self.assertEqual(rect[3], c3.ART_H + dash3d.HOOD_BELOW)
        self.assertEqual(rect, binnacle(rgb, mask))


if __name__ == "__main__":
    unittest.main()
