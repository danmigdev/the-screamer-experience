"""Rebuild the Bullet's body and central canopy in a separate SCRM candidate."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import body_panels
import car_body
from repair_shadow import INNER_SKIN_COLOR, LINER_COLOR
import s1_drive_data
from shadow_glazing import GLASS, UNITS_PER_METRE
import shadow_mesh as mesh

MEMBER = 'AUTO06.3DX'
REVISION = -1.


def reference(extract, track):
    pivots, windows = car_body.reference(extract, track, MEMBER)
    cars = s1_drive_data.parse_cars((Path(extract) / 'GEN' / 'CARS.DTR').read_text(encoding='latin-1'))
    model = int(Path(MEMBER).stem.removeprefix('AUTO'))
    if sum(car['model'] == model for car in cars) != 1:
        raise ValueError('Expected a single paint entry for the source model')
    return pivots, windows


def charts(triangles):
    by_tile = defaultdict(list)
    for i, face in enumerate(triangles):
        by_tile[face['tex_base'][0], face['tex_size'][0]].append(i)
    return list(by_tile.values())


def boundary(surface):
    edges = car_body.edges(surface)
    return {(a, b): location for (a, b), location in edges.items() if (b, a) not in edges}


def recess(shell, nozzle):
    """Return the rear lip to the original jet panel, following both outlines."""
    front = nozzle['pos'][:, :, 2].min()
    rim = [(a, b) for a, b in boundary(shell) if min(a[2], b[2]) >= front]
    inner_edges = boundary(nozzle)
    inner = [a for a, b in inner_edges]
    if not rim or not inner or {a for a, b in rim} != {b for a, b in rim}:
        raise ValueError('Missing rear panel rim')

    # The source jet touches the extended side panels at its widest points.
    # Inset it slightly for the thickness of the return around the recess.
    inset = nozzle.copy()
    xy = inset['pos'][:, :, :2]
    centre = xy.min((0, 1)) + np.ptp(xy, axis=(0, 1)) / 2
    xy[:] = centre + (xy - centre) * .972
    positions = dict(zip(map(tuple, nozzle['pos'].reshape(-1, 3)),
                         map(tuple, inset['pos'].reshape(-1, 3))))
    # The extra corners on the flared outer shoulders use a triangle at
    # the corresponding inner corner. Require a full lap around the nozzle.
    mates = {p: min(inner, key=lambda q: np.linalg.norm(np.subtract(p, q)[:2])) for p, _ in rim}
    if {(mates[b], mates[a]) for a, b in rim if mates[a] != mates[b]} != set(inner_edges):
        raise ValueError('Jet panel does not match the rear rim')
    walls = []
    for a, b in rim:
        u, v = positions[mates[a]], positions[mates[b]]
        walls.append((b, a, u))
        if u != v:
            walls.append((b, u, v))
    return np.concatenate((shell, inset, mesh.solid_faces(walls, LINER_COLOR)))


def join_panels(sheet, floor_limit):
    """Follow the short opposing seams, including several sharing one floor corner."""
    sheet = sheet.copy()
    p = sheet['pos']
    count = Counter(map(tuple, p.reshape(-1, 3)))
    for a, b in boundary(sheet):
        if np.linalg.norm(np.subtract(a, b)) <= 1 / UNITS_PER_METRE:
            if count[a] < count[b]:
                a, b = b, a
            p[np.all(p == b, axis=2)] = a
    sheet = mesh.clean_triangles(sheet)
    while gaps := boundary(sheet):
        for a, b in sorted(gaps, key=lambda edge: -np.linalg.norm(np.subtract(*edge))):
            corners = [q for start, q in gaps if start == b and (q, a) in gaps]
            if len(corners) != 1:
                continue
            q = corners[0]
            direction = np.subtract(b, a)
            along = np.dot(np.subtract(q, a), direction) / np.dot(direction, direction)
            gap = np.linalg.norm(np.subtract(q, a) - along * direction)
            # The flared sill extends sideways well beyond the straight
            # edge on the floor chart. Only that low seam follows a flare.
            i, j = gaps[a, b]
            sill = (max(a[1], b[1], q[1]) < floor_limit and sheet['pattern'][i, 0] == 5
                    and all(sheet['pattern'][gaps[edge][0], 0] == 6 for edge in ((b, q), (q, a))))
            if not 0 < along < 1 or gap > (.125 if sill else .05) * np.linalg.norm(direction):
                continue
            u, v, tip = np.roll(sheet[i], -j)
            mid = mesh.interpolate(u, v, along)
            mid['pos'] = q
            sheet[i] = np.array([u, mid, tip], dtype=sheet.dtype)
            sheet = np.concatenate((sheet, np.array([[mid, v, tip]], dtype=sheet.dtype)))
            break
        else:
            raise ValueError('Unmatched body panel seam')
    return sheet


def rebuild(source, wheels, atlas):
    span = np.ptp([pivot[2] for pivot, _ in wheels])
    beams = source['pos'][:, :, 2].min(axis=1) < -2 * span
    flat = source['pattern'][:, 0] == 0
    backing = flat & (source['color'][:, 0] == INNER_SKIN_COLOR)
    boards = flat & ((source['color'][:, 0] & 0xFFFFFF) == 0)
    panels = mesh.clean_triangles(source[~(beams | backing | boards)])
    glass = panels[(panels['pattern'][:, 0] & GLASS) != 0]
    panes = {frozenset(map(tuple, p)) for p in glass['pos']}
    masks = ((panels['pattern'][:, 0] & 255) == 6) & np.array(
        [frozenset(map(tuple, p)) in panes for p in panels['pos']])
    if not masks.any() or {frozenset(map(tuple, p)) for p in panels['pos'][masks]} != panes:
        raise ValueError('Incomplete canopy seals')
    frames = panels[masks]
    seals = [body_panels.trim(frames[ids], atlas) for ids in charts(frames)]

    sheet = panels[~masks]
    jet, grille = [], []
    for ids in charts(sheet):
        group = sheet[ids]
        x, _, z = group['pos'].transpose(2, 0, 1)
        if z.min() <= 0 or not x.min() < 0 < x.max():
            continue
        if np.all(group['pattern'] == 6):
            grille.append(ids)
        elif np.all(group['pattern'] == 5) and np.all(car_body.normals(group)[:, 2] > .85):
            jet.append(ids)
    if len(jet) != 1 or len(grille) != 1:
        raise ValueError('Expected a recessed jet panel and a separate grille')
    screen = body_panels.trim(sheet[grille[0]], atlas)
    exterior = np.delete(sheet, jet[0] + grille[0], axis=0)
    floor_limit = .75 * min(pivot[1] for pivot, _ in wheels)
    shell = join_panels(recess(exterior, sheet[jet[0]]), floor_limit)

    fenders = (shell['pattern'][:, 0] & 255) == 6
    shell['pattern'][fenders] = 5 | 0x4000
    y, z = shell['pos'][:, :, 1], shell['pos'][:, :, 2]
    floor = (y.mean(axis=1) < min(pivot[1] for pivot, _ in wheels)) & (car_body.normals(shell)[:, 1] < -.75)
    shell['pattern'][floor] |= mesh.MATTE_TAG | np.uint32(0x4000)
    shell['color'][floor | fenders] = 0xFFFFFFFF
    y[(z < 0) & (y < floor_limit)] = y.min()

    # The front arches are open. At the rear, the original one-piece
    # painted skirts conceal the wheels and stand proud of the wells.
    skirts = shell[fenders & (z.min(axis=1) > 0)].copy()
    if set(np.sign(skirts['pos'][:, :, 0].ravel())) != {-1, 1}:
        raise ValueError('Missing rear wheel fairing')
    skirts['pos'][:, :, 0] += .005 * np.sign(skirts['pos'][:, :, 0])
    skirts['pos'][:, :, 1] += .005
    covers = mesh.solidify(skirts, .006, LINER_COLOR, smooth=False, inside_color=LINER_COLOR)
    body = body_panels.wheelhouses(shell, wheels, lift_front=False)
    return np.concatenate((body, covers, screen, *seals))


def repair(path, output, *, pivots, windows):
    x = windows.patches[:, :, 0]
    if (not x.size or not x.min() < 0 < x.max() or abs(x.max() + x.min()) > 1 / UNITS_PER_METRE
            or not pivots or np.abs(x).max() >= min(abs(p[0]) for p in pivots.values()) / UNITS_PER_METRE):
        raise ValueError('Expected a centred canopy between the hubs')
    return car_body.repair(path, output, MEMBER, REVISION, rebuild, pivots=pivots, windows=windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--extract', type=Path, required=True)
    parser.add_argument('--track', required=True)
    args = parser.parse_args()
    pivots, windows = reference(args.extract, args.track)
    changed = repair(args.source, args.output, pivots=pivots, windows=windows)
    print('Wrote candidate' if changed else 'Already current, no write')


if __name__ == '__main__':
    main()
