"""Synthetic tests of the S1 camera-post sidecar (tools/s1_cameras.py) and its generation stage.

Invented spline files only (no original post, track or value): the posts in the links' order, metres, the close-in
code from the height's last digit, the replay set optional, and the checks that refuse a malformed file.
"""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s1_cameras  # noqa: E402
import s1_generate as generation  # noqa: E402


def spline(posts, start=0, links=None, kind=1, handles=None):
    """One camera spline: posts (x, y, z) in units, linked in the given order (default: file order, closed)."""
    n = len(posts)
    data = struct.pack('<2i', n, start)
    for k, (x, y, z) in enumerate(posts):
        nxt = links[k] if links is not None else (k + 1) % n
        hx, hz = handles[k] if handles is not None else (x, z)
        data += struct.pack('<14i', kind, x, z, y, nxt, hx, hz, 0, hx, hz, 0, 0, 0, 0)
    return data


def write_track(root, track='MAP1', cam=None, rpl=None):
    folder = Path(root)/track
    folder.mkdir(parents=True, exist_ok=True)
    if cam is not None:
        (folder/f'{track}CAM.SPL').write_bytes(cam)
    if rpl is not None:
        (folder/f'{track}RPL.SPL').write_bytes(rpl)
    return Path(root)


POSTS = [(256, 512, 0), (2560, 1281, 256), (-512, 770, 5120), (1024, -1532, 2560)]  # codes 2 1 0 2: invented


class CameraSidecarTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tse-s1-cameras-test-')
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def build(self, **kwargs):
        return s1_cameras.build(str(write_track(self.root/'x', **kwargs)), 'MAP1')

    def test_posts_in_link_order_with_metres_and_codes(self):
        # Linked 0 -> 2 -> 1 -> 3 -> 0 from start node 0.
        data = self.build(cam=spline(POSTS, links=[2, 3, 1, 0]), rpl=spline(POSTS[:2]))
        self.assertEqual((data['format'], data['version'], data['track']), ('tse-s1-cameras', 1, 'MAP1'))
        self.assertEqual([p['id'] for p in data['attract']], [0, 2, 1, 3])
        first = data['attract'][0]
        self.assertEqual((first['x'], first['y'], first['z']), (1.0, 2.0, 0.0))
        self.assertEqual([p['close_in'] for p in data['attract']], [2, 0, 1, 2])
        self.assertEqual(data['attract'][1]['y'], 770 / 256)  # the stored height, its code digit included
        self.assertEqual(len(data['replay']), 2)
        self.assertEqual([s['file'] for s in data['sources']], ['MAP1/MAP1CAM.SPL', 'MAP1/MAP1RPL.SPL'])

    def test_start_node_and_missing_replay(self):
        data = self.build(cam=spline(POSTS, start=2))
        self.assertEqual([p['id'] for p in data['attract']], [2, 3, 0, 1])
        self.assertEqual(data['replay'], [])
        self.assertEqual([s['file'] for s in data['sources']], ['MAP1/MAP1CAM.SPL'])

    def test_reversed_track_reads_its_own_archive_folder(self):
        # A reversed track's archive (MAP1I) names its members after the forward track: MAP1I/MAP1CAM.SPL.
        folder = self.root/'rev'/'MAP1I'
        folder.mkdir(parents=True)
        (folder/'MAP1CAM.SPL').write_bytes(spline(POSTS[:2]))
        data = s1_cameras.build(str(self.root/'rev'), 'MAP1I')
        self.assertEqual(data['track'], 'MAP1I')
        self.assertEqual([s['file'] for s in data['sources']], ['MAP1I/MAP1CAM.SPL'])
        self.assertEqual(len(data['attract']), 2)

    def test_written_file_is_one_post_per_line_and_valid(self):
        out = self.root/'MAP1_cameras.json'
        s1_cameras.write(self.build(cam=spline(POSTS), rpl=spline(POSTS)), str(out))
        text = out.read_text(encoding='utf-8')
        data = json.loads(text)
        self.assertEqual(len(data['attract']), 4)
        self.assertEqual(sum(1 for line in text.splitlines() if line.strip().startswith('{"id"')), 8)
        self.assertNotIn('\r\n', text)

    def test_malformed_files_are_refused(self):
        cases = {
            'no attract file': dict(rpl=spline(POSTS)),
            'two splines': dict(cam=spline(POSTS) + spline(POSTS)),
            'broken links': dict(cam=spline(POSTS, links=[1, 0, 3, 2])),
            'unknown code': dict(cam=spline([(0, 513, 0), (100, 0, 100)])),
            'not a point': dict(cam=spline(POSTS, handles=[(0, 0)] * 4)),
            'other node kind': dict(cam=spline(POSTS, kind=2)),
        }
        for name, kwargs in cases.items():
            with self.subTest(case=name), self.assertRaises(s1_cameras.CameraDataError):
                s1_cameras.build(str(write_track(self.root/name.replace(' ', '_'), **kwargs)), 'MAP1')
        with self.assertRaises(s1_cameras.CameraDataError):
            s1_cameras.build(str(self.root), 'MAP9')

    def test_main_reports_errors_with_exit_code(self):
        write_track(self.root/'ok', cam=spline(POSTS))
        out = self.root/'cams.json'
        self.assertEqual(s1_cameras.main(['--extract', str(self.root/'ok'), '--track', 'MAP1', '--out', str(out)]), 0)
        self.assertTrue(out.is_file())
        self.assertEqual(s1_cameras.main(['--extract', str(self.root/'missing'), '--track', 'MAP1', '--out', str(out)]), 2)


class CameraStageTests(unittest.TestCase):
    """The generation stage and its receipt record."""

    def test_stage_arguments_and_contract(self):
        recipe = generation.load_recipe(generation.CPU_RECIPE_PATH)
        args = generation.stage_arguments('cameras', Path('extract'), Path('content'), Path('empty'), recipe)
        self.assertEqual(args, ['--extract', 'extract', '--track', 'MAP1', '--out', str(Path('content')/'MAP1_cameras.json')])
        self.assertEqual((generation.CAMERAS_FORMAT, generation.CAMERAS_VERSION), (s1_cameras.FORMAT, s1_cameras.VERSION))
        self.assertEqual(generation.TRACK_STAGES[-2:], ('cameras', 'hud'))   # increment 5b: the HUD art's stage after it
        self.assertIn('MAP1/MAP1CAM.SPL', generation.REQUIRED_MEMBERS)
        self.assertIn('MAP1/MAP1RPL.SPL', generation.REQUIRED_MEMBERS)
        import s1_generation_worker as worker
        self.assertEqual(worker.STAGES['cameras'], 's1_cameras.py')
        self.assertNotIn('cameras', worker.INFERENCE_STAGES)
        for path in (generation.RECIPE_PATH, generation.CPU_RECIPE_PATH):
            self.assertIn('s1_cameras.py', generation.load_recipe(path)['tools'])

    def test_record_checks_format_and_sources(self):
        with tempfile.TemporaryDirectory(prefix='tse-s1-cameras-record-') as tmp:
            root = Path(tmp)
            cam = spline(POSTS)
            write_track(root, cam=cam, rpl=spline(POSTS))
            path = root/'MAP1_cameras.json'
            s1_cameras.write(s1_cameras.build(str(root), 'MAP1'), str(path))
            import hashlib
            reports = {'DATA/MAP1.DAT': {'members': [
                {'path': 'MAP1CAM.SPL', 'sha256': hashlib.sha256(cam).hexdigest()},
                {'path': 'MAP1RPL.SPL', 'sha256': hashlib.sha256(spline(POSTS)).hexdigest()}]}}
            record = generation.cameras_record(path, reports, 'MAP1')
            self.assertEqual((record['format'], record['version'], record['track']), ('tse-s1-cameras', 1, 'MAP1'))
            self.assertEqual(record['counts'], {'attract': 4, 'replay': 4})
            self.assertEqual({s['archive'] for s in record['sources']}, {'DATA/MAP1.DAT'})
            data = json.loads(path.read_text())
            for name, change in (('version', {'version': 2}), ('track', {'track': 'MAP2'}), ('no posts', {'attract': []}),
                                 ('bad code', {'attract': [dict(data['attract'][0], close_in=3)]}),
                                 ('unknown source', {'sources': [{'file': 'MAP1/MAP1CAM.SPL', 'sha256': '0' * 64}]}),
                                 ('no attract source', {'sources': []})):
                with self.subTest(case=name):
                    bad = root/f'bad_{name.replace(" ", "_")}.json'
                    bad.write_text(json.dumps(dict(data, **change)))
                    with self.assertRaises(ValueError):
                        generation.cameras_record(bad, reports, 'MAP1')


if __name__ == '__main__':
    unittest.main()
