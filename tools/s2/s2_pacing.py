"""Reconcile a fixed-length driving capture with its sampled memory and optional trace.

    python -B -I tools/s2/s2_pacing.py RUN [--compare REPEAT]

Use the local QA files frames.csv, resources.csv, run.log and summary.json.
An optional gpuLocalMiB column measures the renderer's local GPU segment.
The optional final cpuMs column is cumulative process CPU time. Provide
render_window_s as [start, end] in the resource sampler's clock.
The driver version belongs in the summary as a dotted numeric string.
Keep workload, preset and hardware checks separate from this evidence check.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import struct
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_s1_pacing as pacing
from s2.s2_coverage import unique_object


def memory(stream, window=None):
    rows = csv.reader(stream, strict=True)
    header = next(rows, [])
    basic = ["s", "privateMiB", "workingMiB", "handles"]
    if header not in (basic, basic + ["gpuLocalMiB"], basic + ["cpuMs"], basic + ["gpuLocalMiB", "cpuMs"]):
        raise ValueError("unexpected resource columns")
    if window is not None and (not isinstance(window, list) or len(window) != 2
                               or any(type(t) not in (float, int) or not math.isfinite(t) for t in window)
                               or not 0 <= window[0] < window[1]):
        raise ValueError("invalid render window")
    previous = first = gap = None
    peak = gpu = None
    handles = samples = inside = 0
    cpu_start = cpu_last = None
    for row in rows:
        if len(row) != len(header) or not row[3].isdecimal():
            raise ValueError("incomplete resource sample")
        values = list(map(float, row))
        if any(not math.isfinite(n) or n < 0 for n in values) or (previous is not None and values[0] <= previous):
            raise ValueError("invalid or out-of-order resource sample")
        if previous is None:
            first = values[0]
        else:
            gap = max(gap or 0, values[0] - previous)
        previous = values[0]
        peak = max(peak or 0, values[1])
        handles = max(handles, int(row[3]))
        if "gpuLocalMiB" in header:
            gpu = max(gpu or 0, values[4])
        if header[-1] == "cpuMs":
            if cpu_start is None:
                cpu_start = values[-1]
            elif values[-1] < cpu_last:
                raise ValueError("decreasing process CPU time")
            cpu_last = values[-1]
        if window is not None and window[0] <= values[0] <= window[1]:
            inside += 1
        samples += 1
    if not samples:
        raise ValueError("no resource samples")
    return dict(samples=samples, first_s=first, last_s=previous, longest_gap_s=gap,
                render_window_s=window, render_samples=inside if window else None,
                sampled_cpu_ms=None if cpu_start is None else cpu_last - cpu_start,
                peak_private_mib=peak, peak_handles=handles, peak_local_gpu_mib=gpu)


def console(stream):
    # Renderer::PrepareRace reports two geometry buffers, never the whole process.
    geometry = []
    errors = 0
    for line in stream:
        match = re.fullmatch(r"\[info\]\s+Race geometry in local video memory: (\d+\.\d+) MiB", line.strip())
        if match:
            geometry.append(float(match[1]))
        errors += line.startswith("[error]")
    return max(geometry, default=None), errors


def trace_digest(path, frames):
    # PhysicsTrace.cpp writes one initial pose followed by one per rendered frame.
    with path.open("rb") as stream:
        header = stream.read(20)
        if len(header) != 20:
            raise ValueError("missing trace header")
        magic, version, cars, fields, names = struct.unpack("<4s4I", header)
        if (magic != b"PTRC" or version != 1 or not cars or not fields or names < 2 * fields
                or stream.seek(0, 2) != 20 + names + (frames + 1) * (1 + cars * fields) * 4):
            raise ValueError("incomplete fixed-length trace")
        stream.seek(0)
        return hashlib.file_digest(stream, "sha256").hexdigest()


def capture(root):
    record = json.loads((root / "summary.json").read_bytes(), object_pairs_hook=unique_object)
    if (type(record["frames"]) is not int or type(record["split"]) is not bool
            or not re.fullmatch("[0-9a-f]{64}", record["engine"])):
        raise ValueError("invalid capture identity")
    driver = record.get("driver")
    if driver is not None and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", driver):
        raise ValueError("invalid driver version")
    with (root / "frames.csv").open(newline="", encoding="utf-8-sig") as src:
        times = pacing.intervals(src, record["frames"])
    window = record.get("render_window_s")
    with (root / "resources.csv").open(newline="", encoding="utf-8-sig") as src:
        usage = memory(src, window)
    with (root / "run.log").open(encoding="utf-8-sig", errors="replace") as src:
        geometry, errors = console(src)
    stats = dict(median=statistics.median(times), p99=sorted(times)[len(times) * 99 // 100], max=max(times))
    slow = [list(row) for row in pacing.stalls(times)]
    if (stats != record["times_ms"] or slow != record["stalls"]
            or type(record["peak_private"]) not in (int, float) or type(record["peak_handles"]) is not int
            or usage["peak_private_mib"] != record["peak_private"] or usage["peak_handles"] != record["peak_handles"]):
        raise ValueError("recorded summary differs from frame or resource samples")
    trace = record["trace"]
    if trace is not None and trace_digest(root / "race.ptrc", record["frames"]) != trace:
        raise ValueError("trace differs from the recorded capture")

    parent = record["split"]
    usage["process"] = "split parent" if parent else "renderer"
    missing = []
    if parent:
        missing.append("renderer private memory")
    if parent or usage["peak_local_gpu_mib"] is None:
        missing.append("renderer local GPU samples")
    if driver is None:
        missing.append("driver version")
    # A before/after pair without observations inside the drive cannot show a
    # driving peak. The native interval CSV rounds each value to 0.001 ms.
    if (window is None or usage["render_samples"] < 2 or usage["first_s"] > window[0]
            or usage["last_s"] < window[1] or (window[1] - window[0]) * 1000 < sum(times) - len(times) * .0005):
        missing.append("samples spanning the render window")
    return dict(engine=record["engine"], driver=driver, intervals=len(times), first_ms=times[0],
                times_ms=stats, stalls=slow, over_100_ms=len(slow), resources=usage,
                largest_geometry_upload_mib=geometry, engine_errors=errors, trace=trace, missing=missing)


def compare(run, repeat=None):
    rows = [capture(run)]
    matched = None
    if repeat is not None:
        if run.resolve() == repeat.resolve():
            raise ValueError("choose a separate repeat")
        rows.append(capture(repeat))
        if (any(rows[0][field] != rows[1][field] for field in ("engine", "intervals"))
                or rows[0]["resources"]["process"] != rows[1]["resources"]["process"]):
            raise ValueError("different engine, length or process scope")
        if all(r["trace"] for r in rows):
            matched = rows[0]["trace"] == rows[1]["trace"]
    complete = not any(r["missing"] for r in rows) and (repeat is None or matched is not None)
    return dict(scope="fixed-run diagnostics", runs=rows, traces_match=matched, complete=complete,
                passed=complete and matched is not False and not any(r["stalls"] or r["engine_errors"] for r in rows))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args(argv)
    try:
        result = compare(args.run, args.compare)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, OverflowError, csv.Error):
        print("Invalid or missing capture. Check the summary, interval CSV, resource CSV, log and trace.",
              file=sys.stderr)
        return 1
    return int(not result["passed"])


if __name__ == "__main__":
    sys.exit(main())
