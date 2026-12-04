"""Screamer 2 palettes, materials, textures and skies.

256-colour set (archives ...01 / ...11):
    .COL   768 bytes, 6-bit VGA palette (as Screamer 1)
    .MLB   material table, 16-byte entries (type, record offset, max u, max v); record =
           (frame count, flat colour index, frame texel offsets...); texels 8-bit, 256-texel
           stride: texel(u, v) = mlb[offset + v * 256 + u]  (as Screamer 1)
    .WLB   the same table with smaller textures (about 0.8x: a lower-detail texture set)
    .BCK   sky panorama, 512x256 PCX (as Screamer 1)
65K-colour set (archives ...02 / ...12):
    .MLB   32-byte entries: the Screamer 1 entry, then i32 palette offset (bytes into the
           .HIC data, a multiple of 512) and three zero words. Same texel layout as the
           256-colour MLB of the same track, shifted by the longer table.
    .HIC   u32 data size, u32 count, then 256-entry palettes of 16-bit RGB565 colours
    .BCK   sky panorama, 512x256 raw RGB565
Material types as Screamer 1: 16 opaque, 64 colour 0 transparent, 128 flat colour from the
face, 160 reflection (car windows), 224 see-through (.SMG blend table); 0 = empty entry.
Car .MLB records have 128 frames (colour schemes and lamp states, see s2_cars.py).

    python -I tools\\s2\\s2_tex.py sky BCK OUT.png
    python -I tools\\s2\\s2_tex.py picture BKK OUT.png        menu / loading pictures (GRAFc)
    python -I tools\\s2\\s2_tex.py sheet ARCHIVE_DIR NAME OUT.png [--wlb]   all materials of NAME.MLB
"""

import os
import struct
import sys

import numpy as np
from PIL import Image

MAT_FLAT = 128


def load_col(path):
    """6-bit VGA palette -> (256, 3) uint8."""
    c = np.frombuffer(open(path, "rb").read()[:768], np.uint8).astype(np.int32)
    return ((c * 255 + 31) // 63).astype(np.uint8).reshape(256, 3)


def rgb565(v):
    v = np.asarray(v, np.uint32)
    r = (v >> 11) & 31
    g = (v >> 5) & 63
    b = v & 31
    return np.stack([(r * 255 + 15) // 31, (g * 255 + 31) // 63, (b * 255 + 15) // 31], -1).astype(np.uint8)


def load_hic(path):
    """Hi-colour palettes: returns (header (size, count), uint16 array of the data)."""
    d = open(path, "rb").read()
    size, count = struct.unpack_from("<2I", d, 0)
    return (size, count), np.frombuffer(d, np.uint16, size // 2, 8)


def load_bck(path):
    """Sky panorama -> RGB image 512x256 (PCX in the 256-colour set, RGB565 in the 65K set)."""
    d = open(path, "rb").read()
    # PCX: manufacturer 0x0A, RLE encoding 1, compressed (a raw RGB565 sky is exactly 256 KB
    # and may start with 0x0A too: MAP3H12).
    if d[:1] == b"\x0a" and d[2:3] == b"\x01" and len(d) != 512 * 256 * 2:
        return Image.open(path).convert("RGB")
    a = np.frombuffer(d, np.uint16, 512 * 256).reshape(256, 512)
    return Image.fromarray(rgb565(a), "RGB")


def load_bkk(path):
    """Menu / loading pictures (GFX\\GRAFc\\*.BKK): 24-byte header (char magic[4] "V652" in
    the 256-colour set, "VK56" in the 65K set; u32 palette entries (256), width, height, pixel
    bytes, 0), the palette (768 bytes 6-bit VGA / 512 bytes RGB565), then 8-bit pixels."""
    d = open(path, "rb").read()
    magic = d[:4]
    n, w, h, size = struct.unpack_from("<4I", d, 4)
    if magic == b"V652":
        pal = ((np.frombuffer(d, np.uint8, 768, 24).astype(np.int32) * 255 + 31) // 63).astype(np.uint8).reshape(256, 3)
        p = 24 + 768
    elif magic == b"VK56":
        pal = rgb565(np.frombuffer(d, np.uint16, 256, 24))
        p = 24 + 512
    else:
        raise ValueError("%s: unknown picture magic %r" % (path, magic))
    idx = np.frombuffer(d, np.uint8, w * h, p).reshape(h, w)
    return Image.fromarray(pal[idx], "RGB")


class MaterialTable:
    """A .MLB with its palette(s). entry_size 16 (256 colours, one palette) or 32 (65K, a
    palette per material). rgba(mat_offset, frame) -> (h, w, 4) uint8 texture."""

    def __init__(self, mlb_path, col_path=None, hic_path=None):
        self.mlb = open(mlb_path, "rb").read()
        self.hic = None
        self.pal = None
        if hic_path:
            self.hic = load_hic(hic_path)[1]
            self.entry = 32
        else:
            self.pal = load_col(col_path)
            self.entry = 16
        # The table ends where the first record starts.
        p, first = 0, len(self.mlb)
        while p + 16 <= len(self.mlb) and p < first:
            rec = struct.unpack_from("<i", self.mlb, p + 4)[0]
            if 0 < rec < first:
                first = rec
            p += self.entry
        self.count = first // self.entry

    def entry_at(self, mat_offset):
        t, rec, w, h = struct.unpack_from("<4i", self.mlb, mat_offset)
        pal_off = struct.unpack_from("<i", self.mlb, mat_offset + 16)[0] if self.entry == 32 else 0
        return t, rec, w, h, pal_off

    def frames(self, mat_offset):
        t, rec, w, h, _ = self.entry_at(mat_offset)
        if t == MAT_FLAT or rec <= 0:
            return []
        n = struct.unpack_from("<i", self.mlb, rec)[0]
        return list(struct.unpack_from("<%di" % n, self.mlb, rec + 8))

    def palette(self, mat_offset):
        """(256, 3) uint8 palette of a material."""
        if self.hic is None:
            return self.pal
        pal_off = self.entry_at(mat_offset)[4]
        k = pal_off // 2
        return rgb565(self.hic[k:k + 256]) if k + 256 <= len(self.hic) else np.zeros((256, 3), np.uint8)

    def indices(self, mat_offset, frame=0):
        t, rec, w, h, _ = self.entry_at(mat_offset)
        fr = self.frames(mat_offset)
        if not fr or w < 0 or h < 0:
            return None
        base = fr[min(frame, len(fr) - 1)]
        rows = []
        for v in range(h + 1):
            row = self.mlb[base + v * 256: base + v * 256 + w + 1]
            rows.append(row.ljust(w + 1, b"\0"))
        return np.frombuffer(b"".join(rows), np.uint8).reshape(h + 1, w + 1)

    def rgba(self, mat_offset, frame=0):
        idx = self.indices(mat_offset, frame)
        if idx is None:
            return None
        pal = self.palette(mat_offset)
        out = np.zeros(idx.shape + (4,), np.uint8)
        out[..., :3] = pal[idx]
        out[..., 3] = 255
        if self.entry_at(mat_offset)[0] == 64:
            out[idx == 0, 3] = 0
        return out


def contact_sheet(table, out_png, cell=160, cols=12, frame=0):
    tiles = []
    for k in range(table.count):
        off = k * table.entry
        t = table.entry_at(off)[0]
        if t == 0:
            continue
        img = table.rgba(off, frame)
        if img is None:
            continue
        tiles.append((off, t, img))
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 12)), (40, 40, 48))
    from PIL import ImageDraw
    d = ImageDraw.Draw(sheet)
    for n, (off, t, img) in enumerate(tiles):
        x, y = (n % cols) * cell, (n // cols) * (cell + 12)
        im = Image.fromarray(img, "RGBA")
        im.thumbnail((cell - 4, cell - 4))
        bg = Image.new("RGB", im.size, (255, 0, 255))
        bg.paste(im, mask=im.split()[3])
        sheet.paste(bg, (x + 2, y + 2))
        d.text((x + 2, y + cell - 1), "%d t%d %dx%d" % (off, t, img.shape[1], img.shape[0]), fill=(255, 255, 255))
    sheet.save(out_png)
    return len(tiles)


def main():
    cmd = sys.argv[1]
    if cmd == "sky":
        load_bck(sys.argv[2]).save(sys.argv[3])
    elif cmd == "picture":
        load_bkk(sys.argv[2]).save(sys.argv[3])
    elif cmd == "sheet":
        d, name, out = sys.argv[2], sys.argv[3], sys.argv[4]
        mlb = os.path.join(d, name + (".WLB" if "--wlb" in sys.argv else ".MLB"))
        hic = os.path.join(d, name + ".HIC")
        col = os.path.join(d, name + ".COL")
        table = MaterialTable(mlb, col_path=col if os.path.exists(col) else None,
                              hic_path=hic if os.path.exists(hic) else None)
        n = contact_sheet(table, out)
        print("%s: %d materials drawn (%d entries of %d bytes)" % (out, n, table.count, table.entry))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
