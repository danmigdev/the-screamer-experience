"""Keep contributor and CI dependencies in sync with both active generation recipes."""
from pathlib import Path
import unittest

import s1_generate


class RequirementsTests(unittest.TestCase):
    def test_requirements_match_both_active_recipes(self):
        path = Path(__file__).with_name('requirements.txt')
        lines = [line.strip() for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
        for recipe in (s1_generate.RECIPE_PATH, s1_generate.CPU_RECIPE_PATH):
            with self.subTest(recipe=recipe.name):
                toolchain = s1_generate.load_recipe(recipe)['toolchain']
                header = '# {implementation} {python} ({system} {machine})'.format(**toolchain)
                pins = [f'{name}=={version}' for name, version in toolchain['packages'].items()]
                self.assertEqual(lines[:1], [header])
                self.assertCountEqual(lines[1:], pins)


if __name__ == '__main__':
    unittest.main()
