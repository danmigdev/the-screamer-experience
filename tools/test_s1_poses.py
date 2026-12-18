"""Invented S1 multipart scenery with a fixed base and a turning part."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scr3d
import scrmap
import scrtrack
import s1_poses
import s1_detail


SWAP = np.array([[1, 0, 0], [0, 0, 1], [0, 1, 0]])
TURN = np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]])


def synthetic_poses(track, track_indices=3):
    """SPOS bytes for the track triangle of the synthetic SCRM used in generator tests."""
    header = struct.pack('<4sI8sII', b'SPOS', 1, track.encode('ascii'), track_indices, 1)
    return (header + struct.pack('<III', 0, 3, 2) + struct.pack('<12f', *SWAP.flat, 0, 0, 0)
            + struct.pack('<12f', *np.eye(3).flat, 0, 0, 0) + struct.pack('<12f', *TURN.flat, 0, 0, 0))


class DetailTests(unittest.TestCase):
    @staticmethod
    def placement(obj, x, road=False):
        return scrmap.Instance(obj, x, 0, 0, 0, (obj, int(road)), 1, (0, 0))

    def test_selects_by_geometry_and_location_before_roadside_correction(self):
        def model(height):
            mesh = scr3d.Mesh('example', 10, 0, [(0, 0, 0), (0, height, 0), (3, 0, 0)], [], [])
            return scr3d.Object3D(10, 1, [[mesh]])
        models = [model(1), model(2)]
        full = [self.placement(0, 0, True), self.placement(1, 10), self.placement(1, 20),
                self.placement(0, 30), self.placement(1, 40)]
        low = [self.placement(0, 10), self.placement(0, 42)]
        layout = s1_detail.DetailLayout(models, full, models[::-1], low)
        layout.plants = {1: 0, 4: 1}
        layout.record(0, False, 0, 3)
        layout.record(1, True, 0, 3)
        layout.record(2, False, 3, 6)
        layout.record(3, False, 9, 3)
        layout.record(4, True, 3, 3)
        full[4] = self.placement(1, 39)
        data = layout.encode(full, 12, 18, 2)
        self.assertEqual(struct.unpack_from('<4s5I', data), (b'SLOD', 1, 18, 2, 1, 1))
        self.assertEqual(struct.unpack_from('<4I', data, 24), (3, 9, 15, 3))
        self.assertEqual(struct.unpack_from('<3I4fI', data, 40), (15, 3, 2, 0, 1.5, 0, 0, 1))

    def test_rejects_an_unsafe_span(self):
        m = scr3d.Object3D(1, 1, [[]])
        items = [self.placement(0, 1)]
        layout = s1_detail.DetailLayout([m], items, [], [])
        layout.record(0, False, 3, 6)
        with self.assertRaisesRegex(ValueError, 'span'):
            layout.encode(items, 0, 6, 1)


def _unr():
    model = bytearray(0x324)
    struct.pack_into('<2i', model, 16, 2, 2)
    for k in range(2):
        offset = len(model)
        struct.pack_into('<i', model, 24 + 4 * k, offset)
        mesh = bytearray(0x78)
        vertices = offset + len(mesh) + 36
        struct.pack_into('<10i', mesh, 0, 800, 0, 0, vertices + 18, 3, 1, 0, vertices, 0, -1)
        mesh += struct.pack('<4H5H2x4i', 0, 3, 0, 3, 0, 6, 12, 0, 0, 0, 0, -16384, 0)
        mesh += struct.pack('<9h', 0, 0, 0, 256, 0, 0, 0, 256, 0)
        mesh += struct.pack('<7i', 2, 0, 0, 0, 128, 512 * k, 256)
        for frame in range(2):
            rot = SWAP @ TURN if k and frame else SWAP
            offset3 = np.array([128 + 256 * k * frame, 256, 512 * k])
            mesh += struct.pack('<24h', *(rot * 16384).flat, *offset3,
                                *(rot.T * 16384).flat, *(-offset3 @ rot.T))
        model += mesh
    return struct.pack('<3I', len(model), 1, 0) + model


def _transform(point, matrix):
    return point @ matrix[:9].reshape(3, 3) + matrix[9:]


class PoseTests(unittest.TestCase):
    def setUp(self):
        self.data = _unr()
        self.parts = scr3d.parse_unr(self.data)[0].lods[0]
        self.instance = scrmap.Instance(0, 1280, -256, 512, scrtrack.ANGLE_UNITS // 4, (), 1, (0, 0))

    def collector(self):
        return s1_poses.PoseExport('MAP3', self.data, [self.instance])

    def captured(self):
        poses = self.collector()
        for k, mesh in enumerate(self.parts):
            poses.capture(self.instance, k, mesh, 3 + 3 * k, 3)
        return poses

    def test_static_and_moving_frames_include_yaw_and_translation(self):
        data = self.captured().encode(12)
        self.assertEqual(struct.unpack_from('<4sI8sII', data), (b'SPOS', 1, b'MAP3' + bytes(4), 12, 2))
        offset = 24
        for k, mesh in enumerate(self.parts):
            self.assertEqual(struct.unpack_from('<III', data, offset), (3 + 3 * k, 3, 2))
            to_local, pose0, pose1 = np.frombuffer(data, '<f4', 36, offset + 12).reshape(3, 12)
            offset += 12 + 3 * 48
            self.assertAlmostEqual(np.linalg.det(to_local[:9].reshape(3, 3)), -1.0)
            point = np.array([1.0, 2.0, -3.0])
            static = scrtrack.transform(point * 256 + mesh.position, self.instance)
            local = _transform(np.array(static) / 256, to_local)
            np.testing.assert_allclose(local, [1, -3, 2], atol=1e-6)
            # The quarter-turn placement maps (x, y, z) to (-z, y, x) before the shift.
            np.testing.assert_allclose(_transform(local, pose0), [3 - 2 * k, -3, 3.5], atol=1e-6)
            if k:
                np.testing.assert_allclose(_transform(local, pose1), [4, -3, 5.5], atol=1e-6)
            else:
                np.testing.assert_array_equal(pose1, pose0)
        self.assertEqual(offset, len(data))

    def test_each_placement_has_its_own_blocks(self):
        other = scrmap.Instance(0, 768, -256, 0, 0, (), 1, (0, 0))
        poses = s1_poses.PoseExport('MAP4', self.data, [self.instance, other])
        for i, placement in enumerate([self.instance, other]):
            for k, part in enumerate(self.parts):
                poses.capture(placement, k, part, 6 * i + 3 * k, 3)
        data = poses.encode(12)
        self.assertEqual(struct.unpack_from('<I', data, 20)[0], 4)
        self.assertNotEqual(data[36:84], data[348:396])

    def test_write_only_sidecar_and_check_final_index_buffer(self):
        part = ('track', 3, 12, 0)
        indices = list(range(15))
        header = struct.pack('<4s8I6f', b'SCRM', 5, 15, 15, 1, 256, 1, 1, 0, *([0.0] * 6))
        record = struct.pack('<32s3I20x', b'track', *part[1:])
        scene = header + record + bytes(15 * 48) + struct.pack('<15I', *indices) + bytes(1024)
        with tempfile.TemporaryDirectory() as tmp:
            track = Path(tmp) / 'MAP3.scrm'
            track.write_bytes(scene)
            poses = self.captured()
            poses.write(track, part, indices)
            sidecar = Path(tmp) / 'MAP3_poses.bin'
            self.assertEqual(sidecar.read_bytes(), poses.encode(12))
            self.assertEqual(track.read_bytes(), scene)
            indices[6] = 2
            with self.assertRaises(ValueError):
                poses.write(track, part, indices)
            self.assertEqual(sidecar.read_bytes(), poses.encode(12))

    def test_rejects_bad_counts_offsets_matrices_and_inverse(self):
        obj = 12
        mesh = obj + 0x324
        position = obj + struct.unpack_from('<i', self.data, mesh + 12)[0]
        for at, fmt, value in ((0, 'I', 0), (8, 'I', len(self.data)), (obj + 16, 'i', 4097),
                               (obj + 20, 'i', 66), (obj + 24, 'i', -1), (mesh + 12, 'i', len(self.data)),
                               (position, 'i', 3), (position + 28, 'h', 0), (position + 28, 'h', -16384),
                               (position + 28 + 24 + 18, 'h', 0)):
            bad = bytearray(self.data)
            struct.pack_into('<' + fmt, bad, at, value)
            with self.subTest(offset=at, value=value), self.assertRaises(ValueError):
                s1_poses.PoseExport('MAP3', bad, [self.instance])

    def test_rejects_incomplete_or_overlapping_ranges(self):
        poses = self.collector()
        poses.capture(self.instance, 0, self.parts[0], 0, 3)
        with self.assertRaises(ValueError):
            poses.encode(6)
        with self.assertRaises(ValueError):
            poses.capture(self.instance, 0, self.parts[0], 3, 3)
        with self.assertRaises(ValueError):
            poses.capture(self.instance, 1, self.parts[1], 0, 3)
        with self.assertRaises(ValueError):
            self.captured().encode(6)
        with self.assertRaises(ValueError):
            self.collector().capture(self.instance, 0, self.parts[1], 0, 3)


if __name__ == '__main__':
    unittest.main()
