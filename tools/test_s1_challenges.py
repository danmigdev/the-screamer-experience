"""Headless one-lap modes with invented checkpoint times in a private copy."""
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import unittest

EXE = Path(os.environ.get('TSE_INSTALL_TEST_EXE', '')).resolve()
CONTENT = Path(os.environ.get('TSE_S1_CONTENT', '')).resolve()


@unittest.skipUnless(os.name == 'nt' and EXE.is_file() and (CONTENT / 'MAP1_props.bin').is_file(),
                     'Generate the optional S1 layouts and set TSE_S1_CONTENT and TSE_INSTALL_TEST_EXE')
class SpecialRaces(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for suffix in ('.scrm', '_drive.json', '_cameras.json', '_lamps.json'):
            path = CONTENT / ('MAP1' + suffix)
            if path.exists():
                shutil.copyfile(path, self.root / path.name)
        self.props = self.root / 'MAP1_props.bin'
        raw = (CONTENT / self.props.name).read_bytes()
        version, = struct.unpack_from('<I', raw, 4)
        self.assertIn(version, (1, 2, 3))
        # Isolate a successful finish from how well the default line aims for targets.
        body = raw[84 if version >= 2 else 64:]
        self.legacy = raw[:4] + struct.pack('<I', 1) + raw[8:64] + body
        self.props.write_bytes(raw[:4] + struct.pack('<I', max(2, version)) + raw[8:64] +
                               struct.pack('<5f', *([100.] * 5)) + body)

    def race(self, mode, *args, success=True):
        cmd = [EXE, '--track', self.root / 'MAP1.scrm', '--player', '--driving-data', self.root / 'MAP1_drive.json',
               '--difficulty', 'A', '--countdown', '6', '--s1-race-start', '1', '--s1-front',
               CONTENT / 'frontend/S1_frontend.json', '--s1-' + mode, '--s1-replay-out', self.root / 'unexpected.s1rp',
               '--s1-attack-out', self.root / 'unexpected.s1gh', '--records', self.root / 'records.json', *args]
        proc = subprocess.run(list(map(str, cmd)), capture_output=True, timeout=300)
        out = (proc.stdout + proc.stderr).decode(errors='replace')
        self.assertEqual(proc.returncode, 0 if success else 1, out[-1500:])
        for name in ('unexpected.s1rp', 'unexpected.s1gh', 'records.json'):
            self.assertFalse((self.root / name).exists(), name)
        if success:
            self.assertIn('[PASS]', out)
            self.assertNotIn('[FAIL]', out)
        return out

    def test_scoring_completion_and_retry(self):
        for mode, target in (('carnage', 'cone'), ('slalom', 'gate')):
            with self.subTest(mode=mode):
                out = self.race(mode, '--autopilot', '--sim-only', '72', '--s1-race-keys', '63:accept')
                self.assertIn('car alone starts on racing line 8', out)
                self.assertIn('100.00 s at checkpoints', out)
                self.assertIn('finished, position 1', out)
                self.assertIn('leaving: launch', out)
                awards = re.findall(r'\[s1-special\] ' + target + r' (\d+) at .*?\+(\d+) s', out)
                self.assertTrue(awards)
                self.assertEqual(len(awards), len({index for index, _ in awards}))
                self.assertTrue(all(int(n) == 1 if mode == 'carnage' else int(n) > 0 for _, n in awards))

    def test_expiry_and_leave(self):
        for mode in ('carnage', 'slalom'):
            with self.subTest(mode=mode):
                out = self.race(mode, '--sim-only', '33', '--s1-race-keys', '29:down,30:accept')
                self.assertIn('time over', out)
                self.assertIn('leaving: menu', out)
                self.assertIn('perfect no', out)

    def test_missing_awards_and_mixed_modes(self):
        self.race('slalom', '--sim-only', '2', '--s1-attack', success=False)
        self.props.write_bytes(self.legacy)
        self.race('carnage', '--sim-only', '2', success=False)
        self.props.unlink()
        self.race('slalom', '--sim-only', '2', success=False)
