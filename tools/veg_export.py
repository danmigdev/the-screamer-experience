r"""Realistic vegetation for export_track.py: prototypes, instances, texture layers, grass terrain
and the VEG1 chunk appended to the .scrm (after the paths: older loaders stop before it).

VEG1 layout (little endian):
    char magic[4] "VEG1", u32 version (1)
    u32 layerCount, u32 layerSize (256); u32 layerTexBase[layerCount]  atlas linear address
        of each layer (texSize = 255 | 255 << 16), rows after the sky panorama
    u32 vertexStart, vertexCount   vegetation vertices in the main vertex array
    u32 protoCount; proto[]: u32 kind (0 tree, 1 pine, 2 palm, 3 bush, 4 strip), u32 lod0Start,
        lod0Count, lod1Start, lod1Count (index ranges in the main index array, global vertex
        indices), float centre[3], float radius (bounding sphere, prototype space, metres),
        float height (wind bend scale)
    u32 instanceCount; instance[]: float pos[3] (metres), float cosYaw, sinYaw, scale,
        u32 proto, u32 tint (RGB8 = colour multiplier / 1.25, A8 = wind phase)
        world = (p * scale) rotated by yaw about y (x' = x cos - z sin, z' = x sin + z cos) + pos
    wind[vertexCount]: u8 mainBend, branch, branchPhase, flutter, u8 flags (1 leaf, 2 bark,
        4 frond, 8 snow), u8 layer, u16 0
    u32 classicStart, classicCount   index range of the classic (vegetation3d) plants at the end
        of the track part: the engine cuts it off when it draws these trees
    u32 grassTriCount; u32 grassTri[]  ground triangles with grass texture (first index / 3)
    float windDir[2], windStrength, windGust   defaults
Vertices of the prototypes are ordinary 48-byte vertices: pattern 6 (leaves, alpha-tested) or 5
(bark) with the plant bit 14, texBase / texSize = the layer's atlas rectangle, uv 0..256 over the
layer (bark tiles beyond 256), colour = sprite tint x baked occlusion, alpha 255. The existing
ray-traced shadow test (Scene.hlsl CandidateCoverage) therefore alpha-tests them unchanged.
"""

import json
import math
import os
import struct
import time

import numpy as np

import scrtrack
import trees
import veg_textures as vtex

UNITS = 256.0
KIND_ID = {"tree": 0, "pine": 1, "palm": 2, "bush": 3, "strip": 4}
VARIANTS = {"tree": 3, "pine": 3, "palm": 3, "bush": 2, "strip": 2}
SHADE_FLAG = 1 << 14
LAYER_SIZE = 256


def placement_hash(n_inst):
    """Same per-placement hash as the classic plants (export_track.py): yaw, scale, variant."""
    h = (n_inst * 2654435761) & 0xFFFFFFFF
    yaw = (h & 0xFFFF) / 65536.0 * 2 * math.pi
    sc = 0.9 + ((h >> 16) & 0xFF) / 255.0 * 0.2
    return h, yaw, sc


class Prototype:
    def __init__(self, obj, variant, kind, name, lods):
        self.obj, self.variant, self.kind, self.name = obj, variant, kind, name
        self.lods = [m.arrays() for m in lods]
        P = self.lods[0]["P"]
        lo, hi = P.min(axis=0), P.max(axis=0)
        self.centre = (lo + hi) / 2
        self.radius = float(np.linalg.norm(hi - lo) / 2)
        self.height = float(hi[1] - lo[1])


def build(objects, inst, mats, track, log=print, variants=None, only=None):
    """Grows the prototypes of every plant object and lists the placements."""
    t0 = time.time()
    protos, by_obj, kinds, sprites = [], {}, {}, {}
    for o in sorted(set(i.obj for i in inst if i.obj < len(objects))):
        if only is not None and o not in only:
            continue
        blocks = objects[o].lods[0]
        if not blocks:
            continue
        kind = trees.classify(blocks, mats)
        if not kind:
            continue
        try:
            sp = trees.Sprite(blocks, mats)
        except ValueError:
            continue
        K = (variants or VARIANTS)[kind]
        ids = []
        for v in range(K):
            lods = trees.build_species(blocks, mats, kind, seed=o * 101 + v, sprite=sp)
            pr = Prototype(o, v, kind, blocks[0].name, lods)
            ids.append(len(protos))
            protos.append(pr)
        by_obj[o] = ids
        kinds[o] = kind
        sprites[o] = sp
    instances = []
    for n_inst, i in enumerate(inst):
        if i.obj not in by_obj:
            continue
        h, yaw, sc = placement_hash(n_inst)
        ids = by_obj[i.obj]
        proto = ids[((h >> 24) & 0xFF) % len(ids)]
        theta = yaw + i.angle * 2.0 * math.pi / scrtrack.ANGLE_UNITS * (-scrtrack.ANGLE_SIGN)
        pos = scrtrack.transform((0.0, 0.0, 0.0), i)
        h2 = (n_inst * 40503 + 977) & 0xFFFF
        bright = 0.92 + 0.16 * ((h2 & 0xFF) / 255.0)
        warm = ((h2 >> 8) / 255.0 - 0.5) * 0.08
        tint = np.clip(np.array([bright * (1 + warm), bright, bright * (1 - warm)]) / 1.25, 0, 1)
        phase = ((h >> 8) & 0xFF) / 255.0
        instances.append({"proto": proto, "pos": (pos[0] / UNITS, pos[1] / UNITS, pos[2] / UNITS),
                          "cos": math.cos(theta), "sin": math.sin(theta), "scale": sc, "tint": tint,
                          "phase": phase, "obj": i.obj, "source": n_inst})
    log("  realistic vegetation: %d plant objects, %d prototypes, %d placements (%.1f s)" % (
        len(by_obj), len(protos), len(instances), time.time() - t0))
    return {"protos": protos, "instances": instances, "kinds": kinds, "sprites": sprites, "by_obj": by_obj}


def plant_objects(veg):
    return set(veg["by_obj"].keys())


def emit(veg, vertices, indices, layer_base):
    """Appends the prototype meshes to the main vertex / index arrays. Returns (vertexStart,
    vertexCount, wind bytes, per prototype [(lod0 start, count), (lod1 start, count)])."""
    v_start = len(vertices)
    wind = bytearray()
    ranges = []
    for pr in veg["protos"]:
        rr = []
        for a in pr.lods:
            base = len(vertices)
            P, N, UV, C, L, W, F = a["P"], a["N"], a["UV"], a["C"], a["L"], a["W"], a["F"]
            c8 = np.clip(np.round(C * 255), 0, 255).astype(np.uint32)
            col = c8[:, 0] | (c8[:, 1] << 8) | (c8[:, 2] << 16) | (255 << 24)
            w8 = np.clip(np.round(W * 255), 0, 255).astype(np.uint8)
            for k in range(len(P)):
                lay = int(L[k])
                pattern = (5 if vtex.LAYERS[lay] in vtex.OPAQUE else 6) | SHADE_FLAG
                vertices.append(((float(P[k, 0]), float(P[k, 1]), float(P[k, 2])),
                                 (float(N[k, 0]), float(N[k, 1]), float(N[k, 2])),
                                 (float(UV[k, 0]), float(UV[k, 1])), int(col[k]), pattern,
                                 layer_base[lay], 255 | (255 << 16)))
                wind += bytes((int(w8[k, 0]), int(w8[k, 1]), int(w8[k, 2]), int(w8[k, 3]), int(F[k]), lay, 0, 0))
            start = len(indices)
            indices.extend((a["T"].astype(np.int64) + base).ravel().tolist())
            rr.append((start, len(indices) - start))
        ranges.append(rr)
    return v_start, len(vertices) - v_start, bytes(wind), ranges


def layer_rows():
    """RGBA rows (256 wide) of every layer, in LAYERS order."""
    return b"".join(vtex.layer(n).tobytes() for n in vtex.LAYERS)


# ---------------------------------------------------------------------------------------
# Grass terrain

def grass_materials(extract_dir, track, mats, used, log=print):
    """(texBase, texSize) of grass materials: feat/photoreal-textures' class sidecar when it is
    there, else a colour test on the original texels (green, moderately saturated)."""
    side = os.path.join(os.path.dirname(os.path.abspath(extract_dir)), "agent_textures", "packs",
                        track + "_hd_materials.json")
    from_side = None
    if os.path.exists(side):
        d = json.load(open(side))
        from_side = {(m["base"], m["size"]) for m in d.get("materials", [])
                     if m.get("class") == "grass" and m.get("usage", {}).get("floor", 0) >= 0.5}
    own = set()
    mlb = np.frombuffer(mats.mlb, np.uint8)
    pal = np.array(mats.pal, np.float32).reshape(-1, 3) / 255.0
    for base, size in used:
        w, h = (size & 0xFFFF) + 1, (size >> 16) + 1
        v, u = np.mgrid[0:h:2, 0:w:2]
        addr = np.minimum(base + v * 256 + u, len(mlb) - 1)
        rgb = pal[mlb[addr]].reshape(-1, 3)
        r, g, b = rgb.mean(axis=0)
        mx, mn = rgb.max(axis=1), rgb.min(axis=1)
        sat = float(np.mean((mx - mn) / np.maximum(mx, 1e-3)))
        greenish = float(np.mean((rgb[:, 1] > rgb[:, 0] * 1.05) & (rgb[:, 1] > rgb[:, 2] * 1.1)))
        if g > r * 1.06 and g > b * 1.15 and sat > 0.18 and 0.12 < g < 0.8 and greenish > 0.6:
            own.add((base, size))
    if from_side is not None:
        agree = len(own & from_side)
        log("  grass materials: %d from %s (own colour test: %d, %d in common)" % (
            len(from_side), os.path.basename(side), len(own), agree))
        return from_side, own
    log("  grass materials: %d by colour test (no photoreal class sidecar)" % len(own))
    return own, own


def grass_triangles(vertices, indices, start, end, grass_mats):
    """Triangles of the index range [start, end) on grass materials, facing up."""
    out = []
    for k in range(start, end - 2, 3):
        v = vertices[indices[k]]
        if (v[4] & 0xFF) != 5 or (v[5], v[6]) not in grass_mats:
            continue
        n = v[1]
        if abs(n[1]) < 0.55:
            continue
        out.append(k // 3)
    return out


def triangle_area(vertices, indices, tri):
    a, b, c = (np.array(vertices[indices[3 * tri + j]][0]) for j in range(3))
    return 0.5 * float(np.linalg.norm(np.cross(b - a, c - a)))


def chunk(layer_base, v_start, v_count, wind, veg, ranges, classic, grass, wind_default=(0.8, 0.6, 0.35, 0.5)):
    out = bytearray(b"VEG1" + struct.pack("<I", 1))
    out += struct.pack("<2I", len(layer_base), LAYER_SIZE)
    out += struct.pack("<%dI" % len(layer_base), *layer_base)
    out += struct.pack("<2I", v_start, v_count)
    out += struct.pack("<I", len(veg["protos"]))
    for pr, rr in zip(veg["protos"], ranges):
        out += struct.pack("<5I5f", KIND_ID[pr.kind], rr[0][0], rr[0][1], rr[1][0], rr[1][1],
                           *(float(c) for c in pr.centre), pr.radius, pr.height)
    out += struct.pack("<I", len(veg["instances"]))
    for it in veg["instances"]:
        t8 = np.clip(np.round(it["tint"] * 255), 0, 255).astype(int)
        tint = int(t8[0]) | (int(t8[1]) << 8) | (int(t8[2]) << 16) | (int(round(it["phase"] * 255)) << 24)
        out += struct.pack("<6f2I", *it["pos"], it["cos"], it["sin"], it["scale"], it["proto"], tint)
    out += wind
    out += struct.pack("<2I", *classic)
    out += struct.pack("<I", len(grass))
    if grass:
        out += struct.pack("<%dI" % len(grass), *grass)
    d = np.array(wind_default[:2], float)
    d /= np.linalg.norm(d)
    out += struct.pack("<4f", float(d[0]), float(d[1]), wind_default[2], wind_default[3])
    return bytes(out)


# ---------------------------------------------------------------------------------------
# Statistics and sheets

def stats(veg, classic_tris, track_tris):
    protos = veg["protos"]
    inst = veg["instances"]
    uniq0 = sum(len(p.lods[0]["T"]) for p in protos)
    uniq1 = sum(len(p.lods[1]["T"]) for p in protos)
    inst0 = sum(len(protos[i["proto"]].lods[0]["T"]) for i in inst)
    inst1 = sum(len(protos[i["proto"]].lods[1]["T"]) for i in inst)
    per_kind = {}
    for i in inst:
        k = protos[i["proto"]].kind
        e = per_kind.setdefault(k, [0, 0, 0])
        e[0] += 1
        e[1] += len(protos[i["proto"]].lods[0]["T"])
        e[2] += len(protos[i["proto"]].lods[1]["T"])
    return {"prototypes": len(protos), "placements": len(inst), "unique_lod0": uniq0, "unique_lod1": uniq1,
            "instanced_lod0": inst0, "instanced_lod1": inst1, "classic_tris": classic_tris,
            "track_tris_without_plants": track_tris, "per_kind": per_kind}


def frame_counts(veg, path, lod0_dist=None, fov_y=math.radians(62), aspect=2.4, step=25.0, eye_height=2.6):
    """Triangles drawn per frame along the racing line (chase camera 9 m behind, looking
    ahead), with the engine's culling (bounding sphere vs frustum) and LOD rule."""
    protos = veg["protos"]
    inst = veg["instances"]
    if not inst or not path:
        return None
    pos = np.array([i["pos"] for i in inst])
    sc = np.array([i["scale"] for i in inst])
    cen = []
    rad = []
    t0 = np.array([len(protos[i["proto"]].lods[0]["T"]) for i in inst])
    t1 = np.array([len(protos[i["proto"]].lods[1]["T"]) for i in inst])
    for i in inst:
        pr = protos[i["proto"]]
        c = pr.centre * i["scale"]
        x = c[0] * i["cos"] - c[2] * i["sin"]
        z = c[0] * i["sin"] + c[2] * i["cos"]
        cen.append(np.array(i["pos"]) + np.array([x, c[1], z]))
        rad.append(pr.radius * i["scale"])
    cen, rad = np.array(cen), np.array(rad)
    lod_d = np.array([lod_distance(protos[i["proto"]].radius * i["scale"]) for i in inst])
    P = np.array([p[:3] for p in path])
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    acc = np.concatenate([[0], np.cumsum(seg)])
    totals, lod0n, drawn = [], [], []
    tan_y = math.tan(fov_y / 2)
    tan_x = tan_y * aspect
    s = 0.0
    while s < acc[-1]:
        k = int(np.searchsorted(acc, s))
        k = min(k, len(P) - 1)
        kb = int(np.searchsorted(acc, max(s - 9.0, 0)))
        ka = int(np.searchsorted(acc, min(s + 6.0, acc[-1])))
        eye = P[min(kb, len(P) - 1)] + np.array([0, eye_height, 0])
        target = P[min(ka, len(P) - 1)] + np.array([0, 1.0, 0])
        fwd = target - eye
        fwd /= np.linalg.norm(fwd) or 1
        right = np.cross([0, 1, 0], fwd)
        right /= np.linalg.norm(right) or 1
        up = np.cross(fwd, right)
        d = cen - eye
        z = d @ fwd
        x = d @ right
        y = d @ up
        r = rad
        vis = (z > -r) & (np.abs(x) - r * 1.2 < z * tan_x) & (np.abs(y) - r * 1.2 < z * tan_y) & (z < 2500)
        dist = np.linalg.norm(d, axis=1)
        near = vis & (dist < lod_d)
        band = vis & (dist >= lod_d) & (dist < lod_d + 12.0)
        far = vis & (dist >= lod_d)
        tris = t0[near].sum() + t0[band].sum() + t1[far].sum()
        totals.append(int(tris))
        lod0n.append(int(near.sum() + band.sum()))
        drawn.append(int(vis.sum()))
        s += step
    return {"mean": float(np.mean(totals)), "max": int(np.max(totals)), "lod0_mean": float(np.mean(lod0n)),
            "lod0_max": int(np.max(lod0n)), "visible_mean": float(np.mean(drawn)), "samples": len(totals)}


def lod_distance(radius):
    """LOD0 -> LOD1 switch distance (metres) by bounding radius; keep in sync with the engine
    (src/RendererVegetation.cpp, LodDistance)."""
    return float(np.clip(45.0 + 3.0 * radius, 55.0, 110.0))


def mesh_checks(veg):
    """NaN, normals, uv ranges, triangle indices, bounds against the sprites."""
    problems = []
    for pr in veg["protos"]:
        sp = veg["sprites"][pr.obj]
        for l, a in enumerate(pr.lods):
            tag = "%s v%d lod%d" % (pr.name, pr.variant, l)
            for k in ("P", "N", "UV", "C", "W"):
                if not np.isfinite(a[k]).all():
                    problems.append("%s: non-finite %s" % (tag, k))
            nl = np.linalg.norm(a["N"], axis=1)
            if (np.abs(nl - 1) > 0.02).any():
                problems.append("%s: %d normals not unit" % (tag, int((np.abs(nl - 1) > 0.02).sum())))
            leaf = np.array([vtex.LAYERS[x] not in vtex.OPAQUE for x in a["L"]])
            uv = a["UV"][leaf]
            if len(uv) and (uv.min() < -1e-3 or uv.max() > 256.001):
                problems.append("%s: leaf uv outside the layer (%.1f..%.1f)" % (tag, uv.min(), uv.max()))
            if a["T"].min() < 0 or a["T"].max() >= len(a["P"]):
                problems.append("%s: index out of range" % tag)
            P = a["P"]
            area = np.linalg.norm(np.cross(P[a["T"][:, 1]] - P[a["T"][:, 0]], P[a["T"][:, 2]] - P[a["T"][:, 0]]), axis=1)
            if (area < 1e-10).sum() > 0.01 * len(area):
                problems.append("%s: %d degenerate triangles" % (tag, int((area < 1e-10).sum())))
        P = pr.lods[0]["P"]
        h = P[:, 1].max() - P[:, 1].min()
        if pr.kind != "strip" and abs(h - sp.height) > 0.25 * sp.height:
            problems.append("%s: height %.1f m vs sprite %.1f m" % (pr.name, h, sp.height))
        s = P @ sp.h
        width = s.max() - s.min()
        sw = sp.W * sp.res_m
        if not (0.5 * sw <= width <= 1.6 * sw):
            problems.append("%s v%d: width %.1f m vs sprite %.1f m" % (pr.name, pr.variant, width, sw))
    return problems


def export(objects, inst, mats, track, extract_dir, gfx, mlb, vertices, indices, track_start, classic, paths,
           out_path, log=print, detail=None):
    """Everything export_track.py needs: grows the vegetation, appends it to the buffers, finds
    the grass terrain, writes <out>_veg_stats.json. Returns (VEG1 chunk, atlas layer rows)."""
    veg = build(objects, inst, mats, track, log)
    if not veg["protos"]:
        return b"", b""
    # Layers go below the sky panorama (512 rows when the .BCK loads, as export_track.load_sky).
    sky_rows = 0
    try:
        from PIL import Image
        Image.open(os.path.join(gfx, track + ".BCK")).convert("RGBA")
        sky_rows = 512
    except OSError:
        pass
    layer_row0 = (len(mlb) + 255) // 256 + sky_rows
    layer_base = [(layer_row0 + k * LAYER_SIZE) * 256 for k in range(len(vtex.LAYERS))]
    if layer_row0 + LAYER_SIZE * len(vtex.LAYERS) > 16384:
        log("  vegetation: atlas would exceed 16384 rows, skipped")
        return b"", b""
    v_start, v_count, wind, ranges = emit(veg, vertices, indices, layer_base)
    used = {(v[5], v[6]) for v in vertices[:v_start] if (v[4] & 0xFF) == 5}
    gmats, own = grass_materials(extract_dir, track, mats, used, log)
    grass = grass_triangles(vertices, indices, track_start, classic[0], gmats)
    area = sum(triangle_area(vertices, indices, t) for t in grass)
    log("  grass terrain: %d triangles, %.0f m2" % (len(grass), area))
    if detail:
        detail.plants = {item["source"]: slot for slot, item in enumerate(veg["instances"])}
    chunk_bytes = chunk(layer_base, v_start, v_count, wind, veg, ranges, classic, grass)
    st = stats(veg, classic[1] // 3, (classic[0] - track_start) // 3)
    st["grass_triangles"] = len(grass)
    st["grass_area_m2"] = area
    st["grass_materials"] = sorted([list(m) for m in gmats])
    st["grass_materials_own_test"] = sorted([list(m) for m in own])
    st["frame"] = frame_counts(veg, paths[0]) if paths else None
    st["mesh_problems"] = mesh_checks(veg)
    st["prototypes_detail"] = [{"name": p.name, "obj": p.obj, "variant": p.variant, "kind": p.kind,
                                "lod0": int(len(p.lods[0]["T"])), "lod1": int(len(p.lods[1]["T"])),
                                "radius": p.radius, "height": p.height} for p in veg["protos"]]
    log("  vegetation: %d prototypes, %d placements; unique LOD0 %d / LOD1 %d tris; instanced LOD0 %d, "
        "LOD1 %d; classic plants %d tris" % (st["prototypes"], st["placements"], st["unique_lod0"],
                                             st["unique_lod1"], st["instanced_lod0"], st["instanced_lod1"],
                                             st["classic_tris"]))
    if st["frame"]:
        log("  per frame along the racing line: %.0f tris mean, %d max; LOD0 plants %.1f mean, %d max" % (
            st["frame"]["mean"], st["frame"]["max"], st["frame"]["lod0_mean"], st["frame"]["lod0_max"]))
    for pr in st["mesh_problems"][:20]:
        log("  mesh check: " + pr)
    with open(os.path.splitext(out_path)[0] + "_veg_stats.json", "w") as jf:
        json.dump(st, jf, indent=1, default=float)
    return chunk_bytes, layer_rows()
