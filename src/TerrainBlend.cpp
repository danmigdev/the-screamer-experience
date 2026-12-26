#include "TerrainBlend.h"

#include <DirectXPackedVector.h>

#include <algorithm>
#include <cmath>
#include <cstring>

namespace
{
uint32_t ReadU32(const uint8_t* p)
{
    uint32_t v;
    std::memcpy(&v, p, 4);
    return v;
}

uint32_t Rgb(const uint8_t* c)
{
    return uint32_t(c[0]) | (uint32_t(c[1]) << 8) | (uint32_t(c[2]) << 16);
}

uint32_t FloatBits(float f)
{
    uint32_t u;
    std::memcpy(&u, &f, 4);
    return u;
}
} // namespace

size_t TrailingChunkSize(const uint8_t* d, size_t size)
{
    if (!d || size < 12) return 0;
    if (std::memcmp(d, "SURF", 4) == 0 || std::memcmp(d, "BLND", 4) == 0)
    {
        const uint32_t n = ReadU32(d + 8);
        return n >= 12 && n <= size ? n : 0;
    }
    if (std::memcmp(d, "VEG1", 4) != 0 || ReadU32(d + 4) != 1) return 0;
    // VEG1 has no size field (tools/veg_export.py): walk it.
    size_t q = 8;
    auto u32 = [&](size_t at, uint32_t& v) {
        if (at + 4 > size) return false;
        v = ReadU32(d + at);
        return true;
    };
    uint32_t layers = 0, vcount = 0, protos = 0, instances = 0, grass = 0;
    if (!u32(q, layers) || layers > 64) return 0;
    q += 8 + 4 * size_t(layers);
    if (!u32(q + 4, vcount) || !u32(q + 8, protos)) return 0;
    q += 12 + 40 * size_t(protos);
    if (!u32(q, instances)) return 0;
    q += 4 + 32 * size_t(instances) + 8 * size_t(vcount) + 8;
    if (!u32(q, grass)) return 0;
    q += 4 + 4 * size_t(grass) + 16;
    return q <= size ? q : 0;
}

bool FindBlendChunk(const uint8_t* d, size_t size, std::vector<BlendLayer>& layers)
{
    layers.clear();
    if (!d) return false;
    std::vector<BlendLayer> parsed;
    bool found = false;
    size_t p = 0;
    while (p < size)
    {
        const size_t n = TrailingChunkSize(d + p, size - p);
        if (n == 0) return false;
        if (std::memcmp(d + p, "BLND", 4) == 0)
        {
            const uint32_t version = ReadU32(d + p + 4);
            if (found || n < 20 || version != 1 || ReadU32(d + p + 16) != 0) return false;
            const uint32_t count = ReadU32(d + p + 12);
            if (count > 255 || 20 + size_t(count) * sizeof(BlendLayer) != n) return false;
            parsed.resize(count);
            if (count) std::memcpy(parsed.data(), d + p + 20, size_t(count) * sizeof(BlendLayer));
            for (const BlendLayer& layer : parsed)
                if (layer.style > kBlendSnow || layer.ownClass > kGroundMud || layer.nbrClass > kGroundMud ||
                    (layer.flags & ~3u) != 0 || layer.pad != 0 ||
                    !std::isfinite(layer.tileU) || !std::isfinite(layer.tileV) ||
                    layer.tileU <= 0 || layer.tileV <= 0 || layer.tileU > 65504 || layer.tileV > 65504 ||
                    !std::isfinite(layer.phaseX) || !std::isfinite(layer.phaseZ)) return false;
            found = true;
        }
        p += n;
    }
    if (!found) return false;
    layers = std::move(parsed);
    return true;
}

uint32_t WriteBlendDescriptors(std::vector<uint32_t>& rects, uint32_t materials, const std::vector<BlendLayer>& layers,
                               const std::unordered_map<uint64_t, uint32_t>& hdIndex, uint32_t pageOffset,
                               bool pairPatchyLayers)
{
    if (materials >= kBlendRange || rects.size() < size_t(materials) * 4) return 0;
    rects.resize(size_t(kBlendRange) * 4, 0u);
    const uint32_t fit = std::min<uint32_t>(static_cast<uint32_t>(layers.size()), (kBlendRange - 1 - materials) / 3);
    const uint32_t first = kBlendRange - 1 - 3 * fit;
    for (uint32_t k = 0; k < fit; ++k)
    {
        const BlendLayer& L = layers[k];
        const auto it = hdIndex.find((uint64_t(L.nbrBase) << 32) | L.nbrSize);
        uint32_t* e = &rects[size_t(first + 3 * k) * 4];
        e[0] = it != hdIndex.end() ? it->second : 0u;
        e[1] = L.nbrBase + pageOffset;
        e[2] = L.nbrSize;
        e[3] = uint32_t(L.style) | (uint32_t(L.flags) << 8) | (uint32_t(L.ownClass) << 16) | (uint32_t(L.nbrClass) << 24);
        e[4] = Rgb(L.nbrMean) | (uint32_t(L.edge) << 24);
        e[5] = Rgb(L.ownMean);
        e[6] = uint32_t(DirectX::PackedVector::XMConvertFloatToHalf(L.tileU)) |
               (uint32_t(DirectX::PackedVector::XMConvertFloatToHalf(L.tileV)) << 16);
        e[7] = uint32_t(L.uv[0]) | (uint32_t(L.uv[1]) << 8) | (uint32_t(L.uv[2]) << 16) | (uint32_t(L.uv[3]) << 24);
        e[8] = FloatBits(L.phaseX);
        e[9] = FloatBits(L.phaseZ);
        e[10] = e[11] = 0u;
    }
    if (pairPatchyLayers)
    {
        // The opposite layer describes this face's texture in the same planar
        // coordinates as its neighbour sees it. Only pair unique, uploaded layers.
        std::vector<uint32_t> reverse(fit);
        for (uint32_t k = 0; k < fit; ++k)
        {
            const auto& a = layers[k];
            if (a.style != kBlendPatchy || a.ownClass != a.nbrClass || a.ownClass == kGroundNone) continue;
            for (uint32_t j = 0; j < fit; ++j)
            {
                const auto& b = layers[j];
                if (b.style != a.style || b.ownClass != a.nbrClass || b.nbrClass != a.ownClass ||
                    a.edge != b.edge || !((a.flags ^ b.flags) & kBlendFlagNbrCover) ||
                    a.nbrBase != b.ownBase || a.nbrSize != b.ownSize ||
                    a.ownBase != b.nbrBase || a.ownSize != b.nbrSize) continue;
                if (reverse[k]) { reverse[k] = 0; break; }
                reverse[k] = j + 1;
            }
        }
        for (uint32_t k = 0; k < fit; ++k)
            if (reverse[k] && reverse[reverse[k] - 1] == k + 1)
                rects[size_t(first + 3 * k) * 4 + 10] = reverse[k];
    }
    uint32_t* h = &rects[size_t(kBlendRange - 1) * 4];
    h[0] = fit;
    h[1] = kBlendMagic;
    h[2] = 1u; // version
    h[3] = 0u;
    return fit;
}

float BlendDustAt(const Vertex& a, const Vertex& b, const Vertex& c, float b1, float b2,
                  const std::vector<BlendLayer>& layers)
{
    if (!HasTerrainBlend(a.pattern)) return 0.0f;
    const uint32_t layer = (a.color >> 8) & 255u;
    if (layer == 0 || layer > layers.size()) return 0.0f;
    const BlendLayer& L = layers[layer - 1];
    const bool road = L.ownClass == kGroundAsphalt || L.ownClass == kGroundConcrete;
    if (L.style != kBlendDust || !road) return 0.0f;
    const float s = (float(a.color & 255u) * (1.0f - b1 - b2) + float(b.color & 255u) * b1 + float(c.color & 255u) * b2) / 255.0f;
    return s < 0.0f ? 0.0f : (s > 1.0f ? 1.0f : s);
}
