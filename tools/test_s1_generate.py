"""Synthetic tests for the pinned local recipe and explicit CPU HD mode."""
import io
import json
import os
from pathlib import Path
import struct
import shutil
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image
import hd_textures as hd
import s1_drive_data
import s1_frontend
import s1_generate as generation
from test_animation_integration import synthetic_track
import synthetic_cars
from test_hud_assets import write_minimal_hud
from test_s1_poses import synthetic_poses
from test_s1_props import synthetic_props
from test_s1_scenery import synthetic_motion
from test_s1_frontend import write_minimal_pack
from test_safe_scrdat import archive


class ShadowPartsTests(unittest.TestCase):
    def test_only_one_matching_contact_shell_in_its_own_range(self):
        import repair_shadow
        scene = bytearray(synthetic_track(contacts=True))
        indices, count = struct.unpack_from('<2I', scene, 12)
        with self.assertRaisesRegex(ValueError, 'exterior mirrors'):
            generation.validate_shadow_parts(io.BytesIO(scene[60:]), count, indices)
        struct.pack_into('<f', scene, 60+60, repair_shadow.MIRROR_REVISION)
        table = scene[60:60 + count * 64]
        generation.validate_shadow_parts(io.BytesIO(table), count, indices)
        for field, value in ((32, 0), (32, 7), (32, indices), (36, 0), (36, 2), (44, 1), (60, 0)):
            invalid = bytearray(table)
            struct.pack_into('<I', invalid, len(table) - 64 + field, value)
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, 'contact shell'):
                generation.validate_shadow_parts(io.BytesIO(invalid), count, indices)
        for invalid in (table[:-64], table + table[-64:], table[-64:] + table[:-64]):
            with self.assertRaisesRegex(ValueError, 'contact shell'):
                generation.validate_shadow_parts(io.BytesIO(invalid), len(invalid) // 64, indices)


class GenerationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cache = tempfile.TemporaryDirectory(prefix='synthetic-generation-')
        cls.addClassCleanup(cache.cleanup)
        cls.hud = Path(cache.name)
        Image.new('RGBA', (4096, 3072), (60, 120, 194, 255)).save(cls.hud/'sky.png')
        for t in generation.TRACKS:
            write_minimal_hud(cls.hud, track=t, per_track=True)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tse-generation-test-')
        self.root = Path(self.temp.name)
        self.originals = self.root/'originals'
        self.originals.mkdir()
        self.groups = {name: [] for name in generation.INPUT_LAYOUT.values()}
        for required in generation.REQUIRED_MEMBERS:
            folder, name = required.split('/')
            value = ('Synthetic '+name+' fixture.\n').encode()
            self.groups[folder].append((name, value, len(value), 0))
        self.recipe = generation.load_recipe(generation.CPU_RECIPE_PATH)
        self.recipe['inputs'] = []
        for relative, group in generation.INPUT_LAYOUT.items():
            path = self.originals/relative
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(archive(self.groups[group]))
            self.recipe['inputs'].append(dict(path=relative, sha256=generation.digest(path), size=path.stat().st_size))
        self.recipe_file = self.root/'recipe.json'
        self.write_recipe()
        self.output = self.root/'generated'

    def tearDown(self):
        self.temp.cleanup()

    def write_recipe(self):
        self.recipe_file.write_text(json.dumps(self.recipe, sort_keys=True)+'\n')

    def stage(self, stage, extraction, content, work, *, track, **unused):
        if stage == 'export':
            (content/(track+'.scrm')).write_bytes(synthetic_cars.scene())
            (content/(track+'_lights.bin')).write_bytes(b'Synthetic light sidecar.\n')
            (content/(track+'_poses.bin')).write_bytes(synthetic_poses(track))
        elif stage == 'sky':
            shutil.copyfile(self.hud/'sky.png', content/(track+'_skyhd.png'))
        elif stage == 'scenery':
            (content/(track+'_motion.bin')).write_bytes(synthetic_motion(content, track))
        elif stage == 'props':
            for layout in (track, track+'I'):
                (content/(layout+'_props.bin')).write_bytes(synthetic_props(layout))
        elif stage == 'mirrors':
            import repair_shadow
            path = content/(track+'.scrm')
            data = bytearray(path.read_bytes())
            self.assertEqual(struct.unpack_from('<f', data, 60+60)[0], repair_shadow.REVISION)
            struct.pack_into('<f', data, 60+60, repair_shadow.MIRROR_REVISION)
            path.write_bytes(data)
        elif stage == 'hd':
            synthetic_cars.write_hd(content, track)
        elif stage == 'cockpit':
            synthetic_cars.write_paint(content, track)
        elif stage == 'reverse':
            import s1_reverse
            base = generation.graphics_track(track)
            manifest, table = s1_reverse._hud(content, track)
            for suffix in ('.scrm', '_cockpit.bin', '_hud.png'):
                shutil.copyfile(content/(base+suffix), content/(track+suffix))
            (content/(track+'_hud.bin')).write_bytes(table)
            (content/(track+'_hud.json')).write_text(json.dumps(manifest))
            (content/(track+'_poses.bin')).write_bytes(synthetic_poses(track))
            motion = (content/(base+'_motion.bin')).read_bytes()
            (content/(track+'_motion.bin')).write_bytes(motion[:8]+struct.pack('<8s', track.encode())+motion[16:])
        elif stage == 'drive':
            (content/(track+'_drive.json')).write_text(json.dumps(self.driving_data(extraction, track))+'\n')
        elif stage == 'frontend':
            write_minimal_pack(content/generation.FRONTEND_DIR)
        elif stage == 'cameras':
            (content/(track+'_cameras.json')).write_text(json.dumps(self.cameras(extraction, track))+'\n')
        elif stage == 'hud':
            for src in self.hud.glob(track+'_hud.*'):
                shutil.copyfile(src, content/src.name)
        return {'stage': stage, 'modules': {}}

    def cameras(self, extraction, circuit='MAP1', **changes):
        base = generation.graphics_track(circuit)
        # A synthetic camera sidecar naming members of the synthetic extraction (invented posts only).
        data = {'format': generation.CAMERAS_FORMAT, 'version': generation.CAMERAS_VERSION, 'track': circuit,
                'sources': [{'file': name, 'sha256': generation.digest(extraction/name)}
                            for name in (f'{circuit}/{base}CAM.SPL', f'{circuit}/{base}RPL.SPL')],
                'attract': [{'id': 0, 'x': 1.0, 'y': 2.0, 'z': 3.0, 'close_in': 1}], 'replay': []}
        data.update(changes)
        return data

    # Synthetic difficulty files A..C (invented OPPONENTS rows, max_spd and accel in units/s and units/s2): their means
    # are A 8960, 640; B 11520, 896; C 14080, 1280.
    TRACK_FILES = {'A': ((8192, 512), (9728, 768)), 'B': ((11520, 896),), 'C': ((13568, 1152), (14080, 1280), (14592, 1408)),
                   'D': ((10240, 1024),), 'E': ((16384, 2048), (14336, 1024))}

    def driving_data(self, extraction, circuit='MAP1', **changes):
        # A synthetic sidecar naming members of the synthetic extraction (invented values only); its opponents are the
        # drive stage's reading of the synthetic difficulty files.
        base = generation.graphics_track(circuit)
        opponents = [s1_drive_data.opponents_pace(
            'OPPONENTS\n*\tmax_spd\taccel\tbrakes\tskill\tsband\n'
            + ''.join(f'\tf{speed}\tf{accel}\tf2500\tf120\tf0.5\n' for speed, accel in rows) + 'END_LIST\n', f'{circuit}{letter}.DTR')
            for letter, rows in self.TRACK_FILES.items()]
        data = {'format': generation.DRIVING_DATA_FORMAT, 'version': generation.DRIVING_DATA_VERSION, 'track': circuit,
                'sources': [{'file': name, 'sha256': generation.digest(extraction/name)}
                            for name in ('GEN/CARS.DTR', f'{circuit}/{base}.MRK', f'{base}H/{base}.UNR')],
                'cars': synthetic_cars.entries(),
                'zones': [{'k': 0.5, 'pace': 0.625}],
                'checks': {'racing_lines_inside': True},
                'checkpoint_bonus_s': [44.0, 36.0, 29.0, 27.0, 26.0], 'opponents': opponents}
        data.update(changes)
        return data

    def generate(self, output=None, source_hashes=None):
        return generation.generate(self.originals, output or self.output, recipe_path=self.recipe_file,
                                   source_hashes=source_hashes)

    def test_missing_or_invalid_sky_prevents_publication(self):
        for kind in ('missing', 'size', 'mode'):
            def bad_sky(stage, extraction, content, work, *, track, **kwargs):
                if stage != 'sky' or track != generation.TRACKS[0]:
                    return self.stage(stage, extraction, content, work, track=track, **kwargs)
                if kind != 'missing':
                    mode = 'RGB' if kind == 'mode' else 'RGBA'
                    size = (64, 32) if kind == 'size' else (4096, 3072)
                    Image.new(mode, size).save(content/(track+'_skyhd.png'))
                return {}

            with self.subTest(kind=kind), mock.patch.object(generation, 'run_stage', side_effect=bad_sky):
                with self.assertRaisesRegex(ValueError, 'Missing or unexpected|Invalid generated HD sky'):
                    self.generate()
                self.assertFalse(self.output.exists())

    def test_ready_cars_need_real_cockpit_parts_even_with_sparse_model_rows(self):
        path = self.root/'cabins.bin'
        header = struct.pack('<4s6I', b'SCKP', 2, 3, 2, 3, 6, 0)
        parts = b''.join(struct.pack('<32s4I48x', b'dash', model, 1, start, 3)
                         for model, start in ((0, 0), (2, 3)))
        path.write_bytes(header + bytes(3*256) + parts + bytes(3*48) + struct.pack('<6I', 0, 1, 2, 2, 0, 1))
        generation.check_ready_cockpits(path, [0, 2])
        for missing in (1, 3):
            with self.assertRaisesRegex(ValueError, 'Missing cockpit'):
                generation.check_ready_cockpits(path, [0, missing])
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, 'extent'):
            generation.check_ready_cockpits(path, [0])

    def test_ready_car_must_have_a_body_and_automatic_data_on_every_layout(self):
        def drop(stage, extraction, content, work, **kwargs):
            result = self.stage(stage, extraction, content, work, **kwargs)
            if stage == 'drive' and kwargs.get('track') == 'MAP1I':
                if missing == 'automatic':
                    path = content/'MAP1I_drive.json'
                    data = json.loads(path.read_bytes())
                    data['cars'][0]['automatic'] = False
                    path.write_text(json.dumps(data))
                else:
                    path = content/'MAP1I.scrm'
                    data = bytearray(path.read_bytes())
                    struct.pack_into('<I', data, 60+44, 12)  # same body name, wrong owner
                    if missing == 'body':
                        # Keep the contact part consistent, so the ready-car check itself is exercised.
                        struct.pack_into('<I', data, 60+2*64+44, 12)
                    path.write_bytes(data)
            return result

        for missing, reason in (('automatic', 'automatic driving data'), ('body', 'ready Shadow body'),
                                ('contact', 'Invalid generated Shadow contact shell')):
            with self.subTest(missing=missing), mock.patch.object(generation, 'run_stage', side_effect=drop):
                with self.assertRaisesRegex(ValueError, reason):
                    self.generate()
                self.assertFalse(self.output.exists())

    def test_every_paired_model_needs_both_verified_paints_and_singles_only_one(self):
        cars = [{'model': 9, 'automatic': True}, {'model': 9, 'automatic': False},
                {'model': 3, 'automatic': True}]
        jobs = {(9, True), (9, False), (3, True)}
        generation.check_paint_jobs(cars, jobs, 'test')
        for invalid in (jobs - {(9, False)}, jobs - {(3, True)}, jobs | {(3, False)}):
            with self.assertRaisesRegex(ValueError, 'HD paint jobs'):
                generation.check_paint_jobs(cars, invalid, 'test')
        for row in (cars[0], {'model': 9, 'automatic': 0}, {'model': True, 'automatic': False}):
            with self.assertRaisesRegex(ValueError, 'paint'):
                generation.check_paint_jobs(cars + [row], jobs, 'test')

    def test_mismatched_reverse_paint_entries_prevent_publication(self):
        def drop(stage, extraction, content, work, **kwargs):
            result = self.stage(stage, extraction, content, work, **kwargs)
            if stage == 'drive' and kwargs.get('track') == 'MAP1I':
                path = content/'MAP1I_drive.json'
                data = json.loads(path.read_bytes())
                data['cars'].pop()
                path.write_text(json.dumps(data))
            return result

        with mock.patch.object(generation, 'run_stage', side_effect=drop):
            with self.assertRaisesRegex(ValueError, 'HD paint jobs.*MAP1I'):
                self.generate()
        self.assertFalse(self.output.exists())

    def test_publishes_native_receipt_and_complete_sidecar_inventory(self):
        before = {item['path']: generation.digest(self.originals/item['path']) for item in self.recipe['inputs']}
        with mock.patch.object(generation, 'run_stage', side_effect=self.stage) as stages:
            result = self.generate()
        for t in generation.TRACKS:
            calls = [call.args[0] for call in stages.call_args_list if call.kwargs['track'] == t]
            self.assertEqual(calls, ['export', 'sky', 'cockpit', 'hd', 'mirrors', 'drive', 'scenery', 'cameras', 'hud', 'props'])
        for t in generation.REVERSED:
            calls = [call.args[0] for call in stages.call_args_list if call.kwargs['track'] == t]
            self.assertEqual(calls, ['reverse', 'drive', 'cameras'])
        self.assertEqual(stages.call_count, 79)
        self.assertEqual(stages.call_args.args[0], 'frontend')
        self.assertFalse(result['activated'])
        self.assertFalse(result['gpu_used'])
        receipt = json.loads((self.output/'content.json').read_text())
        self.assertEqual(receipt['format'], 'tse-local-content')
        self.assertEqual(receipt['ready_cars'], list(synthetic_cars.PAIRED))
        self.assertEqual(receipt['paint_jobs'], synthetic_cars.entries())
        self.assertEqual(receipt['schema'], 2)
        self.assertEqual([r['track'] for r in receipt['tracks']], [t+'.scrm' for t in generation.LAYOUTS])
        self.assertNotIn('track', receipt)
        self.assertTrue(receipt['recipe']['generation_executed'])
        self.assertEqual(receipt['originals'], self.recipe['inputs'])
        self.assertNotIn('edition', receipt['recipe'])
        names = {row['path'] for row in receipt['files']}
        self.assertIn('MAP1_lights.bin', names)
        self.assertEqual({name for name in names if name.endswith('_hd_paint.bin')},
                         {track+'_hd_paint.bin' for track in generation.TRACKS})
        self.assertEqual([r['props'] for r in receipt['tracks']], [t+'_props.bin' for t in generation.LAYOUTS])
        self.assertIn('generation.json', names)
        for row in receipt['files']:
            self.assertEqual(generation.digest(self.output/row['path']), row['sha256'])
        self.assertEqual(before, {name:generation.digest(self.originals/name) for name in before})
        # The classic driving data: named by the native receipt, identified in the generation receipt.
        self.assertEqual(receipt['tracks'][0]['driving_data'], 'MAP1_drive.json')
        self.assertIn('MAP1_drive.json', names)
        evidence = json.loads((self.output/'generation.json').read_text())
        self.assertEqual(evidence['ready_cars'], receipt['ready_cars'])
        self.assertEqual(evidence['paint_jobs'], receipt['paint_jobs'])
        self.assertEqual(evidence['inputs'], self.recipe['inputs'])
        self.assertNotIn('edition', evidence)
        self.assertEqual([r['track'] for r in evidence['tracks']], list(generation.LAYOUTS))
        for t, row in zip(generation.LAYOUTS, evidence['tracks']):
            for key, suffix in (('driving_data', '_drive.json'), ('cameras', '_cameras.json'), ('hud', '_hud.json'),
                                ('motion', '_motion.bin'), ('poses', '_poses.bin'), ('props', '_props.bin')):
                self.assertEqual(row[key]['path'], t+suffix)
                self.assertEqual(row[key]['sha256'], generation.digest(self.output/(t+suffix)))
        record = evidence['tracks'][0]['driving_data']
        self.assertEqual(record['sha256'], generation.digest(self.output/'MAP1_drive.json'))
        self.assertEqual((record['format'], record['version'], record['track']), ('tse-s1-drive-data', 5, 'MAP1'))
        drive = json.loads((self.output/'MAP1_drive.json').read_text())
        self.assertEqual([(o['rows'], o['max_speed_mps'], o['accel_mps2']) for o in drive['opponents']],
                         [(2, 35.0, 2.5), (1, 45.0, 3.5), (3, 55.0, 5.0), (1, 40.0, 4.0), (2, 60.0, 6.0)])
        self.assertEqual([d['max_speed_mps'] for d in drive['opponents'][-1]['drivers']], [64.0, 56.0])
        self.assertEqual(drive['zones'][0]['pace'], 0.625)
        self.assertEqual({row['file']: row['archive'] for row in record['sources']},
                         {'GEN/CARS.DTR': 'DATA/GEN.DAT', 'MAP1/MAP1.MRK': 'DATA/MAP1.DAT', 'MAP1H/MAP1.UNR': 'GFX/MAP1H.DAT'})
        self.assertIn('DATA/GEN.DAT', {row['path'] for row in receipt['originals']})
        # The original front end: a directory named by the native receipt, inventoried file by file.
        self.assertEqual(receipt['frontend'], 'frontend/S1_frontend.json')
        self.assertIn('frontend/S1_frontend.json', names)
        self.assertIn('frontend/S1FE_atlas.png', names)
        front = evidence['frontend']
        self.assertEqual(front['sha256'], generation.digest(self.output/'frontend/S1_frontend.json'))
        self.assertEqual((front['format'], front['version']), ('tse-s1-frontend', 1))
        archives_used = {row['archive'] for row in front['sources']}
        # S1-072 increment 5a: the race screen's font and start lights come from GFX/GAME.DAT.
        self.assertEqual(archives_used, set(generation.FRONTEND_ARCHIVES) | {'DATA/GEN.DAT', 'GFX/MAP1H.DAT', 'GFX/GAME.DAT'})
        self.assertEqual({row['file'] for row in front['sources'] if row['archive'] == 'GFX/GAME.DAT'},
                         set(s1_frontend.RACE_REQUIRED))
        import hashlib
        self.assertIn({'file': 'GEN/MENU.DTR', 'archive': 'DATA/GEN.DAT',
                       'sha256': hashlib.sha256(b'Synthetic MENU.DTR fixture.' + bytes([10])).hexdigest()},
                      front['sources'])
        for archive in generation.FRONTEND_ARCHIVES:
            self.assertIn(archive, {row['path'] for row in receipt['originals']})
        # The camera posts (S1-072 increment 2): named by the native receipt, identified in the generation receipt.
        self.assertEqual(receipt['tracks'][0]['cameras'], 'MAP1_cameras.json')
        self.assertIn('MAP1_cameras.json', names)
        cams = evidence['tracks'][0]['cameras']
        self.assertEqual(cams['sha256'], generation.digest(self.output/'MAP1_cameras.json'))
        self.assertEqual((cams['format'], cams['version'], cams['track'], cams['counts']),
                         ('tse-s1-cameras', 1, 'MAP1', {'attract': 1, 'replay': 0}))
        self.assertEqual({row['file']: row['archive'] for row in cams['sources']},
                         {'MAP1/MAP1CAM.SPL': 'DATA/MAP1.DAT', 'MAP1/MAP1RPL.SPL': 'DATA/MAP1.DAT'})
        # The race screen's HUD art (S1-072 increment 5b): its table named by the native receipt, next to the track; the
        # three files inventoried; the generation receipt records its methods and its sources' identities.
        self.assertEqual(receipt['tracks'][0]['hud'], 'MAP1_hud.bin')
        self.assertTrue({'MAP1_hud.png', 'MAP1_hud.bin', 'MAP1_hud.json'} <= names)
        hud = evidence['tracks'][0]['hud']
        self.assertEqual(hud['sha256'], generation.digest(self.output/'MAP1_hud.json'))
        self.assertEqual((hud['format'], hud['version'], hud['table'], hud['atlas']), ('tse-s1-hud', 1, 'MAP1_hud.bin', 'MAP1_hud.png'))
        self.assertEqual((hud['methods']['pictures'], hud['methods']['fonts']), ('cpu-bicubic-x4', 'scale4x'))
        self.assertEqual({row['file']: row['archive'] for row in hud['sources']},
                         {'GAME/IMPLET_H.PKC': 'GFX/GAME.DAT', 'GAME/IMPRES_H.PKC': 'GFX/GAME.DAT', 'GAME/GAMEH.FNT': 'GFX/GAME.DAT',
                          'GAME/GAMEH.SPR': 'GFX/GAME.DAT', 'MAP1H/MAP1.COL': 'GFX/MAP1H.DAT', 'MAP1H/MAP1.MMP': 'GFX/MAP1H.DAT'})

    def test_invalid_or_missing_cameras_prevent_publication(self):
        for name, changes in (('version', {'version': 2}), ('track', {'track': 'MAP2'}), ('no posts', {'attract': []}),
                              ('unknown source', {'sources': [{'file': 'MAP1/MAP1CAM.SPL', 'sha256': '0'*64}]}),
                              ('missing', None)):
            def stage(stage, extraction, content, work, changes=changes, **unused):
                if stage == 'cameras' and unused['track'] == 'MAP1':
                    if changes is not None:
                        (content/generation.CAMERAS).write_text(json.dumps(self.cameras(extraction, **changes)))
                    return {'stage': stage, 'modules': {}}
                return self.stage(stage, extraction, content, work, **unused)
            output = self.root/('invalid-cameras-'+name.replace(' ', '-'))
            with self.subTest(case=name), mock.patch.object(generation, 'run_stage', side_effect=stage), \
                 self.assertRaises(ValueError):
                self.generate(output)
            self.assertFalse(output.exists())

    def test_invalid_frontend_pack_prevents_publication(self):
        def network_claim(directory):
            write_minimal_pack(directory, network='realesrgan-x4', upscaler={'backend': 'claimed'})
        def changed(directory):
            write_minimal_pack(directory)
            (directory/'S1FE_atlas.png').write_bytes(b'changed after the manifest')
        def unlisted(directory):
            write_minimal_pack(directory)
            (directory/'unlisted.txt').write_text('not in the manifest')
        def missing(directory):
            pass
        def wrong_format(directory):
            write_minimal_pack(directory)
            data = json.loads((directory/'S1_frontend.json').read_text())
            data['format'] = 'other'
            (directory/'S1_frontend.json').write_text(json.dumps(data))
        def no_letter_marks(directory):
            write_minimal_pack(directory, letter_marks=None)
        def no_race_screen(directory):
            write_minimal_pack(directory, race_screen=None)
        for name, make in (('network claim in a CPU recipe', network_claim), ('changed file', changed),
                           ('unlisted file', unlisted), ('missing pack', missing), ('format', wrong_format),
                           ('without the recipe\'s letter-mark method', no_letter_marks),
                           ('without the recipe\'s race-screen method', no_race_screen)):
            def stage(stage, extraction, content, work, **unused):
                if stage == 'frontend':
                    make(content/generation.FRONTEND_DIR)
                    return {'stage': stage, 'modules': {}}
                return self.stage(stage, extraction, content, work, **unused)
            output = self.root/('invalid-front-'+name.replace(' ', '-'))
            with self.subTest(case=name), mock.patch.object(generation, 'run_stage', side_effect=stage), \
                 self.assertRaises(ValueError):
                self.generate(output)
            self.assertFalse(output.exists())

    def test_invalid_hud_art_prevents_publication(self):
        import hud_assets
        def network_claim(content):
            write_minimal_hud(content, per_track=True)
            data = json.loads((content/'MAP1_hud.json').read_text())
            data['methods']['pictures'] = data['methods']['sprites'] = 'realesrgan-x4'
            (content/'MAP1_hud.json').write_text(json.dumps(data))
        def changed(content):
            write_minimal_hud(content, per_track=True)
            (content/'MAP1_hud.bin').write_bytes((content/'MAP1_hud.bin').read_bytes() + b'changed')
        def other_sources(content):
            write_minimal_hud(content, per_track=True)
            data = json.loads((content/'MAP1_hud.json').read_text())
            data['sources'] = data['sources'][:-1]
            (content/'MAP1_hud.json').write_text(json.dumps(data))
        def bitmap_fonts(content):
            write_minimal_hud(content, per_track=True)
            data = json.loads((content/'MAP1_hud.json').read_text())
            data['methods']['fonts'] = 'cpu-bicubic-x4'
            (content/'MAP1_hud.json').write_text(json.dumps(data))
        def missing(content):
            pass
        for name, make in (('network claim in a CPU recipe', network_claim), ('changed table', changed),
                           ('other sources', other_sources), ('fonts by another method', bitmap_fonts), ('missing', missing)):
            def stage(stage, extraction, content, work, **unused):
                if stage == 'hud' and unused['track'] == 'MAP1':
                    make(content)
                    return {'stage': stage, 'modules': {}}
                return self.stage(stage, extraction, content, work, **unused)
            output = self.root/('invalid-hud-'+name.replace(' ', '-'))
            with self.subTest(case=name), mock.patch.object(generation, 'run_stage', side_effect=stage), \
                 self.assertRaises((ValueError, hud_assets.FormatError)):
                self.generate(output)
            self.assertFalse(output.exists())

    def test_hud_stage_arguments(self):
        cpu = generation.stage_arguments('hud', Path('extract'), Path('content'), Path('empty'), self.recipe)
        self.assertEqual(cpu, ['--extract', 'extract', '--track', 'MAP1', '--out', 'content', '--per-track', '--cpu-upscale'])
        real = generation.load_recipe()
        with self.assertRaises(ValueError):
            generation.stage_arguments('hud', Path('extract'), Path('content'), Path('empty'), real)
        args = generation.stage_arguments('hud', Path('extract'), Path('content'), Path('empty'), real, Path('res'))
        self.assertEqual(args[-4:], ['--upscayl', 'res', '--model', real['upscaler']['model']])
        import hud_assets
        import s1_generation_worker as worker
        self.assertEqual(worker.STAGES['hud'], 'hud_assets.py')
        self.assertTrue(set(hud_assets.REQUIRED) <= set(generation.REQUIRED_MEMBERS))
        for t in generation.TRACKS:
            self.assertTrue({t+'_hud'+s for s in ('.png', '.bin', '.json')} <= generation.REQUIRED_OUTPUTS)
            self.assertTrue(set(hud_assets.required_for(t)) <= set(generation.REQUIRED_MEMBERS))

    def test_frontend_stage_arguments(self):
        cpu = generation.stage_arguments('frontend', Path('extract'), Path('content'), Path('empty'), self.recipe)
        self.assertEqual(cpu, ['--extract', 'extract', '--out', str(Path('content')/'frontend'), '--letter-marks', 'scale4x',
                               '--race-screen', 'gameh', '--cpu-upscale'])
        bare = dict(self.recipe)
        bare.pop('frontend_methods')
        args = generation.stage_arguments('frontend', Path('extract'), Path('content'), Path('empty'), bare)
        self.assertNotIn('--letter-marks', args)
        self.assertNotIn('--race-screen', args)
        for wrong in ({'menu_letter_marks': 'bicubic'}, {'menu_letter_marks': 'scale4x', 'race_screen': 'gamel'}):
            self.recipe['frontend_methods'] = wrong
            self.write_recipe()
            with self.assertRaisesRegex(ValueError, 'front-end method'):
                generation.load_recipe(self.recipe_file)
        self.recipe['frontend_methods'] = {'menu_letter_marks': 'scale4x', 'race_screen': 'gameh'}
        real = generation.load_recipe()
        with self.assertRaises(ValueError):
            generation.stage_arguments('frontend', Path('extract'), Path('content'), Path('empty'), real)
        args = generation.stage_arguments('frontend', Path('extract'), Path('content'), Path('empty'), real, Path('res'))
        self.assertEqual(args[-4:], ['--upscayl', 'res', '--model', real['upscaler']['model']])
        import s1_generation_worker as worker
        self.assertEqual(worker.STAGES['frontend'], 's1_frontend.py')
        self.assertEqual(worker.INFERENCE_STAGES, {'hd': 'hd_textures', 'frontend': 's1_frontend',
                                                   'hud': 'hud_assets', 'props': 's1_props'})
        self.assertTrue(set(s1_frontend.REQUIRED) <= set(generation.REQUIRED_MEMBERS))
        self.assertTrue(set(s1_frontend.RACE_REQUIRED) <= set(generation.REQUIRED_MEMBERS))

    def test_invalid_driving_data_prevents_publication(self):
        complete = s1_drive_data.opponents_pace('OPPONENTS\nf5120 f512 f1024 f128 f0\nEND_LIST\n')
        for name, changes in (('version', {'version': 2}), ('version 3', {'version': 3}), ('track', {'track': 'MAP2'}),
                              ('version 4', {'version': 4}), ('missing pace', {'zones': [{'k': 0.5}]}),
                              ('format', {'format': 'other'}), ('no opponents', {'opponents': None}),
                              ('opponents of fewer files', {'opponents': [{'max_speed_mps': 40.0, 'accel_mps2': 3.0}]}),
                              ('opponents without accel', {'opponents': [dict(complete, accel_mps2=0)] * 5}),
                              ('off-road line', {'checks': {'racing_lines_inside': False}}),
                              ('unknown source', {'sources': [{'file': 'GEN/CARS.DTR', 'sha256': '0'*64}]}),
                              ('source outside the inputs', {'sources': [{'file': 'MAP2/MAP2.MRK', 'sha256': '0'*64}]}),
                              ('no car source', {'sources': []})):
            def stage(stage, extraction, content, work, **unused):
                result = self.stage(stage, extraction, content, work, **unused)
                if stage == 'drive' and unused['track'] == 'MAP1':
                    (content/generation.DRIVING_DATA).write_text(json.dumps(self.driving_data(extraction, **changes)))
                return result
            output = self.root/('invalid-'+name.replace(' ', '-'))
            with self.subTest(case=name), mock.patch.object(generation, 'run_stage', side_effect=stage), \
                 self.assertRaises(ValueError):
                self.generate(output)
            self.assertFalse(output.exists())

    def test_driver_bounds_checked_before_receipt(self):
        complete = s1_drive_data.opponents_pace('OPPONENTS\nf5120 f512 f1024 f128 f0\nEND_LIST\n')
        driver = complete['drivers'][0]
        self.assertTrue(generation.valid_opponents(complete))
        for changes in ({'drivers': []}, {'drivers': None}, {'rows': 2}, {'rows': True}, {'accel_mps2': 3.0}):
            with self.subTest(changes=changes):
                self.assertFalse(generation.valid_opponents(dict(complete, **changes)))
        self.assertFalse(s1_drive_data.valid_marker_pace(True))
        count = s1_drive_data.MAX_DRIVERS + 1
        self.assertFalse(generation.valid_opponents(dict(complete, drivers=[driver] * count, rows=count)))
        for field in driver:
            for value in (None, True, float('nan'), float('inf'), -1, 5000):
                with self.subTest(field=field, value=value):
                    broken = dict(complete, drivers=[dict(driver, **{field: value})])
                    self.assertFalse(generation.valid_opponents(broken))

    def test_missing_driving_data_prevents_publication(self):
        def stage(stage, extraction, content, work, **unused):
            return {'stage': stage, 'modules': {}} if stage == 'drive' else self.stage(stage, extraction, content, work, **unused)
        with mock.patch.object(generation, 'run_stage', side_effect=stage), self.assertRaises(ValueError):
            self.generate()
        self.assertFalse(self.output.exists())

    def test_drive_stage_arguments_and_sidecar_contract(self):
        arguments = generation.stage_arguments('drive', Path('extract'), Path('content'), Path('empty'), self.recipe)
        self.assertEqual(arguments, ['--extract', 'extract', '--track', 'MAP1', '--out', str(Path('content')/'MAP1_drive.json')])
        self.assertEqual((generation.DRIVING_DATA_FORMAT, generation.DRIVING_DATA_VERSION),
                         (s1_drive_data.FORMAT, s1_drive_data.VERSION))
        import s1_generation_worker as worker
        self.assertEqual(worker.STAGES['drive'], 's1_drive_data.py')

    def test_setup_recipes_only_drop_unused_sources_and_update_the_generator(self):
        for path, historical in ((generation.TOOLS/'recipes/s1_map1_realesrgan_v25.json', 's1_map1_realesrgan_v24.json'),
                                 (generation.TOOLS/'recipes/s1_map1_cpu_v26.json', 's1_map1_cpu_v25.json')):
            with self.subTest(recipe=path.name):
                old_path = path.with_name(historical)
                previous = json.loads(old_path.read_bytes())
                current = json.loads(path.read_bytes())
                self.assertEqual(int(previous.pop('version')) + 1, int(current.pop('version')))
                self.assertEqual(previous.pop('id').rsplit('-v', 1)[0], current.pop('id').rsplit('-v', 1)[0])
                for name in ('veg_preview.py', 'scrdat.py', 'physics_data.py', 'physics_decode.py'):
                    del previous['tools'][name]
                self.assertNotEqual(previous['tools'].pop('s1_generate.py'), current['tools'].pop('s1_generate.py'))
                self.assertEqual(previous, current)
                with self.assertRaises(ValueError):
                    generation.load_recipe(old_path)

    def test_edition_and_gpu_rollover_preserves_conversion_and_reference_inputs(self):
        for path, old in ((generation.TOOLS/'recipes/s1_map1_realesrgan_v26.json', 's1_map1_realesrgan_v25.json'),
                          (generation.TOOLS/'recipes/s1_map1_cpu_v27.json', 's1_map1_cpu_v26.json')):
            previous = json.loads(path.with_name(old).read_bytes())
            current = json.loads(path.read_bytes())
            self.assertEqual(int(previous.pop('version')) + 1, int(current.pop('version')))
            self.assertEqual(previous.pop('id').rsplit('-v', 1)[0], current.pop('id').rsplit('-v', 1)[0])
            if 'upscaler' in previous:
                self.assertEqual(previous['upscaler']['settings'].pop('gpu'), 0)
                self.assertEqual(current['upscaler']['settings'].pop('gpu'), 'renderer')
            self.assertIn('s1_gpu.py', current['tools'])
            del current['tools']['s1_gpu.py']
            for name in ('s1_generate.py', 's1_generation_worker.py', 's1_upscaler.py'):
                self.assertNotEqual(previous['tools'].pop(name), current['tools'].pop(name))
            self.assertEqual(previous, current)
            with self.assertRaises(ValueError):
                generation.load_recipe(path.with_name(old))

    def test_ordered_receipt_layout_and_inventory(self):
        self.assertEqual(generation.content_layout(None, []), dict(schema=1, track='MAP1.scrm',
                         cockpit='MAP1_cockpit.bin', driving_data='MAP1_drive.json',
                         cameras='MAP1_cameras.json', hud='GAME_hud.bin'))
        names = ['MAP2', 'MAP1', 'MAP3']
        outputs = [dict(path=t+s) for t in names for s in (
            '.scrm', '_hd.bin', '_hd.png', '_cockpit.bin', '_drive.json', '_cameras.json',
            '_hud.bin', '_hud.png', '_hud.json', '_motion.bin', '_poses.bin')]
        for count in range(1, 4):
            layout = generation.content_layout(names[:count], outputs)
            self.assertEqual(layout['schema'], 2)
            self.assertEqual([row['track'] for row in layout['tracks']], [t+'.scrm' for t in names[:count]])
            for name, row in zip(names, layout['tracks']):
                self.assertEqual(row['hud'], name+'_hud.bin')
                self.assertTrue(all(path.startswith(name) for path in row.values()))
        for tracks in ([], 'MAP1', ['MAP1', 'MAP1'], ['MAP0'], [None]):
            with self.assertRaises(ValueError):
                generation.content_layout(tracks, outputs)
        for i in range(len(outputs)):
            with self.assertRaises(ValueError):
                generation.content_layout(names, outputs[:i]+outputs[i+1:])

    def test_gpu_monitor_revisions_change_only_the_source_locks(self):
        for path, old in ((generation.TOOLS/'recipes/s1_map1_realesrgan_v27.json', 's1_map1_realesrgan_v26.json'),
                          (generation.TOOLS/'recipes/s1_map1_cpu_v28.json', 's1_map1_cpu_v27.json'),
                          (generation.TOOLS/'recipes/s1_tracks_realesrgan_v32.json', 's1_tracks_realesrgan_v31.json'),
                          (generation.TOOLS/'recipes/s1_tracks_cpu_v33.json', 's1_tracks_cpu_v32.json')):
            with self.subTest(recipe=path.name):
                previous = json.loads(path.with_name(old).read_bytes())
                current = json.loads(path.read_bytes())
                self.assertEqual(int(previous.pop('version')) + 1, int(current.pop('version')))
                self.assertEqual(previous.pop('id').rsplit('-v', 1)[0], current.pop('id').rsplit('-v', 1)[0])
                for name in ('s1_generate.py', 's1_gpu.py', 's1_upscaler.py'):
                    self.assertNotEqual(previous['tools'].pop(name), current['tools'].pop(name))
                self.assertEqual(previous, current)
                with self.assertRaisesRegex(ValueError, 'historical'):
                    generation.load_recipe(path.with_name(old))

    def test_track_set_revisions_change_only_the_source_locks(self):
        for path, old in ((generation.TOOLS/'recipes/s1_map1_realesrgan_v28.json', 's1_map1_realesrgan_v27.json'),
                          (generation.TOOLS/'recipes/s1_map1_cpu_v29.json', 's1_map1_cpu_v28.json')):
            previous = json.loads(path.with_name(old).read_bytes())
            current = json.loads(path.read_bytes())
            self.assertEqual(int(previous.pop('version')) + 1, int(current.pop('version')))
            self.assertEqual(previous.pop('id').rsplit('-v', 1)[0], current.pop('id').rsplit('-v', 1)[0])
            for name in ('s1_generate.py', 'hud_assets.py'):
                self.assertNotEqual(previous['tools'].pop(name), current['tools'].pop(name))
            self.assertEqual(previous, current)
            with self.assertRaises(ValueError):
                generation.load_recipe(path.with_name(old))

    def test_visibility_and_mirror_revisions_keep_the_same_inputs_and_upscaler(self):
        recipes = generation.TOOLS/'recipes'
        mirror = ('s1_generate.py', 'shadow_mirrors.py')
        visibility = mirror + ('export_track.py', 'street_lamps.py')
        for path, old, changed in (
                (recipes/'s1_tracks_realesrgan_v33.json', 's1_tracks_realesrgan_v32.json', visibility),
                (recipes/'s1_tracks_cpu_v34.json', 's1_tracks_cpu_v33.json', visibility),
                (recipes/'s1_tracks_realesrgan_v34.json', 's1_tracks_realesrgan_v33.json', mirror),
                (recipes/'s1_tracks_cpu_v35.json', 's1_tracks_cpu_v34.json', mirror),
                (recipes/'s1_tracks_realesrgan_v35.json', 's1_tracks_realesrgan_v34.json', mirror),
                (recipes/'s1_tracks_cpu_v36.json', 's1_tracks_cpu_v35.json', mirror)):
            with self.subTest(recipe=path.name):
                previous = json.loads(path.with_name(old).read_bytes())
                current = json.loads(path.read_bytes())
                self.assertEqual(int(previous.pop('version')) + 1, int(current.pop('version')))
                self.assertEqual(previous.pop('id').rsplit('-v', 1)[0], current.pop('id').rsplit('-v', 1)[0])
                for name in changed:
                    self.assertNotEqual(previous['tools'].pop(name), current['tools'].pop(name))
                self.assertEqual(previous, current)
                with self.assertRaisesRegex(ValueError, 'historical'):
                    generation.load_recipe(path.with_name(old))

    def test_current_recipes_add_the_front_end_archives_and_pin_its_tools(self):
        for path, version in ((generation.RECIPE_PATH, '106'), (generation.CPU_RECIPE_PATH, '107')):
            with self.subTest(recipe=path.name):
                recipe = generation.load_recipe(path)
                self.assertEqual(recipe['version'], version)
                self.assertEqual({row['path'] for row in recipe['inputs']}, set(generation.INPUT_LAYOUT))
                self.assertEqual(len(generation.INPUT_LAYOUT), 31)
                self.assertEqual(recipe['tracks'], list(generation.LAYOUTS))
                self.assertIs(recipe['animated_textures'], True)
                self.assertIs(recipe['moving_scenery'], True)
                self.assertIs(recipe['props'], True)
                for t in generation.TRACKS:
                    self.assertIn(f'DATA/{t}.DAT', generation.INPUT_LAYOUT)
                    self.assertIn(f'DATA/{t}I.DAT', generation.INPUT_LAYOUT)
                    self.assertIn(f'GFX/{t}H.DAT', generation.INPUT_LAYOUT)
                    self.assertIn(f'GFX/{t}L.DAT', generation.INPUT_LAYOUT)
                for archive in ('DATA/GEN.DAT',) + generation.FRONTEND_ARCHIVES:
                    self.assertIn(archive, generation.INPUT_LAYOUT)
                for name in ('s1_drive_data.py', 'scr3d.py', 'scrmap.py', 'scrspl.py', 'scrtrack.py',
                             's1_generate.py', 's1_generation_worker.py', 's1_frontend.py', 'scrspr.py', 's1_cameras.py',
                             'hud_assets.py', 's1_scenery.py', 's1_poses.py', 's1_props.py', 's1_reverse.py'):
                    self.assertIn(name, recipe['tools'])
                # S1-072 increment 3b: the letter cube's marks by an explicit method of the recipe; increment 5a: the race
                # screen's font and start lights.
                self.assertEqual(recipe['frontend_methods'], {'menu_letter_marks': 'scale4x', 'race_screen': 'gameh'})
        # The material-index revisions (v23 / CPU v24) differ from v24 / CPU v25 only by the source hashes of the
        # cockpit tools, in which the materials' colours and texture samples are measured on the user's picture instead
        # of sample boxes written in per-car tables, and whose per-car comments describe the pictures without their
        # painted texts (tools/cockpit3d.py, tools/dash3d.py), and of tools/s1_generate.py (its defaults); every output
        # is unchanged. Kept unchanged, no longer selectable.
        samples = {'cockpit3d.py', 'dash3d.py', 's1_generate.py'}
        for path, name in ((generation.TOOLS/'recipes/s1_map1_realesrgan_v24.json', 's1_map1_realesrgan_v23.json'),
                           (generation.TOOLS/'recipes/s1_map1_cpu_v25.json', 's1_map1_cpu_v24.json')):
            with self.subTest(material_index_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads(path.read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, samples)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in samples:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The shape revisions (v22 / CPU v23) differ from the material-index ones only by the source hashes of the tools
        # that name the remaster's own material classes by their index in the track's .MLB instead of their texel
        # address and size (tools/hd_materials.py; tools/hd_textures.py, which is given the .MLB; tools/street_lamps.py,
        # tools/surfaces.py, tools/terrain_blend.py and tools/export_track.py, which pass it on), and of
        # tools/s1_generate.py (its defaults and the HD stage's --mlb); every output is unchanged. Kept unchanged, no
        # longer selectable.
        indexed = {'export_track.py', 'hd_materials.py', 'hd_textures.py', 's1_generate.py', 'street_lamps.py',
                   'surfaces.py', 'terrain_blend.py'}
        for indexed_name, name in (('s1_map1_realesrgan_v23.json', 's1_map1_realesrgan_v22.json'),
                                   ('s1_map1_cpu_v24.json', 's1_map1_cpu_v23.json')):
            with self.subTest(shape_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/indexed_name).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, indexed)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in indexed:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The binnacle revisions (v21 / CPU v22) differ from the shape ones only by the source hashes of the cockpit
        # tools, in which the dash's shape in the cockpit picture (the cluster's outline, the lip, the bands, the
        # canopy) is measured on the user's picture instead of written in per-car tables (tools/cockpit3d.py,
        # tools/dash3d.py), and of tools/s1_generate.py (its defaults); every output is unchanged. Kept unchanged, no
        # longer selectable.
        shape = {'cockpit3d.py', 'dash3d.py', 's1_generate.py'}
        for shaped, name in (('s1_map1_realesrgan_v22.json', 's1_map1_realesrgan_v21.json'),
                             ('s1_map1_cpu_v23.json', 's1_map1_cpu_v22.json')):
            with self.subTest(binnacle_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/shaped).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, shape)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in shape:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The materials revisions (v20 / CPU v21) differ from the binnacle ones only by the source hashes of the cockpit
        # tools, in which round 1's binnacle is measured on the user's cockpit picture instead of written in per-car
        # tables (tools/cockpit3d.py, tools/dash3d.py), and of tools/s1_generate.py (its defaults); every output is
        # unchanged. Kept unchanged, no longer selectable.
        binnacle = {'cockpit3d.py', 'dash3d.py', 's1_generate.py'}
        for binned, name in (('s1_map1_realesrgan_v21.json', 's1_map1_realesrgan_v20.json'),
                             ('s1_map1_cpu_v22.json', 's1_map1_cpu_v21.json')):
            with self.subTest(materials_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/binned).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, binnacle)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in binnacle:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The gauges revisions (v19 / CPU v20) differ from the materials ones only by the source hashes of the tools that
        # refine the HD pack's material classes by rules on the materials' texels and usage instead of a part of the
        # per-material table (tools/hd_materials.py, and its users tools/street_lamps.py, which measures the texel
        # density, and tools/surfaces.py; tools/hd_textures.py's description of info bit 13), and of
        # tools/s1_generate.py (its defaults); every output is unchanged. Kept unchanged, no longer selectable.
        materials = {'hd_materials.py', 'hd_textures.py', 's1_generate.py', 'street_lamps.py', 'surfaces.py'}
        for refined, name in (('s1_map1_realesrgan_v20.json', 's1_map1_realesrgan_v19.json'),
                              ('s1_map1_cpu_v21.json', 's1_map1_cpu_v20.json')):
            with self.subTest(gauges_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/refined).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, materials)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in materials:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The plants-rules revisions (v18 / CPU v19) differ from the gauges ones only by the source hashes of the
        # cockpit tools, whose gauges are measured on the user's cockpit picture instead of written in per-car tables and
        # whose Shadow camera note names no real car (tools/cockpit3d.py, tools/dash3d.py), and of tools/s1_generate.py
        # (its defaults); MAP1_cockpit.json differs only by that note. Kept unchanged, no longer selectable.
        gauges = {'cockpit3d.py', 'dash3d.py', 's1_generate.py'}
        for gauged, name in (('s1_map1_realesrgan_v19.json', 's1_map1_realesrgan_v18.json'),
                             ('s1_map1_cpu_v20.json', 's1_map1_cpu_v19.json')):
            with self.subTest(plants_rules_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/gauged).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, gauges)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in gauges:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The props-rules revisions (v17 / CPU v18) differ from the plants-rules ones only by the source hashes of the
        # tools that recognise the plants (their kind, snow and forest-strip style), the original lamp posts and the
        # stands by rules on their shape, texels and placement instead of tables or parts of their names
        # (tools/vegetation3d.py, tools/trees.py, tools/street_lamps.py, tools/crowd3d.py, tools/export_track.py), and of
        # tools/s1_generate.py (its defaults); every output is unchanged. Kept unchanged, no longer selectable.
        plants = {'crowd3d.py', 'export_track.py', 's1_generate.py', 'street_lamps.py', 'trees.py', 'vegetation3d.py'}
        for planted, name in (('s1_map1_realesrgan_v18.json', 's1_map1_realesrgan_v17.json'),
                              ('s1_map1_cpu_v19.json', 's1_map1_cpu_v18.json')):
            with self.subTest(props_rules_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/planted).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, plants)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in plants:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The bonnet revisions (v16 / CPU v17) differ from the props-rules ones only by the source hashes of the tools
        # that recognise the track's see-through objects, stands and tunnel pieces by rules on their shape, texels and
        # placement instead of tables of their names (tools/props3d.py, tools/crowd3d.py), of the physics decoder, which
        # labels its per-difficulty rows by the difficulty file's letter or their position (tools/physics_decode.py), and
        # of tools/s1_generate.py (its defaults); every output is unchanged. Kept unchanged, no longer selectable.
        rules = {'crowd3d.py', 'physics_decode.py', 'props3d.py', 's1_generate.py'}
        for ruled, name in (('s1_map1_realesrgan_v17.json', 's1_map1_realesrgan_v16.json'),
                            ('s1_map1_cpu_v18.json', 's1_map1_cpu_v17.json')):
            with self.subTest(bonnet_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/ruled).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, rules)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in rules:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The Shadow-values revisions (v15 / CPU v16) differ from the bonnet ones by the bonnet's original texture: the
        # source hashes of tools/repair_shadow.py, which no longer paints over the artwork of the bonnet's texture, and of
        # tools/s1_generate.py (its defaults), and tools/shadow_bonnet_texture.py, removed, is no longer pinned. The
        # bonnet's texels and what is made from them change. Kept unchanged, no longer selectable.
        bonnet, removed = {'repair_shadow.py', 's1_generate.py'}, {'shadow_bonnet_texture.py'}
        for bonneted, name in (('s1_map1_realesrgan_v16.json', 's1_map1_realesrgan_v15.json'),
                               ('s1_map1_cpu_v17.json', 's1_map1_cpu_v16.json')):
            with self.subTest(shadow_values_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/bonneted).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(new['tools']), set(old['tools']) - removed)
                self.assertEqual(set(old['tools']) - set(new['tools']), removed)
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, bonnet)
                for tool in removed:
                    self.assertFalse((generation.TOOLS/tool).exists())
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in bonnet | removed:
                        recipe['tools'].pop(tool, None)
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The general-comments revisions (v14 / CPU v15) differ from the Shadow-values ones only by the source hashes of
        # the six tools in which the Shadow's remaining per-car values are found by rules or read from the user's files
        # instead of written in the code (the wheel-arch backing by its model's body flag, the windows from its own
        # model's reflection faces, the bonnet panels over its own front tyres, the name on its dials from the user's
        # CARDAT.TXT), and of tools/s1_generate.py (its defaults); every output is unchanged. Kept unchanged, no longer
        # selectable.
        values = {'cockpit3d.py', 'export_track.py', 'repair_shadow.py', 'shadow_bonnet.py', 'shadow_glazing.py',
                  'shadow_interior.py', 's1_generate.py'}
        for valued, name in (('s1_map1_realesrgan_v15.json', 's1_map1_realesrgan_v14.json'),
                             ('s1_map1_cpu_v16.json', 's1_map1_cpu_v15.json')):
            with self.subTest(general_comments_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/valued).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, values)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in values:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The Shadow-guard revisions (v13 / CPU v14) differ from the general-comments ones only by the source hashes of the
        # ten tools whose comments and docstrings describe the original's content in general terms, without values or
        # names from the game's data files (tools/physics_decode.py's own look-alike notes also name no real car makers,
        # in its own cars.json only), and of tools/s1_generate.py (its defaults); every output is unchanged. Kept
        # unchanged, no longer selectable.
        general = {'crowd3d.py', 'export_track.py', 'flipbook.py', 'ground_fill.py', 'physics_decode.py', 'props3d.py',
                   'scrtrack.py', 'street_lamps.py', 'vegetation3d.py', 'waterfalls.py', 's1_generate.py'}
        for commented, name in (('s1_map1_realesrgan_v14.json', 's1_map1_realesrgan_v13.json'),
                                ('s1_map1_cpu_v15.json', 's1_map1_cpu_v14.json')):
            with self.subTest(shadow_guard_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/commented).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, general)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in general:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The clean-room revisions (v12 / CPU v13) differ from the Shadow-guard ones only by the source hashes of the
        # Shadow's identity guards, which compare the car's wheels with the pivots of its own model in the user's
        # extraction instead of numbers written in the code (tools/repair_shadow.py, tools/shadow_interior.py,
        # tools/scr3d.py and the callers tools/export_track.py and tools/cockpit3d.py), and of tools/s1_generate.py (its
        # defaults); every output is unchanged. Kept unchanged, no longer selectable.
        guards = {'cockpit3d.py', 'export_track.py', 'repair_shadow.py', 'scr3d.py', 'shadow_interior.py', 's1_generate.py'}
        for guarded, name in (('s1_map1_realesrgan_v13.json', 's1_map1_realesrgan_v12.json'),
                              ('s1_map1_cpu_v14.json', 's1_map1_cpu_v13.json')):
            with self.subTest(cleanroom_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/guarded).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, guards)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in guards:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The affinity revisions (v11 / CPU v12) differ from the clean-room ones only by the source hashes of the nine tools
        # whose comments and docstrings no longer name addresses or routines of the original executables (clean room) and
        # of tools/s1_generate.py (its defaults); every output is unchanged. Kept unchanged, no longer selectable.
        cleanroom = {'flipbook.py', 'lzw.py', 'physics_decode.py', 'scrdat.py', 'scrmap.py', 'scrspl.py', 'scrspr.py',
                     'surfaces.py', 'waterfalls.py', 's1_generate.py'}
        for cleaned, name in (('s1_map1_realesrgan_v12.json', 's1_map1_realesrgan_v11.json'),
                              ('s1_map1_cpu_v13.json', 's1_map1_cpu_v12.json')):
            with self.subTest(affinity_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/cleaned).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertEqual(set(old['tools']), set(new['tools']))
                self.assertEqual({tool for tool in new['tools'] if old['tools'][tool] != new['tools'][tool]}, cleanroom)
                for recipe in (old, new):
                    del recipe['id'], recipe['version']
                    for tool in cleanroom:
                        del recipe['tools'][tool]
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The HUD revisions of increment 5b differ from the affinity ones only by the source hash of tools/s1_generate.py
        # (its process affinity fits the machine's cores; every output is unchanged): kept unchanged, no longer selectable.
        for affinity, name in (('s1_map1_realesrgan_v11.json', 's1_map1_realesrgan_v10.json'),
                               ('s1_map1_cpu_v12.json', 's1_map1_cpu_v11.json')):
            with self.subTest(hud_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                new = json.loads((generation.TOOLS/'recipes'/affinity).read_text(encoding='utf-8'))
                self.assertEqual(int(new['version']), int(old['version']) + 1)
                self.assertNotEqual(old['tools']['s1_generate.py'], new['tools']['s1_generate.py'])
                for recipe in (old, new):
                    del recipe['id'], recipe['version'], recipe['tools']['s1_generate.py']
                self.assertEqual(old, new)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The race-screen revisions of increment 5a (no HUD stage) are kept unchanged, no longer selectable.
        for name in ('s1_map1_realesrgan_v9.json', 's1_map1_cpu_v10.json'):
            with self.subTest(race_screen_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                self.assertEqual(old['frontend_methods'], {'menu_letter_marks': 'scale4x', 'race_screen': 'gameh'})
                self.assertNotIn('hud_assets.py', old['tools'])
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The letter-mark revisions of increment 3b (no race screen) are kept unchanged, no longer selectable.
        for name in ('s1_map1_realesrgan_v8.json', 's1_map1_cpu_v9.json'):
            with self.subTest(letter_mark_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                self.assertEqual(old['frontend_methods'], {'menu_letter_marks': 'scale4x'})
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The camera revisions of increment 2 (no letter-mark method) are kept unchanged, no longer selectable.
        for name in ('s1_map1_realesrgan_v7.json', 's1_map1_cpu_v8.json'):
            with self.subTest(camera_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                self.assertIn('s1_cameras.py', old['tools'])
                self.assertNotIn('frontend_methods', old)
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The front-end revisions of increment 0 (nine archives, no camera stage) are kept unchanged, no longer selectable.
        for name in ('s1_map1_realesrgan_v6.json', 's1_map1_cpu_v7.json'):
            with self.subTest(front_end_revision=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                self.assertIn('GFX/GRAF.DAT', {row['path'] for row in old['inputs']})
                self.assertNotIn('s1_cameras.py', old['tools'])
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # The previous revisions (four archives, no front end) are kept unchanged and no longer selectable.
        for name in ('s1_map1_realesrgan_v5.json', 's1_map1_cpu_v6.json'):
            with self.subTest(previous=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                self.assertIn('DATA/GEN.DAT', {row['path'] for row in old['inputs']})
                self.assertNotIn('GFX/GRAF.DAT', {row['path'] for row in old['inputs']})
                self.assertNotIn('s1_frontend.py', old['tools'])
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)
        # Historical revisions stay as they were: three archives, no driving data, no longer selectable.
        for name in ('s1_map1_realesrgan_v4.json', 's1_map1_cpu_v5.json'):
            with self.subTest(historical=name):
                old = json.loads((generation.TOOLS/'recipes'/name).read_text(encoding='utf-8'))
                self.assertNotIn('DATA/GEN.DAT', {row['path'] for row in old['inputs']})
                self.assertNotIn('s1_drive_data.py', old['tools'])
                with self.assertRaises(ValueError): generation.load_recipe(generation.TOOLS/'recipes'/name)

    def test_three_archive_layout_is_rejected(self):
        self.recipe['inputs'] = [row for row in self.recipe['inputs'] if row['path'] != 'DATA/GEN.DAT']
        self.write_recipe()
        with self.assertRaises(ValueError): generation.load_recipe(self.recipe_file)

    def test_layout_without_the_front_end_archives_is_rejected(self):
        self.recipe['inputs'] = [row for row in self.recipe['inputs'] if row['path'] not in generation.FRONTEND_ARCHIVES]
        self.write_recipe()
        with self.assertRaises(ValueError): generation.load_recipe(self.recipe_file)

    def test_independent_outputs_have_identical_receipts_and_bytes(self):
        with mock.patch.object(generation, 'run_stage', side_effect=self.stage):
            self.generate(self.root/'one'); self.generate(self.root/'two')
        one = {p.relative_to(self.root/'one').as_posix():generation.digest(p) for p in (self.root/'one').rglob('*') if p.is_file()}
        two = {p.relative_to(self.root/'two').as_posix():generation.digest(p) for p in (self.root/'two').rglob('*') if p.is_file()}
        self.assertEqual(one, two)
        self.assertIn('frontend/S1_frontend.json', one)

    def test_existing_output_and_input_tree_are_not_adopted(self):
        self.output.mkdir()
        with mock.patch.object(generation, 'run_stage') as stage:
            with self.assertRaises(FileExistsError): self.generate()
            with self.assertRaises(ValueError): self.generate(self.originals/'new-output')
            stage.assert_not_called()
        self.assertEqual(list(self.output.iterdir()), [])

    def test_readable_edition_uses_measured_sources_in_recipe_order(self):
        first = self.originals/'DATA/MAP1.DAT'
        first.write_bytes(first.read_bytes().replace(b'Synthetic', b'Different', 1))
        (self.originals/'DATA/MUSIC.DAT').write_bytes(archive(self.groups['MUSIC'] + [('BONUS.BIN', b'extra', 5, 0)]))
        measured = [dict(path=p, size=(self.originals/p).stat().st_size, sha256=generation.digest(self.originals/p))
                    for p in generation.INPUT_LAYOUT]
        hashes = ''.join(row['sha256'] for row in measured)
        with mock.patch.object(generation, 'run_stage', side_effect=self.stage), \
             mock.patch.object(sys, 'stderr', new_callable=io.StringIO) as errors:
            self.generate(source_hashes=hashes)
        warnings = [line for line in errors.getvalue().splitlines() if line.startswith('Edition warning:')]
        self.assertEqual(len(warnings), 2)
        self.assertIn('Edition warning: DATA/MAP1.DAT: SHA256 '+measured[0]['sha256'], warnings[0])
        self.assertIn('Edition warning: DATA/MUSIC.DAT: size ', warnings[1])
        self.assertIn(measured[-1]['sha256'], warnings[1])
        self.assertNotIn(str(self.originals), '\n'.join(warnings))
        receipt = json.loads((self.output/'content.json').read_text())
        evidence = json.loads((self.output/'generation.json').read_text())
        edition = {'status': 'unverified', 'differing_archives': ['DATA/MAP1.DAT', 'DATA/MUSIC.DAT']}
        self.assertEqual(receipt['recipe']['edition'], edition)
        self.assertEqual(evidence['edition'], edition)
        self.assertEqual(receipt['originals'], measured)
        self.assertEqual(evidence['inputs'], measured)
        for row in measured:
            self.assertEqual(evidence['extraction'][row['path']]['archive_sha256'], row['sha256'])

    def test_source_hashes_reject_malformed_or_changed_selections_before_extraction(self):
        selected = ''.join(row['sha256'] for row in self.recipe['inputs'])
        with mock.patch.object(generation.archives, 'extract') as extract:
            for hashes in ('', selected.upper(), selected+'0', selected[64:]+selected[:64]):
                with self.subTest(length=len(hashes)), self.assertRaisesRegex(ValueError, 'Edition check failed'):
                    self.generate(source_hashes=hashes)
            source = self.originals/'DATA/MAP1.DAT'
            source.write_bytes(source.read_bytes().replace(b'Synthetic', b'Different', 1))
            with self.assertRaisesRegex(ValueError, 'DATA/MAP1.DAT changed since selection'):
                self.generate(source_hashes=selected)
            extract.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_unreadable_or_incomplete_edition_fails_before_extraction(self):
        path = self.originals/'DATA/MAP1.DAT'
        entries = self.groups['MAP1']
        with mock.patch.object(generation.archives, 'extract') as extract:
            for data, reason in ((b'Broken archive.', 'directory'),
                                 (archive(entries[1:]), entries[0][0]),
                                 (archive(entries + [('BAD.BIN', b'x', 1 << 27, 2)]), 'oversized member')):
                path.write_bytes(data)
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, 'Edition check failed: DATA/MAP1.DAT.*'+reason):
                    self.generate()
            extract.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_unreadable_compressed_member_names_its_archive_and_stops_before_conversion(self):
        data = archive(self.groups['MAP1'] + [('BAD.BIN', b'x', 5, 2)])
        (self.originals/'DATA/MAP1.DAT').write_bytes(data)
        with mock.patch.object(generation, 'run_stage') as stage, mock.patch.object(sys, 'stderr', io.StringIO()), \
             self.assertRaisesRegex(ValueError, 'Edition check failed: DATA/MAP1.DAT.*BAD.BIN'):
            self.generate()
        stage.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_unverified_source_cannot_change_between_preflight_and_extraction(self):
        source = self.originals/'DATA/MAP1.DAT'
        previous = source.read_bytes()
        source.write_bytes(previous.replace(b'Synthetic', b'Different', 1))
        extract = generation.archives.extract
        def replace(path, *args, **kwargs):
            source.write_bytes(previous)
            return extract(path, *args, **kwargs)
        with mock.patch.object(generation.archives, 'extract', side_effect=replace), \
             mock.patch.object(sys, 'stderr', io.StringIO()), self.assertRaisesRegex(ValueError, 'DATA/MAP1.DAT.*identity'):
            self.generate()
        self.assertFalse(self.output.exists())

    def test_pinned_dependency_mismatch_fails_before_extraction(self):
        self.recipe['toolchain']['packages']['numpy'] = 'unsupported'
        self.write_recipe()
        with mock.patch.object(generation.archives, 'extract') as extract, self.assertRaises(ValueError):
            self.generate()
        extract.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_source_lock_mismatch_fails_before_extraction(self):
        self.recipe['tools']['s1_generate.py'] = '0'*64
        self.write_recipe()
        with mock.patch.object(generation.archives, 'extract') as extract, self.assertRaises(ValueError):
            self.generate()
        extract.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_failed_stage_never_publishes_success_receipt(self):
        def fail(stage, extraction, content, work, **unused):
            if stage == 'hd': raise ValueError('Injected conversion failure')
            return self.stage(stage, extraction, content, work, **unused)
        with mock.patch.object(generation, 'run_stage', side_effect=fail), self.assertRaises(ValueError):
            self.generate()
        self.assertFalse(self.output.exists())
        staging = list(self.root.glob('.generated.generate-*'))
        self.assertEqual(len(staging), 1)
        self.assertTrue((staging[0]/'.failure.json').exists())
        self.assertFalse((staging[0]/'content/content.json').exists())

    def test_changed_original_during_conversion_prevents_publication(self):
        def mutate(stage, extraction, content, work, **unused):
            result = self.stage(stage, extraction, content, work, **unused)
            if stage == 'cockpit' and unused['track'] == 'MAP1':
                (self.originals/self.recipe['inputs'][0]['path']).write_bytes(b'External change during conversion.\n')
            return result
        with mock.patch.object(generation, 'run_stage', side_effect=mutate), self.assertRaises(ValueError):
            self.generate()
        self.assertFalse(self.output.exists())

    def test_changed_recipe_during_conversion_prevents_publication(self):
        def mutate(stage, extraction, content, work, **unused):
            result = self.stage(stage, extraction, content, work, **unused)
            if stage == 'cockpit' and unused['track'] == 'MAP1': self.recipe_file.write_text(self.recipe_file.read_text()+' ')
            return result
        with mock.patch.object(generation, 'run_stage', side_effect=mutate), self.assertRaises(ValueError):
            self.generate()
        self.assertFalse(self.output.exists())

    def test_missing_and_unexpected_outputs_prevent_publication(self):
        def unexpected(stage, extraction, content, work, **unused):
            result = self.stage(stage, extraction, content, work, **unused)
            if stage == 'cockpit' and unused['track'] == 'MAP1': (content/'untracked.py').write_text('raise RuntimeError("never execute")\n')
            return result
        with mock.patch.object(generation, 'run_stage', side_effect=unexpected), self.assertRaises(ValueError):
            self.generate()
        self.assertFalse(self.output.exists())

    def test_gpu_workers_receive_adapter_and_preserve_safe_setup_diagnostics(self):
        luid = '0102030405060708'
        def changed(command, **kwargs):
            self.assertEqual(command[command.index('--gpu-luid')+1], luid)
            kwargs['stdout'].write(reason+': private driver details\n')
            return mock.Mock(returncode=1)
        with mock.patch.object(generation.subprocess, 'run', side_effect=changed):
            for reason in ('GPU selection failed', 'GPU resource gate', 'Another TSE GPU operation'):
                work = self.root/reason
                (work/'logs').mkdir(parents=True)
                for stage in ('hd','frontend','hud','props'):
                    with self.subTest(stage=stage, reason=reason), self.assertRaisesRegex(
                            ValueError, '^'+reason+' during '+stage+'$'):
                        generation.run_stage(stage, self.originals, work/'content', work,
                                             upscaler_root=work/'upscaler', gpu_luid=luid)

    def test_worker_command_is_isolated_and_ambient_overrides_removed(self):
        work = self.root/'work'; work.mkdir(); (work/'logs').mkdir(); (work/'empty-fullres').mkdir()
        content = self.root/'content'; content.mkdir()
        generation.write_json(work/'logs/hd_imports.json', {'stage':'hd', 'modules':{}})
        def subprocess_stub(command, **kwargs):
            self.assertEqual(command[1:3], ['-I', '-B'])
            self.assertEqual(kwargs['cwd'], generation.TOOLS.parent)
            self.assertFalse(kwargs.get('shell', False))
            for variable in ('GROUND_FILL_DUMP', 'GROUND_FILL_DEBUG', 'PYTHONPATH', 'PYTHONHOME'):
                self.assertNotIn(variable, kwargs['env'])
            self.assertIn('--cpu-upscale', command)
            self.assertIn('--no-upscayl', command)
            kwargs['stdout'].write('Synthetic worker invocation.\n')
            return mock.Mock(returncode=0)
        with mock.patch.dict(os.environ, {'GROUND_FILL_DUMP':'outside.npz', 'PYTHONPATH':'untrusted'}), \
             mock.patch.object(generation.subprocess, 'run', side_effect=subprocess_stub):
            generation.run_stage('hd', self.originals, content, work, recipe_path=self.recipe_file)

    def test_animated_track_set_is_pinned_in_both_profiles(self):
        for path in (generation.CPU_RECIPE_PATH, generation.RECIPE_PATH):
            original = generation.load_recipe(path)
            generation.verify_toolchain(original)
            for change in (dict(tracks=['MAP1']), dict(tracks=original['tracks'][::-1]),
                           dict(ready_cars=[]), dict(ready_cars=[False]), dict(ready_cars=[0.0]),
                           dict(ready_cars=[0, 0]), dict(ready_cars=[0, 1]), dict(ready_cars=None),
                           dict(animated_textures=False), dict(props=False), dict(manual_paint=False),
                           dict(rival_paint=False), dict(detail_layout=False), dict(sky_hd=False), dict(inputs=original['inputs'][::-1])):
                self.recipe = dict(original, **change)
                self.write_recipe()
                with self.assertRaises(ValueError):
                    generation.load_recipe(self.recipe_file)
            for track in generation.TRACKS:
                args = generation.stage_arguments('export', self.root, self.output, self.root, original, track=track)
                self.assertEqual(args[1:4], [track, 'AUTO00', str(self.output/(track+'.scrm'))])
                self.assertIn('--rebuild-cars', args)
                self.assertIn('--roadside-clearance', args)
                self.assertIn('--detail-layout', args)
                sky = generation.stage_arguments('sky', self.root, self.output, self.root, original, track=track)
                self.assertEqual(sky, ['--track', str(self.output/(track+'.scrm')),
                                       '--out', str(self.output/(track+'_skyhd.png'))])
                with self.assertRaisesRegex(ValueError, 'Unsupported stage'):
                    generation.stage_arguments('sky', self.root, self.output, self.root, original, track=track+'I')
                self.assertNotIn('--no-anim', args)

    def test_prop_revision_reuses_inputs_and_the_selected_upscaler(self):
        for path, old, props, timed, sets, manual, rival_paint, previous_sky in (
                (generation.RECIPE_PATH, 's1_tracks_realesrgan_v35.json', 's1_tracks_realesrgan_v36.json',
                 's1_tracks_realesrgan_v37.json', 's1_tracks_realesrgan_v38.json', 's1_tracks_realesrgan_v39.json',
                 's1_tracks_realesrgan_v40.json', 's1_tracks_realesrgan_v44.json'),
                (generation.CPU_RECIPE_PATH, 's1_tracks_cpu_v36.json', 's1_tracks_cpu_v37.json',
                 's1_tracks_cpu_v38.json', 's1_tracks_cpu_v39.json', 's1_tracks_cpu_v40.json', 's1_tracks_cpu_v41.json',
                 's1_tracks_cpu_v45.json')):
            previous = json.loads(path.with_name(old).read_bytes())
            current = json.loads(path.with_name(props).read_bytes())
            awards = json.loads(path.with_name(timed).read_bytes())
            columns = json.loads(path.with_name(sets).read_bytes())
            for before, after in ((current, awards), (awards, columns)):
                self.assertEqual(int(before['version']) + 1, int(after['version']))
                self.assertEqual(before.keys(), after.keys())
                self.assertEqual({k for k in after if before[k] != after[k]}, {'version', 'id', 'tools'})
                self.assertEqual(before['tools'].keys(), after['tools'].keys())
                self.assertEqual({n for n in after['tools'] if before['tools'][n] != after['tools'][n]},
                                 {'s1_generate.py', 's1_props.py'})
            paint = json.loads(path.with_name(manual).read_bytes())
            self.assertEqual(int(paint.pop('version')), int(columns.pop('version')) + 1)
            self.assertEqual(paint.pop('id').rsplit('-v', 1)[0], columns.pop('id').rsplit('-v', 1)[0])
            self.assertIs(paint.pop('manual_paint'), True)
            paint['tools'].pop('s1_paint.py')
            for name in ('cockpit3d.py', 's1_generate.py', 's1_reverse.py', 'hd_textures.py'):
                self.assertNotEqual(paint['tools'].pop(name), columns['tools'].pop(name))
            self.assertEqual(paint, columns)
            paint = json.loads(path.with_name(manual).read_bytes())
            rivals = json.loads(path.with_name(rival_paint).read_bytes())
            self.assertEqual(int(rivals.pop('version')), int(paint.pop('version')) + 1)
            self.assertEqual(rivals.pop('id').rsplit('-v', 1)[0], paint.pop('id').rsplit('-v', 1)[0])
            self.assertIs(rivals.pop('rival_paint'), True)
            for name in ('cockpit3d.py', 's1_generate.py', 's1_paint.py', 'hd_textures.py'):
                self.assertNotEqual(rivals['tools'].pop(name), paint['tools'].pop(name))
            self.assertEqual(rivals, paint)
            rivals = json.loads(path.with_name(rival_paint).read_bytes())
            def revision(number):
                # The CPU recipe follows its matching upscaler revision.
                suffix = number + int(path == generation.CPU_RECIPE_PATH)
                return path.with_name(f"{path.stem.rsplit('_v', 1)[0]}_v{suffix}.json")

            previous_sky = path.with_name(previous_sky)
            sky = json.loads(previous_sky.read_bytes())
            previous_ready = revision(46)
            ready = json.loads(previous_ready.read_bytes())
            before_mirrors = revision(52)
            upgrade = json.loads(before_mirrors.read_bytes())
            fitted = generation.load_recipe(path)
            # Each later fit must leave the input archives, available cars and
            # renderer choices intact. Keep the scope of each pin explicit.
            for number, additions, updates in (
                    (104, (), ('dash3d.py', 'fitted_cabin.py')),
                    (102, (), ('s1_frontend.py', 's1_drive_data.py')),
                    (100, (), ('s1_frontend.py',)),
                    (98, (), ('props3d.py',)),
                    (96, (), ('fitted_cabin.py',)),
                    (94, (), ('measured_details.py',)),
                    (92, (), ('shadow_interior.py', 'cockpit3d.py')),
                    (90, (), ('repair_shadow.py', 'shadow_mesh.py', 'shadow_bonnet.py')),
                    (88, (), ('shadow_mirrors.py', 'fitted_mirrors.py')),
                    (86, (), ('repair_shadow.py', 'shadow_mesh.py', 'repair_yankee.py', 'export_track.py')),
                    (84, (), ('repair_shadow.py', 'shadow_mesh.py')),
                    (82, (), ('fitted_cabin.py',)),
                    (80, (), ('dash3d.py',)),
                    (78, (), ('fitted_cabin.py',)),
                    (76, (), ('cockpit3d.py',)),
                    (74, (), ('cockpit3d.py', 'dash3d.py', 'fitted_cabin.py', 'shadow_interior.py')),
                    (72, (), ('cockpit3d.py',)),
                    (70, (), ('cockpit3d.py', 'dash3d.py', 'fitted_cabin.py')),
                    (68, (), ('cockpit3d.py', 'fitted_cabin.py', 'shadow_interior.py')),
                    (66, (), ('cockpit3d.py', 'fitted_cabin.py')),
                    (64, ('wheel_backs.py',), ('add_shadow_mirrors.py',)),
                    (62, (), ('fitted_cabin.py', 'fitted_mirrors.py', 'measured_details.py'))):
                prior_path = revision(number)
                with self.assertRaisesRegex(ValueError, 'historical'):
                    generation.load_recipe(prior_path)
                prior = json.loads(prior_path.read_bytes())
                self.assertEqual(int(fitted['version']), int(prior['version']) + 2)
                self.assertEqual(fitted['id'].rsplit('-v', 1)[0], prior['id'].rsplit('-v', 1)[0])
                self.assertEqual(fitted['tools'].keys() - prior['tools'].keys(), set(additions))
                for name in additions:
                    self.assertTrue(fitted['tools'].pop(name))
                for name in ('s1_generate.py', *updates):
                    self.assertNotEqual(fitted['tools'][name], prior['tools'][name])
                    fitted['tools'][name] = prior['tools'][name]
                if number == 102:
                    self.assertEqual(fitted['notes'].pop(),
                                     'The local stereo panel and speech tables share the front-end pack. '
                                     'Driving markers carry the optional bend flag.')
                self.assertEqual(dict(fitted, id=prior['id'], version=prior['version']), prior)
                fitted = prior
            old_path = revision(60)
            combined = json.loads(old_path.read_bytes())
            with self.assertRaisesRegex(ValueError, 'historical'):
                generation.load_recipe(old_path)
            self.assertEqual(int(fitted['version']), int(combined['version']) + 2)
            self.assertEqual(fitted['ready_cars'], list(synthetic_cars.PAIRED))
            self.assertEqual(fitted['id'].rsplit('-v', 1)[0], combined['id'].rsplit('-v', 1)[0])
            fitted.update(id=combined['id'], version=combined['version'], ready_cars=combined['ready_cars'])
            new_tools = {'fitted_cabin.py', 'fitted_mirrors.py', 'measured_details.py', 'add_fitted_mirrors.py'}
            self.assertEqual(fitted['tools'].keys() - combined['tools'].keys(), new_tools)
            for name in new_tools:
                fitted['tools'].pop(name)
            for name in ('cockpit3d.py', 's1_paint.py', 's1_generate.py', 's1_generation_worker.py',
                         'add_shadow_mirrors.py', 'car_contacts.py'):
                self.assertNotEqual(fitted['tools'][name], combined['tools'][name])
                fitted['tools'][name] = combined['tools'][name]
            self.assertEqual(fitted, combined)
            old_mirrors = revision(56)
            mirrors = json.loads(old_mirrors.read_bytes())
            with self.assertRaisesRegex(ValueError, 'historical'):
                generation.load_recipe(old_mirrors)
            self.assertEqual(int(combined['version']), int(mirrors['version']) + 4)
            self.assertEqual(combined['id'].rsplit('-v', 1)[0], mirrors['id'].rsplit('-v', 1)[0])
            combined.update(id=mirrors['id'], version=mirrors['version'])
            extensions = {'repair_tiger.py', 'repair_hammer.py', 'repair_rising_sun.py', 'repair_panther.py',
                          'repair_yankee.py', 'repair_bullet.py', 'car_body.py', 'body_panels.py',
                          'car_contacts.py', 's1_bodies.py'}
            self.assertEqual(combined['tools'].keys() - mirrors['tools'].keys(), extensions)
            for name in extensions:
                combined['tools'].pop(name)
            for name in ('s1_generate.py', 'export_track.py', 'hd_textures.py'):
                self.assertNotEqual(combined['tools'][name], mirrors['tools'][name])
                combined['tools'][name] = mirrors['tools'][name]
            self.assertEqual(combined, mirrors)
            # The inventory and HD usage changes were made independently of
            # the bodywork. They must preserve the older recipe's scope.
            earlier = ready
            for number in (54, 58):
                paint_path = revision(number)
                inventory = json.loads(paint_path.read_bytes())
                tools = dict(inventory['tools'])
                for name in ('hd_textures.py', 's1_generate.py'):
                    self.assertNotEqual(tools[name], earlier['tools'][name])
                    tools[name] = earlier['tools'][name]
                self.assertEqual(dict(inventory, tools=tools, id=earlier['id'], version=earlier['version']), earlier)
                with self.assertRaisesRegex(ValueError, 'historical'):
                    generation.load_recipe(paint_path)
                earlier = inventory
            self.assertEqual(int(mirrors['version']), int(upgrade['version']) + 4)
            self.assertEqual(mirrors['id'].rsplit('-v', 1)[0], upgrade['id'].rsplit('-v', 1)[0])
            mirrors.update(id=upgrade['id'], version=upgrade['version'])
            mirrors['tools'].pop('add_shadow_mirrors.py')
            for name in ('s1_generate.py', 's1_generation_worker.py'):
                self.assertNotEqual(mirrors['tools'][name], upgrade['tools'][name])
                mirrors['tools'][name] = upgrade['tools'][name]
            self.assertEqual(mirrors, upgrade)
            with self.assertRaisesRegex(ValueError, 'historical'):
                generation.load_recipe(before_mirrors)
            self.assertEqual(int(upgrade['version']), int(ready['version']) + 6)
            self.assertEqual(upgrade['id'].rsplit('-v', 1)[0], ready['id'].rsplit('-v', 1)[0])
            upgrade.update(id=ready['id'], version=ready['version'])
            for name in ('cockpit3d.py', 'shadow_interior.py', 'shadow_mirrors.py', 'shadow_bonnet.py',
                         'repair_shadow.py', 'shadow_mesh.py', 's1_generate.py'):
                self.assertNotEqual(upgrade['tools'][name], ready['tools'][name])
                upgrade['tools'][name] = ready['tools'][name]
            self.assertEqual(upgrade, ready)
            with self.assertRaisesRegex(ValueError, 'historical'):
                generation.load_recipe(previous_ready)
            self.assertEqual(ready.pop('ready_cars'), [0])
            self.assertEqual(int(ready['version']), int(sky['version']) + 2)
            self.assertEqual(ready['id'].rsplit('-v', 1)[0], sky['id'].rsplit('-v', 1)[0])
            self.assertNotEqual(ready['tools']['s1_generate.py'], sky['tools']['s1_generate.py'])
            ready['tools']['s1_generate.py'] = sky['tools']['s1_generate.py']
            self.assertEqual(ready, dict(sky, id=ready['id'], version=ready['version']))
            with self.assertRaises(ValueError):
                generation.load_recipe(previous_sky)
            previous_layout = revision(42)
            layout = json.loads(previous_layout.read_bytes())
            self.assertEqual(int(sky.pop('version')), int(layout['version']) + 2)
            self.assertEqual(sky.pop('id').rsplit('-v', 1)[0], layout['id'].rsplit('-v', 1)[0])
            self.assertIs(sky.pop('sky_hd'), True)
            sky['tools'].pop('s1_sky.py')
            for name in ('s1_generate.py', 's1_generation_worker.py'):
                self.assertNotEqual(sky['tools'][name], layout['tools'][name])
                sky['tools'][name] = layout['tools'][name]
            self.assertEqual(sky, {k: v for k, v in layout.items() if k not in ('version', 'id')})
            with self.assertRaisesRegex(ValueError, 'historical'):
                generation.load_recipe(previous_layout)
            previous_pace = revision(41)
            pace = json.loads(previous_pace.read_bytes())
            self.assertEqual(int(layout.pop('version')), int(pace['version']) + 1)
            self.assertEqual(layout.pop('id').rsplit('-v', 1)[0], pace['id'].rsplit('-v', 1)[0])
            self.assertIs(layout.pop('detail_layout'), True)
            low = {f'GFX/{t}L.DAT' for t in generation.TRACKS}
            layout['inputs'] = [row for row in layout['inputs'] if row['path'] not in low]
            layout['tools'].pop('s1_detail.py')
            for name in ('s1_generate.py', 'export_track.py', 'veg_export.py'):
                self.assertNotEqual(layout['tools'][name], pace['tools'][name])
                layout['tools'][name] = pace['tools'][name]
            self.assertEqual(layout, {k: v for k, v in pace.items() if k not in ('version', 'id')})
            with self.assertRaisesRegex(ValueError, 'historical'):
                generation.load_recipe(previous_pace)
            self.assertEqual(int(pace.pop('version')), int(rivals.pop('version')) + 1)
            self.assertEqual(pace.pop('id').rsplit('-v', 1)[0], rivals.pop('id').rsplit('-v', 1)[0])
            for name in ('s1_generate.py', 's1_drive_data.py'):
                self.assertNotEqual(pace['tools'].pop(name), rivals['tools'].pop(name))
            self.assertEqual(pace, rivals)
            for legacy in (props, timed, sets, manual, rival_paint):
                with self.assertRaisesRegex(ValueError, 'historical'):
                    generation.load_recipe(path.with_name(legacy))
            self.assertEqual(int(previous.pop('version')) + 1, int(current.pop('version')))
            self.assertEqual(previous.pop('id').rsplit('-v', 1)[0], current.pop('id').rsplit('-v', 1)[0])
            self.assertIs(current.pop('props'), True)
            current['tools'].pop('s1_props.py')
            for name in ('s1_generate.py', 's1_generation_worker.py', 'hd_textures.py'):
                self.assertNotEqual(previous['tools'].pop(name), current['tools'].pop(name))
            self.assertEqual(previous, current)
            with self.assertRaisesRegex(ValueError, 'historical'):
                generation.load_recipe(path.with_name(old))

    def test_last_track_corrupt_hd_table_prevents_publication(self):
        def damaged(stage, extraction, content, work, **kwargs):
            result = self.stage(stage, extraction, content, work, **kwargs)
            if stage == 'hd' and kwargs['track'] == 'MAP6':
                table = content/'MAP6_hd.bin'
                table.write_bytes(table.read_bytes()[:-1])
            return result
        with mock.patch.object(generation, 'run_stage', side_effect=damaged), self.assertRaisesRegex(ValueError, 'HD'):
            self.generate()
        self.assertFalse(self.output.exists())

    def test_recipe_rejects_unknown_scope_and_tool_path_escape(self):
        self.recipe['track'] = 'S2MAP1'
        self.write_recipe()
        with self.assertRaises(ValueError): generation.load_recipe(self.recipe_file)
        for name in ('../outside.py', '/outside.py', 'C:/outside.py', '..\\outside.py'):
            with self.subTest(name=name), self.assertRaises(ValueError): generation.source_file(name)


class ProcessAffinityTests(unittest.TestCase):
    """The cores of the constrained process (tools/s1_generate.py affinity_mask and its copies in tools/check_s1_races.py
    and tools/check_shadow_contacts.py) on invented affinity masks: bit n = logical core n."""
    CASES = ((0xFFFF, 0xF0),        # 16 logical cores: exactly cores 4-7
             (0xFFFFFFFF, 0xF0),    # 32
             (0xFF, 0xF0),          # 8
             (0xF0, 0xF0),          # already on cores 4-7
             (0x3F, 0x30),          # 6: cores 4-5
             (0x1F, 0x10),          # 5: core 4
             (0x55, 0x50),          # cores 0, 2, 4, 6: cores 4 and 6
             (0xF, 0xC),            # 4 (the test pipeline's runner): the upper half, cores 2-3
             (0xC, 0xC),            # cores 2-3 (constrained again)
             (0x7, 0x6),            # 3: cores 1-2
             (0x3, 0x3),            # 2: both
             (0x2, 0x2),            # core 1 only
             (0x1, 0x1),            # 1
             (0xF00, 0xC00),        # cores 8-11 only: cores 10-11
             (0x1000F, 0x1000C))    # cores 0-3 and 16: the upper half of the five, cores 2, 3 and 16

    def implementations(self):
        import check_s1_races
        with mock.patch.object(sys, 'path', list(sys.path)), mock.patch.dict(os.environ):
            import check_shadow_contacts  # it puts tools/physics on the path and sets the numerical threads
        return {'s1_generate': generation.affinity_mask, 'check_s1_races': check_s1_races.affinity_mask,
                'check_shadow_contacts': check_shadow_contacts.affinity_mask}

    def test_invented_masks(self):
        for tool, choose in self.implementations().items():
            for available, expected in self.CASES:
                with self.subTest(tool=tool, available=hex(available)):
                    chosen = choose(available)
                    self.assertEqual(chosen, expected)
                    self.assertEqual(chosen & ~available, 0)  # never a core the process may not use
                    if available & 0xF0 or bin(available).count('1') <= 4:
                        self.assertEqual(choose(chosen), chosen)  # constraining again changes nothing
            with self.subTest(tool=tool, available='none'), self.assertRaises(ValueError):
                choose(0)

    @unittest.skipUnless(os.name == 'nt', 'Windows process affinity')
    def test_constrain_process_sets_a_valid_mask_on_this_machine(self):
        import ctypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.GetPriorityClass.argtypes = [ctypes.c_void_p]
        kernel.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
                                                  ctypes.POINTER(ctypes.c_size_t)]
        kernel.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        def masks():
            process, system = ctypes.c_size_t(), ctypes.c_size_t()
            self.assertTrue(kernel.GetProcessAffinityMask(kernel.GetCurrentProcess(), ctypes.byref(process),
                                                          ctypes.byref(system)))
            return process.value, system.value
        before, system = masks()
        expected = generation.affinity_mask(before)
        with mock.patch.dict(os.environ):
            generation.constrain_process()
        after, system_after = masks()
        self.assertEqual(system_after, system)
        if after != expected:  # acceptable only where Windows keeps a job object's cores (a container's CPU set)
            kernel.SetProcessAffinityMask(kernel.GetCurrentProcess(), expected)
            self.assertEqual((after, masks()[0]), (before, before))
        self.assertEqual(kernel.GetPriorityClass(kernel.GetCurrentProcess()), 0x4000)  # BelowNormal


class CpuHdTests(unittest.TestCase):
    def test_cpu_mode_is_deterministic_and_never_calls_upscaler(self):
        with tempfile.TemporaryDirectory(prefix='tse-cpu-hd-') as tmp:
            root = Path(tmp)
            atlas = np.full((8, 256, 4), (70, 90, 120, 255), dtype=np.uint8)
            source = ({(0, 7 | (7 << 16)): False}, atlas, {}, {})
            outputs = []
            for name in ('one', 'two'):
                output = root/name
                arguments = ['hd_textures.py', str(root/'MAP1.scrm'), '--out', str(output),
                             '--cpu-upscale', '--no-upscayl', '--jobs', '1', '--detail', '0', '--reflect', '0']
                with mock.patch.object(sys, 'argv', arguments), mock.patch.object(hd, 'load_scrm', return_value=source), \
                     mock.patch.object(hd, 'run_upscayl', side_effect=AssertionError('GPU must not run')):
                    self.assertIn(hd.main(), (0, None))
                outputs.append({p.name:generation.digest(p) for p in output.iterdir()})
                metadata = json.loads((output/'MAP1_hd_materials.json').read_text())
                self.assertEqual(metadata['base'], 'cpu-bicubic')
            self.assertEqual(outputs[0], outputs[1])

    def test_cpu_mode_rejects_ambiguous_pack_cache_or_model(self):
        for option in ('--base-pack', '--cache', '--upscayl', '--model'):
            with self.subTest(option=option), mock.patch.object(sys, 'argv', ['hd_textures.py','MAP1.scrm','--cpu-upscale',option,'unused']), \
                 mock.patch.object(hd, 'load_scrm') as load, self.assertRaises(SystemExit):
                hd.main()
            load.assert_not_called()


if __name__ == '__main__':
    unittest.main()
