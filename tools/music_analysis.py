r"""Musical analysis of audio tracks -> style briefs (prompt-ready descriptions in musical terms).

    work\agent_music\venv\Scripts\python tools\music_analysis.py                 every original track
    work\agent_music\venv\Scripts\python tools\music_analysis.py FILE.wav [...]   any files (stdout + JSON)
        [--out work\agent_music\briefs] [--plots]

For each track (default: work/agent_music/original/trackNN.wav from tools/cd_audio.py):
  - tempo (beat tracker) and its stability (inter-beat intervals per 20 s window, octave check);
  - key and mode (Krumhansl-Kessler profiles on the harmonic chroma), runner-up keys, per section;
  - loudness: integrated LUFS (ITU-R BS.1770 via pyloudnorm), short-term range, true peak (4x),
    crest factor, clipped samples; stereo width;
  - spectral balance (energy share per band, centroid);
  - structure: bar-level self-similarity novelty -> sections with timestamps, labelled by
    similarity (A, B, ...) and role by energy (intro, main, breakdown, outro);
  - instrumentation clues: 16-step drum grid per band (kick / snare / hats) from the percussive
    component, bass rhythm and register, harmonic density in the guitar / lead range, chords
    per bar (major / minor / power-chord templates);
  - energy curve (dB per second, smoothed) and loop points (bar pairs whose next 4 bars match).
Writes <out>/trackNN.md (brief), trackNN.json (all numbers) and features/trackNN.npz
(beat-synchronous chroma / timbre, used by tools/music_check.py's similarity guard).
Manual notes in <out>/notes.json ({"track02": {"character": ..., "prompt": ..., "prompt_variants":
{"tags": ..., "heavy": ...}, "keyscale": ..., "negative": ...}}) are merged into the briefs, so a
re-run keeps them; `--rebrief` rewrites the briefs from the stored numbers after editing them.
The numbers cannot tell a distorted guitar from a synth: the style words are the user's (by ear:
1990s instrumental hard rock with distorted electric guitars), the measured clues are worded in
rock terms (ROCK_TERMS).

The input is the user's own game audio: briefs and features stay under work/ (never committed),
and the audio itself is never given to a music model: the briefs are text.
"""

import argparse
import json
import os
import sys

# Shared machine: at most 4 CPU threads per process (before numpy / numba load).
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_MAX_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "4")

import numpy as np  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AM = os.path.join(ROOT, "work", "agent_music")
SR = 22050
HOP = 512
NOTE = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Krumhansl-Kessler key profiles.
KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
BANDS = [("sub", 20, 60), ("bass", 60, 250), ("low_mid", 250, 500), ("mid", 500, 2000),
         ("high_mid", 2000, 6000), ("high", 6000, 20000)]

# Which original CD track the game plays where (STARTH.EXE: MENU.DTR CD_TRACKS = 1 2 5 3 4 6 7 1,
# CD track = entry + 1; entry 0 = title / attract mode, 1 = menus, 2 + n = MAP(n+1)).
GAME_USE = {2: ["title", "map6"], 3: ["menu"], 4: ["map2"], 5: ["map3"], 6: ["map1"], 7: ["map4"], 8: ["map5"]}


def lazy_imports():
    global librosa, sf, pyln, signal
    import librosa  # noqa: F401
    import pyloudnorm as pyln  # noqa: F401
    import soundfile as sf  # noqa: F401
    from scipy import signal  # noqa: F401


# ----------------------------------------------------------------------------------- basics

def db(x, floor=1e-10):
    return 20.0 * np.log10(np.maximum(x, floor))


def load(path):
    y, sr = sf.read(path, dtype="float32", always_2d=True)
    if y.shape[1] == 1:
        y = np.repeat(y, 2, axis=1)
    mono = y.mean(axis=1)
    y22 = librosa.resample(mono, orig_sr=sr, target_sr=SR) if sr != SR else mono
    return y[:, :2], sr, y22


def silence_edges(mono, sr, thresh_db=-60.0, win=0.05):
    n = int(sr * win)
    frames = len(mono) // n
    rms = np.sqrt(np.mean(mono[: frames * n].reshape(frames, n) ** 2, axis=1))
    loud = np.where(db(rms) > thresh_db)[0]
    if len(loud) == 0:
        return 0.0, 0.0
    return loud[0] * win, (frames - 1 - loud[-1]) * win


# ----------------------------------------------------------------------------------- loudness

def loudness(y, sr):
    meter = pyln.Meter(sr)
    out = {"integrated_lufs": round(float(meter.integrated_loudness(y)), 2)}
    # Short-term loudness (3 s windows, 1 s hop) and a loudness range estimate (EBU R128 style:
    # 10th to 95th percentile of the gated short-term values).
    st = []
    win, hop = 3 * sr, sr
    for s in range(0, len(y) - win, hop):
        seg = y[s : s + win]
        p = np.mean(seg ** 2, axis=0)
        st.append(-0.691 + 10 * np.log10(max(float(np.sum(p)), 1e-12)))
    st = np.array(st)
    gated = st[(st > -70) & (st > out["integrated_lufs"] - 20)]
    if len(gated):
        out["short_term_max"] = round(float(gated.max()), 2)
        out["loudness_range_lu"] = round(float(np.percentile(gated, 95) - np.percentile(gated, 10)), 2)
    peak = float(np.abs(y).max())
    out["sample_peak_dbfs"] = round(float(db(peak)), 2)
    tp = 0.0
    for s in range(0, len(y), sr * 10):
        seg = y[s : s + sr * 10]
        if np.abs(seg).max() < 0.5:
            continue
        tp = max(tp, float(np.abs(signal.resample_poly(seg, 4, 1, axis=0)).max()))
    out["true_peak_dbtp"] = round(float(db(max(tp, peak))), 2)
    rms = float(np.sqrt(np.mean(y ** 2)))
    out["rms_dbfs"] = round(float(db(rms)), 2)
    out["crest_db"] = round(float(db(peak) - db(rms)), 2)
    out["plr_db"] = round(out["true_peak_dbtp"] - out["integrated_lufs"], 2)
    out["clipped_samples"] = int(np.sum(np.abs(y) >= 0.9999))
    mid = (y[:, 0] + y[:, 1]) * 0.5
    side = (y[:, 0] - y[:, 1]) * 0.5
    out["side_to_mid_db"] = round(float(db(np.sqrt(np.mean(side ** 2))) - db(np.sqrt(np.mean(mid ** 2)))), 2)
    out["lr_correlation"] = round(float(np.corrcoef(y[:, 0], y[:, 1])[0, 1]), 3)
    return out, st


def spectral_balance(mono, sr):
    S = np.abs(librosa.stft(mono, n_fft=4096, hop_length=2048)) ** 2
    f = librosa.fft_frequencies(sr=sr, n_fft=4096)
    tot = S.sum()
    bands = {}
    for name, lo, hi in BANDS:
        bands[name] = round(float(S[(f >= lo) & (f < hi)].sum() / tot), 4)
    spec = S.mean(axis=1)
    centroid = float(np.sum(f * spec) / np.sum(spec))
    cum = np.cumsum(spec) / np.sum(spec)
    rolloff = float(f[np.searchsorted(cum, 0.85)])
    return {"band_energy_share": bands, "centroid_hz": round(centroid, 1), "rolloff85_hz": round(rolloff, 1)}


# ----------------------------------------------------------------------------------- tempo

def tempo_analysis(y22, onset_env):
    tempo, beats = librosa.beat.beat_track(onset_envelope=onset_env, sr=SR, hop_length=HOP, start_bpm=130,
                                           tightness=100, units="frames")
    tempo = float(np.atleast_1d(tempo)[0])
    bt = librosa.frames_to_time(beats, sr=SR, hop_length=HOP)
    ibi = np.diff(bt)
    # Beat times are quantised to the hop (23 ms): the tempo is the slope of a line fitted to the
    # beat times, per 20 s window (stability) and as the median of the windows (global).
    windows, resid = [], []
    for start in np.arange(0, bt[-1], 20.0):
        sel = (bt >= start) & (bt < start + 20.0)
        if sel.sum() > 12:
            k = np.arange(sel.sum())
            slope, icpt = np.polyfit(k, bt[sel], 1)
            windows.append(round(float(60.0 / slope), 2))
            resid.append(bt[sel] - (slope * k + icpt))
    med = float(np.median(windows)) if windows else float(60.0 / np.median(ibi))
    within = float(np.mean(np.abs(np.array(windows) / med - 1.0) < 0.01)) if windows else 0.0
    jitter = float(np.std(np.concatenate(resid)) * 1000) if resid else 0.0
    # Octave candidates from the tempogram autocorrelation.
    tg = librosa.autocorrelate(onset_env - onset_env.mean())
    lag = lambda bpm: int(round(60.0 * SR / HOP / bpm))  # noqa: E731
    cand = {}
    for mult in (0.5, 2.0 / 3.0, 1.0, 1.5, 2.0):
        b = med * mult
        L = lag(b)
        if 2 < L < len(tg):
            cand[round(b, 1)] = round(float(tg[L] / tg[0]), 3)
    return {
        "bpm": round(med, 1),
        "bpm_beat_tracker": round(tempo, 1),
        "beat_jitter_ms": round(jitter, 1),
        "windows_within_1pct": round(within, 3),
        "bpm_per_20s": windows,
        "bpm_window_spread": round(float(np.max(windows) - np.min(windows)), 1) if windows else 0.0,
        "octave_candidates_autocorr": cand,
    }, beats, bt


# ----------------------------------------------------------------------------------- key / chords

def key_from_chroma(c):
    c = c / (np.linalg.norm(c) + 1e-9)
    scores = []
    for tonic in range(12):
        for mode, prof in (("major", KK_MAJOR), ("minor", KK_MINOR)):
            p = np.roll(prof, tonic)
            scores.append((float(np.corrcoef(c, p)[0, 1]), tonic, mode))
    scores.sort(reverse=True)
    return scores


def chord_templates():
    names, temps = [], []
    for r in range(12):
        for q, iv in (("", (0, 4, 7)), ("m", (0, 3, 7)), ("5", (0, 7))):
            t = np.zeros(12)
            for i in iv:
                t[(r + i) % 12] = 1.0
            t[r] += 0.5  # root weight
            names.append(NOTE[r] + q)
            temps.append(t / np.linalg.norm(t))
    return names, np.array(temps)


ROMAN = ["I", "bII", "II", "bIII", "III", "IV", "#IV", "V", "bVI", "VI", "bVII", "VII"]


def roman(chord, tonic):
    q = "m" if chord.endswith("m") else ("5" if chord.endswith("5") else "")
    root = chord[:-1] if q else chord
    deg = (NOTE.index(root) - tonic) % 12
    r = ROMAN[deg]
    return (r.lower() if q == "m" else r) + ("5" if q == "5" else "")


# ----------------------------------------------------------------------------------- drums / grid

def band_flux(S, freqs, lo, hi):
    sel = (freqs >= lo) & (freqs < hi)
    L = np.log1p(100.0 * S[sel])
    flux = np.maximum(0.0, np.diff(L, axis=1)).sum(axis=0)
    return np.concatenate([[0.0], flux])


def grid_times(bt, steps_per_beat=4):
    out = []
    for i in range(len(bt) - 1):
        for k in range(steps_per_beat):
            out.append(bt[i] + (bt[i + 1] - bt[i]) * k / steps_per_beat)
    return np.array(out)


def sample_env(env, times, tol=0.025):
    fr = librosa.time_to_frames(times, sr=SR, hop_length=HOP)
    w = max(1, int(tol * SR / HOP))
    out = np.zeros(len(fr))
    for i, f in enumerate(fr):
        a, b = max(0, f - w), min(len(env), f + w + 1)
        out[i] = env[a:b].max() if b > a else 0.0
    return out


def swing(env, bt):
    """Median position (fraction of the beat) of the strongest hi-hat onset between the beat and
    the next: around 0.5 for straight 8ths, 0.6-0.67 swung; same for the first 16th (0.25 / 0.33)."""
    def pos(lo, hi):
        out = []
        for a, b in zip(bt[:-1], bt[1:]):
            fa, fb = (librosa.time_to_frames([a + (b - a) * lo, a + (b - a) * hi], sr=SR, hop_length=HOP))
            if fb > fa + 1 and fb < len(env):
                f = fa + int(np.argmax(env[fa:fb]))
                out.append((librosa.frames_to_time(f, sr=SR, hop_length=HOP) - a) / (b - a))
        return round(float(np.median(out)), 3) if out else 0.0
    return {"eighth_position": pos(0.38, 0.78), "sixteenth_position": pos(0.15, 0.42)}


def pattern_string(v):
    v = v / (v.max() + 1e-9)
    return "".join("X" if x > 0.75 else ("x" if x > 0.5 else ("." if x > 0.3 else "-")) for x in v)


def downbeat_phase(beat_chroma, kick_beats, snare_beats):
    """Bar phase 0..3: chord changes and kicks on beat 1, snares on 2 and 4."""
    nov = np.concatenate([[0.0], np.linalg.norm(np.diff(beat_chroma, axis=1), axis=0)])
    n = min(len(nov), len(kick_beats), len(snare_beats))
    best, score_best = 0, -1e9
    for p in range(4):
        idx = np.arange(p, n - 4, 4)
        s = nov[idx].mean() / (nov.mean() + 1e-9)
        s += 0.5 * (kick_beats[idx].mean() / (kick_beats.mean() + 1e-9))
        s += 0.5 * ((snare_beats[idx + 1].mean() + snare_beats[idx + 3].mean())
                    - (snare_beats[idx].mean() + snare_beats[idx + 2].mean())) / (snare_beats.mean() + 1e-9)
        if s > score_best:
            best, score_best = p, s
    return best


# ----------------------------------------------------------------------------------- structure

def checkerboard_novelty(ssm, half):
    g = np.exp(-0.5 * (np.linspace(-1.5, 1.5, 2 * half) ** 2))
    k = np.outer(g, g) * np.outer(np.r_[-np.ones(half), np.ones(half)], np.r_[-np.ones(half), np.ones(half)])
    n = ssm.shape[0]
    pad = np.pad(ssm, half, mode="edge")
    nov = np.array([np.sum(pad[i : i + 2 * half, i : i + 2 * half] * k) for i in range(n)])
    return np.maximum(nov, 0.0)


def segment(bar_feat, bar_rms_db, min_len=4):
    X = bar_feat / (np.linalg.norm(bar_feat, axis=1, keepdims=True) + 1e-9)
    ctx = np.concatenate([X, np.roll(X, -1, axis=0)], axis=1)
    ctx /= np.linalg.norm(ctx, axis=1, keepdims=True) + 1e-9
    ssm = ctx @ ctx.T
    nov = checkerboard_novelty(ssm, 4)
    e = np.abs(np.diff(np.r_[bar_rms_db[0], bar_rms_db]))  # energy jumps
    score = nov / (nov.max() + 1e-9) + 0.5 * e / (e.max() + 1e-9)
    peaks = []
    thr = score.mean() + 0.5 * score.std()
    for i in np.argsort(-score):
        if score[i] < thr or i < min_len or i > len(score) - min_len:
            continue
        if all(abs(i - p) >= min_len for p in peaks):
            peaks.append(int(i))
    bounds = [0] + sorted(peaks) + [len(bar_feat)]
    # Merge sections shorter than min_len into the previous one.
    out = [bounds[0]]
    for b in bounds[1:]:
        if b - out[-1] >= min_len or b == bounds[-1]:
            out.append(b)
    if len(out) > 2 and out[-1] - out[-2] < min_len:
        out.pop(-2)
    return out, ssm


def label_sections(bar_feat, bounds, thresh=0.93):
    means = []
    for a, b in zip(bounds[:-1], bounds[1:]):
        m = bar_feat[a:b].mean(axis=0)
        means.append(m / (np.linalg.norm(m) + 1e-9))
    labels, protos = [], []
    for m in means:
        sims = [float(m @ p) for p in protos]
        if sims and max(sims) >= thresh:
            labels.append(chr(ord("A") + int(np.argmax(sims))))
        else:
            protos.append(m)
            labels.append(chr(ord("A") + len(protos) - 1))
    return labels


# ----------------------------------------------------------------------------------- shared features

def beat_features(y22):
    """STFT, harmonic / percussive split, beats (tempo), harmonic chroma (full C2-C8, melody C4-C7,
    bass C1-C3), MFCC and RMS, and their beat-synchronous medians (column i = beat i to i + 1).
    Shared with tools/music_check.py so that its similarity guard compares like with like."""
    D = librosa.stft(y22, n_fft=2048, hop_length=HOP)
    H, P = librosa.decompose.hpss(D, margin=2.0)
    onset_env = librosa.onset.onset_strength(y=y22, sr=SR, hop_length=HOP)
    tempo, beats, bt = tempo_analysis(y22, onset_env)
    y_h = librosa.istft(H, hop_length=HOP, length=len(y22))
    chroma = librosa.feature.chroma_cqt(y=y_h, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("C2"), n_octaves=6)
    chroma_mel = librosa.feature.chroma_cqt(y=y_h, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("C4"), n_octaves=3)
    chroma_bass = librosa.feature.chroma_cqt(y=y_h, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("C1"), n_octaves=2)
    mfcc = librosa.feature.mfcc(S=librosa.power_to_db(librosa.feature.melspectrogram(S=np.abs(D) ** 2, sr=SR)), n_mfcc=13)
    rms = librosa.feature.rms(S=np.abs(D), frame_length=2048, hop_length=HOP)[0]
    nb = min(chroma.shape[1], mfcc.shape[1], len(rms))
    bsync = lambda M: librosa.util.sync(M[..., :nb], beats[beats < nb], aggregate=np.median)[..., 1:]  # noqa: E731
    return {"D": D, "H": H, "P": P, "onset_env": onset_env, "tempo": tempo, "beats": beats, "beat_times": bt,
            "chroma": chroma, "chroma_bass": chroma_bass, "rms": rms, "nb": nb,
            "beat_chroma": bsync(chroma), "beat_melody_chroma": bsync(chroma_mel), "beat_bass_chroma": bsync(chroma_bass),
            "beat_mfcc": bsync(mfcc), "beat_rms": bsync(rms[None, :])[0]}


# ----------------------------------------------------------------------------------- main analysis

def analyse(path, plots_dir=None, name=None):
    y, sr, y22 = load(path)
    mono = y.mean(axis=1)
    duration = len(mono) / sr
    lead_sil, tail_sil = silence_edges(mono, sr)
    res = {"file": os.path.abspath(path), "duration_s": round(duration, 2),
           "leading_silence_s": round(lead_sil, 2), "trailing_silence_s": round(tail_sil, 2)}

    lo, st = loudness(y, sr)
    res["loudness"] = lo
    res["spectrum"] = spectral_balance(mono, sr)

    f = beat_features(y22)
    H, bt = f["H"], f["beat_times"]
    chroma, chroma_bass, rms, nb = f["chroma"], f["chroma_bass"], f["rms"], f["nb"]
    beat_chroma, beat_mel, beat_bass = f["beat_chroma"], f["beat_melody_chroma"], f["beat_bass_chroma"]
    beat_mfcc, beat_rms = f["beat_mfcc"], f["beat_rms"]
    Sh, Sp = np.abs(H) ** 2, np.abs(f["P"]) ** 2
    freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
    res["harmonic_percussive_energy_ratio_db"] = round(float(db(np.sqrt(Sh.sum())) - db(np.sqrt(Sp.sum()))), 2)
    res["tempo"] = f["tempo"]

    # Key on the non-silent part.
    loud = rms[:nb] > rms.max() * 0.05
    keys = key_from_chroma(chroma[:, :nb][:, loud].mean(axis=1))
    k0 = keys[0]
    # Power chords leave the third out: the parallel key often scores almost the same.
    par = [c for c, t, m in keys[1:] if t == k0[1] and m != k0[2]]
    ambiguous = bool(par) and k0[0] - par[0] < 0.06
    res["key"] = {"key": "%s %s" % (NOTE[k0[1]], k0[2]), "tonic": NOTE[k0[1]], "mode": k0[2],
                  "mode_ambiguous": ambiguous,
                  "correlation": round(k0[0], 3),
                  "runner_up": ["%s %s (%.3f)" % (NOTE[t], m, c) for c, t, m in keys[1:4]],
                  "bass_pitch_class_share": {NOTE[i]: round(float(v), 3) for i, v in
                                             enumerate(chroma_bass[:, :nb][:, loud].mean(axis=1) /
                                                       chroma_bass[:, :nb][:, loud].mean(axis=1).sum())
                                             if v > 0}}

    # Drum grid (16 steps per bar) from the percussive component.
    pk = band_flux(Sp, freqs, 30, 130)
    ps = band_flux(Sp, freqs, 1500, 5000)  # snare / clap noise (the low band also holds kicks)
    ph = band_flux(Sp, freqs, 7000, 11000)
    bl = band_flux(Sh, freqs, 35, 220)  # bass notes (harmonic low band)
    grid = grid_times(bt, 4)
    kick_g, snare_g, hat_g, bass_g = (sample_env(e, grid) for e in (pk, ps, ph, bl))
    kick_beats = kick_g[0::4]
    snare_beats = snare_g[0::4]
    phase = downbeat_phase(beat_chroma, kick_beats[: beat_chroma.shape[1]], snare_beats[: beat_chroma.shape[1]])
    nbars = (len(bt) - 1 - phase) // 4
    first = phase * 4
    def bar_pattern(g):
        m = g[first : first + nbars * 16].reshape(nbars, 16)
        # Bars with drums playing (the louder half) only, so breakdowns do not flatten the grid.
        act = m.sum(axis=1)
        sel = act >= np.median(act)
        return m[sel].mean(axis=0)
    kick_p, snare_p, hat_p, bass_p = (bar_pattern(g) for g in (kick_g, snare_g, hat_g, bass_g))
    # The beat tracker may lock a 16th off the kick (onto hats or a pushed riff): rotate the grid
    # so the kick's strongest 16th position within the beat is the beat itself.
    shift = int(np.argmax([kick_p[i::4].sum() for i in range(4)]))
    if kick_p[shift::4].sum() > 1.25 * kick_p[0::4].sum():
        kick_p, snare_p, hat_p, bass_p = (np.roll(v, -shift) for v in (kick_p, snare_p, hat_p, bass_p))
    else:
        shift = 0
    drums = {"kick": pattern_string(kick_p), "snare": pattern_string(snare_p), "hats": pattern_string(hat_p),
             "bass_notes": pattern_string(bass_p), "downbeat_phase": int(phase),
             "grid_shift_16ths": shift, "swing": swing(ph, bt),
             "legend": "16 steps per bar (16th notes), X strong, x medium, . weak, - none"}
    kq = kick_p / (kick_p.max() + 1e-9)
    sq = snare_p / (snare_p.max() + 1e-9)
    hq = hat_p / (hat_p.max() + 1e-9)
    four_floor = all(kq[i] > 0.6 for i in (0, 4, 8, 12))
    backbeat = sq[4] > 0.6 and sq[12] > 0.6 and sq[4] > sq[0] and sq[12] > sq[8]
    hats16 = np.mean(hq[1::2]) > 0.55
    hats_off = hq[2] > 0.6 and hq[6] > 0.6 and hq[0] < hq[2]
    style = []
    style.append("four-on-the-floor kick" if four_floor else "syncopated rock kick")
    if backbeat:
        style.append("snare backbeat on 2 and 4")
    style.append("16th-note hi-hats" if hats16 else ("off-beat open hats" if hats_off else "8th-note hi-hats"))
    sw = drums["swing"]
    if 0.58 < sw["eighth_position"] < 0.72:
        style.append("swung / shuffled hi-hats")
    drums["style"] = style
    res["drums"] = drums

    # Bars, sections.
    bar_starts = bt[first : first + nbars * 4 + 1 : 4]
    res["bars"] = int(nbars)
    res["bar_seconds"] = round(float(np.median(np.diff(bar_starts))), 4) if nbars > 1 else 0.0
    bar_idx = np.arange(nbars)
    bc = beat_chroma[:, phase : phase + nbars * 4].reshape(12, nbars, 4).mean(axis=2).T
    bm = beat_mfcc[:, phase : phase + nbars * 4].reshape(13, nbars, 4).mean(axis=2).T
    br = beat_rms[phase : phase + nbars * 4].reshape(nbars, 4).mean(axis=1)
    br_db = db(br)
    mz = (bm - bm.mean(axis=0)) / (bm.std(axis=0) + 1e-9)
    feat = np.concatenate([bc / (np.linalg.norm(bc, axis=1, keepdims=True) + 1e-9),
                           0.35 * mz[:, 1:] / np.sqrt(12)], axis=1)
    bounds, ssm = segment(feat, br_db)
    labels = label_sections(feat, bounds)
    med_db = float(np.median(br_db))
    names, temps = chord_templates()
    bass_bar = beat_bass[:, phase : phase + nbars * 4].reshape(12, nbars, 4).mean(axis=2).T
    chords = []
    for i in bar_idx:
        v = bc[i] / (np.linalg.norm(bc[i]) + 1e-9) + 0.5 * bass_bar[i] / (np.linalg.norm(bass_bar[i]) + 1e-9)
        chords.append(names[int(np.argmax(temps @ v))])
    sections = []
    for si, (a, b) in enumerate(zip(bounds[:-1], bounds[1:])):
        e = float(np.mean(br_db[a:b]))
        if si == 0 and e < med_db - 3:
            role = "intro"
        elif si == len(bounds) - 2 and (e < med_db - 3 or br_db[b - 1] < med_db - 9):
            role = "outro"
        elif e < med_db - 4.5:
            role = "breakdown"
        elif e < med_db - 2.0:
            role = "lighter"
        elif e > med_db + 1.0:
            role = "peak"
        else:
            role = "main"
        sk = key_from_chroma(bc[a:b].mean(axis=0))[0]
        seq = []
        for c in chords[a:b]:
            if not seq or seq[-1] != c:
                seq.append(c)
        sections.append({"label": labels[si], "role": role, "start_s": round(float(bar_starts[a]), 2),
                         "end_s": round(float(bar_starts[b] if b < len(bar_starts) else bt[-1]), 2),
                         "bars": int(b - a), "energy_db_rel": round(e - med_db, 1),
                         "key": "%s %s" % (NOTE[sk[1]], sk[2]), "chords": " ".join(seq[:12])})
    res["sections"] = sections

    # Chord vocabulary relative to the key.
    tonic = k0[1]
    uniq, cnt = np.unique(chords, return_counts=True)
    order = np.argsort(-cnt)
    res["chords"] = {"most_common": ["%s (%s) x%d" % (uniq[i], roman(uniq[i], tonic), cnt[i]) for i in order[:8]]}
    # Most common 4-bar progression (bar-aligned).
    progs = {}
    for i in range(0, nbars - 3, 4):
        p = tuple(roman(c, tonic) for c in chords[i : i + 4])
        progs[p] = progs.get(p, 0) + 1
    top = sorted(progs.items(), key=lambda kv: -kv[1])[:3]
    res["chords"]["common_4bar_progressions"] = [" - ".join(p) + " x%d" % n for p, n in top]

    # Instrumentation clues.
    def share(S, lo_, hi_):
        return float(S[(freqs >= lo_) & (freqs < hi_)].sum() / S.sum())
    contrast = librosa.feature.spectral_contrast(S=np.abs(H), sr=SR, n_bands=6, fmin=100.0)
    flat_mid = librosa.feature.spectral_flatness(S=np.abs(H)[(freqs >= 800) & (freqs < 5000)])
    inst = {
        "harmonic_bass_share": round(share(Sh, 35, 250), 3),
        "harmonic_mid_share_250_2k": round(share(Sh, 250, 2000), 3),
        "harmonic_presence_share_2k_6k": round(share(Sh, 2000, 6000), 3),
        "percussive_high_share_6k_up": round(share(Sp, 6000, 11025), 3),
        "harmonic_contrast_by_band": [round(float(v), 1) for v in contrast.mean(axis=1)],
        "harmonic_flatness_800_5k": round(float(np.median(flat_mid)), 4),
    }
    clues = []
    bass_rate = np.mean(bass_p / (bass_p.max() + 1e-9) > 0.5)
    clues.append("bass: %s" % ("driving 8th/16th-note pulse" if bass_rate > 0.4 else
                                ("syncopated riff" if bass_rate > 0.2 else "sustained / sparse notes")))
    if inst["harmonic_flatness_800_5k"] > 0.1:
        clues.append("noisy, dense mid-range (distorted guitars or detuned saw synths)")
    elif inst["harmonic_flatness_800_5k"] > 0.05:
        clues.append("harmonically rich mid-range (overdriven guitar or saw-synth riffs over pads)")
    else:
        clues.append("clean tonal mid-range (synth leads, pads or clean guitar)")
    if res["harmonic_percussive_energy_ratio_db"] < 0:
        clues.append("drum-led mix (percussive energy above harmonic)")
    inst["clues"] = clues
    res["instrumentation"] = inst

    # Energy curve (dB per second, smoothed over 4 s) and coarse shape.
    per_s = np.array([np.sqrt(np.mean(mono[int(i * sr) : int((i + 1) * sr)] ** 2)) for i in range(int(duration))])
    e_db = db(per_s)
    k = np.ones(4) / 4
    # Mean over the window, normalised at the edges (zero padding of dB values inflated the
    # first and last seconds).
    e_s = np.convolve(e_db, k, mode="same") / np.convolve(np.ones_like(e_db), k, mode="same")
    peak_e = e_s.max()
    res["energy"] = {
        "curve_db_per_8s": [round(float(np.mean(e_s[i : i + 8])), 1) for i in range(0, len(e_s), 8)],
        "sparkline": "".join(str(int(np.clip(9 + (v - peak_e) / 2.0, 0, 9))) for v in e_s[::8]),
        "fade_in_s": float(np.argmax(e_s > peak_e - 12)) if len(e_s) else 0.0,
        "fade_out_s": float(len(e_s) - 1 - np.max(np.where(e_s > peak_e - 12)[0])) if len(e_s) else 0.0,
    }

    # Loop points: bar pairs (i < j, j - i >= 16 bars) whose next 4 bars match (features and
    # level), away from the intro and the outro. Jumping from bar j back to bar i is seamless.
    loops = []
    W = 4
    Fn = feat / (np.linalg.norm(feat, axis=1, keepdims=True) + 1e-9)
    body = [s for s in sections if s["role"] not in ("intro", "outro")]
    if body and nbars > 40:
        lo_bar = int(np.searchsorted(bar_starts, body[0]["start_s"] - 0.01))
        hi_bar = int(np.searchsorted(bar_starts, body[-1]["end_s"] - 0.01))
        for i in range(lo_bar, hi_bar - W):
            for j in range(i + 16, hi_bar - W + 1):
                s = float(np.mean(np.sum(Fn[i : i + W] * Fn[j : j + W], axis=1)))
                s -= 0.02 * float(np.mean(np.abs(br_db[i : i + W] - br_db[j : j + W])))
                loops.append((s, i, j))
        loops.sort(reverse=True)
    best, used = [], []
    for s, i, j in loops:
        if any(abs(i - a) < 8 and abs(j - b) < 8 for a, b in used):
            continue
        used.append((i, j))
        best.append({"from_bar": int(j), "to_bar": int(i), "jump_from_s": round(float(bar_starts[j]), 3),
                     "jump_to_s": round(float(bar_starts[i]), 3), "loop_length_bars": int(j - i),
                     "similarity": round(s, 3)})
        if len(best) >= 3:
            break
    res["loop_points"] = best

    # Beat-synchronous features for the similarity guard (tools/music_check.py).
    res["_features"] = {"beat_times": bt, "beat_chroma": beat_chroma, "beat_melody_chroma": beat_mel,
                        "beat_bass_chroma": beat_bass, "beat_mfcc": beat_mfcc, "bar_starts": bar_starts}
    if plots_dir:
        plot(plots_dir, name or os.path.splitext(os.path.basename(path))[0], y22, ssm, bounds, bar_starts, e_s, res)
    return res


# ----------------------------------------------------------------------------------- briefs

def tempo_word(bpm):
    if bpm >= 150:
        return "very fast"
    if bpm >= 128:
        return "fast"
    if bpm >= 110:
        return "mid-tempo"
    return "slow"


# The measurements cannot tell a distorted guitar from a saw synth, nor a rock kick on every beat
# from a dance kick. The user's ear settles it for the originals: 1990s instrumental hard rock with
# distorted electric guitars, bass guitar and a real drum kit. The auto prompt therefore words the
# measured clues in rock terms only (never "synth", "four-on-the-floor", "techno").
ROCK_TERMS = {
    "four-on-the-floor kick": "driving rock beat with the kick on every beat",
    "16th-note hi-hats": "double-time 16th-note hi-hats",
    "off-beat open hats": "open hi-hats on the off-beats",
    "swung / shuffled hi-hats": "swung shuffle feel",
    "noisy, dense mid-range (distorted guitars or detuned saw synths)": "dense wall of distorted electric guitars",
    "harmonically rich mid-range (overdriven guitar or saw-synth riffs over pads)": "overdriven electric guitar power-chord riffs",
    "clean tonal mid-range (synth leads, pads or clean guitar)": "crunchy rhythm guitars and a singing lead guitar",
    "driving 8th/16th-note pulse": "bass guitar doubling the riff in driving 8th / 16th notes",
    "syncopated riff": "syncopated bass-guitar riff",
    "sustained / sparse notes": "bass guitar holding long notes",
}


def auto_prompt(r):
    t = r["tempo"]["bpm"]
    k = r["key"]
    key = ("%s (power chords, major / minor ambiguous)" % k["tonic"]) if k.get("mode_ambiguous") else k["key"]
    parts = ["%s 1990s instrumental hard rock for a racing game" % tempo_word(t), "%d bpm" % round(t), key,
             "distorted electric guitars", "live rock drum kit"]
    parts += [ROCK_TERMS.get(s, s) for s in r["drums"]["style"]]
    parts += [ROCK_TERMS.get(c.split(": ", 1)[-1], c.split(": ", 1)[-1]) for c in r["instrumentation"]["clues"]]
    hi = r["spectrum"]["band_energy_share"]["high_mid"] + r["spectrum"]["band_energy_share"]["high"]
    parts.append("bright, crisp top end" if hi > 0.12 else ("bass-heavy, warm guitar tone" if hi < 0.07 else "balanced mix"))
    parts.append("instrumental")
    return ", ".join(dict.fromkeys(parts))


def write_brief(out_dir, name, r, notes):
    feats = r.pop("_features")
    os.makedirs(os.path.join(out_dir, "features"), exist_ok=True)
    np.savez_compressed(os.path.join(out_dir, "features", name + ".npz"), **feats)
    num = int(name[-2:]) if name[-2:].isdigit() else None
    r["track"] = name
    r["game_use"] = GAME_USE.get(num, [])
    r["prompt_auto"] = auto_prompt(r)
    n = notes.get(name, {})
    r["notes"] = n
    r["prompt"] = n.get("prompt", r["prompt_auto"])
    with open(os.path.join(out_dir, name + ".json"), "w") as f:
        json.dump(r, f, indent=1)

    L = []
    L.append("# %s - style brief" % name)
    L.append("")
    if r["game_use"]:
        L.append("Played by the original game for: %s (STARTH.EXE CD_TRACKS table)." % ", ".join(r["game_use"]))
        L.append("")
    if n.get("character"):
        L.append("## Character")
        L.append("")
        L.append(n["character"])
        L.append("")
    L.append("## Prompt (text only, for the music model)")
    L.append("")
    L.append("Style: 1990s instrumental hard rock with heavy distorted electric guitars, bass guitar and a live rock drum "
             "kit (by ear; the measurements alone cannot tell guitars from synths). Tempo and key go to the model as "
             "metadata (%d bpm, %s), not in the caption." % (round(n.get("bpm", r["tempo"]["bpm"])),
                                                           n.get("keyscale") or r["key"]["key"]))
    L.append("")
    L.append("Main caption:")
    L.append("")
    L.append("```")
    L.append(r["prompt"])
    L.append("```")
    for vname, vtext in n.get("prompt_variants", {}).items():
        L.append("")
        L.append("Variant `%s`:" % vname)
        L.append("")
        L.append("```")
        L.append(vtext)
        L.append("```")
    if n.get("negative"):
        L.append("")
        L.append("Avoid (added to the LM negative prompt, after tools/gen_music.py's exclusion list of synths, "
                 "electronic / dance music, drum machines and vocals): " + n["negative"])
    L.append("")
    L.append("Auto-generated from the numbers: `%s`" % r["prompt_auto"])
    L.append("")
    L.append("## Measurements")
    L.append("")
    tp, k, lo, sp = r["tempo"], r["key"], r["loudness"], r["spectrum"]
    L.append("| | |")
    L.append("| --- | --- |")
    L.append("| Length | %.1f s (silence: %.2f s lead, %.2f s tail) |" % (r["duration_s"], r["leading_silence_s"], r["trailing_silence_s"]))
    L.append("| Tempo | %.1f bpm (beat tracker %.1f); beat jitter %.1f ms; %.0f%% of 20 s windows within 1%%; windows %.1f-%.1f |" % (
        tp["bpm"], tp["bpm_beat_tracker"], tp["beat_jitter_ms"], 100 * tp["windows_within_1pct"],
        min(tp["bpm_per_20s"] or [0]), max(tp["bpm_per_20s"] or [0])))
    L.append("| Octave check | %s |" % ", ".join("%s bpm: %.2f" % kv for kv in tp["octave_candidates_autocorr"].items()))
    L.append("| Key | %s (r = %.2f); next: %s |" % (k["key"], k["correlation"], "; ".join(k["runner_up"])))
    L.append("| Loudness | %.1f LUFS integrated, LRA %.1f LU, true peak %.2f dBTP, crest %.1f dB, PLR %.1f dB, clipped samples %d |" % (
        lo["integrated_lufs"], lo.get("loudness_range_lu", 0), lo["true_peak_dbtp"], lo["crest_db"], lo["plr_db"], lo["clipped_samples"]))
    L.append("| Stereo | side/mid %.1f dB, L/R correlation %.2f |" % (lo["side_to_mid_db"], lo["lr_correlation"]))
    L.append("| Spectrum | centroid %.0f Hz, 85%% rolloff %.0f Hz; energy share %s |" % (
        sp["centroid_hz"], sp["rolloff85_hz"], ", ".join("%s %.0f%%" % (b, 100 * v) for b, v in sp["band_energy_share"].items())))
    L.append("| Harmonic / percussive | %.1f dB |" % r["harmonic_percussive_energy_ratio_db"])
    L.append("| Bars | %d bars of %.3f s (4/4 assumed) |" % (r["bars"], r["bar_seconds"]))
    L.append("")
    L.append("## Drums and bass (16 steps per bar, averaged over the busier half of the bars)")
    L.append("")
    L.append("A hint from band-limited onsets of the percussive / harmonic parts, not a transcription.")
    L.append("")
    L.append("```")
    d = r["drums"]
    for kk in ("kick", "snare", "hats", "bass_notes"):
        L.append("%-10s %s" % (kk, " ".join(d[kk][i : i + 4] for i in range(0, 16, 4))))
    L.append("```")
    L.append("")
    clue = lambda c: ("bass: " if c.startswith("bass: ") else "") + ROCK_TERMS.get(c.split(": ", 1)[-1], c.split(": ", 1)[-1])  # noqa: E731
    L.append("Reading (in rock terms): " + ", ".join(ROCK_TERMS.get(s, s) for s in d["style"]) + "; "
             + "; ".join(clue(c) for c in r["instrumentation"]["clues"]) + ".")
    L.append("")
    L.append("## Harmony")
    L.append("")
    L.append("- Most common chords: " + ", ".join(r["chords"]["most_common"]))
    L.append("- Common 4-bar progressions: " + "; ".join(r["chords"]["common_4bar_progressions"]))
    L.append("- Bass pitch classes: " + ", ".join("%s %.0f%%" % (p, 100 * v) for p, v in sorted(
        k["bass_pitch_class_share"].items(), key=lambda kv: -kv[1])[:5]))
    L.append("")
    L.append("## Structure")
    L.append("")
    L.append("| # | Label | Role | Start | End | Bars | Energy (dB vs median) | Key | Chords |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for i, s in enumerate(r["sections"]):
        L.append("| %d | %s | %s | %s | %s | %d | %+.1f | %s | %s |" % (
            i + 1, s["label"], s["role"], mmss(s["start_s"]), mmss(s["end_s"]), s["bars"], s["energy_db_rel"], s["key"], s["chords"]))
    L.append("")
    L.append("## Energy curve")
    L.append("")
    e = r["energy"]
    L.append("One digit per 8 s (9 = loudest, 2 dB per step): `%s`; fade-in %.0f s, fade-out %.0f s." % (
        e["sparkline"], e["fade_in_s"], e["fade_out_s"]))
    L.append("")
    L.append("## Loop points")
    L.append("")
    if r["loop_points"]:
        for lp in r["loop_points"]:
            L.append("- jump from %s (bar %d) back to %s (bar %d): %d-bar loop, similarity %.2f" % (
                mmss(lp["jump_from_s"]), lp["from_bar"], mmss(lp["jump_to_s"]), lp["to_bar"], lp["loop_length_bars"], lp["similarity"]))
    else:
        L.append("- none found")
    L.append("")
    with open(os.path.join(out_dir, name + ".md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    return r


def mmss(s):
    return "%d:%04.1f" % (int(s // 60), s % 60)


def plot(plots_dir, name, y22, ssm, bounds, bar_starts, e_s, r):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(plots_dir, exist_ok=True)
    M = librosa.power_to_db(librosa.feature.melspectrogram(y=y22, sr=SR, hop_length=HOP, n_mels=128), ref=np.max)
    fig, ax = plt.subplots(3, 1, figsize=(16, 11), gridspec_kw={"height_ratios": [2, 1, 2]})
    librosa.display.specshow(M, sr=SR, hop_length=HOP, x_axis="time", y_axis="mel", ax=ax[0])
    for s in r["sections"]:
        ax[0].axvline(s["start_s"], color="w", lw=0.8)
        ax[0].text(s["start_s"] + 1, 9000, s["label"] + " " + s["role"], color="w", fontsize=8)
    ax[0].set_title("%s  %s  %.1f bpm" % (name, r["key"]["key"], r["tempo"]["bpm"]))
    ax[1].plot(e_s)
    ax[1].set_xlim(0, len(e_s))
    ax[1].set_ylabel("dB (1 s)")
    ax[2].imshow(ssm, origin="lower", aspect="auto", cmap="magma")
    for b in bounds:
        ax[2].axvline(b, color="c", lw=0.6)
    ax[2].set_xlabel("bar")
    fig.tight_layout()
    fig.savefig(os.path.join(plots_dir, name + ".png"), dpi=80)
    plt.close(fig)
    # 8 s zoom of the busiest stretch: drums and timbre detail.
    mid = max(r["sections"], key=lambda s: s["energy_db_rel"] * 100 + s["bars"])
    a = int((mid["start_s"] + 2) * SR)
    seg = y22[a : a + 8 * SR]
    M2 = librosa.amplitude_to_db(np.abs(librosa.stft(seg, n_fft=2048, hop_length=128)), ref=np.max)
    fig, ax = plt.subplots(1, 1, figsize=(16, 7))
    librosa.display.specshow(M2, sr=SR, hop_length=128, x_axis="time", y_axis="log", ax=ax)
    ax.set_title("%s zoom at %s" % (name, mmss(mid["start_s"] + 2)))
    fig.tight_layout()
    fig.savefig(os.path.join(plots_dir, name + "_zoom.png"), dpi=80)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--out", default=os.path.join(AM, "briefs"))
    ap.add_argument("--plots", action="store_true", help="spectrogram / structure PNGs in <out>/plots")
    ap.add_argument("--rebrief", action="store_true", help="only re-write the briefs from the JSON (after editing notes.json)")
    args = ap.parse_args()
    lazy_imports()
    import librosa.display  # noqa: F401
    files = args.files or [os.path.join(AM, "original", "track%02d.wav" % n) for n in range(2, 9)]
    os.makedirs(args.out, exist_ok=True)
    notes_path = os.path.join(args.out, "notes.json")
    notes = json.load(open(notes_path, encoding="utf-8")) if os.path.exists(notes_path) else {}
    summary = []
    for p in files:
        name = os.path.splitext(os.path.basename(p))[0]
        if args.rebrief:
            r = json.load(open(os.path.join(args.out, name + ".json")))
            r["_features"] = dict(np.load(os.path.join(args.out, "features", name + ".npz")))
        else:
            r = analyse(p, os.path.join(args.out, "plots") if args.plots else None, name)
        r = write_brief(args.out, name, r, notes)
        summary.append(r)
        print("%-8s %6.1f s  %6.1f bpm (spread %4.1f, %3.0f%% in 1%%)  %-9s r=%.2f  %5.1f LUFS  LRA %4.1f  %2d sections  %s  | %s" % (
            name, r["duration_s"], r["tempo"]["bpm"], r["tempo"]["bpm_window_spread"], 100 * r["tempo"]["windows_within_1pct"],
            r["key"]["key"], r["key"]["correlation"], r["loudness"]["integrated_lufs"],
            r["loudness"].get("loudness_range_lu", 0), len(r["sections"]), r["energy"]["sparkline"], ", ".join(r["game_use"])))
        sys.stdout.flush()
    if not args.files:
        L = ["# Style briefs of the original CD tracks", "",
             "Generated by tools/music_analysis.py from the user's CD image (analysis only; never given to a model).", "",
             "| Track | Game use | Length | Tempo | Key | Loudness | Character |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for r in summary:
            L.append("| [%s](%s.md) | %s | %s | %.1f bpm | %s | %.1f LUFS, LRA %.1f | %s |" % (
                r["track"], r["track"], ", ".join(r["game_use"]), mmss(r["duration_s"]), r["tempo"]["bpm"], r["key"]["key"],
                r["loudness"]["integrated_lufs"], r["loudness"].get("loudness_range_lu", 0), r["notes"].get("short", "")))
        with open(os.path.join(args.out, "index.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(L) + "\n")
    with open(os.path.join(args.out, "summary.json"), "w") as f:
        json.dump([{k: v for k, v in r.items() if k in ("track", "duration_s", "tempo", "key", "loudness", "game_use", "prompt", "notes")}
                   for r in summary], f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
