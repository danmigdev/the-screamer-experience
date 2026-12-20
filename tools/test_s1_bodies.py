"""One local export, separate body identities and original contact geometry."""

import io
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_contacts
import repair_shadow
import s1_bodies
import s1_generate
from test_car_contacts import fixture


class BodyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scene = self.root / 'original.scrm'
        self.scene.write_bytes(fixture([]))

    @staticmethod
    def adapter(owner, done):
        def repair(path, output, *, pivots, windows):
            if path.read_bytes() != fixture(done):
                raise ValueError('Adapter did not see its predecessor')
            done.append(owner)
            output.write_bytes(fixture(done))
            return True

        return SimpleNamespace(MEMBER=str(owner), reference=lambda *_: ({}, []), repair=repair)

    def test_owner_comes_from_identified_body_and_all_stages_commit_together(self):
        done = []
        adapters = tuple(self.adapter(owner, done) for owner in (11, 3))
        with patch.object(s1_bodies, 'ADAPTERS', adapters), patch.object(s1_bodies.car_body, 'identify',
                                                                         side_effect=[10, 1]):
            s1_bodies.rebuild(self.scene, self.root, 'MAP1')
        self.assertEqual(done, [11, 3])
        result = car_contacts.Scene(self.scene.read_bytes())
        self.assertEqual({p[4] for p in result.parts if p[3] == car_contacts.CONTACT_KIND}, {11, 3})
        self.assertEqual(list(self.root.iterdir()), [self.scene])

    def test_rejected_late_identity_leaves_the_export_intact(self):
        done = []
        adapters = tuple(self.adapter(owner, done) for owner in (3, 11))
        with patch.object(s1_bodies, 'ADAPTERS', adapters), patch.object(
                s1_bodies.car_body, 'identify', side_effect=[1, ValueError('Pivots differ')]):
            with self.assertRaisesRegex(ValueError, 'Pivots differ'):
                s1_bodies.rebuild(self.scene, self.root, 'MAP1')
        self.assertEqual(done, [3])
        self.assertEqual(self.scene.read_bytes(), fixture([]))
        self.assertEqual(list(self.root.iterdir()), [self.scene])

    def test_contact_pairs_are_checked_per_model(self):
        def part(name, start, kind, owner, revision, offset=0.):
            return repair_shadow.PART.pack(name, start, 3, kind, owner, offset, 0., 0., revision)

        fixed = car_contacts.LEGACY_CONTACTS_REVISION
        meshes = [part(b'auto00', 0, 1, 0, repair_shadow.MIRROR_REVISION),
                  part(b'fixture', 9, 1, 3, car_contacts.LEGACY_MIRRORS_REVISION), part(b'contact', 6, 6, 0, repair_shadow.REVISION)]
        contact = part(b'contact', 3, 6, 3, fixed)

        def validate(rows):
            s1_generate.validate_shadow_parts(io.BytesIO(b''.join(rows)), len(rows), 12)

        validate(meshes + [contact])
        for bad in ([], [contact, contact], [part(b'contact', 3, 6, 3, fixed, 0.1)],
                    [part(b'contact', 9, 6, 3, fixed)], [part(b'contact', 3, 6, 4, fixed)],
                    [part(b'contact', 3, 6, 3, repair_shadow.REVISION)]):
            with self.subTest(rows=len(bad)), self.assertRaisesRegex(ValueError, 'contact shell'):
                validate(meshes + bad)


if __name__ == '__main__':
    unittest.main()
