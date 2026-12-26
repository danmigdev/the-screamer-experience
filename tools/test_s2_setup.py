"""Checks for isolated S2 setup. No game media or user installation required."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import build_s2_payload as payload

INTEGRATED = (TOOLS / "s2/s2_generation.py").is_file()
if INTEGRATED:
    from s2 import s2_setup as worker

ENGINE = os.environ.get("TSE_S2_SETUP_TEST_EXE")


class SetupPayload(unittest.TestCase):
    def test_unapproved_recipe_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe = root / "s2/recipes/developer_v1.json"
            recipe.parent.mkdir(parents=True)
            recipe.write_text('{"schema":1}', encoding="ascii")
            with self.assertRaisesRegex(ValueError, "unapproved"):
                payload.files(root)

    @unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
    def test_deterministic_separate_payload(self):
        files = payload.files()
        self.assertIn("tools/s2/s2_generate.py", files)
        self.assertIn("tools/s2/s2_setup.py", files)
        self.assertNotIn("tools/s1_generate.py", files)
        self.assertTrue(all(name.startswith("tools/") and ".." not in name for name in files))
        self.assertEqual(payload.generation_zip(files), payload.generation_zip(payload.files()))


@unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
class Staging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.source = self.base / "source"
        self.source.mkdir()
        self.output = self.base / "candidate"
        self.data = b"invented geometry"
        (self.source / "grid.scrm").write_bytes(self.data)
        self.files = {"grid.scrm": hashlib.sha256(self.data).hexdigest()}
        self.snap = dict(source="from", recipe="tools", tier="cpu", units={"cpu/grid": dict(files=self.files)})
        quiet = mock.patch.object(worker, "progress")
        quiet.start()
        self.addCleanup(quiet.stop)

    def test_alias_or_escape_never_staged(self):
        for name in ("../escape", "folder/file", "drive:ads", "trailing.", "GRID.SCRM"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                worker.expected_files(dict(units={"x": dict(files={**self.files, name: "test"})}))

    def test_low_disk_preserves_previous_index(self):
        old = self.base / "current.json"
        old.write_bytes(b"previous")
        with mock.patch.object(worker.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(OSError, "disk"):
                worker.stage(self.source, self.output, self.snap)
        self.assertFalse(self.output.exists())
        self.assertEqual(old.read_bytes(), b"previous")

    def test_source_mutation_before_copy_blocks_receipt(self):
        (self.source / "grid.scrm").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            worker.stage(self.source, self.output, self.snap)
        self.assertFalse((self.output / "receipt.json").exists())

    def test_staged_copy_is_independent(self):
        index = {"tracks": ["grid"], "cars": ["one", "two"]}
        with mock.patch.object(worker, "make_index", return_value=index):
            receipt = worker.stage(self.source, self.output, self.snap)
        (self.source / "grid.scrm").write_bytes(b"different")
        self.assertEqual((self.output / "tracks/grid.scrm").read_bytes(), self.data)
        self.assertEqual(json.loads((self.output / "content-index.json").read_bytes()), index)
        self.assertEqual([x["path"] for x in receipt["files"]], ["tracks/grid.scrm", "content-index.json"])
        self.assertFalse((self.base / "current.json").exists())

    def test_source_identity_covers_each_archive(self):
        archives = mock.Mock()
        archives.media.identify.return_value.selected.root = "."
        archives.inspect_set.return_value = {"x": ([], b"one"), "y": ([], b"two")}
        first = worker.check_archives(archives, {}, None)[2]
        archives.inspect_set.return_value["y"] = ([], b"changed")
        self.assertNotEqual(first, worker.check_archives(archives, {}, None)[2])


class SetupWindow:
    """Control only a hidden dialog belonging to the process under test."""

    def __init__(self, exe, folder, *args):
        import ctypes as c
        from ctypes import wintypes as w
        import time

        self.c = c
        self.user = u = c.WinDLL("user32", use_last_error=True)
        self.callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u.EnumWindows.argtypes = self.callback, w.LPARAM
        u.GetWindowThreadProcessId.argtypes = w.HWND, c.POINTER(w.DWORD)
        u.GetDlgItem.argtypes = w.HWND, c.c_int
        u.GetDlgItem.restype = w.HWND
        u.IsWindowVisible.argtypes = w.HWND,
        u.PostMessageW.argtypes = w.HWND, w.UINT, w.WPARAM, w.LPARAM
        u.SendMessageTimeoutW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM,
                                          w.UINT, w.UINT, c.POINTER(c.c_size_t))
        self.time = time
        startup = subprocess.STARTUPINFO()
        startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        self.process = subprocess.Popen([exe, "--install-s2-ui", *args], cwd=folder, startupinfo=startup,
                                        creationflags=subprocess.CREATE_NO_WINDOW,
                                        env=dict(os.environ, LOCALAPPDATA=str(folder), APPDATA=str(folder)))

    def __enter__(self):
        pid = self.c.c_ulong()
        self.dialog = None

        @self.callback
        def visit(hwnd, _):
            self.user.GetWindowThreadProcessId(hwnd, self.c.byref(pid))
            if pid.value == self.process.pid and self.user.GetDlgItem(hwnd, 4211):
                self.dialog = hwnd
                return False
            return True

        try:
            self.wait(lambda: (self.user.EnumWindows(visit, 0), self.dialog)[1])
            if self.user.IsWindowVisible(self.dialog):
                raise AssertionError("Setup ignored hidden start")
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=10)

    def __exit__(self, *_):
        self.close()

    def wait(self, test, timeout=15):
        limit = self.time.monotonic() + timeout
        while self.time.monotonic() < limit and self.process.poll() is None:
            if test():
                return
            self.time.sleep(.03)
        raise AssertionError(f"Dialog timeout or early exit ({self.process.poll()})")

    def send(self, control, msg, wparam=0, lparam=0):
        result = self.c.c_size_t()
        hwnd = self.user.GetDlgItem(self.dialog, control)
        if not hwnd or not self.user.SendMessageTimeoutW(hwnd, msg, wparam, lparam, 2, 3000, self.c.byref(result)):
            raise AssertionError(f"Control {control} did not respond")
        return result.value

    def text(self, control=4211):
        buf = self.c.create_unicode_buffer(2048)
        self.send(control, 0xD, len(buf), self.c.addressof(buf))  # WM_GETTEXT
        return buf.value

    def enter(self, control, value):
        buf = self.c.create_unicode_buffer(str(value))
        self.send(control, 0xC, 0, self.c.addressof(buf))  # WM_SETTEXT

    def command(self, control):
        if not self.user.PostMessageW(self.dialog, 0x111, control, 0):  # WM_COMMAND
            raise AssertionError("Dialog closed unexpectedly")


@unittest.skipUnless(ENGINE, "requires a local s2setup build")
class NativeSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slot = self.root / "s2-local"
        self.current = self.root / "current.json"
        self.current.write_bytes(b"existing S1 selection")

    def call(self, *args, ok=False):
        result = subprocess.run([ENGINE, *args], cwd=self.root, timeout=30, capture_output=True,
                                env=dict(os.environ, LOCALAPPDATA=str(self.root), APPDATA=str(self.root)))
        self.assertEqual(result.returncode, 0 if ok else 1, (result.stdout, result.stderr))
        self.assertEqual(self.current.read_bytes(), b"existing S1 selection")

    @unittest.skipUnless(os.name == "nt", "Windows setup")
    def test_dialog_requires_user_action_and_allows_retry(self):
        with SetupWindow(ENGINE, self.root, "--s2-tier", "offline-hd") as ui:
            self.assertEqual(ui.send(4208, 0xF0), 1)  # BM_GETCHECK
            self.assertFalse(self.slot.exists())
            ui.command(1)
            ui.wait(lambda: "original game files" in ui.text())
            ui.enter(4202, self.root / "missing.zip")
            ui.command(1)
            ui.wait(lambda: "writable installation folder" in ui.text())
            ui.enter(4205, self.root)
            ui.command(1)
            ui.wait(lambda: "Retry" in ui.text(1))
            self.assertIn("existing S2 inputs", ui.text())
            self.assertFalse(self.slot.exists())
            source = self.root / "source folder"
            source.mkdir()
            ui.enter(4202, source)
            ui.command(1)
            ui.wait(lambda: "--install-python" in ui.text() and "Retry" in ui.text(1))
            self.assertTrue((self.slot / "owner.json").is_file())
            ui.command(2)
            self.assertEqual(ui.process.wait(timeout=10), 1)
        self.assertEqual(self.current.read_bytes(), b"existing S1 selection")
        self.assertFalse((self.slot / "current.json").exists())

    @unittest.skipUnless(os.name == "nt", "Windows setup")
    def test_prefilled_dialog_has_no_side_effects_on_close(self):
        source = self.root / "source folder"
        source.mkdir()
        with SetupWindow(ENGINE, self.root, "--install-root", self.root, "--originals", source,
                         "--local-content", source) as ui:
            self.assertEqual(ui.text(4202), str(source))
            self.assertEqual(ui.text(4205), str(self.root))
            self.assertEqual(ui.text(4209), str(source))
            self.assertEqual(ui.send(4207, 0xF0), 1)
            ui.command(2)
            self.assertEqual(ui.process.wait(timeout=10), 1)
        self.assertEqual(self.current.read_bytes(), b"existing S1 selection")
        self.assertFalse(self.slot.exists())

    def test_requires_explicit_root_and_source(self):
        self.call("--install-s2", "--originals", self.root)
        self.call("--install-s2", "--install-root", self.root)
        self.call("--install-s2", "--install-root", self.root, "--originals", self.root)
        self.call("--install-s2-check", "--install-root", self.root, "--s2-tier", "cpu")
        self.assertFalse(self.slot.exists())

    def test_does_not_adopt_unowned_directory(self):
        self.slot.mkdir()
        protected = self.slot / "current.json"
        protected.write_bytes(b"do not replace")
        self.call("--install-s2-detach", "--install-root", self.root)
        self.assertEqual(protected.read_bytes(), b"do not replace")

    def test_invalid_selection_and_reversible_detach(self):
        self.slot.mkdir()
        (self.slot / "owner.json").write_text('{"format":"tse-s2-root","schema":1}', encoding="ascii")
        pointer = self.slot / "current.json"
        pointer.write_text('{"format":"tse-s2-selection","schema":1,"id":"../other"}', encoding="ascii")
        self.call("--install-s2-check", "--install-root", self.root)
        folder = self.slot / "versions" / "test"
        folder.mkdir(parents=True)
        record = folder / "receipt.json"
        record.write_bytes(b"unverified")
        pointer.write_text('{"format":"tse-s2-selection","schema":1,"id":"test"}', encoding="ascii")
        self.call("--install-s2-check", "--install-root", self.root)
        self.call("--install-s2-detach", "--install-root", self.root, ok=True)
        self.assertNotIn("id", json.loads(pointer.read_bytes()))
        self.assertEqual(record.read_bytes(), b"unverified")
        self.call("--install-s2-check", "--install-root", self.root)


if __name__ == "__main__":
    unittest.main()
