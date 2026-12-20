"""Rebuild the Rising Sun body in a separate local SCRM candidate."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import body_panels
import car_body
import export_track
from repair_shadow import INNER_SKIN_COLOR
import scr3d
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS, UNITS_PER_METRE, Windows
import shadow_mesh as mesh

MEMBER = 'AUTO03.3DX'
REVISION = -1.


def exported_windows(model, materials, sizes):
    """Reproduce the exporter's T-junctions from the original mesh.

    The windscreen has an extra corner on one edge in the exported body.
    Comparing an unsplit fan to that body would reject a matching model.
    """
    vertices, indices = [], []
    for block in model.lods[0]:
        if not any(block.position):
            export_track.face_triangles(block, materials, lambda p: np.asarray(p) / UNITS_PER_METRE,
                                        vertices, indices, layers={})
    faces = np.array(vertices, dtype=VERTEX_DTYPE)[indices].reshape(-1, 3)
    glass = faces[(faces['pattern'][:, 0] & GLASS) != 0]
    return Windows(glass['pos'].astype(float), sizes)


def reference(extract, track):
    pivots, windows = car_body.reference(extract, track, MEMBER)
    folder = Path(extract) / (track + 'H')
    model = scr3d.parse_object((folder / MEMBER).read_bytes())
    materials = export_track.Materials((folder / (track + '.MLB')).read_bytes(),
                                       export_track.load_palette(folder / (track + '.COL')))
    return pivots, exported_windows(model, materials, windows.sizes)


def align_seams(sheet):
    """Close one-unit floor overlaps and the junction at the foot of the windscreen."""
    sheet = sheet.copy()
    p = sheet['pos']
    glass = (sheet['pattern'][:, 0] & GLASS) != 0
    fenders = (sheet['pattern'][:, 0] & 255) == 6
    glazing = set(map(tuple, p[glass].reshape(-1, 3)))
    count = Counter(map(tuple, p.reshape(-1, 3)))
    short = {tuple(sorted((tuple(a), tuple(b)))) for face in p for a, b in zip(face, np.roll(face, -1, 0))
             if np.linalg.norm(a - b) <= 1 / UNITS_PER_METRE}
    for a, b in sorted(short):
        if a in glazing or b in glazing:
            # The glass and bonnet share both points. Only the fender ends
            # on the wrong side of this edge.
            outer, inner = sorted((a, b), key=lambda point: -abs(point[0]))
            p[fenders[:, None] & np.all(p == inner, axis=2)] = outer
        else:
            common, split = sorted((a, b), key=lambda point: -count[point])
            p[np.all(p == split, axis=2)] = common
    return car_body.stitch(mesh.clean_triangles(sheet))


def boundary(surface):
    edges = car_body.edges(surface)
    return {(a, b) for a, b in edges if (b, a) not in edges}


def wing(upper, lower, posts):
    """Keep the original curved blade, its folded underside and both uprights."""
    if not len(upper) or not len(lower) or not len(posts):
        raise ValueError('Missing rear wing surfaces')
    colour = int(lower['color'][0, 0])
    perimeter = boundary(upper)
    # Each flat tip meets the V-shaped underside at an open triangular end.
    rim = perimeter | boundary(lower)
    missing = {(a, b) for a, b in rim if (b, a) not in rim}
    caps = []
    while missing:
        a, b = min(missing)
        corners = [c for p, c in missing if p == b and (c, a) in missing]
        if len(corners) != 1:
            raise ValueError('Unexpected opening under the rear wing')
        c = corners[0]
        caps.append((b, a, c))
        missing.difference_update(((a, b), (b, c), (c, a)))
    if caps:
        lower = np.concatenate((lower, mesh.solid_faces(caps, colour)))
    # Provide material thickness at the leading edge and the wing tips.
    upper, lower = upper.copy(), lower.copy()
    upper['pos'][:, :, 1] += .005
    lower['pos'][:, :, 1] -= .005
    sides = []
    for a, b in sorted(perimeter):
        u, v = np.array((a, b))
        offset = np.array((0, .005, 0), dtype=np.float32)
        sides.extend(((v + offset, u + offset, u - offset), (v + offset, u - offset, v - offset)))
    # The post artwork has the same UVs at each corner on the two sides,
    # but opposite diagonals. Use its outer triangulation on both skins.
    normals = car_body.normals(posts)
    exterior = normals[:, 0] * posts['pos'][:, :, 0].mean(axis=1) > 0
    supports = posts[exterior].copy()
    inside = posts[~exterior]

    def artwork(faces):
        return {(tuple(v['pos']), tuple(v['uv']), v['pattern'], v['tex_base'], v['tex_size'])
                for v in faces.flat}

    if (set(np.sign(supports['pos'][:, :, 0].ravel())) != {-1, 1}
            or boundary(supports) != {(b, a) for a, b in boundary(inside)}
            or artwork(supports) != artwork(inside)):
        raise ValueError('Unmatched rear wing uprights')
    supports['pos'][:, :, 0] += .008 * np.sign(supports['pos'][:, :, 0])
    uprights = mesh.solidify(supports, .016, colour, smooth=False)
    result = np.concatenate((upper, lower, mesh.solid_faces(sides, colour), uprights))
    car_body.closed(result)
    return result


def split_wing(panels, glass):
    # The flat underside behind the rear glass also identifies the foil and
    # the tops of the uprights, independently of paint or atlas layout.
    lower = ((panels['pattern'][:, 0] == 0)
             & (panels['pos'][:, :, 2].min(axis=1) > glass['pos'][:, :, 2].max()))
    corners = set(map(tuple, panels['pos'][lower].reshape(-1, 3)))
    joined = np.array([any(tuple(p) in corners for p in face) for face in panels['pos']]) & ~lower
    upper = joined & (np.abs(car_body.normals(panels)[:, 1]) > .75)
    return panels[~(joined | lower)], wing(panels[upper], panels[lower], panels[joined & ~upper])


def rebuild(source, wheels, atlas):
    span = np.ptp([pivot[2] for pivot, _ in wheels])
    beams = source['pos'][:, :, 2].min(axis=1) < -2 * span
    flat = source['pattern'][:, 0] == 0
    boards = flat & ((source['color'][:, 0] & 0xFFFFFF) == 0)
    backing = flat & (source['color'][:, 0] == INNER_SKIN_COLOR)
    panels = mesh.clean_triangles(source[~(beams | boards | backing)])
    glass = panels[(panels['pattern'][:, 0] & GLASS) != 0]
    panels, spoiler = split_wing(panels, glass)
    panes = {frozenset(map(tuple, face)) for face in glass['pos']}
    masks = defaultdict(list)
    for i, face in enumerate(panels):
        if (face['pattern'][0] & 255) == 6 and frozenset(map(tuple, face['pos'])) in panes:
            masks[face['tex_base'][0], face['tex_size'][0]].append(i)
    if not masks:
        raise ValueError('Missing window seals')
    seals = [body_panels.trim(panels[ids], atlas) for ids in masks.values()]
    sheet = align_seams(np.delete(panels, np.concatenate(list(masks.values())), axis=0))
    # The side charts now have physical apertures. Keep the original
    # fender artwork and its alternate paint key without the cutout mask.
    fenders = (sheet['pattern'][:, 0] & 255) == 6
    sheet['pattern'][fenders] = 5 | 0x4000
    floor = ((sheet['pos'][:, :, 1].mean(axis=1) < min(pivot[1] for pivot, _ in wheels))
             & (car_body.normals(sheet)[:, 1] < -.75))
    sheet['pattern'][floor] |= mesh.MATTE_TAG | np.uint32(0x4000)
    sheet['color'][floor | fenders] = 0xFFFFFFFF
    body = body_panels.wheelhouses(sheet, wheels, lift_front=False)
    return np.concatenate((body, spoiler, *seals))


def repair(path, output, *, pivots, windows):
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
