"""Invented DTR records, SPL paths and 3DX parts for the local moving scenery exporter."""
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import flipbook
import s1_scenery as scenery
from test_animation_integration import synthetic_track


def _spline(links, start=0):
    data = bytearray(struct.pack('<2i', len(links), start))
    for i, link in enumerate(links):
        x, y, z = (i + 1) * 256, (7 - i) * 256, -(i + 3) * 256
        data += struct.pack('<14i', 1, x, z, y, link, x - 128, z + 64, 0, x + 256, z - 128, 0, 0, 0, 0)
    return bytes(data)


def _model():
    """Two translated triangles, one animated and one flat, in one LOD."""
    data = bytearray(0x324)
    struct.pack_into('<ii', data, 0x10, -1, 2)
    for part in range(2):
        offset = len(data)
        struct.pack_into('<i', data, 0x18 + part * 4, offset)
        mesh = bytearray(0x78)
        position = offset + len(mesh) + 36
        struct.pack_into('<10i', mesh, 0, 500, 0, 0, position, 3, 1, 0, position + 28, 0, position + 46)
        mesh += struct.pack('<4H5H2x4i', 0, 3, part * 16, 3, 0, 6, 12, 0, 0, 0, 0, -16384, 0)
        mesh += struct.pack('<16x3i', 128, 256, part * 512)
        mesh += struct.pack('<9h', 0, 0, 0, 256, 0, 0, 0, 256, 0)
        mesh += struct.pack('<9H', 0, 0, 0, 255, 0, 0, 0, 255, 0)
        data += mesh
    return bytes(data)


def synthetic_sources(track):
    """Return {relative member: bytes} for use with test_animation_integration.synthetic_track()."""
    dtr = (b'ANIMATIONS\n* model speed path sound\n'
           b'ssample f768 d1 d0 * first moving object\nsanchor f0 d0 d0\nsSample f384 d2 d0\nEND_LIST\n'
           b'SOUND_FX\nstone d0 d0 d0 d0 d0 d0\nEND_LIST\n')
    paths = _spline([0]) + _spline([2, 0, 1], start=1) + _spline([1, 0])
    mlb = bytearray(1024)
    struct.pack_into('<8i', mlb, 0, 64, 32, 1, 1, 128, 0, 0, 0)
    struct.pack_into('<7i', mlb, 32, 5, 0, 320, 128, 64, 96, 128)
    return {f'{track}/{track}DAT.DTR': dtr, f'{track}/{track}ANM.SPL': paths,
            f'{track}H/SAMPLE.3DX': _model(), f'{track}H/{track}.MLB': bytes(mlb),
            f'{track}H/{track}.COL': bytes(range(64)) * 12}


def synthetic_motion(root, track):
    """Emit the real format for a sibling synthetic_track() using invented members."""
    extract = root.parent/('motion-source-'+track)
    for name, blob in synthetic_sources(track).items():
        path = extract/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    return scenery.build(extract, track, root/(track+'.scrm'))


class SceneryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.extract = self.root / 'extract'
        self.scrm = self.root / 'MAP2.scrm'
        self.scrm.write_bytes(synthetic_track())
        self.out = self.root / 'MAP2_motion.bin'
        for name, blob in synthetic_sources('MAP2').items():
            path = self.extract / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)

    def generate(self):
        scenery.generate(self.extract, 'MAP2', self.out)
        return self.out.read_bytes()

    def test_geometry_object_ranges_and_linked_nodes(self):
        data = self.generate()
        self.assertEqual(struct.unpack_from('<4sI8s6I', data), (b'SMOT', 1, b'MAP2' + bytes(4), 256, 9, 1, 12, 12, 2))
        first = struct.unpack_from('<8f4I', data, 40)
        self.assertEqual(first[:3], (0.5, 1.0, 0.0))
        self.assertEqual(first[9:], (6, 320, 65537))
        self.assertEqual(struct.unpack_from('<2f', data, 40 + 48 + 24), (255.0, 0.0))
        second = struct.unpack_from('<8f4I', data, 40 + 3 * 48)
        self.assertEqual(second[:3], (0.5, 1.0, 2.0))
        self.assertEqual(second[9:], (0, 0, 0))
        offset = 40 + 12 * 48
        self.assertEqual(struct.unpack_from('<12I', data, offset), tuple(range(12)))
        offset += 12 * 4
        atlas = np.zeros((10, 256, 4), dtype=np.uint8)
        atlas[9] = np.frombuffer(data, np.uint8, 1024, offset).reshape(256, 4)
        sequence = flipbook.atlas_sequence(atlas, first[10], first[11], first[8])
        self.assertEqual([base for base, _ in sequence], [320, 128, 64, 96, 128])
        offset += 1024
        self.assertEqual(struct.unpack_from('<IIIf', data, offset), (0, 6, 3, 3.0))
        offset += 16
        self.assertEqual(struct.unpack_from('<7f', data, offset), (2, 6, -4, 1.5, -3.75, 3, -4.5))
        self.assertEqual([struct.unpack_from('<f', data, offset + 28 * i)[0] for i in range(3)], [2, 1, 3])
        offset += 3 * 28
        self.assertEqual(struct.unpack_from('<IIIf', data, offset), (6, 6, 2, 1.5))
        self.assertEqual(len(data), offset + 16 + 2 * 28)
        self.assertEqual(self.generate(), data)
        self.assertEqual(self.scrm.read_bytes(), synthetic_track())

    def test_cli_and_no_extra_frame_rows_for_static_materials(self):
        path = self.extract / 'MAP2H/MAP2.MLB'
        mlb = bytearray(path.read_bytes())
        struct.pack_into('<i', mlb, 32, 1)
        path.write_bytes(mlb)
        scenery.main(['--extract', str(self.extract), '--track', 'map2', '--out', str(self.out)])
        self.assertEqual(struct.unpack_from('<I', self.out.read_bytes(), 24), (0,))

    def test_invalid_animation_reference_or_speed(self):
        path = self.extract / 'MAP2/MAP2DAT.DTR'
        original = path.read_bytes()
        for bad in (b's../file f1 d0 d0', b's..\\file f2 d0 d0', b'sCON f1 d1 d0', b'ssample f1 d4 d0',
                    b'ssample f1 d-1 d0', b'ssample f1 d1 d1', b'ssample fnan d1 d0', b'ssample f-1 d1 d0',
                    b'ssample f1e12 d1 d0', b'ssample f1e-80 d1 d0', b'ssample f1 d1', b'ssample f1 d0 d0'):
            path.write_bytes(original.replace(b'ssample f768 d1 d0', bad))
            with self.subTest(row=bad), self.assertRaises(ValueError):
                self.generate()
        self.assertFalse(self.out.exists())

    def test_invalid_spline_and_geometry_inputs_leave_previous_output_intact(self):
        valid = self.generate()
        path = self.extract / 'MAP2/MAP2ANM.SPL'
        original = path.read_bytes()
        for bad in (original[:-1], original + b'?', _spline([1, 1]), _spline([1, 0], start=-1), _spline([1, 3])):
            path.write_bytes(bad)
            with self.subTest(length=len(bad)), self.assertRaises(ValueError):
                self.generate()
        path.write_bytes(original)
        for name, offset, value in (('SAMPLE.3DX', 0x14, 0), ('MAP2.MLB', 32, 8000), ('MAP2.MLB', 48, -1),
                                    ('MAP2.MLB', 8, 256), ('MAP2.COL', 0, 255)):
            path = self.extract / 'MAP2H' / name
            valid_member = path.read_bytes()
            bad = bytearray(valid_member)
            struct.pack_into('<i', bad, offset, value)
            path.write_bytes(bad)
            with self.subTest(member=name, offset=offset), self.assertRaises(ValueError):
                self.generate()
            path.write_bytes(valid_member)
        self.assertEqual(self.out.read_bytes(), valid)

    def test_invalid_scene_and_output(self):
        with self.assertRaises(ValueError):
            scenery.build(self.extract, 'MAP3', self.scrm)
        with self.assertRaises(ValueError):
            scenery.generate(self.extract, 'MAP2I', self.out)
        with self.assertRaises(ValueError):
            scenery.generate(self.extract, 'MAP2', self.scrm)
        with mock.patch.object(scenery, 'MAX_ROWS', 9), self.assertRaises(ValueError):
            self.generate()
        self.scrm.write_bytes(self.scrm.read_bytes()[:64])
        with mock.patch.object(sys, 'stderr', io.StringIO()), self.assertRaises(SystemExit) as failure:
            scenery.main(['--extract', str(self.extract), '--track', 'MAP2', '--out', str(self.out)])
        self.assertEqual(failure.exception.code, 2)
        self.assertFalse(self.out.exists())


if __name__ == '__main__':
    unittest.main()
