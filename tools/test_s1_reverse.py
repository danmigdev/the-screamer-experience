"""Reversed layouts built entirely from invented tracks, paths and sidecars."""
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_track
import hd_textures
import hud_assets
import s1_poses
import s1_reverse
import s1_scenery
import scrtrack
from test_animation_integration import synthetic_track, write_synthetic_hd
from test_hud_assets import write_minimal_hud
from test_s1_drive_data import mmp, spl, unr
from test_s1_poses import SWAP, TURN, synthetic_poses
from test_s1_scenery import synthetic_sources


def paired_sources(root):
    gfx, forward, reverse = root / 'MAP2H', root / 'MAP2', root / 'MAP2I'
    for folder in (gfx, forward, reverse):
        folder.mkdir(parents=True)
    for name, payload in synthetic_sources('MAP2').items():
        (root / name).write_bytes(payload)
        if name.startswith('MAP2/'):
            (reverse / Path(name).name).write_bytes(payload)
    # One elevated road with two independent starting positions each way.
    corners = [(-4096, -4096), (4096, -4096), (4096, 4096), (-4096, 4096)]
    model = bytearray(unr([('road', corners)]))
    # Give the invented model a pair of authored poses.
    struct.pack_into('<i', model, 12 + 16, 2)
    struct.pack_into('<i', model, 12 + 0x324 + 12, len(model) - 12)
    model += struct.pack('<7i', 2, 0, 0, 0, 0, 0, 0)
    for rotation in (SWAP, SWAP @ TURN):
        model += struct.pack('<24h', *(rotation * 16384).flat, 0, 0, 0, *(rotation.T * 16384).flat, 0, 0, 0)
    struct.pack_into('<I', model, 0, len(model) - 12)
    (gfx / 'MAP2.UNR').write_bytes(model)
    layout = bytearray(mmp([(0, 0, 0)], [], []))
    struct.pack_into('<i', layout, 2048 + 40 + 12, 3 * 256)
    (gfx / 'MAP2.MMP').write_bytes(layout)
    line = [(0, 0), (0, 2048), (2048, 2048), (2048, 0)]
    (forward / 'MAP2OPP.SPL').write_bytes(spl(line) + spl([(x + 256, z) for x, z in line]))
    other = [(0, 128), (1024, -256), (1536, 256), (1536, 1536), (0, 1536)]
    second = bytearray(spl([(x - 256, z) for x, z in other]))
    struct.pack_into('<i', second, 4, 2)  # its linked start differs from the first record
    (reverse / 'MAP2OPP.SPL').write_bytes(spl(other) + second)


def forward_files(root, out):
    header = bytearray(synthetic_track()[:-68])  # replace the four placeholder points
    struct.pack_into('<I', header, 28, 2)
    objects, instances = scrtrack.load_track(root, 'MAP2')
    road = export_track.RoadHeight(objects, instances)
    lines = export_track.spline_paths(root, 'MAP2', road)
    paths = b''.join(struct.pack('<I', len(line)) + b''.join(struct.pack('<4f', *p) for p in line) for line in lines)
    scrm = out / 'MAP2.scrm'
    scrm.write_bytes(header + paths + b'VEG1\x08\x00\x00\x00SURF\x08\x00\x00\x00')
    (out / 'MAP2_motion.bin').write_bytes(s1_scenery.build(root, 'MAP2', scrm))
    poses = s1_poses.PoseExport('MAP2', (root / 'MAP2H/MAP2.UNR').read_bytes(), instances)
    poses.capture(instances[0], 0, objects[0].lods[0][0], 0, 3)
    (out / 'MAP2_poses.bin').write_bytes(poses.encode(3))
    cockpit = (struct.pack('<4s6I', b'SCKP', 2, 1, 1, 3, 3, 1) + bytes(256)
               + struct.pack('<32s4I12f', b'sample', 0, 1, 0, 3, *([0.] * 12))
               + bytes(3 * 48) + struct.pack('<3I', 0, 1, 2) + bytes(1024))
    (out / 'MAP2_cockpit.bin').write_bytes(cockpit)
    (out / 'MAP2_lights.bin').write_bytes(struct.pack('<4s3I', b'SCFX', 1, 1, 80) + bytes(80))
    (out / 'MAP2_lamps.json').write_text('{"track":"MAP2"}\n')
    write_synthetic_hd(out, 'MAP2')
    write_minimal_hud(out, 'MAP2', per_track=True)


class ReverseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.source = Path(temp.name) / 'source'
        cls.content = Path(temp.name) / 'content'
        cls.content.mkdir()
        paired_sources(cls.source)
        forward_files(cls.source, cls.content)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.extract = Path(shutil.copytree(self.source, Path(temp.name) / 'extract'))
        self.out = Path(shutil.copytree(self.content, Path(temp.name) / 'content'))

    def generate(self):
        s1_reverse.generate(self.extract, 'MAP2I', self.out)

    def test_only_lines_change_and_heights_come_from_the_road(self):
        self.generate()
        for src in self.content.iterdir():
            self.assertEqual((self.out / src.name).read_bytes(), src.read_bytes())
        old, new = [(self.out / name).read_bytes() for name in ('MAP2.scrm', 'MAP2I.scrm')]
        start = len(synthetic_track()) - 68
        self.assertEqual(new[:start], old[:start])
        self.assertNotEqual(new[start:], old[start:])
        offset = start
        for x, z in ((0, 0.5), (5, 1)):
            count, = struct.unpack_from('<I', new, offset)
            self.assertGreater(count, 4)
            points = list(struct.iter_unpack('<4f', new[offset + 4:offset + 4 + 16 * count]))
            self.assertEqual(points[0][:3], (x, 3, z))
            self.assertAlmostEqual(points[0][3], 0)
            self.assertTrue(all(p[1] == 3 for p in points))
            offset += 4 + 16 * count
        self.assertEqual(new[offset:], old[-16:])
        self.assertFalse((self.out / 'MAP2I_drive.json').exists())
        self.assertFalse((self.out / 'MAP2I_cameras.json').exists())

    def test_sidecar_identity_radar_provenance_and_independent_copies(self):
        self.generate()
        for suffix in ('_motion.bin', '_poses.bin'):
            a, b = [(self.out / (t + suffix)).read_bytes() for t in ('MAP2', 'MAP2I')]
            self.assertEqual(b, a[:8] + struct.pack('<8s', b'MAP2I') + a[16:])
        for suffix in ('_cockpit.bin', '_lights.bin', '_hud.png'):
            a, b = [self.out / (t + suffix) for t in ('MAP2', 'MAP2I')]
            self.assertEqual(a.read_bytes(), b.read_bytes())
            self.assertFalse(a.samefile(b))
        self.assertEqual(json.loads((self.out / 'MAP2I_lamps.json').read_bytes())['track'], 'MAP2I')
        self.assertFalse(list(self.out.glob('MAP2I_hd*')))
        metadata = json.loads((self.out / 'MAP2_hd_materials.json').read_bytes())
        self.assertEqual(metadata['track'], 'MAP2')
        expected = dict(metadata, track='MAP2I', atlas='MAP2I_hd.png')
        self.assertEqual(hd_textures.validate_animations(self.out / 'MAP2I.scrm', self.out / 'MAP2_hd.bin',
                                                        expected, metadata['atlas_size']), 1)
        hud = s1_reverse.validate_hud(self.out, 'MAP2I')
        self.assertEqual(hud['sources'], hud_assets.required_for('MAP2'))
        self.assertEqual(hud['radar_walls'], [{'track': 'MAP2I', 'segments': 2}])
        (self.out / 'MAP2I_hud.bin').write_bytes((self.out / 'MAP2_hud.bin').read_bytes())
        with self.assertRaises(ValueError):
            s1_reverse.validate_hud(self.out, 'MAP2I')

    def test_refuses_stale_or_truncated_paired_files_before_writing(self):
        for suffix in s1_reverse.REQUIRED + ('_lights.bin', '_lamps.json'):
            src = self.out / ('MAP2' + suffix)
            original = src.read_bytes()
            with self.subTest(suffix=suffix):
                src.write_bytes(original[:7])
                with self.assertRaises((ValueError, OSError)):
                    self.generate()
                self.assertFalse(list(self.out.glob('MAP2I*')))
            src.write_bytes(original)
        (self.out / 'MAP2_poses.bin').unlink()
        with self.assertRaisesRegex(ValueError, 'MAP2_poses.bin'):
            self.generate()

    def test_refuses_stale_forward_paths_broken_links_and_shared_source_changes(self):
        for name in ('MAP2DAT.DTR', 'MAP2ANM.SPL'):
            path = self.extract / 'MAP2I' / name
            data = path.read_bytes()
            path.write_bytes(data + b'x')
            with self.assertRaisesRegex(ValueError, 'Reverse scenery differs'):
                self.generate()
            path.write_bytes(data)
        source = self.extract / 'MAP2I' / 'MAP2OPP.SPL'
        original = source.read_bytes()
        broken = bytearray(original)
        struct.pack_into('<i', broken, 8 + 16, 0)
        forward = self.extract / 'MAP2' / 'MAP2OPP.SPL'
        for invalid in (broken, original[:-1], forward.read_bytes()):
            source.write_bytes(invalid)
            with self.assertRaises(ValueError):
                self.generate()
        source.write_bytes(original)
        forward.write_bytes(original)
        with self.assertRaisesRegex(ValueError, 'Forward SCRM'):
            self.generate()
        self.assertFalse(list(self.out.glob('MAP2I*')))

    def test_refuses_cross_track_and_occupied_outputs(self):
        for track in ('MAP2', 'MAP2X', 'MAP7I', '../MAP2I'):
            with self.assertRaises(ValueError):
                s1_reverse.generate(self.extract, track, self.out)
        path = self.out / 'MAP2_poses.bin'
        path.write_bytes(synthetic_poses('MAP2'))  # right name and range, wrong placement
        with self.assertRaisesRegex(ValueError, 'Pose sidecar differs'):
            self.generate()
        path.write_bytes(synthetic_poses('MAP1'))
        with self.assertRaisesRegex(ValueError, 'Pose sidecar'):
            self.generate()
        path.write_bytes(synthetic_poses('MAP2', track_indices=6))
        with self.assertRaisesRegex(ValueError, 'Pose sidecar'):
            self.generate()
        occupied = self.out / 'MAP2I_hud.png'
        occupied.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):
            self.generate()
        self.assertEqual(occupied.read_bytes(), b'keep')
        self.assertEqual(list(self.out.glob('MAP2I*')), [occupied])

    def test_refuses_stale_reverse_hd_or_misidentified_forward_pack(self):
        for suffix in ('_hd.bin', '_hd.png', '_hd_panes.png', '_hd_materials.json'):
            stale = self.out / ('MAP2I' + suffix)
            stale.write_bytes(b'old HD')
            with self.assertRaisesRegex(FileExistsError, 'forward HD pack'):
                self.generate()
            self.assertEqual(stale.read_bytes(), b'old HD')
            stale.unlink()
        metadata = self.out / 'MAP2_hd_materials.json'
        data = json.loads(metadata.read_bytes())
        data['track'] = 'MAP1'
        metadata.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'HD metadata'):
            self.generate()
        self.assertFalse(list(self.out.glob('MAP2I*')))


if __name__ == '__main__':
    unittest.main()
