r"""Writes a Dressing into a .scrm (and its HD pack), and runs the exporter in-process with a
region's dressing (the track builder's / Screamer 2 exporter's pattern: export_track.main()
with patched loaders, then a post-export step).

    from scenery_kits import apply
    apply.apply_dressing("in.scrm", dressing, "out.scrm")            # any exported .scrm
    apply.export_dressed(r"work\extract", "MAP6", "out.scrm", "savanna", seed=1)

What apply_dressing does:
1. atlas: the dressing's materials are packed (shelves) into new rows after the last atlas row,
   at their preferred size, halved (largest first) until they fit under 16384 rows;
2. ground retexture: every ground triangle listed in dressing.retexture takes its new material
   (texBase / texSize; uv, colour and pattern unchanged: the fill keeps vertex alpha 254 and
   bit 14 clear, so the collision filter still drops it); triangles sharing vertices are
   recoloured per connected group so no vertex is torn between two materials;
3. geometry: vertices appended, triangles inserted at the end of the track part (before the
   classic-plant range when the file has VEG1, whose index ranges are shifted);
4. HD pack: <in>_hd.png / .bin (SCHD v1 / v2) copied with the dressing's HD paintings appended
   (16-texel gutters, class info), written as <out>_hd.*; without an input pack a pack with only
   the dressing's materials is written.
"""

import json
import math
import os
import struct
import sys
import time

import numpy as np
from PIL import Image

from . import lib
from .geom import SHADE

ATLAS_ROWS = 16384
HD_GUTTER = 16


# =============================================================================================
# Atlas packing

def pack_rows(sizes, width=256):
    """Shelf packing of (w, h) rectangles in a `width`-wide strip: returns positions (x, y)
    and the total height."""
    order = sorted(range(len(sizes)), key=lambda k: (-sizes[k][1], -sizes[k][0]))
    pos = [None] * len(sizes)
    x = y = sh = 0
    for k in order:
        w, h = sizes[k]
        if x + w > width:
            y += sh
            x, sh = 0, 0
        pos[k] = (x, y)
        x += w
        sh = max(sh, h)
    return pos, y + sh


def plan_atlas(materials, free_rows, log=print):
    """Sizes per material that fit in free_rows: halves the largest materials until the
    packed height fits (never below 16 texels)."""
    names = sorted(materials)
    sizes = {n: list(materials[n].size) for n in names}
    while True:
        pos, h = pack_rows([tuple(sizes[n]) for n in names])
        if h <= free_rows:
            break
        big = max(names, key=lambda n: sizes[n][0] * sizes[n][1])
        if sizes[big][0] <= 16 and sizes[big][1] <= 16:
            raise RuntimeError("dressing textures do not fit in %d free atlas rows" % free_rows)
        sizes[big] = [max(16, sizes[big][0] // 2), max(16, sizes[big][1] // 2)]
    halved = [n for n in names if tuple(sizes[n]) != tuple(materials[n].size)]
    if halved:
        log("  atlas: %d of %d dressing textures reduced to fit (%d rows free)" % (len(halved), len(names), free_rows))
    return names, sizes, pos, h


# =============================================================================================
# VEG1 chunk patch

def _veg1_shift(blob, insert_at, n_add):
    """Shifts the index ranges of a VEG1 chunk for n_add indices inserted at insert_at."""
    if not blob or blob[:4] != b"VEG1":
        return blob
    b = bytearray(blob)
    o = 8
    nl, _ = struct.unpack_from("<2I", b, o)
    o += 8 + 4 * nl
    o += 8  # vertex range (unchanged: our vertices go after it)
    npr = struct.unpack_from("<I", b, o)[0]
    o += 4
    for _ in range(npr):
        kind, s0, c0, s1, c1 = struct.unpack_from("<5I", b, o)
        if s0 >= insert_at:
            s0 += n_add
        if s1 >= insert_at:
            s1 += n_add
        struct.pack_into("<5I", b, o, kind, s0, c0, s1, c1)
        o += 40
    ni = struct.unpack_from("<I", b, o)[0]
    o += 4 + ni * 32
    vstart, vcount = struct.unpack_from("<2I", blob, 8 + 8 + 4 * nl)
    o += vcount * 8
    cs, cc = struct.unpack_from("<2I", b, o)
    if cs >= insert_at:
        cs += n_add
    struct.pack_into("<2I", b, o, cs, cc)
    o += 8
    ng = struct.unpack_from("<I", b, o)[0]
    o += 4
    tri_at = insert_at // 3
    for k in range(ng):
        t = struct.unpack_from("<I", b, o + 4 * k)[0]
        if t >= tri_at:
            struct.pack_into("<I", b, o + 4 * k, t + n_add // 3)
    return bytes(b)


def _veg1_classic(blob):
    if not blob or blob[:4] != b"VEG1":
        return None
    o = 8
    nl, _ = struct.unpack_from("<2I", blob, o)
    o += 8 + 4 * nl
    vstart, vcount = struct.unpack_from("<2I", blob, o)
    o += 8
    npr = struct.unpack_from("<I", blob, o)[0]
    o += 4 + npr * 40
    ni = struct.unpack_from("<I", blob, o)[0]
    o += 4 + ni * 32 + vcount * 8
    return struct.unpack_from("<2I", blob, o)


def _veg1_parse(blob):
    o = 8
    nl, ls = struct.unpack_from("<2I", blob, o)
    o += 8
    layers = blob[o:o + 4 * nl]
    o += 4 * nl
    vstart, vcount = struct.unpack_from("<2I", blob, o)
    o += 8
    npr = struct.unpack_from("<I", blob, o)[0]
    protos = blob[o + 4:o + 4 + npr * 40]
    o += 4 + npr * 40
    ni = struct.unpack_from("<I", blob, o)[0]
    o += 4 + ni * 32
    wind = blob[o:o + vcount * 8]
    o += vcount * 8
    cs, cc = struct.unpack_from("<2I", blob, o)
    o += 8
    ng = struct.unpack_from("<I", blob, o)[0]
    grass = blob[o + 4:o + 4 + ng * 4]
    o += 4 + ng * 4
    tail = blob[o:]
    return dict(nl=nl, ls=ls, layers=layers, vstart=vstart, vcount=vcount, npr=npr, protos=protos, wind=wind,
                cs=cs, cc=cc, ng=ng, grass=grass, tail=tail)


def _veg1_build(v, protos, n_inst_bytes, cs, cc, grass):
    out = bytearray(b"VEG1" + struct.pack("<I", 1))
    out += struct.pack("<2I", v["nl"], v["ls"]) + v["layers"]
    out += struct.pack("<2I", v["vstart"], v["vcount"])
    out += struct.pack("<I", v["npr"]) + bytes(protos)
    out += n_inst_bytes
    out += v["wind"]
    out += struct.pack("<2I", cs, cc)
    out += struct.pack("<I", len(grass)) + (struct.pack("<%dI" % len(grass), *grass) if len(grass) else b"")
    out += v["tail"]
    return bytes(out)


def _veg1_instances_bytes(blob):
    o = 8
    nl, _ = struct.unpack_from("<2I", blob, o)
    o += 8 + 4 * nl + 8
    npr = struct.unpack_from("<I", blob, o)[0]
    o += 4 + npr * 40
    ni = struct.unpack_from("<I", blob, o)[0]
    return blob[o:o + 4 + ni * 32]


def remove_track_triangles(s, tri_ids, log=print):
    """Removes triangles (global triangle numbers, index / 3) of the track part: the index
    array is compacted and every part, the VEG1 prototype / classic ranges and grass triangle
    list are remapped. Returns the number removed."""
    T = s.indices.reshape(-1, 3)
    start, count = s.track_range()
    ids = np.asarray(tri_ids, np.int64)
    ids = ids[(ids >= start // 3) & (ids < (start + count) // 3)]
    if not len(ids):
        return 0
    keep = np.ones(len(T), bool)
    keep[ids] = False
    prefix = np.concatenate([[0], np.cumsum(keep)])
    s.indices = T[keep].ravel()
    for part in s.parts:
        a, c = part[1] // 3, part[2] // 3
        part[1] = int(prefix[a] * 3)
        part[2] = int((prefix[a + c] - prefix[a]) * 3)
    if s.trailing and s.trailing[:4] == b"VEG1":
        v = _veg1_parse(s.trailing)
        protos = bytearray(v["protos"])
        for k in range(v["npr"]):
            kind, s0, c0, s1, c1 = struct.unpack_from("<5I", protos, k * 40)
            struct.pack_into("<5I", protos, k * 40, kind, int(prefix[s0 // 3] * 3), c0, int(prefix[s1 // 3] * 3), c1)
        cs = int(prefix[v["cs"] // 3] * 3)
        cc = int((prefix[(v["cs"] + v["cc"]) // 3] - prefix[v["cs"] // 3]) * 3)
        g = np.frombuffer(v["grass"], np.uint32).astype(np.int64) if v["ng"] else np.zeros(0, np.int64)
        g = prefix[g[keep[g]]].astype(np.uint32).tolist() if len(g) else []
        s.trailing = _veg1_build(v, protos, _veg1_instances_bytes(s.trailing), cs, cc, g)
    log("  host objects removed: %d triangles" % len(ids))
    return int(len(ids))


def drop_host_plants(s, log=print):
    """Removes the host's plants from the track part: the classic-plant range and every VEG1
    instance (VEG1 kept, empty), or without VEG1 the trailing run of plant triangles. Returns
    the number of triangles removed."""
    from .terrain import host_plant_mask
    start, count = s.track_range()
    mask = host_plant_mask(s, start, count)
    n = int(mask.sum())
    if n == 0:
        return 0
    k0 = int(np.argmax(mask))  # the plants are one trailing run
    a, b = start + 3 * k0, start + 3 * (k0 + n)
    removed = b - a
    s.indices = np.concatenate([s.indices[:a], s.indices[b:]])
    for part in s.parts:
        if part[3] == 0:
            part[2] -= removed
        elif part[1] >= b:
            part[1] -= removed
    if s.trailing and s.trailing[:4] == b"VEG1":
        v = _veg1_parse(s.trailing)
        protos = bytearray(v["protos"])
        for k in range(v["npr"]):
            kind, s0, c0, s1, c1 = struct.unpack_from("<5I", protos, k * 40)
            struct.pack_into("<5I", protos, k * 40, kind, s0 - removed if s0 >= b else s0, c0,
                             s1 - removed if s1 >= b else s1, c1)
        out = bytearray(b"VEG1" + struct.pack("<I", 1))
        out += struct.pack("<2I", v["nl"], v["ls"]) + v["layers"]
        out += struct.pack("<2I", v["vstart"], v["vcount"])
        out += struct.pack("<I", v["npr"]) + bytes(protos)
        out += struct.pack("<I", 0)                     # no instances: the host's trees are gone
        out += v["wind"]
        out += struct.pack("<2I", a, 0)                 # empty classic range at the track end
        out += struct.pack("<I", v["ng"]) + v["grass"]
        out += v["tail"]
        s.trailing = bytes(out)
    log("  host plants dropped: %d triangles" % (removed // 3))
    return removed // 3


# =============================================================================================
# HD pack

def read_hd(stem):
    binp, pngp = stem + ".bin", stem + ".png"
    if not (os.path.exists(binp) and os.path.exists(pngp)):
        return None
    data = open(binp, "rb").read()
    if data[:4] != b"SCHD":
        return None
    version, scale, w, h, count = struct.unpack_from("<5I", data, 4)
    rec = 7 if version >= 2 else 6
    recs = [list(struct.unpack_from("<%dI" % rec, data, 24 + k * rec * 4)) for k in range(count)]
    if rec == 6:
        recs = [r + [0] for r in recs]
    img = np.asarray(Image.open(pngp).convert("RGBA"))
    return {"scale": scale, "w": w, "h": h, "recs": recs, "img": img}


def _gutter(img, g, tile):
    """Pads an HD image with a gutter: wrapped content for tiling materials, clamped edges
    otherwise."""
    mode = "wrap" if tile else "edge"
    return np.pad(img, ((g, g), (g, g), (0, 0)), mode=mode)


def write_hd(stem_out, pack, mats, placed, log=print, width=None):
    """Appends the dressing materials' HD paintings to a pack (or a new pack) and writes it."""
    t0 = time.time()
    if pack is None:
        pack = {"scale": 4, "w": width or 4096, "h": 0, "recs": [], "img": np.zeros((0, width or 4096, 4), np.uint8)}
    W = pack["w"]
    names = sorted(mats)
    imgs = []
    for n in names:
        m = mats[n]
        hd = m.hd_image()
        a = (np.clip(hd, 0, 1) * 255 + 0.5).astype(np.uint8)
        if m.alpha:
            a[..., 3] = np.where(a[..., 3] >= 128, 255, 0)
        imgs.append(_gutter(a, HD_GUTTER, m.tile))
    pos, add_h = pack_rows([(im.shape[1], im.shape[0]) for im in imgs], W)
    H0 = pack["h"]
    out = np.zeros((H0 + add_h, W, 4), np.uint8)
    if H0:
        out[:H0] = pack["img"]
    recs = [list(r) for r in pack["recs"]]
    for n, im, (x, y) in zip(names, imgs, pos):
        h, w = im.shape[:2]
        out[H0 + y:H0 + y + h, x:x + w] = im
        base, size = placed[n]
        m = mats[n]
        info = (m.cls & 0xFF) | (0x100 if m.alpha else 0x200)
        recs.append([base, size, x + HD_GUTTER, H0 + y + HD_GUTTER, w - 2 * HD_GUTTER, h - 2 * HD_GUTTER, info])
    Image.fromarray(out, "RGBA").save(stem_out + ".png", compress_level=1)
    with open(stem_out + ".bin", "wb") as f:
        f.write(b"SCHD" + struct.pack("<5I", 2, pack["scale"], W, out.shape[0], len(recs)))
        for r in recs:
            f.write(struct.pack("<7I", *r))
    log("  HD pack: %d + %d materials, %dx%d (%.1f s)" % (len(pack["recs"]), len(names), W, out.shape[0],
                                                        time.time() - t0))
    return stem_out


# =============================================================================================
# Apply

def apply_dressing(scrm_in, dressing, scrm_out, hd_in=None, hd=True, log=print, scrm=None):
    """Writes the dressing into a copy of scrm_in (see the module docstring). Returns a report
    dict (triangles, atlas rows, retextured triangles, HD)."""
    from scrm_io import load_scrm, save_scrm, VERTEX_DTYPE
    t0 = time.time()
    s = scrm if scrm is not None else load_scrm(scrm_in)
    mats = dressing.materials
    free = ATLAS_ROWS - s.atlas_h
    names, sizes, pos, rows = plan_atlas(mats, free, log)
    atlas = np.frombuffer(s.atlas, np.uint8).reshape(-1, 256, 4)
    block = np.zeros((rows, 256, 4), np.uint8)
    placed = {}
    for n, (x, y) in zip(names, pos):
        w, h = sizes[n]
        img = mats[n].atlas_image(w, h)
        block[y:y + h, x:x + w] = img
        placed[n] = ((s.atlas_h + y) * 256 + x, (w - 1) | ((h - 1) << 16))
    s.atlas = atlas.tobytes() + block.tobytes()
    s.atlas_h += rows
    report = {"atlas_rows_added": int(rows), "atlas_rows": int(s.atlas_h), "materials": len(names)}
    # ground retexture
    ids, rnames = dressing.retexture
    if ids is not None and len(ids):
        tri = s.indices.reshape(-1, 3)
        ids = np.asarray(ids, np.int64)
        base = np.array([placed[n][0] for n in rnames], np.uint32)
        size = np.array([placed[n][1] for n in rnames], np.uint32)
        # group triangles sharing vertices (one polygon of the exporter): the group's majority
        tv = tri[ids]
        owner = {}
        for k in range(len(ids)):
            for v in tv[k]:
                owner.setdefault(int(v), k)
        # vertex -> material of its first triangle; then every triangle takes its first vertex's
        vb = s.vertices["tex_base"].copy()
        vs = s.vertices["tex_size"].copy()
        for v, k in owner.items():
            vb[v] = base[k]
            vs[v] = size[k]
        s.vertices["tex_base"] = vb
        s.vertices["tex_size"] = vs
        # flat-colour fill (the far ring): the new ground's mean colour, alpha kept (254)
        means = {n: np.clip(mats[n].mean_colour() * 255, 0, 255).astype(np.uint32) for n in set(rnames)}
        col = s.vertices["color"].copy()
        patv = s.vertices["pattern"]
        for v, k in owner.items():
            if (int(patv[v]) & 0xFF) == 0:
                mc = means[rnames[k]]
                col[v] = (int(col[v]) & 0xFF000000) | int(mc[0]) | (int(mc[1]) << 8) | (int(mc[2]) << 16)
        s.vertices["color"] = col
        report["retextured"] = int(len(ids))
    # host buildings, walls and hedges replaced by the region's (hostscan.py)
    rem = getattr(dressing, "remove_tris", None)
    if rem is not None and len(rem):
        report["host_triangles_removed"] = remove_track_triangles(s, rem, log)
    # host plants replaced by the dressing's flora
    if getattr(dressing, "drop_host_plants", False):
        report["host_plants_dropped"] = drop_host_plants(s, log)
    # region sky panorama, fog and zenith
    sky = getattr(dressing, "sky", None)
    if sky is not None and s.sky_row:
        sky_rows, fog, top = sky
        a = np.frombuffer(s.atlas, np.uint8).reshape(-1, 256, 4).copy()
        a[s.sky_row:s.sky_row + 256] = sky_rows[:, :256]
        a[s.sky_row + 256:s.sky_row + 512] = sky_rows[:, 256:]
        s.atlas = a.tobytes()
        s.fog = tuple(float(c) for c in fog)
        s.sky_top = tuple(float(c) for c in top)
        report["sky"] = "repainted"
    # geometry
    g = dressing.geometry
    n_add = 0
    if g is not None and len(g["T"]):
        nv = len(g["P"])
        v = np.zeros(nv, VERTEX_DTYPE)
        v["pos"] = g["P"]
        v["normal"] = g["N"]
        v["uv"] = g["UV"]
        c8 = np.clip(np.round(g["C"] * 255), 0, 255).astype(np.uint32)
        v["color"] = c8[:, 0] | (c8[:, 1] << 8) | (c8[:, 2] << 16) | (c8[:, 3] << 24)
        mi = g["M"]
        tb = np.zeros(nv, np.uint32)
        ts = np.zeros(nv, np.uint32)
        for k, n in enumerate(g["mats"]):
            sel = mi == k
            tb[sel] = placed[n][0]
            ts[sel] = placed[n][1]
        pat = g["F"].astype(np.uint32)
        flat = mi < 0
        pat[flat] = pat[flat] & ~np.uint32(0xFF) & ~np.uint32(SHADE)
        v["pattern"] = pat
        v["tex_base"] = tb
        v["tex_size"] = ts
        first = len(s.vertices)
        s.vertices = np.concatenate([s.vertices, v])
        add = (g["T"].astype(np.int64) + first).astype(np.uint32).ravel()
        start, count = s.track_range()
        classic = _veg1_classic(s.trailing)
        if classic is not None and classic[0] + classic[1] == start + count:
            at = classic[0]          # before the classic-plant range (it must stay last)
        else:
            at = start + count
        s.indices = np.concatenate([s.indices[:at], add, s.indices[at:]])
        n_add = len(add)
        for part in s.parts:
            if part[3] == 0:
                part[2] += n_add
            elif part[1] >= at:
                part[1] += n_add
        s.trailing = _veg1_shift(s.trailing, at, n_add)
        report["triangles_added"] = n_add // 3
    save_scrm(s, scrm_out, trailing=True)  # VEG1 (shifted above), then SURF (re-aligned)
    report["seconds"] = round(time.time() - t0, 1)
    if hd:
        stem_in = hd_in or os.path.splitext(scrm_in)[0] + "_hd"
        pack = read_hd(stem_in)
        report["hd_base"] = stem_in if pack is not None else None
        write_hd(os.path.splitext(scrm_out)[0] + "_hd", pack, mats, placed, log)
    log("  dressing written: %s (+%d triangles, +%d atlas rows -> %d, %s retextured)" % (
        scrm_out, n_add // 3, rows, s.atlas_h, report.get("retextured", 0)))
    return report


# =============================================================================================
# Exporter in-process (Screamer 1 tracks and builder legs) and existing .scrm files

def _object_names(objects, inst, mats):
    import props3d
    import vegetation3d
    out = {}
    for o in sorted(set(i.obj for i in inst if i.obj < len(objects))):
        blocks = objects[o].lods[0]
        if not blocks:
            continue
        names = " ".join(b.name for b in blocks)
        kinds = set(vegetation3d.classify(b.name) for b in blocks) - {None}
        kind = ",".join(sorted(kinds))
        if not kind:
            try:
                kind = props3d.classify(blocks, mats) or ""
            except Exception:
                kind = ""
        out[o] = (names, kind)
    return out


def export_dressed(extract_dir, track, out_path, region, seed=0, options=None, section=None, hd_in=None,
                   veg3d=False, log=print):
    """Screamer 1 track (or a builder leg's library): runs tools/export_track.py in-process
    with the region's removals applied to the placements (load_track patched), then dresses the
    exported leg and writes it back (apply_dressing). Returns (dressing, report)."""
    import export_track
    import scrtrack
    from . import kits, terrain, dress_leg, SceneryItem
    kit = kits.get(region)
    objects, inst = scrtrack.load_track(extract_dir, track)
    gfx = os.path.join(extract_dir, track + "H")
    pal = export_track.load_palette(os.path.join(gfx, track + ".COL"))
    mlb = open(os.path.join(gfx, track + ".MLB"), "rb").read()
    mats = export_track.Materials(mlb, pal)
    names = _object_names(objects, inst, mats)
    items = []
    keep = []
    removed = 0
    for n_inst, i in enumerate(inst):
        nm, kind = names.get(i.obj, ("", ""))
        lo, hi = _instance_box(objects, i)
        it = SceneryItem(n_inst, lo, hi, nm, kind)
        replace = bool((options or {}).get("replace_host_plants", True))
        if lo is not None and (kit.contradicts(it) or (replace and kits.is_plant(it))) and not _is_road(objects, i):
            removed += 1
            continue
        keep.append(i)
        if lo is not None and not _is_road(objects, i):
            items.append(it)
    log("  %s: %d placements, %d removed for %s" % (track, len(inst), removed, region))

    def load_track(_e, _n, hi=True):
        return objects, keep

    saved = (scrtrack.load_track, sys.argv)
    export_track._poly_cache.clear()
    export_track._lift_cache.clear()
    scrtrack.load_track = load_track
    sys.argv = ["export_track.py", extract_dir, track, "AUTO00", out_path] + ([] if veg3d else ["--no-veg3d"])
    try:
        export_track.main()
    finally:
        scrtrack.load_track, sys.argv = saved
        export_track._poly_cache.clear()
        export_track._lift_cache.clear()
    leg = terrain.Leg.from_scrm(out_path, section=section)
    leg.scenery = [it for it in items if not _is_road_item(it)]
    d = dress_leg(leg, region, seed, dict(options or {}, log=log))
    d.notes.append("removed before export: %d placements" % removed)
    rep = apply_dressing(out_path, d, out_path, hd_in=hd_in, log=log, scrm=leg.source)
    rep["removed_placements"] = removed
    return d, rep


def dress_scrm(scrm_in, scrm_out, region, seed=0, options=None, section=None, hd_in=None, log=print):
    """Post-export path for an existing .scrm (Screamer 2 / Rally exports, builder legs):
    Leg.from_scrm, dress_leg, apply_dressing. Original scenery stays (no object names in a
    .scrm); the dressing keeps clear of it."""
    from . import terrain, dress_leg
    replace = bool((options or {}).get("replace_host_plants", True))
    leg = terrain.Leg.from_scrm(scrm_in, section=section, ignore_plants=replace)
    d = dress_leg(leg, region, seed, dict(options or {}, log=log))
    rep = apply_dressing(scrm_in, d, scrm_out, hd_in=hd_in, log=log, scrm=leg.source)
    return d, rep


def _instance_box(objects, i):
    import scrtrack
    pts = []
    for b in objects[i.obj].lods[0]:
        bp = b.position
        for v in b.vertices[:: max(1, len(b.vertices) // 24)]:
            pts.append(scrtrack.transform((v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]), i))
    if not pts:
        return None, None
    P = np.array(pts) / 256.0
    return P.min(0), P.max(0)


def _is_road(objects, i):
    return bool(getattr(i, "raw", None) is not None and len(i.raw) > 1 and i.raw[1] == 1)


def _is_road_item(it):
    return False
