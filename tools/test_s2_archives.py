"""S2 archive set checks with invented members and a temporary installation."""
import contextlib
import csv
import io
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

from s2 import s2dat
from s2.s2_media import Entry
from test_safe_scrdat import archive, codes9


def container(*names):
    return archive((name, b'ABC', 3, 0) for name in names)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.input = self.root / 'Source'
        self.input.mkdir()
        self.out = self.root / 'output'
        self.files = {key: container(*(sorted(s2dat.required_members(key)) or ['EFFECT.RAW']))
                      for key in s2dat.media.REQUIRED}
        self.files['REPLAYS/DUMMY.DAT'] = b'non-archive'
        self.extra = 'ANIMS/EXTRA.DAT'
        self.files[self.extra] = archive([('MADEUP.TXT', codes9([256, 65, 66, 67, 257]), 3, 3)])

    def write(self):
        for key, data in self.files.items():
            dest = self.input / key.lower()
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(data)

    def run_check(self, *args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return s2dat.run(*args, **kwargs)

    def test_inventory_matches_zip_without_touching_source_or_user_state(self):
        self.write()
        zipped = self.root / 'nested.zip'
        with zipfile.ZipFile(zipped, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            for name in reversed(self.files):
                z.writestr('folder/' + name, self.files[name])
        a = self.run_check(self.input, self.out)
        self.assertEqual(self.run_check(zipped), a)
        with self.out.open(encoding='utf-8', newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), len(a))
        self.assertEqual(rows[0]['archive'], self.extra)
        self.assertFalse(any('REPLAYS' in row['archive'] for row in rows))
        self.assertNotIn(str(self.root), self.out.read_text())
        self.assertEqual((self.input / self.extra.lower()).read_bytes(), self.files[self.extra])
        with self.assertRaises(ValueError):
            self.run_check(self.input, self.out)

    def test_extracts_only_to_new_separate_directory(self):
        self.write()
        with self.assertRaises(ValueError):
            self.run_check(self.input, self.input / 'out', extract=True)
        self.run_check(self.input, self.out, extract=True)
        self.assertEqual((self.out / 'ANIMS/EXTRA/MADEUP.TXT').read_bytes(), b'ABC')
        self.assertFalse((self.out / 'REPLAYS').exists())
        with self.assertRaises(ValueError):
            self.run_check(self.input, self.out, extract=True)

    def test_directory_damage_prevents_staging(self):
        overlap = bytearray(container('A', 'B'))
        struct.pack_into('<I', overlap, 6 + 32 + 16, 0)
        for value in (b'bad', container(), container('A', 'a'), container('../oops'),
                      container('X')[:-1], bytes(overlap)):
            with self.subTest(length=len(value)):
                self.files[self.extra] = value
                self.write()
                with self.assertRaisesRegex(ValueError, self.extra):
                    self.run_check(self.input, self.out, extract=True)
                self.assertEqual(list(self.root.iterdir()), [self.input])

    def test_bad_compressed_member_reports_ordinal_without_publishing(self):
        self.files[self.extra] = archive([('OK', b'A', 1, 0), ('BAD', codes9([256, 300]), 3, 2)])
        self.write()
        with self.assertRaisesRegex(ValueError, 'ANIMS/EXTRA.DAT: cannot decode member 2'):
            self.run_check(self.input, self.out, extract=True)
        self.assertFalse(self.out.exists())

    def test_missing_optional_archive_and_missing_required_palette(self):
        del self.files[self.extra]
        self.write()
        self.assertTrue(self.run_check(self.input))
        self.files['GFX/CARS101.DAT'] = container('AUTO1.3DX', 'AUTO5.3DX')
        self.write()
        with self.assertRaisesRegex(ValueError, 'GFX/CARS101.DAT: missing required member'):
            self.run_check(self.input, self.out)
        self.assertFalse(self.out.exists())

    def test_rejects_replaced_archive_between_passes(self):
        original = container('FIRST')
        changed = container('OTHER')
        entries = {self.extra: Entry(self.extra, len(original), mock.Mock(side_effect=[original, changed]))}
        checked = s2dat.inspect_set(entries)
        with self.assertRaisesRegex(ValueError, 'changed'):
            s2dat.process(entries, checked)

    def test_cli_fails_on_incomplete_copy_and_keeps_paths_private(self):
        del self.files['DATA/GAME.DAT']
        self.write()
        proc = subprocess.run([sys.executable, '-I', '-B', s2dat.__file__, 'check', self.input],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 1)
        self.assertIn('DATA/GAME.DAT', proc.stderr)
        self.assertNotIn(str(self.root), proc.stderr)
        self.assertNotIn('Traceback', proc.stderr)


if __name__ == '__main__':
    unittest.main()
