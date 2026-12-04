#include "CourseScene.h"

#include <objbase.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <fstream>
#include <unordered_map>

using namespace DirectX;

namespace
{
constexpr float kBehind = 200.0f;   // m of the previous leg kept on a car's line behind it
constexpr float kExtend = 300.0f;   // straight run-on where no next leg follows
constexpr float kStartBack = 60.0f; // straight behind the start of the first leg (camera)
constexpr float kSeamUploadLead = 150.0f; // distance to preload a committed exit urgently
constexpr float kSkyBefore = 200.0f, kSkyAfter = 100.0f; // sky / fog cross-fade around a seam

struct ScrmHeader
{
    uint32_t vertices = 0, indices = 0, parts = 0, atlasW = 0, atlasH = 0, paths = 0, skyRow = 0;
    float fog[3] = {}, skyTop[3] = {};
    uint32_t trackStart = 0, trackCount = 0;
};

bool ParseHeader(const uint8_t* d, size_t size, ScrmHeader& h)
{
    if (size < 60 || std::memcmp(d, "SCRM", 4) != 0) return false;
    uint32_t v[8];
    std::memcpy(v, d + 4, 32);
    if (v[0] != 5) return false;
    h.vertices = v[1];
    h.indices = v[2];
    h.parts = v[3];
    h.atlasW = v[4];
    h.atlasH = v[5];
    h.paths = v[6];
    h.skyRow = v[7];
    std::memcpy(h.fog, d + 36, 12);
    std::memcpy(h.skyTop, d + 48, 12);
    if (size < 60 + size_t(h.parts) * 64) return false;
    for (uint32_t i = 0; i < h.parts; ++i)
    {
        uint32_t p[4];
        std::memcpy(p, d + 60 + size_t(i) * 64 + 32, 16);
        if (p[2] == 0)
        {
            h.trackStart = p[0];
            h.trackCount = p[1];
        }
    }
    return true;
}

bool ReadHeader(const std::wstring& path, ScrmHeader& h)
{
    std::ifstream f(path, std::ios::binary);
    std::vector<uint8_t> d(60);
    if (!f.read(reinterpret_cast<char*>(d.data()), 60)) return false;
    uint32_t parts = 0;
    std::memcpy(&parts, d.data() + 16, 4);
    if (parts > 4096) return false;
    d.resize(60 + size_t(parts) * 64);
    if (!f.read(reinterpret_cast<char*>(d.data()) + 60, std::streamsize(parts) * 64)) return false;
    return ParseHeader(d.data(), d.size(), h);
}

std::wstring HdStem(const std::wstring& scrm)
{
    const size_t dot = scrm.find_last_of(L'.');
    return (dot == std::wstring::npos ? scrm : scrm.substr(0, dot)) + L"_hd";
}

bool ReadHdHeader(const std::wstring& stem, UINT& w, UINT& h, UINT& count)
{
    std::ifstream f(stem + L".bin", std::ios::binary);
    char magic[4];
    uint32_t v[5];
    if (!f.read(magic, 4) || !f.read(reinterpret_cast<char*>(v), sizeof(v)) || std::memcmp(magic, "SCHD", 4) != 0 ||
        v[0] != 1)
        return false;
    w = v[2];
    h = v[3];
    count = v[4];
    return true;
}

XMFLOAT4 SampleLine(const CourseLine& line, float s)
{
    s = std::max(0.0f, std::min(s, line.length));
    const auto it = std::upper_bound(line.dist.begin(), line.dist.end(), s);
    const size_t k = std::min<size_t>(line.pts.size() - 1, static_cast<size_t>(std::max<ptrdiff_t>(1, it - line.dist.begin())));
    const float seg = line.dist[k] - line.dist[k - 1];
    const float a = seg > 0.0f ? (s - line.dist[k - 1]) / seg : 0.0f;
    const XMFLOAT4& p = line.pts[k - 1];
    const XMFLOAT4& q = line.pts[k];
    return XMFLOAT4(p.x + (q.x - p.x) * a, p.y + (q.y - p.y) * a, p.z + (q.z - p.z) * a, p.w + (q.w - p.w) * a);
}

bool Contains(const std::vector<int>& v, int x) { return std::find(v.begin(), v.end(), x) != v.end(); }

// Two placements of a leg are the same (to a centimetre over the leg's extent).
bool SamePlace(const XMFLOAT4X4& a, const XMFLOAT4X4& b)
{
    for (int r = 0; r < 4; ++r)
        for (int c = 0; c < 3; ++c)
            if (std::fabs(a.m[r][c] - b.m[r][c]) > (r == 3 ? 0.01f : 2e-6f)) return false;
    return true;
}

XMFLOAT3 Lerp3(const XMFLOAT3& a, const XMFLOAT3& b, float t)
{
    return XMFLOAT3(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, a.z + (b.z - a.z) * t);
}
} // namespace

CourseScene::~CourseScene()
{
    for (StageSlot& s : slots_)
        if (s.pending.valid()) s.pending.wait();
    if (merge_.job.valid()) merge_.job.wait();
}

// Loads one leg's track for a stage slot (background thread): the track part of its .scrm
// with indices, atlas addresses and HD material indices rebased for the slot, its atlas and
// sky, and its HD pack (decoded here).
std::unique_ptr<CourseScene::LegData> CourseScene::LoadLegData(std::wstring path, int leg, UINT slot,
                                                               StageLayout layout, bool hd,
                                                               std::vector<CourseLine> legLines, bool originalAnim)
{
    const auto t0 = std::chrono::steady_clock::now();
    auto out = std::make_unique<LegData>();
    out->leg = leg;
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    if (!f)
    {
        out->error = "cannot open " + WideToUtf8(path);
        return out;
    }
    const size_t size = static_cast<size_t>(f.tellg());
    f.seekg(0);
    std::vector<uint8_t> data(size);
    f.read(reinterpret_cast<char*>(data.data()), std::streamsize(size));
    ScrmHeader h;
    if (!f || !ParseHeader(data.data(), size, h) || h.atlasW != 256)
    {
        out->error = "not a .scrm v5 with a 256-wide atlas";
        return out;
    }
    const size_t vOff = 60 + size_t(h.parts) * 64;
    const size_t iOff = vOff + size_t(h.vertices) * 48;
    const size_t aOff = iOff + size_t(h.indices) * 4;
    if (aOff + size_t(h.atlasW) * h.atlasH * 4 > size || h.trackStart + uint64_t(h.trackCount) > h.indices)
    {
        out->error = "truncated";
        return out;
    }
    // The chunks after the racing lines (terrain blend: BLND).
    size_t chunksOff = aOff + size_t(h.atlasW) * h.atlasH * 4;
    for (uint32_t k = 0; k < h.paths && chunksOff + 4 <= size; ++k)
    {
        uint32_t n = 0;
        std::memcpy(&n, data.data() + chunksOff, 4);
        chunksOff += 4 + size_t(n) * 16;
    }
    chunksOff = std::min(chunksOff, size);
    std::vector<BlendLayer> blendLayers; // terrain blend (read now: the file buffer is released below)
    FindBlendChunk(data.data() + chunksOff, size - chunksOff, blendLayers);
    const uint32_t* idx = reinterpret_cast<const uint32_t*>(data.data() + iOff) + h.trackStart;
    uint32_t lo = UINT32_MAX, hi = 0;
    for (uint32_t k = 0; k < h.trackCount; ++k)
    {
        lo = std::min(lo, idx[k]);
        hi = std::max(hi, idx[k]);
    }
    if (h.trackCount == 0 || hi >= h.vertices)
    {
        out->error = "bad track part";
        return out;
    }
    const uint64_t nv = uint64_t(hi) - lo + 1;
    if (nv > layout.vertexCapacity[slot] || h.trackCount > layout.indexCapacity[slot] || h.atlasH > StageLayout::kPageRows)
    {
        out->error = "larger than the slot";
        return out;
    }
    out->vertices.resize(static_cast<size_t>(nv));
    std::memcpy(out->vertices.data(), data.data() + vOff + size_t(lo) * 48, static_cast<size_t>(nv) * 48);
    out->indices.resize(h.trackCount);
    const uint32_t base = static_cast<uint32_t>(layout.vertexBase[slot]);
    for (uint32_t k = 0; k < h.trackCount; ++k) out->indices[k] = idx[k] - lo + base;
    if (originalAnim) // the leg's waterfalls as the original's flipbook (src/Flipbook.h)
    {
        std::vector<uint8_t> a(data.data() + aOff, data.data() + aOff + size_t(256) * h.atlasH * 4);
        RestoreOriginalAnimation(out->vertices, FindFlipbooks(a, 256, h.atlasH));
    }
    FindFixtures(*out, base); // lit gantry boards at night (lighting / weather)
    out->streetLights = ScreamerScene::ReadFixtureLights(path); // street lamps, floods (feat/street-lamps)
    {
        // The leg's collision world in its own frame (walls, road surface: physics in course
        // mode), from its track triangles and its racing lines (both sets of a fork).
        const auto c0 = std::chrono::steady_clock::now();
        std::vector<uint32_t> local(out->indices.size());
        for (size_t k = 0; k < local.size(); ++k) local[k] = out->indices[k] - base;
        std::vector<uint8_t> atlas(data.data() + aOff, data.data() + aOff + size_t(256) * h.atlasH * 4);
        std::vector<std::vector<XMFLOAT3>> lines;
        for (const CourseLine& l : legLines)
        {
            lines.emplace_back();
            for (const XMFLOAT4& p : l.pts) lines.back().push_back(XMFLOAT3(p.x, p.y, p.z));
        }
        out->collision = std::make_shared<CollisionWorld>();
        ScreamerScene::BuildLegCollision(out->vertices, local, atlas, h.atlasH, lines, *out->collision);
        out->collisionMs = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - c0).count();
        // The effects' ground grid of the leg (its frame): material and height under the tyres
        // (dust, spray, skid marks), roofs (no sun, dry under them).
        const auto g0 = std::chrono::steady_clock::now();
        std::vector<const std::vector<XMFLOAT3>*> linePtrs;
        for (const std::vector<XMFLOAT3>& l : lines) linePtrs.push_back(&l);
        MeshRange all;
        all.indexStart = 0;
        all.indexCount = static_cast<uint32_t>(local.size());
        out->ground = std::make_shared<GroundGrid>();
        out->ground->Build(out->vertices, local, all, &atlas, 256, h.atlasH, linePtrs);
        out->groundMs = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - g0).count();
        // Waterfalls of the leg (src/Waterfalls.h): where the effects put the mist and spray.
        auto falls = std::make_shared<std::vector<WaterfallSite>>(
            FindWaterfalls(out->vertices, local, all, &atlas, 256, h.atlasH));
        if (!falls->empty()) out->falls = std::move(falls);
    }
    for (uint32_t k = 0; k < h.trackCount; k += 3 * 2048) // cluster boxes for the view test
    {
        XMFLOAT3 mn(1e30f, 1e30f, 1e30f), mx(-1e30f, -1e30f, -1e30f);
        for (uint32_t j = k; j < std::min(h.trackCount, k + 3 * 2048); ++j)
        {
            const XMFLOAT3& p = out->vertices[out->indices[j] - base].pos;
            mn = XMFLOAT3(std::min(mn.x, p.x), std::min(mn.y, p.y), std::min(mn.z, p.z));
            mx = XMFLOAT3(std::max(mx.x, p.x), std::max(mx.y, p.y), std::max(mx.z, p.z));
        }
        out->boxes.push_back(mn);
        out->boxes.push_back(mx);
    }
    constexpr uint32_t kChunk = StageLayout::kChunkTriangles * 3;
    for (uint32_t k = 0; k < h.trackCount; k += kChunk)
    {
        MeshRange m;
        m.indexStart = static_cast<uint32_t>(layout.indexBase[slot]) + k;
        m.indexCount = std::min(kChunk, h.trackCount - k);
        out->chunks.push_back(m);
    }
    out->atlas.assign(data.data() + aOff, data.data() + aOff + size_t(256) * h.atlasH * 4);
    out->atlasRows = h.atlasH;
    if (h.skyRow > 0 && h.skyRow + 512 <= h.atlasH)
        out->sky.assign(out->atlas.begin() + size_t(h.skyRow) * 1024, out->atlas.begin() + size_t(h.skyRow + 512) * 1024);
    out->fog = XMFLOAT3(h.fog[0], h.fog[1], h.fog[2]);
    out->skyTop = XMFLOAT3(h.skyTop[0], h.skyTop[1], h.skyTop[2]);
    data.clear();
    data.shrink_to_fit();

    // HD pack next to the leg: material (texBase, texSize) -> its rectangle.
    if (hd && layout.hdWidth > 0)
    {
        const std::wstring stem = HdStem(path);
        std::ifstream b(stem + L".bin", std::ios::binary);
        std::vector<uint8_t> bin((std::istreambuf_iterator<char>(b)), std::istreambuf_iterator<char>());
        uint32_t v[6] = {};
        if (bin.size() >= 24) std::memcpy(v, bin.data(), 24);
        const uint32_t count = v[5];
        if (bin.size() >= 24 + size_t(count) * 24 && std::memcmp(bin.data(), "SCHD", 4) == 0 && v[1] == 1 &&
            count <= StageLayout::kHdMaterialsPerSlot && v[3] <= layout.hdSize[slot].x && v[4] <= layout.hdSize[slot].y)
        {
            const bool com = SUCCEEDED(CoInitializeEx(nullptr, COINIT_MULTITHREADED));
            HdTexturePack pack;
            if (ReadImageRgba(stem + L".png", pack.rgba, pack.width, pack.height) && pack.width == v[3] &&
                pack.height == v[4])
            {
                std::unordered_map<uint64_t, uint32_t> index;
                const uint32_t* r = reinterpret_cast<const uint32_t*>(bin.data() + 24);
                for (uint32_t i = 0; i < count; ++i)
                {
                    index[(uint64_t(r[i * 6]) << 32) | r[i * 6 + 1]] = i;
                    for (int c = 0; c < 4; ++c) pack.rects.push_back(r[i * 6 + 2 + c]);
                }
                const uint32_t first = slot * StageLayout::kHdMaterialsPerSlot + 1;
                for (Vertex& vx : out->vertices)
                {
                    const uint32_t pat = vx.pattern & 0xFFu;
                    if (!IsAtlasPattern(pat)) continue;
                    // Animated textures run on the original texels (these v1 packs carry no frames).
                    if (IsFlipbookVertex(vx)) continue;
                    const auto it = index.find((uint64_t(vx.texBase) << 32) | vx.texSize);
                    if (it != index.end()) vx.pattern = (vx.pattern & ~(kHdMaterialMask << 16)) | ((first + it->second) << 16);
                }
                // Terrain blend (src/TerrainBlend.h): the leg's layers as descriptors after its HD
                // rectangles, neighbours with their global HD index and the slot's atlas page.
                pack.materials = count;
                if (!blendLayers.empty())
                {
                    std::unordered_map<uint64_t, uint32_t> hdIndex;
                    for (const auto& kv : index) hdIndex[kv.first] = first + kv.second;
                    out->blendLayers = WriteBlendDescriptors(pack.rects, count, blendLayers, hdIndex,
                                                             slot * StageLayout::kPageRows * 256u);
                }
                out->hd = std::move(pack);
            }
            if (com) CoUninitialize();
        }
    }
    // Terrain blend needs the leg's HD descriptors (the face's HD index names its slot's range):
    // without them a blended face draws as before.
    for (Vertex& vx : out->vertices)
        if (HasTerrainBlend(vx.pattern) && (out->blendLayers == 0 || ((vx.pattern >> 16) & kHdMaterialMask) == 0))
            vx.pattern &= ~kPatternBlend;
    // Atlas addresses into the slot's page.
    const uint32_t page = slot * StageLayout::kPageRows * 256u;
    for (Vertex& vx : out->vertices)
    {
        const uint32_t pat = vx.pattern & 0xFFu;
        if (IsAtlasPattern(pat)) vx.texBase += page;
    }
    out->seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    return out;
}

bool CourseScene::Load(const std::wstring& coursePath, const CourseOptions& options)
{
    opt_ = options;
    if (!course_.Load(coursePath)) return false;
    cars_ = std::make_unique<ScreamerScene>();
    if (!cars_->Load(course_.Leg(0).scrm)) return false;
    cars_->KeepCarsOnly();        // its own track is leg 0, drawn from a stage slot
    cars_->debugCarsOnly_ = true;
    cars_->followCar_ = opt_.follow;
    // The cars' draws first: the first Update also prepares the car damage (feat/damage), which
    // tessellates the bodies and appends them to the cars scene's buffers. Slot 0 is sized
    // after it, and the car meshes below are the tessellated ones.
    cars_->ConfigureDamage(opt_.damage, false, std::wstring());
    cars_->Update(0.0, CameraMode::Chase);

    BuildTrafficMeshes();

    // Slot layout: slot 0 = the cars scene as it is; leg slots sized for the largest leg.
    uint64_t maxV = 0, maxI = 0;
    UINT hdW = 0, hdH = 0;
    for (const CourseLeg& leg : course_.Legs())
    {
        ScrmHeader h;
        if (!ReadHeader(leg.scrm, h))
        {
            LogError("Course leg %s: cannot read %s", leg.id.c_str(), WideToUtf8(leg.scrm).c_str());
            return false;
        }
        maxV = std::max<uint64_t>(maxV, h.vertices);
        maxI = std::max<uint64_t>(maxI, h.trackCount);
        UINT w = 0, hh = 0, n = 0;
        if (opt_.hd && ReadHdHeader(HdStem(leg.scrm), w, hh, n))
        {
            hdW = std::max(hdW, w);
            hdH = std::max(hdH, hh);
        }
    }
    UINT aw = 0, ah = 0;
    cars_->Atlas(aw, ah);
    if (aw != 256 || ah > StageLayout::kPageRows - 512)
    {
        LogError("Course: the first leg's atlas (%ux%u) does not leave the reserved sky rows free", aw, ah);
        return false;
    }
    const HdTexturePack* carsHd = cars_->HdTextures();
    if (carsHd && opt_.hd) // --no-hd: no HD texture at all (it was 16384 x 9024 for the cars alone)
    {
        hdW = std::max(hdW, carsHd->width);
        hdH = std::max(hdH, carsHd->height);
    }
    StageLayout& L = layout_;
    L.slots = 1 + kLegSlots;
    L.vertexBase = {0};
    L.indexBase = {0};
    L.vertexCapacity = {cars_->Vertices().size()};
    L.indexCapacity = {cars_->Indices().size()};
    for (UINT s = 1; s < L.slots; ++s)
    {
        L.vertexBase.push_back(L.vertexBase[s - 1] + L.vertexCapacity[s - 1]);
        L.indexBase.push_back(L.indexBase[s - 1] + L.indexCapacity[s - 1]);
        L.vertexCapacity.push_back(maxV);
        L.indexCapacity.push_back(maxI);
    }
    const uint64_t totalI = L.indexBase.back() + L.indexCapacity.back();
    if (totalI / 3 >= (1u << 24))
        LogWarn("Course: %llu triangles in the arena exceed the 24-bit instance ids of the shadow rays",
                static_cast<unsigned long long>(totalI / 3));
    L.skyRow = StageLayout::kPageRows - 512;
    hdW = (hdW + 31) & ~31u; // regions start on a multiple of 16 at every mip level
    hdH = (hdH + 31) & ~31u;
    if (hdW > 0 && hdH > 0)
    {
        const UINT cols = 2 * hdW <= 16384 ? 2 : 1;
        const UINT rows = (L.slots + cols - 1) / cols;
        if (rows * hdH <= 16384)
        {
            L.hdWidth = cols * hdW;
            L.hdHeight = rows * hdH;
            for (UINT s = 0; s < L.slots; ++s)
            {
                L.hdOrigin.push_back(XMUINT2((s % cols) * hdW, (s / cols) * hdH));
                L.hdSize.push_back(XMUINT2(hdW, hdH));
            }
        }
        else
        {
            LogWarn("Course: HD regions of %ux%u do not fit one texture; HD textures off", hdW, hdH);
        }
    }
    if (L.hdSize.empty()) L.hdSize.assign(L.slots, XMUINT2(0, 0));
    if (L.hdOrigin.empty()) L.hdOrigin.assign(L.slots, XMUINT2(0, 0));

    const uint64_t chunksPerLeg = (maxI / 3 + StageLayout::kChunkTriangles - 1) / StageLayout::kChunkTriangles;
    L.maxDraws = kLegSlots * static_cast<size_t>(chunksPerLeg) + cars_->Draws().size() + kLegSlots * 3;
    carMeshes_ = trafficMeshes_;
    for (size_t i = 1; i < cars_->Draws().size(); ++i)
    {
        const MeshRange& m = cars_->Draws()[i].mesh;
        bool seen = m.indexCount == 0;
        for (const MeshRange& c : carMeshes_) seen |= c.indexStart == m.indexStart;
        if (!seen) carMeshes_.push_back(m);
    }
    LogInfo("Course slots: cars %llu vertices / %llu indices, %u leg slots of %llu / %llu, atlas pages %u, HD %ux%u",
            static_cast<unsigned long long>(L.vertexCapacity[0]), static_cast<unsigned long long>(L.indexCapacity[0]),
            kLegSlots, static_cast<unsigned long long>(maxV), static_cast<unsigned long long>(maxI), L.slots, L.hdWidth,
            L.hdHeight);
    if (opt_.headless) carsReady_ = 1;

    const size_t n = cars_->CarCount();
    course_.Start(n, opt_.follow, opt_.seed, opt_.route, opt_.clockScale);
    windows_.assign(n, CarWindow{});
    carVisible_.assign(n, false);
    for (CarWindow& w : windows_)
    {
        XMStoreFloat4x4(&w.world, XMMatrixIdentity());
        w.prevWorld = w.world;
    }
    PlaceActive();
    Request(0, 0, 0.0, true); // the first leg before the start, the next legs in the background
    ManageSlots(0.0);
    for (size_t k = 0; k < n; ++k) BuildWindow(k);
    if (opt_.playerDrive && !PreparePlayerDriver()) return false;
    BlendSky(0.0);
    ComposeDraws();
    lastT_ = 0.0;
    return true;
}

void CourseScene::Request(UINT slot, int leg, double now, bool wait)
{
    StageSlot& s = slots_[slot];
    s.leg = leg;
    s.loading = true;
    s.data.reset();
    s.generation = 0;
    s.readyGeneration = 0;
    s.requested = now;
    LogInfo("[stage %7.2f s] leg %s %s: loading into slot %u%s", now, course_.Leg(leg).id.c_str(),
            course_.Leg(leg).name.c_str(), slot + 1, wait ? " (before the start)" : " (background)");
    s.pending = std::async(std::launch::async, &CourseScene::LoadLegData, course_.Leg(leg).scrm, leg, slot + 1, layout_,
                           opt_.hd, course_.Leg(leg).lines, opt_.originalAnim);
    if (wait) s.pending.wait();
}

void CourseScene::ManageSlots(double now)
{
    // Legs no longer wanted leave their slot (one still loading is dropped when it is done),
    // once out of view: a leg in view stays drawn (no popping). On a fork leg the next legs
    // need the slots: from kHoldUntil m on, a leg is released even in view.
    const Course::Car& player = course_.CarState(course_.Player());
    bool slotNeeded = false;
    for (int leg : active_)
    {
        bool have = false;
        for (const StageSlot& s : slots_) have |= s.leg == leg;
        slotNeeded |= !have;
    }
    constexpr float kHoldUntil = Course::kKeepBehind + 400.0f;
    const CourseLeg& cur = course_.Leg(player.leg);
    const bool nearSeam = player.s > cur.Line(player.set, course_.Player()).length - kSeamUploadLead;
    const bool linearExitUrgent = nearSeam && !cur.Fork() && !cur.Terminal();
    for (UINT i = 0; i < kLegSlots; ++i)
    {
        StageSlot& s = slots_[i];
        if (s.leg < 0 || s.loading || Contains(active_, s.leg)) continue;
        const bool inView = LegInView(s.leg);
        if (inView && !(slotNeeded && (player.s >= kHoldUntil || linearExitUrgent)))
        {
            if (!s.held)
            {
                s.held = true;
                s.heldSince = now;
                LogInfo("[stage %7.2f s] leg %s %s: no longer wanted, kept while in view", now, course_.Leg(s.leg).id.c_str(),
                        course_.Leg(s.leg).name.c_str());
            }
            continue;
        }
        char how[64] = "out of view";
        if (s.held)
            snprintf(how, sizeof(how), "%s after %.1f s held", inView ? "STILL IN VIEW" : "out of view", now - s.heldSince);
        LogInfo("[stage %7.2f s] leg %s %s: released from slot %u (%s)", now, course_.Leg(s.leg).id.c_str(),
                course_.Leg(s.leg).name.c_str(), i + 1, how);
        s = StageSlot{};
    }
    // Headless runs step faster than real time: a leg still loading when the player needs it
    // (its own leg, or the next leg at its decision point / seam) is waited for, and logged.
    for (UINT i = 0; opt_.headless && i < kLegSlots; ++i)
    {
        StageSlot& s = slots_[i];
        const bool needExit = cur.Fork() ? player.decided : nearSeam;
        const bool needed = s.leg == player.leg || (needExit && cur.arms[player.set].child == s.leg);
        if (!s.loading || !needed || s.pending.wait_for(std::chrono::seconds(0)) == std::future_status::ready) continue;
        const auto t0 = std::chrono::steady_clock::now();
        s.pending.wait();
        LogInfo("[stage %7.2f s] headless: waited %.2f s (real time) for leg %s, needed now (sim time since the "
                "request %.1f s)", now, std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count(),
                course_.Leg(s.leg).id.c_str(), now - s.requested);
    }
    if (stepping_)
        for (StageSlot& s : slots_)
            if (s.loading && s.pending.valid()) s.pending.wait();
    for (UINT i = 0; i < kLegSlots; ++i)
    {
        StageSlot& s = slots_[i];
        if (!s.loading || s.pending.wait_for(std::chrono::seconds(0)) != std::future_status::ready) continue;
        std::unique_ptr<LegData> d = s.pending.get();
        s.loading = false;
        if (!d || !d->error.empty())
        {
            LogError("[stage %7.2f s] leg %s: %s", now, course_.Leg(s.leg).id.c_str(), d ? d->error.c_str() : "load failed");
            s = StageSlot{};
            continue;
        }
        s.data = std::shared_ptr<LegData>(std::move(d));
        s.generation = nextGeneration_++;
        if (opt_.headless) s.readyGeneration = s.generation;
        if (s.data->falls)
            LogInfo("[stage %7.2f s] leg %s: waterfalls: %s", now, course_.Leg(s.leg).id.c_str(),
                    DescribeWaterfalls(*s.data->falls).c_str());
        LogInfo("[stage %7.2f s] leg %s %s: loaded into slot %u in %.2f s (%zu vertices, %zu triangles, atlas %u rows, "
                "HD %ux%u, %zu gantry boards -> %zu night lights, collision %zu walls / %zu surfaces in %.0f ms, effects "
                "ground in %.0f ms), %.1f s after the request", now, course_.Leg(s.leg).id.c_str(),
                course_.Leg(s.leg).name.c_str(), i + 1, s.data->seconds, s.data->vertices.size(),
                s.data->indices.size() / 3, s.data->atlasRows, s.data->hd.width, s.data->hd.height, s.data->boards,
                s.data->fixtures.size(), s.data->collision ? s.data->collision->GetStats().wallFaces : 0,
                s.data->collision ? s.data->collision->GetStats().surfaceFaces : 0, s.data->collisionMs,
                s.data->groundMs, now - s.requested);
        if (!s.data->streetLights.empty())
            LogInfo("[stage %7.2f s] leg %s: %zu fixture lights (street lamps, floodlights, tunnel lights)", now,
                    course_.Leg(s.leg).id.c_str(), s.data->streetLights.size());
        if (s.data->blendLayers > 0)
            LogInfo("[stage %7.2f s] leg %s: terrain blend, %u layers", now, course_.Leg(s.leg).id.c_str(),
                    s.data->blendLayers);
    }
    for (int leg : active_)
    {
        bool have = false;
        for (const StageSlot& s : slots_) have |= s.leg == leg;
        if (have) continue;
        for (UINT i = 0; i < kLegSlots; ++i)
            if (slots_[i].leg < 0 && !slots_[i].loading)
            {
                Request(i, leg, now, false);
                break;
            }
    }
}

bool CourseScene::LegInView(int leg) const
{
    const auto w = legWorld_.find(leg);
    if (w == legWorld_.end()) return false;
    const LegData* d = nullptr;
    for (const StageSlot& s : slots_)
        if (s.leg == leg && s.data) d = s.data.get();
    if (!d) return false;
    const CameraState& cam = cars_->Camera();
    const XMMATRIX view =
        XMMatrixLookAtLH(XMLoadFloat3(&cam.eye), XMLoadFloat3(&cam.target), XMVectorSet(0, 1, 0, 0));
    const XMMATRIX M = XMLoadFloat4x4(&w->second) * view * XMMatrixPerspectiveFovLH(cam.fovY, 2.4f, 0.1f, 3000.0f);
    for (size_t b = 0; b + 1 < d->boxes.size(); b += 2)
    {
        const XMFLOAT3& mn = d->boxes[b];
        const XMFLOAT3& mx = d->boxes[b + 1];
        // Outside when all 8 corners are beyond one clip plane.
        int out[6] = {};
        for (int c = 0; c < 8; ++c)
        {
            const XMVECTOR p = XMVector4Transform(
                XMVectorSet(c & 1 ? mx.x : mn.x, c & 2 ? mx.y : mn.y, c & 4 ? mx.z : mn.z, 1.0f), M);
            const float x = XMVectorGetX(p), y = XMVectorGetY(p), z = XMVectorGetZ(p), q = XMVectorGetW(p);
            out[0] += x < -q;
            out[1] += x > q;
            out[2] += y < -q;
            out[3] += y > q;
            out[4] += z < 0.0f;
            out[5] += z > q;
        }
        bool culled = false;
        for (int k = 0; k < 6; ++k) culled |= out[k] == 8;
        if (!culled) return true;
    }
    return false;
}

bool CourseScene::Shown(int leg) const
{
    if (Contains(active_, leg)) return true;
    for (const StageSlot& s : slots_)
        if (s.leg == leg && s.held) return true;
    return false;
}

bool CourseScene::Drawable(int leg) const
{
    for (const StageSlot& s : slots_)
        if (s.leg == leg && s.data && s.generation != 0 && s.readyGeneration == s.generation) return true;
    return false;
}

StageSlotData CourseScene::Slot(UINT slot) const
{
    StageSlotData d;
    if (slot == 0)
    {
        UINT w = 0, h = 0;
        d.generation = 1;
        d.vertices = &cars_->Vertices();
        d.indices = &cars_->Indices();
        d.atlas = cars_->Atlas(w, h);
        d.atlasRows = h;
        d.hd = cars_->HdTextures();
        d.meshes = carMeshes_;
        return d;
    }
    const StageSlot& s = slots_[slot - 1];
    if (!s.data || s.generation == 0) return d;
    d.generation = s.generation;
    d.vertices = &s.data->vertices;
    d.indices = &s.data->indices;
    d.atlas = &s.data->atlas;
    d.atlasRows = s.data->atlasRows;
    d.hd = s.data->hd.rgba.empty() ? nullptr : &s.data->hd;
    d.owner = s.data;
    d.meshes = s.data->chunks;
    return d;
}

bool CourseScene::UploadUrgent() const
{
    // The player's own leg, or the next known leg when the seam is near.
    const Course::Car& p = course_.CarState(course_.Player());
    if (!Drawable(p.leg)) return true;
    const CourseLeg& L = course_.Leg(p.leg);
    const int child = L.arms[p.set].child;
    if ((!L.Fork() || p.decided) && child >= 0 && !Drawable(child) &&
        p.s > L.Line(p.set, course_.Player()).length - kSeamUploadLead)
        return true;
    return false;
}

void CourseScene::SetSlotReady(UINT slot, uint64_t generation)
{
    if (slot == 0)
    {
        carsReady_ = generation;
        return;
    }
    StageSlot& s = slots_[slot - 1];
    if (s.generation == generation)
    {
        s.readyGeneration = generation;
        if (opt_.verbose && s.leg >= 0) LogInfo("[stage] leg %s on the GPU (slot %u)", course_.Leg(s.leg).id.c_str(), slot);
    }
}

// Legs placed in the player's world: its route from the first leg (identity), the next legs
// out of its current leg and, early in a leg, the sibling it did not take.
void CourseScene::PlaceActive()
{
    const Course::Car& p = course_.CarState(course_.Player());
    // Not cleared: a leg's placement never changes within a run (the route so far is fixed),
    // and a leg leaving the wanted set keeps its place until its slot is released.
    XMMATRIX W = XMMatrixIdentity();
    XMStoreFloat4x4(&legWorld_[p.route[0]], W);
    XMMATRIX parentW = W;
    for (size_t i = 1; i < p.route.size(); ++i)
    {
        const CourseLeg& parent = course_.Leg(p.route[i - 1]);
        const int arm = parent.arms[1].child == p.route[i] ? 1 : 0;
        parentW = W;
        W = XMLoadFloat4x4(&parent.arms[arm].childToLeg) * W;
        XMStoreFloat4x4(&legWorld_[p.route[i]], W);
    }
    const CourseLeg& cur = course_.Leg(p.leg);
    for (const CourseArm& a : cur.arms)
        if (a.child >= 0) XMStoreFloat4x4(&legWorld_[a.child], XMLoadFloat4x4(&a.childToLeg) * W);
    if (p.route.size() >= 2)
    {
        const CourseLeg& parent = course_.Leg(p.route[p.route.size() - 2]);
        for (const CourseArm& a : parent.arms)
            if (a.child >= 0 && a.child != p.leg)
                XMStoreFloat4x4(&legWorld_[a.child], XMLoadFloat4x4(&a.childToLeg) * parentW);
    }
    active_ = course_.WantedLegs();
    placedFor_ = p.leg;
}

XMFLOAT4X4 CourseScene::WorldOf(size_t car, int leg) const
{
    if (Contains(active_, leg))
    {
        const auto it = legWorld_.find(leg);
        if (it != legWorld_.end()) return it->second;
    }
    return windows_[car].world;
}

// A car's line: the last 200 m of its previous leg (or a straight behind the first start),
// its current leg, and the next leg of its arm (or a straight run-on), in world space.
void CourseScene::BuildWindow(size_t k)
{
    const Course::Car& c = course_.CarState(k);
    CarWindow& w = windows_[k];
    w.world = WorldOf(k, c.leg);
    const XMMATRIX W = XMLoadFloat4x4(&w.world);
    std::vector<XMFLOAT3> pts;
    std::vector<float> bank;
    std::vector<size_t> segFirst;
    w.segs.clear();
    auto addLine = [&](const CourseLine& line, FXMMATRIX M, float from, int leg, int set) {
        Segment sg;
        sg.leg = leg;
        sg.set = set;
        w.segs.push_back(sg);
        segFirst.push_back(pts.size());
        const auto it = std::lower_bound(line.dist.begin(), line.dist.end(), from);
        for (size_t i = static_cast<size_t>(it - line.dist.begin()); i < line.pts.size(); ++i)
        {
            XMFLOAT3 p;
            XMStoreFloat3(&p, XMVector3TransformCoord(XMVectorSet(line.pts[i].x, line.pts[i].y, line.pts[i].z, 1.0f), M));
            if (!pts.empty() && std::fabs(p.x - pts.back().x) + std::fabs(p.y - pts.back().y) + std::fabs(p.z - pts.back().z) < 0.01f)
            {
                if (segFirst.back() == pts.size()) segFirst.back() = pts.size() - 1; // joint shared
                continue;
            }
            pts.push_back(p);
            bank.push_back(line.pts[i].w);
        }
    };
    auto addStraight = [&](XMFLOAT3 from, XMVECTOR dir, float length, bool backwards) {
        Segment sg;
        w.segs.push_back(sg);
        segFirst.push_back(pts.size());
        const int n = static_cast<int>(length);
        for (int i = 1; i <= n; ++i)
        {
            XMFLOAT3 p;
            const float d = backwards ? float(n + 1 - i) : float(i);
            XMStoreFloat3(&p, XMLoadFloat3(&from) + XMVectorScale(dir, backwards ? -d : d));
            pts.push_back(p);
            bank.push_back(0.0f);
        }
    };
    const CourseLeg& L = course_.Leg(c.leg);
    const CourseLine& line = L.Line(c.set, k);
    if (c.route.size() >= 2)
    {
        const int prev = c.route[c.route.size() - 2];
        const CourseLine& pl = course_.Leg(prev).Line(w.prevSet, k);
        addLine(pl, XMLoadFloat4x4(&w.prevWorld), pl.length - kBehind, prev, w.prevSet);
    }
    else
    {
        XMFLOAT3 p0, p1;
        XMStoreFloat3(&p0, XMVector3TransformCoord(XMVectorSet(line.pts[0].x, line.pts[0].y, line.pts[0].z, 1), W));
        const XMFLOAT4& q = line.pts[std::min<size_t>(4, line.pts.size() - 1)];
        XMStoreFloat3(&p1, XMVector3TransformCoord(XMVectorSet(q.x, q.y, q.z, 1), W));
        const XMVECTOR dir = XMVector3Normalize(XMVectorSetY(XMLoadFloat3(&p1) - XMLoadFloat3(&p0), 0.0f));
        addStraight(p0, dir, kStartBack, true);
    }
    w.current = static_cast<int>(w.segs.size());
    addLine(line, W, 0.0f, c.leg, c.set);
    const int child = L.arms[c.set].child;
    if (child >= 0)
    {
        addLine(course_.Leg(child).Line(0, k), XMLoadFloat4x4(&L.arms[c.set].childToLeg) * W, 0.0f, child, 0);
    }
    else
    {
        const XMFLOAT3 a = pts[pts.size() - 5], b = pts.back();
        addStraight(b, XMVector3Normalize(XMVectorSetY(XMLoadFloat3(&b) - XMLoadFloat3(&a), 0.0f)), kExtend, false);
    }
    // Segment extents along the window.
    std::vector<float> dist(pts.size(), 0.0f);
    for (size_t i = 1; i < pts.size(); ++i)
        dist[i] = dist[i - 1] + XMVectorGetX(XMVector3Length(XMLoadFloat3(&pts[i]) - XMLoadFloat3(&pts[i - 1])));
    for (size_t i = 0; i < w.segs.size(); ++i)
    {
        w.segs[i].winStart = dist[std::min(segFirst[i], dist.size() - 1)];
        w.segs[i].winEnd = i + 1 < w.segs.size() ? dist[std::min(segFirst[i + 1], dist.size() - 1)] : dist.back();
    }
    const float sNew = w.segs[w.current].winStart + c.s;
    cars_->SetCarLine(k, pts, bank, cars_->CarDistance(k) - sNew);
    if (opt_.playerDrive && k == course_.Player())
    {
        playerRoad_.BuildOpen(pts, bank, cars_->world_);
        if (playerDriver_)
        {
            playerDriver_->SetRoadReference(sNew);
            cars_->SetCarDistance(k, playerDriver_->State().s);
        }
        playerAutopilot_.SetLine(&playerRoad_.Line());
    }
}

bool CourseScene::PreparePlayerDriver()
{
    if (playerRoad_.Line().Empty()) return false;
    if (!opt_.inputScript.empty() && !playerInput_.LoadScript(opt_.inputScript)) return false;
    const size_t k = course_.Player();
    const auto& model = cars_->models_[k % cars_->models_.size()];
    playerWheelbase_ = model.wheelbase;
    playerDriver_ = std::make_unique<ArcadeDrivingModel>(playerRoad_, playerWheelbase_);
    const float facing = cars_->carFacing_ < 0.0f ? -1.0f : 1.0f;
    playerDriver_->UseWheelContactPlane(facing * model.wheelFrontZ, facing * model.wheelRearZ, model.wheelX);
    cars_->onStep = [this](float dt) { StepPlayer(dt); };
    cars_->onReset = [this]() { ResetPlayer(); };
    cars_->onExternalContact = [this](size_t car, const XMFLOAT3& push, const XMFLOAT3& dv, float dYawRate) {
        if (car != course_.Player()) return;
        playerDriver_->ApplyContact(push, dv, dYawRate);
        playerDriver_->SetRoadReference(playerDriver_->State().s);
        cars_->ApplyDriveState(car, playerDriver_->State(), playerDriver_->State().s, 0.0f);
    };
    ResetPlayer();
    LogInfo("Course player: car %zu, %s", k,
            opt_.autopilot ? "autopilot" : playerInput_.HasScript() ? "input script" : "keyboard and gamepad");
    return true;
}

void CourseScene::ResetPlayer()
{
    const size_t k = course_.Player();
    const Segment& current = windows_[k].segs[windows_[k].current];
    const float s = std::clamp(cars_->CarDistance(k), current.winStart, std::max(current.winStart, current.winEnd - 2.0f));
    const LineFrame::Sample spawn = playerRoad_.Line().At(s);
    playerDriver_->Reset(spawn.pos, spawn.fwd, 0.0f);
    playerDriver_->SetRoadReference(s);
    cars_->ApplyDriveState(k, playerDriver_->State(), playerDriver_->State().s, 0.0f);
}

void CourseScene::StepPlayer(float dt)
{
    const size_t k = course_.Player();
    const bool stopped = course_.CarState(k).stopped;
    const InputFrame frame = playerInput_.Poll(cars_->simTime_, dt);
    if (frame.reset && !stopped) ResetPlayer();
    DriveInput in = frame.drive;
    playerDriver_->SetGripScale(cars_->GripScale());
    if (stopped)
    {
        in = {};
        in.brake = playerDriver_->State().speed > 0.5f ? 1.0f : 0.0f;
    }
    else if (opt_.autopilot)
    {
        playerAutopilot_.gripScale = cars_->GripScale();
        in = playerAutopilot_.Drive(playerDriver_->State(), *playerDriver_, playerWheelbase_);
    }
    playerDriver_->Step(in, dt);
    cars_->ApplyDriveState(k, playerDriver_->State(), playerDriver_->State().s, dt);
}

void CourseScene::SetPlayerIntent(int arm)
{
    if (!PlayerDrives()) course_.SetIntent(course_.Player(), arm);
}

void CourseScene::Update(double t, CameraMode cameraMode)
{
    // A jump in time (--time T, a long frame) is stepped through at 1/60 s, so that the course
    // rules see every seam. Loads complete at once while stepping (ManageSlots waits for them):
    // the jump takes far less wall time than a load, and a slot still loading can be neither
    // released nor reused, so the legs of later stages were never requested (a --time shot
    // past two forks showed no track). After the jump every leg wanted is loaded, also those
    // requested at its last steps, before the frame is drawn.
    const bool jump = t - lastT_ > 0.25;
    stepping_ = jump;
    while (t - lastT_ > 1.0 / 60.0 + 1e-9) StepTo(lastT_ + 1.0 / 60.0, cameraMode);
    StepTo(t, cameraMode);
    if (jump)
        for (int pass = 0; pass < 3; ++pass) ManageSlots(t);
    stepping_ = false;
    BlendSky(t);
    ComposeDraws();
    BuildLamps();
    cars_->SetTelemetryPosition(PlayerPosition()); // the HUD's POSITION: along the route
    if ((opt_.headless || opt_.verbose) && t - lastStatus_ >= 10.0)
    {
        lastStatus_ = t;
        LogInfo("%s", Status().c_str());
    }
}

void CourseScene::StepTo(double t, CameraMode cameraMode)
{
    const double dt = std::max(0.0, t - lastT_);
    lastT_ = t;
    cars_->Update(t, cameraMode);
    {
        // Seam continuity: the player's car moves by its speed x dt, also across a seam.
        const XMFLOAT3 pos = cars_->CarPositions()[course_.Player()];
        if (dt > 0.0 && havePlayerPos_) // not from the origin before the first step
        {
            const float step = XMVectorGetX(XMVector3Length(XMLoadFloat3(&pos) - XMLoadFloat3(&lastPlayerPos_)));
            const float jump = step - cars_->CarSpeed(course_.Player()) * static_cast<float>(dt);
            if (jump > maxJump_)
            {
                maxJump_ = jump;
                maxJumpAt_ = t;
            }
            if (std::fabs(t - course_.LastCheckpointTime()) < 0.25) seamJump_ = std::max(seamJump_, jump);
        }
        lastPlayerPos_ = pos;
        havePlayerPos_ = true;
    }

    const size_t n = cars_->CarCount();
    for (size_t k = 0; k < n; ++k)
    {
        CarWindow& w = windows_[k];
        Course::Car& c = course_.CarState(k);
        const CourseLeg& L = course_.Leg(c.leg);
        const CourseLine& line = L.Line(c.set, k);
        const float sLocal = cars_->CarDistance(k) - w.segs[w.current].winStart;
        XMFLOAT4 p = SampleLine(line, sLocal);
        const bool driven = playerDriver_ && k == course_.Player();
        if (driven)
        {
            const XMMATRIX local = XMMatrixInverse(nullptr, XMLoadFloat4x4(&w.world));
            XMStoreFloat4(&p, XMVector3TransformCoord(XMLoadFloat3(&playerDriver_->State().pos), local));
        }
        const int legBefore = c.leg, setBefore = c.set;
        if (course_.Advance(k, p.x, p.z, sLocal, t, driven))
        {
            if (c.leg != legBefore)
            {
                w.prevWorld = w.world;
                w.prevSet = setBefore;
                XMStoreFloat4x4(&w.world, XMLoadFloat4x4(&L.arms[setBefore].childToLeg) * XMLoadFloat4x4(&w.world));
            }
            BuildWindow(k);
        }
        if (c.stopped) cars_->SetCarSpeedCap(k, 0.0f);
    }
    course_.TickClock(dt, t);
    if (course_.CarState(course_.Player()).stopped) cars_->SetCarSpeedCap(course_.Player(), 0.0f);

    // The player's surroundings: placement and the legs to load.
    const std::vector<int> wanted = course_.WantedLegs();
    if (course_.CarState(course_.Player()).leg != placedFor_ || wanted != active_)
    {
        PlaceActive();
        for (size_t k = 0; k < n; ++k) BuildWindow(k);
        LogInfo("[stage %7.2f s] player on %s at %.0f m: wanted legs %s", t,
                course_.Leg(course_.CarState(course_.Player()).leg).id.c_str(), course_.CarState(course_.Player()).s,
                [&] {
                    std::string s;
                    for (int l : active_) s += (s.empty() ? "" : ", ") + course_.Leg(l).id;
                    return s;
                }().c_str());
    }
    ManageSlots(t);
    UpdateCollision(t);
    // The cars whose leg lies where the collision world has it: a leg in the merged world, placed
    // there where the car's own line places it (a leg reached by another route than the player's
    // lies elsewhere for that car). Held legs (no longer wanted, still in view) stay in it: their
    // cars do not change from the world's road to their line's plane while they are drawn.
    std::vector<uint8_t> inWorld(n, 0);
    for (size_t k = 0; k < n; ++k)
    {
        const auto it = collisionLegs_.find(course_.CarState(k).leg);
        inWorld[k] = it != collisionLegs_.end() && SamePlace(it->second, windows_[k].world) ? 1 : 0;
    }
    cars_->SetCarsInWorld(inWorld);
}

void CourseScene::UpdateCollision(double now)
{
    // The legs in the slots that have their place in the world: their collision worlds merged
    // into the cars' (walls and road on every loaded leg; added and removed with the slots), on a
    // worker thread (27-254 ms per change). A car on a leg without its world (still loading, the
    // merge not done yet, or placed for another route) rides on its line's road plane
    // (ScreamerScene::PlaceCar). Headless runs wait for the merge (the same world at the same
    // step as before: deterministic).
    auto install = [&](double at) {
        const auto t0 = std::chrono::steady_clock::now();
        std::unique_ptr<ScreamerScene::CollisionJob> job = merge_.job.get();
        const size_t again = cars_->InstallCollisionJob(*job);
        collisionLegs_ = merge_.legs;
        const CollisionWorld::Stats& st = cars_->CollisionStats();
        LogInfo("[stage %7.2f s] collision world: legs %s: %zu walls, %zu surfaces, merged (%.0f ms) and the cars' wall "
                "room measured again (%.0f ms) on a worker thread, requested at %.2f s; main thread %.1f ms (snapshot) + "
                "%.1f ms (install, %zu lines measured again)",
                at, merge_.names.empty() ? "-" : merge_.names.c_str(), st.wallFaces, st.surfaceFaces, job->mergeMs,
                job->roomMs, merge_.requested, merge_.snapshotMs,
                std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count(), again);
        merging_ = false;
    };
    if (merging_ && merge_.job.wait_for(std::chrono::seconds(0)) == std::future_status::ready) install(now);

    std::vector<ScreamerScene::CollisionPart> parts;
    std::vector<Effects::GroundPart> ground;
    std::map<int, XMFLOAT4X4> legs;
    std::string key, names;
    for (const StageSlot& s : slots_)
    {
        if (s.leg < 0 || !s.data) continue;
        const auto it = legWorld_.find(s.leg);
        if (it == legWorld_.end()) continue;
        if (s.data->ground && !s.data->ground->Empty())
        {
            Effects::GroundPart g;
            g.grid = s.data->ground;
            g.world = it->second;
            g.falls = s.data->falls;
            XMStoreFloat4x4(&g.toLeg, XMMatrixInverse(nullptr, XMLoadFloat4x4(&it->second)));
            ground.push_back(g);
        }
        if (!s.data->collision) continue;
        parts.push_back({s.data->collision, it->second});
        legs[s.leg] = it->second;
        key += std::to_string(s.leg) + ":" + std::to_string(s.generation) + ";";
        names += (names.empty() ? "" : ", ") + course_.Leg(s.leg).id;
    }
    // The effects' ground (skid marks, dust, spray, roofs): the same legs, each in its own frame.
    std::string groundKey;
    for (const Effects::GroundPart& g : ground)
        groundKey += std::to_string(reinterpret_cast<uintptr_t>(g.grid.get())) + ";";
    if (groundKey != groundKey_)
    {
        groundKey_ = groundKey;
        groundParts_ = std::move(ground);
        ++groundVersion_;
    }

    if (merging_ || key == collisionKey_) return; // a newer set waits for the merge running now
    collisionKey_ = key;
    const auto t0 = std::chrono::steady_clock::now();
    std::unique_ptr<ScreamerScene::CollisionJob> job = cars_->MakeCollisionJob(std::move(parts));
    merge_.legs = std::move(legs);
    merge_.names = names;
    merge_.requested = now;
    merge_.snapshotMs = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
    merge_.job = std::async(std::launch::async, [j = std::move(job)]() mutable {
        ScreamerScene::RunCollisionJob(*j);
        return std::move(j);
    });
    merging_ = true;
    if (opt_.headless)
    {
        merge_.job.wait();
        install(now);
    }
}

void CourseScene::BlendSky(double /*now*/)
{
    const Course::Car& p = course_.CarState(course_.Player());
    const CourseLeg& L = course_.Leg(p.leg);
    int from = p.leg, to = p.leg;
    float w = 1.0f;
    const float len = L.Line(p.set, course_.Player()).length;
    if (p.route.size() >= 2 && p.s < kSkyAfter)
    {
        from = p.route[p.route.size() - 2];
        w = (kSkyBefore + p.s) / (kSkyBefore + kSkyAfter);
    }
    else if (L.arms[p.set].child >= 0 && p.s > len - kSkyBefore)
    {
        to = L.arms[p.set].child;
        w = (p.s - (len - kSkyBefore)) / (kSkyBefore + kSkyAfter);
    }
    const LegData* a = nullptr;
    const LegData* b = nullptr;
    for (const StageSlot& s : slots_)
    {
        if (s.data && s.leg == from) a = s.data.get();
        if (s.data && s.leg == to) b = s.data.get();
    }
    if (!a) a = b;
    if (!b) b = a;
    if (!a) return;
    w = std::max(0.0f, std::min(1.0f, w));
    fog_ = Lerp3(a->fog, b->fog, w);
    skyTop_ = Lerp3(a->skyTop, b->skyTop, w);
    if (opt_.headless) return;
    const float q = std::round(w * 32.0f) / 32.0f;
    if (from == skyFrom_ && to == skyTo_ && q == skyBlend_) return;
    skyFrom_ = from;
    skyTo_ = to;
    skyBlend_ = q;
    if (a->sky.empty() && b->sky.empty()) return;
    const std::vector<uint8_t>& sa = a->sky.empty() ? b->sky : a->sky;
    const std::vector<uint8_t>& sb = b->sky.empty() ? a->sky : b->sky;
    sky_.resize(sa.size());
    const uint32_t wb = static_cast<uint32_t>(q * 256.0f), wa = 256 - wb;
    for (size_t i = 0; i < sa.size(); ++i) sky_[i] = static_cast<uint8_t>((sa[i] * wa + sb[i] * wb) >> 8);
    ++skyVersion_;
}

void CourseScene::FindFixtures(LegData& d, uint32_t vertexBase)
{
    // The destination and finish boards tools/fork_piece.py hangs from its gantries: 256 x 72
    // texel images (atlas pattern, texSize 255 | 71 << 16) on vertical faces. Triangles touching
    // each other with the same facing form a board; boards within 40 m of each other hang from one
    // gantry. Two lights per gantry, hung 2.5 m in front of and 1.5 m above the boards' centres and
    // pointing at them: one per board, or two across a single wide board.
    constexpr uint32_t kBoardSize = 255u | (71u << 16);
    struct Board
    {
        XMFLOAT3 lo, hi, n;
        int gantry = -1;
    };
    std::vector<Board> boards;
    for (size_t k = 0; k + 2 < d.indices.size(); k += 3)
    {
        const Vertex* v[3];
        bool board = true;
        for (int j = 0; j < 3; ++j)
        {
            v[j] = &d.vertices[d.indices[k + j] - vertexBase];
            board &= (v[j]->pattern & 0xFFu) == kPatternAtlas && v[j]->texSize == kBoardSize;
        }
        if (!board) continue;
        const XMVECTOR a = XMLoadFloat3(&v[0]->pos), b = XMLoadFloat3(&v[1]->pos), c = XMLoadFloat3(&v[2]->pos);
        XMVECTOR n = XMVector3Cross(b - a, c - a);
        if (XMVectorGetX(XMVector3LengthSq(n)) < 1e-8f) continue;
        n = XMVector3Normalize(n);
        if (XMVectorGetX(XMVector3Dot(n, XMLoadFloat3(&v[0]->normal))) < 0.0f) n = XMVectorNegate(n); // visible side
        if (std::fabs(XMVectorGetY(n)) > 0.3f) continue; // the chequered line on the road, not a board
        XMFLOAT3 lo, hi, nf;
        XMStoreFloat3(&lo, XMVectorMin(a, XMVectorMin(b, c)));
        XMStoreFloat3(&hi, XMVectorMax(a, XMVectorMax(b, c)));
        XMStoreFloat3(&nf, n);
        bool joined = false;
        for (Board& bd : boards)
        {
            const bool touch = lo.x <= bd.hi.x + 0.5f && hi.x >= bd.lo.x - 0.5f && lo.y <= bd.hi.y + 0.5f &&
                               hi.y >= bd.lo.y - 0.5f && lo.z <= bd.hi.z + 0.5f && hi.z >= bd.lo.z - 0.5f;
            if (!touch || nf.x * bd.n.x + nf.y * bd.n.y + nf.z * bd.n.z < 0.9f) continue;
            bd.lo = XMFLOAT3(std::min(bd.lo.x, lo.x), std::min(bd.lo.y, lo.y), std::min(bd.lo.z, lo.z));
            bd.hi = XMFLOAT3(std::max(bd.hi.x, hi.x), std::max(bd.hi.y, hi.y), std::max(bd.hi.z, hi.z));
            joined = true;
            break;
        }
        if (!joined) boards.push_back({lo, hi, nf});
    }
    d.boards = boards.size();
    auto centre = [](const Board& b) {
        return XMVectorScale(XMLoadFloat3(&b.lo) + XMLoadFloat3(&b.hi), 0.5f);
    };
    auto width = [](const Board& b) {
        return std::sqrt((b.hi.x - b.lo.x) * (b.hi.x - b.lo.x) + (b.hi.z - b.lo.z) * (b.hi.z - b.lo.z));
    };
    int gantries = 0;
    for (size_t i = 0; i < boards.size(); ++i)
    {
        if (boards[i].gantry >= 0) continue;
        boards[i].gantry = gantries++;
        for (size_t j = i + 1; j < boards.size(); ++j)
            if (boards[j].gantry < 0 && XMVectorGetX(XMVector3Length(centre(boards[j]) - centre(boards[i]))) < 40.0f)
                boards[j].gantry = boards[i].gantry;
    }
    const XMVECTOR up = XMVectorSet(0, 1, 0, 0);
    auto light = [&](XMVECTOR target, XMVECTOR n, int gantry) {
        CarLamp l;
        const XMVECTOR p = target + XMVectorScale(n, 2.5f) + XMVectorScale(up, 1.5f);
        XMStoreFloat3(&l.pos, p);
        XMStoreFloat3(&l.dir, XMVector3Normalize(target - p));
        l.size = 0.3f;
        l.on = 1.0f;
        l.kind = LampKind::Fixture;
        l.car = static_cast<uint32_t>(gantry);
        d.fixtures.push_back(l);
    };
    for (int g = 0; g < gantries && g < 8; ++g)
    {
        std::vector<const Board*> mine;
        for (const Board& b : boards)
            if (b.gantry == g) mine.push_back(&b);
        std::sort(mine.begin(), mine.end(), [&](const Board* a, const Board* b) { return width(*a) > width(*b); });
        if (mine.size() >= 2)
        {
            for (int k = 0; k < 2; ++k) light(centre(*mine[k]), XMLoadFloat3(&mine[k]->n), g);
        }
        else
        {
            // One wide board (finish gantry): two lights a quarter of its width from the centre.
            const XMVECTOR n = XMLoadFloat3(&mine[0]->n);
            const XMVECTOR side = XMVector3Normalize(XMVector3Cross(up, n));
            for (float s : {-0.25f, 0.25f}) light(centre(*mine[0]) + XMVectorScale(side, s * width(*mine[0])), n, g);
        }
    }
}

void CourseScene::BuildLamps()
{
    lamps_.clear();
    // The cars' lamps (the cars scene draws them in the world), of the cars drawn only.
    if (const std::vector<CarLamp>* cl = cars_->Lamps())
        for (const CarLamp& l : *cl)
            if (CarVisible(l.car)) lamps_.push_back(l);
    // The lit gantry boards of the legs drawn, placed with their legs.
    for (const StageSlot& s : slots_)
    {
        if (s.leg < 0 || !s.data || !Drawable(s.leg) || !Shown(s.leg)) continue;
        const auto it = legWorld_.find(s.leg);
        if (it == legWorld_.end()) continue;
        const XMMATRIX w = XMLoadFloat4x4(&it->second);
        for (const CarLamp& f : s.data->fixtures)
        {
            CarLamp l = f;
            XMStoreFloat3(&l.pos, XMVector3TransformCoord(XMLoadFloat3(&f.pos), w));
            XMStoreFloat3(&l.dir, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&f.dir), w)));
            l.car = kFixtureGroups + static_cast<uint32_t>(s.leg) * 8 + f.car;
            lamps_.push_back(l);
        }
    }
    // Street lamps, floodlights and tunnel fixtures of the legs drawn, placed with their legs;
    // the nearest to the view get a real light.
    std::vector<CarLamp> street;
    for (const StageSlot& s : slots_)
    {
        if (s.leg < 0 || !s.data || s.data->streetLights.empty() || !Drawable(s.leg) || !Shown(s.leg)) continue;
        const auto it = legWorld_.find(s.leg);
        if (it == legWorld_.end()) continue;
        const XMMATRIX w = XMLoadFloat4x4(&it->second);
        for (const CarLamp& f : s.data->streetLights)
        {
            CarLamp l = f;
            XMStoreFloat3(&l.pos, XMVector3TransformCoord(XMLoadFloat3(&f.pos), w));
            XMStoreFloat3(&l.dir, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&f.dir), w)));
            street.push_back(l);
        }
    }
    ScreamerScene::PickFixtureLights(street, cars_->Camera(), kLegFixturesLit, kLegFixtureGroups, lamps_, kLegPoolFixtures,
                                     kPoolLampCar);
}

float CourseScene::LocalLightPollution() const
{
    const XMVECTOR eye = XMLoadFloat3(&cars_->Camera().eye);
    float nearby = 0.0f;
    bool hasFixtures = false;
    const int currentLeg = course_.CarState(course_.Player()).leg;
    for (const StageSlot& slot : slots_)
    {
        if (!slot.data || !Shown(slot.leg)) continue;
        if (slot.leg == currentLeg) hasFixtures = !slot.data->streetLights.empty();
        const auto world = legWorld_.find(slot.leg);
        if (world == legWorld_.end()) continue;
        const XMMATRIX transform = XMLoadFloat4x4(&world->second);
        for (const CarLamp& lamp : slot.data->streetLights)
        {
            const XMVECTOR place = XMVector3TransformCoord(XMLoadFloat3(&lamp.pos), transform);
            const float distance2 = XMVectorGetX(XMVector3LengthSq(place - eye));
            nearby += 1.0f / (1.0f + distance2 / (140.0f * 140.0f));
        }
    }
    // The original course exports may predate the street-light sidecars. Use the
    // major built-up host tracks as a fallback until the route is exported again.
    if (!hasFixtures && currentLeg >= 0)
    {
        const std::string& library = course_.Leg(currentLeg).library;
        if (library == "MAP1" || library == "MAP4" || library == "S2MAP4") nearby += 4.0f;
    }
    return 0.08f + 0.92f * std::min(1.0f, nearby / 6.0f);
}

void CourseScene::BuildTrafficMeshes()
{
    // Original flat-shaded silhouettes. Each model uses the same staged geometry as the race cars.
    auto& vertices = cars_->vertices_;
    auto& indices = cars_->indices_;
    auto box = [&](float x, float y, float z, float w, float h, float d, uint32_t color) {
        const XMFLOAT3 corners[] = {
            {x-w, y-h, z-d}, {x+w, y-h, z-d}, {x+w, y+h, z-d}, {x-w, y+h, z-d},
            {x-w, y-h, z+d}, {x+w, y-h, z+d}, {x+w, y+h, z+d}, {x-w, y+h, z+d}};
        const int faces[][4] = {{0,3,2,1}, {4,5,6,7}, {0,4,7,3}, {1,2,6,5}, {3,7,6,2}, {0,1,5,4}};
        for (const auto& face : faces)
        {
            XMFLOAT3 normal;
            const XMVECTOR a = XMLoadFloat3(&corners[face[0]]);
            const XMVECTOR b = XMLoadFloat3(&corners[face[1]]);
            const XMVECTOR c = XMLoadFloat3(&corners[face[2]]);
            XMStoreFloat3(&normal, XMVector3Normalize(XMVector3Cross(b-a, c-a)));
            const uint32_t first = static_cast<uint32_t>(vertices.size());
            for (int corner : face) vertices.push_back({corners[corner], normal, {}, color, kPatternFlat});
            indices.insert(indices.end(), {first, first+2, first+1, first, first+3, first+2});
        }
    };
    struct Body { float width, length, height, cabinZ, cabinLength; uint32_t paint; };
    const Body bodies[] = {
        {0.98f, 2.45f, 0.77f, 0.46f, 0.82f, 0xff3766bd}, // US pickup
        {0.75f, 1.60f, 0.64f, 0.03f, 0.91f, 0xffd6c93d}, // European compact
        {0.65f, 1.28f, 0.91f, -0.28f, 0.68f, 0xff53b42d}, // Indian auto-rickshaw
        {0.93f, 2.14f, 1.30f, 0.00f, 1.86f, 0xffdfdfdb}, // African minibus
        {0.92f, 2.07f, 0.83f, -0.18f, 1.24f, 0xff5b8d32}, // utility wagon
        {0.86f, 1.97f, 0.62f, 0.03f, 1.03f, 0xff31c8eb}, // South American taxi
        {0.81f, 1.88f, 1.18f, -0.03f, 1.61f, 0xff91a2be}, // Chinese microvan
        {0.83f, 2.02f, 0.67f, -0.10f, 0.94f, 0xff5a9a88}, // Eastern European sedan
        {0.87f, 2.09f, 1.24f, -0.06f, 1.74f, 0xff6f8cb4}, // British delivery van
    };
    for (size_t model = 0; model < std::size(bodies); ++model)
    {
        const Body& b = bodies[model];
        const uint32_t first = static_cast<uint32_t>(indices.size());
        box(0, 0.57f, 0, b.width, 0.32f, b.length, b.paint);
        box(0, 0.87f + b.height * 0.5f, b.cabinZ, b.width * 0.89f, b.height * 0.5f,
            b.cabinLength, 0xff57452e);
        box(0, 0.89f + b.height, b.cabinZ, b.width * 0.94f, 0.07f, b.cabinLength * 1.03f, b.paint);
        for (float side : {-1.0f, 1.0f})
        {
            box(side * b.width * 0.70f, 0.58f, b.length, 0.12f, 0.09f, 0.02f, 0xffd9ebff);
            box(side * b.width * 0.70f, 0.58f, -b.length, 0.13f, 0.09f, 0.02f, 0xff1719d2);
            box(side * b.width * 0.88f, 0.27f, -b.length * 0.63f, 0.14f, 0.27f, 0.28f, 0xff221d19);
            if (model != 2)
                box(side * b.width * 0.88f, 0.27f, b.length * 0.63f, 0.14f, 0.27f, 0.28f, 0xff221d19);
        }
        if (model == 2) box(0, 0.27f, b.length * 0.77f, 0.13f, 0.27f, 0.28f, 0xff221d19);
        if (model == 5) box(0, 1.59f, b.cabinZ, 0.28f, 0.08f, 0.11f, 0xffecf6ff);
        trafficMeshes_.push_back({first, static_cast<uint32_t>(indices.size()) - first});
    }
}

void CourseScene::DrawTraffic(const CourseLeg& leg, const XMFLOAT4X4& world)
{
    const std::string& title = course_.Title();
    size_t model;
    if (title == "Coast to Coast II") model = 0;
    else if (title == "Europa Grand Tour")
        model = leg.region == "Wales" || leg.region == "Northern England" || leg.region == "Lake District" ? 8 : 1;
    else if (title == "Africa Run") model = 3;
    else if (title == "Andes to Amazon") model = 5;
    else if (title == "Silk and Snow")
    {
        if (leg.region == "Kerala" || leg.region == "Rajasthan" || leg.region == "North India" ||
            leg.region == "Himalayan foothills") model = 2;
        else if (leg.region == "South China" || leg.region == "Xinjiang") model = 6;
        else if (leg.map.y > 50.0f) model = 7;
        else model = 4;
    }
    else return;

    const CourseLine& line = leg.Line(0, 0);
    constexpr float margin = 180.0f; // keep the grid, checkpoint and forks clear
    const float span = line.length - 2.0f * margin;
    if (span < 180.0f) return;
    const XMMATRIX legWorld = XMLoadFloat4x4(&world);
    const float laneOffset = model == 2 || model == 8 ? -1.45f : 1.45f;
    for (int i = 0; i < 3; ++i)
    {
        const float speed = model == 2 ? 14.0f : 21.0f;
        const float offset = span * (0.18f + 0.29f * i);
        const auto pose = [&](double time) {
            const float s = margin + static_cast<float>(std::fmod(offset + speed * time, span));
            const auto upper = std::upper_bound(line.dist.begin(), line.dist.end(), s);
            const size_t end = static_cast<size_t>(upper - line.dist.begin());
            const XMVECTOR a = XMLoadFloat4(&line.pts[end - 1]);
            const XMVECTOR b = XMLoadFloat4(&line.pts[end]);
            const float t = (s - line.dist[end - 1]) / (line.dist[end] - line.dist[end - 1]);
            const XMVECTOR point = XMVectorLerp(a, b, t);
            const XMVECTOR heading = XMVector3Normalize(XMVectorSetW(b - a, 0));
            const XMVECTOR flatRight = XMVector3Normalize(XMVector3Cross(XMVectorSet(0, 1, 0, 0), heading));
            const float bank = XMVectorGetW(point);
            const XMVECTOR right = flatRight * std::cos(bank) - XMVector3Cross(heading, flatRight) * std::sin(bank);
            const XMVECTOR up = XMVector3Cross(heading, right);
            XMMATRIX frame(right, up, heading, XMVectorSetW(point + right * laneOffset, 1));
            return frame * legWorld;
        };
        DrawItem draw;
        draw.mesh = trafficMeshes_[i == 2 && model != 4 ? 4 : model];
        draw.tint = XMFLOAT4(1.0f, 0.97f - 0.07f * i, 0.92f + 0.04f * i, 1.0f);
        XMStoreFloat4x4(&draw.world, pose(lastT_));
        XMStoreFloat4x4(&draw.prevWorld, pose(std::max(0.0, lastT_ - 1.0 / 60.0)));
        draws_.push_back(draw);
    }
}

void CourseScene::ComposeDraws()
{
    draws_.clear();
    for (UINT i = 0; i < kLegSlots; ++i)
    {
        const StageSlot& s = slots_[i];
        if (s.leg < 0 || !Drawable(s.leg) || !Shown(s.leg)) continue;
        const auto it = legWorld_.find(s.leg);
        if (it == legWorld_.end()) continue;
        for (const MeshRange& m : s.data->chunks) // one draw per chunk: its own BLAS (StageGpu)
        {
            DrawItem d;
            d.mesh = m;
            d.world = it->second;
            d.prevWorld = it->second;
            d.tint = XMFLOAT4(1, 1, 1, 1);
            d.flags = kDrawGroundRelief;
            draws_.push_back(d);
        }
        DrawTraffic(course_.Leg(s.leg), it->second);
    }
    const std::vector<DrawItem>& cd = cars_->Draws();
    const std::vector<size_t>& starts = cars_->CarDrawStarts();
    const size_t carsEnd = std::min(cars_->DebrisDrawStart(), cd.size()); // damage's debris pool follows the cars
    for (size_t k = 0; k < starts.size(); ++k)
    {
        const int leg = course_.CarState(k).leg;
        carVisible_[k] = Shown(leg) && Drawable(leg);
        if (!carVisible_[k]) continue;
        const size_t end = k + 1 < starts.size() ? starts[k + 1] : carsEnd;
        draws_.insert(draws_.end(), cd.begin() + static_cast<ptrdiff_t>(starts[k]), cd.begin() + static_cast<ptrdiff_t>(end));
    }
    // Flying debris (world space, empty draws while unused), whichever car it came from.
    draws_.insert(draws_.end(), cd.begin() + static_cast<ptrdiff_t>(carsEnd), cd.end());
}

void CourseScene::LogSummary() const
{
    const Course& c = course_;
    LogInfo("%s", Status().c_str());
    LogInfo("Course run: %s, route %s, %.1f s left on the clock, %zu events",
            c.TimeOut() ? "time out" : c.CarState(c.Player()).finished ? "finished" : "running",
            c.RouteText(c.Player()).c_str(), c.TimeLeft(), c.Events().size());
    if (playerDriver_)
    {
        const auto& st = playerDriver_->State();
        LogInfo("Course player: %.1f km/h, lateral %+.2f m, slip %+.3f rad",
                st.speed * 3.6f, st.d, st.slip);
    }
    for (size_t k = 0; k < cars_->CarCount(); ++k)
        LogInfo("  car %zu: route %s%s", k, c.RouteText(k).c_str(), c.CarState(k).finished ? " (finished)" : "");
}

int CourseScene::PlayerPosition() const
{
    auto progress = [&](size_t k) {
        const Course::Car& c = course_.CarState(k);
        if (c.finished) return 1e9 - c.finishTime; // earlier finish first
        double d = c.s;
        for (size_t i = 0; i + 1 < c.route.size(); ++i) d += course_.Leg(c.route[i]).length;
        return d;
    };
    const size_t pk = course_.Player();
    const double mine = progress(pk);
    int position = 1;
    for (size_t k = 0; k < cars_->CarCount(); ++k)
        if (k != pk && progress(k) > mine) ++position;
    return position;
}

std::vector<std::pair<int, bool>> CourseScene::SlotLegs() const
{
    std::vector<std::pair<int, bool>> out;
    for (const StageSlot& s : slots_) out.push_back({s.leg, s.leg >= 0 && Drawable(s.leg)});
    return out;
}

std::string CourseScene::Status() const
{
    const size_t pk = course_.Player();
    const Course::Car& p = course_.CarState(pk);
    char buf[512];
    std::string slots;
    for (const StageSlot& s : slots_)
    {
        slots += slots.empty() ? "" : ", ";
        slots += s.leg < 0 ? "-" : course_.Leg(s.leg).id + (s.loading ? " loading" : Drawable(s.leg) ? " ready" : " uploading");
    }
    int drawn = 0;
    for (bool v : carVisible_) drawn += v ? 1 : 0;
    snprintf(buf, sizeof(buf),
             "[course %7.2f s] player car %zu on %s %s at %5.0f m (%s arm%s), %3.0f km/h, clock %5.1f s%s | slots: %s | "
             "cars drawn %d of %zu | largest step beyond speed x dt %.1f mm (%.2f s), at seams %.1f mm",
             lastT_, pk, course_.Leg(p.leg).id.c_str(), course_.Leg(p.leg).name.c_str(), p.s, p.set == 0 ? "left" : "right",
             p.decided ? ", decided" : "", cars_->CarSpeed(pk) * 3.6f, course_.TimeLeft(),
             course_.TimeOut() ? " TIME OUT" : (p.finished ? " FINISHED" : ""), slots.c_str(), drawn, carVisible_.size(),
             maxJump_ * 1000.0f, maxJumpAt_, seamJump_ * 1000.0f);
    return buf;
}
