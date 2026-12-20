"""Body-only contact preservation on invented scenes with asymmetric wheels."""

from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_contacts as contacts
from scrm_io import VERTEX_DTYPE


def fixture(owners):
    parts = [(b'track', 0, 3, 0, 0, 0., 0., 0., 0.)]
    for owner in (3, 11):
        parts.append((b'body', len(parts) * 3, 3, 1, owner, 0., 0., 0., 0.))
        for x in (-.7, .8):
            for z in (-1.6, 1.4):
                for kind in (2, 3):
                    parts.append((b'wheel', len(parts) * 3, 3, kind, owner, x, .25, z, .3))
    count = len(parts) * 3
    for owner in owners:
        i = next(i for i, p in enumerate(parts) if p[3:5] == (1, owner))
        parts[i] = (b'body', count, 3, 1, owner, 0., 0., 0., contacts.BODY_REVISION)
        count += 3
    v = np.zeros(count, dtype=VERTEX_DTYPE)
    v['pos'][:, 0] = np.arange(count) / 7.
    v['pos'][::3, 1] = .2
    v['normal'][:, 2] = 1.
    header = struct.pack('<4s8I6f', b'SCRM', 5, count, count, len(parts), 256, 1, 0, 0, *([0.] * 6))
    return (header + b''.join(contacts.PART.pack(*p) for p in parts)
            + v.tobytes() + np.arange(count, dtype='<u4').tobytes() + bytes(1024) + b'private trailer')


class ContactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base, self.stage, self.out = (Path(tmp.name) / n for n in ('base', 'stage', 'out'))
        self.base.write_bytes(fixture([]))
        self.stage.write_bytes(fixture([11, 3]))

    def preserve(self, owners=(3, 11)):
        return contacts.preserve_contacts(self.base, self.stage, self.out, owners)

    def test_only_header_changes_and_contact_ranges_are_original(self):
        self.assertTrue(self.preserve())
        before = contacts.Scene(self.base.read_bytes())
        staged = contacts.Scene(self.stage.read_bytes())
        result = contacts.Scene(self.out.read_bytes())
        self.assertEqual(staged.data[staged.vertices:], result.data[result.vertices:])
        self.assertEqual(len(result.parts), len(staged.parts) + 2)
        for i, part in enumerate(staged.parts):
            if part[3] == 1:
                self.assertEqual(result.parts[i][:-1], part[:-1])
                self.assertEqual(result.parts[i][8], contacts.LEGACY_CONTACTS_REVISION)
                ref, = (r for r in result.parts if r[3:5] == (contacts.CONTACT_KIND, part[4]))
                self.assertEqual(ref[1:3], before.parts[i][1:3])
                self.assertEqual(ref[8], contacts.LEGACY_CONTACTS_REVISION)
            else:
                self.assertEqual(result.parts[i], part)
        self.assertEqual(self.base.read_bytes(), fixture([]))
        self.assertEqual(self.stage.read_bytes(), fixture([11, 3]))
        other = self.out.with_name('repeat')
        self.assertFalse(contacts.preserve_contacts(self.base, self.out, other, [11, 3]))
        self.assertFalse(other.exists())

    def test_atomic_private_replacement_and_rollback(self):
        raw = fixture([3])
        self.stage.write_bytes(raw)
        with mock.patch.object(Path, 'replace', side_effect=OSError('busy')):
            with self.assertRaises(OSError):
                contacts.preserve_contacts(self.base, self.stage, self.stage, [3])
        self.assertEqual(self.stage.read_bytes(), raw)
        self.assertTrue(contacts.preserve_contacts(self.base, self.stage, self.stage, [3]))
        self.assertFalse(contacts.preserve_contacts(self.base, self.stage, self.stage, [3]))
        with self.assertRaises(ValueError):
            contacts.preserve_contacts(self.base, self.stage, self.base, [3])
        self.assertEqual(self.base.read_bytes(), fixture([]))

    def test_owners_are_explicit_and_unambiguous(self):
        for owners in ([], [3], [3, 3], [3, 9], [-1, 11], [True, 11], [3, 16]):
            with self.subTest(owners=owners), self.assertRaises(ValueError):
                self.preserve(owners)
        self.assertFalse(self.out.exists())

    def test_changed_wheel_and_mismatched_scene_are_refused(self):
        staged = contacts.Scene(self.stage.read_bytes())
        i = next(i for i, p in enumerate(staged.parts) if p[3] == 2)
        first = staged.parts[i][1]
        for offset in (contacts.HEADER_SIZE + i * contacts.PART.size + 48,
                       staged.vertices + first * VERTEX_DTYPE.itemsize,
                       staged.indices + first * 4, staged.atlas, -1):
            damaged = bytearray(staged.data)
            damaged[offset] ^= 1
            self.stage.write_bytes(damaged)
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                self.preserve()
        self.assertFalse(self.out.exists())

    def test_corrupt_contacts_and_stale_revisions_are_refused(self):
        self.preserve()
        scene = contacts.Scene(self.out.read_bytes())
        for field in (1, 2, 3, 4, 5, 8):
            data = bytearray(scene.data)
            part = list(scene.parts[-1])
            part[field] += 1
            contacts.PART.pack_into(data, scene.vertices - contacts.PART.size, *part)
            self.stage.write_bytes(data)
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.preserve()
            self.assertEqual(self.out.read_bytes(), scene.data)
        self.stage.write_bytes(fixture([]))
        with self.assertRaises(ValueError):
            self.preserve()


if __name__ == '__main__':
    unittest.main()
