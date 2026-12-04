r"""CD audio tracks of the user's Screamer CD image (.cue + .bin) -> WAV, with checks.

    work\agent_music\venv\Scripts\python tools\cd_audio.py --info
    work\agent_music\venv\Scripts\python tools\cd_audio.py [--cue game\Screamer\cd\Screamer.cue]
                                                           [--out work\agent_music\original] [--tracks 2-8]

The cue gives each track's start as INDEX 01 MM:SS:FF (75 frames = sectors per second) inside
the BINARY file; a raw sector is 2352 bytes, for audio 588 frames of 16-bit stereo 44.1 kHz
PCM. A track ends where the next one starts (its INDEX 00 when it has a pregap, otherwise its
INDEX 01); the last track ends at the end of the file.

Checks written to <out>/tracks.json and printed:
  - length of each WAV against the cue (sector count x 588 frames);
  - byte order: CD-DA in a .bin is little-endian; byte-swapped audio is white noise, so the
    smoothness (mean |first difference| / mean |sample|) of both orders is compared;
  - sample alignment: the same smoothness at byte offsets 1 and 3 (a start off by one byte
    turns the whole track into noise);
  - boundaries: level of the first / last 10 ms and the step between the last sample of a
    track and the first of the next (a click shows up as a large step at a non-silent cut);
  - sound outside the music: short bursts in the silence before / after it (the user's image
    has two 20-30 ms near-full-scale bursts after the music of tracks 02-07; a player must
    skip the silence, as the engine does).

The WAVs are derived from the user's own game data: analysis only, never committed or
redistributed, never fed to a music model.
"""

import argparse
import json
import os
import re
import sys
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECTOR = 2352
FRAMES_PER_SECTOR = SECTOR // 4  # 588 stereo 16-bit frames
RATE = 44100


def msf_to_sectors(msf):
    m, s, f = (int(x) for x in msf.split(":"))
    return (m * 60 + s) * 75 + f


def sectors_to_msf(n):
    return "%02d:%02d:%02d" % (n // 4500, n // 75 % 60, n % 75)


def parse_cue(cue_path):
    """Returns (bin_path, [track dicts]) with start/end sectors (end exclusive)."""
    tracks = []
    bin_path = None
    cur = None
    with open(cue_path, "r", encoding="latin-1") as f:
        for line in f:
            line = line.strip()
            m = re.match(r'FILE\s+"?(.*?)"?\s+(\w+)$', line, re.I)
            if m:
                if bin_path is not None:
                    raise SystemExit("multi-file cue sheets are not supported")
                bin_path = os.path.join(os.path.dirname(cue_path), m.group(1))
                continue
            m = re.match(r"TRACK\s+(\d+)\s+(\S+)", line, re.I)
            if m:
                cur = {"number": int(m.group(1)), "type": m.group(2).upper(), "index": {}}
                tracks.append(cur)
                continue
            m = re.match(r"INDEX\s+(\d+)\s+(\d+:\d+:\d+)", line, re.I)
            if m and cur is not None:
                cur["index"][int(m.group(1))] = msf_to_sectors(m.group(2))
    if bin_path is None or not tracks:
        raise SystemExit("no FILE / TRACK in " + cue_path)
    total = os.path.getsize(bin_path)
    if total % SECTOR:
        print("warning: %s is not a whole number of %d-byte sectors" % (bin_path, SECTOR))
    total_sectors = total // SECTOR
    for i, t in enumerate(tracks):
        t["start"] = t["index"].get(1, t["index"].get(0))
        if i + 1 < len(tracks):
            nxt = tracks[i + 1]["index"]
            t["end"] = nxt.get(0, nxt.get(1))
        else:
            t["end"] = total_sectors
        t["sectors"] = t["end"] - t["start"]
        t["seconds"] = t["sectors"] / 75.0
    return bin_path, tracks


def read_track(bin_path, t, byte_offset=0, max_sectors=None):
    n = t["sectors"] if max_sectors is None else min(t["sectors"], max_sectors)
    with open(bin_path, "rb") as f:
        f.seek(t["start"] * SECTOR + byte_offset)
        raw = f.read(n * SECTOR)
    raw = raw[: len(raw) // 4 * 4]
    return np.frombuffer(raw, dtype="<i2").reshape(-1, 2)


def smoothness(x):
    """mean |first difference| / mean |sample|: ~0.05-0.4 for music, ~1.4 for white noise."""
    x = x.astype(np.float64)
    a = np.mean(np.abs(x))
    if a < 1.0:
        return float("nan")
    return float(np.mean(np.abs(np.diff(x, axis=0))) / a)


def dbfs(x):
    if x.size == 0:
        return -120.0
    r = np.sqrt(np.mean((x.astype(np.float64) / 32768.0) ** 2))
    return float(20 * np.log10(max(r, 1e-6)))


def check_track(bin_path, t, pcm):
    res = {}
    res["frames"] = int(pcm.shape[0])
    res["expected_frames"] = t["sectors"] * FRAMES_PER_SECTOR
    res["length_ok"] = res["frames"] == res["expected_frames"]
    # Byte order and alignment on a loud stretch from the middle of the track.
    mid = pcm[pcm.shape[0] // 2 - RATE * 5 : pcm.shape[0] // 2 + RATE * 5]
    le = smoothness(mid)
    be = smoothness(mid.byteswap())
    res["smoothness_le"] = round(le, 4)
    res["smoothness_swapped"] = round(be, 4)
    res["byte_order_ok"] = le < 0.6 and be > le * 2
    # Same 10 s read at byte offsets 0..3: an odd offset splits every sample across two and must
    # be noise. (Offset 2 shifts L/R by one sample and is as smooth as 0: not decidable here.)
    probe = {"start": t["start"] + max(0, t["sectors"] // 2 - 75 * 5), "sectors": min(t["sectors"], 75 * 10)}
    offsets = {off: round(smoothness(read_track(bin_path, probe, byte_offset=off)), 4) for off in range(4)}
    res["smoothness_by_byte_offset"] = offsets
    res["alignment_ok"] = all(offsets[0] * 2 < offsets[o] for o in (1, 3))
    ten_ms = RATE // 100
    res["start_10ms_dbfs"] = round(dbfs(pcm[:ten_ms]), 1)
    res["end_10ms_dbfs"] = round(dbfs(pcm[-ten_ms:]), 1)
    res["first_sample"] = [int(v) for v in pcm[0]]
    res["last_sample"] = [int(v) for v in pcm[-1]]
    # Largest sample-to-sample step at the edges vs the track's typical large step.
    d = np.abs(np.diff(pcm.astype(np.int32), axis=0)).max(axis=1)
    typical = float(np.percentile(d, 99.9))
    res["edge_step_start"] = int(max(abs(int(pcm[0, 0])), abs(int(pcm[0, 1])), d[:ten_ms].max()))
    res["edge_step_end"] = int(max(abs(int(pcm[-1, 0])), abs(int(pcm[-1, 1])), d[-ten_ms:].max()))
    res["p999_step"] = round(typical, 1)
    # Sound outside the music: regions of 10 ms blocks with any sample above -66 dBFS; the
    # longest is the music, the others (short bursts in the silence) are clicks for a player
    # that keeps the silence around the music.
    a = np.abs(pcm.astype(np.int32)).max(axis=1)
    blk = RATE // 100
    nb = len(a) // blk
    on = (a[: nb * blk].reshape(nb, blk) > 16).any(axis=1)
    edges = np.flatnonzero(np.diff(np.r_[0, on.astype(np.int8), 0]))
    regions = list(zip(edges[0::2], edges[1::2]))
    music = max(regions, key=lambda r: r[1] - r[0]) if regions else (0, 0)
    res["music_s"] = [round(music[0] * 0.01, 2), round(music[1] * 0.01, 2)]
    res["bursts_outside_music"] = [
        {"start_s": round(s * 0.01, 2), "after_music_s": round((s - music[1]) * 0.01, 2), "length_s": round((e - s) * 0.01, 2),
         "peak": round(float(a[s * blk : e * blk].max()) / 32768.0, 3)}
        for s, e in regions if (s, e) != music]
    res["peak_dbfs"] = round(float(20 * np.log10(max(np.abs(pcm.astype(np.int32)).max(), 1) / 32768.0)), 2)
    res["rms_dbfs"] = round(dbfs(pcm), 1)
    return res


def write_wav(path, pcm):
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.ascontiguousarray(pcm.astype("<i2")).tobytes())


def parse_range(s):
    out = []
    for part in s.split(","):
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cue", default=os.path.join(ROOT, "game", "Screamer", "cd", "Screamer.cue"))
    ap.add_argument("--out", default=os.path.join(ROOT, "work", "agent_music", "original"))
    ap.add_argument("--tracks", default="", help="e.g. 2-8 (default: every AUDIO track)")
    ap.add_argument("--info", action="store_true", help="list the tracks and exit")
    args = ap.parse_args()

    bin_path, tracks = parse_cue(args.cue)
    print("%s: %d tracks, %d sectors" % (os.path.basename(bin_path), len(tracks), tracks[-1]["end"]))
    for t in tracks:
        print("  %02d %-10s start %s (%6d)  length %s  %6.1f s" % (
            t["number"], t["type"], sectors_to_msf(t["start"]), t["start"], sectors_to_msf(t["sectors"]), t["seconds"]))
    if args.info:
        return 0

    wanted = parse_range(args.tracks) if args.tracks else [t["number"] for t in tracks if t["type"] == "AUDIO"]
    os.makedirs(args.out, exist_ok=True)
    report = {"cue": os.path.abspath(args.cue), "bin": os.path.abspath(bin_path), "tracks": []}
    prev = None
    ok = True
    for t in tracks:
        if t["number"] not in wanted:
            prev = None
            continue
        if t["type"] != "AUDIO":
            print("track %02d is %s, skipped" % (t["number"], t["type"]))
            continue
        pcm = read_track(bin_path, t)
        name = "track%02d.wav" % t["number"]
        write_wav(os.path.join(args.out, name), pcm)
        c = check_track(bin_path, t, pcm)
        entry = {"number": t["number"], "file": name, "start_sector": t["start"], "sectors": t["sectors"],
                 "cue_seconds": round(t["seconds"], 3), "wav_seconds": round(pcm.shape[0] / RATE, 3), "checks": c}
        if prev is not None and prev["number"] == t["number"] - 1:
            step = int(np.abs(prev["last"].astype(np.int32) - pcm[0].astype(np.int32)).max())
            entry["checks"]["step_from_previous_track"] = step
        report["tracks"].append(entry)
        good = c["length_ok"] and c["byte_order_ok"] and c["alignment_ok"]
        ok = ok and good
        print("%s  %7.2f s (cue %7.2f)  len %s  LE %.3f vs swapped %.3f  align %s  "
              "start %6.1f dBFS end %6.1f dBFS  edge steps %d/%d (p99.9 %d)  peak %.2f dBFS  bursts in the silence: %s" % (
                  name, entry["wav_seconds"], entry["cue_seconds"], "ok" if c["length_ok"] else "MISMATCH",
                  c["smoothness_le"], c["smoothness_swapped"], "ok" if c["alignment_ok"] else "OFF",
                  c["start_10ms_dbfs"], c["end_10ms_dbfs"], c["edge_step_start"], c["edge_step_end"],
                  c["p999_step"], c["peak_dbfs"],
                  ", ".join("%.2f s long, %.2f s after the music, peak %.2f" % (b["length_s"], b["after_music_s"], b["peak"])
                            for b in c["bursts_outside_music"]) or "none"))
        prev = {"number": t["number"], "last": pcm[-1]}
    with open(os.path.join(args.out, "tracks.json"), "w") as f:
        json.dump(report, f, indent=1)
    print("checks %s; report %s" % ("passed" if ok else "FAILED", os.path.join(args.out, "tracks.json")))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
