r"""Decodes the physics data of Screamer (1995), Screamer 2 (1996) and Screamer Rally (1997) into
the unified car and surface tables (work\agent_physdata\, never committed: derived from the
user's game data).

    python -I tools\physics_decode.py [--out work\agent_physdata] [--no-dims]

Sources (defaults; every archive already extracted by the games' own tools):
    S1  work\extract                GEN\CARS.DTR (CARS_DATA), LOCAL\CARDAT.TXT (menu stats),
                                    MAPn\MAPnA..E.DTR (TRACK_DATA, OPPONENTS), MAPnDAT.DTR
    S2  work\agent_s2\extract\dat\DATA   GAME\CARS.DTR (CAR_PARAMS), GAME\MISC.DTR, LOCAL\STRINGS.TXT,
                                    MAPn\MAPnDAT.DTR (TRACK_DATA with ROAD KINDS)
    SR  work\agent_rally\dat        GAME\CARS.DTR, GAME\MISC.DTR, LOCAL\STRINGS.TXT, MAPn\MAPnDAT.DTR
    car sizes from the exports: work\MAP1.scrm (S1), work\agent_s2\tracks\S2MAP1D(_cars2).scrm,
    work\agent_rally\scrm\RALLY1_WALES.scrm
Outputs: cars.json, surfaces.json, tracks.json, misc.json, physics_tables.md

Field meanings (executable evidence in docs/plans/20261129_203303_physics_data.md):

CAR_PARAMS (Screamer 2 and Rally: the game loads 0x58 bytes per car and copies them into the car's
state at race start; 22 four-byte tokens):
    0 MAX_SPEED       top speed in top gear at MAX_RPM, in the units of the game's speed variable
                      = |d pos| / dt * 3600 * 2.5e-6 ("km/h" at 400 units per metre; the world is
                      256 units per metre, so world km/h = value * 1.5625). The setup routine
                      multiplies it by 1.12 at race start; the HUD dial shows speed * 1.513.
    1 MAX_RPM         engine revs at MAX_SPEED in top gear (rev counter = rpm / MAX_RPM)
    2 TIPO MARCE      0 manual, 1 automatic gearbox
    3 NUMERO MARCE    top gear (gear factors from a global table, not per car)
    4 MAX_STEER       steering lock factor (setup: * (0.7 + 0.15 * (handling - 2)); AI and
                      keyboard * 1.3)
    5 ACCELERAZIONE   engine force factor; the setup routine overwrites it with 1.0 at race start
                      (in Rally and in Screamer 2): no effect in a race
    6 ADERENZA GLOBALE  global grip factor (of the tyre forces)
    7..10 ADERENZA RUOTE F R  per-wheel grip, rows = sides, columns front / rear
    11..14 TRAZIONE   per-wheel drive share, same layout: (0.5 0.5) 4WD, (1 0) front, (0 1) rear
    15 DRITTIZER      straightening (yaw damping) factor * surface grip * speed / MAX_SPEED
    16 FRENO          brake force; overwritten by the setup: brake setting * 0.25
    17..19 SOSPENSIONI  spring stiffness, ride height, travel (game units; the setup adds
                      5 * (2 - front / rear suspension setting))
    20..21 POSIZIONE TELECAMERA  chase camera offsets (game units)

CARS_DATA (Screamer 1): name, livery (x8000 = second livery), maxspd (units / s, 256 per metre;
speedometer = maxspd * 340 / 21000), maxrpm, grip, accel, shiftmode (1 automatic), n_shifts, six
gear ratios. CARDAT.TXT (menu): name, manual flag, km/h, grip bar 0..4, acceleration bar 0..4,
bonus flag.

ROAD KINDS rows (MAPnDAT.DTR TRACK_DATA; the game looks a row up by its id):
    id (= MMP road-piece field 15), grip with slick / rain / snow tyres (indexed by the car's
    tyre type), bumpiness 'sconn.' (0..4: wheel height noise mask 0 / 15 / 31 / 63 / 127 units),
    smoke flags (bit 0 smoke colour 1, bit 1 colour 2, bit 2 dust only above 20 km/h),
    smoke dispersion, rolling sound (0 none, n = TIRESn.RAW), skid sound (0 none, n = SKIDn.RAW).
"""

import json
import math
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:  # python -I leaves the script's directory off sys.path
    sys.path.insert(0, HERE)
WORK = os.path.join(ROOT, "work")
S1_DIR = os.path.join(WORK, "extract")
S2_DIR = os.path.join(WORK, "agent_s2", "extract", "dat", "DATA")
SR_DIR = os.path.join(WORK, "agent_rally", "dat")
OUT_DIR = os.path.join(WORK, "agent_physdata")

UNITS_PER_METRE = 256.0          # world scale of every export
S2_SPEED_TO_WORLD_KMH = 1.5625   # speed variable (3600 * 2.5e-6 per unit/s) -> km/h at 256 u/m
S2_SETUP_SPEED = 1.12            # setup routine: MAX_SPEED * 1.12 (+ tyre pressure terms)
S2_DIAL = 1.513                  # HUD dial: speed * 1.513
S1_DIAL = 340.0 / 21000.0        # Screamer 1 speedometer per unit / s
S2_PLATE = 1.188                 # Screamer 2 car-select plate: MAX_SPEED * 1.188 km/h
TYRES = ("slick", "rain", "snow")

S2_TRACKS = {1: "England", 2: "Columbia", 3: "Egypt", 4: "California", 5: "Finland", 6: "Switzerland",
             7: "The Tunnel"}
SR_TRACKS = {1: "Wales", 2: "Sweden", 3: "China", 4: "Canada", 5: "Italy", 6: "Arizona", 7: "Stadium"}
S1_TRACKS = {1: "Palm Town", 2: "Lake Valley", 3: "Lindburg", 4: "Palm Town Night", 5: "Sunbeach Hill",
             6: "Sandrock"}
# Default tyre (index into the grip columns) when the car's setup has none: the setup routine's
# choice per track (in Rally and in Screamer 2).
SR_DEFAULT_TYRE = {1: 1, 2: 2, 3: 2, 4: 1, 5: 1, 6: 2, 7: 1}
S2_DEFAULT_TYRE = {1: 1, 2: 1, 3: 2, 4: 0, 5: 2, 6: 0, 7: 0}

CAR_FIELDS = ["max_speed", "max_rpm", "gearbox_auto", "top_gear", "max_steer", "accel", "grip",
              "grip_w0", "grip_w1", "grip_w2", "grip_w3", "drive_w0", "drive_w1", "drive_w2", "drive_w3",
              "drittizer", "brake", "susp_stiffness", "susp_height", "susp_travel", "camera_0", "camera_1"]
# Gear factors of Screamer 2 / Rally (gears 0..4): one table for every car, in the game's program rather
# than in its data files.
S2_GEAR_FACTORS = None  # not decoded here (unused)


# ----------------------------------------------------------------------------------------------
# Text records

def read_text(path):
    return open(path, "r", encoding="latin-1").read().replace("\r", "")


def token(t):
    c, v = t[0], t[1:]
    try:
        if c == "d":
            return int(v)
        if c == "f":
            return float(v)
        if c == "x":
            return int(v, 16)
    except ValueError:
        return None
    if c == "s":
        return v
    return None


def dtr_lists(text):
    """{NAME: [(comment lines since the previous value line, [values])]} of a .DTR file: named
    lists ending in END_LIST, '*' comment lines, typed tokens (d int, f float, x hex, s string).
    Text after a '*' on a value line is a comment."""
    out, cur, comments = {}, None, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("*"):
            comments.append(line.lstrip("*").strip())
            continue
        if cur is None:
            cur = line.split()[0]
            out.setdefault(cur, [])
            comments = []
            continue
        if line.startswith("END_LIST"):
            cur = None
            comments = []
            continue
        body = line.split("*", 1)[0]
        vals = [token(t) for t in body.split()]
        vals = [v for v in vals if v is not None]
        if vals:
            out[cur].append((comments, vals))
        comments = []
    return out


def lists_all(text):
    """Like dtr_lists, but lists with the same name (MAPnA.DTR has TRACK_DATA twice in some
    files) are kept apart: [(NAME, rows)]."""
    out, cur, comments = [], None, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("*"):
            comments.append(line.lstrip("*").strip())
            continue
        if cur is None:
            cur = (line.split()[0], [])
            out.append(cur)
            comments = []
            continue
        if line.startswith("END_LIST"):
            cur = None
            continue
        vals = [token(t) for t in line.split("*", 1)[0].split()]
        vals = [v for v in vals if v is not None]
        if vals:
            cur[1].append((comments, vals))
        comments = []
    return out


def parse_car_params(text):
    """CAR_PARAMS of Screamer 2 / Rally: [{team, slot, label, fields...}] in file order (TEAM t:
    cars 0..3 and the bonus car, slot 4)."""
    team, label, slot = 0, "", -1
    cars, vals = [], []
    in_list = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("CAR_PARAMS"):
            in_list = True
            continue
        if not in_list:
            continue
        if line.startswith("END_LIST"):
            break
        if line.startswith("*"):
            c = line.strip("*").strip()
            m = re.match(r"TEAM\s+(\d+)", c)
            if m:
                team = int(m.group(1))
                slot = -1
            m = re.match(r"-+\s*(Car\s+\d+|Bonus Car.*?)\s*-*$", c)
            if m:
                label = m.group(1).strip(" -")
                slot += 1
                vals = []
            continue
        for t in line.split():
            v = token(t)
            if v is not None:
                vals.append(v)
        if len(vals) == len(CAR_FIELDS):
            rec = dict(zip(CAR_FIELDS, vals))
            rec.update(team=team, slot=slot, label=label)
            cars.append(rec)
            vals = []
    return cars


def parse_s1_cars(text):
    """CARS_DATA of Screamer 1: [{index, comment, model, livery, maxspd, maxrpm, grip, accel,
    shiftmode, n_shifts, ratios[6]}]."""
    rows = dtr_lists(text).get("CARS_DATA", [])
    cars, cur = [], None
    for comments, vals in rows:
        if isinstance(vals[0], str):
            cur = {"comment": comments[-1] if comments else "", "model": vals[0], "livery": vals[1]}
            m = re.match(r"(\d+):\s*(.*?)\s*-\s*spd", cur["comment"])
            cur["index"] = int(m.group(1)) if m else len(cars)
            cur["dtr_name"] = m.group(2) if m else cur["comment"]
            continue
        if cur is None:
            continue
        if "maxspd" not in cur:
            cur.update(zip(["maxspd", "maxrpm", "grip", "accel", "shiftmode", "n_shifts"], vals))
        else:
            cur["ratios"] = vals[:6]
            cars.append(cur)
            cur = None
    return cars


def parse_s1_cardat(text):
    """CARDAT.TXT: six lines per car (name, manual flag, km/h, grip bar, acceleration bar,
    bonus flag)."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    out = []
    for k in range(0, len(lines) - 5, 6):
        name, manual, kmh, grip, acc, bonus = lines[k:k + 6]
        out.append({"name": name, "manual": int(manual), "kmh": int(kmh), "grip_bar": int(grip),
                    "accel_bar": int(acc), "bonus": int(bonus)})
    return out


def parse_s1_track_file(text):
    """MAPnA..E.DTR: TRACK_DATA (colour, camera_hi, bonus_time, carnage) and OPPONENTS
    (max_spd, accel, brakes, skill, sband) rows."""
    out = {}
    for name, rows in lists_all(text):
        if name == "TRACK_DATA" and rows:
            out["track_data"] = dict(zip(["color", "camera_hi", "bonus_time", "carnage"], rows[0][1]))
        elif name == "OPPONENTS":
            out["opponents"] = [dict(zip(["max_spd", "accel", "brakes", "skill", "sband"], v)) for _, v in rows]
    return out


def parse_track_data(text):
    """TRACK_DATA of a Screamer 2 / Rally MAPnDAT.DTR (0x110 bytes once loaded):
    fog depth, background rgb, background palette entry, smoke colours, tyre pressures and the six
    ROAD KINDS rows (id -1 = unused 'Void' row), with the comment names and the '*' column mark."""
    rows = dtr_lists(text).get("TRACK_DATA", [])
    d = {"road_kinds": []}
    starred = None
    for comments, vals in rows:
        c = (comments[-1] if comments else "").lower()
        for cm in comments:
            m = re.search(r"slick(\*?)\s+rain(\*?)\s+snow(\*?)", cm.replace("\t", " "))
            if m:
                starred = [k for k in range(3) if m.group(k + 1)]
        if len(vals) >= 9 and isinstance(vals[1], float):
            name = comments[-1].strip() if comments else "?"
            d["road_kinds"].append({
                "id": vals[0], "name": name, "grip": [vals[1], vals[2], vals[3]], "bump": vals[4],
                "smoke": vals[5], "dispersion": vals[6], "roll_sound": vals[7], "skid_sound": vals[8]})
        elif c.startswith("profondita"):
            d["fog_depth"] = vals[0]
        elif c.startswith("background (rgb)"):
            d["background_rgb"] = vals[:3]
        elif c.startswith("background 256"):
            d["background_palette"] = vals[0]
        elif c.startswith("asmoke"):
            d["smoke1_rgb"] = vals[:3]
        elif c.startswith("a2smoke"):
            d["smoke2_rgb"] = vals[:3]
        elif c.startswith("tyre pressure"):
            d["tyre_pressure"] = vals[:3]
    d["starred_tyre"] = starred[0] if starred else None
    return d


def parse_misc(text):
    """MISC.DTR: SKILLS (3 rows x 7: Pro, Normal, Rookie), DISTANCER (Rally), DAMAGES, CD_TRACKS."""
    lists = dtr_lists(text)
    out = {}
    if "SKILLS" in lists:
        out["skills"] = {lvl: v for lvl, (_, v) in zip(("pro", "normal", "rookie"), lists["SKILLS"])}
    if "DISTANCER" in lists:
        v = [vals[0] for _, vals in lists["DISTANCER"]]
        out["distancer"] = dict(zip(["gap_km", "power", "overtake_period_s"], v))
    if "DAMAGES" in lists:
        out["damages"] = {lvl: vals[0] for lvl, (_, vals) in zip(("pro", "normal", "rookie"), lists["DAMAGES"])}
    if "CD_TRACKS" in lists:
        out["cd_tracks"] = [v for _, vals in lists["CD_TRACKS"] for v in vals]
    return out


def menu_strings(text):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("*")]
    out = {}
    if "TERRAIN:" in lines:
        k = lines.index("TERRAIN:")
        trip = lines[k + 2:k + 2 + 21]
        out["terrain"] = [(trip[3 * j], trip[3 * j + 1], trip[3 * j + 2]) for j in range(7)]
    if "RADIANCE" in lines:
        k = lines.index("RADIANCE")
        out["car_names"] = lines[k:k + 8]
    return out


# ----------------------------------------------------------------------------------------------
# Car sizes from the exports

def car_sizes(scrm_path):
    """{part name of the body: dims} from an exported .scrm (bodies kind 1, wheels kind 2)."""
    import numpy as np
    with open(scrm_path, "rb") as f:
        head = f.read(60)
        nv, ni, npt = struct.unpack_from("<3I", head, 8)
        pb = f.read(64 * npt)
    parts = []
    for i in range(npt):
        name = pb[64 * i:64 * i + 32].split(b"\0", 1)[0].decode("latin-1")
        s, c, k, o = struct.unpack_from("<4I", pb, 64 * i + 32)
        off = struct.unpack_from("<3f", pb, 64 * i + 48)
        r = struct.unpack_from("<f", pb, 64 * i + 60)[0]
        parts.append((name, s, c, k, o, off, r))
    vtx = np.memmap(scrm_path, np.float32, "r", 60 + 64 * npt, (nv, 12))
    idx = np.memmap(scrm_path, np.uint32, "r", 60 + 64 * npt + nv * 48, (ni,))
    out = {}
    for name, s, c, k, o, off, r in parts:
        if k != 1:
            continue
        v = np.unique(np.asarray(idx[s:s + c]))
        p = np.asarray(vtx[v, :3])
        wheels = [(pn, po, pr) for pn, _, _, pk, pow_, po, pr in parts if pk == 2 and pow_ == o]
        front = [w for w in wheels if w[1][2] < 0]
        rear = [w for w in wheels if w[1][2] >= 0]
        d = {"length": float(p[:, 2].max() - p[:, 2].min()), "width": float(p[:, 0].max() - p[:, 0].min()),
             "height": float(p[:, 1].max() - p[:, 1].min()), "body_min_y": float(p[:, 1].min())}
        if front and rear:
            d["wheelbase"] = float(np.mean([w[1][2] for w in rear]) - np.mean([w[1][2] for w in front]))
            d["track_front"] = float(max(w[1][0] for w in front) - min(w[1][0] for w in front))
            d["track_rear"] = float(max(w[1][0] for w in rear) - min(w[1][0] for w in rear))
            d["wheel_radius_front"] = float(np.mean([w[2] for w in front]))
            d["wheel_radius_rear"] = float(np.mean([w[2] for w in rear]))
        out[name] = {kk: round(vv, 3) for kk, vv in d.items()}
    return out


# ----------------------------------------------------------------------------------------------
# Unified tables

def drive_layout(c):
    front = c["drive_w0"] + c["drive_w2"]
    rear = c["drive_w1"] + c["drive_w3"]
    tot = front + rear or 1.0
    share = front / tot
    return ("4WD" if 0.2 < share < 0.8 else "FWD" if share >= 0.8 else "RWD"), round(share, 3)


def unify_s2_car(game, c, names, dims):
    layout, share = drive_layout(c)
    top = c["max_speed"] * S2_SETUP_SPEED
    out = {
        "game": game, "id": "%s:%d.%d" % (game, c["team"], c["slot"]), "team": c["team"], "slot": c["slot"],
        "bonus": c["slot"] == 4, "label": c["label"], "name": names.get("name"), "look": names.get("look"),
        "export_part": names.get("part"), "model_file": names.get("model_file"), "has_model": names.get("has_model", True),
        "dims": dims, "drive": layout, "front_drive_share": share,
        "top_speed": {"game_value": c["max_speed"], "race_value": round(top, 2),
                      "kmh_world": round(top * S2_SPEED_TO_WORLD_KMH, 1),
                      "ms_world": round(top * S2_SPEED_TO_WORLD_KMH / 3.6, 2),
                      "kmh_dial": round(top * S2_DIAL, 1),
                      # Screamer 2's car-select plate: MAX_SPEED * 1.188 km/h; Rally
                      # draws a picture per car instead (open).
                      "kmh_menu": round(c["max_speed"] * S2_PLATE) if game == "S2" else None},
        "accel": {"game_value": c["accel"], "in_race": 1.0},
        "grip": {"global": c["grip"], "front": round((c["grip_w0"] + c["grip_w2"]) / 2, 3),
                 "rear": round((c["grip_w1"] + c["grip_w3"]) / 2, 3)},
        "steer": c["max_steer"], "brake": c["brake"], "drittizer": c["drittizer"],
        "suspension": {"stiffness": c["susp_stiffness"], "height": c["susp_height"], "travel": c["susp_travel"]},
        "gearbox": {"automatic": bool(c["gearbox_auto"]), "top_gear": c["top_gear"], "max_rpm": c["max_rpm"]},
        "camera": [c["camera_0"], c["camera_1"]],
        "raw": {k: c[k] for k in CAR_FIELDS},
    }
    return out


def unify_s1_car(c, menu, dims, part):
    return {
        "game": "S1", "id": "S1:%d" % c["index"], "team": None, "slot": c["index"], "bonus": bool(menu.get("bonus")),
        "label": c["dtr_name"], "name": menu.get("name"), "look": c["dtr_name"], "export_part": part,
        "model_file": c["model"], "livery": c["livery"], "has_model": True, "dims": dims,
        "drive": S1_ASSUMED_DRIVE.get(c["model"], "RWD"),
        "drive_source": "assumed from the real car: Screamer 1 has no drive data",
        "front_drive_share": None,
        "top_speed": {"game_value": c["maxspd"], "race_value": c["maxspd"],
                      "kmh_world": round(c["maxspd"] / UNITS_PER_METRE * 3.6, 1),
                      "ms_world": round(c["maxspd"] / UNITS_PER_METRE, 2),
                      "kmh_dial": round(c["maxspd"] * S1_DIAL, 1), "kmh_menu": menu.get("kmh")},
        "accel": {"game_value": c["accel"], "in_race": c["accel"], "menu_bar": menu.get("accel_bar")},
        "grip": {"global": c["grip"], "front": None, "rear": None, "menu_bar": menu.get("grip_bar")},
        "steer": None, "brake": None, "drittizer": None, "suspension": None,
        "gearbox": {"automatic": bool(c["shiftmode"]), "top_gear": c["n_shifts"], "max_rpm": c["maxrpm"],
                    "ratios": c["ratios"][:c["n_shifts"]]},
        "camera": None,
        "raw": {k: c[k] for k in ("maxspd", "maxrpm", "grip", "accel", "shiftmode", "n_shifts", "ratios", "livery")},
    }


# Model files and looks (feat/screamer2 and feat/screamer-rally inventories). The looks are our own
# body-style descriptions; they name no real car maker or model.
S2_LOOKS = {0: ("rear-engined sports coupe", "M_PORSCH"), 1: ("long-nosed fastback coupe", "M_CELICA"),
            2: ("mid-engined wedge coupe", "M_ACUV1"), 3: ("small rounded coupe", "M_MK5")}
S2_BONUS = {0: ("Stock car", "M_STOCK"), 1: ("front-engined sports car", "M_CORV"),
            2: ("off-road four-by-four", "M_MONTER"), 3: ("Pick-up", "M_PICK")}
SR_LOOKS = {0: "four-wheel-drive rally coupe", 1: "rally hatch with a high rear wing",
            2: "three-door kit-car coupe-hatch", 3: "three-door kit-car hatch",
            4: "boxy four-wheel-drive rally hatch (the bonus car)"}
S1_ASSUMED_DRIVE = {"AUTO00": "RWD", "AUTO01": "RWD", "AUTO02": "4WD", "AUTO03": "4WD", "AUTO04": "RWD",
                    "AUTO05": "RWD", "AUTO06": "RWD"}
S1_LOOKS = {"AUTO00": "wedge-shaped mid-engined supercar", "AUTO01": "mid-engined supercar with a high rear wing",
            "AUTO02": "rounded mid-engined supercar", "AUTO03": "front-engined grand tourer",
            "AUTO04": "rear-engined sports coupe", "AUTO05": "long-bonneted front-engined sports car",
            "AUTO06": "Raz car"}


def build(s1=S1_DIR, s2=S2_DIR, sr=SR_DIR, dims=True, log=print):
    import surfaces
    data = {"units": {
        "world": "256 units per metre (every export)",
        "S2_SR_speed": "speed variable = |d pos|/dt * 3600 * 2.5e-6; world km/h = value * 1.5625; dial = value * 1.513",
        "S1_speed": "units per second; world m/s = value / 256; speedometer km/h = value * 340 / 21000",
        "grip_norm": "surface grips divided by the median slick grip of dry asphalt kinds (S2 + Rally)"},
        "cars": [], "tracks": [], "misc": {}, "s1": {}}

    # ---- sizes from the exports
    sizes = {}
    if dims:
        for p in (os.path.join(WORK, "MAP1.scrm"), os.path.join(WORK, "agent_s2", "tracks", "S2MAP1D.scrm"),
                  os.path.join(WORK, "agent_s2", "tracks", "S2MAP1D_cars2.scrm"),
                  os.path.join(WORK, "agent_rally", "scrm", "RALLY1_WALES.scrm")):
            if os.path.exists(p):
                tag = "S1" if os.path.basename(p).startswith("MAP") else "S2" if "S2MAP" in p else "SR"
                for k, v in car_sizes(p).items():
                    sizes[(tag, k)] = v
                log("  car sizes: %s" % p)

    # ---- Rally
    sr_cars = parse_car_params(read_text(os.path.join(sr, "GAME", "CARS.DTR")))
    for c in sr_cars:
        names = {}
        if c["team"] == 0:
            names = {"name": "Rally car %d" % (c["slot"] + 1) if c["slot"] < 4 else "Delta (bonus)",
                     "look": SR_LOOKS[c["slot"]], "part": "auto%02d" % c["slot"], "model_file": "AUTO%d" % (c["slot"] + 1)}
        else:
            names = {"name": None, "look": "Screamer 2 leftover ('dati lasciati solo per sicurezza'), no model",
                     "has_model": False}
        data["cars"].append(unify_s2_car("SR", c, names, sizes.get(("SR", names.get("part")))))
    data["misc"]["SR"] = parse_misc(read_text(os.path.join(sr, "GAME", "MISC.DTR")))

    # ---- Screamer 2
    s2_cars = parse_car_params(read_text(os.path.join(s2, "GAME", "CARS.DTR")))
    s2_strings = menu_strings(read_text(os.path.join(s2, "LOCAL", "STRINGS.TXT")))
    team_names = ["CONDOR", "ANGELS", "WASP", "ZEUS"]
    for c in s2_cars:
        look, snd = (S2_BONUS[c["team"]] if c["slot"] == 4 else S2_LOOKS[c["slot"]])
        part = "s2_%d%d_body" % (c["team"] + 1, c["slot"] + 1)
        names = {"name": "%s %s" % (team_names[c["team"]], look), "look": look + " (engine sample %s)" % snd,
                 "part": part, "model_file": "CARS%d01 AUTO%d" % (c["team"] + 1, c["slot"] + 1)}
        data["cars"].append(unify_s2_car("S2", c, names, sizes.get(("S2", part))))
    data["misc"]["S2"] = parse_misc(read_text(os.path.join(s2, "GAME", "MISC.DTR")))
    gen = os.path.join(s2, "GEN", "CARS.DTR")
    if os.path.exists(gen):
        data["misc"]["S2"]["gen_cars_dtr"] = "GEN\\CARS.DTR: an older CAR_PARAMS without SOSPENSIONI / camera " \
                                             "(not loaded: the game reads GAME\\CARS.DTR)"
    data["misc"]["S2"]["car_names_menu"] = s2_strings.get("car_names")

    # ---- Screamer 1
    s1_cars = parse_s1_cars(read_text(os.path.join(s1, "GEN", "CARS.DTR")))
    menu = parse_s1_cardat(read_text(os.path.join(s1, "LOCAL", "CARDAT.TXT")))
    for c in s1_cars:
        m = menu[c["index"]] if c["index"] < len(menu) else {}
        part = "auto%02d" % int(c["model"][4:])
        data["cars"].append(unify_s1_car(c, m, sizes.get(("S1", part)), part))
        data["cars"][-1]["look"] = S1_LOOKS.get(c["model"], c["dtr_name"])
    s1_tracks = {}
    for n in range(1, 7):
        for var in ("", "I"):
            d = os.path.join(s1, "MAP%d%s" % (n, var))
            per = {}
            for letter in "ABCDE":
                p = os.path.join(d, "MAP%d%s.DTR" % (n, letter))
                if os.path.exists(p):
                    per[letter] = parse_s1_track_file(read_text(p))
            s1_tracks["MAP%d%s" % (n, var)] = per
    data["s1"]["tracks"] = s1_tracks
    data["s1"]["difficulty_files"] = {"A": "rookie", "B": "normal", "C": "pro", "D": "one opponent (open)",
                                      "E": "all opponents on car 12 (open)"}

    # ---- tracks and road kinds
    for game, base, names, default in (("S2", s2, S2_TRACKS, S2_DEFAULT_TYRE), ("SR", sr, SR_TRACKS, SR_DEFAULT_TYRE)):
        # Rally's STRINGS.TXT keeps Screamer 2's terrain lines (its menu shows terrain pictures).
        terr = s2_strings.get("terrain", []) if game == "S2" else []
        for n, tname in names.items():
            p = os.path.join(base, "MAP%d" % n, "MAP%dDAT.DTR" % n)
            td = parse_track_data(read_text(p))
            kinds = []
            for k in td["road_kinds"]:
                if k["id"] < 0:
                    continue
                cls, flags = surfaces.kind_class(k["name"], *k["grip"])
                k = dict(k, cls=surfaces.CLASS_KEYS[cls], flags=flags)
                kinds.append(k)
            data["tracks"].append({
                "game": game, "map": n, "name": tname, "default_tyre": TYRES[default[n]],
                "starred_tyre_column": TYRES[td["starred_tyre"]] if td["starred_tyre"] is not None else None,
                "tyre_pressure": td.get("tyre_pressure"), "fog_depth": td.get("fog_depth"),
                "smoke1_rgb": td.get("smoke1_rgb"), "smoke2_rgb": td.get("smoke2_rgb"),
                "menu_terrain": terr[n - 1] if len(terr) >= n else None, "road_kinds": kinds,
                "void_rows": [k for k in td["road_kinds"] if k["id"] < 0 and any(k["grip"])]})
    data["surface_classes"] = surfaces.class_table(data["tracks"])
    return data


def write_tables(data, out_dir=OUT_DIR, log=print):
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"units": data["units"], "cars": data["cars"]}, open(os.path.join(out_dir, "cars.json"), "w"), indent=1)
    json.dump({"units": data["units"], "classes": data["surface_classes"]},
              open(os.path.join(out_dir, "surfaces.json"), "w"), indent=1)
    json.dump({"tracks": data["tracks"], "s1": data["s1"]}, open(os.path.join(out_dir, "tracks.json"), "w"), indent=1)
    json.dump(data["misc"], open(os.path.join(out_dir, "misc.json"), "w"), indent=1)
    md = markdown(data)
    open(os.path.join(out_dir, "physics_tables.md"), "w", encoding="utf-8").write(md)
    log("  wrote cars.json, surfaces.json, tracks.json, misc.json, physics_tables.md in %s" % out_dir)


def _f(v, fmt="%.2f"):
    if v is None:
        return "-"
    return fmt % v if isinstance(v, float) else str(v)


def markdown(data):
    L = ["# Physics tables (derived from the user's game data: local only, never committed)", "",
         "Units: " + "; ".join("%s: %s" % kv for kv in data["units"].items()), "", "## Cars", "",
         "| id | name / look | file | L x W x H m | wheelbase | wheel r F/R | drive (front share) | top speed: game / world km/h / dial | accel (race) | grip global F/R | steer | brake | drittizer | susp stiff/height/travel | gears |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in data["cars"]:
        d = c.get("dims") or {}
        size = "%.2f x %.2f x %.2f" % (d["length"], d["width"], d["height"]) if d else "-"
        wr = "%.2f / %.2f" % (d.get("wheel_radius_front", 0), d.get("wheel_radius_rear", 0)) if d.get("wheel_radius_front") else "-"
        ts = c["top_speed"]
        g = c["grip"]
        s = c["suspension"] or {}
        gb = c["gearbox"]
        L.append("| %s | %s | %s | %s | %s | %s | %s (%s) | %s / %s / %s | %s (%s) | %s %s/%s | %s | %s | %s | %s | %s%s |" % (
            c["id"], "%s: %s" % (c.get("name") or c["label"], c.get("look") or ""), c.get("model_file") or "-", size,
            _f(d.get("wheelbase")), wr, c["drive"], _f(c.get("front_drive_share")),
            _f(ts["game_value"], "%g"), _f(ts["kmh_world"], "%.0f"), _f(ts["kmh_dial"], "%.0f"),
            _f(c["accel"]["game_value"], "%g"), _f(c["accel"]["in_race"], "%g"),
            _f(g["global"], "%g"), _f(g.get("front"), "%g"), _f(g.get("rear"), "%g"),
            _f(c.get("steer"), "%g"), _f(c.get("brake"), "%g"), _f(c.get("drittizer"), "%g"),
            "%s/%s/%s" % (s.get("stiffness"), s.get("height"), s.get("travel")) if s else "-",
            gb["top_gear"], " auto" if gb["automatic"] else " manual"))
    L += ["", "S1 menu (CARDAT.TXT) next to the data:", "",
          "| id | menu name | menu km/h | speedometer at maxspd | grip bar | DTR grip | accel bar | DTR accel | gearbox | ratios |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for c in data["cars"]:
        if c["game"] != "S1":
            continue
        L.append("| %s | %s | %s | %.1f | %s | %g | %s | %g | %s | %s |" % (
            c["id"], c["name"], c["top_speed"]["kmh_menu"], c["top_speed"]["kmh_dial"], c["grip"]["menu_bar"],
            c["grip"]["global"], c["accel"]["menu_bar"], c["accel"]["game_value"],
            "auto" if c["gearbox"]["automatic"] else "manual", " ".join("%g" % r for r in c["gearbox"]["ratios"])))
    L += ["", "## Surface classes (unified; grips normalised: dry asphalt slick = 1.0)", "",
          "| id | class | grip slick / rain / snow | bumpiness | smoke | dispersion | roll sound | skid sound | members |",
          "|---|---|---|---|---|---|---|---|---|"]
    for c in data["surface_classes"]:
        L.append("| %d | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            c["id"], c["key"], " / ".join("%.2f" % g for g in c["grip"]) if c["grip"] else "-",
            _f(c["bump"], "%g"), _f(c["smoke"]), _f(c["dispersion"]), _f(c["roll_sound"]), _f(c["skid_sound"]),
            ", ".join(c["members"]) or c.get("source", "")))
    L += ["", "## Road kinds per track (raw grips; '*' = the tyre the game gives AI cars by default)", ""]
    for t in data["tracks"]:
        L.append("### %s MAP%d %s (default tyre %s, DTR column mark %s, tyre pressures %s, menu terrain %s)" % (
            t["game"], t["map"], t["name"], t["default_tyre"], t["starred_tyre_column"], t["tyre_pressure"],
            t["menu_terrain"]))
        L += ["", "| id | name | class | slick | rain | snow | bump | smoke | disp | roll | skid | flags |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for k in t["road_kinds"]:
            L.append("| %d | %s | %s | %g | %g | %g | %d | %d | %d | %d | %d | %s |" % (
                k["id"], k["name"], k["cls"], k["grip"][0], k["grip"][1], k["grip"][2], k["bump"], k["smoke"],
                k["dispersion"], k["roll_sound"], k["skid_sound"], k["flags"]))
        L.append("")
    L += ["## Misc (AI and damage)", "", "```", json.dumps(data["misc"], indent=1), "```", "",
          "## Screamer 1 opponents per track file (A rookie, B normal, C pro, D / E open)", ""]
    for t, per in data["s1"]["tracks"].items():
        for letter, d in sorted(per.items()):
            opp = d.get("opponents", [])
            if not opp:
                continue
            L.append("- %s%s: track_data %s; %d opponents, max_spd %g..%g, accel %g..%g, brakes %g..%g, skill %g..%g, sband %g..%g" % (
                t, letter, d.get("track_data"), len(opp), min(o["max_spd"] for o in opp), max(o["max_spd"] for o in opp),
                min(o["accel"] for o in opp), max(o["accel"] for o in opp), min(o["brakes"] for o in opp),
                max(o["brakes"] for o in opp), min(o["skill"] for o in opp), max(o["skill"] for o in opp),
                min(o["sband"] for o in opp), max(o["sband"] for o in opp)))
    return "\n".join(L) + "\n"


def main():
    args = sys.argv[1:]
    out = args[args.index("--out") + 1] if "--out" in args else OUT_DIR
    data = build(dims="--no-dims" not in args)
    write_tables(data, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
