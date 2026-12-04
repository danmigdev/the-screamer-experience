"""Screamer Rally .DAT archives: same directory format and LZW as Screamer 1 (tools/scrdat.py).

    python -I tools\\rally\\rdat.py extract-all EXTRACT_DIR OUT_DIR    every *.DAT -> OUT_DIR\\<archive>\\
    python -I tools\\rally\\rdat.py list ARCHIVE.DAT
"""

import glob
import os
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)),
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]

import scrdat  # noqa: E402


def safe_extract(path, out_dir):
    """scrdat.extract with member names checked (the archive is untrusted data)."""
    data = open(path, "rb").read()
    members = scrdat.read_directory(data)
    os.makedirs(out_dir, exist_ok=True)
    for m in members:
        n = m.name
        if not n or any(c in n for c in '\\/:<>"|?*') or n in (".", "..") or any(ord(c) < 32 for c in n):
            raise ValueError("unsafe member name %r" % n)
        with open(os.path.join(out_dir, n), "wb") as f:
            f.write(scrdat.member_data(data, m))
    return len(members)


def main():
    cmd = sys.argv[1]
    if cmd == "extract-all":
        src, out = sys.argv[2], sys.argv[3]
        for f in sorted(glob.glob(os.path.join(src, "**", "*.DAT"), recursive=True)):
            name = os.path.splitext(os.path.basename(f))[0].upper()
            sub = os.path.basename(os.path.dirname(f)).upper()
            dst = os.path.join(out, name if sub in ("GFX", "DATA") else sub + "_" + name)
            try:
                n = safe_extract(f, dst)
                print("%-14s %3d members" % (os.path.relpath(dst, out), n))
            except ValueError as e:
                print("%-14s skipped (%s)" % (name, e))
    else:
        sys.argv = [sys.argv[0]] + sys.argv[1:]
        scrdat.main()


if __name__ == "__main__":
    main()
