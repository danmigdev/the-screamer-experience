"""Fit physical mirrors to verified car bodies using their own glazing and skin."""

from dataclasses import dataclass

import numpy as np

import mirror_optics as optics
import shadow_mirrors as parts


@dataclass(frozen=True)
class Style:
    # Fractions of body width, plate width, and pod length respectively.
    width: float
    aspect: float
    depth: float
    roundness: float
    sweep: float
    base: float
    cabin_aspect: float
    door_offset: float = 0.
    sill_lift: float = .94
    cabin_width: float = .124


STYLES = {
    'AUTO01.3DX': Style(.093, .407, .64, .48, .29, .41, .202),
    'AUTO02.3DX': Style(.089, .434, .73, .55, .38, .32, .196, 2.65),
    'AUTO03.3DX': Style(.096, .485, .56, .76, .23, .38, .162, cabin_width=.093),
    'AUTO04.3DX': Style(.077, .572, .52, .87, .21, .35, .236, -1.9, .74, .093),
    'AUTO05.3DX': Style(.105, .407, .58, .36, .34, .48, .188, .8, .39, .093),
    'AUTO06.3DX': Style(.076, .535, .71, .58, .11, .26, .232),
}


def style_for(car):
    member = car.name.upper() + '.3DX'
    if member not in STYLES or not car.source_pivots:
        raise ValueError('No verified mirror style for this body')
    expected = sorted(tuple(v / 256 for v in p) for p in car.source_pivots.values())
    if len(expected) != 4 or sorted(tuple(w['offset']) for w in car.wheels) != expected:
        raise ValueError('Mirror adapter requires matching original wheel pivots')
    return STYLES[member]


def windscreen(car):
    front = car.glass & (car.Nf[:, 2] < 0) & (-car.Nf[:, 2] > abs(car.Nf[:, 0]))
    points = car.T[front].reshape(-1, 3)
    if not len(points) or not points[:, 0].min() < 0 < points[:, 0].max():
        raise ValueError('Missing central windscreen')
    return points


def rear_glass(car):
    """Include shallow, rear-facing engine covers without including quarter panes."""
    try:
        return optics.select_rear_aperture(car.T, car.glass, car.Nf)['vertices']
    except ValueError:
        # A steeply raked screen can have a mostly vertical normal. Require
        # the central panes to share an edge and face aft on both sides.
        n = car.Nf
        rear = car.glass & (n[:, 2] > abs(n[:, 0])) & (n[:, 1] > 0)
        rear &= (car.T[:, :, 0].min(1) < 0) & (car.T[:, :, 0].max(1) > 0)
        if rear.any():
            # A glass roof extension can also face slightly aft. Select
            # the connected panel reaching the rearmost edge of the glass.
            rear &= car.T[:, :, 2].max(1) == car.T[rear, :, 2].max()
        faces = car.T[rear]
        if not len(faces):
            return None
        if len(faces) != 2 or len(set(map(tuple, faces[0])) & set(map(tuple, faces[1]))) != 2:
            raise ValueError('Ambiguous central backlight')
        return np.unique(faces.reshape(-1, 3), axis=0)


def cabin_aim(c3, car, eye, centre, aperture, half):
    """Balance the horizontal field, then put the sill at the lower edge."""
    fit = optics.fit_aperture(eye, centre, aperture, max_half_size=half)
    if not fit['fit']['converged']:
        raise ValueError('Mirror fit did not converge')
    low, high = -.12, .12
    for _ in range(18):
        pitch = .5 * (low + high)
        normal = fit['normal'] * np.cos(pitch) + fit['up'] * np.sin(pitch)
        points = optics.project_to_mirror(eye, centre, normal, aperture)
        up = c3.frame_from(-normal, (0, 1, 0))[1]
        if ((points - centre) @ up).min() > -1.08 * half[1]:
            low = pitch
        else:
            high = pitch
    # A raked screen can lead straight into a wing. Compare the optical
    # fit with the actual rear sightlines, favouring the road in the
    # middle rows and allowing a small strip of deck at the lower edge.
    rear = car.T[~car.glass & (car.T[:, :, 2].max(1) > eye[2])
                 & (car.T[:, :, 1].max(1) > aperture[:, 1].min() - .28)
                 & (car.T[:, :, 0].min(1) < aperture[:, 0].max())
                 & (car.T[:, :, 0].max(1) > aperture[:, 0].min())]
    if len(rear):
        pitch = np.linspace(-.06, .06, 31)
        tilt = normal * np.cos(pitch[:, None]) + up * np.sin(pitch[:, None])
        rows = np.linspace(-.94, .94, 11)
        vertical = up * np.cos(pitch[:, None]) - normal * np.sin(pitch[:, None])
        right = c3.frame_from(-normal, (0, 1, 0))[0]
        columns = np.array([-.7, 0., .7])
        points = (centre + vertical[:, None] * (half[1] * np.tile(rows, 3)[:, None])
                  + right * half[0] * np.repeat(columns, len(rows))[:, None])
        directions = c3.nrm((points - eye).reshape(-1, 3)).reshape(points.shape)
        reflected = directions - 2 * np.sum(directions * tilt[:, None], axis=2, keepdims=True) * tilt[:, None]
        origins = points + .01 * tilt[:, None]
        distances, _ = c3.ray_tris(origins.reshape(-1, 3), reflected.reshape(-1, 3), rear)
        clear = np.isinf(distances.reshape(len(pitch), 3, -1))
        elevation = reflected[:, :, 1].reshape(clear.shape)
        sight = clear * (1. - .45 * abs(rows)) * (1. - .45 * (elevation > .01))
        # A wing right across the middle is worse than seeing its edge
        # at the top even if the total open area is the same.
        mid = len(rows) // 2
        lane = clear[:, 1, mid - 1:mid + 2] @ np.array((.5, 1.8, .5))
        score = sight.mean(1).sum(1) + lane - 12 * abs(elevation[:, 1, mid] + .015)
        normal = tilt[score.argmax()]
    return optics.evaluate_aperture(eye, centre, normal, aperture, half)


def build_interior_mirror(c3, car, eye):
    style = style_for(car)
    aperture = rear_glass(car)
    if aperture is None:
        return None, dict(centre=None, status='no rear aperture')
    eye = np.asarray(eye, float)
    front = windscreen(car)
    header = front[front[:, 1] >= front[:, 1].max() - .01]
    width = min(style.cabin_width, max(.099, np.ptp(front[:, 0]) * .067))
    half = (width, width * style.cabin_aspect)
    # At the normal 16:9 camera angle, visible half-width is just under
    # the distance forward. Reserve space for yaw, pitch and the bezel.
    distance = 1.10 * (abs(eye[0]) + width + .020)
    z = min(float(np.median(header[:, 2])) - width, eye[2] - distance)
    roof = float(c3.roof_above(car, 0., z))
    mount_z = z - .02
    contact = float(c3.roof_above(car, 0., mount_z))
    if not np.isfinite([roof, contact]).all():
        raise ValueError('Missing cabin mirror attachment surface')
    slope = (roof - contact) / (z - mount_z)
    # Allow for yaw of the case under a sloping windscreen. The near
    # corner projects farther forward than the button at its centre.
    extra = max(0., .6 * width * slope - .020)
    centre = np.array((0., roof - half[1] - .027 - extra, z))
    result = cabin_aim(c3, car, eye, centre, aperture, half)
    normal = result['normal']
    mirror, report = parts.mirror_assembly(c3, centre, normal, half, (25, 27, 30),
                                          housing_margin=(.009, .006), depth=.011,
                                          setback=.014, bezel=.005)
    radius = .008
    mount = np.array((0., contact - max(.35, slope) * radius - .0003, mount_z))
    socket = centre - normal * .014 + result['up'] * half[1]
    c3.tube(mirror, [mount, socket], [radius, .006], (23, 24, 27), sides=12)
    metrics = result['metrics']
    report.update(mount=mount.tolist(), aperture_vertices=aperture.tolist(),
                  aperture_area_coverage=metrics['aperture_area_coverage'],
                  full_aperture_coverage=metrics['full_coverage'],
                  required_half_size=result['required_half_size'].tolist(),
                  coverage_scope='optical aperture only')
    return mirror, report


_GASKET_OUTLINE = (24, .66)
_GASKET_ASPECT = .54
_GASKET_INSET = .055
_STALK_START = .037


def body_mount(c3, car, side, sill, width):
    """Look inwards from the leading door corner and require an opaque outer surface."""
    origin = np.max(np.abs(car.T[:, :, 0])) + width
    axis = np.array((-side, 0., 0.))
    candidates = np.array([(side * origin, sill[1] - width * dy, sill[2] - width * dz)
                           for dz in (1.7, 1.3, .95, .6, .25, 0., -.4, -.8, -1.3, -2.)
                           for dy in (.37, .55, .75, .96, 1.15, 1.38, 1.62, 1.8)])
    depths, faces = c3.ray_tris(candidates, np.broadcast_to(axis, candidates.shape), car.T)
    half = width * style_for(car).base
    panel = car.T[~car.glass & ~car.decal & (car.pattern >> 29 == 0)]
    for p, d, i in zip(candidates, depths, faces):
        if (np.isfinite(d) and not car.glass[i] and not car.decal[i] and car.pattern[i] >> 29 == 0
                and side * car.Nf[i, 0] > .62 and origin - d > abs(sill[0]) * .85):
            point = p + axis * d
            if parts.supports_gasket(c3, panel, point, car.Nf[i], (half, half * _GASKET_ASPECT),
                                     _GASKET_OUTLINE, width * _GASKET_INSET, width * _STALK_START):
                return point, car.Nf[i]
    raise ValueError('No verified opaque mirror attachment surface')


def aim_exterior(c3, car, eye, side, centre, width):
    """Aim just below the horizon and retain a narrow strip of the rear flank."""
    rear = car.T[~car.glass & (car.T[:, :, 2].max(1) > eye[2])
                 & (side * car.T[:, :, 0].mean(1) > 0)]
    if not len(rear):
        raise ValueError('Missing rear flank')
    tail = rear[:, :, 2].max()
    distance = tail - centre[2]
    to_eye = c3.nrm(eye - centre)
    target_y = centre[1] - .014 * distance

    def aim(x):
        target = np.array((x * side, target_y, tail))
        normal = c3.nrm(to_eye + c3.nrm(target - centre))
        inner = side * c3.frame_from(-normal, (0, 1, 0))[0]
        point = centre + width * .78 * inner
        ray = optics.reflect_direction(point - eye, normal)
        t, _ = c3.ray_tris(point + .01 * normal, ray, rear)
        return normal, target, np.isfinite(t[0])

    if eye[0] == 0:
        # On the shoulders, the reflections look back over the rear wing.
        # Keep each optical axis parallel to the car to clear both endplates.
        return aim(abs(centre[0]))[:2]
    high = abs(centre[0]) + .45 * distance
    if aim(high)[2]:
        raise ValueError('Driver reflection cannot clear the flank')
    # A ray aimed deep inside the car can pass between pillars and
    # continue through the rear glass. Bracket from the clear side.
    for low in np.linspace(high, 0., 25)[1:]:
        if aim(low)[2]:
            break
        high = low
    else:
        return aim(abs(centre[0]) + .07 * distance)[:2]
    for _ in range(15):
        x = (low + high) * .5
        if aim(x)[2]:
            low = x
        else:
            high = x
    return aim(high)[:2]


def pod(c3, mesh, style, side, centre, normal, width, mount, axis, sample):
    """Closed, tapered painted shell with a welded seal, reflector and a flared foot."""
    right, up = c3.frame_from(-normal, (0., 1., 0.))[:2]
    out = -side * right
    height, depth = width * style.aspect, width * 2 * style.depth
    a, b = parts._outline(40, style.roundness)
    rubber, paint = (20, 21, 24), (255, 255, 255)
    finish = c3.PATTERN_ATLAS | c3.PATTERN_SHADE

    def ring(x, y, d, taper=0., lift=0.):
        shift = style.sweep * max(0., d)
        return (centre + out * width * (a * x - shift)
                + up * height * (b * y * (1 - taper * a) + lift * a)
                - normal * depth * (d - .26 * shift * a))

    shell = [ring(1., 1., 0.), ring(1.02, 1.04, -.012),
             ring(1.06, 1.14, -.015), ring(1.08, 1.18, -.005),
             ring(1.11, 1.24, .04), ring(1.13, 1.26, .21, .03, .04),
             ring(1.08, 1.20, .48, .07, .08), ring(.91, 1.05, .72, .11, .13),
             ring(.63, .80, .90, .15, .12), ring(.32, .47, .98, .11, .07),
             ring(.13, .20, 1., .06, .02)]
    parts._loft(c3, mesh, shell, [(1, (205, 211, 215), c3.PATTERN_MIRROR),
                                  (3, rubber, 0), (4, (60, 62, 65), 0),
                                  (len(shell) + 1, paint, finish)],
                reverse=side < 0, sample=sample)
    a, b = parts._outline(*_GASKET_OUTLINE)

    hint = (-side, 0., 0.) if abs(axis[1]) > .999 else (0., 1., 0.)

    def foot(point, direction, radius, aspect):
        u, v = c3.frame_from(-direction, hint)[:2]
        return point + width * style.base * radius * (u * a + v * aspect * b)

    gasket = [foot(mount + axis * width * d, axis, radius, _GASKET_ASPECT)
              for d, radius in ((-_GASKET_INSET, .95), (.014, 1.), (.048, .97), (.078, .89))]
    parts._loft(c3, mesh, gasket, [(1, rubber, 0), (len(gasket) + 1, rubber, 0)])
    start = mount + axis * width * _STALK_START
    end = centre - width * .56 * out - normal * .42 * depth - .45 * height * up
    direction = c3.nrm(end - start)
    stalk = [foot(start + (end - start) * t - up * width * .28 * t * (1 - t),
                  c3.nrm(axis * (1 - t) + direction * t), radius, .53)
             for t, radius in ((0., .80), (.15, .78), (.52, .66), (.80, .69), (1., .82))]
    parts._loft(c3, mesh, stalk, [(1, paint, finish), (len(stalk) + 1, paint, finish)], sample=sample)
    return dict(centre=centre.tolist(), normal=normal.tolist(), half_size=[float(width), float(height)],
                right=right.tolist(), up=up.tolist(), corners=shell[0].tolist())


def front_paint(c3, car):
    """Sample a large painted shoulder, keeping its atlas address for paint swaps."""
    paint = (car.pattern & 255) == c3.PATTERN_ATLAS
    paint &= ~car.glass & ((car.pattern >> 29) == 0) & (car.area > 1e-5)
    front = paint & (car.Nf[:, 1] > .6) & (car.T[:, :, 2].mean(1) < 0)
    ids = np.flatnonzero(front)
    if not len(ids):
        raise ValueError('Missing front paint panels')
    colours = np.array([car.texel_colour(int(i)) for i in ids])
    # A bright race number and the rear wing can occupy more area than
    # any one shaded paint tone. Group related pigments on the front deck.
    rgb = colours / np.maximum(colours.max(1, keepdims=True), 1)
    hues = (rgb * 4).round().astype(int)
    keys = hues[:, 0] * 25 + hues[:, 1] * 5 + hues[:, 2]
    weights = car.area[ids] * colours.max(1) * (1 + np.ptp(rgb, axis=1))
    chosen = keys == np.bincount(keys, weights=weights).argmax()
    face = int(ids[np.argmax(weights * chosen)])
    vertices = car.v[car.tri_v[face]]
    base, size = int(vertices['tb'][0]), int(vertices['ts'][0])
    dimensions = np.array([(size & 65535) + 1, (size >> 16) + 1])
    texel = np.floor(vertices['uv'].astype(float).mean(0) * dimensions / 256).clip(0, dimensions - 1)
    return car.texel_colour(face), dict(uv=(texel + .5) * 256 / dimensions, tb=base, ts=size)


def build_exterior_mirrors(c3, car, eye):
    style = style_for(car)
    eye = np.asarray(eye, float)
    if np.any((car.pattern & 255) == c3.PATTERN_MIRROR) or np.any((car.pattern >> 29) == 6):
        raise ValueError('Body already has exterior accessories')
    pigment, sample = front_paint(c3, car)
    windscreen(car)
    width = np.ptp(car.T[:, :, 0]) * style.width / 2
    mesh, reports = c3.Mesh(), []
    for side in (1, -1):
        sides = car.T[car.glass & (side * car.Nf[:, 0] > .5)].reshape(-1, 3)
        if not len(sides):
            raise ValueError('Missing side glazing')
        sill = sides[sides[:, 2].argmin()].copy()
        sill[2] += style.door_offset * width
        span = np.max(side * car.T[:, :, 0])
        if eye[0] == 0:
            # The canopy has a central pilot. Keep the two pods equally
            # far forward on the shoulders, within the driver's field.
            axle = min(p['offset'][2] for p in car.wheels)
            origin = np.array((side * span * .77, car.T[:, :, 1].max() + width, axle))
            direction = np.array((0., -1., 0.))
            distances, faces = c3.ray_tris(origin, direction, car.T)
            if not np.isfinite(distances[0]) or car.glass[faces[0]] or car.pattern[faces[0]] >> 29:
                raise ValueError('Missing front shoulder for the centred cockpit')
            mount, axis = origin + distances[0] * direction, car.Nf[faces[0]]
            centre = np.array((side * span, eye[1] + width * .4, axle - width * 1.6))
        else:
            mount, axis = body_mount(c3, car, side, sill, width)
            centre = np.array((side * (span + width * .91),
                               max(sill[1], mount[1]) + width * style.sill_lift,
                               mount[2] + width * .65))
        normal, target = aim_exterior(c3, car, eye, side, centre, width)
        report = pod(c3, mesh, style, side, centre, normal, width, mount, axis, sample)
        report.update(side='left' if side > 0 else 'right', driver_side=bool(side * eye[0] > 0),
                      rear_target=target.tolist(), mount=mount.tolist(), mount_normal=axis.tolist())
        reports.append(report)
    mesh.PAT = [(p & 0x1FFFFFFF) | parts.EXTERIOR_MIRROR for p in mesh.PAT]
    return mesh, dict(exterior=reports, triangles=mesh.tris(), driver_eye=eye.tolist(),
                      paint_colour=pigment.tolist())
