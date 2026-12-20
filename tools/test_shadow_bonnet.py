"""Synthetic regressions for the Shadow's bonnet panels (the paired dark breaks over the front wheels); no original game
data. The car, its front tyres, its bonnet panels, their mapping, the texture tile and the dark mark painted on it are
invented. The rebuild covers the exposed liners with the panel's own mapped skin and keeps the texture as it is: the
painted mark stays where the panel's mapping puts it."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import repair_shadow as repair
from scrm_io import VERTEX_DTYPE
from shadow_bonnet import align_marking, bonnet_reference, fit_front_flanks, restore_bonnet_paint
from shadow_mesh import MATTE_TAG
from test_repair_shadow import NO_WINDOWS, PIVOTS, fixture, read_mesh

# An invented texture tile (texels) and a dark mark painted on it (its rows and columns, end excluded): artwork the
# bonnet panels show and the rebuild keeps.
W, H = 48, 24
SIZE = (W - 1) | ((H - 1) << 16)
MARK_ROWS, MARK_COLUMNS = (8, 13), (30, 37)
_yy, _xx = np.mgrid[:H, :W]
DARK = (_yy >= MARK_ROWS[0]) & (_yy < MARK_ROWS[1]) & (_xx >= MARK_COLUMNS[0]) & (_xx < MARK_COLUMNS[1])
ROWS, COLUMNS = np.nonzero(DARK)
PAINT, MARK = (205, 28, 36), (18, 12, 9)  # invented colours
# An invented car (metres, +x = left, -z = forward): the front tyres' tread centre (|x|, z), the bonnet panel over it
# and a pair of exposed dark liners on the panel (|x| from, to, z from, to), and the panel's height.
TREAD = (.80, -2.35)
PANEL = (.55, 1.05, -2.60, -2.10)
LINER = (.95, 1.02, -2.25, -2.15)


def height(x, z):
    return .80 + .25 * (z + 2.35) - .08 * (x - .80)


# The panel's spatial mapping in texels (both sides mirrored): its |x| spans the columns from a little before the
# mark to the tile's edge, its z the rows from the top to a little below the mark.
U_LOW, U_HIGH = max(0., COLUMNS.min() - 4.), W - .5
V_LOW, V_HIGH = .5, min(H - .5, ROWS.max() + 4.)
U_A = (U_HIGH - U_LOW) / (PANEL[1] - PANEL[0])
U_B = U_LOW - U_A * PANEL[0]
V_A = (V_HIGH - V_LOW) / (PANEL[3] - PANEL[2])
V_B = V_LOW - V_A * PANEL[2]


def texels(x, z):
    return U_A * x + U_B, V_A * z + V_B


# The point of the panel that shows the middle of the mark.
CENTRE_ROW, CENTRE_COLUMN = int(round(ROWS.mean())), int(round(COLUMNS.mean()))
STRIPE = ((CENTRE_COLUMN + .5 - U_B) / U_A, (CENTRE_ROW + .5 - V_B) / V_A)
LINER_MIDDLE = ((LINER[0] + LINER[1]) / 2, (LINER[2] + LINER[3]) / 2)


def treads():
    return {side: (side * TREAD[0], TREAD[1]) for side in (-1, 1)}


def surfaces():
    atlas = np.zeros((H * 256, 4), dtype=np.uint8)
    tile = np.zeros((H, W, 4), dtype=np.uint8)
    tile[:] = (*PAINT, 255)
    tile[DARK] = (*MARK, 255)
    atlas[np.arange(H)[:, None] * 256 + np.arange(W)] = tile
    faces = []
    for side in (-1, 1):
        for x0, x1, z0, z1, lift, paint, reverse in [
            (*PANEL, 0., True, False),
            (*LINER, .008, False, False),
            (*LINER, .004, False, True),
        ]:
            vertices = np.zeros(4, dtype=VERTEX_DTYPE)
            for i, (x, z) in enumerate(((x0, z0), (x0, z1), (x1, z1), (x1, z0))):
                vertices['pos'][i] = (side * x, height(x, z) + lift, z)
                u, v = texels(x, z)
                vertices['uv'][i] = (u * 256 / W, v * 256 / H)
            vertices['pattern'] = 5 if paint else MATTE_TAG
            vertices['tex_size'] = SIZE
            vertices['color'] = 0xFF000000 if paint else repair.LINER_COLOR
            for indices in ((0, 1, 2), (0, 2, 3)):
                face = vertices[list(indices)].copy()
                if (side < 0) != reverse:
                    face = face[::-1].copy()
                p = face['pos']
                n = np.cross(p[1] - p[0], p[2] - p[0])
                face['normal'] = n / np.linalg.norm(n)
                faces.append(face)
    return np.array(faces, dtype=VERTEX_DTYPE), atlas


def hit(faces, atlas, x, z):
    found = []
    for face in faces:
        p = face['pos'].astype(float)
        n = np.cross(p[1] - p[0], p[2] - p[0])
        if n[1] <= 0:
            continue
        matrix = np.column_stack((p[:, 0], p[:, 2], np.ones(3)))
        if abs(np.linalg.det(matrix)) < 1e-12:
            continue
        bary = np.linalg.solve(matrix.T, (x, z, 1.))
        if bary.min() < -1e-5:
            continue
        y = float(bary @ p[:, 1])
        if int(face['pattern'][0]) & 255 == 5:
            uv = bary @ face['uv']
            size = int(face['tex_size'][0])
            w, h = (size & 65535) + 1, (size >> 16) + 1
            tx, ty = np.clip(np.floor(uv * (w / 256, h / 256)).astype(int), (0, 0), (w - 1, h - 1))
            color = atlas[int(face['tex_base'][0]) + ty * 256 + tx, :3]
        else:
            c = int(face['color'][0])
            color = np.array((c & 255, (c >> 8) & 255, (c >> 16) & 255))
        found.append((y, color))
    return max(found, key=lambda value: value[0])


def with_front_tyres(faces):
    """The car's parts and buffers: the body (FACES, revision 2), two front tyre parts whose treads are at TREAD and a
    hub disc at each of the invented PIVOTS (the car's identity)."""
    tyres = np.zeros(6, dtype=VERTEX_DTYPE)
    tyres['pos'][:, 0] = [-.2, .2, 0., -.2, .2, 0.]
    vertices = np.concatenate((faces.reshape(-1), tyres))
    indices = np.arange(len(vertices), dtype='<u4')
    body = len(faces) * 3
    parts = [[b'auto00', 0, body, 1, 0, 0., 0., 0., -2.]]
    for k, side in enumerate((-1, 1)):
        parts.append([b'auto00_f', body + 3 * k, 3, 2, 0, side * TREAD[0], .35, TREAD[1], .35])
    for x, y, z in PIVOTS.values():
        parts.append([b'auto00_h', body, 3, 3, 0, x / 256, y / 256, z / 256, .3])
    return parts, vertices, indices


def write_scrm(path, parts, vertices, indices, atlas, tail=b'SURFtest'):
    """An SCRM v5 file of the given parts and buffers, the atlas (256 texels wide) and trailing data."""
    header = struct.pack('<4s8I6f', b'SCRM', 5, len(vertices), len(indices), len(parts), 256, len(atlas) // 256,
                         0, 0, 0., 0., 0., 0., 0., 0.)
    path.write_bytes(header + b''.join(repair.PART.pack(*p) for p in parts) + vertices.tobytes() + indices.tobytes()
                     + atlas.tobytes() + tail)


class BonnetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original, cls.atlas = surfaces()
        cls.atlas_before = cls.atlas.copy()
        cls.fixed = restore_bonnet_paint(cls.original, cls.atlas, treads())

    def test_fixture_shows_the_mark_and_the_liners(self):
        self.assertTrue(DARK.any())
        for side in (-1, 1):
            for x, z in (STRIPE, LINER_MIDDLE):
                self.assertTrue(PANEL[0] < x < PANEL[1] and PANEL[2] < z < PANEL[3])
                self.assertLess(int(hit(self.original, self.atlas, side * x, z)[1].max()), 60)
            # The liner lies over plain paint of the tile, away from the mark.
            u, v = texels(*LINER_MIDDLE)
            self.assertFalse(DARK[int(v), int(u)])

    def test_exposed_liners_become_paint_and_the_painted_mark_stays(self):
        for side in (-1, 1):
            old_y, old = hit(self.original, self.atlas, side * LINER_MIDDLE[0], LINER_MIDDLE[1])
            new_y, new = hit(self.fixed, self.atlas, side * LINER_MIDDLE[0], LINER_MIDDLE[1])
            self.assertLess(int(old.max()), 60)
            np.testing.assert_array_equal(new, PAINT)
            self.assertAlmostEqual(old_y, new_y, places=5)
            old_y, old = hit(self.original, self.atlas, side * STRIPE[0], STRIPE[1])
            new_y, new = hit(self.fixed, self.atlas, side * STRIPE[0], STRIPE[1])
            np.testing.assert_array_equal(old, MARK)
            np.testing.assert_array_equal(new, MARK)
            self.assertAlmostEqual(old_y, new_y, places=5)

    def test_rebuilt_panels_show_the_original_texture_everywhere(self):
        # At the centre of every texel the panel covers (inset from its edges), the rebuilt surface shows that texel of
        # the unchanged tile: paint around the mark, the mark itself, no outline and no blend.
        shown = set()
        for side in (-1, 1):
            for column in range(W):
                x = (column + .5 - U_B) / U_A
                if not PANEL[0] + .02 < x < PANEL[1] - .02:
                    continue
                for row in range(H):
                    z = (row + .5 - V_B) / V_A
                    if not PANEL[2] + .02 < z < PANEL[3] - .02:
                        continue
                    _, color = hit(self.fixed, self.atlas, side * x, z)
                    expected = MARK if DARK[row, column] else PAINT
                    np.testing.assert_array_equal(color, expected, (side, row, column))
                    shown.add(DARK[row, column])
        self.assertEqual(shown, {False, True})

    def test_unrelated_surface_and_atlas_are_unchanged(self):
        np.testing.assert_array_equal(self.atlas, self.atlas_before)
        for side in (-1, 1):
            old = hit(self.original, self.atlas, side * (PANEL[0] + .02), PANEL[2] + .02)
            new = hit(self.fixed, self.atlas, side * (PANEL[0] + .02), PANEL[2] + .02)
            self.assertAlmostEqual(old[0], new[0], places=5)
            np.testing.assert_array_equal(old[1], new[1])

    def test_inside_of_wheelhouse_stays_dark(self):
        p = self.fixed['pos']
        n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        inside = n[:, 1] < -.8 * np.linalg.norm(n, axis=1)
        self.assertTrue(inside.any())
        self.assertTrue(np.all(self.fixed['color'][inside] == repair.LINER_COLOR))
        self.assertTrue(np.all(self.fixed['pattern'][inside] == MATTE_TAG))

    def test_complete_panel_keeps_spatial_uv_mapping(self):
        painted = self.fixed[(self.fixed['pattern'][:, 0] & 255) == 5]
        for face in painted:
            u, v = texels(np.abs(face['pos'][:, 0]), face['pos'][:, 2])
            np.testing.assert_allclose(face['uv'], np.column_stack((u * 256 / W, v * 256 / H)), atol=2e-4)
        self.assertGreater(float(np.ptp(painted['uv'][:, :, 0])), 40)
        self.assertGreater(float(np.ptp(painted['uv'][:, :, 1])), 40)

    def test_shared_exterior_vertices_have_consistent_unit_normals(self):
        painted = self.fixed[(self.fixed['pattern'][:, 0] & 255) == 5]
        shared = {}
        for vertex in painted.reshape(-1):
            key = tuple(np.round(vertex['pos'], 5))
            normal = vertex['normal']
            self.assertAlmostEqual(float(np.linalg.norm(normal)), 1., places=5)
            if key in shared:
                np.testing.assert_allclose(normal, shared[key], atol=1e-6)
            shared[key] = normal

    def test_existing_clearance_geometry_is_preserved(self):
        def area(faces):
            p = faces['pos'].astype(float)
            return np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum() * .5
        self.assertAlmostEqual(area(self.original), area(self.fixed), places=4)
        np.testing.assert_allclose(self.original['pos'].min((0, 1)), self.fixed['pos'].min((0, 1)), atol=1e-5)
        np.testing.assert_allclose(self.original['pos'].max((0, 1)), self.fixed['pos'].max((0, 1)), atol=1e-5)
        self.assertTrue(np.isfinite(self.fixed['pos']).all())

    def test_panel_is_found_over_the_front_tyre(self):
        for side in (-1, 1):
            reference = bonnet_reference(self.original, side, (side * TREAD[0], TREAD[1]))
            self.assertIsNotNone(reference)
            self.assertEqual(int(reference[0]['pattern']) & 255, 5)
            self.assertEqual(int(reference[0]['tex_size']), SIZE)
            # The fitted plane is the panel's height.
            a, b, c = reference[1][:, 0]
            self.assertAlmostEqual(a * side * TREAD[0] + b * TREAD[1] + c, height(*TREAD), places=5)
            # No tyre, or a tyre with no panel over it: no panel.
            self.assertIsNone(bonnet_reference(self.original, side, None))
            self.assertIsNone(bonnet_reference(self.original, side, (side * (PANEL[1] + .5), TREAD[1])))
        # Without the tyres the panels are not found, and a short body is left as it is.
        np.testing.assert_array_equal(restore_bonnet_paint(self.original, self.atlas, {}), self.original)

    def test_highest_textured_face_over_the_tyre_is_the_panel(self):
        # Another upward textured face (another material) higher up over the tyre wins: the rule has no height window.
        roof = self.original[:1].copy()
        x, z = TREAD
        roof['pos'][0] = [(x - .1, 1.6, z - .1), (x - .1, 1.6, z + .1), (x + .1, 1.6, z + .1)]
        roof['uv'][0] = [(0, 0), (0, 200), (200, 200)]
        roof['tex_base'] = 4096
        reference = bonnet_reference(np.concatenate((self.original, roof)), 1, TREAD)
        self.assertEqual(int(reference[0]['tex_base']), 4096)
        self.assertEqual(int(bonnet_reference(self.original, 1, TREAD)[0]['tex_base']), 0)

    def test_repair_rebuilds_the_panels_and_keeps_the_atlas(self):
        # The whole repair on an invented car written as an SCRM: the bonnet panels over its own front tyres are
        # rebuilt (the liners covered by paint) and the atlas, the painted mark included, is written byte for byte.
        parts, vertices, indices = with_front_tyres(self.original)
        with tempfile.TemporaryDirectory() as directory:
            source, output = Path(directory) / 'car.scrm', Path(directory) / 'repaired.scrm'
            write_scrm(source, parts, vertices, indices, self.atlas)
            original = source.read_bytes()
            self.assertTrue(repair.repair(source, output, pivots=PIVOTS, windows=NO_WINDOWS))
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(sorted(p.name for p in Path(directory).iterdir()), ['car.scrm', 'repaired.scrm'])
            new_parts, new_vertices, new_indices, rest = read_mesh(output)
            self.assertEqual(rest, self.atlas.tobytes() + b'SURFtest')
            body = new_parts[0]
            self.assertEqual(body[8], repair.LEGACY_REVISION)
            faces = new_vertices[new_indices[body[1]:body[1] + body[2]]].reshape(-1, 3)
            for side in (-1, 1):
                np.testing.assert_array_equal(hit(faces, self.atlas, side * LINER_MIDDLE[0], LINER_MIDDLE[1])[1], PAINT)
                np.testing.assert_array_equal(hit(faces, self.atlas, side * STRIPE[0], STRIPE[1])[1], MARK)
            self.assertFalse(repair.repair(output, pivots=PIVOTS, windows=NO_WINDOWS))

    def test_revision_two_upgrade_does_not_rebuild_wheels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'old.scrm'
            fixture(path)
            data = bytearray(path.read_bytes())
            struct.pack_into('<f', data, 60 + 60, -2.)
            path.write_bytes(data)
            before, _, _, tail = read_mesh(path)
            output = Path(directory) / 'new.scrm'
            self.assertTrue(repair.repair(path, output, pivots=PIVOTS, windows=NO_WINDOWS))
            after, _, _, new_tail = read_mesh(output)
            self.assertEqual(before[1:], after[1:])
            self.assertEqual(after[0][8], repair.LEGACY_REVISION)
            self.assertEqual(tail, new_tail)
            self.assertFalse(repair.repair(output, pivots=PIVOTS, windows=NO_WINDOWS))


class BonnetAlignmentTests(unittest.TestCase):
    """An invented sloping centre strip, redistributable paint and a narrow vertical motif."""

    def setUp(self):
        self.atlas = np.zeros((256 * 32, 4), dtype=np.uint8)
        tile = self.atlas.reshape(32, 256, 4)[:, 9:57]
        tile[:] = (30, 45, 70, 255)
        tile[8:24, 21:25] = (230, 220, 200, 255)
        tile[8:11, 19:21] = (230, 220, 200, 255)
        corners = np.zeros(4, VERTEX_DTYPE)
        corners['pos'] = [(-.5, .6, -2.7), (-.5, .8, -2.), (.5, .8, -2.), (.5, .6, -2.7)]
        corners['uv'] = [(62., 240.), (82., 4.), (196., 12.), (177., 250.)]
        corners['pattern'] = 5
        corners['tex_base'] = 9
        corners['tex_size'] = 47 | (31 << 16)
        self.faces = corners[[[0, 1, 2], [2, 3, 0]]]

    def test_painted_axis_uses_texel_centres_and_both_triangles(self):
        original = self.faces.copy()
        atlas = self.atlas.copy()
        aligned = align_marking(self.faces, self.atlas, treads())
        np.testing.assert_array_equal(self.faces, original)
        np.testing.assert_array_equal(self.atlas, atlas)
        self.assertFalse(np.array_equal(aligned['uv'], original['uv']))
        for key in VERTEX_DTYPE.names:
            if key != 'uv':
                np.testing.assert_array_equal(aligned[key], original[key])
        for z in np.linspace(-2.68, -2.02, 12):
            for face in aligned:
                design = np.column_stack((face['pos'][:, (0, 2)], np.ones(3)))
                bary = np.linalg.solve(design.T, (0., z, 1.))
                if min(bary) >= 0.:
                    self.assertAlmostEqual(bary @ face['uv'][:, 0] * 48 / 256, 23., places=5)
                    break
            else:
                self.fail('Uncovered centre line')
        np.testing.assert_array_equal(align_marking(aligned, self.atlas, treads()), aligned)
        np.testing.assert_array_equal(align_marking(self.faces[::-1], self.atlas, treads()), aligned[::-1])

    def test_linear_tile_crossing_an_atlas_row_still_aligns(self):
        expected = align_marking(self.faces, self.atlas, treads())
        base = 237
        moved = self.faces.copy()
        moved['tex_base'] = base
        atlas = np.zeros((base + 31 * 256 + 48, 4), dtype=np.uint8)
        offsets = np.arange(32)[:, None] * 256 + np.arange(48)
        atlas[base + offsets] = self.atlas[9 + offsets]
        aligned = align_marking(moved, atlas, treads())
        np.testing.assert_array_equal(aligned['uv'], expected['uv'])
        np.testing.assert_array_equal(align_marking(moved, atlas[:-1], treads()), moved)

    def test_matching_join_moves_but_mirrored_island_and_glass_do_not(self):
        wing = self.faces[1, [1, 0, 2]].copy()
        wing[2]['pos'] = (.85, .66, -2.4)
        wing[2]['uv'] = (243., 116.)
        reverse = wing.copy()
        reverse['uv'][:, 0] = 256. - reverse['uv'][:, 0]
        glass = self.faces[0].copy()
        glass['pattern'] |= 0x8000
        faces = np.vstack((self.faces, wing, reverse, glass))
        repaired = align_marking(faces, self.atlas, treads())
        np.testing.assert_array_equal(repaired[2, :2], repaired[1, [1, 0]])
        np.testing.assert_array_equal(repaired[2, 2], faces[2, 2])
        np.testing.assert_array_equal(repaired[3:], faces[3:])

    def test_missing_ambiguous_or_unrelated_art_stays_as_exported(self):
        for atlas in (None, self.atlas[:256], np.zeros_like(self.atlas)):
            np.testing.assert_array_equal(align_marking(self.faces, atlas, treads()), self.faces)
        for wheels in ({}, {-1: (-1., -3.), 1: (1., -3.)}):
            np.testing.assert_array_equal(align_marking(self.faces, self.atlas, wheels), self.faces)
        other = self.faces.copy()
        other['tex_base'] = 4
        combined = np.vstack((self.faces, other))
        np.testing.assert_array_equal(align_marking(combined, self.atlas, treads()), combined)
        self.atlas.reshape(32, 256, 4)[8:24, 9 + 28] = (230, 211, 200, 255)
        np.testing.assert_array_equal(align_marking(self.faces, self.atlas, treads()), self.faces)


class FrontFlankTest(unittest.TestCase):
    def setUp(self):
        # Invented side texture with one wheel cutout in its lower right quarter.
        self.treads = {-1: (-.95, -2.), 1: (.95, -2.)}
        self.panels = np.zeros((5, 3), dtype=VERTEX_DTYPE)
        for t, side in zip(self.panels, [-1., 1., -1., 1., -1.]):
            t['pos'] = [(1.2 * side, .8, -3.), (1.2 * side, .8, -1.8), (1.2 * side, .5, -2.15)]
            t['uv'] = [(0., 0.), (248., 25.), (183., 204.)]
        self.panels['pattern'] = 0x4005
        self.panels['tex_base'] = 29
        self.panels['tex_size'] = 31 + (23 << 16)
        self.panels['pattern'][2] = 5                 # Bonnet paint.
        self.panels['pattern'][3] |= 0x8000           # Glass.
        self.panels['pattern'][4] |= 7 << 29         # Separate hardware.
        self.atlas = np.zeros((256 * 24, 4), dtype=np.uint8)
        points = 29 + np.arange(24)[:, None] * 256 + np.arange(32)
        self.atlas[points, 3] = 255
        self.atlas[points[10:, 19:], 3] = 0

    def test_only_front_cutouts_follow_the_opening(self):
        before = self.panels.copy()
        painted = self.atlas.copy()
        result = fit_front_flanks(self.panels, self.atlas, self.treads)
        self.assertTrue(np.all(result['uv'][:2, 2, 0] < 19 * 8))
        np.testing.assert_array_equal(result['uv'][0], result['uv'][1])
        np.testing.assert_array_equal(result['uv'][:2, 0], before['uv'][:2, 0])
        np.testing.assert_array_equal(result[2:], before[2:])
        np.testing.assert_array_equal(self.atlas, painted)
        for field in VERTEX_DTYPE.names:
            if field != 'uv':
                np.testing.assert_array_equal(result[field], before[field])
        again = fit_front_flanks(result.copy(), self.atlas, self.treads)
        np.testing.assert_array_equal(again, result)

    def test_keep_unknown_and_unpaired_panels(self):
        for case in ('unpaired', 'rear', 'tiny', 'interior_gap', 'opaque', 'bad_uv', 'missing_tread'):
            with self.subTest(case=case):
                panels, atlas, treads = self.panels.copy(), self.atlas.copy(), self.treads.copy()
                if case == 'unpaired':
                    panels['tex_base'][1] += 1
                if case == 'rear':
                    panels['pos'][:, :, 2] += 4.
                if case == 'tiny':
                    atlas = atlas[:120]
                if case == 'interior_gap':
                    atlas[29 + 256 * 6 + 4, 3] = 0
                if case == 'opaque':
                    atlas[:, 3] = 255
                if case == 'bad_uv':
                    panels['uv'][0, 0, 1] = -1.
                if case == 'missing_tread':
                    del treads[1]
                before = panels.copy()
                result = fit_front_flanks(panels, atlas, treads)
                np.testing.assert_array_equal(result, before)


if __name__ == '__main__':
    unittest.main()
