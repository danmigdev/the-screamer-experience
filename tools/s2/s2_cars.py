"""Screamer 2 cars: files, names, material frames (lamps, wheel blur, damage).

GFX\\CARStvc.DAT   t = team 1..4 (CONDOR, ANGELS, WASP, ZEUS: menu order of STRINGS.TXT),
                  v = 0 day, 1 night (the night models add headlight-beam geometry, flag 0x20
                  on MV_mauto, 12 x 19 m), c = 1 256 colours (AUTOn.COL), 2 65K (AUTOn.HIC)
    AUTO1..4.3DX  the four league cars, the same models in every team (AUTO3 differs slightly
                  in teams 2-4), each team its own livery (own .MLB)
    AUTO5.3DX     the team's bonus car (a different model per team)
Each car has its own palette and material table (Screamer 1 cars used the track's).

Model: s2_3d object, 12 blocks in LOD0 (13 max), 12 in LOD1, 1 in LOD2:
    MV_mauto (body centre, 0x6A00), fauto / rauto (nose / tail, 0xA00), fai (arch backing,
    0x201), fli / fri / rli / rri (tyres, 0x1), flx / frx / blx / brx (hub discs, 0x800).
    Facing -Z, left = +X, as Screamer 1.
Material frames: 128 per material, the frame index is a 7-bit car state:
    bit 0 brake lights on        bit 1 front wheels blurred (spinning)
    bit 2 front damage           bit 3 rear damage
    bit 4 right side damage      bit 5 left side damage      bit 6 rear wheels blurred
Frame 0 = intact, lamps off, wheels still. A brake lamp is a material whose frame 1 differs
from frame 0 (Screamer 1's [on, on, off, off] test would take the wheel-blur discs for lamps).

Names (DATA\\GAME.DAT CARS.DTR comments, SOUND GAME.DTR engine samples, CRUSC.DTR):
    car 0 (AUTO1) "Porche"     engine sample M_PORSCH
    car 1 (AUTO2)              M_CELICA
    car 2 (AUTO3)              M_ACUV1
    car 3 (AUTO4)              M_MK5
    bonus team 1 Stock Car (M_STOCK), team 2 Corvette (M_CORV), team 3 Jeep (M_MONTER),
    team 4 Pick up (M_PICK)
The menu names (STRINGS.TXT) RADIANCE, HORIZON, NEBULA, SPARK, BLACK CLAW, AFRODYTE, HORNET,
THUNDER are eight, one per model; their pairing with the models is not stored next to them.

    python -I tools\\s2\\s2_cars.py list DATDIR
"""

import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import export_track  # noqa: E402
import s2_3d  # noqa: E402

TEAMS = {1: "CONDOR", 2: "ANGELS", 3: "WASP", 4: "ZEUS"}
MODELS = {1: "car 0 (Porsche-like, M_PORSCH)", 2: "car 1 (M_CELICA)", 3: "car 2 (M_ACUV1)",
          4: "car 3 (M_MK5)"}
BONUS = {1: "Stock Car", 2: "Corvette", 3: "Jeep", 4: "Pick up"}

BIT_BRAKE = 1


def car_dir(datdir, team, night=False, colours=1):
    return os.path.join(datdir, "GFX", "CARS%d%d%d" % (team, 1 if night else 0, colours))


def label(team, model):
    if model == 5:
        return "%s bonus: %s" % (TEAMS[team], BONUS[team])
    return "%s %s" % (TEAMS[team], MODELS[model])


def parse_spec(spec):
    """'1.1,1.2,2.5' -> [(team, model)]."""
    out = []
    for tok in spec.split(","):
        t, m = tok.strip().split(".")
        out.append((int(t), int(m)))
    return out


# Default grid: the four league cars in team 1's livery, the four bonus cars, then cars 0 and 1
# in team 2's livery (ten cars, one per racing line).
DEFAULT_CARS = [(1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (2, 5), (3, 5), (4, 5), (2, 1), (2, 2)]


class CarMaterials(export_track.Materials):
    """export_track.Materials for one car: its own palette and table, texel addresses shifted by
    `atlas_offset` (the car's rows in the combined atlas), Screamer 2 lamp frames."""

    def __init__(self, mlb, pal, atlas_offset):
        super().__init__(mlb, pal)
        self.atlas_offset = atlas_offset

    def lookup(self, mat_offset, face_colour):
        pattern, colour, base, size = super().lookup(mat_offset, face_colour)
        if pattern != export_track.PATTERN_FLAT:
            base += self.atlas_offset
        return pattern, colour, base, size

    def frames(self, mat_offset):
        """Texel offsets of all frames (Screamer 1's reader stops at 16; cars have 128)."""
        if mat_offset + 16 > len(self.mlb):
            return []
        mtype, rec, w, h = struct.unpack_from("<4i", self.mlb, mat_offset)
        if mtype == export_track.MAT_FLAT or rec <= 0 or rec + 12 > len(self.mlb):
            return []
        n = struct.unpack_from("<i", self.mlb, rec)[0]
        if not 1 <= n <= 128 or rec + 8 + 4 * n > len(self.mlb):
            return []
        return list(struct.unpack_from("<%di" % n, self.mlb, rec + 8))

    def lamp(self, mat_offset):
        """(4, off frame 0, on frame 1) for brake-lamp materials, None otherwise."""
        f = self.frames(mat_offset)
        if len(f) > BIT_BRAKE and f[BIT_BRAKE] != f[0]:
            return (4, 0, BIT_BRAKE)
        return None


TYRES = ("fli", "fri", "rli", "rri")
HUBS = ("flx", "frx", "blx", "brx")


def block_role(mesh):
    """'tyre', 'hub' or 'body' (by name: the body blocks sit a few units off the origin, so
    Screamer 1's test, position == (0, 0, 0), does not hold; flags overlap too)."""
    n = mesh.name.lower()
    if n in TYRES:
        return "tyre"
    if n in HUBS:
        return "hub"
    return "body"


def load_car(datdir, team, model, night=False):
    d = car_dir(datdir, team, night)
    obj = s2_3d.load_3dx(os.path.join(d, "AUTO%d.3DX" % model))
    pal = export_track.load_palette(os.path.join(d, "AUTO%d.COL" % model))
    mlb = open(os.path.join(d, "AUTO%d.MLB" % model), "rb").read()
    return obj, pal, mlb


def main():
    datdir = sys.argv[2]
    for team in TEAMS:
        for model in range(1, 6):
            obj, pal, mlb = load_car(datdir, team, model)
            l0 = obj.lods[0]
            pts = [(v[0] + m.position[0], v[1] + m.position[1], v[2] + m.position[2]) for m in l0 for v in m.vertices]
            ext = [(max(p[c] for p in pts) - min(p[c] for p in pts)) / 256.0 for c in range(3)]
            mats = CarMaterials(mlb, pal, 0)
            lamps = sorted({f.material for m in l0 for f in m.faces if mats.lamp(f.material)})
            print("CARS%d0x AUTO%d  %-38s %3d faces  %.2f x %.2f x %.2f m (w x h x l)  brake-lamp materials %s" % (
                team, model, label(team, model), sum(len(m.faces) for m in l0), ext[0], ext[1], ext[2], lamps))


if __name__ == "__main__":
    main()
