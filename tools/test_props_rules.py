"""The rules that tell the see-through objects, stands and tunnel pieces apart (tools/props3d.py, tools/crowd3d.py)
and the decoder's difficulty labels (tools/physics_decode.py). Every mesh, texture, placement and value here is
invented; no original game file is needed."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

import crowd3d
import export_track
import physics_decode
import props3d
import s1_drive_data
import street_lamps
from scr3d import Face, Mesh, Object3D
from scrmap import Instance

U = 256  # object units per metre

# An invented palette: 0 is the hole of see-through materials.
GREY = 1          # mid grey
WHITE = 2         # a lamp's core
DARK = 3          # dark grey
GREEN = 4
RED = 5
BLUE = 6
YELLOW = 7
SKIN = 8
BROWN = 9
_PAL = {GREY: (128, 128, 128), WHITE: (255, 255, 255), DARK: (40, 40, 44), GREEN: (40, 160, 50), RED: (200, 30, 30),
        BLUE: (30, 60, 200), YELLOW: (230, 200, 40), SKIN: (220, 160, 120), BROWN: (90, 60, 30)}


class Mats:
    """A material table like export_track.Materials: lookup(material, colour) -> (pattern, colour, texel base, packed
    size); materials not in the table are flat colours. Textures are rows of a 256-wide atlas."""

    def __init__(self):
        self.pal = [0] * 768
        for k, rgb in _PAL.items():
            self.pal[3 * k:3 * k + 3] = rgb
        self.rows = []
        self.table = {}
        self.mlb = b''

    def add(self, img, pattern=6):
        img = np.asarray(img, np.uint8)
        h, w = img.shape
        base = len(self.rows) * 256
        for row in img:
            self.rows.append(bytes(row) + bytes(256 - w))
        self.mlb = b''.join(self.rows)
        mid = 16 * (len(self.table) + 1)
        self.table[mid] = (pattern, 0, base, (w - 1) | ((h - 1) << 16))
        return mid

    def lookup(self, material, colour):
        return self.table.get(material, (0, colour, 0, 0))


def face(mesh, corners, material, uvs=((0, 0), (256, 0), (256, 256), (0, 256))):
    """Appends a polygon (corners in metres, counter-clockwise seen from its visible side) to a mesh in progress."""
    pts = [np.array(c, float) * U for c in corners]
    first = len(mesh['v'])
    for p, uv in zip(pts, uvs):
        mesh['v'].append(tuple(int(round(x)) for x in p))
        mesh['uv'].append((uv[0], uv[1], 0))
    n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
    n = n / np.linalg.norm(n)
    # the format stores the normal pointing away from the visible side
    mesh['f'].append(Face(material, GREY, 0, list(range(first, first + len(pts))), tuple(-n * 16384), 0))


def obj(*polys):
    """An object of one block from (corners, material[, uvs]) polygons."""
    mesh = {'v': [], 'uv': [], 'f': []}
    for p in polys:
        face(mesh, *p)
    return [Mesh('blk', 0, 0x800, mesh['v'], mesh['uv'], mesh['f'])]


def upright(x0, x1, y0, y1, z=0.0):
    """An upright rectangle facing +z."""
    return ((x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z))


def back(corners):
    return tuple(reversed(corners))


def fence_texture(posts=True, gaps=True):
    img = np.zeros((16, 64), np.uint8)
    img[2:4] = GREY
    img[12:14] = GREY
    if not gaps:
        img[2:14] = GREY
    if posts:
        for c in (0, 31, 62):
            img[:, c:c + 2] = GREY
    return img


def blobs_texture():
    """Three separate blocks, like letters."""
    img = np.zeros((16, 48), np.uint8)
    for x in (2, 18, 34):
        img[3:13, x:x + 12] = RED
    return img


def figures_texture(seed=5):
    """A wide strip of colourful painted shapes."""
    rng = np.random.default_rng(seed)
    img = rng.choice([RED, BLUE, YELLOW, GREEN, SKIN], size=(12, 60)).astype(np.uint8)
    img[:3, ::5] = 0
    return img


def crowd_carpet_texture(seed=7):
    """Busy, varied colours with skin-toned patches: what crowd3d.is_crowd_texture takes for a painted crowd."""
    rng = np.random.default_rng(seed)
    img = rng.choice([RED, BLUE, YELLOW, GREEN, DARK, WHITE], size=(32, 32)).astype(np.uint8)
    img[::4, ::3] = SKIN
    img[1::4, ::3] = SKIN
    return img


def lamp_texture():
    """A dark panel with one white lamp painted in the middle."""
    img = np.full((32, 32), DARK, np.uint8)
    img[14:18, 13:19] = WHITE
    return img


class ClassifyTests(unittest.TestCase):
    def setUp(self):
        props3d.Tex._cache.clear()
        self.m = Mats()

    def kind(self, blocks):
        return props3d.classify(blocks, self.m)

    def test_fence_with_posts_at_both_ends(self):
        mat = self.m.add(fence_texture())
        self.assertEqual(self.kind(obj((upright(-8, 8, 0, 1), mat))), 'fence')

    def test_fence_rails_with_gaps_and_no_posts(self):
        mat = self.m.add(fence_texture(posts=False))
        self.assertEqual(self.kind(obj((upright(-8, 8, 0, 1), mat))), 'fence')

    def test_banner_is_not_a_fence(self):
        # one thick band along the whole length, no posts closing it: a cut-out
        mat = self.m.add(fence_texture(posts=False, gaps=False))
        self.assertEqual(self.kind(obj((upright(-8, 8, 0, 1), mat))), 'letters')

    def test_short_panel_is_not_a_fence(self):
        mat = self.m.add(fence_texture())
        self.assertEqual(self.kind(obj((upright(-2, 2, 0, 2), mat))), 'letters')

    def test_zigzag_of_low_panels_is_a_fence(self):
        mat = self.m.add(fence_texture(posts=False))
        a = ((-8, 0, 0), (0, 0, 2), (0, 1, 2), (-8, 1, 0))
        b = ((0, 0, 2), (8, 0, 0), (8, 1, 0), (0, 1, 2))
        self.assertEqual(self.kind(obj((a, mat), (b, mat))), 'fence')

    def test_solid_structure_keeps_its_faces(self):
        see = self.m.add(fence_texture())
        wall = self.m.add(np.full((8, 8), GREY, np.uint8), pattern=5)
        side = ((8, 0, 0), (8, 0, -4), (8, 4, -4), (8, 4, 0))
        self.assertIsNone(self.kind(obj((upright(-8, 8, 0, 1), see), (side, wall))))

    def test_crowd_strip_on_a_floor(self):
        strip = self.m.add(figures_texture())
        floor = ((-4, 0, 0), (-4, 0, 3), (4, 0, 3), (4, 0, 0))  # looking up, flat colour
        blocks = obj((upright(-4, 4, 0, 1), strip), (back(floor), 999))
        floor_up = obj((upright(-4, 4, 0, 1), strip), (floor, 999))
        # the floor polygon's winding decides which way it looks; one of the two looks up
        kinds = {self.kind(blocks), self.kind(floor_up)}
        self.assertIn('crowd', kinds)
        up = blocks if self.kind(blocks) == 'crowd' else floor_up
        self.assertTrue(props3d.crowd_strip(up, self.m))

    def test_strip_without_a_floor_is_not_a_crowd(self):
        strip = self.m.add(figures_texture())
        roof_a = obj((upright(-4, 4, 0, 1), strip), (((-4, 1, 0), (-4, 1, 3), (4, 1, 3), (4, 1, 0)), 999))
        roof_b = obj((upright(-4, 4, 0, 1), strip), (((4, 1, 0), (4, 1, 3), (-4, 1, 3), (-4, 1, 0)), 999))
        for blocks in (roof_a, roof_b):
            faces = props3d.object_faces(blocks, self.m)
            if any(f.vis[1] > 0.5 for f in faces if f.pattern == 0):
                continue  # this winding is a floor
            self.assertNotEqual(self.kind(blocks), 'crowd')
            self.assertFalse(props3d.crowd_strip(blocks, self.m))

    def crossed(self, colour, height):
        img = np.zeros((48, 16), np.uint8)
        img[:, 6:10] = colour
        img[30:34, 2:14] = colour
        mat = self.m.add(img)
        a = upright(-1, 1, 0, height)
        b = ((0, 0, 1), (0, 0, -1), (0, height, -1), (0, height, 1))
        return obj((a, mat), (b, mat))

    def test_crossed_cards(self):
        self.assertEqual(self.kind(self.crossed(GREEN, 6)), 'cactus')
        self.assertEqual(self.kind(self.crossed(DARK, 6)), 'lamp')

    def test_wide_crossed_cards_are_not_a_post(self):
        self.assertIsNone(self.kind(self.crossed(DARK, 3)))

    def test_board_with_its_own_back_plate_is_a_sign(self):
        front = self.m.add(np.full((24, 16), BLUE, np.uint8))
        plate = self.m.add(np.full((12, 8), GREY, np.uint8))
        b = upright(-1, 1, 0, 3)
        self.assertEqual(self.kind(obj((b, front), (back(b), plate))), 'sign')
        # the same picture on both sides is not a plate
        self.assertEqual(self.kind(obj((b, front), (back(b), front))), 'letters')

    def test_board_on_legs_is_a_sign(self):
        img = np.zeros((48, 32), np.uint8)
        img[:32] = YELLOW               # the board (texture rows grow downwards)
        img[32:, 6:9] = GREY            # two legs under it
        img[32:, 23:26] = GREY
        mat = self.m.add(img)
        uv = ((0, 256), (256, 256), (256, 0), (0, 0))
        self.assertEqual(self.kind(obj((upright(-2, 2, 0, 6), mat, uv))), 'sign')

    def test_cut_out(self):
        mat = self.m.add(blobs_texture())
        self.assertEqual(self.kind(obj((upright(-3, 3, 0, 2), mat))), 'letters')

    def test_large_cut_out_keeps_its_faces(self):
        mat = self.m.add(blobs_texture())
        self.assertIsNone(self.kind(obj((upright(-20, 20, 0, 26), mat))))  # its shapes cover 16 m of it
        # large one way only: still a cut-out
        self.assertEqual(self.kind(obj((upright(-20, 20, 0, 6), mat))), 'letters')

    def test_lying_cut_out_keeps_its_faces(self):
        mat = self.m.add(blobs_texture())
        flat = ((-3, 0, 0), (-3, 0, 2), (3, 0, 2), (3, 0, 0))
        self.assertIsNone(self.kind(obj((flat, mat))))

    def test_opaque_or_multi_block_objects_are_left(self):
        wall = self.m.add(np.full((8, 8), GREY, np.uint8), pattern=5)
        self.assertIsNone(self.kind(obj((upright(-1, 1, 0, 1), wall))))
        mat = self.m.add(fence_texture())
        two = obj((upright(-8, 8, 0, 1), mat)) + obj((upright(-8, 8, 0, 1), mat))
        self.assertIsNone(self.kind(two))


def placed(o, x=0.0, y=0.0, z=0.0, road=False):
    raw = [0] * 16
    raw[1] = 1 if road else 0
    raw[8] = -1
    return Instance(o, int(x * U), int(y * U), int(z * U), 0, tuple(raw), 0 if road else 1, (0, 0))


class SignFacesTests(unittest.TestCase):
    def setUp(self):
        props3d.Tex._cache.clear()
        self.m = Mats()

    def board(self, pattern='arrows', reverse='mirror', flip=False):
        # A strip on posts. Both sides of the sheet use the same picture at
        # the same point, so one approach sees its horizontal reflection.
        img = np.zeros((48, 144), np.uint8)
        y, x = np.indices((32, 144))
        if pattern == 'letters':
            img[:32] = WHITE
            for start in range(4, 144, 36):
                img[3:29, start:start + 5] = img[24:29, start:start + 22] = DARK
        else:
            offset = {'arrows': abs(y - 16), 'stripes': 0, 'slant': y}[pattern]
            img[:32] = np.where((x + offset) % 36 < 18, WHITE, DARK)
        img[32:, 17:20] = img[32:, 124:127] = GREY
        mat = self.m.add(img[:, ::-1] if flip else img)
        other = self.m.add(np.where(img, GREY, 0)) if reverse == 'plate' else mat
        faces = []
        for left, right in ((-6, 0), (0, 6)):
            rect = upright(left, right, 0, 4)
            uv = tuple((128 - x * 128 / 6, 256 - y * 64) for x, y, _ in rect)
            faces.append((rect, mat, uv))
            if not reverse:
                continue
            rear = back(uv)
            if reverse == 'readable':
                rear = tuple((256 - u, v) for u, v in rear)
            elif reverse == 'offset':
                rear = tuple((u * 0.9, v) for u, v in rear)
            faces.append((back(rect), other, rear))
        blocks = obj(*faces)
        self.assertEqual(props3d.classify(blocks, self.m), 'sign')
        polys = props3d.build_sign(blocks, self.m)
        self.assertTrue(polys)
        # Only the panels span the picture. The cap and rim sample a single texel.
        panels = [(np.array(p), np.array(u), m) for p, u, m, *_ in polys if np.ptp(np.array(u)[:, 0]) > 100]
        # Only the round posts have smooth per-vertex normals.
        legs = [q for poly in polys if len(poly) == 6 for q in poly[0]]
        self.assertTrue(legs)
        return panels, np.array(legs)

    def test_chevrons_keep_both_mappings_and_end_posts_under_the_board(self):
        baseline, posts = self.board('stripes')
        for flip in (False, True):
            with self.subTest(flip=flip):
                panels, legs = self.board(flip=flip)
                self.assertEqual(len(panels), 4)
                self.assertEqual(len({mat for _, _, mat in panels}), 1)
                for points, uv, _ in panels:
                    np.testing.assert_allclose(uv[:, 0], 128 - points[:, 0] / 12, atol=1e-6)
                    np.testing.assert_allclose(uv[:, 1], 256 - points[:, 1] / 4, atol=1e-6)
                depths = sorted(points[0, 2] for points, _, _ in panels)
                front = baseline[0][0][0, 2]
                np.testing.assert_allclose(depths, [-front, -front, front, front])
                # The driving model measures lateral room against these posts.
                np.testing.assert_allclose(legs[:, [0, 2]], posts[:, [0, 2]])
                self.assertAlmostEqual(legs[:, 1].max(), min(p[:, 1].min() for p, _, _ in panels))

    def test_mirrored_text_stripes_and_unmatched_backs_keep_a_neutral_cap(self):
        for pattern, reverse in (('letters', 'mirror'), ('stripes', 'mirror'), ('slant', 'mirror'),
                                 ('arrows', None), ('arrows', 'offset')):
            with self.subTest(pattern=pattern, reverse=reverse):
                panels, _ = self.board(pattern, reverse)
                self.assertEqual(len(panels), 2)

    def test_readable_backs_and_distinct_plates_keep_their_own_picture(self):
        for reverse in ('readable', 'plate'):
            with self.subTest(reverse=reverse):
                panels, _ = self.board(reverse=reverse)
                self.assertEqual(len(panels), 4)
                self.assertEqual(len({mat for _, _, mat in panels}), 1 if reverse == 'readable' else 2)


class TunnelTests(unittest.TestCase):
    def setUp(self):
        props3d.Tex._cache.clear()
        props3d._fixture_cache.clear()
        self.m = Mats()
        lamp = self.m.add(lamp_texture(), pattern=5)
        lamp_alpha = self.m.add(lamp_texture(), pattern=6)
        paving = self.m.add(np.full((8, 8), GREY, np.uint8), pattern=5)
        road = ((-8, 0, -8), (-8, 0, 8), (8, 0, 8), (8, 0, -8))
        ceiling = ((-4, 5, -8), (4, 5, -8), (4, 5, 8), (-4, 5, 8))
        wall = ((3.5, 0, -2), (3.5, 0, 2), (3.5, 4.8, 2), (3.5, 4.8, -2))  # looking towards -x, under the ceiling
        self.objects = [Object3D(0, 1, [obj((road, paving))])]
        for poly, mat in ((ceiling, lamp), (ceiling, lamp), (wall, lamp), (wall, lamp), (wall, lamp_alpha)):
            self.objects.append(Object3D(0, 1, [obj((poly, mat))]))
        # 0 road; 1 a ceiling over the road; 2 the same ceiling far from any road; 3 a wall under the ceiling;
        # 4 the same wall in the open; 5 a see-through wall under the ceiling
        self.inst = [placed(0, road=True), placed(1), placed(2, x=100), placed(3), placed(4, x=200), placed(5, z=4)]
        for o in (1, 3):
            self.assertTrue(props3d.lamp_spots(self.objects[o].lods[0], self.m))

    def test_lamps_under_a_roof_over_the_road(self):
        pieces = props3d.tunnel_pieces(self.objects, self.inst, self.m)
        self.assertEqual(set(pieces), {1, 3})

    def test_one_placement_in_the_open_is_enough_to_refuse(self):
        inst = self.inst + [placed(3, x=300)]
        self.assertEqual(set(props3d.tunnel_pieces(self.objects, inst, self.m)), {1})

    def test_fixtures_only_on_tunnel_pieces(self):
        out_v, out_i = [], []
        n_fix, n_tri, lights = props3d.add_fixtures(self.objects, self.inst, self.m, out_v, out_i)
        spots = sum(len(props3d.lamp_spots(self.objects[o].lods[0], self.m)) for o in (1, 3))
        self.assertEqual(n_fix, spots)
        self.assertGreater(n_tri, 0)


class RoadsideTests(unittest.TestCase):
    def setUp(self):
        area = s1_drive_data.Area([dict(points=[(-9, -5), (9, -5), (9, 5), (-9, 5)], rough=False)])
        self.edge = street_lamps.Roadside(area, [[(-9, -5), (-9, 5)], [(9, -5), (9, 5)]], [[-1], [1]])

    def test_move_outward_on_either_side_and_clear_the_full_radius(self):
        for side in (-1, 1):
            for start in (7.5, 9.0, 9.2):
                dx, dz = self.edge.correction(side * start, 1, 0.6)
                self.assertEqual(dz, 0)
                self.assertGreater(start + side * dx, 9.6)
                self.assertIsNone(self.edge.correction(side * start + dx, 1, 0.6))
        # A distant prop beside the extension of a short segment must stay put.
        self.assertIsNone(self.edge.correction(8, 40, 0.6))

    def test_offset_origin_trunk_and_overhead_or_unrelated_objects(self):
        class Ground:
            def heights(self, x, z):
                return [0] if x < 9 * U else [U, 15 * U]

        # Crown extends far beyond the trunk and must not set the setback.
        tree = [([(0, -6 * U, 0), (U, -5 * U, 0), (10 * U, U, 0)],)]
        original = [placed(0, 8, 6), placed(0, 8, 19), placed(1, 8, 6), placed(0, -15, 6)]
        moved = export_track.roadside_placements(original, {0}, {0: (tree, True)}, Ground(), self.edge)
        scale = export_track.veg_export.placement_hash(0)[2]
        self.assertGreater(moved[0].x / U, 9 + scale)
        self.assertLess(moved[0].x / U, 11)
        self.assertAlmostEqual(moved[0].y / U - 6 * scale, 0.9, delta=1 / U)
        self.assertEqual(moved[1:], original[1:])
        self.assertEqual(original[0], placed(0, 8, 6))

    def test_knockable_spot_needs_ground_and_both_wall_checks(self):
        for side in (-1, 1):
            self.assertTrue(self.edge.reachable(8 * side, 0, 0.3))
            self.assertFalse(self.edge.reachable(8.5 * side, 0, 0.3))
            self.assertFalse(self.edge.reachable(10 * side, 0, 0.3))
            self.assertFalse(self.edge.reachable(7 * side, 20, 0.3))
        # A polygon extends past the wall. A post behind it is unreachable.
        edge = street_lamps.Roadside(self.edge.area, [[(6, -5), (6, 5)]], [[1]])
        self.assertFalse(edge.reachable(7, 0, 0.3))
        # The nearest midpoint can belong to a different segment at a corner.
        corner = street_lamps.Roadside(self.edge.area, [[(8, -1), (8, 41)], [(4, -1), (4, 1)]], [[1], [1]])
        self.assertFalse(corner.reachable(7, 0, 0.3))

    @staticmethod
    def road_and_verge(edge, material=street_lamps.GRASS, level=0.0):
        points, surfaces = [], []
        for left, right, y, kind in ((-12, -edge, level, material), (-edge, edge, 0.0, street_lamps.ASPHALT),
                                     (edge, 12, level, material)):
            a, b, c, d = (left, y, -4), (left, y, 4), (right, y, 4), (right, y, -4)
            points.extend([(a, b, c), (c, d, a)])
            surfaces.extend([kind, kind])
        n = len(points)
        return street_lamps.TrackGeo(points, [5] * n, [0] * n, [0] * n, [255] * n, surfaces)

    @staticmethod
    def straight():
        ref = street_lamps.Reference.__new__(street_lamps.Reference)
        ref.p = np.array([[0., 0., 0.]])
        ref.r = np.array([[1., 0.]])
        return ref

    def test_lamp_foot_is_just_outside_the_asphalt_on_either_verge(self):
        for edge in (4, 7):
            for material in (street_lamps.GRASS, street_lamps.DIRT):
                geo = self.road_and_verge(edge, material)
                for side in (-1, 1):
                    offset = self.edge.shoulder(geo, self.straight(), 0, side, 0.3)
                    self.assertAlmostEqual(side * offset - edge, 0.45)
                    self.assertTrue(self.edge.reachable(offset, 0, 0.3))
                    for dx in (-0.3, 0, 0.3):
                        self.assertEqual(geo.cls[geo.ground(offset + dx, 0, 0)[1]], material)

    def test_skip_flush_wall_markings_other_layers_and_narrow_verges(self):
        for geo in (self.road_and_verge(9), self.road_and_verge(8.2), self.road_and_verge(6, level=1.5),
                    self.road_and_verge(7, street_lamps.MARKING), self.road_and_verge(6, street_lamps.ASPHALT)):
            for side in (-1, 1):
                self.assertIsNone(self.edge.shoulder(geo, self.straight(), 0, side, 0.3))

    def test_no_post_behind_barrier_and_no_flood_mast_on_asphalt(self):
        planner = street_lamps.Planner.__new__(street_lamps.Planner)
        planner.geo = None
        planner.roadside = self.edge
        planner.stats = {"rejected": {}}
        self.assertIs(planner.post_ok(street_lamps.model("iron", 0, "warm"), 10, 0, 0, (-1, 0)), False)
        self.assertIs(planner._mast_ok(-8, 0, 0), False)
        self.assertEqual(sum(planner.stats["rejected"].values()), 2)

    def test_realign_only_rows_that_cross_a_wall_and_can_be_cleared(self):
        strip = [(0, 0, -16 * U), (0, 10 * U, -16 * U), (0, 10 * U, 16 * U), (0, 0, 16 * U)]
        # Choose a placement whose generated yaw is nearly a quarter turn.
        n = next(k for k in range(32) if abs(np.sin(export_track.veg_export.placement_hash(k)[1])) > 0.95)
        for x, change in ((15, True), (40, False), (8, False)):
            original = [placed(1)] * n + [placed(0, x, 3)]
            result = export_track.roadside_placements(original, set(), {}, None, self.edge, {0: strip})
            self.assertEqual(result[:-1], original[:-1])
            row = result[-1]
            self.assertEqual((row.x, row.y, row.z), (x * U, 3 * U, 0))
            self.assertEqual(row.angle != original[-1].angle, change)
            if change:
                yaw = export_track.veg_export.placement_hash(n)[1]
                turn = row.angle * 2 * np.pi / export_track.scrtrack.ANGLE_UNITS
                self.assertAlmostEqual(np.cos(yaw - turn * export_track.scrtrack.ANGLE_SIGN), 1.0, places=5)


class StandTests(unittest.TestCase):
    def setUp(self):
        props3d.Tex._cache.clear()
        crowd3d._tex_cache.clear()
        self.m = Mats()
        carpet = self.m.add(crowd_carpet_texture(), pattern=5)
        self.assertTrue(crowd3d.is_crowd_texture(crowd3d._texture(self.m, self.m.lookup(carpet, 0))[0]))
        slope_a = ((-5, 0, 0), (5, 0, 0), (5, 5, -10), (-5, 5, -10))
        slope_b = back(slope_a)
        facade = upright(-5, 5, 0, 8)
        strip = self.m.add(figures_texture())
        floor_a = ((-4, 0, 0), (-4, 0, 3), (4, 0, 3), (4, 0, 0))
        self.objects = [Object3D(0, 1, [obj((slope_a, carpet))]), Object3D(0, 1, [obj((slope_b, carpet))]),
                        Object3D(0, 1, [obj((facade, carpet))]),
                        Object3D(0, 1, [obj((upright(-4, 4, 0, 1), strip), (floor_a, 999))]),
                        Object3D(0, 1, [obj((upright(-4, 4, 0, 1), strip), (back(floor_a), 999))])]

    def stands(self, objs):
        inst = [placed(o, x=40 * k) for k, o in enumerate(objs)]
        stats = crowd3d.add_crowds(self.objects, inst, self.m, [], [], strip=props3d.crowd_strip)
        return stats['strips'], stats['terraces']

    def test_a_sloped_crowd_carpet_is_a_terrace(self):
        # one of the two windings looks up: that one is a terrace, the facade never is
        self.assertEqual(self.stands([0])[1] + self.stands([1])[1], 1)
        self.assertEqual(self.stands([2]), (0, 0))

    def test_a_strip_on_its_floor_is_a_stand(self):
        self.assertEqual(self.stands([3])[0] + self.stands([4])[0], 1)


class DecoderLabelTests(unittest.TestCase):
    MISC = '\n'.join(['SKILLS', 'f1.0 f2.0', 'f3.0 f4.0', 'f5.0 f6.0', 'END_LIST',
                      'DAMAGES', 'f0.25', 'f0.5', 'f0.75', 'END_LIST', ''])

    def test_rows_per_difficulty_in_the_files_order(self):
        misc = physics_decode.parse_misc(self.MISC)
        self.assertEqual(misc['skills'], [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]])
        self.assertEqual(misc['damages'], [0.25, 0.5, 0.75])

    def test_s1_opponents_listed_by_the_files_letter(self):
        opp = [{'max_spd': 100, 'accel': 1, 'brakes': 2, 'skill': 3, 'sband': 4}]
        data = {'units': {}, 'cars': [], 'surface_classes': [], 'tracks': [], 'misc': {},
                's1': {'tracks': {'MAP9': {'C': {'track_data': 7, 'opponents': opp}}}}}
        md = physics_decode.markdown(data)
        heading = [ln for ln in md.splitlines() if ln.startswith('## Screamer 1 opponents')]
        self.assertEqual(len(heading), 1)
        self.assertIn('MAPnA..E.DTR', heading[0])
        self.assertIn('- MAP9C: track_data 7; 1 opponents', md)


if __name__ == '__main__':
    unittest.main()
