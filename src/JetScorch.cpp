#include "JetScorch.h"

#include <algorithm>
#include <cmath>

using namespace DirectX;

namespace
{
XMFLOAT3 Add(XMFLOAT3 a, XMFLOAT3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
XMFLOAT3 Sub(XMFLOAT3 a, XMFLOAT3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
XMFLOAT3 Mul(XMFLOAT3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
float Dot(XMFLOAT3 a, XMFLOAT3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
XMFLOAT3 Cross(XMFLOAT3 a, XMFLOAT3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
float Len(XMFLOAT3 a) { return std::sqrt(Dot(a, a)); }
XMFLOAT3 Normalize(XMFLOAT3 a, XMFLOAT3 fallback)
{
    const float l = Len(a);
    return l > 1e-12f ? Mul(a, 1.0f / l) : fallback;
}
} // namespace

JetNozzle FindJetNozzle(const std::vector<Vertex>& vtx, const std::vector<uint32_t>& idx, const MeshRange& lamps,
                        const std::vector<uint8_t>& atlas, uint32_t aw, uint32_t ah)
{
    // The effects' fit (src/Effects.cpp, Effects::FindNozzle), on the scene's arrays: kept equal so
    // the heat leaves where the flame is drawn.
    JetNozzle nz;
    if (aw != 256 || atlas.size() < size_t(aw) * ah * 4) return nz;
    const size_t texels = size_t(aw) * ah;
    XMFLOAT3 acc(0, 0, 0), nrm(0, 0, 0);
    double wsum = 0.0;
    struct Sample
    {
        XMFLOAT3 p;
        float w;
    };
    std::vector<Sample> bright;
    constexpr int kS = 20; // barycentric samples per edge
    const uint32_t end = std::min<uint32_t>(lamps.indexStart + lamps.indexCount, static_cast<uint32_t>(idx.size()));
    for (uint32_t i = lamps.indexStart; i + 2 < end; i += 3)
    {
        if (idx[i] >= vtx.size() || idx[i + 1] >= vtx.size() || idx[i + 2] >= vtx.size()) continue;
        const Vertex& a = vtx[idx[i]];
        const Vertex& b = vtx[idx[i + 1]];
        const Vertex& c = vtx[idx[i + 2]];
        const XMFLOAT3 n = Cross(Sub(b.pos, a.pos), Sub(c.pos, a.pos));
        const float area = 0.5f * Len(n);
        if (area < 1e-8f) continue;
        nrm = Add(nrm, n);
        const uint32_t mu = a.texSize & 0xFFFFu, mv = a.texSize >> 16;
        const float sampleArea = area / float(kS * (kS + 1) / 2);
        for (int si = 0; si < kS; ++si)
            for (int sj = 0; sj < kS - si; ++sj)
            {
                const float u = (si + 1.0f / 3.0f) / kS, v = (sj + 1.0f / 3.0f) / kS, w = 1.0f - u - v;
                const float tu = (a.uv.x * w + b.uv.x * u + c.uv.x * v) * (mu + 1.0f) / 256.0f;
                const float tv = (a.uv.y * w + b.uv.y * u + c.uv.y * v) * (mv + 1.0f) / 256.0f;
                const uint32_t x = std::min<uint32_t>(mu, uint32_t(std::max(0.0f, tu)));
                const uint32_t y = std::min<uint32_t>(mv, uint32_t(std::max(0.0f, tv)));
                const size_t addr = size_t(a.texBase) + size_t(y) * 256 + x;
                if (addr >= texels) continue;
                const uint8_t* t = atlas.data() + addr * 4;
                const float lum = (0.3f * t[0] + 0.59f * t[1] + 0.11f * t[2]) / 255.0f;
                if (lum <= 0.85f) continue; // the glowing disc (chrome and pipes stay below)
                const XMFLOAT3 p = Add(Add(Mul(a.pos, w), Mul(b.pos, u)), Mul(c.pos, v));
                const float wt = (lum - 0.8f) * sampleArea;
                acc = Add(acc, Mul(p, wt));
                wsum += wt;
                bright.push_back({p, wt});
            }
    }
    if (wsum <= 0.0 || bright.size() < 8) return nz;
    // Robust disc fit: a few isolated bright texels (stripes, highlights) lie far from the disc.
    XMFLOAT3 centre = Mul(acc, float(1.0 / wsum));
    float median = 0.0f;
    for (int pass = 0; pass < 2; ++pass)
    {
        std::vector<float> dist;
        dist.reserve(bright.size());
        for (const Sample& s : bright) dist.push_back(Len(Sub(s.p, centre)));
        std::vector<float> sorted = dist;
        std::nth_element(sorted.begin(), sorted.begin() + sorted.size() / 2, sorted.end());
        median = sorted[sorted.size() / 2];
        XMFLOAT3 c2(0, 0, 0);
        double w2 = 0.0;
        std::vector<Sample> kept;
        for (size_t i = 0; i < bright.size(); ++i)
            if (dist[i] <= 2.0f * median)
            {
                c2 = Add(c2, Mul(bright[i].p, bright[i].w));
                w2 += bright[i].w;
                kept.push_back(bright[i]);
            }
        if (w2 <= 0.0 || kept.size() < 8) break;
        centre = Mul(c2, float(1.0 / w2));
        bright.swap(kept);
    }
    nz.centre = centre;
    XMFLOAT3 n = Normalize(nrm, XMFLOAT3(0, 0, 1));
    if (Dot(n, nz.centre) < 0.0f) n = Mul(n, -1.0f); // outwards (the model origin is inside the car)
    n.y *= 0.5f;                                       // the panel leans; the jet leaves closer to the horizontal
    nz.normal = Normalize(n, XMFLOAT3(0, 0, 1));
    nz.radius = std::clamp(median * 1.41421356f, 0.06f, 0.5f);
    nz.valid = true;
    return nz;
}
