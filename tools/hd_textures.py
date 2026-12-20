r"""HD texture pack for a track: the original textures upscaled x4 with Real-ESRGAN (Upscayl),
with procedural photoreal detail per material class and per-texel reflectivity masks.

    tools\.venv\Scripts\python tools\hd_textures.py work\MAP1.scrm [--out DIR] [--detail 0..1]
        [--reflect 0|1] [--base-pack PACK] [--contact-sheet] [--classes-only] [--cache DIR]
        [--no-upscayl | --cpu-upscale] [--jobs N] [--upscayl DIR] [--model NAME] [--mlb FILE]

    --out DIR        where the pack goes (default: next to the .scrm). The engine loads
                     <track>_hd.* next to the .scrm it is given, so put (or hard-link) the
                     .scrm there too.
    --detail X       strength of the synthesised detail (default 0.6); 0 = none
    --reflect 0      no reflectivity masks: opaque materials keep alpha 255
                     (--detail 0 --reflect 0: the atlas pixels of the pre-detail tool)
    --base-pack P    upscaled base read from an existing plain HD pack (P = its .png, .bin or
                     stem, SCHD v1 or v2) instead of running the network: each HD rectangle and
                     its gutter exactly as they are. Materials the pack lacks are upscaled
                     bicubic (listed). With --detail 0 --reflect 0 the atlas pixels are P's.
    --contact-sheet  also write <track>_hd_classes_N.png: every material labelled with its class
    --classes-only   only classify and write the contact sheet (a few seconds)
    --cache DIR      keep the network inputs and outputs in DIR and reuse them while the
                     inputs are unchanged (compared by pixels)
    --full-res DIR   full-resolution sources <texBase>_<texSize>.png of halved textures (default:
                     <scrm stem>_fullres when it exists; tools/rally/export_rally.py writes it)
    --no-upscayl     never start the network: fail when neither --base-pack nor a valid
                     --cache provides the upscaled tiles
    --cpu-upscale   deterministic bicubic x4 base directly from source texels; no network,
                     GPU, cache or pre-generated pack. This is not Real-ESRGAN quality.
    --jobs N         worker processes for the per-material stage (default half the cores, max 8)
    --mlb FILE       the track's material file (<TRACK>.MLB of the extracted game, for example
                     work\extract\MAP1H\MAP1.MLB): it names the materials that take the
                     remaster's own class (hd_materials.DESIGN_CLASSES, by material index).
                     Without it every material keeps the rules' class (a warning says so).

Reads the materials used by the exported track (texBase, texSize of every textured vertex)
and the original atlas inside the .scrm, and writes:
    MAP1_hd.png   RGBA atlas (8192 wide) of the upscaled textures
    MAP1_hd.bin   'SCHD' v2: u32 version (2), scale, atlas width, height, count, then per
                  material 7 x u32: texBase, texSize, x, y, w, h (HD rectangle in the atlas), info
                  info bits 0..7  = class (hd_materials.CLASS_NAMES: 0 other, 1 asphalt,
                                    2 marking, 3 grass, 4 dirt, 5 concrete, 6 brick/stone,
                                    7 metal, 8 facade, 9 foliage, 10 sky/reflection, 11 sign,
                                    12 car, 13 wood)
                  info bit 8  (0x100) alpha holds coverage (material alpha-tested somewhere)
                  info bit 9  (0x200) alpha holds reflectivity (opaque material)
                  info bit 10 (0x400) some texel has reflectivity > 0
                  info bit 11 (0x800) procedural detail added
                  info bit 12 (0x1000) facade with window panes found (MAP1_hd_panes.png)
                  info bit 13 (0x2000) class not hd_materials.classify()'s: changed by its
                                    refine() rules, the remaster's own class of the material
                                    (DESIGN_CLASSES), or frame 0's class on a later frame
                  info bit 14 (0x4000) an animated texture (tools/flipbook.py): the entries of
                                    its frames 1..n-1 follow in sequence order (n-1 in bits
                                    16..23; the engine adds the frame to the material index)
                  (v1 = the same without the info word.)
    MAP1_hd_panes.png         8-bit mask in the atlas layout: 255 = window pane texel found
                              on a facade (left exactly as upscaled, alpha 255)
    MAP1_hd_materials.json    per material: SCHD index (frame 0 for an animation), class, info,
                              alpha meaning, HD rectangle, pane boxes in atlas texels,
                              max reflectivity, usage on the track
The pack is generated locally from the user's game data and is never redistributed.

HD atlas alpha convention (shared with feat/rt-reflections):
  * Materials drawn alpha-tested (vertex pattern 6, palette index 0 transparent): alpha is the
    coverage, 0 or 255 (threshold 128). Also when the same material is drawn opaque elsewhere
    (the rebuilt 3D plants: pattern 5 with the baked-shading bit 14 set).
  * Opaque materials: alpha = 255 - round(255 * reflectivity); 255 = not reflective. Here only
    polished metal reflects, 0.3 .. 0.4 (light unsaturated texels of metal walls, poles,
    panels; never on floors or lamps). Everything else stays 255: road, markings, kerbs,
    grass, dirt (the road only reflects when wet, a shader effect), walls, signs, car parts
    and the painted sky of car windows (ray-traced glass through pattern bit 15). Values
    >= 0.6 are glass and belong to tools/glass_textures.py (feat/rt-reflections), which runs
    on this tool's output: window panes and every texel in its glass colours are left
    exactly as upscaled here. The mips average alpha (box filter), so it stays a reflectivity.
    A reader that sees bit 0x100 must not use alpha as reflectivity.

Per texture: cut from the atlas (the original addresses base + v*256 + u, so a texture can
wrap past the end of a 256-texel row), pad with wrapped content (tiling stays seamless and
the network sees context), bleed colours into transparent texels (no dark fringes), upscale
colour and transparency mask separately, re-inject the original grain where the network
smoothed it away (flat areas only, edges stay clean), threshold the mask. Each HD rectangle
keeps a gutter of upscaled context around it for mipmapping.

Photoreal detail (tools/hd_materials.py): every material is classified from its texels and its
usage on the track (floor / wall / ceiling area, car parts, alpha test, texel density; then
refinement rules, or the remaster's own class for a few materials named by their index in the
track's .MLB), then relief-shaded periodic height fields per class (road aggregate
and cracks, worn paint, grass clumps, soil pebbles, concrete roughness, air holes and rain
streaks, rough stone and rock, brushed metal, wood grain, leaf clusters) modulate the upscaled
colour multiplicatively (hue kept), at the physical scale given by the texel density (fading
out below a few pixels), never on edges, lettering, lamps or glass colours (signs, painted sky
and car parts get none).
"""

import json
import multiprocessing
import os
import struct
import subprocess
import sys
import tempfile
import time

import numpy as np
from PIL import Image, ImageFilter

import hd_materials as hm

SCALE = 4
PAD = 8          # original texels of wrapped context around each texture
GUTTER = 16      # HD texels kept around each rectangle in the atlas (mips up to level 4)
ATLAS_W = 8192
DEFAULT_UPSCAYL = os.path.join(os.path.expanduser("~"), "Downloads", "upscayl-2.15.0-win", "resources")
DEFAULT_DETAIL = 0.6
FLAG_COVERAGE = 0x100      # SCHD v2 info bits, see above
FLAG_REFLECTIVITY = 0x200
FLAG_REFLECTIVE = 0x400
FLAG_DETAIL = 0x800
FLAG_PANES = 0x1000
FLAG_OVERRIDE = 0x2000
FLAG_FRAMES = 0x4000        # an animated texture (tools/flipbook.py): its frames 1..n-1 follow
                            # this entry in sequence order (bits 16..23: n - 1); the shader adds
                            # the frame to the material index
MAX_MATERIALS = 0x1FFF      # src/Scene.h kHdMaterialMask (index plus one)


VERTEX = np.dtype([("pos", "<f4", 3), ("normal", "<f4", 3), ("uv", "<f4", 2), ("color", "<u4"),
                   ("pattern", "<u4"), ("base", "<u4"), ("size", "<u4")])


def load_scrm(path, paint=None, *, paint_jobs=None):
    """-> mats {(texBase, texSize): alpha tested anywhere}, atlas, usage {key: stats}, frame sequences.
    usage: area (m^2) and the fractions of it on floors (normal up), ceilings, walls, car
    bodies, wheels; texels per m^2 (original resolution); alpha / mixed use."""
    with open(path, "rb") as stream:
        b = stream.read()
    if b[:4] != b"SCRM":
        raise SystemExit("not a .scrm file: " + path)
    nv, ni, np_, aw, ah, _ = struct.unpack_from("<6I", b, 8)
    o = 8 + 24 + 4 + 24
    parts = [struct.unpack_from("<4I", b, o + 64 * i + 32) for i in range(np_)]
    o += 64 * np_
    vtx = np.frombuffer(b, VERTEX, nv, o)
    o += 48 * nv
    tri = np.frombuffer(b, "<u4", ni, o).reshape(-1, 3)
    o += 4 * ni
    atlas = np.frombuffer(b, np.uint8, aw * ah * 4, o).reshape(ah, aw, 4)

    pattern = vtx["pattern"] & 0xFF
    pattern = np.where(pattern == 10, 6, pattern)  # waterfalls (tools/waterfalls.py): their rock, alpha-tested
    key = (vtx["base"].astype(np.uint64) << np.uint64(32)) | vtx["size"].astype(np.uint64)
    textured = (pattern == 5) | (pattern == 6)
    alpha_keys = set(np.unique(key[pattern == 6]).tolist())
    opaque_keys = set(np.unique(key[pattern == 5]).tolist())
    mats = {(int(k) >> 32, int(k) & 0xFFFFFFFF): int(k) in alpha_keys for k in np.unique(key[textured]).tolist()}

    # Per-triangle usage, keyed by the first vertex (a polygon shares one material).
    # A repair appends replacement faces and redirects the draw range.
    # Superseded triangles have no part. Counting them as track (kind 0)
    # turns car paint into scenery as the replacement surface changes.
    kind = np.full(len(tri), -1, np.int32)
    if paint is not None:
        import s1_paint
        paint_sources = s1_paint.material_owners(parts, tri.ravel(), vtx['base'], vtx['size'], textured)
    for start, count, k, _ in parts:
        kind[start // 3:(start + count) // 3] = k
    v0 = tri[:, 0]
    # Kinds 0 through 5 are rendered. Kind 6 carries collision positions only.
    sel = textured[v0] & (kind >= 0) & (kind <= 5)
    tri, kind, v0 = tri[sel], kind[sel], v0[sel]
    p = vtx["pos"]
    cr = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
    area = 0.5 * np.linalg.norm(cr, axis=1)
    ny = vtx["normal"][v0, 1]
    uv = vtx["uv"]
    e1, e2 = uv[tri[:, 1]] - uv[tri[:, 0]], uv[tri[:, 2]] - uv[tri[:, 0]]
    uv_area = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 65536.0  # fraction of the material
    keys, inv = np.unique(key[v0], return_inverse=True)
    inv = inv.ravel()

    def total(w):
        return np.bincount(inv, w, minlength=len(keys))

    a = total(area)
    sums = {"floor": total(area * (ny > 0.6)), "ceil": total(area * (ny < -0.6)),
            "wall": total(area * (np.abs(ny) < 0.4)), "car": total(area * ((kind == 1) | (kind >= 4))),
            "wheel": total(area * ((kind == 2) | (kind == 3)))}
    texels = total(uv_area)
    usage = {}
    for j, k in enumerate(keys.tolist()):
        mk = (k >> 32, k & 0xFFFFFFFF)
        w, h = (mk[1] & 0xFFFF) + 1, (mk[1] >> 16) + 1
        u = {name: float(s[j] / a[j]) if a[j] > 0 else 0.0 for name, s in sums.items()}
        u["area"] = float(a[j])
        u["texels_per_m2"] = float(texels[j] * w * h / a[j]) if a[j] > 0 else 0.0
        u["alpha"] = k in alpha_keys
        u["mixed"] = k in alpha_keys and k in opaque_keys
        usage[mk] = u
    # Animated textures (tools/flipbook.py): faces with colour alpha 253 point at their frame
    # table (a row at the end of the atlas); every frame becomes a material of its own with the
    # usage and alpha of frame 0.
    frames = {}
    col = vtx["color"]
    flip = ((col >> 24) == 253) & ((pattern == 5) | (pattern == 6)) & ((vtx["pattern"] & 0x4000) == 0)
    for k in np.unique(key[flip]).tolist():
        base, size = k >> 32, k & 0xFFFFFFFF
        c = int(col[np.nonzero(flip & (key == k))[0][0]])
        if np.any(col[flip & (key == k)] != c):
            raise ValueError('Inconsistent animated material vertex metadata')
        from flipbook import atlas_sequence
        seq = atlas_sequence(atlas, base, size, c)
        frames[(base, size)] = seq
        for fk in seq[1:]:
            mats.setdefault(fk, mats[(base, size)])
            usage.setdefault(fk, usage.get((base, size)))
    if paint is not None:
        stem = os.path.splitext(path)[0]
        layout = os.path.basename(stem).upper()
        # A different paint is a static choice. Keep its HD material independent of the scenery frame tables.
        animated = {key for sequence in frames.values() for key in sequence}
        if paint_jobs is not None:
            paint_jobs.update((model, True) for model in paint_sources.values() if model is not None)
        for original, alternate in s1_paint.read(paint, layout, aw, ah, stem + '_cockpit.bin'):
            if (paint_sources.get(original) is None or original not in usage
                    or original in animated or alternate in animated):
                raise ValueError('Second paint does not match the scene car')
            mats.setdefault(alternate, mats[original])
            usage.setdefault(alternate, usage[original])
            if paint_jobs is not None:
                # Count the owning model even when two mappings share the same destination.
                paint_jobs.add((paint_sources[original], False))
    return mats, atlas, usage, frames


def cut(atlas, base, size):
    w, h = (size & 0xFFFF) + 1, (size >> 16) + 1
    flat = atlas.reshape(-1, 4)
    v, u = np.mgrid[0:h, 0:w]
    addr = np.minimum(base + v * 256 + u, flat.shape[0] - 1)
    return flat[addr]  # h x w x 4


def bleed(rgba, iterations=24):
    """Fills transparent texels with the average of their opaque neighbours, outward."""
    rgb = rgba[..., :3].astype(np.float32)
    known = rgba[..., 3] > 0
    if known.all() or not known.any():
        return rgb
    for _ in range(iterations):
        acc = np.zeros_like(rgb)
        cnt = np.zeros(known.shape, np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                k = np.roll(np.roll(known, dy, 0), dx, 1)
                acc += np.roll(np.roll(rgb, dy, 0), dx, 1) * k[..., None]
                cnt += k
        grow = (~known) & (cnt > 0)
        rgb[grow] = acc[grow] / cnt[grow][:, None]
        known = known | grow
        if known.all():
            break
    return rgb


def wrap_pad(img, p):
    return np.pad(img, ((p, p), (p, p)) + ((0, 0),) * (img.ndim - 2), mode="wrap")


def reinject(orig_rgb, up_rgb, amount=0.8):
    """Adds back the original's fine grain that the network removed, in flat areas only."""
    o = Image.fromarray(orig_rgb.astype(np.uint8))
    bic = o.resize((o.width * SCALE, o.height * SCALE), Image.BICUBIC)
    bicf = np.asarray(bic).astype(np.float32)
    hf = bicf - np.asarray(bic.filter(ImageFilter.GaussianBlur(3))).astype(np.float32)
    up = up_rgb.astype(np.float32)
    kept = up - np.asarray(Image.fromarray(up_rgb.astype(np.uint8)).filter(ImageFilter.GaussianBlur(3))).astype(np.float32)
    gray = Image.fromarray(up_rgb.astype(np.uint8)).convert("L")
    edges = np.asarray(gray.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.GaussianBlur(2))).astype(np.float32)
    weight = np.clip(1.0 - edges / 24.0, 0.0, 1.0)[..., None]
    return np.clip(up + amount * weight * (hf - kept), 0, 255)


def run_upscayl(upscayl, model, src, dst):
    exe = os.path.join(upscayl, "bin", "upscayl-bin.exe")
    cmd = [exe, "-i", src, "-o", dst, "-s", str(SCALE), "-m", os.path.join(upscayl, "models"),
           "-n", model, "-f", "png", "-g", "0"]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise SystemExit("upscayl failed (%d): %s" % (r.returncode, r.stderr.decode(errors="replace")[-400:]))


def pack(sizes):
    """Shelf packing, tallest first. sizes: list of (w, h) incl. gutters -> positions, height."""
    order = sorted(range(len(sizes)), key=lambda i: -sizes[i][1])
    pos = [None] * len(sizes)
    x = y = shelf = 0
    for i in order:
        w, h = sizes[i]
        if x + w > ATLAS_W:
            x, y, shelf = 0, y + shelf, 0
        pos[i] = (x, y)
        x += w
        shelf = max(shelf, h)
    return pos, y + shelf


def _frame_only(frames):
    """Tiles emitted only in a sequence, with no first-frame record of their own."""
    return {fk for seq in frames.values() for fk in seq[1:]} - frames.keys()


def validate_animations(scrm_path, table_path, metadata, atlas_size, paint=None, *, paint_jobs=None):
    """Check a generated S1 SCHD v2 against the scene, decoded sidecar and PNG size.

    The shader adds the current frame to the first record for each animated key.
    Every frame needs its own record, including repeats that reuse a rectangle.
    Return the number of animated materials (zero for a static scene). When
    requested, report (model, automatic) pairs after validating the HD keys.
    """
    try:
        coverage = set() if paint_jobs is not None else None
        mats, _, _, frames = load_scrm(os.fspath(scrm_path), paint, paint_jobs=coverage)
        with open(table_path, "rb") as stream:
            data = stream.read(24 + MAX_MATERIALS * 28 + 1)
    except (OSError, SystemExit, struct.error, IndexError, OverflowError) as error:
        raise ValueError("Invalid generated scene or HD material table") from error
    if len(data) < 24:
        raise ValueError("Truncated HD table header")
    magic, version, scale, width, height, count = struct.unpack_from("<4s5I", data)
    if (magic, version, scale) != (b"SCHD", 2, SCALE) or not 0 < count <= MAX_MATERIALS or len(data) != 24 + count * 28:
        raise ValueError("Invalid HD table header or material count")
    track = os.path.splitext(os.path.basename(scrm_path))[0].upper()
    if (not isinstance(metadata, dict) or metadata.get("format") != "SCHD-materials" or metadata.get("version") != 1
            or metadata.get("track") != track or metadata.get("atlas") != track + "_hd.png"
            or metadata.get("scale") != scale or metadata.get("atlas_size") != [width, height]
            or atlas_size not in ((width, height), [width, height])):
        raise ValueError("HD metadata or atlas dimensions differ from the track's table")
    roots = sorted(mats.keys() - _frame_only(frames))
    materials = metadata.get("materials")
    if (not isinstance(materials, list) or len(materials) != len(roots)
            or count != len(roots) + sum(len(seq) - 1 for seq in frames.values())):
        raise ValueError("HD materials do not cover the scene and its frames")

    # The S1 recipe scales each distinct source tile once and packs in sorted key order.
    keys = sorted(mats)
    sizes = [(((size & 0xFFFF) + 1) * scale + 2 * GUTTER, ((size >> 16) + 1) * scale + 2 * GUTTER)
             for _, size in keys]
    positions, packed_height = pack(sizes)
    if (width, height) != (ATLAS_W, (packed_height + 3) & ~3) or height > 16384 or any(w > width for w, _ in sizes):
        raise ValueError("HD atlas dimensions do not match the scene")
    rects = {key: (x + GUTTER, y + GUTTER, w - 2 * GUTTER, h - 2 * GUTTER)
             for key, (x, y), (w, h) in zip(keys, positions, sizes)}
    index = 0
    tile_info = {}
    for key, material in zip(roots, materials):
        seq = frames.get(key, (key,))
        if key in tile_info:
            raise ValueError("An earlier HD frame shadows an animated material")
        flags = FLAG_FRAMES | ((len(seq) - 1) << 16) if key in frames else 0
        for offset, frame in enumerate(seq):
            row = struct.unpack_from("<7I", data, 24 + index * 28)
            info = row[6]
            if row[:2] != frame or row[2:6] != rects[frame] or info & ~0x3FFF != (0 if offset else flags):
                raise ValueError("HD frame order, rectangle or animation flags differ from the scene")
            tile = tile_info.setdefault(frame, info & 0x3FFF)
            if tile != info & 0x3FFF or bool(info & FLAG_COVERAGE) != mats[frame] or tile & 255 != tile_info[key] & 255:
                raise ValueError("Inconsistent HD frame coverage, class or repeated material")
            if offset == 0 and (not isinstance(material, dict) or material.get("index") != index
                                or material.get("info") != info or material.get("rect") != list(row[2:6])
                                or (material.get("base"), material.get("size")) != key):
                raise ValueError("HD metadata does not identify its first frame")
            index += 1
    if paint_jobs is not None:
        paint_jobs.update(coverage)
    return len(frames)


def option(args, name, default):
    return args[args.index(name) + 1] if name in args else default


def cache_valid(dirs, inputs):
    """True when the cache holds exactly these network inputs (same pixels) and an output for
    each one."""
    for d in ("rgb", "mask"):
        have = set(os.listdir(dirs[d])) if os.path.isdir(dirs[d]) else set()
        if have != {name for (k, name) in inputs if k == d}:
            return False
    for (d, name), img in inputs.items():
        if not os.path.exists(os.path.join(dirs[d + "_up"], name)):
            return False
        old = np.asarray(Image.open(os.path.join(dirs[d], name)))
        if old.shape != img.shape or not np.array_equal(old, img):
            return False
    return True


def read_pack(path):
    """An existing HD pack (v1 or v2; path = its .png, .bin or stem) -> (RGBA atlas, {key: rect})."""
    stem = path[:-4] if path.lower().endswith((".png", ".bin")) else path
    b = open(stem + ".bin", "rb").read()
    if b[:4] != b"SCHD":
        raise SystemExit("not an HD pack: " + stem + ".bin")
    version, scale, w, h, n = struct.unpack_from("<5I", b, 4)
    if version not in (1, 2) or scale != SCALE:
        raise SystemExit("HD pack %s: version %d, scale %d not supported" % (stem, version, scale))
    rs = 6 if version == 1 else 7
    rects = {}
    for i in range(n):
        r = struct.unpack_from("<%dI" % rs, b, 24 + 4 * rs * i)
        rects[(r[0], r[1])] = tuple(r[2:6])
    img = np.asarray(Image.open(stem + ".png").convert("RGBA"))
    if img.shape[:2] != (h, w):
        raise SystemExit("HD pack %s.png: %dx%d, the .bin says %dx%d" % (stem, img.shape[1], img.shape[0], w, h))
    return img, rects


def from_pack(patlas, rect, w, h):
    """Padded HD tile (PAD * SCALE texels around, RGBA uint8) from a pack: the HD rectangle and
    its gutter exactly as they are, the wrapped rectangle beyond. None if the size differs."""
    x, y, rw, rh = rect
    if (rw, rh) != (w * SCALE, h * SCALE) or x < GUTTER or y < GUTTER:
        return None
    P, g = PAD * SCALE, GUTTER
    t = wrap_pad(patlas[y:y + rh, x:x + rw], P).copy()
    t[P - g:P + rh + g, P - g:P + rw + g] = patlas[y - g:y + rh + g, x - g:x + rw + g]
    return t


def bicubic_up(img):
    im = Image.fromarray(img)
    return np.asarray(im.resize((im.width * SCALE, im.height * SCALE), Image.BICUBIC))


def build_tile(job):
    """One material (runs in a worker process): analysis, detail, alpha -> tile with gutter."""
    rgba, alpha = job["rgba"], job["alpha"]
    # A given class: frame 0's for a later frame of an animated texture, or the remaster's own.
    mat = hm.Material(job["key"], rgba, alpha, job["usage"], job["fixed"])
    up = job["up"].astype(np.float32)
    if job["grain"] is not None:
        # Network output: re-inject grain on the padded image so the gutter matches the inside.
        up = reinject(job["grain"], up)
    up, refl, pane = hm.synthesize(mat, up, SCALE, PAD * SCALE, job["detail"])
    h, w = rgba.shape[:2]
    g0 = PAD * SCALE - GUTTER
    W, H = w * SCALE + 2 * GUTTER, h * SCALE + 2 * GUTTER
    tile = np.zeros((H, W, 4), np.uint8)
    tile[..., :3] = up[g0:g0 + H, g0:g0 + W].astype(np.uint8)
    info = mat.cls | (FLAG_OVERRIDE if mat.overridden else 0)
    if job["detail"] > 0 and mat.cls not in hm.NO_DETAIL:
        info |= FLAG_DETAIL
    if alpha and job["mask"] is not None:
        tile[..., 3] = np.where(job["mask"][g0:g0 + H, g0:g0 + W] >= 128, 255, 0)
        info |= FLAG_COVERAGE
    elif job["reflect"]:
        r = np.clip(refl[g0:g0 + H, g0:g0 + W], 0.0, hm.METAL_MAX)  # never in the glass range
        tile[..., 3] = 255 - np.round(255.0 * r).astype(np.uint8)
        info |= FLAG_REFLECTIVITY | (FLAG_REFLECTIVE if (tile[..., 3] < 255).any() else 0)
    else:
        tile[..., 3] = 255
    panes = None
    if pane is not None and pane.any():
        panes = np.where(pane[g0:g0 + H, g0:g0 + W], 255, 0).astype(np.uint8)
        info |= FLAG_PANES
    core_alpha = tile[GUTTER:-GUTTER, GUTTER:-GUTTER, 3]
    return {"i": job["i"], "tile": tile, "panes": panes, "info": info, "cls": mat.cls,
            "boxes": mat.pane_boxes, "texels_per_m": mat.texels_per_m,
            "max_refl": float(1.0 - core_alpha.min() / 255.0) if info & FLAG_REFLECTIVITY else 0.0}


def main(*, upscale_runner=None, upscaler_identity=None, argv=None):
    args = sys.argv[1:] if argv is None else argv
    upscale_runner = upscale_runner or run_upscayl
    if not args or args[0].startswith("-"):
        print(__doc__)
        return 1
    scrm = args[0]
    upscayl = option(args, "--upscayl", DEFAULT_UPSCAYL)
    model = option(args, "--model", "upscayl-standard-4x")
    detail = float(np.clip(float(option(args, "--detail", DEFAULT_DETAIL)), 0.0, 1.0))
    reflect = option(args, "--reflect", "1") != "0"
    base_pack = option(args, "--base-pack", None)
    cache = option(args, "--cache", None)
    cpu_upscale = "--cpu-upscale" in args
    if cpu_upscale and (base_pack or cache or "--upscayl" in args or "--model" in args):
        raise SystemExit('--cpu-upscale cannot be combined with a pack, cache or GPU model')
    njobs = max(1, int(option(args, "--jobs", max(1, min(8, (os.cpu_count() or 2) // 2)))))
    track = os.path.splitext(os.path.basename(scrm))[0].upper()
    out_dir = option(args, "--out", os.path.dirname(os.path.abspath(scrm)))
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.join(out_dir, track + "_hd")
    t0 = time.time()
    mats, atlas, usage, frames = load_scrm(scrm, option(args, "--paint", None))
    keys = sorted(mats)
    print("%s: %d textured materials" % (scrm, len(keys)))
    # The remaster's own classes of some materials, named by their index in the track's .MLB.
    mlb_path = option(args, "--mlb", None)
    mlb = open(mlb_path, "rb").read() if mlb_path else None
    if mlb is None and hm.DESIGN_CLASSES.get(track):
        print("  WARNING: no --mlb: the remaster's own classes of %d materials of %s are not applied"
              % (sum(len(v) for v in hm.DESIGN_CLASSES[track].values()), track))
    fixes = hm.design_classes(track, mlb)
    # Full-resolution sources (tools/rally/export_rally.py): textures halved to fit the 16384-row
    # atlas, as <texBase>_<texSize>.png in <scrm stem>_fullres. They are upscaled instead of the
    # atlas texels, so their HD rectangle is x4 of the original (the shader maps uv to any rectangle).
    fullres_dir = option(args, "--full-res", os.path.splitext(os.path.abspath(scrm))[0] + "_fullres")
    fullres = {k: os.path.join(fullres_dir, "%d_%d.png" % k) for k in keys
               if os.path.exists(os.path.join(fullres_dir, "%d_%d.png" % k))}
    if fullres:
        print("  %d material(s) from full-resolution sources in %s" % (len(fullres), fullres_dir))

    def material_texels(key):
        if key in fullres:
            return np.asarray(Image.open(fullres[key]).convert("RGBA"))
        return cut(atlas, *key)

    if "--contact-sheet" in args or "--classes-only" in args:
        analysis = [hm.Material(k, cut(atlas, *k), mats[k], usage.get(k), fixes.get(k)) for k in keys]
        counts = np.bincount([a.cls for a in analysis], minlength=len(hm.CLASS_NAMES))
        print("  classes: " + ", ".join("%s %d" % (n, c) for n, c in zip(hm.CLASS_NAMES, counts) if c))
        items = [(a.rgba, a.cls, ("%d %dx%d%s" % (i, a.f["w"], a.f["h"], " *override" if a.overridden else ""),
                                  "F%.0f W%.0f C%.0f %s%.0fm2" % (100 * a.usage["floor"], 100 * a.usage["wall"],
                                                                 100 * a.usage["ceil"], "A " if a.alpha_tested else "",
                                                                 a.usage["area"])))
                 for i, a in enumerate(analysis)]
        for p in hm.contact_sheet(stem + "_classes", items):
            print("  " + p)
        if "--classes-only" in args:
            return 0

    # Animated textures (tools/flipbook.py): their frames are materials too and take the class
    # of frame 0 (no detail flicker between frames); passed to the workers per key.
    forced = {}
    for k0, seq in frames.items():
        cls0 = hm.Material(k0, cut(atlas, *k0), mats[k0], usage.get(k0), fixes.get(k0)).cls
        for fk in seq:
            forced[fk] = cls0
    if frames:
        print("  %d animated material(s), %d frame materials" % (len(frames), sum(len(set(s)) - 1 for s in frames.values())))

    # Upscaled base: an existing plain pack, the network cache, or the network.
    with tempfile.TemporaryDirectory(prefix="schd_") as tmp:
        root = cache or tmp
        dirs = {n: os.path.join(root, n) for n in ("rgb", "mask", "rgb_up", "mask_up")}
        originals = {}
        patlas, prects, fallback = None, {}, []
        if cpu_upscale:
            source = "cpu-bicubic"
            print("  deterministic CPU bicubic base from source texels (no GPU or cache)")
        elif base_pack:
            patlas, prects = read_pack(base_pack)
            source = "pack"
            print("  upscaled base from the pack %s" % base_pack)
        else:
            source = "network"
            inputs = {}  # (dir, name) -> network input pixels
            for i, (base, size) in enumerate(keys):
                rgba = material_texels((base, size))
                rgb = bleed(rgba) if mats[(base, size)] else rgba[..., :3].astype(np.float32)
                originals[i] = rgb
                inputs[("rgb", "%04d.png" % i)] = wrap_pad(rgb, PAD).astype(np.uint8)
                if mats[(base, size)]:
                    m = wrap_pad((rgba[..., 3] > 0).astype(np.uint8) * 255, PAD)
                    inputs[("mask", "%04d.png" % i)] = np.repeat(m[..., None], 3, -1)
            # --cache DIR keeps the network's output: reused while the inputs are unchanged.
            if cache and cache_valid(dirs, inputs):
                print("  upscaled tiles from the cache %s" % cache)
            elif "--no-upscayl" in args:
                raise SystemExit("the upscaled tiles need Upscayl (no valid --cache, no --base-pack) "
                                 "and --no-upscayl was given")
            else:
                for d in dirs.values():
                    if os.path.isdir(d):
                        for name in os.listdir(d):
                            os.remove(os.path.join(d, name))
                    os.makedirs(d, exist_ok=True)
                for (d, name), img in inputs.items():
                    Image.fromarray(img).save(os.path.join(dirs[d], name))
                print("  upscaling colour (%s)..." % model)
                upscale_runner(upscayl, model, dirs["rgb"], dirs["rgb_up"])
                if os.listdir(dirs["mask"]):
                    print("  upscaling transparency masks...")
                    upscale_runner(upscayl, model, dirs["mask"], dirs["mask_up"])

        def jobs():
            # Largest first: the pool stays busy to the end.
            def area(i):
                return ((keys[i][1] & 0xFFFF) + 1) * ((keys[i][1] >> 16) + 1)
            for i in sorted(range(len(keys)), key=lambda i: -area(i)):
                key = keys[i]
                rgba = material_texels(key)
                alpha = mats[key]
                h, w = rgba.shape[:2]
                job = {"i": i, "key": key, "rgba": rgba, "alpha": alpha, "usage": usage.get(key),
                       "detail": detail, "reflect": reflect, "grain": None, "mask": None,
                       "fixed": forced.get(key, fixes.get(key))}
                t = from_pack(patlas, prects[key], w, h) if source == "pack" and key in prects else None
                if t is not None:
                    job["up"] = t[..., :3]
                    job["mask"] = t[..., 3] if alpha else None
                elif source == "network":
                    job["up"] = np.asarray(Image.open(os.path.join(dirs["rgb_up"], "%04d.png" % i)).convert("RGB"))
                    job["grain"] = wrap_pad(originals[i], PAD)
                    mp = os.path.join(dirs["mask_up"], "%04d.png" % i)
                    if alpha and os.path.exists(mp):
                        job["mask"] = np.asarray(Image.open(mp).convert("L"))
                else:  # Explicit CPU mode, or a material absent from a supplied base pack.
                    if source == "pack":
                        fallback.append(i)
                    rgb = bleed(rgba) if alpha else rgba[..., :3].astype(np.float32)
                    job["up"] = bicubic_up(wrap_pad(rgb, PAD).astype(np.uint8))
                    job["grain"] = wrap_pad(rgb, PAD)
                    if alpha:
                        job["mask"] = bicubic_up(wrap_pad((rgba[..., 3] > 0).astype(np.uint8) * 255, PAD))
                yield job

        t1 = time.time()
        print("  detail %.2f, reflectivity masks %s, %d worker(s)..." % (detail, "on" if reflect else "off", njobs))
        results = [None] * len(keys)
        if njobs == 1:
            for job in jobs():
                r = build_tile(job)
                results[r["i"]] = r
        else:
            with multiprocessing.Pool(njobs) as pool:
                for r in pool.imap_unordered(build_tile, jobs(), chunksize=1):
                    results[r["i"]] = r
        t2 = time.time()
    if fallback:
        print("  %d material(s) not in the base pack, upscaled bicubic: %s" % (
            len(fallback), ", ".join("%d" % i for i in sorted(fallback))))

    tiles = [r["tile"] for r in results]
    pos, height = pack([(t.shape[1], t.shape[0]) for t in tiles])
    height = (height + 3) & ~3
    out = np.zeros((height, ATLAS_W, 4), np.uint8)
    panes = np.zeros((height, ATLAS_W), np.uint8)
    records, meta = [], []
    rect_of, info_of = {}, {}
    for i, ((base, size), r, (x, y)) in enumerate(zip(keys, results, pos)):
        t = r["tile"]
        rect_of[(base, size)] = (x + GUTTER, y + GUTTER, t.shape[1] - 2 * GUTTER, t.shape[0] - 2 * GUTTER)
        info_of[(base, size)] = r["info"]
    frame_only = _frame_only(frames)
    for (base, size), r, (x, y) in zip(keys, results, pos):
        t = r["tile"]
        out[y:y + t.shape[0], x:x + t.shape[1]] = t
        if r["panes"] is not None:
            panes[y:y + t.shape[0], x:x + t.shape[1]] = r["panes"]
        rect = rect_of[(base, size)]
        if (base, size) in frame_only:
            continue  # written after its frame 0, in sequence order
        index = len(records)  # held frames repeat a record while sharing the same tile
        seq = frames.get((base, size))
        if seq:
            records.append((base, size) + rect + (r["info"] | FLAG_FRAMES | ((len(seq) - 1) << 16),))
            for fk in seq[1:]:
                records.append(fk + rect_of[fk] + (info_of[fk],))
        else:
            records.append((base, size) + rect + (r["info"],))
        u = usage.get((base, size)) or hm.DEFAULT_USAGE
        meta.append({
            "index": index, "base": base, "size": size, "w": (size & 0xFFFF) + 1, "h": (size >> 16) + 1,
            "rect": list(rect), "class": hm.CLASS_NAMES[r["cls"]], "class_id": r["cls"], "info": records[index][6],
            "alpha": "coverage" if r["info"] & FLAG_COVERAGE else
                     ("reflectivity" if r["info"] & FLAG_REFLECTIVITY else "opaque"),
            "facade": r["cls"] == hm.FACADE,
            "override": bool(r["info"] & FLAG_OVERRIDE),
            "max_reflectivity": round(r["max_refl"], 3),
            "panes": [[rect[0] + x0 * SCALE, rect[1] + y0 * SCALE, (x1 - x0 + 1) * SCALE, (y1 - y0 + 1) * SCALE]
                      for (x0, y0, x1, y1) in r["boxes"]],
            "pane_texels": int((r["panes"][GUTTER:-GUTTER, GUTTER:-GUTTER] > 0).sum()) if r["panes"] is not None else 0,
            "usage": {"floor": round(u["floor"], 3), "wall": round(u["wall"], 3), "ceil": round(u["ceil"], 3),
                      "car": round(u["car"] + u["wheel"], 3), "area_m2": round(u["area"], 2),
                      "texels_per_m": round(r["texels_per_m"], 2), "alpha_tested": bool(u["alpha"])},
        })
    Image.fromarray(out, "RGBA").save(stem + ".png", compress_level=3)
    with open(stem + ".bin", "wb") as f:
        f.write(b"SCHD" + struct.pack("<5I", 2, SCALE, ATLAS_W, height, len(records)))
        for rec in records:
            f.write(struct.pack("<7I", *rec))
    Image.fromarray(panes, "L").save(stem + "_panes.png", compress_level=6)
    with open(stem + "_materials.json", "w") as f:
        json.dump({"format": "SCHD-materials", "version": 1, "track": track, "scale": SCALE,
                   "atlas": os.path.basename(stem) + ".png", "atlas_size": [ATLAS_W, height],
                   "pane_mask": os.path.basename(stem) + "_panes.png", "detail": detail,
                   "base": (("pack " + os.path.basename(base_pack)) if base_pack else
                            ("realesrgan" if source == "network" and upscaler_identity else source)),
                   "upscaler": upscaler_identity,
                   "classes": hm.CLASS_NAMES, "materials": meta}, f, indent=1)
    counts = np.bincount([r["cls"] for r in results], minlength=len(hm.CLASS_NAMES))
    print("  classes: " + ", ".join("%s %d" % (n, c) for n, c in zip(hm.CLASS_NAMES, counts) if c))
    reflective = sum(1 for r in results if r["info"] & FLAG_REFLECTIVE)
    with_panes = sum(1 for r in results if r["info"] & FLAG_PANES)
    print("  %s.png: %dx%d (%.1f Mtexel), %d materials, %d with reflective texels, %d facades with panes" % (
        stem, ATLAS_W, height, ATLAS_W * height / 1e6, len(records), reflective, with_panes))
    print("  time: %.1f s (base %.1f s, detail %.1f s, write %.1f s)" % (
        time.time() - t0, t1 - t0, t2 - t1, time.time() - t2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
