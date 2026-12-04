"""Writer of the engine's runtime pack format (.scpk), read by src/ContentPack.cpp.

Layout (little endian, every chunk payload padded to a multiple of 4 bytes):

    char magic[4] "SCPK", u32 version (1), u32 pack type (1 track, 2 car), u32 chunk count
    chunks: char tag[4], u32 payload size (unpadded), payload, padding

    META  UTF-8 "key=value" lines: id, name, version, author, license, description, builder
    VERT  vertices, 48 bytes each (src/Scene.h Vertex): float pos[3], normal[3], uv[2],
          u32 colour RGBA8, u32 pattern, u32 texBase, u32 texSize. Engine space (left-handed,
          +Y up, metres); pack materials use pattern 7 (bits 8..13 depth layer),
          texBase = texture layer (0xFFFFFFFF = untextured), texSize = material flags.
    INDX  u32 indices into this pack's VERT (front faces clockwise)
    PART  64-byte records as in .scrm: char name[32], u32 indexStart, indexCount, kind, reserved,
          float offset[3], float radius. Kinds: 0 track, 1 car body, 3 wheel (rotates about its
          X axis, front wheels steer; vertices relative to the wheel centre `offset`),
          4 brake lamps (lit copy, drawn while braking), 5 boost lamps (while accelerating hard)
    TEXS  u32 layer size, u32 layer count, then per layer: u32 byte size, PNG data (padded)
    CARS  float top speed (m/s), grip (m/s^2), acceleration scale, braking scale, mass (kg),
          length, width, height, wheelbase, track width (m)
    ENVR  float fog[3], float skyTop[3] (0..1), u32 laps, u32 reserved
    SKY_  u32 byte size, PNG panorama 512x256 in the engine layout (see the contributor guide)
    PATH  one per grid slot, in slot order (slot 0 = car 0): u32 n, then n x float4
          (x, y, z, bank): the racing line rotated to start abreast of the slot (closed loop,
          ~1 m steps), shifted sideways to the slot's lane at the start, blended to the line
          over 150 m and back to the lane over the last 120 m of the lap
    GRID  u32 n, n x float4 (x, y, z, lateral offset from the line at the start, + = right)
    Unknown chunks are skipped by every reader (forward compatibility).

Material flags (texSize of pattern 7 vertices): bit 0 alpha mask, bit 1 unlit (emissive),
bits 8..15 alpha cutoff x 255, bits 16..23 roughness x 255, bits 24..31 metallic x 255.
"""

import struct

import numpy as np

MAGIC = b"SCPK"
VERSION = 1
TYPE_TRACK, TYPE_CAR = 1, 2
PATTERN_PACK = 7
NO_TEXTURE = 0xFFFFFFFF
FLAG_MASK, FLAG_UNLIT = 1, 2
KIND_TRACK, KIND_BODY, KIND_WHEEL, KIND_BRAKE_LAMP, KIND_BOOST_LAMP = 0, 1, 3, 4, 5
LAMP_DEPTH_LAYER = 12

VERTEX = np.dtype([("pos", "<f4", 3), ("nrm", "<f4", 3), ("uv", "<f4", 2), ("color", "<u4"),
                   ("pattern", "<u4"), ("texBase", "<u4"), ("texSize", "<u4")])
assert VERTEX.itemsize == 48


def material_flags(mask, unlit, cutoff, roughness, metallic):
    q = lambda v: int(round(max(0.0, min(1.0, v)) * 255))  # noqa: E731
    return (FLAG_MASK if mask else 0) | (FLAG_UNLIT if unlit else 0) | (q(cutoff) << 8) | \
        (q(roughness) << 16) | (q(metallic) << 24)


class ScpkWriter:
    def __init__(self, pack_type):
        self.pack_type = pack_type
        self.chunks = []

    def chunk(self, tag, payload):
        assert len(tag) == 4
        self.chunks.append((tag.encode("ascii"), bytes(payload)))

    def meta(self, items):
        text = "".join("%s=%s\n" % (k, str(v).replace("\n", " ")) for k, v in items.items())
        self.chunk("META", text.encode("utf-8"))

    def geometry(self, vertices, indices, parts):
        """vertices: VERTEX array; indices: u32 array; parts: (name, start, count, kind, offset, radius)."""
        self.chunk("VERT", np.ascontiguousarray(vertices, dtype=VERTEX).tobytes())
        self.chunk("INDX", np.ascontiguousarray(indices, dtype="<u4").tobytes())
        rec = b""
        for name, start, count, kind, offset, radius in parts:
            rec += name.encode("utf-8")[:31].ljust(32, b"\0")
            rec += struct.pack("<4I4f", start, count, kind, 0, *offset, radius)
        self.chunk("PART", rec)

    def textures(self, size, pngs):
        data = struct.pack("<II", size, len(pngs))
        for png in pngs:
            data += struct.pack("<I", len(png)) + png + b"\0" * ((4 - len(png) % 4) % 4)
        self.chunk("TEXS", data)

    def car(self, top_speed, grip, accel, brake, mass, length, width, height, wheelbase, track):
        self.chunk("CARS", struct.pack("<10f", top_speed, grip, accel, brake, mass, length, width, height,
                                       wheelbase, track))

    def environment(self, fog, sky_top, laps):
        self.chunk("ENVR", struct.pack("<6f2I", *fog, *sky_top, laps, 0))

    def sky(self, png):
        self.chunk("SKY_", struct.pack("<I", len(png)) + png)

    def path(self, points):
        pts = np.asarray(points, dtype="<f4").reshape(-1, 4)
        self.chunk("PATH", struct.pack("<I", len(pts)) + pts.tobytes())

    def grid(self, slots):
        s = np.asarray(slots, dtype="<f4").reshape(-1, 4)
        self.chunk("GRID", struct.pack("<I", len(s)) + s.tobytes())

    def write(self, path):
        with open(path, "wb") as f:
            f.write(MAGIC + struct.pack("<3I", VERSION, self.pack_type, len(self.chunks)))
            for tag, payload in self.chunks:
                f.write(tag + struct.pack("<I", len(payload)) + payload)
                f.write(b"\0" * ((4 - len(payload) % 4) % 4))


# ---------------------------------------------------------------------------------------------
# Reader (round-trip checks of pack_build.py, tests, previews)

CAR_FIELDS = ("top_speed", "grip", "accel", "brake", "mass", "length", "width", "height", "wheelbase", "track")


class ScpkError(Exception):
    pass


def read(path):
    """Parses a .scpk file into a dict; raises ScpkError on any structural problem."""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 16 or data[:4] != MAGIC:
        raise ScpkError("not a .scpk file")
    version, pack_type, count = struct.unpack_from("<3I", data, 4)
    if version != VERSION:
        raise ScpkError("version %d (this reader knows %d)" % (version, VERSION))
    if pack_type not in (TYPE_TRACK, TYPE_CAR):
        raise ScpkError("unknown pack type %d" % pack_type)
    out = {"version": version, "type": pack_type, "meta": {}, "vertices": np.zeros(0, VERTEX),
           "indices": np.zeros(0, "<u4"), "parts": [], "texture_size": 0, "textures": [], "car": None,
           "environment": None, "sky": None, "paths": [], "grid": np.zeros((0, 4), "<f4"), "tags": []}
    pos = 16
    for _ in range(count):
        if pos + 8 > len(data):
            raise ScpkError("truncated chunk header at %d" % pos)
        tag = data[pos:pos + 4].decode("ascii", "replace")
        size = struct.unpack_from("<I", data, pos + 4)[0]
        body = data[pos + 8:pos + 8 + size]
        if len(body) != size:
            raise ScpkError("chunk %s truncated" % tag)
        pos += 8 + size + (4 - size % 4) % 4
        out["tags"].append(tag)
        if tag == "META":
            for line in body.decode("utf-8").splitlines():
                k, _, v = line.partition("=")
                out["meta"][k] = v
        elif tag == "VERT":
            if size % VERTEX.itemsize:
                raise ScpkError("VERT size %d is not a multiple of 48" % size)
            out["vertices"] = np.frombuffer(body, dtype=VERTEX).copy()
        elif tag == "INDX":
            if size % 4:
                raise ScpkError("INDX size is not a multiple of 4")
            out["indices"] = np.frombuffer(body, dtype="<u4").copy()
        elif tag == "PART":
            if size % 64:
                raise ScpkError("PART size is not a multiple of 64")
            for k in range(size // 64):
                rec = body[k * 64:(k + 1) * 64]
                name = rec[:32].split(b"\0")[0].decode("utf-8", "replace")
                start, n, kind, _ = struct.unpack_from("<4I", rec, 32)
                ox, oy, oz, radius = struct.unpack_from("<4f", rec, 48)
                out["parts"].append({"name": name, "start": start, "count": n, "kind": kind,
                                     "offset": (ox, oy, oz), "radius": radius})
        elif tag == "TEXS":
            tsize, layers = struct.unpack_from("<II", body, 0)
            p = 8
            pngs = []
            for _ in range(layers):
                if p + 4 > size:
                    raise ScpkError("TEXS truncated")
                n = struct.unpack_from("<I", body, p)[0]
                pngs.append(body[p + 4:p + 4 + n])
                if len(pngs[-1]) != n:
                    raise ScpkError("TEXS layer truncated")
                p += 4 + n + (4 - n % 4) % 4
            out["texture_size"], out["textures"] = tsize, pngs
        elif tag == "CARS":
            out["car"] = dict(zip(CAR_FIELDS, struct.unpack_from("<10f", body, 0)))
        elif tag == "ENVR":
            v = struct.unpack_from("<6f2I", body, 0)
            out["environment"] = {"fog": v[0:3], "sky_top": v[3:6], "laps": v[6]}
        elif tag == "SKY_":
            n = struct.unpack_from("<I", body, 0)[0]
            out["sky"] = body[4:4 + n]
        elif tag == "PATH":
            n = struct.unpack_from("<I", body, 0)[0]
            if 4 + n * 16 != size:
                raise ScpkError("PATH size mismatch")
            out["paths"].append(np.frombuffer(body, dtype="<f4", count=n * 4, offset=4).reshape(n, 4).copy())
        elif tag == "GRID":
            n = struct.unpack_from("<I", body, 0)[0]
            if 4 + n * 16 != size:
                raise ScpkError("GRID size mismatch")
            out["grid"] = np.frombuffer(body, dtype="<f4", count=n * 4, offset=4).reshape(n, 4).copy()
        # Unknown chunks are skipped (forward compatibility), as the engine does.
    return out


def validate(pack):
    """Structural checks the engine also makes (src/ContentPack.cpp). Returns a list of errors."""
    errors = []
    v, idx = pack["vertices"], pack["indices"]
    if len(v) == 0 or len(idx) == 0:
        errors.append("no geometry")
    if len(idx) % 3:
        errors.append("index count is not a multiple of 3")
    if len(idx) and int(idx.max()) >= len(v):
        errors.append("index out of range")
    if len(v) and not np.all(np.isfinite(v["pos"])):
        errors.append("non-finite vertex positions")
    layers = len(pack["textures"])
    pat = v["pattern"] & 0xFF if len(v) else np.zeros(0)
    if len(v) and np.any(pat != PATTERN_PACK):
        errors.append("vertices with a pattern other than 7")
    tex = v["texBase"] if len(v) else np.zeros(0)
    if len(v) and np.any((tex != NO_TEXTURE) & (tex >= layers)):
        errors.append("texture layer out of range")
    for p in pack["parts"]:
        if p["start"] % 3 or p["count"] % 3 or p["start"] + p["count"] > len(idx):
            errors.append("part %s: bad index range" % p["name"])
    kinds = [p["kind"] for p in pack["parts"]]
    if pack["type"] == TYPE_CAR:
        if kinds.count(KIND_BODY) != 1:
            errors.append("car: needs exactly one body part")
        if kinds.count(KIND_WHEEL) != 4:
            errors.append("car: needs four wheel parts")
        if pack["car"] is None:
            errors.append("car: CARS chunk missing")
    else:
        if kinds.count(KIND_TRACK) != 1:
            errors.append("track: needs exactly one track part")
        if not pack["paths"]:
            errors.append("track: no PATH chunk")
        for k, path in enumerate(pack["paths"]):
            if len(path) < 4 or not np.all(np.isfinite(path)):
                errors.append("path %d: too short or non-finite" % k)
        if len(pack["paths"]) > 10:
            errors.append("track: more than 10 grid slots")
    return errors
