"""First-run screens, folder selection and install boundaries on the native menu state machine."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from s1_generate import RECIPE_PATH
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

    def test_not_found_and_back_to_selector(self):
        self.menu("""
            expect screen FIRST-RUN SETUP
            expect setup Looking for Screamer (1995)
            setup-folder Empty folder
            expect setup Game folder not found
            expect key browse
            expect no-key save
            select search
            accept
            expect setup Looking for Screamer (1995)
            setup-verified
            expect key save
            back
            expect key setup
            accept
            expect screen FIRST-RUN SETUP
            expect setup Looking for Screamer (1995)
            expect no-key save
        """)
        self.assertFalse(self.destination.exists())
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

    def test_find_nested_copy_and_distinguish_editions_from_damage(self):
        data = self.root/'My games'/'SCREAMER'
        files = [data/row['path'] for row in json.loads(RECIPE_PATH.read_text(encoding='utf-8'))['inputs']]
        sample = archive([('EXAMPLE.TXT', b'example', 7, 0)])
        for path in files:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(sample)
        self.menu("""
            setup-folder My games
            expect setup Unknown or modified edition
            expect no-key save
            select retry
            accept
            setup-wait
            expect setup Unknown or modified edition
        """)
        self.assertTrue(all(path.read_bytes() == sample for path in files))
        files[-1].write_bytes(b'broken')
        self.menu("setup-folder My games\nexpect setup Damaged archive\nexpect no-key save")
        files[-1].unlink()
        self.menu("setup-folder My games/SCREAMER\nexpect setup Missing archive\nexpect no-key save")
        self.assertFalse(self.destination.exists())
        self.assertFalse(self.settings.exists())

    def test_existing_content_requires_a_separate_choice(self):
        self.destination.mkdir(parents=True)
        kept = self.destination/'sentinel'
        kept.write_bytes(b'keep')
        self.menu("""
            setup-verified
            expect key save
            accept
            expect setup Replace existing content?
            expect key keep
            down
            back
            expect setting menu.originals null
            accept
            accept
            expect setting menu.originals null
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

    def test_new_folder_only_saved_on_accept(self):
        self.menu("""
            setup-verified
            expect setup All archives verified
            expect no-key python
            expect setting menu.originals null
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

        rejected('Missing local archive')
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
            select python
            accept
            setup-wait
            expect setup Python setup failed
            select python
            expect key python
        """)
        self.assertEqual(config.read_bytes(), b'changed')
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
        self.assertIn(b'Missing local archive', result.stdout + result.stderr)
        self.assertFalse(stage.exists())
        self.assertFalse(self.destination.exists())

    @unittest.skipUnless(os.environ.get('TSE_PYTHON_ARCHIVES'), 'Provide the four official Python archives')
    def test_private_python_passes_generation_toolchain_and_works_offline(self):
        archives = Path(os.environ['TSE_PYTHON_ARCHIVES']).resolve()
        # Deep enough for the longest staged wheel members to cross Windows' classic path limit.
        local = self.root / ('x' * max(1, 86 - len(str(self.root))))
        local.mkdir()
        env = dict(os.environ, LOCALAPPDATA=str(local), PYTHONPATH=str(self.root), PYTHONHOME=str(self.root))
        (self.root/'numpy.py').write_text('raise RuntimeError("ambient import")', encoding='utf-8')
        subprocess.run([EXE, '--install-python', '--python-archives', archives], cwd=self.root, env=env,
                       check=True, timeout=180)
        home = local/'The Screamer Experience'/'toolchains'
        python, = home.glob('python-*/python.exe')
        generator = Path(__file__).with_name('s1_generate.py').resolve()
        subprocess.run([python, '-I', '-B', generator, '--quality', 'cpu', '--check-toolchain'],
                       cwd=self.root, env=env, check=True, timeout=60)
        # A verified installation can be used again with no archives or network.
        subprocess.run([EXE, '--install-python', '--python-archives', self.root/'missing'],
                       cwd=self.root, env=env, check=True, timeout=60)
        self.menu("""
            setup-verified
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
        """, local=local)
        self.assertFalse((home.parent/'installation').exists())
