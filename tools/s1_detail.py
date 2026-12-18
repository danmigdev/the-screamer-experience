"""Encode the original LOW layout as changes to the common track draw.

The low and high archives number meshes independently. Join by geometry and
placement before roadside corrections. Keep the high-quality materials and
the simulation mesh, including on courses with relocated scenery.
"""

import math
import struct
from collections import defaultdict

import scrtrack

HEADER = struct.Struct('<4s5I')  # magic, revision, track indices, omitted spans, extras, omitted plants
SPAN = struct.Struct('<2I')
DRAW = struct.Struct('<3I4f')  # span, plant slot plus one (or zero), yaw, translation in metres


def shape(obj):
    return tuple((block.position, tuple(block.vertices), tuple(tuple(f.indices) for f in block.faces))
                 for block in obj.lods[0])


def location(item):
    return item.x, item.y, item.z, item.angle


class DetailLayout:
    def __init__(self, models, full, low_models, reduced):
        shapes = list(map(shape, models))
        low_shapes = list(map(shape, low_models))
        positions = defaultdict(list)
        by_shape = defaultdict(list)
        for index, item in enumerate(full):
            key = shapes[item.obj]
            positions[key, location(item)].append(index)
            by_shape[key].append(index)

        matches = defaultdict(set)
        keep = set()
        added = []
        for item in reduced:
            key = low_shapes[item.obj]
            same = positions.get((key, location(item)))
            if same:
                keep.update(same)
                matches[item.obj].update(full[j].obj for j in same)
            elif item.raw[1] == 0:
                added.append(item)

        self.omit = {j for j, item in enumerate(full) if item.raw[1] == 0 and j not in keep}
        self.extra = []
        for item in added:
            # Several flat sprites can have the same silhouette. The placements
            # shared by the two archives identify which mesh to repeat.
            sources = by_shape[low_shapes[item.obj]]
            candidates = [j for j in sources if full[j].obj in matches[item.obj]] or sources
            if not candidates:
                raise ValueError('LOW placement has no common track mesh')
            self.extra.append((min(candidates, key=lambda j: math.dist(location(item)[:3], location(full[j])[:3])), item))
        self.spans = {}
        self.plants = {}

    def record(self, number, plants, first, count):
        if count:
            self.spans[number] = (plants, first, count)

    def encode(self, placed, classic_start, total, units):
        def span(number):
            plants, first, count = self.spans[number]
            first += classic_start if plants else 0
            if first < 0 or count <= 0 or first % 3 or count % 3 or first + count > total:
                raise ValueError('Invalid LOW scenery span')
            return first, count

        omitted = []
        for first, count in sorted(span(i) for i in self.omit if i in self.spans):
            if omitted and sum(omitted[-1]) == first:
                omitted[-1][1] += count
            else:
                omitted.append([first, count])
        plants = sorted(slot for number, slot in self.plants.items() if number in self.omit)
        payload = bytearray(HEADER.pack(b'SLOD', 1, total, len(omitted), len(self.extra), len(plants)))
        for first, count in omitted:
            payload += SPAN.pack(first, count)
        for number, target in self.extra:
            source = placed[number]
            yaw = scrtrack.ANGLE_SIGN * (target.angle - source.angle) * math.tau / scrtrack.ANGLE_UNITS
            c, s = math.cos(yaw), math.sin(yaw)
            payload += DRAW.pack(*span(number), self.plants.get(number, -1) + 1, yaw,
                                 (target.x - source.x*c - source.z*s) / units,
                                 (target.y - source.y) / units, (target.z + source.x*s - source.z*c) / units)
        return bytes(payload) + struct.pack(f'<{len(plants)}I', *plants)
