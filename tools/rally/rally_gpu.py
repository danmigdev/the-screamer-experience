"""GPU turn for the Screamer Rally exports, one engine (or Upscayl) job at a time.

Before every job the GPU guard's status file is read; while its first line says HOLD
(temperature, power, RAM) the job waits. Jobs run at below-normal priority on four logical
cores (8-11); ffmpeg, started by the engine for --record, inherits both.

    python -I tools\\rally\\rally_gpu.py debug  EXE SCRM OUTDIR             --debug-layer, 300 frames, log scan
    python -I tools\\rally\\rally_gpu.py tracks EXE SCRMDIR OUTDIR [--only RALLY1_WALES,...] [--tag T] [--extra "..."]
                                                                       grid and race shots of every stage
    python -I tools\\rally\\rally_gpu.py cars   EXE SCRM OUTDIR PREFIX      orbit shot of cars 0..4 (the five models)
    python -I tools\\rally\\rally_gpu.py holes  EXE SCRM OUTDIR             --hole-check cars (classic plants, no grass)
    python -I tools\\rally\\rally_gpu.py video  EXE SCRM OUT.mp4 [engine options...]   900 frames, 1920x1080, vsync
    python -I tools\\rally\\rally_gpu.py hd     PYTHON SCRMDIR GLASSDIR [--only ...]   HD packs (Upscayl) + glass pass
    python -I tools\\rally\\rally_gpu.py frames MP4 OUT.png                 3 frames of a video (ffmpeg, 4 threads)
    python -I tools\\rally\\rally_gpu.py sheet  OUT.png IMG...              contact sheet
"""

import ctypes
import glob
import os
import re
import shlex
import subprocess
import sys
import time

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
BELOW_NORMAL = 0x00004000
AFFINITY = 0xF00
GUARD = os.path.join(os.path.dirname(os.path.dirname(HERE)), "work", "gpu_guard_status.txt")
HOLDS = {"count": 0}


def guard_wait(path=GUARD, log=print):
    waited = False
    while True:
        try:
            first = open(path, encoding="utf-8", errors="replace").read().strip().splitlines()[0]
        except (OSError, IndexError):
            first = "OK"
        if "HOLD" not in first.upper():
            if waited:
                log("  guard: OK again")
            return
        if not waited:
            HOLDS["count"] += 1
            log("  guard: HOLD (%s), waiting" % first)
            waited = True
        time.sleep(20)


def run(exe, args, log_path, timeout=900):
    guard_wait()
    cmd = [exe] + args
    t0 = time.time()
    with open(log_path, "w", encoding="utf-8", errors="replace") as lf:
        lf.write(" ".join(cmd) + "\n")
        lf.flush()
        p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=os.path.dirname(os.path.abspath(log_path)),
                             creationflags=BELOW_NORMAL)
        try:
            ctypes.windll.kernel32.SetProcessAffinityMask(int(p._handle), AFFINITY)
        except (AttributeError, OSError):
            pass
        try:
            code = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            code = -1
    return code, time.time() - t0


def scan(log_path):
    text = open(log_path, encoding="utf-8", errors="replace").read()
    errors = [ln for ln in text.splitlines() if re.search(r"D3D12 (ERROR|CORRUPTION)|\[error\]|ERROR:", ln)]
    warnings = [ln for ln in text.splitlines() if "D3D12 WARNING" in ln]
    return errors, warnings


def sheet(out, images, cell=(480, 270), cols=3, labels=None):
    rows = (len(images) + cols - 1) // cols
    W, H = cell
    img = Image.new("RGB", (W * cols, H * rows), (0, 0, 0))
    d = ImageDraw.Draw(img)
    for k, p in enumerate(images):
        try:
            im = Image.open(p).convert("RGB").resize(cell)
        except OSError:
            continue
        x, y = (k % cols) * W, (k // cols) * H
        img.paste(im, (x, y))
        lab = labels[k] if labels else os.path.splitext(os.path.basename(p))[0]
        d.rectangle((x, y, x + 7 * len(lab) + 6, y + 14), fill=(0, 0, 0))
        d.text((x + 3, y + 2), lab, fill=(255, 255, 255))
    img.save(out)
    return out


def main():
    a = sys.argv[1:]
    cmd = a[0]
    if cmd == "debug":
        exe, scrm, out = a[1], a[2], a[3]
        os.makedirs(out, exist_ok=True)
        name = os.path.splitext(os.path.basename(scrm))[0]
        log = os.path.join(out, name + "_debug.log")
        code, t = run(exe, ["--track", scrm, "--debug-layer", "--frames", "300", "--width", "1280", "--height", "720",
                            "--screenshot", os.path.join(out, name + "_debug.png")], log)
        errors, warnings = scan(log)
        print("%s: exit %d in %.0f s, %d errors, %d warnings" % (name, code, t, len(errors), len(warnings)))
        for e in errors[:10] + warnings[:5]:
            print("   " + e[:240])
    elif cmd == "tracks":
        exe, sdir, out = a[1], a[2], a[3]
        only = a[a.index("--only") + 1].split(",") if "--only" in a else None
        tag = a[a.index("--tag") + 1] if "--tag" in a else ""
        extra = shlex.split(a[a.index("--extra") + 1]) if "--extra" in a else []
        os.makedirs(out, exist_ok=True)
        shots = []
        for scrm in sorted(glob.glob(os.path.join(sdir, "RALLY?_*.scrm"))):
            name = os.path.splitext(os.path.basename(scrm))[0]
            if only and name not in only:
                continue
            for kind, args in (("grid", ["--frames", "60", "--paused", "--follow", "5"]),
                               ("race", ["--frames", "1500"])):
                png = os.path.join(out, "%s_%s%s.png" % (name, kind, tag))
                log = os.path.join(out, "%s_%s%s.log" % (name, kind, tag))
                code, t = run(exe, ["--track", scrm, "--width", "1920", "--height", "1080", "--screenshot", png]
                              + args + extra, log)
                errors, _ = scan(log)
                print("%s %s: exit %d, %.0f s%s" % (name, kind, code, t, ("; " + errors[0][:160]) if errors else ""))
                shots.append(png)
        sheet(os.path.join(out, "tracks_sheet%s.png" % tag), shots, cols=4)
    elif cmd == "cars":
        exe, scrm, out, prefix = a[1], a[2], a[3], a[4]
        os.makedirs(out, exist_ok=True)
        shots = []
        for k in range(5):
            png = os.path.join(out, "%s_car%d.png" % (prefix, k))
            log = os.path.join(out, "%s_car%d.log" % (prefix, k))
            code, t = run(exe, ["--track", scrm, "--frames", "240", "--camera", "orbit", "--follow", str(k),
                                "--width", "1600", "--height", "900", "--screenshot", png], log)
            print("%s car %d: exit %d, %.0f s" % (prefix, k, code, t))
            shots.append(png)
        sheet(os.path.join(out, "%s_cars_sheet.png" % prefix), shots, cols=5, cell=(384, 216))
    elif cmd == "holes":
        exe, scrm, out = a[1], a[2], a[3]
        os.makedirs(out, exist_ok=True)
        name = os.path.splitext(os.path.basename(scrm))[0]
        log = os.path.join(out, name + "_holes.log")
        code, t = run(exe, ["--track", scrm, "--hole-check", "cars", "--hole-check-png", out, "--veg-classic",
                            "--no-grass", "--width", "1280", "--height", "720"], log, timeout=1800)
        text = open(log, encoding="utf-8", errors="replace").read()
        lines = [ln for ln in text.splitlines() if "hole" in ln.lower()]
        print("%s holes: exit %d, %.0f s" % (name, code, t))
        for ln in lines[-14:]:
            print("   " + ln[:240])
    elif cmd == "video":
        exe, scrm, mp4 = a[1], a[2], a[3]
        extra = a[4:]
        log = os.path.splitext(mp4)[0] + ".log"
        if os.path.dirname(os.path.abspath(log)).lower().endswith("docs\\videos"):
            log = os.path.join(os.path.dirname(os.path.dirname(HERE)), "work", "agent_rally", "logs", os.path.basename(log))
        code, t = run(exe, ["--track", scrm, "--frames", "900", "--record", mp4, "--width", "1920", "--height", "1080"]
                      + extra, log, timeout=1800)
        errors, _ = scan(log)
        print("%s: exit %d, %.0f s, %s%s" % (mp4, code, t, "%.1f MB" % (os.path.getsize(mp4) / 1e6)
                                              if os.path.exists(mp4) else "no file",
                                              ("; " + errors[0][:160]) if errors else ""))
    elif cmd == "hd":
        # HD packs: hd_textures.py (Upscayl x4, photoreal detail) next to each .scrm, then the
        # glass pass into GLASSDIR (a copy of the .scrm with the glazed pack).
        py, sdir, gdir = a[1], a[2], a[3]
        only = a[a.index("--only") + 1].split(",") if "--only" in a else None
        cache = os.path.join(os.path.dirname(os.path.abspath(sdir)), "hd_cache")
        os.makedirs(gdir, exist_ok=True)
        for scrm in sorted(glob.glob(os.path.join(sdir, "RALLY?_*.scrm"))):
            name = os.path.splitext(os.path.basename(scrm))[0]
            if only and name not in only:
                continue
            for step, args in (
                    ("hd", [py, "-I", os.path.join(HERE, "run_tool.py"), "hd_textures", scrm, "--out", sdir,
                            "--jobs", "4", "--cache", os.path.join(cache, name)]),
                    ("glass", [py, "-I", os.path.join(HERE, "run_tool.py"), "glass_textures", scrm, gdir,
                               "--hd", os.path.join(sdir, name + "_hd")])):
                log = os.path.join(gdir, "%s_%s.log" % (name, step))
                code, t = run(args[0], args[1:], log, timeout=7200)
                tail = open(log, encoding="utf-8", errors="replace").read().strip().splitlines()[-1:]
                print("%s %s: exit %d, %.0f s; %s" % (name, step, code, t, tail[0][:160] if tail else ""))
                if code != 0:
                    break
    elif cmd == "frames":
        mp4, out = a[1], a[2]
        tmp = []
        for k, ts in enumerate(("1", "7.5", "14")):
            p = os.path.splitext(out)[0] + "_%d.png" % k
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-threads", "4", "-ss", ts, "-i", mp4, "-frames:v", "1",
                            p], creationflags=BELOW_NORMAL, check=False)
            tmp.append(p)
        sheet(out, tmp, cell=(640, 360), cols=3, labels=["t=1 s", "t=7.5 s", "t=14 s"])
        print(out)
    elif cmd == "sheet":
        print(sheet(a[1], a[2:], cols=4))
    print("guard HOLD waits: %d" % HOLDS["count"])


if __name__ == "__main__":
    main()
