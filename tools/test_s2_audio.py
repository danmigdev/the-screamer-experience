"""Synthetic S2 audio metadata checks. No recordings, devices or playback."""
import contextlib
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import zipfile

from s2 import s2_audio as sound, s2_media as media
from test_safe_scrdat import archive, codes9


def stored(name, data, text=False):
    return name, data, len(data), int(text)


def compressed(name, text):
    return name, codes9([256, *text, 257]), len(text), 3


def game(order=b'd3 d2 d2 d3 d2 d2 d2'):
    return archive([stored('CARS.DTR', b'fixture', True),
                    compressed('MISC.DTR', b'CD_TRACKS\n' + order + b'\nEND_LIST\n')])


def reference(number):
    return f'sping{number}.raw x{number:x} x0 x-1 x1f\nd16000 d8 d0 d0\n'.encode()


def bank(*, change=None, omit=None, broken_size=False, extra=()):
    entries = []
    for number in range(8):
        if omit != number:
            # A short invented square pulse for size accounting, plus a silent sample.
            raw = b'\x80' * 24 if number == 0 else (b'\x40' * 3 + b'\xc0' * 3) * 4
            entries.append(stored(f'PING{number}.RAW', raw))
    entries.extend(extra)
    for name in sound.TABLES:
        rows = b''.join(reference(i) for i in range(8 if name == 'GAME.DTR' else 1))
        data = b'SOUND_DATA\n* invented fields\n' + rows + b'END_LIST\n'
        if change and name == 'GAME.DTR':
            data = data.replace(*change)
        if name == 'MENU.DTR':
            item = compressed(name, data)
            if broken_size:
                item = name, item[1], item[2] + 1, 3
        else:
            item = stored(name, data, True)
        entries.append(item)
    return archive(entries)


CUE = (b'FILE "INVENTED.bin" BINARY\n TRACK 01 MODE1/2352\n INDEX 01 00:00:00\n'
       b' TRACK 02 AUDIO\n PREGAP 00:02:00\n INDEX 01 00:01:00\n'
       b' TRACK 03 AUDIO\n INDEX 01 00:02:00\n')


class CueMetadataTests(unittest.TestCase):
    def report(self, source, standalone, cue=CUE, order=None, sectors=160):
        # Stand in for intake's data verification. Only CUE text can be read here.
        def deny():
            self.fail('unexpected image or sample read')

        files = {
            'cd/disc.cue': media.Entry('CD/Disc.cue', len(cue), lambda: cue),
            'cd/invented.bin': media.Entry('CD/Invented.bin', 160 * 2352, deny),
            'data/sound.dat': media.Entry('DATA/SOUND.DAT', 1, deny),
            'data/game.dat': media.Entry('DATA/GAME.DAT', 1, deny),
        }
        selected = media.Candidate('.', standalone or media._audio(files, ''))
        read = media.read_entry

        def metadata(entry, limit):
            if entry.name.endswith('.DAT'):
                return mock.sentinel.table
            return read(entry, limit)

        opened = False

        @contextlib.contextmanager
        def intake(path):
            nonlocal opened
            opened = True
            yield files, standalone

        def descriptor(path):
            if path.suffix.casefold() == '.bin':
                self.assertEqual(path.name.casefold(), 'invented.bin')
                return media.Entry(path.name, (sectors if opened else 160) * 2352, deny)
            data = cue if opened else CUE
            if standalone == 'missing':
                data = data.split(b' TRACK 02')[0]
            return media.Entry(path.name, len(data), lambda: data)

        with mock.patch.object(media, 'open_media', intake), mock.patch.object(media, '_local') as local, \
                mock.patch.object(media, 'identify', return_value=media.Result('ok', '', selected=selected)), \
                mock.patch.object(media, '_file', side_effect=descriptor), \
                mock.patch.object(media, '_sibling', side_effect=lambda path, name: Path(name)), \
                mock.patch.object(media, 'read_entry', side_effect=metadata), \
                mock.patch.object(sound, 'sound_bank', return_value={'verified': True}), \
                mock.patch.object(sound, 'disc_order', return_value=order or [2] * 7):
            local.return_value.is_dir.return_value = False
            result = sound.inventory(source)
        self.assertEqual(result['bank'], {'verified': True})
        return result['disc']

    def test_inventory_separates_data_track_and_index_from_playback(self):
        for source, standalone, status in (
            ('fixture.zip', None, 'indexed'), ('folder', None, 'indexed'),
            ('disc.iso', 'missing', 'missing'), ('disc.cue', 'missing', 'missing'),
            ('disc.cue', 'indexed', 'indexed'), ('invented.bin', 'indexed', 'indexed'),
        ):
            with self.subTest(source=source, standalone=standalone):
                result = self.report(source, standalone)
                self.assertEqual(result['status'], status)
                self.assertEqual(result['slots'], [2 if status == 'indexed' else None] * 7)
                self.assertEqual(result['data_track_checked'], standalone is not None)
                self.assertEqual(result['index_validated'], status == 'indexed')
                self.assertEqual(result['format_source'], 'cd-da-standard')
                self.assertIs(result['playback_verified'], False)

    def test_incomplete_or_damaged_indexes_never_verify_playback(self):
        partial = self.report('fixture.zip', None, order=[2] * 6 + [4])
        self.assertEqual(partial['status'], 'missing-tracks')
        self.assertEqual(partial['slots'], [2] * 6 + [None])
        self.assertTrue(partial['index_validated'])
        self.assertFalse(partial['data_track_checked'] or partial['playback_verified'])
        failed = self.report('disc.cue', 'indexed', CUE.replace(b'INDEX 01', b'INDEX 00'))
        self.assertEqual(failed['status'], 'invalid')
        self.assertEqual(failed['slots'], [None] * 7)
        self.assertTrue(failed['data_track_checked'])
        self.assertFalse(failed['index_validated'] or failed['playback_verified'])

    def test_changed_standalone_metadata_cannot_assign_slots_after_intake(self):
        for cue, sectors in ((CUE.replace(b'INVENTED.bin', b'REPLACED.bin'), 160),
                             (CUE.replace(b'00:01:00', b'00:01:01'), 160), (CUE, 161)):
            for source in ('disc.cue', 'invented.bin'):
                with self.subTest(source=source, sectors=sectors):
                    result = self.report(source, 'indexed', cue, sectors=sectors)
                    self.assertEqual(result['status'], 'invalid')
                    self.assertEqual(result['slots'], [None] * 7)
                    self.assertEqual(result['tracks'], [])
                    self.assertFalse(result['index_validated'] or result['playback_verified'])

    def test_data_only_standalone_rechecks_sheet_and_size(self):
        changed = CUE.replace(b' INDEX 01', b' PREGAP 00:01:00\n INDEX 01', 1)
        for source in ('disc.cue', 'invented.bin'):
            for sheet, sectors in ((changed, 160), (CUE, 161)):
                with self.subTest(source=source, sectors=sectors):
                    result = self.report(source, 'missing', sheet, sectors=sectors)
                    self.assertEqual(result['status'], 'invalid')
                    self.assertEqual(result['slots'], [None] * 7)
                    self.assertTrue(result['data_track_checked'])
                    self.assertFalse(result['index_validated'] or result['playback_verified'])

    def test_data_only_standalone_checks_pregaps_after_real_intake(self):
        from test_s2_media import CUE as data_only, iso, mode1

        with tempfile.TemporaryDirectory() as root:
            cue, image = Path(root) / 'blue.cue', Path(root) / 'blue.bin'
            image.write_bytes(mode1(iso()))
            for gaps in range(3):
                cue.write_text(data_only.replace(' INDEX 01', ' PREGAP 00:01:00\n' * gaps + ' INDEX 01'),
                               encoding='ascii')
                for source in (cue, image):
                    with self.subTest(source=source.suffix, gaps=gaps), \
                            mock.patch.object(sound, 'sound_bank', return_value={'verified': True}), \
                            mock.patch.object(sound, 'disc_order', return_value=[2] * 7), \
                            mock.patch('sys.argv', ['s2_audio.py', str(source)]), \
                            contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(sound.main(), int(gaps == 2))
                        report = json.loads(out.getvalue())
                        self.assertEqual(report['bank'], {'verified': True})
                        disc = report['disc']
                        self.assertEqual(disc['status'], 'invalid' if gaps == 2 else 'missing')
                        self.assertEqual(disc['slots'], [None] * 7)
                        self.assertTrue(disc['data_track_checked'])
                        self.assertFalse(disc['index_validated'] or disc['playback_verified'])

    def test_first_eligible_sector_and_virtual_gaps(self):
        cue = CUE.replace(b'00:01:00', b'00:00:17').replace(
            b'TRACK 03 AUDIO\n INDEX 01 00:02:00', b'TRACK 03 AUDIO\n PREGAP 00:00:03\n INDEX 01 00:00:18')
        result = sound.disc_index([3, 2, 4], cue.lower(), 19 * 2352)
        self.assertEqual(result['tracks'], [dict(number=2, first_sector=17, sectors=1),
                                            dict(number=3, first_sector=18, sectors=1)])
        self.assertEqual(result['slots'], [3, 2, None])
        self.assertEqual(result['status'], 'missing-tracks')
        for start in range(17):
            with self.subTest(start=start), self.assertRaises(ValueError):
                sound.disc_index([2], cue.replace(b'00:00:17', f'00:00:{start:02}'.encode()), 19 * 2352)

    def test_unsupported_layouts_and_indexes_have_no_audio_interval(self):
        for before, after in (
            (b'MODE1/2352', b'MODE1/2048'), (b'MODE1/2352', b'AUDIO'),
            (b'03 AUDIO', b'03 MODE1/2352'), (b'03 AUDIO', b'04 AUDIO'),
            (b'INDEX 01 00:00:00', b'INDEX 01 00:00:01'),
            (b'INDEX 01 00:01:00', b'INDEX 00 00:00:70\n INDEX 01 00:01:00'),
            (b'INDEX 01 00:01:00', b'INDEX 01 00:01:00\n INDEX 02 00:01:12'),
            (b'00:01:00', b'00:01:75'), (b'00:01:00', b'00:60:00'),
            (b'00:01:00', b'00:02:00'), (b'00:01:00', b'00:02:01'),
            (b'PREGAP', b'PREGAP 00:00:01\n REM intervening note\n pregap'),
        ):
            with self.subTest(after=after), self.assertRaises(ValueError):
                sound.disc_index([2], CUE.replace(before, after), 160 * 2352)

    def test_mapper_observes_cue_and_image_size_limits(self):
        maximum = media.MAX_SOURCE // 2352 * 2352
        cue = CUE + b'REM ' + b'x' * (media.MAX_CUE - len(CUE) - 4)
        self.assertEqual(sound.disc_index([2], cue, maximum)['status'], 'indexed')
        for data, size in ((cue + b'x', maximum), (CUE, maximum + 2352), (CUE, 0), (CUE, -2352)):
            with self.subTest(length=len(data), size=size), self.assertRaises(ValueError):
                sound.disc_index([2], data, size)

    def test_optional_companions_are_metadata_only(self):
        def image(size):
            return media.Entry('CD/Invented.bin', size, lambda: self.fail('unexpected image read'))

        def cue(data):
            return media.Entry('CD/Disc.cue', len(data), lambda: data)

        present = {'cd/disc.cue': cue(CUE), 'cd/invented.bin': image(160 * 2352)}
        duplicate = CUE.replace(b'PREGAP', b'pregap 00:00:01\n PREGAP')
        for files, expected in (
            ({}, 'missing'), ({'cd/disc.cue': cue(CUE)}, 'missing'),
            ({**present, 'cd/other.cue': cue(CUE)}, 'ambiguous'),
            ({**present, 'cd/disc.cue': cue(CUE.split(b' TRACK 02')[0])}, 'missing'),
            ({**present, 'cd/disc.cue': cue(duplicate)}, 'invalid'),
            ({**present, 'cd/invented.bin': image((media.MAX_SOURCE // 2352 + 1) * 2352)}, 'invalid'),
            (present, 'indexed'),
        ):
            with self.subTest(expected=expected):
                result = sound._disc(None, files, '', None, media._audio(files, ''), [2, 3])
                self.assertEqual(result['status'], expected)
                self.assertEqual(result['slots'], [2, 3] if expected == 'indexed' else [None, None])
                if expected != 'indexed':
                    self.assertEqual(result['tracks'], [])

        for current, previous in ((present, 'missing'), ({'cd/disc.cue': cue(CUE)}, 'indexed')):
            result = sound._disc(None, current, '', None, previous, [2])
            self.assertEqual(result, dict(status='invalid', tracks=[], slots=[None]))

    def test_changed_index_cannot_redirect_a_selected_image(self):
        cue = media.Entry('sample.cue', len(CUE), lambda: CUE)
        with mock.patch.object(media, '_sibling', return_value=Path('sample.cue')) as sibling, \
                mock.patch.object(media, '_file', return_value=cue):
            result = sound._disc('sample.bin', {}, '', 'indexed', 'indexed', [2])
            self.assertEqual(result, dict(status='invalid', tracks=[], slots=[None]))
            sibling.assert_called_once_with(Path('sample.bin'), 'sample.cue')

    def test_damaged_reread_preserves_unassigned_slots(self):
        for failure in (ValueError(), OSError(), zipfile.BadZipFile()):
            with self.subTest(error=type(failure)), mock.patch.object(media, 'read_entry', side_effect=failure):
                result = sound._disc(None, {'cd/disc.cue': None}, '', None, 'indexed', [2, 2])
                self.assertEqual(result, dict(status='invalid', tracks=[], slots=[None, None]))

    def companion_command(self, first, second, size, *, directory_size=None):
        from test_s2_media import installation

        def deny():
            self.fail('unexpected image read')

        readings = iter([first, second])
        prefix = 'Suite/CD/'
        files = {
            'suite/cd/disc.cue': media.Entry(prefix + 'Disc.cue', len(first), lambda: next(readings)),
            'suite/cd/invented.bin': media.Entry(prefix + 'Invented.bin', size, deny),
            'suite/cd/replaced.bin': media.Entry(prefix + 'Replaced.bin', size, deny),
            'other/cd/disc.cue': media.Entry('Other/CD/Disc.cue', len(CUE), lambda: CUE),
            'other/cd/invented.bin': media.Entry('Other/CD/Invented.bin', size, deny),
        }
        for root in ('Other/Game/', 'Suite/Game/'):
            for name, data in installation().items():
                files[(root + name).casefold()] = media.Entry(root + name, len(data), lambda data=data: data)

        def descriptor(path):
            self.assertIsNotNone(directory_size)
            self.assertEqual(path, Path('invented-source') / prefix / 'Invented.bin')
            return media.Entry(path.name, directory_size, deny)

        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(media, 'open_media', return_value=contextlib.nullcontext((files, None))), \
                mock.patch.object(media, '_local') as local, mock.patch.object(media, '_file', descriptor), \
                mock.patch.object(sound, '_bank_entries', return_value=files), \
                mock.patch.object(sound, 'sound_bank', return_value={'verified': True}), \
                mock.patch.object(sound, 'disc_order', return_value=[2] * 7), \
                mock.patch('sys.argv', ['s2_audio.py', 'invented-source', '--select', 'Suite/Game']), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            local.return_value.is_dir.return_value = directory_size is not None
            code = sound.main()
        report = json.loads(stdout.getvalue())
        self.assertEqual(report['bank'], {'verified': True})
        self.assertNotIn('invented-source', stderr.getvalue())
        disc = report['disc']
        self.assertFalse(disc['data_track_checked'] or disc['playback_verified'])
        if disc['status'] != 'indexed':
            self.assertFalse(disc['index_validated'])
            self.assertEqual(disc['slots'], [None] * 7)
            self.assertFalse(disc['tracks'])
        else:
            self.assertTrue(disc['index_validated'])
            self.assertEqual(disc['slots'], [2] * 7)
        return code, disc['status']

    def test_command_keeps_bank_when_companion_changes_after_discovery(self):
        size = 160 * 2352
        for current in (None, size):
            for second in (CUE, CUE.replace(b'INDEX 01', b'INDEX 00'),
                           CUE.replace(b'00:01:00', b'00:01:01'), CUE.replace(b'INVENTED.bin', b'REPLACED.bin')):
                with self.subTest(directory=current is not None, cue=second):
                    result = self.companion_command(CUE, second, size, directory_size=current)
                    self.assertEqual(result, (0, 'indexed') if second == CUE else (1, 'invalid'))
        self.assertEqual(self.companion_command(CUE, CUE, size, directory_size=size + 2352), (1, 'invalid'))

    def test_present_data_only_companion_requires_a_complete_image_length(self):
        cue = CUE.split(b' TRACK 02')[0]
        self.assertEqual(self.companion_command(cue, cue, 17 * 2352), (0, 'missing'))
        for size in (1, 16 * 2352, 17 * 2352 - 1, media.MAX_SOURCE + 1):
            with self.subTest(size=size):
                self.assertEqual(self.companion_command(cue, cue, size), (1, 'invalid'))


class InventoryTests(unittest.TestCase):
    def test_reference_fields_and_engine_indices(self):
        result = sound.sound_bank(bank())
        self.assertEqual(result['raw_members'], 8)
        self.assertEqual(result['referenced_members'], 8)
        self.assertEqual(result['engine_references'], list(range(8)))
        self.assertEqual(result['tables']['MENU.DTR'][0], dict(
            id=0, member=0, bytes=24, rate_hz=16000, bits=8, channel_code=0, format_code=0,
            loop_length=0, loop_extent='zero', loop_count=-1, volume=31))
        self.assertEqual(len(result['tables']), 9)

    def test_ranges_reconcile_shared_and_unused_members_without_reading_samples(self):
        extra = [stored('UNUSED.RAW', b'\x80' * 5)]
        raw_end = 8 * 24 + 5

        class Guard(bytes):
            def __getitem__(self, key):
                first = key.indices(len(self))[0] if isinstance(key, slice) else key % len(self)
                if first < raw_end:
                    raise AssertionError('Attempted to read a sample')
                return super().__getitem__(key)

        result = sound.sound_bank(Guard(bank(extra=extra)))
        self.assertEqual((result['raw_members'], result['referenced_members']), (9, 8))
        spans = result['raw_ranges']
        self.assertEqual(len(spans), 9)
        self.assertEqual(spans[0], dict(member=0, first_byte=0, end_byte_exclusive=24,
                                        references=[dict(table=t, id=0) for t in sound.TABLES]))
        self.assertEqual(spans[8], dict(member=8, first_byte=192, end_byte_exclusive=raw_end,
                                        references=[]))
        self.assertEqual(spans[7]['references'], [dict(table='GAME.DTR', id=7)])

    def test_loop_extent_is_relative_to_member_size_and_independent_of_count(self):
        for token, extent in ((b'x0', 'zero'), (b'x17', 'partial'), (b'x18', 'full')):
            with self.subTest(token=token):
                data = bank(change=(b'x0 x-1', token + b' x0'))
                row = sound.sound_bank(data)['tables']['GAME.DTR'][0]
                self.assertEqual((row['loop_extent'], row['loop_count']), (extent, 0))

    def test_unresolved_reference_reports_only_known_table_and_row(self):
        # Latin-1 sharp s uppercases to two ASCII letters.
        extra = [stored('FLSS.RAW', b'\x80')]
        alias = bank(change=(b'sping4.raw', b'sfl\xdf.raw'), extra=extra)
        for data in (alias, bank(omit=4)):
            with self.assertRaisesRegex(ValueError, r'^Unresolved RAW reference in GAME\.DTR row 5$'):
                sound.sound_bank(data)
        stderr = io.StringIO()
        with mock.patch.object(sound, 'inventory', lambda *args: sound.sound_bank(alias)), \
                mock.patch('sys.argv', ['s2_audio.py', 'private-source']), contextlib.redirect_stderr(stderr):
            self.assertEqual(sound.main(), 1)
        self.assertEqual(stderr.getvalue(), 'Unresolved RAW reference in GAME.DTR row 5\n')

    def test_corrupt_lengths_and_missing_references(self):
        for data in (bank()[:-1], bank(omit=4), bank(broken_size=True)):
            with self.assertRaises(ValueError):
                sound.sound_bank(data)

    def test_compressed_table_length_must_cover_all_decoded_codes(self):
        # A complete list fits exactly. One more literal starts a new code.
        original = compressed

        def short(name, text):
            entry, packed, size, flags = original(name, text + b'X')
            return entry, packed, size - 1, flags

        with mock.patch(__name__ + '.compressed', short):
            for inspect, data in ((sound.sound_bank, bank()), (sound.disc_order, game())):
                with self.subTest(inspect=inspect.__name__), self.assertRaises(ValueError):
                    inspect(data)

    def test_rejects_misdeclared_and_overlapping_raw_ranges(self):
        original = bank()
        start = len(original) - 4 - struct.unpack_from('<I', original, len(original) - 4)[0]
        # First RAW's offset, packed length, decoded length and flags.
        for field, value in ((0, 1), (0, start - 1), (1, 0), (1, 23), (2, 25), (3, 1), (3, 2)):
            data = bytearray(original)
            struct.pack_into('<I', data, start + 16 + 4 * field, value)
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                sound.sound_bank(data)

    def test_directory_inventory_skips_full_bank_reads_with_or_without_setup(self):
        from test_s2_media import installation

        files = installation()
        files['DATA/SOUND.DAT'] = bank()
        files['DATA/GAME.DAT'] = game()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'Suite'
            for name, data in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            regular = media._file

            def no_copy(path):
                entry = regular(path)
                if path.name in ('SOUND.DAT', 'GAME.DAT', 'SETUP.DAT'):
                    return media.Entry(entry.name, entry.size, lambda: self.fail('whole archive read'))
                return entry

            with mock.patch.object(media, '_file', no_copy):
                result = sound.inventory(temp)
                self.assertEqual(result['bank'], sound.sound_bank(files['DATA/SOUND.DAT']))
                self.assertEqual(result['disc_order'], sound.disc_order(files['DATA/GAME.DAT']))
                self.assertEqual(result['disc']['status'], 'missing')
                self.assertEqual(result['disc']['slots'], [None] * 7)
                self.assertEqual(result['setup_only'], {})
                setup = root / 'CONFIG/SETUP.DAT'
                setup.parent.mkdir()
                setup.write_bytes(archive([stored('TEST.BNK', b'opaque')]))
                self.assertEqual(sound.inventory(temp)['setup_only'], {'.BNK': 1})
                setup.write_bytes(b'broken')
                with self.assertRaises(ValueError):
                    sound.inventory(temp)

    def test_directory_view_is_read_only_bounded_and_closed_on_change(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            path = folder / 'DATA/GAME.DAT'
            path.parent.mkdir()
            path.write_bytes(game())
            with media.open_media(folder) as (files, _), contextlib.ExitStack() as views:
                entry = sound._bank_entries(folder, files, views)['data/game.dat']
                with self.assertRaises(ValueError):
                    media.read_entry(entry, entry.size - 1)
                data = media.read_entry(entry, entry.size)
                self.assertIs(data, media.read_entry(entry, entry.size))
                with self.assertRaises(TypeError):
                    data[0] = 0
            self.assertTrue(data.closed)
            with self.assertRaisesRegex(ValueError, 'changed during'):
                with sound._mapped_bank(path, entry.size) as data:
                    old = path.stat()
                    os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns + 5_000_000_000))
            self.assertTrue(data.closed)
            path.write_bytes(b'truncated')
            with self.assertRaisesRegex(ValueError, 'changed before'):
                with sound._mapped_bank(path, entry.size):
                    self.fail('unexpected mapping')

    def test_unsupported_format_and_invalid_loop(self):
        for old, new in ((b'd16000', b'd0'), (b'd8', b'd16'), (b'd0 d0', b'd1 d0'),
                         (b'x0 x-1', b'x19 x-1'), (b'x-1', b'x-2'), (b'x1f', b'xGG'),
                         (b'raw x1 ', b'raw x0 '), (b'END_LIST', b''),
                         (b'SOUND_DATA', b'SOUND_DATA\nSOUND_DATA'), (reference(7), b'')):
            with self.subTest(change=new), self.assertRaises(ValueError):
                sound.sound_bank(bank(change=(old, new)))

    def test_invalid_race_slots_never_target_data(self):
        for order in (b'd1 d2 d3 d2 d2 d2 d2', b'd2 d3', b'd100 d2 d3 d2 d2 d2 d2'):
            with self.assertRaises(ValueError):
                sound.disc_order(game(order))

    def test_indexes_exclude_data_and_do_not_add_pregap(self):
        result = sound.disc_index(sound.disc_order(game()), CUE, 160 * 2352)
        self.assertEqual(result['status'], 'indexed')
        self.assertEqual(result['tracks'], [dict(number=2, first_sector=75, sectors=75),
                                            dict(number=3, first_sector=150, sectors=10)])
        self.assertEqual(result['slots'], [3, 2, 2, 3, 2, 2, 2])

    def test_index_rejects_non_audio_references(self):
        for number in (0, 1, 100, 2.0, True):
            with self.subTest(number=number), self.assertRaises(ValueError):
                sound.disc_index([number], CUE, 160 * 2352)

    def test_sector_and_cue_bounds(self):
        for cue, size in ((CUE, 160*2352 - 1), (CUE, 150*2352),
                          (CUE, 160.0*2352),
                          (CUE.replace(b'00:01:00', b'00:00:10'), 160*2352),
                          (CUE.replace(b'00:02:00', b'00:01:00'), 160*2352),
                          (CUE.replace(b'03 AUDIO', b'03 MODE1/2352'), 160*2352),
                          (CUE.replace(b'INVENTED.bin', b'../other.bin'), 160*2352)):
            with self.assertRaises(ValueError):
                sound.disc_index([2], cue, size)

    def test_missing_track_is_unavailable_without_substitution(self):
        result = sound.disc_index(iter([2, 4]), CUE, 160*2352)
        self.assertEqual(result['status'], 'missing-tracks')
        self.assertEqual(result['slots'], [2, None])
        self.assertEqual(sound.disc_index([2], CUE.split(b' TRACK 02')[0], 160*2352)['status'], 'missing')

    def test_zip_inventory_preserves_bank_and_distinguishes_optional_omissions(self):
        examples = ((CUE, 160 * 2352, 'indexed'),
                    (None, 0, 'missing'),
                    (CUE.split(b' TRACK 03')[0], 160 * 2352, 'missing-tracks'),
                    (CUE.replace(b'03 AUDIO', b'03 MODE1/2352'), 160 * 2352, 'invalid'),
                    (CUE, 160 * 2352 - 1, 'invalid'),
                    (CUE, 150 * 2352, 'invalid'),
                    (CUE.replace(b'00:01:00', b'00:00:10'), 160 * 2352, 'invalid'))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'source.zip'
            for cue, size, status in examples:
                with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                    for name, required in media.REQUIRED.items():
                        if name == 'DATA/GAME.DAT':
                            data = game()
                        elif name == 'DATA/SOUND.DAT':
                            data = bank()
                        else:
                            data = archive(stored(n, b'X') for n in required)
                        z.writestr('suite/data-root/' + name, data)
                    z.writestr('suite/data-root/CONFIG/SETUP.DAT',
                               archive([stored('SET.RAW', b'123'), stored('TEST.BNK', b'123')]))
                    if cue:
                        z.writestr('suite/cd/disc.cue', cue)
                        z.writestr('suite/cd/invented.bin', bytes(size))
                read = media.read_entry

                def guard(entry, limit):
                    self.assertFalse(entry.name.lower().endswith('.bin'))
                    return read(entry, limit)

                with self.subTest(status=status, size=size):
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with mock.patch.object(media, 'read_entry', guard), \
                            mock.patch('sys.argv', ['s2_audio.py', str(path)]), \
                            contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                        code = sound.main()
                    self.assertEqual(code, 1 if status == 'invalid' else 0)
                    result = json.loads(stdout.getvalue())
                    self.assertEqual(result['setup_only'], {'.RAW': 1, '.BNK': 1})
                    self.assertEqual(result['bank']['raw_members'], 8)
                    disc = result['disc']
                    self.assertEqual(disc['status'], status)
                    self.assertFalse(disc['data_track_checked'])
                    if status in ('invalid', 'missing'):
                        self.assertEqual(disc['slots'], [None] * 7)
                        self.assertEqual(disc['tracks'], [])
                    if status == 'missing-tracks':
                        self.assertEqual(disc['slots'], [None, 2, 2, None, 2, 2, 2])
                    self.assertNotIn(str(path), stdout.getvalue() + stderr.getvalue())


if __name__ == '__main__':
    unittest.main()
