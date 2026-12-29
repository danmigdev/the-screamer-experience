"""The Python test suite of the test pipeline (.github/workflows/tests.yml). Runs every module that works on invented
data, without the original game or generated content: modules that need them skip their content checks when
TSE_S1_CONTENT is not set. TSE_INSTALL_TEST_EXE should point to the built tse.exe. Exit code 0 only if every test
passes. Usage (from the repository root or tools/): python tools/run_ci_tests.py"""
import os
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
MODULES = [
    'test_release_baseline',
    'test_no_local_paths', 'test_package_release', 'test_ymfm', 'test_s1_fm', 'test_content_index', 'test_requirements',
    'test_installation', 'test_run_s1_demo', 'test_s1_upscaler', 'test_safe_scrdat', 'test_s1_generate',
    'test_s2_archives',
    'test_s2_mode_boundaries', 'test_s2_relay_exclusion',
    'test_repair_shadow', 'test_repair_tiger', 'test_repair_hammer', 'test_repair_rising_sun',
    'test_car_contacts', 'test_s1_bodies', 'test_repair_panther', 'test_repair_yankee', 'test_repair_bullet', 'test_shadow_bonnet', 'test_shadow_glazing', 'test_s1_sky',
    'test_wheel_backs', 'test_fitted_cabin', 'test_fitted_mirrors', 'test_measured_details',
    'test_shadow_interior', 'test_shadow_mirrors', 'test_mirror_optics', 'test_check_s1_races', 'test_check_s1_candidate', 'test_surfaces', 'test_s2_verify',
    'test_terrain_contract', 'test_flipbook', 'test_animation_integration', 'test_s1_scenery', 'test_s1_props', 'test_s1_poses', 'test_s1_paint', 'test_s1_reverse', 'test_s1_drive_data', 'test_s1_frontend',
    'test_race_lobby', 'test_s1_pacing', 'test_s1_front_flow', 'test_first_run_setup', 'test_s1_cameras', 'test_s1_attract', 'test_s1_sound', 'test_s1_race_end', 'test_hud_assets',
    'test_s1_replay', 'test_s1_attack', 'test_s1_challenges', 'test_props_rules', 'test_plants_rules',
    'test_cockpit_gauges', 'test_materials_rules',
    'test_car_checks',
    'test_s2_driving_probe', 'test_s2_opponent_probe', 'test_s2_wheel_samples',
    'test_s2_audio',
    'test_cockpit_hood',
    'test_s2_scene_checks', 'test_s2_verify_edition', 'test_s2_obstacle_preview',
    'test_s2_generation',
    'test_s2_generate',
    'test_s2_gpu_packs',
    'test_s2_product_sources',
    'test_s2_setup',
    'test_cockpit_shape', 'test_s2_fleet',
    'test_cockpit_samples',
    'test_shadow_clearance',
    'test_s2_coverage',
    'test_s2_view_pairs',
    'test_s2_pacing',
    'test_s2_installed_smoke',
    'test_s2_installed_races',
    'test_s2_instruments',
    'test_s2_media',
    'content.test_content',  # the contributed-content tools (tools/content/): glTF, the CC0 samples, packs
]


def main():
    sys.dont_write_bytecode = True
    # Keep background validation from competing with a live race. Numerical
    # libraries read these defaults on import. Respect explicit developer overrides.
    for key in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        os.environ.setdefault(key, '1')
    if sys.platform == 'win32':
        import ctypes
        import subprocess
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.GetPriorityClass.argtypes = [ctypes.c_void_p]
        kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        process = kernel.GetCurrentProcess()
        if kernel.GetPriorityClass(process) == subprocess.NORMAL_PRIORITY_CLASS:
            if not kernel.SetPriorityClass(process, subprocess.BELOW_NORMAL_PRIORITY_CLASS):
                print('Could not lower test priority. Continuing at the existing priority.', file=sys.stderr)
    os.chdir(TOOLS)
    sys.path.insert(0, str(TOOLS))
    suite = unittest.defaultTestLoader.loadTestsFromNames(MODULES)
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
    print(f'{result.testsRun} tests, {len(result.failures)} failures, {len(result.errors)} errors, '
          f'{len(result.skipped)} skipped')
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
