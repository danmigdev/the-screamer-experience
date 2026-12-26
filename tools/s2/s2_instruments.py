r"""Fit two gauges from local CRUSC.DTR to an installed S2 roster.

    python -B -I tools/s2/s2_instruments.py CRUSC.DTR SCENE.scrm --out PRIVATE_DIR

The source can also be the local DATA/GAME.DAT archive. No graphics, text,
needle timings or original coordinates are written to the output.

For installed scenes, choose the local output directory
%LOCALAPPDATA%\The Screamer Experience\s2-instruments. The game checks the
scene header, owner order and wheel records before accepting the layout.
For development scenes a companion beside the scene takes precedence.
"""
import argparse
import math
from pathlib import Path
import re
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import content_index
import safe_scrdat

MAX_TABLE = 64 * 1024
ROW = struct.Struct("<fffI")


def parse(data):
    if not 0 < len(data) <= MAX_TABLE:
        raise ValueError("invalid instrument table size")
    lines = [s.split() for s in data.splitlines() if s.strip() and not s.lstrip().startswith(b"*")]
    # One layout for each ordinary slot, followed by one bonus layout per team.
    fields = ("d", "dddffd", "dddff", "dd", "dd", "dd", "dd", "dd")
    if len(lines) != 8 * len(fields) + 2 or lines[0] != [b"CRUSCOTTI"] or lines[-1] != [b"END_LIST"]:
        raise ValueError("expected a complete S2 instrument table")
    pairs = []
    for start in range(1, len(lines) - 1, len(fields)):
        for row, pattern in zip(lines[start:], fields):
            if len(row) != len(pattern):
                raise ValueError("invalid instrument record")
            for value, kind in zip(row, pattern):
                suffix = rb"(?:\.[0-9]{1,9})?" if kind == "f" else b""
                if not re.fullmatch(kind.encode() + rb"-?[0-9]{1,9}" + suffix, value):
                    raise ValueError("invalid instrument value")
        (x, y, r), (u, v, s) = [[int(t[1:]) for t in row[:3]] for row in lines[start + 1:start + 3]]
        if not (0 <= x < 640 and 0 <= u < 640 and 0 <= y < 400 and 0 <= v < 400 and
                0 < r <= 200 and 0 < s <= 200):
            raise ValueError("invalid dial bounds")
        distance, ratio, drop = abs(u - x) / (r + s), s / r, (v - y) / r
        if not (.1 <= distance <= 5 and .25 <= ratio <= 2 and abs(drop) <= 2):
            raise ValueError("unsupported dial proportions")
        pairs.append(ROW.pack(distance, ratio, drop, u < x))
    return pairs


def read_table(path):
    path = safe_scrdat.checked_path(path)
    if path.suffix.lower() == ".dat":
        data, entries, _ = safe_scrdat.read_archive(path, limits=safe_scrdat.Limits(archive_bytes=16 << 20))
        for entry in entries:
            if entry.name.upper() == "CRUSC.DTR" and entry.size <= MAX_TABLE:
                return safe_scrdat.unpack(data, entry)
        raise ValueError("missing or oversized CRUSC.DTR")
    if not path.is_file() or path.suffix.lower() != ".dtr":
        raise ValueError("choose CRUSC.DTR or DATA/GAME.DAT")
    with path.open("rb") as stream:
        return stream.read(MAX_TABLE + 1)


def encode(data, track):
    pairs = parse(data)
    with track.open("rb") as f:
        header = f.read(60)
        if len(header) != 60 or header[:8] != b"SCRM\x05\0\0\0":
            raise ValueError("expected a v5 scene")
        _, _, parts, _, _, paths = struct.unpack_from("<6I", header, 8)
        if not 1 <= parts <= 4096 or not 1 <= paths <= 16:
            raise ValueError("invalid scene counts")
        records = f.read(parts * 64)
    if len(records) != parts * 64:
        raise ValueError("truncated scene")
    models = content_index.read_header(track, outline=False)["model_by_owner"]
    if sorted(models) != list(range(len(models))) or len(set(models.values())) != len(models):
        raise ValueError("duplicate or missing owners")
    slots, expected = [], set()
    for owner in range(len(models)):
        part = models[owner]
        slot = re.fullmatch(r"s2_([1-4])([1-5])", part)
        if not slot:
            raise ValueError("unknown fleet identifier")
        team, model = map(int, slot.groups())
        layout = model - 1 if model < 5 else 4 + (team - 1)
        slots.append(pairs[layout])
        expected.add((owner, 1, part + "_body"))
        expected.update((owner, 2, part + "_" + corner) for corner in ("bl", "br", "fl", "fr"))
    for name, count, kind, owner, *pivot in struct.iter_unpack("<32s4xIII4f", records):
        if kind not in (1, 2):
            continue
        key = owner, kind, name.split(b"\0", 1)[0].decode("ascii")
        if not count or key not in expected or not all(map(math.isfinite, pivot)):
            raise ValueError("invalid body or wheel owner")
        expected.remove(key)
    if expected:
        raise ValueError("missing body or wheel")
    payload = b"".join(slots)
    checksum = 2166136261
    for byte in header + records + payload:
        checksum = ((checksum ^ byte) * 16777619) & 0xffffffff
    return struct.pack("<4sII", b"S2I1", len(slots), checksum) + payload


def generate(data, track, directory):
    track, directory = map(safe_scrdat.checked_path, (track, directory))
    if not track.is_file() or track.suffix.lower() != ".scrm":
        raise ValueError("choose a local S2 scene")
    if (directory == track.parent or
            any(p.name.casefold() == "s2-local" for p in (directory, *directory.parents))):
        raise ValueError("choose an output folder outside the installation")
    encoded = encode(data, track)
    directory.mkdir(exist_ok=True, parents=True)
    target = directory / (track.stem + "_instruments.bin")
    with target.open("xb") as f:
        f.write(encoded)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("track", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(generate(read_table(args.source), args.track, args.out).name)
        return 0
    except (OSError, ValueError, struct.error) as error:
        print("Instrument generation failed:", error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
