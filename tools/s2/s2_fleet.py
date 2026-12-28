"""Read-only inventory of Screamer 2 car inputs and optional generated content index.

    python -I tools/s2/s2_fleet.py DATDIR [--index CONTENT.json] [--json]

DATDIR contains the validated unpacked archives. Each indexed layout must
offer the complete fleet exactly once across its sets. Eligibility is a
separate check. Keep the optional source and role report private.
"""

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import content_index  # noqa: E402
import export_track  # noqa: E402
import s2_3d  # noqa: E402
import s2_cars  # noqa: E402

# Archive/member indices in the edition documented in s2_cars.py.
TEAMS = range(1, 5)
LEAGUE = range(1, 5)
BONUS = 5
STATE_BITS = ("brake", "front_blur", "front_damage", "rear_damage", "right_damage", "left_damage", "rear_blur")
STATES = 1 << len(STATE_BITS)
CORNERS = {"fl", "fr", "bl", "br"}


def identity(team, model):
    """Match s2_export.add_cars part prefixes and content_index.Index.add_cars."""
    if type(team) is not int or team not in TEAMS or type(model) is not int or model not in (*LEAGUE, BONUS):
        raise ValueError(f"unknown fleet slot {team}.{model}")
    part = f"s2_{team}{model}"
    return dict(id="s2_" + part, part=part, team=team, model=model, bonus=model == BONUS)


@dataclass(frozen=True)
class Material:
    kind: int
    count: int
    changes: tuple
    intact_controls: tuple = ()


def materials(data, palette, high):
    """Resolve each frame before the exporter's frame-zero and empty-material fallbacks."""
    step = 32 if high else 16
    if high:
        size, declared = struct.unpack_from("<2I", palette)
        if not size or size % 512 or size + 8 != len(palette):
            raise ValueError("invalid HIC palette size")
    elif len(palette) != 768:
        raise ValueError("invalid COL palette size")
    result = {}
    first = len(data)
    offset = 0
    while offset < first:
        kind, record, u, v = struct.unpack_from("<4i", data, offset)
        if kind and kind != export_track.MAT_FLAT:
            if not offset + step <= record <= len(data) - 8 or not 0 <= u < 256 or v < 0:
                raise ValueError(f"invalid material record at {offset}")
            first = min(first, record)
        offset += step
    if not first or offset != first:
        raise ValueError("misaligned material table")
    if high and declared != first // step - 1:
        raise ValueError("HIC material count differs from MLB")
    for offset in range(0, first, step):
        kind, record, u, v = struct.unpack_from("<4i", data, offset)
        if not kind:
            continue
        if kind == export_track.MAT_FLAT:
            result[offset] = Material(kind, 0, ())
            continue
        if high:
            address, = struct.unpack_from("<i", data, offset + 16)
            if address % 512 or not 0 <= address <= size - 512:
                raise ValueError(f"material {offset}: invalid HIC palette reference")
        count, = struct.unpack_from("<i", data, record)
        end = record + 8 + count * 4
        if count not in (1, STATES) or end > len(data):
            raise ValueError(f"material {offset}: invalid state frame count")
        frames = struct.unpack_from(f"<{count}i", data, record + 8)
        for state, base in enumerate(frames):
            if base < end or base + v * 256 + u >= len(data):
                raise ValueError(f"material {offset}: invalid frame {state}")
        # A static material has one frame. A state bit can affect only some
        # combinations of the other bits, e.g. a lamp on a damaged panel.
        changes = tuple(name for bit, name in enumerate(STATE_BITS) if count == STATES and any(
            frames[state] != frames[state ^ (1 << bit)] for state in range(STATES)))
        # CarMaterials.lamp compares intact states 0 and 1. A change only
        # after damage cannot establish that role or a spinning hub.
        intact = tuple(name for bit, name in enumerate(STATE_BITS)
                       if count == STATES and name in ("brake", "front_blur", "rear_blur")
                       and frames[0] != frames[1 << bit])
        result[offset] = Material(kind, count, changes, intact)
    if not result:
        raise ValueError("empty material table")
    return result


def corner(position):
    x, _, z = position
    if not x or not z:
        raise ValueError("wheel pivot on centre line")
    return ("f" if z < 0 else "b") + ("l" if x > 0 else "r")


def lod_roles(parts, table, level):
    """Identify wheels by shape, pivot and animation. Mesh names are not identifiers."""
    body, tyres, hubs, unplaced = [], {}, {}, []
    glazing, brake = set(), set()
    for i, mesh in enumerate(parts):
        if not mesh.vertices or not mesh.faces or len(mesh.uvs) != len(mesh.vertices):
            raise ValueError(f"block {i}: incomplete geometry")
        refs = {f.material for f in mesh.faces}
        if refs - table.keys():
            raise ValueError(f"block {i}: unknown material offset {min(refs - table.keys())}")
        for face in mesh.faces:
            if any(not 0 <= v < len(mesh.vertices) for v in face.indices):
                raise ValueError(f"block {i}: invalid vertex reference")
        axes = list(zip(*mesh.vertices))
        x, _, z = mesh.position
        hub = len(mesh.faces) == 1 and len(mesh.faces[0].indices) == 4 and len(set(axes[0])) == 1
        if not hub and not (x and z):
            body.append(i)
            glazing.update(ref for ref in refs if table[ref].kind == export_track.MAT_REFLECTION)
            brake.update(ref for ref in refs if "brake" in table[ref].intact_controls)
            continue
        if not all(min(axis) < 0 < max(axis) for axis in axes[1:]):
            raise ValueError(f"block {i}: wheel geometry misses pivot")
        if hub:
            if not any({"front_blur", "rear_blur"}.intersection(table[ref].intact_controls) for ref in refs):
                raise ValueError(f"block {i}: hub without blur states")
            if mesh.position == (0, 0, 0):
                unplaced.append(i)
                continue
        key = corner(mesh.position)
        group = hubs if hub else tyres
        if key in group:
            raise ValueError(f"duplicate wheel role at {key}")
        group[key] = i
    if not body:
        raise ValueError("no body geometry")
    if level == len(s2_3d.LOD_TABLES) - 1:
        if len(body) != 1 or tyres or hubs or unplaced:
            raise ValueError("unexpected wheels on single-body distant LOD")
    else:
        if not glazing or not brake or tyres.keys() != CORNERS:
            raise ValueError("missing glazing, brake lamp or tyre role")
        # A middle-detail hub can have no pivot. Only one missing corner can
        # be resolved without a name. Check its local lateral offset as well.
        if level == 1 and len(unplaced) == 1 and len(CORNERS - hubs.keys()) == 1:
            hubs[next(iter(CORNERS - hubs.keys()))] = unplaced[0]
        elif unplaced or hubs.keys() != CORNERS:
            raise ValueError("missing or ambiguous hub pivot")
        for key, index in hubs.items():
            tyre, disc = parts[tyres[key]], parts[index]
            width = min(max(axis) - min(axis) for axis in zip(*tyre.vertices))
            if (not width or disc.vertices[0][0] * tyre.position[0] <= 0 or
                    (index not in unplaced and math.dist(tyre.position, disc.position) > width / 4)):
                raise ValueError(f"hub pivot differs from tyre at {key}")
    return dict(body=body, tyres=tyres, hubs=hubs, inferred_hubs=unplaced,
                glazing=sorted(glazing), brake=sorted(brake))


def inspect_variant(datdir, team, model, night, high):
    folder = Path(s2_cars.car_dir(datdir, team, night, 2 if high else 1))
    prefix = f"AUTO{model}"

    def read(suffix):
        path = folder / (prefix + suffix)
        if not path.is_file():
            raise ValueError(f"missing {path.name}")
        return path.read_bytes()

    palette = read(".HIC" if high else ".COL")
    table = materials(read(".MLB"), palette, high)
    if not high:
        small = materials(read(".WLB"), palette, False)
        if {k: (v.kind, v.count) for k, v in small.items()} != {k: (v.kind, v.count) for k, v in table.items()}:
            raise ValueError("WLB and MLB material roles differ")
        # WLB can simplify damage. Match the intact controls at each
        # material offset without comparing addresses across tables.
        for ref, mat in table.items():
            if small[ref].intact_controls != mat.intact_controls:
                raise ValueError(f"material {ref}: WLB and MLB intact controls differ")
    obj = s2_3d.parse_object(read(".3DX"))
    roles = []
    for level, parts in enumerate(obj.lods):
        try:
            roles.append(lod_roles(parts, table, level))
        except ValueError as exc:
            raise ValueError(f"LOD {level}: {exc}") from exc
    for key in CORNERS:
        near, middle = (obj.lods[i][roles[i]["tyres"][key]] for i in (0, 1))
        width = min(max(axis) - min(axis) for axis in zip(*near.vertices))
        if math.dist(near.position, middle.position) > width / 4:
            raise ValueError(f"{key} tyre pivot changes across detail levels")
    state_roles = {str(ref): mat.changes for ref, mat in table.items() if mat.changes}
    variant = dict(archive=folder.name, member=prefix, night=night, palette="HIC" if high else "COL",
                   lods=roles, animated=state_roles)
    # Compare shapes directly in memory. Different paint or source labels alone
    # do not make a second bonus model. Never publish geometry in the report.
    shape = sorted(tuple(a + b for a, b in zip(m.position, v)) for m in obj.lods[0] for v in m.vertices)
    pivots = {key: tuple(value / export_track.UNITS_PER_METRE for value in obj.lods[0][i].position)
              for key, i in roles[0]["tyres"].items()}
    return variant, shape, pivots


def inventory(datdir):
    entries, pivots, bonuses = [], {}, {}
    for team in TEAMS:
        for model in (*LEAGUE, BONUS):
            entry = identity(team, model)
            variants = []
            for night in (False, True):
                for high in (False, True):
                    try:
                        variant, shape, centres = inspect_variant(datdir, team, model, night, high)
                    except (OSError, ValueError, struct.error, s2_3d.FormatError) as exc:
                        archive = Path(s2_cars.car_dir(datdir, team, night, 2 if high else 1)).name
                        raise ValueError(f"{archive}/AUTO{model}: {exc}") from exc
                    if entry["bonus"]:
                        seen = bonuses.setdefault((night, high), [])
                        if shape in seen:
                            raise ValueError(f"{entry['id']}: duplicate bonus geometry in {variant['archive']}")
                        seen.append(shape)
                    # add_cars and cars_only load the daytime indexed mesh
                    # for every track. High colour changes the palette only.
                    if not night and not high:
                        pivots[entry["id"]] = centres
                    variants.append(variant)
            entries.append(dict(entry, variants=variants))
    return entries, pivots


def check_set(path, ids, parts, pivots):
    """Match the index's preview order to actual body owners and their related parts."""
    if len(set(ids)) != len(ids) or set(ids) - parts.keys():
        raise ValueError(f"{path.name}: unknown or duplicate fleet identifier")
    header = content_index.read_header(path, outline=False)
    expected = {i: parts[cid] for i, cid in enumerate(ids)}
    if header["version"] != 5 or header["model_by_owner"] != expected:
        raise ValueError(f"{path.name}: preview order differs from generated model owners")
    # read_header has checked the v5 part count, draw ranges and file size.
    # add_cars appends one contiguous index range per model. Keep the order
    # of car_parts here, independent of how the part records are arranged.
    roles = [(1, "body"), (4, "lamps")]
    for corner in sorted(CORNERS):
        roles.extend(((2, corner), (3, corner + "_hub")))
    draws = dict.fromkeys((i, kind, prefix + "_" + suffix)
                          for i, prefix in expected.items() for kind, suffix in roles)
    centres = {i: {} for i in expected}
    other_end = 0
    with path.open("rb") as stream:
        head = stream.read(60)
        vertices, indices, part_count = struct.unpack_from("<3I", head, 8)
        for _ in range(part_count):
            record = stream.read(64)
            start, count, kind, owner = struct.unpack_from("<4I", record, 32)
            # The engine accepts both 4 and 5 as lamp draws. A later kind 5
            # would replace the S2 exporter's verified kind 4 for this owner.
            if kind not in (1, 2, 3, 4, 5):
                if count:
                    other_end = max(other_end, start + count)
                continue
            name = record[:32].split(b"\0", 1)[0].decode("latin-1")
            key = (owner, kind, name)
            if not count or key not in draws or draws[key] is not None:
                raise ValueError(f"{path.name}: empty, duplicate or wrong owner for part {name}")
            draws[key] = start, count
            if kind in (2, 3):
                wheel = name[len(expected[owner]) + 1:].removesuffix("_hub")
                x, y, z, radius = struct.unpack_from("<4f", record, 48)
                # car_parts writes centre height twice. The engine reads the
                # second copy separately for wheel spin, including the hub.
                if not math.isfinite(radius) or radius != y:
                    raise ValueError(f"{path.name}: wheel radius differs from pivot height at {name}")
                position = x, y, z
                if centres[owner].setdefault(wheel, position) != position:
                    raise ValueError(f"{path.name}: tyre and hub pivots differ at {name}")
        # Additional scenery can occupy indices between the track and the cars.
        index_end = indices
        for (_, _, name), draw in reversed(draws.items()):
            if draw is None:
                raise ValueError(f"{path.name}: missing part {name}")
            start, count = draw
            if start % 3 or start + count != index_end or start < other_end:
                raise ValueError(f"{path.name}: incorrect index range for part {name}")
            index_end = start

        # Only the contiguous car draws. A valid range can still reference a
        # missing vertex, which the scene loader rejects before rendering.
        stream.seek(60 + 64 * part_count + 48 * vertices + 4 * index_end)
        remaining = indices - index_end
        while remaining:
            count = min(remaining, 65536)
            data = stream.read(4 * count)
            if len(data) != 4 * count or any(i >= vertices for i, in struct.iter_unpack("<I", data)):
                raise ValueError(f"{path.name}: invalid car vertex reference")
            remaining -= count
    for owner, cid in enumerate(ids):
        if centres[owner] != pivots[cid]:
            raise ValueError(f"{path.name}: wheel pivots differ from source daytime indexed mesh for {cid}")


def check_index(index, entries, pivots):
    data = json.loads(index.read_text(encoding="utf-8"))
    if data["format"] != "openscreamer-content-index" or data["version"] != 1:
        raise ValueError("unsupported content index")
    parts = {entry["id"]: entry["part"] for entry in entries}
    cars = [c for c in data["cars"] if c["game"] == "s2"]
    if len(cars) != len(parts) or {car["id"]: car["part"] for car in cars} != parts:
        raise ValueError("missing, duplicate or incorrect fleet identity")
    games = [g for g in data["games"] if g["id"] == "s2"]
    if len(games) != 1 or len(games[0]["cars"]) != len(parts) or set(games[0]["cars"]) != parts.keys():
        raise ValueError("incomplete or duplicate fleet in game catalogue")
    tracks = [track for track in data["tracks"] if track["game"] == "s2"]
    layouts = {track["id"] for track in tracks}
    listed = games[0]["tracks"]
    if (not layouts or len(layouts) != len(tracks) or not isinstance(listed, list)
            or any(not isinstance(key, str) or not key for key in listed)
            or len(listed) != len(layouts) or set(listed) != layouts):
        raise ValueError("incomplete or duplicate S2 track catalogue")
    # ContentIndex looks up identifiers across titles. A foreign record using
    # an S2 identifier can make the generated choice ambiguous at runtime.
    for rows, ids in ((data["cars"], parts), (data["tracks"], layouts)):
        if any(row["game"] != "s2" and row["id"] in ids for row in rows):
            raise ValueError("another game reuses an S2 identifier")
    count = 0
    for track in tracks:
        layout = track["id"]
        seen = set()
        if not track["sets"]:
            raise ValueError(f"{layout}: S2 track without a model set")
        for group in track["sets"]:
            name = Path(group["file"])
            if name.anchor or name.suffix.lower() != ".scrm":
                raise ValueError("expected a relative SCRM path")
            ids = group["cars"]
            if not isinstance(ids, list) or not ids:
                raise ValueError(f"{layout}: empty or invalid model set")
            repeated = seen.intersection(ids)
            if repeated:
                raise ValueError(f"{layout}: duplicate generated cars: {sorted(repeated)}")
            check_set(index.parent / name, ids, parts, pivots)
            seen.update(ids)
            count += 1
        if seen != parts.keys():
            raise ValueError(f"{layout}: missing generated cars: {sorted(parts.keys() - seen)}")
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("datdir", type=Path)
    parser.add_argument("--index", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        entries, pivots = inventory(args.datdir)
        sets = check_index(args.index, entries, pivots) if args.index else None
    except (OSError, ValueError, KeyError, TypeError, struct.error) as error:
        print(f"fleet check failed: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(dict(format="tse-s2-fleet", version=1, entries=entries, checked_sets=sets), indent=2))
    else:
        variants = [v for e in entries for v in e["variants"]]
        levels = [lod for variant in variants for lod in variant["lods"]]
        inferred = sum(len(lod["inferred_hubs"]) for lod in levels)
        print(f"{len(entries)} cars, {sum(e['bonus'] for e in entries)} bonus cars, "
              f"{len(variants)} lighting/palette variants, {len(levels)} LODs, {inferred} inferred hub pivots")
        print(f"{sets} generated sets verified" if sets is not None else "SKIP generated sets (no --index)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
