"""Invented picture tests including this project's #152 and #153 cases."""

from pathlib import Path
import math
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

import measured_details as md
from dash3d import measure_cluster
from test_cockpit_hood import GAUGES, picture, square

HOOD = (150, 240, 490, 60)


def disc(draw, x, y, r, fill, outline=None, width=0):
    """A round part at picture (x, y), radius r (picture columns: round on the screen)."""
    Y = square(y)
    draw.ellipse([x - r, Y - r, x + r, Y + r], fill=fill, outline=outline, width=width)


def details(extras=(), **kw):
    rgb, mask = picture(hood=HOOD, extras=extras, **kw)
    cluster = measure_cluster(rgb, mask, GAUGES)
    return md.measure_details(rgb, mask, GAUGES, cluster)


def near(a, b, tol):
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * md.ASPECT_Y) <= tol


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
            self.assertEqual(tuple(L["func"]), (md.LAMP_GEAR, k))
            self.assertEqual(L["emission"], md.LAMP_EMISSION[md.LAMP_GEAR])

    def test_other_lamps_high_beam_instruments_and_shift(self):
        def lamps(draw):
            for x, colour in ((280, (200, 140, 20)), (320, (40, 170, 90)), (360, (200, 140, 20))):
                disc(draw, x, 258, 9, colour)

        found = sorted(details((lamps,))["lamps"], key=lambda L: L["c"][0])
        self.assertEqual([tuple(L["func"]) for L in found],
                         [(md.LAMP_HIGHBEAM, 0), (md.LAMP_INSTRUMENT, 0), (md.LAMP_SHIFT, 0)])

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
        self.assertEqual({k: d[k] for k in md.SMALL_DIAL}, md.SMALL_DIAL)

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
            self.assertEqual(k["length"], md.KNOB_LENGTH)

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
        self.assertAlmostEqual(p["w"], 60 + 2 * md.POD_FRAME, delta=4.0)
        self.assertAlmostEqual(p["h"], 40 + 2 * md.POD_FRAME, delta=4.0)
        self.assertEqual((p["frame"], p["proud"]), (md.POD_FRAME, md.POD_PROUD))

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


class RoundPrecisionTests(unittest.TestCase):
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


NOTHING = dict(insets=[], vents=[])


def rect(draw, x0, y0, x1, y1, fill):
    """A rectangle in picture pixels (rows as the picture's)."""
    draw.rectangle([x0, square(y0), x1 - 1, square(y1) - 1], fill=fill)


def boxes(extras=(), **kw):
    rgb, mask = picture(hood=HOOD, extras=extras, **kw)
    return md.measure_boxes(rgb, mask, GAUGES, measure_cluster(rgb, mask, GAUGES))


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
        self.assertEqual(tuple(P["func"]), (md.LAMP_ALWAYS, 0))
        self.assertEqual(P["emission"], md.DISPLAY_EMISSION)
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
        self.assertEqual(P["glow_cut"], md.WINDOW_GLOW_CUT)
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
        self.assertEqual((v["frame"], v["proud"]), (md.VENT_FRAME, md.VENT_PROUD))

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


class WindowPrecisionTests(unittest.TestCase):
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


class EdgeTests(unittest.TestCase):
    def test_layout_preserves_gauges_and_drops_unmeasured_parts_without_mutation(self):
        rgb, mask = picture(hood=HOOD)
        art = SimpleNamespace(rgb=rgb, mask=mask, measured_gauges=GAUGES)
        spec = dict(cluster=measure_cluster(rgb, mask, GAUGES),
                    dials=[dict(name="speed"), dict(name="clock")], bolts=[(1, 2)],
                    lamps=[{}], blocks=[{}], hoses=[{}], finish="silver")
        result = md.layout(art, spec)
        self.assertEqual(spec["bolts"], [(1, 2)])
        self.assertEqual(result["finish"], "silver")
        self.assertEqual(result["dials"], [dict(name="speed")])
        for key in ("bolts", "lamps", "knobs", "insets", "blocks", "pods", "vents", "hoses"):
            self.assertEqual(result[key], [], key)

    def test_clipped_lamps_need_both_a_row_and_a_housing(self):
        rgb = np.zeros((84, 150, 3), np.uint8)
        mask = np.ones(rgb.shape[:2], bool)
        for x in (37, 61, 85):
            rgb[77:, x - 8:x + 8] = (120, 45, 28)
        self.assertEqual(md.clipped_lamps(rgb, mask, rgb.mean(axis=2)), ([], [], []))
        rgb[69:71, 10:133] = 100
        lamps, blocks, _ = md.clipped_lamps(rgb, mask, rgb.mean(axis=2))
        self.assertEqual([x["func"][0] for x in lamps], [md.LAMP_HIGHBEAM, md.LAMP_INSTRUMENT, md.LAMP_SHIFT])
        self.assertEqual(len(blocks), 1)
        mask[:, 80:] = False
        self.assertFalse(md.clipped_lamps(rgb, mask, rgb.mean(axis=2))[0])

    def test_cut_vents_need_a_pair_of_arcs(self):
        y, x = np.indices((60, 130))
        light = np.full(y.shape, 70.)
        for cx in (32, 80):
            light[np.hypot(x - cx, (y - 63) * md.ASPECT_Y) < 21] = 10
        self.assertFalse(md.clipped_vents(light, x < 55))
        vents = md.clipped_vents(light, x >= 0)
        self.assertEqual(len(vents), 2)
        for v in vents:
            self.assertEqual((v["kind"], v["slats"]), ("oval", 0))
            self.assertAlmostEqual(v["c"][1], 63, delta=2)

    def test_cross_head_and_repeated_template_match_only_existing_screws(self):
        y, x = np.indices((100, 100))
        light = np.zeros(y.shape, float)
        for cx, cy in ((30, 34), (70, 34), (30, 66)):
            light[np.isin(abs(x - cx), (1, 2)) & np.isin(abs(y - cy), (1, 2))] = 110
        heads = md.cross_heads(light, x >= 0)
        self.assertEqual(heads, [(30.5, 34.5), (70.5, 34.5), (30.5, 66.5)])
        gauge = dict(centre=(50., 50.), radius=24.)
        self.assertEqual(md.paired_bolts(light, [gauge], heads[:2]), heads)
        self.assertEqual(md.paired_bolts(light, [gauge], heads[:1]), heads[:1])

    def test_stacked_windows_need_consistent_pitch(self):
        rgb = np.zeros((110, 50, 3), np.uint8)
        mask = np.ones(rgb.shape[:2], bool)
        for start in range(10, 55, 14):
            rgb[start:start + 10, 12:32] = (16, 20, 8)
        self.assertEqual(len(md.stacked_windows(rgb, mask)), 1)
        mask[24:34] = False
        self.assertFalse(md.stacked_windows(rgb, mask))

    def test_aligned_radio_columns(self):
        sel = np.zeros((67, 120), bool)
        for start in (18, 34):
            sel[start:start + 8, 10:30] = sel[start:start + 8, 60:83] = True
        self.assertEqual(len(md.radio_rows(sel)), 2)
        sel[34:, 60:83] = False
        self.assertFalse(md.radio_rows(sel))

    def test_sleeve_tracks_the_centre_and_rejects_thin_marks(self):
        sel = np.zeros((54, 100), bool)
        sel[4:48, 9:20] = sel[4:48, 49:51] = True
        segments = md.hose_segments(sel)
        self.assertEqual(len(segments), 1)
        path, r, *_ = segments[0]
        self.assertAlmostEqual(r, 5.5, delta=1)
        self.assertGreater(path[-1][1] - path[0][1], 30)
        self.assertAlmostEqual(np.mean(path, axis=0)[0], 14.5, delta=1)


class WoodBrowTests(unittest.TestCase):
    def setUp(self):
        self.gauges = [dict(centre=(x, 95), radius=34) for x in (69, 150)]
        y, x = np.indices((128, 224))
        self.wood = y >= self.edge(x)
        # A shading step over the first gauge changes to the veneer edge.
        self.outline = [(x, self.edge(x) - (10 if x < 123 else 1)) for x in range(24, 200, 4)]

    @staticmethod
    def edge(x):
        return 52 - (x - 32) / 32

    def test_follow_the_panel_across_an_indicator_gap(self):
        self.wood[:, 92:112] = False
        self.wood[45:47, 134:139] = True  # isolated high glint
        fitted = md.wood_brow(self.wood, self.outline, list(reversed(self.gauges)))
        self.assertEqual(len(fitted), len(self.outline))
        self.assertEqual(fitted[:3], self.outline[:3])
        self.assertEqual(fitted[-3:], self.outline[-3:])
        x, y = np.asarray(fitted).T
        middle = (x > 69) & (x < 150)
        self.assertTrue(np.all(np.diff(y[middle]) < 0))
        self.assertTrue(np.all((self.edge(x[middle]) - y[middle]) > 1))
        self.assertTrue(np.all((self.edge(x[middle]) - y[middle]) < 5))

    def test_keep_a_consistent_gap(self):
        smooth = [(x, self.edge(x) - 6) for x, _ in self.outline]
        self.assertIs(md.wood_brow(self.wood, smooth, self.gauges), smooth)

    def test_require_both_shoulders_and_a_coherent_edge(self):
        self.assertIs(md.wood_brow(self.wood, self.outline, self.gauges[:1]), self.outline)
        for missing in (slice(0, 70), slice(149, None), slice(76, 146)):
            partial = self.wood.copy()
            partial[:, missing] = False
            self.assertIs(md.wood_brow(partial, self.outline, self.gauges), self.outline)
        broken = self.wood.copy()
        broken[:48, ::2] = False
        broken[40:, 1::2] = True
        self.assertIs(md.wood_brow(broken, self.outline, self.gauges), self.outline)

    def test_reject_a_fit_that_overlaps_a_bezel(self):
        close = [dict(centre=(69, 77), radius=34), self.gauges[1]]
        self.assertIs(md.wood_brow(self.wood, self.outline, close), self.outline)


if __name__ == "__main__":
    unittest.main()
