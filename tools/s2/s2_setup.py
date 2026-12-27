"""Private worker for the native S2 setup command. Only the engine selects a version."""

import argparse
import csv
from dataclasses import asdict
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import s2_generation as pin

EDITION = "local-validation"


def progress(stage, done=0, total=1):
    print(pin.canonical(dict(event=stage, completed=done, total=total)), flush=True)


def inventory(rows, path):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("archive", "member", "ext", "packed", "size", "storage", "magic", "sha256"))
        writer.writerows(rows)


def expected_files(snapshot):
    # Never accept destinations from a user-supplied snapshot. Call only
    # with a fresh audit that has also matched the completed generation.
    files = {}
    seen = set()
    for unit in snapshot["units"].values():
        for name, digest in unit["files"].items():
            if (not name.isascii() or not name or not all(c.isalnum() or c in "._-" for c in name)
                    or name.startswith(".") or name.endswith(".") or name.lower() in seen):
                raise ValueError("invalid or duplicate output name")
            seen.add(name.lower())
            files[name] = digest
    if not files:
        raise ValueError("missing outputs")
    return files


def make_index(version, tier):
    import content_index as ci
    ix = ci.Index(str(version))
    ci.scan_s2(ix, [str(version / "tracks")])
    ids = ix.car_order["s2"]
    if ix.problems or not ix.tracks or not ids:
        raise ValueError("incomplete S2 index")
    for track in ix.tracks:
        cars = [key for group in track["sets"] for key in group["cars"]]
        if (len(track["sets"]) != 2 or sorted(cars) != sorted(ids)
                or any(group["hd"] != (tier == "offline-hd") for group in track["sets"])):
            raise ValueError("incomplete roster or content tier")
    game = next(g for g in ci.GAMES if g["id"] == "s2")
    game = dict(game, cars=ids, tracks=[t["id"] for t in ix.tracks], modes=[])
    data = dict(format="openscreamer-content-index", version=1, s2_install=1,
                games=[game], tracks=ix.tracks, cars=[ix.cars[i] for i in ids], routes=[])
    ci.check_game_ids(data)
    return data


def write_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(pin.canonical(data) + "\n")


def stage(tracks, version, snapshot):
    files = expected_files(snapshot)
    total = sum((tracks / name).stat().st_size for name in files)
    if shutil.disk_usage(version.parent).free < total + (1 << 20):
        raise OSError("insufficient free disk space for a separate staged copy")
    version.mkdir()
    folder = version / "tracks"
    folder.mkdir()
    records = []
    progress("copy", 0, len(files))
    for i, (name, digest) in enumerate(sorted(files.items()), 1):
        output = folder / name
        with (tracks / name).open("rb") as src, output.open("xb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        if pin.digest(output) != digest:
            raise ValueError("output changed during staging")
        records.append(dict(path="tracks/" + name, size=output.stat().st_size, sha256=digest))
        progress("copy", i, len(files))
    index = make_index(version, snapshot["tier"])
    path = version / "content-index.json"
    write_json(path, index)
    records.append(dict(path=path.name, size=path.stat().st_size, sha256=pin.digest(path)))
    return dict(format="tse-s2-staged", schema=1, game="s2", source=snapshot["source"],
                snapshot=pin.key(snapshot), recipe=snapshot["recipe"], tier=snapshot["tier"],
                tracks=len(index["tracks"]), cars=len(index["cars"]), files=records)


def select_source(source, select):
    import s2dat
    result = s2dat.media.probe(source, select)
    # Only the probe's public diagnostics and relative names belong in the UI.
    print(pin.canonical(dict(event="media", **asdict(result))), flush=True)
    if result.selected is None:
        raise ValueError(result.message)
    return result.selected.root


def check_archives(archives, files, audio, select):
    result = archives.media.identify(files, select, audio)
    if result.selected is None:
        raise ValueError(result.message)
    entries = archives.resource_entries(files, result.selected.root)
    checked = archives.inspect_set(entries)
    stamp = pin.key({name: digest.hex() for name, (_, digest) in checked.items()})
    return entries, checked, stamp


def prepare(args):
    import s2dat
    import s2_generate
    progress("sources")
    recipe = pin.verify_lock(HERE.parent, pin.load(pin.RECIPE))
    source = s2dat.dat.checked_path(args.originals)
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        data, table = Path(temp) / "data", Path(temp) / "inventory.csv"
        with s2dat.media.open_media(source) as (files, audio):
            entries, checked, stamp = check_archives(s2dat, files, audio, args.select)
            if not args.prepared and stamp == args.reuse:
                write_json(Path("reuse.json"), dict(format="tse-s2-reuse", schema=1, archives=stamp))
                return
            data.mkdir()
            raw = []
            progress("decode", 0, len(checked))
            for i, (name, entry) in enumerate(checked.items(), 1):
                raw.extend(s2dat.process(entries, {name: entry}, data))
                progress("decode", i, len(checked))
        inventory(raw, table)
        rows = pin.source_inventory(table, data, s2dat)
        if args.prepared is None:
            result = s2_generate.main(["--data", str(data), "--inventory", str(table),
                                       "--edition", EDITION, "--tier", args.tier,
                                       "--output", str(args.cache), "--jobs", "4"])
            if result:
                raise ValueError("generation did not complete")
        progress("audit")
        root = s2dat.dat.checked_path(args.prepared or args.cache)
        tracks = s2dat.dat.checked_path(root / "tracks")
        receipt = s2dat.dat.checked_path(root / "snapshot.json")
        if not receipt.is_file() or receipt.stat().st_size > 1024 * 1024:
            raise ValueError("missing or oversized snapshot")
        previous = pin.load(receipt)
        actual, failures = pin.audit(data, tracks, EDITION, rows, recipe, args.tier)
        if failures or pin.canonical(actual) != pin.canonical(previous):
            raise ValueError("incomplete or stale result, rerun generation for this source and tier")
        version = Path.cwd() / "candidate"
        staged = stage(tracks, version, actual)
        staged["archives"] = stamp
        progress("recheck")
        # A long run must not publish after the selected installation changes.
        with s2dat.media.open_media(source) as (files, audio):
            if check_archives(s2dat, files, audio, args.select)[2] != stamp:
                raise ValueError("source changed during setup")
        write_json(version / "receipt.json", staged)


def run(parser, prepare_worker):
    import s2dat
    parser.add_argument("--select", help="Relative installation root within the selected media")
    try:
        args = parser.parse_args()
        # Bind even an automatic match to the same root for all subsequent reads.
        args.select = select_source(args.originals, args.select)
        prepare_worker(args)
        return 0
    except s2dat.ArchiveError as exc:
        progress("invalid-archive")
        print("S2 archive validation failed:", exc, file=sys.stderr)
    except (Exception, SystemExit) as exc:
        print("S2 setup failed:", exc, file=sys.stderr)
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, required=True)
    parser.add_argument("--tier", choices=("cpu", "offline-hd"), required=True)
    parser.add_argument("--reuse")
    outputs = parser.add_mutually_exclusive_group(required=True)
    outputs.add_argument("--cache", type=Path)
    outputs.add_argument("--prepared", type=Path)
    return run(parser, prepare)


if __name__ == "__main__":
    sys.exit(main())
