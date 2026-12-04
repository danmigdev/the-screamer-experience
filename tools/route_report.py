r"""Markdown tables of the world routes for the plan: per leg its name, region, source (game and
track), original section, kit, length and clock (from the exported course), dressing landmarks;
per route the check and headless-run summary.

    python tools\route_report.py [usa europe asia samerica africa] > table.md
"""

import json
import os
import re
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import world_sources  # noqa: E402


def section_text(leg):
    out = []
    for s in leg.get("segments") or []:
        if "section" in s:
            out.append("%d..%d%s" % (s["section"][0], s["section"][1], " rev" if s.get("reverse") else ""))
    return ", ".join(out)


def route_table(name):
    spec = json.load(open(os.path.join(TOOLS, "route_layouts", name + ".json")))
    legs_dir = os.path.join(ROOT, "work", "agent_routes", name, "legs")
    summ = {}
    p = os.path.join(legs_dir, "route_summary.json")
    if os.path.exists(p):
        summ = json.load(open(p))
    lines = ["### %s (%s)" % (spec.get("title", name), name), "",
             "Start: %s. Cars: %s." % (spec["start"]["name"], world_sources.label(spec["legs"][0]["library"]).split(" (")[0]),
             "",
             "| leg | name | region | source | section | kit | length | clock | kit landmarks |",
             "|---|---|---|---|---|---|---|---|---|"]
    for leg in spec["legs"]:
        lid = leg["id"]
        s = summ.get(lid, {})
        dj = os.path.join(legs_dir, lid + "_dressing.json")
        marks = ", ".join(json.load(open(dj)).get("landmarks", [])) if os.path.exists(dj) else ""
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            lid, leg["name"], leg.get("region", ""), world_sources.label(leg["library"]), section_text(leg),
            leg.get("kit") or "-", ("%.0f m" % s["length_m"]) if s else "-", ("%.1f s" % s["time_s"]) if s else "-",
            marks or "-"))
    check = os.path.join(ROOT, "work", "agent_routes", name, "check_course.txt")
    if os.path.exists(check):
        text = open(check, encoding="utf-8", errors="replace").read().splitlines()
        legs_ok = sum(1 for t in text if re.match(r"\d-\d\.scrm", t) and t.endswith("| OK"))
        seams = [t for t in text if t.startswith("seam")]
        seams_ok = sum(1 for t in seams if t.endswith("| OK"))
        lines += ["", "track_check --course: %d of 15 legs OK, %d of %d seams OK." % (legs_ok, seams_ok, len(seams))]
        for t in text:
            if (re.match(r"\d-\d\.scrm", t) or t.startswith("seam")) and not t.endswith("| OK"):
                lines.append("- %s: %s" % (t.split()[0] if not t.startswith("seam") else " ".join(t.split()[:4]),
                                           t.split("| ")[-1]))
    runs = os.path.join(ROOT, "work", "agent_routes", name, "logs", "runs_summary.txt")
    if os.path.exists(runs):
        rows = [r for r in open(runs, encoding="utf-8").read().splitlines() if r.strip()]
        fin = [re.search(r"FINISH (.+?) ([\d.]+) s", r) for r in rows]
        times = [float(m.group(2)) for m in fin if m]
        dests = sorted(set(m.group(1) for m in fin if m))
        lefts = [float(x) for r in rows for x in re.findall(r":(\d+)", r.split("left before checkpoints:")[1].split("|")[0])] \
            if rows else []
        steps = [float(x) for r in rows for x in re.findall(r"seam step ([\d.]+) mm", r)]
        cars = [int(x) for r in rows for x in re.findall(r"cars done (\d+)/10", r)]
        body = [int(x) for r in rows for x in re.findall(r"(\d+) frames over 250", r)]
        lines += ["", "Headless runs (`--sim-only 420`, 16 routes): %d finished%s; destinations reached: %s; "
                  "%s s left before checkpoint bonuses; seam steps <= %.1f mm; cars finishing %s of 10; "
                  "body check: %d runs with car-frames over 250 mm (max %d frames)." % (
                      len(times), (", %.1f..%.1f s" % (min(times), max(times))) if times else "",
                      ", ".join(dests), ("%d..%d" % (min(lefts), max(lefts))) if lefts else "-",
                      max(steps) if steps else 0.0, ("%d..%d" % (min(cars), max(cars))) if cars else "-",
                      sum(1 for b in body if b), max(body) if body else 0)]
    return "\n".join(lines)


def gpu_commands(name, route="LRLR"):
    """Screenshot and video commands for the GPU turn, at the times of the headless run of
    `route` (fixed 1/60 s steps; --route picks the arms, so the same times hold on screen)."""
    log = os.path.join(ROOT, "work", "agent_routes", name, "logs", "run_%s.txt" % route)
    if not os.path.exists(log):
        return "(%s: no headless run of %s)" % (name, route)
    text = open(log, encoding="utf-8", errors="replace").read()
    cps = [(float(m.group(1)), m.group(2), m.group(3)) for m in
           re.finditer(r"\[course\s+([\d.]+) s\] car 0: CHECKPOINT (\S+) -> (\S+)", text)]
    dec = [(float(m.group(1)), m.group(2)) for m in
           re.finditer(r"\[course\s+([\d.]+) s\] car 0: decision point of (\S+?):", text)]
    fin = re.search(r"\[course\s+([\d.]+) s\] car 0: FINISH", text)
    shot = "--frames 30 --width 1920 --height 1080 --screenshot work\\agent_routes\\shots\\%s_%%s.png" % name
    base = "%%EXE%% --route-set %s --route %s" % (name, route)
    out = ["rem %s, route %s: checkpoints %s; finish %s" % (
        name, route, ", ".join("%s->%s %.1f s" % (a, b, t) for t, a, b in cps), "%.1f s" % float(fin.group(1)) if fin else "-")]
    out.append("%s --time 1 %s" % (base, shot % "map_start"))
    out.append("%s --time 15 %s" % (base, shot % "leg_1-1"))
    for t, lid in dec[:1]:
        out.append("%s --time %.0f %s" % (base, t - 2, shot % ("fork_panel_" + lid)))
    for t, a, b in cps:
        out.append("%s --time %.1f %s" % (base, t - 3.0, shot % ("gate_%s_%s" % (a, b))))
        out.append("%s --time %.1f %s" % (base, t + 0.5, shot % ("seam_%s_%s" % (a, b))))
        out.append("%s --time %.0f %s" % (base, t + 20, shot % ("leg_" + b)))
    if fin:
        out.append("%s --time %.0f %s" % (base, float(fin.group(1)) + 2, shot % "finish"))
    t0 = cps[1][0] - 7.0 if len(cps) > 1 else 20.0
    out.append("%s --time %.1f --frames 900 --record docs\\videos\\%%STAMP%%_world-routes_%s.mp4 --width 1920 --height 1080" % (
        base, t0, name))
    return "\n".join(out)


def main():
    args = sys.argv[1:]
    if args and args[0] == "--gpu":
        names = args[1:] or ["usa", "europe", "asia", "samerica", "africa"]
        print("\n\n".join(gpu_commands(n) for n in names))
        return 0
    names = args or ["usa", "europe", "asia", "samerica", "africa"]
    print("\n\n".join(route_table(n) for n in names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
