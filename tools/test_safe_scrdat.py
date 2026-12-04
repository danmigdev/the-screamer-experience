"""Synthetic adversarial archive tests; no original game data is used."""
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lzw
import safe_scrdat as safe
import scrdat


def codes9(codes):
    bits = sum(code << (9*i) for i, code in enumerate(codes))
    return bits.to_bytes((9*len(codes)+7)//8, 'little')


def archive(entries, terminate=True):
    body, directory = bytearray(), bytearray()
    for name, packed, size, flags in entries:
        raw = name.encode('latin-1') if isinstance(name, str) else name
        encoded = bytes(b ^ 0x3A for b in raw.ljust(16, b'\0')[:16])
        directory += encoded + struct.pack('<4I', len(body), len(packed), size, flags)
        body += packed
    if terminate:
        directory += bytes([0x3A])*16 + bytes(16)
    return bytes(body+directory)+struct.pack('<I', len(directory))


class SafeArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tse-safe-dat-')
        self.root = Path(self.temp.name)
        self.source = self.root/'MAP1.DAT'
        self.target = self.root/'extracted'
        self.valid = archive([('PLAIN.TXT', b'hello', 5, 0),
                              ('PACKED.TXT', codes9([256, 119, 111, 114, 108, 100, 257]), 5, 3)])
        self.source.write_bytes(self.valid)

    def tearDown(self):
        self.temp.cleanup()

    def reject(self, data, **kwargs):
        self.source.write_bytes(data)
        with self.assertRaises((ValueError, OSError)):
            safe.extract(self.source, self.target, **kwargs)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.source.read_bytes(), data)

    def test_extracts_plain_and_compressed_without_changing_original(self):
        before = self.source.read_bytes()
        report = safe.extract(self.source, self.target)
        self.assertEqual((self.target/'PLAIN.TXT').read_bytes(), b'hello')
        self.assertEqual((self.target/'PACKED.TXT').read_bytes(), b'world')
        self.assertEqual(report['archive_sha256'], hashlib.sha256(before).hexdigest())
        self.assertEqual(len(report['members']), 2)
        self.assertEqual(self.source.read_bytes(), before)

    def test_legacy_extract_entry_uses_safe_boundary(self):
        self.assertEqual(scrdat.extract(str(self.source), str(self.target)), 2)
        with self.assertRaises(FileExistsError):
            scrdat.extract(str(self.source), str(self.target))

    def test_raw_mode_keeps_packed_payload_without_bypassing_paths(self):
        safe.extract(self.source, self.target, raw=True)
        self.assertEqual((self.target/'PACKED.TXT.raw').read_bytes(), codes9([256, 119, 111, 114, 108, 100, 257]))
        bad = archive([('../OUT', b'x', 1, 0)])
        with self.assertRaises(ValueError):
            safe.inspect(bad)

    def test_traversal_absolute_device_ads_and_ambiguous_names(self):
        for name in ('../OUT', '..\\OUT', '/OUT', 'C:OUT', '\\OUT', 'X/Y', 'X:Y', 'NUL',
                     'con.txt', 'LPT1.BIN', 'COM0', 'X.', 'X ', '.hidden', 'A?B', 'X~1.TXT', 'caf\xe9.txt'):
            with self.subTest(name=name):
                self.reject(archive([(name, b'x', 1, 0)]))
        self.assertFalse((self.root/'OUT').exists())

    def test_duplicate_and_case_alias_names(self):
        for second in ('A.TXT', 'a.txt'):
            with self.subTest(second=second):
                self.reject(archive([('A.TXT', b'x', 1, 0), (second, b'y', 1, 0)]))

    def test_missing_terminating_nul_is_rejected(self):
        self.reject(archive([(b'A'*16, b'x', 1, 0)]))

    def test_truncated_and_impossible_directory(self):
        for data in (b'x', b'abc', b'xxxx'+struct.pack('<I', 9999), b'xxxx'+struct.pack('<I', 31)):
            with self.subTest(data=data):
                self.reject(data)
        with self.assertRaises(ValueError):
            safe.inspect(b'')

    def test_directory_overlap_and_offset_out_of_range(self):
        for offset, packed in ((len(self.valid), 1), (0xFFFFFFFF, 1), (0, len(self.valid))):
            data = bytearray(self.valid)
            start = len(data)-4-struct.unpack_from('<I', data, len(data)-4)[0]
            struct.pack_into('<II', data, start+16, offset, packed)
            self.reject(bytes(data))

    def test_member_ranges_cannot_overlap(self):
        data = bytearray(self.valid)
        start = len(data)-4-struct.unpack_from('<I', data, len(data)-4)[0]
        struct.pack_into('<I', data, start+32+16, 1)
        self.reject(bytes(data))

    def test_plain_length_flags_and_empty_members_are_rejected(self):
        for size, flags in ((6, 0), (5, 4), (0, 0)):
            with self.subTest(size=size, flags=flags):
                self.reject(archive([('A', b'hello', size, flags)]))

    def test_nonempty_entry_after_terminator(self):
        first = archive([('A', b'x', 1, 0)])
        data = first[:-4] + archive([('B', b'y', 1, 0)], terminate=False)[1:-4] + struct.pack('<I', 96)
        self.reject(data)

    def test_limits_fail_before_decoder_or_output(self):
        for limits in (safe.Limits(archive_bytes=16), safe.Limits(member_bytes=4),
                       safe.Limits(total_bytes=9), safe.Limits(members=1)):
            with self.subTest(limits=limits), mock.patch.object(lzw, 'decode', side_effect=AssertionError('must not decode')):
                self.reject(self.valid, limits=limits)

    def test_invalid_compressed_stream_does_not_publish_partial_results(self):
        data = archive([('GOOD', b'first', 5, 0), ('BAD', codes9([256, 300]), 3, 2)])
        self.reject(data)
        failed = list(self.root.glob('.extracted.extract-*'))
        self.assertEqual(len(failed), 1)
        self.assertEqual((failed[0]/'GOOD').read_bytes(), b'first')
        self.assertTrue((failed[0]/'.failure.json').is_file())

    def test_decoded_short_stream_and_entry_overflow_fail(self):
        self.reject(archive([('SHORT', codes9([256, 65, 257]), 3, 2)]))
        self.reject(archive([('LONG', codes9([65, 258, 257]), 2, 2)]))
        self.assertEqual(lzw.decode(codes9([65, 258, 257]), 2), b'AA')

    def test_expected_archive_identity_is_required_when_selected(self):
        self.reject(self.valid, expected_sha256='0'*64)

    def test_existing_directory_and_files_are_never_replaced(self):
        self.target.mkdir()
        sentinel = self.target/'PLAIN.TXT'
        sentinel.write_bytes(b'User data.\n')
        with self.assertRaises(FileExistsError):
            safe.extract(self.source, self.target)
        self.assertEqual(sentinel.read_bytes(), b'User data.\n')

    def test_existing_empty_directory_is_not_adopted(self):
        self.target.mkdir()
        with self.assertRaises(FileExistsError):
            safe.extract(self.source, self.target)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_concurrent_output_creation_is_not_overwritten(self):
        publish = safe.publish_directory
        def competing(staging, target):
            target.mkdir()
            (target/'sentinel').write_bytes(b'Concurrent creator.\n')
            return publish(staging, target)
        with mock.patch.object(safe, 'publish_directory', side_effect=competing), self.assertRaises(FileExistsError):
            safe.extract(self.source, self.target)
        self.assertEqual((self.target/'sentinel').read_bytes(), b'Concurrent creator.\n')

    def test_publish_failure_retains_diagnostic_staging_only(self):
        with mock.patch.object(safe, 'publish_directory', side_effect=OSError('injected publish failure')):
            with self.assertRaises(OSError):
                safe.extract(self.source, self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse((self.root/'.extracted.lock').exists())

    def test_lock_prevents_concurrent_extraction(self):
        lock = self.root/'.extracted.lock'
        lock.write_text('Existing transaction.\n')
        with self.assertRaises(FileExistsError):
            safe.extract(self.source, self.target)
        self.assertEqual(lock.read_text(), 'Existing transaction.\n')

    def test_extract_all_rejects_archive_basename_collisions(self):
        source = self.root/'input'
        (source/'one').mkdir(parents=True); (source/'two').mkdir()
        (source/'one/MAP1.DAT').write_bytes(self.valid)
        (source/'two/map1.dat').write_bytes(self.valid)
        with self.assertRaises(ValueError):
            safe.extract_all(source, self.target)
        self.assertFalse(self.target.exists())

    def test_extract_all_is_transactional_and_never_skips_invalid_archives(self):
        source = self.root/'input'; source.mkdir()
        (source/'ONE.DAT').write_bytes(self.valid)
        (source/'TWO.DAT').write_bytes(b'bad')
        with self.assertRaises(ValueError):
            safe.extract_all(source, self.target)
        self.assertFalse(self.target.exists())

    def test_extract_all_publishes_separate_archive_directories(self):
        source = self.root/'input'; source.mkdir()
        (source/'ONE.DAT').write_bytes(self.valid)
        (source/'TWO.DAT').write_bytes(self.valid)
        reports = safe.extract_all(source, self.target)
        self.assertEqual(set(reports), {'ONE', 'TWO'})
        self.assertEqual((self.target/'ONE/PLAIN.TXT').read_bytes(), b'hello')
        self.assertEqual((self.target/'TWO/PACKED.TXT').read_bytes(), b'world')

    def test_extract_all_aggregate_limits(self):
        source = self.root/'input'; source.mkdir()
        (source/'ONE.DAT').write_bytes(self.valid)
        (source/'TWO.DAT').write_bytes(self.valid)
        with self.assertRaises(ValueError):
            safe.extract_all(source, self.target, limits=safe.Limits(total_bytes=15))
        self.assertFalse(self.target.exists())

    def test_source_and_output_reparse_paths_are_rejected(self):
        link = self.root/'alias'
        try:
            link.symlink_to(self.root, target_is_directory=True)
        except OSError as error:
            self.skipTest('Host cannot create test symlink: '+str(error))
        with self.assertRaises(ValueError):
            safe.extract(link/'MAP1.DAT', self.target)
        with self.assertRaises(ValueError):
            safe.extract(self.source, link/'output')

    @unittest.skipUnless(os.name == 'nt', 'Windows native no-replace race check')
    def test_empty_target_created_at_native_rename_is_not_replaced(self):
        rename = os.rename
        def competing(source, target):
            Path(target).mkdir()
            return rename(source, target)
        with mock.patch.object(safe.os, 'rename', side_effect=competing), self.assertRaises(FileExistsError):
            safe.extract(self.source, self.target)
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertTrue(list(self.root.glob('.extracted.extract-*')))

    def test_truncated_lzw_member_does_not_read_adjacent_payload(self):
        self.reject(archive([('SHORT', b'A', 1, 2), ('NEXT', b'\x00', 1, 0)]))

    def test_staging_creation_failure_releases_owned_lock(self):
        with mock.patch.object(safe.tempfile, 'mkdtemp', side_effect=OSError('injected allocation failure')):
            with self.assertRaises(OSError): safe.extract(self.source, self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse((self.root/'.extracted.lock').exists())
        safe.extract(self.source, self.target)
        self.assertEqual((self.target/'PLAIN.TXT').read_bytes(), b'hello')

    def test_extract_all_member_and_archive_count_boundaries(self):
        source = self.root/'count-input'; source.mkdir()
        for name in ('ONE.DAT', 'TWO.DAT'): (source/name).write_bytes(self.valid)
        with mock.patch.object(safe, 'Transaction') as transaction, self.assertRaises(ValueError):
            safe.extract_all(source, self.target, limits=safe.Limits(members=3))
        transaction.assert_not_called()
        safe.extract_all(source, self.target, limits=safe.Limits(members=4))
        many = self.root/'many'; many.mkdir()
        tiny = archive([('ITEM', b'x', 1, 0)])
        for i in range(65): (many/('A%02d.DAT' % i)).write_bytes(tiny)
        with mock.patch.object(safe, 'Transaction') as transaction, self.assertRaises(ValueError):
            safe.extract_all(many, self.root/'too-many')
        transaction.assert_not_called()
        (many/'A64.DAT').unlink()
        result = safe.extract_all(many, self.root/'at-limit')
        self.assertEqual(len(result), 64)

    def test_cli_isolated_extract_and_raw_fail_closed(self):
        tool = Path(__file__).resolve().parent/'scrdat.py'
        for mode, output in (('extract', self.target), ('raw', self.root/'raw')):
            result = subprocess.run([sys.executable, '-I', '-B', str(tool), mode, str(self.source), str(output)],
                                    cwd=tool.parent, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run([sys.executable, '-I', '-B', str(tool), 'extract', str(self.source), str(self.target)],
                                cwd=tool.parent, capture_output=True, text=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
