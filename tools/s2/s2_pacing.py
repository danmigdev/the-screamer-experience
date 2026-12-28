"""Reconcile a fixed-length driving capture with its sampled memory and optional trace.

    python -B -I tools/s2/s2_pacing.py RUN [--compare REPEAT]

Use the local QA files frames.csv, resources.csv, run.log and summary.json.
An optional gpuLocalMiB column measures the renderer's local GPU segment.
The optional final cpuMs column is cumulative process CPU time. Provide
render_window_s as [start, end] in the resource sampler's clock.
The driver version belongs in the summary as a dotted numeric string.
Pair runs on the same recorded driver, adapter and output sizes. The
observed upscale mode and render size may change when comparing quality.
Check the workload, physical hardware and reference targets separately.
The first positive simulation time marks the start of an additional
interval summary. This clock boundary cannot establish visible motion.
All intervals, including countdown stalls, still affect the result.
"""
import argparse
import csv
import hashlib
import itertools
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


def console(stream, frames):
    # Renderer::PrepareRace reports two geometry buffers, never the whole process.
    geometry = []
    errors = 0
    adapter = None
    final = False
    modes = []
    for line in stream:
        line = line.strip()
        errors += line.startswith("[error]")
        if not line.startswith("[info]"):
            continue
        message = line[6:].strip()
        if match := re.fullmatch(r"Race geometry in local video memory: (\d+\.\d+) MiB", message):
            geometry.append(float(match[1]))
        elif match := re.fullmatch(r"Using adapter (\d+: .+)", message):
            if adapter is not None:
                raise ValueError("ambiguous adapter selection")
            # Compare the selected slot and model without publishing free-form console text.
            adapter = hashlib.sha256(match[1].encode()).hexdigest()
        elif match := re.fullmatch(r"Mode (.+): render ([1-9]\d*x[1-9]\d*) -> output ([1-9]\d*x[1-9]\d*)", message):
            if final or match[1] not in ("Off", "DLAA", "DLSS Quality", "DLSS Balanced",
                                         "DLSS Performance", "DLSS Ultra Performance"):
                raise ValueError("unexpected render mode")
            modes.append(dict(mode=match[1], render=match[2], output=match[3]))
        elif match := re.fullmatch(r"Rendered (\d+) frames, final mode (.+), render (\d+x\d+)", message):
            if final or int(match[1]) != frames:
                raise ValueError("inconsistent rendered frame summary")
            if modes and (match[2], match[3]) != (modes[-1]["mode"], modes[-1]["render"]):
                raise ValueError("inconsistent final mode summary")
            final = True
    renderer = dict(adapter_sha256=adapter, modes=modes) if adapter and modes and final else None
    return max(geometry, default=None), errors, renderer


def trace_digest(path, frames, simulation):
    # PhysicsTrace.cpp writes one initial pose followed by one per rendered frame.
    with path.open("rb") as stream:
        header = stream.read(20)
        if len(header) != 20:
            raise ValueError("missing trace header")
        magic, version, cars, fields, names = struct.unpack("<4s4I", header)
        stride = (1 + cars * fields) * 4
        if (magic != b"PTRC" or version != 1 or not cars or not fields or names < 2 * fields
                or stream.seek(0, 2) != 20 + names + (frames + 1) * stride):
            raise ValueError("incomplete fixed-length trace")
        # main.cpp records the previous frame's simulation time before advancing.
        # Interval 1 matches pose 1. Neither the initial nor final pose has a CSV row.
        for index in range(frames + 1):
            stream.seek(20 + names + index * stride)
            stamp, = struct.unpack("<f", stream.read(4))
            if not math.isfinite(stamp):
                raise ValueError("invalid physics trace time")
            if 0 < index < frames:
                seconds = simulation[index - 1]
                # The CSV prints four decimals. Round both limits to the trace's float32 precision.
                low, high = struct.unpack("<ff", struct.pack("<ff", seconds - .00005, seconds + .00005))
                if not low <= stamp <= high:
                    raise ValueError("physics trace time differs from the frame CSV")
        stream.seek(0)
        return hashlib.file_digest(stream, "sha256").hexdigest()


def interval_stats(times):
    return dict(median=statistics.median(times), p99=sorted(times)[len(times) * 99 // 100], max=max(times))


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
        src.seek(0)
        simulation = [float(row["sim_s"]) for row in csv.DictReader(src)]
        if any(not math.isfinite(t) for t in simulation):
            raise ValueError("invalid simulation time")
    window = record.get("render_window_s")
    with (root / "resources.csv").open(newline="", encoding="utf-8-sig") as src:
        usage = memory(src, window)
    with (root / "run.log").open(encoding="utf-8-sig", errors="replace") as src:
        geometry, errors, renderer = console(src, record["frames"])
    stats = interval_stats(times)
    slow = [list(row) for row in pacing.stalls(times)]
    if (stats != record["times_ms"] or slow != record["stalls"]
            or type(record["peak_private"]) not in (int, float) or type(record["peak_handles"]) is not int
            or usage["peak_private_mib"] != record["peak_private"] or usage["peak_handles"] != record["peak_handles"]):
        raise ValueError("recorded summary differs from frame or resource samples")
    trace = record["trace"]
    if trace is not None and trace_digest(root / "race.ptrc", record["frames"], simulation) != trace:
        raise ValueError("trace differs from the recorded capture")

    parent = record["split"]
    usage["process"] = "split parent" if parent else "renderer"
    missing = []
    # The first present can precede the start by many frames. Keep the
    # first positive interval itself and any later pauses in this window.
    start = next((i for i, seconds in enumerate(simulation) if seconds > 0), None)
    window_stats = None
    if start is None:
        missing.append("positive simulation time")
    else:
        stalls = [row for row in slow if row[0] >= start + 1]
        window_stats = dict(first_interval=start + 1, first_ms=times[start], intervals=len(times) - start,
                            times_ms=interval_stats(times[start:]), stalls=stalls, over_100_ms=len(stalls))
    if parent:
        missing.append("renderer private memory")
    if parent or usage["peak_local_gpu_mib"] is None:
        missing.append("renderer local GPU samples")
    if driver is None:
        missing.append("driver version")
    if not renderer:
        missing.append("adapter, render modes and final frame summary")
    # A before/after pair without observations inside the drive cannot show a
    # driving peak. The native interval CSV rounds each value to 0.001 ms.
    if (window is None or usage["render_samples"] < 2 or usage["first_s"] > window[0]
            or usage["last_s"] < window[1] or (window[1] - window[0]) * 1000 < sum(times) - len(times) * .0005):
        missing.append("samples spanning the render window")
    return dict(engine=record["engine"], driver=driver, renderer=renderer, intervals=len(times), first_ms=times[0],
                times_ms=stats, stalls=slow, over_100_ms=len(slow), from_first_positive=window_stats, resources=usage,
                largest_geometry_upload_mib=geometry, engine_errors=errors, trace=trace, missing=missing)


def compare(run, repeat=None):
    rows = [capture(run)]
    mismatches = []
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
        if all(r["driver"] for r in rows) and rows[0]["driver"] != rows[1]["driver"]:
            mismatches.append("driver version")
        first, second = (r["renderer"] for r in rows)
        if first and second:
            if first["adapter_sha256"] != second["adapter_sha256"]:
                mismatches.append("adapter selection")
            # A change in quality can log another mode at the same output size.
            def sizes(renderer):
                return [size for size, _ in itertools.groupby(mode["output"] for mode in renderer["modes"])]

            if sizes(first) != sizes(second):
                mismatches.append("output sizes")
    complete = not any(r["missing"] for r in rows) and (repeat is None or matched is not None)
    return dict(scope="fixed-run diagnostics", runs=rows, traces_match=matched, mismatches=mismatches, complete=complete,
                passed=complete and matched is not False and not mismatches and
                not any(r["stalls"] or r["engine_errors"] for r in rows))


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
