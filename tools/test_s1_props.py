"""Invented race layouts, model rows and slalom gates. No game files or GPU."""
from pathlib import Path
import math
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import content_index
import s1_generate
import s1_drive_data
import s1_props as props
from test_animation_integration import synthetic_track
from test_s1_scenery import synthetic_sources


def synthetic_props(track):
    """Small SPRP v1 for the installation and generation receipt tests."""
    data = props.HEADER.pack(b'SPRP', 1, track.encode(), 256, 9, 4, 4, 1, 3, 3, 1, 1, 1, 2, 1)
    for x, y in ((-1, 0), (0, 1), (1, 0)):
        data += struct.pack('<8f4I', x, y, 0, 0, 0, 1, x, y, 0xFFFFFFFF, 0x10005, 0, 0)
    data += struct.pack('<5I', 0, 1, 2, 0, 3)
    for x in (11, 12, 4, 8):
        data += props.PLACEMENT.pack(x, 0, 3, 0, 0, 1)
    data += props.GATE.pack(6, 3, 1, 7, 0, 1)
    return data + struct.pack('<4I', 0, 0, 4, 4) + bytes(range(64))


def points(*rows):
    return struct.pack('<ii', len(rows), 0) + b''.join(
        struct.pack('<14i', 1, x, z, model, 0, x, z, 0, x, z, 0, 0, 0, 0) for x, z, model in rows)


def markers(*rows):
    return struct.pack('<I', len(rows)) + b''.join(
        struct.pack('<iiffiiii', 750, 0, 0, 0, bonus, x, 0, z) for x, z, bonus in rows)


class Road:
    def heights(self, x, z):
        return [] if x < 0 else [512 + x / 2]


class PropsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.extract = self.root / 'extracted'
        self.out = self.root / 'content'
        self.out.mkdir()
        self.scrm = self.out / 'MAP2.scrm'
        self.scrm.write_bytes(synthetic_track())
        files = synthetic_sources('MAP2')
        for name in ('B', 'C', 'D', 'E'):
            files['MAP2H/' + name + '.3DX'] = files['MAP2H/SAMPLE.3DX']
        for layout in ('MAP2', 'MAP2I'):
            stem = layout + '/MAP2'
            files[stem + 'DAT.DTR'] = b'OSTACLES\nssample sb sc\nsSample sd se\nEND_LIST\n'
            for i, letter in enumerate('ABCDE'):
                refill = 61 + i if layout == 'MAP2' else 41 + i
                files[stem + letter + '.DTR'] = f'TRACK_DATA\nd0 d1 d9 d{refill}\nEND_LIST\n'.encode()
            files[stem + 'OST.SPL'] = points((-70, 52, 0), (512, 256, 1))
            files[stem + 'CNG.SPL'] = points((14 if layout == 'MAP2' else 17, -83, 0))
            files[stem + 'SLA.SPL'] = points((2048, 41, 1), (290, 1092, 0), (290, -1000, 0), (4160, 48, 1))
            files[stem + 'SLA.MRK'] = markers((292, 55, 8), (3171, 19, 9))
        for name, blob in files.items():
            path = self.extract / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)

    def generate(self):
        geometry = (Road(), [(0, 0, math.pi - 0.6)])
        with mock.patch.object(props, '_geometry', return_value=geometry):
            props.generate(self.extract, 'MAP2', self.out, ['--cpu-upscale'])
        return (self.out / 'MAP2_props.bin').read_bytes()

    def test_isolated_models_and_hd_with_stable_placement_indices(self):
        track = self.scrm.read_bytes()
        data = self.generate()
        reverse = (self.out / 'MAP2I_props.bin').read_bytes()
        self.assertEqual(self.generate(), data)
        self.assertEqual(self.scrm.read_bytes(), track)
        self.assertEqual({p.name for p in self.out.iterdir()}, {'MAP2.scrm', 'MAP2_props.bin', 'MAP2I_props.bin'})
        magic, version, name, w, h, tw, th, tiles, nv, ni, nm, *counts = props.HEADER.unpack_from(data)
        self.assertEqual((magic, version, name, w, h), (b'SPRP', 3, b'MAP2' + bytes(4), 256, 9))
        self.assertEqual((tiles, nv, ni, nm, counts), (1, 36, 36, 6, [2, 1, 4, 2]))
        start = props.HEADER.size + props.REFILLS.size
        self.assertEqual(props.REFILLS.unpack_from(data, props.HEADER.size), tuple(range(61, 66)))
        self.assertEqual(props.REFILLS.unpack_from(reverse, props.HEADER.size), tuple(range(41, 46)))
        vertices = [struct.unpack_from('<8f4I', data, start + i * 48) for i in range(nv)]
        self.assertEqual(min(v[1] for v in vertices), 0)
        self.assertEqual({v[9] for v in vertices}, {0, 0x10006})
        part = start + nv * 48 + ni * 4
        self.assertEqual(list(struct.iter_unpack('<II', data[part:part + nm * 8])),
                         [(6 * i, 6) for i in range(nm)])
        offset = part + nm * 8
        self.assertEqual(props.PLACEMENT.unpack_from(data, offset)[-1], 0)
        x, y, z, yaw, model, supported = props.PLACEMENT.unpack_from(data, offset + 24)
        self.assertEqual((x, y, z, model, supported), (2, 3, 1, 1, 1))
        self.assertAlmostEqual(yaw, 0.6, places=5)
        self.assertAlmostEqual(props.PLACEMENT.unpack_from(reverse, offset + 24)[3], yaw - math.pi, places=5)
        self.assertNotEqual(data[offset + 48:offset + 52], reverse[offset + 48:offset + 52])
        gate = offset + 7 * 24
        a, b = [props.GATE.unpack_from(data, gate + 24 * i) for i in range(2)]
        self.assertEqual((a[3], set(a[4:]), b[3], set(b[4:])), (8, {1, 2}, 9, {0, 3}))
        self.assertEqual(props.PLACEMENT.unpack_from(data, offset + 4 * 24)[3],
                         props.PLACEMENT.unpack_from(data, offset + 5 * 24)[3])
        self.assertEqual(struct.unpack_from('<I', data, gate + 48 + 8)[0], 8)
        self.assertEqual(len(data) - gate - 64, tw * th * 4)
        self.assertTrue(any(data[-tw * th * 4:]))
        self.assertEqual(data[-tw * th * 4:], reverse[-tw * th * 4:])

    def test_source_rows_stay_ordered_within_each_set(self):
        with mock.patch.object(props, '_models', wraps=props._models) as emit:
            self.generate()
        self.assertEqual(emit.call_args.args[2],
                         ['SAMPLE.3DX', 'SAMPLE.3DX', 'B.3DX', 'D.3DX', 'C.3DX', 'E.3DX'])
        (self.extract / 'MAP2H/E.3DX').unlink()
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.generate()

    def test_three_complete_columns_required_only_for_current_format(self):
        path = self.out / 'MAP2_props.bin'
        v1 = synthetic_props('MAP2')
        v2 = v1[:4] + struct.pack('<I', 2) + v1[8:64] + struct.pack('<5f', 1, 2, 3, 4, 5) + v1[64:]
        path.write_bytes(v2)
        props.check_header(path, 'MAP2', 256, 9)
        for version in (3, 4):
            path.write_bytes(v2[:4] + struct.pack('<I', version) + v2[8:])
            with self.assertRaises(ValueError):
                props.check_header(path, 'MAP2', 256, 9)

    def test_special_refills_are_bounded(self):
        path = self.extract / 'MAP2' / 'MAP2A.DTR'
        for extra in ('', ' d0', ' d-1', ' d3601'):
            path.write_text(f'TRACK_DATA\nd0 d1 d9{extra}\nEND_LIST\n', encoding='ascii')
            with self.assertRaises((ValueError, s1_drive_data.DriveDataError)):
                self.generate()

    def test_legacy_and_index_header_guards(self):
        self.assertNotIn('props', content_index.s1_sidecars(self.scrm, self.out))
        path = self.out / 'MAP2_props.bin'
        good = synthetic_props('MAP2')
        path.write_bytes(good)
        self.assertEqual(content_index.s1_sidecars(self.scrm, self.out)['props'], path)
        for bad in (synthetic_props('MAP2I'), good[:-1], good + b'x', good[:4] + bytes(4) + good[8:],
                    good[:20] + bytes(4) + good[24:], good[:60] + bytes(4) + good[64:]):
            path.write_bytes(bad)
            with self.assertRaises(ValueError):
                content_index.s1_sidecars(self.scrm, self.out)
        with self.assertRaises(ValueError):
            content_index.s1_sidecars(self.scrm, self.out, {'props': 'MAP3_props.bin'})

    def test_bad_rows_points_and_pairs_stop_both_directions(self):
        for suffix, bad in (('DAT.DTR', b'OSTACLES\ns../a sb sc\nEND_LIST\n'),
                            ('DAT.DTR', b'OSTACLES\nssample sb sc\nsSample sd sb\nEND_LIST\n'),
                            ('DAT.DTR', b'OSTACLES\nssample sb s../c\nEND_LIST\n'),
                            ('OST.SPL', points((5, 6, 2))),
                            ('OST.SPL', points((5, 6, 4))), ('CNG.SPL', points((8, 7, 0)) + b'x'),
                            ('SLA.SPL', points((7, 99, 0))), ('SLA.MRK', markers((0, 0, 8), (0, 0, 9))),
                            ('SLA.MRK', markers((292, 55, 0), (3171, 19, 9)))):
            with self.subTest(suffix=suffix):
                member = self.extract / 'MAP2I' / ('MAP2' + suffix)
                original = member.read_bytes()
                member.write_bytes(bad)
                with self.assertRaises(ValueError):
                    self.generate()
                self.assertEqual(list(self.out.iterdir()), [self.scrm])
                member.write_bytes(original)

    def test_cpu_and_verified_network_args_are_disjoint(self):
        cpu = s1_generate.load_recipe(s1_generate.CPU_RECIPE_PATH)
        gpu = s1_generate.load_recipe()
        args = ('props', self.extract, self.out, self.root)
        self.assertIn('--cpu-upscale', s1_generate.stage_arguments(*args, cpu))
        with self.assertRaises(ValueError):
            s1_generate.stage_arguments(*args, gpu)
        selected = s1_generate.stage_arguments(*args, gpu, self.root)
        self.assertNotIn('--cpu-upscale', selected)
        self.assertEqual(selected[-2:], ['--model', gpu['upscaler']['model']])


if __name__ == '__main__':
    unittest.main()
