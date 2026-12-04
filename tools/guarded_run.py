r"""Run GPU jobs one after another on the shared machine, each only when the GPU guard allows it.

    python tools\guarded_run.py [--guard work\gpu_guard_status.txt] [--max-vram-mib 3500] [--log FILE] -- CMD ... [--then CMD ...]

Before EACH command the guard file is read (the coordinator's guard rewrites it every 5 s: first line
OK or HOLD, second line the reasons, third line `HH:MM:SS OK vram=USED/TOTALMiB temp=... cpu=...`). The
command starts only when the first line is OK (or, with --vram-hold-ok, HOLD for GPU memory alone), the
device memory in use is under --max-vram-mib and the file is fresh (--stale seconds); otherwise the
guard is polled every --poll seconds (20). Commands never run in
parallel. A command whose output reports CUDA out of memory is retried after --oom-wait seconds (60),
after a new guard check (gen_music.py skips the candidates already written); after --oom-tries (3)
failures the runner stops. A command that fails for another reason stops the runner too.

One JSON line per command (start, end, guard line at start, exit code, OOM count) goes to --log.
The runner itself does no GPU work and lowers its priority to below-normal (never raises it).
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time

OOM_PATTERNS = ("out of memory", "outofmemoryerror", "cuda error: out of memory")


def lower_priority():
    try:
        import psutil
        p = psutil.Process()
        if os.name == "nt" and p.nice() in (psutil.NORMAL_PRIORITY_CLASS, psutil.ABOVE_NORMAL_PRIORITY_CLASS,
                                            psutil.HIGH_PRIORITY_CLASS, psutil.REALTIME_PRIORITY_CLASS):
            p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:  # noqa: BLE001  (psutil missing: the watchdog still enforces it)
        pass


HOLD_SAFETY = re.compile(r"\bram|\btemp|power|thermal|\bhot\b|\bwatt", re.I)  # "vram" does not match \bram
HOLD_VRAM = re.compile(r"vram|gpu mem|memory", re.I)


def read_guard(path, stale, vram_hold_ok=False):
    """(ok, used_mib, line, reason). With vram_hold_ok (the only GPU agent: a HOLD caused by GPU memory
    is this runner's own job), a HOLD whose reasons name only VRAM does not stop the next command; a
    HOLD for temperature, power or RAM, or one without a readable reason, always does. The command
    still starts only below --max-vram-mib."""
    try:
        age = time.time() - os.path.getmtime(path)
        with open(path, encoding="utf-8-sig", errors="replace") as f:  # the guard writes a BOM
            lines = f.read().splitlines()
    except OSError as e:
        return False, None, "", "guard unreadable: %s" % e
    first = lines[0].strip() if lines else ""
    reasons = lines[1].strip() if len(lines) > 1 else ""
    third = lines[2].strip() if len(lines) > 2 else ""
    m = re.search(r"vram=(\d+)/(\d+)", third)
    used = int(m.group(1)) if m else None
    if age > stale:
        return False, used, third, "guard file is %.0f s old" % age
    if first != "OK":
        own_vram = vram_hold_ok and reasons and HOLD_VRAM.search(reasons) and not HOLD_SAFETY.search(reasons)
        if not own_vram:
            return False, used, third, "guard says %r (%s)" % (first, reasons or "no reason given")
        print("[guard] HOLD for GPU memory only (%s): not a reason to wait" % reasons, flush=True)
    if used is None:
        return False, used, third, "no vram value"
    return True, used, third, ""


def wait_guard(args):
    t0, last = time.time(), ""
    while True:
        ok, used, line, reason = read_guard(args.guard, args.stale, args.vram_hold_ok)
        if ok and used < args.max_vram_mib:
            if time.time() - t0 > 1:
                print("[guard] go after %.0f s wait: %s" % (time.time() - t0, line), flush=True)
            else:
                print("[guard] go: %s" % line, flush=True)
            return line, time.time() - t0
        why = reason or "vram %d MiB >= %d" % (used, args.max_vram_mib)
        if why != last:
            print("[guard] waiting (%s): %s" % (why, line), flush=True)
            last = why
        time.sleep(args.poll)


def run_once(cmd, logf):
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace", bufsize=1)
    oom = False
    for line in p.stdout:
        sys.stdout.write(line)
        sys.stdout.flush()
        if logf:
            logf.write(line)
            logf.flush()
        if any(s in line.lower() for s in OOM_PATTERNS):
            oom = True
    return p.wait(), oom


def main():
    argv = sys.argv[1:]
    if "--" not in argv:
        raise SystemExit("usage: guarded_run.py [options] -- CMD ... [--then CMD ...]")
    i = argv.index("--")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--guard", default=os.path.join("work", "gpu_guard_status.txt"))
    ap.add_argument("--max-vram-mib", type=int, default=3500,
                    help="device memory in use (all processes) under which a command may start: 3500 with CPU offload "
                         "(about 6.3 GB of its own); about 2500 without offload (about 8.9 GB)")
    ap.add_argument("--vram-hold-ok", action="store_true",
                    help="the only GPU agent: a guard HOLD for GPU memory alone is our own use, not a reason to wait "
                         "(temperature, power, RAM or unknown reasons still are)")
    ap.add_argument("--poll", type=float, default=20.0)
    ap.add_argument("--stale", type=float, default=60.0)
    ap.add_argument("--oom-wait", type=float, default=60.0)
    ap.add_argument("--oom-tries", type=int, default=3)
    ap.add_argument("--log", default="", help="JSON lines, one per command")
    ap.add_argument("--output", default="", help="also append every command's output here")
    args = ap.parse_args(argv[:i])
    cmds, cur = [], []
    for a in argv[i + 1:]:
        if a == "--then":
            cmds.append(cur)
            cur = []
        else:
            cur.append(a)
    cmds.append(cur)
    cmds = [c for c in cmds if c]
    lower_priority()
    for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_MAX_THREADS", "NUMBA_NUM_THREADS"):
        os.environ[v] = "4"
    logf = open(args.output, "a", encoding="utf-8") if args.output else None
    for n, cmd in enumerate(cmds):
        failures = 0
        while True:
            guard_line, waited = wait_guard(args)
            t = time.time()
            print("[run %d/%d] %s" % (n + 1, len(cmds), " ".join(cmd)), flush=True)
            code, oom = run_once(cmd, logf)
            rec = {"cmd": cmd, "start": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)),
                   "seconds": round(time.time() - t, 1), "guard_wait_seconds": round(waited, 1),
                   "guard_at_start": guard_line, "exit": code, "oom": oom, "attempt": failures + 1}
            if args.log:
                with open(args.log, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec) + "\n")
            if oom:
                failures += 1
                print("[oom] CUDA out of memory (%d/%d)" % (failures, args.oom_tries), flush=True)
                if failures >= args.oom_tries:
                    print("[stop] %d out-of-memory failures on the same command" % failures, flush=True)
                    return 3
                time.sleep(args.oom_wait)
                continue
            if code != 0:
                print("[stop] exit code %d" % code, flush=True)
                return code
            break
    print("[done] %d commands" % len(cmds), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
