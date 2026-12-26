"""Development tool for indexing local exports. Use the installer for the product.

    python tools/content_index.py                                   default folders under work/
    python tools/content_index.py --work DIR --out work/dev-index.json    generated S1 content or stage outputs
    python tools/content_index.py --out work/agent_frontend/content_index.json
    python tools/content_index.py --s2 work/agent_s2/tracks --rally work/agent_rally/scrm
    python tools/content_index.py --check work/content_index.json   validate tracks and every leg of every indexed route

S1 looks beside each .scrm for matching driving data, cameras, HUD, cockpit, props and scenery files.
The original reversed layouts use the paired forward HD pack. Legacy GAME_hud.bin and its
atlas are supported. The optional front-end pack is WORK/frontend/S1_frontend.json.
A mismatched sidecar stops the write. Keep --out outside generated content.

The index holds file paths, car part names from the headers, a
simplified outline of racing line 0 for the menu's track map, and our own titles. Missing or
malformed exports are skipped. Each route requires all its legs and each game can be indexed
independently. Paths are written relative to the index file. The engine reads it with
--content-index FILE, or finds work/content_index.json and then
work/agent_frontend/content_index.json (src/ContentIndex.cpp).

Defaults (track folders are repeatable and the first usable copy of each track wins):
  S1 originals  work/MAP1.scrm .. MAP6.scrm, then MAP1I.scrm .. MAP6I.scrm
  S1 variants   work/agent_tracks/*.scrm (reverse, mirror, alternative routes, new circuits)
  S2            work/agent_s2/tracks/S2MAPnD.scrm / S2MAPnN.scrm (+ S2MAPnD_cars2.scrm: bonus cars)
  Rally         work/agent_rally/scrm/RALLYn_*.scrm (+ variants/*.scrm)
  Routes        work/agent_routes/routes.txt (feat/world-routes), else the coast-to-coast course
                work/agent_coast/legs/course.txt (integration)
"""

import argparse
import datetime
import glob
import json
import math
import os
import re
import struct
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

GAMES = [
    {"id": "s1", "title": "SCREAMER", "year": 1995, "short": "S1"},
    {"id": "s2", "title": "SCREAMER 2", "year": 1996, "short": "S2"},
    {"id": "rally", "title": "SCREAMER RALLY", "year": 1997, "short": "RALLY"},
]

# Our own short descriptions of the original Screamer tracks (what the exports show: scenery,
# tunnels, the track's default sky); the original names can come from the menu data later.
S1_NOTES = {
    1: "city streets, tunnel and gallery",
    2: "mountain road, long tunnel, changing weather",
    3: "old town, gate gallery and arcades",
    4: "the city by night",
    5: "long coastal run at sunset, bridges",
    6: "desert, rock tunnel, sunrise",
}
S1_FORWARD = tuple(f"MAP{n}" for n in S1_NOTES)
S1_REVERSE = tuple(name + "I" for name in S1_FORWARD)
S1_LAYOUTS = S1_FORWARD + S1_REVERSE
S1_SCENERY = {"motion": "_motion.bin", "poses": "_poses.bin"}
S1_HD = {"hd_table": "_hd.bin", "hd_texture": "_hd.png"}
S1_VARIANTS = {
    "reverse": ("REVERSE", "the original driven the other way"),
    "mirror": ("MIRROR", "mirrored"),
    "mirror_reverse": ("MIRROR REVERSE", "mirrored, driven the other way"),
    "alt": ("ALTERNATIVE", "alternative route of the original"),
    "hills": ("HILLS", "new circuit from the original road pieces"),
    "serpent": ("SERPENT", "new circuit from the original road pieces"),
    "spirals": ("SPIRALS", "new circuit from the original road pieces"),
}
OUTLINE_POINTS = 160


def read_header(path, *, outline=True, course_sets=0):
    """Validate the structural ranges of a .scrm and optionally read its first racing line."""
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        head = f.read(60)
        if len(head) != 60 or head[:4] != b"SCRM":
            raise ValueError("invalid .scrm header")
        version, nv, ni, nparts, aw, ah, npaths = struct.unpack_from("<7I", head, 4)
        if version not in (4, 5) or (course_sets and version != 5):
            raise ValueError("unsupported .scrm version %d" % version)
        paths_offset = 60 + 64 * nparts + nv * 48 + ni * 4 + aw * ah * 4
        if paths_offset + 4 * npaths > size:
            raise ValueError("truncated .scrm geometry, atlas or racing lines")
        if not nv or not ni or not nparts or nparts > 4096 or not aw or not ah:
            raise ValueError("invalid .scrm geometry or atlas")
        if course_sets and (aw != 256 or ah > 16384):
            raise ValueError("unsupported course atlas dimensions %dx%d" % (aw, ah))
        minimum = 10 * course_sets if course_sets else 1
        if npaths < minimum:
            raise ValueError("expected at least %d racing lines, found %d" % (minimum, npaths))

        models = {}
        track = False
        for _ in range(nparts):
            part = f.read(64)
            name = part[:32].split(b"\0", 1)[0].decode("latin-1")
            start, count, kind, owner = struct.unpack_from("<4I", part, 32)
            if start + count > ni or count % 3:
                raise ValueError("invalid index range for part %s" % name)
            if kind == 0 and count:
                track = True
            elif kind == 1 and owner < 16 and count:
                models[owner] = name[:-5] if name.endswith("_body") else name
        if not track or (not course_sets and not models):
            raise ValueError("missing track or car mesh")

        f.seek(paths_offset)
        line = []
        length = 0.0
        stride = 16 if version == 5 else 12
        min_points, max_points = (2, 2000000) if course_sets else (4, 1000000)
        for index in range(npaths):
            count = f.read(4)
            if len(count) != 4:
                raise ValueError("truncated racing line %d" % (index + 1))
            n = struct.unpack("<I", count)[0]
            if not min_points <= n <= max_points:
                raise ValueError("invalid racing line %d point count" % (index + 1))
            if f.tell() + n * stride > size:
                raise ValueError("truncated racing line %d" % (index + 1))
            if index or not outline:
                f.seek(n * stride, os.SEEK_CUR)
                continue
            fmt = "<4f" if stride == 16 else "<3f"
            data = f.read(n * stride)
            if len(data) != n * stride:
                raise ValueError("truncated racing line %d" % (index + 1))
            coords = struct.iter_unpack(fmt, data)
            first = prev = next(coords)[:3]
            step = max(1, n // OUTLINE_POINTS)
            line.append((first[0], first[2]))
            for k, point in enumerate(coords, 1):
                cur = point[:3]
                length += math.dist(prev, cur)
                if k % step == 0:
                    line.append((cur[0], cur[2]))
                prev = cur
            length += math.dist(prev, first)
            if not math.isfinite(length):
                raise ValueError("invalid racing-line coordinates")
    return {
        "version": version,
        "lines": npaths,
        "models": [models[k] for k in sorted(models)],
        "model_by_owner": models,
        "outline": normalise(line),
        "length_m": round(length, 1),
        "triangles": ni // 3,
    }


def normalise(points):
    """Outline in a unit box (x right, y down on screen = -z), aspect kept, 3 decimals."""
    if len(points) < 3:
        return []
    xs = [p[0] for p in points]
    zs = [p[1] for p in points]
    w = max(xs) - min(xs)
    h = max(zs) - min(zs)
    s = max(w, h, 1e-3)
    ox = (s - w) / 2 - min(xs)
    oz = (s - h) / 2 - min(zs)
    out = []
    for x, z in points:
        out.append([round((x + ox) / s, 3), round(1.0 - (z + oz) / s, 3)])
    return out


def rel(path, base):
    return os.path.relpath(os.path.abspath(path), base).replace("\\", "/")


def car_title(game, part, index):
    if game == "s2":
        m = re.match(r"s2_(\d)(\d)", part)
        if m:
            return "CAR %s-%s" % (m.group(1), m.group(2))
    if game == "rally":
        return "RALLY CAR %d" % (index + 1)
    return "CAR %d" % (index + 1)


class Index:
    def __init__(self, out_dir):
        self.base = out_dir
        self.tracks = []
        self.cars = {}  # id -> entry
        self.car_order = {g["id"]: [] for g in GAMES}
        self.problems = []

    def add_cars(self, game, models):
        ids = []
        for i, part in enumerate(models):
            cid = "%s_%s" % (game, part.lower())
            if cid not in self.cars:
                self.cars[cid] = {"id": cid, "game": game, "title": car_title(game, part, len(self.car_order[game])),
                                  "part": part}
                self.car_order[game].append(cid)
            ids.append(cid)
        return ids

    def add_track(self, game, tid, title, subtitle, files, base=None, variant="original", extra=None,
                  ready_cars=None):
        """files: list of .scrm paths of the same track (the first is the main one; others carry
        other car sets)."""
        sets = []
        info = None
        for path in files:
            try:
                h = read_header(path)
            except (OSError, ValueError, struct.error) as e:
                self.problems.append("%s: %s" % (path, e))
                continue
            if info is None:
                info = h
            stem = os.path.splitext(path)[0]
            models = h["models"] if ready_cars is None else ready_models(path, h, ready_cars)
            row = {"file": rel(path, self.base), "cars": self.add_cars(game, models),
                   "hd": os.path.exists(stem + "_hd.png") and os.path.exists(stem + "_hd.bin")}
            if ready_cars is not None and ready_cars[-1] != len(ready_cars) - 1:
                row["s1_models"] = ready_cars
            sets.append(row)
        if not sets:
            return False
        entry = {
            "id": tid, "game": game, "title": title, "subtitle": subtitle, "variant": variant,
            "base": base or tid, "length_m": info["length_m"], "lines": info["lines"],
            "grid": min(info["lines"], 10), "sets": sets, "outline": info["outline"],
        }
        if extra:
            entry.update(extra)
        self.tracks.append(entry)
        return True


def s1_metadata(path, kind, versions, track=None):
    """Check identity here. The engine reads the full driving, camera and front-end records."""
    try:
        if path.stat().st_size > 64 * 1024 * 1024:
            raise ValueError("oversized metadata")
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ValueError(f"{path}: {e}") from e
    version = "schema" if kind in ("tse-local-content", "tse-generation-evidence") else "version"
    if (not isinstance(data, dict) or data.get("format") != kind
            or type(data.get(version)) is not int or data[version] not in versions):
        raise ValueError(f"{path}: unsupported {kind} metadata")
    if track is not None and data.get("track") != track:
        raise ValueError(f"{path}: expected track {track}, found {data.get('track')!r}")
    return data


def hud_tracks(path):
    """The stage table can cover several tracks. The generated HUD describes one."""
    try:
        if path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("oversized HUD table")
        data = path.read_bytes()
        magic, version, scale, width, height, count = struct.unpack_from("<4s5I", data)
        if (magic, version, scale) != (b"SHUD", 2, 4) or not 1 <= count <= 4096:
            raise ValueError("invalid HUD table")
        offset = 24 + count * 56
        ntracks, = struct.unpack_from("<I", data, offset)
        offset += 4
        walls = {}
        for _ in range(ntracks):
            name, segments = struct.unpack_from("<8sI", data, offset)
            track = name.split(b"\0", 1)[0].decode("ascii")
            if not track or track in walls or not segments:
                raise ValueError("invalid HUD radar entry")
            walls[track] = segments
            offset += 12 + segments * 16
        if not walls or offset != len(data):
            raise ValueError("invalid HUD radar data")
        atlas = path.with_suffix(".png")
        with atlas.open("rb") as f:
            header = f.read(24)
        if header != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", width, height):
            raise ValueError(f"{atlas.name} does not match the HUD table")
    except (ValueError, struct.error) as e:
        raise ValueError(f"{path}: {e}") from e
    manifest = path.with_suffix(".json")
    if manifest.exists():
        meta = s1_metadata(manifest, "tse-s1-hud", (1,))
        expected = [{"track": name, "segments": count} for name, count in walls.items()]
        if (meta.get("table") != path.name or len(walls) != 1
                or meta.get("track") != expected[0]["track"] or meta.get("radar_walls") != expected):
            raise ValueError(f"{manifest}: HUD track or radar data differs from {path.name}")
    return walls


def check_scenery(path, asset, key):
    """Bind the SMOT and SPOS headers to the SCRM. The engine validates all records."""
    with asset.open("rb") as stream:
        parts, width, height = struct.unpack_from("<3I", stream.read(60), 16)
        track_indices = 0
        for _ in range(parts):
            count, kind = struct.unpack_from("<2I", stream.read(64), 36)
            if kind == 0:
                track_indices = count
    with path.open("rb") as stream:
        header = stream.read(40 if key == "motion" else 24)
    magic = b"SMOT" if key == "motion" else b"SPOS"
    if header[:16] != struct.pack("<4sI8s", magic, 1, asset.stem.encode("ascii")):
        raise ValueError(f"{path}: wrong scenery type, version or track")
    size = path.stat().st_size
    if key == "motion" and len(header) == 40:
        w, h, rows, vertices, indices, objects = struct.unpack_from("<6I", header, 16)
        fixed = 40 + vertices * 48 + indices * 4 + rows * 1024 + objects * 16
        if ((w, h) == (width, height) and w == 256 and h + rows <= 16384 and 3 <= vertices <= 1000000
                and 1 <= objects <= 256 and 3 * objects <= indices <= 3000000 and not indices % 3
                and objects * 2 * 28 <= size - fixed <= objects * 4096 * 28 and not (size - fixed) % 28):
            return
    if key == "poses" and len(header) == 24:
        indices, blocks = struct.unpack_from("<2I", header, 16)
        frames = size - 24 - blocks * (12 + 48)
        if (indices == track_indices and 1 <= blocks <= min(4096, indices // 3) and not frames % 48
                and blocks * 48 <= frames <= min(blocks * 4096, 1000000) * 48):
            return
    raise ValueError(f"{path}: invalid scenery extent or mismatched track geometry")


def s1_sidecars(asset, base, listed=None):
    """Discover siblings, or validate just the paths in a receipt or existing index."""
    track = asset.stem.upper()
    local_hud = asset.stem + "_hud.bin"
    use_local = (asset.with_name(local_hud).exists() if listed is None
                 else Path(str(listed.get("hud", ""))).name == local_hud)
    files = {
        "driving_data": (asset.stem + "_drive.json", "tse-s1-drive-data", (3, 4, 5)),
        "cameras": (asset.stem + "_cameras.json", "tse-s1-cameras", (1,)),
        "hud": (local_hud if use_local else "GAME_hud.bin", None, None),
    }
    if track in S1_LAYOUTS:
        if track in S1_REVERSE and any(asset.parent.glob(track + "_hd*")):
            raise ValueError(f"{asset}: expected the paired forward HD pack")
        files.update({key: (track.removesuffix("I") + suffix, None, None) for key, suffix in S1_HD.items()})
        files["cockpit"] = (track + "_cockpit.bin", None, None)
        files["props"] = (track + "_props.bin", None, None)
        files.update({key: (track + suffix, None, None) for key, suffix in S1_SCENERY.items()})
    found = {}
    for key, (name, kind, versions) in files.items():
        path = asset.with_name(name)
        if listed is not None:
            if key not in listed:
                continue
            ref = listed[key]
            if (not isinstance(ref, str) or os.path.isabs(ref) or Path(ref).name != name
                    or Path(os.path.abspath(os.path.join(base, ref))) != path):
                raise ValueError(f"{asset}: expected {key} beside the track as {name}")
        elif not path.exists():
            continue
        if key == "hud":
            walls = hud_tracks(path)
            if track not in walls:
                # Another original in the same folder can own a shared table.
                if not use_local and listed is None and any(p.stem.upper() in walls for p in path.parent.glob("MAP*.scrm")):
                    continue
                raise ValueError(f"{path}: no radar data for {track}")
        elif key == "props":
            import s1_props
            with asset.open("rb") as stream:
                width, height = struct.unpack_from("<2I", stream.read(60), 20)
            s1_props.check_header(path, track, width, height)
        elif key in S1_SCENERY:
            check_scenery(path, asset, key)
        elif kind:
            s1_metadata(path, kind, versions, track)
        elif not path.is_file() or not path.stat().st_size:
            raise ValueError(f"{path}: missing or empty sidecar")
        found[key] = path
    for pair in (S1_HD, S1_SCENERY):
        if any(key in found for key in pair) and not all(key in found for key in pair):
            raise ValueError(f"{asset}: expected both {' and '.join(pair)}")
    return found


def check_pairs(stems, source):
    for stem in stems:
        if stem in S1_REVERSE and stem[:-1] not in stems:
            raise ValueError(f"{source}: {stem} needs the paired forward layout {stem[:-1]}")


def receipt_tracks(root, content):
    """Keep the declared order. An unrelated export must not enter a generated set."""
    receipt = root / "content.json"
    if not content:
        return {}
    if "props" in content or any(key in content for key in S1_SCENERY):
        raise ValueError(f"{receipt}: scenery paths belong in the track list")
    if content["schema"] == 1:
        if "tracks" in content:
            raise ValueError(f"{receipt}: unexpected track list")
        rows = [content]
    else:
        rows = content.get("tracks")
        if not isinstance(rows, list) or not rows or "track" in content:
            raise ValueError(f"{receipt}: expected an ordered track list")
    declared = {}
    for row in rows:
        name = row.get("track") if isinstance(row, dict) else None
        allowed = S1_LAYOUTS if content["schema"] == 2 else S1_FORWARD
        if name not in [stem + ".scrm" for stem in allowed] or not (root / name).is_file() or name in declared:
            raise ValueError(f"{receipt}: missing, unsupported or repeated S1 track")
        stem = Path(name).stem
        if content["schema"] == 2:
            suffixes = dict(S1_HD, cockpit="_cockpit.bin", driving_data="_drive.json", cameras="_cameras.json",
                            hud="_hud.bin")
            if "props" in row:
                suffixes["props"] = "_props.bin"
            if stem in S1_REVERSE or any(key in row for key in S1_SCENERY):
                suffixes.update(S1_SCENERY)
            for key, suffix in suffixes.items():
                expected = (stem.removesuffix("I") if key in S1_HD else stem) + suffix
                if row.get(key) != expected or not (root / expected).is_file():
                    raise ValueError(f"{receipt}: expected {expected}")
        if "hud" in row:
            manifest = (stem if content["schema"] == 2 else "GAME") + "_hud.json"
            if not (root / manifest).is_file():
                raise ValueError(f"{receipt}: missing {manifest}")
        declared[name] = row
    check_pairs([Path(name).stem for name in declared], receipt)
    return declared


def ready_models(path, header, indices):
    """Match the installed ordinary model list, retaining the SCRM owner across gaps."""
    if (not isinstance(indices, list) or not indices
            or any(type(i) is not int or not 0 <= i < 6 for i in indices)  # paired entries before the award
            or indices != sorted(set(indices))):
        raise ValueError(f"{path}: invalid ready car list")
    parts = [f"auto{i:02d}" for i in indices]
    if parts != [header["model_by_owner"].get(i) for i in indices]:
        raise ValueError(f"{path}: ready car body mismatch")
    return parts


def scan_s1(ix, work, variant_dirs):
    root = Path(work)
    receipt = root / "content.json"
    content = s1_metadata(receipt, "tse-local-content", (1, 2)) if receipt.exists() else {}
    declared = receipt_tracks(root, content)
    # Installed copies retain the generation evidence but omit content.json.
    evidence = root / "generation.json"
    generation, installed = {}, []
    if not content and evidence.is_file():
        generation = s1_metadata(evidence, "tse-generation-evidence", (1,))
        rows = generation.get("tracks", [generation] if "driving_data" in generation else [])
        if not isinstance(rows, list) or ("tracks" in generation and not rows):
            raise ValueError(f"{evidence}: invalid track list")
        for row in rows:
            drive = row.get("driving_data") if isinstance(row, dict) else None
            name = drive.get("path") if isinstance(drive, dict) else None
            if name not in [stem + "_drive.json" for stem in S1_LAYOUTS]:
                raise ValueError(f"{evidence}: invalid or repeated driving data")
            stem = name.removesuffix("_drive.json")
            if stem in installed or row.get("track", stem) != stem:
                raise ValueError(f"{evidence}: invalid or repeated track {stem}")
            suffixes = {"props": "_props.bin"} if "props" in row else {}
            if stem in S1_REVERSE or any(key in row for key in S1_SCENERY):
                suffixes.update(S1_SCENERY)
            for key, suffix in suffixes.items():
                record = row.get(key)
                if (not isinstance(record, dict) or record.get("path") != stem + suffix
                        or not (root / (stem + suffix)).is_file()):
                    raise ValueError(f"{evidence}: expected {stem + suffix}")
            installed.append(stem)
        check_pairs(installed, evidence)
    if declared:
        layouts = [Path(name).stem for name in declared]
    elif "tracks" in generation:
        layouts = installed
    else:
        layouts = S1_LAYOUTS
    for stem in layouts:
        n = int(stem[3])
        path = os.path.join(work, stem + ".scrm")
        if "tracks" in generation and not os.path.isfile(path):
            raise ValueError(f"{evidence}: missing {stem}.scrm")
        if os.path.exists(path):
            # Generated files contain rivals too. Older receipts expose just the first model.
            ready = None
            if declared or stem in installed:
                ready = (content or generation).get("ready_cars", [0])
                if ready is None:
                    raise ValueError(f"{path}: invalid ready car list")
            ok = ix.add_track("s1", "s1_" + stem.lower(), "TRACK " + stem[3:], S1_NOTES[n], [path], base=stem,
                              ready_cars=ready,
                              extra={"sky": {4: "night", 5: "sunset", 6: "sunrise", 2: "dynamic"}.get(n, "day")})
            if (declared or "tracks" in generation) and not ok:
                raise ValueError(ix.problems[-1])
    check_pairs([t["base"] for t in ix.tracks if t["game"] == "s1"], root)
    seen = set()
    for d in variant_dirs:
        for path in sorted(glob.glob(os.path.join(d, "MAP*_*.scrm"))):
            stem = os.path.splitext(os.path.basename(path))[0]
            m = re.match(r"MAP(\d)_(.+)$", stem)
            if not m or stem in seen:
                continue
            kind = m.group(2)
            if kind not in S1_VARIANTS:
                continue
            n = int(m.group(1))
            if n not in S1_NOTES:
                continue
            label, note = S1_VARIANTS[kind]
            if ix.add_track("s1", "s1_%s" % stem.lower(), "TRACK %d %s" % (n, label), note, [path],
                            base="MAP%d" % n, variant=kind):
                seen.add(stem)

    for track in ix.tracks:
        if track["game"] != "s1":
            continue
        for car_set in track["sets"]:
            asset = Path(os.path.abspath(os.path.join(ix.base, car_set["file"])))
            listed = declared.get(asset.name) if asset.parent == root else None
            files = s1_sidecars(asset, root, listed)
            car_set.update({key: rel(path, ix.base) for key, path in files.items()})
            if "hd_table" in files:
                car_set["hd"] = True

    frontend = root / "frontend" / "S1_frontend.json"
    if "frontend" in content and content["frontend"] != frontend.relative_to(root).as_posix():
        raise ValueError(f"{receipt}: expected frontend/S1_frontend.json")
    if "frontend" in content or frontend.exists():
        s1_metadata(frontend, "tse-s1-frontend", (1,))
        return rel(frontend, ix.base)


def scan_s2(ix, dirs):
    for n in range(1, 8):
        for half, word in (("D", "DAY"), ("N", "NIGHT")):
            stem = "S2MAP%d%s" % (n, half)
            for d in dirs:
                files = [os.path.join(d, stem + suffix) for suffix in (".scrm", "_cars2.scrm")]
                files = [path for path in files if os.path.exists(path)]
                if files and ix.add_track("s2", "s2_map%d%s" % (n, half.lower()), "TRACK %d %s" % (n, word),
                                          "night race" if half == "N" else "day race", files,
                                          base="S2MAP%d" % n, variant="night" if half == "N" else "day",
                                          extra={"sky": "night" if half == "N" else "day"}):
                    break


def scan_rally(ix, dirs):
    candidates = {}
    for d in dirs:
        for path in sorted(glob.glob(os.path.join(d, "RALLY*_*.scrm"))):
            stem = os.path.splitext(os.path.basename(path))[0]
            m = re.fullmatch(r"RALLY(\d)_([A-Z]+)", stem)
            if m:
                candidates.setdefault(int(m.group(1)), []).append((path, stem, m.group(2)))
    for number, exports in sorted(candidates.items()):
        for path, stem, name in exports:
            extra = {}
            info_path = os.path.splitext(path)[0] + "_info.json"
            if os.path.exists(info_path):
                try:
                    with open(info_path, encoding="utf-8") as f:
                        info = json.load(f)
                    extra["surfaces"] = [[s[0], s[1]] for s in info.get("surfaces", [])]
                    extra["sky"] = info.get("sky", "day")
                except (OSError, ValueError):
                    pass
            surf = ", ".join(s[0] for s in extra.get("surfaces", [])[:3])
            if ix.add_track("rally", "rally_%d" % number, name,
                            "stage %d%s" % (number, ": " + surf if surf else ""),
                            [path], base=stem, extra=extra):
                break


def read_course(path, problems):
    """Read course metadata and identify every leg that cannot be loaded."""
    legs = 0
    stages = set()
    length = 0.0
    title = None
    error_count = len(problems)
    course_dir = os.path.dirname(path)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line_no, ln in enumerate(f, 1):
                w = ln.split()
                if not w:
                    continue
                where = "%s:%d" % (path, line_no)
                if w[0] == "course":
                    if len(w) < 2 or w[1] != "1":
                        problems.append("%s: unsupported course version" % where)
                    title = " ".join(w[2:]) or None
                if w[0] != "leg":
                    continue
                expected_index = legs
                legs += 1
                try:
                    index, stage, row, sets = map(int, (w[1], w[3], w[4], w[9]))
                    distance, seconds, map_x, map_y = map(float, (w[7], w[8], w[10], w[11]))
                    if (index != expected_index or stage < 1 or row < 1 or sets not in (1, 2)
                            or not all(math.isfinite(v) for v in (distance, seconds, map_x, map_y))
                            or distance <= 0 or seconds <= 0):
                        raise ValueError("invalid leg fields")
                except (IndexError, ValueError):
                    problems.append("%s: malformed leg entry" % where)
                    continue
                stages.add(stage)
                length += distance
                leg = os.path.join(course_dir, w[6])
                try:
                    header = read_header(leg, outline=False, course_sets=sets)
                    if index == 0 and not header["models"]:
                        raise ValueError("missing starting car mesh")
                except (OSError, ValueError, struct.error) as e:
                    problems.append("%s: leg %s (%s): %s" % (where, w[2], leg, e))
    except OSError as e:
        problems.append("%s: %s" % (path, e))
        return None
    if not legs:
        problems.append("%s: no legs" % path)
    if len(problems) != error_count:
        return None
    return {"legs": legs, "stages": len(stages), "length_km": round(length / 1000.0, 1), "title": title}


def scan_routes(ix, routes_txt, coast_course):
    routes = []
    world = None
    if routes_txt and os.path.exists(routes_txt):
        root = os.path.dirname(routes_txt)
        with open(routes_txt, encoding="utf-8", errors="replace") as f:
            for line_no, ln in enumerate(f, 1):
                if not ln.startswith("route "):
                    continue
                head, _, rest = ln.partition("|")
                title, _, blurb = rest.partition("|")
                w = head.split()
                try:
                    course = os.path.join(root, w[7])
                    map_pos = [float(w[2]), float(w[3])]
                    color = [int(v) for v in w[4:7]]
                    if not all(math.isfinite(v) for v in map_pos) or not all(0 <= v <= 255 for v in color):
                        raise ValueError("invalid location or colour")
                except (IndexError, ValueError):
                    ix.problems.append("%s:%d: malformed route entry" % (routes_txt, line_no))
                    continue
                c = read_course(course, ix.problems)
                if c:
                    routes.append({"id": w[1], "title": title.strip(), "blurb": blurb.strip(),
                                   "course": rel(course, ix.base), "map": map_pos, "color": color,
                                   "legs": c["legs"], "stages": c["stages"], "length_km": c["length_km"]})
        if routes:
            world = rel(routes_txt, ix.base)
    if coast_course and os.path.exists(coast_course) and not any(r["id"] == "usa" for r in routes):
        c = read_course(coast_course, ix.problems)
        if c:
            routes.append({"id": "coast", "title": c["title"] or "Coast to Coast",
                           "blurb": "Pacific to Atlantic across the USA: the integration's coast-to-coast course",
                           "course": rel(coast_course, ix.base), "map": [0.1229, 0.1649], "color": [214, 92, 60],
                           "legs": c["legs"], "stages": c["stages"], "length_km": c["length_km"]})
    return routes, world


def check_game_ids(data):
    """Keep title ownership consistent even when a game has no installed tracks."""
    supported = {game["id"] for game in GAMES}
    owners = {"tracks": {}, "cars": {}}
    games = {}
    if not isinstance(data, dict) or not isinstance(data.get("games"), list) or not data["games"]:
        raise ValueError("missing game list")
    for game in data["games"]:
        if not isinstance(game, dict):
            raise ValueError("invalid game entry")
        key = game.get("id")
        if not isinstance(key, str) or key not in supported or key in games:
            raise ValueError(f"missing, unsupported or duplicate game ID: {key!r}")
        games[key] = game
    for kind, by_id in owners.items():
        if not isinstance(data.get(kind, []), list):
            raise ValueError(f"invalid {kind} list")
        for item in data.get(kind, []):
            if not isinstance(item, dict):
                raise ValueError(f"invalid {kind} entry")
            key, owner = item.get("id"), item.get("game")
            if not isinstance(key, str) or not key or key in by_id:
                raise ValueError(f"invalid or duplicate {kind} ID: {key!r}")
            if not isinstance(owner, str) or owner not in games:
                raise ValueError(f"{key}: missing or undeclared game ID: {owner!r}")
            by_id[key] = owner
        for owner, game in games.items():
            if not isinstance(game.get(kind, []), list):
                raise ValueError(f"{owner}: invalid {kind} list")
            for key in game.get(kind, []):
                if not isinstance(key, str) or by_id.get(key) != owner:
                    raise ValueError(f"{owner}: unknown or mismatched {kind} entry: {key!r}")
    for track in data.get("tracks", []):
        if not isinstance(track.get("sets"), list):
            raise ValueError(f"{track['id']}: missing car sets")
        for car_set in track["sets"]:
            if not isinstance(car_set, dict) or not isinstance(car_set.get("cars"), list):
                raise ValueError(f"{track['id']}: invalid car set")
            for key in car_set["cars"]:
                if not isinstance(key, str) or owners["cars"].get(key) != track["game"]:
                    raise ValueError(f"{track['id']}: unknown car or wrong game: {key!r}")


def check(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    try:
        check_game_ids(data)
    except ValueError as error:
        print("problem:", error)
        return 1
    problems = []
    s1_layouts = {}
    cars = {c["id"] for c in data.get("cars", [])}
    if "s1_frontend" in data:
        try:
            front = data["s1_frontend"]
            if not isinstance(front, str) or os.path.isabs(front):
                raise ValueError("expected a relative s1_frontend path")
            s1_metadata(Path(base) / front, "tse-s1-frontend", (1,))
        except (OSError, ValueError) as e:
            problems.append(str(e))
    for track in data.get("tracks", []):
        for car_set in track["sets"]:
            asset = os.path.join(base, car_set["file"])
            try:
                header = read_header(asset, outline=False)
                if track.get("game") == "s1":
                    if "s1_models" in car_set:
                        parts = ready_models(asset, header, car_set["s1_models"])
                        if car_set["cars"] != ["s1_" + p for p in parts]:
                            raise ValueError(f"{asset}: incorrect S1 car mapping")
                    source = Path(os.path.abspath(asset))
                    if source.stem in S1_LAYOUTS:
                        s1_layouts.setdefault(source.parent, set()).add(source.stem)
                    if source.stem in S1_REVERSE and (track.get("base") != source.stem
                            or track.get("variant") != "original" or track.get("id") != "s1_" + source.stem.lower()):
                        raise ValueError(f"{source}: mismatched reverse layout identity")
                    s1_sidecars(source, base, car_set)
            except (OSError, ValueError, struct.error) as e:
                problems.append("%s: %s" % (asset, e))
    for folder, stems in s1_layouts.items():
        try:
            check_pairs(stems, folder)
        except ValueError as e:
            problems.append(str(e))
    for route in data.get("routes", []):
        read_course(os.path.join(base, route["course"]), problems)
    for problem in problems:
        print("problem:", problem)
    print("%s: %d tracks, %d cars, %d routes, %d problems" % (
        path, len(data.get("tracks", [])), len(cars), len(data.get("routes", [])), len(problems)))
    return 1 if problems else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default=os.path.join(ROOT, "work"), help="export or generated content directory")
    ap.add_argument("--out", default=None, help="default WORK/content_index.json")
    ap.add_argument("--s1-variants", action="append", default=None)
    ap.add_argument("--s2", action="append", default=None)
    ap.add_argument("--rally", action="append", default=None)
    ap.add_argument("--routes", default=None)
    ap.add_argument("--coast", default=None)
    ap.add_argument("--check", default=None, metavar="INDEX")
    a = ap.parse_args()
    if a.check:
        return check(a.check)
    work = os.path.abspath(a.work)
    out = os.path.abspath(a.out or os.path.join(work, "content_index.json"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    ix = Index(os.path.dirname(out))
    try:
        frontend = scan_s1(ix, work, a.s1_variants or [os.path.join(work, "agent_tracks"), work])
    except (OSError, ValueError) as e:
        print("problem:", e, file=sys.stderr)
        return 1
    scan_s2(ix, a.s2 or [os.path.join(work, "agent_s2", "tracks"), os.path.join(work, "agent_s2", "tracks_v2")])
    scan_rally(ix, a.rally or [os.path.join(work, "agent_rally", "scrm")])
    routes, world = scan_routes(ix, a.routes or os.path.join(work, "agent_routes", "routes.txt"),
                                a.coast or os.path.join(work, "agent_coast", "legs", "course.txt"))
    games = []
    for g in GAMES:
        e = dict(g)
        e["tracks"] = [t["id"] for t in ix.tracks if t["game"] == g["id"]]
        e["cars"] = ix.car_order[g["id"]]
        # Hook: the game's own modes, read from its menu data in a later step (S1 MENU.DTR,
        # S2 GRAF/MENU, Rally MISC/MENU). Empty: the front end offers Quick Race and Time Trial.
        e["modes"] = []
        games.append(e)
    data = {
        "format": "openscreamer-content-index",
        "version": 1,
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "games": games,
        "tracks": ix.tracks,
        "cars": [ix.cars[c] for g in GAMES for c in ix.car_order[g["id"]]],
        "routes": routes,
        "world_map": world,
        "problems": ix.problems,
    }
    if frontend:
        data["s1_frontend"] = frontend
    with open(out + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(out + ".tmp", out)
    for g in games:
        print("%-15s %3d tracks, %3d cars" % (g["title"], len(g["tracks"]), len(g["cars"])))
    print("routes: %d (%s)" % (len(routes), ", ".join(r["id"] for r in routes)))
    for p in ix.problems:
        print("problem:", p)
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
