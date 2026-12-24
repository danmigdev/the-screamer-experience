r"""Writes the local data sidecar of the classic S1 driving model (--driving classic).

    python -I tools\s1_drive_data.py --extract DIR --track MAP1 --out FILE.json

DIR is the folder the user's original S1 archives were extracted to (GEN\CARS.DTR,
MAP1\MAP1.MRK, MAP1I\MAP1.MRK, ...). The sidecar holds, in SI units, the per-car values and the
track's slide-factor zones that the classic model reads at run time. It is derived from the
user's own files: it stays local (never committed, never published), like every other generated
asset. The engine refuses a sidecar of another format or version.

Car records (list CARS_DATA of GEN\CARS.DTR, in file order): a header line with the car model
name (s token, AUTO0n) and the livery, then six values (top-speed parameter in world units per
second, redline rpm, grip, engine pull, gearbox mode 1 automatic / 0 manual, number of gears),
then six gear ratios. World units are 1/256 m.

Track markers (MAPn.MRK, little endian): a uint32 count, then count records of 32 bytes:
int32 radius (units), int32 zone kind (1 = tunnel), float32 pace, float32 slide factor
k, int32 flags, int32 x, y, z (units). Engine metres = units / 256 on the same x and
z axes.

Version 2 adds the contact world of the track (S1 specification 6.6, 6.8, 6.10; feel
specification 6.5), read with the project's own track parsers (tools/scrtrack.py, scr3d.py,
scrmap.py, scrspl.py):
  road   the drivable area: in plan view, every face of every road block placed on the track
         (MAPnH\MAPn.UNR objects placed by MAPnH\MAPn.MMP records flagged as road pieces), as a
         polygon in metres with a rough flag (the block's name has "e" as its 4th character:
         rough ground, grass) and its corners' heights (y, m, the engine's axis: the wheels rest
         on these faces). Faces without plan area (vertical) are left out.
  walls  the wall segments of the track layout (MAPnH\MAPn.MMP: each grid cell's fourth list,
         28-byte records: float32 angle, int32 middle x, z, int32 end x1, z1, x2, z2, units),
         joined end to end into polylines in metres. Each segment carries the side the road lies
         on (+1 left of the segment's direction, -1 right), measured on the drivable area (the
         side the road reaches further from the segment's middle; if neither, the side of the
         nearest road-direction point, the cell's third list: 12-byte records float32 angle,
         int32 x, z); "left" is the sign of dx * pz - dz * px for a direction (dx, dz) and an
         offset (px, pz) on the x and z axes. (The obstacle spline MAPnOST.SPL places props, not
         walls: it is not read.)
  checks the geometric validation (validate()): the engine's racing line (the first of
         MAPnOPP.SPL) inside the drivable area along the whole lap (the opponents' lines are
         reported), the room beside it, cracks across the road, the wall lines.
Reversed tracks (MAPnI) use the geometry and walls of MAPn and their own markers and racing lines.

Version 3 adds what the race needs beyond the contact world:
  cars[].wheels  the car model's wheel anchors (MAPnH\AUTOnn.3DX, the four tyre parts: parts with
         flag 1 placed off the centre line; the model's forward is -z and its +x the car's left):
         front and rear axle along the engine's +Z (m) and the half track (m). The corner probes,
         the rough-ground wheels and the wheel heights of the classic model sit there [6.10, 6.8].
  zones[].checkpoint  the marker's flag 2: the line (marker 0) and the checkpoints that refill the
         checkpoint clock.
  checkpoint_bonus_s  the seconds the clock gets at the line and at a checkpoint (TRACK_DATA's
         bonus_time in MAPn\MAPnA..E.DTR, one per difficulty file A..E, in that order).
  directions  the road-direction points of the layout (the cell's third list, MAPnH\MAPn.MMP), as
         x, z (m) and the direction of travel as an engine yaw (rad, forward (sin yaw, cos yaw);
         the file's angle a has forward (sin a, -cos a): yaw = pi - a; on a reversed track MAPnI
         + pi): the track direction of the crash test [6.10].
The engine refuses a version 1 or 2 sidecar: regenerate it.

Version 4 adds what the difficulty files say about the opponents (S1-072 increment 3b):
  opponents  per difficulty file A..E (MAPn\MAPnA..E.DTR, in that order), the mean over the rows of its OPPONENTS
         list (max_spd accel brakes skill sband) of max_spd (m/s) and accel (m/s2), with the number of rows: the race
         takes the opponents' pace of the chosen file relative to file B's (NORMAL). The engine still reads version 3
         (no opponents: every difficulty races at NORMAL's pace).

Version 5 keeps the version 4 means and adds the individual inputs for the rival controller.
  opponents[].drivers  all OPPONENTS rows in file order. Speed and skill use m/s, acceleration
         and braking use m/s². The final coefficient (sband) is unscaled.
  zones[].pace  the marker's pace multiplier, independent of the slide factor.
"""

import argparse
import hashlib
import json
import math
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # the project's own track parsers (python -I)
import scr3d  # noqa: E402
import scrspl  # noqa: E402
import scrtrack  # noqa: E402

FORMAT = "tse-s1-drive-data"
VERSION = 5
# Contact world (version 2).
ROUGH_LETTER = "e"           # a road block whose name has this 4th character is rough ground [6.8]
MMP_WALL = struct.Struct("<f6i")  # angle, middle x z, ends x1 z1 x2 z2 (units)
MMP_DIR = struct.Struct("<f2i")   # angle, x z (units)
MIN_FACE_AREA_M2 = 1e-4      # faces with less plan area (vertical, degenerate) are not drivable
GRID_M = 8.0                 # validation: bucket size of the area (m)
NUDGE_UNITS = 10             # on-road test: retried at +10, +20, +30 units in x and z [feel 6.5]
NUDGE_TRIES = 3
SIDE_REACH_M = 40.0          # how far the road side of a wall segment and the room beside a line are measured
SIDE_STEP_M = 0.25
CRACK_M = 1.0                # off-road gap narrower than this with road on both sides: a crack
UNITS_PER_METRE = 256.0
MAX_GEARS = 6
MAX_MARKERS = 4096
MARKER = struct.Struct("<iiffiiii")
TRACK_NAME = re.compile(r"^MAP([1-6])(I?)$")
# Version 3.
TYRE_FLAG = 0x1              # a car model's tyre part (scr3d mesh flags)
BEND_FLAG = 0x4              # approach announcement for the local driver
CHECKPOINT_FLAG = 0x2        # a marker that refills the checkpoint clock (marker 0: the line)
DIFFICULTY_FILES = "ABCDE"   # MAPnA..E.DTR, one per difficulty
MAX_DRIVERS = 64
# File order, SI output keys, units per output unit and the native reader's accepted ranges.
DRIVER_FIELDS = (
    ("max_spd", "max_speed_mps", UNITS_PER_METRE, 0.1, 500.0),
    ("accel", "accel_mps2", UNITS_PER_METRE, 0.01, 200.0),
    ("brakes", "brake_mps2", UNITS_PER_METRE, 0.01, 200.0),
    ("skill", "skill_mps", UNITS_PER_METRE, 0.0, 500.0),
    ("sband", "sband", 1.0, 0.0, 1.0),
)


class DriveDataError(Exception):
    """Missing or malformed input."""


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_bytes(path, what):
    if not os.path.isfile(path):
        raise DriveDataError(f"{what} not found: {path}")
    with open(path, "rb") as f:
        return f.read()


# ---- CARS_DATA ------------------------------------------------------------------------------

def _token(text, where):
    kind, value = text[:1], text[1:]
    try:
        if kind == "s":
            return value
        if kind == "d":
            return int(value)
        if kind == "f":
            return float(value)
        if kind == "x":
            return int(value, 16)
    except ValueError:
        pass
    raise DriveDataError(f"{where}: unreadable value '{text}'")


def _value_lines(text, path, name="CARS_DATA"):
    """(line number, [values]) of a list of a .DTR text (CARS_DATA by default), comments removed."""
    lines, inside, found = [], False, False
    for number, raw in enumerate(text.splitlines(), 1):
        body = raw.split("*", 1)[0].strip()
        if not body:
            continue
        if not inside:
            if body.split()[0] == name:
                inside = found = True
            continue
        if body.startswith("END_LIST"):
            inside = False
            break
        lines.append((number, [_token(t, f"{path} line {number}") for t in body.split()]))
    if not found:
        raise DriveDataError(f"{path}: no {name} list")
    if inside:
        raise DriveDataError(f"{path}: {name} has no END_LIST")
    return lines


def _number(value, where, name, positive=True):
    if isinstance(value, str) or value is None or not math.isfinite(float(value)):
        raise DriveDataError(f"{where}: {name} is not a number")
    if positive and float(value) <= 0.0:
        raise DriveDataError(f"{where}: {name} must be positive (got {value})")
    return float(value)


def parse_cars(text, path="CARS.DTR"):
    lines = _value_lines(text, path)
    cars, i = [], 0
    while i < len(lines):
        number, head = lines[i]
        where = f"{path} line {number}"
        if not head or not isinstance(head[0], str):
            raise DriveDataError(f"{where}: expected a car model name")
        m = re.match(r"^AUTO(\d+)$", head[0], re.IGNORECASE)
        if not m:
            raise DriveDataError(f"{where}: car model '{head[0]}' is not AUTOnn")
        if i + 2 >= len(lines):
            raise DriveDataError(f"{where}: incomplete car record")
        values, ratios = lines[i + 1][1], lines[i + 2][1]
        if len(values) < 6 or len(ratios) < MAX_GEARS:
            raise DriveDataError(f"{path} line {lines[i + 1][0]}: car record needs 6 values and {MAX_GEARS} ratios")
        vmax = _number(values[0], where, "top speed")
        redline = _number(values[1], where, "redline")
        grip = _number(values[2], where, "grip")
        pull = _number(values[3], where, "engine pull")
        mode, gears = values[4], values[5]
        if not isinstance(mode, int) or mode not in (0, 1):
            raise DriveDataError(f"{where}: gearbox mode must be 0 or 1 (got {mode})")
        if not isinstance(gears, int) or not 1 <= gears <= MAX_GEARS:
            raise DriveDataError(f"{where}: number of gears must be 1..{MAX_GEARS} (got {gears})")
        ratio_values = [_number(r, where, f"ratio {k + 1}") for k, r in enumerate(ratios[:gears])]
        cars.append({
            "index": len(cars),
            "model": int(m.group(1)),
            "automatic": mode == 1,
            "vmax_mps": vmax / UNITS_PER_METRE,
            "redline_rpm": redline,
            "grip": grip,
            "pull": pull,
            "gears": gears,
            "ratios": ratio_values,
        })
        i += 3
    if not cars:
        raise DriveDataError(f"{path}: CARS_DATA has no car records")
    return cars


# ---- Version 3: wheel anchors, checkpoint clock -------------------------------------------------

def car_wheels(data, path="AUTO00.3DX"):
    """The wheel anchors of a car model (.3DX): the four tyre parts (flag 1) placed off the centre
    line; the model's forward is -z, its +x the car's left. Returns front and rear axle along the
    engine's +Z and the half track, in metres."""
    try:
        model = scr3d.parse_object(data)
    except (struct.error, ValueError, IndexError, scr3d.FormatError) as e:
        raise DriveDataError(f"{path}: unreadable car model ({e})") from e
    tyres = [m.position for m in (model.lods[0] if model.lods else []) if m.flags & TYRE_FLAG and m.position[0] != 0]
    front = [p for p in tyres if p[2] < 0]
    rear = [p for p in tyres if p[2] > 0]
    if len(front) != 2 or len(rear) != 2 or len(tyres) != 4:
        raise DriveDataError(f"{path}: expected two front and two rear tyres off the centre line "
                             f"(found {len(front)} front, {len(rear)} rear of {len(tyres)})")
    if sorted(p[0] > 0 for p in front) != [False, True] or sorted(p[0] > 0 for p in rear) != [False, True]:
        raise DriveDataError(f"{path}: the tyres of an axle are not one on each side")
    return {
        "front_m": -sum(p[2] for p in front) / 2.0 / UNITS_PER_METRE,
        "rear_m": -sum(p[2] for p in rear) / 2.0 / UNITS_PER_METRE,
        "half_track_m": sum(abs(p[0]) for p in tyres) / 4.0 / UNITS_PER_METRE,
    }


def bonus_time(text, path="MAPnA.DTR"):
    """TRACK_DATA's bonus_time (s): the checkpoint clock's refill (third value of its row)."""
    rows = _value_lines(text, path, "TRACK_DATA")
    if not rows or len(rows[0][1]) < 3:
        raise DriveDataError(f"{path}: TRACK_DATA needs color, camera_hi and bonus_time")
    return _number(rows[0][1][2], f"{path} line {rows[0][0]}", "bonus_time")


def opponents_pace(text, path="MAPnA.DTR"):
    """Keep row order even when speeds coincide. One difficulty can have a smaller grid."""
    rows = _value_lines(text, path, "OPPONENTS")
    if not rows:
        raise DriveDataError(f"{path}: OPPONENTS has no rows")
    if len(rows) > MAX_DRIVERS:
        raise DriveDataError(f"{path}: too many OPPONENTS rows")
    drivers = []
    for number, values in rows:
        where = f"{path} line {number}"
        if len(values) != len(DRIVER_FIELDS):
            raise DriveDataError(f"{where}: an OPPONENTS row needs max_spd, accel, brakes, skill and sband")
        driver = {}
        for value, (name, key, scale, low, high) in zip(values, DRIVER_FIELDS):
            v = _number(value, where, name, positive=low > 0) / scale
            if not low <= v <= high:
                raise DriveDataError(f"{where}: implausible {name}")
            driver[key] = v
        drivers.append(driver)
    return {"rows": len(drivers), "max_speed_mps": sum(d["max_speed_mps"] for d in drivers) / len(drivers),
            "accel_mps2": sum(d["accel_mps2"] for d in drivers) / len(drivers), "drivers": drivers}


def direction_points(dirs, reverse=False):
    """The layout's road-direction points as a flat list x, z (m), engine yaw (rad, -pi..pi); on a
    reversed track (MAPnI) the direction of travel is the other way (+pi)."""
    out = []
    for x, z, angle in dirs:
        yaw = math.remainder(math.pi - float(angle) + (math.pi if reverse else 0.0), 2.0 * math.pi)
        out += [x / UNITS_PER_METRE, z / UNITS_PER_METRE, round(yaw, 6)]
    return out


# ---- Track markers --------------------------------------------------------------------------

def valid_marker_pace(value):
    # Keep unusually fast markers intact. Physical speed limits belong to the controller.
    return type(value) in (int, float) and 1e-6 <= value <= 10.0


def parse_markers(data, path="MAP.MRK"):
    if len(data) < 4:
        raise DriveDataError(f"{path}: too short for a marker count ({len(data)} bytes)")
    (count,) = struct.unpack_from("<I", data, 0)
    if count < 1 or count > MAX_MARKERS:
        raise DriveDataError(f"{path}: implausible marker count {count}")
    if len(data) != 4 + count * MARKER.size:
        raise DriveDataError(f"{path}: {len(data)} bytes, expected {4 + count * MARKER.size} for {count} markers")
    zones = []
    for n in range(count):
        radius, kind, pace, k, flags, x, _y, z = MARKER.unpack_from(data, 4 + n * MARKER.size)
        where = f"{path} marker {n}"
        if radius <= 0:
            raise DriveDataError(f"{where}: radius must be positive (got {radius})")
        if not math.isfinite(k) or k < 0.0 or k > 10.0:
            raise DriveDataError(f"{where}: implausible slide factor {k}")
        if not valid_marker_pace(pace):
            raise DriveDataError(f"{where}: implausible marker pace")
        zones.append({
            "x": x / UNITS_PER_METRE,
            "z": z / UNITS_PER_METRE,
            "radius_m": radius / UNITS_PER_METRE,
            "pace": pace,
            "k": float(k),
            "tunnel": kind == 1,
            "checkpoint": bool(flags & CHECKPOINT_FLAG),
            "bend": bool(flags & BEND_FLAG),
        })
    return zones


# ---- Contact world (version 2) ---------------------------------------------------------------

def is_rough(name):
    """Rough ground (grass) [6.8]: the road block's name has "e" as its 4th character."""
    return len(name) >= 4 and name[3].lower() == ROUGH_LETTER


def _plan_area(points):
    return 0.5 * sum(points[i][0] * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * points[i][1]
                     for i in range(len(points)))


def road_polygons(objects, instances):
    """The drivable area: every face of every placed road block (placement flag raw[1] = 1: the
    road list and the few road records tools/scrtrack.py finds beside it) in plan view, metres,
    with the block's rough flag. objects/instances as scrtrack.load_track returns them (scr3d
    objects, scrmap instances)."""
    polygons = []
    for inst in instances:
        if inst.raw[1] != 1 or not (0 <= inst.obj < len(objects)) or not objects[inst.obj].lods[0]:
            continue
        mesh = objects[inst.obj].lods[0][0]
        rough = is_rough(mesh.name)
        world = [scrtrack.transform(v, inst) for v in mesh.vertices]
        for face in mesh.faces:
            pts, ys = [], []
            for k in face.indices:
                q = (round(world[k][0] / UNITS_PER_METRE, 6), round(world[k][2] / UNITS_PER_METRE, 6))
                if not pts or q != pts[-1]:
                    pts.append(q)
                    ys.append(round(world[k][1] / UNITS_PER_METRE, 6))
            if len(pts) > 1 and pts[0] == pts[-1]:
                pts.pop()
                ys.pop()
            if len(pts) < 3 or abs(_plan_area(pts)) < MIN_FACE_AREA_M2:
                continue
            polygons.append({"rough": rough, "points": pts, "y": ys})
    if not polygons:
        raise DriveDataError("the track has no road blocks with plan area")
    return polygons


def layout_lists(data, path="MAP.MMP"):
    """The wall segments and road-direction points of a track layout (.MMP): each grid cell's
    fourth and third lists (the cell's five list offsets, then five counts; tools/scrmap.py).
    Returns ([(x1, z1, x2, z2, angle)], [(x, z, angle)]) in units, duplicates dropped."""
    def i32s(fmt, at):
        if at < 0 or at + struct.calcsize(fmt) > len(data):
            raise DriveDataError(f"{path}: offset {at} outside the file")
        return struct.unpack_from(fmt, data, at)
    walls, dirs, seen = [], [], set()
    for row in i32s("<256i", 0):
        if row <= 0:
            continue
        for cell in i32s("<256i", row):
            if cell <= 0:
                continue
            offsets, counts = i32s("<5i", cell), i32s("<5i", cell + 20)
            for k in range(counts[3]):
                angle, _x, _z, x1, z1, x2, z2 = i32s(MMP_WALL.format, offsets[3] + MMP_WALL.size * k)
                key = (x1, z1, x2, z2)
                if key not in seen and (x1, z1) != (x2, z2):
                    seen.add(key)
                    walls.append((x1, z1, x2, z2, angle))
            for k in range(counts[2]):
                angle, x, z = i32s(MMP_DIR.format, offsets[2] + MMP_DIR.size * k)
                dirs.append((x, z, angle))
    return walls, dirs


def wall_polylines(segments):
    """The wall segments joined where exactly two of them share an end (the file has them both
    ways round) into polylines, metres; a closed loop ends on its first point."""
    at = {}
    for i, (x1, z1, x2, z2, _a) in enumerate(segments):
        at.setdefault((x1, z1), []).append(i)
        at.setdefault((x2, z2), []).append(i)

    def other(i, end):
        x1, z1, x2, z2, _a = segments[i]
        return (x2, z2) if end == (x1, z1) else (x1, z1)

    used, lines = set(), []
    # Open chains from their free ends first, then the closed loops.
    free = [i for i, s in enumerate(segments) if len(at[(s[0], s[1])]) != 2 or len(at[(s[2], s[3])]) != 2]
    for first in free + list(range(len(segments))):
        if first in used:
            continue
        x1, z1, x2, z2, _a = segments[first]
        start = (x1, z1) if len(at[(x1, z1)]) != 2 else (x2, z2)
        pts, i, end = [start], first, start
        while True:
            used.add(i)
            end = other(i, end)
            pts.append(end)
            nxt = [j for j in at[end] if j not in used]
            if len(at[end]) != 2 or not nxt:
                break
            i = nxt[0]
        lines.append([(round(x / UNITS_PER_METRE, 6), round(z / UNITS_PER_METRE, 6)) for x, z in pts])
    return lines


class Area:
    """Point-in-road test on the polygons (bucketed): the surface at a point, with the original's
    retries at +10, +20, +30 units in x and z when the point is on no polygon [feel 6.5]. A smooth
    polygon wins over a rough one where both contain the point."""

    def __init__(self, polygons):
        self.polygons = polygons
        self.cells = {}
        for i, p in enumerate(polygons):
            xs, zs = [q[0] for q in p["points"]], [q[1] for q in p["points"]]
            for gx in range(int(math.floor(min(xs) / GRID_M)), int(math.floor(max(xs) / GRID_M)) + 1):
                for gz in range(int(math.floor(min(zs) / GRID_M)), int(math.floor(max(zs) / GRID_M)) + 1):
                    self.cells.setdefault((gx, gz), []).append(i)

    @staticmethod
    def _inside(points, x, z):
        c = False
        n = len(points)
        for j in range(n):
            x1, z1 = points[j]
            x2, z2 = points[(j + 1) % n]
            if (z1 > z) != (z2 > z) and x < x1 + (z - z1) * (x2 - x1) / (z2 - z1):
                c = not c
        return c

    def _surface_once(self, x, z):
        found = None
        for i in self.cells.get((int(math.floor(x / GRID_M)), int(math.floor(z / GRID_M))), ()):
            p = self.polygons[i]
            if self._inside(p["points"], x, z):
                if not p["rough"]:
                    return "road"
                found = "rough"
        return found

    def surface(self, x, z):
        """'road', 'rough' or None (off the road)."""
        for k in range(NUDGE_TRIES + 1):
            s = self._surface_once(x + k * NUDGE_UNITS / UNITS_PER_METRE, z + k * NUDGE_UNITS / UNITS_PER_METRE)
            if s:
                return s
        return None

    def run(self, x, z, nx, nz):
        """How far the road continues from (x, z) along (nx, nz) (m, up to SIDE_REACH_M), and whether
        road resumes within CRACK_M after the first gap (a crack)."""
        steps = int(SIDE_REACH_M / SIDE_STEP_M)
        for i in range(1, steps + 1):
            d = i * SIDE_STEP_M
            if not self.surface(x + nx * d, z + nz * d):
                crack = any(self.surface(x + nx * (d + j * SIDE_STEP_M), z + nz * (d + j * SIDE_STEP_M))
                            for j in range(1, int(CRACK_M / SIDE_STEP_M) + 1))
                return d - SIDE_STEP_M, crack
        return SIDE_REACH_M, False


def road_sides(area, lines, dirs=()):
    """Per wall segment: the side the road lies on (+1 left of the direction, -1 right), from how
    far the road reaches on each side of the segment's midpoint; where that is equal, the side of
    the nearest road-direction point (dirs, metres); 0 if neither decides."""
    sides, undecided = [], 0
    for line in lines:
        out = []
        for (ax, az), (bx, bz) in zip(line, line[1:]):
            length = math.hypot(bx - ax, bz - az)
            mx, mz = 0.5 * (ax + bx), 0.5 * (az + bz)
            lx, lz = -(bz - az) / length, (bx - ax) / length  # left normal: dx * lz - dz * lx = length > 0
            left, _ = area.run(mx, mz, lx, lz)
            right, _ = area.run(mx, mz, -lx, -lz)
            side = 1 if left > right else (-1 if right > left else 0)
            if side == 0 and dirs:
                undecided += 1
                px, pz = min(dirs, key=lambda d: (d[0] - mx) ** 2 + (d[1] - mz) ** 2)
                across = (px - mx) * lx + (pz - mz) * lz
                side = 1 if across > 0 else (-1 if across < 0 else 0)
            out.append(side)
        sides.append(out)
    return sides, undecided


def racing_lines(splines):
    """The racing lines (opponent splines) sampled about every metre, metres."""
    out = []
    for s in splines:
        if len(s.points) < 3:
            continue
        nodes = scrspl.linked_order(s)
        longest = max(math.dist((a.p[0], a.p[2]), (b.p[0], b.p[2])) for a, b in zip(nodes, nodes[1:] + nodes[:1]))
        dense = scrspl.sample(s, steps=max(32, int(longest / (UNITS_PER_METRE * 0.5))))
        pts, acc = [dense[0]], 0.0
        for a, b in zip(dense, dense[1:] + dense[:1]):
            acc += math.dist((a[0], a[2]), (b[0], b[2]))
            if acc >= UNITS_PER_METRE:
                pts.append(b)
                acc = 0.0
        out.append([(x / UNITS_PER_METRE, z / UNITS_PER_METRE) for x, _, z in pts])
    return out


def validate(polygons, walls, lines):
    """Geometric checks of the contact world: every racing line inside the drivable area, the room
    beside the first one and the cracks across the road along it, the wall lines' road sides."""
    area = Area(polygons)
    report = {"polygons": len(polygons), "rough_polygons": sum(p["rough"] for p in polygons),
              "area_m2": round(sum(abs(_plan_area(p["points"])) for p in polygons), 1),
              "rough_area_m2": round(sum(abs(_plan_area(p["points"])) for p in polygons if p["rough"]), 1)}
    checks = []
    for n, line in enumerate(lines):
        off = [i for i, (x, z) in enumerate(line) if not area.surface(x, z)]
        checks.append({"line": n, "samples": len(line), "off_road": len(off), "first_off": off[:5]})
    report["racing_lines"] = checks
    # The engine's racing line (and grid) is the first one; an opponent's line may cut a corner.
    report["racing_lines_inside"] = bool(lines) and checks[0]["off_road"] == 0
    report["opponent_lines_off_road"] = [c["line"] for c in checks[1:] if c["off_road"]]
    if lines:
        line = lines[0]
        rooms, cracks = [], 0
        for i, (x, z) in enumerate(line):
            a, b = line[i - 1], line[(i + 1) % len(line)]
            length = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
            lx, lz = -(b[1] - a[1]) / length, (b[0] - a[0]) / length
            left, crack_l = area.run(x, z, lx, lz)
            right, crack_r = area.run(x, z, -lx, -lz)
            rooms.append((left, right))
            cracks += crack_l + crack_r
        report["line0_room_m"] = {"left_min": min(r[0] for r in rooms), "right_min": min(r[1] for r in rooms),
                                  "width_min": min(r[0] + r[1] for r in rooms),
                                  "width_max": max(r[0] + r[1] for r in rooms)}
        report["line0_cracks"] = cracks
    # Wall lines: how far each segment's middle is from the road on its road side (0 = at the edge).
    gaps = []
    for line, sides in zip(walls["lines"], walls["road_side"]):
        for ((ax, az), (bx, bz)), side in zip(zip(line, line[1:]), sides):
            length = math.hypot(bx - ax, bz - az)
            mx, mz = 0.5 * (ax + bx), 0.5 * (az + bz)
            nx, nz = -(bz - az) / length * side, (bx - ax) / length * side
            if side == 0:
                continue
            d = 0.0
            while d < SIDE_REACH_M and not area.surface(mx + nx * d, mz + nz * d):
                d += SIDE_STEP_M
            gaps.append(d)
    report["walls"] = {"lines": len(walls["lines"]), "segments": sum(len(s) for s in walls["road_side"]),
                       "closed_lines": sum(1 for line in walls["lines"] if len(line) > 2 and line[0] == line[-1]),
                       "length_m": round(sum(math.dist(a, b) for line in walls["lines"] for a, b in zip(line, line[1:])), 1),
                       "segments_without_road_side": sum(s == 0 for sides in walls["road_side"] for s in sides),
                       "road_side_from_direction_points": walls.get("undecided", 0),
                       "road_from_wall_middle_m": {"max": max(gaps, default=None),
                                                   "over_1m": sum(g > 1.0 for g in gaps)}}
    return report


def contact_world(extract, track):
    """The drivable area, the wall lines and the validation of a track, with the files read."""
    m = TRACK_NAME.match(track.upper())
    if not m:
        raise DriveDataError(f"track must be MAP1..MAP6 or MAP1I..MAP6I (got '{track}')")
    base, folder = f"MAP{m.group(1)}", track.upper()
    unr = os.path.join(extract, base + "H", base + ".UNR")
    mmp = os.path.join(extract, base + "H", base + ".MMP")
    opp = os.path.join(extract, folder, base + "OPP.SPL")
    for path, what in ((unr, "road blocks"), (mmp, "track layout"), (opp, "racing lines")):
        if not os.path.isfile(path):
            raise DriveDataError(f"{what} not found: {path}")
    try:
        objects, instances = scrtrack.load_track(extract, base)
        segments, dirs = layout_lists(read_bytes(mmp, "track layout"), mmp)
        lines = racing_lines(scrspl.parse(read_bytes(opp, "racing lines")))
    except (struct.error, ValueError, IndexError) as e:
        raise DriveDataError(f"{base}: unreadable track data ({e})") from e
    if not segments:
        raise DriveDataError(f"{mmp}: no wall segments")
    polygons = road_polygons(objects, instances)
    area = Area(polygons)
    walls = wall_polylines(segments)
    sides, undecided = road_sides(area, walls, [(x / UNITS_PER_METRE, z / UNITS_PER_METRE) for x, z, _ in dirs])
    world = {"lines": walls, "road_side": sides, "undecided": undecided}
    checks = validate(polygons, world, lines)
    sources = [(f"{base}H/{base}.UNR", unr), (f"{base}H/{base}.MMP", mmp), (f"{folder}/{base}OPP.SPL", opp)]
    if not dirs:
        raise DriveDataError(f"{mmp}: no road-direction points")
    world["directions"] = direction_points(dirs, reverse=bool(m.group(2)))
    return polygons, world, checks, sources


# ---- Sidecar --------------------------------------------------------------------------------

def track_paths(extract, track):
    m = TRACK_NAME.match(track.upper())
    if not m:
        raise DriveDataError(f"track must be MAP1..MAP6 or MAP1I..MAP6I (got '{track}')")
    folder = track.upper()
    return os.path.join(extract, folder, f"MAP{m.group(1)}.MRK"), f"{folder}/MAP{m.group(1)}.MRK"


def build(extract, track):
    if not os.path.isdir(extract):
        raise DriveDataError(f"extract folder not found: {extract}")
    cars_path = os.path.join(extract, "GEN", "CARS.DTR")
    mrk_path, mrk_name = track_paths(extract, track)
    cars = parse_cars(read_bytes(cars_path, "car list").decode("latin-1"), cars_path)
    zones = parse_markers(read_bytes(mrk_path, "track markers"), mrk_path)
    polygons, walls, checks, files = contact_world(extract, track)
    if not checks["racing_lines_inside"]:
        raise DriveDataError(f"{track.upper()}: the racing line leaves the drivable area ({checks['racing_lines'][0]})")
    # Version 3: each car model's wheel anchors (the track's own copies of the models), the
    # checkpoint clock's refill per difficulty file.
    base, folder = os.path.basename(mrk_path)[:-4], track.upper()
    anchors = {}
    for model in sorted({c["model"] for c in cars}):
        name = f"{base}H/AUTO{model:02d}.3DX"
        path = os.path.join(extract, base + "H", f"AUTO{model:02d}.3DX")
        anchors[model] = car_wheels(read_bytes(path, f"car model AUTO{model:02d}"), path)
        files.append((name, path))
    for car in cars:
        car["wheels"] = anchors[car["model"]]
    bonus, opponents = [], []
    for letter in DIFFICULTY_FILES:
        path = os.path.join(extract, folder, f"{base}{letter}.DTR")
        text = read_bytes(path, f"track data {letter}").decode("latin-1")
        bonus.append(bonus_time(text, path))
        opponents.append(opponents_pace(text, path))
        files.append((f"{folder}/{base}{letter}.DTR", path))
    return {
        "format": FORMAT,
        "version": VERSION,
        "track": track.upper(),
        "units": "SI: metres, m/s, rpm; x and z on the engine's axes",
        "sources": [
            {"file": "GEN/CARS.DTR", "sha256": sha256(cars_path)},
            {"file": mrk_name, "sha256": sha256(mrk_path)},
        ] + [{"file": name, "sha256": sha256(path)} for name, path in files],
        "cars": cars,
        "zones": zones,
        "checks": checks,
        "road": {"polygons": [{"rough": p["rough"], "points": [c for q in p["points"] for c in q], "y": p["y"]}
                              for p in polygons]},
        "walls": [{"points": [c for q in line for c in q], "road_side": side}
                  for line, side in zip(walls["lines"], walls["road_side"])],
        "checkpoint_bonus_s": bonus,
        "opponents": opponents,
        "directions": walls["directions"],
    }


def write(data, out):
    folder = os.path.dirname(os.path.abspath(out))
    if not os.path.isdir(folder):
        raise DriveDataError(f"output folder not found: {folder}")
    # One polygon and one wall line per line of text; the rest indented.
    bulk = [key for key in ("road", "walls", "directions") if key in data]
    text = json.dumps({key: value for key, value in data.items() if key not in bulk}, indent=1)[:-2]
    if "road" in data:
        text += ',\n "road": {"polygons": [\n  ' + ",\n  ".join(
            json.dumps(p, separators=(",", ":")) for p in data["road"]["polygons"]) + "\n ]}"
    if "walls" in data:
        text += ',\n "walls": [' + "".join(
            "\n  " + json.dumps(w, separators=(",", ":")) + ("," if i + 1 < len(data["walls"]) else "")
            for i, w in enumerate(data["walls"])) + "\n ]"
    if "directions" in data:
        text += ',\n "directions": ' + json.dumps(data["directions"], separators=(",", ":"))
    text += "\n}\n"
    json.loads(text)  # well formed
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write the classic S1 driving model's local data sidecar.")
    ap.add_argument("--extract", required=True, help="folder of the extracted original S1 files")
    ap.add_argument("--track", required=True, help="MAP1..MAP6 or MAP1I..MAP6I")
    ap.add_argument("--out", required=True, help="sidecar JSON to write")
    args = ap.parse_args(argv)
    try:
        data = build(args.extract, args.track)
        write(data, args.out)
    except DriveDataError as e:
        print(f"s1_drive_data: error: {e}", file=sys.stderr)
        return 2
    c = data["checks"]
    print(f"s1_drive_data: {len(data['cars'])} car records, {len(data['zones'])} zones, {c['polygons']} road polygons "
          f"({c['rough_polygons']} rough), {c['walls']['lines']} wall lines ({c['walls']['segments']} segments); "
          f"racing lines inside: {c['racing_lines_inside']}; {len(data['directions']) // 3} road-direction points, "
          f"checkpoint bonus {data['checkpoint_bonus_s']} s (A..E), the opponents of {len(data['opponents'])} difficulty "
          f"files -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
