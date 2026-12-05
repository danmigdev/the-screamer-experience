"""Asset-free regressions for the rectangular details measured on a cockpit picture (tools/dash3d.py measure_boxes:
displays and light windows as insets, vents with slats, which round 2 builds where the picture has them). Precision
comes first: what the rules do not find is not built, and they must find nothing where the picture has nothing. Every
picture here is invented: a dash, a hood, dials and details drawn with the Python Imaging Library on a 640 x 480 canvas
(square pixels) and squeezed to the cockpit picture's 640 x 400; no value comes from the game's files."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

import dash3d
from test_cockpit_hood import GAUGES, picture, square

HOOD = (150, 240, 490, 60)
NOTHING = dict(insets=[], vents=[])


def rect(draw, x0, y0, x1, y1, fill):
    """A rectangle in picture pixels (rows as the picture's)."""
    draw.rectangle([x0, square(y0), x1 - 1, square(y1) - 1], fill=fill)


def boxes(extras=(), **kw):
    rgb, mask = picture(hood=HOOD, extras=extras, **kw)
    return dash3d.measure_boxes(rgb, mask, GAUGES, dash3d.measure_cluster(rgb, mask, GAUGES))


def vent(draw, x0, y0, x1, y1, period, orient):
    """A dark vent with light slats every `period` picture pixels (rows for horizontal slats)."""
    rect(draw, x0, y0, x1, y1, (18, 18, 20))
    if orient == "h":
        for y in np.arange(y0 + period / 2, y1 - 1, period):
            draw.line([x0 + 2, square(y), x1 - 3, square(y)], fill=(150, 150, 156), width=2)
    else:
        for x in np.arange(x0 + period / 2, x1 - 1, period):
            draw.line([x, square(y0) + 2, x, square(y1) - 3], fill=(150, 150, 156), width=2)


class WindowTests(unittest.TestCase):
    def assertBox(self, box, expected, tol=1.5):
        np.testing.assert_allclose(box, expected, atol=tol)

    def test_a_display(self):
        def display(draw):
            rect(draw, 520, 300, 566, 314, (225, 40, 28))

        insets = boxes((display,))["insets"]
        self.assertEqual(len(insets), 1)
        P = insets[0]
        self.assertBox(P["box"], (520, 300, 566, 314))
        self.assertEqual(tuple(P["func"]), (dash3d.LAMP_ALWAYS, 0))
        self.assertEqual(P["emission"], dash3d.DISPLAY_EMISSION)
        self.assertNotIn("glow", P)

    def test_no_display_for_a_lamp_a_strip_of_twins_or_leather(self):
        def extras(draw):
            draw.ellipse([520 - 10, square(300) - 10, 520 + 10, square(300) + 10], fill=(225, 40, 28))  # round
            draw.rectangle([0, square(360), 120, square(400)], fill=(190, 140, 90))  # tan leather
            rect(draw, 540, 340, 570, 350, (40, 200, 90))  # a green rectangle with a twin right beside it
            rect(draw, 571, 340, 601, 350, (40, 200, 90))
            rect(draw, 540, 351, 601, 353, (40, 200, 90))  # (joined below: a ragged region)

        found = boxes((extras,))["insets"]
        self.assertTrue(all(P["box"][0] >= 530 for P in found), found)  # neither the lamp nor the leather
        self.assertLessEqual(len(found), 1)

    def test_a_light_window_between_the_dials(self):
        def window(draw):
            rect(draw, 310, 290, 331, 350, (150, 148, 132))  # clear of the dials' bezels

        insets = boxes((window,))["insets"]
        self.assertEqual(len(insets), 1)
        P = insets[0]
        self.assertBox(P["box"], (310, 290, 331, 350))
        self.assertTrue(P["glow"])
        self.assertEqual(P["glow_cut"], dash3d.WINDOW_GLOW_CUT)
        self.assertNotIn("func", P)

    def test_no_light_window_beside_the_hood_nor_a_light_disc(self):
        def extras(draw):
            rect(draw, 40, 290, 80, 340, (150, 148, 132))  # outside the cluster
            draw.ellipse([320 - 12, square(300) - 12, 320 + 12, square(300) + 12], fill=(150, 148, 132))

        self.assertEqual(boxes((extras,))["insets"], [])


class VentTests(unittest.TestCase):
    def test_horizontal_slats(self):
        def extras(draw):
            vent(draw, 20, 290, 130, 322, 6, "h")

        vents = boxes((extras,))["vents"]
        self.assertEqual(len(vents), 1)
        v = vents[0]
        self.assertEqual((v["kind"], v["orient"]), ("rect", "h"))
        self.assertAlmostEqual(v["slats"], 5, delta=1)
        self.assertAlmostEqual(v["c"][0], 75, delta=4)
        self.assertAlmostEqual(v["c"][1], 306, delta=3)
        self.assertTrue(v["mirror"])  # the picture's left half: mirrored to the passenger's side
        self.assertEqual((v["frame"], v["proud"]), (dash3d.VENT_FRAME, dash3d.VENT_PROUD))

    def test_vertical_slats(self):
        def extras(draw):
            vent(draw, 510, 270, 630, 304, 12, "v")

        vents = boxes((extras,))["vents"]
        self.assertEqual(len(vents), 1)
        v = vents[0]
        self.assertEqual(v["orient"], "v")
        self.assertAlmostEqual(v["slats"], 10, delta=1)
        self.assertFalse(v["mirror"])

    def test_no_vent_inside_the_cluster_on_a_checkerboard_or_a_single_bar(self):
        def extras(draw):
            vent(draw, 300, 280, 340, 310, 6, "h")  # between the dials: the cluster's
            for i in range(8):  # a checkerboard beside the hood
                for j in range(4):
                    if (i + j) % 2:
                        rect(draw, 20 + 12 * i, 290 + 8 * j, 32 + 12 * i, 298 + 8 * j, (160, 160, 164))
            rect(draw, 520, 300, 620, 304, (160, 160, 164))  # one bright bar

        self.assertEqual(boxes((extras,))["vents"], [])


class PrecisionTests(unittest.TestCase):
    def test_nothing_on_a_plain_dash(self):
        self.assertEqual(boxes(), NOTHING)

    def test_nothing_on_clutter(self):
        rng = np.random.default_rng(11)

        def clutter(draw):
            for _ in range(400):  # grain beside the hood
                x, y = rng.uniform(0, 140), rng.uniform(260, 395)
                draw.point((x, square(y)), fill=tuple(int(v) for v in rng.integers(90, 140, 3)))
            draw.text((520, square(300)), "ABC 123", fill=(230, 230, 230))
            for k in range(4):  # round knobs
                draw.ellipse([520 + 20 * k, square(350) - 6, 532 + 20 * k, square(350) + 6], fill=(200, 200, 204))

        self.assertEqual(boxes((clutter,)), NOTHING)


class LayoutTests(unittest.TestCase):
    def test_with_boxes(self):
        spec = dict(insets=[dict(box=(1, 2, 3, 4))], blocks=[])
        measured = dict(insets=[dict(dash3d.WINDOW_INSET, box=(306, 290, 334, 350), glow=True)],
                        vents=[dict(kind="rect", c=(75, 306), w=118, h=40, slats=5, orient="h")])
        out = dash3d.with_boxes(spec, measured)
        self.assertEqual(out["insets"], measured["insets"])
        self.assertEqual(out["vents"], measured["vents"])
        self.assertEqual(spec["insets"], [dict(box=(1, 2, 3, 4))])  # the layout itself is left alone

    def test_the_tables_hold_no_rectangular_details(self):
        for model, spec in dash3d.DASH.items():
            for name in ("insets", "blocks", "vents", "hoses"):
                self.assertNotIn(name, spec, (model, name))


if __name__ == "__main__":
    unittest.main()
