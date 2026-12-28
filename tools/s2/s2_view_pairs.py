"""Check matching S2 scene inputs and optional private camera records.

    python -B -I tools/s2/s2_view_pairs.py CPU_INDEX HD_INDEX EXPECTED [--views CPU_VIEWS HD_VIEWS]

EXPECTED is the independent catalogue used by s2_coverage.py. Each optional
JSON record file contains a tier ("cpu" or "hd") and a list named "views".
For each layout record near, mid, far and pan with the track ID, SCRM digest,
--camera-fix arguments, output size and frame count. See test_s2_view_pairs.py.
Record any nondefault time (seconds), camera, camera_pitch (degrees) and
paused flag on the same row. Omitted values mean 0, "chase", 0 and false.
Installed indexes also need the selected lighting and map metadata to
match both rosters. Optional lights, HUD art and weather are outside
this comparison. No timing gates are inferred.
The check never launches a renderer and cannot establish visual quality.
"""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from s2 import s2_coverage as coverage, s2_race_cases


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=coverage.unique_object)


def check_installed_map(track, folder):
    tid = track["id"]
    if len(track["sets"]) != 2:
        raise ValueError(f"{tid}: expected two installed rosters")
    # Equal scene bytes alone cannot identify the selected day or night layout.
    names = {Path(group["file"]).as_posix().lower() for group in track["sets"]}
    if names != s2_race_cases.scene_names(track):
        raise ValueError(f"{tid}: lighting differs from the installed layout or scene names")
    outline = track.get("outline")
    if (not isinstance(outline, list) or len(outline) < 3
            or any(not isinstance(p, list) or len(p) != 2
                   or not all(type(v) in (float, int) and 0 <= v <= 1 for v in p) for p in outline)
            or all(p == outline[0] for p in outline)):
        raise ValueError(f"{tid}: invalid map outline")
    length = track.get("length_m")
    # The index builder takes the first roster's sampled line. Recompute
    # the same rounded metadata for each roster, independent of set order.
    for number, group in enumerate(track["sets"], 1):
        header = coverage.content_index.read_header(folder / group["file"])
        where = f"{tid} roster {number}"
        if type(track.get("lines")) is not int or track["lines"] != header["lines"]:
            raise ValueError(f"{where}: line count differs from index")
        expected_grid = min(header["lines"], 10)
        grid = track.get("grid", expected_grid)
        if type(grid) is not int or grid != expected_grid:
            raise ValueError(f"{where}: grid differs from expected size {expected_grid}")
        # Overlay.cpp draws the generic map and markers only above eight points.
        # read_header keeps every short line point and at least OUTLINE_POINTS on long lines.
        if len(header["outline"]) <= 8:
            raise ValueError(f"{where}: line too short for HUD map")
        if type(length) not in (float, int) or length <= 0 or length != header["length_m"]:
            raise ValueError(f"{where}: length differs from index")
        if outline != header["outline"]:
            raise ValueError(f"{where}: outline differs from index")


def scenes(index, expected, hd):
    data = read(index)
    if not isinstance(data, dict):
        raise ValueError("invalid content index")
    # Match ContentIndex::Load even when the marker was stripped. Use
    # lexical normalization without following links to another tree.
    versions = Path(os.path.abspath(index)).parent.parent
    installed = ("s2_install" in data or
                 (versions.name.lower() == "versions" and versions.parent.name.lower() == "s2-local"))
    if installed and (type(data.get("s2_install")) is not int or data["s2_install"] != 1):
        raise ValueError("invalid S2 install version")
    result = coverage.coverage(data, expected, index.parent, require_hd=hd)
    if not result["passed"] or not result["cases"]:
        raise ValueError(f"{index.name}: incomplete coverage {result['counts']}")
    tier = "HD" if hd else "CPU"
    if installed:
        tracks = [t for t in data["tracks"] if t["game"] == "s2"]
        for track in tracks:
            check_installed_map(track, index.parent)
        print(f"Checked {len(tracks)} installed {tier} maps against both rosters")
    else:
        print(f"SKIP {tier} installed map checks (loose index)")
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


def f32(value):
    return struct.unpack("f", struct.pack("f", float(value)))[0]


def direction(eye, target):
    # LookAt uses the ray. Moving the target farther along it keeps the view.
    delta = [f32(t - e) for e, t in zip(eye, target)]
    scale = max(map(abs, delta))
    if not scale or not math.isfinite(scale):
        raise ValueError("invalid camera pose")
    return tuple(d / scale for d in delta)


def pan_elapsed(start, frames):
    # Lighting sets the origin before frame one. ScreamerScene resets it on
    # every update while negative. Preserve double additions at zero crossings.
    origin = now = float(start)
    while frames:
        tick = (now + 1 / 60) - now
        if not tick:
            break
        # Within a single exponent the rounded increment is constant. Skip
        # these ticks in bulk so an untrusted frame count cannot stall us.
        count = 1
        if now:
            edge = math.ldexp(-0.5 if now < 0 else 1, math.frexp(now)[1])
            count = min(frames, max(1, int((edge - now) / tick) - 1))
        now += 1 / 60 if count == 1 else count * tick
        frames -= count
        if origin < 0:
            origin = now
    return f32(now - origin)


def check_pan(eye, target, end, duration, start, frames, where):
    ray = direction(eye, target)
    if frames < 2 or duration <= 0 or direction(end, target) in (ray, tuple(-d for d in ray)):
        raise ValueError(f"{where}: invalid camera movement")
    if pan_elapsed(start, frames) < duration:
        raise ValueError(f"{where}: paused or incomplete pan")
    # The first presented frame may already be at the final eye.
    k = min(1, f32(pan_elapsed(start, 1) / duration))
    first = f32(f32(k * k) * f32(3 - 2 * k))

    def at(fraction):
        return [f32(a + f32(f32(b - a) * fraction)) for a, b in zip(eye, end)]

    if direction(at(first), target) == direction(at(1), target):
        raise ValueError(f"{where}: invalid camera movement")


def cameras(manifest, tier, layouts):
    data = read(manifest)
    if not isinstance(data, dict) or data.get("tier") != tier or not isinstance(data.get("views"), list):
        raise ValueError(f"expected {tier} camera records")
    pending = {(track, view) for track in layouts for view in ("near", "mid", "far", "pan")}
    records = {}
    fixed = {track: set() for track in layouts}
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
                or not all(type(v) in (float, int) for v in pose)):
            raise ValueError(f"{tier} {key}: invalid camera pose")
        # main.cpp parses --camera-fix as floats. Keep the supplied values
        # separately so sub-float changes across tiers are still caught.
        values = tuple(map(f32, pose))
        if not all(map(math.isfinite, values)):
            raise ValueError(f"{tier} {key}: invalid camera pose")
        eye, target = values[:3], values[3:6]
        # ScreamerScene applies pitch after setting the fixed eye and target.
        # A different clock or pause state also changes the sampled scene.
        start, pitch = row.get("time", 0), row.get("camera_pitch", 0)
        camera, paused = row.get("camera", "chase"), row.get("paused", False)
        if (type(start) not in (float, int) or not math.isfinite(start)
                or type(pitch) not in (float, int) or not math.isfinite(f32(pitch))
                or camera not in ("chase", "orbit", "static", "interior") or type(paused) is not bool):
            raise ValueError(f"{tier} {key}: invalid camera or clock settings")
        if view == "pan":
            if paused or pose[9] > frames / 60:
                raise ValueError(f"{tier} {key}: paused or incomplete pan")
            check_pan(eye, target, values[6:9], values[9], start, frames, f"{tier} {key}")
        else:
            fixed[track].add((eye, direction(eye, target), 0 if camera == "interior" else f32(pitch)))
        records[key] = digest, pose, size, frames, start, pitch, camera, paused
    if pending:
        raise ValueError(f"{tier}: missing views {sorted(pending)}")
    for track in layouts:
        supplied = {tuple(records[track, label][1]) for label in ("near", "mid", "far")}
        if len(fixed[track]) != 3 or len(supplied) != 3:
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
