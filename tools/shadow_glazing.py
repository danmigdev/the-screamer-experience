"""Restore the verified Shadow's legacy glazing without rebuilding its body.

The caller must first verify repair_shadow.is_shadow. The windows are read from the
user's own model of the car (model_windows: its reflection faces and their texture
sizes, repair_shadow.source_windows); this module holds no coordinates or sizes of
the original, and atlas addresses deliberately play no part.
"""

from collections import namedtuple
import struct

import numpy as np

GLASS = np.uint32(0x8000)
INNER_SKIN_COLOR = 0xFF1C1A1A
MATTE = 0xE0000000
MAX_OFFSET = .0042
POSITION_EPS = .00003
# .MLB material table (format): 16-byte entries (type, record offset, max u, max v); type 160 is the reflection
# material (the fake environment texture of the car windows), which tools/export_track.py turns into glass.
MAT_REFLECTION = 160
UNITS_PER_METRE = 256.0

# The windows of the car's model: PATCHES, an (N, 3, 3) array of triangles in metres (each reflection face as a fan in
# its own vertex order, in the model's face order), and SIZES, the packed texture sizes (max u | max v << 16) of their
# materials.
Windows = namedtuple('Windows', 'patches sizes')
_SAMPLES = np.array([[1,0,0],[0,1,0],[0,0,1],[.5,.5,0],[0,.5,.5],
                     [.5,0,.5],[1/3,1/3,1/3]], dtype=np.float64)


def model_windows(model, mlb):
    """The windows of a parsed car model (tools/scr3d.py) with the material table MLB of its track: the faces of the
    body blocks (the blocks at the origin, as tools/export_track.py exports them) whose material is a reflection
    material."""
    patches, sizes = [], set()
    for block in (model.lods[0] if model.lods else []):
        if tuple(block.position) != (0, 0, 0):
            continue
        for face in block.faces:
            if face.material + 16 > len(mlb):
                continue
            kind, _, width, height = struct.unpack_from('<4i', mlb, face.material)
            if kind != MAT_REFLECTION:
                continue
            points = [block.vertices[i] for i in face.indices]
            patches += [(points[0], points[k], points[k + 1]) for k in range(1, len(points) - 1)]
            sizes.add((width & 0xFFFF) | ((height & 0xFFFF) << 16))
    return Windows(np.array(patches, dtype=np.float64).reshape(-1, 3, 3) / UNITS_PER_METRE, tuple(sorted(sizes)))


def _normals(points):
    n = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    length = np.linalg.norm(n, axis=1)
    return n / np.maximum(length[:, None], 1e-20), length


def _projection(samples, points):
    """Barycentrics, signed plane distances, and affine UV derivatives."""
    e1, e2 = points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]
    normals, area2 = _normals(points)
    gram = np.stack((np.stack(((e1*e1).sum(1), (e1*e2).sum(1)), 1),
                     np.stack(((e1*e2).sum(1), (e2*e2).sum(1)), 1)), 1)
    good = area2 > 1e-10
    inverse = np.zeros_like(gram)
    inverse[good] = np.linalg.inv(gram[good])
    gradient = inverse @ np.stack((e1, e2), 1)
    delta = samples[:, None, :] - points[None, :, 0]
    ab = np.einsum('mij,smj->smi', gradient, delta)
    bary = np.concatenate((1-ab.sum(2, keepdims=True), ab), 2)
    distance = np.einsum('smj,mj->sm', delta, normals)
    return bary, distance, gradient, normals, good


def _on_windows(points, tolerance, patches):
    if not len(patches):
        return np.zeros(len(points), bool), np.zeros((len(points), 3))
    samples = np.einsum('sv,nvd->nsd', _SAMPLES, points)
    bary, distance, gradient, normals, good = _projection(samples.reshape(-1, 3), patches)
    # Convert the positional tolerance to a separate bound for each barycentric.
    full_gradient = np.concatenate((-gradient.sum(1, keepdims=True), gradient), 1)
    allowance = tolerance * np.linalg.norm(full_gradient, axis=2) + 1e-6
    covered = good & (np.abs(distance) <= tolerance) & (bary >= -allowance).all(2)
    valid = covered.any(1).reshape(len(points), len(_SAMPLES)).all(1)
    centre_hits = covered.reshape(len(points), len(_SAMPLES), -1)[:, -1]
    reference = centre_hits.argmax(1)
    return valid, normals[reference]


def _covered(points, uv, reference, reference_uv, facing=None, inward=True, allow_unmapped=False):
    """Require position AND original affine UV agreement over the pane union.

    Tangential displacement from averaged solidification normals is allowed, but
    only up to the physical backing thickness, never a fixed arbitrary UV radius.
    """
    if not len(reference):
        return np.zeros(len(_SAMPLES), dtype=bool)
    samples = _SAMPLES @ points
    sample_uv = _SAMPLES @ uv
    bary, distance, gradient, normals, good = _projection(samples, reference)
    full_gradient = np.concatenate((-gradient.sum(1, keepdims=True), gradient), 1)
    allowance = MAX_OFFSET * np.linalg.norm(full_gradient, axis=2) + 1e-6
    geometry = good & (bary >= -allowance).all(2)
    geometry &= (distance >= -MAX_OFFSET-POSITION_EPS)
    geometry &= distance <= (POSITION_EPS if inward else MAX_OFFSET+POSITION_EPS)
    if facing is not None:
        geometry &= normals @ facing < -.90
    predicted_uv = np.einsum('smv,mvd->smd', bary, reference_uv)
    uv_delta = np.stack((reference_uv[:, 1]-reference_uv[:, 0],
                         reference_uv[:, 2]-reference_uv[:, 0]), 2)
    jacobian = uv_delta @ gradient
    uv_allowance = MAX_OFFSET * np.linalg.norm(jacobian, axis=2) + .002
    compatible = (np.abs(predicted_uv-sample_uv[:, None, :]) <= uv_allowance).all(2)
    # Mapping UV back to the original plane additionally bounds the full 3D shift.
    det = np.linalg.det(uv_delta)
    nonsingular = np.abs(det) > 1e-8
    inv = np.zeros_like(uv_delta)
    inv[nonsingular] = np.linalg.inv(uv_delta[nonsingular])
    mapped = np.einsum('mij,smj->smi', inv, sample_uv[:, None]-reference_uv[None, :, 0])
    mapped_bary = np.concatenate((1-mapped.sum(2, keepdims=True), mapped), 2)
    mapped_point = np.einsum('smv,mvd->smd', mapped_bary, reference)
    full_shift = np.linalg.norm(mapped_point-samples[:, None], axis=2)
    compatible &= nonsingular & (full_shift <= MAX_OFFSET+POSITION_EPS)
    compatible &= (mapped_bary >= -1e-4).all(2)
    if allow_unmapped:
        # Explicit flat glass can have no UV chart. Only strict projected coverage
        # deduplicates it; this exception is never used to delete opaque skin.
        compatible |= ~nonsingular & (bary >= -1e-5).all(2)
    return (geometry & compatible).any(1)


def restore_glazing(triangles, windows):
    """Return (corrected triangles, report), modifying only verified window faces.

    WINDOWS (Windows, from the user's model of the car: model_windows) are the
    reference: a face is a window when it lies on them, and a legacy window face
    (no glass flag yet) also carries one of their texture sizes.
    Supports scrm_io and cockpit3d vertex field spellings. Raises ValueError for
    malformed data, ambiguous reflection materials, or partial backing matches.
    Input buffers are never modified. The caller verifies the Shadow identity.
    """
    triangles = np.asarray(triangles)
    names = triangles.dtype.names or ()
    normal = 'normal' if 'normal' in names else 'n'
    base = 'tex_base' if 'tex_base' in names else 'tb'
    size = 'tex_size' if 'tex_size' in names else 'ts'
    required = ('pos', normal, 'uv', 'color', 'pattern', base, size)
    if triangles.ndim != 2 or triangles.shape[1] != 3 or not all(k in names for k in required):
        raise ValueError('Expected structured (N,3) Shadow triangles')
    if not all(np.isfinite(triangles[k]).all() for k in ('pos', normal, 'uv')):
        raise ValueError('Non-finite Shadow vertex data')
    if any(np.any(triangles[k] != triangles[k][:, :1]) for k in ('pattern', base, size)):
        raise ValueError('Mixed material within a triangle')
    out = triangles.copy()
    points = out['pos'].astype(np.float64)
    normals, area2 = _normals(points)
    patterns, colors = out['pattern'][:, 0], out['color'][:, 0]
    flagged = (patterns & GLASS) != 0
    tint = (colors & 0xFFFFFF) != 0
    patches = np.asarray(windows.patches, dtype=np.float64).reshape(-1, 3, 3)
    material = ((patterns & 255) == 5) & np.isin(out[size][:, 0], list(windows.sizes)) & tint
    potential = np.flatnonzero(material | flagged)
    valid = np.zeros(len(out), bool)
    reference_normals = np.zeros((len(out), 3))
    if len(potential):
        valid[potential], reference_normals[potential] = _on_windows(points[potential], MAX_OFFSET+POSITION_EPS,
                                                                     patches)
    valid &= area2 > 1e-10
    legacy = material & valid
    keys = set(zip(out[base][legacy, 0].tolist(), out[size][legacy, 0].tolist()))
    if len(keys) > 1:
        raise ValueError('Ambiguous Shadow reflection texture: multiple window tiles')
    if np.any(flagged & ~valid):
        raise ValueError('Glass-tagged face lies outside the verified Shadow windows')
    selected = np.flatnonzero(legacy | flagged)
    drop = np.zeros(len(out), bool)
    reversed_count = 0
    # Orient an isolated reversed pane outward; then remove matching opposite shells.
    for face in selected:
        if normals[face] @ reference_normals[face] < 0:
            out[face] = out[face, ::-1].copy()
            out[normal][face] *= -1
            points[face] = out['pos'][face]
            normals[face] *= -1
            reversed_count += 1
    # Exterior surfaces precede their inward-offset copies regardless of input order.
    order = sorted(selected.tolist(), key=lambda i: -float(points[i].mean(0) @ reference_normals[i]))
    kept = []
    for face in order:
        aligned = [i for i in kept if normals[i] @ normals[face] > .99]
        if aligned and _covered(points[face], out['uv'][face], points[aligned], out['uv'][aligned],
                                allow_unmapped=bool(flagged[face])).all():
            drop[face] = True
        else:
            kept.append(face)
    exterior = np.array(sorted(kept), dtype=int)
    backing_candidates = np.flatnonzero(((patterns == MATTE) | (patterns == 0)) &
                                       (colors == INNER_SKIN_COLOR) & ~flagged & (area2 > 1e-10))
    removed_backings = []
    ambiguous = []
    for face in backing_candidates:
        aligned = exterior[normals[exterior] @ normals[face] < -.90]
        if not len(aligned):
            continue
        # Broad bounds avoid projecting wheelhouses against the cabin.
        p = points[face]
        near = ((points[aligned].max(1) >= p.min(0)-MAX_OFFSET).all(1) &
                (points[aligned].min(1) <= p.max(0)+MAX_OFFSET).all(1))
        aligned = aligned[near]
        if not len(aligned):
            continue
        match = _covered(p, out['uv'][face], points[aligned], out['uv'][aligned], normals[face])
        if match.all():
            drop[face] = True
            removed_backings.append(int(face))
        elif match.any():
            ambiguous.append(int(face))
    if ambiguous:
        raise ValueError('Ambiguous partial window backing faces: %s' % ambiguous[:20])
    out['pattern'][exterior] |= GLASS
    report = dict(input_triangles=len(out), output_triangles=int((~drop).sum()),
                  legacy_window_triangles=int((legacy & ~flagged).sum()),
                  glass_triangles=len(exterior), removed_backings=len(removed_backings),
                  removed_duplicate_glass=int(drop[selected].sum()), reversed_panes=reversed_count,
                  texture_keys=[list(k) for k in sorted(keys)],
                  window_faces=exterior.tolist(), backing_faces=removed_backings,
                  removed_faces=np.flatnonzero(drop).tolist())
    return out[~drop], report
