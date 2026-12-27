"""Read-only checks on unpacked S2 archive pairs and current SCRM exports."""

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

import content_index
import flipbook
import hd_textures
import physics_decode
import scrspl
import s2_3d
import s2_tex
import s2_track
import surfaces
import track_check
from scrm_io import load_scrm


def check_materials(table):
    """Both palettes use linear 256-texel strides. The two tables can differ in length."""
    textures = 0
    for i in range(table.count):
        offset = i * table.entry
        kind, record, u, v, palette = table.entry_at(offset)
        if kind in (0, s2_tex.MAT_FLAT):
            continue
        if not (0 <= u < 256 and v >= 0 and table.count * table.entry <= record <= len(table.mlb) - 8):
            raise ValueError(f"material {i}: invalid dimensions or texture record")
        if table.hic is not None and (palette < 0 or palette % 512 or palette // 2 + 256 > len(table.hic)):
            raise ValueError(f"material {i}: invalid palette reference")
        frames = table.frames(offset)
        if not frames:
            raise ValueError(f"material {i}: missing frames")
        for frame, base in enumerate(frames):
            if base < table.count * table.entry or base + v * 256 + u >= len(table.mlb):
                raise ValueError(f"material {i}: frame {frame} outside MLB")
        textures += 1
    if not textures:
        raise ValueError("no textured materials")


def check_sources(datdir, track, night):
    """Check inputs before the exporter's fallbacks or filtering."""
    gfx, hic = (Path(s2_track.gfx_dir(datdir, track, night, i)) for i in (1, 2))
    data = Path(datdir) / "DATA" / track
    required = [(gfx, (".UNR", ".MMP", ".MLB", ".COL")), (hic, (".MLB", ".HIC")),
                (data, ("OPP.SPL", "DAT.DTR"))]
    for folder, suffixes in required:
        for suffix in suffixes:
            path = folder / (track + suffix)
            if not path.is_file() or not path.stat().st_size:
                raise ValueError(f"missing or empty {folder.name}/{path.name}")
    for folder, palette in ((gfx, {"col_path": gfx / (track + ".COL")}),
                            (hic, {"hic_path": hic / (track + ".HIC")})):
        try:
            check_materials(s2_tex.MaterialTable(folder / (track + ".MLB"), **palette))
        except Exception as error:
            raise ValueError(f"{folder.name}/{track}.MLB: {error}") from error

    records = physics_decode.parse_track_data((data / (track + "DAT.DTR")).read_text(encoding="latin-1"))
    kinds = [row["id"] for row in records["road_kinds"] if row["id"] >= 0]
    if not kinds or len(kinds) != len(set(kinds)):
        raise ValueError("missing or duplicate DTR road kind")
    objects = s2_3d.parse_unr((gfx / (track + ".UNR")).read_bytes())
    instances, centre, _ = s2_track.parse_mmp((gfx / (track + ".MMP")).read_bytes())
    road = 0
    for inst in instances:
        if inst.raw[8] != -1 or inst.raw[1] not in (0, 1):
            continue
        if not 0 <= inst.obj < len(objects):
            raise ValueError(f"MMP object {inst.obj} outside UNR")
        if inst.raw[1] == 1:
            road += 1
            if inst.raw[15] not in kinds:
                raise ValueError(f"MMP road kind {inst.raw[15]} missing in DTR")
    if not road or len(centre) < 3:
        raise ValueError("MMP missing road pieces or centre points")

    splines = scrspl.parse((data / (track + "OPP.SPL")).read_bytes())
    if not splines or len(splines[0].points) < 3:
        raise ValueError("missing opponents' spline")
    spline = splines[0]
    nodes = scrspl.linked_order(spline)
    if not 0 <= spline.start_node < len(nodes) or any(
            not 0 <= p.value < len(nodes) or spline.points[p.value] is not nodes[(i + 1) % len(nodes)]
            for i, p in enumerate(nodes)):
        raise ValueError("opponents' spline links do not form one loop")
    start = np.array(nodes[0].p)[[0, 2]]
    forward = np.array(nodes[0].h_out)[[0, 2]] - start
    return set(kinds), start / s2_track.UNITS_PER_METRE, forward


def check_textures(s):
    v = s.vertices
    textured = np.isin(v["pattern"] & 255, (5, 6, 10))
    if not textured.any():
        raise ValueError("no atlas textures")
    base = v["tex_base"][textured].astype(np.uint64)
    size = v["tex_size"][textured].astype(np.uint64)
    last = base + (size >> 16) * s.atlas_w + (size & 65535)
    if ((size & 65535) >= s.atlas_w).any() or (last >= s.atlas_w * s.atlas_h).any():
        raise ValueError("texture extends outside atlas")
    atlas = np.frombuffer(s.atlas, np.uint8).reshape(s.atlas_h, s.atlas_w, 4)
    # Waterfall sheets use a separate pattern. Only plain atlas and cutout
    # vertices use their colour as an animation pointer (IsFlipbookVertex).
    animated = (np.isin(v["pattern"] & 255, (5, 6)) & ((v["color"] >> 24) == flipbook.FLIPBOOK_ALPHA)
                & ((v["pattern"] & flipbook.SHADE_FLAG) == 0))
    seen = {}
    for vertex in v[animated]:
        key = int(vertex["tex_base"]), int(vertex["tex_size"])
        colour = int(vertex["color"])
        if key not in seen:
            flipbook.atlas_sequence(atlas, *key, colour)
            seen[key] = colour
        elif seen[key] != colour:
            raise ValueError("inconsistent flipbook reference")
    return len(seen)


def check_export(path, source):
    header = content_index.read_header(path, course_sets=1, outline=False)
    if not header["models"]:
        raise ValueError("missing car mesh")
    s = load_scrm(path)
    if len(s.paths) != track_check.MAX_CARS or any(
            len(p) < 4 or not np.isfinite(p).all() or track_check.is_open([p]) for p in s.paths):
        raise ValueError("expected a full grid of closed, finite racing lines")
    if (len(s.indices) % 3 or (s.indices >= len(s.vertices)).any() or
            any(start % 3 for _, start, *_ in s.parts) or sum(p[3] == 0 for p in s.parts) != 1):
        raise ValueError("invalid triangle indices or track part")
    if not s.track_range()[1]:
        raise ValueError("empty track part")
    if any(not np.isfinite(s.vertices[key]).all() for key in ("pos", "normal", "uv")):
        raise ValueError("nonfinite mesh data")
    animations = check_textures(s)
    kinds, start, forward = source
    # load_scrm validates SURF runs, entry references and its track face range.
    if s.surf is None or s.surf.game != surfaces.GAMES["S2"]:
        raise ValueError("missing S2 SURF tags")
    used = {s.surf.entries[i].kind for i in np.unique(s.surf.face_ids)} - {-1}
    if not used or not used <= kinds:
        raise ValueError("missing or unknown SURF road kind")
    line = s.paths[0][:, [0, 2]]
    i = int(np.argmin(np.linalg.norm(line - start, axis=1)))
    if (line[(i + 1) % len(line)] - line[i - 1]) @ forward <= 0:
        raise ValueError("line 0 opposes the source start direction")
    return s, animations


def crossing(line, gate, label):
    """Fractional sample index of a unique forward crossing of a finite measured plane."""
    point, normal = np.asarray(gate["point"], float), np.asarray(gate["normal"], float)
    width = float(gate["half_width"])
    if (point.shape != (2,) or normal.shape != (2,) or not np.isfinite(point).all()
            or not math.isfinite(width) or width <= 0 or not 0 < np.linalg.norm(normal) < math.inf):
        raise ValueError(f"invalid {label} plane")
    distance = (line - point) @ (normal / np.linalg.norm(normal))
    indices = np.flatnonzero((distance < 0) != (np.roll(distance, -1) < 0))
    hits = []
    for i in indices:
        j = (i + 1) % len(line)
        t = distance[i] / (distance[i] - distance[j])
        if np.linalg.norm(line[i] + t * (line[j] - line[i]) - point) <= width:
            if distance[j] < distance[i]:
                raise ValueError(f"reversed {label} plane")
            hits.append(i + t)
    if len(hits) != 1:
        raise ValueError(f"{label} plane has {len(hits)} forward crossings")
    return hits[0]


def check_gates(paths, gates):
    checkpoints = gates["checkpoints"]
    ids = [g["id"] for g in checkpoints]
    if not ids or any(not isinstance(i, str) or not i.strip() for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("missing or duplicate checkpoint identifiers")
    for path in paths:
        line = path[:, [0, 2]]
        start = crossing(line, gates["finish"], "finish")
        previous = 0
        for gate in checkpoints:
            progress = (crossing(line, gate, "checkpoint " + gate["id"]) - start) % len(line)
            if progress <= previous:
                raise ValueError(f"checkpoint order at {gate['id']}")
            previous = progress


def check_hd(path, stem, required):
    files = [Path(str(stem) + suffix) for suffix in ("_hd.bin", "_hd.png", "_hd_materials.json")]
    if not required and not any(p.exists() for p in files):
        return "SKIP (no pack)"
    table, png, metadata = files
    for file in files:
        if not file.is_file():
            raise ValueError(f"missing {file.name}")
    with Image.open(png, formats=["PNG"]) as image:
        size = image.size
        image.verify()
    count = hd_textures.validate_animations(path, table, json.loads(metadata.read_text(encoding="utf-8")), size)
    return f"PASS ({count} animated)"
