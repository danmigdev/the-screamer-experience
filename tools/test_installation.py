"""Synthetic native installer integration tests. Set TSE_INSTALL_TEST_EXE to the candidate exe.

No original game data or GPU is used. Tests invoke the native maintenance interface and
installed-root headless menu sessions, never a batch/Python product launcher.
"""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import tempfile
import unittest
from unittest import mock

EXE = Path(os.environ['TSE_INSTALL_TEST_EXE']).resolve() if os.environ.get('TSE_INSTALL_TEST_EXE') else None
S2_EXE = Path(os.environ['TSE_S2_SETUP_TEST_EXE']).resolve() if os.environ.get('TSE_S2_SETUP_TEST_EXE') else None


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2)+'\n', encoding='utf-8')


def short_name(path):
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.GetShortPathNameW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong]
    buffer = ctypes.create_unicode_buffer(32768)
    count = k.GetShortPathNameW(str(path), buffer, len(buffer))
    return Path(buffer.value) if 0 < count < len(buffer) else path


def record(root, name, **extra):
    path = root/name
    return dict(path=name, sha256=digest(path), size=path.stat().st_size, **extra)


def make_cd(directory, polarity=1):
    """A two-second square wave at a different level on each invented audio track."""
    directory.mkdir(exist_ok=True)
    cue = directory/'sound.cue'
    lines = ['FILE "sound.bin" BINARY']
    with cue.with_suffix('.bin').open('wb') as audio:
        for n in range(1, 10):
            lines.extend([f'  TRACK {n:02d} AUDIO', f'    INDEX 01 00:{2*(n-1):02d}:00'])
            level = n * 1000 * polarity
            period = struct.pack('<hh', level, level)*49 + struct.pack('<hh', -level, -level)*49
            audio.write(period * 900)
    cue.write_text('\n'.join(lines)+'\n', encoding='ascii')
    return cue


def synthetic_track(version=5, *, side=10., models=(0,), paths=1):
    header = b'SCRM'+struct.pack('<I6II6f', version, 3, 3, len(models), 1, 1, paths, 0, *([0.0]*6))
    part = b''.join(struct.pack('<32s4I4f', f'auto{i:02d}'.encode(), 0, 3, 1, i, 0, 0, 0, -5) for i in models)
    points = [(0.,0.,0.),(side,0.,0.),(side,0.,side),(0.,0.,side)]
    path = struct.pack('<I',len(points))+b''.join(struct.pack('<4f',*p,0.) if version==5 else struct.pack('<3f',*p) for p in points)
    return header+part+bytes(3*48)+struct.pack('<3I',0,1,2)+b'\0\0\0\xff'+path*paths


def synthetic_cockpit(models=(0,)):
    count = max(models) + 1
    parts = b''.join(struct.pack('<32s4I12f', b'invented', i, 1, 0, 3, *([0.]*12)) for i in models)
    return (struct.pack('<4s6I', b'SCKP', 2, count, len(models), 3, 3, 1) + bytes(count*256) + parts
            + bytes(3*48) + struct.pack('<3I', 0, 1, 2) + bytes(1024))


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to a Windows native candidate')
class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tse-install-test-')
        self.base = Path(self.temp.name)
        self.package = self.base/'package'
        self.content = self.base/'local-content'
        self.originals = self.base/'originals'
        self.root = self.base/'installation with spaces'
        (self.package/'bin').mkdir(parents=True)
        self.content.mkdir()
        self.originals.mkdir()
        shutil.copyfile(EXE, self.package/'bin/tse.exe')
        (self.originals/'MAP1.DAT').write_bytes(b'Synthetic input identity, not original game data.\n')
        (self.content/'MAP1.scrm').write_bytes(synthetic_track())
        (self.content/'MAP1_cockpit.bin').write_bytes(b'SCKP'+struct.pack('<I', 2)+b'Synthetic cockpit fixture.\n')
        (self.content/'MAP1_hd.bin').write_bytes(b'SCHD'+struct.pack('<I', 2)+b'Synthetic HD metadata fixture.\n')
        (self.content/'MAP1_hd.png').write_bytes(b'\x89PNG\r\n\x1a\nSynthetic image fixture.\n')
        self.pkg = dict(format='tse-package', schema=1, release='r1', profile_schema=1, engine='bin/tse.exe',
                        files=[record(self.package, 'bin/tse.exe', role='runtime', license='synthetic-test-only')])
        self.local = dict(format='tse-local-content', schema=1,
                          recipe={'id': 'synthetic-fixture', 'version': '1'},
                          track='MAP1.scrm', cockpit='MAP1_cockpit.bin',
                          originals=[record(self.originals, 'MAP1.DAT')],
                          files=[record(self.content, n) for n in ('MAP1.scrm', 'MAP1_cockpit.bin', 'MAP1_hd.bin', 'MAP1_hd.png')])
        self.save()

    def tearDown(self):
        self.temp.cleanup()

    def save(self):
        write_json(self.package/'package.json', self.pkg)
        write_json(self.content/'content.json', self.local)

    def call(self, *args, success=True, exe=None):
        result = subprocess.run([str(exe or EXE), *map(str, args)], cwd=self.base, capture_output=True,
                                text=True, timeout=30, creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        if success:
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout+result.stderr)
        return result

    def stage(self, release='r1', success=True, root=None):
        self.pkg['release'] = release
        self.save()
        return self.call('--install-stage', self.package, '--local-content', self.content,
                         '--originals', self.originals, '--install-root', root or self.root, success=success)

    def activate(self, release='r1', success=True):
        return self.call('--install-activate', release, '--install-root', self.root, success=success)

    def state(self):
        return json.loads((self.root/'current.json').read_text())

    def install_generated(self, *, exe=None, root=None, success=True):
        return self.call('--install-generated', '--local-content', self.content, '--originals', self.originals,
                         '--install-root', root or self.root, exe=exe or self.package/'bin/tse.exe', success=success)

    def test_setup_installs_the_engine_and_not_the_host_or_sibling_dlls(self):
        host = self.package/'bin/tse-setup.exe'
        shutil.copyfile(EXE, host)
        (self.package/'bin/unlisted.dll').write_bytes(b'Not a runtime dependency.')
        (self.package/'THIRD_PARTY_NOTICES.md').write_bytes(b'Example release notices.')
        (self.package/'licenses/ymfm').mkdir(parents=True)
        (self.package/'licenses/ymfm/LICENSE').write_bytes(b'Example FM licence.')
        # A renamed setup host cannot substitute for a missing release engine.
        (self.package/'bin/tse.exe').unlink()
        self.install_generated(exe=host, success=False)
        self.assertFalse(self.root.exists())
        shutil.copyfile(EXE, self.package/'bin/tse.exe')
        result = self.install_generated(exe=host)
        self.assertEqual(json.loads(result.stdout), self.state())
        stages = ['Checking files', 'Copying files', 'Verifying installation', 'Activating version']
        positions = [result.stderr.index(stage + ' 0/') for stage in stages]
        self.assertEqual(positions, sorted(positions))
        version = self.root/'versions'/self.state()['current']['id']
        self.assertEqual(digest(self.root/'tse.exe'), digest(EXE))
        self.assertEqual(digest(version/'runtime/bin/tse.exe'), digest(EXE))
        self.assertEqual((version/'runtime/THIRD_PARTY_NOTICES.md').read_bytes(), b'Example release notices.')
        self.assertEqual((version/'runtime/licenses/ymfm/LICENSE').read_bytes(), b'Example FM licence.')
        self.assertEqual([p.name for p in (version/'runtime/bin').iterdir()], ['tse.exe'])
        self.assertFalse((self.root/'profiles').exists())
        self.assertEqual(list(self.base.glob('.tse-setup-*')), [])
        self.call('--install-check', exe=self.root/'tse.exe')

    def test_setup_retry_after_interrupted_publication_preserves_rollback_and_profile(self):
        self.stage(); self.activate()
        before = self.state()
        profile = self.root/'profiles/default'
        profile.mkdir(parents=True)
        (profile/'settings.json').write_bytes(b'{"example": 1}')
        receipts = self.root/'staged'
        saved = self.root/'saved-receipts'
        receipts.rename(saved)
        receipts.write_bytes(b'Obstruct publication after the validated directory rename.')
        self.install_generated(success=False)
        self.assertEqual(self.state(), before)
        receipts.unlink()
        saved.rename(receipts)
        self.install_generated()
        self.assertEqual(self.state()['previous'], before['current'])
        self.call('--install-check', exe=self.root/'tse.exe')
        self.call('--install-rollback', exe=self.root/'tse.exe')
        self.assertEqual(self.state()['current'], before['current'])
        self.assertEqual((profile/'settings.json').read_bytes(), b'{"example": 1}')
        self.assertEqual(list(self.base.glob('.tse-setup-*')), [])

    def test_setup_rejects_changed_generation_and_overlapping_or_unrelated_paths(self):
        for folder in (self.originals, self.content, self.package/'bin'):
            self.install_generated(root=folder/'new-install', success=False)
            self.assertFalse((folder/'new-install').exists())
        changed = self.content/'MAP1.scrm'
        changed.write_bytes(b'Changed after generation.')
        self.install_generated(success=False)
        self.assertFalse(self.root.exists())
        changed.write_bytes(synthetic_track())
        self.root.mkdir()
        unrelated = self.root/'other-file.txt'
        unrelated.write_bytes(b'Keep this folder.')
        self.install_generated(success=False)
        self.assertEqual(list(self.root.iterdir()), [unrelated])
        self.assertEqual(unrelated.read_bytes(), b'Keep this folder.')
        self.assertEqual(list(self.base.glob('.tse-setup-*')), [])

    def test_stage_does_not_activate_or_create_profile(self):
        result = json.loads(self.stage().stdout)
        self.assertFalse(result['activated'])
        self.assertTrue((self.root/'tse.exe').is_file())
        self.assertFalse((self.root/'current.json').exists())
        self.assertFalse((self.root/'profiles').exists())
        self.call('--install-check', '--install-root', self.root, success=False)
        status = json.loads(self.call('--install-status', '--install-root', self.root).stdout)
        self.assertNotIn('current', status)

    def test_activate_update_rollback_preserves_profiles_and_originals(self):
        from check_release_upgrade import changed_inactive_manifest, exercise_slots, profile_snapshot

        before = digest(self.originals/'MAP1.DAT')
        self.stage(); self.activate()
        profile = self.root/'profiles/default'
        profile.mkdir(parents=True)
        save = profile/'save.bin'
        save.write_bytes(b'Persistent player progress.\n')
        saved = exercise_slots(EXE, self.base, profile.parent)
        self.stage('r2')
        self.assertEqual(self.state()['current']['id'], 'r1')
        self.activate('r2')
        self.assertEqual(self.state()['previous']['id'], 'r1')
        self.assertEqual(profile_snapshot(profile.parent), saved)
        with changed_inactive_manifest(self.root.resolve(), self.state(), saved):
            rejected = self.call('--install-rollback', exe=self.root/'tse.exe', success=False)
            self.assertIn('Installed version manifest changed', rejected.stderr + rejected.stdout)
        self.call('--install-rollback', '--install-root', self.root)
        self.assertEqual(self.state()['current']['id'], 'r1')
        self.assertEqual(self.state()['previous']['id'], 'r2')
        self.assertEqual(profile_snapshot(profile.parent), saved)
        with changed_inactive_manifest(self.root.resolve(), self.state(), saved):
            rejected = self.call('--install-activate', 'r2', exe=self.root/'tse.exe', success=False)
            self.assertIn('Installed version manifest changed', rejected.stderr + rejected.stdout)
        self.call('--install-activate', 'r2', exe=self.root/'tse.exe')
        self.assertEqual(self.state()['current']['id'], 'r2')
        self.assertEqual(profile_snapshot(profile.parent), saved)
        self.assertEqual(digest(self.originals/'MAP1.DAT'), before)
        self.call('--install-check', exe=self.root/'tse.exe')

    def s2_operation(self, operation, *args, success=True):
        with mock.patch.dict(os.environ, APPDATA=str(self.base), LOCALAPPDATA=str(self.base)):
            return self.call(operation, '--install-root', self.root, *args, exe=S2_EXE, success=success)

    def seed_s2(self):
        from test_s2_setup import NativeSetup

        fixture = NativeSetup()
        fixture.slot = self.root/'s2-local'
        index = fixture.candidate('mixed')
        write_json(fixture.slot/'owner.json', dict(format='tse-s2-root', schema=1))
        fixture.select(index)
        self.s2_operation('--install-s2-check')

    @unittest.skipUnless(S2_EXE, 'Set TSE_S2_SETUP_TEST_EXE to an opt-in build')
    def test_s2_workspace_cannot_prevent_a_pending_s1_retry(self):
        from check_release_upgrade import profile_snapshot

        self.root.mkdir()
        write_json(self.root/'.installation-pending.json',
                   dict(format='tse-initialisation-pending', schema=1, bootstrap_sha256=digest(EXE)))
        (self.root/'tse.exe').write_bytes(b'Interrupted bootstrap copy.')
        before = profile_snapshot(self.root)
        failed = self.s2_operation('--install-s2', '--originals', self.originals, success=False)
        self.assertIn('Finish the interrupted S1 installation', failed.stdout + failed.stderr)
        self.assertEqual(profile_snapshot(self.root), before)
        self.assertFalse((self.root/'s2-local').exists())
        self.stage(); self.activate()
        self.call('--install-check', exe=self.root/'tse.exe')
        # Once S1 is initialized, S2 can stage its workspace. The isolated
        # user has no private toolchain, so the first attempt stops there.
        selected = profile_snapshot(self.root)
        failed = self.s2_operation('--install-s2', '--originals', self.originals, success=False)
        self.assertIn('Private Python is missing', failed.stdout + failed.stderr)
        self.assertTrue((self.root/'s2-local/owner.json').is_file())
        self.assertEqual({k: v for k, v in profile_snapshot(self.root).items() if not k.startswith('s2-local/')},
                         selected)
        self.call('--install-check', exe=self.root/'tse.exe')

    @unittest.skipUnless(S2_EXE, 'Set TSE_S2_SETUP_TEST_EXE to an opt-in build')
    def test_s2_workspace_respects_existing_s1_lock(self):
        self.root.mkdir()
        lock = self.root/'.install.lock'
        lock.write_bytes(b'Existing lock')
        failed = self.s2_operation('--install-s2', '--originals', self.originals, success=False)
        self.assertIn('Another installation operation is active', failed.stdout + failed.stderr)
        self.assertEqual(lock.read_bytes(), b'Existing lock')
        self.assertFalse((self.root/'s2-local').exists())

    @unittest.skipUnless(S2_EXE, 'Set TSE_S2_SETUP_TEST_EXE to an opt-in build')
    def test_existing_s2_workspace_remains_usable_after_separate_s1_retry(self):
        from check_release_upgrade import profile_snapshot

        self.seed_s2()
        write_json(self.root/'.installation-pending.json',
                   dict(format='tse-initialisation-pending', schema=1, bootstrap_sha256=digest(EXE)))
        old = self.root
        before = profile_snapshot(old)
        self.stage(success=False)
        self.root = self.base/'separate installation'
        self.stage(); self.activate()
        self.call('--install-check', exe=self.root/'tse.exe')
        self.call('--install-s2-check', '--install-root', old, exe=S2_EXE)
        self.assertEqual(profile_snapshot(old), before)

    @unittest.skipUnless(S2_EXE, 'Set TSE_S2_SETUP_TEST_EXE to an opt-in build')
    def test_detach_s2_during_interrupted_s1_publication_preserves_both_profiles(self):
        from check_release_upgrade import exercise_slots, profile_snapshot, seed_profile

        self.stage(); self.activate()
        self.seed_s2()
        profiles = self.root/'profiles'
        (profiles/'default/ghosts').mkdir(parents=True)
        write_json(profiles/'default/settings.json', dict(audio=dict(enhanced_audio=False)))
        seed_profile(profiles/'default')
        saved = exercise_slots(EXE, self.base, profiles)
        self.assertEqual(len(saved), 12)

        # Interrupt publication after the complete second version has been staged.
        receipts, held = self.root/'staged', self.root/'held-receipts'
        receipts.rename(held)
        receipts.write_text('Temporary filesystem obstruction.')
        self.stage('r2', success=False)
        self.assertTrue((self.root/'versions/r2/.stage-receipt.json').is_file())
        self.assertEqual(profile_snapshot(profiles), saved)
        self.s2_operation('--install-s2-check')
        before = profile_snapshot(self.root)
        self.s2_operation('--install-s2-detach')
        self.s2_operation('--install-s2-check', success=False)
        slot = self.root/'s2-local'
        self.assertNotIn('id', json.loads((slot/'current.json').read_bytes()))
        after = profile_snapshot(self.root)
        self.assertNotEqual(before.pop('s2-local/current.json'), after.pop('s2-local/current.json'))
        self.assertEqual(after, before)
        detached = profile_snapshot(slot)

        receipts.unlink(); held.rename(receipts)
        self.assertTrue(json.loads(self.stage('r2').stdout)['recovered'])
        steps = self.base/'menu.txt'
        steps.write_text('expect key s1\nexpect command none\n')
        for action, expected in (((), 'r1'), (('--install-activate', 'r2'), 'r2'),
                                 (('--install-rollback',), 'r1'), (('--install-activate', 'r2'), 'r2')):
            with self.subTest(action=action):
                if action:
                    self.call(*action, exe=self.root/'tse.exe')
                self.assertEqual(self.state()['current']['id'], expected)
                self.call('--install-check', exe=self.root/'tse.exe')
                menu = self.call('--menu-test', steps, exe=self.root/'tse.exe')
                self.assertIn('0 failed', menu.stdout)
                self.assertEqual(profile_snapshot(profiles), saved)
                self.assertEqual(profile_snapshot(slot), detached)

    def test_installed_menu_tests_leave_the_player_profile_alone(self):
        self.stage(); self.activate()
        profile = self.root/'profiles/default'
        profile.mkdir(parents=True)
        saves = {name: b'Player data for ' + name.encode('ascii') for name in
                 ('settings.json', 'records.json', 's1_profile.json', 's1_ghost_t1.s1gh', 's1_replay_t1_1.s1rp')}
        for name, data in saves.items():
            (profile/name).write_bytes(data)
        script = self.base/'menu.txt'
        script.write_text('roundtrip\ns1-ghost-spoil 1 missing\ns1-replay-spoil 1 1 missing\n', encoding='utf-8')
        for _ in range(2):
            self.call('--menu-test', script, exe=self.root/'tse.exe')
            self.assertEqual({p.name: p.read_bytes() for p in profile.iterdir() if p.is_file()}, saves)

    def test_installed_selector_ignores_disabled_title_and_held_enter(self):
        self.stage()
        self.activate()
        script = Path(__file__).resolve().parents[1]/'tests/menu/s2_selector_gates.txt'
        steps = self.base/'installed-selector.txt'
        steps.write_text('expect hint s2 Launch disabled in this build. No S2 tracks listed.\n'
                         + script.read_text(encoding='utf-8'), encoding='utf-8')
        result = self.call('--menu-test', steps, exe=self.root/'tse.exe')
        self.assertIn('0 failed', result.stdout)
        self.assertFalse((self.root/'profiles/default/settings.json').exists())

    @unittest.skipUnless(S2_EXE, 'Set TSE_S2_SETUP_TEST_EXE to an opt-in build')
    def test_installed_selector_checks_the_separate_s2_selection(self):
        from check_release_upgrade import profile_snapshot
        from test_s1_front_flow import write_index

        # The installed child handles the selector, even with a regular bootstrap.
        shutil.copyfile(S2_EXE, self.package/'bin/tse.exe')
        self.pkg['files'][0].update(record(self.package, 'bin/tse.exe'))
        self.stage()
        self.activate()
        profile = self.root/'profiles/default'
        profile.mkdir(parents=True, exist_ok=True)
        write_json(profile/'settings.json', dict(graphics=dict(preset='medium')))
        saved = profile_snapshot(profile)
        steps = self.base/'installed-s2-status.txt'

        def check(hint, *args, direct=False):
            steps.write_text(f'''expect key s1
expect hint s2 {hint}
expect enabled s2 no
click-key s2
held-accept 3
expect key s1
click-key settings
back
held-back 3
expect key settings
expect hint s2 {hint}
expect enabled s2 no
expect command none
''', encoding='utf-8')
            self.call('--menu-test', steps, *args, exe=self.root/'tse.exe')
            if direct:
                # The bootstrap normally resolves the path before invoking the installed child.
                root = self.root.resolve()
                for folder in dict.fromkeys((root, short_name(root))):
                    version = folder/'versions/r1'
                    self.call('--menu-test', steps, '--content-index', version/'content/_tse_index.json',
                              '--settings', self.base/'settings.json', exe=version/'runtime/bin/tse.exe')
            self.assertEqual(profile_snapshot(profile), saved)

        check('Launch disabled in this build. No S2 tracks listed.')
        self.seed_s2()
        verified = 'S2 installation verified. Launch disabled in this build.'
        invalid = 'Launch disabled. S2 installation needs repair.'
        check(verified, direct=True)
        check('Launch disabled in this build.', '--content-index', write_index(self.base/'loose.json', None))
        slot = self.root/'s2-local'
        scene = next((slot/'versions').glob('*/tracks/*.scrm'))
        original = scene.read_bytes()
        scene.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        check(invalid, direct=True)
        scene.unlink()
        check(invalid)
        scene.write_bytes(original)
        check(verified)
        self.s2_operation('--install-s2-detach')
        check('Launch disabled. No S2 installation selected.', direct=True)

    @unittest.skipUnless(S2_EXE, 'Set TSE_S2_SETUP_TEST_EXE to an opt-in build')
    def test_selector_retries_a_temporary_failure_when_returning_from_settings(self):
        shutil.copyfile(S2_EXE, self.package/'bin/tse.exe')
        self.pkg['files'][0].update(record(self.package, 'bin/tse.exe'))
        self.stage()
        self.activate()
        self.seed_s2()
        unlisted = 'Launch disabled in this build. No S2 tracks listed.'
        for path, hint in (('installation.json', unlisted), ('current.json', unlisted),
                           ('versions/r1/version.json', unlisted),
                           ('s2-local/current.json', 'Launch disabled. S2 installation needs repair.')):
            with self.subTest(path=path):
                self._check_selector_retry(self.root/path, hint)

    def _check_selector_retry(self, target, hint):
        import _winapi as win
        import time
        import uuid
        from contextlib import ExitStack

        pipe = r'\\.\pipe\tse-selector-' + uuid.uuid4().hex
        steps = self.base/'recheck.txt'
        steps.write_text(f'''expect hint s2 {hint}
expect enabled s2 no
click-key settings
expect screen SETTINGS
play {pipe}
back
expect key settings
expect hint s2 S2 installation verified. Launch disabled in this build.
expect enabled s2 no
expect command none
''', encoding='utf-8')
        # The script opens its timed input only after observing the failure.
        # Release the locked file without a write, then EOF lets the menu return.
        version = self.root/'versions/r1'
        args = [version/'runtime/bin/tse.exe', '--menu-test', steps, '--content-index', version/'content/_tse_index.json',
                '--settings', self.base/'settings.json']
        with ExitStack() as held:
            mode = 1 | 8  # PIPE_NOWAIT | PIPE_REJECT_REMOTE_CLIENTS
            pipe_handle = win.CreateNamedPipe(pipe, win.PIPE_ACCESS_DUPLEX, mode, 1, 4096, 4096, 0, 0)
            held.callback(win.CloseHandle, pipe_handle)
            lock = win.CreateFile(str(target), win.GENERIC_READ, 0, 0, win.OPEN_EXISTING, 0, 0)
            held.callback(win.CloseHandle, lock)
            process = subprocess.Popen(args, cwd=self.base, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                deadline = time.monotonic() + 10
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        win.ConnectNamedPipe(pipe_handle)
                    except OSError as exc:
                        if exc.winerror == 536:  # ERROR_PIPE_LISTENING
                            time.sleep(0.01)
                            continue
                        if exc.winerror != win.ERROR_PIPE_CONNECTED:
                            raise
                    break
                else:
                    self.fail('Selector did not reach Settings')
                held.close()
                output, _ = process.communicate(timeout=20)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
                process.stdout.close()
        self.assertEqual(process.returncode, 0, output)

    def test_native_root_dispatches_menu_with_generated_index(self):
        self.stage(); self.activate()
        script = self.base/'menu.txt'
        script.write_text('expect screen THE SCREAMER EXPERIENCE\naccept\nexpect screen SCREAMER (1995)\n'
                          'accept\nexpect screen QUICK RACE\nexpect row TRACK = INSTALLED S1 CIRCUIT\n'
                          'expect row CAR = CAR 1\nclick 6\nexpect command launch\nexpect arg --track MAP1.scrm\n', encoding='utf-8')
        result = self.call('--menu-test', script, exe=self.root/'tse.exe')
        self.assertIn('0 failed', result.stdout)
        self.assertTrue((self.root/'profiles/default').is_dir())
        version = self.root/'versions/r1'
        index = json.loads((version/'content/_tse_index.json').read_text())
        self.assertEqual([g['id'] for g in index['games']], ['s1'])
        self.assertEqual(index['tracks'][0]['sets'][0]['file'], 'MAP1.scrm')
        self.assertEqual(index['tracks'][0]['grid'], 1)
        self.assertEqual(index['tracks'][0]['lines'], 1)
        self.assertAlmostEqual(index['tracks'][0]['length_m'], 40.0)
        self.assertEqual(index['cars'][0]['title'], 'CAR 1')   # no front-end pack: the neutral title

    def test_installed_standalone_requests_keep_the_player_settings(self):
        (self.content/'MAP1.scrm').write_bytes(synthetic_track(paths=3))
        self.local['files'][0] = record(self.content, 'MAP1.scrm')
        self.stage()
        self.activate()
        settings = self.root/'profiles/default/settings.json'
        settings.parent.mkdir(parents=True, exist_ok=True)
        write_json(settings, dict(last=dict(host_port=28765, join_address='direct.test:28766', laps=8)))
        before = settings.read_bytes()
        scripts = Path(__file__).resolve().parents[1]/'tests/menu'
        for name in ('selector', 'multiplayer', 'destruction'):
            with self.subTest(script=name):
                result = self.call('--menu-test', scripts/f'{name}.txt', exe=self.root/'tse.exe')
                self.assertIn('0 failed', result.stdout)
                self.assertEqual(settings.read_bytes(), before)

    def test_invalid_racing_line_metadata_is_rejected(self):
        for field in ('zero_paths','bad_extent','nan_point'):
            with self.subTest(field=field):
                data = bytearray(synthetic_track())
                if field == 'zero_paths': struct.pack_into('<I',data,28,0)
                elif field == 'bad_extent': struct.pack_into('<I',data,8,0xFFFFFFFF)
                else: struct.pack_into('<f',data,len(data)-64,float('nan'))
                (self.content/'MAP1.scrm').write_bytes(data)
                self.local['files'][0] = record(self.content,'MAP1.scrm')
                self.stage(success=False)
                self.assertFalse(self.root.exists())

    def test_v4_racing_line_metadata_remains_supported(self):
        (self.content/'MAP1.scrm').write_bytes(synthetic_track(4))
        self.local['files'][0] = record(self.content,'MAP1.scrm')
        self.stage(); self.activate()
        index = json.loads((self.root/'versions/r1/content/_tse_index.json').read_text())
        self.assertEqual(index['tracks'][0]['grid'],1)
        self.assertAlmostEqual(index['tracks'][0]['length_m'],40.)

    def test_frontend_preserves_explicit_installed_profile_paths(self):
        source = (Path(__file__).resolve().parents[1]/'src/main.cpp').read_text(encoding='utf-8')
        start = source.index('std::vector<std::wstring> FrontendBaseArgs')
        keep = source[start:source.index('bool ParseArgList', start)]
        self.assertRegex(keep,r'\{L"--records",\s*1\}')
        self.assertRegex(keep,r'\{L"--ghost-dir",\s*1\}')
        self.assertRegex(keep,r'\{L"--music-cue",\s*1\}')
        self.assertIn('fe.recordsFile = cli.race.records',source)

    def mix_cd(self, *args):
        wav = self.base/'mix.wav'
        self.call('--music-test', wav, '--music-test-seconds', '1', '--music-crossfade', '0',
                  *args, exe=self.root/'tse.exe')
        pcm = wav.read_bytes()[44:]
        self.assertEqual(len(pcm), 48000*4)
        self.assertTrue(any(pcm))
        return pcm

    def assert_setup_without_cd(self):
        result = self.install_generated()
        self.assertEqual(json.loads(result.stdout), self.state())
        self.assertNotIn('music_cue', json.loads((self.root/'installation.json').read_text(encoding='utf-8')))
        for option in ('--install-status', '--install-check'):
            self.assertEqual(json.loads(self.call(option, exe=self.root/'tse.exe').stdout), self.state())

    def test_setup_finds_sibling_cd_and_plays_attract_menu_and_race_without_copying_media(self):
        self.originals = self.originals.rename(self.base/'SCREAMER')
        cue = make_cd(self.base/'cd').rename(self.base/'cd'/'Music album.CUE')
        media = [cue, cue.parent/'sound.bin']
        before = {path: digest(path) for path in media}
        self.install_generated()
        check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
        # Discovery can expand a Windows short name in the temporary directory.
        self.assertTrue(cue.samefile(check['music_cue']))
        self.assertTrue(check['music_readable'])
        attract = self.mix_cd('--music-slot', 'title')
        menu = self.mix_cd('--music-slot', 'menu')
        race = self.mix_cd()
        self.assertEqual(len({attract, menu, race}), 3)
        self.assertEqual({path: digest(path) for path in media}, before)
        sizes = {path.stat().st_size for path in media}
        for path in self.root.rglob('*'):
            if path.is_file() and path.stat().st_size in sizes:
                self.assertNotIn(digest(path), before.values(), path)

    def test_setup_keeps_explicit_cd_on_update_and_finds_it_again_after_relocation(self):
        local = make_cd(self.originals)
        self.install_generated()
        exe = self.root/'tse.exe'
        self.assertTrue(local.samefile(json.loads(self.call('--install-status', exe=exe).stdout)['music_cue']))
        local_race = self.mix_cd()
        selected = make_cd(self.base/'selected disc', -1)
        self.call('--install-music-cue', selected, exe=exe)
        self.install_generated()
        self.assertEqual(Path(json.loads(self.call('--install-status', exe=exe).stdout)['music_cue']), selected)
        selected_race = self.mix_cd()
        self.assertNotEqual(selected_race, local_race)
        local.unlink()
        moved = selected.parent.rename(self.originals/'cd')/selected.name
        self.assertFalse(json.loads(self.call('--install-check', exe=exe).stdout)['music_readable'])
        self.install_generated()
        self.assertTrue(moved.samefile(json.loads(self.call('--install-status', exe=exe).stdout)['music_cue']))
        self.call('--install-rollback', exe=exe)
        self.assertEqual(self.mix_cd(), selected_race)

    def test_setup_ignores_unrelated_and_ambiguous_cd_images(self):
        self.assert_setup_without_cd()
        # A sibling cd folder only belongs to the supported SCREAMER subfolder layout.
        make_cd(self.base/'cd')
        self.assert_setup_without_cd()
        make_cd(self.originals)
        make_cd(self.originals/'cd', -1)
        self.assert_setup_without_cd()

    def test_setup_skips_unusable_cd_images_and_still_activates(self):
        cue = make_cd(self.originals/'cd')
        sheet = cue.read_text(encoding='ascii')
        make_cd(self.base/'outside')
        for case, text in (
                ('malformed', 'not a cue sheet'),
                ('oversized', 'REM ' + 'x'*65536 + '\n' + sheet),
                ('duplicate track', sheet.replace('TRACK 02', 'TRACK 01')),
                ('duplicate index', sheet.replace('INDEX 01 00:00:00', 'INDEX 01 00:00:00\nINDEX 01 00:00:00')),
                ('out of order', sheet.replace('00:04:00', '00:01:00')),
                ('outside image', sheet.replace('00:16:00', '99:59:74')),
                ('multiple files', sheet + 'FILE "sound.bin" BINARY\n'),
                ('data only', sheet.replace('AUDIO', 'MODE1/2352')),
                ('partial track list', '\n'.join(sheet.splitlines()[:5])),
                ('missing binary', sheet.replace('sound.bin', 'missing.bin')),
                ('escaping binary', sheet.replace('sound.bin', '../../outside/sound.bin'))):
            with self.subTest(case=case):
                cue.write_text(text, encoding='ascii')
                self.assert_setup_without_cd()
        cue.write_text(sheet, encoding='ascii')
        cue.with_suffix('.bin').write_bytes(b'Truncated binary image.')
        self.assert_setup_without_cd()

    def test_setup_respects_a_playable_partial_disc_chosen_by_the_player(self):
        self.install_generated()
        exe = self.root/'tse.exe'
        selected = make_cd(self.base/'partial')
        selected.write_text('\n'.join(selected.read_text().splitlines()[:7])+'\n', encoding='ascii')
        self.call('--install-music-cue', selected, exe=exe)
        make_cd(self.originals/'cd')
        self.install_generated()
        self.assertEqual(Path(json.loads(self.call('--install-status', exe=exe).stdout)['music_cue']), selected)

    def test_installed_music_survives_updates_and_override_is_temporary(self):
        self.stage()
        exe = self.root/'tse.exe'
        cue = make_cd(self.base/'my disc')
        self.call('--install-music-cue', cue.relative_to(self.base), '--install-root', self.root)
        self.activate()
        status = json.loads(self.call('--install-status', exe=exe).stdout)
        self.assertEqual(Path(status['music_cue']), cue)
        self.assertTrue(json.loads(self.call('--install-check', exe=exe).stdout)['music_readable'])
        self.assertFalse(any(self.root.rglob('sound.*')))
        title = self.mix_cd('--music-slot', 'title')
        menu = self.mix_cd('--music-slot', 'menu')
        race = self.mix_cd()
        self.assertEqual(len({title, menu, race}), 3)
        override = make_cd(self.base/'other disc', -1)
        self.assertNotEqual(self.mix_cd('--music-cue', override.relative_to(self.base)), race)
        self.stage('r2')
        self.activate('r2')
        self.assertEqual(self.mix_cd(), race)
        self.call('--install-rollback', exe=exe)
        self.assertEqual(self.mix_cd(), race)

    def test_bad_cd_does_not_replace_a_working_setting_or_prevent_launch(self):
        self.stage(); self.activate()
        exe = self.root/'tse.exe'
        cue = make_cd(self.base/'my disc')
        self.call('--install-music-cue', cue, exe=exe)
        before = (self.root/'installation.json').read_bytes()
        self.call('--install-music-cue', self.base/'absent.cue', exe=exe, success=False)
        self.assertEqual((self.root/'installation.json').read_bytes(), before)
        script = self.base/'menu.txt'
        script.write_text('expect screen THE SCREAMER EXPERIENCE\n', encoding='ascii')
        audio = cue.with_suffix('.bin')
        original = audio.read_bytes()
        for case in ('truncated bin', 'malformed cue', 'missing cue'):
            with self.subTest(case=case):
                if case == 'truncated bin':
                    audio.write_bytes(b'truncated')
                elif case == 'malformed cue':
                    audio.write_bytes(original)
                    cue.write_text('not a cue sheet\n', encoding='ascii')
                else:
                    cue.unlink()
                self.assertFalse(json.loads(self.call('--install-check', exe=exe).stdout)['music_readable'])
                result = self.call('--music-test', self.base/'unused.wav', exe=exe, success=False)
                self.assertEqual(result.stdout.count('CD image not found or unreadable'), 1)
                self.assertNotIn('cannot read CD track', result.stdout)
                self.assertIn('0 failed', self.call('--menu-test', script, exe=exe).stdout)
        self.mix_cd('--music-cue', make_cd(self.base/'replacement'))

    def test_only_single_raw_images_can_be_recorded(self):
        self.stage()
        exe = self.root/'tse.exe'
        cue = make_cd(self.base/'my disc')
        sheet = cue.read_text(encoding='ascii')
        for invalid in (sheet.replace('BINARY', 'WAVE'), sheet + 'FILE "sound.bin" BINARY\n',
                        sheet.replace('00:00:00', '00:99:00')):
            cue.write_text(invalid, encoding='ascii')
            self.call('--install-music-cue', cue, exe=exe, success=False)
        cue.write_text(sheet, encoding='ascii')
        with cue.with_suffix('.bin').open('ab') as image:
            image.write(b'partial sector')
        self.call('--install-music-cue', cue, exe=exe, success=False)
        self.assertNotIn('music_cue', json.loads(self.call('--install-status', exe=exe).stdout))

    def test_current_pointer_failure_preserves_previous_selection(self):
        self.stage(); self.activate(); self.stage('r2')
        pointer = self.root/'current.json'
        before = pointer.read_bytes()
        entries = {p.name for p in self.root.iterdir()}
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p,
                                 ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
        k.CreateFileW.restype = ctypes.c_void_p
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = k.CreateFileW(str(pointer), 0x80000000, 1, None, 3, 0, None)
        self.assertNotEqual(handle, ctypes.c_void_p(-1).value)
        try:
            self.activate('r2', success=False)
        finally:
            k.CloseHandle(handle)
        self.assertEqual(pointer.read_bytes(), before)
        self.assertEqual({p.name for p in self.root.iterdir()}, entries)
        self.activate('r2')
        self.assertEqual(self.state()['current']['id'], 'r2')

    def test_readonly_pointer_refuses_and_retries_without_leaking_transactions(self):
        from check_release_upgrade import profile_snapshot

        self.stage(); self.activate(); self.stage('r2'); self.activate('r2')
        pointer = self.root/'current.json'
        launcher = self.root/'tse.exe'
        profile = self.root/'profiles/default'
        profile.mkdir(parents=True)
        write_json(profile/'settings.json', dict(last=dict(laps=4)))
        (self.root/'.write-1-2-3').write_bytes(b'Pre-existing transaction from another writer.')
        for action, current, previous in ((('--install-rollback',), 'r1', 'r2'),
                                          (('--install-activate', 'r2'), 'r2', 'r1')):
            with self.subTest(action=action):
                before = profile_snapshot(self.root)
                pointer.chmod(stat.S_IREAD)
                try:
                    failed = self.call(*action, exe=launcher, success=False)
                finally:
                    pointer.chmod(stat.S_IWRITE)
                self.assertIn('Cannot activate transaction metadata; previous version retained',
                              failed.stdout + failed.stderr)
                refused = profile_snapshot(self.root)
                self.call(*action, exe=launcher)
                self.assertEqual(self.state()['current']['id'], current)
                self.assertEqual(self.state()['previous']['id'], previous)
                self.call('--install-check', exe=launcher)
                self.assertEqual(refused, before)
                before['current.json'] = digest(pointer)
                self.assertEqual(profile_snapshot(self.root), before)

    def test_exclusive_mutation_lock(self):
        self.stage(); self.activate()
        pointer = (self.root/'current.json').read_bytes()
        with (self.root/'.install.lock').open('wb') as lock:
            lock.write(b'Concurrent operation fixture.\n'); lock.flush()
            self.stage('r2', success=False)
        self.assertEqual((self.root/'current.json').read_bytes(), pointer)

    def test_changed_original_fails_before_install_creation(self):
        (self.originals/'MAP1.DAT').write_bytes(b'Different unsupported original input.\n')
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_changed_package_and_content_rejected(self):
        (self.package/'bin/tse.exe').write_bytes(b'Not the inventoried executable.\n')
        self.stage(success=False)
        shutil.copyfile(EXE, self.package/'bin/tse.exe')
        (self.content/'MAP1_hd.png').write_bytes(b'Changed local generated content.\n')
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_unsupported_content_header_with_valid_hash_rejected(self):
        (self.content/'MAP1_hd.bin').write_bytes(b'SCHD'+struct.pack('<I', 99)+b'Unsupported fixture.\n')
        self.local['files'][2] = record(self.content, 'MAP1_hd.bin')
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_missing_hd_pair_rejected(self):
        self.local['files'] = self.local['files'][:-1]
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_cockpit_sidecar_name_must_match_track(self):
        (self.content/'different.bin').write_bytes((self.content/'MAP1_cockpit.bin').read_bytes())
        self.local['cockpit'] = 'different.bin'
        self.local['files'][1] = record(self.content, 'different.bin')
        self.stage(success=False)

    def test_path_escape_and_reserved_paths_rejected(self):
        for path in ('../outside', '/absolute', 'C:/outside', 'bin\\tse.exe', 'bin/x:stream',
                     'bin/CON.txt', 'bin/trailing.', 'bin/trailing ', 'bin//tse.exe'):
            with self.subTest(path=path):
                self.pkg['files'][0]['path'] = path
                self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_case_alias_and_duplicate_inventory_rejected(self):
        self.pkg['files'].append(dict(self.pkg['files'][0], path='BIN/TSE.EXE'))
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_nonredistributable_role_and_missing_license_rejected(self):
        for role in ('game-derived', 'original-game', 'unknown'):
            with self.subTest(role=role):
                self.pkg['files'][0]['role'] = role
                self.stage(success=False)
        self.pkg['files'][0]['role'] = 'runtime'
        self.pkg['files'][0]['license'] = ''
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_original_game_format_cannot_be_labelled_runtime(self):
        (self.package/'GAME.DAT').write_bytes(b'Synthetic forbidden-format fixture.\n')
        self.pkg['files'].append(record(self.package, 'GAME.DAT', role='runtime', license='synthetic-test-only'))
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_recipe_and_original_identity_are_required(self):
        self.local['recipe']['version'] = ''
        self.stage(success=False)
        self.local['recipe']['version'] = '1'
        self.local['originals'] = []
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_schema_and_profile_compatibility_rejected(self):
        self.pkg['schema'] = True
        self.stage(success=False)
        self.pkg['schema'] = 1
        self.pkg['profile_schema'] = 2
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_input_tree_cannot_be_install_target(self):
        self.stage(success=False, root=self.package/'new-install')
        self.assertFalse((self.package/'new-install').exists())
        self.stage(success=False, root=self.base)
        self.assertTrue((self.package/'bin/tse.exe').is_file())

    def test_unrelated_nonempty_directory_is_not_adopted(self):
        self.root.mkdir()
        sentinel = self.root/'existing.txt'
        sentinel.write_text('Do not replace unrelated files.\n')
        before = sentinel.read_bytes()
        self.stage(success=False)
        self.assertEqual(sentinel.read_bytes(), before)
        self.assertFalse((self.root/'tse.exe').exists())

    def test_release_ids_are_immutable(self):
        self.stage(); self.activate()
        before = (self.root/'current.json').read_bytes()
        version = digest(self.root/'versions/r1/version.json')
        self.stage(success=False)
        self.assertEqual((self.root/'current.json').read_bytes(), before)
        self.assertEqual(digest(self.root/'versions/r1/version.json'), version)

    def test_invalid_release_id_does_not_create_target(self):
        for name in ('../escape', 'r/one', 'CON', '.hidden', 'r..2', 'trailing.'):
            with self.subTest(name=name):
                self.stage(name, success=False)
        self.assertFalse(self.root.exists())

    def test_corrupted_installed_file_cannot_activate(self):
        self.stage()
        (self.root/'versions/r1/content/MAP1.scrm').write_bytes(b'Corrupted after staging.\n')
        self.activate(success=False)
        self.assertFalse((self.root/'current.json').exists())

    def test_changed_staged_manifest_cannot_be_resealed_by_activation(self):
        self.stage()
        manifest = self.root/'versions/r1/version.json'
        data = json.loads(manifest.read_text()); data['recipe']['version'] = 'changed'
        write_json(manifest, data)
        self.activate(success=False)
        self.assertFalse((self.root/'current.json').exists())

    def test_tampered_manifest_is_detected_on_check(self):
        self.stage(); self.activate()
        manifest = self.root/'versions/r1/version.json'
        data = json.loads(manifest.read_text()); data['recipe']['version'] = 'changed'
        write_json(manifest, data)
        self.call('--install-check', '--install-root', self.root, success=False)

    def test_failed_rollback_keeps_good_current_version(self):
        self.stage(); self.activate(); self.stage('r2'); self.activate('r2')
        before = (self.root/'current.json').read_bytes()
        (self.root/'versions/r1/content/MAP1.scrm').write_bytes(b'Old version corrupted.\n')
        self.call('--install-rollback', '--install-root', self.root, success=False)
        self.assertEqual((self.root/'current.json').read_bytes(), before)
        self.call('--install-check', '--install-root', self.root)

    def test_same_version_activation_preserves_rollback_target(self):
        self.stage(); self.activate(); self.stage('r2'); self.activate('r2')
        before = (self.root/'current.json').read_bytes()
        self.activate('r2')
        self.assertEqual((self.root/'current.json').read_bytes(), before)

    def test_no_previous_version_rollback_fails_safely(self):
        self.stage(); self.activate()
        before = (self.root/'current.json').read_bytes()
        self.call('--install-rollback', '--install-root', self.root, success=False)
        self.assertEqual((self.root/'current.json').read_bytes(), before)

    def test_install_check_has_no_profile_side_effects(self):
        self.stage(); self.activate()
        self.call('--install-check', exe=self.root/'tse.exe')
        self.assertFalse((self.root/'profiles').exists())

    def test_unknown_and_conflicting_operations_fail(self):
        self.call('--install-stage', self.package, '--install-rollback', success=False)
        self.call('--install-unknown', success=False)
        self.call('--install-root', self.root, success=False)

    def test_same_id_activation_repairs_bad_reference_preserving_previous(self):
        self.stage(); self.activate(); self.stage('r2'); self.activate('r2')
        state = self.state()
        previous = state['previous']
        state['current']['sha256'] = '0'*64
        write_json(self.root/'current.json', state)
        self.call('--install-check', '--install-root', self.root, success=False)
        self.activate('r2')
        self.assertEqual(self.state()['previous'], previous)
        self.assertNotEqual(self.state()['current']['sha256'], '0'*64)
        self.call('--install-check', '--install-root', self.root)

    def test_receipt_publication_failure_can_resume_same_version(self):
        self.stage(); self.activate()
        before = (self.root/'current.json').read_bytes()
        receipts = self.root/'staged'
        held = self.root/'held-receipts'
        receipts.rename(held)
        receipts.write_text('Temporary filesystem obstruction.\n')
        self.stage('r2', success=False)
        self.assertTrue((self.root/'versions/r2/.stage-receipt.json').is_file())
        self.assertEqual((self.root/'current.json').read_bytes(), before)
        receipts.unlink(); held.rename(receipts)
        result = json.loads(self.stage('r2').stdout)
        self.assertTrue(result['recovered'])
        self.assertEqual((self.root/'current.json').read_bytes(), before)
        self.activate('r2')
        self.call('--install-check', '--install-root', self.root)

    def test_pending_initialisation_can_resume_with_partial_bootstrap(self):
        for partial in (False, True):
            with self.subTest(partial_bootstrap=partial):
                self.root = self.base/('partial-bootstrap' if partial else 'pending-only')
                self.root.mkdir()
                write_json(self.root/'.installation-pending.json',
                           dict(format='tse-initialisation-pending', schema=1, bootstrap_sha256=digest(EXE)))
                if partial:
                    (self.root/'tse.exe').write_bytes(b'Interrupted bootstrap copy.\n')
                self.stage(); self.activate()
                self.assertEqual(digest(self.root/'tse.exe'), digest(EXE))
                self.assertFalse((self.root/'.installation-pending.json').exists())
                self.call('--install-check', '--install-root', self.root)

    def test_pending_initialisation_does_not_adopt_unrelated_files(self):
        self.root.mkdir()
        write_json(self.root/'.installation-pending.json',
                   dict(format='tse-initialisation-pending', schema=1, bootstrap_sha256=digest(EXE)))
        sentinel = self.root/'user-document.txt'
        sentinel.write_text('Preserve unrelated user data.\n')
        before = sentinel.read_bytes()
        self.stage(success=False)
        self.assertEqual(sentinel.read_bytes(), before)
        self.assertFalse((self.root/'installation.json').exists())

    def test_short_name_alias_cannot_put_installation_in_originals(self):
        long_path = self.base/'OriginalSourcesForAliasTest'
        self.originals.rename(long_path)
        self.originals = long_path
        alias = short_name(long_path)
        if alias == long_path:
            self.skipTest('Host volume does not provide an 8.3 alias for this fixture')
        self.stage(success=False, root=alias/'new-install')
        self.assertFalse((long_path/'new-install').exists())

    def test_source_symlink_rejected(self):
        target = self.base/'elsewhere.bin'
        target.write_bytes((self.content/'MAP1_hd.bin').read_bytes())
        link = self.content/'linked.bin'
        try:
            link.symlink_to(target)
        except OSError as error:
            self.skipTest('Host cannot create test symlink: '+str(error))
        self.local['files'].append(record(self.content, 'linked.bin'))
        self.stage(success=False)
        self.assertFalse(self.root.exists())


def synthetic_drive_data(**changes):
    """A classic driving data sidecar with invented values (no original record or track)."""
    data = dict(format='tse-s1-drive-data', version=3, track='MAP1', units='synthetic',
                cars=[dict(index=0, model=0, automatic=True, vmax_mps=70.0, redline_rpm=9000.0, grip=0.8, pull=1000.0,
                           gears=1, ratios=[100.0], wheels=dict(front_m=1.2, rear_m=-1.3, half_track_m=0.8))],
                zones=[dict(x=0.0, z=0.0, radius_m=5.0, k=0.5, tunnel=False, checkpoint=True)],
                road=dict(polygons=[dict(rough=False, points=[0.0, 0.0, 10.0, 0.0, 10.0, 10.0], y=[0.0, 0.0, 0.0])]),
                walls=[], checkpoint_bonus_s=[30.0, 25.0], directions=[0.0, 0.0, 0.0])
    data.update(changes)
    return data


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to a Windows native candidate')
class DrivingDataInstallationTests(unittest.TestCase):
    """The content's classic S1 driving data: validated, carried into the version and its index, used
    by the menus and the installed root's direct launch; older content without it stays valid."""
    # The synthetic fixture of the installer tests, without running their tests again.
    setUp, tearDown, save, call = InstallationTests.setUp, InstallationTests.tearDown, InstallationTests.save, InstallationTests.call
    stage, activate, state = InstallationTests.stage, InstallationTests.activate, InstallationTests.state

    def add_drive_data(self, name='MAP1_drive.json', inventory=True, **changes):
        write_json(self.content/name, synthetic_drive_data(**changes))
        self.local['driving_data'] = name
        if inventory:
            self.local['files'].append(record(self.content, name))

    def menu_script(self, *expectations):
        script = self.base/'drive-menu.txt'
        lines = ['expect screen THE SCREAMER EXPERIENCE', 'accept', 'expect screen SCREAMER (1995)', 'accept',
                 'expect screen QUICK RACE', 'expect row TRACK = INSTALLED S1 CIRCUIT', 'click 6',
                 'expect command launch', 'expect arg --track MAP1.scrm', *expectations]
        script.write_text(''.join(line+'\n' for line in lines), encoding='utf-8')
        return script

    def test_driving_data_reaches_version_index_and_menu_launch(self):
        self.add_drive_data()
        self.stage(); self.activate()
        version = json.loads((self.root/'versions/r1/version.json').read_text())
        self.assertEqual(version['driving_data'], 'content/MAP1_drive.json')
        self.assertIn('content/MAP1_drive.json', {row['path'] for row in version['files']})
        index = json.loads((self.root/'versions/r1/content/_tse_index.json').read_text())
        self.assertEqual(index['tracks'][0]['sets'][0]['driving_data'], 'MAP1_drive.json')
        self.call('--install-check', exe=self.root/'tse.exe')
        result = self.call('--menu-test', self.menu_script('expect arg --driving-data MAP1_drive.json'), exe=self.root/'tse.exe')
        self.assertIn('0 failed', result.stdout)
        self.assertIn('plays S1 races with the classic driving model (data content/MAP1_drive.json)', result.stdout+result.stderr)

    def test_older_content_without_driving_data_keeps_arcade(self):
        self.stage(); self.activate()
        version = json.loads((self.root/'versions/r1/version.json').read_text())
        self.assertNotIn('driving_data', version)
        index = json.loads((self.root/'versions/r1/content/_tse_index.json').read_text())
        self.assertNotIn('driving_data', index['tracks'][0]['sets'][0])
        result = self.call('--menu-test', self.menu_script('expect no-arg --driving-data'), exe=self.root/'tse.exe')
        self.assertIn('0 failed', result.stdout)
        self.assertIn('has no classic S1 driving data (older content): its S1 races use the arcade model',
                      result.stdout+result.stderr)

    def test_update_from_older_content_and_rollback(self):
        self.stage(); self.activate()
        self.add_drive_data()
        self.stage('r2'); self.activate('r2')
        self.assertEqual(json.loads((self.root/'versions/r2/version.json').read_text())['driving_data'], 'content/MAP1_drive.json')
        self.call('--install-rollback', '--install-root', self.root)
        self.assertEqual(self.state()['current']['id'], 'r1')
        self.call('--install-check', exe=self.root/'tse.exe')

    def test_invalid_driving_data_is_rejected(self):
        cases = (('other track', dict(changes=dict(track='MAP2'))),
                 ('old version', dict(changes=dict(version=2))),
                 ('other format', dict(changes=dict(format='other'))),
                 ('no cars', dict(changes=dict(cars=[]))),
                 ('wrong name', dict(name='drive.json')),
                 ('other track sidecar name', dict(name='MAP2_drive.json')),
                 ('not inventoried', dict(inventory=False)))
        for label, case in cases:
            with self.subTest(case=label):
                self.local['files'] = [row for row in self.local['files'] if not row['path'].endswith('.json')]
                for leftover in self.content.glob('*drive*.json'): leftover.unlink()
                self.add_drive_data(case.get('name', 'MAP1_drive.json'), case.get('inventory', True), **case.get('changes', {}))
                self.stage(success=False)
                self.assertFalse(self.root.exists())

    def test_changed_driving_data_fails_the_installed_check(self):
        self.add_drive_data()
        self.stage(); self.activate()
        target = self.root/'versions/r1/content/MAP1_drive.json'
        target.write_text(target.read_text().replace('"MAP1"', '"MAP2"'))
        self.call('--install-check', exe=self.root/'tse.exe', success=False)



@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to a Windows native candidate')
class FrontEndInstallationTests(unittest.TestCase):
    """The original S1 front-end pack (tools/s1_frontend.py, S1-072): validated with the engine's own reader,
    carried into the version, its index and the installed check; content without it stays valid. The pack
    is generated here by the real tool in explicit CPU mode from an invented synthetic extraction."""
    setUp, tearDown, save, call = InstallationTests.setUp, InstallationTests.tearDown, InstallationTests.save, InstallationTests.call
    stage, activate, state = InstallationTests.stage, InstallationTests.activate, InstallationTests.state

    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import s1_frontend
        from test_s1_frontend import make_extraction
        cls.pack_temp = tempfile.TemporaryDirectory(prefix='tse-install-frontend-')
        base = Path(cls.pack_temp.name)
        s1_frontend.generate(make_extraction(base/'extract'), base/'frontend', cpu=True)
        cls.pack = base/'frontend'

    @classmethod
    def tearDownClass(cls):
        cls.pack_temp.cleanup()

    def add_frontend(self, inventory=True, name='frontend/S1_frontend.json', skip=()):
        shutil.copytree(self.pack, self.content/'frontend')
        self.local['frontend'] = name
        if inventory:
            for path in sorted((self.content/'frontend').rglob('*')):
                relative = path.relative_to(self.content).as_posix()
                if path.is_file() and relative not in skip:
                    self.local['files'].append(record(self.content, relative))

    def give_cardat(self, text):
        """The copied pack's CARDAT.TXT replaced by an invented one; its manifest row and the inventory follow."""
        front = self.content/'frontend'
        (front/'text/CARDAT.TXT').write_bytes(text.encode('latin-1'))
        manifest = json.loads((front/'S1_frontend.json').read_text(encoding='utf-8'))
        for row in manifest['files']:
            if row['path'] == 'text/CARDAT.TXT':
                row.update(size=(front/'text/CARDAT.TXT').stat().st_size, sha256=digest(front/'text/CARDAT.TXT'))
        write_json(front/'S1_frontend.json', manifest)
        changed = ('frontend/text/CARDAT.TXT', 'frontend/S1_frontend.json')
        self.local['files'] = [row for row in self.local['files'] if row['path'] not in changed]
        self.local['files'] += [record(self.content, path) for path in changed]

    def test_missing_bin_warns_once_across_multiple_music_players(self):
        self.add_frontend()
        self.stage(); self.activate()
        exe = self.root/'tse.exe'
        cue = make_cd(self.base/'my disc')
        self.call('--install-music-cue', cue, exe=exe)
        cue.with_suffix('.bin').unlink()
        # The offline sound check creates several decks and still plays the menu effects.
        result = self.call('--s1-sound-test', self.base/'effects.wav', exe=exe)
        self.assertEqual(result.stdout.count('CD image not found or unreadable'), 1)
        self.assertIn('0 failed', result.stdout)

    def test_frontend_reaches_version_index_and_check(self):
        self.add_frontend()
        self.stage(); self.activate()
        version = json.loads((self.root/'versions/r1/version.json').read_text())
        self.assertEqual(version['frontend'], 'content/frontend/S1_frontend.json')
        self.assertIn('content/frontend/S1FE_atlas.png', {row['path'] for row in version['files']})
        index = json.loads((self.root/'versions/r1/content/_tse_index.json').read_text())
        self.assertEqual(index['s1_frontend'], 'frontend/S1_frontend.json')
        check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
        self.assertEqual(check['frontend']['manifest'], 'content/frontend/S1_frontend.json')
        self.assertIn('15 menu objects', check['frontend']['summary'])
        self.assertNotIn('frontend', self.state())   # printed by the check, never stored
        # The installed menus still start with it present.
        script = self.base/'menu.txt'
        script.write_text('expect screen THE SCREAMER EXPERIENCE\n', encoding='utf-8')
        result = self.call('--menu-test', script, exe=self.root/'tse.exe')
        self.assertIn('0 failed', result.stdout)
        self.assertIn('has the original S1 front-end assets (content/frontend/S1_frontend.json)', result.stdout+result.stderr)

    def test_installed_car_title_is_read_from_the_pack(self):
        def title(release):
            return json.loads((self.root/'versions'/release/'content/_tse_index.json').read_text())['cars'][0]['title']
        self.add_frontend()
        self.stage()
        self.assertEqual(title('r1'), 'CAR 1')   # the synthetic pack's text holds no car: the neutral title
        # An invented roster (six lines a car: name, gearbox, top speed, grip, acceleration, flag): its first car.
        self.give_cardat('* invented roster\r\nTEST CAR ONE\r\n0\r\n200\r\n3\r\n2\r\n0\r\n'
                         'TEST CAR TWO\r\n1\r\n180\r\n2\r\n3\r\n0\r\n')
        self.stage('r2')
        self.assertEqual(title('r2'), 'TEST CAR ONE')
        # An interrupted stage resumes: the index made again from the staged pack is the same.
        receipts, held = self.root/'staged', self.root/'held-receipts'
        receipts.rename(held)
        receipts.write_text('Temporary filesystem obstruction.\n')
        self.stage('r3', success=False)
        receipts.unlink(); held.rename(receipts)
        self.assertTrue(json.loads(self.stage('r3').stdout)['recovered'])
        self.assertEqual(title('r3'), 'TEST CAR ONE')
        # A name with a byte outside printable ASCII is not carried into the UTF-8 index: the neutral title.
        self.give_cardat('TEST CAR \xe9\r\n0\r\n200\r\n3\r\n2\r\n0\r\n')
        self.stage('r4')
        self.assertEqual(title('r4'), 'CAR 1')

    def test_content_without_frontend_stays_valid_and_rollback(self):
        self.stage(); self.activate()
        self.assertNotIn('frontend', json.loads((self.root/'versions/r1/version.json').read_text()))
        self.assertNotIn('s1_frontend', json.loads((self.root/'versions/r1/content/_tse_index.json').read_text()))
        self.add_frontend()
        self.stage('r2'); self.activate('r2')
        self.call('--install-check', exe=self.root/'tse.exe')
        self.call('--install-rollback', '--install-root', self.root)
        self.assertEqual(self.state()['current']['id'], 'r1')
        self.assertNotIn('frontend', json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout))

    def test_invalid_frontend_is_rejected(self):
        def corrupt_manifest():
            manifest = self.content/'frontend/S1_frontend.json'
            data = json.loads(manifest.read_text())
            data['version'] = 2
            manifest.write_text(json.dumps(data))
            self.local['files'] = [row for row in self.local['files'] if row['path'] != 'frontend/S1_frontend.json']
            self.local['files'].append(record(self.content, 'frontend/S1_frontend.json'))
        def lost_faces():
            menu = self.content/'frontend/S1FE_menu.smnu'
            data = bytearray(menu.read_bytes())
            struct.pack_into('<I', data, 32 + 52, 9999)   # the first object's triangle count
            menu.write_bytes(bytes(data))
            self.local['files'] = [row for row in self.local['files'] if row['path'] != 'frontend/S1FE_menu.smnu']
            self.local['files'].append(record(self.content, 'frontend/S1FE_menu.smnu'))
        cases = (('manifest not inventoried', dict(skip=('frontend/S1_frontend.json',)), None),
                 ('pack file not inventoried', dict(skip=('frontend/sound/MENU3.RAW',)), None),
                 ('other manifest name', dict(name='frontend/other.json'), None),
                 ('manifest outside the frontend directory', dict(name='S1_frontend.json'), None),
                 ('unsupported pack version', {}, corrupt_manifest),
                 ('menu objects that lost faces', {}, lost_faces))
        for label, options, mutate in cases:
            with self.subTest(case=label):
                self.local['files'] = [row for row in self.local['files'] if not row['path'].startswith('frontend/')]
                shutil.rmtree(self.content/'frontend', ignore_errors=True)
                self.add_frontend(**options)
                if mutate: mutate()
                self.stage(success=False)
                self.assertFalse(self.root.exists())

    def test_changed_pack_file_fails_the_installed_check(self):
        self.add_frontend()
        self.stage(); self.activate()
        target = self.root/'versions/r1/content/frontend/text/MENU.TXT'
        target.write_bytes(target.read_bytes().replace(b'LINE', b'LIME'))
        self.call('--install-check', exe=self.root/'tse.exe', success=False)


def synthetic_cameras(**changes):
    """A camera-post sidecar with invented posts (no original post or track)."""
    data = dict(format='tse-s1-cameras', version=1, track='MAP1', units='synthetic', sources=[],
                attract=[dict(id=0, x=1.0, y=2.0, z=3.0, close_in=0, next=1), dict(id=1, x=9.0, y=2.5, z=60.0, close_in=4, next=0)],
                replay=[dict(id=0, x=1.0, y=6.0, z=3.0, close_in=0, next=0)])
    data.update(changes)
    return data


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to a Windows native candidate')
class CameraPostsInstallationTests(unittest.TestCase):
    """The track's original camera posts (tools/s1_cameras.py, S1-072 increment 2): validated with the engine's own
    reader, carried into the version, its index and the installed check, passed by the menus to the S1 intro; content
    without them stays valid."""
    setUp, tearDown, save, call = InstallationTests.setUp, InstallationTests.tearDown, InstallationTests.save, InstallationTests.call
    stage, activate, state = InstallationTests.stage, InstallationTests.activate, InstallationTests.state
    add_frontend = FrontEndInstallationTests.add_frontend

    @classmethod
    def setUpClass(cls):
        FrontEndInstallationTests.setUpClass.__func__(cls)   # the synthetic front-end pack, for the S1 intro launch

    @classmethod
    def tearDownClass(cls):
        FrontEndInstallationTests.tearDownClass.__func__(cls)

    def add_cameras(self, name='MAP1_cameras.json', inventory=True, **changes):
        write_json(self.content/name, synthetic_cameras(**changes))
        self.local['cameras'] = name
        if inventory:
            self.local['files'].append(record(self.content, name))

    def test_cameras_reach_version_index_check_and_the_intro_launch(self):
        self.add_cameras()
        self.add_frontend()
        self.stage(); self.activate()
        version = json.loads((self.root/'versions/r1/version.json').read_text())
        self.assertEqual(version['cameras'], 'content/MAP1_cameras.json')
        self.assertIn('content/MAP1_cameras.json', {row['path'] for row in version['files']})
        index = json.loads((self.root/'versions/r1/content/_tse_index.json').read_text())
        self.assertEqual(index['tracks'][0]['sets'][0]['cameras'], 'MAP1_cameras.json')
        check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
        self.assertEqual(check['cameras']['file'], 'content/MAP1_cameras.json')
        self.assertIn('MAP1: 2 attract posts', check['cameras']['summary'])
        self.assertNotIn('cameras', self.state())   # printed by the check, never stored
        script = self.base/'menu.txt'
        script.write_text('expect key s1\naccept\nexpect command launch\nexpect kind s1intro\nexpect arg --track MAP1.scrm\n'
                          'expect arg --s1-cameras MAP1_cameras.json\nexpect arg --camera static\n', encoding='utf-8')
        result = self.call('--menu-test', script, exe=self.root/'tse.exe')
        self.assertIn('0 failed', result.stdout)
        self.assertIn('has the original S1 camera posts (content/MAP1_cameras.json)', result.stdout+result.stderr)

    def test_content_without_cameras_keeps_the_stand_in_view(self):
        self.add_frontend()
        self.stage(); self.activate()
        self.assertNotIn('cameras', json.loads((self.root/'versions/r1/version.json').read_text()))
        self.assertNotIn('cameras', json.loads((self.root/'versions/r1/content/_tse_index.json').read_text())['tracks'][0]['sets'][0])
        self.assertNotIn('cameras', json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout))
        script = self.base/'menu.txt'
        script.write_text('expect key s1\naccept\nexpect command launch\nexpect arg --camera chase\nexpect no-arg --s1-cameras\n',
                          encoding='utf-8')
        self.assertIn('0 failed', self.call('--menu-test', script, exe=self.root/'tse.exe').stdout)

    def test_invalid_cameras_are_rejected(self):
        cases = (('other track', dict(changes=dict(track='MAP2'))),
                 ('other version', dict(changes=dict(version=2))),
                 ('other format', dict(changes=dict(format='other'))),
                 ('no attract posts', dict(changes=dict(attract=[]))),
                 ('unknown close-in code', dict(changes=dict(attract=[dict(id=0, x=1.0, y=2.0, z=3.0, close_in=3)]))),
                 ('wrong name', dict(name='cameras.json')),
                 ('other track sidecar name', dict(name='MAP2_cameras.json')),
                 ('not inventoried', dict(inventory=False)))
        for label, case in cases:
            with self.subTest(case=label):
                self.local['files'] = [row for row in self.local['files'] if not row['path'].endswith('.json')]
                for leftover in self.content.glob('*cameras*.json'): leftover.unlink()
                self.add_cameras(case.get('name', 'MAP1_cameras.json'), case.get('inventory', True), **case.get('changes', {}))
                self.stage(success=False)
                self.assertFalse(self.root.exists())

    def test_changed_cameras_fail_the_installed_check(self):
        self.add_cameras()
        self.stage(); self.activate()
        target = self.root/'versions/r1/content/MAP1_cameras.json'
        target.write_text(target.read_text().replace('"MAP1"', '"MAP2"'))
        self.call('--install-check', exe=self.root/'tse.exe', success=False)


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to a Windows native candidate')
class HudArtInstallationTests(unittest.TestCase):
    """The race screen's HUD art (tools/hud_assets.py, S1-072 increment 5b; invented members): read as the engine reads it
    (no pixel decoded), carried into the version, its index and the installed check; content without it stays valid."""
    setUp, tearDown, save, call = InstallationTests.setUp, InstallationTests.tearDown, InstallationTests.save, InstallationTests.call
    stage, activate, state = InstallationTests.stage, InstallationTests.activate, InstallationTests.state

    def add_hud(self, inventory=True, name='GAME_hud.bin', table=None):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_hud_assets import write_minimal_hud
        write_minimal_hud(self.content)
        if table is not None:
            (self.content/'GAME_hud.bin').write_bytes(table((self.content/'GAME_hud.bin').read_bytes()))
        self.local['hud'] = name
        if inventory:
            self.local['files'] += [record(self.content, n) for n in ('GAME_hud.bin', 'GAME_hud.png', 'GAME_hud.json')]

    def test_hud_reaches_version_index_and_check(self):
        self.add_hud()
        self.stage(); self.activate()
        version = json.loads((self.root/'versions/r1/version.json').read_text())
        self.assertEqual(version['hud'], 'content/GAME_hud.bin')
        self.assertTrue({'content/GAME_hud.bin', 'content/GAME_hud.png', 'content/GAME_hud.json'} <=
                        {row['path'] for row in version['files']})
        index = json.loads((self.root/'versions/r1/content/_tse_index.json').read_text())
        self.assertEqual(index['tracks'][0]['sets'][0]['hud'], 'GAME_hud.bin')
        check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
        self.assertEqual(check['hud']['file'], 'content/GAME_hud.bin')
        self.assertIn('2 radar walls for MAP1', check['hud']['summary'])
        self.assertNotIn('hud', self.state())   # printed by the check, never stored

    def test_content_without_hud_stays_valid(self):
        self.stage(); self.activate()
        self.assertNotIn('hud', json.loads((self.root/'versions/r1/version.json').read_text()))
        self.assertNotIn('hud', json.loads((self.root/'versions/r1/content/_tse_index.json').read_text())['tracks'][0]['sets'][0])
        self.assertNotIn('hud', json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout))

    def test_invalid_hud_is_rejected(self):
        def no_walls(data):
            count = struct.unpack_from('<I', data, 20)[0]
            return data[:24 + 56 * count] + struct.pack('<I', 0)
        def other_track(data):
            count = struct.unpack_from('<I', data, 20)[0]
            o = 24 + 56 * count + 4
            return data[:o] + b'MAP2'.ljust(8, b'\0') + data[o + 8:]
        def lights(data):
            return data.replace(b'spr_4\0', b'spr_0\0', 1)
        def outside(data):
            out = bytearray(data)
            struct.pack_into('<i', out, 24 + 40, 1 << 20)
            return bytes(out)
        cases = (('not inventoried', dict(inventory=False)), ('wrong name', dict(name='HUD.bin')),
                 ('no radar walls', dict(table=no_walls)), ('walls of another track', dict(table=other_track)),
                 ('the start lights', dict(table=lights)), ('a rectangle outside the atlas', dict(table=outside)))
        for label, case in cases:
            with self.subTest(case=label):
                self.local['files'] = [row for row in self.local['files'] if not row['path'].startswith('GAME_hud')]
                for leftover in self.content.glob('GAME_hud*'): leftover.unlink()
                self.add_hud(**case)
                self.stage(success=False)
                self.assertFalse(self.root.exists())

    def test_changed_hud_fails_the_installed_check(self):
        self.add_hud()
        self.stage(); self.activate()
        target = self.root/'versions/r1/content/GAME_hud.bin'
        target.write_bytes(target.read_bytes()[:-4] + b'\0\0\0\0')
        self.call('--install-check', exe=self.root/'tse.exe', success=False)


@unittest.skipUnless(os.name == 'nt' and EXE and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to a Windows native candidate')
class TrackSetInstallationTests(unittest.TestCase):
    """Ordered local track sets, using the same maintenance commands as single-track installations."""
    setUp, tearDown, save, call = InstallationTests.setUp, InstallationTests.tearDown, InstallationTests.save, InstallationTests.call
    stage, activate, state = InstallationTests.stage, InstallationTests.activate, InstallationTests.state
    install_generated = InstallationTests.install_generated
    add_frontend = FrontEndInstallationTests.add_frontend

    @classmethod
    def setUpClass(cls):
        FrontEndInstallationTests.setUpClass.__func__(cls)
        from PIL import Image
        from test_hud_assets import write_minimal_hud
        cls.fixture = Path(cls.pack_temp.name)/'tracks'
        cls.fixture.mkdir()
        # A single triangle, material and texture, plus a single HD atlas rectangle.
        cockpit = synthetic_cockpit()
        hd = struct.pack('<4s5I', b'SCHD', 2, 4, 8, 8, 1) + struct.pack('<7I', 0, 0, 0, 0, 4, 4, 0)
        cls.rows = {}
        for n in (1, 2, 3):
            base = f'MAP{n}'
            row = dict(track=base+'.scrm', hd_table=base+'_hd.bin', hd_texture=base+'_hd.png',
                       cockpit=base+'_cockpit.bin', driving_data=base+'_drive.json',
                       cameras=base+'_cameras.json', hud=base+'_hud.bin')
            cls.rows[n] = row
            (cls.fixture/row['track']).write_bytes(synthetic_track(side=n*10.))
            (cls.fixture/row['cockpit']).write_bytes(cockpit)
            (cls.fixture/row['hd_table']).write_bytes(hd)
            Image.new('RGBA', (8, 8), (n, 10, 20, 255)).save(cls.fixture/row['hd_texture'])
            write_json(cls.fixture/row['driving_data'], synthetic_drive_data(track=base))
            write_json(cls.fixture/row['cameras'], synthetic_cameras(track=base))
            write_minimal_hud(cls.fixture, track=base, per_track=True)

    @classmethod
    def tearDownClass(cls):
        FrontEndInstallationTests.tearDownClass.__func__(cls)

    def add_tracks(self, *numbers):
        self.local.pop('track', None)
        self.local.pop('cockpit', None)
        self.local.update(schema=2, tracks=[self.rows[n].copy() for n in numbers], files=[])
        for n in numbers:
            for path in sorted(self.fixture.glob(f'MAP{n}*')):
                shutil.copyfile(path, self.content/path.name)
                self.local['files'].append(record(self.content, path.name))

    def test_ready_car_preserves_the_legacy_index(self):
        self.add_tracks(1)
        self.stage('old')
        self.activate('old')
        original = (self.root/'versions/old/content/_tse_index.json').read_bytes()
        self.local['ready_cars'] = [0]
        self.stage()
        self.activate()
        self.assertEqual((self.root/'versions/r1/content/_tse_index.json').read_bytes(), original)
        self.call('--install-rollback', exe=self.root/'tse.exe')
        self.assertEqual(self.state()['current']['id'], 'old')

    def add_sparse_cars(self):
        self.add_tracks(1, 2)
        self.local['ready_cars'] = [0, 2]
        for row in self.local['tracks']:
            (self.content/row['track']).write_bytes(synthetic_track(models=(0, 1, 2)))
            (self.content/row['cockpit']).write_bytes(synthetic_cockpit((0, 2)))
            data = synthetic_drive_data(track=Path(row['track']).stem)
            data['cars'] += [dict(data['cars'][0], index=i*2, model=i) for i in (1, 2)]
            write_json(self.content/row['driving_data'], data)
        self.local['files'] = [record(self.content, f['path']) for f in self.local['files']]

    def mark_older_bootstrap(self):
        # A distinct, recorded identity without depending on an archived build. Never run these bytes.
        exe = self.root/'tse.exe'
        exe.write_bytes(b'Invented single-car bootstrap.\n')
        marker = self.root/'installation.json'
        metadata = json.loads(marker.read_bytes())
        metadata.update(bootstrap_sha256=digest(exe), indexed_props=False, extra='preserve this setting')
        write_json(marker, metadata)
        return metadata

    def assert_upgraded_bootstrap(self, previous, engine=EXE):
        expected = digest(engine)
        self.assertNotEqual(previous['bootstrap_sha256'], expected)
        self.assertEqual(digest(self.root/'tse.exe'), expected)
        self.assertEqual(json.loads((self.root/'installation.json').read_bytes()),
                         dict(previous, bootstrap_sha256=expected))
        self.assertFalse((self.root/'.bootstrap-pending.json').exists())

    def test_setup_upgrades_the_verified_launcher_before_selecting_multiple_cars(self):
        self.add_tracks(1)
        self.stage('old'); self.activate('old')
        old = self.state()['current']
        cue = make_cd(self.base/'chosen disc')
        self.call('--install-music-cue', cue, '--install-root', self.root)
        profile = self.root/'profiles/default/s1_profile.json'
        profile.parent.mkdir(parents=True)
        saved = b'{"progress": 7}\n'
        profile.write_bytes(saved)
        previous = self.mark_older_bootstrap()
        self.add_sparse_cars()
        self.save()
        self.install_generated()
        self.assert_upgraded_bootstrap(previous)
        exe = self.root/'tse.exe'
        check = json.loads(self.call('--install-check', exe=exe).stdout)
        self.assertEqual(check['ready_cars'], [0, 2])
        self.assertEqual(check['previous'], old)
        self.assertTrue(check['music_readable'] and cue.samefile(check['music_cue']))
        self.assertEqual(profile.read_bytes(), saved)
        self.call('--install-rollback', exe=exe)
        restored = json.loads(self.call('--install-check', exe=exe).stdout)
        self.assertEqual(restored['current'], old)
        self.assertEqual(restored['previous'], check['current'])
        self.assertNotIn('ready_cars', restored)
        self.assertTrue(restored['music_readable'] and cue.samefile(restored['music_cue']))
        self.assertEqual(profile.read_bytes(), saved)
        self.assert_upgraded_bootstrap(previous)

    def test_setup_upgrades_from_the_verified_engine_beside_the_host(self):
        self.stage('old'); self.activate('old')
        previous = self.mark_older_bootstrap()
        self.add_sparse_cars()
        self.save()
        host, engine = self.package/'bin/tse-setup.exe', self.package/'bin/tse.exe'
        shutil.copyfile(EXE, host)
        # Distinguish the files without running the placeholder engine.
        engine.write_bytes(b'Invented sibling engine.\n')
        self.install_generated(exe=host)
        self.assert_upgraded_bootstrap(previous, engine)
        active = self.root/'versions'/self.state()['current']['id']
        self.assertEqual(digest(active/'runtime/bin/tse.exe'), digest(engine))

    def test_stage_and_activation_use_the_maintenance_tool_not_the_package_as_launcher(self):
        self.add_tracks(1)
        self.stage('old'); self.activate('old')
        before = self.state()
        previous = self.mark_older_bootstrap()
        self.local['ready_cars'] = [0]
        self.stage('one')
        self.assertEqual(digest(self.root/'tse.exe'), previous['bootstrap_sha256'])
        self.add_sparse_cars()
        payload = self.package/'bin/tse.exe'
        payload.write_bytes(b'Inventoried version runtime only.\n')
        self.pkg['files'] = [record(self.package, 'bin/tse.exe', role='runtime', license='synthetic-test-only')]
        self.stage()
        self.assertEqual(digest(self.root/'versions/r1/runtime/bin/tse.exe'), digest(payload))
        self.assertEqual(self.state(), before)
        self.assert_upgraded_bootstrap(previous)
        # A version staged by an older installer must also be safe to activate separately.
        previous = self.mark_older_bootstrap()
        self.activate()
        self.assert_upgraded_bootstrap(previous)
        self.assertEqual(self.state()['previous'], before['current'])
        check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
        self.assertEqual(check['ready_cars'], [0, 2])

    def test_setup_recovers_on_both_sides_of_the_launcher_replacement(self):
        self.stage('old'); self.activate('old')
        before = self.state()
        previous = self.mark_older_bootstrap()
        self.add_sparse_cars()
        self.save()
        exe, marker = self.root/'tse.exe', self.root/'installation.json'
        pending = self.root/'.bootstrap-pending.json'
        # Windows allows reads through these handles but denies replacement of the open file.
        for locked, expected in ((exe, previous['bootstrap_sha256']), (marker, digest(EXE))):
            with self.subTest(locked=locked.name):
                with locked.open('rb'):
                    self.install_generated(success=False)
                self.assertEqual(self.state(), before)
                self.assertEqual(json.loads(marker.read_bytes()), previous)
                self.assertEqual(digest(exe), expected)
                self.assertFalse(any(self.root.glob('.write-*')))
                journal = json.loads(pending.read_bytes())
                self.assertEqual(journal['previous_sha256'], previous['bootstrap_sha256'])
                self.assertEqual(journal['bootstrap_sha256'], digest(EXE))
        self.install_generated()
        self.assert_upgraded_bootstrap(previous)
        self.assertEqual(self.state()['previous'], before['current'])
        self.call('--install-check', exe=exe)

    def test_launcher_upgrade_rejects_tampering_and_unrelated_pending_identities(self):
        self.stage('old'); self.activate('old')
        before = self.state()
        previous = self.mark_older_bootstrap()
        self.add_sparse_cars()
        self.save()
        exe, marker = self.root/'tse.exe', self.root/'installation.json'
        pending = self.root/'.bootstrap-pending.json'
        original = exe.read_bytes()
        exe.write_bytes(b'Unexpected replacement.\n')
        self.install_generated(success=False)
        self.assertEqual(exe.read_bytes(), b'Unexpected replacement.\n')
        self.assertFalse(pending.exists())
        self.assertEqual(self.state(), before)
        self.assertEqual(json.loads(marker.read_bytes()), previous)
        exe.write_bytes(original)
        for field in ('previous_sha256', 'bootstrap_sha256'):
            with self.subTest(field=field):
                journal = dict(format='tse-bootstrap-pending', schema=1,
                               previous_sha256=previous['bootstrap_sha256'], bootstrap_sha256=digest(EXE))
                journal[field] = 'a'*64
                write_json(pending, journal)
                self.install_generated(success=False)
                self.assertEqual(exe.read_bytes(), original)
                self.assertEqual(json.loads(marker.read_bytes()), previous)
                self.assertEqual(self.state(), before)

    def test_launcher_upgrade_rejects_a_link_even_if_the_recorded_hash_matches(self):
        self.stage('old'); self.activate('old')
        before = self.state()
        previous = self.mark_older_bootstrap()
        self.add_sparse_cars()
        self.save()
        exe = self.root/'tse.exe'
        outside = exe.rename(self.base/'outside.bin')
        try:
            exe.symlink_to(outside)
        except OSError as error:
            self.skipTest('Host cannot create test symlink: '+str(error))
        self.install_generated(success=False)
        self.assertTrue(exe.is_symlink())
        self.assertEqual(digest(outside), previous['bootstrap_sha256'])
        self.assertEqual(json.loads((self.root/'installation.json').read_bytes()), previous)
        self.assertEqual(self.state(), before)

    def test_only_ready_cars_appear_with_their_own_titles_and_model_numbers(self):
        self.add_sparse_cars()
        write_json(self.content/'generation.json', dict(format='tse-generation-evidence', schema=1, ready_cars=[0, 2]))
        self.local['files'].append(record(self.content, 'generation.json'))
        self.add_frontend()
        FrontEndInstallationTests.give_cardat(self, ''.join(
            f'{title}\n{manual}\n200\n3\n2\n0\n' for title in ('FIRST', 'SKIPPED', 'THIRD') for manual in (0, 1)))
        self.stage()
        self.activate()
        installed = self.root/'versions/r1'
        self.assertEqual(json.loads((installed/'version.json').read_bytes())['ready_cars'], [0, 2])
        index = json.loads((installed/'content/_tse_index.json').read_bytes())
        ids = ['s1_auto00', 's1_auto02']
        self.assertEqual([c['title'] for c in index['cars']], ['FIRST', 'THIRD'])
        self.assertEqual(index['games'][0]['cars'], ids)
        for row in index['tracks']:
            self.assertEqual(row['sets'][0]['cars'], ids)
            self.assertEqual(row['sets'][0]['s1_models'], [0, 2])
        check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
        self.assertEqual(check['ready_cars'], [0, 2])
        script = self.base/'sparse.txt'
        script.write_text('expect key s1\naccept\nexpect command launch\nrace\nmenu\nexpect key normal\n'
                          'accept\ntick 0.55\naccept\nexpect screen S1 TRACK ROW\naccept\n'
                          'expect screen S1 CAR ROW\nexpect s1-cars 2\nexpect s1-drivable 1 yes\n'
                          'expect s1-drivable 2 no\nexpect s1-drivable 3 no\nexpect s1-drivable 5 yes\n'
                          'tick 0.55\nright\ntick 1.2\nexpect s1-car 5\naccept\nexpect command launch\n'
                          'expect arg --player-car 2\n', encoding='utf-8')
        self.assertIn('0 failed', self.call('--menu-test', script, exe=self.root/'tse.exe').stdout)

    def test_ready_car_requires_body_cockpit_and_automatic_data_on_each_track(self):
        self.add_sparse_cars()
        manual = synthetic_drive_data(track='MAP2')
        manual['cars'].append(dict(manual['cars'][0], model=2, index=5, automatic=False))
        for name, bad in (('MAP2.scrm', synthetic_track()),
                          ('MAP2.scrm', synthetic_track(models=(0, 2)).replace(b'auto02', b'auto01')),
                          ('MAP2_cockpit.bin', synthetic_cockpit((0, 3))),
                          ('MAP2_drive.json', json.dumps(manual).encode())):
            with self.subTest(name=name):
                path = self.content/name
                old = path.read_bytes()
                path.write_bytes(bad)
                self.local['files'] = [record(self.content, f['path']) for f in self.local['files']]
                self.stage(success=False)
                self.assertFalse(self.root.exists())
                path.write_bytes(old)

    def test_ready_list_rejects_malformed_or_conflicting_declarations(self):
        self.add_sparse_cars()
        for bad in (None, {}, [], [True], ['0'], [0.25], [-1], [6], [0, 0], [2, 0]):
            with self.subTest(ready=bad):
                self.local['ready_cars'] = bad
                self.stage(success=False)
                self.assertFalse(self.root.exists())
        self.local['ready_cars'] = [0, 2]
        write_json(self.content/'generation.json', dict(format='tse-generation-evidence', schema=1, ready_cars=[0]))
        self.local['files'].append(record(self.content, 'generation.json'))
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_props_are_optional_and_match_layout_in_receipt_version_and_index(self):
        from test_animation_integration import synthetic_track as animated
        from test_s1_props import synthetic_props

        self.add_tracks(1, 2)
        row = self.local['tracks'][0]
        (self.content/row['track']).write_bytes(animated()[:-64] + synthetic_track()[-64:])
        row['props'] = 'MAP1_props.bin'
        self.local['files'].append(dict(path=row['props']))
        good = synthetic_props('MAP1')
        for data in (synthetic_props('MAP2'), good[:4]+bytes(4)+good[8:], good[:-1], good):
            (self.content/row['props']).write_bytes(data)
            self.local['files'] = [record(self.content, f['path']) for f in self.local['files']]
            self.stage(success=data == good)
            if data != good:
                self.assertFalse(self.root.exists())
        self.activate()
        version_dir = self.root/'versions/r1'
        version = json.loads((version_dir/'version.json').read_text())
        index = json.loads((version_dir/'content/_tse_index.json').read_text())
        self.assertEqual(version['tracks'][0]['props'], 'content/MAP1_props.bin')
        self.assertNotIn('props', version['tracks'][1])
        self.assertEqual(index['tracks'][0]['sets'][0]['props'], 'MAP1_props.bin')
        self.assertNotIn('props', index['tracks'][1]['sets'][0])
        check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
        self.assertEqual(check['tracks'][0]['prop_models'], 1)
        self.assertEqual(check['tracks'][0]['slalom_gates'], 1)

    def test_upgrade_with_pre_props_bootstrap_keeps_the_old_index_contract(self):
        from test_animation_integration import synthetic_track as animated
        from test_s1_props import synthetic_props

        self.add_tracks(1)
        self.stage()
        self.activate()
        marker = self.root/'installation.json'
        metadata = json.loads(marker.read_text())
        metadata.pop('indexed_props')
        write_json(marker, metadata)
        old = self.root/'versions/r1'
        old_row = json.loads((old/'version.json').read_text())['tracks'][0]
        old_set = json.loads((old/'content/_tse_index.json').read_text())['tracks'][0]['sets'][0]
        row = self.local['tracks'][0]
        row['props'] = 'MAP1_props.bin'
        (self.content/row['props']).write_bytes(synthetic_props('MAP1'))
        (self.content/row['track']).write_bytes(animated()[:-64] + synthetic_track()[-64:])
        self.local['files'].append(dict(path=row['props']))
        self.local['files'] = [record(self.content, f['path']) for f in self.local['files']]
        self.save()
        self.install_generated()
        new = self.root/'versions'/self.state()['current']['id']
        manifest = json.loads((new/'version.json').read_text())
        self.assertIs(manifest['legacy_props'], True)
        self.assertEqual(manifest['tracks'][0], old_row)
        self.assertIn('content/'+row['props'], {f['path'] for f in manifest['files']})
        self.assertEqual(json.loads((new/'content/_tse_index.json').read_text())['tracks'][0]['sets'][0], old_set)
        self.assertEqual(digest(self.root/'tse.exe'), metadata['bootstrap_sha256'])
        check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
        self.assertEqual(check['tracks'][0]['slalom_gates'], 1)
        self.call('--install-rollback', exe=self.root/'tse.exe')
        self.assertEqual(self.state()['current']['id'], 'r1')

    def test_motion_and_pose_ranges_are_bound_to_the_same_track(self):
        from test_animation_integration import synthetic_track as animated
        from test_s1_poses import synthetic_poses
        from test_s1_scenery import synthetic_motion

        self.add_tracks(1, 2)
        for row in self.local['tracks']:
            base = Path(row['track']).stem
            # Keep the animated triangle and atlas, with an actual lap instead of four coincident points.
            (self.content/row['track']).write_bytes(animated()[:-64] + synthetic_track()[-64:])
            row.update(poses=base+'_poses.bin', motion=base+'_motion.bin')
            (self.content/row['poses']).write_bytes(synthetic_poses(base))
            (self.content/row['motion']).write_bytes(synthetic_motion(self.content, base))
            for key in ('poses', 'motion'):
                self.local['files'].append(dict(path=row[key]))

        def refresh():
            self.local['files'] = [record(self.content, f['path']) for f in self.local['files']]

        for name, value in (('MAP2_motion.bin', (self.content/'MAP1_motion.bin').read_bytes()),
                            ('MAP2_poses.bin', synthetic_poses('MAP2', 6)),
                            ('MAP2_poses.bin', synthetic_poses('MAP1'))):
            with self.subTest(name=name):
                path = self.content/name
                old = path.read_bytes()
                path.write_bytes(value)
                refresh()
                self.stage(success=False)
                self.assertFalse(self.root.exists())
                path.write_bytes(old)
        refresh()
        self.stage()
        self.activate()
        check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
        for row in check['tracks']:
            self.assertEqual((row['moving_objects'], row['pose_blocks']), (2, 1))

    def test_one_two_three_tracks_preserve_receipt_order_in_version_index_and_check(self):
        for numbers in ((1,), (2, 1), (3, 1, 2)):
            with self.subTest(numbers=numbers):
                self.add_tracks(*numbers)
                release = f'r{len(numbers)}'
                self.stage(release)
                self.activate(release)
                installed = self.root/'versions'/release
                version = json.loads((installed/'version.json').read_text())
                self.assertEqual((version['schema'], version['content_schema']), (1, 2))
                expected = [{key: 'content/'+value for key, value in row.items()} for row in self.local['tracks']]
                self.assertEqual(version['tracks'], expected)
                # Updates keep the original root executable. Its first-track fields must still work.
                for field in ('track', 'cockpit', 'driving_data', 'cameras'):
                    self.assertEqual(version[field], expected[0][field])
                self.assertNotIn('hud', version)  # the old bootstrap requires GAME_hud.bin if set
                index = json.loads((installed/'content/_tse_index.json').read_text())
                ids = [f's1_map{n}' for n in numbers]
                self.assertEqual(index['games'][0]['tracks'], ids)
                self.assertEqual([entry['id'] for entry in index['tracks']], ids)
                check = json.loads(self.call('--install-check', exe=self.root/'tse.exe').stdout)
                self.assertNotIn('tracks', self.state())
                for n, row, entry, report in zip(numbers, expected, index['tracks'], check['tracks'], strict=True):
                    base = f'MAP{n}'
                    self.assertEqual((entry['base'], entry['variant'], entry['length_m']), (base, 'original', n*40))
                    self.assertEqual(len(entry['sets']), 1)
                    track_set = entry['sets'][0]
                    self.assertEqual(track_set['file'], self.rows[n]['track'])
                    self.assertEqual(track_set['cars'], ['s1_auto00'])
                    self.assertIs(track_set['hd'], True)
                    for field in ('driving_data', 'cameras', 'hud'):
                        self.assertEqual(track_set[field], self.rows[n][field])
                    self.assertEqual(report['track'], row['track'])
                    self.assertEqual(report['driving_data'], row['driving_data'])
                    self.assertEqual(report['cameras']['file'], row['cameras'])
                    self.assertIn(base + ': 2 attract posts', report['cameras']['summary'])
                    self.assertEqual(report['hud']['file'], row['hud'])
                    self.assertIn('radar walls for ' + base, report['hud']['summary'])
        self.assertFalse((self.root/'profiles').exists())

    def test_generated_upgrade_rotates_over_tracks_and_rolls_back_without_changing_saves(self):
        self.stage()
        self.activate()
        legacy = self.state()['current']
        profile = self.root/'profiles/default'
        profile.mkdir(parents=True)
        saves = {name: json.dumps({'invented': name}).encode('ascii')
                 for name in ('settings.json', 'records.json', 's1_profile.json')}
        for name, data in saves.items():
            (profile/name).write_bytes(data)
        self.add_tracks(3, 1, 2)
        self.add_frontend()
        self.save()
        self.install_generated()
        self.assertEqual(self.state()['previous'], legacy)
        exe = self.root/'tse.exe'
        check = json.loads(self.call('--install-check', exe=exe).stdout)
        self.assertEqual(check['frontend']['manifest'], 'content/frontend/S1_frontend.json')
        # The attract sequence uses the installed numbers, independent of receipt order.
        lines = ['expect profile attract 1', 'accept']
        for i, base in enumerate(('MAP1', 'MAP2', 'MAP3', 'MAP1')):
            if i:
                lines += ['race', 'menu', 'expect screen S1 MAIN PAGE', 'tick 32']
            lines += ['expect command launch', 'expect kind s1intro', 'expect arg --track '+base+'.scrm',
                      'expect arg --s1-cameras '+base+'_cameras.json']
        script = self.base/'rotation.txt'
        script.write_text('\n'.join(lines)+'\n', encoding='ascii')
        self.assertIn('0 failed', self.call('--menu-test', script, exe=exe).stdout)
        self.call('--install-rollback', exe=exe)
        self.assertEqual(self.state()['current'], legacy)
        self.assertNotIn('tracks', json.loads(self.call('--install-check', exe=exe).stdout))
        self.assertEqual({p.name: p.read_bytes() for p in profile.iterdir() if p.is_file()}, saves)

    def test_refuse_track_arrays_in_schema_one_and_mixed_or_duplicate_sets_in_schema_two(self):
        for numbers in ((1,), (1, 2), (1, 2, 3)):
            with self.subTest(schema=1, numbers=numbers):
                self.add_tracks(*numbers)
                self.local.update(schema=1, track='MAP1.scrm', cockpit='MAP1_cockpit.bin')
                self.stage(success=False)
                self.assertFalse(self.root.exists())
        self.add_tracks(1, 2, 3)
        rows = self.local.pop('tracks')
        valid = self.local.copy()
        for case, fields in [('missing', {}), ('empty', dict(tracks=[])), ('object', dict(tracks=rows[0])),
                             ('bad row', dict(tracks=[rows[0], 'MAP2.scrm'])),
                             ('duplicate', dict(tracks=[rows[0], rows[1], rows[0]])),
                             ('mixed', dict(tracks=rows, track='MAP1.scrm', cockpit='MAP1_cockpit.bin'))]:
            with self.subTest(schema=2, case=case):
                self.local = dict(valid, **fields)
                self.stage(success=False)
                self.assertFalse(self.root.exists())

    def test_refuse_missing_or_crossed_files_in_second_set(self):
        self.add_tracks(1, 2)
        first, second = self.local['tracks']
        for field in first:
            for case in ('missing', 'crossed'):
                with self.subTest(field=field, case=case):
                    original = second.pop(field)
                    if case == 'crossed':
                        second[field] = first[field]
                    self.stage(success=False)
                    self.assertFalse(self.root.exists())
                    second[field] = original
        for name in ('MAP2_cameras.json', 'MAP2_hud.json', 'MAP2_hud.png'):
            with self.subTest(unlisted=name):
                self.add_tracks(1, 2)
                self.local['files'] = [item for item in self.local['files'] if item['path'] != name]
                self.stage(success=False)
                self.assertFalse(self.root.exists())
        self.add_tracks(1, 2)
        (self.content/'MAP2_drive.json').unlink()
        self.stage(success=False)
        self.assertFalse(self.root.exists())

    def test_refuse_invalid_track_payloads_even_with_matching_filenames_and_hashes(self):
        for name in ('MAP2.scrm', 'MAP2_hd.bin', 'MAP3_hd.png', 'MAP3_cockpit.bin', 'MAP2_drive.json',
                     'MAP3_cameras.json', 'MAP2_hud.json', 'MAP3_hud.bin'):
            with self.subTest(name=name):
                self.add_tracks(1, 2, 3)
                path = self.content/name
                if name.endswith(('_drive.json', '_cameras.json', '_hud.bin')):
                    shutil.copyfile(self.content/('MAP1'+name[4:]), path)
                    if name.endswith('_hud.bin'):
                        # The manifest still claims MAP3, only the radar table names MAP1.
                        manifest = path.with_suffix('.json')
                        data = json.loads(manifest.read_text())
                        data['files'] = [record(self.content, item['path']) for item in data['files']]
                        write_json(manifest, data)
                elif name.endswith('_hud.json'):
                    data = json.loads(path.read_text())
                    data['track'] = 'MAP1'
                    write_json(path, data)
                elif name.endswith('_hd.bin'):
                    # Preserve the table layout but move the rectangle past the edge of the atlas.
                    data = bytearray(path.read_bytes())
                    struct.pack_into('<I', data, 24 + 8, 7)
                    path.write_bytes(data)
                elif name.endswith('_cockpit.bin'):
                    # A complete triangle referring to a fourth vertex that does not exist.
                    data = bytearray(path.read_bytes())
                    struct.pack_into('<I', data, 28 + 256 + 96 + 3*48, 3)
                    path.write_bytes(data)
                else:
                    path.write_bytes(path.read_bytes()[:8])
                self.local['files'] = [record(self.content, item['path']) for item in self.local['files']]
                self.stage(success=False)
                self.assertFalse(self.root.exists())

    def rewrite_installed_version(self, installed, version):
        path = installed/'version.json'
        write_json(path, version)
        staged = self.root/'staged'/(installed.name+'.json')
        for receipt, key in ((self.root/'current.json', 'current'), (staged, 'version')):
            data = json.loads(receipt.read_text())
            data[key]['sha256'] = digest(path)
            write_json(receipt, data)

    def test_check_rejects_mismatched_bootstrap_paths_and_reordered_index(self):
        self.add_tracks(2, 1)
        self.stage()
        self.activate()
        installed = self.root/'versions/r1'
        version = json.loads((installed/'version.json').read_text())
        exe = self.root/'tse.exe'
        for field in ('track', 'cockpit', 'driving_data', 'cameras', 'hud', 'content_schema'):
            with self.subTest(field=field):
                changed = version.copy()
                if field == 'content_schema':
                    del changed[field]
                else:
                    changed[field] = version['tracks'][1][field]
                self.rewrite_installed_version(installed, changed)
                self.call('--install-check', exe=exe, success=False)
        name = version['content_index']
        index = json.loads((installed/name).read_text())
        index['tracks'].reverse()
        index['games'][0]['tracks'].reverse()
        write_json(installed/name, index)
        next(row for row in version['files'] if row['path'] == name).update(record(installed, name))
        self.rewrite_installed_version(installed, version)
        self.call('--install-check', exe=exe, success=False)

    def test_check_and_activation_revalidate_third_track_with_matching_receipts(self):
        self.stage()
        self.activate()
        self.add_tracks(1, 2, 3)
        self.stage('r2')
        self.activate('r2')
        installed = self.root/'versions/r2'
        name = 'content/MAP3_drive.json'
        write_json(installed/name, synthetic_drive_data(track='MAP2'))
        # Update both references so only the driving data reader can spot the crossed track.
        data = json.loads((installed/'version.json').read_text())
        next(row for row in data['files'] if row['path'] == name).update(record(installed, name))
        self.rewrite_installed_version(installed, data)
        exe = self.root/'tse.exe'
        self.call('--install-check', exe=exe, success=False)
        self.call('--install-rollback', exe=exe)
        before = self.state()
        self.assertEqual(before['current']['id'], 'r1')
        self.activate('r2', success=False)
        self.assertEqual(self.state(), before)
        self.call('--install-check', exe=exe)


if __name__ == '__main__':
    unittest.main()
