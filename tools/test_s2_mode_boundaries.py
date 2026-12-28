"""Offline standalone menu and explicit-profile guards, using invented content only."""
from copy import deepcopy
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from test_installation import synthetic_track
from test_s1_front_flow import EXE, REPO, write_index


MODES = (
    ('split', '--split-screen', ''),
    ('host', '--host', '28765'),
    ('join', '--join', 'direct.test:28766'),
    ('online', '--match', 'relay.test:28767'),
    ('online', '--match', 'relay.test:28767/trial'),
    ('destruction', '--destruction', 'stadium'),
)


def destruction_events():
    for venue in ('stadium', 'docks', 'bowl'):
        yield ('--destruction', venue)
        yield ('--destruction', venue, '--playoffs')
    for venue in ('cross', 'merge'):
        for rule in ('penalty', 'qualify'):
            yield ('--destruction', venue, '--circuit-rule', rule)


def destruction_track(models):
    # Give the synthetic scene one triangle per body and the atlas width used by the arenas.
    scene = bytearray(synthetic_track(models=models, paths=2))
    struct.pack_into('<I', scene, 20, 256)
    start = 60 + 64 * len(models)
    for i, point in enumerate(((-.8, 0, 1.8), (0, .8, -1.8), (.8, 0, 1.8))):
        struct.pack_into('<3f', scene, start + 48 * i, *point)
    atlas = start + 3 * 48 + 3 * 4
    scene[atlas:atlas + 4] *= 256
    return scene


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to the native build')
class ModeBoundaries(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='mode checks ')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.index = write_index(self.root/'index.json', None, ('MAP1', 'MAP2'), s1_models=(0, 1))
        self.data = json.loads(self.index.read_text(encoding='utf-8'))
        self.data['cars'].append(dict(id='spare', game='s1', part='auto01', title='SPARE'))
        self.data['games'][0]['cars'].append('spare')
        for track in self.data['tracks'][:2]:
            track['sets'][0]['cars'].append('spare')
        self.settings = self.root/'settings.json'
        self.last = dict(game='s1', laps=8, host_port=28765, join_address='direct.test:28766',
                         s1=dict(track='s1_map2', car='spare'), s2=dict(track='dormant', car='parked'))
        self.direct = (('--host', str(self.last['host_port']), '--autostart', '2'),
                       ('--join', self.last['join_address']))
        self.settings.write_text(json.dumps(dict(last=self.last)), encoding='utf-8')

    def menu(self, steps, *, reload=True):
        script = self.root/'steps.txt'
        script.write_text(('reload-settings\n' if reload else '') + steps, encoding='utf-8')
        self.index.write_text(json.dumps(self.data), encoding='utf-8')
        result = subprocess.run([EXE, '--menu-test', script, '--content-index', self.index, '--settings', self.settings],
                                cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('0 failed', result.stdout + result.stderr)

    def test_missing_or_foreign_field_leaves_no_standalone_entry(self):
        before = self.settings.read_bytes()
        for grid, cars in ((1, ['s1_c1']), (3, []), (3, ['unknown']), (3, ['s2_c1']), (3, ['s1_c1', 's2_c1'])):
            with self.subTest(grid=grid, cars=cars):
                for track in self.data['tracks'][:2]:
                    track['grid'] = grid
                    track['sets'][0]['cars'] = cars
                self.menu('expect key s1\nexpect enabled s2 no\nexpect no-key multi\n'
                          'expect no-key destruction\nselect s2\nexpect key s1\nexpect command none\n')
                self.assertEqual(self.settings.read_bytes(), before)
        self.data['tracks'] = [t for t in self.data['tracks'] if t['game'] == 's2']
        self.menu((REPO/'tests/menu/s2_only_setup.txt').read_text(encoding='utf-8') + '\nexpect command none\n')
        self.assertEqual(self.settings.read_bytes(), before)

    def test_ambiguous_game_or_car_hides_both_standalone_entries(self):
        source = self.data
        before = self.settings.read_bytes()
        for case in ('duplicate game', 'duplicate car', 'missing car link', 'foreign car link', 'repeated car link'):
            with self.subTest(case=case):
                self.data = deepcopy(source)
                games, cars = self.data['games'], self.data['cars']
                if case == 'duplicate game':
                    games.append(dict(games[0]))
                elif case == 'duplicate car':
                    cars.append(dict(cars[0], game='s2'))
                elif case == 'missing car link':
                    games[0]['cars'].remove('spare')
                elif case == 'foreign car link':
                    games[1]['cars'].append('spare')
                else:
                    games[0]['cars'].append('spare')
                self.menu('expect key s1\nexpect enabled s2 no\nexpect no-key multi\n'
                          'expect no-key destruction\nexpect command none\n')
                self.assertEqual(self.settings.read_bytes(), before)

    def test_only_the_conflicting_layout_is_excluded(self):
        source = self.data
        before = self.settings.read_bytes()
        for case in ('duplicate layout', 'missing link', 'foreign link', 'repeated link', 'shared pack'):
            with self.subTest(case=case):
                self.data = deepcopy(source)
                games, tracks = self.data['games'], self.data['tracks']
                layout = tracks[1]['id']
                if case == 'duplicate layout':
                    tracks.append(dict(tracks[2], id=layout))
                elif case == 'missing link':
                    games[0]['tracks'].remove(layout)
                elif case == 'foreign link':
                    games[1]['tracks'].append(layout)
                elif case == 'repeated link':
                    games[0]['tracks'].append(layout)
                else:
                    # The other title references the S1 pack with different spelling.
                    tracks[2]['sets'][0]['file'] = './Map2.SCRM'
                self.menu('select multi\naccept\nselect host\naccept\nexpect row TRACK = TRACK MAP1\n'
                          'select track\naccept\nexpect rows 1\nback\nback\nback\nexpect command none\n'
                          'select destruction\naccept\nselect start\naccept\nexpect command launch\n'
                          'expect kind destruction\nexpect arg --track MAP1.scrm\nexpect command none\n')
                self.assertEqual(self.settings.read_bytes(), before)

    def test_host_and_join_ignore_a_saved_layout_id_owned_by_both_games(self):
        source = self.data
        before = self.settings.read_bytes()
        for foreign_first in (True, False):
            with self.subTest(foreign_first=foreign_first):
                self.data = deepcopy(source)
                tracks = self.data['tracks']
                layout = self.last['s1']['track']
                tracks[2]['id'] = layout
                self.data['games'][1]['tracks'] = [layout]
                if foreign_first:
                    tracks[1], tracks[2] = tracks[2], tracks[1]
                for mode in ('host', 'join'):
                    self.menu(f'select multi\naccept\nselect {mode}\naccept\nexpect row TRACK = TRACK MAP1\n'
                              'select track\naccept\nexpect rows 1\nback\nexpect row CAR = SPARE\n'
                              'back\nback\nexpect key multi\nexpect command none\n')
                    self.assertEqual(self.settings.read_bytes(), before)
                # With no usable alternative, the saved layout cannot reopen either route.
                tracks[0]['grid'] = 1
                self.menu('expect no-key multi\nexpect enabled s2 no\nexpect command none\n')
                self.assertEqual(self.settings.read_bytes(), before)

    def test_cancel_draft_preserves_nondefault_choices(self):
        before = self.settings.read_bytes()
        self.menu("""
            select multi
            accept
            select host
            accept
            expect row PORT = 28765
            select track
            left
            select car
            left
            select laps
            right
            select port
            erase 5
            expect enabled start no
            back
            select join
            accept
            expect row HOST ADDRESS = direct.test:28766
            select address
            erase 40
            expect enabled start no
            back
            back
            expect key multi
            expect command none
        """)
        self.assertEqual(self.settings.read_bytes(), before)
        self.menu('expect setting last.s1.track s1_map2\nexpect setting last.s1.car spare\n'
                  'expect setting last.laps 8\nexpect setting last.host_port 28765\n'
                  'expect setting last.join_address direct.test:28766\n')

    def test_ineligible_saved_field_is_absent_and_back_keeps_it_dormant(self):
        before = self.settings.read_bytes()
        track = self.data['tracks'][1]
        for grid, cars in ((1, ['spare']), (3, ['unknown']), (3, ['spare', 's2_c1'])):
            with self.subTest(grid=grid, cars=cars):
                track['grid'] = grid
                track['sets'][0]['cars'] = cars
                self.menu('select multi\naccept\nselect host\naccept\nexpect row TRACK = TRACK MAP1\n'
                          'select track\naccept\nexpect rows 1\nback\nback\nback\nexpect command none\n')
                self.assertEqual(self.settings.read_bytes(), before)

    def test_each_standalone_request_keeps_the_s1_field_and_direct_address(self):
        # A foreign car invalidates the first field even though its track is marked S1.
        self.data['tracks'][0]['sets'][0]['cars'].append('s2_c1')
        for mode, flag, value in MODES:
            with self.subTest(mode=mode, value=value):
                if mode == 'destruction':
                    steps = 'select destruction\naccept\n'
                else:
                    steps = ('select multi\naccept\nselect ' + mode + '\naccept\nselect track\naccept\n'
                             'expect rows 1\nback\nexpect row TRACK = TRACK MAP2\n')
                if mode == 'online':
                    steps += 'select address\nerase 48\ntype ' + value + '\n'
                self.menu(steps + 'expect row CAR = SPARE\nselect start\naccept\nexpect command launch\n'
                          f'expect kind {mode}\nexpect arg {flag} {value}\nexpect arg --track MAP2.scrm\n'
                          'expect arg --player-car 1\nexpect no-arg --driving-data\nexpect command none\n')
                saved = json.loads(self.settings.read_text(encoding='utf-8'))['last']
                self.assertEqual({key: saved[key] for key in self.last}, self.last)
                self.assertNotIn('relay.test', self.settings.read_text(encoding='utf-8'))

    def test_stale_standalone_roster_cannot_save_the_draft_or_queue_a_launch(self):
        self.data['tracks'][0]['grid'] = 1  # Destruction takes the first eligible layout.
        sets = self.data['tracks'][1]['sets']
        sets[0]['cars'] = ['s1_c1']
        sets.append(dict(file='selected.scrm', cars=['spare'], s1_models=[1]))
        selected = self.root/'selected.scrm'
        scene = synthetic_track(models=(0, 1), paths=10)
        # Leave the selected model intact. Only the other body has changed since indexing.
        mixed = scene.replace(struct.pack('<32s', b'auto00'), struct.pack('<32s', b's2_99_body'))
        selected.write_bytes(mixed)
        before = self.settings.read_bytes()
        for mode, _, value in MODES:
            with self.subTest(mode=mode, value=value):
                if mode == 'destruction':
                    steps = 'select destruction\naccept\nselect time\nright\n'
                else:
                    steps = f'select multi\naccept\nselect {mode}\naccept\n'
                    if mode == 'join':
                        steps += 'select address\nerase 48\ntype other.test:28761\n'
                    else:
                        steps += 'select laps\nright\n'
                    if mode == 'online':
                        steps += f'select address\nerase 48\ntype {value}\n'
                self.menu(steps + 'expect row CAR = SPARE\nselect start\naccept\nexpect command none\n'
                          f'expect key start\nback\nexpect key {mode}\nexpect command none\n')
                self.assertEqual(self.settings.read_bytes(), before)

        # A stale unselected set must not block the valid selection.
        (self.root/sets[0]['file']).write_bytes(mixed)
        selected.write_bytes(scene)
        self.menu('select multi\naccept\nselect host\naccept\nselect start\naccept\nexpect command launch\n'
                  'expect arg --track selected.scrm\nexpect arg --player-car 1\nexpect command none\n')

    def test_direct_standalone_options_check_the_field_before_dispatch(self):
        # If argument validation succeeds, route to an offline script instead
        # of ever opening a socket or starting a split child in this test.
        script = self.root/'offline.txt'
        script.write_text('expect key s1\n', encoding='utf-8')
        field = self.root/'renamed.scrm'
        before = self.settings.read_bytes()

        def table(*parts, version=5):
            return (struct.pack('<4s4I40x', b'SCRM', version, 3, 3, len(parts)) +
                    b''.join(struct.pack('<32s4I16x', name, 0, 3, kind, i)
                             for i, (name, kind) in enumerate(parts)))

        def check(data, *flags, allowed=False):
            field.write_bytes(data)
            result = subprocess.run([EXE, '--track', field, *flags, '--menu-test', script,
                                     '--content-index', self.index, '--settings', self.settings],
                                    cwd=self.root, capture_output=True, text=True, timeout=10)
            log = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0 if allowed else 1, log)
            self.assertIn('0 failed' if allowed else 'without Screamer 2 cars', log)
            self.assertEqual(self.settings.read_bytes(), before)

        local = (b'auto00', 1)
        foreign = (b's2_99_body', 1)
        for mode, flag, value in MODES:
            with self.subTest(mode=mode, value=value):
                flags = [flag, value] if value else [flag]
                check(table(foreign), *flags)
                check(table(local, foreign), *flags)
                check(table((b's2_scenery', 0), local, version=4), *flags, allowed=True)
        for event in destruction_events():
            with self.subTest(event=event):
                check(table(local, foreign), *event, '--player-car', '0')
                check(table(local), *event, '--player-car', '0', allowed=True)
        check(table(local, (b's2_99_lamps', 4)), '--host', '28765', '--autostart', '1')
        check(table(local, foreign)[:-1], '--split-screen')
        check(table(foreign), allowed=True)

    def test_host_and_join_refuse_foreign_cars_even_with_identical_paths(self):
        # A successful preflight exits through the offline script before network dispatch.
        script = self.root/'offline.txt'
        script.write_text('expect key s1\nexpect command none\n', encoding='utf-8')
        self.index.write_text(json.dumps(self.data), encoding='utf-8')
        field = self.root/self.data['tracks'][1]['sets'][0]['file']
        records, ghosts = self.root/'records.json', self.root/'ghosts'
        records.write_bytes(b'Unrelated records')
        ghosts.mkdir()
        (ghosts/'sample.bin').write_bytes(b'Unrelated ghost')

        def snapshot():
            return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

        def mark_foreign(scene, model):
            # Only change the fixed-width part name. All inputs to the path hash stay identical.
            name = struct.pack('<32s', f'auto{model:02d}'.encode())
            self.assertEqual(scene.count(name), 1)
            return scene.replace(name, struct.pack('<32s', f's2_9{model}_body'.encode()))

        for version, paths in ((4, 2), (5, 7)):
            local = synthetic_track(version, models=(0, 1), paths=paths)
            mixed = mark_foreign(local, 1)  # The selected driver still has an S1 car.
            foreign = mark_foreign(mixed, 0)
            for flags in self.direct:
                for roster, scene in (('local', local), ('mixed', mixed), ('foreign', foreign)):
                    with self.subTest(mode=flags[0], roster=roster, version=version, paths=paths):
                        field.write_bytes(scene)
                        before = snapshot()
                        result = subprocess.run([EXE, '--track', field, *flags, '--player-car', '0',
                                                 '--laps', '8', '--records', records, '--ghost-dir', ghosts,
                                                 '--menu-test', script, '--content-index', self.index,
                                                 '--settings', self.settings], cwd=self.root, capture_output=True,
                                                text=True, timeout=10)
                        log = result.stdout + result.stderr
                        allowed = roster == 'local'
                        self.assertEqual(result.returncode, 0 if allowed else 1, log)
                        if allowed:
                            self.assertIn('2 checks, 0 failed', log)
                        else:
                            self.assertIn('without Screamer 2 cars', log)
                            self.assertNotIn('Menu test ', log)
                        self.assertEqual(snapshot(), before)

    def test_explicit_s2_profile_refuses_standalone_options_before_opening_a_slot(self):
        profiles = self.root/'profiles'
        for mode, flag, value in MODES:
            with self.subTest(mode=mode, value=value):
                # The profile command's option allowlist rejects these before loading any content.
                args = [EXE, '--profile-show', '--profile-root', profiles, '--profile-slot', '1',
                        '--profile-game', 's2', '--profile-track', 'sample', '--profile-car', 'example',
                        '--content-index', self.index, flag]
                result = subprocess.run(args + ([value] if value else []), cwd=self.root,
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn('Unsupported or incomplete profile option', result.stderr)
                self.assertFalse(profiles.exists())

    def test_destruction_cannot_modify_an_explicit_s2_profile(self):
        self.check_profile_refusals(destruction_events())

    def test_host_and_join_cannot_modify_an_explicit_s2_profile(self):
        self.check_profile_refusals(self.direct)

    def check_profile_refusals(self, events):
        track = next(t for t in self.data['tracks'] if t['game'] == 's2')
        profiles = self.root/'profiles'
        profiles.mkdir()
        args = [EXE, '--profile-root', profiles, '--profile-slot', '3', '--profile-game', 's2',
                '--profile-track', track['id'], '--profile-car', track['sets'][0]['cars'][0],
                '--content-index', self.index]

        def run(*options):
            return subprocess.run([*args, *options], cwd=self.root, capture_output=True, text=True, timeout=10)

        initial = run('--profile-set', '--profile-vsync', 'off')
        self.assertEqual(initial.returncode, 0, initial.stdout + initial.stderr)
        before = {p: p.read_bytes() for p in profiles.iterdir()}
        self.assertTrue(before)
        for event in events:
            with self.subTest(event=event):
                result = run('--profile-set', '--profile-vsync', 'on', *event)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn('Unsupported or incomplete profile option', result.stderr)
                self.assertEqual({p: p.read_bytes() for p in profiles.iterdir()}, before)
        after = run('--profile-show')
        self.assertEqual(after.returncode, 0, after.stdout + after.stderr)
        self.assertEqual(json.loads(after.stdout.splitlines()[-1]), json.loads(initial.stdout.splitlines()[-1]))

    def test_incompatible_destruction_rules_stop_before_scene_load(self):
        # A placeholder file cannot run a scene. Require the option error, not a loader error.
        records = self.root/'records.json'
        records.write_bytes(b'Unrelated records')
        before = self.settings.read_bytes(), records.read_bytes()
        pack = self.root/'invalid.scrm'
        pack.write_bytes(b'synthetic track')
        args = [EXE, '--track', pack, '--sim-only', '1', '--settings', self.settings, '--records', records]
        for event in destruction_events():
            conflict = ('--playoffs',) if '--circuit-rule' in event else ('--circuit-rule', 'penalty')
            for extra, message in ((conflict, 'Combat circuits require'), (('--opponents', '0'), '--destruction needs')):
                with self.subTest(event=event, extra=extra):
                    result = subprocess.run([*args, *event, *extra], cwd=self.root, capture_output=True,
                                            text=True, timeout=10)
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn(message, result.stdout + result.stderr)
                    self.assertEqual((self.settings.read_bytes(), records.read_bytes()), before)

    def test_destruction_requires_the_assigned_models_before_a_match_or_duel(self):
        field = self.root/'field.scrm'
        records = self.root/'records.json'
        records.write_bytes(b'Unrelated records')
        before = self.settings.read_bytes(), records.read_bytes()

        def check(models, player, opponents, *event, missing=None):
            field.write_bytes(destruction_track(models))
            args = [EXE, '--track', field, '--player-car', str(player), '--opponents', str(opponents),
                    '--destruction', *event, '--sim-only', '0.05', '--music', 'off', '--music-cue', 'absent.cue',
                    '--settings', self.settings, '--records', records]
            result = subprocess.run(args, cwd=self.root, capture_output=True, text=True, timeout=15)
            log = result.stdout + result.stderr
            if missing is None:
                self.assertEqual(result.returncode, 0, log)
                self.assertIn(f'[destruction] {event[0]} seed', log)
                if player:
                    self.assertIn(f'car slot 0 drives car model {player} ', log)
            else:
                self.assertEqual(result.returncode, 1, log)
                self.assertIn(f'Destruction requires a car body for model {missing}', log)
                self.assertNotIn('[destruction]', log)
            self.assertEqual((self.settings.read_bytes(), records.read_bytes()), before)

        check((0, 2), 1, 1, 'stadium', missing=1)
        check((0, 2), 0, 1, 'cross', '--circuit-rule', 'qualify', missing=1)
        # A four-driver draw opens with drivers 0 and 3. Driver 2 needs a body before that first ticket.
        check((0, 1, 3), 0, 3, 'bowl', '--playoffs', missing=2)
        # Model reuse and an unassigned hole outside the reordered field remain valid.
        check((0,), 0, 1, 'stadium')
        check((0, 1, 3), 3, 1, 'cross', '--circuit-rule', 'penalty')

    def test_existing_offline_controls(self):
        for mixed in (True, False):
            if not mixed:
                self.data['games'] = [game for game in self.data['games'] if game['id'] == 's1']
                for key in ('tracks', 'cars'):
                    self.data[key] = [item for item in self.data[key] if item['game'] == 's1']
            for script in ('selector', 'multiplayer', 'destruction'):
                with self.subTest(script=script, mixed=mixed):
                    self.menu((REPO/f'tests/menu/{script}.txt').read_text(encoding='utf-8'), reload=False)
