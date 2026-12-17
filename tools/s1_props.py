"""Generate SPRP v3 race props for both directions of one S1 circuit.

The source places points, never a sampled curve. The height field is a model
row. Look up the road at that point and keep unsupported entries in file order.
Model geometry and its HD tiles live entirely outside the track and its HD pack.
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))  # isolated worker (-I)

HEADER = struct.Struct('<4sI8s12I')
REFILLS = struct.Struct('<5f')
PLACEMENT = struct.Struct('<4fII')
GATE = struct.Struct('<3fIII')
MAX_PROPS = 4096
MAX_MODELS = 256
MODEL_SETS = 3
MAX_METRES = 100_000


def check_header(path, track, width, height):
    """Bound the allocations and check against the matching SCRM, also used by content_index."""
    with path.open('rb') as stream:
        raw = stream.read(HEADER.size)
        if len(raw) != HEADER.size:
            raise ValueError(f'{path.name} has an invalid prop header')
        magic, version, layout, *counts = HEADER.unpack(raw)
        if magic != b'SPRP' or version not in (1, 2, 3) or layout != struct.pack('<8s', track.encode('ascii')):
            raise ValueError(f'{path.name} has an invalid prop header')
        seconds = stream.read(REFILLS.size) if version >= 2 else None
    if seconds is not None and (len(seconds) != REFILLS.size or
                                not all(0 < t <= 3600 for t in REFILLS.unpack(seconds))):
        raise ValueError(f'{path.name} has an invalid checkpoint timer')
    w, h, tw, th, tiles, nv, ni, models, normal, carnage, slalom, gates = counts
    columns = MODEL_SETS if version == 3 else 1
    size = (HEADER.size + len(seconds or b"") + nv * 48 + ni * 4 + models * 8 + (normal + carnage + slalom) * PLACEMENT.size
            + gates * GATE.size + tiles * 16 + tw * th * 4)
    if ((w, h) != (width, height) or w != 256 or not 1 <= h <= 16384
            or not 1 <= tw <= 8192 or not 1 <= th <= 4096 or tw * th > 8_388_608
            or not 1 <= tiles <= 8191 or not 3 <= nv <= 1_000_000
            or not 1 <= models <= columns * MAX_MODELS or models % columns
            or not 3 * models <= ni <= 3_000_000 or ni % 3 or slalom != 2 * gates
            or not all(1 <= count <= MAX_PROPS for count in (normal, carnage, slalom))
            or path.stat().st_size != size):
        raise ValueError(f'{path.name} has invalid prop counts, atlas or file size')


def _definitions(path):
    import s1_drive_data
    import safe_scrdat
    # Keep the source row index within each column, even when two rows use the same member.
    rows = s1_drive_data._value_lines(path.read_text(encoding='latin-1'), path.name, 'OSTACLES')
    if not 1 <= len(rows) <= MAX_MODELS:
        raise ValueError('Invalid prop model count')
    result = []
    for line, row in rows:
        if len(row) != MODEL_SETS or any(not isinstance(s, str) or
                                         not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_-]{0,7}', s) for s in row):
            raise ValueError(f'{path.name} line {line} has an invalid prop model')
        result.append(tuple(safe_scrdat.member_name(s.upper() + '.3DX') for s in row))
    return result


def _placements(data, models, road, directions):
    import scrspl
    from s1_scenery import UNITS
    splines = scrspl.parse(data)
    if len(splines) != 1 or 8 + 56 * len(splines[0].points) != len(data):
        raise ValueError('Expected one complete prop point list')
    if not directions or not 1 <= len(splines[0].points) <= MAX_PROPS:
        raise ValueError('Invalid prop count or missing road directions')
    result = []
    for p in splines[0].points:
        x, model, z = p.p
        if p.kind != 1 or not 0 <= model < models or max(abs(x), abs(z)) > UNITS * MAX_METRES:
            raise ValueError('Invalid prop type, model row or position')
        # The prop handles coincide. Use the nearest road heading where no yaw is authored.
        heights = road.heights(x, z)
        px, py, pz = x / UNITS, max(heights, default=0) / UNITS, z / UNITS
        _, _, yaw = min(directions, key=lambda a: (px - a[0])**2 + (pz - a[1])**2)
        if not math.isfinite(yaw) or not abs(py) <= MAX_METRES:
            raise ValueError('Invalid prop elevation or heading')
        result.append((px, py, pz, yaw, model, bool(heights)))
    return result


def _gates(data, props):
    import s1_drive_data
    from s1_scenery import UNITS
    marker = s1_drive_data.MARKER
    if len(data) < 4:
        raise ValueError('Truncated slalom marker count')
    count, = struct.unpack_from('<I', data)
    if not count or count * 2 != len(props) or len(data) != 4 + count * marker.size:
        raise ValueError('Expected one slalom marker per pair')
    result, used = [], set()
    for radius, _, _, _, bonus, x, _, z in marker.iter_unpack(data[4:]):
        x, z, radius = x / UNITS, z / UNITS, radius / UNITS
        if not 0 < radius <= MAX_METRES or not 0 < bonus <= 3600 or max(abs(x), abs(z)) > MAX_METRES:
            raise ValueError('Invalid slalom gate')
        # Markers and posts need not be in the same order. Check that the nearest
        # pair actually straddles the marker and belongs to no other gate.
        def distance(i):
            return (props[i][0] - x)**2 + (props[i][2] - z)**2
        a, b = sorted(range(len(props)), key=distance)[:2]
        ax, _, az = props[a][:3]
        bx, _, bz = props[b][:3]
        if (a in used or b in used or (ax - x) * (bx - x) + (az - z) * (bz - z) >= 0
                or math.hypot((ax + bx) / 2 - x, (az + bz) / 2 - z) > radius):
            raise ValueError('Unpaired slalom posts')
        used.update((a, b))
        # Face across the opening with local X along the posts and +Z along the road.
        yaw = math.atan2(az - bz, bx - ax)
        if math.cos(yaw - props[a][3]) < 0:
            yaw = math.remainder(yaw + math.pi, math.tau)
        for i in (a, b):
            props[i] = (*props[i][:3], yaw, *props[i][4:])
        result.append((x, z, radius, bonus, a, b))
    return result


def _geometry(extract, track):
    import export_track
    import scrtrack
    import s1_drive_data
    from s1_scenery import _member
    objects, instances = scrtrack.load_track(str(extract), track)
    road = export_track.RoadHeight(objects, [p for p in instances if p.raw[1] == 1])
    path = _member(extract / (track + 'H'), track + '.MMP', 64 << 20)
    _, directions = s1_drive_data.layout_lists(path.read_bytes(), path.name)
    return road, directions


def _models(gfx, track, names, width, height):
    import export_track
    import s1_frontend
    from s1_scenery import _emit_model, _member
    palette = s1_frontend.vga_palette(_member(gfx, track + '.COL', 768).read_bytes()).ravel().tolist()
    mlb = _member(gfx, track + '.MLB', width * height)
    mats = export_track.Materials(mlb.read_bytes(), palette)
    vertices, indices, models = [], [], []
    for name in names:
        first = len(vertices)
        models.append(_emit_model(_member(gfx, name, 8 << 20), mats, vertices, indices))
        xs, ys, zs = zip(*(v[0] for v in vertices[first:]))
        origin = ((min(xs) + max(xs)) / 2, min(ys), (min(zs) + max(zs)) / 2)
        for i in range(first, len(vertices)):
            v = vertices[i]
            vertices[i] = (tuple(x - o for x, o in zip(v[0], origin)), *v[1:])
    return vertices, indices, models, mlb


def _hd(directory, scrm, width, height, vertices, indices, mlb, options, runner, identity):
    """Give the existing HD stage only the prop geometry and the unmodified track texels."""
    import hd_textures as hd
    from PIL import Image
    from s1_scenery import VERTEX
    scene = directory / scrm.name
    with scrm.open('rb') as source, scene.open('xb') as dest:
        nv, ni, parts = struct.unpack_from('<3I', source.read(60), 8)
        source.seek(60 + parts * 64 + nv * VERTEX.size + ni * 4)
        dest.write(struct.pack('<4s7I28x', b'SCRM', 5, len(vertices), len(indices), 1, width, height, 0))
        dest.write(struct.pack('<32xII24x', 0, len(indices)))
        for p, n, uv, colour, pattern, base, size in vertices:
            dest.write(VERTEX.pack(*p, *n, *uv, colour, pattern, base, size))
        dest.write(struct.pack(f'<{len(indices)}I', *indices))
        dest.write(source.read(width * height * 4))
    argv = [str(scene), '--jobs', '1', '--detail', '0.6', '--reflect', '1', '--mlb', str(mlb), *options]
    if hd.main(argv=argv, upscale_runner=runner, upscaler_identity=identity):
        raise ValueError('Prop HD generation failed')
    stem = scene.stem + '_hd'
    table = directory / (stem + '.bin')
    metadata = json.loads((directory / (stem + '_materials.json')).read_bytes())
    if metadata['base'] != ('realesrgan' if identity else 'cpu-bicubic') or metadata['upscaler'] != identity:
        raise ValueError('Unexpected prop upscaler')
    with Image.open(directory / (stem + '.png')) as image:
        hd.validate_animations(scene, table, metadata, image.size)
        materials, rects = {}, []
        for base, size, x, y, w, h, info in struct.iter_unpack('<7I', table.read_bytes()[24:]):
            rects.append((x, y, w, h | ((info & 255) << 16)))
            materials[base, size] = len(rects)
        # Discard unused columns on the right, retaining the mip gutters of every tile.
        tw = max(x + w for x, _, w, _ in rects) + hd.GUTTER
        pixels = image.crop((0, 0, tw, image.height)).tobytes()
        return materials, rects, tw, image.height, pixels


def _refill(path):
    import s1_drive_data
    rows = s1_drive_data._value_lines(path.read_text(encoding='latin-1'), path.name, 'TRACK_DATA')
    if not rows or len(rows[0][1]) < 4:
        raise ValueError(f'{path.name} has no special mode timer')
    seconds = s1_drive_data._number(rows[0][1][3], path.name, 'carnage')
    if seconds > 3600:
        raise ValueError(f'{path.name} has an invalid special mode timer')
    return seconds


def generate(extract, track, out, options, runner=None, identity=None):
    import s1_drive_data
    import safe_scrdat
    from s1_scenery import _atlas_size, _member, VERTEX
    if not re.fullmatch(r'MAP[1-6]', track):
        raise ValueError('Expected a forward S1 circuit')
    extract, out = safe_scrdat.checked_path(extract), safe_scrdat.checked_path(out)
    scrm = out / (track + '.scrm')
    width, height = _atlas_size(scrm, track)
    road, headings = _geometry(extract, track)
    layouts, definitions = {}, None
    for layout in (track, track + 'I'):
        data = extract / layout
        rows = _definitions(_member(data, track + 'DAT.DTR', 1 << 20))
        if definitions is not None and definitions != rows:
            raise ValueError('Reversed prop models differ from the paired graphics')
        definitions = rows
        raw = s1_drive_data.direction_points(headings, layout != track)
        directions = list(zip(raw[::3], raw[1::3], raw[2::3]))
        groups = [_placements(_member(data, track + mode + '.SPL', 8 + MAX_PROPS * 56).read_bytes(),
                              len(rows), road, directions) for mode in ('OST', 'CNG', 'SLA')]
        gates = _gates(_member(data, track + 'SLA.MRK', 1 << 20).read_bytes(), groups[-1])
        refills = [_refill(_member(data, track + letter + '.DTR', 1 << 20))
                   for letter in s1_drive_data.DIFFICULTY_FILES]
        layouts[layout] = groups, gates, refills
    # Column-major blocks preserve every original row number in the first block.
    names = [name for column in zip(*definitions) for name in column]
    vertices, indices, models, mlb = _models(extract / (track + 'H'), track, names, width, height)
    with tempfile.TemporaryDirectory(dir=out, prefix='.props-') as tmp:
        directory = Path(tmp)
        materials, rects, tw, th, pixels = _hd(directory, scrm, width, height, vertices, indices, mlb,
                                              options, runner, identity)
        body = bytearray()
        for p, n, uv, colour, pattern, base, size in vertices:
            if pattern:
                pattern |= materials[base, size] << 16
            body += VERTEX.pack(*p, *n, *uv, colour, pattern, base, size)
        body += struct.pack(f'<{len(indices)}I', *indices)
        for start, count in models:
            body += struct.pack('<2I', start, count)
        for layout, (groups, gates, refills) in layouts.items():
            path = directory / (layout + '_props.bin')
            with path.open('xb') as stream:
                stream.write(HEADER.pack(b'SPRP', 3, layout.encode('ascii'), width, height, tw, th, len(rects),
                                         len(vertices), len(indices), len(models), *map(len, groups), len(gates)))
                stream.write(REFILLS.pack(*refills))
                stream.write(body)
                for group in groups:
                    for prop in group:
                        stream.write(PLACEMENT.pack(*prop))
                for gate in gates:
                    stream.write(GATE.pack(*gate))
                for rect in rects:
                    stream.write(struct.pack('<4I', *rect))
                stream.write(pixels)
            check_header(path, layout, width, height)
        for layout in layouts:
            target = safe_scrdat.checked_path(out / (layout + '_props.bin'))
            os.replace(directory / target.name, target)


def main(*, upscale_runner=None, upscaler_identity=None):
    import s1_drive_data
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extract', type=Path, required=True)
    parser.add_argument('--track', required=True)
    parser.add_argument('--out', type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--cpu-upscale', action='store_true')
    group.add_argument('--upscayl')
    parser.add_argument('--model')
    args = parser.parse_args()
    if bool(args.upscayl) != bool(args.model) or (args.upscayl and not upscale_runner):
        parser.error('Real-ESRGAN requires the generation worker and its verified resources')
    options = ['--cpu-upscale'] if args.cpu_upscale else ['--upscayl', args.upscayl, '--model', args.model]
    try:
        generate(args.extract, args.track, args.out, options, upscale_runner, upscaler_identity)
    except (OSError, ValueError, s1_drive_data.DriveDataError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
