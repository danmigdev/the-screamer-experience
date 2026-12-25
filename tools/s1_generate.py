"""Internal S1 local-generation worker; native tse.exe remains the product entry point.

Real-ESRGAN is the default; CPU bicubic is explicit opt-in, never automatic fallback.
Recipes never download, execute original media, reuse ambient packs, activate an
installation, or overwrite an existing output directory.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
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
import threading

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import safe_scrdat as archives
import hud_assets
import s1_drive_data
import s1_frontend
import s1_props
import s1_upscaler

RECIPE_PATH = TOOLS/'recipes/s1_tracks_realesrgan_v106.json'
CPU_RECIPE_PATH = TOOLS/'recipes/s1_tracks_cpu_v107.json'
DEFAULT_UPSCALER_ROOT = TOOLS.parent/'work/toolchains/realesrgan'
RECIPE_ID = 's1-tracks-shadow-realesrgan-v106'
PROFILES = {RECIPE_ID: ('106', 'realesrgan-x4'), 's1-tracks-shadow-cpu-v107': ('107', 'cpu-bicubic-x4')}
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
# v28 / CPU v29: support ordered track sets and individual HUD tables. Single-track payload unchanged.
# v29 / CPU v30: six forward circuits with animated HD materials and per-track sidecars.
# v30 / CPU v31: placed model poses and moving scenery, without changing the existing payload.
# v31 / CPU v32: the original reverse archives, paired with the forward circuit's graphics.
# v32 / CPU v33: monitor GPU resources without inspecting other applications. Outputs stay unchanged.
# v33 / CPU v34: keep trees and lamps clear of the driving walls and raise the cabin mirror.
# v34 / CPU v35: mount the cabin mirror on the car's centreline and refit its aim.
# v35 / CPU v36: pitch the centred mirror down to show trailing traffic.
# v36 / CPU v37 add local prop geometry, layouts and HD tiles in one file per direction.
# v37 / CPU v38 include the special modes' checkpoint clocks in the layout.
# v38 / CPU v39 carry all three ordinary model columns in each prop layout.
# v39 / CPU v40 add the installed model's second paint and matching cockpit colours.
# v40 / CPU v41 extend the material table to the paired rival bodies.
# v41 / CPU v42 preserve individual rivals and marker pace in the classic driving data.
# v42 / CPU v43 add LOW scenery placements from the paired graphics layouts.
# v44 / CPU v45 reconstruct a sky per forward course, shared with the reverse layout.
# v46 / CPU v47 record which ordinary models have a rebuilt body and cockpit on every layout.
# v48 / CPU v49 project the original central bonnet marking along the car's centre plane.
# v50 / CPU v51 build the detailed Shadow cockpit and its matching second paint.
# v52 / CPU v53 separate the contact surface from the visible Shadow wheel arches.
# v54 / CPU v55 verify and inventory both HD paint groups independently of player eligibility.
# v56 / CPU v57 append exterior mirrors after the HD material classification.
# v58 / CPU v59 classify both paints from the rendered triangles alone.
# v60 / CPU v61 preserve each original contact surface under the rebuilt, paintable bodies.
# v62 / CPU v63 fit the full cockpit roster. Only ordinary cars enter the
# always-available list. The last cockpit still needs the in-game unlock.
# v64 / CPU v65 close the cowl, fit the window trim and aim the fitted mirrors.
# v66 / CPU v67 close exposed wheel backs after fitting mirrors.
# v68 / CPU v69 fit the wheel and grip to the instrument sight lines.
# v70 / CPU v71 clear the indicator lamps and recover the original instrument faces.
# v72 / CPU v73 place the original gear and single-speed status artwork on the instrument faces.
# v74 / CPU v75 keep the last gear visible under the steering rim.
# v76 / CPU v77 fit the Shadow outlet and use the original round gear symbols.
# v78 / CPU v79 check fitted steering clearance across live gear marks.
# v80 / CPU v81 fit the inner door returns and mark opaque upholstery materials.
# v82 / CPU v83 keep the top of the centre stack behind the fitted vent.
# v84 / CPU v85 clear the passenger-side controls at the door return.
# v86 / CPU v87 keep the Shadow front fenders closed above the moving tyres.
# v88 / CPU v89 round the tyre shoulders and front arches, and align the Yankee bonnet.
# v90 / CPU v91 seat the exterior mirror gaskets on opaque panels without changing aim.
# v92 / CPU v93 blend the front wheelarches into the nose and follow the new lip in the paint.
# v94 / CPU v95 fit the Shadow driver to the shorter steering column.
# v96 / CPU v97 smooth the raised lip on the wood-backed instrument surround.
# v98 / CPU v99 keep the flanking controls clear of the instrument surround.
# v100 / CPU v101 keep the turn markings on both faces of chevron boards.
# v102 / CPU v103 include the race and scenery sound tables in local front-end packs.
# v104 / CPU v105 add the stereo panel, speech tables and optional bend observations.
# v106 / CPU v107 remove retired cockpit coordinates from the generator.
COCKPIT_MODELS = tuple(range(7))
ORDINARY_MODELS = COCKPIT_MODELS[:-1]
FRONTEND_METHOD_KEYS = {'menu_letter_marks': s1_frontend.LETTER_MARK_METHODS,
                        'race_screen': s1_frontend.RACE_SCREEN_METHODS}
TRACKS = hud_assets.TRACKS
REVERSED = tuple(t+'I' for t in TRACKS)
LAYOUTS = TRACKS + REVERSED


def graphics_track(layout):
    if layout not in LAYOUTS:
        raise ValueError('Unknown S1 layout')
    return layout[:-1] if layout in REVERSED else layout



INPUT_LAYOUT = {name: folder for t in TRACKS for name, folder in (
    (f'DATA/{t}.DAT', t), (f'GFX/{t}H.DAT', t+'H'))}
INPUT_LAYOUT.update({f'DATA/{t}.DAT': t for t in REVERSED})
INPUT_LAYOUT.update({f'GFX/{t}L.DAT': t+'L' for t in TRACKS})
INPUT_LAYOUT.update({'GFX/GAME.DAT': 'GAME', 'DATA/GEN.DAT': 'GEN', 'GFX/GRAF.DAT': 'GRAF', 'GFX/MENU.DAT': 'MENU',
                     'DATA/LOCAL.DAT': 'LOCAL', 'DATA/SOUND.DAT': 'SOUND', 'DATA/MUSIC.DAT': 'MUSIC'})


def track_members(track):
    return ((f'{track}/{track}OPP.SPL', f'{track}/{track}.MRK', f'{track}H/{track}.COL',
             f'{track}H/{track}.MLB', f'{track}H/{track}.UNR', f'{track}H/{track}.MMP',
             f'{track}L/{track}.UNR', f'{track}L/{track}.MMP',
             f'{track}/{track}DAT.DTR', f'{track}/{track}ANM.SPL',
             f'{track}/{track}OST.SPL', f'{track}/{track}CNG.SPL', f'{track}/{track}SLA.SPL', f'{track}/{track}SLA.MRK',
             f'{track}H/AUTO00.3DX', f'{track}/{track}CAM.SPL', f'{track}/{track}RPL.SPL')
            + tuple(f'{track}/{track}{letter}.DTR' for letter in 'ABCDE') + tuple(hud_assets.required_for(track)))


REQUIRED_MEMBERS = tuple(dict.fromkeys(
    tuple(name for t in TRACKS for name in track_members(t))
    + tuple(t+'I/'+name.split('/')[1] for t in TRACKS for name in track_members(t) if name.startswith(t+'/'))
    + ('GAME/COCK00AH.PKC', 'GEN/CARS.DTR')
    + tuple(s1_frontend.REQUIRED) + tuple(s1_frontend.RACE_REQUIRED)))
# The original front end (tools/s1_frontend.py): a directory of the content, named by content.json.
FRONTEND_DIR = 'frontend'
FRONTEND_MANIFEST = FRONTEND_DIR + '/' + s1_frontend.MANIFEST
FRONTEND_ARCHIVES = ('GFX/GRAF.DAT', 'GFX/MENU.DAT', 'DATA/LOCAL.DAT', 'DATA/SOUND.DAT', 'DATA/MUSIC.DAT')
# The classic S1 driving model's data (tools/s1_drive_data.py; the engine's --driving-data).
DRIVING_DATA = 'MAP1_drive.json'
DRIVING_DATA_FORMAT, DRIVING_DATA_VERSION = s1_drive_data.FORMAT, s1_drive_data.VERSION
# The track's original camera posts (tools/s1_cameras.py; the attract cameras of the S1 intro, S1-072 increment 2).
# v7 / CPU v8 add this stage after the others, whose outputs are unchanged.
CAMERAS = 'MAP1_cameras.json'
CAMERAS_FORMAT, CAMERAS_VERSION = 'tse-s1-cameras', 1
# Only the menu pack is shared. Each track keeps its own HUD palette, radar and material tables.
REQUIRED_SUFFIXES = ('.scrm', '_cockpit.bin', '_hd.bin', '_hd.png', '_hd_materials.json', '_hd_paint.bin',
                     '_drive.json', '_motion.bin', '_poses.bin', '_props.bin', '_cameras.json', '_hud.png', '_hud.bin', '_hud.json')
OPTIONAL_SUFFIXES = ('_cockpit.json', '_hd_panes.png', '_lights.bin', '_lamps.json', '_veg_stats.json')
def output_names(suffixes):
    return {t+s for t in LAYOUTS for s in suffixes if t in TRACKS or not s.startswith('_hd')}


SKY_OUTPUTS = {t+'_skyhd.png' for t in TRACKS}
REQUIRED_OUTPUTS = output_names(REQUIRED_SUFFIXES) | SKY_OUTPUTS | {FRONTEND_DIR}
ALLOWED_OUTPUTS = REQUIRED_OUTPUTS | output_names(OPTIONAL_SUFFIXES)
REVERSE_STAGES = ('reverse', 'drive', 'cameras')
TRACK_STAGES = ('export', 'sky', 'cockpit', 'hd', 'mirrors', 'drive', 'scenery', 'cameras', 'hud', 'props')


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
            or profile is None or (recipe.get('version'), recipe.get('hd_mode')) != profile or 'track' in recipe
            or recipe.get('tracks') != list(LAYOUTS) or recipe.get('animated_textures') is not True
            or recipe.get('moving_scenery') is not True or recipe.get('props') is not True
            or recipe.get('detail_layout') is not True or recipe.get('sky_hd') is not True
            or recipe.get('manual_paint') is not True or recipe.get('rival_paint') is not True):
        raise ValueError('Unsupported local-generation recipe; historical source locks are not silently upgraded')
    # Reject edited lists, including JSON booleans and floats that compare equal to integers.
    ready = recipe.get('ready_cars')
    if ready != list(ORDINARY_MODELS) or any(type(entry) is not int for entry in ready):
        raise ValueError('Unsupported ready cars for this generation recipe')
    if recipe['hd_mode'] == 'realesrgan-x4':
        s1_upscaler.validate_spec(recipe.get('upscaler'))
    elif 'upscaler' in recipe:
        raise ValueError('CPU recipe cannot claim Real-ESRGAN resource provenance')
    if not isinstance(recipe.get('inputs'), list) or len(recipe['inputs']) != len(INPUT_LAYOUT):
        raise ValueError('Recipe must identify all S1 input archives')
    if [r['path'] for r in recipe['inputs']] != list(INPUT_LAYOUT):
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


def stage_arguments(stage, extraction, content, empty_sources, recipe, upscaler_root=None, *, track='MAP1'):
    graphics_track(track)
    if stage not in (REVERSE_STAGES if track in REVERSED else TRACK_STAGES + ('frontend',)):
        raise ValueError('Unsupported stage for layout')
    if stage == 'mirrors':
        return [str(content), track, str(extraction)]
    if stage == 'sky':
        return ['--track', str(content/(track+'.scrm')), '--out', str(content/(track+'_skyhd.png'))]
    if stage == 'reverse':
        return ['--extract', str(extraction), '--track', track, '--out', str(content)]
    if stage == 'export':
        # SURF's legacy table lookup is outside the recipe's input closure.
        return [str(extraction), track, 'AUTO00', str(content/(track+'.scrm')), '--no-surfaces',
                '--no-terrain-blend', '--no-waterfalls', '--scenery-poses', '--roadside-clearance', '--detail-layout', '--rebuild-cars']
    if stage == 'hd':
        # --mlb: the track's material file, which names the materials that take the remaster's own class.
        args = [str(content/(track+'.scrm')), '--out', str(content), '--jobs', '1', '--detail', '0.6',
                '--reflect', '1', '--full-res', str(empty_sources), '--mlb', str(extraction/(track+'H')/(track+'.MLB')),
                '--paint', str(content/(track+'_hd_paint.bin'))]
        if recipe['hd_mode'] == 'cpu-bicubic-x4':
            return args + ['--cpu-upscale', '--no-upscayl']
        if upscaler_root is None:
            raise ValueError('The default Real-ESRGAN stage requires verified resources')
        return args + ['--upscayl', str(upscaler_root), '--model', recipe['upscaler']['model']]
    if stage == 'cockpit':
        return [str(extraction), track, str(content/(track+'.scrm')), str(content/(track+'_cockpit.bin')),
                '--cars', ','.join(map(str, COCKPIT_MODELS)), '--manual-paint', '--rival-paint']
    if stage == 'drive':
        return ['--extract', str(extraction), '--track', track, '--out', str(content/(track+'_drive.json'))]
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
    if stage == 'scenery':
        return ['--extract', str(extraction), '--track', track, '--out', str(content/(track+'_motion.bin'))]
    if stage == 'cameras':
        return ['--extract', str(extraction), '--track', track, '--out', str(content/(track+'_cameras.json'))]
    if stage in ('hud', 'props'):
        args = ['--extract', str(extraction), '--track', track, '--out', str(content)]
        if stage == 'hud':
            args.append('--per-track')
        if recipe['hd_mode'] == 'cpu-bicubic-x4':
            return args + ['--cpu-upscale']
        if upscaler_root is None:
            raise ValueError('The default Real-ESRGAN stage requires verified resources')
        return args + ['--upscayl', str(upscaler_root), '--model', recipe['upscaler']['model']]
    raise ValueError('Unknown generation stage')


def run_stage(stage, extraction, content, work, *, recipe_path=RECIPE_PATH, upscaler_root=None, gpu_luid=None,
              track=None):
    recipe = load_recipe(recipe_path)
    arguments = stage_arguments(stage, extraction, content, work/'empty-fullres', recipe, upscaler_root,
                                track=track or 'MAP1')
    logs = work/'logs'/track if track else work/'logs'
    command = [sys.executable, '-I', '-B', str(TOOLS/'s1_generation_worker.py'), '--recipe', str(recipe_path),
               '--report', str(logs/(stage+'_imports.json'))]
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
    log_path = logs/(stage+'.log')
    with log_path.open('x', encoding='utf-8') as log:
        result = subprocess.run(command, cwd=TOOLS.parent, env=env, stdout=log, stderr=subprocess.STDOUT,
                                timeout=900, creationflags=flags)
    if result.returncode:
        if gpu_luid is not None:
            # Preserve the specific setup advice without copying private paths.
            with log_path.open('rb') as log:
                log.seek(max(0, log.seek(0, os.SEEK_END)-4096))
                tail = log.read().decode('utf-8', errors='replace')
            for reason in ('GPU selection failed', 'GPU resource gate', 'Another TSE GPU operation'):
                if reason in tail:
                    raise ValueError(f'{reason} during {stage}')
        raise ValueError('Generation stage failed: '+stage+'; inspect its retained local log')
    return json.loads((logs/(stage+'_imports.json')).read_text(encoding='utf-8'))


def valid_opponents(pace):
    """The legacy means must still describe the individual rows in the same file."""
    drivers = pace.get('drivers') if isinstance(pace, dict) else None
    if (not isinstance(drivers, list) or not 1 <= len(drivers) <= s1_drive_data.MAX_DRIVERS
            or type(pace.get('rows')) is not int or pace['rows'] != len(drivers)):
        return False
    for driver in drivers:
        if not isinstance(driver, dict):
            return False
        for _, key, _, low, high in s1_drive_data.DRIVER_FIELDS:
            if type(driver.get(key)) not in (int, float) or not low <= driver[key] <= high:
                return False
    return all(type(pace.get(key)) in (int, float) and pace[key] == sum(d[key] for d in drivers) / len(drivers)
               for key in ('max_speed_mps', 'accel_mps2'))


def check_paint_jobs(cars, jobs, track):
    """Every gearbox entry must have its corresponding HD paint, including rivals."""
    expected = set()
    for row in cars:
        if (not isinstance(row, dict) or type(row.get('model')) is not int or row['model'] < 0
                or type(row.get('automatic')) is not bool):
            raise ValueError('Invalid car paint entry on '+track)
        expected.add((row['model'], row['automatic']))
    if len(expected) != len(cars) or expected != jobs:
        raise ValueError('HD paint jobs do not match the driving entries on '+track)


def driving_data_record(path, reports, track, ready_cars, paint_jobs):
    """Checks the generated classic driving data (format, version, track, racing line inside the
    drivable area) and that every source it names is a member extracted from the recipe's archives
    with the same SHA256. Returns its receipt record (identity and source identities)."""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if (not isinstance(data, dict) or data.get('format') != DRIVING_DATA_FORMAT
            or data.get('version') != DRIVING_DATA_VERSION or data.get('track') != track):
        raise ValueError('Classic driving data has an unsupported format, version or track')
    zones = data.get('zones')
    if (not data.get('cars') or not isinstance(zones, list) or not zones
            or not data.get('checks', {}).get('racing_lines_inside')):
        raise ValueError('Classic driving data has no cars, no zones or a racing line off the drivable area')
    automatic = {car['model'] for car in data['cars'] if isinstance(car, dict)
                 and type(car.get('model')) is int and car.get('automatic') is True}
    if not automatic.issuperset(ready_cars):
        raise ValueError('Missing automatic driving data for a ready car on '+track)
    check_paint_jobs(data['cars'], paint_jobs, track)
    if not all(isinstance(z, dict) and s1_drive_data.valid_marker_pace(z.get('pace')) for z in zones):
        raise ValueError('Classic driving data needs a pace for each marker')
    opponents = data.get('opponents')
    bonus = data.get('checkpoint_bonus_s')
    if (not isinstance(opponents, list) or len(opponents) != len(s1_drive_data.DIFFICULTY_FILES)
            or not isinstance(bonus, list) or len(opponents) != len(bonus) or not all(map(valid_opponents, opponents))):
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
        folder = name.split('/', 1)[0]
        if folder not in ('GEN', track, graphics_track(track)+'H') or archive_of[folder] != members[name][0]:
            raise ValueError('Classic driving data source maps to an unexpected archive: '+name)
        sources.append({'file': name, 'sha256': source['sha256'], 'archive': members[name][0]})
    if not sources or 'GEN/CARS.DTR' not in {s['file'] for s in sources}:
        raise ValueError('Classic driving data does not identify its car records')
    return {'path': Path(path).name, 'size': Path(path).stat().st_size, 'sha256': digest(path),
            'format': data['format'], 'version': data['version'], 'track': data['track'], 'sources': sources}


def cameras_record(path, reports, track):
    """Checks the generated camera posts (format, version, track, attract posts with known close-in codes) and that
    every source it names is a member extracted from the recipe's archives with the same SHA256. Returns its receipt
    record (identity, counts and source identities)."""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if (not isinstance(data, dict) or data.get('format') != CAMERAS_FORMAT
            or data.get('version') != CAMERAS_VERSION or data.get('track') != track):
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
        folder = name.split('/', 1)[0]
        if folder not in ('GEN', track, graphics_track(track)+'H') or archive_of[folder] != members[name][0]:
            raise ValueError('Camera posts source maps to an unexpected archive: '+name)
        sources.append({'file': name, 'sha256': source['sha256'], 'archive': members[name][0]})
    if f'{track}/{graphics_track(track)}CAM.SPL' not in {s['file'] for s in sources}:
        raise ValueError('Camera posts do not identify their attract spline')
    return {'path': Path(path).name, 'size': Path(path).stat().st_size, 'sha256': digest(path),
            'format': data['format'], 'version': data['version'], 'track': data['track'],
            'counts': {'attract': len(attract), 'replay': len(replay)}, 'sources': sources}


def hud_record(content, reports, recipe, track, upscaler_identity=None):
    """Checks the generated HUD art (manifest, files and hashes, the table's rectangles and radar walls, the methods of the
    selected recipe) and that every source it names is a member extracted from the recipe's archives. Returns its receipt
    record (identity, methods, counts and source identities)."""
    if track in REVERSED:
        from s1_reverse import validate_hud
        manifest = validate_hud(content, track)
    else:
        manifest = hud_assets.validate(content, track, per_track=True)
    network = 'cpu-bicubic-x4' if recipe['hd_mode'] == 'cpu-bicubic-x4' else 'realesrgan-x4'
    methods = manifest.get('methods', {})
    if (methods.get('pictures'), methods.get('sprites'), methods.get('fonts')) != (network, network, 'scale4x'):
        raise ValueError('HUD art did not use the selected recipe; fallback is not permitted')
    if network == 'realesrgan-x4' and (upscaler_identity is None or manifest.get('upscaler') != upscaler_identity):
        raise ValueError('HUD Real-ESRGAN output is missing its verified backend/model provenance')
    if network == 'cpu-bicubic-x4' and manifest.get('upscaler') is not None:
        raise ValueError('CPU HUD output cannot claim Real-ESRGAN provenance')
    required = hud_assets.required_for(graphics_track(track))
    if manifest.get('track') != track or manifest.get('sources') != required:
        raise ValueError('HUD art names an unexpected track or sources')
    archive_of = {folder: archive for archive, folder in INPUT_LAYOUT.items()}
    sources = []
    for name in required:
        archive = archive_of[name.split('/', 1)[0]]
        match = [m for m in reports[archive]['members'] if INPUT_LAYOUT[archive]+'/'+m['path'] == name]
        if len(match) != 1:
            raise ValueError('HUD source member is not an extracted recipe input: '+name)
        sources.append({'file': name, 'sha256': match[0]['sha256'], 'archive': archive})
    path = Path(content)/(track+'_hud.json')
    return {'path': path.name, 'table': track+'_hud.bin', 'atlas': track+'_hud.png', 'size': path.stat().st_size, 'sha256': digest(path),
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
    paint_jobs = None
    for track in recipe['tracks']:
        jobs = validate_track(content, track, recipe, upscaler_identity)
        if paint_jobs is not None and paint_jobs != jobs:
            raise ValueError('Inconsistent HD paint jobs on '+track)
        paint_jobs = jobs
    files = [{'path': path.relative_to(content).as_posix(), 'size': path.stat().st_size, 'sha256': digest(path)}
             for path in paths]
    return files, paint_jobs


def check_ready_cockpits(path, ready_cars):
    """A sparse SCKP has placeholder model rows. Require an actual part for each ready model."""
    with path.open('rb') as stream:
        header = stream.read(28)
        if len(header) != 28 or header[:8] != struct.pack('<4sI', b'SCKP', 2):
            raise ValueError('Invalid generated cockpit header')
        models, parts, vertices, indices, rows = struct.unpack_from('<5I', header, 8)
        size = 28 + models*256 + parts*96 + vertices*48 + indices*4 + rows*1024
        if not vertices or not 1 <= parts <= 4096 or size != path.stat().st_size:
            raise ValueError('Invalid generated cockpit extent')
        stream.seek(models*256, 1)
        present = set()
        for _ in range(parts):
            owner, _, start, count = struct.unpack_from('<4I', stream.read(96), 32)
            if owner < models and count and count % 3 == 0 and start+count <= indices:
                present.add(owner)
        if not present.issuperset(ready_cars):
            raise ValueError('Missing cockpit for a ready car in '+path.name)


def validate_shadow_parts(stream, parts, indices):
    """The visible car and its fixed contact surface have distinct index ranges."""
    import car_contacts
    import repair_shadow
    pending = {}
    seen = set()
    body = contacts = None
    for _ in range(parts):
        part = stream.read(64)
        if len(part) != 64:
            raise ValueError('Truncated generated part table')
        start, count, kind, owner = struct.unpack_from('<4I', part, 32)
        revision = struct.unpack_from('<f', part, 60)[0]
        if kind == 1 and part[:32].split(b'\0', 1)[0] == b'auto00':
            if body is not None or owner >= 16 or revision != repair_shadow.MIRROR_REVISION:
                raise ValueError('Expected one current Shadow body with exterior mirrors')
            body = owner, start, start + count
        elif kind == 1:
            if (owner >= 16 or owner in seen or revision != car_contacts.LEGACY_MIRRORS_REVISION
                    or not count or count % 3 or start % 3 or start + count > indices):
                raise ValueError('Invalid generated car body')
            pending[owner] = start
            seen.add(owner)
        elif kind == repair_shadow.CONTACT_KIND and owner in pending:
            if (revision != car_contacts.LEGACY_CONTACTS_REVISION or not count or count % 3 or start % 3
                    or start + count > pending.pop(owner) or any(struct.unpack_from('<3f', part, 48))):
                raise ValueError('Invalid generated car contact shell')
        elif kind == repair_shadow.CONTACT_KIND:
            if (body is None or contacts is not None or owner != body[0] or revision != repair_shadow.REVISION
                    or not count or count % 3 or start % 3 or start + count > indices
                    or (start < body[2] and start + count > body[1])):
                raise ValueError('Invalid generated Shadow contact shell')
            contacts = owner
    if contacts is None:
        raise ValueError('Missing generated Shadow contact shell')
    if pending or contacts in seen:
        raise ValueError('Missing or ambiguous generated car contact shell')


def validate_track(content, track, recipe, upscaler_identity):
    art = graphics_track(track)
    check_ready_cockpits(content/(track+'_cockpit.bin'), COCKPIT_MODELS)
    for name, magic, versions in ((track+'.scrm', b'SCRM', {5}), (art+'_hd.bin', b'SCHD', {2})):
        with (content/name).open('rb') as stream:
            header = stream.read(8)
        if len(header) != 8 or header[:4] != magic or struct.unpack_from('<I', header, 4)[0] not in versions:
            raise ValueError('Unsupported generated header: '+name)
    with (content/(track+'.scrm')).open('rb') as stream:
        header = stream.read(60)
        if len(header) != 60:
            raise ValueError('Truncated generated track header')
        vertices, indices, parts, width, height, lines = struct.unpack_from('<6I', header, 8)
        if not all((vertices, indices, parts, width, height, lines)) or parts > 100000:
            raise ValueError('Generated track has no usable geometry/racing lines')
        import repair_shadow
        validate_shadow_parts(stream, parts, indices)
        stream.seek(60)
        bodies = {}
        for _ in range(parts):
            part = stream.read(64)
            if len(part) != 64:
                raise ValueError('Truncated generated part table')
            start, count, kind, owner = struct.unpack_from('<4I', part, 32)
            if (kind == 1 and part[:32].split(b'\0', 1)[0] == f'auto{owner:02d}'.encode('ascii')
                    and count and count % 3 == 0 and start+count <= indices):
                bodies[owner] = struct.unpack_from('<f', part, 60)[0]
        if bodies.get(0) != repair_shadow.MIRROR_REVISION:
            raise ValueError('Missing the ready Shadow body with exterior mirrors')
        if bodies.keys() != set(COCKPIT_MODELS):
            raise ValueError('Missing body for a ready car on '+track)
    from PIL import Image
    if track == art:
        with Image.open(content/(art+'_skyhd.png')) as sky:
            if sky.format != 'PNG' or sky.mode != 'RGBA' or sky.size != (4096, 3072) or sky.is_animated:
                raise ValueError('Invalid generated HD sky for '+art)
            sky.verify()
    with Image.open(content/(art+'_hd.png')) as image:
        atlas_size = image.size
        image.verify()
    metadata = json.loads((content/(art+'_hd_materials.json')).read_text(encoding='utf-8'))
    for suffix, magic in (('_motion.bin', b'SMOT'), ('_poses.bin', b'SPOS')):
        with (content/(track+suffix)).open('rb') as stream:
            data = stream.read(24)
        if len(data) != 24 or data[:16] != struct.pack('<4sI8s', magic, 1, track.encode('ascii')):
            raise ValueError('Wrong scenery format or track: '+track+suffix)
        if magic == b'SMOT' and struct.unpack_from('<2I', data, 16) != (width, height):
            raise ValueError('Scenery atlas differs from '+track)
    s1_props.check_header(content/(track+'_props.bin'), track, width, height)
    expected_base = 'realesrgan' if recipe['hd_mode'] == 'realesrgan-x4' else 'cpu-bicubic'
    if metadata.get('base') != expected_base:
        raise ValueError('HD output did not use the selected recipe; fallback is not permitted')
    if expected_base == 'realesrgan':
        if upscaler_identity is None or metadata.get('upscaler') != upscaler_identity:
            raise ValueError('Real-ESRGAN output is missing its verified backend/model provenance')
        for key, value in s1_upscaler.identity(recipe['upscaler']).items():
            if upscaler_identity.get(key) != value:
                raise ValueError('Real-ESRGAN output provenance differs from the selected resource lock')
    from hd_textures import validate_animations
    # Each forward pair is checked independently. Check the same table against
    # the reverse geometry too, without writing a second atlas or manifest.
    if track in REVERSED:
        metadata = dict(metadata, track=track, atlas=track+'_hd.png')
    jobs = set()
    validate_animations(content/(track+'.scrm'), content/(art+'_hd.bin'), metadata, atlas_size,
                        content/(art+'_hd_paint.bin'), paint_jobs=jobs)
    if {model for model, automatic in jobs if automatic} != bodies.keys():
        raise ValueError('HD paint jobs do not cover the car bodies on '+track)
    # The HD table covers the exteriors. Independently require a compatible
    # interior colour table for every manual entry in the same scene.
    import s1_paint
    with (content/(art+'_hd_paint.bin')).open('rb') as stream:
        _, version, _, mask, *_ = s1_paint.HEADER.unpack(stream.read(s1_paint.HEADER.size))
    paired = {model for model, automatic in jobs if not automatic}
    if (version != 2 or paired != set(ORDINARY_MODELS)
            or mask != sum(1 << model for model in paired)):
        raise ValueError('Missing paired cockpit colours on '+track)
    return jobs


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
    sounds = tuple(row['source'] for row in manifest['tables'] if row.get('source') in s1_frontend.RACE_SOUND_TABLES)
    panel = ('GAME/CDFRONTH.PKC',) if any(s['name'] == 'CDFRONTH.PKC' for s in manifest['sprites']) else ()
    for name in ('GEN/MENU.DTR', 'MAP1H/MAP1.COL') + sounds + panel + (tuple(s1_frontend.RACE_REQUIRED) if methods.get('race_screen') else ()):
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


def content_layout(tracks, generated):
    """Bind the receipt to the ordered selection and the inventoried output filenames."""
    if tracks is None:
        return {'schema': 1, 'track': 'MAP1.scrm', 'cockpit': 'MAP1_cockpit.bin',
                'driving_data': DRIVING_DATA, 'cameras': CAMERAS, 'hud': 'GAME_hud.bin'}
    if not isinstance(tracks, list) or not tracks:
        raise ValueError('Expected a non-empty track list')
    paths = {entry['path'] for entry in generated}
    rows, seen = [], set()
    for track in tracks:
        art = graphics_track(track)
        if art not in tracks:
            raise ValueError('Missing paired forward track')
        if track in seen:
            raise ValueError('Duplicate track in generation recipe')
        seen.add(track)
        row = dict(track=track+'.scrm', hd_table=art+'_hd.bin', hd_texture=art+'_hd.png',
                   cockpit=track+'_cockpit.bin', driving_data=track+'_drive.json',
                   cameras=track+'_cameras.json', hud=track+'_hud.bin',
                   motion=track+'_motion.bin', poses=track+'_poses.bin')
        if track+'_props.bin' in paths:
            row['props'] = track+'_props.bin'
        missing = (set(row.values()) | {track+'_hud.png', track+'_hud.json'}) - paths
        if missing:
            raise ValueError('Missing track outputs: ' + ', '.join(sorted(missing)))
        rows.append(row)
    return {'schema': 2, 'tracks': rows}


def run_stages(tracks, extraction, content, work, recipe_path, resources, gpu_luid):
    # Bound simultaneous geometry conversions. A single worker owns the adapter
    # at a time, including setup and validation of each upscaling batch.
    adapter = threading.Lock()
    failed = threading.Event()

    def convert(stage, track=None):
        return run_stage(stage, extraction, content, work, track=track, recipe_path=recipe_path,
                         upscaler_root=resources, gpu_luid=gpu_luid)

    def convert_track(track):
        result = {}
        (work/'logs'/track).mkdir()
        try:
            for stage in (REVERSE_STAGES if track in REVERSED else TRACK_STAGES):
                if failed.is_set():
                    break
                if resources is not None and stage in ('hd', 'hud', 'props'):
                    with adapter:
                        if failed.is_set():
                            break
                        result[stage] = convert(stage, track)
                else:
                    result[stage] = convert(stage, track)
        except Exception:
            failed.set()
            raise
        return track, result

    with ThreadPoolExecutor(max_workers=2) as pool:
        imports = dict(pool.map(convert_track, (t for t in tracks if t in TRACKS)))
        # Every forward stage, including the selected upscaler, must succeed
        # before the paired layouts can consume those files.
        imports.update(pool.map(convert_track, (t for t in tracks if t in REVERSED)))
    imports['frontend'] = convert('frontend')
    return imports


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
        imports = run_stages(recipe['tracks'], extraction, content, work, recipe_path, staged_resources, gpu_luid)
        upscaler_identity = imports['frontend'].get('upscaler')
        if gpu_used:
            stages = [imports['frontend']] + [imports[t][key] for t in TRACKS for key in ('hd', 'hud', 'props')]
            if not upscaler_identity or any(not report.get('gpu_used') or report.get('upscaler') != upscaler_identity
                                            for report in stages):
                raise ValueError('All Real-ESRGAN stages must report completed inference on the same backend')
        generated, paint_jobs = validate_outputs(content, recipe, upscaler_identity)
        frontend = frontend_record(content/FRONTEND_DIR, reports, recipe, upscaler_identity)
        inventory = {row['path']: row for row in generated}
        records = [dict(track=t, motion=inventory[t+'_motion.bin'], poses=inventory[t+'_poses.bin'],
                        props=inventory[t+'_props.bin'],
                        driving_data=driving_data_record(content/(t+'_drive.json'), reports, t, recipe['ready_cars'], paint_jobs),
                        cameras=cameras_record(content/(t+'_cameras.json'), reports, t),
                        hud=hud_record(content, reports, recipe, t, upscaler_identity)) for t in recipe['tracks']]
        if gpu_used:
            s1_upscaler.verify_resources(resources, recipe['upscaler'])
            s1_upscaler.verify_resources(staged_resources, recipe['upscaler'])
        # Do not publish a receipt for sources/toolchain changed during a long conversion.
        verify_toolchain(recipe)
        if digest(recipe_path) != recipe_identity:
            raise ValueError('Generation recipe changed while building')
        check_inputs(originals, inputs, ''.join(item['sha256'] for item in inputs))
        paints = [{'model': model, 'automatic': automatic}
                  for model, automatic in sorted(paint_jobs, key=lambda pair: (pair[0], not pair[1]))]
        provenance = {'format': 'tse-generation-evidence', 'schema': 1, 'recipe': recipe['id'],
                      'recipe_version': recipe['version'], 'recipe_sha256': recipe_identity,
                      'hd_mode': recipe['hd_mode'], 'toolchain': toolchain, 'tools': recipe['tools'],
                      'inputs': inputs, 'extraction': reports, 'stage_imports': imports,
                      'generated_files': generated, 'tracks': records, 'frontend': frontend,
                      'ready_cars': recipe['ready_cars'], 'paint_jobs': paints,
                      'original_input_generation_executed': True,
                      'gpu_used': gpu_used, 'upscaler': upscaler_identity, 'visual_acceptance': 'pending'}
        if differing:
            provenance['edition'] = {'status': 'unverified', 'differing_archives': differing}
        write_json(content/'generation.json', provenance)
        generated.append({'path': 'generation.json', 'size': (content/'generation.json').stat().st_size,
                          'sha256': digest(content/'generation.json')})
        receipt = {'format': 'tse-local-content', **content_layout(recipe.get('tracks'), generated),
                   'frontend': FRONTEND_MANIFEST, 'ready_cars': recipe['ready_cars'], 'paint_jobs': paints,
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
