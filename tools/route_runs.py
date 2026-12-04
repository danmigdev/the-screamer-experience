r"""Headless runs of a route's 16 drives (the engine's --course ... --route XXXX --sim-only S, no
window, no GPU), one after the other at below-normal priority, and a summary.

    python tools\route_runs.py ROUTE [--exe build\release\bin\tse.exe] [--seconds 420]
                                     [--routes LLLL,RRRR] [--clock-scale 1.0] [--summary-only]

Logs: work\agent_routes\<route>\logs\run_<XXXX>.txt; summary: ...\logs\runs_summary.txt. Per run:
the player's checkpoints (time left before each bonus), finish (time, destination) or time out,
legs loaded / released / waited for, the largest step of the player's car beyond speed x dt at
the seams, and how many of the 10 cars reached a destination.
"""

import argparse
import itertools
import os
import re
import subprocess
import sys
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
BELOW_NORMAL = 0x00004000


def run_one(exe, course, route, seconds, log, clock_scale=1.0):
    args = [exe, "--course", course, "--route", route, "--sim-only", "%g" % seconds]
    if clock_scale != 1.0:
        args += ["--clock-scale", "%g" % clock_scale]
    t0 = time.time()
    with open(log, "w", encoding="utf-8", errors="replace") as f:
        p = subprocess.run(args, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, creationflags=BELOW_NORMAL)
    return p.returncode, time.time() - t0


def parse(log):
    text = open(log, encoding="utf-8", errors="replace").read()
    r = {"checkpoints": [], "finish": None, "timeout": None, "loads": 0, "waits": 0, "releases": 0,
         "seam_step": None, "cars_done": set(), "errors": 0, "warnings": 0}
    for m in re.finditer(r"car 0: CHECKPOINT (\S+) -> (\S+) .*?\+([\d.]+) s, ([\d.]+) s left", text):
        r["checkpoints"].append((m.group(2), float(m.group(4)) - float(m.group(3))))
    m = re.search(r"\[course\s+([\d.]+) s\] car 0: FINISH at (.+?) \((\S+)\) in ([\d.]+) s, route (.+)", text)
    if m:
        r["finish"] = (m.group(2), float(m.group(4)), m.group(5).strip())
    m = re.search(r"car 0: TIME OUT on leg (\S+) .*?, (\d+) m into it", text)
    if m:
        r["timeout"] = (m.group(1), int(m.group(2)))
    for m in re.finditer(r"car (\d+): (FINISH at|end of leg)", text):
        r["cars_done"].add(int(m.group(1)))
    r["loads"] = len(re.findall(r"loaded into slot", text))
    r["waits"] = len(re.findall(r"headless: waited", text))
    r["releases"] = len(re.findall(r"released from slot", text))
    steps = [float(x) for x in re.findall(r"at seams ([\d.]+) mm", text)]
    r["seam_step"] = max(steps) if steps else None
    r["errors"] = len(re.findall(r"\[error\]", text))
    r["warnings"] = len(re.findall(r"\[warn", text))
    m = re.search(r"Body check: .*?max ([\d.]+) mm \(car (\d+) at ([\d.]+) s\), (\d+) of (\d+) car-frames beyond", text)
    r["body"] = (float(m.group(1)), int(m.group(2)), float(m.group(3)), int(m.group(4))) if m else None
    m = re.search(r"Course \"(.+?)\": (\d+) legs", text)
    r["legs"] = int(m.group(2)) if m else 0
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("route")
    ap.add_argument("--exe", default=os.path.join(ROOT, "build", "release", "bin", "tse.exe"))
    ap.add_argument("--seconds", type=float, default=420.0)
    ap.add_argument("--routes", help="comma-separated (default: all 16 of LLLL..RRRR)")
    ap.add_argument("--clock-scale", type=float, default=1.0)
    ap.add_argument("--summary-only", action="store_true")
    a = ap.parse_args()
    base = os.path.join(ROOT, "work", "agent_routes", a.route)
    course = os.path.join(base, "legs", "course.txt")
    logs = os.path.join(base, "logs")
    os.makedirs(logs, exist_ok=True)
    routes = a.routes.split(",") if a.routes else ["".join(p) for p in itertools.product("LR", repeat=4)]
    lines = []
    for rt in routes:
        log = os.path.join(logs, "run_%s%s.txt" % (rt, "" if a.clock_scale == 1.0 else "_x%g" % a.clock_scale))
        if not a.summary_only:
            code, wall = run_one(a.exe, course, rt, a.seconds, log, a.clock_scale)
            print("%s: exit %d, %.0f s wall" % (rt, code, wall))
            sys.stdout.flush()
        if not os.path.exists(log):
            continue
        r = parse(log)
        cps = " ".join("%s:%.0f" % (leg, left) for leg, left in r["checkpoints"])
        end = ("FINISH %s %.1f s (%s)" % r["finish"]) if r["finish"] else (
            ("TIME OUT on %s at %d m" % r["timeout"]) if r["timeout"] else "no finish")
        lines.append("%s  %-55s | left before checkpoints: %s | loads %d, releases %d | seam step %s mm | "
                     "cars done %d/10 | body check %s | errors %d warnings %d" % (
                         rt, end, cps, r["loads"], r["releases"],
                         "%.1f" % r["seam_step"] if r["seam_step"] is not None else "-", len(r["cars_done"]),
                         ("max %.0f mm, %d frames over 250 (car %d at %.0f s)" % (r["body"][0], r["body"][3], r["body"][1], r["body"][2]))
                         if r["body"] else "-",
                         r["errors"], r["warnings"]))
    summary = os.path.join(logs, "runs_summary%s.txt" % ("" if a.clock_scale == 1.0 else "_x%g" % a.clock_scale))
    with open(summary, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
