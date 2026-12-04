"""Fails when a tracked text file contains a personal absolute path, a short 8.3 user folder name, a personal e-mail
address or something that looks like a secret (token or private key). The repository is public-facing: code and
documents use repository-relative paths only (CONTRIBUTING.md, section 3)."""
import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SELF = Path(__file__).resolve().relative_to(REPO).as_posix()

CHECKS = {
    'absolute user path': re.compile(r'(?i)(?:\b[A-Z]:|(?<![\w.])/[a-z])(?:\\\\|\\|/)Users(?:\\\\|\\|/)(?![<%$])[A-Za-z0-9_.~-]+'),
    'short 8.3 folder name': re.compile(r'\b[A-Z0-9]{2,6}~[1-9]\b'),
    'personal e-mail address': re.compile(r'(?i)\b[A-Z0-9._%+-]+@(?!example\.|users\.noreply\.github\.com|anthropic\.com)'
                                          r'[A-Z0-9-]+(?:\.[A-Z0-9-]+)*\.(?:com|net|org|it|io|dev|me|eu)\b'),
    'access token': re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|'
                               r'xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{30,})'),
    'private key': re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----'),
}


def tracked_files():
    out = subprocess.run(['git', '-C', str(REPO), 'ls-files', '-z'], capture_output=True, check=True).stdout
    return [name for name in out.decode('utf-8').split('\0') if name]


class NoLocalPaths(unittest.TestCase):
    def test_tracked_files_are_clean(self):
        problems = []
        for rel in tracked_files():
            if rel == SELF:
                continue
            path = REPO / rel
            try:
                text = path.read_bytes().decode('utf-8')
            except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
                continue  # binary (the README's screenshots) or removed in the working tree
            for what, rx in CHECKS.items():
                for m in rx.finditer(text):
                    line = text.count('\n', 0, m.start()) + 1
                    problems.append(f'{rel}:{line}: {what}: {m.group(0)[:60]}')
        self.assertEqual(problems, [], 'personal or secret data in tracked files:\n' + '\n'.join(problems[:50]))

    def test_checks_catch_examples(self):
        # Invented examples: each must be caught, and the neutral forms must pass.
        bad = {'absolute user path': ['C:\\Users\\someone\\Desktop\\x', 'C:/Users/someone/x', '/c/Users/someone/x'],
               'short 8.3 folder name': ['C:\\Users\\SOMEON~1\\AppData'],
               'personal e-mail address': ['someone.name@gmail.com'],
               'access token': ['ghp_' + 'a' * 36],
               'private key': ['-----BEGIN RSA PRIVATE KEY-----']}
        for what, samples in bad.items():
            for sample in samples:
                self.assertRegex(sample, CHECKS[what], what)
        for good in ['%USERPROFILE%\\Desktop', '<repository>/work', 'noreply@anthropic.com', 'docs/plans/x.md']:
            for what, rx in CHECKS.items():
                self.assertIsNone(rx.search(good), (what, good))


if __name__ == '__main__':
    unittest.main()
