"""Reconstruct continuous Shadow bonnet surfaces from the original panel mapping.

The panels are found over the car's own front wheels (repair_shadow.front_treads),
not at positions written here."""
from collections import defaultdict

import numpy as np

from shadow_mesh import clean_triangles, conform_seams, split_polygon, triangulate


def bonnet_reference(triangles, side, tread):
    """The bonnet panel on SIDE (-1 or 1, the sign of x): (a face's first vertex, the panel's plane and UV mapping), or
    None. TREAD is (x, z) of that side's front tyre tread centre (repair_shadow.front_treads); the panel is the highest
    upward-facing textured face with a source mapping above it. Fit the surviving original panel, rather than
    extrapolating one tiny cut face."""
    if tread is None:
        return None
    probe = np.array((tread[0], tread[1], 1.))
    choices = []
    for triangle in triangles:
        pattern = int(triangle['pattern'][0])
        if pattern & 255 != 5 or pattern & 0x8000 or pattern >> 29 == 7:
            continue
        p = triangle['pos'].astype(np.float64)
        n = np.cross(p[1] - p[0], p[2] - p[0])
        if n[1] <= .8 * np.linalg.norm(n):
            continue
        matrix = np.column_stack((p[:, 0], p[:, 2], np.ones(3)))
        if abs(np.linalg.det(matrix)) < 1e-10:
            continue
        bary = np.linalg.solve(matrix.T, probe)
        if bary.min() < -1e-5:
            continue
        height = float(bary @ p[:, 1])
        mapping = np.linalg.solve(matrix, np.column_stack((p[:, 1], triangle['uv'])))
        if abs(np.linalg.det(mapping[:2, 1:])) < 1.:
            continue  # An earlier constant-texel patch is not a source mapping.
        choices.append((height, triangle[0].copy(), mapping))
    if not choices:
        return None
    _, reference, mapping = max(choices, key=lambda x: x[0])
    p = triangles['pos'].astype(np.float64)
    coordinates = np.stack((p[:, :, 0], p[:, :, 2], np.ones(p.shape[:2])), axis=2)
    normals = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    selected = ((triangles['tex_base'][:, 0] == reference['tex_base'])
                & ((triangles['pattern'][:, 0] & 255) == 5)
                & ((triangles['pattern'][:, 0] & 0x8000) == 0)
                & (normals[:, 1] > .8 * np.linalg.norm(normals, axis=1))
                & (np.max(np.abs(p[:, :, 1] - coordinates @ mapping[:, 0]), axis=1) < .0005)
                & (side * p[:, :, 0].mean(axis=1) > 0))
    samples = triangles[selected].reshape(-1)
    if len(samples):
        xyz = samples['pos'].astype(float)
        design = np.column_stack((xyz[:, 0], xyz[:, 2], np.ones(len(xyz))))
        values = np.column_stack((xyz[:, 1], samples['uv']))
        mapping = np.linalg.lstsq(design, values, rcond=None)[0]
    return reference, mapping


def _panel_boundary(triangles, reference, mapping, side):
    p = triangles['pos'].astype(float)
    design = np.stack((p[:, :, 0], p[:, :, 2], np.ones(p.shape[:2])), axis=2)
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    selected = ((triangles['tex_base'][:, 0] == reference['tex_base'])
                & ((triangles['pattern'][:, 0] & 255) == 5)
                & ((triangles['pattern'][:, 0] & 0x8000) == 0)
                & (n[:, 1] > .8 * np.linalg.norm(n, axis=1))
                & (np.max(np.abs(p[:, :, 1] - design @ mapping[:, 0]), axis=1) < .0005)
                & (side * p[:, :, 0].mean(axis=1) > 0))
    points = sorted(set(map(tuple, p[selected][:, :, (0, 2)].reshape(-1, 2))))

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    lower, upper = [], []
    for sequence, chain in ((points, lower), (reversed(points), upper)):
        for point in sequence:
            while len(chain) > 1 and cross(chain[-2], chain[-1], point) <= 2e-5:
                chain.pop()
            chain.append(point)
    return np.asarray(lower[:-1] + upper[:-1])


def _mark_axis(atlas, base, size):
    """UV of the upright stroke in the middle of a painted panel, in the engine's 256-unit space.

    Read the contiguous high-contrast ink across successive rows. The median ignores a sloping
    serif. Require a single narrow upright surrounded by paint, never a highlight on a wing.
    """
    width, height = (size & 65535) + 1, (size >> 16) + 1
    # AtlasTexel in Scene.hlsl uses a linear address. A tile can straddle a 256-texel row.
    if atlas is None or base < 0 or width > 256 or base + (height - 1) * 256 + width > len(atlas):
        return None
    margin = width // 3
    if margin < 2:
        return None
    columns = np.arange(margin, width - margin)
    rgb = atlas[base + np.arange(height)[:, None] * 256 + columns, :3].astype(float)
    contrast = np.abs(rgb - np.median(rgb, axis=(0, 1))).max(axis=2)
    ink = contrast > max(64., contrast.max() * .5)
    ink = ink[~ink[:, 0] & ~ink[:, -1] & ink.any(axis=1)]
    if len(ink) < max(3, height // 6):
        return None
    start, stop = ink.argmax(axis=1), ink.shape[1] - ink[:, ::-1].argmax(axis=1)
    if np.any(ink.sum(axis=1) != stop - start):
        return None
    centres = margin + (start + stop) * .5
    axis = np.median(centres)
    if np.count_nonzero(np.abs(centres - axis) <= .5) <= len(centres) / 2:
        return None
    return axis * 256. / width


def fit_front_flanks(triangles, atlas, treads):
    """Fit the forward side patches to the round front lip without a painted second arch."""
    if atlas is None or not treads or not all(side in treads for side in (-1, 1)):
        return triangles
    x, _, z = triangles['pos'].transpose(2, 0, 1)
    # The original cutouts became opaque panels when the liner was cut in geometry.
    pattern = triangles['pattern'][:, 0]
    panel = ((pattern & 0xc0ff) == 0x4005) & ((pattern >> 29) < 6)
    axle = np.mean([treads[s][1] for s in (-1, 1)])
    lip = min(abs(treads[s][0]) for s in (-1, 1))
    # Identify the matching forward flank on both sides, crossing the front
    # axle with most of its length ahead of the tyre, never the top panel.
    region = panel & (np.abs(x).max(1) > lip) & (z.min(1) <= axle)
    keys = np.unique(triangles[['tex_base', 'tex_size']][region, 0])
    for key in keys:
        base, size = int(key['tex_base']), int(key['tex_size'])
        selected = panel & (triangles['tex_base'][:, 0] == base) & (triangles['tex_size'][:, 0] == size)
        depth = z[selected]
        if not (x[selected].min() < -lip and x[selected].max() > lip and
                depth.min() < axle < depth.max() < axle + (axle - depth.min()) * .5):
            continue
        width, height = (size & 65535) + 1, (size >> 16) + 1
        if not (8 <= min(width, height) and max(width, height) <= 256 and
                base + (height - 1) * 256 + width <= len(atlas)):
            continue
        alpha = atlas[base + np.arange(height)[:, None] * 256 + np.arange(width), 3]
        ink = alpha != 0
        edge = ink.sum(axis=1)
        if (edge[0] != width or edge[-1] >= width or edge.min() < max(4, width // 3) or
                np.any(np.diff(edge) > 0) or not np.array_equal(ink, np.arange(width) < edge[:, None])):
            continue
        uv = triangles['uv'][selected].astype(float) / 256.
        u, v = uv.transpose(2, 0, 1)
        if not np.all((uv >= 0.) & (uv <= 1.)):
            continue
        lower = np.minimum(np.ceil(v * height).astype(int), height - 1)
        # Allow one row for filtering and three texels for the dark antialiased edge.
        # A single projective map keeps the front seam and every triangle's winding.
        reach = np.maximum(1., edge[lower] - 3.) / width
        strength = np.max(1. / reach - 1. / np.maximum(u, 1.e-6))
        if not 1e-6 < strength < 1.:
            continue
        anchor = np.array([0., .75 * np.argmax(edge < width) / height])
        triangles['uv'][selected] = 256. * (anchor + (uv - anchor) / (1. + strength * u[:, :, None]))
    return triangles


def align_marking(triangles, atlas, treads):
    """Give the centre panel one planar projection. Leave the wings and the source pixels alone."""
    if atlas is None or not all(side in treads for side in (-1, 1)):
        return triangles
    p = triangles['pos'].astype(float)
    x, z = p[:, :, 0], p[:, :, 2]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    pattern = triangles['pattern'][:, 0]
    paint = ((pattern & 0x80ff) == 5) & (pattern >> 29 != 7) & (n[:, 1] > .8 * np.linalg.norm(n, axis=1))
    # Identify the patch crossing both the body centre plane and the front axle. Follow its
    # material up to the two panel seams. Cuts at the wheel wells can subdivide either edge.
    axle = np.mean([treads[s][1] for s in (-1, 1)])
    cross = paint & (x.min(1) < 0) & (x.max(1) > 0) & (z.min(1) <= axle) & (z.max(1) >= axle)
    keys = np.unique(triangles[['tex_base', 'tex_size']][cross, 0])
    if len(keys) != 1:
        return triangles
    base, size = int(keys[0]['tex_base']), int(keys[0]['tex_size'])
    axis = _mark_axis(atlas, base, size)
    if axis is None:
        return triangles
    tile = paint & (triangles['tex_base'][:, 0] == base) & (triangles['tex_size'][:, 0] == size)
    centre = tile & (x.min(1) < 0) & (x.max(1) > 0)
    left, right = x[centre].min(), x[centre].max()
    front, rear = z[centre].min(), z[centre].max()
    if not np.isclose(-left, right, atol=1e-5) or rear <= front:
        return triangles
    selected = tile & ((x >= left) & (x <= right) & (z >= front) & (z <= rear)).all(1)
    # Use the original corner spans, independent of how many extra vertices each cut produced.
    sides = []
    for edge in (front, rear):
        pair = []
        for side in (left, right):
            uv = triangles['uv'][selected][(x[selected] == side) & (z[selected] == edge)]
            if not len(uv):
                return triangles
            pair.append(np.mean(uv, axis=0, dtype=float))
        sides.append(pair)
    corners = np.asarray(sides)
    du = np.mean(corners[:, 1, 0] - corners[:, 0, 0]) / (right - left)
    v0, v1 = corners[:, :, 1].mean(axis=1)
    if not du or v0 == v1 or abs(du * right) > min(axis, 256. - axis):
        return triangles
    u, v = axis + x * du, v0 + (z - front) * ((v1 - v0) / (rear - front))
    original = triangles['uv']
    if (np.allclose(original[selected, :, 0], u[selected], atol=1e-4, rtol=0.) and
            np.allclose(original[selected, :, 1], v[selected], atol=1e-4, rtol=0.)):
        return triangles
    # Wings share UVs at the join but can reuse the opposite half of the same tile.
    # Carry the depth projection onto the matching UV island, tapering to the front tyres.
    span = min(abs(treads[s][0]) for s in (-1, 1)) - right
    if span <= 0:
        return triangles
    same_side = x * du * (original[:, :, 0] - axis) > 0
    wings = tile[:, None] & same_side & (z >= front) & (z <= rear)
    weight = np.clip(1. - (np.abs(x) - right) / span, 0., 1.)
    weight = np.where(selected[:, None], 1., weight**3 * wings)
    result = triangles.copy()
    result['uv'][:, :, 0] = np.where(weight == 1., u, original[:, :, 0])
    result['uv'][:, :, 1] = original[:, :, 1] + weight * (v - original[:, :, 1])
    return result


def restore_bonnet_paint(triangles, atlas, treads):
    """Reparameterize the complete original panels, including exposed exterior skin.

    No cover faces or rectangular colour regions are added. Existing wheelhouse shape,
    inner walls and clearance remain intact; each vertex gets the panel's spatial UV
    mapping, and shared exterior vertices get area-weighted geometric normals.
    TREADS: {side: (x, z)} of the front tyres (repair_shadow.front_treads).
    """
    refs = {side: bonnet_reference(triangles, side, treads.get(side)) for side in (-1, 1)}
    if any(value is None for value in refs.values()):
        if np.ptp(triangles['pos'][:, :, 2]) > 4.:
            raise ValueError('Cannot identify both original Shadow bonnet surfaces')
        return triangles
    result = triangles
    seam_regions = []
    for side, (reference, mapping) in refs.items():
        boundary = _panel_boundary(triangles, reference, mapping, side)
        if len(boundary) < 3:
            raise ValueError('Cannot recover the complete bonnet panel boundary')
        heights = np.column_stack((boundary, np.ones(len(boundary)))) @ mapping[:, 0]
        panel_points = np.column_stack((boundary[:, 0], heights, boundary[:, 1]))
        seam_regions.append((panel_points.min(axis=0) - .08, panel_points.max(axis=0) + .08))
        planes = []
        for a, b in zip(boundary, np.roll(boundary, -1, axis=0)):
            direction = b - a
            normal = np.array((direction[1], 0., -direction[0]))
            planes.append((normal, float(normal @ (a[0], 0., a[1]))))
        a, b, c = mapping[:, 0]
        planes += [(np.array((a, -1., b)), -c + .005),
                   (np.array((-a, 1., -b)), c + .05)]
        kept, panel = [], []
        bounds_min, bounds_max = boundary.min(axis=0), boundary.max(axis=0)
        for triangle in result:
            p = triangle['pos']
            n = np.cross(p[1] - p[0], p[2] - p[0])
            relative_height = p[:, 1] - np.column_stack((p[:, 0], p[:, 2], np.ones(3))) @ mapping[:, 0]
            if (relative_height.max() < -.005 or relative_height.min() > .05
                    or n[1] <= .55 * np.linalg.norm(n) or int(triangle['pattern'][0]) & 0x8000
                    or p[:, 0].max() < bounds_min[0] or p[:, 0].min() > bounds_max[0]
                    or p[:, 2].max() < bounds_min[1] or p[:, 2].min() > bounds_max[1]):
                kept.append(triangle)
                continue
            polygon = list(triangle)
            for normal, distance in planes:
                if len(polygon) < 3:
                    break
                polygon, outside = split_polygon(polygon, normal, distance)
                kept.extend(triangulate(outside))
            for face in triangulate(polygon):
                face = face.copy()
                q = face['pos'].astype(float)
                face['uv'] = np.column_stack((q[:, 0], q[:, 2], np.ones(3))) @ mapping[:, 1:]
                for field in ('pattern', 'color', 'tex_base', 'tex_size'):
                    face[field] = reference[field]
                panel.append(face)
        panel = clean_triangles(panel)
        sums = defaultdict(lambda: np.zeros(3))
        def vertex_key(point):
            return tuple(np.rint(np.asarray(point, dtype=float) * 1e5).astype(np.int64))
        for face in panel:
            p = face['pos'].astype(float)
            n = np.cross(p[1] - p[0], p[2] - p[0])
            for point in p:
                sums[vertex_key(point)] += n
        for face in panel:
            for vertex in face:
                normal = sums[vertex_key(vertex['pos'])]
                vertex['normal'] = normal / max(np.linalg.norm(normal), 1e-10)
        result = clean_triangles([*kept, *panel])
    # Attribute cuts must also be stitched into neighbouring faces; otherwise a
    # sub-pixel T-junction can expose the back surface at grazing camera angles.
    points = result['pos']
    nearby = np.zeros(len(result), dtype=bool)
    for lower, upper in seam_regions:
        nearby |= np.all(points.max(axis=1) >= lower, axis=1) & np.all(points.min(axis=1) <= upper, axis=1)
    result = np.concatenate((result[~nearby], conform_seams(result[nearby])))
    lengths = np.linalg.norm(result['normal'], axis=2)
    if np.any(lengths < 1e-8):
        raise ValueError('Bonnet reconstruction produced a zero-length normal')
    result['normal'] /= lengths[:, :, None]
    return align_marking(result, atlas, treads)
