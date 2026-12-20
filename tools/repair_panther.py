"""Rebuild the Panther body and glazing in a standalone SCRM candidate."""

import argparse
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import body_panels
import car_body
from repair_shadow import INNER_SKIN_COLOR, LINER_COLOR
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS
import shadow_mesh as mesh

MEMBER = 'AUTO04.3DX'
REVISION = -1.


def vent(faces):
    """Make the rear vent solid while keeping both original texture charts."""
    normals = car_body.normals(faces)
    top = faces[normals[:, 1] > .5]
    bottom = faces[normals[:, 1] < -.5]
    posts = faces[abs(normals[:, 1]) <= .5]
    if not len(top) or len(posts) != 2 or not np.all(np.abs(car_body.normals(posts)[:, 0]) > .9):
        raise ValueError('Expected a rear vent with two side supports')
    # The lower chart uses opposite diagonals. Sample it by shared position,
    # then use the upper triangulation on both skins so the sheets cannot cross.
    mapping = {}
    for vertex in bottom.ravel():
        old = mapping.setdefault(tuple(vertex['pos']), vertex)
        if any(not np.array_equal(old[key], vertex[key]) for key in ('uv', 'tex_base', 'tex_size')):
            raise ValueError('Ambiguous vent mapping')
    if mapping.keys() != set(map(tuple, top['pos'].reshape(-1, 3))):
        raise ValueError('Unmatched vent charts')
    panel = mesh.solidify(top, .018, LINER_COLOR, smooth=False)
    lower = panel[len(top):2 * len(top)]
    samples = np.array([mapping[tuple(p)] for p in top['pos'][:, ::-1].reshape(-1, 3)],
                       dtype=VERTEX_DTYPE).reshape(lower.shape)
    for key in ('pattern', 'color', 'tex_base', 'tex_size', 'uv'):
        lower[key] = samples[key]
    # Seat each outward-facing fin inside the vent thickness and deck instead
    # of leaving its original top edge coincident with the painted surface.
    posts['pos'][:, :, 1] -= .009
    feet = mesh.solidify(posts, .018, LINER_COLOR, smooth=False, inside_color=LINER_COLOR)
    result = body_panels.weld_cut(np.concatenate((panel, feet)))
    car_body.closed(result)
    return result


def bonnet_row(shell, station, width, hub):
    """Conform the adjoining fenders to a new bonnet row with their own UVs."""
    panels = []
    for face in shell:
        x, y, z = face['pos'].T
        if abs(x).max() <= width and y.min() > hub and z.min() < station < z.max():
            halves = mesh.split_polygon(face, np.array((0., 0., 1.)), station)
            for polygon in halves:
                panels.extend(mesh.triangulate(polygon))
        else:
            panels.append(face)
    return car_body.stitch(np.array(panels, dtype=VERTEX_DTYPE))


def shoulders(shell, wheels):
    """Follow the swept arches at the recessed bonnet and the rear outer flares."""
    floor = shell['pos'][:, :, 1].min()
    for front in (True, False):
        pair = [(p, t) for p, t in wheels if (p[2] < 0) == front]
        axle = np.mean([p[2] for p, _ in pair])
        hub = np.mean([p[1] for p, _ in pair])
        width = min(abs(p[0]) for p, _ in pair)
        radius = max(np.linalg.norm(t[:, 1:], axis=1).max() for _, t in pair)
        tread = max(np.ptp(t[:, 0]) / 2 for _, t in pair)
        if radius <= 0 or tread <= 0 or hub + radius <= floor:
            raise ValueError('Missing tread dimensions')
        _, profile = mesh.wheel_clearance_profile(radius, tread, front, hub, floor)
        if front:
            # A second station preserves the descending nose below the headlamps.
            shell = bonnet_row(shell, axle - .4 * radius, width, hub)
        x, y, z = shell['pos'].transpose(2, 0, 1)
        zone = abs(x) < width if front else abs(x) > width
        near = zone & (y > hub) & (abs(z - axle) < radius)
        limit = np.min([(d - n[2] * (z[near] - axle)) / n[1] for n, d in profile
                        if n[0] == 0 and n[1] > 0], axis=0)
        y[near] = np.maximum(y[near], hub + limit + (.024 if front else .04))
    return shell


def rebuild(source, wheels, atlas):
    span = np.ptp([p[2] for p, _ in wheels])
    beams = source['pos'][:, :, 2].min(axis=1) < -2 * span
    flat = source['pattern'][:, 0] == 0
    backing = flat & ((source['color'][:, 0] == INNER_SKIN_COLOR) |
                      ((source['color'][:, 0] & 0xFFFFFF) == 0))
    panels = mesh.clean_triangles(source[~(beams | backing)])
    glass = (panels['pattern'][:, 0] & GLASS) != 0
    panes = {frozenset(map(tuple, p)) for p in panels['pos'][glass]}
    alpha = (panels['pattern'][:, 0] & 255) == 6
    masks = alpha & np.array([frozenset(map(tuple, p)) in panes for p in panels['pos']])
    if masks.sum() != len(panes) or {frozenset(map(tuple, p)) for p in panels['pos'][masks]} != panes:
        raise ValueError('Expected a trim mask on each pane')
    seals = body_panels.trim(panels[masks], atlas)
    rear = panels['pos'][glass, :, 2].max()
    high = max(p[1] + np.linalg.norm(t[:, 1:], axis=1).max() for p, t in wheels)
    raised = (panels['pos'][:, :, 2].min(axis=1) > rear) & (panels['pos'][:, :, 1].min(axis=1) > high)
    spoiler = vent(panels[raised])
    # Convert the fender masks to paint only where the physical wells leave metal.
    panels['pattern'][alpha] = 5 | 0x4000
    panels['color'][alpha] = 0xFFFFFFFF
    shell = panels[~(masks | raised)]
    car_body.closed(shell)
    low = shell['pos'][:, :, 1].mean(axis=1) < min(p[1] for p, _ in wheels)
    floor = low & (car_body.normals(shell)[:, 1] < -.75)
    shell['pattern'][floor] |= mesh.MATTE_TAG | np.uint32(0x4000)
    shell['color'][floor] = 0xFFFFFFFF
    body = body_panels.wheelhouses(shoulders(shell, wheels), wheels)
    return np.concatenate((body, seals, spoiler))


def repair(path, output, *, pivots, windows):
    return car_body.repair(path, output, MEMBER, REVISION, rebuild, pivots=pivots, windows=windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--extract', type=Path, required=True)
    parser.add_argument('--track', required=True)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error('Use a separate candidate path')
    pivots, windows = car_body.reference(args.extract, args.track, MEMBER)
    changed = repair(args.source, args.output, pivots=pivots, windows=windows)
    print('Wrote candidate' if changed else 'Already current, no write')


if __name__ == '__main__':
    main()
