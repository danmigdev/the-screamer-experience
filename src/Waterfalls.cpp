#include "Waterfalls.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <map>
#include <unordered_map>

using namespace DirectX;

namespace
{
XMFLOAT3 Sub(const XMFLOAT3& a, const XMFLOAT3& b) { return XMFLOAT3(a.x - b.x, a.y - b.y, a.z - b.z); }
XMFLOAT3 Cross(const XMFLOAT3& a, const XMFLOAT3& b)
{
    return XMFLOAT3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x);
}
float Len(const XMFLOAT3& a) { return std::sqrt(a.x * a.x + a.y * a.y + a.z * a.z); }

// Water share of the original texel under a normalised uv (alpha 128..254, tools/waterfalls.py),
// -1 for a transparent texel.
float WaterShare(const Vertex& v, float u, float vv, const std::vector<uint8_t>& atlas, UINT atlasW, UINT atlasH)
{
    const uint32_t maxU = v.texSize & 0xFFFFu, maxV = v.texSize >> 16;
    const uint32_t tu = static_cast<uint32_t>(std::clamp(std::floor(u * (maxU + 1.0f) / 256.0f), 0.0f, float(maxU)));
    const uint32_t tv = static_cast<uint32_t>(std::clamp(std::floor(vv * (maxV + 1.0f) / 256.0f), 0.0f, float(maxV)));
    const size_t addr = size_t(v.texBase) + size_t(tv) * 256u + tu;
    if (atlasW != 256 || addr >= size_t(atlasW) * atlasH || (addr + 1) * 4 > atlas.size()) return 0.0f;
    const uint8_t a = atlas[addr * 4 + 3];
    if (a == 0) return -1.0f;
    return a >= 255 ? 0.0f : (255.0f - a) / 127.0f;
}

struct Sample
{
    XMFLOAT3 p;
    float depth;   // below the lip (m)
    XMFLOAT3 n;    // visible side
};
} // namespace

std::vector<WaterfallSite> FindWaterfalls(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                                          const MeshRange& range, const std::vector<uint8_t>* atlas, UINT atlasW,
                                          UINT atlasH, uint32_t indexBias)
{
    std::vector<WaterfallSite> sites;
    if (!atlas || atlas->empty()) return sites;
    const uint32_t end = std::min<uint32_t>(range.indexStart + range.indexCount, static_cast<uint32_t>(indices.size()));
    std::vector<Sample> samples;
    std::vector<uint32_t> pools; // first index of each pool triangle
    auto vertexAt = [&](uint32_t k) -> const Vertex* {
        const uint32_t id = indices[k] - indexBias;
        return id < vertices.size() ? &vertices[id] : nullptr;
    };
    for (uint32_t k = range.indexStart; k + 2 < end; k += 3)
    {
        const Vertex* a = vertexAt(k);
        const Vertex* b = vertexAt(k + 1);
        const Vertex* c = vertexAt(k + 2);
        if (!a || !b || !c) continue;
        const uint32_t pattern = a->pattern & 0xFFu;
        if (pattern == kPatternPool)
        {
            pools.push_back(k);
            continue;
        }
        if (pattern != kPatternWaterfall) continue;
        // Barycentric lattice, ~0.75 m apart.
        const float size = std::max({Len(Sub(b->pos, a->pos)), Len(Sub(c->pos, a->pos)), Len(Sub(c->pos, b->pos))});
        const int n = std::clamp(int(std::ceil(size / 0.75f)), 1, 120);
        for (int i = 0; i <= n; ++i)
            for (int j = 0; j <= n - i; ++j)
            {
                const float wa = (i + 1.0f / 3.0f) / (n + 1.0f), wb = (j + 1.0f / 3.0f) / (n + 1.0f);
                const float wc = 1.0f - wa - wb;
                const float u = a->uv.x * wa + b->uv.x * wb + c->uv.x * wc;
                const float v = a->uv.y * wa + b->uv.y * wb + c->uv.y * wc;
                if (WaterShare(*a, u, v, *atlas, atlasW, atlasH) < 0.5f) continue;
                Sample s;
                s.p = XMFLOAT3(a->pos.x * wa + b->pos.x * wb + c->pos.x * wc, a->pos.y * wa + b->pos.y * wb + c->pos.y * wc,
                               a->pos.z * wa + b->pos.z * wb + c->pos.z * wc);
                const float r = ((a->color & 0xFFu) * wa + (b->color & 0xFFu) * wb + (c->color & 0xFFu) * wc) / 255.0f;
                s.depth = r * 80.0f;
                s.n = a->normal;
                samples.push_back(s);
            }
    }
    if (samples.empty()) return sites;

    // Group the water by 8 m cells, neighbouring occupied cells together.
    constexpr float kCell = 8.0f;
    std::map<std::pair<int, int>, int> cellGroup;
    for (const Sample& s : samples) cellGroup[{int(std::floor(s.p.x / kCell)), int(std::floor(s.p.z / kCell))}] = -1;
    int groups = 0;
    for (auto& kv : cellGroup)
    {
        if (kv.second >= 0) continue;
        std::vector<std::pair<int, int>> stack{kv.first};
        kv.second = groups;
        while (!stack.empty())
        {
            const auto c = stack.back();
            stack.pop_back();
            for (int dz = -1; dz <= 1; ++dz)
                for (int dx = -1; dx <= 1; ++dx)
                {
                    auto it = cellGroup.find({c.first + dx, c.second + dz});
                    if (it != cellGroup.end() && it->second < 0)
                    {
                        it->second = groups;
                        stack.push_back(it->first);
                    }
                }
        }
        ++groups;
    }
    std::vector<std::vector<const Sample*>> members(groups);
    for (const Sample& s : samples)
        members[cellGroup[{int(std::floor(s.p.x / kCell)), int(std::floor(s.p.z / kCell))}]].push_back(&s);

    for (const auto& m : members)
    {
        if (m.size() < 8) continue;
        WaterfallSite site;
        XMFLOAT3 nh(0, 0, 0);
        float lip = -1e30f, low = 1e30f;
        XMFLOAT3 mn(1e30f, 1e30f, 1e30f), mx(-1e30f, -1e30f, -1e30f);
        for (const Sample* s : m)
        {
            nh.x += s->n.x;
            nh.z += s->n.z;
            lip = std::max(lip, s->p.y + s->depth);
            low = std::min(low, s->p.y);
            mn = XMFLOAT3(std::min(mn.x, s->p.x), std::min(mn.y, s->p.y), std::min(mn.z, s->p.z));
            mx = XMFLOAT3(std::max(mx.x, s->p.x), std::max(mx.y, s->p.y), std::max(mx.z, s->p.z));
        }
        const float l = std::sqrt(nh.x * nh.x + nh.z * nh.z);
        site.outward = l > 1e-6f ? XMFLOAT3(nh.x / l, 0.0f, nh.z / l) : XMFLOAT3(0, 0, -1);
        site.along = XMFLOAT3(site.outward.z, 0.0f, -site.outward.x);
        // Pool level: the pool triangles under the falls (their own height), else the lowest water.
        site.poolY = low;
        float best = 1e30f;
        for (uint32_t k : pools)
        {
            const Vertex* a = vertexAt(k);
            if (!a) continue;
            const float dx = std::max({mn.x - 6.0f - a->pos.x, a->pos.x - mx.x - 6.0f, 0.0f});
            const float dz = std::max({mn.z - 6.0f - a->pos.z, a->pos.z - mx.z - 6.0f, 0.0f});
            const float dy = std::fabs(a->pos.y - low);
            if (dx > 0.0f || dz > 0.0f || dy > 25.0f) continue;
            if (dy < best)
            {
                best = dy;
                site.poolY = a->pos.y;
                site.pool = true;
            }
        }
        site.drop = std::max(lip - site.poolY, 1.0f);
        // Landing line: the lowest water per metre along the falls, where it reaches the foot.
        const float tol = std::max(1.5f, 0.12f * site.drop);
        std::map<int, const Sample*> lowest;
        for (const Sample* s : m)
        {
            const int bin = int(std::floor(s->p.x * site.along.x + s->p.z * site.along.z));
            auto it = lowest.find(bin);
            if (it == lowest.end() || s->p.y < it->second->p.y) lowest[bin] = s;
        }
        XMFLOAT3 sum(0, 0, 0);
        float a0 = 1e30f, a1 = -1e30f;
        for (const auto& kv : lowest)
        {
            const Sample* s = kv.second;
            if (s->p.y > low + tol) continue;
            const XMFLOAT3 q(s->p.x + site.outward.x * 0.5f, site.poolY, s->p.z + site.outward.z * 0.5f);
            site.landing.push_back(q);
            sum = XMFLOAT3(sum.x + q.x, sum.y + q.y, sum.z + q.z);
            const float t = q.x * site.along.x + q.z * site.along.z;
            a0 = std::min(a0, t);
            a1 = std::max(a1, t);
        }
        if (site.landing.empty()) continue;
        const float inv = 1.0f / float(site.landing.size());
        site.centre = XMFLOAT3(sum.x * inv, site.poolY, sum.z * inv);
        site.halfWidth = std::max(0.5f * (a1 - a0), 0.5f);
        // Water on the falls for the spray along the lower sheet (at most 600 points).
        const size_t stride = std::max<size_t>(1, m.size() / 600);
        for (size_t k = 0; k < m.size(); k += stride)
            site.sheet.push_back(XMFLOAT4(m[k]->p.x, m[k]->p.y, m[k]->p.z, m[k]->depth));
        sites.push_back(std::move(site));
    }
    return sites;
}

std::string DescribeWaterfalls(const std::vector<WaterfallSite>& sites)
{
    std::string s = std::to_string(sites.size()) + " fall(s)";
    for (const WaterfallSite& w : sites)
    {
        char buf[256];
        std::snprintf(buf, sizeof(buf),
                      "; at (%.1f, %.1f, %.1f) m: drop %.1f m, width %.1f m, %s at %.2f m, %zu landing points, "
                      "%zu sheet points, facing (%.2f, %.2f)",
                      w.centre.x, w.centre.y, w.centre.z, w.drop, 2.0f * w.halfWidth, w.pool ? "pool" : "no pool",
                      w.poolY, w.landing.size(), w.sheet.size(), w.outward.x, w.outward.z);
        s += buf;
    }
    return s;
}
