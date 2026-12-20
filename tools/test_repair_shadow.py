"""Asset-free regression tests for the Shadow's closed body and rolling parts.

Run with the project's numpy-enabled Python: python -I tools/test_repair_shadow.py
"""

from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

# Only the repository's tools are imported, even under isolated Python (-I).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import repair_shadow as repair
import hole_finder
import scr3d
import shadow_mesh
from check_shadow_views import holes
from scrm_io import VERTEX_DTYPE
from shadow_glazing import Windows
from test_s1_drive_data import model3dx

# Invented wheel pivots (model units, 1/256 m; front z < 0, left x > 0): the car of these tests, identified by them.
PIVOTS = {'bl': (240, 100, 470), 'br': (-240, 100, 470), 'fl': (240, 90, -460), 'fr': (-240, 90, -460)}
# Another game's first car, also exported as auto00: other wheel heights and axle positions.
RALLY_PIVOTS = {'bl': (250, 96, 430), 'br': (-250, 96, 430), 'fl': (250, 96, -420), 'fr': (-250, 96, -420)}
# The fixtures' cars have no windows (their models have no reflection faces).
NO_WINDOWS = Windows(np.empty((0, 3, 3)), ())
# An invented material table: entry 0 an opaque texture, entry 16 a reflection material (type 160).
MLB = struct.pack('<4i', 16, 64, 30, 20) + struct.pack('<4i', 160, 64, 119, 59) + bytes(16)


def model_blocks(pivots):
    """An invented car model's blocks for model3dx: the body at the origin, and per wheel a hub disc block and a tyre
    block at the wheel's pivot."""
    blocks = [('body', 0x200, (0, 0, 0))]
    for corner, pivot in sorted(pivots.items()):
        blocks += [(corner + 'h', 0x800, pivot), (corner, 0x1, pivot)]
    return blocks


def extraction(root, track='MAP7', pivots=PIVOTS, model=None):
    """An invented extraction: the track's graphics folder with the car model AUTO00.3DX (MODEL's bytes, or a car with
    its wheels at PIVOTS) and the track's material table."""
    folder = Path(root) / 'extract' / (track + 'H')
    folder.mkdir(parents=True)
    (folder / 'AUTO00.3DX').write_bytes(model or model3dx(model_blocks(pivots)))
    (folder / (track + '.MLB')).write_bytes(MLB)
    return folder.parent


def model3dx_faces(blocks):
    """A .3DX model of blocks [(name, flags, (x, y, z), vertices, faces)]: VERTICES in model units, FACES as
    (material offset, vertex indices); each block placed by a position record."""
    head = bytearray(0x324)
    struct.pack_into('<i', head, 0, 600)
    struct.pack_into('<i', head, 0x10, -1)
    struct.pack_into('<i', head, 0x14, len(blocks))
    meshes, at = b'', len(head)
    for k, (name, flags, position, vertices, faces) in enumerate(blocks):
        mesh = bytearray(0x78 + 36 * len(faces))
        record_at = at + len(mesh)
        struct.pack_into('<10i', mesh, 0, 100, 0, 0, record_at, len(vertices), len(faces), flags, record_at + 28, 0, -1)
        mesh[0x68:0x68 + len(name)] = name.encode('latin-1')
        for i, (material, ids) in enumerate(faces):
            struct.pack_into('<4H', mesh, 0x78 + 36 * i, 0, 0, material, len(ids))
            struct.pack_into('<%dH' % len(ids), mesh, 0x78 + 36 * i + 8, *(6 * j for j in ids))
        record = struct.pack('<4i3i', 0, 0, 0, 0, *position)
        points = b''.join(struct.pack('<3h', *v) for v in vertices) + struct.pack('<3h', 32767, 32767, 32767)
        struct.pack_into('<i', head, 0x18 + 4 * k, at)
        meshes += bytes(mesh) + record + points
        at += len(mesh) + len(record) + len(points)
    return bytes(head) + meshes


def car_parts(centres, revision=0., owner=0):
    """An exported car: the body auto00 (its repair revision in the radius field) and a hub disc per centre."""
    parts = [[b'auto00', 0, 3, 1, owner, 0., 0., 0., revision]]
    parts += [[b'auto00_hub', 0, 3, 3, owner, x / 256, y / 256, z / 256, .4] for x, y, z in centres]
    return parts


def fixture(path, version=5, shadow=True, *, centred=False):
    """A cut-out fender, four hub centres at the invented PIVOTS and one hollow tyre."""
    vertices = np.zeros(12, dtype=VERTEX_DTYPE)
    vertices['pos'][:6] = [(1.4, .3, -2), (1.4, 1, -2), (1.4, 1, -1),
                           (1.4, .3, -2), (1.4, 1, -1), (1.4, .3, -1)]
    vertices['pattern'][:6] = 6
    vertices['pos'][6:9] = [(.4, 0, 0), (.4, .3, 0), (.4, 0, .3)]
    vertices['pattern'][6:9] = 6
    vertices['pos'][9:] = [(-.4 if centred else -.2, .3, 0), (.4, .3, 0), (.4, 0, .3)]
    vertices['normal'] = (1, 0, 0)
    vertices['color'] = 0xFFFFFFFF
    indices = np.arange(12, dtype='<u4')
    parts = [[b'auto00', 0, 6, 1, 0, 0., 0., 0., 0.]]
    for x, y, z in PIVOTS.values():
        parts.append([b'hub', 6, 3, 3, 0, x / 256, y / 256, z / 256, .4])
    x, y, z = PIVOTS['fr']
    parts.append([b'tyre', 9, 3, 2, 0, x / 256, y / 256, z / 256, .4])
    if not shadow:
        parts[1][5] += .5
    header = struct.pack('<4s8I6f', b'SCRM', version, len(vertices), len(indices), len(parts),
                         1, 1, 0, 0, 0., 0., 0., 0., 0., 0.)
    tail = b'\x01\x02\x03\xffSURFtestVEG1testBLNDtest'
    path.write_bytes(header + b''.join(repair.PART.pack(*p) for p in parts)
                     + vertices.tobytes() + indices.tobytes() + tail)
    return parts, vertices, indices, tail


def read_mesh(path):
    data = path.read_bytes()
    _, _, nv, ni, count, *_ = repair.HEADER.unpack_from(data)
    parts = [repair.PART.unpack_from(data, 60 + i * repair.PART.size) for i in range(count)]
    offset = 60 + count * repair.PART.size
    vertices = np.frombuffer(data, dtype=VERTEX_DTYPE, count=nv, offset=offset)
    offset += nv * VERTEX_DTYPE.itemsize
    indices = np.frombuffer(data, dtype='<u4', count=ni, offset=offset)
    return parts, vertices, indices, data[offset + ni * 4:]


class ShadowRepairTests(unittest.TestCase):
    def test_fresh_glazing_drops_collapsed_faces_before_strict_classification(self):
        from test_shadow_glazing import WINDOWS, pane
        from shadow_glazing import GLASS, restore_glazing
        front = pane()
        front['pattern'] |= GLASS
        collapsed = front[:1].copy()
        collapsed['pos'][:, 2] = collapsed['pos'][:, 1]
        vertices = np.concatenate((front, collapsed)).ravel()
        original = vertices.copy()
        indices = np.arange(len(vertices), dtype='<u4')
        parts = [[b'auto00', 0, len(indices), 1, 0, 0., 0., 0., 0.]]
        class GlazingChecked(Exception):
            pass
        def check(triangles, windows):
            self.assertEqual(len(triangles), 2)
            _, report = restore_glazing(triangles, windows)
            self.assertEqual(report['glass_triangles'], 2)
            raise GlazingChecked()
        with mock.patch('shadow_glazing.restore_glazing', side_effect=check), self.assertRaises(GlazingChecked):
            repair.close_shadow(parts, 0, vertices, indices, windows=WINDOWS)
        np.testing.assert_array_equal(vertices, original)

    def test_missing_reconstructed_normals_use_face_winding_without_geometry_edits(self):
        vertices = np.zeros((1, 3), VERTEX_DTYPE)
        vertices['pos'][0] = [(0, 0, 0), (1, 0, 0), (0, 0, 1)]
        vertices['normal'][0, 0] = (0, -2, 0)
        original = vertices.copy()
        fixed = repair.normalise_reconstructed_normals(vertices)
        np.testing.assert_array_equal(fixed['pos'], original['pos'])
        np.testing.assert_array_equal(fixed['pattern'], original['pattern'])
        np.testing.assert_allclose(fixed['normal'], np.broadcast_to([0, -1, 0], (1, 3, 3)))
        np.testing.assert_array_equal(vertices, original)

    def test_missing_normal_on_degenerate_face_is_not_fabricated(self):
        vertices = np.zeros((1, 3), VERTEX_DTYPE)
        with self.assertRaisesRegex(ValueError, 'degenerate'):
            repair.normalise_reconstructed_normals(vertices)

    def test_fresh_glazing_still_rejects_nonwindow_nondegenerate_faces(self):
        from test_shadow_glazing import WINDOWS, pane
        from shadow_glazing import GLASS
        front = pane()
        front['pattern'] |= GLASS
        front['pos'][:, :, 1] += .2
        vertices = front.ravel()
        indices = np.arange(len(vertices), dtype='<u4')
        parts = [[b'auto00', 0, len(indices), 1, 0, 0., 0., 0., 0.]]
        with self.assertRaisesRegex(ValueError, 'outside the verified Shadow windows'):
            repair.close_shadow(parts, 0, vertices, indices, windows=WINDOWS)

    def test_diagonal_background_is_not_a_body_hole(self):
        mask = np.eye(3, dtype=bool)
        self.assertEqual(hole_finder.label(mask)[1], 3)
        self.assertEqual(hole_finder.label(mask, connectivity=8)[1], 1)
        self.assertEqual(hole_finder.label(np.ones((3, 3), dtype=bool), connectivity=8)[1], 1)
        with self.assertRaises(ValueError):
            hole_finder.label(mask, connectivity=6)

    def test_component_warning_hidden_by_another_part_is_not_a_visible_hole(self):
        front = np.zeros((5, 5), dtype=bool)
        back = np.zeros_like(front)
        back[3, 3] = True
        visible = np.zeros_like(front)
        visible[1, 1] = True
        self.assertEqual(holes(front, back)[:2], (1, 0))
        self.assertEqual(holes(front, back, visible)[:2], (0, 0))
        back[1, 1] = True
        self.assertEqual(holes(front, back, visible)[:2], (1, 0))

    def test_weld_closes_seam_without_losing_uv_split(self):
        vertices = np.array([(0, 0, 0), (.005, 0, 0), (0, 0, 0), (.1, 0, 0)], dtype=np.float32)
        welded = repair.weld_positions(vertices)
        np.testing.assert_array_equal(welded[0], welded[1])
        np.testing.assert_array_equal(welded[0], welded[2])
        np.testing.assert_array_equal(welded[3], vertices[3])
        np.testing.assert_array_equal(vertices[0], (0, 0, 0))
        self.assertEqual(welded.shape, vertices.shape)

    def test_round_tyre_shoulders_join_the_sidewalls_and_tread(self):
        for span, radius, opening in ((.3, .37, .74), (.47, .46, .8), (.2, .3, 0.)):
            with self.subTest(span=span):
                tyre = repair.closed_tyre(.07, .07 + span, radius, rim_hole=opening)
                p = tyre['pos'].astype(float)
                self.assertAlmostEqual(float(p[:, 0].min()), .072, places=6)
                self.assertAlmostEqual(float(p[:, 0].max()), .068 + span, places=6)
                self.assertAlmostEqual(float(np.linalg.norm(p[:, 1:], axis=1).max()), radius, places=6)
                np.testing.assert_allclose(np.linalg.norm(tyre['normal'], axis=1), 1., atol=1e-5)
                for side in (-1, 1):
                    # Inspect a meridian from the sidewall in to the rolling band.
                    at = (p[:, 0] - .07 - .5 * span) * side
                    mask = (at > 0.) & (p[:, 1] > radius * .85) & (p[:, 2] == 0.)
                    strip = tyre[mask][np.argsort(-at[mask])]
                    _, first = np.unique(strip['pos'][:, 0], return_index=True)
                    arc = strip[np.sort(first)]
                    self.assertGreaterEqual(len(arc), 5)
                    self.assertTrue(np.all(np.diff(arc['pos'][:, 1]) > 0))
                    n = arc['normal']
                    np.testing.assert_allclose(n[0], (side, 0., 0.), atol=1e-5)
                    np.testing.assert_allclose(n[-1], (0., 1., 0.), atol=1e-5)
                    self.assertTrue(np.all(np.diff(n[:, 1]) > 0))
                    self.assertGreater(float(np.min(np.sum(n[1:] * n[:-1], axis=1))), .92)
                    self.assertGreater(int(arc['color'][-1]), int(arc['color'][0]))

    def test_round_tread_preserves_the_original_disc_recess_and_contact_span(self):
        import export_track
        from types import SimpleNamespace
        centre = (60., 84., 120.)
        block = SimpleNamespace(position=centre, vertices=[(-20., 0., 0.), (90., -40., 20.)])

        def emit(curve):
            vertices, indices = [], []
            export_track.round_tyre([block], centre, lambda r, g, b: r | g << 8 | b << 16 | 255 << 24,
                                    lambda p: tuple(x / export_track.UNITS_PER_METRE for x in p),
                                    vertices, indices, shoulders=curve)
            return np.array(vertices, dtype=VERTEX_DTYPE)[indices]

        old, new = emit(False), emit(True)

        def bounds(data):
            p = data['pos']
            return (p[:, 0].min(), p[:, 0].max(), np.linalg.norm(p[:, 1:], axis=1).max())

        np.testing.assert_array_equal(bounds(old), bounds(new))
        self.assertGreater(len(np.unique(new['pos'][:, 0])), len(np.unique(old['pos'][:, 0])))
        for wheel in (old, new):
            centreline = wheel['pos'][np.all(wheel['pos'][:, 1:] == 0., axis=1)]
            np.testing.assert_allclose(np.unique(centreline[:, 0]), np.array([-16., 86.]) / export_track.UNITS_PER_METRE)
        for side in (-1, 1):
            wall = new['normal'][:, 0] * side > .99
            self.assertEqual(len(np.unique(new['color'][wall])), 1)
        edges = Counter()
        for a, b, c in new['pos'].reshape(-1, 3, 3):
            for start, end in [(a, b), (b, c), (c, a)]:
                edges[tuple(start), tuple(end)] += 1
        self.assertTrue(all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items()))

    def test_tyre_is_closed_nondegenerate_and_outward(self):
        tyre = repair.closed_tyre(-.2, .4, .37)
        triangles = tyre['pos'].reshape(-1, 3, 3)
        edge_counts = Counter()
        edge_directions = Counter()
        for triangle in triangles:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                start, end = tuple(triangle[a]), tuple(triangle[b])
                key = tuple(sorted((start, end)))
                edge_counts[key] += 1
                edge_directions[key] += 1 if start < end else -1
        self.assertTrue(all(n == 2 for n in edge_counts.values()), 'tyre has open or nonmanifold edges')
        self.assertTrue(all(n == 0 for n in edge_directions.values()), 'inconsistent tyre winding')
        normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        self.assertTrue(np.all(np.linalg.norm(normal, axis=1) > 1e-8))
        outward = triangles.mean(axis=1) - (.1, 0, 0)
        self.assertTrue(np.all(np.einsum('ij,ij->i', normal, outward) > 0), 'inward tyre faces')
        self.assertTrue(np.all(tyre['pattern'] == 0))
        self.assertTrue(np.all(tyre['color'] >> 24 == 255))

    def test_repair_preserves_payload_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            for version in (4, 5):
                with self.subTest(version=version):
                    source = Path(directory) / f'original{version}.scrm'
                    target = Path(directory) / f'repaired{version}.scrm'
                    old_parts, old_vertices, old_indices, tail = fixture(source, version)
                    original = source.read_bytes()
                    self.assertTrue(repair.repair(source, target, pivots=PIVOTS, windows=NO_WINDOWS))
                    self.assertEqual(source.read_bytes(), original)
                    parts, vertices, indices, actual_tail = read_mesh(target)
                    self.assertEqual(actual_tail, tail)
                    np.testing.assert_array_equal(vertices[:len(old_vertices)], old_vertices)
                    np.testing.assert_array_equal(indices[:len(old_indices)], old_indices)
                    self.assertEqual(parts[0][8], repair.REVISION)
                    self.assertGreater(parts[0][2], old_parts[0][2])
                    for part in parts:
                        selected = indices[part[1]:part[1] + part[2]]
                        self.assertEqual(len(selected), part[2])
                        self.assertEqual(part[2] % 3, 0)
                        self.assertLess(int(selected.max()), len(vertices))
                    patched = target.read_bytes()
                    self.assertFalse(repair.repair(target, pivots=PIVOTS, windows=NO_WINDOWS))
                    self.assertEqual(target.read_bytes(), patched)

    def test_current_geometry_and_its_hd_pair_are_left_unchanged(self):
        # The repair changes geometry only: a car at a current revision, in place or to another file, and an HD pair next
        # to it (invented bytes) are not rewritten, and no HD pair is written for another file.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for revision in repair.CURRENT_REVISIONS:
                with self.subTest(revision=revision):
                    path = root / 'current.scrm'
                    fixture(path)
                    data = bytearray(path.read_bytes())
                    struct.pack_into('<f', data, 60 + 60, revision)
                    path.write_bytes(data)
                    pair = {root / 'current_hd.png': b'invented image', root / 'current_hd.bin': b'invented table'}
                    for name, content in pair.items():
                        name.write_bytes(content)
                    self.assertFalse(repair.repair(path, pivots=PIVOTS, windows=NO_WINDOWS))
                    self.assertFalse(repair.repair(path, root / 'other.scrm', pivots=PIVOTS, windows=NO_WINDOWS))
                    self.assertEqual(path.read_bytes(), data)
                    for name, content in pair.items():
                        self.assertEqual(name.read_bytes(), content)
                    self.assertEqual(sorted(p.name for p in root.iterdir()),
                                     ['current.scrm', 'current_hd.bin', 'current_hd.png'])

    def test_contact_shell_retains_the_fixed_centre_cut_without_its_paint(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'body.scrm'
            fixture(path)
            cuts = {}

            def measure(*args, moving):
                result = original(*args, moving=moving)
                cuts[moving] = result.copy()
                return result

            original = repair.cut_wheelhouses
            with mock.patch.object(repair, 'cut_wheelhouses', measure):
                repair.repair(path, pivots=PIVOTS, windows=NO_WINDOWS)
            parts, vertices, indices, _ = read_mesh(path)
            body = parts[0]
            contact, = [p for p in parts if p[3] == repair.CONTACT_KIND]
            self.assertEqual(contact[4], body[4])
            self.assertEqual(contact[8], repair.REVISION)
            self.assertGreaterEqual(contact[1], body[1] + body[2])
            visible = vertices[indices[body[1]:body[1] + body[2]]]
            rigid = vertices[indices[contact[1]:contact[1] + contact[2]]]
            np.testing.assert_array_equal(visible, cuts[True])
            np.testing.assert_array_equal(rigid['pos'], cuts[False]['pos'])
            self.assertFalse(np.any(rigid['pattern']))
            self.assertFalse(np.any(rigid['tex_base']))
            self.assertNotEqual(visible['pos'].tobytes(), rigid['pos'].tobytes())

    def test_old_wheelhouses_cannot_be_relabelled_as_a_new_cut(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'old.scrm'
            cache = {}
            for revision in (-2., -4., -5., -6., repair.SWEEP_REVISION, repair.SWEEP_REVISION - 1.):
                fixture(path)
                old = bytearray(path.read_bytes())
                struct.pack_into('<f', old, 60 + 60, revision)
                path.write_bytes(old)
                for name in ('first.scrm', 'cached.scrm'):
                    output = Path(directory) / name
                    changed = repair.repair(path, output, pivots=PIVOTS, windows=NO_WINDOWS, cache=cache)
                    self.assertEqual(changed, revision in (-2., -4.))
                    if changed:
                        parts, _, _, _ = read_mesh(output)
                        self.assertEqual(parts[0][8], repair.LEGACY_REVISION)
                        self.assertFalse(any(p[3] == repair.CONTACT_KIND for p in parts))
                self.assertEqual(path.read_bytes(), old)

    def test_repair_to_another_file_writes_only_that_file(self):
        # An HD pair next to the source belongs to it: the repaired copy is written alone, the pair is not copied.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'original.scrm'
            _, _, _, tail = fixture(source)
            pair = {root / 'original_hd.png': b'invented image', root / 'original_hd.bin': b'invented table'}
            for name, content in pair.items():
                name.write_bytes(content)
            self.assertTrue(repair.repair(source, root / 'repaired.scrm', pivots=PIVOTS, windows=NO_WINDOWS))
            self.assertEqual(read_mesh(root / 'repaired.scrm')[3], tail)
            for name, content in pair.items():
                self.assertEqual(name.read_bytes(), content)
            self.assertEqual(sorted(p.name for p in root.iterdir()),
                             ['original.scrm', 'original_hd.bin', 'original_hd.png', 'repaired.scrm'])

    def test_bundle_failure_restores_all_previous_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            staged = [(root / 'new_mesh', root / 'mesh'), (root / 'new_hd', root / 'hd')]
            for i, (source, target) in enumerate(staged):
                source.write_bytes(f'new {i}'.encode())
                target.write_bytes(f'old {i}'.encode())
            replace = Path.replace
            def fail_second(source, target):
                if source == staged[1][0]:
                    raise OSError('simulated installation failure')
                return replace(source, target)
            with mock.patch.object(Path, 'replace', fail_second), self.assertRaises(OSError):
                repair.install_files(staged)
            for i, (source, target) in enumerate(staged):
                self.assertEqual(target.read_bytes(), f'old {i}'.encode())
                self.assertFalse(source.exists())
            self.assertFalse(list(root.glob('*.rollback.*')))

    def test_failed_rollback_retains_recovery_copies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            staged = [(root / 'new_mesh', root / 'mesh'), (root / 'new_hd', root / 'hd')]
            for i, (source, target) in enumerate(staged):
                source.write_bytes(f'new {i}'.encode())
                target.write_bytes(f'old {i}'.encode())
            replace = Path.replace
            def fail_second_and_rollback(source, target):
                if source == staged[1][0] or '.rollback.' in source.name:
                    raise OSError('simulated locked target')
                return replace(source, target)
            with mock.patch.object(Path, 'replace', fail_second_and_rollback), self.assertRaisesRegex(
                    RuntimeError, 'recovery copies retained'):
                repair.install_files(staged)
            self.assertEqual({p.read_bytes() for p in root.glob('*.rollback.*')}, {b'old 0', b'old 1'})

    def test_content_cache_rebases_buffers_without_reusing_another_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, second = root / 'first.scrm', root / 'second.scrm'
            parts, vertices, indices, tail = fixture(first)
            header = bytearray(first.read_bytes()[:60])
            struct.pack_into('<2I', header, 8, len(vertices) + 1, len(indices) + 3)
            for part in parts:
                part[1] += 3
            padded_vertices = np.concatenate((np.zeros(1, VERTEX_DTYPE), vertices))
            padded_indices = np.r_[np.zeros(3, dtype='<u4'), indices + 1].astype('<u4')
            second.write_bytes(bytes(header) + b''.join(repair.PART.pack(*p) for p in parts)
                               + padded_vertices.tobytes() + padded_indices.tobytes() + tail + b'other payload')
            cache = {}
            repair.repair(first, root / 'first_out.scrm', pivots=PIVOTS, windows=NO_WINDOWS, cache=cache)
            repair.repair(second, root / 'cached.scrm', pivots=PIVOTS, windows=NO_WINDOWS, cache=cache)
            self.assertEqual(len(cache), 1)
            repair.repair(second, root / 'uncached.scrm', pivots=PIVOTS, windows=NO_WINDOWS)
            self.assertEqual((root / 'cached.scrm').read_bytes(), (root / 'uncached.scrm').read_bytes())
            changed = bytearray(second.read_bytes())
            atlas_start = 60 + len(parts) * repair.PART.size + len(padded_vertices) * 48 + len(padded_indices) * 4
            changed[atlas_start] ^= 1
            third = root / 'third.scrm'
            third.write_bytes(changed)
            repair.repair(third, root / 'third_out.scrm', pivots=PIVOTS, windows=NO_WINDOWS, cache=cache)
            self.assertEqual(len(cache), 2)

    def test_tyre_has_a_real_rim_aperture_and_closed_rubber(self):
        tyre = repair.closed_tyre(-.2, .4, .37, rim_hole=.78)
        radial = np.linalg.norm(tyre['pos'][:, 1:], axis=1)
        self.assertAlmostEqual(float(radial.min()), .37 * .78, places=6)
        self.assertAlmostEqual(float(radial.max()), .37, places=6)
        edges = Counter()
        for triangle in tyre['pos'].reshape(-1, 3, 3):
            for a, b in ((0, 1), (1, 2), (2, 0)):
                edges[tuple(sorted((tuple(triangle[a]), tuple(triangle[b]))))] += 1
        self.assertTrue(all(n == 2 for n in edges.values()))

    def test_window_mask_becomes_geometry_without_filling_the_glass(self):
        atlas = np.zeros((256 * 4, 4), dtype=np.uint8)
        mask = np.ones((4, 4), dtype=np.uint8) * 255
        mask[1:3, 1:3] = 0
        atlas[(np.arange(4)[:, None] * 256 + np.arange(4)), 3] = mask
        vertices = np.zeros(4, dtype=VERTEX_DTYPE)
        vertices['pos'] = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        vertices['uv'] = [(0, 0), (256, 0), (256, 256), (0, 256)]
        vertices['pattern'] = 6
        vertices['tex_size'] = 3 | (3 << 16)
        faces = []
        for ids in ((0, 1, 2), (0, 2, 3)):
            faces.extend(shadow_mesh.alpha_to_geometry(vertices[list(ids)], atlas))
        faces = shadow_mesh.clean_triangles(faces)
        p = faces['pos']
        area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum() * .5
        self.assertAlmostEqual(float(area), .75, places=6)
        self.assertTrue(np.all((faces['pattern'] & 255) == 5))

    def test_rim_geometry_and_artwork_share_the_rotation_axis(self):
        source = np.zeros(4, dtype=VERTEX_DTYPE)
        source['pos'] = [(.4, -.35, -.36), (.4, -.35, .33), (.4, .35, .33), (.4, .35, -.36)]
        source['pattern'] = 6
        source['tex_size'] = 31 | (31 << 16)
        texture = np.zeros((32, 32, 4), dtype=np.uint8)
        y, x = np.indices((32, 32))
        texture[:, :, 3] = ((x + .5 - 14.2)**2 + (y + .5 - 17.4)**2 <= 12**2) * 255
        atlas = np.zeros((32 * 256, 4), dtype=np.uint8)
        atlas[np.arange(32)[:, None] * 256 + np.arange(32)] = texture
        hub = shadow_mesh.round_hub(source, (.93, .35, -1.8), .35, atlas)
        for axis in (1, 2):
            self.assertAlmostEqual(float(hub['pos'][:, axis].min()), -.96 * .35, places=6)
            self.assertAlmostEqual(float(hub['pos'][:, axis].max()), .96 * .35, places=6)
        centre = np.linalg.norm(hub['pos'][:, 1:], axis=1) < 1e-8
        fitted, _ = shadow_mesh.texture_circle(texture)
        np.testing.assert_allclose(hub['uv'][centre], np.tile(np.array(fitted) * 8, (centre.sum(), 1)), atol=1e-5)
        self.assertFalse(np.any((hub['pattern'] & 255) == 6))

    def test_painted_wing_and_flank_stay_joined_above_the_front_tread(self):
        # The descending edge is shared by the sloping top and the vertical
        # side. They have separate UVs, and only the side should be cut away.
        top = [(1.26, .57, -2.), (1.26, 1.03, -1.2), (.56, .96, -1.2)]
        side = [top[1], top[0], (1.26, .17, -1.2)]
        radius = .4
        profile = [(np.array((0., 1., 0.)), .51)]
        for sign in (-1, 1):
            with self.subTest(sign=sign):
                pivot = np.array((sign * 1.06, .4, -1.4))
                original = np.zeros((3, 3), dtype=VERTEX_DTYPE)
                original['pos'] = np.array([top, side, top]) * (sign, 1., 1.)
                original['pattern'] = np.array([5, 0x4005, 0x8005])[:, None]
                original['tex_base'] = np.array([12, 24, 36])[:, None]
                original['uv'][:, :, 0] = original['pos'][:, :, 2] * 8 + original['tex_base']
                before = original.copy()
                result = shadow_mesh.lift_front_wing(original, pivot, profile, radius)
                np.testing.assert_array_equal(original, before)
                np.testing.assert_array_equal(result[result['tex_base'][:, 0] == 36], original[2:])
                p = result['pos']
                edge = np.isclose(p[:, :, 0], sign * 1.26) & np.isclose(p[:, :, 2], -1.6)
                crown = result[edge & (p[:, :, 1] > .7)]
                self.assertEqual(set(crown['tex_base']), {12, 24})
                self.assertGreater(float(crown['pos'][:, 1].min()), pivot[1] + .51)
                self.assertEqual(len(np.unique(crown['pos'], axis=0)), 1)
                np.testing.assert_allclose(crown['uv'][:, 0], crown['tex_base'].astype(float) - 12.8,
                                           atol=2e-5)
                self.assertTrue(np.any(p[:, :, 1][edge] < .6))

    def test_wing_lift_retains_the_vertical_lip(self):
        # A thin painted strip above the opening must retain some height
        # along the split, including when both edges need lifting.
        pivot = np.array((1.06, .4, -1.4))
        profile = [(np.array((0., 1., 0.)), .51)]
        a, b = (1.26, .85, -2.), (1.26, .85, -1.2)
        c, d = (1.26, .88, -2.), (1.26, .88, -1.2)
        strip = np.zeros((2, 3), dtype=VERTEX_DTYPE)
        strip['pos'] = [[a, b, d], [a, d, c]]
        strip['pattern'] = 5
        p = shadow_mesh.lift_front_wing(strip, pivot, profile, .4)['pos']
        lip = p[:, :, 1][np.isclose(p[:, :, 2], -1.6)]
        self.assertGreater(float(lip.min()), .91)
        self.assertGreater(float(np.ptp(lip)), .002)

    def test_wheelhouse_contains_the_motion_envelope(self):
        radius, half_width = .35, .225
        opening, planes = shadow_mesh.wheel_clearance_profile(radius, half_width, True, radius, .17)
        angle = np.linspace(0, 2 * np.pi, 513)
        points = np.column_stack((np.full(len(angle), half_width), radius * np.cos(angle), radius * np.sin(angle)))
        for steering in (-.55, -.31, 0., .31, .55):
            c, s = np.cos(steering), np.sin(steering)
            transformed = points @ np.array(((c, 0, s), (0, 1, 0), (-s, 0, c))).T
            for travel in (-.12, .08):
                moved = transformed + (0, travel, 0)
                valid = moved[:, 1] + radius >= .17
                self.assertLess(float(np.linalg.norm(moved[valid, 1:], axis=1).max()), opening - .003)
                for normal, distance in planes:
                    self.assertLess(float((moved[valid] @ normal).max()), distance)

    def test_wheelhouse_contains_tread_on_the_tilted_spring_plane(self):
        # Build the sprung frame from slopes, independently of the cutter's angle sweep.
        radius, half_width, height, floor = .36, .19, .39, .16
        angles = np.arange(256) * np.pi / 128
        tread = np.array([(x, radius * np.cos(a), radius * np.sin(a))
                          for a in angles for x in (-half_width, half_width)])
        for x, z in ((1.15, -1.6), (-1.24, -1.8), (1.21, 1.67), (-1.16, 1.81)):
            opening, planes = shadow_mesh.wheel_clearance_profile(
                radius, half_width, z < 0, height, floor, axle=(x, z))
            normals = np.array([n for n, _ in planes])
            distances = np.array([d for _, d in planes])
            for roll in (-.12, .12):
                for pitch in (-.12, .12):
                    up = np.array([-roll, 1., -pitch])
                    up /= np.linalg.norm(up)
                    forward = np.array([0., pitch, 1.])
                    forward /= np.linalg.norm(forward)
                    basis = np.column_stack((np.cross(up, forward), up, forward))
                    for steer in ((-.55, .28, .55) if z < 0 else (0.,)):
                        c, s = np.cos(steer), np.sin(steer)
                        turned = tread @ np.array(((c, 0, -s), (0, 1, 0), (s, 0, c)))
                        for travel in (-.12, .08):
                            mount = height - .55 + roll*x + pitch*z
                            local = (turned + (x, mount + travel, z)) @ basis - (x, height - .55, z)
                            visible = local[local[:, 1] + height >= floor].copy()
                            visible[:, 0] *= np.sign(x)
                            self.assertLess(np.linalg.norm(visible[:, 1:], axis=1).max(), opening)
                            self.assertLess((visible @ normals.T - distances).max(), 0.)

    def test_opaque_wheel_art_does_not_fit_a_circle_to_square_corners(self):
        texture = np.ones((51, 51, 4), dtype=np.uint8) * 255
        centre, radius = shadow_mesh.texture_circle(texture)
        self.assertEqual(centre, (25.5, 25.5))
        self.assertEqual(radius, 25.)

    def test_solidified_panel_has_no_open_edges(self):
        pane = shadow_mesh.solid_faces([[(0, 0, 0), (1, 0, 0), (0, 1, 0)]], 0xFFFFFFFF)
        slab = shadow_mesh.solidify(pane, .004, 0xFF202020)
        edges = Counter()
        for triangle in slab['pos']:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                edges[tuple(sorted((tuple(triangle[a]), tuple(triangle[b]))))] += 1
        self.assertTrue(all(n == 2 for n in edges.values()))

    def test_auto00_name_does_not_modify_another_game(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rally.scrm'
            fixture(path, shadow=False)
            original = path.read_bytes()
            self.assertFalse(repair.repair(path, pivots=PIVOTS, windows=NO_WINDOWS))
            self.assertEqual(path.read_bytes(), original)
            # A car checked against another model's pivots (another game's auto00 against the Screamer 1 member).
            fixture(path)
            original = path.read_bytes()
            self.assertFalse(repair.repair(path, pivots=RALLY_PIVOTS, windows=NO_WINDOWS))
            self.assertFalse(repair.repair(path, pivots=None, windows=NO_WINDOWS))
            self.assertEqual(path.read_bytes(), original)

    def test_wheel_pivots_follow_the_exporters_corners(self):
        self.assertEqual(scr3d.wheel_pivots(scr3d.parse_object(model3dx(model_blocks(PIVOTS)))), PIVOTS)
        # The tyre block (flag 1) gives the pivot even after another block of its corner; a corner without one takes
        # its first block. The body at the origin is not a wheel.
        model = model3dx([('body', 0x200, (0, 0, 0)), ('flh', 0x800, (250, 80, -470)), ('fl', 0x1, (240, 90, -460)),
                          ('fr', 0x1, (-240, 90, -460)), ('bl', 0x800, (240, 100, 470)), ('blh', 0x800, (260, 0, 0)),
                          ('br', 0x1, (-240, 100, 470))])
        self.assertEqual(scr3d.wheel_pivots(scr3d.parse_object(model)), PIVOTS)
        self.assertEqual(scr3d.wheel_pivots(scr3d.parse_object(model3dx([('body', 0x200, (0, 0, 0))]))), {})

    def test_source_pivots_read_the_users_own_model(self):
        with tempfile.TemporaryDirectory() as directory:
            extract = extraction(directory)
            self.assertEqual(repair.source_pivots(extract, 'MAP7'), PIVOTS)
            with self.assertRaises(FileNotFoundError):
                repair.source_pivots(extract, 'MAP8')

    def test_source_windows_read_the_users_own_model(self):
        # An invented car: a body with a windscreen quad and an opaque roof triangle, a wheel block with a reflection
        # face (not body: left out).
        points = [(-200, 230, -420), (200, 230, -420), (180, 320, -120), (-180, 320, -120)]
        model = model3dx_faces([('body', 0x200, (0, 0, 0), points, [(16, (0, 1, 2, 3)), (0, (0, 2, 3))]),
                                ('wheel', 0x1, (240, 90, -460), points, [(16, (0, 1, 2))])])
        with tempfile.TemporaryDirectory() as directory:
            extract = extraction(directory, model=model)
            windows = repair.source_windows(extract, 'MAP7')
            expected = np.array([[points[0], points[1], points[2]], [points[0], points[2], points[3]]]) / 256
            np.testing.assert_array_equal(windows.patches, expected)
            self.assertEqual(windows.sizes, (119 | (59 << 16),))
            with self.assertRaises(FileNotFoundError):
                repair.source_windows(extract, 'MAP8')
            (extract / 'MAP7H' / 'MAP7.MLB').unlink()
            with self.assertRaises(FileNotFoundError):
                repair.source_windows(extract, 'MAP7')

    def test_front_treads_are_the_front_tyres_own_middles(self):
        vertices = np.zeros(9, dtype=VERTEX_DTYPE)
        vertices['pos'][:, 0] = [.05, .45, .25, -.45, -.05, -.25, .1, .3, .2]
        indices = np.arange(9, dtype='<u4')
        parts = [[b'auto00', 0, 0, 1, 0, 0., 0., 0., 0.],
                 [b'auto00_fl', 0, 3, 2, 0, .9, .35, -1.8, .35],
                 [b'auto00_fr', 3, 3, 2, 0, -.9, .35, -1.8, .35],
                 [b'auto00_fl_hub', 6, 3, 3, 0, .9, .35, -1.8, .35],
                 [b'auto00_bl', 6, 3, 2, 0, .9, .35, 1.9, .35],
                 [b'auto01_fl', 6, 3, 2, 1, 3., .35, -1.8, .35]]
        treads = repair.front_treads(parts, vertices, indices, 0)
        self.assertEqual(sorted(treads), [-1, 1])
        self.assertAlmostEqual(treads[1][0], 1.15, places=6)
        self.assertAlmostEqual(treads[-1][0], -1.15, places=6)
        self.assertAlmostEqual(treads[1][1], -1.8, places=6)
        self.assertEqual(repair.front_treads(parts, vertices, indices, 2), {})

    def test_arch_backing_is_found_by_the_body_flag_not_by_name(self):
        import export_track
        model = scr3d.parse_object(model3dx([('a', 0x200, (0, 0, 0)), ('b', 0x1, (0, 0, 0)), ('c', 0xA01, (0, 0, 0)),
                                             ('b', 0x6A00, (0, 0, 0)), ('d', 0x0, (0, 0, 0)),
                                             ('e', 0x1, (240, 90, -460)), ('f', 0x800, (240, 90, -460))]))
        self.assertEqual([export_track.arch_backing(block) for block in model.lods[0]],
                         [False, True, False, False, True, False, False])

    def test_identity_is_the_users_model_not_the_name(self):
        exact = list(PIVOTS.values())
        # The reconstructed wheels steer about their tread centres: outboard, by a non-integer number of units.
        outboard = [(x + (52.5 if x > 0 else -55.5), y, z) for x, y, z in exact]
        inboard = [(x - (20 if x > 0 else -20), y, z) for x, y, z in exact]
        parts = car_parts(exact)
        self.assertTrue(repair.is_shadow(parts, parts[0], PIVOTS))
        for revision in (0., -1., -2., -4., -5., -6., *repair.CURRENT_REVISIONS):
            with self.subTest(revision=revision):
                parts = car_parts(exact, revision)
                self.assertTrue(repair.is_shadow(parts, parts[0], PIVOTS))
                parts = car_parts(outboard, revision)
                self.assertEqual(repair.is_shadow(parts, parts[0], PIVOTS), revision <= -2.)
                parts = car_parts(inboard, revision)
                self.assertFalse(repair.is_shadow(parts, parts[0], PIVOTS))
        refused = {
            'another game': car_parts(RALLY_PIVOTS.values(), -5.),
            'another game, outboard': car_parts([(x * 1.2, y, z) for x, y, z in RALLY_PIVOTS.values()], -5.),
            'three wheels': car_parts(exact[:3]),
            'five wheels': car_parts(exact + [(0, 90, 0)]),
            'other heights': car_parts([(x, y + 3, z) for x, y, z in exact]),
            'other axles': car_parts([(x, y, z - 8) for x, y, z in exact], -5.),
            'fronts left, rears right': car_parts([(abs(x) if z < 0 else -abs(x), y, z) for x, y, z in exact]),
        }
        for name, parts in refused.items():
            with self.subTest(refused=name):
                self.assertFalse(repair.is_shadow(parts, parts[0], PIVOTS))
        parts = car_parts(exact)
        self.assertFalse(repair.is_shadow(parts, parts[0], RALLY_PIVOTS))
        for missing in (None, {}, dict(list(PIVOTS.items())[:3])):
            self.assertFalse(repair.is_shadow(parts, parts[0], missing))
        # Another car's hub discs do not count for this body.
        parts = car_parts(exact[:2]) + car_parts(exact[2:], owner=1)[1:]
        self.assertFalse(repair.is_shadow(parts, parts[0], PIVOTS))

    def test_command_line_identifies_the_car_from_the_extraction(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            extract = extraction(root)
            fixture(root / 'track.scrm')
            argv = ['repair_shadow.py', str(root / 'track.scrm'), '--out', str(root / 'out.scrm')]
            with mock.patch.object(sys, 'argv', argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                repair.main()
            self.assertFalse((root / 'out.scrm').exists())
            with mock.patch.object(sys, 'argv', argv + ['--extract', str(extract), '--track', 'MAP7']), \
                    redirect_stdout(io.StringIO()):
                repair.main()
            self.assertEqual(read_mesh(root / 'out.scrm')[0][0][8], repair.REVISION)
            other = extraction(root / 'rally', pivots=RALLY_PIVOTS)
            with mock.patch.object(sys, 'argv', argv[:2] + ['--out', str(root / 'refused.scrm'), '--extract', str(other),
                                                           '--track', 'MAP7']), redirect_stdout(io.StringIO()):
                repair.main()
            self.assertFalse((root / 'refused.scrm').exists())

    def test_glass_stays_glass_on_both_sides_of_the_pane(self):
        pane = shadow_mesh.solid_faces([[(0, 0, 0), (1, 0, 0), (0, 1, 0)]], 0xFFFFFFFF)
        pane['pattern'] = 0x8005
        shell = shadow_mesh.glass_shell(pane)
        glass = (shell['pattern'][:, 0] & 0x8000) != 0
        self.assertEqual(int(glass.sum()), 2)
        self.assertAlmostEqual(float(np.ptp(shell['pos'][:, :, 2])), .003, places=6)
        self.assertTrue(np.all(shell['color'][glass] == 0xFFFFFFFF))
        self.assertTrue(np.all(shell['pattern'][glass] == 0x8005))


if __name__ == '__main__':
    unittest.main()
