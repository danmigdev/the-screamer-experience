"""CPU checks of the exported Screamer 2 tracks, one summary per track (no GPU, no window):

    python -I tools\\s2\\s2_verify.py DATDIR TRACKDIR OUTDIR [--engine EXE] [--sim 150]
                                      [--only S2MAP1D,S2MAP2N] [--skip-views] [--skip-library]

For every TRACKDIR\\S2MAPn?.scrm:
  - track_check.py: grid, racing lines on the road, bank, steps (one line, OK / problems).
    Its road share counts only opaque faces: the plank bridges of MAP2 (alpha-tested planks,
    solid for the engine's collision world) show up as a gap in the road;
  - OUTDIR\\maps\\<name>.png        top-down map without the ground fill's ring;
  - OUTDIR\\views\\<name>.png       six chase views spread over the lap;
  - OUTDIR\\art\\<name>.png         the game's loading picture next to the view at the start line;
  - road-piece library summary (s2_library.py, the track builder's analysis);
  - with --engine: tse.exe --track X --sim-only S (headless: no window, no D3D12
    device), below-normal priority on four logical cores (8-11), its lap times, body check and
    physics cost.
Writes OUTDIR\\verify.md (a table) and OUTDIR\\verify_<name>.log (everything printed).
"""

import argparse
import contextlib
import ctypes
import glob
import io
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import s2_library  # noqa: E402
import s2_preview  # noqa: E402
import s2_track  # noqa: E402
import track_check  # noqa: E402
from scrm_io import load_scrm, path_length  # noqa: E402

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
AFFINITY = 0xF00  # logical cores 8-11 (agents stay off 0-3)


def run_engine(exe, scrm, seconds, log_path):
    """Headless race; returns (exit code, laps [(n, time)], body check line, physics line)."""
    cmd = [exe, "--track", scrm, "--sim-only", str(seconds)]
    t0 = time.time()
    with open(log_path, "w", encoding="utf-8", errors="replace") as lf:
        p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=os.path.dirname(log_path),
                             creationflags=BELOW_NORMAL_PRIORITY_CLASS)
        try:
            ctypes.windll.kernel32.SetProcessAffinityMask(int(p._handle), AFFINITY)
        except (AttributeError, OSError):
            pass
        code = p.wait()
    text = open(log_path, encoding="utf-8", errors="replace").read()
    laps = [(int(a), float(b)) for a, b in re.findall(r"Lap (\d+) of the followed car: ([\d.]+) s", text)]
    body = next((ln.strip() for ln in text.splitlines() if "Body check" in ln), "")
    phys = next((ln.strip() for ln in text.splitlines() if ln.strip().startswith("Physics:") or "Physics: " in ln), "")
    errors = [ln.strip() for ln in text.splitlines() if "error" in ln.lower()][:3]
    return code, laps, body, phys, errors, time.time() - t0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("datdir")
    ap.add_argument("trackdir")
    ap.add_argument("outdir")
    ap.add_argument("--engine")
    ap.add_argument("--sim", type=float, default=150.0)
    ap.add_argument("--only")
    ap.add_argument("--skip-views", action="store_true")
    ap.add_argument("--skip-library", action="store_true")
    a = ap.parse_args()
    for sub in ("maps", "views", "art", "sim"):
        os.makedirs(os.path.join(a.outdir, sub), exist_ok=True)
    paths = sorted(glob.glob(os.path.join(a.trackdir, "S2MAP*.scrm")))
    if a.only:
        keep = set(a.only.split(","))
        paths = [p for p in paths if os.path.splitext(os.path.basename(p))[0] in keep]
    rows = []
    for path in paths:
        name = os.path.splitext(os.path.basename(path))[0]
        track = name[2:6]
        night = name.endswith("N")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = track_check.check(path)
        check_line = buf.getvalue().strip()
        print(check_line)
        s = load_scrm(path)
        length = path_length(s.paths[0])
        s2_preview.map_png(path, os.path.join(a.outdir, "maps", name + ".png"), 1200)
        if not a.skip_views:
            s2_preview.views_png(path, os.path.join(a.outdir, "views", name + ".png"))
            from PIL import Image
            import numpy as np
            import cpu_view
            import s2_tex
            pic = s2_tex.load_bkk(os.path.join(a.datdir, "GFX", "GRAF2", "LOAD_%sH.BKK" % track[3])).resize((480, 300))
            eye, target = cpu_view.chase(s.paths[0], 0.0)
            view = Image.fromarray(cpu_view.render([cpu_view.Item(s, np.eye(4))], eye, target, 480, 300))
            sheet = Image.new("RGB", (960, 300))
            sheet.paste(pic, (0, 0))
            sheet.paste(view, (480, 0))
            sheet.save(os.path.join(a.outdir, "art", name + ".png"))
        lib = ""
        if not a.skip_library:
            try:
                buf2 = io.StringIO()
                with contextlib.redirect_stdout(buf2):
                    lb = s2_library.library(a.datdir, track, path, night)
                lib = s2_library.summary(lb)
                with open(os.path.join(a.outdir, "library_%s.txt" % name), "w") as f:
                    f.write(lib + "\n" + lb.describe() + "\n")
            except Exception as e:  # noqa: BLE001 - the library is a report, not a gate
                lib = "library failed: %r" % e
            print(lib)
        sim = ""
        if a.engine:
            code, laps, body, phys, errors, wall = run_engine(os.path.abspath(a.engine), os.path.abspath(path), a.sim,
                                                              os.path.abspath(os.path.join(a.outdir, "sim", name + ".log")))
            lap_txt = ", ".join("lap %d %.1f s" % l for l in laps) or "no lap"
            sim = "exit %d, %s; %s%s (%.0f s wall)" % (code, lap_txt, body.split("] ")[-1][:120],
                                                      ("; " + "; ".join(errors)) if errors else "", wall)
            print("  sim: " + sim)
        name_c = s2_track.TRACKS[track][0]
        rows.append((name, name_c, "night" if night else "day", length, "OK" if ok else "problems", check_line, lib, sim))
        with open(os.path.join(a.outdir, "verify_%s.log" % name), "w") as f:
            f.write("\n".join([check_line, lib, sim]) + "\n")
    with open(os.path.join(a.outdir, "verify.md"), "w") as f:
        f.write("| track | country | time | line 0 | track_check | sim-only |\n|---|---|---|---|---|---|\n")
        for name, c, tod, length, ok, line, lib, sim in rows:
            f.write("| %s | %s | %s | %.0f m | %s | %s |\n" % (name, c, tod, length, ok, sim or "-"))
        f.write("\n")
        for name, c, tod, length, ok, line, lib, sim in rows:
            f.write("- %s: %s\n  %s\n" % (name, line, lib))
    print(os.path.join(a.outdir, "verify.md"))


if __name__ == "__main__":
    main()
