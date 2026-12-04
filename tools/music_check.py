r"""Automatic checks of generated music (phase B), loudness normalisation and selection.

    set PY=work\agent_music\venv\Scripts\python.exe
    %PY% tools\music_check.py calibrate                  similarity baseline between the originals + self-test
    %PY% tools\music_check.py check [--slots map1,...] [--select] [--pick map1=FILE] [--force]
    %PY% tools\music_check.py select map1 map1_c2_s3002  make a candidate the slot's song (+ page)
                              [--override-style]          (one that fails the style check: the user's call)
    %PY% tools\music_check.py listen                   rebuild work\agent_music\new\listen.html
    %PY% tools\music_check.py file X.flac [--bpm 146]    one file, report only

`check` reads every candidate in work\agent_music\new\<slot>\*.flac (with the JSON sidecar of
tools/gen_music.py: target bpm, brief), runs tools/music_analysis.py's analysis on it (tempo, key,
loudness, spectrum, sections, energy) and measures:
  - tempo: line fit of the beat times per 20 s window; median against the brief's bpm (octave
    equivalent allowed), spread of the windows (stability);
  - clipping: samples at full scale before normalisation;
  - silences and gaps: 50 ms frames below -45 dBFS inside the piece (dropouts), lead / tail silence;
  - loop point: a bar-aligned point late in the song whose next two bars match the first two
    (beat chroma + timbre, same level); the file is cut a crossfade length (the engine's
    --music-crossfade, 3 s) after it, so the engine's end-to-start crossfade lands on the beat;
  - loudness: integrated LUFS, then linear gain to -14 LUFS with the true peak under -1 dBTP (a
    look-ahead limiter on the peaks only where the gain alone would exceed it), FLAC 24-bit 48 kHz;
  - ending: fade, short tail or hard cut of the generated audio (before the loop cut);
  - quality proxies against the slot's original (from its brief): spectral balance, loudness
    range and peak-to-loudness ratio, mid-range density (spectral flatness), riff repetition
    (bar-to-bar similarity), the longest static stretch (near-identical bars), intro length;
  - similarity guard: the candidate's beat-synchronous chroma (melody register C4-C7, bass C1-C3,
    full range) as centred 8-beat windows, compared with every original track's
    (work\agent_music\briefs\features\trackNN.npz) over all 12 transpositions and beat rates
    x0.5 / x1 / x2. The score is the best mean similarity along 32 consecutive windows in order
    (about 10 bars following the original's: a copied passage, not a shared chord). Flag (never
    selected): above the most similar pair of different originals plus a margin; warn (listen
    first): above that pair. Thresholds come from `calibrate`, which also checks that a
    pitch-shifted, time-stretched excerpt of an original is caught;
  - style (hard filter): tools/music_style.py (AudioSet tagger, CPU, in ACE-Step's venv: run as a
    subprocess, results cached) must hear distorted-guitar hard rock at least at the originals'
    level and no more electronic music / synthesizer than they have (thresholds from
    `music_style.py calibrate`: the originals pass, the 54 electronic candidates of the first batch
    fail). A candidate that fails it is never selected automatically; `select --override-style`
    is the user's decision after listening.
Ranking: score = tempo accuracy + loop seam + originality (distance from the originals) + style
margin - quality penalties; the best candidate that passes every check is the default pick.
Writes work\agent_music\new\<slot>\report.json (cached: only new candidates are analysed unless
--force), normalised copies in new\<slot>\norm\, with --select the best candidate that passes every
check (none: the slot keeps its pick; `--select-fallback` takes the best unflagged one in the right
style) to new\selected\<slot>.flac (what `--music new` plays) with new\selected\selection.json (an
automatic pick from a pilot batch is marked "pilot pick, awaiting the user's ear"), and the listening
page new\listen.html with MP3 (V0) copies in new\<slot>\listen\ (FLAC masters kept).
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import time

# Shared machine: at most 4 CPU threads per process (before numpy / numba load).
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_MAX_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "4")

import numpy as np  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import music_analysis as ma  # noqa: E402
import music_style as ms  # noqa: E402  (stdlib at import: the model itself runs in a subprocess)

AM = ma.AM
ACE_PY = os.path.join(AM, "acestep", "venv", "Scripts" if os.name == "nt" else "bin", "python.exe" if os.name == "nt" else "python")
BRIEFS = os.path.join(AM, "briefs")
NEW = os.path.join(AM, "new")
SELECTED = os.path.join(NEW, "selected")
CAL = os.path.join(BRIEFS, "similarity_calibration.json")
TARGET_LUFS = -14.0
TARGET_TP = -1.0
WIN = 8  # beats per comparison window (two bars of 4/4)


# ----------------------------------------------------------------------------------- similarity

def windows(X, win=WIN):
    """Beat chroma (12 x n) -> centred, normalised windows of `win` beats (n - win + 1, 12 * win)."""
    X = X / (np.linalg.norm(X, axis=0, keepdims=True) + 1e-9)
    X = X - X.mean(axis=1, keepdims=True)  # remove the key profile: keep the motion
    n = X.shape[1] - win + 1
    if n < 1:
        return np.zeros((0, 12 * win))
    W = np.stack([X[:, i : i + win].T.reshape(-1) for i in range(n)])
    W -= W.mean(axis=1, keepdims=True)
    return W / (np.linalg.norm(W, axis=1, keepdims=True) + 1e-9)


def rate(X, factor):
    if factor == 1:
        return X
    if factor == 2:  # candidate beats twice as fast as the original's: merge pairs
        n = X.shape[1] // 2 * 2
        return 0.5 * (X[:, 0:n:2] + X[:, 1:n:2])
    return np.repeat(X, 2, axis=1)  # factor 0.5: split each beat


def sustained(S, L):
    """Largest mean of L consecutive cells along any diagonal of S (L consecutive windows of the
    candidate matching L consecutive windows of the original, in order)."""
    n, m = S.shape
    if n < L or m < L:
        return -1.0
    # Skew so that every diagonal is a column, then a running sum down the columns.
    P = np.zeros((n, n + m + n))
    P[:, n : n + m] = S
    st = P.strides
    D = np.lib.stride_tricks.as_strided(P, shape=(n, n + m), strides=(st[0] + st[1], st[1]))
    C = np.vstack([np.zeros((1, n + m)), np.cumsum(D, axis=0)])
    return float(((C[L:] - C[:-L]) / L).max())


def compare(cand, orig, L):
    """Sustained similarity of cand to orig (12 x n beat chroma each) over the 12 transpositions
    and beat rates x1, x2, x0.5 (the beat tracker may count half or double time)."""
    Wo = windows(orig)
    best = {"sustained": -1.0, "shift": 0, "rate": 1}
    for factor in (1, 2, 0.5):
        C = rate(cand, factor)
        for r in range(12):
            Wc = windows(np.roll(C, r, axis=0))
            if len(Wc) == 0 or len(Wo) == 0:
                continue
            v = sustained(Wc @ Wo.T, L)
            if v > best["sustained"]:
                best = {"sustained": v, "shift": r, "rate": factor}
    return best


KINDS = ("melody", "bass", "full")


def load_originals():
    out = {}
    for p in sorted(glob.glob(os.path.join(BRIEFS, "features", "track*.npz"))):
        z = np.load(p)
        out[os.path.splitext(os.path.basename(p))[0]] = {
            "melody": z["beat_melody_chroma"], "bass": z["beat_bass_chroma"], "full": z["beat_chroma"]}
    if not out:
        raise SystemExit("no original features in %s: run tools/music_analysis.py first" % BRIEFS)
    return out


def feat_of(f):
    return {"melody": f["beat_melody_chroma"], "bass": f["beat_bass_chroma"], "full": f["beat_chroma"]}


def guard(feat, originals, cal):
    """flag: more similar than any two originals are to each other, by a margin (never selected);
    warn: more similar than the most similar pair of originals (listen before using)."""
    res, flagged, warned = {}, False, False
    for name, o in originals.items():
        r = {}
        for kind in KINDS:
            c = compare(feat[kind], o[kind], cal["L"])
            c["flag"] = c["sustained"] >= cal[kind]["flag"]
            c["warn"] = c["sustained"] >= cal[kind]["cross_max"]
            flagged |= c["flag"]
            warned |= c["warn"]
            c["sustained"] = round(c["sustained"], 3)
            r[kind] = c
        res[name] = r
    return flagged, warned, res


def cmd_calibrate(args):
    """The sustained similarity between different originals (same style and production, different
    pieces) is the baseline; the flag threshold sits a margin above the most similar pair. Self-test:
    a pitch-shifted (+2 semitones), time-stretched (x1.06) excerpt of an original must be flagged
    against its source and not against another original."""
    ma.lazy_imports()
    originals = load_originals()
    names = sorted(originals)
    stats = {k: [] for k in KINDS}
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            row = [a, b]
            for kind in KINDS:
                v = compare(originals[a][kind], originals[b][kind], args.L)["sustained"]
                stats[kind].append(v)
                row.append(round(v, 3))
            pairs.append(row)
            print("%s vs %s: melody %.3f, bass %.3f, full %.3f" % tuple(row))
    cal = {"L": args.L, "window_beats": WIN, "margin": args.margin}
    for kind in KINDS:
        v = np.array(stats[kind])
        cal[kind] = {"cross_max": round(float(v.max()), 3), "cross_median": round(float(np.median(v)), 3),
                     "flag": round(float(v.max()) + args.margin, 3)}
    src = os.path.join(AM, "original", args.selftest + ".wav")
    _, _, y22 = ma.load(src)
    seg = y22[60 * ma.SR : 120 * ma.SR]
    import librosa
    disguised = librosa.effects.time_stretch(librosa.effects.pitch_shift(seg, sr=ma.SR, n_steps=2), rate=1.06)
    feat = feat_of(ma.beat_features(disguised))
    flagged, _, res = guard(feat, {args.selftest: originals[args.selftest]}, cal)
    other = [n for n in names if n != args.selftest][0]
    flagged_other, _, res_other = guard(feat, {other: originals[other]}, cal)
    cal["selftest"] = {"source": args.selftest, "transform": "60-120 s, +2 semitones, x1.06 tempo",
                       "flagged_against_source": flagged, "against_source": res[args.selftest],
                       "flagged_against_other": flagged_other, "other": other, "against_other": res_other[other]}
    cal["pairs"] = pairs
    with open(CAL, "w") as fo:
        json.dump(cal, fo, indent=1)
    print(json.dumps({k: v for k, v in cal.items() if k != "pairs"}, indent=1))
    ok = flagged and not flagged_other
    print("self-test %s; calibration written to %s" % ("passed" if ok else "FAILED", CAL))
    return 0 if ok else 1


# ----------------------------------------------------------------------------------- other checks

SLOT_ORDER = ["title", "menu", "map1", "map2", "map3", "map4", "map5", "map6"]
SLOT_USE = {"title": "title screen and attract (demo) mode", "menu": "menus (car and track selection, options)",
            "map1": "races on MAP1", "map2": "races on MAP2", "map3": "races on MAP3", "map4": "races on MAP4",
            "map5": "races on MAP5", "map6": "races on MAP6"}
STATIC_FAIL_S = 30.0  # longest near-identical stretch the originals have is about 11 s
STATIC_THR = 0.97  # bar similarity (chroma + timbre) counted as "the same bar again"


def ffmpeg_path(given):
    p = given or shutil.which("ffmpeg")
    if not p:
        raise SystemExit("ffmpeg not found (PATH or --ffmpeg)")
    return p


def gaps(mono, sr, thresh_db=-45.0, min_len=0.3):
    win = int(0.05 * sr)
    n = len(mono) // win
    r = ma.db(np.sqrt(np.mean(mono[: n * win].reshape(n, win) ** 2, axis=1)))
    quiet = r < thresh_db
    lead = int(np.argmax(~quiet)) if (~quiet).any() else n
    tail = int(np.argmax(~quiet[::-1])) if (~quiet).any() else n
    out = []
    i = lead
    while i < n - tail:
        if quiet[i]:
            j = i
            while j < n - tail and quiet[j]:
                j += 1
            if (j - i) * 0.05 >= min_len:
                out.append([round(i * 0.05, 2), round((j - i) * 0.05, 2)])
            i = j
        else:
            i += 1
    return lead * 0.05, tail * 0.05, out


def ending(mono, sr, tail_s):
    """Shape of the generated ending: fade, short tail or hard cut (before the loop cut)."""
    body = mono[: max(1, len(mono) - int(tail_s * sr))]
    seg = lambda a, b: float(ma.db(np.sqrt(np.mean(body[max(0, a) : max(1, b)] ** 2))))  # noqa: E731
    ref = seg(len(body) // 4, 3 * len(body) // 4)
    last50 = seg(len(body) - int(0.05 * sr), len(body))
    last3 = seg(len(body) - 3 * sr, len(body))
    kind = "cut" if last50 > ref - 6 else ("fade" if last3 < ref - 12 else "tail")
    return {"kind": kind, "body_db": round(ref, 1), "last_50ms_db": round(last50, 1), "last_3s_db": round(last3, 1)}


def tempo_ok(measured, target, tol=0.02):
    if not target:
        return True, 1.0
    for f in (1.0, 2.0, 0.5):
        if abs(measured * f / target - 1.0) <= tol:
            return True, f
    return False, 1.0


def bar_features(bt, beat_chroma, beat_mfcc, bar_starts):
    """Per-bar feature (normalised chroma + scaled timbre), as music_analysis' structure uses."""
    n = min(beat_chroma.shape[1], beat_mfcc.shape[1])
    if len(bar_starts) < 4:
        return np.zeros((0, 24))
    phase = int(np.argmin(np.abs(bt - bar_starts[0])))
    nb = (n - phase) // 4
    bc = beat_chroma[:, phase : phase + nb * 4].reshape(12, nb, 4).mean(axis=2).T
    bm = beat_mfcc[:, phase : phase + nb * 4].reshape(13, nb, 4).mean(axis=2).T
    mz = (bm - bm.mean(0)) / (bm.std(0) + 1e-9)
    f = np.concatenate([bc / (np.linalg.norm(bc, axis=1, keepdims=True) + 1e-9), 0.35 * mz[:, 1:] / np.sqrt(12)], 1)
    return f / (np.linalg.norm(f, axis=1, keepdims=True) + 1e-9)


def bar_repetition(f, bar_s):
    """Median similarity of each bar to the one or two before (riff repetition) and the longest
    stretch of bars that are near copies of the previous ones (a static, stuck passage)."""
    if len(f) < 8:
        return 0.0, 0.0
    s = np.maximum(np.sum(f[2:] * f[1:-1], axis=1), np.sum(f[2:] * f[:-2], axis=1))
    run = best = 0
    for v in s:
        run = run + 1 if v >= STATIC_THR else 0
        best = max(best, run)
    return round(float(np.median(s)), 3), round(best * bar_s, 1)


_ORIG_REP = {}


def original_repetition(track):
    """Bar repetition of an original (from its stored features), the reference for its slot."""
    if track not in _ORIG_REP:
        p = os.path.join(BRIEFS, "features", track + ".npz")
        if not os.path.exists(p):
            return None
        z = np.load(p)
        f = bar_features(z["beat_times"], z["beat_chroma"], z["beat_mfcc"], z["bar_starts"])
        _ORIG_REP[track] = bar_repetition(f, float(np.median(np.diff(z["bar_starts"]))))
    return _ORIG_REP[track]


def rms_db(x):
    return float(ma.db(np.sqrt(np.mean(x ** 2)) if len(x) else 0.0))


def beat_grid(bt, p0):
    """Constant-tempo beat grid fitted to the tracked beats (quantised to 23 ms analysis frames,
    and sometimes locked half a beat off for a while): the period within 1% of p0 at which the
    beat phases agree best (Rayleigh periodogram over the whole song), its majority phase, then a
    line fit of the beats on that grid (inliers within 12% of a beat). Returns (period, time of
    beat 0, inlier residual RMS in ms, inlier share)."""
    periods = p0 * np.linspace(0.99, 1.01, 2001)
    z = np.exp(2j * np.pi * bt[None, :] / periods[:, None]).mean(axis=1)
    p = float(periods[int(np.argmax(np.abs(z)))])
    c = float(np.angle(z[int(np.argmax(np.abs(z)))]) / (2 * np.pi) * p)
    for _ in range(3):
        idx = np.round((bt - c) / p)
        inl = np.abs(bt - (c + idx * p)) < 0.12 * p
        if inl.sum() < 16:
            break
        p, c = (float(v) for v in np.polyfit(idx[inl], bt[inl], 1))
    idx = np.round((bt - c) / p)
    res = bt - (c + idx * p)
    inl = np.abs(res) < 0.12 * p
    return p, c, float(np.sqrt(np.mean(res[inl] ** 2)) * 1000) if inl.any() else 1e9, float(inl.mean())


def loop_point(F, mono, sr, lead, tail, bpm, xf, min_len=210.0):
    """Where the song should end so that the engine's end-to-start crossfade (`xf` seconds, linear,
    starting `xf` before the end of the file) is seamless: a point T late in the song, a whole
    number of bars after the first beat S, whose next two bars sound like the first two (beat
    chroma + timbre) at the same level. The file then runs from C (the music onset) to
    T - (S - C) + xf: while the end crossfades out, the start comes in on the same beat. The cut
    file keeps at least `min_len` s (3:30) or 85% of the music, whichever is shorter."""
    bt = F["beat_times"]
    duration = len(mono) / sr
    end = duration - tail
    if len(bt) < 40:
        return None
    beat, c0, resid_ms, on_grid = beat_grid(bt, 60.0 / bpm)
    if resid_ms > 40.0 or on_grid < 0.6:  # no steady grid (tempo drift, tracking failure): natural ending
        return None
    C = max(0.0, lead - 0.02)
    S = c0 + np.ceil((C - c0) / beat - 1e-9) * beat  # first grid beat at or after the onset
    s0 = int(np.argmin(np.abs(bt - S)))
    pre = S - C
    bc, bm = F["beat_chroma"], F["beat_mfcc"]
    n = min(bc.shape[1], bm.shape[1])
    cz = bc[:, :n] / (np.linalg.norm(bc[:, :n], axis=0, keepdims=True) + 1e-9)
    mz = (bm[1:, :n] - bm[1:, :n].mean(axis=1, keepdims=True)) / (bm[1:, :n].std(axis=1, keepdims=True) + 1e-9) / np.sqrt(12)
    G = np.concatenate([cz, 0.5 * mz], axis=0)
    W = 8  # two bars
    if s0 + W > n:
        return None
    ref = G[:, s0 : s0 + W].reshape(-1)
    ref = ref / (np.linalg.norm(ref) + 1e-9)
    ref_db = rms_db(mono[int(C * sr) : int((C + xf) * sr)])
    shortest = min(min_len, 0.85 * (end - C))
    best = None
    for k in range(16, int((end - S) / beat) + 1, 4):  # whole bars after S, on the fitted grid
        T = S + k * beat
        if T - pre + xf - C < shortest or T - pre + xf > end - 0.2:
            continue
        t = int(np.argmin(np.abs(bt - T)))  # the tracked beat there, for the beat features
        if abs(bt[t] - T) > 0.25 * beat or t + W > n:
            continue
        v = G[:, t : t + W].reshape(-1)
        sim = float(v @ ref / (np.linalg.norm(v) + 1e-9))
        lvl = rms_db(mono[int((T - pre) * sr) : int((T - pre + xf) * sr)])
        score = sim - 0.03 * abs(lvl - ref_db) + 0.1 * (T - C) / (end - C) + (0.02 if k % 16 == 0 else 0.0)
        if best is None or score > best["score"]:
            best = {"score": score, "seam_similarity": round(sim, 3), "level_step_db": round(lvl - ref_db, 1),
                    "first_beat_s": round(S, 4), "loop_at_s": round(T, 4), "loop_beats": k, "loop_bars": k // 4,
                    "start_s": round(C, 4), "end_s": round(T - pre + xf, 4), "crossfade_s": xf}
    if best:
        best["score"] = round(best["score"], 3)
        best["dropped_s"] = round(end - best["end_s"], 1)
        best["beat_grid"] = {"bpm": round(60.0 / beat, 3), "residual_ms": round(resid_ms, 1), "beats_on_grid": round(on_grid, 2)}
    return best


def peak_limit(ffmpeg, x, sr, gain_db, limit_db):
    """Gain, then a look-ahead sample-peak limiter (ffmpeg alimiter, latency compensated)."""
    import soundfile as sf
    import tempfile
    d = tempfile.mkdtemp(prefix="mc_")
    a, b = os.path.join(d, "in.wav"), os.path.join(d, "out.wav")
    try:
        sf.write(a, x, sr, subtype="FLOAT")
        af = "volume=%.3fdB,alimiter=limit=%.4f:attack=5:release=60:level=0:latency=1" % (gain_db, 10 ** (limit_db / 20.0))
        p = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-y", "-i", a, "-af", af, "-c:a", "pcm_f32le", b],
                           capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError("alimiter failed: " + p.stderr[-400:])
        y, _ = sf.read(b, dtype="float32", always_2d=True)
        return y[: len(x)]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def normalise(ffmpeg, path, dst, start, end, fade_out):
    """Cut [start, end] s, loudness to TARGET_LUFS with the true peak under TARGET_TP (linear gain;
    a look-ahead limiter on the peaks only when the gain alone would exceed it), 10 ms fade-in and
    50 ms fade-out against clicks in other players (2 s when the song is not loop-cut and ends
    with a hard cut), FLAC 24-bit 48 kHz."""
    import soundfile as sf
    y, sr = sf.read(path, dtype="float32", always_2d=True)
    if sr != 48000:
        raise RuntimeError("expected 48 kHz from the generator, got %d" % sr)
    x = y[int(start * sr) : int(end * sr), :2].copy()
    lo, _ = ma.loudness(x, sr)
    gain = TARGET_LUFS - lo["integrated_lufs"]
    limited = lo["true_peak_dbtp"] + gain > TARGET_TP
    out = x * 10 ** (gain / 20.0)
    if limited:
        # The limiter holds sample peaks; inter-sample peaks can still rise up to about 1 dB
        # above them, so the limit follows the measured true peak, and the gain the loudness.
        limit = TARGET_TP - 0.3
        for _ in range(5):
            out = peak_limit(ffmpeg, x, sr, gain, limit)
            m = ma.loudness(out, sr)[0]
            tp_ok = m["true_peak_dbtp"] <= TARGET_TP + 0.05
            if tp_ok and abs(m["integrated_lufs"] - TARGET_LUFS) < 0.15:
                break
            if not tp_ok:
                limit -= m["true_peak_dbtp"] - TARGET_TP + 0.05
            gain += TARGET_LUFS - m["integrated_lufs"]
    fi, fo = int(0.01 * sr), int((2.0 if fade_out else 0.05) * sr)
    out[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    out[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    out = np.clip(out, -1.0, 1.0)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    sf.write(dst, out, sr, subtype="PCM_24")
    res, _ = ma.loudness(out, sr)
    return {"input_lufs": lo["integrated_lufs"], "input_tp": lo["true_peak_dbtp"], "gain_db": round(gain, 2),
            "limiter": bool(limited), "output_lufs": res["integrated_lufs"], "output_tp": res["true_peak_dbtp"],
            "output_lra": res.get("loudness_range_lu"), "trim_start_s": round(start, 3), "trim_end_s": round(end, 3),
            "seconds": round(len(out) / sr, 2), "fade_out_s": 2.0 if fade_out else 0.05}


def quality(r, brief, rep):
    """Simple proxies for 'sounds like a finished track of this style', against the original's
    measurements (spectral balance, dynamics, mid-range density, riff repetition) plus static
    stretches and a long intro. Penalties (0 = like the original)."""
    q = {}
    if brief:
        bs, cs = brief["spectrum"]["band_energy_share"], r["spectrum"]["band_energy_share"]
        q["spectral_l1"] = round(sum(abs(cs[k] - bs[k]) for k in bs), 3)
        q["lra_diff_lu"] = round(r["loudness"].get("loudness_range_lu", 0) - brief["loudness"].get("loudness_range_lu", 0), 2)
        q["plr_diff_db"] = round(r["loudness"]["plr_db"] - brief["loudness"]["plr_db"], 2)
        fb = brief["instrumentation"]["harmonic_flatness_800_5k"]
        fc = r["instrumentation"]["harmonic_flatness_800_5k"]
        q["flatness_log2_ratio"] = round(float(np.log2(max(fc, 1e-6) / max(fb, 1e-6))), 2)
        q["hp_ratio_diff_db"] = round(r["harmonic_percussive_energy_ratio_db"] - brief["harmonic_percussive_energy_ratio_db"], 2)
        ref = original_repetition(brief["track"])
        q["bar_repetition"], q["static_s"] = rep
        if ref:
            q["bar_repetition_original"], q["static_s_original"] = ref
    else:
        q["bar_repetition"], q["static_s"] = rep
    q["intro_s"] = r["energy"]["fade_in_s"]
    pen = {"spectral": 4.0 * q.get("spectral_l1", 0.0),
           "dynamics": 0.5 * max(0.0, abs(q.get("lra_diff_lu", 0.0)) - 1.0) + 0.3 * max(0.0, abs(q.get("plr_diff_db", 0.0)) - 2.0),
           "density": 1.0 * max(0.0, abs(q.get("flatness_log2_ratio", 0.0)) - 0.5),
           "static": 0.2 * max(0.0, q["static_s"] - 12.0),
           "repetition": 10.0 * max(0.0, abs(q["bar_repetition"] - q.get("bar_repetition_original", q["bar_repetition"])) - 0.05),
           "intro": 0.1 * max(0.0, q["intro_s"] - 8.0)}
    q["penalties"] = {k: round(v, 2) for k, v in pen.items()}
    q["penalty"] = round(sum(pen.values()), 2)
    return q


def key_match(found, target, ambiguous):
    """'same', 'parallel' (same tonic; fine when power chords leave the mode open), 'relative'
    (same notes) or 'different', for the candidate's key against the prompt's keyscale."""
    if not target:
        return "same"
    try:
        (ft, fm), (tt, tm) = found.split(), target.split()
        fi, ti = ma.NOTE.index(ft), ma.NOTE.index(tt)
    except ValueError:
        return "different"
    fm, tm = fm.lower(), tm.lower()
    if fi == ti:
        return "same" if fm == tm or ambiguous else "parallel"
    if fm != tm and (fi - ti) % 12 == (9 if tm == "major" else 3):
        return "relative"
    return "different"


KEY_SCORE = {"same": 0.0, "parallel": -0.5, "relative": -0.5, "different": -1.5}


# ----------------------------------------------------------------------------------- style

def ensure_style(paths):
    """Style scores for every path: the ones not cached yet are scored by tools/music_style.py in
    ACE-Step's venv (torch, transformers), on the CPU, at below-normal priority, one process (one
    model load) for all files."""
    missing = [p for p in paths if not ms.cached(p)]
    if not missing:
        return
    if not os.path.exists(ACE_PY):
        print("style check: %s not found: %d files unscored (they fail the style check)" % (ACE_PY, len(missing)))
        return
    flags = 0x00004000 if os.name == "nt" else 0  # BELOW_NORMAL_PRIORITY_CLASS
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "music_style.py")
    print("style check: scoring %d files on the CPU (tools/music_style.py)" % len(missing))
    sys.stdout.flush()
    for i in range(0, len(missing), 40):  # command-line length
        subprocess.run([ACE_PY, script, "score"] + missing[i : i + 40], creationflags=flags, check=False)


def style_ok(rep):
    return bool(rep.get("style") and rep["style"].get("pass"))


def apply_style(rep, path, scal):
    """The style verdict for a report (a fresh or a cached one): problems, pass and score updated.
    Passing candidates get a score bonus for a wider rock-over-electronic margin (up to +2)."""
    s = ms.cached(path)
    problems = [p for p in rep["problems"] if not p.startswith("style")]
    parts = {k: v for k, v in rep.get("score_parts", {}).items() if k != "style"}
    if s is None:
        rep["style"] = None
        problems.append("style not scored (tools/music_style.py)")
    else:
        ok, why = ms.verdict(s["scores"], scal)
        rep["style"] = {"scores": s["scores"], "pass": bool(ok), "reasons": why, "model": s["model"]}
        if ok:
            parts["style"] = round(min(2.0, s["scores"]["margin"] - scal["thresholds"]["margin_min"]), 2)
        else:
            problems.append("style: not hard rock (%s)" % "; ".join(why))
    rep["problems"] = problems
    rep["pass"] = not problems
    rep["score_parts"] = parts
    rep["score"] = round(sum(parts.values()), 2)
    return rep


def brief_for_slot(slot):
    for p in sorted(glob.glob(os.path.join(BRIEFS, "track*.json"))):
        b = json.load(open(p))
        if slot in b.get("game_use", []):
            return b
    return None


def check_file(path, target_bpm, originals, cal, ffmpeg, norm_dst=None, brief=None, xf=3.0, loop=True, target_key=None):
    import soundfile as sf
    y, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = y.mean(axis=1)
    duration = len(mono) / sr
    r = ma.analyse(path)
    F = r["_features"]
    t = r["tempo"]
    ok_t, factor = tempo_ok(t["bpm"], target_bpm)
    spread_ok = t["bpm_window_spread"] <= 0.02 * t["bpm"]
    clipped = int(np.sum(np.abs(y) >= 0.999))
    lead, tail, gap_list = gaps(mono, sr)
    end = ending(mono, sr, tail)
    flagged, warned, sim = guard(feat_of(F), originals, cal)
    closest = max(((n, k, v["sustained"], cal[k]["flag"]) for n, r_ in sim.items() for k, v in r_.items()),
                  key=lambda x: x[2] - x[3])
    sim_max = max(v["sustained"] for r_ in sim.values() for v in r_.values())
    bf = bar_features(F["beat_times"], F["beat_chroma"], F["beat_mfcc"], F["bar_starts"])
    q = quality(r, brief, bar_repetition(bf, r["bar_seconds"] or 4 * 60.0 / t["bpm"]))
    lp = loop_point(F, mono, sr, lead, tail, t["bpm"] * factor if target_bpm else t["bpm"], xf) if loop else None
    rep = {"file": path, "duration_s": round(duration, 2), "sample_rate": sr,
           "tempo": {"bpm": t["bpm"], "target": target_bpm, "octave_factor": factor, "ok": ok_t,
                     "window_spread": t["bpm_window_spread"], "stable": spread_ok, "per_20s": t["bpm_per_20s"]},
           "key": r["key"]["key"], "key_ambiguous": r["key"]["mode_ambiguous"], "key_correlation": r["key"]["correlation"],
           "key_target": target_key,
           "key_match": key_match(r["key"]["key"], target_key, r["key"]["mode_ambiguous"] or bool(brief and brief["key"]["mode_ambiguous"])),
           "drums": r["drums"]["style"], "sections": [(s["label"], s["role"], s["start_s"], s["bars"]) for s in r["sections"]],
           "energy_sparkline": r["energy"]["sparkline"],
           "clipped_samples": clipped, "lead_silence_s": round(lead, 2), "tail_silence_s": round(tail, 2), "gaps": gap_list,
           "loudness": {k: r["loudness"][k] for k in ("integrated_lufs", "true_peak_dbtp", "loudness_range_lu", "plr_db") if k in r["loudness"]},
           "spectrum": r["spectrum"], "ending": end, "loop": lp, "quality": q,
           "similarity_flag": flagged, "similarity_warn": warned, "similarity_max": round(sim_max, 3),
           "closest_original": {"track": closest[0], "kind": closest[1], "sustained": closest[2], "flag_at": closest[3]},
           "similarity": sim}
    problems = []
    if not ok_t:
        problems.append("tempo %.1f vs %s" % (t["bpm"], target_bpm))
    if not spread_ok:
        problems.append("tempo unstable (spread %.1f bpm)" % t["bpm_window_spread"])
    if clipped > 100:
        problems.append("%d clipped samples" % clipped)
    if gap_list:
        problems.append("%d gaps" % len(gap_list))
    if q["static_s"] > STATIC_FAIL_S:
        problems.append("static for %.0f s" % q["static_s"])
    if flagged:
        problems.append("TOO CLOSE to %s (%s %.3f >= %.3f)" % closest)
    parts = {"tempo": -2.0 * abs(t["bpm"] * factor / target_bpm - 1.0) * 100 if target_bpm else 0.0,
             "tempo_spread": -0.5 * t["bpm_window_spread"],
             "gaps": -2.0 * len(gap_list),
             "key": KEY_SCORE[rep["key_match"]],
             "loop_seam": 4.0 * (lp["seam_similarity"] if lp else 0.0) - (0.03 * max(0.0, lp["dropped_s"] - 30.0) if lp else 2.0),
             "originality": -10.0 * max(0.0, closest[2] - cal[closest[1]]["cross_median"]),
             "quality": -q["penalty"]}
    rep["score_parts"] = {k: round(v, 2) for k, v in parts.items()}
    rep["score"] = round(sum(parts.values()), 2)
    if norm_dst and not flagged:
        if lp:
            rep["normalised"] = normalise(ffmpeg, path, norm_dst, lp["start_s"], lp["end_s"], False)
        else:
            rep["normalised"] = normalise(ffmpeg, path, norm_dst, max(0.0, lead - 0.02), duration - max(0.0, tail - 1.0),
                                          end["kind"] == "cut")
        rep["normalised"]["file"] = norm_dst
        rep["normalised"]["loop_cut"] = bool(lp)
        if abs(rep["normalised"]["output_lufs"] - TARGET_LUFS) > 1.0:
            problems.append("loudness %.1f LUFS after normalisation" % rep["normalised"]["output_lufs"])
    rep["problems"] = problems
    rep["pass"] = not problems
    return rep


def load_cal():
    if not os.path.exists(CAL):
        raise SystemExit("no calibration: run `music_check.py calibrate` first")
    return json.load(open(CAL))


def slot_dirs():
    return [s for s in SLOT_ORDER if os.path.isdir(os.path.join(NEW, s))] + sorted(
        d for d in os.listdir(NEW) if os.path.isdir(os.path.join(NEW, d)) and d not in SLOT_ORDER and d != "selected")


def load_selection():
    p = os.path.join(SELECTED, "selection.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def save_selection(sel):
    os.makedirs(SELECTED, exist_ok=True)
    with open(os.path.join(SELECTED, "selection.json"), "w") as f:
        json.dump(sel, f, indent=1)


PILOT_PICK = "pilot pick, awaiting the user's ear"


def select(slot, rep, selection, why, override_style=False, auto=False):
    """Copy a candidate's normalised file to new/selected/<slot>.flac (what `--music new` plays)."""
    if rep["similarity_flag"]:
        raise SystemExit("%s is flagged as too close to an original: never selected" % os.path.basename(rep["file"]))
    if not style_ok(rep) and not override_style:
        raise SystemExit("%s fails the style check (%s): not selected. After listening, the user can still choose it "
                         "with --override-style." % (os.path.basename(rep["file"]),
                                                     "; ".join((rep.get("style") or {}).get("reasons") or ["not scored"])))
    if not rep.get("normalised"):
        raise SystemExit("%s has no normalised copy: run `music_check.py check --slots %s`" % (os.path.basename(rep["file"]), slot))
    os.makedirs(SELECTED, exist_ok=True)
    dst = os.path.join(SELECTED, slot + ".flac")
    shutil.copyfile(rep["normalised"]["file"], dst)
    m = rep.get("meta", {})
    if auto and "pilot" in (m.get("batch") or ""):
        why = PILOT_PICK + " (" + why + ")"  # automatic pick from a pilot batch: nobody has listened yet
    selection[slot] = {"file": os.path.basename(dst), "source": os.path.basename(rep["file"]), "why": why,
                       "awaiting_user": why.startswith(PILOT_PICK),
                       "score": rep["score"], "pass": rep["pass"], "problems": rep["problems"],
                       "seed": m.get("seed"), "caption": m.get("caption"), "model": m.get("model"), "lm": m.get("lm"),
                       "lyrics": m.get("lyrics"), "style_brief": m.get("style_brief"), "variant": m.get("variant"),
                       "batch": m.get("batch"), "style": rep.get("style"), "style_override": bool(override_style and not style_ok(rep)),
                       "tempo_bpm": rep["tempo"]["bpm"], "key": rep["key"], "loop": rep.get("loop"),
                       "closest_original": rep["closest_original"], "similarity_max": rep["similarity_max"],
                       "loudness": rep["normalised"], "disclosure": "AI-generated (ACE-Step 1.5, MIT) from a text prompt"}
    print("%s: selected %s -> %s (%s)" % (slot, os.path.basename(rep["file"]), dst, why))


def cmd_check(args):
    ma.lazy_imports()
    originals = load_originals()
    cal = load_cal()
    ffmpeg = ffmpeg_path(args.ffmpeg)
    slots = args.slots.split(",") if args.slots else slot_dirs()
    picks = dict(p.split("=", 1) for p in args.pick) if args.pick else {}
    selection = load_selection()
    scal = ms.load_cal()
    if not scal:
        print("style check: no calibration (%s): every candidate fails it; run `music_style.py calibrate`" % ms.CAL)
    ensure_style([p for s in slots for p in sorted(glob.glob(os.path.join(NEW, s, "*.flac")))])
    for slot in slots:
        files = sorted(glob.glob(os.path.join(NEW, slot, "*.flac")))
        if not files:
            print("%s: no candidates" % slot)
            continue
        brief = brief_for_slot(slot)
        rpath = os.path.join(NEW, slot, "report.json")
        old = {os.path.basename(r["file"]): r for r in json.load(open(rpath))} if os.path.exists(rpath) else {}
        reports = []
        for p in files:
            name = os.path.basename(p)
            side = os.path.splitext(p)[0] + ".json"
            meta = json.load(open(side)) if os.path.exists(side) else {}
            norm = os.path.join(NEW, slot, "norm", name)
            prev = old.get(name)
            if (prev and not args.force and prev.get("xf") == args.crossfade and
                    (prev["similarity_flag"] or os.path.exists(norm)) and os.path.getmtime(rpath) > os.path.getmtime(p)):
                rep = prev
            else:
                rep = check_file(p, meta.get("bpm"), originals, cal, ffmpeg, norm, brief, args.crossfade, not args.no_loop,
                                 meta.get("keyscale"))
                rep["xf"] = args.crossfade
            rep["file"] = p
            rep["meta"] = {k: meta.get(k) for k in ("seed", "caption", "model", "lm", "lyrics", "style_brief", "keyscale",
                                                     "duration", "steps", "generation_seconds", "lm_temperature",
                                                     "lm_cfg_scale", "variant", "batch", "negative")}
            apply_style(rep, p, scal)
            reports.append(rep)
            lp = rep.get("loop") or {}
            st = (rep.get("style") or {}).get("scores") or {}
            print("%-30s %s %6.1f bpm (target %s)  %-9s %5.1f LUFS  seam %s drop %s s  static %4.1f s  q-pen %5.2f  "
                  "sim max %.3f (%s %s, flag %.3f)%s  style margin %s  score %6.2f  %s" % (
                      name, "PASS" if rep["pass"] else "fail", rep["tempo"]["bpm"], rep["tempo"]["target"], rep["key"],
                      rep["loudness"]["integrated_lufs"], lp.get("seam_similarity"), lp.get("dropped_s"),
                      rep["quality"]["static_s"], rep["quality"]["penalty"], rep["similarity_max"],
                      rep["closest_original"]["track"], rep["closest_original"]["kind"], rep["closest_original"]["flag_at"],
                      " WARN listen" if rep["similarity_warn"] else "", "%+.2f" % st["margin"] if st else "-",
                      rep["score"], "; ".join(rep["problems"])))
            sys.stdout.flush()
        with open(rpath, "w") as f:
            json.dump(reports, f, indent=1, default=str)
        if slot in picks:
            chosen = [r for r in reports if os.path.basename(r["file"]).startswith(picks[slot])]
            if chosen:
                select(slot, chosen[0], selection, "picked", args.override_style)
        elif args.select:
            ranked = sorted((r for r in reports if r["pass"]), key=lambda r: -r["score"])
            why = "best passing score"
            if not ranked and args.select_fallback:  # opt-in; never a flagged one, never one in the wrong style
                ranked = sorted((r for r in reports if not r["similarity_flag"] and r.get("normalised") and style_ok(r)),
                                key=lambda r: -r["score"])
                why = "best score (no candidate passes every check)"
            if ranked:
                select(slot, ranked[0], selection, why, auto=True)
            else:
                print("%s: nothing selectable (the current pick, if any, stays: %s)" % (
                    slot, selection.get(slot, {}).get("source", "none")))
    save_selection(selection)
    if not args.no_listen:
        build_listen(ffmpeg)
    return 0


def find_report(slot, name):
    rpath = os.path.join(NEW, slot, "report.json")
    if not os.path.exists(rpath):
        raise SystemExit("no report for %s: run `music_check.py check --slots %s` first" % (slot, slot))
    reports = json.load(open(rpath))
    key = os.path.basename(name)
    key = key[:-5] if key.lower().endswith(".flac") else key
    names = lambda rs: ", ".join(os.path.basename(r["file"])[:-5] for r in rs)  # noqa: E731
    exact = [r for r in reports if os.path.basename(r["file"])[:-5] == key]
    if exact:
        return exact[0]
    hit = [r for r in reports if os.path.basename(r["file"]).startswith(key)]
    if len(hit) == 1:
        return hit[0]
    if hit:
        raise SystemExit("%s matches %d candidates: %s" % (name, len(hit), names(hit)))
    raise SystemExit("no candidate %s in %s (have: %s)" % (name, slot, names(reports)))


def cmd_select(args):
    ma.lazy_imports()
    selection = load_selection()
    select(args.slot, find_report(args.slot, args.file), selection,
           "picked by hand" + (" (style check overridden)" if args.override_style else ""), args.override_style)
    save_selection(selection)
    build_listen(ffmpeg_path(args.ffmpeg))
    return 0


def cmd_file(args):
    ma.lazy_imports()
    rep = check_file(args.path, args.bpm, load_originals(), load_cal(), ffmpeg_path(args.ffmpeg),
                     args.normalise or None, None, args.crossfade)
    ensure_style([args.path])
    apply_style(rep, args.path, ms.load_cal())
    rep.pop("similarity")
    print(json.dumps(rep, indent=1, default=str))
    return 0 if rep["pass"] else 1


# ----------------------------------------------------------------------------------- listening page

def encode_mp3(ffmpeg, src, dst):
    if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-c:a", "libmp3lame", "-q:a", "0", dst], check=True)


def seam_preview(ffmpeg, norm, dst, xf, before=8.0, after=8.0):
    """What the engine plays at the loop: the last `before` s, the linear end-to-start crossfade
    (as MusicDeck does it), then `after` s more of the start."""
    if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(norm):
        return
    import soundfile as sf
    y, sr = sf.read(norm, dtype="float32", always_2d=True)
    n, k = len(y), int(xf * sr)
    ramp = np.linspace(0.0, 1.0, k, dtype=np.float32)[:, None]
    a = y[max(0, n - k - int(before * sr)) : n - k]
    mix = y[n - k :] * (1.0 - ramp) + y[:k] * ramp
    b = y[k : k + int(after * sr)]
    tmp = dst[:-4] + ".wav"
    sf.write(tmp, np.clip(np.concatenate([a, mix, b]), -1, 1), sr, subtype="PCM_16")
    encode_mp3(ffmpeg, tmp, dst)
    os.remove(tmp)


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def mmss(s):
    s = float(s or 0)
    return "%d:%04.1f" % (int(s // 60), s % 60)


PAGE_CSS = """
:root { --bg:#f6f5f2; --card:#ffffff; --ink:#1d1d1f; --muted:#5f6368; --line:#e2e0da; --accent:#b4361f;
  --ok:#1e7a3c; --warn:#a15c00; --bad:#b3261e; --pick:#fff4d6; --code:#efede8; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg:#141415; --card:#1e1e20; --ink:#ececee;
  --muted:#a3a3aa; --line:#33333a; --accent:#ff7a59; --ok:#5fcf86; --warn:#f0b35a; --bad:#ff8a80; --pick:#3a3220; --code:#2a2a2e; } }
:root[data-theme="dark"] { --bg:#141415; --card:#1e1e20; --ink:#ececee; --muted:#a3a3aa; --line:#33333a; --accent:#ff7a59;
  --ok:#5fcf86; --warn:#f0b35a; --bad:#ff8a80; --pick:#3a3220; --code:#2a2a2e; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 1040px; margin: 0 auto; padding: 24px 16px 64px; }
h1 { font-size: 26px; margin: 0 0 4px; } h2 { font-size: 21px; margin: 40px 0 6px; border-bottom: 2px solid var(--accent); padding-bottom: 4px; }
p, li { color: var(--ink); } .muted { color: var(--muted); }
code, .cmd { font: 13px/1.4 ui-monospace, Consolas, monospace; background: var(--code); padding: 1px 5px; border-radius: 4px; }
.cmd { display:block; padding: 8px 10px; overflow-x:auto; white-space: pre; }
.brief { background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; margin: 8px 0 14px; }
.cand { background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; margin: 12px 0; }
.cand.pick { background: var(--pick); border-color: var(--accent); }
.head { display:flex; flex-wrap: wrap; gap: 8px; align-items: baseline; justify-content: space-between; }
.name { font-weight: 600; font-family: ui-monospace, Consolas, monospace; }
.badge { font-size: 12px; font-weight: 600; padding: 1px 8px; border-radius: 10px; border: 1px solid currentColor; }
.b-pick { color: var(--accent); } .b-pass { color: var(--ok); } .b-fail { color: var(--warn); } .b-flag { color: var(--bad); }
audio { width: 100%; margin: 6px 0 2px; }
.players { display: grid; grid-template-columns: 2fr 1fr; gap: 10px; }
.players label { font-size: 12px; color: var(--muted); }
table { border-collapse: collapse; width: 100%; font-size: 13px; margin-top: 6px; }
td, th { text-align: left; padding: 3px 8px 3px 0; vertical-align: top; border-top: 1px solid var(--line); }
th { color: var(--muted); font-weight: 500; width: 150px; }
.bad { color: var(--bad); } .warn { color: var(--warn); } .ok { color: var(--ok); }
button { font: 12px system-ui, sans-serif; padding: 2px 8px; border-radius: 4px; border: 1px solid var(--line);
  background: var(--code); color: var(--ink); cursor: pointer; }
details { margin-top: 6px; } summary { cursor: pointer; color: var(--muted); font-size: 13px; }
h3.pilot { font-size: 17px; margin: 22px 0 6px; color: var(--accent); }
.pilotbox { border: 2px solid var(--accent); }
.scroll { overflow-x: auto; } .styletab th { width: auto; white-space: nowrap; } .styletab td { white-space: nowrap; }
details.old { margin-top: 18px; } details.old > summary { font-size: 15px; padding: 6px 0; }
@media (max-width: 700px) { .players { grid-template-columns: 1fr; } th { width: 110px; } }
"""

PAGE_JS = """
function copyCmd(btn) {
  const t = btn.getAttribute('data-cmd');
  const done = () => { const o = btn.textContent; btn.textContent = 'copied'; setTimeout(() => btn.textContent = o, 1200); };
  if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(t).then(done, () => fallback(t, done)); }
  else fallback(t, done);
}
function fallback(t, done) {
  const a = document.createElement('textarea'); a.value = t; document.body.appendChild(a); a.select();
  try { document.execCommand('copy'); done(); } catch (e) {} document.body.removeChild(a);
}
document.addEventListener('play', e => { document.querySelectorAll('audio').forEach(a => { if (a !== e.target) a.pause(); }); }, true);
"""


def candidate_card(r, slot, sel, ffmpeg, py, base_caption, scal):
    """One candidate: badges, players, checks table, select command."""
    out = []
    name = os.path.basename(r["file"])
    base = name[:-5]
    is_pick = sel.get("source") == name
    st = r.get("style") or {}
    badges = []
    if is_pick:
        badges.append("<span class='badge b-pick'>%s</span>" % (
            "PILOT PICK, awaiting the user's ear" if sel.get("awaiting_user") else "PICK"))
    if st and not st.get("pass"):
        badges.append("<span class='badge b-flag'>STYLE: not hard rock (electronic)</span>")
    elif st:
        badges.append("<span class='badge b-pass'>style: hard rock</span>")
    if r["similarity_flag"]:
        badges.append("<span class='badge b-flag'>FLAGGED: too close to an original, discarded</span>")
    elif r["pass"]:
        badges.append("<span class='badge b-pass'>passes checks</span>")
    else:
        other = [p for p in r["problems"] if not p.startswith("style")]
        if other:
            badges.append("<span class='badge b-fail'>%s</span>" % esc("; ".join(other)))
    if r["similarity_warn"] and not r["similarity_flag"]:
        badges.append("<span class='badge b-fail'>similarity warning: listen</span>")
    out.append("<div class='cand%s' id='%s'><div class='head'><span class='name'>%s</span><span>%s</span></div>" % (
        " pick" if is_pick else "", esc(base), esc(base), " ".join(badges)))
    n = r.get("normalised")
    if n and not r["similarity_flag"]:
        mp3 = os.path.join(NEW, slot, "listen", base + ".mp3")
        seam = os.path.join(NEW, slot, "listen", base + "_seam.mp3")
        encode_mp3(ffmpeg, n["file"], mp3)
        if r.get("loop"):
            seam_preview(ffmpeg, n["file"], seam, r["loop"]["crossfade_s"])
        out.append("<div class='players'><div><label>Full track (%s)</label><audio controls preload='none' src='%s/listen/%s.mp3'></audio></div>" % (
            mmss(n["seconds"]), slot, esc(base)))
        if r.get("loop"):
            out.append("<div><label>Loop seam (end into start)</label><audio controls preload='none' src='%s/listen/%s_seam.mp3'></audio></div>" % (slot, esc(base)))
        out.append("</div>")
    t, lp, q, m = r["tempo"], r.get("loop") or {}, r["quality"], r.get("meta", {})
    sim_cls = "bad" if r["similarity_flag"] else ("warn" if r["similarity_warn"] else "ok")
    if st and st.get("scores"):
        s = st["scores"]
        style_row = ("<span class='%s'>%s</span>: rock %.3f, guitar %.3f, electronic %.3f, synth %.3f; margin %+.2f "
                     "(pass from %+.2f), rock in %.0f%% of the windows%s" % (
                         "ok" if st["pass"] else "bad", "hard rock" if st["pass"] else "NOT hard rock", s["rock"], s["guitar"],
                         s["electronic"], s["synth"], s["margin"], (scal or {}).get("thresholds", {}).get("margin_min", float("nan")),
                         100 * s["rock_share"], (" <span class='muted'>(%s)</span>" % esc("; ".join(st["reasons"]))) if st["reasons"] else ""))
    else:
        style_row = "<span class='warn'>not scored</span>"
    rows = [
        ("Score", "%.2f &nbsp; <span class='muted'>(%s)</span>" % (r["score"], esc(", ".join("%s %+.2f" % kv for kv in r["score_parts"].items())))),
        ("Style (AudioSet tagger)", style_row),
        ("Tempo", "%.1f bpm (target %s, windows %s)" % (t["bpm"], t["target"], esc(", ".join("%.1f" % v for v in t["per_20s"])))),
        ("Key", "%s%s; prompt %s: <span class='%s'>%s</span>" % (
            esc(r["key"]), " (major / minor ambiguous)" if r.get("key_ambiguous") else "", esc(r.get("key_target")),
            "ok" if r.get("key_match") == "same" else "warn", esc(r.get("key_match")))),
        ("Loudness", ("%.1f LUFS, %.1f dBTP, LRA %.1f LU after normalisation (generated: %.1f LUFS%s)" % (
            n["output_lufs"], n["output_tp"], n.get("output_lra") or 0, n["input_lufs"], ", limiter on peaks" if n["limiter"] else "")) if n else
            "%.1f LUFS (not normalised)" % r["loudness"]["integrated_lufs"]),
        ("Length", "%s generated, %s after the loop cut" % (mmss(r["duration_s"]), mmss(n["seconds"]) if n else "-")),
        ("Loop", ("seam similarity %.2f, level step %+.1f dB, loops %d bars back to the start, %.0f s of the generated end dropped" % (
            lp["seam_similarity"], lp["level_step_db"], lp["loop_bars"], lp["dropped_s"])) if lp else "no loop point found (natural ending kept)"),
        ("Generated ending", esc(r["ending"]["kind"])),
        ("Silences / clipping", "lead %.2f s, tail %.2f s, %s, %d clipped samples" % (
            r["lead_silence_s"], r["tail_silence_s"], ("gaps at " + ", ".join("%s s" % g[0] for g in r["gaps"])) if r["gaps"] else "no gaps", r["clipped_samples"])),
        ("Similarity max", "<span class='%s'>%.3f</span> (closest: %s %s %.3f, flag at %.3f)" % (
            sim_cls, r["similarity_max"], esc(r["closest_original"]["track"]), esc(r["closest_original"]["kind"]),
            r["closest_original"]["sustained"], r["closest_original"]["flag_at"])),
        ("Quality penalty", "%.2f <span class='muted'>(%s; static stretch %.0f s, intro %.0f s)</span>" % (
            q["penalty"], esc(", ".join("%s %.2f" % kv for kv in q["penalties"].items() if kv[1] > 0) or "none"), q["static_s"], q["intro_s"])),
        ("Energy (8 s steps)", "<code>%s</code> &nbsp; drums: %s" % (esc(r["energy_sparkline"]), esc(", ".join(r["drums"])))),
        ("Generated with", "%s + %s, %s steps, seed %s, lyrics field %s%s, %.0f s on the GPU" % (
            esc(m.get("model")), esc(m.get("lm") or "no LM"), m.get("steps"), m.get("seed"),
            esc((m.get("lyrics") or "").split("\n")[0] + (" ... (section tags)" if "\n" in (m.get("lyrics") or "") else "")),
            (", LM CFG %.1f" % m["lm_cfg_scale"]) if m.get("lm_cfg_scale") else "", m.get("generation_seconds") or 0)),
    ]
    cap = m.get("caption") or ""
    if m.get("batch"):
        rows.append(("Prompt", "variant <b>%s</b>: <code>%s</code>" % (esc(m.get("variant") or "main"), esc(cap))))
    elif cap != base_caption:
        extra = cap[len(base_caption):].lstrip(", ") if cap.startswith(base_caption) else cap
        rows.append(("Prompt variant", "<code>... %s</code>" % esc(extra)))
    out.append("<table>" + "".join("<tr><th>%s</th><td>%s</td></tr>" % (k, v) for k, v in rows) + "</table>")
    if not r["similarity_flag"] and n and style_ok(r):
        cmd = "%s tools\\music_check.py select %s %s" % (py, slot, base)
        out.append("<p><button data-cmd='%s' onclick='copyCmd(this)'>copy select command</button> <code>%s</code></p>" % (esc(cmd), esc(cmd)))
    out.append("</div>")
    return out


def style_table(rs, sel, scal):
    """A batch's style scores at a glance, next to the originals' range (the calibration)."""
    if not scal:
        return []
    go, th = scal["originals"], scal["thresholds"]
    rng = lambda k: "%.3f - %.3f" % (go[k]["min"], go[k]["max"])  # noqa: E731
    out = ["<div class='scroll'><table class='styletab'><tr><th>Candidate</th><th>Variant</th><th>Margin</th><th>Rock + guitar</th><th>Electronic + synth</th>"
           "<th>Rock wins</th><th>Style</th><th>All checks</th></tr>",
           "<tr><td class='muted'>originals (7)</td><td></td><td class='muted'>%+.2f - %+.2f</td><td class='muted'>%s</td>"
           "<td class='muted'>%s</td><td class='muted'>%.0f - %.0f%%</td><td></td><td></td></tr>" % (
               go["margin"]["min"], go["margin"]["max"], rng("rock_guitar"), rng("electronic_synth"),
               100 * go["rock_share"]["min"], 100 * go["rock_share"]["max"]),
           "<tr><td class='muted'>pass rule</td><td></td><td class='muted'>&ge; %+.2f</td><td class='muted'>&ge; %.3f</td>"
           "<td class='muted'>&le; %.3f</td><td class='muted'>&ge; %.0f%%</td><td></td><td></td></tr>" % (
               th["margin_min"], th["rock_guitar_min"], th["electronic_synth_max"], 100 * th["rock_share_min"])]
    for r in sorted(rs, key=lambda r: os.path.basename(r["file"])):
        st = r.get("style") or {}
        s = st.get("scores")
        name = os.path.basename(r["file"])[:-5]
        cells = (("%+.2f" % s["margin"], "%.3f" % (s["rock"] + s["guitar"]), "%.3f" % (s["electronic"] + s["synth"]),
                  "%.0f%%" % (100 * s["rock_share"])) if s else ("-",) * 4)
        out.append("<tr><td><a href='#%s'><code>%s</code></a>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                   "<td class='%s'>%s</td><td class='%s'>%s</td></tr>" % (
                       esc(name), esc(name), " <b>(pick)</b>" if sel.get("source") == name + ".flac" else "",
                       esc(r.get("meta", {}).get("variant") or "main"), *cells,
                       "ok" if style_ok(r) else "bad", "pass" if style_ok(r) else "fail",
                       "ok" if r["pass"] else "bad", "pass" if r["pass"] else "fail"))
    out.append("</table></div>")
    out += instrument_note(rs)
    return out


INSTRUMENT_LABELS = ("Electric guitar", "Guitar", "Bass guitar", "Drum kit", "Heavy metal", "Grunge")


def instrument_note(rs):
    """Information only (not a check): the tagger's instrument labels for this batch against the
    originals (medians of the per-song means, from the style cache). The pass rule uses genre labels;
    a batch can read as rock while its guitars and drums are heard far less clearly than the originals'."""
    def medians(paths):
        vals = {k: [] for k in INSTRUMENT_LABELS}
        for p in paths:
            r = ms.cached(p)
            for k in INSTRUMENT_LABELS:
                if r and k in r.get("label_mean", {}):
                    vals[k].append(r["label_mean"][k])
        return {k: float(np.median(v)) if v else None for k, v in vals.items()}
    passing = [r["file"] for r in rs if style_ok(r)]
    if not passing:
        return []
    cand, orig = medians(passing), medians(ms.originals())
    cells = ", ".join("%s %.3f (originals %.3f)" % (k.lower(), cand[k], orig[k]) for k in INSTRUMENT_LABELS
                      if cand[k] is not None and orig[k] is not None)
    if not cells:
        return []
    return ["<p class='muted'><b>What to listen for.</b> Tagger labels, median of the %d style-passing candidates: %s. "
            "The style check passes on the rock genre labels; where the instrument labels sit far below the originals', "
            "the guitars and drums may sound less defined or less real than the originals'. Only the ear can tell.</p>" % (
                len(passing), esc(cells))]


def build_listen(ffmpeg):
    """work/agent_music/new/listen.html: per slot the original's use and brief, then the candidates
    grouped by batch (the hard-rock pilot first, clearly marked; the first, electronic batch rejected
    by the user collapsed below) with players (MP3 copies of the normalised, loop-cut files; masters
    stay FLAC), the style verdict, checks, the similarity score and the current pick."""
    selection = load_selection()
    scal = ms.load_cal()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    py = r"work\agent_music\venv\Scripts\python.exe"
    out = ["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>",
           "<title>New Soundtrack Candidates</title><style>%s</style></head><body><main>" % PAGE_CSS]
    out.append("<h1>OpenScreamer RTX: new soundtrack candidates</h1>")
    out.append("<p class='muted'>Page built %s. Generated with ACE-Step 1.5 (MIT code and weights, runs locally) from text "
               "prompts written from the analysis of the original CD tracks. No original audio was given to the model. "
               "The tools cannot judge musical quality: please listen and pick.</p>" % esc(time.strftime("%Y-%m-%d %H:%M")))
    reps = {}
    for slot in slot_dirs():
        rpath = os.path.join(NEW, slot, "report.json")
        if os.path.exists(rpath):
            reps[slot] = sorted(json.load(open(rpath)), key=lambda r: -r["score"])
    batches = sorted({r.get("meta", {}).get("batch") for rs in reps.values() for r in rs} - {None, ""})
    n_old = sum(1 for rs in reps.values() for r in rs if not r.get("meta", {}).get("batch"))
    out.append("<div class='brief pilotbox'><b>Style.</b> The original CD music is 1990s instrumental <b>hard rock with "
               "heavy distorted electric guitars</b> (power chords, palm-muted riffs, guitar leads), bass guitar and a real "
               "rock drum kit. The first batch (%d candidates) was prompted as electronic rock / techno and came out as "
               "electronic music: <b>rejected by the user</b>, kept below (collapsed) for reference only. %s</div>" % (
                   n_old, ("<b>PILOT</b> (%s): hard-rock prompts, two slots, to confirm the direction before a full batch: "
                           "listed first in each slot." % esc(", ".join(batches))) if batches else
                   "The hard-rock <b>pilot</b> has not been generated yet (next GPU turn; commands in the plan)."))
    if scal:
        th, go, gr = scal["thresholds"], scal["originals"], scal["rejected_batch"]
        out.append("<div class='brief'><b>Style check</b> (automatic, CPU): an AudioSet audio tagger (AST, %s) scores 12 "
                   "windows of 10 s per song for rock (rock music / heavy metal / progressive / punk / grunge), electric "
                   "guitar, electronic music (electronic, techno, house, EDM, trance, ...) and synthesizer. <i>Margin</i> = "
                   "log of rock + guitar over electronic + synth. Calibration: the originals score %+.2f to %+.2f, the "
                   "rejected first batch %+.2f to %+.2f; a candidate passes from %+.2f, with rock + guitar at least %.3f, "
                   "electronic + synth at most %.3f and rock winning in at least %.0f%% of the windows. A candidate that fails "
                   "is never selected automatically (after listening: <code>select ... --override-style</code>).</div>" % (
                       esc(scal.get("licence", "").split(";")[0]), go["margin"]["min"], go["margin"]["max"],
                       gr["margin"]["min"], gr["margin"]["max"], th["margin_min"], th["rock_guitar_min"],
                       th["electronic_synth_max"], 100 * th["rock_share_min"]))
    out.append("<div class='brief'><b>How to change the pick for a slot</b> (from the source tree, with the analysis venv):"
               "<code class='cmd'>cd %s\n%s tools\\music_check.py select map1 map1_rock_c2_s22002</code>"
               "The second argument is a candidate name (or a unique prefix). The command copies that candidate's "
               "normalised FLAC to <code>work\\agent_music\\new\\selected\\&lt;slot&gt;.flac</code> (what "
               "<code>--music new</code> plays), updates <code>selection.json</code> and rebuilds this page. Each selectable "
               "candidate has a copy button with its command. Candidates flagged as too close to an original cannot be "
               "selected. In the game: <code>tse.exe --track work\\MAP1.scrm --music new</code> "
               "(M mute, N next song, + / - volume).</div>" % (esc(root), py))
    out.append("<div class='brief'><b>What the columns mean.</b> <i>Full track</i>: the normalised file the game plays "
               "(-14 LUFS, true peak under -1 dBTP), cut at a loop point: it ends a bar-aligned 3 s after the point where "
               "the music matches its own start, so in the game the end crossfades into the start on the beat (it "
               "sounds cut off in a normal player). <i>Loop seam</i>: 8 s before the loop, the 3 s crossfade as the "
               "engine does it, 8 s after. <i>Style</i>: see above. <i>Similarity max</i>: the highest sustained melody / "
               "bass / harmony similarity to any original over about 10 bars (any transposition, half / double time); two "
               "different originals reach up to 0.72-0.75; at or above the flag value (0.77-0.80) a candidate is discarded. "
               "<i>Quality penalty</i>: distance from the original's spectral balance, dynamics, mid-range density "
               "and riff repetition, plus static stretches (0 = like the original; a hint, not a verdict). "
               "<i>Score</i> = tempo, loop seam, originality, style margin and quality combined; the top passing candidate "
               "is the default pick.</div>")
    nav = []
    for slot in reps:
        has_pilot = any(r.get("meta", {}).get("batch") for r in reps[slot])
        nav.append("<a href='#%s'>%s</a>%s" % (slot, slot, " <b>(pilot)</b>" if has_pilot else ""))
    out.append("<p>" + " &middot; ".join(nav) + "</p>")
    for slot, reports in sorted(reps.items(), key=lambda kv: (not any(r.get("meta", {}).get("batch") for r in kv[1]),
                                                               SLOT_ORDER.index(kv[0]) if kv[0] in SLOT_ORDER else 99)):
        brief = brief_for_slot(slot)
        sel = selection.get(slot, {})
        out.append("<h2 id='%s'>%s</h2>" % (slot, esc(slot.upper() if slot.startswith("map") else slot.capitalize())))
        if brief:
            notes = brief.get("notes", {})
            out.append("<div class='brief'><p><b>Original game use:</b> %s. The original game plays CD %s here "
                       "(%s, %.1f bpm, %s, %.1f LUFS).</p><p><b>Style brief:</b> %s</p></div>" % (
                           esc(SLOT_USE.get(slot, slot)), esc(brief["track"].replace("track", "track ")), mmss(brief["duration_s"]),
                           brief["tempo"]["bpm"], esc(brief["key"]["key"]), brief["loudness"]["integrated_lufs"],
                           esc(notes.get("character", notes.get("short", "")))))
        sel_rep = [r for r in reports if os.path.basename(r["file"]) == sel.get("source")]
        old_pick = bool(sel_rep and not sel_rep[0].get("meta", {}).get("batch"))
        if sel.get("awaiting_user"):
            out.append("<p class='pilotbox brief'><b>PILOT PICK, awaiting the user's ear:</b> %s passes every automatic "
                       "check (style included) and was copied to <code>selected\\%s.flac</code> provisionally. Nobody has "
                       "listened to it: please judge it by ear before anything else is generated.</p>" % (
                           esc(sel.get("source")), esc(slot)))
        out.append("<p>%d candidates. Current pick: <b>%s</b>%s.%s</p>" % (
            len(reports), esc(sel.get("source", "none")), (" (" + esc(sel.get("why", "")) + ")") if sel else "",
            " <span class='bad'>It is from the rejected electronic batch: it will be replaced by a hard-rock pick.</span>"
            if old_pick else ""))
        groups = {}
        for r in reports:
            groups.setdefault(r.get("meta", {}).get("batch") or "", []).append(r)
        for b in sorted(k for k in groups if k):
            rs = groups[b]
            out.append("<h3 class='pilot'>PILOT (%s): hard-rock prompts, %d candidates, %d pass every check</h3>" % (
                esc(b), len(rs), sum(1 for r in rs if r["pass"])))
            variants = {}
            for r in rs:
                m = r.get("meta", {})
                variants.setdefault(m.get("variant") or "main", (m.get("caption") or "", (m.get("lyrics") or "").split("\n")[0]))
            out.append("<div class='brief pilotbox'>%s</div>" % "".join(
                "<p><b>Variant %s</b> (%d candidates): <code>%s</code></p>" % (
                    esc(v), sum(1 for r in rs if (r.get("meta", {}).get("variant") or "main") == v), esc(c))
                for v, (c, _) in sorted(variants.items())))
            out += style_table(rs, sel, scal)
            for r in rs:
                out += candidate_card(r, slot, sel, ffmpeg, py, "", scal)
        if "" in groups:
            rs = groups[""]
            captions = [r["meta"].get("caption") or "" for r in rs]
            base_caption = min(captions, key=len) if captions else ""  # variants append to the brief's prompt
            out.append("<details class='old'><summary>First batch: %d candidates from the electronic prompts, rejected by the "
                       "user (wrong style), %d fail the style check</summary>" % (
                           len(rs), sum(1 for r in rs if not style_ok(r))))
            out.append("<div class='brief'><b>Prompt given to the model (first batch):</b> <code>%s</code></div>" % esc(base_caption))
            for r in rs:
                out += candidate_card(r, slot, sel, ffmpeg, py, base_caption, scal)
            out.append("</details>")
    out.append("</main><script>%s</script></body></html>" % PAGE_JS)
    with open(os.path.join(NEW, "listen.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    print("listening page: %s" % os.path.join(NEW, "listen.html"))


def cmd_listen(args):
    ma.lazy_imports()
    build_listen(ffmpeg_path(args.ffmpeg))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("calibrate")
    c.add_argument("--selftest", default="track05", help="original used for the disguised-copy test")
    c.add_argument("--L", type=int, default=32, help="consecutive windows that must match (32 = about 10 bars)")
    c.add_argument("--margin", type=float, default=0.05, help="flag threshold above the most similar pair of originals")
    k = sub.add_parser("check")
    k.add_argument("--slots", default="")
    k.add_argument("--select", action="store_true", help="copy the best candidate that passes EVERY check (style "
                                                          "included) per slot to new/selected; none passes: the pick stays")
    k.add_argument("--select-fallback", action="store_true", help="with --select: if none passes every check, take the "
                                                                   "best unflagged one in the right style (phase B behaviour)")
    k.add_argument("--pick", action="append", help="SLOT=FILEPREFIX: select this candidate instead (still guarded)")
    k.add_argument("--force", action="store_true", help="re-check candidates that already have a report")
    k.add_argument("--crossfade", type=float, default=3.0, help="the engine's --music-crossfade (loop cut length)")
    k.add_argument("--no-loop", action="store_true", help="keep the natural ending instead of a loop cut")
    k.add_argument("--no-listen", action="store_true", help="do not rebuild listen.html")
    k.add_argument("--override-style", action="store_true", help="with --pick: accept a pick that fails the style check")
    k.add_argument("--ffmpeg", default="")
    s = sub.add_parser("select", help="SLOT CANDIDATE: make this candidate the slot's song")
    s.add_argument("slot")
    s.add_argument("file", help="candidate name, e.g. map1_c2_s3002 (a unique prefix or the .flac path also work)")
    s.add_argument("--override-style", action="store_true",
                   help="select it although it fails the style check (the user's call after listening)")
    s.add_argument("--ffmpeg", default="")
    li = sub.add_parser("listen", help="rebuild listen.html from the reports")
    li.add_argument("--ffmpeg", default="")
    f = sub.add_parser("file")
    f.add_argument("path")
    f.add_argument("--bpm", type=float, default=0.0)
    f.add_argument("--normalise", default="", help="also write a normalised FLAC here")
    f.add_argument("--crossfade", type=float, default=3.0)
    f.add_argument("--ffmpeg", default="")
    args = ap.parse_args()
    return {"calibrate": cmd_calibrate, "check": cmd_check, "select": cmd_select, "listen": cmd_listen,
            "file": cmd_file}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
