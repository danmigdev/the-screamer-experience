r"""HD sky panorama for a track: its painted 512 x 256 sky upscaled x4 with Real-ESRGAN (Upscayl),
like the HD textures of the world (tools/hd_textures.py), into <track>_skyhd.png (2048 x 1024) that
the engine loads next to the track (or --sky-hd FILE). Scene.hlsl samples it bilinearly where the
painted texels used to be point sampled; the colours, the horizon and the painted skyline stay the
track's own.

    python tools/sky_hd.py PANORAMA.png OUT_skyhd.png [--upscayl DIR] [--model NAME] [--keep DIR]

PANORAMA.png: the clean panorama `--env-dump` writes (<dump>_panorama.png): columns as the engine
maps them (512 = half the horizon; the image wraps around at its left / right edges).

Cleanup: the panorama is padded with 32 columns wrapped from the other side (and 8 rows repeated at
the top and bottom) before the network sees it and cropped after, so the seam at the image edges
stays continuous and the edges get no border artefacts; the result is blended 15 % with a bicubic
upscale (keeps the network from inventing hard texture in the flat blue) and written opaque.
"""
import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

SCALE = 4
PAD_X, PAD_Y = 32, 8
DEFAULT_UPSCAYL = os.path.join(os.path.expanduser("~"), "Downloads", "upscayl-2.15.0-win", "resources")
DEFAULT_MODEL = "digital-art-4x"


def main(argv):
    args = list(argv)
    upscayl, model, keep = DEFAULT_UPSCAYL, DEFAULT_MODEL, None
    for flag in ("--upscayl", "--model", "--keep"):
        if flag in args:
            i = args.index(flag)
            value = args[i + 1]
            del args[i:i + 2]
            if flag == "--upscayl":
                upscayl = value
            elif flag == "--model":
                model = value
            else:
                keep = value
    if len(args) != 2:
        raise SystemExit(__doc__)
    src, dst = args
    pano = np.asarray(Image.open(src).convert("RGB"))
    h, w, _ = pano.shape
    if (w, h) != (512, 256):
        raise SystemExit("expected a 512 x 256 panorama, got %dx%d" % (w, h))
    padded = np.concatenate([pano[:, -PAD_X:], pano, pano[:, :PAD_X]], axis=1)
    padded = np.concatenate([np.repeat(padded[:1], PAD_Y, axis=0), padded, np.repeat(padded[-1:], PAD_Y, axis=0)], axis=0)
    work = keep or tempfile.mkdtemp(prefix="skyhd_")
    os.makedirs(work, exist_ok=True)
    tmp_in = os.path.join(work, "pano_in.png")
    tmp_out = os.path.join(work, "pano_out.png")
    Image.fromarray(padded).save(tmp_in)
    exe = os.path.join(upscayl, "bin", "upscayl-bin.exe")
    cmd = [exe, "-i", tmp_in, "-o", tmp_out, "-s", str(SCALE), "-m", os.path.join(upscayl, "models"), "-n", model,
           "-f", "png", "-g", "0"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not os.path.exists(tmp_out):
        raise SystemExit("upscayl failed (%d): %s" % (r.returncode, r.stderr.decode(errors="replace")[-400:]))
    up = np.asarray(Image.open(tmp_out).convert("RGB")).astype(np.float32)
    up = up[PAD_Y * SCALE:(PAD_Y + h) * SCALE, PAD_X * SCALE:(PAD_X + w) * SCALE]
    bicubic = np.asarray(Image.fromarray(pano).resize((w * SCALE, h * SCALE), Image.BICUBIC)).astype(np.float32)
    out = np.clip(0.85 * up + 0.15 * bicubic, 0, 255).astype(np.uint8)
    rgba = np.concatenate([out, np.full(out.shape[:2] + (1,), 255, np.uint8)], axis=2)
    Image.fromarray(rgba, "RGBA").save(dst)
    print("%s -> %s (%dx%d, %s)" % (src, dst, w * SCALE, h * SCALE, model))


if __name__ == "__main__":
    main(sys.argv[1:])
