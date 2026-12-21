"""Check the build-time source lock and the engine's synthetic WAV without a game or network."""
import hashlib
import io
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest import mock
import wave
from zipfile import ZipFile

import fetch_ymfm

EXE = Path(os.environ.get('TSE_INSTALL_TEST_EXE', '')).resolve()


class FetchTests(unittest.TestCase):
    def test_bad_archive_never_unpacks(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / 'ymfm'
            with mock.patch.object(fetch_ymfm, 'urlopen', return_value=io.BytesIO(b'invented download')):
                with self.assertRaisesRegex(ValueError, 'SHA-256'):
                    fetch_ymfm.prepare(dest)
            self.assertFalse(dest.exists())

    def test_only_selected_files_and_verified_offline_cache(self):
        stream = io.BytesIO()
        with ZipFile(stream, 'w') as archive:
            for name in (*fetch_ymfm.FILES, 'unlisted.cpp'):
                archive.writestr(f'ymfm-{fetch_ymfm.REVISION}/{name}', b'invented content')
        data = stream.getvalue()
        with tempfile.TemporaryDirectory() as temp, \
                mock.patch.object(fetch_ymfm, 'SHA256', hashlib.sha256(data).hexdigest()), \
                mock.patch.object(fetch_ymfm, 'urlopen', return_value=io.BytesIO(data)) as download:
            dest = Path(temp) / 'ymfm'
            fetch_ymfm.prepare(dest)
            fetch_ymfm.prepare(dest)
            self.assertFalse((dest / 'unlisted.cpp').exists())
            (dest / 'src/ymfm.h').write_bytes(b'changed source')
            with self.assertRaisesRegex(ValueError, 'ymfm.h'):
                fetch_ymfm.prepare(dest)
            (dest / 'archive.zip').write_bytes(b'changed archive')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                fetch_ymfm.prepare(dest)
            download.assert_called_once()


@unittest.skipUnless(os.name == 'nt' and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to the native build')
class DiagnosticTests(unittest.TestCase):
    def test_repeatable_stereo_tone(self):
        with tempfile.TemporaryDirectory() as temp:
            files = [Path(temp) / name for name in ('one tone.wav', 'two.wav')]
            for path in files:
                subprocess.run([EXE, '--opl-test', path], cwd=temp, check=True, timeout=30)
            self.assertEqual(files[0].read_bytes(), files[1].read_bytes())
            with wave.open(str(files[0]), 'rb') as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()),
                                 (2, 2, 48000, 48000))
                samples = struct.unpack('<96000h', wav.readframes(48000))
            left = samples[::2]
            self.assertEqual(left, samples[1::2])
            self.assertFalse(any(left[:11000] + left[37000:]))
            self.assertGreater(max(left), 100)
            central = left[14400:33600]
            crossings = sum(a < 0 <= b for a, b in zip(central, central[1:]))
            self.assertAlmostEqual(crossings / 0.4, 440.0, delta=2.5)


if __name__ == '__main__':
    unittest.main()
