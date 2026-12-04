"""Local Shadow bonnet artwork repair; unrelated texels and alpha stay unchanged."""

import operator
import os
from pathlib import Path
import struct
import tempfile

import numpy as np
from PIL import Image

BONNET_SIZE = 64 | (34 << 16)
_HD_HEADER = struct.Struct('<4s5I')
_HD_RECORD = struct.Struct('<6I')
_POLYGON = np.array(((52.5, 4), (63, 4), (63, 22), (58, 22), (57, 18), (53, 9)), dtype=float)
_MAX_SCALE = 16
_MAX_ITERATIONS = 6000
_TOLERANCE = .002


def _integer(value, name):
    if isinstance(value, (bool, np.bool_)):
        raise ValueError(f'{name} must be an integer')
    try:
        return operator.index(value)
    except TypeError as exc:
        raise ValueError(f'{name} must be an integer') from exc


def repair_mask(width, height):
    """Return the vent silhouette at a compatible 65:35 aspect, up to 16x size."""
    width, height = _integer(width, 'width'), _integer(height, 'height')
    if (width < 65 or height < 35 or width > 65 * _MAX_SCALE
            or height > 35 * _MAX_SCALE or width * 35 != height * 65):
        raise ValueError('Bonnet texture must have 65:35 aspect and a scale between 1 and 16')
    polygon = _POLYGON * (width / 65.)
    yy, xx = np.mgrid[:height, :width].astype(float)
    xx += .5
    yy += .5
    mask = np.zeros((height, width), dtype=bool)
    for i, a in enumerate(polygon):
        b = polygon[(i + 1) % len(polygon)]
        if a[1] != b[1]:
            mask ^= (((a[1] > yy) != (b[1] > yy))
                     & (xx < (b[0] - a[0]) * (yy - a[1]) / (b[1] - a[1]) + a[0]))
    return mask


def clean_texture(rgba):
    """Return (RGBA copy, allowed mask), extending boundary paint harmonically.

    Only RGB inside the mask changes. Initialisation uses the unchanged boundary,
    so reapplying the operation gives the same quantised result, not another blur.
    """
    rgba = np.asarray(rgba)
    if rgba.dtype != np.uint8 or rgba.ndim != 3 or rgba.shape[2] != 4:
        raise ValueError('Expected an HxWx4 uint8 RGBA texture')
    mask = repair_mask(rgba.shape[1], rgba.shape[0])
    ys, xs = np.nonzero(mask)
    y0, y1 = int(ys.min()) - 1, int(ys.max()) + 2
    x0, x1 = int(xs.min()) - 1, int(xs.max()) + 2
    local_mask = mask[y0:y1, x0:x1]
    solved = rgba[y0:y1, x0:x1, :3].astype(float)
    for y in np.flatnonzero(local_mask.any(axis=1)):
        columns = np.flatnonzero(local_mask[y])
        left, right = int(columns.min()) - 1, int(columns.max()) + 1
        f = (columns - left) / (right - left)
        solved[y, columns] = solved[y, left] * (1 - f[:, None]) + solved[y, right] * f[:, None]
    interior = local_mask[1:-1, 1:-1]
    for _ in range(_MAX_ITERATIONS):
        average = (solved[:-2, 1:-1] + solved[2:, 1:-1]
                   + solved[1:-1, :-2] + solved[1:-1, 2:]) * .25
        difference = np.max(np.abs(average[interior] - solved[1:-1, 1:-1][interior]))
        solved[1:-1, 1:-1][interior] = average[interior]
        if difference < _TOLERANCE:
            break
    else:
        raise ValueError('Bonnet paint interpolation did not converge within 6000 iterations')
    result = rgba.copy()
    result[y0:y1, x0:x1, :3][local_mask] = np.rint(solved[local_mask]).clip(0, 255).astype(np.uint8)
    return result, mask


def _keys(keys):
    result = set()
    for key in keys:
        try:
            base, size = key
        except (TypeError, ValueError) as exc:
            raise ValueError('A bonnet key must be (tex_base, tex_size)') from exc
        base, size = _integer(base, 'tex_base'), _integer(size, 'tex_size')
        if not 0 <= base <= 0xFFFFFFFF or size != BONNET_SIZE:
            raise ValueError('Expected a non-negative uint32 base and a 65x35 bonnet tile')
        result.add((base, size))
    return sorted(result)


def clean_atlas(atlas, keys):
    """Return (atlas copy, sorted allowed linear texel addresses) for 65x35 keys.

    Atlas shape is (texel_count, 4); original row addressing always has stride 256.
    Callers must verify that unrelated active materials do not alias these texels.
    """
    atlas = np.asarray(atlas)
    if atlas.dtype != np.uint8 or atlas.ndim != 2 or atlas.shape[1] != 4 or not len(atlas):
        raise ValueError('Expected a nonempty Nx4 uint8 atlas')
    keys = _keys(keys)
    offsets = np.arange(35)[:, None] * 256 + np.arange(65)
    addresses = []
    for base, _ in keys:
        tile_addresses = offsets + base
        if int(tile_addresses.max()) >= len(atlas):
            raise ValueError('Bonnet tile exceeds the source atlas')
        addresses.append(tile_addresses)
    if addresses:
        all_addresses = np.concatenate([a.ravel() for a in addresses])
        if len(np.unique(all_addresses)) != len(all_addresses):
            raise ValueError('Distinct bonnet tiles overlap in the source atlas')
    result, allowed = atlas.copy(), []
    for tile_addresses in addresses:
        clean, mask = clean_texture(atlas[tile_addresses])
        result[tile_addresses] = clean
        allowed.append(tile_addresses[mask])
    return result, (np.unique(np.concatenate(allowed)) if allowed else np.empty(0, dtype=np.int64))


def _sidecars(scrm):
    stem = Path(scrm).with_suffix('')
    return stem.with_name(stem.name + '_hd.png'), stem.with_name(stem.name + '_hd.bin')


def _read_hd(png_path, bin_path):
    data = bin_path.read_bytes()
    if len(data) < _HD_HEADER.size:
        raise ValueError('Truncated SCHD header')
    magic, version, scale, width, height, count = _HD_HEADER.unpack_from(data)
    if (magic != b'SCHD' or version != 1 or not 1 <= scale <= _MAX_SCALE
            or not 1 <= width <= 16384 or not 1 <= height <= 16384
            or not 1 <= count <= 8191):
        raise ValueError('Unsupported or invalid SCHD v1 header')
    if len(data) != _HD_HEADER.size + count * _HD_RECORD.size:
        raise ValueError('SCHD record count does not match the binary length')
    records = {}
    for i in range(count):
        base, size, x, y, w, h = _HD_RECORD.unpack_from(data, _HD_HEADER.size + i * _HD_RECORD.size)
        key = (base, size)
        if key in records:
            raise ValueError('Duplicate SCHD material key')
        expected = (((size & 65535) + 1) * scale, ((size >> 16) + 1) * scale)
        if (w, h) != expected or x + w > width or y + h > height:
            raise ValueError('Invalid SCHD material dimensions or rectangle bounds')
        records[key] = (x, y, w, h)
    with Image.open(png_path) as image:
        if image.size != (width, height) or image.mode != 'RGBA':
            raise ValueError('HD PNG must be RGBA with dimensions matching SCHD')
        rgba = np.array(image)
    return data, rgba, records


def _stage(path, *, data=None, rgba=None):
    scratch = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + '.', suffix='.tmp', delete=False) as out:
            scratch = Path(out.name)
            if rgba is not None:
                Image.fromarray(rgba).save(out, format='PNG')
            else:
                out.write(data)
            out.flush()
            os.fsync(out.fileno())
        return scratch
    except BaseException:
        if scratch is not None:
            scratch.unlink(missing_ok=True)
        raise


def repair_hd_sidecars(source_scrm, destination_scrm, keys, *, allow_inplace=False):
    """Repair/copy a complete SCHD v1 pair, preserving its binary and other pixels.

    Return metrics with status 'no_hd', 'unchanged', or 'repaired'. An absent pair
    is optional; a partial pair, missing requested material, or invalid pack fails.
    By default a changed pair may only be written under a different pathname.
    Each destination is replaced, never opened for writing through a hard link.
    """
    keys = _keys(keys)
    source_png, source_bin = _sidecars(source_scrm)
    destination_png, destination_bin = _sidecars(destination_scrm)
    exists = (source_png.exists(), source_bin.exists())
    if not any(exists):
        return dict(status='no_hd', changed_pixels=0, allowed_pixels=0, targets=[])
    if not all(exists):
        raise ValueError('Incomplete HD sidecar pair')
    binary, original, records = _read_hd(source_png, source_bin)
    missing = set(keys) - records.keys()
    if missing:
        raise ValueError(f'HD pack lacks requested bonnet materials: {sorted(missing)}')
    result, targets = original.copy(), []
    allowed_pixels = changed_pixels = 0
    for key in keys:
        x, y, w, h = records[key]
        clean, mask = clean_texture(original[y:y + h, x:x + w])
        # Even another key for the same HD image would be affected by this edit.
        for other, (ox, oy, ow, oh) in records.items():
            if other == key:
                continue
            left, right = max(x, ox), min(x + w, ox + ow)
            top, bottom = max(y, oy), min(y + h, oy + oh)
            if left < right and top < bottom and mask[top - y:bottom - y, left - x:right - x].any():
                raise ValueError('Bonnet repair mask aliases another HD material rectangle')
        changes = int(np.any(clean != original[y:y + h, x:x + w], axis=2).sum())
        count = int(mask.sum())
        result[y:y + h, x:x + w] = clean
        changed_pixels += changes
        allowed_pixels += count
        targets.append(dict(key=list(key), rectangle=[x, y, w, h], allowed_pixels=count, changed_pixels=changes))
    inplace = destination_png.resolve() == source_png.resolve()
    if inplace and changed_pixels and not allow_inplace:
        raise ValueError('In-place HD changes require explicit allow_inplace=True after backup authorization')
    metrics = dict(status='repaired' if changed_pixels else 'unchanged', changed_pixels=changed_pixels,
                   allowed_pixels=allowed_pixels, targets=targets,
                   png=str(destination_png), bin=str(destination_bin))
    if inplace and not changed_pixels:
        return metrics
    if not destination_png.parent.is_dir():
        raise ValueError('Destination sidecar directory does not exist')
    staged = []
    try:
        staged.append((_stage(destination_png, rgba=result), destination_png))
        staged.append((_stage(destination_bin, data=binary), destination_bin))
        for scratch, destination in staged:
            os.replace(scratch, destination)
    finally:
        for scratch, _ in staged:
            scratch.unlink(missing_ok=True)
    return metrics
