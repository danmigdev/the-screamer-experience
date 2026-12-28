"""Headless tests of the game selector, the Screamer 1 boot, its attract loop, its menu pages, their sounds, the
effects of their OPTIONS, NORMAL GAME's ENTER YOUR NAME ring, TRACK SELECTION row, CAR SELECTION row, LOADING, its race
and the race's PLAY AGAIN? (S1-072 increments 1-5a) on the native runtime.

A synthetic front-end pack (tools/test_s1_frontend.make_extraction, generated with the CPU method) and a
synthetic content index stand in for the user's content: no original game data, word, logo or glyph is
used. The runtime runs the menu scripts tests/menu/selector.txt, s1_boot.txt and s1_attract.txt with --menu-test (the
selector, SCREAMER's intro session and S1 main page, ESC from S1 back to the selector, the main page's idle return to
the attract race and the attract rotation kept in the S1 profile), checks the rotation over several installed tracks,
that content without the pack keeps the remaster's S1 page and that content without camera posts keeps the intro's
stand-in view, and renders the intro's CPU previews (--s1-intro-preview). Set TSE_INSTALL_TEST_EXE to the candidate
tse.exe.
"""
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s1_frontend as fe  # noqa: E402
import test_s1_frontend as synthetic  # noqa: E402
from test_installation import synthetic_drive_data, synthetic_track  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
EXE = Path(os.environ['TSE_INSTALL_TEST_EXE']).resolve() if os.environ.get('TSE_INSTALL_TEST_EXE') else None

# Invented credits and menu items (the synthetic fonts hold the codes 32..51 only).
ATTR = '* synthetic credits\r\n\r\n\r\n01\r\n#\r\n0\r\n\r\n123\r\n#\r\n\r\n2 3\r\n#\r\n\r\n\r\n3\r\n#\r\n'
MENU = '* synthetic items\r\nITEM ONE\r\nITEM TWO\r\nITEM THREE\r\nITEM FOUR\r\nITEM FIVE\r\nITEM SIX\r\n'
# Invented cars (S1-072 increment 4b): fourteen groups of six lines (name, gearbox, speed, grip, acceleration, flag),
# automatics and manuals in turn, the last two flagged as the original's special car.
CARDAT = ''.join('CAR %d\r\n%d\r\n%d\r\n%d\r\n%d\r\n%d\r\n' % (k + 1, k % 2, 300 + k, k % 5, (k + 2) % 5, 1 if k >= 12 else 0)
                 for k in range(14))


def run(*args, timeout=300):
    return subprocess.run([str(EXE), *map(str, args)], cwd=REPO, capture_output=True, text=True, timeout=timeout,
                          creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))


# Invented camera posts (S1-072 increment 2): the menus only pass the file on.
CAMERAS = {'format': 'tse-s1-cameras', 'version': 1, 'track': 'MAP1', 'sources': [], 'replay': [],
           'attract': [{'id': 0, 'x': 1.0, 'y': 2.0, 'z': 3.0, 'close_in': 0}, {'id': 1, 'x': 9.0, 'y': 2.5, 'z': 80.0, 'close_in': 1}]}


def write_index(path, frontend, s1_bases=('MAP1',), cameras=True, props=None, *, s1_models=(0,)):
    """Build an index with invented track bytes for the recording checks and optional camera posts."""
    games, tracks, cars = [], [], []
    rows = [('s1', 'SCREAMER (1995)', 1995, base) for base in s1_bases]
    rows += [('s2', 'SCREAMER 2 (1996)', 1996, 'S2MAP1D'), ('rally', 'SCREAMER RALLY (1997)', 1997, 'RALLY1_TEST')]
    for gid, title, year, base in rows:
        tid, cid = gid + '_' + base.lower(), gid + '_c1'
        # Standalone starts read the S1 roster even in the offline menu harness.
        scene = synthetic_track(models=s1_models, paths=10) if gid == 's1' else b'synthetic track'
        (path.parent/(base + '.scrm')).write_bytes(scene)
        game = next((g for g in games if g['id'] == gid), None)
        if game is None:
            game = dict(id=gid, title=title, short=gid.upper(), year=year, tracks=[], cars=[cid], modes=[])
            games.append(game)
            cars.append(dict(id=cid, game=gid, title='CAR 1', part='auto00'))
        game['tracks'].append(tid)
        carset = dict(file=base + '.scrm', cars=[cid], hd=False)
        if gid == 's1' and cameras:
            (path.parent/(base + '_cameras.json')).write_text(json.dumps(dict(CAMERAS, track=base)), encoding='utf-8')
            carset['cameras'] = base + '_cameras.json'
        if gid == 's1':  # the car row requires the selected model's automatic record
            drive = synthetic_drive_data(track=base)
            (path.parent/(base + '_drive.json')).write_text(json.dumps(drive), encoding='utf-8')
            carset['driving_data'] = base + '_drive.json'
            if props and base in props:
                carset['props'] = base + '_props.bin'
                (path.parent/carset['props']).write_bytes(props[base])
        tracks.append(dict(id=tid, game=gid, title='TRACK ' + base, base=base, variant='original', sky='day',
                           sets=[carset], lines=10, grid=10, length_m=2000.0))
    index = {'format': 'openscreamer-content-index', 'version': 1, 'games': games, 'tracks': tracks, 'cars': cars,
             'routes': [], 'world_map': None}
    if frontend:
        index['s1_frontend'] = frontend
    path.write_text(json.dumps(index, indent=1) + '\n', encoding='utf-8')
    return path


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to a Windows native candidate')
class SharedAudioMenuTests(unittest.TestCase):
    def test_music_volume_steps_from_saved_percentages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = write_index(root/'index.json', None)
            settings, script = root/'settings.json', root/'steps.txt'
            for value, action, expected in ((1, 'left', 0), (9, 'right', 10), (47, 'left', 40),
                                            (47, 'right', 50), (99, 'accept', 100), (10, 'left', 0),
                                            (90, 'right', 100), (0, 'left', 100), (100, 'right', 0)):
                with self.subTest(value=value, action=action):
                    audio = dict(music='off', music_volume=value, enhanced_audio=True)
                    settings.write_text(json.dumps({'audio': audio}), encoding='utf-8')
                    script.write_text(f"""
                        reload-settings
                        click-key settings
                        click-key audio
                        expect row MUSIC VOLUME = {value}
                        select volume
                        {action}
                        expect row MUSIC VOLUME = {expected}
                        back
                        back
                        reload-settings
                        expect setting audio.music_volume {expected}
                        expect setting audio.music off
                        expect setting audio.enhanced_audio true
                    """, encoding='utf-8')
                    result = run('--menu-test', script, '--content-index', index, '--settings', settings, '--music', 'off')
                    self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-3000:])


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to a Windows native candidate')
class S1FrontFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='tse-s1-flow-test-')
        cls.root = Path(cls.temp.name)
        extract = synthetic.make_extraction(cls.root/'extract')
        (extract/'LOCAL/ATTR.TXT').write_bytes(ATTR.encode('ascii'))
        (extract/'LOCAL/MENU.TXT').write_bytes(MENU.encode('ascii'))
        (extract/'LOCAL/CARDAT.TXT').write_bytes(CARDAT.encode('ascii'))
        with (extract/'GEN/MENU.DTR').open('ab') as menu:
            menu.write(b'CHEATS\r\n')
            for n in range(9):
                menu.write(b'sZXQY' + bytes([65 + n]) + b'\r\n')
            menu.write(b'END_LIST\r\n')
        content = cls.root/'content'
        content.mkdir()
        cls.manifest = fe.generate(extract, content/'frontend', cpu=True)
        cls.index = write_index(content/'_tse_index.json', 'frontend/' + fe.MANIFEST)
        cls.bare = write_index(content/'_tse_index_no_frontend.json', None)
        rotation = cls.root/'rotation'
        rotation.mkdir()
        cls.rotation = write_index(rotation/'_tse_index.json', str(content/'frontend'/fe.MANIFEST), ('MAP1', 'MAP2', 'MAP3'))
        forward = tuple(f'MAP{i}' for i in range(1, 7))
        pack = 'frontend/' + fe.MANIFEST
        cls.full = write_index(content/'full.json', pack, forward)
        cls.five = write_index(content/'five.json', pack, forward[:-1])
        cls.mixed = write_index(content/'mixed.json', pack, (*forward[:2], 'MAP3I', *forward[3:]))
        older = cls.root/'older'
        older.mkdir()
        cls.older = write_index(older/'_tse_index.json', str(content/'frontend'/fe.MANIFEST), cameras=False)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def menu_test(self, script, index, *options):
        r = run('--menu-test', script, '--content-index', index, '--settings', self.root/'settings.json', *options)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        self.assertRegex(r.stdout + r.stderr, r'Menu test .* \d+ checks, 0 failed')
        return r

    def test_controls(self):
        self.menu_test(REPO/'tests/menu/controls.txt', self.index)

    def test_shared_settings_survive_pause_restart_and_a_new_process(self):
        self.menu_test(REPO/'tests/menu/shared_settings_transitions.txt', self.bare)
        saved = self.root/'settings.json'
        before = saved.read_bytes()
        check = self.root/'read-settings.txt'
        check.write_text("""
            reload-settings
            expect setting graphics.preset ultra
            expect setting graphics.fullscreen true
            expect setting graphics.vsync false
            expect setting audio.enhanced_audio true
            expect setting audio.music_volume 60
            click-key settings
            click-key controls
            expect row GEAR UP = E  |  LB
            expect row GEAR DOWN = Q  |  RB
            expect row PAD DEADZONE = 0.30
            expect command none
        """, encoding='utf-8')
        self.menu_test(check, self.index)
        self.assertEqual(saved.read_bytes(), before)

    def test_installed_preview_reaches_the_original_pages(self):
        target = self.root/'installed-preview'
        result = run('--menu-preview', target, '--content-index', self.full, '--width', 960, '--height', 720,
                     '--force-raster', '--no-streamline', '--music', 'off')
        log = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, log[-2500:])
        for name, title in [('03_s1_game', 'S1 MAIN PAGE'), ('04_s1_quick_race', 'S1 NAME RING'),
                            ('05_s1_track_picker', 'S1 TRACK ROW'), ('06_s1_car_picker', 'S1 CAR ROW'),
                            ('18_pause', 'PAUSED')]:
            self.assertIn(f'{name}: {title}', log)
            self.assertTrue((target/f'{name}_960x720.png').is_file())

    def test_options_roundtrip(self):
        self.menu_test(REPO/'tests/menu/options_roundtrip.txt', self.full)

    def test_one_percent_music_survives_menu_and_race_launches(self):
        # A saved percentage of 1 would mean full volume as a bare command-line value.
        settings = self.root/'quiet.json'
        settings.write_text(json.dumps({'audio': {'music_volume': 1}}), encoding='utf-8')
        script = self.root/'quiet.txt'
        script.write_text("""
            reload-settings
            expect setting audio.music_volume 1
            expect backdrop --music-volume 0.01
            accept
            expect kind s1intro
            expect arg --music-volume 0.01
            race
            expect backdrop --music-volume 0.01
            menu
            accept
            tick 0.55
            accept
            accept
            accept
            expect kind quick
            expect arg --music-volume 0.01
        """, encoding='utf-8')
        result = run('--menu-test', script, '--content-index', self.full, '--settings', settings)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-3000:])

    def test_cockpit_setup(self):
        self.menu_test(REPO/'tests/menu/cockpit_setup.txt', self.index)

    def test_destruction_menu(self):
        for index in (self.index, self.bare):
            run = self.menu_test(REPO/'tests/menu/destruction.txt', index)
            # The script requests two consecutive random matches, each with a concrete sky.
            launches = [line for line in (run.stdout + run.stderr).splitlines()
                        if 'Menu test: launch destruction:' in line]
            self.assertEqual(len(launches), 2)
            picks = []
            for line in launches:
                args = re.findall(r'--(?:time-of-day|sky-run) \S+', line)
                self.assertEqual(len(args), 1, line)
                self.assertIn(args[0], ('--sky-run sunrise', '--sky-run sunset', '--time-of-day 9',
                                        '--time-of-day 12', '--time-of-day 16', '--time-of-day 23'))
                picks.append(args[0])
            self.assertNotEqual(*picks)

    def test_selector(self):
        self.menu_test(REPO/'tests/menu/selector.txt', self.index)

    def test_s1_damage(self):
        self.menu_test(REPO/'tests/menu/s1_damage.txt', self.index)

    def test_s1_assists(self):
        self.menu_test(REPO/'tests/menu/s1_assists.txt', self.index)

    def test_developer_unlocks_last_one_launch(self):
        folder = self.root/'unlocks'
        folder.mkdir()
        index = write_index(folder/'_tse_index.json', str(self.root/'content/frontend'/fe.MANIFEST),
                            ('MAP1', 'MAP5', 'MAP1I'))
        script = folder/'unlocks.txt'
        script.write_text(
            'expect profile tracks 3\nexpect profile layouts 12\n'
            'expect profile special-car on\nexpect profile extra-difficulty on\n'
            'accept\nexpect command launch\nrace\nmenu\naccept\ntick 0.55\naccept\n'
            'expect s1-row 3\nexpect key track1\nexpect no-key track2\n'
            'right\ntick 1.1\nexpect key track5\nright\ntick 1.1\nexpect key track7\n'
            's1-award-league 1\nrelaunch\nexpect profile tracks 4\nexpect profile layouts 4\n'
            'expect profile special-car off\nexpect profile extra-difficulty off\n', encoding='ascii')
        self.menu_test(script, index, '--s1-unlock-all')

    def test_development_index_with_generated_content(self):
        from test_content_index import TOOL, write_generated
        content = self.root/'generated'
        content.mkdir()
        write_generated(content)
        shutil.copytree(self.root/'content/frontend', content/'frontend')
        index = self.root/'dev.json'
        subprocess.run([sys.executable, TOOL, '--work', content, '--out', index], check=True, timeout=30)
        for script in ('s1_partial', 's1_attract', 's1_car_loading'):
            self.menu_test(REPO/'tests/menu'/(script + '.txt'), index)

    def test_s1_championship_needs_each_forward_course(self):
        for index in (self.five, self.mixed):
            with self.subTest(index=index.name):
                self.menu_test(REPO/'tests/menu/s1_partial.txt', index)

    def test_s1_boot_intro_page_and_back_to_the_selector(self):
        self.menu_test(REPO/'tests/menu/s1_boot.txt', self.full)

    def test_s1_attract_loop_idle_return_and_profile(self):
        self.menu_test(REPO/'tests/menu/s1_attract.txt', self.index)

    def test_s1_menu_pages_options_and_profile(self):
        # The original letter-cube menu's pages (S1-072 increment 3a): every line, no wrap, ESC paths, the options'
        # cycling and their persistence in the S1 profile (tests/menu/s1_menu.txt).
        self.menu_test(REPO/'tests/menu/s1_menu.txt', self.full)

    def test_s1_day_cycle(self):
        for steps, start, moves, period in ((0, '--sky-run track', 0, 72),
                                              (1, '--sky-run sunrise', 1, 36),
                                              (5, '--sky-run sunset', 2, 12),
                                              (6, '--time-of-day 23', 0, 72),
                                              (0, '--sky-run track', 3, 0)):
            with self.subTest(steps=steps, period=period):
                script = self.root / 'cycle.txt'
                args = f'expect arg --day-cycle {period}\nexpect arg {start}\nexpect no-arg --weather\n'
                script.write_text(
                    'select settings\naccept\nselect time\naccept\n' + 'right\n' * steps +
                    'select cycle\nexpect row DAY CYCLE = 72 MIN\n' + 'left\n' * moves +
                    'back\nroundtrip\n' + f'expect setting weather_time.s1_day_minutes {period}\n'
                    'drain\nback\nselect s1\naccept\nexpect command launch\nexpect no-arg --day-cycle\n'
                    'race\nmenu\ndrain\naccept\ntick 0.55\naccept\naccept\naccept\nexpect command launch\n' + args +
                    'race\nplay-again\ntick 0.35\naccept\ntick 0.51\nexpect command launch\nexpect arg --s1-race-again\n' + args,
                    encoding='utf-8')
                self.menu_test(script, self.index)

    def test_s1_day_cycle_saved_profiles(self):
        for old, extra, expected in ((False, {}, 72), (True, {}, 72), (True, {'s1_day_minutes': 0}, 0),
                                     (False, {'s1_day_minutes': 12}, 12), (False, {'s1_day_minutes': 3.5}, 72)):
            with self.subTest(old=old, extra=extra):
                settings = {'format': 'openscreamer-settings', 'version': 1,
                            'weather_time': {'day_cycle': old, **extra}}
                (self.root/'settings.json').write_text(json.dumps(settings), encoding='utf-8')
                script = self.root/'cycle-settings.txt'
                script.write_text(
                    'reload-settings\nroundtrip\n'
                    f'expect setting weather_time.day_cycle {str(old).lower()}\n'
                    f'expect setting weather_time.s1_day_minutes {expected}\n'
                    'select s1\naccept\nexpect command launch\nexpect no-arg --day-cycle\n'
                    'race\nmenu\ndrain\naccept\ntick 0.55\naccept\naccept\naccept\nexpect command launch\n'
                    f'expect arg --sky-run track\nexpect arg --day-cycle {expected}\n', encoding='utf-8')
                self.menu_test(script, self.index)

    def test_track_changes_at_car_selection(self):
        tracks = tuple(f'MAP{i}{suffix}' for suffix in ('', 'I') for i in range(1, 7))
        index = write_index(self.root/'content/live.json', 'frontend/' + fe.MANIFEST, tracks)
        script = self.root/'live.txt'
        right = 'right\ntick 1.1\n'
        script.write_text(
            'accept\nexpect command launch\nrace\nmenu\naccept\ntick 0.55\naccept\n' +
            right * 2 + 'expect s1-track 3\naccept\ntype zxqyb\nback\nexpect s1-row 6\n'
            'expect s1-track 3\nexpect s1-notice on\n' + right +
            'expect s1-track 4\nback\naccept\nexpect s1-track 4\nexpect s1-notice off\n'
            'type zxqyg\nexpect s1-row 12\n' + right * 4 +
            'expect s1-track 8\naccept\ntype zxqyb\nback\nexpect profile layouts 6\n'
            'expect s1-notice off\nexpect s1-track 8\n' + right +
            'expect s1-track 8\nleft\ntick 1.1\nexpect s1-track 7\nback\naccept\n'
            'expect s1-track 7\naccept\naccept\nexpect command launch\nexpect arg --s1-race-start 7\n',
            encoding='ascii')
        self.menu_test(script, index)

    def test_menu_shortcuts(self):
        self.menu_test(REPO/'tests/menu/s1_shortcuts.txt', self.full)

    def test_overdrive(self):
        self.menu_test(REPO/'tests/menu/s1_overdrive.txt', self.full)

    def career_path(self, results, steps):
        script = self.root / (self._testMethodName + '.txt')
        start = ['accept', 'expect command launch', 'race', 'menu', 'down', 'accept',
                 'accept', 'tick 0.55', 'accept', 'expect screen S1 LEAGUE WELCOME']
        script.write_text('\n'.join(start + steps) + '\n', encoding='ascii')
        self.menu_test(script, self.full, '--s1-championship-results', results)

    def test_career_win_and_resume(self):
        # Tie the target exactly. The opening time-out gets a retry on the same grid.
        steps = ['accept', 'accept', 'expect command launch', 'race', 'expect screen S1 PLAY AGAIN',
                 'tick 0.35', 'accept', 'tick 0.55', 'expect command launch', 'expect kind s1championship']
        for n, total in enumerate((5, 10, 15, 24, 33, 42), 1):
            if n > 1:
                steps += ['expect screen S1 NEXT RACE', 'accept', 'accept', 'expect command launch',
                          f'expect arg --s1-race-start {n}']
            steps += ['race', f'expect standings 1 {n} {total}', 'accept']
        steps += ['expect screen S1 LEAGUE WON', 'back', 'expect screen S1 LEAGUE WON',
                  'accept', 'expect screen S1 LEAGUE WELCOME', 'accept', 'accept', 'expect command launch',
                  'expect arg --s1-race-start 1', 'expect arg --difficulty B', 'relaunch',
                  'expect profile career-league 2', 'expect profile career-track 1', 'expect profile career-points 0',
                  'expect profile tracks 4', 'accept', 'expect command launch', 'race', 'menu', 'down',
                  'accept', 'down', 'accept', 'tick 0.55', 'accept', 'expect screen S1 LEAGUE WON',
                  'accept', 'expect screen S1 LEAGUE WELCOME', 'accept', 'accept', 'expect command launch',
                  'expect arg --difficulty B', 'expect arg --s1-race-start 1', 'race',
                  'expect screen S1 PLAY AGAIN', 'tick 0.35', 'down', 'accept', 'tick 0.55',
                  'expect command menu', 'menu', 'expect screen S1 LEAGUE WELCOME', 'accept', 'accept',
                  'expect command launch', 'race', 'expect standings 2 1 9', 'accept', 'expect screen S1 NEXT RACE']
        self.career_path('timeout,3,3,3,1,1,1,escape,1', steps)

    def test_career_qualification_still_requires_the_sixth_race(self):
        steps = []
        for n, total in enumerate((9, 18, 27, 36, 43), 1):
            steps += ['accept', 'accept', 'expect command launch', 'race', f'expect standings 1 {n} {total}',
                      'accept', 'expect screen S1 NEXT RACE']
        steps += ['accept', 'accept', 'expect command launch', 'expect arg --s1-race-start 6',
                  'race', 'expect screen S1 PLAY AGAIN', 'tick 0.35', 'down', 'accept', 'tick 0.55',
                  'expect command menu', 'menu', 'expect standings 1 6 43', 'accept',
                  'expect screen S1 LEAGUE LOST', 'accept', 'expect key championship', 'relaunch',
                  'expect profile tracks 3', 'expect profile career-track 6', 'expect profile career-points 43']
        steps += ['accept', 'expect command launch', 'race', 'menu', 'down', 'accept', 'down', 'accept',
                  'tick 0.55', 'accept', 'expect standings 1 5 43', 'accept', 'accept', 'accept',
                  'expect command launch', 'expect arg --s1-race-start 6', 'race', 'tick 0.35', 'down',
                  'accept', 'tick 0.55', 'expect command menu', 'menu', 'expect screen S1 NEXT RACE',
                  'accept', 'expect screen S1 CAR ROW', 'back', 'expect screen S1 NEXT RACE',
                  'back', 'expect key championship', 'expect profile career-points 43']
        self.career_path('1,1,1,1,2,timeout,escape', steps)

    def test_promotion_before_car_confirmation_does_not_replace_the_save(self):
        steps = []
        for n in range(1, 7):
            steps += ['accept', 'accept', 'expect command launch', 'race', f'expect standings 1 {n} {9 * n}', 'accept']
        steps += ['expect screen S1 LEAGUE WON', 'accept', 'expect screen S1 LEAGUE WELCOME',
                  'relaunch', 'expect profile career-league 1', 'expect profile career-track 6',
                  'expect profile career-points 45', 'expect profile tracks 3', 'accept', 'expect command launch',
                  'race', 'menu', 'down', 'accept', 'down', 'accept', 'tick 0.55', 'accept',
                  'expect standings 1 5 45', 'accept', 'expect screen S1 NEXT RACE']
        self.career_path('1,1,1,1,1,1', steps)

    def test_return_to_selector_saves_live_promotion(self):
        steps = []
        for n in range(1, 7):
            steps += ['accept', 'accept', 'expect command launch', 'race', f'expect standings 1 {n} {9 * n}', 'accept']
        steps += ['expect screen S1 LEAGUE WON', 'accept', 'expect screen S1 LEAGUE WELCOME', 'back',
                  'expect key championship', 'up', 'accept', 'tick 0.55', 'accept', 'expect s1-row 4',
                  'expect profile tracks 3', 'expect profile layouts 4', 'expect s1-notice on', 'back', 'back', 'back',
                  'expect command menu', 'menu', 'relaunch', 'expect profile tracks 4',
                  'expect profile career-league 2', 'expect profile career-track 1',
                  'accept', 'expect command launch', 'race', 'menu', 'accept', 'tick 0.55', 'accept',
                  'expect s1-row 4', 'expect s1-notice off']
        self.career_path('1,1,1,1,1,1', steps)

    def test_ordinary_race_saves_live_progress(self):
        steps = ['accept', 'accept', 'expect command launch', 'race', 'expect standings 1 1 9',
                 'accept', 'expect screen S1 NEXT RACE', 'back', 'expect key championship', 'up',
                 'accept', 'tick 0.55', 'accept', 'accept', 'accept', 'expect command launch',
                 'relaunch', 'expect profile career-points 9', 'expect profile career-track 2']
        self.career_path('1', steps)

    @staticmethod
    def won_leagues(clocks, exact_third=False):
        steps = []
        for league, clock in enumerate(clocks, 1):
            steps += ['expect screen S1 LEAGUE WELCOME']
            for track in range(1, 7):
                points = track * 9 - (4 if exact_third and league == 3 and track >= 3 else 0)
                steps += ['accept', 'expect screen S1 CAR ROW', 'accept', 'expect command launch',
                          'expect kind s1championship', f'expect arg --s1-race-start {track}',
                          f'expect arg --difficulty {clock}', 'expect arg --laps 3', 'race',
                          'expect arg --opponents 9', 'expect arg --player-slot 9',
                          f'expect standings {league} {track} {points}', 'accept']
                if track < 6:
                    steps += ['expect screen S1 NEXT RACE']
            steps += ['expect screen S1 LEAGUE WON', 'accept']
        return steps

    def last_duel(self):
        steps = self.won_leagues('ABC')
        steps += ['expect screen S1 LEAGUE WELCOME']
        for n in range(1, 7):
            steps += ['accept', 'expect screen S1 CAR ROW', 'accept', 'expect command launch',
                      'expect arg --opponents 1', 'expect arg --player-slot 1', 'expect arg --laps 3',
                      'expect arg --difficulty E', f'expect arg --s1-race-start {n}', 'race']
            if n < 6:
                steps += [f'expect standings 4 {n} {n * 9}', 'accept', 'expect screen S1 NEXT RACE']
        return steps

    def test_last_duel_loss_still_shows_its_points(self):
        steps = self.last_duel()
        steps += ['expect standings 4 6 52', 'accept', 'expect screen S1 LEAGUE LOST', 'accept',
                  'expect key championship', 'relaunch', 'expect profile career-league 4',
                  'expect profile career-track 6', 'expect profile career-points 45',
                  'expect profile layouts 6', 'expect profile special-car off',
                  'expect profile extra-difficulty off']
        self.career_path('1,' * 23 + '2', steps)

    def test_perfect_table_before_acknowledgement_preserves_prior_save(self):
        steps = self.last_duel()
        steps += ['expect standings 4 6 54', 'relaunch', 'expect profile career-league 4',
                  'expect profile career-track 6', 'expect profile career-points 45',
                  'expect profile layouts 6', 'expect profile special-car off',
                  'expect profile extra-difficulty off', 'accept', 'expect command launch', 'race', 'menu',
                  'down', 'accept', 'down', 'accept', 'tick 0.55', 'accept', 'expect standings 4 5 45',
                  'accept', 'expect screen S1 NEXT RACE', 'accept', 'accept', 'expect command launch',
                  'expect arg --s1-race-start 6']
        self.career_path('1,' * 23 + '1', steps)

    def victory(self):
        return self.last_duel() + [
            'expect standings 4 6 54', 'accept', 'expect screen S1 CHAMPION', 'accept',
            'expect key championship', 'expect profile layouts 12', 'expect profile special-car on',
            'expect profile extra-difficulty on']

    def test_closing_at_main_after_victory_keeps_last_start(self):
        steps = self.victory()
        steps += ['relaunch', 'expect profile career-league 4', 'expect profile career-track 6',
                  'expect profile career-points 45', 'expect profile layouts 6',
                  'expect profile special-car off', 'expect profile extra-difficulty off']
        self.career_path('1,' * 23 + '1', steps)

    def test_exit_after_victory_saves_final_picture_and_awards(self):
        steps = self.victory()
        steps += ['back', 'expect command menu', 'menu', 'relaunch', 'expect profile career-league 4',
                  'expect profile career-points 54', 'expect profile layouts 12',
                  'expect profile special-car on', 'expect profile extra-difficulty on', 'accept',
                  'expect command launch', 'race', 'menu', 'down', 'accept', 'down', 'accept',
                  'tick 0.55', 'accept', 'expect screen S1 CHAMPION', 'accept', 'expect key championship',
                  'accept', 'up', 'accept', 'tick 0.55', 'accept', 'expect screen S1 LEAGUE WELCOME', 'back',
                  'expect key championship', 'expect profile layouts 12', 'expect profile special-car on',
                  'expect profile extra-difficulty on']
        self.career_path('1,' * 23 + '1', steps)

    def test_final_notice_consumed_before_normal_exit(self):
        steps = self.victory()
        steps += ['up', 'accept', 'tick 0.55', 'accept', 'expect s1-notice on', 'back', 'back',
                  'back', 'expect command menu', 'menu', 'relaunch', 'expect profile layouts 12',
                  'accept', 'expect command launch', 'race', 'menu', 'accept', 'tick 0.55', 'accept',
                  'expect s1-notice off']
        self.career_path('1,' * 23 + '1', steps)

    def test_duel_loss_resumes_with_the_wins_before_it(self):
        steps = self.won_leagues('ABC')
        for n, total in enumerate((9, 18, 25), 1):
            steps += ['accept', 'accept', 'expect command launch', 'expect arg --opponents 1',
                      'expect arg --difficulty E', f'expect arg --s1-race-start {n}',
                      'race', f'expect standings 4 {n} {total}', 'accept']
        steps += ['expect screen S1 LEAGUE LOST', 'accept', 'expect key championship', 'relaunch',
                  'expect profile career-league 4', 'expect profile career-points 18',
                  'expect profile career-track 3', 'accept', 'expect command launch', 'race', 'menu',
                  'down', 'accept', 'down', 'accept', 'tick 0.55', 'accept', 'expect standings 4 2 18',
                  'accept', 'expect screen S1 NEXT RACE', 'accept', 'accept', 'expect command launch',
                  'expect arg --opponents 1', 'expect arg --s1-race-start 3']
        self.career_path('1,' * 20 + '2', steps)

    def test_duel_second_earns_seven_and_loses_the_league(self):
        steps = self.won_leagues('ABC')
        steps += ['expect screen S1 LEAGUE WELCOME', 'accept', 'accept', 'expect command launch',
                  'expect arg --opponents 1', 'expect arg --player-slot 1', 'race', 'expect standings 4 1 7',
                  'accept', 'expect screen S1 LEAGUE LOST', 'accept', 'expect key championship',
                  'relaunch', 'expect profile career-league 4', 'expect profile career-track 1',
                  'expect profile career-points 0']
        self.career_path('1,' * 18 + '2', steps)

    def test_exact_promotion_to_duel_and_expiry(self):
        steps = self.won_leagues('ABC', exact_third=True)
        steps += ['expect screen S1 LEAGUE WELCOME', 'accept', 'accept', 'expect command launch',
                  'expect arg --opponents 1', 'expect arg --player-slot 1', 'expect arg --difficulty E',
                  'expect arg --s1-race-start 1', 'expect arg --laps 3', 'race', 'expect screen S1 PLAY AGAIN',
                  'tick 0.35', 'down', 'accept', 'tick 0.55', 'expect command menu', 'menu',
                  'expect standings 4 1 0', 'accept', 'expect screen S1 LEAGUE LOST', 'accept',
                  'expect key championship', 'relaunch', 'expect profile career-league 4',
                  'expect profile career-track 1', 'expect profile tracks 6', 'accept', 'expect command launch',
                  'race', 'menu', 'down', 'accept', 'down', 'accept', 'tick 0.55', 'accept',
                  'expect screen S1 LEAGUE WON', 'accept', 'expect screen S1 LEAGUE WELCOME']
        self.career_path('1,' * 14 + '3,1,1,1,timeout', steps)

    def test_third_league_can_still_reach_exact_target_after_a_third_place(self):
        steps = self.won_leagues('AB')
        steps += ['expect screen S1 LEAGUE WELCOME']
        for n, total in enumerate((9, 18, 23, 30), 1):
            steps += ['accept', 'accept', 'expect command launch', 'expect arg --difficulty C',
                      f'expect arg --s1-race-start {n}', 'race', f'expect standings 3 {n} {total}', 'accept']
            steps += ['expect screen S1 NEXT RACE' if n < 4 else 'expect screen S1 LEAGUE LOST']
        steps += ['accept', 'expect key championship', 'relaunch', 'expect profile career-league 3',
                  'expect profile career-track 4', 'expect profile career-points 23', 'expect profile tracks 5']
        self.career_path('1,' * 14 + '3,2', steps)

    def test_second_league_eliminates_a_podium_out_of_reach(self):
        steps = []
        for n in range(1, 7):
            steps += ['accept', 'accept', 'expect command launch', 'race', f'expect standings 1 {n} {9 * n}', 'accept']
        steps += ['expect screen S1 LEAGUE WON', 'accept', 'expect screen S1 LEAGUE WELCOME']
        for n, total in enumerate((5, 10, 19, 24), 1):
            steps += ['accept', 'accept', 'expect command launch', 'expect arg --difficulty B',
                      f'expect arg --s1-race-start {n}', 'race', f'expect standings 2 {n} {total}', 'accept']
            steps += ['expect screen S1 NEXT RACE' if n < 4 else 'expect screen S1 LEAGUE LOST']
        steps += ['accept', 'expect key championship', 'relaunch', 'expect profile career-league 2',
                  'expect profile career-track 4', 'expect profile career-points 19', 'expect profile tracks 4']
        self.career_path('1,1,1,1,1,1,3,3,1,3', steps)

    def test_career_target_out_of_reach(self):
        steps = []
        for n in range(1, 5):
            steps += ['accept', 'accept', 'expect command launch', 'race',
                      f'expect standings 1 {n} {n * 5}', 'accept']
            steps += ['expect screen S1 NEXT RACE' if n < 4 else 'expect screen S1 LEAGUE LOST']
        steps += ['accept', 'expect key championship', 'expect profile career-track 4',
                  'expect profile career-points 15']
        self.career_path('3,3,3,3', steps)

    def test_career(self):
        self.menu_test(REPO/'tests/menu/s1_career.txt', self.full,
                       '--s1-championship-results', 'escape,3,timeout,2,4')

    def test_s1_menu_sounds_and_option_effects(self):
        # S1-072 increment 3b: the original menu's sounds of every action of the pages, and LAP NUMBER, DIFF., DETAIL and
        # MUSIC on the S1 sessions started from the pages (tests/menu/s1_options.txt).
        self.menu_test(REPO/'tests/menu/s1_options.txt', self.full)

    def test_s1_name_ring_and_track_row(self):
        # S1-072 increment 4a: NORMAL GAME's ENTER YOUR NAME ring and TRACK SELECTION row: the input rules, the sounds,
        # the row of the unlocked tracks that are installed (owner decision 9), the car row and the race after it (increment
        # 4b), the name and the unlock level in the S1 profile (tests/menu/s1_name_track.txt; only MAP1 is installed here).
        self.menu_test(REPO/'tests/menu/s1_name_track.txt', self.index)

    def test_s1_car_row_loading_and_race(self):
        # S1-072 increment 4b: CAR SELECTION's row (of the invented CARDAT's first twelve cars the drivable ones only, owner
        # decision 9: not a manual, not a model missing from the content), its input rules, LOADING, the NORMAL GAME race's
        # arguments, the return to the S1 pages, the last car and track in the S1 profile (tests/menu/s1_car_loading.txt;
        # MAP1 with the first model and its driving data is installed here).
        self.menu_test(REPO/'tests/menu/s1_car_loading.txt', self.index)

    def test_s1_race_end_and_play_again(self):
        # S1-072 increment 5a: the NORMAL GAME race's start lights (its clock 6 s before GO), ESC as the original's PLAY
        # AGAIN? (the race stops, the question 0.33 s later, YES chosen, UP / DOWN without wrap, silent), the 0.5 s way out,
        # YES launching the same race without LOADING, NO and ESC leading to the S1 main page, the end screen's PLAY
        # AGAIN? (tests/menu/s1_race_end.txt). The remaster's pause menu is reached through SCREAMER WORLD, frozen (#63).
        self.menu_test(REPO/'tests/menu/s1_race_end.txt', self.index)

    def test_s1_kept_replays(self):
        self.menu_test(REPO/'tests/menu/s1_replay.txt', self.index)

    def test_s1_special_modes_and_time_attack(self):
        # A legacy installation still has the original solo time trial. Exercise its NEW / RESUME
        # page, its sounds, kept line and ESC paths, the run's arguments (one lap, alone, the grid place, the ghost, the BEST
        # LAP clock), PLAY AGAIN?'s YES and NO, the kept ghost's checks with invented ghost files
        # (tests/menu/s1_special.txt; MAP1 with the first model and its driving data is installed here).
        self.menu_test(REPO/'tests/menu/s1_special.txt', self.index)

    def test_s1_special_layouts(self):
        # Only the version and timing header is needed to exercise the menu. The race loader checks the geometry.
        def timed(base):
            return struct.pack('<4sI8s12I5f', b'SPRP', 2, base.encode('ascii'), 64, 64, 32, 32, 1, 3, 3, 1, 1, 1, 2, 1,
                               26.25, 19.75, 12.5, 11.25, 7.5)

        def check(folder, script, props):
            path = self.root/folder
            path.mkdir()
            index = write_index(path/'_tse_index.json', str(self.root/'content'/'frontend'/fe.MANIFEST),
                                tuple(props), props=props)
            self.menu_test(REPO/'tests/menu'/script, index)

        legacy = struct.pack('<4sI', b'SPRP', 1) + timed('MAP1')[8:64]
        check('timed', 's1_cones.txt', {'MAP1': timed('MAP1')})
        check('mixed', 's1_cones_filtered.txt', {
            'MAP1': legacy, 'MAP2': timed('MAP2'), 'MAP3': timed('MAP3')[:-4] + struct.pack('<f', 0),
            'MAP4': timed('MAP4')})
        check('old', 's1_special.txt', {'MAP1': legacy})
        check('short', 's1_special.txt', {'MAP1': timed('MAP1')[:-1]})

    def test_menu_sounds_over_the_menu_song(self):
        # The music player's offline mix of the pack's nine (invented) samples over a synthetic full-scale song (no CD
        # image: a missing cue sheet): every action heard, the silent one silent, nothing clips, the song goes on.
        out = self.root/'sounds.wav'
        r = run('--s1-sound-test', out, '--s1-front', self.root/'content/frontend'/fe.MANIFEST, '--music-cue',
                self.root/'missing.cue')
        text = r.stdout + r.stderr
        self.assertEqual(r.returncode, 0, text[-4000:])
        self.assertIn('a synthetic full-scale stand-in song', text)
        self.assertRegex(text, r'S1 sound test .* \d+ checks, 0 failed')
        for name in ('page', 'line', 'value', 'leave', 'record-row', 'name-position', 'name-letter', 'pick', 'cheat'):
            self.assertRegex(text, r'S1 sound test: %s +MENU\d' % name)
        data = out.read_bytes()
        self.assertEqual(data[:4], b'RIFF')
        self.assertGreater(len(data), 48000 * 4 * 5)

    def test_attract_rotation_over_the_installed_tracks(self):
        # A fresh profile: MAP1, then each idle return the next installed track, wrapping over the six numbers.
        lines = ['expect profile attract 1', 'accept', 'expect command launch', 'expect arg --track MAP1',
                 'expect arg --s1-cameras MAP1_cameras.json', 'expect profile attract 2']
        for base, after in (('MAP2', 3), ('MAP3', 4), ('MAP1', 2), ('MAP2', 3)):
            lines += ['race', 'menu', 'expect screen S1 MAIN PAGE', 'tick 32', 'expect command launch', 'expect kind s1intro',
                      'expect arg --track ' + base, 'expect arg --s1-cameras ' + base + '_cameras.json',
                      'expect profile attract %d' % after]
        lines += ['relaunch', 'expect profile attract 3', 'accept', 'expect arg --track MAP3', 'expect profile attract 4']
        script = self.root/'rotation.txt'
        script.write_text(''.join(line + '\n' for line in lines), encoding='ascii')
        self.menu_test(script, self.rotation)

    def test_content_without_camera_posts_keeps_the_stand_in_view(self):
        script = self.root/'older.txt'
        script.write_text('expect key s1\naccept\nexpect command launch\nexpect kind s1intro\nexpect arg --camera chase\n'
                          'expect arg --follow 9\nexpect no-arg --s1-cameras\n', encoding='ascii')
        self.menu_test(script, self.older)

    def test_without_the_front_end_pack_screamer_keeps_the_remaster_page(self):
        script = self.root/'bare.txt'
        script.write_text('expect key s1\naccept\nexpect screen SCREAMER (1995)\nexpect command none\n'
                          'expect key quick\nback\nexpect screen THE SCREAMER EXPERIENCE\n', encoding='ascii')
        self.menu_test(script, self.bare)

    def test_intro_and_page_previews(self):
        out = self.root/'preview'
        r = run('--s1-intro-preview', out, '--s1-front', self.root/'content/frontend'/fe.MANIFEST, '--height', 180)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        pngs = sorted(p.name for p in out.glob('*.png'))
        # per aspect: 14 intro moments, the flat page, the menu's 2D layer x 3, the name ring's and the track row's 2D
        # layer (increment 4a), the car row's and LOADING's (increment 4b)
        self.assertEqual(len(pngs), 4 * 22, pngs)
        self.assertIn('page_21x9.png', pngs)
        self.assertIn('menu2d_21x9_t1.063.png', pngs)
        self.assertIn('menu2d_4x3_t0.250.png', pngs)
        self.assertIn('select2d_name_21x9.png', pngs)
        self.assertIn('select2d_track_4x3.png', pngs)
        self.assertIn('select2d_car_16x9.png', pngs)
        self.assertIn('select2d_loading_21x9.png', pngs)
        layout = (out/'layout.txt').read_text(encoding='utf-8')
        self.assertIn('4 credit blocks', layout)
        self.assertIn('21x9', layout)


if __name__ == '__main__':
    unittest.main()
