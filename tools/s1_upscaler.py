"""Pinned Real-ESRGAN/Upscayl resources and one guarded local Vulkan inference job."""
import csv
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import time

import safe_scrdat
import s1_gpu

RESOURCE_FILES = {'bin/upscayl-bin.exe', 'bin/vcomp140.dll',
                  'models/upscayl-standard-4x.param', 'models/upscayl-standard-4x.bin'}
SETTINGS = {'model_scale': 4, 'output_scale': 4, 'tile': 128, 'threads': '1:1:1',
            'gpu': 'renderer', 'format': 'png', 'compression': 0, 'tta': False}
DESKTOP_PROCESSES = {'windowsterminal.exe', 'searchhost.exe', 'textinputhost.exe', 'startmenuexperiencehost.exe',
                     'explorer.exe', 'firefox.exe', 'shellexperiencehost.exe', 'snippingtool.exe',
                     'applicationframehost.exe', 'systemsettings.exe', 'dwm.exe',
                     # Windows 11 shell host (Quick Settings, notifications); owner decision 2026-12-03.
                     'shellhost.exe'}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


# Explicitly approved desktop context; valid PURSLANE signature checked on 2026-12-02.
# Other paths or updated binaries remain blocked until separately verified.
VERIFIED_DESKTOP_IMAGES = {
    str(Path('C:/Program Files/RustDesk/RustDesk.exe')).casefold():
        '34170d41670e8c3f8824d8c3cd7de5388cc547205fe696021bde528933b3c21d'
}


def desktop_context(image):
    if Path(image).name.lower() in DESKTOP_PROCESSES:
        return True
    try:
        path = safe_scrdat.checked_path(image)
        expected = VERIFIED_DESKTOP_IMAGES.get(str(path).casefold())
        return expected is not None and digest(path) == expected
    except (OSError, ValueError):
        return False


def validate_spec(spec):
    if (not isinstance(spec, dict) or spec.get('backend') != 'upscayl-ncnn-vulkan'
            or spec.get('distribution') != 'Upscayl 2.15.0 portable'
            or spec.get('model') != 'upscayl-standard-4x' or spec.get('settings') != SETTINGS):
        raise ValueError('Unsupported Real-ESRGAN backend/model/settings contract')
    files = spec.get('files')
    if not isinstance(files, list) or len(files) != len(RESOURCE_FILES):
        raise ValueError('Incomplete upscaler file inventory')
    if any(not isinstance(item, dict) or not isinstance(item.get('path'), str) for item in files):
        raise ValueError('Invalid upscaler resource record')
    if any(type(spec['settings'][key]) is not int for key in ('model_scale','output_scale','tile','compression')) or type(spec['settings']['tta']) is not bool:
        raise ValueError('Invalid inference setting types')
    if {item.get('path') for item in files} != RESOURCE_FILES:
        raise ValueError('Unexpected or duplicated upscaler resource')
    for item in files:
        identity = item.get('sha256', '')
        if (not isinstance(identity, str) or len(identity) != 64 or any(c not in '0123456789abcdef' for c in identity)
                or type(item.get('size')) is not int or not 0 < item['size'] <= 256*1024*1024):
            raise ValueError('Invalid upscaler resource identity')
    return spec


def verify_resources(root, spec):
    validate_spec(spec)
    root = safe_scrdat.checked_path(root)
    if not root.is_dir():
        raise ValueError('Real-ESRGAN resources are not installed; select the reviewed resource bundle. No CPU fallback is automatic.')
    for item in spec['files']:
        path = safe_scrdat.checked_path(root/PurePosixPath(item['path']))
        if not path.is_file() or path.stat().st_size != item['size'] or digest(path) != item['sha256']:
            raise ValueError('Missing or changed Real-ESRGAN resource: '+item['path'])
    return root


def stage_resources(source, target, spec):
    source = verify_resources(source, spec)
    target = safe_scrdat.checked_path(target)
    if target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError('Upscaler resource input/output trees must be separate')
    with safe_scrdat.Transaction(target, 'upscaler') as transaction:
        for item in spec['files']:
            destination = transaction.staging/PurePosixPath(item['path'])
            destination.parent.mkdir(exist_ok=True)
            with (source/item['path']).open('rb') as incoming, destination.open('xb') as outgoing:
                shutil.copyfileobj(incoming, outgoing)
        verify_resources(transaction.staging, spec)
        transaction.commit()
    return target


def identity(spec, device=None):
    result = {key: spec[key] for key in ('backend', 'distribution', 'model', 'files', 'settings')}
    if device is not None:
        result['device'] = {key: device[key] for key in ('name', 'driver_version', 'gpu_index')}
    return result


def probe(uuid):
    if os.name != 'nt':
        raise RuntimeError('This pinned GPU profile currently supports monitored NVIDIA Windows hosts only')
    try:
        text = subprocess.check_output(['nvidia-smi', '--id='+uuid,
            '--query-gpu=memory.used,temperature.gpu,power.draw,name,driver_version,uuid',
            '--format=csv,noheader,nounits'], stderr=subprocess.DEVNULL, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        # A subprocess exception includes the command line and the hardware UUID.
        raise RuntimeError('GPU selection failed: no measurements for the selected adapter') from None
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) != 1 or len(rows[0]) != 6 or rows[0][5].strip().lower() != uuid.lower():
        raise RuntimeError('GPU selection failed: the monitor returned a different adapter')
    values = [value.strip() for value in rows[0]]
    class Memory(ctypes.Structure):
        _fields_ = [('length',ctypes.c_ulong),('load',ctypes.c_ulong),('total',ctypes.c_ulonglong),
                    ('free',ctypes.c_ulonglong),('page_total',ctypes.c_ulonglong),('page_free',ctypes.c_ulonglong),
                    ('virtual_total',ctypes.c_ulonglong),('virtual_free',ctypes.c_ulonglong),('extended_free',ctypes.c_ulonglong)]
    memory = Memory(); memory.length = ctypes.sizeof(memory)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        raise RuntimeError('Free RAM measurement is unavailable')
    return {'vram_mib':float(values[0]), 'temperature_c':float(values[1]), 'power_w':float(values[2]),
            'name':values[3], 'driver_version':values[4], 'free_ram_gib':memory.free/1024**3}


class ResourceGate:
    def __init__(self):
        self.high_since = None

    def check(self, sample, now, starting=False):
        import math
        values = [sample[key] for key in ('vram_mib','temperature_c','power_w','free_ram_gib')]
        if not all(isinstance(value, (int,float)) and math.isfinite(value) and value >= 0 for value in values):
            raise RuntimeError('Invalid GPU/RAM measurement')
        if sample['power_w'] > 185:
            if self.high_since is None: self.high_since = now
        else:
            self.high_since = None
        if (sample['vram_mib'] > 10000 or sample['temperature_c'] > 82 or sample['free_ram_gib'] < 8
                or (self.high_since is not None and (starting or now-self.high_since >= 15))):
            raise RuntimeError('GPU resource gate is HOLD; no automatic CPU fallback')


def process_alive(pid):
    """Only a positively observed exit/nonexistent PID may be ignored; denied queries fail closed."""
    try:
        pid = int(pid)
    except (ValueError,TypeError):
        return True
    if not 0 < pid <= 0xFFFFFFFF or os.name != 'nt':
        return True
    k = ctypes.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.argtypes = [ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong]
    k.OpenProcess.restype = ctypes.c_void_p
    k.GetExitCodeProcess.argtypes = [ctypes.c_void_p,ctypes.POINTER(ctypes.c_ulong)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k.OpenProcess(0x1000,False,pid)
    if not handle:
        return ctypes.get_last_error() != 87
    code = ctypes.c_ulong()
    try:
        return not k.GetExitCodeProcess(handle,ctypes.byref(code)) or code.value == 259
    finally:
        k.CloseHandle(handle)


def same_process(pid, image):
    """Confirm an accessible process with the same executable still owns this PID."""
    if not pid.isdecimal() or not 0 < int(pid) <= 0xffffffff or not Path(image).is_absolute():
        return False
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    k.OpenProcess.restype = ctypes.c_void_p
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p,
                                            ctypes.POINTER(ctypes.c_ulong)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return False
    try:
        size = ctypes.c_ulong(32768)
        name = ctypes.create_unicode_buffer(size.value)
        return bool(k.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size))) and Path(name.value) == Path(image)
    finally:
        k.CloseHandle(handle)


def check_exclusive(adapter):
    rows = csv.reader(io.StringIO(subprocess.check_output(['tasklist','/FO','CSV','/NH'],text=True,timeout=10)))
    for row in rows:
        if row and row[0].lower() in {'tse.exe','thescreamerexperience.exe','openscreamerrtx.exe','upscayl-bin.exe'}:
            raise RuntimeError('Another engine/upscaler is active; a serial GPU turn is required')
    try:
        text = subprocess.check_output(['nvidia-smi', '--id='+adapter.uuid,
            '--query-compute-apps=pid,process_name', '--format=csv,noheader'],
            stderr=subprocess.DEVNULL, text=True, timeout=10)
        candidates = {}
        for row in csv.reader(io.StringIO(text)):
            if len(row) != 2:
                raise RuntimeError('GPU activity unavailable: invalid process list')
            pid, image = (s.strip() for s in row)
            if desktop_context(image) or not process_alive(pid):
                continue
            if not same_process(pid, image) or Path(image).name.lower() == 'rustdesk.exe':
                raise RuntimeError('GPU activity unavailable: cannot verify PID '+pid)
            candidates[pid] = image
        if candidates:
            active = s1_gpu.active_processes(adapter.luid, candidates)
            for pid, image in candidates.items():
                if not same_process(pid, image):
                    raise RuntimeError('GPU activity unavailable: process list changed')
                if pid in active:
                    raise RuntimeError('Another non-desktop GPU job is active on the selected GPU: PID '+pid)
    except (OSError, AttributeError, ValueError, subprocess.SubprocessError):
        raise RuntimeError('GPU activity unavailable: could not check the selected adapter') from None


class GpuSession:
    """Cooperative GPU slot, plus real process/resource checks; no changes to other jobs."""
    def __init__(self, resources, luid):
        self.resources = resources
        self.luid = luid
        self.kernel = None
        self.handle = None
        self.gate = ResourceGate()
        self.device = None

    def __enter__(self):
        if os.name != 'nt': raise RuntimeError('Unsupported monitored GPU platform')
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
        self.kernel.CreateMutexW.restype = ctypes.c_void_p
        self.kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p,ctypes.c_ulong]
        self.kernel.ReleaseMutex.argtypes = [ctypes.c_void_p]
        self.kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        self.handle = self.kernel.CreateMutexW(None,False,'Local\\TSE.GenerationGPU')
        if not self.handle: raise ctypes.WinError(ctypes.get_last_error())
        status = self.kernel.WaitForSingleObject(self.handle,0)
        if status not in (0,0x80):
            self.kernel.CloseHandle(self.handle); self.handle = None
            raise RuntimeError('Another TSE GPU operation owns the resource slot')
        try:
            try:
                self.adapter = s1_gpu.select(s1_gpu.vulkan_adapters(), self.luid)
                self.device = probe(self.adapter.uuid)
            except (OSError, AttributeError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                raise RuntimeError('GPU selection failed: '+str(error)) from error
            check_exclusive(self.adapter)
            self.gate.check(self.device,time.monotonic(),starting=True)
            try:
                self.device['gpu_index'] = s1_gpu.inspect_backend(self.resources, self.adapter.name)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                raise RuntimeError('GPU selection failed: '+str(error)) from error
            return self
        except BaseException:
            self.__exit__(None,None,None)
            raise

    def __exit__(self, *unused):
        if self.handle:
            self.kernel.ReleaseMutex(self.handle)
            self.kernel.CloseHandle(self.handle)
            self.handle = None
        return False


class OwnedJob:
    """Close/parent termination kills only the assigned upscaler and its descendants."""
    def __enter__(self):
        if os.name != 'nt': raise RuntimeError('Windows process ownership is required')
        size = ctypes.c_size_t
        class Basic(ctypes.Structure):
            _fields_ = [('process_time',ctypes.c_longlong),('job_time',ctypes.c_longlong),('flags',ctypes.c_ulong),
                        ('minimum',size),('maximum',size),('active',ctypes.c_ulong),('affinity',size),
                        ('priority',ctypes.c_ulong),('scheduling',ctypes.c_ulong)]
        class Io(ctypes.Structure):
            _fields_ = [(name,ctypes.c_ulonglong) for name in ('read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes')]
        class Extended(ctypes.Structure):
            _fields_ = [('basic',Basic),('io',Io),('process_memory',size),('job_memory',size),('peak_process',size),('peak_job',size)]
        self.kernel = ctypes.WinDLL('kernel32',use_last_error=True)
        self.kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p,ctypes.c_wchar_p]
        self.kernel.CreateJobObjectW.restype = ctypes.c_void_p
        self.kernel.SetInformationJobObject.argtypes = [ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p,ctypes.c_ulong]
        self.kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p,ctypes.c_void_p]
        self.kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        self.handle = self.kernel.CreateJobObjectW(None,None)
        if not self.handle: raise ctypes.WinError(ctypes.get_last_error())
        info = Extended(); info.basic.flags = 0x2000
        if not self.kernel.SetInformationJobObject(self.handle,9,ctypes.byref(info),ctypes.sizeof(info)):
            self.kernel.CloseHandle(self.handle)
            raise ctypes.WinError(ctypes.get_last_error())
        return self

    def assign(self, process):
        if not self.kernel.AssignProcessToJobObject(self.handle,ctypes.c_void_p(int(process._handle))):
            process.kill(); process.wait(timeout=15)
            raise RuntimeError('Cannot establish upscaler process ownership; inference stopped')

    def __exit__(self, *unused):
        self.kernel.CloseHandle(self.handle)
        return False


def command(root, spec, source, destination, gpu_index):
    validate_spec(spec)
    if type(gpu_index) is not int or gpu_index < 0:
        raise ValueError('Missing upscaler GPU index')
    s = spec['settings']
    return [str(root/'bin/upscayl-bin.exe'), '-i',str(source),'-o',str(destination),
            '-z',str(s['model_scale']),'-s',str(s['output_scale']),'-t',str(s['tile']),
            '-j',s['threads'],'-g',str(gpu_index),'-f',s['format'],'-c',str(s['compression']),
            '-m',str(root/'models'),'-n',spec['model']]


def run(root, spec, source, destination, session, report_path):
    root = verify_resources(root,spec)
    source, destination = safe_scrdat.checked_path(source), safe_scrdat.checked_path(destination)
    report_path = safe_scrdat.checked_path(report_path)
    if not source.is_dir() or not destination.is_dir() or any(destination.iterdir()):
        raise ValueError('Inference requires input and a new empty output directory')
    inputs = sorted(source.iterdir())
    if not inputs or any(p.suffix != '.png' or not p.is_file() for p in inputs):
        raise ValueError('Inference expects only prepared PNG inputs')
    for path in inputs: safe_scrdat.checked_path(path)
    index = session.device['gpu_index']
    args = command(root,spec,source,destination,index)
    report = {'command':args,'status':'running','resource_samples':[]}
    process = None
    try:
        session.gate.check(probe(session.adapter.uuid),time.monotonic(),starting=True)
        with OwnedJob() as job, report_path.with_suffix('.log').open('x',encoding='utf-8') as log:
            log.write('Pinned Real-ESRGAN inference; backend output follows.\n'); log.flush()
            process = subprocess.Popen(args,cwd=report_path.parent,stdout=log,stderr=subprocess.STDOUT,
                                       creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
            job.assign(process)
            start = time.monotonic()
            checked = False
            while process.poll() is None:
                # The driver may have reordered adapters since preflight. Check the first
                # complete device line for this index while the job is still cancellable.
                if not checked:
                    with report_path.with_suffix('.log').open(encoding='utf-8', errors='replace') as output:
                        for line in output.read(65536).splitlines(keepends=True):
                            if line.startswith(f'[{index} ') and 'queueC=' in line and line.endswith('\n'):
                                if not line.startswith(f'[{index} {session.adapter.name}]'):
                                    raise ValueError('GPU selection failed: the upscaler device order changed during inference')
                                checked = True
                                break
                    if not checked and time.monotonic()-start > 20:
                        raise RuntimeError('GPU selection failed: missing device list during inference')
                sample = probe(session.adapter.uuid); report['resource_samples'].append(sample)
                session.gate.check(sample,time.monotonic())
                if time.monotonic()-start > 600:
                    raise RuntimeError('Upscaler exceeded the bounded inference timeout')
                time.sleep(1)
            report['exit_code'] = process.returncode
            if process.returncode:
                raise RuntimeError('Real-ESRGAN inference failed; no automatic CPU fallback')
        actual = {path.name for path in destination.iterdir()}
        if actual != {path.name for path in inputs}:
            raise ValueError('Upscaler output is missing images or has unexpected files')
        from PIL import Image
        for path in inputs:
            target = safe_scrdat.checked_path(destination/path.name)
            with Image.open(path) as original, Image.open(target) as upscaled:
                if upscaled.size != (original.width*4,original.height*4):
                    raise ValueError('Upscaler output dimensions do not match the pinned scale')
                upscaled.verify()
        with report_path.with_suffix('.log').open(encoding='utf-8', errors='replace') as log:
            if s1_gpu.backend_index(log.read(65536), session.adapter.name) != index:
                raise ValueError('GPU selection failed: the upscaler device order changed during inference')
        verify_resources(root,spec)
        report['status'] = 'PASS'
    except BaseException as error:
        if process is not None and process.poll() is None:
            process.kill(); process.wait(timeout=15)
        report['status'] = 'FAIL'; report['error'] = str(error)
        raise
    finally:
        with report_path.open('x',encoding='utf-8') as stream:
            json.dump(report,stream,indent=2); stream.write('\n')
    return identity(spec,session.device)
