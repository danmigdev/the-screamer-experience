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
    'test_no_local_paths', 'test_package_release', 'test_ymfm', 'test_s1_fm', 'test_content_index', 'test_requirements',
    'test_installation', 'test_run_s1_demo', 'test_s1_upscaler', 'test_safe_scrdat', 'test_s1_generate',
    'test_repair_shadow', 'test_repair_tiger', 'test_repair_hammer', 'test_repair_rising_sun',
    'test_car_contacts', 'test_s1_bodies', 'test_repair_panther', 'test_repair_yankee', 'test_repair_bullet', 'test_shadow_bonnet', 'test_shadow_glazing', 'test_s1_sky',
    'test_wheel_backs', 'test_fitted_cabin', 'test_fitted_mirrors', 'test_measured_details',
    'test_shadow_interior', 'test_shadow_mirrors', 'test_mirror_optics', 'test_check_s1_races', 'test_surfaces',
    'test_terrain_contract', 'test_flipbook', 'test_animation_integration', 'test_s1_scenery', 'test_s1_props', 'test_s1_poses', 'test_s1_paint', 'test_s1_reverse', 'test_s1_drive_data', 'test_s1_frontend',
    'test_s1_front_flow', 'test_first_run_setup', 'test_s1_cameras', 'test_s1_attract', 'test_s1_sound', 'test_s1_race_end', 'test_hud_assets',
    'test_s1_replay', 'test_s1_attack', 'test_s1_challenges', 'test_props_rules', 'test_plants_rules',
    'test_cockpit_gauges', 'test_materials_rules',
    'test_car_checks',
    'test_cockpit_hood',
    'test_cockpit_shape',
    'test_cockpit_samples',
    'test_shadow_clearance',
    'content.test_content',  # the contributed-content tools (tools/content/): glTF, the CC0 samples, packs
]


def main():
    sys.dont_write_bytecode = True
    os.chdir(TOOLS)
    sys.path.insert(0, str(TOOLS))
    suite = unittest.defaultTestLoader.loadTestsFromNames(MODULES)
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
    print(f'{result.testsRun} tests, {len(result.failures)} failures, {len(result.errors)} errors, '
          f'{len(result.skipped)} skipped')
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
