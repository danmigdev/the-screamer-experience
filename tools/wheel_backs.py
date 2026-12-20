"""Close exposed backs of selected original spinning wheel pictures."""

from pathlib import Path
import struct
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repair_shadow import PART
from scrm_io import VERTEX_DTYPE

MEMBERS = ('AUTO02.3DX', 'AUTO03.3DX', 'AUTO04.3DX', 'AUTO05.3DX', 'AUTO06.3DX')
ATLAS_ALPHA = 6
BAKED_SHADE = 1 << 14


def reverse_faces(front, tyre, side):
    """Keep the original cut-out from both sides, darkened on its reverse.

    The picture is sometimes wider than the tread or a little proud of it.
    Its silhouette changes with spin. Back it at the very same points and
    with the very same coverage, without extending the tread or the arch.
    """
    if front.shape != (2, 3) or side not in (-1, 1):
        raise ValueError('Expected one outer hub quad')
    if not all(np.isfinite(v[f]).all() for v in (front, tyre) for f in ('pos', 'normal', 'uv')):
        raise ValueError('Non-finite wheel geometry')
    if (not np.all(front['pattern'] == ATLAS_ALPHA)
            or any(np.unique(front[f]).size != 1 for f in ('tex_base', 'tex_size'))):
        raise ValueError('Expected a single cut-out hub material')
    xyz = front['pos'].astype(float)
    normals = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
    corners = np.unique(xyz.reshape(-1, 3), axis=0)
    if (len(corners) != 4 or np.ptp(corners[:, 0]) != 0
            or not np.all(normals[:, 0] * side > 0)
            or not np.allclose(front['normal'], (side, 0., 0.))):
        raise ValueError('Expected an outward-facing wheel picture')
    # Use the local sidewall's own colour as a multiplier. Full vertex
    # alpha leaves coverage entirely up to the artwork in both render paths.
    wall = (tyre['pattern'] == 0) & (tyre['normal'][..., 0] * side > .99)
    colours = np.unique(tyre['color'][wall])
    if len(colours) != 1 or int(colours[0]) >> 24 != 255:
        raise ValueError('Missing or ambiguous sidewall')
    back = front[:, [0, 2, 1]].copy()
    back['normal'] *= -1
    back['pattern'] |= BAKED_SHADE
    back['color'] = colours[0]
    return back


def wheel_backs(scene, member, pivots):
    """Validate a single model and yield only its missing hub backs."""
    if member not in MEMBERS:
        raise ValueError('Unsupported wheel model')
    import car_body
    import car_contacts as contacts

    body = scene.parts[car_body.identify(scene.parts, member, pivots)]
    owner = body[4]
    revision = contacts.LEGACY_CONTACTS_REVISION
    hits = [p for p in scene.parts if p[3:5] == (contacts.CONTACT_KIND, owner)]
    if (body[8] not in (revision, revision - 1) or len(hits) != 1 or hits[0][8] != revision
            or not 0 <= owner < 16):
        raise ValueError('Expected a contact-preserved body with or without mirrors')
    scene.draw(body)
    scene.draw(hits[0])
    data = memoryview(scene.data)
    vertices = np.frombuffer(data, VERTEX_DTYPE, scene.nv, scene.vertices)
    indices = np.frombuffer(data, '<u4', scene.ni, scene.indices)
    width, height = struct.unpack_from('<2I', data, 20)
    atlas = np.frombuffer(data, np.uint8, width * height * 4, scene.atlas).reshape(-1, 4)

    def draw(part):
        scene.draw(part)
        ids = indices[part[1]:part[1] + part[2]]
        return ids, vertices[ids].reshape(-1, 3)

    tyres = {p[5:9]: p for p in scene.parts if p[3:5] == (2, owner)}
    hubs = [(i, p) for i, p in enumerate(scene.parts) if p[3:5] == (3, owner)]
    if len(tyres) != 4 or len(hubs) != 4 or {p[2] for _, p in hubs} not in ({6}, {12}):
        raise ValueError('Expected four matching hubs')
    for i, p in hubs:
        if p[5:9] not in tyres or not np.isfinite(p[8]) or p[8] <= 0:
            raise ValueError('Mismatched tyre and hub')
        _, tyre = draw(tyres[p[5:9]])
        ids, hub = draw(p)
        front = hub[:2]
        car_body.check_tiles(front, atlas)
        back = reverse_faces(front, tyre, np.sign(p[5]))
        if p[2] == 12:
            # The generated reverse is its own signature. Do not claim a
            # body revision or accept stale or partially applied repairs.
            if hub[2:].tobytes() != back.tobytes():
                raise ValueError('Unrecognised wheel back')
            continue
        yield i, p, ids, back


def _stage(path, output, references):
    """Append the verified backs as one transaction, preserving prior ranges."""
    import car_contacts as contacts

    path, output = Path(path), Path(output)
    if path.resolve() == output.resolve() or (output.exists() and path.samefile(output)):
        raise ValueError('Use a separate candidate path')
    scene = contacts.Scene(path.read_bytes())
    data = memoryview(scene.data)
    header = bytearray(data[:scene.vertices])
    appended, ranges = bytearray(), bytearray()
    changes = [change for member, pivots in references.items()
               for change in wheel_backs(scene, member, pivots)]
    for i, p, ids, back in changes:
        start = scene.ni + len(ranges) // 4
        offset = scene.nv + len(appended) // VERTEX_DTYPE.itemsize
        PART.pack_into(header, contacts.HEADER_SIZE + i * PART.size, p[0], start, 12, *p[3:])
        ranges.extend(ids.tobytes())
        ranges.extend(np.arange(offset, offset + back.size, dtype='<u4').tobytes())
        appended.extend(back.tobytes())
    if not appended:
        return False
    struct.pack_into('<2I', header, 8, scene.nv + len(appended) // VERTEX_DTYPE.itemsize,
                     scene.ni + len(ranges) // 4)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / 'candidate.scrm'
        with stage.open('wb') as dest:
            for block in (header, data[scene.vertices:scene.indices], appended,
                          data[scene.indices:scene.atlas], ranges, data[scene.atlas:]):
                dest.write(block)
        stage.replace(output)
    return True


def repair(path, output, member, *, pivots):
    """Repoint a single verified model's hub ranges after contact preservation."""
    return _stage(path, output, {member: pivots})


def repair_all(path, output, extract, track):
    """Stage these wheels after preserving contacts, before or after mirrors."""
    import car_body

    pivots = {member: car_body.reference(extract, track, member)[0] for member in MEMBERS}
    return _stage(path, output, pivots)
