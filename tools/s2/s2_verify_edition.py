"""Verify both generated rosters for every supported English DOS layout.

    python -B -I tools/s2/s2_verify_edition.py DATDIR TRACKDIR OUTDIR --gates FILE --require-hd
    python -B -I tools/s2/s2_verify_edition.py DATDIR CPU_TRACKS OUTDIR --compare-hd HD_TRACKS --structure-only

Use --structure-only to omit independent timing evidence. The report then
covers structure alone. Use s2_verify.py for previews and simulation.
"""

import argparse
import contextlib
from copy import copy
from fractions import Fraction
from hashlib import file_digest, sha256
import io
import json
import math
from pathlib import Path
import struct
import sys
import zlib

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s2_verify  # sets up the same import paths as the pinned verifier
import export_track
import flipbook
import s2_cars
import s2_checks
import s2_export
import s2_generation
import s2_scene_checks
import s2_tex
import s2_track
import surfaces
import track_check


def rosters():
    first = s2_cars.DEFAULT_CARS
    second = [(team, model) for team in s2_cars.TEAMS
              for model in (*s2_cars.MODELS, len(s2_cars.MODELS) + 1) if (team, model) not in first]
    return {suffix: {i: f"s2_{team}{model}" for i, (team, model) in enumerate(cars)}
            for suffix, cars in (("", first), ("_CARS2", second))}


def _crossing_position(line, plane):
    # A float32 edge delta can hide a second crossing as well as pull an
    # outside crossing inside. Revisit every sign change before testing width.
    # Include neighbours of near-zero samples in case the subtraction and
    # product each rounded. This only broadens the search, never acceptance.
    terms = (line - np.asarray(plane["point"], float)) * np.asarray(plane["normal"], float)
    side = terms[:, 0] + terms[:, 1]
    near = np.abs(side) <= 2 * np.spacing(np.abs(terms)).sum(axis=1)
    edges = ((side < 0) != np.roll(side < 0, -1)) | near | np.roll(near, -1)
    x, z = map(Fraction, plane["point"])
    nx, nz = map(Fraction, plane["normal"])
    radius2 = Fraction(plane["half_width"]) ** 2
    label = plane.get("id", "finish")

    def offset(index):
        a, b = map(float, line[index])
        return Fraction(a) - x, Fraction(b) - z

    hits = []
    for edge in np.flatnonzero(edges):
        ax, az = offset(edge)
        bx, bz = offset((edge + 1) % len(line))
        a = ax * nx + az * nz
        b = bx * nx + bz * nz
        if (a < 0) == (b < 0):
            continue
        # Use the same exact fraction for the inclusive width and cyclic
        # order. Normalizing a diagonal first can move an endpoint by one ulp.
        t = a / (a - b)
        dx, dz = ax + t * (bx - ax), az + t * (bz - az)
        if dx * dx + dz * dz > radius2:
            continue
        if a >= 0:
            raise ValueError(f"reversed {label} plane")
        hits.append((int(edge) + t) % len(line))
    if len(hits) != 1:
        raise ValueError(f"{label} has {len(hits)} forward crossings within gate half-width")
    return hits[0]


def check_planes(paths, evidence):
    # Do not let NumPy turn flags or strings into measured coordinates.
    if not isinstance(evidence["checkpoints"], list):
        raise ValueError("expected an ordered checkpoint list")
    planes = [evidence["finish"], *evidence["checkpoints"]]
    for plane in planes:
        for key in ("point", "normal", "half_width"):
            values = [plane[key]] if key == "half_width" else plane[key]
            if not isinstance(values, list) or any(type(n) not in (int, float) or not math.isfinite(n)
                                                   for n in values):
                raise ValueError(f"expected finite numbers for {key}")
    # Keep every rejection from the pinned check, including crossings
    # too close for its rounded indices to distinguish.
    s2_checks.check_gates(paths, evidence)
    # A sign change can span several samples exactly on the plane. In that
    # case a nonzero stretch inside the gate has no unique crossing point.
    # Ignore contact with the infinite extension beyond either end.
    for plane in planes:
        normal = np.asarray(plane["normal"], dtype=float)
        tangent = np.array([-normal[1], normal[0]]) / np.linalg.norm(normal)
        width = plane["half_width"]
        for i, path in enumerate(paths):
            offsets = path[:, [0, 2]] - np.asarray(plane["point"], dtype=float)
            # Compare unscaled products. Normalizing a diagonal first can
            # round one component enough to hide exact cancellation.
            on_plane = offsets[:, 0] * normal[0] == -offsets[:, 1] * normal[1]
            for start in np.flatnonzero(on_plane & np.roll(on_plane, -1)):
                a, b = offsets[[start, (start + 1) % len(path)]] @ tangent
                if max(min(a, b), -width) < min(max(a, b), width):
                    raise ValueError(f"line {i} runs along {plane.get('id', 'finish')} plane")
    for i, path in enumerate(paths):
        line = path[:, [0, 2]]
        hits = [_crossing_position(line, plane) for plane in planes]
        progress = [(hit - hits[0]) % len(line) for hit in hits]
        if any(b <= a for a, b in zip(progress, progress[1:])):
            raise ValueError(f"line {i}: checkpoint order requires distinct forward crossings")


def idat_blocks(stream, colour):
    """Read the compressed stream across chunk boundaries, including split zlib headers."""
    allow_key = colour == 0  # one optional transparency key before the first grayscale IDAT
    while True:
        length, kind = struct.unpack(">I4s", stream.read(8))
        if kind == b"IEND":
            # Pillow's verify() stops before this checksum. IEND must be empty and last.
            if length or stream.read(5) != struct.pack(">I", zlib.crc32(kind)):
                raise ValueError("invalid HD PNG end chunk")
            return
        if kind == b"tRNS":
            if not allow_key or length != 2 or struct.unpack(">H", stream.read(2))[0] > 255:
                raise ValueError("invalid HD PNG transparency key")
            allow_key = False
            length = 0
        if kind == b"IDAT":
            allow_key = False
            while length:
                data = stream.read(min(length, 65536))
                if not data:
                    raise ValueError("truncated IDAT")
                length -= len(data)
                yield data
        stream.seek(length + 4, 1)  # skip other chunks and the CRC


def check_scanlines(path, size, channels):
    # Pillow can accept a zlib stream ending after just one complete row.
    # Count filtered bytes without holding a second decoded atlas in memory.
    with path.open("rb") as stream:
        # Skip the signature and read the IHDR fields. Pillow verifies the CRCs.
        width, height, depth, colour, compression, filtering, interlace = struct.unpack(">II5B", stream.read(33)[16:29])
        if ((width, height) != size or depth != 8 or colour != (6 if channels == 4 else 0)
                or compression or filtering or interlace > 1):
            role = "atlas" if channels == 4 else "pane mask"
            raise ValueError(f"invalid HD {role}: {path.name}")
        rows = height
        if interlace:
            # One filter byte per nonempty row of each Adam7 pass (x origin, y origin, y stride).
            passes = ((0, 0, 8), (4, 0, 8), (0, 4, 8), (2, 0, 4), (0, 2, 4), (1, 0, 2), (0, 1, 2))
            rows = sum(len(range(y, height, dy)) for x, y, dy in passes if x < width)
        remaining = width * height * channels + rows
        pixels = zlib.decompressobj()
        for data in idat_blocks(stream, colour):
            while data:
                remaining -= len(pixels.decompress(data, 512 * 1024))
                if remaining < 0 or pixels.unused_data:
                    raise ValueError(f"excess HD image data: {path.name}")
                data = pixels.unconsumed_tail
        if remaining or not pixels.eof:
            raise ValueError(f"incomplete HD image data: {path.name}")


def check_pack(path, identifier, required):
    # Generated scenes use _cars2, but the HD generator uppercases the stem.
    stem = path.parent / identifier
    mask = path.parent / (identifier + "_hd_panes.png")
    status = s2_checks.check_hd(path, stem, required or mask.exists())
    if status.startswith("SKIP"):
        return "SKIP"
    metadata = s2_generation.load(path.parent / (identifier + "_hd_materials.json"))
    atlas = identifier + "_hd.png"
    if (metadata["track"] != identifier or metadata["atlas"] != atlas
            or metadata["pane_mask"] != mask.name):
        raise ValueError("HD metadata points to a different export")
    with Image.open(path.parent / atlas, formats=["PNG"]) as image:
        size = image.size
    with Image.open(mask, formats=["PNG"]) as panes:
        if panes.size != size or panes.mode != "L":
            raise ValueError("invalid HD pane mask")
        panes.verify()
    # verify() checks chunk CRCs without decoding pixels. Reopen each PNG
    # and release its pixel buffer before decoding the next one.
    for png, channels in ((path.parent / atlas, 4), (mask, 1)):
        try:
            check_scanlines(png, size, channels)
            with contextlib.closing(Image.open(png, formats=["PNG"])) as image:
                image.load()
        except (OSError, struct.error, zlib.error) as exc:
            raise ValueError(f"cannot decode {png.name}") from exc
    return "PASS"


def check_roster(scene, owners):
    models = {}
    for name, _, count, kind, owner, *_ in scene.parts:
        if kind == 1 and count:
            if owner in models:
                raise ValueError(f"duplicate body for owner {owner}")
            models[owner] = name.removesuffix("_body")
    if models != owners:
        raise ValueError("unexpected car identities or owner order")


def export_digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def layout_signature(scene):
    # Both rosters come from one prepared track. Compare the geometry in
    # drawing order so the car mesh indices do not affect the comparison.
    start, count = scene.track_range()
    points = scene.vertices["pos"][scene.indices[start:start + count]]
    # One fixed-size digest per array keeps line boundaries unambiguous.
    signature = sha256(sha256(points).digest())
    for line in scene.paths:
        signature.update(sha256(line).digest())
    return signature.hexdigest()


def surface_signature(surf, roads):
    """Compare the tags of corresponding triangles, independent of entry numbering."""
    if surf.default_tyre != roads.default_tyre:
        raise ValueError("SURF default tyre differs from the export settings")
    faces = set(np.unique(surf.face_ids).tolist())
    tags = {}
    for i in faces.union(surf.materials.values()):
        entry = surf.entries[i]
        effects = (entry.smoke, entry.dispersion, entry.roll, entry.skid)
        if entry.kind >= 0:
            row = roads.kinds[entry.kind]
            # The export stores the source values in three float32 columns.
            raw = tuple(np.asarray(row["grip"], dtype=np.float32).tolist())
            expected = surfaces.kind_class(row["name"], *row["grip"])
            if (entry.grip_raw != raw or entry.bump != row["bump"] or (entry.cls, entry.flags) != expected
                    or effects != (row["smoke"], row["dispersion"], row["roll_sound"], row["skid_sound"])):
                raise ValueError(f"SURF entry {i} differs from its source road kind")
        elif i == 0:
            # The exporter reserves the first entry for faces with no surface.
            if entry.flags or entry.bump or any(effects) or any(entry.grip) or any(entry.grip_raw):
                raise ValueError("SURF entry 0 carries surface data")
        elif not entry.cls or not (entry.flags & surfaces.FLAG_DERIVED) or any(entry.grip_raw):
            # Class defaults can supply normalized grip and effects, never raw road values.
            raise ValueError(f"SURF entry {i} is inconsistent with a derived material")
        if i in faces:
            # Derived rows have no source kind, but both rosters copy the same track.
            tags[i] = (entry.kind, entry.cls, entry.flags, entry.bump, entry.grip_raw, entry.grip, effects)

    # Hash one canonical byte per face. Unused entries and equivalent
    # duplicate tags must not affect the comparison.
    palette = tuple(sorted(set(tags.values())))
    remap = np.zeros(len(surf.entries), np.uint8)
    for i, tag in tags.items():
        remap[i] = palette.index(tag)
    return palette, sha256(remap[surf.face_ids]).digest()


def glow_masks(datdir, track, night):
    """The cutout comes from the indexed palette, before high-colour RGB substitution."""
    gfx = Path(s2_track.gfx_dir(datdir, track, night))
    table = s2_tex.MaterialTable(gfx / (track + ".MLB"), col_path=gfx / (track + ".COL"))
    red, green, blue = table.pal.astype(np.int16).T
    haze = (blue - red > 40) & (blue >= green)
    alpha = np.where(haze, 0, 255).astype(np.uint8)
    alpha[0] = 0
    masks = {}
    for offset in range(0, table.count * table.entry, table.entry):
        kind, _, u, v, _ = table.entry_at(offset)
        if kind == s2_export.MAT_GLOW:
            for frame, base in enumerate(table.frames(offset)):
                masks[base, u | (v << 16)] = alpha[table.indices(offset, frame)]
    return masks


def check_glow(scene, masks):
    if not masks:
        return
    if scene.atlas_w != flipbook.ATLAS_WIDTH:
        raise ValueError("invalid glow atlas width")
    start, count = scene.track_range()
    track = scene.indices[start:start + count]
    vertices = scene.vertices
    bases = vertices["tex_base"][track]
    sizes = vertices["tex_size"][track]
    patterns = vertices["pattern"][track] & 255
    alpha = np.frombuffer(scene.atlas, np.uint8)[3::4]
    for (base, size), mask in masks.items():
        # A later animation frame may have no direct vertex references.
        used = (bases == base) & (sizes == size)
        # Collision reads the first corner. A damaged reference there
        # must not hide a matching cutout on the other two corners.
        corners = used.reshape(-1, 3)
        if np.any(corners[:, 0] != corners[:, 1]) or np.any(corners[:, 0] != corners[:, 2]):
            raise ValueError(f"inconsistent glow material at {base}")
        if np.any(patterns[used] != export_track.PATTERN_ATLAS_ALPHA):
            raise ValueError(f"wrong glow cutout pattern at {base}")
        height, width = mask.shape
        rows = base + np.arange(height) * scene.atlas_w
        if rows[-1] + width > len(alpha) or not np.array_equal(alpha[rows[:, None] + np.arange(width)], mask):
            raise ValueError(f"wrong glow alpha at {base}")


def check_entry(row, source, roads, masks, path, owners, gates, require_hd):
    try:
        if path is None:
            raise ValueError("missing required export")
        export = export_digest(path)
        scene, animations = s2_checks.check_export(path, source)
        check_roster(scene, owners)
        s2_scene_checks.check_scene(scene, source[0])
        check_glow(scene, masks)
        surface = surface_signature(scene.surf, roads)
        row["animations"] = animations
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            valid = track_check.check(str(path), collision_floors=True)
        row["geometry"] = log.getvalue().strip()
        if not valid:
            raise ValueError("track_check failed")
        signature = layout_signature(scene)
        try:
            hd = check_pack(path, row["export"], require_hd)
        except (Exception, SystemExit) as exc:
            hd = "FAIL"
            row["errors"].append(f"HD: {exc}")
        # The CPU and pack checks reopen the scene independently.
        if export_digest(path) != export:
            raise ValueError("export changed during verification")
        row.update(cpu="PASS", hd=hd, export_sha256=export, layout_sha256=signature)
    except (Exception, SystemExit) as exc:
        row["cpu"] = "FAIL"
        row["errors"].append(f"CPU: {exc}")
        return
    if gates is not None:
        try:
            if row["layout"] not in gates:
                raise ValueError("missing measured planes")
            evidence = gates[row["layout"]]
            check_planes(scene.paths, evidence)
            row["gates"] = "PASS"
            row["checked_lines"] = len(scene.paths)
            row["checked_checkpoints_per_line"] = len(evidence["checkpoints"])
        except Exception as exc:
            row["gates"] = "FAIL"
            row["errors"].append(f"gates: {exc}")
    return signature, surface


def verify(args, report):
    entries = s2_verify.inventory(args)
    files = {name: path for name, path, *_ in entries}
    for path in args.trackdir.iterdir():
        name = path.name.upper()
        if name.startswith("S2MAP") and name.endswith("_HD_PANES.PNG"):
            if not files.get(name.removesuffix("_HD_PANES.PNG")):
                report["errors"].append(f"HD mask without export: {path.name}")
    gates = None
    if args.gates:
        raw = args.gates.read_bytes()
        report["gate_reference_sha256"] = sha256(raw).hexdigest()
        gates = json.loads(raw, object_pairs_hook=s2_generation.unique)
    if args.gates and not isinstance(gates, dict):
        raise ValueError("expected timing evidence by layout")
    expected = rosters()
    layouts = set()
    for layout, _, track, night, absent in entries:
        if layout.endswith("_CARS2"):
            continue
        if night and track + "H11.DAT" in s2_track.OPTIONAL_ARCHIVES:
            if absent and layout + "_CARS2" not in files:
                report["optional_absent"].append(layout)
            else:
                report["errors"].append(f"{layout}: unexpected input for a day-only circuit")
            continue
        layouts.add(layout)
        try:
            source = s2_checks.check_sources(args.datdir, track, night)
            roads = surfaces.Source.screamer2(args.datdir / "DATA", int(track.removeprefix("MAP")))
            masks = glow_masks(args.datdir, track, night)
            problem = None
        except (Exception, SystemExit) as exc:
            problem = f"source: {exc}"
        signatures = set()
        assignments = set()
        for suffix, owners in expected.items():
            name = layout + suffix
            row = dict(layout=layout, export=name, cpu="SKIP", hd="SKIP", gates="SKIP", errors=[])
            if problem:
                row["cpu"] = "FAIL"
                row["errors"].append(problem)
            else:
                signature = check_entry(row, source, roads, masks, files.get(name), owners, gates, args.require_hd)
                if signature is not None:
                    signatures.add(signature[0])
                    assignments.add(signature[1])
            report["entries"].append(row)
        if len(signatures) > 1:
            report["errors"].append(f"{layout}: rosters have different track geometry or racing lines")
        if len(assignments) > 1:
            report["errors"].append(f"{layout}: rosters have different surface assignments")
    if not layouts:
        report["errors"].append("no required layouts")
    if gates is not None and gates.keys() - layouts:
        report["errors"].append(f"unexpected gate identifiers {sorted(gates.keys() - layouts)}")


def review(args, prefix=""):
    report = dict(scope="structure only" if args.structure_only else "structure and supplied gates",
                  require_hd=args.require_hd, optional_absent=[], entries=[], errors=[])
    try:
        verify(args, report)
    except (OSError, ValueError) as exc:
        report["errors"].append(str(exc))
    for row in report["entries"]:
        print(prefix + row["export"], "CPU", row["cpu"], "HD", row["hd"], "gates", row["gates"], *row["errors"])
    for error in report["errors"]:
        print(prefix + error, file=sys.stderr)
    report["failed"] = bool(report["errors"] or any(row["errors"] for row in report["entries"]))
    return report


def compare(cpu, hd, measured):
    """Compare fresh reviews against the supported edition, including omissions common to both."""
    layouts = {"S2" + t + light for t in s2_track.TRACKS for light in "DN"}
    omitted = {"S2" + t + "N" for t in s2_track.TRACKS if t + "H11.DAT" in s2_track.OPTIONAL_ARCHIVES}
    expected = {(layout, layout + suffix) for layout in layouts - omitted for suffix in rosters()}
    errors = []
    tables = []
    for tier, report in (("CPU", cpu), ("HD", hd)):
        if report["failed"]:
            errors.append(f"{tier} verification failed")
        if sorted(report["optional_absent"]) != sorted(omitted):
            errors.append(f"{tier} optional omissions differ from the edition")
        rows = {(r["layout"], r["export"]): r for r in report["entries"]}
        if rows.keys() != expected or len(rows) != len(report["entries"]):
            errors.append(f"{tier} missing, duplicate or unexpected layout/export")
        tables.append(rows)
    if errors:
        return errors

    reference = cpu.get("gate_reference_sha256")
    if measured and (not reference or reference != hd.get("gate_reference_sha256")):
        errors.append("CPU and HD require the same gate reference")
    checkpoints = {}
    for layout, name in sorted(expected):
        a, b = (table[layout, name] for table in tables)
        if a["cpu"] != "PASS" or b["cpu"] != "PASS" or b["hd"] != "PASS":
            errors.append(f"{name}: incomplete CPU or HD verification")
        for field in ("export_sha256", "layout_sha256"):
            if a[field] != b[field]:
                errors.append(f"{name}: CPU and HD differ in {field}")
        if any(row["gates"] != ("PASS" if measured else "SKIP") for row in (a, b)):
            errors.append(f"{name}: inconsistent gate checks")
        elif measured:
            count = checkpoints.setdefault(layout, a.get("checked_checkpoints_per_line"))
            if not count or any(row.get("checked_lines") != track_check.MAX_CARS or
                                row.get("checked_checkpoints_per_line") != count for row in (a, b)):
                errors.append(f"{name}: inconsistent gate coverage")
    return errors


def review_pair(args):
    cpu = review(args, "CPU/")
    other = copy(args)
    other.trackdir, other.require_hd = args.compare_hd, True
    hd = review(other, "HD/")
    errors = compare(cpu, hd, bool(args.gates))
    for error in errors:
        print(error, file=sys.stderr)
    checks = [r["gates"] for tier in (cpu, hd) for r in tier["entries"]]
    summary = dict(passed=checks.count("PASS"), failed=checks.count("FAIL"), skipped=checks.count("SKIP"))
    print("Timing checks", summary["passed"], "passed,", summary["failed"], "failed,", summary["skipped"], "skipped")
    return dict(scope=cpu["scope"], cpu=cpu, hd=hd, gate_checks=summary, errors=errors, failed=bool(errors))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("datdir", type=Path)
    parser.add_argument("trackdir", type=Path)
    parser.add_argument("outdir", type=Path)
    tiers = parser.add_mutually_exclusive_group()
    tiers.add_argument("--require-hd", action="store_true")
    tiers.add_argument("--compare-hd", type=Path, metavar="HD_TRACKS",
                       help="also review a separate HD folder and compare all layouts to the CPU folder")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--structure-only", action="store_true")
    mode.add_argument("--gates", type=Path)
    parser.set_defaults(only=None)
    args = parser.parse_args(argv)
    output = args.outdir / "edition.json"
    if args.gates and args.gates.resolve() == output.resolve():
        parser.error("keep timing evidence separate from the report")
    if args.compare_hd and args.trackdir.resolve() == args.compare_hd.resolve():
        parser.error("choose separate CPU and HD folders")
    report = review_pair(args) if args.compare_hd else review(args)
    args.outdir.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(report["scope"], "FAIL" if report["failed"] else "PASS", output)
    return int(report["failed"])


if __name__ == "__main__":
    sys.exit(main())
