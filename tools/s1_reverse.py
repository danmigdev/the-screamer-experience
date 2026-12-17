"""Build a reversed S1 course beside its completed forward course.

    python -I -B tools/s1_reverse.py --extract EXTRACT --track MAP1I --out CONTENT

The paired graphics archive supplies the same road, models, lights, material
tables and radar walls. The two layouts use one forward HD pack. Only the
racing lines in the SCRM change. Driving rules, markers and camera posts are
handled by their own generation stages.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import sys
import tempfile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_track
import hd_textures
import hud_assets
import s1_poses
import s1_scenery
from safe_scrdat import checked_path
import scrspl
import scrtrack


REQUIRED = ('.scrm', '_cockpit.bin', '_hd.bin', '_hd.png', '_hd_materials.json',
            '_hud.bin', '_hud.png', '_hud.json', '_motion.bin', '_poses.bin')
OPTIONAL = ('_lights.bin', '_lamps.json', '_cockpit.json', '_hd_panes.png', '_veg_stats.json', '_hd_paint.bin')


def _base(track):
    if not track.endswith('I') or track[:-1] not in hud_assets.TRACKS:
        raise ValueError('Expected a reverse S1 layout MAP1I..MAP6I')
    return track[:-1]


def _file(path, limit=1 << 30):
    path = checked_path(path)
    if not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError('Missing, empty or oversized input: ' + path.name)
    return path


def _manifest(path):
    data = json.loads(_file(path, 16 << 20).read_bytes())
    if not isinstance(data, dict):
        raise ValueError('Expected an object in ' + path.name)
    return data


def _json(data):
    return (json.dumps(data, sort_keys=True, indent=1, allow_nan=False) + '\n').encode('utf-8')


def _hud(directory, track):
    """Derive the reverse table from the validated forward atlas and its one wall list."""
    base = _base(track)
    for suffix in ('_hud.json', '_hud.png', '_hud.bin'):
        _file(directory / (base + suffix), 32 << 20)
    manifest = hud_assets.validate(directory, base, per_track=True)
    table = bytearray((directory / (base + '_hud.bin')).read_bytes())
    at = 24 + 56 * manifest['elements'] + 4
    table[at:at + 8] = struct.pack('<8s', track.encode('ascii'))
    manifest['track'] = manifest['radar_walls'][0]['track'] = track
    manifest['atlas']['file'] = track + '_hud.png'
    manifest['table'] = track + '_hud.bin'
    for row in manifest['files']:
        row['path'] = track + row['path'][len(base):]
        if row['path'] == manifest['table']:
            row['sha256'] = hashlib.sha256(table).hexdigest()
    return manifest, table


def validate_hud(directory, track):
    """Verify the reverse identity, hashes, radar and shared source provenance."""
    directory = checked_path(directory)
    expected, table = _hud(directory, track)
    if (_manifest(directory / (track + '_hud.json')) != expected
            or _file(directory / (track + '_hud.bin'), len(table)).read_bytes() != table):
        raise ValueError('Reverse HUD manifest or radar differs from its paired course')
    png = _file(directory / expected['atlas']['file'], 32 << 20)
    atlas = next(row for row in expected['files'] if row['path'] == png.name)
    if png.stat().st_size != atlas['size'] or hud_assets.digest(png) != atlas['sha256']:
        raise ValueError('Reverse HUD atlas differs from its paired course')
    return expected


def _opponents(path):
    """Reject partial or unlinked input before the exporter's development fallback."""
    data = _file(path, 1 << 20).read_bytes()
    splines = scrspl.parse(data)
    if not 1 <= len(splines) <= 64 or sum(8 + len(s.points) * 56 for s in splines) != len(data):
        raise ValueError('Invalid racing line file')
    samples = 0
    for line in splines:
        nodes = line.points
        if not 3 <= len(nodes) <= 4096:
            raise ValueError('Invalid racing line node count')
        seen, i, longest = set(), line.start_node, 0.0
        while 0 <= i < len(nodes) and i not in seen:
            seen.add(i)
            node = nodes[i]
            i = node.value
            if not 0 <= i < len(nodes):
                raise ValueError('Racing line link outside its node table')
            longest = max(longest, math.dist(node.p[::2], nodes[i].p[::2]))
        if i != line.start_node or len(seen) != len(nodes):
            raise ValueError('Racing line links must form one closed loop')
        # Bound spline_paths' dense subdivision before it allocates the samples.
        samples += 2 * len(nodes) * max(32, int(longest / (export_track.UNITS_PER_METRE * 0.5)))
        if samples > 4000000:
            raise ValueError('Excessive racing line subdivision')
    return data


def _paths(root, base, road, count):
    paths = export_track.spline_paths(root, base, road)
    if len(paths) != count or any(not 4 <= len(path) <= 1000000 for path in paths):
        raise ValueError('Racing lines do not match the paired course')
    result = bytearray()
    for path in paths:
        result += struct.pack('<I', len(path))
        for point in path:
            result += struct.pack('<4f', *point)
    return result


def _layout(scrm, extract, track, scratch):
    base = _base(track)
    source = base + 'OPP.SPL'
    _opponents(extract / base / source)
    reverse = _opponents(extract / track / source)
    for suffix in ('.UNR', '.MMP'):
        _file(extract / (base + 'H') / (base + suffix), 64 << 20)
    with scrm.open('rb') as stream:
        header = stream.read(60)
        if len(header) != 60 or header[:8] != struct.pack('<4sI', b'SCRM', 5):
            raise ValueError('Expected an SCRM v5 course')
        nv, ni, parts, width, height, count = struct.unpack_from('<6I', header, 8)
        start = 60 + parts * 64 + nv * 48 + ni * 4 + width * height * 4
        if (not nv or not ni or ni % 3 or not 0 < parts <= 100000 or width != 256 or not 0 < height <= 16384
                or not 1 <= count <= 64 or start >= scrm.stat().st_size):
            raise ValueError('Invalid SCRM geometry or path extent')
        indices = 0
        for _ in range(parts):
            first, size, kind = struct.unpack_from('<3I', stream.read(64), 32)
            if first + size > ni or first % 3 or size % 3:
                raise ValueError('Invalid SCRM part range')
            if kind == 0:
                if indices or not size:
                    raise ValueError('Invalid SCRM track part')
                indices = size
        if not indices:
            raise ValueError('Missing SCRM track part')
        geometry = scrtrack.load_track(extract, base)
        road = export_track.RoadHeight(*geometry)
        forward = _paths(extract, base, road, count)
        stream.seek(start)
        if stream.read(len(forward)) != forward:
            raise ValueError('Forward SCRM does not match the supplied racing lines and road')
        end = stream.tell()
    # Reverse archives retain the forward member name. Give spline_paths the
    # expected directory structure without modifying either extracted archive.
    (scratch / base).mkdir()
    (scratch / base / source).write_bytes(reverse)
    replacement = _paths(scratch, base, road, count)
    if replacement == forward:
        raise ValueError('The reverse racing lines duplicate the forward course')
    return start, end, replacement, indices, geometry


def _scenery(files, extract, track, indices, geometry):
    base = _base(track)
    for suffix in ('DAT.DTR', 'ANM.SPL'):
        name = base + suffix
        a = _file(extract / base / name, 1 << 20)
        b = _file(extract / track / name, 1 << 20)
        if a.read_bytes() != b.read_bytes():
            raise ValueError('Reverse scenery differs from its paired source: ' + name)
    motion = _file(files['_motion.bin'], 128 << 20).read_bytes()
    if motion != s1_scenery.build(extract, base, files['.scrm']):
        raise ValueError('Motion sidecar differs from its source or atlas')
    poses = _file(files['_poses.bin'], 48 << 20).read_bytes()
    if len(poses) < s1_poses.HEADER.size:
        raise ValueError('Truncated pose header')
    magic, version, name, count, blocks = s1_poses.HEADER.unpack_from(poses)
    if ((magic, version, name, count) != (b'SPOS', 1, struct.pack('<8s', base.encode('ascii')), indices)
            or not 1 <= blocks <= s1_poses.MAX_BLOCKS):
        raise ValueError('Pose sidecar does not match the forward course')
    # The spans refer to the unchanged SCRM triangles. Recompute the transforms
    # from the single graphics archive in the same placement and block order.
    objects, instances = geometry
    unr = extract / (base + 'H') / (base + '.UNR')
    expected = s1_poses.PoseExport(base, unr.read_bytes(), instances)
    offset = s1_poses.HEADER.size
    for instance in instances:
        if instance.obj not in expected.models:
            continue
        for index, mesh in enumerate(objects[instance.obj].lods[0]):
            if offset + s1_poses.BLOCK.size > len(poses):
                raise ValueError('Truncated pose block')
            first, size, frames = s1_poses.BLOCK.unpack_from(poses, offset)
            expected.capture(instance, index, mesh, first, size)
            offset += s1_poses.BLOCK.size + 48 * (1 + frames)
    if offset != len(poses) or poses != expected.encode(indices):
        raise ValueError('Pose sidecar differs from its source')
    identity = struct.pack('<8s', track.encode('ascii'))
    return {suffix: data[:8] + identity + data[16:]
            for suffix, data in (('_motion.bin', motion), ('_poses.bin', poses))}


def _sidecars(files, out, track):
    base = _base(track)
    with files['_cockpit.bin'].open('rb') as stream:
        head = stream.read(28)
    if len(head) != 28 or head[:8] != struct.pack('<4sI', b'SCKP', 2):
        raise ValueError('Invalid cockpit header')
    models, parts, nv, ni, rows = struct.unpack_from('<5I', head, 8)
    if (not 1 <= models <= 64 or not 1 <= parts <= 4096 or not nv or not ni or ni % 3 or rows > 16384
            or files['_cockpit.bin'].stat().st_size != 28 + 256 * models + 96 * parts + 48 * nv + 4 * ni + 1024 * rows):
        raise ValueError('Invalid cockpit extent')
    if '_lights.bin' in files:
        with files['_lights.bin'].open('rb') as stream:
            head = stream.read(16)
        if len(head) != 16 or head[:8] != struct.pack('<4sI', b'SCFX', 1):
            raise ValueError('Invalid light header')
        count, stride = struct.unpack_from('<II', head, 8)
        if count > 65536 or stride not in (80, 96) or files['_lights.bin'].stat().st_size != 16 + count * stride:
            raise ValueError('Invalid light extent')
    metadata = _manifest(files['_hd_materials.json'])
    with Image.open(files['_hd.png']) as image:
        hd_textures.validate_animations(files['.scrm'], files['_hd.bin'], metadata, image.size,
                                        files.get('_hd_paint.bin'))
        image.verify()
    if 'pane_mask' in metadata:
        if metadata['pane_mask'] != base + '_hd_panes.png' or '_hd_panes.png' not in files:
            raise ValueError('Missing or mismatched HD pane mask')
    manifest, table = _hud(out, track)
    changes = {'_hud.bin': table, '_hud.json': _json(manifest)}
    if '_lamps.json' in files:
        lamps = _manifest(files['_lamps.json'])
        if lamps.get('track') != base:
            raise ValueError('Lamp report belongs to a different course')
        lamps['track'] = track
        changes['_lamps.json'] = _json(lamps)
    return changes


def generate(extract, track, out):
    """Validate all dependencies before writing any file in the new layout."""
    base = _base(track)
    extract, out = checked_path(extract), checked_path(out)
    if any(out.glob(track + '_hd*')):
        raise FileExistsError('Reverse layouts must use the paired forward HD pack')
    files = {}
    for suffix in REQUIRED + OPTIONAL:
        if checked_path(out / (track + suffix)).exists():
            raise FileExistsError('Refusing to overwrite ' + track + suffix)
        src = checked_path(out / (base + suffix))
        if suffix in REQUIRED or src.exists():
            files[suffix] = _file(src)
    with tempfile.TemporaryDirectory(prefix='reverse-', dir=out.parent) as temp:
        start, end, paths, indices, geometry = _layout(files['.scrm'], extract, track, Path(temp))
    changes = _scenery(files, extract, track, indices, geometry)
    changes.update(_sidecars(files, out, track))
    # The generation worker owns the outer content transaction. No links or
    # rewrites of existing files, including the paired forward track.
    for suffix, src in files.items():
        if suffix.startswith('_hd'):
            continue  # the index names the verified forward HD pack explicitly
        with (out / (track + suffix)).open('xb') as target:
            if suffix in changes:
                target.write(changes[suffix])
                continue
            with src.open('rb') as source:
                if suffix == '.scrm':
                    while source.tell() < start:
                        chunk = source.read(min(start - source.tell(), 1 << 20))
                        if not chunk:
                            raise ValueError('Truncated SCRM during copy')
                        target.write(chunk)
                    target.write(paths)
                    source.seek(end)
                shutil.copyfileobj(source, target, 1 << 20)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extract', type=Path, required=True)
    parser.add_argument('--track', required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    try:
        generate(args.extract, args.track, args.out)
    except (OSError, ValueError, struct.error) as error:
        parser.error(str(error))
    print('Paired reverse layout:', args.track)


if __name__ == '__main__':
    main()
