"""Content pack builder: checks a contributor pack (pack.json + licence + glTF models) and
converts it to the engine's runtime format (.scpk, see scpk.py and src/ContentPack.cpp).

    python tools/content/pack_build.py PACK_DIR|PACK.zip [-o OUT.scpk] [--check-only] [--report R.json]
    python tools/content/pack_build.py --all CONTENT_DIR [--out-dir DIR]

Default output: <content root>/build/<cars|tracks>/<id>.scpk, where the content root is the
folder holding cars/ and tracks/ (else next to the pack). The engine finds the car packs of a
track pack in ../cars/ next to it. Every build is read back and compared with what was written
(round trip), unless --no-verify.

The rules (axes, units, names, budgets, licences) are documented in docs/CONTRIBUTING_CONTENT.md.
Exit code: 0 = built (warnings allowed), 1 = errors (nothing written), 2 = usage.
"""

import argparse
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import zipfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import gltf_io as gl  # noqa: E402
import scpk  # noqa: E402

BUILDER = "tools/content/pack_build.py 1"
KMH_PER_MS = 256.0 * 340.0 / 21000.0  # the engine's speedometer (src/ScreamerScene.cpp kKmhPerMs)
GRAVITY = 9.81
MAX_SLOTS = 10                        # cars in a race (src/ScreamerScene.cpp kMaxCars)
DECAL_LAYER = 4                       # depth layer of decals (vertex pattern bits 8..13)
LANE_BLEND_OUT = 150.0                # m after the grid slot over which a car joins the line
LANE_BLEND_IN = 120.0                 # m before its slot over which it moves back to its lane
PATH_STEP = 1.0                       # m between path points

# Files in the original game's formats (and the engine's exports of them) never belong in a pack.
FORBIDDEN_EXT = {".3dx", ".raw", ".spl", ".dtr", ".pcx", ".pkc", ".mrk", ".mlb", ".col", ".unr", ".smg",
                 ".mmp", ".bck", ".hmp", ".spr", ".fnt", ".bnk", ".drc", ".dat", ".tab", ".scrm"}
# Licences a pack can be included under (owner decision 2026-12-04): open and non-commercial ones fit the project
# (itself non-commercial); GPL (meant for code) and ND licences do not.
FREE_LICENSES = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "CC-BY-NC-4.0", "CC-BY-NC-SA-4.0", "MIT", "Apache-2.0",
                 "BSD-2-Clause", "BSD-3-Clause", "Zlib", "Unlicense", "OFL-1.1"}
SUPPORTED_EXTENSIONS = {"KHR_materials_unlit", "KHR_texture_transform"}

BUDGET = {
    "car": {"triangles_warn": 25000, "triangles_max": 60000, "wheel_triangles_max": 6000, "layers_max": 16},
    "track": {"triangles_warn": 1500000, "triangles_max": 3000000, "layers_max": 64},
}

SCHEMA_COMMON = {
    "format": (str, True), "format_version": (int, True), "type": (str, True), "id": (str, True),
    "name": (str, True), "version": (str, True), "author": (str, True), "license": (str, True),
    "license_file": (str, True), "original_work": (bool, True), "description": (str, False),
    "credits": (list, False), "homepage": (str, False), "car": (dict, False), "track": (dict, False),
}
SCHEMA_CAR = {
    "model": (str, True), "forward": (str, False), "dimensions": (dict, False), "wheels": (dict, True),
    "lamps": (dict, False), "handling": (dict, False), "texture_size": (int, False),
}
SCHEMA_TRACK = {
    "model": (str, True), "road_prefixes": (list, False), "decal_prefixes": (list, False),
    "racing_lines": (list, True), "start_grid": (dict, True), "sky": (dict, False), "laps": (int, False),
    "texture_size": (int, False),
}
HANDLING = {  # key: (default, min, max)
    "top_speed_kmh": (250.0, 120.0, 400.0), "grip_g": (2.2, 1.0, 4.0), "acceleration": (1.0, 0.5, 2.0),
    "braking": (1.0, 0.5, 2.0), "mass_kg": (1200.0, 400.0, 4000.0),
}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_]{2,39}$")


class BuildError(Exception):
    """A problem that stops the build (already recorded in the report)."""


class Report:
    def __init__(self, source):
        self.source = source
        self.errors, self.warnings, self.notes = [], [], []
        self.stats = {}

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)

    def note(self, msg):
        self.notes.append(msg)

    def fatal(self, msg):
        self.errors.append(msg)
        raise BuildError(msg)

    def text(self):
        out = ["pack %s" % self.source]
        for k, v in self.stats.items():
            out.append("  %-22s %s" % (k, v))
        out += ["  note: " + m for m in self.notes]
        out += ["  WARNING: " + m for m in self.warnings]
        out += ["  ERROR: " + m for m in self.errors]
        out.append("  result: %s (%d errors, %d warnings)" % ("FAILED" if self.errors else "OK", len(self.errors),
                                                            len(self.warnings)))
        return "\n".join(out)

    def as_dict(self):
        return {"source": self.source, "ok": not self.errors, "errors": self.errors, "warnings": self.warnings,
                "notes": self.notes, "stats": self.stats}


# ---- manifest -------------------------------------------------------------------------------

def check_schema(obj, schema, where, rep):
    for key, (typ, required) in schema.items():
        if key not in obj:
            if required:
                rep.error("%s: missing \"%s\"" % (where, key))
            continue
        val = obj[key]
        ok = isinstance(val, typ) and not (typ is int and isinstance(val, bool))
        if typ is float:
            ok = isinstance(val, (int, float)) and not isinstance(val, bool)
        if not ok:
            rep.error("%s: \"%s\" must be a %s" % (where, key, typ.__name__))
    for key in obj:
        if key not in schema:
            rep.warn("%s: unknown key \"%s\" (ignored; typo?)" % (where, key))


def pack_path(pack_dir, rel, what, rep, required=True):
    """Resolves a manifest path: relative, inside the pack, existing."""
    if not isinstance(rel, str) or not rel:
        rep.error("%s: path missing" % what)
        return None
    norm = rel.replace("\\", "/")
    if os.path.isabs(rel) or norm.startswith("/") or ":" in norm.split("/")[0] or ".." in norm.split("/"):
        rep.error("%s: \"%s\" must be a relative path inside the pack" % (what, rel))
        return None
    full = os.path.normpath(os.path.join(pack_dir, norm))
    if not os.path.isfile(full):
        if required:
            rep.error("%s: file not found: %s" % (what, rel))
        return None
    return full


def check_manifest(m, pack_dir, rep):
    check_schema(m, SCHEMA_COMMON, "pack.json", rep)
    if m.get("format") != "openscreamer-pack":
        rep.fatal("pack.json: \"format\" must be \"openscreamer-pack\"")
    if m.get("format_version") != 1:
        rep.fatal("pack.json: format_version %r is not supported (this builder reads 1)" % m.get("format_version"))
    kind = m.get("type")
    if kind not in ("car", "track"):
        rep.fatal("pack.json: \"type\" must be \"car\" or \"track\"")
    if not isinstance(m.get(kind), dict):
        rep.fatal("pack.json: a %s pack needs a \"%s\" section" % (kind, kind))
    other = "track" if kind == "car" else "car"
    if other in m:
        rep.error("pack.json: a %s pack must not have a \"%s\" section (one pack, one thing)" % (kind, other))
    check_schema(m[kind], SCHEMA_CAR if kind == "car" else SCHEMA_TRACK, kind, rep)
    pid = m.get("id", "")
    if not isinstance(pid, str) or not ID_RE.match(pid):
        rep.error("pack.json: id %r must be 3-40 characters a-z, 0-9, _ (starting with a letter or digit)" % pid)
    elif os.path.basename(os.path.normpath(pack_dir)) not in (pid, "pack") and not pack_dir.startswith(
            tempfile.gettempdir()):
        rep.warn("pack folder name %r differs from the id %r" % (os.path.basename(os.path.normpath(pack_dir)), pid))
    if isinstance(m.get("name"), str) and not 1 <= len(m["name"]) <= 48:
        rep.error("pack.json: name must be 1-48 characters")
    if m.get("original_work") is not True:
        rep.error("pack.json: \"original_work\" must be true: packs contain only original work (nothing taken "
                  "or traced from Screamer or any other game)")
    lic = m.get("license", "")
    if isinstance(lic, str):
        if "NC" in lic.split("-") or "ND" in lic.split("-"):
            rep.warn("licence %s forbids commercial use or changes: the pack cannot be shipped with the project "
                     "(it still builds for personal use)" % lic)
        elif lic not in FREE_LICENSES:
            rep.warn("licence %r is not in the list of accepted licences (%s)" % (lic, ", ".join(sorted(FREE_LICENSES))))
    lf = pack_path(pack_dir, m.get("license_file"), "license_file", rep)
    if lf and os.path.getsize(lf) < 20:
        rep.error("license_file %s is (nearly) empty" % m.get("license_file"))
    for k, c in enumerate(m.get("credits", []) or []):
        if not isinstance(c, dict) or not all(isinstance(c.get(f), str) for f in ("what", "author", "license")):
            rep.error("credits[%d]: needs \"what\", \"author\" and \"license\" (and \"url\" if any)" % k)
    return kind


def scan_files(pack_dir, used, rep):
    """Forbidden formats, unreferenced files, total size."""
    total = 0
    unused = []
    for root, _, files in os.walk(pack_dir):
        for f in files:
            full = os.path.normpath(os.path.join(root, f))
            total += os.path.getsize(full)
            ext = os.path.splitext(f)[1].lower()
            rel = os.path.relpath(full, pack_dir).replace("\\", "/")
            if ext in FORBIDDEN_EXT or f.lower().endswith(("_hd.png", "_hd.bin")):
                rep.error("%s: files in the original game's formats (or exported from it) are not allowed" % rel)
            elif full not in used and f.lower() not in ("pack.json", "readme.md", "readme.txt", "changelog.md") \
                    and not f.lower().startswith(("license", "licence", "copying")):
                unused.append(rel)
    if unused:
        rep.warn("files not used by the pack: %s" % ", ".join(sorted(unused)[:12]) + (" ..." if len(unused) > 12 else ""))
    rep.stats["pack size"] = "%.1f MB" % (total / 1048576.0)
    if total > 256 * 1048576:
        rep.error("pack is larger than 256 MB")


# ---- textures and materials -------------------------------------------------------------------

def srgb_encode(lin):
    lin = np.clip(np.asarray(lin, dtype=np.float64), 0.0, 1.0)
    return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)


def rgba8(rgb_srgb, alpha):
    """(n,3) sRGB 0..1 and (n,) alpha -> (n,) u32 RGBA8 (R in the low byte, DXGI R8G8B8A8)."""
    c = np.clip(np.round(np.column_stack([rgb_srgb, alpha]) * 255.0), 0, 255).astype(np.uint32)
    return c[:, 0] | (c[:, 1] << 8) | (c[:, 2] << 16) | (c[:, 3] << 24)


class Materials:
    """glTF materials -> vertex fields; base colour images -> texture layers (deduplicated)."""

    def __init__(self, g, layer_size, rep, layers_max):
        self.g, self.size, self.rep, self.layers_max = g, layer_size, rep, layers_max
        self.layer_of_image = {}
        self.layers = []     # PNG bytes per layer
        self.layer_rgba = []  # decoded RGBA arrays (round-trip check)
        self.cache = {}
        self.warned = set()

    def _warn_once(self, key, msg):
        if key not in self.warned:
            self.warned.add(key)
            self.rep.warn(msg)

    def layer(self, image_index, mat_name):
        if image_index in self.layer_of_image:
            return self.layer_of_image[image_index]
        try:
            data, mime, name = self.g.image(image_index)
        except gl.GltfError as e:
            self.rep.fatal("material %s: %s" % (mat_name, e))
        if mime not in ("image/png", "image/jpeg"):
            self.rep.fatal("image %s: only PNG and JPEG textures are supported (got %s)" % (name, mime or "unknown"))
        try:
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception as e:  # noqa: BLE001 - any decoder error is a pack error
            self.rep.fatal("image %s: cannot be decoded (%s)" % (name, e))
        w, h = im.size
        if w > 8192 or h > 8192:
            self.rep.fatal("image %s: %dx%d is larger than 8192" % (name, w, h))
        if w & (w - 1) or h & (h - 1):
            self._warn_once(("npot", name), "image %s: %dx%d is not a power of two (resized to %d)" % (
                name, w, h, self.size))
        if max(w, h) > 4 * min(w, h):
            self._warn_once(("aspect", name), "image %s: aspect %dx%d loses detail in a square layer" % (name, w, h))
        im = im.convert("RGBA")
        if im.size != (self.size, self.size):
            im = im.resize((self.size, self.size), Image.LANCZOS)
        if len(self.layers) >= self.layers_max:
            self.rep.fatal("more than %d textures (budget)" % self.layers_max)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        self.layers.append(buf.getvalue())
        self.layer_rgba.append(np.asarray(im))
        self.layer_of_image[image_index] = len(self.layers) - 1
        return len(self.layers) - 1

    def get(self, index):
        """Material record: layer, flags, base colour (linear RGBA), double sided, tex coord set,
        texture transform (3x3 or None)."""
        if index in self.cache:
            return self.cache[index]
        js = self.g.json
        if index is None:
            mat = {"name": "(default)"}
        else:
            mat = js["materials"][index]
        name = mat.get("name", "material %s" % index)
        pbr = mat.get("pbrMetallicRoughness", {})
        color = np.array(pbr.get("baseColorFactor", [1, 1, 1, 1]), dtype=np.float64)
        rough = float(pbr.get("roughnessFactor", 1.0))
        metal = float(pbr.get("metallicFactor", 1.0))
        ext = mat.get("extensions", {})
        unlit = "KHR_materials_unlit" in ext
        emissive = mat.get("emissiveFactor", [0, 0, 0])
        if not unlit and max(emissive) >= 0.5:
            unlit = True  # lamps, screens: drawn at their base colour, unshaded
            self.rep.note("material %s: emissive, drawn unlit at its base colour" % name)
        mode = mat.get("alphaMode", "OPAQUE")
        mask = mode in ("MASK", "BLEND")
        cutoff = float(mat.get("alphaCutoff", 0.5))
        if mode == "BLEND":
            self._warn_once(("blend", name), "material %s: alphaMode BLEND is drawn as MASK (cutoff 0.5): "
                                             "the engine has no transparency sorting" % name)
            cutoff = 0.5
        layer, texcoord, xform = scpk.NO_TEXTURE, 0, None
        tex = pbr.get("baseColorTexture")
        if tex is not None:
            t = js.get("textures", [])[tex["index"]]
            src = t.get("source")
            if src is None:
                self.rep.fatal("material %s: texture without a PNG/JPEG source (KTX2/WebP are not supported)" % name)
            layer = self.layer(src, name)
            texcoord = tex.get("texCoord", 0)
            sampler = js.get("samplers", [])[t["sampler"]] if "sampler" in t else {}
            if sampler.get("wrapS", 10497) != 10497 or sampler.get("wrapT", 10497) != 10497:
                self._warn_once(("wrap", name), "material %s: clamp/mirror wrapping is not supported (repeat used)" % name)
            tt = tex.get("extensions", {}).get("KHR_texture_transform")
            if tt:
                ox, oy = tt.get("offset", [0, 0])
                r = tt.get("rotation", 0.0)
                sx, sy = tt.get("scale", [1, 1])
                texcoord = tt.get("texCoord", texcoord)
                T = np.array([[1, 0, ox], [0, 1, oy], [0, 0, 1]], float)
                R = np.array([[math.cos(r), math.sin(r), 0], [-math.sin(r), math.cos(r), 0], [0, 0, 1]], float)
                S = np.array([[sx, 0, 0], [0, sy, 0], [0, 0, 1]], float)
                xform = T @ R @ S
        for key in ("normalTexture", "occlusionTexture", "emissiveTexture"):
            if key in mat:
                self._warn_once(("tex", key), "%s is not used by the engine yet (only the base colour texture)" % key)
        if "metallicRoughnessTexture" in pbr:
            self._warn_once(("tex", "mr"), "metallicRoughnessTexture is not used (the factors are)")
        flags = scpk.material_flags(mask, unlit, cutoff, rough, metal)
        rec = {"name": name, "layer": layer, "flags": flags, "color": color, "double": bool(mat.get("doubleSided")),
               "texcoord": texcoord, "xform": xform, "mask": mask}
        self.cache[index] = rec
        return rec


# ---- geometry ---------------------------------------------------------------------------------

class Geometry:
    """Engine-space vertex and index lists, grouped in parts."""

    def __init__(self):
        self.verts = []
        self.indices = []
        self.count = 0
        self.parts = []
        self.triangles = 0

    def add(self, verts, tris):
        self.indices.append(tris.astype(np.uint32) + self.count)
        self.verts.append(verts)
        self.count += len(verts)
        self.triangles += len(tris)

    def index_count(self):
        return sum(len(t) for t in self.indices) * 3

    def part(self, name, kind, start, offset=(0.0, 0.0, 0.0), radius=0.0):
        self.parts.append((name, start, self.index_count() - start, kind, tuple(float(v) for v in offset),
                           float(radius)))

    def arrays(self):
        v = np.concatenate(self.verts) if self.verts else np.zeros(0, scpk.VERTEX)
        i = np.concatenate(self.indices).reshape(-1) if self.indices else np.zeros(0, np.uint32)
        return v, i


def to_engine(p):
    """glTF (right-handed) -> engine (left-handed): negate Z."""
    p = np.array(p, dtype=np.float64)
    p[..., 2] = -p[..., 2]
    return p


def primitive_triangles(g, node, world, mats, rep, depth_layer=0, origin=None, stats=None):
    """Engine-space vertices (scpk.VERTEX) and triangles of one mesh node; origin (glTF space)
    is subtracted from the positions (wheel pivots)."""
    out = []
    mesh = g.json["meshes"][node["mesh"]]
    lin = world[:3, :3]
    det = np.linalg.det(lin)
    if abs(det) < 1e-12:
        rep.warn("node %s: degenerate transform (scale 0), skipped" % node.get("name"))
        return out
    nmat = np.linalg.inv(lin).T
    for p in g.primitives(node["mesh"]):
        mode = p["mode"]
        if mode not in (gl.MODE_TRIANGLES, gl.MODE_TRIANGLE_STRIP, gl.MODE_TRIANGLE_FAN):
            continue  # lines and points (racing line, helpers) are not rendered
        if p["targets"]:
            rep.warn("mesh %s: morph targets are ignored" % mesh.get("name"))
        pos = p["positions"]
        count = len(pos)
        tris = gl.triangles_from(mode, p["indices"], count)
        if len(tris) == 0:
            continue
        if tris.max() >= count or tris.min() < 0:
            rep.fatal("mesh %s: index out of range" % mesh.get("name"))
        mat = mats.get(p["material"])
        P = (np.column_stack([pos, np.ones(count)]) @ world.T)[:, :3]
        if p["normals"] is not None:
            N = p["normals"] @ nmat.T
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        else:
            # Flat normals (glTF rule when NORMAL is missing): one vertex per corner.
            P = P[tris.reshape(-1)]
            sel = tris.reshape(-1)
            fn = np.cross(P[1::3] - P[0::3], P[2::3] - P[0::3]) * (1 if det > 0 else -1)
            fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
            N = np.repeat(fn, 3, axis=0)
            tris = np.arange(len(P)).reshape(-1, 3)
            pos_sel = sel
        uv = p["uvs"].get(mat["texcoord"]) if mat["layer"] != scpk.NO_TEXTURE else None
        if mat["layer"] != scpk.NO_TEXTURE and uv is None:
            rep.warn("mesh %s: textured material %s without TEXCOORD_%d" % (mesh.get("name"), mat["name"],
                                                                         mat["texcoord"]))
        if uv is None:
            uv = np.zeros((count, 2))
        if mat["xform"] is not None:
            uv = (np.column_stack([uv, np.ones(len(uv))]) @ mat["xform"].T)[:, :2]
        col = p["colors"]
        if col is None:
            col = np.ones((count, 4))
        elif col.shape[1] == 3:
            col = np.column_stack([col, np.ones(count)])
        if p["normals"] is None:
            uv, col = uv[pos_sel], col[pos_sel]
        lin_c = col * mat["color"][None, :]
        if origin is not None:
            P = P - origin[None, :]
        v = np.zeros(len(P), scpk.VERTEX)
        v["pos"] = to_engine(P)
        v["nrm"] = to_engine(N)
        v["uv"] = uv
        v["color"] = rgba8(srgb_encode(lin_c[:, :3]), np.clip(lin_c[:, 3], 0, 1))
        v["pattern"] = scpk.PATTERN_PACK | (depth_layer << 8)
        v["texBase"] = mat["layer"]
        v["texSize"] = mat["flags"]
        # Negating Z mirrors: swap two corners so the front faces stay clockwise on screen (a
        # node transform that mirrors already did, and cancels the swap).
        T = tris[:, [0, 2, 1]] if det > 0 else tris.copy()
        if mat["double"]:
            back = v.copy()
            back["nrm"] = -back["nrm"]
            T = np.vstack([T, T[:, [0, 2, 1]] + len(v)])
            v = np.concatenate([v, back])
            if stats is not None:
                stats["double_sided"] = stats.get("double_sided", 0) + 1
        if not np.all(np.isfinite(v["pos"])):
            rep.fatal("mesh %s: non-finite positions" % mesh.get("name"))
        out.append((v, T))
    return out


def subtree(g, root_index):
    """Node indices of the subtree under (and including) root_index."""
    nodes = g.json.get("nodes", [])
    out, stack = set(), [root_index]
    while stack:
        k = stack.pop()
        if k in out or k >= len(nodes):
            continue
        out.add(k)
        stack += nodes[k].get("children", [])
    return out


def find_nodes(g, name):
    return [k for k, n in enumerate(g.json.get("nodes", [])) if n.get("name") == name]


def unsupported_features(g, rep):
    js = g.json
    for e in js.get("extensionsRequired", []):
        if e not in SUPPORTED_EXTENSIONS:
            rep.fatal("model requires extension %s, which the builder does not support" % e)
    for e in js.get("extensionsUsed", []):
        if e not in SUPPORTED_EXTENSIONS:
            rep.warn("extension %s is ignored" % e)
    if js.get("animations"):
        rep.warn("%d animations are ignored (wheels and lamps are animated by the engine)" % len(js["animations"]))
    if js.get("skins"):
        rep.warn("skins are ignored")


# ---- car ----------------------------------------------------------------------------------------

def forward_rotation(forward, rep):
    """4x4 rotation about Y bringing the model's forward axis to glTF +Z."""
    angle = {"+Z": 0.0, "-Z": math.pi, "+X": -math.pi / 2, "-X": math.pi / 2}.get(forward)
    if angle is None:
        rep.fatal("car.forward must be one of +Z, -Z, +X, -X (got %r)" % forward)
    c, s = math.cos(angle), math.sin(angle)
    m = np.eye(4)
    m[0, 0], m[0, 2], m[2, 0], m[2, 2] = c, s, -s, c
    return m


def build_car(m, pack_dir, rep, writer):
    car = m["car"]
    size = car.get("texture_size", 512)
    if size not in (128, 256, 512, 1024, 2048):
        rep.fatal("car.texture_size must be 128, 256, 512, 1024 or 2048")
    model = pack_path(pack_dir, car.get("model"), "car.model", rep)
    if model is None:
        raise BuildError("model missing")
    try:
        g = gl.Gltf(model)
    except gl.GltfError as e:
        rep.fatal("car.model: %s" % e)
    unsupported_features(g, rep)
    used = {model, *g.files}
    rot = forward_rotation(car.get("forward", "+Z"), rep)
    mats = Materials(g, size, rep, BUDGET["car"]["layers_max"])
    worlds = {k: rot @ w for k, _, w, _ in g.walk()}

    # Wheels: node -> subtree; pivot = the wheel node's origin.
    wheels = car.get("wheels", {})
    corners = ("FL", "FR", "RL", "RR")
    if sorted(wheels) != sorted(corners):
        rep.fatal("car.wheels needs exactly FL, FR, RL, RR (node names)")
    taken = {}
    pivots = {}
    for c in corners:
        found = find_nodes(g, wheels[c])
        if len(found) != 1:
            rep.fatal("car.wheels.%s: %s node named %r" % (c, "no" if not found else "more than one", wheels[c]))
        if found[0] not in worlds:
            rep.fatal("car.wheels.%s: node %r is not in the scene" % (c, wheels[c]))
        for k in subtree(g, found[0]):
            taken[k] = ("wheel", c)
        pivots[c] = worlds[found[0]][:3, 3].copy()
    lamp_groups = []
    for key, kind in (("brake", scpk.KIND_BRAKE_LAMP), ("boost", scpk.KIND_BOOST_LAMP)):
        names = (car.get("lamps") or {}).get(key, [])
        if names:
            lamp_groups.append((key, kind, names))
        for nm in names:
            found = find_nodes(g, nm)
            if len(found) != 1:
                rep.fatal("car.lamps.%s: %s node named %r" % (key, "no" if not found else "more than one", nm))
            for k in subtree(g, found[0]):
                taken[k] = ("lamp", key)
    if len(lamp_groups) > 1:
        rep.warn("brake and boost lamps: the engine draws one lamp group per car (brake lamps used)")
    for key in (car.get("lamps") or {}):
        if key not in ("brake", "boost"):
            rep.warn("car.lamps.%s: unknown lamp group (brake, boost)" % key)

    geo = Geometry()
    stats = {}
    # Body: every mesh node not in a wheel or lamp subtree.
    start = geo.index_count()
    body_pts = []
    for k, node, _, _ in g.walk():
        if "mesh" in node and k not in taken:
            for v, t in primitive_triangles(g, node, worlds[k], mats, rep, stats=stats):
                geo.add(v, t)
                body_pts.append(v["pos"])
    if geo.index_count() == start:
        rep.fatal("car: no body geometry (every mesh is a wheel or a lamp?)")
    geo.part("body", scpk.KIND_BODY, start)
    body = np.concatenate(body_pts)  # engine space
    body_tris = geo.triangles

    # Wheels: vertices relative to the pivot (engine space offset = pivot with Z negated).
    radii, wheel_ext = {}, {}
    for c in corners:
        start = geo.index_count()
        before = geo.triangles
        pts = []
        for k, node, _, _ in g.walk():
            if "mesh" in node and taken.get(k) == ("wheel", c):
                for v, t in primitive_triangles(g, node, worlds[k], mats, rep, origin=pivots[c], stats=stats):
                    geo.add(v, t)
                    pts.append(v["pos"])
        if not pts:
            rep.fatal("car.wheels.%s: node %r has no mesh" % (c, wheels[c]))
        w = np.concatenate(pts)
        radii[c] = float(np.max(np.hypot(w[:, 1], w[:, 2])))
        wheel_ext[c] = w.max(axis=0) - w.min(axis=0)
        if geo.triangles - before > BUDGET["car"]["wheel_triangles_max"]:
            rep.error("wheel %s: %d triangles (budget %d)" % (c, geo.triangles - before,
                                                             BUDGET["car"]["wheel_triangles_max"]))
        geo.part("wheel_" + c, scpk.KIND_WHEEL, start, to_engine(pivots[c]), radii[c])

    wheel_tris = geo.triangles - body_tris
    for key, kind, names in lamp_groups[:1]:
        start = geo.index_count()
        for k, node, _, _ in g.walk():
            if "mesh" in node and taken.get(k) == ("lamp", key):
                for v, t in primitive_triangles(g, node, worlds[k], mats, rep, depth_layer=scpk.LAMP_DEPTH_LAYER,
                                                stats=stats):
                    geo.add(v, t)
        if geo.index_count() > start:
            geo.part("lamps_" + key, kind, start)
        else:
            rep.warn("car.lamps.%s: no geometry" % key)

    # ---- checks (glTF space after the forward rotation: front +Z, left +X, up +Y) ----
    body = to_engine(body)  # back to glTF space for the checks
    lo, hi = body.min(axis=0), body.max(axis=0)
    length, width, height = float(hi[2] - lo[2]), float(hi[0] - lo[0]), float(hi[1])
    rep.stats["dimensions"] = "%.2f x %.2f x %.2f m (length x width x height)" % (length, width, height)
    if not 2.0 <= length <= 8.0:
        rep.error("car length %.2f m: models must be in metres (glTF units), a car is 3-6 m long" % length)
    if height > length or height > 1.6 * width:
        rep.error("car is taller (%.2f m) than long or wide: Z-up export? Export with +Y up" % height)
    zf = (pivots["FL"][2] + pivots["FR"][2]) / 2
    zr = (pivots["RL"][2] + pivots["RR"][2]) / 2
    if zf <= zr:
        rep.error("front wheels are behind the rear wheels: the car must face %s (car.forward)" %
                  car.get("forward", "+Z"))
    if pivots["FL"][0] <= pivots["FR"][0] or pivots["RL"][0] <= pivots["RR"][0]:
        rep.error("left wheels must be on the +X side (glTF, car facing +Z): FL/FR or RL/RR swapped, "
                  "or the model is mirrored")
    for c in corners:
        e = wheel_ext[c]
        if e[0] > 0.9 * min(e[1], e[2]):
            rep.warn("wheel %s: wider (%.2f m) than tall: its axle must be the X axis" % (c, e[0]))
        ground = pivots[c][1] - radii[c]
        if abs(ground) > 0.05:
            rep.warn("wheel %s: lowest point at y = %.2f m: the wheels should touch y = 0 (the road)" % (c, ground))
    if abs((lo[0] + hi[0]) / 2) > 0.10:
        rep.warn("body centre is %.2f m off x = 0 (the car should be centred on its length axis)" %
                 ((lo[0] + hi[0]) / 2))
    if abs((zf + zr) / 2) > 0.5:
        rep.warn("the origin is %.2f m from the middle of the axles (body roll and the racing line use it)" %
                 abs((zf + zr) / 2))
    if lo[1] < -0.05:
        rep.warn("body reaches %.2f m below the road (y = 0)" % lo[1])
    dims = car.get("dimensions") or {}
    for key, val in (("length", length), ("width", width), ("height", height)):
        if key in dims:
            if not isinstance(dims[key], (int, float)) or dims[key] <= 0:
                rep.error("car.dimensions.%s must be a positive number" % key)
            elif abs(val - dims[key]) > 0.1 * dims[key]:
                rep.error("car.dimensions.%s is %.2f m but the model measures %.2f m (wrong scale?)" % (
                    key, dims[key], val))
    tris = geo.triangles
    rep.stats["triangles"] = "%d (body %d, wheels %d, lamps %d)" % (tris, body_tris, wheel_tris,
                                                                    tris - body_tris - wheel_tris)
    if tris > BUDGET["car"]["triangles_max"]:
        rep.error("%d triangles (budget %d)" % (tris, BUDGET["car"]["triangles_max"]))
    elif tris > BUDGET["car"]["triangles_warn"]:
        rep.warn("%d triangles: more than the recommended %d" % (tris, BUDGET["car"]["triangles_warn"]))

    # Handling -> simulation units (the original cars: top speed 60 m/s, grip 20-24.5 m/s^2).
    hd = car.get("handling") or {}
    vals = {}
    for key, (default, lo_v, hi_v) in HANDLING.items():
        val = hd.get(key, default)
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not lo_v <= val <= hi_v:
            rep.error("car.handling.%s must be a number in %g..%g" % (key, lo_v, hi_v))
            val = default
        vals[key] = float(val)
    for key in hd:
        if key not in HANDLING:
            rep.warn("car.handling: unknown key %s" % key)
    wheelbase = float(zf - zr)
    track_w = float((pivots["FL"][0] - pivots["FR"][0] + pivots["RL"][0] - pivots["RR"][0]) / 2)
    rep.stats["wheelbase / track"] = "%.2f / %.2f m, wheel radius %.2f m" % (wheelbase, track_w,
                                                                          float(np.mean(list(radii.values()))))
    writer.car(vals["top_speed_kmh"] / KMH_PER_MS, vals["grip_g"] * GRAVITY, vals["acceleration"], vals["braking"],
               vals["mass_kg"], length, width, height, wheelbase, track_w)
    if stats.get("double_sided"):
        rep.note("%d double-sided primitives duplicated with reversed faces" % stats["double_sided"])
    used.update(g.files)  # external buffers and images read while building
    return geo, mats, used, {}


# ---- track --------------------------------------------------------------------------------------

def name_match(names, prefixes):
    return any(n.startswith(p) for n in names for p in prefixes)


class RoadIndex:
    """XZ grid of road triangles (glTF space): height and normal of the road under a point."""

    def __init__(self, tris, cell=8.0):
        self.t = tris  # (n, 3, 3)
        self.cell = cell
        self.grid = {}
        lo = tris[:, :, [0, 2]].min(axis=1)
        hi = tris[:, :, [0, 2]].max(axis=1)
        for k in range(len(tris)):
            for cx in range(int(math.floor(lo[k, 0] / cell)), int(math.floor(hi[k, 0] / cell)) + 1):
                for cz in range(int(math.floor(lo[k, 1] / cell)), int(math.floor(hi[k, 1] / cell)) + 1):
                    self.grid.setdefault((cx, cz), []).append(k)

    def below(self, x, z, y_ref):
        """(height, normal) of the road surface at (x, z) nearest to y_ref, or None."""
        ks = self.grid.get((int(math.floor(x / self.cell)), int(math.floor(z / self.cell))))
        if not ks:
            return None
        T = self.t[ks]
        a, b, c = T[:, 0], T[:, 1], T[:, 2]
        v0, v1 = b[:, [0, 2]] - a[:, [0, 2]], c[:, [0, 2]] - a[:, [0, 2]]
        v2 = np.array([x, z])[None, :] - a[:, [0, 2]]
        den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
        ok = np.abs(den) > 1e-12
        den = np.where(ok, den, 1.0)
        u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
        v = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
        inside = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        if not inside.any():
            return None
        h = a[:, 1] + u * (b[:, 1] - a[:, 1]) + v * (c[:, 1] - a[:, 1])
        n = np.cross(b - a, c - a)
        n *= np.where(n[:, 1:2] < 0, -1.0, 1.0)
        best = np.argmin(np.where(inside, np.abs(h - y_ref), np.inf))
        nn = n[best] / max(np.linalg.norm(n[best]), 1e-12)
        return float(h[best]), nn


def load_line(entry, k, g, pack_dir, rep, used):
    """Racing line k -> (n, 4) glTF-space points (x, y, z, bank or NaN)."""
    if not isinstance(entry, dict):
        rep.fatal("track.racing_lines[%d] must be an object with \"file\" or \"node\"" % k)
    if "file" in entry:
        path = pack_path(pack_dir, entry["file"], "track.racing_lines[%d].file" % k, rep)
        if path is None:
            raise BuildError("racing line missing")
        used.add(path)
        try:
            with open(path, encoding="utf-8") as f:
                js = json.load(f)
        except (OSError, ValueError) as e:
            rep.fatal("racing line %s: %s" % (entry["file"], e))
        cols = js.get("columns", ["x", "y", "z", "bank"])
        if cols[:3] != ["x", "y", "z"] or len(cols) > 4 or (len(cols) == 4 and cols[3] != "bank"):
            rep.fatal("racing line %s: columns must be x, y, z[, bank]" % entry["file"])
        if js.get("closed", True) is not True:
            rep.fatal("racing line %s: must be a closed loop (\"closed\": true)" % entry["file"])
        try:
            pts = np.array(js["points"], dtype=np.float64)
        except (KeyError, ValueError, TypeError):
            rep.fatal("racing line %s: \"points\" must be a list of [x, y, z(, bank)] rows" % entry["file"])
        if pts.ndim != 2 or pts.shape[1] != len(cols):
            rep.fatal("racing line %s: every point needs %d values" % (entry["file"], len(cols)))
        if pts.shape[1] == 3:
            pts = np.column_stack([pts, np.full(len(pts), np.nan)])
        return pts
    if "node" in entry:
        found = find_nodes(g, entry["node"])
        if len(found) != 1:
            rep.fatal("track.racing_lines[%d].node: no unique node named %r" % (k, entry["node"]))
        for kk, node, world, _ in g.walk():
            if kk == found[0] and "mesh" in node:
                for p in g.primitives(node["mesh"]):
                    if p["mode"] in (gl.MODE_LINE_LOOP, gl.MODE_LINE_STRIP, gl.MODE_LINES):
                        P = (np.column_stack([p["positions"], np.ones(len(p["positions"]))]) @ world.T)[:, :3]
                        if p["indices"] is not None:
                            P = P[np.asarray(p["indices"], dtype=np.int64)]
                        return np.column_stack([P, np.full(len(P), np.nan)])
        rep.fatal("track.racing_lines[%d].node %r has no line mesh" % (k, entry["node"]))
    rep.fatal("track.racing_lines[%d] needs \"file\" or \"node\"" % k)


def resample_closed(pts, step):
    """Closed polyline (n, 4) -> points every ~step metres (bank interpolated)."""
    closed = np.vstack([pts, pts[:1]])
    seg = np.linalg.norm(np.diff(closed[:, :3], axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    length = cum[-1]
    n = max(4, int(round(length / step)))
    s = np.arange(n) * length / n
    out = np.column_stack([np.interp(s, cum, closed[:, c]) for c in range(4)])
    return out, length, seg


def frames(line):
    """Engine-space tangent (horizontal) and right vectors of a closed line (n, 3)."""
    d = np.roll(line, -1, axis=0) - np.roll(line, 1, axis=0)
    d[:, 1] = 0.0
    d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
    # Left-handed, +Y up: right = up x forward = (fz, 0, -fx).
    right = np.column_stack([d[:, 2], np.zeros(len(d)), -d[:, 0]])
    return d, right


def smoothstep(e0, e1, x):
    t = np.clip((np.asarray(x, dtype=np.float64) - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def build_track(m, pack_dir, rep, writer):
    tr = m["track"]
    size = tr.get("texture_size", 512)
    if size not in (128, 256, 512, 1024, 2048):
        rep.fatal("track.texture_size must be 128, 256, 512, 1024 or 2048")
    model = pack_path(pack_dir, tr.get("model"), "track.model", rep)
    if model is None:
        raise BuildError("model missing")
    try:
        g = gl.Gltf(model)
    except gl.GltfError as e:
        rep.fatal("track.model: %s" % e)
    unsupported_features(g, rep)
    used = {model, *g.files}
    road_prefixes = tr.get("road_prefixes", ["road"])
    decal_prefixes = tr.get("decal_prefixes", ["decal"])
    if not all(isinstance(p, str) and p for p in road_prefixes + decal_prefixes):
        rep.fatal("track.road_prefixes / decal_prefixes must be lists of non-empty names")
    mats = Materials(g, size, rep, BUDGET["track"]["layers_max"])
    geo = Geometry()
    stats = {}
    road_tris = []
    road_nodes = 0
    for k, node, world, names in g.walk():
        if "mesh" not in node:
            continue
        chain = names + (node.get("name", ""),)
        layer = DECAL_LAYER if name_match(chain, decal_prefixes) else 0
        prims = primitive_triangles(g, node, world, mats, rep, depth_layer=layer, stats=stats)
        for v, t in prims:
            geo.add(v, t)
        if name_match(chain, road_prefixes) and prims:
            road_nodes += 1
            for v, t in prims:
                # Back to glTF space: undo the Z flip and the corner swap (glTF winding).
                road_tris.append(to_engine(v["pos"])[t[:, [0, 2, 1]]])
    if geo.triangles == 0:
        rep.fatal("track: no triangles")
    geo.part("track", scpk.KIND_TRACK, 0)
    tris = geo.triangles
    rep.stats["triangles"] = "%d (road %d in %d nodes)" % (tris, sum(len(t) for t in road_tris), road_nodes)
    if tris > BUDGET["track"]["triangles_max"]:
        rep.error("%d triangles (budget %d)" % (tris, BUDGET["track"]["triangles_max"]))
    elif tris > BUDGET["track"]["triangles_warn"]:
        rep.warn("%d triangles: more than the recommended %d" % (tris, BUDGET["track"]["triangles_warn"]))
    if not road_tris:
        rep.fatal("no road geometry: no mesh node name starts with %s (track.road_prefixes)" % road_prefixes)
    road = np.concatenate(road_tris)
    rn = np.cross(road[:, 1] - road[:, 0], road[:, 2] - road[:, 0])
    up = rn[:, 1].sum() / max(np.linalg.norm(rn, axis=1).sum(), 1e-9)
    if up < 0.85:
        rep.error("road surfaces do not face +Y (area-weighted up %.2f): export with +Y up, front faces up" % up)
    v_all, _ = geo.arrays()
    ext = v_all["pos"].max(axis=0) - v_all["pos"].min(axis=0)
    rep.stats["extent"] = "%.0f x %.0f x %.0f m" % tuple(ext)
    if max(ext[0], ext[2]) < 100.0:
        rep.error("track is only %.0f m across: models must be in metres" % max(ext[0], ext[2]))
    if np.abs(v_all["pos"]).max() > 20000.0:
        rep.warn("geometry more than 20 km from the origin: float precision suffers, centre the track")
    roads = RoadIndex(road)

    # Racing lines (glTF space) -> resampled, checked against the road, engine space.
    entries = tr.get("racing_lines") or []
    if not entries:
        rep.fatal("track.racing_lines: at least one racing line is required")
    lines = []
    for k, e in enumerate(entries):
        raw = load_line(e, k, g, pack_dir, rep, used)
        if len(raw) < 8 or not np.all(np.isfinite(raw[:, :3])):
            rep.fatal("racing line %d: needs at least 8 finite points" % k)
        gap = np.linalg.norm(raw[0, :3] - raw[-1, :3])
        pts, length, seg = resample_closed(raw, PATH_STEP)
        if seg.max() > 25.0:
            rep.warn("racing line %d: points up to %.0f m apart (straight segments between them)" % (k, seg.max()))
        if gap > 25.0:
            rep.warn("racing line %d: last point is %.0f m from the first (closed with a straight)" % (k, gap))
        if not 200.0 <= length <= 50000.0:
            rep.error("racing line %d: length %.0f m (200 m .. 50 km)" % (k, length))
        # Road under the line; bank from the road surface where the file has none.
        eng = to_engine(pts[:, :3])
        _, right_e = frames(eng)
        right_g = to_engine(right_e)
        on, dy, bank_road = 0, [], np.full(len(pts), np.nan)
        for i in range(len(pts)):
            hit = roads.below(pts[i, 0], pts[i, 2], pts[i, 1])
            if hit is None:
                continue
            h, nrm = hit
            if abs(h - pts[i, 1]) <= 1.5:
                on += 1
                dy.append(pts[i, 1] - h)
                bank_road[i] = math.asin(float(np.clip(np.dot(nrm, right_g[i]), -1, 1)))
        frac = on / len(pts)
        if frac < 0.9:
            rep.error("racing line %d: only %.0f%% of it lies on the road (within 1.5 m above or below a road "
                      "mesh)" % (k, 100 * frac))
        elif frac < 0.99:
            rep.warn("racing line %d: %.1f%% of it lies off the road" % (k, 100 * (1 - frac)))
        missing = np.isnan(pts[:, 3])
        if missing.all():
            fill = np.where(np.isnan(bank_road), 0.0, bank_road)
            pts[:, 3] = fill
            rep.note("racing line %d: bank taken from the road surface (max %.1f deg)" % (
                k, math.degrees(np.abs(fill).max())))
        elif missing.any():
            rep.fatal("racing line %d: bank given for some points only" % k)
        else:
            both = ~np.isnan(bank_road)
            if both.any():
                diff = np.degrees(np.abs(pts[both, 3] - bank_road[both]))
                if np.percentile(diff, 95) > 3.0:
                    rep.warn("racing line %d: its bank differs from the road surface by up to %.1f deg" % (
                        k, np.percentile(diff, 95)))
        if np.abs(pts[:, 3]).max() > 0.5:
            rep.error("racing line %d: bank above 0.5 rad (29 deg)" % k)
        if dy:
            rep.stats["line %d" % k] = "%.0f m, %d points, %.1f%% on the road, %.2f m above it on average" % (
                length, len(pts), 100 * frac, float(np.mean(dy)))
        line_e = np.column_stack([eng, pts[:, 3]])
        lines.append(line_e)

    # Start grid (glTF space) -> slots on the lines.
    grid_cfg = tr.get("start_grid") or {}
    if "node_prefix" in grid_cfg:
        prefix = grid_cfg["node_prefix"]
        named = sorted(((n.get("name", ""), w[:3, 3]) for _, n, w, _ in g.walk() if n.get("name", "").startswith(prefix)),
                       key=lambda t: t[0])
        slots_g = np.array([p for _, p in named]) if named else np.zeros((0, 3))
    elif "points" in grid_cfg:
        slots_g = np.array(grid_cfg["points"], dtype=np.float64).reshape(-1, 3)
    else:
        rep.fatal("track.start_grid needs \"node_prefix\" or \"points\"")
    if not 1 <= len(slots_g) <= MAX_SLOTS:
        rep.fatal("track.start_grid: %d slots (1..%d)" % (len(slots_g), MAX_SLOTS))
    slots = to_engine(slots_g)
    for a in range(len(slots)):
        for b in range(a + 1, len(slots)):
            if np.linalg.norm(slots[a] - slots[b]) < 4.0:
                rep.error("grid slots %d and %d are %.1f m apart (cars overlap)" % (
                    a + 1, b + 1, np.linalg.norm(slots[a] - slots[b])))
    grid_rows, paths = [], []
    for k, slot in enumerate(slots):
        line = lines[k % len(lines)]
        d2 = np.sum((line[:, [0, 2]] - slot[None, [0, 2]]) ** 2, axis=1)
        i0 = int(np.argmin(d2))
        if math.sqrt(d2[i0]) > 15.0:
            rep.error("grid slot %d is %.0f m from the racing line" % (k + 1, math.sqrt(d2[i0])))
        if roads.below(slots_g[k, 0], slots_g[k, 2], slots_g[k, 1]) is None:
            rep.warn("grid slot %d is not above a road mesh" % (k + 1))
        # Start the path exactly abreast of the slot: the slot projected on the segment before
        # or after the nearest line point.
        rot = np.roll(line, -i0, axis=0)
        choices = []
        for a, b, order in ((rot[-1], rot[0], rot), (rot[0], rot[1], np.roll(rot, -1, axis=0))):
            ab = b[[0, 2]] - a[[0, 2]]
            t = float(np.clip(np.dot(slot[[0, 2]] - a[[0, 2]], ab) / max(float(np.dot(ab, ab)), 1e-12), 0.0, 1.0))
            q = a + (b - a) * t
            choices.append((float(np.linalg.norm(q[[0, 2]] - slot[[0, 2]])), q, order))
        _, start, order = min(choices, key=lambda c: c[0])
        order = order[np.linalg.norm(order[:, :3] - start[None, :3], axis=1) > 0.3]
        rot = np.vstack([start[None, :], order])
        fwd, right = frames(rot[:, :3])
        bank = rot[:, 3]
        across = right * np.cos(bank)[:, None] - np.array([0.0, 1.0, 0.0])[None, :] * np.sin(bank)[:, None]
        offset = float(np.dot(slot - rot[0, :3], right[0])) / max(math.cos(float(bank[0])), 0.5)
        seg = np.linalg.norm(np.diff(np.vstack([rot[:, :3], rot[:1, :3]]), axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg[:-1])])
        total = float(seg.sum())
        w = np.maximum(1.0 - smoothstep(0.0, LANE_BLEND_OUT, s), smoothstep(total - LANE_BLEND_IN, total, s))
        path = rot.copy()
        path[:, :3] = rot[:, :3] + across * (offset * w)[:, None]
        paths.append(path.astype(np.float32))
        grid_rows.append((slot[0], slot[1], slot[2], offset))
    rep.stats["grid"] = "%d slots, lateral offsets %s m" % (len(slots), ", ".join("%+.1f" % r[3] for r in grid_rows))

    # Sky and environment.
    sky = tr.get("sky") or {}
    sky_png, fog, top = None, None, None
    if "panorama" in sky:
        sp = pack_path(pack_dir, sky["panorama"], "track.sky.panorama", rep)
        if sp:
            used.add(sp)
            try:
                im = Image.open(sp)
                im.load()
            except Exception as e:  # noqa: BLE001
                rep.fatal("sky panorama: %s" % e)
            if im.size != (512, 256):
                rep.warn("sky panorama is %dx%d: resized to 512x256 (the engine layout)" % im.size)
                im = im.resize((512, 256), Image.LANCZOS)
            im = im.convert("RGB")
            arr = np.asarray(im, dtype=np.float64) / 255.0
            fog = arr[200:210].reshape(-1, 3).mean(axis=0)
            top = arr[:16].reshape(-1, 3).mean(axis=0)
            buf = io.BytesIO()
            im.save(buf, "PNG")
            sky_png = buf.getvalue()
    for key, default in (("fog_colour", fog), ("top_colour", top)):
        if key in sky:
            val = sky[key]
            if not (isinstance(val, list) and len(val) == 3 and all(isinstance(c, (int, float)) and 0 <= c <= 1
                                                                    for c in val)):
                rep.error("track.sky.%s must be [r, g, b] in 0..1" % key)
            elif key == "fog_colour":
                fog = np.array(val, float)
            else:
                top = np.array(val, float)
    for key in sky:
        if key not in ("panorama", "fog_colour", "top_colour"):
            rep.warn("track.sky: unknown key %s" % key)
    if fog is None:
        fog = np.array([0.72, 0.80, 0.88])
    if top is None:
        top = np.array([0.22, 0.42, 0.78])
    laps = tr.get("laps", 3)
    if not isinstance(laps, int) or not 1 <= laps <= 50:
        rep.error("track.laps must be 1..50")
        laps = 3
    writer.environment(tuple(float(c) for c in fog), tuple(float(c) for c in top), laps)
    if sky_png:
        writer.sky(sky_png)
    else:
        rep.note("no sky panorama: the engine draws its gradient sky")
    for p in paths:
        writer.path(p)
    writer.grid(np.array(grid_rows, dtype=np.float32))
    if stats.get("double_sided"):
        rep.note("%d double-sided primitives duplicated with reversed faces" % stats["double_sided"])
    used.update(g.files)
    return geo, mats, used, {"paths": paths, "grid": np.array(grid_rows, dtype=np.float32), "sky": sky_png}


# ---- build ----------------------------------------------------------------------------------------

def extract_zip(path, rep):
    tmp = tempfile.mkdtemp(prefix="scpk_")
    try:
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                name = info.filename.replace("\\", "/")
                if name.startswith("/") or ".." in name.split("/") or ":" in name:
                    rep.fatal("zip entry %r escapes the pack folder" % info.filename)
            z.extractall(tmp)
    except zipfile.BadZipFile as e:
        rep.fatal("%s: %s" % (path, e))
    root = tmp
    if not os.path.isfile(os.path.join(root, "pack.json")):
        subs = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
        if len(subs) == 1 and os.path.isfile(os.path.join(root, subs[0], "pack.json")):
            root = os.path.join(root, subs[0])
    return tmp, root


def default_output(src, pack_dir, kind, pid):
    """<content root>/build/<cars|tracks>/<id>.scpk when the pack sits in cars/ or tracks/."""
    parent = os.path.dirname(os.path.abspath(src.rstrip("\\/")))
    if os.path.basename(parent).lower() in ("cars", "tracks"):
        root = os.path.dirname(parent)
    else:
        root = parent
    return os.path.join(root, "build", kind + "s", pid + ".scpk")


def verify(out_path, kind, v, idx, parts, mats, extra, rep):
    """Reads the written file back and compares it with what was meant to be written."""
    back = scpk.read(out_path)
    errs = scpk.validate(back)
    for e in errs:
        rep.error("round trip: " + e)
    if back["type"] != (scpk.TYPE_CAR if kind == "car" else scpk.TYPE_TRACK):
        rep.error("round trip: pack type")
    if back["vertices"].tobytes() != np.ascontiguousarray(v, dtype=scpk.VERTEX).tobytes():
        rep.error("round trip: vertices differ")
    if not np.array_equal(back["indices"], idx.astype(np.uint32)):
        rep.error("round trip: indices differ")
    if len(back["parts"]) != len(parts):
        rep.error("round trip: part count")
    for a, b in zip(parts, back["parts"]):
        if (a[0], a[1], a[2], a[3]) != (b["name"], b["start"], b["count"], b["kind"]) or \
                not np.allclose(a[4], b["offset"], atol=1e-6) or abs(a[5] - b["radius"]) > 1e-6:
            rep.error("round trip: part %s differs" % a[0])
    if len(back["textures"]) != len(mats.layers):
        rep.error("round trip: texture count")
    for k, png in enumerate(back["textures"]):
        arr = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))
        if not np.array_equal(arr, mats.layer_rgba[k]):
            rep.error("round trip: texture layer %d differs" % k)
    if kind == "track":
        if len(back["paths"]) != len(extra["paths"]):
            rep.error("round trip: path count")
        for a, b in zip(extra["paths"], back["paths"]):
            if not np.array_equal(a, b):
                rep.error("round trip: racing line differs")
        if not np.array_equal(back["grid"], extra["grid"]):
            rep.error("round trip: grid differs")
        if (back["sky"] or None) != (extra["sky"] or None):
            rep.error("round trip: sky differs")
    if not rep.errors:
        rep.note("round trip OK: %d vertices, %d indices, %d parts, %d textures%s" % (
            len(back["vertices"]), len(back["indices"]), len(back["parts"]), len(back["textures"]),
            ", %d paths" % len(back["paths"]) if kind == "track" else ""))


def build(src, out=None, check_only=False, do_verify=True, out_dir=None):
    """Builds one pack (folder, zip or pack.json). Returns (report, output path or None)."""
    rep = Report(src)
    tmp = None
    out_path = None
    try:
        if os.path.isfile(src) and src.lower().endswith(".zip"):
            tmp, pack_dir = extract_zip(src, rep)
        elif os.path.isfile(src) and os.path.basename(src) == "pack.json":
            pack_dir = os.path.dirname(os.path.abspath(src))
        elif os.path.isdir(src):
            pack_dir = os.path.abspath(src)
        else:
            rep.fatal("not a pack folder, pack.json or .zip: %s" % src)
        mpath = os.path.join(pack_dir, "pack.json")
        if not os.path.isfile(mpath):
            rep.fatal("pack.json not found")
        try:
            with open(mpath, encoding="utf-8") as f:
                manifest = json.load(f)
        except ValueError as e:
            rep.fatal("pack.json: %s" % e)
        if not isinstance(manifest, dict):
            rep.fatal("pack.json must be a JSON object")
        kind = check_manifest(manifest, pack_dir, rep)
        writer = scpk.ScpkWriter(scpk.TYPE_CAR if kind == "car" else scpk.TYPE_TRACK)
        writer.meta({"id": manifest.get("id"), "name": manifest.get("name"), "version": manifest.get("version"),
                     "author": manifest.get("author"), "license": manifest.get("license"),
                     "description": manifest.get("description", ""), "builder": BUILDER})
        if kind == "car":
            geo, mats, used, extra = build_car(manifest, pack_dir, rep, writer)
        else:
            geo, mats, used, extra = build_track(manifest, pack_dir, rep, writer)
        used.add(os.path.normpath(mpath))
        lf = pack_path(pack_dir, manifest.get("license_file"), "license_file", Report(src))
        if lf:
            used.add(lf)
        scan_files(pack_dir, {os.path.normpath(u) for u in used}, rep)
        v, idx = geo.arrays()
        rep.stats["vertices"] = "%d (%.1f MB)" % (len(v), len(v) * 48 / 1048576.0)
        rep.stats["textures"] = "%d layers of %dx%d" % (len(mats.layers), mats.size, mats.size)
        if rep.errors:
            return rep, None
        writer.geometry(v, idx, geo.parts)
        writer.textures(mats.size, mats.layers)
        if check_only:
            rep.note("check only: nothing written")
            return rep, None
        out_path = out or default_output(src if not src.lower().endswith("pack.json") else pack_dir, pack_dir, kind,
                                         manifest["id"])
        if out_dir and not out:
            out_path = os.path.join(out_dir, kind + "s", manifest["id"] + ".scpk")
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        writer.write(out_path)
        rep.stats["output"] = "%s (%.1f MB)" % (out_path, os.path.getsize(out_path) / 1048576.0)
        if do_verify:
            verify(out_path, kind, v, idx, geo.parts, mats, extra, rep)
            if rep.errors:
                os.remove(out_path)
                out_path = None
        return rep, out_path
    except BuildError:
        return rep, None
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def find_packs(root):
    found = []
    for sub in ("cars", "tracks"):
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            if os.path.isfile(os.path.join(p, "pack.json")) or (os.path.isfile(p) and name.lower().endswith(".zip")):
                found.append(p)
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check and build OpenScreamer RTX content packs (.scpk).")
    ap.add_argument("pack", nargs="?", help="pack folder, pack.json or .zip")
    ap.add_argument("-o", "--out", help="output .scpk (single pack)")
    ap.add_argument("--out-dir", help="output folder (gets cars/ and tracks/)")
    ap.add_argument("--all", metavar="CONTENT_DIR", help="build every pack in CONTENT_DIR/cars and /tracks")
    ap.add_argument("--check-only", action="store_true", help="run every check, write nothing")
    ap.add_argument("--no-verify", action="store_true", help="skip the read-back round trip")
    ap.add_argument("--report", help="write the report(s) as JSON")
    ap.add_argument("-q", "--quiet", action="store_true", help="print only the result lines")
    a = ap.parse_args(argv)
    if bool(a.pack) == bool(a.all):
        ap.print_usage()
        return 2
    srcs = find_packs(a.all) if a.all else [a.pack]
    if a.all and not srcs:
        print("no packs in %s/cars or %s/tracks" % (a.all, a.all))
        return 1
    reports, failed = [], 0
    for src in srcs:
        out_dir = a.out_dir or (os.path.join(a.all, "build") if a.all else None)
        rep, path = build(src, a.out if not a.all else None, a.check_only, not a.no_verify, out_dir)
        reports.append(rep.as_dict())
        text = rep.text()
        print(text if not a.quiet else text.splitlines()[0] + " -> " + text.splitlines()[-1].strip())
        failed += bool(rep.errors)
    if a.report:
        with open(a.report, "w", encoding="utf-8", newline="\n") as f:
            json.dump(reports if len(reports) > 1 else reports[0], f, indent=2)
            f.write("\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
