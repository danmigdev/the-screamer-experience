"""Asset-free regressions for the round details measured on a cockpit picture (tools/dash3d.py measure_details:
lamps and their functions, a small plain dial, knobs, pods and bolts, which round 2 builds where the picture has
them). Precision comes first: what the rules do not find is not built, and they must find nothing where the picture
has nothing. Every picture here is invented: a dash, a hood, dials and details drawn with the Python Imaging Library on
a 640 x 480 canvas (square pixels) and squeezed to the cockpit picture's 640 x 400; no value comes from the game's
files."""
from pathlib import Path
import math
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

import dash3d
from test_cockpit_hood import GAUGES, picture, square

HOOD = (150, 240, 490, 60)


def disc(draw, x, y, r, fill, outline=None, width=0):
    """A round part at picture (x, y), radius r (picture columns: round on the screen)."""
    Y = square(y)
    draw.ellipse([x - r, Y - r, x + r, Y + r], fill=fill, outline=outline, width=width)


def details(extras=(), **kw):
    rgb, mask = picture(hood=HOOD, extras=extras, **kw)
    cluster = dash3d.measure_cluster(rgb, mask, GAUGES)
    return dash3d.measure_details(rgb, mask, GAUGES, cluster)


def near(a, b, tol):
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * dash3d.ASPECT_Y) <= tol


class LampTests(unittest.TestCase):
    def test_a_row_of_lamps_are_the_gear_lamps_left_to_right(self):
        xs = [190 + 40 * k for k in range(6)]

        def lamps(draw):
            for x in xs:
                disc(draw, x, 382, 11, (150, 24, 18))
                draw.rectangle([x - 2, square(382) - 6, x + 2, square(382) + 6], fill=(60, 8, 6))  # a figure

        found = details((lamps,))["lamps"]
        self.assertEqual(len(found), 6)
        for k, (L, x) in enumerate(zip(sorted(found, key=lambda L: L["c"][0]), xs)):
            self.assertTrue(near(L["c"], (x, 382), 1.5), L["c"])
            self.assertAlmostEqual(L["r"], 11.0, delta=1.5)
            self.assertEqual(tuple(L["func"]), (dash3d.LAMP_GEAR, k))
            self.assertEqual(L["emission"], dash3d.LAMP_EMISSION[dash3d.LAMP_GEAR])

    def test_other_lamps_high_beam_instruments_and_shift(self):
        def lamps(draw):
            for x, colour in ((280, (200, 140, 20)), (320, (40, 170, 90)), (360, (200, 140, 20))):
                disc(draw, x, 258, 9, colour)

        found = sorted(details((lamps,))["lamps"], key=lambda L: L["c"][0])
        self.assertEqual([tuple(L["func"]) for L in found],
                         [(dash3d.LAMP_HIGHBEAM, 0), (dash3d.LAMP_INSTRUMENT, 0), (dash3d.LAMP_SHIFT, 0)])

    def test_a_lone_coloured_disc_or_a_small_one_is_no_lamp(self):
        def extras(draw):
            disc(draw, 468, 300, 10, (40, 170, 90))   # alone in its row
            disc(draw, 300, 385, 5, (200, 30, 20))    # a pair too small for lamps
            disc(draw, 340, 385, 5, (200, 30, 20))

        self.assertEqual(details((extras,))["lamps"], [])


class SmallDialTests(unittest.TestCase):
    def test_a_plain_face_between_the_dials(self):
        def face(draw):
            disc(draw, 320, 262, 17, (36, 28, 24))  # dark brown: hardly coloured

        dials = details((face,))["dials"]
        self.assertEqual(len(dials), 1)
        d = dials[0]
        self.assertEqual(d["name"], "clock")
        self.assertTrue(near(d["c"], (320, 262), 1.5), d["c"])
        self.assertAlmostEqual(d["r"], 17.0, delta=1.5)
        self.assertEqual({k: d[k] for k in dash3d.SMALL_DIAL}, dash3d.SMALL_DIAL)

    def test_not_outside_the_cluster_nor_a_marked_face(self):
        def faces(draw):
            disc(draw, 70, 300, 17, (36, 28, 24))      # beside the hood
            disc(draw, 320, 262, 17, (36, 28, 24))     # between the dials, but with markings
            draw.line([320, square(262) - 12, 320, square(262) + 12], fill=(220, 220, 220), width=2)
            draw.line([308, square(262), 332, square(262)], fill=(220, 220, 220), width=2)

        self.assertEqual(details((faces,))["dials"], [])


class KnobTests(unittest.TestCase):
    def test_bright_caps(self):
        def knobs(draw):
            for y in (330, 352):
                disc(draw, 90, y, 9, (40, 40, 42))  # its shadow ring
                disc(draw, 90, y, 7, (205, 205, 210))

        found = details((knobs,))["knobs"]
        self.assertEqual(len(found), 2)
        for k, y in zip(sorted(found, key=lambda k: k["c"][1]), (330, 352)):
            self.assertTrue(near(k["c"], (90, y), 1.5), k["c"])
            self.assertAlmostEqual(k["r"], 7.0, delta=1.5)
            self.assertEqual(k["length"], dash3d.KNOB_LENGTH)

    def test_no_knob_on_a_square_button_or_a_dark_disc(self):
        def extras(draw):
            draw.rectangle([80, square(325), 96, square(325) + 16], fill=(205, 205, 210))
            disc(draw, 90, 360, 7, (20, 20, 22))

        self.assertEqual(details((extras,))["knobs"], [])


class PodTests(unittest.TestCase):
    def test_a_dark_floor_with_a_display(self):
        def pod(draw):
            x, y, a, b = 565, 320, 30, 20  # picture pixels: half width, half height (rows)
            draw.ellipse([x - a - 6, square(y - b) - 6, x + a + 6, square(y + b) + 6], fill=(185, 185, 190))
            draw.ellipse([x - a, square(y - b), x + a, square(y + b)], fill=(14, 14, 16))
            draw.rectangle([x - 14, square(y - 5), x + 12, square(y + 5)], fill=(230, 80, 20))

        pods = details((pod,))["pods"]
        self.assertEqual(len(pods), 1)
        p = pods[0]
        self.assertTrue(near(p["c"], (565, 320), 2.0), p["c"])
        self.assertAlmostEqual(p["w"], 60 + 2 * dash3d.POD_FRAME, delta=4.0)
        self.assertAlmostEqual(p["h"], 40 + 2 * dash3d.POD_FRAME, delta=4.0)
        self.assertEqual((p["frame"], p["proud"]), (dash3d.POD_FRAME, dash3d.POD_PROUD))

    def test_no_pod_without_a_display_or_on_the_picture_edge(self):
        def extras(draw):
            x, y, a, b = 560, 300, 30, 20  # a dark floor without a display
            draw.ellipse([x - a - 6, square(y - b) - 6, x + a + 6, square(y + b) + 6], fill=(185, 185, 190))
            draw.ellipse([x - a, square(y - b), x + a, square(y + b)], fill=(14, 14, 16))
            x = 20  # with a display, cut by the picture's edge
            draw.ellipse([x - a, square(y - b), x + a, square(y + b)], fill=(14, 14, 16))
            draw.rectangle([x - 5, square(y - 5), x + 12, square(y + 5)], fill=(230, 80, 20))

        self.assertEqual(details((extras,))["pods"], [])


class BoltTests(unittest.TestCase):
    def head(self, draw, x, y):
        disc(draw, x, y, 3, (172, 172, 178))
        draw.line([x - 2, square(y) + 2, x + 2, square(y) - 2], fill=(40, 40, 44), width=1)  # the slot

    def test_heads_on_the_panel(self):
        spots = [(190, 275), (450, 275), (180, 375), (460, 375)]  # clear of the hood's rim and the dials

        def bolts(draw):
            for x, y in spots:
                self.head(draw, x, y)

        found = details((bolts,))["bolts"]
        self.assertEqual(len(found), len(spots))
        for x, y in spots:
            self.assertTrue(any(near(b, (x, y), 1.5) for b in found), (x, y))

    def test_no_bolt_on_a_line_on_a_lamp_or_off_the_cluster(self):
        def extras(draw):
            draw.line([175, square(300), 200, square(300) + 3], fill=(200, 200, 205), width=2)  # a highlight
            for x in (190, 230, 270):  # gear lamps, a bright figure on each
                disc(draw, x, 382, 11, (150, 24, 18))
                disc(draw, x, 382, 2, (250, 240, 230))
            self.head(draw, 60, 300)  # on the dash beside the hood

        found = details((extras,))
        self.assertEqual(len(found["lamps"]), 3)
        self.assertEqual(found["bolts"], [])


class PrecisionTests(unittest.TestCase):
    def test_nothing_on_a_plain_dash(self):
        self.assertEqual(details(), dict(lamps=[], dials=[], knobs=[], pods=[], bolts=[]))

    def test_nothing_on_clutter(self):
        rng = np.random.default_rng(7)

        def clutter(draw):
            for k in range(8):  # vent slats
                draw.line([20, square(300) + 4 * k, 130, square(300) + 4 * k], fill=(30, 30, 32), width=2)
            for x in (510, 540, 570, 600):  # square switches
                draw.rectangle([x, square(330), x + 18, square(330) + 18], fill=(210, 210, 214))
            draw.text((530, square(380)), "ABC 123", fill=(230, 230, 230))
            for _ in range(300):  # grain on the hood's panel
                x, y = rng.uniform(160, 480), rng.uniform(250, 300)
                draw.point((x, square(y)), fill=tuple(int(v) for v in rng.integers(18, 34, 3)))

        self.assertEqual(details((clutter,)), dict(lamps=[], dials=[], knobs=[], pods=[], bolts=[]))


class LayoutTests(unittest.TestCase):
    def test_with_details(self):
        spec = dict(dials=[dict(name="speed", c=(250, 320), r=50)], bolts=[(1, 2)])
        measured = dict(lamps=[dict(c=(1, 2), r=9, func=(dash3d.LAMP_SHIFT, 0), name="shift", emission=2.4)],
                        dials=[dict(dash3d.SMALL_DIAL, name="clock", c=(320, 262), r=17)],
                        knobs=[], pods=[], bolts=[(178.5, 262.5)])
        out = dash3d.with_details(spec, measured)
        self.assertEqual([d["name"] for d in out["dials"]], ["speed", "clock"])
        self.assertEqual(out["bolts"], [(178.5, 262.5)])
        self.assertEqual(out["lamps"], measured["lamps"])
        self.assertEqual(spec["bolts"], [(1, 2)])  # the layout itself is left alone

    def test_the_tables_hold_no_round_details(self):
        for model, spec in dash3d.DASH.items():
            for name in ("lamps", "knobs", "pods", "bolts"):
                self.assertNotIn(name, spec, (model, name))
            for d in spec.get("dials", []):
                self.assertIn(d["name"], dash3d.GAUGE_KINDS, model)
                self.assertNotIn("c", d)


if __name__ == "__main__":
    unittest.main()
