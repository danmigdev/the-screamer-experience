#pragma once

#include "Scene.h"

#include <cmath>

namespace s2portal
{
struct Edge
{
    uint32_t low, high, tip;
    float dx, dz, nx, nz, width;
};

// An upright triangle ends just short of a perpendicular wall. Its low
// edge slopes down from the peak. Extend that edge along its own line so
// the repaired triangle still contains every point of the original.
inline size_t CloseCorners(std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, MeshRange track)
{
    const size_t end = size_t(track.indexStart) + track.indexCount;
    if (end > indices.size() || track.indexCount % 3) return 0;
    std::vector<uint8_t> uses(vertices.size());
    for (uint32_t i : indices)
    {
        if (i >= vertices.size()) return 0;
        if (uses[i] < 3) ++uses[i];
    }

    std::vector<Edge> ends, sides;
    for (size_t t = track.indexStart; t < end; t += 3)
    {
        auto opaque = [&](uint32_t i) {
            const Vertex& v = vertices[i];
            // The HD lookup occupies its own bits. Keep all other tags.
            return (v.pattern & ~(kHdMaterialMask << 16)) == kPatternAtlas && (v.color >> 24) == 255;
        };
        if (!opaque(indices[t]) || !opaque(indices[t + 1]) || !opaque(indices[t + 2])) continue;
        for (size_t k = 0; k < 3; ++k)
        {
            uint32_t a = indices[t + k], b = indices[t + (k + 1) % 3], c = indices[t + (k + 2) % 3];
            const bool up = vertices[b].pos.y > vertices[a].pos.y;
            if (!up) std::swap(a, b);
            const auto& p = vertices[a].pos;
            const auto& q = vertices[b].pos;
            const auto& r = vertices[c].pos;
            if (p.x != q.x || p.z != q.z || !(q.y - p.y > 1)) continue;
            const float dx = r.x - p.x, dz = r.z - p.z, width = std::sqrt(dx * dx + dz * dz);
            if (!(width > 1)) continue;
            const float sign = up ? 1.f : -1.f;
            const Edge edge{a, b, c, dx / width, dz / width, sign * dz / width, -sign * dx / width, width};
            if (r.y > q.y + 1 && uses[a] == 1 && uses[b] == 1 && uses[c] == 1)
                ends.push_back(edge);
            else if (r.y == p.y || r.y == q.y)
            {
                // Both halves of the upright rectangle must be in the
                // track, sharing a diagonal with opposite winding.
                const uint32_t corner = r.y == p.y ? b : a;
                if (uses[corner] != 2 || uses[c] != 2) continue;
                uint32_t first = c, second = corner;
                if ((corner == b) != up) std::swap(first, second);
                auto completes = [&](size_t other) {
                    for (size_t j = 0; j < 3; ++j)
                    {
                        if (indices[other + j] != first || indices[other + (j + 1) % 3] != second) continue;
                        const uint32_t fourth = indices[other + (j + 2) % 3];
                        const auto& s = vertices[fourth].pos;
                        return opaque(fourth) && s.x == r.x && s.z == r.z && s.y == vertices[corner].pos.y;
                    }
                    return false;
                };
                if ((t > track.indexStart && completes(t - 3)) || (t + 3 < end && completes(t + 3)))
                    sides.push_back(edge);
            }
        }
    }

    size_t closed = 0;
    for (const Edge& e : ends)
    {
        Vertex& low = vertices[e.low];
        Vertex& high = vertices[e.high];
        const Vertex& tip = vertices[e.tip];
        float scale = 0;
        for (const Edge& side : sides)
        {
            const auto& w = vertices[side.low].pos;
            if (std::abs(w.y - low.pos.y) > .15f ||
                std::abs(vertices[side.high].pos.y - high.pos.y) > .15f) continue;
            // Each face must run towards the front of the other, and the
            // wall must already reach the plane of the end face.
            const float facing = e.dx * side.nx + e.dz * side.nz;
            if (facing < .9999f || e.nx * side.dx + e.nz * side.dz < .9999f) continue;
            const float x = low.pos.x - w.x, z = low.pos.z - w.z;
            const float depth = x * e.nx + z * e.nz;
            const float gap = (x * side.nx + z * side.nz) / facing;
            if (depth < 0 || depth > .15f || !(gap > .0001f && gap <= .2f && gap <= .05f * e.width)) continue;
            if (scale > 0) { scale = 0; break; } // ambiguous side
            scale = gap / e.width;
        }
        if (!scale) continue;
        const float height = high.pos.y - low.pos.y;
        const float drop = scale * (tip.pos.y - low.pos.y);
        if (drop > height * .15f) continue;
        // Continue the same affine UV mapping. The upper endpoint moves
        // horizontally, the lower one follows the slope.
        auto extend = [&](float& a, float& b, float c) {
            const float delta = scale * (a - c);
            b += delta + (b - a) * (drop / height);
            a += delta;
        };
        extend(low.uv.x, high.uv.x, tip.uv.x);
        extend(low.uv.y, high.uv.y, tip.uv.y);
        low.pos.x += scale * (low.pos.x - tip.pos.x);
        low.pos.z += scale * (low.pos.z - tip.pos.z);
        low.pos.y = std::nextafter(low.pos.y - drop, -INFINITY);
        high.pos.x = low.pos.x;
        high.pos.z = low.pos.z;
        ++closed;
    }
    return closed;
}
}
