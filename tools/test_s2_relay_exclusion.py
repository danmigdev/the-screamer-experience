"""Inspect generated requests and rejected rosters offline. Never dispatch a relay session."""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest

from test_s1_front_flow import EXE, write_index


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to the native build')
class RelayExclusion(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name)
        self.index = write_index(self.root / 'index.json', None, ('MAP1', 'MAP2'))
        self.data = json.loads(self.index.read_bytes())
        self.settings = self.root / 'settings.json'
        self.last = dict(game='s2', laps=6, join_address='direct.test:27666',
                         s1=dict(track='s1_map1', car='missing'), s2=dict(track='parked', car='unused'))
        self.initial = json.dumps(dict(last=self.last)).encode()
        self.settings.write_bytes(self.initial)

    def menu(self, steps, *options, refused=False):
        script = self.root / 'steps.txt'
        script.write_text('reload-settings\n' + steps, encoding='utf-8')
        # Even if the option check regresses, --menu-test consumes the request offline.
        try:
            result = subprocess.run([EXE, *options, '--menu-test', script, '--content-index', self.index,
                                     '--settings', self.settings], cwd=self.root, capture_output=True,
                                    text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise AssertionError(f'Offline menu check failed ({type(error).__name__})') from None
        log = result.stdout + result.stderr
        # Keep raw command lines, endpoints and process paths out of test diagnostics.
        self.assertEqual(result.returncode, int(refused))
        self.assertTrue(('without Screamer 2 cars' if refused else '0 failed') in log)
        if refused:
            self.assertFalse('Menu test:' in log or '[match]' in log)
        # The harness's launch verb only prints a command. Compare the entire
        # argument since an automatic endpoint is a prefix of a named one.
        return re.findall(r'--match\s+"?([^"\s]+)', log)

    def test_cancel_does_not_keep_an_edited_room_or_change_the_direct_target(self):
        self.data['tracks'][0]['sets'][0]['cars'] = ['missing']
        self.index.write_text(json.dumps(self.data), encoding='utf-8')
        matches = self.menu("""
            select multi
            accept
            select online
            accept
            expect row TRACK = TRACK MAP2
            select address
            erase 48
            type relay.test:27667/draft
            select track
            accept
            expect rows 1
            back
            expect row LOBBY SERVER = relay.test:27667/draft
            back
            expect screen MULTIPLAYER
            select online
            accept
            expect row LOBBY SERVER = 127.0.0.1:27601
            select address
            erase 48
            expect enabled start no
            back
            select join
            accept
            expect row HOST ADDRESS = direct.test:27666
            back
            back
            expect key multi
            expect command none
        """)
        self.assertFalse(matches)
        self.assertTrue(self.settings.read_bytes() == self.initial)

    def test_previous_room_is_session_local_and_can_be_cleared_for_automatic_matching(self):
        # The race/menu actions exercise local frontend transitions only.
        for mixed in (False, True):
            with self.subTest(mixed=mixed):
                data = deepcopy(self.data)
                if not mixed:
                    data['games'] = [game for game in data['games'] if game['id'] == 's1']
                    for key in ('tracks', 'cars'):
                        data[key] = [row for row in data[key] if row['game'] == 's1']
                self.index.write_text(json.dumps(data), encoding='utf-8')
                self.settings.write_bytes(self.initial)
                matches = self.menu("""
                    select multi
                    accept
                    select online
                    accept
                    select address
                    erase 48
                    type relay.test:27667/Trial
                    select start
                    accept
                    expect command launch
                    expect kind online
                    expect arg --track MAP1.scrm
                    expect no-arg --join
                    launch
                    race
                    menu
                    expect screen ONLINE RACE
                    expect row LOBBY SERVER = relay.test:27667/Trial
                    select address
                    erase 6
                    type /other
                    back
                    select online
                    accept
                    expect row LOBBY SERVER = relay.test:27667/Trial
                    select address
                    erase 6
                    expect row LOBBY SERVER = relay.test:27667
                    select start
                    accept
                    expect command launch
                    expect kind online
                    expect arg --track MAP1.scrm
                    expect no-arg --host
                    launch
                    expect command none
                    relaunch
                    select multi
                    accept
                    select online
                    accept
                    expect row LOBBY SERVER = 127.0.0.1:27601
                    expect command none
                """)
                self.assertTrue(matches == ['relay.test:27667/Trial', 'relay.test:27667'])
                saved = json.loads(self.settings.read_bytes())['last']
                self.assertTrue(saved['join_address'] == self.last['join_address'])
                self.assertEqual(saved['s2'], self.last['s2'])
                self.assertFalse(b'relay.test' in self.settings.read_bytes())

    def test_reused_room_never_admits_a_renamed_s2_field(self):
        field = self.root / 'renamed.scrm'
        field.write_bytes(struct.pack('<4s4I40x', b'SCRM', 5, 3, 3, 1) +
                          struct.pack('<32s4I16x', b's2_99_body', 0, 3, 1, 0))
        for i, suffix in enumerate(('', '/Trial', '/trial', '/other', '/')):
            with self.subTest(case=i):
                matches = self.menu('expect key s1\n', '--track', field, '--match', 'relay.test:27667' + suffix,
                                    '--laps', '6', refused=True)
                self.assertFalse(matches)
                self.assertTrue(self.settings.read_bytes() == self.initial)
