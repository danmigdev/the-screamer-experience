"""Asset-free regressions for the gauges measured on a cockpit picture (tools/dash3d.py measure_gauges, and how
tools/cockpit3d.py builds the needles from them). Every picture here is invented: dials drawn with the Python Imaging
Library on a 640 x 480 canvas (square pixels, as the screen shows the picture) and squeezed to the cockpit picture's
640 x 400; no value comes from the game's files."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image, ImageDraw

import cockpit3d as c3
import dash3d

PANEL, FACE, MARK = (46, 46, 50), (8, 8, 10), (232, 232, 228)
# An invented 5 x 7 digit font, monospaced with one empty column between digits (a narrow 1 keeps its
# cell), drawn with rows 1.25 pixels tall.
DIGITS = {
    "0": (".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "2": (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    "3": ("####.", "....#", "...#.", "..##.", "....#", "#...#", ".###."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    "6": ("..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."),
}


def direction(angle):
    """Unit vector of an angle in degrees clockwise from 12 o'clock (screen: y down)."""
    a = math.radians(angle)
    return math.sin(a), -math.cos(a)


def draw_number(draw, x, y, text):
    """The number centred on (x, y) of the square canvas, in the invented digit font."""
    left = round(x - (6 * len(text) - 1) / 2.0)
    top = y - 7 * 1.25 / 2.0
    for k, ch in enumerate(text):
        bits = DIGITS[ch]
        for row in range(7):
            for col in range(5):
                if bits[row][col] == "#":
                    draw.rectangle([left + 6 * k + col, round(top + row * 1.25), left + 6 * k + col,
                                    round(top + (row + 1) * 1.25) - 1], fill=MARK)


def draw_dial(draw, centre, radius, zero, full, labels=None, minor=4, bezel=(150, 150, 156), arc=None, dot=True,
              numbers=True):
    """A dial on the square-pixel canvas: dark face, bright bezel ring, ticks from zero to full (degrees clockwise from
    12 o'clock), numbers at the major ticks (labels: the values; numbers=False draws the ticks only), or a coloured
    arc instead of ticks (arc: list of colours from zero to full)."""
    x, y = centre
    draw.ellipse([x - radius - 5, y - radius - 5, x + radius + 5, y + radius + 5], fill=bezel)
    draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=FACE)
    if arc:
        steps = len(arc)
        for k, colour in enumerate(arc):
            a0 = zero + (full - zero) * k / steps
            a1 = zero + (full - zero) * (k + 1) / steps
            draw.arc([x - radius + 3, y - radius + 3, x + radius - 3, y + radius - 3], a0 - 90.0, a1 - 90.0 + 0.5,
                     fill=colour, width=7)
    if labels:
        majors = len(labels) - 1
        count = majors * (minor + 1)
        for k in range(count + 1):
            dx, dy = direction(zero + (full - zero) * k / count)
            major = k % (minor + 1) == 0
            inner = radius * (0.80 if major else 0.87)
            draw.line([round(x + dx * inner), round(y + dy * inner), round(x + dx * (radius - 2)),
                       round(y + dy * (radius - 2))], fill=MARK)
        for k, value in enumerate(labels if numbers else []):
            dx, dy = direction(zero + (full - zero) * k / majors)
            draw_number(draw, x + dx * radius * 0.62, y + dy * radius * 0.62, str(value))
    if dot:
        draw.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(170, 170, 170))


def picture(*dials, extras=()):
    """The cockpit picture (rgb (400, 640, 3), mask) of the given dials: each a dict of draw_dial's arguments with the
    centre in picture pixels (X, Y); `extras` draw on the square canvas too."""
    canvas = Image.new("RGB", (640, 480), PANEL)
    draw = ImageDraw.Draw(canvas)
    for extra in extras:
        extra(draw)
    for d in dials:
        d = dict(d)
        X, Y = d.pop("centre")
        draw_dial(draw, (X, Y * 1.2), **d)
    rgb = np.asarray(canvas.resize((640, 400), Image.BILINEAR), np.uint8)
    mask = np.zeros((400, 640), bool)
    mask[150:] = True
    return rgb, mask


SPEED = dict(centre=(200.0, 300.0), radius=60, zero=-130.0, full=130.0, labels=[0, 20, 40, 60, 80, 100, 120, 140, 160])
REVS = dict(centre=(440.0, 300.0), radius=56, zero=-120.0, full=120.0, labels=[0, 1, 2, 3, 4, 5, 6, 7, 8])
ARC = dict(centre=(560.0, 330.0), radius=40, zero=-140.0, full=140.0, labels=None,
           arc=[(40, 70, 20), (60, 140, 50), (90, 200, 60), (230, 230, 80), (240, 150, 40), (220, 30, 30)])


class MeasureGaugesTests(unittest.TestCase):
    def check(self, gauge, spec, full_scale, centre=1.0, radius=1.5, angle=1.5):
        self.assertAlmostEqual(gauge["centre"][0], spec["centre"][0] + 0.5, delta=centre)
        self.assertAlmostEqual(gauge["centre"][1], spec["centre"][1] + 0.5 / 1.2, delta=centre)
        self.assertAlmostEqual(gauge["radius"], spec["radius"], delta=radius)
        self.assertAlmostEqual(gauge["zero"], spec["zero"], delta=angle)
        self.assertAlmostEqual(gauge["full"], spec["full"], delta=angle)
        self.assertEqual(gauge["full_scale"], full_scale)

    def test_speedometer_rev_counter_and_auxiliary_arc(self):
        rgb, mask = picture(SPEED, REVS, ARC)
        gauges = dash3d.measure_gauges(rgb, mask)
        self.assertEqual([g["name"] for g in gauges], ["speed", "rpm", "aux"])
        self.check(gauges[0], SPEED, 160.0)
        self.assertEqual(gauges[0]["labels"], SPEED["labels"])
        self.check(gauges[1], REVS, 8000.0)
        self.assertEqual(gauges[1]["labels"], REVS["labels"])
        # the arc's ends are its last coloured pixels (the band is 7 pixels wide, its ends cut square)
        self.check(gauges[2], ARC, 1.0, centre=1.0, radius=3.0, angle=4.0)
        self.assertEqual(gauges[2]["labels"], [])

    def test_scales_with_other_steps_and_positions(self):
        fast = dict(SPEED, centre=(300.0, 320.0), radius=66, zero=-140.0, full=140.0,
                    labels=[0, 50, 100, 150, 200, 250, 300, 350, 400])
        slow = dict(REVS, centre=(110.0, 290.0), radius=50, zero=-125.0, full=125.0, labels=[0, 2, 4, 6, 8, 10, 12])
        gauges = dash3d.measure_gauges(*picture(fast, slow))
        self.assertEqual([g["name"] for g in gauges], ["speed", "rpm"])
        self.check(gauges[0], fast, 400.0)
        self.check(gauges[1], slow, 12000.0)

    def test_round_parts_without_a_numbered_scale_or_a_coloured_arc_are_not_gauges(self):
        def parts(draw):  # a round vent with slats, and a small clock face
            draw.ellipse([20, 330, 120, 430], fill=(70, 70, 74))
            for y in range(340, 425, 7):
                draw.line([25, y, 115, y], fill=(200, 200, 200), width=2)
            draw.ellipse([530, 300, 570, 340], fill=FACE, outline=(150, 150, 156), width=3)
        bare = dict(REVS, numbers=False)  # ticks without numbers
        grey = dict(ARC, arc=[(150, 150, 150)] * 6)  # an arc, but not a coloured one
        gauges = dash3d.measure_gauges(*picture(SPEED, bare, grey, extras=[parts]))
        self.assertEqual([g["name"] for g in gauges], ["speed"])
        self.check(gauges[0], SPEED, 160.0)

    def test_a_picture_without_a_speedometer_or_with_two_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no speedometer"):
            dash3d.measure_gauges(*picture(REVS))
        with self.assertRaisesRegex(ValueError, "two dials read as the speed gauge"):
            dash3d.measure_gauges(*picture(SPEED, dict(SPEED, centre=(440.0, 300.0))))
        with self.assertRaisesRegex(ValueError, "no speedometer"):
            dash3d.measure_gauges(*picture())

    def test_a_dial_cut_by_the_picture_edge_is_not_measured(self):
        cut = dict(SPEED, centre=(30.0, 300.0))
        with self.assertRaisesRegex(ValueError, "no speedometer"):
            dash3d.measure_gauges(*picture(cut))

    def test_transparent_parts_of_the_picture_are_ignored(self):
        rgb, mask = picture(SPEED, REVS)
        mask[:, 380:] = False  # the rev counter is not part of the dashboard here
        self.assertEqual([g["name"] for g in dash3d.measure_gauges(rgb, mask)], ["speed"])


class LabelStepTests(unittest.TestCase):
    def test_the_step_is_the_one_whose_numbers_have_the_counted_digits(self):
        self.assertEqual(dash3d.label_step([1, 2, 3, 3, 3, 3, 3, 3]), 50)
        self.assertEqual(dash3d.label_step([1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2]), 1)
        self.assertEqual(dash3d.label_step([1, 2, 2, 2, 2, 3, 3, 3, 3]), 20)
        self.assertEqual(dash3d.label_step([1, 1, 1, 1, 1, 2, 2]), 2)
        self.assertEqual(dash3d.label_step([1, 3, 3, 3, 4, 4]), 250)
        # one miscounted number in eight is tolerated, the best fit must be the only best one
        self.assertEqual(dash3d.label_step([1, 2, 4, 3, 3, 3, 3, 3]), 50)
        self.assertIsNone(dash3d.label_step([1, 2, 1, 3, 1, 2]))
        self.assertIsNone(dash3d.label_step([1, 2]))

    def test_otsu_splits_two_levels(self):
        values = np.concatenate([np.full(500, 10.0), np.full(100, 200.0)])
        self.assertTrue(10.0 < dash3d.otsu(values) <= 200.0)


class LayoutTests(unittest.TestCase):
    ROWS = [("speed", 150.5, 280.25, 44.5, -118.0, 119.0, 300.0), ("rpm", 470.5, 282.0, 41.0, -111.0, 113.0, 9000.0)]

    def test_gauge_dials_take_the_measured_centre_and_radius(self):
        spec = dict(lean=0.03, dials=[dict(name="speed", bezel=3, tube=0.03), dict(name="rpm", bezel=5),
                                      dict(name="clock", c=(12, 34), r=9)])
        out = dash3d.with_gauges(spec, self.ROWS)
        self.assertEqual(out["dials"][0], dict(name="speed", bezel=3, tube=0.03, c=(150.5, 280.25), r=44.5))
        self.assertEqual(out["dials"][1], dict(name="rpm", bezel=5, c=(470.5, 282.0), r=41.0))
        self.assertEqual(out["dials"][2], dict(name="clock", c=(12, 34), r=9))
        self.assertEqual(out["lean"], 0.03)
        self.assertNotIn("c", spec["dials"][0])  # the layout itself is not changed
        with self.assertRaisesRegex(ValueError, "aux dial"):
            dash3d.with_gauges(dict(dials=[dict(name="aux")]), self.ROWS)

    def test_rows_follow_the_measurement(self):
        gauges = [dict(name="speed", centre=(1.5, 2.5), radius=40.0, zero=-120.0, full=120.0, full_scale=200.0,
                       ticks=20, labels=[0, 100, 200])]
        self.assertEqual(dash3d.gauge_rows(gauges), [("speed", 1.5, 2.5, 40.0, -120.0, 120.0, 200.0)])

    def test_layouts_carry_no_gauge_positions(self):
        for model, spec in dash3d.DASH.items():
            for d in spec.get("dials", []):
                if d["name"] in dash3d.GAUGE_KINDS:
                    self.assertFalse({"c", "r"} & set(d), (model, d["name"]))
        for model, spec in c3.CARS.items():
            self.assertNotIn("gauges", spec, model)

    def test_the_record_takes_the_full_scales_by_name(self):
        ck = object.__new__(c3.Cockpit)
        ck.spec = dict(gauges=[("rpm", 0, 0, 1, -90, 90, 7000.0), ("speed", 0, 0, 1, -90, 90, 240.0)])
        ck.wiper = None
        ck.E = np.zeros(3)
        ck.pitch = 0.0
        ck.floor_y, ck.roof_y = 0.2, 1.2
        ck.wheel = dict(C=np.zeros(3), axis=np.array([0.0, 0.0, 1.0]))
        ck.arms = dict(H=np.zeros(3), shoulder_l=np.zeros(3), shoulder_r=np.zeros(3), L1=0.3, L2=0.3,
                       wrist_l=np.zeros(3), wrist_r=np.zeros(3))
        rec = ck.record()
        fields = {}
        k = 0
        for name, n in c3.MODEL_FIELDS:
            fields[name] = rec[k:k + n]
            k += n
        self.assertEqual(fields["speed_full"], [240.0])
        self.assertEqual(fields["rpm_full"], [7000.0])
        ck.spec = dict(gauges=[("speed", 0, 0, 1, -90, 90, 240.0), ("aux", 0, 0, 1, -40, 150, 1.0)])
        rec = ck.record()
        self.assertEqual(rec[50], 10000.0)  # no rev counter: the record's default


if __name__ == "__main__":
    unittest.main()
