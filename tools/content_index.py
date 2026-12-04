"""Content index of the front end: scans the export folders and writes one JSON file listing
the three games' tracks (with the cars each .scrm carries), the cars, and the world routes.

    python tools/content_index.py                                   default folders under work/
    python tools/content_index.py --out work/agent_frontend/content_index.json
    python tools/content_index.py --s2 work/agent_s2/tracks --rally work/agent_rally/scrm
    python tools/content_index.py --check work/content_index.json   validate tracks and every leg of every indexed route

Only .scrm metadata, racing-line lengths, and each track's first racing line are read; nothing of
the game data is copied: the index holds file paths, car part names from the headers, a
simplified outline of racing line 0 for the menu's track map, and our own titles. Missing or
malformed exports are skipped. Each route requires all its legs and each game can be indexed
independently. Paths are written relative to the index file. The engine reads it with
--content-index FILE, or finds work/content_index.json and then
work/agent_frontend/content_index.json (src/ContentIndex.cpp).

Defaults (track folders are repeatable and the first usable copy of each track wins):
  S1 originals  work/MAP1.scrm .. MAP6.scrm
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

    def add_track(self, game, tid, title, subtitle, files, base=None, variant="original", extra=None):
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
            sets.append({
                "file": rel(path, self.base),
                "cars": self.add_cars(game, h["models"]),
                "hd": os.path.exists(stem + "_hd.png") and os.path.exists(stem + "_hd.bin"),
            })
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


def scan_s1(ix, work, variant_dirs):
    for n in range(1, 7):
        path = os.path.join(work, "MAP%d.scrm" % n)
        if os.path.exists(path):
            ix.add_track("s1", "s1_map%d" % n, "TRACK %d" % n, S1_NOTES[n], [path], base="MAP%d" % n,
                         extra={"sky": {4: "night", 5: "sunset", 6: "sunrise", 2: "dynamic"}.get(n, "day")})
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


def check(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    problems = []
    cars = {c["id"] for c in data.get("cars", [])}
    for track in data.get("tracks", []):
        for car_set in track["sets"]:
            asset = os.path.join(base, car_set["file"])
            try:
                read_header(asset, outline=False)
            except (OSError, ValueError, struct.error) as e:
                problems.append("%s: %s" % (asset, e))
            for car in car_set["cars"]:
                if car not in cars:
                    problems.append("%s: unknown car %s" % (asset, car))
    for route in data.get("routes", []):
        read_course(os.path.join(base, route["course"]), problems)
    for problem in problems:
        print("problem:", problem)
    print("%s: %d tracks, %d cars, %d routes, %d problems" % (
        path, len(data.get("tracks", [])), len(cars), len(data.get("routes", [])), len(problems)))
    return 1 if problems else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default=os.path.join(ROOT, "work"))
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
    scan_s1(ix, work, a.s1_variants or [os.path.join(work, "agent_tracks"), work])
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
