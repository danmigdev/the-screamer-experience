"""Check paired installed player races, native pose playback and deterministic traces.

Use an opt-in s2setup build, two independent installed roots, an expected
catalogue and a new private report directory. Repeat with --resume only on
your own unchanged report. No original progression or visual acceptance is
inferred from a development race.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s2_installed_smoke as smoke

coverage = smoke.s2_coverage
SIM_SECONDS_PER_LAP = 210


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=coverage.unique_object)


def checkpoint(inputs, row):
    encoded = json.dumps([inputs, row], sort_keys=True, allow_nan=False).encode()
    return dict(result=row, checksum=digest(encoded))


def sha(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def seconds(value):
    return type(value) in (float, int) and value > 0 and math.isfinite(value)


def valid_replay_clock(frames, finish, laps):
    # RunHeadless advances before recording and includes the final budget tick.
    if not seconds(finish) or not 3 * 60 < frames <= laps * SIM_SECONDS_PER_LAP * 60 + 1:
        return False
    # S2Replay requires the last sample at or up to one tick after the finish
    # (plus 1 us). The race summary rounds the finish to hundredths.
    lag = frames / 60 - 3 - finish
    return -.005 <= lag <= 1 / 60 + 1e-6 + .005


def read_case(path, inputs, key):
    """Check the same replay and retry evidence on resume and during reconciliation."""
    saved = read(path)
    row = saved['result']
    if (checkpoint(inputs, row) != saved or (row['track'], row['car']) != key
            or type(row['owner']) is not int or not 0 <= row['owner'] <= 15):
        raise ValueError('changed or stale case')
    attempts = row['attempts']
    if not isinstance(attempts, list) or not 1 <= len(attempts) <= 2:
        raise ValueError('Missing or unexpected attempt')
    for slot, attempt in enumerate(attempts):
        runs = attempt['races']
        if (type(attempt['slot']) is not int or attempt['slot'] != slot
                or not isinstance(runs, list) or len(runs) != 2):
            raise ValueError('Expected both tiers for the same grid position')
        # A smoke trace has no timed laps, final position or full replay.
        for race in runs:
            if 'error' in race:
                if set(race) != {'error'} or not isinstance(race['error'], str):
                    raise ValueError('Conflicting race outcome')
                continue
            if (not all(sha(race[k]) for k in ('trace', 'final', 'summary'))
                    or type(race['position']) is not int or not 1 <= race['position'] <= 4
                    or not isinstance(race['lap_times'], list)
                    or len(race['lap_times']) != inputs['laps'] or not all(map(seconds, race['lap_times']))
                    or type(race['frames']) is not int
                    or type(race['poses']) is not int or race['poses'] != 4 * race['frames']
                    or type(race['peak_mm']) not in (int, float) or not 0 <= race['peak_mm'] <= 250):
                raise ValueError('Incomplete race result')
            if (not valid_replay_clock(race['frames'], race['finish'], inputs['laps'])
                    or abs(sum(race['lap_times']) - race['finish']) > (inputs['laps'] + 1) * .006):
                raise ValueError('Inconsistent finish, lap times or replay duration')
        matched = 'error' not in runs[0] and runs[0] == runs[1]
        if attempt['matched'] is not matched:
            raise ValueError('Inconsistent comparison')
    first = attempts[0]
    won = first['matched'] and first['races'][0]['position'] == 1
    if (len(attempts) == 1) != won or row['passed'] is not all(a['matched'] for a in attempts):
        raise ValueError('Inconsistent retry or pair status')
    return row


def publish(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, allow_nan=False)
        file.write("\n")
    Path(file.name).replace(path)


def preflight(exe, root, expected, tier):
    state = smoke.checked_selection(exe, root)
    folder = root / "s2-local/versions" / state["id"]
    index = folder / "content-index.json"
    hd = tier in ("offline-hd", "gpu")
    result = coverage.coverage(read(index), expected, folder, hd)
    if state["tier"] != tier or not result["passed"] or not result["cases"]:
        raise ValueError(f"{tier} coverage refused: {result['counts']}")
    cases = {}
    for case in result["cases"]:
        key = case["track"], case["car"]
        path = (folder / case["file"]).resolve(strict=True)
        if (key in cases or case["hd"] != hd or not 0 <= case["owner"] <= 15
                or path.parent != folder / "tracks" or path.suffix.lower() != ".scrm"):
            raise ValueError("duplicate or invalid installed selection")
        cases[key] = (path, case["owner"])
    if cases.keys() != coverage.catalogue(expected)[2]:
        raise ValueError("incomplete coverage")
    return dict(selection=state, index_sha256=digest(index.read_bytes())), cases


def position_trace(data, frames, slot):
    """Only 'wall' is host time. Keep every other field, including the simulation clock."""
    lines = data.splitlines()
    header = "wall,clock,phase,local" + "".join(f",kind{i},x{i},y{i},z{i},delay{i}" for i in range(4))
    if len(lines) != frames + 1 or frames < 2 or lines[0] != header.encode():
        raise ValueError("incomplete position trace")
    check = hashlib.sha256()
    roles = [b"L" if i == slot else b"A" for i in range(4)]
    for i, line in enumerate(lines[1:], 1):
        wall, _, row = line.partition(b",")
        fields = row.split(b",")
        # RaceSession sets phase from the unrounded clock. WriteTrace can print zero on either side of GO.
        clock = float(fields[0])
        if (len(fields) != 23 or fields[3::5] != roles or fields[1] not in (b"1", b"2")
                or (clock < 0 and fields[1] != b"1") or (clock > 0 and fields[1] != b"2")
                or int(fields[2]) != slot or not math.isfinite(float(wall))
                or abs(clock - (i / 60 - 3)) > .00001
                or not all(math.isfinite(float(v)) for j, v in enumerate(fields) if j % 5 != 3)):
            raise ValueError(f"invalid position sample {i}")
        check.update(row + b"\n")
    return check.hexdigest(), digest(row)


def validate(log, trace, laps, hd, slot):
    def one(pattern, text=log):
        matches = re.findall(pattern, text, re.M)
        if len(matches) != 1:
            raise ValueError(f"missing or ambiguous evidence for {pattern[:28]}")
        return matches[0]

    if ("[error]" in log.lower() or ("HD textures:" in log) != hd
            or f"single player, {laps} laps, 4 cars, autopilot" not in log):
        raise ValueError("wrong race, texture tier or engine error")
    if log.count("[race] summary:") != 2 or log.count("[s2-check] replay") != 1 or log.count("Body check:") != 1:
        raise ValueError("missing or ambiguous race, replay or body summary")
    count, poses = map(int, one(r"\[s2-check\] replay (\d+) frames, 4 cars, (\d+) poses \[PASS\]\r?$"))
    peak, samples = one(r"Body check: .*?max ([0-9.]+) mm .*?, 0 of (\d+) car-frames beyond 250 mm \[PASS\]\r?$")
    if count * 4 != poses or int(samples) != poses or float(peak) > 250:
        raise ValueError("incomplete playback or chassis measurements")
    final = one(r"\[race\] summary: (player [^\r\n]+)")
    if (not final.startswith(f"player P{slot + 1},") or f", {laps}/{laps} laps " not in final
            or ", finished, " not in final):
        raise ValueError("player did not finish")
    timed, best = one(r"timed laps ([0-9. /]+), best ([0-9.]+) s, finished,", final)
    times = [float(t) for t in timed.split("/")]
    elapsed, position = one(r"\[race\] summary: finished in ([0-9.]+) s, position (\d+)\r?$")
    seconds = float(elapsed)
    if (len(times) != laps or min(times) <= 0 or float(best) != min(times)
            or abs(sum(times) - seconds) > (laps + 1) * .006
            or not valid_replay_clock(count, seconds, laps) or not 1 <= int(position) <= 4):
        raise ValueError("inconsistent race times or position")
    # Summary-only logs remain usable. TrackProgress prints the same crossing, place and best as LogSummary.
    event = f"[race] P{slot + 1} finished:"
    if event in log:
        time, place, lap = one(re.escape(event) + r" ([0-9.]+) s, position (\d+), best lap ([0-9.]+) s"
                               r"(?: \([^\r\n]*\))?\r?$")
        if log.count(event) != 1 or (float(time), int(place), float(lap)) != (seconds, int(position), float(best)):
            raise ValueError("inconsistent player finish event")
    trajectory, end = position_trace(trace, count, slot)
    return dict(frames=count, poses=poses, peak_mm=float(peak), finish=seconds, position=int(position),
                lap_times=times, trace=trajectory, final=end, summary=digest(final.encode()))


def engine_error(code, log, laps, hd, slot):
    """The headless driver refuses an unfinished race before checking replay poses."""
    fallback = f"engine exit {code}"
    if (code != 1 or "[error]" in log.lower() or ", finished," in log or ("HD textures:" in log) != hd
            or log.count("[race] single player,") != 1 or log.count("[race] summary:") != 1
            or log.count("[s2-check] replay") != 1 or log.count("[FAIL]") != 1):
        return fallback
    header = re.search(rf"\[race\] single player, {laps} laps, 4 cars, autopilot\r?$", log, re.M)
    number = r"[0-9]+\.[0-9]+"
    summary = re.search(rf"\[race\] summary: player P{slot + 1}, race clock {number} s, ([0-9])/{laps} laps "
                        rf"\(progress {number}\), timed laps (-|{number}(?: / {number})*), "
                        rf"best {number} s, not finished, wall hits [0-9]+", log)
    refusal = re.search(r"\[s2-check\] replay [1-9][0-9]* frames, 4 cars, 0 poses \[FAIL\]\r?$", log, re.M)
    if not header or not summary or not refusal or not header.start() < summary.start() < refusal.start():
        return fallback
    done = int(summary[1])
    timed = [] if summary[2] == "-" else summary[2].split(" / ")
    if done >= laps or len(timed) != done:
        return fallback
    return f"{fallback} (player did not finish, {done}/{laps} laps completed, replay verification skipped)"


def attempt(exe, pack, owner, hd, laps, slot, logdir):
    with tempfile.TemporaryDirectory() as work:
        args = [exe, "--track", pack, "--autopilot", "--player-car", str(owner), "--player-slot", str(slot),
                "--laps", str(laps), "--opponents", "3", "--music", "off", "--settings", "private.json",
                "--records", "records.json", "--ghost-dir", "ghosts", "--sim-only", str(laps * SIM_SECONDS_PER_LAP),
                "--trace", "race.csv", "--verify-s2-replay"]
        output = b""
        trace = Path(work) / "race.csv"
        try:
            proc = subprocess.run(args, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180 * laps)
            output = proc.stdout
            log = output.decode("utf-8", errors="replace")
            if proc.returncode:
                raise ValueError(engine_error(proc.returncode, log, laps, hd, slot))
            model = rf"^\[info\]  \[s2-check\] player slot {slot}, assigned model {owner}\r?$"
            if log.count("[s2-check] player slot") != 1 or not re.search(model, log, re.M):
                raise ValueError("missing or inconsistent player model assignment")
            return validate(log, trace.read_bytes(), laps, hd, slot)
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            logdir = Path(tempfile.mkdtemp(prefix=logdir.name + "-", dir=logdir.parent))
            (logdir / "run.log").write_bytes(getattr(error, "output", None) or output or str(error).encode())
            if trace.exists() and trace.stat().st_size:
                (logdir / "race.csv").write_bytes(trace.read_bytes())
            return {"error": str(error) if isinstance(error, ValueError) else type(error).__name__}


def paired(exe, key, inputs, laps, folder):
    results = []
    for slot in (0, 1):
        races = [attempt(exe, path, owner, bool(tier), laps, slot, folder / f"failure-{slot}-{tier}")
                 for tier, (path, owner) in enumerate(inputs)]
        matched = all("error" not in r for r in races) and races[0] == races[1]
        results.append(dict(slot=slot, races=races, matched=matched))
        if matched and races[0]["position"] == 1:
            break
    return dict(track=key[0], car=key[1], owner=inputs[0][1], attempts=results,
                passed=all(r["matched"] for r in results))


def run(exe, roots, expected, out, jobs, laps, resume, hd_tier="offline-hd"):
    if hd_tier not in ("offline-hd", "gpu"):
        raise ValueError("choose offline-hd or gpu as the comparison tier")
    if jobs < 1 or not 1 <= laps <= 5 or any(out.is_relative_to(r) for r in roots):
        raise ValueError("use positive concurrency, one to five laps and a separate output directory")
    request = read(expected)
    tiers = ("cpu", hd_tier)
    selections, cases = zip(*(preflight(exe, r, request, t) for r, t in zip(roots, tiers)))
    keys = sorted(cases[0])
    if cases[0].keys() != cases[1].keys() or any(cases[0][k][1] != cases[1][k][1] for k in keys):
        raise ValueError("installation rosters differ")
    identity = dict(schema=1, mode="offline arcade autopilot with three rivals", laps=laps,
                    tiers=list(selections), expected=digest(expected.read_bytes()), exe=digest(exe.read_bytes()),
                    harness=[digest(Path(p).read_bytes()) for p in (__file__, smoke.__file__, coverage.__file__)])
    if resume:
        if read(out / "inputs.json") != identity:
            raise ValueError("different inputs, use a fresh report")
    else:
        out.mkdir(parents=True)
        publish(out / "inputs.json", identity)

    def check(i):
        key = keys[i]
        folder = out / str(i)
        result = folder / "case.json"
        if resume and result.is_file():
            try:
                row = read_case(result, identity, key)
            except (TypeError, KeyError, OverflowError) as error:
                raise ValueError("invalid race checkpoint") from error
            if row["owner"] != cases[0][key][1]:
                raise ValueError("changed or stale case")
            return row
        folder.mkdir(exist_ok=True)
        row = paired(exe, key, [c[key] for c in cases], laps, folder)
        publish(result, checkpoint(identity, row))
        return row

    rows = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for task in as_completed([pool.submit(check, i) for i in range(len(keys))]):
            rows.append(task.result())
            if len(rows) % 12 == 0:
                print(f"{len(rows)}/{len(keys)} pairs, {sum(not r['passed'] for r in rows)} failed", flush=True)
    for r, t, info in zip(roots, tiers, selections):
        if smoke.checked_selection(exe, r) != info["selection"]:
            raise ValueError(f"selected {t} installation changed")
    if digest(exe.read_bytes()) != identity["exe"] or digest(expected.read_bytes()) != identity["expected"]:
        raise ValueError("build or expectation changed")
    rows.sort(key=lambda r: (r["track"], r["car"]))
    all_runs = [race for row in rows for pair in row["attempts"] for race in pair["races"]]
    report = dict(inputs=identity, planned=2 * len(keys), attempted=len(all_runs), rejected=0, skipped=0,
                  finished=sum("finish" in r for r in all_runs), failed=sum("error" in r for r in all_runs),
                  failed_pairs=sum(not r["passed"] for r in rows), cases=rows)
    publish(out / "results.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("exe", "cpu", "hd", "expected", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--laps", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--hd-tier", choices=("offline-hd", "gpu"), default="offline-hd",
                        help="require this exact native selection in the --hd installation root")
    args = parser.parse_args()
    try:
        report = run(args.exe.resolve(), [args.cpu.resolve(), args.hd.resolve()], args.expected.resolve(),
                     args.out.resolve(), args.jobs, args.laps, args.resume, args.hd_tier)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print("Installed race check failed:", error, file=sys.stderr)
        return 1
    print({k: v for k, v in report.items() if k not in ("inputs", "cases")})
    return int(bool(report["failed_pairs"]))


if __name__ == "__main__":
    sys.exit(main())
