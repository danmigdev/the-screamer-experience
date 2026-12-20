"""Rebuild the Yankee body and glazing in a standalone SCRM candidate."""

import argparse
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import body_panels
import car_body
from repair_shadow import INNER_SKIN_COLOR
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS
import shadow_mesh as mesh

MEMBER = 'AUTO05.3DX'
REVISION = -1.


def split_bonnet(shell, station, belt):
    """Split only the long upper panels and interpolate both charts at their seams."""
    pieces = []
    for face in shell:
        _, y, z = face['pos'].T
        if y.min() > belt and z.min() < station < z.max():
            for polygon in mesh.split_polygon(face, np.array((0., 0., 1.)), station):
                pieces.extend(mesh.triangulate(polygon))
        else:
            pieces.append(face)
    return car_body.stitch(np.array(pieces, dtype=VERTEX_DTYPE))


def raise_shoulders(shell, height):
    """Keep the painted stripe level while rounding the metal over the tyres.

    The side skins map height and longitudinal position to a row in the
    paint chart. Fit that relationship per side to the original UV samples.
    Change only the vertical texture coordinate of moved side vertices.
    """
    x, y, z = shell['pos'].transpose(2, 0, 1)
    v = shell['uv'][:, :, 1]
    fenders = (shell['pattern'] & 255) == 6
    for side in (-1, 1):
        area = fenders & (x * side > 0)
        moved = area & (height > y)
        if not moved.any():
            continue
        samples = np.unique(np.column_stack((y[area], z[area], v[area])), axis=0)
        basis = np.column_stack((samples[:, :2], np.ones(len(samples))))
        row, _, rank, _ = np.linalg.lstsq(basis, samples[:, 2], rcond=None)
        if rank != 3:
            raise ValueError('Insufficient fender UV samples')
        mapped = row[0] * height[moved] + row[1] * z[moved] + row[2]
        v[moved] = np.clip(mapped, samples[:, 2].min(), samples[:, 2].max())
    y[:] = np.maximum(y, height)


def shoulders(shell, wheels):
    """The front fenders have a lower beltline above the hubs. Keep it in place."""
    floor = shell['pos'][:, :, 1].min()
    for front in (True, False):
        pair = [(p, t) for p, t in wheels if (p[2] < 0) == front]
        axle = np.mean([p[2] for p, _ in pair])
        hub = np.mean([p[1] for p, _ in pair])
        radius = max(np.linalg.norm(t[:, 1:], axis=1).max() for _, t in pair)
        tread = max(np.ptp(t[:, 0]) / 2 for _, t in pair)
        if radius <= 0 or tread <= 0 or hub + radius <= floor:
            raise ValueError('Missing tread dimensions')
        _, profile = mesh.wheel_clearance_profile(radius, tread, front, hub, floor)
        belt = hub + .67 * radius
        if front:
            shell = split_bonnet(shell, axle - .42 * radius, belt)
        x, y, z = shell['pos'].transpose(2, 0, 1)
        near = (abs(z - axle) < radius) & (y > belt)
        limit = np.min([(d - n[2] * (z[near] - axle)) / n[1] for n, d in profile
                        if n[0] == 0 and n[1] > 0], axis=0)
        height = y.copy()
        height[near] = hub + limit + (.028 if front else .06)
        raise_shoulders(shell, height)
        if front:
            # The bonnet narrows toward the nose. Keep its outer crease
            # just beyond the tread, including on an asymmetric axle.
            for pivot, tyre in pair:
                side = np.sign(pivot[0])
                reach = np.linalg.norm(tyre[:, 1:], axis=1).max()
                upper = (abs(z - pivot[2]) < reach) & (y > pivot[1] + .67 * reach)
                edge = upper & (x * side > abs(pivot[0]))
                lip = abs(pivot[0]) + (side * tyre[:, 0]).max() + .02
                x[edge] = side * np.maximum(x[edge] * side, lip)
    return shell


def align_bonnet(body, axle):
    """Continue the paint scale of the front edge over the widened shoulders.

    The pointed nose has a transverse seam immediately behind the lamps.
    Preserve the whole nose and every longitudinal coordinate. Above the
    wheels a single cross-car scale keeps both liveries straight, regardless
    of how often the panel is split to fit a wheelhouse.
    """
    x, _, z = body['pos'].astype(float).transpose(2, 0, 1)
    top = ((body['pattern'][:, 0] == 5) & (z.max(1) < 0)
           & (car_body.normals(body)[:, 1] > .8))
    centre = (x.min(1) < 0) & (x.max(1) > 0)
    cross = top & centre & (z.min(1) <= axle) & (z.max(1) >= axle)
    base, size = body['tex_base'][:, 0], body['tex_size'][:, 0]
    keys = np.unique(np.column_stack((base[cross], size[cross])), axis=0)
    if len(keys) != 1:
        return
    panel = top & (base == keys[0, 0]) & (size == keys[0, 1])
    nose = np.flatnonzero(panel & centre & (z.min(1) == z[panel].min()))
    if len(nose) != 1:
        return
    i = nose[0]
    left, right = x[i].argmin(), x[i].argmax()
    seam = z[i, left]
    if seam != z[i, right] or seam >= axle or abs(x[i, z[i].argmin()]) > 1e-5:
        return
    u = body['uv'][:, :, 0]
    scale = (u[i, right] - u[i, left]) / (x[i, right] - x[i, left])
    behind = panel[:, None] & (z > seam)
    mapped = u[i, left] + (x[behind] - x[i, left]) * scale
    if scale > 0 and np.all((mapped >= u[panel].min()) & (mapped <= u[panel].max())):
        u[behind] = mapped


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
        raise ValueError('Expected one trim mask for each pane')
    seals = body_panels.trim(panels[masks], atlas)
    # The long rear deck edge spans the glass and both adjoining side panels.
    shell = shoulders(car_body.stitch(panels[~masks]), wheels)
    fenders = (shell['pattern'][:, 0] & 255) == 6
    shell['pattern'][fenders] = 5 | 0x4000
    shell['color'][fenders] = 0xFFFFFFFF
    low = shell['pos'][:, :, 1].mean(axis=1) < min(p[1] for p, _ in wheels)
    floor = low & (car_body.normals(shell)[:, 1] < -.75)
    shell['pattern'][floor] |= mesh.MATTE_TAG | np.uint32(0x4000)
    shell['color'][floor] = 0xFFFFFFFF
    body = body_panels.wheelhouses(shell, wheels, lift_front=False)
    align_bonnet(body, np.mean([p[2] for p, _ in wheels if p[2] < 0]))
    return np.concatenate((body, seals))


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
