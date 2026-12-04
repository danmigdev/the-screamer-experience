"""The rules that recognise the plants (tools/vegetation3d.py, tools/trees.py) and the street lamps' original lamp posts
and stands (tools/street_lamps.py). Every mesh, texture, placement and value here is invented; no original game file
is needed."""

import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

import crowd3d
import props3d
import street_lamps
import trees
import vegetation3d
from scr3d import Object3D
from scrmap import Instance
from test_props_rules import BROWN, DARK, GREEN, GREY, WHITE, Mats, back, crowd_carpet_texture, obj, upright

U = 256  # object units per metre
DOWN = ((0, 256), (256, 256), (256, 0), (0, 0))  # texture row 0 at the top of an upright card
DUSK = 10  # a dull green: green the strongest channel, but not 8 levels above red (props3d does not call it green)


def mats():
    m = Mats()
    m.pal[3 * DUSK:3 * DUSK + 3] = (40, 48, 30)
    return m


def tree_texture():
    """A round crown on a thin trunk."""
    img = np.zeros((64, 64), np.uint8)
    r, c = np.mgrid[0:64, 0:64]
    img[(r - 20) ** 2 + (c - 32) ** 2 <= 18 ** 2] = GREEN
    img[38:, 30:34] = BROWN
    return img


def palm_texture(fronds=False, colour=GREEN):
    """A flat crown on a tall bare trunk; with fronds, a fan of thin strokes on a short trunk."""
    img = np.zeros((64, 64), np.uint8)
    if not fronds:
        r, c = np.mgrid[0:64, 0:64]
        img[((r - 14) / 10.0) ** 2 + ((c - 32) / 28.0) ** 2 <= 1.0] = colour
        img[24:, 31:33] = BROWN
        return img
    for k in range(61):
        a = math.pi * (-0.15 + 1.3 * k / 60)
        for t in range(2, 31):
            y, x = int(round(30 - 0.8 * t * math.sin(a))), int(round(32 + t * math.cos(a)))
            if 0 <= y < 64 and 0 <= x < 64:
                img[y, x] = colour
    img[30:, 28:36] = BROWN
    return img


def pine_texture(snow=False):
    """A cone on a short trunk; with snow, every third row of it white."""
    img = np.zeros((64, 64), np.uint8)
    for row in range(2, 55):
        half = int(round(28 * (row - 2) / 52.0))
        img[row, 32 - half:32 + half + 1] = WHITE if snow and row % 3 == 0 else GREEN
    img[55:, 30:34] = BROWN
    return img


def bush_texture():
    img = np.zeros((32, 64), np.uint8)
    r, c = np.mgrid[0:32, 0:64]
    img[((r - 31) / 30.0) ** 2 + ((c - 32) / 31.0) ** 2 <= 1.0] = GREEN
    return img


def cactus_texture():
    """A column with two arms bending up: the rows of the arms are mostly see-through."""
    img = np.zeros((64, 64), np.uint8)
    img[4:, 28:36] = GREEN
    img[16:40, 12:16] = GREEN
    img[16:40, 48:52] = GREEN
    img[36:40, 12:52] = GREEN
    return img


def strip_texture(top_m, width=32.0, height=16.0, colour=GREEN):
    """A row of trees as one card: per column, foliage from the bottom up to top_m(x) metres."""
    w, h = 256, 128
    img = np.zeros((h, w), np.uint8)
    for col in range(w):
        top = top_m((col + 0.5) * width / w)
        img[max(0, int(round((1.0 - top / height) * h))):, col] = colour
    return img


def crossed(mat, width, height):
    """Two upright cards crossing at their middles."""
    a = upright(-width / 2, width / 2, 0, height)
    b = ((0, 0, width / 2), (0, 0, -width / 2), (0, height, -width / 2), (0, height, width / 2))
    return obj((a, mat, DOWN), (b, mat, DOWN))


class PlantTests(unittest.TestCase):
    def setUp(self):
        props3d.Tex._cache.clear()
        self.m = mats()

    def kind(self, blocks):
        return vegetation3d.classify(blocks, self.m)

    def test_tree_palm_pine_and_bush_from_their_silhouettes(self):
        self.assertEqual(self.kind(crossed(self.m.add(tree_texture()), 6, 8)), 'tree')
        self.assertEqual(self.kind(crossed(self.m.add(palm_texture()), 6, 14)), 'palm')
        self.assertEqual(self.kind(crossed(self.m.add(palm_texture(fronds=True)), 7, 6)), 'palm')
        self.assertEqual(self.kind(crossed(self.m.add(pine_texture()), 6, 10)), 'pine')
        self.assertEqual(self.kind(crossed(self.m.add(bush_texture()), 8, 4)), 'bush')
        # trees.py grows the same objects
        self.assertEqual(trees.classify(crossed(self.m.add(tree_texture()), 6, 8), self.m), 'tree')

    def test_a_cactus_is_not_a_plant(self):
        blocks = crossed(self.m.add(cactus_texture()), 3, 8)
        self.assertIsNone(self.kind(blocks))
        self.assertEqual(props3d.classify(blocks, self.m), 'cactus')

    def test_grey_crossed_cards_are_not_a_plant(self):
        img = tree_texture()
        img[img > 0] = DARK
        self.assertIsNone(self.kind(crossed(self.m.add(img), 6, 8)))

    def test_parallel_cards_or_more_planes_are_not_a_plant(self):
        mat = self.m.add(tree_texture())
        two = obj((upright(-3, 3, 0, 8), mat, DOWN), (upright(-3, 3, 0, 8, z=2), mat, DOWN))
        self.assertIsNone(self.kind(two))
        three = obj((upright(-3, 3, 0, 8), mat, DOWN), (((0, 0, 3), (0, 0, -3), (0, 8, -3), (0, 8, 3)), mat, DOWN),
                    (((-2, 0, -2), (2, 0, 2), (2, 8, 2), (-2, 8, -2)), mat, DOWN))
        self.assertIsNone(self.kind(three))

    def test_see_through_faces_only_and_one_block(self):
        mat = self.m.add(tree_texture())
        opaque = self.m.add(tree_texture(), pattern=5)
        self.assertIsNone(self.kind(crossed(opaque, 6, 8)))
        self.assertIsNone(self.kind(crossed(mat, 6, 8) + crossed(mat, 6, 8)))

    def test_forest_strip(self):
        crowns = self.m.add(strip_texture(lambda x: 12.0 + 3.0 * abs(math.sin(x * math.pi / 5.0))))
        self.assertEqual(self.kind(obj((upright(-16, 16, 0, 16), crowns, DOWN))), 'strip')

    def test_what_is_not_a_strip(self):
        flat_top = self.m.add(strip_texture(lambda x: 14.0))
        self.assertIsNone(self.kind(obj((upright(-16, 16, 0, 16), flat_top, DOWN))))  # a picture's straight edge
        crowns = self.m.add(strip_texture(lambda x: 12.0 + 3.0 * abs(math.sin(x * math.pi / 5.0))))
        self.assertIsNone(self.kind(obj((upright(-16, 16, 0, 5), crowns, DOWN))))  # too low
        self.assertIsNone(self.kind(obj((upright(-6, 6, 0, 16), crowns, DOWN))))  # narrower than tall
        grey = self.m.add(strip_texture(lambda x: 12.0 + 3.0 * abs(math.sin(x * math.pi / 5.0)), colour=GREY))
        self.assertIsNone(self.kind(obj((upright(-16, 16, 0, 16), grey, DOWN))))  # no foliage
        lying = ((-16, 0, 0), (-16, 0, 16), (16, 0, 16), (16, 0, 0))
        self.assertIsNone(self.kind(obj((lying, crowns, DOWN))))

    def test_snow(self):
        snowy = trees.Sprite(crossed(self.m.add(pine_texture(snow=True)), 6, 10), self.m)
        plain = trees.Sprite(crossed(self.m.add(pine_texture()), 6, 10), self.m)
        self.assertTrue(trees.is_snowy(snowy))
        self.assertFalse(trees.is_snowy(plain))

    def test_strip_styles_from_the_skyline_peaks(self):
        def triangle(period, amp):
            return lambda x: 9.0 + amp * (1.0 - abs(((x / period) % 1.0) * 2.0 - 1.0))

        def style(top_m):
            blocks = obj((upright(-16, 16, 0, 16), self.m.add(strip_texture(top_m)), DOWN))
            self.assertEqual(self.kind(blocks), 'strip')
            return trees.strip_style(trees.Sprite(blocks, self.m))

        self.assertEqual(style(triangle(4.0, 4.0)), 'conifer')    # drops 3 m within 1.5 m of a top
        self.assertEqual(style(triangle(8.0, 3.2)), 'jungle')     # 1.2 m
        self.assertEqual(style(lambda x: 9.0 + math.sqrt(max(0.0, 16.0 - (x % 8.0 - 4.0) ** 2))), 'broadleaf')


def turned(o, x=0.0, y=0.0, z=0.0, angle=0):
    raw = [0] * 16
    raw[8] = -1
    return Instance(o, int(x * U), int(y * U), int(z * U), angle, tuple(raw), 1, (0, 0))


class StreetLampObjectTests(unittest.TestCase):
    def setUp(self):
        props3d.Tex._cache.clear()
        crowd3d._tex_cache.clear()
        self.m = mats()
        carpet = self.m.add(crowd_carpet_texture(), pattern=5)
        concrete = self.m.add(np.full((8, 8), GREY, np.uint8), pattern=5)
        slope = ((-12, 0, 0), (12, 0, 0), (12, 5, -10), (-12, 5, -10))
        terraces = [obj((slope, carpet)), obj((back(slope), carpet))]
        terrace = [t for t in terraces if crowd3d.carries_crowd(t, self.m, props3d.crowd_strip)]
        self.assertEqual(len(terrace), 1)  # one winding looks up
        roof = ((-14, 9, -12), (14, 9, -12), (14, 10.5, 2), (-14, 10.5, 2))
        wall = upright(-15, 15, 0, 8)
        img = np.zeros((48, 16), np.uint8)
        img[:, 6:10] = DARK
        img[2:6, 2:14] = DARK
        post = crossed(self.m.add(img), 1, 6)
        palm = crossed(self.m.add(palm_texture(colour=DUSK)), 4, 14)
        small = upright(-1, 1, 0, 2)
        self.objects = [Object3D(0, 1, [b]) for b in
                        (terrace[0], obj((roof, concrete)), obj((wall, concrete)), post, palm, obj((small, concrete)))]

    def test_lamp_posts_are_the_crossed_cards_that_are_not_plants(self):
        palm = self.objects[4].lods[0]
        self.assertEqual(props3d.classify(palm, self.m), 'lamp')  # dull green crossed cards: a post for props3d
        self.assertEqual(vegetation3d.classify(palm, self.m), 'palm')  # but a plant
        inst = [turned(3, x=50), turned(4, x=70), turned(3, x=90)]
        lamps, stands = street_lamps.original_objects(self.objects, inst, self.m)
        self.assertEqual([round(float(p[0])) for p in lamps], [50, 90])
        self.assertEqual(stands, [])

    def test_a_stand_and_its_parts(self):
        inst = [turned(0), turned(0, x=24),          # two touching terraces: one stand
                turned(1, x=12),                     # its roof, overhanging by a few metres
                turned(5, x=12, z=-4),               # a small part: too short to count
                turned(2, x=12, z=-30),              # a wall far behind it
                turned(2, x=12, z=-6, angle=300),    # a wall of another rotation over it
                turned(0, x=200)]                    # another stand, alone
        lamps, stands = street_lamps.original_objects(self.objects, inst, self.m)
        self.assertEqual(lamps, [])
        centres = [tuple(round(float(c)) for c in (lo + hi) / 2)[::2] for lo, hi, _ in stands]
        self.assertEqual(centres, [(0, -5), (24, -5), (12, -5), (200, -5)])

    def test_no_crowd_no_stand(self):
        inst = [turned(1), turned(2, z=-4)]
        self.assertEqual(street_lamps.original_objects(self.objects, inst, self.m), ([], []))


if __name__ == '__main__':
    unittest.main()
