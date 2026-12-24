"""Exercise the actual no-CD music path with entirely invented HMP and BNK members."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave

import s1_frontend
from test_installation import make_cd
from test_s1_frontend import make_extraction

EXE = Path(os.environ.get('TSE_INSTALL_TEST_EXE', '')).resolve()


def bank(drum=False):
    count = 80
    stored = count - int(drum)
    data = bytearray(struct.pack('<2x6sHHII8x', b'ADLIB-', stored, stored, 28, 28 + 12 * count))
    for i in range(count):
        data += struct.pack('<HB9s', i, 57 if drum else 1, b'invented')
    for i in range(count):
        patch = bytearray(30)
        patch[10] = 63  # silent modulator
        patch[14] = 1
        patch[16] = 2 if i == 3 else 1
        patch[18] = patch[22] = 15
        patch[20] = 1
        patch[23] = 10
        data += patch
    return data


def event(ticks, *payload):
    delta = bytearray()
    while ticks > 127:
        delta.append(ticks & 127)
        ticks >>= 7
    return delta + bytes([ticks | 128, *payload])


def song(*tracks):
    data = bytearray(0x388)
    data[:14] = b'HMIMIDIP013195'
    struct.pack_into('<I', data, 0x30, len(tracks))
    struct.pack_into('<I', data, 0x38, 192)
    for i, track in enumerate(tracks):
        data += struct.pack('<III', i, len(track) + 12, 0) + track
    struct.pack_into('<I', data, 0x20, len(data))
    return data + bytes(len(tracks))


def note(channel=0, key=69, program=0):
    return (event(0, 0xc0 + channel, program) + event(0, 0x90 + channel, key, 100)
            + event(144, 0x80 + channel, key, 0) + event(48, 0xff, 47, 0))


@unittest.skipUnless(os.name == 'nt' and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to the native build')
class FmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix='synthetic music ')
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.exe = cls.root / 'bin/tse.exe'
        cls.exe.parent.mkdir()
        shutil.copyfile(EXE, cls.exe)  # isolate default CD discovery from a developer checkout
        raw = make_extraction(cls.root / 'raw')
        with (raw / 'GEN/MENU.DTR').open('ab') as stream:
            stream.write(b'CD_TRACKS\r\nd2 d3 d1 d4 d5 d6 d7 d8\r\nEND_LIST\r\n')
        tracks = [
            song(note(program=3)), song(note()), song(note(9, 40)),
            song(note(), note(key=69), *(note(key=key) for key in range(50, 60))),
            song(event(0, 0x90, 60, 90) + event(2, 0xff, 47, 0)),
            song(note()[:-1]), song(note(program=111)), song(*(note(key=k) for k in range(19))),
        ]
        for n, data in enumerate(tracks, 1):
            (raw / f'MUSIC/MUSIC{n}.HMP').write_bytes(data)
        (raw / 'MUSIC/MELODIC.BNK').write_bytes(bank())
        (raw / 'MUSIC/DRUM.BNK').write_bytes(bank(True))
        cls.pack = cls.root / 'pack'
        s1_frontend.generate(raw, cls.pack, cpu=True)
        cls.cue = make_cd(cls.root / 'cd')

    @contextlib.contextmanager
    def member(self, name, data):
        # Keep the synthetic manifest consistent so the music decoder sees the test input.
        path = self.pack / name
        index = self.pack / s1_frontend.MANIFEST
        saved, manifest = path.read_bytes(), index.read_bytes()
        document = json.loads(manifest)
        row = next(r for r in document['files'] if r['path'] == name)
        row.update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
        try:
            path.write_bytes(data)
            index.write_text(json.dumps(document), encoding='utf-8')
            yield
        finally:
            path.write_bytes(saved)
            index.write_bytes(manifest)

    def check_run(self, slot, *args, ok=True, mode='--fm-test'):
        wav = self.root / (self._testMethodName + slot + '.wav')
        result = subprocess.run([self.exe, '--s1-front', self.pack / s1_frontend.MANIFEST,
                                 '--music-slot', slot, mode, wav, *args], cwd=self.root,
                                capture_output=True, text=True, timeout=30)
        log = result.stdout + result.stderr
        self.assertEqual(result.returncode == 0, ok, log)
        if not ok:
            self.assertFalse(wav.exists())
            return log, ()
        with wave.open(str(wav), 'rb') as audio:
            self.assertEqual((audio.getframerate(), audio.getnchannels(), audio.getsampwidth()), (48000, 2, 2))
            samples = struct.unpack('<%dh' % (2 * audio.getnframes()), audio.readframes(audio.getnframes()))
        return log, samples[::2]

    def test_order_melodic_patch_and_drum_pitch(self):
        for slot, hz in [('title', 440), ('menu', 220), ('map1', 880)]:
            with self.subTest(slot=slot):
                log, samples = self.check_run(slot)
                self.assertIn('identical second loop', log)
                self.assertEqual(len(samples), 48000)
                self.assertEqual((samples[0], samples[-1]), (0, 0))
                self.assertLess(max(map(abs, samples)), 32767)
                active = samples[4800:28800]
                up = sum(a < 0 <= b for a, b in zip(active, active[1:]))
                self.assertAlmostEqual(up * 2, hz, delta=3)
                self.assertFalse(any(samples[44000:]))

    def test_merged_tracks_duplicate_keys_and_second_bank(self):
        log, _ = self.check_run('map2')
        self.assertIn('12 notes, 12 releases, 12 voices', log)

    def test_controls_during_a_note_and_zero_velocity_release(self):
        data = song(event(0, 0x90, 69, 100) + event(48, 0xb0, 10, 127)
                    + event(48, 0xb0, 10, 0) + event(0, 0xe0, 0, 96)
                    + event(72, 0x90, 69, 0) + event(24, 0xff, 47, 0))
        with self.member('music/MUSIC2.HMP', data):
            log, left = self.check_run('title')
            self.assertIn('1 notes, 1 releases, 1 voices', log)
            self.assertTrue(any(left[:10000]))
            self.assertFalse(any(left[12100:23900]))
            active = left[25000:37000]
            self.assertAlmostEqual(4 * sum(a < 0 <= b for a, b in zip(active, active[1:])), 466, delta=4)

    def test_malformed_order_never_becomes_a_song_filename(self):
        data = (self.pack / 'tables/MENU.DTR').read_bytes().replace(b'd2 d3', b'd2 d../3')
        with self.member('tables/MENU.DTR', data):
            log, _ = self.check_run('title', ok=False)
            self.assertIn('invalid FM song order', log)

    def test_rejects_bad_scores_without_changing_slots(self):
        for slot in ('map3', 'map4', 'map5', 'map6'):
            with self.subTest(slot=slot):
                self.check_run(slot, ok=False)

    def test_cd_precedence_override_and_disabled_sources(self):
        for slot, args in [('title', ('--music-cue', self.cue)), ('menu', ('--music-cue', 'absent.cue')),
                           ('map1', ('--music', 'off')), ('map2', ('--music', 'new')),
                           ('map2', ('--music-dir', 'unused'))]:
            with self.subTest(slot=slot):
                self.check_run(slot, *args, ok=False)
        log, _ = self.check_run('map4', '--music-cue', self.cue, '--music-test-seconds', '1',
                                '--music-crossfade', '0', mode='--music-test')
        self.assertIn('original CD tracks', log)

    def test_normal_mix_uses_fm_without_cd(self):
        log, samples = self.check_run('menu', '--music-test-seconds', '2', mode='--music-test')
        self.assertIn('FM from local HMP', log)
        self.assertTrue(any(samples[:24000]))
        self.assertTrue(any(samples[48000:72000]))

    def test_bank_extent_is_checked(self):
        bad = bytearray(bank(True))
        struct.pack_into('<I', bad, 16, 0xfffffff0)
        with self.member('music/DRUM.BNK', bad):
            log, _ = self.check_run('menu', ok=False)
            self.assertIn('invalid HMI instrument bank', log)
