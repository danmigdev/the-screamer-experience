#include "CollisionWorld.h"
#include "Flipbook.h"
#include "Surfaces.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <unordered_map>
#include <utility>

using namespace DirectX;

namespace
{
struct V3
{
    float x, y, z;
};
inline V3 L(const XMFLOAT3& p) { return {p.x, p.y, p.z}; }
inline XMFLOAT3 F(const V3& p) { return {p.x, p.y, p.z}; }
inline V3 operator+(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V3 operator-(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 operator*(V3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
inline float Dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 Cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline float Len(V3 a) { return std::sqrt(Dot(a, a)); }

constexpr float kWallMaxNy = 0.6f;      // |normal.y| below this: wall (steeper than ~53 deg)
constexpr float kMinWallExtent = 0.05f; // faces less tall than this are never walls
constexpr float kThinFace = 0.12f;      // faces less tall than this lying on the road are skirts, not walls
constexpr float kAlphaOpaque = 0.5f;    // alpha-tested faces block when at least this much is opaque
constexpr float kGlancingDepth = 0.2f;  // a face overlapping the footprint's side less than this pushes sideways
constexpr float kPassableShare = 0.25f; // a material crossed by the racing lines this often is not solid
constexpr uint32_t kGroundFillAlpha = 254u; // vertex colour alpha of the ground fill (tools/export_track.py)

// Height of a steep face at one position along it (largest vertical chord). Seam skirts
// between the planes of a banked road climb with the road (a large y range) but are only
// centimetres tall at any point; a wall is as tall as its y range.
float FaceHeight(V3 a, V3 b, V3 c, V3 n)
{
    const float yRange = std::max({a.y, b.y, c.y}) - std::min({a.y, b.y, c.y});
    const float ul = std::sqrt(n.x * n.x + n.z * n.z);
    if (ul < 1e-6f) return yRange;
    const V3 u = {n.z / ul, 0.0f, -n.x / ul}; // horizontal direction in the face plane
    struct TY
    {
        float t, y;
    } p[3] = {{Dot(a, u), a.y}, {Dot(b, u), b.y}, {Dot(c, u), c.y}};
    std::sort(p, p + 3, [](const TY& l, const TY& r) { return l.t < r.t; });
    const float span = p[2].t - p[0].t;
    if (span < 1e-4f) return yRange;
    const float yOpposite = p[0].y + (p[2].y - p[0].y) * (p[1].t - p[0].t) / span;
    return std::fabs(p[1].y - yOpposite);
}

// Where the segment p-q crosses the triangle's outline in xz (parameter along p-q), if it does.
bool CrossesOutline(const XMFLOAT3& p, const XMFLOAT3& q, const XMFLOAT3 (&t)[3], float& at, bool& interior)
{
    const float dx = q.x - p.x, dz = q.z - p.z;
    for (int e = 0; e < 3; ++e)
    {
        const XMFLOAT3& a = t[e];
        const XMFLOAT3& b = t[(e + 1) % 3];
        const float ex = b.x - a.x, ez = b.z - a.z;
        const float den = dx * ez - dz * ex;
        if (std::fabs(den) < 1e-9f) continue;
        const float s = ((a.x - p.x) * ez - (a.z - p.z) * ex) / den;
        const float u = ((a.x - p.x) * dz - (a.z - p.z) * dx) / den;
        if (s >= 0.0f && s <= 1.0f && u >= 0.0f && u <= 1.0f)
        {
            at = s;
            interior = s > 0 && s < 1 && u > 0 && u < 1;
            return true;
        }
    }
    return false;
}

// Point of a clipped face in the box frame: x across (right), h up, z along (forward).
struct P3
{
    float x, h, z;
};
constexpr int kMaxPoly = 12;
struct Poly
{
    P3 p[kMaxPoly];
    int n = 0;
};

// Keeps the part of the polygon with a*x + b*h + c*z <= d (Sutherland-Hodgman, one plane).
// Degenerate polygons (segments, points) clip correctly too.
Poly Clip(const Poly& in, float a, float b, float c, float d)
{
    Poly out;
    if (in.n == 0) return out;
    auto side = [&](const P3& p) { return a * p.x + b * p.h + c * p.z - d; };
    auto cut = [](const P3& p, const P3& q, float sp, float sq) {
        const float t = sp / (sp - sq);
        return P3{p.x + (q.x - p.x) * t, p.h + (q.h - p.h) * t, p.z + (q.z - p.z) * t};
    };
    if (in.n == 1)
    {
        if (side(in.p[0]) <= 0.0f) out = in;
        return out;
    }
    if (in.n == 2) // a segment: keep the inside part
    {
        const float s0 = side(in.p[0]), s1 = side(in.p[1]);
        if (s0 <= 0.0f) out.p[out.n++] = in.p[0];
        if ((s0 <= 0.0f) != (s1 <= 0.0f)) out.p[out.n++] = cut(in.p[0], in.p[1], s0, s1);
        if (s1 <= 0.0f) out.p[out.n++] = in.p[1];
        return out;
    }
    for (int i = 0; i < in.n; ++i)
    {
        const P3& p = in.p[i];
        const P3& q = in.p[(i + 1) % in.n];
        const float sp = side(p), sq = side(q);
        if (sp <= 0.0f && out.n < kMaxPoly) out.p[out.n++] = p;
        if ((sp <= 0.0f) != (sq <= 0.0f) && out.n < kMaxPoly) out.p[out.n++] = cut(p, q, sp, sq);
    }
    return out;
}

// Subtract a supporting triangle from the part of the footprint still to check.
// Projected triangles can overlap. Adding their areas would hide gaps elsewhere.
struct PointXZ
{
    double x, z;
};
using Region = std::vector<PointXZ>;

bool HasArea(const Region& p)
{
    // Ignore roundoff slivers smaller than one square micrometre.
    double twice = 0;
    for (size_t j = 2; j < p.size(); ++j)
        twice += std::fabs((p[j].x - p[0].x) * (p[j - 1].z - p[0].z) -
                           (p[j - 1].x - p[0].x) * (p[j].z - p[0].z));
    return twice > 2e-12;
}

bool SubtractSupport(std::vector<Region>& gaps, XMFLOAT3 a, XMFLOAT3 b, XMFLOAT3 c)
{
    if (Cross(L(b) - L(a), L(c) - L(a)).y > 0) std::swap(b, c);
    const PointXZ edges[] = {{a.x, a.z}, {b.x, b.z}, {c.x, c.z}, {a.x, a.z}};
    std::vector<Region> remaining;
    for (Region& part : gaps)
    {
        for (int j = 0; j < 3 && !part.empty(); ++j)
        {
            const PointXZ u = edges[j], v = edges[j + 1];
            auto side = [&](PointXZ p) { return (v.x - u.x) * (p.z - u.z) - (v.z - u.z) * (p.x - u.x); };
            Region inside, outside;
            for (size_t i = 0; i < part.size(); ++i)
            {
                const PointXZ p = part[i], q = part[(i + 1) % part.size()];
                const double s = side(p), t = side(q);
                if (s >= 0) inside.push_back(p);
                if (s <= 0) outside.push_back(p);
                if (s * t < 0)
                {
                    const double f = s / (s - t);
                    const PointXZ cut{p.x + f * (q.x - p.x), p.z + f * (q.z - p.z)};
                    inside.push_back(cut);
                    outside.push_back(cut);
                }
            }
            if (HasArea(outside)) remaining.push_back(std::move(outside));
            if (remaining.size() > 64) return false; // keep the wall on fragmented ground
            part = std::move(inside);
        }
    }
    gaps.swap(remaining);
    return true;
}

// Projection interval of the polygon on a 2D axis (x, z).
void Project(const Poly& poly, float ax, float az, float& lo, float& hi)
{
    lo = hi = poly.p[0].x * ax + poly.p[0].z * az;
    for (int i = 1; i < poly.n; ++i)
    {
        const float v = poly.p[i].x * ax + poly.p[i].z * az;
        lo = std::min(lo, v);
        hi = std::max(hi, v);
    }
}
} // namespace

bool CollisionWorld::Grid::CellRange(float xa, float za, float xb, float zb, int& i0, int& k0, int& i1,
                                     int& k1) const
{
    if (nx <= 0 || nz <= 0) return false;
    i0 = static_cast<int>(std::floor((xa - x0) / cell));
    k0 = static_cast<int>(std::floor((za - z0) / cell));
    i1 = static_cast<int>(std::floor((xb - x0) / cell));
    k1 = static_cast<int>(std::floor((zb - z0) / cell));
    if (i1 < 0 || k1 < 0 || i0 >= nx || k0 >= nz) return false;
    i0 = std::max(i0, 0);
    k0 = std::max(k0, 0);
    i1 = std::min(i1, nx - 1);
    k1 = std::min(k1, nz - 1);
    return true;
}

template <class Face>
void CollisionWorld::BuildGrid(Grid& g, const std::vector<Face>& faces, const Grid& shape)
{
    g.x0 = shape.x0;
    g.z0 = shape.z0;
    g.cell = shape.cell;
    g.nx = shape.nx;
    g.nz = shape.nz;
    g.start.assign(size_t(g.nx) * g.nz + 1, 0);
    auto forCells = [&](const Face& f, auto&& fn) {
        const float xa = std::min({f.a.x, f.b.x, f.c.x}), xb = std::max({f.a.x, f.b.x, f.c.x});
        const float za = std::min({f.a.z, f.b.z, f.c.z}), zb = std::max({f.a.z, f.b.z, f.c.z});
        int i0, k0, i1, k1;
        if (!g.CellRange(xa, za, xb, zb, i0, k0, i1, k1)) return;
        for (int k = k0; k <= k1; ++k)
            for (int i = i0; i <= i1; ++i) fn(size_t(k) * g.nx + i);
    };
    for (const Face& f : faces) forCells(f, [&](size_t c) { ++g.start[c + 1]; });
    for (size_t c = 1; c < g.start.size(); ++c) g.start[c] += g.start[c - 1];
    g.items.assign(g.start.back(), 0);
    std::vector<uint32_t> fill(g.start.begin(), g.start.end() - 1);
    for (uint32_t i = 0; i < faces.size(); ++i) forCells(faces[i], [&](size_t c) { g.items[fill[c]++] = i; });
}

void CollisionWorld::Build(const BuildInput& in)
{
    LARGE_INTEGER t0, t1, freq;
    QueryPerformanceCounter(&t0);
    walls_.clear();
    surfaces_.clear();
    surfaceEntries_.clear();
    coveredRoad_.clear();
    roofs_.clear();
    roofGrid_ = {};
    fordSheets_.clear();
    stats_ = Stats{};
    if (!in.vertices || !in.indices || in.keepNear.empty())
    {
        surfaceGrid_ = {};
        wallGrid_ = {};
        return;
    }
    const std::vector<Vertex>& vs = *in.vertices;
    const std::vector<uint32_t>& ids = *in.indices;

    // Grid over the racing lines (+ radius); cells near a line are marked, faces kept if they
    // touch a marked cell.
    Grid shape;
    shape.cell = 4.0f;
    float xa = in.keepNear[0].x, xb = xa, za = in.keepNear[0].z, zb = za;
    for (const XMFLOAT3& p : in.keepNear)
    {
        xa = std::min(xa, p.x);
        xb = std::max(xb, p.x);
        za = std::min(za, p.z);
        zb = std::max(zb, p.z);
    }
    shape.x0 = xa - in.radius - shape.cell;
    shape.z0 = za - in.radius - shape.cell;
    shape.nx = static_cast<int>(std::ceil((xb + in.radius + shape.cell - shape.x0) / shape.cell));
    shape.nz = static_cast<int>(std::ceil((zb + in.radius + shape.cell - shape.z0) / shape.cell));
    std::vector<uint8_t> nearCell(size_t(shape.nx) * shape.nz, 0);
    const int rc = static_cast<int>(std::ceil(in.radius / shape.cell)) + 1;
    for (size_t j = 0; j < in.keepNear.size(); j += 2)
    {
        const XMFLOAT3& p = in.keepNear[j];
        const int ci = static_cast<int>((p.x - shape.x0) / shape.cell);
        const int ck = static_cast<int>((p.z - shape.z0) / shape.cell);
        for (int k = std::max(0, ck - rc); k <= std::min(shape.nz - 1, ck + rc); ++k)
            for (int i = std::max(0, ci - rc); i <= std::min(shape.nx - 1, ci + rc); ++i)
            {
                const float cx = shape.x0 + (i + 0.5f) * shape.cell - p.x;
                const float cz = shape.z0 + (k + 0.5f) * shape.cell - p.z;
                if (cx * cx + cz * cz <= (in.radius + shape.cell) * (in.radius + shape.cell))
                    nearCell[size_t(k) * shape.nx + i] = 1;
            }
    }
    auto touchesNear = [&](float fxa, float fza, float fxb, float fzb) {
        int i0, k0, i1, k1;
        if (!shape.CellRange(fxa, fza, fxb, fzb, i0, k0, i1, k1)) return false;
        for (int k = k0; k <= k1; ++k)
            for (int i = i0; i <= i1; ++i)
                if (nearCell[size_t(k) * shape.nx + i]) return true;
        return false;
    };

    // Opaque fraction of an alpha-tested face, sampled on a barycentric lattice (the shader's
    // texel addressing: normalised uv 0..255 scaled to the material's texel extent).
    auto opaqueFraction = [&](const Vertex& a, const Vertex& b, const Vertex& c) {
        if (!in.atlas || in.atlas->empty() || in.atlasW != 256) return 1.0f;
        const uint32_t maxU = a.texSize & 0xFFFFu, maxV = a.texSize >> 16;
        constexpr int kN = 8;
        int opaque = 0, total = 0;
        for (int i = 0; i <= kN; ++i)
            for (int j = 0; j <= kN - i; ++j)
            {
                const float wa = (i + 1.0f / 3.0f) / (kN + 1.0f), wb = (j + 1.0f / 3.0f) / (kN + 1.0f);
                const float wc = 1.0f - wa - wb;
                const float u = (a.uv.x * wa + b.uv.x * wb + c.uv.x * wc) * (maxU + 1.0f) / 256.0f;
                const float v = (a.uv.y * wa + b.uv.y * wb + c.uv.y * wc) * (maxV + 1.0f) / 256.0f;
                const uint32_t tu = static_cast<uint32_t>(std::max(0.0f, std::min(float(maxU), std::floor(u))));
                const uint32_t tv = static_cast<uint32_t>(std::max(0.0f, std::min(float(maxV), std::floor(v))));
                const size_t addr = size_t(a.texBase) + size_t(tv) * 256u + tu;
                ++total;
                if (addr * 4 + 3 < in.atlas->size() && (*in.atlas)[addr * 4 + 3] >= 128) ++opaque;
            }
        return total ? float(opaque) / float(total) : 1.0f;
    };

    std::vector<WallFace> steep;
    const auto* tags = in.surfaceData;
    const bool s2 = tags && tags->game == 2 && tags->perFace && tags->trackStart == in.range.indexStart &&
                    tags->faceIds.size() * 3 == in.range.indexCount;
    const bool tagged = s2 && std::all_of(tags->faceIds.begin(), tags->faceIds.end(),
                                          [&](uint8_t id) { return id < tags->entries.size(); });
    auto covered = [&](uint8_t id) {
        constexpr unsigned mask = kSurfaceRoad | kSurfaceCovered;
        const auto& entry = tags->entries[id];
        return id != 0 && entry.cls != SurfaceClass::None && (entry.flags & mask) == mask;
    };
    const bool tunnels = tagged && tags->trackTriangles == tags->faceIds.size() &&
                         std::any_of(tags->faceIds.begin(), tags->faceIds.end(), covered);
    auto solid = [](const Vertex& v) {
        return (v.pattern & 255u) == kPatternAtlas && !(v.pattern & 0x4000u) && (v.color >> 24) == 255;
    };
    CollisionWorld fords;
    std::vector<std::pair<size_t, uint32_t>> sheets;
    std::vector<uint8_t> thin;
    std::vector<uint64_t> material; // texture of a textured face (pattern, atlas base), else 0
    const uint32_t end = std::min<uint32_t>(in.range.indexStart + in.range.indexCount, uint32_t(ids.size()));
    for (uint32_t t = in.range.indexStart; t + 2 < end; t += 3)
    {
        const Vertex& va = vs[ids[t]];
        const Vertex& vb = vs[ids[t + 1]];
        const Vertex& vc = vs[ids[t + 2]];
        // feat/glitch-fixes' ground fill (colour alpha 254, tools/export_track.py): ground for the
        // eye only, never a surface or a wall (under a gap in the road a wheel found it instead of
        // no face and the car sank onto it).
        if ((va.pattern & 0x4000u) == 0 && (va.color >> 24) == kGroundFillAlpha && (vb.color >> 24) == kGroundFillAlpha &&
            (vc.color >> 24) == kGroundFillAlpha) // (rebuilt plants, bit 0x4000, keep a fade in their alpha)
            continue;
        // Spectators (pattern 9, tools/crowd3d.py): scenery behind the barriers, posed by the vertex
        // shader; their terraces and benches (flat faces) stay.
        if ((va.pattern & 0xFFu) == kPatternCrowd) continue;
        // Plunge pools at the foot of the waterfalls (tools/waterfalls.py): water, not ground.
        if ((va.pattern & 0xFFu) == kPatternPool) continue;
        const V3 a = L(va.pos), b = L(vb.pos), c = L(vc.pos);
        V3 n = Cross(b - a, c - a);
        const float len = Len(n);
        if (len < 2e-5f) continue; // degenerate (area < 1e-5 m^2)
        n = n * (1.0f / len);
        const float fxa = std::min({a.x, b.x, c.x}), fxb = std::max({a.x, b.x, c.x});
        const float fza = std::min({a.z, b.z, c.z}), fzb = std::max({a.z, b.z, c.z});
        if (!touchesNear(fxa, fza, fxb, fzb)) continue;
        // A pitched ceiling can be too steep for wheel support, or be removed
        // as a passable wall. Keep its original winding for lighting only.
        if (tunnels && n.y < 0 && solid(va) && solid(vb) && solid(vc))
            roofs_.push_back({va.pos, vb.pos, vc.pos});
        if (std::fabs(n.y) >= kWallMaxNy)
        {
            if (n.y < 0.0f) n = n * -1.0f; // windings are not consistent: normals point up
            surfaces_.push_back({F(a), F(b), F(c), F(n)});
            if (s2)
            {
                const uint8_t id = tags->faceIds[(t - in.range.indexStart) / 3];
                if (tunnels) coveredRoad_.push_back(covered(id));
                if (traceSurfaceEntries_) surfaceEntries_.push_back(id);
                if (id >= tags->entries.size()) continue;
                const auto& tag = tags->entries[id];
                if (tag.cls == SurfaceClass::Water && tag.kind >= 0 && (tag.flags & kSurfaceVerge))
                    fords.surfaces_.push_back(surfaces_.back());
                else if (tag.kind < 0 && (tag.flags & kSurfaceOffroad) && (tag.flags & kSurfaceDerived) &&
                         (va.pattern & 255u) == kPatternAtlasAlpha && IsFlipbookVertex(va) &&
                         std::max({a.y, b.y, c.y}) - std::min({a.y, b.y, c.y}) < 0.0001f)
                    sheets.emplace_back(surfaces_.size() - 1, t);
            }
            continue;
        }
        const float height = FaceHeight(a, b, c, n);
        if (height < kMinWallExtent) continue;
        // (Waterfall sheets have the alpha of their original material: water texels count as opaque,
        // as before.)
        const uint32_t facePattern = va.pattern & 0xFFu;
        if ((facePattern == kPatternAtlasAlpha || facePattern == kPatternWaterfall) &&
            opaqueFraction(va, vb, vc) < kAlphaOpaque)
        {
            ++stats_.alphaOpenFaces;
            continue;
        }
        steep.push_back({F(a), F(b), F(c), F(n)});
        thin.push_back(height < kThinFace ? 1 : 0);
        // Waterfall sheets keyed as the alpha-tested material they were (same passable-material test).
        const uint32_t pattern = facePattern == kPatternWaterfall ? uint32_t(kPatternAtlasAlpha) : facePattern;
        const bool textured = pattern == kPatternAtlas || pattern == kPatternAtlasAlpha;
        material.push_back(textured ? (uint64_t(pattern) << 32 | va.texBase) : 0);
    }

    // What the original drivers go through is not solid: faces a racing line crosses between
    // 0.3 and 1 m above it, and the materials with at least kPassableShare of their faces
    // crossed (light shafts of street lamps).
    std::vector<uint8_t> crossed(steep.size(), 0);
    if (!in.lines.empty() && !steep.empty())
    {
        Grid steepGrid;
        BuildGrid(steepGrid, steep, shape);
        stamp_.assign(steep.size(), 0);
        stampId_ = 0;
        for (const std::vector<XMFLOAT3>* line : in.lines)
        {
            const size_t n = line ? line->size() : 0;
            const size_t segments = in.openLines && n > 0 ? n - 1 : n;
            for (size_t j = 0; j < segments; ++j)
            {
                const XMFLOAT3& p = (*line)[j];
                const XMFLOAT3& q = (*line)[(j + 1) % n];
                Query(steepGrid, std::min(p.x, q.x), std::min(p.z, q.z), std::max(p.x, q.x), std::max(p.z, q.z),
                      scratch_);
                for (uint32_t f : scratch_)
                {
                    const WallFace& w = steep[f];
                    const XMFLOAT3 tri[3] = {w.a, w.b, w.c};
                    float at;
                    bool interior;
                    if (crossed[f] || !CrossesOutline(p, q, tri, at, interior)) continue;
                    const float y = p.y + (q.y - p.y) * at;
                    if (tagged && interior && std::min({w.a.y, w.b.y, w.c.y}) < y &&
                        std::max({w.a.y, w.b.y, w.c.y}) >= y)
                        steep[f].s2LineCrossing = true;
                    if (std::min({w.a.y, w.b.y, w.c.y}) < y + 1.0f && std::max({w.a.y, w.b.y, w.c.y}) > y + 0.3f)
                        crossed[f] = 1;
                }
            }
        }
    }
    std::unordered_map<uint64_t, std::pair<uint32_t, uint32_t>> share; // material: crossed, total
    for (size_t i = 0; i < steep.size(); ++i)
    {
        stats_.crossedFaces += crossed[i];
        if (!material[i]) continue;
        share[material[i]].first += crossed[i];
        ++share[material[i]].second;
    }
    for (const auto& m : share)
        if (m.second.first >= 4 && float(m.second.first) >= kPassableShare * float(m.second.second))
        {
            ++stats_.passableMaterials;
            LogInfo("Collision world: material (pattern %u, atlas %u) is driven through: %u of its %u steep faces "
                    "crossed by the racing lines",
                    uint32_t(m.first >> 32), uint32_t(m.first), m.second.first, m.second.second);
        }

    // In a ford the wheels run on the bed. The animated layer above it
    // should never be picked as a second floor by either chassis or tyre.
    if (!fords.surfaces_.empty() && !sheets.empty())
    {
        BuildGrid(fords.surfaceGrid_, fords.surfaces_, shape);
        size_t keep = 0, next = 0;
        for (size_t i = 0; i < surfaces_.size(); ++i)
        {
            const auto& f = surfaces_[i];
            if (next < sheets.size() && sheets[next].first == i)
            {
                const auto offset = sheets[next++].second;
                // Classify each face at its centre, within the same layer
                // reach as SurfaceHeight. A bridge over a distant bed stays.
                const V3 p = (L(f.a) + L(f.b) + L(f.c)) * (1.0f / 3.0f);
                float y;
                if (fords.SurfaceAbove(p.x, p.z, p.y - 1.5f, p.y - 0.0001f, y))
                {
                    fordSheets_.push_back(offset);
                    continue;
                }
            }
            if (keep != i) surfaces_[keep] = f;
            if (!surfaceEntries_.empty()) surfaceEntries_[keep] = surfaceEntries_[i];
            if (!coveredRoad_.empty()) coveredRoad_[keep] = coveredRoad_[i];
            ++keep;
        }
        surfaces_.resize(keep);
        if (!surfaceEntries_.empty()) surfaceEntries_.resize(keep);
        if (!coveredRoad_.empty()) coveredRoad_.resize(keep);
    }

    if (!roofs_.empty()) BuildGrid(roofGrid_, roofs_, shape);
    // Thin steep faces lying on the road (seam skirts of banked planes, kerb lips) are not
    // walls; thin faces above it (rails, bars) are.
    BuildGrid(surfaceGrid_, surfaces_, shape);
    for (size_t i = 0; i < steep.size(); ++i)
    {
        const WallFace& w = steep[i];
        if (crossed[i] || (material[i] && share[material[i]].first >= 4 &&
                           float(share[material[i]].first) >= kPassableShare * float(share[material[i]].second)))
        {
            ++stats_.passableFaces;
            continue;
        }
        if (thin[i])
        {
            bool onRoad = true;
            for (const XMFLOAT3& p : {w.a, w.b, w.c})
            {
                float y;
                onRoad = onRoad && SurfaceHeight(p.x, p.z, p.y, y) && std::fabs(p.y - y) < 0.15f; // layered roads
            }
            if (onRoad)
            {
                ++stats_.skirtFaces;
                continue;
            }
        }
        walls_.push_back(w);
    }
    BuildGrid(wallGrid_, walls_, shape);
    stamp_.assign(std::max(walls_.size(), surfaces_.size()), 0);
    stampId_ = 0;
    QueryPerformanceCounter(&t1);
    QueryPerformanceFrequency(&freq);
    stats_.surfaceFaces = surfaces_.size();
    stats_.wallFaces = walls_.size();
    stats_.cells = size_t(shape.nx) * shape.nz;
    stats_.buildMs = double(t1.QuadPart - t0.QuadPart) * 1000.0 / double(freq.QuadPart);
}

void CollisionWorld::Merge(const std::vector<std::pair<const CollisionWorld*, XMFLOAT4X4>>& parts)
{
    LARGE_INTEGER t0, t1, freq;
    QueryPerformanceCounter(&t0);
    walls_.clear();
    surfaces_.clear();
    surfaceEntries_.clear(); // different source tables cannot share local entry numbers
    coveredRoad_.clear();
    roofs_.clear();
    roofGrid_ = {};
    fordSheets_.clear();
    stats_ = Stats{};
    float xa = 1e30f, za = 1e30f, xb = -1e30f, zb = -1e30f;
    auto place = [&](const XMFLOAT3& p, const XMMATRIX& m) {
        XMFLOAT3 q;
        XMStoreFloat3(&q, XMVector3TransformCoord(XMLoadFloat3(&p), m));
        xa = std::min(xa, q.x), xb = std::max(xb, q.x);
        za = std::min(za, q.z), zb = std::max(zb, q.z);
        return q;
    };
    auto turn = [](const XMFLOAT3& n, const XMMATRIX& m) {
        XMFLOAT3 q;
        XMStoreFloat3(&q, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&n), m)));
        return q;
    };
    for (const auto& part : parts)
    {
        if (!part.first) continue;
        const XMMATRIX m = XMLoadFloat4x4(&part.second);
        for (const WallFace& w : part.first->walls_)
            walls_.push_back({place(w.a, m), place(w.b, m), place(w.c, m), turn(w.n, m)});
        for (const SurfaceFace& f : part.first->surfaces_)
            surfaces_.push_back({place(f.a, m), place(f.b, m), place(f.c, m), turn(f.n, m)});
        const Stats& s = part.first->stats_;
        stats_.alphaOpenFaces += s.alphaOpenFaces;
        stats_.skirtFaces += s.skirtFaces;
        stats_.crossedFaces += s.crossedFaces;
        stats_.passableFaces += s.passableFaces;
        stats_.passableMaterials += s.passableMaterials;
    }
    Grid shape;
    shape.cell = 4.0f;
    if (xa <= xb)
    {
        shape.x0 = xa - shape.cell;
        shape.z0 = za - shape.cell;
        shape.nx = static_cast<int>(std::ceil((xb + shape.cell - shape.x0) / shape.cell));
        shape.nz = static_cast<int>(std::ceil((zb + shape.cell - shape.z0) / shape.cell));
    }
    BuildGrid(surfaceGrid_, surfaces_, shape);
    BuildGrid(wallGrid_, walls_, shape);
    stamp_.assign(std::max(walls_.size(), surfaces_.size()), 0);
    stampId_ = 0;
    QueryPerformanceCounter(&t1);
    QueryPerformanceFrequency(&freq);
    stats_.surfaceFaces = surfaces_.size();
    stats_.wallFaces = walls_.size();
    stats_.cells = size_t(shape.nx) * shape.nz;
    stats_.buildMs = double(t1.QuadPart - t0.QuadPart) * 1000.0 / double(freq.QuadPart);
}

void CollisionWorld::Query(const Grid& g, float xa, float za, float xb, float zb, std::vector<uint32_t>& out) const
{
    out.clear();
    int i0, k0, i1, k1;
    if (!g.CellRange(xa, za, xb, zb, i0, k0, i1, k1)) return;
    if (++stampId_ == 0)
    {
        std::fill(stamp_.begin(), stamp_.end(), 0u);
        stampId_ = 1;
    }
    for (int k = k0; k <= k1; ++k)
        for (int i = i0; i <= i1; ++i)
        {
            const size_t c = size_t(k) * g.nx + i;
            for (uint32_t j = g.start[c]; j < g.start[c + 1]; ++j)
            {
                const uint32_t f = g.items[j];
                if (stamp_[f] == stampId_) continue;
                stamp_[f] = stampId_;
                out.push_back(f);
            }
        }
}

bool CollisionWorld::SurfaceHeight(float x, float z, float yRef, float& y, XMFLOAT3* normal, int* entry) const
{
    if (entry) *entry = -1;
    uint32_t face;
    if (!NearestSurface(x, z, yRef, y, face)) return false;
    if (normal) *normal = surfaces_[face].n;
    if (entry && !surfaceEntries_.empty()) *entry = surfaceEntries_[face];
    return true;
}

bool CollisionWorld::NearestSurface(float x, float z, float yRef, float& y, uint32_t& face) const
{
    int i0, k0, i1, k1;
    if (!surfaceGrid_.CellRange(x, z, x, z, i0, k0, i1, k1)) return false;
    const size_t cell = size_t(k0) * surfaceGrid_.nx + i0;
    bool found = false;
    float best = 0.0f;
    for (uint32_t j = surfaceGrid_.start[cell]; j < surfaceGrid_.start[cell + 1]; ++j)
    {
        const SurfaceFace& f = surfaces_[surfaceGrid_.items[j]];
        const float d = (f.b.z - f.c.z) * (f.a.x - f.c.x) + (f.c.x - f.b.x) * (f.a.z - f.c.z);
        if (std::fabs(d) < 1e-9f) continue;
        const float w0 = ((f.b.z - f.c.z) * (x - f.c.x) + (f.c.x - f.b.x) * (z - f.c.z)) / d;
        const float w1 = ((f.c.z - f.a.z) * (x - f.c.x) + (f.a.x - f.c.x) * (z - f.c.z)) / d;
        const float w2 = 1.0f - w0 - w1;
        constexpr float kEps = -1e-4f;
        if (w0 < kEps || w1 < kEps || w2 < kEps) continue;
        const float h = w0 * f.a.y + w1 * f.b.y + w2 * f.c.y;
        if (h < yRef - 2.5f || h > yRef + 1.5f) continue;
        if (!found || std::fabs(h - yRef) < std::fabs(best - yRef))
        {
            best = h;
            found = true;
            face = surfaceGrid_.items[j];
        }
    }
    if (found) y = best;
    return found;
}

bool CollisionWorld::ContinueSurface(XMFLOAT3 from, float x, float z, float& height, XMFLOAT2& edge) const
{
    const XMFLOAT3 to{x, 0, z};
    // Clip the motion to each candidate triangle. Sampling just its endpoints
    // would allow a narrow gap or a jump between two overlapping decks.
    struct Span { double lo, hi, y, dy; XMFLOAT2 edge; };
    std::vector<Span> spans;
    GatherSurface(std::min(from.x, to.x), std::min(from.z, to.z),
                  std::max(from.x, to.x), std::max(from.z, to.z), scratch_);
    auto area = [](XMFLOAT3 a, XMFLOAT3 b, XMFLOAT3 p) {
        return (double(b.x) - a.x) * (double(p.z) - a.z) - (double(b.z) - a.z) * (double(p.x) - a.x);
    };
    for (uint32_t id : scratch_)
    {
        const auto& f = surfaces_[id];
        const double d = area(f.a, f.b, f.c);
        if (d == 0) continue;
        double lo = 0, hi = 1;
        XMFLOAT2 exit{};
        auto clip = [&](XMFLOAT3 a, XMFLOAT3 b) {
            double p = area(a, b, from), q = area(a, b, to);
            if (d < 0) { p = -p; q = -q; }
            if (p < 0 && q < 0) return false;
            if (p < 0) lo = std::max(lo, p / (p - q));
            if (q < 0 && p / (p - q) < hi)
            {
                hi = p / (p - q);
                exit = {b.x - a.x, b.z - a.z};
            }
            return lo < hi;
        };
        if (!clip(f.a, f.b) || !clip(f.b, f.c) || !clip(f.c, f.a)) continue;
        auto plane = [&](XMFLOAT3 p) {
            return (area(f.b, f.c, p) * f.a.y + area(f.c, f.a, p) * f.b.y + area(f.a, f.b, p) * f.c.y) / d;
        };
        const double y = plane(from);
        spans.push_back({lo, hi, y, plane(to) - y, exit});
    }

    // Allow roundoff between the float height query and the triangle plane
    // at a seam. Never extend the covered distance to bridge empty space.
    constexpr double seam = .0001;
    double t = 0, y = from.y;
    XMFLOAT2 last{};
    while (t < 1)
    {
        const Span* next = nullptr;
        for (const auto& s : spans)
            if (s.lo <= t && s.hi > t && std::fabs(s.y + s.dy * t - y) <= seam && (!next || s.hi > next->hi))
                next = &s;
        if (!next)
        {
            const float length = std::hypot(last.x, last.y);
            if (length > 0) edge = {last.x / length, last.y / length};
            return false;
        }
        last = next->edge;
        t = next->hi;
        y = next->y + next->dy * t;
    }
    height = float(y);
    return true;
}

bool CollisionWorld::CoveredRoad(XMFLOAT3 p) const
{
    float y;
    if (SurfaceAbove(p.x, p.z, p.y + 2.0f, p.y + 12.0f, y)) return true;
    // Higher vaults still need both a covered carriageway on this
    // level and a solid underside directly over the sample.
    uint32_t floor;
    return !roofs_.empty() && NearestSurface(p.x, p.z, p.y, y, floor) && coveredRoad_[floor] &&
           LowestAbove(roofGrid_, roofs_, p.x, p.z, p.y + 2.0f, std::numeric_limits<float>::max(), y);
}

bool CollisionWorld::SurfaceAbove(float x, float z, float yLo, float yHi, float& y) const
{
    return LowestAbove(surfaceGrid_, surfaces_, x, z, yLo, yHi, y);
}

template <class Face>
bool CollisionWorld::LowestAbove(const Grid& grid, const std::vector<Face>& faces, float x, float z,
                                 float yLo, float yHi, float& y)
{
    int i0, k0, i1, k1;
    if (!grid.CellRange(x, z, x, z, i0, k0, i1, k1)) return false;
    const size_t cell = size_t(k0) * grid.nx + i0;
    bool found = false;
    for (uint32_t j = grid.start[cell]; j < grid.start[cell + 1]; ++j)
    {
        const Face& f = faces[grid.items[j]];
        const float d = (f.b.z - f.c.z) * (f.a.x - f.c.x) + (f.c.x - f.b.x) * (f.a.z - f.c.z);
        if (std::fabs(d) < 1e-9f) continue;
        const float w0 = ((f.b.z - f.c.z) * (x - f.c.x) + (f.c.x - f.b.x) * (z - f.c.z)) / d;
        const float w1 = ((f.c.z - f.a.z) * (x - f.c.x) + (f.a.x - f.c.x) * (z - f.c.z)) / d;
        const float w2 = 1.0f - w0 - w1;
        constexpr float kEps = -1e-4f;
        if (w0 < kEps || w1 < kEps || w2 < kEps) continue;
        const float h = w0 * f.a.y + w1 * f.b.y + w2 * f.c.y;
        if (h <= yLo || h > yHi || (found && h >= y)) continue;
        y = h;
        found = true;
    }
    return found;
}

void CollisionWorld::GatherSurface(float xa, float za, float xb, float zb, std::vector<uint32_t>& out) const
{
    Query(surfaceGrid_, xa, za, xb, zb, out);
    size_t keep = 0;
    for (uint32_t id : out)
    {
        const SurfaceFace& f = surfaces_[id];
        if (std::max({f.a.x, f.b.x, f.c.x}) < xa || std::min({f.a.x, f.b.x, f.c.x}) > xb ||
            std::max({f.a.z, f.b.z, f.c.z}) < za || std::min({f.a.z, f.b.z, f.c.z}) > zb)
            continue;
        out[keep++] = id;
    }
    out.resize(keep);
}

bool CollisionWorld::SurfaceHeightIn(const std::vector<uint32_t>& faces, float x, float z, float yRef, float& y) const
{
    bool found = false;
    float best = 0.0f;
    for (uint32_t id : faces)
    {
        const SurfaceFace& f = surfaces_[id];
        const float d = (f.b.z - f.c.z) * (f.a.x - f.c.x) + (f.c.x - f.b.x) * (f.a.z - f.c.z);
        if (std::fabs(d) < 1e-9f) continue;
        const float w0 = ((f.b.z - f.c.z) * (x - f.c.x) + (f.c.x - f.b.x) * (z - f.c.z)) / d;
        const float w1 = ((f.c.z - f.a.z) * (x - f.c.x) + (f.a.x - f.c.x) * (z - f.c.z)) / d;
        const float w2 = 1.0f - w0 - w1;
        constexpr float kEps = -1e-4f;
        if (w0 < kEps || w1 < kEps || w2 < kEps) continue;
        const float h = w0 * f.a.y + w1 * f.b.y + w2 * f.c.y;
        if (h < yRef - 2.5f || h > yRef + 1.5f) continue;
        if (!found || std::fabs(h - yRef) < std::fabs(best - yRef))
        {
            best = h;
            found = true;
        }
    }
    if (found) y = best;
    return found;
}

bool CollisionWorld::SurfaceTopIn(const std::vector<uint32_t>& faces, float x, float z, float yLo, float yHi,
                                  float maxArea, float& y) const
{
    bool found = false;
    for (uint32_t id : faces)
    {
        const SurfaceFace& f = surfaces_[id];
        const float d = (f.b.z - f.c.z) * (f.a.x - f.c.x) + (f.c.x - f.b.x) * (f.a.z - f.c.z);
        if (std::fabs(d) < 1e-9f) continue;
        const float w0 = ((f.b.z - f.c.z) * (x - f.c.x) + (f.c.x - f.b.x) * (z - f.c.z)) / d;
        const float w1 = ((f.c.z - f.a.z) * (x - f.c.x) + (f.a.x - f.c.x) * (z - f.c.z)) / d;
        const float w2 = 1.0f - w0 - w1;
        constexpr float kEps = -1e-4f;
        if (w0 < kEps || w1 < kEps || w2 < kEps) continue;
        const float h = w0 * f.a.y + w1 * f.b.y + w2 * f.c.y;
        if (h < yLo || h > yHi || (found && h <= y)) continue;
        if (0.5f * Len(Cross(L(f.b) - L(f.a), L(f.c) - L(f.a))) > maxArea) continue;
        y = h;
        found = true;
    }
    return found;
}

bool CollisionWorld::TyreSupport(XMFLOAT3 origin, XMFLOAT3 axle, XMFLOAT3 up, XMFLOAT3 forward,
                                 float x0, float x1, float radius, float& height) const
{
    if (radius <= 0.0f || x1 <= x0) return false;
    const V3 O = L(origin), A = L(axle), U = L(up), Fw = L(forward);
    float xa = 1e9f, xb = -1e9f, za = 1e9f, zb = -1e9f;
    for (float x : {x0, x1})
        for (float z : {-radius, radius})
            for (float h : {-0.5f, 0.8f * radius})
            {
                const V3 p = O + A * x + Fw * z + U * h;
                xa = std::min(xa, p.x), xb = std::max(xb, p.x);
                za = std::min(za, p.z), zb = std::max(zb, p.z);
            }
    static thread_local std::vector<uint32_t> faces;
    GatherSurface(xa - 0.001f, za - 0.001f, xb + 0.001f, zb + 0.001f, faces);
    double best = -1e9;
    const double r = radius;
    auto sample = [&](double z, double h) {
        best = std::max(best, h + std::sqrt(std::max(0.0, r * r - z * z)));
    };
    for (uint32_t id : faces)
    {
        const SurfaceFace& f = surfaces_[id];
        if (Dot(L(f.n), U) <= 0.1f || 0.5f * Len(Cross(L(f.b) - L(f.a), L(f.c) - L(f.a))) > 100.0f) continue;
        Poly p;
        p.n = 3;
        const V3 vertices[3] = {L(f.a), L(f.b), L(f.c)};
        for (int j = 0; j < 3; ++j)
        {
            const V3 d = vertices[j] - O;
            p.p[j] = {Dot(d, A), Dot(d, U), Dot(d, Fw)};
        }
        p = Clip(p, 1, 0, 0, x1);
        p = Clip(p, -1, 0, 0, -x0);
        p = Clip(p, 0, 0, 1, radius);
        p = Clip(p, 0, 0, -1, radius);
        p = Clip(p, 0, -1, 0, 0.5f);
        p = Clip(p, 0, 1, 0, 0.8f * radius);
        for (int j = 0; j < p.n; ++j)
        {
            const P3& a = p.p[j];
            const P3& b = p.p[(j + 1) % p.n];
            sample(a.z, a.h);
            const double dz = double(b.z) - a.z;
            if (std::fabs(dz) < 1e-10) continue;
            // Along an edge the road height is linear in z. Its maximum contact with
            // the circular tread is at an endpoint or where slope = z/sqrt(r*r-z*z).
            const double slope = (double(b.h) - a.h) / dz;
            const double z = r * slope / std::sqrt(1.0 + slope * slope);
            const double t = (z - a.z) / dz;
            if (t > 0.0 && t < 1.0) sample(z, a.h + t * (double(b.h) - a.h));
        }
    }
    if (best <= -1e8) return false;
    height = static_cast<float>(best);
    return true;
}

float CollisionWorld::TreadOverlap(const XMFLOAT4X4& wheel, const std::vector<XMFLOAT3>& tread,
                                   float x0, float x1, float radius, float allowance, float kerb,
                                   const XMFLOAT3* bottom) const
{
    if (tread.empty() || !(radius > 0) || !(x1 > x0)) return 0;
    const V3 origin{wheel._41, wheel._42, wheel._43};
    const V3 axle{wheel._11, wheel._12, wheel._13}, up{wheel._21, wheel._22, wheel._23};
    const V3 forward{wheel._31, wheel._32, wheel._33};
    const float half = .5f * (x1 - x0);
    const V3 centre = origin + axle * (.5f * (x0 + x1));
    const float maxGap = bottom ? .1f * radius : 0;
    const float ex = half * std::fabs(axle.x) + radius * std::sqrt(up.x * up.x + forward.x * forward.x)
                   + maxGap * std::fabs(up.x);
    const float ez = half * std::fabs(axle.z) + radius * std::sqrt(up.z * up.z + forward.z * forward.z)
                   + maxGap * std::fabs(up.z);
    static thread_local std::vector<uint32_t> faces;
    GatherSurface(centre.x - ex, centre.z - ez, centre.x + ex, centre.z + ez, faces);

    // Interpolated replay axes need not be exactly perpendicular.
    const XMMATRIX inverse = XMMatrixInverse(nullptr, XMLoadFloat4x4(&wheel));
    auto local = [&](V3 p) {
        const XMFLOAT3 d = F(p - origin);
        XMFLOAT3 q;
        XMStoreFloat3(&q, XMVector3TransformNormal(XMLoadFloat3(&d), inverse));
        return L(q);
    };
    float best = maxGap > 0 ? -maxGap : allowance;
    for (uint32_t id : faces)
    {
        const SurfaceFace& f = surfaces_[id];
        const V3 n = L(f.n);
        const float u = Dot(up, n), a = Dot(axle, n), b = Dot(forward, n);
        // Most road planes clear even the enclosing cylinder within the allowance.
        const float reach = half * std::fabs(a) + radius * std::sqrt(u * u + b * b);
        const float distance = Dot(centre - L(f.a), n);
        if (u <= .1f || distance + best * u >= reach) continue;
        if (.5f * Len(Cross(L(f.b) - L(f.a), L(f.c) - L(f.a))) > 100.0f) continue;
        const V3 road[] = {local(L(f.a)), local(L(f.b)), local(L(f.c))};
        const float sign = Cross(road[1] - road[0], road[2] - road[0]).y > 0 ? 1.f : -1.f;
        // Each projected road edge bounds a half-plane in the wheel frame.
        // Reject faces that only meet the tyre on an extension of the road.
        struct Edge { float x, z, limit; };
        Edge bounds[3];
        bool outside = false;
        for (int j = 0; j < 3; ++j)
        {
            const V3 v = road[j], edge = (road[(j + 1) % 3] - v) * sign;
            const float limit = edge.x * v.z - edge.z * v.x;
            bounds[j] = {-edge.z, edge.x, limit};
            if (-edge.z * (edge.z > 0 ? x1 : x0) - std::fabs(edge.x) * radius > limit) outside = true;
        }
        if (outside) continue;
        const float plane = Dot(L(f.a) - origin, n);
        // On level road one actual vertex often establishes contact while
        // the enclosing cylinder rules out a lift. Still check other faces.
        if (bottom && best < -allowance && distance + allowance * u >= reach &&
            plane - a * bottom->x - b * bottom->z >= (bottom->y - allowance) * u)
        {
            bool inside = true;
            for (const Edge& edge : bounds)
                if (edge.x * bottom->x + edge.z * bottom->z > edge.limit) inside = false;
            if (inside)
            {
                best = allowance;
                continue;
            }
        }
        float depth = best;
        for (size_t i = 0; i + 2 < tread.size(); i += 3)
        {
            // Store road minus tread height at each corner. It varies linearly
            // over the common polygon, including where two edges cross.
            Poly p;
            p.n = 3;
            for (int j = 0; j < 3; ++j)
            {
                const XMFLOAT3& v = tread[i + j];
                p.p[j] = {v.x, (plane - a * v.x - b * v.z) / u - v.y, v.z};
            }
            if (std::max({p.p[0].h, p.p[1].h, p.p[2].h}) <= depth) continue;
            for (const Edge& edge : bounds)
            {
                p = Clip(p, edge.x, 0, edge.z, edge.limit);
                if (!p.n) break;
            }
            for (int j = 0; j < p.n; ++j) depth = std::max(depth, p.p[j].h);
        }
        // Fade out beyond the support range. A separate layer above the
        // contact patch must not pull the wheel up to its bump stop.
        const float reachUp = std::max(.1f * radius, 2 * kerb);
        if (depth < reachUp) best = std::max(best, std::min(depth, reachUp - depth));
    }
    if (best >= -allowance) return std::max(0.f, best - allowance);
    if (best <= -maxGap) return 0;
    // A rounded shoulder can miss the bank that already supports the
    // suspension cylinder. Never extend a wheel over a clear or missing road.
    float height;
    if (!TyreSupport(F(origin - up * radius), F(axle), F(up), F(forward), x0, x1, radius, height) ||
        height < radius - .0001f || height > radius + .1f * radius) return 0;
    // Blend in past the contact allowance and fade at the outer search limit.
    return std::max({best, 2 * (best + allowance), -maxGap - best});
}

void CollisionWorld::GatherWalls(const Box& box, float margin, std::vector<uint32_t>& out) const
{
    const float ex = std::fabs(box.right.x) * box.halfW + std::fabs(box.fwd.x) * box.halfL + margin;
    const float ez = std::fabs(box.right.z) * box.halfW + std::fabs(box.fwd.z) * box.halfL + margin;
    Query(wallGrid_, box.base.x - ex, box.base.z - ez, box.base.x + ex, box.base.z + ez, out);
}

// A descending car's tilted nose can intersect the end of a slope even though the
// road already levels out under it. Require ground under the whole approach and
// beyond the contact. Missing or conflicting nearby layers retain the collision.
bool CollisionWorld::SupportedLip(const Box& box, float top, float x0, float z0, float x1, float z1) const
{
    const float h = box.clearance;
    x0 -= h;
    z0 -= h;
    x1 += h;
    z1 += h;
    if (!(box.up.y > 0 && h > 0 && x0 < x1 && z0 < z1) || !std::isfinite(x0) || !std::isfinite(x1) ||
        !std::isfinite(z0) || !std::isfinite(z1) || !std::isfinite(top)) return false;
    auto plane = [&](float x, float z) {
        return box.base.y - ((x - box.base.x) * box.up.x + (z - box.base.z) * box.up.z) / box.up.y;
    };
    const float approach = std::max({plane(x0, z0), plane(x0, z1), plane(x1, z0), plane(x1, z1)});
    if (!std::isfinite(approach)) return false;
    const float low = std::max(top, box.base.y) - h;
    std::vector<uint32_t> faces;
    GatherSurface(x0, z0, x1, z1, faces);
    std::vector<Region> gaps{{{x0, z0}, {x1, z0}, {x1, z1}, {x0, z1}}};
    for (uint32_t id : faces)
    {
        const auto& f = surfaces_[id];
        Poly p;
        for (const XMFLOAT3& v : {f.a, f.b, f.c}) p.p[p.n++] = {v.x, v.y, v.z};
        p = Clip(p, -1, 0, 0, -x0);
        p = Clip(p, 1, 0, 0, x1);
        p = Clip(p, 0, 0, -1, -z0);
        p = Clip(p, 0, 0, 1, z1);
        if (p.n < 3) continue;

        // Height on a triangle is affine. The clipped vertices bound the entire
        // patch. Keep checking for a competing floor even after coverage is full.
        float lo = p.p[0].h, hi = lo;
        // A remote deck is irrelevant only if even the least favourable admissible
        // road height is nearer the tilted support plane everywhere on this patch.
        bool below = true, above = true;
        for (int i = 0; i < p.n; ++i)
        {
            const float twice = 2 * plane(p.p[i].x, p.p[i].z);
            if (!std::isfinite(twice) || !std::isfinite(p.p[i].h)) return false;
            below = below && p.p[i].h < twice - top;
            above = above && p.p[i].h > twice - low;
            lo = std::min(lo, p.p[i].h);
            hi = std::max(hi, p.p[i].h);
        }
        if ((below && hi < box.base.y - 2 * h) || (above && lo > box.base.y + 2 * h)) continue;
        // Interpolating a clipped height and evaluating the same pitched plane
        // can differ by a few float steps at the back edge of the rectangle.
        if (!(hi <= top && hi <= approach + 0.0001f && lo > low)) return false;
        if (!gaps.empty() && !SubtractSupport(gaps, f.a, f.b, f.c)) return false;
    }
    return gaps.empty();
}

bool CollisionWorld::DeepestWallContact(const Box& box, const std::vector<uint32_t>& candidates,
                                        WallContact& out) const
{
    const V3 B = L(box.base), R = L(box.right), U = L(box.up), Fw = L(box.fwd);
    const float hw = box.halfW, hl = box.halfL;
    bool any = false;
    for (uint32_t id : candidates)
    {
        const WallFace& w = walls_[id];
        // Face in the box frame.
        Poly poly;
        poly.n = 3;
        const V3 corners[3] = {L(w.a), L(w.b), L(w.c)};
        bool allBelow = true, allAbove = true;
        for (int i = 0; i < 3; ++i)
        {
            const V3 d = corners[i] - B;
            poly.p[i] = {Dot(d, R), Dot(d, U), Dot(d, Fw)};
            allBelow = allBelow && poly.p[i].h < box.clearance;
            allAbove = allAbove && poly.p[i].h > box.height;
        }
        if (allBelow || allAbove) continue;
        // The part of the face inside the body's height band ...
        poly = Clip(poly, 0.0f, -1.0f, 0.0f, -box.clearance); // h >= clearance
        poly = Clip(poly, 0.0f, 1.0f, 0.0f, box.height);      // h <= height
        if (poly.n == 0) continue;
        // ... against the footprint rectangle (2D SAT in the road plane).
        float axes[8][2];
        int na = 0;
        axes[na][0] = 1.0f, axes[na++][1] = 0.0f;
        axes[na][0] = 0.0f, axes[na++][1] = 1.0f;
        const V3 nf = L(w.n);
        float fx = Dot(nf, R), fz = Dot(nf, Fw);
        const float fl = std::sqrt(fx * fx + fz * fz);
        int faceAxis = -1;
        if (fl > 0.2f)
        {
            faceAxis = na;
            axes[na][0] = fx / fl, axes[na++][1] = fz / fl;
        }
        for (int i = 0; i < poly.n && na < 8 && poly.n > 1; ++i)
        {
            const P3& p = poly.p[i];
            const P3& q = poly.p[(i + 1) % poly.n];
            const float ex = q.x - p.x, ez = q.z - p.z;
            const float el = std::sqrt(ex * ex + ez * ez);
            if (el < 1e-3f) continue;
            axes[na][0] = ez / el, axes[na++][1] = -ex / el;
            if (poly.n == 2) break;
        }
        float minDepth = 1e30f, faceDepth = 1e30f, sideDepth = 1e30f;
        float minDir[2] = {0, 0}, faceDir[2] = {0, 0}, sideDir[2] = {0, 0};
        bool separated = false;
        for (int a = 0; a < na && !separated; ++a)
        {
            const float ax = axes[a][0], az = axes[a][1];
            const float rad = hw * std::fabs(ax) + hl * std::fabs(az);
            float lo, hi;
            Project(poly, ax, az, lo, hi);
            if (lo >= rad || hi <= -rad)
            {
                separated = true;
                break;
            }
            // Push the box away from the side the face lies on.
            const bool faceOnPlus = lo + hi >= 0.0f;
            const float depth = faceOnPlus ? rad - lo : hi + rad;
            const float sgn = faceOnPlus ? -1.0f : 1.0f;
            if (depth < minDepth)
            {
                minDepth = depth;
                minDir[0] = ax * sgn, minDir[1] = az * sgn;
            }
            if (a == faceAxis)
            {
                faceDepth = depth;
                faceDir[0] = ax * sgn, faceDir[1] = az * sgn;
            }
            if (a == 0)
            {
                sideDepth = depth;
                sideDir[0] = ax * sgn, sideDir[1] = az * sgn;
            }
        }
        if (separated) continue;
        // Prefer the face normal (no snagging on the seams between the faces of one wall) unless
        // another axis is clearly shallower (pillar sides, the end of a barrier).
        float depth = minDepth, dx = minDir[0], dz = minDir[1];
        if (faceAxis >= 0 && faceDepth <= minDepth + 0.15f)
        {
            depth = faceDepth;
            dx = faceDir[0], dz = faceDir[1];
        }
        // A face across the car's path that overlaps only the edge of the footprint (a car close
        // along a wall meets the end face of a structure flush with it, or clips a pillar): the
        // car is pushed sideways past it, not stopped.
        if (std::fabs(fz) > 0.7f * fl && sideDepth < kGlancingDepth)
        {
            depth = sideDepth;
            dx = sideDir[0], dz = sideDir[1];
        }
        if (any && depth <= out.depth) continue;
        // Contact point: centre of the face part inside the box.
        Poly in = Clip(poly, 1.0f, 0.0f, 0.0f, hw);
        in = Clip(in, -1.0f, 0.0f, 0.0f, hw);
        in = Clip(in, 0.0f, 0.0f, 1.0f, hl);
        in = Clip(in, 0.0f, 0.0f, -1.0f, hl);
        if (w.s2LineCrossing && in.n >= 3 && box.clearance > 0)
        {
            const float top = std::max({w.a.y, w.b.y, w.c.y});
            if (top < box.base.y + box.clearance && std::min({w.a.y, w.b.y, w.c.y}) < box.base.y)
            {
                float xa = box.base.x, xb = xa, za = box.base.z, zb = za;
                for (int i = 0; i < in.n; ++i)
                {
                    const auto& p = in.p[i];
                    const V3 at = B + R * p.x + U * p.h + Fw * p.z;
                    xa = std::min(xa, at.x);
                    xb = std::max(xb, at.x);
                    za = std::min(za, at.z);
                    zb = std::max(zb, at.z);
                }
                if (SupportedLip(box, top, xa, za, xb, zb)) continue;
            }
        }
        P3 c = {0, 0, 0};
        const Poly& src = in.n ? in : poly;
        for (int i = 0; i < src.n; ++i)
        {
            c.x += src.p[i].x;
            c.h += src.p[i].h;
            c.z += src.p[i].z;
        }
        c.x /= float(src.n), c.h /= float(src.n), c.z /= float(src.n);
        c.x = std::max(-hw, std::min(hw, c.x));
        c.z = std::max(-hl, std::min(hl, c.z));
        out.depth = depth;
        out.dir = F(R * dx + Fw * dz);
        out.point = F(B + R * c.x + U * c.h + Fw * c.z);
        any = true;
    }
    return any;
}

float CollisionWorld::OutlineWallDepth(const Box& box, const std::vector<XMFLOAT2>& outline,
                                       const std::vector<uint32_t>& candidates) const
{
    if (outline.size() < 3) return 0.0f;
    const V3 B = L(box.base), R = L(box.right), U = L(box.up), Fw = L(box.fwd);
    float deepest = 0.0f;
    for (uint32_t id : candidates)
    {
        const WallFace& w = walls_[id];
        Poly poly;
        poly.n = 3;
        const V3 corners[3] = {L(w.a), L(w.b), L(w.c)};
        for (int i = 0; i < 3; ++i)
        {
            const V3 d = corners[i] - B;
            poly.p[i] = {Dot(d, R), Dot(d, U), Dot(d, Fw)};
        }
        poly = Clip(poly, 0.0f, -1.0f, 0.0f, -box.clearance);
        poly = Clip(poly, 0.0f, 1.0f, 0.0f, box.height);
        if (poly.n == 0) continue;
        float depth = 1e30f;
        auto axis = [&](float ax, float az) {
            const float l = std::sqrt(ax * ax + az * az);
            if (l < 1e-6f) return;
            ax /= l, az /= l;
            float lo, hi, olo = 1e30f, ohi = -1e30f;
            Project(poly, ax, az, lo, hi);
            for (const XMFLOAT2& p : outline) olo = std::min(olo, p.x * ax + p.y * az), ohi = std::max(ohi, p.x * ax + p.y * az);
            depth = std::min(depth, std::min(ohi - lo, hi - olo));
        };
        for (size_t i = 0; i < outline.size() && depth > 0.0f; ++i)
        {
            const XMFLOAT2& p = outline[i];
            const XMFLOAT2& q = outline[(i + 1) % outline.size()];
            axis(q.y - p.y, -(q.x - p.x));
        }
        axis(Dot(L(w.n), R), Dot(L(w.n), Fw));
        for (int i = 0; i < poly.n && depth > 0.0f && poly.n > 1; ++i)
        {
            const P3& p = poly.p[i];
            const P3& q = poly.p[(i + 1) % poly.n];
            axis(q.z - p.z, -(q.x - p.x));
        }
        if (depth < 1e29f) deepest = std::max(deepest, depth);
    }
    return deepest;
}

void CollisionWorld::SideRoom(const Box& slab, float maxDist, float& left, float& right) const
{
    left = right = maxDist;
    Box area = slab;
    area.halfW = maxDist;
    GatherWalls(area, 0.0f, scratch_);
    const V3 B = L(slab.base), R = L(slab.right), U = L(slab.up), Fw = L(slab.fwd);
    const float hl = slab.halfL;
    // The road across the slab, outwards from the line (cross slopes, lanes at other levels):
    // heights are measured from it. A step of more than kMaxRise between two samples is an
    // obstacle, not road: the level stays.
    constexpr int kHalf = 16;
    constexpr float kMaxRise = 0.3f;
    const float stepX = maxDist / float(kHalf);
    float ground[2 * kHalf + 1];
    ground[kHalf] = 0.0f;
    for (int dir = -1; dir <= 1; dir += 2)
        for (int i = 1; i <= kHalf; ++i)
        {
            const float prev = ground[kHalf + dir * (i - 1)];
            const V3 p = B + R * (float(dir * i) * stepX);
            float y;
            const bool road = SurfaceHeight(p.x, p.z, p.y + prev, y) && std::fabs(y - p.y - prev) <= kMaxRise;
            ground[kHalf + dir * i] = road ? y - p.y : prev;
        }
    auto groundAt = [&](float x) {
        const float f = std::max(0.0f, std::min(float(2 * kHalf) - 1e-3f, x / stepX + float(kHalf)));
        const int i = int(f);
        return ground[i] + (ground[i + 1] - ground[i]) * (f - float(i));
    };
    for (uint32_t id : scratch_)
    {
        const WallFace& w = walls_[id];
        const V3 corners[3] = {L(w.a), L(w.b), L(w.c)};
        Poly poly;
        poly.n = 3;
        int before = 0, after = 0, below = 0, above = 0;
        for (int i = 0; i < 3; ++i)
        {
            const V3 d = corners[i] - B;
            poly.p[i] = {Dot(d, R), Dot(d, U), Dot(d, Fw)};
            poly.p[i].h -= groundAt(poly.p[i].x);
            before += poly.p[i].z < -hl;
            after += poly.p[i].z > hl;
            below += poly.p[i].h < slab.clearance;
            above += poly.p[i].h > slab.height;
        }
        if (before == 3 || after == 3 || below == 3 || above == 3) continue;
        poly = Clip(poly, 0.0f, 0.0f, 1.0f, hl);
        poly = Clip(poly, 0.0f, 0.0f, -1.0f, hl);
        poly = Clip(poly, 0.0f, -1.0f, 0.0f, -slab.clearance);
        poly = Clip(poly, 0.0f, 1.0f, 0.0f, slab.height);
        if (poly.n == 0) continue;
        float lo = poly.p[0].x, hi = lo;
        for (int i = 1; i < poly.n; ++i) lo = std::min(lo, poly.p[i].x), hi = std::max(hi, poly.p[i].x);
        if (lo > 0.0f) right = std::min(right, lo);
        else if (hi < 0.0f) left = std::min(left, -hi);
    }
}

float CollisionWorld::RayWall(XMFLOAT3 origin, XMFLOAT3 dir, float maxDist) const
{
    const V3 o = L(origin), d = L(dir);
    const V3 e = o + d * maxDist;
    Query(wallGrid_, std::min(o.x, e.x), std::min(o.z, e.z), std::max(o.x, e.x), std::max(o.z, e.z), scratch_);
    float best = maxDist;
    for (uint32_t id : scratch_)
    {
        const WallFace& w = walls_[id];
        // Moller-Trumbore, two-sided.
        const V3 a = L(w.a), e1 = L(w.b) - a, e2 = L(w.c) - a;
        const V3 p = Cross(d, e2);
        const float det = Dot(e1, p);
        if (std::fabs(det) < 1e-9f) continue;
        const float inv = 1.0f / det;
        const V3 s = o - a;
        const float u = Dot(s, p) * inv;
        if (u < 0.0f || u > 1.0f) continue;
        const V3 q = Cross(s, e1);
        const float v = Dot(d, q) * inv;
        if (v < 0.0f || u + v > 1.0f) continue;
        const float t = Dot(e2, q) * inv;
        if (t > 0.0f && t < best) best = t;
    }
    return best;
}
