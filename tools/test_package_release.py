"""Exercise the actual Windows ZIP and the optional installer without any network requests."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from build_generation_payload import generation_files, generation_zip
import check_release_upgrade as upgrade
import package_release

EXE = Path(os.environ.get('TSE_INSTALL_TEST_EXE', '')).resolve()
NOTICES = {
    'licenses/ymfm/LICENSE': '2d2e9213c170a9866c616fa85b6da993a6724e10befc61f468ed9bfb84c4691c',
    'licenses/nvidia-streamline/license.txt': '7b6f23e7d6f3ad6292f9308d2b42cdc3d82ae4e9b2abb55f230279d83bedd43d',
    'licenses/nvidia-streamline/3rd-party-licenses.md': 'cb251639994465f31d2178c16acedf1ff4f9cef1c370a09782ed36d4c86c1dca',
    'bin/nvngx_dlss.license.txt': '3027f23ca5a46dd9cb8183fbd522983a86f64d7daac5982912bf9f214671f294',
}


def invented_notices(build, sdk):
    files = {'bin/nvngx_dlss.license.txt': sdk / 'bin/x64/nvngx_dlss.license.txt',
             'licenses/nvidia-streamline/license.txt': sdk / 'license.txt',
             'licenses/nvidia-streamline/3rd-party-licenses.md': sdk / '3rd-party-licenses.md',
             'licenses/ymfm/LICENSE': build / 'licenses/ymfm/LICENSE'}
    pins = {}
    for name, path in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
        pins[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files, pins


class GenerationPayloadTests(unittest.TestCase):
    def test_release_checks_both_workers_before_creating_output(self):
        standard = {'tools/generate.py': b'# invented generator\n'}
        optional = {'tools/s2/s2_setup.py': b'# invented optional setup\n'}
        s1, s2 = generation_zip(standard), generation_zip(optional)
        other = generation_zip({'tools/preview.py': b'# invented development utility\n'})
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(package_release, 'generation_files', return_value=standard), \
                patch('build_s2_payload.files', return_value={}) as offline, \
                patch('build_s2_payload.gpu_files', return_value=optional):
            self.assertFalse(package_release.check_generation_payloads(b'engine', b'setup' + s1))
            offline.assert_not_called()
            self.assertTrue(package_release.check_generation_payloads(b'engine' + s2, s2 + b'setup' + s1))
            engine = Path(temp) / 'tse.exe'
            output = Path(temp) / 'dist'
            for case, app, setup in (
                ('engine only', s2, b''), ('setup only', b'', s2), ('stale pair', other, other),
                ('duplicate', s2 * 2, s2), ('mixed', s2, other), ('wrong engine', other, s2),
                ('extra worker', s2, s2 + other), ('unexpected preview', other, b''),
                ('extra standard worker', s1, b''),
            ):
                with self.subTest(case=case):
                    engine.write_bytes(b'engine' + app)
                    engine.with_name('tse-setup.exe').write_bytes(b'setup' + s1 + setup)
                    for private in (False, True):
                        with self.assertRaisesRegex(ValueError, 'generation payload'):
                            package_release.package('v0.0.1', output, engine, private_qa=private)
                        self.assertFalse(output.exists())

    def test_developer_worker_requires_explicit_private_packaging_outside_dist(self):
        standard = {'tools/generate.py': b'# invented generator\n'}
        optional = {'tools/s2/s2_setup.py': b'# invented optional setup\n'}
        s1, s2 = generation_zip(standard), generation_zip(optional)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            build, sdk = root / 'build/release', root / 'sdk'
            dist, private = root / 'dist', root / 'dist-private'
            engine = build / 'bin/tse.exe'
            setup = engine.with_name('tse-setup.exe')
            engine.parent.mkdir(parents=True)
            engine.write_bytes(b'engine' + s2)
            setup.write_bytes(b'setup' + s2 + s1)
            for name in ('README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CONTRIBUTING.md', 'tools/install-dlss.ps1'):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
            _, pins = invented_notices(build, sdk)
            with patch.multiple(package_release, ROOT=root, SDK=sdk, NOTICE_HASHES=pins), \
                    patch.multiple(upgrade, ROOT=root, NOTICE_HASHES=pins), \
                    patch.object(package_release, 'generation_files', return_value=standard), \
                    patch('build_s2_payload.files', return_value={}), \
                    patch('build_s2_payload.gpu_files', return_value=optional):
                version = 'v0.0.1'
                for args in ([], ['--engine', str(engine), '--output', str(private)]):
                    with self.assertRaisesRegex(ValueError, '--private-qa'):
                        package_release.main([version, *args])
                with self.assertRaisesRegex(ValueError, 'outside'):
                    package_release.main([version, '--private-qa'])
                blocked = [dist, dist / 'qa', root / 'scratch/../dist/qa']
                if os.name == 'nt':
                    blocked.extend([root / 'DIST', root / 'dist.'])
                for output in blocked:
                    with self.subTest(output=output), self.assertRaisesRegex(ValueError, 'outside'):
                        package_release.package(version, output, engine, private_qa=True)
                self.assertFalse(dist.exists())
                self.assertFalse(private.exists())

                archive = package_release.main([version, '--private-qa', '--engine', str(engine),
                                                '--output', str(private)])
                self.assertEqual(archive.parent, private)
                candidate = upgrade.release(private, root / 'scratch', current=True)
                self.assertEqual((candidate / 'bin/tse.exe').read_bytes(), engine.read_bytes())
                self.assertFalse(dist.exists())

                engine.write_bytes(b'engine')
                setup.write_bytes(b'setup' + s1)
                release = package_release.main([version])
                self.assertEqual(release.parent, dist)
                with ZipFile(release) as archive:
                    self.assertEqual(archive.read('bin/tse-setup.exe'), setup.read_bytes())

    def test_private_output_checks_directory_links_in_both_directions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / 'project'
            dist = project / 'dist'
            alias = root / 'alias'
            project.mkdir()
            try:
                alias.symlink_to(project, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f'Directory symlinks unavailable ({exc.errno})')
            with patch.object(package_release, 'ROOT', project):
                def reject(output):
                    with self.assertRaisesRegex(ValueError, 'outside'):
                        package_release.package('v0.0.1', output, project / 'unused.exe', private_qa=True)

                reject(alias / 'dist/qa')
                if os.name == 'nt':
                    reject(alias / 'dist./qa')
                dist.mkdir()
                (root / 'scratch').mkdir()
                (dist / 'outside').symlink_to(root / 'scratch', target_is_directory=True)
                reject(dist / 'outside/qa')

    def test_exact_locked_sources_and_recipes(self):
        payload = generation_zip(generation_files())
        self.assertEqual(payload, generation_zip(generation_files()))
        with ZipFile(io.BytesIO(payload)) as archive:
            recipes = [name for name in archive.namelist() if name.startswith('tools/recipes/')]
            self.assertEqual(len(recipes), 2)
            for name in ('veg_preview.py', 'scrdat.py', 'physics_data.py', 'physics_decode.py'):
                self.assertNotIn('tools/' + name, archive.namelist())
            for name in recipes:
                lock = json.loads(archive.read(name))['tools']
                self.assertCountEqual(archive.namelist(), [*recipes, *('tools/' + key for key in lock)])
                for script, digest in lock.items():
                    self.assertEqual(hashlib.sha256(archive.read('tools/' + script)).hexdigest(), digest)
            for name in archive.namelist():
                self.assertEqual(archive.read(name), (package_release.ROOT / name).read_bytes())

    def test_build_rejects_a_development_preview_even_if_both_recipes_pin_it(self):
        with tempfile.TemporaryDirectory() as temp:
            tools = Path(temp) / 'tools'
            with ZipFile(io.BytesIO(generation_zip(generation_files()))) as archive:
                archive.extractall(temp)
            preview = tools / 'veg_preview.py'
            preview.write_bytes(b'# invented preview script\n')
            for path in (tools / 'recipes').glob('*.json'):
                recipe = json.loads(path.read_bytes())
                recipe['tools'][preview.name] = hashlib.sha256(preview.read_bytes()).hexdigest()
                path.write_text(json.dumps(recipe), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Unreviewed setup source list: veg_preview'):
                generation_files(tools)

    def test_build_rejects_changed_source_and_conflicting_locks(self):
        with tempfile.TemporaryDirectory() as temp:
            tools = Path(temp) / 'tools'
            with ZipFile(io.BytesIO(generation_zip(generation_files()))) as archive:
                archive.extractall(temp)
            recipe_path = next((tools/'recipes').glob('*.json'))
            original = recipe_path.read_bytes()
            recipe = json.loads(original)
            recipe['inputs'].reverse()
            recipe_path.write_text(json.dumps(recipe), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'input identities or order'):
                generation_files(tools)
            recipe_path.write_bytes(original)
            worker = tools / 's1_generation_worker.py'
            worker.write_bytes(b'changed source\n')
            with self.assertRaisesRegex(ValueError, 's1_generation_worker.py'):
                generation_files(tools)
            path = next((tools / 'recipes').glob('*.json'))
            recipe = json.loads(path.read_bytes())
            recipe['tools'][worker.name] = hashlib.sha256(worker.read_bytes()).hexdigest()
            path.write_text(json.dumps(recipe), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'disagree'):
                generation_files(tools)

    def test_release_requires_the_current_companion(self):
        with tempfile.TemporaryDirectory() as temp:
            engine = Path(temp) / 'tse.exe'
            engine.write_bytes(b'engine')
            output = Path(temp) / 'dist'
            with self.assertRaisesRegex(ValueError, 'tse-setup.exe'):
                package_release.package('v0.0.1', output, engine)
            engine.with_name('tse-setup.exe').write_bytes(b'old setup')
            with self.assertRaisesRegex(ValueError, 'generation payload'):
                package_release.package('v0.0.1', output, engine)
            payload = generation_zip(generation_files())
            engine.with_name('tse-setup.exe').write_bytes(payload + payload)
            with self.assertRaisesRegex(ValueError, 'generation payload'):
                package_release.package('v0.0.1', output, engine)
            self.assertFalse(output.exists())

    def test_incorrect_notices_are_rejected_before_publication(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            engine = root / 'bin/tse.exe'
            engine.parent.mkdir()
            engine.write_bytes(b'engine')
            engine.with_name('tse-setup.exe').write_bytes(generation_zip(generation_files()))
            sdk = root / 'sdk'
            self.assertEqual(NOTICES, package_release.NOTICE_HASHES)
            files, pins = invented_notices(root, sdk)
            with patch.object(package_release, 'SDK', sdk), patch.object(package_release, 'NOTICE_HASHES', pins):
                for name, path in files.items():
                    with self.subTest(name=name):
                        path.write_bytes(b'wrong notice')
                        with self.assertRaisesRegex(ValueError, 'Incorrect release notice: ' + name):
                            package_release.package('v0.0.1', root / 'dist', engine)
                        self.assertFalse((root / 'dist').exists())
                        path.write_bytes(name.encode())


class ReleaseUpgradeTests(unittest.TestCase):
    def test_changed_zip_fails_before_extraction_and_keeps_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root/'source'
            source.mkdir()
            archive = source/'candidate.zip'
            with ZipFile(archive, 'x') as output:
                output.writestr('title.txt', b'Invented package')
            checksum = upgrade.digest(archive)
            (source/'SHA256SUMS.txt').write_text(f'{checksum}  {archive.name}', encoding='ascii')
            upgrade.reject_changed_zip(source, root)
            self.assertEqual(upgrade.digest(archive), checksum)
            self.assertNotEqual(upgrade.digest(root/'changed package'/archive.name), checksum)
            self.assertFalse((root/'changed package/candidate').exists())

    def test_failed_profile_comparison_still_restores_the_inactive_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            inactive = root/'versions/first/version.json'
            inactive.parent.mkdir(parents=True)
            inactive.write_bytes(b'{"example": 1}')
            state = dict(current=dict(id='second'), previous=dict(id='first', sha256=upgrade.digest(inactive)))
            (root/'current.json').write_text(json.dumps(state), encoding='ascii')
            (root/'installation.json').write_bytes(b'{}')
            (root/'tse.exe').write_bytes(b'invented launcher')
            profiles = root/'profiles'
            profiles.mkdir()
            slot = profiles/'slot.json'
            slot.write_bytes(b'{"original": true}')
            saved = upgrade.profile_snapshot(profiles)
            with self.assertRaisesRegex(ValueError, 'changed a player profile'):
                with upgrade.changed_inactive_manifest(root, state, saved):
                    self.assertNotEqual(upgrade.digest(inactive), state['previous']['sha256'])
                    slot.write_bytes(b'{"unexpected": true}')
            self.assertEqual(upgrade.digest(inactive), state['previous']['sha256'])

    def test_rollback_requires_the_previous_receipt_and_generated_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            originals = root/'originals'
            originals.mkdir()
            (originals/'input.dat').write_bytes(b'invented input')

            def record(path):
                return dict(path=path.name, size=path.stat().st_size, sha256=upgrade.digest(path))

            def prepare(name, data):
                source = root/name
                source.mkdir()
                (source/'track.bin').write_bytes(data)
                (source/'unlisted.bin').write_bytes(b'unrelated')
                manifest = dict(recipe=dict(id=name), tracks=[{}], files=[record(source/'track.bin')],
                                originals=[record(originals/'input.dat')])
                (source/'content.json').write_text(json.dumps(manifest), encoding='utf-8')
                return upgrade.prepare_content(source, originals, root, name + '-copy')

            past = prepare('past', b'first')
            latest = prepare('latest', b'later')
            self.assertEqual((past.directory/'track.bin').read_bytes(), b'first')
            self.assertEqual((latest.directory/'track.bin').read_bytes(), b'later')
            self.assertFalse((past.directory/'unlisted.bin').exists())
            version = root/'installed'
            (version/'content').mkdir(parents=True)
            (version/'content/track.bin').write_bytes(b'first')
            (version/'content/_tse_index.json').write_bytes(b'{"tracks":[{}]}')
            installed = dict(content_manifest_sha256=past.receipt, recipe=past.manifest['recipe'],
                             originals=past.manifest['originals'],
                             files=[dict(past.manifest['files'][0], path='content/track.bin')])
            upgrade.verify_content('Rollback', version, installed, past)
            with self.assertRaisesRegex(ValueError, 'wrong content receipt'):
                upgrade.verify_content('Rollback', version, installed, latest)
            crossed = dict(installed, files=[dict(latest.manifest['files'][0], path='content/track.bin')])
            with self.assertRaisesRegex(ValueError, 'generated content inventory'):
                upgrade.verify_content('Rollback', version, crossed, past)
            (version/'content/extra.bin').write_bytes(b'new recipe only')
            with self.assertRaisesRegex(ValueError, 'unexpected or missing'):
                upgrade.verify_content('Rollback', version, installed, past)

    def test_profile_comparison_includes_nested_files_and_backups(self):
        with tempfile.TemporaryDirectory() as temp:
            profile = Path(temp)
            (profile/'ghosts').mkdir()
            (profile/'settings.json').write_bytes(b'{"audio":{"enhanced_audio":false}}')
            expected = upgrade.seed_profile(profile)
            for name in ('ghosts/test.bin', 's1_ghost_t1.s1gh.bak', 'settings.json'):
                with self.subTest(name=name):
                    path = profile/name
                    saved = path.read_bytes()
                    path.write_bytes(b'X' * len(saved))
                    self.assertNotEqual(upgrade.profile_snapshot(profile), expected)
                    path.write_bytes(saved)
                    self.assertEqual(upgrade.profile_snapshot(profile), expected)


@unittest.skipUnless(os.name == 'nt' and EXE.is_file(), 'Set TSE_INSTALL_TEST_EXE to the native build')
class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix='release test ')
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        # This temporary package also exercises opt-in binaries supplied for private QA.
        cls.path = package_release.package('v0.0.1', cls.root, EXE, private_qa=True)

    def test_exact_members_notices_and_checksum(self):
        expected = {'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CONTRIBUTING.md',
                    'bin/tse.exe', 'bin/tse-setup.exe', 'Install-DLSS.ps1', *NOTICES}
        with ZipFile(self.path) as archive:
            self.assertCountEqual(archive.namelist(), expected)
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read('bin/tse.exe'), EXE.read_bytes())
            setup = archive.read('bin/tse-setup.exe')
            self.assertEqual(setup, EXE.with_name('tse-setup.exe').read_bytes())
            self.assertIn(generation_zip(generation_files()), setup)
            for name, digest in NOTICES.items():
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
        sha = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.assertEqual((self.root / 'SHA256SUMS.txt').read_bytes(),
                         f'{sha}  the-screamer-experience-v0.0.1-win64.zip\r\n'.encode('ascii'))

    def test_current_zip_rejects_extra_worker_even_with_matching_checksum(self):
        extra = generation_zip({'tools/preview.py': b'# invented development utility\n'})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'source'
            source.mkdir()
            changed = source / self.path.name
            with ZipFile(self.path) as original, ZipFile(changed, 'x') as output:
                for name in original.namelist():
                    data = original.read(name)
                    output.writestr(name, data + extra if name == 'bin/tse.exe' else data)
            (source / 'SHA256SUMS.txt').write_text(f'{upgrade.digest(changed)}  {changed.name}', encoding='ascii')
            with self.assertRaisesRegex(ValueError, 'generation payload'):
                upgrade.release(source, root, current=True)
            self.assertFalse((root / 'candidate').exists())

    def test_optional_install(self):
        with ZipFile(self.path) as archive:
            archive.extractall(self.root)
        script = self.root / 'Install-DLSS.ps1'
        runtime = ('sl.interposer.dll', 'sl.common.dll', 'sl.dlss.dll', 'nvngx_dlss.dll')
        sdk = self.root / 'fixture.zip'
        with ZipFile(sdk, 'x') as fixture:
            for name in (*runtime, 'extra.dll'):
                fixture.writestr('bin/x64/' + name, name.encode())
            fixture.writestr('bin/x64/development/sl.common.dll', b'development')

        def install():
            return subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                   '-File', script, '-Archive', sdk], cwd=self.root, timeout=30,
                                  capture_output=True, text=True, errors='replace')

        folder = self.root / 'bin'
        original = set(folder.iterdir())
        rejected = install()
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn('SHA-256 mismatch', rejected.stderr)
        self.assertEqual(set(folder.iterdir()), original)

        # Only the isolated test copy trusts this invented SDK. The shipping script has no pin override.
        pin = '32041e51db0cab709a271b72a352281b690c2abbd669a827809401a5dd23956b'
        self.assertIn(pin, (package_release.ROOT / 'tools/fetch_streamline.ps1').read_text(encoding='utf-8'))
        script.write_bytes(script.read_bytes().replace(pin.encode(), hashlib.sha256(sdk.read_bytes()).hexdigest().encode()))
        result = install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(folder.iterdir()), original | {folder / name for name in runtime})
        for name in runtime:
            self.assertEqual((folder / name).read_bytes(), name.encode())
        existing = folder / 'sl.common.dll'
        existing.write_bytes(b'keep this file')
        self.assertNotEqual(install().returncode, 0)
        self.assertEqual(existing.read_bytes(), b'keep this file')
