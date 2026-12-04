"""Asset-free checks for the current product's local launch contract."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_tse as app


class TSELauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.exe = self.root/'runtime.exe'; self.exe.write_bytes(b'Non-executable test fixture.\n')
        self.bundle = self.root/'bundle'; self.bundle.mkdir()
        self.files = ['MAP1.scrm', 'MAP1_cockpit.bin', 'MAP1_hd.bin', 'MAP1_hd.png']
        for name in self.files:
            (self.bundle/name).write_bytes(('Synthetic fixture: '+name+'\n').encode())
        self.data = dict(format='s1-demo-bundle', version=1, track=self.files[0], cockpit=self.files[1],
                         runtime_sha256=app.digest(self.exe),
                         files=[dict(path=name, sha256=app.digest(self.bundle/name)) for name in self.files])
        self.manifest = self.bundle/'manifest.json'
        self.save()

    def tearDown(self):
        self.temp.cleanup()

    def save(self):
        self.manifest.write_text(json.dumps(self.data))

    def test_default_executable_name_matches_build_and_launchers(self):
        self.assertEqual(app.DEFAULT_EXE, app.ROOT/'build/s1_demo/bin/tse.exe')
        for name in ('build.bat', 'demo.bat', 'tools/menu_tests.ps1'):
            with self.subTest(path=name):
                source = (app.ROOT/name).read_text(encoding='utf-8')
                self.assertIn('tse.exe', source)
                self.assertNotIn('TheScreamerExperience.exe', source)

    def test_compatibility_module_uses_the_same_implementation(self):
        import run_s1_demo as legacy
        for name in ('digest', 'bundle_file', 'validate_bundle', 'command', 'main'):
            with self.subTest(name=name):
                self.assertIs(getattr(legacy, name), getattr(app, name))
        self.assertEqual(legacy.DEFAULT_EXE, app.DEFAULT_EXE)
        self.assertEqual(legacy.DEFAULT_BUNDLE, app.DEFAULT_BUNDLE)

    def test_canonical_batch_and_compatibility_delegation(self):
        canonical = (app.ROOT/'tse.bat').read_text(encoding='utf-8')
        legacy = (app.ROOT/'demo_s1.bat').read_text(encoding='utf-8')
        self.assertIn('tools\\run_tse.py', canonical)
        self.assertIn('if defined TSE_PYTHON', canonical)
        self.assertIn('call "%~dp0tse.bat" %*', legacy)

    def test_explicit_s1_command_and_matching_bundle(self):
        _, track, cockpit = app.validate_bundle(self.manifest, self.exe)
        profile = self.bundle/'profile'
        args = app.command(self.exe, track, cockpit, autopilot=True, frames=900, profile=profile)
        self.assertIn(str(profile/'settings.json'), args)
        self.assertIn(str(profile/'records.json'), args)
        self.assertIn(str(profile/'ghosts'), args)
        self.assertIn(str(track), args)
        self.assertIn(str(cockpit), args)
        self.assertIn('--player', args)
        self.assertIn('--autopilot', args)
        for forbidden in ('--course', '--route-set', '--host', '--join', '--menu'):
            self.assertNotIn(forbidden, args)

    def test_wrong_runtime_or_modified_assets_fail(self):
        self.exe.write_bytes(b'Different runtime fixture.\n')
        with self.assertRaises(ValueError):
            app.validate_bundle(self.manifest, self.exe)
        self.data['runtime_sha256'] = app.digest(self.exe); self.save()
        (self.bundle/self.files[0]).write_bytes(b'Changed asset fixture.\n')
        with self.assertRaises(ValueError):
            app.validate_bundle(self.manifest, self.exe)

    def test_paths_cannot_escape_bundle(self):
        for path in ('../runtime.exe', str(self.exe), 'C:/outside.bin', '..\\runtime.exe'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                app.bundle_file(self.bundle, path)

    def test_duplicate_or_unverified_sidecar_rejected(self):
        self.data['files'].append(dict(self.data['files'][0])); self.save()
        with self.assertRaises(ValueError):
            app.validate_bundle(self.manifest, self.exe)
        self.data['files'] = self.data['files'][:3]; self.save()
        with self.assertRaises(ValueError):
            app.validate_bundle(self.manifest, self.exe)

    def test_wrong_format_rejected(self):
        self.data['format'] = 'another-game'; self.save()
        with self.assertRaises(ValueError):
            app.validate_bundle(self.manifest, self.exe)
        for malformed in (None, [], {'format': 's1-demo-bundle', 'version': True}):
            with self.subTest(value=malformed), self.assertRaises(ValueError):
                self.manifest.write_text(json.dumps(malformed))
                app.validate_bundle(self.manifest, self.exe)


if __name__ == '__main__':
    unittest.main()
