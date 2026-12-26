"""Negative controls for release checks. No installed game or build needed."""
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest import mock

import check_release_baseline as baseline
import test_no_local_paths as paths


class BaselineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_existing_recipes_are_append_only(self):
        def git(*args):
            subprocess.run(['git', *args], cwd=self.root, capture_output=True, check=True)

        git('init', '-q')
        recipes = self.root / 'tools' / 'recipes'
        recipes.mkdir(parents=True)
        old = recipes / 'old.json'
        old.write_bytes(b'{"version":1}\n')
        git('add', '.')
        # Make a tree object for comparison without a commit or user identity.
        tree = subprocess.check_output(['git', 'write-tree'], cwd=self.root, text=True).strip()
        (recipes / 'new.json').write_bytes(b'{"version":2}\n')
        git('add', '.')
        baseline.check_recipes(self.root, tree)
        old.write_bytes(b'{"version":3}\n')
        with self.assertRaisesRegex(ValueError, 'old.json'):
            baseline.check_recipes(self.root, tree)
        old.rename(recipes / 'renamed.json')
        with self.assertRaisesRegex(ValueError, 'old.json'):
            baseline.check_recipes(self.root, tree)

    def test_local_path_in_tracked_text_fails_the_existing_scan(self):
        subprocess.run(['git', 'init', '-q'], cwd=self.root, check=True)
        path = self.root / 'example.md'
        path.write_text('C:' + '/Users/' + 'someone' + '/project')
        subprocess.run(['git', 'add', path.name], cwd=self.root, check=True)
        case = paths.NoLocalPaths('test_tracked_files_are_clean')
        with mock.patch.object(paths, 'REPO', self.root):
            with self.assertRaisesRegex(AssertionError, 'absolute user path'):
                case.test_tracked_files_are_clean()
            path.write_text('work/project')
            case.test_tracked_files_are_clean()

    def test_trace_guard_catches_one_byte_and_truncation(self):
        trace = struct.pack('<4s4I', b'PTRC', 1, 1, 1, 2) + b'v\0' + bytes(481 * 8)

        def compare(outputs):
            def simulate(command, **kwargs):
                command[-1].write_bytes(next(outputs))
            with mock.patch.object(baseline.subprocess, 'run', side_effect=simulate), mock.patch('builtins.print'):
                baseline.check_traces(self.root / 'ref', self.root / 'candidate', self.root)

        compare(iter([trace] * 3))
        with self.assertRaisesRegex(ValueError, 'changed'):
            compare(iter([trace, trace, trace[:-1] + b'\1']))
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            compare(iter([trace[:-1]] * 3))


if __name__ == '__main__':
    unittest.main()
