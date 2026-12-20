"""Geometry reconstruction primitives for the locally generated Shadow model."""
from collections import defaultdict
import math

import numpy as np

from scrm_io import VERTEX_DTYPE

SEGMENTS = 64
MATTE_TAG = np.uint32(7 << 29)  # Car-only material tag: unpainted underbody, liners and trim returns.


def interpolate(a, b, t):
    v = a.copy()
    for name in ('pos', 'normal', 'uv'):
        v[name] = a[name].astype(np.float64) * (1.0 - t) + b[name].astype(np.float64) * t
    v['pos'] = np.round(v['pos'], 6)
    return v


def split_polygon(polygon, normal, distance):
    """Partition a textured polygon by a plane, preserving its UV interpolation."""
    inside, outside = [], []
    values = np.array([np.dot(v['pos'], normal) - distance for v in polygon])
    for i, a in enumerate(polygon):
        j = (i + 1) % len(polygon)
        b, da, db = polygon[j], values[i], values[j]
        (inside if da <= 0 else outside).append(a)
        if (da < -1e-8 and db > 1e-8) or (da > 1e-8 and db < -1e-8):
            # Canonical direction keeps the cut on a shared edge identical in adjacent faces.
            if tuple(a['pos']) < tuple(b['pos']):
                v = interpolate(a, b, da / (da - db))
            else:
                v = interpolate(b, a, db / (db - da))
            inside.append(v)
            outside.append(v)
        elif abs(da) <= 1e-8:
            if da <= 0:
                outside.append(a)
            else:
                inside.append(a)
    return inside, outside


def triangulate(polygon):
    return [np.array([polygon[0], polygon[i], polygon[i + 1]], dtype=VERTEX_DTYPE)
            for i in range(1, len(polygon) - 1)]


def alpha_to_geometry(triangle, atlas):
    """Turn an original window-trim mask into real polygons, merging equal pixel runs."""
    base, size = int(triangle['tex_base'][0]), int(triangle['tex_size'][0])
    width, height = (size & 65535) + 1, (size >> 16) + 1
    addresses = base + np.arange(height)[:, None] * 256 + np.arange(width)
    if atlas is None or addresses.max() >= len(atlas):
        return [triangle]
    mask = atlas[addresses, 3] >= 128
    rectangles, active = [], {}
    for y in range(height + 1):
        spans = set()
        if y < height:
            changes = np.diff(np.r_[0, mask[y].astype(np.int8), 0])
            spans = set(zip(np.flatnonzero(changes == 1), np.flatnonzero(changes == -1)))
        for span in list(active):
            if span not in spans:
                rectangles.append((*span, active.pop(span), y))
        for span in spans:
            active.setdefault(span, y)
    result = []
    uv_min, uv_max = triangle['uv'].min(axis=0), triangle['uv'].max(axis=0)
    for x0, x1, y0, y1 in rectangles:
        bounds = (x0 * 256. / width, x1 * 256. / width, y0 * 256. / height, y1 * 256. / height)
        if bounds[1] < uv_min[0] or bounds[0] > uv_max[0] or bounds[3] < uv_min[1] or bounds[2] > uv_max[1]:
            continue
        polygon = list(triangle)
        for axis, bound, sign in ((0, bounds[0], 1), (0, bounds[1], -1),
                                   (1, bounds[2], 1), (1, bounds[3], -1)):
            clipped = []
            for i, a in enumerate(polygon):
                b = polygon[(i + 1) % len(polygon)]
                da, db = sign * (a['uv'][axis] - bound), sign * (b['uv'][axis] - bound)
                if da >= 0:
                    clipped.append(a)
                if (da >= 0) != (db >= 0):
                    clipped.append(interpolate(a, b, da / (da - db)))
            polygon = clipped
            if len(polygon) < 3:
                break
        result.extend(triangulate(polygon))
    for face in result:
        face['pattern'] = (face['pattern'] & ~np.uint32(255)) | 5 | 0x4000
        face['color'] = 0xFFFFFFFF
    return result


def clean_triangles(triangles):
    result, seen = [], set()
    for triangle in triangles:
        p = triangle['pos']
        if np.linalg.norm(np.cross(p[1] - p[0], p[2] - p[0])) < 1e-9:
            continue
        key = (tuple(sorted(tuple(np.round(q, 6)) for q in p)),
               int(triangle['pattern'][0]), int(triangle['tex_base'][0]), int(triangle['color'][0]))
        if key not in seen:
            seen.add(key)
            result.append(triangle)
    return np.asarray(result, dtype=VERTEX_DTYPE).reshape(-1, 3)


def conform_seams(triangles):
    """Split T-junctions created by the Boolean cuts; preserve per-face UV/material seams."""
    triangles = triangles.copy()
    triangles['pos'] = np.round(triangles['pos'], 5)
    triangles = clean_triangles(triangles)
    points = np.unique(triangles['pos'].reshape(-1, 3), axis=0).astype(np.float64)
    cache, result = {}, []
    for triangle in triangles:
        polygon, split = [], False
        for a, b in ((0, 1), (1, 2), (2, 0)):
            va, vb = triangle[a], triangle[b]
            pa, pb = va['pos'].astype(np.float64), vb['pos'].astype(np.float64)
            key = (tuple(pa), tuple(pb))
            if key not in cache:
                direction = pb - pa
                length2 = float(np.dot(direction, direction))
                t = ((points - pa) @ direction) / length2
                distance2 = np.sum((points - (pa + t[:, None] * direction)) ** 2, axis=1)
                inside = np.flatnonzero((t > 1e-5) & (t < 1 - 1e-5) & (distance2 < 2.5e-10))
                cache[key] = [(float(t[i]), points[i]) for i in inside[np.argsort(t[inside])]]
            polygon.append(va)
            for t, position in cache[key]:
                v = interpolate(va, vb, t)
                v['pos'] = position
                polygon.append(v)
                split = True
        if not split:
            result.append(triangle)
            continue
        centre = triangle[0].copy()
        for name in ('pos', 'normal', 'uv'):
            centre[name] = triangle[name].mean(axis=0)
        for i, vertex in enumerate(polygon):
            result.append(np.array([centre, vertex, polygon[(i + 1) % len(polygon)]], dtype=VERTEX_DTYPE))
    return clean_triangles(result)


def solid_faces(points, color):
    points = np.asarray(points, dtype=np.float64).reshape(-1, 3, 3)
    normals = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    valid = lengths > 1e-9
    result = np.zeros((int(valid.sum()), 3), dtype=VERTEX_DTYPE)
    result['pos'] = points[valid]
    result['normal'] = (normals[valid] / lengths[valid, None])[:, None]
    result['color'] = color
    result['pattern'] = MATTE_TAG
    return result


def wheel_clearance_profile(radius, half_width, front, centre_y, floor_y, *, axle=None):
    """Size the well from the wheel's steering/bump/droop envelope, not a paint mask.

    Steering +/-0.55 rad and travel +0.08/-0.12 m match the current vehicle model.
    Transform the entire wheel into the sprung body's frame. The body pitches
    and rolls about the centreline at kBodyPivot. With no axle, retain
    revision 5's fixed-centre profile for the collision shell.
    """
    angle = np.arange(128) * (2 * math.pi / 128)
    points = np.concatenate([np.column_stack((np.full(len(angle), x), radius * np.cos(angle),
                                              radius * np.sin(angle))) for x in (-half_width, half_width)])
    # Work in model space, relative to kBodyPivot. wheel_opening mirrors
    # the positive-X profile for the opposite flank.
    moving_front = front and axle is not None
    if axle is not None:
        rest = np.array((abs(axle[0]), centre_y - .55, axle[1]))
    maximum, cloud = radius, []
    for steer in (np.linspace(-.55, .55, 9) if front else (0.,)):
        yaw = np.array(((math.cos(steer), 0, math.sin(steer)), (0, 1, 0),
                        (-math.sin(steer), 0, math.cos(steer))))
        turned = points @ yaw.T
        for pitch in (-.12, 0., .12):
            rx = np.array(((1, 0, 0), (0, math.cos(pitch), -math.sin(pitch)),
                           (0, math.sin(pitch), math.cos(pitch))))
            for roll in (-.12, 0., .12):
                rz = np.array(((math.cos(roll), -math.sin(roll), 0),
                               (math.sin(roll), math.cos(roll), 0), (0, 0, 1)))
                if axle is None:
                    tilted = turned @ rx.T @ rz.T
                else:
                    # The mount rises with the slope of the spring plane at
                    # the axle. Its normal is the body's Y axis in the chassis.
                    to_body = rx.T @ rz.T
                    up = to_body[:, 1]
                    rise = -(rest[0] * up[0] + rest[2] * up[2]) / up[1]
                for travel in (-.12, .08):
                    if axle is None:
                        posed = tilted + (0., travel, 0.)
                    else:
                        centre = rest + (0., rise + travel, 0.)
                        posed = (turned + centre) @ to_body - rest
                    # The pressed front lip flares out beyond the side wall.
                    # Following its lower edges inboard can take the liner
                    # below the floor, where it must still clear full droop.
                    if not moving_front:
                        posed = posed[posed[:, 1] + centre_y >= floor_y]
                    if len(posed):
                        cloud.append(posed)
                        maximum = max(maximum, float(np.linalg.norm(posed[:, 1:], axis=1).max()))
    cloud = np.concatenate(cloud)
    planes = []
    for slope in (0., .75 if moving_front else .6):
        for angle in (np.arange(SEGMENTS) + .5) * (2 * math.pi / SEGMENTS):
            normal = np.array((slope, math.cos(angle), math.sin(angle)))
            planes.append((normal, float((cloud @ normal).max()) + .012 * np.linalg.norm(normal)))
    return maximum + .012, planes


def wheel_clearance_radius(radius, half_width, front, centre_y, floor_y):
    return wheel_clearance_profile(radius, half_width, front, centre_y, floor_y)[0]


def lift_front_wing(triangles, pivot, profile, radius):
    """Keep the descending shoulder above the moving tyre before cutting the opening."""
    x, y, z = pivot
    side = np.sign(x)
    lateral = np.array((side, 0., 0.))
    length = np.array((0., 0., 1.))
    inner = abs(x) - radius
    # Keep the original bonnet plane over the tread for its UV reference.
    # A second section half a radius forward carries the painted shoulder
    # above the crown, with room for the panel thickness and a narrow lip.
    sample = z - .05 * radius
    shoulder = z - .5 * radius
    crown = min(d / n[1] for n, d in profile if n[0] == 0 and n[1] > .005)
    height = y + crown + .07 * radius
    lower = y + .6 * radius
    result = []
    for tri in triangles:
        p = tri['pos']
        if (p[:, 2].max() < shoulder or p[:, 2].min() > shoulder
                or np.max(p[:, 0] * side) <= inner or p[:, 1].max() < lower
                or tri['pattern'][0] & 0x80ff != 5):
            result.append(tri)
            continue
        middle, wing = split_polygon(list(tri), lateral, inner)
        result.extend(triangulate(middle))
        if len(wing) < 3:
            continue
        nose, rear = split_polygon(wing, length, sample)
        result.extend(triangulate(rear))
        if len(nose) < 3:
            continue
        # The side and bonnet share an edge but use different paint
        # mappings. Move both copies while keeping their interpolated UVs.
        for polygon in split_polygon(nose, length, shoulder):
            for face in triangulate(polygon):
                for v in face:
                    px, py, pz = v['pos']
                    if abs(pz - shoulder) < 1e-5 and py >= lower and side * px > inner + .0001:
                        # Taper the lift down the flank. Keep some of the original
                        # spacing even at the top so the outer lip cannot fold flat.
                        weight = np.clip((py - lower) / (.48 * radius), 0., .9)
                        v['pos'][1] += weight * max(0., height - py)
                result.append(face)
    return clean_triangles(result)


def form_front_arch(triangles, pivot, profile, radius, half_width):
    """Press a round outer lip while retaining the swept clearance behind it."""
    side = np.sign(pivot[0])
    # Centre the circle slightly above the axle. Its radius must cover
    # every upper support plane where the liner meets the new lip.
    offset = half_width + .23 * radius
    rise = .06 * radius
    opening = max(d - offset * n[0] - rise * n[1] for n, d in profile if n[0] > 0 and n[1] > 0)
    profile = [(n, max(d, opening + offset * n[0] + rise * n[1])) if n[0] > 0 else (n, d)
               for n, d in profile]

    # Limit travel at the face, the inboard shoulder, the nose and door
    # returns, and the diagonal below the corner of the glass.
    cuts = [(np.array(axis) * rate, (float(pivot @ axis) + limit) * rate)
            for axis, limit, rate in (
                ((side, 0., 0.), offset, 1.),
                ((-side, 0., 0.), -.11 * radius, 2.5),
                ((0., 0., -1.), 2.3 * radius, .61),
                ((0., 0., 1.), 2.15 * radius, .72),
                ((0., 1., 1.), 2.24 * radius, 1.10))]
    # Round the crease between the wing and nose with support planes
    # tangent to a quadratic fillet. The original two planes still bound
    # the displacement, and both sides of any seam share every cut.
    side_n, side_d = cuts[0]
    nose_n, nose_d = cuts[2]
    for i in range(1, 5):
        t = i / 5
        cuts.append((t * side_n + (1 - t) * nose_n,
                     t * side_d + (1 - t) * nose_d - .38 * radius * t * (1 - t)))
    result = []
    for tri in triangles:
        if tri['pattern'][0] & 0x8000 or any(np.min(tri['pos'] @ n) > d for n, d in cuts):
            result.append(tri)
            continue
        polygon = list(tri)
        for n, d in cuts:
            if len(polygon) < 3:
                break
            polygon, fixed = split_polygon(polygon, n, d)
            result.extend(triangulate(fixed))
        if len(polygon) < 3:
            continue
        # The smallest remaining distance gives the allowed displacement.
        # Split where that choice changes so long triangles and their
        # shorter neighbours follow the same line at the join.
        for i, (n, d) in enumerate(cuts):
            region = polygon
            for j, (other, h) in enumerate(cuts):
                if i != j:
                    region, _ = split_polygon(region, other - n, h - d)
                    if len(region) < 3:
                        break
            for face in triangulate(region):
                # Keep some original lateral spacing even at the lip.
                face['pos'][:, 0] += side * .975 * np.maximum(0., d - face['pos'] @ n)
                result.append(face)
    return clean_triangles(result), profile


def wheel_opening(triangles, pivot, radius, inner_x, color, profile=None):
    """Subtract a wheel's clearance volume from body panels and close its wheelhouse.

    Every retained panel uses its original interpolated UVs. The boundary created by the
    subtraction is stitched to the inboard wall, so the floor cannot cross the wheel disc.
    """
    side = 1.0 if pivot[0] > 0 else -1.0
    planes = [(np.array((-side, 0., 0.)), -inner_x)]
    if profile is None:
        profile = [(np.array((0., math.cos(a), math.sin(a))), radius * math.cos(math.pi / SEGMENTS))
                   for a in (np.arange(SEGMENTS) + .5) * (2 * math.pi / SEGMENTS)]
    for normal, distance in profile:
        normal = normal * (side, 1., 1.)
        planes.append((normal, float(np.dot(normal, pivot) + distance)))
    kept = []
    for triangle in triangles:
        p = triangle['pos']
        if (np.max(side * p[:, 0]) < inner_x or p[:, 1].min() > pivot[1] + radius
                or p[:, 1].max() < pivot[1] - radius or p[:, 2].min() > pivot[2] + radius
                or p[:, 2].max() < pivot[2] - radius):
            kept.append(triangle)
            continue
        polygon = list(triangle)
        for normal, distance in planes:
            if len(polygon) < 3:
                break
            polygon, outside = split_polygon(polygon, normal, distance)
            kept.extend(triangulate(outside))
    kept = clean_triangles(kept)
    boundary = defaultdict(list)
    for triangle in kept:
        for a, b in ((0, 1), (1, 2), (2, 0)):
            pa, pb = triangle['pos'][a], triangle['pos'][b]
            if not any(abs(np.dot(pa, n) - d) < 3e-6 and abs(np.dot(pb, n) - d) < 3e-6
                       for n, d in planes):
                continue
            # An emitted outside polygon can have a long edge only partly on the final
            # cylinder. Clip the segment to all planes before stitching the opening.
            lo, hi = 0., 1.
            direction = pb.astype(np.float64) - pa
            for n, d in planes:
                value, slope = float(np.dot(pa, n) - d), float(np.dot(direction, n))
                if max(abs(value), abs(value + slope)) <= 3e-6:
                    continue
                if slope > 1e-10:
                    hi = min(hi, -value / slope)
                elif slope < -1e-10:
                    lo = max(lo, -value / slope)
                elif value > 3e-6:
                    hi = -1.
            if hi - lo < 1e-7:
                continue
            start = np.round(pa + lo * direction, 6)
            end = np.round(pa + hi * direction, 6)
            key = tuple(sorted((tuple(np.round(start, 5)), tuple(np.round(end, 5)))))
            boundary[key].append((start, end))
    liner = []
    centre = np.array((side * inner_x, pivot[1], pivot[2]))

    def radial_path(point):
        destination_x = side * inner_x
        if abs(point[0] - destination_x) < 1e-5:
            return [0., 1.], lambda t: point
        direction = point[1:] - pivot[1:]
        direction /= max(np.linalg.norm(direction), 1e-12)
        lines = []
        for normal, distance in planes:
            denominator = float(normal[1:] @ direction)
            if denominator > 1e-8:
                lines.append((-normal[0] / denominator,
                              (distance - normal[1:] @ pivot[1:]) / denominator))
        # Lower envelope of the radial bounds. Its breakpoints give the exact change
        # from a tapered outer opening to the wider inner cavity; no straight liner
        # is allowed to cut through the wheel's swept volume.
        distinct = {}
        for slope, intercept in lines:
            key = round(slope, 10)
            if key not in distinct or intercept < distinct[key][1]:
                distinct[key] = (slope, intercept)
        ordered = sorted(distinct.values(), key=lambda line: -line[0])
        hull, starts = [], []
        for slope, intercept in ordered:
            start = -math.inf
            while hull:
                start = (hull[-1][1] - intercept) / (slope - hull[-1][0])
                if start > starts[-1] + 1e-10:
                    break
                hull.pop()
                starts.pop()
            hull.append((slope, intercept))
            starts.append(start if len(hull) > 1 else -math.inf)
        span = destination_x - point[0]
        levels = [0., 1.]
        levels.extend((x - point[0]) / span for x in starts if 0 < (x - point[0]) / span < 1)

        def at(t):
            if t == 0:
                return point
            x = point[0] + span * t
            radial = min(slope * x + intercept for slope, intercept in lines)
            return np.array((x, *(pivot[1:] + direction * radial)))

        return levels, at

    for edges in boundary.values():
        balance = sum(1 if tuple(a) < tuple(b) else -1 for a, b in edges)
        if balance == 0:
            continue
        a, b = next((a, b) for a, b in edges if (tuple(a) < tuple(b)) == (balance > 0))
        ta, at = radial_path(a)
        tb, bt = radial_path(b)
        levels = sorted(set(ta + tb))
        for start, end in zip(levels, levels[1:]):
            a0, b0, a1, b1 = at(start), bt(start), at(end), bt(end)
            liner.extend(((b0, a0, a1), (b0, a1, b1)))
        liner.append((bt(1.), at(1.), centre))
    return kept, solid_faces(liner, color)


def solidify(pane, thickness, edge_color, smooth=True, inside_color=None):
    """Give a connected surface real thickness and close the returns around its boundary."""
    pane = pane.copy()
    original_normals = pane['normal'].copy()
    normals = defaultdict(lambda: np.zeros(3, dtype=np.float64))
    edges = defaultdict(list)
    for triangle in pane:
        p = triangle['pos']
        n = np.cross(p[1] - p[0], p[2] - p[0])
        for point in p:
            normals[tuple(point)] += n
        for a, b in ((0, 1), (1, 2), (2, 0)):
            edges[tuple(sorted((tuple(p[a]), tuple(p[b]))))].append((p[a], p[b]))
    for triangle in pane:
        for vertex in triangle:
            n = normals[tuple(vertex['pos'])]
            vertex['normal'] = n / max(np.linalg.norm(n), 1e-10)
    back = pane[:, ::-1].copy()
    back['pos'] -= thickness * back['normal']
    back['normal'] *= -1
    if inside_color is not None:
        back['color'] = inside_color
        back['pattern'] = MATTE_TAG
        back['tex_base'] = back['tex_size'] = 0
    if not smooth:
        pane['normal'] = original_normals
    returns = []
    for faces in edges.values():
        balance = sum(1 if tuple(a) < tuple(b) else -1 for a, b in faces)
        if balance == 0:
            continue
        a, b = next((a, b) for a, b in faces if (tuple(a) < tuple(b)) == (balance > 0))
        na, nb = normals[tuple(a)], normals[tuple(b)]
        ai = a - thickness * na / max(np.linalg.norm(na), 1e-10)
        bi = b - thickness * nb / max(np.linalg.norm(nb), 1e-10)
        returns.extend(((b, a, ai), (b, ai, bi)))
    return np.concatenate((pane, back, solid_faces(returns, edge_color)))


def glass_shell(triangles):
    """Shared glazing normals and a thin inner pane; no coincident reversed glass faces."""
    glass = (triangles['pattern'][:, 0] & 0x8000) != 0
    return np.concatenate((triangles[~glass], solidify(triangles[glass], .003, 0xFF181818)))


def texture_circle(texture):
    """Fit the opaque tyre silhouette, using pixel centres rather than texture corners."""
    mask = texture[:, :, 3] >= 128
    y, x = np.nonzero(mask)
    if len(x) < 8:
        return ((texture.shape[1] / 2, texture.shape[0] / 2), min(texture.shape[:2]) * .45)
    if mask.mean() > .98:
        return ((texture.shape[1] / 2, texture.shape[0] / 2), (min(texture.shape[:2]) - 1) * .5)
    boundary = mask.copy()
    boundary[1:-1, 1:-1] &= ~(mask[:-2, 1:-1] & mask[2:, 1:-1] & mask[1:-1, :-2] & mask[1:-1, 2:])
    y, x = np.nonzero(boundary)
    x, y = x + .5, y + .5
    a = np.column_stack((2*x, 2*y, np.ones(len(x))))
    cx, cy, constant = np.linalg.lstsq(a, x*x + y*y, rcond=None)[0]
    return ((cx, cy), math.sqrt(max(0., constant + cx*cx + cy*cy)))


def round_hub(source, pivot, radius, atlas):
    """Replace the off-centre rectangular sprite by a concentric, profiled round disc."""
    base, size = int(source['tex_base'][0]), int(source['tex_size'][0])
    width, height = (size & 65535) + 1, (size >> 16) + 1
    addresses = base + np.arange(height)[:, None] * 256 + np.arange(width)
    if atlas is not None and addresses.max() < len(atlas):
        (cx, cy), texture_radius = texture_circle(atlas[addresses])
    else:
        cx, cy, texture_radius = width / 2, height / 2, min(width, height) * .45
    side = 1. if pivot[0] > 0 else -1.
    outer_x = float(np.mean(source['pos'][:, 0]))
    # The original UVs place increasing U towards -Z and increasing V towards -Y.
    rings = []
    for fraction, depth in ((0., .004), (.17, .008), (.34, -.008), (.70, -.010),
                            (.80, .008), (.88, .004), (.96, 0.)):
        angle = np.arange(SEGMENTS) * (2 * math.pi / SEGMENTS)
        ring = np.repeat(source[:1], SEGMENTS).copy()
        ring['pattern'] = (ring['pattern'] & ~np.uint32(255)) | 5 | 0x4000
        ring['color'] = 0xFFFFFFFF
        ring['pos'] = np.column_stack((np.full(SEGMENTS, outer_x + side * depth),
                                       radius * fraction * np.cos(angle), radius * fraction * np.sin(angle)))
        ring['normal'] = (side, 0, 0)
        ring['uv'][:, 0] = (cx - texture_radius * fraction / .96 * np.sin(angle)) * (256. / width)
        ring['uv'][:, 1] = (cy - texture_radius * fraction / .96 * np.cos(angle)) * (256. / height)
        rings.append(ring)
    triangles = []
    for a, b in zip(rings, rings[1:]):
        for k in range(SEGMENTS):
            nxt = (k + 1) % SEGMENTS
            triangles.extend((np.array([a[k], b[k], b[nxt]], dtype=VERTEX_DTYPE),
                              np.array([a[k], b[nxt], a[nxt]], dtype=VERTEX_DTYPE)))
    triangles = clean_triangles(triangles)
    if side < 0:
        triangles = triangles[:, ::-1].copy()
    # A matching inner disc closes the wheel if it is viewed from the inboard side.
    back = triangles[:, ::-1].copy()
    back['pos'][:, :, 0] -= side * .002
    back['normal'] *= -1
    outer = rings[-1]['pos']
    inner = outer.copy()
    inner[:, 0] -= side * .002
    returns = []
    for k in range(SEGMENTS):
        nxt = (k + 1) % SEGMENTS
        returns.extend(((outer[k], inner[k], inner[nxt]), (outer[k], inner[nxt], outer[nxt])))
    edge = solid_faces(returns, 0xFF161414)
    if side < 0:
        edge = edge[:, ::-1].copy()
        edge['normal'] *= -1
    return np.concatenate((triangles, back, edge)).ravel()
