"""Inspect obstacle placements in a fresh local scene, with no collision response.

    python -I tools/s2/s2_obstacle_preview.py DATDIR SCENE.scrm NEW_DIRECTORY

Use the matching extracted data and generated S2 scene. The result is a private
camera reference. Do not install it or substitute it for a race or replay pack.
"""
import argparse
import math
from pathlib import Path
import re
import sys
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import export_track
import s1_drive_data
import s1_props
from s1_scenery import _member, _check_material, MAX_INDICES, MAX_VERTICES
import s2_3d
import s2_checks
import s2_track
import s2_verify_edition
import scrm_io
import scrspl


def placements(raw, models, road, centre):
    """Point list with a model row in place of elevation and no authored yaw."""
    groups = scrspl.parse(raw)
    if len(groups) != 1 or 8 + 56 * len(groups[0].points) != len(raw):
        raise ValueError("expected one complete obstacle list")
    points = groups[0].points
    if not centre or not 1 <= len(points) <= s1_props.MAX_PROPS:
        raise ValueError("missing road direction or invalid placement count")
    result = []
    units = s2_track.UNITS_PER_METRE
    if not all(math.isfinite(a) for a, _, _ in centre):
        raise ValueError("invalid road heading")
    for p in points:
        x, model, z = p.p
        if p.kind != 1 or not 0 <= model < models or p.h_in != (x, 0, z) or p.h_out != p.h_in:
            raise ValueError("unexpected obstacle point or model row")
        heights = road.heights(x, z)
        # Allow near-coincident faces at a joint, never choose between two decks.
        if (not heights or not all(math.isfinite(h) for h in heights)
                or max(heights) - min(heights) > 0.01 * units):
            raise ValueError("missing or ambiguous road support")
        angle, _, _ = min(centre, key=lambda a: (x - a[1])**2 + (z - a[2])**2)
        result.append((model, x / units, max(heights) / units, z / units, math.pi - angle))
    return result


def mesh(model, materials):
    vertices, indices = [], []
    for part in model.lods[0]:
        for offset in {face.material for face in part.faces}:
            if offset < 0:
                raise ValueError("invalid obstacle material")
            _check_material(materials.mlb, offset)

        def local(point):
            return tuple((a + b) / s2_track.UNITS_PER_METRE for a, b in zip(point, part.position))

        export_track.face_triangles(part, materials, local, vertices, indices)
    if not indices:
        raise ValueError("empty obstacle model")
    v = np.empty(len(vertices), scrm_io.VERTEX_DTYPE)
    for i, (p, n, uv, colour, pattern, base, size) in enumerate(vertices):
        v[i] = p, n, uv, colour & 0xffffffff, pattern, base, size
    v["pos"][:, 1] -= v["pos"][:, 1].min()
    return v, np.asarray(indices, np.uint32)


def append_preview(scene, models, places):
    if (scene.version != 5 or scene.surf is None or scene.surf.game != 2 or not places
            or any(part[3] == 7 for part in scene.parts)):
        raise ValueError("expected an unmodified S2 scene and obstacle placements")
    vertices, indices = [scene.vertices], [scene.indices]
    base = len(scene.vertices)
    if (sum(len(models[i][0]) for i, *_ in places) > MAX_VERTICES
            or sum(len(models[i][1]) for i, *_ in places) > MAX_INDICES):
        raise ValueError("obstacle preview exceeds geometry limits")
    for model, x, y, z, yaw in places:
        original, triangles = models[model]
        if base + len(original) > 0xffffffff:
            raise ValueError("too many preview vertices")
        v = original.copy()
        c, s = math.cos(yaw), math.sin(yaw)
        for key in ("pos", "normal"):
            X, _, Z = original[key].T
            v[key][:, 0], v[key][:, 2] = c * X + s * Z, c * Z - s * X
        v["pos"] += (x, y, z)
        if not all(np.isfinite(v[key]).all() for key in ("pos", "normal", "uv")):
            raise ValueError("nonfinite obstacle geometry")
        vertices.append(v)
        indices.append(triangles + base)
        base += len(v)
    start = len(scene.indices)
    scene.vertices = np.concatenate(vertices)
    scene.indices = np.concatenate(indices)
    scene.parts.append(["s2_obstacle_preview", start, len(scene.indices) - start, 7, 0xffffffff, (0, 0, 0), 0])
    s2_checks.check_textures(scene)


def preview(data, path, output):
    match = re.fullmatch(r"S2(MAP[0-9]+)([DN])(_CARS2)?\.SCRM", path.name.upper())
    if not match or match[1] not in s2_track.TRACKS:
        raise ValueError("expected a generated S2 track filename")
    track, night = match[1], match[2] == "N"
    if not path.is_file() or (night and s2_track.optional_night_absent(data, track)):
        raise ValueError("missing S2 scene or unsupported lighting")
    folder = data / "DATA" / track
    gfx = Path(s2_track.gfx_dir(data, track, night))
    names = _member(folder, track + "DAT.DTR", 1 << 20)
    if not s1_drive_data._value_lines(names.read_text(encoding="latin-1"), names.name, "OSTACLES"):
        if (folder / (track + "OST.SPL")).exists():
            raise ValueError("obstacle list without models")
        return 0
    rows = s1_props._definitions(names)
    if any(len(set(row)) != 1 for row in rows):
        raise ValueError("ambiguous obstacle model selection")
    source = s2_checks.check_sources(data, track, night)
    scene, _ = s2_checks.check_export(path, source)
    s2_verify_edition.check_roster(scene, s2_verify_edition.rosters()[match[3] or ""])
    objects, instances = s2_track.load_track(data, track, night)
    road = export_track.RoadHeight(objects, [a for a in instances if a.raw[1] == 1])
    _, centre, _ = s2_track.parse_mmp((gfx / (track + ".MMP")).read_bytes())
    raw = _member(folder, track + "OST.SPL", 8 + 56 * s1_props.MAX_PROPS).read_bytes()
    places = placements(raw, len(rows), road, centre)
    materials = export_track.Materials((gfx / (track + ".MLB")).read_bytes(),
                                       export_track.load_palette(gfx / (track + ".COL")))
    models = [mesh(s2_3d.parse_object(_member(gfx, row[0], 8 << 20).read_bytes()), materials) for row in rows]
    append_preview(scene, models, places)
    # A new directory also prevents accidental pairing with stale neighbouring packs.
    output.mkdir()
    with tempfile.TemporaryDirectory(dir=output) as temp:
        dest = Path(temp) / path.name
        scrm_io.save_scrm(scene, dest, trailing=True)
        s2_checks.check_export(dest, source)
        dest.rename(output / path.name)
    return len(places)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("scene", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(preview(args.data, args.scene, args.output), "obstacles for visual review only")
