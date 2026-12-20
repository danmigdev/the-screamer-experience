"""Embed the two active recipes and their locked Python sources in the Windows setup build."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

TOOLS = Path(__file__).resolve().parent

# The recipe verifies sources for reproducibility. Packaging separately limits which
# modules may ship, so a new recipe cannot silently add developer utilities.
SETUP_SOURCES = frozenset(name + '.py' for name in (
    'add_shadow_mirrors cockpit3d crowd3d dash3d export_track flipbook ground_fill hd_materials hd_textures '
    'hud_assets lzw mirror_optics props3d repair_shadow '
    'add_fitted_mirrors fitted_cabin fitted_mirrors measured_details wheel_backs '
    'body_panels car_body car_contacts repair_tiger repair_hammer repair_rising_sun '
    'repair_panther repair_yankee repair_bullet s1_bodies '
    's1_cameras s1_detail s1_drive_data s1_frontend s1_generate s1_generation_worker s1_gpu s1_paint s1_poses s1_props s1_reverse s1_scenery s1_sky s1_upscaler '
    'safe_scrdat scr3d scrm_io scrmap scrspl scrspr scrtrack shadow_bonnet '
    'shadow_glazing shadow_interior shadow_mesh shadow_mirrors street_lamps surfaces '
    'terrain_blend trees veg_export veg_textures vegetation3d waterfalls'
).split())


def generation_files(tools=TOOLS):
    # Read the active recipe selection without importing the worker or any third-party packages.
    generator = (tools / 's1_generate.py').read_bytes()
    files = {}
    lock = None
    inputs = None
    for key, mode in (('RECIPE_PATH', 'realesrgan-x4'), ('CPU_RECIPE_PATH', 'cpu-bicubic-x4')):
        paths = re.findall(rf"^{key}\s*=\s*TOOLS/'(recipes/[a-zA-Z0-9_]+\.json)'\s*$",
                           generator.decode('utf-8'), re.MULTILINE)
        if len(paths) != 1:
            raise ValueError(f'Cannot identify the active {key}')
        data = (tools / paths[0]).read_bytes()
        recipe = json.loads(data)
        if (recipe.get('format') != 'tse-generation-recipe' or recipe.get('schema') != 1
                or recipe.get('hd_mode') != mode or not isinstance(recipe.get('tools'), dict)
                or not {'s1_generate.py', 's1_generation_worker.py'} <= recipe['tools'].keys()):
            raise ValueError(f'Invalid generation recipe: {paths[0]}')
        if lock is not None and lock != recipe['tools']:
            raise ValueError('The active generation recipes disagree on their source lock')
        if inputs is not None and inputs != recipe['inputs']:
            raise ValueError('The active generation recipes disagree on their input identities or order')
        lock = recipe['tools']
        inputs = recipe['inputs']
        files['tools/' + paths[0]] = data

    if lock.keys() != SETUP_SOURCES:
        raise ValueError('Unreviewed setup source list: ' + ', '.join(sorted(lock.keys() ^ SETUP_SOURCES)))
    for name, digest in lock.items():
        data = generator if name == 's1_generate.py' else (tools / name).read_bytes()
        if not data or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'Generation source differs from its versioned recipe: {name}')
        files['tools/' + name] = data
    return dict(sorted(files.items()))


def generation_zip(files):
    stream = io.BytesIO()
    with ZipFile(stream, 'w') as archive:
        for name, data in files.items():
            # ZipInfo's fixed epoch and explicit host system keep checkout metadata out of the build.
            entry = ZipInfo(name)
            entry.create_system = 0
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


def write_include(output):
    files = generation_files()
    payload = generation_zip(files)
    with output.open('w', encoding='ascii', newline='\n') as stream:
        stream.write('static constexpr unsigned char kGenerationZip[] = {\n')
        for start in range(0, len(payload), 24):
            stream.write(','.join(map(str, payload[start:start + 24])) + ',\n')
        stream.write('};\n')
        stream.write(f'static constexpr char kGenerationZipSha256[] = "{hashlib.sha256(payload).hexdigest()}";\n')
        stream.write('static constexpr struct { const char* path; size_t size; const char* sha256; } kGenerationFiles[] = {\n')
        for name, data in files.items():
            stream.write(f'    {{"{name}", {len(data)}, "{hashlib.sha256(data).hexdigest()}"}},\n')
        stream.write('};\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    write_include(parser.parse_args().output)
