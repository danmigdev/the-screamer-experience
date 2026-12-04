"""Screamer 2 archives (*.DAT): same container as Screamer 1 (tools/scrdat.py).

    [member data ...][directory: N x 32-byte entries][u32 directory size]
    entry: char name[16] XOR 0x3A, u32 offset, u32 packed, u32 size, u32 flags
           flags bit0 text member (.DTR), bit1 LZW (tools/lzw.py, 9..12-bit codes)

Every archive of the installed game (S2/) opens with this reader and every LZW member
decodes to its stated size (checked by extract-all, which stops on any mismatch).

Archive naming (from the directory contents):
    GFX/MAPnRvc.DAT   track n graphics; R = H (hi-res 640x400 objects) / L (low-res);
                      v = 0 / 1 (two versions of the track's art, see the plan);
                      c = 1: 256 colours (MAPn.COL palette, .WLB, .SMG, PCX sky),
                          2: 65K colours (MAPn.HIC hi-colour palettes, 16-bit sky)
    GFX/CARSmvc.DAT   cars of class m (1..4), 5 models each (AUTO1..5 .3DX/.MLB/.COL)
    GFX/ENV*.DAT      environment-map textures (car reflections), per track / per car class
    DATA/MAPn.DAT     racing lines (.SPL), path (.PTH), cameras (.MCM), track data (.DTR)
    DATA/GAME.DAT, GEN.DAT, LOCAL.DAT   text records (cars, menus, effects)

    python -I tools\\s2\\s2dat.py list ARCHIVE
    python -I tools\\s2\\s2dat.py extract-all S2DIR OUTDIR    every *.DAT -> OUTDIR\\<SUBDIR>\\<NAME>\\members
    python -I tools\\s2\\s2dat.py inventory S2DIR OUT.csv [OUTDIR]   every member: sizes, storage, first bytes
"""

import glob
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import scrdat  # noqa: E402  (Screamer 1 reader: same container)


def list_archive(path):
    data = open(path, "rb").read()
    members = scrdat.read_directory(data)
    print("%s: %d members, %d bytes" % (path, len(members), len(data)))
    for m in members:
        print("  %-16s off 0x%07X packed %8d size %8d flags 0x%X%s%s" % (
            m.name, m.offset, m.packed, m.size, m.flags, " text" if m.text else "", " lzw" if m.compressed else ""))


def extract_all(s2dir, out):
    n_arch = n_mem = 0
    for f in sorted(glob.glob(os.path.join(s2dir, "**", "*.DAT"), recursive=True)):
        rel = os.path.relpath(f, s2dir)
        sub = os.path.dirname(rel).upper()
        name = os.path.splitext(os.path.basename(f))[0].upper()
        dest = os.path.join(out, sub, name)
        data = open(f, "rb").read()
        try:
            members = scrdat.read_directory(data)
        except ValueError as e:
            print("%-22s skipped (%s)" % (rel, e))
            continue
        os.makedirs(dest, exist_ok=True)
        for m in members:
            p = os.path.join(dest, m.name)
            if os.path.exists(p) and os.path.getsize(p) == m.size:
                continue
            open(p, "wb").write(scrdat.member_data(data, m))
        n_arch += 1
        n_mem += len(members)
        print("%-22s %3d members" % (rel, len(members)))
    print("%d archives, %d members" % (n_arch, n_mem))


def inventory(s2dir, csv_path, extracted=None):
    """Every member of every archive: archive, member, extension, packed, size, storage, first
    bytes (of the decoded member: from `extracted` (extract-all's OUTDIR) when given, else only
    for stored members)."""
    rows = []
    for f in sorted(glob.glob(os.path.join(s2dir, "**", "*.DAT"), recursive=True)):
        data = open(f, "rb").read()
        try:
            members = scrdat.read_directory(data)
        except ValueError:
            continue
        rel = os.path.relpath(f, s2dir)
        for m in members:
            head = b""
            if extracted:
                p = os.path.join(extracted, os.path.dirname(rel).upper(),
                                 os.path.splitext(os.path.basename(f))[0].upper(), m.name)
                if os.path.exists(p):
                    with open(p, "rb") as h:
                        head = h.read(8)
            elif not m.compressed:
                head = data[m.offset:m.offset + 8]
            rows.append((os.path.relpath(f, s2dir), m.name, os.path.splitext(m.name)[1].upper(), m.packed, m.size,
                         ("text " if m.text else "") + ("lzw" if m.compressed else "stored"), head.hex()))
    with open(csv_path, "w", encoding="utf-8") as out:
        out.write("archive,member,ext,packed,size,storage,magic\n")
        for r in rows:
            out.write("%s,%s,%s,%d,%d,%s,%s\n" % r)
    by_ext = {}
    for r in rows:
        e = by_ext.setdefault(r[2], [0, 0, 0])
        e[0] += 1
        e[1] += r[3]
        e[2] += r[4]
    for ext, (n, packed, size) in sorted(by_ext.items(), key=lambda kv: -kv[1][2]):
        print("%-5s %4d members  %8.1f MB unpacked  %8.1f MB stored" % (ext, n, size / 1e6, packed / 1e6))
    print("%d members -> %s" % (len(rows), csv_path))


def main():
    cmd = sys.argv[1]
    if cmd == "list":
        list_archive(sys.argv[2])
    elif cmd == "extract-all":
        extract_all(sys.argv[2], sys.argv[3])
    elif cmd == "inventory":
        inventory(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    else:
        print(__doc__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
