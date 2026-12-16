"""Internal S1 local-generation worker; native tse.exe remains the product entry point.

Real-ESRGAN is the default; CPU bicubic is explicit opt-in, never automatic fallback.
Recipes never download, execute original media, reuse ambient packs, activate an
installation, or overwrite an existing output directory.
"""
import argparse
import ctypes
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import platform
import struct
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import safe_scrdat as archives
import hud_assets
import s1_frontend
import s1_upscaler

RECIPE_PATH = TOOLS/'recipes/s1_map1_realesrgan_v27.json'
CPU_RECIPE_PATH = TOOLS/'recipes/s1_map1_cpu_v28.json'
DEFAULT_UPSCALER_ROOT = TOOLS.parent/'work/toolchains/realesrgan'
RECIPE_ID = 's1-map1-shadow-realesrgan-v27'
PROFILES = {RECIPE_ID: ('27', 'realesrgan-x4'), 's1-map1-shadow-cpu-v28': ('28', 'cpu-bicubic-x4')}
# v8 / CPU v9 (S1-072 increment 3b): the recipe names the letter cube's mark method explicitly (frontend_methods,
# passed to tools/s1_frontend.py as --letter-marks and recorded in the pack manifest); every other output unchanged.
# v9 / CPU v10 (S1-072 increment 5a): also the race screen's art (frontend_methods.race_screen = gameh, passed as
# --race-screen): the big font and the start lights of GFX/GAME.DAT join the pack; every other output unchanged.
# v10 / CPU v11 (S1-072 increment 5b): the race screen's HUD art (tools/hud_assets.py: GAME_hud.png / .bin / .json, the
# labels, the rev counter, the HUD's fonts and the radar sprites of GFX/GAME.DAT with MAP1's radar walls) as a stage after
# the others, whose outputs are unchanged.
# v11 / CPU v12: only this file's source changed (constrain_process fits the machine's cores, see affinity_mask); every
# output unchanged.
# v12 / CPU v13: only sources changed: the comments and docstrings of nine pinned tools no longer name addresses or
# routines of the original executables (clean room), and this file's defaults; every output unchanged.
# v13 / CPU v14: only sources changed: the Shadow's identity guards (tools/repair_shadow.py, tools/shadow_interior.py)
# compare the car's wheels with the pivots of its own model in the user's extraction (tools/scr3d.py wheel_pivots, read
# by tools/export_track.py and tools/cockpit3d.py) instead of numbers written in the code, and this file's defaults;
# every output unchanged.
# v14 / CPU v15: only sources changed: the comments and docstrings of ten pinned tools describe the original's content in
# general terms, without values or names from the game's data files, and tools/physics_decode.py's own look-alike notes
# name no real car makers (written only to its own cars.json, which no stage writes); and this file's defaults; every
# output unchanged.
# v15 / CPU v16: only sources changed: the Shadow's remaining per-car values are found by rules or read from the user's
# files instead of written in the code (tools/export_track.py: the wheel-arch backing by its model's body flag;
# tools/repair_shadow.py, tools/shadow_glazing.py: the windows from the reflection faces of its own model;
# tools/shadow_bonnet.py: the bonnet panels over its own front tyres; tools/cockpit3d.py, tools/shadow_interior.py: the
# name on its dials from the user's CARDAT.TXT), and this file's defaults; every output unchanged.
# v16 / CPU v17: the Shadow's bonnet keeps its original texture: tools/repair_shadow.py no longer paints over the vent
# painted on the bonnet's texture (tools/shadow_bonnet_texture.py removed, no longer pinned), and this file's defaults.
# What changes is made from the bonnet's texels: those texels in MAP1.scrm's atlas, their HD rectangle (and its gutter) in
# MAP1_hd.png, and the paint, accent and suit colours the cockpit stage samples from the car's texture (some vertex
# colours of MAP1_cockpit.bin and those colours in MAP1_cockpit.json); the geometry and every other output are unchanged.
# v17 / CPU v18: only sources changed: the track's see-through objects, stands and tunnel pieces are recognised by rules on
# their shape, texels and placement instead of tables of their names (tools/props3d.py, tools/crowd3d.py), the physics
# decoder labels its per-difficulty rows by the difficulty file's letter or their position instead of the menu's words
# (tools/physics_decode.py), and this file's defaults; every output unchanged.
# v18 / CPU v19: only sources changed: the plants (their kind, their snow and the style of a forest strip), the original
# lamp posts and the stands the street lamps keep clear of or light are recognised by rules on their shape, texels and
# placement instead of tables or parts of their names (tools/vegetation3d.py, tools/trees.py, tools/street_lamps.py,
# tools/crowd3d.py, tools/export_track.py), and this file's defaults; every output unchanged.
# v19 / CPU v20: only sources changed: the cockpits' gauges (each dial's pivot, face radius, the angles of its zero and
# full-scale marks, its full scale) are measured on the user's own cockpit picture (tools/dash3d.py measure_gauges)
# instead of written in per-car tables (tools/cockpit3d.py, tools/dash3d.py), the Shadow's camera note in the cockpit's
# report names no real car (tools/cockpit3d.py), and this file's defaults. MAP1_cockpit.bin is unchanged;
# MAP1_cockpit.json differs only by that note; every other output unchanged.
# v20 / CPU v21: only sources changed: the HD pack's material classes are refined by rules on the materials' texels and
# usage (tools/hd_materials.py refine, also applied by tools/street_lamps.py, which measures the texel density for them,
# and by tools/surfaces.py) instead of a part of its per-material table, which keeps only the decisions no rule
# reproduces yet, tools/hd_textures.py's description of info bit 13, and this file's defaults; every output unchanged.
# v21 / CPU v22: only sources changed: round 1's binnacle (the instrument hood as a rounded rectangle, used only by
# tools/cockpit3d.py --round1, which the generation does not build) is measured on the user's own cockpit picture
# (tools/dash3d.py measure_hood, fit_binnacle) instead of written in per-car tables (tools/cockpit3d.py), and this file's
# defaults; every output unchanged.
# v22 / CPU v23: only sources changed: the dash's shape in the cockpit picture (round 2's instrument cluster outline, the
# dash lip's skipped columns, the material bands' rows, the canopy's line) is measured on the user's own cockpit picture
# (tools/dash3d.py measure_cluster, measure_bands, measure_canopy) instead of written in per-car tables
# (tools/dash3d.py, tools/cockpit3d.py), and this file's defaults; every output unchanged (the generation builds only
# the Shadow's own interior, which reads none of them, and its picture has no canopy).
# v23 / CPU v24: only sources changed: the remaster's own classes of the materials no rule classifies as it wants are
# named by their index in the track's .MLB instead of their texel address and size (tools/hd_materials.py
# DESIGN_CLASSES, design_classes; the HD stage gets the track's .MLB, --mlb, and tools/street_lamps.py,
# tools/surfaces.py, tools/terrain_blend.py and tools/export_track.py pass it on), and this file's defaults and the HD
# stage's --mlb argument; every output unchanged.
# v24 / CPU v25: only sources changed: the cockpits' materials take their colours and texture samples from regions
# measured on the user's own cockpit picture (tools/dash3d.py sample_regions, measure_samples) instead of sample boxes
# written in per-car tables (tools/dash3d.py, tools/cockpit3d.py), the per-car comments describe the pictures without
# their painted texts, and this file's defaults; every output unchanged (the generation builds only the Shadow's own
# interior, which reads none of them).
# v25 / CPU v26: lock only the stage entry points and their imports. Exclude the vegetation
# preview, legacy archive reader and unused physics table tools. Stage arguments stay unchanged.
# v26 / CPU v27: measure unverified editions and bind GPU stages to the rendering adapter.
# v27 / CPU v28: check whether live GPU contexts actually ran on the selected Windows adapter.
FRONTEND_METHOD_KEYS = {'menu_letter_marks': s1_frontend.LETTER_MARK_METHODS,
                        'race_screen': s1_frontend.RACE_SCREEN_METHODS}
# DATA/GEN.DAT carries the car records (GEN/CARS.DTR) of the classic driving data and the menu tables
# (GEN/MENU.DTR); its track members come from the MAP1 archives already listed. v6 / CPU v7 add the
# original front end (S1-072): pictures, logos, sprites and fonts (GRAF), the menu 3D objects (MENU),
# the texts (LOCAL), the sounds (SOUND) and the FM music (MUSIC).
INPUT_LAYOUT = {'DATA/MAP1.DAT': 'MAP1', 'GFX/MAP1H.DAT': 'MAP1H', 'GFX/GAME.DAT': 'GAME', 'DATA/GEN.DAT': 'GEN',
                'GFX/GRAF.DAT': 'GRAF', 'GFX/MENU.DAT': 'MENU', 'DATA/LOCAL.DAT': 'LOCAL', 'DATA/SOUND.DAT': 'SOUND',
                'DATA/MUSIC.DAT': 'MUSIC'}
REQUIRED_MEMBERS = tuple(dict.fromkeys(
    ('MAP1/MAP1OPP.SPL', 'MAP1/MAP1.MRK', 'MAP1H/MAP1.COL', 'MAP1H/MAP1.MLB', 'MAP1H/MAP1.UNR', 'MAP1H/MAP1.MMP',
     'MAP1H/AUTO00.3DX', 'GAME/COCK00AH.PKC', 'GEN/CARS.DTR', 'MAP1/MAP1CAM.SPL', 'MAP1/MAP1RPL.SPL')
    + tuple(f'MAP1/MAP1{letter}.DTR' for letter in 'ABCDE')
    + tuple(s1_frontend.REQUIRED) + tuple(s1_frontend.RACE_REQUIRED) + tuple(hud_assets.REQUIRED)))
# The original front end (tools/s1_frontend.py): a directory of the content, named by content.json.
FRONTEND_DIR = 'frontend'
FRONTEND_MANIFEST = FRONTEND_DIR + '/' + s1_frontend.MANIFEST
FRONTEND_ARCHIVES = ('GFX/GRAF.DAT', 'GFX/MENU.DAT', 'DATA/LOCAL.DAT', 'DATA/SOUND.DAT', 'DATA/MUSIC.DAT')
# The classic S1 driving model's data (tools/s1_drive_data.py; the engine's --driving-data).
DRIVING_DATA = 'MAP1_drive.json'
# Version 4 (v8 / CPU v9, S1-072 increment 3b): the opponents' pace per difficulty file.
DRIVING_DATA_FORMAT, DRIVING_DATA_VERSION = 'tse-s1-drive-data', 4
# The track's original camera posts (tools/s1_cameras.py; the attract cameras of the S1 intro, S1-072 increment 2).
# v7 / CPU v8 add this stage after the others, whose outputs are unchanged.
CAMERAS = 'MAP1_cameras.json'
CAMERAS_FORMAT, CAMERAS_VERSION = 'tse-s1-cameras', 1
# The race screen's HUD art next to the track (tools/hud_assets.py, S1-072 increment 5b): the atlas, its table (the
# engine's src/Overlay.cpp HudArt reads GAME_hud.bin next to the track) and its manifest.
HUD = tuple(hud_assets.STEM + suffix for suffix in ('.png', '.bin', '.json'))
HUD_TABLE = hud_assets.STEM + '.bin'
ALLOWED_OUTPUTS = {'MAP1.scrm', 'MAP1_cockpit.bin', 'MAP1_cockpit.json', 'MAP1_hd.bin', 'MAP1_hd.png',
                   'MAP1_hd_panes.png', 'MAP1_hd_materials.json', 'MAP1_lights.bin', 'MAP1_lamps.json', 'MAP1_veg_stats.json',
                   DRIVING_DATA, FRONTEND_DIR, CAMERAS, *HUD}
REQUIRED_OUTPUTS = {'MAP1.scrm', 'MAP1_cockpit.bin', 'MAP1_hd.bin', 'MAP1_hd.png', DRIVING_DATA, FRONTEND_DIR, CAMERAS,
                    *HUD}
STAGES = ('export', 'hd', 'cockpit', 'drive', 'frontend', 'cameras', 'hud')


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def affinity_mask(available, preferred=0xF0):
    """The cores of the constrained process (bit n = logical core n), chosen from AVAILABLE, the process's current
    affinity mask: the preferred cores 4-7 it may use; if it may use none of them (a machine with 4 or fewer logical
    cores, such as the test pipeline's runner), the upper half of the available cores, or all of them when only 1 or 2
    are available. The result is never empty and never names a core outside AVAILABLE."""
    if available <= 0:
        raise ValueError('No CPU core is available to this process')
    if available & preferred:
        return available & preferred
    cores = [bit for bit in range(available.bit_length()) if available >> bit & 1]
    return available if len(cores) <= 2 else sum(1 << bit for bit in cores[len(cores)//2:])


def constrain_process():
    for key in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        os.environ[key] = '1'
    if os.name == 'nt':
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        k.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
        k.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        handle = k.GetCurrentProcess()
        available, system = ctypes.c_size_t(), ctypes.c_size_t()
        if not k.SetPriorityClass(handle, 0x4000) or not k.GetProcessAffinityMask(handle, ctypes.byref(available),
                                                                                  ctypes.byref(system)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not k.SetProcessAffinityMask(handle, affinity_mask(available.value)):
            raise ctypes.WinError(ctypes.get_last_error())


def source_file(name):
    relative = PurePosixPath(name)
    if not name or relative.is_absolute() or '..' in relative.parts or '\\' in name or ':' in name or relative.suffix != '.py':
        raise ValueError('Unsafe source-lock entry')
    return archives.checked_path(TOOLS/relative)


def load_recipe(path=RECIPE_PATH):
    recipe = json.loads(Path(path).read_text(encoding='utf-8'))
    profile = PROFILES.get(recipe.get('id'))
    if (recipe.get('format') != 'tse-generation-recipe' or type(recipe.get('schema')) is not int or recipe['schema'] != 1
            or profile is None or (recipe.get('version'), recipe.get('hd_mode')) != profile or recipe.get('track') != 'MAP1'):
        raise ValueError('Unsupported local-generation recipe; historical source locks are not silently upgraded')
    if recipe['hd_mode'] == 'realesrgan-x4':
        s1_upscaler.validate_spec(recipe.get('upscaler'))
    elif 'upscaler' in recipe:
        raise ValueError('CPU recipe cannot claim Real-ESRGAN resource provenance')
    if not isinstance(recipe.get('inputs'), list) or len(recipe['inputs']) != len(INPUT_LAYOUT):
        raise ValueError('Recipe must identify exactly the nine S1 input archives')
    if {r['path'] for r in recipe['inputs']} != set(INPUT_LAYOUT):
        raise ValueError('Recipe input layout differs from the supported S1 layout')
    if not isinstance(recipe.get('tools'), dict) or not recipe['tools']:
        raise ValueError('Recipe has no source lock')
    chosen = recipe.get('frontend_methods', {})
    if not isinstance(chosen, dict) or any(k not in FRONTEND_METHOD_KEYS or v not in FRONTEND_METHOD_KEYS[k]
                                           for k, v in chosen.items()):
        raise ValueError('Recipe names an unknown front-end method')
    return recipe


def verify_toolchain(recipe):
    current = {'python': platform.python_version(), 'implementation': platform.python_implementation(),
               'system': platform.system(), 'machine': platform.machine(),
               'packages': {name: importlib.metadata.version(name) for name in ('numpy', 'Pillow', 'scipy')}}
    if current != recipe['toolchain']:
        raise ValueError('Generation toolchain does not match the pinned recipe: '+json.dumps(current, sort_keys=True))
    for name, expected in recipe['tools'].items():
        if digest(source_file(name)) != expected:
            raise ValueError('Generation source differs from its versioned recipe: '+name)
    return current


def stage_arguments(stage, extraction, content, empty_sources, recipe, upscaler_root=None):
    if stage == 'export':
        # SURF's legacy table lookup is outside this four-archive recipe's input closure.
        return [str(extraction), 'MAP1', 'AUTO00', str(content/'MAP1.scrm'), '--no-surfaces',
                '--no-terrain-blend', '--no-waterfalls', '--no-anim']
    if stage == 'hd':
        # --mlb: the track's material file, which names the materials that take the remaster's own class.
        args = [str(content/'MAP1.scrm'), '--out', str(content), '--jobs', '1', '--detail', '0.6',
                '--reflect', '1', '--full-res', str(empty_sources), '--mlb', str(extraction/'MAP1H'/'MAP1.MLB')]
        if recipe['hd_mode'] == 'cpu-bicubic-x4':
            return args + ['--cpu-upscale', '--no-upscayl']
        if upscaler_root is None:
            raise ValueError('The default Real-ESRGAN stage requires verified resources')
        return args + ['--upscayl', str(upscaler_root), '--model', recipe['upscaler']['model']]
    if stage == 'cockpit':
        return [str(extraction), 'MAP1', str(content/'MAP1.scrm'), str(content/'MAP1_cockpit.bin'), '--cars', '0']
    if stage == 'drive':
        return ['--extract', str(extraction), '--track', 'MAP1', '--out', str(content/DRIVING_DATA)]
    if stage == 'frontend':
        args = ['--extract', str(extraction), '--out', str(content/FRONTEND_DIR)]
        marks = recipe.get('frontend_methods', {}).get('menu_letter_marks')
        if marks:  # an explicit per-asset method of the recipe (no silent quality change)
            args += ['--letter-marks', marks]
        race = recipe.get('frontend_methods', {}).get('race_screen')
        if race:   # the race screen's font and start lights (S1-072 increment 5a)
            args += ['--race-screen', race]
        if recipe['hd_mode'] == 'cpu-bicubic-x4':
            return args + ['--cpu-upscale']
        if upscaler_root is None:
            raise ValueError('The default Real-ESRGAN stage requires verified resources')
        return args + ['--upscayl', str(upscaler_root), '--model', recipe['upscaler']['model']]
    if stage == 'cameras':
        return ['--extract', str(extraction), '--track', 'MAP1', '--out', str(content/CAMERAS)]
    if stage == 'hud':
        args = ['--extract', str(extraction), '--track', 'MAP1', '--out', str(content)]
        if recipe['hd_mode'] == 'cpu-bicubic-x4':
            return args + ['--cpu-upscale']
        if upscaler_root is None:
            raise ValueError('The default Real-ESRGAN stage requires verified resources')
        return args + ['--upscayl', str(upscaler_root), '--model', recipe['upscaler']['model']]
    raise ValueError('Unknown generation stage')


def run_stage(stage, extraction, content, work, *, recipe_path=RECIPE_PATH, upscaler_root=None, gpu_luid=None):
    recipe = load_recipe(recipe_path)
    arguments = stage_arguments(stage, extraction, content, work/'empty-fullres', recipe, upscaler_root)
    command = [sys.executable, '-I', '-B', str(TOOLS/'s1_generation_worker.py'), '--recipe', str(recipe_path),
               '--report', str(work/'logs'/(stage+'_imports.json'))]
    if upscaler_root is not None:
        command += ['--upscaler-dir', str(upscaler_root)]
    if gpu_luid is not None:
        command += ['--gpu-luid', gpu_luid]
    command += [stage, *arguments]
    env = os.environ.copy()
    for name in ('GROUND_FILL_DUMP', 'GROUND_FILL_DEBUG', 'PYTHONPATH', 'PYTHONHOME'):
        env.pop(name, None)
    for name in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        env[name] = '1'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == 'nt' else 0
    log_path = work/'logs'/(stage+'.log')
    with log_path.open('x', encoding='utf-8') as log:
        result = subprocess.run(command, cwd=TOOLS.parent, env=env, stdout=log, stderr=subprocess.STDOUT,
                                timeout=900, creationflags=flags)
    if result.returncode:
        if gpu_luid is not None:
            # Preserve the specific setup advice without copying output paths or process lists.
            with log_path.open('rb') as log:
                log.seek(max(0, log.seek(0, os.SEEK_END)-4096))
                tail = log.read().decode('utf-8', errors='replace')
            for reason in ('GPU selection failed', 'GPU resource gate', 'GPU activity unavailable', 'Another non-desktop GPU job',
                           'Another TSE GPU operation', 'serial GPU turn'):
                if reason in tail:
                    raise ValueError(f'{reason} during {stage}')
        raise ValueError('Generation stage failed: '+stage+'; inspect its retained local log')
    return json.loads((work/'logs'/(stage+'_imports.json')).read_text(encoding='utf-8'))


def driving_data_record(path, reports):
    """Checks the generated classic driving data (format, version, track, racing line inside the
    drivable area) and that every source it names is a member extracted from the recipe's archives
    with the same SHA256. Returns its receipt record (identity and source identities)."""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if (not isinstance(data, dict) or data.get('format') != DRIVING_DATA_FORMAT
            or data.get('version') != DRIVING_DATA_VERSION or data.get('track') != 'MAP1'):
        raise ValueError('Classic driving data has an unsupported format, version or track')
    if not data.get('cars') or not data.get('zones') or not data.get('checks', {}).get('racing_lines_inside'):
        raise ValueError('Classic driving data has no cars, no zones or a racing line off the drivable area')
    opponents = data.get('opponents')
    if (not isinstance(opponents, list) or len(opponents) != len(data.get('checkpoint_bonus_s') or [])
            or not all(isinstance(o, dict) and all(isinstance(o.get(k), (int, float)) and o[k] > 0
                                                   for k in ('max_speed_mps', 'accel_mps2')) for o in opponents)):
        raise ValueError('Classic driving data has no opponents pace for each difficulty file')
    archive_of = {folder: archive for archive, folder in INPUT_LAYOUT.items()}
    members = {}
    for archive, report in reports.items():
        for member in report['members']:
            members[INPUT_LAYOUT[archive]+'/'+member['path']] = (archive, member['sha256'])
    sources = []
    for source in data.get('sources') or []:
        name = source.get('file') if isinstance(source, dict) else None
        if name not in members or members[name][1] != source.get('sha256'):
            raise ValueError('Classic driving data names a source outside the extracted recipe inputs: '+str(name))
        if archive_of[name.split('/', 1)[0]] != members[name][0]:
            raise ValueError('Classic driving data source maps to an unexpected archive: '+name)
        sources.append({'file': name, 'sha256': source['sha256'], 'archive': members[name][0]})
    if not sources or 'GEN/CARS.DTR' not in {s['file'] for s in sources}:
        raise ValueError('Classic driving data does not identify its car records')
    return {'path': Path(path).name, 'size': Path(path).stat().st_size, 'sha256': digest(path),
            'format': data['format'], 'version': data['version'], 'track': data['track'], 'sources': sources}


def cameras_record(path, reports):
    """Checks the generated camera posts (format, version, track, attract posts with known close-in codes) and that
    every source it names is a member extracted from the recipe's archives with the same SHA256. Returns its receipt
    record (identity, counts and source identities)."""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if (not isinstance(data, dict) or data.get('format') != CAMERAS_FORMAT
            or data.get('version') != CAMERAS_VERSION or data.get('track') != 'MAP1'):
        raise ValueError('Camera posts have an unsupported format, version or track')
    attract, replay = data.get('attract'), data.get('replay')
    if not isinstance(attract, list) or not attract or not isinstance(replay, list):
        raise ValueError('Camera posts have no attract posts')
    for post in attract + replay:
        if (not isinstance(post, dict) or post.get('close_in') not in (0, 1, 2, 4)
                or not all(isinstance(post.get(k), (int, float)) for k in ('x', 'y', 'z'))):
            raise ValueError('Camera posts hold an invalid post')
    archive_of = {folder: archive for archive, folder in INPUT_LAYOUT.items()}
    members = {}
    for archive, report in reports.items():
        for member in report['members']:
            members[INPUT_LAYOUT[archive]+'/'+member['path']] = (archive, member['sha256'])
    sources = []
    for source in data.get('sources') or []:
        name = source.get('file') if isinstance(source, dict) else None
        if name not in members or members[name][1] != source.get('sha256'):
            raise ValueError('Camera posts name a source outside the extracted recipe inputs: '+str(name))
        if archive_of[name.split('/', 1)[0]] != members[name][0]:
            raise ValueError('Camera posts source maps to an unexpected archive: '+name)
        sources.append({'file': name, 'sha256': source['sha256'], 'archive': members[name][0]})
    if 'MAP1/MAP1CAM.SPL' not in {s['file'] for s in sources}:
        raise ValueError('Camera posts do not identify their attract spline')
    return {'path': Path(path).name, 'size': Path(path).stat().st_size, 'sha256': digest(path),
            'format': data['format'], 'version': data['version'], 'track': data['track'],
            'counts': {'attract': len(attract), 'replay': len(replay)}, 'sources': sources}


def hud_record(content, reports, recipe, upscaler_identity=None):
    """Checks the generated HUD art (manifest, files and hashes, the table's rectangles and radar walls, the methods of the
    selected recipe) and that every source it names is a member extracted from the recipe's archives. Returns its receipt
    record (identity, methods, counts and source identities)."""
    manifest = hud_assets.validate(content)
    network = 'cpu-bicubic-x4' if recipe['hd_mode'] == 'cpu-bicubic-x4' else 'realesrgan-x4'
    methods = manifest.get('methods', {})
    if (methods.get('pictures'), methods.get('sprites'), methods.get('fonts')) != (network, network, 'scale4x'):
        raise ValueError('HUD art did not use the selected recipe; fallback is not permitted')
    if network == 'realesrgan-x4' and (upscaler_identity is None or manifest.get('upscaler') != upscaler_identity):
        raise ValueError('HUD Real-ESRGAN output is missing its verified backend/model provenance')
    if network == 'cpu-bicubic-x4' and manifest.get('upscaler') is not None:
        raise ValueError('CPU HUD output cannot claim Real-ESRGAN provenance')
    if manifest.get('track') != 'MAP1' or manifest.get('sources') != hud_assets.REQUIRED:
        raise ValueError('HUD art names an unexpected track or sources')
    archive_of = {folder: archive for archive, folder in INPUT_LAYOUT.items()}
    sources = []
    for name in hud_assets.REQUIRED:
        archive = archive_of[name.split('/', 1)[0]]
        match = [m for m in reports[archive]['members'] if INPUT_LAYOUT[archive]+'/'+m['path'] == name]
        if len(match) != 1:
            raise ValueError('HUD source member is not an extracted recipe input: '+name)
        sources.append({'file': name, 'sha256': match[0]['sha256'], 'archive': archive})
    path = Path(content)/HUD[2]
    return {'path': HUD[2], 'table': HUD_TABLE, 'atlas': HUD[0], 'size': path.stat().st_size, 'sha256': digest(path),
            'format': manifest['format'], 'version': manifest['version'], 'methods': methods,
            'counts': {'elements': manifest['elements'], 'radar_walls': manifest['radar_walls'][0]['segments']},
            'sources': sources}


def validate_outputs(content, recipe, upscaler_identity=None):
    names = {path.name for path in content.iterdir()}
    if not REQUIRED_OUTPUTS <= names or not names <= ALLOWED_OUTPUTS:
        raise ValueError('Missing or unexpected generation outputs: '+str(sorted(names)))
    if not (content/FRONTEND_DIR).is_dir() or (content/FRONTEND_DIR).is_symlink():
        raise ValueError('The front-end output must be a directory')
    paths = sorted(path for path in content.rglob('*') if not path.is_dir())
    for path in paths:
        archives.checked_path(path)
        if not path.is_file() or path.stat().st_size <= 0:
            raise ValueError('Non-file or empty generated output: '+path.relative_to(content).as_posix())
    for name, magic, versions in (('MAP1.scrm', b'SCRM', {5}), ('MAP1_cockpit.bin', b'SCKP', {2}),
                                 ('MAP1_hd.bin', b'SCHD', {2})):
        with (content/name).open('rb') as stream:
            header = stream.read(8)
        if len(header) != 8 or header[:4] != magic or struct.unpack_from('<I', header, 4)[0] not in versions:
            raise ValueError('Unsupported generated header: '+name)
    with (content/'MAP1.scrm').open('rb') as stream:
        header = stream.read(60)
        if len(header) != 60:
            raise ValueError('Truncated generated track header')
        vertices, indices, parts, width, height, lines = struct.unpack_from('<6I', header, 8)
        if not all((vertices, indices, parts, width, height, lines)) or parts > 100000:
            raise ValueError('Generated track has no usable geometry/racing lines')
        shadow = False
        for _ in range(parts):
            part = stream.read(64)
            if len(part) != 64:
                raise ValueError('Truncated generated part table')
            if part[:32].split(b'\0', 1)[0] == b'auto00' and struct.unpack_from('<I', part, 40)[0] == 1:
                shadow = struct.unpack_from('<f', part, 60)[0] == -5.0
        if not shadow:
            raise ValueError('Generated Shadow is not the required pre-pod revision-5 body')
    from PIL import Image
    with Image.open(content/'MAP1_hd.png') as image:
        image.verify()
    metadata = json.loads((content/'MAP1_hd_materials.json').read_text(encoding='utf-8'))
    expected_base = 'realesrgan' if recipe['hd_mode'] == 'realesrgan-x4' else 'cpu-bicubic'
    if metadata.get('base') != expected_base:
        raise ValueError('HD output did not use the selected recipe; fallback is not permitted')
    if expected_base == 'realesrgan':
        if upscaler_identity is None or metadata.get('upscaler') != upscaler_identity:
            raise ValueError('Real-ESRGAN output is missing its verified backend/model provenance')
        for key, value in s1_upscaler.identity(recipe['upscaler']).items():
            if upscaler_identity.get(key) != value:
                raise ValueError('Real-ESRGAN output provenance differs from the selected resource lock')
    return [{'path': path.relative_to(content).as_posix(), 'size': path.stat().st_size, 'sha256': digest(path)}
            for path in paths]


def frontend_record(directory, reports, recipe, upscaler_identity=None):
    """Checks the generated front-end pack (manifest, files and hashes, the HD methods of the selected
    recipe) and returns its receipt record: the manifest identity, the methods, the counts and every
    source member with its SHA256 and archive."""
    manifest = s1_frontend.validate_pack(directory)
    network = 'cpu-bicubic-x4' if recipe['hd_mode'] == 'cpu-bicubic-x4' else 'realesrgan-x4'
    methods = manifest.get('methods', {})
    if any(methods.get(kind) != network for kind in ('sprites', 'pictures', 'menu_textures')):
        raise ValueError('Front-end HD output did not use the selected recipe; fallback is not permitted')
    if network == 'realesrgan-x4' and (upscaler_identity is None or manifest.get('upscaler') != upscaler_identity):
        raise ValueError('Front-end Real-ESRGAN output is missing its verified backend/model provenance')
    if network == 'cpu-bicubic-x4' and manifest.get('upscaler') is not None:
        raise ValueError('CPU front-end output cannot claim Real-ESRGAN provenance')
    for kind in FRONTEND_METHOD_KEYS:  # the recipe's explicit per-asset methods, exactly
        if methods.get(kind) != recipe.get('frontend_methods', {}).get(kind):
            raise ValueError("Front-end output does not record the recipe's " + kind + ' method')
    archive_of = {folder: archive for archive, folder in INPUT_LAYOUT.items()}
    sources = []
    for archive in FRONTEND_ARCHIVES:
        for member in reports[archive]['members']:
            sources.append({'file': INPUT_LAYOUT[archive]+'/'+member['path'], 'sha256': member['sha256'], 'archive': archive})
    for name in ('GEN/MENU.DTR', 'MAP1H/MAP1.COL') + (tuple(s1_frontend.RACE_REQUIRED) if methods.get('race_screen') else ()):
        archive = archive_of[name.split('/', 1)[0]]
        match = [m for m in reports[archive]['members'] if INPUT_LAYOUT[archive]+'/'+m['path'] == name]
        if len(match) != 1:
            raise ValueError('Front-end source member is not an extracted recipe input: '+name)
        sources.append({'file': name, 'sha256': match[0]['sha256'], 'archive': archive})
    path = Path(directory)/s1_frontend.MANIFEST
    return {'path': FRONTEND_MANIFEST, 'size': path.stat().st_size, 'sha256': digest(path),
            'format': manifest['format'], 'version': manifest['version'], 'methods': methods,
            'counts': {'sprites': len(manifest['sprites']), 'fonts': len(manifest['fonts']),
                       'glyphs': sum(1 for f in manifest['fonts'] for g in f['glyphs'] if g[4]),
                       'pictures': len(manifest['pictures']), 'palettes': len(manifest['palettes']),
                       'menu_objects': len(manifest['menu_objects']['objects']),
                       'menu_hd_materials': manifest['menu_objects']['hd_materials'],
                       'texts': len(manifest['texts']), 'tables': len(manifest['tables']),
                       'sounds': len(manifest['sounds']), 'music': len(manifest['music']),
                       'files': len(manifest['files'])},
            'sources': sorted(sources, key=lambda row: row['file'])}


def check_inputs(originals, reference, source_hashes):
    """A different edition can be attempted, but the selected files must stay identical."""
    if source_hashes is not None and (len(source_hashes) != 64 * len(reference)
                                      or any(c not in '0123456789abcdef' for c in source_hashes)):
        raise ValueError('Edition check failed: expected one lowercase SHA256 per archive in --source-hashes')
    measured, differing = [], []
    total_bytes = total_members = 0
    for i, item in enumerate(reference):
        relative = item['path']
        try:
            data, members, sha = archives.read_archive(originals/relative)
        except (OSError, ValueError) as error:
            raise ValueError(f'Edition check failed: {relative}: {error}') from error
        size = len(data)
        del data
        if source_hashes is not None and sha != source_hashes[64*i:64*(i+1)]:
            raise ValueError(f'Edition check failed: {relative} changed since selection')
        # Match the archive-set limits in safe_scrdat.extract_all before extracting any data.
        total_bytes += sum(m.size for m in members)
        total_members += len(members)
        if total_bytes > archives.DEFAULT_LIMITS.total_bytes or total_members > archives.DEFAULT_LIMITS.members:
            raise ValueError(f'Edition check failed: {relative} exceeds aggregate extraction limits')
        folder = INPUT_LAYOUT[relative] + '/'
        names = {folder + m.name for m in members}
        for name in REQUIRED_MEMBERS:
            if name.startswith(folder) and name not in names:
                raise ValueError(f'Edition check failed: {relative}: required member missing: {name}')
        measured.append({'path': relative, 'size': size, 'sha256': sha})
        differences = []
        if size != item['size']:
            differences.append(f"size {size} (reference {item['size']})")
        if sha != item['sha256']:
            differences.append(f"SHA256 {sha} (reference {item['sha256']})")
        if differences:
            differing.append(relative)
            print(f"Edition warning: {relative}: " + ', '.join(differences), file=sys.stderr, flush=True)
    return measured, differing


def generate(originals, output, *, recipe_path=RECIPE_PATH, upscaler_dir=None, source_hashes=None, gpu_luid=None):
    constrain_process()
    recipe = load_recipe(recipe_path)
    recipe_identity = digest(recipe_path)
    toolchain = verify_toolchain(recipe)
    gpu_used = recipe['hd_mode'] == 'realesrgan-x4'
    resources = s1_upscaler.verify_resources(upscaler_dir or DEFAULT_UPSCALER_ROOT, recipe['upscaler']) if gpu_used else None
    if not gpu_used and (upscaler_dir is not None or gpu_luid is not None):
        raise ValueError('CPU mode cannot silently ignore an upscaler resource selection')
    originals, output = archives.checked_path(originals), archives.checked_path(output)
    if resources is not None and (output.is_relative_to(resources) or resources.is_relative_to(output)):
        raise ValueError('Generated output and upscaler resource trees must be separate')
    if not originals.is_dir() or output.is_relative_to(originals) or originals.is_relative_to(output):
        raise ValueError('Original input and generated output trees must be separate')
    inputs, differing = check_inputs(originals, recipe['inputs'], source_hashes)
    with archives.Transaction(output, 'generate') as transaction:
        work = transaction.staging
        extraction, content = work/'extract', work/'content'
        extraction.mkdir(); content.mkdir(); (work/'logs').mkdir(); (work/'empty-fullres').mkdir()
        staged_resources = s1_upscaler.stage_resources(resources, work/'upscaler', recipe['upscaler']) if gpu_used else None
        if gpu_used:
            # Only query the private, reverified executable. Each inference stage must match this adapter.
            with s1_upscaler.GpuSession(staged_resources, gpu_luid) as session:
                gpu_luid = session.adapter.luid
                print(f"Generation GPU: {session.adapter.name} (Vulkan {session.device['gpu_index']})", flush=True)
        reports = {}
        for item in inputs:
            relative = item['path']
            try:
                reports[relative] = archives.extract(originals/relative, extraction/INPUT_LAYOUT[relative],
                                                     expected_sha256=item['sha256'])
            except (OSError, ValueError) as error:
                raise ValueError(f'Edition check failed: {relative}: {error}') from error
        for name in REQUIRED_MEMBERS:
            if not (extraction/name).is_file():
                raise ValueError('Edition check failed: required S1 member is missing: '+name)
        imports = {}
        for stage in STAGES:
            imports[stage] = run_stage(stage, extraction, content, work, recipe_path=recipe_path,
                                       upscaler_root=staged_resources, gpu_luid=gpu_luid)
        upscaler_identity = imports['hd'].get('upscaler')
        if gpu_used and (not imports['hd'].get('gpu_used') or not upscaler_identity):
            raise ValueError('The Real-ESRGAN stage did not report completed inference')
        generated = validate_outputs(content, recipe, upscaler_identity)
        if gpu_used and (not imports['frontend'].get('gpu_used') or imports['frontend'].get('upscaler') != upscaler_identity):
            raise ValueError('The front-end Real-ESRGAN stage did not report completed inference on the same backend')
        driving_data = driving_data_record(content/DRIVING_DATA, reports)
        frontend = frontend_record(content/FRONTEND_DIR, reports, recipe, upscaler_identity if gpu_used else None)
        cameras = cameras_record(content/CAMERAS, reports)
        if gpu_used and (not imports['hud'].get('gpu_used') or imports['hud'].get('upscaler') != upscaler_identity):
            raise ValueError('The HUD Real-ESRGAN stage did not report completed inference on the same backend')
        hud = hud_record(content, reports, recipe, upscaler_identity if gpu_used else None)
        if gpu_used:
            s1_upscaler.verify_resources(resources, recipe['upscaler'])
            s1_upscaler.verify_resources(staged_resources, recipe['upscaler'])
        # Do not publish a receipt for sources/toolchain changed during a long conversion.
        verify_toolchain(recipe)
        if digest(recipe_path) != recipe_identity:
            raise ValueError('Generation recipe changed while building')
        check_inputs(originals, inputs, ''.join(item['sha256'] for item in inputs))
        provenance = {'format': 'tse-generation-evidence', 'schema': 1, 'recipe': recipe['id'],
                      'recipe_version': recipe['version'], 'recipe_sha256': recipe_identity,
                      'hd_mode': recipe['hd_mode'], 'toolchain': toolchain, 'tools': recipe['tools'],
                      'inputs': inputs, 'extraction': reports, 'stage_imports': imports,
                      'generated_files': generated, 'driving_data': driving_data, 'frontend': frontend, 'cameras': cameras,
                      'hud': hud,
                      'original_input_generation_executed': True,
                      'gpu_used': gpu_used, 'upscaler': upscaler_identity, 'visual_acceptance': 'pending'}
        if differing:
            provenance['edition'] = {'status': 'unverified', 'differing_archives': differing}
        write_json(content/'generation.json', provenance)
        generated.append({'path': 'generation.json', 'size': (content/'generation.json').stat().st_size,
                          'sha256': digest(content/'generation.json')})
        receipt = {'format': 'tse-local-content', 'schema': 1, 'track': 'MAP1.scrm', 'cockpit': 'MAP1_cockpit.bin',
                   'driving_data': DRIVING_DATA, 'frontend': FRONTEND_MANIFEST, 'cameras': CAMERAS, 'hud': HUD_TABLE,
                   'originals': inputs, 'files': sorted(generated, key=lambda row: row['path']),
                   'recipe': {'id': recipe['id'], 'version': recipe['version'], 'sha256': recipe_identity,
                              'hd_mode': recipe['hd_mode'], 'generation_executed': True,
                              'gpu_used': gpu_used, 'upscaler': upscaler_identity, 'visual_acceptance': 'pending'}}
        if differing:
            receipt['recipe']['edition'] = provenance['edition']
        write_json(content/'content.json', receipt)
        receipt_identity = digest(content/'content.json')
        transaction.commit(content)
        return {'output': str(output), 'receipt_sha256': receipt_identity,
                'files': len(generated), 'recipe': recipe['id'], 'gpu_used': gpu_used,
                'staging_evidence': str(work), 'activated': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--originals', type=Path)
    parser.add_argument('--source-hashes', metavar='HEX', help='selected archive SHA256 hashes in recipe order')
    parser.add_argument('--gpu-luid', metavar='HEX', help='renderer adapter LUID in Windows byte order')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--check-toolchain', action='store_true')
    parser.add_argument('--quality', choices=('realesrgan', 'cpu'), default='realesrgan')
    parser.add_argument('--upscaler-dir', type=Path, help='reviewed pinned resources; no automatic download or CPU fallback')
    args = parser.parse_args()
    try:
        constrain_process()
        recipe_path = CPU_RECIPE_PATH if args.quality == 'cpu' else RECIPE_PATH
        if args.quality == 'cpu' and (args.upscaler_dir is not None or args.gpu_luid is not None):
            parser.error('GPU options are incompatible with explicit CPU mode')
        if args.check_toolchain:
            if args.source_hashes is not None or args.gpu_luid is not None:
                parser.error('--source-hashes and --gpu-luid require generation')
            recipe = load_recipe(recipe_path)
            result = verify_toolchain(recipe)
            if args.quality == 'realesrgan':
                s1_upscaler.verify_resources(args.upscaler_dir or DEFAULT_UPSCALER_ROOT, recipe['upscaler'])
                result = dict(result, upscaler=s1_upscaler.identity(recipe['upscaler']))
        else:
            if args.originals is None or args.out is None:
                parser.error('--originals and --out are required for generation')
            result = generate(args.originals, args.out, recipe_path=recipe_path, upscaler_dir=args.upscaler_dir,
                              source_hashes=args.source_hashes, gpu_luid=args.gpu_luid)
        print(json.dumps(result, indent=2), flush=True)
    except (OSError, ValueError, RuntimeError, importlib.metadata.PackageNotFoundError, subprocess.SubprocessError) as error:
        parser.exit(1, 'S1 generation failed: '+str(error)+'\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
