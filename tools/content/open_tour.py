"""Export original point-to-point stages for CourseScene.

Each stage is a standalone course. The original CC0 sample roadster is built
locally with the pack tools. No classic-game data is needed.
"""

import argparse
from dataclasses import dataclass
import io
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

from make_samples import make_car
import pack_build
import procgen as pg
from sample_track import Centre, sky_panorama, strip, up_hint
import scpk
from scrm_io import Scrm, VERTEX_DTYPE, save_scrm
from tour_pilots import road_points, road_textures


@dataclass(frozen=True)
class Stage:
    name: str
    region: str
    start: tuple
    end: tuple
    control: tuple
    half_width: float
    crown: float
    mountain: bool
    seconds: int


STAGES = {
    "sierra_crossing": Stage(
        "Sierra Crossing", "Sierra Nevada", (-121.10, 38.24), (-119.44, 38.96),
        (
            (0, 0, 0), (0, 0, 220), (22, 34, 600), (135, 75, 1030),
            (360, 121, 1360), (675, 165, 1425), (866, 183, 1510),
            (855, 201, 1680), (630, 224, 1750), (374, 251, 1790),
            (253, 271, 1930), (400, 297, 2060), (725, 332, 2090),
            (1020, 366, 2220), (1120, 412, 2610), (1280, 476, 3080),
            (1470, 541, 3540), (1430, 603, 3950), (1130, 661, 4330),
            (850, 719, 4755), (450, 774, 5100), (530, 801, 5460),
            (860, 823, 5770), (1380, 830, 6120), (1720, 819, 6560),
            (1670, 780, 7000), (1300, 710, 7450), (1040, 640, 7870),
            (1100, 570, 8320), (1440, 518, 8670), (1690, 470, 9080),
            (1510, 406, 9490), (1020, 336, 9910), (690, 284, 10520),
            (830, 250, 11080), (1290, 227, 11570), (1500, 205, 12070),
            (1400, 172, 12630), (1230, 155, 13060), (1150, 153, 13450),
            (1200, 154, 13840), (1020, 137, 14090), (600, 123, 14180),
            (362, 114, 14310), (425, 111, 14470), (713, 108, 14480),
            (930, 100, 14600), (842, 95, 14785), (470, 88, 14880),
            (208, 80, 15210), (245, 63, 15610), (546, 53, 15920),
            (960, 53, 16000), (1260, 57, 16248), (1340, 61, 16700),
            (1170, 67, 17100), (885, 68, 17410), (602, 64, 17920),
            (620, 64, 18260), (750, 64, 18620), (1090, 73, 19200),
            (1320, 81, 19480), (1420, 82, 19910),
        ),
        4.6, 0.03, True, 640,
    ),
    "plains_river": Stage(
        "Plains and Rivers", "Central Plains", (-100.06, 40.55), (-95.62, 40.31),
        (
            (0, 0, 0), (0, 0, 260), (95, 3, 1050), (383, 12, 2000),
            (790, 24, 2850), (1505, 38, 3850), (2100, 33, 4850),
            (2195, 19, 5650), (2048, 5, 6470), (1780, 0, 7350),
            (1640, 17, 8170), (1900, 31, 8925), (2250, 46, 9760),
            (2230, 29, 10400), (1990, 13, 11060), (1970, 12, 11680),
            (2125, 16, 12270), (2620, 30, 13000), (3200, 45, 13850),
            (3320, 58, 14400), (3140, 63, 14900), (2830, 49, 15400),
            (2675, 31, 16150), (2880, 23, 17000), (3470, 30, 17800),
            (3910, 47, 18680), (3760, 67, 19360), (3530, 81, 20220),
            (3620, 79, 20950), (4170, 52, 21700), (4780, 43, 22640),
            (4830, 28, 23470), (4580, 16, 24110), (4210, 17, 24780),
            (3950, 19, 25490), (4000, 19, 25900), (4090, 19, 26350),
        ),
        7.0, 0.14, False, 680,
    ),
}


ATLAS_SIZE = 256
ATLAS_PATTERN = 5
GROUND_FILL = 254  # CollisionWorld skips this distant fill, like the classic exporters.
GRID_ROWS = 10


def rgba(rgb, alpha=255):
    color = np.asarray(rgb, dtype=np.uint32)
    return color[..., 0] | (color[..., 1] << 8) | (color[..., 2] << 16) | (alpha << 24)


class Geometry:
    def __init__(self):
        self.vertices = []
        self.indices = []
        self.first = 0

    def add(self, points, triangles, color, texcoords=None, normal=None):
        points = points.reshape(-1, 3)
        triangles = np.asarray(triangles)
        if normal is None:
            normal = pg.vertex_normals(points, triangles)
        # Reflect local X for course space (engine +Z continues to be forward).
        # Swap winding with the handedness change, as the pack importer does.
        verts = np.zeros(len(points), dtype=VERTEX_DTYPE)
        verts["pos"] = points * (-1, 1, 1)
        verts["normal"] = normal * (-1, 1, 1)
        verts["color"] = color
        if texcoords is not None:
            verts["uv"] = texcoords
            verts["pattern"] = ATLAS_PATTERN
            verts["tex_size"] = (ATLAS_SIZE - 1) | ((ATLAS_SIZE - 1) << 16)
        self.vertices.append(verts)
        self.indices.append((triangles[:, [0, 2, 1]].ravel() + self.first).astype(np.uint32))
        self.first += len(verts)


def add_road(geo, stage, line):
    width = stage.half_width
    rows = np.arange(line.n)
    columns = np.linspace(-width, width, 5)
    cols = len(columns)
    points = road_points(stage, line, rows, columns).reshape(-1, 3)
    triangles = pg.orient(points, strip(line.n, cols, closed=False), up_hint)
    normal = pg.vertex_normals(points, triangles)
    # The legacy atlas clamps each material to one rectangle. Split the rows at
    # longitudinal texture repeats while keeping the original shared normals.
    pairs = np.stack((rows[:-1], rows[1:]), axis=1)
    source_rows = (pairs[:, :, None] * cols + np.arange(cols)).ravel()
    v0 = rows[:-1] % 4 / 4.0
    u = np.broadcast_to(np.linspace(0, 255, cols), (*pairs.shape, cols))
    v = np.broadcast_to(np.stack((v0, v0 + 0.25), axis=1)[:, :, None] * 255, u.shape)
    uv = np.stack((u, v), axis=-1).reshape(-1, 2)
    points = points[source_rows]
    local = np.arange(len(pairs))[:, None, None] * (2 * cols)
    faces = (strip(2, cols, closed=False)[None, :, :] + local).reshape(-1, 3)
    geo.add(points, pg.orient(points, faces, up_hint), rgba((255, 255, 255)), uv, normal[source_rows])

    # Broad flanks visually support the road above the lower background mesh.
    # Taper into the terrain without covering any of the driving ribbon.
    shoulder_color = rgba((130, 120, 98) if stage.mountain else (123, 128, 73))
    for side in (-1, 1):
        offsets = side * (width + np.array([0.0, 2.5, 12.0, 26.0]))
        shoulder = road_points(stage, line, rows, offsets)
        shoulder[:, :, 1] -= (0.0, 0.09, 2.0, 16.0 if stage.mountain else 7.0)
        faces = pg.orient(shoulder.reshape(-1, 3), strip(line.n, 4, closed=False), up_hint)
        geo.add(shoulder, faces, shoulder_color)


def river(x):
    return 11350.0 + 650.0 * np.sin((x - 2200.0) / 3100.0)


def add_landscape(geo, stage, line):
    bounds = line.pos[:, [0, 2]]
    low, high = bounds.min(axis=0) - 950.0, bounds.max(axis=0) + 950.0
    axes = [np.arange(a, b + 1, 70.0) for a, b in zip(low, high)]
    x, z = np.meshgrid(*axes)
    distance, nearest = cKDTree(bounds).query(np.column_stack((x.ravel(), z.ravel())))
    d = distance.reshape(x.shape)
    height = line.pos[nearest, 1].reshape(x.shape)
    if stage.mountain:
        rise = 65.0 + 55.0 * np.cos(x / 430.0) * np.sin(z / 580.0)
        ground = height - 12.0 + pg.smoothstep(100.0, 640.0, d) * rise
        tones = (np.array((99, 93, 81)), np.array((179, 171, 149)))
    else:
        hill = height - 4.0 + pg.smoothstep(110.0, 320.0, d) * (
            9.0 + 6.0 * np.cos((x + 0.3 * z) / 440.0) + 7.0 * np.sin(z / 530.0)
        )
        bank = pg.smoothstep(20.0, 125.0, np.abs(z - river(x)))
        ground = bank * hill + (1.0 - bank) * -8.5
        ground = np.minimum(ground, height - 3.0)
        tones = (np.array((107, 115, 65)), np.array((166, 157, 88)))
    tint = 0.5 + 0.35 * np.sin(x / 312.0) * np.cos(z / 433.0)
    color = rgba(tones[0] + (tones[1] - tones[0]) * tint.ravel()[:, None], GROUND_FILL)
    p = np.stack((x, ground, z), axis=-1)
    geo.add(p, pg.orient(p.reshape(-1, 3), strip(*x.shape, closed=False), up_hint), color)
    if not stage.mountain:
        x = np.arange(low[0], high[0], 24.0)
        shape = (len(x), 2)
        p = np.stack((np.broadcast_to(x[:, None], shape), np.full(shape, -5.0),
                      river(x)[:, None] + np.array([-31.0, 31.0])), axis=-1)
        geo.add(p, pg.orient(p.reshape(-1, 3), strip(*shape, closed=False), up_hint), rgba((63, 104, 119), GROUND_FILL))
        signed = line.pos[:, 2] - river(line.pos[:, 0])
        for i in np.flatnonzero((signed[:-1] < 0) != (signed[1:] < 0)):
            cx, cy, cz = line.pos[i]
            support_y = cy - 1.0
            points, triangles, _, _ = pg.box((cx, (support_y - 10.0) / 2, cz), (8, support_y + 10.0, 5))
            geo.add(points, triangles, rgba((154, 149, 135)))


def add_marker(geo, stage, line, at):
    rows = np.arange(at - 1, at + 2, 2)
    points = road_points(stage, line, rows, np.linspace(-stage.half_width, stage.half_width, 5))
    points[:, :, 1] += 0.035
    triangles = pg.orient(points.reshape(-1, 3), strip(*points.shape[:2], closed=False), up_hint)
    geo.add(points, triangles, rgba((231, 226, 208), GROUND_FILL))


def original_car(out):
    # The one source is the original procedural sample. Bake its repeating pack
    # textures to vertex colors for the existing SCRM stage material format.
    with tempfile.TemporaryDirectory(prefix="roadster-", dir=out) as scratch:
        make_car(scratch)
        built = Path(scratch) / "roadster.scpk"
        report, result = pack_build.build(str(Path(scratch) / "cars/cc0_roadster"), out=str(built))
        if result is None:
            raise RuntimeError(report.text())
        pack = scpk.read(built)
    vertices = pack["vertices"].astype(VERTEX_DTYPE)
    color = np.column_stack([(vertices["color"] >> shift) & 255 for shift in (0, 8, 16)]).astype(float)
    for layer, png in enumerate(pack["textures"]):
        texture = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
        mask = vertices["tex_base"] == layer
        scaled = np.floor(np.mod(vertices["uv"][mask], 1) * texture.shape[0]).astype(int)
        color[mask] *= texture[scaled[:, 1], scaled[:, 0]] / 255.0
    vertices["color"] = rgba(np.round(color))
    for field in ("pattern", "tex_base", "tex_size"):
        vertices[field] = 0
    return vertices, pack["indices"], pack["parts"]


def build_stage(out, name, stage, car):
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    line = Centre(3.0, control=stage.control, bank_scale=4.4 if stage.mountain else 2.0, closed=False)
    geo = Geometry()
    add_road(geo, stage, line)
    add_landscape(geo, stage, line)
    finish_row = line.index_at(line.length - 110.0)
    add_marker(geo, stage, line, line.index_at(105.0))
    add_marker(geo, stage, line, finish_row)
    track_v, track_i = np.concatenate(geo.vertices), np.concatenate(geo.indices)
    car_v, car_i, car_parts = car
    scrm = Scrm()
    scrm.vertices = np.concatenate((track_v, car_v))
    scrm.indices = np.concatenate((track_i, car_i + len(track_v)))
    scrm.parts = [["track", 0, len(track_i), 0, 0, (0, 0, 0), 0.0]]
    scrm.parts += [[p["name"], p["start"] + len(track_i), p["count"], p["kind"], 0, p["offset"], p["radius"]]
                   for p in car_parts]
    for i in range(GRID_ROWS):
        start = line.index_at(93.0 - 8.0 * i)
        rows = np.arange(start, line.n)
        offset = (-1.0 if i % 2 else 1.0) * (stage.half_width * 0.43)
        points = road_points(stage, line, rows, np.array([offset]))[:, 0, :] * (-1, 1, 1)
        scrm.paths.append(np.column_stack((points, line.bank[rows])))
    sky, scrm.fog, scrm.sky_top = sky_panorama(seed=7 if stage.mountain else 19)
    asphalt, _ = road_textures(stage.mountain)
    scrm.atlas_w = ATLAS_SIZE
    scrm.sky_row = ATLAS_SIZE
    scrm.atlas_h = 3 * ATLAS_SIZE
    scrm.atlas = asphalt.convert("RGBA").tobytes() + b"".join(
        sky.crop((x, 0, x + ATLAS_SIZE, ATLAS_SIZE)).convert("RGBA").tobytes() for x in (0, ATLAS_SIZE)
    )
    position = line.pos[finish_row, [0, 2]] * (-1, 1)
    direction = line.d[finish_row, [0, 2]] * (-1, 1)
    relative = line.pos[:finish_row, [0, 2]] * (-1, 1) - position
    side = relative @ np.array([direction[1], -direction[0]])
    if np.any((relative @ direction > 0.0) & (np.abs(side) < 30.0)):
        raise ValueError(f"{name}: the finish plane would trigger earlier in the stage")
    save_scrm(scrm, folder / "1-1.scrm")
    finish = " ".join(f"{value:.6f}" for value in (*position, *direction))
    length = np.sum(np.linalg.norm(np.diff(scrm.paths[0][:, :3], axis=0), axis=1))
    (folder / "course.txt").write_text(
        f"course 1 {stage.name} Tour Stage\n"
        f"start {stage.start[0]} {stage.start[1]} {stage.name}\n"
        f"leg 0 1-1 1 1 ORIGINAL 1-1.scrm {length:.3f} {stage.seconds} 1 {stage.end[0]} {stage.end[1]}\n"
        f"  name {stage.name}\n"
        f"  region {stage.region}\n"
        f"  grid 105.000\n"
        f"  finish {finish}\n"
        "end\n", encoding="utf-8",
    )
    print(f"{stage.name}: {length / 1000.0:.2f} km, {np.ptp(line.pos[:, 1]):.0f} m relief, "
          f"{len(track_i) // 3:,} track triangles; {folder / 'course.txt'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="directory for native course exports")
    parser.add_argument("--stage", choices=STAGES, help="export a single stage")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    car = original_car(args.out)
    for name, stage in STAGES.items():
        if args.stage is None or args.stage == name:
            build_stage(args.out, name, stage, car)


if __name__ == "__main__":
    main()
