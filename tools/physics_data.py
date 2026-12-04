r"""Loader of the unified physics tables (tools/physics_decode.py writes them to
work\agent_physdata\: derived from the user's game data, never committed).

    from physics_data import load
    pd = load()                       # decodes on the fly when the JSON files are missing
    pd.car("SR:0.4")                  # the Rally bonus car (game:team.slot; Screamer 1: "S1:3")
    pd.cars_of("S2")                  # every Screamer 2 car record
    pd.surface_class("gravel")        # unified class: grips (slick, rain, snow; dry asphalt = 1),
                                      # bumpiness, smoke, dispersion, sounds
    pd.track("SR", 1)                 # Wales: default tyre, tyre pressures, road kinds
    pd.kind_grip("SR", 1, 36, "rain") # a road kind's grip, normalised
    pd.misc["SR"]["skills"]           # AI rubber band rows (Pro / Normal / Rookie)

    python -I tools\physics_data.py [summary|cars|surfaces|tracks|check [--out FILE]]

Car record (cars.json): game, id, team, slot, bonus, name, look, model_file, export_part, dims
(metres at the export scale: length, width, height, wheelbase, track_front / rear,
wheel_radius_front / rear), drive (FWD / RWD / 4WD), front_drive_share, top_speed (game_value,
race_value, kmh_world, ms_world, kmh_dial), accel (game_value, in_race, menu_bar), grip (global,
front, rear, menu_bar), steer, brake, drittizer, suspension (stiffness, height, travel),
gearbox (automatic, top_gear, max_rpm, ratios), camera, raw (the original fields).
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:  # python -I leaves the script's directory off sys.path
    sys.path.insert(0, HERE)
DEFAULT_DIR = os.path.join(ROOT, "work", "agent_physdata")
TYRES = ("slick", "rain", "snow")


class PhysicsData:
    def __init__(self, cars, classes, tracks, s1, misc, units):
        self.cars, self.surface_classes, self.tracks = cars, classes, tracks
        self.s1, self.misc, self.units = s1, misc, units
        self._cars = {c["id"]: c for c in cars}
        self._classes = {c["key"]: c for c in classes}
        self._classes.update({c["id"]: c for c in classes})
        self._tracks = {(t["game"], t["map"]): t for t in tracks}

    def car(self, cid):
        return self._cars[cid]

    def cars_of(self, game, with_model=True):
        return [c for c in self.cars if c["game"] == game and (c.get("has_model", True) or not with_model)]

    def surface_class(self, key):
        """Class by key ("gravel") or id."""
        return self._classes[key]

    def track(self, game, n):
        return self._tracks[(game, n)]

    def kind(self, game, n, kind_id):
        for k in self.track(game, n)["road_kinds"]:
            if k["id"] == kind_id:
                return k
        raise KeyError((game, n, kind_id))

    def kind_grip(self, game, n, kind_id, tyre="slick"):
        """Normalised grip (dry asphalt slick = 1.0) of a road kind with a tyre type."""
        ref = self.surface_classes[0]["reference_slick_grip"]
        return self.kind(game, n, kind_id)["grip"][TYRES.index(tyre)] / ref


def load(path=DEFAULT_DIR, decode_if_missing=True):
    files = [os.path.join(path, f) for f in ("cars.json", "surfaces.json", "tracks.json", "misc.json")]
    if not all(os.path.exists(f) for f in files):
        if not decode_if_missing:
            raise FileNotFoundError("no decoded tables in %s (run tools/physics_decode.py)" % path)
        import physics_decode
        d = physics_decode.build(dims=False, log=lambda *_: None)
        return PhysicsData(d["cars"], d["surface_classes"], d["tracks"], d["s1"], d["misc"], d["units"])
    cars = json.load(open(files[0]))
    classes = json.load(open(files[1]))
    tracks = json.load(open(files[2]))
    misc = json.load(open(files[3]))
    return PhysicsData(cars["cars"], classes["classes"], tracks["tracks"], tracks.get("s1", {}), misc, cars.get("units", {}))


def _ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = _ranks(a), _ranks(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return cov / (va * vb) if va and vb else 0.0


# Expected grip order of the surfaces (the plan): each class should not out-grip the one before.
EXPECTED_ORDER = ["asphalt", "cobbles", "gravel", "dirt", "grass", "mud", "snow"]


def checks(pd):
    """Sanity checks against the originals' menus and the expected surface order. -> lines."""
    out = []
    s1 = [c for c in pd.cars if c["game"] == "S1"]
    diff = [abs(c["top_speed"]["kmh_dial"] - c["top_speed"]["kmh_menu"]) for c in s1]
    out.append("S1 top speed: menu km/h vs speedometer at maxspd (maxspd * 340 / 21000): max difference %.1f km/h "
               "over %d cars; Spearman %.3f" % (max(diff), len(s1), spearman(
                   [c["top_speed"]["kmh_menu"] for c in s1], [c["top_speed"]["game_value"] for c in s1])))
    out.append("S1 acceleration: menu bar vs CARS_DATA accel, Spearman %.3f (bars %s, accel %s)" % (
        spearman([c["accel"]["menu_bar"] for c in s1], [c["accel"]["game_value"] for c in s1]),
        [c["accel"]["menu_bar"] for c in s1[::2]], [c["accel"]["game_value"] for c in s1[::2]]))
    out.append("S1 grip: menu bar vs CARS_DATA grip, Spearman %.3f (bars %s, grip %s): the bars are not the "
               "grip field alone" % (
                   spearman([c["grip"]["menu_bar"] for c in s1], [c["grip"]["global"] for c in s1]),
                   [c["grip"]["menu_bar"] for c in s1[::2]], [c["grip"]["global"] for c in s1[::2]]))
    for game in ("SR", "S2"):
        cars = [c for c in pd.cars if c["game"] == game and c.get("has_model", True)]
        by_speed = sorted(cars, key=lambda c: -c["top_speed"]["game_value"])
        by_acc = sorted(cars, key=lambda c: -c["accel"]["game_value"])
        out.append("%s top speed order: %s" % (game, ", ".join("%s %s %.0f km/h" % (
            c["id"], c["drive"], c["top_speed"]["kmh_world"]) for c in by_speed[:8])))
        out.append("%s ACCELERAZIONE order (overwritten with 1.0 at race start): %s" % (game, ", ".join(
            "%s %g" % (c["id"], c["accel"]["game_value"]) for c in by_acc[:8])))
    ref = pd.surface_classes[0]["reference_slick_grip"]
    for t, tyre in ((0, "slick"), (1, "rain"), (2, "snow")):
        g = {k: pd.surface_class(k)["grip"][t] for k in EXPECTED_ORDER}
        bad = [(a, b) for a, b in zip(EXPECTED_ORDER, EXPECTED_ORDER[1:]) if g[b] > g[a] + 1e-9]
        out.append("surface classes with %s tyres: %s; out of order: %s" % (
            tyre, " > ".join("%s %.2f" % (k, g[k]) for k in EXPECTED_ORDER), bad or "none"))
    viol = []
    for tr in pd.tracks:
        ks = [k for k in tr["road_kinds"] if k["cls"] in EXPECTED_ORDER]
        for a in ks:
            for b in ks:
                ia, ib = EXPECTED_ORDER.index(a["cls"]), EXPECTED_ORDER.index(b["cls"])
                if ia < ib and b["grip"][0] > a["grip"][0]:
                    viol.append("%s MAP%d: %s %.2f < %s %.2f (slick)" % (tr["game"], tr["map"], a["name"], a["grip"][0],
                                                                         b["name"], b["grip"][0]))
    out.append("within-track slick order violations: %d%s" % (len(viol), (": " + "; ".join(viol)) if viol else ""))
    match = [(t["game"], t["map"], t["default_tyre"], t["starred_tyre_column"]) for t in pd.tracks]
    for game in ("S2", "SR"):
        m = [x for x in match if x[0] == game]
        out.append("%s default tyre (executable table) vs the DTR's '*' column: %d of %d match (%s)" % (
            game, sum(1 for x in m if x[2] == x[3]), len(m), ", ".join("MAP%d %s/%s" % (x[1], x[2], x[3]) for x in m)))
    out.append("grip reference (dry asphalt slick median) = %.2f" % ref)
    return out


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "summary"
    pd = load()
    if what == "check":
        lines = checks(pd)
        print("\n".join(lines))
        if "--out" in sys.argv:
            with open(sys.argv[sys.argv.index("--out") + 1], "w", encoding="utf-8") as f:
                f.write("".join("- %s\n" % x for x in lines))
        return 0
    if what in ("summary", "cars"):
        for c in pd.cars:
            if not c.get("has_model", True):
                continue
            d = c.get("dims") or {}
            print("%-8s %-34s %-4s top %6.1f km/h (world) grip %.2f accel %s len %.2f m" % (
                c["id"], (c.get("name") or c["label"])[:34], c["drive"], c["top_speed"]["kmh_world"],
                c["grip"]["global"], c["accel"]["game_value"], d.get("length", 0.0)))
    if what in ("summary", "surfaces"):
        for s in pd.surface_classes:
            g = s.get("grip")
            print("%2d %-15s grip %s bump %s smoke %s" % (s["id"], s["key"], " ".join("%.2f" % x for x in g) if g else "-",
                                                          s.get("bump"), s.get("smoke")))
    if what == "tracks":
        for t in pd.tracks:
            print("%s MAP%d %-12s tyre %-5s kinds %s" % (t["game"], t["map"], t["name"], t["default_tyre"],
                                                         ", ".join("%d %s" % (k["id"], k["cls"]) for k in t["road_kinds"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
