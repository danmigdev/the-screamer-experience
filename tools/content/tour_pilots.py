"""Generate two original road blockouts as playable closed-loop track packs.

Run with a Python that has NumPy and Pillow, then run pack_build.py on the
track folders. All inputs are authored centerlines and procedural materials.
"""

import argparse
from dataclasses import dataclass
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np

import procgen as pg
from gltf_io import GltfBuilder
from make_samples import AUTHOR, CC0_TEXT, write_json, write_text
from sample_track import Centre, closed_rows, grid_slots, sky_panorama, strip, up_hint


@dataclass(frozen=True)
class Pilot:
    title: str
    description: str
    control: tuple
    half_width: float
    bank_scale: float
    crown: float
    mountain: bool


PILOTS = {
    "sierra_crossing": Pilot(
        "Sierra Crossing", "Narrow asphalt, switchbacks and a high descent above granite slopes.",
        (
            (-40, 0, -480), (-40, 1, -300), (-30, 8, -120), (30, 23, 20),
            (110, 34, 108), (213, 46, 145), (262, 52, 117), (240, 58, 77),
            (160, 66, 49), (120, 76, 9), (143, 88, -55), (207, 98, -100),
            (286, 106, -125), (325, 110, -188), (305, 98, -284), (239, 80, -385),
            (147, 60, -414), (114, 42, -501), (32, 18, -565), (-38, 3, -560),
        ),
        4.6, 4.4, 0.02, True,
    ),
    "plains_river": Pilot(
        "Plains and Rivers", "Broad crowned asphalt, fast sweepers and two low river crossings.",
        (
            (0, 3, -485), (-12, 7, -235), (-88, 15, 30), (-60, 18, 305),
            (143, 16, 567), (410, 11, 700), (675, 8, 740), (985, 15, 640),
            (1136, 26, 395), (1060, 28, 146), (1080, 18, -85), (1175, 10, -320),
            (1040, 7, -535), (810, 3, -685), (540, 7, -750), (260, 8, -730), (72, 5, -620),
        ),
        7.0, 2.0, 0.14, False,
    ),
}


def river_z(x):
    return -340.0 + 65.0 * np.sin((x + 180.0) / 410.0)


def road_points(pilot, line, rows, offsets):
    points = line.point(rows[:, None], offsets)
    points[:, :, 1] -= pilot.crown * np.abs(offsets) / pilot.half_width
    return points


def surface_mesh(acc, material, points, uv):
    rows, cols, _ = points.shape
    p = points.reshape(-1, 3)
    triangles = pg.orient(p, strip(rows, cols, closed=False), up_hint)
    acc.add(material, p, triangles, uvs=uv.reshape(-1, 2))


def road_textures(mountain):
    rng = np.random.default_rng(42)
    n = 256
    grain = pg.fbm(n, n, 18, 3, rng)
    asphalt = pg.tint(grain, (52, 56, 62), (96, 99, 100))
    across = (np.arange(n) + 0.5) / n
    edges = ((across > 0.012) & (across < 0.03)) | ((across > 0.97) & (across < 0.988))
    asphalt[:, edges] = (0.80, 0.82, 0.82)
    middle = np.abs(across - 0.5) < 0.006
    if not mountain:
        asphalt[: n // 2, middle] = (0.91, 0.71, 0.26)
    terrain = (
        pg.tint(pg.fbm(n, n, 8, 4, rng), (89, 87, 79), (184, 173, 150))
        if mountain else
        pg.tint(pg.fbm(n, n, 8, 4, rng), (82, 101, 52), (165, 159, 88))
    )
    return pg.to_image(asphalt), pg.to_image(terrain)


def materials(builder, pilot):
    result = {}
    for name, texture in zip(("asphalt", "ground"), road_textures(pilot.mountain)):
        image = builder.add_image(pg.encode(texture, "JPEG"), "image/jpeg", name,
                                  uri=f"textures/{name}.jpg")
        result[name] = builder.add_material(name, (1, 1, 1, 1), image, roughness=0.95)
    result["rail"] = builder.add_material("rail", pg.factor((161, 164, 163)), roughness=0.78)
    result["water"] = builder.add_material("river", pg.factor((53, 91, 107)), roughness=0.62)
    result["marking"] = builder.add_material("marking", pg.factor((228, 228, 218)), roughness=0.85)
    return result


def add_road(pilot, line, builder, mats):
    rows, s = closed_rows(line, 2)
    width = pilot.half_width
    offsets = np.linspace(-width, width, 7)
    points = road_points(pilot, line, rows, offsets)
    u, v = np.meshgrid((offsets + width) / (2 * width), s * line.tile(12.0))
    acc = pg.MeshAcc()
    surface_mesh(acc, mats["asphalt"], points, np.stack((u, v), axis=-1))
    node(builder, "road_asphalt", acc)

    shoulder = pg.MeshAcc()
    rails = pg.MeshAcc()
    for side in (-1, 1):
        offsets = side * np.array([width, width + 2.2, width + 6.5, width + 10.0])
        flank = road_points(pilot, line, rows, offsets)
        flank[:, :, 1] -= np.array([0.0, 0.09, 0.45, 1.4])
        surface_mesh(shoulder, mats["ground"], flank, flank[:, :, [0, 2]] / 6.0)
        if pilot.mountain:
            use = np.abs(line.k[rows[:-1]]) > 0.0025
        else:
            use = np.abs(line.pos[rows[:-1], 2] - river_z(line.pos[rows[:-1], 0])) < 26.0
        segments = np.flatnonzero(use)
        if not len(segments):
            continue
        side_rows = np.unique(np.concatenate((segments, segments + 1)))
        base = flank[side_rows, 1]
        p = np.stack((base, base + (0, 0.9, 0)), axis=1).reshape(-1, 3)
        # A jump between non-adjacent samples separates two sections of rail.
        t = strip(len(side_rows), 2, closed=False)[np.repeat(np.diff(side_rows) == 1, 2)]
        for faces in (t, t[:, [0, 2, 1]]):
            rails.add(mats["rail"], p, faces)
    node(builder, "shoulders", shoulder)
    node(builder, "guardrails", rails)

    # Start stripe keeps the point used by the racing-line and grid obvious.
    decal = pg.MeshAcc()
    near = np.array([line.n - 1, 1])
    stripe = road_points(pilot, line, near, offsets) + (0, 0.025, 0)
    surface_mesh(decal, mats["marking"], stripe, np.zeros((*stripe.shape[:2], 2)))
    node(builder, "decal_start", decal)


def node(builder, name, acc):
    if acc.triangle_count():
        builder.add_node(name, builder.add_mesh(name, acc.to_primitives()))


def terrain_grid(pilot, line):
    # A bounded mesh density keeps the blockout cheap to rebuild while
    # extending the horizon beyond the narrow road corridor.
    lo = line.pos[:, [0, 2]].min(axis=0)
    hi = line.pos[:, [0, 2]].max(axis=0)
    axes = []
    for low, high in zip(lo, hi):
        inner = np.arange(low - 140.0, high + 145.0, 14.0)
        tails = np.array([170.0, 450.0, 950.0])
        axes.append(np.concatenate((inner[0] - tails[::-1], inner, inner[-1] + tails)))
    x, z = np.meshgrid(*axes)
    river_distance = np.abs(z - river_z(x))
    if pilot.mountain:
        far = (
            64.0 + 53.0 * np.cos((x - 75.0) / 178.0) * np.sin((z + 210.0) / 142.0)
            + 28.0 * np.cos((x + 0.7 * z) / 97.0)
            + 92.0 * pg.smoothstep(65.0, 350.0, np.abs(x - 80.0))
        )
    else:
        valley = pg.smoothstep(15.0, 85.0, river_distance)
        rolling = 15.0 + 6.0 * np.sin(x / 199.0) + 9.0 * np.cos((z + 3.0 * x / 5.0) / 192.0)
        far = -11.0 + valley * (rolling + 11.0)
    near = line.pos[::7]
    xf, zf = x.ravel(), z.ravel()
    d, y = np.empty(len(xf)), np.empty(len(zf))
    for start in range(0, len(xf), 512):
        part = slice(start, start + 512)
        dist = (xf[part, None] - near[:, 0]) ** 2 + (zf[part, None] - near[:, 2]) ** 2
        index = np.argmin(dist, axis=1)
        d[part] = np.sqrt(np.min(dist, axis=1))
        y[part] = near[index, 1] - 2.0
    d, y = d.reshape(x.shape), y.reshape(x.shape)
    mix = pg.smoothstep(22.0, 62.0, d)
    ground = (1.0 - mix) * y + mix * far
    if not pilot.mountain:
        bank = pg.smoothstep(19.0, 31.0, river_distance)
        ground = far * (1.0 - bank) + ground * bank
    return np.stack((x, ground, z), axis=-1)


def add_world(pilot, line, builder, mats):
    ground = terrain_grid(pilot, line)
    land = pg.MeshAcc()
    surface_mesh(land, mats["ground"], ground, ground[:, :, [0, 2]] / 9.0)
    node(builder, "granite_slopes" if pilot.mountain else "prairie", land)
    if not pilot.mountain:
        x = np.arange(ground[:, :, 0].min(), ground[:, :, 0].max() + 20.0, 20.0)
        z = river_z(x)
        points = np.stack((np.repeat(x[:, None], 2, axis=1), np.full((len(x), 2), -5.0),
                           z[:, None] + np.array([-21.0, 21.0])), axis=-1)
        river = pg.MeshAcc()
        surface_mesh(river, mats["water"], points, points[:, :, [0, 2]] / 10.0)
        node(builder, "river", river)

        bridge = pg.MeshAcc()
        center = line.pos
        signed = center[:, 2] - river_z(center[:, 0])
        crossings = np.flatnonzero((signed < 0.0) != (np.roll(signed, -1) < 0.0))
        for i in crossings:
            x, y, z = center[i]
            yaw = math.atan2(line.d[i, 0], line.d[i, 2])
            for top, bottom, width, depth in (
                (y - 0.5, -12.0, 5.5, 3.5),
                (y - 0.2, y - 0.8, 2.0 * pilot.half_width + 4.0, 4.8),
            ):
                p, t, n, uv = pg.box((x, (top + bottom) / 2, z),
                                     (width, top - bottom, depth), yaw)
                bridge.add(mats["rail"], p, t, normals=n, uvs=uv)
        node(builder, "river_bridge_piers", bridge)


def make_pack(root, name, pilot):
    pack_id = "cc0_" + name
    folder = root / "tracks" / pack_id
    for child in ("models", "lines", "sky"):
        (folder / child).mkdir(parents=True, exist_ok=True)

    line = Centre(control=pilot.control, bank_scale=pilot.bank_scale, bank_limit=0.14)
    builder = GltfBuilder()
    mats = materials(builder, pilot)
    add_road(pilot, line, builder, mats)
    add_world(pilot, line, builder, mats)
    for i, (point, _, offset) in enumerate(grid_slots(line), start=1):
        point[1] -= pilot.crown * abs(offset) / pilot.half_width
        builder.add_node(f"grid_{i:02}", translation=tuple(point))
    builder.write_gltf(str(folder / "models" / "track.gltf"))

    # Engine paths follow the centre. Use the same sample points as the mesh
    # seam so the path cannot cut across the edge of a tight hairpin.
    rows = np.arange(0, line.n, 2)
    points = np.column_stack((line.pos[rows], line.bank[rows])).round(4).tolist()
    write_json(folder / "lines" / "racing_line.json", {"closed": True, "points": points})
    sky, fog, zenith = sky_panorama(seed=7 if pilot.mountain else 19)
    sky.save(folder / "sky" / "panorama.png")
    write_text(folder / "LICENSE.txt", CC0_TEXT.format(title=pilot.title).replace(
        "tools/content/make_samples.py", "tools/content/tour_pilots.py",
    ))
    write_json(folder / "pack.json", {
        "format": "openscreamer-pack",
        "format_version": 1,
        "type": "track",
        "id": pack_id,
        "name": pilot.title,
        "version": "1.0.0",
        "author": AUTHOR,
        "license": "CC0-1.0",
        "license_file": "LICENSE.txt",
        "original_work": True,
        "description": pilot.description,
        "track": {
            "model": "models/track.gltf",
            "road_prefixes": ["road"],
            "decal_prefixes": ["decal"],
            "racing_lines": [{"file": "lines/racing_line.json"}],
            "start_grid": {"node_prefix": "grid_"},
            "sky": {"panorama": "sky/panorama.png", "fog_colour": fog, "top_colour": zenith},
            "laps": 1,
            "texture_size": 256,
        },
    })
    step = line.length / line.n
    gain = np.roll(line.pos[:, 1], -1) - line.pos[:, 1]
    plan = line.pos[:, [0, 2]]
    delta = np.roll(plan, -1, axis=0) - plan
    angle = np.arctan2(delta[:, 0], delta[:, 1])
    turns = np.remainder(np.roll(angle, -1) - angle + math.pi, 2.0 * math.pi) - math.pi
    print(f"{pilot.title}: {line.length:.0f} m, {np.ptp(line.pos[:, 1]):.0f} m relief, "
          f"{100 * np.max(np.abs(gain)) / step:.1f}% max grade, "
          f"{step / np.max(np.abs(turns)):.0f} m tightest radius")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="destination content directory")
    parser.add_argument("--track", choices=PILOTS, help="generate just this pilot")
    args = parser.parse_args()
    for name, pilot in PILOTS.items():
        if args.track is None or args.track == name:
            make_pack(args.out, name, pilot)


if __name__ == "__main__":
    main()
