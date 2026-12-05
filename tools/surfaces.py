r"""Road surfaces of the exported tracks: the unified surface classes, the per-face surface ids
written into the .scrm (SURF chunk) by the exporters, and the coverage report.

    python -I tools\surfaces.py report X.scrm [Y.scrm ...] [--json OUT.json]
    python -I tools\surfaces.py dump X.scrm          the chunk's table and run statistics

SURF chunk (optional, after the racing lines and after VEG1 when there is one; the engine and
tools/scrm_io.py walk the chunks, older readers stop before it). Little endian:
    char magic[4] "SURF", u32 version (1), u32 chunkBytes (the whole chunk, header included)
    u32 game (0 unknown, 1 Screamer, 2 Screamer 2, 3 Screamer Rally), u32 defaultTyre (0 slick,
        1 rain, 2 snow: the tyre the original game gives a car without a setup on this track)
    u32 trackIndexStart, u32 trackTriangles   the track part these ids belong to (check: the
        reader uses the per-face ids only when both match the file's track part)
    u32 entryCount (<= 255); entry[entryCount], 48 bytes:
        u8 class (unified surface class, CLASSES below), u8 flags (FLAG_*), u8 smoke (flags:
        bit 0 smoke colour 1, bit 1 colour 2, bit 2 dust only above 20 km/h), u8 dispersion,
        u8 rollSound (0 none, n = TIRESn), u8 skidSound (0 none, n = SKIDn), u8 bumpiness (0..4),
        i8 kind (the game's ROAD KINDS id, -1 = derived from the material),
        float grip[3]     slick, rain, snow, normalised: dry asphalt with slicks = 1.0
        float gripRaw[3]  the game's own values (0 when derived)
        char name[16]
        Entry 0 is always "none" (walls, plants, signs: no surface).
    u32 runCount; u32 run[runCount]   per-face ids of the track part in index order, run-length
        coded: count << 8 | entry (count < 2^24)
    u32 materialCount; material[materialCount], 12 bytes: u32 texBase, u32 texSize, u16 entry,
        u16 0   the entry covering most area per material: the fallback when the track part was
        changed after the export (tools that rebuild the geometry)

Per-face ids come from the exporters' face records (tools/export_track.py, tools/rally/
export_rally.py): every road-piece polygon knows its placement, so
    Screamer 2 / Rally   road pieces carry the game's ROAD KINDS id (MMP field 15): the entry is
                         that kind with its grips, bumpiness, smoke and sounds;
    Screamer 1           the game's own rule: a road-piece block whose name has 'e' as 4th letter
                         (mesh name[3] == 'e') is rough ground (grass physics); the class comes
                         from the material (tools/hd_materials.py classification) and that rule;
    every game           scenery floors, ground fill and pieces without a known kind: the class
                         of their material, flagged off-road / derived.
"""

import json
import math
import os
import struct
import sys
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

VERSION = 1
MAX_FACES = 10_000_000
MAX_ENTRIES = 255
GAMES = {"": 0, "S1": 1, "S2": 2, "SR": 3}
GAME_NAMES = {v: k for k, v in GAMES.items()}
TYRES = ("slick", "rain", "snow")

# Unified surface classes: id = position. Grips, bumpiness, smoke and sounds per class come from
# the decoded data (tools/physics_decode.py: medians of the road kinds of each class).
CLASSES = [
    ("none", "no surface (walls, plants, signs)"),
    ("asphalt", "dry asphalt"),
    ("asphalt_wet", "wet asphalt (England, Wales)"),
    ("asphalt_broken", "broken asphalt"),
    ("asphalt_snowy", "asphalt with snow or ice"),
    ("concrete", "concrete, paving, town streets"),
    ("cobbles", "cobbles"),
    ("cobbles_icy", "icy cobbles"),
    ("gravel", "gravel"),
    ("dirt", "dirt road, earth"),
    ("hard_earth", "hard-packed earth (gorge)"),
    ("grass", "grass"),
    ("grass_wet", "wet grass"),
    ("grass_dirt", "grass mixed with dirt or asphalt"),
    ("mud", "mud"),
    ("sand", "sand"),
    ("snow", "snow"),
    ("wood", "wooden planks"),
    ("water", "river ford"),
    ("rock", "rock / cliff border"),
    ("metal", "metal floor"),
]
CLASS_KEYS = [k for k, _ in CLASSES]
CID = {k: i for i, k in enumerate(CLASS_KEYS)}

FLAG_ROAD = 1        # carriageway
FLAG_VERGE = 2       # beside the carriageway, drivable (grass, mud, borders)
FLAG_COVERED = 4     # tunnel / gallery: stays dry in rain
FLAG_OFFROAD = 8     # scenery floor or ground fill
FLAG_ROUGH = 16      # Screamer 1 rough piece (name[3] == 'e'): grass physics in the original
FLAG_DERIVED = 32    # no original grip numbers: grips of the class

# Default class properties used before the decoded table exists and for classes no game kind
# covers (concrete, metal for Screamer 1): relative to dry asphalt, no game numbers.
FALLBACK = {"none": None}


def kind_class(name, slick, rain, snow):
    """(class id, flags) of a ROAD KINDS row from its Italian / English comment name and grips."""
    n = name.lower().replace("'", "").strip()
    flags = FLAG_ROAD
    covered = any(w in n for w in ("galleria", "tunnel"))
    if covered:
        flags |= FLAG_COVERED

    def asphalt_family():
        if slick < 1.0:
            return CID["asphalt_snowy"]
        if rain > slick:
            return CID["asphalt_wet"]
        return CID["asphalt"]

    if "neve" in n and "asfalto" in n:
        cls = CID["asphalt_snowy"]
    elif "rovinato" in n:
        cls = CID["asphalt_broken"]
    elif n.startswith("asfalto") or n in ("galleria", "tunnel", "bridge"):
        cls = asphalt_family()
    elif "lastricato" in n or "cobble" in n:
        cls = CID["cobbles_icy"] if slick < 1.0 else CID["cobbles"]
    elif "ghiaia" in n:
        cls = CID["gravel"]
    elif "gola" in n:
        cls = CID["hard_earth"]
    elif n.startswith("erba"):
        if "bagnata" in n:
            cls = CID["grass_wet"]
        elif "sterrato" in n or "asfalto" in n:
            cls = CID["grass_dirt"]
        else:
            cls = CID["grass"]
        flags = (flags & ~FLAG_ROAD) | FLAG_VERGE
    elif n.startswith("sterrato") or n.startswith("terra"):
        cls = CID["dirt"]
    elif n.startswith("fango"):
        cls, flags = CID["mud"], FLAG_VERGE
    elif n.startswith("sabbia"):
        cls = CID["sand"]
    elif n.startswith("neve"):
        cls = CID["snow"]
    elif "legno" in n or n == "ponte":
        cls = CID["wood"]
    elif n.startswith("fiume"):
        cls, flags = CID["water"], FLAG_VERGE
    elif n.startswith("citta"):
        cls = CID["concrete"]
    elif "border" in n:
        cls, flags = CID["rock"], FLAG_VERGE
    else:
        cls = CID["asphalt"]
    return cls, flags


def _median(v):
    v = sorted(v)
    if not v:
        return None
    m = len(v) // 2
    return v[m] if len(v) % 2 else 0.5 * (v[m - 1] + v[m])


def _mode(v):
    return Counter(v).most_common(1)[0][0] if v else None


def grip_reference(tracks):
    """Median slick grip of the dry asphalt kinds of Screamer 2 and Rally (the 1.0 of the
    normalised grips)."""
    vals = [k["grip"][0] for t in tracks for k in t["road_kinds"] if k["cls"] == "asphalt"]
    return _median(vals) or 1.0


# Classes no game kind covers take a neighbour's numbers (documented; grips stay relative).
BORROW = {"concrete": "asphalt", "metal": "asphalt", "rock": "gravel", "cobbles_icy": "cobbles",
          "grass_wet": "grass", "hard_earth": "dirt"}


def class_table(tracks):
    """Unified class table from the decoded road kinds: per class the median grips (normalised),
    bumpiness, and the most common smoke, dispersion and sounds of its member kinds."""
    ref = grip_reference(tracks)
    members = defaultdict(list)
    for t in tracks:
        for k in t["road_kinds"]:
            members[k["cls"]].append((t, k))
    out = []
    for cid, (key, desc) in enumerate(CLASSES):
        ms = members.get(key, [])
        row = {"id": cid, "key": key, "description": desc, "reference_slick_grip": ref,
               "members": ["%s MAP%d %s (%d)" % (t["game"], t["map"], k["name"], k["id"]) for t, k in ms]}
        if key == "none":
            row.update(grip=None, bump=None, smoke=0, dispersion=0, roll_sound=0, skid_sound=0)
        elif ms:
            row["grip"] = [round(_median([k["grip"][j] for _, k in ms]) / ref, 3) for j in range(3)]
            row["bump"] = _median([k["bump"] for _, k in ms])
            row["smoke"] = _mode([k["smoke"] for _, k in ms])
            row["dispersion"] = _mode([k["dispersion"] for _, k in ms])
            row["roll_sound"] = _mode([k["roll_sound"] for _, k in ms])
            row["skid_sound"] = _mode([k["skid_sound"] for _, k in ms])
        else:
            row["grip"] = None
        out.append(row)
    by = {r["key"]: r for r in out}
    for r in out:
        if r["key"] != "none" and r["grip"] is None:
            src = by.get(BORROW.get(r["key"], "asphalt"))
            for f in ("grip", "bump", "smoke", "dispersion", "roll_sound", "skid_sound"):
                r[f] = src.get(f)
            r["source"] = "no game kind: numbers of '%s'" % src["key"]
    return out


# ----------------------------------------------------------------------------------------------
# Chunk codec

class Entry:
    __slots__ = ("cls", "flags", "smoke", "dispersion", "roll", "skid", "bump", "kind", "grip", "grip_raw", "name")

    def __init__(self, cls, flags=0, smoke=0, dispersion=0, roll=0, skid=0, bump=0, kind=-1, grip=(0.0, 0.0, 0.0),
                 grip_raw=(0.0, 0.0, 0.0), name=""):
        self.cls, self.flags, self.smoke, self.dispersion = int(cls), int(flags), int(smoke), int(dispersion)
        self.roll, self.skid, self.bump, self.kind = int(roll), int(skid), int(bump), int(kind)
        self.grip, self.grip_raw, self.name = tuple(float(g) for g in grip), tuple(float(g) for g in grip_raw), name

    def key(self):
        return (self.cls, self.flags, self.kind, self.name)

    def as_dict(self):
        return {"class": CLASS_KEYS[self.cls] if self.cls < len(CLASS_KEYS) else self.cls, "flags": self.flags,
                "smoke": self.smoke, "dispersion": self.dispersion, "roll_sound": self.roll, "skid_sound": self.skid,
                "bump": self.bump, "kind": self.kind, "grip": [round(g, 3) for g in self.grip],
                "grip_raw": [round(g, 3) for g in self.grip_raw], "name": self.name}


class SurfData:
    """Decoded SURF chunk. face_ids: entry per triangle of the track part (np.uint8)."""

    def __init__(self, game=0, default_tyre=0, track_start=0, track_tris=0, entries=None, face_ids=None, materials=None):
        self.game, self.default_tyre = game, default_tyre
        self.track_start, self.track_tris = track_start, track_tris
        self.entries = entries if entries is not None else [Entry(0, name="none")]
        self.face_ids = face_ids if face_ids is not None else np.zeros(0, np.uint8)
        self.materials = materials or {}   # (texBase, texSize) -> entry
        self.tri_keys = None               # set by scrm_io.load_scrm: triangles at load (re-alignment)


def _require(p, size, end):
    if p < 0 or size < 0 or p > end or size > end - p:
        raise ValueError("truncated chunk at %d (%d bytes required)" % (p, size))


def _integer(value, low, high, label):
    if not isinstance(value, (int, np.integer)) or not low <= value <= high:
        raise ValueError("invalid SURF %s" % label)


def _validate_header(game, tyre, start, faces):
    _integer(game, 0, len(GAMES) - 1, "game")
    _integer(tyre, 0, len(TYRES) - 1, "tyre")
    _integer(start, 0, 0xFFFFFFFF, "track start")
    _integer(faces, 0, MAX_FACES, "face count")


def _validate_entries(entries):
    if not 1 <= len(entries) <= MAX_ENTRIES:
        raise ValueError("invalid SURF entry count")
    if entries[0].cls != 0:
        raise ValueError("SURF entry zero must be none")
    for e in entries:
        _integer(e.cls, 0, len(CLASSES) - 1, "class")
        for field in ("flags", "smoke", "dispersion", "roll", "skid", "bump"):
            _integer(getattr(e, field), 0, 255, field)
        _integer(e.kind, -128, 127, "kind")
        for grip in (e.grip, e.grip_raw):
            if len(grip) != 3 or any(not math.isfinite(g) or g < 0 or g > float(np.finfo(np.float32).max) for g in grip):
                raise ValueError("invalid SURF grip")


def encode(sd):
    _validate_header(sd.game, sd.default_tyre, sd.track_start, sd.track_tris)
    _validate_entries(sd.entries)
    ids = np.asarray(sd.face_ids)
    if ids.ndim != 1 or len(ids) != sd.track_tris:
        raise ValueError("SURF face ids do not match track triangles")
    if ids.size and (ids.dtype.kind not in "ui" or np.any(ids < 0) or np.any(ids >= len(sd.entries))):
        raise ValueError("invalid SURF face entry")
    for (base, size), entry in sd.materials.items():
        _integer(base, 0, 0xFFFFFFFF, "material base")
        _integer(size, 0, 0xFFFFFFFF, "material size")
        _integer(entry, 0, len(sd.entries) - 1, "material entry")
    ent = bytearray()
    for e in sd.entries:
        name = e.name.encode("latin-1", "replace")[:16].ljust(16, b"\0")
        ent += struct.pack("<7Bb6f", e.cls, e.flags, e.smoke, e.dispersion, e.roll,
                           e.skid, e.bump, e.kind, *e.grip, *e.grip_raw) + name
    ids = np.asarray(sd.face_ids, np.uint8)
    if len(ids):
        change = np.flatnonzero(np.diff(ids.astype(np.int16))) + 1
        starts = np.concatenate([[0], change])
        counts = np.diff(np.concatenate([starts, [len(ids)]]))
        vals = ids[starts].astype(np.uint32)
        # Runs longer than 2^24 - 1 are split.
        big = counts >= (1 << 24)
        if big.any():
            rc, rv = [], []
            for c, v in zip(counts.tolist(), vals.tolist()):
                while c > 0:
                    k = min(c, (1 << 24) - 1)
                    rc.append(k)
                    rv.append(v)
                    c -= k
            counts, vals = np.array(rc, np.uint32), np.array(rv, np.uint32)
        runs = (counts.astype(np.uint32) << np.uint32(8)) | vals
    else:
        runs = np.zeros(0, np.uint32)
    mats = bytearray()
    for (base, size), e in sorted(sd.materials.items()):
        mats += struct.pack("<2I2H", base, size, e, 0)
    body = struct.pack("<4I", sd.game, sd.default_tyre, sd.track_start, sd.track_tris)
    body += struct.pack("<I", len(sd.entries)) + bytes(ent)
    body += struct.pack("<I", len(runs)) + runs.astype("<u4").tobytes()
    body += struct.pack("<I", len(sd.materials)) + bytes(mats)
    return b"SURF" + struct.pack("<2I", VERSION, 12 + len(body)) + body


def chunk_size(data, p):
    _require(p, 12, len(data))
    if data[p:p + 4] != b"SURF":
        raise ValueError("not a SURF chunk")
    version, size = struct.unpack_from("<2I", data, p + 4)
    if version != VERSION:
        raise ValueError("SURF version %d" % version)
    if size < 88:  # Header, fixed fields, one entry and empty run/material tables.
        raise ValueError("invalid SURF chunk size")
    _require(p, size, len(data))
    return size


def decode(data, p=0):
    """-> (SurfData, chunk bytes); validate all counts before expanding runs."""
    size = chunk_size(data, p)
    end = p + size
    q = p + 12
    game, tyre, ts, tt = struct.unpack_from("<4I", data, q)
    _validate_header(game, tyre, ts, tt)
    q += 16
    n = struct.unpack_from("<I", data, q)[0]
    q += 4
    if not 1 <= n <= MAX_ENTRIES:
        raise ValueError("invalid SURF entry count")
    _require(q, 48 * n + 4, end)
    entries = []
    for _ in range(n):
        v = struct.unpack_from("<7Bb6f", data, q)
        name = data[q + 32:q + 48].split(b"\0", 1)[0].decode("latin-1")
        entries.append(Entry(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8:11], v[11:14], name))
        q += 48
    _validate_entries(entries)
    nr = struct.unpack_from("<I", data, q)[0]
    q += 4
    if nr > tt:
        raise ValueError("SURF has more runs than faces")
    _require(q, 4 * nr + 4, end)
    runs = np.frombuffer(data, "<u4", nr, q)
    q += 4 * nr
    counts = runs >> 8
    values = runs & 0xFF
    if np.any(counts == 0) or np.any(values >= n) or int(counts.sum(dtype=np.uint64)) != tt:
        raise ValueError("invalid SURF runs or face total")
    nm = struct.unpack_from("<I", data, q)[0]
    q += 4
    _require(q, 12 * nm, end)
    if q + 12 * nm != end:
        raise ValueError("SURF chunk has trailing bytes")
    mats = {}
    for _ in range(nm):
        base, sz, e, reserved = struct.unpack_from("<2I2H", data, q)
        if e >= n or reserved != 0 or (base, sz) in mats:
            raise ValueError("invalid or duplicate SURF material")
        mats[(base, sz)] = e
        q += 12
    ids = np.repeat(values.astype(np.uint8), counts.astype(np.int64))
    return SurfData(game, tyre, ts, tt, entries, ids, mats), size


def veg1_size(data, p):
    """Bytes of the VEG1 chunk at p (tools/veg_export.py layout)."""
    end = len(data)
    _require(p, 16, end)
    if data[p:p + 4] != b"VEG1" or struct.unpack_from("<I", data, p + 4)[0] != 1:
        raise ValueError("invalid VEG1 header")
    q = p + 8
    layers = struct.unpack_from("<I", data, q)[0]
    _require(q, 8 + 4 * layers + 12, end)
    q += 8 + 4 * layers
    _vs, vcount, protos = struct.unpack_from("<3I", data, q)
    _require(q, 12 + 40 * protos + 4, end)
    q += 12 + 40 * protos
    count = struct.unpack_from("<I", data, q)[0]
    _require(q, 4 + 32 * count + 8 * vcount + 8 + 4, end)
    q += 4 + 32 * count + 8 * vcount + 8
    grass = struct.unpack_from("<I", data, q)[0]
    _require(q, 4 + 4 * grass + 16, end)
    q += 4 + 4 * grass + 16
    return q - p


def blnd_size(data, p=0):
    """Validate the fixed-size BLND v1 layer table without importing the terrain tool."""
    _require(p, 20, len(data))
    if data[p:p + 4] != b"BLND":
        raise ValueError("not a BLND chunk")
    version, size, count, reserved = struct.unpack_from("<4I", data, p + 4)
    if version != 1 or reserved or count > 255 or size != 20 + 48 * count:
        raise ValueError("invalid BLND header or layer count")
    _require(p, size, len(data))
    for k in range(count):
        row = struct.unpack_from("<4I12B4f4B", data, p + 20 + 48 * k)
        if row[4] >= 5 or row[5] & ~3 or row[6] >= 10 or row[7] >= 10 or row[15]:
            raise ValueError("invalid BLND layer fields")
        if not all(math.isfinite(v) for v in row[16:20]) or not all(0 < v <= 65504 for v in row[16:18]):
            raise ValueError("invalid BLND planar mapping")
    return size


def walk_chunks(data, p):
    """[(tag, offset, size)] of the chunks from p (after the racing lines) to the end."""
    _require(p, 0, len(data))
    out = []
    seen = set()
    while p < len(data):
        _require(p, 8, len(data))
        tag = data[p:p + 4]
        if tag in seen:
            raise ValueError("duplicate trailing chunk %r" % tag)
        seen.add(tag)
        if tag == b"VEG1":
            size = veg1_size(data, p)
        elif tag == b"SURF":
            size = chunk_size(data, p)
        elif tag == b"BLND":
            size = blnd_size(data, p)
        else:
            raise ValueError("unknown chunk %r at %d" % (tag, p))
        out.append((tag.decode("latin-1"), p, size))
        p += size
    if p != len(data):
        raise ValueError("%d stray bytes after the chunks" % (len(data) - p))
    return out


def realign(sd, tris, vertices):
    """Per-face ids for the current track triangles (n, 3): triangles that existed at load keep
    their id (matched by their vertex triple, in any order: a mirrored copy flips the winding),
    new ones take their material's entry."""
    tris = np.asarray(tris, np.uint32).reshape(-1, 3)
    if len(tris) > MAX_FACES:
        raise ValueError("SURF face limit exceeded")
    if np.ndim(sd.face_ids) != 1 or len(sd.face_ids) != sd.track_tris:
        raise ValueError("SURF face ids do not match original track triangles")
    old = sd.tri_keys
    if old is not None and len(old) != sd.track_tris:
        raise ValueError("SURF triangle keys do not match original track triangles")
    if old is not None and len(old) == len(tris) and np.array_equal(old, tris):
        return sd.face_ids
    ids = np.zeros(len(tris), np.uint8)
    miss = np.ones(len(tris), bool)
    if old is not None and len(old) == len(sd.face_ids) and len(old):
        def h(t):
            t = t.astype(np.uint64)
            return (t[:, 0] * np.uint64(0x9E3779B97F4A7C15)) ^ (t[:, 1] * np.uint64(0xC2B2AE3D27D4EB4F)) ^                 (t[:, 2] * np.uint64(0x165667B19E3779F9))
        so, sn = np.sort(old, axis=1), np.sort(tris, axis=1)
        ko, kn = h(so), h(sn)
        order = np.argsort(ko)
        cand = order[np.minimum(np.searchsorted(ko[order], kn), len(order) - 1)]
        hit = (ko[cand] == kn) & np.all(so[cand] == sn, axis=1)
        ids[hit] = sd.face_ids[cand[hit]]
        miss = ~hit
    if miss.any() and sd.materials:
        v0 = tris[miss, 0]
        keys = zip(vertices["tex_base"][v0].tolist(), vertices["tex_size"][v0].tolist())
        ids[miss] = [sd.materials.get(k, 0) for k in keys]
    return ids


# ----------------------------------------------------------------------------------------------
# Building the chunk at export time

class Source:
    """What an exporter knows about the surfaces of the track it writes.

    game         "S1", "S2" or "SR"
    kinds        {kind id: ROAD KINDS row dict (tools/physics_decode.parse_track_data)} or None
    default_tyre index into the grip columns
    track        label for hd_materials.DESIGN_CLASSES (Screamer 1 track name, e.g. MAP1)
    mlb          the track's .MLB (bytes), which names the materials of DESIGN_CLASSES by index
    kind_of      function(instance) -> kind id or None (default: MMP field 15 for S2 / SR)
    """

    def __init__(self, game, kinds=None, default_tyre=0, track="", kind_of=None, mlb=None):
        self.game, self.kinds, self.default_tyre, self.track, self.mlb = game, kinds, default_tyre, track, mlb
        self.kind_of = kind_of or (lambda i: i.raw[15] if len(i.raw) > 15 else None)

    @staticmethod
    def screamer2(dat_data_dir, n, track_label=""):
        import physics_decode as pd
        td = pd.parse_track_data(pd.read_text(os.path.join(dat_data_dir, "MAP%d" % n, "MAP%dDAT.DTR" % n)))
        return Source("S2", {k["id"]: k for k in td["road_kinds"] if k["id"] >= 0}, pd.S2_DEFAULT_TYRE.get(n, 0),
                      track_label or "S2MAP%d" % n)

    @staticmethod
    def rally(dat_dir, n):
        import physics_decode as pd
        td = pd.parse_track_data(pd.read_text(os.path.join(dat_dir, "MAP%d" % n, "MAP%dDAT.DTR" % n)))
        return Source("SR", {k["id"]: k for k in td["road_kinds"] if k["id"] >= 0}, pd.SR_DEFAULT_TYRE.get(n, 0),
                      "RALLY%d" % n)


def vertex_owners(n_vertices, records):
    """Per vertex: (placement index, block index) of the road-piece polygon that emitted it,
    from the exporters' face records [(start vertex, count, (n_inst, n_block), face, mesh)]; -1
    for everything else (ground fill, skirts, plants, props, cars)."""
    inst = np.full(n_vertices, -1, np.int32)
    block = np.full(n_vertices, -1, np.int32)
    for s, n, owner, _k, _m in records:
        if owner is None:
            continue
        inst[s:s + n] = owner[0]
        block[s:s + n] = owner[1]
    return inst, block


_CLASS_CACHE = {}


def class_numbers():
    """Unified class table (grips etc.) from work\\agent_physdata\\surfaces.json, decoded on the
    fly from the game data when it is missing."""
    if "t" in _CLASS_CACHE:
        return _CLASS_CACHE["t"]
    import physics_data
    try:
        t = physics_data.load().surface_classes
    except Exception:
        t = None
    _CLASS_CACHE["t"] = t
    return t


def _material_classes(path, track, mlb=None):
    """{(texBase, texSize): (hd_materials class id, mean rgb)} of the textured materials of the
    written .scrm (the classifier of the HD packs: classify and refine, or the remaster's own
    class of the material, named by its index in the track's .MLB, mlb), plus mean colours for
    the sand / snow test."""
    import hd_materials as hm
    import hd_textures as ht
    mats, atlas, usage, _frames = ht.load_scrm(path)
    fixes = hm.design_classes(track, mlb)
    out = {}
    for key, alpha in mats.items():
        rgba = ht.cut(atlas, *key)
        try:
            f = hm.features(rgba, alpha)
            u = usage.get(key) or dict(hm.DEFAULT_USAGE, alpha=alpha)
            cls = hm.refine(f, u, hm.classify(f, u))
        except Exception:
            cls = hm.OTHER
        if tuple(key) in fixes:
            cls = fixes[tuple(key)]
        rgb = rgba[..., :3].reshape(-1, 3).astype(np.float32)
        a = rgba[..., 3].reshape(-1) > 0
        mean = rgb[a].mean(0) if a.any() else rgb.mean(0)
        out[key] = (cls, mean)
    return out


def _hsv(rgb):
    r, g, b = [float(x) / 255.0 for x in rgb]
    mx, mn = max(r, g, b), min(r, g, b)
    s = (mx - mn) / mx if mx > 1e-6 else 0.0
    if mx - mn < 1e-6:
        h = 0.0
    elif mx == r:
        h = ((g - b) / (mx - mn)) % 6.0
    elif mx == g:
        h = (b - r) / (mx - mn) + 2.0
    else:
        h = (r - g) / (mx - mn) + 4.0
    return h * 60.0, s, mx


def material_surface(hm_cls, mean_rgb, on_road):
    """Unified class of a material from its photoreal class (tools/hd_materials.py) and colour;
    on_road: the face belongs to a road piece."""
    import hd_materials as hm
    h, s, v = _hsv(mean_rgb)
    if hm_cls in (hm.ASPHALT, hm.MARKING):
        return CID["asphalt"]
    if hm_cls == hm.GRASS:
        return CID["grass"]
    if hm_cls == hm.DIRT:
        if 25.0 <= h <= 60.0 and v > 0.55 and s < 0.6:
            return CID["sand"]
        return CID["dirt"]
    if hm_cls == hm.CONCRETE:
        if v > 0.78 and s < 0.12:
            return CID["snow"]
        return CID["concrete"]
    if hm_cls == hm.BRICK:
        return CID["cobbles"]
    if hm_cls == hm.METAL:
        return CID["metal"]
    if hm_cls == hm.WOOD:
        return CID["wood"]
    if hm_cls == hm.FOLIAGE:
        return CID["grass"] if on_road else CID["none"]
    if hm_cls == hm.OTHER and on_road:
        if v > 0.8 and s < 0.12:
            return CID["snow"]
        return CID["asphalt"]
    return CID["none"]


def build(path, vert_inst, vert_block, inst, objects, source, track_start, track_count, log=print):
    """Computes the SurfData of a written .scrm (the exporter's arrays: vertex owners, placements,
    objects), appends the chunk to the file and returns (SurfData, stats)."""
    import scrm_io
    s = scrm_io.load_scrm(path)
    if s.surf is not None:
        raise ValueError("%s already has a SURF chunk" % path)
    tris = s.indices[track_start:track_start + track_count].reshape(-1, 3)
    v0 = tris[:, 0]
    owner = np.asarray(vert_inst)[v0] if len(vert_inst) else np.full(len(tris), -1)
    block = np.asarray(vert_block)[v0] if len(vert_block) else np.full(len(tris), -1)
    vtx = s.vertices
    base = vtx["tex_base"][v0]
    size = vtx["tex_size"][v0]
    pattern = vtx["pattern"][v0] & 0xFF
    textured = (pattern == 5) | (pattern == 6)
    fill = (vtx["color"][v0] >> 24) == 254
    P = vtx["pos"]
    cr = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    area2 = np.linalg.norm(cr, axis=1)
    area = 0.5 * area2
    ny = np.where(area2 > 1e-12, cr[:, 1] / np.maximum(area2, 1e-12), 0.0)
    # Faces keep the original winding (clockwise front in the left-handed engine space): the
    # geometric normal of an upward road face points down; either sign counts as a floor.
    floor = np.abs(ny) > 0.5

    mcls = _material_classes(path, source.track, getattr(source, "mlb", None))
    numbers = {r["key"]: r for r in (class_numbers() or [])}

    entries = [Entry(0, name="none")]
    index = {}

    def entry_for(key, make):
        if key not in index:
            if len(entries) >= 255:
                return 0
            index[key] = len(entries)
            entries.append(make())
        return index[key]

    def class_entry(cid, flags, label=None):
        def make():
            r = numbers.get(CLASS_KEYS[cid]) or {}
            g = r.get("grip") or (0.0, 0.0, 0.0)
            return Entry(cid, flags | FLAG_DERIVED, r.get("smoke") or 0, r.get("dispersion") or 0,
                         r.get("roll_sound") or 0, r.get("skid_sound") or 0, r.get("bump") or 0, -1, g, (0, 0, 0),
                         (label or CLASS_KEYS[cid])[:15])
        return entry_for(("class", cid, flags), make)

    ref = None
    if source.kinds:
        tbl = class_numbers()
        ref = tbl[0]["reference_slick_grip"] if tbl else None

    def kind_entry(kid):
        k = source.kinds[kid]
        cid, flags = kind_class(k["name"], *k["grip"])

        def make():
            r = ref or 1.0
            return Entry(cid, flags, k["smoke"], k["dispersion"], k["roll_sound"], k["skid_sound"], k["bump"], kid,
                         [g / r for g in k["grip"]], k["grip"], k["name"][:15])
        return entry_for(("kind", kid), make)

    # Per placement: road flag and kind; per (placement, block): Screamer 1 rough rule.
    road_inst = np.array([1 if i.raw[1] == 1 else 0 for i in inst], np.int8)
    kinds = None
    if source.kinds is not None:
        kinds = np.array([(lambda k: k if (k is not None and k in source.kinds) else -1)(source.kind_of(i))
                          for i in inst], np.int32)
    rough_cache = {}

    def rough(n_inst, n_block):
        key = (n_inst, n_block)
        if key not in rough_cache:
            o = inst[n_inst].obj
            r = False
            try:
                name = objects[o].lods[0][n_block].name
                r = len(name) > 3 and name[3] == "e"
            except (IndexError, AttributeError):
                pass
            rough_cache[key] = r
        return rough_cache[key]

    # Group the triangles by (owner, block, material) to classify once per group.
    keys = np.stack([owner.astype(np.int64), block.astype(np.int64), base.astype(np.int64), size.astype(np.int64),
                     textured.astype(np.int64), fill.astype(np.int64)], 1)
    uniq, inv = np.unique(keys, axis=0, return_inverse=True)
    inv = inv.ravel()
    group_entry = np.zeros(len(uniq), np.uint8)
    for g, (o, b, tb, ts, tex, fl) in enumerate(uniq.tolist()):
        mc = mcls.get((tb, ts)) if tex else None
        on_road = o >= 0 and road_inst[o] == 1
        if on_road and kinds is not None and kinds[o] >= 0:
            e = kind_entry(int(kinds[o]))
        elif on_road and source.game == "S1":
            r = rough(o, b)
            cid = material_surface(mc[0], mc[1], True) if mc else CID["asphalt"]
            if r and cid in (CID["asphalt"], CID["none"]):
                cid = CID["grass"]
            if cid == CID["none"]:
                e = 0
            else:
                e = class_entry(cid, (FLAG_VERGE | FLAG_ROUGH) if r else FLAG_ROAD,
                                (CLASS_KEYS[cid] + (" rough" if r else ""))[:15])
        else:
            cid = material_surface(mc[0], mc[1], on_road) if mc else (CID["asphalt"] if on_road else CID["none"])
            if cid == CID["none"]:
                e = 0
            else:
                e = class_entry(cid, FLAG_ROAD if on_road else FLAG_OFFROAD,
                                (CLASS_KEYS[cid] + ("" if on_road else " off"))[:15])
        group_entry[g] = e
    ids = group_entry[inv]

    # Material fallback: the entry with the most area per material.
    acc = defaultdict(float)
    for (b_, s_), e, a in zip(zip(base.tolist(), size.tolist()), ids.tolist(), area.tolist()):
        acc[(b_, s_, e)] += a
    best = {}
    for (b_, s_, e), a in acc.items():
        if a > best.get((b_, s_), (-1, 0.0))[1]:
            best[(b_, s_)] = (e, a)
    materials = {k: v[0] for k, v in best.items() if v[0] != 0}

    sd = SurfData(GAMES.get(source.game, 0), source.default_tyre, track_start, len(tris), entries, ids, materials)
    blob = encode(sd)
    with open(path, "ab") as f:
        f.write(blob)
    stats = coverage(sd, area, floor, owner >= 0, (owner >= 0) & (road_inst[np.maximum(owner, 0)] == 1), fill)
    stats["chunk_bytes"] = len(blob)
    stats["runs"] = int(1 + np.count_nonzero(np.diff(ids.astype(np.int16)))) if len(ids) else 0
    log("  surfaces: %d entries, %d runs, %.1f kB; road floors with an id %.1f %% of %.0f m2" % (
        len(entries), stats["runs"], len(blob) / 1024.0, stats["road_floor_cover_pct"], stats["road_floor_m2"]))
    js = os.path.splitext(path)[0] + "_surf.json"
    with open(js, "w") as f:
        json.dump(stats, f, indent=1)
    return sd, stats


def coverage(sd, area, floor, piece, road, fill):
    """Shares of road-piece floor area with a surface id, per entry areas (m2)."""
    ids = sd.face_ids
    sel = floor & road
    out = {"game": GAME_NAMES.get(sd.game, ""), "default_tyre": TYRES[sd.default_tyre % 3],
           "triangles": int(len(ids)), "road_floor_m2": round(float(area[sel].sum()), 1),
           "road_floor_cover_pct": round(100.0 * float(area[sel & (ids > 0)].sum()) / max(float(area[sel].sum()), 1e-9), 2),
           "road_floor_kind_pct": None, "fill_m2": round(float(area[fill].sum()), 1),
           "scenery_floor_m2": round(float(area[floor & piece & ~road].sum()), 1), "entries": []}
    kind_sel = np.array([sd.entries[i].kind >= 0 for i in range(len(sd.entries))])
    if kind_sel.any():
        out["road_floor_kind_pct"] = round(100.0 * float(area[sel & kind_sel[ids]].sum()) / max(float(area[sel].sum()), 1e-9), 2)
    for k, e in enumerate(sd.entries):
        m = ids == k
        d = e.as_dict()
        d.update(index=k, road_floor_m2=round(float(area[m & sel].sum()), 1),
                 other_floor_m2=round(float(area[m & floor & ~sel].sum()), 1), triangles=int(m.sum()))
        out["entries"].append(d)
    return out


def report_file(path):
    """Coverage of an exported .scrm with its SURF chunk (recomputed from the file)."""
    import scrm_io
    s = scrm_io.load_scrm(path)
    if s.surf is None:
        return {"file": path, "surf": None}
    start, count = s.track_range()
    tris = s.indices[start:start + count].reshape(-1, 3)
    sd = s.surf
    ok = sd.track_start == start and sd.track_tris == len(tris)
    ids = sd.face_ids if ok else realign(sd, tris, s.vertices)
    P = s.vertices["pos"]
    cr = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    a2 = np.linalg.norm(cr, axis=1)
    area = 0.5 * a2
    floor = np.abs(np.where(a2 > 1e-12, cr[:, 1] / np.maximum(a2, 1e-12), 0.0)) > 0.5
    flags = np.array([e.flags for e in sd.entries], np.int32)[ids]
    road = (flags & (FLAG_ROAD | FLAG_VERGE)) != 0
    fill = (s.vertices["color"][tris[:, 0]] >> 24) == 254
    sd2 = SurfData(sd.game, sd.default_tyre, start, len(tris), sd.entries, ids, sd.materials)
    out = coverage(sd2, area, floor, np.ones(len(tris), bool), road, fill)
    out["file"] = path
    out["aligned"] = bool(ok)
    # Per class (unified) floor area of the drivable entries.
    per = defaultdict(float)
    for e in out["entries"]:
        per[e["class"]] += e["road_floor_m2"]
    out["road_floor_m2_per_class"] = {k: round(v, 1) for k, v in sorted(per.items(), key=lambda kv: -kv[1]) if v > 0}
    return out


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    cmd = args[0]
    if cmd == "report":
        files = [a for a in args[1:] if not a.startswith("--") and a.endswith(".scrm")]
        rows = []
        for p in files:
            r = report_file(p)
            rows.append(r)
            if r.get("surf", 1) is None:
                print("%s: no SURF chunk" % p)
                continue
            print("%s: %d entries, road floors %.0f m2, with an id %.1f %%, game kind %s %%; classes %s" % (
                os.path.basename(p), len(r["entries"]), r["road_floor_m2"], r["road_floor_cover_pct"],
                r["road_floor_kind_pct"], ", ".join("%s %.0f" % kv for kv in list(r["road_floor_m2_per_class"].items())[:8])))
        if "--json" in args:
            json.dump(rows, open(args[args.index("--json") + 1], "w"), indent=1)
        if "--md" in args:
            md = ["| file | game | aligned | road + verge floors m2 | with an id % | game kind % | ground fill m2 | classes (m2) |",
                  "|---|---|---|---|---|---|---|---|"]
            for r in rows:
                if r.get("surf", 1) is None:
                    md.append("| %s | no SURF | | | | | | |" % os.path.basename(r["file"]))
                    continue
                # Shares from the export's sidecar (<stem>_surf.json: the denominator is every
                # road-piece floor, which only the exporter knows), alignment from the file.
                side = os.path.splitext(r["file"])[0] + "_surf.json"
                st = json.load(open(side)) if os.path.exists(side) else r
                per = defaultdict(float)
                for e in st["entries"]:
                    per[e["class"]] += e["road_floor_m2"]
                md.append("| %s | %s | %s | %.0f | %.1f | %s | %.0f | %s |" % (
                    os.path.basename(r["file"]), r["game"], "yes" if r["aligned"] else "material fallback",
                    st["road_floor_m2"], st["road_floor_cover_pct"],
                    "-" if st["road_floor_kind_pct"] is None else "%.1f" % st["road_floor_kind_pct"], st["fill_m2"],
                    ", ".join("%s %.0f" % kv for kv in sorted(per.items(), key=lambda kv: -kv[1]) if kv[1] > 0)))
            with open(args[args.index("--md") + 1], "w", encoding="utf-8") as f:
                f.write("\n".join(md) + "\n")
    elif cmd == "dump":
        import scrm_io
        s = scrm_io.load_scrm(args[1])
        if s.surf is None:
            print("no SURF chunk")
            return 1
        sd = s.surf
        print("game %s, default tyre %s, track %d + %d triangles, %d entries, %d materials" % (
            GAME_NAMES.get(sd.game), TYRES[sd.default_tyre % 3], sd.track_start, sd.track_tris, len(sd.entries),
            len(sd.materials)))
        counts = np.bincount(sd.face_ids, minlength=len(sd.entries))
        for k, e in enumerate(sd.entries):
            print("  %3d %-16s %-15s flags %2d kind %3d grip %s raw %s bump %d smoke %d disp %d roll %d skid %d: %d tris" % (
                k, e.name, CLASS_KEYS[e.cls], e.flags, e.kind, " ".join("%.2f" % g for g in e.grip),
                " ".join("%.2f" % g for g in e.grip_raw), e.bump, e.smoke, e.dispersion, e.roll, e.skid, counts[k]))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
