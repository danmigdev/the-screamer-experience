#include "Effects.h"

#include <cmath>

using namespace DirectX;

namespace
{
constexpr float kPi = 3.14159265f;

float Clamp01(float v) { return v < 0.0f ? 0.0f : (v > 1.0f ? 1.0f : v); }
float Smoothstep(float a, float b, float x)
{
    const float t = Clamp01((x - a) / (b - a));
    return t * t * (3.0f - 2.0f * t);
}
XMFLOAT3 Add(const XMFLOAT3& a, const XMFLOAT3& b) { return XMFLOAT3(a.x + b.x, a.y + b.y, a.z + b.z); }
XMFLOAT3 Sub(const XMFLOAT3& a, const XMFLOAT3& b) { return XMFLOAT3(a.x - b.x, a.y - b.y, a.z - b.z); }
XMFLOAT3 Mul(const XMFLOAT3& a, float s) { return XMFLOAT3(a.x * s, a.y * s, a.z * s); }
float Dot(const XMFLOAT3& a, const XMFLOAT3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
float Len(const XMFLOAT3& a) { return std::sqrt(Dot(a, a)); }
XMFLOAT3 Cross(const XMFLOAT3& a, const XMFLOAT3& b)
{
    return XMFLOAT3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x);
}
XMFLOAT3 Normalize(const XMFLOAT3& a, const XMFLOAT3& fallback = XMFLOAT3(0, 1, 0))
{
    const float l = Len(a);
    return l > 1e-6f ? Mul(a, 1.0f / l) : fallback;
}
XMFLOAT3 Lerp(const XMFLOAT3& a, const XMFLOAT3& b, float t) { return Add(a, Mul(Sub(b, a), t)); }

struct QualityParams
{
    size_t maxPuffs;
    float smokeRate; // emission multiplier
    float lifeScale;
    size_t maxSparks;
    float sparkScale;
    size_t maxDrops;  // water droplets
    float waterRate;  // water emission multiplier (droplets, spray, mist)
};
QualityParams Params(EffectsQuality q)
{
    switch (q)
    {
    case EffectsQuality::Low: return {700, 0.45f, 0.75f, 400, 0.4f, 900, 0.45f};
    case EffectsQuality::Medium: return {1800, 0.7f, 0.9f, 1200, 0.7f, 2200, 0.7f};
    default: return {3500, 1.0f, 1.0f, 2500, 1.0f, 4500, 1.0f};
    }
}

constexpr uint32_t kSkidCapacity = 12288; // segments (~0.3-0.5 m each)
constexpr float kSkidSegment = 0.3f;      // m between strip points
constexpr uint32_t kWetCapacity = 8192;   // tyre tracks in the water film (short-lived)
constexpr float kWetMaxLife = 3.0f;       // s: their longest life (a damp road)
constexpr float kWetSegment = 0.8f;       // m between their strip points
const XMFLOAT3 kWaterTint(0.9f, 0.91f, 0.93f); // spray albedo (road water: faintly grey)
constexpr int kCurlN = 32;                // curl field resolution (tileable)
constexpr float kCurlPeriod = 24.0f;      // m

// Car-car contacts spark only from a large speed difference between the two cars: below
// kCarSparkSpeed nothing (two cars rubbing side by side at the same speed stay dark), then the
// count and the energy of the sparks grow over kCarSparkRange up to the full shower. Car-car
// impacts flash (glow) from kCarGlowSpeed of closing speed. Wall contacts are not affected.
constexpr float kCarSparkSpeed = 8.0f;  // m/s relative speed (~30 km/h)
constexpr float kCarSparkRange = 12.0f; // m/s above it to the full shower (20 m/s, ~70 km/h)
constexpr float kCarGlowSpeed = 14.0f;  // m/s closing speed (~50 km/h)

// Speed difference of the two cars at a car-car contact: for a scrape the sliding speed along the
// contact (relative velocity of the cars without its part along the normal), for an impact the
// closing speed before the response. Cars without a velocity this frame: the closing speed.
float CarCarSpeed(const std::unordered_map<uint32_t, XMFLOAT3>& carVel, const ContactEvent& c)
{
    if (c.type != 2) return c.relSpeed;
    const auto a = carVel.find(c.carA), b = carVel.find(c.carB);
    if (a == carVel.end() || b == carVel.end()) return c.relSpeed;
    const XMFLOAT3 rel = Sub(a->second, b->second);
    const XMFLOAT3 n = Normalize(c.normal, XMFLOAT3(0, 0, 0));
    return Len(Sub(rel, Mul(n, Dot(rel, n))));
}
} // namespace

const char* EffectsQualityName(EffectsQuality q)
{
    switch (q)
    {
    case EffectsQuality::Low: return "low";
    case EffectsQuality::Medium: return "medium";
    default: return "high";
    }
}

// ---- Ground grid ---------------------------------------------------------------------------

void GroundGrid::Build(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, const MeshRange& mesh,
                       const std::vector<uint8_t>* atlas, UINT atlasW, UINT atlasH,
                       const std::vector<const std::vector<XMFLOAT3>*>& lines)
{
    tris_.clear();
    materials_.clear();
    cellStart_.clear();
    cellTris_.clear();
    std::unordered_map<uint64_t, uint32_t> matIndex;

    auto materialOf = [&](const Vertex& v) -> uint32_t {
        const uint32_t pattern = v.pattern & 0xFFu;
        const bool textured = IsAtlasPattern(pattern) && atlas && atlasW == 256;
        const uint64_t key = textured ? ((uint64_t(v.texBase) << 32) | v.texSize) : (0xFFFFFFFF00000000ull | v.color);
        auto it = matIndex.find(key);
        if (it != matIndex.end()) return it->second;
        Material m;
        double r = 0, g = 0, b = 0, n = 0;
        if (textured)
        {
            const uint32_t mu = v.texSize & 0xFFFFu, mv = v.texSize >> 16;
            const size_t texels = size_t(atlasW) * atlasH;
            for (uint32_t y = 0; y <= mv && y < 512; ++y)
                for (uint32_t x = 0; x <= mu && x < 256; ++x)
                {
                    const size_t addr = size_t(v.texBase) + size_t(y) * 256 + x;
                    if (addr >= texels) continue;
                    const uint8_t* t = atlas->data() + addr * 4;
                    if (t[3] == 0) continue;
                    r += t[0];
                    g += t[1];
                    b += t[2];
                    n += 1;
                }
            if (n > 0)
            {
                r /= n * 255.0;
                g /= n * 255.0;
                b /= n * 255.0;
            }
        }
        else
        {
            r = (v.color & 0xFF) / 255.0;
            g = ((v.color >> 8) & 0xFF) / 255.0;
            b = ((v.color >> 16) & 0xFF) / 255.0;
        }
        m.color = XMFLOAT3(float(r), float(g), float(b));
        m.surface = 0;
        if (g > r * 1.08 && g > b * 1.08 && g > 0.12) m.surface = 1; // grass
        else if (r > b * 1.3 && g > r * 0.62 && g < r * 1.05 && r > 0.25) m.surface = 2; // sand, dirt
        const uint32_t id = static_cast<uint32_t>(materials_.size());
        materials_.push_back(m);
        matIndex[key] = id;
        return id;
    };

    float x0 = 1e30f, x1 = -1e30f, z0 = 1e30f, z1 = -1e30f;
    const uint32_t end = std::min<uint32_t>(mesh.indexStart + mesh.indexCount, static_cast<uint32_t>(indices.size()));
    for (uint32_t i = mesh.indexStart; i + 2 < end; i += 3)
    {
        const Vertex& v0 = vertices[indices[i]];
        const Vertex& v1 = vertices[indices[i + 1]];
        const Vertex& v2 = vertices[indices[i + 2]];
        const uint32_t p0 = v0.pattern & 0xFFu;
        if (p0 == kPatternAtlasAlpha || p0 == kPatternWaterfall) continue; // fences, foliage, falls: not ground
        Tri t;
        t.p0 = v0.pos;
        t.e1 = Sub(v1.pos, v0.pos);
        t.e2 = Sub(v2.pos, v0.pos);
        XMFLOAT3 n = Cross(t.e1, t.e2);
        const float l = Len(n);
        if (l < 1e-6f) continue;
        n = Mul(n, 1.0f / l);
        if (n.y < 0.0f) n = Mul(n, -1.0f);
        if (n.y < 0.35f) continue; // walls
        t.n = n;
        t.material = materialOf(v0);
        t.layer = (v0.pattern >> 8) & 0xFFu;
        tris_.push_back(t);
        x0 = std::min({x0, v0.pos.x, v1.pos.x, v2.pos.x});
        x1 = std::max({x1, v0.pos.x, v1.pos.x, v2.pos.x});
        z0 = std::min({z0, v0.pos.z, v1.pos.z, v2.pos.z});
        z1 = std::max({z1, v0.pos.z, v1.pos.z, v2.pos.z});
    }
    if (tris_.empty()) return;
    cell_ = 4.0f;
    while ((x1 - x0) / cell_ * (z1 - z0) / cell_ > 2.0e6f) cell_ *= 2.0f;
    x0_ = x0;
    z0_ = z0;
    nx_ = int((x1 - x0) / cell_) + 1;
    nz_ = int((z1 - z0) / cell_) + 1;
    std::vector<uint32_t> counts(size_t(nx_) * nz_ + 1, 0);
    auto forCells = [&](const Tri& t, auto&& fn) {
        const float ax = t.p0.x, bx = t.p0.x + t.e1.x, cx = t.p0.x + t.e2.x;
        const float az = t.p0.z, bz = t.p0.z + t.e1.z, cz = t.p0.z + t.e2.z;
        const int i0 = std::max(0, int((std::min({ax, bx, cx}) - x0_) / cell_));
        const int i1 = std::min(nx_ - 1, int((std::max({ax, bx, cx}) - x0_) / cell_));
        const int k0 = std::max(0, int((std::min({az, bz, cz}) - z0_) / cell_));
        const int k1 = std::min(nz_ - 1, int((std::max({az, bz, cz}) - z0_) / cell_));
        for (int k = k0; k <= k1; ++k)
            for (int i = i0; i <= i1; ++i) fn(size_t(k) * nx_ + i);
    };
    for (const Tri& t : tris_) forCells(t, [&](size_t c) { ++counts[c]; });
    cellStart_.assign(counts.size(), 0);
    for (size_t c = 1; c < counts.size(); ++c) cellStart_[c] = cellStart_[c - 1] + counts[c - 1];
    cellTris_.resize(cellStart_.back());
    std::vector<uint32_t> fill(cellStart_.begin(), cellStart_.end() - 1);
    for (uint32_t ti = 0; ti < tris_.size(); ++ti) forCells(tris_[ti], [&](size_t c) { cellTris_[fill[c]++] = ti; });

    // Paved by use: a "sand" coloured material the racing lines (and the wheel tracks beside
    // them) run over is a road surface (brown tunnel asphalt, red / orange / yellow paint). Real
    // sand and grass verges are touched by the lines only where a corner is cut.
    std::vector<double> area(materials_.size(), 0.0);
    std::vector<uint32_t> hits(materials_.size(), 0);
    for (const Tri& t : tris_) area[t.material] += 0.5 * double(Len(Cross(t.e1, t.e2)));
    for (const std::vector<XMFLOAT3>* line : lines)
    {
        const size_t n = line->size();
        for (size_t i = 0; i + 1 < n; i += 2)
        {
            const XMFLOAT3 p = (*line)[i];
            XMFLOAT3 f = Sub((*line)[i + 1], p);
            f.y = 0.0f;
            f = Normalize(f, XMFLOAT3(0, 0, 1));
            const XMFLOAT3 side(f.z, 0.0f, -f.x);
            for (float lateral : {-0.95f, 0.0f, 0.95f})
            {
                const XMFLOAT3 s = Add(p, Mul(side, lateral));
                const int ti = Find(s.x, s.z, s.y, 1.5f, 1.0f, nullptr);
                if (ti >= 0) ++hits[tris_[ti].material];
            }
        }
    }
    size_t paved = 0, kerbs = 0;
    for (size_t m = 0; m < materials_.size(); ++m)
        if (materials_[m].surface == 2 && area[m] > 0.0 && hits[m] / area[m] > 0.01)
        {
            materials_[m].surface = 0;
            ++paved;
            // Red paint (red and white kerbs average to pink: green close to blue); orange road
            // logos and the brown tunnel asphalt are not kerbs.
            const XMFLOAT3 c = materials_[m].color;
            materials_[m].kerb = c.x > 1.3f * c.y && c.y < 1.15f * c.z;
            kerbs += materials_[m].kerb ? 1 : 0;
        }

    size_t grass = 0, sand = 0;
    for (const Material& m : materials_)
    {
        grass += m.surface == 1 ? 1 : 0;
        sand += m.surface == 2 ? 1 : 0;
    }
    LogInfo("Effects ground: %zu triangles, %zu materials (%zu grass, %zu sand/dirt, %zu sand-coloured but paved, "
            "%zu of them kerbs), grid %dx%d of %.0f m",
            tris_.size(), materials_.size(), grass, sand, paved, kerbs, nx_, nz_, cell_);
}

int GroundGrid::Find(float x, float z, float yRef, float below, float above, float* yOut) const
{
    if (tris_.empty()) return -1;
    const int i = int(std::floor((x - x0_) / cell_)), k = int(std::floor((z - z0_) / cell_));
    if (i < 0 || k < 0 || i >= nx_ || k >= nz_) return -1;
    const size_t c = size_t(k) * nx_ + i;
    int best = -1;
    float bestD = 1e30f, bestY = 0.0f;
    uint32_t bestLayer = 0;
    for (uint32_t j = cellStart_[c]; j < cellStart_[c + 1]; ++j)
    {
        const Tri& t = tris_[cellTris_[j]];
        const float det = t.e1.x * t.e2.z - t.e1.z * t.e2.x;
        if (std::fabs(det) < 1e-9f) continue;
        const float dx = x - t.p0.x, dz = z - t.p0.z;
        const float u = (dx * t.e2.z - dz * t.e2.x) / det;
        const float v = (t.e1.x * dz - t.e1.z * dx) / det;
        if (u < -1e-4f || v < -1e-4f || u + v > 1.0001f) continue;
        const float y = t.p0.y + u * t.e1.y + v * t.e2.y;
        if (y < yRef - below || y > yRef + above) continue;
        const float d = std::fabs(y - yRef);
        // Coplanar overlaps (road decals on the ground): the top layer is what the tyres touch.
        const bool better = best < 0 || d < bestD - 0.05f ||
                            (d < bestD + 0.05f && (t.layer > bestLayer || (t.layer == bestLayer && d < bestD)));
        if (better)
        {
            best = int(cellTris_[j]);
            bestD = d;
            bestY = y;
            bestLayer = t.layer;
        }
    }
    if (yOut) *yOut = bestY;
    return best;
}

GroundHit GroundGrid::Query(float x, float z, float yRef, float below, float above) const
{
    GroundHit h;
    float y = 0.0f;
    const int ti = Find(x, z, yRef, below, above, &y);
    if (ti < 0) return h;
    const Tri& t = tris_[ti];
    h.hit = true;
    h.y = y;
    h.normal = t.n;
    h.surface = materials_[t.material].surface;
    h.color = materials_[t.material].color;
    h.kerb = materials_[t.material].kerb;
    return h;
}

bool GroundGrid::Covered(float x, float z, float y) const
{
    float top = 0.0f;
    return Find(x, z, y + 21.0f, 20.0f, 25.0f, &top) >= 0;
}

// ---- Effects -------------------------------------------------------------------------------

GroundHit Effects::Ground(float x, float z, float yRef, float below, float above) const
{
    if (groundParts_.empty()) return ground_.Query(x, z, yRef, below, above);
    // Every leg in the world, in its own frame: the hit closest to yRef (legs overlap at their
    // seams; their placements turn about y only).
    GroundHit best;
    float bestD = 1e30f;
    for (const GroundPart& part : groundParts_)
    {
        const XMVECTOR l = XMVector3TransformCoord(XMVectorSet(x, yRef, z, 1.0f), XMLoadFloat4x4(&part.toLeg));
        GroundHit h = part.grid->Query(XMVectorGetX(l), XMVectorGetZ(l), XMVectorGetY(l), below, above);
        if (!h.hit) continue;
        const XMMATRIX w = XMLoadFloat4x4(&part.world);
        h.y = XMVectorGetY(XMVector3TransformCoord(XMVectorSetY(l, h.y), w));
        XMStoreFloat3(&h.normal, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&h.normal), w)));
        const float d = std::fabs(h.y - yRef);
        if (d < bestD)
        {
            bestD = d;
            best = h;
        }
    }
    return best;
}

bool Effects::Covered(float x, float z, float y) const
{
    if (groundParts_.empty()) return ground_.Covered(x, z, y);
    for (const GroundPart& part : groundParts_)
    {
        const XMVECTOR l = XMVector3TransformCoord(XMVectorSet(x, y, z, 1.0f), XMLoadFloat4x4(&part.toLeg));
        if (part.grid->Covered(XMVectorGetX(l), XMVectorGetZ(l), XMVectorGetY(l))) return true;
    }
    return false;
}

void Effects::Init(const ScreamerScene& scene)
{
    scene_ = &scene;
    UINT aw = 0, ah = 0;
    const std::vector<uint8_t>* atlas = scene.Atlas(aw, ah);
    std::vector<const std::vector<XMFLOAT3>*> lines;
    for (size_t i = 0; i < scene.RacingLineCount(); ++i) lines.push_back(&scene.RacingLine(i));
    ground_.Build(scene.Vertices(), scene.Indices(), scene.TrackMesh(), atlas, aw, ah, lines);
    falls_ = FindWaterfalls(scene.Vertices(), scene.Indices(), scene.TrackMesh(), atlas, aw, ah);
    if (!falls_.empty()) LogInfo("Effects: waterfalls: %s", DescribeWaterfalls(falls_).c_str());
    for (const ThrusterState& th : scene.Thrusters())
    {
        const Nozzle nz = FindNozzle(th.lamps);
        nozzles_[th.lamps.indexStart] = nz;
        LogInfo("Effects: thruster of car %u: nozzle %s at (%.3f, %.3f, %.3f) m, radius %.3f m, axis (%.2f, %.2f, %.2f)",
                th.car, nz.valid ? "found" : "NOT found", nz.centre.x, nz.centre.y, nz.centre.z, nz.radius, nz.normal.x,
                nz.normal.y, nz.normal.z);
    }
    InitParticles();
}

void Effects::InitParticles()
{
    BuildCurlField();
    skids_.assign(kSkidCapacity, SkidGpu{});
    wetTracks_.assign(kWetCapacity, SkidGpu{});
    Reset();
}

void Effects::Reset()
{
    puffs_.clear();
    sparks_.clear();
    glows_.clear();
    tracks_.clear();
    carVel_.clear();
    cars_.clear();
    flames_.clear();
    flameGpu_.clear();
    sparkDebt_.clear();
    splashDebt_.clear();
    skidHead_ = skidCount_ = 0;
    wetHead_ = wetCount_ = 0;
    splashCount_ = 0;
    drops_.clear();
    dropGpu_.clear();
    motion_.clear();
    smokeGpu_.clear();
    sparkGpu_.clear();
    genericDebt_.clear();
    fallDebt_.clear();
    fallPuffs_ = 0;
    time_ = 0.0f;
    testClock_ = -1.0f;
}

// Nozzle of a thruster: the lit exhaust frame shows a bright disc on the rear panel. Its centre
// is the luminance-weighted centre of the bright texels over the lamp faces (sampled through the
// faces' UVs), its radius follows from their area, the axis is the panel's outward normal.
Effects::Nozzle Effects::FindNozzle(const MeshRange& lamps) const
{
    Nozzle nz;
    if (!scene_) return nz;
    UINT aw = 0, ah = 0;
    const std::vector<uint8_t>* atlas = scene_->Atlas(aw, ah);
    const std::vector<Vertex>& vtx = scene_->Vertices();
    const std::vector<uint32_t>& idx = scene_->Indices();
    if (!atlas || aw != 256) return nz;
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
                const uint8_t* t = atlas->data() + addr * 4;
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
    // Median distance from the centre; drop what lies beyond twice of it; refit. A uniform disc
    // of radius R has a median distance R / sqrt(2).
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
    n.y *= 0.5f; // the panel leans; the jet leaves closer to the horizontal
    nz.normal = Normalize(n, XMFLOAT3(0, 0, 1));
    nz.radius = std::clamp(median * 1.41421356f, 0.06f, 0.5f);
    nz.valid = true;
    return nz;
}

namespace
{
// Smooth 1D value noise, 0..1 (flicker).
float Noise1(float x)
{
    const float i = std::floor(x), f = x - i;
    auto h = [](float n) {
        uint32_t v = uint32_t(int32_t(n)) * 747796405u + 2891336453u;
        v = ((v >> ((v >> 28u) + 4u)) ^ v) * 277803737u;
        return float((v >> 22u) ^ v) * (1.0f / 4294967296.0f);
    };
    const float s = f * f * (3.0f - 2.0f * f);
    return h(i) + (h(i + 1.0f) - h(i)) * s;
}
} // namespace

void Effects::BuildFlames(const std::vector<ThrusterState>& thrusters, float dt)
{
    flameGpu_.clear();
    for (const ThrusterState& th : thrusters)
    {
        auto it = nozzles_.find(th.lamps.indexStart);
        if (it == nozzles_.end()) it = nozzles_.emplace(th.lamps.indexStart, FindNozzle(th.lamps)).first;
        const Nozzle& nz = it->second;
        if (!nz.valid) continue;
        FlameState& fs = flames_[th.car];
        if (dt > 0.0f)
        {
            // Lights up quickly, dies down a little slower.
            const float tau = th.throttle > fs.level ? 0.05f : 0.15f;
            fs.level += (th.throttle - fs.level) * (1.0f - std::exp(-dt / tau));
            fs.clock += dt;
        }
        const XMMATRIX w = XMLoadFloat4x4(&th.world);
        FlameGpu g = {};
        XMStoreFloat3(&g.origin, XMVector3TransformCoord(XMLoadFloat3(&nz.centre), w));
        XMStoreFloat3(&g.axis, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&nz.normal), w)));
        g.side = Normalize(Cross(XMFLOAT3(0, 1, 0), g.axis), XMFLOAT3(1, 0, 0));
        const float seed = 17.3f * float(th.car);
        const float t = fs.clock;
        // Flicker: combustion instability (fast) and pressure surges (slower).
        const float f1 = Noise1(t * 7.0f + seed) - 0.5f;
        const float f2 = Noise1(t * 23.0f + seed * 1.7f) - 0.5f;
        const float level = fs.level;
        g.radius = nz.radius;
        g.length = nz.radius * (2.2f + 8.0f * level) * (1.0f + 0.16f * f1 + 0.10f * f2);
        g.intensity = (0.3f + 0.7f * level) * (1.0f + 0.18f * f2 + 0.10f * f1);
        g.throttle = level;
        const float light = (0.12f + 0.88f * level) * (1.0f + 0.25f * f2 + 0.15f * f1);
        g.lightColor = XMFLOAT3(1.0f * light, 0.48f * light, 0.16f * light);
        g.lightRadius = 2.0f + 4.5f * level;
        g.seed = std::fmod(seed * 0.618f, 1.0f) * 50.0f;
        g.haze = 0.25f + 0.75f * level;
        flameGpu_.push_back(g);
    }
}

float Effects::Random()
{
    rng_ ^= rng_ << 13;
    rng_ ^= rng_ >> 17;
    rng_ ^= rng_ << 5;
    return float(rng_ >> 8) * (1.0f / 16777216.0f);
}

XMFLOAT3 Effects::RandomUnit()
{
    for (;;)
    {
        const XMFLOAT3 v(Random() * 2 - 1, Random() * 2 - 1, Random() * 2 - 1);
        const float l2 = Dot(v, v);
        if (l2 > 1e-4f && l2 <= 1.0f) return Mul(v, 1.0f / std::sqrt(l2));
    }
}

// Divergence-free turbulence: curl of a smooth tileable vector potential (two octaves of value
// noise), sampled on a 32^3 grid that wraps every kCurlPeriod metres.
void Effects::BuildCurlField()
{
    const int N = kCurlN;
    auto lattice = [&](int L) {
        std::vector<float> v(size_t(L) * L * L);
        for (float& f : v) f = Random() * 2.0f - 1.0f;
        return v;
    };
    auto sample = [&](const std::vector<float>& lat, int L, float x, float y, float z) {
        const int xi = int(std::floor(x)), yi = int(std::floor(y)), zi = int(std::floor(z));
        float fx = x - xi, fy = y - yi, fz = z - zi;
        fx = fx * fx * (3 - 2 * fx);
        fy = fy * fy * (3 - 2 * fy);
        fz = fz * fz * (3 - 2 * fz);
        auto at = [&](int a, int b, int c) {
            a = ((a % L) + L) % L;
            b = ((b % L) + L) % L;
            c = ((c % L) + L) % L;
            return lat[(size_t(c) * L + b) * L + a];
        };
        float r = 0.0f;
        for (int c = 0; c < 2; ++c)
            for (int b = 0; b < 2; ++b)
                for (int a = 0; a < 2; ++a)
                    r += at(xi + a, yi + b, zi + c) * (a ? fx : 1 - fx) * (b ? fy : 1 - fy) * (c ? fz : 1 - fz);
        return r;
    };
    std::vector<float> psi[3];
    for (int k = 0; k < 3; ++k)
    {
        const std::vector<float> lo = lattice(4), hi = lattice(8);
        psi[k].resize(size_t(N) * N * N);
        for (int z = 0; z < N; ++z)
            for (int y = 0; y < N; ++y)
                for (int x = 0; x < N; ++x)
                {
                    const float s = 1.0f / N;
                    psi[k][(size_t(z) * N + y) * N + x] = sample(lo, 4, x * 4 * s, y * 4 * s, z * 4 * s) +
                                                          0.45f * sample(hi, 8, x * 8 * s, y * 8 * s, z * 8 * s);
                }
    }
    auto P = [&](int k, int x, int y, int z) {
        x = (x + N) % N;
        y = (y + N) % N;
        z = (z + N) % N;
        return psi[k][(size_t(z) * N + y) * N + x];
    };
    curl_.resize(size_t(N) * N * N);
    double rms = 0.0;
    for (int z = 0; z < N; ++z)
        for (int y = 0; y < N; ++y)
            for (int x = 0; x < N; ++x)
            {
                const float dzdy = P(2, x, y + 1, z) - P(2, x, y - 1, z), dydz = P(1, x, y, z + 1) - P(1, x, y, z - 1);
                const float dxdz = P(0, x, y, z + 1) - P(0, x, y, z - 1), dzdx = P(2, x + 1, y, z) - P(2, x - 1, y, z);
                const float dydx = P(1, x + 1, y, z) - P(1, x - 1, y, z), dxdy = P(0, x, y + 1, z) - P(0, x, y - 1, z);
                const XMFLOAT3 c(dzdy - dydz, dxdz - dzdx, dydx - dxdy);
                curl_[(size_t(z) * N + y) * N + x] = c;
                rms += Dot(c, c);
            }
    const float norm = 1.0f / float(std::sqrt(rms / curl_.size()) + 1e-9);
    for (XMFLOAT3& c : curl_) c = Mul(c, norm);
}

XMFLOAT3 Effects::Curl(const XMFLOAT3& p) const
{
    const int N = kCurlN;
    const float s = float(N) / kCurlPeriod;
    const float x = p.x * s, y = p.y * s, z = p.z * s;
    const int xi = int(std::floor(x)), yi = int(std::floor(y)), zi = int(std::floor(z));
    const float fx = x - xi, fy = y - yi, fz = z - zi;
    XMFLOAT3 r(0, 0, 0);
    for (int c = 0; c < 2; ++c)
        for (int b = 0; b < 2; ++b)
            for (int a = 0; a < 2; ++a)
            {
                const int ax = (((xi + a) % N) + N) % N, by = (((yi + b) % N) + N) % N, cz = (((zi + c) % N) + N) % N;
                const float w = (a ? fx : 1 - fx) * (b ? fy : 1 - fy) * (c ? fz : 1 - fz);
                r = Add(r, Mul(curl_[(size_t(cz) * N + by) * N + ax], w));
            }
    return r;
}

void Effects::AddSkidPoint(TyreTrack& tr, const XMFLOAT3& p, const XMFLOAT3& n, const XMFLOAT3& dir, float halfWidth,
                           float alpha, bool close)
{
    const XMFLOAT3 side = Mul(Normalize(Cross(n, dir), XMFLOAT3(1, 0, 0)), halfWidth);
    if (!tr.marking)
    {
        if (close) return;
        tr.marking = true;
        tr.last = p;
        tr.lastSide = side;
        tr.lastAlpha = 0.0f; // fade in over the first segment
        tr.u = Random() * 10.0f;
        return;
    }
    const float d = Len(Sub(p, tr.last));
    if (d > 6.0f) // teleported (reset, respawn): restart the strip
    {
        tr.marking = false;
        AddSkidPoint(tr, p, n, dir, halfWidth, alpha, close);
        return;
    }
    if (d < kSkidSegment && !close) return;
    if (d > 0.02f)
    {
        SkidGpu& s = skids_[skidHead_];
        s.a = tr.last;
        s.alphaA = tr.lastAlpha;
        s.b = p;
        s.alphaB = close ? 0.0f : alpha;
        s.sideA = tr.lastSide;
        s.sideB = side;
        s.uA = tr.u;
        s.uB = tr.u + d;
        s.birth = time_;
        s.seed = Random();
        s.life = 0.0f;
        s.pad = 0.0f;
        skidHead_ = (skidHead_ + 1) % kSkidCapacity;
        skidCount_ = std::min(skidCount_ + 1, kSkidCapacity);
        ++stats_.skidSegments;
    }
    tr.last = p;
    tr.lastSide = side;
    tr.lastAlpha = alpha;
    tr.u += d;
    if (close) tr.marking = false;
}

// Newest segments whose film has not closed yet (the ring is in time order; their life only
// changes with the wetness, slowly).
uint32_t Effects::WetTrackLive() const
{
    uint32_t n = 0;
    const uint32_t cap = static_cast<uint32_t>(wetTracks_.size());
    while (n < wetCount_)
    {
        const SkidGpu& s = wetTracks_[(wetHead_ + cap - 1 - n) % cap];
        if (time_ - s.birth >= std::min(s.life, kWetMaxLife)) break;
        ++n;
    }
    return n;
}

// Same strip logic as the rubber marks, in the ring of the tyre tracks in the water film.
void Effects::AddWetPoint(TyreTrack& tr, const XMFLOAT3& p, const XMFLOAT3& n, const XMFLOAT3& dir, float halfWidth,
                          float alpha, float life, bool close)
{
    const XMFLOAT3 side = Mul(Normalize(Cross(n, dir), XMFLOAT3(1, 0, 0)), halfWidth);
    if (!tr.wetMarking)
    {
        if (close) return;
        tr.wetMarking = true;
        tr.wetLast = p;
        tr.wetLastSide = side;
        tr.wetLastAlpha = 0.0f;
        tr.wetU = Random() * 10.0f;
        return;
    }
    const float d = Len(Sub(p, tr.wetLast));
    if (d > 6.0f)
    {
        tr.wetMarking = false;
        AddWetPoint(tr, p, n, dir, halfWidth, alpha, life, close);
        return;
    }
    if (d < kWetSegment && !close) return;
    if (d > 0.02f)
    {
        SkidGpu& s = wetTracks_[wetHead_];
        s.a = tr.wetLast;
        s.alphaA = tr.wetLastAlpha;
        s.b = p;
        s.alphaB = close ? 0.0f : alpha;
        s.sideA = tr.wetLastSide;
        s.sideB = side;
        s.uA = tr.wetU;
        s.uB = tr.wetU + d;
        s.birth = time_;
        s.seed = Random();
        s.life = life;
        s.pad = 0.0f;
        wetHead_ = (wetHead_ + 1) % kWetCapacity;
        wetCount_ = std::min(wetCount_ + 1, kWetCapacity);
        ++stats_.wetSegments;
    }
    tr.wetLast = p;
    tr.wetLastSide = side;
    tr.wetLastAlpha = alpha;
    tr.wetU += d;
    if (close) tr.wetMarking = false;
}

void Effects::EmitTyre(const TyreContact& t, float dt, const XMFLOAT3& eye)
{
    const QualityParams q = Params(settings.quality);
    TyreTrack& tr = tracks_[t.car * 16u + t.wheel];
    const float slide = Len(t.slip);
    const float speed = Len(t.velocity);
    const GroundHit g = Ground(t.position.x, t.position.z, t.position.y);
    XMFLOAT3 cp = t.position;
    XMFLOAT3 n = Normalize(t.normal);
    if (g.hit)
    {
        ++stats_.tyreGround;
        cp.y = g.y;
        n = g.normal;
    }
    const bool offroad = g.hit && g.surface != 0;
    tr.surface = offroad ? g.surface : 0;

    // Wet road under this tyre: the weather's wetness, dry under a roof (tunnels, bridges); the
    // tyre carries the water a few metres (0.4 s). Exactly 0 on a dry day: nothing below changes.
    if (wetness_ > 0.0f || tr.wet > 0.0f)
    {
        const float target = Covered(cp.x, cp.z, cp.y + 0.5f) ? 0.0f : wetness_;
        if (!tr.hasPrev) tr.wet = target; // first frame of this tyre (start, reset)
        else if (dt > 0.0f) tr.wet += (target - tr.wet) * (1.0f - std::exp(-dt / 0.4f));
        if (target == 0.0f && tr.wet < 1e-3f) tr.wet = 0.0f;
    }
    const float wet = tr.wet;
    const float dry = 1.0f - wet; // smoke, dust and rubber need a dry road

    // Skid marks: rubber laid on hard surfaces while the tread slides (not on a wet road: the
    // water keeps the tread cool).
    const float mark = (offroad ? 0.0f : Smoothstep(2.0f, 7.5f, slide)) * (1.0f - Smoothstep(0.0f, 0.5f, wet));
    XMFLOAT3 dir = Normalize(Sub(t.velocity, Mul(n, Dot(t.velocity, n))), t.heading);
    if (speed < 1.0f) dir = t.heading;
    const float sinAngle = Len(Cross(dir, Normalize(t.heading, dir)));
    // The tread's full width (wider when the patch sweeps sideways); the band reaches 6% past it
    // so that its soft rim (PSSkid) is half dark right at the sidewalls.
    const float halfWidth = 0.5f * 1.06f * t.width * (1.0f + 0.9f * sinAngle);
    const XMFLOAT3 mp = Add(cp, Mul(n, 0.012f));
    if (mark > 0.02f) AddSkidPoint(tr, mp, n, dir, halfWidth, 0.3f + 0.6f * mark, false);
    else if (tr.marking) AddSkidPoint(tr, mp, n, dir, halfWidth, 0.0f, true);

    // Smoke (burning rubber) or dust (off the asphalt: the tyres throw up the ground). The tread
    // heats up while it slides (~0.35 s) and cools down (~1 s): a brief or small slip only gives
    // wisps, the heavy smoke comes from burnouts, long drifts and locked brakes.
    // On a wet road the smoke fades out (the water spray of EmitWater takes over) and wet ground
    // throws up no dust.
    const float heatTarget = offroad ? 0.0f : Smoothstep(2.0f, 6.0f, slide) * dry;
    if (dt > 0.0f)
        tr.heat += (heatTarget - tr.heat) * (1.0f - std::exp(-dt / (heatTarget > tr.heat ? 0.35f : 1.0f)));
    const float burn = Smoothstep(2.0f, 12.0f, slide) * (0.55f + 0.45f * tr.heat) * dry;
    const float dust =
        offroad ? std::max(Smoothstep(1.0f, 8.0f, slide), 0.6f * Smoothstep(6.0f, 25.0f, speed)) * dry : 0.0f;
    const float intensity = offroad ? dust : burn;
    const XMFLOAT3 prev = tr.hasPrev && Len(Sub(tr.prevContact, cp)) < 5.0f ? tr.prevContact : cp;
    tr.prevContact = cp;
    tr.hasPrev = true;
    if (wet > 0.0f || tr.wetMarking) EmitWater(t, tr, g, cp, n, prev, dt, eye);
    if (intensity < 0.01f || dt <= 0.0f)
    {
        tr.smokeDebt = 0.0f;
        return;
    }
    // At speed the car's wake mixes the smoke at once: bigger puffs at birth, faster growth, and
    // enough of them per metre to overlap into one trail. Cars far from the camera emit fewer,
    // bigger puffs (same coverage, smaller budget).
    const float dist = Len(Sub(cp, eye));
    const float lod = std::clamp(30.0f / std::max(dist, 1.0f), 0.3f, 1.0f);
    const float spread = 1.0f / std::sqrt(lod);
    const float base0 = 0.34f + 0.013f * speed;
    // Tyre smoke is lighter than the dust: fewer, smaller, thinner, shorter-lived puffs.
    const float rate = std::max(offroad ? 26.0f : 30.0f, (offroad ? 1.1f : 1.0f) * speed / base0) * intensity *
                       q.smokeRate * (t.front ? 0.5f : 1.0f) * lod;
    tr.smokeDebt += rate * dt;
    const int count = int(tr.smokeDebt);
    tr.smokeDebt -= float(count);
    const XMFLOAT3 side = Normalize(Cross(n, t.heading), XMFLOAT3(1, 0, 0));
    const float sun = Covered(cp.x, cp.z, cp.y + 0.5f) ? 0.0f : 1.0f;
    for (int i = 0; i < count && puffs_.size() < q.maxPuffs; ++i)
    {
        const float s = (float(i) + Random()) / float(count); // spread over the frame's path
        Puff p;
        p.age = (1.0f - s) * dt;
        p.pos = Lerp(prev, cp, s);
        p.pos = Add(p.pos, Mul(t.heading, -t.radius * Random(0.2f, 0.8f))); // behind the contact patch
        p.pos = Add(p.pos, Mul(side, Random(-0.5f, 0.5f) * t.width));
        p.pos = Add(p.pos, Mul(n, Random(0.12f, 0.3f)));
        p.floorY = cp.y;
        // Air around the tyre moves with the car (wake); the tread throws the material along its
        // slide (backwards in wheelspin, outwards in a drift); the spinning tyre lifts it.
        p.vel = Add(Mul(t.velocity, Random(0.3f, 0.5f)), Mul(t.slip, Random(0.12f, 0.3f)));
        p.vel = Add(p.vel, Mul(n, Random(0.3f, 1.2f)));
        p.vel = Add(p.vel, Mul(RandomUnit(), Random(0.3f, 1.2f)));
        if (offroad)
        {
            const XMFLOAT3 dustTint(0.78f, 0.70f, 0.56f); // dry earth: grass verges throw it up too
            p.color = Lerp(g.color, dustTint, 0.6f);
            p.heat = 0.1f;
        }
        else
        {
            const float w = Random(0.92f, 1.0f);
            p.color = XMFLOAT3(0.9f * w, 0.9f * w, 0.93f * w); // burnt rubber: white, faintly blue
            p.heat = 1.0f;
        }
        p.size0 = base0 * Random(0.85f, 1.15f) * spread;
        p.sizeMax = (offroad ? Random(2.0f, 3.0f) : Random(1.9f, 2.8f)) * (0.6f + 0.4f * intensity) *
                    (1.0f + speed / 100.0f) * spread;
        p.growTau = Random(0.9f, 1.5f) / (1.0f + speed / 25.0f);
        p.life = (offroad ? Random(2.8f, 4.4f) : Random(2.5f, 3.9f)) * q.lifeScale / (1.0f + speed / 45.0f);
        p.alpha = offroad ? 0.5f * (0.35f + 0.65f * intensity) : 0.5f * (0.3f + 0.7f * intensity);
        p.rot = Random(0.0f, 2.0f * kPi);
        p.rotVel = Random(-0.6f, 0.6f);
        p.variant = float(int(Random() * 4.0f) & 3);
        p.sun = sun;
        p.car = t.car;
        puffs_.push_back(p);
    }
}

// Water on a wet road (tr.wet > 0). Every rolling tyre throws a rooster tail: droplets flung up
// and back from the contact patch (streaks), spray puffs stretched along their motion close to the
// tyre, and big faint mist puffs that the car's wake drags into a cloud behind it. Wheelspin and
// drift throw a fan of spray along the slide instead of rubber smoke; hard braking ploughs a bow
// wave out of the contact patches; a kerb throws a burst. Each tyre also clears a track in the
// water film that closes again within 1-3 s.
void Effects::EmitWater(const TyreContact& t, TyreTrack& tr, const GroundHit& g, const XMFLOAT3& cp, const XMFLOAT3& n,
                        const XMFLOAT3& prev, float dt, const XMFLOAT3& eye)
{
    const QualityParams q = Params(settings.quality);
    const float wet = tr.wet;
    const float speed = Len(t.velocity);
    const float slide = Len(t.slip);
    const bool offroad = g.hit && g.surface != 0;
    const XMFLOAT3 heading = Normalize(t.heading, XMFLOAT3(0, 0, 1));
    const XMFLOAT3 side = Normalize(Cross(n, heading), XMFLOAT3(1, 0, 0)); // car's right
    auto carIt = cars_.find(t.car);
    const float outSign =
        carIt != cars_.end() && Dot(Sub(cp, carIt->second.centre), side) < 0.0f ? -1.0f : 1.0f;
    const XMFLOAT3 out = Mul(side, outSign); // away from the car

    // Track in the water film: the tread squeezes the film away (a little wider when sliding);
    // more water closes it sooner. The life follows the weather's wetness (not this tyre's), so
    // the segments expire in the order they were laid (WetTrackLive).
    XMFLOAT3 dir = Normalize(Sub(t.velocity, Mul(n, Dot(t.velocity, n))), heading);
    if (speed < 1.0f) dir = heading;
    const float sinAngle = Len(Cross(dir, heading));
    const float track = offroad ? 0.0f : Smoothstep(0.08f, 0.45f, wet) * Smoothstep(1.0f, 6.0f, speed);
    const float trackLife = kWetMaxLife - 1.8f * wetness_;
    const XMFLOAT3 tp = Add(cp, Mul(n, 0.01f));
    const float trackHalf = 0.5f * t.width * (1.0f + 0.6f * sinAngle);
    if (track > 0.02f) AddWetPoint(tr, tp, n, dir, trackHalf, track, trackLife, false);
    else if (tr.wetMarking) AddWetPoint(tr, tp, n, dir, trackHalf, 0.0f, trackLife, true);
    if (dt <= 0.0f || wet <= 0.0f) return;

    // Emission strengths: rolling (rooster tail; the rear tyres throw most of it, the fronts' is
    // partly caught by the body), sliding (wheelspin / drift fan), braking (bow wave), kerb burst.
    const float speedK = Smoothstep(4.0f, 45.0f, speed);
    const float roll = wet * speedK * (t.front ? 0.45f : 1.0f);
    const float fan = wet * Smoothstep(1.5f, 10.0f, slide);
    float brake = 0.0f;
    auto mo = motion_.find(t.car);
    if (mo != motion_.end())
        brake = wet * Smoothstep(6.0f, 14.0f, mo->second.decel) * Smoothstep(6.0f, 20.0f, speed) * (t.front ? 1.0f : 0.6f);
    const bool kerb = g.hit && g.kerb;
    const bool kerbHit = kerb && !tr.onKerb && speed > 8.0f;
    tr.onKerb = kerb;
    if (kerbHit) ++splashCount_;
    // Wet verge: muddy, less of it.
    const float mud = offroad ? 0.6f : 1.0f;
    const XMFLOAT3 tint = offroad ? Lerp(g.color, XMFLOAT3(0.5f, 0.45f, 0.38f), 0.5f) : kWaterTint;

    const float dist = Len(Sub(cp, eye));
    const float lod = std::clamp(30.0f / std::max(dist, 1.0f), 0.3f, 1.0f);
    const float spread = 1.0f / std::sqrt(lod);
    const float sun = Covered(cp.x, cp.z, cp.y + 0.5f) ? 0.0f : 1.0f;
    const XMFLOAT3& v = t.velocity;

    // Droplets.
    const float wRoll = roll * 150.0f, wFan = fan * 200.0f, wBrake = brake * 260.0f;
    tr.dropDebt += (wRoll + wFan + wBrake) * mud * q.waterRate * lod * dt;
    int count = int(tr.dropDebt);
    tr.dropDebt -= float(count);
    const int kerbDrops = kerbHit ? int((16.0f + 0.9f * speed) * wet * q.waterRate) : 0;
    const float wSum = wRoll + wFan + wBrake;
    for (int i = 0; i < count + kerbDrops && drops_.size() < q.maxDrops; ++i)
    {
        const bool burst = i >= count;
        const float s = burst ? 1.0f : (float(i) + Random()) / float(std::max(count, 1));
        Drop d;
        d.age = burst ? 0.0f : (1.0f - s) * dt;
        const XMFLOAT3 base = Lerp(prev, cp, s);
        const float pick = Random() * std::max(wSum, 1e-6f);
        if (burst) // kerb: thrown up and out of the contact patch
        {
            d.pos = Add(Add(base, Mul(side, Random(-0.5f, 0.5f) * t.width)), Mul(n, Random(0.03f, 0.15f)));
            d.vel = Add(Mul(v, Random(0.3f, 0.8f)), Mul(n, Random(2.0f, 5.0f)));
            d.vel = Add(Add(d.vel, Mul(out, Random(0.5f, 3.0f))), Mul(RandomUnit(), Random(0.5f, 2.0f)));
        }
        else if (pick < wRoll) // rooster tail: off the tread behind the contact patch, up and back
        {
            d.pos = Add(base, Mul(heading, -t.radius * Random(0.1f, 0.7f)));
            d.pos = Add(Add(d.pos, Mul(side, Random(-0.5f, 0.5f) * t.width)), Mul(n, Random(0.02f, 0.25f)));
            d.vel = Add(Mul(v, Random(0.15f, 0.55f)), Mul(n, Random(1.2f, 4.5f) * (0.4f + 0.6f * speedK)));
            d.vel = Add(d.vel, Mul(out, Random(0.0f, 2.0f)));
        }
        else if (pick < wRoll + wFan) // spinning / sliding tread: along the slide
        {
            d.pos = Add(Add(base, Mul(side, Random(-0.5f, 0.5f) * t.width)), Mul(n, Random(0.02f, 0.2f)));
            d.vel = Add(Mul(v, Random(0.3f, 0.7f)), Mul(t.slip, Random(0.4f, 0.9f)));
            d.vel = Add(Add(d.vel, Mul(n, Random(0.8f, 3.0f))), Mul(RandomUnit(), Random(0.3f, 1.5f)));
        }
        else // braking: the tyre ploughs the film forwards and out
        {
            d.pos = Add(base, Mul(heading, t.radius * Random(0.2f, 0.8f)));
            d.pos = Add(Add(d.pos, Mul(side, Random(-0.6f, 0.6f) * t.width)), Mul(n, Random(0.02f, 0.12f)));
            d.vel = Add(Mul(v, Random(0.75f, 1.0f)), Mul(out, Random(1.0f, 3.5f)));
            d.vel = Add(d.vel, Mul(n, Random(0.8f, 2.8f)));
        }
        d.life = Random(0.35f, 0.9f);
        d.width = Random(0.008f, 0.02f) * std::sqrt(spread);
        d.floorY = cp.y;
        d.alpha = Random(0.35f, 0.7f);
        d.drag = Random(2.0f, 7.0f); // big drops keep their speed, fine ones follow the air
        d.sun = sun;
        d.color = tint;
        d.car = t.car;
        drops_.push_back(d);
    }

    // Spray puffs (the dense sheet next to the tyre, stretched along its motion) and mist (wide,
    // faint, long-lived: the cloud behind the car).
    const float sprayK = std::min(1.3f, (roll + fan + brake) * mud);
    const float mistK = std::min(1.2f, (roll * (t.front ? 0.5f : 1.0f) + 0.7f * fan + 0.6f * brake) * mud);
    const float base0 = (0.28f + 0.008f * speed) * spread;
    tr.sprayDebt += std::max(30.0f, speed / (2.2f * base0)) * sprayK * q.waterRate * lod * dt;
    tr.mistDebt += std::max(5.0f, speed / 3.0f) * mistK * q.waterRate * lod * dt;
    const int nSpray = int(tr.sprayDebt) + (kerbHit ? 3 : 0);
    tr.sprayDebt -= float(int(tr.sprayDebt));
    const int nMist = int(tr.mistDebt);
    tr.mistDebt -= float(nMist);
    for (int i = 0; i < nSpray + nMist && puffs_.size() < q.maxPuffs; ++i)
    {
        const bool mist = i >= nSpray;
        const float s = (float(i) + Random()) / float(nSpray + nMist);
        Puff p;
        p.age = (1.0f - s) * dt;
        p.pos = Lerp(prev, cp, s);
        p.floorY = cp.y;
        p.heat = 0.0f; // water does not rise
        p.sun = sun;
        p.car = t.car;
        p.variant = float(4 + (int(Random() * 4.0f) & 3));
        const float w = Random(0.95f, 1.0f);
        p.color = Mul(tint, w);
        if (!mist)
        {
            p.kind = kSpray;
            p.pos = Add(p.pos, Mul(heading, -t.radius * Random(0.2f, 0.9f)));
            p.pos = Add(Add(p.pos, Mul(side, Random(-0.5f, 0.5f) * t.width)), Mul(n, Random(0.15f, 0.45f)));
            p.vel = Add(Mul(v, Random(0.35f, 0.6f)), Mul(n, Random(0.6f, 2.0f)));
            p.vel = Add(Add(p.vel, Mul(out, Random(0.2f, 1.2f))), Mul(t.slip, Random(0.15f, 0.35f)));
            p.size0 = base0 * Random(0.8f, 1.2f);
            p.sizeMax = Random(1.1f, 1.7f) * (1.0f + speed / 120.0f) * spread;
            p.growTau = Random(0.25f, 0.45f);
            p.life = Random(0.5f, 0.9f) * q.lifeScale;
            p.alpha = 0.45f * std::min(1.0f, sprayK);
            p.rot = 0.0f; // along the motion (BuildInstances)
            p.rotVel = 0.0f;
        }
        else
        {
            p.kind = kMist;
            p.pos = Add(p.pos, Mul(heading, -Random(0.3f, 1.2f)));
            p.pos = Add(Add(p.pos, Mul(side, Random(-1.0f, 1.0f) * t.width)), Mul(n, Random(0.25f, 0.6f)));
            p.vel = Add(Mul(v, Random(0.4f, 0.6f)), Mul(n, Random(0.2f, 0.7f)));
            p.vel = Add(Add(p.vel, Mul(out, Random(0.3f, 1.0f))), Mul(RandomUnit(), 0.5f));
            p.size0 = Random(0.5f, 0.75f) * spread;
            p.sizeMax = Random(2.0f, 3.0f) * (1.0f + speed / 120.0f) * spread;
            p.growTau = Random(0.7f, 1.2f);
            p.life = Random(2.0f, 3.2f) * q.lifeScale;
            p.alpha = 0.3f * std::min(1.0f, mistK);
            p.rot = Random(-0.3f, 0.3f); // stays wide and low
            p.rotVel = Random(-0.1f, 0.1f);
        }
        puffs_.push_back(p);
    }
}

// Generic smoke sources (SmokeEmitter: e.g. the engine smoke of damaged cars, feat/damage). The
// source moving with a car (within 4 m of its centre) gets that car's wake and the same
// speed-dependent size and rate as tyre smoke, so it stays one plume at racing speed.
void Effects::EmitGeneric(const SmokeEmitter& e, size_t index, float dt)
{
    const QualityParams q = Params(settings.quality);
    uint32_t car = 0xFFFFFFFFu;
    XMFLOAT3 carVel(0, 0, 0);
    float best = 16.0f;
    for (const auto& kv : cars_)
    {
        const XMFLOAT3 d = Sub(e.pos, kv.second.centre);
        if (Dot(d, d) < best)
        {
            best = Dot(d, d);
            car = kv.first;
            carVel = kv.second.vel;
        }
    }
    const float speed = Len(carVel);
    const float base0 = 0.26f + 0.01f * speed;
    if (genericDebt_.size() <= index) genericDebt_.resize(index + 1, 0.0f);
    float& debt = genericDebt_[index];
    debt += std::max(30.0f, 1.0f * speed / base0) * e.strength * q.smokeRate * dt;
    const int count = int(debt);
    debt -= float(count);
    const float sun = Covered(e.pos.x, e.pos.z, e.pos.y) ? 0.0f : 1.0f;
    for (int i = 0; i < count && puffs_.size() < q.maxPuffs; ++i)
    {
        const float s = (float(i) + Random()) / float(count);
        Puff p;
        p.age = (1.0f - s) * dt;
        p.pos = Add(Sub(e.pos, Mul(carVel, (1.0f - s) * dt)), Mul(RandomUnit(), 0.15f)); // along the frame's path
        p.vel = car != 0xFFFFFFFFu ? Add(Mul(carVel, Random(0.3f, 0.5f)), Mul(RandomUnit(), 0.6f))
                                   : Add(Mul(e.vel, 0.35f), Mul(RandomUnit(), 0.6f));
        p.vel.y += Random(0.4f, 1.0f);
        p.floorY = e.pos.y - 0.6f;
        const float grey = Random(0.42f, 0.56f); // oily engine smoke: darker than tyre smoke
        p.color = XMFLOAT3(grey, grey, grey * 1.02f);
        p.heat = 1.0f;
        p.size0 = base0 * Random(0.8f, 1.2f);
        p.sizeMax = Random(1.4f, 2.4f) * (1.0f + speed / 60.0f);
        p.growTau = Random(1.0f, 1.6f) / (1.0f + speed / 25.0f);
        p.life = Random(2.2f, 3.4f) * q.lifeScale / (1.0f + speed / 60.0f);
        p.alpha = 0.35f + 0.4f * e.strength;
        p.rot = Random(0.0f, 2.0f * kPi);
        p.rotVel = Random(-0.5f, 0.5f);
        p.variant = float(int(Random() * 4.0f) & 3);
        p.sun = sun;
        p.car = car;
        puffs_.push_back(p);
    }
}

void Effects::EmitWaterfalls(float dt, const XMFLOAT3& eye)
{
    size_t count = groundParts_.empty() ? falls_.size() : 0;
    for (const GroundPart& g : groundParts_)
        if (g.falls) count += g.falls->size();
    stats_.falls = std::max(stats_.falls, count);
    if (!settings.waterfalls || settings.waterfallMist <= 0.0f || count == 0) return;
    if (fallDebt_.size() > 64) fallDebt_.clear(); // legs come and go (course mode)
    const uint64_t frames0 = stats_.fallFrames;
    if (groundParts_.empty())
    {
        for (const WaterfallSite& w : falls_) EmitFall(w, nullptr, dt, eye, fallDebt_[&w]);
    }
    else
    {
        for (const GroundPart& g : groundParts_)
            if (g.falls)
                for (const WaterfallSite& w : *g.falls) EmitFall(w, &g.world, dt, eye, fallDebt_[&w]);
    }
    if (stats_.fallFrames > frames0) stats_.fallFrames = frames0 + 1; // frames with a fall in reach
}

// One waterfall: mist rolling up and out of the pool where the water lands, spray and droplets
// thrown out of it, and spray drifting off the lower part of the falls. Rates follow the falls'
// size (width x sqrt(drop)), the rain (more water) and the distance (fewer, bigger puffs far away);
// the falls keep at most 40 % of the puff budget, so the cars' smoke and spray never starve.
void Effects::EmitFall(const WaterfallSite& w, const XMFLOAT4X4* world, float dt, const XMFLOAT3& eye, FallDebt& debt)
{
    if (w.landing.empty()) return;
    const XMMATRIX m = world ? XMLoadFloat4x4(world) : XMMatrixIdentity();
    auto point = [&](const XMFLOAT3& p) {
        XMFLOAT3 o;
        XMStoreFloat3(&o, XMVector3TransformCoord(XMLoadFloat3(&p), m));
        return o;
    };
    auto direction = [&](const XMFLOAT3& d) {
        XMFLOAT3 o;
        XMStoreFloat3(&o, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&d), m)));
        return o;
    };
    const XMFLOAT3 c = point(w.centre);
    const float reach = 260.0f + 6.0f * w.drop;
    const float dist = Len(Sub(c, eye));
    if (dist > reach) return;
    ++stats_.fallFrames;
    const QualityParams q = Params(settings.quality);
    const size_t cap = q.maxPuffs * 4 / 10;
    const float lod = 1.0f - 0.75f * Smoothstep(0.35f * reach, reach, dist);
    const float flow = std::clamp(std::sqrt(std::max(w.drop, 1.0f) / 20.0f) * (2.0f * w.halfWidth / 10.0f), 0.3f, 4.0f);
    const float k = settings.waterfallMist * q.waterRate * lod * (1.0f + 0.6f * Clamp01(settings.rain));
    const float big = std::clamp(std::sqrt(std::max(w.drop, 1.0f) / 30.0f), 0.6f, 1.5f) / std::sqrt(lod);
    debt.mist += (4.0f + 3.0f * flow) * k * dt;
    debt.spray += (8.0f + 6.0f * flow) * k * dt;
    debt.drops += (20.0f + 15.0f * flow) * k * dt;
    debt.veil += (1.5f + 1.5f * flow) * k * dt;
    const XMFLOAT3 out = direction(w.outward), along = direction(w.along), up(0.0f, 1.0f, 0.0f);
    const float floorY = point(XMFLOAT3(w.centre.x, w.poolY, w.centre.z)).y;
    const float sun = Covered(c.x, c.z, c.y + 2.0f) ? 0.0f : 1.0f;
    auto landing = [&]() { return point(w.landing[std::min(size_t(Random() * w.landing.size()), w.landing.size() - 1)]); };
    auto take = [](float& d) {
        const int n = int(d);
        d -= float(n);
        return n;
    };
    const XMFLOAT3 white(0.94f, 0.955f, 0.97f);

    // Mist: big, slow, rising out of the pool and drifting away from the falls.
    for (int n = take(debt.mist); n > 0 && puffs_.size() < q.maxPuffs && fallPuffs_ < cap; --n, ++fallPuffs_)
    {
        Puff p;
        const XMFLOAT3 l = landing();
        p.pos = Add(Add(Add(l, Mul(along, Random(-0.6f, 0.6f))), Mul(out, Random(0.2f, 1.5f))), Mul(up, Random(0.2f, 1.2f)));
        p.vel = Add(Add(Mul(out, Random(1.0f, 3.5f) * (0.6f + 0.06f * w.drop)), Mul(up, Random(0.8f, 2.5f))),
                    Mul(RandomUnit(), 0.6f));
        p.color = Mul(white, Random(0.96f, 1.0f));
        p.age = Random() * dt;
        p.life = Random(4.5f, 7.5f) * q.lifeScale;
        p.size0 = Random(0.8f, 1.6f) * big;
        p.sizeMax = Random(4.0f, 7.0f) * big;
        p.growTau = Random(1.2f, 2.2f);
        p.rot = Random(-kPi, kPi);
        p.rotVel = Random(-0.15f, 0.15f);
        p.alpha = Random(0.16f, 0.26f);
        p.heat = 0.0f;
        p.floorY = floorY;
        p.variant = float(4 + (int(Random() * 4.0f) & 3));
        p.sun = sun;
        p.car = 0xFFFFFFFFu;
        p.kind = kFallMist;
        p.fall = true;
        puffs_.push_back(p);
        ++stats_.fallMist;
    }
    // Spray: dense, short-lived, thrown out of the white water.
    for (int n = take(debt.spray); n > 0 && puffs_.size() < q.maxPuffs && fallPuffs_ < cap; --n, ++fallPuffs_)
    {
        Puff p;
        const XMFLOAT3 l = landing();
        p.pos = Add(Add(Add(l, Mul(along, Random(-0.5f, 0.5f))), Mul(out, Random(0.0f, 0.8f))), Mul(up, Random(0.0f, 0.6f)));
        p.vel = Add(Add(Mul(out, Random(2.0f, 6.0f)), Mul(up, Random(2.0f, 5.0f))), RandomUnit());
        p.color = Mul(white, Random(0.95f, 1.0f));
        p.age = Random() * dt;
        p.life = Random(0.9f, 1.6f) * q.lifeScale;
        p.size0 = Random(0.5f, 0.9f) * big;
        p.sizeMax = Random(1.6f, 2.8f) * big;
        p.growTau = Random(0.3f, 0.5f);
        p.rot = 0.0f; // along its motion (BuildInstances)
        p.rotVel = 0.0f;
        p.alpha = Random(0.3f, 0.42f);
        p.heat = 0.0f;
        p.floorY = floorY;
        p.variant = float(4 + (int(Random() * 4.0f) & 3));
        p.sun = sun;
        p.car = 0xFFFFFFFFu;
        p.kind = kSpray;
        p.fall = true;
        puffs_.push_back(p);
        ++stats_.fallSpray;
    }
    // Droplets: ballistic, back into the pool.
    for (int n = take(debt.drops); n > 0 && drops_.size() < q.maxDrops * 8 / 10; --n)
    {
        Drop d;
        const XMFLOAT3 l = landing();
        d.pos = Add(Add(l, Mul(along, Random(-0.6f, 0.6f))), Mul(up, 0.2f));
        d.vel = Add(Add(Mul(out, Random(1.5f, 7.0f)), Mul(up, Random(3.0f, 9.0f))), Mul(along, Random(-1.5f, 1.5f)));
        d.color = white;
        d.age = Random() * dt;
        d.life = 2.5f;
        d.width = Random(0.015f, 0.04f);
        d.floorY = floorY;
        d.alpha = Random(0.5f, 0.85f);
        d.drag = Random(0.3f, 1.2f);
        d.sun = sun;
        d.car = 0xFFFFFFFFu;
        drops_.push_back(d);
        ++stats_.fallDrops;
    }
    // Spray drifting off the lower falls (the water breaking up as it falls).
    for (int n = take(debt.veil); n > 0 && !w.sheet.empty() && puffs_.size() < q.maxPuffs && fallPuffs_ < cap; --n)
    {
        const XMFLOAT4* s = nullptr;
        for (int tries = 0; tries < 6 && !s; ++tries)
        {
            const XMFLOAT4& c4 = w.sheet[std::min(size_t(Random() * w.sheet.size()), w.sheet.size() - 1)];
            if (c4.w > 0.55f * w.drop) s = &c4;
        }
        if (!s) continue;
        Puff p;
        p.pos = Add(point(XMFLOAT3(s->x, s->y, s->z)), Mul(out, Random(0.3f, 1.2f)));
        p.vel = Add(Add(Mul(out, Random(0.6f, 1.8f)), Mul(up, Random(-0.6f, 0.4f))), Mul(RandomUnit(), 0.4f));
        p.color = white;
        p.age = Random() * dt;
        p.life = Random(3.0f, 5.0f) * q.lifeScale;
        p.size0 = Random(1.0f, 1.8f) * big;
        p.sizeMax = Random(3.0f, 5.0f) * big;
        p.growTau = Random(1.0f, 1.8f);
        p.rot = Random(-kPi, kPi);
        p.rotVel = Random(-0.1f, 0.1f);
        p.alpha = Random(0.08f, 0.14f);
        p.heat = 0.0f;
        p.floorY = floorY;
        p.variant = float(4 + (int(Random() * 4.0f) & 3));
        p.sun = sun;
        p.car = 0xFFFFFFFFu;
        p.kind = kFallMist;
        p.fall = true;
        puffs_.push_back(p);
        ++fallPuffs_;
        ++stats_.fallMist;
    }
}

void Effects::EmitContact(const ContactEvent& c, float dt, int scrapesOfCar)
{
    const QualityParams q = Params(settings.quality);
    auto it = carVel_.find(c.carA);
    const XMFLOAT3 carVel = it != carVel_.end() ? it->second : XMFLOAT3(0, 0, 0);
    const GroundHit g = Ground(c.position.x, c.position.z, c.position.y - 0.4f, 1.5f, 0.4f);
    const float floorY = g.hit ? g.y + 0.02f : c.position.y - 0.4f;
    const XMFLOAT3 n = Normalize(c.normal, XMFLOAT3(0, 1, 0));
    const XMFLOAT3 up(0, 1, 0);
    // Soaked bodywork and the water between the surfaces quench most of the sparks.
    const float wet = wetness_ > 0.0f && !Covered(c.position.x, c.position.z, c.position.y) ? wetness_ : 0.0f;
    const float sparkK = 1.0f - 0.8f * wet;

    // Car-car contacts: sparks only from a large speed difference between the two cars (sliding
    // speed along the contact for a scrape, closing speed for an impact; not the car's own speed),
    // more of them and livelier the farther above the threshold. Below it: no sparks, no glow
    // (the water at the contact stays). Wall contacts: as before (over = 1).
    const bool carCar = c.carB != 0xFFFFFFFFu;
    const float rel = carCar ? CarCarSpeed(carVel_, c) : 0.0f;
    const bool quiet = carCar && rel < kCarSparkSpeed;
    const float over = carCar ? Clamp01((rel - kCarSparkSpeed) / kCarSparkRange) : 1.0f;
    const float energy = carCar ? 0.5f + 0.5f * over : 1.0f; // ejection speed and glow
    const float lifeK = carCar ? 0.6f + 0.4f * over : 1.0f;

    int count = 0;
    float scrapeLift = 1.0f;
    const bool scrape = c.type == 2;
    if (scrape)
    {
        if (dt <= 0.0f) return;
        const float speed = carCar ? rel : Len(carVel);
        if (!carCar && speed < kWallScrapeMinSpeed) return;
        // A fast grind throws a fan up the barrier, visible above the flank of the car.
        if (!carCar) scrapeLift += 1.6f * Clamp01(speed / 20.0f);
        if (!quiet)
        {
            float& debt = sparkDebt_[c.carA];
            debt += (40.0f + 14.0f * speed) * over * q.sparkScale * dt / float(std::max(1, scrapesOfCar)) * sparkK;
            count = int(debt);
            debt -= float(count);
        }
    }
    else
    {
        const float strength = c.relSpeed + 2.0f * c.impulse;
        if (strength < 2.0f) return; // gentle touch
        if (!quiet)
            count = int(std::min(140.0f, 10.0f + 5.0f * strength) * over * q.sparkScale * (c.type == 0 ? 0.7f : 1.0f) *
                        sparkK);
        if (!carCar || c.relSpeed >= kCarGlowSpeed) // car-car: only strong impacts flash
        {
            Glow gl;
            gl.pos = c.position;
            gl.age = 0.0f;
            gl.life = 0.12f;
            gl.size = 0.5f + 0.04f * strength;
            gl.intensity = 1.6f * (1.0f - 0.6f * wet) * energy;
            glows_.push_back(gl);
        }
    }
    if (scrape && count > 0)
    {
        Glow gl;
        gl.pos = c.position;
        gl.age = 0.0f;
        gl.life = 0.05f;
        gl.size = 0.3f;
        gl.intensity = 0.7f * (1.0f - 0.6f * wet) * energy;
        glows_.push_back(gl);
    }
    for (int i = 0; i < count && sparks_.size() < q.maxSparks; ++i)
    {
        Spark s;
        s.pos = Add(c.position, Mul(RandomUnit(), 0.05f));
        if (scrape)
        {
            // Metal torn off the car: keeps part of its velocity, thrown off the surfaces.
            s.vel = Mul(carVel, Random(0.3f, 0.85f));
            s.vel = Add(s.vel, Mul(n, Random(0.2f, 2.5f) * energy));
            s.vel = Add(s.vel, Mul(up, Random(0.3f, 2.2f) * energy * scrapeLift));
            s.vel = Add(s.vel, Mul(RandomUnit(), Random(0.5f, 2.5f) * energy));
            s.life = Random(0.25f, 0.7f) * lifeK;
        }
        else
        {
            s.vel = Add(Mul(n, Random(1.5f, 7.0f) * energy), Mul(RandomUnit(), Random(1.0f, 6.0f) * energy));
            s.vel = Add(s.vel, Mul(up, Random(0.5f, 3.5f) * energy));
            s.vel = Add(s.vel, Mul(carVel, Random(0.4f, 0.8f)));
            s.life = Random(0.3f, 0.9f) * lifeK;
        }
        if (!carCar)
        {
            // Keep the 5 cm spawn scatter on the road side of the face. The car's
            // velocity can otherwise carry fragments straight through a barrier.
            s.pos = Add(s.pos, Mul(n, 0.06f));
            s.vel = Sub(s.vel, Mul(n, std::min(0.0f, Dot(s.vel, n))));
        }
        s.age = Random() * dt;
        s.width = Random(0.015f, 0.03f);
        s.floorY = std::min(floorY, s.pos.y);
        s.heat = 1.0f;
        s.bounces = 0;
        sparks_.push_back(s);
    }
    if (wet > 0.0f) SplashContact(c, dt, wet, scrapesOfCar, carVel, floorY);
}

// Water at a contact in the wet: an impact throws a burst of droplets and spray off the bodywork
// and out of the gap; a scrape squeezes a sheet of droplets out along the touching sides.
void Effects::SplashContact(const ContactEvent& c, float dt, float wet, int scrapesOfCar, const XMFLOAT3& carVel,
                            float floorY)
{
    const QualityParams q = Params(settings.quality);
    const XMFLOAT3 n = Normalize(c.normal, XMFLOAT3(0, 1, 0));
    const XMFLOAT3 up(0, 1, 0);
    const bool scrape = c.type == 2;
    const float strength = c.relSpeed + 2.0f * c.impulse;
    int nd = 0, np = 0;
    if (scrape)
    {
        float& debt = splashDebt_[c.carA];
        debt += (30.0f + 8.0f * Len(carVel)) * wet * q.waterRate * dt / float(std::max(1, scrapesOfCar));
        nd = int(debt);
        debt -= float(nd);
        np = Random() < 8.0f * dt * wet ? 1 : 0;
    }
    else
    {
        nd = int(std::min(220.0f, 12.0f + 9.0f * strength) * wet * q.waterRate);
        np = std::min(8, 3 + int(0.3f * strength));
    }
    const float sun = Covered(c.position.x, c.position.z, c.position.y) ? 0.0f : 1.0f;
    for (int i = 0; i < nd && drops_.size() < q.maxDrops; ++i)
    {
        Drop d;
        d.pos = Add(c.position, Mul(RandomUnit(), 0.12f));
        d.vel = Add(Mul(carVel, Random(0.4f, 0.85f)), Mul(n, Random(1.0f, scrape ? 3.0f : 5.5f)));
        d.vel = Add(Add(d.vel, Mul(up, Random(1.0f, 4.0f))), Mul(RandomUnit(), Random(0.5f, 3.0f)));
        d.age = scrape ? Random() * dt : 0.0f;
        d.life = Random(0.3f, 0.8f);
        d.width = Random(0.01f, 0.028f);
        d.floorY = std::min(floorY, d.pos.y);
        d.alpha = Random(0.5f, 0.85f);
        d.drag = Random(2.0f, 6.0f);
        d.sun = sun;
        d.color = kWaterTint;
        d.car = c.carA;
        drops_.push_back(d);
    }
    for (int i = 0; i < np && puffs_.size() < q.maxPuffs; ++i)
    {
        Puff p;
        p.kind = kSpray;
        p.age = 0.0f;
        p.pos = Add(c.position, Mul(RandomUnit(), 0.2f));
        p.vel = Add(Add(Mul(carVel, Random(0.5f, 0.8f)), Mul(n, Random(0.8f, 2.0f))), Mul(up, Random(0.5f, 1.5f)));
        p.floorY = floorY;
        p.heat = 0.0f;
        p.sun = sun;
        p.car = c.carA;
        p.variant = float(4 + (int(Random() * 4.0f) & 3));
        p.color = kWaterTint;
        p.size0 = Random(0.3f, 0.5f);
        p.sizeMax = Random(1.4f, 2.4f);
        p.growTau = Random(0.2f, 0.4f);
        p.life = Random(0.6f, 1.1f) * q.lifeScale;
        p.alpha = (scrape ? 0.3f : 0.5f) * wet;
        p.rot = 0.0f;
        p.rotVel = 0.0f;
        puffs_.push_back(p);
    }
}

void Effects::TestContacts(const std::vector<TyreContact>& tyres, uint32_t followCar, std::vector<ContactEvent>& out)
{
    XMFLOAT3 centre(0, 0, 0), heading(0, 0, 0), up(0, 0, 0);
    int n = 0;
    for (const TyreContact& t : tyres)
    {
        if (t.car != followCar) continue;
        centre = Add(centre, t.position);
        heading = Add(heading, t.heading);
        up = Add(up, t.normal);
        ++n;
    }
    if (n == 0) return;
    centre = Mul(centre, 1.0f / n);
    up = Normalize(up);
    heading = Normalize(heading, XMFLOAT3(0, 0, 1));
    const XMFLOAT3 side = Normalize(Cross(up, heading), XMFLOAT3(1, 0, 0));
    // 6 s cycle: scrape along a wall on the right (1.0-3.5 s), rear impact by another car
    // (4.0 s, closing 16 m/s: above the car-car spark and glow thresholds), front-left wall
    // impact (5.0 s).
    const float cycle = std::fmod(time_, 6.0f);
    const float prev = testClock_;
    testClock_ = cycle;
    ContactEvent e;
    e.carA = followCar;
    if (cycle >= 1.0f && cycle < 3.5f)
    {
        e.carB = 0xFFFFFFFFu;
        e.type = 2;
        e.position = Add(Add(centre, Mul(side, 0.95f)), Add(Mul(up, 0.3f), Mul(heading, Random(-1.6f, 1.6f))));
        e.normal = Mul(side, -1.0f);
        e.relSpeed = 0.5f;
        e.impulse = 0.1f;
        out.push_back(e);
    }
    auto crossed = [&](float at) { return prev >= 0.0f && prev < at && cycle >= at; };
    if (crossed(4.0f))
    {
        e.carB = followCar + 1;
        e.type = 0;
        e.position = Add(Add(centre, Mul(heading, -2.1f)), Mul(up, 0.45f));
        e.normal = heading;
        e.relSpeed = 16.0f;
        e.impulse = 2.5f;
        out.push_back(e);
    }
    if (crossed(5.0f))
    {
        e.carB = 0xFFFFFFFFu;
        e.type = 1;
        e.position = Add(Add(centre, Mul(side, -0.95f)), Add(Mul(heading, 1.7f), Mul(up, 0.35f)));
        e.normal = side;
        e.relSpeed = 14.0f;
        e.impulse = 5.0f;
        out.push_back(e);
    }
}

// Local air: wind, plus the wake of the source car (the air behind a moving car follows it: ~70%
// of its speed at the rear, decaying over a few car lengths, spreading sideways), plus curl-noise
// turbulence (stronger for big puffs and in the wake).
XMFLOAT3 Effects::LocalAir(uint32_t carId, const XMFLOAT3& pos, float size, const XMFLOAT3& scroll) const
{
    XMFLOAT3 air = settings.wind;
    float wakeTurb = 0.0f;
    auto car = cars_.find(carId);
    if (car != cars_.end())
    {
        const CarFrame& c = car->second;
        const float speed = Len(c.vel);
        const XMFLOAT3 rel = Sub(pos, c.centre);
        const float along = Dot(rel, c.fwd);
        const float behind = -along - 2.0f; // metres behind the rear bumper (about)
        if (speed > 1.0f && behind > -1.0f)
        {
            XMFLOAT3 lat = Sub(rel, Mul(c.fwd, along));
            const float height = rel.y;
            lat.y = 0.0f;
            const float x = std::max(behind, 0.0f);
            const float width = 1.1f + 0.2f * x;
            const float l2 = Dot(lat, lat) / (width * width);
            const float f = 0.55f * Smoothstep(-1.0f, 0.5f, behind) / (1.0f + x / 4.0f) * std::exp(-l2) *
                            std::exp(-std::max(0.0f, height - 1.0f) / 1.2f);
            air = Add(air, Mul(c.vel, f));
            wakeTurb = 0.1f * speed * f;
        }
    }
    const XMFLOAT3 turb = Curl(Add(pos, scroll));
    return Add(air, Mul(turb, 0.9f + 0.25f * size + wakeTurb));
}

void Effects::Simulate(float dt)
{
    if (dt <= 0.0f) return;
    const XMFLOAT3 scroll(0.35f * time_, 0.5f * time_, 0.25f * time_); // evolving turbulence
    const uint32_t phase = uint32_t(stepCounter_ & 3u);
    for (size_t pi = 0; pi < puffs_.size(); ++pi)
    {
        Puff& p = puffs_[pi];
        p.age += dt;
        const float size = p.size0 + (p.sizeMax - p.size0) * (1.0f - std::exp(-p.age / p.growTau));
        const XMFLOAT3 air = LocalAir(p.car, p.pos, size, scroll);
        // Smoke follows the air closely (small particles); bigger puffs a little more. Waterfall
        // mist keeps the push it got from the falling water for longer.
        const float k = 1.0f - std::exp(-(p.kind == kFallMist ? 0.8f + 0.15f * size : 2.5f + 0.5f * size) * dt);
        p.vel = Add(p.vel, Mul(Sub(air, p.vel), k));
        if ((pi & 3u) == phase) // sun visibility: tunnels, bridges (every 4th step per puff)
        {
            const float lit = Covered(p.pos.x, p.pos.z, p.pos.y) ? 0.0f : 1.0f;
            p.sun += (lit - p.sun) * 0.5f;
        }
        p.vel.y += 1.5f * p.heat * dt; // hot smoke rises
        p.heat *= std::exp(-dt / 1.6f);
        if (p.kind == kFallMist) p.vel.y += 0.35f * dt; // the air the falls drag down rises off the pool
        else if (p.kind != kSmoke) p.vel.y -= (p.kind == kSpray ? 2.0f : 0.6f) * dt; // water settles slowly
        p.pos = Add(p.pos, Mul(p.vel, dt));
        // The cloud rolls over the road (the waterfall mist over the pool).
        const float minY = p.floorY + (p.kind == kMist || p.kind == kFallMist ? 0.22f : 0.3f) * size;
        if (p.pos.y < minY)
        {
            p.pos.y = minY;
            if (p.vel.y < 0.0f) p.vel.y = 0.0f;
        }
        p.rot += p.rotVel * dt;
    }
    puffs_.erase(std::remove_if(puffs_.begin(), puffs_.end(), [](const Puff& p) { return p.age >= p.life; }),
                 puffs_.end());
    fallPuffs_ = size_t(std::count_if(puffs_.begin(), puffs_.end(), [](const Puff& p) { return p.fall; }));

    // Droplets: gravity, drag towards the local air (the wake carries the fine ones), gone on the road.
    for (Drop& d : drops_)
    {
        d.age += dt;
        const XMFLOAT3 air = LocalAir(d.car, d.pos, 0.0f, scroll);
        d.vel = Add(d.vel, Mul(Sub(air, d.vel), 1.0f - std::exp(-d.drag * dt)));
        d.vel.y -= 9.81f * dt;
        d.pos = Add(d.pos, Mul(d.vel, dt));
    }
    drops_.erase(std::remove_if(drops_.begin(), drops_.end(),
                                [](const Drop& d) { return d.age >= d.life || d.pos.y < d.floorY; }),
                 drops_.end());

    for (Spark& s : sparks_)
    {
        s.age += dt;
        s.vel.y -= 9.81f * dt;
        s.vel = Mul(s.vel, std::exp(-0.4f * dt));
        s.pos = Add(s.pos, Mul(s.vel, dt));
        if (s.pos.y < s.floorY)
        {
            s.pos.y = s.floorY + (s.floorY - s.pos.y) * 0.3f;
            s.vel.y = -s.vel.y * 0.35f;
            s.vel.x *= 0.65f;
            s.vel.z *= 0.65f;
            ++s.bounces;
            s.heat *= 0.8f;
        }
    }
    sparks_.erase(std::remove_if(sparks_.begin(), sparks_.end(),
                                 [](const Spark& s) { return s.age >= s.life || s.bounces > 3; }),
                  sparks_.end());
    for (Glow& g : glows_) g.age += dt;
    glows_.erase(std::remove_if(glows_.begin(), glows_.end(), [](const Glow& g) { return g.age >= g.life; }),
                 glows_.end());
}

void Effects::BuildInstances(const CameraState& camera)
{
    smokeGpu_.clear();
    sparkGpu_.clear();
    const XMFLOAT3 eye = camera.eye;
    const XMFLOAT3 fwd = Normalize(Sub(camera.target, camera.eye), XMFLOAT3(0, 0, 1));
    // Sprite axes of EffectsRenderer (spray is turned along its motion on the screen).
    const XMFLOAT3 camRight = Normalize(Cross(XMFLOAT3(0, 1, 0), fwd), XMFLOAT3(1, 0, 0));
    const XMFLOAT3 camUp = Cross(fwd, camRight);

    order_.clear();
    for (uint32_t i = 0; i < puffs_.size(); ++i)
    {
        const Puff& p = puffs_[i];
        const float size = p.size0 + (p.sizeMax - p.size0) * (1.0f - std::exp(-p.age / p.growTau));
        const float z = Dot(Sub(p.pos, eye), fwd);
        if (z < -size) continue;
        order_.push_back({z, i});
    }
    std::sort(order_.begin(), order_.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
    smokeGpu_.reserve(order_.size());
    for (const auto& o : order_)
    {
        const Puff& p = puffs_[o.second];
        const float size = p.size0 + (p.sizeMax - p.size0) * (1.0f - std::exp(-p.age / p.growTau));
        const float life01 = Clamp01(p.age / p.life);
        // Spray is there at once (a jet off the tread), mist builds up behind it.
        const float fadeIn = Smoothstep(
            0.0f, p.kind == kSmoke ? 0.12f : (p.kind == kSpray ? 0.03f : (p.kind == kFallMist ? 0.6f : 0.25f)), p.age);
        const float fadeOut = 1.0f - Smoothstep(0.45f, 1.0f, life01);
        // Same smoke spread over more volume (water: the spray keeps more of its density).
        const float dilution = std::pow(
            p.size0 / size, p.kind == kSmoke ? 0.6f : (p.kind == kSpray ? 0.45f : (p.kind == kFallMist ? 0.3f : 0.35f)));
        SmokeGpu g;
        g.pos = p.pos;
        g.size = size;
        g.color = p.color;
        g.alpha = p.alpha * fadeIn * fadeOut * dilution;
        g.rotation = p.rot;
        g.phase = std::pow(life01, 0.75f);
        g.variant = p.variant;
        g.sun = p.sun;
        g.kind = float(p.kind);
        g.stretch = 1.0f;
        g.rainbow = (p.kind == kFallMist && settings.rainbow) ? 1.0f : 0.0f;
        g.pad = 0.0f;
        if (p.kind == kSpray)
        {
            // A sheet of spray drawn out along its motion on the screen (up to 2.8 times longer).
            const float sx = Dot(p.vel, camRight), sy = Dot(p.vel, camUp);
            const float sv = std::sqrt(sx * sx + sy * sy);
            g.rotation = sv > 1e-3f ? std::atan2(sy, sx) : 0.0f;
            g.stretch = 1.0f + std::min(1.8f, sv * 0.08f);
        }
        if (g.alpha > 0.002f) smokeGpu_.push_back(g);
    }

    dropGpu_.clear();
    for (const Drop& d : drops_)
    {
        const float life01 = Clamp01(d.age / d.life);
        XMFLOAT3 trail = Mul(d.vel, 0.012f); // motion blur over ~0.7 frame
        const float tl = Len(trail);
        if (tl > 0.35f) trail = Mul(trail, 0.35f / tl);
        DropGpu g;
        g.head = d.pos;
        g.tail = Sub(d.pos, trail);
        g.width = d.width;
        g.alpha = d.alpha * Smoothstep(0.0f, 0.03f, d.age) * (1.0f - Smoothstep(0.6f, 1.0f, life01));
        g.color = d.color;
        g.sun = d.sun;
        if (g.alpha > 0.01f) dropGpu_.push_back(g);
    }

    for (const Spark& s : sparks_)
    {
        const float life01 = Clamp01(s.age / s.life);
        const float t = s.heat * (1.0f - life01 * life01);
        XMFLOAT3 c;
        // Glowing steel: white-yellow when torn off, orange, then dull red as it cools.
        if (t > 0.6f) c = Lerp(XMFLOAT3(1.0f, 0.58f, 0.16f), XMFLOAT3(1.0f, 0.94f, 0.78f), (t - 0.6f) / 0.4f);
        else c = Lerp(XMFLOAT3(0.9f, 0.16f, 0.03f), XMFLOAT3(1.0f, 0.58f, 0.16f), t / 0.6f);
        XMFLOAT3 trail = Mul(s.vel, 0.04f); // motion blur over ~2.5 frames
        const float tl = Len(trail);
        if (tl > 1.2f) trail = Mul(trail, 1.2f / tl);
        SparkGpu g;
        g.head = s.pos;
        g.tail = Sub(s.pos, trail);
        g.width = s.width;
        g.intensity = 0.35f + 2.4f * t;
        g.color = c;
        g.kind = 0.0f;
        sparkGpu_.push_back(g);
    }
    for (const Glow& gl : glows_)
    {
        const float f = 1.0f - gl.age / gl.life;
        SparkGpu g;
        g.head = g.tail = gl.pos;
        g.width = gl.size * (0.7f + 0.3f * f);
        g.intensity = gl.intensity * f * f;
        g.color = XMFLOAT3(1.0f, 0.68f, 0.32f);
        g.kind = 1.0f;
        sparkGpu_.push_back(g);
    }
}

void Effects::LogSummary() const
{
    const EffectsStats& s = stats_;
    LogInfo("Effects run: %llu frames, %.1f tyre contacts and %.2f engine-smoke sources per frame; contacts in: %llu "
            "car-car + %llu car-wall impacts, %llu scrapes (%llu synthetic) -> %llu sparks, %llu glows; tyres: %llu "
            "puffs, %llu droplets, %llu skid segments, %llu wet-track segments; engine smoke %llu puffs; water at "
            "contacts %llu puffs + %llu droplets; peaks %zu puffs, %zu sparks, %zu droplets; wetness %.2f; tyres on the "
            "ground grid %.1f %%",
            (unsigned long long)s.frames, s.frames ? double(s.tyreContacts) / double(s.frames) : 0.0,
            s.frames ? double(s.emitters) / double(s.frames) : 0.0, (unsigned long long)s.contacts[0],
            (unsigned long long)s.contacts[1], (unsigned long long)s.contacts[2], (unsigned long long)s.testContacts,
            (unsigned long long)s.sparks, (unsigned long long)s.glows, (unsigned long long)s.tyrePuffs,
            (unsigned long long)s.tyreDrops, (unsigned long long)s.skidSegments, (unsigned long long)s.wetSegments,
            (unsigned long long)s.enginePuffs, (unsigned long long)s.contactPuffs, (unsigned long long)s.contactDrops,
            s.peakPuffs, s.peakSparks, s.peakDrops, wetness_,
            s.tyreContacts ? 100.0 * double(s.tyreGround) / double(s.tyreContacts) : 0.0);
    auto u = [](uint64_t v) { return (unsigned long long)v; };
    LogInfo("Effects sparks by contact: car-car impacts %llu -> %llu sparks, %llu glows; car-car scrapes %llu (%llu "
            "sliding >= %.0f m/s, fastest %.1f m/s) -> %llu sparks, %llu glows; wall impacts %llu -> %llu sparks, %llu "
            "glows; wall scrapes %llu -> %llu sparks, %llu glows",
            u(s.byKind[0]), u(s.sparksByKind[0]), u(s.glowsByKind[0]), u(s.byKind[2]), u(s.carScrapesFast),
            kCarSparkSpeed, s.maxCarSlide, u(s.sparksByKind[2]), u(s.glowsByKind[2]), u(s.byKind[1]),
            u(s.sparksByKind[1]), u(s.glowsByKind[1]), u(s.byKind[3]), u(s.sparksByKind[3]), u(s.glowsByKind[3]));
    if (s.falls > 0)
        LogInfo("Effects waterfalls: %zu fall(s), %llu frames with one in reach -> %llu mist puffs, %llu spray puffs, "
                "%llu droplets; at most %zu of their puffs alive",
                s.falls, u(s.fallFrames), u(s.fallMist), u(s.fallSpray), u(s.fallDrops), s.fallPeakPuffs);
}

void Effects::Update(float dt, double simTime, const std::vector<TyreContact>& tyres,
                     const std::vector<SmokeEmitter>& emitters, const std::vector<ContactEvent>& contacts,
                     const std::vector<ThrusterState>& thrusters, const CameraState& camera, uint32_t followCar)
{
    if (simTime < lastSimTime_ - 1e-6) Reset(); // the scene re-simulated from the start
    lastSimTime_ = simTime;
    if (!settings.enabled)
    {
        smokeGpu_.clear();
        sparkGpu_.clear();
        flameGpu_.clear();
        dropGpu_.clear();
        return;
    }
    if (dt > 0.0f)
    {
        time_ += dt;
        ++stepCounter_;

        // Where each car is (centre of its tyres, heading, velocity): wake and impact sparks.
        cars_.clear();
        for (const TyreContact& t : tyres)
        {
            CarFrame& c = cars_[t.car];
            c.centre = Add(c.centre, t.position);
            c.fwd = c.wheels == 0 ? t.heading : Add(c.fwd, t.heading);
            c.vel = Add(c.vel, t.velocity);
            ++c.wheels;
        }
        carVel_.clear();
        for (auto& kv : cars_)
        {
            CarFrame& c = kv.second;
            const float inv = 1.0f / float(std::max(1, c.wheels));
            c.centre = Mul(c.centre, inv);
            c.vel = Mul(c.vel, inv);
            c.fwd = Normalize(c.fwd, XMFLOAT3(0, 0, 1));
            carVel_[kv.first] = c.vel;
            // Longitudinal deceleration (hard braking ploughs the water film), smoothed over 0.15 s.
            CarMotion& m = motion_[kv.first];
            if (m.valid)
            {
                const float along = -Dot(Sub(c.vel, m.vel), c.fwd) / dt;
                m.decel += (along - m.decel) * (1.0f - std::exp(-dt / 0.15f));
            }
            m.vel = c.vel;
            m.valid = true;
        }

        Simulate(dt);
        size_t puffs0 = puffs_.size(), drops0 = drops_.size();
        for (const TyreContact& t : tyres) EmitTyre(t, dt, camera.eye);
        stats_.tyrePuffs += puffs_.size() - puffs0;
        stats_.tyreDrops += drops_.size() - drops0;
        puffs0 = puffs_.size();
        for (size_t i = 0; i < emitters.size(); ++i) EmitGeneric(emitters[i], i, dt);
        stats_.enginePuffs += puffs_.size() - puffs0;
        EmitWaterfalls(dt, camera.eye);
        stats_.fallPeakPuffs = std::max(stats_.fallPeakPuffs, fallPuffs_);
        ++stats_.frames;
        stats_.tyreContacts += tyres.size();
        stats_.emitters += emitters.size();
        for (const ContactEvent& c : contacts) ++stats_.contacts[std::min<uint32_t>(c.type, 2)];

        std::vector<ContactEvent> test;
        if (settings.test) TestContacts(tyres, followCar, test);
        const std::vector<ContactEvent>* lists[2] = {&contacts, &test};
        std::unordered_map<uint32_t, int> scrapes;
        for (const auto* list : lists)
            for (const ContactEvent& c : *list)
                if (c.type == 2) ++scrapes[c.carA];
        stats_.testContacts += test.size();
        puffs0 = puffs_.size(), drops0 = drops_.size();
        const size_t sparks0 = sparks_.size(), glows0 = glows_.size();
        for (const auto* list : lists)
            for (const ContactEvent& c : *list)
            {
                const size_t s0 = sparks_.size(), g0 = glows_.size();
                EmitContact(c, dt, scrapes[c.carA]);
                const bool wall = c.carB == 0xFFFFFFFFu;
                const int kind = (c.type == 2 ? 2 : 0) + (wall ? 1 : 0);
                ++stats_.byKind[kind];
                stats_.sparksByKind[kind] += sparks_.size() - s0;
                stats_.glowsByKind[kind] += glows_.size() - g0;
                if (wall) continue;
                const float rel = CarCarSpeed(carVel_, c);
                if (c.type == 2)
                {
                    stats_.carScrapesFast += rel >= kCarSparkSpeed ? 1 : 0;
                    stats_.maxCarSlide = std::max(stats_.maxCarSlide, rel);
                }
                else if (settings.log)
                    LogInfo("Effects t=%.2f: car %u hits car %u, closing %.1f m/s, dv %.2f m/s -> %zu sparks%s", time_,
                            c.carA, c.carB, rel, c.impulse, sparks_.size() - s0, glows_.size() > g0 ? ", glow" : "");
            }
        stats_.sparks += sparks_.size() - sparks0;
        stats_.glows += glows_.size() - glows0;
        stats_.contactPuffs += puffs_.size() - puffs0;
        stats_.contactDrops += drops_.size() - drops0;
        stats_.peakPuffs = std::max(stats_.peakPuffs, puffs_.size());
        stats_.peakSparks = std::max(stats_.peakSparks, sparks_.size());
        stats_.peakDrops = std::max(stats_.peakDrops, drops_.size());

        if (settings.log) // off-road moments of the followed car (dust)
        {
            int off = 0;
            for (const TyreContact& t : tyres)
                if (t.car == followCar)
                {
                    const GroundHit g = Ground(t.position.x, t.position.z, t.position.y);
                    off += g.hit && g.surface != 0 ? 1 : 0;
                }
            if ((off > 0) != (offroadTyres_ > 0))
                LogInfo("Effects t=%.2f: followed car %s the road (%d tyres off)", time_, off > 0 ? "leaves" : "is back on",
                        off);
            offroadTyres_ = off;
        }
        logClock_ += dt;
        if (settings.log && logClock_ >= 1.0f)
        {
            logClock_ = 0.0f;
            float maxSlide = 0.0f;
            int offroad = 0;
            for (const TyreContact& t : tyres)
                if (t.car == followCar)
                {
                    maxSlide = std::max(maxSlide, Len(t.slip));
                    const GroundHit g = Ground(t.position.x, t.position.z, t.position.y);
                    offroad += g.hit && g.surface != 0 ? 1 : 0;
                }
            float throttle = -1.0f;
            for (const ThrusterState& th : thrusters)
                if (th.car == followCar) throttle = th.throttle;
            LogInfo("Effects t=%.1f: %zu puffs, %zu sparks, %u skid segments, followed car slide %.1f m/s, %d tyres "
                    "off-road%s",
                    time_, puffs_.size(), sparks_.size(), skidCount_, maxSlide, offroad,
                    throttle >= 0.0f ? (", thruster throttle " + std::to_string(throttle).substr(0, 4)).c_str() : "");
            if (wetness_ > 0.0f)
            {
                size_t spray = 0, mist = 0;
                for (const Puff& p : puffs_)
                {
                    spray += p.kind == kSpray ? 1 : 0;
                    mist += p.kind == kMist ? 1 : 0;
                }
                auto mo = motion_.find(followCar);
                LogInfo("Effects wet %.2f: %zu droplets, %zu spray + %zu mist puffs (of %zu), %u wet-track segments live, "
                        "%u kerb splashes, followed car deceleration %.1f m/s^2",
                        wetness_, drops_.size(), spray, mist, puffs_.size(), WetTrackLive(), splashCount_,
                        mo != motion_.end() ? mo->second.decel : 0.0f);
            }
        }
    }
    BuildFlames(thrusters, dt);
    BuildInstances(camera);
}
