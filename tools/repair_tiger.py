"""Close the Tiger's body in a private SCRM candidate, keeping both original liveries."""

import argparse
from collections import Counter
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_body
from body_panels import trim, wheelhouses
from repair_shadow import INNER_SKIN_COLOR
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS
import shadow_mesh as mesh

MEMBER = 'AUTO01.3DX'
REVISION = -1.


def wing(triangles):
    """The rear aerofoil and uprights share two opposed charts with different diagonals."""
    materials = {}
    for key in sorted(set(zip(triangles['tex_base'][:, 0], triangles['tex_size'][:, 0]))):
        selected = (triangles['tex_base'][:, 0] == key[0]) & (triangles['tex_size'][:, 0] == key[1])
        points = frozenset(map(tuple, triangles['pos'][selected].reshape(-1, 3)))
        if min(p[2] for p in points) > 0:
            materials.setdefault(points, []).append(selected)
    matches = [pair for pair in materials.values() if len(pair) == 2]
    if len(matches) != 1:
        raise ValueError('Expected paired rear wing surfaces')
    outer = matches[0][0] | matches[0][1]
    plates = triangles[outer]
    n = car_body.normals(plates)
    horizontal = np.abs(n[:, 1]) > np.abs(n[:, 0])
    solids = []
    for axis, select in ((1, horizontal), (0, ~horizontal)):
        panel = plates[select]
        if not len(panel):
            raise ValueError('Missing wing foil or upright')
        direction = n[select, axis] > 0
        front, back = panel[direction].copy(), panel[~direction].copy()
        edges, opposite = car_body.edges(front), car_body.edges(back)
        # Separate the two original skins and carry the paint around the edge.
        front['pos'][:, :, axis] += .01
        back['pos'][:, :, axis] -= .01
        returns = []
        for (a, b), (i, j) in edges.items():
            if (b, a) in edges:
                continue
            if (b, a) not in opposite:
                raise ValueError('Unmatched wing edge')
            start, end = front[i, j], front[i, (j + 1) % 3]
            k, l = opposite[b, a]
            low, high = start.copy(), end.copy()
            low['pos'], high['pos'] = back[k, (l + 1) % 3]['pos'], back[k, l]['pos']
            returns.extend(((end, start, low), (end, low, high)))
        closed = np.concatenate((front, back, np.asarray([list(f) for f in returns], dtype=VERTEX_DTYPE)))
        car_body.closed(closed)
        solids.append(closed)
    return triangles[~outer], np.concatenate(solids)


def remove_flaps(triangles):
    """A hidden triangular tab by each sill has a loose edge opposite a triple join."""
    keys = [[tuple(sorted((p[i], p[(i + 1) % 3]))) for i in range(3)]
            for p in (list(map(tuple, tri)) for tri in triangles['pos'])]
    counts = Counter(k for row in keys for k in row)
    drop = [sorted(counts[k] for k in row) == [1, 2, 3] for row in keys]
    # The loose tab collapses onto a single line of the side panel texture.
    # A legitimate end panel may share the same edge counts but has a UV area.
    line = np.linalg.det(triangles['uv'][:, 1:] - triangles['uv'][:, :1]) == 0
    return triangles[~(drop & line)]


def rebuild(source, wheels, atlas):
    axle_span = np.ptp([pivot[2] for pivot, _ in wheels])
    # Night layouts carry projected cones extending several wheelbases ahead.
    beams = np.min(source['pos'][:, :, 2], axis=1) < -axle_span * 2
    flat = source['pattern'][:, 0] == 0
    boards = flat & ((source['color'][:, 0] & 0xFFFFFF) == 0)
    inner = flat & (source['color'][:, 0] == INNER_SKIN_COLOR)
    triangles = mesh.clean_triangles(source[~(beams | boards | inner)])
    shell, spoiler = wing(triangles)
    glass = (shell['pattern'][:, 0] & GLASS) != 0
    panes = {frozenset(map(tuple, f)) for f in shell['pos'][glass]}
    alpha = (shell['pattern'][:, 0] & 255) == 6
    overlays = alpha & np.array([frozenset(map(tuple, f)) in panes for f in shell['pos']])
    seals = trim(shell[overlays], atlas)
    # The aperture will be geometric. Retain the fender's tile, UVs and paint key.
    fenders = alpha & ~overlays
    shell['pattern'][fenders] = 5 | 0x4000
    shell['color'][fenders] = 0xFFFFFFFF
    shell = car_body.stitch(remove_flaps(shell[~overlays]))
    normal = car_body.normals(shell)
    floor = (normal[:, 1] < -.75) & (shell['pos'][:, :, 1].mean(axis=1) < min(p[1] for p, _ in wheels))
    shell['pattern'][floor] |= mesh.MATTE_TAG
    textured = floor & ((shell['pattern'][:, 0] & 255) == 5)
    shell['pattern'][textured] |= 0x4000
    shell['color'][textured] = 0xFFFFFFFF
    body = wheelhouses(shell, wheels)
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
