"""Synthetic, asset-free tests for the legacy flipbook codec."""

import importlib.util
from pathlib import Path
import struct
import unittest

_spec = importlib.util.spec_from_file_location("flipbook", Path(__file__).with_name("flipbook.py"))
flipbook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(flipbook)


def material(bases=(2048, 2304, 2560, 2816, 2304), w=1, h=1):
    data = bytearray(max(32 + 8 + 4 * len(bases), max(bases, default=0) + 258))
    struct.pack_into("<4i", data, 0, 5, 32, w, h)
    struct.pack_into("<2i", data, 32, len(bases), 7)
    struct.pack_into("<%di" % len(bases), data, 40, *bases)
    return data


def vertex(base=2048, size=0x10001, pattern=5, alpha=253):
    return (0.0, 1.0, 2.0, (alpha << 24) | 0x123456, pattern, base, size)


class FramesTests(unittest.TestCase):
    def test_legacy_sequence_keeps_repeated_and_reverse_frames(self):
        bases = (2816, 2560, 2304, 2048, 2304, 2560)
        self.assertEqual(flipbook.frames(material(bases), 0), list(bases))

    def test_short_headers_and_bad_material_offsets(self):
        for length in range(16):
            with self.subTest(length=length):
                self.assertIsNone(flipbook.frames(bytes(length), 0))
        for off in (-1, 1 << 60, 0.5, None):
            with self.subTest(off=off):
                self.assertIsNone(flipbook.frames(material(), off))

    def test_bad_record_offsets(self):
        for rec in (-1, 0, 4, 3100, 0x7FFFFFFF):
            with self.subTest(rec=rec):
                data = material()
                struct.pack_into("<i", data, 4, rec)
                self.assertIsNone(flipbook.frames(data, 0))

    def test_record_header_and_offset_table_truncation(self):
        data = material()
        for end in range(32, 60):
            with self.subTest(end=end):
                self.assertIsNone(flipbook.frames(data[:end], 0))

    def test_bad_counts_are_bounded(self):
        for count in (-0x80000000, -1, 0, 1, 253, 256, 0x7FFFFFFF):
            with self.subTest(count=count):
                data = material()
                struct.pack_into("<i", data, 32, count)
                self.assertIsNone(flipbook.frames(data, 0))

    def test_full_row_count_is_valid(self):
        bases = (2048, 2304, 2560, 2816) * 63
        self.assertEqual(flipbook.frames(material(bases), 0), list(bases))

    def test_flat_and_insufficient_distinct_frames_are_not_animated(self):
        data = material()
        struct.pack_into("<i", data, 0, 128)
        self.assertIsNone(flipbook.frames(data, 0))
        for bases in ((2048, 2304), (2048, 2304, 2560, 2048)):
            self.assertIsNone(flipbook.frames(material(bases), 0))

    def test_bad_dimensions(self):
        for w, h in ((-1, 1), (1, -1), (256, 1), (1, 65536), (0x7FFFFFFF, 0), (0, 0x7FFFFFFF)):
            with self.subTest(w=w, h=h):
                self.assertIsNone(flipbook.frames(material(w=w, h=h), 0))

    def test_inclusive_texel_bounds(self):
        data = material()
        self.assertIsNotNone(flipbook.frames(data, 0))
        self.assertIsNone(flipbook.frames(data[:-1], 0))
        self.assertIsNotNone(flipbook.frames(material(w=0, h=0), 0))
        self.assertIsNotNone(flipbook.frames(material(w=255, h=0), 0))

    def test_bad_frame_offsets(self):
        for base in (-1, 3100, 0x7FFFFFFF):
            with self.subTest(base=base):
                data = material()
                struct.pack_into("<i", data, 44, base)
                self.assertIsNone(flipbook.frames(data, 0))


class TablesTests(unittest.TestCase):
    def book(self, bases=(2048, 2304, 2560, 2816, 2304)):
        book = flipbook.Flipbooks(material(bases))
        self.assertTrue(book.register(0, bases[0], 0x10001))
        return book

    def test_registration_checks_metadata_even_for_existing_key(self):
        book = self.book()
        self.assertTrue(book.register(0, 2048, 0x10001))
        self.assertEqual(len(book.order), 1)
        for off, base, size in ((-1, 2048, 0x10001), (0, 2304, 0x10001), (0, 2048, 1), (0, 2048, -1)):
            with self.subTest(off=off, base=base, size=size):
                self.assertFalse(book.register(off, base, size))
        self.assertTrue(book.has(2048, 0x10001))

    def test_legacy_table_bytes_and_vertex_patch(self):
        book = self.book((2816, 2560, 2304, 2048, 2304))
        vertices = [vertex(base=2816)]
        data, rows, patched = book.finish(vertices, 16)
        expected = [flipbook.MAGIC, 2816, 0x10001, 5, 0, 0xFFFFFF00, 0xFFFFFE00, 0xFFFFFD00, 0xFFFFFE00]
        expected += [0] * (256 - len(expected))
        self.assertEqual(data, struct.pack("<256I", *expected))
        self.assertEqual((rows, patched), (1, 1))
        self.assertEqual(vertices[0][3], (253 << 24) | (4 << 16) | 5)
        self.assertEqual(book.rows, {(2816, 0x10001): 16})

    def test_full_row_serializes_without_overflow(self):
        book = self.book((2048, 2304, 2560, 2816) * 63)
        data, rows, patched = book.finish([], 16)
        self.assertEqual((len(data), rows, patched), (1024, 1, 0))
        self.assertEqual(struct.unpack_from("<I", data, 12)[0], 252)

    def test_bad_table_placement_is_atomic(self):
        for row, width in ((-1, 256), (7, 256), (8 + 65536, 256), (1 << 32, 256), (16, 0), (16, 255), (16, 257), (16, 1 << 60), (0.5, 256)):
            with self.subTest(row=row, width=width):
                book = self.book()
                vertices = [vertex()]
                original = list(vertices)
                with self.assertRaises(ValueError):
                    book.finish(vertices, row, width)
                self.assertEqual(vertices, original)
                self.assertEqual(book.rows, {})

    def test_row_delta_boundary(self):
        for delta in (0, 65535):
            with self.subTest(delta=delta):
                book = self.book()
                vertices = [vertex()]
                book.finish(vertices, 8 + delta)
                self.assertEqual(vertices[0][3] & 0xFFFF, delta)

    def test_ineligible_faces_clear_marker_and_other_alphas_stay(self):
        book = self.book()
        vertices = [vertex(pattern=0), vertex(pattern=5 | flipbook.SHADE_FLAG), vertex(base=0), vertex(alpha=254), vertex(pattern=6)]
        original = list(vertices)
        _, _, patched = book.finish(vertices, 16)
        self.assertEqual(patched, 1)
        for v in vertices[:3]:
            self.assertEqual(v[3], 0xFF123456)
        self.assertEqual(vertices[3], original[3])

    def test_empty_book_and_summary(self):
        book = flipbook.Flipbooks(b"")
        self.assertEqual(book.finish([], 0), (b"", 0, 0))
        self.assertEqual(book.summary(), "0 animated material(s)")
        self.assertEqual(self.book().summary(), "1 animated material(s): 2048:2x2 5 frames (4 different)")

    def test_phase_api_is_unchanged(self):
        for t in (0.0, 0.2, 0.7, 2.1, 4.0, -0.5):
            phase = int(((0.3 * t) % 1.0) * 65535.0) & 0x3FFF
            self.assertEqual(flipbook.phase_frame(5, t), (5 * phase) >> 14)


if __name__ == "__main__":
    unittest.main()
