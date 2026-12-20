"""Run one fixed trusted conversion stage under isolated Python, never from extracted data."""
import argparse
import importlib
import json
from pathlib import Path
import runpy
import sys
import warnings

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import s1_generate as generation

STAGES = {'export': 'export_track.py', 'hd': 'hd_textures.py', 'mirrors': 'add_shadow_mirrors.py', 'cockpit': 'cockpit3d.py', 'drive': 's1_drive_data.py',
          'sky': 's1_sky.py', 'scenery': 's1_scenery.py', 'reverse': 's1_reverse.py', 'props': 's1_props.py',
           'frontend': 's1_frontend.py', 'cameras': 's1_cameras.py', 'hud': 'hud_assets.py'}
# Stages that run guarded Real-ESRGAN inference in the default recipe.
INFERENCE_STAGES = {'hd': 'hd_textures', 'frontend': 's1_frontend', 'hud': 'hud_assets', 'props': 's1_props'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--recipe', type=Path, default=generation.RECIPE_PATH)
    parser.add_argument('--upscaler-dir', type=Path)
    parser.add_argument('--gpu-luid')
    parser.add_argument('stage', choices=STAGES)
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    generation.constrain_process()
    recipe = generation.load_recipe(args.recipe)
    generation.verify_toolchain(recipe)
    real = recipe['hd_mode'] == 'realesrgan-x4'
    resources = generation.s1_upscaler.verify_resources(args.upscaler_dir or generation.DEFAULT_UPSCALER_ROOT,
                                                       recipe['upscaler']) if real else None
    if not real and (args.upscaler_dir is not None or args.gpu_luid is not None):
        raise ValueError('CPU recipe cannot ignore an upscaler resource selection')
    upscaler_identity = None
    inference_calls = 0
    # Optional exporter imports must not silently change a pinned recipe's geometry.
    for module in ('veg_export', 'props3d', 'ground_fill', 'street_lamps', 'flipbook'):
        importlib.import_module(module)
    from PIL import Image
    warnings.simplefilter('error', Image.DecompressionBombWarning)
    script = TOOLS/STAGES[args.stage]
    sys.argv = [str(script), *args.arguments]
    try:
        if args.stage == 'mirrors':
            from add_shadow_mirrors import finish_generated
            content, track, extraction = args.arguments
            if track not in generation.TRACKS:
                raise ValueError('Expected a forward course for exterior mirrors')
            finish_generated(Path(content), track, Path(extraction), all_bodies=True)
        elif args.stage in INFERENCE_STAGES and real:
            hd = importlib.import_module(INFERENCE_STAGES[args.stage])
            if not args.gpu_luid:
                raise ValueError('GPU selection failed: missing preflight adapter')
            with generation.s1_upscaler.GpuSession(resources, args.gpu_luid) as session:
                upscaler_identity = generation.s1_upscaler.identity(recipe['upscaler'], session.device)
                def infer(root, model, source, destination):
                    nonlocal inference_calls
                    if Path(root).resolve() != resources or model != recipe['upscaler']['model']:
                        raise ValueError('HD stage attempted to change its pinned backend/model')
                    report = args.report.parent/('upscale_'+args.stage+'_'+str(inference_calls)+'.json')
                    generation.s1_upscaler.run(resources, recipe['upscaler'], source, destination, session, report)
                    inference_calls += 1
                result = hd.main(upscale_runner=infer, upscaler_identity=upscaler_identity)
                if result not in (0, None) or inference_calls == 0:
                    raise RuntimeError('Real-ESRGAN inference did not complete; cached/fallback output is not permitted')
        else:
            runpy.run_path(str(script), run_name='__main__')
    except SystemExit as result:
        if result.code not in (0, None):
            raise
    modules = {}
    for module in list(sys.modules.values()):
        name = getattr(module, '__file__', None)
        if not name:
            continue
        path = Path(name).resolve()
        if not path.is_relative_to(TOOLS) or path.suffix != '.py':
            continue
        relative = path.relative_to(TOOLS)
        if '.venv' in relative.parts or 'site-packages' in relative.parts:
            continue
        key = relative.as_posix()
        if key not in recipe['tools']:
            raise ValueError('Unpinned local conversion import: '+key)
        identity = generation.digest(path)
        if identity != recipe['tools'][key]:
            raise ValueError('Imported source changed: '+key)
        modules[key] = identity
    generation.write_json(generation.archives.checked_path(args.report),
                          {'stage': args.stage, 'modules': modules, 'gpu_used': inference_calls > 0,
                           'upscaler': upscaler_identity})
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
