"""Measure the rebuilt Shadow's wheel surfaces against its body and a flat road.

Use the repaired or mirror-equipped SCRM and its matching extraction.
The output is a finite set of measurements in metres at imposed suspension
and steering positions.
Run check_shadow_contacts.py separately for the moving car on real roads.
For displayed wheels, run the same simulation twice, once with --physics-trace
and once with --wheel-view-trace. Supply the first file as --trace and the
second as --wheel-view-trace. The physical file still identifies the slot.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hole_finder
import repair_shadow
from cockpit3d import PATTERN_GLASS, PATTERN_MIRROR
from shadow_mirrors import EXTERIOR_MIRROR


def dot(a, b):
    return np.einsum('...i,...i->...', a, b)


def distance_squared(a, b):
    """Minimum squared distances for matched pairs of triangles, including edge crossings."""
    best = np.full(len(a), np.inf)
    for points, faces in ((a, b), (b, a)):
        # Signed distances to the plane and to the three sides of the face.
        # The latter also hold for the orthogonal projection onto that plane.
        edges = np.roll(faces, -1, axis=1) - faces
        normal = np.cross(edges[:, 0], edges[:, 1])
        area2 = dot(normal, normal)
        plane = dot(points - faces[:, :1], normal[:, None])
        sides = dot(np.cross(normal[:, None], edges)[:, None], points[:, :, None] - faces[:, None])
        inside = np.all(sides >= 0, axis=2) & (area2[:, None] > 0)
        height2 = np.divide(plane**2, area2[:, None], out=np.full_like(plane, np.inf), where=inside)
        best = np.minimum(best, height2.min(axis=1))

        # A non-coplanar edge may pierce the middle of a face while all of
        # its endpoints are outside. Interpolate the side tests at the cut.
        i, j = np.nonzero(plane * np.roll(plane, -1, axis=1) < 0)
        k = (j + 1) % 3
        cuts = sides[i, j] * abs(plane[i, k, None]) + sides[i, k] * abs(plane[i, j, None])
        best[i[np.all(cuts >= 0, axis=1)]] = 0

        # Segment endpoints against the opposite edges also handle parallel
        # edges, coplanar containment and triangles collapsed to a line.
        rel = points[:, :, None] - faces[:, None]
        length2 = dot(edges, edges)[:, None]
        u = np.divide(dot(rel, edges[:, None]), length2, out=np.zeros(rel.shape[:-1]), where=length2 > 0)
        delta = rel - u.clip(0, 1)[..., None] * edges[:, None]
        best = np.minimum(best, dot(delta, delta).min(axis=(1, 2)))

    # Closest points interior to both segments. Reject extensions beyond an
    # endpoint. The point-to-segment tests above include the boundary.
    u = (np.roll(a, -1, axis=1) - a)[:, :, None]
    v = (np.roll(b, -1, axis=1) - b)[:, None]
    r = b[:, None] - a[:, :, None]
    n = np.cross(u, v)
    scale = dot(n, n)
    s = dot(np.cross(r, v), n)
    t = dot(np.cross(r, u), n)
    valid = (scale > 0) & (s >= 0) & (s <= scale) & (t >= 0) & (t <= scale)
    d2 = np.divide(dot(r, n)**2, scale, out=np.full_like(scale, np.inf), where=valid)
    return np.minimum(best, d2.min(axis=(1, 2)))


def mesh(triangles):
    a = np.asarray(triangles, dtype=float)
    if a.ndim != 3 or a.shape[1:] != (3, 3) or not len(a) or not np.isfinite(a).all():
        raise ValueError('Expected finite, non-empty triangle geometry')
    return a


class Body:
    """Bound the search by a known vertex pair. Reuse the stationary mesh between poses."""

    def __init__(self, triangles):
        self.tri = mesh(triangles)
        self.vertices = cKDTree(self.tri.reshape(-1, 3))
        self.low = self.tri.min(axis=1)
        self.high = self.tri.max(axis=1)

    def closest(self, triangles):
        wheel = mesh(triangles)
        bound = self.vertices.query(wheel.reshape(-1, 3))[0].min() + 1e-10
        low = wheel.min(axis=1)
        high = wheel.max(axis=1)
        near = np.flatnonzero(np.all((self.low <= high.max(axis=0) + bound)
                                    & (self.high >= low.min(axis=0) - bound), axis=1))
        # Bounding spheres around the wheel faces are used only to discard
        # impossible pairs. Final distances use complete triangles.
        mid = (low + high) / 2
        radius = np.linalg.norm(high - low, axis=1).max() / 2
        tree = cKDTree(mid)
        best = (np.inf, None, None)
        for start in range(0, len(near), 256):
            subset = near[start:start + 256]
            lo, hi = self.low[subset], self.high[subset]
            hits = tree.query_ball_point((lo + hi) / 2, np.linalg.norm(hi - lo, axis=1) / 2 + radius + bound)
            j = np.concatenate(hits).astype(int)
            if not len(j):
                continue
            i = np.repeat(subset, list(map(len, hits)))
            delta = np.maximum(0, np.maximum(self.low[i] - high[j], low[j] - self.high[i]))
            keep = dot(delta, delta) <= bound**2
            i, j = i[keep], j[keep]
            if len(i):
                d2 = distance_squared(self.tri[i], wheel[j])
                k = np.argmin(d2)
                if d2[k] < best[0]:
                    best = (float(d2[k]), int(i[k]), int(j[k]))
                    bound = math.sqrt(best[0]) + 1e-10
                    if best[0] == 0:
                        break
        if not np.isfinite(best[0]):
            raise ValueError('No valid surface pair')
        return math.sqrt(best[0]), best[1], best[2]


def check_body_faces(faces, mirrored):
    """The renderer draws the shell, windows and attached pods, never the rigid proxy."""
    pattern = faces['pattern']
    glass = (pattern & PATTERN_GLASS) != 0
    tag = pattern >> 29
    pod = tag == (EXTERIOR_MIRROR >> 29)
    plate = (pattern & 255) == PATTERN_MIRROR
    if any((flag != flag[:, :1]).any() for flag in (glass, tag, plate)):
        raise ValueError('Mixed body surface tags on one triangle')
    if not glass.any() or not ((tag == 0) & ~glass).any() or tag[glass].any():
        raise ValueError('Missing or invalid body and window glass')
    if (plate & ~pod).any() or mirrored != pod.any():
        raise ValueError('Exterior mirror tags disagree with body revision')
    if mirrored:
        x = faces['pos'][:, :, 0]
        for side in (-1, 1):
            attached = pod[:, 0] & (side * x > 0).all(axis=1)
            if not (attached & plate[:, 0]).any() or not (attached & ~plate[:, 0]).any():
                raise ValueError('Each side needs a mirror housing and reflector')


def load_shadow(path, extract, track):
    scrm = hole_finder.Scrm(path)
    parts = [[p['name'].encode(), p['start'], p['count'], p['kind'], p['owner'],
              *p['offset'], p['radius']] for p in scrm.parts]
    bodies = [p for p in parts if p[0] == b'auto00' and p[3] == 1]
    pivots = repair_shadow.source_pivots(extract, track)
    if (len(bodies) != 1 or bodies[0][8] not in repair_shadow.CURRENT_REVISIONS
            or bodies[0][4] >= 16
            or any(not np.isfinite(p[5:9]).all() for p in parts
                   if p[4] == bodies[0][4] and p[3] in (2, 3))
            or not repair_shadow.is_shadow(parts, bodies[0], pivots)):
        raise ValueError('Expected the current Shadow repair and matching extraction')
    wheels = {}
    body = None
    contacts = False
    ranges = []
    for p in scrm.parts:
        if p['owner'] != bodies[0][4] or p['kind'] not in (1, 2, 3, repair_shadow.CONTACT_KIND):
            continue
        start, count = p['start'], p['count']
        end = start + count
        if (not count or start % 3 or count % 3 or end > len(scrm.I)
                or any(start < b and a < end for a, b in ranges)):
            raise ValueError('Invalid or overlapping Shadow index ranges')
        ranges.append((start, end))
        indices = scrm.tris(p)
        if indices.max() >= len(scrm.V):
            raise ValueError('Invalid Shadow vertex index')
        faces = scrm.V[indices]
        if p['kind'] == repair_shadow.CONTACT_KIND:
            # The mirror stage relocates only the visible body. The contact
            # range can now precede it, but retains the original repair tag.
            if (contacts or body is None or p['radius'] != repair_shadow.REVISION or any(p['offset'])
                    or faces['pattern'].any() or not np.isfinite(faces['pos']).all()):
                raise ValueError('Invalid Shadow contact shell')
            contacts = True
            continue
        triangles = mesh(faces['pos'])
        if p['kind'] == 1:
            if body is not None or any(p['offset']):
                raise ValueError('Duplicate or displaced body')
            check_body_faces(faces, p['radius'] == repair_shadow.MIRROR_REVISION)
            body = Body(triangles)
            continue
        pivot = tuple(p['offset'])
        pattern = faces['pattern']
        if (p['radius'] <= 0 or (pattern & PATTERN_GLASS).any() or ((pattern & 255) == PATTERN_MIRROR).any()
                or ((pattern >> 29) == (EXTERIOR_MIRROR >> 29)).any()):
            raise ValueError('Invalid wheel radius or surface')
        parts_at_pivot = wheels.setdefault(pivot, {})
        if p['kind'] in parts_at_pivot:
            raise ValueError('Duplicate wheel part')
        parts_at_pivot[p['kind']] = triangles
    if not contacts:
        raise ValueError('Missing Shadow contact shell')
    if len(wheels) != 4 or any(set(pair) != {2, 3} for pair in wheels.values()):
        raise ValueError('Each corner needs one tyre and a spinning hub at the same pivot')
    return body, wheels


def pose(tyre, hub, pivot, steer, travel, spin):
    # ScreamerScene::Update rotates the hub about the axle before steering.
    # The tyre stays fixed in roll. The road is level under all four wheels.
    angle = steer if pivot[2] < 0 else 0
    c, s = math.cos(angle), math.sin(angle)
    turn = np.array(((c, 0, -s), (0, 1, 0), (s, 0, c)))
    c, s = math.cos(spin), math.sin(spin)
    roll = np.array(((1, 0, 0), (0, c, s), (0, -s, c)))
    centre = np.asarray(pivot) + (0, travel, 0)
    return tyre @ turn + centre, hub @ roll @ turn + centre


def sweep(body, wheels, spins):
    # The wider lock is used by scene drivers. ClassicCore::SteerLock peaks
    # at 18 degrees. Travel limits come from ScreamerSuspension.cpp.
    classic = math.radians(18)
    for pivot, parts in wheels.items():
        name = ('F' if pivot[2] < 0 else 'R') + ('L' if pivot[0] > 0 else 'R')
        tyre, hub = parts[2], parts[3]
        # BuildSuspension uses the largest tread radius in float32. At
        # full contact this is the wheel centre height over the road. The
        # imposed travel moves the body relative to the supported tyres.
        yz = tyre[:, :, 1:].astype(np.float32)
        radius = float(np.sqrt((yz * yz).sum(axis=2)).max())
        for travel in (-.12, 0., .08):
            for steer in ((-.55, -classic, 0., classic, .55) if pivot[2] < 0 else (0.,)):
                for index in range(spins):
                    spin = 2 * math.pi * index / spins
                    tread, disc = pose(tyre, hub, pivot, steer, travel, spin)
                    if index == 0:
                        tread_dist = body.closest(tread)
                    hub_dist = body.closest(disc)
                    hit = min(tread_dist, hub_dist)
                    yield dict(corner=name, steer_rad=steer, travel_m=travel, spin_rad=spin,
                               tyre_body_m=tread_dist[0], hub_body_m=hub_dist[0], wheel_body_m=hit[0],
                               body_triangle=hit[1], part='tyre' if hit == tread_dist else 'hub',
                               wheel_triangle=hit[2],
                               tyre_road_m=float(tread[:, :, 1].min() - pivot[1] - travel + radius))


def tyre_in_body(tyre, pivot, center, axes, origin, body, steer, displayed=None):
    """The trace records world-space wheel centres and the actual drawn body."""
    # The original models face -Z. Convert from model to chassis by the
    # same half turn as ScreamerScene. Check the slot against the pivots.
    basis = axes * np.array([[-1], [1], [-1]])
    x, _, z = (center - origin) @ np.linalg.inv(basis)
    if abs(x - pivot[0]) > .001 or abs(z - pivot[2]) > .001:
        raise ValueError('Trace slot does not match the model pivots')
    if displayed is not None:
        center = displayed
    angle = steer if pivot[2] < 0 else 0
    c, s = math.cos(angle), math.sin(angle)
    turn = np.array(((c, 0, -s), (0, 1, 0), (s, 0, c)))
    return (tyre @ turn @ basis + center - body[3]) @ np.linalg.inv(body[:3])


def paired_view(trace, view, slot):
    """Keep the simulated pose fixed while checking the displayed wheels and shell."""
    if (trace['idx'] != view['idx'] or trace['d'].shape != view['d'].shape
            or not np.array_equal(trace['t'], view['t'])):
        raise ValueError('Wheel view must match the physics trace format, grid and timing')
    physical = trace['d'][:, slot]
    shown = view['d'][:, slot]
    if not np.isfinite(shown).all():
        raise ValueError('Invalid wheel view pose')
    centres = {f't{i}{k}' for i in (0, 1) for k in 'xyz'}
    allowed = {'carPen', 'carPenWith', 'wallPen'}
    allowed.update(f't{i}{k}' for i in range(4) for k in ('x', 'y', 'z', 'ground', 'step', 'ny', 'pen'))
    shell = {f'b{i}{j}' for i in range(4) for j in range(3)}
    changed = {k for k, j in trace['idx'].items() if not np.array_equal(physical[:, j], shown[:, j])}
    if changed - allowed - shell:
        raise ValueError('Wheel view has a different simulation pose')
    if not changed & centres:
        raise ValueError('No front wheel movement between traces for this slot')
    # A classic kerb can lift a rear wheel along chassis up and take the
    # shell with it. A rear wheel cannot move sideways or change its
    # road reading while its centre is unchanged.
    def columns(prefix):
        return [trace['idx'][prefix + c] for c in 'xyz']

    if changed & shell or any(k[:2] in ('t2', 't3') for k in changed):
        up = physical[:, columns('u')]
        lifted = np.zeros(len(up), dtype=bool)
        for i in range(4):
            if not any(k.startswith(f't{i}') for k in changed):
                continue
            indices = columns(f't{i}')
            delta = shown[:, indices] - physical[:, indices]
            rise = dot(delta, up)
            if i >= 2:
                if np.any(rise < 0) or np.any(np.linalg.norm(np.cross(delta, up), axis=1) > .001):
                    raise ValueError('Rear wheel moved off its suspension axis')
                fixed = rise == 0
                if any(np.any(physical[fixed, j] != shown[fixed, j])
                       for k, j in trace['idx'].items() if k.startswith(f't{i}')):
                    raise ValueError('Rear wheel measurement changed without a lift')
            lifted |= rise > 0
        if any(np.any(physical[~lifted, j] != shown[~lifted, j]) for k, j in trace['idx'].items() if k in shell):
            raise ValueError('Wheel view changed the shell without lifting a wheel')
    return shown


def recorded(body, wheels, path, slot, samples, view_path=None):
    """Check selected trace frames. Spin phase is absent so only the tyre is recoverable."""
    from physics import ptrace
    trace = ptrace.load(path)
    if not 0 <= slot < trace['cars']:
        raise ValueError('Slot outside physics trace')
    view = paired_view(trace, ptrace.load(view_path), slot) if view_path else None
    for frame in samples:
        if not 0 <= frame < len(trace['t']):
            raise ValueError('Sample outside physics trace')
        values = trace['d'][frame, slot]
        if not np.isfinite(values).all():
            raise ValueError('Invalid pose')
        def read(keys):
            return np.array([values[trace['idx'][k]] for k in keys], dtype=float)
        origin = read('p' + k for k in 'xyz')
        axes = read(a + k for a in 'ruf' for k in 'xyz').reshape(3, 3)
        measured = values if view is None else view[frame]
        transform = np.array([measured[trace['idx'][f'b{i}{j}']] for i in range(4) for j in range(3)],
                             dtype=float).reshape(4, 3)
        steer = float(values[trace['idx']['steer']])
        for pivot, parts in wheels.items():
            i = (0 if pivot[2] < 0 else 2) + (0 if pivot[0] > 0 else 1)
            center = read(f't{i}' + k for k in 'xyz')
            displayed = None if view is None else measured[[trace['idx'][f't{i}{k}'] for k in 'xyz']]
            placed = tyre_in_body(parts[2], pivot, center, axes, origin, transform, steer, displayed)
            distance, surface, wheel = body.closest(placed)
            yield dict(frame=frame, slot=slot, corner=('FL', 'FR', 'RL', 'RR')[i], steer_rad=steer,
                       tyre_body_m=distance, body_triangle=surface, wheel_triangle=wheel,
                       tyre_road_m=-float(measured[trace['idx'][f't{i}pen']]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--extract', type=Path, required=True)
    parser.add_argument('--track', required=True)
    parser.add_argument('--spins', type=int, default=5, help='phases per full hub turn')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--trace', type=Path, help='measure indicated physics trace samples instead of the flat rig')
    parser.add_argument('--wheel-view-trace', type=Path, help='measure displayed positions from a matching run')
    parser.add_argument('--slot', type=int, help='runtime slot occupied by this model')
    parser.add_argument('--sample', type=int, action='append', help='zero-based trace frame, repeatable')
    args = parser.parse_args()
    given = (args.trace is not None, args.slot is not None, args.sample is not None)
    if (any(given) or args.wheel_view_trace) and not all(given):
        parser.error('Supply --trace, --slot and --sample together')
    if args.spins < 1:
        parser.error('Expected at least one spin phase')
    if args.out.exists():
        parser.error('Use a new report path')
    hole_finder.below_normal_priority()
    with args.file.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    model = load_shadow(args.file, args.extract, args.track)
    if args.trace:
        rows = list(recorded(*model, args.trace, args.slot, args.sample, args.wheel_view_trace))
        # As in check_shadow_contacts.py, road measurements here include
        # solver margins and world-space float error.
        field, road_limit = 'tyre_body_m', .002
    else:
        rows = list(sweep(*model, args.spins))
        field, road_limit = 'wheel_body_m', 1e-6
    # A sub-micrometre gap is ambiguous at the precision of the stored mesh.
    findings = [i for i, row in enumerate(rows) if row[field] <= 1e-6 or row['tyre_road_m'] < -road_limit]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open('x', encoding='utf-8') as f:
        report = dict(sha256=digest, poses=rows, findings=findings)
        if args.wheel_view_trace:
            report['displayed_wheels'] = True
        json.dump(report, f, indent=2)
    print(f'{len(rows)} wheel poses, {len(findings)} findings')
    return int(bool(findings))


if __name__ == '__main__':
    raise SystemExit(main())
