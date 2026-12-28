"""Reconcile recorded S2 selections with receipt metadata and explicit case observations.

The native installer owns file integrity checks. Only the two supplied
receipts, their adjacent indexes and optional observations are read here.
Never follow a path supplied by an index or derive access rules from it.
"""
from collections import Counter
from itertools import product
import json
import re

from s2 import s2_installed_races as races


def document(path, digest):
    raw = path.read_bytes()
    if races.digest(raw) != digest:
        raise ValueError("Receipt or index differs from the recorded run")
    return json.loads(raw, object_pairs_hook=races.coverage.unique_object), len(raw)


def scene_names(track):
    """Match the two lighting-specific scene names accepted by CheckS2Index."""
    base, variant = track.get("base"), track.get("variant")
    if (not isinstance(base, str) or not base.startswith("S2") or len(base) <= 2
            or variant not in ("day", "night") or track.get("sky") != variant):
        return set()
    stem = base.lower() + ("n" if variant == "night" else "d")
    if track["id"] != "s2_" + stem[2:]:
        return set()
    return {"tracks/" + stem + suffix for suffix in (".scrm", "_cars2.scrm")}


def roster(path, recorded, catalogue):
    state = recorded["selection"]
    receipt, _ = document(path, state["id"])
    index, size = document(path.with_name("content-index.json"), recorded["index_sha256"])
    if (receipt["format"] != "tse-s2-staged" or type(receipt["schema"]) is not int or receipt["schema"] != 1
            or receipt["game"] != "s2" or receipt["tier"] != state["tier"]
            or not re.fullmatch("[0-9a-f]{64}", receipt["archives"])
            or index["format"] != "openscreamer-content-index"
            or any(type(index[k]) is not int or index[k] != 1 for k in ("version", "s2_install"))
            or not isinstance(index["games"], list) or len(index["games"]) != 1 or index["games"][0]["id"] != "s2"):
        raise ValueError("Expected the recorded S2 installation and tier")
    files = {}
    for record in receipt["files"]:
        if not isinstance(record["path"], str) or not record["path"].isascii():
            raise ValueError("Invalid receipt path")
        name = record["path"].casefold()
        if (name in files or type(record["size"]) is not int or record["size"] <= 0
                or not re.fullmatch("[0-9a-f]{64}", record["sha256"])
                or (name != "content-index.json" and not re.fullmatch(r"tracks/[a-z0-9_-][a-z0-9_.-]*", name))):
            raise ValueError("Invalid or repeated receipt entry")
        files[name] = record
    entry = files.get("content-index.json")
    if not entry or (entry["size"], entry["sha256"]) != (size, recorded["index_sha256"]):
        raise ValueError("Receipt does not bind the recorded index")

    tracks, cars, planned = catalogue
    expected = set(product(tracks, cars))
    problems = []
    listed = {}
    for kind, ids in (("tracks", tracks), ("cars", cars)):
        if (type(receipt[kind]) is not int or receipt[kind] != len(index[kind])
                or any(row["game"] != "s2" for row in index[kind])):
            raise ValueError("Receipt and index disagree on game or roster size")
        listed[kind] = races.coverage.check_catalogue(kind, index["games"][0][kind], ids, problems)
        listed[kind] &= races.coverage.check_catalogue(kind, [row["id"] for row in index[kind]], ids, problems)
    for model in index["cars"]:
        part = model.get("part")
        if not isinstance(part, str) or not part or model["id"] != "s2_" + part.lower():
            listed["cars"].discard(model["id"])

    hd = state["tier"] != "cpu"
    scenes = {name for name in files if name.endswith(".scrm")}
    owners, used = {}, {}
    seen = Counter()
    invalid = set()
    for track in index["tracks"]:
        allowed = scene_names(track)
        groups = track["sets"]
        if not isinstance(groups, list) or len(groups) != 2:
            problems.append("expected two installed sets per track")
        for group in groups:
            if not isinstance(group["file"], str) or not group["file"].isascii():
                raise ValueError("Invalid scene path")
            name = group["file"].casefold()
            ids = races.coverage.identifiers(group["cars"], "installed cars")
            pairs = [(track["id"], car) for car in ids]
            seen.update(pairs)
            invalid.update((t, c) for t, c in pairs if t not in listed["tracks"] or c not in listed["cars"])
            if not pairs:
                problems.append("empty model set")
            # The HD worker uppercases the scene stem for companion names.
            sidecars = [name[:-5] + suffix for suffix in ("_hd.bin", "_hd.png")]
            if (name not in allowed or name not in scenes or group["hd"] is not hd or len(ids) > 16
                    or any((sidecar in files) != hd for sidecar in sidecars)):
                invalid.update(pairs)
            if name in used:
                invalid.update(used[name])
                invalid.update(pairs)
            used[name] = pairs
            if name in scenes:
                file = files[name]
                owners.update((key, (slot, file["size"], file["sha256"])) for slot, key in enumerate(pairs))

    duplicates = {key for key, n in seen.items() if n > 1}
    available = expected.intersection(seen) - invalid - duplicates
    counts = dict(tier=state["tier"], expected=len(expected), declared=sum(seen.values()),
                  missing=len(expected - seen.keys()), foreign=len(seen.keys() - expected),
                  duplicates=len(duplicates), duplicate_extra=sum(seen[key] - 1 for key in duplicates),
                  invalid=len(invalid), unlisted_scenes=len(scenes - used.keys()), available=len(available),
                  catalogue_errors=len(problems))
    counts["passed"] = not (problems or scenes != used.keys() or available != expected or seen.keys() != expected)
    return counts, {key: owners[key] for key in available & planned}, receipt["archives"]


def observations(path, archives, planned, available):
    # Each row documents one combination. Never multiply choices across rows.
    raw = path.read_bytes()
    data = json.loads(raw, object_pairs_hook=races.coverage.unique_object)
    if data["archives"] != archives or not isinstance(data["cases"], list) or not data["cases"]:
        raise ValueError("Supply observed cases for the same source archives")
    fields = ("track", "car", "mode", "gearbox", "difficulty", "unlock")
    unique = set()
    invalid = repeats = 0
    for row in data["cases"]:
        if (not isinstance(row, dict) or set(row) != {*fields, "evidence"}
                or any(not isinstance(v, str) or not v or v != v.strip() for v in row.values())):
            invalid += 1
            continue
        key = tuple(row[field] for field in fields)
        if key[:2] not in planned:
            invalid += 1
        elif key in unique:
            repeats += 1
        else:
            unique.add(key)
    missing = sum(key[:2] not in available for key in unique)
    return dict(sha256=races.digest(raw), declared=len(data["cases"]), invalid=invalid, duplicates=repeats,
                unavailable=missing, undocumented_pairs=len(planned - {key[:2] for key in unique}),
                planned=len(unique), attempted=0, finished=0, skipped=len(unique),
                consistent=not (invalid or repeats or missing))


def reconcile(paths, tiers, catalogue, rows, observed):
    cpu, base, archives = roster(paths[0], tiers[0], catalogue)
    hd, enhanced, other = roster(paths[1], tiers[1], catalogue)
    if archives != other:
        raise ValueError("CPU and HD receipts refer to different source archives")
    common = base.keys() & enhanced.keys()
    available = {key for key in common if base[key] == enhanced[key]}
    wrong = sum((row["track"], row["car"]) not in available
                or base[row["track"], row["car"]][0] != row["owner"] for row in rows)
    planned = catalogue[2]
    result = dict(tiers=[cpu, hd], paired=len(available), different_assignments=len(common - available),
                  unmatched_checkpoints=wrong, undocumented_pairs=len(planned),
                  passed=cpu["passed"] and hd["passed"] and available == planned and not wrong)
    if observed:
        cases = observations(observed, archives, planned, available)
        result.update(observed_cases=cases, undocumented_pairs=cases["undocumented_pairs"],
                      passed=result["passed"] and cases["consistent"])
    return result
