"""Repeat fixed inputs in a local development build and compare per-frame motion.

    python -B -I tools/s2/s2_driving_probe.py EXE SCENE NEW_REPORT_DIR --owner 0 [--compare-rendered]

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


def read_trace(path, cars, samples, required):
    """Return a complete PTRC recording, first frame offset and byte stride."""
    # ptrace.load also reads interrupted captures for diagnosis. A repeat
    # requires the exact frame count, including the final advance.
    with path.open("rb") as stream:
        header = stream.read(20)
        if len(header) != 20:
            raise ValueError("incomplete PTRC header")
        magic, version, count, fields, size = struct.unpack("<4s4I", header)
        if (magic, version, count) != (b"PTRC", 1, cars) or not fields:
            grid = "single-car" if cars == 1 else f"{cars}-car"
            raise ValueError(f"expected a {grid} PTRC v1 trace")
        stride = 4 * (cars * fields + 1)
        if path.stat().st_size != 20 + size + stride * samples:
            raise ValueError("incomplete frame or unexpected sample count")
        names = stream.read(size).split(b"\0")
        if len(names) != fields + 1 or names[-1] or not all(names[:-1]) or len(set(names)) != len(names):
            raise ValueError("invalid or duplicate field names")
    trace = ptrace.load(path)
    if not set(required) <= trace["idx"].keys() or not np.isfinite(trace["d"]).all():
        raise ValueError("missing or nonfinite measurements")
    return trace, 20 + size, stride


def capture(path, *, rendered=False):
    start = int(rendered)
    trace, offset, stride = read_trace(path, 1, SAMPLES + start, FIELDS)
    raw = path.read_bytes()
    full_hash = hashlib.sha256(raw).hexdigest()
    if rendered:
        # Lighting setup calls Update(0) once before the rendered race loop.
        # Account for that one frozen pose only if the entire first record
        # is repeated at the start of the countdown.
        if (trace["t"][0] != 0 or
                raw[offset:offset + stride] != raw[offset + stride:offset + 2 * stride]):
            raise ValueError("unexpected rendered setup pose")
        raw = raw[:offset] + raw[offset + stride:]
    clock = np.maximum(0, np.arange(1, SAMPLES + 1) / HZ - COUNTDOWN)
    if not np.allclose(trace["t"][start:], clock, rtol=0, atol=1e-6):
        raise ValueError("trace is off the fixed simulation clock")
    data = np.column_stack([ptrace.col(trace, field)[start:, 0] for field in FIELDS]).astype(np.float64)
    return dict(data=data, trace=hashlib.sha256(raw).hexdigest(), raw_trace=full_hash)


def samples(path):
    return capture(path)["data"]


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


def attempt(exe, scene, owner, commands, *, rendered=False):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        script = folder / "controls.txt"
        script.write_text("".join(" ".join(map(str, row)) + "\n" for row in commands), encoding="ascii")
        controls = digest(script)
        env = os.environ.copy()
        for key in ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"):
            env[key] = tmp
        trace = folder / "motion.bin"
        mode = ["--sim-only", str(SECONDS)]
        startup = None
        if rendered:
            mode = ["--frames", str(SAMPLES), "--width", "640", "--height", "360",
                    "--mode", "off", "--no-rt", "--no-streamline", "--no-vsync"]
            if os.name == "nt":
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startup.wShowWindow = subprocess.SW_HIDE
        proc = subprocess.run([exe, "--track", scene, "--player-car", str(owner), "--player-slot", "0",
                               "--input-script", script, "--laps", "1", "--opponents", "0",
                               *mode, "--physics-trace", trace,
                               "--music", "off", "--settings", "local.json", "--records", "records.json",
                               "--ghost-dir", "ghosts"], cwd=folder, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=180 if rendered else 120, startupinfo=startup)
        if proc.returncode or b"[error]" in proc.stdout.lower():
            raise ValueError(f"scripted drive failed (exit {proc.returncode})")
        if rendered and f"Rendered {SAMPLES} frames,".encode() not in proc.stdout:
            raise ValueError("renderer did not confirm the requested frame count")
        # LoadScript skips malformed rows and succeeds if even one row survives.
        lines = proc.stdout.splitlines()
        receipts = [line for line in lines if line.startswith(b"[info]  Input script ")]
        if receipts != [f"[info]  Input script {script}: {len(commands)} lines".encode("utf-8")]:
            raise ValueError("engine did not confirm the complete input script")
        starts = [line for line in lines if line.startswith(b"[info]  [race] single player,")]
        if starts != [b"[info]  [race] single player, 1 laps, 1 cars, input script"]:
            raise ValueError("engine did not confirm one scripted solo race")
        if digest(script) != controls:
            raise ValueError("input script changed during the run")
        return dict(input=controls, **capture(trace, rendered=rendered))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("exe", type=Path)
    parser.add_argument("scene", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--owner", type=int, required=True)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--compare-rendered", action="store_true",
                        help="also compare one fixed-step GPU run per probe against the first headless run")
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
        if args.compare_rendered:
            report["rendered"] = dict(frames=SAMPLES, setup_samples=1, results={})
        for name, commands in PROBES.items():
            runs = [attempt(exe, scene, args.owner, commands) for _ in range(args.repeat)]
            report["results"][name] = compare(runs)
            if args.compare_rendered:
                rendered = attempt(exe, scene, args.owner, commands, rendered=True)
                result = compare([runs[0], rendered])
                result["raw_rendered_sha256"] = rendered["raw_trace"]
                report["rendered"]["results"][name] = result
        if (digest(exe), digest(scene)) != (report["exe"], report["scene"]):
            raise ValueError("engine or scene changed during comparison")
    except (OSError, ValueError, struct.error, subprocess.SubprocessError) as exc:
        report["errors"].append(str(exc))
    report["passed"] = not report["errors"] and all(r["passed"] for r in report["results"].values())
    if args.compare_rendered and report["passed"]:
        report["passed"] = all(r["passed"] for r in report["rendered"]["results"].values())
    args.out.mkdir(parents=True)
    (args.out / "probe.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(report["scope"], "PASS" if report["passed"] else "FAIL", *report["errors"])
    return int(not report["passed"])


if __name__ == "__main__":
    sys.exit(main())
