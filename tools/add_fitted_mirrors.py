"""Fit two breakaway exterior mirrors to one verified, rebuilt SCRM body."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import car_body
import cockpit3d as c3
import fitted_mirrors
import repair_shadow
from scrm_io import VERTEX_DTYPE
from shadow_mirrors import mesh_vertices


# The private body-only stage and the contact-preserving stage are distinct.
REVISIONS = {-1.: -2., -9.: -10.}


def reference(extract, track, member):
    if member not in fitted_mirrors.STYLES:
        raise ValueError('Unknown mirror style')
    if member == 'AUTO03.3DX':
        import repair_rising_sun
        return repair_rising_sun.reference(extract, track)
    if member == 'AUTO06.3DX':
        import repair_bullet
        return repair_bullet.reference(extract, track)
    return car_body.reference(extract, track, member)


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def cockpit_eye(data, owner, member):
    if len(data) < 28 or data[:4] != b'SCKP':
        raise ValueError('Missing cockpit metadata')
    version, models, count, nv, ni, rows = struct.unpack_from('<6I', data, 4)
    start = 28 + models * 256
    expected = start + count * 96 + nv * 48 + ni * 4 + rows * 1024
    if (version not in (1, 2) or not 0 <= owner < models <= 64 or not 1 <= count <= 4096
            or min(nv, ni) < 3 or ni % 3 or len(data) != expected):
        raise ValueError('Missing or incomplete cockpit model')
    prefix = Path(member).stem.lower().encode() + b'_'
    parts = struct.iter_unpack('<32s4I48x', data[start:start + count * 96])
    selected = [(name, first, size) for name, model, _, first, size in parts if model == owner and size]
    if not selected or any(not name.startswith(prefix) or first + size > ni or size % 3
                           for name, first, size in selected):
        raise ValueError('No matching cockpit geometry')
    eye = np.array(struct.unpack_from('<3f', data, 28 + owner * 256))
    if not np.isfinite(eye).all():
        raise ValueError('Non-finite cockpit eye')
    return eye


def check_accessories(faces):
    if (not len(faces) or not np.all((faces['pattern'] >> 29) == 6)
            or not np.isfinite(faces['pos']).all()
            or not np.allclose(np.linalg.norm(faces['normal'], axis=2), 1., atol=1e-6)):
        raise ValueError('Invalid mirror accessory vertices')
    car_body.closed(faces)
    directions = car_body.normals(faces)
    if np.any(np.sum(directions * faces['normal'].mean(1), axis=1) <= 0):
        raise ValueError('Reversed mirror face')
    glass = faces[(faces['pattern'][:, 0] & 255) == c3.PATTERN_MIRROR]
    if set(np.sign(glass['pos'][:, :, 0].mean(1))) != {-1, 1}:
        raise ValueError('Expected two exterior reflectors')


def add_mirrors(source, destination, cockpit, *, member, pivots, windows, sidecars=True):
    """Keep the original contact range intact and append only accessory vertices."""
    source, destination = Path(source), Path(destination)
    if member not in fitted_mirrors.STYLES:
        raise ValueError('Unknown mirror style')
    if source.resolve() == destination.resolve():
        raise ValueError('Use a separate candidate path')
    raw = source.read_bytes()
    before = hashlib.sha256(raw).hexdigest()
    if len(raw) < 60:
        raise ValueError('Truncated SCRM')
    magic, version, nv, ni, count, width, height, _ = repair_shadow.HEADER.unpack_from(raw)
    first = 60 + count * car_body.PART.size
    second = first + nv * VERTEX_DTYPE.itemsize
    tail = second + ni * 4
    if (magic != b'SCRM' or version != 5 or width != 256 or not height
            or tail + width * height * 4 > len(raw)):
        raise ValueError('Expected complete SCRM v5 and atlas')
    parts = list(car_body.PART.iter_unpack(raw[60:first]))
    target = car_body.identify(parts, member, pivots)
    body = list(parts[target])
    start, count, _, owner = body[1:5]
    if count < 3 or count % 3 or start + count > ni:
        raise ValueError('Invalid body range')
    vertices = np.frombuffer(raw, VERTEX_DTYPE, nv, first)
    indices = np.frombuffer(raw, '<u4', ni, second)
    ids = indices[start:start + count]
    if ids.max() >= nv:
        raise ValueError('Invalid body index')
    faces = vertices[ids].reshape(-1, 3)
    car_body.check_glass(faces, windows)
    contacts = [p for p in parts if p[3:5] == (6, owner)]
    if len(contacts) != int(body[8] in (-9., -10.)):
        raise ValueError('Unexpected or missing legacy contact range')
    if contacts:
        p = contacts[0]
        if (p[8] != -9. or p[5:8] != (0., 0., 0.) or not p[2] or p[2] % 3
                or p[1] + p[2] > start or indices[p[1]:p[1] + p[2]].max() >= nv):
            raise ValueError('Invalid legacy contact range')
    if body[8] in REVISIONS.values():
        check_accessories(faces[(faces['pattern'][:, 0] >> 29) == 6])
        return dict(status='already-present', source_sha256=before)
    if body[8] not in REVISIONS:
        raise ValueError('Unsupported body revision')

    hd = [(source.with_name(source.stem + suffix), destination.with_name(destination.stem + suffix))
          for suffix in ('_hd.bin', '_hd.png')] if sidecars else []
    if hd and hd[0][0].exists() != hd[1][0].exists():
        raise ValueError('Incomplete HD pair')
    report_path = destination.with_suffix('.mirrors.json')
    if destination.exists() or (sidecars and (report_path.exists() or any(p.exists() for _, p in hd))):
        raise FileExistsError('Refusing to overwrite an existing candidate')
    inputs = {p: digest(p) for p in [Path(cockpit)] + [p for p, _ in hd if p.exists()]}
    eye = cockpit_eye(Path(cockpit).read_bytes(), owner, member)
    car = c3.Car(c3.read_scrm(source), owner, pivots)
    if np.any(eye <= car.T.min((0, 1))) or np.any(eye >= car.T.max((0, 1))):
        raise ValueError('Eye outside the selected body')
    mesh, report = fitted_mirrors.build_exterior_mirrors(c3, car, eye)
    extra, extra_ids = mesh_vertices(mesh, VERTEX_DTYPE)
    check_accessories(extra[extra_ids].reshape(-1, 3))
    original = faces[(faces['pattern'] & 255) == c3.PATTERN_ATLAS]
    paint = extra[(extra['pattern'] & 255) == c3.PATTERN_ATLAS]
    keys = set(zip(original['tex_base'], original['tex_size']))
    if not len(paint) or not set(zip(paint['tex_base'], paint['tex_size'])) <= keys:
        raise ValueError('Exterior mirror uses an unknown paint tile')
    combined = np.r_[ids, extra_ids + nv].astype('<u4')
    header = bytearray(raw[:first])
    struct.pack_into('<2I', header, 8, nv + len(extra), ni + len(combined))
    body[1:3] = ni, len(combined)
    body[8] = REVISIONS[body[8]]
    car_body.PART.pack_into(header, 60 + target * car_body.PART.size, *body)
    low, high = faces['pos'].min((0, 1)), faces['pos'].max((0, 1))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        candidate = Path(temp) / destination.name
        data = memoryview(raw)
        with candidate.open('wb') as out:
            out.write(header)
            out.write(data[first:second])
            extra.tofile(out)
            out.write(data[second:tail])
            combined.tofile(out)
            out.write(data[tail:])
        report.update(status='created', member=member, slot=owner, repair_revision=body[8],
                      source_sha256=before, output_sha256=digest(candidate),
                      body_bounds_before=[low.tolist(), high.tolist()],
                      body_bounds_after=[np.minimum(low, extra['pos'].min(0)).tolist(),
                                         np.maximum(high, extra['pos'].max(0)).tolist()])
        staged = []
        for original, output in hd:
            if original in inputs:
                copy = Path(temp) / output.name
                shutil.copyfile(original, copy)
                if digest(copy) != inputs[original]:
                    raise OSError('HD copy verification failed')
                staged.append((copy, output))
        if sidecars:
            meta = Path(temp) / report_path.name
            meta.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
            staged.append((meta, report_path))
        staged.append((candidate, destination))
        if digest(source) != before or any(digest(p) != value for p, value in inputs.items()):
            raise RuntimeError('Source changed during mirror fitting')
        if any(output.exists() for _, output in staged):
            raise FileExistsError('Candidate appeared during mirror fitting')
        repair_shadow.install_files(staged)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--cockpit', required=True, type=Path)
    parser.add_argument('--extract', required=True, type=Path)
    parser.add_argument('--track', required=True)
    parser.add_argument('--member', type=str.upper, choices=fitted_mirrors.STYLES, required=True)
    args = parser.parse_args()
    pivots, windows = reference(args.extract, args.track, args.member)
    result = add_mirrors(args.source, args.out, args.cockpit, member=args.member, pivots=pivots, windows=windows)
    print(result['status'])


if __name__ == '__main__':
    main()
