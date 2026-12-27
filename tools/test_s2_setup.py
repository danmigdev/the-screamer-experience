"""Checks for isolated S2 setup. No game media or user installation required."""

import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import build_s2_payload as payload

INTEGRATED = (TOOLS / "s2/s2_generation.py").is_file()
if INTEGRATED:
    from s2 import s2_setup as worker
    from s2 import s2_gpu_setup as gpu_setup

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
    def test_gpu_extension_is_pinned_and_preserves_offline_payload(self):
        original = payload.files()
        expected = payload.generation_zip(original)
        extended = payload.gpu_files(original)
        self.assertIn("tools/s2/s2_gpu_setup.py", extended)
        self.assertNotIn("tools/s2/s2_gpu_setup.py", original)
        self.assertTrue(all(extended[name] == blob for name, blob in original.items()))
        self.assertEqual(expected, payload.generation_zip(original))
        self.assertEqual(payload.generation_zip(extended), payload.generation_zip(payload.gpu_files(original)))
        with mock.patch.object(payload, "GPU_RECIPE", "0" * 64), self.assertRaisesRegex(ValueError, "GPU worker"):
            payload.gpu_files(original)
        changed = {**original, "tools/s2/s2_generate.py": b"changed offline runner"}
        with self.assertRaisesRegex(ValueError, "GPU worker"):
            payload.gpu_files(changed)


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
        first = worker.check_archives(archives, {}, None, ".")[2]
        archives.inspect_set.return_value["y"] = ([], b"changed")
        self.assertNotEqual(first, worker.check_archives(archives, {}, None, ".")[2])


@unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
class MediaSelection(unittest.TestCase):
    def setUp(self):
        from test_s2_archives import container, s2dat
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / "copies.zip"
        self.files = {name: container(*(sorted(s2dat.required_members(name)) or ["SAMPLE.RAW"]))
                      for name in s2dat.media.REQUIRED}

    def pack(self, roots):
        with zipfile.ZipFile(self.source, "w") as archive:
            for root, files in roots.items():
                for name, data in files.items():
                    archive.writestr(root + "/" + name.lower(), data)

    def invoke(self, *args, gpu=False, ok=False):
        if gpu:
            script, options = gpu_setup, ["--prepared", "offline", "--overlay", "overlay"]
        else:
            script, options = worker, ["--tier", "cpu", "--cache", "cache"]
        argv = [script.__file__, "--originals", str(self.source), *options, *args]
        out, err = io.StringIO(), io.StringIO()
        # Discovery and archive reuse do not need a private generation toolchain.
        with (contextlib.chdir(self.folder), mock.patch.object(sys, "argv", argv),
              contextlib.redirect_stdout(out), contextlib.redirect_stderr(err),
              mock.patch.object(worker.pin, "verify_lock", return_value="fixture")):
            self.assertEqual(script.main(), 0 if ok else 1, err.getvalue())
        self.assertNotIn(str(self.folder), out.getvalue())
        events = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(events[0]["event"], "media")
        return events

    def test_choice_precedes_generation_and_gpu_import(self):
        self.pack({"Zed": self.files, "-First/Città": self.files})
        for gpu in (False, True):
            event, = self.invoke(gpu=gpu)
            self.assertEqual(event["status"], "choose")
            self.assertEqual([x["root"] for x in event["choices"]], ["-First/Città", "Zed"])
            rejected, = self.invoke("--select=../Zed", gpu=gpu)
            self.assertEqual(rejected["status"], "bad-choice")
        self.assertEqual(list(self.folder.iterdir()), [self.source])

    def test_reuse_matches_only_chosen_archives_and_reports_missing_audio(self):
        from test_s2_archives import container
        self.pack({"Zed": {**self.files, "ANIMS/OTHER.DAT": container("OTHER.BIN")},
                   "-First/Città": self.files})
        stamp = worker.pin.key({name: hashlib.sha256(data).hexdigest() for name, data in self.files.items()})
        events = self.invoke("--select=-first/città", "--reuse", stamp, ok=True)
        self.assertEqual(events[0]["selected"], dict(root="-First/Città", audio="missing"))
        self.assertEqual(json.loads((self.folder / "reuse.json").read_bytes())["archives"], stamp)
        self.assertFalse((self.folder / "candidate").exists())

    def test_wrong_game_unsafe_and_corrupt_data_stop_setup(self):
        for status, files in (("wrong-game", {"other.dat": b"unrelated"}),
                              ("unsafe-path", {**self.files, "../escape": b"unsafe"}),
                              ("invalid-data", {**self.files, "DATA/GAME.DAT": b"short"})):
            self.pack({"copy": files})
            event, = self.invoke()
            self.assertEqual(event["status"], status)
        self.pack({"copy": {**self.files, "ANIMS/OTHER.DAT": b"short"}})
        events = self.invoke()
        self.assertEqual(events[-1]["event"], "invalid-archive")
        self.assertEqual(list(self.folder.iterdir()), [self.source])


@unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
class GpuImport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "staging"
        self.source = Path(tmp.name) / "supplied"
        self.folder.mkdir()
        self.source.mkdir()
        self.spec = json.loads(payload.gpu_files(payload.files())["tools/recipes/s1_tracks_realesrgan_v106.json"])["upscaler"]
        device = dict(name="Fixture accelerator", driver_version="1.0", gpu_index=0)
        self.identity = gpu_setup.guard.identity(self.spec, device)
        files = {"S2GRIDB.scrm": "left", "S2GRIDB_cars2.scrm": "right"}
        self.base = dict(tier="offline-hd", recipe="base", units={"cpu/S2GRIDB": dict(key="both", files=files)})
        prepared = worker.pin.key(self.base)
        self.overlay = dict(format="tse-s2-developer-gpu-overlay", version=1, game="s2", tier="gpu",
                            prepared=prepared, recipe="pinned", backend=copy.deepcopy(self.identity), units={})
        self.receipt = dict(snapshot=prepared, recipe="base", tier="offline-hd", files=[])
        for job in gpu_setup.gpu.pack_jobs(self.base, "pinned", self.identity):
            for name in job.names:
                (self.folder / name).write_bytes(b"offline placeholder")
                (self.source / name).write_bytes(("invented " + name).encode("ascii"))
                self.receipt["files"].append(dict(path="tracks/" + name))
            self.overlay["units"][job.label] = worker.pin.record(self.source, job.names, job.key)
        quiet = mock.patch.object(gpu_setup.offline, "progress")
        quiet.start()
        self.addCleanup(quiet.stop)

    def verify(self):
        return gpu_setup.provenance(self.base, self.overlay, "base", "pinned", self.spec)

    def replace(self):
        gpu_setup.replace_packs(self.folder, self.source, self.base, self.overlay, self.receipt, self.verify())

    def test_rejects_stale_base_recipe_device_and_backend(self):
        expected = self.overlay
        for key, value in (("prepared", "other"), ("recipe", "other"), ("tier", "offline-hd"), ("version", True)):
            self.overlay = dict(expected, **{key: value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.verify()
        self.overlay = copy.deepcopy(expected)
        self.overlay["backend"]["device"]["gpu_index"] = True
        with self.assertRaisesRegex(ValueError, "device"):
            self.verify()
        self.overlay = copy.deepcopy(expected)
        self.overlay["backend"]["model"] = "different"
        with self.assertRaisesRegex(ValueError, "backend"):
            self.verify()

    def test_missing_foreign_or_mixed_units_are_rejected(self):
        units = self.overlay["units"]
        first = next(iter(units))
        missing = units.pop(first)
        with self.assertRaisesRegex(ValueError, "missing"):
            self.replace()
        units[first] = missing
        units["gpu/foreign"] = missing
        with self.assertRaisesRegex(ValueError, "unexpected"):
            self.replace()
        del units["gpu/foreign"]
        self.overlay["backend"]["device"]["name"] = "other accelerator"
        with self.assertRaisesRegex(ValueError, "backend"):
            self.replace()

    def test_missing_unexpected_or_changed_files_fail_before_publication(self):
        name = next(self.source.iterdir())
        data = name.read_bytes()
        name.unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            self.replace()
        name.write_bytes(data)
        extra = self.source / "extra"
        extra.write_bytes(b"foreign")
        with self.assertRaisesRegex(ValueError, "unexpected"):
            self.replace()
        extra.unlink()
        name.write_bytes(b"changed")
        with mock.patch.object(gpu_setup.gpu, "validate"), self.assertRaisesRegex(ValueError, "changed"):
            self.replace()
        self.assertEqual("offline-hd", self.receipt["tier"])

    def test_even_matching_hashes_require_pack_validation(self):
        with mock.patch.object(gpu_setup.gpu, "validate", side_effect=ValueError("mixed material metadata")):
            with self.assertRaisesRegex(ValueError, "mixed"):
                self.replace()
        self.assertEqual("offline-hd", self.receipt["tier"])

    def test_import_preserves_offline_identity_and_uses_independent_copies(self):
        with mock.patch.object(gpu_setup.gpu, "validate") as verify, mock.patch.object(gpu_setup.guard, "run") as run:
            self.replace()
            self.assertEqual(verify.call_count, 2)
            run.assert_not_called()
        self.assertEqual(self.receipt["tier"], "gpu")
        self.assertEqual(self.receipt["packs"], 2)
        self.assertEqual(self.receipt["snapshot"], worker.pin.key(self.overlay))
        self.assertEqual(self.receipt["prepared"], worker.pin.key(self.base))
        for record in self.receipt["files"]:
            name = Path(record["path"]).name
            self.assertFalse((self.folder / name).samefile(self.source / name))
            self.assertEqual(record["sha256"], worker.pin.digest(self.folder / name))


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

    def call(self, *args, ok=False, timeout=30):
        result = subprocess.run([ENGINE, *args], cwd=self.root, timeout=timeout, capture_output=True,
                                env=dict(os.environ, LOCALAPPDATA=str(self.root), APPDATA=str(self.root)))
        self.assertEqual(result.returncode, 0 if ok else 1, (result.stdout, result.stderr))
        self.assertEqual(self.current.read_bytes(), b"existing S1 selection")
        return result.stdout + result.stderr

    def candidate(self, attempt, *, tier="cpu", lighting="day", change=None):
        from test_s2_coverage import scene_bytes

        # Bind the actual payload and every invented byte, including malformed
        # rosters. A broken hash must not be the reason those indexes fail.
        offline = payload.files()
        sources = payload.gpu_files(offline) if tier == "gpu" else offline
        hd = tier != "cpu"
        stem = "S2LOOP" + lighting[0].upper()
        layout = "s2_" + stem[2:].lower()
        names = ["amber", "blue", "gold"]
        roster = ["s2_" + name for name in names]
        sets = [dict(file=f"tracks/{stem}.scrm", cars=roster[:2], hd=hd),
                dict(file=f"tracks/{stem}_cars2.scrm", cars=roster[2:], hd=hd)]
        index = dict(format="openscreamer-content-index", version=1, s2_install=1,
                     games=[dict(id="s2", tracks=[layout], cars=roster, modes=[])],
                     tracks=[dict(id=layout, game="s2", base="S2LOOP", sky=lighting, variant=lighting, sets=sets)],
                     cars=[dict(id=car, game="s2", part=name, title="same") for car, name in zip(roster, names)],
                     routes=[])
        files = {sets[0]["file"]: scene_bytes(names[:2]), sets[1]["file"]: scene_bytes(names[2:]),
                 "tracks/loop_lamps.json": b'{"sample":true}'}
        if change:
            change(index, files)
        files["content-index.json"] = json.dumps(index).encode("ascii")
        receipt = dict(format="tse-s2-staged", schema=1, game="s2", tier=tier, attempt=attempt,
                       worker=hashlib.sha256(payload.generation_zip(sources)).hexdigest(),
                       recipe=payload.key(offline["tools/s2/recipes/developer_v1.json"]),
                       source="a" * 64, archives="b" * 64, snapshot="c" * 64, tracks=1, cars=len(names),
                       files=[dict(path=name, size=len(data), sha256=hashlib.sha256(data).hexdigest())
                              for name, data in files.items()])
        if tier == "gpu":
            receipt.update(base_recipe=receipt["recipe"], prepared="d" * 64, backend="e" * 64, packs=2,
                           recipe=payload.key(sources["tools/s2/recipes/developer_gpu_v1.json"]))
        record = json.dumps(receipt).encode("ascii")
        folder = self.slot / "versions" / hashlib.sha256(record).hexdigest()
        (folder / "tracks").mkdir(parents=True)
        (folder / "receipt.json").write_bytes(record)
        for name, data in files.items():
            (folder / name).write_bytes(data)
        return folder / "content-index.json"

    def select(self, index, tier="cpu"):
        state = dict(format="tse-s2-selection", schema=1, id=index.parent.name, tier=tier)
        (self.slot / "current.json").write_text(json.dumps(state), encoding="ascii")

    def load_index(self, index, *, track="s2_loopd", car="s2_amber", ok=False):
        # Exercise ContentIndex::Load without starting a race.
        output = self.call("--profile-show", "--profile-root", self.root, "--profile-slot", "1",
                           "--profile-game", "s2", "--profile-track", track, "--profile-car", car,
                           "--content-index", index, ok=ok)
        if ok:
            shown = json.loads(output)
            self.assertEqual((shown["game"], shown["track"], shown["car"]), ("s2", track, car))

    @unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
    def test_direct_load_follows_active_selection(self):
        first = self.candidate("first")
        second = self.candidate("second")
        (self.slot / "owner.json").write_text('{"format":"tse-s2-root","schema":1}', encoding="ascii")
        with self.subTest(state="unpublished"):
            self.load_index(first)
        self.select(first)
        self.call("--install-s2-check", "--install-root", self.root, ok=True)
        self.load_index(first, ok=True)
        with self.subTest(state="unselected"):
            self.load_index(second)
        self.select(second)
        self.load_index(second, ok=True)
        with self.subTest(state="superseded"):
            self.load_index(first)
        self.select(second, tier="offline-hd")
        with self.subTest(state="wrong tier"):
            self.call("--install-s2-check", "--install-root", self.root)
            self.load_index(second)
        self.select(second)
        self.call("--install-s2-detach", "--install-root", self.root, ok=True)
        with self.subTest(state="detached"):
            self.assertTrue(second.is_file())
            self.load_index(second)

    @unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
    def test_unowned_selection_is_neither_usable_nor_detachable(self):
        index = self.candidate("unowned")
        self.select(index)
        pointer = self.slot / "current.json"
        original = pointer.read_bytes()
        self.call("--install-s2-detach", "--install-root", self.root)
        self.assertEqual(pointer.read_bytes(), original)
        self.load_index(index)

    @unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
    def test_direct_load_and_maintenance_require_complete_index(self):
        valid = self.candidate("complete")
        (self.slot / "owner.json").write_text('{"format":"tse-s2-root","schema":1}', encoding="ascii")
        self.select(valid)
        self.load_index(valid, ok=True)
        # Keep the requested car valid. Only validation of the whole game can
        # detect an omitted second car or two sets sharing a single scene.
        incomplete = self.candidate("roster", change=lambda ix, _: ix["games"][0]["cars"].pop())
        duplicate = self.candidate("duplicate", change=lambda ix, _: ix["tracks"][0]["sets"][1].update(
            file="tracks/S2LOOPD.scrm"))
        sidecar = self.candidate("sidecar", change=lambda ix, _: ix["tracks"][0]["sets"][1].update(
            file="tracks/loop_lamps.json"))
        extra = self.candidate("extra", change=lambda ix, _: ix["tracks"][0]["sets"].append(
            dict(file="tracks/missing.scrm", cars=["s2_gold"], hd=False)))
        (valid.parent / "tracks/S2LOOPD_cars2.scrm").unlink()
        for label, index in (("missing file", valid), ("game roster", incomplete), ("shared scene", duplicate),
                             ("metadata as scene", sidecar), ("unresolved extra set", extra)):
            self.select(index)
            with self.subTest(case=label, operation="profile"):
                self.load_index(index)
            with self.subTest(case=label, operation="maintenance"):
                self.call("--install-s2-check", "--install-root", self.root)

    @unittest.skipUnless(INTEGRATED, "requires the S2 dependency stack")
    def test_selected_model_and_lighting_match_the_installed_entry(self):
        from test_s2_coverage import scene_bytes

        self.slot.mkdir()
        (self.slot / "owner.json").write_text('{"format":"tse-s2-root","schema":1}', encoding="ascii")

        def night_file(ix, files):
            second = ix["tracks"][0]["sets"][1]
            name = "tracks/S2LOOPN_cars2.scrm"
            files[name] = files.pop(second["file"])
            second["file"] = name

        cases = {
            "owner order": lambda ix, _: ix["tracks"][0]["sets"][0]["cars"].reverse(),
            "wrong body": lambda _, files: files.update({"tracks/S2LOOPD_cars2.scrm": scene_bytes(["amber"])}),
            "missing owner": lambda _, files: files.update({"tracks/S2LOOPD.scrm": scene_bytes(["amber"])}),
            "duplicate part": lambda ix, _: ix["cars"][2].update(part="amber"),
            "duplicate id": lambda ix, _: ix["cars"][2].update(id="s2_blue"),
            "missing sky": lambda ix, _: ix["tracks"][0].pop("sky"),
            "wrong sky": lambda ix, _: ix["tracks"][0].update(sky="night"),
            "wrong lighting": lambda ix, _: ix["tracks"][0].update(sky="night", variant="night"),
            "wrong base": lambda ix, _: ix["tracks"][0].update(base="S2OTHER"),
            "night scene in day layout": night_file,
        }
        for tier in ("cpu", "offline-hd", "gpu"):
            # Full sets can move. A row inside a set is a model owner.
            night = self.candidate("night", lighting="night", tier=tier,
                                   change=lambda ix, _: ix["tracks"][0]["sets"].reverse())
            self.select(night, tier)
            with self.subTest(tier=tier, case="reordered sets"):
                self.call("--install-s2-check", "--install-root", self.root, ok=True)
                for car in ("s2_amber", "s2_blue", "s2_gold"):
                    self.load_index(night, track="s2_loopn", car=car, ok=True)
                self.load_index(night, track="s2_loopd")
                self.load_index(night, track="s2_loopn", car="missing")
            for label, change in cases.items():
                index = self.candidate(label, tier=tier, change=change)
                self.select(index, tier)
                with self.subTest(tier=tier, case=label, operation="profile"):
                    self.load_index(index)
                with self.subTest(tier=tier, case=label, operation="maintenance"):
                    self.call("--install-s2-check", "--install-root", self.root)

    @unittest.skipUnless(os.name == "nt" and os.environ.get("TSE_PYTHON_ARCHIVES"), "offline Python archives")
    def test_native_source_choices_and_recovery(self):
        from test_s2_media import installation
        self.call("--install-python", "--python-archives", Path(os.environ["TSE_PYTHON_ARCHIVES"]).resolve(),
                  ok=True, timeout=180)
        source = self.root / "copies.zip"
        # Discovery signatures alone must never pass the full archive checks.
        with zipfile.ZipFile(source, "w") as archive:
            for root in ("Zed", "-First/Città"):
                for name, data in installation().items():
                    archive.writestr(root + "/" + name, data)
        args = ("--install-root", self.root, "--originals", source)
        options = self.call("--install-s2", *args, timeout=90).decode()
        self.assertIn('--s2-select "-First/Città"', options)
        self.assertIn('--s2-select "Zed"', options)
        with SetupWindow(ENGINE, self.root, *args) as ui:
            ui.command(1)
            ui.wait(lambda: "Choose a listed" in ui.text(), timeout=90)
            self.assertEqual(ui.send(4216, 0x146), 2)  # CB_GETCOUNT
            ui.command(1)
            ui.wait(lambda: "Choose a source" in ui.text())
            ui.send(4216, 0x14E, 0)  # CB_SETCURSEL
            self.assertEqual(ui.text(4216), "-First/Città")
            ui.command(1)
            ui.wait(lambda: "Invalid game data" in ui.text(), timeout=90)
            self.assertIn("matching BIN", ui.text(4217))
            other = self.root / "different title"
            other.mkdir()
            ui.enter(4202, other)
            self.assertIn("Automatic", ui.text(4216))
            self.assertEqual(ui.text(4217), "")
            ui.command(1)
            ui.wait(lambda: "Wrong game" in ui.text(), timeout=90)
            ui.command(2)
            self.assertEqual(ui.process.wait(timeout=10), 1)
        self.assertFalse((self.slot / "current.json").exists())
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
                         "--local-content", source, "--s2-select", "Nested/Città") as ui:
            self.assertEqual(ui.text(4202), str(source))
            self.assertEqual(ui.text(4205), str(self.root))
            self.assertEqual(ui.text(4209), str(source))
            self.assertEqual(ui.send(4207, 0xF0), 1)
            self.assertEqual(ui.text(4216), "Nested/Città")
            ui.enter(4202, self.root / "other")
            self.assertIn("Automatic", ui.text(4216))
            ui.command(2)
            self.assertEqual(ui.process.wait(timeout=10), 1)
        self.assertEqual(self.current.read_bytes(), b"existing S1 selection")
        self.assertFalse(self.slot.exists())

    @unittest.skipUnless(os.name == "nt", "Windows setup")
    def test_gpu_dialog_requires_both_folders(self):
        source = self.root / "source"
        source.mkdir()
        with SetupWindow(ENGINE, self.root, "--install-root", self.root, "--originals", source,
                         "--s2-tier", "gpu", "--s2-gpu-overlay", source) as ui:
            self.assertEqual(ui.send(4213, 0xF0), 1)
            self.assertEqual(ui.text(4214), str(source))
            ui.command(1)
            ui.wait(lambda: "offline HD" in ui.text() and "Retry" in ui.text(1))
            self.assertFalse(self.slot.exists())
            ui.command(2)
            self.assertEqual(ui.process.wait(timeout=10), 1)

    def test_gpu_paths_and_tier_are_explicit(self):
        source = self.root / "source"
        source.mkdir()
        args = ("--install-s2", "--install-root", self.root, "--originals", source)
        self.call(*args, "--s2-tier", "gpu")
        self.call(*args, "--s2-tier", "gpu", "--local-content", source)
        self.call(*args, "--s2-gpu-overlay", source)
        self.call(*args, "--s2-tier", "gpu", "--local-content", source, "--s2-gpu-overlay", source / "missing")
        self.call("--install-s2-check", "--install-root", self.root, "--s2-gpu-overlay", source)
        self.assertFalse(self.slot.exists())

    def test_requires_explicit_root_and_source(self):
        self.call("--install-s2", "--originals", self.root)
        self.call("--install-s2", "--install-root", self.root)
        self.call("--install-s2", "--install-root", self.root, "--originals", self.root)
        self.call("--install-s2-check", "--install-root", self.root, "--s2-tier", "cpu")
        self.call("--install-s2-check", "--install-root", self.root, "--s2-select", ".")
        self.call("--install-s2-ui", "--s2-select", ".")
        self.call("--install-s2", "--install-root", self.root, "--originals", self.root,
                  "--s2-select", "one", "--s2-select", "two")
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
