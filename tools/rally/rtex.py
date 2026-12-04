"""Screamer Rally material libraries (.MLB / .WLB) and palettes (.COL, .HIC), contact sheets.

256-colour set (archives MAPn1, CARS1x1, ...): as Screamer 1
    .COL  768 bytes, 6-bit VGA palette
    .MLB  table of 16-byte entries (type, record offset, max u, max v), records
          (frames, flat colour, texel offsets[frames]); texels 8-bit, stride 256
65k-colour set (archives MAPn2, CARS1x2, ...):
    .HIC  i32 palette bytes, i32 count, then palettes of 256 RGB565 colours (512 bytes each)
    .MLB  table of 32-byte entries (type, record offset, max u, max v, palette byte offset in
          the .HIC data, 0, 0, 0); records and texels as above, every material with its own
          palette
.WLB: a second library with the same table (see the plan: the dirty / weathered variant).

    python -I tools\\rally\\rtex.py sheet DIR NAME OUT.png [--wlb] [--hic]
        e.g. DIR = work\\agent_rally\\dat\\MAP11, NAME = MAP1
"""

import argparse
import os
import struct
import sys

import numpy as np

MAT_FLAT = 128


def load_col(path):
    col = np.frombuffer(open(path, "rb").read(), np.uint8)[:768].reshape(256, 3).astype(np.int32)
    return ((col * 255 + 31) // 63).astype(np.uint8)


def load_hic(path):
    """Returns an array (n palettes, 256, 3) uint8 from RGB565."""
    b = open(path, "rb").read()
    nbytes, count = struct.unpack_from("<2i", b, 0)
    raw = np.frombuffer(b, "<u2", offset=8, count=nbytes // 2).astype(np.int32)
    r = ((raw >> 11) & 31) * 255 // 31
    g = ((raw >> 5) & 63) * 255 // 63
    bb = (raw & 31) * 255 // 31
    rgb = np.stack([r, g, bb], axis=1).astype(np.uint8)
    return rgb.reshape(-1, 256, 3), count


def rgb565(raw):
    raw = raw.astype(np.int32)
    return np.stack([((raw >> 11) & 31) * 255 // 31, ((raw >> 5) & 63) * 255 // 63, (raw & 31) * 255 // 31],
                    axis=-1).astype(np.uint8)


class Library:
    """Material table of a .MLB / .WLB."""

    def __init__(self, data: bytes, hic=False):
        self.data = data
        self.entry = 32 if hic else 16
        first = struct.unpack_from("<i", data, 4)[0]
        # The table ends where the first record begins (records follow the table).
        recs = []
        k = 0
        while (k + 1) * self.entry <= len(data):
            t, rec = struct.unpack_from("<2i", data, k * self.entry)
            if k * self.entry >= first:
                break
            recs.append(k)
            k += 1
        self.count = len(recs)

    def material(self, k):
        e = self.entry
        mtype, rec, mu, mv = struct.unpack_from("<4i", self.data, k * e)
        pal = struct.unpack_from("<i", self.data, k * e + 16)[0] if e == 32 else 0
        frames, colour, offs = 0, 0, []
        if mtype != MAT_FLAT and 0 < rec <= len(self.data) - 12:
            frames, colour = struct.unpack_from("<2i", self.data, rec)
            if 1 <= frames <= 256 and rec + 8 + 4 * frames <= len(self.data):
                offs = list(struct.unpack_from("<%di" % frames, self.data, rec + 8))
        return dict(index=k, offset=k * e, type=mtype, rec=rec, w=mu + 1, h=mv + 1, palette=pal,
                    frames=frames, colour=colour, texels=offs)

    def texels(self, m, frame=0):
        if not m["texels"] or m["w"] <= 0 or m["h"] <= 0:
            return None
        base = m["texels"][min(frame, len(m["texels"]) - 1)]
        w, h = m["w"], m["h"]
        if base < 0 or base + (h - 1) * 256 + w > len(self.data):
            return None
        a = np.frombuffer(self.data, np.uint8, count=(h - 1) * 256 + w, offset=base)
        a = np.concatenate([a, np.zeros(256 - w, np.uint8)]).reshape(h, 256)[:, :w]
        return a


def image(lib, m, pal, frame=0):
    """RGBA image of a material (pal: (256,3) array, or (n,256,3) for a 65k library)."""
    t = lib.texels(m, frame)
    if t is None:
        return None
    if pal.ndim == 3:
        p = pal[min(m["palette"] // 512, len(pal) - 1)]
    else:
        p = pal
    rgb = p[t]
    alpha = np.where((t == 0) & (m["type"] == 64), 0, 255).astype(np.uint8)
    return np.dstack([rgb, alpha])


def sheet(lib, pal, out, cell=128, cols=12, title=""):
    from PIL import Image, ImageDraw
    n = lib.count
    rows = (n + cols - 1) // cols
    img = Image.new("RGB", (cols * cell, rows * (cell + 12) + 16), (40, 0, 40))
    d = ImageDraw.Draw(img)
    d.text((4, 2), title, fill=(255, 255, 255))
    for k in range(n):
        m = lib.material(k)
        x, y = (k % cols) * cell, 16 + (k // cols) * (cell + 12)
        im = image(lib, m, pal)
        if im is not None:
            pim = Image.fromarray(im, "RGBA")
            pim.thumbnail((cell - 4, cell - 4))
            bg = Image.new("RGB", pim.size, (255, 0, 255))
            bg.paste(pim, (0, 0), pim)
            img.paste(bg, (x + 2, y + 2))
        d.text((x + 2, y + cell - 2), "%d t%d %dx%d f%d" % (k, m["type"], m["w"], m["h"], m["frames"]),
               fill=(255, 255, 0))
    img.save(out)
    return img.size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sheet", "list"])
    ap.add_argument("dir")
    ap.add_argument("name")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--wlb", action="store_true")
    ap.add_argument("--hic", action="store_true")
    ap.add_argument("--cell", type=int, default=128)
    ap.add_argument("--cols", type=int, default=12)
    a = ap.parse_args()
    data = open(os.path.join(a.dir, a.name + (".WLB" if a.wlb else ".MLB")), "rb").read()
    lib = Library(data, hic=a.hic)
    if a.hic:
        pal, _ = load_hic(os.path.join(a.dir, a.name + ".HIC"))
    else:
        pal = load_col(os.path.join(a.dir, a.name + ".COL"))
    if a.cmd == "list":
        for k in range(lib.count):
            print(lib.material(k))
    else:
        print(a.out, sheet(lib, pal, a.out, cell=a.cell, cols=a.cols, title="%s %s" % (a.name, "WLB" if a.wlb else "MLB")))


if __name__ == "__main__":
    main()
