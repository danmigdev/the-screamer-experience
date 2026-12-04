"""Headless multiplayer tests: several OpenScreamerRTX processes on 127.0.0.1 (--sim-only, no
window, no GPU), then an analysis of their logs and traces (--trace CSV).

    python tools/net_test.py pair    [--out DIR]   host + 1 client (+ one with another track: refused)
    python tools/net_test.py three   [--out DIR]   host + 2 clients; client 2 quits without a
                                                   goodbye (host timeout) and rejoins mid-race
    python tools/net_test.py lossy   [--out DIR]   host + 2 clients, --net-sim 5,40 everywhere
    python tools/net_test.py analyse --out DIR     analyse an earlier run again

Measures: countdown synchronisation (wall time at which every process' race clock crossed
zero), race clock agreement between the processes, and how well the cars a process shows
interpolated (remote cars) agree with where their owner had them `delay` earlier.
"""

import argparse
import csv
import os
import re
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BELOW_NORMAL = 0x00004000
CREATE_NO_WINDOW = 0x08000000


def scenarios(port):
    host = f"127.0.0.1:{port}"
    common = ["--track", r"work\MAP1.scrm", "--autopilot"]
    return {
        "pair": [
            ("host", 0.0, common + ["--host", host, "--autostart", "2", "--sim-only", "62"]),
            ("c1", 1.0, common + ["--join", host, "--sim-only", "58"]),
            # another track: refused (exit code 3)
            ("wrongtrack", 2.0, ["--track", r"work\MAP2.scrm", "--join", host, "--sim-only", "5"]),
        ],
        "three": [
            ("host", 0.0, common + ["--host", host, "--autostart", "3", "--sim-only", "80"]),
            ("c1", 1.0, common + ["--join", host, "--sim-only", "75"]),
            ("c2", 1.5, common + ["--join", host, "--sim-only", "32", "--net-no-bye"]),
            ("c2b", 45.0, common + ["--join", host, "--sim-only", "30"]),
        ],
        "lossy": [
            ("host", 0.0, common + ["--host", host, "--autostart", "3", "--sim-only", "62", "--net-sim", "5,40"]),
            ("c1", 1.0, common + ["--join", host, "--sim-only", "58", "--net-sim", "5,40"]),
            ("c2", 1.5, common + ["--join", host, "--sim-only", "58", "--net-sim", "5,40"]),
        ],
    }


def run(name, out, exe, port):
    procs = scenarios(port)[name]
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    running = []
    for tag, delay, args in sorted(procs, key=lambda p: p[1]):
        while time.time() - t0 < delay:
            time.sleep(0.05)
        trace = os.path.join(out, f"{tag}.csv")
        log = open(os.path.join(out, f"{tag}.log"), "w")
        cmd = [exe] + args + ["--trace", trace]
        print(f"[{time.time() - t0:5.1f} s] start {tag}: {' '.join(args)}", flush=True)
        p = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                             creationflags=BELOW_NORMAL | CREATE_NO_WINDOW)
        running.append((tag, p, log))
    for tag, p, log in running:
        p.wait()
        log.close()
        print(f"[{time.time() - t0:5.1f} s] {tag} exited with {p.returncode}", flush=True)


# ---- analysis ------------------------------------------------------------------------------

class Trace:
    def __init__(self, path):
        with open(path, newline="") as f:
            rows = list(csv.reader(f))
        head, rows = rows[0], rows[1:]
        self.cars = (len(head) - 4) // 5
        self.wall = np.array([float(r[0]) for r in rows])
        self.clock = np.array([float(r[1]) for r in rows])
        self.phase = np.array([int(r[2]) for r in rows])
        self.local = np.array([int(r[3]) for r in rows])
        self.kind = np.array([[r[4 + 5 * k] for k in range(self.cars)] for r in rows])
        self.pos = np.array([[[float(r[5 + 5 * k + i]) for i in range(3)] for k in range(self.cars)] for r in rows])
        self.delay = np.array([[float(r[8 + 5 * k]) for k in range(self.cars)] for r in rows]) / 1000.0


def interp_pos(t, ts, ps):
    return np.stack([np.interp(t, ts, ps[:, i]) for i in range(3)], axis=-1)


def jumps(ts, ps, limit=8.0):
    """Wall times of teleports (reset, take-over) in a trajectory."""
    d = np.linalg.norm(np.diff(ps, axis=0), axis=1)
    return ts[1:][d > limit]


def stats(v):
    v = np.asarray(v)
    if v.size == 0:
        return "n=0"
    return (f"n={v.size} mean {v.mean():.3f} median {np.median(v):.3f} p95 {np.percentile(v, 95):.3f} "
            f"max {v.max():.3f}")


def analyse(out):
    logs = {os.path.splitext(f)[0]: open(os.path.join(out, f), errors="replace").read()
            for f in sorted(os.listdir(out)) if f.endswith(".log")}
    traces = {os.path.splitext(f)[0]: Trace(os.path.join(out, f))
              for f in sorted(os.listdir(out)) if f.endswith(".csv")}
    report = []

    def say(s=""):
        print(s)
        report.append(s)

    say(f"# Network test {os.path.basename(out)}")
    say()
    say("## Events")
    pat = re.compile(r"\[(?:race|net)\] (?:GO|countdown started|joined|player joined|player P\d.*(?:left|timed out)|"
                     r".*rejected|the host refused|"
                     r"host timed out|the host closed|lost the host|.*took over|P\d lap|P\d finished|summary|"
                     r"leaving without|interpolation delay|simulating)")
    for tag, text in logs.items():
        for line in text.splitlines():
            if pat.search(line):
                say(f"- {tag}: {line.split('] ', 1)[-1].strip()}")
    say()

    say("## Countdown synchronisation (wall time at which each race clock crossed zero)")
    zero = {}
    for tag, text in logs.items():
        m = re.search(r"GO: race clock [-\d.]+ s at wall [\d.]+ s -> clock zero at wall ([\d.]+) s", text)
        if m:
            zero[tag] = float(m.group(1))
    if "host" in zero:
        for tag, z in zero.items():
            if tag != "host":
                say(f"- {tag}: {1000.0 * (z - zero['host']):+.2f} ms vs the host")
    say()

    host = traces.get("host")
    if host is None:
        return report
    hrace = host.phase == 2
    say("## Race clock agreement with the host (client clock - host clock at the same wall time, ms)")
    for tag, tr in traces.items():
        if tag == "host":
            continue
        sel = (tr.phase == 2) & np.any(tr.kind == "R", axis=1)  # connected and racing
        sel &= (tr.wall > host.wall[hrace][0]) & (tr.wall < host.wall[hrace][-1])
        diff = 1000.0 * (tr.clock[sel] - np.interp(tr.wall[sel], host.wall[hrace], host.clock[hrace]))
        if diff.size:
            say(f"- {tag}: mean {diff.mean():+.2f}, std {diff.std():.2f}, max |{np.abs(diff).max():.2f}|, "
                f"n={diff.size}")
    say()

    # Owners: the process driving a car (kind L), else the host's AI (kind A).
    say("## Remote cars: shown position vs the owner's position `delay` earlier (same wall clock), metres")
    say("Columns: error = |shown(w) - owner(w - delay)|; naive = |shown(w) - owner(w)| (what the delay costs); "
        "lag = best-fitting age of the shown position (ms).")
    owners = {}
    for tag, tr in traces.items():
        for k in range(tr.cars):
            sel = tr.kind[:, k] == "L"
            if tag == "host":
                sel |= tr.kind[:, k] == "A"
            owners.setdefault(k, []).append((tag, tr, sel))
    for obs_tag, obs in traces.items():
        for k in range(obs.cars):
            rows = np.where((obs.kind[:, k] == "R") & (obs.phase == 2))[0]
            if rows.size == 0:
                continue
            errs, naive, lags = [], [], []
            for tag, tr, sel in owners[k]:
                if tag == obs_tag or sel.sum() < 2:
                    continue
                ts, ps = tr.wall[sel], tr.pos[sel, k]
                gap = np.diff(ts)
                # Rows of the observer inside this owner's driving span (no gaps > 0.5 s).
                w = obs.wall[rows] - obs.delay[rows, k]
                inside = (w > ts[0] + 0.05) & (w < ts[-1] - 0.05)
                for g in np.where(gap > 0.5)[0]:
                    inside &= ~((w > ts[g]) & (w < ts[g + 1]))
                for j in jumps(ts, ps):
                    inside &= np.abs(w - j) > 0.6
                for j in jumps(obs.wall[rows], obs.pos[rows, k]):
                    inside &= np.abs(obs.wall[rows] - j) > 0.6
                r = rows[inside]
                if r.size == 0:
                    continue
                shown = obs.pos[r, k]
                errs.append(np.linalg.norm(shown - interp_pos(obs.wall[r] - obs.delay[r, k], ts, ps), axis=1))
                naive.append(np.linalg.norm(shown - interp_pos(obs.wall[r], ts, ps), axis=1))
                taus = np.arange(0.0, 0.45, 0.002)
                for i in r[::15]:
                    d = [np.linalg.norm(obs.pos[i, k] - interp_pos(obs.wall[i] - tau, ts, ps)) for tau in taus]
                    lags.append(1000.0 * taus[int(np.argmin(d))])
            if not errs:
                continue
            e, n = np.concatenate(errs), np.concatenate(naive)
            who = "host car" if k == 0 else ("player" if any(
                (tr.kind[:, k] == "L").any() for t, tr in traces.items() if t != "host") else "AI")
            delay = 1000.0 * np.median(obs.delay[rows, k])
            say(f"- {obs_tag} shows car {k} ({who}, delay {delay:.0f} ms): error {stats(e)}; naive median "
                f"{np.median(n):.2f}; lag median {np.median(lags):.0f} ms; frames > 1 m: {(e > 1.0).sum()}")
    say()
    with open(os.path.join(out, "report.md"), "w") as f:
        f.write("\n".join(report) + "\n")
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=["pair", "three", "lossy", "analyse"])
    ap.add_argument("--out", default=None)
    ap.add_argument("--exe", default=os.path.join(ROOT, "build", "release", "bin", "tse.exe"))
    ap.add_argument("--port", type=int, default=27611)
    a = ap.parse_args()
    if a.scenario != "analyse":
        out = a.out or os.path.join(ROOT, "work", "agent_multiplayer", f"net_{a.scenario}")
        run(a.scenario, out, a.exe, a.port)
    else:
        out = a.out
    analyse(out)


if __name__ == "__main__":
    sys.exit(main())
