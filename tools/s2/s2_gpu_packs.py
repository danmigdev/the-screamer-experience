"""Opt-in guarded S2 GPU packs from an existing #349 offline developer build.

    python -B -I tools/s2/s2_gpu_packs.py --prepared ROOT --inventory CSV --data DATDIR
        --output NEW_GPU_ROOT --upscaler-dir RESOURCES [--gpu-luid LUID] [--fallback prepared]

The result is a separate developer overlay. The offline tree remains read-only.
Ctrl+C cancels the active job. Repeat to resume fully checked packs.
"""

import argparse
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import s2_generate as offline  # noqa: E402

pin = offline.pin
RECIPE = HERE / "recipes/developer_gpu_v1.json"


class Unavailable(RuntimeError):
    """Only hardware/service failures permit an explicitly requested fallback."""


class Pack(offline.Job):
    @property
    def label(self):
        return "gpu/" + self.stem


def verify_tools(tools):
    base = pin.verify_lock(tools, pin.load(pin.RECIPE))
    lock = pin.load(RECIPE)
    if (lock["format"] != "tse-s2-gpu-recipe" or lock["version"] != 1 or lock["base"] != base
            or lock["runner"] != pin.digest(Path(offline.__file__)) or lock["driver"] != pin.digest(Path(__file__))):
        raise ValueError("unexpected GPU recipe or runner")
    path = tools / "recipes/s1_tracks_realesrgan_v106.json"
    if pin.digest(path) != lock["s1_recipe"]:
        raise ValueError("S1 GPU recipe differs from pin")
    s1 = pin.load(path)
    for name in ("s1_upscaler.py", "s1_gpu.py"):
        if pin.digest(tools / name) != s1["tools"][name]:
            raise ValueError(f"{name} differs from S1 pin")
    return base, pin.key(lock), s1["upscaler"]


def pack_jobs(snapshot, recipe, identity):
    for label, unit in sorted(snapshot["units"].items()):
        if not label.startswith("cpu/"):
            continue
        layout = label[4:]
        for stem in (layout, layout + "_cars2"):
            digest = unit["files"][stem + ".scrm"]
            cache_key = pin.key(dict(tier="gpu", recipe=recipe, cpu=unit["key"], scene=digest, backend=identity))
            yield Pack(layout[2:-1], layout.endswith("N"), layout, cache_key, stem)


def validate(checks, job, scene, folder, identity):
    from PIL import Image
    checks.check_hd(scene, folder / job.stem, True)
    meta = pin.load(folder / job.names[2])
    if (meta["base"] != "realesrgan" or meta["upscaler"] != identity
            or meta["detail"] != checks.hd_textures.DEFAULT_DETAIL or meta["pane_mask"] != job.names[3]):
        raise ValueError("GPU output identity mismatch")
    with Image.open(folder / job.names[3], formats=["PNG"]) as panes:
        if panes.mode != "L" or list(panes.size) != meta["atlas_size"]:
            raise ValueError("invalid pane mask")
        panes.verify()


def enhance(guard, checks, resources, spec, session, identity, scene, mlb, job, stage):
    calls = 0

    def infer(root, model, source, destination):
        nonlocal calls
        if Path(root).resolve() != resources or model != spec["model"]:
            raise ValueError("converter changed pinned GPU backend")
        try:
            actual = guard.run(resources, spec, source, destination, session, stage / f"inference-{calls}.json")
        except RuntimeError as error:
            guard.verify_resources(resources, spec)
            raise Unavailable(str(error)) from error
        if actual != identity:
            raise ValueError("GPU identity changed during inference")
        calls += 1

    # A single foreground worker keeps Ctrl+C within the guarded process owner.
    args = [str(scene), "--jobs", "1", "--mlb", str(mlb), "--out", str(stage),
            "--upscayl", str(resources), "--model", spec["model"]]
    with redirect_stdout(sys.stderr):
        result = checks.hd_textures.main(argv=args, upscale_runner=infer, upscaler_identity=identity)
    if result not in (0, None) or not calls:
        raise ValueError("no verified GPU inference")
    validate(checks, job, scene, stage, identity)


def audit_source(args, base, archives):
    snapshot = pin.load(archives.dat.checked_path(args.prepared / "snapshot.json"))
    archives.dat.checked_path(args.prepared / "tracks")
    if snapshot["tier"] not in ("cpu", "offline-hd"):
        raise ValueError("expected an offline developer snapshot")
    rows = pin.source_inventory(args.inventory, args.data, archives)
    actual, errors = pin.audit(args.data, args.prepared / "tracks", snapshot["edition"], rows, base, snapshot["tier"])
    if errors or not actual["units"] or actual != snapshot:
        raise ValueError("prepared snapshot or source no longer matches the complete offline build")
    return snapshot


def run(args):
    tools = args.tools.resolve()
    base, recipe, spec = verify_tools(tools)
    sys.path[:0] = [str(tools), str(tools / "s2")]
    import s1_upscaler as guard
    import s2dat
    import s2_checks as checks
    import s2_track

    for name in ("prepared", "data", "inventory", "output", "upscaler_dir"):
        setattr(args, name, s2dat.dat.checked_path(getattr(args, name)))
    for other in (args.prepared, args.upscaler_dir):
        if args.output.is_relative_to(other) or other.is_relative_to(args.output):
            raise ValueError("GPU output must be separate from input and backend resources")
    if args.output.exists() and not (args.output / ".gpu").is_file():
        raise ValueError("use a new GPU directory, separate from offline builds")
    guard.verify_resources(args.upscaler_dir, spec)
    source = audit_source(args, base, s2dat)
    rows = pin.source_inventory(args.inventory, args.data, s2dat)
    if pin.key(rows) != source["source"]:
        raise ValueError("unpack changed during preflight")
    root = offline.private_root(args.output, args.data, args.inventory, tools, s2dat.dat)
    tracks = args.prepared / "tracks"
    with offline.exclusive(root / ".owner"), tempfile.TemporaryDirectory(dir=root / "scratch") as tmp:
        flag = s2dat.dat.checked_path(root / ".gpu")
        if not flag.exists():
            with flag.open("xb") as stream:
                stream.write(b"S2 developer GPU overlay\n")
        resources = guard.stage_resources(args.upscaler_dir, Path(tmp) / "resources", spec)
        with ExitStack() as stack:
            try:
                session = stack.enter_context(guard.GpuSession(resources, args.gpu_luid))
            except RuntimeError as error:
                raise Unavailable(str(error)) from error
            identity = guard.identity(spec, session.device)
            jobs = list(pack_jobs(source, recipe, identity))
            records = {}

            def build(job, stage):
                scene = tracks / (job.stem + ".scrm")
                mlb = Path(s2_track.gfx_dir(args.data, job.track, job.night)) / (job.track + ".MLB")
                enhance(guard, checks, resources, spec, session, identity, scene, mlb, job, stage)
                member = mlb.relative_to(args.data).as_posix().upper()
                if pin.digest(mlb) != rows[member][1]:
                    raise ValueError("source material changed during GPU inference")
                if pin.digest(scene) != source["units"]["cpu/" + job.layout]["files"][scene.name]:
                    raise ValueError("prepared scene changed during GPU inference")

            for i, job in enumerate(jobs, 1):
                records[job.label], event = offline.checkpoint(root, job, build)
                offline.emit(event, unit=job.label, completed=i, total=len(jobs))

        def audit(folder):
            guard.verify_resources(args.upscaler_dir, spec)
            if verify_tools(tools) != (base, recipe, spec) or audit_source(args, base, s2dat) != source:
                raise ValueError("GPU build inputs changed")
            units = {}
            for job in jobs:
                validate(checks, job, tracks / (job.stem + ".scrm"), folder, identity)
                units[job.label] = pin.record(folder, job.names, job.key)
            return dict(format="tse-s2-developer-gpu-overlay", version=1, game="s2", tier="gpu",
                        recipe=recipe, prepared=pin.key(source), backend=identity, units=units), {}

        digest = offline.assemble(root, jobs, records, audit)
        offline.emit("complete", tier="gpu", snapshot=digest, total=len(jobs))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ("prepared", "data", "inventory", "output", "upscaler-dir"):
        parser.add_argument("--" + flag, required=True, type=Path)
    parser.add_argument("--tools", type=Path, default=HERE.parent)
    parser.add_argument("--gpu-luid")
    parser.add_argument("--fallback", choices=("prepared",))
    args = parser.parse_args(argv)
    try:
        try:
            run(args)
        except Unavailable as error:
            if args.fallback != "prepared":
                raise
            import s2dat
            base, _, _ = verify_tools(args.tools)
            source = audit_source(args, base, s2dat)
            offline.emit("fallback", tier=source["tier"], selected="prepared", snapshot=pin.key(source),
                         reason=str(error))
        return 0
    except KeyboardInterrupt:
        offline.emit("cancelled")
        return 130
    except (Exception, SystemExit) as error:
        offline.emit("error", message=str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
