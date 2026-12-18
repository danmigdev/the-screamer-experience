#include "Vegetation.h"

#include "Scene.h"

#include <chrono>
#include <cmath>
#include <cstring>

using namespace DirectX;

namespace
{
struct ChunkReader
{
    const uint8_t* d;
    size_t n, p = 0;
    bool ok = true;

    void Bytes(void* dst, size_t k)
    {
        if (!ok || p + k > n)
        {
            ok = false;
            return;
        }
        std::memcpy(dst, d + p, k);
        p += k;
    }
    uint32_t U32()
    {
        uint32_t v = 0;
        Bytes(&v, 4);
        return v;
    }
    float F32()
    {
        float v = 0;
        Bytes(&v, 4);
        return v;
    }
};

uint64_t BucketKey(int bx, int bz)
{
    return (uint64_t(uint32_t(bx)) << 32) | uint32_t(bz);
}

// Separating-axis test of a 2D triangle (xz) against an axis-aligned square.
bool TriangleOverlapsSquare(const XMFLOAT2 t[3], float x0, float z0, float size)
{
    const float x1 = x0 + size, z1 = z0 + size;
    float minx = std::min({t[0].x, t[1].x, t[2].x}), maxx = std::max({t[0].x, t[1].x, t[2].x});
    float minz = std::min({t[0].y, t[1].y, t[2].y}), maxz = std::max({t[0].y, t[1].y, t[2].y});
    if (maxx < x0 || minx > x1 || maxz < z0 || minz > z1) return false;
    const XMFLOAT2 corners[4] = {{x0, z0}, {x1, z0}, {x1, z1}, {x0, z1}};
    for (int e = 0; e < 3; ++e)
    {
        const XMFLOAT2 a = t[e], b = t[(e + 1) % 3], c = t[(e + 2) % 3];
        const float nx = -(b.y - a.y), nz = b.x - a.x;
        const float side = nx * (c.x - a.x) + nz * (c.y - a.y);
        bool allOut = true;
        for (const XMFLOAT2& q : corners)
        {
            const float s = nx * (q.x - a.x) + nz * (q.y - a.y);
            if (side >= 0.0f ? s >= 0.0f : s <= 0.0f)
            {
                allOut = false;
                break;
            }
        }
        if (allOut) return false;
    }
    return true;
}
} // namespace

bool ParseVegetationChunk(const uint8_t* data, size_t size, VegetationData& out, size_t* used)
{
    ChunkReader r{data, size};
    char magic[4] = {};
    r.Bytes(magic, 4);
    if (!r.ok || std::memcmp(magic, "VEG1", 4) != 0) return false;
    const uint32_t version = r.U32();
    if (version != 1) return false;
    const uint32_t layers = r.U32();
    out.layerSize = r.U32();
    if (!r.ok || layers > 64 || out.layerSize != 256) return false;
    out.layerTexBase.resize(layers);
    for (uint32_t& b : out.layerTexBase) b = r.U32();
    out.vertexStart = r.U32();
    out.vertexCount = r.U32();
    const uint32_t protos = r.U32();
    if (!r.ok || protos > 100000) return false;
    out.prototypes.resize(protos);
    for (VegetationPrototype& p : out.prototypes)
    {
        p.kind = r.U32();
        p.lod0Start = r.U32();
        p.lod0Count = r.U32();
        p.lod1Start = r.U32();
        p.lod1Count = r.U32();
        p.centre.x = r.F32();
        p.centre.y = r.F32();
        p.centre.z = r.F32();
        p.radius = r.F32();
        p.height = r.F32();
    }
    const uint32_t count = r.U32();
    if (!r.ok || count > 1000000) return false;
    out.instances.resize(count);
    r.Bytes(out.instances.data(), size_t(count) * sizeof(VegetationInstance));
    if (!r.ok || out.vertexCount > 50000000) return false;
    out.wind.resize(out.vertexCount);
    r.Bytes(out.wind.data(), size_t(out.vertexCount) * sizeof(VegetationWindVertex));
    out.classicStart = r.U32();
    out.classicCount = r.U32();
    const uint32_t grass = r.U32();
    if (!r.ok || grass > 50000000) return false;
    out.grassTris.resize(grass);
    if (grass) r.Bytes(out.grassTris.data(), size_t(grass) * 4);
    out.windDefault.dir.x = r.F32();
    out.windDefault.dir.y = r.F32();
    out.windDefault.strength = r.F32();
    out.windDefault.gust = r.F32();
    if (!r.ok) return false;
    for (const VegetationInstance& i : out.instances)
        if (i.proto >= protos) return false;
    if (used) *used = r.p;
    return true;
}

uint32_t GrassHash(uint32_t x)
{
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    x ^= x >> 16;
    return x;
}

void GrassCellPoint(int cx, int cz, float& x, float& z, uint32_t& hash)
{
    hash = GrassHash((uint32_t(cx) * 73856093u) ^ (uint32_t(cz) * 19349663u) ^ 0x5bd1e995u);
    x = (float(cx) + 0.1f + 0.8f * float(hash & 0xFFFFu) / 65536.0f) * kGrassCell;
    z = (float(cz) + 0.1f + 0.8f * float(hash >> 16) / 65536.0f) * kGrassCell;
}

// The jittered point of a far cell (same as CSGrassFar).
static void FarCellPoint(int cx, int cz, float& x, float& z)
{
    const uint32_t h = GrassHash((uint32_t(cx) * 83492791u) ^ (uint32_t(cz) * 297121507u) ^ 0x27d4eb2du);
    x = (float(cx) + 0.1f + 0.8f * float(h & 0xFFFFu) / 65536.0f) * kFarGrassCell;
    z = (float(cz) + 0.1f + 0.8f * float(h >> 16) / 65536.0f) * kFarGrassCell;
}

float VegetationLodDistance(float radius)
{
    return std::clamp(45.0f + 3.0f * radius, 55.0f, 110.0f);
}

float VegetationImpostorDistance(float radius)
{
    return std::max(220.0f, 20.0f * radius);
}

float VegetationDrawDistance(float fogDensity, float farZ)
{
    const float fog = fogDensity > 1e-6f ? 3.5f / fogDensity : farZ;
    return std::max(60.0f, std::min(fog, 0.95f * farZ));
}

float GrassDistanceScale(const XMFLOAT4X4& m, float renderHeight)
{
    // Row-vector view x projection: column 1's xyz is the view's up axis times the projection's
    // y scale (the view rotation is orthonormal), so its length is that scale.
    const float p11 = std::sqrt(m.m[0][1] * m.m[0][1] + m.m[1][1] * m.m[1][1] + m.m[2][1] * m.m[2][1]);
    const float pixels = 0.5f * std::max(renderHeight, 1.0f) * p11;
    if (!(pixels > 1e-3f)) return 1.0f;
    return std::clamp(kGrassRefPixels / pixels, 0.5f, 2.0f);
}

void FarCardSize(float e, float& width, float& height)
{
    const float r = std::max(e, kFarGrassStart) / kFarGrassStart;
    width = 0.42f * std::pow(r, 0.75f);
    height = 0.42f * std::pow(r, 0.12f);
}

float FarCardProbability(float e)
{
    const float r = std::max(e, kFarGrassStart) / kFarGrassStart;
    const float area = kFarGrassArea / std::sqrt(r);
    float w, h;
    FarCardSize(e, w, h);
    return area / (std::min(w, 1.5f) * h * 0.45f) * kFarGrassCell * kFarGrassCell;
}

void FrustumPlanes(const XMFLOAT4X4& m, XMFLOAT4 planes[4])
{
    // Row-vector convention: clip = p * M, so clip.x = dot(p, column 0) ...
    auto col = [&](int c) { return XMFLOAT4(m.m[0][c], m.m[1][c], m.m[2][c], m.m[3][c]); };
    const XMFLOAT4 c0 = col(0), c1 = col(1), c3 = col(3);
    const XMFLOAT4 raw[4] = {{c3.x + c0.x, c3.y + c0.y, c3.z + c0.z, c3.w + c0.w},
                             {c3.x - c0.x, c3.y - c0.y, c3.z - c0.z, c3.w - c0.w},
                             {c3.x + c1.x, c3.y + c1.y, c3.z + c1.z, c3.w + c1.w},
                             {c3.x - c1.x, c3.y - c1.y, c3.z - c1.z, c3.w - c1.w}};
    for (int k = 0; k < 4; ++k)
    {
        const float len = std::sqrt(raw[k].x * raw[k].x + raw[k].y * raw[k].y + raw[k].z * raw[k].z);
        const float inv = len > 1e-12f ? 1.0f / len : 0.0f;
        planes[k] = XMFLOAT4(raw[k].x * inv, raw[k].y * inv, raw[k].z * inv, raw[k].w * inv);
    }
}

void GrassField::Build(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                       const std::vector<uint32_t>& grassTris, uint32_t blockEnd)
{
    tris_.clear();
    tiles_.clear();
    buckets_.clear();
    farTiles_.clear();
    farY_.clear();
    farBuckets_.clear();
    ground_.clear();
    area_ = 0.0;
    masked_ = 0;
    for (size_t& c : farClear_) c = 0;
    fill_ = FillStats{};
    const float tileSize = kGrassCell * kGrassTileCells;
    const float farTileSize = kFarGrassCell * kFarTileCells;
    // feat/glitch-fixes' ground fill (vertex colour alpha 254 on all three corners; rebuilt plants,
    // bit 0x4000, fade by their alpha): it lies 0.25 m under every piece of the track and spreads
    // the nearest ground's material (often grass) over the void around it, kilometres out. Grass
    // grows on it only where it is the visible ground near the road: not under other ground (the
    // track's own grass terrain included), not farther than kFillReach from the track's own
    // ground faces (round 2: the fill made 3-8x the grass triangles).
    auto isFill = [&](uint32_t t) {
        for (int j = 0; j < 3; ++j)
        {
            const Vertex& v = vertices[indices[size_t(t) * 3 + j]];
            if ((v.pattern & 0x4000u) != 0 || (v.color >> 24) != kGroundFillAlpha) return false;
        }
        return true;
    };
    std::vector<uint8_t> fillTri;
    float fx0 = 1e30f, fz0 = 1e30f, fx1 = -1e30f, fz1 = -1e30f;
    for (uint32_t t : grassTris)
    {
        if (size_t(t) * 3 + 2 >= indices.size()) continue;
        if (fillTri.size() <= t) fillTri.resize(size_t(t) + 1, 0);
        if (!isFill(t)) continue;
        fillTri[t] = 1;
        ++fill_.triangles;
        for (int j = 0; j < 3; ++j)
        {
            const XMFLOAT3& q = vertices[indices[size_t(t) * 3 + j]].pos;
            fx0 = std::min(fx0, q.x), fx1 = std::max(fx1, q.x), fz0 = std::min(fz0, q.z), fz1 = std::max(fz1, q.z);
        }
    }
    // Near the track: a grid of kNearCell squares over the fill's grass, marked where the track's
    // own ground faces (not the fill) lie, grown by kFillReach (chamfer distance).
    constexpr float kNearCell = 8.0f;
    const int nearR = int(std::ceil(kFillReach / kNearCell));
    int nnx = 0, nnz = 0;
    std::vector<uint16_t> nearDist;
    if (fill_.triangles > 0)
    {
        fx0 -= kNearCell, fz0 -= kNearCell, fx1 += kNearCell, fz1 += kNearCell;
        nnx = int((fx1 - fx0) / kNearCell) + 1;
        nnz = int((fz1 - fz0) / kNearCell) + 1;
        if (int64_t(nnx) * nnz > 16000000) nnx = nnz = 0; // malformed: no fill grass at all
        nearDist.assign(size_t(nnx) * nnz, uint16_t(0xFFFF));
        const uint32_t end = std::min<uint32_t>(blockEnd, static_cast<uint32_t>(indices.size()));
        for (uint32_t t = 0; nnx > 0 && t * 3 + 2 < end; ++t)
        {
            if (t < fillTri.size() && fillTri[t]) continue;
            const Vertex& a = vertices[indices[t * 3]];
            const Vertex& b = vertices[indices[t * 3 + 1]];
            const Vertex& c = vertices[indices[t * 3 + 2]];
            if ((a.color >> 24) == kGroundFillAlpha && (a.pattern & 0x4000u) == 0 && isFill(t)) continue; // fill, not grass
            const float ux = b.pos.x - a.pos.x, uy = b.pos.y - a.pos.y, uz = b.pos.z - a.pos.z;
            const float vx = c.pos.x - a.pos.x, vy = c.pos.y - a.pos.y, vz = c.pos.z - a.pos.z;
            const float nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
            const float len = std::sqrt(nx * nx + ny * ny + nz * nz);
            if (len < 1e-9f || std::fabs(ny) / len < 0.5f) continue; // ground only
            const int i0 = std::max(0, int((std::min({a.pos.x, b.pos.x, c.pos.x}) - fx0) / kNearCell));
            const int i1 = std::min(nnx - 1, int((std::max({a.pos.x, b.pos.x, c.pos.x}) - fx0) / kNearCell));
            const int k0 = std::max(0, int((std::min({a.pos.z, b.pos.z, c.pos.z}) - fz0) / kNearCell));
            const int k1 = std::min(nnz - 1, int((std::max({a.pos.z, b.pos.z, c.pos.z}) - fz0) / kNearCell));
            if ((int64_t(i1) - i0 + 1) * (int64_t(k1) - k0 + 1) > 4096) continue; // huge planes are not the road
            for (int k = k0; k <= k1; ++k)
                for (int i = i0; i <= i1; ++i) nearDist[size_t(k) * nnx + i] = 0;
        }
        // Two-pass chamfer distance (cells, 3-4 weights / 3).
        auto at = [&](int i, int k) -> uint16_t& { return nearDist[size_t(k) * nnx + i]; };
        for (int k = 0; k < nnz; ++k)
            for (int i = 0; i < nnx; ++i)
            {
                uint32_t d = at(i, k);
                if (i > 0) d = std::min<uint32_t>(d, at(i - 1, k) + 3u);
                if (k > 0) d = std::min<uint32_t>(d, at(i, k - 1) + 3u);
                if (i > 0 && k > 0) d = std::min<uint32_t>(d, at(i - 1, k - 1) + 4u);
                if (i + 1 < nnx && k > 0) d = std::min<uint32_t>(d, at(i + 1, k - 1) + 4u);
                at(i, k) = uint16_t(std::min<uint32_t>(d, 0xFFFFu));
            }
        for (int k = nnz - 1; k >= 0; --k)
            for (int i = nnx - 1; i >= 0; --i)
            {
                uint32_t d = at(i, k);
                if (i + 1 < nnx) d = std::min<uint32_t>(d, at(i + 1, k) + 3u);
                if (k + 1 < nnz) d = std::min<uint32_t>(d, at(i, k + 1) + 3u);
                if (i + 1 < nnx && k + 1 < nnz) d = std::min<uint32_t>(d, at(i + 1, k + 1) + 4u);
                if (i > 0 && k + 1 < nnz) d = std::min<uint32_t>(d, at(i - 1, k + 1) + 4u);
                at(i, k) = uint16_t(std::min<uint32_t>(d, 0xFFFFu));
            }
    }
    (void)nearR;
    auto nearTrack = [&](float x, float z, float reach) {
        if (nnx <= 0) return false;
        const int i = int((x - fx0) / kNearCell), k = int((z - fz0) / kNearCell);
        if (i < 0 || k < 0 || i >= nnx || k >= nnz) return false;
        return nearDist[size_t(k) * nnx + i] <= uint32_t(3 * int(std::ceil(reach / kNearCell)));
    };
    // Blockers: ground faces of the track that are not grass (road, kerbs, pavements), opaque.
    constexpr float kBlockCell = 4.0f;
    // A blade can lean through an upright face even when the root is
    // behind it. Bound the root offset (0.08), height (0.875), curl,
    // lean and full gust in BladePoint. This also covers a far card
    // rotating around its centre and blades flattened by a tyre.
    constexpr float kReach = 1.45f;
    struct Wall
    {
        XMFLOAT2 footprint[3];
        float bottom, top;
    };
    std::unordered_map<uint64_t, std::vector<Wall>> walls;
    std::unordered_map<uint64_t, std::vector<uint32_t>> blockers;
    std::unordered_map<uint64_t, std::vector<uint32_t>> grassOver; // the track's grass terrain: covers the fill
    {
        std::vector<uint8_t> isGrass(indices.size() / 3 + 1, 0);
        for (uint32_t t : grassTris)
            if (t < isGrass.size()) isGrass[t] = 1;
        const uint32_t end = std::min<uint32_t>(blockEnd, static_cast<uint32_t>(indices.size()));
        for (uint32_t t = 0; t * 3 + 2 < end; ++t)
        {
            if (isGrass[t] && (fill_.triangles == 0 || (t < fillTri.size() && fillTri[t]))) continue;
            const Vertex& a = vertices[indices[t * 3]];
            const uint32_t pat = a.pattern & 0xFFu;
            if (pat != 0 && pat != 5 && pat != 6) continue;
            const Vertex& b = vertices[indices[t * 3 + 1]];
            const Vertex& c = vertices[indices[t * 3 + 2]];
            const float ux = b.pos.x - a.pos.x, uy = b.pos.y - a.pos.y, uz = b.pos.z - a.pos.z;
            const float vx = c.pos.x - a.pos.x, vy = c.pos.y - a.pos.y, vz = c.pos.z - a.pos.z;
            const float nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
            const float len = std::sqrt(nx * nx + ny * ny + nz * nz);
            if (len < 1e-9f) continue;
            if (std::fabs(ny) < 0.5f * len)
            {
                // Bin the finite wall expanded by the reach so each
                // grass cell only needs to search its own bucket.
                const Wall wall = {{{a.pos.x, a.pos.z}, {b.pos.x, b.pos.z}, {c.pos.x, c.pos.z}},
                                   std::min({a.pos.y, b.pos.y, c.pos.y}), std::max({a.pos.y, b.pos.y, c.pos.y})};
                const int x0 = int(std::floor((std::min({a.pos.x, b.pos.x, c.pos.x}) - kReach) / kBlockCell));
                const int x1 = int(std::floor((std::max({a.pos.x, b.pos.x, c.pos.x}) + kReach) / kBlockCell));
                const int z0 = int(std::floor((std::min({a.pos.z, b.pos.z, c.pos.z}) - kReach) / kBlockCell));
                const int z1 = int(std::floor((std::max({a.pos.z, b.pos.z, c.pos.z}) + kReach) / kBlockCell));
                if ((int64_t(x1) - x0 + 1) * (int64_t(z1) - z0 + 1) > 100000) continue;
                for (int x = x0; x <= x1; ++x)
                    for (int z = z0; z <= z1; ++z) walls[BucketKey(x, z)].push_back(wall);
                continue;
            }
            if (pat == 6) continue; // alpha-tested ground decals such as painted shadows
            const int x0 = int(std::floor(std::min({a.pos.x, b.pos.x, c.pos.x}) / kBlockCell));
            const int x1 = int(std::floor(std::max({a.pos.x, b.pos.x, c.pos.x}) / kBlockCell));
            const int z0 = int(std::floor(std::min({a.pos.z, b.pos.z, c.pos.z}) / kBlockCell));
            const int z1 = int(std::floor(std::max({a.pos.z, b.pos.z, c.pos.z}) / kBlockCell));
            if ((int64_t(x1) - x0 + 1) * (int64_t(z1) - z0 + 1) > 100000) continue;
            auto& map = isGrass[t] ? grassOver : blockers;
            for (int x = x0; x <= x1; ++x)
                for (int z = z0; z <= z1; ++z) map[BucketKey(x, z)].push_back(t);
        }
    }
    // Test the footprint even when it projects to a line. The grass
    // and the wall must be on the same level. Far cards follow the
    // slope at both ends and can reach farther vertically than blades.
    auto crossesWall = [&](float x, float z, float y, bool farCard) {
        const auto it = walls.find(BucketKey(int(std::floor(x / kBlockCell)), int(std::floor(z / kBlockCell))));
        if (it == walls.end()) return false;
        for (const Wall& wall : it->second)
        {
            if (wall.bottom > y + (farCard ? 2.0f : 0.9f) || wall.top < y - (farCard ? 1.4f : 0.06f)) continue;
            if (TriangleOverlapsSquare(wall.footprint, x - kReach, z - kReach, 2 * kReach)) return true;
        }
        return false;
    };
    // Height of a blocker triangle above (x, z), or false outside it.
    auto heightOn = [&](uint32_t t, float x, float z, float& h) {
        const XMFLOAT3 &p0 = vertices[indices[t * 3]].pos, &p1 = vertices[indices[t * 3 + 1]].pos,
                       &p2 = vertices[indices[t * 3 + 2]].pos;
        const float det = (p1.x - p0.x) * (p2.z - p0.z) - (p2.x - p0.x) * (p1.z - p0.z);
        if (std::fabs(det) < 1e-9f) return false;
        const float l1 = ((x - p0.x) * (p2.z - p0.z) - (p2.x - p0.x) * (z - p0.z)) / det;
        const float l2 = ((p1.x - p0.x) * (z - p0.z) - (x - p0.x) * (p1.z - p0.z)) / det;
        if (l1 < -1e-4f || l2 < -1e-4f || l1 + l2 > 1.0f + 1e-4f) return false;
        h = p0.y + (p1.y - p0.y) * l1 + (p2.y - p0.y) * l2;
        return true;
    };
    // Another ground surface 0 .. 2 m above (x, z, y): blockers (road, kerbs), and for the fill
    // also the track's own grass terrain.
    auto coveredAt = [&](float x, float z, float y, bool withGrassOver) {
        const uint64_t key = BucketKey(int(std::floor(x / kBlockCell)), int(std::floor(z / kBlockCell)));
        for (const auto* map : {&blockers, withGrassOver ? &grassOver : nullptr})
        {
            if (!map) continue;
            auto it = map->find(key);
            if (it == map->end()) continue;
            for (uint32_t bt : it->second)
            {
                float hb;
                if (heightOn(bt, x, z, hb) && hb - y > -0.06f && hb - y < 2.0f) return true;
            }
        }
        return false;
    };
    // Any blocker cell within reach of the square [x0, x0 + size]^2 (far tiles: most have none).
    auto blockersNear = [&](float x0, float z0, float size, float reach, bool withGrassOver) {
        const int bx0 = int(std::floor((x0 - reach) / kBlockCell)), bx1 = int(std::floor((x0 + size + reach) / kBlockCell));
        const int bz0 = int(std::floor((z0 - reach) / kBlockCell)), bz1 = int(std::floor((z0 + size + reach) / kBlockCell));
        for (int x = bx0; x <= bx1; ++x)
            for (int z = bz0; z <= bz1; ++z)
            {
                if (blockers.count(BucketKey(x, z))) return true;
                if (withGrassOver && grassOver.count(BucketKey(x, z))) return true;
            }
        return false;
    };
    std::vector<GrassTile> nearNew, farNew;
    for (uint32_t t : grassTris)
    {
        if (size_t(t) * 3 + 2 >= indices.size()) continue;
        const bool fill = t < fillTri.size() && fillTri[t] != 0;
        const uint32_t i0 = indices[t * 3], i1 = indices[t * 3 + 1], i2 = indices[t * 3 + 2];
        if (i0 >= vertices.size() || i1 >= vertices.size() || i2 >= vertices.size()) continue;
        ground_.push_back(t); // the grass-ground pass shades every grass triangle, fill included
        const Vertex &a = vertices[i0], &b = vertices[i1], &c = vertices[i2];
        GrassTriangle g = {};
        g.p0 = a.pos;
        g.p1 = b.pos;
        g.p2 = c.pos;
        g.uv0 = a.uv;
        g.uv1 = b.uv;
        g.uv2 = c.uv;
        g.texBase = a.texBase;
        g.texSize = a.texSize;
        // Terrain blend (tools/terrain_blend.py; pattern bit 31, colour R = share of the
        // neighbouring ground): the grass thins out towards it, 8 bits per corner (Vegetation.hlsl
        // GrassWear). The visible grass falls off a little faster than the share (x 1.4).
        auto wear = [](const Vertex& v) {
            return HasTerrainBlend(v.pattern) ? std::min(255u, (v.color & 255u) * 14u / 10u) : 0u;
        };
        g.pad0 = wear(a) | (wear(b) << 8) | (wear(c) << 16);
        const XMVECTOR ab = XMLoadFloat3(&b.pos) - XMLoadFloat3(&a.pos);
        const XMVECTOR ac = XMLoadFloat3(&c.pos) - XMLoadFloat3(&a.pos);
        const double triArea = 0.5 * XMVectorGetX(XMVector3Length(XMVector3Cross(ab, ac)));
        const uint32_t id = static_cast<uint32_t>(tris_.size());
        nearNew.clear();
        farNew.clear();
        const XMFLOAT2 t2[3] = {{a.pos.x, a.pos.z}, {b.pos.x, b.pos.z}, {c.pos.x, c.pos.z}};
        const float minx = std::min({a.pos.x, b.pos.x, c.pos.x}), maxx = std::max({a.pos.x, b.pos.x, c.pos.x});
        const float minz = std::min({a.pos.z, b.pos.z, c.pos.z}), maxz = std::max({a.pos.z, b.pos.z, c.pos.z});
        const float ymin = std::min({a.pos.y, b.pos.y, c.pos.y}), ymax = std::max({a.pos.y, b.pos.y, c.pos.y});
        const float det = (b.pos.x - a.pos.x) * (c.pos.z - a.pos.z) - (c.pos.x - a.pos.x) * (b.pos.z - a.pos.z);
        // Barycentric weights (l1, l2) of a point; the plane's height there (also outside).
        auto bary = [&](float x, float z, float& l1, float& l2) {
            l1 = ((x - a.pos.x) * (c.pos.z - a.pos.z) - (c.pos.x - a.pos.x) * (z - a.pos.z)) / det;
            l2 = ((b.pos.x - a.pos.x) * (z - a.pos.z) - (x - a.pos.x) * (b.pos.z - a.pos.z)) / det;
        };
        auto planeY = [&](float l1, float l2) { return a.pos.y + (b.pos.y - a.pos.y) * l1 + (c.pos.y - a.pos.y) * l2; };
        const int tx0 = int(std::floor(minx / tileSize)), tx1 = int(std::floor(maxx / tileSize));
        const int tz0 = int(std::floor(minz / tileSize)), tz1 = int(std::floor(maxz / tileSize));
        if ((int64_t(tx1) - tx0 + 1) * (int64_t(tz1) - tz0 + 1) > 4000000) continue; // malformed
        for (int tx = tx0; tx <= tx1; ++tx)
            for (int tz = tz0; tz <= tz1; ++tz)
            {
                if (!TriangleOverlapsSquare(t2, tx * tileSize, tz * tileSize, tileSize)) continue;
                if (fill && !nearTrack((tx + 0.5f) * tileSize, (tz + 0.5f) * tileSize, kFillReach)) continue; // far out
                GrassTile tile = {id, tx * kGrassTileCells, tz * kGrassTileCells, 0u, 0u, ymin, ymax, 0u};
                // Cells whose blade point lies under another ground surface (0 .. 2 m above).
                for (int j = 0; j < kGrassTileCells * kGrassTileCells && std::fabs(det) > 1e-9f; ++j)
                {
                    float x, z, l1, l2;
                    uint32_t hsh;
                    GrassCellPoint(tile.cellX + j % kGrassTileCells, tile.cellZ + j / kGrassTileCells, x, z, hsh);
                    bary(x, z, l1, l2);
                    if (l1 < 0.0f || l2 < 0.0f || l1 + l2 > 1.0f) continue;
                    const float y = planeY(l1, l2);
                    if (coveredAt(x, z, y, fill) || crossesWall(x, z, y, false))
                    {
                        if (j < 32) tile.maskLo |= 1u << j;
                        else tile.maskHi |= 1u << (j - 32);
                        ++masked_;
                    }
                }
                if (tile.maskLo == 0xFFFFFFFFu && tile.maskHi == 0xFFFFFFFFu) continue; // all under the road
                nearNew.push_back(tile);
            }
        // Far tiles: 2 bits of road clearance per far cell (rings of 8 samples at
        // kFarClearanceRing): the card is narrowed to fit, or left out next to the road.
        const int fx0t = int(std::floor(minx / farTileSize)), fx1t = int(std::floor(maxx / farTileSize));
        const int fz0t = int(std::floor(minz / farTileSize)), fz1t = int(std::floor(maxz / farTileSize));
        for (int tx = fx0t; tx <= fx1t && std::fabs(det) > 1e-9f; ++tx)
            for (int tz = fz0t; tz <= fz1t; ++tz)
            {
                const float sx = tx * farTileSize, sz = tz * farTileSize;
                if (!TriangleOverlapsSquare(t2, sx, sz, farTileSize)) continue;
                if (fill && !nearTrack(sx + 0.5f * farTileSize, sz + 0.5f * farTileSize, kFarFillReach)) continue;
                const bool anyBlocker = blockersNear(sx, sz, farTileSize, kFarClearanceRing[2] + 0.1f, fill);
                uint32_t words[4] = {};
                bool any = false;
                for (int j = 0; j < kFarTileCells * kFarTileCells; ++j)
                {
                    float x, z, l1, l2;
                    FarCellPoint(tx * kFarTileCells + j % kFarTileCells, tz * kFarTileCells + j / kFarTileCells, x, z);
                    bary(x, z, l1, l2);
                    if (l1 < 0.0f || l2 < 0.0f || l1 + l2 > 1.0f) continue; // another triangle's cell
                    const float y = planeY(l1, l2);
                    uint32_t cls = crossesWall(x, z, y, true) ? 0u : 3u;
                    if (anyBlocker && cls != 0)
                    {
                        if (coveredAt(x, z, y, fill)) cls = 0;
                        // 8 samples on the inner ring, 16 on the outer ones (thin kerbs between).
                        for (int ring = 0; ring < 3 && cls == 3; ++ring)
                            for (int s = 0, n = ring ? 16 : 8; s < n; ++s)
                            {
                                const float ang = 6.2831853f * float(s) / float(n) + 0.19635f * (ring & 1);
                                const float qx = x + kFarClearanceRing[ring] * std::cos(ang);
                                const float qz = z + kFarClearanceRing[ring] * std::sin(ang);
                                float m1, m2;
                                bary(qx, qz, m1, m2);
                                if (coveredAt(qx, qz, planeY(m1, m2), false))
                                {
                                    cls = uint32_t(ring);
                                    break;
                                }
                            }
                    }
                    ++farClear_[cls];
                    words[j / 16] |= cls << ((j % 16) * 2);
                    any |= cls != 0;
                }
                if (!any) continue;
                GrassTile tile = {id, tx * kFarTileCells, tz * kFarTileCells, words[0], words[1], 0.0f, 0.0f, 0u};
                std::memcpy(&tile.yMin, &words[2], 4);
                std::memcpy(&tile.yMax, &words[3], 4);
                farNew.push_back(tile);
            }
        if (fill && nearNew.empty() && farNew.empty()) continue; // fill: kept where it grows grass
        tris_.push_back(g);
        area_ += triArea;
        if (fill)
        {
            ++fill_.kept;
            fill_.tiles += nearNew.size();
            fill_.area += triArea;
        }
        for (const GrassTile& tile : nearNew)
        {
            const uint32_t k = static_cast<uint32_t>(tiles_.size());
            tiles_.push_back(tile);
            const float cx = (tile.cellX + 0.5f * kGrassTileCells) * kGrassCell, cz = (tile.cellZ + 0.5f * kGrassTileCells) * kGrassCell;
            buckets_[BucketKey(int(std::floor(cx / kBucket)), int(std::floor(cz / kBucket)))].push_back(k);
        }
        for (const GrassTile& tile : farNew)
        {
            const uint32_t k = static_cast<uint32_t>(farTiles_.size());
            farTiles_.push_back(tile);
            farY_.push_back(XMFLOAT2(ymin, ymax));
            const float cx = (tile.cellX + 0.5f * kFarTileCells) * kFarGrassCell, cz = (tile.cellZ + 0.5f * kFarTileCells) * kFarGrassCell;
            farBuckets_[BucketKey(int(std::floor(cx / kFarBucket)), int(std::floor(cz / kFarBucket)))].push_back(k);
        }
    }
}

void GrassField::Select(const XMFLOAT3& eye, const XMFLOAT4X4& viewProj, std::vector<GrassTile>& out,
                        size_t maxTiles, float scale) const
{
    out.clear();
    if (tiles_.empty()) return;
    XMFLOAT4 planes[4];
    FrustumPlanes(viewProj, planes);
    const float tileSize = kGrassCell * kGrassTileCells;
    const float R = kGrassMaxDistance / std::max(scale, 0.1f); // effective -> metres
    const int bx0 = int(std::floor((eye.x - R) / kBucket)), bx1 = int(std::floor((eye.x + R) / kBucket));
    const int bz0 = int(std::floor((eye.z - R) / kBucket)), bz1 = int(std::floor((eye.z + R) / kBucket));
    std::vector<std::pair<float, uint32_t>> found;
    for (int bx = bx0; bx <= bx1; ++bx)
        for (int bz = bz0; bz <= bz1; ++bz)
        {
            auto it = buckets_.find(BucketKey(bx, bz));
            if (it == buckets_.end()) continue;
            for (uint32_t k : it->second)
            {
                const GrassTile& t = tiles_[k];
                const float x0 = t.cellX * kGrassCell, z0 = t.cellZ * kGrassCell;
                const float y0 = t.yMin, y1 = t.yMax + 1.2f; // blades up to ~1 m
                const float dx = std::max({x0 - eye.x, 0.0f, eye.x - (x0 + tileSize)});
                const float dy = std::max({y0 - eye.y, 0.0f, eye.y - y1});
                const float dz = std::max({z0 - eye.z, 0.0f, eye.z - (z0 + tileSize)});
                const float d2 = dx * dx + dy * dy + dz * dz;
                if (d2 > R * R) continue;
                const XMFLOAT3 c(x0 + tileSize * 0.5f, (y0 + y1) * 0.5f, z0 + tileSize * 0.5f);
                const XMFLOAT3 e(tileSize * 0.5f, (y1 - y0) * 0.5f, tileSize * 0.5f);
                bool inside = true;
                for (const XMFLOAT4& p : planes)
                {
                    const float dist = p.x * c.x + p.y * c.y + p.z * c.z + p.w;
                    const float rad = std::fabs(p.x) * e.x + std::fabs(p.y) * e.y + std::fabs(p.z) * e.z;
                    if (dist < -rad)
                    {
                        inside = false;
                        break;
                    }
                }
                if (inside) found.push_back({d2, k});
            }
        }
    if (found.size() > maxTiles)
    {
        std::nth_element(found.begin(), found.begin() + maxTiles, found.end());
        found.resize(maxTiles);
    }
    out.reserve(found.size());
    for (const auto& f : found) out.push_back(tiles_[f.second]);
}

void GrassField::SelectFar(const XMFLOAT3& eye, const XMFLOAT4X4& viewProj, float nearM, float farM,
                           std::vector<GrassTile>& out, size_t maxTiles) const
{
    out.clear();
    if (farTiles_.empty()) return;
    XMFLOAT4 planes[4];
    FrustumPlanes(viewProj, planes);
    const float tileSize = kFarGrassCell * kFarTileCells;
    const int bx0 = int(std::floor((eye.x - farM) / kFarBucket)), bx1 = int(std::floor((eye.x + farM) / kFarBucket));
    const int bz0 = int(std::floor((eye.z - farM) / kFarBucket)), bz1 = int(std::floor((eye.z + farM) / kFarBucket));
    std::vector<std::pair<float, uint32_t>> found;
    for (int bx = bx0; bx <= bx1; ++bx)
        for (int bz = bz0; bz <= bz1; ++bz)
        {
            auto it = farBuckets_.find(BucketKey(bx, bz));
            if (it == farBuckets_.end()) continue;
            for (uint32_t k : it->second)
            {
                const GrassTile& t = farTiles_[k];
                const float x0 = t.cellX * kFarGrassCell, z0 = t.cellZ * kFarGrassCell;
                const float y0 = farY_[k].x, y1 = farY_[k].y + 1.0f;
                const float dx = std::max({x0 - eye.x, 0.0f, eye.x - (x0 + tileSize)});
                const float dy = std::max({y0 - eye.y, 0.0f, eye.y - y1});
                const float dz = std::max({z0 - eye.z, 0.0f, eye.z - (z0 + tileSize)});
                const float d2 = dx * dx + dy * dy + dz * dz;
                if (d2 > farM * farM) continue;
                // Entirely nearer than the band: its farthest corner.
                const float fx = std::max(std::fabs(x0 - eye.x), std::fabs(x0 + tileSize - eye.x));
                const float fy = std::max(std::fabs(y0 - eye.y), std::fabs(y1 - eye.y));
                const float fz = std::max(std::fabs(z0 - eye.z), std::fabs(z0 + tileSize - eye.z));
                if (fx * fx + fy * fy + fz * fz < nearM * nearM) continue;
                const XMFLOAT3 c(x0 + tileSize * 0.5f, (y0 + y1) * 0.5f, z0 + tileSize * 0.5f);
                const XMFLOAT3 e(tileSize * 0.5f, (y1 - y0) * 0.5f, tileSize * 0.5f);
                bool inside = true;
                for (const XMFLOAT4& p : planes)
                {
                    const float dist = p.x * c.x + p.y * c.y + p.z * c.z + p.w;
                    const float rad = std::fabs(p.x) * e.x + std::fabs(p.y) * e.y + std::fabs(p.z) * e.z;
                    if (dist < -rad)
                    {
                        inside = false;
                        break;
                    }
                }
                if (inside) found.push_back({d2, k});
            }
        }
    if (found.size() > maxTiles)
    {
        std::nth_element(found.begin(), found.begin() + maxTiles, found.end());
        found.resize(maxTiles);
    }
    std::sort(found.begin(), found.end()); // front to back
    out.reserve(found.size());
    for (const auto& f : found) out.push_back(farTiles_[f.second]);
}

void SelectVegetation(const VegetationData& veg, const XMFLOAT3& eye, const XMFLOAT4X4& viewProj,
                      VegetationDrawList& out, VegetationLodState* state, const VegetationSelectParams& params)
{
    out.records.clear();
    out.ranges.clear();
    out.triangles = 0;
    out.visible = out.lod0 = out.impostors = out.fading = out.faded = 0;
    XMFLOAT4 planes[4];
    FrustumPlanes(viewProj, planes);
    const size_t P = veg.prototypes.size(), N = veg.instances.size();
    std::vector<std::vector<VegetationDrawRecord>> bins(P * kVegLods);
    // A first frame or a camera cut settles every plant at its distance's LOD (no fade).
    bool snap = state == nullptr || !state->valid || state->lod.size() != N;
    if (state)
    {
        if (state->lod.size() != N)
        {
            state->lod.assign(N, 0);
            state->from.assign(N, 0);
            state->t.assign(N, 1.0f);
        }
        if (state->valid)
        {
            const float jx = eye.x - state->lastEye.x, jy = eye.y - state->lastEye.y, jz = eye.z - state->lastEye.z;
            if (jx * jx + jy * jy + jz * jz > kVegJumpDistance * kVegJumpDistance) snap = true;
        }
        state->lastEye = eye;
        state->valid = true;
    }
    const float D = params.drawDistance;
    const float fadeStep = std::clamp(params.dt, 0.0f, 0.25f) / kVegFadeSeconds;
    for (uint32_t k = 0; k < N; ++k)
    {
        const VegetationInstance& in = veg.instances[k];
        const VegetationPrototype& pr = veg.prototypes[in.proto];
        const float cx = pr.centre.x * in.scale, cz = pr.centre.z * in.scale;
        const XMFLOAT3 c(in.pos.x + cx * in.cosYaw - cz * in.sinYaw, in.pos.y + pr.centre.y * in.scale,
                         in.pos.z + cx * in.sinYaw + cz * in.cosYaw);
        const float rr = pr.radius * in.scale;
        const float d = std::sqrt((c.x - eye.x) * (c.x - eye.x) + (c.y - eye.y) * (c.y - eye.y) +
                                  (c.z - eye.z) * (c.z - eye.z));
        const float lodD = VegetationLodDistance(rr);
        const float impD = params.impostors ? VegetationImpostorDistance(rr) : 1e30f;
        // LOD with hysteresis: a plant leaves its LOD only once the distance is past the switch
        // distance by the hysteresis, so a camera hovering at the threshold does not flip it.
        uint8_t lod, from;
        float t;
        if (snap)
        {
            lod = from = uint8_t(d < lodD ? 0 : (d < impD ? 1 : 2));
            t = 1.0f;
        }
        else
        {
            const uint8_t cur = state->lod[k];
            uint8_t want = cur;
            if (cur == 0 && d > lodD + kVegLodHysteresis) want = d > impD + kVegImpostorHysteresis ? 2 : 1;
            else if (cur == 1 && d < lodD - kVegLodHysteresis) want = 0;
            else if (cur == 1 && d > impD + kVegImpostorHysteresis) want = 2;
            else if (cur == 2 && d < impD - kVegImpostorHysteresis) want = d < lodD - kVegLodHysteresis ? 0 : 1;
            if (!params.impostors && want == 2) want = 1;
            from = state->from[k];
            t = state->t[k];
            if (want != cur)
            {
                // Back to where a running fade came from: continue it from where it is.
                t = (t < 1.0f && from == want) ? 1.0f - t : 0.0f;
                from = cur;
                ++state->transitions;
            }
            lod = want;
            t = std::min(1.0f, t + fadeStep);
        }
        if (state)
        {
            state->lod[k] = lod;
            state->from[k] = from;
            state->t[k] = t;
        }
        const float r = rr * 1.15f; // + wind sway
        bool inside = true;
        for (const XMFLOAT4& p : planes)
            if (p.x * c.x + p.y * c.y + p.z * c.z + p.w < -r)
            {
                inside = false;
                break;
            }
        if (!inside) continue;
        if (!state && params.legacyBand)
        {
            // feat/vegetation: LOD0 below lodD, a fixed-dither band of kVegFadeBand metres, LOD1.
            ++out.visible;
            const size_t b0 = size_t(in.proto) * kVegLods;
            if (d < lodD)
            {
                bins[b0].push_back({k, kDitherAll});
                ++out.lod0;
            }
            else if (d < lodD + kVegFadeBand)
            {
                const float x = (d - lodD) / kVegFadeBand;
                bins[b0].push_back({k, PackDither(0.0f, 1.0f - x)});
                bins[b0 + 1].push_back({k, PackDither(1.0f - x, 1.0f)});
                ++out.lod0;
                ++out.fading;
            }
            else
                bins[b0 + 1].push_back({k, kDitherAll});
            continue;
        }
        // Far fade tied to the fog: plants emerge from the haze over the last fifth.
        const float alpha = std::clamp((D - d) / (0.2f * D), 0.0f, 1.0f);
        if (alpha <= 0.0f) continue;
        ++out.visible;
        if (alpha < 1.0f) ++out.faded;
        // Complementary dither ranges: the new LOD covers [0, t a), the old one [t a, a).
        if (t >= 1.0f || from == lod)
            bins[size_t(in.proto) * kVegLods + lod].push_back({k, alpha >= 1.0f ? kDitherAll : PackDither(0.0f, alpha)});
        else
        {
            bins[size_t(in.proto) * kVegLods + lod].push_back({k, PackDither(0.0f, t * alpha)});
            bins[size_t(in.proto) * kVegLods + from].push_back({k, PackDither(t * alpha, alpha)});
            ++out.fading;
        }
        if (lod == 0 || (from == 0 && t < 1.0f)) ++out.lod0;
        if (lod == 2 || (from == 2 && t < 1.0f)) ++out.impostors;
    }
    for (uint32_t b = 0; b < bins.size(); ++b)
    {
        if (bins[b].empty()) continue;
        const uint32_t proto = b / kVegLods, lod = b % kVegLods;
        out.ranges.push_back({proto, lod, static_cast<uint32_t>(out.records.size()),
                              static_cast<uint32_t>(bins[b].size())});
        out.records.insert(out.records.end(), bins[b].begin(), bins[b].end());
        const VegetationPrototype& pr = veg.prototypes[proto];
        const uint64_t tris = lod == 0 ? pr.lod0Count / 3 : (lod == 1 ? pr.lod1Count / 3 : 2);
        out.triangles += tris * bins[b].size();
    }
}

// ---- Vegetation layers and impostors ----------------------------------------------------------

float CoverageOf(const std::vector<uint8_t>& rgba)
{
    const size_t n = rgba.size() / 4;
    size_t covered = 0;
    for (size_t i = 0; i < n; ++i) covered += rgba[i * 4 + 3] > 127;
    return n ? float(covered) / float(n) : 0.0f;
}

void DownsampleRgba(const std::vector<uint8_t>& src, uint32_t size, std::vector<uint8_t>& dst, bool alpha, float coverage0)
{
    const uint32_t h = std::max(1u, size / 2);
    dst.assign(size_t(h) * h * 4, 0);
    std::vector<float> a(size_t(h) * h);
    for (uint32_t y = 0; y < h; ++y)
        for (uint32_t x = 0; x < h; ++x)
        {
            float acc[4] = {}, wsum = 0.0f;
            for (uint32_t dy = 0; dy < 2; ++dy)
                for (uint32_t dx = 0; dx < 2; ++dx)
                {
                    const uint8_t* p = &src[((size_t(std::min(2 * y + dy, size - 1)) * size) + std::min(2 * x + dx, size - 1)) * 4];
                    const float w = alpha ? (p[3] / 255.0f + 0.02f) : 1.0f; // colour weighted by coverage
                    for (int c = 0; c < 3; ++c) acc[c] += p[c] * w;
                    acc[3] += p[3];
                    wsum += w;
                }
            uint8_t* q = &dst[(size_t(y) * h + x) * 4];
            for (int c = 0; c < 3; ++c) q[c] = static_cast<uint8_t>(std::clamp(acc[c] / wsum + 0.5f, 0.0f, 255.0f));
            a[size_t(y) * h + x] = acc[3] / 4.0f / 255.0f;
        }
    float scale = 1.0f;
    if (alpha && coverage0 > 0.0f)
    {
        float lo = 0.25f, hi = 4.0f;
        for (int it = 0; it < 16; ++it)
        {
            scale = 0.5f * (lo + hi);
            size_t covered = 0;
            for (float v : a) covered += v * scale > 0.5f;
            const float cov = float(covered) / float(a.size());
            if (cov > coverage0) hi = scale;
            else lo = scale;
        }
    }
    for (size_t i = 0; i < a.size(); ++i)
        dst[i * 4 + 3] = static_cast<uint8_t>(std::clamp(a[i] * scale * 255.0f + 0.5f, 0.0f, 255.0f));
}

void VegetationLayers(const VegetationData& veg, const std::vector<uint8_t>* atlas, uint32_t aw, uint32_t ah,
                      std::vector<std::vector<uint8_t>>& levels, uint32_t& mips)
{
    const uint32_t L = static_cast<uint32_t>(veg.layerTexBase.size()), S = veg.layerSize;
    mips = 1;
    while ((S >> mips) >= 1 && mips < 16) ++mips;
    levels.assign(size_t(L) * mips, {});
    for (uint32_t l = 0; l < L; ++l)
    {
        std::vector<uint8_t>& m0 = levels[size_t(l) * mips];
        m0.assign(size_t(S) * S * 4, 255);
        const size_t row0 = veg.layerTexBase[l] / 256;
        if (atlas && aw == 256 && row0 + S <= ah) std::memcpy(m0.data(), atlas->data() + row0 * 256 * 4, m0.size());
        bool alpha = false;
        for (size_t i = 0; i < size_t(S) * S; ++i) alpha |= m0[i * 4 + 3] < 255;
        const float cov0 = CoverageOf(m0);
        for (uint32_t m = 1; m < mips; ++m)
            DownsampleRgba(levels[size_t(l) * mips + m - 1], std::max(1u, S >> (m - 1)), levels[size_t(l) * mips + m], alpha,
                           cov0);
    }
}

bool BakeImpostors(const VegetationData& veg, const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                   const std::vector<std::vector<uint8_t>>& layers, uint32_t layerSize, uint32_t mips, ImpostorAtlas& out)
{
    const auto t0 = std::chrono::steady_clock::now();
    const uint32_t P = static_cast<uint32_t>(veg.prototypes.size()), V = kImpostorViews, S = kImpostorSize, SS = 2 * S;
    out = ImpostorAtlas{};
    out.prototypes = P;
    out.color.assign(size_t(P) * V * S * S * 4, 0);
    out.normal.assign(size_t(P) * V * S * S * 4, 0);
    out.coverage.assign(P, 0.0f);
    if (P == 0 || layerSize == 0 || mips == 0) return false;
    const uint32_t L = static_cast<uint32_t>(veg.layerTexBase.size());
    std::vector<float> depth(size_t(SS) * SS), col(size_t(SS) * SS * 3), nrm(size_t(SS) * SS * 3);
    std::vector<uint8_t> kind(size_t(SS) * SS); // 0 empty, 1 bark, 2 leaf, 3 snow
    std::vector<float> rgb(size_t(S) * S * 3), nn(size_t(S) * S * 3), kd(size_t(S) * S), cov(size_t(S) * S);
    for (uint32_t p = 0; p < P; ++p)
    {
        const VegetationPrototype& pr = veg.prototypes[p];
        const XMFLOAT3 c = pr.centre;
        const float r = std::max(pr.radius, 0.05f);
        double covSum = 0.0;
        for (uint32_t v = 0; v < V; ++v)
        {
            const float phi = 6.2831853f * float(v) / float(V);
            const float dx = std::cos(phi), dz = std::sin(phi); // towards the viewer
            const float rx = -std::sin(phi), rz = std::cos(phi); // the view's right
            std::fill(depth.begin(), depth.end(), -1e30f);
            std::fill(kind.begin(), kind.end(), uint8_t(0));
            for (uint32_t i = pr.lod1Start; i + 2 < pr.lod1Start + pr.lod1Count && i + 2 < indices.size(); i += 3)
            {
                uint32_t vi[3];
                float sx[3], sy[3], sz[3];
                bool ok = true;
                for (int j = 0; j < 3; ++j)
                {
                    vi[j] = indices[i + j];
                    if (vi[j] < veg.vertexStart || vi[j] >= veg.vertexStart + veg.vertexCount || vi[j] >= vertices.size())
                    {
                        ok = false;
                        break;
                    }
                    const XMFLOAT3& q = vertices[vi[j]].pos;
                    const float qx = q.x - c.x, qy = q.y - c.y, qz = q.z - c.z;
                    sx[j] = (0.5f + (qx * rx + qz * rz) / (2.0f * r)) * SS;
                    sy[j] = (0.5f - qy / (2.0f * r)) * SS;
                    sz[j] = qx * dx + qz * dz;
                }
                if (!ok) continue;
                const float area = (sx[1] - sx[0]) * (sy[2] - sy[0]) - (sx[2] - sx[0]) * (sy[1] - sy[0]);
                if (std::fabs(area) < 1e-6f) continue;
                const VegetationWindVertex& wv = veg.wind[vi[0] - veg.vertexStart];
                const uint32_t layer = std::min<uint32_t>(wv.layer, L ? L - 1 : 0);
                const bool leaf = (wv.flags & 1u) != 0, snow = (wv.flags & 8u) != 0;
                // Mip by the texels a pixel spans on this triangle.
                const XMFLOAT2 &u0 = vertices[vi[0]].uv, &u1 = vertices[vi[1]].uv, &u2 = vertices[vi[2]].uv;
                const float uvArea = std::fabs((u1.x - u0.x) * (u2.y - u0.y) - (u2.x - u0.x) * (u1.y - u0.y)) *
                                     (float(layerSize) / 256.0f) * (float(layerSize) / 256.0f);
                const float tpp = std::sqrt(uvArea / std::fabs(area));
                const uint32_t mip = std::min<uint32_t>(mips - 1, tpp > 1.0f ? uint32_t(std::floor(std::log2(tpp))) : 0u);
                const uint32_t ms = std::max(1u, layerSize >> mip);
                const std::vector<uint8_t>& tex = layers[size_t(layer) * mips + mip];
                const int x0 = std::max(0, int(std::floor(std::min({sx[0], sx[1], sx[2]}))));
                const int x1 = std::min(int(SS) - 1, int(std::ceil(std::max({sx[0], sx[1], sx[2]}))));
                const int y0 = std::max(0, int(std::floor(std::min({sy[0], sy[1], sy[2]}))));
                const int y1 = std::min(int(SS) - 1, int(std::ceil(std::max({sy[0], sy[1], sy[2]}))));
                for (int y = y0; y <= y1; ++y)
                    for (int x = x0; x <= x1; ++x)
                    {
                        const float px = x + 0.5f, py = y + 0.5f;
                        const float w1 = ((px - sx[0]) * (sy[2] - sy[0]) - (sx[2] - sx[0]) * (py - sy[0])) / area;
                        const float w2 = ((sx[1] - sx[0]) * (py - sy[0]) - (px - sx[0]) * (sy[1] - sy[0])) / area;
                        const float w0 = 1.0f - w1 - w2;
                        if (w0 < 0.0f || w1 < 0.0f || w2 < 0.0f) continue;
                        const float z = w0 * sz[0] + w1 * sz[1] + w2 * sz[2];
                        const size_t pix = size_t(y) * SS + x;
                        if (z <= depth[pix]) continue;
                        const float uu = (w0 * u0.x + w1 * u1.x + w2 * u2.x) / 256.0f;
                        const float vv = (w0 * u0.y + w1 * u1.y + w2 * u2.y) / 256.0f;
                        const uint32_t tx = std::min(ms - 1, uint32_t((uu - std::floor(uu)) * ms));
                        const uint32_t ty = std::min(ms - 1, uint32_t((vv - std::floor(vv)) * ms));
                        const uint8_t* texel = &tex[(size_t(ty) * ms + tx) * 4];
                        if (leaf && texel[3] < 128) continue; // alpha test (coverage-preserving mips)
                        depth[pix] = z;
                        float vc[3] = {};
                        for (int j = 0; j < 3; ++j)
                        {
                            const uint32_t cc = vertices[vi[j]].color;
                            const float wj = j == 0 ? w0 : (j == 1 ? w1 : w2);
                            vc[0] += wj * float(cc & 255u) / 255.0f;
                            vc[1] += wj * float((cc >> 8) & 255u) / 255.0f;
                            vc[2] += wj * float((cc >> 16) & 255u) / 255.0f;
                        }
                        for (int k = 0; k < 3; ++k) col[pix * 3 + k] = texel[k] / 255.0f * vc[k];
                        const XMFLOAT3 &n0 = vertices[vi[0]].normal, &n1 = vertices[vi[1]].normal, &n2 = vertices[vi[2]].normal;
                        float n[3] = {w0 * n0.x + w1 * n1.x + w2 * n2.x, w0 * n0.y + w1 * n1.y + w2 * n2.y,
                                      w0 * n0.z + w1 * n1.z + w2 * n2.z};
                        const float len = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
                        for (float& e : n) e = len > 1e-6f ? e / len : 0.0f;
                        if (!leaf && n[0] * dx + n[2] * dz < 0.0f) // bark: two-sided, towards the viewer
                            for (float& e : n) e = -e;
                        for (int k = 0; k < 3; ++k) nrm[pix * 3 + k] = n[k];
                        kind[pix] = uint8_t(snow ? 3 : (leaf ? 2 : 1));
                    }
            }
            // 2 x 2 -> 1: coverage, mean colour / normal of the covered samples.
            size_t covered = 0;
            for (uint32_t y = 0; y < S; ++y)
                for (uint32_t x = 0; x < S; ++x)
                {
                    float cs[3] = {}, ns[3] = {}, ks = 0.0f;
                    int n = 0;
                    for (uint32_t sy2 = 0; sy2 < 2; ++sy2)
                        for (uint32_t sx2 = 0; sx2 < 2; ++sx2)
                        {
                            const size_t pix = size_t(2 * y + sy2) * SS + (2 * x + sx2);
                            if (!kind[pix]) continue;
                            for (int k = 0; k < 3; ++k)
                            {
                                cs[k] += col[pix * 3 + k];
                                ns[k] += nrm[pix * 3 + k];
                            }
                            ks += kind[pix] == 1 ? 0.0f : (kind[pix] == 2 ? 0.5f : 1.0f);
                            ++n;
                        }
                    const size_t o = size_t(y) * S + x;
                    cov[o] = n / 4.0f;
                    kd[o] = n ? ks / n : -1.0f; // -1: empty (dilated below)
                    for (int k = 0; k < 3; ++k)
                    {
                        rgb[o * 3 + k] = n ? cs[k] / n : 0.0f;
                        nn[o * 3 + k] = ns[k];
                    }
                    covered += cov[o] >= 0.5f;
                }
            // Colours and normals bleed into the empty texels around (no dark fringe when the
            // filtered alpha crosses 0.5 at the silhouette).
            for (int pass = 0; pass < 4; ++pass)
            {
                std::vector<float> kd2 = kd;
                for (uint32_t y = 0; y < S; ++y)
                    for (uint32_t x = 0; x < S; ++x)
                    {
                        const size_t o = size_t(y) * S + x;
                        if (kd[o] >= 0.0f) continue;
                        float cs[3] = {}, ns[3] = {}, ks = 0.0f;
                        int n = 0;
                        for (int oy = -1; oy <= 1; ++oy)
                            for (int ox = -1; ox <= 1; ++ox)
                            {
                                const int xx = int(x) + ox, yy = int(y) + oy;
                                if (xx < 0 || yy < 0 || xx >= int(S) || yy >= int(S)) continue;
                                const size_t q = size_t(yy) * S + xx;
                                if (kd[q] < 0.0f) continue;
                                for (int k = 0; k < 3; ++k)
                                {
                                    cs[k] += rgb[q * 3 + k];
                                    ns[k] += nn[q * 3 + k];
                                }
                                ks += kd[q];
                                ++n;
                            }
                        if (!n) continue;
                        for (int k = 0; k < 3; ++k)
                        {
                            rgb[o * 3 + k] = cs[k] / n;
                            nn[o * 3 + k] = ns[k];
                        }
                        kd2[o] = ks / n;
                    }
                kd.swap(kd2);
            }
            const size_t layerOff = (size_t(p) * V + v) * S * S * 4;
            for (size_t o = 0; o < size_t(S) * S; ++o)
            {
                uint8_t* cc = &out.color[layerOff + o * 4];
                uint8_t* nc = &out.normal[layerOff + o * 4];
                for (int k = 0; k < 3; ++k) cc[k] = uint8_t(std::clamp(rgb[o * 3 + k] * 255.0f + 0.5f, 0.0f, 255.0f));
                cc[3] = uint8_t(std::clamp(cov[o] * 255.0f + 0.5f, 0.0f, 255.0f));
                float n[3] = {nn[o * 3], nn[o * 3 + 1], nn[o * 3 + 2]};
                const float len = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
                if (len < 1e-6f)
                {
                    n[0] = 0.0f;
                    n[1] = 1.0f;
                    n[2] = 0.0f;
                }
                else
                    for (float& e : n) e /= len;
                for (int k = 0; k < 3; ++k) nc[k] = uint8_t(std::clamp((n[k] * 0.5f + 0.5f) * 255.0f + 0.5f, 0.0f, 255.0f));
                nc[3] = uint8_t(std::clamp(std::max(kd[o], 0.0f) * 255.0f + 0.5f, 0.0f, 255.0f));
            }
            covSum += double(covered) / double(size_t(S) * S);
        }
        out.coverage[p] = float(covSum / V);
    }
    out.milliseconds = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
    return true;
}
