r"""New music for OpenScreamer RTX with ACE-Step 1.5 (MIT code and weights), from text only.

Runs in ACE-Step's own venv (created by `uv sync` in work\agent_music\acestep\code, see the plan):

    set PY=work\agent_music\acestep\venv\Scripts\python.exe
    %PY% tools\gen_music.py check        imports, CUDA visible (no GPU work), weights, VRAM estimate
    %PY% tools\gen_music.py download     weights from Hugging Face -> work\agent_music\acestep\checkpoints
    %PY% tools\gen_music.py plan [opts]  the jobs that `generate` would run (dry run, no model)
    %PY% tools\gen_music.py generate [--slots map1,map2] [--candidates 4] [--duration 240]
                                     [--model turbo|sft] [--lm 0.6B|1.7B|none] [--seed 1000]
                                     [--variant main|tags|heavy] [--lyrics instrumental|riff|loop]
                                     [--lm-cfg 2.0] [--batch NAME] [--tag TAG]

Style: the originals are 1990s instrumental HARD ROCK with heavy distorted electric guitars (power
chords, palm-muted riffs, guitar leads and solos), bass guitar and a live rock drum kit (the user's
ear; the first batch was prompted as "electronic rock / techno" from spectrograms and came out as
electronic music: all 54 rejected). Captions (`briefs/notes.json`: `prompt` = variant `main`,
`prompt_variants.tags`, `prompt_variants.heavy`) describe style, instruments and feel; tempo and
key go in the metadata fields, as ACE-Step's docs advise. The LM negative prompt (it replaces the
caption in the LM's unconditional pass, `--lm-cfg` sets the guidance) lists what to stay away from:
synths, electronic / dance music, drum machines, vocals. `--lyrics riff` gives instrumental section
tags in guitar terms (main riff, lead guitar, stop hits, guitar solo), matching the caption.

Prompts come from the style briefs (work\agent_music\briefs\trackNN.json, written by
tools/music_analysis.py from the user's CD tracks): text in musical terms only (genre, tempo, key,
instruments, structure, energy). No audio is given to the model: no reference / source audio,
no audio codes from the originals, no fine-tuning. The briefs name no composer.

Shared machine: the process lowers itself to below-normal priority (never raises it) and uses at
most 4 CPU threads; `check` and `plan` never touch the GPU.

Slots follow what the original game plays where (STARTH.EXE CD_TRACKS): title, menu, map1..map6.
Each candidate is written to work\agent_music\new\<slot>\<slot>_c<k>_s<seed>.flac (48 kHz) with a
JSON sidecar (prompt, seed, model, parameters, licence). tools/music_check.py then checks,
normalises and selects them into work\agent_music\new\selected\ (what `--music new` plays).

Licence: ACE-Step 1.5 code MIT (github.com/ACE-Step/ACE-Step-1.5), weights MIT (Hugging Face
ACE-Step/Ace-Step1.5: DiT turbo, VAE, Qwen3-Embedding-0.6B text encoder, 5Hz LM 1.7B;
ACE-Step/acestep-v15-sft; ACE-Step/acestep-5Hz-lm-0.6B). The model card states the output may be
used commercially; the MIT licence puts no condition on generated audio.
"""

import argparse
import glob
import json
import os
import subprocess
import sys
import time

# Shared machine: at most 4 CPU threads per process (before numpy / torch load).
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_MAX_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "4")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AM = os.path.join(ROOT, "work", "agent_music")
ACE = os.path.join(AM, "acestep")
CKPT = os.path.join(ACE, "checkpoints")
BRIEFS = os.path.join(AM, "briefs")
NEW = os.path.join(AM, "new")

REPOS = [  # (Hugging Face repo, sub-directory of the checkpoints dir)
    ("ACE-Step/Ace-Step1.5", ""),  # acestep-v15-turbo, vae, Qwen3-Embedding-0.6B, acestep-5Hz-lm-1.7B
    ("ACE-Step/acestep-v15-sft", "acestep-v15-sft"),
    ("ACE-Step/acestep-5Hz-lm-0.6B", "acestep-5Hz-lm-0.6B"),
]
MODELS = {"turbo": "acestep-v15-turbo", "sft": "acestep-v15-sft"}
LMS = {"1.7B": "acestep-5Hz-lm-1.7B", "0.6B": "acestep-5Hz-lm-0.6B", "none": None}
SLOT_ORDER = ["title", "menu", "map1", "map2", "map3", "map4", "map5", "map6"]
# Per-slot wording added to the brief's prompt (two slots share one original's style).
SLOT_HINT = {
    "title": "title theme, bold anthemic opening guitar riff",
    "menu": "menu music, steady hard-rock groove, loops smoothly",
}
DEFAULT_DURATION = {}  # every slot full length (240 s): the title music also loops in the attract mode
# LM negative prompt: the originals are guitar hard rock, the first batch drifted to electronic music.
# ("acoustic" alone is not listed: the drums should sound like an acoustic kit.)
NEGATIVE = ("electronic dance music, techno, EDM, trance, house music, synth-pop, synthesizer lead, synth bass, synth pads, "
            "arpeggiated synthesizers, drum machine, four-on-the-floor dance beat, electronic textures, vocals, singing, rap, "
            "spoken words, choir, orchestral, acoustic guitar, piano, lo-fi, ambient, slow ballad")
VARIANTS = ("main", "tags", "heavy")
# `--lyrics loop` (first batch, run 2): instrumental section tags (no words to sing) for a race loop.
LOOP_LYRICS = ("[Intro - full energy]\n\n[Main Riff]\n\n[Lead Melody]\n\n[Main Riff]\n\n[Breakdown]\n\n[Main Riff]\n\n"
               "[Guitar Solo]\n\n[Main Riff]\n\n[Outro - main riff]")
# `--lyrics riff`: the same race-loop shape in guitar terms, consistent with the hard-rock captions
# (ACE-Step's docs: section tags and caption should name the same instruments): full energy from the
# first bar, the palm-muted main riff returning, a lead-guitar melody, stop hits, a guitar solo,
# ending on the riff rather than a long fade.
RIFF_LYRICS = ("[Intro - heavy guitar riff]\n\n[Main Riff - palm-muted guitars]\n\n[Lead Guitar Melody]\n\n"
               "[Main Riff - palm-muted guitars]\n\n[Breakdown - stop hits]\n\n[Guitar Solo]\n\n"
               "[Lead Guitar Melody - harmonized]\n\n[Main Riff - palm-muted guitars]\n\n[Outro - main riff]")
LYRICS = {"instrumental": "[Instrumental]", "loop": LOOP_LYRICS, "riff": RIFF_LYRICS}
CAPTION_MAX = 500  # ACE-Step: caption < 512 characters (text encoder: 256 tokens)
LICENCE = {"model": "ACE-Step 1.5", "code": "MIT", "weights": "MIT",
           "output": "MIT model, no condition on generated audio; model card: commercial use allowed"}


def lower_priority():
    """Below-normal priority for this process: the machine is shared (other agents, the desktop).
    Never raised: an earlier run was started at high priority by hand; that is not done any more."""
    try:
        import psutil
        p = psutil.Process()
        if os.name == "nt":
            if p.nice() in (psutil.NORMAL_PRIORITY_CLASS, psutil.ABOVE_NORMAL_PRIORITY_CLASS,
                            psutil.HIGH_PRIORITY_CLASS, psutil.REALTIME_PRIORITY_CLASS):
                p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        elif p.nice() < 10:
            p.nice(10)
    except Exception as e:  # noqa: BLE001
        print("could not lower the process priority: %r" % e)


def env_setup(offline):
    os.environ["ACESTEP_CHECKPOINTS_DIR"] = CKPT
    os.environ["HF_HOME"] = os.path.join(ACE, "hf-home")
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
    if offline:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"


def dir_size(p):
    t = 0
    for dp, _, fs in os.walk(p):
        for f in fs:
            t += os.path.getsize(os.path.join(dp, f))
    return t


def card_license(path):
    readme = os.path.join(path, "README.md")
    if not os.path.exists(readme):
        return "?"
    with open(readme, encoding="utf-8", errors="replace") as f:
        head = f.read(4000)
    for line in head.splitlines():
        if line.strip().lower().startswith("license:"):
            return line.split(":", 1)[1].strip()
    return "?"


def nvidia_smi():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20).stdout.strip()
        name, total, used = [x.strip() for x in out.splitlines()[0].split(",")]
        return name, float(total) / 1024.0, float(used) / 1024.0
    except Exception as e:  # noqa: BLE001
        return "nvidia-smi failed: %s" % e, 0.0, 0.0


class VramPoll:
    """Device-wide memory in use (nvidia-smi, every `period` s, all processes incl. the desktop):
    the peak since the last reset. torch's own peak counts this process's allocations only."""

    def __init__(self, period=0.5):
        import threading
        self.peak, self.period, self.stop = 0.0, period, threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        while not self.stop.is_set():
            used = nvidia_smi()[2]
            self.peak = max(self.peak, used)
            self.stop.wait(self.period)

    def reset(self):
        self.peak = nvidia_smi()[2]


# ----------------------------------------------------------------------------------- commands

def cmd_check(args):
    env_setup(offline=True)
    ok = True
    print("python %s" % sys.version.split()[0])
    # CUDA visibility in a separate process: is_available / device_count only, no context, no
    # allocation. The imports below run with the GPU hidden, so that no library initialises it.
    probe = subprocess.run([sys.executable, "-c", "import torch; print(torch.__version__, torch.version.cuda, "
                            "torch.cuda.is_available(), torch.cuda.device_count())"], capture_output=True, text=True)
    fields = probe.stdout.split()
    print("torch %s, built for CUDA %s; CUDA visible: %s, devices: %s" % tuple((fields + ["?"] * 4)[:4]))
    ok &= len(fields) >= 3 and fields[2] == "True"
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    t = time.time()
    name, total, used = nvidia_smi()
    print("GPU (nvidia-smi): %s, %.1f GB total, %.1f GB in use now" % (name, total, used))
    try:
        from acestep.handler import AceStepHandler  # noqa: F401
        from acestep.inference import GenerationConfig, GenerationParams, generate_music  # noqa: F401
        from acestep.llm_inference import LLMHandler  # noqa: F401
        import acestep.gpu_config as gc
        print("acestep imports OK (%.1f s)" % (time.time() - t))
    except Exception as e:  # noqa: BLE001
        print("acestep import FAILED: %r" % e)
        return 1
    print("weights in %s:" % CKPT)
    need = ["acestep-v15-turbo", "vae", "Qwen3-Embedding-0.6B", "acestep-5Hz-lm-1.7B", "acestep-v15-sft", "acestep-5Hz-lm-0.6B"]
    for d in need:
        p = os.path.join(CKPT, d)
        present = os.path.isdir(p) and any(f.endswith(".safetensors") for _, _, fs in os.walk(p) for f in fs)
        lic = card_license(p) if present else "-"
        print("  %-24s %s %6.2f GB  card licence: %s" % (d, "ok     " if present else "MISSING", dir_size(p) / 1e9 if present else 0, lic))
        ok &= present
    print("  main repo card licence: %s" % card_license(CKPT))
    tier = gc.get_gpu_tier(total) if total else "?"
    print("ACE-Step GPU tier for %.1f GB: %s" % (total, tier))
    if tier in gc.GPU_TIER_CONFIGS:
        cfg = gc.GPU_TIER_CONFIGS[tier]
        print("  tier config: LM %s, offload_to_cpu %s, quantization %s, max duration with LM %s s, batch %s" % (
            cfg.get("recommended_lm_model"), cfg.get("offload_to_cpu_default"), cfg.get("quantization_default"),
            cfg.get("max_duration_with_lm"), cfg.get("max_batch_size_with_lm")))
    mv, lv, iv = gc.MODEL_VRAM, gc.LM_VRAM, gc.DIT_INFERENCE_VRAM_PER_BATCH
    base = mv["dit_turbo"] + mv["vae"] + mv["text_encoder"] + mv["cuda_context"]
    for lm in ("none", "0.6B", "1.7B"):
        lmv = 0.0 if lm == "none" else lv[lm]["weights"] + lv[lm]["kv_cache_4k"]
        print("  VRAM estimate (bf16, no offload), DiT 2B + LM %-4s: %.1f GB (+%.1f GB per batch item)" % (
            lm, base + lmv, iv["turbo"]))
    print("check %s" % ("passed" if ok else "FAILED"))
    return 0 if ok else 1


def cmd_download(args):
    env_setup(offline=False)
    from huggingface_hub import snapshot_download
    for repo, sub in REPOS:
        if args.only and sub not in args.only.split(","):
            continue
        t = time.time()
        p = snapshot_download(repo_id=repo, local_dir=os.path.join(CKPT, sub) if sub else CKPT, max_workers=4)
        print("%s -> %s (%.0f s)" % (repo, p, time.time() - t))
    return 0


def load_jobs(args):
    briefs = sorted(glob.glob(os.path.join(BRIEFS, "track*.json")))
    if not briefs:
        raise SystemExit("no briefs in %s: run tools/music_analysis.py first" % BRIEFS)
    by_slot = {}
    for b in briefs:
        r = json.load(open(b))
        for slot in r.get("game_use", []):
            by_slot[slot] = r
    slots = args.slots.split(",") if args.slots else [s for s in SLOT_ORDER if s in by_slot]
    jobs = []
    for si, slot in enumerate(slots):
        if slot not in by_slot:
            raise SystemExit("no brief for slot %s" % slot)
        r = by_slot[slot]
        notes = r.get("notes", {})
        if args.variant == "main":
            prompt = notes.get("slot_prompts", {}).get(slot) or r["prompt"]
        else:
            prompt = notes.get("prompt_variants", {}).get(args.variant)
            if not prompt:
                raise SystemExit("brief %s has no prompt variant '%s' (briefs/notes.json, prompt_variants)" % (r["track"], args.variant))
        if slot in SLOT_HINT and slot not in prompt:
            prompt = prompt + ", " + SLOT_HINT[slot]
        if args.caption_add:  # a variant: more musical description, e.g. how the bass should move
            prompt = prompt + ", " + args.caption_add
        if len(prompt) > CAPTION_MAX:
            print("warning: %s caption cut from %d to %d characters" % (slot, len(prompt), CAPTION_MAX))
        terms = (NEGATIVE + (", " + notes["negative"] if notes.get("negative") else "")
                 + (", " + args.negative_add if args.negative_add else "")).split(",")
        negative = ", ".join(dict.fromkeys(t.strip() for t in terms if t.strip()))
        bpm = int(round(notes.get("bpm", r["tempo"]["bpm"])))
        if args.bpm:  # the LM's codes drift from some tempos (0.6B: 155 asked, about 150 played): aim off
            prompt = prompt.replace("%d bpm" % bpm, "%d bpm" % args.bpm)  # old captions named the tempo
        key = notes.get("keyscale") or "%s %s" % (r["key"]["tonic"], r["key"]["mode"])
        duration = args.duration or DEFAULT_DURATION.get(slot, 240)
        for k in range(args.candidates):
            seed = args.seed + 1000 * SLOT_ORDER.index(slot) + k if slot in SLOT_ORDER else args.seed + 100 * si + k
            jobs.append({"slot": slot, "candidate": k, "seed": seed, "style_brief": r["track"],
                         "caption": prompt[:CAPTION_MAX], "variant": args.variant, "batch": args.batch,
                         "bpm": bpm, "bpm_prompt": args.bpm or bpm, "keyscale": key, "timesignature": "4",
                         "duration": float(duration), "negative": negative})
    return jobs


def cmd_plan(args):
    jobs = load_jobs(args)
    for j in jobs:
        print("%-6s c%d seed %-5d %3d bpm %-9s %4.0f s  brief %s  variant %s  (%d chars)\n        %s" % (
            j["slot"], j["candidate"], j["seed"], j["bpm_prompt"], j["keyscale"], j["duration"], j["style_brief"], j["variant"],
            len(j["caption"]), j["caption"]))
    if jobs:
        print("negative (LM, cfg %.1f): %s" % (args.lm_cfg, jobs[0]["negative"]))
        print("lyrics field (--lyrics %s):\n%s" % (args.lyrics, LYRICS[args.lyrics]))
    print("%d jobs, model %s, LM %s, batch %s" % (len(jobs), MODELS[args.model], LMS[args.lm], args.batch))
    return 0


def cmd_generate(args):
    env_setup(offline=True)
    import numpy as np
    import soundfile as sf
    import torch
    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationConfig, GenerationParams, generate_music
    from acestep.llm_inference import LLMHandler

    jobs = load_jobs(args)
    if not torch.cuda.is_available():
        raise SystemExit("CUDA not available")
    torch.set_num_threads(int(os.environ["OMP_NUM_THREADS"]))
    baseline = nvidia_smi()[2]
    poll = VramPoll()
    print("GPU memory in use before loading: %.2f GB" % baseline)
    t0 = time.time()
    dit = AceStepHandler()
    # ACE-Step keeps timing estimates under <cwd>\.cache: keep them with the model instead.
    dit._progress_estimates_path = os.path.join(ACE, ".cache", "progress_estimates.json")
    msg, ok = dit.initialize_service(project_root=os.path.join(ACE, "code"), config_path=MODELS[args.model], device="cuda",
                                     offload_to_cpu=args.offload, quantization=args.quantization or None)
    print(msg)
    if not ok:
        return 1
    llm = None
    if LMS[args.lm]:
        llm = LLMHandler()
        msg, ok = llm.initialize(checkpoint_dir=CKPT, lm_model_path=LMS[args.lm], backend="pt", device="cuda",
                                 offload_to_cpu=args.offload)
        print(msg)
        if not ok:
            return 1
    print("models loaded in %.0f s; GPU memory in use %.2f GB (peak %.2f)" % (time.time() - t0, nvidia_smi()[2], poll.peak))
    turbo = args.model == "turbo"
    tag = args.tag if args.tag is not None else "-".join(
        (["sft"] if not turbo else []) + (["lm" + args.lm.replace(".", "").replace("B", "")] if args.lm != "0.6B" else [])
        + ([args.variant] if args.variant != "main" else []) + ([args.lyrics] if args.lyrics != "instrumental" else []))
    lyrics = LYRICS[args.lyrics]
    log_path = os.path.join(NEW, "generation_log.jsonl")
    done = 0
    for j in jobs:
        out_dir = os.path.join(NEW, j["slot"])
        os.makedirs(out_dir, exist_ok=True)
        base = os.path.join(out_dir, "%s%s_c%d_s%d" % (j["slot"], "_" + tag if tag else "", j["candidate"], j["seed"]))
        if os.path.exists(base + ".flac") and not args.overwrite:
            print("skip (exists) %s" % base)
            continue
        torch.cuda.reset_peak_memory_stats()
        poll.reset()
        params = GenerationParams(
            task_type="text2music", caption=j["caption"], lyrics=lyrics, instrumental=True,
            bpm=j["bpm_prompt"], keyscale=j["keyscale"], timesignature=j["timesignature"], duration=j["duration"],
            vocal_language="unknown", seed=j["seed"],
            inference_steps=args.steps or (8 if turbo else 50), guidance_scale=1.0 if turbo else args.guidance,
            shift=3.0 if turbo else 1.0,
            thinking=llm is not None, use_cot_caption=False, use_cot_metas=False, use_cot_language=False,
            lm_negative_prompt=j["negative"], lm_temperature=args.lm_temperature, lm_cfg_scale=args.lm_cfg,
            enable_normalization=True, normalization_db=-1.0)
        config = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[j["seed"]], audio_format="flac")
        t = time.time()
        try:
            res = generate_music(dit, llm, params, config, save_dir=None)
            err = None if res.success and res.audios else (res.error or res.status_message)
        except Exception as e:  # noqa: BLE001  (e.g. CUDA out of memory: log it and go on)
            res, err = None, repr(e)
            torch.cuda.empty_cache()
        vram = {"torch_peak_allocated_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2),
                "torch_peak_reserved_gb": round(torch.cuda.max_memory_reserved() / 2**30, 2),
                "device_peak_used_gb": round(poll.peak, 2), "device_used_before_load_gb": round(baseline, 2)}
        side = dict(j)
        side.update({"file": os.path.basename(base) + ".flac", "model": MODELS[args.model], "lm": LMS[args.lm],
                     "lyrics": lyrics, "steps": params.inference_steps, "guidance": params.guidance_scale,
                     "shift": params.shift, "lm_temperature": params.lm_temperature, "lm_cfg_scale": params.lm_cfg_scale,
                     "offload_to_cpu": args.offload, "quantization": args.quantization or None,
                     "generation_seconds": round(time.time() - t, 1), "vram": vram, "licence": LICENCE,
                     "conditioning": "text and metadata only (no reference audio, no audio codes, no fine-tuning)",
                     "created": time.strftime("%Y-%m-%d %H:%M:%S")})
        if err:
            side["error"] = err
            print("FAILED %s: %s  (%s)" % (base, err, vram))
            with open(log_path, "a") as f:
                f.write(json.dumps(side, default=str) + "\n")
            continue
        a = res.audios[0]
        wav = a["tensor"].float().cpu().numpy().T  # [samples, channels]
        sr = int(a.get("sample_rate", 48000))
        sf.write(base + ".flac", np.clip(wav, -1.0, 1.0), sr, subtype="PCM_24")
        side.update({"sample_rate": sr, "seconds": round(len(wav) / sr, 2),
                     "time_costs": {k: round(float(v), 2) for k, v in (res.extra_outputs or {}).get("time_costs", {}).items()
                                    if isinstance(v, (int, float))},
                     "lm_metadata": res.extra_outputs.get("lm_metadata") if res.extra_outputs else None})
        with open(base + ".json", "w") as f:
            json.dump(side, f, indent=1, default=str)
        with open(log_path, "a") as f:
            f.write(json.dumps(side, default=str) + "\n")
        done += 1
        el = time.time() - t
        print("%s  %.1f s audio in %.1f s (%.1f s per minute of audio); VRAM torch peak %.2f GB alloc / %.2f GB reserved, "
              "device peak %.2f GB" % (base, len(wav) / sr, el, el * 60.0 / max(1e-6, len(wav) / sr),
                                       vram["torch_peak_allocated_gb"], vram["torch_peak_reserved_gb"], vram["device_peak_used_gb"]))
        sys.stdout.flush()
    poll.stop.set()
    print("%d candidates written in %.0f s" % (done, time.time() - t0))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    d = sub.add_parser("download")
    d.add_argument("--only", default="", help="comma list of sub-directories ('' = main repo)")
    for name in ("plan", "generate"):
        g = sub.add_parser(name)
        g.add_argument("--slots", default="", help="comma list of %s (default all)" % ",".join(SLOT_ORDER))
        g.add_argument("--candidates", type=int, default=4)
        g.add_argument("--duration", type=float, default=0.0, help="seconds (default 240)")
        g.add_argument("--seed", type=int, default=1000)
        g.add_argument("--model", choices=sorted(MODELS), default="turbo")
        g.add_argument("--lm", choices=sorted(LMS), default="0.6B", help="5Hz LM (default 0.6B: ACE-Step's choice for 12 GB)")
        g.add_argument("--steps", type=int, default=0, help="diffusion steps (default 8 turbo, 50 sft)")
        g.add_argument("--guidance", type=float, default=7.0, help="CFG for the sft model")
        g.add_argument("--lm-temperature", type=float, default=0.85)
        g.add_argument("--no-offload", dest="offload", action="store_false", help="keep every model on the GPU (default: idle models offloaded to the CPU)")
        g.add_argument("--quantization", default="", help="e.g. int8_weight_only (less VRAM)")
        g.add_argument("--lyrics", choices=sorted(LYRICS), default="instrumental",
                       help="lyrics field: '[Instrumental]', 'riff' (instrumental section tags in guitar terms for a "
                            "loopable race structure) or 'loop' (the first batch's section tags)")
        g.add_argument("--variant", choices=VARIANTS, default="main",
                       help="caption: main (prose), tags (genre-vocabulary tags) or heavy (prose, guitar / metal terms repeated)")
        g.add_argument("--lm-cfg", type=float, default=2.0, help="LM classifier-free guidance (ACE-Step default 2.0): "
                                                                 "how hard the negative prompt pushes away")
        g.add_argument("--batch", default="", help="batch label kept in the sidecar (the listening page groups by it)")
        g.add_argument("--tag", default=None, help="file-name tag after the slot (default from model / LM: '', sft, lm17)")
        g.add_argument("--caption-add", default="", help="text appended to the brief's prompt (musical terms only)")
        g.add_argument("--bpm", type=int, default=0, help="tempo given to the model (the checks keep the brief's tempo)")
        g.add_argument("--negative-add", default="", help="terms appended to the LM negative prompt")
        g.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()
    lower_priority()
    return {"check": cmd_check, "download": cmd_download, "plan": cmd_plan, "generate": cmd_generate}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
