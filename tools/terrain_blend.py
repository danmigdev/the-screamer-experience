r"""Soft transitions between ground materials (asphalt -> sand, grass -> dirt, snow -> anything):
finds where ground faces of different classes meet, measures every ground vertex's distance to
the nearest boundary per neighbouring class, refines the ground triangles near the boundaries and
writes per-vertex blend data plus a layer table (BLND chunk) into the .scrm. The engine blends the
two materials in the scene shader (shaders/Scene.hlsl, TerrainBlend) with a noise- and
height-modulated mask.

    python tools\terrain_blend.py apply IN.scrm OUT.scrm [--hd-json J] [--track MAPn] [--mlb FILE]
        [--no-subdivide] [--classify] [--report R.json]   (OUT may be IN: rewritten in place;
        --classify: classes from tools/hd_materials.py even when an HD sidecar is there; --mlb:
        the track's .MLB, which names the materials that take the remaster's own class)
    python tools\terrain_blend.py report X.scrm  the BLND table and the blended vertices
    python tools\terrain_blend.py check ORIG.scrm BLENDED.scrm  mesh and data checks
    export_track.py runs apply() on every export (--no-terrain-blend leaves it out).

Ground classes (CLASSES): every opaque textured material on floors gets one from its HD class
(tools/hd_materials.py, the same classification and design classes as the HD packs; or the
<track>_hd_materials.json next to the track) refined by its colours: asphalt (road paint too),
concrete, grass, dirt, sand, gravel, rock, snow, mud; everything else is "none" and never blends.
Classes blend by group (GROUPS: road, grass, soil, rock, snow), and two materials of one soil or
grass group blend too (SELF: the ground fill's mosaic of textures).

Boundaries: the ground near another group is sampled every SAMPLE_STEP m; a sample is visible
unless another opaque upward face lies 3 cm .. 3 m above it (the ground fill under the road,
terrain under a road piece); the visible samples of each group (and of each material of a SELF
group) go into a KD-tree in (x, 3 y, z) (height differences count triple: a bank or a bridge is
not a boundary). A ground vertex's distance to a group is its distance to the nearest visible
sample of it.

Blend profile per pair (GPAIRS): one group covers the other (sand over asphalt, grass over a road
edge, snow over everything); at the boundary both sides show the cover share c_edge; it falls off
over w_base metres into the covered side and rises to 1 over w_cover metres into the cover side.
Per vertex: s = share of the neighbouring material (0..1). On the road side of a dust pair the
share is reduced on the cars' paths (racing lines +- ~2.5 m): the cars clear the dust.

Vertex encoding (ground faces of a blended triangle; nothing else changes):
    pattern material tag bits 29..31 equal 4 (PATTERN_BLEND); tags 6/7 remain car materials.
        HD material indices retain their 13-bit allocation in bits 16..28.
    colour R = s * 255 (interpolated), G = layer (1..255, the same on the three vertices of a
        triangle), B = 0, A unchanged (254 = ground fill, 255 otherwise)
    Textured opaque faces never read their vertex colour (Scene.hlsl, the CPU's ground colours
    sample the atlas), so the palette colour that was there is not needed.

BLND chunk (after VEG1 / SURF; little endian):
    char magic[4] "BLND", u32 version (1), u32 chunkBytes (whole chunk), u32 layerCount, u32 0
    layer[layerCount], 48 bytes (layer k = colour G value k + 1):
        u32 nbrTexBase, nbrTexSize   the neighbouring material (the one sampled with planar uvs)
        u32 ownTexBase, ownTexSize   the face's own material
        u8 style (STYLES), u8 flags (FLAG_*), u8 ownClass, u8 nbrClass (CLASSES)
        u8 nbrMean[3], u8 edgeShare (c_edge * 255), u8 ownMean[3], u8 0   (sRGB means of the texels)
        f32 tileU, tileV   metres per (ub - ua) / (vb - va) of the neighbour's planar mapping
        f32 phaseX, phaseZ world position of u = ua / v = va
        u8 ua, ub, va, vb  interior uv range (0..255 units, 255 = 256): borders trimmed
    planar uv of the neighbour at world (x, z): u = ua + (ub - ua) * wrap((x - phaseX) / tileU),
    v = va + (vb - va) * wrap((z - phaseZ) / tileV); wrap = frac (FLAG_STRAIGHT: the ground
    fill's own tiling, so the blend meets fill faces without a seam) or a mirrored repeat.

Refinement (Refiner): ground triangles near a boundary are bisected on their longest edge
(conforming: an edge is split in every triangle that has it, matched by position; the longest edge
of a triangle with a marked edge is marked too) where the share differs from the linear
interpolation by more than 0.08 at an edge midpoint or the centroid (0.036 on the road side of worn
and snow bands), edges down to 0.5 m. Ground triangles first get their own vertex records per
material (exporters that share corners between materials). New vertices go right after the track
part's own vertices, new triangles just before the classic plant range at the end of the track
part; parts, VEG1 (vertex range, prototype and classic ranges, grass triangles) and SURF are
re-aligned.
"""

import json
import math
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import surfaces

try:
    from scipy.spatial import cKDTree
except ImportError:  # the blend needs scipy (as tools/trees.py and tools/street_lamps.py do)
    cKDTree = None

VERSION = 1
PATTERN_TAG_MASK = 0xE0000000
PATTERN_BLEND = 4 << 29
PATTERN_SHADE = 0x4000
PATTERN_GLASS = 0x8000
GROUND_FILL_ALPHA = 254

CLASSES = ["none", "asphalt", "concrete", "grass", "dirt", "sand", "gravel", "rock", "snow", "mud"]
CID = {k: i for i, k in enumerate(CLASSES)}

STYLES = ["none", "dust", "worn", "patchy", "snow"]
SID = {k: i for i, k in enumerate(STYLES)}
FLAG_NBR_COVER = 1   # the neighbouring material is the cover (else the face's own)
FLAG_STRAIGHT = 2    # straight repeat matched to the ground fill's tiling (else mirrored repeat)

# Classes blend by group: a road's neighbour is "soil" whether the sand there is one material or
# another, so the share field never jumps where the terrain changes texture.
GROUPS = ["none", "road", "grass", "soil", "rock", "snow"]
GID = {k: i for i, k in enumerate(GROUPS)}
GROUP_OF = np.array([GID[g] for g in ("none", "road", "road", "grass", "soil", "soil", "soil", "rock", "snow", "soil")])

# (covered group, cover group) -> (style, c_edge, w_base m, w_cover m). c_edge: cover share at the
# boundary; w_base: how far the cover reaches into the covered side; w_cover: how far into the cover
# side the covered material still shows.
_GPAIRS = [
    ("road", "soil", "dust", 0.70, 9.0, 1.6),     # asphalt into desert, dirt, gravel: 4-12 m of dust
    ("road", "grass", "worn", 0.45, 1.6, 2.8),    # worn road edge, bare earth, then grass
    ("road", "rock", "patchy", 0.5, 0.8, 0.8),
    ("road", "snow", "snow", 0.6, 2.0, 2.5),
    ("grass", "soil", "patchy", 0.5, 2.0, 2.0),   # grass into dirt / sand / gravel: 1-3 m, patchy
    ("rock", "grass", "patchy", 0.5, 1.2, 1.2),
    ("rock", "soil", "patchy", 0.5, 1.8, 1.2),    # sand settling at the foot of rock
    ("grass", "snow", "snow", 0.5, 1.5, 2.5),
    ("soil", "snow", "snow", 0.5, 1.5, 2.5),
    ("rock", "snow", "snow", 0.5, 1.5, 2.5),
]
GPAIRS = {(GID[b_], GID[c_]): (SID[st_], ce_, wb_, wc_) for b_, c_, st_, ce_, wb_, wc_ in _GPAIRS}
# Between two materials of one group (the ground fill's mosaic of desert textures, two grasses):
# (style, c_edge, width each side); the material with the larger key is the cover.
SELF = {GID["soil"]: (SID["patchy"], 0.5, 2.0), GID["grass"]: (SID["patchy"], 0.5, 1.5)}
# Away from the road the same-group blend widens (its edges are seen from afar; a narrow one would
# need fine triangles over every metre of the fill's mosaic): w x (1 .. SELF_FAR) from SELF_NEAR m
# to SELF_NEAR + SELF_RAMP m from the racing lines.
SELF_NEAR, SELF_RAMP, SELF_FAR = 30.0, 120.0, 4.0
NCOL = len(GROUPS) + 1   # share columns: one per group, the last for another material of the own group
SELF_COL = len(GROUPS)


def pair_of(own, nbr):
    """(style, own is the cover, c_edge, own-side width) of a boundary seen from a face of group
    own towards group nbr, or None."""
    if (own, nbr) in GPAIRS:
        st, ce, wb, wc = GPAIRS[(own, nbr)]
        return st, False, ce, wb
    if (nbr, own) in GPAIRS:
        st, ce, wb, wc = GPAIRS[(nbr, own)]
        return st, True, ce, wc
    return None


def neighbour_share(d, own_is_cover, ce, w, style):
    """Share of the neighbouring material at distance d (m) from the boundary on this side."""
    x = np.clip(d / w, 0.0, 1.0)
    if own_is_cover:
        f = 1.0 - x * x * (3.0 - 2.0 * x)            # the covered material fades under the cover
        return (1.0 - ce) * f
    if style == SID["dust"]:
        f = (1.0 - x) ** 1.7                        # dust thick at the edge, a thin film further in
    else:
        f = 1.0 - x * x * (3.0 - 2.0 * x)
    return ce * f


SAMPLE_STEP = 0.3     # m between boundary samples
COVER_MIN, COVER_MAX = 0.03, 3.0  # m above a sample: an opaque upward face there hides it
Y_SCALE = 3.0         # height differences count triple in the distances
CELL = 6.0            # m: coarse cells for the active region
COVER_CELL = 3.0      # m: buckets of the visibility test
MAX_ROUNDS = 14
MAX_TRI_EXTENT = 250.0  # m: bigger triangles (the fill's far ring) neither blend nor sample
TRAFFIC_WIDTH = 2.4   # m: the cars' paths around the racing lines (gaussian half width)
TRAFFIC_CLEAR = 0.6   # share of the dust the cars clear on their paths


# ----------------------------------------------------------------------------------------------
# File access (format v5, export_track.py), trailing chunks VEG1 / SURF / BLND

HEADER = 60


def is_blended(pattern):
    return (np.asarray(pattern, dtype=np.uint32) & np.uint32(PATTERN_TAG_MASK)) == PATTERN_BLEND


def clear_blend_tags(vertices):
    selected = is_blended(vertices["pattern"])
    vertices["pattern"][selected] &= ~np.uint32(PATTERN_TAG_MASK)


def _validate_surface_range(chunks, start, count):
    for tag, data in chunks:
        if tag == b"SURF":
            sd, _ = surfaces.decode(data)
            if sd.track_start != start or sd.track_tris * 3 != count:
                raise ValueError("SURF track range does not match the track part")


class Track:
    def __init__(self, path):
        with open(path, "rb") as f:
            data = f.read()
        surfaces._require(0, HEADER, len(data))
        if data[:4] != b"SCRM" or struct.unpack_from("<I", data, 4)[0] != 5:
            raise ValueError("%s: not a .scrm v5 file" % path)
        self.head = bytearray(data[:HEADER])
        nv, ni, nparts, aw, ah, npaths = struct.unpack_from("<6I", data, 8)
        self.atlas_w, self.atlas_h = aw, ah
        p = HEADER
        self.parts = []
        surfaces._require(p, 64 * nparts + nv * 48 + ni * 4 + aw * ah * 4, len(data))
        for _ in range(nparts):
            name = data[p:p + 32]
            start, count, kind, owner = struct.unpack_from("<4I", data, p + 32)
            rest = data[p + 48:p + 64]
            self.parts.append([name, start, count, kind, owner, rest])
            p += 64
        import scrm_io
        self.vertices = np.frombuffer(data, scrm_io.VERTEX_DTYPE, nv, p).copy()
        p += nv * 48
        self.indices = np.frombuffer(data, np.uint32, ni, p).copy()
        p += ni * 4
        self.atlas = np.frombuffer(data, np.uint8, aw * ah * 4, p).reshape(-1, 4)
        self.atlas_bytes = data[p:p + aw * ah * 4]
        p += aw * ah * 4
        q = p
        self.paths = []
        for _ in range(npaths):
            surfaces._require(q, 4, len(data))
            n = struct.unpack_from("<I", data, q)[0]
            surfaces._require(q + 4, n * 16, len(data))
            self.paths.append(np.frombuffer(data, np.float32, n * 4, q + 4).reshape(n, 4).copy())
            q += 4 + n * 16
        self.paths_bytes = data[p:q]
        self.chunks = split_chunks(data[q:])
        part = self.parts[self.track_part()]
        start, count = part[1:3]
        if count % 3 or start > ni or count > ni - start or np.any(self.indices >= nv):
            raise ValueError("invalid track geometry bounds")
        _validate_surface_range(self.chunks, start, count)

    def track_part(self):
        for k, part in enumerate(self.parts):
            if part[3] == 0:
                return k
        raise ValueError("no track part")

    def chunk(self, tag):
        for t, b in self.chunks:
            if t == tag:
                return b
        return None

    def save(self, path):
        chunks = split_chunks(b"".join(b for _, b in self.chunks))
        part = self.parts[self.track_part()]
        _validate_surface_range(chunks, part[1], part[2])
        head = bytearray(self.head)
        struct.pack_into("<2I", head, 8, len(self.vertices), len(self.indices))
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(head)
            for name, start, count, kind, owner, rest in self.parts:
                f.write(name + struct.pack("<4I", start, count, kind, owner) + rest)
            f.write(np.ascontiguousarray(self.vertices).tobytes())
            f.write(np.ascontiguousarray(self.indices, np.uint32).tobytes())
            f.write(self.atlas_bytes)
            f.write(self.paths_bytes)
            for _tag, b in self.chunks:
                f.write(b)
        os.replace(tmp, path)


def veg1_size(b, p=0):
    """Bytes of the VEG1 chunk starting at b[p] (it has no size field: tools/veg_export.py)."""
    return surfaces.veg1_size(b, p)


def split_chunks(b):
    return [(tag.encode("ascii"), bytes(b[p:p + n])) for tag, p, n in surfaces.walk_chunks(b, 0)]


def veg1_classic(b):
    """(classicStart, classicCount) of a VEG1 chunk."""
    q = 8
    nl = struct.unpack_from("<I", b, q)[0]
    q += 8 + 4 * nl
    _vs, vc, npro = struct.unpack_from("<3I", b, q)
    q += 12 + 40 * npro
    ninst = struct.unpack_from("<I", b, q)[0]
    q += 4 + 32 * ninst + 8 * vc
    return struct.unpack_from("<2I", b, q)


def veg1_remap(b, ins, delta, grass_children, vins=0, vshift=0):
    """VEG1 with index ranges at or after index `ins` moved by delta, grass triangle numbers at
    or after ins / 3 moved by delta / 3, the refined grass triangles' new children added
    (grass_children: {old triangle number: [new triangle numbers]}) and its vertex range moved by
    vshift when it starts at or after vertex vins."""
    b = bytearray(b)
    q = 8
    nl = struct.unpack_from("<I", b, q)[0]
    q += 8 + 4 * nl
    vs, vc, npro = struct.unpack_from("<3I", b, q)
    if vs >= vins:
        struct.pack_into("<I", b, q, vs + vshift)
    q += 12
    for _ in range(npro):
        s0, c0, s1, c1 = struct.unpack_from("<4I", b, q + 4)
        s0 += delta if s0 >= ins else 0
        s1 += delta if s1 >= ins else 0
        struct.pack_into("<4I", b, q + 4, s0, c0, s1, c1)
        q += 40
    ninst = struct.unpack_from("<I", b, q)[0]
    q += 4 + 32 * ninst + 8 * vc
    cs, cc = struct.unpack_from("<2I", b, q)
    struct.pack_into("<2I", b, q, cs + (delta if cs >= ins else 0), cc)
    q += 8
    ng = struct.unpack_from("<I", b, q)[0]
    grass = np.frombuffer(bytes(b[q + 4:q + 4 + 4 * ng]), np.uint32).astype(np.int64)
    tail = bytes(b[q + 4 + 4 * ng:])
    t_ins = ins // 3
    extra = [c for g in grass.tolist() for c in grass_children.get(g, ())]
    grass = np.where(grass >= t_ins, grass + delta // 3, grass)
    grass = np.concatenate([grass, np.array(extra, np.int64)]).astype(np.uint32)
    return bytes(b[:q]) + struct.pack("<I", len(grass)) + grass.tobytes() + tail


def surf_remap(b, track_start, ins, parents_rel):
    """physics-data's SURF chunk re-aligned: the per-face ids of the new triangles (inserted at
    index ins) are their parents' (parents_rel: parent face number within the track part)."""
    sd, size = surfaces.decode(b)
    if size != len(b) or sd.track_start != track_start:
        raise ValueError("SURF track range mismatch during terrain refinement")
    parents = np.asarray(parents_rel)
    if parents.ndim != 1 or (parents.size and (parents.dtype.kind not in "ui" or
            np.any(parents < 0) or np.any(parents >= sd.track_tris))):
        raise ValueError("invalid SURF refinement parents")
    if len(parents) > surfaces.MAX_FACES - sd.track_tris:
        raise ValueError("SURF face limit exceeded during terrain refinement")
    if ins < track_start or (ins - track_start) % 3 or ins > track_start + sd.track_tris * 3:
        raise ValueError("invalid SURF refinement insertion")
    at = (ins - track_start) // 3
    ids = sd.face_ids
    sd.face_ids = np.concatenate([ids[:at], ids[parents.astype(np.int64)], ids[at:]])
    sd.track_tris = len(sd.face_ids)
    return surfaces.encode(sd)


# ----------------------------------------------------------------------------------------------
# Materials: ground class, colours, planar mapping

def _hsv(rgb):
    mx, mn = rgb.max(-1), rgb.min(-1)
    d = mx - mn
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    dd = np.maximum(d, 1e-6)
    h = np.where(mx == r, ((g - b) / dd) % 6.0, np.where(mx == g, (b - r) / dd + 2.0, (r - g) / dd + 4.0)) * 60.0
    return np.where(d > 1e-6, h, 0.0), s, mx


def texels(atlas, base, size):
    w, h = (size & 0xFFFF) + 1, (size >> 16) + 1
    a = base + np.arange(h)[:, None] * 256 + np.arange(w)[None, :]
    a = np.clip(a, 0, len(atlas) - 1)
    return atlas[a]  # (h, w, 4)


def colour_stats(atlas, base, size):
    t = texels(atlas, base, size)
    rgb = t[..., :3].reshape(-1, 3).astype(np.float64) / 255.0
    ok = t[..., 3].reshape(-1) > 0
    rgb = rgb[ok] if ok.any() else rgb
    h, s, v = _hsv(rgb)
    mean = rgb.mean(0)
    mh, ms, mv = _hsv(mean[None])
    snow = (v > 0.7) & (s < 0.13) & (rgb[:, 2] >= rgb[:, 0] - 0.02)
    lum = (t[..., :3].astype(np.float64) @ np.array([0.3, 0.59, 0.11])) / 255.0
    hh, ww = lum.shape
    inner = lum[hh // 4:3 * hh // 4, ww // 4:3 * ww // 4]
    ring = (lum.sum() - inner.sum()) / max(lum.size - inner.size, 1)
    green = (h > 62) & (h < 170) & (s > 0.2) & (v > 0.12)
    return dict(mean=mean, h=float(mh[0]), s=float(ms[0]), v=float(mv[0]), snow=float(snow.mean()),
                green=float(green.mean()), std=float(rgb.std(0).mean()),
                vignette=float(inner.mean() / max(ring, 1e-3)) if inner.size else 1.0)


def ground_class(hd_class, st):
    """CLASSES id of a floor material from its HD class and colour statistics (st["tpm"]: its
    texels per metre on the track)."""
    if hd_class == "marking":
        return CID["asphalt"]
    if hd_class in ("sign", "car", "sky/reflection", "facade", "foliage", "metal", "wood"):
        return CID["none"]
    # Snow (Rally's snowfields are "asphalt" to the HD classes: smooth and bright).
    if st["snow"] > 0.6 and (hd_class not in ("concrete", "asphalt") or st["mean"][2] > st["mean"][0] + 0.01):
        return CID["snow"]
    if hd_class == "asphalt":
        return CID["asphalt"]
    if hd_class == "concrete":
        return CID["concrete"]
    if hd_class == "grass" or st["green"] > 0.4:
        return CID["grass"]
    h, s, v = st["h"], st["s"], st["v"]
    if hd_class in ("dirt", "other") and st.get("tpm", 0.0) > 15.0 and st.get("vignette", 1.0) < 0.7:
        return CID["asphalt"]  # a road texture with a painted shadow (road texel density, dark centre)
    if hd_class == "brick/stone":
        return CID["rock"] if s > 0.12 and v < 0.62 else CID["concrete"]
    if hd_class in ("dirt", "other"):
        if s < 0.12 and 0.22 < v < 0.72:
            return CID["gravel"]
        if 10.0 <= h <= 50.0 and v >= 0.5 and s >= 0.25:
            return CID["sand"]
        if v < 0.2:
            return CID["mud"]
        if 10.0 <= h <= 60.0 or s < 0.25:
            return CID["dirt"]
    return CID["none"]


def hd_classes(path, track, hd_json=None, keys=None, sidecar=True, mlb=None):
    """{(texBase, texSize): HD class name} from the HD sidecar (hd_json, or <stem>_hd_materials.json
    next to the track) or, without one, from tools/hd_materials.py's classification of the floor
    materials (the same features, usage and design classes, by index in mlb, the track's .MLB, as
    tools/hd_textures.py)."""
    stem = os.path.splitext(path)[0]
    for j in ((hd_json, stem + "_hd_materials.json") if sidecar else ()):
        if j and os.path.exists(j):
            m = json.load(open(j))
            return {(int(x["base"]), int(x["size"])): x["class"] for x in m["materials"]}, "sidecar " + os.path.basename(j)
    import hd_materials as hm
    import hd_textures as ht
    mats, atlas, usage, _frames = ht.load_scrm(path)
    fixes = hm.design_classes(track, mlb)
    out = {}
    for k, alpha in mats.items():
        u = usage.get(k)
        if u is None or alpha or u["floor"] < 0.4 or (keys is not None and k not in keys):
            continue
        out[k] = hm.CLASS_NAMES[hm.Material(k, ht.cut(atlas, *k), alpha, u, fixes.get(k)).cls]
    return out, "hd_materials (%d floor materials)" % len(out)


def interior(atlas, base, size):
    """uv range without the texture's borders (kerbs, dark edges), as tools/ground_fill.py."""
    img = texels(atlas, base, size)[..., :3].astype(np.float64)
    h, w = img.shape[:2]
    med = np.median(img.reshape(-1, 3), 0)
    spread = np.median(np.abs(img.reshape(-1, 3) - med).sum(1)) + 8.0

    def trim(profile):
        n = len(profile)
        bad = profile > 1.6 * spread
        lo, hi = 0, n
        while lo < n // 4 and bad[lo]:
            lo += 1
        while hi > n - n // 4 and bad[hi - 1]:
            hi -= 1
        return (lo + 1 if lo else 0), (hi - 1 if hi < n else n)
    u0, u1 = trim(np.abs(img.mean(0) - med).sum(1))
    v0, v1 = trim(np.abs(img.mean(1) - med).sum(1))
    return u0 * 256.0 / w, u1 * 256.0 / w, v0 * 256.0 / h, v1 * 256.0 / h


def planar_mapping(V, T, sel_tris, fill_tris, atlas, base, size):
    """(flags, tileU, tileV, phaseX, phaseZ, ua, ub, va, vb) of a neighbouring material: the ground
    fill's own tiling when most of its faces near the boundaries are fill (u along x, v along z),
    otherwise its median texel size with a mirrored repeat of the trimmed texture."""
    P = V["pos"][T[sel_tris]].astype(np.float64)
    UV = V["uv"][T[sel_tris]].astype(np.float64)
    wa = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    e1, e2 = UV[:, 1] - UV[:, 0], UV[:, 2] - UV[:, 0]
    uva = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
    ok = (uva > 1.0) & (wa > 1e-4)
    tile = float(np.median(np.sqrt(wa[ok] / (uva[ok] / 65536.0)))) if ok.any() else 8.0
    if len(fill_tris) >= max(4, 0.5 * len(sel_tris)):
        # Affine uv per fill triangle: u = a x + b z + c.
        P = V["pos"][T[fill_tris]].astype(np.float64)
        UV = V["uv"][T[fill_tris]].astype(np.float64)
        dx1, dz1 = P[:, 1, 0] - P[:, 0, 0], P[:, 1, 2] - P[:, 0, 2]
        dx2, dz2 = P[:, 2, 0] - P[:, 0, 0], P[:, 2, 2] - P[:, 0, 2]
        det = dx1 * dz2 - dx2 * dz1
        good = np.abs(det) > 1e-6
        du1, du2 = UV[:, 1, 0] - UV[:, 0, 0], UV[:, 2, 0] - UV[:, 0, 0]
        dv1, dv2 = UV[:, 1, 1] - UV[:, 0, 1], UV[:, 2, 1] - UV[:, 0, 1]
        dd = np.where(good, det, 1.0)
        ux = (du1 * dz2 - du2 * dz1) / dd
        uz = (dx1 * du2 - dx2 * du1) / dd
        vx = (dv1 * dz2 - dv2 * dz1) / dd
        vz = (dx1 * dv2 - dx2 * dv1) / dd
        axis = good & (np.abs(ux) > 1e-3) & (np.abs(vz) > 1e-3) & (np.abs(uz) < 1e-3 * np.abs(ux) + 1e-4) & \
            (np.abs(vx) < 1e-3 * np.abs(vz) + 1e-4)
        if axis.sum() >= 4:
            U, Vv = UV[axis, :, 0], UV[axis, :, 1]
            ua, ub = float(np.percentile(U.min(1), 2)), float(np.percentile(U.max(1), 98))
            va, vb = float(np.percentile(Vv.min(1), 2)), float(np.percentile(Vv.max(1), 98))
            a, c = float(np.median(ux[axis])), float(np.median(vz[axis]))
            if ub - ua > 8 and vb - va > 8 and a > 0 and c > 0:
                tu, tv = (ub - ua) / a, (vb - va) / c
                # Phase: world x where u = ua, per triangle, folded into one tile.
                px = (P[axis, 0, 0] - (UV[axis, 0, 0] - ua) / a) % tu
                pz = (P[axis, 0, 2] - (UV[axis, 0, 1] - va) / c) % tv
                hx, _ = np.histogram(px, bins=64, range=(0, tu))
                hz, _ = np.histogram(pz, bins=64, range=(0, tv))
                kx, kz = int(np.argmax(hx)), int(np.argmax(hz))
                sx = px[(px >= kx * tu / 64) & (px < (kx + 1) * tu / 64)]
                sz = pz[(pz >= kz * tv / 64) & (pz < (kz + 1) * tv / 64)]
                return (FLAG_STRAIGHT, tu, tv, float(np.median(sx)), float(np.median(sz)), ua, ub, va, vb)
    ua, ub, va, vb = interior(atlas, base, size)
    return (0, tile * (ub - ua) / 256.0, tile * (vb - va) / 256.0, 0.0, 0.0, ua, ub, va, vb)


# ----------------------------------------------------------------------------------------------
# Geometry helpers

def tri_geometry(V, T):
    P = V["pos"][T].astype(np.float64)
    cr = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(cr, axis=1)
    ny = np.where(ln > 1e-12, cr[:, 1] / np.maximum(ln, 1e-12), 0.0)
    return P, 0.5 * ln, ny


def sample_triangles(P, step, chunk=6_000_000):
    """Points about every `step` m over triangles P (n, 3, 3): a grid in each triangle's frame
    (along its longest edge and across it, so slivers get no more points than their area needs)
    plus its edges every `step`. Returns (points (m, 3), triangle number (m,))."""
    if not len(P):
        return np.zeros((0, 3)), np.zeros(0, np.int64)
    E = np.stack([P[:, 1] - P[:, 0], P[:, 2] - P[:, 1], P[:, 0] - P[:, 2]], 1)
    L = np.linalg.norm(E, axis=2)
    k = np.argmax(L, 1)
    n = len(P)
    r = np.arange(n)
    A = P[r, k]
    B = P[r, (k + 1) % 3]
    C = P[r, (k + 2) % 3]
    ab = B - A
    Lab = np.maximum(L[r, k], 1e-9)
    u = ab / Lab[:, None]
    cx = np.clip(((C - A) * u).sum(1), 0.0, Lab)
    foot = A + u * cx[:, None]
    hv = C - foot
    H = np.linalg.norm(hv, axis=1)
    nx = np.clip(np.ceil(Lab / step), 1, 4000).astype(np.int64)
    ny = np.clip(np.ceil(H / step), 1, 4000).astype(np.int64)
    pts, own = [], []
    cnt = nx * ny
    cum = np.cumsum(cnt)
    start = 0
    while start < n:
        base = cum[start - 1] if start else 0
        end = max(int(np.searchsorted(cum, base + chunk, "right")), start + 1)
        s = np.arange(start, end)
        c = cnt[s]
        t = np.repeat(s, c)
        j = np.arange(c.sum()) - np.repeat(np.cumsum(c) - c, c)
        x = (j % nx[t] + 0.5) / nx[t] * Lab[t]
        y = (j // nx[t] + 0.5) / ny[t]
        # Inside: y (0..1 of the height) under both sides of the triangle.
        lim = np.minimum(np.where(cx[t] > 1e-9, x / np.maximum(cx[t], 1e-9), 1.0),
                         np.where(Lab[t] - cx[t] > 1e-9, (Lab[t] - x) / np.maximum(Lab[t] - cx[t], 1e-9), 1.0))
        ok = y <= lim
        t, x, y = t[ok], x[ok], y[ok]
        pts.append(A[t] + u[t] * x[:, None] + hv[t] * y[:, None])
        own.append(t)
        start = end
    # Edges (exact boundaries).
    for e in range(3):
        m = np.clip(np.ceil(L[:, e] / step), 1, 4000).astype(np.int64)
        t = np.repeat(r, m)
        j = np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m)
        f = (j / m[t])[:, None]
        pts.append(P[t, e] + E[t, e] * f)
        own.append(t)
    return np.concatenate(pts), np.concatenate(own)


def bbox_cells(P, cell):
    """(cell keys, triangle number) pairs of the cells each triangle's xz box overlaps."""
    lo = np.floor(P[:, :, [0, 2]].min(1) / cell).astype(np.int64)
    hi = np.floor(P[:, :, [0, 2]].max(1) / cell).astype(np.int64)
    nx, nz = hi[:, 0] - lo[:, 0] + 1, hi[:, 1] - lo[:, 1] + 1
    cnt = nx * nz
    tri = np.repeat(np.arange(len(P)), cnt)
    k = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    cx = lo[tri, 0] + k % nx[tri]
    cz = lo[tri, 1] + k // nx[tri]
    return cell_key(cx, cz), tri


def cell_key(cx, cz):
    return (cx + (1 << 20)) * (1 << 21) + (cz + (1 << 20))


def covered(samples, own, P, coverers, chunk=4_000_000):
    """For each sample point: is an opaque upward face (coverers: triangle numbers into P) between
    COVER_MIN and COVER_MAX above it (own triangle excluded)?"""
    out = np.zeros(len(samples), bool)
    if not len(coverers) or not len(samples):
        return out
    Pc = P[coverers]
    keys, tri = bbox_cells(Pc, COVER_CELL)
    order = np.argsort(keys, kind="stable")
    keys, tri = keys[order], tri[order]
    x0, z0 = Pc[:, 0, 0], Pc[:, 0, 2]
    ax, az = Pc[:, 1, 0] - x0, Pc[:, 1, 2] - z0
    bx, bz = Pc[:, 2, 0] - x0, Pc[:, 2, 2] - z0
    det = ax * bz - bx * az
    good = np.abs(det) > 1e-9
    det = np.where(good, det, 1.0)
    y0, ay, by = Pc[:, 0, 1], Pc[:, 1, 1] - Pc[:, 0, 1], Pc[:, 2, 1] - Pc[:, 0, 1]
    sk = cell_key(np.floor(samples[:, 0] / COVER_CELL).astype(np.int64), np.floor(samples[:, 2] / COVER_CELL).astype(np.int64))
    lo = np.searchsorted(keys, sk, "left")
    hi = np.searchsorted(keys, sk, "right")
    cnt = hi - lo
    cum = np.cumsum(cnt)
    start = 0
    while start < len(samples):
        # Samples [start, end) with at most `chunk` candidate pairs.
        base = cum[start - 1] if start else 0
        end = int(np.searchsorted(cum, base + chunk, "right"))
        end = max(end, start + 1)
        s = np.arange(start, end)
        c = cnt[s]
        si = np.repeat(s, c)
        if len(si):
            k = np.arange(c.sum()) - np.repeat(np.cumsum(c) - c, c)
            t = tri[lo[si] + k]
            px, pz = samples[si, 0] - x0[t], samples[si, 2] - z0[t]
            l1 = (px * bz[t] - bx[t] * pz) / det[t]
            l2 = (ax[t] * pz - px * az[t]) / det[t]
            inside = good[t] & (l1 >= -1e-6) & (l2 >= -1e-6) & (l1 + l2 <= 1 + 1e-6)
            dy = y0[t] + l1 * ay[t] + l2 * by[t] - samples[si, 1]
            hit = inside & (dy > COVER_MIN) & (dy < COVER_MAX) & (coverers[t] != own[si])
            out[s] |= np.bincount(si[hit] - start, minlength=len(s)).astype(bool)[:len(s)]
        start = end
    return out


# ----------------------------------------------------------------------------------------------
# Refinement: conforming longest-edge bisection, edges matched by position

class Refiner:
    def __init__(self, V, T, cand, target, protected):
        self.V = V
        self.n0 = len(V)
        self.pcache = {}   # vertex -> (x, y, z) floats (float32 values)
        self.pos = []      # new vertex positions, index - n0
        self.newv = []     # (i, j) parents of each new vertex
        q = np.round(V["pos"].astype(np.float64) * 1000.0).astype(np.int64)
        _, pid = np.unique(q, axis=0, return_inverse=True)
        self.pid = pid.ravel().tolist()
        self.npid = int(pid.max()) + 1 if len(pid) else 0
        self.mid = {}      # (min i, max i) -> new vertex
        self.mid_pid = {}  # edge position key -> pid of its midpoint
        self.tris = {}
        self.target = {}
        self.parent = {}   # new triangle id -> original triangle number
        self.order = []    # new triangle ids in creation order
        self.next_id = len(T)
        self.protected = protected
        self.edge_tris = {}
        for t in cand.tolist():
            self.tris[t] = tuple(int(x) for x in T[t])
            self.target[t] = float(target[t])
        for t, tri in self.tris.items():
            for e in self._edges(tri):
                self.edge_tris.setdefault(e, set()).add(t)
        self.tjunctions = 0

    def p(self, i):
        if i >= self.n0:
            return self.pos[i - self.n0]
        r = self.pcache.get(i)
        if r is None:
            r = tuple(float(x) for x in self.V["pos"][i])
            self.pcache[i] = r
        return r

    def _ekey(self, a, b):
        pa, pb = self.pid[a], self.pid[b]
        return (min(pa, pb), max(pa, pb))

    def _edges(self, tri):
        a, b, c = tri
        return (self._ekey(a, b), self._ekey(b, c), self._ekey(c, a))

    def _longest(self, tri):
        best, bk = -1.0, None
        for k in range(3):
            a, b = tri[k], tri[(k + 1) % 3]
            pa, pb = self.p(a), self.p(b)
            L = (pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2 + (pa[2] - pb[2]) ** 2
            e = self._ekey(a, b)
            if L > best + 1e-9 or (abs(L - best) <= 1e-9 and e < bk):
                best, bk = L, e
        return bk, math.sqrt(best)

    def _midpoint(self, i, j):
        key = (min(i, j), max(i, j))
        m = self.mid.get(key)
        if m is not None:
            return m
        m = self.n0 + len(self.pos)
        # float32 midpoint (the inputs are float32 values: exact sum, one rounding), so polygons
        # meeting at an edge get the very same new position.
        pi, pj = self.p(i), self.p(j)
        self.pos.append(tuple(float(np.float32((pi[c] + pj[c]) * 0.5)) for c in range(3)))
        self.newv.append(key)
        ek = self._ekey(i, j)
        mp = self.mid_pid.get(ek)
        if mp is None:
            mp = self.npid
            self.npid += 1
            self.mid_pid[ek] = mp
        self.pid.append(mp)
        self.mid[key] = m
        return m

    def _add(self, tid, tri, target, parent):
        self.tris[tid] = tri
        self.target[tid] = target
        if tid not in self.parent and parent is not None:
            self.parent[tid] = parent
        for e in self._edges(tri):
            self.edge_tris.setdefault(e, set()).add(tid)

    def _remove(self, tid):
        tri = self.tris.pop(tid)
        for e in self._edges(tri):
            s = self.edge_tris.get(e)
            if s is not None:
                s.discard(tid)
        return tri

    def _split(self, tid, marked):
        """Bisects triangle tid on its longest edge, then each child on its other marked edge."""
        tri = self.tris[tid]
        target = self.target[tid]
        root = self.parent.get(tid, tid)
        le, _ = self._longest(tri)
        k = [self._ekey(tri[i], tri[(i + 1) % 3]) for i in range(3)].index(le)
        v0, v1, v2 = tri[k], tri[(k + 1) % 3], tri[(k + 2) % 3]
        m = self._midpoint(v0, v1)
        children = []
        for c in ((v0, m, v2), (m, v1, v2)):
            # The child's marked edge other than the halves of the split one: (v2, v0) or (v1, v2).
            e = self._ekey(c[2], c[0]) if c[0] == v0 else self._ekey(c[1], c[2])
            if e in marked:
                if c[0] == v0:   # (v0, m, v2): split (v2, v0)
                    mm = self._midpoint(v2, v0)
                    children += [(v2, mm, m), (mm, v0, m)]
                else:            # (m, v1, v2): split (v1, v2)
                    mm = self._midpoint(v1, v2)
                    children += [(m, v1, mm), (m, mm, v2)]
            else:
                children.append(c)
        self._remove(tid)
        self._add(tid, children[0], target, None)
        for c in children[1:]:
            nid = self.next_id
            self.next_id += 1
            self.order.append(nid)
            self._add(nid, c, target, root)

    def run(self, zone, field, own_group, own_key, tol=0.08, min_edge=0.5):
        """Rounds of bisection: a zone triangle is split on the edge whose midpoint share differs
        most from the mean of its ends (when over tol and the edge is longer than min_edge);
        conformity splits the same edge everywhere and keeps the longest edges marked."""
        zone = set(zone)
        rounds = 0
        for rounds in range(1, MAX_ROUNDS + 1):
            tids = [t for t in zone if t in self.tris]
            if not tids:
                rounds -= 1
                break
            tri = np.array([self.tris[t] for t in tids], np.int64)
            root = [self.parent.get(t, t) for t in tids]
            own = np.stack([own_group[root], own_key[root]], 1)
            Pv = np.array([[self.p(i) for i in row] for row in tri.tolist()], np.float64)  # (n, 3, 3)
            Pm = (Pv + np.roll(Pv, -1, axis=1)) * 0.5                                    # edge k: k -> k+1
            Lm = np.linalg.norm(np.roll(Pv, -1, axis=1) - Pv, axis=2)
            Sv = np.zeros((len(tids), 3))
            Sm = np.zeros((len(tids), 3))
            Sc = np.zeros(len(tids))
            Wc = np.ones(len(tids))
            Pc = Pv.mean(1)
            for og, ok_ in np.unique(own, axis=0).tolist():
                m = (own[:, 0] == og) & (own[:, 1] == ok_)
                Sv[m] = field.best(Pv[m].reshape(-1, 3), og, ok_).reshape(-1, 3)
                Sm[m] = field.best(Pm[m].reshape(-1, 3), og, ok_).reshape(-1, 3)
                sc_ = field.shares(Pc[m], og, ok_)
                Sc[m] = sc_.max(1)
                Wc[m] = [field.tolerance(og, int(c_)) for c_ in np.argmax(sc_, 1)]
            err = np.abs(Sm - 0.5 * (Sv + np.roll(Sv, -1, axis=1)))
            err = np.where(Lm > min_edge, err, 0.0)
            # The centroid too: a narrow band across a long triangle bends its isolines into a
            # sawtooth even where the edge midpoints are right; then the longest edge splits.
            errc = np.where(Lm.max(1) > min_edge, np.abs(Sc - Sv.mean(1)), 0.0)
            k = np.where(errc > err.max(1), np.argmax(Lm, 1), np.argmax(err, 1))
            # Narrow bands (a worn road edge, 1.6 m) bend visibly with smaller errors.
            tl = tol * Wc
            need = np.maximum(err.max(1), errc) > tl
            marked = set()
            for kk, row in zip(k[need].tolist(), tri[need].tolist()):
                marked.add(self._ekey(row[kk], row[(kk + 1) % 3]))
            zone = {t for t, nd in zip(tids, need.tolist()) if nd}
            if not marked:
                rounds -= 1
                break
            stack = list(marked)
            while stack:
                e = stack.pop()
                for t in list(self.edge_tris.get(e, ())):
                    if t in self.protected:
                        continue
                    le, _ = self._longest(self.tris[t])
                    if le not in marked:
                        marked.add(le)
                        stack.append(le)
            todo = set()
            for e in marked:
                for t in self.edge_tris.get(e, ()):
                    if t in self.protected:
                        self.tjunctions += 1
                    else:
                        todo.add(t)
            before = self.next_id
            for t in sorted(todo):
                self._split(t, marked)
            # The split triangles (in place) and their children are tested again.
            zone |= todo & set(self.tris)
            zone |= set(range(before, self.next_id))
        return rounds


def new_vertices(V, ref):
    """V with the refiner's new vertices appended: position, normalised mean normal, mean uv and
    colour, the first parent's pattern and material. Built generation by generation (a midpoint
    of a midpoint needs its parents first)."""
    m = len(ref.pos)
    a = np.array([k[0] for k in ref.newv], np.int64)
    b = np.array([k[1] for k in ref.newv], np.int64)
    gen = np.zeros(len(V) + m, np.int64)
    gl = gen.tolist()
    n0 = len(V)
    for s in range(m):
        gl[n0 + s] = 1 + max(gl[a[s]], gl[b[s]])
    gen = np.array(gl, np.int64)[n0:]
    out = np.concatenate([V, np.zeros(m, V.dtype)])
    out["pos"][n0:] = np.array(ref.pos, np.float32)
    for g in range(1, int(gen.max()) + 1):
        s = np.nonzero(gen == g)[0]
        va, vb = out[a[s]], out[b[s]]
        n = va["normal"].astype(np.float64) + vb["normal"].astype(np.float64)
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        n = np.where(ln > 1e-9, n / np.maximum(ln, 1e-9), va["normal"])
        r = out[n0 + s]
        r["normal"] = n
        r["uv"] = (va["uv"].astype(np.float64) + vb["uv"].astype(np.float64)) * 0.5
        ca, cb = va["color"].astype(np.int64), vb["color"].astype(np.int64)
        c = np.zeros(len(s), np.int64)
        for sh in (0, 8, 16, 24):
            c |= ((((ca >> sh) & 255) + ((cb >> sh) & 255) + 1) // 2) << sh
        r["color"] = c.astype(np.uint32)
        r["pattern"], r["tex_base"], r["tex_size"] = va["pattern"], va["tex_base"], va["tex_size"]
        out[n0 + s] = r
    return out


# ----------------------------------------------------------------------------------------------
# The pass

class Field:
    """Neighbour shares at arbitrary points (KD-trees of the visible samples): one column per class
    group (GROUPS) plus a last column for another material of the face's own group (SELF)."""

    def __init__(self, gtrees, gmat, mtrees, line_tree):
        self.gtrees, self.gmat, self.mtrees, self.line_tree = gtrees, gmat, mtrees, line_tree
        self.scale = np.array([1.0, Y_SCALE, 1.0])

    def shares(self, pos, og, own_key, with_material=False):
        """(n, NCOL) shares [, (n, NCOL) neighbour materials] for faces of group og, material own_key."""
        n = len(pos)
        s = np.zeros((n, NCOL))
        mats = np.zeros((n, NCOL), np.int64) if with_material else None
        dl = None
        q = pos * self.scale
        for g, tree in self.gtrees.items():
            pr = pair_of(og, g)
            if pr is None:
                continue
            style, own_cover, ce, w = pr
            d, _ = tree.query(q, distance_upper_bound=w)
            ok = np.isfinite(d)
            if not ok.any():
                continue
            v = neighbour_share(d[ok], own_cover, ce, w, style)
            if style == SID["dust"] and not own_cover and self.line_tree is not None:
                if dl is None:
                    dl, _ = self.line_tree.query(pos[:, [0, 2]])
                v = v * (1.0 - TRAFFIC_CLEAR * np.exp(-(dl[ok] / TRAFFIC_WIDTH) ** 2))
            s[ok, g] = v
            if with_material:
                _, kn = tree.query(q[ok], k=min(32, tree.n))
                mats[ok, g] = mode_rows(np.atleast_2d(self.gmat[g][kn]))
        if og in SELF and og in self.mtrees:
            style, ce, w0 = SELF[og]
            if self.line_tree is not None:
                if dl is None:
                    dl, _ = self.line_tree.query(pos[:, [0, 2]])
                w = w0 * (1.0 + (SELF_FAR - 1.0) * np.clip((dl - SELF_NEAR) / SELF_RAMP, 0.0, 1.0))
            else:
                w = np.full(n, w0)
            best = np.full(n, np.inf)
            bmat = np.zeros(n, np.int64)
            for mk, tree in self.mtrees[og].items():
                if mk == own_key:
                    continue
                d, _ = tree.query(q, distance_upper_bound=w0 * SELF_FAR)
                closer = (d < best) & (d < w)
                best = np.where(closer, d, best)
                bmat = np.where(closer, mk, bmat)
            ok = np.isfinite(best)
            if ok.any():
                own_cover = own_key > bmat[ok]   # canonical: the larger material key covers
                x = np.clip(best[ok] / w[ok], 0.0, 1.0)
                f = 1.0 - x * x * (3.0 - 2.0 * x)
                s[ok, SELF_COL] = np.where(own_cover, (1.0 - ce) * f, ce * f)
                if with_material:
                    mats[ok, SELF_COL] = bmat[ok]
        return (s, mats) if with_material else s

    def best(self, pos, og, own_key):
        return self.shares(pos, og, own_key).max(1) if len(pos) else np.zeros(0)

    def tolerance(self, og, col):
        """Share error the refinement accepts for column col on faces of group og (x 0.08): the
        noise of a patchy or dusty edge hides it; the road side of a worn edge or of slush shows less."""
        if col == SELF_COL:
            return 1.0
        pr = pair_of(og, col)
        # Only on the covered side (the road): on the grass / snow side the band's noise hides it,
        # and refined grass triangles would multiply the grass tiles (Vegetation.cpp).
        return 0.45 if pr is not None and pr[0] in (SID["worn"], SID["snow"]) and not pr[1] else 1.0


def mode_rows(a):
    """Most common value per row of a 2D int array."""
    s = np.sort(a, 1)
    best = s[:, 0].copy()
    bestn = np.zeros(len(s), np.int64)
    run = np.ones(len(s), np.int64)
    for k in range(1, s.shape[1]):
        same = s[:, k] == s[:, k - 1]
        run = np.where(same, run + 1, 1)
        better = run > bestn
        best = np.where(better, s[:, k], best)
        bestn = np.where(better, run, bestn)
    return best


def _cells_with(keys, cells):
    return np.fromiter((k_ in cells for k_ in keys.tolist()), bool, len(keys))


def apply(path_in, path_out, track=None, hd_json=None, subdivide=True, sidecar=True, log=print, mlb=None):
    """Adds the blend data to a .scrm (mlb: the track's .MLB bytes, for the design classes).
    Returns a report dict."""
    t0 = time.time()
    if cKDTree is None:
        log("  terrain blend: scipy missing, skipped")
        return {"skipped": "scipy missing"}
    tr = Track(path_in)
    track = (track or os.path.splitext(os.path.basename(path_in))[0]).upper()
    V, I = tr.vertices, tr.indices
    if tr.chunk(b"BLND") is not None:
        # Reblend only terrain tag 4; car tags 6/7 also have bit 31 set.
        clear_blend_tags(V)
        tr.chunks = [(t, b) for t, b in tr.chunks if t != b"BLND"]
    kp = tr.track_part()
    st, cnt = tr.parts[kp][1], tr.parts[kp][2]
    veg = tr.chunk(b"VEG1")
    ins = st + cnt
    if veg is not None:
        cs, cc = veg1_classic(veg)
        if st <= cs <= st + cnt and cs + cc == st + cnt:
            ins = cs
    T = I[st:ins].reshape(-1, 3).astype(np.int64)
    report = {"track": track, "triangles_before": int(len(I) // 3), "track_part_main": int(len(T))}

    # Materials, classes and groups.
    pat0 = V["pattern"][T[:, 0]]
    kind = pat0 & 0xFF
    key = (V["tex_base"][T[:, 0]].astype(np.int64) << 32) | V["tex_size"][T[:, 0]].astype(np.int64)
    P, area, gny = tri_geometry(V, T)
    finite = np.isfinite(P).all((1, 2))
    ext = np.where(finite, (P[:, :, [0, 2]].max(1) - P[:, :, [0, 2]].min(1)).max(1), np.inf)
    untagged = ((V["pattern"][T] & np.uint32(PATTERN_TAG_MASK)) == 0).all(1)
    opaque = (kind == 5) & ((pat0 & PATTERN_SHADE) == 0) & ((pat0 & PATTERN_GLASS) == 0) & finite & untagged
    floor_keys = np.unique(key[opaque & (np.abs(gny) >= 0.7)])
    hdc, source = hd_classes(path_in, track, hd_json, {(int(k) >> 32, int(k) & 0xFFFFFFFF) for k in floor_keys},
                             sidecar, mlb)
    # Texels per metre of each material on the track (its scale: road textures ~20-30, ground 1-10).
    UVt = V["uv"][T].astype(np.float64)
    e1, e2 = UVt[:, 1] - UVt[:, 0], UVt[:, 2] - UVt[:, 0]
    w_ = ((V["tex_size"][T[:, 0]] & 0xFFFF) + 1).astype(np.float64)
    h_ = ((V["tex_size"][T[:, 0]] >> 16) + 1).astype(np.float64)
    texa = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 65536.0 * w_ * h_
    ukk, ikk = np.unique(key, return_inverse=True)
    fa = np.where(finite, area, 0.0)
    tpm = dict(zip(ukk.tolist(), np.sqrt(np.bincount(ikk.ravel(), np.where(finite, texa, 0.0)) /
                                         np.maximum(np.bincount(ikk.ravel(), fa), 1e-6)).tolist()))
    cls_of, stats = {}, {}
    for k in floor_keys.tolist():
        mk = (k >> 32, k & 0xFFFFFFFF)
        stats[k] = colour_stats(tr.atlas, *mk)
        stats[k]["tpm"] = tpm.get(k, 0.0)
        # Not in a given HD sidecar (a route builder's own textures: gate strips, banners): no blend.
        cls_of[k] = ground_class(hdc[mk], stats[k]) if mk in hdc else 0
    uk, inv = np.unique(key, return_inverse=True)
    cls = np.array([cls_of.get(int(k), 0) for k in uk.tolist()], np.int64)[inv.ravel()]
    cls[~opaque] = 0
    grp = GROUP_OF[cls]
    # Vertex records shared by triangles of different materials (other games' exporters index shared
    # corners; a triangle's material is its first vertex's): ground triangles get copies carrying
    # their own material, so refined children and the blend data always have the triangle's material.
    gt = np.nonzero(cls > 0)[0]
    Tg = T[gt]
    b0, s0, p0 = V["tex_base"][Tg[:, 0]], V["tex_size"][Tg[:, 0]], V["pattern"][Tg[:, 0]] & 0xFF
    need = (V["tex_base"][Tg] != b0[:, None]) | (V["tex_size"][Tg] != s0[:, None]) |         ((V["pattern"][Tg] & 0xFF) != p0[:, None])
    report["corner_copies"] = 0
    if need.any():
        r_, c_ = np.nonzero(need)
        vk = np.stack([Tg[r_, c_], b0[r_].astype(np.int64), s0[r_].astype(np.int64), p0[r_].astype(np.int64)], 1)
        u_, inv_ = np.unique(vk, axis=0, return_inverse=True)
        cp = V[u_[:, 0]].copy()
        cp["tex_base"], cp["tex_size"] = u_[:, 1], u_[:, 2]
        cp["pattern"] = (cp["pattern"] & ~np.uint32(0xFF)) | u_[:, 3].astype(np.uint32)
        Tg[r_, c_] = len(V) + inv_.ravel()
        T[gt] = Tg
        V = np.concatenate([V, cp])
        report["corner_copies"] = int(len(u_))
    is_fill = (V["color"][T[:, 0]] >> 24) == GROUND_FILL_ALPHA
    up = np.abs(gny) >= 0.7
    sny = V["normal"][T[:, 0], 1]
    source_t = (grp > 0) & up & (area > 1e-5) & (ext < MAX_TRI_EXTENT)
    recv_t = (grp > 0) & (up | (sny >= 0.7)) & (ext < MAX_TRI_EXTENT)
    # A polygon's fan triangles share vertex records but not always their steepness (hillside
    # quads are not flat): one receiver makes every ground triangle on its records a receiver.
    vr = np.zeros(len(V), bool)
    vr[T[recv_t].ravel()] = True
    recv_t |= (grp > 0) & vr[T].any(1) & finite
    report["classes_m2"] = {CLASSES[c]: round(float(area[source_t & (cls == c)].sum()))
                            for c in range(1, len(CLASSES)) if (source_t & (cls == c)).any()}
    report["class_source"] = source
    report["materials"] = {"%d:%dx%d" % (k >> 32, ((k & 0xFFFF) + 1), (((k >> 16) & 0xFFFF) + 1)): CLASSES[c]
                           for k, c in cls_of.items() if c}
    log("  terrain blend: classes from %s; ground %s" % (
        source, ", ".join("%s %.0f m2" % kv for kv in report["classes_m2"].items())))
    src = np.nonzero(source_t)[0]
    if not len(src):
        log("  terrain blend: no ground")
        return report

    # Active region: coarse cells within reach of two groups that blend, or of two materials of a
    # SELF group.
    reach = int(math.ceil(max(max(p[2], p[3]) for p in GPAIRS.values()) / CELL)) + 1
    ck, ct = bbox_cells(P[src], CELL)
    uck, cinv = np.unique(ck, return_inverse=True)
    gbits = np.zeros(len(uck), np.int64)
    np.bitwise_or.at(gbits, cinv.ravel(), (1 << grp[src[ct]]).astype(np.int64))
    mfirst = np.full(len(uck), -1, np.int64)
    mmulti = np.zeros(len(uck), bool)
    selfm = np.isin(grp[src[ct]], list(SELF))
    kk = np.where(selfm, key[src[ct]], -1)
    order = np.lexsort((kk, cinv.ravel()))
    cs_, ks_ = cinv.ravel()[order], kk[order]
    diff = (cs_[1:] == cs_[:-1]) & (ks_[1:] != ks_[:-1]) & (ks_[1:] >= 0) & (ks_[:-1] >= 0)
    mmulti[cs_[1:][diff]] = True
    cx = uck // (1 << 21) - (1 << 20)
    cz = uck % (1 << 21) - (1 << 20)
    near_bits, near_multi = {}, set()
    for dx in range(-reach, reach + 1):
        for dz in range(-reach, reach + 1):
            nk = cell_key(cx + dx, cz + dz).tolist()
            for k_, b_, m_ in zip(nk, gbits.tolist(), mmulti.tolist()):
                near_bits[k_] = near_bits.get(k_, 0) | b_
                if m_ and abs(dx) <= 1 and abs(dz) <= 1:
                    near_multi.add(k_)
    active_cells = set(near_multi)
    for k_, b_ in near_bits.items():
        present = [g for g in range(1, len(GROUPS)) if b_ >> g & 1]
        if any(pair_of(a, b) is not None for a in present for b in present if a != b):
            active_cells.add(k_)
    act_tri = np.zeros(len(T), bool)
    act_tri[src[np.unique(ct[_cells_with(ck, active_cells)])]] = True
    report["active_cells"] = len(active_cells)

    # Visible samples of the active ground.
    act = np.nonzero(act_tri)[0]
    S, sown = sample_triangles(P[act], SAMPLE_STEP)
    sown = act[sown]
    cov_t = np.nonzero(opaque & (gny >= 0.5) & finite & (ext < MAX_TRI_EXTENT) & (area > 1e-6))[0]
    if len(cov_t):
        ck2, ct2 = bbox_cells(P[cov_t], CELL)
        cov_t = cov_t[np.unique(ct2[_cells_with(ck2, active_cells)])]
    hidden = covered(S, sown, P, cov_t)
    S, sown = S[~hidden], sown[~hidden]
    report["samples"] = int(len(S))
    report["samples_hidden"] = int(hidden.sum())
    scale = np.array([1.0, Y_SCALE, 1.0])
    gtrees, gmat, mtrees = {}, {}, {}
    for g in range(1, len(GROUPS)):
        m = grp[sown] == g
        if m.sum() >= 3:
            gtrees[g] = cKDTree(S[m] * scale)
            gmat[g] = key[sown[m]]
            if g in SELF:
                mk = key[sown[m]]
                mats = np.unique(mk)
                if len(mats) > 1:
                    mtrees[g] = {int(k_): cKDTree(S[m][mk == k_] * scale) for k_ in mats.tolist() if (mk == k_).sum() >= 3}
    line_pts = np.concatenate([p[:, [0, 2]] for p in tr.paths]) if tr.paths else np.zeros((0, 2))
    field = Field(gtrees, gmat, mtrees, cKDTree(line_pts) if len(line_pts) else None)
    log("  terrain blend: %d active cells, %d samples (%d hidden under other faces)" % (
        len(active_cells), len(S), report["samples_hidden"]))

    # Zone triangles: a receiver within its widest pair's reach of the field (centroid test).
    cent = P.mean(1)
    rad = np.linalg.norm(P - cent[:, None], axis=2).max(1)
    recv = np.nonzero(recv_t)[0]
    inzone = np.zeros(len(T), bool)
    for og in range(1, len(GROUPS)):
        r_og = recv[grp[recv] == og]
        if not len(r_og):
            continue
        for g, tree in gtrees.items():
            pr = pair_of(og, g)
            if pr is None:
                continue
            d, _ = tree.query(cent[r_og] * scale, distance_upper_bound=pr[3] + rad[r_og].max() + 1.0)
            inzone[r_og[d - rad[r_og] < pr[3]]] = True
        if og in mtrees:
            w = SELF[og][2] * SELF_FAR
            for mk, tree in mtrees[og].items():
                o = r_og[key[r_og] != mk]
                d, _ = tree.query(cent[o] * scale, distance_upper_bound=w + rad[o].max() + 1.0)
                inzone[o[d - rad[o] < w]] = True
    # Faces hidden under others (the fill under the road) need no refinement.
    zc_ = np.nonzero(inzone)[0]
    inzone[zc_[covered(cent[zc_], zc_, P, cov_t)]] = False
    zone = np.nonzero(inzone)[0]
    report["zone_triangles"] = int(len(zone))

    added_v = added_t = 0
    parents = np.zeros(0, np.int64)
    rounds = tj = 0
    if subdivide and len(zone):
        # Candidates: every main-part triangle near the zone (conformity reaches neighbours).
        zk, _ = bbox_cells(P[zone], CELL)
        zc = set()
        for k_ in set(zk.tolist()):
            x_, z_ = k_ // (1 << 21) - (1 << 20), k_ % (1 << 21) - (1 << 20)
            for dx in (-2, -1, 0, 1, 2):
                for dz in (-2, -1, 0, 1, 2):
                    zc.add(int(cell_key(x_ + dx, z_ + dz)))
        okt = np.nonzero(finite & (ext < MAX_TRI_EXTENT))[0]
        ak2, at2 = bbox_cells(P[okt], CELL)
        cand = okt[np.unique(at2[_cells_with(ak2, zc)])]
        prot = set(np.nonzero(((kind != 5) & (kind != 6) & (kind != 0)) | ((pat0 & PATTERN_SHADE) != 0) |
                              ((pat0 & PATTERN_GLASS) != 0))[0].tolist()) & set(cand.tolist())
        ref = Refiner(V, T, cand, np.full(len(T), 1e9), prot)
        rounds = ref.run(zone.tolist(), field, grp, key)
        tj = ref.tjunctions
        for t, tri in ref.tris.items():
            if t < len(T):
                T[t] = tri
        new_tris = np.array([ref.tris[t] for t in ref.order], np.int64).reshape(-1, 3)
        parents = np.array([ref.parent[t] for t in ref.order], np.int64)
        if len(ref.pos):
            V = new_vertices(V, ref)
        added_v, added_t = len(V) - len(tr.vertices), len(new_tris)
        T = np.concatenate([T, new_tris])
        cls = np.concatenate([cls, cls[parents]])
        grp = np.concatenate([grp, grp[parents]])
        key = np.concatenate([key, key[parents]])
        recv_t = np.concatenate([recv_t, recv_t[parents]])
        is_fill = np.concatenate([is_fill, is_fill[parents]])
        log("  terrain blend: refined around %d zone triangles in %d rounds: +%d triangles, +%d vertices%s" % (
            len(zone), rounds, added_t, added_v, (", %d edges left unsplit at protected faces" % tj) if tj else ""))
    report.update(rounds=rounds, triangles_added=int(added_t), vertices_added=int(added_v), tjunctions_protected=int(tj))

    # Shares per receiver vertex (a vertex record belongs to one material).
    recv = np.nonzero(recv_t)[0]
    rv = np.unique(T[recv].ravel())
    vkey = np.zeros(len(V), np.int64)
    vkey[T[recv].ravel()] = np.repeat(key[recv], 3)
    vgrp = np.zeros(len(V), np.int64)
    vgrp[T[recv].ravel()] = np.repeat(grp[recv], 3)
    pos = V["pos"][rv].astype(np.float64)
    share = np.zeros((len(rv), NCOL))
    nmat = np.zeros((len(rv), NCOL), np.int64)
    pairs_ = np.stack([vgrp[rv], vkey[rv]], 1)
    up_, upi = np.unique(pairs_, axis=0, return_inverse=True)
    upi = upi.ravel()
    for j, (og, ok_) in enumerate(up_.tolist()):
        sel = np.nonzero(upi == j)[0]
        share[sel], nmat[sel] = field.shares(pos[sel], og, ok_, with_material=True)
    vrow = np.full(len(V), -1, np.int64)
    vrow[rv] = np.arange(len(rv))
    if os.environ.get("TERRAIN_BLEND_DEBUG"):  # per-vertex shares for inspection
        np.savez_compressed(os.environ["TERRAIN_BLEND_DEBUG"], pos=pos, share=share, nmat=nmat, grp=vgrp[rv], key=vkey[rv])

    # Layer per triangle: the column with the largest share over its corners; its material from the
    # corner with the largest share.
    R = vrow[T[recv]]
    sc = share[R].sum(1)
    # A neighbouring group first (road, grass, soil...); another material of the own group only
    # where no group reaches: the choice stays the same over whole bands along a boundary.
    gsc = sc[:, :SELF_COL]
    best = np.where(gsc.max(1) > 0.0, np.argmax(gsc, 1), SELF_COL)
    corner_share = share[R, best[:, None]]
    # Every triangle with a share anywhere blends: a vertex shared with a blended neighbour then
    # always shows the same share on both sides of their edge.
    blended = corner_share.max(1) > 0.0
    recv, R, best, corner_share = recv[blended], R[blended], best[blended], corner_share[blended]
    corner_mat = nmat[R, best[:, None]]
    tri_mat = corner_mat[np.arange(len(recv)), np.argmax(corner_share, 1)]

    # Positions where triangles of one material pick different columns: no blend there (each side of
    # the edge would show another material).
    pid = np.unique(np.round(V["pos"].astype(np.float64) * 1000).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    ownk = key[recv]
    ukk, okk = np.unique(ownk, return_inverse=True)
    okk = okk.ravel()
    pk = np.repeat(okk, 3) * (int(pid.max()) + 1) + pid[T[recv]].ravel()
    colr = np.repeat(best, 3)
    order = np.lexsort((colr, pk))
    pk_s, c_s = pk[order], colr[order]
    same = pk_s[1:] == pk_s[:-1]
    conflict = np.unique(pk_s[1:][same & (c_s[1:] != c_s[:-1])])
    if len(conflict):
        tk = okk[:, None] * (int(pid.max()) + 1) + pid[T[recv]]
        corner_share = np.where(np.isin(tk, conflict), 0.0, corner_share)
    report["conflict_positions"] = int(len(conflict))
    # Same column, another neighbour material across an edge (a tone change, kept): counted.
    mcol = np.repeat(tri_mat, 3)
    order = np.lexsort((mcol, colr, pk))
    pk_s, c_s, m_s = pk[order], colr[order], mcol[order]
    same = (pk_s[1:] == pk_s[:-1]) & (c_s[1:] == c_s[:-1])
    report["material_switch_positions"] = int(len(np.unique(pk_s[1:][same & (m_s[1:] != m_s[:-1])])))

    # Layers: (own material, neighbouring material, column).
    layer_keys = {}
    layer_of = np.zeros(len(recv), np.int64)
    for i, lk in enumerate(zip(ownk.tolist(), tri_mat.tolist(), best.tolist())):
        lid = layer_keys.get(lk)
        if lid is None:
            if len(layer_keys) >= 255:
                continue
            lid = layer_keys[lk] = len(layer_keys) + 1
        layer_of[i] = lid
    keep = layer_of > 0
    recv, corner_share, layer_of, best = recv[keep], corner_share[keep], layer_of[keep], best[keep]
    report["layers"] = len(layer_keys)

    # Vertex records: one per (vertex, layer); triangles re-pointed to theirs.
    tv = T[recv]
    rec_key = tv * 256 + layer_of[:, None]
    uniq, inv2 = np.unique(rec_key.ravel(), return_inverse=True)
    inv2 = inv2.ravel()
    vtx, lay = uniq // 256, uniq % 256
    firsts = np.r_[True, vtx[1:] != vtx[:-1]]
    newrec = np.where(firsts, vtx, -1)
    ncopy = int((~firsts).sum())
    if ncopy:
        newrec[~firsts] = len(V) + np.arange(ncopy)
        V = np.concatenate([V, V[vtx[~firsts]]])
    T[recv] = newrec[inv2].reshape(-1, 3)
    val = np.zeros(len(uniq))
    np.maximum.at(val, inv2, corner_share.ravel())
    col = V["color"][newrec].astype(np.int64)
    s8 = np.clip(np.round(val * 255.0), 0, 255).astype(np.int64)
    V["color"][newrec] = ((col & 0xFF000000) | s8 | (lay << 8)).astype(np.uint32)
    V["pattern"][newrec] = (V["pattern"][newrec] & ~np.uint32(PATTERN_TAG_MASK)) | np.uint32(PATTERN_BLEND)
    report["vertices_blended"] = int(len(newrec))
    report["vertex_copies"] = ncopy
    report["triangles_blended"] = int(len(recv))

    # Layer table.
    chunk = bytearray()
    table = []
    for (k_own, k_nb, column), lid in sorted(layer_keys.items(), key=lambda kv: kv[1]):
        oc = cls_of.get(k_own, 0)
        nc = cls_of.get(k_nb, 0)
        og = int(GROUP_OF[oc])
        if column == SELF_COL:
            style, ce, _w = SELF[og]
            own_cover = k_own > k_nb
        else:
            style, own_cover, ce, _w = pair_of(og, column)
        nb_mk = (k_nb >> 32, k_nb & 0xFFFFFFFF)
        own_mk = (k_own >> 32, k_own & 0xFFFFFFFF)
        nst = stats.get(k_nb) or colour_stats(tr.atlas, *nb_mk)
        ost = stats.get(k_own) or colour_stats(tr.atlas, *own_mk)
        nb_tris = np.nonzero((key == k_nb) & recv_t)[0]
        fill = nb_tris[is_fill[nb_tris]]
        pm = planar_mapping(V, T, nb_tris[:20000], fill[:20000], tr.atlas, *nb_mk)
        flags = (0 if own_cover else FLAG_NBR_COVER) | pm[0]
        nm = np.clip(np.round(nst["mean"] * 255), 0, 255).astype(int)
        om = np.clip(np.round(ost["mean"] * 255), 0, 255).astype(int)
        uvb = [int(np.clip(round(x), 0, 255)) for x in pm[5:9]]
        chunk += struct.pack("<4I4B4B4B4f4B", nb_mk[0], nb_mk[1], own_mk[0], own_mk[1], style, flags, oc, nc,
                             nm[0], nm[1], nm[2], int(round(ce * 255)), om[0], om[1], om[2], 0,
                             pm[1], pm[2], pm[3], pm[4], *uvb)
        table.append(dict(layer=lid, own="%d:%s" % (own_mk[0], CLASSES[oc]), nbr="%d:%s" % (nb_mk[0], CLASSES[nc]),
                          style=STYLES[style], cover="neighbour" if not own_cover else "own",
                          straight=bool(pm[0] & FLAG_STRAIGHT), tile=(round(pm[1], 2), round(pm[2], 2)),
                          triangles=int((layer_of == lid).sum())))
    blnd = b"BLND" + struct.pack("<4I", VERSION, 20 + len(chunk), len(layer_keys), 0) + bytes(chunk)
    report["table"] = table
    styles_count = {}
    for t_ in table:
        styles_count[t_["style"]] = styles_count.get(t_["style"], 0) + t_["triangles"]
    report["triangles_by_style"] = styles_count

    # Write back: new triangles before the classic plants; parts and chunks re-aligned.
    n_main = (ins - st) // 3
    main = T[:n_main]
    extra = T[n_main:]
    delta = 3 * len(extra)
    I2 = np.concatenate([I[:st], main.ravel(), extra.ravel(), I[ins:]]).astype(np.uint32)
    for part in tr.parts:
        if part is tr.parts[kp]:
            part[2] += delta
        elif part[1] >= ins:
            part[1] += delta
    new_numbers = st // 3 + n_main + np.arange(len(extra))
    # New vertices right after the track part's own (a course slot holds the track's vertex
    # range): later vertices (cars, plant prototypes) move up.
    n_orig = len(tr.vertices)
    n_new = len(V) - n_orig
    vins = int(I[st:st + cnt].max()) + 1 if cnt else n_orig
    if n_new and vins < n_orig:
        remap = np.arange(len(V), dtype=np.int64)
        remap[vins:n_orig] += n_new
        remap[n_orig:] = vins + np.arange(n_new)
        V = np.concatenate([V[:vins], V[n_orig:], V[vins:n_orig]])
        I2 = remap[I2.astype(np.int64)].astype(np.uint32)
    vshift = n_new if vins < n_orig else 0
    chunks = []
    for tag, b in tr.chunks:
        if tag == b"VEG1" and (delta or vshift):
            gc = {}
            for p_, nn in zip((st // 3 + parents).tolist(), new_numbers.tolist()):
                gc.setdefault(p_, []).append(nn)
            b = veg1_remap(b, ins, delta, gc, vins, vshift)
        elif tag == b"SURF" and delta:
            b = surf_remap(b, st, ins, parents)
        elif tag == b"????" and delta:
            log("  terrain blend: unknown trailing chunk kept as it is (index ranges not re-aligned)")
        chunks.append((tag, b))
    chunks.append((b"BLND", blnd))
    tr.vertices, tr.indices, tr.chunks = V, I2, chunks
    tr.save(path_out)
    report["triangles_after"] = int(len(I2) // 3)
    report["seconds"] = round(time.time() - t0, 1)
    log("  terrain blend: %d layers, %d triangles blended (%d vertices, %d copies), %d conflict / %d material "
        "switch positions, triangles %d -> %d (+%.1f %%), %.1f s" % (
            len(layer_keys), report["triangles_blended"], report["vertices_blended"], ncopy,
            report["conflict_positions"], report["material_switch_positions"],
            report["triangles_before"], report["triangles_after"],
            100.0 * (report["triangles_after"] - report["triangles_before"]) / max(report["triangles_before"], 1),
            report["seconds"]))
    return report


def read_blnd(b):
    """Layer records of a BLND chunk as dicts."""
    if surfaces.blnd_size(b) != len(b):
        raise ValueError("extra bytes after BLND layer table")
    _v, _n, count, _r = struct.unpack_from("<4I", b, 4)
    out = []
    for k in range(count):
        f = struct.unpack_from("<4I4B4B4B4f4B", b, 20 + 48 * k)
        out.append(dict(layer=k + 1, nbr=(f[0], f[1]), own=(f[2], f[3]), style=f[4], flags=f[5], own_class=f[6],
                        nbr_class=f[7], nbr_mean=f[8:11], edge=f[11] / 255.0, own_mean=f[12:15],
                        tile=(f[16], f[17]), phase=(f[18], f[19]), uv=f[20:24]))
    return out


def _veg1_fields(b):
    q = 8
    nl = struct.unpack_from("<I", b, q)[0]
    q += 8 + 4 * nl
    vs, vc, npro = struct.unpack_from("<3I", b, q)
    q += 12
    protos = [struct.unpack_from("<4I", b, q + 4 + 40 * k) for k in range(npro)]
    q += 40 * npro
    ninst = struct.unpack_from("<I", b, q)[0]
    q += 4 + 32 * ninst + 8 * vc
    cs, cc = struct.unpack_from("<2I", b, q)
    ng = struct.unpack_from("<I", b, q + 8)[0]
    grass = np.frombuffer(b, np.uint32, ng, q + 12)
    return vs, vc, protos, cs, cc, grass


def _edge_stats(P, T, lo, hi):
    """(open edges, T-junction points) of the triangles T with a corner in the xz box [lo, hi]:
    edges matched by position (1 mm); a T-junction is a triangle corner lying inside another
    triangle's edge."""
    inb = ((P[T][:, :, [0, 2]] >= lo) & (P[T][:, :, [0, 2]] <= hi)).all(2).any(1)
    T = T[inb]
    q = np.round(P * 1000.0).astype(np.int64)
    _, pid = np.unique(q, axis=0, return_inverse=True)
    pid = pid.ravel()
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    ek = np.sort(pid[E], 1)
    _, cnt = np.unique(ek[:, 0] * (int(pid.max()) + 1) + ek[:, 1], return_counts=True)
    open_edges = int((cnt == 1).sum())
    pts = np.unique(pid[T.ravel()])
    rep = np.zeros(int(pid.max()) + 1, np.int64)
    rep[pid] = np.arange(len(pid))
    X = P[rep[pts]]
    tree = cKDTree(X)
    A, B = P[E[:, 0]], P[E[:, 1]]
    mid = (A + B) * 0.5
    half = np.linalg.norm(B - A, axis=1) * 0.5
    tj = 0
    for i, near in enumerate(tree.query_ball_point(mid, half + 1e-3)):
        if len(near) <= 2:
            continue
        a, b = A[i], B[i]
        ab = b - a
        L2 = float(ab @ ab)
        if L2 < 1e-8:
            continue
        for j in near:
            x = X[j]
            t = float((x - a) @ ab) / L2
            if 1e-3 < t < 1 - 1e-3 and np.linalg.norm(a + ab * t - x) < 1e-3:
                tj += 1
    return open_edges, tj


def check(orig_path, blend_path, log=print):
    """Mesh and data checks of a blended track against its original. Returns (ok, report)."""
    a, b = Track(orig_path), Track(blend_path)
    rep, ok = {}, True

    def fail(msg):
        nonlocal ok
        ok = False
        log("  FAIL " + msg)
    if len(a.parts) != len(b.parts) or any(p[3] != q[3] or p[0] != q[0] for p, q in zip(a.parts, b.parts)):
        fail("parts differ")
    if (b.indices >= len(b.vertices)).any():
        fail("index out of range")
    # Every part but the track: the same triangles (positions, uvs, materials).
    changed = 0
    for p, q in zip(a.parts, b.parts):
        if p[3] == 0:
            continue
        ta = a.vertices[a.indices[p[1]:p[1] + p[2]]]
        tq = b.vertices[b.indices[q[1]:q[1] + q[2]]]
        if p[2] != q[2] or not np.array_equal(ta, tq):
            changed += 1
    rep["other_parts_changed"] = changed
    if changed:
        fail("%d car / wheel / lamp parts changed" % changed)
    ka, kb = a.track_part(), b.track_part()
    Ta = a.indices[a.parts[ka][1]:a.parts[ka][1] + a.parts[ka][2]].reshape(-1, 3).astype(np.int64)
    Tb = b.indices[b.parts[kb][1]:b.parts[kb][1] + b.parts[kb][2]].reshape(-1, 3).astype(np.int64)

    def per_material(tr, T):
        """Per material and pattern: vector area (orientation) and area."""
        P = tr.vertices["pos"].astype(np.float64)
        key = (tr.vertices["tex_base"][T[:, 0]].astype(np.int64) << 32) | tr.vertices["tex_size"][T[:, 0]].astype(np.int64)
        key = key * 16 + (tr.vertices["pattern"][T[:, 0]] & 0xF).astype(np.int64)
        cr = 0.5 * np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
        fin = np.isfinite(cr).all(1)
        u, inv = np.unique(key[fin], return_inverse=True)
        vec = np.zeros((len(u), 3))
        np.add.at(vec, inv.ravel(), cr[fin])
        ar = np.bincount(inv.ravel(), np.linalg.norm(cr[fin], axis=1), minlength=len(u))
        return dict(zip(u.tolist(), zip(vec.tolist(), ar.tolist())))
    ma, mb = per_material(a, Ta), per_material(b, Tb)
    worst = 0.0
    for k_, (va, aa) in ma.items():
        vb, ab_ = mb.get(k_, ((0.0, 0.0, 0.0), 0.0))
        worst = max(worst, abs(ab_ - aa) / max(aa, 1e-3), float(np.linalg.norm(np.subtract(vb, va))) / max(aa, 1e-3))
    rep["material_area_worst_rel_change"] = float("%.2e" % worst)
    if worst > 1e-4 or set(ma) != set(mb):
        fail("material areas or orientation changed (worst %.2e)" % worst)
    Pb = b.vertices["pos"].astype(np.float64)
    ar = 0.5 * np.linalg.norm(np.cross(Pb[Tb[:, 1]] - Pb[Tb[:, 0]], Pb[Tb[:, 2]] - Pb[Tb[:, 0]]), axis=1)
    new = len(Tb) - len(Ta)
    rep["track_triangles"] = (len(Ta), len(Tb))
    rep["degenerate_new"] = int((ar[len(Ta):] < 1e-7).sum()) if new > 0 else 0
    # Blend encoding.
    blend = is_blended(b.vertices["pattern"][Tb])
    col = b.vertices["color"][Tb].astype(np.int64)
    # The shader reads the share of flagged vertices only (0 elsewhere: their colour is the palette's).
    lay, sh = (col >> 8) & 255, np.where(blend, col & 255, 0)
    bt = blend.all(1) & (sh.max(1) > 0)
    nl = len(read_blnd(b.chunk(b"BLND"))) if b.chunk(b"BLND") is not None else 0
    rep["blended_triangles"] = int(bt.sum())
    rep["layer_mismatch"] = int((bt & ((lay[:, 0] != lay[:, 1]) | (lay[:, 0] != lay[:, 2]))).sum())
    rep["layer_out_of_table"] = int((bt & ((lay[:, 0] == 0) | (lay[:, 0] > nl))).sum())
    rep["partly_flagged"] = int((blend.any(1) & ~blend.all(1) & (sh.max(1) > 0)).sum())
    for k_ in ("layer_mismatch", "layer_out_of_table", "partly_flagged", "degenerate_new"):
        if rep[k_]:
            fail("%s: %d" % (k_, rep[k_]))
    fl = is_blended(b.vertices["pattern"])
    if ((b.vertices["pattern"][fl] & 0xFF) != 5).any():
        fail("blend flag on a face that is not opaque textured")
    # VEG1.
    va_, vb_ = a.chunk(b"VEG1"), b.chunk(b"VEG1")
    if (va_ is None) != (vb_ is None):
        fail("VEG1 lost or added")
    elif vb_ is not None:
        vs, vc, protos, cs, cc, grass = _veg1_fields(vb_)
        vs0, vc0, protos0, cs0, cc0, grass0 = _veg1_fields(va_)
        st, cnt = b.parts[kb][1], b.parts[kb][2]
        if cs + cc != st + cnt or cc != cc0:
            fail("classic plant range not at the end of the track part")
        if vc != vc0 or vs + vc > len(b.vertices) or not np.array_equal(
                b.vertices[vs:vs + vc], a.vertices[vs0:vs0 + vc0]):
            fail("VEG1 vertex range")
        for (s0, c0, s1, c1), (s0a, c0a, s1a, c1a) in zip(protos, protos0):
            if c0 != c0a or c1 != c1a or s0 + c0 > len(b.indices) or s1 + c1 > len(b.indices) or \
                    not np.array_equal(b.vertices[b.indices[s0:s0 + c0]], a.vertices[a.indices[s0a:s0a + c0a]]):
                fail("VEG1 prototype range")
                break

        def garea(tr, g):
            P = tr.vertices["pos"].astype(np.float64)
            T = tr.indices.reshape(-1, 3)[g.astype(np.int64)]
            return float(0.5 * np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1).sum())
        rep["grass_triangles"] = (len(grass0), len(grass))
        rep["grass_area_m2"] = (round(garea(a, grass0), 1), round(garea(b, grass), 1))
        if len(grass0) and abs(rep["grass_area_m2"][1] - rep["grass_area_m2"][0]) > 1e-4 * max(rep["grass_area_m2"][0], 1):
            fail("grass area changed")
    # Open edges and T-junctions where the blend refined the mesh (before / after), in a window.
    if new > 0:
        nv = np.zeros(len(Pb), bool)
        nv[Tb[len(Ta):].ravel()] = True
        box = Pb[nv][:, [0, 2]]
        c0 = np.median(box, 0)
        lo, hi = c0 - 60.0, c0 + 60.0
        rep["window"] = (lo.round(1).tolist(), hi.round(1).tolist())
        ea = _edge_stats(a.vertices["pos"].astype(np.float64), Ta, lo, hi)
        eb = _edge_stats(Pb, Tb, lo, hi)
        rep["open_edges"] = (ea[0], eb[0])
        rep["t_junctions"] = (ea[1], eb[1])
        rep["t_junctions_added_share"] = round((eb[1] - ea[1]) / max(len(Tb) - len(Ta), 1), 5)
        if eb[1] > ea[1] + 0.001 * max(new, 1):
            fail("T-junctions %d -> %d" % (ea[1], eb[1]))
    log("  check %s: %s" % ("OK" if ok else "FAILED", ", ".join("%s %s" % kv for kv in rep.items())))
    return ok, rep


def main(argv):
    if len(argv) >= 3 and argv[0] == "apply":
        opts = dict(track=None, hd_json=None)
        args = argv[1:]
        rep_path = None
        for name in ("--track", "--hd-json", "--report", "--mlb"):
            if name in args:
                k = args.index(name)
                val = args[k + 1]
                del args[k:k + 2]
                if name == "--report":
                    rep_path = val
                elif name == "--mlb":
                    opts["mlb"] = open(val, "rb").read()
                else:
                    opts[name[2:].replace("-", "_")] = val
        sub = "--no-subdivide" not in args
        opts["sidecar"] = "--classify" not in args
        args = [a for a in args if not a.startswith("--")]
        r = apply(args[0], args[1], subdivide=sub, **opts)
        if rep_path:
            with open(rep_path, "w") as f:
                json.dump(r, f, indent=1)
        return 0
    if len(argv) == 3 and argv[0] == "check":
        return 0 if check(argv[1], argv[2])[0] else 1
    if len(argv) == 2 and argv[0] == "report":
        tr = Track(argv[1])
        b = tr.chunk(b"BLND")
        if b is None:
            print("no BLND chunk")
            return 1
        for L in read_blnd(b):
            print("layer %3d %-7s %s own %d (%s) -> nbr %d (%s) tile %.1f x %.1f m flags %d" % (
                L["layer"], STYLES[L["style"]], "cover=nbr" if L["flags"] & 1 else "cover=own", L["own"][0],
                CLASSES[L["own_class"]], L["nbr"][0], CLASSES[L["nbr_class"]], L["tile"][0], L["tile"][1], L["flags"]))
        blend = is_blended(tr.vertices["pattern"])
        print("%d blended vertices of %d" % (blend.sum(), len(blend)))
        return 0
    print(__doc__)
    return 1


def below_normal_priority():
    """Run light on the CPU (other jobs share the machine): below-normal priority on Windows."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


if __name__ == "__main__":
    below_normal_priority()
    sys.exit(main(sys.argv[1:]))
