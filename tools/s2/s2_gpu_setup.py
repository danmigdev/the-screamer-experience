"""Import an existing #349 GPU overlay into an isolated native setup attempt."""

import argparse
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import s1_upscaler as guard
import s2_gpu_packs as gpu
import s2_setup as offline
import s2dat

pin = gpu.pin


def snapshot(root):
    path = s2dat.dat.checked_path(root / "snapshot.json")
    if not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError("missing or oversized snapshot")
    return pin.load(path)


def provenance(prepared, overlay, base, recipe, spec):
    if (prepared.get("tier") != "offline-hd" or prepared.get("recipe") != base
            or overlay.get("prepared") != pin.key(prepared) or overlay.get("recipe") != recipe):
        raise ValueError("GPU overlay requires the matching offline HD snapshot and current recipes")
    device = overlay["backend"]["device"]
    if (not all(isinstance(device.get(field), str) and device[field].strip() for field in ("name", "driver_version"))
            or type(device.get("gpu_index")) is not int or device["gpu_index"] < 0):
        raise ValueError("invalid GPU device identity")
    identity = guard.identity(guard.validate_spec(spec), device)
    expected = dict(format="tse-s2-developer-gpu-overlay", version=1, game="s2", tier="gpu",
                    recipe=recipe, prepared=pin.key(prepared), backend=identity, units=overlay["units"])
    if pin.canonical(expected) != pin.canonical(overlay):
        raise ValueError("unapproved GPU overlay format or backend")
    return identity


def replace_packs(folder, source, prepared, overlay, receipt, identity):
    import s2_checks
    # The offline worker already matched the complete prepared snapshot to
    # decoded originals. Only now may its scene names determine any file paths.
    if receipt["snapshot"] != pin.key(prepared) or receipt["tier"] != "offline-hd":
        raise ValueError("prepared content changed during setup")
    jobs = list(gpu.pack_jobs(prepared, overlay["recipe"], identity))
    units = overlay["units"]
    if not jobs or {job.label for job in jobs} != set(units):
        raise ValueError("missing or unexpected GPU pack")
    names = {name for job in jobs for name in job.names}
    if names != {path.name for path in source.iterdir()}:
        raise ValueError("GPU folder contains missing or unexpected files")
    records = {record["path"]: record for record in receipt["files"]}
    offline.progress("overlay", 0, len(jobs))
    for i, job in enumerate(jobs, 1):
        unit = units[job.label]
        if (unit.get("key") != job.key or set(unit) != {"files", "key"}
                or set(unit["files"]) != set(job.names)):
            raise ValueError("GPU pack does not match the scene or backend")
        for name in job.names:
            record = records["tracks/" + name]
            src = s2dat.dat.checked_path(source / name)
            if not src.is_file() or src.stat().st_size > shutil.disk_usage(folder).free:
                raise OSError("missing GPU output or insufficient space for staging")
            # Replace only a newly staged offline copy. A failed import never
            # modifies the supplied trees or a previously selected installation.
            with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
                staged = Path(temp) / name
                shutil.copyfile(src, staged)
                digest = pin.digest(staged)
                if digest != unit["files"][name]:
                    raise ValueError("changed GPU file " + name)
                record.update(size=staged.stat().st_size, sha256=digest)
                staged.replace(folder / name)
        gpu.validate(s2_checks, job, folder / (job.stem + ".scrm"), folder, identity)
        offline.progress("overlay", i, len(jobs))
    receipt.update(tier="gpu", prepared=receipt["snapshot"], base_recipe=receipt["recipe"],
                   snapshot=pin.key(overlay), recipe=overlay["recipe"], backend=pin.key(identity), packs=len(jobs))


def prepare(args):
    prepared = s2dat.dat.checked_path(args.prepared)
    root = s2dat.dat.checked_path(args.overlay)
    if root.is_relative_to(prepared) or prepared.is_relative_to(root):
        raise ValueError("use separate offline HD and GPU folders")
    source = s2dat.dat.checked_path(root / "tracks")
    previous, overlay = snapshot(prepared), snapshot(root)
    identity = provenance(previous, overlay, *gpu.verify_tools(HERE.parent))
    # Keep the existing worker and its receipt identity unchanged for earlier
    # CPU/offline installations. The GPU import never generates or probes a GPU.
    offline.prepare(argparse.Namespace(originals=args.originals, tier="offline-hd", prepared=prepared))
    candidate = Path.cwd() / "candidate"
    path = candidate / "receipt.json"
    previous_path = Path.cwd() / "offline-receipt.json"
    path.rename(previous_path)
    receipt = pin.load(previous_path)
    replace_packs(candidate / "tracks", source, previous, overlay, receipt, identity)
    if pin.key(snapshot(root)) != receipt["snapshot"] or pin.key(snapshot(prepared)) != receipt["prepared"]:
        raise ValueError("GPU or offline snapshot changed during setup")
    with s2dat.media.open_media(args.originals) as (files, audio):
        if offline.check_archives(s2dat, files, audio)[2] != receipt["archives"]:
            raise ValueError("source changed during GPU setup")
    offline.write_json(path, receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("originals", "prepared", "overlay"):
        parser.add_argument("--" + name, type=Path, required=True)
    try:
        prepare(parser.parse_args())
        return 0
    except (Exception, SystemExit) as exc:
        print("S2 GPU import failed:", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
