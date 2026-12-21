"""Exercise the actual Windows ZIP and the optional installer without any network requests."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

from build_generation_payload import generation_files, generation_zip
import package_release

EXE = Path(os.environ.get('TSE_INSTALL_TEST_EXE', '')).resolve()
NOTICES = {
    'licenses/ymfm/LICENSE': '2d2e9213c170a9866c616fa85b6da993a6724e10befc61f468ed9bfb84c4691c',
    'licenses/nvidia-streamline/license.txt': '7b6f23e7d6f3ad6292f9308d2b42cdc3d82ae4e9b2abb55f230279d83bedd43d',
    'licenses/nvidia-streamline/3rd-party-licenses.md': 'cb251639994465f31d2178c16acedf1ff4f9cef1c370a09782ed36d4c86c1dca',
    'bin/nvngx_dlss.license.txt': '3027f23ca5a46dd9cb8183fbd522983a86f64d7daac5982912bf9f214671f294',
}


class GenerationPayloadTests(unittest.TestCase):
    def test_exact_locked_sources_and_recipes(self):
        payload = generation_zip(generation_files())
        self.assertEqual(payload, generation_zip(generation_files()))
        with ZipFile(io.BytesIO(payload)) as archive:
            recipes = [name for name in archive.namelist() if name.startswith('tools/recipes/')]
            self.assertEqual(len(recipes), 2)
            for name in ('veg_preview.py', 'scrdat.py', 'physics_data.py', 'physics_decode.py'):
                self.assertNotIn('tools/' + name, archive.namelist())
            for name in recipes:
                lock = json.loads(archive.read(name))['tools']
                self.assertCountEqual(archive.namelist(), [*recipes, *('tools/' + key for key in lock)])
                for script, digest in lock.items():
                    self.assertEqual(hashlib.sha256(archive.read('tools/' + script)).hexdigest(), digest)
            for name in archive.namelist():
                self.assertEqual(archive.read(name), (package_release.ROOT / name).read_bytes())

    def test_build_rejects_a_development_preview_even_if_both_recipes_pin_it(self):
        with tempfile.TemporaryDirectory() as temp:
            tools = Path(temp) / 'tools'
            with ZipFile(io.BytesIO(generation_zip(generation_files()))) as archive:
                archive.extractall(temp)
            preview = tools / 'veg_preview.py'
            preview.write_bytes(b'# invented preview script\n')
            for path in (tools / 'recipes').glob('*.json'):
                recipe = json.loads(path.read_bytes())
                recipe['tools'][preview.name] = hashlib.sha256(preview.read_bytes()).hexdigest()
                path.write_text(json.dumps(recipe), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Unreviewed setup source list: veg_preview'):
                generation_files(tools)

    def test_build_rejects_changed_source_and_conflicting_locks(self):
        with tempfile.TemporaryDirectory() as temp:
            tools = Path(temp) / 'tools'
            with ZipFile(io.BytesIO(generation_zip(generation_files()))) as archive:
                archive.extractall(temp)
            recipe_path = next((tools/'recipes').glob('*.json'))
            original = recipe_path.read_bytes()
            recipe = json.loads(original)
            recipe['inputs'].reverse()
            recipe_path.write_text(json.dumps(recipe), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'input identities or order'):
                generation_files(tools)
            recipe_path.write_bytes(original)
            worker = tools / 's1_generation_worker.py'
            worker.write_bytes(b'changed source\n')
            with self.assertRaisesRegex(ValueError, 's1_generation_worker.py'):
                generation_files(tools)
            path = next((tools / 'recipes').glob('*.json'))
            recipe = json.loads(path.read_bytes())
            recipe['tools'][worker.name] = hashlib.sha256(worker.read_bytes()).hexdigest()
            path.write_text(json.dumps(recipe), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'disagree'):
                generation_files(tools)

    def test_release_requires_the_current_companion(self):
        with tempfile.TemporaryDirectory() as temp:
            engine = Path(temp) / 'tse.exe'
            engine.write_bytes(b'engine')
            output = Path(temp) / 'dist'
            with self.assertRaisesRegex(ValueError, 'tse-setup.exe'):
                package_release.package('v0.0.1', output, engine)
            engine.with_name('tse-setup.exe').write_bytes(b'old setup')
            with self.assertRaisesRegex(ValueError, 'generation payload'):
                package_release.package('v0.0.1', output, engine)
            self.assertFalse(output.exists())


@unittest.skipUnless(os.name == 'nt' and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to the native build')
class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix='release test ')
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.path = package_release.package('v0.0.1', cls.root, EXE)

    def test_exact_members_notices_and_checksum(self):
        expected = {'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CONTRIBUTING.md',
                    'bin/tse.exe', 'bin/tse-setup.exe', 'Install-DLSS.ps1', *NOTICES}
        with ZipFile(self.path) as archive:
            self.assertCountEqual(archive.namelist(), expected)
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read('bin/tse.exe'), EXE.read_bytes())
            setup = archive.read('bin/tse-setup.exe')
            self.assertEqual(setup, EXE.with_name('tse-setup.exe').read_bytes())
            self.assertIn(generation_zip(generation_files()), setup)
            for name, digest in NOTICES.items():
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
        sha = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.assertEqual((self.root / 'SHA256SUMS.txt').read_bytes(),
                         f'{sha}  the-screamer-experience-v0.0.1-win64.zip\r\n'.encode('ascii'))

    def test_optional_install(self):
        with ZipFile(self.path) as archive:
            archive.extractall(self.root)
        script = self.root / 'Install-DLSS.ps1'
        runtime = ('sl.interposer.dll', 'sl.common.dll', 'sl.dlss.dll', 'nvngx_dlss.dll')
        sdk = self.root / 'fixture.zip'
        with ZipFile(sdk, 'x') as fixture:
            for name in (*runtime, 'extra.dll'):
                fixture.writestr('bin/x64/' + name, name.encode())
            fixture.writestr('bin/x64/development/sl.common.dll', b'development')

        def install():
            return subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                   '-File', script, '-Archive', sdk], cwd=self.root, timeout=30,
                                  capture_output=True, text=True, errors='replace')

        folder = self.root / 'bin'
        original = set(folder.iterdir())
        rejected = install()
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn('SHA-256 mismatch', rejected.stderr)
        self.assertEqual(set(folder.iterdir()), original)

        # Only the isolated test copy trusts this invented SDK. The shipping script has no pin override.
        pin = '32041e51db0cab709a271b72a352281b690c2abbd669a827809401a5dd23956b'
        self.assertIn(pin, (package_release.ROOT / 'tools/fetch_streamline.ps1').read_text(encoding='utf-8'))
        script.write_bytes(script.read_bytes().replace(pin.encode(), hashlib.sha256(sdk.read_bytes()).hexdigest().encode()))
        result = install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(folder.iterdir()), original | {folder / name for name in runtime})
        for name in runtime:
            self.assertEqual((folder / name).read_bytes(), name.encode())
        existing = folder / 'sl.common.dll'
        existing.write_bytes(b'keep this file')
        self.assertNotEqual(install().returncode, 0)
        self.assertEqual(existing.read_bytes(), b'keep this file')
