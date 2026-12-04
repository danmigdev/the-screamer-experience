"""Check the Shadow's silhouette over a full sphere, with steering and suspension poses.

Uses the D3D-compatible CPU rasterizer, including real cut-out textures and culling.
Requires local SCRM assets and the extraction they were made from (--extract, --track:
the Shadow is identified by its own model there); no game data is stored with this test.
This is a sampled visibility test, not a proof for every possible continuous camera position.
"""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys

for name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[name] = '1'
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import hole_finder as h
import repair_shadow as repair


def groups_for_pose(scrm, scene, model, steering, lift, spin=0.0):
    groups = h.car_groups(scrm, scene, model)
    parts = [p for p in scrm.parts if p['owner'] == model and p['kind'] in (1, 2, 3) and p['count']]
    rotation = np.array(((math.cos(steering), 0, math.sin(steering)), (0, 1, 0),
                         (-math.sin(steering), 0, math.cos(steering))))
    posed = []
    for part, (points, faces, attributes, materials, kind) in zip(parts, groups):
        if kind in (2, 3):
            pivot = np.array(part['offset'])
            if kind == 3 and spin:
                roll = np.array(((1, 0, 0), (0, math.cos(spin), -math.sin(spin)),
                                 (0, math.sin(spin), math.cos(spin))))
                points = (points - pivot) @ roll.T + pivot
            if pivot[2] < 0:
                points = (points - pivot) @ rotation.T + pivot
            points = points + (0, lift, 0)
        posed.append((points, faces, attributes, materials, kind))
    return posed


def coverage(scene, camera, groups):
    data = []
    for points, faces, attributes, (flags, base, size), _ in groups:
        x, y, z, uv, ids, flags, front = h.setup(camera, points, attributes, faces, np.arange(len(faces)), flags)
        data.append((x, y, z, uv, flags, base[ids], size[ids], front))
    x, y, z, uv, flags, base, size, front = (np.concatenate(a) for a in zip(*data))
    pixels, _, triangles, *_ = h.rasterise(camera, x, y, z, uv, flags, scene.atlas_alpha,
                                         scene.atlas_rgb, base, size)
    covered = np.zeros(camera.W * camera.H, dtype=bool)
    reverse = np.zeros_like(covered)
    facing = front[triangles]
    covered[pixels[facing]] = True
    reverse[pixels[~facing]] = True
    return covered.reshape(camera.H, camera.W), reverse.reshape(camera.H, camera.W)


def holes(front, back, visible=None):
    labels, count = h.label(~front, connectivity=8)
    border = np.unique(np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1])))
    enclosed = np.isin(labels, np.setdiff1d(np.arange(1, count + 1), border))
    missing = back & ~front
    if visible is not None:
        missing &= visible
        enclosed &= visible
    return int(missing.sum()), int(enclosed.sum()), int(front.sum())


def check(path, args):
    h.below_normal_priority()
    h._W.clear()
    scrm = h.Scrm(path)
    body = next(p for p in scrm.parts if p['name'] == 'auto00' and p['kind'] == 1)
    parts = [[p['name'].encode(), p['start'], p['count'], p['kind'], p['owner'],
              *p['offset'], p['radius']] for p in scrm.parts]
    raw_body = next(p for p in parts if p[0] == b'auto00' and p[3] == 1)
    if not repair.is_shadow(parts, raw_body, args.pivots):
        raise ValueError(f"{path}: auto00 is not the Shadow (its wheels are not at the pivots of the extraction's model)")
    scene = h.Scene(scrm)
    centre = np.array((0, .65, 0))
    findings, clearances, views = [], [], 0
    mesh_parts = [p for p in scrm.parts if p['owner'] == body['owner'] and p['kind'] in (1, 2, 3) and p['count']]
    poses = [(0., 0., 0.)] if args.neutral_only else [(0., 0., 0.), (-.55, .08, .7), (.55, -.12, 1.9)]
    for steering, lift, spin in poses:
        groups = groups_for_pose(scrm, scene, body['owner'], steering, lift, spin)
        components = {'body': [groups[0]]}
        for part, group in zip(mesh_parts[1:], groups[1:]):
            components.setdefault(str(part['offset']), []).append(group)
        for radius in (5.8, 9.):
            for elevation in (-89, -72, -48, -24, -8, 0, 8, 24, 48, 72, 89):
                for azimuth in range(0, 360, args.az_step):
                    az, el = math.radians(azimuth), math.radians(elevation)
                    eye = centre + radius * np.array((math.sin(az) * math.cos(el), math.sin(el),
                                                       math.cos(az) * math.cos(el)))
                    camera = h.Camera(eye, centre, args.width, args.height)
                    front, back = coverage(scene, camera, groups)
                    result = holes(front, back)
                    views += 1
                    if result[0] or result[1] or not result[2]:
                        row = dict(steering=steering, lift=lift, wheel_spin=spin, radius=radius,
                                   elevation=elevation, azimuth=azimuth,
                                   back_only=result[0], enclosed=result[1], coverage=result[2])
                        component_holes = {}
                        if not result[0] and result[2]:
                            # Separate moving solids can enclose background at their clearance
                            # without either solid having a hole. Keep these pixels in the report.
                            hidden_warnings = {}
                            for name, component in components.items():
                                component_front, component_back = coverage(scene, camera, component)
                                all_pixels = holes(component_front, component_back)
                                measured = holes(component_front, component_back, visible=~front)
                                if measured[0] or measured[1]:
                                    component_holes[name] = measured[:2]
                                elif all_pixels[0] or all_pixels[1]:
                                    hidden_warnings[name] = all_pixels[:2]
                            if hidden_warnings:
                                row['occluded_component_warnings'] = hidden_warnings
                        if not result[0] and result[2] and not component_holes:
                            clearances.append(row)
                        else:
                            row['component_holes'] = component_holes
                            findings.append(row)
        print(f'{path.name}: pose {steering:+.2f}/{lift:+.2f}, {views} views, '
              f'{len(findings)} failing views', flush=True)
    with path.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha256').hexdigest()
    return dict(file=str(path.resolve()), sha256=digest, repair_revision=body['radius'],
                resolution=[args.width, args.height], views=views, findings=findings,
                assembly_clearances=clearances)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+', type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--width', type=int, default=544)
    parser.add_argument('--height', type=int, default=320)
    parser.add_argument('--az-step', type=int, default=15)
    parser.add_argument('--neutral-only', action='store_true')
    parser.add_argument('--jobs', type=int, choices=range(1, 5), default=1)
    parser.add_argument('--extract', required=True, type=Path,
                        help="the extraction of the user's archives the tracks were made from")
    parser.add_argument('--track', required=True, help='the track (MAPn): its graphics archive holds the Shadow')
    args = parser.parse_args()
    if not 1 <= args.az_step <= 90 or min(args.width, args.height) < 32:
        parser.error('use an azimuth step in 1..90 and dimensions >= 32')
    args.pivots = repair.source_pivots(args.extract, args.track)
    h.below_normal_priority()
    results = []
    args.out.parent.mkdir(parents=True, exist_ok=True)
    def save(result):
        results.append(result)
        args.out.write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
    if args.jobs == 1:
        for path in args.files:
            save(check(path, args))
    else:
        from concurrent.futures import ProcessPoolExecutor, as_completed
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            futures = [pool.submit(check, path, args) for path in args.files]
            for future in as_completed(futures):
                save(future.result())
    return int(any(r['findings'] for r in results))


if __name__ == '__main__':
    raise SystemExit(main())
