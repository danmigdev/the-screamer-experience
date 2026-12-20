"""Rebuild the Hammer body and glazing in a standalone SCRM candidate."""

import argparse
from collections import defaultdict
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

MEMBER = 'AUTO02.3DX'
REVISION = -1.


def charts(triangles):
    """Group by atlas key, the same identifier used for the alternate paint."""
    groups = defaultdict(list)
    for i, key in enumerate(zip(triangles['tex_base'][:, 0], triangles['tex_size'][:, 0])):
        groups[key].append(i)
    return groups.values()


def wing_panels(triangles, glass):
    """Two pairs of charts behind the windows cover the foil and the uprights."""
    pairs = defaultdict(list)
    for ids in charts(triangles):
        points = triangles['pos'][ids].reshape(-1, 3)
        if points[:, 2].min() > glass['pos'][:, :, 2].max():
            pairs[frozenset(map(tuple, points))].append(ids)
    paired = [pair[0] + pair[1] for pair in pairs.values() if len(pair) == 2]
    if len(paired) != 2:
        raise ValueError('Expected paired foil and wing supports')
    return np.concatenate(paired)


def wing(plates):
    """Give the foil, end plates and posts thickness without changing their artwork."""
    normals = car_body.normals(plates)
    dominant = np.argmax(abs(normals), axis=1)
    pieces = []
    for axis in (0, 1):
        panel = plates[dominant == axis]
        if not len(panel):
            raise ValueError('Missing wing face')
        side = np.sign(normals[dominant == axis, axis])
        # The two skins have different diagonals. Only the boundary must agree.
        front = car_body.edges(panel[side > 0])
        back = car_body.edges(panel[side < 0])
        rim = {(a, b) for a, b in front if (b, a) not in front}
        if not rim or rim != {(b, a) for a, b in back if (b, a) not in back}:
            raise ValueError('Unpaired wing perimeter')
        bottom = panel['pos'][side < 0].reshape(-1, 3)
        panel['pos'][:, :, axis] += side[:, None] * .009
        upper = panel[side > 0]
        lower = dict(zip(map(tuple, bottom), panel['pos'][side < 0].reshape(-1, 3)))
        returns = []
        for a, b in sorted(rim):
            i, j = front[a, b]
            start, end = upper[i, j], upper[i, (j + 1) % 3]
            low, high = start.copy(), end.copy()
            low['pos'], high['pos'] = lower[a], lower[b]
            returns.extend(([end, start, low], [end, low, high]))
        pieces.extend((panel, np.array(returns, dtype=VERTEX_DTYPE)))
    result = np.concatenate(pieces)
    car_body.closed(result)
    return result


def fit_masks(masks, glass):
    """The side glass and trim triangulate one curved quad along opposite diagonals.

    Split both mask triangles at the crossing. Evaluate position on the glass
    diagonal and UV on the mask diagonal to keep the printed seal on the pane.
    """
    panes = {frozenset(map(tuple, p)) for p in glass['pos']}
    edges = car_body.edges(masks)
    split = {}
    for (a, b), (i, j) in edges.items():
        if (b, a) not in edges or a > b:
            continue
        k, l = edges[b, a]
        u = tuple(masks['pos'][i, (j + 2) % 3])
        v = tuple(masks['pos'][k, (l + 2) % 3])
        if frozenset((a, u, v)) not in panes or frozenset((b, u, v)) not in panes:
            continue
        directions = np.column_stack((np.subtract(b, a), np.subtract(u, v))).astype(float)
        t, r = np.linalg.lstsq(directions, np.subtract(u, a), rcond=None)[0]
        if not (0 < t < 1 and 0 < r < 1):
            raise ValueError('Window diagonals do not cross')
        point = np.array(u) * (1 - r) + np.array(v) * r
        if np.linalg.norm(point - (np.array(a) + t * directions[:, 0])) < 1e-6:
            continue
        if i in split or k in split:
            raise ValueError('Ambiguous window diagonals')
        split[i] = j, t, point
        split[k] = l, 1 - t, point
    pieces = []
    for i, face in enumerate(masks):
        if i not in split:
            pieces.append(face)
            continue
        j, t, point = split[i]
        a, b, tip = np.roll(face, -j)
        mid = mesh.interpolate(a, b, t)
        mid['pos'] = point
        pieces.extend(([a, mid, tip], [mid, b, tip]))
    return np.array(pieces, dtype=VERTEX_DTYPE)


def rebuild(source, wheels, atlas):
    span = np.ptp([pivot[2] for pivot, _ in wheels])
    beams = source['pos'][:, :, 2].min(axis=1) < -2 * span
    flat = source['pattern'][:, 0] == 0
    inner = flat & (source['color'][:, 0] == INNER_SKIN_COLOR)
    dark = flat & ((source['color'][:, 0] & 0xFFFFFF) == 0)
    panels = mesh.clean_triangles(source[~(beams | inner | dark)])
    glazed = (panels['pattern'][:, 0] & GLASS) != 0
    glass = panels[glazed]
    spoiler = wing_panels(panels, glass)
    corners = set(map(tuple, glass['pos'].reshape(-1, 3)))
    panes = {frozenset(map(tuple, p)) for p in glass['pos']}
    faces = [frozenset(map(tuple, p)) for p in panels['pos']]
    alpha = (panels['pattern'][:, 0] & 255) == 6
    masks = np.zeros(len(panels), dtype=bool)
    for ids in charts(panels):
        if any(alpha[i] and faces[i] <= corners for i in ids):
            masks[ids] = True
    masks &= alpha
    if not masks.any():
        raise ValueError('Missing glazing masks')
    trim = fit_masks(panels[masks], glass)
    # Separate charts touch at roof corners only. Thickening them as a single
    # surface makes four different seal returns share one vertical edge.
    seals = [body_panels.trim(trim[ids], atlas) for ids in charts(trim)]
    keep = ~masks & (glazed | np.array([face not in panes for face in faces]))
    keep[spoiler] = False
    sheet = panels[keep].copy()
    fenders = alpha[keep]
    sheet['pattern'][fenders] = 5 | 0x4000
    sheet['color'][fenders] = 0xFFFFFFFF

    # Only the recessed intake walls share every corner with the body.
    # Isolated boards directly behind the wheel cut-outs are obsolete.
    vertices = set(map(tuple, sheet['pos'].reshape(-1, 3)))
    intake = source[dark & ~beams]
    walls = [f for f in intake['pos'] if all(tuple(p) in vertices for p in f)]
    shell = car_body.stitch(np.concatenate((sheet, mesh.solid_faces(walls, LINER_COLOR))))
    normals = car_body.normals(shell)
    low = shell['pos'][:, :, 1].mean(axis=1) < min(pivot[1] for pivot, _ in wheels)
    floor = low & (normals[:, 1] < -.75)
    shell['pattern'][floor] |= mesh.MATTE_TAG | np.uint32(0x4000)
    shell['color'][floor] = 0xFFFFFFFF
    body = body_panels.wheelhouses(shell, wheels)
    return np.concatenate([body, *seals, wing(panels[spoiler])])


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
