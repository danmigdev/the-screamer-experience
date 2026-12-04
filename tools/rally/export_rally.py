"""Exports a Screamer Rally track and the five Rally cars to the engine's .scrm (format v5,
the layout written by tools/export_track.py; VEG1 vegetation chunk when tools/trees.py runs).

    python -I tools\\rally\\export_rally.py DAT_DIR N OUT.scrm [options]
        DAT_DIR  the archives extracted by tools/rally/rdat.py (work\\agent_rally\\dat)
        N        1..7: Wales, Sweden, China, Canada, Italy, Arizona, Stadium

Options:
    --colours 65k|256   atlas colours from the 65k-colour set (default) or the 256-colour set
    --sky day|night     MAPn0.BCK (default) or MAPn1.BCK (night / dusk panorama)
    --cars N            racing lines = cars (default 6, at most 10)
    --car-set day|night CARS10x (default) or CARS11x (the same cars with headlight beams)
    --no-veg3d --sprites --no-ground-fill --no-skirts --no-dilate --no-inner-skin --no-surfaces
                        as tools/export_track.py
    --stage DIR         scratch folder for the sky copy veg_export reads (default: next to OUT)

What is reused from the Screamer 1 exporter (tools/export_track.py): watertight face emission
with seam dilation, coplanar resolution, ground fill, seam skirts, round tyres, inner skin of
the car bodies, sprite plants and props rebuilt in 3D, realistic vegetation. Rally specifics:
- geometry: tools/rally/rtrack.py (13-slot object header, MMP lists of 64/12/28/4-byte records);
- materials: per-source palettes (track .COL / car .COL, or the 65k .HIC palettes) and a
  repacked atlas (tools/rally/rpack.py): the track first, then the sky (512 rows), the
  vegetation layers, and the cars' textures at the end, shifted by their row offset;
- racing lines: tools/rally/rlines.py (one opponent spline per track -> one line per car);
- car blocks are classified by flags (0x1 tyre, 0x800 hub disc, others body) and placed at
  their position records (Rally bodies sit at x = -2 units on some cars).
Outputs are derived from the game data: keep them local (work\\agent_rally\\).
"""

import argparse
import collections
import json
import math
import os
import shutil
import struct
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

import numpy as np  # noqa: E402

import export_track as ET  # noqa: E402
import rally3d  # noqa: E402
import rdtr  # noqa: E402
import rlines  # noqa: E402
import rpack  # noqa: E402
import rtrack  # noqa: E402
import scrtrack  # noqa: E402
import vegetation3d  # noqa: E402

TRACKS = {1: "WALES", 2: "SWEDEN", 3: "CHINA", 4: "CANADA", 5: "ITALY", 6: "ARIZONA", 7: "STADIUM"}
ATLAS_MAX_ROWS = 16384
SKY_ROWS = 512
VEG_ROWS = 9 * 256  # veg_textures.LAYERS x veg_export.LAYER_SIZE

# Rally sprite names (block-name stems, see vegetation3d.classify) of the plants.
RALLY_PLANT_STEMS = {"pine": "pine", "cespu": "bush", "cipre": "pine"}

# Route legs (tools/world_sources.py): when set, an object with .objects and .inst (the leg's
# placements instead of the stage's), .paths(road) (the leg's racing lines instead of the
# opponent spline's car lines), .cars (False: no cars) and .reserve_rows (atlas rows kept free
# for details added after the export).
LEG = None


def m3(x, y, z):
    return (x / ET.UNITS_PER_METRE, y / ET.UNITS_PER_METRE, z / ET.UNITS_PER_METRE)


def out_name(n):
    return "RALLY%d_%s" % (n, TRACKS[n])


class CarMaterials(ET.Materials):
    """Materials of a car library placed `shift` texels into the atlas (after the track, sky and
    vegetation rows), with the car's own palette. Frame 0 = the undamaged car (the 128 frames
    are a bit mask of states: wheel blur, lamps, per-side damage)."""

    def __init__(self, mlb, pal, shift):
        super().__init__(mlb, pal)
        self.shift = shift

    def lookup(self, mat_offset, face_colour):
        pattern, colour, base, size = super().lookup(mat_offset, face_colour)
        if (pattern & 0xFF) != ET.PATTERN_FLAT:
            base += self.shift
        return pattern, colour, base, size

    def lamp(self, mat_offset):
        return None


def palette_list(pal8):
    return [int(c) for c in np.asarray(pal8, np.uint8).reshape(-1)]


def load_col(path):
    col = np.frombuffer(open(path, "rb").read(), np.uint8)[:768].reshape(256, 3).astype(np.int32)
    return ((col * 255 + 31) // 63).astype(np.uint8)


def read(path):
    return open(path, "rb").read() if os.path.exists(path) else None


def load_sky(dat, n, which, colours):
    """(rgba halves for the atlas, fog, zenith) like export_track.load_sky, from the 65k raw
    RGB565 panorama or the 256-colour PCX."""
    from PIL import Image
    k = 0 if which == "day" else 1
    img = None
    if colours == "65k":
        raw = read(os.path.join(rtrack.gfx_dir(dat, n, 65536), "MAP%d%d.BCK" % (n, k)))
        if raw is not None and len(raw) == 512 * 256 * 2:
            rgb = rpack.rgb565(np.frombuffer(raw, "<u2").reshape(256, 512))
            img = Image.fromarray(np.dstack([rgb, np.full((256, 512), 255, np.uint8)]), "RGBA")
    pcx = os.path.join(rtrack.gfx_dir(dat, n, 256), "MAP%d%d.BCK" % (n, k))
    if img is None:
        if not os.path.exists(pcx):
            pcx = os.path.join(rtrack.gfx_dir(dat, n, 256), "MAP%d0.BCK" % n)
        img = Image.open(pcx).convert("RGBA")
    if img.size != (512, 256):
        img = img.resize((512, 256))

    def avg(y0, y1):
        px = np.asarray(img.crop((0, y0, 512, y1)), np.float64)
        return tuple(px[..., c].mean() / 255.0 for c in range(3))

    halves = img.crop((0, 0, 256, 256)).tobytes() + img.crop((256, 0, 512, 256)).tobytes()
    return halves, avg(196, 206), avg(0, 24), pcx


def track_library(dat, n, colours):
    g1, g2 = rtrack.gfx_dir(dat, n, 256), rtrack.gfx_dir(dat, n, 65536)
    mlb8 = read(os.path.join(g1, "MAP%d.MLB" % n))
    pal8 = load_col(os.path.join(g1, "MAP%d.COL" % n))
    mlb16 = hic = None
    if colours == "65k":
        mlb16, hic = read(os.path.join(g2, "MAP%d.MLB" % n)), read(os.path.join(g2, "MAP%d.HIC" % n))
    return rpack.Library(mlb8, pal8, mlb16, hic, label="MAP%d textures" % n)


def car_libraries(dat, colours, car_set):
    sets = ("CARS101", "CARS102") if car_set == "day" else ("CARS111", "CARS112")
    out = []
    for k in range(1, 6):
        d8, d16 = os.path.join(dat, sets[0]), os.path.join(dat, sets[1])
        mlb8 = read(os.path.join(d8, "AUTO%d.MLB" % k))
        if mlb8 is None:
            continue
        pal8 = load_col(os.path.join(d8, "AUTO%d.COL" % k))
        mlb16 = hic = None
        if colours == "65k":
            mlb16, hic = read(os.path.join(d16, "AUTO%d.MLB" % k)), read(os.path.join(d16, "AUTO%d.HIC" % k))
        model = rally3d.parse_object(read(os.path.join(d8, "AUTO%d.3DX" % k)))
        out.append((k, rpack.Library(mlb8, pal8, mlb16, hic, label="car %d textures" % k), model))
    return out


def used_materials(meshes):
    return {f.material for m in meshes for f in m.faces}


# Heights (m, engine scale: the cars and roads are ~1.3x real) the Rally plant sprites are brought
# down to. The original sprites are 26-66 m tall (trees, pines, forest backdrops) and 10-12 m
# (bushes); they are centred on their placement point, so they shrink about their lowest point.
SPRITE_HEIGHT = {"tree": 20.0, "gtree": 20.0, "mtree": 20.0, "pine": 26.0, "cipre": 18.0, "cespu": 5.0,
                 "cespend": 5.0, "cact": 14.0, "bo": 22.0, "for": 22.0, "afor": 22.0}


def sprite_stem(name):
    s = name.lower()
    s = s[1:] if s.startswith("a") else s
    s = s.lstrip("()0123456789")
    if s.startswith("n") and s[1:] in SPRITE_HEIGHT:  # snowy versions
        s = s[1:]
    return s


def write_fullres(packed, out_dir, log=print):
    """Full-resolution RGBA copies of the track textures halved to fit the atlas, one PNG per
    material named <texBase>_<texSize>.png (the key its vertices carry). tools/hd_textures.py
    upscales these instead of the halved atlas texels when the folder sits next to the .scrm
    (<track>_fullres), so the HD pack gets the original resolution x4 back."""
    from PIL import Image
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        if f.lower().endswith(".png"):
            os.remove(os.path.join(out_dir, f))
    lib, n = packed.lib, 0
    used = {k for _, _, users in packed.rects.values() for k, _ in users}
    for k in sorted(used):
        m = lib.mats[k]
        if not m["frames"] or m["frames"][0] not in packed.new_base:
            continue
        s = max(packed.scale.get(b, 1) for b in m["frames"] if b in packed.scale)
        if s <= 1:
            continue
        img, _ = lib.rgba(k, 0, m["w"], m["h"])
        if img is None:
            continue
        mu, mv = math.ceil(m["w"] / s) - 1, math.ceil(m["h"] / s) - 1
        key = (packed.new_base[m["frames"][0]], (mu & 0xFFFF) | ((mv & 0xFFFF) << 16))
        Image.fromarray(img, "RGBA").save(os.path.join(out_dir, "%d_%d.png" % key))
        n += 1
    log("  full-resolution copies of %d halved textures -> %s" % (n, out_dir))


def ground_ring(vertices, indices, t0, t1, paths, atlas, log=print, road_reach=30.0):
    """The ground fill (tools/ground_fill.py) carries each border cell's material out to the
    horizon: its far ring is one flat quad ~2.6 km long per border cell in that material's
    average colour, so a road or a bank at the fill's edge became a band of its colour across
    the landscape. As feat/screamer2 (162e3db, s2_export.ground_ring): the whole far ring takes
    one colour, the average of the fill's main ground material (most area among the tiles that
    are not road or paved), and fill tiles that continue a road material more than road_reach
    metres from the track geometry, and every fill tile more than twice that far, take the main
    ground material. vertices: the exporter's list (modified in place); atlas: (rows, 256, 4)."""
    from scipy.spatial import cKDTree
    tri = np.array(indices[t0:t1], np.int64).reshape(-1, 3)
    ids = np.unique(tri)
    pos = np.zeros((len(vertices), 3))
    col = np.zeros(len(vertices), np.int64)
    pat = np.zeros(len(vertices), np.int64)
    base = np.zeros(len(vertices), np.int64)
    size = np.zeros(len(vertices), np.int64)
    for i in ids:
        v = vertices[i]
        pos[i], col[i], pat[i], base[i], size[i] = v[0], v[3], v[4] & 0xFF, v[5], v[6]
    alpha = (col[tri[:, 0]] >> 24) & 255
    pattern = pat[tri[:, 0]]
    fill = alpha == ET.GROUND_FILL_ALPHA
    if not fill.any():
        return
    P = pos[tri]
    edge = np.max(np.stack([np.linalg.norm(P[:, a] - P[:, b], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))]), axis=0)
    ring = fill & (pattern == ET.PATTERN_FLAT) & (edge > 1000.0)
    tiles = fill & (pattern == ET.PATTERN_ATLAS)
    flat_atlas = atlas.reshape(-1, 4)

    def mean_rgb(b, sz):
        w, h = (sz & 0xFFFF) + 1, (sz >> 16) + 1
        addr = b + (np.arange(0, h, 2)[:, None] * 256 + np.arange(0, w, 2)[None, :]).reshape(-1)
        addr = addr[addr < len(flat_atlas)]
        return flat_atlas[addr, :3].astype(np.float64).mean(axis=0) if len(addr) else np.zeros(3)

    nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    up = nrm[:, 1] / (np.linalg.norm(nrm, axis=1) + 1e-12)
    surf = np.nonzero((~fill) & (up > 0.5) & ((pattern == 5) | (pattern == 6)))[0]
    cell, grid = 4.0, {}
    lo = np.floor(P[surf][:, :, [0, 2]].min(axis=1) / cell).astype(np.int64)
    hi = np.floor(P[surf][:, :, [0, 2]].max(axis=1) / cell).astype(np.int64)
    for t, a, b in zip(surf, lo, hi):
        for gx in range(a[0], b[0] + 1):
            for gz in range(a[1], b[1] + 1):
                grid.setdefault((gx, gz), []).append(t)
    road = set()
    for p in paths[:3]:
        for x, _, z, _ in p[::2]:
            for t in grid.get((int(np.floor(x / cell)), int(np.floor(z / cell))), ()):
                q = P[t]
                d = (q[1, 2] - q[2, 2]) * (q[0, 0] - q[2, 0]) + (q[2, 0] - q[1, 0]) * (q[0, 2] - q[2, 2])
                if d == 0:
                    continue
                l0 = ((q[1, 2] - q[2, 2]) * (x - q[2, 0]) + (q[2, 0] - q[1, 0]) * (z - q[2, 2])) / d
                l1 = ((q[2, 2] - q[0, 2]) * (x - q[2, 0]) + (q[0, 0] - q[2, 0]) * (z - q[2, 2])) / d
                if min(l0, l1, 1 - l0 - l1) >= -1e-4:
                    road.add((int(base[tri[t, 0]]), int(size[tri[t, 0]])))
    area = 0.5 * np.linalg.norm(nrm, axis=1)
    by_mat = {}
    for t in np.nonzero(tiles)[0]:
        key = (int(base[tri[t, 0]]), int(size[tri[t, 0]]))
        by_mat[key] = by_mat.get(key, 0.0) + area[t]
    if not by_mat:
        return
    ground = {k: a for k, a in by_mat.items() if k not in road} or by_mat
    main = max(ground, key=ground.get)
    colour = mean_rgb(*main)
    rgba = int(colour[0]) | (int(colour[1]) << 8) | (int(colour[2]) << 16) | (ET.GROUND_FILL_ALPHA << 24)
    n_before = len({int(c) for c in col[tri[ring, 0]]})
    for k in by_mat:  # paved (grey) materials count as road too
        c = mean_rgb(*k)
        if k != main and (c.max() - c.min()) / max(c.max(), 1.0) < 0.12:
            road.add(k)
    road.discard(main)
    far = np.zeros(len(tri), bool)
    geo = np.nonzero(~fill)[0]
    tree = cKDTree(P[geo].mean(axis=1)[:, [0, 2]])
    cand = np.nonzero(tiles & np.array([(int(base[a]), int(size[a])) in road for a in tri[:, 0]]))[0]
    if len(cand):
        dist, _ = tree.query(P[cand].mean(axis=1)[:, [0, 2]])
        far[cand[dist > road_reach]] = True
    rest = np.nonzero(tiles & ~far)[0]
    if len(rest):
        dist, _ = tree.query(P[rest].mean(axis=1)[:, [0, 2]])
        far[rest[dist > 2 * road_reach]] = True
    for i in np.unique(tri[ring].reshape(-1)):
        v = vertices[i]
        vertices[i] = (v[0], v[1], v[2], rgba, v[4], v[5], v[6])
    for i in np.unique(tri[far].reshape(-1)):
        v = vertices[i]
        vertices[i] = (v[0], v[1], v[2], rgba, v[4], main[0], main[1])
    log("  ground ring: %d far-ring triangles in one ground colour %s (was %d colours); %d fill triangles "
        "beyond %.0f / %.0f m now the main ground material" % (int(ring.sum()), tuple(int(c) for c in colour),
                                                              n_before, int(far.sum()), road_reach, 2 * road_reach))


def shrink_sprites(objects, inst, mats, log=print):
    """Scales the oversized plant sprites (every face alpha-tested) to SPRITE_HEIGHT and returns
    the instance list with moved anchors. The sprites are centred on their anchor; composite
    plants are stacks of parts on one anchor (Wales a1gtree + a4gtree: two cards, 77 m in all;
    Sweden mtree). Per stem one factor (target / median plant height); every part is scaled about
    its own origin and its anchor moves towards the plant's foot, so the stack stays joined and
    the foot stays on the ground. The classic 3D plants, the realistic trees grown from the
    sprites and the plain sprites all follow."""
    import dataclasses
    stem_of = {}
    for o in sorted(set(i.obj for i in inst)):
        blocks = objects[o].lods[0]
        if not blocks:
            continue
        stem = sprite_stem(blocks[0].name)
        faces = [f for b in blocks for f in b.faces]
        if stem in SPRITE_HEIGHT and faces and \
                all(mats.lookup(f.material, f.colour)[0] == ET.PATTERN_ATLAS_ALPHA for f in faces):
            stem_of[o] = stem
    if not stem_of:
        return inst
    ext = {}
    for o in stem_of:
        ys = [v[1] + b.position[1] for b in objects[o].lods[0] for v in b.vertices]
        ext[o] = (min(ys), max(ys))
    groups = collections.defaultdict(list)
    for k, i in enumerate(inst):
        if i.obj in stem_of:
            groups[(stem_of[i.obj], i.x, i.z)].append(k)
    heights = collections.defaultdict(list)
    foot = {}
    for key, ks in groups.items():
        lo = min(inst[k].y + ext[inst[k].obj][0] for k in ks)
        hi = max(inst[k].y + ext[inst[k].obj][1] for k in ks)
        heights[key[0]].append((hi - lo) / ET.UNITS_PER_METRE)
        for k in ks:
            foot[k] = lo
    scale = {}
    for stem, hs in heights.items():
        h = float(np.median(hs))
        if h > SPRITE_HEIGHT[stem] * 1.05:
            scale[stem] = (SPRITE_HEIGHT[stem] / h, h)
    for o, stem in stem_of.items():
        if stem not in scale:
            continue
        s = scale[stem][0]
        for b in objects[o].lods[0]:
            px, py, pz = b.position
            b.vertices = [(int(round((x + px) * s - px)), int(round((y + py) * s - py)), int(round((z + pz) * s - pz)))
                          for x, y, z in b.vertices]
    out = list(inst)
    for k, i in enumerate(inst):
        stem = stem_of.get(i.obj)
        if stem in scale:
            y = int(round(foot[k] + (i.y - foot[k]) * scale[stem][0]))
            out[k] = dataclasses.replace(i, y=y, raw=i.raw[:3] + (y,) + i.raw[4:])
    log("  plant sprites shrunk: %s" % ", ".join("%s %.0f->%.0f m" % (st, h, SPRITE_HEIGHT[st])
                                                for st, (s, h) in sorted(scale.items())))
    return out

def emit_car(k, model, mats, vertices, indices, parts, owner, args):
    """One car model, as export_track.main does for AUTO0x (body, wheels, hub discs)."""
    start = len(indices)
    body, wheels = [], {}
    for part in model.lods[0]:
        # 0x200 = body: the body blocks are 0x6A00 / 0x4A00 / 0x0A00 (they carry 0x800 too) and
        # the wheel-arch backing 'fai' is 0x201. Without 0x200: 0x1 tyre, 0x800 hub disc.
        if not part.flags & 0x200 and part.flags & 0x801:
            x, _, z = part.position
            wheels.setdefault(("f" if z < 0 else "b") + ("l" if x > 0 else "r"), []).append(part)
            continue
        bp = part.position
        if part.name == "fai":
            xf = lambda v, bp=bp: m3((v[0] + bp[0]) * 0.78, v[1] + bp[1], v[2] + bp[2])
        else:
            xf = lambda v, bp=bp: m3(v[0] + bp[0], v[1] + bp[1], v[2] + bp[2])
        ET.face_triangles(part, mats, xf, vertices, indices, layers={}, records=body, owner=len(body))
    ET.resolve_coplanar(body, vertices, cell=0.5)
    if not args.no_inner_skin:
        ET.inner_skin(body, vertices, indices)
    parts.append(("auto%02d" % (k - 1), start, len(indices) - start, 1, owner, (0.0, 0.0, 0.0), 0.0))
    to_m = lambda p: m3(*p)
    for corner, blocks in sorted(wheels.items()):
        tyre = next((b for b in blocks if b.flags & 0x1), blocks[0])
        centre = tyre.position
        tyres = [b for b in blocks if not (b.flags & 0x800)]
        hubs = [b for b in blocks if b.flags & 0x800]
        start = len(indices)
        if not args.original_tyres:
            ET.round_tyre(tyres, centre, lambda r, g, b: r | (g << 8) | (b << 16) | (255 << 24), to_m,
                          vertices, indices)
        else:
            for part in tyres:
                d = [part.position[c] - centre[c] for c in range(3)]
                ET.face_triangles(part, mats, lambda v, d=d: to_m((v[0] + d[0], v[1] + d[1], v[2] + d[2])),
                                  vertices, indices)
        parts.append(("auto%02d_%s" % (k - 1, corner), start, len(indices) - start, 2, owner,
                      to_m(centre), centre[1] / ET.UNITS_PER_METRE))
        start = len(indices)
        for part in hubs:
            d = [part.position[c] - centre[c] for c in range(3)]
            ET.face_triangles(part, mats, lambda v, d=d: to_m((v[0] + d[0], v[1] + d[1], v[2] + d[2])),
                              vertices, indices)
        parts.append(("auto%02d_%s_hub" % (k - 1, corner), start, len(indices) - start, 3, owner,
                      to_m(centre), centre[1] / ET.UNITS_PER_METRE))


def main(argv=None):
    plain_classify = vegetation3d.classify
    try:
        _main(argv)
    finally:
        vegetation3d.classify = plain_classify


def _main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dat")
    ap.add_argument("track", type=int, choices=sorted(TRACKS))
    ap.add_argument("out")
    ap.add_argument("--colours", choices=["65k", "256"], default="65k")
    ap.add_argument("--sky", choices=["day", "night"], default="day")
    ap.add_argument("--cars", type=int, default=6)
    ap.add_argument("--car-set", choices=["day", "night"], default="day")
    ap.add_argument("--stage")
    ap.add_argument("--fullres-dir", help="full-resolution copies of the halved textures for hd_textures.py "
                                          "(default: <out>_fullres next to the .scrm; '' = none)")
    for flag in ("no-veg3d", "sprites", "no-ground-fill", "no-skirts", "no-dilate", "no-inner-skin",
                 "original-tyres", "keep-sprite-sizes", "cacti-3d", "no-ground-ring", "no-surfaces"):
        ap.add_argument("--" + flag, action="store_true")
    args = ap.parse_args(argv)
    n = args.track
    name = out_name(n)
    if args.fullres_dir is None:
        args.fullres_dir = os.path.splitext(args.out)[0] + "_fullres"
    log = print
    vegetation3d.KIND_BY_STEM.update(RALLY_PLANT_STEMS)

    if LEG is not None:
        objects, inst = LEG.objects, LEG.inst
    else:
        objects, inst = rtrack.load_track(args.dat, n)
    log("%s (MAP%d): %d objects, %d instances" % (name, n, len(objects), len(inst)))
    dtr = open(os.path.join(args.dat, "MAP%d" % n, "MAP%dDAT.DTR" % n), "r", encoding="latin-1").read()
    kinds = {row[0]: row for row in rdtr.road_kinds(dtr)}
    # Rally 'tree' sprites much wider than tall are tree lines (Wales a3tree: 62 x 29 m): grown as
    # forest strips, not as one tree (vegetation3d / trees.py classify by block name).
    big = {}
    for o in sorted(set(i.obj for i in inst)):
        for b in objects[o].lods[0]:
            if vegetation3d.classify(b.name) == "tree" and b.vertices:
                xs, ys, zs = [v[0] for v in b.vertices], [v[1] for v in b.vertices], [v[2] for v in b.vertices]
                w = max(max(xs) - min(xs), max(zs) - min(zs)) / ET.UNITS_PER_METRE
                if w > 20.0 and w > 1.4 * (max(ys) - min(ys)) / ET.UNITS_PER_METRE:
                    big[b.name.lower()] = "strip"
    if big:
        log("  tree lines (wide tree sprites grown as strips): %s" % ", ".join(sorted(big)))
        plain_classify = vegetation3d.classify
        vegetation3d.classify = lambda nm, _f=plain_classify: big.get(nm.lower()) or _f(nm)

    # Sky (and the copy veg_export opens to count the sky rows).
    sky_rgba, fog, sky_top, sky_pcx = load_sky(args.dat, n, args.sky, args.colours)
    stage = args.stage or os.path.join(os.path.dirname(os.path.abspath(args.out)), "stage", name)
    os.makedirs(stage, exist_ok=True)
    shutil.copyfile(sky_pcx, os.path.join(stage, name + ".BCK"))

    # Materials: cars first (full resolution), then the track within what is left.
    cars = car_libraries(args.dat, args.colours, args.car_set) if LEG is None or LEG.cars else []
    car_packs = [lib.pack(used_materials(model.lods[0]), log=log) for _, lib, model in cars]
    car_rows = sum(p.rows for p in car_packs)
    veg_on = not args.no_veg3d and not args.sprites and ET.veg_export is not None
    budget = ATLAS_MAX_ROWS - SKY_ROWS - (VEG_ROWS if veg_on else 0) - car_rows - (LEG.reserve_rows if LEG else 0)
    lib = track_library(args.dat, n, args.colours)
    track_used = used_materials(m for i in inst for m in objects[i.obj].lods[0])
    # Signs and banners (type 64, small) keep their resolution when possible.
    packed = lib.pack(track_used, budget_rows=budget, log=log)
    if packed.rows > budget:
        raise SystemExit("atlas budget exceeded: %d rows for %d" % (packed.rows, budget))
    mlb = packed.mlb
    pal = palette_list(lib.pal8)
    mats = ET.Materials(mlb, pal)
    if not args.keep_sprite_sizes:
        inst = shrink_sprites(objects, inst, mats, log)
    if args.fullres_dir:
        write_fullres(packed, args.fullres_dir, log)

    vertices, indices, parts = [], [], []
    to_m = lambda p: m3(*p)
    start = len(indices)
    used = 0
    records = []
    plants, veg_objs, plant_indices = {}, set(), []
    if not args.sprites:
        for o in sorted(set(i.obj for i in inst)):
            blocks = objects[o].lods[0]
            if not blocks:
                continue
            try:
                kinds_o = set(vegetation3d.classify(b.name) for b in blocks)
                faces = [f for b in blocks for f in b.faces]
                if len(kinds_o) == 1 and None not in kinds_o and \
                        all(mats.lookup(f.material, f.colour)[0] == ET.PATTERN_ATLAS_ALPHA for f in faces):
                    polys = vegetation3d.build(blocks, mats, kinds_o.pop(), seed=o)
                    if polys:
                        plants[o] = (polys, True)
                        veg_objs.add(o)
                    continue
                if ET.props3d is not None:
                    kind = ET.props3d.classify(blocks, mats)
                    if kind == "cactus" and not args.cacti_3d:
                        kind = None  # the tube cacti looked blocky on Arizona: the original crossed sprites
                    if kind:
                        polys = ET.props3d.build(blocks, mats, kind, seed=o)
                        if polys:
                            plants[o] = (polys, ET.props3d.VARY.get(kind, False))
            except Exception as e:  # noqa: BLE001 - a sprite the S1 builders do not understand stays a sprite
                log("  object %d (%s): kept as sprite (%s)" % (o, blocks[0].name, e))
    cobbled_kinds = {kind for kind, row in kinds.items() if row[2] == "cobbles"}
    plant_instances = 0
    for n_inst, i in enumerate(inst):
        if not objects[i.obj].lods[0]:
            continue
        if i.obj in plants:
            polys, vary = plants[i.obj]
            h = (n_inst * 2654435761) & 0xFFFFFFFF
            yaw = (h & 0xFFFF) / 65536.0 * 2 * math.pi if vary else 0.0
            sc = 0.9 + ((h >> 16) & 0xFF) / 255.0 * 0.2 if vary else 1.0
            cy, sy = math.cos(yaw), math.sin(yaw)

            def xf(v, i=i, cy=cy, sy=sy, sc=sc):
                x, y, z = v[0] * cy - v[2] * sy, v[1], v[0] * sy + v[2] * cy
                return to_m(scrtrack.transform((x * sc, y * sc, z * sc), i))

            for poly in polys:
                pts, uvs, mat, shades, covs = poly[:5]
                q = [xf(p) for p in pts]
                if len(poly) > 5:
                    nl = []
                    for p, nn, qp in zip(pts, poly[5], q):
                        e = xf((p[0] + nn[0] * 64.0, p[1] + nn[1] * 64.0, p[2] + nn[2] * 64.0))
                        nl.append(ET._norm(ET._sub(e, qp)))
                else:
                    nl = [ET._polygon_normal(q)] * len(q)
                pattern, _, base, size = mat
                start_v = len(vertices)
                for p, uv, sh, cv, nn in zip(q, uvs, shades, covs, nl):
                    s8 = int(max(0.0, min(1.0, sh)) * 255)
                    a8 = int(max(0.0, min(1.0, cv)) * 255)
                    vertices.append((p, nn, uv, s8 | (s8 << 8) | (s8 << 16) | (a8 << 24), pattern, base, size))
                out_i = plant_indices if i.obj in veg_objs else indices
                for t in range(1, len(q) - 1):
                    out_i += [start_v, start_v + t, start_v + t + 1]
            plant_instances += 1
            used += 1
            continue
        first_vertex = len(vertices)
        for n_block, mesh in enumerate(objects[i.obj].lods[0]):
            bp = mesh.position
            ET.face_triangles(mesh, mats,
                              lambda v, i=i, bp=bp: to_m(scrtrack.transform((v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]), i)),
                              vertices, indices, layers={}, records=records, owner=(n_inst, n_block),
                              dilate=0.0 if args.no_dilate else ET.SEAM_DILATE_UNITS)
        if i.raw[1] == 1 and i.raw[15] in cobbled_kinds:
            for v in range(first_vertex, len(vertices)):
                p, norm, uv, color, pattern, base, size = vertices[v]
                if (pattern & 0xFF) == ET.PATTERN_ATLAS and norm[1] > 0.5:
                    # Alpha 253 marks opaque paving; 254 is reserved for the ground fill.
                    vertices[v] = p, norm, uv, (color & 0xFFFFFF) | (253 << 24), pattern, base, size
        used += 1
    if plants:
        log("  3D plants and props: %d kinds rebuilt, %d placements" % (len(plants), plant_instances))
    pairs, top_layer = ET.resolve_coplanar(records, vertices)
    log("  coplanar overlaps resolved: %d pairs, %d layers" % (pairs, top_layer))
    if ET.ground_fill is not None and not args.no_ground_fill:
        polys = [([vertices[s + j][0] for j in range(cnt)], vertices[s][1], [vertices[s + j][2] for j in range(cnt)],
                  (vertices[s][4], vertices[s][3], vertices[s][5], vertices[s][6]),
                  inst[o[0]].raw[1] == 1) for s, cnt, o, _k, _m in records]
        log("  ground fill: %s" % ET.ground_fill.build(
            polys, mats,
            lambda p, uv, nrm, mat: ET.emit_polygon(vertices, indices, p, uv, [nrm] * len(p),
                                                    (mat[0], (mat[1] & 0xFFFFFF) | (ET.GROUND_FILL_ALPHA << 24), mat[2], mat[3])),
            horizon=ET.ground_fill.sky_bottom(sky_pcx)))
    if not args.no_skirts:
        log("  seam skirts: %d" % ET.seam_skirts(records, vertices, indices))
    classic = (len(indices), len(plant_indices))
    indices += plant_indices
    parts.append(("track", start, len(indices) - start, 0, 0, (0.0, 0.0, 0.0), 0.0))

    # Racing lines: the opponent spline with road heights and bank, then one line per car.
    road = ET.RoadHeight(objects, inst)
    if LEG is not None:
        main_lines = LEG.paths(road)
    else:
        main_lines = ET.spline_paths(args.dat, "MAP%d" % n, road)
    if not main_lines:
        main_lines = [[(p[0], p[1], p[2], 0.0) for p in ET.build_path(objects, inst)]]
    main_line = np.array(main_lines[0], np.float64)
    surf = rlines.Surfaces(objects, inst, scrtrack.transform)
    under = rlines.kinds_along(main_line, surf)
    seg = np.linalg.norm(np.roll(main_line[:, :3], -1, axis=0) - main_line[:, :3], axis=1)
    share = {}
    for kd, ln in zip(under, seg):
        share[kd] = share.get(kd, 0.0) + ln
    total_len = float(seg.sum())
    main_kinds = {kd for kd, ln in share.items() if kd is not None and ln >= 0.02 * total_len}
    surface_report = []
    for kd, ln in sorted(share.items(), key=lambda t: -t[1]):
        nm = kinds[kd][2] if kd in kinds else ("off road" if kd is None else "kind %d" % kd)
        surface_report.append((nm, round(100.0 * ln / total_len, 1)))
    log("  racing line %.0f m; surfaces along it: %s" % (total_len, ", ".join("%s %.1f%%" % s for s in surface_report)))
    if LEG is not None:
        # A route leg: open lines from the builder (pinned at the seams), no grid of its own.
        paths = [np.asarray(p, np.float32) for p in main_lines]
        left_e = right_e = np.zeros(1)
        log("  %d racing lines of the leg" % len(paths))
    else:
        paths, left_e, right_e = rlines.car_lines(main_line, surf, main_kinds, cars=max(1, min(10, args.cars)), log=log)
        from track_variants import separate_grid  # noqa: E402
        moved = separate_grid(paths)
        log("  %d racing lines (grid: %d cars moved back to clear the slots); road width on the line "
            "%.1f m median, %.1f m min" % (len(paths), moved, float(np.median(left_e + right_e)),
                                           float(np.min(left_e + right_e))))

    track_rgba = packed.rgba()
    if ET.ground_fill is not None and not args.no_ground_fill and not args.no_ground_ring:
        ground_ring(vertices, indices, parts[0][1], classic[0], paths, track_rgba, log)

    # Realistic vegetation (VEG1): layers go right after the sky rows.
    veg_chunk, veg_layers = b"", b""
    if veg_on:
        veg_chunk, veg_layers = ET.veg_export.export(objects, inst, mats, name, stage, stage, mlb, vertices,
                                                     indices, parts[0][1], classic,
                                                     [[tuple(map(float, q)) for q in p] for p in paths], args.out)

    # Cars: their texture rows go after the vegetation layers.
    track_rows = packed.rows
    car_row0 = track_rows + SKY_ROWS + len(veg_layers) // (256 * 4)
    car_atlas = []
    row = car_row0
    for owner, ((k, lib_c, model), pk) in enumerate(zip(cars, car_packs)):
        cm = CarMaterials(pk.mlb, palette_list(lib_c.pal8), row * 256)
        emit_car(k, model, cm, vertices, indices, parts, owner, args)
        car_atlas.append(pk.rgba())
        row += pk.rows

    atlas = track_rgba.tobytes() + sky_rgba + veg_layers + b"".join(a.tobytes() for a in car_atlas)
    atlas_h = len(atlas) // (256 * 4)
    if atlas_h > ATLAS_MAX_ROWS:
        raise SystemExit("atlas has %d rows (max %d)" % (atlas_h, ATLAS_MAX_ROWS))

    with open(args.out, "wb") as f:
        f.write(b"SCRM" + struct.pack("<I", 5))
        f.write(struct.pack("<6I", len(vertices), len(indices), len(parts), 256, atlas_h, len(paths)))
        f.write(struct.pack("<I", track_rows))
        f.write(struct.pack("<6f", *fog, *sky_top))
        for pname, s, cnt, kind, owner, offset, radius in parts:
            f.write(pname.encode()[:31].ljust(32, b"\0") + struct.pack("<4I4f", s, cnt, kind, owner, *offset, radius))
        for p, nn, uv, color, pattern, base, size in vertices:
            f.write(struct.pack("<8f4I", *p, *nn, *uv, color, pattern, base, size))
        f.write(struct.pack("<%dI" % len(indices), *indices))
        f.write(atlas)
        for p in paths:
            f.write(struct.pack("<I", len(p)))
            f.write(np.ascontiguousarray(p, np.float32).tobytes())
        f.write(veg_chunk)
    if not args.no_surfaces and ET.surfaces is not None:
        # Road surfaces (SURF chunk after VEG1, tools/surfaces.py): every road piece carries its
        # ROAD KINDS id in MMP field 15 (leg placements: track_builder.Inst keeps it).
        track_part = next(p for p in parts if p[3] == 0)
        v_inst, v_block = ET.surfaces.vertex_owners(len(vertices), records)
        ET.surfaces.build(args.out, v_inst, v_block, inst, objects, ET.surfaces.Source.rally(args.dat, n),
                          track_part[1], track_part[2], log=log)

    ncars = sum(1 for p in parts if p[3] == 1)
    log("%s: %d instances, %d vertices, %d triangles, %d car models, %d lines, atlas 256x%d "
        "(track %d, sky %d, vegetation %d, cars %d rows; colours %s), fog %s" % (
            args.out, used, len(vertices), len(indices) // 3, ncars, len(paths), atlas_h, track_rows, SKY_ROWS,
            len(veg_layers) // 1024, sum(a.shape[0] for a in car_atlas), packed.sources,
            tuple(round(c, 2) for c in fog)))
    info = {
        "name": name, "map": n, "length_m": round(total_len, 1), "surfaces": surface_report,
        "road_kinds": [list(r) for r in kinds.values()],
        "road_width_median_m": round(float(np.median(left_e + right_e)), 1),
        "road_width_min_m": round(float(np.min(left_e + right_e)), 1),
        "lines": len(paths), "vertices": len(vertices), "triangles": len(indices) // 3,
        "atlas_rows": atlas_h, "track_rows": track_rows, "downscaled_textures": sum(1 for s in packed.scale.values() if s > 1),
        "textures": len(packed.rects), "colours": args.colours, "sky": args.sky, "car_set": args.car_set,
        "extent_m": [round(float(main_line[:, 0].max() - main_line[:, 0].min())),
                     round(float(main_line[:, 2].max() - main_line[:, 2].min()))],
        "height_range_m": [round(float(main_line[:, 1].min()), 1), round(float(main_line[:, 1].max()), 1)],
    }
    with open(os.path.splitext(args.out)[0] + "_info.json", "w") as jf:
        json.dump(info, jf, indent=1)


if __name__ == "__main__":
    main()
