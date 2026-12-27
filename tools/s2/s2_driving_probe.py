"""Repeat fixed inputs in a local development build and compare per-frame motion.

    python -B -I tools/s2/s2_driving_probe.py EXE SCENE NEW_REPORT_DIR --owner 0

These are repeatability controls for the simulator. No original-game
measurements, visual approval or handling tolerances are inferred.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from physics import ptrace
import content_index


# Invented test commands in race seconds, throttle, brake, steering.
PROBES = {
    "coast": [(0, 1, 0, 0), (4, 0, 0, 0)],
    "steer": [(0, 1, 0, 0), (3, .6, 0, -.06), (5, .6, 0, .06), (7, 0, 0, 0)],
    "brake": [(0, 1, 0, 0), (4, 0, 1, 0), (7, 0, 0, 0)],
}
SECONDS = 12
COUNTDOWN = 3
HZ = 60
SAMPLES = SECONDS * HZ + 1
FIELDS = ("v", "latVel", "yawRate", "steer", "px", "py", "pz")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def samples(path):
    # ptrace.load also reads interrupted captures for diagnosis. A repeat
    # requires the exact frame count, including the final advance.
    with path.open("rb") as stream:
        header = stream.read(20)
        if len(header) != 20:
            raise ValueError("incomplete PTRC header")
        magic, version, cars, fields, size = struct.unpack("<4s4I", header)
        if (magic, version, cars) != (b"PTRC", 1, 1) or not fields:
            raise ValueError("expected a single-car PTRC v1 trace")
        if path.stat().st_size != 20 + size + 4 * (fields + 1) * SAMPLES:
            raise ValueError("incomplete frame or unexpected sample count")
        names = stream.read(size).split(b"\0")
        if len(names) != fields + 1 or names[-1] or not all(names[:-1]) or len(set(names)) != len(names):
            raise ValueError("invalid or duplicate field names")
    trace = ptrace.load(path)
    if not set(FIELDS) <= trace["idx"].keys() or not np.isfinite(trace["d"]).all():
        raise ValueError("missing or nonfinite measurements")
    clock = np.maximum(0, np.arange(1, SAMPLES + 1) / HZ - COUNTDOWN)
    if not np.allclose(trace["t"], clock, rtol=0, atol=1e-6):
        raise ValueError("trace is off the fixed simulation clock")
    return np.column_stack([ptrace.col(trace, field)[:, 0] for field in FIELDS]).astype(np.float64)


def compare(runs):
    if len(runs) < 2:
        raise ValueError("at least two repetitions required")
    if len({r["input"] for r in runs}) != 1:
        raise ValueError("input histories differ")
    a = np.stack([r["data"] for r in runs])
    delta = np.max(np.abs(a[1:] - a[0]), axis=(0, 1))
    spread = np.max(np.var(a, axis=0), axis=0)
    return dict(passed=bool(np.all(delta == 0)) and len({r["trace"] for r in runs}) == 1,
                max_abs_delta=dict(zip(FIELDS, delta.tolist())),
                max_population_variance=dict(zip(FIELDS, spread.tolist())),
                peak_speed_m_s=float(a[:, :, 0].max()), final_speed_m_s=float(a[0, -1, 0]),
                input_sha256=runs[0]["input"], traces=[r["trace"] for r in runs])


def attempt(exe, scene, owner, commands):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        script = folder / "controls.txt"
        script.write_text("".join(" ".join(map(str, row)) + "\n" for row in commands), encoding="ascii")
        controls = digest(script)
        env = os.environ.copy()
        for key in ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"):
            env[key] = tmp
        trace = folder / "motion.bin"
        proc = subprocess.run([exe, "--track", scene, "--player-car", str(owner), "--player-slot", "0",
                               "--input-script", script, "--laps", "1", "--opponents", "0",
                               "--sim-only", str(SECONDS), "--physics-trace", trace,
                               "--music", "off", "--settings", "local.json", "--records", "records.json",
                               "--ghost-dir", "ghosts"], cwd=folder, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=120)
        if proc.returncode or b"[error]" in proc.stdout.lower() or b"input script" not in proc.stdout:
            raise ValueError(f"scripted drive failed (exit {proc.returncode})")
        if digest(script) != controls:
            raise ValueError("input script changed during the run")
        return dict(input=controls, data=samples(trace), trace=digest(trace))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("exe", type=Path)
    parser.add_argument("scene", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--owner", type=int, required=True)
    parser.add_argument("--repeat", type=int, default=2)
    args = parser.parse_args(argv)
    if args.repeat < 2 or args.out.exists():
        parser.error("use at least two repetitions and a new output directory")
    exe, scene = args.exe.resolve(), args.scene.resolve()
    report = dict(scope="single-car simulator repeatability", owner=args.owner, repetitions=args.repeat,
                  samples=SAMPLES, hz=HZ, countdown_s=COUNTDOWN, seconds=SECONDS, controls=PROBES,
                  units=dict(v="m/s", latVel="m/s", yawRate="rad/s", steer="rad", px="m", py="m", pz="m"),
                  results={}, errors=[])
    try:
        if args.owner not in content_index.read_header(scene, outline=False)["model_by_owner"]:
            raise ValueError("unavailable car owner")
        report.update(exe=digest(exe), scene=digest(scene))
        for name, commands in PROBES.items():
            report["results"][name] = compare([attempt(exe, scene, args.owner, commands)
                                                for _ in range(args.repeat)])
        if (digest(exe), digest(scene)) != (report["exe"], report["scene"]):
            raise ValueError("engine or scene changed during comparison")
    except (OSError, ValueError, struct.error, subprocess.SubprocessError) as exc:
        report["errors"].append(str(exc))
    report["passed"] = not report["errors"] and all(r["passed"] for r in report["results"].values())
    args.out.mkdir(parents=True)
    (args.out / "probe.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(report["scope"], "PASS" if report["passed"] else "FAIL", *report["errors"])
    return int(not report["passed"])


if __name__ == "__main__":
    sys.exit(main())
