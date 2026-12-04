"""Inventory of an extracted Screamer Rally CD: file types, sizes, magic numbers, archives
(Screamer .DAT directory format) and their members, compression.

    python -I tools\\rally\\inventory.py EXTRACT_DIR [--members] [--out FILE.txt]
"""

import argparse
import collections
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)),
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]

import scrdat  # noqa: E402


def magic(b):
    if b[:2] == b"MZ":
        return "MZ executable"
    if b[:4] == b"RIFF":
        return "RIFF"
    if b[:3] == b"\x0a\x05\x01" or (b[:1] == b"\x0a" and b[2:3] == b"\x01"):
        return "PCX"
    if b[:4] == b"CD00":
        return "ISO"
    return " ".join("%02x" % x for x in b[:8])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--members", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    lines = []
    ext_count = collections.Counter()
    for dp, dn, fn in os.walk(a.root):
        dn.sort()
        for f in sorted(fn):
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, a.root)
            data = open(p, "rb").read()
            kind = magic(data[:16])
            note = ""
            members = None
            if f.upper().endswith(".DAT") and len(data) > 36:
                try:
                    members = scrdat.read_directory(data)
                    if not members or any(m.offset + m.packed > len(data) for m in members):
                        members = None
                except Exception:
                    members = None
            if members:
                lzw_n = sum(1 for m in members if m.compressed)
                note = "Screamer archive: %d members (%d LZW), unpacked %d bytes" % (
                    len(members), lzw_n, sum(m.size for m in members))
            lines.append("%-28s %10d  %-26s %s" % (rel, len(data), kind, note))
            if members and a.members:
                for m in members:
                    try:
                        d = scrdat.member_data(data, m)
                        ok = ""
                    except Exception as e:  # noqa: BLE001
                        d = b""
                        ok = " DECODE ERROR %s" % e
                    ext_count[os.path.splitext(m.name)[1].upper()] += 1
                    lines.append("    %-16s packed %8d size %8d flags 0x%X  %s%s" % (
                        m.name, m.packed, m.size, m.flags, magic(d[:16]) if d else "", ok))
    if a.members:
        lines.append("member extensions: " + ", ".join("%s %d" % kv for kv in sorted(ext_count.items())))
    text = "\n".join(lines)
    print(text)
    if a.out:
        open(a.out, "w").write(text + "\n")


if __name__ == "__main__":
    main()
