"""Audit S2 developer generation prerequisites or compare existing local builds.

    python -B -I tools/s2/s2_generation.py [--tools TOOLS]
    python -B -I tools/s2/s2_generation.py --edition ID --inventory INVENTORY.csv
        --data DATDIR --audit EXISTING_OUTPUT --tier offline-hd [--save SNAPSHOT.json]
    Repeat with --compare SNAPSHOT.json to identify complete or stale units.

This does not generate content or attest installation. Only save snapshots of known
builds. A matching snapshot proves byte identity with that reference, not provenance.
CPU is a pair of rosters per layout. Offline HD can restart one roster at a time.
"""

import argparse
import ast
import csv
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import sys

HERE = Path(__file__).resolve().parent
RECIPE = HERE / "recipes" / "developer_v1.json"
STAGES = {"source": ["s2/s2dat.py"], "cpu": ["s2/s2_export.py"],
          "offline-hd": ["s2/run_tool.py", "hd_textures.py"], "verify": ["s2/s2_verify.py"]}
FORMAT = "tse-s2-developer-snapshot"


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def key(value):
    return hashlib.sha256(canonical(value).encode("ascii")).hexdigest()


def unique(items):
    result = {}
    for name, value in items:
        if name in result:
            raise ValueError(f"duplicate JSON key {name}")
        result[name] = value
    return result


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def digest(path):
    if path.is_symlink() or path.is_junction() or not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"missing, linked or empty file {path.name}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def closure(tools, roots):
    """Conservative static imports, including conditional and function-local imports.

    run_tool.py dispatches dynamically. Its permitted target is an explicit root.
    An additional optional module appearing on disk changes the closure too.
    """
    found = set()
    todo = list(roots)
    while todo:
        relative = todo.pop()
        if relative in found:
            continue
        found.add(relative)
        source = (tools / relative).read_bytes()
        for node in ast.walk(ast.parse(source, filename=relative)):
            if isinstance(node, ast.Import):
                names = [entry.name for entry in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    raise ValueError(f"review relative imports in {relative}")
                names = (["s2." + entry.name for entry in node.names] if node.module == "s2"
                         else [node.module])
            else:
                continue
            for name in names:
                file = name.replace(".", "/") + ".py"
                candidates = [p for p in (file, "s2/" + file) if (tools / p).is_file()]
                if len(candidates) > 1:
                    raise ValueError(f"ambiguous local module {name}")
                if candidates:
                    todo.extend(candidates)
                elif name.split(".")[0] not in sys.stdlib_module_names | {"PIL", "numpy", "scipy"}:
                    raise ValueError(f"unreviewed or missing dependency {name} in {relative}")
    return found


def environment():
    return dict(implementation=platform.python_implementation(), python=platform.python_version(),
                system=platform.system(), machine=platform.machine(),
                packages={name: importlib.metadata.version(name) for name in ("numpy", "Pillow", "scipy")})


def verify_lock(tools, recipe):
    if (recipe["format"] != "tse-s2-developer-recipe" or recipe["schema"] != 1
            or recipe["game"] != "s2" or recipe["stages"] != STAGES):
        raise ValueError("unsupported S2 developer recipe")
    if recipe["driver"] != digest(Path(__file__)):
        raise ValueError("developer checker differs from its pin")
    if environment() != recipe["toolchain"]:
        raise ValueError("prepared Python environment differs from the recipe toolchain")
    files = set().union(*(closure(tools, roots) for roots in STAGES.values())) | {"requirements.txt"}
    if files != recipe["tools"].keys():
        raise ValueError(f"changed tool closure: {sorted(files ^ recipe['tools'].keys())}")
    for name in sorted(files):
        if digest(tools / name) != recipe["tools"][name]:
            raise ValueError(f"tool differs from pin: {name}")
    return key(recipe)


def source_inventory(csv_path, data, archives):
    """Validate #348's member inventory and unpack. Ignore path, compression and CSV order."""
    rows, members = {}, {}
    total = 0
    limits = archives.dat.DEFAULT_LIMITS
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        table = csv.DictReader(stream)
        if table.fieldnames != ["archive", "member", "ext", "packed", "size", "storage", "magic", "sha256"]:
            raise ValueError("expected an s2dat.py member inventory")
        for row in table:
            if None in row or None in row.values():
                raise ValueError("malformed inventory row")
            folder, _, file = row["archive"].upper().partition("/")
            member = archives.dat.member_name(row["member"].upper())
            archives.dat.member_name(file)
            if folder not in archives.RESOURCES or not file.endswith(".DAT"):
                raise ValueError("invalid inventory archive")
            name = f"{folder}/{file[:-4]}/{member}"
            size = int(row["size"])
            total += size
            if (name in rows or not 0 < size <= limits.member_bytes or total > limits.total_bytes
                    or len(rows) >= limits.members or not re.fullmatch("[a-f0-9]{64}", row["sha256"])):
                raise ValueError(f"invalid or duplicate inventory member {name}")
            members.setdefault(f"{folder}/{file}", set()).add(member)
            rows[name] = (size, row["sha256"])
    if not rows or archives.media.REQUIRED.keys() - members.keys():
        raise ValueError("required S2 archives missing from inventory")
    for archive, files in members.items():
        missing = archives.required_members(archive) - files
        if missing:
            raise ValueError(f"{archive}: missing {min(missing)}")
    present = set()
    data = archives.dat.checked_path(data)
    for path in data.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise ValueError("linked extraction member")
        if path.is_dir():
            continue
        name = path.relative_to(data).as_posix().upper()
        if name in present or name not in rows or rows[name] != (path.stat().st_size, digest(path)):
            raise ValueError(f"unexpected, changed or duplicate extracted member {name}")
        present.add(name)
    if present != rows.keys():
        raise ValueError(f"missing extracted member {min(rows.keys() - present)}")
    return rows


def cpu_key(recipe_id, edition, rows, track, night, rosters):
    # The exporter loads both track palettes, shared track data and day car
    # archives even for a night course. Hash complete participating archives.
    folders = (f"DATA/{track}/", f"GFX/{track}H{int(night)}1/", f"GFX/{track}H{int(night)}2/", "GFX/CARS")
    selected = {name: identity for name, identity in rows.items() if name.startswith(folders)}
    return key(dict(game="s2", edition=edition, recipe=recipe_id, tier="cpu", track=track,
                    night=night, rosters=rosters, source=selected))


def hd_key(recipe_id, parent, scene_hash):
    return key(dict(game="s2", recipe=recipe_id, tier="offline-hd", cpu=parent, scene=scene_hash))


def record(root, names, cache_key):
    return dict(key=cache_key, files={name: digest(root / name) for name in names})


def compare(current, previous):
    """Return units requiring regeneration. Missing units never count as a hit."""
    if (not isinstance(previous, dict) or previous.get("format") != FORMAT or previous.get("version") != 1
            or previous.get("game") != "s2"
            or not isinstance(previous.get("units"), dict)):
        raise ValueError("invalid reference snapshot")
    changed = {}
    for name, unit in current["units"].items():
        old = previous["units"].get(name)
        if not isinstance(old, dict):
            changed[name] = "no reference"
        elif old.get("key") != unit["key"]:
            changed[name] = "inputs or recipe changed"
        elif old.get("files") != unit["files"]:
            changed[name] = "output bytes changed"
    return changed


def audit(data, root, edition, rows, recipe_id, tier):
    import s2_cars
    import s2_checks
    import s2_track
    from PIL import Image

    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", edition):
        raise ValueError("expected a stable, project-defined edition identifier")
    # Optional local analysis caches can change fallback material classification.
    work = Path(s2_track.__file__).resolve().parents[2] / "work"
    for folder in (work / "agent_physdata", work / "agent_rally" / "dat", root / "agent_textures"):
        if folder.exists():
            raise ValueError(f"untracked generation input {folder.name}: audit in an isolated tree")
    roster = list(s2_cars.DEFAULT_CARS)
    remaining = [(t, m) for t in s2_cars.TEAMS for m in (*s2_cars.MODELS, len(s2_cars.MODELS) + 1)
                 if (t, m) not in roster]
    rosters = [roster, remaining]
    units, failures = {}, {}
    for track in s2_track.TRACKS:
        for night in (False, True):
            if night and s2_track.optional_night_absent(data, track):
                continue
            layout = "S2" + track + ("N" if night else "D")
            stems = [layout, layout + "_cars2"]
            job = "cpu/" + layout
            parent = cpu_key(recipe_id, edition, rows, track, night, rosters)
            try:
                source = s2_checks.check_sources(data, track, night)
                for stem, choices in zip(stems, rosters):
                    scene = root / (stem + ".scrm")
                    header = s2_checks.content_index.read_header(scene, outline=False)
                    if header["model_by_owner"] != {i: f"s2_{t}{m}" for i, (t, m) in enumerate(choices)}:
                        raise ValueError(f"{stem} roster differs from the recipe")
                    s2_checks.check_export(scene, source)
                names = [s + ".scrm" for s in stems]
                names.extend(layout + suffix for suffix in ("_lights.bin", "_lamps.json", "_surf.json"))
                units[job] = record(root, names, parent)
            except (Exception, SystemExit) as exc:
                failures[job] = str(exc)
                continue
            if tier == "cpu":
                continue
            for stem in stems:
                label = "offline-hd/" + stem
                try:
                    if (root / (stem + "_fullres")).exists():
                        raise ValueError("untracked high-resolution overrides")
                    name = stem + ".scrm"
                    s2_checks.check_hd(root / name, root / stem, True)
                    names = [stem.upper() + suffix for suffix in
                             ("_hd.bin", "_hd.png", "_hd_materials.json", "_hd_panes.png")]
                    metadata = load(root / names[2])
                    if (metadata["base"] != "cpu-bicubic" or metadata["upscaler"] is not None
                            or metadata["detail"] != s2_checks.hd_textures.DEFAULT_DETAIL
                            or metadata["pane_mask"] != names[3]):
                        raise ValueError("expected the default offline CPU-bicubic pack")
                    with Image.open(root / names[3], formats=["PNG"]) as panes:
                        if list(panes.size) != metadata["atlas_size"] or panes.mode != "L":
                            raise ValueError("invalid pane mask")
                        panes.verify()
                    units[label] = record(root, names, hd_key(recipe_id, parent, units[job]["files"][name]))
                except (Exception, SystemExit) as exc:
                    failures[label] = str(exc)
    if not units and not failures:
        raise ValueError("empty layout selection")
    snapshot = dict(format=FORMAT, version=1, game="s2", edition=edition, recipe=recipe_id,
                    source=key(rows), tier=tier, units=units)
    return snapshot, failures


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tools", type=Path, default=HERE.parent)
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--edition")
    parser.add_argument("--data", type=Path)
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--tier", choices=("cpu", "offline-hd"), default="cpu")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--save", type=Path)
    mode.add_argument("--compare", type=Path)
    args = parser.parse_args(argv)
    try:
        recipe = load(RECIPE)
        recipe_id = verify_lock(args.tools, recipe)
        print(f"Verified {len(recipe['tools'])} tool inputs and prepared dependencies, recipe {recipe_id}")
        if not any((args.audit, args.inventory, args.edition, args.data, args.save, args.compare, args.tier != "cpu")):
            return 0
        if not all((args.audit, args.inventory, args.edition, args.data)):
            raise ValueError("provide --audit, --inventory, --edition and --data together")
        sys.path[:0] = [str(args.tools.resolve()), str(args.tools.resolve() / "s2")]
        import s2dat
        rows = source_inventory(args.inventory, args.data, s2dat)
        root = s2dat.dat.checked_path(args.audit)
        snapshot, failures = audit(args.data, root, args.edition, rows, recipe_id, args.tier)
        changed = compare(snapshot, load(args.compare)) if args.compare else {}
        for label, reason in sorted({**changed, **failures}.items()):
            print(f"Rebuild {label}: {reason}", file=sys.stderr)
        print(f"{len(snapshot['units'])} verified units, {len(failures)} incomplete, {len(changed)} changed")
        print("Snapshot identity", key(snapshot))
        if args.save:
            target = s2dat.dat.checked_path(args.save)
            if target.is_relative_to(root) or target.is_relative_to(args.data.resolve()):
                raise ValueError("save the snapshot outside the source and output trees")
            with target.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(canonical(snapshot) + "\n")
        return int(bool(changed or failures))
    except (OSError, ValueError, ImportError, KeyError, TypeError, SyntaxError, csv.Error) as error:
        print(f"S2 generation audit failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
