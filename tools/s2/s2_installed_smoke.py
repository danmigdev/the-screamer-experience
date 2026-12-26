"""Launch each validated installed S2 model from its local pack for eight seconds.

These are isolated engine probes. A passing result says nothing about original
eligibility, menu access, rendered HD quality, or a completed player race.
"""

import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s2_coverage


def checked_selection(exe, root):
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run([exe, "--install-s2-check", "--install-root", root], cwd=work,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180, check=True)
    state = json.loads(result.stdout, object_pairs_hook=s2_coverage.unique_object)
    if (state.get("format") != "tse-s2-selection" or state.get("schema") != 1
            or not re.fullmatch("[0-9a-f]{64}", state.get("id", ""))
            or state.get("tier") not in {"cpu", "offline-hd", "gpu"}):
        raise ValueError("invalid native S2 selection")
    return state


def trace_digest(data, log):
    magic, _, cars, fields, names = struct.unpack_from("<5I", data)
    frames = 8 * 60 + 1
    if (magic != 0x43525450 or not cars or not fields or not names
            or len(data) != 20 + names + frames * (1 + cars * fields) * 4):
        raise ValueError("incomplete pose trace")
    check = f"0 of {frames*cars} car-frames beyond 250 mm [PASS]".encode()
    if b"[error]" in log.lower() or not any(b"Body check:" in line and b", " + check in line for line in log.splitlines()):
        raise ValueError("body check failed or missing")
    return hashlib.sha256(data).hexdigest()


def probe(exe, folder, case):
    row = dict(track=case["track"], car=case["car"], model=case["owner"])
    try:
        path = (folder / case["file"]).resolve(strict=True)
        if not path.is_relative_to(folder / "tracks") or path.suffix.lower() != ".scrm":
            raise ValueError("invalid installed pack")
        with tempfile.TemporaryDirectory() as work:
            args = [exe, "--track", path, "--player-car", str(row["model"]), "--music", "off",
                    "--sim-only", "8", "--settings", "private.json", "--physics-trace", "probe.bin"]
            result = subprocess.run(args, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    timeout=180, check=True)
            if (b"HD textures:" in result.stdout) != case["hd"]:
                raise ValueError("unexpected texture tier")
            row["trace"] = trace_digest((Path(work) / "probe.bin").read_bytes(), result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError, struct.error) as error:
        row["error"] = str(error) if isinstance(error, ValueError) else type(error).__name__
    return row


def verify(exe, root, expected, jobs):
    state = checked_selection(exe, root)
    folder = root / "s2-local/versions" / state["id"]
    index = json.loads((folder / "content-index.json").read_bytes(), object_pairs_hook=s2_coverage.unique_object)
    hd = state["tier"] in ("offline-hd", "gpu")
    result = s2_coverage.coverage(index, json.loads(expected, object_pairs_hook=s2_coverage.unique_object), folder, hd)
    cases = result["cases"]
    if not result["passed"] or not cases or any(case["hd"] != hd for case in cases):
        raise ValueError("S2 coverage preflight failed")
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(probe, exe, folder, case) for case in cases]
        for task in concurrent.futures.as_completed(futures):
            rows.append(task.result())
            if len(rows) % 20 == 0:
                print(f"{len(rows)} of {len(cases)} checked", flush=True)
    if checked_selection(exe, root) != state:
        raise ValueError("selected installation changed during the probes")
    rows.sort(key=lambda row: (row["track"], row["car"]))
    passed = sum("trace" in row for row in rows)
    return dict(scope="installed S2 automatic launch probes", installation=state, seconds=8,
                expected_sha256=hashlib.sha256(expected).hexdigest(), checked=len(rows),
                passed=passed, failed=len(rows)-passed, cases=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("exe", "root", "expected", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.jobs < 1 or args.report.exists() or args.report.resolve().is_relative_to(root):
        parser.error("use positive concurrency and a new report outside the installation")
    try:
        result = verify(args.exe.resolve(), root, args.expected.read_bytes(), args.jobs)
        with args.report.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(result, out, indent=2)
            out.write("\n")
        print(result["passed"], "passed,", result["failed"], "failed")
        return int(bool(result["failed"]))
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        print("Installed S2 checks failed:", error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
