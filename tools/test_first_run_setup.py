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

    def menu(self, script):
        path = self.root/'steps.txt'
        path.write_text(script, encoding='utf-8')
        result = subprocess.run([EXE, '--menu-test', path, '--settings', self.settings, '--content-index', self.index],
                                cwd=self.root, env=dict(os.environ, LOCALAPPDATA=str(self.root), APPDATA=str(self.root)),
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
            expect setting menu.originals null
            accept
            expect setup Game folder saved
            expect setting menu.originals Sample
        """)
        self.assertFalse(self.destination.exists())
