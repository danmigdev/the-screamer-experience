r"""Writes the local camera-post sidecar of an original S1 track (S1-072 increment 2): the attract cameras and the
end-of-race / replay cameras.

    python -I tools\s1_cameras.py --extract DIR --track MAP1 --out FILE.json

DIR is the folder the user's original S1 archives were extracted to (MAP1\MAP1CAM.SPL, MAP1\MAP1RPL.SPL, ...). The
sidecar is derived from the user's own files: it stays local (never committed, never published), like every other
generated asset. The engine refuses a sidecar of another format or version (src/S1Attract.cpp).

Camera posts (MAPnCAM.SPL: the attract race; MAPnRPL.SPL: the end of a race and the replays) are spline files read
with the project's own parser (tools/scrspl.py): one spline whose nodes are the posts, each a single point (its two
handles equal to it), linked in the track's order. A post's stored height carries a code in its last decimal digit:
how its camera closes in on a car (0 never, 1 always, 2 while the car moves away, 4 while it comes nearer; the codes'
meaning was measured on the original running under DOSBox, docs/plans/20261203_190423_s1_front_inc2_attract_cameras.md).
The height itself is kept whole (the camera stands at the stored value). Engine metres = units / 256 on the same axes
(x, y up, z).
"""

import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # the project's own spline parser (python -I)
import scrspl  # noqa: E402

FORMAT = "tse-s1-cameras"
VERSION = 1
UNITS_PER_METRE = 256.0
CODES = {0: "never", 1: "always", 2: "receding", 4: "approaching"}
MAX_POSTS = 256
TRACK_NAME = re.compile(r"^MAP([1-6])(I?)$")
SETS = (("attract", "CAM", True), ("replay", "RPL", False))


class CameraDataError(Exception):
    """Missing or malformed input."""


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def posts_of(data, name):
    """The posts of one camera spline file, in the track's order (the nodes' links), with their codes."""
    splines = scrspl.parse(data)
    if len(splines) != 1:
        raise CameraDataError(f"{name}: expected one camera spline, found {len(splines)}")
    spline = splines[0]
    points = spline.points
    if not 1 <= len(points) <= MAX_POSTS:
        raise CameraDataError(f"{name}: {len(points)} posts")
    for k, p in enumerate(points):
        if p.kind != 1:
            raise CameraDataError(f"{name}: post {k} has node kind {p.kind}")
        if (p.h_in[0], p.h_in[2]) != (p.p[0], p.p[2]) or (p.h_out[0], p.h_out[2]) != (p.p[0], p.p[2]):
            raise CameraDataError(f"{name}: post {k} is not a single point")
        if abs(p.p[1]) % 10 not in CODES:
            raise CameraDataError(f"{name}: post {k} has an unknown close-in code {abs(p.p[1]) % 10}")
    # The links must make one loop over every post, from the start node: the track's order.
    first = spline.start_node if 0 <= spline.start_node < len(points) else 0
    order, seen, k = [], set(), first
    while 0 <= k < len(points) and k not in seen:
        seen.add(k)
        order.append(k)
        k = points[k].value
    if len(order) != len(points) or k != first:
        raise CameraDataError(f"{name}: the posts' links do not form one loop")
    out = []
    for k in order:
        p = points[k]
        x, y, z = p.p
        # Units / 256 is exact in binary floating point: the file holds the user's values exactly.
        out.append({"id": k, "x": x / UNITS_PER_METRE, "y": y / UNITS_PER_METRE, "z": z / UNITS_PER_METRE,
                    "close_in": abs(y) % 10, "next": p.value})
    return out


def build(extract, track):
    m = TRACK_NAME.match(track.upper())
    if not m:
        raise CameraDataError(f"track must be MAP1..MAP6 or MAP1I..MAP6I (got '{track}')")
    folder = track.upper()
    base = f"MAP{m.group(1)}"  # a reversed track's archive (MAPnI) names its members after the forward track
    data = {"format": FORMAT, "version": VERSION, "track": folder,
            "units": "metres on the engine's axes (x, y up, z) = original units / 256; close_in: 0 never, 1 always, "
                     "2 while the car moves away, 4 while it comes nearer",
            "sources": []}
    for key, kind, required in SETS:
        name = f"{folder}/{base}{kind}.SPL"
        path = os.path.join(extract, folder, f"{base}{kind}.SPL")
        if not os.path.isfile(path):
            if required:
                raise CameraDataError(f"camera posts not found: {path}")
            data[key] = []
            continue
        with open(path, "rb") as f:
            data[key] = posts_of(f.read(), name)
        data["sources"].append({"file": name, "sha256": sha256(path)})
    return data


def write(data, out):
    folder = os.path.dirname(os.path.abspath(out))
    if not os.path.isdir(folder):
        raise CameraDataError(f"output folder not found: {folder}")
    # One post per line.
    head = {k: v for k, v in data.items() if k not in ("attract", "replay")}
    text = json.dumps(head, indent=1)[:-2]
    for key in ("attract", "replay"):
        rows = ",\n  ".join(json.dumps(p, separators=(",", ":")) for p in data[key])
        text += f',\n "{key}": [' + (f"\n  {rows}\n ]" if rows else "]")
    text += "\n}\n"
    json.loads(text)  # well formed
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write an original S1 track's camera-post sidecar.")
    ap.add_argument("--extract", required=True, help="folder of the extracted original S1 files")
    ap.add_argument("--track", required=True, help="MAP1..MAP6 or MAP1I..MAP6I")
    ap.add_argument("--out", required=True, help="sidecar JSON to write")
    args = ap.parse_args(argv)
    try:
        data = build(args.extract, args.track)
        write(data, args.out)
    except (CameraDataError, OSError) as e:
        print(f"s1_cameras: error: {e}", file=sys.stderr)
        return 2
    codes = {}
    for p in data["attract"]:
        codes[CODES[p["close_in"]]] = codes.get(CODES[p["close_in"]], 0) + 1
    print(f"s1_cameras: {data['track']}: {len(data['attract'])} attract posts {codes}, {len(data['replay'])} replay posts "
          f"-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
