#pragma once

#include "Scene.h"

namespace s2lighting
{
struct Fixture
{
    uint32_t kind, group;
};

struct Placement
{
    uint32_t triangles;
    Fixture fixture;
};

// tools/street_lamps.py writes the tunnel lights first, then one or more
// lights per placement, in mesh order. Preserve the whole list on mismatch.
inline bool MatchFixtures(const std::vector<Fixture>& lights, size_t tunnels, const std::vector<Placement>& lamps)
{
    if (tunnels > lights.size() || lamps.empty() || lamps.size() > lights.size() - tunnels) return false;
    for (size_t i = 0; i < tunnels; ++i)
        if (lights[i].kind != 0) return false;
    size_t next = 0;
    for (size_t i = tunnels; i < lights.size(); ++i)
    {
        const auto tag = lights[i];
        if (tag.kind < 1 || tag.kind > 3) return false;
        auto matches = [&](size_t p) {
            return lamps[p].fixture.kind == tag.kind && lamps[p].fixture.group == tag.group;
        };
        if (next < lamps.size() && matches(next)) ++next;
        else if (!next || !matches(next - 1)) return false;
    }
    return next == lamps.size();
}

// The exporter gives each polygon fresh, consecutive vertices. Faces are
// quads or larger even fans. A flat triangle next to a lamp is not a panel.
inline unsigned Panel(const std::vector<Vertex>& vertices, const uint32_t* t)
{
    const size_t a = t[0], b = t[1];
    if (a >= b || b + 2 >= vertices.size() || t[2] != b + 1 || t[3] != a || t[4] != b + 1 || t[5] != b + 2)
        return 0;
    const uint32_t pattern = vertices[a].pattern;
    const bool lens = pattern == kPatternPack;
    if (!lens && pattern != kPatternFlat) return 0;
    for (const size_t j : {a, b, b + 1, b + 2})
    {
        const Vertex& v = vertices[j];
        if (v.pattern != pattern || v.uv.x != 0 || v.uv.y != 0 || (v.color >> 24) != 255 ||
            v.texBase != (lens ? ~0u : 0u) || v.texSize != (lens ? 6u : 0u)) return 0;
    }
    return lens ? 2 : 1;
}

// Confirm one complete, unambiguous output block. Each individual lamp
// must have both its structure and its switched lens. Keep the index slots
// for surface and LOD references, before collision and draw lists are built.
inline bool ExcludeStreetLamps(const std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                               MeshRange track, const std::vector<Placement>& lamps)
{
    const size_t end = size_t(track.indexStart) + track.indexCount;
    if (lamps.empty() || end > indices.size() || track.indexCount % 3) return false;
    size_t found = end, stop = end;
    for (size_t i = track.indexStart; i + 6 <= end;)
    {
        const size_t start = i;
        size_t p = 0, count = 0;
        unsigned mask = 0;
        while (i + 6 <= end)
        {
            const uint32_t* t = indices.data() + i;
            const unsigned type = Panel(vertices, t);
            if (!type) break;
            const bool newFace = t[1] == t[0] + 1;
            if (newFace && i != start && t[0] != indices[i - 1] + 1) break;
            if (!newFace && (!count || t[0] != indices[i - 3] || t[1] != indices[i - 1])) break;
            mask |= type;
            count += 2;
            if (p < lamps.size() && count == lamps[p].triangles && mask == 3)
            {
                ++p;
                count = mask = 0;
            }
            i += 6;
        }
        if (i == start) i += 3;
        else if (p == lamps.size() && !count)
        {
            if (found != end) return false;
            found = start;
            stop = i;
        }
    }
    for (size_t i = found; i < stop; i += 3) indices[i + 1] = indices[i + 2] = indices[i];
    return found != end;
}
}
