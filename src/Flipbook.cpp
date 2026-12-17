#include "Flipbook.h"

#include <cmath>

namespace
{
uint32_t TexelU32(const std::vector<uint8_t>& atlas, size_t texel)
{
    const uint8_t* p = atlas.data() + texel * 4;
    return uint32_t(p[0]) | uint32_t(p[1]) << 8 | uint32_t(p[2]) << 16 | uint32_t(p[3]) << 24;
}
} // namespace

std::unordered_map<uint64_t, FlipbookTable> FindFlipbooks(const std::vector<uint8_t>& atlas, UINT atlasW, UINT atlasH)
{
    std::unordered_map<uint64_t, FlipbookTable> out;
    if (atlasW != 256 || atlas.size() < size_t(atlasW) * atlasH * 4) return out;
    const size_t texels = size_t(atlasW) * atlasH;
    // Every row: rows may have been appended after the tables (course gates, Screamer 2 cars).
    for (uint32_t row = 0; row < atlasH; ++row)
    {
        const size_t t0 = size_t(row) * 256;
        if (TexelU32(atlas, t0) != kFlipbookMagic) continue;
        FlipbookTable t;
        t.base = TexelU32(atlas, t0 + 1);
        t.size = TexelU32(atlas, t0 + 2);
        t.count = TexelU32(atlas, t0 + 3);
        t.row = row;
        const uint32_t w = (t.size & 0xFFFFu) + 1, h = (t.size >> 16) + 1;
        if (t.count < 2 || t.count > 252 || w > 256 || t.base >= texels || row < (t.base >> 8) ||
            row - (t.base >> 8) > 65535 || TexelU32(atlas, t0 + 4) != 0) continue;
        bool valid = true;
        for (uint32_t frame = 0; frame < t.count; ++frame)
        {
            const int64_t base = int64_t(t.base) + static_cast<int32_t>(TexelU32(atlas, t0 + 4 + frame));
            if (base < 0 || uint64_t(base) + uint64_t(h - 1) * 256 + w > t0) { valid = false; break; }
        }
        if (valid) out.emplace(FlipbookKey(t.base, t.size), t);
    }
    return out;
}

uint32_t FlipbookColour(const FlipbookTable& t)
{
    const uint32_t delta = t.row - (t.base >> 8);
    return (delta & 0xFFFFu) | ((t.count - 1) << 16) | (kFlipbookAlpha << 24);
}

size_t RestoreOriginalAnimation(std::vector<Vertex>& vertices, const std::unordered_map<uint64_t, FlipbookTable>& tables)
{
    size_t n = 0;
    for (Vertex& v : vertices)
    {
        if ((v.pattern & 0xFFu) != kPatternWaterfall) continue;
        v.pattern = (v.pattern & ~0xFFu) | kPatternAtlasAlpha;
        const auto it = tables.find(FlipbookKey(v.texBase, v.texSize));
        v.color = it != tables.end() ? FlipbookColour(it->second) : 0xFFFFFFFFu;
        ++n;
    }
    return n;
}

float FlipbookPhaseAt(double t)
{
    // The game's global animation clock is 65535 x a sawtooth advancing 0.3 per second; its
    // span fillers use the clock's low 14 bits.
    if (!std::isfinite(t)) return 0.0f;
    const double clock = 0.3 * t - std::floor(0.3 * t);
    const uint32_t phase = uint32_t(clock * 65535.0) & 0x3FFFu;
    return float(phase) / 16384.0f;
}

uint32_t FlipbookFrameAt(uint32_t count, double t)
{
    if (count < 2 || count > 252) return 0;
    return uint32_t(count * FlipbookPhaseAt(t));
}
