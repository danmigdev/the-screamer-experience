"""Screamer 2 tracks: names, files, layout (.MMP) and placed pieces.

Files of track n (archives extracted by s2dat.py into DATDIR):
    GFX\\MAPnHv1\\MAPn.UNR   piece library (s2_3d.py)          v = 0 day, 1 night
    GFX\\MAPnHv1\\MAPn.MMP   layout grid                        (MAP5, MAP7: day only)
    GFX\\MAPnHv1\\MAPn.COL / .MLB / .BCK   palette, materials, sky (s2_tex.py)
    GFX\\MAPnHv2\\MAPn.HIC / .MLB / .BCK   the 65K-colour set of the same track
    DATA\\MAPn\\MAPnOPP.SPL  opponents' racing line (ONE spline; Screamer 1 had ten)
    DATA\\MAPn\\MAPnDIR.SPL  coarse direction spline (wrong-way check), MAPnOST.SPL obstacles
    DATA\\MAPn\\MAPnDAT.DTR  track data: road kinds and grip, background colour, animations
    DATA\\MAPn\\MAPn.PTH     keyframed paths of animated objects (birds, mill, horses)

.MMP: identical to Screamer 1 (tools/scrmap.py): u32 rows[256] -> u32 cells[256] -> cell =
5 list pointers + 5 counts. Record sizes per list (from the gaps between lists):
    list 0  64 bytes  road pieces      (object, 1, x, y, z, 0, angle, 0, -1, 0 x6, road kind)
    list 1  64 bytes  scenery          (object, 0, x, y, z, 0, angle, 0, -1, 0 x6, kind)
    list 2  12 bytes  road centre points (f32 heading, i32 x, i32 z)
    list 3  28 bytes  wall segments      (f32 angle, i32 x0, z0, x1, z1, x2, z2)
    list 4  variable  (not decoded)
Screamer 1's reader read every list as 64-byte records; on Screamer 2 that runs past the end
of the file, so lists 0 and 1 are read here on their own. Word 15 of a road instance is the
road kind of MAPnDAT.DTR's ROAD KINDS (the kind's id in that list). Yaw: 2048 units per
turn, negative sign, as Screamer 1 (checked with `check`: vertex coincidence of neighbours).

    python -I tools\\s2\\s2_track.py list DATDIR
    python -I tools\\s2\\s2_track.py check DATDIR MAP1 [--night]
"""

import math
import os
import struct
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import s2_3d  # noqa: E402
import scrmap  # noqa: E402
import scrtrack  # noqa: E402

UNITS_PER_METRE = 256.0

# Menu order of STRINGS.TXT (track names, then terrain / difficulty triplets in the same order);
# the MAPn numbering follows that order (checked on the scenery: MAP1 Tudor houses and
# hedgerows, MAP3 desert and temples, MAP5 snow, MAP7 a tunnel with no sky).
TRACKS = {
    "MAP1": ("England", "Wet Asphalt / Grass", "Easy"),
    "MAP2": ("Columbia", "Dirt Road / Broken Track", "Hard"),
    "MAP3": ("Egypt", "Sand / Earth", "Medium"),
    "MAP4": ("California", "Asphalt / Dirt Road", "Medium"),
    "MAP5": ("Finland", "Snow / Ice", "Medium"),
    "MAP6": ("Switzerland", "Asphalt / Cobbles", "Hard"),
    "MAP7": ("The Tunnel", "Asphalt", "Hard"),
}

LIST_RECORD = {0: 64, 1: 64, 2: 12, 3: 28}


def gfx_dir(datdir, track, night=False, colours=1, hi=True):
    return os.path.join(datdir, "GFX", "%s%s%d%d" % (track, "H" if hi else "L", 1 if night else 0, colours))


def has_night(datdir, track):
    return os.path.isdir(gfx_dir(datdir, track, night=True))


# Both night archives are absent for these layouts in the measured edition.
# A partial pair is always an error, even on a normally day-only circuit.
OPTIONAL_ARCHIVES = {"MAP5H11.DAT", "MAP7H11.DAT"}


def optional_night_absent(datdir, track):
    return track + "H11.DAT" in OPTIONAL_ARCHIVES and not any(
        os.path.exists(gfx_dir(datdir, track, True, i)) for i in (1, 2))


def parse_mmp(buf):
    """Returns (instances (lists 0 and 1, scrmap.Instance), centre points [(heading, x, z)],
    walls [(angle, x0, z0, x1, z1, x2, z2)])."""
    inst, centre, walls = [], [], []
    seen = set()
    rows = struct.unpack_from("<256i", buf, 0)
    for r, roff in enumerate(rows):
        if roff == -1:
            continue
        cells = struct.unpack_from("<256i", buf, roff)
        for c, coff in enumerate(cells):
            if coff == -1:
                continue
            ptrs = struct.unpack_from("<5i", buf, coff)
            counts = struct.unpack_from("<5i", buf, coff + 20)
            for li, size in LIST_RECORD.items():
                for k in range(counts[li]):
                    p = ptrs[li] + k * size
                    if p in seen or p + size > len(buf):
                        continue
                    seen.add(p)
                    if li < 2:
                        raw = struct.unpack_from("<16i", buf, p)
                        inst.append(scrmap.Instance(raw[0], raw[2], raw[3], raw[4], raw[6], raw, li, (r, c)))
                    elif li == 2:
                        a, x, z = struct.unpack_from("<f2i", buf, p)
                        centre.append((a, x, z))
                    else:
                        walls.append(struct.unpack_from("<f6i", buf, p))
    return inst, centre, walls


def load_track(datdir, track, night=False):
    """(objects, instances) like scrtrack.load_track: road (raw[1] = 1) and scenery
    (raw[1] = 0) placements with raw[8] = -1, exact duplicates dropped."""
    gfx = gfx_dir(datdir, track, night)
    objects = s2_3d.parse_unr(open(os.path.join(gfx, track + ".UNR"), "rb").read())
    raw_inst, _, _ = parse_mmp(open(os.path.join(gfx, track + ".MMP"), "rb").read())
    inst, seen = [], set()
    for i in raw_inst:
        if not (0 <= i.obj < len(objects)) or i.raw[8] != -1 or i.raw[1] not in (0, 1):
            continue
        key = (i.obj, i.x, i.y, i.z, i.angle)
        if key in seen:
            continue
        seen.add(key)
        inst.append(i)
    return objects, inst


VERGE_KINDS = ("erba", "fango", "fiume", "cliff border", "rock border")   # grass, mud, river, borders


def road_kinds(datdir, track):
    """{kind id: (name, slick grip)} from MAPnDAT.DTR's TRACK_DATA ROAD KINDS (a comment line
    with the name, then 'd<id> f<slick> f<rain> f<snow> ...'). Names are Italian / English:
    Asfalto, Erba (grass), Terra (dirt), Fango (mud), Ponte (bridge), Fiume (river), Sabbia
    (sand), Citta' (town), galleria (tunnel), ombra (shade), Neve (snow), Cobble, Tunnel..."""
    path = os.path.join(datdir, "DATA", track, track + "DAT.DTR")
    lines = open(path, "r", encoding="latin-1").read().splitlines()
    out, name, on = {}, None, False
    for ln in lines:
        t = ln.strip()
        if "ROAD KINDS" in t:
            on = True
            continue
        if not on:
            continue
        if t.startswith("END_LIST"):
            break
        if t.startswith("*"):
            if not t.startswith("*-") and "id" not in t:
                name = t.lstrip("* ").strip()
            continue
        tok = t.split()
        if len(tok) >= 2 and tok[0].startswith("d") and tok[1].startswith("f"):
            kid = int(tok[0][1:])
            if kid >= 0:
                out[kid] = (name or "?", float(tok[1][1:]))
    return out


NEVER_ROAD = ("erba", "cliff border", "rock border")   # grass and borders: verges even under the line


def drivable_kinds(datdir, track):
    """Road kinds that make the carriageway (not verges: grass, mud, river, cliff / rock border)."""
    return {k for k, (name, _) in road_kinds(datdir, track).items()
            if not any(name.lower().startswith(v) for v in VERGE_KINDS)}


def never_road_kinds(datdir, track):
    """Kinds that never count as carriageway, even where the road centre runs over them (grass,
    cliff / rock border); mud and river do there (MAP2's mud section, its ford)."""
    return {k for k, (name, _) in road_kinds(datdir, track).items()
            if any(name.lower().startswith(v) for v in NEVER_ROAD)}


def object_names(objects):
    return [(o.lods[0][0].name if o.lods and o.lods[0] else "") for o in objects]


def main():
    cmd, datdir = sys.argv[1], sys.argv[2]
    if cmd == "list":
        for t, (name, terrain, diff) in TRACKS.items():
            objs, inst = load_track(datdir, t)
            road = sum(1 for i in inst if i.raw[1] == 1)
            xs = [i.x for i in inst]
            zs = [i.z for i in inst]
            print("%s %-12s %-26s %-6s night=%s objects %4d placements %5d (road %4d) extent %.0f x %.0f m" % (
                t, name, terrain, diff, "yes" if has_night(datdir, t) else "no ", len(objs), len(inst), road,
                (max(xs) - min(xs)) / UNITS_PER_METRE, (max(zs) - min(zs)) / UNITS_PER_METRE))
    elif cmd == "check":
        track = sys.argv[3]
        objects, inst = load_track(datdir, track, "--night" in sys.argv)
        print("%s: %d objects, %d placements" % (track, len(objects), len(inst)))
        for units in (2048, 4096):
            for sign in (1, -1):
                print("  angle units %d sign %+d: %d shared vertex positions" % (
                    units, sign, scrtrack.coincidence(objects, inst, units, sign)))
        kinds = defaultdict(int)
        for i in inst:
            if i.raw[1] == 1:
                kinds[i.raw[15]] += 1
        print("  road kinds (word 15):", dict(sorted(kinds.items())))


if __name__ == "__main__":
    main()
