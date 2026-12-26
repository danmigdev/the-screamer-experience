"""Preflight generated S2 selections. This never launches the installed game.

    python -I tools/s2/s2_coverage.py INDEX --expected EXPECTED.json --report QA.json

Supply independent generated identifiers in EXPECTED.json as {"tracks": [...],
"cars": [...]}. This requests the Cartesian product. An explicit "pairs" array
of [track_id, car_id] rows replaces that product when supplied by the owner.
--require-hd also requires an HD pair for every requested selection. This checks
availability only. Use s2_verify.py for pack integrity and the installed tests
for actual races.
"""

import argparse
from collections import Counter
import hashlib
from itertools import product
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import content_index  # noqa: E402


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def identifiers(values, label):
    if not isinstance(values, list) or not all(isinstance(v, str) and v and v == v.strip() for v in values):
        raise ValueError(f"{label}: expected a list of non-empty string identifiers")
    return values


def catalogue(data):
    if not isinstance(data, dict) or set(data) - {"tracks", "cars", "pairs"}:
        raise ValueError("supply an independent expectation containing tracks, cars and optional pairs")
    tracks = identifiers(data.get("tracks"), "expected tracks")
    cars = identifiers(data.get("cars"), "expected cars")
    for title, ids in (("tracks", tracks), ("cars", cars)):
        if not ids or len(ids) != len(set(ids)):
            raise ValueError(f"empty or duplicate expected {title}")
    if "pairs" not in data:
        pairs = set(product(tracks, cars))
    else:
        pairs = set()
        if not isinstance(data["pairs"], list):
            raise ValueError("expected pairs must be a list")
        for pair in data["pairs"]:
            if (len(identifiers(pair, "expected pair")) != 2 or pair[0] not in tracks or pair[1] not in cars
                    or tuple(pair) in pairs):
                raise ValueError(f"invalid or duplicate expected pair {pair!r}")
            pairs.add(tuple(pair))
        if {t for t, _ in pairs} != set(tracks) or {c for _, c in pairs} != set(cars):
            raise ValueError("explicit pairs omit an expected track or car")
    return set(tracks), set(cars), pairs


def check_catalogue(label, actual, expected, problems):
    seen = Counter(identifiers(actual, label))
    for title, values in (("missing", expected - seen.keys()), ("foreign", seen.keys() - expected),
                          ("duplicate", {key for key, count in seen.items() if count > 1})):
        if values:
            problems.append(f"{label}: {title} {', '.join(sorted(values))}")
    return {key for key, count in seen.items() if count == 1}


def check_set(base, group, parts):
    """Match selectable slots to generated SCRM owner numbers without loading the scene."""
    name = group["file"]
    if not isinstance(name, str) or Path(name).anchor or Path(name).suffix.lower() != ".scrm":
        raise ValueError("expected a relative SCRM path")
    path = base / name
    header = content_index.read_header(path, outline=False)
    if any(cid not in parts for cid in group["cars"]):
        raise ValueError("set references a car outside the generated S2 catalogue")
    if header["model_by_owner"] != {i: parts[cid] for i, cid in enumerate(group["cars"])}:
        raise ValueError("car order differs from generated model owners")
    pack = [path.with_name(path.stem + suffix) for suffix in ("_hd.bin", "_hd.png")]
    present = [p.is_file() and p.stat().st_size > 0 for p in pack]
    if (type(group.get("hd")) is not bool or group["hd"] != all(present)
            or (any(p.exists() for p in pack) and not all(present))):
        raise ValueError("HD flag or sidecars inconsistent")


def coverage(index, expected, base, require_hd=False):
    tracks, cars, planned = catalogue(expected)
    if (not isinstance(index, dict) or index.get("format") != "openscreamer-content-index"
            or type(index.get("version")) is not int or index["version"] != 1):
        raise ValueError("expected openscreamer-content-index version 1")
    for key in ("games", "cars", "tracks"):
        if not isinstance(index.get(key), list) or not all(isinstance(r, dict) for r in index[key]):
            raise ValueError(f"invalid index {key}")
    games = [g for g in index["games"] if g["id"] == "s2"]
    if len(games) != 1:
        raise ValueError("expected exactly one S2 game catalogue")
    problems = []
    layouts = [row for row in index["tracks"] if row["game"] == "s2"]
    models = [row for row in index["cars"] if row["game"] == "s2"]
    unique_tracks = check_catalogue("game tracks", games[0]["tracks"], tracks, problems)
    unique_cars = check_catalogue("game cars", games[0]["cars"], cars, problems)
    unique_tracks &= check_catalogue("track records", [row["id"] for row in layouts], tracks, problems)
    unique_cars &= check_catalogue("car records", [row["id"] for row in models], cars, problems)
    parts = {}
    for model in models:
        cid, part = model["id"], model["part"]
        if not isinstance(part, str) or not part or cid != "s2_" + part.lower():
            problems.append(f"{cid}: car ID differs from generated part")
        else:
            parts[cid] = part

    records = []
    seen = Counter()
    invalid = set()
    hd = set()
    files = {}
    for layout in layouts:
        tid = layout["id"]
        groups = layout["sets"]
        if not isinstance(groups, list) or not groups:
            problems.append(f"{tid}: missing model sets")
            continue
        for n, group in enumerate(groups):
            if not isinstance(group, dict):
                problems.append(f"{tid} set {n}: invalid model set")
                continue
            ids = identifiers(group["cars"], f"{tid} set {n}")
            pairs = [(tid, cid) for cid in ids]
            seen.update(pairs)
            invalid.update((t, c) for t, c in pairs if t not in unique_tracks or c not in unique_cars)
            try:
                if not pairs:
                    raise ValueError("no selectable cars")
                check_set(base, group, parts)
                target = (base / group["file"]).resolve()
                if target in files:
                    raise ValueError(f"same file as {files[target]}")
                files[target] = f"{tid} set {n}"
            except (OSError, KeyError, ValueError, struct.error) as error:
                problems.append(f"{tid} set {n} ({group.get('file', '?')}): {error}")
                invalid.update(pairs)
                continue
            for slot, (_, cid) in enumerate(pairs):
                records.append(dict(track=tid, car=cid, file=group["file"], owner=slot, hd=group["hd"]))
            if group["hd"]:
                hd.update(pairs)

    missing = planned - seen.keys()
    foreign = seen.keys() - planned
    duplicate = {key for key, count in seen.items() if count > 1}
    valid = (planned & seen.keys()) - duplicate - invalid
    hd_missing = planned - (valid & hd)
    counts = dict(planned=len(planned), declared=sum(seen.values()), available=len(valid),
                  missing=len(missing), foreign=len(foreign), duplicate=len(duplicate),
                  duplicate_extra=sum(seen[p] - 1 for p in duplicate), invalid=len(invalid),
                  hd_available=len(valid & hd), hd_missing=len(hd_missing))
    failed = bool(problems or missing or foreign or duplicate or invalid or (require_hd and hd_missing))
    return dict(passed=not failed, problems=problems, counts=counts, missing=sorted(missing),
                index_diagnostics=index.get("problems", []),
                foreign=sorted(foreign), invalid=sorted(invalid), hd_missing=sorted(hd_missing),
                duplicates=[dict(track=t, car=c, occurrences=seen[t, c]) for t, c in sorted(duplicate)],
                cases=[r for r in records if (r["track"], r["car"]) in valid])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("index", type=Path)
    parser.add_argument("--expected", required=True, type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--require-hd", action="store_true")
    args = parser.parse_args(argv)
    if args.report and args.report.resolve() in (args.index.resolve(), args.expected.resolve()):
        parser.error("report must be separate from both inputs")
    result = dict(scope="developer index preflight", require_hd=args.require_hd,
                  installed_acceptance="not run", attempted=0, finished=0, passed=False)
    try:
        index, expected = args.index.read_bytes(), args.expected.read_bytes()
        result.update(index_sha256=hashlib.sha256(index).hexdigest(),
                      expected_sha256=hashlib.sha256(expected).hexdigest())
        result.update(coverage(json.loads(index, object_pairs_hook=unique_object),
                               json.loads(expected, object_pairs_hook=unique_object),
                               args.index.parent, args.require_hd))
    except (OSError, ValueError, KeyError, TypeError) as error:
        result["problems"] = [f"invalid input: {error}"]
    report = json.dumps(result, indent=2) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report, encoding="utf-8")
        print("Developer preflight", "PASS" if result["passed"] else "FAIL", result.get("counts", {}))
        print("Installed acceptance not run. Report", args.report)
        for problem in result["problems"]:
            print(problem, file=sys.stderr)
    else:
        print(report, end="")
    return int(not result["passed"])


if __name__ == "__main__":
    sys.exit(main())
