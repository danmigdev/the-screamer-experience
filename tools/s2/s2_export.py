"""Exports a Screamer 2 track and Screamer 2 cars to the engine's .scrm (v5, tools/export_track.py).

    python -I tools\\s2\\s2_export.py DATDIR MAP1 OUT.scrm [--night] [--cars 1.1,1.2,...]
                                      [--cars2 2.4,3.1,...] [--no-hicolour] [export_track options]
    python -I tools\\s2\\s2_export.py DATDIR all OUTDIR [MAP3,MAP4] [--night] ...   every track (or
                                      the listed ones; day, with --night the night versions of
                                      MAP1-4 and MAP6)
    python -I tools\\s2\\s2_export.py relines DATDIR MAP1 OUT.scrm [--night]   new racing lines only
    python -I tools\\s2\\s2_export.py hicolour DATDIR MAP1 OUT.scrm [--night]  redo the 65K colours
    python -I tools\\s2\\s2_export.py glow DATDIR MAP1 OUT.scrm [--night]      type-208 cut-outs

DATDIR = the archives extracted by tools/s2/s2dat.py (work\\agent_s2\\extract\\dat).
--cars2 writes a second independent roster to OUT_cars2.scrm on the same prepared track.
export_track options passed through: --no-dilate --no-skirts --no-ground-fill --no-veg3d
--sprites --original-tyres --no-inner-skin.

How (the Screamer 2 track format is Screamer 1's with a shorter object header):
1. Stage: the track's palette, material table, sky and opponents' spline are copied into a
   Screamer 1 layout (STAGE\\S2MAPnD\\H ...), the sky as PNG when only the 65K set has one
   (MAP7). Track tag: S2MAPnD (day) / S2MAPnN (night).
2. Track: export_track.main() runs in-process on the stage with scrtrack.load_track replaced by
   s2_track.load_track (S2 objects and placements) and export_track.spline_paths by
   s2_lines.racing_lines (ten lines from the single S2 spline). Everything the integration
   exporter does applies unchanged: seam dilation, coplanar depth layers, ground fill, seam
   skirts, the cache fix, 3D props and plants where the names are known (Screamer 1 stems).
   The 256-colour set gives the geometry, the one track palette and the texel layout.
3. Cars: appended to that file. Each Screamer 2 car has its own palette and material table:
   its texels go into new atlas rows (after the sky and vegetation layers), its materials are
   export_track.Materials shifted to those rows (s2_cars.CarMaterials). Parts as the
   Screamer 1 exporter makes them: body (kind 1, inner skin, coplanar layers), brake-lamp
   faces lit (kind 4, frame bit 0), round tyres (kind 2) and hub discs (kind 3) per corner.
4. 65K colours (default, --no-hicolour to skip): every material's texels are recoloured from
   the 65K set (same texel layout, a 16-bit palette per material), tracks, cars and the sky;
   alpha stays as the 256-colour set has it.
The outputs are derived from the game data: keep them local (work\\agent_s2\\...).
"""

import os
import shutil
import struct
import sys
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import export_track  # noqa: E402
import scrtrack  # noqa: E402
import s2_cars  # noqa: E402
import s2_lines  # noqa: E402
import s2_tex  # noqa: E402
import s2_track  # noqa: E402
from scrm_io import VERTEX_DTYPE, load_scrm  # noqa: E402

PASSTHROUGH = ("--no-dilate", "--no-skirts", "--no-ground-fill", "--no-veg3d", "--sprites",
               "--original-tyres", "--no-inner-skin", "--no-surfaces")
MAX_ATLAS_ROWS = 16384
UNITS = export_track.UNITS_PER_METRE


def tag_of(track, night):
    return "S2%s%s" % (track, "N" if night else "D")


def stage(datdir, track, night, stage_root):
    tag = tag_of(track, night)
    gfx = s2_track.gfx_dir(datdir, track, night)
    hic = s2_track.gfx_dir(datdir, track, night, colours=2)
    sdir = os.path.join(stage_root, tag + "H")
    os.makedirs(sdir, exist_ok=True)
    for ext in (".COL", ".MLB"):
        shutil.copyfile(os.path.join(gfx, track + ext), os.path.join(sdir, tag + ext))
    bck = os.path.join(sdir, tag + ".BCK")
    if os.path.exists(os.path.join(gfx, track + ".BCK")):
        shutil.copyfile(os.path.join(gfx, track + ".BCK"), bck)
    elif os.path.exists(os.path.join(hic, track + ".BCK")):
        s2_tex.load_bck(os.path.join(hic, track + ".BCK")).save(bck, format="PNG")
    elif os.path.exists(bck):
        os.remove(bck)
    ddir = os.path.join(stage_root, tag)
    os.makedirs(ddir, exist_ok=True)
    shutil.copyfile(os.path.join(datdir, "DATA", track, track + "OPP.SPL"), os.path.join(ddir, tag + "OPP.SPL"))
    return tag


def make_lines(datdir, track, night, objects, inst, road, log=print):
    """Ten racing lines (s2_lines.py) from the road centre points and the opponents' spline."""
    _, centre, walls = s2_track.parse_mmp(open(os.path.join(s2_track.gfx_dir(datdir, track, night), track + ".MMP"),
                                               "rb").read())
    spline = s2_lines.load_opp(os.path.join(datdir, "DATA", track, track + "OPP.SPL"))
    return s2_lines.racing_lines(objects, inst, centre, spline, s2_track.drivable_kinds(datdir, track), road,
                                 cars=10, walls=walls, never=s2_track.never_road_kinds(datdir, track), log=log)


def export_track_part(datdir, track, night, out_path, stage_root, flags):
    tag = stage(datdir, track, night, stage_root)
    objects, inst = s2_track.load_track(datdir, track, night)
    saved = (scrtrack.load_track, export_track.spline_paths, sys.argv)

    def load_track(_extract_dir, _name, hi=True):
        return objects, inst

    def spline_paths(_extract_dir, _trk, road):
        return make_lines(datdir, track, night, objects, inst, road)

    scrtrack.load_track = load_track
    export_track.spline_paths = spline_paths
    # Apply the same terrain pass after the S2 material types have been resolved.
    sys.argv = ["export_track.py", stage_root, tag, "none", out_path, "--no-terrain-blend"]
    sys.argv.extend(f for f in flags if f in PASSTHROUGH)
    # Road surfaces: the track's ROAD KINDS (MMP field 15 of every road piece).
    export_track.SURFACE_SOURCE = surface_source(datdir, track, tag)
    try:
        export_track.main()
    finally:
        scrtrack.load_track, export_track.spline_paths, sys.argv = saved
        export_track.SURFACE_SOURCE = None
    return tag, objects, inst


def surface_source(datdir, track, tag=""):
    """surfaces.Source of a Screamer 2 track (MAPn): its ROAD KINDS and default tyre."""
    import surfaces
    return surfaces.Source.screamer2(os.path.join(datdir, "DATA"), int(track[3:]), tag)


def palette_rgba(pal):
    return np.array([(pal[k * 3], pal[k * 3 + 1], pal[k * 3 + 2], 0 if k == 0 else 255) for k in range(256)], np.uint8)


def mlb_rgba(mlb, pal):
    rows = (len(mlb) + 255) // 256
    idx = np.frombuffer(mlb + b"\0" * (rows * 256 - len(mlb)), np.uint8)
    return palette_rgba(pal)[idx].reshape(rows * 256, 4)


def _pairs(table8, table16):
    """Material index pairs (256-colour entry, 65K entry) showing the same texture. The tables
    usually match entry for entry; MAP4's night set has a few entries fewer and other types from
    some entry on, so the tables are aligned on their sequence of (width, height, frames)."""
    import difflib

    def keys(t):
        out = []
        for k in range(t.count):
            e = t.entry_at(k * t.entry)
            out.append((e[2], e[3], len(t.frames(k * t.entry))) if e[0] not in (0, export_track.MAT_FLAT) else None)
        return out
    a, b = keys(table8), keys(table16)
    pairs = []
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        pairs += [(blk.a + i, blk.b + i) for i in range(blk.size) if a[blk.a + i] is not None]
    return pairs


def recolour(atlas, offset, table8, table16, log_name=""):
    """Writes the 65K colours of every material of table16 over the texels the same material
    of table8 (256 colours) occupies at atlas[offset + ...] (RGB only). Returns the number of
    materials recoloured."""
    n = 0
    for k, k16 in _pairs(table8, table16):
        e8 = table8.entry_at(k * table8.entry)
        e16 = table16.entry_at(k16 * table16.entry)
        if e8[2:4] != e16[2:4] or e8[0] in (0, export_track.MAT_FLAT):
            continue
        f8, f16 = table8.frames(k * table8.entry), table16.frames(k16 * table16.entry)
        if len(f8) != len(f16) or not f8:
            continue
        w, h = e8[2] + 1, e8[3] + 1
        if w <= 0 or h <= 0 or w > 256:
            continue
        pal = table16.palette(k16 * table16.entry)
        done = set()
        for a, b in zip(f8, f16):
            if a in done or a < 0 or b < 0 or b + (h - 1) * 256 + w > len(table16.mlb):
                continue
            done.add(a)
            idx = np.frombuffer(table16.mlb, np.uint8, (h - 1) * 256 + w, b)
            rows = np.lib.stride_tricks.as_strided(idx, (h, w), (256, 1)) if h > 1 else idx.reshape(1, w)
            addr = offset + a + (np.arange(h)[:, None] * 256 + np.arange(w)[None, :])
            ok = addr < len(atlas)
            atlas[addr[ok], :3] = pal[rows[ok]]
        n += 1
    return n


def car_parts(car, mats, model, flags):
    """Vertices, indices and parts of one Screamer 2 car (export_track's car loop, with the S2
    block roles and lamps). Index values are local to the returned vertex list."""
    vertices, indices, parts = [], [], []
    to_m = lambda p: (p[0] / UNITS, p[1] / UNITS, p[2] / UNITS)  # noqa: E731
    lamps = {}
    for part in car.lods[0]:
        if s2_cars.block_role(part) != "body":
            continue
        for fi, f in enumerate(part.faces):
            lk = mats.lamp(f.material)
            if lk:
                mats.frame_override[f.material] = lk[1]
                group = lamps.setdefault(lk[0], {})
                group.setdefault(id(part), (part, [], {}))[1].append(fi)
                group[id(part)][2][f.material] = lk[2]
    start = len(indices)
    body = []
    wheels = {}
    n_body = 0
    for part in car.lods[0]:
        role = s2_cars.block_role(part)
        bp = part.position
        if role == "body":
            k = 0.78 if part.name.lower() == "fai" else 1.0  # arch backing behind the body sides
            xf = lambda v, bp=bp, k=k: to_m(((v[0] + bp[0]) * k, v[1] + bp[1], v[2] + bp[2]))  # noqa: E731
            export_track.face_triangles(part, mats, xf, vertices, indices, layers={}, records=body, owner=n_body)
            n_body += 1
        else:
            x, _, z = bp
            wheels.setdefault(("f" if z < 0 else "b") + ("l" if x > 0 else "r"), []).append(part)
    export_track.resolve_coplanar(body, vertices, cell=0.5)
    if "--no-inner-skin" not in flags:
        export_track.inner_skin(body, vertices, indices)
    mats.frame_override = {}
    parts.append(("body", start, len(indices) - start, 1, model, (0.0, 0.0, 0.0), 0.0))
    for kind, group in sorted(lamps.items()):
        start = len(indices)
        for part, faces, on_frames in group.values():
            sub = types.SimpleNamespace(vertices=part.vertices, uvs=part.uvs, orders=[], name=part.name,
                                        position=part.position, faces=[part.faces[i] for i in faces])
            mats.frame_override = dict(on_frames)
            bp = part.position
            export_track.face_triangles(sub, mats, lambda v, bp=bp: to_m((v[0] + bp[0], v[1] + bp[1], v[2] + bp[2])),
                                        vertices, indices, layers={i: 12 for i in range(len(faces))})
        mats.frame_override = {}
        parts.append(("lamps", start, len(indices) - start, kind, model, (0.0, 0.0, 0.0), 0.0))
    for corner, blocks in sorted(wheels.items()):
        tyre = next((b for b in blocks if s2_cars.block_role(b) == "tyre"), blocks[0])
        centre = tyre.position
        tyres = [b for b in blocks if s2_cars.block_role(b) == "tyre"]
        hubs = [b for b in blocks if s2_cars.block_role(b) == "hub"]
        start = len(indices)
        if "--original-tyres" not in flags:
            export_track.round_tyre(tyres, centre, lambda r, g, b: r | (g << 8) | (b << 16) | (255 << 24), to_m,
                                    vertices, indices)
        else:
            for part in tyres:
                d = [part.position[c] - centre[c] for c in range(3)]
                export_track.face_triangles(part, mats, lambda v, d=d: to_m((v[0] + d[0], v[1] + d[1], v[2] + d[2])),
                                            vertices, indices)
        parts.append((corner, start, len(indices) - start, 2, model, to_m(centre), centre[1] / UNITS))
        start = len(indices)
        for part in hubs:
            d = [part.position[c] - centre[c] for c in range(3)]
            export_track.face_triangles(part, mats, lambda v, d=d: to_m((v[0] + d[0], v[1] + d[1], v[2] + d[2])),
                                        vertices, indices)
        parts.append((corner + "_hub", start, len(indices) - start, 3, model, to_m(centre), centre[1] / UNITS))
    return vertices, indices, parts


def add_cars(out_path, datdir, cars, hicolour, flags, log=print):
    """Appends the cars to an exported .scrm (atlas rows at the end, parts, vertices, indices);
    keeps the trailing chunks (VEG1)."""
    s = load_scrm(out_path)
    atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4).copy()
    rows = s.atlas_h
    verts = []
    idx = []
    new_parts = []
    base_v = len(s.vertices)
    base_i = len(s.indices)
    car_rows = {}
    names = []
    for model, (team, num) in enumerate(cars):
        obj, pal, mlb = s2_cars.load_car(datdir, team, num)
        key = (team, num)
        if key not in car_rows:
            rgba = mlb_rgba(mlb, pal)
            off = rows * 256
            if hicolour:
                d16 = s2_cars.car_dir(datdir, team, colours=2)
                try:
                    t8 = s2_tex.MaterialTable(os.path.join(s2_cars.car_dir(datdir, team), "AUTO%d.MLB" % num),
                                              col_path=os.path.join(s2_cars.car_dir(datdir, team), "AUTO%d.COL" % num))
                    t16 = s2_tex.MaterialTable(os.path.join(d16, "AUTO%d.MLB" % num),
                                               hic_path=os.path.join(d16, "AUTO%d.HIC" % num))
                    recolour(rgba, 0, t8, t16)
                except (OSError, struct.error) as e:
                    log("  car %d.%d: no 65K colours (%s)" % (team, num, e))
            if rows + len(rgba) // 256 > MAX_ATLAS_ROWS:
                log("  car %d.%d skipped: atlas would exceed %d rows" % (team, num, MAX_ATLAS_ROWS))
                continue
            atlas = np.vstack([atlas, rgba])
            car_rows[key] = off
            rows += len(rgba) // 256
        mats = s2_cars.CarMaterials(mlb, pal, car_rows[key])
        v, i, p = car_parts(obj, mats, len(names), flags)
        vstart = base_v + len(verts)
        for name, st, n, kind, owner, offset, radius in p:
            new_parts.append(["s2_%d%d_%s" % (team, num, name), base_i + len(idx) + st, n, kind, owner, offset, radius])
        idx += [vstart + k for k in i]
        verts += v
        names.append(s2_cars.label(team, num))
    arr = np.zeros(len(verts), VERTEX_DTYPE)
    if verts:
        arr["pos"] = [v[0] for v in verts]
        arr["normal"] = [v[1] for v in verts]
        arr["uv"] = [v[2] for v in verts]
        arr["color"] = [v[3] & 0xFFFFFFFF for v in verts]
        arr["pattern"] = [v[4] for v in verts]
        arr["tex_base"] = [v[5] for v in verts]
        arr["tex_size"] = [v[6] for v in verts]
    s.vertices = np.concatenate([s.vertices, arr])
    s.indices = np.concatenate([s.indices, np.array(idx, np.uint32)])
    car_atlas_rows = rows - s.atlas_h
    s.parts = s.parts + new_parts
    s.atlas = atlas.tobytes()
    s.atlas_h = rows
    write_scrm(s, out_path)
    log("  cars: %d models (%s); %d atlas rows for their texels, atlas %d rows" % (
        len(names), "; ".join(names), car_atlas_rows, rows))
    return names


def cars_only(datdir, cars, hicolour=True, flags=()):
    """An in-memory .scrm with only the given cars (no track, no lines): for previews."""
    from scrm_io import Scrm
    s = Scrm()
    s.atlas_w, s.atlas_h = 256, 0
    atlas = np.zeros((0, 4), np.uint8)
    verts, idx, parts = [], [], []
    for model, (team, num) in enumerate(cars):
        obj, pal, mlb = s2_cars.load_car(datdir, team, num)
        rgba = mlb_rgba(mlb, pal)
        if hicolour:
            d8, d16 = s2_cars.car_dir(datdir, team), s2_cars.car_dir(datdir, team, colours=2)
            recolour(rgba, 0, s2_tex.MaterialTable(os.path.join(d8, "AUTO%d.MLB" % num),
                                                  col_path=os.path.join(d8, "AUTO%d.COL" % num)),
                     s2_tex.MaterialTable(os.path.join(d16, "AUTO%d.MLB" % num),
                                          hic_path=os.path.join(d16, "AUTO%d.HIC" % num)))
        mats = s2_cars.CarMaterials(mlb, pal, len(atlas))
        atlas = np.vstack([atlas, rgba])
        v, i, p = car_parts(obj, mats, model, flags)
        base_v, base_i = len(verts), len(idx)
        for name, st, n, kind, owner, offset, radius in p:
            parts.append(["%s|%s" % (s2_cars.label(team, num), name), base_i + st, n, kind, owner, offset, radius])
        idx += [base_v + k for k in i]
        verts += v
    arr = np.zeros(len(verts), VERTEX_DTYPE)
    for key, col in (("pos", 0), ("normal", 1), ("uv", 2), ("color", 3), ("pattern", 4), ("tex_base", 5),
                     ("tex_size", 6)):
        arr[key] = [v[col] for v in verts]
    s.vertices, s.indices, s.parts = arr, np.array(idx, np.uint32), parts
    s.atlas, s.atlas_h = atlas.tobytes(), len(atlas) // 256
    return s


def write_scrm(s, path):
    """scrm_io.save_scrm plus the trailing chunks (VEG1, then SURF), which save_scrm leaves out
    by default for tracks whose geometry changed; here the track part is untouched."""
    from scrm_io import save_scrm
    save_scrm(s, path, trailing=True)


MAT_GLOW = 208   # Screamer 2: light haze billboards (lamp halos, floodlights, MAP7's lit trusses)


def glow_cutout(out_path, datdir, track, night, log=print):
    """Material type 208 (not in Screamer 1) is a light-haze billboard blended by the original
    renderer: a street lamp or floodlight panel, or MAP7's trusses, inside a blue glow. The
    Screamer 1 exporter draws unknown types opaque: big blue panels, and the night lamp halos
    (wide and tall, California) stood across the streets as walls for the collision world. Here they
    become cut-outs: the haze texels (blue-dominant) transparent, the rest alpha-tested
    (pattern 6), which the collision world skips when mostly transparent."""
    s = load_scrm(out_path)
    gfx = s2_track.gfx_dir(datdir, track, night)
    t8 = s2_tex.MaterialTable(os.path.join(gfx, track + ".MLB"), col_path=os.path.join(gfx, track + ".COL"))
    atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4).copy()
    keys = set()
    texels = 0
    for k in range(t8.count):
        e = t8.entry_at(k * 16)
        if e[0] != MAT_GLOW:
            continue
        w, h = e[2] + 1, e[3] + 1
        for f in set(t8.frames(k * 16)):
            keys.add((f, (e[2] & 0xFFFF) | ((e[3] & 0xFFFF) << 16)))
            addr = f + (np.arange(h)[:, None] * 256 + np.arange(w)[None, :]).reshape(-1)
            addr = addr[addr < len(atlas)]
            rgb = atlas[addr, :3].astype(np.int32)
            haze = (rgb[:, 2] - rgb[:, 0] > 40) & (rgb[:, 2] >= rgb[:, 1])
            atlas[addr[haze], 3] = 0
            texels += int(haze.sum())
    if not keys:
        return 0
    v = s.vertices
    sel = ((v["pattern"] & 0xFF) == export_track.PATTERN_ATLAS) & \
        np.array([(int(b), int(z)) in keys for b, z in zip(v["tex_base"], v["tex_size"])])
    v["pattern"][sel] = (v["pattern"][sel] & ~np.uint32(0xFF)) | np.uint32(export_track.PATTERN_ATLAS_ALPHA)
    s.atlas = atlas.tobytes()
    write_scrm(s, out_path)
    log("  glow billboards (type 208): %d materials cut out (%d haze texels transparent), %d vertices alpha-tested" % (
        len(keys), texels, int(sel.sum())))
    return int(sel.sum())


def hicolour_track(out_path, datdir, track, night, tag, stage_root, log=print):
    """Recolours the track's texels and the sky from the 65K set."""
    s = load_scrm(out_path)
    atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4).copy()
    gfx8 = s2_track.gfx_dir(datdir, track, night)
    gfx16 = s2_track.gfx_dir(datdir, track, night, colours=2)
    if not os.path.isdir(gfx16):
        log("  65K colours: no %s" % gfx16)
        return
    t8 = s2_tex.MaterialTable(os.path.join(gfx8, track + ".MLB"), col_path=os.path.join(gfx8, track + ".COL"))
    t16 = s2_tex.MaterialTable(os.path.join(gfx16, track + ".MLB"), hic_path=os.path.join(gfx16, track + ".HIC"))
    n = recolour(atlas, 0, t8, t16)
    sky = os.path.join(gfx16, track + ".BCK")
    sky_done = False
    if s.sky_row and os.path.exists(sky):
        img = np.asarray(s2_tex.load_bck(sky).convert("RGBA"))
        halves = np.concatenate([img[:, :256].reshape(-1, 4), img[:, 256:].reshape(-1, 4)])
        a0 = s.sky_row * 256
        atlas[a0:a0 + len(halves)] = halves
        sky_done = True
    s.atlas = atlas.tobytes()
    write_scrm(s, out_path)
    log("  65K colours: %d of %d track materials recoloured%s" % (n, t8.count, ", sky" if sky_done else ""))


GROUND_FILL_ALPHA = export_track.GROUND_FILL_ALPHA


def ground_ring(out_path, log=print, road_reach=30.0):
    """The ground fill (tools/ground_fill.py, unchanged) carries each border cell's material out
    to the horizon: its far ring is a flat quad 2.6 km long per border cell in that material's
    average colour, so a road, a wall or a bank at the fill's edge became a band of its colour
    across the landscape (MAP1: grey asphalt to the west). Here (a) the whole far ring takes one
    colour, the average of the fill's main ground material (most area among the tiles that are
    not road or paved), and (b) fill tiles
    that continue a road material (the surfaces under the racing lines, or any grey paved
    material) more than road_reach metres from any track geometry, and every fill tile more than
    twice that far, take the fill's main ground material (the fill's nearest-surface rule had
    spread a village pond or a bank's texture out to its edge)."""
    from scipy.spatial import cKDTree
    s = load_scrm(out_path)
    start, count = s.track_range()
    tri = s.indices[start:start + count].reshape(-1, 3)
    v = s.vertices
    alpha = (v["color"][tri[:, 0]] >> 24) & 255
    pattern = v["pattern"][tri[:, 0]] & 0xFF
    fill = alpha == GROUND_FILL_ALPHA
    if not fill.any():
        return
    P = v["pos"][tri].astype(np.float64)
    edge = np.max(np.stack([np.linalg.norm(P[:, a] - P[:, b], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))]), axis=0)
    ring = fill & (pattern == export_track.PATTERN_FLAT) & (edge > 1000.0)
    tiles = fill & (pattern == export_track.PATTERN_ATLAS)
    atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 4)

    def mean_rgb(base, size):
        w, h = (size & 0xFFFF) + 1, (size >> 16) + 1
        addr = base + (np.arange(0, h, 2)[:, None] * 256 + np.arange(0, w, 2)[None, :]).reshape(-1)
        addr = addr[addr < len(atlas)]
        return atlas[addr, :3].astype(np.float64).mean(axis=0) if len(addr) else np.zeros(3)

    # Road materials: the textures under the racing lines (non-fill surfaces).
    nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    up = nrm[:, 1] / (np.linalg.norm(nrm, axis=1) + 1e-12)
    surf = np.nonzero((~fill) & (up > 0.5) & ((pattern == 5) | (pattern == 6)))[0]
    cell = 4.0
    grid = {}
    lo = np.floor(P[surf][:, :, [0, 2]].min(axis=1) / cell).astype(np.int64)
    hi = np.floor(P[surf][:, :, [0, 2]].max(axis=1) / cell).astype(np.int64)
    for t, a, b in zip(surf, lo, hi):
        for gx in range(a[0], b[0] + 1):
            for gz in range(a[1], b[1] + 1):
                grid.setdefault((gx, gz), []).append(t)
    road = set()
    for p in s.paths[:3]:
        for x, _, z, _ in p[::2]:
            for t in grid.get((int(np.floor(x / cell)), int(np.floor(z / cell))), ()):
                q = P[t]
                d = (q[1, 2] - q[2, 2]) * (q[0, 0] - q[2, 0]) + (q[2, 0] - q[1, 0]) * (q[0, 2] - q[2, 2])
                if d == 0:
                    continue
                l0 = ((q[1, 2] - q[2, 2]) * (x - q[2, 0]) + (q[2, 0] - q[1, 0]) * (z - q[2, 2])) / d
                l1 = ((q[2, 2] - q[0, 2]) * (x - q[2, 0]) + (q[0, 0] - q[2, 0]) * (z - q[2, 2])) / d
                if min(l0, l1, 1 - l0 - l1) >= -1e-4:
                    road.add((int(v["tex_base"][tri[t, 0]]), int(v["tex_size"][tri[t, 0]])))
    # Ground materials of the fill tiles by area.
    area = 0.5 * np.linalg.norm(nrm, axis=1)
    by_mat = {}
    for t in np.nonzero(tiles)[0]:
        key = (int(v["tex_base"][tri[t, 0]]), int(v["tex_size"][tri[t, 0]]))
        by_mat[key] = by_mat.get(key, 0.0) + area[t]
    ground = {k: a for k, a in by_mat.items() if k not in road}
    if not ground:
        ground = by_mat
    main = max(ground, key=ground.get)
    # The ring in the main ground material's average colour: the fill beyond 2 * road_reach is
    # that material, so the two meet without a seam.
    colour = mean_rgb(*main)
    rgba = int(colour[0]) | (int(colour[1]) << 8) | (int(colour[2]) << 16) | (GROUND_FILL_ALPHA << 24)
    n_before = len({int(c) for c in v["color"][tri[ring, 0]]})
    vids = np.unique(tri[ring].reshape(-1))
    v["color"][vids] = rgba
    # Road-material tiles away from the track: the main ground material.
    keep_far = np.zeros(len(tri), bool)
    # Paved materials too (grey: asphalt, concrete, squares the lines never cross).
    for k in by_mat:
        c = mean_rgb(*k)
        if k != main and (c.max() - c.min()) / max(c.max(), 1.0) < 0.12:
            road.add(k)
    road.discard(main)
    if road:
        geo = np.nonzero(~fill)[0]
        tree = cKDTree(P[geo].mean(axis=1)[:, [0, 2]])
        cand = np.nonzero(tiles & np.array([(int(b), int(z)) in road for b, z in
                                            zip(v["tex_base"][tri[:, 0]], v["tex_size"][tri[:, 0]])]))[0]
        if len(cand):
            dist, _ = tree.query(P[cand].mean(axis=1)[:, [0, 2]])
            keep_far[cand[dist > road_reach]] = True
        # Any material far out (a pond, a bank's texture spread to the fill's edge): the ground.
        rest = np.nonzero(tiles & ~keep_far)[0]
        if len(rest):
            dist, _ = tree.query(P[rest].mean(axis=1)[:, [0, 2]])
            keep_far[rest[dist > 2 * road_reach]] = True
    mcol = mean_rgb(*main)
    mrgba = int(mcol[0]) | (int(mcol[1]) << 8) | (int(mcol[2]) << 16) | (GROUND_FILL_ALPHA << 24)
    fv = np.unique(tri[keep_far].reshape(-1))
    v["tex_base"][fv] = main[0]
    v["tex_size"][fv] = main[1]
    v["color"][fv] = mrgba
    s.vertices = v
    write_scrm(s, out_path)
    log("  ground ring: %d far-ring triangles in one ground colour %s (was %d colours); %d road-material fill "
        "triangles beyond %.0f m now ground (%d road materials)" % (
            int(ring.sum()), tuple(int(c) for c in colour), n_before, int(keep_far.sum()), road_reach, len(road)))


def export(datdir, track, out_path, night=False, cars=None, hicolour=True, flags=(), stage_root=None, log=print,
           cars2=None):
    t0 = time.time()
    cars = cars or s2_cars.DEFAULT_CARS
    rosters = [(out_path, cars)]
    if cars2 is not None:
        if not cars2 or len(set(cars) | set(cars2)) != len(cars) + len(cars2):
            raise ValueError("empty or duplicate model selection across car sets")
        rosters.append((os.path.splitext(out_path)[0] + "_cars2.scrm", cars2))
    stage_root = stage_root or os.path.join(os.path.dirname(os.path.abspath(out_path)), "stage")
    log("%s (%s, %s)" % (track, s2_track.TRACKS[track][0], "night" if night else "day"))
    tag, objects, inst = export_track_part(datdir, track, night, out_path, stage_root, flags)
    glow_cutout(out_path, datdir, track, night, log)
    # BLND and ANM1 both store metadata in vertex RGB. Converting glow
    # materials to cutouts first prevents the ground pass from overwriting
    # their frame references or splitting them as opaque ground.
    if export_track.terrain_blend is not None and "--no-terrain-blend" not in flags:
        with open(os.path.join(stage_root, tag + "H", tag + ".MLB"), "rb") as source:
            export_track.terrain_blend.apply(out_path, out_path, track=tag, mlb=source.read(), log=log)
    if hicolour:
        hicolour_track(out_path, datdir, track, night, tag, stage_root, log)
    if "--no-ground-fill" not in flags:
        ground_ring(out_path, log)
    if cars2 is not None:
        shutil.copyfile(out_path, rosters[1][0])
    for target, roster in rosters:
        names = add_cars(target, datdir, roster, hicolour, flags, log)
        if len(names) != len(roster):
            raise ValueError(f"{target}: only {len(names)} of {len(roster)} requested models fit the atlas")
    log("  done in %.0f s -> %s" % (time.time() - t0, out_path))


def relines(datdir, track, scrm_path, night=False, log=print):
    """Recomputes the racing lines of an exported track in place (geometry untouched)."""
    objects, inst = s2_track.load_track(datdir, track, night)
    lines = make_lines(datdir, track, night, objects, inst, export_track.RoadHeight(objects, inst), log)
    s = load_scrm(scrm_path)
    s.paths = [np.array(p, np.float32) for p in lines]
    write_scrm(s, scrm_path)
    for k, p in enumerate(s.paths):
        steps = np.linalg.norm(np.diff(np.vstack([p[:, :3], p[:1, :3]]), axis=0), axis=1)
        log("  path %d: %d points, %.0f m, max step %.1f m, height %.1f..%.1f m" % (
            k, len(p), steps.sum(), steps.max(), p[:, 1].min(), p[:, 1].max()))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = [a for a in sys.argv[1:] if a.startswith("--")]
    if args and args[0] == "relines":
        relines(args[1], args[2].upper(), args[3], "--night" in flags)
        return
    if args and args[0] == "hicolour":   # redo the track's 65K recolouring of an export
        hicolour_track(args[3], args[1], args[2].upper(), "--night" in flags, None, None)
        return
    if args and args[0] == "glow":       # cut out the type-208 glow billboards of an export
        glow_cutout(args[3], args[1], args[2].upper(), "--night" in flags)
        return
    if args and args[0] == "ring":       # ground fill: one far-ring colour, no road bands
        ground_ring(args[1])
        return
    rosters = {}
    for option in ("--cars", "--cars2"):
        if option in sys.argv:
            spec = sys.argv[sys.argv.index(option) + 1]
            rosters[option] = s2_cars.parse_spec(spec)
            args.remove(spec)
    cars, cars2 = rosters.get("--cars"), rosters.get("--cars2")
    datdir, track, out = args[:3]
    night = "--night" in flags
    hicolour = "--no-hicolour" not in flags
    if track.lower() == "all":
        requested = [a.strip().upper() for a in args[3].split(",")] if len(args) > 3 else list(s2_track.TRACKS)
        if len(set(requested)) != len(requested) or set(requested).difference(s2_track.TRACKS):
            raise ValueError("duplicate or unknown track selection")
        # A filtered request must never silently pass with no generated files.
        selected = []
        for t in requested:
            if night and s2_track.optional_night_absent(datdir, t):
                print(f"{t}: optional night archives absent")
                continue
            if any(not os.path.isdir(s2_track.gfx_dir(datdir, t, night, i)) for i in (1, 2)):
                raise ValueError(f"{t}: missing required graphics archive pair")
            selected.append(t)
        if not selected or (len(args) > 3 and selected != requested):
            raise ValueError("requested lighting variant is unavailable")
        os.makedirs(out, exist_ok=True)
        failed = []
        for t in selected:
            try:
                export(datdir, t, os.path.join(out, tag_of(t, night) + ".scrm"), night, cars, hicolour, flags,
                       os.path.join(out, "stage"), cars2=cars2)
            except Exception:  # noqa: BLE001 - report and go on with the next track
                import traceback
                traceback.print_exc()
                failed.append(t)
        if failed:
            print("failed: %s" % ", ".join(failed))
            sys.exit(1)
    else:
        export(datdir, track.upper(), out, night, cars, hicolour, flags, cars2=cars2)


if __name__ == "__main__":
    main()
