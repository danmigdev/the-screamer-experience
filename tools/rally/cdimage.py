"""Raw CD image (.bin, 2352-byte sectors, no cue) reader: track layout, cue sheet, ISO 9660.

The image is untrusted data: this module only reads it. Run with `python -I` and pass the
paths as arguments.

    python -I tools\\rally\\cdimage.py layout IMAGE.bin OUTDIR        sector scan + OUTDIR\\<name>.cue
    python -I tools\\rally\\cdimage.py ls IMAGE.bin                    ISO 9660 listing
    python -I tools\\rally\\cdimage.py extract IMAGE.bin NEW_EMPTY_DIR ISO 9660 files

Layout reconstruction:
- Track 1 is MODE1/2352: every sector starts with the 12-byte sync pattern and a header
  (BCD MSF + mode 1). The ISO 9660 primary volume descriptor (LBA 16) gives the volume space
  size, which is where the filesystem ends; the data track may carry a postgap after that
  (sectors that still have the sync pattern).
- The audio tracks follow (no sync pattern). Without subchannel data the index points are not
  stored; the track starts are recovered from runs of digital silence (all-zero sectors):
  the standard pregap is 150 sectors (2 s). A run of silence inside a song shorter than
  `--min-gap` sectors is not taken as a track boundary.
"""

import argparse
import os
import struct
import sys

SECTOR = 2352
SYNC = b"\x00" + b"\xff" * 10 + b"\x00"


def bcd(b):
    return (b >> 4) * 10 + (b & 15)


def msf(lba):
    """Frames -> MM:SS:FF (75 frames per second)."""
    return "%02d:%02d:%02d" % (lba // 4500, (lba // 75) % 60, lba % 75)


class Image:
    def __init__(self, path):
        self.path = path
        self.size = os.path.getsize(path)
        if self.size % SECTOR:
            raise ValueError("%s: %d bytes is not a whole number of 2352-byte sectors" % (path, self.size))
        self.sectors = self.size // SECTOR
        self.f = open(path, "rb")

    def raw(self, lba, count=1):
        self.f.seek(lba * SECTOR)
        return self.f.read(count * SECTOR)

    def user(self, lba):
        """2048 user bytes of a MODE1 sector (MODE2 form 1 is also accepted)."""
        s = self.raw(lba)
        if s[:12] != SYNC:
            raise ValueError("LBA %d has no sync pattern" % lba)
        mode = s[15]
        if mode == 1:
            return s[16:16 + 2048]
        if mode == 2:
            return s[24:24 + 2048]
        raise ValueError("LBA %d: mode %d" % (lba, mode))

    def read(self, lba, nbytes):
        out = bytearray()
        while len(out) < nbytes:
            out += self.user(lba)
            lba += 1
        return bytes(out[:nbytes])


# ---------------------------------------------------------------------------------------
# Sector scan and cue sheet


def scan(img, chunk=4096):
    """Per-sector classification: 'D' data (sync + mode 1/2), 'Z' all zeros, 'A' audio.
    Also returns the peak absolute sample of audio sectors (16-bit stereo LE)."""
    try:
        import numpy as np
    except ImportError:
        np = None
    kinds = bytearray()
    peaks = []
    lba = 0
    while lba < img.sectors:
        n = min(chunk, img.sectors - lba)
        buf = img.raw(lba, n)
        for k in range(n):
            s = buf[k * SECTOR:(k + 1) * SECTOR]
            if s[:12] == SYNC and s[15] in (1, 2):
                kinds.append(ord("D"))
                peaks.append(-1)
            elif s.count(0) == SECTOR:
                kinds.append(ord("Z"))
                peaks.append(0)
            else:
                kinds.append(ord("A"))
                if np is not None:
                    a = np.frombuffer(s, dtype="<i2")
                    peaks.append(int(np.abs(a.astype(np.int32)).max()))
                else:
                    peaks.append(1)
        lba += n
    return kinds.decode("ascii"), peaks


def runs(kinds):
    out, start = [], 0
    for i in range(1, len(kinds) + 1):
        if i == len(kinds) or kinds[i] != kinds[start]:
            out.append((kinds[start], start, i - start))
            start = i
    return out


def pvd(img):
    d = img.user(16)
    if d[1:6] != b"CD001" or d[0] != 1:
        raise ValueError("no ISO 9660 primary volume descriptor at LBA 16")
    return {
        "system_id": d[8:40].decode("ascii", "replace").strip(),
        "volume_id": d[40:72].decode("ascii", "replace").strip(),
        "volume_space": struct.unpack_from("<I", d, 80)[0],
        "block_size": struct.unpack_from("<H", d, 128)[0],
        "root": d[156:156 + 34],
        "publisher": d[318:446].decode("ascii", "replace").strip(),
        "preparer": d[446:574].decode("ascii", "replace").strip(),
        "application": d[574:702].decode("ascii", "replace").strip(),
        "created": d[813:830].decode("ascii", "replace"),
    }


def layout(img, min_gap=60, quiet_peak=0):
    """Returns (data_end, tracks), tracks = [(number, kind, index0 lba or None, index1 lba)].
    `quiet_peak`: audio sectors whose peak is at most this are counted as silence too."""
    kinds, peaks = scan(img)
    if quiet_peak > 0:
        kinds = "".join("Z" if k == "A" and peaks[i] <= quiet_peak else k for i, k in enumerate(kinds))
    rr = runs(kinds)
    data_end = 0
    for k, s, n in rr:
        if k == "D":
            data_end = s + n
        else:
            break
    tracks = [(1, "MODE1/2352", None, 0)]
    # Audio area: split at zero runs of at least min_gap sectors that are followed by audio.
    lba = data_end
    first = True
    pending_gap = None
    for k, s, n in rr:
        if s + n <= data_end:
            continue
        if k == "Z":
            if n >= min_gap or first:
                pending_gap = (s, n)
            continue
        if k == "A":
            if pending_gap is not None or first:
                gap_start = pending_gap[0] if pending_gap else s
                tracks.append((len(tracks) + 1, "AUDIO", gap_start if gap_start < s else None, s))
                pending_gap = None
                first = False
        if k == "D":
            # data again after audio: unusual (enhanced CD); report as a data track
            tracks.append((len(tracks) + 1, "MODE1/2352", None, s))
            pending_gap = None
    return data_end, tracks, kinds, peaks, rr


def write_cue(path, bin_name, tracks):
    lines = ['FILE "%s" BINARY' % bin_name]
    for num, kind, idx0, idx1 in tracks:
        lines.append("  TRACK %02d %s" % (num, kind))
        if idx0 is not None and idx0 < idx1:
            lines.append("    INDEX 00 %s" % msf(idx0))
        lines.append("    INDEX 01 %s" % msf(idx1))
    with open(path, "w", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------------------
# ISO 9660


def parse_dir_record(d, p):
    ln = d[p]
    if ln == 0:
        return None, ln
    extent = struct.unpack_from("<I", d, p + 2)[0]
    size = struct.unpack_from("<I", d, p + 10)[0]
    date = d[p + 18:p + 25]
    flags = d[p + 25]
    nlen = d[p + 32]
    name = d[p + 33:p + 33 + nlen]
    return (extent, size, flags, name, date), ln


def walk(img, extent, size, path="", depth=0, seen=None):
    """Yields (path, extent, size, is_dir, date) for every entry below a directory."""
    if seen is None:
        seen = set()
    if extent in seen or depth > 32:
        return
    seen.add(extent)
    data = img.read(extent, size)
    sec = 0
    while sec < len(data):
        p = sec
        while p < min(sec + 2048, len(data)):
            rec, ln = parse_dir_record(data, p)
            if rec is None:
                break
            ext, sz, flags, name, date = rec
            p += ln
            if name in (b"\x00", b"\x01"):
                continue
            nm = name.decode("ascii", "replace")
            if ";" in nm:
                nm = nm.split(";")[0]
            if nm.endswith("."):
                nm = nm[:-1]
            full = path + "/" + nm
            isdir = bool(flags & 2)
            yield full, ext, sz, isdir, date
            if isdir:
                yield from walk(img, ext, sz, full, depth + 1, seen)
        sec += 2048


def safe_join(root, rel):
    parts = [x for x in rel.replace("\\", "/").split("/") if x]
    for x in parts:
        if x in (".", "..") or ":" in x or any(c in x for c in '<>"|?*') or any(ord(c) < 32 for c in x):
            raise ValueError("unsafe path component %r" % x)
    out = os.path.normpath(os.path.join(root, *parts))
    if os.path.commonpath([os.path.abspath(root), os.path.abspath(out)]) != os.path.abspath(root):
        raise ValueError("path escapes the output directory: %r" % rel)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["layout", "ls", "extract"])
    ap.add_argument("image")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--min-gap", type=int, default=60)
    ap.add_argument("--quiet-peak", type=int, default=0)
    a = ap.parse_args()
    img = Image(a.image)
    if a.cmd == "layout":
        info = pvd(img)
        print("image: %d bytes = %d sectors of 2352" % (img.size, img.sectors))
        for k, v in info.items():
            if k != "root":
                print("  pvd %-12s %s" % (k, v))
        data_end, tracks, kinds, peaks, rr = layout(img, a.min_gap, a.quiet_peak)
        print("data sectors (sync + mode): 0..%d (%d), ISO volume space %d sectors, postgap %d" % (
            data_end - 1, data_end, info["volume_space"], data_end - info["volume_space"]))
        print("runs after the data track (kind, start, length):")
        for k, s, n in rr:
            if s >= data_end - 1:
                print("  %s %7d %7d  %s  %.2f s" % (k, s, n, msf(s), n / 75.0))
        print("tracks:")
        ends = [t[2] if t[2] is not None else t[3] for t in tracks[1:]] + [img.sectors]
        for t, end in zip(tracks, ends):
            num, kind, idx0, idx1 = t
            print("  %02d %-11s index0 %-8s index1 %7d (%s)  length %7d sectors = %s" % (
                num, kind, msf(idx0) if idx0 is not None else "-", idx1, msf(idx1), end - idx1,
                msf(end - idx1)))
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            cue = os.path.join(a.out, os.path.splitext(os.path.basename(a.image))[0] + ".cue")
            write_cue(cue, os.path.basename(a.image), tracks)
            print("cue written:", cue)
    elif a.cmd == "ls":
        info = pvd(img)
        root = parse_dir_record(info["root"], 0)[0]
        for path, ext, sz, isdir, date in walk(img, root[0], root[1]):
            print("%s %10d %8d %s" % ("d" if isdir else "-", sz, ext, path))
    elif a.cmd == "extract":
        if not a.out:
            ap.error("extract needs an output directory")
        if os.path.exists(a.out) and os.listdir(a.out):
            sys.exit("%s is not empty: extract only into a new, empty directory" % a.out)
        os.makedirs(a.out, exist_ok=True)
        info = pvd(img)
        root = parse_dir_record(info["root"], 0)[0]
        nfiles = nbytes = 0
        for path, ext, sz, isdir, date in walk(img, root[0], root[1]):
            dst = safe_join(a.out, path)
            if isdir:
                os.makedirs(dst, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f:
                left, lba = sz, ext
                while left > 0:
                    n = min(left, 2048 * 256)
                    f.write(img.read(lba, n))
                    lba += (n + 2047) // 2048
                    left -= n
            nfiles += 1
            nbytes += sz
        print("extracted %d files, %d bytes into %s" % (nfiles, nbytes, a.out))


if __name__ == "__main__":
    main()
