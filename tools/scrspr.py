r"""Screamer 2D graphics: sprite banks (.SPR), fonts (.FNT) and run-length pictures (.PKC).

    tools\.venv\Scripts\python tools\scrspr.py export [GAMEDIR] [OUTDIR] [--palette COL]

GAMEDIR defaults to work\extract\GAME, OUTDIR to work\agent_hud, the palette to
work\extract\MAP1H\MAP1.COL (every track palette shares the HUD colours 0..127).
Writes PNG previews of every sprite, font and picture for inspection; nothing derived
from the game data is ever committed.

Formats (STARTH.EXE: font loader / text drawing sub_025020, sprite drawing sub_025AF0,
picture drawing sub_0102B0; the hi-res set is 640x400):

.SPR  u32 count, u32 pixel bytes, count x 20 bytes (i32 dx, i32 dy, u32 w, u32 h,
      u32 offset into the pixel block), then the pixel block: w*h raw palette indices
      per sprite, 0 = transparent. (dx, dy) is added to the draw position.
.FNT  u8 fonts-1; per font 12 bytes (u32 height, u32 first character, u32 count); then
      the character tables of all fonts back to back, 8 bytes per character (u32 width,
      u32 offset into the pixel block, in bytes); u32 pixel block size; pixel block.
      A character is height rows of ceil(width/2) bytes, two pixels per byte, high
      nibble first; a nibble is a shade 1..15 (0 = transparent) drawn as palette index
      colour*16 + shade, so each text colour is one 16-entry ramp of the palette.
      Characters advance by width + 2.
.PKC  a full-screen overlay (640 wide in hi-res): a stream of i32; a negative value skips
      that many pixels (transparent), a positive value is followed by that many palette
      indices. The stream ends with the data.
.MMP  (per track, MAPnH\MAPn.MMP; loader sub_04CAE4, relocation sub_04CB4C) spatial grid of
      256 x 256 cells of 8192 units (32 m), cell = (coordinate + 0x100000) >> 13: 256 row
      offsets (i32, -1 = empty row), each row 256 cell offsets (-1 = empty), offsets from
      the file start; a cell is 5 list offsets (0 = none) + 5 counts. List 3 holds the walls
      the radar draws (sub_01057C): 28-byte records, i32 x0, z0, x1, z1 at +12. A wall is
      listed in every cell it crosses.
"""

import os
import struct
import sys

import numpy as np
from PIL import Image

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SCREEN_W = 640


def load_palette(path):
    col = open(path, "rb").read()
    pal = np.array([(c * 255 + 31) // 63 for c in col[:768]], np.uint8).reshape(256, 3)
    return pal


def read_spr(path):
    """-> list of dict(dx, dy, w, h, idx: HxW uint8 palette indices, 0 = transparent)."""
    b = open(path, "rb").read()
    count, size = struct.unpack_from("<2I", b, 0)
    base = 8 + 20 * count
    out = []
    for k in range(count):
        dx, dy, w, h, off = struct.unpack_from("<2i3I", b, 8 + 20 * k)
        px = np.frombuffer(b, np.uint8, w * h, base + off).reshape(h, w) if w * h else np.zeros((h, w), np.uint8)
        out.append(dict(dx=dx, dy=dy, w=w, h=h, idx=px.copy()))
    return out


def read_fnt(path):
    """-> list of fonts: dict(height, first, chars=[HxW uint8 shades 0..15])."""
    b = open(path, "rb").read()
    n = b[0] + 1
    heads = [struct.unpack_from("<3I", b, 1 + 12 * i) for i in range(n)]
    o = 1 + 12 * n
    tables = []
    for h, first, cnt in heads:
        tables.append([struct.unpack_from("<2I", b, o + 8 * k) for k in range(cnt)])
        o += 8 * cnt
    size = struct.unpack_from("<I", b, o)[0]
    pix = b[o + 4:o + 4 + size]
    fonts = []
    for (h, first, cnt), table in zip(heads, tables):
        chars = []
        for w, off in table:
            stride = (w + 1) // 2
            raw = np.frombuffer(pix, np.uint8, stride * h, off).reshape(h, stride)
            sh = np.empty((h, stride * 2), np.uint8)
            sh[:, 0::2] = raw >> 4
            sh[:, 1::2] = raw & 15
            chars.append(sh[:, :w].copy())
        fonts.append(dict(height=h, first=first, chars=chars))
    return fonts


def read_pkc(path, width=SCREEN_W):
    """-> (idx HxW uint8, mask HxW bool) of a full-screen run-length picture."""
    b = open(path, "rb").read()
    o = 0
    pos = 0
    runs = []
    while o + 4 <= len(b):
        n = struct.unpack_from("<i", b, o)[0]
        o += 4
        if n < 0:
            pos -= n
        else:
            runs.append((pos, b[o:o + n]))
            pos += n
            o += n
    height = (pos + width - 1) // width
    idx = np.zeros(width * height, np.uint8)
    mask = np.zeros(width * height, bool)
    for p, data in runs:
        idx[p:p + len(data)] = np.frombuffer(data, np.uint8)
        mask[p:p + len(data)] = True
    return idx.reshape(height, width), mask.reshape(height, width)


def read_mmp_walls(path, lst=3):
    """-> sorted unique wall segments (x0, z0, x1, z1) in game units from a track .MMP."""
    b = open(path, "rb").read()

    def i32(o):
        return struct.unpack_from("<i", b, o)[0]

    walls = set()
    for zi in range(256):
        row = i32(4 * zi)
        if row == -1:
            continue
        for xi in range(256):
            cell = i32(row + 4 * xi)
            if cell == -1:
                continue
            ptr, cnt = i32(cell + 4 * lst), i32(cell + 0x14 + 4 * lst)
            if not ptr:
                continue
            for k in range(max(0, cnt)):
                walls.add(struct.unpack_from("<4i", b, ptr + 0x1C * k + 12))
    return sorted(walls)


def to_rgba(idx, pal, mask=None):
    rgba = np.zeros(idx.shape + (4,), np.uint8)
    rgba[..., :3] = pal[idx]
    rgba[..., 3] = np.where(idx > 0 if mask is None else mask, 255, 0)
    return rgba


def font_rgba(shades, pal, colour):
    """Character shades -> RGBA in one text colour (ramp colour*16 + shade)."""
    rgba = np.zeros(shades.shape + (4,), np.uint8)
    rgba[..., :3] = pal[(colour * 16 + shades) & 255]
    rgba[..., 3] = np.where(shades > 0, 255, 0)
    return rgba


def sheet(images, cols=16, pad=4, bg=(40, 0, 40, 255)):
    """Grid preview of RGBA images on a magenta-ish background."""
    if not images:
        return Image.new("RGBA", (1, 1), bg)
    cw = max(i.shape[1] for i in images) + pad
    ch = max(i.shape[0] for i in images) + pad
    rows = (len(images) + cols - 1) // cols
    out = Image.new("RGBA", (cols * cw, rows * ch), bg)
    for k, im in enumerate(images):
        tile = Image.fromarray(im, "RGBA")
        out.alpha_composite(tile, ((k % cols) * cw + pad // 2, (k // cols) * ch + pad // 2))
    return out


def export(game_dir, out_dir, pal_path):
    os.makedirs(out_dir, exist_ok=True)
    pal = load_palette(pal_path)
    for suffix in ("H", "L"):
        spr = read_spr(os.path.join(game_dir, "GAME%s.SPR" % suffix))
        sdir = os.path.join(out_dir, "spr%s" % suffix)
        os.makedirs(sdir, exist_ok=True)
        imgs = []
        for k, s in enumerate(spr):
            rgba = to_rgba(s["idx"], pal)
            imgs.append(rgba)
            if s["w"] and s["h"]:
                Image.fromarray(rgba, "RGBA").save(os.path.join(sdir, "%02d.png" % k))
        sheet(imgs, cols=8).save(os.path.join(out_dir, "GAME%s_spr.png" % suffix))
        with open(os.path.join(out_dir, "GAME%s_spr.txt" % suffix), "w") as f:
            for k, s in enumerate(spr):
                f.write("%2d dx %4d dy %4d  %3dx%3d\n" % (k, s["dx"], s["dy"], s["w"], s["h"]))
        fonts = read_fnt(os.path.join(game_dir, "GAME%s.FNT" % suffix))
        for i, fnt in enumerate(fonts):
            for colour in (2, 4, 5, 7, 1):
                imgs = [font_rgba(c, pal, colour) for c in fnt["chars"]]
                sheet(imgs, cols=16).save(os.path.join(out_dir, "GAME%s_font%d_c%d.png" % (suffix, i, colour)))
        with open(os.path.join(out_dir, "GAME%s_fnt.txt" % suffix), "w") as f:
            for i, fnt in enumerate(fonts):
                f.write("font %d height %d first %d count %d widths %s\n" % (
                    i, fnt["height"], fnt["first"], len(fnt["chars"]), [c.shape[1] for c in fnt["chars"]]))
    for name in sorted(os.listdir(game_dir)):
        if name.upper().endswith(".PKC"):
            width = SCREEN_W if name.upper().endswith("H.PKC") else 320
            idx, mask = read_pkc(os.path.join(game_dir, name), width)
            Image.fromarray(to_rgba(idx, pal, mask), "RGBA").save(
                os.path.join(out_dir, os.path.splitext(name)[0] + ".png"))
            ys, xs = np.nonzero(mask)
            print("%-14s %dx%d, opaque box x %d..%d y %d..%d" % (
                name, idx.shape[1], idx.shape[0], xs.min(), xs.max(), ys.min(), ys.max()) if len(xs) else name)
    print("previews written to", out_dir)


def main():
    args = [a for a in sys.argv[1:]]
    if not args or args[0] != "export":
        print(__doc__)
        return 1
    pal = os.path.join(ROOT, "work", "extract", "MAP1H", "MAP1.COL")
    if "--palette" in args:
        i = args.index("--palette")
        pal = args[i + 1]
        del args[i:i + 2]
    game_dir = args[1] if len(args) > 1 else os.path.join(ROOT, "work", "extract", "GAME")
    out_dir = args[2] if len(args) > 2 else os.path.join(ROOT, "work", "agent_hud")
    export(game_dir, out_dir, pal)
    return 0


if __name__ == "__main__":
    sys.exit(main())
