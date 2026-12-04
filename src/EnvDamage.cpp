// Environment damage: marks, deformable wall patches, debris chunks and the trample map (see
// EnvDamage.h). CPU only; the scene hooks are in ScreamerEnvDamage.cpp, the GPU side in
// RendererEnvDamage.cpp and shaders/EnvDamage.hlsl (decals) / Vegetation.hlsl (trampled grass).

#include "EnvDamage.h"

#include "Effects.h" // GroundGrid
#include "Vegetation.h" // kGrassCell, kGrassTileCells

#include <algorithm>
#include <cmath>
#include <climits>
#include <cstring>
#include <fstream>
#include <functional>

using namespace DirectX;

namespace
{
constexpr float kPi = 3.14159265f;
constexpr float kGravity = 9.81f;
constexpr float kDeformSeverity = 8.0f; // m/s: weaker impacts leave marks only
constexpr float kMarkSeverity = 2.5f;   // impact marks from here (below: a scrape)
constexpr float kMergeTime = 0.35f;     // s: the contacts of one crash over several steps
constexpr float kMergeDistance = 1.6f;  // m
constexpr float kGrowTime = 0.14f;      // a bend / chip reaches its depth (s)
constexpr float kFallTime = 0.45f;      // posts and fences lean over (s)
constexpr float kScrapeStep = 0.3f;     // m between scrape mark segments
constexpr float kMudStep = 0.6f;        // m between mud segments
constexpr float kTrampleStep = 0.2f;    // m between trample stamps
constexpr uint32_t kHiddenFlag = 4u;    // DeformVertex flag (CarDamage::kFlagHidden): culled
constexpr uint32_t kEditKeepUpdates = 30;
constexpr uint32_t kGroundFillAlpha = 254u; // tools/export_track.py: ground fill, not a wall

XMFLOAT3 Add(XMFLOAT3 a, XMFLOAT3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
XMFLOAT3 Sub(XMFLOAT3 a, XMFLOAT3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
XMFLOAT3 Mul(XMFLOAT3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
float Dot(XMFLOAT3 a, XMFLOAT3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
XMFLOAT3 Cross(XMFLOAT3 a, XMFLOAT3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
float Length(XMFLOAT3 a) { return std::sqrt(Dot(a, a)); }
XMFLOAT3 Normalize(XMFLOAT3 a, XMFLOAT3 fallback = {0, 1, 0})
{
    const float l = Length(a);
    return l > 1e-6f ? Mul(a, 1.0f / l) : fallback;
}
XMFLOAT3 Lerp(XMFLOAT3 a, XMFLOAT3 b, float t) { return Add(a, Mul(Sub(b, a), t)); }
float Clamp(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
float Smooth01(float x)
{
    x = Clamp(x, 0.0f, 1.0f);
    return x * x * (3.0f - 2.0f * x);
}
float SmoothStep(float a, float b, float x) { return Smooth01((x - a) / (b - a)); }
float Bump(float x) // (1 - x^2)^2 on [0, 1], 0 beyond: smooth to zero at the edge
{
    if (x >= 1.0f) return 0.0f;
    const float q = 1.0f - x * x;
    return q * q;
}
float HorizontalDistance(XMFLOAT3 a, XMFLOAT3 b) { return std::sqrt((a.x - b.x) * (a.x - b.x) + (a.z - b.z) * (a.z - b.z)); }

uint32_t Hash(int x, int y, int z, uint32_t seed)
{
    uint32_t h = seed * 0x9E3779B1u + 0x7F4A7C15u;
    h ^= uint32_t(x) * 0x85EBCA77u;
    h = (h << 13) | (h >> 19);
    h ^= uint32_t(y) * 0xC2B2AE3Du;
    h = (h << 13) | (h >> 19);
    h ^= uint32_t(z) * 0x27D4EB2Fu;
    h ^= h >> 15;
    h *= 0x2C1B3C6Du;
    h ^= h >> 12;
    h *= 0x297A2D39u;
    h ^= h >> 15;
    return h;
}
float Hash01(uint32_t a, uint32_t b) { return float(Hash(int(a), int(b), 23, 71) >> 8) * (1.0f / 16777216.0f); }

// Trilinear value noise in 0..1, a function of the position only (coincident vertices of
// different polygons move together: no cracks).
float ValueNoise(XMFLOAT3 p, uint32_t seed)
{
    const float fx = std::floor(p.x), fy = std::floor(p.y), fz = std::floor(p.z);
    const int ix = int(fx), iy = int(fy), iz = int(fz);
    float tx = p.x - fx, ty = p.y - fy, tz = p.z - fz;
    tx = tx * tx * (3.0f - 2.0f * tx);
    ty = ty * ty * (3.0f - 2.0f * ty);
    tz = tz * tz * (3.0f - 2.0f * tz);
    float c[8];
    for (int k = 0; k < 8; ++k)
        c[k] = float(Hash(ix + (k & 1), iy + ((k >> 1) & 1), iz + (k >> 2), seed) >> 8) * (1.0f / 16777216.0f);
    const float x00 = c[0] + (c[1] - c[0]) * tx, x10 = c[2] + (c[3] - c[2]) * tx;
    const float x01 = c[4] + (c[5] - c[4]) * tx, x11 = c[6] + (c[7] - c[6]) * tx;
    const float y0 = x00 + (x10 - x00) * ty, y1 = x01 + (x11 - x01) * ty;
    return y0 + (y1 - y0) * tz;
}

uint32_t PackRgb(XMFLOAT3 c, float a)
{
    auto b = [](float v) { return uint32_t(Clamp(v, 0.0f, 1.0f) * 255.0f + 0.5f); };
    return b(c.x) | (b(c.y) << 8) | (b(c.z) << 16) | (b(a) << 24);
}
XMFLOAT3 UnpackRgb(uint32_t c)
{
    return XMFLOAT3(float(c & 255u) / 255.0f, float((c >> 8) & 255u) / 255.0f, float((c >> 16) & 255u) / 255.0f);
}
uint32_t PackDamage(float scuff, uint32_t flags)
{
    return uint32_t(Clamp(scuff, 0.0f, 1.0f) * 255.0f + 0.5f) | (flags << 24);
}

// Floor division (negative cells).
int FloorDiv(int a, int b) { return a >= 0 ? a / b : -((-a + b - 1) / b); }

// Distance in xz from p to the triangle (0 inside).
float PointTriangleDistance2D(float px, float pz, const XMFLOAT3& a, const XMFLOAT3& b, const XMFLOAT3& c)
{
    auto cross2 = [](float ax, float az, float bx, float bz) { return ax * bz - az * bx; };
    const float d1 = cross2(b.x - a.x, b.z - a.z, px - a.x, pz - a.z);
    const float d2 = cross2(c.x - b.x, c.z - b.z, px - b.x, pz - b.z);
    const float d3 = cross2(a.x - c.x, a.z - c.z, px - c.x, pz - c.z);
    const bool neg = d1 < 0.0f || d2 < 0.0f || d3 < 0.0f, pos = d1 > 0.0f || d2 > 0.0f || d3 > 0.0f;
    if (!(neg && pos)) return 0.0f;
    auto seg = [&](const XMFLOAT3& u, const XMFLOAT3& v) {
        const float ex = v.x - u.x, ez = v.z - u.z;
        const float l2 = ex * ex + ez * ez;
        float t = l2 > 1e-12f ? ((px - u.x) * ex + (pz - u.z) * ez) / l2 : 0.0f;
        t = Clamp(t, 0.0f, 1.0f);
        const float dx = px - (u.x + ex * t), dz = pz - (u.z + ez * t);
        return std::sqrt(dx * dx + dz * dz);
    };
    return std::min({seg(a, b), seg(b, c), seg(c, a)});
}

float SegmentDistance2D(float px, float pz, const XMFLOAT3& a, const XMFLOAT3& b)
{
    const float ex = b.x - a.x, ez = b.z - a.z;
    const float l2 = ex * ex + ez * ez;
    float t = l2 > 1e-12f ? ((px - a.x) * ex + (pz - a.z) * ez) / l2 : 0.0f;
    t = Clamp(t, 0.0f, 1.0f);
    const float dx = px - (a.x + ex * t), dz = pz - (a.z + ez * t);
    return std::sqrt(dx * dx + dz * dz);
}

bool RayTriangle(XMFLOAT3 o, XMFLOAT3 d, XMFLOAT3 a, XMFLOAT3 b, XMFLOAT3 c, float& t)
{
    const XMFLOAT3 e1 = Sub(b, a), e2 = Sub(c, a);
    const XMFLOAT3 p = Cross(d, e2);
    const float det = Dot(e1, p);
    if (std::fabs(det) < 1e-9f) return false;
    const float inv = 1.0f / det;
    const XMFLOAT3 s = Sub(o, a);
    const float u = Dot(s, p) * inv;
    if (u < -1e-5f || u > 1.0f + 1e-5f) return false;
    const XMFLOAT3 q = Cross(s, e1);
    const float v = Dot(d, q) * inv;
    if (v < -1e-5f || u + v > 1.0f + 1e-5f) return false;
    t = Dot(e2, q) * inv;
    return true;
}

// Rodrigues rotation of v about the unit axis k.
XMFLOAT3 Rotate(XMFLOAT3 v, XMFLOAT3 k, float angle)
{
    const float c = std::cos(angle), s = std::sin(angle);
    return Add(Add(Mul(v, c), Mul(Cross(k, v), s)), Mul(k, Dot(k, v) * (1.0f - c)));
}

uint32_t Texel(const std::vector<uint8_t>& atlas, UINT atlasW, UINT atlasH, uint32_t addr)
{
    if (atlasW != 256 || size_t(addr) >= size_t(atlasW) * atlasH) return 0xFF808080u;
    const uint8_t* t = atlas.data() + size_t(addr) * 4;
    return uint32_t(t[0]) | (uint32_t(t[1]) << 8) | (uint32_t(t[2]) << 16) | (uint32_t(t[3]) << 24);
}

uint64_t QuantKey(const XMFLOAT3& p)
{
    const int64_t x = int64_t(std::llround(p.x * 4000.0)), y = int64_t(std::llround(p.y * 4000.0)),
                  z = int64_t(std::llround(p.z * 4000.0));
    return uint64_t(x) * 0x9E3779B97F4A7C15ull ^ uint64_t(y) * 0xC2B2AE3D27D4EB4Full ^ uint64_t(z) * 0x165667B19E3779F9ull;
}
} // namespace

EnvironmentDamage::EnvironmentDamage() = default;
EnvironmentDamage::~EnvironmentDamage() = default;

const char* EnvironmentDamage::KindName(int kind)
{
    switch (kind)
    {
    case 0: return "rail";
    case 1: return "concrete";
    case 2: return "fence";
    case 3: return "post";
    default: return "none";
    }
}

// =============================================================================================
// Track index and ground
// =============================================================================================

void EnvironmentDamage::BuildIndex(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                                   const MeshRange& track, const MeshRange& exclude, const std::vector<uint8_t>& atlas,
                                   UINT atlasW, UINT atlasH, const std::vector<const std::vector<XMFLOAT3>*>& lines)
{
    if (indexed_) return;
    indexed_ = true;
    vertices_ = &vertices;
    indices_ = &indices;
    atlas_ = &atlas;
    atlasW_ = atlasW;
    atlasH_ = atlasH;
    track_ = track;
    if (track.indexCount < 3) return;

    ground_ = std::make_unique<GroundGrid>();
    ground_->Build(vertices, indices, track, &atlas, atlasW, atlasH, lines);
    // Green materials the racing lines run on for long stretches are the road there (MAP3's
    // grass-coloured lanes), not a verge: no trampling, no mud on them. Real verges are crossed
    // only where a corner is cut.
    {
        std::unordered_map<uint32_t, uint32_t> hits;
        for (const std::vector<XMFLOAT3>* line : lines)
        {
            float travelled = 0.0f;
            for (size_t i = 1; i < line->size(); ++i)
            {
                travelled += Length(Sub((*line)[i], (*line)[i - 1]));
                if (travelled < 2.0f) continue;
                travelled = 0.0f;
                const XMFLOAT3& p = (*line)[i];
                const GroundHit h = ground_->Query(p.x, p.z, p.y, 1.0f, 0.8f);
                if (h.hit && h.surface == 1) ++hits[PackRgb(h.color, 0.0f)];
            }
        }
        for (const auto& kv : hits)
            if (kv.second >= 40) pavedGreen_.push_back(kv.first);
        std::sort(pavedGreen_.begin(), pavedGreen_.end());
        if (!pavedGreen_.empty())
            LogInfo("Environment damage: %zu green materials are driven on along the racing lines (road, not grass)",
                    pavedGreen_.size());
    }

    // Candidate triangles: everything a car can hit or stand next to; the ground fill and large
    // flat faces (roads, terrain, roofs) never become part of a patch.
    std::vector<uint32_t> tris;
    float x0 = 1e30f, x1 = -1e30f, z0 = 1e30f, z1 = -1e30f;
    const uint32_t end = std::min<uint32_t>(track.indexStart + track.indexCount, uint32_t(indices.size()));
    for (uint32_t i = track.indexStart; i + 2 < end; i += 3)
    {
        if (exclude.indexCount && i >= exclude.indexStart && i < exclude.indexStart + exclude.indexCount) continue;
        const Vertex& v0 = vertices[indices[i]];
        const Vertex& v1 = vertices[indices[i + 1]];
        const Vertex& v2 = vertices[indices[i + 2]];
        if ((v0.color >> 24) == kGroundFillAlpha && (v0.pattern & 0xFFu) != kPatternAtlasAlpha) continue;
        const XMFLOAT3 cr = Cross(Sub(v1.pos, v0.pos), Sub(v2.pos, v0.pos));
        const float l = Length(cr);
        if (l < 1e-6f) continue;
        tris.push_back(i / 3);
        x0 = std::min({x0, v0.pos.x, v1.pos.x, v2.pos.x});
        x1 = std::max({x1, v0.pos.x, v1.pos.x, v2.pos.x});
        z0 = std::min({z0, v0.pos.z, v1.pos.z, v2.pos.z});
        z1 = std::max({z1, v0.pos.z, v1.pos.z, v2.pos.z});
    }
    if (tris.empty()) return;
    gx0_ = x0 - 1.0f;
    gz0_ = z0 - 1.0f;
    gnx_ = int((x1 - gx0_) / kCell) + 2;
    gnz_ = int((z1 - gz0_) / kCell) + 2;
    auto cells = [&](uint32_t t, auto&& fn) {
        const uint32_t i = t * 3;
        const XMFLOAT3& a = vertices[indices[i]].pos;
        const XMFLOAT3& b = vertices[indices[i + 1]].pos;
        const XMFLOAT3& c = vertices[indices[i + 2]].pos;
        const int i0 = std::max(0, int((std::min({a.x, b.x, c.x}) - gx0_) / kCell));
        const int i1 = std::min(gnx_ - 1, int((std::max({a.x, b.x, c.x}) - gx0_) / kCell));
        const int k0 = std::max(0, int((std::min({a.z, b.z, c.z}) - gz0_) / kCell));
        const int k1 = std::min(gnz_ - 1, int((std::max({a.z, b.z, c.z}) - gz0_) / kCell));
        for (int k = k0; k <= k1; ++k)
            for (int ii = i0; ii <= i1; ++ii) fn(size_t(k) * gnx_ + ii);
    };
    std::vector<uint32_t> counts(size_t(gnx_) * gnz_ + 1, 0);
    for (uint32_t t : tris) cells(t, [&](size_t c) { ++counts[c]; });
    cellStart_.assign(counts.size(), 0);
    for (size_t c = 1; c < counts.size(); ++c) cellStart_[c] = cellStart_[c - 1] + counts[c - 1];
    cellTris_.resize(cellStart_.back());
    std::vector<uint32_t> fill(cellStart_.begin(), cellStart_.end() - 1);
    for (uint32_t t : tris) cells(t, [&](size_t c) { cellTris_[fill[c]++] = t; });
    stamp_.assign(indices.size() / 3 + 1, 0);
    LogInfo("Environment damage index: %zu wall / object triangles of %u, grid %dx%d of %.0f m, %zu entries", tris.size(),
            track.indexCount / 3, gnx_, gnz_, kCell, cellTris_.size());
}

void EnvironmentDamage::OriginalTri(uint32_t tri, uint32_t& a, uint32_t& b, uint32_t& c) const
{
    auto it = saved_.find(tri);
    if (it != saved_.end())
    {
        a = it->second.a, b = it->second.b, c = it->second.c;
        return;
    }
    const std::vector<uint32_t>& idx = *indices_;
    a = idx[tri * 3], b = idx[tri * 3 + 1], c = idx[tri * 3 + 2];
}

float EnvironmentDamage::GroundHeight(float x, float z, float yRef, float fallback) const
{
    if (!ground_ || ground_->Empty()) return fallback;
    const GroundHit h = ground_->Query(x, z, yRef, 2.5f, 0.8f);
    return h.hit ? h.y : fallback;
}

int EnvironmentDamage::SurfaceAt(float x, float z, float y, float* height) const
{
    if (!ground_ || ground_->Empty()) return -1;
    const GroundHit h = ground_->Query(x, z, y, 1.5f, 1.0f);
    if (!h.hit) return -1;
    if (height) *height = h.y;
    if (h.surface == 1 && std::binary_search(pavedGreen_.begin(), pavedGreen_.end(), PackRgb(h.color, 0.0f))) return 0;
    return int(h.surface);
}

EnvironmentDamage::WallHit EnvironmentDamage::CastWall(const XMFLOAT3& p, const XMFLOAT3& n, float reach) const
{
    WallHit w;
    if (cellTris_.empty()) return w;
    const XMFLOAT3 origin = Add(p, Mul(n, 0.6f));
    const XMFLOAT3 dir = Mul(n, -1.0f);
    const float len = reach + 0.6f;
    const XMFLOAT3 tip = Add(origin, Mul(dir, len));
    const int i0 = std::max(0, int((std::min(origin.x, tip.x) - 0.05f - gx0_) / kCell));
    const int i1 = std::min(gnx_ - 1, int((std::max(origin.x, tip.x) + 0.05f - gx0_) / kCell));
    const int k0 = std::max(0, int((std::min(origin.z, tip.z) - 0.05f - gz0_) / kCell));
    const int k1 = std::min(gnz_ - 1, int((std::max(origin.z, tip.z) + 0.05f - gz0_) / kCell));
    if (++stampId_ == 0)
    {
        std::fill(stamp_.begin(), stamp_.end(), 0u);
        stampId_ = 1;
    }
    const std::vector<Vertex>& V = *vertices_;
    float best = len;
    for (int k = k0; k <= k1; ++k)
        for (int i = i0; i <= i1; ++i)
        {
            const size_t c = size_t(k) * gnx_ + i;
            for (uint32_t j = cellStart_[c]; j < cellStart_[c + 1]; ++j)
            {
                const uint32_t t = cellTris_[j];
                if (stamp_[t] == stampId_) continue;
                stamp_[t] = stampId_;
                uint32_t a, b, cc;
                OriginalTri(t, a, b, cc);
                float tt = 0.0f;
                if (!RayTriangle(origin, dir, V[a].pos, V[b].pos, V[cc].pos, tt) || tt < 0.0f || tt >= best) continue;
                best = tt;
                w.hit = true;
                w.tri = t;
                w.pos = Add(origin, Mul(dir, tt));
                XMFLOAT3 fn = Normalize(Cross(Sub(V[b].pos, V[a].pos), Sub(V[cc].pos, V[a].pos)), n);
                if (Dot(fn, n) < 0.0f) fn = Mul(fn, -1.0f);
                w.faceNormal = fn;
            }
        }
    return w;
}

void EnvironmentDamage::Gather(const XMFLOAT3& centre, float radius, float yLo, float yHi, std::vector<uint32_t>& out) const
{
    out.clear();
    if (cellTris_.empty()) return;
    const int i0 = std::max(0, int((centre.x - radius - gx0_) / kCell));
    const int i1 = std::min(gnx_ - 1, int((centre.x + radius - gx0_) / kCell));
    const int k0 = std::max(0, int((centre.z - radius - gz0_) / kCell));
    const int k1 = std::min(gnz_ - 1, int((centre.z + radius - gz0_) / kCell));
    if (++stampId_ == 0)
    {
        std::fill(stamp_.begin(), stamp_.end(), 0u);
        stampId_ = 1;
    }
    const std::vector<Vertex>& V = *vertices_;
    for (int k = k0; k <= k1; ++k)
        for (int i = i0; i <= i1; ++i)
        {
            const size_t c = size_t(k) * gnx_ + i;
            for (uint32_t j = cellStart_[c]; j < cellStart_[c + 1]; ++j)
            {
                const uint32_t t = cellTris_[j];
                if (stamp_[t] == stampId_) continue;
                stamp_[t] = stampId_;
                uint32_t a, b, cc;
                OriginalTri(t, a, b, cc);
                const XMFLOAT3 &pa = V[a].pos, &pb = V[b].pos, &pc = V[cc].pos;
                if (std::max({pa.y, pb.y, pc.y}) < yLo || std::min({pa.y, pb.y, pc.y}) > yHi) continue;
                if (PointTriangleDistance2D(centre.x, centre.z, pa, pb, pc) > radius) continue;
                out.push_back(t);
            }
        }
    std::sort(out.begin(), out.end());
}

XMFLOAT3 EnvironmentDamage::MaterialColor(const Vertex& v) const
{
    const uint32_t pattern = v.pattern & 0xFFu;
    if ((pattern == kPatternAtlas || pattern == kPatternAtlasAlpha) && atlas_ && atlasW_ == 256)
    {
        const uint64_t key = (uint64_t(v.texBase) << 32) | v.texSize;
        auto it = materialColors_.find(key);
        if (it != materialColors_.end()) return it->second;
        double r = 0, g = 0, b = 0, n = 0;
        const uint32_t mu = v.texSize & 0xFFFFu, mv = v.texSize >> 16;
        for (uint32_t y = 0; y <= mv && y < 512; y += (mv > 64 ? 2 : 1))
            for (uint32_t x = 0; x <= mu && x < 256; x += (mu > 64 ? 2 : 1))
            {
                const uint32_t t = Texel(*atlas_, atlasW_, atlasH_, v.texBase + y * 256 + x);
                if ((t >> 24) == 0) continue;
                r += t & 255u, g += (t >> 8) & 255u, b += (t >> 16) & 255u, n += 1;
            }
        const XMFLOAT3 c = n > 0 ? XMFLOAT3(float(r / n / 255.0), float(g / n / 255.0), float(b / n / 255.0))
                                 : XMFLOAT3(0.5f, 0.5f, 0.5f);
        materialColors_[key] = c;
        return c;
    }
    return UnpackRgb(v.color);
}

EnvironmentDamage::Region EnvironmentDamage::Classify(const XMFLOAT3& hit, const XMFLOAT3& n) const
{
    Region r;
    const XMFLOAT3 front = Add(hit, Mul(n, 0.8f));
    r.groundY = GroundHeight(front.x, front.z, hit.y - 0.6f, hit.y - 0.7f);
    r.topY = r.groundY + 1.0f;
    std::vector<uint32_t> tris;
    Gather(hit, 1.0f, r.groundY - 0.3f, r.groundY + 6.0f, tris);
    const XMFLOAT3 along = Normalize(Cross(XMFLOAT3(0, 1, 0), n), XMFLOAT3(1, 0, 0));
    const std::vector<Vertex>& V = *vertices_;
    double area = 0.0, alpha = 0.0, facing = 0.0, back = 0.0, backNear = 0.0, cr = 0.0, cg = 0.0, cb = 0.0, cw = 0.0;
    float top = r.groundY, lo = 1e9f, hi = -1e9f, alphaLow = 1e9f;
    for (uint32_t t : tris)
    {
        uint32_t a, b, c;
        OriginalTri(t, a, b, c);
        const XMFLOAT3 &p0 = V[a].pos, &p1 = V[b].pos, &p2 = V[c].pos;
        const XMFLOAT3 crs = Cross(Sub(p1, p0), Sub(p2, p0));
        const float l = Length(crs);
        if (l < 1e-6f) continue;
        const XMFLOAT3 fn = Mul(crs, 1.0f / l);
        const float maxY = std::max({p0.y, p1.y, p2.y});
        if (std::fabs(fn.y) > 0.8f && maxY < r.groundY + 0.25f) continue; // the road at the wall's foot
        const float A = 0.5f * l;
        area += A;
        if ((V[a].pattern & 0xFFu) == kPatternAtlasAlpha)
        {
            alpha += A;
            alphaLow = std::min({alphaLow, p0.y, p1.y, p2.y});
        }
        const float dn = Dot(fn, n);
        const XMFLOAT3 cen = Mul(Add(Add(p0, p1), p2), 1.0f / 3.0f);
        const float depth = Dot(Sub(hit, cen), n); // > 0: behind the hit point
        if (dn > 0.5f)
        {
            facing += A;
            const XMFLOAT3 col = MaterialColor(V[a]);
            cr += col.x * A, cg += col.y * A, cb += col.z * A, cw += A;
        }
        if (dn < -0.5f && depth > 0.02f && depth < 0.75f) back += A;
        if (dn < -0.5f && depth > 0.02f && depth < 0.35f) backNear += A;
        top = std::max(top, std::min(maxY, r.groundY + 6.0f));
        for (const XMFLOAT3* p : {&p0, &p1, &p2})
        {
            const float s = Clamp(Dot(Sub(*p, hit), along), -1.5f, 1.5f);
            lo = std::min(lo, s), hi = std::max(hi, s);
        }
    }
    r.topY = top;
    if (cw > 0.0) r.albedo = XMFLOAT3(float(cr / cw), float(cg / cw), float(cb / cw));
    if (area < 1e-4)
    {
        r.kind = kConcrete;
        return r;
    }
    const float height = top - r.groundY, width = hi - lo;
    const bool thin = back > 0.05 * std::max(facing, 1e-3);
    const XMFLOAT3 c = r.albedo;
    const float mx = std::max({c.x, c.y, c.z}), mn = std::min({c.x, c.y, c.z});
    const bool concreteLook = mx - mn < 0.08f && mx > 0.42f; // light, unsaturated grey
    if (alpha >= 0.3 * area) r.kind = kFence;
    else if (height <= 1.5f) r.kind = (concreteLook && backNear <= 0.05 * std::max(facing, 1e-3)) ? kConcrete : kRail;
    else if (thin && (width < 1.2f || height < 6.5f)) r.kind = kPost;
    else r.kind = kConcrete;
    r.baseY = r.kind == kFence && alphaLow < 1e8f ? std::max(r.groundY, alphaLow) : r.groundY;
    return r;
}

int EnvironmentDamage::ClassifyAt(const XMFLOAT3& p, const XMFLOAT3& n, XMFLOAT3* hit) const
{
    const XMFLOAT3 nh = Normalize(XMFLOAT3(n.x, 0.0f, n.z), XMFLOAT3(1, 0, 0));
    const WallHit w = CastWall(p, nh, 1.6f);
    if (!w.hit) return -1;
    if (hit) *hit = w.pos;
    return int(Classify(w.pos, nh).kind);
}

// =============================================================================================
// Pool
// =============================================================================================

void EnvironmentDamage::Prepare(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices)
{
    decals_.assign(kMarkCapacity + kMudCapacity, EnvDecalGpu{});
    trample_.assign(size_t(kTrampleBlocks) * 64, 0u);
    trampleVersions_.assign(kTrampleBlocks, 1);
    trampleKeys_.assign(kTrampleBlocks, 0);
    trampleUsed_.assign(kTrampleBlocks, 0);
    records_.clear();
    poolFirstIndex_ = uint32_t(indices.size()); // Prepared() from here on
    poolFirstVertex_ = uint32_t(vertices.size());

    // The hidden vertex: an alpha-tested material on a transparent texel. Original triangles
    // replaced by a patch get all three indices pointing at it: zero area for the rasteriser,
    // and the ray queries (which read the indices of the static BLAS's triangle) find a
    // transparent texel there and pass through.
    uint32_t transparent = kNone;
    if (atlas_ && atlasW_ == 256 && track_.indexCount > 0)
        for (size_t i = 0; i < atlas_->size() / 4; ++i)
            if ((*atlas_)[i * 4 + 3] == 0)
            {
                transparent = uint32_t(i);
                break;
            }
    Vertex hidden = {};
    hidden.pos = XMFLOAT3(0, 0, 0);
    hidden.normal = XMFLOAT3(0, 1, 0);
    hidden.uv = XMFLOAT2(0, 0);
    hidden.color = 0;
    hidden.pattern = kPatternAtlasAlpha;
    hidden.texBase = transparent == kNone ? 0 : transparent;
    hidden.texSize = 0;
    hiddenTexel_ = transparent != kNone && !cellTris_.empty();
    if (!cellTris_.empty() && transparent == kNone)
        LogWarn("Environment damage: no transparent texel in the atlas: walls get marks but no deformation");

    if (hiddenTexel_)
    {
        // Patch pool: identity indices; the records place (and hide) every vertex.
        vertices.resize(size_t(poolFirstVertex_) + size_t(kPatchSlots) * kPatchVertices, hidden);
        indices.reserve(indices.size() + size_t(kPatchSlots) * kPatchVertices + 64);
        for (uint32_t k = 0; k < kPatchSlots * kPatchVertices; ++k) indices.push_back(poolFirstVertex_ + k);
        records_.resize(size_t(kPatchSlots) * kPatchVertices);
        for (DeformVertex& r : records_)
        {
            r.pos = r.prevPos = XMFLOAT3(0, 0, 0);
            r.normal = XMFLOAT3(0, 1, 0);
            r.damage = PackDamage(0.0f, kHiddenFlag);
        }
    }
    hiddenVertex_ = uint32_t(vertices.size());
    vertices.push_back(hidden);

    // Debris chunks: jittered boxes, flat faces with baked shading (pattern 0, white x the draw's
    // tint = the wall's colour), wound clockwise seen from outside.
    for (uint32_t v = 0; v < kChunkVariants; ++v)
    {
        const XMFLOAT3 h(0.07f + 0.035f * Hash01(v, 1), 0.05f + 0.03f * Hash01(v, 2), 0.06f + 0.04f * Hash01(v, 3));
        XMFLOAT3 corner[8];
        for (int k = 0; k < 8; ++k)
        {
            const float j = 0.75f + 0.45f * Hash01(v * 8 + k, 4);
            corner[k] = XMFLOAT3((k & 1 ? h.x : -h.x) * j, (k & 2 ? h.y : -h.y) * (0.8f + 0.4f * Hash01(v * 8 + k, 5)),
                                 (k & 4 ? h.z : -h.z) * j);
        }
        // Faces: corner lists in any order, sorted around the outward axis below.
        static const int faces[6][4] = {{1, 3, 7, 5}, {0, 4, 6, 2}, {2, 6, 7, 3}, {0, 1, 5, 4}, {4, 5, 7, 6}, {0, 2, 3, 1}};
        static const float shade[6] = {0.82f, 0.74f, 1.0f, 0.55f, 0.88f, 0.68f};
        const uint32_t start = uint32_t(indices.size());
        float radius = 0.0f;
        for (int f = 0; f < 6; ++f)
        {
            const XMFLOAT3 p0 = corner[faces[f][0]], p1 = corner[faces[f][1]], p2 = corner[faces[f][2]],
                           p3 = corner[faces[f][3]];
            const XMFLOAT3 cen = Mul(Add(Add(p0, p1), Add(p2, p3)), 0.25f);
            XMFLOAT3 nrm = Normalize(Cross(Sub(p1, p0), Sub(p2, p0)));
            const bool flip = Dot(nrm, cen) < 0.0f;
            if (flip) nrm = Mul(nrm, -1.0f);
            const uint32_t base = uint32_t(vertices.size());
            const XMFLOAT3 quad[4] = {p0, p1, p2, p3};
            for (int k = 0; k < 4; ++k)
            {
                Vertex vx = {};
                vx.pos = quad[k];
                vx.normal = nrm;
                vx.uv = XMFLOAT2(0, 0);
                vx.color = PackRgb(XMFLOAT3(shade[f], shade[f], shade[f]), 1.0f);
                vx.pattern = kPatternFlat;
                vertices.push_back(vx);
                radius = std::max(radius, Length(quad[k]));
            }
            // cross(p1 - p0, p2 - p0) = visible side (the exporter's convention).
            if (!flip) indices.insert(indices.end(), {base, base + 1, base + 2, base, base + 2, base + 3});
            else indices.insert(indices.end(), {base, base + 2, base + 1, base, base + 3, base + 2});
        }
        chunkMesh_[v] = MeshRange{start, uint32_t(indices.size()) - start};
        chunkRadius_[v] = radius;
    }
    for (Patch& p : patches_) p = Patch{};
    RefreshView();
    LogInfo("Environment damage ready: %s%u patch slots of %u triangles (%.1f MB of pool vertices, %.1f MB of records), "
            "%u marks + %u mud segments, trample map of %u blocks (%.0f m^2), %u debris slots",
            hiddenTexel_ ? "" : "NO deformation, ", hiddenTexel_ ? kPatchSlots : 0, kPatchTriangles,
            hiddenTexel_ ? kPatchSlots * kPatchVertices * sizeof(Vertex) / 1048576.0 : 0.0,
            records_.size() * sizeof(DeformVertex) / 1048576.0, kMarkCapacity, kMudCapacity, kTrampleBlocks,
            kTrampleBlocks * 64 * kGrassCell * kGrassCell, kDebrisSlots);
}

MeshRange EnvironmentDamage::PatchMesh(uint32_t slot) const
{
    if (!HasPool() || slot >= kPatchSlots) return MeshRange{};
    return MeshRange{poolFirstIndex_ + slot * kPatchVertices, kPatchVertices};
}

void EnvironmentDamage::Edit(uint32_t first, uint32_t count, bool indexBuffer)
{
    if (count == 0) return;
    EnvBufferEdit e;
    e.serial = ++editSerial_;
    e.first = first;
    e.count = count;
    e.indexBuffer = indexBuffer ? 1u : 0u;
    edits_.push_back(e);
    editUpdate_.push_back(update_);
    ++counters_.edits;
}

// =============================================================================================
// Reset / update
// =============================================================================================

void EnvironmentDamage::Reset(std::vector<uint32_t>& indices)
{
    if (!Prepared()) return;
    for (uint32_t s = 0; s < kPatchSlots; ++s)
        if (patches_[s].active) Retire(s, indices, true);
    // Anything still hidden (should be none) goes back too.
    for (const auto& kv : saved_)
    {
        indices[kv.first * 3] = kv.second.a;
        indices[kv.first * 3 + 1] = kv.second.b;
        indices[kv.first * 3 + 2] = kv.second.c;
        Edit(kv.first * 3, 3, true);
    }
    saved_.clear();
    std::fill(decals_.begin(), decals_.end(), EnvDecalGpu{});
    markHead_ = markCount_ = mudHead_ = mudCount_ = 0;
    std::fill(trample_.begin(), trample_.end(), 0u);
    for (uint64_t& v : trampleVersions_) ++v;
    std::fill(trampleKeys_.begin(), trampleKeys_.end(), 0ull);
    std::fill(trampleUsed_.begin(), trampleUsed_.end(), 0ull);
    trampleIndex_.clear();
    trampleY_.clear();
    trampleCount_ = 0;
    for (Debris& d : debris_) d = Debris{};
    scrapes_.clear();
    tyreTracks_.clear();
    recent_.clear();
    restClock_.clear();
    restStamped_.clear();
    scrapeMarksByCar_.clear();
    patchByCar_.clear();
    time_ = -1.0;
    nextDecay_ = -1.0;
    RefreshView();
}

void EnvironmentDamage::Update(double time, const std::vector<ContactEvent>& contacts, const std::vector<TyreContact>& tyres,
                               const std::vector<CarInfo>& cars, const std::vector<XMFLOAT3>& restingDebris,
                               std::vector<Vertex>& vertices, std::vector<uint32_t>& indices)
{
    if (!Prepared() || !settings.enabled) return;
    LARGE_INTEGER q0, q1, f;
    QueryPerformanceCounter(&q0);
    if (time < time_ - 1e-6) Reset(indices); // time went back: the race is simulated again
    const float dt = time_ < 0.0 ? 0.0f : float(time - time_);
    ++update_;
    ++counters_.frames;

    // Originals of new patches disappear a few updates after the patch is drawn (frames in flight
    // still drawing them never see a hole).
    for (uint32_t s = 0; s < kPatchSlots; ++s)
        if (patches_[s].active && !patches_[s].pendingHide.empty() && update_ >= patches_[s].hideAt)
            HidePending(s, indices, false);

    // Contacts with the environment.
    for (const ContactEvent& e : contacts)
    {
        if (e.carB != 0xFFFFFFFFu) continue;
        ++counters_.contacts;
        const CarInfo* info = e.carA < cars.size() ? &cars[e.carA] : nullptr;
        const XMFLOAT3 n = Normalize(XMFLOAT3(e.normal.x, 0.0f, e.normal.z), XMFLOAT3(1, 0, 0));
        const float severity = std::max(e.relSpeed, std::fabs(e.impulse));
        const WallHit w = CastWall(e.position, n, 1.6f);
        if (!w.hit)
        {
            ++counters_.wallMisses;
            continue;
        }
        ScrapeMark(e.carA, e, w, info, time);
        if (e.type == 1 && severity >= kMarkSeverity) OnImpact(e.carA, e, w, info, time, vertices, indices);
    }

    TyreUpdate(tyres, cars, time, dt);

    // Grass under debris that came to rest (the cars' parts, and the wall chunks).
    for (const XMFLOAT3& p : restingDebris)
    {
        float y = 0.0f;
        if (SurfaceAt(p.x, p.z, p.y, &y) == 1 && p.y - y < 0.6f)
        {
            Stamp(p, p, 0.32f, 0.85f, XMFLOAT3(1, 0, 0), 0.1f);
            ++counters_.debrisStamps;
        }
    }
    StepDebris(dt);
    for (const Debris& d : debris_)
    {
        if (!d.active || !d.resting || d.stamped) continue;
        float y = 0.0f;
        if (SurfaceAt(d.pos.x, d.pos.z, d.pos.y, &y) == 1)
        {
            Stamp(d.pos, d.pos, 0.22f * d.scale + 0.12f, 0.8f, XMFLOAT3(1, 0, 0), 0.05f);
            ++counters_.debrisStamps;
        }
        const_cast<Debris&>(d).stamped = true;
    }

    // Patches growing (bend, chip, lean) and one more update to settle the motion vectors.
    for (uint32_t s = 0; s < kPatchSlots; ++s)
        if (patches_[s].active && (patches_[s].growing || patches_[s].settle)) RebuildRecords(s, time, false);

    Decay(time);

    // Bookkeeping: old merge candidates, edits the renderer has long copied.
    recent_.erase(std::remove_if(recent_.begin(), recent_.end(), [&](const Impact& im) { return time - im.time > 1.0; }),
                  recent_.end());
    size_t drop = 0;
    while (drop < edits_.size() && editUpdate_[drop] + kEditKeepUpdates < update_) ++drop;
    if (drop > 0)
    {
        editFloor_ = edits_[drop - 1].serial;
        edits_.erase(edits_.begin(), edits_.begin() + drop);
        editUpdate_.erase(editUpdate_.begin(), editUpdate_.begin() + drop);
    }
    RefreshView();
    time_ = time;
    QueryPerformanceCounter(&q1);
    QueryPerformanceFrequency(&f);
    const double ms = double(q1.QuadPart - q0.QuadPart) * 1000.0 / double(f.QuadPart);
    counters_.updateMs += ms;
    counters_.maxUpdateMs = std::max(counters_.maxUpdateMs, ms);
}

void EnvironmentDamage::RefreshView()
{
    view_.enabled = settings.enabled && Prepared();
    view_.decals = decals_.data();
    view_.decalCount = uint32_t(decals_.size());
    view_.trample = trample_.data();
    view_.trampleVersions = trampleVersions_.data();
    view_.trampleBlocks = uint32_t(trampleVersions_.size());
    view_.trampleIndex = &trampleIndex_;
    view_.edits = &edits_;
    view_.editSerial = editSerial_;
    view_.editFloor = editFloor_;
}

// =============================================================================================
// Marks
// =============================================================================================

void EnvironmentDamage::AddDecal(EnvDecalGpu d, bool mud)
{
    if (mud)
    {
        decals_[kMarkCapacity + mudHead_] = d;
        mudHead_ = (mudHead_ + 1) % kMudCapacity;
        mudCount_ = std::min(mudCount_ + 1, kMudCapacity);
        ++counters_.mudMarks;
    }
    else
    {
        decals_[markHead_] = d;
        markHead_ = (markHead_ + 1) % kMarkCapacity;
        markCount_ = std::min(markCount_ + 1, kMarkCapacity);
    }
}

float EnvironmentDamage::DentDepthAt(const XMFLOAT3& p) const
{
    float depth = 0.0f;
    for (const Patch& pt : patches_)
    {
        if (!pt.active) continue;
        for (const Dent& d : pt.dents)
        {
            if (HorizontalDistance(p, d.centre) > d.radius) continue;
            depth = std::max(depth, d.kind == kRail || d.kind == kConcrete ? d.depth : 0.35f);
        }
    }
    return depth;
}

void EnvironmentDamage::ScrapeMark(uint32_t car, const ContactEvent& e, const WallHit& w, const CarInfo* info, double time)
{
    ++counters_.scrapeContacts;
    // The physics' push direction (smooth along a wall made of many faces), horizontal.
    const XMFLOAT3 n = Normalize(XMFLOAT3(e.normal.x, 0.0f, e.normal.z), XMFLOAT3(1, 0, 0));
    ScrapeTrack& tr = scrapes_[car];
    const XMFLOAT3 p = w.pos;
    if (!tr.active || time - tr.time > 0.3 || Length(Sub(p, tr.last)) > 2.5f || Dot(n, tr.normal) < 0.6f)
    {
        tr.active = true;
        tr.last = p;
        tr.normal = n;
        tr.time = time;
        return;
    }
    const XMFLOAT3 d = Sub(p, tr.last);
    const XMFLOAT3 along = Sub(d, Mul(n, Dot(d, n)));
    const float len = Length(along);
    if (len < kScrapeStep)
    {
        tr.time = time;
        return;
    }
    const uint32_t seed = ++eventCounter_;
    const XMFLOAT3 nn = Normalize(Add(n, tr.normal), n);
    XMFLOAT3 u = Mul(along, 1.0f / len);
    u = Normalize(Sub(u, Mul(nn, Dot(u, nn))), u);
    // Paint from the speed along the wall, rubber where the tyres reach (low marks) or by chance,
    // gouges from the pressure.
    float tangential = 10.0f;
    if (info) tangential = Length(Sub(info->vel, Mul(nn, Dot(info->vel, nn))));
    const float groundY = GroundHeight(p.x + nn.x * 0.8f, p.z + nn.z * 0.8f, p.y - 0.6f, p.y - 0.7f);
    const float paint = Clamp(0.35f + 0.018f * tangential + 0.2f * Hash01(seed, 1), 0.3f, 0.95f);
    float rubber = Hash01(seed, 2) < 0.35f ? 0.35f + 0.45f * Hash01(seed, 3) : 0.1f * Hash01(seed, 3);
    if (p.y - groundY < 0.5f) rubber = std::min(1.0f, rubber + 0.4f);
    const float gouge = Clamp(0.1f + 0.12f * std::max(e.relSpeed, std::fabs(e.impulse)) + 0.35f * Hash01(seed, 4) - 0.1f, 0.0f, 1.0f);
    // The wall's colour under the mark: the hit face's material.
    XMFLOAT3 albedo(0.5f, 0.5f, 0.5f);
    if (w.tri != kNone)
    {
        uint32_t a, b, cc;
        OriginalTri(w.tri, a, b, cc);
        albedo = MaterialColor((*vertices_)[a]);
    }

    EnvDecalGpu dc = {};
    dc.centre = Mul(Add(tr.last, p), 0.5f);
    dc.axisU = u;
    dc.halfU = 0.5f * len + 0.07f;
    dc.normal = nn;
    dc.halfV = 0.09f + 0.07f * Hash01(seed, 5) + 0.01f * std::min(tangential, 6.0f);
    dc.front = 0.1f;
    dc.back = 0.12f + DentDepthAt(dc.centre);
    dc.kind = kEnvDecalScrape;
    dc.color = PackRgb(info ? info->paint : XMFLOAT3(0.6f, 0.1f, 0.1f), paint);
    dc.albedo = PackRgb(albedo, rubber);
    dc.strength = 1.0f;
    dc.seed = Hash01(seed, 6) * 97.0f;
    dc.birth = float(time);
    dc.gouge = gouge;
    AddDecal(dc, false);
    ++counters_.scrapeMarks;
    ++scrapeMarksByCar_[car];
    tr.last = p;
    tr.normal = nn;
    tr.time = time;
}

void EnvironmentDamage::ImpactMark(uint32_t car, const WallHit& w, const XMFLOAT3& n, const Region& r, float severity,
                                   const CarInfo* info, double time)
{
    (void)car;
    const uint32_t seed = ++eventCounter_;
    XMFLOAT3 along = Normalize(Cross(XMFLOAT3(0, 1, 0), n), XMFLOAT3(1, 0, 0));
    if (info && Dot(along, info->vel) < 0.0f) along = Mul(along, -1.0f);
    const float size = Clamp(0.22f + 0.026f * severity, 0.3f, 1.15f);
    EnvDecalGpu dc = {};
    dc.centre = w.pos;
    dc.axisU = along;
    dc.halfU = size * (r.kind == kConcrete ? 1.0f : 1.35f);
    dc.halfV = size * (r.kind == kConcrete ? 1.0f : 0.75f);
    dc.normal = n;
    dc.front = 0.12f;
    const float expected = r.kind == kConcrete ? Clamp(0.0035f * (severity - 6.0f), 0.025f, 0.11f)
                                               : Clamp(0.011f * (severity - 6.0f), 0.04f, 0.38f);
    dc.back = 0.14f + (severity >= kDeformSeverity ? expected : 0.0f);
    dc.kind = r.kind == kConcrete ? kEnvDecalCrack : kEnvDecalCrumple;
    dc.color = PackRgb(info ? info->paint : XMFLOAT3(0.6f, 0.1f, 0.1f), Clamp(0.45f + 0.012f * severity, 0.45f, 0.85f));
    dc.albedo = PackRgb(r.albedo, 0.2f);
    dc.strength = Clamp(0.4f + 0.025f * severity, 0.45f, 1.0f);
    dc.seed = Hash01(seed, 7) * 97.0f;
    dc.birth = float(time);
    dc.gouge = Clamp(severity / 30.0f, 0.2f, 1.0f);
    AddDecal(dc, false);
    ++counters_.impactMarks;
}

// =============================================================================================
// Patches
// =============================================================================================

uint32_t EnvironmentDamage::AllocateSlot()
{
    uint32_t best = kNone;
    for (uint32_t s = 0; s < kPatchSlots; ++s)
    {
        const Patch& p = patches_[s];
        if (p.active || p.freeSince + kReuseDelay > update_) continue;
        if (best == kNone || p.freeSince < patches_[best].freeSince) best = s;
    }
    return best;
}

uint32_t EnvironmentDamage::FreeSlots() const
{
    uint32_t n = 0;
    for (const Patch& p : patches_) n += p.active ? 0u : 1u;
    return n;
}

void EnvironmentDamage::Retire(uint32_t slot, std::vector<uint32_t>& indices, bool restore)
{
    Patch& p = patches_[slot];
    if (!p.active) return;
    if (restore)
    {
        std::vector<uint32_t> back;
        for (uint32_t t : p.originals)
        {
            auto it = saved_.find(t);
            if (it == saved_.end() || it->second.slot != slot) continue;
            indices[t * 3] = it->second.a;
            indices[t * 3 + 1] = it->second.b;
            indices[t * 3 + 2] = it->second.c;
            saved_.erase(it);
            back.push_back(t);
            ++counters_.restoredTriangles;
        }
        std::sort(back.begin(), back.end());
        for (size_t i = 0; i < back.size();)
        {
            size_t j = i + 1;
            while (j < back.size() && back[j] == back[j - 1] + 1) ++j;
            Edit(back[i] * 3, uint32_t(j - i) * 3, true);
            i = j;
        }
    }
    p.active = false;
    p.freeSince = update_;
    p.originals.clear();
    p.pendingHide.clear();
    p.dents.clear();
    ++p.version;
}

void EnvironmentDamage::HidePending(uint32_t slot, std::vector<uint32_t>& indices, bool all)
{
    (void)all;
    Patch& p = patches_[slot];
    std::vector<uint32_t>& list = p.pendingHide;
    std::sort(list.begin(), list.end());
    for (uint32_t t : list)
    {
        if (saved_.count(t)) continue;
        Saved s;
        s.a = indices[t * 3];
        s.b = indices[t * 3 + 1];
        s.c = indices[t * 3 + 2];
        s.slot = slot;
        saved_[t] = s;
        indices[t * 3] = indices[t * 3 + 1] = indices[t * 3 + 2] = hiddenVertex_;
        ++counters_.hiddenTriangles;
    }
    for (size_t i = 0; i < list.size();)
    {
        size_t j = i + 1;
        while (j < list.size() && list[j] == list[j - 1] + 1) ++j;
        Edit(list[i] * 3, uint32_t(j - i) * 3, true);
        i = j;
    }
    list.clear();
}

void EnvironmentDamage::OnImpact(uint32_t car, const ContactEvent& e, const WallHit& w, const CarInfo* info, double time,
                                 std::vector<Vertex>& vertices, std::vector<uint32_t>& indices)
{
    const float severity = std::max(e.relSpeed, std::fabs(e.impulse));
    counters_.maxSeverity = std::max(counters_.maxSeverity, severity);
    const XMFLOAT3 n = Normalize(XMFLOAT3(e.normal.x, 0.0f, e.normal.z), XMFLOAT3(1, 0, 0));

    // One crash is reported over several steps: the strongest of them counts.
    for (Impact& im : recent_)
    {
        if (im.car != car || time - im.time > kMergeTime || Length(Sub(im.pos, w.pos)) > kMergeDistance) continue;
        ++counters_.merged;
        im.time = time;
        if (severity > im.severity + 1.0f && im.patch != kNone && patches_[im.patch].active &&
            im.dent < patches_[im.patch].dents.size())
        {
            Patch& p = patches_[im.patch];
            Dent& d = p.dents[im.dent];
            Region again;
            again.kind = d.kind;
            again.groundY = d.groundY;
            again.topY = d.topY;
            again.baseY = d.baseY;
            const Dent stronger = MakeDent(again, d.centre, d.normal, info, severity, d.t0);
            if (stronger.depth > d.depth && stronger.radius <= d.radius + 1e-3f)
            {
                d.depth = stronger.depth;
                d.broken = stronger.broken;
                d.severity = severity;
                p.growing = true;
                counters_.maxDepth = std::max(counters_.maxDepth, d.kind == kRail || d.kind == kConcrete ? d.depth : 0.0f);
                if (d.kind == kFence || d.kind == kPost) counters_.maxLean = std::max(counters_.maxLean, d.depth);
            }
        }
        im.severity = std::max(im.severity, severity);
        return;
    }
    Impact im;
    im.car = car;
    im.pos = w.pos;
    im.time = time;
    im.severity = severity;
    ++counters_.impacts;
    const Region r = Classify(w.pos, n);
    ImpactMark(car, w, n, r, severity, info, time);
    if (severity < kDeformSeverity || !HasPool())
    {
        recent_.push_back(im);
        return;
    }
    Dent d = MakeDent(r, w.pos, n, info, severity, float(time));

    // Patches this one touches are rebuilt together with it (one field, no seams).
    std::vector<uint32_t> merge;
    std::vector<Dent> dents = {d};
    std::vector<uint32_t> inherited;
    for (int round = 0; round < 3; ++round)
    {
        XMFLOAT3 c;
        float radius, yLo, yHi;
        RegionOf(dents, c, radius, yLo, yHi);
        bool grew = false;
        for (uint32_t s = 0; s < kPatchSlots; ++s)
        {
            const Patch& p = patches_[s];
            if (!p.active || std::find(merge.begin(), merge.end(), s) != merge.end()) continue;
            bool touch = HorizontalDistance(c, p.centre) < radius + p.radius + 0.1f && yLo < p.yHi && p.yLo < yHi;
            if (!touch)
            {
                // A large triangle owned by that patch reaching into this region.
                std::vector<uint32_t> tris;
                Gather(c, radius, yLo, yHi, tris);
                for (uint32_t t : tris)
                {
                    auto it = saved_.find(t);
                    if ((it != saved_.end() && it->second.slot == s) ||
                        std::find(p.pendingHide.begin(), p.pendingHide.end(), t) != p.pendingHide.end())
                    {
                        touch = true;
                        break;
                    }
                }
            }
            if (!touch) continue;
            merge.push_back(s);
            for (const Dent& od : p.dents) dents.push_back(od);
            inherited.insert(inherited.end(), p.originals.begin(), p.originals.end());
            grew = true;
        }
        if (!grew) break;
    }
    if (dents.size() > kMaxDents)
    {
        // The new dent and the strongest older ones.
        std::sort(dents.begin() + 1, dents.end(), [](const Dent& a, const Dent& b) { return a.severity > b.severity; });
        dents.resize(kMaxDents);
    }
    const uint32_t slot = AllocateSlot();
    if (slot == kNone)
    {
        ++counters_.patchSkipped;
        recent_.push_back(im);
        return;
    }
    if (!BuildPatch(slot, dents, inherited, time, vertices, indices))
    {
        recent_.push_back(im);
        return;
    }
    for (uint32_t s : merge) Retire(s, indices, false); // originals passed on to the new patch
    for (auto& kv : patchByCar_)
        if (std::find(merge.begin(), merge.end(), kv.second.first) != merge.end()) kv.second.first = slot;
    patchByCar_[car] = {slot, update_};
    if (!merge.empty()) ++counters_.patchMerges;
    ++counters_.patchKind[d.kind];
    counters_.maxDepth = std::max(counters_.maxDepth, d.kind == kRail || d.kind == kConcrete ? d.depth : 0.0f);
    if (d.kind == kFence || d.kind == kPost) counters_.maxLean = std::max(counters_.maxLean, d.depth);
    im.patch = slot;
    im.dent = 0;
    recent_.push_back(im);
    if (d.kind == kConcrete)
    {
        const uint32_t count = uint32_t(Clamp((severity - 6.0f) / 3.0f, 2.0f, 9.0f));
        SpawnChunks(d, count, info ? info->vel : XMFLOAT3(0, 0, 0), PackRgb(r.albedo, 1.0f), eventCounter_++);
    }
    if (settings.verbose)
        LogInfo("Environment damage: car %u hit a %s at %.1f m/s at (%.1f %.1f %.1f): patch %u, %u triangles, %s %.2f%s%s",
                car, KindName(int(d.kind)), severity, w.pos.x, w.pos.y, w.pos.z, slot, patches_[slot].triangles,
                d.kind == kFence || d.kind == kPost ? "lean" : "depth", d.depth,
                d.kind == kFence || d.kind == kPost ? " rad" : " m", merge.empty() ? "" : " (merged)");

    // Keep two slots free: the oldest patch makes room (its wall comes back as it was).
    while (FreeSlots() < 2)
    {
        uint32_t oldest = kNone;
        for (uint32_t s = 0; s < kPatchSlots; ++s)
            if (patches_[s].active && s != slot && (oldest == kNone || patches_[s].created < patches_[oldest].created))
                oldest = s;
        if (oldest == kNone) break;
        Retire(oldest, indices, true);
        ++counters_.patchReuses;
    }
}

EnvironmentDamage::Dent EnvironmentDamage::MakeDent(const Region& r, const XMFLOAT3& centre, const XMFLOAT3& n,
                                                     const CarInfo* info, float severity, float t0) const
{
    Dent d;
    d.centre = centre;
    d.normal = n;
    XMFLOAT3 along = Normalize(Cross(XMFLOAT3(0, 1, 0), n), XMFLOAT3(1, 0, 0));
    float tangential = 0.0f;
    if (info)
    {
        if (Dot(along, info->vel) < 0.0f) along = Mul(along, -1.0f);
        tangential = std::fabs(Dot(along, info->vel));
    }
    d.along = along;
    d.groundY = r.groundY;
    d.topY = std::max(r.topY, r.groundY + 0.4f);
    d.baseY = r.baseY;
    d.t0 = t0;
    d.severity = severity;
    d.kind = r.kind;
    const float x = severity - 6.0f;
    switch (r.kind)
    {
    case kRail:
        d.depth = Clamp(0.011f * x, 0.04f, 0.38f);
        d.radius = Clamp(0.9f + 0.03f * severity, 1.0f, 2.2f);
        d.drag = 0.35f * tangential / (tangential + severity + 1.0f);
        break;
    case kConcrete:
        d.depth = Clamp(0.0035f * x, 0.025f, 0.11f);
        d.radius = Clamp(0.22f + 0.012f * severity, 0.28f, 0.65f);
        break;
    case kFence:
        d.broken = severity >= 24.0f;
        d.depth = d.broken ? 1.42f : Clamp(0.03f * x, 0.15f, 1.2f);
        d.radius = Clamp(1.1f + 0.04f * severity, 1.3f, 2.8f);
        break;
    default: // post
        d.broken = severity >= 20.0f;
        d.depth = d.broken ? 1.45f : Clamp(0.045f * x, 0.15f, 1.3f);
        d.radius = 0.9f;
        break;
    }
    return d;
}

void EnvironmentDamage::RegionOf(const std::vector<Dent>& dents, XMFLOAT3& centre, float& radius, float& yLo, float& yHi)
{
    centre = dents[0].centre;
    radius = 0.0f;
    yLo = 1e30f;
    yHi = -1e30f;
    for (const Dent& d : dents)
    {
        radius = std::max(radius, HorizontalDistance(centre, d.centre) + d.radius + 0.05f);
        switch (d.kind)
        {
        case kRail:
            yLo = std::min(yLo, d.groundY - 0.4f);
            yHi = std::max(yHi, d.topY + 1.2f);
            break;
        case kConcrete:
            yLo = std::min(yLo, d.centre.y - d.radius - 0.1f);
            yHi = std::max(yHi, d.centre.y + d.radius + 0.1f);
            break;
        default:
            yLo = std::min(yLo, d.groundY - 0.4f);
            yHi = std::max(yHi, d.topY + 2.0f);
            break;
        }
    }
}

// Displacement of a rest position by the patch's dents at this time (a function of the position
// only: coincident vertices of different polygons stay together, the patch stays watertight and
// meets the untouched track where the field is zero).
XMFLOAT3 EnvironmentDamage::Displacement(const Patch& p, const XMFLOAT3& rest, double time, float* weight) const
{
    XMFLOAT3 D(0, 0, 0);
    float wmax = 0.0f;
    for (const Dent& d : p.dents)
    {
        const float rh = HorizontalDistance(rest, d.centre);
        if (rh >= d.radius) continue;
        const float w = Bump(rh / d.radius);
        switch (d.kind)
        {
        case kRail:
        {
            const float g = Smooth01(float(time - d.t0) / kGrowTime);
            const float wv = SmoothStep(d.groundY + 0.25f, d.groundY + 0.45f, rest.y) *
                             (1.0f - SmoothStep(d.topY + 0.25f, d.topY + 0.9f, rest.y));
            const float noise = 0.82f + 0.36f * ValueNoise(Mul(rest, 2.7f), 11);
            // The barrier itself, not what stands further behind it.
            const float wd = 1.0f - SmoothStep(0.45f, 0.95f, Dot(Sub(d.centre, rest), d.normal));
            const float a = d.depth * g * w * wv * wd * noise;
            D = Add(D, Add(Mul(d.normal, -a), Add(Mul(d.along, a * d.drag), XMFLOAT3(0, -0.12f * a, 0))));
            wmax = std::max(wmax, w * wv * wd);
            break;
        }
        case kConcrete:
        {
            const float g = Smooth01(float(time - d.t0) / (kGrowTime * 0.5f));
            const float r3 = Length(Sub(rest, d.centre));
            const float crater = Bump(r3 / d.radius) * SmoothStep(d.groundY + 0.25f, d.groundY + 0.4f, rest.y);
            const float jag = 0.55f + 0.9f * ValueNoise(Mul(rest, 11.0f), 29);
            D = Add(D, Mul(d.normal, -d.depth * g * crater * jag));
            wmax = std::max(wmax, crater);
            break;
        }
        default: // lean / break about a horizontal axis at the foot, away from the road
        {
            const float g = Smooth01(float(time - d.t0) / kFallTime);
            // The fence or post itself leans (its foot, and what stands behind it, stay).
            const float hinge = std::max(d.groundY + 0.25f, d.baseY) + (d.broken ? 0.05f : 0.0f);
            if (rest.y <= hinge) break;
            const float wd = 1.0f - SmoothStep(0.45f, 0.9f, Dot(Sub(d.centre, rest), d.normal));
            const float wv = 1.0f - SmoothStep(d.topY + 0.6f, d.topY + 1.6f, rest.y);
            const float ramp = d.broken ? SmoothStep(hinge, hinge + 0.06f, rest.y) : std::min(1.0f, (rest.y - hinge) / 0.35f);
            const float angle = d.depth * g * w * ramp * wd * wv;
            if (angle <= 1e-5f) break;
            const XMFLOAT3 axis = Normalize(Cross(d.normal, XMFLOAT3(0, 1, 0)), XMFLOAT3(1, 0, 0));
            const XMFLOAT3 pivot = Add(XMFLOAT3(d.centre.x, hinge, d.centre.z), Mul(axis, Dot(Sub(rest, d.centre), axis)));
            const XMFLOAT3 v = Sub(rest, pivot);
            D = Add(D, Sub(Rotate(v, axis, angle), v));
            wmax = std::max(wmax, w * ramp * wd * wv);
            break;
        }
        }
    }
    if (weight) *weight = wmax;
    return D;
}

// How strongly an edge lies in the dents' reach (0..1): its split length.
float EnvironmentDamage::Influence(const Patch& p, const XMFLOAT3& a0, const XMFLOAT3& b0) const
{
    // Canonical order: the same edge gives the same answer from either triangle.
    const bool swap = a0.x > b0.x || (a0.x == b0.x && (a0.y > b0.y || (a0.y == b0.y && a0.z > b0.z)));
    const XMFLOAT3& a = swap ? b0 : a0;
    const XMFLOAT3& b = swap ? a0 : b0;
    float best = 0.0f;
    for (const Dent& d : p.dents)
    {
        const float rh = SegmentDistance2D(d.centre.x, d.centre.z, a, b) / d.radius;
        const float wh = Clamp((1.4f - rh) / 0.4f, 0.0f, 1.0f);
        if (wh <= 0.0f) continue;
        const float y0 = std::min(a.y, b.y), y1 = std::max(a.y, b.y);
        float wv = 1.0f;
        switch (d.kind)
        {
        case kRail:
        {
            const float b0y = d.groundY + 0.05f, b1y = d.topY + 0.9f;
            const float gap = y1 < b0y ? b0y - y1 : (y0 > b1y ? y0 - b1y : 0.0f);
            wv = Clamp(1.0f - gap / 0.4f, 0.0f, 1.0f);
            break;
        }
        case kConcrete:
        {
            const float gap = d.centre.y < y0 ? y0 - d.centre.y : (d.centre.y > y1 ? d.centre.y - y1 : 0.0f);
            wv = Clamp(1.0f - (gap - d.radius) / (0.4f * d.radius), 0.0f, 1.0f);
            break;
        }
        default:
        {
            // Rigid above the bend: fine only around the foot and across the reach.
            const float hinge = std::max(d.groundY + 0.25f, d.baseY);
            const float gap = y1 < hinge ? hinge - y1 : (y0 > hinge + 0.4f ? y0 - hinge - 0.4f : 0.0f);
            wv = gap <= 0.0f ? 1.0f : 0.45f;
            break;
        }
        }
        best = std::max(best, wh * wv);
    }
    return best;
}

bool EnvironmentDamage::BuildPatch(uint32_t slot, std::vector<Dent> dents, std::vector<uint32_t> inherited, double time,
                                   std::vector<Vertex>& vertices, std::vector<uint32_t>& indices)
{
    (void)indices; // the originals are hidden later (HidePending)
    LARGE_INTEGER q0, q1, f;
    QueryPerformanceCounter(&q0);
    Patch np;
    np.kind = dents[0].kind;
    np.dents = std::move(dents);
    RegionOf(np.dents, np.centre, np.radius, np.yLo, np.yHi);

    // Original triangles of the region (and those of merged patches), the road at the walls'
    // foot left out.
    std::vector<uint32_t> tris;
    Gather(np.centre, np.radius, np.yLo, np.yHi, tris);
    tris.insert(tris.end(), inherited.begin(), inherited.end());
    std::sort(tris.begin(), tris.end());
    tris.erase(std::unique(tris.begin(), tris.end()), tris.end());
    float groundY = 1e30f;
    for (const Dent& d : np.dents) groundY = std::min(groundY, d.groundY);
    std::vector<uint32_t> keep;
    const std::vector<Vertex>& V = vertices;
    for (uint32_t t : tris)
    {
        uint32_t a, b, c;
        OriginalTri(t, a, b, c);
        const XMFLOAT3 &p0 = V[a].pos, &p1 = V[b].pos, &p2 = V[c].pos;
        const XMFLOAT3 cr = Cross(Sub(p1, p0), Sub(p2, p0));
        const float l = Length(cr);
        if (l < 1e-7f) continue;
        const bool inheritedTri = std::binary_search(inherited.begin(), inherited.end(), t) ||
                                  std::find(inherited.begin(), inherited.end(), t) != inherited.end();
        // The ground at the walls' foot (all of the face below where the field starts).
        const float ny = std::fabs(cr.y) / l;
        const float topY = std::max({p0.y, p1.y, p2.y});
        if (!inheritedTri && ny > 0.8f && topY < groundY + 0.25f) continue;
        // Owned by another patch that is not part of this one: leave it (Gather sees the
        // originals, but that patch draws them).
        auto it = saved_.find(t);
        if (!inheritedTri && it != saved_.end()) continue;
        keep.push_back(t);
    }
    if (keep.empty())
    {
        ++counters_.patchSkipped;
        return false;
    }

    // Seams with the rest of the track: a triangle left out that shares an edge (by position) with
    // the copy where the field moves it would open a crack there; such neighbours join the copy
    // (a few rounds), and what still moves is counted (should be none).
    {
        auto edgeKey = [](const XMFLOAT3& a, const XMFLOAT3& b) {
            const uint64_t ka = QuantKey(a), kb = QuantKey(b);
            return ka < kb ? ka * 0x9E3779B97F4A7C15ull ^ kb : kb * 0x9E3779B97F4A7C15ull ^ ka;
        };
        const double never = time + 1e6; // fully grown
        std::vector<uint32_t> around;
        for (int round = 0; round < 4; ++round)
        {
            std::unordered_map<uint64_t, uint8_t> edges;
            for (uint32_t t : keep)
            {
                uint32_t i[3];
                OriginalTri(t, i[0], i[1], i[2]);
                for (int k = 0; k < 3; ++k) edges[edgeKey(V[i[k]].pos, V[i[(k + 1) % 3]].pos)] = 1;
            }
            Gather(np.centre, np.radius + 1.0f, np.yLo - 1.0f, np.yHi + 1.0f, around);
            uint32_t added = 0, moving = 0;
            float worst = 0.0f;
            for (uint32_t t : around)
            {
                if (std::binary_search(keep.begin(), keep.end(), t)) continue;
                auto it = saved_.find(t);
                if (it != saved_.end()) continue; // another patch's
                uint32_t i[3];
                OriginalTri(t, i[0], i[1], i[2]);
                for (int k = 0; k < 3; ++k)
                {
                    const XMFLOAT3& a = V[i[k]].pos;
                    const XMFLOAT3& b = V[i[(k + 1) % 3]].pos;
                    if (!edges.count(edgeKey(a, b))) continue;
                    if (round == 0) ++counters_.seamEdges;
                    const float d = std::max(Length(Displacement(np, a, never, nullptr)), Length(Displacement(np, b, never, nullptr)));
                    if (d <= 5e-4f) continue;
                    worst = std::max(worst, d);
                    ++moving;
                    if (round < 3)
                    {
                        keep.push_back(t);
                        ++added;
                    }
                    break;
                }
            }
            std::sort(keep.begin(), keep.end());
            keep.erase(std::unique(keep.begin(), keep.end()), keep.end());
            counters_.seamTriangles += added;
            if (round == 3 || added == 0)
            {
                counters_.seamsLeft += round == 3 ? moving : 0;
                if (round == 3) counters_.maxSeamGap = std::max(counters_.maxSeamGap, worst);
                break;
            }
        }
    }

    // Conforming subdivision: an edge is split iff it is longer than the limit of its position
    // (fine within the dents' reach, coarse far away); the decision and the midpoint depend on the
    // edge alone, so polygons meeting at an edge (each with its own vertices) split it alike.
    float lmin = np.kind == kConcrete ? 0.07f : (np.kind == kRail ? 0.14f : (np.kind == kFence ? 0.2f : 0.12f));
    std::vector<Vertex>& sv = scratchV_;
    std::vector<uint32_t>& out = scratchI_;
    bool ok = false;
    for (int attempt = 0; attempt < 5 && !ok; ++attempt, lmin *= 1.45f)
    {
        sv.clear();
        out.clear();
        std::unordered_map<uint32_t, uint32_t> local;
        std::unordered_map<uint64_t, uint32_t> mids;
        auto vertexOf = [&](uint32_t original) {
            auto it = local.find(original);
            if (it != local.end()) return it->second;
            const uint32_t id = uint32_t(sv.size());
            sv.push_back(V[original]);
            local.emplace(original, id);
            return id;
        };
        auto mid = [&](uint32_t a, uint32_t b) {
            const uint64_t key = a < b ? (uint64_t(a) << 32 | b) : (uint64_t(b) << 32 | a);
            auto it = mids.find(key);
            if (it != mids.end()) return it->second;
            const Vertex va = sv[a], vb = sv[b];
            Vertex m = va;
            m.pos = XMFLOAT3((va.pos.x + vb.pos.x) * 0.5f, (va.pos.y + vb.pos.y) * 0.5f, (va.pos.z + vb.pos.z) * 0.5f);
            m.normal = Normalize(Add(va.normal, vb.normal), va.normal);
            m.uv = XMFLOAT2((va.uv.x + vb.uv.x) * 0.5f, (va.uv.y + vb.uv.y) * 0.5f);
            uint32_t color = 0;
            for (int s = 0; s < 32; s += 8) color |= ((((va.color >> s) & 0xFFu) + ((vb.color >> s) & 0xFFu) + 1u) / 2u) << s;
            m.color = color;
            const uint32_t id = uint32_t(sv.size());
            sv.push_back(m);
            mids.emplace(key, id);
            return id;
        };
        auto longEdge = [&](uint32_t a, uint32_t b) {
            const XMFLOAT3 d = Sub(sv[a].pos, sv[b].pos);
            const float inf = Influence(np, sv[a].pos, sv[b].pos);
            const float limit = lmin + 6.0f * (1.0f - inf) * (1.0f - inf);
            return Dot(d, d) > limit * limit;
        };
        bool overflow = false;
        std::function<void(uint32_t, uint32_t, uint32_t, int)> split = [&](uint32_t a, uint32_t b, uint32_t c, int depth) {
            if (overflow) return;
            const bool ab = longEdge(a, b), bc = longEdge(b, c), ca = longEdge(c, a);
            const int nl = int(ab) + int(bc) + int(ca);
            if (nl == 0 || depth > 16)
            {
                out.insert(out.end(), {a, b, c});
                if (out.size() / 3 > kPatchTriangles) overflow = true;
                return;
            }
            if (nl == 3)
            {
                const uint32_t m1 = mid(a, b), m2 = mid(b, c), m3 = mid(c, a);
                split(a, m1, m3, depth + 1);
                split(m1, b, m2, depth + 1);
                split(m3, m2, c, depth + 1);
                split(m1, m2, m3, depth + 1);
                return;
            }
            if (nl == 1)
            {
                if (bc) { const uint32_t t = a; a = b; b = c; c = t; }
                else if (ca) { const uint32_t t = c; c = b; b = a; a = t; }
                const uint32_t m = mid(a, b);
                split(a, m, c, depth + 1);
                split(m, b, c, depth + 1);
                return;
            }
            if (!ab) { const uint32_t t = a; a = b; b = c; c = t; }
            else if (!bc) { const uint32_t t = c; c = b; b = a; a = t; }
            const uint32_t m1 = mid(a, b), m2 = mid(b, c);
            split(m1, b, m2, depth + 1);
            const XMFLOAT3 d1 = Sub(sv[a].pos, sv[m2].pos), d2 = Sub(sv[m1].pos, sv[c].pos);
            if (Dot(d1, d1) <= Dot(d2, d2))
            {
                split(a, m1, m2, depth + 1);
                split(a, m2, c, depth + 1);
            }
            else
            {
                split(a, m1, c, depth + 1);
                split(m1, m2, c, depth + 1);
            }
        };
        for (uint32_t t : keep)
        {
            uint32_t a, b, c;
            OriginalTri(t, a, b, c);
            split(vertexOf(a), vertexOf(b), vertexOf(c), 0);
            if (overflow) break;
        }
        ok = !overflow;
        if (!ok) ++counters_.patchBudget;
    }
    if (!ok)
    {
        ++counters_.patchSkipped;
        return false;
    }

    // Into the slot: rest attributes in the scene's pool (static buffers), positions and normals
    // in the records.
    Patch& p = patches_[slot];
    const uint64_t version = p.version + 1;
    p = std::move(np);
    p.version = version;
    p.active = true;
    p.created = time;
    p.createdUpdate = update_;
    p.hideAt = update_ + kHideDelay;
    p.triangles = uint32_t(out.size() / 3);
    const uint32_t vcount = p.triangles * 3;
    p.rest.resize(vcount);
    p.restNormal.resize(vcount);
    p.faceRest.resize(p.triangles);
    const uint32_t first = PatchFirstVertex(slot);
    for (uint32_t i = 0; i < vcount; ++i)
    {
        const Vertex& v = sv[out[i]];
        vertices[first + i] = v;
        p.rest[i] = v.pos;
        p.restNormal[i] = v.normal;
    }
    Edit(first, vcount, false);
    for (uint32_t k = 0; k < p.triangles; ++k)
        p.faceRest[k] = Normalize(Cross(Sub(p.rest[k * 3 + 1], p.rest[k * 3]), Sub(p.rest[k * 3 + 2], p.rest[k * 3])), p.restNormal[k * 3]);
    // Welded positions and the triangles around each (smooth normals across the polygons).
    std::unordered_map<uint64_t, uint32_t> weldIds;
    p.weld.resize(vcount);
    for (uint32_t i = 0; i < vcount; ++i)
    {
        const uint64_t key = QuantKey(p.rest[i]);
        auto it = weldIds.find(key);
        if (it == weldIds.end()) it = weldIds.emplace(key, uint32_t(weldIds.size())).first;
        p.weld[i] = it->second;
    }
    const uint32_t welded = uint32_t(weldIds.size());
    p.weldStart.assign(welded + 1, 0);
    for (uint32_t i = 0; i < vcount; ++i) ++p.weldStart[p.weld[i] + 1];
    for (uint32_t w = 0; w < welded; ++w) p.weldStart[w + 1] += p.weldStart[w];
    p.weldTris.resize(vcount);
    std::vector<uint32_t> fill(p.weldStart.begin(), p.weldStart.end() - 1);
    for (uint32_t i = 0; i < vcount; ++i) p.weldTris[fill[p.weld[i]]++] = i / 3;

    // Originals: those of merged patches stay hidden (now this patch's); the new ones disappear
    // once this patch has been drawn for a few frames.
    p.originals = keep;
    p.pendingHide.clear();
    for (uint32_t t : keep)
    {
        auto it = saved_.find(t);
        if (it != saved_.end()) it->second.slot = slot;
        else p.pendingHide.push_back(t);
    }
    counters_.copiedTriangles += keep.size();
    ++counters_.patches;
    counters_.maxPatchTriangles = std::max(counters_.maxPatchTriangles, p.triangles);
    RebuildRecords(slot, time, true);
    QueryPerformanceCounter(&q1);
    QueryPerformanceFrequency(&f);
    const double ms = double(q1.QuadPart - q0.QuadPart) * 1000.0 / double(f.QuadPart);
    counters_.patchBuildMs += ms;
    counters_.maxPatchBuildMs = std::max(counters_.maxPatchBuildMs, ms);
    return true;
}

void EnvironmentDamage::RebuildRecords(uint32_t slot, double time, bool first)
{
    LARGE_INTEGER q0, q1, f;
    QueryPerformanceCounter(&q0);
    Patch& p = patches_[slot];
    const uint32_t base = slot * kPatchVertices;
    const uint32_t vcount = p.triangles * 3;
    bool growing = false;
    for (const Dent& d : p.dents)
        growing |= time - d.t0 < (d.kind == kFence || d.kind == kPost ? kFallTime : kGrowTime) + 1e-3;
    std::vector<XMFLOAT3>& pos = scratchPos_;
    std::vector<float>& weight = scratchWeight_;
    pos.resize(vcount);
    weight.resize(vcount);
    float maxDisp = 0.0f;
    for (uint32_t i = 0; i < vcount; ++i)
    {
        const XMFLOAT3 D = Displacement(p, p.rest[i], time, &weight[i]);
        pos[i] = Add(p.rest[i], D);
        maxDisp = std::max(maxDisp, Length(D));
    }
    std::vector<XMFLOAT3>& face = scratchFace_;
    face.resize(p.triangles);
    for (uint32_t k = 0; k < p.triangles; ++k)
        face[k] = Normalize(Cross(Sub(pos[k * 3 + 1], pos[k * 3]), Sub(pos[k * 3 + 2], pos[k * 3])), p.faceRest[k]);
    float strongest = 0.0f;
    for (const Dent& d : p.dents) strongest = std::max(strongest, d.severity);
    // Normals change only around moved faces.
    std::vector<uint8_t>& faceMoved = scratchMoved_;
    faceMoved.assign(p.triangles, 0);
    for (uint32_t k = 0; k < p.triangles; ++k)
        for (int j = 0; j < 3; ++j)
            if (pos[k * 3 + j].x != p.rest[k * 3 + j].x || pos[k * 3 + j].y != p.rest[k * 3 + j].y ||
                pos[k * 3 + j].z != p.rest[k * 3 + j].z)
                faceMoved[k] = 1;
    for (uint32_t i = 0; i < vcount; ++i)
    {
        const uint32_t own = i / 3;
        XMFLOAT3 delta(0, 0, 0);
        float count = 0.0f;
        const uint32_t w = p.weld[i];
        bool touched = false;
        for (uint32_t j = p.weldStart[w]; j < p.weldStart[w + 1] && !touched; ++j) touched = faceMoved[p.weldTris[j]] != 0;
        for (uint32_t j = touched ? p.weldStart[w] : p.weldStart[w + 1]; j < p.weldStart[w + 1]; ++j)
        {
            const uint32_t t = p.weldTris[j];
            if (Dot(p.faceRest[t], p.faceRest[own]) < 0.8f) continue;
            delta = Add(delta, Sub(face[t], p.faceRest[t]));
            count += 1.0f;
        }
        DeformVertex& r = records_[base + i];
        const XMFLOAT3 prev = first ? pos[i] : r.pos;
        r.prevPos = prev;
        r.pos = pos[i];
        r.normal = count > 0.0f ? Normalize(Add(p.restNormal[i], Mul(delta, 1.0f / count)), p.restNormal[i]) : p.restNormal[i];
        // Bare metal where a rail took a hard hit; fresh, lighter concrete in a chip.
        float scuff = 0.0f;
        if (p.kind == kRail && strongest > 14.0f) scuff = 0.85f * weight[i] * Clamp((strongest - 14.0f) / 12.0f, 0.2f, 1.0f);
        else if (p.kind == kConcrete) scuff = 0.75f * weight[i];
        r.damage = PackDamage(scuff, 0u);
    }
    if (first)
        for (uint32_t i = vcount; i < kPatchVertices; ++i)
        {
            DeformVertex& r = records_[base + i];
            r.pos = r.prevPos = p.centre;
            r.normal = XMFLOAT3(0, 1, 0);
            r.damage = PackDamage(0.0f, kHiddenFlag);
        }
    p.maxDisp = maxDisp;
    p.settle = p.growing && !growing; // one more rebuild: prevPos = pos (no motion once settled)
    if (!p.growing && !growing && !first) p.settle = false;
    p.growing = growing;
    ++p.version;
    ++counters_.rebuilds;
    QueryPerformanceCounter(&q1);
    QueryPerformanceFrequency(&f);
    counters_.rebuildMs += double(q1.QuadPart - q0.QuadPart) * 1000.0 / double(f.QuadPart);
}

// =============================================================================================
// Debris chunks
// =============================================================================================

void EnvironmentDamage::SpawnChunks(const Dent& d, uint32_t count, const XMFLOAT3& carVel, uint32_t color, uint32_t seed)
{
    const XMFLOAT3 tangential = Sub(carVel, Mul(d.normal, Dot(carVel, d.normal)));
    for (uint32_t k = 0; k < count; ++k)
    {
        Debris* slot = nullptr;
        for (Debris& x : debris_)
            if (!x.active)
            {
                slot = &x;
                break;
            }
        if (!slot)
        {
            slot = &debris_[0];
            for (Debris& x : debris_)
                if (x.age > slot->age) slot = &x;
        }
        Debris& c = *slot;
        c = Debris{};
        c.active = true;
        const uint32_t h = seed * 31u + k;
        c.variant = h % kChunkVariants;
        c.scale = 0.6f + 0.9f * Hash01(h, 1);
        const XMFLOAT3 side = d.along;
        c.pos = Add(Add(d.centre, Mul(d.normal, 0.06f + 0.05f * Hash01(h, 2))),
                    Add(Mul(side, (Hash01(h, 3) - 0.5f) * 0.5f), XMFLOAT3(0, (Hash01(h, 4) - 0.5f) * 0.35f, 0)));
        c.vel = Add(Add(Mul(d.normal, 1.5f + 3.0f * Hash01(h, 5)), XMFLOAT3(0, 1.0f + 2.5f * Hash01(h, 6), 0)),
                    Add(Mul(tangential, 0.25f), Mul(side, (Hash01(h, 7) - 0.5f) * 2.0f)));
        c.spin = Mul(Normalize(XMFLOAT3(Hash01(h, 8) - 0.5f, Hash01(h, 9) - 0.5f, Hash01(h, 10) - 0.5f)), 6.0f + 8.0f * Hash01(h, 11));
        c.life = 28.0f + 4.0f * Hash01(h, 12);
        const XMFLOAT3 col = UnpackRgb(color);
        const float j = 0.85f + 0.2f * Hash01(h, 13);
        c.color = PackRgb(XMFLOAT3(col.x * j, col.y * j, col.z * j), 1.0f);
        XMStoreFloat4x4(&c.world, XMMatrixScaling(c.scale, c.scale, c.scale) * XMMatrixTranslation(c.pos.x, c.pos.y, c.pos.z));
        c.prevWorld = c.world;
        ++counters_.debris;
    }
}

void EnvironmentDamage::StepDebris(float dt)
{
    for (Debris& d : debris_)
    {
        if (!d.active) continue;
        float remaining = dt;
        XMVECTOR rot = XMLoadFloat4(&d.rot);
        const float r = chunkRadius_[d.variant] * d.scale * 0.6f;
        while (remaining > 1e-6f && !d.resting)
        {
            const float h = std::min(remaining, 1.0f / 120.0f);
            remaining -= h;
            d.vel.y -= kGravity * h;
            d.pos = Add(d.pos, Mul(d.vel, h));
            const float w = Length(d.spin);
            if (w > 1e-5f) rot = XMQuaternionNormalize(XMQuaternionMultiply(rot, XMQuaternionRotationAxis(XMLoadFloat3(&d.spin), w * h)));
            const float g = GroundHeight(d.pos.x, d.pos.z, d.pos.y + 0.3f, -1e9f);
            if (g > -1e8f && d.pos.y - r < g)
            {
                d.pos.y = g + r;
                if (d.vel.y < 0.0f)
                {
                    const float impact = -d.vel.y;
                    d.vel.y = impact > 1.0f ? impact * 0.3f : 0.0f;
                    d.vel.x *= 0.6f;
                    d.vel.z *= 0.6f;
                    d.spin = Mul(d.spin, 0.5f);
                }
                const float fr = std::exp(-4.0f * h);
                d.vel.x *= fr;
                d.vel.z *= fr;
                d.spin = Mul(d.spin, std::exp(-5.0f * h));
                if (Length(d.vel) < 0.12f && Length(d.spin) < 0.6f) d.resting = true;
            }
            if (g <= -1e8f && d.pos.y < -500.0f) d.age = d.life; // fell off the world
        }
        XMStoreFloat4(&d.rot, rot);
        d.age += dt;
        if (d.age >= d.life)
        {
            d.active = false;
            continue;
        }
        const float s = d.scale * std::min(1.0f, d.life - d.age);
        if (!d.fresh) d.prevWorld = d.world;
        XMStoreFloat4x4(&d.world, XMMatrixScaling(s, s, s) * XMMatrixRotationQuaternion(rot) * XMMatrixTranslation(d.pos.x, d.pos.y, d.pos.z));
        if (d.fresh) d.prevWorld = d.world;
        d.fresh = false;
    }
}

uint32_t EnvironmentDamage::DebrisActive() const
{
    uint32_t n = 0;
    for (const Debris& d : debris_) n += d.active ? 1u : 0u;
    return n;
}

void EnvironmentDamage::FillDraws(DrawItem* patchDraws, DrawItem* debrisDraws, uint32_t deformBase) const
{
    for (uint32_t s = 0; s < kPatchSlots && patchDraws; ++s)
    {
        DrawItem& item = patchDraws[s];
        item.mesh = PatchMesh(s);
        if (!patches_[s].active) item.mesh.indexCount = 0;
        XMStoreFloat4x4(&item.world, XMMatrixIdentity());
        item.prevWorld = item.world;
        item.deform = deformBase + s;
        item.tint = XMFLOAT4(1, 1, 1, 1);
    }
    for (uint32_t k = 0; k < kDebrisSlots && debrisDraws; ++k)
    {
        const Debris& d = debris_[k];
        DrawItem& item = debrisDraws[k];
        item.deform = 0xFFFFFFFFu;
        if (!d.active)
        {
            item.mesh = chunkMesh_[0];
            item.mesh.indexCount = 0;
            continue;
        }
        item.mesh = chunkMesh_[d.variant];
        item.world = d.world;
        item.prevWorld = d.prevWorld;
        const XMFLOAT3 c = UnpackRgb(d.color);
        item.tint = XMFLOAT4(c.x, c.y, c.z, 1.0f);
    }
}

// =============================================================================================
// Tyres, trample map, mud
// =============================================================================================

uint32_t* EnvironmentDamage::Cell(int cx, int cz, bool create, float y)
{
    const int tx = FloorDiv(cx, kGrassTileCells), tz = FloorDiv(cz, kGrassTileCells);
    const uint64_t key = EnvDamageView::TrampleKey(tx, tz);
    auto it = trampleIndex_.find(key);
    uint32_t block;
    if (it != trampleIndex_.end())
    {
        block = it->second;
    }
    else
    {
        if (!create) return nullptr;
        if (trampleCount_ < kTrampleBlocks)
        {
            block = trampleCount_++;
        }
        else
        {
            // Full: the block written longest ago makes room.
            block = 0;
            for (uint32_t b = 1; b < kTrampleBlocks; ++b)
                if (trampleUsed_[b] < trampleUsed_[block]) block = b;
            trampleIndex_.erase(trampleKeys_[block]);
            trampleY_.erase(trampleKeys_[block]);
            std::fill(trample_.begin() + size_t(block) * 64, trample_.begin() + size_t(block) * 64 + 64, 0u);
            ++trampleVersions_[block];
            ++counters_.trampleEvictions;
        }
        trampleKeys_[block] = key;
        trampleIndex_[key] = block;
        trampleY_[key] = y;
        trampleUsed_[block] = ++trampleSerial_;
    }
    const int lx = cx - tx * kGrassTileCells, lz = cz - tz * kGrassTileCells;
    return &trample_[size_t(block) * 64 + size_t(lx + kGrassTileCells * lz)];
}

void EnvironmentDamage::Stamp(const XMFLOAT3& a, const XMFLOAT3& b, float radius, float flatten, const XMFLOAT3& dir, float mud)
{
    const float cs = kGrassCell;
    const int cx0 = int(std::floor((std::min(a.x, b.x) - radius) / cs)), cx1 = int(std::floor((std::max(a.x, b.x) + radius) / cs));
    const int cz0 = int(std::floor((std::min(a.z, b.z) - radius) / cs)), cz1 = int(std::floor((std::max(a.z, b.z) + radius) / cs));
    float ang = std::atan2(dir.z, dir.x);
    if (ang < 0.0f) ang += 2.0f * kPi;
    const uint32_t angle = uint32_t(ang / (2.0f * kPi) * 256.0f + 0.5f) & 255u;
    bool any = false;
    for (int cz = cz0; cz <= cz1; ++cz)
        for (int cx = cx0; cx <= cx1; ++cx)
        {
            const float px = (float(cx) + 0.5f) * cs, pz = (float(cz) + 0.5f) * cs;
            const float d = SegmentDistance2D(px, pz, a, b);
            if (d > radius) continue;
            const float wgt = 1.0f - SmoothStep(0.55f * radius, radius, d);
            const uint32_t f = uint32_t(Clamp(flatten * wgt, 0.0f, 1.0f) * 255.0f + 0.5f);
            const uint32_t m = uint32_t(Clamp(mud * wgt, 0.0f, 1.0f) * 255.0f + 0.5f);
            if (f < 6 && m < 6) continue;
            uint32_t* cell = Cell(cx, cz, true, 0.5f * (a.y + b.y));
            if (!cell) continue;
            const uint32_t old = *cell;
            const uint32_t of = old & 255u, od = (old >> 8) & 255u, om = (old >> 16) & 255u;
            const uint32_t nf = std::max(of, f), nd = f + 12 >= of ? angle : od, nm = std::max(om, m);
            const uint32_t nv = nf | (nd << 8) | (nm << 16);
            if (nv == old) continue;
            *cell = nv;
            const uint32_t block = uint32_t((cell - trample_.data()) / 64);
            ++trampleVersions_[block];
            trampleUsed_[block] = ++trampleSerial_;
            any = true;
        }
    if (any) ++counters_.trampleStamps;
}

void EnvironmentDamage::StampBox(const XMFLOAT3& centre, const XMFLOAT3& fwd, float halfW, float halfL, float flatten, float mud)
{
    const XMFLOAT3 f = Normalize(XMFLOAT3(fwd.x, 0.0f, fwd.z), XMFLOAT3(0, 0, 1));
    const XMFLOAT3 r(f.z, 0.0f, -f.x);
    // As strips along the car (the stamp keeps the larger value).
    const int strips = std::max(2, int(halfW * 2.0f / (kGrassCell * 0.8f)));
    for (int k = 0; k <= strips; ++k)
    {
        const float x = -halfW + 2.0f * halfW * float(k) / float(strips);
        const XMFLOAT3 a = Add(Add(centre, Mul(r, x)), Mul(f, -halfL)), b = Add(Add(centre, Mul(r, x)), Mul(f, halfL));
        Stamp(a, b, kGrassCell * 0.7f, flatten, f, mud);
    }
}

void EnvironmentDamage::TyreUpdate(const std::vector<TyreContact>& tyres, const std::vector<CarInfo>& cars, double time, float dt)
{
    std::vector<uint32_t> onGrass(cars.size(), 0);
    if (!ground_ || ground_->Empty()) return;
    for (const TyreContact& t : tyres)
    {
        const uint64_t key = (uint64_t(t.car) << 32) | t.wheel;
        TyreTrack& tr = tyreTracks_[key];
        const GroundHit g = ground_->Query(t.position.x, t.position.z, t.position.y + 0.05f, 0.6f, 0.4f);
        const bool onGround = g.hit && std::fabs(g.y - t.position.y) < 0.35f;
        int surface = onGround ? int(g.surface) : -1;
        if (surface == 1 && std::binary_search(pavedGreen_.begin(), pavedGreen_.end(), PackRgb(g.color, 0.0f))) surface = 0;
        if (surface == 1 && t.car < onGrass.size()) ++onGrass[t.car];
        if (surface != 1 && surface != 2)
        {
            tr.active = false;
            continue;
        }
        const XMFLOAT3 p(t.position.x, g.y, t.position.z);
        if (!tr.active || time - tr.time > 0.25 || Length(Sub(p, tr.last)) > 3.0f || tr.surface != surface)
        {
            tr.active = true;
            tr.last = tr.lastTrample = p;
            tr.surface = surface;
            tr.time = time;
            continue;
        }
        tr.time = time;
        const float slip = Length(t.slip);
        const float speed = Length(t.velocity);
        if (surface == 1)
        {
            const XMFLOAT3 d = Sub(p, tr.lastTrample);
            if (Length(d) >= kTrampleStep)
            {
                const float radius = 0.5f * t.width + 0.06f + std::min(0.25f, slip * 0.03f);
                const float flatten = 0.8f + 0.2f * std::min(1.0f, slip / 4.0f);
                const float mud = 0.2f + 0.55f * std::min(1.0f, slip / 5.0f);
                Stamp(tr.lastTrample, p, radius, flatten, d, mud);
                tr.lastTrample = p;
            }
        }
        const XMFLOAT3 seg = Sub(p, tr.last);
        const float len = Length(seg);
        if (len >= kMudStep)
        {
            const uint32_t seed = ++eventCounter_;
            const XMFLOAT3 n = Normalize(g.normal);
            XMFLOAT3 u = Mul(seg, 1.0f / len);
            u = Normalize(Sub(u, Mul(n, Dot(u, n))), u);
            const XMFLOAT3 mudColor = surface == 1 ? XMFLOAT3(0.16f, 0.12f, 0.08f)
                                                   : XMFLOAT3(g.color.x * 0.55f, g.color.y * 0.5f, g.color.z * 0.45f);
            EnvDecalGpu dc = {};
            dc.centre = Mul(Add(tr.last, p), 0.5f);
            dc.axisU = u;
            dc.halfU = 0.5f * len + 0.08f;
            dc.normal = n;
            dc.halfV = 0.5f * t.width * (1.0f + std::min(0.6f, slip * 0.08f)) + 0.03f;
            dc.front = 0.22f;
            dc.back = 0.18f;
            dc.kind = kEnvDecalMud;
            const float amount = Clamp(0.4f + 0.4f * std::min(1.0f, slip / 5.0f) + 0.15f * Hash01(seed, 1), 0.3f, 1.0f);
            dc.color = PackRgb(mudColor, amount);
            dc.albedo = PackRgb(g.color, 0.0f);
            dc.strength = Clamp(0.5f + 0.1f * std::min(speed, 30.0f) / 30.0f + 0.35f * std::min(1.0f, slip / 5.0f), 0.3f, 0.95f);
            dc.seed = Hash01(seed, 2) * 97.0f;
            dc.birth = float(time);
            dc.gouge = std::min(1.0f, slip / 6.0f);
            AddDecal(dc, true);
            tr.last = p;
        }
    }

    // A car standing on grass presses its footprint into it.
    restClock_.resize(cars.size(), 0.0);
    restStamped_.resize(cars.size(), -1e9);
    for (size_t k = 0; k < cars.size(); ++k)
    {
        const CarInfo& c = cars[k];
        if (Length(c.vel) < 0.6f && onGrass[k] >= 2)
        {
            restClock_[k] += dt;
            if (restClock_[k] >= 0.5 && time - restStamped_[k] >= 2.0)
            {
                StampBox(c.pos, c.fwd, c.halfW, c.halfL, 0.95f, 0.12f);
                restStamped_[k] = time;
                ++counters_.restStamps;
            }
        }
        else
        {
            restClock_[k] = 0.0;
        }
    }
}

void EnvironmentDamage::Decay(double time)
{
    if (settings.recoverSeconds <= 0.0f) return;
    const double step = settings.recoverSeconds / 255.0;
    if (nextDecay_ < 0.0) nextDecay_ = time + step;
    int rounds = 0;
    while (time >= nextDecay_ && rounds < 255)
    {
        nextDecay_ += step;
        ++rounds;
        ++counters_.decaySteps;
        for (uint32_t b = 0; b < trampleCount_; ++b)
        {
            bool changed = false;
            uint32_t* cells = &trample_[size_t(b) * 64];
            for (int k = 0; k < 64; ++k)
                if (cells[k] & 255u)
                {
                    --cells[k];
                    changed = true;
                }
            if (changed) ++trampleVersions_[b];
        }
    }
}

// =============================================================================================
// Inspection
// =============================================================================================

EnvironmentDamage::TrampleStats EnvironmentDamage::Trample() const
{
    TrampleStats s;
    s.blocks = trampleCount_;
    for (uint32_t b = 0; b < trampleCount_; ++b)
        for (int k = 0; k < 64; ++k)
        {
            const uint32_t c = trample_[size_t(b) * 64 + k];
            if (!c) continue;
            ++s.cells;
            const uint32_t f = c & 255u, m = (c >> 16) & 255u;
            if (f >= 64) ++s.flattened;
            if (f >= 153) ++s.strong;
            if (m >= 64) ++s.mud;
        }
    s.area = s.flattened * double(kGrassCell) * kGrassCell;
    s.strongArea = s.strong * double(kGrassCell) * kGrassCell;
    return s;
}

uint32_t EnvironmentDamage::ActivePatches() const
{
    uint32_t n = 0;
    for (const Patch& p : patches_) n += p.active ? 1u : 0u;
    return n;
}

uint32_t EnvironmentDamage::MarkCount() const { return markCount_; }

uint32_t EnvironmentDamage::ScrapeMarksOf(uint32_t car) const
{
    auto it = scrapeMarksByCar_.find(car);
    return it == scrapeMarksByCar_.end() ? 0u : it->second;
}

int EnvironmentDamage::PatchKindOf(uint32_t car, float* displacement) const
{
    auto it = patchByCar_.find(car);
    if (it == patchByCar_.end() || !patches_[it->second.first].active) return -1;
    const Patch& p = patches_[it->second.first];
    if (displacement) *displacement = p.maxDisp;
    return int(p.kind);
}
uint32_t EnvironmentDamage::MudCount() const { return mudCount_; }

std::string EnvironmentDamage::Describe() const
{
    std::string s;
    char line[400];
    for (uint32_t k = 0; k < kPatchSlots; ++k)
    {
        const Patch& p = patches_[k];
        if (!p.active) continue;
        snprintf(line, sizeof(line),
                 "  patch %u: %s at (%.2f %.2f %.2f), region r %.2f m y %.2f..%.2f, %zu dent(s), %u triangles from %zu "
                 "originals (%zu still drawn), max displacement %.3f m, created %.2f s\n",
                 k, KindName(int(p.kind)), p.centre.x, p.centre.y, p.centre.z, p.radius, p.yLo, p.yHi, p.dents.size(),
                 p.triangles, p.originals.size(), p.pendingHide.size(), p.maxDisp, p.created);
        s += line;
        for (const Dent& d : p.dents)
        {
            snprintf(line, sizeof(line),
                     "    dent %s %.1f m/s at (%.2f %.2f %.2f) normal (%.2f %.2f) r %.2f m, %s %.3f%s, ground %.2f top %.2f\n",
                     KindName(int(d.kind)), d.severity, d.centre.x, d.centre.y, d.centre.z, d.normal.x, d.normal.z,
                     d.radius, d.kind == kFence || d.kind == kPost ? "lean" : "depth", d.depth,
                     d.kind == kFence || d.kind == kPost ? (d.broken ? " rad (broken)" : " rad") : " m", d.groundY, d.topY);
            s += line;
        }
    }
    return s;
}

bool EnvironmentDamage::DumpPatch(uint32_t slot, const std::wstring& path, const std::vector<Vertex>& vertices,
                                  const std::vector<uint8_t>& atlas, UINT atlasW, UINT atlasH) const
{
    if (slot >= kPatchSlots || !patches_[slot].active) return false;
    const Patch& p = patches_[slot];
    std::ofstream f(path, std::ios::binary | std::ios::trunc);
    if (!f) return false;
    const uint32_t vcount = p.triangles * 3, first = PatchFirstVertex(slot), base = slot * kPatchVertices;
    char line[320];
    f << "ply\nformat ascii 1.0\n";
    snprintf(line, sizeof(line), "comment OpenScreamer env patch %u kind %s centre %.3f %.3f %.3f normal %.3f %.3f %.3f\n",
             slot, KindName(int(p.kind)), p.centre.x, p.centre.y, p.centre.z, p.dents[0].normal.x, p.dents[0].normal.y,
             p.dents[0].normal.z);
    f << line;
    snprintf(line, sizeof(line), "comment dents %zu severity %.2f depth %.4f radius %.3f ground %.3f top %.3f broken %d\n",
             p.dents.size(), p.dents[0].severity, p.dents[0].depth, p.dents[0].radius, p.dents[0].groundY, p.dents[0].topY,
             p.dents[0].broken ? 1 : 0);
    f << line;
    snprintf(line, sizeof(line), "element vertex %u\n", vcount);
    f << line;
    f << "property float x\nproperty float y\nproperty float z\nproperty float nx\nproperty float ny\nproperty float nz\n"
         "property float rx\nproperty float ry\nproperty float rz\nproperty float scuff\n";
    snprintf(line, sizeof(line), "element face %u\n", p.triangles);
    f << line;
    f << "property list uchar int vertex_indices\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n";
    for (uint32_t i = 0; i < vcount; ++i)
    {
        const DeformVertex& r = records_[base + i];
        snprintf(line, sizeof(line), "%.5f %.5f %.5f %.4f %.4f %.4f %.5f %.5f %.5f %.3f\n", r.pos.x, r.pos.y, r.pos.z, r.normal.x,
                 r.normal.y, r.normal.z, p.rest[i].x, p.rest[i].y, p.rest[i].z, float(r.damage & 255u) / 255.0f);
        f << line;
    }
    for (uint32_t k = 0; k < p.triangles; ++k)
    {
        const Vertex& a = vertices[first + k * 3];
        const Vertex& b = vertices[first + k * 3 + 1];
        const Vertex& c = vertices[first + k * 3 + 2];
        uint32_t col = a.color;
        const uint32_t pattern = a.pattern & 0xFFu;
        if ((pattern == kPatternAtlas || pattern == kPatternAtlasAlpha) && atlasW == 256)
        {
            const float u = (a.uv.x + b.uv.x + c.uv.x) / 3.0f, v = (a.uv.y + b.uv.y + c.uv.y) / 3.0f;
            const int mu = int(a.texSize & 0xFFFFu), mv = int(a.texSize >> 16);
            const int tu = std::clamp(int(std::floor(u * float(mu + 1) / 256.0f)), 0, mu);
            const int tv = std::clamp(int(std::floor(v * float(mv + 1) / 256.0f)), 0, mv);
            col = Texel(atlas, atlasW, atlasH, a.texBase + uint32_t(tv) * 256u + uint32_t(tu));
        }
        snprintf(line, sizeof(line), "3 %u %u %u %u %u %u\n", k * 3, k * 3 + 1, k * 3 + 2, col & 255u, (col >> 8) & 255u,
                 (col >> 16) & 255u);
        f << line;
    }
    return bool(f);
}

std::vector<EnvironmentDamage::Image> EnvironmentDamage::TramplePreviews() const
{
    std::vector<Image> images;
    if (trampleCount_ == 0) return images;
    auto colorOf = [](uint32_t c, XMFLOAT3 ground) {
        const float f = float(c & 255u) / 255.0f, m = float((c >> 16) & 255u) / 255.0f;
        XMFLOAT3 col = Lerp(ground, XMFLOAT3(ground.x * 0.85f + 0.12f, ground.y * 0.8f + 0.08f, ground.z * 0.55f), f);
        col = Lerp(col, XMFLOAT3(0.22f, 0.16f, 0.1f), m * 0.85f);
        return col;
    };
    auto put = [](Image& im, int x, int y, XMFLOAT3 c, float a = 1.0f) {
        if (x < 0 || y < 0 || x >= int(im.width) || y >= int(im.height)) return;
        uint8_t* p = &im.rgba[(size_t(y) * im.width + x) * 4];
        for (int k = 0; k < 3; ++k)
        {
            const float v = (&c.x)[k] * 255.0f;
            p[k] = uint8_t(Clamp(p[k] * (1.0f - a) + v * a, 0.0f, 255.0f));
        }
        p[3] = 255;
    };

    // Overview: every block of the map, one pixel per cell (or fewer).
    int tx0 = INT32_MAX, tx1 = INT32_MIN, tz0 = INT32_MAX, tz1 = INT32_MIN;
    for (uint32_t b = 0; b < trampleCount_; ++b)
    {
        const int tx = int(int32_t(trampleKeys_[b] >> 32)), tz = int(int32_t(trampleKeys_[b] & 0xFFFFFFFFu));
        tx0 = std::min(tx0, tx), tx1 = std::max(tx1, tx), tz0 = std::min(tz0, tz), tz1 = std::max(tz1, tz);
    }
    {
        const int cellsX = (tx1 - tx0 + 1) * 8 + 16, cellsZ = (tz1 - tz0 + 1) * 8 + 16;
        const int per = std::max(1, std::max(cellsX, cellsZ) / 1400 + 1);
        Image im;
        im.width = UINT(std::max(64, cellsX / per));
        im.height = UINT(std::max(64, cellsZ / per));
        im.rgba.assign(size_t(im.width) * im.height * 4, 0);
        for (size_t i = 0; i < im.rgba.size(); i += 4) im.rgba[i] = 24, im.rgba[i + 1] = 26, im.rgba[i + 2] = 30, im.rgba[i + 3] = 255;
        for (uint32_t b = 0; b < trampleCount_; ++b)
        {
            const int tx = int(int32_t(trampleKeys_[b] >> 32)), tz = int(int32_t(trampleKeys_[b] & 0xFFFFFFFFu));
            for (int k = 0; k < 64; ++k)
            {
                const int cx = (tx - tx0) * 8 + k % 8 + 8, cz = (tz - tz0) * 8 + k / 8 + 8;
                const uint32_t c = trample_[size_t(b) * 64 + k];
                put(im, cx / per, int(im.height) - 1 - cz / per, c ? colorOf(c, XMFLOAT3(0.24f, 0.42f, 0.16f)) : XMFLOAT3(0.12f, 0.2f, 0.1f));
            }
        }
        char cap[200];
        snprintf(cap, sizeof(cap), "trample overview: %u blocks, %d cells per pixel, x %.0f..%.0f m, z %.0f..%.0f m (north up)",
                 trampleCount_, per, tx0 * 8 * kGrassCell, (tx1 + 1) * 8 * kGrassCell, tz0 * 8 * kGrassCell, (tz1 + 1) * 8 * kGrassCell);
        im.caption = cap;
        images.push_back(std::move(im));
    }

    // Close-up: 24 m around the most trampled block, 8 pixels per cell, the ground's colour under
    // it, blades' direction as strokes, the mud marks over it.
    uint32_t bestBlock = 0;
    uint32_t bestSum = 0;
    for (uint32_t b = 0; b < trampleCount_; ++b)
    {
        uint32_t sum = 0;
        for (int k = 0; k < 64; ++k) sum += trample_[size_t(b) * 64 + k] & 255u;
        if (sum > bestSum) bestSum = sum, bestBlock = b;
    }
    {
        const int tx = int(int32_t(trampleKeys_[bestBlock] >> 32)), tz = int(int32_t(trampleKeys_[bestBlock] & 0xFFFFFFFFu));
        auto yit = trampleY_.find(trampleKeys_[bestBlock]);
        const float yRef = yit != trampleY_.end() ? yit->second : 0.0f;
        constexpr int kCells = 92, kPx = 8;
        const int c0x = tx * 8 + 4 - kCells / 2, c0z = tz * 8 + 4 - kCells / 2;
        Image im;
        im.width = im.height = kCells * kPx;
        im.rgba.assign(size_t(im.width) * im.height * 4, 255);
        for (int py = 0; py < int(im.height); ++py)
            for (int px = 0; px < int(im.width); ++px)
            {
                const float wx = (float(c0x) + (px + 0.5f) / kPx) * kGrassCell;
                const float wz = (float(c0z) + (float(im.height - 1 - py) + 0.5f) / kPx) * kGrassCell;
                XMFLOAT3 ground(0.1f, 0.1f, 0.12f);
                if (ground_)
                {
                    const GroundHit h = ground_->Query(wx, wz, yRef, 3.0f, 3.0f);
                    if (h.hit) ground = h.color;
                }
                const int cx = c0x + px / kPx, cz = c0z + (int(im.height) - 1 - py) / kPx;
                uint32_t* cell = const_cast<EnvironmentDamage*>(this)->Cell(cx, cz, false, 0.0f);
                put(im, px, py, cell && *cell ? colorOf(*cell, ground) : ground);
            }
        // Direction strokes of flattened cells.
        for (int cz = 0; cz < kCells; ++cz)
            for (int cx = 0; cx < kCells; ++cx)
            {
                uint32_t* cell = const_cast<EnvironmentDamage*>(this)->Cell(c0x + cx, c0z + cz, false, 0.0f);
                if (!cell || (*cell & 255u) < 64) continue;
                const float ang = float((*cell >> 8) & 255u) / 256.0f * 2.0f * kPi;
                const float len = 3.2f * float(*cell & 255u) / 255.0f;
                const float mx = cx * kPx + kPx * 0.5f, my = float(im.height) - (cz * kPx + kPx * 0.5f);
                for (int s = -6; s <= 6; ++s)
                {
                    const float t = float(s) / 6.0f * len;
                    put(im, int(mx + std::cos(ang) * t), int(my - std::sin(ang) * t), XMFLOAT3(0.1f, 0.12f, 0.05f), 0.55f);
                }
            }
        // Mud marks (rectangles in xz).
        for (uint32_t i = kMarkCapacity; i < decals_.size(); ++i)
        {
            const EnvDecalGpu& d = decals_[i];
            if (d.strength <= 0.0f) continue;
            const float cx = d.centre.x / kGrassCell - c0x, cz = d.centre.z / kGrassCell - c0z;
            if (cx < -5 || cz < -5 || cx > kCells + 5 || cz > kCells + 5) continue;
            const XMFLOAT3 v = Normalize(Cross(d.normal, d.axisU));
            const XMFLOAT3 mud = UnpackRgb(d.color);
            const float a = 0.5f * float(d.color >> 24) / 255.0f * d.strength;
            for (float s = -d.halfU; s <= d.halfU; s += 0.02f)
                for (float t = -d.halfV; t <= d.halfV; t += 0.02f)
                {
                    const float wx = d.centre.x + d.axisU.x * s + v.x * t, wz = d.centre.z + d.axisU.z * s + v.z * t;
                    const int px = int((wx / kGrassCell - c0x) * kPx), py = int(im.height) - 1 - int((wz / kGrassCell - c0z) * kPx);
                    put(im, px, py, mud, a * 0.35f);
                }
        }
        char cap[200];
        snprintf(cap, sizeof(cap), "trample close-up: %.1f x %.1f m around (%.1f, %.1f), 8 px per 0.26 m cell",
                 kCells * kGrassCell, kCells * kGrassCell, (tx * 8 + 4) * kGrassCell, (tz * 8 + 4) * kGrassCell);
        im.caption = cap;
        images.push_back(std::move(im));
    }
    return images;
}
