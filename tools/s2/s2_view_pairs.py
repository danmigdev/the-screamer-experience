"""Check matching S2 scene inputs and optional private camera records.

    python -B -I tools/s2/s2_view_pairs.py CPU_INDEX HD_INDEX EXPECTED [--views CPU_VIEWS HD_VIEWS]

EXPECTED is the independent catalogue used by s2_coverage.py. Each optional
JSON record file contains a tier ("cpu" or "hd") and a list named "views".
For each layout record near, mid, far and pan with the track ID, SCRM digest,
--camera-fix arguments, output size and frame count. See test_s2_view_pairs.py.
Record any nondefault time (seconds), camera, camera_pitch (degrees) and
paused flag on the same row. Omitted values mean 0, "chase", 0 and false.
The check never launches a renderer and cannot establish visual quality.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s2_coverage as coverage  # noqa: E402


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=coverage.unique_object)


def scenes(index, expected, hd):
    result = coverage.coverage(read(index), expected, index.parent, require_hd=hd)
    if not result["passed"] or not result["cases"]:
        raise ValueError(f"{index.name}: incomplete coverage {result['counts']}")
    files, selections = {}, {}
    for case in result["cases"]:
        if case["hd"] != hd:
            raise ValueError(f"{case['track']}: wrong texture tier")
        path = index.parent / case["file"]
        if path not in files:
            with path.open("rb") as stream:
                files[path] = hashlib.file_digest(stream, "sha256").hexdigest()
        selections[case["track"], case["car"]] = (files[path], case["owner"])
    return selections


def cameras(manifest, tier, layouts):
    data = read(manifest)
    if not isinstance(data, dict) or data.get("tier") != tier or not isinstance(data.get("views"), list):
        raise ValueError(f"expected {tier} camera records")
    pending = {(track, view) for track in layouts for view in ("near", "mid", "far", "pan")}
    records = {}
    for row in data["views"]:
        track, view = row["track"], row["view"]
        key = track, view
        if key not in pending:
            raise ValueError(f"{tier}: unexpected or duplicate view {key}")
        pending.remove(key)
        digest, pose = row["scene_sha256"], row["camera_fix"]
        if digest not in layouts[track]:
            raise ValueError(f"{tier} {key}: scene differs from indexed layout")
        size, frames = row["size"], row["frames"]
        if (not isinstance(size, list) or len(size) != 2
                or any(type(n) is not int or n <= 0 for n in [*size, frames])):
            raise ValueError(f"{tier} {key}: invalid dimensions or frame count")
        if (not isinstance(pose, list) or len(pose) != (10 if view == "pan" else 6)
                or not all(type(v) in (float, int) and math.isfinite(v) for v in pose)
                or pose[:3] == pose[3:6]):
            raise ValueError(f"{tier} {key}: invalid camera pose")
        # ScreamerScene applies pitch after setting the fixed eye and target.
        # A different clock or pause state also changes the sampled scene.
        start, pitch = row.get("time", 0), row.get("camera_pitch", 0)
        camera, paused = row.get("camera", "chase"), row.get("paused", False)
        if (not all(type(v) in (float, int) and math.isfinite(v) for v in (start, pitch))
                or camera not in ("chase", "orbit", "static", "interior") or type(paused) is not bool):
            raise ValueError(f"{tier} {key}: invalid camera or clock settings")
        if view == "pan":
            # --camera-fix holds the target fixed. Travelling straight at it
            # changes the distance but provides no angular sweep.
            a = [pose[i] - pose[i + 3] for i in range(3)]
            b = [pose[i + 6] - pose[i + 3] for i in range(3)]
            turns = any(a[i] * b[j] != a[j] * b[i] for i, j in ((0, 1), (1, 2), (2, 0)))
            if frames < 2 or pose[9] <= 0 or not turns:
                raise ValueError(f"{tier} {key}: invalid camera movement")
            # Direct --frames runs advance by at most 1/60 s per frame.
            if paused or pose[9] > frames / 60:
                raise ValueError(f"{tier} {key}: paused or incomplete pan")
        records[key] = digest, pose, size, frames, start, pitch, camera, paused
    if pending:
        raise ValueError(f"{tier}: missing views {sorted(pending)}")
    for track in layouts:
        if len({tuple(records[track, label][1]) for label in ("near", "mid", "far")}) != 3:
            raise ValueError(f"{tier} {track}: repeated fixed camera pose")
    return records


def compare(cpu, hd, expected, views=None):
    original = scenes(cpu, expected, False)
    enhanced = scenes(hd, expected, True)
    layouts = {}
    for key, selection in original.items():
        if selection != enhanced.get(key):
            raise ValueError(f"{key}: scene bytes or model owner differ between tiers")
        layouts.setdefault(key[0], set()).add(selection[0])
    print(f"Matched {len(layouts)} layouts and {len(original)} car selections by scene SHA-256 and owner")
    if not views:
        print("SKIP camera comparison (no --views supplied)")
        return
    base = cameras(views[0], "cpu", layouts)
    high = cameras(views[1], "hd", layouts)
    for key, sample in base.items():
        if sample != high[key]:
            raise ValueError(f"{key}: camera records differ between tiers")
    print(f"Matched {len(base)} reported camera pairs. Visual review remains separate.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("cpu", "hd", "expected"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--views", nargs=2, type=Path, metavar=("CPU_VIEWS", "HD_VIEWS"))
    args = parser.parse_args(argv)
    try:
        compare(args.cpu, args.hd, read(args.expected), args.views)
    except (OSError, KeyError, ValueError, TypeError, OverflowError) as error:
        print("S2 view comparison failed:", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
