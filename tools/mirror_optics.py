"""Finite planar-mirror optics, in metres; no renderer or asset mutation.

An aperture is represented conservatively by the convex hull of its coplanar
vertices (unordered vertices and repeated triangle vertices are accepted).
Coverage does not include body occlusion, a curved mirror, camera clipping,
rounded housing corners, or any texture/view-frustum trick.
"""
import numpy as np

_EPS = 1e-10


def _vector(value, name):
    value = np.asarray(value, dtype=float)
    if value.shape != (3,) or not np.isfinite(value).all():
        raise ValueError(name + ' must be a finite 3-vector')
    return value


def _unit(value, name):
    value = _vector(value, name)
    length = np.linalg.norm(value)
    if length <= _EPS:
        raise ValueError(name + ' must be nonzero')
    return value / length


def _half(value):
    value = np.asarray(value, dtype=float)
    if value.shape != (2,) or not np.isfinite(value).all() or np.any(value <= 0):
        raise ValueError('half size must contain two finite positive lengths')
    return value


def _points(value):
    value = np.asarray(value, dtype=float)
    if value.ndim != 2 or value.shape[1] != 3 or not len(value) or not np.isfinite(value).all():
        raise ValueError('points must be a nonempty finite (N, 3) array')
    return value


def _basis(normal, up_hint):
    up_hint = _unit(up_hint, 'up_hint')
    right = np.cross(up_hint, normal)
    if np.linalg.norm(right) < 1e-8:
        # A vertical mirror normal still needs a deterministic, nonzero frame.
        fallback = np.eye(3)[np.argmin(np.abs(normal))]
        right = np.cross(fallback, normal)
    right /= np.linalg.norm(right)
    return right, np.cross(normal, right)


def reflect_direction(direction, normal):
    """Reflect incident propagation vector(s); preserve lengths, normalize normal."""
    direction = np.asarray(direction, dtype=float)
    if direction.ndim < 1 or direction.shape[-1] != 3 or not np.isfinite(direction).all():
        raise ValueError('direction must contain finite 3-vectors')
    if np.any(np.linalg.norm(direction, axis=-1) <= _EPS):
        raise ValueError('direction must be nonzero')
    normal = _unit(normal, 'normal')
    return direction - 2 * np.sum(direction * normal, axis=-1, keepdims=True) * normal


def project_to_mirror(eye, centre, normal, aperture_vertices):
    """Return specular points on the infinite plane for one or many rear points.

    Reflect the eye in the plane, then intersect virtual-eye -> aperture rays.
    The eye and ALL aperture points must lie strictly on the same side of the
    plane; opposite-side or grazing configurations are not physical reflection.
    A (3,) point returns (3,); an (N,3) array returns (N,3).
    """
    eye, centre = _vector(eye, 'eye'), _vector(centre, 'centre')
    normal = _unit(normal, 'normal')
    points = np.asarray(aperture_vertices, dtype=float)
    single = points.shape == (3,)
    points = _points(points[None] if single else points)
    eye_distance = float((eye - centre) @ normal)
    aperture_distance = (points - centre) @ normal
    if abs(eye_distance) <= _EPS or np.any(aperture_distance * np.sign(eye_distance) <= _EPS):
        raise ValueError('eye and aperture must be strictly on the same side of the mirror')
    virtual_eye = eye - 2 * eye_distance * normal
    t = eye_distance / (eye_distance + aperture_distance)
    result = virtual_eye + t[:, None] * (points - virtual_eye)
    return result[0] if single else result


def _hull(points):
    """Indices of a counterclockwise 2D convex hull (monotone chain)."""
    order = sorted(range(len(points)), key=lambda i: tuple(points[i]))
    order = [i for k, i in enumerate(order) if k == 0 or not np.array_equal(points[i], points[order[k-1]])]

    def cross(a, b, c):
        u, v = points[b] - points[a], points[c] - points[a]
        return u[0]*v[1] - u[1]*v[0]

    def chain(indices):
        out = []
        for i in indices:
            while len(out) >= 2 and cross(out[-2], out[-1], i) <= 0:
                out.pop()
            out.append(i)
        return out
    return np.asarray(chain(order)[:-1] + chain(order[::-1])[:-1], dtype=int)


def _aperture(vertices):
    points = np.unique(_points(vertices), axis=0)
    if len(points) < 3:
        raise ValueError('aperture needs three distinct noncollinear vertices')
    origin = points.mean(0)
    _, singular, axes = np.linalg.svd(points - origin, full_matrices=False)
    if singular[1] <= max(_EPS, singular[0] * 1e-9):
        raise ValueError('aperture has zero area')
    normal = axes[2]
    if np.max(np.abs((points - origin) @ normal)) > max(1e-8, singular[0] * 1e-6):
        raise ValueError('aperture must be planar; split curved glazing into planar apertures')
    uv = (points - origin) @ axes[:2].T
    hull = _hull(uv)
    return points[hull], origin, normal, axes[:2]


def _area(poly):
    if len(poly) < 3:
        return 0.0
    return abs(float(np.sum(poly[:, 0]*np.roll(poly[:, 1], -1) -
                            poly[:, 1]*np.roll(poly[:, 0], -1)))) * .5


def _clip(poly, half):
    poly = np.asarray(poly)
    for axis, sign in ((0, 1), (0, -1), (1, 1), (1, -1)):
        output = []
        for start, end in zip(poly, np.roll(poly, -1, axis=0)):
            ds, de = sign*start[axis]-half[axis], sign*end[axis]-half[axis]
            if ds <= 0:
                output.append(start)
            if (ds <= 0) != (de <= 0):
                output.append(start + ds/(ds-de)*(end-start))
        poly = np.asarray(output, dtype=float).reshape(-1, 2)
        if not len(poly):
            break
    return poly


def evaluate_aperture(eye, centre, normal, aperture_vertices, half_size, up_hint=(0, 1, 0)):
    """Measure an EXISTING face. Area ratios use exact polygon clipping, not samples.

    `right x up == normal`; corners wind toward the eye. `centre` is the actual
    reflective plane centre, NOT a housing/stalk centre. Footprint UV is metres.
    Aperture-area coverage is backprojected to the actual glazing plane; footprint
    coverage measures the mirror-plane image instead. Both exclude occluders.
    """
    eye, centre = _vector(eye, 'eye'), _vector(centre, 'centre')
    normal = _unit(normal, 'normal')
    if (eye-centre) @ normal < 0:
        normal = -normal
    half = _half(half_size)
    aperture, origin, aperture_normal, aperture_axes = _aperture(aperture_vertices)
    right, up = _basis(normal, up_hint)
    projected = project_to_mirror(eye, centre, normal, aperture)
    footprint = (projected-centre) @ np.stack((right, up)).T
    required = np.max(np.abs(footprint), axis=0)
    clipped = _clip(footprint, half)
    footprint_area, covered_area = _area(footprint), _area(clipped)
    if footprint_area <= _EPS:
        raise ValueError('aperture projects to zero area (edge-on glazing)')
    virtual_eye = eye - 2 * ((eye-centre) @ normal) * normal
    if len(clipped):
        mirror_points = centre + clipped[:, :1]*right + clipped[:, 1:]*up
        rays = mirror_points - virtual_eye
        t = ((origin-virtual_eye) @ aperture_normal) / (rays @ aperture_normal)
        visible_aperture = virtual_eye + t[:, None]*rays
        visible_area = _area((visible_aperture-origin) @ aperture_axes.T)
    else:
        visible_area = 0.0
    aperture_area = _area((aperture-origin) @ aperture_axes.T)
    inside = np.all(np.abs(footprint) <= half + 1e-9, axis=1)
    complete_edges = inside & np.roll(inside, -1)
    shortfall = np.maximum(required-half, 0)
    signs = np.array(((-1, -1), (1, -1), (1, 1), (-1, 1)))
    corners = centre + signs[:, :1]*half[0]*right + signs[:, 1:]*half[1]*up
    return dict(normal=normal, right=right, up=up, centre=centre, half_size=half,
                corners=corners, virtual_eye=virtual_eye, aperture_vertices=aperture,
                projected_aperture=projected, projected_footprint=footprint,
                clipped_footprint=clipped, required_half_size=required,
                metrics=dict(full_coverage=bool(inside.all()),
                             aperture_area_coverage=float(np.clip(visible_area/aperture_area, 0, 1)),
                             footprint_area_coverage=float(np.clip(covered_area/footprint_area, 0, 1)),
                             vertex_coverage=float(inside.mean()),
                             complete_edge_coverage=float(complete_edges.mean()),
                             shortfall_half_size=shortfall,
                             overscan_half_size=np.maximum(half-required, 0),
                             overscan_area_fraction=float(max(0, 1-covered_area/(4*np.prod(half)))),
                             footprint_area=footprint_area, aperture_area=aperture_area,
                             eye_incidence_cosine=float((eye-centre) @ normal/np.linalg.norm(eye-centre)),
                             footprint_centre=(footprint.min(0)+footprint.max(0))*.5))


def fit_aperture(eye, centre, aperture_vertices, up_hint=(0, 1, 0), max_half_size=(.25, .075)):
    """Fit a flat, up-aligned rectangular mirror to a whole convex aperture.

    Adjust the normal until BOTH projected bounding intervals are centred at the
    fixed physical mount. This balances opposite perimeter extrema rather than
    aiming at the average rear point. No curvature, eye relocation or aperture
    cropping is used. Size is then the measured footprint bound, capped by the
    supplied housing budget. Failure retains the true footprint and shortfall.

    The damped two-angle solve is deterministic, not a global feasibility proof
    over arbitrary mirror rolls/mounts. `fit.converged` and coverage are separate:
    a balanced fit can exceed the size budget. Re-evaluate the exact face if the
    caller subsequently offsets it, rounds corners, or changes the camera eye.
    """
    eye, centre = _vector(eye, 'eye'), _vector(centre, 'centre')
    half_limit = _half(max_half_size)
    aperture, _, _, _ = _aperture(aperture_vertices)
    seed = _unit(_unit(eye-centre, 'eye-centre') +
                 _unit(aperture.mean(0)-centre, 'aperture-centre'), 'bisector')
    r0, u0 = _basis(seed, up_hint)

    def candidate(angles):
        normal = _unit(seed + angles[0]*r0 + angles[1]*u0, 'normal')
        right, up = _basis(normal, up_hint)
        points = project_to_mirror(eye, centre, normal, aperture)
        footprint = (points-centre) @ np.stack((right, up)).T
        residual = (footprint.min(0)+footprint.max(0))*.5
        return residual, footprint, normal

    angles = np.zeros(2)
    converged = False
    for iteration in range(40):
        residual, footprint, normal = candidate(angles)
        if np.max(np.abs(residual)) < 1e-9:
            converged = True
            break
        jacobian = np.empty((2, 2))
        try:
            for k in range(2):
                step = np.eye(2)[k] * 1e-6
                jacobian[:, k] = (candidate(angles+step)[0]-candidate(angles-step)[0]) / 2e-6
            delta = np.linalg.solve(jacobian, -residual)
        except (ValueError, np.linalg.LinAlgError):
            break
        # Keep each angular update modest and backtrack before crossing the plane.
        delta *= min(1., .25/max(np.linalg.norm(delta), _EPS))
        improved = False
        for power in range(16):
            trial = angles + delta * .5**power
            try:
                trial_residual = candidate(trial)[0]
            except ValueError:
                continue
            if np.linalg.norm(trial_residual) < np.linalg.norm(residual):
                angles, improved = trial, True
                break
        if not improved:
            break
    residual, footprint, normal = candidate(angles)
    converged = bool(np.max(np.abs(residual)) < 1e-9)
    required = np.max(np.abs(footprint), axis=0)
    if np.any(required <= _EPS):
        raise ValueError('aperture projects to zero area')
    result = evaluate_aperture(eye, centre, normal, aperture, np.minimum(required, half_limit), up_hint)
    result['max_half_size'] = half_limit
    result['fit'] = dict(method='balanced full-perimeter planar projection',
                         converged=converged, iterations=iteration+1,
                         global_optimum_guaranteed=False, convex_mirror=False)
    return result


def select_rear_aperture(triangles, glass_flags, normals=None, plane_tolerance=1e-4):
    """Select a connected, coplanar, rear-facing centre-spanning backlight.

    Uses only geometry and glass flags, never atlas IDs. +Z is rear, +Y is up.
    Quarter panes fail the normal-dominance or centre-span tests. Ambiguous
    multiple backlights raise rather than silently choosing a quarter window.
    The selected hull is conservative for nonconvex pane boundaries.
    """
    triangles = np.asarray(triangles, dtype=float)
    flags = np.asarray(glass_flags, dtype=bool)
    if triangles.ndim != 3 or triangles.shape[1:] != (3, 3) or flags.shape != (len(triangles),):
        raise ValueError('triangles/glass_flags shapes must be (N,3,3)/(N,)')
    if not np.isfinite(triangles).all() or not np.isfinite(plane_tolerance) or plane_tolerance <= 0:
        raise ValueError('geometry and plane tolerance must be finite; tolerance positive')
    cross = np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])
    lengths = np.linalg.norm(cross, axis=1)
    geometric = cross/np.maximum(lengths[:, None], _EPS)
    if normals is None:
        normals = geometric
    else:
        normals = np.asarray(normals, dtype=float)
        if normals.shape != (len(triangles), 3) or not np.isfinite(normals).all():
            raise ValueError('normals must be a finite (N,3) array')
        nlength = np.linalg.norm(normals, axis=1)
        normals = normals/np.maximum(nlength[:, None], _EPS)
    candidates = np.flatnonzero(flags & (lengths > _EPS) & (normals[:, 2] > .3) &
                               (normals[:, 2] > np.abs(normals[:, 0])))
    remaining, groups = set(map(int, candidates)), []
    while remaining:
        seed = min(remaining)
        remaining.remove(seed)
        group, pending = [seed], [seed]
        while pending:
            face = pending.pop()
            for other in sorted(remaining):
                same_plane = (normals[seed] @ normals[other] > .9999 and
                              np.max(np.abs((triangles[other]-triangles[seed, 0]) @ normals[seed])) <= plane_tolerance)
                distance = np.linalg.norm(triangles[face, :, None]-triangles[other, None, :], axis=2)
                shared_edge = (distance.min(axis=1) <= plane_tolerance).sum() >= 2
                if same_plane and shared_edge:
                    remaining.remove(other)
                    group.append(other)
                    pending.append(other)
        points = triangles[group].reshape(-1, 3)
        if points[:, 0].min() < 0 < points[:, 0].max():
            groups.append(group)
    if len(groups) != 1:
        raise ValueError('expected one centre-spanning rear backlight, found %d' % len(groups))
    faces = np.array(sorted(groups[0]), dtype=int)
    vertices, _, plane_normal, _ = _aperture(triangles[faces].reshape(-1, 3))
    if plane_normal[2] < 0:
        plane_normal = -plane_normal
    return dict(face_indices=faces, vertices=vertices, normal=plane_normal,
                plane_offset=float(vertices[0] @ plane_normal),
                source='connected coplanar glass, rear normal dominates lateral normal, spans x=0')
