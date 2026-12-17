"""Placed S1 scenery with authored per-block transforms.

The UNR object's signed word at +16 counts poses when positive. Each LOD0
part's position record repeats that count and stores a sequence at +28.
Each pose is a pair of inverse affines, each with a row-major signed 1.14
matrix and a translation in file units. The first pose already changes
the axes, even on a base that never moves.

SPOS v1 reuses the SCRM triangle spans, textures and material frame rows.
For each block it stores a world-to-local transform followed by all the
local-to-world poses. All matrices act on row vectors. Positions in the
sidecar are metres.
"""
import os
from pathlib import Path
import re
import struct

import numpy as np

import safe_scrdat
import scr3d
import scrtrack


HEADER = struct.Struct('<4sI8sII')
BLOCK = struct.Struct('<III')
MAX_BLOCKS = 4096
MAX_FRAMES = 4096
MAX_TOTAL_FRAMES = 1_000_000
MAX_METRES = 100_000
UNITS = 256.0
SWAP = np.eye(3)[[0, 2, 1]]


def _read_poses(data, position, count):
    if position < 0x324 or position + 28 + count * 48 > len(data):
        raise ValueError('Truncated UNR pose sequence')
    if struct.unpack_from('<i', data, position)[0] != count:
        raise ValueError('UNR object and block pose counts differ')
    pivot = np.array(struct.unpack_from('<3i', data, position + 16))
    pairs = np.frombuffer(data, '<i2', count * 24, position + 28).reshape(count, 2, 12)
    rot = pairs[:, :, :9].reshape(count, 2, 3, 3) / 16384.0
    offset = pairs[:, :, 9:].astype(float)
    if (np.max(np.abs(rot @ rot.swapaxes(-1, -2) - np.eye(3))) > 0.002
            or np.max(np.abs(np.linalg.det(rot) + 1)) > 0.002):
        raise ValueError('Invalid UNR pose axes')
    # The two signed fixed-point transforms round independently.
    if (np.max(np.abs(rot[:, 0].transpose(0, 2, 1) - rot[:, 1])) > 0.002
            or np.max(np.abs(np.einsum('ni,nij->nj', offset[:, 0], rot[:, 1]) + offset[:, 1])) > 8):
        raise ValueError('Inconsistent UNR pose inverse')
    return pivot, rot[:, 0], offset[:, 0] / UNITS


def _assemblies(data):
    """Read the extra motion records associated with scr3d's LOD0 meshes."""
    if len(data) < 8:
        raise ValueError('Truncated UNR header')
    size, count = struct.unpack_from('<2I', data)
    start = 8 + count * 4
    if start + size != len(data) or not 0 < count <= 65536:
        raise ValueError('Invalid UNR table size')
    offsets = struct.unpack_from(f'<{count}I', data, 8) + (size,)
    out = {}
    for key, (begin, end) in enumerate(zip(offsets, offsets[1:])):
        if end - begin < 0x324:
            raise ValueError('Invalid UNR object range')
        obj = memoryview(data)[start + begin:start + end]
        frames, parts = struct.unpack_from('<2i', obj, 16)
        if frames <= 0:
            continue
        if frames > MAX_FRAMES or not 1 <= parts <= 65:
            raise ValueError('Invalid UNR assembly size')
        blocks = []
        for mesh in struct.unpack_from(f'<{parts}i', obj, scr3d.LOD_TABLES[0]):
            if not 0x324 <= mesh <= len(obj) - 0x78:
                raise ValueError('Invalid UNR assembly mesh offset')
            position, = struct.unpack_from('<i', obj, mesh + 12)
            blocks.append(_read_poses(obj, position, frames))
        out[key] = blocks
    return out


def _affines(axes, positions):
    if not np.all(np.isfinite(positions)) or np.max(np.abs(positions)) > MAX_METRES:
        raise ValueError('Scenery pose translation out of range')
    rows = np.column_stack((axes.reshape(-1, 9), positions.reshape(-1, 3)))
    return rows.astype('<f4').tobytes()


class PoseExport:
    """Capture each placed block exactly where export_track emits its SCRM triangles."""

    def __init__(self, track, data, instances):
        if not re.fullmatch(r'MAP[1-6]', track):
            raise ValueError('Expected a forward S1 circuit')
        self.track = track
        self.models = _assemblies(data)
        self.expected = {(i, block) for i in instances for block in range(len(self.models.get(i.obj, ())))}
        if not 1 <= len(self.expected) <= MAX_BLOCKS:
            raise ValueError('Invalid placed assembly count')
        self.total_frames = 0
        self.end = 0
        self.blocks = []

    def capture(self, instance, block, mesh, first, count):
        if instance.obj not in self.models:
            return
        if (instance, block) not in self.expected:
            raise ValueError('Duplicate or unexpected scenery block')
        self.expected.remove((instance, block))
        pivot, rotations, translations = self.models[instance.obj][block]
        if not np.array_equal(pivot, mesh.position):
            raise ValueError('SCRM block differs from the UNR model')
        self.total_frames += len(rotations)
        if self.total_frames > MAX_TOTAL_FRAMES:
            raise ValueError('Too many scenery poses')
        if first < self.end or first % 3 or count <= 0 or count % 3:
            raise ValueError('Overlapping or invalid assembly triangles')
        self.end = first + count

        # The SCRM vertices already have the block pivot, placement and yaw.
        # Undo all three, and put the reflection in this one-time conversion.
        # Every animated transform then has a proper rotation.
        origin = np.array(scrtrack.transform((0, 0, 0), instance))
        placement = np.array([scrtrack.transform(axis, instance) for axis in np.eye(3)]) - origin
        local = _affines(placement.T @ SWAP, (-origin @ placement.T - pivot) @ SWAP / UNITS)
        poses = _affines(SWAP @ rotations @ placement, translations @ placement + origin / UNITS)
        self.blocks.append((first, count, BLOCK.pack(first, count, len(rotations)) + local + poses))

    def encode(self, track_indices):
        if self.expected or not self.blocks or self.end > track_indices or track_indices % 3:
            raise ValueError('Incomplete assembly coverage of SCRM')
        header = HEADER.pack(b'SPOS', 1, self.track.encode('ascii'), track_indices, len(self.blocks))
        return header + b''.join(data for _, _, data in self.blocks)

    def write(self, scrm, track_part, indices):
        """Check the final file too. A later geometry pass must not move any captured span."""
        _, start, count = track_part[:3]
        payload = self.encode(count)
        scrm = safe_scrdat.checked_path(scrm)
        with scrm.open('rb') as stream:
            head = stream.read(60 + 64)
            if len(head) != 124 or head[:4] != b'SCRM' or struct.unpack_from('<3I', head, 92) != (start, count, 0):
                raise ValueError('SCRM track range changed during export')
            nv, ni, parts = struct.unpack_from('<3I', head, 8)
            index_base = 60 + parts * 64 + nv * 48
            if start + count > ni or index_base + ni * 4 > scrm.stat().st_size:
                raise ValueError('Invalid SCRM index buffer')
            for first, length, _ in self.blocks:
                at = start + first
                stream.seek(index_base + 4 * at)
                if stream.read(length * 4) != np.asarray(indices[at:at + length], dtype='<u4').tobytes():
                    raise ValueError('SCRM assembly triangles changed during export')
        out = safe_scrdat.checked_path(scrm.with_name(scrm.stem + '_poses.bin'))
        tmp = out.with_suffix('.bin.tmp')
        with tmp.open('xb') as stream:
            stream.write(payload)
        os.replace(tmp, out)
