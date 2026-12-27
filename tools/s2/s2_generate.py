"""Restartable offline S2 developer build from a validated s2dat.py unpack.

    python -B -I tools/s2/s2_generate.py --data DATDIR --inventory INVENTORY.csv
        --edition ID --output NEW_ROOT [--tier offline-hd] [--jobs N]

Run again with the same root after interruption. Only consume ROOT/tracks after
a successful exit with ROOT/snapshot.json. ROOT is private to this command.
This is not an installation receipt. See the #349 runner plan for the protocol.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager, redirect_stdout
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import s2_generation as pin  # noqa: E402

OWNER = b"tse-s2-developer-output-v1\n"
CPU_EXTRAS = ("_lights.bin", "_lamps.json", "_surf.json")
HD_FILES = ("_hd.bin", "_hd.png", "_hd_materials.json", "_hd_panes.png")


def emit(event, **fields):
    print(pin.canonical(dict(event=event, **fields)), flush=True)


@contextmanager
def exclusive(marker):
    """The OS releases this lock even when the process is killed."""
    with marker.open("r+b") as stream:
        if stream.read(len(OWNER) + 1) != OWNER:
            raise ValueError("unrecognized developer output root")
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError("another generation owns this output") from error
        yield


def private_root(root, data, inventory, tools, dat):
    root, data, inventory, tools = map(dat.checked_path, (root, data, inventory, tools))
    for protected in (data, inventory, tools, HERE):
        if root.is_relative_to(protected) or protected.is_relative_to(root):
            raise ValueError("output must be separate from tools and inputs")
    if not root.exists():
        root.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
            fresh = Path(tmp) / "new"
            fresh.mkdir()
            (fresh / ".owner").write_bytes(OWNER)
            for name in ("cache", "scratch", "logs"):
                (fresh / name).mkdir()
            dat.publish_directory(fresh, root)
    marker = dat.checked_path(root / ".owner")
    if not marker.is_file() or marker.stat().st_nlink != 1:
        raise ValueError("expected a new directory or an existing runner-owned root")
    for name in ("cache", "scratch", "logs"):
        if not dat.checked_path(root / name).is_dir():
            raise ValueError(f"missing runner directory {name}")
    for name in ("tracks", "snapshot.json"):
        dat.checked_path(root / name)
    return root


def managed(path, allowed):
    """Never replace a directory containing unknown files, links or subdirectories."""
    if path.is_symlink() or path.is_junction():
        raise ValueError(f"linked output {path.name}")
    if path.exists():
        for child in path.iterdir():
            if child.name not in allowed or child.is_symlink() or child.is_junction() or not child.is_file():
                raise ValueError(f"unmanaged output {child.name}")


def publish(source, destination, temporary, allowed):
    managed(destination, allowed)
    retired = temporary / "old"
    if destination.exists():
        destination.rename(retired)
    try:
        source.rename(destination)
    except BaseException:
        if retired.exists() and not destination.exists():
            retired.rename(destination)
        raise


@dataclass(frozen=True)
class Job:
    track: str
    night: bool
    layout: str
    key: str
    stem: str = ""

    @property
    def label(self):
        return "offline-hd/" + self.stem if self.stem else "cpu/" + self.layout

    @property
    def names(self):
        if self.stem:
            return [self.stem.upper() + suffix for suffix in HD_FILES]
        return [self.layout + suffix for suffix in (".scrm", "_cars2.scrm", *CPU_EXTRAS)]

    def slot(self, root):
        return root / "cache" / self.label.replace("/", "-")


def cached(root, job):
    slot = job.slot(root)
    managed(slot, [*job.names, "record.json"])
    try:
        expected = pin.load(slot / "record.json")
        if isinstance(expected, dict) and expected.get("key") == job.key:
            actual = pin.record(slot, job.names, job.key)
            if actual == expected:
                return actual
    except (OSError, ValueError):
        pass
    return None


def checkpoint(root, job, build):
    """Only verified outputs enter the cache. Interrupted staging is never resumed."""
    existing = cached(root, job)
    if existing is not None:
        return existing, "reused"
    with tempfile.TemporaryDirectory(dir=root / "scratch") as tmp:
        folder = Path(tmp)
        stage = folder / "stage"
        stage.mkdir()
        build(job, stage)
        record = pin.record(stage, job.names, job.key)
        complete = folder / "complete"
        complete.mkdir()
        for name in job.names:
            (stage / name).rename(complete / name)
        (complete / "record.json").write_text(pin.canonical(record) + "\n", encoding="utf-8", newline="\n")
        publish(complete, job.slot(root), folder, [*job.names, "record.json"])
        return record, "built"


def assemble(root, jobs, records, audit):
    """Publish a complete tier without exposing partial packs or old HD on CPU fallback."""
    allowed = set()
    for job in jobs:
        allowed.update(job.names)
        if not job.stem:
            for stem in (job.layout, job.layout + "_cars2"):
                allowed.update(stem.upper() + suffix for suffix in HD_FILES)
    snapshot = root / "snapshot.json"
    if snapshot.is_symlink() or snapshot.is_junction() or (snapshot.exists() and not snapshot.is_file()):
        raise ValueError("invalid output snapshot")
    with tempfile.TemporaryDirectory(dir=root / "scratch") as tmp:
        folder = Path(tmp)
        tracks = folder / "tracks"
        tracks.mkdir()
        for job in jobs:
            for name in job.names:
                source = job.slot(root) / name
                target = tracks / name
                try:
                    os.link(source, target)
                except OSError:
                    shutil.copyfile(source, target)
        result, failures = audit(tracks)
        if failures or result["units"] != records:
            raise ValueError(f"final audit disagrees with checkpoints: {failures}")
        ready = folder / "snapshot.json"
        ready.write_text(pin.canonical(result) + "\n", encoding="utf-8", newline="\n")
        managed(root / "tracks", allowed)
        # A forced stop between renames leaves no completion signal. All cached
        # units are still available to the next run.
        previous = folder / "previous.json"
        if snapshot.exists():
            snapshot.rename(previous)
        try:
            publish(tracks, root / "tracks", folder, allowed)
            try:
                ready.rename(snapshot)
            except BaseException:
                (root / "tracks").rename(tracks)
                if (folder / "old").exists():
                    (folder / "old").rename(root / "tracks")
                raise
        except BaseException:
            if previous.exists() and not snapshot.exists():
                previous.rename(snapshot)
            raise
        return pin.key(result)


def command(tools, data, job, stage, remaining, scene=None):
    python = [sys.executable, "-B", "-I", "-u"]
    if not job.stem:
        spec = ",".join(f"{team}.{model}" for team, model in remaining)
        return python + [str(tools / "s2/s2_export.py"), str(data), job.track, str(stage / job.names[0]),
                         "--cars2", spec] + (["--night"] if job.night else [])
    mlb = data / "GFX" / f"{job.track}H{int(job.night)}1" / (job.track + ".MLB")
    return python + [str(tools / "s2/run_tool.py"), "hd_textures.py", str(scene),
                     "--cpu-upscale", "--jobs", "2", "--mlb", str(mlb), "--out", str(stage)]


def execute(args, log, stop):
    flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 0
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    with log.open("xb") as stream:
        stream.write(b"S2 developer generation\n")
        stream.flush()
        process = subprocess.Popen(args, stdout=stream, stderr=subprocess.STDOUT, creationflags=flags, env=env)
        while process.poll() is None:
            if stop.wait(0.25):
                process.terminate()
                process.wait()
                raise RuntimeError("generation cancelled")
        if process.returncode:
            raise RuntimeError(f"worker exit {process.returncode}, see logs/{log.name}")


class Runner:
    def __init__(self, args, tools, recipe_id):
        import s2dat
        import s2_cars
        import s2_checks
        import s2_track

        self.archives, self.checks = s2dat, s2_checks
        self.tools, self.recipe = tools, recipe_id
        self.inventory = s2dat.dat.checked_path(args.inventory)
        self.data = s2dat.dat.checked_path(args.data)
        self.edition, self.tier, self.jobs = args.edition, args.tier, args.jobs
        work = tools.parent / "work"
        if (work / "agent_physdata").exists() or (work / "agent_rally/dat").exists():
            raise ValueError("use isolated tools without ambient physics inputs")
        self.rows = pin.source_inventory(self.inventory, self.data, s2dat)
        self.root = private_root(args.output, self.data, self.inventory, tools, s2dat.dat)
        first = list(s2_cars.DEFAULT_CARS)
        second = [(t, m) for t in s2_cars.TEAMS for m in (*s2_cars.MODELS, len(s2_cars.MODELS) + 1)
                  if (t, m) not in first]
        self.rosters = [first, second]
        self.cpu = []
        for track in s2_track.TRACKS:
            for night in (False, True):
                if night and s2_track.optional_night_absent(self.data, track):
                    continue
                layout = "S2" + track + ("N" if night else "D")
                key = pin.cpu_key(self.recipe, self.edition, self.rows, track, night, self.rosters)
                self.cpu.append(Job(track, night, layout, key))
        self.total = len(self.cpu) * (3 if self.tier == "offline-hd" else 1)
        self.records = {}
        self.stop = threading.Event()

    def unchanged(self):
        if pin.source_inventory(self.inventory, self.data, self.archives) != self.rows:
            raise ValueError("source changed during generation")
        recipe = pin.load(pin.RECIPE)
        if pin.key(recipe) != self.recipe or pin.digest(Path(pin.__file__)) != recipe["driver"]:
            raise ValueError("recipe or audit driver changed during generation")
        for path, digest in recipe["tools"].items():
            if pin.digest(self.tools / path) != digest:
                raise ValueError(f"{path} changed during generation")

    def build(self, job, stage):
        from PIL import Image

        if self.stop.is_set():
            raise RuntimeError("generation cancelled")
        scene = self.root / "cache" / ("cpu-" + job.layout) / (job.stem + ".scrm") if job.stem else None
        args = command(self.tools, self.data, job, stage, self.rosters[1], scene)
        log = self.root / "logs" / f"{job.label.replace('/', '-')}-{stage.parent.name}.log"
        execute(args, log, self.stop)
        self.unchanged()
        if job.stem:
            cpu = self.records["cpu/" + job.layout]
            if pin.digest(scene) != cpu["files"][scene.name]:
                raise ValueError(f"{scene.name} changed during HD generation")
            self.checks.check_hd(scene, stage / job.stem, True)
            metadata = pin.load(stage / job.names[2])
            if (metadata["base"] != "cpu-bicubic" or metadata["upscaler"] is not None
                    or metadata["detail"] != self.checks.hd_textures.DEFAULT_DETAIL or metadata["pane_mask"] != job.names[3]):
                raise ValueError("offline HD metadata mismatch")
            with Image.open(stage / job.names[3], formats=["PNG"]) as panes:
                if list(panes.size) != metadata["atlas_size"] or panes.mode != "L":
                    raise ValueError("invalid pane mask")
                panes.verify()
        else:
            source = self.checks.check_sources(self.data, job.track, job.night)
            for name, choices in zip(job.names[:2], self.rosters):
                header = self.checks.content_index.read_header(stage / name, outline=False)
                if header["model_by_owner"] != {i: f"s2_{t}{m}" for i, (t, m) in enumerate(choices)}:
                    raise ValueError(f"{name}: wrong model order")
                self.checks.check_export(stage / name, source)

    def verify(self, tracks):
        snapshot, failures = pin.audit(self.data, tracks, self.edition, self.rows, self.recipe, self.tier)
        self.unchanged()
        if pin.verify_lock(self.tools, pin.load(pin.RECIPE)) != self.recipe:
            raise ValueError("recipe changed during generation")
        return snapshot, failures

    def batch(self, pool, jobs):
        tasks = {pool.submit(checkpoint, self.root, job, self.build): job for job in jobs}
        for task in as_completed(tasks):
            job = tasks[task]
            try:
                record, event = task.result()
            except Exception as error:
                raise RuntimeError(f"{job.label}: {error}") from error
            self.records[job.label] = record
            emit(event, unit=job.label, completed=len(self.records), total=self.total)

    def run(self):
        with exclusive(self.root / ".owner"):
            emit("start", completed=0, total=self.total, tier=self.tier)
            jobs = list(self.cpu)
            with ThreadPoolExecutor(max_workers=self.jobs) as pool:
                try:
                    self.batch(pool, jobs)
                    if self.tier == "offline-hd":
                        packs = []
                        for cpu in self.cpu:
                            for name in cpu.names[:2]:
                                digest = self.records[cpu.label]["files"][name]
                                key = pin.hd_key(self.recipe, cpu.key, digest)
                                packs.append(Job(cpu.track, cpu.night, cpu.layout, key, Path(name).stem))
                        self.batch(pool, packs)
                        jobs.extend(packs)
                finally:
                    self.stop.set()
            emit("verifying", completed=len(self.records), total=self.total)
            identity = assemble(self.root, jobs, self.records, self.verify)
            emit("complete", completed=self.total, total=self.total, snapshot=identity)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tools", type=Path, default=HERE.parent)
    for name in ("data", "inventory", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--edition", required=True)
    parser.add_argument("--tier", choices=("cpu", "offline-hd"), default="cpu")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args(argv)
    try:
        if args.jobs <= 0 or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", args.edition):
            raise ValueError("expected a positive worker count and a stable edition identifier")
        tools = args.tools.resolve()
        recipe_id = pin.verify_lock(tools, pin.load(pin.RECIPE))
        sys.path[:0] = [str(tools), str(tools / "s2")]
        # Keep initialization diagnostics off the JSON progress stream.
        with redirect_stdout(sys.stderr):
            runner = Runner(args, tools, recipe_id)
        runner.run()
        return 0
    except (Exception, KeyboardInterrupt) as error:
        emit("error", message=str(error) or type(error).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
