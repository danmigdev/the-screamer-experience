"""Minimal glTF 2.0 reader and writer for the content tools (numpy only, no glTF library).

Reader: .gltf (external or data: URIs) and .glb, accessors (strided, normalized, sparse), node
hierarchy (TRS or matrix), mesh primitives, materials, images. Enough for the pack builder;
everything the engine cannot use is reported by the caller, not silently dropped here.

Writer (GltfBuilder): what tools/content/make_samples.py needs - triangle and line meshes,
PBR materials with base-colour textures, nodes, .glb or .gltf + .bin output.

Matrices are 4x4 numpy arrays in the column-vector convention of the glTF spec
(world = parent @ local, p' = M @ p).
"""

import base64
import json
import math
import os
import struct
import urllib.parse

import numpy as np

COMPONENTS = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
NUM_COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}

MODE_POINTS, MODE_LINES, MODE_LINE_LOOP, MODE_LINE_STRIP = 0, 1, 2, 3
MODE_TRIANGLES, MODE_TRIANGLE_STRIP, MODE_TRIANGLE_FAN = 4, 5, 6

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


class GltfError(Exception):
    pass


def quat_to_matrix(q):
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 0],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), 0],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), 0],
        [0, 0, 0, 1],
    ], dtype=np.float64)


def node_local_matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T  # column-major in JSON
    m = np.eye(4)
    if "scale" in node:
        m = np.diag(list(node["scale"]) + [1.0]) @ m
    if "rotation" in node:
        m = quat_to_matrix(node["rotation"]) @ m
    if "translation" in node:
        t = np.eye(4)
        t[:3, 3] = node["translation"]
        m = t @ m
    return m


def _decode_data_uri(uri):
    head, _, data = uri.partition(",")
    if ";base64" not in head:
        return urllib.parse.unquote_to_bytes(data), head[5:].split(";")[0]
    return base64.b64decode(data), head[5:].split(";")[0]


class Gltf:
    """A loaded glTF asset. `files` lists every external file it references (for checks)."""

    def __init__(self, path):
        self.path = path
        self.base_dir = os.path.dirname(os.path.abspath(path))
        self.files = []
        glb_bin = None
        with open(path, "rb") as f:
            data = f.read()
        if len(data) >= 12 and struct.unpack_from("<I", data, 0)[0] == GLB_MAGIC:
            version, length = struct.unpack_from("<II", data, 4)
            if version != 2:
                raise GltfError("GLB version %d (only 2 is supported)" % version)
            pos, js = 12, None
            while pos + 8 <= min(length, len(data)):
                clen, ctype = struct.unpack_from("<II", data, pos)
                chunk = data[pos + 8:pos + 8 + clen]
                if ctype == CHUNK_JSON:
                    js = json.loads(chunk.decode("utf-8"))
                elif ctype == CHUNK_BIN and glb_bin is None:
                    glb_bin = chunk
                pos += 8 + clen
            if js is None:
                raise GltfError("GLB without a JSON chunk")
        else:
            try:
                js = json.loads(data.decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                raise GltfError("not a glTF file (%s)" % e)
        self.json = js
        asset = js.get("asset", {})
        if str(asset.get("version", "")) != "2.0":
            raise GltfError("asset.version is %r (glTF 2.0 required)" % asset.get("version"))
        self.buffers = []
        for k, b in enumerate(js.get("buffers", [])):
            uri = b.get("uri")
            if uri is None:
                if glb_bin is None:
                    raise GltfError("buffer %d has no uri and there is no GLB binary chunk" % k)
                self.buffers.append(glb_bin)
            elif uri.startswith("data:"):
                self.buffers.append(_decode_data_uri(uri)[0])
            else:
                self.buffers.append(self._read_external(uri, "buffer %d" % k))
            if len(self.buffers[-1]) < b.get("byteLength", 0):
                raise GltfError("buffer %d is shorter than its byteLength" % k)

    def _read_external(self, uri, what):
        rel = urllib.parse.unquote(uri)
        if os.path.isabs(rel) or rel.startswith(("/", "\\")) or ":" in rel.split("/")[0]:
            raise GltfError("%s uses an absolute path (%s): use a path relative to the model" % (what, uri))
        full = os.path.normpath(os.path.join(self.base_dir, rel))
        if not os.path.exists(full):
            raise GltfError("%s: missing file %s" % (what, rel))
        self.files.append(full)
        with open(full, "rb") as f:
            return f.read()

    # ---- accessors ----------------------------------------------------------------------
    def _view_bytes(self, view_index):
        v = self.json["bufferViews"][view_index]
        buf = self.buffers[v["buffer"]]
        off = v.get("byteOffset", 0)
        return buf, off, v.get("byteLength", 0), v.get("byteStride")

    def accessor(self, index):
        """Accessor data as a float64 (or int64 for integer non-normalized) array (count, n)."""
        a = self.json["accessors"][index]
        dtype = COMPONENTS.get(a["componentType"])
        if dtype is None:
            raise GltfError("accessor %d: component type %d" % (index, a["componentType"]))
        n = NUM_COMPONENTS[a["type"]]
        count = a["count"]
        itemsize = np.dtype(dtype).itemsize
        if "bufferView" in a:
            buf, off, length, stride = self._view_bytes(a["bufferView"])
            off += a.get("byteOffset", 0)
            stride = stride or itemsize * n
            if count and off + stride * (count - 1) + itemsize * n > len(buf):
                raise GltfError("accessor %d reads past the end of its buffer" % index)
            arr = np.ndarray(shape=(count, n), dtype=np.dtype(dtype).newbyteorder("<"), buffer=buf, offset=off,
                             strides=(stride, itemsize)).copy()
        else:
            arr = np.zeros((count, n), dtype=dtype)
        if "sparse" in a:
            sp = a["sparse"]
            ib, ioff, _, _ = self._view_bytes(sp["indices"]["bufferView"])
            idt = COMPONENTS[sp["indices"]["componentType"]]
            idx = np.frombuffer(ib, dtype=idt, count=sp["count"], offset=ioff + sp["indices"].get("byteOffset", 0))
            vb, voff, _, _ = self._view_bytes(sp["values"]["bufferView"])
            vals = np.frombuffer(vb, dtype=dtype, count=sp["count"] * n,
                                 offset=voff + sp["values"].get("byteOffset", 0)).reshape(-1, n)
            arr = arr.copy()
            arr[idx.astype(np.int64)] = vals
        if a.get("normalized") and dtype != np.float32:
            info = np.iinfo(dtype)
            out = arr.astype(np.float64) / float(info.max)
            return np.maximum(out, -1.0)
        if dtype == np.float32:
            return arr.astype(np.float64)
        return arr.astype(np.int64)

    # ---- images -------------------------------------------------------------------------
    def image(self, index):
        """(bytes, mime type, name) of an image."""
        im = self.json["images"][index]
        name = im.get("name") or im.get("uri") or ("image%d" % index)
        if "uri" in im:
            uri = im["uri"]
            if uri.startswith("data:"):
                data, mime = _decode_data_uri(uri)
            else:
                data = self._read_external(uri, "image %d" % index)
                ext = os.path.splitext(urllib.parse.unquote(uri))[1].lower()
                mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(ext, "")
        elif "bufferView" in im:
            buf, off, length, _ = self._view_bytes(im["bufferView"])
            data, mime = buf[off:off + length], im.get("mimeType", "")
        else:
            raise GltfError("image %d has neither uri nor bufferView" % index)
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            mime = "image/png"
        elif data[:3] == b"\xff\xd8\xff":
            mime = "image/jpeg"
        return data, mime, name

    # ---- scene graph --------------------------------------------------------------------
    def root_nodes(self):
        js = self.json
        scenes = js.get("scenes", [])
        if scenes:
            return list(scenes[js.get("scene", 0)].get("nodes", []))
        children = {c for n in js.get("nodes", []) for c in n.get("children", [])}
        return [k for k in range(len(js.get("nodes", []))) if k not in children]

    def walk(self):
        """Yields (node index, node dict, world matrix, ancestor names) depth first."""
        nodes = self.json.get("nodes", [])
        stack = [(k, np.eye(4), ()) for k in reversed(self.root_nodes())]
        seen = set()
        while stack:
            k, parent, names = stack.pop()
            if k in seen or k >= len(nodes):
                continue
            seen.add(k)
            node = nodes[k]
            world = parent @ node_local_matrix(node)
            yield k, node, world, names
            for c in reversed(node.get("children", [])):
                stack.append((c, world, names + (node.get("name", ""),)))

    def primitives(self, mesh_index):
        """Yields dicts: mode, positions, normals, uvs {set: array}, colors, indices, material."""
        mesh = self.json["meshes"][mesh_index]
        for p in mesh.get("primitives", []):
            attrs = p.get("attributes", {})
            if "POSITION" not in attrs:
                raise GltfError("mesh %r: primitive without POSITION" % mesh.get("name", mesh_index))
            out = {
                "mode": p.get("mode", MODE_TRIANGLES),
                "positions": self.accessor(attrs["POSITION"]),
                "normals": self.accessor(attrs["NORMAL"]) if "NORMAL" in attrs else None,
                "uvs": {int(k[9:]): self.accessor(v) for k, v in attrs.items() if k.startswith("TEXCOORD_")},
                "colors": self.accessor(attrs["COLOR_0"]) if "COLOR_0" in attrs else None,
                "indices": self.accessor(p["indices"])[:, 0] if "indices" in p else None,
                "material": p.get("material"),
                "targets": len(p.get("targets", [])),
            }
            yield out


def triangles_from(mode, indices, count):
    """Triangle list (m, 3) of a primitive (TRIANGLES / STRIP / FAN)."""
    idx = np.arange(count) if indices is None else np.asarray(indices, dtype=np.int64)
    if mode == MODE_TRIANGLES:
        return idx[:len(idx) // 3 * 3].reshape(-1, 3)
    if mode == MODE_TRIANGLE_STRIP:
        tris = []
        for k in range(len(idx) - 2):
            a, b, c = idx[k], idx[k + 1], idx[k + 2]
            tris.append((a, b, c) if k % 2 == 0 else (b, a, c))
        return np.array(tris, dtype=np.int64).reshape(-1, 3)
    if mode == MODE_TRIANGLE_FAN:
        return np.array([(idx[0], idx[k], idx[k + 1]) for k in range(1, len(idx) - 1)], dtype=np.int64).reshape(-1, 3)
    raise GltfError("not a triangle mode: %d" % mode)


def segments_from(mode, indices, count):
    """Line segments (m, 2) of a LINES / LINE_LOOP / LINE_STRIP primitive."""
    idx = np.arange(count) if indices is None else np.asarray(indices, dtype=np.int64)
    if mode == MODE_LINES:
        return idx[:len(idx) // 2 * 2].reshape(-1, 2)
    if mode == MODE_LINE_STRIP:
        return np.stack([idx[:-1], idx[1:]], axis=1)
    if mode == MODE_LINE_LOOP:
        return np.stack([idx, np.roll(idx, -1)], axis=1)
    raise GltfError("not a line mode: %d" % mode)


# ---------------------------------------------------------------------------------------------
# Writer


class GltfBuilder:
    """Builds a glTF 2.0 asset in memory; write_glb() or write_gltf() saves it."""

    def __init__(self, generator="OpenScreamer RTX tools/content"):
        self.js = {"asset": {"version": "2.0", "generator": generator}, "scene": 0, "scenes": [{"nodes": []}],
                   "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": [],
                   "buffers": [], "textures": [], "images": [], "samplers": []}
        self.bin = bytearray()
        self.external_images = {}  # uri -> bytes (write_gltf)

    def _view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        view = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            view["target"] = target
        self.bin += data
        self.js["bufferViews"].append(view)
        return len(self.js["bufferViews"]) - 1

    def _accessor(self, arr, ctype, kind, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        view = self._view(arr.tobytes(), target)
        acc = {"bufferView": view, "componentType": ctype, "count": int(arr.shape[0]), "type": kind}
        if minmax:
            acc["min"] = [float(v) for v in arr.min(axis=0)]
            acc["max"] = [float(v) for v in arr.max(axis=0)]
        self.js["accessors"].append(acc)
        return len(self.js["accessors"]) - 1

    def add_image(self, data, mime, name, uri=None):
        """Embedded (bufferView) image, or external file `uri` (write_gltf only)."""
        img = {"name": name}
        if uri:
            img["uri"] = uri
            self.external_images[uri] = data
        else:
            img["bufferView"] = self._view(data)
            img["mimeType"] = mime
        self.js["images"].append(img)
        if not self.js["samplers"]:
            # Linear mipmapped filtering, repeat (the defaults made explicit).
            self.js["samplers"].append({"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497})
        self.js["textures"].append({"source": len(self.js["images"]) - 1, "sampler": 0})
        return len(self.js["textures"]) - 1

    def add_material(self, name, color=(1, 1, 1, 1), texture=None, roughness=0.6, metallic=0.0, emissive=None,
                     alpha_mode=None, cutoff=0.5, double_sided=False, unlit=False):
        pbr = {"baseColorFactor": [float(c) for c in color], "roughnessFactor": float(roughness),
               "metallicFactor": float(metallic)}
        if texture is not None:
            pbr["baseColorTexture"] = {"index": texture}
        mat = {"name": name, "pbrMetallicRoughness": pbr}
        if emissive is not None:
            mat["emissiveFactor"] = [float(c) for c in emissive]
        if alpha_mode:
            mat["alphaMode"] = alpha_mode
            if alpha_mode == "MASK":
                mat["alphaCutoff"] = float(cutoff)
        if double_sided:
            mat["doubleSided"] = True
        if unlit:
            mat["extensions"] = {"KHR_materials_unlit": {}}
            used = self.js.setdefault("extensionsUsed", [])
            if "KHR_materials_unlit" not in used:
                used.append("KHR_materials_unlit")
        self.js["materials"].append(mat)
        return len(self.js["materials"]) - 1

    def add_mesh(self, name, primitives):
        """primitives: list of dicts with positions (n,3), normals (n,3), uvs (n,2) or None,
        indices (m,3), material, optional colors (n,4) floats."""
        prims = []
        for p in primitives:
            pos = np.asarray(p["positions"], dtype=np.float32)
            if len(pos) == 0:
                continue
            attrs = {"POSITION": self._accessor(pos, 5126, "VEC3", 34962, minmax=True)}
            if p.get("normals") is not None:
                nrm = np.asarray(p["normals"], dtype=np.float32)
                nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
                attrs["NORMAL"] = self._accessor(nrm, 5126, "VEC3", 34962)
            if p.get("uvs") is not None:
                attrs["TEXCOORD_0"] = self._accessor(np.asarray(p["uvs"], dtype=np.float32), 5126, "VEC2", 34962)
            if p.get("colors") is not None:
                attrs["COLOR_0"] = self._accessor(np.asarray(p["colors"], dtype=np.float32), 5126, "VEC4", 34962)
            idx = np.asarray(p["indices"], dtype=np.uint32).reshape(-1)
            prim = {"attributes": attrs, "indices": self._accessor(idx.reshape(-1, 1), 5125, "SCALAR", 34963),
                    "mode": MODE_TRIANGLES}
            if p.get("material") is not None:
                prim["material"] = p["material"]
            prims.append(prim)
        self.js["meshes"].append({"name": name, "primitives": prims})
        return len(self.js["meshes"]) - 1

    def add_line_mesh(self, name, points, loop=True):
        pos = np.asarray(points, dtype=np.float32)
        attrs = {"POSITION": self._accessor(pos, 5126, "VEC3", 34962, minmax=True)}
        self.js["meshes"].append({"name": name, "primitives": [
            {"attributes": attrs, "mode": MODE_LINE_LOOP if loop else MODE_LINE_STRIP}]})
        return len(self.js["meshes"]) - 1

    def add_node(self, name, mesh=None, translation=None, rotation=None, scale=None, children=None, root=True):
        node = {"name": name}
        if mesh is not None:
            node["mesh"] = mesh
        if translation is not None:
            node["translation"] = [float(v) for v in translation]
        if rotation is not None:
            node["rotation"] = [float(v) for v in rotation]
        if scale is not None:
            node["scale"] = [float(v) for v in scale]
        if children:
            node["children"] = list(children)
        self.js["nodes"].append(node)
        k = len(self.js["nodes"]) - 1
        if root:
            self.js["scenes"][0]["nodes"].append(k)
        return k

    def _finish(self):
        js = dict(self.js)
        for key in ("textures", "images", "samplers", "materials"):
            if not js[key]:
                del js[key]
        while len(self.bin) % 4:
            self.bin.append(0)
        return js

    def write_glb(self, path):
        js = self._finish()
        js["buffers"] = [{"byteLength": len(self.bin)}]
        text = json.dumps(js, separators=(",", ":")).encode("utf-8")
        text += b" " * ((4 - len(text) % 4) % 4)
        total = 12 + 8 + len(text) + 8 + len(self.bin)
        with open(path, "wb") as f:
            f.write(struct.pack("<III", GLB_MAGIC, 2, total))
            f.write(struct.pack("<II", len(text), CHUNK_JSON) + text)
            f.write(struct.pack("<II", len(self.bin), CHUNK_BIN) + bytes(self.bin))

    def write_gltf(self, path, bin_name=None):
        js = self._finish()
        base = os.path.dirname(os.path.abspath(path))
        bin_name = bin_name or os.path.splitext(os.path.basename(path))[0] + ".bin"
        js["buffers"] = [{"uri": bin_name, "byteLength": len(self.bin)}]
        with open(os.path.join(base, bin_name), "wb") as f:
            f.write(bytes(self.bin))
        for uri, data in self.external_images.items():
            full = os.path.join(base, uri)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(data)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(js, f, indent=1)
            f.write("\n")


# ---------------------------------------------------------------------------------------------
# Repacking and inspection


def repack(src, dst):
    """Rewrites a glTF asset as .glb or .gltf (+ .bin), chosen by dst's extension: all buffers
    merged into one, every image embedded in a bufferView. The JSON is otherwise unchanged
    (nodes, meshes, accessors, materials, extensions), so a reader sees the same asset."""
    g = Gltf(src)
    js = json.loads(json.dumps(g.json))
    out = bytearray()
    starts = []
    for b in g.buffers:
        while len(out) % 16:
            out.append(0)
        starts.append(len(out))
        out += b
    for v in js.get("bufferViews", []):
        v["byteOffset"] = v.get("byteOffset", 0) + starts[v["buffer"]]
        v["buffer"] = 0
    for k, im in enumerate(js.get("images", [])):
        if "uri" not in im:
            continue
        data, mime, _ = g.image(k)
        while len(out) % 4:
            out.append(0)
        js.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": len(out), "byteLength": len(data)})
        out += data
        del im["uri"]
        im["bufferView"] = len(js["bufferViews"]) - 1
        im["mimeType"] = mime or "image/png"
    while len(out) % 4:
        out.append(0)
    if not out:
        js.pop("buffers", None)
    if dst.lower().endswith(".glb"):
        if out:
            js["buffers"] = [{"byteLength": len(out)}]
        text = json.dumps(js, separators=(",", ":")).encode("utf-8")
        text += b" " * ((4 - len(text) % 4) % 4)
        total = 12 + 8 + len(text) + (8 + len(out) if out else 0)
        with open(dst, "wb") as f:
            f.write(struct.pack("<III", GLB_MAGIC, 2, total))
            f.write(struct.pack("<II", len(text), CHUNK_JSON) + text)
            if out:
                f.write(struct.pack("<II", len(out), CHUNK_BIN) + bytes(out))
    else:
        bin_name = os.path.splitext(os.path.basename(dst))[0] + ".bin"
        if out:
            js["buffers"] = [{"uri": bin_name, "byteLength": len(out)}]
            with open(os.path.join(os.path.dirname(os.path.abspath(dst)), bin_name), "wb") as f:
                f.write(bytes(out))
        with open(dst, "w", encoding="utf-8", newline="\n") as f:
            json.dump(js, f, indent=1)
            f.write("\n")


def summary(path):
    """Human-readable summary of an asset: nodes with meshes, triangle counts, materials."""
    g = Gltf(path)
    js = g.json
    lines = ["%s: glTF %s, generator %r" % (path, js["asset"].get("version"), js["asset"].get("generator", ""))]
    tris = 0
    for k, node, world, names in g.walk():
        if "mesh" not in node:
            continue
        n = 0
        for p in g.primitives(node["mesh"]):
            if p["mode"] in (MODE_TRIANGLES, MODE_TRIANGLE_STRIP, MODE_TRIANGLE_FAN):
                count = len(p["positions"]) if p["indices"] is None else len(p["indices"])
                n += len(triangles_from(p["mode"], p["indices"], count))
        tris += n
        t = world[:3, 3]
        lines.append("  node %-28s mesh %-22s %7d triangles at (%.2f, %.2f, %.2f)" % (
            node.get("name", k), js["meshes"][node["mesh"]].get("name", node["mesh"]), n, t[0], t[1], t[2]))
    lines.append("  %d triangles, %d materials, %d images, extensions used: %s" % (
        tris, len(js.get("materials", [])), len(js.get("images", [])), ", ".join(js.get("extensionsUsed", [])) or "-"))
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "info":
        print(summary(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == "repack":
        repack(sys.argv[2], sys.argv[3])
        print("wrote", sys.argv[3])
    else:
        print("usage: gltf_io.py info MODEL.gltf|.glb\n       gltf_io.py repack SRC.gltf|.glb DST.gltf|.glb")
        sys.exit(2)
