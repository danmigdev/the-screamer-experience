"""The original S1 menu sounds on the user's generated content (S1-072 increment 3b).

The native runtime's --s1-sound-test plays every menu action's cue (the pack's MENU1-9 samples, MENU.DTR's SOUND_FX
table) through the music player's offline mix over the menu song (CD track 03 of the user's image when it is found from
the repository, else a synthetic stand-in), writes the mix to a WAV and checks it: each sounding action is heard over the
music (louder than -40 dBFS), the silent one adds nothing, each effect sits at its row's pan (the user's rows are
centred), nothing clips and the song goes on under them. The test checks the run and the WAV from the outside too.

The generated content is the user's own and stays local: set TSE_S1_CONTENT to a content folder holding
frontend/S1_frontend.json (the local generation's output), and TSE_INSTALL_TEST_EXE to the candidate tse.exe. TSE_S1_MUSIC_CUE optionally points to the user's CUE when running from a separate checkout.
"""
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest

EXE = Path(os.environ['TSE_INSTALL_TEST_EXE']).resolve() if os.environ.get('TSE_INSTALL_TEST_EXE') else None
CONTENT = Path(os.environ['TSE_S1_CONTENT']).resolve() if os.environ.get('TSE_S1_CONTENT') else None
REPO = Path(__file__).resolve().parent.parent
MANIFEST = CONTENT/'frontend/S1_frontend.json' if CONTENT else None


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file() and MANIFEST and MANIFEST.is_file(),
                     'Set TSE_INSTALL_TEST_EXE and TSE_S1_CONTENT (generated content with the front-end pack)')
class MenuSoundRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='tse-s1-sound-test-')
        cls.wav = Path(cls.temp.name)/'sounds.wav'
        args = [str(EXE), '--s1-sound-test', str(cls.wav), '--s1-front', str(MANIFEST)]
        if os.environ.get('TSE_S1_MUSIC_CUE'):
            args.extend(('--music-cue', os.environ['TSE_S1_MUSIC_CUE']))
        cls.proc = subprocess.run(args, cwd=REPO,
                                  capture_output=True, text=True, timeout=600,
                                  creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
        cls.text = cls.proc.stdout + cls.proc.stderr

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_every_check_passes(self):
        self.assertEqual(self.proc.returncode, 0, self.text[-4000:])
        self.assertRegex(self.text, r'S1 sound test .* \d+ checks, 0 failed')

    def test_each_action_plays_its_measured_sample(self):
        want = {'page': 1, 'line': 2, 'value': 3, 'leave': 4, 'record-row': 5, 'name-position': 6, 'name-letter': 0,
                'pick': 7, 'cheat': 9}
        for name, sample in want.items():
            m = re.search(r'S1 sound test: %s +MENU(\d) .*effect +(-?[\d.]+) dBFS over the music.s +(-?[\d.]+) dBFS' % name,
                          self.text)
            self.assertIsNotNone(m, name)
            self.assertEqual(int(m.group(1)), sample, name)
            if sample:
                self.assertGreater(float(m.group(2)), -40.0, name)

    def test_the_mix_is_written_and_within_full_scale(self):
        data = self.wav.read_bytes()
        self.assertEqual(data[:4], b'RIFF')
        channels, rate = struct.unpack_from('<HI', data, 22)
        self.assertEqual((channels, rate), (2, 48000))
        self.assertGreater((len(data) - 44) // 4, 48000 * 10, 'every cue in turn: more than 10 s')
        # The effects add no flat top to the music's own (the run's comparison with the song alone).
        self.assertRegex(self.text, r'peak 0\.\d+|peak 1\.0000')
        self.assertRegex(self.text, r'flat tops added 0')


if __name__ == '__main__':
    unittest.main()
