#include "Damage.h"
#include "DestructionGlass.h"

#include "ScreamerScene.h" // SmokeEmitter

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <limits>
#include <sstream>
#include <unordered_map>

using namespace DirectX;

namespace
{
// ---- Parameters ---------------------------------------------------------------------------
constexpr float kMaxEdge = 0.24f;       // body re-tessellation: longest edge (m)
constexpr size_t kMaxDents = 16;        // per car; further impacts merge with the nearest dent
constexpr float kGrowTime = 0.12f;      // a dent reaches its depth in this time (s)
constexpr float kMinSeverity = 2.5f;    // m/s: below, a contact only scuffs the paint
constexpr float kDepthPerMs = 0.0105f;  // dent depth per m/s of severity
constexpr float kMaxDepth = 0.42f;      // one dent (m)
constexpr float kMaxDisplacement = 0.55f; // any vertex, all dents together (m)
constexpr float kLampSeverity = 6.0f;   // lamps near the impact break
constexpr float kBendSeverity = 10.0f;  // wheels near the impact bend
constexpr float kHeavySeverity = 22.0f; // hub discs and panels come off
constexpr float kScrapePerEvent = 0.025f; // scuff added per scraping contact (one per 120 Hz step)
constexpr float kSmokeLevel = 0.5f;     // damage level from which the engine smokes
constexpr float kRepeatWindow = 0.25f;  // s: impacts on a dent this soon after it are the same crash
constexpr float kBuckle = 0.3f;         // sideways buckling, fraction of the local dent depth
constexpr float kFoldCos = 0.2f;        // a face turned further than this (cos) from its rest normal is a fold
constexpr float kMaxSlope = 0.4f;       // dent depth / radius at most (steeper dents fold the panels)
constexpr float kGroundCell = 6.0f;     // debris ground lookup grid (m)
constexpr float kGravity = 9.81f;

bool IsExteriorAccessory(const Vertex& v) { return (v.pattern >> kSurfaceTagShift) == 6u; }

// ---- Small vector helpers -----------------------------------------------------------------
XMFLOAT3 Add(XMFLOAT3 a, XMFLOAT3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
XMFLOAT3 Sub(XMFLOAT3 a, XMFLOAT3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
XMFLOAT3 Mul(XMFLOAT3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
float Dot(XMFLOAT3 a, XMFLOAT3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
XMFLOAT3 Cross(XMFLOAT3 a, XMFLOAT3 b)
{
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
float Length(XMFLOAT3 a) { return std::sqrt(Dot(a, a)); }
XMFLOAT3 Normalize(XMFLOAT3 a, XMFLOAT3 fallback = {0, 1, 0})
{
    const float l = Length(a);
    return l > 1e-12f ? Mul(a, 1.0f / l) : fallback;
}
XMFLOAT3 Lerp(XMFLOAT3 a, XMFLOAT3 b, float t) { return Add(a, Mul(Sub(b, a), t)); }
float Clamp(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
float Smoothstep(float x)
{
    x = Clamp(x, 0.0f, 1.0f);
    return x * x * (3.0f - 2.0f * x);
}

// ---- Deterministic noise --------------------------------------------------------------------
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
float Hash01(uint32_t a, uint32_t b) { return float(Hash(int(a), int(b), 17, 99) >> 8) * (1.0f / 16777216.0f); }

// Trilinear value noise in 0..1; a function of the position only, so coincident vertices of
// different polygons get the same value (no cracks open between them).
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

// ---- Conforming midpoint tessellation -------------------------------------------------------
// An edge is split iff it is longer than the limit: the decision and the midpoint depend on the
// edge alone, so triangles sharing an edge (or only its end positions, in another polygon) split
// it identically and stay watertight. Splits keep the winding (cyclic order).
struct Tessellator
{
    std::vector<Vertex>& v;
    float maxEdge2;
    std::unordered_map<uint64_t, uint32_t> mids;
    std::vector<uint32_t> out;

    static float Dist2(const XMFLOAT3& a, const XMFLOAT3& b)
    {
        const float dx = a.x - b.x, dy = a.y - b.y, dz = a.z - b.z;
        return dx * dx + dy * dy + dz * dz;
    }
    bool Long(uint32_t a, uint32_t b) const { return Dist2(v[a].pos, v[b].pos) > maxEdge2; }

    uint32_t Mid(uint32_t a, uint32_t b)
    {
        const uint64_t key = a < b ? (uint64_t(a) << 32 | b) : (uint64_t(b) << 32 | a);
        auto it = mids.find(key);
        if (it != mids.end()) return it->second;
        const Vertex va = v[a], vb = v[b];
        Vertex m = va;
        m.pos = XMFLOAT3((va.pos.x + vb.pos.x) * 0.5f, (va.pos.y + vb.pos.y) * 0.5f, (va.pos.z + vb.pos.z) * 0.5f);
        m.normal = Normalize(Add(va.normal, vb.normal), va.normal);
        m.uv = XMFLOAT2((va.uv.x + vb.uv.x) * 0.5f, (va.uv.y + vb.uv.y) * 0.5f);
        uint32_t color = 0;
        for (int s = 0; s < 32; s += 8)
            color |= ((((va.color >> s) & 0xFFu) + ((vb.color >> s) & 0xFFu) + 1u) / 2u) << s;
        m.color = color;
        const uint32_t idx = static_cast<uint32_t>(v.size());
        v.push_back(m);
        mids.emplace(key, idx);
        return idx;
    }

    void Split(uint32_t a, uint32_t b, uint32_t c, int depth = 0)
    {
        const bool ab = Long(a, b), bc = Long(b, c), ca = Long(c, a);
        const int n = int(ab) + int(bc) + int(ca);
        if (n == 0 || depth > 14)
        {
            out.insert(out.end(), {a, b, c});
            return;
        }
        if (n == 3)
        {
            const uint32_t m1 = Mid(a, b), m2 = Mid(b, c), m3 = Mid(c, a);
            Split(a, m1, m3, depth + 1);
            Split(m1, b, m2, depth + 1);
            Split(m3, m2, c, depth + 1);
            Split(m1, m2, m3, depth + 1);
            return;
        }
        if (n == 1)
        {
            // Rotate so that ab is the long edge.
            if (bc) { const uint32_t t = a; a = b; b = c; c = t; }
            else if (ca) { const uint32_t t = c; c = b; b = a; a = t; }
            const uint32_t m = Mid(a, b);
            Split(a, m, c, depth + 1);
            Split(m, b, c, depth + 1);
            return;
        }
        // Two long edges: rotate so that they are ab and bc.
        if (!ab) { const uint32_t t = a; a = b; b = c; c = t; }
        else if (!bc) { const uint32_t t = c; c = b; b = a; a = t; }
        const uint32_t m1 = Mid(a, b), m2 = Mid(b, c);
        Split(m1, b, m2, depth + 1);
        if (Dist2(v[a].pos, v[m2].pos) <= Dist2(v[m1].pos, v[c].pos))
        {
            Split(a, m1, m2, depth + 1);
            Split(a, m2, c, depth + 1);
        }
        else
        {
            Split(a, m1, c, depth + 1);
            Split(m1, m2, c, depth + 1);
        }
    }
};

// Groups the triangles of an index range into polygons (connected by shared vertex indices:
// the exporter gives every original polygon its own vertices). Returns one id per triangle.
std::vector<uint32_t> GroupPolygons(const std::vector<uint32_t>& indices, MeshRange range, uint32_t& polygonCount)
{
    std::unordered_map<uint32_t, uint32_t> parent;
    auto find = [&](uint32_t x) {
        auto it = parent.find(x);
        if (it == parent.end())
        {
            parent.emplace(x, x);
            return x;
        }
        uint32_t r = x;
        while (parent[r] != r) r = parent[r];
        while (parent[x] != r)
        {
            const uint32_t n = parent[x];
            parent[x] = r;
            x = n;
        }
        return r;
    };
    const uint32_t tris = range.indexCount / 3;
    for (uint32_t t = 0; t < tris; ++t)
    {
        const uint32_t* i = &indices[range.indexStart + t * 3];
        const uint32_t r0 = find(i[0]), r1 = find(i[1]), r2 = find(i[2]);
        parent[r1] = r0;
        parent[find(r2)] = r0;
    }
    std::unordered_map<uint32_t, uint32_t> ids;
    std::vector<uint32_t> poly(tris);
    for (uint32_t t = 0; t < tris; ++t)
    {
        const uint32_t root = find(indices[range.indexStart + t * 3]);
        auto it = ids.find(root);
        if (it == ids.end()) it = ids.emplace(root, static_cast<uint32_t>(ids.size())).first;
        poly[t] = it->second;
    }
    polygonCount = static_cast<uint32_t>(ids.size());
    return poly;
}

bool RayTriangle(XMFLOAT3 o, XMFLOAT3 d, XMFLOAT3 a, XMFLOAT3 b, XMFLOAT3 c, float& t)
{
    const XMFLOAT3 e1 = Sub(b, a), e2 = Sub(c, a);
    const XMFLOAT3 pv = Cross(d, e2);
    const float det = Dot(e1, pv);
    if (std::fabs(det) < 1e-10f) return false;
    const float inv = 1.0f / det;
    const XMFLOAT3 tv = Sub(o, a);
    const float u = Dot(tv, pv) * inv;
    if (u < 0.0f || u > 1.0f) return false;
    const XMFLOAT3 qv = Cross(tv, e1);
    const float v = Dot(d, qv) * inv;
    if (v < 0.0f || u + v > 1.0f) return false;
    t = Dot(e2, qv) * inv;
    return t > 0.0f;
}

// The supplied models have no engine tag. A rear window extending beyond the rear tyre
// with a separate boot lid behind it marks a front engine. Glass reaching the tail covers
// a mid engine. The other cars vent by the rear axle or on the short deck behind it.
XMFLOAT3 SmokeOutlet(XMFLOAT3 lo, XMFLOAT3 hi, float glassBack,
                     const std::vector<DamageModelDesc::Wheel>& wheels, const std::vector<XMFLOAT3>& shell)
{
    const XMFLOAT3 centre = Mul(Add(lo, hi), 0.5f);
    float z = 0.5f * (centre.z + hi.z);
    if (!wheels.empty())
    {
        const auto axles = std::minmax_element(wheels.begin(), wheels.end(),
            [](const auto& a, const auto& b) { return a.offset.z < b.offset.z; });
        const XMFLOAT3 rear = axles.second->offset;
        const float radius = rear.y; // wheel centre above the ground
        if (axles.first->offset.z < rear.z && radius > 0.0f)
        {
            if (glassBack > rear.z + radius && glassBack < hi.z - radius)
                z = axles.first->offset.z; // nose is -Z
            else if (glassBack > rear.z && glassBack < hi.z - radius)
                z = glassBack + 0.25f * radius; // inside the vent strip before the rear wing
            else
                z = rear.z;
        }
    }

    // Drop onto the actual bonnet or engine cover. The highest point of the body may be a wing.
    const XMFLOAT3 origin(centre.x, hi.y + 1.0f, Clamp(z, lo.z, hi.z));
    float nearest = std::numeric_limits<float>::max();
    for (size_t i = 0; i + 2 < shell.size(); i += 3)
    {
        float distance;
        if (RayTriangle(origin, {0, -1, 0}, shell[i], shell[i + 1], shell[i + 2], distance))
            nearest = std::min(nearest, distance);
    }
    const float y = nearest < std::numeric_limits<float>::max() ? origin.y - nearest : centre.y;
    return {origin.x, y, origin.z};
}

// Point-in-triangle on (nearly) the triangle's plane.
bool OnTriangle(XMFLOAT3 p, XMFLOAT3 a, XMFLOAT3 b, XMFLOAT3 c, float planeTol)
{
    const XMFLOAT3 n = Cross(Sub(b, a), Sub(c, a));
    const float len = Length(n);
    if (len < 1e-8f) return false;
    if (std::fabs(Dot(Sub(p, a), n)) / len > planeTol) return false;
    const float tol = -0.01f * len;
    return Dot(Cross(Sub(b, a), Sub(p, a)), n) >= tol && Dot(Cross(Sub(c, b), Sub(p, b)), n) >= tol &&
           Dot(Cross(Sub(a, c), Sub(p, c)), n) >= tol;
}

uint32_t Pack(float scuff, float crack, float dark, uint32_t flags)
{
    auto b = [](float v) { return static_cast<uint32_t>(Clamp(v, 0.0f, 1.0f) * 255.0f + 0.5f); };
    return b(scuff) | (b(crack) << 8) | (b(dark) << 16) | (flags << 24);
}

// Edge statistics of a triangle list, vertices matched by exact position (the conforming
// tessellation gives coincident vertices of different polygons bitwise identical positions).
struct EdgeStats
{
    uint32_t open = 0, nonManifold = 0;
    double openLength = 0.0;
    float maxEdge = 0.0f;
};

// Hash of a position's bit pattern. Fully mixed: the model coordinates lie on a 1/256 m grid,
// their low mantissa bits are zero, and MSVC picks buckets from the low bits of the hash.
struct PositionHash
{
    size_t operator()(const std::array<uint32_t, 3>& k) const
    {
        uint64_t h = ((uint64_t(k[0]) << 32) | k[1]) ^ (uint64_t(k[2]) * 0x9E3779B97F4A7C15ull);
        h ^= h >> 33;
        h *= 0xFF51AFD7ED558CCDull;
        h ^= h >> 33;
        h *= 0xC4CEB9FE1A85EC53ull;
        h ^= h >> 33;
        return static_cast<size_t>(h);
    }
};

EdgeStats MeasureEdges(const std::vector<Vertex>& vertices, const uint32_t* idx, size_t indexCount)
{
    std::unordered_map<std::array<uint32_t, 3>, uint32_t, PositionHash> ids;
    std::vector<XMFLOAT3> where;
    auto id = [&](uint32_t v) {
        std::array<uint32_t, 3> k;
        std::memcpy(k.data(), &vertices[v].pos, 12);
        auto it = ids.find(k);
        if (it != ids.end()) return it->second;
        const uint32_t n = static_cast<uint32_t>(where.size());
        ids.emplace(k, n);
        where.push_back(vertices[v].pos);
        return n;
    };
    std::unordered_map<uint64_t, uint32_t> edges;
    EdgeStats s;
    for (size_t t = 0; t + 2 < indexCount; t += 3)
    {
        const uint32_t p[3] = {id(idx[t]), id(idx[t + 1]), id(idx[t + 2])};
        for (int e = 0; e < 3; ++e)
        {
            const uint32_t a = p[e], b = p[(e + 1) % 3];
            if (a == b) continue;
            ++edges[a < b ? (uint64_t(a) << 32 | b) : (uint64_t(b) << 32 | a)];
            s.maxEdge = std::max(s.maxEdge, Length(Sub(where[a], where[b])));
        }
    }
    for (const auto& e : edges)
    {
        if (e.second == 1)
        {
            ++s.open;
            s.openLength += Length(Sub(where[e.first >> 32], where[e.first & 0xFFFFFFFFu]));
        }
        else if (e.second > 2)
        {
            ++s.nonManifold;
        }
    }
    return s;
}

// Preview colour of a triangle: the original material's texel at the centroid, or the vertex
// colour of flat materials (dumps only).
uint32_t TriangleColor(const Vertex& a, const Vertex& b, const Vertex& c, const std::vector<uint8_t>& atlas,
                       uint32_t atlasW, uint32_t atlasH)
{
    const uint32_t pattern = a.pattern & 0xFFu;
    if ((pattern == kPatternAtlas || pattern == kPatternAtlasAlpha) && atlasW == 256)
    {
        const float u = (a.uv.x + b.uv.x + c.uv.x) / 3.0f, v = (a.uv.y + b.uv.y + c.uv.y) / 3.0f;
        const int mu = int(a.texSize & 0xFFFFu), mv = int(a.texSize >> 16);
        const int tx = std::clamp(int(std::floor(u * (mu + 1) / 256.0f)), 0, mu);
        const int ty = std::clamp(int(std::floor(v * (mv + 1) / 256.0f)), 0, mv);
        const uint32_t addr = a.texBase + uint32_t(ty) * 256u + uint32_t(tx);
        const size_t o = (size_t(addr >> 8) * atlasW + (addr & 255u)) * 4;
        if ((addr >> 8) < atlasH && o + 3 < atlas.size()) return atlas[o] | (atlas[o + 1] << 8) | (atlas[o + 2] << 16);
    }
    return a.color & 0xFFFFFFu;
}
} // namespace

// =============================================================================================
// Load time
// =============================================================================================

void CarDamage::PrepareMirrors(Model& m, const std::vector<Vertex>& vertices, std::vector<uint32_t>& indices)
{
    // Body tag 6 includes the whole assembly on each side. Require a real reflector.
    // Preserve the exact tessellated faces even if paint, bezel and plate are interleaved.
    std::array<std::vector<uint32_t>, 2> faces;
    std::array<bool, 2> reflector = {}, mixed = {};
    auto sideOf = [](const Vertex& v) {
        return IsExteriorAccessory(v) ? int(v.pos.x > 0.0f) : -1;
    };
    for (uint32_t i = m.body.indexStart; i < m.body.indexStart + m.body.indexCount; i += 3)
    {
        const Vertex& a = vertices[indices[i]];
        const int side = sideOf(a);
        const int b = sideOf(vertices[indices[i + 1]]), c = sideOf(vertices[indices[i + 2]]);
        if (b != side || c != side)
        {
            // Moving a shared corner could tear a hole in the body. Leave that side intact.
            for (int s : {side, b, c})
                if (s >= 0) mixed[s] = true;
            continue;
        }
        if (side < 0) continue;
        if ((a.pattern & 255u) == kPatternMirror) reflector[side] = true;
        faces[side].insert(faces[side].end(), indices.begin() + i, indices.begin() + i + 3);
    }
    for (size_t side = 0; side < m.mirrors.size(); ++side)
    {
        if (!reflector[side] || mixed[side]) continue;
        auto& mirror = m.mirrors[side];
        auto& ids = faces[side];
        mirror.mesh = {uint32_t(indices.size()), uint32_t(ids.size())};
        indices.insert(indices.end(), ids.begin(), ids.end());
        std::sort(ids.begin(), ids.end());
        ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
        mirror.lo = mirror.hi = vertices[ids.front()].pos;
        for (uint32_t& v : ids)
        {
            const XMFLOAT3 p = vertices[v].pos;
            mirror.lo = {std::min(mirror.lo.x, p.x), std::min(mirror.lo.y, p.y), std::min(mirror.lo.z, p.z)};
            mirror.hi = {std::max(mirror.hi.x, p.x), std::max(mirror.hi.y, p.y), std::max(mirror.hi.z, p.z)};
            v -= m.firstVertex;
        }
        mirror.vertices = std::move(ids);
    }
}

void CarDamage::PreparePanes(Model& m, XMFLOAT3 centre)
{
    // Weld across material seams, but keep the windscreen, sides and rear
    // distinct even if they meet at a pillar. A painted lens is not a pane.
    m.pane.assign(m.bodyVertices, kNone);
    std::vector<uint32_t> corners, welded;
    for (const auto& poly : m.polygons)
    {
        if (!poly.glass) continue;
        const auto n = poly.outward, p = Sub(poly.centroid, centre);
        const uint32_t face = std::abs(n.x) > std::abs(n.z) ? (p.x < 0 ? 0u : 1u) : (p.z < 0 ? 2u : 3u);
        for (uint32_t t = poly.triStart; t < poly.triStart + poly.triCount; ++t)
        {
            const auto* v = &m.tris[3 * t];
            if (m.lamp[v[0]] >= 0 || m.lamp[v[1]] >= 0 || m.lamp[v[2]] >= 0) continue;
            for (int j = 0; j < 3; ++j)
            {
                corners.push_back(v[j]);
                welded.push_back(4 * m.weld[v[j]] + face);
            }
        }
    }

    uint32_t count = 0;
    const auto ids = GroupPolygons(welded, {0, uint32_t(welded.size())}, count);
    m.panes.resize(count);
    std::vector<std::vector<XMFLOAT3>> candidates(count);
    std::vector<std::unordered_map<uint64_t, unsigned>> edges(count);
    for (size_t t = 0; t < ids.size(); ++t)
    {
        const auto id = ids[t];
        m.panes[id].face = welded[3 * t] % 4;
        XMFLOAT3 sum{};
        for (int j = 0; j < 3; ++j)
        {
            const auto v = corners[3 * t + j];
            m.pane[v] = id;
            sum = Add(sum, m.rest[v]);
            const auto a = m.weld[v], b = m.weld[corners[3 * t + (j + 1) % 3]];
            ++edges[id][(uint64_t(std::min(a, b)) << 32) | std::max(a, b)];
        }
        candidates[id].push_back(Mul(sum, 1.f / 3.f));
    }

    // Contacts often land below the window. Keep the centre inside the
    // outline after quantisation, or use the deepest point on narrow panes.
    for (size_t i = 0; i < count; ++i)
    {
        auto& sites = m.panes[i].sites;
        // A windscreen needs room for the radiating splits above the
        // black seal. Retain the smaller inset on narrow panes.
        std::vector<XMFLOAT3> inner;
        XMFLOAT3 deepest{};
        float best = -1.f;
        for (const auto p : candidates[i])
        {
            float clearance = 1.f;
            for (const auto& edge : edges[i])
            {
                if (edge.second != 1) continue;
                const auto a = m.weldRest[edge.first >> 32], b = m.weldRest[uint32_t(edge.first)];
                const auto ab = Sub(b, a);
                const float f = Clamp(Dot(Sub(p, a), ab) / std::max(Dot(ab, ab), 1e-10f), 0.f, 1.f);
                clearance = std::min(clearance, Length(Sub(p, Lerp(a, b, f))));
            }
            if (clearance >= 0.07f) sites.push_back(p);
            if (m.panes[i].face == 2 && clearance >= 0.16f) inner.push_back(p);
            if (clearance > best) { best = clearance; deepest = p; }
        }
        if (!inner.empty()) sites.swap(inner);
        if (sites.empty()) sites.push_back(deepest);
    }
}

uint32_t CarDamage::Model::Pane::Fracture(XMFLOAT3 hit) const
{
    const auto p = *std::min_element(sites.begin(), sites.end(), [&](XMFLOAT3 a, XMFLOAT3 b) {
        return Tessellator::Dist2(a, hit) < Tessellator::Dist2(b, hit);
    });
    // Destruction windows reuse the scuff and lamp bytes. Damage.hlsli
    // reconstructs this origin on the same undeformed model-space plane.
    const float x = face < 2 ? p.z : p.x;
    const float y = face < 2 ? p.y : (p.y + (face == 2 ? p.z : -p.z)) * 0.70710678f;
    const uint32_t u = uint32_t(std::clamp(int(std::round(x * 20.f)) + 64, 0, 127));
    const uint32_t v = uint32_t(std::clamp(int(std::round(y * 16.f)) + 24, 0, 61));
    return u | ((v & 1u) << 7) | ((1u + 31u * face + (v >> 1)) << 16);
}

void CarDamage::Prepare(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                        std::vector<DamageModelDesc>& models, const std::vector<uint8_t>& atlas, uint32_t atlasW,
                        uint32_t atlasH)
{
    models_.clear();
    std::unordered_map<uint64_t, bool> glassCache;
    // Window glass: the shared sky-reflection material (a large, bluish opaque texture), or the
    // reflective-glass flag (pattern bit 15) when the reflections branch sets it.
    auto isGlass = [&](const Vertex& v) {
        if (v.pattern & 0x8000u) return true;
        if ((v.pattern & 0xFFu) != kPatternAtlas) return false;
        const uint64_t key = (uint64_t(v.texBase) << 32) | v.texSize;
        auto it = glassCache.find(key);
        if (it != glassCache.end()) return it->second;
        const uint32_t w = (v.texSize & 0xFFFFu) + 1, h = (v.texSize >> 16) + 1;
        bool glass = false;
        if (w >= 128 && h >= 128 && atlasW == 256)
        {
            double r = 0, g = 0, b = 0;
            int n = 0;
            for (uint32_t y = 0; y < h; y += 8)
                for (uint32_t x = 0; x < w; x += 8)
                {
                    const uint32_t addr = v.texBase + y * 256 + x;
                    const size_t o = (size_t(addr >> 8) * atlasW + (addr & 255u)) * 4;
                    if ((addr >> 8) >= atlasH || o + 3 >= atlas.size()) continue;
                    r += atlas[o];
                    g += atlas[o + 1];
                    b += atlas[o + 2];
                    ++n;
                }
            if (n > 0)
            {
                r /= n;
                g /= n;
                b /= n;
                glass = b > 1.25 * r && b > g && b > 90.0;
            }
        }
        glassCache.emplace(key, glass);
        return glass;
    };

    size_t totalTris = 0;
    for (DamageModelDesc& desc : models)
    {
        Model m;
        m.firstVertex = static_cast<uint32_t>(vertices.size());
        if (desc.body.indexCount < 3)
        {
            models_.push_back(std::move(m));
            continue;
        }

        // The glass faces right after the body's (their own draw, feat/cockpit) belong to the same
        // shell: dented, cracked and welded with it. Their polygons are tessellated last, so that
        // they keep a range of their own after the body's.
        const bool glassJoined =
            desc.glass.indexCount >= 3 && desc.glass.indexStart == desc.body.indexStart + desc.body.indexCount;
        const MeshRange shell{desc.body.indexStart, desc.body.indexCount + (glassJoined ? desc.glass.indexCount : 0u)};

        // Original body polygons, and copies of their vertices (body first, then lamps).
        const EdgeStats edgesBefore = MeasureEdges(vertices, &indices[shell.indexStart], shell.indexCount);
        uint32_t polyCount = 0;
        const std::vector<uint32_t> polyOfTri = GroupPolygons(indices, shell, polyCount);
        const uint32_t bodyTris = shell.indexCount / 3;
        std::vector<std::vector<uint32_t>> polyTris(polyCount);
        for (uint32_t t = 0; t < bodyTris; ++t) polyTris[polyOfTri[t]].push_back(t);
        std::vector<uint8_t> glassPoly(polyCount, 0);
        if (glassJoined)
            for (uint32_t t = desc.body.indexCount / 3; t < bodyTris; ++t) glassPoly[polyOfTri[t]] = 1;
        std::vector<uint32_t> polyOrder;
        polyOrder.reserve(polyCount);
        for (uint8_t pass = 0; pass < 2; ++pass)
            for (uint32_t p = 0; p < polyCount; ++p)
                if (glassPoly[p] == pass) polyOrder.push_back(p);
        uint32_t glassTriStart = UINT32_MAX; // first tessellated triangle of the glass polygons

        std::unordered_map<uint32_t, uint32_t> remap;
        auto copy = [&](uint32_t src) {
            auto it = remap.find(src);
            if (it != remap.end()) return it->second;
            const uint32_t idx = static_cast<uint32_t>(vertices.size());
            const Vertex v = vertices[src];
            vertices.push_back(v);
            remap.emplace(src, idx);
            return idx;
        };

        Tessellator tess{vertices, kMaxEdge * kMaxEdge, {}, {}};
        m.polygons.resize(polyCount);
        for (uint32_t p : polyOrder)
        {
            Polygon& poly = m.polygons[p];
            poly.triStart = static_cast<uint32_t>(tess.out.size() / 3);
            if (glassPoly[p] && glassTriStart == UINT32_MAX) glassTriStart = poly.triStart;
            XMFLOAT3 centroid = {}, normal = {};
            float area = 0.0f;
            poly.lo = XMFLOAT3(1e9f, 1e9f, 1e9f);
            poly.hi = XMFLOAT3(-1e9f, -1e9f, -1e9f);
            for (uint32_t t : polyTris[p])
            {
                const uint32_t* i = &indices[shell.indexStart + t * 3];
                const XMFLOAT3 a = vertices[i[0]].pos, b = vertices[i[1]].pos, c = vertices[i[2]].pos;
                // Tag 6 is an exterior accessory. Do not locate later dents on a missing mirror.
                if (IsExteriorAccessory(vertices[i[0]]))
                    poly.accessory = true;
                else
                    m.rayTris.insert(m.rayTris.end(), {a, b, c});
                const XMFLOAT3 n = Cross(Sub(b, a), Sub(c, a));
                const float ta = 0.5f * Length(n);
                area += ta;
                normal = Add(normal, n);
                centroid = Add(centroid, Mul(Add(Add(a, b), c), ta / 3.0f));
                for (const XMFLOAT3& q : {a, b, c})
                {
                    poly.lo = XMFLOAT3(std::min(poly.lo.x, q.x), std::min(poly.lo.y, q.y), std::min(poly.lo.z, q.z));
                    poly.hi = XMFLOAT3(std::max(poly.hi.x, q.x), std::max(poly.hi.y, q.y), std::max(poly.hi.z, q.z));
                }
                poly.glass = poly.glass || isGlass(vertices[i[0]]);
                poly.liner |= (vertices[i[0]].pattern >> kSurfaceTagShift) == kCarMatteSurfaceTag;
                const uint32_t a2 = copy(i[0]), b2 = copy(i[1]), c2 = copy(i[2]);
                tess.Split(a2, b2, c2);
            }
            poly.area = area;
            poly.centroid = area > 0.0f ? Mul(centroid, 1.0f / area) : vertices[indices[shell.indexStart]].pos;
            poly.outward = Normalize(normal);
            poly.triCount = static_cast<uint32_t>(tess.out.size() / 3) - poly.triStart;
        }
        m.bodyTris = static_cast<uint32_t>(tess.out.size() / 3);
        m.bodyVertices = static_cast<uint32_t>(vertices.size()) - m.firstVertex;

        // Lit lamp faces: tessellated the same way (they lie on body faces and must follow the
        // dents), grouped into lamp units that break independently.
        std::vector<uint32_t> lampUnitOfTri;
        std::vector<XMFLOAT3> lampTris;
        uint32_t lampUnits = 0;
        if (desc.lamps.indexCount >= 3)
        {
            const std::vector<uint32_t> unitOfTri = GroupPolygons(indices, desc.lamps, lampUnits);
            m.lampCentre.assign(lampUnits, XMFLOAT3(0, 0, 0));
            std::vector<float> weight(lampUnits, 0.0f);
            remap.clear();
            for (uint32_t t = 0; t < desc.lamps.indexCount / 3; ++t)
            {
                const uint32_t* i = &indices[desc.lamps.indexStart + t * 3];
                const XMFLOAT3 a = vertices[i[0]].pos, b = vertices[i[1]].pos, c = vertices[i[2]].pos;
                lampTris.insert(lampTris.end(), {a, b, c});
                const float ta = 0.5f * Length(Cross(Sub(b, a), Sub(c, a))) + 1e-6f;
                m.lampCentre[unitOfTri[t]] = Add(m.lampCentre[unitOfTri[t]], Mul(Add(Add(a, b), c), ta / 3.0f));
                weight[unitOfTri[t]] += ta;
                const size_t before = tess.out.size();
                tess.Split(copy(i[0]), copy(i[1]), copy(i[2]));
                for (size_t k = before; k < tess.out.size(); k += 3) lampUnitOfTri.push_back(unitOfTri[t]);
            }
            for (uint32_t u = 0; u < lampUnits; ++u) m.lampCentre[u] = Mul(m.lampCentre[u], 1.0f / weight[u]);
        }
        m.vertexCount = static_cast<uint32_t>(vertices.size()) - m.firstVertex;

        // Index ranges in the scene's buffer.
        m.body.indexStart = static_cast<uint32_t>(indices.size());
        m.body.indexCount = m.bodyTris * 3;
        indices.insert(indices.end(), tess.out.begin(), tess.out.begin() + m.body.indexCount);
        m.lamps.indexStart = static_cast<uint32_t>(indices.size());
        m.lamps.indexCount = static_cast<uint32_t>(tess.out.size()) - m.body.indexCount;
        indices.insert(indices.end(), tess.out.begin() + m.body.indexCount, tess.out.end());
        m.tris.resize(tess.out.size());
        for (size_t k = 0; k < tess.out.size(); ++k) m.tris[k] = tess.out[k] - m.firstVertex;
        if (std::any_of(m.polygons.begin(), m.polygons.end(), [](const Polygon& p) { return p.accessory; }))
            PrepareMirrors(m, vertices, indices);
        totalTris += tess.out.size() / 3;
        m.triColor.resize(tess.out.size() / 3);
        for (size_t k = 0; k + 2 < tess.out.size(); k += 3)
            m.triColor[k / 3] = TriangleColor(vertices[tess.out[k]], vertices[tess.out[k + 1]], vertices[tess.out[k + 2]],
                                              atlas, atlasW, atlasH);

        // Statistics: triangles, and the open / non-manifold edges before and after (a
        // conforming split leaves the open-edge length unchanged: no cracks were added).
        const EdgeStats edgesAfter = MeasureEdges(vertices, tess.out.data(), m.body.indexCount);
        DamageModelStats& st = m.stats;
        st.bodyTrisBefore = shell.indexCount / 3;
        st.bodyTrisAfter = m.bodyTris;
        st.lampTrisBefore = desc.lamps.indexCount / 3;
        st.lampTrisAfter = m.lamps.indexCount / 3;
        st.vertices = m.vertexCount;
        st.polygons = polyCount;
        st.lampUnits = lampUnits;
        st.openEdgesBefore = edgesBefore.open;
        st.openEdgesAfter = edgesAfter.open;
        st.openLengthBefore = edgesBefore.openLength;
        st.openLengthAfter = edgesAfter.openLength;
        st.nonManifoldBefore = edgesBefore.nonManifold;
        st.nonManifoldAfter = edgesAfter.nonManifold;
        st.maxEdgeBefore = edgesBefore.maxEdge;
        st.maxEdgeAfter = edgesAfter.maxEdge;

        // Per-vertex data.
        const uint32_t n = m.vertexCount;
        m.rest.resize(n);
        m.restNormal.resize(n);
        m.restFaceNormal.assign(n, XMFLOAT3(0, 0, 0));
        m.restFaceSum.assign(n, XMFLOAT3(0, 0, 0));
        m.glass.assign(n, 0);
        m.lamp.assign(n, -1);
        m.lit.assign(n, 0);
        m.vertexPolygon.assign(m.bodyVertices, -1);
        m.weld.resize(n);
        m.weldRest.clear();
        m.lo = XMFLOAT3(1e9f, 1e9f, 1e9f);
        m.hi = XMFLOAT3(-1e9f, -1e9f, -1e9f);
        std::unordered_map<std::array<uint32_t, 3>, uint32_t, PositionHash> weldIds;
        for (uint32_t v = 0; v < n; ++v)
        {
            const Vertex& src = vertices[m.firstVertex + v];
            m.rest[v] = src.pos;
            m.restNormal[v] = Normalize(src.normal, XMFLOAT3(0, 1, 0));
            if (v < m.bodyVertices)
            {
                m.lo = XMFLOAT3(std::min(m.lo.x, src.pos.x), std::min(m.lo.y, src.pos.y), std::min(m.lo.z, src.pos.z));
                m.hi = XMFLOAT3(std::max(m.hi.x, src.pos.x), std::max(m.hi.y, src.pos.y), std::max(m.hi.z, src.pos.z));
            }
            // Welded id: every vertex at this exact position (corners of other polygons, the lit
            // lamp faces over the body) gets the same displacement, so the deformed body stays
            // watertight whatever the dents do.
            std::array<uint32_t, 3> key;
            std::memcpy(key.data(), &src.pos, 12);
            auto it = weldIds.find(key);
            if (it == weldIds.end())
            {
                it = weldIds.emplace(key, static_cast<uint32_t>(m.weldRest.size())).first;
                m.weldRest.push_back(src.pos);
            }
            m.weld[v] = it->second;
        }
        // Crumple noise per welded position: depth factor (two octaves) and a buckling direction.
        // Gentle gradients: a displacement that changes faster than the surface spacing folds
        // faces over (hidden by back-face culling: holes).
        m.noise.resize(m.weldRest.size());
        for (size_t w = 0; w < m.weldRest.size(); ++w)
        {
            const XMFLOAT3 p = m.weldRest[w];
            const float n1 = ValueNoise(Mul(p, 2.4f), 11), n2 = ValueNoise(Mul(p, 5.0f), 12);
            const float depth = 0.75f + 0.5f * (0.75f * n1 + 0.25f * n2);
            const XMFLOAT3 q = Add(Mul(p, 3.0f), XMFLOAT3(3.1f, 1.7f, 5.3f));
            const float ridge = 1.0f - std::fabs(2.0f * ValueNoise(Mul(p, 3.7f), 16) - 1.0f);
            m.noise[w] = XMFLOAT4((ValueNoise(q, 13) * 2.0f - 1.0f) * (0.4f + 0.6f * ridge),
                                  (ValueNoise(q, 14) * 2.0f - 1.0f) * (0.4f + 0.6f * ridge),
                                  (ValueNoise(q, 15) * 2.0f - 1.0f) * (0.4f + 0.6f * ridge), depth);
        }
        m.restTriNormal.resize(m.tris.size() / 3);
        for (size_t k = 0; k + 2 < m.tris.size(); k += 3)
        {
            const uint32_t a = m.tris[k], b = m.tris[k + 1], c = m.tris[k + 2];
            const XMFLOAT3 fn = Cross(Sub(m.rest[b], m.rest[a]), Sub(m.rest[c], m.rest[a]));
            m.restTriNormal[k / 3] = fn;
            for (uint32_t v : {a, b, c}) m.restFaceSum[v] = Add(m.restFaceSum[v], fn);
        }
        for (uint32_t v = 0; v < n; ++v) m.restFaceNormal[v] = Normalize(m.restFaceSum[v], XMFLOAT3(0, 0, 0));
        st.weldedVertices = static_cast<uint32_t>(m.weldRest.size());

        // Polygons: outward normal (away from the body centre), glass and lamp faces.
        const XMFLOAT3 centre = Mul(Add(m.lo, m.hi), 0.5f);
        for (uint32_t p = 0; p < polyCount; ++p)
        {
            Polygon& poly = m.polygons[p];
            if (Dot(poly.outward, Sub(poly.centroid, centre)) < 0.0f) poly.outward = Mul(poly.outward, -1.0f);
            // Body lamp face: lies under a lit lamp face; it belongs to the nearest lamp unit.
            bool underLamp = false;
            for (size_t k = 0; k + 2 < lampTris.size() && !underLamp; k += 3)
                underLamp = OnTriangle(poly.centroid, lampTris[k], lampTris[k + 1], lampTris[k + 2], 0.02f);
            int lampUnit = -1;
            if (underLamp)
            {
                float best = 1e9f;
                for (uint32_t u = 0; u < lampUnits; ++u)
                {
                    const float d = Length(Sub(m.lampCentre[u], poly.centroid));
                    if (d < best)
                    {
                        best = d;
                        lampUnit = static_cast<int>(u);
                    }
                }
            }
            for (uint32_t t = poly.triStart; t < poly.triStart + poly.triCount; ++t)
                for (int k = 0; k < 3; ++k)
                {
                    const uint32_t v = m.tris[t * 3 + k];
                    m.vertexPolygon[v] = static_cast<int32_t>(p);
                    m.glass[v] = poly.glass ? 1 : 0;
                    if (lampUnit >= 0) m.lamp[v] = static_cast<int16_t>(lampUnit);
                }
        }
        for (size_t t = 0; t < lampUnitOfTri.size(); ++t)
            for (int k = 0; k < 3; ++k)
            {
                const uint32_t v = m.tris[(m.bodyTris + t) * 3 + k];
                m.lamp[v] = static_cast<int16_t>(lampUnitOfTri[t]);
                m.lit[v] = 1;
            }

        if (destruction_ && !desc.lenses.empty())
        {
            // Painted headlamps have no overlay. The rear overlay can also
            // span both sides, or be exhaust glow. Use the same individual
            // lenses that the lighting pass found on the undeformed shell.
            m.lampCentre.clear();
            for (const auto& lens : desc.lenses) m.lampCentre.push_back(lens.centre);
            st.lampUnits = static_cast<uint32_t>(desc.lenses.size());
            for (uint32_t v = 0; v < n; ++v)
            {
                m.lamp[v] = -1;
                float nearest = 1e9f;
                for (size_t u = 0; u < desc.lenses.size(); ++u)
                {
                    const auto& lens = desc.lenses[u];
                    if (m.lit[v] && !lens.rear) continue;
                    auto offset = Sub(m.rest[v], lens.centre);
                    offset.y *= 1.5f;
                    const float distance = Length(offset);
                    if (distance >= nearest || (!m.lit[v] && distance > 1.25f * lens.radius + 0.11f)) continue;
                    m.lamp[v] = static_cast<int16_t>(u);
                    nearest = distance;
                }
            }
        }

        if (destruction_) PreparePanes(m, centre);
        float glassBack = m.lo.z;
        if (glassJoined)
            for (uint32_t j = 0; j < desc.glass.indexCount; ++j)
                glassBack = std::max(glassBack, vertices[indices[desc.glass.indexStart + j]].pos.z);
        m.smokeOutlet = SmokeOutlet(m.lo, m.hi, glassBack, desc.wheels, m.rayTris);

        // Wheels: mesh bounds for debris.
        for (const DamageModelDesc::Wheel& w : desc.wheels)
        {
            Model::Wheel mw;
            mw.mesh = w.mesh;
            mw.offset = w.offset;
            mw.hub = w.hub;
            mw.meshLo = XMFLOAT3(1e9f, 1e9f, 1e9f);
            mw.meshHi = XMFLOAT3(-1e9f, -1e9f, -1e9f);
            for (uint32_t k = 0; k < w.mesh.indexCount; ++k)
            {
                const XMFLOAT3 p = vertices[indices[w.mesh.indexStart + k]].pos;
                mw.meshLo = XMFLOAT3(std::min(mw.meshLo.x, p.x), std::min(mw.meshLo.y, p.y), std::min(mw.meshLo.z, p.z));
                mw.meshHi = XMFLOAT3(std::max(mw.meshHi.x, p.x), std::max(mw.meshHi.y, p.y), std::max(mw.meshHi.z, p.z));
            }
            m.wheels.push_back(mw);
        }

        // The draws: the body, then its glass (the tail of the shell's triangles), apart.
        const uint32_t bodyOnly = std::min(glassTriStart, m.bodyTris);
        // Ray tracing must use the exact draw ranges too. The full shell
        // still shares the same records, polygon offsets and triangle count.
        m.body.indexCount = bodyOnly * 3;
        m.glassMesh = MeshRange{m.body.indexStart + m.body.indexCount, (m.bodyTris - bodyOnly) * 3};
        desc.body = m.body;
        desc.glass = m.glassMesh;
        if (desc.lamps.indexCount > 0) desc.lamps = m.lamps;
        for (uint32_t v = 0; v < m.vertexCount; ++v)
        {
            st.glassVertices += m.glass[v];
            st.lampVertices += m.lamp[v] >= 0 ? 1 : 0;
        }
        st.lo = m.lo;
        st.hi = m.hi;
        models_.push_back(std::move(m));
    }
    size_t glassVerts = 0, lampVerts = 0;
    for (size_t k = 0; k < models_.size(); ++k)
    {
        const DamageModelStats& st = models_[k].stats;
        glassVerts += st.glassVertices;
        lampVerts += st.lampVertices;
        LogInfo("Car damage: model %zu body %u -> %u triangles, lamps %u -> %u, %u vertices, %u polygons, %u lamp units; "
                "open edges %u (%.2f m) -> %u (%.2f m), non-manifold %u -> %u, longest edge %.2f -> %.2f m",
                k, st.bodyTrisBefore, st.bodyTrisAfter, st.lampTrisBefore, st.lampTrisAfter, st.vertices, st.polygons,
                st.lampUnits, st.openEdgesBefore, st.openLengthBefore, st.openEdgesAfter, st.openLengthAfter,
                st.nonManifoldBefore, st.nonManifoldAfter, st.maxEdgeBefore, st.maxEdgeAfter);
    }
    LogInfo("Car damage: %zu models re-tessellated to %zu triangles (edges <= %.2f m), %zu glass and %zu lamp vertices",
            models_.size(), totalTris, kMaxEdge, glassVerts, lampVerts);
    chips_ = {};
    if (destruction_) chips_ = destruction::AddGlassChips(vertices, indices);
}

void CarDamage::SetGround(const std::vector<std::vector<XMFLOAT3>>& lines)
{
    float x0 = 1e30f, z0 = 1e30f, x1 = -1e30f, z1 = -1e30f;
    for (const auto& line : lines)
        for (const XMFLOAT3& p : line)
        {
            x0 = std::min(x0, p.x);
            z0 = std::min(z0, p.z);
            x1 = std::max(x1, p.x);
            z1 = std::max(z1, p.z);
        }
    groundCells_.clear();
    groundW_ = groundH_ = 0;
    if (x1 < x0) return;
    groundX0_ = x0;
    groundZ0_ = z0;
    groundW_ = std::min(4096, int((x1 - x0) / kGroundCell) + 1);
    groundH_ = std::min(4096, int((z1 - z0) / kGroundCell) + 1);
    groundCells_.resize(size_t(groundW_) * groundH_);
    for (const auto& line : lines)
        for (const XMFLOAT3& p : line)
        {
            const int cx = std::min(groundW_ - 1, int((p.x - x0) / kGroundCell));
            const int cz = std::min(groundH_ - 1, int((p.z - z0) / kGroundCell));
            groundCells_[size_t(cz) * groundW_ + cx].push_back(p);
        }
}

float CarDamage::GroundHeight(const XMFLOAT3& p, float fallback) const
{
    if (groundW_ == 0) return fallback;
    const int cx = int((p.x - groundX0_) / kGroundCell), cz = int((p.z - groundZ0_) / kGroundCell);
    float best = 1e30f, y = fallback;
    for (int dz = -1; dz <= 1; ++dz)
        for (int dx = -1; dx <= 1; ++dx)
        {
            const int x = cx + dx, z = cz + dz;
            if (x < 0 || z < 0 || x >= groundW_ || z >= groundH_) continue;
            for (const XMFLOAT3& q : groundCells_[size_t(z) * groundW_ + x])
            {
                // Horizontal distance, with the height difference to the fallback level
                // penalised (overpasses above a lower road).
                const float hx = q.x - p.x, hz = q.z - p.z, hy = q.y - fallback;
                const float d = hx * hx + hz * hz + 4.0f * hy * hy;
                if (d < best)
                {
                    best = d;
                    y = q.y;
                }
            }
        }
    return best < 40.0f * 40.0f ? y : fallback;
}

void CarDamage::SetCars(size_t count)
{
    for (Debris& d : debris_) d.active = false;
    time_ = -1.0;
    if (destruction_) spawnCounter_ = 0;
    cars_.assign(count, Car{});
    set_.instances.clear();
    set_.vertices.clear();
    if (models_.empty()) return;
    for (size_t k = 0; k < count; ++k)
    {
        const Model& m = ModelOf(k);
        DeformInstance inst;
        inst.offset = static_cast<uint32_t>(set_.vertices.size());
        inst.firstVertex = m.firstVertex;
        inst.vertexCount = m.vertexCount;
        inst.blasMesh = m.body;
        inst.blasGlass = m.glassMesh;
        inst.version = 1;
        set_.instances.push_back(inst);
        for (uint32_t v = 0; v < m.vertexCount; ++v)
        {
            DeformVertex r;
            r.pos = r.prevPos = m.rest[v];
            r.normal = m.restNormal[v];
            r.damage = Pack(0, 0, 0, m.glass[v] ? 1u : 0u);
            set_.vertices.push_back(r);
        }
    }
}

void CarDamage::RepairAll()
{
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        if (!cars_[k].damaged)
        {
            cars_[k] = Car{}; // jet scorch: heat that left no mark yet (its records are the rest ones)
            continue;
        }
        cars_[k] = Car{};
        const Model& m = ModelOf(k);
        DeformInstance& inst = set_.instances[k];
        for (uint32_t v = 0; v < m.vertexCount; ++v)
        {
            DeformVertex& r = set_.vertices[inst.offset + v];
            r.pos = r.prevPos = m.rest[v];
            r.normal = m.restNormal[v];
            r.damage = Pack(0, 0, 0, m.glass[v] ? 1u : 0u);
        }
        ++inst.version;
    }
    for (Debris& d : debris_) d.active = false;
    if (destruction_) spawnCounter_ = 0;
    time_ = -1.0;
}

// =============================================================================================
// Contacts -> damage
// =============================================================================================

void CarDamage::MarkDamaged(size_t car)
{
    Car& c = cars_[car];
    if (c.damaged) return;
    const Model& m = ModelOf(car);
    c.damaged = true;
    c.scuff.assign(m.vertexCount, 0.0f);
    c.crack.assign(m.vertexCount, 0.0f);
    c.lampBroken.assign(m.lampCentre.size(), 0);
    c.fractures.assign(m.panes.size(), 0);
    c.torn.assign(m.polygons.size(), 0);
}

XMFLOAT3 CarDamage::SurfacePoint(const Model& m, XMFLOAT3 p, XMFLOAT3 dir) const
{
    // Contacts from the planar collision step carry no meaningful height: keep the point
    // between the sills and the belt line.
    const float h = m.hi.y - m.lo.y;
    p.y = Clamp(p.y, m.lo.y + 0.2f * h, m.hi.y - 0.3f * h);
    const XMFLOAT3 centre = XMFLOAT3((m.lo.x + m.hi.x) * 0.5f, p.y, (m.lo.z + m.hi.z) * 0.5f);
    for (float pull : {0.0f, 0.35f, 0.7f})
    {
        // Retry closer to the car's axis (seen along dir) when the ray misses the shape.
        const XMFLOAT3 off = Sub(p, centre);
        const XMFLOAT3 perp = Sub(off, Mul(dir, Dot(off, dir)));
        const XMFLOAT3 q = Sub(p, Mul(perp, pull));
        const XMFLOAT3 o = Sub(q, Mul(dir, 12.0f));
        float best = 1e30f;
        for (size_t k = 0; k + 2 < m.rayTris.size(); k += 3)
        {
            float t;
            if (RayTriangle(o, dir, m.rayTris[k], m.rayTris[k + 1], m.rayTris[k + 2], t) && t < best) best = t;
        }
        if (best < 1e29f) return Add(o, Mul(dir, best));
    }
    // Fallback: where the ray enters the bounding box.
    const XMFLOAT3 o = Sub(p, Mul(dir, 12.0f));
    float t0 = 0.0f, t1 = 1e30f;
    const float os[3] = {o.x, o.y, o.z}, ds[3] = {dir.x, dir.y, dir.z};
    const float los[3] = {m.lo.x, m.lo.y, m.lo.z}, his[3] = {m.hi.x, m.hi.y, m.hi.z};
    for (int a = 0; a < 3; ++a)
    {
        if (std::fabs(ds[a]) < 1e-8f) continue;
        float ta = (los[a] - os[a]) / ds[a], tb = (his[a] - os[a]) / ds[a];
        if (ta > tb) std::swap(ta, tb);
        t0 = std::max(t0, ta);
        t1 = std::min(t1, tb);
    }
    if (t0 <= t1) return Add(o, Mul(dir, t0));
    return XMFLOAT3(Clamp(p.x, m.lo.x, m.hi.x), p.y, Clamp(p.z, m.lo.z, m.hi.z));
}

void CarDamage::Apply(const std::vector<ContactEvent>& events, const std::vector<DamageCarPose>& poses, double time,
                      ContactScope scope)
{
    if (!Ready()) return;
    auto applyOne = [&](size_t car, const XMFLOAT3& worldPos, const XMFLOAT3& worldNormal, const ContactEvent& e) {
        if (car >= cars_.size() || car >= poses.size()) return;
        const XMMATRIX world = XMLoadFloat4x4(&poses[car].body);
        XMVECTOR det;
        const XMMATRIX inv = XMMatrixInverse(&det, world);
        XMFLOAT3 p, dir;
        XMStoreFloat3(&p, XMVector3TransformCoord(XMLoadFloat3(&worldPos), inv));
        XMStoreFloat3(&dir, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&worldNormal), inv)));
        if (Length(dir) < 0.5f || XMVectorGetX(det) == 0.0f || ModelOf(car).vertexCount == 0)
        {
            ++counters_.ignored;
            return;
        }
        if (e.type == 0 || e.type == 1) MirrorImpact(car, p, dir, e.relSpeed, poses[car]);
        if (scope == ContactScope::MirrorsOnly) return;
        const float severity = std::max(e.relSpeed, std::fabs(e.impulse));
        if (e.type == 2 || severity < kMinSeverity) Scrape(car, p, dir, kScrapePerEvent);
        else Impact(car, p, dir, severity, e.type, poses[car], time);
    };
    for (const ContactEvent& e : events)
    {
        applyOne(e.carA, e.position, e.normal, e);
        // Car-car contacts: the physics step reports one event per car; a single event (no
        // mirrored one for the other car) damages both.
        if (e.carB < cars_.size() && e.carB != e.carA)
        {
            bool mirrored = false;
            for (const ContactEvent& f : events) mirrored |= f.carA == e.carB && f.carB == e.carA;
            if (!mirrored) applyOne(e.carB, e.position, XMFLOAT3(-e.normal.x, -e.normal.y, -e.normal.z), e);
        }
    }
}

void CarDamage::MirrorImpact(size_t car, XMFLOAT3 p, XMFLOAT3 dir, float closing, const DamageCarPose& pose)
{
    const size_t side = p.x > 0.0f;
    const auto& mirror = ModelOf(car).mirrors[side];
    Car& c = cars_[car];
    if (!mirror.mesh.indexCount || c.mirrorGone[side]) return;

    // Contacts are planar and the solver uses the chassis, which excludes mirrors.
    // Allow a small footprint margin for that offset and motion between substeps.
    constexpr float margin = 0.30f;
    const float outward = side ? 1.0f : -1.0f;
    const float lateral = -outward * dir.x;
    if (lateral < 0.71f || lateral * closing < kLampSeverity ||
        p.x < mirror.lo.x - margin || p.x > mirror.hi.x + margin ||
        p.z < mirror.lo.z - margin || p.z > mirror.hi.z + margin) return;

    const XMMATRIX body = XMLoadFloat4x4(&pose.body);
    XMFLOAT3 kick;
    XMStoreFloat3(&kick, XMVector3TransformNormal(XMVectorSet(outward * 2.0f, 1.5f, 1.0f, 0), body));
    const XMFLOAT3 pivot = Mul(Add(mirror.lo, mirror.hi), 0.5f);
    if (destruction_)
    {
        kick = Mul(kick, Clamp(lateral * closing / 12.0f, 0.5f, 2.0f));
        if (!Release(car, mirror.mesh, pivot, mirror.lo, mirror.hi, pose, p, kick, 0)) return;
    }
    else
        SpawnDebris(mirror.mesh, pivot, mirror.lo, mirror.hi, body, pose.velocity, kick, spawnCounter_++);
    MarkDamaged(car);
    c.mirrorGone[side] = true;
    c.dirty = true;
}

void CarDamage::Scrape(size_t car, XMFLOAT3 p, XMFLOAT3 dir, float amount)
{
    MarkDamaged(car);
    Car& c = cars_[car];
    const Model& m = ModelOf(car);
    const XMFLOAT3 s = SurfacePoint(m, p, dir);
    ++c.scrapes;
    ++counters_.scrapes;
    constexpr float kRadius = 0.45f;
    for (uint32_t v = 0; v < m.bodyVertices; ++v)
    {
        const float d = Length(Sub(m.rest[v], s));
        if (d < kRadius) c.scuff[v] = std::min(1.0f, c.scuff[v] + amount * (1.0f - d / kRadius));
    }
    c.dirty = true;
}

void CarDamage::Impact(size_t car, XMFLOAT3 p, XMFLOAT3 dir, float severity, uint32_t type,
                       const DamageCarPose& pose, double time)
{
    MarkDamaged(car);
    Car& c = cars_[car];
    const Model& m = ModelOf(car);
    const XMFLOAT3 s = SurfacePoint(m, p, dir);
    const float depth = Clamp(kDepthPerMs * (severity - 1.5f), 0.005f, kMaxDepth);
    const float radius = std::max(Clamp(0.35f + 0.018f * severity, 0.35f, 1.05f), depth / kMaxSlope);
    const bool heavy = severity >= kHeavySeverity;
    const float t = static_cast<float>(time);

    // Dent: merge with a close one pushed the same way, else add (or merge with the nearest when
    // the list is full).
    int merge = -1, nearestDent = -1;
    float nearest = 1e30f;
    for (size_t k = 0; k < c.dents.size(); ++k)
    {
        const Dent& d = c.dents[k];
        const float dist = Length(Sub(d.centre, s));
        if (Dot(d.dir, dir) > 0.6f && dist < 0.4f * std::max(radius, d.radius)) merge = static_cast<int>(k);
        if (dist < nearest)
        {
            nearest = dist;
            nearestDent = static_cast<int>(k);
        }
    }
    if (merge < 0 && c.dents.size() >= kMaxDents) merge = nearestDent;
    float gain = depth; // added depth (damage level)
    if (merge >= 0)
    {
        Dent& d = c.dents[merge];
        const float grown = Smoothstep((t - d.t0) / kGrowTime);
        const float oldTo = d.to;
        d.from = d.from + (d.to - d.from) * grown;
        if (t - d.t0 < kRepeatWindow)
            d.to = std::max(d.to, depth); // the same crash reported over several steps: no stacking
        else
            d.to = std::min(kMaxDepth * 1.15f, std::sqrt(d.to * d.to + depth * depth));
        gain = std::max(0.0f, d.to - oldTo);
        d.radius = std::max({d.radius, radius, d.to / kMaxSlope});
        d.centre = Lerp(d.centre, s, 0.35f);
        d.dir = Normalize(Lerp(d.dir, dir, 0.35f), dir);
        d.t0 = t;
        ++counters_.merged;
    }
    else
    {
        c.dents.push_back(Dent{s, dir, radius, 0.0f, depth, t});
    }
    ++c.impacts;
    ++counters_.impacts;
    c.maxSeverity = std::max(c.maxSeverity, severity);
    counters_.maxSeverity = std::max(counters_.maxSeverity, severity);
    counters_.maxDepth = std::max(counters_.maxDepth, depth);

    // Paint and glass.
    const auto middle = Mul(Add(m.lo, m.hi), 0.5f);
    std::array<uint32_t, 4> glassHit{kNone, kNone, kNone, kNone};
    const float scuffRadius = radius * 1.3f, crackRadius = radius + 0.7f;
    for (uint32_t v = 0; v < m.bodyVertices; ++v)
    {
        const float d = Length(Sub(m.rest[v], s));
        if (d < scuffRadius)
        {
            const float f = 1.0f - d / scuffRadius;
            c.scuff[v] = std::min(1.0f, c.scuff[v] + f * f * 1.3f * std::min(1.0f, severity / 14.0f));
        }
        if (m.glass[v])
        {
            if (d < crackRadius) c.crack[v] = std::min(1.0f, c.crack[v] + (1.0f - d / crackRadius) * severity / 16.0f);
            if (heavy)
            {
                // Shell flex stresses nearby windows most. A hard nose hit
                // must not shatter the opposite end of the car on its own.
                const float flex = destruction_ ? std::max(0.f, 1.35f - 0.45f * d) : 1.f;
                c.crack[v] = std::min(1.0f, c.crack[v] + 0.3f * flex);
            }
            if (destruction_ && severity >= kLampSeverity && d < crackRadius)
            {
                // A direct blow propagates through the nearby pane. Release
                // chips once at its nearest affected point, never per vertex.
                const auto normal = m.restNormal[v];
                const auto offset = Sub(m.rest[v], middle);
                const int face = std::abs(normal.x) > std::abs(normal.z) ? (offset.x < 0 ? 0 : 1)
                                                                          : (offset.z < 0 ? 2 : 3);
                const float flex = Clamp((severity - kLampSeverity) / 16.f, 0.f, 1.f);
                c.crack[v] = std::min(1.f, c.crack[v] + 0.6f * flex * (1.f - d / crackRadius));
                auto& hit = glassHit[face];
                if (!c.paneBroken[face] && c.crack[v] >= 0.68f &&
                    (hit == kNone || d < Length(Sub(m.rest[hit], s)))) hit = v;
            }
            // The first visible crack fixes the origin. Chip release still
            // uses the original break threshold and the exact struck vertex.
            if (destruction_ && c.crack[v] >= 0.20f && v < m.pane.size())
            {
                const auto id = m.pane[v];
                if (id != kNone && !c.fractures[id]) c.fractures[id] = m.panes[id].Fracture(s);
            }
        }
    }
    for (size_t face = 0; face < glassHit.size(); ++face)
    {
        const auto v = glassHit[face];
        if (v == kNone) continue;
        c.paneBroken[face] = true;
        const auto normal = m.restNormal[v];
        const bool inward = Dot(normal, Sub(m.rest[v], middle)) < 0;
        ScatterGlass(car, pose, m.rest[v], inward ? Mul(normal, -1.f) : normal, 0);
    }

    // Lamps near the impact break (unlit from now on, dark and cracked).
    int lampsBroken = 0;
    if (severity >= kLampSeverity)
        for (size_t u = 0; u < m.lampCentre.size(); ++u)
            if (!c.lampBroken[u] && Length(Sub(m.lampCentre[u], s)) < radius + 0.35f)
            {
                c.lampBroken[u] = 1;
                ++lampsBroken;
                if (destruction_)
                {
                    const auto lamp = m.lampCentre[u];
                    ScatterGlass(car, pose, lamp, Normalize(Sub(lamp, middle)), lamp.z < middle.z ? 1 : 2);
                }
            }

    // Wheels near the impact bend; hard enough, the hub disc comes off.
    const XMMATRIX body = XMLoadFloat4x4(&pose.body);
    int hubs = 0;
    for (size_t w = 0; w < m.wheels.size() && w < c.camber.size(); ++w)
    {
        const Model::Wheel& wh = m.wheels[w];
        const float dist = Length(Sub(wh.offset, s));
        if (severity >= kBendSeverity && dist < 1.4f)
        {
            const float k = (1.0f - dist / 1.4f) * (severity - 8.0f) * 0.006f;
            c.camber[w] = std::min(0.14f, c.camber[w] + k);
            c.wobble[w] = std::min(0.10f, c.wobble[w] + k * 0.8f);
        }
        if (heavy && wh.hub && !c.hubGone[w] && dist < 1.3f && wh.mesh.indexCount > 0)
        {
            const XMMATRIX hubWorld = XMMatrixTranslation(wh.offset.x, wh.offset.y, wh.offset.z) * body;
            const XMFLOAT3 pivot = Mul(Add(wh.meshLo, wh.meshHi), 0.5f);
            XMFLOAT3 kick;
            XMStoreFloat3(&kick, XMVector3TransformNormal(XMLoadFloat3(&dir), body));
            const float side = wh.offset.x >= 0.0f ? 1.0f : -1.0f;
            XMFLOAT3 out;
            XMStoreFloat3(&out, XMVector3TransformNormal(XMVectorSet(side, 0, 0, 0), body));
            kick = Add(Add(Mul(kick, -2.0f), Mul(out, 3.5f)), XMFLOAT3(0, 3.0f, 0));
            if (destruction_)
            {
                if (!pose.hubs[w].valid ||
                    !Release(car, wh.mesh, pivot, wh.meshLo, wh.meshHi, pose, s, kick, 4.f, &pose.hubs[w])) continue;
            }
            else
                SpawnDebris(wh.mesh, pivot, wh.meshLo, wh.meshHi, hubWorld, pose.velocity, kick, spawnCounter_++);
            c.hubGone[w] = true;
            ++hubs;
        }
    }

    // Panels torn off: polygons around the impact facing it lose their skin (dark, pushed in)
    // and a copy flies away.
    int panels = 0;
    if (heavy)
    {
        std::vector<std::pair<float, uint32_t>> candidates;
        for (uint32_t pi = 0; pi < m.polygons.size(); ++pi)
        {
            const Polygon& poly = m.polygons[pi];
            const float dist = Length(Sub(poly.centroid, s));
            if (destruction_ && (poly.liner || poly.triStart * 3 >= m.body.indexCount)) continue;
            if (poly.glass || poly.accessory || c.torn[pi] || poly.area < 0.12f || poly.area > 2.2f ||
                dist > radius * 0.9f) continue;
            if (Dot(poly.outward, dir) > -0.2f) continue; // must face the impact
            candidates.push_back({dist, pi});
        }
        std::sort(candidates.begin(), candidates.end());
        const size_t count = std::min<size_t>(candidates.size(), severity >= 30.0f ? 2 : 1);
        for (size_t k = 0; k < count; ++k)
        {
            const uint32_t pi = candidates[k].second;
            const Polygon& poly = m.polygons[pi];
            MeshRange mesh{m.body.indexStart + poly.triStart * 3, poly.triCount * 3};
            XMFLOAT3 kick;
            XMStoreFloat3(&kick, XMVector3TransformNormal(XMLoadFloat3(&poly.outward), body));
            kick = Add(Mul(kick, 4.0f + 0.05f * severity), XMFLOAT3(0, 3.5f, 0));
            if (destruction_)
            {
                // Thin outer skins leave the crumpled backing visible. Their collision mass
                // scales with area. A small trim piece cannot move a car.
                const float mass = poly.area < 0.2f ? 0.0f : 12.0f * poly.area;
                if (!Release(car, mesh, poly.centroid, poly.lo, poly.hi, pose, s, kick, mass)) break;
            }
            else
                SpawnDebris(mesh, poly.centroid, poly.lo, poly.hi, body, pose.velocity, kick, spawnCounter_++);
            c.torn[pi] = 1;
            ++panels;
        }
    }

    counters_.lampsBroken += lampsBroken;
    counters_.hubsOff += hubs;
    counters_.panelsTorn += panels;
    c.level = std::min(1.0f, c.level + gain / 0.45f + ((heavy && (hubs + panels) > 0) ? 0.25f : 0.0f));
    c.dirty = true;
    if (severity >= 8.0f)
        LogInfo("Damage: car %zu %s %.1f m/s at (%.2f %.2f %.2f), dent %.2f m r %.2f m, level %.2f%s%s%s",
                car, type == 0 ? "car impact" : "impact", severity, s.x, s.y, s.z, depth, radius, c.level,
                lampsBroken ? ", lamps broken" : "", hubs ? ", hub disc off" : "", panels ? ", panel torn off" : "");
}

// =============================================================================================
// Synthetic contacts (--damage-test)
// =============================================================================================

void CarDamage::TestEvents(double from, double to, size_t followCar, const std::vector<DamageCarPose>& poses,
                           std::vector<ContactEvent>& out) const
{
    if (!Ready()) return;
    struct Hit
    {
        float time;
        int car; // -1 = followed car, otherwise a car index offset from it
        XMFLOAT3 at;  // position in the body's bounding box, -1..1 per axis
        XMFLOAT3 dir; // model space, into the car
        float severity;
        uint32_t type;
    };
    const float r = 0.70710678f;
    std::vector<Hit> hits = {
        {1.0f, -1, {0.1f, -0.2f, -1.0f}, {0, 0, 1}, 15.0f, 1},               // front
        {2.2f, -1, {1.0f, -0.1f, 0.15f}, {-1, 0, 0}, 17.0f, 1},              // left side
        {3.4f, -1, {0.45f, -0.05f, 1.0f}, {0, 0, -1}, 14.0f, 1},             // rear left (lamps)
        {4.6f, -1, {-0.85f, -0.25f, -0.75f}, {0.75f, 0, 0.66f}, 34.0f, 1},   // heavy front right
        {6.8f, -1, {-0.3f, -0.1f, 1.0f}, {r * 0.3f, 0, -r * 1.3f}, 27.0f, 1}, // heavy rear
    };
    // A scrape along the right side.
    for (int k = 0; k <= 36; ++k)
        hits.push_back({5.6f + k / 60.0f, -1, {-1.0f, -0.2f, -0.6f + 1.2f * k / 36.0f}, {1, 0, 0}, 1.0f, 2});
    // Single hits on the other cars.
    for (int j = 1; j < static_cast<int>(cars_.size()); ++j)
    {
        const float t = 1.4f + 0.6f * j;
        switch (j % 3)
        {
        case 0: hits.push_back({t, j, {0.3f, -0.2f, -1.0f}, {0, 0, 1}, 12.0f + 3.0f * j, 1}); break;
        case 1: hits.push_back({t, j, {-1.0f, -0.1f, -0.2f}, {1, 0, 0}, 14.0f + 2.0f * j, 0}); break;
        default: hits.push_back({t, j, {-0.4f, -0.1f, 1.0f}, {0, 0, -1}, 12.0f + 3.0f * j, 1}); break;
        }
        if (j == 1) hits.push_back({3.0f, j, {0.9f, -0.2f, -0.8f}, {-r, 0, r}, 30.0f, 1}); // heavy front left
    }

    for (const Hit& h : hits)
    {
        if (!(h.time > from && h.time <= to)) continue;
        const size_t car = h.car < 0 ? followCar : (followCar + size_t(h.car)) % cars_.size();
        if (car >= poses.size()) continue;
        const Model& m = ModelOf(car);
        const XMFLOAT3 c = Mul(Add(m.lo, m.hi), 0.5f), half = Mul(Sub(m.hi, m.lo), 0.5f);
        const XMFLOAT3 local = XMFLOAT3(c.x + half.x * h.at.x, c.y + half.y * h.at.y, c.z + half.z * h.at.z);
        const XMMATRIX body = XMLoadFloat4x4(&poses[car].body);
        ContactEvent e;
        e.carA = static_cast<uint32_t>(car);
        e.carB = 0xFFFFFFFFu;
        XMStoreFloat3(&e.position, XMVector3TransformCoord(XMLoadFloat3(&local), body));
        XMStoreFloat3(&e.normal, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&h.dir), body)));
        e.relSpeed = h.severity;
        e.impulse = h.severity * 0.6f;
        e.type = h.type;
        out.push_back(e);
    }
}

// =============================================================================================
// Deformation
// =============================================================================================

void CarDamage::Update(double time, const std::vector<DamageCarPose>& poses)
{
    (void)poses;
    if (!Ready()) return;
    const float dt = time_ < 0.0 ? 0.0f : static_cast<float>(std::max(0.0, std::min(0.25, time - time_)));
    time_ = time;
    const float t = static_cast<float>(time);
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        Car& c = cars_[k];
        if (!c.damaged) continue;
        bool growing = false;
        for (const Dent& d : c.dents) growing |= t >= d.t0 && t < d.t0 + kGrowTime + 0.02f;
        if (c.dirty || (growing && dt > 0.0f))
        {
            LARGE_INTEGER q0, q1, f;
            QueryPerformanceCounter(&q0);
            Rebuild(k, time);
            QueryPerformanceCounter(&q1);
            QueryPerformanceFrequency(&f);
            const double ms = double(q1.QuadPart - q0.QuadPart) * 1000.0 / double(f.QuadPart);
            counters_.rebuildMs += ms;
            counters_.maxRebuildMs = std::max(counters_.maxRebuildMs, ms);
            ++counters_.rebuilds;
            c.dirty = false;
            c.moving = true;
        }
        else if (c.moving)
        {
            // Settled: the previous positions catch up, motion vectors relative to the car are 0.
            ::DeformInstance& inst = set_.instances[k];
            for (uint32_t v = 0; v < inst.vertexCount; ++v)
                set_.vertices[inst.offset + v].prevPos = set_.vertices[inst.offset + v].pos;
            ++inst.version;
            ++counters_.settles;
            c.moving = false;
        }
    }
    if (!destruction_) StepDebris(dt);
}

void CarDamage::Rebuild(size_t car, double time)
{
    const Model& m = ModelOf(car);
    Car& c = cars_[car];
    DeformInstance& inst = set_.instances[car];
    const float t = static_cast<float>(time);

    struct Active
    {
        XMFLOAT3 centre, dir;
        float r2, invR2, depth;
    };
    std::vector<Active> active;
    for (const Dent& d : c.dents)
    {
        const float grown = Smoothstep((t - d.t0) / kGrowTime);
        const float depth = d.from + (d.to - d.from) * grown;
        if (depth > 1e-4f) active.push_back({d.centre, d.dir, d.radius * d.radius, 1.0f / (d.radius * d.radius), depth});
    }

    const uint32_t n = m.vertexCount;
    if (n == 0) return;
    const size_t welded = m.weldRest.size();

    // Displacement per welded position: pushed in along each impact, with crumple noise (uneven
    // depth, sideways buckling), clamped.
    std::vector<XMFLOAT3>& disp = scratchDisp_;
    std::vector<uint8_t>& moved = scratchMoved_;
    disp.assign(welded, XMFLOAT3(0, 0, 0));
    moved.assign(welded, 0);
    for (size_t w = 0; w < welded; ++w)
    {
        const XMFLOAT3 p = m.weldRest[w];
        const XMFLOAT4 nz = m.noise[w];
        XMFLOAT3 d = {0, 0, 0};
        bool any = false;
        for (const Active& a : active)
        {
            const XMFLOAT3 q = Sub(p, a.centre);
            const float d2 = Dot(q, q);
            if (d2 >= a.r2) continue;
            float f = 1.0f - d2 * a.invR2;
            f *= f;
            const float amt = a.depth * f;
            d = Add(d, Add(Mul(a.dir, amt * nz.w), Mul(XMFLOAT3(nz.x, nz.y, nz.z), amt * kBuckle)));
            any = true;
        }
        if (!any) continue;
        const float len = Length(d);
        if (len > kMaxDisplacement) d = Mul(d, kMaxDisplacement / len);
        disp[w] = d;
        moved[w] = 1;
    }

    // Folds: a body face the dents turned over (it would vanish under back-face culling) gets its
    // corners' displacements evened out, which moves it rigidly; a few passes settle neighbours.
    auto weldPos = [&](uint32_t w) { return Add(m.weldRest[w], disp[w]); };
    std::vector<uint32_t>& candidates = scratchTris_;
    candidates.clear();
    for (uint32_t tri = 0; tri < m.bodyTris; ++tri)
    {
        const uint32_t* tv = &m.tris[tri * 3];
        if (moved[m.weld[tv[0]]] | moved[m.weld[tv[1]]] | moved[m.weld[tv[2]]]) candidates.push_back(tri);
    }
    constexpr int kFoldPasses = 8;
    for (int pass = 0; pass <= kFoldPasses; ++pass)
    {
        uint32_t folds = 0;
        for (uint32_t tri : candidates)
        {
            const uint32_t* tv = &m.tris[tri * 3];
            const uint32_t a = m.weld[tv[0]], b = m.weld[tv[1]], cc = m.weld[tv[2]];
            const XMFLOAT3 pa = weldPos(a), pb = weldPos(b), pc = weldPos(cc);
            const XMFLOAT3 fn = Cross(Sub(pb, pa), Sub(pc, pa));
            const XMFLOAT3& rn = m.restTriNormal[tri];
            const float lr = Length(rn), ld = Length(fn);
            if (lr < 1e-10f || Dot(fn, rn) > kFoldCos * lr * ld) continue;
            ++folds;
            if (pass == kFoldPasses) continue; // only counted
            const XMFLOAT3 mean = Mul(Add(Add(disp[a], disp[b]), disp[cc]), 1.0f / 3.0f);
            disp[a] = mean;
            disp[b] = mean;
            disp[cc] = mean;
        }
        if (pass == kFoldPasses) counters_.foldsLeft += folds;
        else counters_.foldsRelaxed += folds;
        if (folds == 0) break;
    }

    // Vertices: the welded displacement. A torn-off panel stays in place (its skin is shaded as
    // the bare inner structure): moving it apart from its neighbours would open see-through slits.
    std::vector<XMFLOAT3>& pos = scratchPos_;
    std::vector<uint8_t>& vmoved = scratchTouched_;
    pos.resize(n);
    vmoved.assign(n, 0);
    for (uint32_t v = 0; v < n; ++v)
    {
        const uint32_t w = m.weld[v];
        pos[v] = moved[w] ? Add(m.rest[v], disp[w]) : m.rest[v];
        vmoved[v] = moved[w];
    }

    // Normals: deformed face normals, applied as a change to the original vertex normal (keeps
    // the exporter's normals where nothing moved). Only faces with a moved corner are recomputed:
    // the rest sums hold the others.
    std::vector<XMFLOAT3>& acc = scratchAcc_;
    acc = m.restFaceSum;
    std::vector<uint8_t>& touched = scratchFace_;
    touched.assign(n, 0);
    for (size_t k = 0; k + 2 < m.tris.size(); k += 3)
    {
        const uint32_t a = m.tris[k], b = m.tris[k + 1], cc = m.tris[k + 2];
        if (!(vmoved[a] | vmoved[b] | vmoved[cc])) continue;
        const XMFLOAT3 fn = Cross(Sub(pos[b], pos[a]), Sub(pos[cc], pos[a]));
        const XMFLOAT3 delta = Sub(fn, m.restTriNormal[k / 3]);
        acc[a] = Add(acc[a], delta);
        acc[b] = Add(acc[b], delta);
        acc[cc] = Add(acc[cc], delta);
        touched[a] = touched[b] = touched[cc] = 1;
    }

    DeformVertex* rec = &set_.vertices[inst.offset];
    for (uint32_t v = 0; v < n; ++v)
    {
        const XMFLOAT3 rn = m.restNormal[v];
        XMFLOAT3 normal = rn;
        if (touched[v])
        {
            const XMFLOAT3 nd = Normalize(acc[v], XMFLOAT3(0, 0, 0));
            const XMFLOAT3 no = m.restFaceNormal[v];
            const float sign = Dot(rn, no) >= 0.0f ? 1.0f : -1.0f;
            if (Length(nd) > 0.5f && Length(no) > 0.5f) normal = Normalize(Add(rn, Mul(Sub(nd, no), sign)), rn);
        }

        const int lamp = m.lamp[v];
        const bool broken = lamp >= 0 && lamp < static_cast<int>(c.lampBroken.size()) && c.lampBroken[lamp];
        const bool torn = v < m.bodyVertices && m.vertexPolygon[v] >= 0 && c.torn[m.vertexPolygon[v]];
        float crack = c.crack[v], dark = 0.0f;
        if (broken && !m.lit[v])
        {
            dark = destruction_ ? 0.75f : 1.0f;
            crack = std::max(crack, 0.85f);
        }
        // Mild stress without a local fracture origin.
        else if (destruction_ && m.glass[v] && crack > 0) dark = 0.5f;
        // Broken lamps no longer light: their overlay triangles are culled in the vertex shader
        // (every vertex of a lamp unit is flagged, so whole triangles go).
        const uint32_t flags = (m.glass[v] ? kFlagGlass : 0u) | (torn ? kFlagTorn : 0u) |
                               ((broken && m.lit[v]) ? kFlagHidden : 0u) | ScorchBits(c, v); // + jet scorch dose

        DeformVertex& r = rec[v];
        r.prevPos = r.pos;
        r.pos = pos[v];
        r.normal = normal;
        r.damage = Pack(c.scuff[v], crack, dark, flags);
        if (destruction_ && !broken && v < m.pane.size() && m.pane[v] != kNone)
        {
            const auto origin = c.fractures[m.pane[v]];
            if (origin) r.damage = (r.damage & 0xff00ff00u) | origin;
        }
    }
    // The visibility bit removes the attached part in raster and shadow passes. The ray
    // tracer reads positions directly, so collapse every triangle, including the reflector.
    for (size_t side = 0; side < m.mirrors.size(); ++side)
        if (c.mirrorGone[side])
            for (uint32_t v : m.mirrors[side].vertices)
            {
                rec[v].damage |= kFlagHidden << 24;
                rec[v].prevPos = rec[v].pos = m.mirrors[side].lo;
            }
    ++inst.version;
}

// =============================================================================================
// Debris
// =============================================================================================

void CarDamage::SpawnDebris(MeshRange mesh, XMFLOAT3 pivot, XMFLOAT3 lo, XMFLOAT3 hi, FXMMATRIX world,
                            XMFLOAT3 velocity, XMFLOAT3 kick, uint32_t seed)
{
    if (mesh.indexCount == 0) return;
    Debris* slot = nullptr;
    for (size_t i = 0; i < kDebrisSlots; ++i)
        if (!debris_[i].active)
        {
            slot = &debris_[i];
            break;
        }
    if (!slot)
    {
        slot = &debris_[0];
        for (size_t i = 1; i < kDebrisSlots; ++i)
            if (debris_[i].age > slot->age) slot = &debris_[i];
    }
    Debris& d = *slot;
    d = Debris{};
    d.active = true;
    d.mesh = mesh;
    d.pivot = pivot;
    for (int k = 0; k < 8; ++k)
        d.corners[k] = Sub(XMFLOAT3((k & 1) ? hi.x : lo.x, (k & 2) ? hi.y : lo.y, (k & 4) ? hi.z : lo.z), pivot);
    XMVECTOR scale, rot, trans;
    XMMatrixDecompose(&scale, &rot, &trans, world);
    XMStoreFloat4(&d.rot, XMQuaternionNormalize(rot));
    XMStoreFloat3(&d.pos, XMVector3TransformCoord(XMLoadFloat3(&pivot), world));
    d.vel = Add(Mul(velocity, 0.85f), kick);
    const XMFLOAT3 axis = Normalize(XMFLOAT3(Hash01(seed, 1) - 0.5f, Hash01(seed, 2) - 0.5f, Hash01(seed, 3) - 0.5f));
    d.spin = Mul(axis, 5.0f + 8.0f * Hash01(seed, 4));
    d.floor = XMVectorGetY(trans) - 0.5f;
    d.floor = GroundHeight(d.pos, d.floor);
    d.life = 6.0f + 1.5f * Hash01(seed, 5);
    d.fresh = true;
    const XMMATRIX m = XMMatrixTranslation(-pivot.x, -pivot.y, -pivot.z) * XMMatrixRotationQuaternion(XMLoadFloat4(&d.rot)) *
                       XMMatrixTranslation(d.pos.x, d.pos.y, d.pos.z);
    XMStoreFloat4x4(&d.world, m);
    d.prevWorld = d.world;
}

// =============================================================================================
// Destruction only. The simulation owns the contact order, elapsed time and car poses.
// =============================================================================================

void CarDamage::SetDestruction(bool on)
{
    if (destruction_ == on) return;
    RepairAll();
    destruction_ = on;
    spawnCounter_ = 0;
    debrisWorld_ = {};
}

void CarDamage::StepDestruction(const std::vector<ContactEvent>& hits, const std::vector<DamageCarPose>& poses,
                                double time, float dt, float arenaRadius, float floorY, std::vector<XMFLOAT3>& deltaV)
{
    deltaV.assign(poses.size(), XMFLOAT3{});
    if (!destruction_ || !Ready() || poses.size() != cars_.size() || !(dt > 0) || !(time > time_)) return;

    // The poses and hits are at the end of the step. Don't integrate a new
    // part for an extra tick, even when the renderer batches several steps.
    MoveWreckage(dt, arenaRadius, floorY, poses, deltaV);
    if (!hits.empty())
    {
        releaseBounds_.resize(poses.size());
        for (size_t i = 0; i < poses.size(); ++i)
        {
            const auto& model = ModelOf(i);
            auto& box = releaseBounds_[i];
            XMStoreFloat4x4(&box.inverse, XMMatrixInverse(nullptr, XMLoadFloat4x4(&poses[i].body)));
            box.centre = Mul(Add(model.hi, model.lo), 0.5f);
            box.half = Mul(Sub(model.hi, model.lo), 0.5f);
            if (poses[i].halfWidth > 0) box.half.x = poses[i].halfWidth;
            if (poses[i].halfLength > 0) box.half.z = poses[i].halfLength;
        }
        Apply(hits, poses, time);
        releaseBounds_.clear();
    }
    Update(time, poses);
}

void CarDamage::ScatterGlass(size_t car, const DamageCarPose& pose, XMFLOAT3 point, XMFLOAT3 normal, size_t kind)
{
    if (!chips_[kind].indexCount) return;
    const XMMATRIX body = XMLoadFloat4x4(&pose.body);
    const XMFLOAT3 origin{pose.body._41, pose.body._42, pose.body._43};
    XMFLOAT3 centre, out;
    XMStoreFloat3(&centre, XMVector3TransformCoord(XMLoadFloat3(&point), body));
    XMStoreFloat3(&out, XMVector3TransformNormal(XMLoadFloat3(&normal), body));
    const auto side = Normalize(Cross({0, 1, 0}, out), {1, 0, 0});
    const auto half = destruction::kChipHalf;
    // Chips use the same sweeps as trim, with their own slots. A burst
    // spreads across the break instead of starting in one overlapping pile.
    const int count = kind ? 3 : 4;
    for (int j = 0; j < count; ++j)
    {
        const auto free = std::find_if(debris_.begin() + kDebrisSlots, debris_.end(),
                                       [](const Debris& d) { return !d.active; });
        if (free == debris_.end()) return;
        const float across = float(j) - 0.5f * (count - 1);
        const auto pos = Add(centre, Add(Mul(out, 0.06f), Mul(side, 0.105f * across)));
        const XMVECTOR p = XMLoadFloat3(&pos);
        bool blocked = false;
        for (size_t i = 0; i < releaseBounds_.size(); ++i)
        {
            if (i == car) continue;
            const auto& box = releaseBounds_[i];
            const auto local = XMVector3TransformCoord(p, XMLoadFloat4x4(&box.inverse));
            if (XMVector3InBounds(local - XMLoadFloat3(&box.centre), XMLoadFloat3(&box.half)))
            {
                blocked = true;
                break;
            }
        }
        if (blocked) continue;
        ++counters_.chipsOff;
        const uint32_t seed = spawnCounter_++;
        Debris& d = *free;
        d = Debris{};
        d.active = true;
        d.owner = uint32_t(car);
        d.mesh = chips_[kind];
        d.pos = pos;
        d.vel = Add(pose.velocity, Cross(pose.angularVelocity, Sub(pos, origin)));
        d.vel = Add(d.vel, Add(Mul(out, 1.8f + 3.2f * Hash01(seed, 1)), Mul(side, across * 1.7f)));
        d.vel.y += 1.4f + 2.7f * Hash01(seed, 2);
        d.spin = {21.f * Hash01(seed, 3), 9.f, 42.f * (Hash01(seed, 4) - 0.5f)};
        d.radius = Length(half);
        d.floor = origin.y;
        d.life = 1.8f + Hash01(seed, 5);
        for (int k = 0; k < 8; ++k)
            d.corners[k] = {(k & 1) ? half.x : -half.x, (k & 2) ? half.y : -half.y, (k & 4) ? half.z : -half.z};
        const auto rot = XMQuaternionRotationRollPitchYaw(1.2f, std::atan2(out.x, out.z), across);
        XMStoreFloat4(&d.rot, rot);
        XMStoreFloat4x4(&d.world, XMMatrixRotationQuaternion(rot) * XMMatrixTranslationFromVector(p));
        d.prevWorld = d.world;
    }
}

bool CarDamage::Release(size_t car, MeshRange mesh, XMFLOAT3 pivot, XMFLOAT3 lo, XMFLOAT3 hi,
                        const DamageCarPose& pose, XMFLOAT3 impact, XMFLOAT3 kick, float mass,
                        const DamageCarPose::Hub* hub)
{
    // At capacity leave the part attached. Never recycle an airborne or trapped piece.
    const auto end = debris_.begin() + kDebrisSlots;
    auto it = std::find_if(debris_.begin(), end, [](const Debris& d) { return !d.active; });
    if (it == end || !mesh.indexCount) return false;

    const Model& model = ModelOf(car);
    const auto& instance = set_.instances[car];
    const DeformVertex* records = &set_.vertices[instance.offset];
    XMFLOAT3 shift = {};
    if (!hub && mesh.indexStart >= model.body.indexStart &&
        mesh.indexStart + mesh.indexCount <= model.body.indexStart + model.body.indexCount)
    {
        // Keep the centroid on the *current* skin after a prior dent. The
        // detached piece is rigid, so its original chart remains intact.
        const uint32_t first = mesh.indexStart - model.body.indexStart;
        for (uint32_t j = first; j < first + mesh.indexCount; ++j)
        {
            const uint32_t v = model.tris[j];
            shift = Add(shift, Sub(records[v].pos, model.rest[v]));
        }
        shift = Mul(shift, 1.0f / float(mesh.indexCount));
    }
    else if (!hub)
    {
        const auto& mirror = model.mirrors[pivot.x > 0.0f];
        for (uint32_t v : mirror.vertices) shift = Add(shift, Sub(records[v].pos, model.rest[v]));
        if (!mirror.vertices.empty()) shift = Mul(shift, 1.0f / float(mirror.vertices.size()));
    }
    const XMMATRIX body = XMLoadFloat4x4(&pose.body);
    const XMMATRIX attached = hub ? XMLoadFloat4x4(&hub->world) : XMMatrixTranslationFromVector(XMLoadFloat3(&shift)) * body;
    // Two cars can sandwich a panel during contact. A trapped part stays on
    // its source rather than spawning inside a third body or teleporting out.
    const XMVECTOR release = XMVector3TransformCoord(XMLoadFloat3(&pivot), attached);
    for (size_t i = 0; i < releaseBounds_.size(); ++i)
    {
        if (i == car) continue;
        const auto& box = releaseBounds_[i];
        const XMVECTOR local = XMVector3TransformCoord(release, XMLoadFloat4x4(&box.inverse));
        if (XMVector3InBounds(local - XMLoadFloat3(&box.centre), XMLoadFloat3(&box.half))) return false;
    }
    SpawnDebris(mesh, pivot, lo, hi, attached, pose.velocity, kick, spawnCounter_++);
    Debris& d = *it;
    d.owner = uint32_t(car);
    d.mass = mass;
    d.rim = hub != nullptr;
    d.radius = 0.0f;
    for (const XMFLOAT3 r : d.corners) d.radius = std::max(d.radius, Length(r));

    const XMFLOAT3 origin{pose.body._41, pose.body._42, pose.body._43};
    const XMFLOAT3 inherited = Add(pose.velocity, Cross(pose.angularVelocity, Sub(d.pos, origin)));
    d.vel = Add(inherited, kick);
    XMFLOAT3 point;
    XMStoreFloat3(&point, XMVector3TransformCoord(XMLoadFloat3(&impact), body));
    // Angular impulse of the transmitted kick, using a solid bounding
    // sphere for inertia. Restrict its lever to the physical part.
    const XMFLOAT3 lever = Sub(point, d.pos);
    const float inertia = std::max(0.01f, 0.4f * d.radius * d.radius);
    const XMFLOAT3 spin = Mul(Cross(lever, kick), std::min(1.0f, d.radius / std::max(0.001f, Length(lever))) / inertia);
    d.spin = Add(pose.angularVelocity, Mul(spin, std::min(1.0f, 28.0f / std::max(0.001f, Length(spin)))));
    if (hub)
    {
        XMFLOAT3 axle;
        XMStoreFloat3(&axle, XMVectorScale(attached.r[0], hub->rate));
        d.spin = Add(d.spin, axle);
        d.vel = Add(d.vel, Cross(axle, Sub(d.pos, {hub->world._41, hub->world._42, hub->world._43})));
    }
    d.life = mass > 0 ? 14.0f : 5.0f;
    d.floor = origin.y;
    return true;
}

namespace
{
// Sweep a moving point against an oriented box expanded by the piece's
// support on each car axis. Solve for entry over the whole relative step.
struct WreckContact
{
    float time = 2.0f;
    XMFLOAT3 normal = {};
    float depth = 0.0f;
};

bool SweepCar(XMFLOAT3 from, XMFLOAT3 to, const DamageCarPose& pose, XMFLOAT3 extents,
              XMFLOAT3 centre, const std::array<XMFLOAT3, 8>& corners, float dt, WreckContact& hit)
{
    const XMMATRIX body = XMLoadFloat4x4(&pose.body);
    XMFLOAT3 worldCentre;
    XMStoreFloat3(&worldCentre, XMVector3TransformCoord(XMLoadFloat3(&centre), body));
    const XMFLOAT3 a = Sub(Add(from, Mul(pose.velocity, dt)), worldCentre);
    const XMFLOAT3 b = Sub(to, worldCentre);
    float entry = 0, exit = 1, nearest = 1e30f;
    XMFLOAT3 normal{}, inside{};
    const float e[] = {extents.x, extents.y, extents.z};
    for (int i = 0; i < 3; ++i)
    {
        XMFLOAT3 axis;
        XMStoreFloat3(&axis, body.r[i]);
        float lo = -e[i], hi = e[i];
        for (const XMFLOAT3& corner : corners)
        {
            const float p = Dot(corner, axis);
            lo = std::min(lo, -e[i] - p);
            hi = std::max(hi, e[i] - p);
        }
        const float start = Dot(a, axis), end = Dot(b, axis), delta = end - start;
        if ((start < lo && end < lo) || (start > hi && end > hi)) return false;
        if (start - lo < nearest) { nearest = start - lo; inside = Mul(axis, -1.0f); }
        if (hi - start < nearest) { nearest = hi - start; inside = axis; }
        if (std::fabs(delta) < 1e-7f) continue;
        const float first = ((delta > 0 ? lo : hi) - start) / delta;
        const float last = ((delta > 0 ? hi : lo) - start) / delta;
        if (first > entry)
        {
            entry = first;
            normal = delta > 0 ? Mul(axis, -1.0f) : axis;
        }
        exit = std::min(exit, last);
        if (entry > exit) return false;
    }
    if (entry == 0) normal = inside;
    const float depth = std::max(0.0f, nearest) - Dot(Sub(b, a), normal) * (1.0f - entry);
    hit = {entry, normal, std::max(0.0f, depth)};
    return true;
}

// For a moving pair, intersect the time intervals of overlap along both
// boxes' axes and the nine possible edge normals. A sheet has a small
// thickness even if every vertex in the mesh lies on the same plane.
struct Flight
{
    XMFLOAT3 start;
    std::array<XMFLOAT3, 8> corners;
    XMFLOAT3 axis[3];
    bool contact = false;
};

// A hub spins around its local X. Its square texture corners are outside
// the disc and must not lift it once per quarter revolution on the road.
struct RimContact
{
    XMFLOAT3 axle;
    float radius, half;

    float Support(XMFLOAT3 n) const
    {
        const float cosine = std::min(1.f, std::abs(Dot(axle, n)));
        return half * cosine + radius * std::sqrt(1.f - cosine * cosine);
    }

    void Roll(XMFLOAT3 n, float dt, XMFLOAT3& slide, XMFLOAT3& spin) const
    {
        const float lean = Dot(axle, n);
        const auto across = Cross(axle, n);
        const float edge = Length(across);
        const float rate = Dot(spin, axle);
        const float travel = Dot(slide, across);
        // Slip at the rolling edge exchanges translation for rotation.
        // A disc's moment about the axle is half its mass times r squared.
        const float grip = 0.6f * kGravity * dt;
        const float slip = Clamp((travel - rate * radius * edge) / 3.f, -grip, grip);
        slide = Sub(slide, Mul(across, slip));
        float roll = rate + 2.f * slip / radius;
        roll *= std::exp(-(4.5f - 3.65f * edge) * dt);

        // The support point moves out from under the centre as the disc
        // leans. Axle speed delays the fall. A small initial eccentricity
        // breaks perfect balance. Damped rocking dies out on the lower face.
        const float speed = roll * radius;
        const float gravity = kGravity / radius;
        const float tip = gravity * (0.09f + std::abs(lean)) / (1.f + speed * speed / (kGravity * radius));
        const float sign = lean < 0.f ? -1.f : 1.f;
        auto wobble = Mul(Sub(spin, Mul(axle, rate)), std::exp(-(3.f + 7.f * std::abs(lean)) * dt));
        wobble = Add(wobble, Mul(across, sign * tip * dt));
        spin = Add(wobble, Mul(axle, roll));
    }
};

bool SweepParts(const Flight& a, const Flight& b, XMFLOAT3 from, XMFLOAT3 to, float reach, WreckContact& hit)
{
    const XMFLOAT3 path = Sub(to, from);
    const float t = std::clamp(-Dot(from, path) / std::max(Dot(path, path), 1e-10f), 0.f, 1.f);
    const auto nearPoint = Add(from, Mul(path, t));
    if (Dot(nearPoint, nearPoint) > reach * reach) return false;

    float entry = 0, exit = 1, nearest = 1e30f;
    XMFLOAT3 normal{}, inside{};
    auto overlap = [&](XMFLOAT3 axis) {
        const float len = Length(axis);
        if (len < 1e-5f) return true;
        axis = Mul(axis, 1.f / len);
        const auto span = [&](const Flight& f) {
            float lo = Dot(f.corners[0], axis), hi = lo;
            for (size_t j = 1; j < f.corners.size(); ++j)
            {
                const float p = Dot(f.corners[j], axis);
                lo = std::min(lo, p);
                hi = std::max(hi, p);
            }
            return XMFLOAT2{lo, hi};
        };
        const auto u = span(a), v = span(b);
        const float lo = v.x - u.y - 0.006f, hi = v.y - u.x + 0.006f;
        const float p = Dot(from, axis), q = Dot(to, axis);
        if ((p < lo && q < lo) || (p > hi && q > hi)) return false;
        if (p - lo < nearest) { nearest = p - lo; inside = Mul(axis, -1.f); }
        if (hi - p < nearest) { nearest = hi - p; inside = axis; }
        if (std::abs(q - p) < 1e-7f) return true;
        const float first = ((q > p ? lo : hi) - p) / (q - p);
        const float last = ((q > p ? hi : lo) - p) / (q - p);
        if (first > entry)
        {
            entry = first;
            normal = q > p ? Mul(axis, -1.f) : axis;
        }
        exit = std::min(exit, last);
        return entry <= exit;
    };
    for (const auto& axis : a.axis) if (!overlap(axis)) return false;
    for (const auto& axis : b.axis) if (!overlap(axis)) return false;
    for (const auto& x : a.axis)
        for (const auto& y : b.axis)
            if (!overlap(Cross(x, y))) return false;
    if (entry == 0) normal = inside;
    const float depth = std::max(0.f, nearest) - Dot(path, normal) * (1.f - entry);
    hit = {entry, normal, std::max(0.f, depth)};
    return depth > 0;
}

}

void CarDamage::MoveWreckage(float dt, float radius, float floorY, const std::vector<DamageCarPose>& poses,
                             std::vector<XMFLOAT3>& deltaV)
{
    std::array<Flight, kDebrisSlots + kChipSlots> flight{};
    for (size_t i = 0; i < debris_.size(); ++i)
    {
        auto& d = debris_[i];
        if (!d.active) continue;
        auto& f = flight[i];
        d.prevWorld = d.world;
        f.start = d.pos;
        d.vel.y -= kGravity * dt;
        d.pos = Add(f.start, Mul(d.vel, dt));
        const float spin = Length(d.spin);
        XMVECTOR rot = XMLoadFloat4(&d.rot);
        if (spin > 1e-5f)
            rot = XMQuaternionNormalize(XMQuaternionMultiply(rot, XMQuaternionRotationAxis(XMLoadFloat3(&d.spin), spin * dt)));
        XMStoreFloat4(&d.rot, rot);
        const auto axes = XMMatrixRotationQuaternion(rot);
        for (int j = 0; j < 3; ++j) XMStoreFloat3(&f.axis[j], axes.r[j]);
        for (size_t j = 0; j < f.corners.size(); ++j)
            XMStoreFloat3(&f.corners[j], XMVector3Rotate(XMLoadFloat3(&d.corners[j]), rot));
    }

    // Closest time on the first pass, resting contacts on the next two.
    // Always finish a pass against solid vehicles and the ground. A rim
    // squeezed between a door and a panel cannot be pushed through the car.
    for (int pass = 0; pass < 3; ++pass)
    {
        for (size_t i = 0; i < debris_.size(); ++i)
        {
            auto& a = debris_[i];
            if (!a.active) continue;
            for (size_t j = i + 1; j < debris_.size(); ++j)
            {
                auto& b = debris_[j];
                if (!b.active) continue;
                WreckContact hit;
                const auto to = Sub(a.pos, b.pos);
                const auto from = pass ? to : Sub(flight[i].start, flight[j].start);
                if (!SweepParts(flight[i], flight[j], from, to, a.radius + b.radius + 0.012f, hit)) continue;
                const auto n = hit.normal;
                // Thin trim can be swept along by a heavier piece without
                // jostling a full-size vehicle.
                const float ia = 1.f / std::max(0.35f, a.mass), ib = 1.f / std::max(0.35f, b.mass);
                const float inverse = 1.f / (ia + ib);
                const XMFLOAT3 relative = Sub(a.vel, b.vel);
                const float closing = std::max(0.f, -Dot(relative, n));
                const float rebound = closing > 1.0f ? 0.28f * closing : 0.f;
                const auto correction = Mul(n, (hit.depth + 0.0005f + rebound * (1.f - hit.time) * dt) * inverse);
                a.pos = Add(a.pos, Mul(correction, ia));
                b.pos = Sub(b.pos, Mul(correction, ib));
                if (closing < 1e-5f) continue;
                if (closing > 0.5f)
                {
                    flight[i].contact = flight[j].contact = true;
                    ++counters_.partContacts;
                }
                const float push = (closing + rebound) * inverse;
                // Friction at the contact changes both slide and spin. The
                // rotation term uses the same inertia as the release impulse.
                const auto ra = Mul(n, -0.5f * a.radius), rb = Mul(n, 0.5f * b.radius);
                const float ja = ia / std::max(0.01f, 0.4f * a.radius * a.radius);
                const float jb = ib / std::max(0.01f, 0.4f * b.radius * b.radius);
                const auto slip = Add(Add(relative, Mul(n, closing)), Sub(Cross(a.spin, ra), Cross(b.spin, rb)));
                const float grip = std::min(0.36f * push / std::max(1e-5f, Length(slip)),
                                            1.f / (ia + ib + ja * Dot(ra, ra) + jb * Dot(rb, rb)));
                const auto impulse = Sub(Mul(n, push), Mul(slip, grip));
                a.vel = Add(a.vel, Mul(impulse, ia));
                b.vel = Sub(b.vel, Mul(impulse, ib));
                a.spin = Add(a.spin, Mul(Cross(ra, impulse), ja));
                b.spin = Sub(b.spin, Mul(Cross(rb, impulse), jb));
            }
        }

        for (size_t slot = 0; slot < debris_.size(); ++slot)
        {
            auto& d = debris_[slot];
            if (!d.active) continue;
            auto& f = flight[slot];
            const auto& corners = f.corners;
            const auto start = pass ? d.pos : f.start;
            const float step = pass ? 0.f : dt;
            WreckContact best;
            size_t car = 0;
            for (size_t i = 0; i < poses.size(); ++i)
            {
                const auto& p = poses[i];
                if (p.finished) continue;
                const auto& model = ModelOf(i);
                XMFLOAT3 half = Mul(Sub(model.hi, model.lo), 0.5f);
                if (p.halfWidth > 0) half.x = p.halfWidth;
                if (p.halfLength > 0) half.z = p.halfLength;
                const XMFLOAT3 centre = Mul(Add(model.hi, model.lo), 0.5f);
                WreckContact hit;
                if (!SweepCar(start, d.pos, p, half, centre, corners, step, hit))
                {
                    if (i == d.owner) d.separated = true;
                    continue;
                }
                // A skin starts on its own support. It may leave freely but
                // can strike that car again after clearing the footprint.
                if (i == d.owner && !d.separated)
                {
                    if (d.age < 0.12f && Dot(Sub(d.vel, p.velocity), hit.normal) >= 0) continue;
                    d.separated = true;
                }
                if (hit.time < best.time)
                {
                    best = hit;
                    car = i;
                }
            }
            if (best.time <= 1)
            {
                f.contact = true;
                const auto& p = poses[car];
                const XMFLOAT3 normal = best.normal;
                const XMFLOAT3 origin{p.body._41, p.body._42, p.body._43};
                const XMFLOAT3 relative = Sub(d.vel, Add(p.velocity, Cross(p.angularVelocity, Sub(d.pos, origin))));
                const float speed = Dot(relative, normal);
                d.pos = Add(d.pos, Mul(normal, best.depth + 0.001f));
                if (speed < 0)
                {
                    if (speed < -0.5f)
                    {
                        ++counters_.carContacts;
                        if (d.rim) ++counters_.hubContacts;
                    }
                    const float ratio = d.mass / std::max(p.mass, 1.0f);
                    const XMFLOAT3 dv = Mul(normal, -1.22f * speed / (1.0f + ratio));
                    d.vel = Add(d.vel, dv);
                    deltaV[car] = Sub(deltaV[car], Mul(dv, ratio));
                    d.pos = Add(d.pos, Mul(normal, -0.22f * speed * (1.0f - best.time) * step));
                }
            }

            bool grounded = false;
            auto constrain = [&](const DebrisSurface& surface, bool road) {
                const XMFLOAT3 n = Normalize(surface.normal);
                float support = 0;
                const auto half = Mul(Sub(d.corners[7], d.corners[0]), 0.5f);
                const RimContact rim{f.axis[0], std::max({0.01f, half.y, half.z}), std::max(0.002f, half.x)};
                if (d.rim)
                    support = rim.Support(n);
                else
                    for (const XMFLOAT3& corner : corners) support = std::max(support, -Dot(corner, n));
                const float depth = support - Dot(Sub(d.pos, surface.point), n);
                if (depth < 0) return;
                if (road) grounded = true;
                d.pos = Add(d.pos, Mul(n, depth));
                const XMFLOAT3 relative = Sub(d.vel, surface.velocity);
                const float vn = Dot(relative, n);
                if (vn >= 0) return;
                XMFLOAT3 tangent = Sub(relative, Mul(n, vn));
                const float bounce = vn < -1.2f ? 0.32f : 0.0f;
                if (bounce > 0) ++d.bounces;
                const bool rolling = road && d.rim && bounce == 0;
                if (rolling)
                    rim.Roll(n, step, tangent, d.spin);
                else
                    d.spin = Mul(d.spin, bounce > 0 ? 0.62f : std::exp(-5.0f * step));
                const float drag = rolling ? 0.64f - 0.5f * std::abs(Dot(Normalize(tangent, {}), Cross(rim.axle, n)))
                                           : (road ? 0.64f : 0.32f);
                const float friction = std::min(1.0f, -drag * vn / std::max(0.001f, Length(tangent)));
                d.vel = Add(surface.velocity, Sub(Mul(tangent, 1.0f - friction), Mul(n, vn * bounce)));
            };
            if (radius > 0)
            {
                // The most distant corner determines the radial wall plane.
                XMFLOAT3 outer{};
                for (XMFLOAT3 c : corners)
                {
                    c = Add(c, d.pos);
                    c.y = 0;
                    if (Dot(c, c) > Dot(outer, outer)) outer = c;
                }
                if (Length(outer) > radius)
                {
                    const XMFLOAT3 outward = Normalize(outer);
                    constrain({Mul(outward, radius), Mul(outward, -1.0f)}, false);
                }
            }
            DebrisSurface wall;
            if (debrisWorld_.wall && debrisWorld_.wall(debrisWorld_.context, start, d.pos, d.radius, wall))
                constrain(wall, false);
            DebrisSurface road;
            if (!debrisWorld_.road || !debrisWorld_.road(debrisWorld_.context, d.pos, d.floor, road))
                road.point.y = floorY;
            d.floor = road.point.y;
            constrain(road, true);

            if (pass != 2) continue;
            d.age += dt;
            if (grounded && !f.contact && d.age >= d.life && Length(Sub(d.vel, road.velocity)) < 0.1f && Length(d.spin) < 0.25f)
                d.active = false;
            const XMMATRIX world = XMMatrixTranslation(-d.pivot.x, -d.pivot.y, -d.pivot.z) *
                                   XMMatrixRotationQuaternion(XMLoadFloat4(&d.rot)) * XMMatrixTranslation(d.pos.x, d.pos.y, d.pos.z);
            XMStoreFloat4x4(&d.world, world);
        }
    }
}

void CarDamage::StepDebris(float dt)
{
    for (Debris& d : debris_)
    {
        if (!d.active) continue;
        float remaining = dt;
        while (remaining > 1e-6f)
        {
            const float h = std::min(remaining, 1.0f / 120.0f);
            remaining -= h;
            d.vel.y -= kGravity * h;
            d.pos = Add(d.pos, Mul(d.vel, h));
            const float w = Length(d.spin);
            XMVECTOR rot = XMLoadFloat4(&d.rot);
            if (w > 1e-5f)
                rot = XMQuaternionNormalize(XMQuaternionMultiply(rot, XMQuaternionRotationAxis(XMLoadFloat3(&d.spin), w * h)));

            // Ground: the lowest corner of the piece's box against the road height.
            const float g = GroundHeight(d.pos, d.floor);
            float lowest = 1e30f;
            for (const XMFLOAT3& c : d.corners)
                lowest = std::min(lowest, XMVectorGetY(XMVector3Rotate(XMLoadFloat3(&c), rot)));
            const float below = g - (d.pos.y + lowest);
            if (below > 0.0f)
            {
                d.pos.y += below;
                if (d.vel.y < 0.0f)
                {
                    const float impact = -d.vel.y;
                    if (impact > 1.2f) ++d.bounces;
                    d.vel.y = impact > 1.2f ? impact * 0.32f : 0.0f;
                    d.vel.x *= 0.72f;
                    d.vel.z *= 0.72f;
                    d.spin = Mul(d.spin, 0.55f);
                }
            }
            if (below > -0.03f)
            {
                // Sliding on the road: friction, and the piece settles flat on its thinnest side.
                const float f = std::exp(-2.2f * h);
                d.vel.x *= f;
                d.vel.z *= f;
                d.spin = Mul(d.spin, std::exp(-3.0f * h));
                XMFLOAT3 ext = Sub(d.corners[7], d.corners[0]);
                ext = XMFLOAT3(std::fabs(ext.x), std::fabs(ext.y), std::fabs(ext.z));
                const XMVECTOR thin = ext.x <= ext.y && ext.x <= ext.z ? XMVectorSet(1, 0, 0, 0)
                                      : ext.y <= ext.z                 ? XMVectorSet(0, 1, 0, 0)
                                                                       : XMVectorSet(0, 0, 1, 0);
                XMVECTOR axis = XMVector3Rotate(thin, rot);
                if (XMVectorGetY(axis) < 0.0f) axis = XMVectorNegate(axis);
                const XMVECTOR turn = XMVector3Cross(axis, XMVectorSet(0, 1, 0, 0));
                const float s = XMVectorGetX(XMVector3Length(turn));
                if (s > 1e-4f && Length(d.spin) < 3.0f)
                {
                    const float angle = std::asin(std::min(1.0f, s)) * std::min(1.0f, 4.0f * h);
                    rot = XMQuaternionNormalize(XMQuaternionMultiply(rot, XMQuaternionRotationAxis(turn, angle)));
                }
            }
            XMStoreFloat4(&d.rot, rot);
        }
        d.age += dt;
        if (d.age >= d.life)
        {
            d.active = false;
            continue;
        }
        // Shrinks away during its last second.
        const float scale = std::min(1.0f, d.life - d.age);
        const XMMATRIX m = XMMatrixTranslation(-d.pivot.x, -d.pivot.y, -d.pivot.z) * XMMatrixScaling(scale, scale, scale) *
                           XMMatrixRotationQuaternion(XMLoadFloat4(&d.rot)) *
                           XMMatrixTranslation(d.pos.x, d.pos.y, d.pos.z);
        if (!d.fresh) d.prevWorld = d.world;
        XMStoreFloat4x4(&d.world, m);
        if (d.fresh) d.prevWorld = d.world;
        d.fresh = false;
    }
}

// =============================================================================================
// Outputs
// =============================================================================================

uint32_t CarDamage::DeformIndex(size_t car) const
{
    return car < cars_.size() && cars_[car].damaged ? static_cast<uint32_t>(car) : kNone;
}

bool CarDamage::LensBroken(size_t car, size_t unit) const
{
    return destruction_ && car < cars_.size() && unit < cars_[car].lampBroken.size() && cars_[car].lampBroken[unit];
}

bool CarDamage::HubDetached(size_t car, size_t wheel) const
{
    return car < cars_.size() && wheel < cars_[car].hubGone.size() && cars_[car].hubGone[wheel];
}

XMMATRIX CarDamage::WheelTilt(size_t car, size_t wheel, float spinPhase) const
{
    if (car >= cars_.size() || wheel >= cars_[car].camber.size() || !cars_[car].damaged) return XMMatrixIdentity();
    const Car& c = cars_[car];
    const Model& m = ModelOf(car);
    if (wheel >= m.wheels.size() || (c.camber[wheel] == 0.0f && c.wobble[wheel] == 0.0f)) return XMMatrixIdentity();
    // Camber: the top leans in. Wobble: tilt about an axis in the wheel plane turning with it.
    const float side = m.wheels[wheel].offset.x >= 0.0f ? 1.0f : -1.0f;
    const XMVECTOR axis = XMVectorSet(0.0f, std::cos(spinPhase), std::sin(spinPhase), 0.0f);
    return XMMatrixRotationAxis(axis, c.wobble[wheel]) * XMMatrixRotationZ(side * c.camber[wheel]);
}

void CarDamage::FillDebris(DrawItem* draws) const
{
    for (size_t k = 0; k < DebrisSlots(); ++k)
    {
        const Debris& d = debris_[k];
        DrawItem& item = draws[k];
        if (!d.active)
        {
            item.mesh.indexCount = 0;
            continue;
        }
        item.mesh = d.mesh;
        if (k >= kDebrisSlots) item.reflect = 0.85f;
        item.world = d.world;
        item.prevWorld = d.prevWorld;
        item.deform = kNone;
    }
}

void CarDamage::EmitSmoke(const std::vector<DamageCarPose>& poses, std::vector<SmokeEmitter>& out) const
{
    for (size_t k = 0; k < cars_.size() && k < poses.size(); ++k)
    {
        const Car& c = cars_[k];
        if (!c.damaged || c.level < kSmokeLevel) continue;
        const Model& m = ModelOf(k);
        const XMMATRIX body = XMLoadFloat4x4(&poses[k].body);
        SmokeEmitter e;
        XMStoreFloat3(&e.pos, XMVector3TransformCoord(XMLoadFloat3(&m.smokeOutlet), body));
        e.vel = Add(Mul(poses[k].velocity, 0.3f), XMFLOAT3(0, 1.2f, 0));
        e.strength = Clamp((c.level - 0.4f) * 1.6f, 0.15f, 0.9f);
        out.push_back(e);
    }
}

float CarDamage::Level(size_t car) const { return car < cars_.size() ? cars_[car].level : 0.0f; }

size_t CarDamage::DebrisCount() const
{
    size_t n = 0;
    for (const Debris& d : debris_) n += d.active ? 1 : 0;
    return n;
}

// =============================================================================================
// Inspection (headless tests)
// =============================================================================================

std::vector<std::pair<double, std::string>> CarDamage::TestCheckpoints()
{
    // Followed car: hits at 1.0, 2.2, 3.4, 4.6, the scrape 5.6-6.2 and 6.8 s; a dent grows in
    // 0.12 s, debris needs longer to land.
    return {{1.5, "front"}, {2.7, "side"}, {3.9, "rear"}, {5.1, "heavy_front_right"}, {6.5, "scrape"},
            {7.3, "heavy_rear"}};
}

std::string CarDamage::Describe(size_t car) const
{
    if (car >= cars_.size() || models_.empty()) return "no such car";
    const Car& c = cars_[car];
    const Model& m = ModelOf(car);
    char line[512];
    std::string out;
    snprintf(line, sizeof(line), "car %zu (model %zu): %s, level %.2f, impacts %u, scrapes %u, max severity %.1f m/s\n",
             car, car % models_.size(), c.damaged ? "damaged" : "intact", c.level, c.impacts, c.scrapes, c.maxSeverity);
    out += line;
    for (const Dent& d : c.dents)
    {
        snprintf(line, sizeof(line),
                 "  dent at (%.2f %.2f %.2f) into (%.2f %.2f %.2f), radius %.2f m, depth %.3f m (from %.3f, t0 %.2f s)\n",
                 d.centre.x, d.centre.y, d.centre.z, d.dir.x, d.dir.y, d.dir.z, d.radius, d.to, d.from, d.t0);
        out += line;
    }
    if (!c.damaged) return out;
    if (c.mirrorGone[0]) out += "  right exterior mirror off\n";
    if (c.mirrorGone[1]) out += "  left exterior mirror off\n";
    int lamps = 0, torn = 0, hubs = 0;
    for (uint8_t b : c.lampBroken) lamps += b;
    for (uint8_t b : c.torn) torn += b;
    for (size_t w = 0; w < m.wheels.size() && w < c.hubGone.size(); ++w) hubs += c.hubGone[w] ? 1 : 0;
    float maxScuff = 0.0f, maxCrack = 0.0f;
    for (float s : c.scuff) maxScuff = std::max(maxScuff, s);
    for (float s : c.crack) maxCrack = std::max(maxCrack, s);
    snprintf(line, sizeof(line),
             "  lamp units broken %d of %zu, panels torn off %d, hub discs off %d, max scuff %.2f, max glass crack %.2f\n",
             lamps, m.lampCentre.size(), torn, hubs, maxScuff, maxCrack);
    out += line;
    for (size_t w = 0; w < m.wheels.size() && w < c.camber.size(); ++w)
        if (c.camber[w] > 0.0f || c.wobble[w] > 0.0f)
        {
            snprintf(line, sizeof(line), "  wheel %zu at (%.2f %.2f %.2f): camber %.1f deg, wobble %.1f deg%s\n", w,
                     m.wheels[w].offset.x, m.wheels[w].offset.y, m.wheels[w].offset.z, c.camber[w] * 57.2958f,
                     c.wobble[w] * 57.2958f, m.wheels[w].hub ? " (hub disc)" : "");
            out += line;
        }
    return out;
}

bool CarDamage::DumpCar(size_t car, const std::wstring& path, const std::string& comment) const
{
    if (car >= cars_.size() || models_.empty()) return false;
    const Model& m = ModelOf(car);
    const ::DeformInstance& inst = set_.instances[car];
    std::ofstream f(path, std::ios::binary);
    if (!f) return false;
    f << "ply\nformat ascii 1.0\n";
    f << "comment OpenScreamer RTX car damage dump: car " << car << " model " << car % models_.size() << " " << comment
      << "\n";
    f << "comment flags: bit 0 glass, 1 panel torn off, 2 hidden (lamp or mirror), 3..7 jet scorch dose 0..31; lamp: "
         "unit or -1; lit: lamp overlay vertex; heat: jet scorch surface heat; scorch: dose (char on paint, soot on "
         "glass)\n";
    f << "element vertex " << m.vertexCount << "\n";
    for (const char* p : {"x", "y", "z", "nx", "ny", "nz", "rx", "ry", "rz", "rnx", "rny", "rnz", "scuff", "crack", "dark"})
        f << "property float " << p << "\n";
    f << "property uchar flags\nproperty short lamp\nproperty uchar lit\nproperty float heat\nproperty float scorch\n";
    f << "element face " << m.tris.size() / 3 << "\n";
    f << "property list uchar int vertex_indices\nproperty uchar part\nproperty uchar red\nproperty uchar green\n"
         "property uchar blue\nend_header\n";
    char line[512];
    const Car& cs = cars_[car];
    for (uint32_t v = 0; v < m.vertexCount; ++v)
    {
        const DeformVertex& r = set_.vertices[inst.offset + v];
        const uint32_t d = r.damage;
        const float heat = v < cs.heat.size() ? cs.heat[v] : 0.0f, scorch = v < cs.dose.size() ? cs.dose[v] : 0.0f;
        snprintf(line, sizeof(line),
                 "%.6f %.6f %.6f %.5f %.5f %.5f %.6f %.6f %.6f %.5f %.5f %.5f %.3f %.3f %.3f %u %d %u %.4f %.4f\n", r.pos.x,
                 r.pos.y, r.pos.z, r.normal.x, r.normal.y, r.normal.z, m.rest[v].x, m.rest[v].y, m.rest[v].z,
                 m.restNormal[v].x, m.restNormal[v].y, m.restNormal[v].z, (d & 255u) / 255.0f, ((d >> 8) & 255u) / 255.0f,
                 ((d >> 16) & 255u) / 255.0f, d >> 24, int(m.lamp[v]), unsigned(m.lit[v]), heat, scorch);
        f << line;
    }
    for (size_t t = 0; t + 2 < m.tris.size(); t += 3)
    {
        const uint32_t c = m.triColor[t / 3];
        snprintf(line, sizeof(line), "3 %u %u %u %u %u %u %u\n", m.tris[t], m.tris[t + 1], m.tris[t + 2],
                 t / 3 < m.bodyTris ? 0u : 1u, c & 255u, (c >> 8) & 255u, (c >> 16) & 255u);
        f << line;
    }
    return bool(f);
}

std::string CarDamage::DescribeDebris() const
{
    std::string out;
    char line[256];
    for (size_t k = 0; k < debris_.size(); ++k)
    {
        const Debris& d = debris_[k];
        if (!d.active) continue;
        snprintf(line, sizeof(line), "  debris %zu: %u triangles at (%.2f %.2f %.2f), speed %.2f m/s, age %.2f s, "
                 "ground %.2f m, bounces %u\n", k, d.mesh.indexCount / 3, d.pos.x, d.pos.y, d.pos.z, Length(d.vel),
                 d.age, d.floor, d.bounces);
        out += line;
    }
    return out;
}

double CarDamage::BenchmarkRebuild(size_t cars, int rounds)
{
    if (!Ready() || rounds <= 0) return 0.0;
    cars = std::min(cars, cars_.size());
    LARGE_INTEGER q0, q1, f;
    QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&q0);
    for (int r = 0; r < rounds; ++r)
        for (size_t k = 0; k < cars; ++k)
            if (cars_[k].damaged) Rebuild(k, time_ + 10.0); // dents fully grown: same shape
    QueryPerformanceCounter(&q1);
    for (size_t k = 0; k < cars; ++k)
    {
        // Leave the records consistent (no motion).
        ::DeformInstance& inst = set_.instances[k];
        for (uint32_t v = 0; v < inst.vertexCount; ++v)
            set_.vertices[inst.offset + v].prevPos = set_.vertices[inst.offset + v].pos;
        ++inst.version;
    }
    return double(q1.QuadPart - q0.QuadPart) * 1000.0 / double(f.QuadPart) / rounds;
}
