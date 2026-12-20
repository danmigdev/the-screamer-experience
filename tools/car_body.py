"""Shared guards and a transactional, body-only SCRM rewrite for local car stages."""

from pathlib import Path
import re
import struct
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scr3d
from repair_shadow import HEADER, PART
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS, UNITS_PER_METRE, model_windows


def reference(extract, track, member):
    if not re.fullmatch(r'MAP[0-9]+', track):
        raise ValueError('Expected source track MAPn (use the forward name for both directions)')
    folder = Path(extract) / (track + 'H')
    model = scr3d.parse_object((folder / member).read_bytes())
    windows = model_windows(model, (folder / (track + '.MLB')).read_bytes())
    return scr3d.wheel_pivots(model), windows


def identify(parts, member, pivots):
    name = Path(member).stem.lower().encode('ascii')
    matches = [i for i, p in enumerate(parts) if p[3] == 1 and p[0].split(b'\0')[0] == name]
    if len(matches) != 1:
        raise ValueError(f'Expected one exported body for {member}')
    body = parts[matches[0]]
    if sum(p[3:5] == body[3:5] for p in parts) != 1:
        raise ValueError('Ambiguous body owner')
    expected = sorted(pivots.values())
    if len(expected) != 4 or len({(x > 0, z > 0) for x, y, z in expected if x and z}) != 4:
        raise ValueError('Expected four source wheel corners')
    for kind in (2, 3):
        actual = sorted(tuple(x * UNITS_PER_METRE for x in p[5:8])
                        for p in parts if p[3] == kind and p[4] == body[4] and p[2])
        if actual != expected:
            raise ValueError(f'Wheels do not match {member}')
    return matches[0]


def check_glass(triangles, windows):
    """Match entire triangles. Sharing a bounding box or a vertex list is insufficient."""
    glass = triangles[(triangles['pattern'][:, 0] & GLASS) != 0]

    def corners(points):
        return sorted(tuple(sorted(map(tuple, face))) for face in points)

    if not len(glass) or corners(glass['pos']) != corners(windows.patches):
        raise ValueError('Glazing does not match the model')
    if not np.isin(glass['tex_size'], windows.sizes).all():
        raise ValueError('Wrong glazing material')


def normals(triangles):
    points = triangles['pos'].astype(float)
    n = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    length = np.linalg.norm(n, axis=1)
    if np.any(length < 1e-10) or not np.isfinite(length).all():
        raise ValueError('Invalid or degenerate body triangle')
    return n / length[:, None]


def check_tiles(triangles, atlas):
    """Reject mixed-material triangles and out-of-range texture addresses before cutting."""
    for field in ('pattern', 'tex_base', 'tex_size'):
        values = triangles[field]
        if np.any(values != values[:, :1]):
            raise ValueError('Mixed body material')
    textured = (triangles['pattern'][:, 0] & 255) != 0
    bases = triangles['tex_base'][textured, 0].astype(np.int64)
    sizes = triangles['tex_size'][textured, 0].astype(np.int64)
    u, v = sizes & 65535, sizes >> 16
    if np.any(u >= 256) or np.any(bases + 256 * v + u >= len(atlas)):
        raise ValueError('Body texture outside atlas')


def repair(path, output, member, revision, rebuild, *, pivots, windows):
    """Append a replacement mesh. Repoint only its part and leave all chunks opaque."""
    path, output = Path(path), Path(output)
    if path.resolve() == output.resolve():
        raise ValueError('Use a separate candidate path')
    raw = path.read_bytes()
    if len(raw) < 60:
        raise ValueError('Truncated SCRM header')
    magic, version, nv, ni, count, width, height, _ = HEADER.unpack_from(raw)
    if magic != b'SCRM' or version != 5 or width != 256 or not height:
        raise ValueError('Expected SCRM v5 with the original atlas')
    data = memoryview(raw)
    first = 60 + count * PART.size
    second = first + nv * VERTEX_DTYPE.itemsize
    tail = second + ni * 4
    if tail + width * height * 4 > len(data):
        raise ValueError('Truncated SCRM')
    parts = list(PART.iter_unpack(data[60:first]))
    target = identify(parts, member, pivots)
    body = list(parts[target])
    if body[8] not in (0., revision):
        raise ValueError('Unsupported repair revision. Regenerate from the original files.')
    v = np.frombuffer(data[first:second], dtype=VERTEX_DTYPE)
    indices = np.frombuffer(data[second:tail], dtype='<u4')
    atlas = np.frombuffer(data, dtype=np.uint8, offset=tail, count=width * height * 4).reshape(-1, 4)
    wheels = []
    for p in parts:
        if p[4] != body[4] or p[3] not in (1, 2, 3):
            continue
        start, size, kind = p[1:4]
        if size < 3 or size % 3 or start + size > ni:
            raise ValueError('Invalid car part range')
        ids = indices[start:start + size]
        if ids.max() >= nv:
            raise ValueError('Invalid car vertex index')
        if kind == 1:
            source = v[ids].reshape(-1, 3)
        elif kind == 2:
            if not np.isfinite(v['pos'][ids]).all():
                raise ValueError('Invalid tyre dimensions')
            wheels.append((np.array(p[5:8]), v['pos'][ids]))
    check_glass(source, windows)
    check_tiles(source, atlas)
    if not all(np.isfinite(source[k]).all() for k in ('pos', 'normal', 'uv')):
        raise ValueError('Non-finite source mesh')
    if body[8] == revision:
        validate(source)
        return False

    triangles = rebuild(source, wheels, atlas)
    check_glass(triangles, windows)
    check_tiles(triangles, atlas)
    triangles['normal'] = normals(triangles)[:, None]
    validate(triangles)
    size = triangles.size
    header = bytearray(data[:first])
    struct.pack_into('<2I', header, 8, nv + size, ni + size)
    body[1:3] = [ni, size]
    body[8] = revision
    PART.pack_into(header, 60 + target * PART.size, *body)
    # A single file can be installed atomically with a same-directory rename.
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / 'candidate.scrm'
        with stage.open('wb') as f:
            f.write(header)
            f.write(data[first:second])
            triangles.tofile(f)
            f.write(data[second:tail])
            np.arange(nv, nv + size, dtype='<u4').tofile(f)
            f.write(data[tail:])
        stage.replace(output)
    return True


def validate(triangles):
    """The opaque skin has its own closed window returns. Glass is single-layer."""
    if not np.isfinite(triangles['uv']).all():
        raise ValueError('Non-finite body UV')
    if not np.allclose(triangles['normal'], normals(triangles)[:, None], atol=1e-6):
        raise ValueError('Invalid body normals')
    closed(triangles[(triangles['pattern'][:, 0] & GLASS) == 0])


def edges(triangles):
    """Directed edges by unsplit position, independent of UV and normal seams."""
    found = {}
    for i, face in enumerate(triangles):
        a, b, c = map(tuple, face['pos'])
        for j, edge in enumerate(((a, b), (b, c), (c, a))):
            if edge in found:
                raise ValueError('Overlapping panels or inconsistent winding')
            found[edge] = (i, j)
    return found


def closed(triangles):
    directed = edges(triangles)
    if not directed or any((b, a) not in directed for a, b in directed):
        raise ValueError('Incomplete body shell')


def stitch(triangles):
    """Match a long panel edge to the opposing chain of shorter edges.

    The shorter segments need not be exactly collinear. Follow their positions
    and interpolate the long edge's own UVs. Reject actual openings.
    """
    directed = edges(triangles)
    boundary = {(a, b): ij for (a, b), ij in directed.items() if (b, a) not in directed}
    following = {a: b for a, b in boundary}
    if len(following) != len(boundary):
        raise ValueError('Ambiguous panel boundary')
    result = list(triangles)
    while boundary:
        a, b = max(boundary, key=lambda e: np.linalg.norm(np.subtract(*e)))
        i, j = boundary.pop((a, b))
        if result[i] is None:
            raise ValueError('Multiple open sides of the same panel')
        v, w, tip = np.roll(result[i], -j)
        result[i] = None
        direction = np.subtract(a, b)
        points = [w]
        previous = 0.
        p = b
        while p != a:
            q = following[p]
            boundary.pop((p, q))
            t = np.dot(np.subtract(q, b), direction) / np.dot(direction, direction)
            gap = np.linalg.norm(np.subtract(q, b) - t * direction)
            if t <= previous or t > 1 or gap > .05 * np.linalg.norm(direction):
                raise ValueError('Open panel wider than seam tolerance')
            vertex = w.copy()
            vertex['pos'] = q
            vertex['uv'] = (1 - t) * w['uv'] + t * v['uv']
            points.append(vertex)
            previous, p = t, q
        result.extend(np.array([y, x, tip], dtype=VERTEX_DTYPE) for x, y in zip(points, points[1:]))
    sealed = np.array([face for face in result if face is not None], dtype=VERTEX_DTYPE)
    closed(sealed)
    return sealed
