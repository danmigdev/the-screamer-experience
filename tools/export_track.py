"""Exports a Screamer track and its cars to the engine's .scrm file.

    tools\\.venv\\Scripts\\python tools\\export_track.py work\\extract MAP1 AUTO00 work\\MAP1.scrm

.scrm layout (little endian):
    char magic[4] "SCRM", u32 version (4)
    u32 vertexCount, indexCount, partCount, atlasWidth, atlasHeight, pathCount
    u32 skyRow   first atlas row of the 512x256 sky panorama (.BCK), stored as two 256x256
                 blocks (left half, then right half); 0 = no panorama
    float fog[3], float skyTop[3]
    parts[partCount] (64 bytes): char name[32], u32 indexStart, u32 indexCount,
        u32 kind (0 track, 1 car body, 2 tyre, 3 hub disc), u32 owner (car model index),
        float offset[3] (wheel centre in car coordinates, metres), float radius (metres)
        A wheel's vertices are relative to its centre, axle along X; car models face -Z.
    vertices[vertexCount]: float pos[3], float normal[3], float uv[2] (texels), u32 color (RGBA8),
                           u32 pattern (5 = atlas textured, 0 = flat), u32 texBase, u32 texSize (w | h<<16)
    u32 indices[indexCount]
    u8  atlas[atlasWidth * atlasHeight * 4] (RGBA8)
    paths[pathCount]: u32 n, float points[n][4]   closed loops, ~1 m spacing (x, y, z, bank)
    optional trailing chunks (older loaders stop before them):
    VEG1  realistic vegetation (tools/veg_export.py): prototypes, placements, wind attributes,
          classic plant range, grass terrain triangles
    SURF  road surfaces (tools/surfaces.py): surface table and a surface id per track-part face
          (--no-surfaces leaves it out)
    BLND  terrain blend (tools/terrain_blend.py): refined ground boundaries carry surface tag 4
          in pattern bits 29..31 and colour = share/layer; --no-terrain-blend leaves it out
Flipbooks (tools/flipbook.py): animated textures of the track: a frame table row per material at
the end of the atlas, the faces' vertex colour alpha 253 with the table pointer in RGB.
--scenery-poses: write the S1 assemblies' transforms and triangle spans to <track>_poses.bin
alongside the unchanged SCRM. Use with --no-terrain-blend to retain the exported index ranges.
--roadside-clearance: use the S1 driving walls to place trunks and lamp posts outside the course.
Waterfalls (tools/waterfalls.py): faces of the animated water materials are pattern 10 (falling
sheet) or 11 (plunge pool, added at the foot of each fall) with their parameters in the vertex
colour; the water share of each texel of those materials is in the atlas alpha (128..254).
Coordinates are converted to metres (256 Screamer units = 1 m). Triangles keep the original
winding: front faces are clockwise in the engine's left-handed space (D3D default).
Paths are the opponent racing lines (MAPnOPP.SPL, cubic Bezier) with heights sampled from
the road surface; tracks without them fall back to chained road-piece centres.
"""

import math
import os
import types
import struct
import sys

import scr3d
import scrspl
import scrtrack
import vegetation3d

try:  # realistic procedural vegetation (tools/trees.py, needs scipy)
    import veg_export
except ImportError:
    veg_export = None

try:  # 3D replacements of other sprite objects (crowd, signs, lettering, cacti, fences)
    import props3d
except ImportError:
    props3d = None

try:  # waterfalls: the original's animated water -> the engine's waterfall shader (tools/waterfalls.py)
    import waterfalls
except ImportError:
    waterfalls = None

try:  # flipbooks: the original's animated scenery textures, frame tables (tools/flipbook.py)
    import flipbook
except ImportError:
    flipbook = None

try:  # ground under and around the track where the original data has none (tools/ground_fill.py)
    import ground_fill
except ImportError:
    ground_fill = None

try:  # street lamps and floodlights of the city sections (tools/street_lamps.py, needs scipy)
    import street_lamps
except ImportError:
    street_lamps = None

try:  # road surfaces (SURF chunk): per-face surface ids from the face records
    import surfaces
except ImportError:
    surfaces = None

# The surfaces of the track being exported: callers that export other games' tracks through
# main() (tools/s2/s2_export.py, tools/world_sources.py) set a surfaces.Source with the game's
# ROAD KINDS; None = Screamer 1 (rough pieces by name, classes from the materials).
SURFACE_SOURCE = None

try:  # soft transitions between ground materials (tools/terrain_blend.py, needs scipy)
    import terrain_blend
except ImportError:
    terrain_blend = None

UNITS_PER_METRE = 256.0
PATTERN_FLAT = 0
PATTERN_ATLAS = 5        # textured, opaque
PATTERN_ATLAS_ALPHA = 6  # textured, palette index 0 transparent (alpha test)
PATTERN_REFLECTIVE = 0x8000  # flag (bit 15): reflective glass, material type 160
# Vertex colour alpha of the ground fill (tools/ground_fill.py): the shaders ignore the colour
# alpha of opaque textured and flat faces; the engine's collision world leaves these faces out (the
# fill is ground for the eye only: under a gap in a road it lay a little below the road, and a car's
# wheel found it there instead of no face; on MAP5 a car sank onto it and hit walls).
GROUND_FILL_ALPHA = 254

# .MLB material types (filler routine of the original renderer):
MAT_SOLID = 16
MAT_TRANSPARENT = 64     # colour 0 transparent
MAT_FLAT = 128           # flat colour taken from the face
MAT_REFLECTION = 160
MAT_SEE_THROUGH = 224    # blended through the .SMG table (drawn opaque for now)


def load_palette(path):
    col = open(path, "rb").read()
    return [(c * 255 + 31) // 63 for c in col]


def rgba(pal, idx, a=255):
    return pal[idx * 3] | (pal[idx * 3 + 1] << 8) | (pal[idx * 3 + 2] << 16) | (a << 24)


class Materials:
    """Material table of a .MLB: 16-byte entries (type, record offset, max u, max v);
    record = (frame count, flat colour index, frame texel offsets...)."""

    def __init__(self, mlb: bytes, pal):
        self.mlb, self.pal = mlb, pal
        self.frame_override = {}  # material offset -> frame shown (car lamps off / on)
        # Animated scenery (tools/flipbook.py): set while the track is emitted, not for the cars.
        self.flipbooks = None
        self.animate = False

    def frames(self, mat_offset):
        """Texel offsets of the material's frames (record: count, flat colour, offsets...)."""
        if mat_offset + 16 > len(self.mlb):
            return []
        mtype, rec, w, h = struct.unpack_from("<4i", self.mlb, mat_offset)
        if mtype == MAT_FLAT or rec <= 0 or rec + 12 > len(self.mlb):
            return []
        n = struct.unpack_from("<i", self.mlb, rec)[0]
        if not 1 <= n <= 16 or rec + 8 + 4 * n > len(self.mlb):
            return []
        return list(struct.unpack_from("<%di" % n, self.mlb, rec + 8))

    def lamp(self, mat_offset):
        """Car lamp materials, recognised by their frames: [on, on, off, off, (other colour
        scheme)] = brake lights -> (4, off frame 2, on frame 0); [idle, idle, full, half] =
        exhaust glow (car 6) -> (5, 0, 2). None for everything else (colour schemes have
        [a, a, a, a, b, ...])."""
        f = self.frames(mat_offset)
        if len(f) >= 4 and f[0] == f[1] and f[2] != f[0]:
            return (4, 2, 0) if f[2] == f[3] else (5, 0, 2)
        return None

    def lookup(self, mat_offset, face_colour):
        flat = (PATTERN_FLAT, rgba(self.pal, face_colour & 255), 0, 0)
        if mat_offset + 16 > len(self.mlb):
            return flat
        mtype, rec, w, h = struct.unpack_from("<4i", self.mlb, mat_offset)
        if mtype == MAT_FLAT or rec <= 0 or rec + 12 > len(self.mlb):
            return flat
        frames, color, base = struct.unpack_from("<3i", self.mlb, rec)
        frame = self.frame_override.get(mat_offset, 0)
        if 0 < frame < frames:
            base = struct.unpack_from("<i", self.mlb, rec + 8 + 4 * frame)[0]
        if frames < 1 or not (0 <= base < len(self.mlb)) or w < 0 or h < 0:
            return flat
        pattern = PATTERN_ATLAS_ALPHA if mtype == MAT_TRANSPARENT else PATTERN_ATLAS
        if mtype == MAT_REFLECTION:  # fake environment texture (car windows): ray-traced glass
            pattern |= PATTERN_REFLECTIVE
        size = (w & 0xFFFF) | ((h & 0xFFFF) << 16)
        colour = rgba(self.pal, color & 255)
        # An animated texture of the track: the shader runs its frames as the original (vertex
        # colour alpha 253, the table pointer written by Flipbooks.finish).
        if self.animate and self.flipbooks is not None and frames > 1 and not self.frame_override and \
                self.flipbooks.register(mat_offset, base, size):
            colour = (colour & 0xFFFFFF) | (flipbook.FLIPBOOK_ALPHA << 24)
        return pattern, colour, base, size


def _norm(v):
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / ln, v[1] / ln, v[2] / ln)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def geometric_normal(pts):
    return _norm(_cross(_sub(pts[1], pts[0]), _sub(pts[2], pts[0])))


def arch_backing(block):
    """Whether a car model's block is its wheel-arch backing (flat black): a block at the car's origin, where the body
    blocks are, that the model does not flag as body (0x200, tools/scr3d.py)."""
    return tuple(block.position) == (0, 0, 0) and not block.flags & 0x200


def emit_polygon(out_v, out_i, pts, uvs, normals, mat):
    """Appends one convex polygon (fan) keeping its vertex order (= the original winding)."""
    pattern, color, base, size = mat
    start = len(out_v)
    for p, uv, n in zip(pts, uvs, normals):
        out_v.append((p, n, uv, color, pattern, base, size))
    for t in range(1, len(pts) - 1):
        out_i += [start, start + t, start + t + 1]


_lift_cache = {}


def decal_lifts(mesh):
    """Coplanar overlapping faces (decals, glass, lights over a panel) z-fight with a depth
    buffer; the original drew them in its face order. Returns {face index: layer}: a face drawn
    later than a coplanar face it overlaps gets one layer more."""
    key = id(mesh)
    if key in _lift_cache and _lift_cache[key][0] is mesh:
        return _lift_cache[key][1]
    info = []
    for f in mesh.faces:
        P = [mesh.vertices[i] for i in f.indices]
        u = _norm(f.normal)
        lo = [min(p[c] for p in P) for c in range(3)]
        hi = [max(p[c] for p in P) for c in range(3)]
        info.append((u, _dot(u, P[0]), lo, hi))
    position = []
    for order in mesh.orders:
        position.append({k: i for i, k in enumerate(order)})
    pairs = []
    n = len(info)
    for i in range(n):
        ui, di, loi, hii = info[i]
        for j in range(i + 1, n):
            uj, dj, loj, hij = info[j]
            if _dot(ui, uj) < 0.999 or abs(di - dj) > 2.0:
                continue
            if any(loi[c] > hij[c] - 0.5 or loj[c] > hii[c] - 0.5 for c in range(3) if abs(ui[c]) < 0.9):
                continue
            top = None
            for pos in position:
                if i in pos and j in pos:
                    top = j if pos[j] > pos[i] else i
                    break
            if top is None:
                continue
            pairs.append((i + j - top, top))
    lifts = {}
    for _ in range(4):
        for bottom, top in pairs:
            lifts[top] = max(lifts.get(top, 0), lifts.get(bottom, 0) + 1)
    _lift_cache[key] = (mesh, lifts)  # see mesh_polygons: the entry keeps its mesh alive
    return lifts


LIFT_UNITS = 0.8  # tessellated_triangles only: per decal layer, towards the visible side (~3 mm)
MAX_LAYER = 63   # depth layers live in bits 8..13 of the vertex pattern (14: shade, 15: reflective)


def face_triangles(mesh, mats, xform, out_v, out_i, layers=None, records=None, owner=None, dilate=0.0):
    """Emits the faces of a block, watertight (see mesh_polygons). Coplanar overlapping faces
    are not moved (that opens cracks at their other edges): each gets a depth layer in bits
    8..15 of its pattern, which the vertex shader turns into a tiny depth bias. layers=None:
    from the block's own face order (decals within one object); records: collects the
    polygons for resolve_coplanar()."""
    if layers is None:
        layers = decal_lifts(mesh)
    no_grow = (lambda f: mats.lookup(f.material, f.colour)[0] == PATTERN_ATLAS_ALPHA) if dilate else None
    for k, (f, (poly, apex)) in enumerate(zip(mesh.faces, mesh_polygons(mesh, dilate, no_grow))):
        pattern, color, base, size = mats.lookup(f.material, f.colour)
        layer = min(layers.get(k, 0), MAX_LAYER)
        pts = [xform(p) for p, _ in poly]
        uvs = [uv for _, uv in poly]
        if len(pts) < 3:
            continue
        if apex is None:
            # Centroid fan (every corner touches a split edge).
            c = tuple(sum(p[j] for p in pts) / len(pts) for j in range(3))
            cuv = tuple(sum(u[j] for u in uvs) / len(uvs) for j in range(2))
            pts, uvs = [c] + pts + [pts[0]], [cuv] + uvs + [uvs[0]]
        else:
            pts, uvs = pts[apex:] + pts[:apex], uvs[apex:] + uvs[:apex]
        n = _polygon_normal(pts)
        start = len(out_v)
        emit_polygon(out_v, out_i, pts, uvs, [n] * len(pts), (pattern | (layer << 8), color, base, size))
        if records is not None:
            records.append((start, len(pts), owner, k, mesh))


def _polygon_normal(pts):
    """Newell normal, oriented like cross(p1 - p0, p2 - p0) of a convex polygon; robust to
    collinear corners (inserted T-junction vertices)."""
    nx = ny = nz = 0.0
    for k in range(len(pts)):
        a, b = pts[k], pts[(k + 1) % len(pts)]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    return _norm((nx, ny, nz))


_poly_cache = {}


def mesh_polygons(mesh, dilate=0.0, no_grow=None):
    """Per face: ([(position, uv)], fan apex index or None for a centroid fan), watertight.

    T-junctions: a vertex of the object lying inside another face's edge leaves pixel cracks
    (the two sides are rasterized differently). It is inserted into that edge with the very
    same position and an interpolated uv, and the fan starts from a corner not on a split edge.

    dilate (units): track pieces were placed edge to edge at rounded angles: at 320x200 the
    seams were invisible, at high resolution gaps of millimetres to centimetres show the sky.
    Every open edge (not shared inside the object, T-junction edges counted as shared) moves
    outward in its face's plane, so neighbouring pieces overlap; the overlaps then get depth
    layers like any other coplanar overlap. Vertices move per object, so faces stay joined;
    a vertex moves only if the move lies in the plane of every face using it, T-junction
    vertices never move, and faces with no_grow(face) true (see-through fences, foliage)
    do not grow."""
    # Cached per mesh object. The entry holds the mesh itself: keyed by id() alone, a freed mesh
    # (a previous car's part, a lamp sub-mesh) handed its address to a new one, which then got
    # the old polygons (zip() in face_triangles cut the face list short: holes in car bodies,
    # different triangle counts from run to run).
    key = (id(mesh), dilate)
    if key in _poly_cache and _poly_cache[key][0] is mesh:
        return _poly_cache[key][1]
    V = mesh.vertices
    faces = mesh.faces
    used = sorted(set(v for f in faces for v in f.indices))
    cell = 64.0
    grid = {}
    for v in used:
        p = V[v]
        grid.setdefault((int(p[0] // cell), int(p[1] // cell), int(p[2] // cell)), []).append(v)

    splits = {}
    for k, f in enumerate(faces):
        n = len(f.indices)
        for e in range(n):
            a, b = f.indices[e], f.indices[(e + 1) % n]
            A, B = V[a], V[b]
            AB = _sub(B, A)
            L2 = _dot(AB, AB)
            if L2 < 1.0:
                continue
            lo = [int(min(A[c], B[c]) // cell) - 1 for c in range(3)]
            hi = [int(max(A[c], B[c]) // cell) + 1 for c in range(3)]
            found = []
            for gx in range(lo[0], hi[0] + 1):
                for gy in range(lo[1], hi[1] + 1):
                    for gz in range(lo[2], hi[2] + 1):
                        for m in grid.get((gx, gy, gz), ()):
                            if m == a or m == b or tuple(V[m]) == tuple(A) or tuple(V[m]) == tuple(B):
                                continue
                            M = V[m]
                            t = _dot(_sub(M, A), AB) / L2
                            if t <= 1e-3 or t >= 1 - 1e-3:
                                continue
                            q = (A[0] + AB[0] * t - M[0], A[1] + AB[1] * t - M[1], A[2] + AB[2] * t - M[2])
                            if _dot(q, q) < 0.5 ** 2:
                                found.append((t, m))
            if found:
                found.sort()
                dedup = []
                for t, m in found:
                    if not dedup or (tuple(V[m]) != tuple(V[dedup[-1][1]]) and t - dedup[-1][0] > 1e-4):
                        dedup.append((t, m))
                splits[(k, e)] = dedup

    def chain(k, e):
        f = faces[k]
        a, b = f.indices[e], f.indices[(e + 1) % len(f.indices)]
        return [a] + [m for _, m in splits.get((k, e), ())] + [b]

    P = {v: tuple(V[v]) for v in used}
    tverts = {m for ins in splits.values() for _, m in ins}
    if dilate:
        use = {}
        for k, f in enumerate(faces):
            for e in range(len(f.indices)):
                ch = chain(k, e)
                for s in range(len(ch) - 1):
                    key2 = (min(ch[s], ch[s + 1]), max(ch[s], ch[s + 1]))
                    use[key2] = use.get(key2, 0) + 1
        push, normals_of = {}, {}
        for k, f in enumerate(faces):
            Q = [V[i] for i in f.indices]
            if len(Q) < 3:
                continue
            fn = _polygon_normal(Q)
            if _dot(fn, fn) < 0.5:
                continue
            for i in f.indices:
                normals_of.setdefault(i, []).append(fn)
            if no_grow is not None and no_grow(f):
                continue
            centre = tuple(sum(q[c] for q in Q) / len(Q) for c in range(3))
            for e in range(len(f.indices)):
                ch = chain(k, e)
                for s in range(len(ch) - 1):
                    a, b = ch[s], ch[s + 1]
                    if use[(min(a, b), max(a, b))] != 1:
                        continue
                    ed = _sub(V[b], V[a])
                    if _dot(ed, ed) < 1e-6:
                        continue
                    out = _norm(_cross(fn, ed))
                    mid = tuple((V[a][c] + V[b][c]) / 2 for c in range(3))
                    if _dot(out, _sub(mid, centre)) < 0:
                        out = (-out[0], -out[1], -out[2])
                    for v in (a, b):
                        push.setdefault(v, []).append(out)
        for v, outs in push.items():
            dirs = []
            for o in outs:
                if all(_dot(o, d) < 0.999 for d in dirs):
                    dirs.append(o)
            s = tuple(sum(d[c] for d in dirs) for c in range(3))
            if _dot(s, s) < 0.25:
                continue  # opposite pushes cancel: leave the vertex where it is
            s = _norm(s)
            if v in tverts or any(abs(_dot(s, fn)) > 0.05 for fn in normals_of.get(v, ())):
                continue  # would leave a face's plane (or unstraighten a split edge)
            cosv = max(min(_dot(s, d) for d in dirs), 0.34)  # each edge moves by `dilate`
            p = V[v]
            P[v] = (p[0] + s[0] / cosv * dilate, p[1] + s[1] / cosv * dilate, p[2] + s[2] / cosv * dilate)

    def uv_of(i):
        return (float(mesh.uvs[i][0]), float(mesh.uvs[i][1])) if mesh.uvs else (0.0, 0.0)

    def build():
        out = []
        for k, f in enumerate(faces):
            n = len(f.indices)
            poly, corner_at, split_edge = [], [], []
            for e in range(n):
                a, b = f.indices[e], f.indices[(e + 1) % n]
                corner_at.append(len(poly))
                poly.append((P[a], uv_of(a)))
                ua, ub = uv_of(a), uv_of(b)
                ins = splits.get((k, e), ())
                split_edge.append(bool(ins))
                for t, m in ins:
                    poly.append((P[m], (ua[0] + (ub[0] - ua[0]) * t, ua[1] + (ub[1] - ua[1]) * t)))
            apex = None
            if not any(split_edge):
                # A few faces have a folded vertex order (cars 2, 3, 4, 6): fanned from corner 0
                # one triangle faces into the car (a hole from outside, a flap from the other
                # side). Start the fan from the first corner whose triangles all face the
                # visible side (stored normals point away from it).
                apex = 0
                vis = _norm((-f.normal[0], -f.normal[1], -f.normal[2]))
                pts = [p for p, _ in poly]
                for c0 in range(len(pts)):
                    order = pts[c0:] + pts[:c0]
                    ok = True
                    for t in range(1, len(order) - 1):
                        cr = _cross(_sub(order[t], order[0]), _sub(order[t + 1], order[0]))
                        ln = math.sqrt(_dot(cr, cr))
                        if ln > 1e-6 and _dot(cr, vis) / ln < 0.0:
                            ok = False
                            break
                    if ok:
                        apex = c0
                        break
            else:
                for e in range(n):
                    if not split_edge[e] and not split_edge[(e - 1) % n]:
                        apex = corner_at[e]
                        break
                if apex is None:
                    for e in range(n):
                        if len(splits.get((k, e), ())) == 1:
                            apex = corner_at[e] + 1  # the single inserted vertex of that edge
                            break
            out.append((poly, apex))
        return out

    def folded(k, poly, apex):
        # A fan triangle facing against the undilated face: the dilation folded the face.
        Q = [V[i] for i in faces[k].indices]
        if len(Q) < 3 or len(poly) < 3:
            return False
        n0 = _polygon_normal(Q)
        pts = [p for p, _ in poly]
        if apex is None:
            c = tuple(sum(p[j] for p in pts) / len(pts) for j in range(3))
            pts = [c] + pts + [pts[0]]
        else:
            pts = pts[apex:] + pts[:apex]
        for t in range(1, len(pts) - 1):
            cr = _cross(_sub(pts[t], pts[0]), _sub(pts[t + 1], pts[0]))
            ln = math.sqrt(_dot(cr, cr))
            if ln > 1e-3 and _dot(cr, n0) / ln < 0.5:
                return True
        return False

    out = build()
    for _ in range(8):
        bad = [k for k, (poly, apex) in enumerate(out) if folded(k, poly, apex)]
        if not bad:
            break
        for k in bad:
            for i in faces[k].indices:
                P[i] = tuple(V[i])
        out = build()
    _poly_cache[key] = (mesh, out)
    return out


SEAM_DILATE_UNITS = 10.0  # ~4 cm: closes the measured gaps (nearly all narrower) from both sides


def seam_skirts(records, out_v, out_i, max_step=0.3, min_step=0.003):
    """Road pieces also meet with small height steps (measured on MAP1's banked curve: a few
    centimetres at most). Overlapping in plan does not help there: a low view slips under the
    higher piece's edge and sees the sky. Wherever an open edge of an upward surface has a lower
    neighbouring surface just outside it, a vertical skirt hangs from the edge down past that
    surface, facing outward, with the edge's own texture. Returns the number of skirts."""
    tris = []
    for start, count, owner, k, mesh in records:
        n = out_v[start][1]
        if n[1] < 0.7:
            continue
        for t in range(1, count - 1):
            tris.append((start, start + t, start + t + 1))
    key = lambda p: (round(p[0], 3), round(p[1], 3), round(p[2], 3))
    use = {}
    for tri in tris:
        for k in range(3):
            a, b = key(out_v[tri[k]][0]), key(out_v[tri[(k + 1) % 3]][0])
            e = (min(a, b), max(a, b))
            use[e] = use.get(e, 0) + 1
    cell = 2.0
    grid = {}
    for j, tri in enumerate(tris):
        P = [out_v[i][0] for i in tri]
        for gx in range(int(math.floor(min(p[0] for p in P) / cell)), int(math.floor(max(p[0] for p in P) / cell)) + 1):
            for gz in range(int(math.floor(min(p[2] for p in P) / cell)), int(math.floor(max(p[2] for p in P) / cell)) + 1):
                grid.setdefault((gx, gz), []).append(j)

    def surface_below(x, z, y, skip):
        """Highest surface under (x, z) between y - max_step and y + min_step."""
        best = None
        for j in grid.get((int(math.floor(x / cell)), int(math.floor(z / cell))), ()):
            if j == skip:
                continue
            P = [out_v[i][0] for i in tris[j]]
            s = [(P[(k + 1) % 3][0] - P[k][0]) * (z - P[k][2]) - (P[(k + 1) % 3][2] - P[k][2]) * (x - P[k][0])
                 for k in range(3)]
            if not (all(c >= -1e-9 for c in s) or all(c <= 1e-9 for c in s)):
                continue
            nn = _cross(_sub(P[1], P[0]), _sub(P[2], P[0]))
            if abs(nn[1]) < 1e-9:
                continue
            h = P[0][1] - (nn[0] * (x - P[0][0]) + nn[2] * (z - P[0][2])) / nn[1]
            if y - max_step <= h <= y + min_step and (best is None or h > best):
                best = h
        return best

    skirts = 0
    for j, tri in enumerate(tris):
        P = [out_v[i][0] for i in tri]
        cx = sum(p[0] for p in P) / 3
        cz = sum(p[2] for p in P) / 3
        for k in range(3):
            ia, ib = tri[k], tri[(k + 1) % 3]
            a, b = out_v[ia][0], out_v[ib][0]
            if use[(min(key(a), key(b)), max(key(a), key(b)))] > 1:
                continue
            L = math.hypot(b[0] - a[0], b[2] - a[2])
            if L < 0.01:
                continue
            ox, oz = (b[2] - a[2]) / L, -(b[0] - a[0]) / L
            if ox * ((a[0] + b[0]) / 2 - cx) + oz * ((a[2] + b[2]) / 2 - cz) < 0:
                ox, oz = -ox, -oz
            drop = 0.0
            for t in (0.1, 0.5, 0.9):
                x, y, z = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
                h = surface_below(x + ox * 0.02, z + oz * 0.02, y, j)
                if h is not None and y - h > min_step:
                    drop = max(drop, y - h)
            if drop <= 0.0:
                continue
            depth = drop + 0.03
            pa, pn, ua, ca, pat, base, size = out_v[ia]
            pb, _, ub, _, _, _, _ = out_v[ib]
            quad = [pa, pb, (pb[0], pb[1] - depth, pb[2]), (pa[0], pa[1] - depth, pa[2])]
            uvs = [ua, ub, ub, ua]
            o = (ox, 0.0, oz)
            if _dot(_cross(_sub(quad[1], quad[0]), _sub(quad[2], quad[0])), o) < 0:
                quad, uvs = quad[::-1], uvs[::-1]
            # Shaded like the road it fills (its normal), not as a wall: facing away from the
            # sun a sideways normal turned the skirt into a dark line across the road.
            emit_polygon(out_v, out_i, quad, uvs, [pn] * 4, ((pat & 0xFF), ca, base, size))
            skirts += 1
    return skirts


def _convex_overlap(a, b):
    """Area of the intersection of two convex 2D polygons (Sutherland-Hodgman)."""
    def signed_area(p):
        return 0.5 * sum(p[k][0] * p[(k + 1) % len(p)][1] - p[(k + 1) % len(p)][0] * p[k][1]
                         for k in range(len(p)))
    if signed_area(a) < 0:
        a = a[::-1]
    poly = list(b)
    for k in range(len(a)):
        if len(poly) < 3:
            return 0.0
        p0, p1 = a[k], a[(k + 1) % len(a)]
        out = []
        for m in range(len(poly)):
            p, q = poly[m], poly[(m + 1) % len(poly)]
            sp = (p1[0] - p0[0]) * (p[1] - p0[1]) - (p1[1] - p0[1]) * (p[0] - p0[0])
            sq = (p1[0] - p0[0]) * (q[1] - p0[1]) - (p1[1] - p0[1]) * (q[0] - p0[0])
            if sp >= 0:
                out.append(p)
            if (sp >= 0) != (sq >= 0):
                t = sp / (sp - sq)
                out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
        poly = out
    return abs(signed_area(poly)) if len(poly) >= 3 else 0.0


def resolve_coplanar(records, out_v, cell=4.0, max_dist=0.004, min_area=1e-4):
    """Depth layers for the track (world space, metres). Pieces placed over each other in the
    same plane (road joins, kerbs, logos and shadows on the road, signs on facades) were
    resolved by the original's painter's order; with a depth buffer they flicker. Within one
    object the original face order decides; across objects the smaller polygon (the decal)
    goes on top. Returns (pairs, max layer)."""
    polys = []
    for rec, (start, count, owner, k, mesh) in enumerate(records):
        pts = [out_v[start + j][0] for j in range(count)]
        n = out_v[start][1]
        ax = max(range(3), key=lambda j: abs(n[j]))
        # Fan triangles with their own planes: quads of hillsides are not exactly flat.
        tris = []
        area = 0.0
        for t in range(1, count - 1):
            tri = (pts[0], pts[t], pts[t + 1])
            c = _cross(_sub(tri[1], tri[0]), _sub(tri[2], tri[0]))
            ln = math.sqrt(_dot(c, c))
            if ln < 1e-9:
                continue
            tn = (c[0] / ln, c[1] / ln, c[2] / ln)
            tris.append((tri, tn, _dot(tn, tri[0])))
            area += 0.5 * ln
        if tris:
            # Area-weighted normal: the first corner of a polygon can be almost degenerate.
            acc = [sum(tn[c] * 0.5 * math.sqrt(_dot(_cross(_sub(t[1], t[0]), _sub(t[2], t[0])),
                                                  _cross(_sub(t[1], t[0]), _sub(t[2], t[0]))))
                       for t, tn, _ in tris) for c in range(3)]
            n = _norm(acc)
            ax = max(range(3), key=lambda j: abs(n[j]))
            polys.append((pts, n, tris, ax, owner, k, mesh, area, rec))
    rec_of = [p[8] for p in polys]
    polys = [p[:8] for p in polys]
    grid = {}
    for idx, (pts, n, d, ax, *_rest) in enumerate(polys):
        i0, i1 = [j for j in range(3) if j != ax]
        for g0 in range(int(math.floor(min(p[i0] for p in pts) / cell)), int(math.floor(max(p[i0] for p in pts) / cell)) + 1):
            for g1 in range(int(math.floor(min(p[i1] for p in pts) / cell)), int(math.floor(max(p[i1] for p in pts) / cell)) + 1):
                grid.setdefault((ax, g0, g1), []).append(idx)

    def order_top(mesh, i, j):
        for order in mesh.orders:
            if i in order and j in order:
                return j if order.index(j) > order.index(i) else i
        return max(i, j)

    edges, free, seen = [], [], set()
    for (ax, _, _), ids in grid.items():
        i0, i1 = [j for j in range(3) if j != ax]
        for x in range(len(ids)):
            A = polys[ids[x]]
            for y in range(x + 1, len(ids)):
                a, b = ids[x], ids[y]
                if (a, b) in seen:
                    continue
                seen.add((a, b))
                B = polys[b]
                if _dot(A[1], B[1]) < 0.95:
                    continue
                ov = 0.0
                for ta, na, da in A[2]:
                    for tb, nb, db in B[2]:
                        if _dot(na, nb) < 0.999:
                            continue
                        if max(abs(_dot(na, q) - da) for q in tb) > max_dist or \
                           max(abs(_dot(nb, q) - db) for q in ta) > max_dist:
                            continue
                        tax = max(range(3), key=lambda j: abs(na[j]))
                        j0, j1 = [j for j in range(3) if j != tax]
                        ov += _convex_overlap([(q[j0], q[j1]) for q in ta],
                                              [(q[j0], q[j1]) for q in tb]) / max(abs(na[tax]), 1e-6)
                if ov < min_area:
                    continue
                if A[4] == B[4]:
                    top = a if order_top(A[6], A[5], B[5]) == A[5] else b
                elif ov >= 0.5 * min(A[7], B[7]) and A[7] < B[7] * 0.98:
                    top = a  # a decal: mostly on top of a bigger surface
                elif ov >= 0.5 * min(A[7], B[7]) and B[7] < A[7] * 0.98:
                    top = b
                else:
                    # Pieces overlapping at their joins (or same size): either may win, they
                    # only need different layers. Ordering them would stack a whole road in a
                    # chain of layers.
                    free.append((a, b) if A[4] > B[4] else (b, a))
                    continue
                edges.append((a + b - top, top))
    # Break cycles (the face order inside an object and the size rule can disagree): drop the
    # back edges of a depth-first walk, or the layers would climb to the cap.
    adj = {}
    for e, (bottom, top) in enumerate(edges):
        adj.setdefault(bottom, []).append((top, e))
    state, dropped = {}, set()
    for root in list(adj):
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(adj[root]))]
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[node] = 2
                stack.pop()
                continue
            child, e = nxt
            s = state.get(child, 0)
            if s == 1:
                dropped.add(e)
            elif s == 0:
                state[child] = 1
                stack.append((child, iter(adj.get(child, ()))))
    edges = [ed for e, ed in enumerate(edges) if e not in dropped]
    # Greedy colouring in topological order of the forced edges: each polygon takes the lowest
    # layer above all its forced bottoms that none of its already placed overlap partners
    # (free constraints) uses. Every constraint holds by construction (up to MAX_LAYER).
    bottoms, tops_of, partners, indeg = {}, {}, {}, {}
    nodes = set()
    for bottom, top in edges:
        bottoms.setdefault(top, []).append(bottom)
        tops_of.setdefault(bottom, []).append(top)
        indeg[top] = indeg.get(top, 0) + 1
        nodes.update((bottom, top))
    for x, y in free:
        partners.setdefault(x, []).append(y)
        partners.setdefault(y, []).append(x)
        nodes.update((x, y))
    import heapq
    ready = [v for v in nodes if indeg.get(v, 0) == 0]
    heapq.heapify(ready)
    layer = {}
    while ready:
        v = heapq.heappop(ready)
        lo = max((layer[u] + 1 for u in bottoms.get(v, ())), default=0)
        taken = {layer[u] for u in partners.get(v, ()) if u in layer}
        lv = lo
        while lv in taken:
            lv += 1
        layer[v] = min(lv, MAX_LAYER)
        for t in tops_of.get(v, ()):
            indeg[t] -= 1
            if indeg[t] == 0:
                heapq.heappush(ready, t)
    layer = {v: lv for v, lv in layer.items() if lv}
    bad = sum(1 for b, t in edges if layer.get(t, 0) <= layer.get(b, 0)) +         sum(1 for r, o in free if layer.get(r, 0) == layer.get(o, 0))
    if bad or dropped:
        print("  coplanar: %d cycle edges dropped, %d constraints unsatisfied" % (len(dropped), bad))
    edges += free
    for idx, lv in layer.items():
        start, count = records[rec_of[idx]][0], records[rec_of[idx]][1]
        for j in range(start, start + count):
            p, n, uv, color, pattern, base, size = out_v[j]
            out_v[j] = (p, n, uv, color, (pattern & ~0x3F00) | (lv << 8), base, size)  # keep flag bits
    return len(edges), max(layer.values(), default=0)


def tessellated_triangles(mesh, mats, xform, out_v, out_i, level=3, crease_deg=35.0, alpha=0.6):
    """Experimental "more polygons": Phong tessellation of every face (level^2 triangles per
    triangle) with smooth normals across edges flatter than crease_deg; sharper edges stay
    sharp. Textures and UVs are unchanged."""
    lifts = decal_lifts(mesh)
    vis = [_norm((-f.normal[0], -f.normal[1], -f.normal[2])) for f in mesh.faces]
    users = {}
    for k, f in enumerate(mesh.faces):
        for vi in f.indices:
            users.setdefault(vi, []).append(k)
    cos_crease = math.cos(math.radians(crease_deg))
    for k, f in enumerate(mesh.faces):
        mat = mats.lookup(f.material, f.colour)
        off = lifts.get(k, 0) * LIFT_UNITS
        P = [tuple(mesh.vertices[i][c] + vis[k][c] * off for c in range(3)) for i in f.indices]
        N = []
        for vi in f.indices:
            acc = [0.0, 0.0, 0.0]
            for j in users[vi]:
                if _dot(vis[j], vis[k]) >= cos_crease:
                    acc = [acc[c] + vis[j][c] for c in range(3)]
            N.append(_norm(acc))
        UV = [((float(mesh.uvs[i][0]), float(mesh.uvs[i][1])) if mesh.uvs else (0.0, 0.0)) for i in f.indices]
        for t in range(1, len(P) - 1):
            tri = (0, t, t + 1)
            A, B, C = (P[q] for q in tri)
            NA, NB, NC = (N[q] for q in tri)
            UA, UB, UC = (UV[q] for q in tri)

            def point(i, j):
                b = (1.0 - (i + j) / level, i / level, j / level)
                p = tuple(b[0] * A[c] + b[1] * B[c] + b[2] * C[c] for c in range(3))
                q = [0.0, 0.0, 0.0]
                for w, V, NV in ((b[0], A, NA), (b[1], B, NB), (b[2], C, NC)):
                    dd = _dot(_sub(p, V), NV)
                    q = [q[c] + w * (p[c] - dd * NV[c]) for c in range(3)]
                pos = tuple((1 - alpha) * p[c] + alpha * q[c] for c in range(3))
                nrm = _norm(tuple(b[0] * NA[c] + b[1] * NB[c] + b[2] * NC[c] for c in range(3)))
                uv = (b[0] * UA[0] + b[1] * UB[0] + b[2] * UC[0], b[0] * UA[1] + b[1] * UB[1] + b[2] * UC[1])
                return xform(pos), nrm, uv

            for i in range(level):
                for j in range(level - i):
                    tris = [((i, j), (i + 1, j), (i, j + 1))]
                    if i + j < level - 1:
                        tris.append(((i + 1, j), (i + 1, j + 1), (i, j + 1)))
                    for corners in tris:
                        vs = [point(*c) for c in corners]
                        emit_polygon(out_v, out_i, [v[0] for v in vs], [v[2] for v in vs], [v[1] for v in vs], mat)


INNER_SKIN_RGBA = 26 | (26 << 8) | (28 << 16) | (255 << 24)


def inner_skin(records, out_v, out_i):
    """Car bodies are open shells: wheel arches (the arch backing sits behind the body sides),
    the underside, gaps between the body blocks. The original's painter's order showed the black
    arch backing there; with back-face culling the panels' inner sides vanish and the road or
    the sky shows through the car. Every body polygon is emitted once more, reversed, as a dark
    flat face: from outside the copy is a back face (culled, no z-fighting with the panel), seen
    through an opening it is the car's dark interior. Not behind glass (pattern bit 15: the
    windows turned dark from inside, the cockpit's mirror grey, and from outside the shaded cabin
    and the drivers were hidden): glass is meant to be looked through. Behind see-through decals
    (pattern 6, alpha-tested cut-outs) not a flat dark face either (it filled their cut-outs from
    inside): the decal itself, reversed, with its texture and alpha test, so that its cut-outs stay
    open from both sides. (Without any copy, a single-sided cut-out part seen from behind was
    culled away: the CPU hole finder counted many times more see-through pixels on MAP1's cars.)"""
    for start, count, _owner, _k, _mesh in records:
        pattern, color, base, size = out_v[start][4], out_v[start][3], out_v[start][5], out_v[start][6]
        if pattern & PATTERN_REFLECTIVE:
            continue
        pts = [out_v[start + j][0] for j in range(count)]
        n = out_v[start][1]
        rev = [pts[0]] + pts[:0:-1]
        if (pattern & 0xFF) == PATTERN_ATLAS_ALPHA:
            uvs = [out_v[start + j][2] for j in range(count)]
            emit_polygon(out_v, out_i, rev, [uvs[0]] + uvs[:0:-1], [(-n[0], -n[1], -n[2])] * count,
                         (pattern, color, base, size))
            continue
        emit_polygon(out_v, out_i, rev, [(0.0, 0.0)] * count, [(-n[0], -n[1], -n[2])] * count,
                     (PATTERN_FLAT, INNER_SKIN_RGBA, 0, 0))


def round_tyre(blocks, centre, colour_rgba, xform, out_v, out_i, segments=28, *, shoulders=False):
    """Experimental full tyre replacing the original partial one (the original models only the
    part below the wheel arch): tread plus both sidewalls, same width and radius."""
    pts = []
    for b in blocks:
        d = [b.position[c] - centre[c] for c in range(3)]
        pts += [(v[0] + d[0], v[1] + d[1], v[2] + d[2]) for v in b.vertices]
    x0 = min(p[0] for p in pts)
    x1 = max(p[0] for p in pts)
    # Radius = the wheel centre's height above the road (model y = 0): the original tyre is an
    # irregular polygon (its corners at uneven distances from the centre) whose lowest corner
    # touches the road there, and the hub disc picture has the same radius. The farthest corner
    # made the round tyre a few centimetres too big: it sank into the road.
    r = centre[1] if centre[1] > 0 else max(math.sqrt(p[1] * p[1] + p[2] * p[2]) for p in pts)
    if shoulders:
        # Keep the exported span and sidewall recess behind each original
        # spinning disc. This path is only for fitted S1 cars in metres.
        from repair_shadow import closed_tyre
        tyre = closed_tyre(x0 / UNITS_PER_METRE, x1 / UNITS_PER_METRE, r / UNITS_PER_METRE,
                           disc_inset=4.0 / UNITS_PER_METRE, segments=segments)
        start = len(out_v)
        out_v.extend((tuple(p), tuple(n), tuple(uv), colour, pattern, base, size)
                     for p, n, uv, colour, pattern, base, size in tyre.tolist())
        out_i.extend(range(start, start + len(tyre)))
        return

    tread = (PATTERN_FLAT, colour_rgba(38, 38, 40), 0, 0)
    side = (PATTERN_FLAT, colour_rgba(20, 20, 22), 0, 0)

    def ring(x, a):
        return (x, r * math.cos(a), r * math.sin(a))

    def emit(model_pts, outward, mat):
        g = geometric_normal(model_pts)
        if _dot(g, outward) < 0:
            model_pts = list(reversed(model_pts))
        world = [xform(p) for p in model_pts]
        n = geometric_normal(world)
        emit_polygon(out_v, out_i, world, [(0.0, 0.0)] * len(world), [n] * len(world), mat)

    for s in range(segments):
        a0 = 2 * math.pi * s / segments
        a1 = 2 * math.pi * (s + 1) / segments
        am = (a0 + a1) / 2
        emit([ring(x0, a0), ring(x1, a0), ring(x1, a1), ring(x0, a1)], (0.0, math.cos(am), math.sin(am)), tread)
        # Inner side of the tread: the sidewalls sit 1.6 cm inside its edges, and at grazing
        # angles the open lip showed the road / sky through the culled tread.
        emit([ring(x0, a0), ring(x1, a0), ring(x1, a1), ring(x0, a1)], (0.0, -math.cos(am), -math.sin(am)), side)
        # Sidewalls slightly inside the tyre edges so the hub discs stay in front.
        xs0, xs1 = x0 + 4.0, x1 - 4.0
        emit([(xs1, 0.0, 0.0), ring(xs1, a0), ring(xs1, a1)], (1.0, 0.0, 0.0), side)
        emit([(xs0, 0.0, 0.0), ring(xs0, a1), ring(xs0, a0)], (-1.0, 0.0, 0.0), side)


def load_sky(bck_path):
    """Sky panorama (.BCK is a 512x256 PCX): returns (rgba rows for the atlas, fog, zenith).
    Fog is the haze just above the skyline, zenith the top rows."""
    from PIL import Image
    try:
        img = Image.open(bck_path).convert("RGBA")
    except OSError:
        return b"", (0.66, 0.74, 0.84), (0.28, 0.46, 0.78)
    if img.size != (512, 256):
        img = img.resize((512, 256))

    def avg(y0, y1):
        px = img.crop((0, y0, 512, y1)).tobytes()
        n = len(px) // 4
        return tuple(sum(px[c::4]) / n / 255.0 for c in range(3))

    halves = img.crop((0, 0, 256, 256)).tobytes() + img.crop((256, 0, 512, 256)).tobytes()
    return halves, avg(196, 206), avg(0, 24)


class RoadHeight:
    """Height of the road surface at (x, z): near-horizontal faces of road pieces (MMP list 0),
    then of other pieces, bucketed on a 2D grid. World units."""

    CELL = 2048

    def __init__(self, objects, inst):
        self.grids = ({}, {})
        for i in inst:
            if i.obj >= len(objects) or not objects[i.obj].lods[0]:
                continue
            m = objects[i.obj].lods[0][0]
            V = [scrtrack.transform(v, i) for v in m.vertices]
            grid = self.grids[0 if i.raw[1] == 1 else 1]  # raw[1] = 1: road piece
            for f in m.faces:
                P = [V[k] for k in f.indices]
                for t in range(1, len(P) - 1):
                    tri = (P[0], P[t], P[t + 1])
                    ax, ay, az = (tri[1][c] - tri[0][c] for c in range(3))
                    bx, by, bz = (tri[2][c] - tri[0][c] for c in range(3))
                    nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
                    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
                    if ln == 0 or abs(ny) / ln < 0.7:
                        continue  # walls and steep faces are not drivable
                    xs, zs = [p[0] for p in tri], [p[2] for p in tri]
                    for gx in range(int(min(xs) // self.CELL), int(max(xs) // self.CELL) + 1):
                        for gz in range(int(min(zs) // self.CELL), int(max(zs) // self.CELL) + 1):
                            grid.setdefault((gx, gz), []).append(tri)

    @staticmethod
    def _tri_height(tri, x, z):
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = tri
        det = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2)
        if det == 0:
            return None
        l0 = ((z1 - z2) * (x - x2) + (x2 - x1) * (z - z2)) / det
        l1 = ((z2 - z0) * (x - x2) + (x0 - x2) * (z - z2)) / det
        l2 = 1.0 - l0 - l1
        if min(l0, l1, l2) < -1e-4:
            return None
        return l0 * y0 + l1 * y1 + l2 * y2

    def heights(self, x, z):
        key = (int(x // self.CELL), int(z // self.CELL))
        for grid in self.grids:
            hs = [h for tri in grid.get(key, []) for h in [self._tri_height(tri, x, z)] if h is not None]
            if hs:
                return hs
        return []


def roadside_strip(i, n, vertices, roadside):
    """Keep a row's generated variation unless it turns the row through a wall."""
    from dataclasses import replace

    # A strip is a single upright plane. Its long axis passes through both
    # staggered rows of trunks, up to 3.5 m either side in trees.build_strip.
    ends = [(x, z) for x, y, z in vertices]
    axis = max((0, 1), key=lambda k: max(p[k] for p in ends) - min(p[k] for p in ends))
    a, b = min(ends, key=lambda p: p[axis]), max(ends, key=lambda p: p[axis])
    _, yaw, scale = veg_export.placement_hash(n)
    count = max(1, math.ceil(math.dist(a, b) * scale / (2 * UNITS_PER_METRE)))

    def crosses(placement):
        c, s = math.cos(yaw) * scale, math.sin(yaw) * scale
        for k in range(count + 1):
            x = a[0] + (b[0] - a[0]) * k / count
            z = a[1] + (b[1] - a[1]) * k / count
            px, _, pz = scrtrack.transform((x * c - z * s, 0, x * s + z * c), placement)
            if roadside.correction(px / UNITS_PER_METRE, pz / UNITS_PER_METRE, 3.5 * scale) is not None:
                return True
        return False

    if not crosses(i):
        return i
    # Counter the shared placement hash so both vegetation modes use the
    # authored orientation. Leave the variation alone if this would also cross.
    offset = round(yaw * scrtrack.ANGLE_SIGN * scrtrack.ANGLE_UNITS / (2 * math.pi))
    aligned = replace(i, angle=(i.angle + offset) % scrtrack.ANGLE_UNITS)
    return i if crosses(aligned) else aligned


def roadside_placements(inst, posts, plants, road, roadside, strips=None):
    """Keep both vegetation renderers on the same side of the wall.

    The placement origin can be high in the crown. Measure the lower part
    of each rebuilt model, including its offset from the rotation axis.
    """
    from dataclasses import replace

    feet = {}
    for obj in posts:
        vertices = [p for poly in plants[obj][0] for p in poly[0]]
        bottom = min(y for x, y, z in vertices)
        # Include the tallest car-height section at the smallest placement scale.
        radius = max(math.hypot(x, z) for x, y, z in vertices
                     if y <= bottom + 3.0 * UNITS_PER_METRE)
        feet[obj] = bottom, radius
    placed = list(inst)
    for n, i in enumerate(inst):
        if strips and i.obj in strips:
            placed[n] = roadside_strip(i, n, strips[i.obj], roadside)
        if i.obj not in feet:
            continue
        scale = veg_export.placement_hash(n)[2] if plants[i.obj][1] else 1.0
        bottom, radius = (v * scale for v in feet[i.obj])
        x, z = i.x, i.z
        for _ in range(4):  # An adjoining wall may be closer after clearing a corner.
            shift = roadside.correction(x / UNITS_PER_METRE, z / UNITS_PER_METRE, radius / UNITS_PER_METRE)
            if shift is None:
                break
            x += round(shift[0] * UNITS_PER_METRE)
            z += round(shift[1] * UNITS_PER_METRE)
        if (x, z) == (i.x, i.z):
            continue
        # At a bridge, leave trees on a different level alone. Keep a relocated
        # foot seated on the verge without snapping it to an overhead surface.
        base = i.y + bottom
        ground = road.heights(i.x, i.z)
        if ground and min(abs(h - base) for h in ground) > 3.0 * UNITS_PER_METRE:
            continue
        y = i.y
        support = road.heights(x, z)
        if support:
            nearest = min(support, key=lambda h: abs(h - base))
            if abs(nearest - base) <= 3.0 * UNITS_PER_METRE:
                y = round(nearest - bottom - 0.1 * UNITS_PER_METRE)
        placed[n] = replace(i, x=x, y=y, z=z)
    return placed


def spline_paths(extract_dir, track, road: RoadHeight):
    """Opponent racing lines resampled every ~1 m with road heights, in metres."""
    path = os.path.join(extract_dir, track, track + "OPP.SPL")
    if not os.path.exists(path):
        return []
    out = []
    for s in scrspl.parse(open(path, "rb").read()):
        if len(s.points) < 3:
            continue
        ordered = scrspl.linked_order(s)
        longest = max(math.dist((a.p[0], a.p[2]), (b.p[0], b.p[2]))
                      for a, b in zip(ordered, ordered[1:] + ordered[:1]))
        dense = scrspl.sample(s, steps=max(32, int(longest / (UNITS_PER_METRE * 0.5))))
        # Uniform resampling (~1 m) along the curve in the xz plane.
        pts, acc = [dense[0]], 0.0
        for a, b in zip(dense, dense[1:] + dense[:1]):
            acc += math.dist((a[0], a[2]), (b[0], b[2]))
            if acc >= UNITS_PER_METRE:
                pts.append(b)
                acc = 0.0
        # The loop closes on the first point: drop a near-duplicate last sample.
        if len(pts) > 2 and math.dist((pts[-1][0], pts[-1][2]), (pts[0][0], pts[0][2])) < UNITS_PER_METRE * 0.5:
            pts.pop()
        ys, prev = [], None
        for x, _, z in pts:
            hs = road.heights(x, z)
            if hs:
                y = max(hs) if prev is None else min(hs, key=lambda h: abs(h - prev))
            else:
                y = prev if prev is not None else 0.0
            ys.append(y)
            prev = y
        n = len(ys)
        smooth = [sum(ys[(k + d) % n] for d in range(-3, 4)) / 7 for k in range(n)]
        # Bank: road height 2 m left and right of the line (same surface as the line).
        half = 2.0 * UNITS_PER_METRE
        raw = []
        for k, (x, _, z) in enumerate(pts):
            xa, _, za = pts[k - 1]
            xb, _, zb = pts[(k + 1) % n]
            dx, dz = xb - xa, zb - za
            ln = math.hypot(dx, dz) or 1.0
            rx, rz = dz / ln, -dx / ln  # right = up x forward

            def side(px, pz, yc=smooth[k]):
                hs = road.heights(px, pz)
                h = min(hs, key=lambda v: abs(v - yc)) if hs else None
                return h if h is not None and abs(h - yc) < 0.8 * UNITS_PER_METRE else None
            hl, hr = side(x - rx * half, z - rz * half), side(x + rx * half, z + rz * half)
            raw.append(math.atan2(hl - hr, 2 * half) if hl is not None and hr is not None else None)
        filled = [b if b is not None else 0.0 for b in raw]
        bank = [max(-0.5, min(0.5, sum(filled[(k + d) % n] for d in range(-6, 7)) / 13)) for k in range(n)]
        out.append([(x / UNITS_PER_METRE, y / UNITS_PER_METRE, z / UNITS_PER_METRE, b)
                    for (x, _, z), y, b in zip(pts, smooth, bank)])
    return out


def build_path(objects, inst):
    """Approximate racing line: centres of road pieces (MMP list 0), chained by nearest
    neighbour, smoothed and resampled every 2 m."""
    pts = []
    for i in inst:
        if i.list_index != 0 or i.obj >= len(objects) or not objects[i.obj].lods[0]:
            continue
        vs = [scrtrack.transform(v, i) for v in objects[i.obj].lods[0][0].vertices]
        cx = (min(p[0] for p in vs) + max(p[0] for p in vs)) / 2
        cz = (min(p[2] for p in vs) + max(p[2] for p in vs)) / 2
        cy = sum(p[1] for p in vs) / len(vs)
        pts.append((cx / UNITS_PER_METRE, cy / UNITS_PER_METRE, cz / UNITS_PER_METRE))
    if len(pts) < 4:
        return []
    chain = [pts.pop(0)]
    while pts:
        last = chain[-1]
        k = min(range(len(pts)), key=lambda j: (pts[j][0] - last[0]) ** 2 + (pts[j][2] - last[2]) ** 2)
        chain.append(pts.pop(k))
    for _ in range(4):  # Chaikin-style smoothing on a closed loop
        n = len(chain)
        chain = [tuple((chain[j - 1][c] + 2 * chain[j][c] + chain[(j + 1) % n][c]) / 4 for c in range(3))
                 for j in range(n)]
    out = []
    n = len(chain)
    for j in range(n):
        a, b = chain[j], chain[(j + 1) % n]
        seg = math.dist(a, b)
        steps = max(1, int(seg / 2.0))
        for s in range(steps):
            t = s / steps
            out.append(tuple(a[c] + (b[c] - a[c]) * t for c in range(3)))
    return out


def main():
    # The car argument is kept for compatibility; all AUTO0x models are exported.
    extract_dir, track, _car_name, out_path = sys.argv[1:5]
    # Complete round tyres by default (the original ones only cover the part below the arch);
    # --original-tyres keeps them. --tessellate: experimental smoothed bodies (no real gain).
    original_tyres = "--original-tyres" in sys.argv[5:]
    tessellate = "--tessellate" in sys.argv[5:]
    gfx = os.path.join(extract_dir, track + "H")
    pal = load_palette(os.path.join(gfx, track + ".COL"))
    mlb = open(os.path.join(gfx, track + ".MLB"), "rb").read()
    mats = Materials(mlb, pal)
    if flipbook is not None and "--no-anim" not in sys.argv[5:]:
        mats.flipbooks = flipbook.Flipbooks(mlb)
        mats.animate = True
    objects, inst = scrtrack.load_track(extract_dir, track)
    detail = None
    if "--detail-layout" in sys.argv[5:]:
        from s1_detail import DetailLayout
        detail = DetailLayout(objects, inst, *scrtrack.load_track(extract_dir, track, hi=False))
    poses = None
    if "--scenery-poses" in sys.argv[5:]:
        from s1_poses import PoseExport
        with open(os.path.join(gfx, track + ".UNR"), "rb") as source:
            poses = PoseExport(track, source.read(), inst)

    vertices, indices, parts = [], [], []

    def to_m(p):
        return (p[0] / UNITS_PER_METRE, p[1] / UNITS_PER_METRE, p[2] / UNITS_PER_METRE)

    start = len(indices)
    used = 0
    records = []
    # Sprite plants (crossed textured quads) rebuilt in 3D from their own texels; --sprites keeps
    # the original quads.
    # Replacement geometry per object: {object: (polys, vary)}. polys: list of (points in
    # object units, uvs 0..255 of the material, material tuple (pattern | flags, colour, base,
    # size), per-vertex shade 0..1, per-vertex coverage 0..1[, per-vertex normals]); vary: turn
    # and scale each placement a little (plants), False keeps the placement as it is (signs).
    plants = {}
    # Objects rebuilt by vegetation3d (classic plants): their triangles go to the end of the track
    # part, so the engine can cut them off when it draws the realistic trees.
    veg_objs = set()
    posts = set()
    strips = {}
    plant_indices = []
    if "--sprites" not in sys.argv[5:]:
        for o in sorted(set(i.obj for i in inst if i.obj < len(objects))):
            blocks = objects[o].lods[0]
            if not blocks:
                continue
            kind = vegetation3d.classify(blocks, mats)  # a plant, by its shape and texels
            if kind:
                polys = vegetation3d.build(blocks, mats, kind, seed=o)
                if polys:
                    plants[o] = (polys, True)
                    veg_objs.add(o)
                    if kind in ("tree", "pine", "palm"):
                        posts.add(o)
                    elif kind == "strip":
                        strips[o] = blocks[0].vertices
                continue
            if props3d is not None:
                kind = props3d.classify(blocks, mats)
                if kind:
                    polys = props3d.build(blocks, mats, kind, seed=o)
                    if polys:
                        plants[o] = (polys, props3d.VARY.get(kind, False))
                        if kind == "lamp":
                            posts.add(o)
    road = RoadHeight(objects, inst)
    roadside = None
    if "--roadside-clearance" in sys.argv[5:]:
        roadside = street_lamps.Roadside.from_layout(objects, inst, os.path.join(gfx, track + ".MMP"))
        inst = roadside_placements(inst, posts, plants, road, roadside, strips)
    plant_instances = 0
    for n_inst, i in enumerate(inst):
        if i.obj >= len(objects) or not objects[i.obj].lods[0]:
            continue
        plant = i.obj in veg_objs
        output = plant_indices if plant else indices
        begin = len(output)
        if i.obj in plants:
            polys, vary = plants[i.obj]
            # Plants: each placement turned and scaled a little, so copies do not look identical.
            h = (n_inst * 2654435761) & 0xFFFFFFFF
            yaw = (h & 0xFFFF) / 65536.0 * 2 * math.pi if vary else 0.0
            sc = 0.9 + ((h >> 16) & 0xFF) / 255.0 * 0.2 if vary else 1.0
            cy, sy = math.cos(yaw), math.sin(yaw)

            def xf(v, i=i, cy=cy, sy=sy, sc=sc):
                x, y, z = v[0] * cy - v[2] * sy, v[1], v[0] * sy + v[2] * cy
                bottom = -0.0
                return to_m(scrtrack.transform((x * sc, y * sc + bottom, z * sc), i))

            for poly in polys:
                pts, uvs, mat, shades, covs = poly[:5]
                q = [xf(p) for p in pts]
                if len(poly) > 5:  # smooth normals, rotated like the points
                    nl = []
                    for p, nn, qp in zip(pts, poly[5], q):
                        e = xf((p[0] + nn[0] * 64.0, p[1] + nn[1] * 64.0, p[2] + nn[2] * 64.0))
                        nl.append(_norm(_sub(e, qp)))
                else:
                    nl = [_polygon_normal(q)] * len(q)
                pattern, _, base, size = mat
                start_v = len(vertices)
                for p, uv, sh, cv, n in zip(q, uvs, shades, covs, nl):
                    s8 = int(max(0.0, min(1.0, sh)) * 255)
                    a8 = int(max(0.0, min(1.0, cv)) * 255)
                    if mats.flipbooks is not None:
                        # 3D props of an animated texture (banners, flags) run its frames too;
                        # any other coverage keeps clear of the flipbook mark.
                        if not (pattern & 0x4000) and mats.flipbooks.has(base, size):
                            a8 = flipbook.FLIPBOOK_ALPHA
                        elif a8 == flipbook.FLIPBOOK_ALPHA:
                            a8 = 252
                    vertices.append((p, n, uv, s8 | (s8 << 8) | (s8 << 16) | (a8 << 24), pattern, base, size))
                for t in range(1, len(q) - 1):
                    output += [start_v, start_v + t, start_v + t + 1]
            if detail:
                detail.record(n_inst, plant, begin, len(output) - begin)
            plant_instances += 1
            used += 1
            continue
        # Every block of the object, at its own position (most objects have one, at the origin).
        for n_block, mesh in enumerate(objects[i.obj].lods[0]):
            bp = mesh.position
            first = len(indices)
            face_triangles(mesh, mats,
                           lambda v, i=i, bp=bp: to_m(scrtrack.transform((v[0] + bp[0], v[1] + bp[1], v[2] + bp[2]), i)),
                           vertices, indices, layers={}, records=records, owner=(n_inst, n_block),
                           dilate=0.0 if "--no-dilate" in sys.argv[5:] else SEAM_DILATE_UNITS)
            if poses is not None:
                poses.capture(i, n_block, mesh, first - start, len(indices) - first)
        if detail:
            detail.record(n_inst, False, begin, len(indices) - begin)
        used += 1
    if plants:
        print("  3D plants: %d kinds rebuilt, %d placements" % (len(plants), plant_instances))
    if props3d is not None and hasattr(props3d, "add_fixtures") and "--no-fixtures" not in sys.argv[5:]:
        # Tunnel light fixtures (tools/props3d.py): 3D housings with lit diffusers over the lamps
        # painted on tunnel ceilings and walls; their lights go to <out>_lights.bin.
        n_fix, n_tri, lights = props3d.add_fixtures(objects, inst, mats, vertices, indices,
                                                     os.path.splitext(out_path)[0] + "_lights.bin")
        print("  tunnel fixtures: %d (%d lit), %d triangles" % (n_fix, len(lights), n_tri))
    if props3d is not None and hasattr(props3d, "add_crowds") and not {"--no-crowd", "--sprites"} & set(sys.argv[5:]):
        # 3D spectators on the stands (tools/crowd3d.py), animated by the vertex shader (pattern 9).
        print("  crowd: %s" % props3d.add_crowds(objects, inst, mats, vertices, indices,
                                                  os.path.join(extract_dir, track, track + "OPP.SPL"), track))
    pairs, top_layer = resolve_coplanar(records, vertices)
    print("  coplanar overlaps resolved: %d pairs, %d layers" % (pairs, top_layer))
    if ground_fill is not None and "--no-ground-fill" not in sys.argv[5:]:
        # The void beside the road (no ground in the data) showed the sky panorama's bottom.
        # Inside the track part, before anything appended to its end (feat/vegetation's classic
        # plant range).
        polys = [([vertices[s + j][0] for j in range(n)], vertices[s][1], [vertices[s + j][2] for j in range(n)],
                  (vertices[s][4], vertices[s][3], vertices[s][5], vertices[s][6]),
                  inst[o[0]].raw[1] == 1) for s, n, o, _k, _m in records]
        print("  ground fill: %s" % ground_fill.build(
            polys, mats,
            lambda p, uv, nrm, mat: emit_polygon(vertices, indices, p, uv, [nrm] * len(p),
                                                 (mat[0], (mat[1] & 0xFFFFFF) | (GROUND_FILL_ALPHA << 24), mat[2], mat[3])),
            horizon=ground_fill.sky_bottom(os.path.join(gfx, track + ".BCK"))))
    # Waterfalls (tools/waterfalls.py): faces of the original's animated water materials become
    # falling sheets (pattern 10), a plunge pool (pattern 11) is added at the foot of each fall,
    # and the water share of every texel goes into the atlas alpha (below). --no-waterfalls keeps
    # the original faces (frame 0, alpha-tested).
    water_alpha = {}
    if waterfalls is not None and "--no-waterfalls" not in sys.argv[5:]:
        mat_offsets = sorted({f.material for o in objects for b in o.lods[0] for f in b.faces})
        water_alpha, text = waterfalls.apply(vertices, indices, start,
                                             waterfalls.WaterMaterials(mlb, pal).by_key(mat_offsets))
        print("  waterfalls: %s" % text)
    if "--no-skirts" not in sys.argv[5:]:
        print("  seam skirts: %d" % seam_skirts(records, vertices, indices))
    if street_lamps is not None and "--no-street-lamps" not in sys.argv[5:]:
        # Street lamps and floodlights of the city sections (tools/street_lamps.py), standing on
        # the ground fill too, clear of the classic plants; their lights join the tunnel
        # fixtures' (written above) in <out>_lights.bin.
        stem = os.path.splitext(out_path)[0]
        fixtures = props3d.read_lights(stem + "_lights.bin") if props3d is not None and hasattr(props3d, "add_fixtures") \
            and "--no-fixtures" not in sys.argv[5:] and os.path.exists(stem + "_lights.bin") else []
        print("  street lamps: %s" % street_lamps.add_street_lamps(
            objects, inst, mats, vertices, indices, spline_paths(extract_dir, track, road), track,
            stem + "_lights.bin", fixtures, plant_indices, stem + "_lamps.json", roadside=roadside))
    # Classic plants last in the track part: the engine cuts this range off when it draws the
    # realistic vegetation (VEG1) and keeps it with --veg-classic or without VEG1.
    classic = (len(indices), len(plant_indices))
    indices += plant_indices
    parts.append(("track", start, len(indices) - start, 0, 0, (0.0, 0.0, 0.0), 0.0))

    mats.animate = False  # car materials: their frames are lamp states, switched by the engine
    model = 0
    for k in range(10):
        car_path = os.path.join(gfx, "AUTO%02d.3DX" % k)
        if not os.path.exists(car_path):
            continue
        car = scr3d.parse_object(open(car_path, "rb").read())
        # LOD0 blocks are parts: blocks at the origin form the body (centre, nose, tail,
        # lights); the others are tyre + hub disc pairs sharing a wheel centre.
        start = len(indices)
        wheels = {}
        body, body_blocks = [], []
        lamps = {}  # kind -> [(block, [face indices], on frame)]
        for part in car.lods[0]:
            for fi, f in enumerate(part.faces):
                lk = mats.lamp(f.material)
                if lk and tuple(part.position) == (0, 0, 0):
                    mats.frame_override[f.material] = lk[1]
                    group = lamps.setdefault(lk[0], {})
                    group.setdefault(id(part), (part, [], {}))[1].append(fi)
                    group[id(part)][2][f.material] = lk[2]
        for part in car.lods[0]:
            x, _, z = part.position
            if tuple(part.position) == (0, 0, 0):
                xf = to_m
                if arch_backing(part):
                    # The original drew the wheel-arch backing before the body, so the body covers
                    # it except inside the arches; with a depth buffer it must sit behind the body
                    # sides: pull it towards the car's centre plane.
                    xf = lambda v: to_m((v[0] * 0.78, v[1], v[2]))
                if tessellate:
                    tessellated_triangles(part, mats, xf, vertices, indices)
                else:
                    face_triangles(part, mats, xf, vertices, indices, layers={}, records=body,
                                   owner=len(body_blocks))
                    body_blocks.append(part.name)
            else:
                # Corner of the car: front = -Z (the nose), left = +X.
                wheels.setdefault(("f" if z < 0 else "b") + ("l" if x > 0 else "r"), []).append(part)
        # Body blocks (centre, nose, tail, lights) overlap each other like the track pieces.
        resolve_coplanar(body, vertices, cell=0.5)
        if "--no-inner-skin" not in sys.argv[5:]:
            inner_skin(body, vertices, indices)
        mats.frame_override = {}
        parts.append(("auto%02d" % k, start, len(indices) - start, 1, model, (0.0, 0.0, 0.0), 0.0))
        # Lamps lit (brake lights; car 6's exhaust): the same faces with the lit frame, a few
        # depth layers above the body, drawn only while braking / accelerating hard.
        for kind, group in sorted(lamps.items()):
            start = len(indices)
            for part, faces, on_frames in group.values():
                sub_mesh = types.SimpleNamespace(vertices=part.vertices, uvs=part.uvs, orders=[], name=part.name,
                                                 position=part.position, faces=[part.faces[i] for i in faces])
                mats.frame_override = dict(on_frames)
                face_triangles(sub_mesh, mats, to_m, vertices, indices, layers={i: 12 for i in range(len(faces))})
            mats.frame_override = {}
            parts.append(("auto%02d_lamps" % k, start, len(indices) - start, kind, model, (0.0, 0.0, 0.0), 0.0))
        for corner, blocks in sorted(wheels.items()):
            # Wheel centre = the tyre's position (flag 0x1); a hub disc keeps its own offset.
            tyre = next((b for b in blocks if b.flags & 0x1), blocks[0])
            centre = tyre.position
            tyres = [b for b in blocks if not (b.flags & 0x800)]
            hubs = [b for b in blocks if b.flags & 0x800]
            # Tyre (kind 2): steers. The original tyre covers only the part below the arch, so
            # it must not spin; the hub disc (kind 3) carries the rotation, as in the game.
            start = len(indices)
            if not original_tyres:
                # AUTO00 gets its own open-rim tyres in repair_shadow.
                round_tyre(tyres, centre, lambda r, g, b: r | (g << 8) | (b << 16) | (255 << 24), to_m,
                           vertices, indices, shoulders=k != 0 and "--rebuild-cars" in sys.argv[5:])
            else:
                for part in tyres:
                    d = [part.position[c] - centre[c] for c in range(3)]
                    face_triangles(part, mats, lambda v, d=d: to_m((v[0] + d[0], v[1] + d[1], v[2] + d[2])),
                                   vertices, indices)
            parts.append(("auto%02d_%s" % (k, corner), start, len(indices) - start, 2, model,
                          to_m(centre), centre[1] / UNITS_PER_METRE))
            start = len(indices)
            for part in hubs:
                d = [part.position[c] - centre[c] for c in range(3)]
                face_triangles(part, mats, lambda v, d=d: to_m((v[0] + d[0], v[1] + d[1], v[2] + d[2])),
                               vertices, indices)
            parts.append(("auto%02d_%s_hub" % (k, corner), start, len(indices) - start, 3, model,
                          to_m(centre), centre[1] / UNITS_PER_METRE))
        model += 1

    paths = spline_paths(extract_dir, track, road)
    if not paths:
        paths = [[(p[0], p[1], p[2], 0.0) for p in build_path(objects, inst)]]

    # Realistic vegetation (tools/trees.py): prototypes after the cars, texture layers below the
    # sky panorama, VEG1 chunk after the paths. --no-veg3d: classic plants only.
    veg_chunk, veg_layers = b"", b""
    if veg_export is not None and "--no-veg3d" not in sys.argv[5:] and "--sprites" not in sys.argv[5:]:
        veg_chunk, veg_layers = veg_export.export(objects, inst, mats, track, extract_dir, gfx, mlb, vertices,
                                                  indices, parts[0][1], classic, paths, out_path, detail=detail)

    atlas_w = 256
    mlb_rows = (len(mlb) + atlas_w - 1) // atlas_w
    padded = mlb + b"\0" * (atlas_w * mlb_rows - len(mlb))
    # Palette index 0 is the transparent colour (tree billboards, fences): alpha 0.
    lut = [bytes((pal[k * 3], pal[k * 3 + 1], pal[k * 3 + 2], 0 if k == 0 else 255)) for k in range(256)]
    atlas = b"".join(lut[b] for b in padded)
    if water_alpha:
        atlas = waterfalls.patch_atlas(atlas, water_alpha)

    sky_rgba, fog, sky_top = load_sky(os.path.join(gfx, track + ".BCK"))
    sky_row = mlb_rows if sky_rgba else 0
    atlas += sky_rgba
    atlas += veg_layers  # realistic vegetation texture layers (addresses fixed in veg_export.export)
    atlas_h = mlb_rows + (len(sky_rgba) + len(veg_layers)) // (atlas_w * 4)
    if mats.flipbooks is not None:
        # Frame tables of the animated textures, one row each after everything else.
        table, rows, patched = mats.flipbooks.finish(vertices, atlas_h, atlas_w)
        atlas += table
        atlas_h += rows
        print("  flipbooks: %s; %d vertices" % (mats.flipbooks.summary(), patched))

    with open(out_path, "wb") as f:
        f.write(b"SCRM" + struct.pack("<I", 5))
        f.write(struct.pack("<6I", len(vertices), len(indices), len(parts), atlas_w, atlas_h, len(paths)))
        f.write(struct.pack("<I", sky_row))
        f.write(struct.pack("<6f", *fog, *sky_top))
        for name, s, n, kind, owner, offset, radius in parts:
            f.write(name.encode()[:31].ljust(32, b"\0") + struct.pack("<4I4f", s, n, kind, owner, *offset, radius))
        for p, n, uv, color, pattern, base, size in vertices:
            f.write(struct.pack("<8f4I", *p, *n, *uv, color, pattern, base, size))
        f.write(struct.pack("<%dI" % len(indices), *indices))
        f.write(atlas)
        for p in paths:
            f.write(struct.pack("<I", len(p)))
            for q in p:
                f.write(struct.pack("<4f", *q))  # x, y, z (m), bank (rad, + = right side lower)
        f.write(veg_chunk)
        if detail:
            f.write(detail.encode(inst, classic[0], parts[0][2], UNITS_PER_METRE))
    if surfaces is not None and "--no-surfaces" not in sys.argv[5:]:
        # SURF after VEG1: older loaders stop before it.
        src = SURFACE_SOURCE or surfaces.Source("S1", track=track, mlb=mlb)
        v_inst, v_block = surfaces.vertex_owners(len(vertices), records)
        surfaces.build(out_path, v_inst, v_block, inst, objects, src, parts[0][1], parts[0][2])

    exported_vertices, exported_indices = len(vertices), len(indices)
    if any(p[0] == "auto00" and p[3] == 1 for p in parts):
        # The Shadow's repair, guarded by the car's identity: its wheels at the pivots of the member it was exported
        # from (AUTO00.3DX of this track's graphics archive, read again from the user's extraction); its windows are
        # that model's reflection faces.
        from repair_shadow import repair, source_pivots, source_windows
        if repair(out_path, pivots=source_pivots(extract_dir, track), windows=source_windows(extract_dir, track)):
            with open(out_path, "rb") as f:
                exported_vertices, exported_indices = struct.unpack_from("<2I", f.read(16), 8)

    if "--rebuild-cars" in sys.argv[5:]:
        from s1_bodies import rebuild
        rebuild(out_path, extract_dir, track)
        with open(out_path, "rb") as f:
            exported_vertices, exported_indices = struct.unpack_from("<2I", f.read(16), 8)

    if terrain_blend is not None and "--no-terrain-blend" not in sys.argv[5:]:
        # Last, on the file as written (it re-aligns VEG1 and any SURF chunk after its refinement):
        # the ground near a boundary between materials of different classes gets the blend data.
        terrain_blend.apply(out_path, out_path, track=track, mlb=mlb)
        with open(out_path, "rb") as f:
            exported_vertices, exported_indices = struct.unpack_from("<2I", f.read(16), 8)

    if poses is not None:
        poses.write(out_path, parts[0], indices)
    cars = sum(1 for p in parts if p[3] == 1)
    lamp_parts = sum(1 for p in parts if p[3] in (4, 5))
    banks = [abs(q[3]) for p in paths for q in p]
    print("  lamp parts %d; racing-line bank max %.1f deg" % (lamp_parts, math.degrees(max(banks)) if banks else 0.0))
    wheel_parts = sum(1 for p in parts if p[3] in (2, 3))
    print("  %d car bodies, %d wheels" % (cars, wheel_parts))
    print("%s: %d instances, %d vertices, %d triangles, %d cars, atlas %dx%d, fog %s" % (
        out_path, used, exported_vertices, exported_indices // 3, cars, atlas_w, atlas_h,
        tuple(round(c, 2) for c in fog)))
    for k, p in enumerate(paths):
        steps = [math.dist(p[j], p[(j + 1) % len(p)]) for j in range(len(p))]
        ys = [q[1] for q in p]
        print("  path %d: %d points, %.0f m, max step %.1f m, height %.1f..%.1f m" % (
            k, len(p), sum(steps), max(steps), min(ys), max(ys)))


if __name__ == "__main__":
    main()
