"""Shared body operations on verified car meshes, preserving glazing and UV charts."""

from collections import defaultdict
import math
from pathlib import Path
import sys

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_body
from repair_shadow import INNER_SKIN_COLOR, LINER_COLOR
from scrm_io import VERTEX_DTYPE
from shadow_glazing import GLASS
import shadow_mesh as mesh

def weld_cut(pieces):
    """Canonical positions at trim joints shared by adjacent mask runs."""
    points = pieces['pos'].reshape(-1, 3)
    for i, j in sorted(cKDTree(points).query_pairs(5e-6)):
        points[j] = points[i]
    return pieces


def trim(masks, atlas):
    # The masks sit exactly on the glass. Lift the visible runs clear of the pane.
    parts = []
    for face in masks:
        parts.extend(mesh.alpha_to_geometry(face, atlas))
    if not parts:
        raise ValueError('Missing window seals')
    frame = mesh.conform_seams(weld_cut(np.asarray(parts)))
    frame['pattern'] &= ~np.uint32(0xFF00)
    frame['pattern'] |= mesh.MATTE_TAG | np.uint32(0x4000)
    points = frame['pos']
    directions = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    vertices, ids = np.unique(points.reshape(-1, 3), axis=0, return_inverse=True)
    normals = np.zeros_like(vertices, dtype=float)
    np.add.at(normals, ids, np.repeat(directions, 3, axis=0))
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    if not len(lengths) or np.any(lengths == 0):
        raise ValueError('Invalid window seal normals')
    normals /= lengths
    frame['pos'] += .005 * normals[ids].reshape(points.shape)
    closed = mesh.solidify(frame, .004, LINER_COLOR, smooth=False, inside_color=LINER_COLOR)
    return weld_cut(closed)


def subtract(shell, normals, offsets):
    """Partition triangles against a convex well, keeping both UV charts at seams.

    A plane can split a shared edge after a neighbouring polygon has already
    been kept. Remember those splits and apply them before triangulating.
    """
    cuts = {}
    distances = shell['pos'] @ normals.T - offsets
    outside = np.any(np.all(distances > 0, axis=1), axis=1)
    kept = [list(t) for t in shell[outside]]

    def split(a, b, t):
        p, q = tuple(a['pos']), tuple(b['pos'])
        if (p, q) not in cuts:
            point = (1 - t) * a['pos'].astype(float) + t * b['pos'].astype(float)
            cuts[p, q] = (point, t)
            cuts[q, p] = (point, 1 - t)
        point, t = cuts[p, q]
        v = a.copy()
        v['pos'] = point
        v['uv'] = (1 - t) * a['uv'] + t * b['uv']
        return v

    def subdivide(a, b):
        cut = cuts.get((tuple(a['pos']), tuple(b['pos'])))
        if not cut:
            return [a]
        v = split(a, b, cut[1])
        return subdivide(a, v) + subdivide(v, b)

    for tri in shell[~outside]:
        polygon = list(tri)
        for normal, offset in zip(normals, offsets):
            d = [v['pos'] @ normal - offset for v in polygon]
            if min(d) >= -1e-6:
                kept.append(polygon)
                break
            if max(d) <= 1e-6:
                continue
            inside, remainder = [], []
            for j, b in enumerate(polygon):
                a, da, db = polygon[j - 1], d[j - 1], d[j]
                if min(da, db) < -1e-6 and max(da, db) > 1e-6:
                    point = split(a, b, da / (da - db))
                    inside.append(point)
                    remainder.append(point)
                if db <= 1e-6:
                    inside.append(b)
                if db >= -1e-6:
                    remainder.append(b)
            kept.append(remainder)
            polygon = inside

    faces = []
    for polygon in kept:
        points = [v for i, b in enumerate(polygon) for v in subdivide(polygon[i - 1], b)]
        if len(points) == 3:
            faces.append(points)
            continue
        # A fan from a corner collapses triangles on subdivided straight edges.
        centre = points[0].copy()
        for name in ('pos', 'uv'):
            centre[name] = np.mean([v[name] for v in points], axis=0)
        faces.extend([centre, a, b] for a, b in zip(points, points[1:] + points[:1]))
    return np.array(faces, dtype=VERTEX_DTYPE)


def line_well(cut, normals, offsets):
    """Return each exposed arch facet to the inboard wall and join it to the floor."""
    edges = car_body.edges(cut)
    facets = defaultdict(list)
    for a, b in edges:
        if (b, a) in edges:
            continue
        errors = np.abs(np.array([a, b]) @ normals.T - offsets).max(axis=0)
        i = int(np.argmin(errors))
        if errors[i] > 1e-5:
            raise ValueError('Unrelated opening in body')
        facets[i].append((b, a))
    if not facets.get(0) or len(facets) < 2:
        raise ValueError('No wheel opening in body')

    wall = np.float32(normals[0, 0] * offsets[0])

    def project(p):
        return (wall, *p[1:]) if abs(wall - p[0]) > 1e-6 else p

    for i, segments in facets.items():
        if not i:
            continue
        starts = {a for a, b in segments}
        ends = {b for a, b in segments}
        if len(starts - ends) != 1 or len(ends - starts) != 1:
            raise ValueError('Broken arch segment')
        a, b = (starts - ends).pop(), (ends - starts).pop()
        pa, pb = project(a), project(b)
        if a != pa:
            segments.append((pa, a))
        if b != pb:
            segments.append((b, pb))
        segments.append((pb, pa))
        facets[0].append((pa, pb))
    faces = []
    for i, segments in facets.items():
        centre = np.mean([a for a, b in segments], axis=0)
        for a, b in segments:
            if np.cross(np.subtract(b, a), np.subtract(centre, a)) @ normals[i] >= 0:
                raise ValueError('Fold in wheel liner')
            faces.append((a, b, centre))
    return np.concatenate((cut, mesh.solid_faces(faces, LINER_COLOR)))


def wheelhouses(shell, wheels, *, lift_front=True):
    """Cut the outer skin and a slightly smaller inner pressing independently.

    Offsetting vertices after clipping folds the narrow panels at arch seams.
    Only the window edges need a bridge between the two closed pressings.
    """
    floor = shell['pos'][:, :, 1].min()
    wells = []
    for pivot, tyre in wheels:
        centre = pivot.copy()
        xmin, xmax = tyre[:, 0].min(), tyre[:, 0].max()
        centre[0] += (xmax + xmin) * .5
        width = (xmax - xmin) * .5
        radius = np.linalg.norm(tyre[:, 1:], axis=1).max()
        if not (width > 0 and radius > 0 and centre[1] + radius > floor):
            raise ValueError('Missing wheel dimensions')
        front = centre[2] < 0
        _, profile = mesh.wheel_clearance_profile(radius, width, front, centre[1], floor)
        # The axial planes alone contain the entire swept volume at every depth.
        profile = [(n, d) for n, d in profile if n[0] == 0]
        side = np.sign(centre[0])
        if front and lift_front:
            # The original fender crown is below the top of the bumped tyre.
            height = min(d / n[1] for n, d in profile if n[1] > 0) + centre[1] + .016
            x, y, z = shell['pos'].transpose(2, 0, 1)
            crown = (side * x > abs(centre[0]) - width) & (y > centre[1]) & (abs(z - centre[2]) < radius)
            y[crown] = np.maximum(y[crown], height)
        inner = abs(centre[0]) - math.hypot(radius, width) - .025
        if inner <= 0:
            raise ValueError('Wheel housing crosses the centre line')
        planes = [((-side, 0., 0.), -inner)] + [(n, d + n @ centre) for n, d in profile]
        wells.append((np.array([n for n, d in planes]), np.array([d for n, d in planes])))

    def pressing(sheet, clearance):
        for normals, offsets in wells:
            cut = subtract(sheet, normals, offsets + clearance)
            sheet = line_well(cut, normals, offsets + clearance)
        car_body.closed(sheet)
        return sheet

    thickness = .004
    inner = shell.copy()
    points = inner['pos']
    span = np.ptp(points, axis=(0, 1))
    if np.any(span <= 2 * thickness):
        raise ValueError('Body too small for its inner skin')
    centre = points.min(axis=(0, 1)) + span / 2
    points[:] = centre + (points - centre) * (1 - 2 * thickness / span)
    outer, inner = pressing(shell, 0.), pressing(inner, thickness)
    inside = inner[(inner['pattern'][:, 0] & GLASS) == 0]
    glass = outer[(outer['pattern'][:, 0] & GLASS) != 0]
    edges = car_body.edges(glass)
    returns = []
    for a, b in edges:
        if (b, a) not in edges:
            u, v = centre + (np.array((a, b)) - centre) * (1 - 2 * thickness / span)
            returns.extend(((a, b, u), (b, v, u)))
    lining = mesh.solid_faces(inside['pos'][:, ::-1], INNER_SKIN_COLOR)
    return np.concatenate((outer, lining, mesh.solid_faces(returns, LINER_COLOR)))
