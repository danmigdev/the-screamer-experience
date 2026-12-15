"""Exercise the actual Windows ZIP and the optional installer without any network requests."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

import package_release

EXE = Path(os.environ.get('TSE_INSTALL_TEST_EXE', '')).resolve()
NOTICES = {
    'licenses/nvidia-streamline/license.txt': '7b6f23e7d6f3ad6292f9308d2b42cdc3d82ae4e9b2abb55f230279d83bedd43d',
    'licenses/nvidia-streamline/3rd-party-licenses.md': 'cb251639994465f31d2178c16acedf1ff4f9cef1c370a09782ed36d4c86c1dca',
    'bin/nvngx_dlss.license.txt': '3027f23ca5a46dd9cb8183fbd522983a86f64d7daac5982912bf9f214671f294',
}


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
                    'bin/tse.exe', 'Install-DLSS.ps1', *NOTICES}
        with ZipFile(self.path) as archive:
            self.assertCountEqual(archive.namelist(), expected)
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read('bin/tse.exe'), EXE.read_bytes())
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
