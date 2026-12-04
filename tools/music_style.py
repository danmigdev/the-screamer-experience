r"""Style check for the new soundtrack: distorted-guitar hard rock (like the original CD tracks) or
electronic music? The agents cannot listen; this is the automatic ear for the style.

Runs in ACE-Step's venv (it has torch, transformers, soundfile, scipy), always on the CPU (the GPU
is hidden: the check must not disturb a generation run), at below-normal priority, 4 threads:

    set ACE=work\agent_music\acestep\venv\Scripts\python.exe
    %ACE% tools\music_style.py download              model from Hugging Face -> work\agent_music\style\hf-home
    %ACE% tools\music_style.py score FILE [...]      per-file style scores (cached), one line each
    %ACE% tools\music_style.py calibrate             originals vs the rejected batch -> thresholds
    %ACE% tools\music_style.py report                the table again from the cache (no model)

Model: Audio Spectrogram Transformer fine-tuned on AudioSet (527 sound / music labels),
Hugging Face `MIT/ast-finetuned-audioset-10-10-0.4593` (model card: BSD-3-Clause; code
github.com/YuanGongND/ast BSD-3-Clause; label names from the AudioSet ontology, CC-BY 4.0). Only
used to *measure* audio: the original CD tracks are scored as the reference and are never given to
the music model.

Per file: N windows of 10.24 s (the model's input) spread evenly over the music (lead / tail
silence, the first 3 s and the fade-out skipped), 16 kHz mono, label probabilities (sigmoid) per
window, all 527 kept in the cache. Scores (mean over the windows; probabilities are small numbers,
the labels overlap), recomputed from the cached probabilities whenever they are read:
  rock        = max of the AudioSet rock genres per window (Rock music, Heavy metal, Progressive
                rock, Punk rock, Grunge, Psychedelic rock, Rock and roll)
  guitar      = P(Electric guitar) + P(Distortion)                (the distorted electric guitar)
  electronic  = max of the electronic / dance genres per window (Electronic music, Techno, House
                music, Electronic dance music, Trance music, Drum and bass, Electronica, Dubstep,
                Dance music, Disco)
  synth       = P(Synthesizer)   (weak inside a full mix: it does not separate the groups alone)
  drum_kit    = P(Drum kit)      (information: a real kit, not a hard rule)
  margin      = log((rock + guitar) / (electronic + synth)): > 0 reads as rock, < 0 as electronic
  rock_share  = share of the windows where rock + guitar > electronic + synth
`calibrate` sets the pass rule from the two groups (originals: must pass; the 54 rejected
candidates of the first batch: must fail) and refuses thresholds that do not separate them
cleanly:
  margin           >= midway between the rejected batch's best and the originals' worst;
  rock + guitar    >= 2/3 of the least rock-like original (the originals' level);
  electronic+synth <= 1.5 x the most electronic original;
  rock_share       >= the originals' lowest share - 0.15 (at most 0.75).
tools/music_check.py reads the cache and the calibration and fails any candidate outside them.
"""

import argparse
import glob
import json
import os
import sys
import time

# Shared machine: at most 4 CPU threads per process (before numpy / torch load); CPU only.
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_MAX_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "4")
os.environ["CUDA_VISIBLE_DEVICES"] = ""

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AM = os.path.join(ROOT, "work", "agent_music")
STYLE = os.path.join(AM, "style")
CACHE = os.path.join(STYLE, "cache")
HF_HOME = os.path.join(STYLE, "hf-home")
NEW = os.path.join(AM, "new")
ORIGINAL = os.path.join(AM, "original")
CAL = os.path.join(AM, "briefs", "style_calibration.json")
MODEL = "MIT/ast-finetuned-audioset-10-10-0.4593"
MODEL_LICENCE = "BSD-3-Clause (model card); code github.com/YuanGongND/ast BSD-3-Clause; AudioSet ontology CC-BY 4.0"
SR = 16000
WIN_S = 10.24
N_WIN = 12
VERSION = 2  # bump when the windowing or the scores change (invalidates the cache)

ROCK = ["Rock music", "Heavy metal", "Progressive rock", "Punk rock", "Grunge", "Psychedelic rock", "Rock and roll"]
GUITAR = ["Electric guitar", "Distortion"]
ELECTRONIC = ["Electronic music", "Techno", "House music", "Electronic dance music", "Trance music", "Drum and bass",
              "Electronica", "Dubstep", "Dance music", "Disco"]
SYNTH = ["Synthesizer"]
# Labels the scores use (checked against the model's label list when it loads).
WATCH = ROCK + GUITAR + ELECTRONIC + SYNTH + ["Drum kit"]


def lower_priority():
    """Below-normal priority for this process (never raised)."""
    try:
        import psutil
        p = psutil.Process()
        if os.name == "nt":
            if p.nice() in (psutil.NORMAL_PRIORITY_CLASS, psutil.ABOVE_NORMAL_PRIORITY_CLASS,
                            psutil.HIGH_PRIORITY_CLASS, psutil.REALTIME_PRIORITY_CLASS):
                p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        elif p.nice() < 10:
            p.nice(10)
    except Exception:  # noqa: BLE001  (psutil missing: the watchdog still applies)
        pass


def env_setup(offline=True):
    os.environ["HF_HOME"] = HF_HOME
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    if offline:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"


# ----------------------------------------------------------------------------------- scoring

def scores_from(per_window):
    """Composite scores from per-window label probabilities ({label: [p per window]})."""
    import numpy as np
    pw = {k: np.asarray(v, dtype=np.float64) for k, v in per_window.items()}
    rock_w = np.maximum.reduce([pw[k] for k in ROCK])
    guitar_w = sum(pw[k] for k in GUITAR)
    elec_w = np.maximum.reduce([pw[k] for k in ELECTRONIC])
    synth_w = sum(pw[k] for k in SYNTH)
    eps = 1e-4
    s = {"rock": float(rock_w.mean()), "guitar": float(guitar_w.mean()), "electronic": float(elec_w.mean()),
         "synth": float(synth_w.mean()), "drum_kit": float(pw["Drum kit"].mean())}
    s["margin"] = float(np.log((s["rock"] + s["guitar"] + eps) / (s["electronic"] + s["synth"] + eps)))
    s["rock_share"] = float(np.mean(rock_w + guitar_w > elec_w + synth_w))
    return {k: round(v, 4) for k, v in s.items()}


def music_body(mono, sr):
    """(start, end) in samples of the music: lead / tail silence (-45 dBFS, 50 ms frames) off,
    then 3 s after the onset and up to 20 s before the end (fade-out) when the piece is long enough."""
    import numpy as np
    hop = int(0.05 * sr)
    n = len(mono) // hop
    if n < 4:
        return 0, len(mono)
    r = 20 * np.log10(np.sqrt(np.mean(mono[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-10)
    loud = np.where(r > -45.0)[0]
    if not len(loud):
        return 0, len(mono)
    a, b = loud[0] * hop, (loud[-1] + 1) * hop
    if (b - a) / sr > 60.0:
        a += 3 * sr
        b -= min(20 * sr, int(0.1 * (b - a)))
    return a, b


def load_16k(path):
    import numpy as np
    import soundfile as sf
    from math import gcd
    from scipy.signal import resample_poly
    y, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = y.mean(axis=1)
    if sr != SR:
        g = gcd(SR, sr)
        mono = resample_poly(mono, SR // g, sr // g).astype(np.float32)
    return mono


class Tagger:
    def __init__(self):
        import torch
        from transformers import ASTFeatureExtractor, ASTForAudioClassification
        torch.set_num_threads(int(os.environ["OMP_NUM_THREADS"]))
        self.torch = torch
        self.fe = ASTFeatureExtractor.from_pretrained(MODEL)
        self.model = ASTForAudioClassification.from_pretrained(MODEL).eval()
        self.labels = [self.model.config.id2label[i] for i in range(self.model.config.num_labels)]
        self.idx = {l: i for i, l in enumerate(self.labels)}
        for k in WATCH:
            assert k in self.idx, k

    def probs(self, clips, batch=4):
        import numpy as np
        out = []
        for i in range(0, len(clips), batch):
            x = self.fe(clips[i : i + batch], sampling_rate=SR, return_tensors="pt")
            with self.torch.inference_mode():
                out.append(self.torch.sigmoid(self.model(**x).logits).numpy())
        return np.concatenate(out, axis=0)


def cache_path(path):
    rel = os.path.relpath(os.path.abspath(path), AM) if os.path.abspath(path).startswith(AM) else os.path.abspath(path)
    safe = rel.replace(":", "").replace("\\", "__").replace("/", "__")
    return os.path.join(CACHE, safe + ".json")


def cached(path):
    """The cached result for this file if it is current (same size, mtime and scorer version)."""
    p = cache_path(path)
    if not os.path.exists(p):
        return None
    try:
        r = json.load(open(p))
    except ValueError:
        return None
    st = os.stat(path)
    if r.get("size") != st.st_size or abs(r.get("mtime", 0) - st.st_mtime) > 1e-3 or r.get("version") != VERSION:
        return None
    r["scores"] = scores_from(r["per_window"])  # the current label groups
    return r


def score_file(tagger, path):
    import numpy as np
    t = time.time()
    mono = load_16k(path)
    a, b = music_body(mono, SR)
    w = int(WIN_S * SR)
    if b - a < w:
        a, b = 0, len(mono)
    starts = [a] if b - a <= w else [int(round(v)) for v in np.linspace(a, b - w, N_WIN)]
    clips = [mono[s : s + w] for s in starts]
    P = tagger.probs(clips)
    st = os.stat(path)
    per_window = {l: [round(float(v), 4) for v in P[:, i]] for i, l in enumerate(tagger.labels)}
    r = {"file": os.path.abspath(path), "size": st.st_size, "mtime": st.st_mtime, "version": VERSION, "model": MODEL,
         "windows": len(starts), "window_s": WIN_S, "window_starts_s": [round(s / SR, 2) for s in starts],
         "per_window": per_window, "scores": scores_from(per_window),
         "label_mean": {l: round(float(v), 5) for l, v in zip(tagger.labels, P.mean(axis=0)) if v >= 0.002},
         "seconds": round(time.time() - t, 1)}
    os.makedirs(CACHE, exist_ok=True)
    with open(cache_path(path), "w") as f:
        json.dump(r, f, indent=1)
    return r


def score_files(paths, verbose=True):
    """Scores for every path (cached ones without loading the model)."""
    out, todo = {}, []
    for p in paths:
        r = cached(p)
        if r:
            out[p] = r
        else:
            todo.append(p)
    if todo:
        env_setup(offline=True)
        lower_priority()
        t = time.time()
        tagger = Tagger()
        if verbose:
            print("style model loaded on the CPU in %.1f s; %d files to score" % (time.time() - t, len(todo)))
        for i, p in enumerate(todo):
            out[p] = score_file(tagger, p)
            if verbose:
                s = out[p]["scores"]
                print("[%d/%d] %-34s rock %.3f guitar %.3f electronic %.3f synth %.3f margin %+.2f rock_share %.2f (%.1f s)" % (
                    i + 1, len(todo), os.path.basename(p), s["rock"], s["guitar"], s["electronic"], s["synth"], s["margin"],
                    s["rock_share"], out[p]["seconds"]))
                sys.stdout.flush()
    return out


# ----------------------------------------------------------------------------------- pass rule

def load_cal():
    return json.load(open(CAL)) if os.path.exists(CAL) else None


def verdict(scores, cal):
    """(passes, reasons): the candidate must sound at least as much like distorted-guitar rock as the
    least rock-like original (minus a margin) and no more electronic than the most electronic one
    (plus a margin)."""
    if not cal:
        return None, ["no style calibration"]
    th = cal["thresholds"]
    why = []
    if scores["margin"] < th["margin_min"]:
        why.append("rock-vs-electronic margin %+.2f < %+.2f" % (scores["margin"], th["margin_min"]))
    if scores["rock"] + scores["guitar"] < th["rock_guitar_min"]:
        why.append("rock+guitar %.3f < %.3f" % (scores["rock"] + scores["guitar"], th["rock_guitar_min"]))
    if scores["electronic"] + scores["synth"] > th["electronic_synth_max"]:
        why.append("electronic+synth %.3f > %.3f" % (scores["electronic"] + scores["synth"], th["electronic_synth_max"]))
    if scores["rock_share"] < th["rock_share_min"]:
        why.append("rock in %.0f%% of the windows < %.0f%%" % (100 * scores["rock_share"], 100 * th["rock_share_min"]))
    return not why, why


def originals():
    return sorted(glob.glob(os.path.join(ORIGINAL, "track*.wav")))


def candidates(slots=None):
    out = []
    for d in sorted(glob.glob(os.path.join(NEW, "*"))):
        name = os.path.basename(d)
        if not os.path.isdir(d) or name == "selected" or (slots and name not in slots):
            continue
        out += sorted(glob.glob(os.path.join(d, "*.flac")))  # masters only (not norm\ or listen\)
    return out


def table(res, cal, title):
    print(title)
    print("  %-34s %6s %6s %6s %6s %6s %6s %7s %5s" % ("file", "rock", "guitar", "elec", "synth", "kit", "margin", "share", "pass"))
    for p, r in res.items():
        s = r["scores"]
        ok, _ = verdict(s, cal)
        print("  %-34s %6.3f %6.3f %6.3f %6.3f %6.3f %+6.2f %7.2f %5s" % (
            os.path.basename(p), s["rock"], s["guitar"], s["electronic"], s["synth"], s["drum_kit"], s["margin"], s["rock_share"],
            "-" if ok is None else ("yes" if ok else "NO")))


def group_stats(res):
    import numpy as np
    keys = ["rock", "guitar", "electronic", "synth", "drum_kit", "margin", "rock_share"]
    S = {k: np.array([r["scores"][k] for r in res.values()]) for k in keys}
    S["rock_guitar"] = S["rock"] + S["guitar"]
    S["electronic_synth"] = S["electronic"] + S["synth"]
    return {k: {"min": round(float(v.min()), 4), "median": round(float(np.median(v)), 4), "max": round(float(v.max()), 4)}
            for k, v in S.items()}


def cmd_download(args):
    env_setup(offline=False)
    lower_priority()
    from huggingface_hub import snapshot_download
    p = snapshot_download(MODEL, allow_patterns=["*.json", "*.safetensors", "README.md"], max_workers=2)
    print("%s -> %s" % (MODEL, p))
    return 0


def cmd_score(args):
    res = score_files(args.files)
    table(res, load_cal(), "style scores:")
    return 0


def cmd_calibrate(args):
    """Originals must read as rock, the rejected phase-B batch as electronic. Thresholds sit between
    the groups: a fraction `--keep` of the way from the rejected batch's best value to the originals'
    worst (0.5 = midway). Refused when the groups overlap on the margin."""
    orig = score_files(originals())
    rej = score_files(candidates())
    go, gr = group_stats(orig), group_stats(rej)
    k = args.keep
    sep = {"margin": go["margin"]["min"] - gr["margin"]["max"],
           "rock_guitar": go["rock_guitar"]["min"] - gr["rock_guitar"]["max"],
           "electronic_synth": gr["electronic_synth"]["min"] - go["electronic_synth"]["max"],
           "rock_share": go["rock_share"]["min"] - gr["rock_share"]["max"]}
    th = {"margin_min": round(gr["margin"]["max"] + k * sep["margin"], 3) if sep["margin"] > 0 else go["margin"]["min"],
          # The originals' level of rock and distorted guitar (a fraction of the least rock-like one), at
          # most 1.5 x the most electronic one's electronic / synth, rock in most windows. The margin
          # alone separates the groups; these stop a candidate that is neither (e.g. quiet on every label).
          "rock_guitar_min": round(go["rock_guitar"]["min"] * args.level, 4),
          "electronic_synth_max": round(go["electronic_synth"]["max"] * 1.5, 4),
          "rock_share_min": round(min(0.75, go["rock_share"]["min"] - 0.15), 2)}
    cal = {"model": MODEL, "licence": MODEL_LICENCE, "version": VERSION, "windows": N_WIN, "window_s": WIN_S,
           "created": time.strftime("%Y-%m-%d %H:%M:%S"), "keep": k, "level": args.level,
           "labels": {"rock": ROCK, "guitar": GUITAR, "electronic": ELECTRONIC, "synth": SYNTH},
           "originals": go, "rejected_batch": gr, "separation": {kk: round(v, 4) for kk, v in sep.items()},
           "thresholds": th,
           "per_file": {os.path.basename(p): r["scores"] for p, r in list(orig.items()) + list(rej.items())}}
    o_pass = [verdict(r["scores"], cal)[0] for r in orig.values()]
    r_pass = [verdict(r["scores"], cal)[0] for r in rej.values()]
    cal["check"] = {"originals_pass": int(sum(o_pass)), "originals": len(o_pass),
                    "rejected_pass": int(sum(r_pass)), "rejected": len(r_pass)}
    # How many of each group every rule fails on its own (each should catch most of the rejected batch).
    rules = {"margin_min": lambda x: x["margin"] < th["margin_min"],
             "rock_guitar_min": lambda x: x["rock"] + x["guitar"] < th["rock_guitar_min"],
             "electronic_synth_max": lambda x: x["electronic"] + x["synth"] > th["electronic_synth_max"],
             "rock_share_min": lambda x: x["rock_share"] < th["rock_share_min"]}
    cal["check"]["rejected_failing_each_rule"] = {kk: int(sum(f(r["scores"]) for r in rej.values())) for kk, f in rules.items()}
    cal["check"]["originals_failing_each_rule"] = {kk: int(sum(f(r["scores"]) for r in orig.values())) for kk, f in rules.items()}
    clean = sep["margin"] > 0 and all(o_pass) and not any(r_pass)
    cal["clean_separation"] = bool(clean)
    table(orig, cal, "originals (must pass):")
    table(rej, cal, "rejected phase-B batch (must fail):")
    print(json.dumps({kk: cal[kk] for kk in ("originals", "rejected_batch", "separation", "thresholds", "check")}, indent=1))
    if not clean and not args.write_anyway:
        print("NOT written: the groups do not separate cleanly")
        return 1
    with open(CAL, "w") as f:
        json.dump(cal, f, indent=1)
    print("calibration %s; written to %s" % ("clean" if clean else "NOT CLEAN", CAL))
    return 0 if clean else 1


def cmd_report(args):
    cal = load_cal()
    orig = {p: cached(p) for p in originals()}
    rej = {p: cached(p) for p in candidates(args.slots.split(",") if args.slots else None)}
    table({p: r for p, r in orig.items() if r}, cal, "originals:")
    table({p: r for p, r in rej.items() if r}, cal, "candidates:")
    missing = [p for p, r in list(orig.items()) + list(rej.items()) if not r]
    if missing:
        print("%d files without a current score (run `score`)" % len(missing))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("download")
    s = sub.add_parser("score")
    s.add_argument("files", nargs="+")
    c = sub.add_parser("calibrate")
    c.add_argument("--keep", type=float, default=0.5, help="margin threshold: fraction of the gap from the rejected batch's best")
    c.add_argument("--level", type=float, default=2.0 / 3.0, help="rock+guitar floor: this fraction of the least rock-like original")
    c.add_argument("--write-anyway", action="store_true", help="write the calibration even if the groups overlap")
    r = sub.add_parser("report")
    r.add_argument("--slots", default="")
    args = ap.parse_args()
    return {"download": cmd_download, "score": cmd_score, "calibrate": cmd_calibrate, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
