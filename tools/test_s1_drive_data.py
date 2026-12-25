"""Tests of tools/s1_drive_data.py on synthetic inputs (no original files are read): car records,
markers, (version 2) the contact world from small synthetic road blocks (.UNR), a track layout
(.MMP: placements, road-direction points, wall segments) and racing lines (.SPL), and (version 3)
car models with tyre parts (.3DX) and track data lists (.DTR), all written here in the documented
layouts with invented values."""

import hashlib
import io
import json
import math
import os
import struct
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import s1_drive_data as dd  # noqa: E402

# Synthetic car list: invented values in the documented text layout.
CARS = """CARS_DATA
* comment lines and trailing comments are ignored
* 0: test car A
\tsAUTO00\tx0
\tf12800\tf8000\tf1.25\tf900\td1\td3\t* trailing comment
\tf200\tf120\tf70\tf1\tf1\tf1
* 1: test car A, manual
\tsAUTO00\tx8000
\tf12800\tf8000\tf1.25\tf900\td0\td3
\tf200\tf120\tf70\tf1\tf1\tf1
* 2: test car B, one gear
\tsAUTO01\tx0
\tf25600\tf6000\tf0.5\tf2000\td1\td1
\tf100\tf0\tf0\tf0\tf0\tf0
END_LIST
"""


def markers(records, count=None):
    """MRK bytes from (radius, kind, ai, k, flags, x, y, z) tuples."""
    data = struct.pack("<I", len(records) if count is None else count)
    for r in records:
        data += struct.pack("<iiffiiii", *r)
    return data


ZONES = [(512, 0, 0.5, 0.0, 1, 2560, 0, -5120), (1280, 1, 0.25, 0.75, 0, -256, 64, 768)]

# ---- Synthetic track geometry (world units, 256 per metre) ------------------------------------
# A straight road along +z: four smooth blocks 10 m wide (x -1280..1280) and 20 m long, with a 2 m
# rough strip on the right (x 1280..1792, block name with "e" as 4th letter); walls along both
# outer edges; a racing line down the middle.
BLOCK_HALF_Z = 2560
ROAD = [(-1280, -BLOCK_HALF_Z), (1280, -BLOCK_HALF_Z), (1280, BLOCK_HALF_Z), (-1280, BLOCK_HALF_Z)]
VERGE = [(1280, -BLOCK_HALF_Z), (1792, -BLOCK_HALF_Z), (1792, BLOCK_HALF_Z), (1280, BLOCK_HALF_Z)]
CENTRES = [0, 5120, 10240, 15360]


def unr(objects):
    """A .UNR file of flat one-face objects: [(name, [(x, z), ...])]."""
    blobs = []
    for name, corners in objects:
        head = bytearray(0x324)
        struct.pack_into("<i", head, 0, 4000)
        struct.pack_into("<i", head, 0x10, -1)
        struct.pack_into("<i", head, 0x14, 1)
        struct.pack_into("<i", head, 0x18, 0x324)  # lod0 frame 0: the mesh right after the header
        nverts, nfaces = len(corners), 1
        mesh = bytearray(0x78 + 36 * nfaces)
        voff = 0x324 + len(mesh)
        struct.pack_into("<10i", mesh, 0, 4000, 0, 0, 0, nverts, nfaces, 0, voff, 0, -1)
        mesh[0x68:0x68 + len(name)] = name.encode("latin-1")
        face = struct.pack("<4H", 0, 0, 0, nverts) + struct.pack("<5H", *[6 * i for i in range(nverts)] + [0] * (5 - nverts))
        face += b"\0\0" + struct.pack("<4i", 0, -16384, 0, 0)
        mesh[0x78:0x78 + 36] = face
        verts = b"".join(struct.pack("<3h", x, 0, z) for x, z in corners) + struct.pack("<3h", 32767, 32767, 32767)
        blobs.append(bytes(head) + bytes(mesh) + verts)
    offsets, at = [], 0
    for b in blobs:
        offsets.append(at)
        at += len(b)
    body = b"".join(blobs)
    return struct.pack("<2I", len(body), len(blobs)) + struct.pack("<%dI" % len(blobs), *offsets) + body


def mmp(placements, dirs, walls):
    """A .MMP file with one grid cell: placements [(object, x, z)] (road flag 1), road-direction
    points [(angle, x, z)], wall segments [(angle, x1, z1, x2, z2)]."""
    rows, table, cell = 0, 1024, 2048
    inst = cell + 40
    dir_at = inst + 64 * len(placements)
    wall_at = dir_at + 12 * len(dirs)
    end = wall_at + 28 * len(walls)
    data = bytearray(end + 64 * (len(dirs) + len(walls) + 2))  # room for the layout reader's 64-byte reads
    struct.pack_into("<256i", data, rows, *([table] + [-1] * 255))
    struct.pack_into("<256i", data, table, *([cell] + [-1] * 255))
    struct.pack_into("<5i", data, cell, inst, 0, dir_at, wall_at, 0)
    struct.pack_into("<5i", data, cell + 20, len(placements), 0, len(dirs), len(walls), 0)
    for k, (obj, x, z) in enumerate(placements):
        struct.pack_into("<16i", data, inst + 64 * k, obj, 1, x, 0, z, 0, 0, 0, -1, 0, 0, 0, 0, 0, 0, 0)
    for k, (a, x, z) in enumerate(dirs):
        struct.pack_into("<f2i", data, dir_at + 12 * k, a, x, z)
    for k, (a, x1, z1, x2, z2) in enumerate(walls):
        struct.pack_into("<f6i", data, wall_at + 28 * k, a, (x1 + x2) // 2, (z1 + z2) // 2, x1, z1, x2, z2)
    return bytes(data)


def spl(points):
    """A .SPL file with one spline through [(x, z)], linked in order, handles on the points."""
    data = struct.pack("<2i", len(points), 0)
    for k, (x, z) in enumerate(points):
        data += struct.pack("<14i", 1, x, z, 0, (k + 1) % len(points), x, z, 0, x, z, 0, 0, 0, 0)
    return data


def model3dx(parts):
    """A .3DX car model of one-vertex parts [(name, flags, (x, y, z))], each placed by a position
    record (the part position at +16 of the record)."""
    head = bytearray(0x324)
    struct.pack_into("<i", head, 0, 600)
    struct.pack_into("<i", head, 0x10, -1)
    struct.pack_into("<i", head, 0x14, len(parts))
    meshes, at = b"", len(head)
    for k, (name, flags, pos) in enumerate(parts):
        mesh = bytearray(0x78)
        record_at = at + 0x78
        verts_at = record_at + 28
        struct.pack_into("<10i", mesh, 0, 100, 0, 0, record_at, 1, 0, flags, verts_at, 0, -1)
        mesh[0x68:0x68 + len(name)] = name.encode("latin-1")
        record = struct.pack("<4i3i", 0, 0, 0, 0, *pos)
        verts = struct.pack("<3h", 0, 0, 0) + struct.pack("<3h", 32767, 32767, 32767)
        struct.pack_into("<i", head, 0x18 + 4 * k, at)
        meshes += bytes(mesh) + record + verts
        at += 0x78 + len(record) + len(verts)
    return bytes(head) + meshes


# Synthetic wheel anchors (units): front axle 512 ahead (model z -512), rear 640 behind, half track
# 256 (model 0); model 1 a wider, shorter car. A body part and a centre part (flag 1 at x = 0) are
# not tyres.
TYRES = {0: [("shell", 0x200, (0, 0, 0)), ("centre", 1, (0, 0, 0)), ("wheel1", 1, (256, 90, -512)),
             ("wheel2", 1, (-256, 90, -512)), ("wheel3", 1, (256, 100, 640)), ("wheel4", 0x201, (-256, 100, 640))],
         1: [("wheel1", 1, (320, 90, -384)), ("wheel2", 1, (-320, 90, -384)), ("wheel3", 1, (320, 90, 512)),
             ("wheel4", 1, (-320, 90, 512))]}
BONUS = {"A": 47, "B": 38, "C": 33, "D": 31, "E": 29}
# Synthetic OPPONENTS rows per difficulty file (max_spd accel brakes skill sband; invented values, units/s and units/s2):
# the means of max_spd and accel are A 10240, 768; B 12800, 1024; C 15360, 1536; D 7680, 512; E 17920, 2048.
OPPONENTS = {"A": [(9728, 640), (10752, 896)], "B": [(12288, 1000), (12800, 1024), (13312, 1048)],
             "C": [(15360, 1536)], "D": [(7168, 384), (8192, 640)], "E": [(17920, 2048)] * 4}


def track_data(bonus, opponents=((12800, 1024),)):
    rows = "".join(f"\tf{speed}\tf{accel}\tf3000\tf150\tf0.25\n" for speed, accel in opponents)
    return (f"* synthetic\nTRACK_DATA\n*\tcolor\tcamera_hi\tbonus_time\tcarnage\n\td7\td300\td{bonus}\td20\nEND_LIST\n\n"
            f"OPPONENTS\n*\tmax_spd\taccel\tbrakes\tskill\tsband\n{rows}END_LIST\n")


LEFT_WALL = [(0.0, -1280, -BLOCK_HALF_Z, -1280, 7680), (0.0, -1280, 17920, -1280, 7680)]  # one segment reversed
RIGHT_WALL = [(0.0, 1792, -BLOCK_HALF_Z, 1792, 7680), (0.0, 1792, 7680, 1792, 17920)]
LINE = [(0, -1000), (0, 8000), (0, 16000)]


class Fixture:
    def __init__(self, cars=CARS, mrk=None, folder="MAP3", line=LINE, walls=None, geometry=True, tyres=None,
                 bonus=None, opponents=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.extract = os.path.join(self.root, "extract")
        os.makedirs(os.path.join(self.extract, "GEN"))
        os.makedirs(os.path.join(self.extract, folder))
        os.makedirs(os.path.join(self.extract, "MAP3H"))
        if geometry:
            with open(os.path.join(self.extract, "MAP3H", "MAP3.UNR"), "wb") as f:
                f.write(unr([("qq0road", ROAD), ("qq0edge", VERGE)]))
            placements = [(0, 0, z) for z in CENTRES] + [(1, 0, z) for z in CENTRES]
            with open(os.path.join(self.extract, "MAP3H", "MAP3.MMP"), "wb") as f:
                f.write(mmp(placements, [(0.0, 0, z) for z in CENTRES], LEFT_WALL + RIGHT_WALL if walls is None else walls))
        if line is not None:
            with open(os.path.join(self.extract, folder, "MAP3OPP.SPL"), "wb") as f:
                f.write(spl(line))
        if cars is not None:
            with open(os.path.join(self.extract, "GEN", "CARS.DTR"), "w", encoding="latin-1", newline="\r\n") as f:
                f.write(cars)
        if mrk is not False:
            with open(os.path.join(self.extract, folder, "MAP3.MRK"), "wb") as f:
                f.write(markers(ZONES) if mrk is None else mrk)
        for model, parts in (TYRES if tyres is None else tyres).items():
            with open(os.path.join(self.extract, "MAP3H", f"AUTO{model:02d}.3DX"), "wb") as f:
                f.write(model3dx(parts))
        for letter, seconds in (BONUS if bonus is None else bonus).items():
            with open(os.path.join(self.extract, folder, f"MAP3{letter}.DTR"), "w", encoding="latin-1", newline="\r\n") as f:
                f.write(track_data(seconds, (OPPONENTS if opponents is None else opponents).get(letter, ())))
        self.out = os.path.join(self.root, "drive.json")

    def run(self, track="MAP3"):
        err, out = io.StringIO(), io.StringIO()
        with redirect_stderr(err), redirect_stdout(out):
            code = dd.main(["--extract", self.extract, "--track", track, "--out", self.out])
        return code, err.getvalue()

    def close(self):
        self.tmp.cleanup()


class SidecarTests(unittest.TestCase):
    def test_writes_cars_and_zones_in_si(self):
        f = Fixture()
        try:
            code, err = f.run()
            self.assertEqual(code, 0, err)
            with open(f.out, encoding="utf-8") as stream:
                data = json.load(stream)
            self.assertEqual(data["format"], dd.FORMAT)
            self.assertEqual(data["version"], dd.VERSION)
            self.assertEqual(data["track"], "MAP3")
            self.assertEqual(len(data["cars"]), 3)
            a, manual, b = data["cars"]
            self.assertEqual((a["index"], a["model"], a["automatic"], a["gears"]), (0, 0, True, 3))
            self.assertAlmostEqual(a["vmax_mps"], 50.0)
            self.assertEqual((a["redline_rpm"], a["grip"], a["pull"]), (8000.0, 1.25, 900.0))
            self.assertEqual(a["ratios"], [200.0, 120.0, 70.0])
            self.assertEqual((manual["index"], manual["model"], manual["automatic"]), (1, 0, False))
            self.assertEqual((b["model"], b["gears"], b["ratios"]), (1, 1, [100.0]))
            self.assertAlmostEqual(b["vmax_mps"], 100.0)
            z0, z1 = data["zones"]
            self.assertEqual((z0["pace"], z1["pace"]), (0.5, 0.25))
            self.assertEqual((z0["x"], z0["z"], z0["radius_m"], z0["k"], z0["tunnel"]), (10.0, -20.0, 2.0, 0.0, False))
            self.assertEqual((z1["x"], z1["z"], z1["radius_m"], z1["k"], z1["tunnel"]), (-1.0, 3.0, 5.0, 0.75, True))
            files = {s["file"]: s["sha256"] for s in data["sources"]}
            with open(os.path.join(f.extract, "MAP3", "MAP3.MRK"), "rb") as stream:
                self.assertEqual(files["MAP3/MAP3.MRK"], hashlib.sha256(stream.read()).hexdigest())
            self.assertIn("GEN/CARS.DTR", files)
            self.assertEqual(set(files) - {"GEN/CARS.DTR", "MAP3/MAP3.MRK"},
                             {"MAP3H/MAP3.UNR", "MAP3H/MAP3.MMP", "MAP3/MAP3OPP.SPL", "MAP3H/AUTO00.3DX",
                              "MAP3H/AUTO01.3DX"} | {f"MAP3/MAP3{x}.DTR" for x in "ABCDE"})
        finally:
            f.close()

    def test_reversed_track_reads_its_own_folder(self):
        f = Fixture(folder="MAP3I")
        try:
            code, err = f.run("map3i")
            self.assertEqual(code, 0, err)
            with open(f.out, encoding="utf-8") as stream:
                data = json.load(stream)
            self.assertEqual(data["track"], "MAP3I")
            self.assertEqual(data["sources"][1]["file"], "MAP3I/MAP3.MRK")
            names = [s["file"] for s in data["sources"]]
            self.assertIn("MAP3H/MAP3.MMP", names)  # the forward track's geometry and walls
            self.assertIn("MAP3I/MAP3OPP.SPL", names)  # its own racing line
            self.assertIn("MAP3I/MAP3B.DTR", names)  # its own track data
            # The road directions of the forward layout, turned round (angle 0: yaw pi forward, 0 reversed).
            self.assertEqual([round(v, 6) for v in data["directions"][2::3]], [0.0] * len(CENTRES))
        finally:
            f.close()

    def assertRefused(self, fixture, needle, track="MAP3"):
        try:
            code, err = fixture.run(track)
            self.assertEqual(code, 2)
            self.assertIn(needle, err)
            self.assertFalse(os.path.exists(fixture.out), "no sidecar may be written on an error")
        finally:
            fixture.close()

    def test_refuses_missing_inputs(self):
        self.assertRefused(Fixture(cars=None), "car list not found")
        self.assertRefused(Fixture(mrk=False), "track markers not found")
        self.assertRefused(Fixture(), "track must be", track="MAP7")
        self.assertRefused(Fixture(geometry=False), "road blocks not found")
        self.assertRefused(Fixture(line=None), "racing lines not found")
        self.assertRefused(Fixture(walls=[]), "no wall segments")

    def test_contact_world(self):
        f = Fixture()
        try:
            code, err = f.run()
            self.assertEqual(code, 0, err)
            with open(f.out, encoding="utf-8") as stream:
                data = json.load(stream)
            self.assertEqual(data["version"], 5)
            polygons = data["road"]["polygons"]
            self.assertEqual(len(polygons), 8)
            self.assertEqual(sum(p["rough"] for p in polygons), 4)
            self.assertTrue(all(len(p["y"]) * 2 == len(p["points"]) and set(p["y"]) == {0.0} for p in polygons))
            first = [p for p in polygons if not p["rough"]][0]["points"]
            self.assertEqual(sorted(zip(first[::2], first[1::2])), sorted([(-5.0, -10.0), (5.0, -10.0), (5.0, 10.0), (-5.0, 10.0)]))
            # Each wall joined into one polyline (one segment stored the other way round), road inward.
            self.assertEqual(len(data["walls"]), 2)
            by_x = {w["points"][0]: w for w in data["walls"]}
            left, right = by_x[-5.0], by_x[7.0]
            self.assertEqual(len(left["points"]), 6)
            self.assertEqual(len(right["points"]), 6)
            # Road side: +1 = left of the polyline's direction (dx * pz - dz * px > 0).
            def expected(w, road_x):
                dz = w["points"][3] - w["points"][1]
                return 1 if -dz * (road_x - w["points"][0]) > 0 else -1
            self.assertEqual(left["road_side"], [expected(left, 0.0)] * 2)
            self.assertEqual(right["road_side"], [expected(right, 0.0)] * 2)
            c = data["checks"]
            self.assertTrue(c["racing_lines_inside"])
            self.assertEqual(c["line0_cracks"], 0)
            self.assertAlmostEqual(c["line0_room_m"]["width_min"], 11.75, delta=0.3)
            self.assertEqual(c["walls"]["segments_without_road_side"], 0)
            self.assertLessEqual(c["walls"]["road_from_wall_middle_m"]["max"], 0.25)
            self.assertAlmostEqual(c["rough_area_m2"], 4 * 2.0 * 20.0, places=3)
        finally:
            f.close()

    def test_version_3_anchors_checkpoints_directions(self):
        f = Fixture()
        try:
            code, err = f.run()
            self.assertEqual(code, 0, err)
            with open(f.out, encoding="utf-8") as stream:
                data = json.load(stream)
            a, manual, b = data["cars"]
            self.assertEqual(a["wheels"], {"front_m": 2.0, "rear_m": -2.5, "half_track_m": 1.0})
            self.assertEqual(manual["wheels"], a["wheels"])  # the same model
            self.assertEqual(b["wheels"], {"front_m": 1.5, "rear_m": -2.0, "half_track_m": 1.25})
            # Marker flags: the first synthetic marker has flag 1 only, the second none.
            self.assertEqual([z["checkpoint"] for z in data["zones"]], [False, False])
            self.assertEqual(data["checkpoint_bonus_s"], [47.0, 38.0, 33.0, 31.0, 29.0])
            # Road-direction points: angle 0 (forward (0, -1) in the file's convention) is engine yaw pi.
            d = data["directions"]
            self.assertEqual(len(d), 3 * len(CENTRES))
            self.assertEqual([round(abs(v), 6) for v in d[2::3]], [round(3.141593, 6)] * len(CENTRES))
            self.assertEqual(d[1::3], [z / 256.0 for z in CENTRES])
        finally:
            f.close()
        g = Fixture(mrk=markers([(512, 0, 1.0, 0.0, 2, 0, 0, 0), (512, 0, 1.0, 0.0, 6, 0, 0, 2560),
                                 (512, 0, 1.0, 0.0, 4, 0, 0, 5120)]))
        try:
            code, err = g.run()
            self.assertEqual(code, 0, err)
            with open(g.out, encoding="utf-8") as stream:
                zones = json.load(stream)["zones"]
                self.assertEqual([z["checkpoint"] for z in zones], [True, True, False])
                self.assertEqual([z["bend"] for z in zones], [False, True, True])
        finally:
            g.close()
        self.assertEqual(dd.direction_points([(256, -512, 0.5)]),
                         [1.0, -2.0, round(math.remainder(math.pi - 0.5, 2 * math.pi), 6)])
        self.assertEqual(dd.direction_points([(256, -512, 0.5)], reverse=True),
                         [1.0, -2.0, round(math.remainder(2 * math.pi - 0.5, 2 * math.pi), 6)])

    def test_refuses_bad_version_3_inputs(self):
        self.assertRefused(Fixture(tyres={0: TYRES[0]}), "car model AUTO01 not found")
        three = {0: TYRES[0][:-1], 1: TYRES[1]}
        self.assertRefused(Fixture(tyres=three), "expected two front and two rear tyres")
        one_side = {0: [("a", 1, (256, 0, -512)), ("b", 1, (200, 0, -512)), ("c", 1, (256, 0, 640)), ("d", 1, (-256, 0, 640))],
                    1: TYRES[1]}
        self.assertRefused(Fixture(tyres=one_side), "not one on each side")
        self.assertRefused(Fixture(bonus={"A": 47, "B": 38}), "track data C not found")
        self.assertRefused(Fixture(bonus=dict(BONUS, B=0)), "bonus_time must be positive")

    def test_version_5_opponents_keep_the_version_4_means(self):
        f = Fixture()
        try:
            code, err = f.run()
            self.assertEqual(code, 0, err)
            with open(f.out, encoding="utf-8") as stream:
                data = json.load(stream)
            self.assertEqual(data["version"], 5)
            for letter, entry in zip("ABCDE", data["opponents"]):
                self.assertEqual(entry.pop("drivers"), [
                    {"max_speed_mps": speed / 256, "accel_mps2": accel / 256,
                     "brake_mps2": 3000 / 256, "skill_mps": 150 / 256, "sband": 0.25}
                    for speed, accel in OPPONENTS[letter]])
            # The means of each file's rows, in m/s and m/s2 (units / 256), files A..E in order.
            self.assertEqual(data["opponents"], [
                {"rows": 2, "max_speed_mps": 40.0, "accel_mps2": 3.0}, {"rows": 3, "max_speed_mps": 50.0, "accel_mps2": 4.0},
                {"rows": 1, "max_speed_mps": 60.0, "accel_mps2": 6.0}, {"rows": 2, "max_speed_mps": 30.0, "accel_mps2": 2.0},
                {"rows": 4, "max_speed_mps": 70.0, "accel_mps2": 8.0}])
            self.assertEqual(len(data["opponents"]), len(data["checkpoint_bonus_s"]))
        finally:
            f.close()

    def test_distinct_drivers_can_have_the_same_speed(self):
        text = ("OPPONENTS\n*\tmax_spd\taccel\tbrakes\tskill\tsband\n"
                "f5120 f512 f2048 f256 f0.125\n"
                "d5120 d256 d1280 d0 f0\nEND_LIST\n")
        self.assertEqual(dd.opponents_pace(text)["drivers"], [
            dict(max_speed_mps=20.0, accel_mps2=2.0, brake_mps2=8.0, skill_mps=1.0, sband=0.125),
            dict(max_speed_mps=20.0, accel_mps2=1.0, brake_mps2=5.0, skill_mps=0.0, sband=0.0)])

    def test_marker_pace_is_independent_of_slide_factor(self):
        def zone(pace):
            return dd.parse_markers(markers([(512, 0, pace, 0.625, 0, 0, 0, 0)]))[0]
        self.assertEqual(zone(2.5)["pace"], 2.5)
        for pace in (-1.0, 0.0, 1e-8, 11.0, math.nan, math.inf):
            with self.subTest(pace=pace), self.assertRaisesRegex(dd.DriveDataError, "marker pace"):
                zone(pace)

    def test_refuses_bad_version_5_inputs(self):
        self.assertRefused(Fixture(opponents=dict(OPPONENTS, C=[])), "OPPONENTS has no rows")
        with self.assertRaisesRegex(dd.DriveDataError, "too many OPPONENTS"):
            dd.opponents_pace(track_data(40, [(15360, 1536)] * (dd.MAX_DRIVERS + 1)))
        self.assertRefused(Fixture(opponents=dict(OPPONENTS, A=[(9728, 0)])), "accel must be positive")
        self.assertRefused(Fixture(opponents=dict(OPPONENTS, E=[(-1, 640)])), "max_spd must be positive")
        with self.assertRaisesRegex(dd.DriveDataError, "needs max_spd"):
            dd.opponents_pace("OPPONENTS\n\tf5120\nEND_LIST\n")
        for fields in ("f5120 f512", "f5120 f512 f-1 d1 d0", "f5120 f512 f512 fnan f0",
                       "f5120 f512 f512 f512 f-1", "f5120 f512 f512 f512 f0 f1", "finf f512 f512 f512 f0"):
            with self.subTest(fields=fields), self.assertRaises(dd.DriveDataError):
                dd.opponents_pace(f"OPPONENTS\n{fields}\nEND_LIST\n")
        with self.assertRaisesRegex(dd.DriveDataError, "no OPPONENTS list"):
            dd.opponents_pace(track_data(40).split("OPPONENTS")[0])

    def test_refuses_a_racing_line_off_the_road(self):
        self.assertRefused(Fixture(line=[(0, -1000), (4000, 8000), (0, 16000)]), "racing line leaves the drivable area")

    def test_rules(self):
        self.assertTrue(dd.is_rough("qq2edge"))
        self.assertTrue(dd.is_rough("QQ1EDGE"))
        self.assertFalse(dd.is_rough("qq0road"))
        self.assertFalse(dd.is_rough("qqe"))
        # Segments both ways round, a branch point and a closed loop.
        segs = [(0, 0, 10, 0, 0.0), (20, 0, 10, 0, 0.0), (20, 0, 30, 0, 0.0),
                (100, 0, 110, 0, 0.0), (110, 0, 110, 10, 0.0), (110, 10, 100, 0, 0.0)]
        lines = dd.wall_polylines(segs)
        u = dd.UNITS_PER_METRE
        flat = sorted(tuple(line) for line in lines)
        chain = tuple((round(x / u, 6), 0.0) for x in (0, 10, 20, 30))
        self.assertIn(chain, flat + [tuple(reversed(x)) for x in flat])
        loop = [line for line in lines if line[0][0] >= 100 / u][0]
        self.assertEqual(len(loop), 4)
        self.assertEqual(loop[0], loop[-1])
        # On-road test with the retries: a crack of 5 units is road, a gap of 100 units is not.
        area = dd.Area([{"rough": False, "points": [(0, 0), (1, 0), (1, 1), (0, 1)]},
                        {"rough": False, "points": [(1 + 5 / u, 0), (2, 0), (2, 1), (1 + 5 / u, 1)]},
                        {"rough": True, "points": [(3, 0), (4, 0), (4, 1), (3, 1)]}])
        self.assertEqual(area.surface(0.5, 0.5), "road")
        self.assertEqual(area.surface(1 + 2 / u, 0.5), "road")
        self.assertIsNone(area.surface(2.5, 0.5))
        self.assertEqual(area.surface(3.5, 0.5), "rough")

    def test_refuses_malformed_markers(self):
        self.assertRefused(Fixture(mrk=b"\x01\x00"), "too short")
        self.assertRefused(Fixture(mrk=markers(ZONES, count=3)), "expected 100")
        self.assertRefused(Fixture(mrk=markers([])), "implausible marker count 0")
        self.assertRefused(Fixture(mrk=markers([(0, 0, 0.0, 0.5, 0, 0, 0, 0)])), "radius must be positive")
        self.assertRefused(Fixture(mrk=markers([(10, 0, 0.0, -0.5, 0, 0, 0, 0)])), "implausible slide factor")
        self.assertRefused(Fixture(mrk=markers([(10, 0, 0.0, float("nan"), 0, 0, 0, 0)])), "implausible slide factor")

    def test_refuses_malformed_cars(self):
        self.assertRefused(Fixture(cars="OTHER_LIST\nEND_LIST\n"), "no CARS_DATA")
        self.assertRefused(Fixture(cars="CARS_DATA\n\tsAUTO00\tx0\n"), "no END_LIST")
        self.assertRefused(Fixture(cars="CARS_DATA\nEND_LIST\n"), "no car records")
        self.assertRefused(Fixture(cars="CARS_DATA\n\tsAUTO00\tx0\n\tf1\tf1\tf1\tf1\td1\td1\nEND_LIST\n"),
                           "incomplete car record")
        bad_gears = CARS.replace("d1\td3\t*", "d1\td7\t*")
        self.assertRefused(Fixture(cars=bad_gears), "number of gears")
        bad_mode = CARS.replace("d1\td3\t*", "d2\td3\t*")
        self.assertRefused(Fixture(cars=bad_mode), "gearbox mode")
        bad_speed = CARS.replace("f12800\tf8000\tf1.25\tf900\td1", "f-1\tf8000\tf1.25\tf900\td1")
        self.assertRefused(Fixture(cars=bad_speed), "top speed must be positive")
        bad_token = CARS.replace("f12800\tf8000\tf1.25\tf900\td1", "f12800\tqq\tf1.25\tf900\td1")
        self.assertRefused(Fixture(cars=bad_token), "unreadable value")
        bad_model = CARS.replace("sAUTO01", "sTRUCK1")
        self.assertRefused(Fixture(cars=bad_model), "is not AUTOnn")
        zero_ratio = CARS.replace("f200\tf120\tf70", "f200\tf0\tf70", 1)
        self.assertRefused(Fixture(cars=zero_ratio), "ratio 2 must be positive")


if __name__ == "__main__":
    unittest.main()
