"""CPU checks of the exported Screamer 2 tracks, one summary per track (no GPU, no window):

    python -I tools\\s2\\s2_verify.py DATDIR TRACKDIR OUTDIR [--engine EXE] [--sim 150]
                                      [--only S2MAP1D,S2MAP2N] [--skip-views] [--skip-library]

For every TRACKDIR\\S2MAPn?.scrm:
  - track_check.py: grid, racing lines on the road, bank, steps (one line, OK / problems).
    Count the engine's support faces, including horizontal alpha-tested surfaces.
  - OUTDIR\\maps\\<name>.png        top-down map without the ground fill's ring;
  - OUTDIR\\views\\<name>.png       six chase views spread over the lap;
  - OUTDIR\\art\\<name>.png         the game's loading picture next to the view at the start line;
  - road-piece library summary (s2_library.py, the track builder's analysis);
  - with --engine: tse.exe --track X --sim-only S (headless: no window, no D3D12
    device), below-normal priority on four logical cores (8-11), its lap times, body check and
    physics cost.
Use --skip-images to disable maps and views. HD validation uses adjacent packs when
present. --require-hd requires them. --gates FILE checks measured finish and checkpoint
planes for each export. A filtered --only run never represents the full edition.
The engine check requires a completed lap and a passing body check. Extend --sim as needed.
Writes OUTDIR\\verify.md (a table) and OUTDIR\\verify_<name>.log (everything printed).
"""

import argparse
import contextlib
import ctypes
import json
import math
from pathlib import Path
import io
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import s2_checks  # noqa: E402
import s2_library  # noqa: E402
import s2_preview  # noqa: E402
import s2_track  # noqa: E402
import track_check  # noqa: E402
from scrm_io import path_length  # noqa: E402

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
AFFINITY = 0xF00  # logical cores 8-11 (agents stay off 0-3)


def run_engine(exe, scrm, seconds, log_path):
    """Headless race; returns (exit code, laps [(n, time)], body check line, physics line)."""
    cmd = [exe, "--track", scrm, "--sim-only", str(seconds)]
    t0 = time.time()
    with open(log_path, "w", encoding="utf-8", errors="replace") as lf:
        p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=os.path.dirname(log_path),
                             creationflags=BELOW_NORMAL_PRIORITY_CLASS if os.name == 'nt' else 0)
        try:
            ctypes.windll.kernel32.SetProcessAffinityMask(int(p._handle), AFFINITY)
        except (AttributeError, OSError):
            pass
        code = p.wait()
    text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    laps = [(int(a), float(b)) for a, b in re.findall(r"Lap (\d+) of the followed car: ([\d.]+) s", text)]
    body = next((ln.strip() for ln in text.splitlines() if "Body check" in ln), "")
    phys = next((ln.strip() for ln in text.splitlines() if ln.strip().startswith("Physics:") or "Physics: " in ln), "")
    errors = [ln.strip() for ln in text.splitlines() if re.search(r"\[error\]|\berror:", ln, re.I)][:3]
    return code, laps, body, phys, errors, time.time() - t0


def inventory(a):
    expected = {"S2" + t + light: (t, light == "N") for t in s2_track.TRACKS for light in "DN"}
    files = {}
    hd = set()
    folder = Path(a.trackdir)
    if not folder.is_dir():
        raise ValueError(f"missing track directory {folder}")
    for path in folder.iterdir():
        name = path.stem.upper()
        if name.startswith("S2MAP") and name.endswith(("_HD", "_HD_MATERIALS")):
            hd.add(name.split("_HD")[0])
        if path.suffix.lower() == ".scrm" and name.startswith("S2MAP"):
            if name in files:
                raise ValueError(f"duplicate export identifier {name}")
            files[name] = path

    names = sorted(set(expected) | set(files))
    if a.only is not None:
        names = [name.strip().upper() for name in a.only.split(",")]
        if len(set(names)) != len(names):
            raise ValueError("duplicate --only identifier")
    orphaned = hd.difference(files)
    if a.only is not None:
        orphaned.intersection_update(names)
    if orphaned:
        raise ValueError(f"HD pack without export: {sorted(orphaned)}")
    selected = []
    for name in names:
        base = name.removesuffix("_CARS2")
        if base not in expected:
            raise ValueError(f"unknown export identifier {name!r}")
        track, night = expected[base]
        path = files.get(name)
        absent = night and name == base and path is None and s2_track.optional_night_absent(a.datdir, track)
        selected.append((name, path, track, night, absent))
    return selected


def unique_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate gate file key {key}")
        result[key] = value
    return result


def previews(a, name, path, track, s):
    s2_preview.map_png(path, os.path.join(a.outdir, "maps", name + ".png"), 1200)
    if not a.skip_views:
        s2_preview.views_png(path, os.path.join(a.outdir, "views", name + ".png"))
        from PIL import Image
        import numpy as np
        import cpu_view
        import s2_tex
        pic = s2_tex.load_bkk(os.path.join(a.datdir, "GFX", "GRAF2", "LOAD_%sH.BKK" % track[3:])).resize((480, 300))
        eye, target = cpu_view.chase(s.paths[0], 0.0)
        view = Image.fromarray(cpu_view.render([cpu_view.Item(s, np.eye(4))], eye, target, 480, 300))
        sheet = Image.new("RGB", (960, 300))
        sheet.paste(pic, (0, 0))
        sheet.paste(view, (480, 0))
        sheet.save(os.path.join(a.outdir, "art", name + ".png"))


def verify(a, entry, gates):
    identifier, path, track, night, absent = entry
    name = path.stem if path else identifier
    row = dict(track=name, country=s2_track.TRACKS[track][0], time="night" if night else "day",
               cpu="SKIP", hd="SKIP", gates="SKIP", sim="SKIP", details=[], errors=[])
    if absent:
        row["cpu"] = "SKIP (optional archive pair absent)"
        return row
    if path is None:
        row["errors"].append(f"missing required export {name}.scrm")
        row["cpu"] = "FAIL"
        return row
    try:
        source = s2_checks.check_sources(a.datdir, track, night)
        s, animations = s2_checks.check_export(path, source)
        row["length_m"] = round(path_length(s.paths[0]))
        row["details"].append(f"archive pair and SCRM valid, {animations} animated textures")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = track_check.check(str(path), collision_floors=True)
        line = buf.getvalue().strip()
        row["details"].append(line)
        if not ok:
            row["errors"].append("track_check: " + line)
        row["cpu"] = "PASS" if ok else "FAIL"
    except (Exception, SystemExit) as exc:
        row["cpu"] = "FAIL"
        row["errors"].append(f"source or CPU: {exc}")
        return row

    if gates is not None:
        try:
            base = identifier.removesuffix("_CARS2")
            if base not in gates:
                raise ValueError(f"missing gate evidence for {base}")
            s2_checks.check_gates(s.paths, gates[base])
            row["gates"] = "PASS"
        except Exception as exc:
            row["gates"] = "FAIL"
            row["errors"].append(f"measured gates: {exc}")
    else:
        row["gates"] = "SKIP (no measured planes)"
    try:
        row["hd"] = s2_checks.check_hd(path, path.with_suffix(""), a.require_hd)
    except (Exception, SystemExit) as exc:
        row["hd"] = "FAIL"
        row["errors"].append(f"HD: {exc}")
    if not a.skip_images:
        try:
            previews(a, name, str(path), track, s)
        except (Exception, SystemExit) as exc:
            row["errors"].append(f"previews: {exc}")
    if not a.skip_library:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                library = s2_library.library(a.datdir, track, str(path), night)
            summary = s2_library.summary(library)
            (a.outdir / f"library_{name}.txt").write_text(summary + "\n" + library.describe() + "\n", encoding="utf-8")
            row["details"].append(summary)
        except (Exception, SystemExit) as exc:
            row["errors"].append(f"library: {exc}")
    if a.engine:
        try:
            log = a.outdir / "sim" / (name + ".log")
            code, laps, body, phys, errors, wall = run_engine(os.path.abspath(a.engine), str(path.resolve()),
                                                            a.sim, str(log.resolve()))
            lap_text = ", ".join("lap %d %.1f s" % lap for lap in laps) or "no lap"
            row["sim"] = f"exit {code}, {lap_text}, {wall:.0f} s wall"
            row["details"].extend([body, phys] + errors)
            if code or errors or not laps or "[PASS]" not in body:
                row["errors"].append(f"simulation: {row['sim']}, body {body or 'missing'}, see sim/{log.name}")
        except (Exception, SystemExit) as exc:
            row["sim"] = "FAIL"
            row["errors"].append(f"simulation: {exc}")
    return row


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("datdir")
    ap.add_argument("trackdir")
    ap.add_argument("outdir", type=Path)
    ap.add_argument("--engine")
    ap.add_argument("--sim", type=float, default=150.0)
    ap.add_argument("--only")
    ap.add_argument("--skip-views", action="store_true")
    ap.add_argument("--skip-images", action="store_true")
    ap.add_argument("--skip-library", action="store_true")
    ap.add_argument("--require-hd", action="store_true")
    ap.add_argument("--gates", type=Path)
    a = ap.parse_args(argv)
    if not math.isfinite(a.sim) or a.sim <= 0:
        ap.error("--sim must be positive and finite")
    a.outdir.mkdir(parents=True, exist_ok=True)
    if a.engine:
        (a.outdir / "sim").mkdir(exist_ok=True)
    if not a.skip_images:
        for sub in ("maps", "views", "art"):
            (a.outdir / sub).mkdir(exist_ok=True)
    scope = "full edition" if a.only is None else "filtered selection"
    rows, errors = [], []
    try:
        entries = inventory(a)
        gates = None
        if a.gates:
            gates = json.loads(a.gates.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
            if not isinstance(gates, dict):
                raise ValueError("expected gate file keyed by export identifier")
            allowed = {"S2" + t + light for t in s2_track.TRACKS for light in "DN"}
            if gates.keys() - allowed:
                raise ValueError(f"unknown gate file identifiers: {sorted(gates.keys() - allowed)}")
        for entry in entries:
            row = verify(a, entry, gates)
            rows.append(row)
            lines = [f"{k}: {v}" for k, v in row.items() if k not in ("errors", "details")]
            log = "\n".join(lines + row["details"] + row["errors"]) + "\n"
            (a.outdir / ("verify_" + row["track"] + ".log")).write_text(log, encoding="utf-8")
            print(log)
        if not any(r["cpu"] in ("PASS", "FAIL") for r in rows):
            errors.append("no exports to verify")
    except (OSError, ValueError) as exc:
        errors.append(str(exc))
    failed = bool(errors or any(r["errors"] for r in rows))
    report = dict(scope=scope, failed=failed, errors=errors, entries=rows,
                  options=dict(images=not a.skip_images, views=not a.skip_images and not a.skip_views,
                               library=not a.skip_library, require_hd=a.require_hd, gates=bool(a.gates),
                               sim_seconds=a.sim if a.engine else None))
    (a.outdir / "verify.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    fields = ("track", "country", "time", "length_m", "cpu", "hd", "gates", "sim")
    with (a.outdir / "verify.md").open("w", encoding="utf-8") as f:
        f.write(f"# S2 {scope} - {'FAIL' if failed else 'PASS'}\n\n")
        f.write("| track | country | time | line 0 (m) | CPU / track_check | HD | gates | sim-only |\n")
        f.write("|" + "---|" * len(fields) + "\n")
        for row in rows:
            f.write("| " + " | ".join(str(row.get(k, "-")) for k in fields) + " |\n")
        f.write("\n")
        for problem in errors:
            print(problem, file=sys.stderr)
            f.write("- " + problem + "\n")
        for row in rows:
            for detail in row["errors"] or row["details"]:
                f.write(f"- {row['track']}: {detail}\n")
    print(a.outdir / "verify.md")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
