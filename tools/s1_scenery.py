"""Export an S1 circuit's moving scenery into a local SMOT v1 sidecar.

    python -I tools/s1_scenery.py --extract DIR --track MAP1 --out content/MAP1_motion.bin

The matching SCRM beside the output supplies the atlas dimensions. Its texels are
shared with the models. SMOT stores local-space SCRM vertices, indices into that
vertex buffer, additional flipbook rows and one linked path per moving object.
Positions, horizontal handles and speed are converted to metres and metres/s.
Playback, visibility and sound are outside this stage.
"""
import argparse
import math
import os
from pathlib import Path
import re
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # isolated worker (-I)
import export_track
import flipbook
import s1_drive_data
import s1_frontend
import safe_scrdat
import scr3d
import scrspl


HEADER = struct.Struct('<4sI8s6I')
VERTEX = struct.Struct('<8f4I')
OBJECT = struct.Struct('<IIIf')
NODE = struct.Struct('<7f')
UNITS = export_track.UNITS_PER_METRE
MAX_ROWS = 16384
MAX_OBJECTS = 256
MAX_NODES = 4096
MAX_VERTICES = 1_000_000
MAX_INDICES = 3_000_000
MAX_METRES = 100_000


def _member(folder, name, limit):
    path = safe_scrdat.checked_path(folder / name)
    if not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError(f'Missing, empty or oversized scenery member {name}')
    return path


def _definitions(path):
    """Typed DTR model, speed, spline and sound references in source order."""
    text = path.read_text(encoding='latin-1')
    try:
        animations = s1_drive_data._value_lines(text, path.name, 'ANIMATIONS')
        sounds = s1_drive_data._value_lines(text, path.name, 'SOUND_FX')
    except s1_drive_data.DriveDataError as error:
        raise ValueError(str(error)) from error
    if not 1 <= len(animations) <= MAX_OBJECTS:
        raise ValueError('Invalid scenery animation count')
    for line, row in animations:
        if len(row) != 4:
            raise ValueError(f'{path.name} line {line}: expected four animation fields')
        name, speed, spline, sound = row
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_-]{0,7}', name):
            raise ValueError(f'{path.name} line {line}: invalid model member')
        member = safe_scrdat.member_name(name.upper() + '.3DX')
        if not isinstance(speed, float) or not math.isfinite(speed) or not 0 <= speed <= 1000 * UNITS:
            raise ValueError(f'{path.name} line {line}: invalid scenery speed')
        if type(spline) is not int or type(sound) is not int or not 0 <= sound < len(sounds):
            raise ValueError(f'{path.name} line {line}: invalid spline or sound reference')
        metres_per_second, = struct.unpack('<f', struct.pack('<f', speed / UNITS))
        if speed and not metres_per_second:
            raise ValueError(f'{path.name} line {line}: speed too small to represent')
        yield member, metres_per_second, spline


def _paths(data):
    """ANM.SPL has the SPL link order and horizontal handles. Only the centre carries altitude."""
    splines = scrspl.parse(data)
    if not 1 <= len(splines) <= MAX_OBJECTS or sum(8 + len(s.points) * 56 for s in splines) != len(data):
        raise ValueError('Invalid or truncated scenery spline file')
    paths = []
    for spline in splines:
        points = spline.points
        if not 1 <= len(points) <= MAX_NODES:
            raise ValueError('Invalid scenery node count')
        index = spline.start_node
        seen, nodes = set(), []
        while 0 <= index < len(points) and index not in seen:
            seen.add(index)
            p = points[index]
            node = tuple(v / UNITS for v in (*p.p, p.h_in[0], p.h_in[2], p.h_out[0], p.h_out[2]))
            if p.kind != 1 or any(abs(v) > MAX_METRES for v in node):
                raise ValueError('Invalid scenery node type or coordinate')
            nodes.append(node)
            index = p.value
        if index != spline.start_node or len(nodes) != len(points):
            raise ValueError('Scenery links must visit every node once and close')
        paths.append(nodes)
    return paths


def _atlas_size(path, track):
    path = safe_scrdat.checked_path(path)
    if path.name.upper() != track + '.SCRM':
        raise ValueError('Scenery requires the matching forward SCRM')
    with path.open('rb') as stream:
        header = stream.read(60)
    if len(header) != 60:
        raise ValueError('Truncated SCRM header')
    magic, version, nv, ni, parts, width, height = struct.unpack_from('<4s6I', header)
    atlas_end = 60 + parts * 64 + nv * VERTEX.size + ni * 4 + width * height * 4
    if (magic != b'SCRM' or version != 5 or width != flipbook.ATLAS_WIDTH or not 0 < height <= MAX_ROWS
            or atlas_end > path.stat().st_size):
        raise ValueError('Invalid SCRM or atlas dimensions')
    return width, height


def _check_material(mlb, offset):
    """The general exporter can fall back to a flat colour. Require the complete source here."""
    if offset % 16 or offset + 16 > len(mlb):
        raise ValueError('Invalid scenery material offset')
    kind, record, u, v = struct.unpack_from('<4i', mlb, offset)
    if kind == export_track.MAT_FLAT:
        return
    if not 0 < record <= len(mlb) - 12 or not 0 <= u < flipbook.ATLAS_WIDTH or not 0 <= v < MAX_ROWS:
        raise ValueError('Invalid scenery material dimensions or record')
    count, = struct.unpack_from('<i', mlb, record)
    if not 1 <= count <= flipbook.MAX_FRAMES or record + 8 + count * 4 > len(mlb):
        raise ValueError('Invalid scenery material frame count')
    bases = struct.unpack_from(f'<{count}i', mlb, record + 8)
    if any(base < 0 or base + v * flipbook.ATLAS_WIDTH + u >= len(mlb) for base in bases):
        raise ValueError('Scenery frame outside the source material file')


def _emit_model(path, mats, vertices, indices):
    try:
        model = scr3d.parse_object(path.read_bytes())
    except (scr3d.FormatError, IndexError, struct.error) as error:
        raise ValueError('Invalid scenery model') from error
    if model.frames <= 0 or len(model.lods[0]) != model.frames:
        raise ValueError('Invalid scenery model part count')
    start = len(indices)
    for part in model.lods[0]:
        for offset in {f.material for f in part.faces}:
            _check_material(mats.mlb, offset)

        def local_position(point):
            pos = tuple((v + shift) / UNITS for v, shift in zip(point, part.position))
            if any(abs(v) > MAX_METRES for v in pos):
                raise ValueError('Scenery model outside coordinate range')
            return pos

        export_track.face_triangles(part, mats, local_position, vertices, indices)
        if len(vertices) > MAX_VERTICES or len(indices) > MAX_INDICES:
            raise ValueError('Scenery geometry exceeds the sidecar limits')
    if len(indices) == start:
        raise ValueError('Scenery model has no triangles')
    return start, len(indices) - start


def build(extract, track, scrm):
    """Return SMOT bytes. Read the SCRM header without changing the existing scene or its HD pack."""
    track = track.upper()
    if not re.fullmatch(r'MAP[1-6]', track):
        raise ValueError('Expected a forward track MAP1..MAP6')
    width, height = _atlas_size(scrm, track)
    data, gfx = Path(extract) / track, Path(extract) / (track + 'H')
    definitions = _member(data, track + 'DAT.DTR', 1 << 20)
    paths = _paths(_member(data, track + 'ANM.SPL', 1 << 20).read_bytes())
    palette = s1_frontend.vga_palette(_member(gfx, track + '.COL', 768).read_bytes()).ravel().tolist()
    mlb = _member(gfx, track + '.MLB', width * height).read_bytes()
    mats = export_track.Materials(mlb, palette)
    mats.flipbooks = flipbook.Flipbooks(mlb)
    mats.animate = True
    vertices, indices, objects = [], [], []
    for member, speed, spline in _definitions(definitions):
        if not 0 <= spline < len(paths):
            raise ValueError('Scenery spline index outside the ANM file')
        if speed == 0:
            continue  # stationary sound sources have no moving visual
        nodes = paths[spline]
        if (len({struct.pack('<3f', *node[:3]) for node in nodes}) < 2 or
                len({struct.pack('<2f', *node[i:i+2]) for node in nodes for i in (3, 5)}) < 2):
            raise ValueError('Moving scenery requires distinct path centres and horizontal travel')
        start, count = _emit_model(_member(gfx, member, 8 << 20), mats, vertices, indices)
        objects.append((start, count, nodes, speed))
    if not objects:
        raise ValueError('No moving scenery in the animation list')
    tables, rows, _ = mats.flipbooks.finish(vertices, height, width)
    if height + rows > MAX_ROWS:
        raise ValueError('Scenery frame tables exceed the atlas limit')
    result = bytearray(HEADER.pack(b'SMOT', 1, track.encode('ascii'), width, height, rows,
                                   len(vertices), len(indices), len(objects)))
    for p, n, uv, colour, pattern, base, size in vertices:
        result += VERTEX.pack(*p, *n, *uv, colour, pattern, base, size)
    result += struct.pack(f'<{len(indices)}I', *indices)
    result += tables
    for start, count, nodes, speed in objects:
        result += OBJECT.pack(start, count, len(nodes), speed)
        for node in nodes:
            result += NODE.pack(*node)
    return bytes(result)


def generate(extract, track, out):
    out = safe_scrdat.checked_path(out)
    if out.suffix.lower() != '.bin':
        raise ValueError('Expected a motion .bin output')
    payload = build(extract, track, out.parent / (track.upper() + '.scrm'))
    tmp = out.with_suffix('.bin.tmp')
    with tmp.open('xb') as stream:
        stream.write(payload)
    os.replace(tmp, out)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Export local S1 moving scenery.')
    parser.add_argument('--extract', required=True)
    parser.add_argument('--track', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    try:
        generate(args.extract, args.track, args.out)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
