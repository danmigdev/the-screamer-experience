"""Asset-free checks for the car identity, view and contact tools."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import car_identity
import check_car_contacts as contacts
import check_car_views as views
import scrm_io
from test_repair_shadow import PIVOTS, RALLY_PIVOTS, model_blocks
from test_s1_drive_data import model3dx


class CarChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'sample.scrm'
        self.out = self.root / 'out'
        folder = self.root / 'MAP7H'
        folder.mkdir()
        self.member = folder / 'AUTO08.3DX'
        self.member.write_bytes(model3dx(model_blocks(PIVOTS)))
        # A gap between member numbers. Model 08 is at slot 3, not slot 8.
        s = scrm_io.Scrm()
        s.vertices = np.zeros(3, dtype=scrm_io.VERTEX_DTYPE)
        s.indices = np.arange(3, dtype='<u4')
        s.atlas_w = s.atlas_h = 1
        s.atlas = bytes([255] * 4)
        for owner, member in enumerate([0, 1, 2, 8, 11, 12, 14, 17]):
            name = f'auto{member:02}'
            s.parts.append([name, 0, 3, 1, owner, (0., 0., 0.), 0.])
            for corner, position in PIVOTS.items():
                for kind in (2, 3):
                    s.parts.append([name + corner, 0, 3, kind, owner, tuple(v / 256 for v in position), .4])
        scrm_io.save_scrm(s, self.path)
        self.scene = views.h.Scrm(self.path)
        self.args = mock.Mock(extract=self.root, track='MAP7', member=self.member.name, slot=3)
        self.cli = [str(self.path), '--extract', str(self.root), '--track', 'MAP7',
                    '--member', self.member.name, '--slot', '3', '--out', str(self.out)]

    def test_member_and_runtime_slot_must_agree(self):
        self.assertEqual(car_identity.identify(self.scene, self.args)['owner'], 3)
        for slot in (8, 1, -1, 16):
            self.args.slot = slot
            with self.assertRaises(ValueError):
                car_identity.identify(self.scene, self.args)
        self.args.slot = 3
        self.scene.parts[0]['name'] = 'auto08'
        with self.assertRaises(ValueError):
            car_identity.identify(self.scene, self.args)

    def test_missing_and_invalid_members(self):
        self.member.write_bytes(model3dx(model_blocks({'fr': PIVOTS['fr']})))
        with self.assertRaisesRegex(ValueError, 'four wheel pivots'):
            car_identity.identify(self.scene, self.args)
        self.member.unlink()
        with self.assertRaises(FileNotFoundError):
            car_identity.identify(self.scene, self.args)
        for member in ('../AUTO08.3DX', 'AUTO08', 'AUTO08.3DX/other'):
            self.args.member = member
            with self.assertRaises(ValueError):
                car_identity.identify(self.scene, self.args)

    def test_reused_name_refused_before_render_or_run(self):
        self.member.write_bytes(model3dx(model_blocks(RALLY_PIVOTS)))
        with mock.patch.object(views.h, 'Scene') as render, mock.patch.object(views.h, 'below_normal_priority'):
            with self.assertRaisesRegex(ValueError, 'wheels'):
                views.main(self.cli)
            render.assert_not_called()
        with mock.patch.object(contacts.subprocess, 'run') as run, mock.patch.object(contacts, 'limit_cpu'):
            with self.assertRaisesRegex(ValueError, 'wheels'):
                contacts.main(self.cli + ['--exe', 'example.exe'])
            run.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_rebuilt_pivots_need_matching_tyres_revision_height_and_axle(self):
        body = car_identity.identify(self.scene, self.args)
        wheels = [p for p in self.scene.parts if p['owner'] == 3 and p['kind'] in (2, 3)]
        for part in wheels:
            x, y, z = part['offset']
            part['offset'] = (1.25 * x, y, z)
        with self.assertRaises(ValueError):
            car_identity.identify(self.scene, self.args)
        body['radius'] = -3.
        self.assertIs(car_identity.identify(self.scene, self.args), body)
        x, y, z = wheels[0]['offset']
        wheels[0]['offset'] = x + .1, y, z
        with self.assertRaises(ValueError):
            car_identity.identify(self.scene, self.args)
        for pivot in ((x, y + .1, z), (x, y, z + .1), (-x, y, z)):
            wheels[0]['offset'] = wheels[1]['offset'] = pivot
            with self.assertRaises(ValueError):
                car_identity.identify(self.scene, self.args)

    def test_legacy_shadow_scenarios(self):
        self.assertEqual(list(contacts.scenarios(0)), [
            ('race', 130, [], 0), ('rear', 25, ['--crash-test'], 0),
            ('wall', 25, ['--crash-test', '--player-car', '2'], 2),
            ('tbone', 25, ['--crash-test', '--player-car', '4'], 4),
            ('side', 25, ['--crash-test', '--player-car', '5'], 5)])

    def test_selected_model_in_all_view_poses(self):
        covered = np.ones((32, 32), dtype=bool)
        with mock.patch.object(views.h, 'below_normal_priority'), mock.patch.object(views.h, 'Scene'), \
                mock.patch.object(views, 'groups_for_pose', return_value=[]) as pose, \
                mock.patch.object(views, 'coverage', return_value=(covered, ~covered)), redirect_stdout(StringIO()):
            self.assertEqual(0, views.main(self.cli + ['--width', '32', '--height', '32', '--az-step', '90']))
        self.assertEqual([call.args[2] for call in pose.call_args_list], [3, 3, 3])
        report, = json.loads(self.out.read_text(encoding='utf-8'))
        self.assertEqual((report['member'], report['slot'], report['views']), (self.member.name, 3, 264))

    def run_contacts(self, penetration=0., log=True):
        def capture(command, *, stdout, **kwargs):
            self.assertEqual(command[command.index('--player-car') + 1], '3')
            role = int(command[command.index('--crash-test-slot') + 1]) if '--crash-test-slot' in command else 0
            if log:
                stdout.write(f'car {role} example hits a wall\ncar {role} example hits car 1\n')
            else:
                stdout.write('No contacts reported\n')

        fields = 'carPen boxPen wallPen wallBox t0pen t1pen t2pen t3pen contacts maxClosing'.split()
        values = np.zeros((2, 10, len(fields)))
        values[1, :, fields.index('contacts')] = 1
        values[1, 8, fields.index('t1pen')] = penetration
        trace = dict(d=values, t=np.arange(2), cars=10, idx={f: i for i, f in enumerate(fields)})
        with mock.patch.object(contacts.subprocess, 'run', side_effect=capture), \
                mock.patch.object(contacts.ptrace, 'load', return_value=trace), \
                mock.patch.object(contacts, 'limit_cpu'), redirect_stdout(StringIO()):
            status = contacts.main(self.cli + ['--exe', 'example.exe'])
        return status, json.loads((self.out / 'contacts.json').read_text(encoding='utf-8'))

    def test_contact_roles_and_repeated_models(self):
        status, report = self.run_contacts()
        self.assertEqual(0, status)
        self.assertEqual((report['member'], report['slot']), (self.member.name, 3))
        self.assertEqual([list(run['slots']) for run in report['runs']],
                         [['0', '8'], ['0', '8'], ['2'], ['4'], ['5']])

    def test_reports_penetration_on_a_repeat(self):
        status, report = self.run_contacts(penetration=.003)
        self.assertEqual(1, status)
        self.assertEqual(report['failures'], [f'{case}: slot 8 tread penetration exceeds 2 mm'
                                               for case in ('race', 'rear')])

    def test_missing_contact_evidence_cannot_pass(self):
        status, report = self.run_contacts(log=False)
        self.assertEqual(1, status)
        self.assertEqual(report['failures'], [f'{case}: intended contact was not exercised'
                                               for case in ('rear', 'wall', 'tbone', 'side')])


if __name__ == '__main__':
    unittest.main()
