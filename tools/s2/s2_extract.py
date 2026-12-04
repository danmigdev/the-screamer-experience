"""Screamer 2 (1996): extraction and inventory of the user's copy, as DATA only.

Nothing found in the game files is executed: the zip is unpacked with path checks, the CD
image is read as raw sectors (ISO 9660 on the data track), the files are only listed.

    python -I tools\\s2\\s2_extract.py unzip ZIP OUTDIR          safe unzip (no absolute / .. paths)
    python -I tools\\s2\\s2_extract.py cue CUE                   tracks of a .cue (data vs audio)
    python -I tools\\s2\\s2_extract.py iso CUE OUTDIR [--list]   files of the data track (ISO 9660)
    python -I tools\\s2\\s2_extract.py audio CUE OUTDIR          audio tracks as .wav (CD-DA, 44.1 kHz)
    python -I tools\\s2\\s2_extract.py inventory DIR [--csv OUT] sizes, magic numbers, kinds

Cue sheet: FILE "x.bin" BINARY, TRACK nn MODE1/2352 | MODE2/2352 | AUDIO, INDEX 01 mm:ss:ff
(75 frames per second, 2352 bytes per raw sector). A MODE1/2352 sector has 16 bytes of sync
and header before its 2048 data bytes (MODE2 form 1: 24).
"""

import argparse
import os
import re
import struct
import sys
import zipfile
from collections import Counter

RAW = 2352


# ---------------------------------------------------------------------------------- unzip

def safe_unzip(zip_path, out_dir):
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    n = skipped = 0
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            parts = [p for p in name.split("/") if p]
            if not parts or name.startswith("/") or ":" in parts[0] or any(p in (".", "..") for p in parts):
                print("  skipped unsafe name %r" % info.filename)
                skipped += 1
                continue
            dest = os.path.join(out_dir, *parts)
            if not os.path.abspath(dest).startswith(out_dir + os.sep):
                print("  skipped %r (outside)" % info.filename)
                skipped += 1
                continue
            if info.is_dir():
                os.makedirs(dest, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if os.path.exists(dest) and os.path.getsize(dest) == info.file_size:
                continue
            with z.open(info) as src, open(dest, "wb") as dst:
                while True:
                    buf = src.read(1 << 20)
                    if not buf:
                        break
                    dst.write(buf)
            n += 1
    print("%d files written, %d skipped" % (n, skipped))


# ------------------------------------------------------------------------------------ cue

def parse_cue(cue_path):
    """Returns (bin path, [(number, mode, start sector)])."""
    text = open(cue_path, "r", encoding="latin-1").read()
    m = re.search(r'FILE\s+"([^"]+)"', text)
    bin_name = m.group(1) if m else None
    tracks, cur = [], None
    for line in text.splitlines():
        t = line.split()
        if not t:
            continue
        if t[0].upper() == "TRACK":
            cur = [int(t[1]), t[2].upper(), None]
            tracks.append(cur)
        elif t[0].upper() == "INDEX" and cur is not None and t[1] == "01":
            mm, ss, ff = (int(x) for x in t[2].split(":"))
            cur[2] = (mm * 60 + ss) * 75 + ff
    bin_path = os.path.join(os.path.dirname(cue_path), os.path.basename(bin_name)) if bin_name else None
    return bin_path, [tuple(x) for x in tracks]


def cue_report(cue_path):
    bin_path, tracks = parse_cue(cue_path)
    total = os.path.getsize(bin_path) // RAW
    print("%s: %d sectors (%.1f MB), %d tracks" % (os.path.basename(bin_path), total, total * RAW / 1e6, len(tracks)))
    for k, (num, mode, start) in enumerate(tracks):
        end = tracks[k + 1][2] if k + 1 < len(tracks) else total
        secs = (end - start) / 75.0
        print("  track %02d %-11s sector %6d..%6d  %6.1f MB  %s" % (
            num, mode, start, end, (end - start) * RAW / 1e6,
            "data" if mode != "AUDIO" else "audio %d:%04.1f" % (secs // 60, secs % 60)))
    return bin_path, tracks, total


# ------------------------------------------------------------------------------- ISO 9660

class Iso:
    def __init__(self, bin_path, start, mode):
        self.f = open(bin_path, "rb")
        self.start = start
        self.off = 16 if mode == "MODE1/2352" else 24

    def sector(self, lba):
        self.f.seek((self.start + lba) * RAW + self.off)
        return self.f.read(2048)

    def read(self, lba, size):
        out = bytearray()
        while len(out) < size:
            out += self.sector(lba)
            lba += 1
        return bytes(out[:size])

    def walk(self):
        pvd = self.sector(16)
        if pvd[1:6] != b"CD001":
            raise ValueError("no ISO 9660 primary volume descriptor")
        label = pvd[40:72].decode("latin-1").strip()
        root = pvd[156:156 + 34]
        out = []
        seen = set()

        def rec(lba, size, path):
            if lba in seen:
                return
            seen.add(lba)
            data = self.read(lba, size)
            p = 0
            while p < len(data):
                ln = data[p]
                if ln == 0:
                    p = (p // 2048 + 1) * 2048
                    continue
                ext = struct.unpack_from("<I", data, p + 2)[0]
                dsz = struct.unpack_from("<I", data, p + 10)[0]
                flags = data[p + 25]
                nl = data[p + 32]
                name = data[p + 33:p + 33 + nl]
                p += ln
                if name in (b"\0", b"\1"):
                    continue
                nm = name.decode("latin-1").split(";")[0]
                full = path + "/" + nm if path else nm
                if flags & 2:
                    rec(ext, dsz, full)
                else:
                    out.append((full, ext, dsz))

        rec(struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0], "")
        return label, out


def iso_extract(cue_path, out_dir, list_only=False):
    bin_path, tracks = parse_cue(cue_path)
    data = [t for t in tracks if t[1] != "AUDIO"]
    if not data:
        print("no data track")
        return
    num, mode, start = data[0]
    iso = Iso(bin_path, start, mode)
    label, files = iso.walk()
    print("volume %r: %d files, %.1f MB" % (label, len(files), sum(f[2] for f in files) / 1e6))
    out_dir = os.path.abspath(out_dir)
    for name, lba, size in files:
        parts = [p for p in name.split("/") if p not in ("", ".", "..")]
        if list_only:
            print("  %-40s %10d  lba %d" % (name, size, lba))
            continue
        dest = os.path.join(out_dir, *parts)
        if not os.path.abspath(dest).startswith(out_dir + os.sep):
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.exists(dest) and os.path.getsize(dest) == size:
            continue
        with open(dest, "wb") as dst:
            left, lba2 = size, lba
            while left > 0:
                chunk = min(left, 2048 * 256)
                dst.write(iso.read(lba2, chunk))
                lba2 += chunk // 2048
                left -= chunk
    if not list_only:
        print("extracted to %s" % out_dir)


def audio_extract(cue_path, out_dir):
    bin_path, tracks = parse_cue(cue_path)
    total = os.path.getsize(bin_path) // RAW
    os.makedirs(out_dir, exist_ok=True)
    with open(bin_path, "rb") as f:
        for k, (num, mode, start) in enumerate(tracks):
            if mode != "AUDIO":
                continue
            end = tracks[k + 1][2] if k + 1 < len(tracks) else total
            n = (end - start) * RAW
            f.seek(start * RAW)
            pcm = f.read(n)
            with open(os.path.join(out_dir, "track%02d.wav" % num), "wb") as w:
                w.write(b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " +
                        struct.pack("<IHHIIHH", 16, 1, 2, 44100, 44100 * 4, 4, 16) +
                        b"data" + struct.pack("<I", len(pcm)))
                w.write(pcm)
            print("  track %02d: %.1f s" % (num, len(pcm) / 176400.0))


# ------------------------------------------------------------------------------ inventory

def kind_of(name, head, size):
    ext = os.path.splitext(name)[1].upper()
    if head[:2] == b"MZ":
        le = b""
        if size > 0x40:
            le = head[0x3C:0x40]
        return "DOS/PE executable (MZ)"
    if head[:4] == b"RIFF":
        return "RIFF " + head[8:12].decode("latin-1", "replace")
    if head[:1] == b"\x0a" and head[1:2] in (b"\x05", b"\x03", b"\x02", b"\x00") and ext in (".PCX", ".BCK", ".PKC", ""):
        return "PCX image"
    if head[:4] == b"Crea":
        return "Creative VOC"
    if ext == ".DAT":
        return "archive? (.DAT)"
    return ext.lstrip(".") or "?"


def dat_directory(path):
    """Screamer 1 style archive check: last u32 = directory size, 32-byte entries, names XOR
    0x3A. Returns the member count or None."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size < 36:
                return None
            f.seek(size - 4)
            dsz = struct.unpack("<I", f.read(4))[0]
            if dsz == 0 or dsz % 32 or dsz + 4 > size:
                return None
            f.seek(size - 4 - dsz)
            d = f.read(dsz)
        n = 0
        for p in range(0, dsz, 32):
            nm = bytes(b ^ 0x3A for b in d[p:p + 16]).split(b"\0", 1)[0]
            if not nm:
                break
            if not all(32 < c < 127 for c in nm):
                return None
            n += 1
        return n or None
    except OSError:
        return None


def inventory(root, csv_path=None):
    rows = []
    for dp, dn, fn in os.walk(root):
        dn.sort()
        for f in sorted(fn):
            p = os.path.join(dp, f)
            size = os.path.getsize(p)
            with open(p, "rb") as h:
                head = h.read(64)
            rel = os.path.relpath(p, root)
            kind = kind_of(f, head, size)
            members = dat_directory(p) if f.upper().endswith(".DAT") else None
            if members:
                kind = "archive, %d members" % members
            rows.append((rel, size, head[:8].hex(), kind))
    w = max(len(r[0]) for r in rows) if rows else 10
    for rel, size, magic, kind in rows:
        print("%-*s %11d  %s  %s" % (w, rel, size, magic, kind))
    print("%d files, %.1f MB" % (len(rows), sum(r[1] for r in rows) / 1e6))
    c = Counter(os.path.splitext(r[0])[1].upper() for r in rows)
    print("by extension: " + ", ".join("%s %d" % kv for kv in sorted(c.items())))
    if csv_path:
        with open(csv_path, "w", encoding="utf-8") as out:
            out.write("path,size,magic,kind\n")
            for r in rows:
                out.write("%s,%d,%s,%s\n" % r)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("unzip"); a.add_argument("zip"); a.add_argument("out")
    a = sub.add_parser("cue"); a.add_argument("cue")
    a = sub.add_parser("iso"); a.add_argument("cue"); a.add_argument("out"); a.add_argument("--list", action="store_true")
    a = sub.add_parser("audio"); a.add_argument("cue"); a.add_argument("out")
    a = sub.add_parser("inventory"); a.add_argument("dir"); a.add_argument("--csv")
    a = ap.parse_args()
    if a.cmd == "unzip":
        safe_unzip(a.zip, a.out)
    elif a.cmd == "cue":
        cue_report(a.cue)
    elif a.cmd == "iso":
        iso_extract(a.cue, a.out, a.list)
    elif a.cmd == "audio":
        audio_extract(a.cue, a.out)
    elif a.cmd == "inventory":
        inventory(a.dir, a.csv)


if __name__ == "__main__":
    sys.exit(main())
