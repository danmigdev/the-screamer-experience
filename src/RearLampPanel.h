#pragma once

#include "Scene.h"

#include <cmath>

namespace rearLamp
{
#include "../shaders/RearLamp.hlsli"

// The lit overlay and the unlit body share their positions and texture coordinates.
// Small differences in the rebuilt shell come from rounding the positions to floats.
inline bool SameCorner(const Vertex& a, const Vertex& b)
{
    return a.uv.x == b.uv.x && a.uv.y == b.uv.y && std::fabs(a.pos.x - b.pos.x) < 0.0001f &&
           std::fabs(a.pos.y - b.pos.y) < 0.0001f && std::fabs(a.pos.z - b.pos.z) < 0.0001f;
}

// DrawItem::extra.x identifies the paired overlay in Scene.hlsl. Leave other
// formats and panels made up of several lit materials on their existing path.
constexpr float kPanel = -3.0f;
inline uint32_t PairedBase(MeshRange panel, MeshRange body, const std::vector<Vertex>& vertices,
                           const std::vector<uint32_t>& indices)
{
    if (panel.indexCount < 3) return UINT32_MAX;
    const uint32_t first = panel.indexStart;
    const Vertex& lit = vertices[indices[first]];
    if (!IsAtlasPattern(lit.pattern & 255u)) return UINT32_MAX;
    for (uint32_t i = 3; i < panel.indexCount; i += 3)
    {
        const Vertex& v = vertices[indices[first + i]];
        if (v.texBase != lit.texBase || v.texSize != lit.texSize) return UINT32_MAX;
    }
    for (uint32_t i = body.indexStart; i + 2 < body.indexStart + body.indexCount; i += 3)
    {
        const Vertex& off = vertices[indices[i]];
        if (off.texSize != lit.texSize || off.texBase == lit.texBase || !IsAtlasPattern(off.pattern & 255u)) continue;
        if (SameCorner(off, lit) && SameCorner(vertices[indices[i + 1]], vertices[indices[first + 1]]) &&
            SameCorner(vertices[indices[i + 2]], vertices[indices[first + 2]]))
            return off.texBase;
    }
    return UINT32_MAX;
}

inline void SetLevels(DrawItem& draw, uint32_t count, bool exhaust, bool thrust, bool brake,
                      float running, float tailLevel)
{
    const bool paired = draw.extra.x == kPanel;
    const bool hasBrakes = !exhaust || paired;
    const float tail = hasBrakes ? running : 0.0f;
    const bool bright = (exhaust && thrust) || (hasBrakes && brake);
    draw.mesh.indexCount = bright || tail > 0.01f ? count : 0;
    draw.tint = DirectX::XMFLOAT4(bright ? 1.0f : tail, 1.0f, 1.0f, 1.0f + (bright ? 1.0f : tailLevel * tail) + 1e-3f);
    if (paired)
    {
        draw.extra.z = brake ? 1.0f : tailLevel * tail;
        draw.extra.w = exhaust && thrust ? 1.0f : 0.0f;
    }
}
} // namespace rearLamp
