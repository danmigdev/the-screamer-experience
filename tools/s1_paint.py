"""Second paints for paired S1 car entries. The forward and reverse share one SPNT file."""
from pathlib import Path
import struct

import numpy as np


HEADER = struct.Struct('<4sI8s6I')  # SPNT, version, forward layout, model, atlas w/h, keys, cockpit vertices, changes
ROW = struct.Struct('<3I')         # source base, size, target base or cockpit vertex, old colour, new colour
MAX_KEYS = 8191
MAX_CHANGES = 131072


def frame_pairs(materials, offsets):
    """Keep the original lamp state when advancing to the second group of four car frames."""
    pairs = {}
    for offset in offsets:
        frames = materials.frames(offset)
        if len(frames) < 8:
            continue
        size = materials.lookup(offset, 0)[3]
        lamp = materials.lamp(offset)
        for state in (lamp[1:] if lamp else (0,)):
            key, other = (frames[state], size), frames[state + 4]
            if pairs.setdefault(key, other) != other:
                raise ValueError('Ambiguous second paint for a car material')
    return {key: other for key, other in pairs.items() if key[0] != other}


def _check_tile(base, size, width, height):
    u, v = size & 0xffff, size >> 16
    # Addresses are linear. A tile can straddle rows in the packed scene atlas.
    if base < 0 or width != 256 or u >= width or base + v * width + u >= width * height:
        raise ValueError('Second paint texture outside the scene atlas')


def paired_models(cars):
    """Only bodies with both gearbox entries have a second selectable colour."""
    modes = {}
    for row in cars:
        modes.setdefault(row['model'], set()).add(row['automatic'])
    return {model for model, entries in modes.items() if entries == {False, True}}


def material_owners(parts, indices, bases, sizes, textured):
    """SPNT v1 identifies a source tile by its address and dimensions. Mark shared keys as ambiguous."""
    owners = {}
    for start, count, kind, owner in parts:
        if kind not in (1, 4, 5):
            continue
        ids = indices[start:start + count]
        ids = ids[textured[ids]]
        keys = (bases[ids].astype(np.uint64) << np.uint64(32)) | sizes[ids].astype(np.uint64)
        for value in np.unique(keys).tolist():
            key = (value >> 32, value & 0xffffffff)
            if owners.setdefault(key, owner) != owner:
                owners[key] = None
    return owners


def material_union(owners, by_model):
    """Preserve distinct source keys even when they lead to the same alternate tile."""
    used = []
    for owner, pairs in by_model.items():
        before = len(used)
        for key, other in pairs.items():
            if key not in owners:
                continue
            if owners[key] != owner:
                raise ValueError('Ambiguous second paint across car bodies')
            used.append((*key, other))
        if len(used) == before:
            raise ValueError('No usable second paint for a paired model')
    if not 1 <= len(used) <= MAX_KEYS:
        raise ValueError('Invalid second paint material count')
    return sorted(used)


def apply(extract, track, scene, model, *, rivals=False):
    """Remap the local in-memory body and lamp vertices before sampling cockpit colours."""
    import export_track
    import scr3d

    graphics = Path(extract) / (track + 'H')
    table = export_track.Materials((graphics / (track + '.MLB')).read_bytes(),
                                   export_track.load_palette(graphics / (track + '.COL')))
    models = {model}
    if rivals:
        from s1_drive_data import parse_cars
        models = paired_models(parse_cars((Path(extract) / 'GEN/CARS.DTR').read_bytes().decode('latin-1')))
        if model not in models:
            raise ValueError('Installed model has no paired car entries')
    by_model = {}
    for owner in sorted(models):
        car = scr3d.parse_object((graphics / f'AUTO{owner:02d}.3DX').read_bytes())
        by_model[owner] = frame_pairs(table, {f.material for p in car.lods[0] for f in p.faces})
    height, width = scene['atlas'].shape[:2]
    vertices = scene['v']
    parts = [(p['start'], p['count'], p['kind'], p['owner']) for p in scene['parts']]
    owners = material_owners(parts, scene['idx'], vertices['tb'], vertices['ts'],
                             np.isin(vertices['pattern'] & 255, (5, 6)))
    used = material_union(owners, by_model)
    # Only the installed model contributes colours to the cockpit buffer.
    ids = np.unique(np.concatenate([scene['idx'][p['start']:p['start'] + p['count']] for p in scene['parts']
                                    if p['owner'] == model and p['kind'] in (1, 4, 5)]))
    src = vertices[ids]
    textured = np.isin(src['pattern'] & 255, (5, 6))
    for base, size, other in used:
        for address in (base, other):
            _check_tile(address, size, width, height)
            if address + (size >> 16) * width + (size & 0xffff) >= len(table.mlb):
                raise ValueError('Second paint texture outside the material file')
        if owners[base, size] == model:
            selected = ids[textured & (src['tb'] == base) & (src['ts'] == size)]
            vertices['tb'][selected] = other
    return used


def _cockpit(data):
    if len(data) < 28 or data[:8] != struct.pack('<4sI', b'SCKP', 2):
        raise ValueError('Invalid paint cockpit')
    models, parts, vertices, indices, rows = struct.unpack_from('<5I', data, 8)
    start = 28 + models * 256 + parts * 96
    end = start + vertices * 48
    if (models != 1 or not 1 <= parts <= 4096 or not vertices or not indices or indices % 3 or rows > 16384
            or len(data) != end + indices * 4 + rows * 1024):
        raise ValueError('Invalid paint cockpit extent')
    return start, end, np.frombuffer(data, '<u4', vertices * 12, start).reshape(vertices, 12)


def encode(track, model, width, height, keys, cockpit, alternate):
    """Only allow differences in the packed colour word of each corresponding SCKP vertex."""
    start, end, a = _cockpit(cockpit)
    _, _, b = _cockpit(alternate)
    if (model != 0 or cockpit[:start] != alternate[:start] or cockpit[end:] != alternate[end:]
            or not np.array_equal(a[:, :8], b[:, :8]) or not np.array_equal(a[:, 9:], b[:, 9:])):
        raise ValueError('A paint change must preserve the cockpit geometry and atlas')
    changed = np.flatnonzero(a[:, 8] != b[:, 8])
    if len(changed) > MAX_CHANGES or not 1 <= len(keys) <= MAX_KEYS:
        raise ValueError('Invalid second paint counts')
    data = bytearray(HEADER.pack(b'SPNT', 1, track.encode('ascii'), model, width, height, len(keys), len(a), len(changed)))
    for row in keys:
        data.extend(ROW.pack(*row))
    for i in changed:
        data.extend(ROW.pack(i, a[i, 8], b[i, 8]))
    return bytes(data)


def read(path, layout, width, height, cockpit):
    """Check a paired scene, then return its original and alternate HD material keys."""
    with Path(path).open('rb') as stream:
        data = stream.read(HEADER.size + (MAX_KEYS + MAX_CHANGES) * ROW.size + 1)
    expected = layout.removesuffix('I').encode('ascii').ljust(8, b'\0')
    if len(data) < HEADER.size:
        raise ValueError('Truncated second paint header')
    magic, version, track, model, w, h, count, nv, changes = HEADER.unpack_from(data)
    if ((magic, version, track, model, w, h) != (b'SPNT', 1, expected, 0, width, height)
            or not 1 <= count <= MAX_KEYS or changes > min(nv, MAX_CHANGES)
            or len(data) != HEADER.size + (count + changes) * ROW.size):
        raise ValueError('Invalid second paint header')
    _, _, vertices = _cockpit(Path(cockpit).read_bytes())
    if len(vertices) != nv:
        raise ValueError('Second paint belongs to another cockpit')
    rows = ROW.iter_unpack(memoryview(data)[HEADER.size:])
    pairs = []
    for _ in range(count):
        base, size, other = next(rows)
        if base == other or pairs and pairs[-1][0] >= (base, size):
            raise ValueError('Invalid second paint material order')
        _check_tile(base, size, width, height)
        _check_tile(other, size, width, height)
        pairs.append(((base, size), (other, size)))
    last = -1
    for index, old, new in rows:
        if not last < index < nv or old == new or vertices[index, 8] != old:
            raise ValueError('Invalid second paint cockpit change')
        last = index
    return pairs
