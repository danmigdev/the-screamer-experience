"""Minimal .scrm reader (parts, vertices, indices, paths) for the physics analysis."""
import struct
import numpy as np

VERTEX = np.dtype([('pos', '<f4', 3), ('normal', '<f4', 3), ('uv', '<f4', 2), ('color', '<u4'),
                   ('pattern', '<u4'), ('texBase', '<u4'), ('texSize', '<u4')])


def load(path, with_paths=True):
    f = open(path, 'rb')
    magic = f.read(4)
    assert magic == b'SCRM'
    version, = struct.unpack('<I', f.read(4))
    nv, ni, nparts, aw, ah, npaths = struct.unpack('<6I', f.read(24))
    skyrow, = struct.unpack('<I', f.read(4))
    f.read(24)
    parts = []
    for i in range(nparts):
        name = f.read(32).split(b'\0')[0].decode()
        s, n, kind, owner = struct.unpack('<4I', f.read(16))
        off = struct.unpack('<3f', f.read(12))
        rad, = struct.unpack('<f', f.read(4))
        parts.append(dict(name=name, start=s, count=n, kind=kind, owner=owner, offset=np.array(off), radius=rad))
    verts = np.frombuffer(f.read(nv * VERTEX.itemsize), dtype=VERTEX)
    idx = np.frombuffer(f.read(ni * 4), dtype='<u4')
    f.seek(aw * ah * 4, 1)
    paths = []
    if with_paths:
        for i in range(npaths):
            n, = struct.unpack('<I', f.read(4))
            if version >= 5:
                p = np.frombuffer(f.read(n * 16), dtype='<f4').reshape(n, 4)
            else:
                p = np.frombuffer(f.read(n * 12), dtype='<f4').reshape(n, 3)
            paths.append(p)
    return dict(version=version, parts=parts, verts=verts, idx=idx, paths=paths)


def part_tris(m, part):
    ids = m['idx'][part['start']:part['start'] + part['count']]
    return m['verts']['pos'][ids].reshape(-1, 3, 3)
