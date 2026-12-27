"""Additional checks for parsed S2 exports in the standalone track review."""

import numpy as np

import flipbook


def _check_surfaces(scene, kinds):
    surf = scene.surf
    if surf is None or not surf.entries:
        raise ValueError("missing SURF entries")
    # Entry zero means no surface. It cannot supply a missing road kind.
    if surf.entries[0].kind != -1:
        raise ValueError("SURF entry zero has a road kind")
    faces = set(np.unique(surf.face_ids).tolist())
    for entry in faces.union(surf.materials.values()):
        if not 0 <= entry < len(surf.entries):
            raise ValueError(f"invalid SURF entry reference {entry}")
        kind = surf.entries[entry].kind
        if kind != -1 and kind not in kinds:
            raise ValueError(f"SURF entry {entry} references unknown road kind {kind}")
    if not any(surf.entries[i].kind != -1 for i in faces):
        raise ValueError("no SURF face references a road kind")

    # SURF material keys use the same linear atlas addresses as vertices.
    # Inclusive texture extents may cross a row but must fit the whole atlas.
    for base, size in surf.materials:
        u, v = size & 0xffff, size >> 16
        if u >= scene.atlas_w or base + v * scene.atlas_w + u >= scene.atlas_w * scene.atlas_h:
            raise ValueError(f"SURF material ({base}, {size}) outside atlas")


def _check_flipbooks(scene):
    v = scene.vertices
    marked = (np.isin(v["pattern"] & 255, (5, 6)) & ((v["pattern"] & flipbook.SHADE_FLAG) == 0)
              & ((v["color"] >> 24) == flipbook.FLIPBOOK_ALPHA))
    if not marked.any():
        return
    if scene.atlas_w != flipbook.ATLAS_WIDTH:
        raise ValueError("invalid flipbook atlas width")
    atlas = np.frombuffer(scene.atlas, np.uint8).reshape(scene.atlas_h, scene.atlas_w, 4)
    rows = atlas.view("<u4").reshape(scene.atlas_h, scene.atlas_w)
    # FindFlipbooks in src/Flipbook.cpp keeps the first valid ANM1 row for
    # each material. A later valid row cannot override the vertex colour.
    first = {}
    for row in np.flatnonzero(rows[:, 0] == flipbook.MAGIC):
        base, size, count = map(int, rows[row, 1:4])
        delta = int(row) - (base >> 8)
        if (base, size) in first or not 0 <= delta <= 0xffff or not 2 <= count <= flipbook.MAX_FRAMES:
            continue
        colour = (flipbook.FLIPBOOK_ALPHA << 24) | ((count - 1) << 16) | delta
        try:
            flipbook.atlas_sequence(atlas, base, size, colour)
        except ValueError:
            continue  # Unrelated texels may happen to start with the magic.
        first[base, size] = colour
    for vertex in v[marked]:
        key = int(vertex["tex_base"]), int(vertex["tex_size"])
        if first.get(key) != int(vertex["color"]):
            raise ValueError(f"animated material {key} does not reference its first valid ANM1 table")


def check_scene(scene, kinds):
    """Check a loaded SCRM against the road kinds returned by check_sources."""
    _check_surfaces(scene, kinds)
    _check_flipbooks(scene)
