"""First-run screens, folder selection and install boundaries on the native menu state machine."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

from s1_generate import RECIPE_PATH
from test_installation import make_cd
from test_safe_scrdat import archive

EXE = Path(os.environ.get('TSE_INSTALL_TEST_EXE', '')).resolve()


@unittest.skipUnless(os.name == 'nt' and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to the native build')
class FirstRunTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='first run ')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.settings = self.root/'settings.json'
        self.index = self.root/'index.json'
        self.destination = self.root/'The Screamer Experience'/'installation'

    def menu(self, script, local=None):
        path = self.root/'steps.txt'
        path.write_text(script, encoding='utf-8')
        result = subprocess.run([EXE, '--menu-test', path, '--settings', self.settings, '--content-index', self.index],
                                cwd=self.root, env=dict(os.environ, LOCALAPPDATA=str(local or self.root), APPDATA=str(self.root)),
                                capture_output=True, text=True, errors='replace', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('0 failed', result.stdout + result.stderr)

    def test_optional_title_never_replaces_setup_or_activates_on_repeat(self):
        from test_s1_front_flow import write_index

        script = Path(__file__).resolve().parents[1]/'tests/menu/s2_selector_gates.txt'
        data = json.loads(write_index(self.index, None).read_text(encoding='utf-8'))
        steps = script.read_text(encoding='utf-8')
        missing = 'expect hint s2 Launch disabled in this build. No S2 tracks listed.\n'
        self.menu('expect hint s2 Launch disabled in this build.\n' + steps)
        # An indexed but missing pack must count as missing content.
        track = next(t for t in data['tracks'] if t['game'] == 's2')
        pack = self.root/track['sets'][0]['file']
        pack.rename(self.root/'withheld.scrm')
        self.menu(missing + steps)
        (self.root/'withheld.scrm').rename(pack)
        # A stale S2 entry pointing at a present S1 layout cannot satisfy that row.
        stale = json.loads(self.index.read_text(encoding='utf-8'))
        section = next(g for g in stale['games'] if g['id'] == 's2')
        section['tracks'] = [next(t['id'] for t in stale['tracks'] if t['game'] == 's1')]
        self.index.write_text(json.dumps(stale), encoding='utf-8')
        self.menu(missing + steps)
        for key in ('tracks', 'cars'):
            data[key] = [item for item in data[key] if item['game'] == 's2']
        data['games'] = [game for game in data['games'] if game['id'] == 's2']
        self.index.write_text(json.dumps(data), encoding='utf-8')
        self.menu("""
            expect screen FIRST-RUN SETUP
            held-accept 3
            expect no-key s2
            expect command none
            back
            expect key setup
            expect enabled s2 no
            expect hint s2 Launch disabled in this build.
            click-key s2
            held-accept 3
            expect key setup
            expect command none
            accept
            expect screen FIRST-RUN SETUP
            expect command none
        """)

    def test_selector_notice_is_visible_before_focus(self):
        from PIL import Image, ImageChops
        from test_s1_front_flow import write_index

        data = json.loads(write_index(self.index, None).read_text(encoding='utf-8'))
        track = next(t for t in data['tracks'] if t['game'] == 's2')

        def title(name):
            target = self.root/name
            result = subprocess.run([EXE, '--menu-preview', target, '--content-index', self.index,
                                     '--width', '800', '--height', '600', '--force-raster', '--no-streamline'],
                                    cwd=self.root, env=dict(os.environ, LOCALAPPDATA=str(self.root), APPDATA=str(self.root)),
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            with Image.open(target/'02_title_static_800x600.png') as image:
                return image.convert('RGB')

        present = title('listed')
        (self.root/track['sets'][0]['file']).rename(self.root/'withheld.scrm')
        changed = ImageChops.difference(present, title('missing')).getbbox()
        self.assertIsNotNone(changed)
        # The third 66-unit title row at half scale. Keep the year and neighbouring controls unchanged.
        x0, y0, x1, y1 = changed
        self.assertGreaterEqual(x0, 55)
        self.assertLess(x1, 330)
        self.assertGreaterEqual(y0, 232)
        self.assertLessEqual(y1, 249)

    def test_not_found_and_back_to_selector(self):
        self.menu("""
            expect screen FIRST-RUN SETUP
            expect setup Looking for Screamer (1995)
            setup-folder Empty folder
            expect setup Game folder not found
            expect rows 2
            expect key browse-install
            expect no-key save
            select options
            accept
            select search
            accept
            expect setup Looking for Screamer (1995)
            setup-verified
            expect key install
            back
            expect key setup
            accept
            expect screen FIRST-RUN SETUP
            expect setup Looking for Screamer (1995)
            expect no-key save
        """)
        self.assertFalse(self.destination.exists())
        self.assertFalse(self.settings.exists())

    def test_choose_and_install_continues_only_after_verification(self):
        self.menu("""
            setup-folder Empty
            expect row CHOOSE AND INSTALL = 68 MB
            accept
            expect rows 0
            setup-verified-amd Sample
            expect setup Preparing Python
            setup-tool-ready
            expect command generate auto
            expect command none
            expect setting menu.generation_quality cpu
        """)
        self.assertFalse(self.destination.exists())

    def test_bad_selection_clears_the_install_request(self):
        self.unknown_copy()
        self.menu("""
            setup-folder Empty
            accept
            setup-cancel-folder
            expect command none
            expect key browse-install
            accept
            setup-folder Empty
            expect key browse-install
            expect command none
            accept
            setup-folder My games
            expect key try
            expect rows 2
            accept
            expect focus CANCEL
            back
            select options
            accept
            select browse
            accept
            setup-verified
            expect key install
            expect command none
            expect setting menu.originals null
        """)
        self.assertFalse(self.settings.exists())

    def test_verified_page_has_one_recommendation_and_reversible_options(self):
        self.menu("""
            setup-verified
            expect rows 2
            expect key install
            expect no-key cd
            expect no-key save
            expect no-key install-cpu
            down
            expect focus MORE OPTIONS
            accept
            expect screen MORE OPTIONS
            expect key basic
            expect enabled save yes
            expect enabled cd yes
            expect row INSTALL WITH CPU = 68 MB
            back
            expect key install
            select options
            accept
            accept
            expect rows 2
            expect key install
            expect command none
        """)
        self.assertFalse(self.settings.exists())

    def test_stale_index_has_no_usable_track(self):
        self.index.write_text(json.dumps(dict(format='openscreamer-content-index', version=1,
                                              games=[dict(id='s1', tracks=['missing'])],
                                              tracks=[dict(id='missing', game='s1', sets=[dict(file='missing.scrm')])])))
        self.menu("expect screen FIRST-RUN SETUP\nexpect backdrop --test-scene")
        # A stale reference to a track owned by another section cannot supply S1 content.
        index = json.loads(self.index.read_text())
        index['tracks'][0]['game'] = 'other'
        self.index.write_text(json.dumps(index))
        (self.root/'missing.scrm').write_bytes(b'sample')
        self.menu("expect screen FIRST-RUN SETUP\nexpect backdrop --test-scene")

    def unknown_copy(self):
        data = self.root/'My games'/'SCREAMER'
        files = [data/row['path'] for row in json.loads(RECIPE_PATH.read_text(encoding='utf-8'))['inputs']]
        sample = archive([('EXAMPLE.TXT', b'example', 7, 0)])
        for path in files:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(sample)
        return files, sample

    def test_find_nested_copy_and_distinguish_editions_from_damage(self):
        files, sample = self.unknown_copy()
        self.menu("""
            setup-folder My games
            expect setup Unknown or modified edition
            expect no-key save
            expect no-key install
            expect no-key install-cpu
            expect key try
            accept
            expect setup Try this unverified copy?
            expect focus CANCEL
            accept
            expect setup Unknown or modified edition
            select options
            accept
            select retry
            accept
            setup-wait
            expect setup Unknown or modified edition
            expect no-key python
            expect no-key generate
        """)
        self.assertTrue(all(path.read_bytes() == sample for path in files))
        # A later track's graphics archive is required even if every legacy input is present.
        graphics = self.root/'My games'/'SCREAMER'/'GFX'/'MAP6H.DAT'
        self.assertIn(graphics, files)
        graphics.write_bytes(b'broken')
        self.menu("setup-folder My games\nexpect setup Damaged archive\nexpect no-key save\nexpect no-key try")
        graphics.unlink()
        self.menu("setup-folder My games/SCREAMER\nexpect setup Missing archive\nexpect no-key save\nexpect no-key try")
        self.assertFalse(self.destination.exists())
        self.assertFalse(self.settings.exists())

    def test_unverified_copy_needs_explicit_consent_each_time(self):
        self.unknown_copy()
        self.menu("""
            setup-folder My games
            select try
            accept
            select replace
            back
            expect setting menu.originals null
            accept
            select replace
            expect focus TRY THIS COPY ANYWAY
            accept
            expect setup Game folder saved
            expect enabled python yes
            expect no-key generate
            select retry
            accept
            setup-wait
            expect key try
            accept
            expect setup Try this unverified copy?
            expect key keep
            expect no-key python
        """)
        self.assertEqual(json.loads(self.settings.read_text())['menu']['originals'], str(self.root/'My games'/'SCREAMER'))
        self.assertFalse(self.destination.parent.exists())

    def test_existing_content_requires_a_separate_choice(self):
        self.destination.mkdir(parents=True)
        kept = self.destination/'sentinel'
        kept.write_bytes(b'keep')
        self.menu("""
            setup-verified
            expect rows 2
            expect focus UPDATE AND PLAY
            expect no-key install-cpu
            accept
            expect setup Replace existing content?
            expect key keep
            down
            back
            expect setting menu.originals null
            accept
            accept
            expect setting menu.originals null
            select options
            accept
            select save
            accept
            select replace
            accept
            expect setup Game folder saved
            expect setting menu.originals Sample
            accept
            expect command quit
        """)
        self.assertEqual(kept.read_bytes(), b'keep')
        self.assertEqual(json.loads(self.settings.read_text())['menu']['originals'], 'Sample')

    def test_automatic_update_needs_confirmation_before_downloading(self):
        self.destination.mkdir(parents=True)
        kept = self.destination/'sentinel'
        kept.write_bytes(b'keep')
        self.menu("""
            setup-verified
            accept
            expect key keep
            expect command none
            expect setting menu.originals null
            select replace
            accept
            expect setup Preparing Python
            setup-tool-ready
            setup-tool-ready
            expect command generate auto
            expect command none
        """)
        self.assertEqual(kept.read_bytes(), b'keep')

    def test_install_and_play_checks_both_tools_then_queues_one_launch(self):
        self.menu("""
            setup-verified
            expect key install
            expect row INSTALL AND PLAY = 108 MB
            expect no-key install-cpu
            expect setting menu.originals null
            expect command none
            accept
            expect setup Preparing Python
            expect setting menu.originals Sample
            expect command none
            setup-tool-ready
            expect setup Preparing Real-ESRGAN
            expect command none
            setup-tool-ready
            expect setup Real-ESRGAN is ready
            expect setting menu.generation_quality realesrgan
            expect command generate auto
            expect command none
        """)
        self.assertFalse(self.destination.parent.exists())

    def test_cpu_automatic_install_remembers_quality_without_changing_it_on_cancel(self):
        self.menu("""
            setup-verified
            select options
            accept
            select install-cpu
            accept
            expect setup Preparing Python
            expect setting menu.generation_quality realesrgan
            setup-tool-ready
            expect setting menu.generation_quality cpu
            expect command generate auto
            expect command none
            setup-verified
            expect key install-cpu
            expect row INSTALL AND PLAY = 68 MB
            select options
            accept
            select install
            accept
            setup-tool-ready
            expect setup Preparing Real-ESRGAN
            back
            setup-tool-ready
            expect rows 2
            expect key install-cpu
            expect setting menu.generation_quality cpu
            expect command none
            select options
            accept
            select save
            accept
            select python
            accept
            setup-tool-ready
            select realesrgan
            accept
            setup-tool-ready
            expect setting menu.generation_quality realesrgan
            expect command none
            setup-verified-amd
            expect key install-cpu
            expect focus INSTALL AND PLAY
            expect no-key install
            expect no-key save
            accept
            setup-tool-ready
            expect command generate auto
            expect setting menu.generation_quality cpu
        """)
        self.assertFalse(self.destination.parent.exists())

    def test_cancel_install_and_play_before_network_and_retry_manually(self):
        self.menu("""
            setup-verified
            accept
            back
            setup-wait
            expect key install
            expect command none
            select options
            accept
            select save
            accept
            select python
            accept
            setup-tool-ready
            expect setup Python is ready
            expect command none
            setup-verified Another folder
            expect key install
            expect no-key install-cpu
            accept
            expect setup Change the saved game folder?
            expect key keep
            accept
            expect setting menu.originals Sample
        """)
        self.assertFalse(self.destination.parent.exists())

    def test_install_and_play_stops_if_saving_the_source_fails(self):
        self.settings.mkdir()
        self.menu("""
            setup-verified
            accept
            expect setup Could not save your choice
            expect setting menu.originals null
            expect command none
        """)
        self.assertFalse(self.destination.parent.exists())

    def test_new_folder_only_saved_on_accept(self):
        self.menu("""
            setup-verified
            expect setup All archives verified
            expect no-key python
            expect setting menu.originals null
            select options
            accept
            select save
            expect focus MANUAL SETUP
            accept
            expect setup Game folder saved
            expect key quit
            select python
            expect key python
            expect setting menu.originals Sample
        """)
        self.assertFalse(self.destination.exists())
        self.assertFalse((self.destination.parent/'toolchains').exists())

    def test_cancel_before_network_preserves_saved_choice(self):
        self.menu("""
            setup-verified
            select options
            accept
            select save
            accept
            select python
            accept
            expect setup Preparing Python
            back
            expect setup Cancelling download
            setup-wait
            expect setup Game folder saved
            expect key quit
            expect setting menu.originals Sample
        """)
        self.assertFalse(self.destination.parent.exists())

    def test_offline_python_failure_and_retry_leave_no_runtime(self):
        home = self.destination.parent/'toolchains'
        archives = self.root/'offline files'
        archives.mkdir()
        env = dict(os.environ, LOCALAPPDATA=str(self.root))

        def rejected(reason):
            result = subprocess.run([EXE, '--install-python', '--python-archives', archives], cwd=self.root,
                                    env=env, capture_output=True, text=True, errors='replace', timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(reason, result.stdout + result.stderr)
            self.assertEqual(list(home.iterdir()), [])
            self.assertFalse(self.destination.exists())

        rejected('Missing local file')
        (archives/'python-3.12.6-embed-amd64.zip').write_bytes(b'truncated')
        rejected('size mismatch')

    def test_setup_refuses_a_changed_private_runtime(self):
        runtime = self.destination.parent/'toolchains'/'python-3.12.6-b4f3109c'
        runtime.mkdir(parents=True)
        config = runtime/'python312._pth'
        config.write_bytes(b'changed')
        self.menu("""
            setup-verified
            accept
            setup-wait
            expect setup Python setup failed
            expect command none
            expect rows 2
            expect key retry-install
            accept
            expect setup Preparing Python
            setup-wait
            expect setup Python setup failed
            expect command none
            expect key retry-install
            select options
            accept
            select python
            expect key python
            accept
            setup-tool-ready
            expect setup Python is ready
            expect command none
        """)
        self.assertEqual(config.read_bytes(), b'changed')
        self.assertFalse(self.destination.exists())

    def test_quality_defaults_to_realesrgan_and_cpu_is_explicit(self):
        self.menu("""
            setup-verified
            select options
            accept
            select save
            accept
            expect no-key cpu
            expect setting menu.generation_quality realesrgan
            setup-python-ready
            expect key quit
            select realesrgan
            expect key realesrgan
            select cpu
            expect setting menu.generation_quality realesrgan
            accept
            expect setup CPU bicubic selected
            expect no-key cpu
            expect setting menu.generation_quality cpu
            select realesrgan
            accept
            expect setup Preparing Real-ESRGAN
            back
            expect setup Cancelling download
            setup-wait
            expect setup Python is ready
            select realesrgan
            expect key realesrgan
            expect setting menu.generation_quality cpu
        """)
        saved = json.loads(self.settings.read_text())['menu']
        self.assertEqual(saved['generation_quality'], 'cpu')
        self.assertEqual(saved['originals'], 'Sample')
        self.assertFalse(self.destination.parent.exists())

    def test_generation_requires_user_action_after_successful_tool_selection(self):
        self.menu("""
            setup-verified
            expect no-key generate
            select options
            accept
            select save
            accept
            expect no-key generate
            setup-python-ready
            expect no-key generate
            select cpu
            accept
            expect key quit
            select generate
            expect command none
            accept
            expect command generate
            expect setting menu.generation_quality cpu
        """)
        self.assertFalse(self.destination.parent.exists())

    def test_cd_picker_uses_verified_copy_and_preserves_generation_choice(self):
        (self.root/'SCREAMER').mkdir()
        make_cd(self.root/'cd')
        make_cd(self.root/'Manual disc')
        self.menu("""
            setup-folder SCREAMER
            expect no-key cd
            setup-verified SCREAMER
            select options
            accept
            expect row CHOOSE MUSIC CD = FOUND
            setup-python-ready SCREAMER
            select cpu
            accept
            select cd
            accept
            expect setup Choose the music CD
            setup-cue Manual disc/sound.cue
            expect row CHOOSE MUSIC CD = SELECTED
            select cd
            accept
            setup-cue
            expect row CHOOSE MUSIC CD = SELECTED
            select cd
            accept
            setup-cue absent.cue
            expect row CHOOSE MUSIC CD = SELECTED
            expect setup CPU bicubic selected
            select generate
            accept
            expect command generate
        """)
        self.assertFalse(self.destination.exists())
        self.assertNotIn('music_cue', self.settings.read_text())

    def test_relink_installed_cd_without_regeneration_or_original_archives(self):
        self.destination.mkdir(parents=True)
        marker = self.destination/'installation.json'
        original = dict(format='tse-install-root', schema=1, music_cue=str(self.root/'moved.cue'))
        marker.write_text(json.dumps(original), encoding='utf-8')
        cue = make_cd(self.root/'Other disc')
        self.menu("""
            setup-folder Missing
            select options
            accept
            expect row SET INSTALLED MUSIC CD = NOT FOUND
            select cd
            accept
            setup-cue
            select cd
            accept
            setup-cue Other disc/sound.bin
            expect row SET INSTALLED MUSIC CD = NOT FOUND
        """)
        self.assertEqual(json.loads(marker.read_text()), original)
        self.menu("""
            setup-folder Missing
            select options
            accept
            select cd
            accept
            setup-cue Other disc/sound.cue
            expect row SET INSTALLED MUSIC CD = LINKED
            setup-folder Missing
            select options
            accept
            expect row SET INSTALLED MUSIC CD = LINKED
        """)
        self.assertEqual(json.loads(marker.read_text(encoding='utf-8')), dict(original, music_cue=str(cue)))
        self.assertEqual(list(self.destination.iterdir()), [marker])
        self.assertFalse(self.settings.exists())

    def test_setup_companion_waits_for_parent_and_can_cancel_before_worker(self):
        self.cancel_companion('cpu')
        inputs = json.loads(RECIPE_PATH.read_text(encoding='utf-8'))['inputs']
        self.assertEqual(len(inputs), 31)
        hashes = '0123456789abcdef' * (4 * len(inputs))
        self.cancel_companion('cpu', '--source-hashes', hashes)
        self.cancel_companion('realesrgan', '--source-hashes', hashes, '--gpu-luid', '0123456789abcdef',
                              '--music-cue', self.root/'Example disc.cue')
        self.cancel_companion('cpu', '--source-hashes', hashes, '--auto-start', '1')
        self.cancel_companion('realesrgan', '--source-hashes', hashes, '--gpu-luid', '0123456789abcdef',
                              '--auto-start', '1')
        self.assertFalse((self.root/'Microsoft/Windows/Start Menu/Programs/The Screamer Experience.lnk').exists())

    def cancel_companion(self, quality, *options):
        # A live parent represents the engine while it releases the renderer. Target only
        # this test's hidden progress window and verify that no tools or files were created.
        native = ctypes.windll.user32
        info = subprocess.STARTUPINFO()
        info.dwFlags = subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = subprocess.SW_HIDE
        with subprocess.Popen([EXE.with_name('tse-setup.exe'), '--parent', str(os.getpid()),
                               '--quality', quality, '--originals', self.root, *options], startupinfo=info, cwd=self.root,
                              env=dict(os.environ, LOCALAPPDATA=str(self.root), APPDATA=str(self.root))) as host:
            try:
                def wait_for(heading):
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and host.poll() is None:
                        window = 0
                        while True:
                            window = native.FindWindowExW(0, window, 'TSEGenerationProgress', None)
                            if not window:
                                break
                            owner = ctypes.c_ulong()
                            native.GetWindowThreadProcessId(window, ctypes.byref(owner))
                            if owner.value == host.pid:
                                title = ctypes.create_unicode_buffer(256)
                                native.GetWindowTextW(window, title, len(title))
                                if heading in title.value:
                                    return window
                        time.sleep(0.05)
                    self.fail('Setup did not reach ' + heading)

                window = wait_for('Closing the engine')
                self.assertTrue(native.PostMessageW(window, 0x100, 27, 0))  # Esc
                self.assertEqual(wait_for('Setup cancelled'), window)
                self.assertTrue(native.PostMessageW(window, 0x10, 0, 0))  # close
                self.assertNotEqual(host.wait(timeout=10), 0)
            finally:
                if host.poll() is None:
                    host.terminate()
        self.assertFalse(self.destination.parent.exists())

    def test_quality_save_error_does_not_change_default(self):
        self.settings.mkdir()
        self.menu("""
            setup-python-ready
            select cpu
            accept
            expect setup Could not save quality
            expect no-key generate
            expect setting menu.generation_quality realesrgan
            select realesrgan
            expect key realesrgan
        """)
        self.assertFalse(self.destination.parent.exists())

    def test_missing_upscaler_preserves_quality_and_allows_retry(self):
        root = self.destination.parent/'toolchains'/'realesrgan-2.15.0-4f39acfc'
        root.mkdir(parents=True)
        sentinel = root/'other'
        sentinel.write_bytes(b'keep')
        self.menu("""
            setup-verified
            accept
            setup-tool-ready
            setup-wait
            expect setup Real-ESRGAN setup failed
            expect command none
            expect rows 2
            expect key retry-install
            select options
            accept
            select realesrgan
            accept
            setup-wait
            expect setup Real-ESRGAN setup failed
            expect no-key generate
            expect setting menu.generation_quality realesrgan
            select cpu
            expect key cpu
            select realesrgan
            accept
            setup-wait
            expect setup Real-ESRGAN setup failed
            select cpu
            accept
            expect setting menu.generation_quality cpu
        """)
        self.assertEqual(sentinel.read_bytes(), b'keep')
        self.assertFalse(self.destination.exists())

    def install_upscaler(self, files, error=None):
        result = subprocess.run([EXE, '--install-realesrgan', '--realesrgan-files', files], cwd=self.root,
                                env=dict(os.environ, LOCALAPPDATA=str(self.root)), capture_output=True,
                                text=True, errors='replace', timeout=30)
        output = result.stdout + result.stderr
        if error:
            self.assertNotEqual(result.returncode, 0, output)
            self.assertIn(error, output)
        else:
            self.assertEqual(result.returncode, 0, output)
            self.assertIn('Real-ESRGAN ready', output)

    def test_offline_upscaler_rejects_missing_and_changed_files(self):
        files = self.root/'offline files'
        files.mkdir()
        self.install_upscaler(files, 'Missing local file for bin/upscayl-bin.exe')
        spec = json.loads(RECIPE_PATH.read_text(encoding='utf-8'))['upscaler']
        size = next(f['size'] for f in spec['files'] if f['path'] == 'bin/upscayl-bin.exe')
        (files/'upscayl-bin.exe').write_bytes(b'x' * size)
        self.install_upscaler(files, 'SHA-256 mismatch')
        self.assertEqual(list((self.destination.parent/'toolchains').iterdir()), [])
        self.assertFalse(self.destination.exists())

    def test_offline_options_require_the_matching_tool(self):
        for args in (['--install-python', '--realesrgan-files', self.root],
                     ['--install-realesrgan', '--python-archives', self.root],
                     ['--install-realesrgan', '--realesrgan-files'],
                     ['--install-realesrgan', '--install-python']):
            result = subprocess.run([EXE, *args], cwd=self.root, env=dict(os.environ, LOCALAPPDATA=str(self.root)),
                                    capture_output=True, timeout=10)
            self.assertNotEqual(result.returncode, 0, args)
        self.assertFalse(self.destination.parent.exists())

    @unittest.skipUnless(os.environ.get('TSE_UPSCAYL_FILES'), 'Provide the four official Upscayl files')
    def test_offline_upscaler_matches_recipe_and_rechecks_cache(self):
        from s1_upscaler import verify_resources
        files = Path(os.environ['TSE_UPSCAYL_FILES']).resolve()
        self.install_upscaler(files)
        root, = (self.destination.parent/'toolchains').glob('realesrgan-*')
        spec = json.loads(RECIPE_PATH.read_text(encoding='utf-8'))['upscaler']
        verify_resources(root, spec)
        self.assertEqual({p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()},
                         {f['path'] for f in spec['files']})
        self.install_upscaler(self.root/'missing')
        self.menu("""
            setup-python-ready
            select cpu
            accept
            select realesrgan
            accept
            setup-wait
            expect setup Real-ESRGAN is ready
            expect setting menu.generation_quality realesrgan
            expect no-key realesrgan
            select generate
            accept
            expect command generate
        """)
        self.assertEqual(json.loads(self.settings.read_text())['menu']['generation_quality'], 'realesrgan')
        model = root/'models/upscayl-standard-4x.param'
        data = model.read_bytes()
        model.write_bytes(bytes([data[0] ^ 1]) + data[1:])
        self.install_upscaler(files, 'upscayl-standard-4x.param changed')
        self.assertNotEqual(model.read_bytes(), data)
        model.unlink()
        self.install_upscaler(files, 'Missing models/upscayl-standard-4x.param')
        self.assertFalse(self.destination.exists())

    def test_interrupted_python_setup_only_cleans_its_own_staging_folder(self):
        home = self.destination.parent/'toolchains'
        stage = home/'.python-3.12.6-b4f3109c.partial'
        stage.mkdir(parents=True)
        archive = stage/'archive.zip'
        archive.write_bytes(b'interrupted')
        env = dict(os.environ, LOCALAPPDATA=str(self.root))
        command = [EXE, '--install-python', '--python-archives', self.root/'missing']
        result = subprocess.run(command, cwd=self.root, env=env, capture_output=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(archive.read_bytes(), b'interrupted')
        (stage/'.tse-staging').write_text('b4f3109cde5108527cfcf457c83ccbac4b37ff51892a653adf7015275857e1fb')
        result = subprocess.run(command, cwd=self.root, env=env, capture_output=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'Missing local file', result.stdout + result.stderr)
        self.assertFalse(stage.exists())
        self.assertFalse(self.destination.exists())

    @unittest.skipUnless(os.environ.get('TSE_PYTHON_ARCHIVES'), 'Provide the four official Python archives')
    def test_private_python_passes_generation_toolchain_and_works_offline(self):
        archives = Path(os.environ['TSE_PYTHON_ARCHIVES']).resolve()
        # At 120 characters SciPy's rigid transform extension reaches MAX_PATH even after publication.
        local = self.root / ('é' + 'x' * max(0, 120 - len(str(self.root)) - 2))
        local.mkdir()
        # The test runner itself may have Windows long paths disabled.
        self.addCleanup(shutil.rmtree, '\\\\?\\' + str(local.resolve()))
        home = local/'The Screamer Experience'/'toolchains'
        env = dict(os.environ, LOCALAPPDATA=str(local), TEMP=str(self.root), TMP=str(self.root),
                   PYTHONPATH=str(self.root), PYTHONHOME=str(self.root))
        (self.root/'numpy.py').write_text('raise RuntimeError("ambient import")', encoding='utf-8')
        # Fail after extracting the interpreter. A retry must start with an empty tool directory.
        partial = self.root/'incomplete'
        partial.mkdir()
        shutil.copyfile(archives/'python-3.12.6-embed-amd64.zip', partial/'python-3.12.6-embed-amd64.zip')
        failed = subprocess.run([EXE, '--install-python', '--python-archives', partial], cwd=self.root, env=env,
                                capture_output=True, timeout=60)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn(b'Missing local file for NumPy', failed.stdout + failed.stderr)
        self.assertEqual(list(home.iterdir()), [])
        subprocess.run([EXE, '--install-python', '--python-archives', archives], cwd=self.root, env=env,
                       check=True, timeout=180)
        python, = home.glob('python-*/python.exe')
        # Check the final location even when Windows allows long paths without the prefix.
        paths = python.with_name('python312._pth')
        packages = '\\\\?\\' + str(python.parent/'Lib/site-packages')
        self.assertEqual(paths.read_text(encoding='utf-8').splitlines(), ['python312.zip', '.', packages])
        generator = Path(__file__).with_name('s1_generate.py').resolve()
        subprocess.run([python, '-I', '-B', generator, '--quality', 'cpu', '--check-toolchain'],
                       cwd=self.root, env=env, check=True, timeout=60)
        # A verified installation can be used again with no archives or network.
        subprocess.run([EXE, '--install-python', '--python-archives', self.root/'missing'],
                       cwd=self.root, env=env, check=True, timeout=60)
        self.menu("""
            setup-verified
            select options
            accept
            select save
            accept
            select python
            accept
            setup-wait cancel
            expect setup Game folder saved
            select python
            accept
            setup-wait
            expect setup Python is ready
            expect no-key python
            setup-verified
            select options
            accept
            select install-cpu
            accept
            setup-wait
            expect command generate auto
            expect command none
        """, local=local)
        self.assertFalse((home.parent/'installation').exists())

        # Redirecting even an otherwise valid search path must invalidate the cache before execution.
        paths.write_bytes(paths.read_bytes() + b'other\n')
        changed = subprocess.run([EXE, '--install-python', '--python-archives', archives], cwd=self.root, env=env,
                                 capture_output=True, timeout=60)
        self.assertNotEqual(changed.returncode, 0)
        self.assertIn(b'Python files changed', changed.stdout + changed.stderr)
