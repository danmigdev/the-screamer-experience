"""Preserve original contact ranges after the local body-only car stages."""

import argparse
from mmap import ACCESS_READ, mmap
from pathlib import Path
import shutil
import struct
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repair_shadow import HEADER, PART
from scrm_io import VERTEX_DTYPE

BODY_REVISION = -1.
LEGACY_CONTACTS_REVISION = -9.
LEGACY_MIRRORS_REVISION = -10.
CONTACT_KIND = 6
HEADER_SIZE = 60


class Scene:
    """Keep the original buffers and optional trailing chunks opaque."""

    def __init__(self, data):
        self.data = data
        if len(data) < HEADER_SIZE:
            raise ValueError('Truncated scene header')
        magic, version, self.nv, self.ni, count, width, height, _ = HEADER.unpack_from(data)
        if magic != b'SCRM' or version != 5 or width != 256 or not height:
            raise ValueError('Expected an SCRM v5 driving export')
        self.vertices = HEADER_SIZE + count * PART.size
        self.indices = self.vertices + self.nv * VERTEX_DTYPE.itemsize
        self.atlas = self.indices + self.ni * 4
        if self.atlas + width * height * 4 > len(data):
            raise ValueError('Truncated scene')
        self.parts = list(PART.iter_unpack(data[HEADER_SIZE:self.vertices]))

    def draw(self, part, first_vertex=0):
        start, length = part[1:3]
        if start % 3 or not length or length % 3 or start + length > self.ni:
            raise ValueError('Invalid car part range')
        offset = self.indices + start * 4
        ids = np.frombuffer(self.data[offset:offset + length * 4], dtype='<u4')
        if ids.min() < first_vertex or ids.max() >= self.nv:
            raise ValueError('Invalid car vertex reference')
        points = np.frombuffer(self.data, VERTEX_DTYPE, self.nv, self.vertices)['pos'][ids]
        if not np.isfinite(points).all():
            raise ValueError('Non-finite car geometry')

    def target(self, owner):
        bodies = [i for i, p in enumerate(self.parts) if p[3:5] == (1, owner)]
        if len(bodies) != 1 or any(p[3:5] == (CONTACT_KIND, owner) for p in self.parts):
            raise ValueError('Expected one original body without separate contacts')
        body = self.parts[bodies[0]]
        if body[8] != 0.:
            raise ValueError('Contact source is already rebuilt')
        self.draw(body)
        corners = {2: [], 3: []}
        for p in self.parts:
            if p[4] == owner and p[3] in corners:
                self.draw(p)
                if not np.isfinite(p[5:9]).all() or p[8] <= 0:
                    raise ValueError('Invalid wheel transform')
                corners[p[3]].append(p[5:8])
        if (len(corners[2]) != 4 or sorted(corners[2]) != sorted(corners[3])
                or len({(x > 0, z > 0) for x, y, z in corners[2] if x and z}) != 4):
            raise ValueError('Expected four original tyre and hub pairs')
        return bodies[0]


def unchanged(original, rebuilt, a, b, size):
    # Compare in bounded chunks even for large scenes with HD metadata.
    block = 1024 * 1024
    for offset in range(0, size, block):
        end = min(offset + block, size)
        if original.data[a + offset:a + end] != rebuilt.data[b + offset:b + end]:
            raise ValueError('Original scene data changed between body stages')


def contact_header(original, rebuilt, owners):
    """Validate the append-only body stages and return only the new header."""
    count = len(original.parts)
    extra = len(rebuilt.parts) - count
    if extra not in (0, len(owners)):
        raise ValueError('Unexpected number of contact parts')
    if (original.data[20:HEADER_SIZE] != rebuilt.data[20:HEADER_SIZE]
            or rebuilt.nv <= original.nv or rebuilt.ni <= original.ni
            or len(original.data) - original.atlas != len(rebuilt.data) - rebuilt.atlas):
        raise ValueError('Mismatched scene headers or missing body stages')
    header = bytearray(rebuilt.data[:HEADER_SIZE + count * PART.size])
    contacts = bytearray()
    targets = set()
    ranges = []
    for owner in sorted(owners):
        i = original.target(owner)
        before, after = original.parts[i], rebuilt.parts[i]
        if (before[0] != after[0] or before[3:8] != after[3:8]
                or after[8] != (LEGACY_CONTACTS_REVISION if extra else BODY_REVISION)):
            raise ValueError('Unexpected staged body identity or revision')
        rebuilt.draw(after, original.nv)
        ranges.append(after[1:3])
        targets.add(i)
        # The replacement body stays visible. Its original triangles remain
        # indexed at the same offsets in both exports for BuildCollision.
        PART.pack_into(header, HEADER_SIZE + i * PART.size, *after[:8], LEGACY_CONTACTS_REVISION)
        contacts.extend(PART.pack(b'body_contacts', *before[1:3], CONTACT_KIND, owner,
                                  0., 0., 0., LEGACY_CONTACTS_REVISION))
    for i in range(count):
        if i not in targets:
            start = HEADER_SIZE + i * PART.size
            if original.data[start:start + PART.size] != header[start:start + PART.size]:
                raise ValueError('Wheel or unrelated scene part changed')
    cursor = original.ni
    for start, length in sorted(ranges):
        if start != cursor:
            raise ValueError('Staged bodies must occupy separate appended ranges')
        cursor += length
    if cursor != rebuilt.ni:
        raise ValueError('Unclaimed indices after staged bodies')
    unchanged(original, rebuilt, original.vertices, rebuilt.vertices, original.nv * VERTEX_DTYPE.itemsize)
    unchanged(original, rebuilt, original.indices, rebuilt.indices, original.ni * 4)
    unchanged(original, rebuilt, original.atlas, rebuilt.atlas, len(original.data) - original.atlas)
    if extra:
        if rebuilt.data[len(header):rebuilt.vertices] != contacts:
            raise ValueError('Contact part does not match the original body')
        return None
    struct.pack_into('<I', header, 16, count + len(owners))
    return header + contacts


def preserve_contacts(original, rebuilt, output, owners):
    """Pair two local exports. A verified current scene is a no-op.

    Pass all runtime owners changed by the body adapters between the two
    exports. The private rebuilt file may be replaced in place.
    """
    original, rebuilt, output = map(Path, (original, rebuilt, output))
    owners = tuple(owners)
    if (not owners or any(type(i) is not int or not 0 <= i < 16 for i in owners)
            or len(set(owners)) != len(owners)):
        raise ValueError('Expected distinct model owners in 0..15')
    if original.resolve() == output.resolve() or (output.exists() and output.samefile(original)):
        raise ValueError('The original scene must be preserved')
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / 'candidate.scrm'
        with original.open('rb') as a, rebuilt.open('rb') as b:
            with mmap(a.fileno(), 0, access=ACCESS_READ) as old, mmap(b.fileno(), 0, access=ACCESS_READ) as new:
                scene = Scene(new)
                header = contact_header(Scene(old), scene, owners)
                if header is None:
                    return False
                with stage.open('wb') as dest:
                    dest.write(header)
                    b.seek(scene.vertices)
                    shutil.copyfileobj(b, dest, length=1024 * 1024)
        stage.replace(output)
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original', type=Path)
    parser.add_argument('rebuilt', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--owners', type=int, nargs='+', required=True)
    args = parser.parse_args()
    changed = preserve_contacts(args.original, args.rebuilt, args.output, args.owners)
    print('Preserved original car contacts' if changed else 'Already current, no write')
