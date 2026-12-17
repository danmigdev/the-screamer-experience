"""Synthetic Real-ESRGAN resource, no-fallback and GPU-guard tests; no GPU inference."""
import copy
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parent))
from PIL import Image
import s1_generate as generation
import s1_gpu as gpu
import s1_upscaler as upscale
import test_s1_generate as generation_tests


def sample(**changes):
    value = dict(vram_mib=1000.,temperature_c=45.,power_w=30.,free_ram_gib=32.,
                 name='Synthetic GPU',driver_version='test',gpu_index=1)
    value.update(changes)
    return value


def resources(root):
    root.mkdir()
    spec = {'backend':'upscayl-ncnn-vulkan','distribution':'Upscayl 2.15.0 portable',
            'model':'upscayl-standard-4x','settings':dict(upscale.SETTINGS),'files':[]}
    for name in sorted(upscale.RESOURCE_FILES):
        path = root/name; path.parent.mkdir(exist_ok=True)
        path.write_bytes(('Synthetic non-executable resource '+name+'\n').encode())
        spec['files'].append(dict(path=name,size=path.stat().st_size,sha256=upscale.digest(path)))
    return spec


class UpscalerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tse-upscale-test-')
        self.root = Path(self.temp.name)
        self.source = self.root/'resources'
        self.spec = resources(self.source)
        self.adapter = gpu.Adapter('Synthetic GPU', '4433221188776655', 0x10de, 'GPU-selected')

    def tearDown(self): self.temp.cleanup()

    def test_exact_resources_are_required_and_unlisted_files_not_staged(self):
        (self.source/'bin/unapproved.dll').write_bytes(b'Do not copy unknown files.\n')
        staged = upscale.stage_resources(self.source,self.root/'staged',self.spec)
        self.assertEqual({p.relative_to(staged).as_posix() for p in staged.rglob('*') if p.is_file()},upscale.RESOURCE_FILES)
        upscale.verify_resources(staged,self.spec)
        self.assertFalse((staged/'bin/vcomp140d.dll').exists())

    def test_missing_or_changed_model_cannot_fallback(self):
        (self.source/'models/upscayl-standard-4x.bin').write_bytes(b'Changed weights.\n')
        with mock.patch.object(subprocess,'Popen') as process, self.assertRaises(ValueError):
            upscale.stage_resources(self.source,self.root/'staged',self.spec)
        process.assert_not_called()
        self.assertFalse((self.root/'staged').exists())
        with self.assertRaisesRegex(ValueError,'No CPU fallback'):
            upscale.verify_resources(self.root/'missing',self.spec)

    def test_resource_paths_duplicates_hashes_and_setting_types_rejected(self):
        for change in ('escape','duplicate','hash','tile','bool'):
            with self.subTest(change=change):
                spec = copy.deepcopy(self.spec)
                if change == 'escape': spec['files'][0]['path'] = '../outside.exe'
                elif change == 'duplicate': spec['files'][0] = dict(spec['files'][1])
                elif change == 'hash': spec['files'][0]['sha256'] = 'bad'
                elif change == 'tile': spec['settings']['tile'] = 0
                else: spec['settings']['gpu'] = False
                with self.assertRaises(ValueError): upscale.validate_spec(spec)

    def test_command_pins_model_tile_threads_scale_and_device(self):
        command = upscale.command(self.source,self.spec,self.root/'in',self.root/'out',1)
        for flag,value in (('-t','128'),('-j','1:1:1'),('-g','1'),('-z','4'),('-s','4'),('-n','upscayl-standard-4x')):
            self.assertEqual(command[command.index(flag)+1],value)
        self.assertNotIn('-x',command)
        for index in (-1, True, None):
            with self.assertRaises(ValueError):
                upscale.command(self.source,self.spec,self.root/'in',self.root/'out',index)

    def test_adapter_selected_by_luid_with_independent_backend_and_monitor_ids(self):
        chosen = gpu.Adapter('Synthetic GPU', '0000000000abcdef', 0x10de, 'GPU-fake')
        other = gpu.Adapter('Another GPU', '1234567890ffffff', 0x10de, 'GPU-other')
        self.assertEqual(gpu.select([chosen,other],chosen.luid), chosen)
        self.assertEqual(gpu.select([other,chosen],chosen.luid), chosen)
        self.assertEqual(gpu.select([chosen],None), chosen)
        listing = '[0 Another GPU]  queueC=0\n[1 Synthetic GPU]  queueC=3\nError: Invalid GPU Device\n'
        with mock.patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],0xffffffff,listing)):
            self.assertEqual(gpu.inspect_backend(self.source,chosen.name), 1)
        with mock.patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],1,listing)):
            with self.assertRaises(ValueError):
                gpu.inspect_backend(self.source,chosen.name)
        self.assertNotIn('uuid',upscale.identity(self.spec,sample())['device'])

    def test_ambiguous_missing_or_unmonitored_adapters_fail_closed(self):
        first = gpu.Adapter('Example', '1000000000000000', 0x10de, 'GPU-one')
        twin = gpu.Adapter('Example', '2000000000000000', 0x10de, 'GPU-two')
        other = gpu.Adapter('Other', '3000000000000000', 0x1002, 'GPU-three')
        for adapters,luid in (([],None), ([first,twin],None), ([first,twin],first.luid), ([first],twin.luid),
                              ([first,other],other.luid), ([first,first],first.luid), ([first],'bad')):
            with self.subTest(luid=luid), self.assertRaises(ValueError):
                gpu.select(adapters,luid)
        for log in ('', '[0 Other]  queueC=0', '[1 Example]  queueC=0',
                    '[0 Example]  queueC=0\n[1 Example]  queueC=0', '[0 Example]  queueC=0\n[0 Other]  queueC=0'):
            with self.subTest(log=log), self.assertRaises(ValueError):
                gpu.backend_index(log,first.name)

    @unittest.skipUnless(os.name=='nt','Windows RAM measurements')
    def test_monitor_must_return_the_selected_uuid(self):
        with mock.patch.object(subprocess,'check_output',return_value='250,40,25,Synthetic GPU,test,GPU-first') as query:
            self.assertEqual(upscale.probe('GPU-first')['name'],'Synthetic GPU')
            self.assertIn('--id=GPU-first',query.call_args.args[0])
            with self.assertRaises(RuntimeError):
                upscale.probe('GPU-second')
        error = subprocess.CalledProcessError(1,['nvidia-smi','--id=GPU-private'])
        with mock.patch.object(subprocess,'check_output',side_effect=error), self.assertRaises(RuntimeError) as failure:
            upscale.probe('GPU-private')
        self.assertNotIn('GPU-private',str(failure.exception))

    def test_resource_gate_thresholds_and_invalid_measurements(self):
        for change in ({'vram_mib':10001},{'temperature_c':83},{'free_ram_gib':7.9},
                       {'power_w':186},{'power_w':float('nan')}):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                upscale.ResourceGate().check(sample(**change),0,starting=True)
        upscale.ResourceGate().check(sample(vram_mib=10000,temperature_c=82,free_ram_gib=8),0,starting=True)

    def test_stale_gpu_pid_is_ignored_only_when_proven_exited(self):
        responses = ['"python.exe","44","Console","1","1 K"\n', '44, [Not Found]\n']
        with mock.patch.object(upscale.subprocess,'check_output',side_effect=responses), \
             mock.patch.object(upscale,'process_alive',return_value=False):
            upscale.check_exclusive(self.adapter)
        with mock.patch.object(upscale.subprocess,'check_output',side_effect=responses), \
             mock.patch.object(upscale,'process_alive',return_value=True), self.assertRaisesRegex(RuntimeError,'PID 44'):
            upscale.check_exclusive(self.adapter)

    def test_verified_desktop_requires_exact_path_and_bytes(self):
        image = self.root/'RustDesk.exe'
        image.write_bytes(b'Synthetic desktop image, never executed.\n')
        allowed = {str(image.resolve()).casefold(): upscale.digest(image)}
        with mock.patch.object(upscale, 'VERIFIED_DESKTOP_IMAGES', allowed):
            self.assertTrue(upscale.desktop_context(str(image)))
            other = self.root/'elsewhere'/'RustDesk.exe'
            other.parent.mkdir(); other.write_bytes(image.read_bytes())
            self.assertFalse(upscale.desktop_context(str(other)))
            image.write_bytes(b'Changed desktop image.\n')
            self.assertFalse(upscale.desktop_context(str(image)))
            self.assertFalse(upscale.desktop_context('RustDesk.exe'))

    def test_desktop_exception_does_not_allow_other_gpu_jobs(self):
        image = self.root/'RustDesk.exe'
        image.write_bytes(b'Synthetic desktop image, never executed.\n')
        allowed = {str(image.resolve()).casefold(): upscale.digest(image)}
        responses = ['"python.exe","44","Console","1","1 K"\n',
                     '12, '+str(image)+'\n44, unknown-compute.exe\n']
        with mock.patch.object(upscale, 'VERIFIED_DESKTOP_IMAGES', allowed), \
             mock.patch.object(upscale.subprocess, 'check_output', side_effect=responses), \
             mock.patch.object(upscale, 'process_alive', return_value=True), self.assertRaisesRegex(RuntimeError, 'PID 44'):
            upscale.check_exclusive(self.adapter)

    def test_windows_shell_host_is_desktop_context(self):
        responses = ['"python.exe","44","Console","1","1 K"\n',
                     '44, C:\\Windows\\System32\\ShellHost.exe\n']
        with mock.patch.object(upscale.subprocess, 'check_output', side_effect=responses), \
             mock.patch.object(upscale, 'process_alive', return_value=True):
            upscale.check_exclusive(self.adapter)
        self.assertFalse(upscale.desktop_context('C:\\Tools\\ShellHostHelper.exe'))

    def test_only_running_engines_on_selected_adapter_count(self):
        def snapshot(running, other):
            return gpu.engine_times(self.adapter.luid, {'21','33'}, [
                ('pid_21_luid_0x55667788_0x11223344_phys_0_eng_0_engtype_3D', 0, 40),
                ('pid_21_luid_0x00000000_0x11223344_phys_0_eng_0_engtype_3D', 0, other),
                ('pid_33_luid_0x55667788_0x11223344_phys_0_eng_1_engtype_Compute', 1, running)])
        before = snapshot(41, 22)
        self.assertEqual(gpu.active_engines(before, snapshot(41, 144)), set())
        self.assertEqual(gpu.active_engines(before, snapshot(42, 144)), {'33'})
        for stale in (snapshot(40, 22), {'21': {}}, {}):
            with self.assertRaisesRegex(RuntimeError,'GPU activity unavailable'):
                gpu.active_engines(before, stale)
        for status, value in ((2, 1), (0, -1)):
            with self.assertRaisesRegex(RuntimeError,'invalid engine sample'):
                gpu.engine_times(self.adapter.luid, {'21'}, [
                    ('pid_21_luid_0x55667788_0x11223344_phys_0_eng_0_engtype_Copy',status,value)])

    def test_idle_process_passes_but_active_or_unverified_work_blocks(self):
        for active, identity, error in ((set(), [True, True], None), ({'44'}, [True, True], 'GPU job'),
                                        (set(), [False], 'activity unavailable'),
                                        (set(), [True, False], 'process list changed')):
            with self.subTest(error=error), mock.patch.object(upscale.subprocess,'check_output',
                    side_effect=['', '44, synthetic.exe\n']) as commands, \
                    mock.patch.object(upscale,'process_alive',return_value=True), \
                    mock.patch.object(upscale,'same_process',side_effect=identity), \
                    mock.patch.object(gpu,'active_processes',return_value=active) as measured:
                if error:
                    with self.assertRaisesRegex(RuntimeError,error):
                        upscale.check_exclusive(self.adapter)
                else:
                    upscale.check_exclusive(self.adapter)
                    measured.assert_called_once_with(self.adapter.luid, {'44':'synthetic.exe'})
                self.assertIn('--id=GPU-selected', commands.call_args.args[0])

    def test_missing_counters_and_concurrent_engine_fail_closed(self):
        with mock.patch.object(upscale.subprocess, 'check_output', return_value='"tse.exe","44"\n'), \
             self.assertRaisesRegex(RuntimeError,'serial GPU turn'):
            upscale.check_exclusive(self.adapter)
        with mock.patch.object(upscale.subprocess, 'check_output', side_effect=['', '44, synthetic.exe\n']), \
             mock.patch.object(upscale,'process_alive',return_value=True), \
             mock.patch.object(upscale,'same_process',return_value=True), \
             mock.patch.object(gpu,'active_processes',side_effect=OSError('unavailable')), \
             self.assertRaisesRegex(RuntimeError,'GPU activity unavailable'):
            upscale.check_exclusive(self.adapter)

    def test_invalid_gpu_pid_cannot_be_assumed_exited(self):
        self.assertTrue(upscale.process_alive('N/A'))
        self.assertTrue(upscale.process_alive(-1))

    def test_sustained_power_limit_and_recovery(self):
        gate = upscale.ResourceGate()
        gate.check(sample(power_w=190),1)
        gate.check(sample(power_w=190),15)
        with self.assertRaises(RuntimeError): gate.check(sample(power_w=190),16)
        gate.check(sample(power_w=100),17)
        gate.check(sample(power_w=190),18)

    def test_real_esrgan_is_default_and_cpu_requires_explicit_profile(self):
        self.assertEqual(generation.RECIPE_PATH.name,'s1_tracks_realesrgan_v31.json')
        default = generation.load_recipe()
        cpu = generation.load_recipe(generation.CPU_RECIPE_PATH)
        self.assertEqual(default['hd_mode'],'realesrgan-x4')
        self.assertEqual(cpu['hd_mode'],'cpu-bicubic-x4')
        for profile in (default, cpu):
            args = generation.stage_arguments('export', self.root, self.root, self.root, profile)
            self.assertIn('--no-surfaces', args)
            self.assertIn('--no-terrain-blend', args)
            self.assertIn('--no-waterfalls', args)
            self.assertNotIn('--no-anim', args)
        real_args = generation.stage_arguments('hd',self.root,self.root,self.root,default,self.source)
        cpu_args = generation.stage_arguments('hd',self.root,self.root,self.root,cpu)
        self.assertNotIn('--cpu-upscale',real_args)
        self.assertNotIn('--base-pack',real_args)
        self.assertNotIn('--cache',real_args)
        self.assertIn('--cpu-upscale',cpu_args)
        for args in (real_args, cpu_args):  # the track's material file names the materials of the design classes
            self.assertEqual(args[args.index('--mlb')+1], str(self.root/'MAP1H'/'MAP1.MLB'))
        with self.assertRaises(ValueError): generation.stage_arguments('hd',self.root,self.root,self.root,default)

    def test_historical_cpu_lock_is_not_silently_rewritten(self):
        with self.assertRaisesRegex(ValueError,'historical'):
            generation.load_recipe(generation.TOOLS/'recipes/s1_map1_cpu_v1.json')

    def test_default_missing_resources_fails_before_extraction(self):
        with mock.patch.object(generation.archives,'extract') as extract, mock.patch.object(generation,'run_stage') as stage:
            with self.assertRaisesRegex(ValueError,'Real-ESRGAN resources'):
                generation.generate(self.root/'originals',self.root/'out',upscaler_dir=self.root/'missing')
        extract.assert_not_called(); stage.assert_not_called()
        self.assertFalse((self.root/'out').exists())

    def make_images(self):
        source,dest = self.root/'inputs',self.root/'outputs'
        source.mkdir(); dest.mkdir()
        Image.new('RGB',(4,5),(100,70,20)).save(source/'0000.png')
        return source,dest

    def fake_process(self,args,**kwargs):
        source = Path(args[args.index('-i')+1]); destination = Path(args[args.index('-o')+1])
        with Image.open(source/'0000.png') as image: image.resize((16,20)).save(destination/'0000.png')
        kwargs['stdout'].write('[0 Another GPU]  queueC=0\n[1 Synthetic GPU]  queueC=2\n')
        process = mock.Mock()
        process.poll.side_effect = [None,0,0]
        process.returncode = 0
        return process

    def test_guarded_output_and_report_without_real_inference(self):
        source,dest = self.make_images()
        adapter = gpu.Adapter('Synthetic GPU','0011223344556677',0x10de,'GPU-synthetic')
        session = mock.Mock(device=sample(),adapter=adapter,gate=upscale.ResourceGate())
        with mock.patch.object(upscale,'OwnedJob'), mock.patch.object(upscale,'probe',return_value=sample()) as probe, \
             mock.patch.object(upscale.subprocess,'Popen',side_effect=self.fake_process) as process, \
             mock.patch.object(upscale.time,'sleep'):
            result = upscale.run(self.source,self.spec,source,dest,session,self.root/'run.json')
        self.assertEqual(result['model'],self.spec['model'])
        self.assertEqual(result['device']['gpu_index'],1)
        self.assertEqual(probe.call_args_list,[mock.call(adapter.uuid),mock.call(adapter.uuid)])
        self.assertEqual(process.call_args.args[0][process.call_args.args[0].index('-g')+1], '1')
        self.assertEqual(json.loads((self.root/'run.json').read_text())['status'],'PASS')
        self.assertEqual(process.call_args.kwargs['cwd'],self.root.resolve())

    def test_backend_reordering_prevents_publication(self):
        source,dest = self.make_images()
        adapter = gpu.Adapter('Synthetic GPU','0011223344556677',0x10de,'GPU-synthetic')
        session = mock.Mock(device=sample(gpu_index=0),adapter=adapter,gate=upscale.ResourceGate())
        with mock.patch.object(upscale,'OwnedJob'), mock.patch.object(upscale,'probe',return_value=sample()), \
             mock.patch.object(upscale.subprocess,'Popen',side_effect=self.fake_process), mock.patch.object(upscale.time,'sleep'), \
             self.assertRaisesRegex(ValueError,'device order changed'):
            upscale.run(self.source,self.spec,source,dest,session,self.root/'run.json')
        self.assertEqual(json.loads((self.root/'run.json').read_text())['status'],'FAIL')

    def test_running_job_is_stopped_if_selected_ordinal_points_elsewhere(self):
        source,dest = self.make_images()
        adapter = gpu.Adapter('Synthetic GPU','0011223344556677',0x10de,'GPU-synthetic')
        session = mock.Mock(device=sample(),adapter=adapter,gate=upscale.ResourceGate())
        process = mock.Mock()
        process.poll.return_value = None
        def start(*args,**kwargs):
            kwargs['stdout'].write('[1 Unexpected GPU]  queueC=0\n')
            kwargs['stdout'].flush()
            return process
        with mock.patch.object(upscale,'OwnedJob'), mock.patch.object(upscale,'probe',return_value=sample()), \
             mock.patch.object(upscale.subprocess,'Popen',side_effect=start), self.assertRaisesRegex(ValueError,'order changed'):
            upscale.run(self.source,self.spec,source,dest,session,self.root/'run.json')
        process.kill.assert_called_once()

    def test_preflight_hold_never_starts_a_process(self):
        source,dest = self.make_images()
        session = mock.Mock(device=sample(),gate=upscale.ResourceGate())
        with mock.patch.object(upscale,'probe',return_value=sample(temperature_c=90)), \
             mock.patch.object(upscale.subprocess,'Popen') as process, self.assertRaises(RuntimeError):
            upscale.run(self.source,self.spec,source,dest,session,self.root/'run.json')
        process.assert_not_called()
        self.assertEqual(list(dest.iterdir()),[])
        self.assertEqual(json.loads((self.root/'run.json').read_text())['status'],'FAIL')

    def test_inference_failure_does_not_run_another_backend(self):
        source,dest = self.make_images()
        session = mock.Mock(device=sample(),gate=upscale.ResourceGate())
        process = mock.Mock(returncode=7)
        process.poll.return_value = 7
        with mock.patch.object(upscale,'OwnedJob'), mock.patch.object(upscale,'probe',return_value=sample()), \
             mock.patch.object(upscale.subprocess,'Popen',return_value=process) as start, self.assertRaises(RuntimeError):
            upscale.run(self.source,self.spec,source,dest,session,self.root/'run.json')
        self.assertEqual(start.call_count,1)
        self.assertEqual(list(dest.iterdir()),[])

    def test_missing_and_wrong_sized_output_are_rejected(self):
        source,dest = self.make_images()
        session = mock.Mock(device=sample(),gate=upscale.ResourceGate())
        process = mock.Mock(returncode=0); process.poll.return_value = 0
        with mock.patch.object(upscale,'OwnedJob'), mock.patch.object(upscale,'probe',return_value=sample()), \
             mock.patch.object(upscale.subprocess,'Popen',return_value=process), self.assertRaises(ValueError):
            upscale.run(self.source,self.spec,source,dest,session,self.root/'run.json')
        self.assertEqual(json.loads((self.root/'run.json').read_text())['status'],'FAIL')

    def test_mid_inference_hold_stops_owned_process_without_retry(self):
        source,dest = self.make_images()
        session = mock.Mock(device=sample(),gate=upscale.ResourceGate())
        process = mock.Mock(returncode=None); process.poll.return_value = None
        with mock.patch.object(upscale,'OwnedJob') as job, \
             mock.patch.object(upscale,'probe',side_effect=[sample(),sample(temperature_c=90)]), \
             mock.patch.object(upscale.subprocess,'Popen',return_value=process) as start, self.assertRaises(RuntimeError):
            upscale.run(self.source,self.spec,source,dest,session,self.root/'run.json')
        self.assertEqual(start.call_count,1)
        process.kill.assert_called_once(); process.wait.assert_called_once_with(timeout=15)
        job.return_value.__exit__.assert_called_once()
        self.assertEqual(json.loads((self.root/'run.json').read_text())['status'],'FAIL')

    def test_ownership_assignment_failure_kills_and_waits(self):
        job = upscale.OwnedJob(); job.handle = 123; job.kernel = mock.Mock()
        job.kernel.AssignProcessToJobObject.return_value = 0
        process = mock.Mock(); process._handle = 456
        with self.assertRaisesRegex(RuntimeError,'ownership'): job.assign(process)
        process.kill.assert_called_once(); process.wait.assert_called_once_with(timeout=15)
        job.__exit__(None,None,None)
        job.kernel.CloseHandle.assert_called_once_with(123)

    def test_linked_output_cannot_escape_the_owned_directory(self):
        source,dest = self.make_images()
        outside = self.root/'outside.png'; Image.new('RGB',(16,20)).save(outside)
        before = upscale.digest(outside)
        link = self.root/'link-capability'
        try: link.symlink_to(outside)
        except OSError as error: self.skipTest('Host cannot create test symlink: '+str(error))
        link.unlink()
        process = mock.Mock(returncode=0); process.poll.return_value = 0
        def start(*args,**kwargs):
            (dest/'0000.png').symlink_to(outside)
            return process
        session = mock.Mock(device=sample(),gate=upscale.ResourceGate())
        with mock.patch.object(upscale,'OwnedJob'), mock.patch.object(upscale,'probe',return_value=sample()), \
             mock.patch.object(upscale.subprocess,'Popen',side_effect=start) as launched, self.assertRaises(ValueError):
            upscale.run(self.source,self.spec,source,dest,session,self.root/'run.json')
        self.assertEqual(launched.call_count,1)
        self.assertEqual(upscale.digest(outside),before)
        self.assertEqual(json.loads((self.root/'run.json').read_text())['status'],'FAIL')

    def test_wrong_sized_successful_output_is_rejected(self):
        source,dest = self.make_images()
        process = mock.Mock(returncode=0); process.poll.return_value = 0
        def start(*args,**kwargs):
            Image.new('RGB',(4,5)).save(dest/'0000.png')
            return process
        session = mock.Mock(device=sample(),gate=upscale.ResourceGate())
        with mock.patch.object(upscale,'OwnedJob'), mock.patch.object(upscale,'probe',return_value=sample()), \
             mock.patch.object(upscale.subprocess,'Popen',side_effect=start) as launched, self.assertRaisesRegex(ValueError,'pinned scale'):
            upscale.run(self.source,self.spec,source,dest,session,self.root/'run.json')
        self.assertEqual(launched.call_count,1)
        self.assertEqual(json.loads((self.root/'run.json').read_text())['status'],'FAIL')

    @unittest.skipUnless(os.name=='nt','Windows native process ownership test')
    def test_owned_job_terminates_only_its_test_child(self):
        process = None
        try:
            with upscale.OwnedJob() as job:
                process = subprocess.Popen([sys.executable,'-I','-c','import time; time.sleep(60)'],
                                           creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
                job.assign(process)
                self.assertIsNone(process.poll())
            process.wait(timeout=15)
            self.assertIsNotNone(process.poll())
        finally:
            if process is not None and process.poll() is None: process.kill(); process.wait()


class RealRecipeContractTests(unittest.TestCase):
    def test_cpu_output_cannot_be_published_as_real_esrgan(self):
        generation_tests.GenerationTests.setUpClass()
        self.addCleanup(generation_tests.GenerationTests.doClassCleanups)
        fixture = generation_tests.GenerationTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        real = generation.load_recipe()
        fixture.recipe['id'],fixture.recipe['version'],fixture.recipe['hd_mode'] = real['id'],real['version'],real['hd_mode']
        resource_root = fixture.root/'upscaler'
        fixture.recipe['upscaler'] = resources(resource_root)
        fixture.write_recipe()
        def pretend(stage,extraction,content,work,**unused):
            report = fixture.stage(stage,extraction,content,work,**unused)
            if stage in ('hd', 'hud', 'frontend'):
                report.update(gpu_used=True,upscaler=upscale.identity(fixture.recipe['upscaler'],sample()))
            return report
        with mock.patch.object(generation,'run_stage',side_effect=pretend), mock.patch.object(upscale,'GpuSession'), \
             self.assertRaisesRegex(ValueError,'fallback'):
            generation.generate(fixture.originals,fixture.output,recipe_path=fixture.recipe_file,upscaler_dir=resource_root)
        self.assertFalse(fixture.output.exists())


if __name__ == '__main__': unittest.main()
