"""Reconstruct the Shadow (AUTO00) in locally exported Screamer SCRM files.

Replace transparent body cutouts and eccentric wheel sprites with physical
wheelhouses, panel/glazing thickness, polygonal window trim and concentric wheels.
The original exterior artwork and proportions are retained: the texture atlas (the
bonnet's painted artwork included), racing lines and trailing data are written as
read, and the repair changes geometry only, so HD sidecars made from the atlas stay
valid; it does not touch them.
The car is identified by its own model in the user's extraction (is_shadow: its
wheels at the pivots of the member AUTO00.3DX of the track's graphics archive),
never by its name alone, which other games' exports reuse; its windows are that
model's reflection faces (source_windows), and its bonnet panels are found over
its own front wheels (front_treads).
"""

import argparse
import hashlib
from pathlib import Path
import shutil
import struct
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scr3d
from scrm_io import VERTEX_DTYPE

HEADER = struct.Struct("<4s7I")
PART = struct.Struct("<32s4I4f")
LEGACY_REVISION = -5.0  # Last fixed-centre repair, including the bonnet and glazing.
SWEEP_REVISION = -7.0  # Moving wheelhouses before the raised front wings.
WING_REVISION = -11.0  # The raised wings before the rounded tyres and arch lip.
ROUND_REVISION = -13.0  # Circular openings with a straight leading return.
REVISION = -15.0  # Blended return and paint up to the circular lip.
MIRROR_REVISION = REVISION - 1.
CURRENT_REVISIONS = (REVISION, MIRROR_REVISION)
CONTACT_KIND = 6  # Indexed positions for the rigid footprint only. Never drawn.
LINER_COLOR = 0xFF211F1D
INNER_SKIN_COLOR = 0xFF1C1A1A


def weld_positions(positions):
    """Close sub-centimetre seams between the nose, cabin and tail, preserving UV splits."""
    points, inverse = np.unique(positions, return_inverse=True, axis=0)
    tolerance = 2.1 / 256.0
    parent = np.arange(len(points))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # np.unique sorts by X first, so test distance only against nearby points.
    stops = np.searchsorted(points[:, 0], points[:, 0] + tolerance, side="right")
    for i, stop in enumerate(stops):
        nearby = points[i + 1:stop] - points[i]
        for j in np.flatnonzero(np.sum(nearby * nearby, axis=1) <= tolerance * tolerance):
            parent[root(i + 1 + j)] = root(i)
    island = np.array([root(i) for i in range(len(points))])
    sizes = np.bincount(island, minlength=len(points))
    sums = np.column_stack([np.bincount(island, weights=axis, minlength=len(points)) for axis in points.T])
    return (sums[island[inverse]] / sizes[island[inverse], None]).astype(np.float32)


def flat_faces(faces, color):
    n = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    length = np.linalg.norm(n, axis=1)
    keep = length > 1e-9
    v = np.zeros((int(keep.sum()), 3), dtype=VERTEX_DTYPE)
    v["pos"] = faces[keep]
    v["normal"] = (n[keep] / length[keep, None])[:, None, :]
    v["color"] = color
    return v.ravel()


def closed_tyre(xmin, xmax, radius, rim_hole=0.0, *, disc_inset=None, segments=64):
    """Round the shoulders around an open rim or behind a spinning hub picture."""
    if not (xmax > xmin and radius > 0 and 0 <= rim_hole < 1 and segments >= 3):
        raise ValueError('Invalid tyre dimensions')
    if disc_inset is not None and (rim_hole or not 0 < disc_inset < .5 * (xmax - xmin)):
        raise ValueError('Invalid wheel picture inset')
    angle = np.arange(segments) * (2.0 * np.pi / segments)
    yz = radius * np.column_stack((np.cos(angle), np.sin(angle)))

    def ring(x, scale=1.0):
        return np.column_stack((np.full(len(angle), x), scale * yz))

    def next_point(points):
        return np.roll(points, -1, axis=0)

    def strip(a, b):
        return np.concatenate((np.stack((a, next_point(b), b), axis=1),
                               np.stack((a, next_point(a), next_point(b)), axis=1)))

    def cap(points):
        if rim_hole > 0:
            return strip(points, ring(points[0, 0], rim_hole))
        centre = np.repeat([[points[0, 0], 0.0, 0.0]], len(points), axis=0)
        return np.stack((centre, points, next_point(points)), axis=1)

    # Keep the axial limits used by MeasureTreads. A quarter-round
    # joins each flat sidewall to the rolling band.
    inset = min(.002, .05 * (xmax - xmin)) if disc_inset is None else 0.
    lo, hi = xmin + inset, xmax - inset
    bend = min(.12 * (hi - lo), .11 * radius, .5 * radius * (1. - rim_hole))

    def shoulder(x, direction):
        return [ring(x + direction * bend * (1. - np.cos(a)),
                     1. - bend / radius * (1. - np.sin(a)))
                for a in np.linspace(0., np.pi / 2., 7)]

    left = shoulder(lo, 1.)
    right = shoulder(hi, -1.)
    profile = left + right[::-1]
    faces = [strip(a, b) for a, b in zip(profile, profile[1:])]
    outer = flat_faces(np.concatenate(faces), 0xFF282626)

    # Analytic normals keep the tangent and rubber tone continuous at
    # the seams even when two strips do not share vertex indices.
    p = outer['pos'].astype(np.float64)
    x = p[:, 0]
    radial = np.linalg.norm(p[:, 1:], axis=1)
    n = outer['normal']
    n[:, 0] = (x - np.clip(x, lo + bend, hi - bend)) / bend
    n[:, 1:] = p[:, 1:] * ((radial - radius + bend) / (bend * radial))[:, None]
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    gain = np.rint(18 * (1. - np.abs(n[:, 0]))).astype(np.uint32)
    outer['color'] = np.uint32(0xFF161414) + gain * np.uint32(0x010101)

    # The original spinning picture sits in front of a recessed rubber
    # disc. Roll the rubber back in below the shoulder so its flat face
    # never fights the artwork for depth. Keep the full axial span.
    if disc_inset is not None:
        seat = 1. - 2. * bend / radius
        inner, outer_disc = ring(lo + disc_inset, seat), ring(hi - disc_inset, seat)
        sides = [cap(inner)[:, ::-1], strip(inner, left[0]), strip(right[0], outer_disc), cap(outer_disc)]
    else:
        sides = [cap(left[0])[:, ::-1], cap(right[0])]
    if rim_hole > 0:
        sides.append(strip(ring(hi, rim_hole), ring(lo, rim_hole)))
    return np.concatenate((outer, flat_faces(np.concatenate(sides), 0xFF161414)))


def shadow_hubs(parts, owner):
    return [part for part in parts if part[3] == 3 and part[4] == owner and part[2]]


def source_pivots(extract, track):
    """The wheel pivots (scr3d.wheel_pivots) of the Shadow's own model in the user's extraction: the member AUTO00.3DX
    of the Screamer 1 track's graphics archive (the folder <track>H), which tools/export_track.py exports as the car
    body auto00. A missing or unreadable member fails loudly: without it the car cannot be identified."""
    path = Path(extract) / (track + 'H') / 'AUTO00.3DX'
    return scr3d.wheel_pivots(scr3d.parse_object(path.read_bytes()))


def source_windows(extract, track):
    """The windows (shadow_glazing.Windows) of the Shadow's own model in the user's extraction: the reflection faces of
    the member AUTO00.3DX, by the material table <track>.MLB of the same graphics archive (shadow_glazing.model_windows).
    A missing or unreadable member fails loudly."""
    from shadow_glazing import model_windows
    folder = Path(extract) / (track + 'H')
    return model_windows(scr3d.parse_object((folder / 'AUTO00.3DX').read_bytes()),
                         (folder / (track + '.MLB')).read_bytes())


def front_treads(parts, vertices, indices, owner):
    """{side: (x, z)}: the tread centres of the car's front tyres (the tyre parts, kind 2, ahead of the centre: z < 0),
    side -1 or 1 by the sign of x: the part's position plus the middle of its own tyre across the car. The bonnet panels
    are found over them (shadow_bonnet.bonnet_reference)."""
    treads = {}
    for part in parts:
        if part[3] != 2 or part[4] != owner or not part[2] or part[7] >= 0:
            continue
        x = vertices[indices[part[1]:part[1] + part[2]]]['pos'][:, 0].astype(np.float64)
        centre = part[5] + (x.min() + x.max()) * .5
        if centre:
            treads[1 if centre > 0 else -1] = (float(centre), float(part[7]))
    return treads


def _corner(point):
    return point[0] > 0, point[1], point[2]


def is_shadow(parts, body, pivots):
    """Whether the exported car BODY (the part auto00, kind 1) is the Shadow. The name is not enough: Rally exports also
    name their first car auto00. The car is the Shadow when its four hub discs sit at PIVOTS, the wheel pivots of the
    Shadow's model read from the user's files (source_pivots), in the model's 1/256-metre units. No pivots: not the
    Shadow."""
    if not pivots or len(pivots) != 4:
        return False
    hubs = sorted((tuple(round(v * 256) for v in part[5:8]) for part in shadow_hubs(parts, body[4])), key=_corner)
    reference = sorted(pivots.values(), key=_corner)
    if sorted(hubs) == sorted(reference):
        return True
    # Reconstructed wheels steer about their actual tread centres, outboard of the original sprite pivots. The repair's
    # own revision on the body, the side, the height and the axle position of every wheel still identify this car.
    return (body[8] <= -2.0 and len(hubs) == 4 and [_corner(h) for h in hubs] == [_corner(p) for p in reference]
            and all(abs(h[0]) > abs(p[0]) for h, p in zip(hubs, reference)))


def normalise_reconstructed_normals(triangles):
    """Repair missing fresh-shell normals from winding before strict surface validation."""
    result = triangles.copy()
    lengths = np.linalg.norm(result['normal'], axis=2)
    if not np.isfinite(lengths).all() or not np.isfinite(result['pos']).all():
        raise ValueError('Non-finite reconstructed geometry or normal')
    missing = lengths < 1e-8
    if missing.any():
        points = result['pos'].astype(float)
        normals = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
        areas = np.linalg.norm(normals, axis=1)
        if np.any((areas < 1e-12) & missing.any(axis=1)):
            raise ValueError('Cannot derive a normal from a degenerate reconstructed face')
        normals /= np.maximum(areas, 1e-12)[:, None]
        result['normal'][missing] = np.broadcast_to(normals[:, None, :], result['normal'].shape)[missing]
        lengths = np.linalg.norm(result['normal'], axis=2)
    result['normal'] /= lengths[:, :, None]
    return result


def close_shadow(parts, target, vertices, indices, atlas=None, *, windows):
    """WINDOWS: the windows of the Shadow's model in the user's files (source_windows)."""
    body = parts[target]
    owner = body[4]
    raw = indices[body[1]:body[1] + body[2]].reshape(-1, 3)
    from shadow_glazing import restore_glazing
    treads = front_treads(parts, vertices, indices, owner)
    if body[8] in (-2.0, -4.0):
        # Already cut panels cannot reproduce the original fender boundaries.
        # Keep the older glass/paint upgrade, identifying its fixed-centre wells.
        from shadow_bonnet import restore_bonnet_paint
        surface, _ = restore_glazing(vertices[raw].copy(), windows)
        if body[8] == -2.0:
            surface = restore_bonnet_paint(surface, atlas, treads)
        painted = surface.ravel()
        body[1:3] = [len(indices), len(painted)]
        body[8] = LEGACY_REVISION
        return [painted], [np.arange(len(painted), dtype='<u4') + len(vertices)]
    # The night track stores projected headlight cones in the nose block.
    # The engine renders headlights separately. Keep the physical body here.
    bounds = np.abs(vertices["pos"][raw])
    raw = raw[(bounds[:, :, 0].max(axis=1) < 2.0) & (bounds[:, :, 2].max(axis=1) < 3.25)]
    used, faces = np.unique(raw, return_inverse=True)
    faces = faces.reshape(-1, 3)
    shell = vertices[used].copy()
    shell["pos"] = weld_positions(shell["pos"])
    from shadow_mesh import alpha_to_geometry, clean_triangles, round_hub
    wheel_parts = shadow_hubs(parts, owner)
    triangles = shell[faces]
    # Revision 1 added flat backing panels. Reconstruct from the retained exterior instead.
    old_backing = np.isin(triangles['color'][:, 0], [LINER_COLOR, INNER_SKIN_COLOR])
    old_backing &= (triangles['pattern'][:, 0] & 255) == 0
    triangles = triangles[~old_backing].copy()
    # Welding can collapse an original pane. Remove zero-area faces before the strict glazing guard.
    p = triangles['pos']
    area2 = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
    triangles = triangles[area2 >= 1e-9]
    triangles, _ = restore_glazing(triangles, windows)
    cutout = (triangles['pattern'][:, 0] & 255) == 6
    fenders = set(int(t['tex_base'][0]) for t in triangles[cutout] if t['pos'][:, 1].min() < .30)
    outer = []
    for triangle in clean_triangles(triangles):
        if (triangle['pattern'][0] & 255) != 6:
            outer.append(triangle)
        elif int(triangle['tex_base'][0]) in fenders:
            # Fender openings are cut below. HD coverage alpha is not paint reflectivity.
            triangle['pattern'] = (triangle['pattern'] & ~np.uint32(255)) | 5 | 0x4000
            triangle['color'] = 0xFFFFFFFF
            outer.append(triangle)
        else:
            outer.extend(alpha_to_geometry(triangle, atlas))
    triangles = clean_triangles(outer)
    widths, centres = {}, {}
    for part in parts:
        if part[3] == 2 and part[4] == owner and part[2]:
            x = vertices[indices[part[1]:part[1] + part[2]]]['pos'][:, 0]
            key = part[5] > 0, part[7] > 0
            widths[key] = float(np.ptp(x) * .5) + .01
            centres[key] = float((x.min() + x.max()) * .5)
    # Keep every rigid contact position used by BuildCollision and PhysicsTrace.
    # Both cuts start from the same uncut panels and the original tread centres.
    inputs = triangles, wheel_parts, widths, centres, atlas, treads
    contacts = cut_wheelhouses(*inputs, moving=False)
    reconstructed = cut_wheelhouses(*inputs, moving=True)
    nv, ni = len(vertices), len(indices)
    new_vertices, new_indices = [], []

    def append(part, mesh_vertices, mesh_indices):
        nonlocal nv, ni
        new_vertices.append(mesh_vertices)
        new_indices.append(np.asarray(mesh_indices + nv, dtype="<u4").ravel())
        part[1:3] = [ni, mesh_indices.size]
        nv += len(mesh_vertices)
        ni += mesh_indices.size

    append(body, reconstructed, np.arange(len(reconstructed), dtype=np.uint32))
    body[8] = REVISION

    # Share positions across triangles. No paint, texture references or mirror
    # surfaces belong to the collision-only component.
    positions, local = np.unique(contacts['pos'], axis=0, return_inverse=True)
    points = np.zeros(len(positions), dtype=VERTEX_DTYPE)
    points['pos'] = positions
    points['normal'] = (0., 1., 0.)
    parts.append(contact_part(owner))
    append(parts[-1], points, local)

    axle_centres = {}
    for part in parts:
        if part[3] != 2 or part[4] != owner or not part[2]:
            continue
        axle = vertices[indices[part[1]:part[1] + part[2]]]["pos"][:, 0]
        centre = float((axle.min() + axle.max()) * .5)
        axle_centres[part[5] > 0, part[7] > 0] = centre
        tyre = closed_tyre(float(axle.min()), float(axle.max()), part[8], rim_hole=.78)
        tyre['pos'][:, 0] -= centre
        part[5] += centre
        append(part, tyre, np.arange(len(tyre), dtype=np.uint32))

    for part in wheel_parts:
        original = indices[part[1]:part[1] + part[2]]
        source = vertices[np.unique(original)]
        hub = round_hub(source, part[5:8], part[8], atlas)
        centre = axle_centres.get((part[5] > 0, part[7] > 0), 0.0)
        hub['pos'][:, 0] -= centre
        part[5] += centre
        append(part, hub, np.arange(len(hub), dtype=np.uint32))
    return new_vertices, new_indices


def contact_part(owner):
    return [b'body_contacts', 0, 0, CONTACT_KIND, owner, 0., 0., 0., REVISION]


def cut_wheelhouses(triangles, wheel_parts, widths, centres, atlas, treads, *, moving):
    from shadow_bonnet import fit_front_flanks, restore_bonnet_paint
    from shadow_mesh import (MATTE_TAG, conform_seams, form_front_arch, lift_front_wing, solidify,
                             wheel_clearance_profile, wheel_opening)
    liners = []
    floor_y = float(triangles['pos'][:, :, 1].min()) - .004
    wells = []
    for part in wheel_parts:
        key = part[5] > 0, part[7] > 0
        half_width = widths.get(key, .28)
        pivot = np.array(part[5:8])
        pivot[0] += centres.get(key, 0.)
        opening, profile = wheel_clearance_profile(part[8], half_width, part[7] < 0, part[6], floor_y,
                                                   axle=(pivot[0], pivot[2]) if moving else None)
        if moving and part[7] < 0:
            triangles = lift_front_wing(triangles, pivot, profile, part[8])
            triangles, profile = form_front_arch(triangles, pivot, profile, part[8], half_width)
        wells.append((pivot, opening, profile))
    for pivot, opening, profile in wells:
        triangles, liner = wheel_opening(triangles, pivot, opening, .68, LINER_COLOR, profile)
        liners.append(solidify(conform_seams(liner), .004, LINER_COLOR))
    points = triangles['pos']
    n = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    underside = (points[:, :, 1].mean(axis=1) < .7) & (n[:, 1] < -.5 * np.linalg.norm(n, axis=1))
    triangles['pattern'][underside] |= MATTE_TAG
    textured_underside = underside & ((triangles['pattern'][:, 0] & 255) == 5)
    triangles['pattern'][textured_underside] |= 0x4000
    triangles['color'][textured_underside] = 0xFFFFFFFF
    glass = (triangles['pattern'][:, 0] & 0x8000) != 0
    # The runtime glass pass is two-sided; an opaque/doubled backing blocks the cabin.
    glazing = triangles[glass].copy()
    body_panels = solidify(conform_seams(triangles[~glass]), .004, INNER_SKIN_COLOR,
                          smooth=False, inside_color=INNER_SKIN_COLOR)
    reconstructed = conform_seams(np.concatenate((body_panels, glazing, *liners)))
    reconstructed = normalise_reconstructed_normals(reconstructed)
    reconstructed = restore_bonnet_paint(reconstructed, atlas, treads)
    if moving:
        reconstructed = fit_front_flanks(reconstructed, atlas, treads)
    return reconstructed.ravel()


def cached_reconstruction(parts, target, vertices, indices, atlas, cache, *, windows):
    """Reuse identical car inputs within one batch; never key geometry by object id()."""
    owner = parts[target][4]
    selected = [target]
    fresh_cut = parts[target][8] not in (-2.0, -4.0)
    if fresh_cut:
        selected += [i for i, p in enumerate(parts) if p[4] == owner and p[3] in (2, 3) and p[2]]
    key = hashlib.sha256(struct.pack('<fI', REVISION, len(selected)))
    key.update(atlas)
    key.update(np.ascontiguousarray(windows.patches, dtype='<f8').tobytes())
    key.update(struct.pack('<I%dI' % len(windows.sizes), len(windows.sizes), *windows.sizes))
    # The bonnet panels are found over the front tyres, which a reused body keeps: key them too.
    key.update(repr(sorted(front_treads(parts, vertices, indices, owner).items())).encode())
    for i in selected:
        part = parts[i]
        key.update(PART.pack(part[0], 0, *part[2:]))
        used, local = np.unique(indices[part[1]:part[1] + part[2]], return_inverse=True)
        key.update(struct.pack('<I', len(used)))
        key.update(vertices[used].tobytes())
        key.update(local.astype('<u4').tobytes())
    key = key.digest()
    nv, ni = len(vertices), len(indices)
    if fresh_cut:
        selected.append(len(parts))  # Contact shell appended by close_shadow.
    if key in cache:
        more_v, relative_i, updates = cache[key]
        if fresh_cut:
            parts.append(contact_part(owner))
        for i, (start, count, offset) in zip(selected, updates):
            parts[i][1:3] = [ni + start, count]
            parts[i][5:9] = offset
        return more_v, [block + nv for block in relative_i]
    more_v, more_i = close_shadow(parts, target, vertices, indices, atlas, windows=windows)
    if more_v:
        updates = [(parts[i][1] - ni, parts[i][2], parts[i][5:9].copy()) for i in selected]
        for block in more_v:
            block.flags.writeable = False
        cache[key] = (more_v, [block - nv for block in more_i], updates)
    return more_v, more_i


def install_files(staged):
    """Replace a local asset bundle only after staging; restore old files on failure."""
    rollback, installed, retained = [], [], set()
    try:
        for source, target in staged:
            backup = None
            if target.exists():
                with tempfile.NamedTemporaryFile(dir=target.parent, prefix=target.name + '.rollback.',
                                                 delete=False) as handle:
                    backup = Path(handle.name)
                try:
                    shutil.copy2(target, backup)
                except BaseException:
                    backup.unlink(missing_ok=True)
                    raise
            rollback.append((target, backup))
            source.replace(target)
            installed.append(target)
    except BaseException as original_error:
        for target, backup in reversed(rollback):
            try:
                if backup is not None:
                    backup.replace(target)
                elif target in installed:
                    target.unlink(missing_ok=True)
            except OSError:
                if backup is not None:
                    retained.add(backup)
        if retained:
            raise RuntimeError(f'Asset rollback incomplete; recovery copies retained: {sorted(map(str, retained))}') from original_error
        raise
    finally:
        for _, backup in rollback:
            if backup is not None and backup not in retained:
                backup.unlink(missing_ok=True)
        for source, _ in staged:
            source.unlink(missing_ok=True)


def repair(path, output=None, *, pivots, windows, cache=None):
    """Upgrade the Shadow's geometry in an SCRM, staged before it replaces the destination. The texture atlas is written
    as read and HD sidecars are not touched. Already cut bodies retain their wheelhouses. Re-export from the original
    model to change their clearance. PIVOTS identify the Shadow using the user's own model (source_pivots); any other
    car is left unchanged. WINDOWS are the windows of the same model (source_windows)."""
    path = Path(path)
    destination = path if output is None else Path(output)
    with path.open("rb") as src:
        header = bytearray(src.read(60))
        magic, version, nv, ni, nparts, atlas_w, atlas_h, _ = HEADER.unpack_from(header)
        if magic != b"SCRM" or version not in (4, 5):
            raise ValueError(f"{path}: expected SCRM v4 or v5")
        parts = [list(PART.unpack(src.read(PART.size))) for _ in range(nparts)]
        target = next((i for i, p in enumerate(parts) if p[0].split(b"\0", 1)[0] == b"auto00" and p[3] == 1), None)
        if target is None or not is_shadow(parts, parts[target], pivots):
            return False
        if parts[target][2] < 3:
            raise ValueError(f'{path}: the Shadow has no body triangles')
        if parts[target][8] in (LEGACY_REVISION, LEGACY_REVISION - 1., SWEEP_REVISION,
                                 SWEEP_REVISION - 1., WING_REVISION, WING_REVISION - 1.,
                                 ROUND_REVISION, ROUND_REVISION - 1., *CURRENT_REVISIONS):
            return False
        if parts[target][8] not in (0.0, -1.0, -2.0, -4.0):
            raise ValueError(f'{path}: unsupported Shadow revision; regenerate from the original game data')
        if any(p[3] == CONTACT_KIND and p[4] == parts[target][4] for p in parts):
            raise ValueError(f'{path}: duplicate collision shell')
        vertices = np.fromfile(src, dtype=VERTEX_DTYPE, count=nv)
        indices = np.fromfile(src, dtype="<u4", count=ni)
        atlas = np.fromfile(src, dtype=np.uint8, count=atlas_w * atlas_h * 4).reshape(-1, 4)
        if len(atlas) != atlas_w * atlas_h:
            raise ValueError(f'{path}: truncated texture atlas')
        if cache is None:
            more_v, more_i = close_shadow(parts, target, vertices, indices, atlas, windows=windows)
        else:
            more_v, more_i = cached_reconstruction(parts, target, vertices, indices, atlas, cache, windows=windows)
        if not more_v:
            raise ValueError(f"{path}: the Shadow's fender panels could not be identified")
        struct.pack_into("<3I", header, 8, nv + sum(map(len, more_v)), ni + sum(map(len, more_i)), len(parts))
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=destination.name + ".",
                                         suffix='.scrm', delete=False) as dst:
            scratch = Path(dst.name)
            try:
                dst.write(header)
                for part in parts:
                    dst.write(PART.pack(*part))
                vertices.tofile(dst)
                for block in more_v:
                    block.tofile(dst)
                indices.tofile(dst)
                for block in more_i:
                    block.tofile(dst)
                atlas.tofile(dst)
                shutil.copyfileobj(src, dst, 4 * 1024 * 1024)
            except BaseException:
                dst.close()
                scratch.unlink(missing_ok=True)
                raise
    try:
        install_files([(scratch, destination)])
    finally:
        scratch.unlink(missing_ok=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="locally generated SCRM exports")
    parser.add_argument("--out", type=Path, help="write a separate file for one input")
    parser.add_argument("--extract", type=Path, required=True,
                        help="the extraction of the user's archives the exports were made from")
    parser.add_argument("--track", required=True, help="the exported track (MAPn): its graphics archive holds the Shadow")
    args = parser.parse_args()
    if args.out is not None and len(args.files) != 1:
        parser.error("--out requires one input")
    pivots = source_pivots(args.extract, args.track)
    windows = source_windows(args.extract, args.track)
    for path in args.files:
        if repair(path, args.out, pivots=pivots, windows=windows):
            print(f"{args.out or path}: Shadow wheelhouses sealed")


if __name__ == "__main__":
    main()
