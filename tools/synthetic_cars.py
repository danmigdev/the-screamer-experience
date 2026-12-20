"""Invented multicar scene and matching paint data for generation tests."""

import struct
import numpy as np

import car_contacts
import hd_textures as hd
import s1_paint
from test_animation_integration import SIZE, STATIC, synthetic_track, write_synthetic_hd


MODELS = range(7)
PAIRED = MODELS[:-1]
KEYS = [(STATIC + i * 16, SIZE, STATIC + i * 16 + 8) for i in PAIRED]


def entries():
    return [dict(model=i, automatic=mode) for i in MODELS
            for mode in ((True, False) if i in PAIRED else (True,))]


def scene():
    """Keep the original fixture's animation, scene triangle and first three parts."""
    seed = synthetic_track(contacts=True)
    _, _, nv, ni, parts, _, _, _ = car_contacts.HEADER.unpack_from(seed)
    table_end = 60 + parts * car_contacts.PART.size
    index_start = table_end + nv * hd.VERTEX.itemsize
    atlas_start = index_start + ni * 4
    header = bytearray(seed[:60])
    table = bytearray(seed[60:table_end])
    vertices = bytearray(seed[table_end:index_start])
    indices = bytearray(seed[index_start:atlas_start])
    atlas = bytearray(seed[atlas_start:])
    pixels = np.frombuffer(atlas, np.uint8, 8 * 256 * 4).reshape(8, 256, 4)
    for model in MODELS:
        base = STATIC + model * 16
        pixels[:, base:base + 8] = (34, 57, base, 255)
        if model in PAIRED:
            pixels[:, base + 8:base + 16] = (base, 37, 29, 255)
        if not model:
            continue
        face = np.frombuffer(seed, hd.VERTEX, 3, table_end).copy()
        face['base'] = base
        vertices.extend(face.tobytes())
        indices.extend(struct.pack('<6I', nv, nv+1, nv+2, nv, nv+1, nv+2))
        name = f'auto{model:02d}'.encode('ascii')
        table.extend(car_contacts.PART.pack(name, ni+3, 3, 1, model, 0., 0., 0.,
                                            car_contacts.LEGACY_MIRRORS_REVISION))
        table.extend(car_contacts.PART.pack(b'contact', ni, 3, 6, model, 0., 0., 0.,
                                            car_contacts.LEGACY_CONTACTS_REVISION))
        nv += 3
        ni += 6
        parts += 2
    struct.pack_into('<3I', header, 8, nv, ni, parts)
    return bytes(header + table + vertices + indices + atlas)


def cockpit(manual):
    count = len(MODELS)
    header = struct.pack('<4s6I', b'SCKP', 2, count, count, count*3, count*3, 0)
    parts = bytearray()
    vertices = bytearray(48 * count * 3)
    for i in MODELS:
        parts.extend(struct.pack('<32s4I12f', b'panel', i, 1, i*3, 3, *([0.] * 12)))
        colour = 0xff243151 + i if manual and i in PAIRED else 0xff334455
        struct.pack_into('<I', vertices, i*3*48 + 32, colour)
    return header + bytes(256*count) + parts + vertices + np.arange(3*count, dtype='<u4').tobytes()


def write_paint(content, track):
    stock = cockpit(False)
    data = s1_paint.encode(track, 0, 256, 9, KEYS, stock, cockpit(True), cockpit_models=PAIRED)
    (content / (track + '_cockpit.bin')).write_bytes(stock)
    (content / (track + '_hd_paint.bin')).write_bytes(data)


def write_hd(content, track):
    keys = [base for base, _, _ in KEYS] + [other for _, _, other in KEYS]
    keys.append(STATIC + MODELS[-1] * 16)
    write_synthetic_hd(content, track, extra_stills=sorted(set(keys) - {STATIC}))
