"""Invented S2 media. No game files, installed engine or display required."""
import json
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

from s2 import s2_media as media
from test_safe_scrdat import archive


def dat(names):
    return archive((name.lower(), b'X', 1, 0) for name in names)


def installation():
    return {path: dat(names or ('INVENTED.RAW',)) for path, names in media.REQUIRED.items()}


def both(value, width=4):
    return value.to_bytes(width, 'little') + value.to_bytes(width, 'big')


def record(name, sector, length, folder=False):
    r = bytearray((34 + len(name)) & ~1)
    r[0] = len(r)
    r[2:10] = both(sector)
    r[10:18] = both(length)
    r[25] = 2 if folder else 0
    r[28:32] = both(1, 2)
    r[32] = len(name)
    r[33:33+len(name)] = name
    return r


def iso():
    """An ISO 9660 volume with files small enough to fit in one sector each."""
    data = installation()
    sectors = [bytearray(2048) for _ in range(24 + len(data))]
    volume = sectors[16]
    volume[:7] = b'\x01CD001\x01'
    volume[80:88] = both(len(sectors))
    volume[128:132] = both(2048, 2)
    volume[156:190] = record(b'\0', 20, 2048, True)
    folders = {'DATA': 21, 'GFX': 22}
    root = b''.join(record(k.lower().encode(), v, 2048 if k == 'DATA' else 4096, True)
                    for k, v in folders.items())
    sectors[20][:len(root)] = root
    positions = {key: 0 for key in folders}
    for i, (path, contents) in enumerate(data.items(), 24):
        parent, name = path.split('/')
        sectors[i][:len(contents)] = contents
        entry = record(name.encode() + b';1', i, len(contents))
        if positions[parent] + len(entry) > 2048:
            folders[parent] += 1
            positions[parent] = 0
        pos = positions[parent]
        sectors[folders[parent]][pos:pos+len(entry)] = entry
        positions[parent] += len(entry)
    return b''.join(sectors)


def mode1(data):
    header = b'\0' + b'\xff' * 10 + b'\0' * 4 + b'\1'
    return b''.join(header + data[i:i+2048] + bytes(288) for i in range(0, len(data), 2048))


CUE = 'FILE "blue.BIN" BINARY\n TRACK 01 MODE1/2352\n INDEX 01 00:00:00\n'


class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def pack(self, files):
        path = self.root / 'media.zip'
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            for name, value in files.items():
                z.writestr(name, value)
        return path

    def test_nested_read_only_installation(self):
        for name, data in installation().items():
            path = self.root / 'outer' / 'inner' / name.lower()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(stat.S_IREAD)
            self.addCleanup(path.chmod, stat.S_IREAD | stat.S_IWRITE)
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result = media.probe(self.root)
        self.assertEqual(result.status, 'ok')
        self.assertEqual(result.selected, media.Candidate('outer/inner', 'missing'))
        self.assertIn('Continue without CD music', result.message)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_multiple_candidates_are_never_silently_selected(self):
        records = {prefix + '/' + name: data for prefix in ('Zed', 'alpha')
                   for name, data in installation().items()}
        path = self.pack(records)
        result = media.probe(path)
        self.assertEqual(result.status, 'choose')
        self.assertIsNone(result.selected)
        self.assertEqual([x.root for x in result.choices], ['alpha', 'Zed'])
        self.assertEqual(media.probe(path, 'ALPHA').selected.root, 'alpha')
        self.assertEqual(media.probe(path, '../alpha').status, 'bad-choice')
        self.assertEqual(media.probe(self.pack(dict(reversed(records.items())))), result)

    def test_selected_catalog_reads_are_bounded(self):
        source = self.pack({'Sub/Install/' + name: data for name, data in installation().items()})
        with media.open_media(source) as (files, disc_audio):
            self.assertIsNone(disc_audio)
            match = media.identify(files, select='sub/install', disc_audio=disc_audio)
            self.assertEqual(match.status, 'ok')
            entry = files[match.selected.root.casefold() + '/data/game.dat']
            self.assertEqual(entry.name, 'Sub/Install/DATA/GAME.DAT')
            with self.assertRaises(ValueError):
                media.read_entry(entry, entry.size - 1)
            self.assertEqual(media.read_entry(entry, entry.size), dat(('CARS.DTR', 'MISC.DTR')))

    def test_wrong_game_and_mixed_roots(self):
        other = {'DATA/GAME.DAT': dat(('MENU.DTR',)), 'GFX/MAP11.DAT': dat(('OTHER.TXT',))}
        self.assertEqual(media.probe(self.pack(other)).status, 'wrong-game')
        split = {('a/' if name.startswith('DATA') else 'b/') + name: value
                 for name, value in installation().items()}
        self.assertEqual(media.probe(self.pack(split)).status, 'invalid-data')

    def test_damaged_and_missing_archives(self):
        for value in (None, b'short', dat(('OTHER.TXT',)), dat(('CARS.DTR', 'CARS.DTR'))):
            with self.subTest(value=value):
                files = installation()
                del files['DATA/GAME.DAT']
                if value:
                    files['DATA/GAME.DAT'] = value
                result = media.probe(self.pack(files))
                self.assertEqual(result.status, 'invalid-data')
                self.assertIn('DATA/GAME.DAT', result.message)
                self.assertNotIn(str(self.root), str(result))

    def test_unsafe_zip_even_when_install_is_valid(self):
        for name in ('../outside', '/root', 'a\\..\\x', 'D:/data', 'a/b:c', 'con.txt',
                     'bad./x', 'a//file', 'DATA/game.dat', 'data/X', 'GFX'):
            with self.subTest(name=name):
                path = self.pack({**installation(), name: b'x'})
                self.assertEqual(media.probe(path).status, 'unsafe-path')
        link = zipfile.ZipInfo('link')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.assertEqual(media.probe(self.pack({link: b'target'})).status, 'unsafe-path')

    def test_missing_and_damaged_sources(self):
        path = self.root / 'invalid.zip'
        self.assertEqual(media.probe(path).status, 'unreadable')
        path.write_bytes(b'PK\x03\x04invalid')
        self.assertEqual(media.probe(path).status, 'invalid-data')
        self.assertEqual(media.probe(self.root / 'unknown.img').status, 'unsupported')

    def test_limit_and_crc_errors_are_recoverable(self):
        source = self.pack(installation())
        with mock.patch.object(media, 'MAX_ENTRIES', 8):
            self.assertEqual(media.probe(source).status, 'invalid-data')
        with mock.patch.object(media, 'MAX_DAT', 8):
            self.assertEqual(media.probe(source).status, 'invalid-data')
        with mock.patch.object(media, 'MAX_SOURCE', 8):
            self.assertEqual(media.probe(source).status, 'invalid-data')
        damaged = bytearray(source.read_bytes())
        damaged[damaged.index(b'PK\x01\x02') + 16] ^= 1
        source.write_bytes(damaged)
        self.assertEqual(media.probe(source).status, 'invalid-data')

    def test_zip_cd_index_and_separate_audio_errors(self):
        files = {'pack/install/' + k: v for k, v in installation().items()}
        cue = CUE + ' TRACK 02 AUDIO\n PREGAP 00:02:00\n INDEX 01 00:01:00\n'
        files['pack/CD/blue.cue'] = cue
        self.assertEqual(media.probe(self.pack(files)).selected.audio, 'missing')
        files['pack/CD/Blue.bin'] = b'X' * 2352
        self.assertEqual(media.probe(self.pack(files)).selected.audio, 'invalid')
        files['pack/CD/Blue.bin'] *= 76
        self.assertEqual(media.probe(self.pack(files)).selected.audio, 'indexed')
        files['pack/CD/blue.cue'] = cue.replace('blue.BIN', '../blue.BIN')
        self.assertEqual(media.probe(self.pack(files)).status, 'unsafe-path')

    def test_iso_and_raw_disc(self):
        data = iso()
        path = self.root / 'disc.iso'
        path.write_bytes(data)
        self.assertEqual(media.probe(path).selected, media.Candidate('.', 'missing'))
        raw = self.root / 'BLUE.bin'
        raw.write_bytes(mode1(data))
        cue = self.root / 'blue.CUE'
        cue.write_text(CUE, encoding='ascii')
        self.assertEqual(media.probe(raw), media.probe(path))
        audio = len(data) // 2048
        with raw.open('ab') as stream:
            stream.write(b'X' * 2352)
        cue.write_text(CUE + f' TRACK 02 AUDIO\n INDEX 01 00:{audio//75:02}:{audio%75:02}\n')
        self.assertEqual(media.probe(cue).selected.audio, 'indexed')
        self.assertEqual(media.probe(raw), media.probe(cue))

    def test_cue_safety_and_corruption(self):
        cue = self.root / 'blue.cue'
        raw = self.root / 'blue.bin'
        raw.write_bytes(mode1(iso()))
        for bad in ('../blue.bin', 'x\\blue.bin', 'd:blue.bin'):
            cue.write_text(CUE.replace('blue.BIN', bad))
            self.assertEqual(media.probe(cue).status, 'unsafe-path')
        for bad in (CUE.replace('MODE1', 'MODE2'), CUE.replace('00:00:00', '00:00:75'),
                    CUE + 'TRACK 02 AUDIO\n', CUE + 'TRACK 02 AUDIO\n INDEX 01 01:00:00\n'):
            cue.write_text(bad)
            self.assertEqual(media.probe(cue).status, 'invalid-data')
        cue.write_text(CUE)
        raw.write_bytes(b'X' * raw.stat().st_size)
        self.assertEqual(media.probe(cue).status, 'invalid-data')

    def test_iso_bounds_cycle_and_unsafe_record(self):
        path = self.root / 'bad.iso'
        for offset, value, status in (
                (16*2048, b'!', 'invalid-data'),
                (16*2048+82, b'\xff', 'invalid-data'),
                (20*2048, b'\x10', 'invalid-data'),
                (20*2048+2, both(20), 'invalid-data'),
                (20*2048+2, both(100000), 'invalid-data'),
                (20*2048+33, b'../a', 'unsafe-path')):
            with self.subTest(offset=offset):
                image = bytearray(iso())
                image[offset:offset+len(value)] = value
                path.write_bytes(image)
                self.assertEqual(media.probe(path).status, status)

    def test_cli_json_uses_only_relative_choices(self):
        source = self.pack(installation())
        process = subprocess.run([sys.executable, '-B', '-I', media.__file__, str(source), '--select', '.'],
                                 capture_output=True, text=True, timeout=15)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout)['selected']['root'], '.')
        self.assertNotIn(str(self.root), process.stdout)


if __name__ == '__main__':
    unittest.main()
