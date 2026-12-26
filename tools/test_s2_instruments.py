"""Local instrument generation with invented measurements, archives and rosters."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from s2 import s2_instruments as tool
from test_s2_fleet import generated
from test_safe_scrdat import archive


def instruments():
    rows = ["CRUSCOTTI"]
    for i in range(8):
        x = 70 if i % 2 else 130
        rows.extend(("* Invented dial pair", "d123", "d100 d200 d20 f1.5 f-1.0 d99",
                     f"d{x} d{196+i} d10 f1.0 f0", *["d22 d33"] * 5))
    return ("\r\n".join(rows) + "\r\nEND_LIST\r\n").encode()


class InstrumentsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.track = self.root / "install" / "example.scrm"
        self.track.parent.mkdir()
        self.out = self.root / "out"
        self.data = instruments()

    def roster(self, *ids):
        generated(self.track, [{"part": "s2_" + slot} for slot in ids])

    def test_owner_order_across_teams_and_bonus_slots(self):
        self.roster("45", "32", "15", "12", "21")
        result = tool.generate(self.data, self.track, self.out)
        self.assertEqual(result.name, "example_instruments.bin")
        encoded = result.read_bytes()
        self.assertEqual(struct.unpack_from("<4sI", encoded), (b"S2I1", 5))
        pairs = list(tool.ROW.iter_unpack(encoded[12:]))
        self.assertEqual(len(pairs), 5)
        for pair, i in zip(pairs, (7, 1, 4, 1, 0)):
            self.assertEqual(pair[:2], (1., .5))
            self.assertAlmostEqual(pair[2], (i-4)/20)
            self.assertEqual(pair[3], i % 2)

    def test_archive_and_text_give_same_values(self):
        table, source = self.root / "CRUSC.DTR", self.root / "GAME.DAT"
        table.write_bytes(self.data)
        source.write_bytes(archive([("CRUSC.DTR", self.data, len(self.data), 1)]))
        self.assertEqual(tool.read_table(source), tool.read_table(table))
        source.write_bytes(archive([("OTHER.DTR", self.data, len(self.data), 1)]))
        with self.assertRaises(ValueError):
            tool.read_table(source)

    def test_bad_table_does_not_create_output(self):
        self.roster("12")
        for raw in [self.data[:-3], self.data * 2, b"x" * (tool.MAX_TABLE+1),
                    self.data.replace(b"d20 ", b"d0 "), self.data.replace(b"f1.5", b"fNaN"),
                    self.data.replace(b"d130 ", b"d900 "), self.data.replace(b"d10 ", b"d1 ")]:
            with self.assertRaises(ValueError):
                tool.generate(raw, self.track, self.out)
        self.assertFalse(self.out.exists())

    def test_wrong_roster_or_wheels(self):
        for ids in [("11", "11"), ("16",), ("51",)]:
            self.roster(*ids)
            with self.assertRaises(ValueError):
                tool.encode(self.data, self.track)
        self.roster("11")
        data = self.track.read_bytes()
        for bad in [data[:100], data.replace(b"s2_11_br", b"s2_11_bl"),
                    data.replace(b"s2_11_fl", b"s2_34_fl")]:
            self.track.write_bytes(bad)
            with self.assertRaises(ValueError):
                tool.encode(self.data, self.track)

    def test_pivot_and_layout_are_bound_by_checksum(self):
        self.roster("21")
        encoded = tool.encode(self.data, self.track)
        self.assertEqual(encoded, tool.encode(self.data, self.track))
        changed = tool.encode(self.data.replace(b"d130 ", b"d135 "), self.track)
        self.assertNotEqual(changed[8:12], encoded[8:12])
        body = bytearray(self.track.read_bytes())
        struct.pack_into("<f", body, body.index(b"s2_21_bl") + 48, 1.25)
        self.track.write_bytes(body)
        self.assertNotEqual(tool.encode(self.data, self.track)[8:12], encoded[8:12])

    def test_no_install_writes_or_replacement(self):
        self.roster("25")
        before = self.track.read_bytes()
        for directory in (self.track.parent, self.root / "s2-local" / "versions" / "copy"):
            with self.assertRaises(ValueError):
                tool.generate(self.data, self.track, directory)
        self.out.mkdir()
        target = self.out / "example_instruments.bin"
        target.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            tool.generate(self.data, self.track, self.out)
        self.assertEqual(target.read_bytes(), b"keep")
        self.assertEqual(before, self.track.read_bytes())


if __name__ == "__main__":
    unittest.main()
