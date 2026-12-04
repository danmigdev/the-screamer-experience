"""GPU turn for the Screamer 2 exports: engine screenshots, car orbits, see-through checks,
debug-layer run and videos, one engine instance at a time.

Before every job the GPU guard's status file is read; while its first line says HOLD
(temperature, power, RAM) the job waits. Engines run at below-normal priority on four logical
cores (8-11); ffmpeg, started by the engine for --record, inherits both.

    python -I tools\\s2\\s2_gpu.py debug EXE SCRM OUTDIR             --debug-layer, 300 frames, log scan
    python -I tools\\s2\\s2_gpu.py tracks EXE TRACKDIR OUTDIR [--only A,B]   race shot (20 s in) and grid shot
    python -I tools\\s2\\s2_gpu.py cars EXE SCRM OUTDIR PREFIX        orbit shot of each of the 10 grid cars
    python -I tools\\s2\\s2_gpu.py holes EXE SCRM OUTDIR              --hole-check cars
    python -I tools\\s2\\s2_gpu.py video EXE SCRM OUT.mp4 [engine options...]   900 frames, 1920x1080
    python -I tools\\s2\\s2_gpu.py hd PYTHON TRACKDIR GLASSDIR [--only A,B]   HD packs (Upscayl) + glass
    python -I tools\\s2\\s2_gpu.py frames MP4 OUT.png                 3 frames of a video (ffmpeg)
    python -I tools\\s2\\s2_gpu.py sheet OUT.png IMG...               contact sheet
Options: --guard FILE (default work\\gpu_guard_status.txt next to the tracks' work folder).
"""

import ctypes
import glob
import os
import re
import subprocess
import sys
import time

from PIL import Image, ImageDraw

BELOW_NORMAL = 0x00004000
AFFINITY = 0xF00
GUARD = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "work", "gpu_guard_status.txt")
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
        img.paste(im, ((k % cols) * W, (k // cols) * H))
        lab = (labels[k] if labels else os.path.splitext(os.path.basename(p))[0])
        d.rectangle(((k % cols) * W, (k // cols) * H, (k % cols) * W + 7 * len(lab) + 6, (k // cols) * H + 14), fill=(0, 0, 0))
        d.text(((k % cols) * W + 3, (k // cols) * H + 2), lab, fill=(255, 255, 255))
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
        exe, tdir, out = a[1], a[2], a[3]
        only = a[a.index("--only") + 1].split(",") if "--only" in a else None
        os.makedirs(out, exist_ok=True)
        shots = []
        for scrm in sorted(glob.glob(os.path.join(tdir, "S2MAP?[DN].scrm"))):
            name = os.path.splitext(os.path.basename(scrm))[0]
            if only and name not in only:
                continue
            for tag, args in (("race", ["--frames", "1200"]), ("grid", ["--frames", "60", "--paused", "--follow", "9"])):
                png = os.path.join(out, "%s_%s.png" % (name, tag))
                log = os.path.join(out, "%s_%s.log" % (name, tag))
                code, t = run(exe, ["--track", scrm, "--width", "1920", "--height", "1080", "--screenshot", png] + args, log)
                errors, _ = scan(log)
                print("%s %s: exit %d, %.0f s%s" % (name, tag, code, t, ("; " + errors[0][:160]) if errors else ""))
                shots.append(png)
        sheet(os.path.join(out, "tracks_sheet.png"), shots, cols=4)
    elif cmd == "cars":
        exe, scrm, out, prefix = a[1], a[2], a[3], a[4]
        os.makedirs(out, exist_ok=True)
        shots = []
        for k in range(10):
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
        code, t = run(exe, ["--track", scrm, "--hole-check", "cars", "--hole-check-png", out,
                            "--width", "1280", "--height", "720"], log, timeout=1800)
        text = open(log, encoding="utf-8", errors="replace").read()
        lines = [ln for ln in text.splitlines() if "hole" in ln.lower()]
        print("%s holes: exit %d, %.0f s" % (name, code, t))
        for ln in lines[-12:]:
            print("   " + ln[:240])
    elif cmd == "video":
        exe, scrm, mp4 = a[1], a[2], a[3]
        extra = a[4:]
        log = os.path.splitext(mp4)[0] + ".log"
        code, t = run(exe, ["--track", scrm, "--frames", "900", "--record", mp4, "--width", "1920", "--height", "1080"]
                      + extra, log, timeout=1800)
        errors, _ = scan(log)
        print("%s: exit %d, %.0f s, %s%s" % (mp4, code, t, "%.1f MB" % (os.path.getsize(mp4) / 1e6) if os.path.exists(mp4)
                                              else "no file", ("; " + errors[0][:160]) if errors else ""))
    elif cmd == "hd":
        # HD packs: hd_textures.py (Upscayl x4, photoreal detail) next to each .scrm, then the
        # glass pass into GLASSDIR (a copy of the .scrm with the glazed pack: the playable one).
        py, tdir, gdir = a[1], a[2], a[3]
        only = a[a.index("--only") + 1].split(",") if "--only" in a else None
        tools = os.path.join(os.path.dirname(os.path.abspath(__file__)))
        cache = os.path.join(os.path.dirname(os.path.abspath(tdir)), "hd_cache")
        os.makedirs(gdir, exist_ok=True)
        for scrm in sorted(glob.glob(os.path.join(tdir, "S2MAP?[DN].scrm"))):
            name = os.path.splitext(os.path.basename(scrm))[0]
            if only and name not in only:
                continue
            for step, args in (
                    ("hd", [py, "-I", os.path.join(tools, "run_tool.py"), "hd_textures.py", scrm, "--out", tdir,
                            "--jobs", "4", "--cache", cache]),
                    ("glass", [py, "-I", os.path.join(tools, "run_tool.py"), "glass_textures.py", scrm, gdir,
                               "--hd", os.path.join(tdir, name + "_hd")])):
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
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-threads", "4", "-ss", ts, "-i", mp4, "-frames:v", "1", p],
                           creationflags=BELOW_NORMAL, check=False)
            tmp.append(p)
        sheet(out, tmp, cell=(640, 360), cols=3, labels=["t=1 s", "t=7.5 s", "t=14 s"])
        print(out)
    elif cmd == "sheet":
        print(sheet(a[1], a[2:], cols=4))
    print("guard HOLD waits: %d" % HOLDS["count"])


if __name__ == "__main__":
    main()
